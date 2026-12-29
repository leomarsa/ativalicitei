"""
database.py - Conexão, criação/migração do banco SQLite, dados iniciais e backup.

O banco fica em  <data>/database.sqlite3  e é criado
automaticamente na primeira execução. As alterações de estrutura são feitas
por migrações numeradas (PRAGMA user_version): um banco existente nunca é
recriado, apenas atualizado - e antes de qualquer migração é feita uma cópia
de segurança em backups\\.

Valores monetários e percentuais são gravados como TEXTO (representação exata
do Decimal). NULL significa "não informado" e é diferente de "0".
"""

import os
import re
import tempfile
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

from paths import get_backup_dir, get_data_dir, get_db_path, legacy_db_path, resource_path

BASE_DIR = str(get_data_dir(criar=False))
DB_DIR = BASE_DIR
DB_PATH = str(get_db_path(criar=False))
EXPORT_DIR = os.path.join(BASE_DIR, "exports")
BACKUP_DIR = str(get_backup_dir(criar=False))
ASSETS_DIR = str(resource_path("assets"))

_conexao = None
_caminho = DB_PATH


# --------------------------------------------------------------------------
# Migrações (nunca alterar uma migração já publicada; acrescentar novas)
# --------------------------------------------------------------------------

MIGRACOES = {
    1: """
    CREATE TABLE IF NOT EXISTS configuracoes (
        chave TEXT PRIMARY KEY,
        valor TEXT
    );

    CREATE TABLE IF NOT EXISTS licitacoes (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        numero              TEXT NOT NULL,
        orgao               TEXT NOT NULL DEFAULT '',
        objeto              TEXT NOT NULL DEFAULT '',
        municipio           TEXT NOT NULL DEFAULT '',
        data_abertura       TEXT,              -- AAAA-MM-DD
        status              TEXT NOT NULL DEFAULT 'Em análise',
        valor_maximo_global TEXT,              -- Decimal em texto (opcional)
        observacoes         TEXT NOT NULL DEFAULT '',
        criado_em           TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE IF NOT EXISTS fornecedores (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        nome        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        cnpj        TEXT NOT NULL DEFAULT '',
        contato     TEXT NOT NULL DEFAULT '',
        telefone    TEXT NOT NULL DEFAULT '',
        whatsapp    TEXT NOT NULL DEFAULT '',
        email       TEXT NOT NULL DEFAULT '',
        website     TEXT NOT NULL DEFAULT '',
        observacoes TEXT NOT NULL DEFAULT '',
        criado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE IF NOT EXISTS itens (
        id                     INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id           INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        numero_item            TEXT NOT NULL,
        descricao              TEXT NOT NULL,
        unidade                TEXT NOT NULL DEFAULT 'un',
        quantidade             TEXT NOT NULL,
        valor_max_unit         TEXT,
        fornecedor_selecionado INTEGER CHECK (fornecedor_selecionado IN (1, 2, 3)),  -- NULL = menor preço
        observacoes            TEXT NOT NULL DEFAULT '',
        criado_em              TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em          TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_itens_licitacao ON itens(licitacao_id);

    CREATE TABLE IF NOT EXISTS cotacoes (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id            INTEGER NOT NULL REFERENCES itens(id) ON DELETE CASCADE,
        posicao            INTEGER NOT NULL CHECK (posicao IN (1, 2, 3)),
        fornecedor_id      INTEGER REFERENCES fornecedores(id) ON DELETE RESTRICT,
        marca              TEXT NOT NULL DEFAULT '',
        modelo             TEXT NOT NULL DEFAULT '',
        preco_unit         TEXT,
        prazo_entrega      TEXT NOT NULL DEFAULT '',
        condicao_pagamento TEXT NOT NULL DEFAULT '',
        link               TEXT NOT NULL DEFAULT '',
        observacoes        TEXT NOT NULL DEFAULT '',
        UNIQUE (item_id, posicao)
    );
    CREATE INDEX IF NOT EXISTS ix_cotacoes_fornecedor ON cotacoes(fornecedor_id);

    CREATE TABLE IF NOT EXISTS custos (
        item_id        INTEGER PRIMARY KEY REFERENCES itens(id) ON DELETE CASCADE,
        aquisicao_unit TEXT,     -- opcional: substitui a cotação selecionada
        frete          TEXT,     -- despesas: valores TOTAIS do item/lote
        instalacao     TEXT,
        configuracao   TEXT,
        materiais      TEXT,
        mao_obra       TEXT,
        outras         TEXT,
        observacoes    TEXT NOT NULL DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS precificacao (
        item_id           INTEGER PRIMARY KEY REFERENCES itens(id) ON DELETE CASCADE,
        impostos_pct      TEXT,
        margem_pct        TEXT,
        margem_minima_pct TEXT,
        preco_manual_unit TEXT
    );
    """,
    # v2 - AtivaLICITEI AI: lotes, novos custos, premissas de viabilidade e análises salvas
    2: """
    ALTER TABLE itens ADD COLUMN lote TEXT NOT NULL DEFAULT '';
    ALTER TABLE custos ADD COLUMN garantia TEXT;
    ALTER TABLE custos ADD COLUMN financeiros TEXT;
    ALTER TABLE custos ADD COLUMN indiretas TEXT;
    ALTER TABLE precificacao ADD COLUMN lance_unit TEXT;   -- último lance informado pelo operador

    CREATE TABLE IF NOT EXISTS premissas_licitacao (
        licitacao_id             INTEGER PRIMARY KEY REFERENCES licitacoes(id) ON DELETE CASCADE,
        contingencia_pct         TEXT,              -- reserva para imprevistos (% sobre os custos)
        comissao_pct             TEXT,              -- comissões sobre a venda (NULL = não aplicável)
        margem_intermediaria_pct TEXT,              -- NULL = média entre desejada e mínima
        casas_decimais           INTEGER NOT NULL DEFAULT 2,
        criterio                 TEXT NOT NULL DEFAULT 'item' CHECK (criterio IN ('item', 'lote', 'global')),
        cenarios                 TEXT NOT NULL DEFAULT '5;10;15',
        margens_simuladas        TEXT NOT NULL DEFAULT '10;20;30'   -- cenários automáticos de margem
    );

    CREATE TABLE IF NOT EXISTS analises (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id   INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        criada_em      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        classificacao  TEXT NOT NULL,
        origem         TEXT NOT NULL DEFAULT 'Python',   -- Python | OpenAI:<modelo> | Ollama:<modelo>
        versao_dados   TEXT NOT NULL,                    -- impressão digital dos dados analisados
        premissas_json TEXT NOT NULL,
        resultado_json TEXT NOT NULL,
        ia_json        TEXT,
        parecer        TEXT NOT NULL DEFAULT '',
        desatualizada  INTEGER NOT NULL DEFAULT 0,
        validada_por   TEXT,
        validada_em    TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_analises_licitacao ON analises(licitacao_id);

    CREATE TABLE IF NOT EXISTS uso_ia (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        data           TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        licitacao_id   INTEGER REFERENCES licitacoes(id) ON DELETE SET NULL,
        modelo         TEXT NOT NULL,
        tokens_entrada INTEGER NOT NULL DEFAULT 0,
        tokens_saida   INTEGER NOT NULL DEFAULT 0,
        tokens_total   INTEGER NOT NULL DEFAULT 0
    );
    """,
}

# --------------------------------------------------------------------------
# v3 - Tipos de despesas e composição de custos
# --------------------------------------------------------------------------
#: (chave interna, código, descrição, categoria, modalidade, base, aplicação, essencial)
#: Nenhum valor ou percentual é definido automaticamente.
TIPOS_INICIAIS = (
    ("aquisicao", "01", "Aquisição de mercadorias", "aquisicao", "unitario", "quantidade", "item", 0),
    ("frete", "02", "Frete e transporte", "operacional", "fixo", "valor_total", "item", 1),
    ("instalacao", "03", "Instalação e configuração", "operacional", "fixo", "valor_total", "item", 1),
    ("impostos", "04", "Impostos", "tributaria", "pct_faturamento", "faturamento", "item", 0),
    ("comissao", "05", "Comissão comercial", "participacao", "pct_faturamento", "faturamento", "licitacao", 0),
    ("assessoria", "06", "Assessoria licitatória", "participacao", "fixo", "valor_total", "licitacao", 0),
    ("administrativas", "07", "Despesas administrativas", "administrativa", "fixo", "valor_total", "licitacao", 0),
    ("seguro_garantia", "08", "Seguro-garantia", "financeira", "fixo", "valor_total", "licitacao", 0),
    ("financeiros", "09", "Custos financeiros", "financeira", "provisao", "aquisicao", "item", 1),
    ("garantia_tecnica", "10", "Garantia técnica", "operacional", "fixo", "valor_total", "item", 1),
    ("manutencao", "11", "Manutenção e suporte", "operacional", "mensal", "vigencia", "item", 0),
    ("reserva", "12", "Reserva para imprevistos", "administrativa", "pct_aquisicao", "aquisicao", "licitacao", 0),
    ("plataforma", "13", "Taxa da plataforma", "participacao", "fixo", "valor_total", "licitacao", 0),
    ("documentacao", "14", "Documentação e certidões", "participacao", "fixo", "valor_total", "licitacao", 0),
    ("outras", "15", "Outras despesas", "operacional", "personalizado", "valor_total", "item", 0),
)
#: tipos extras criados só se houver dados antigos nesses campos
TIPOS_LEGADOS = (
    ("materiais", "16", "Materiais e acessórios", "operacional", "fixo", "valor_total", "item", 0),
    ("mao_obra", "17", "Mão de obra", "operacional", "fixo", "valor_total", "item", 0),
)
#: campo antigo da tabela custos -> (chave do tipo, descrição complementar)
MIGRACAO_CUSTOS = (
    ("frete", "frete", ""), ("instalacao", "instalacao", "Instalação"),
    ("configuracao", "instalacao", "Configuração"), ("materiais", "materiais", ""), ("mao_obra", "mao_obra", ""),
    ("garantia", "garantia_tecnica", ""), ("financeiros", "financeiros", ""),
    ("indiretas", "administrativas", ""), ("outras", "outras", ""),
)


def _sql_tipo(t, condicao="1=1"):
    chave, codigo, desc, cat, mod, base, apl, ess = t
    return (f"INSERT INTO tipos_despesa (chave, codigo, descricao, categoria, modalidade, base_calculo, aplicacao, "
            f"essencial) SELECT '{chave}', '{codigo}', '{desc}', '{cat}', '{mod}', '{base}', '{apl}', {ess} "
            f"WHERE NOT EXISTS (SELECT 1 FROM tipos_despesa WHERE chave = '{chave}' OR codigo = '{codigo}' "
            f"OR lower(descricao) = lower('{desc}')) AND ({condicao});")


def _sql_v3():
    partes = ["""
    CREATE TABLE IF NOT EXISTS tipos_despesa (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        chave         TEXT UNIQUE,                 -- identificador interno dos tipos iniciais
        codigo        TEXT NOT NULL UNIQUE COLLATE NOCASE,
        descricao     TEXT NOT NULL,
        categoria     TEXT NOT NULL CHECK (categoria IN ('participacao', 'aquisicao', 'operacional',
                                                         'administrativa', 'tributaria', 'financeira')),
        modalidade    TEXT NOT NULL CHECK (modalidade IN ('fixo', 'unitario', 'pct_aquisicao', 'pct_faturamento',
                                                           'mensal', 'provisao', 'personalizado')),
        base_calculo  TEXT NOT NULL DEFAULT '',
        valor_padrao  TEXT,                         -- opcional (R$ ou %, conforme a modalidade)
        aplicacao     TEXT NOT NULL DEFAULT 'item' CHECK (aplicacao IN ('item', 'lote', 'licitacao')),
        essencial     INTEGER NOT NULL DEFAULT 0,   -- precisa ser lançada (mesmo como zero/não aplicável)
        observacoes   TEXT NOT NULL DEFAULT '',
        ativo         INTEGER NOT NULL DEFAULT 1,
        criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE IF NOT EXISTS despesas (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id  INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        tipo_id       INTEGER NOT NULL REFERENCES tipos_despesa(id),
        escopo        TEXT NOT NULL CHECK (escopo IN ('item', 'lote', 'licitacao')),
        item_id       INTEGER REFERENCES itens(id) ON DELETE CASCADE,
        lote          TEXT NOT NULL DEFAULT '',
        situacao      TEXT NOT NULL DEFAULT 'informada'
                      CHECK (situacao IN ('informada', 'zero', 'nao_aplicavel', 'pendente')),
        modalidade    TEXT NOT NULL,
        base_calculo  TEXT NOT NULL DEFAULT '',
        valor         TEXT,
        percentual    TEXT,
        meses         TEXT,
        rateio        TEXT NOT NULL DEFAULT 'aquisicao'
                      CHECK (rateio IN ('aquisicao', 'quantidade', 'referencia', 'manual')),
        rateio_manual TEXT NOT NULL DEFAULT '',     -- JSON {item_id: percentual}
        recuperavel   INTEGER NOT NULL DEFAULT 0,   -- garantia financeira recuperável (não é custo)
        descricao     TEXT NOT NULL DEFAULT '',
        observacoes   TEXT NOT NULL DEFAULT '',
        criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_despesas_licitacao ON despesas(licitacao_id);
    CREATE INDEX IF NOT EXISTS ix_despesas_item ON despesas(item_id);
    """]
    partes += [_sql_tipo(t) for t in TIPOS_INICIAIS]
    partes += [_sql_tipo(t, f"EXISTS (SELECT 1 FROM custos WHERE {t[0]} IS NOT NULL)") for t in TIPOS_LEGADOS]
    for coluna, chave, desc in MIGRACAO_CUSTOS:
        partes.append(
            "INSERT INTO despesas (licitacao_id, tipo_id, escopo, item_id, situacao, modalidade, base_calculo, "
            "valor, descricao, observacoes) "
            f"SELECT i.licitacao_id, t.id, 'item', i.id, CASE WHEN CAST(c.{coluna} AS REAL) = 0 THEN 'zero' "
            f"ELSE 'informada' END, 'fixo', 'valor_total', c.{coluna}, '{desc}', "
            f"'Migrado do campo \"{coluna}\" da versão anterior' "
            f"FROM custos c JOIN itens i ON i.id = c.item_id JOIN tipos_despesa t ON t.chave = '{chave}' "
            f"WHERE c.{coluna} IS NOT NULL AND TRIM(c.{coluna}) <> '';")
    return "\n".join(partes)


MIGRACOES[3] = _sql_v3()

_ENDERECO = """
        cep         TEXT NOT NULL DEFAULT '',
        logradouro  TEXT NOT NULL DEFAULT '',
        numero      TEXT NOT NULL DEFAULT '',
        complemento TEXT NOT NULL DEFAULT '',
        bairro      TEXT NOT NULL DEFAULT '',
        municipio   TEXT NOT NULL DEFAULT '',
        uf          TEXT NOT NULL DEFAULT '',
        latitude    TEXT,
        longitude   TEXT"""

# v4 - Logística e deslocamento
MIGRACOES[4] = f"""
    CREATE TABLE IF NOT EXISTS empresa (
        id            INTEGER PRIMARY KEY CHECK (id = 1),
        razao_social  TEXT NOT NULL DEFAULT '',
        nome_fantasia TEXT NOT NULL DEFAULT '',
        cnpj          TEXT NOT NULL DEFAULT '',
        telefone      TEXT NOT NULL DEFAULT '',
        email         TEXT NOT NULL DEFAULT '',{_ENDERECO}
    );

    CREATE TABLE IF NOT EXISTS locais_saida (       -- depósitos, filiais, fornecedores...
        id    INTEGER PRIMARY KEY AUTOINCREMENT,
        nome  TEXT NOT NULL,
        tipo  TEXT NOT NULL DEFAULT 'deposito',
        ativo INTEGER NOT NULL DEFAULT 1,{_ENDERECO}
    );

    ALTER TABLE licitacoes ADD COLUMN cep TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN uf TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN endereco_entrega TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN endereco_execucao TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN latitude TEXT;
    ALTER TABLE licitacoes ADD COLUMN longitude TEXT;

    CREATE TABLE IF NOT EXISTS destinos (            -- endereços específicos por item ou lote
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        nome         TEXT NOT NULL,
        escopo       TEXT NOT NULL DEFAULT 'licitacao' CHECK (escopo IN ('item', 'lote', 'licitacao')),
        item_id      INTEGER REFERENCES itens(id) ON DELETE SET NULL,
        lote         TEXT NOT NULL DEFAULT '',{_ENDERECO}
    );

    CREATE TABLE IF NOT EXISTS veiculos (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        descricao      TEXT NOT NULL,
        placa          TEXT NOT NULL DEFAULT '',
        tipo           TEXT NOT NULL DEFAULT '',
        combustivel    TEXT NOT NULL DEFAULT '',
        consumo_km_l   TEXT,
        preco_litro    TEXT,
        manutencao_km  TEXT,
        depreciacao_km TEXT,
        outros_km      TEXT,
        ativo          INTEGER NOT NULL DEFAULT 1
    );

    CREATE TABLE IF NOT EXISTS trajetos (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id     INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        finalidade       TEXT NOT NULL DEFAULT 'entrega',
        origem_local_id  INTEGER REFERENCES locais_saida(id) ON DELETE SET NULL,   -- NULL = sede da empresa
        destino_tipo     TEXT NOT NULL DEFAULT 'entrega' CHECK (destino_tipo IN ('entrega', 'execucao', 'destino')),
        destino_id       INTEGER REFERENCES destinos(id) ON DELETE SET NULL,
        veiculo_id       INTEGER REFERENCES veiculos(id) ON DELETE SET NULL,
        distancia_ida_km TEXT,
        tempo_ida_min    TEXT,
        fonte_distancia  TEXT NOT NULL DEFAULT 'manual',
        retorno          INTEGER NOT NULL DEFAULT 1,
        recorrente       INTEGER NOT NULL DEFAULT 0,
        viagens          TEXT,
        visitas_mes      TEXT,
        meses            TEXT,
        profissionais    TEXT,
        dias_trabalho    TEXT,
        diarias          TEXT,
        valor_diaria     TEXT,
        alimentacao_dia  TEXT,
        pedagio_ida      TEXT,
        estacionamento   TEXT,
        horas_equipe     TEXT,
        custo_hora       TEXT,
        outros           TEXT,
        tipo_despesa_id  INTEGER REFERENCES tipos_despesa(id),
        escopo           TEXT NOT NULL DEFAULT 'licitacao' CHECK (escopo IN ('item', 'lote', 'licitacao')),
        item_id          INTEGER REFERENCES itens(id) ON DELETE CASCADE,
        lote             TEXT NOT NULL DEFAULT '',
        rateio           TEXT NOT NULL DEFAULT 'aquisicao',
        rateio_manual    TEXT NOT NULL DEFAULT '',
        observacoes      TEXT NOT NULL DEFAULT '',
        criado_em        TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_trajetos_licitacao ON trajetos(licitacao_id);

    -- lançamento da composição gerado por um trajeto (o custo logístico entra UMA vez, pela composição)
    ALTER TABLE despesas ADD COLUMN trajeto_id INTEGER REFERENCES trajetos(id) ON DELETE CASCADE;
"""

# v5 - Gerenciador de provedores de IA com alternância automática
MIGRACOES[5] = """
    CREATE TABLE IF NOT EXISTS provedores_ia (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        nome             TEXT NOT NULL,
        tipo             TEXT NOT NULL CHECK (tipo IN ('gemini', 'groq', 'openrouter', 'ollama', 'openai')),
        endpoint         TEXT NOT NULL DEFAULT '',
        modelo           TEXT NOT NULL DEFAULT '',
        prioridade       INTEGER NOT NULL DEFAULT 1,
        ativo            INTEGER NOT NULL DEFAULT 0,
        modalidade       TEXT NOT NULL DEFAULT 'gratuita' CHECK (modalidade IN ('gratuita', 'paga', 'local')),
        pago_autorizado  INTEGER NOT NULL DEFAULT 0,
        limite_tokens_mes INTEGER,                    -- NULL = sem limite configurado
        custo_entrada_1m TEXT,                        -- US$ por 1 milhão de tokens (para estimativa)
        custo_saida_1m   TEXT,
        timeout          INTEGER NOT NULL DEFAULT 90,
        max_tentativas   INTEGER NOT NULL DEFAULT 2,
        max_tokens       INTEGER NOT NULL DEFAULT 8000,
        indisponivel_ate TEXT,                        -- pausa temporária após falhas/limites
        ultimo_erro      TEXT NOT NULL DEFAULT ''
    );
    ALTER TABLE uso_ia ADD COLUMN provedor TEXT NOT NULL DEFAULT 'OpenAI';
    ALTER TABLE uso_ia ADD COLUMN sucesso INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE uso_ia ADD COLUMN motivo TEXT NOT NULL DEFAULT '';
    ALTER TABLE uso_ia ADD COLUMN tempo_ms INTEGER;
    ALTER TABLE uso_ia ADD COLUMN custo_estimado TEXT;
"""

# v6 - Base de conhecimento do AtivaLICITEI AI: dados do edital, das cotações, da empresa (tributos e capital
#      de giro), modais de deslocamento e alternativas de execução. Nada é preenchido automaticamente.
MIGRACOES[6] = """
    ALTER TABLE licitacoes ADD COLUMN modalidade TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN prazo_entrega_dias TEXT;
    ALTER TABLE licitacoes ADD COLUMN prazo_recebimento_dias TEXT;
    ALTER TABLE licitacoes ADD COLUMN vigencia_meses TEXT;
    ALTER TABLE licitacoes ADD COLUMN condicao_pagamento_orgao TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN exigencias_tecnicas TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN garantias_exigidas TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN manutencao_suporte TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN penalidades TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN habilitacao TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN equipe_presencial TEXT NOT NULL DEFAULT '';        -- sim | nao | '' (não informado)
    ALTER TABLE licitacoes ADD COLUMN terceirizacao_permitida TEXT NOT NULL DEFAULT '';  -- sim | nao | ''

    ALTER TABLE cotacoes ADD COLUMN validade_proposta TEXT NOT NULL DEFAULT '';
    ALTER TABLE cotacoes ADD COLUMN estoque TEXT NOT NULL DEFAULT '';
    ALTER TABLE cotacoes ADD COLUMN garantia TEXT NOT NULL DEFAULT '';
    ALTER TABLE cotacoes ADD COLUMN frete_incluso TEXT NOT NULL DEFAULT '';             -- sim | nao | ''
    ALTER TABLE cotacoes ADD COLUMN seguro_incluso TEXT NOT NULL DEFAULT '';            -- sim | nao | ''
    ALTER TABLE cotacoes ADD COLUMN conformidade TEXT NOT NULL DEFAULT '';              -- sim | nao | parcial | ''

    ALTER TABLE empresa ADD COLUMN regime_tributario TEXT NOT NULL DEFAULT '';
    ALTER TABLE empresa ADD COLUMN tributos_validados INTEGER NOT NULL DEFAULT 0;      -- validado pela contabilidade
    ALTER TABLE empresa ADD COLUMN tributos_validados_em TEXT NOT NULL DEFAULT '';
    ALTER TABLE empresa ADD COLUMN observacoes_tributarias TEXT NOT NULL DEFAULT '';
    ALTER TABLE empresa ADD COLUMN capital_giro_disponivel TEXT;
    ALTER TABLE empresa ADD COLUMN taxa_financeira_mensal TEXT;                        -- % ao mês (custo do capital)

    ALTER TABLE trajetos ADD COLUMN modal TEXT NOT NULL DEFAULT 'rodoviario';
    ALTER TABLE trajetos ADD COLUMN passagem_valor TEXT;        -- ida e volta, por profissional e viagem
    ALTER TABLE trajetos ADD COLUMN locacao_veiculo TEXT;       -- por viagem
    ALTER TABLE trajetos ADD COLUMN transporte_local TEXT;      -- por viagem
    ALTER TABLE trajetos ADD COLUMN frete_transportadora TEXT;  -- por viagem
    ALTER TABLE trajetos ADD COLUMN seguro_carga TEXT;          -- por viagem
    ALTER TABLE trajetos ADD COLUMN carga_descarga TEXT;        -- por viagem

    CREATE TABLE IF NOT EXISTS alternativas_execucao (   -- comparação equipe própria x local x fornecedor
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id  INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        tipo          TEXT NOT NULL CHECK (tipo IN ('equipe_local', 'fornecedor', 'outra')),
        descricao     TEXT NOT NULL DEFAULT '',
        valor         TEXT,                               -- custo total cotado (NULL = não cotado)
        prazo         TEXT NOT NULL DEFAULT '',
        observacoes   TEXT NOT NULL DEFAULT '',
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_alternativas_licitacao ON alternativas_execucao(licitacao_id);
"""

MIGRACOES[7] = """
    -- Radar Licitei: consulta de contratações públicas (PNCP / Compras.gov.br). Só acrescenta tabelas e colunas.
    ALTER TABLE licitacoes ADD COLUMN numero_controle_pncp TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN fonte_dados TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN id_compras TEXT NOT NULL DEFAULT '';
    ALTER TABLE licitacoes ADD COLUMN regra_disputa TEXT NOT NULL DEFAULT '';        -- item | lote | global | ''
    ALTER TABLE licitacoes ADD COLUMN valor_original_edital TEXT;                    -- total estimado da contratação inteira
    ALTER TABLE itens ADD COLUMN origem_externa TEXT NOT NULL DEFAULT '';            -- referência ao item oficial

    CREATE TABLE IF NOT EXISTS radar_licitacoes (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        numero_controle    TEXT NOT NULL UNIQUE,         -- numeroControlePNCP (chave de deduplicação)
        id_compras         TEXT NOT NULL DEFAULT '',     -- idCompra do Compras.gov.br (preservado)
        fonte              TEXT NOT NULL DEFAULT '',     -- PNCP | Compras.gov.br | PNCP + Compras.gov.br
        cnpj               TEXT NOT NULL DEFAULT '',
        ano                INTEGER,
        sequencial         INTEGER,
        numero_compra      TEXT NOT NULL DEFAULT '',
        processo           TEXT NOT NULL DEFAULT '',
        orgao              TEXT NOT NULL DEFAULT '',
        unidade            TEXT NOT NULL DEFAULT '',
        municipio          TEXT NOT NULL DEFAULT '',
        uf                 TEXT NOT NULL DEFAULT '',
        codigo_ibge        TEXT NOT NULL DEFAULT '',
        modalidade_id      INTEGER,
        modalidade         TEXT NOT NULL DEFAULT '',
        modo_disputa       TEXT NOT NULL DEFAULT '',
        amparo_legal       TEXT NOT NULL DEFAULT '',
        instrumento        TEXT NOT NULL DEFAULT '',
        srp                INTEGER,
        objeto             TEXT NOT NULL DEFAULT '',
        informacao_complementar TEXT NOT NULL DEFAULT '',
        valor_estimado     TEXT,                         -- valor estimado da contratação (NULL = sigiloso/não informado)
        data_publicacao    TEXT,
        data_abertura      TEXT,                         -- início do recebimento de propostas
        data_encerramento  TEXT,                         -- fim do recebimento de propostas
        situacao_id        INTEGER,
        situacao_nome      TEXT NOT NULL DEFAULT '',
        link_origem        TEXT NOT NULL DEFAULT '',
        dados_originais    TEXT NOT NULL DEFAULT '',     -- JSON recebido da API (auditoria)
        analise_ia         TEXT NOT NULL DEFAULT '',
        analise_ia_em      TEXT NOT NULL DEFAULT '',
        licitacao_id       INTEGER REFERENCES licitacoes(id) ON DELETE SET NULL,
        criado_em          TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em      TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_radar_lic_uf ON radar_licitacoes(uf, codigo_ibge);

    CREATE TABLE IF NOT EXISTS radar_itens (
        id                  INTEGER PRIMARY KEY AUTOINCREMENT,
        numero_controle     TEXT NOT NULL,
        numero_item         INTEGER NOT NULL,
        lote                TEXT NOT NULL DEFAULT '',     -- numeroGrupo do Compras.gov.br (vazio = não informado)
        descricao           TEXT NOT NULL DEFAULT '',
        material_servico    TEXT NOT NULL DEFAULT '',
        unidade             TEXT NOT NULL DEFAULT '',
        quantidade          TEXT,
        valor_unitario      TEXT,                        -- estimado (não é custo de aquisição)
        valor_total         TEXT,
        criterio_julgamento TEXT NOT NULL DEFAULT '',
        situacao            TEXT NOT NULL DEFAULT '',
        catalogo_codigo     TEXT NOT NULL DEFAULT '',
        ncm                 TEXT NOT NULL DEFAULT '',
        beneficio           TEXT NOT NULL DEFAULT '',
        orcamento_sigiloso  INTEGER NOT NULL DEFAULT 0,
        dados_originais     TEXT NOT NULL DEFAULT '',
        atualizado_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        UNIQUE (numero_controle, numero_item)
    );

    CREATE TABLE IF NOT EXISTS radar_documentos (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        numero_controle TEXT NOT NULL,
        sequencial      INTEGER NOT NULL,
        titulo          TEXT NOT NULL DEFAULT '',
        tipo            TEXT NOT NULL DEFAULT '',
        url             TEXT NOT NULL DEFAULT '',
        data_publicacao TEXT,
        ativo           INTEGER NOT NULL DEFAULT 1,
        arquivo_local   TEXT NOT NULL DEFAULT '',
        tamanho         INTEGER,
        baixado_em      TEXT NOT NULL DEFAULT '',
        atualizado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        UNIQUE (numero_controle, sequencial)
    );

    CREATE TABLE IF NOT EXISTS radar_favoritos (
        numero_controle TEXT PRIMARY KEY,
        observacao      TEXT NOT NULL DEFAULT '',
        criado_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE IF NOT EXISTS radar_consultas (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        parametros   TEXT NOT NULL DEFAULT '{}',
        iniciada_em  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        concluida_em TEXT NOT NULL DEFAULT '',
        status       TEXT NOT NULL DEFAULT '',          -- concluida | incompleta | cancelada | erro
        total        INTEGER NOT NULL DEFAULT 0,
        requisicoes  INTEGER NOT NULL DEFAULT 0,
        avisos       TEXT NOT NULL DEFAULT '',
        resultado    TEXT NOT NULL DEFAULT '[]'         -- números de controle encontrados (cache local)
    );

    CREATE TABLE IF NOT EXISTS radar_configuracoes (
        chave TEXT PRIMARY KEY,
        valor TEXT
    );

    CREATE TABLE IF NOT EXISTS radar_logs (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        data       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        nivel      TEXT NOT NULL DEFAULT 'info',
        origem     TEXT NOT NULL DEFAULT '',
        mensagem   TEXT NOT NULL DEFAULT '',
        url        TEXT NOT NULL DEFAULT '',
        status_http INTEGER,
        duracao_ms INTEGER
    );

    CREATE TABLE IF NOT EXISTS ibge_estados (
        codigo        INTEGER PRIMARY KEY,
        sigla         TEXT NOT NULL UNIQUE,
        nome          TEXT NOT NULL,
        regiao        TEXT NOT NULL DEFAULT '',
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );

    CREATE TABLE IF NOT EXISTS ibge_municipios (
        codigo        INTEGER PRIMARY KEY,
        nome          TEXT NOT NULL,
        uf            TEXT NOT NULL,
        atualizado_em TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_ibge_municipios_uf ON ibge_municipios(uf, nome);
"""

# v8 - Dashboard principal: prazos monitorados, central de alertas, cache de dados externos (clima, câmbio),
# configurações do painel e insights da IA. Nenhuma tabela existente é alterada além de uma coluna opcional
# no cache do Radar (assinatura usada para detectar alterações do edital).
MIGRACOES[8] = """
    CREATE TABLE IF NOT EXISTS prazos (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id  INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        tipo          TEXT NOT NULL,                 -- proposta | sessao | esclarecimento | impugnacao | documentos | outro
        data_hora     TEXT NOT NULL,                 -- AAAA-MM-DD HH:MM
        descricao     TEXT NOT NULL DEFAULT '',
        concluido     INTEGER NOT NULL DEFAULT 0,
        criado_em     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_prazos_licitacao ON prazos(licitacao_id);
    CREATE INDEX IF NOT EXISTS ix_prazos_data ON prazos(data_hora);

    CREATE TABLE IF NOT EXISTS alertas (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        chave           TEXT NOT NULL UNIQUE,         -- identifica a ocorrência (evita repetição)
        tipo            TEXT NOT NULL,
        nivel           TEXT NOT NULL DEFAULT 'info', -- info | atencao | critico
        titulo          TEXT NOT NULL,
        mensagem        TEXT NOT NULL DEFAULT '',
        licitacao_id    INTEGER REFERENCES licitacoes(id) ON DELETE CASCADE,
        numero_controle TEXT,
        criado_em       TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        atualizado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        lido_em         TEXT,
        resolvido_em    TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_alertas_aberto ON alertas(resolvido_em, lido_em);

    CREATE TABLE IF NOT EXISTS dashboard_config (
        chave TEXT PRIMARY KEY,
        valor TEXT
    );

    CREATE TABLE IF NOT EXISTS dashboard_cache (     -- último valor válido de cada fonte externa
        fonte      TEXT PRIMARY KEY,                  -- clima | cambio
        dados      TEXT,                              -- JSON do último resultado válido
        obtido_em  TEXT,                              -- quando o valor válido foi obtido
        erro       TEXT,                              -- última falha (sem chaves ou dados sensíveis)
        erro_em    TEXT
    );

    CREATE TABLE IF NOT EXISTS dashboard_insights (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        provedor    TEXT NOT NULL DEFAULT '',
        dados       TEXT NOT NULL,                    -- JSON validado
        indicadores TEXT NOT NULL                     -- indicadores (calculados em Python) enviados à IA
    );

    ALTER TABLE radar_licitacoes ADD COLUMN assinatura_painel TEXT;
"""

# v9 - Provedor "Claude — Anthropic" e limite de gastos mensal (US$) por provedor. O SQLite não altera CHECK:
#      a tabela provedores_ia é recriada com os mesmos dados (nenhuma configuração existente muda).
MIGRACOES[9] = """
    CREATE TABLE provedores_ia_v9 (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        nome             TEXT NOT NULL,
        tipo             TEXT NOT NULL CHECK (tipo IN ('gemini', 'groq', 'openrouter', 'ollama', 'openai', 'anthropic')),
        endpoint         TEXT NOT NULL DEFAULT '',
        modelo           TEXT NOT NULL DEFAULT '',
        prioridade       INTEGER NOT NULL DEFAULT 1,
        ativo            INTEGER NOT NULL DEFAULT 0,
        modalidade       TEXT NOT NULL DEFAULT 'gratuita' CHECK (modalidade IN ('gratuita', 'paga', 'local')),
        pago_autorizado  INTEGER NOT NULL DEFAULT 0,
        limite_tokens_mes INTEGER,
        custo_entrada_1m TEXT,
        custo_saida_1m   TEXT,
        timeout          INTEGER NOT NULL DEFAULT 90,
        max_tentativas   INTEGER NOT NULL DEFAULT 2,
        max_tokens       INTEGER NOT NULL DEFAULT 8000,
        indisponivel_ate TEXT,
        ultimo_erro      TEXT NOT NULL DEFAULT '',
        limite_custo_mes TEXT                         -- US$ por mês; NULL = sem limite de gastos
    );
    INSERT INTO provedores_ia_v9 (id, nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, pago_autorizado,
                                  limite_tokens_mes, custo_entrada_1m, custo_saida_1m, timeout, max_tentativas,
                                  max_tokens, indisponivel_ate, ultimo_erro)
        SELECT id, nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, pago_autorizado, limite_tokens_mes,
               custo_entrada_1m, custo_saida_1m, timeout, max_tentativas, max_tokens, indisponivel_ate, ultimo_erro
          FROM provedores_ia;
    DROP TABLE provedores_ia;
    ALTER TABLE provedores_ia_v9 RENAME TO provedores_ia;
"""

# v10 - Radar: cache inteligente das buscas (chave normalizada dos filtros, duração), data da última consulta de
#       itens/documentos de cada edital e índices. Só acrescenta colunas e índices (não destrutiva).
MIGRACOES[10] = """
    ALTER TABLE radar_licitacoes ADD COLUMN detalhes_em TEXT;
    ALTER TABLE radar_consultas ADD COLUMN chave TEXT;            -- filtros normalizados (identificação do cache)
    ALTER TABLE radar_consultas ADD COLUMN duracao_ms INTEGER;
    CREATE INDEX IF NOT EXISTS ix_radar_consultas_chave ON radar_consultas(chave, status, id);
    CREATE INDEX IF NOT EXISTS ix_radar_lic_encerramento ON radar_licitacoes(data_encerramento);
    CREATE INDEX IF NOT EXISTS ix_radar_lic_licitacao ON radar_licitacoes(licitacao_id);
    CREATE INDEX IF NOT EXISTS ix_licitacoes_controle_pncp ON licitacoes(numero_controle_pncp);
"""

# v2.7 - WhatsApp Connect (Evolution API): configuração, instâncias, números autorizados, fila/histórico de
# mensagens (com chave anti-duplicidade) e eventos de webhook (sem o conteúdo bruto, que traz a chave da instância).
MIGRACOES[11] = """
    CREATE TABLE IF NOT EXISTS whatsapp_config (
        chave TEXT PRIMARY KEY,
        valor TEXT
    );
    CREATE TABLE IF NOT EXISTS whatsapp_instancias (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        nome              TEXT NOT NULL UNIQUE,
        instance_id       TEXT,
        integracao        TEXT NOT NULL DEFAULT 'WHATSAPP-BAILEYS',
        numero            TEXT,
        perfil            TEXT,
        estado            TEXT,
        verificada_em     TEXT,
        criada_em         TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS whatsapp_autorizados (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        numero            TEXT NOT NULL UNIQUE,
        nome              TEXT NOT NULL DEFAULT '',
        receber_alertas   INTEGER NOT NULL DEFAULT 1,
        usar_agente       INTEGER NOT NULL DEFAULT 1,
        ativo             INTEGER NOT NULL DEFAULT 1,
        criado_em         TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS whatsapp_mensagens (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        direcao           TEXT NOT NULL CHECK (direcao IN ('saida','entrada')),
        instancia         TEXT,
        numero            TEXT NOT NULL,
        nome_contato      TEXT,
        tipo              TEXT NOT NULL DEFAULT 'texto' CHECK (tipo IN ('texto','documento')),
        conteudo          TEXT,
        arquivo           TEXT,
        nome_arquivo      TEXT,
        origem            TEXT NOT NULL DEFAULT 'manual',
        chave_dedup       TEXT UNIQUE,
        mensagem_id       TEXT,
        status            TEXT NOT NULL CHECK (status IN ('pendente','enviando','enviada','falha','cancelada',
                                                          'recebida','ignorada','processada')),
        tentativas        INTEGER NOT NULL DEFAULT 0,
        max_tentativas    INTEGER NOT NULL DEFAULT 3,
        proxima_tentativa TEXT,
        dono              TEXT,
        erro              TEXT,
        criada_em         TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        enviada_em        TEXT,
        processada_em     TEXT
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_whatsapp_entrada ON whatsapp_mensagens(instancia, mensagem_id)
        WHERE direcao = 'entrada' AND mensagem_id IS NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_whatsapp_fila ON whatsapp_mensagens(status, proxima_tentativa);
    CREATE INDEX IF NOT EXISTS ix_whatsapp_numero ON whatsapp_mensagens(numero, id);
    CREATE TABLE IF NOT EXISTS whatsapp_eventos (
        id                INTEGER PRIMARY KEY AUTOINCREMENT,
        recebido_em       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        evento            TEXT,
        instancia         TEXT,
        valido            INTEGER NOT NULL DEFAULT 0,
        resultado         TEXT,
        origem_ip         TEXT
    );
"""

# v2.7 - Radar Automático (monitores, execuções, licitações já vistas, notificações sem duplicidade) e Worker
# (estado/batimento, travas entre processos e eventos).
MIGRACOES[12] = """
    CREATE TABLE IF NOT EXISTS automacao_config (
        chave TEXT PRIMARY KEY,
        valor TEXT
    );
    CREATE TABLE IF NOT EXISTS automacao_monitores (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        nome               TEXT NOT NULL UNIQUE,
        palavras           TEXT NOT NULL DEFAULT '',
        excluir            TEXT NOT NULL DEFAULT '',
        ufs                TEXT NOT NULL DEFAULT '',
        municipios         TEXT NOT NULL DEFAULT '',
        modalidades        TEXT NOT NULL DEFAULT '',
        valor_min          TEXT,
        valor_max          TEXT,
        fontes             TEXT NOT NULL DEFAULT 'ambas' CHECK (fontes IN ('ambas','pncp','compras')),
        frequencia         TEXT NOT NULL DEFAULT '60',
        horarios           TEXT NOT NULL DEFAULT '',
        hora_inicio        TEXT NOT NULL DEFAULT '',
        hora_fim           TEXT NOT NULL DEFAULT '',
        dias_semana        TEXT NOT NULL DEFAULT '0,1,2,3,4',
        destinatarios      TEXT NOT NULL DEFAULT '',
        notificar_whatsapp INTEGER NOT NULL DEFAULT 1,
        notificar_painel   INTEGER NOT NULL DEFAULT 1,
        analise_ia         INTEGER NOT NULL DEFAULT 0,
        pontuacao_minima   INTEGER NOT NULL DEFAULT 0,
        avisar_alteracoes  INTEGER NOT NULL DEFAULT 1,
        avisar_prazos      INTEGER NOT NULL DEFAULT 1,
        status             TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo','pausado')),
        proxima_execucao   TEXT,
        ultima_execucao    TEXT,
        ultimo_resultado   TEXT,
        criado_em          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em      TEXT
    );
    CREATE TABLE IF NOT EXISTS automacao_execucoes (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        monitor_id         INTEGER REFERENCES automacao_monitores(id) ON DELETE SET NULL,
        monitor_nome       TEXT,
        origem             TEXT NOT NULL DEFAULT 'worker',
        dono               TEXT,
        iniciada_em        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        concluida_em       TEXT,
        status             TEXT NOT NULL CHECK (status IN ('executando','concluida','falha','ignorada','interrompida')),
        encontrados        INTEGER,
        novos              INTEGER,
        alterados          INTEGER,
        prazos             INTEGER,
        notificacoes       INTEGER,
        do_cache           INTEGER NOT NULL DEFAULT 0,
        requisicoes        INTEGER,
        duracao_ms         INTEGER,
        mensagem           TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_automacao_exec ON automacao_execucoes(monitor_id, id);
    CREATE TABLE IF NOT EXISTS automacao_vistos (
        monitor_id         INTEGER NOT NULL REFERENCES automacao_monitores(id) ON DELETE CASCADE,
        numero_controle    TEXT NOT NULL,
        assinatura         TEXT,
        data_encerramento  TEXT,
        situacao           TEXT,
        pontuacao          INTEGER,
        primeira_vez       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        ultima_vez         TEXT,
        PRIMARY KEY (monitor_id, numero_controle)
    );
    CREATE TABLE IF NOT EXISTS automacao_notificacoes (
        chave              TEXT PRIMARY KEY,
        monitor_id         INTEGER,
        numero_controle    TEXT,
        tipo               TEXT,
        criada_em          TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS travas (
        nome               TEXT PRIMARY KEY,
        dono               TEXT NOT NULL,
        adquirida_em       TEXT NOT NULL,
        expira_em          TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS worker_estado (
        id                 INTEGER PRIMARY KEY CHECK (id = 1),
        pid                INTEGER,
        maquina            TEXT,
        versao             TEXT,
        iniciado_em        TEXT,
        batimento          TEXT,
        status             TEXT,
        parar              INTEGER NOT NULL DEFAULT 0,
        mensagem           TEXT
    );
    CREATE TABLE IF NOT EXISTS worker_eventos (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        quando             TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        nivel              TEXT NOT NULL DEFAULT 'info',
        origem             TEXT,
        mensagem           TEXT
    );
"""

# v2.7 - Agente de IA no WhatsApp: confirmações pendentes (importar/modificar só com "SIM <código>"),
# interações registradas e pontuação de compatibilidade com o portfólio (0-100).
MIGRACOES[13] = """
    CREATE TABLE IF NOT EXISTS agente_confirmacoes (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        codigo             TEXT NOT NULL,
        numero             TEXT NOT NULL,
        acao               TEXT NOT NULL,
        parametros         TEXT,
        descricao          TEXT,
        criada_em          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        expira_em          TEXT NOT NULL,
        status             TEXT NOT NULL DEFAULT 'pendente'
                           CHECK (status IN ('pendente','confirmada','cancelada','expirada')),
        resultado          TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_agente_conf ON agente_confirmacoes(numero, status);
    CREATE TABLE IF NOT EXISTS agente_interacoes (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        quando             TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        numero             TEXT,
        mensagem_id        INTEGER,
        pergunta           TEXT,
        intencao           TEXT,
        parametros         TEXT,
        resposta           TEXT,
        provedor           TEXT,
        duracao_ms         INTEGER
    );
    CREATE TABLE IF NOT EXISTS radar_pontuacoes (
        numero_controle    TEXT PRIMARY KEY,
        pontuacao          INTEGER NOT NULL,
        metodo             TEXT NOT NULL,
        justificativa      TEXT,
        portfolio_hash     TEXT,
        calculada_em       TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
"""

# v2.8 - Cadastro de Automações: evolui os monitores da v2.7 (mesmas tabelas, sem duplicar a integração com o
# Radar): dados gerais, operadores de palavras-chave, regiões, situações, filtros financeiros, frequência de
# busca separada dos horários de envio, fuso horário, tipos de notificação, ações automáticas, oportunidades
# identificadas, fila de resumos e registro de destinatários notificados (consolidação entre automações).
MIGRACOES[14] = """
    ALTER TABLE automacao_monitores ADD COLUMN descricao TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN categoria TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN prioridade TEXT NOT NULL DEFAULT 'media';
    ALTER TABLE automacao_monitores ADD COLUMN operador TEXT NOT NULL DEFAULT 'ou';
    ALTER TABLE automacao_monitores ADD COLUMN regra_exclusao TEXT NOT NULL DEFAULT 'prioritaria';
    ALTER TABLE automacao_monitores ADD COLUMN regioes TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN situacoes TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN incluir_sigiloso INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE automacao_monitores ADD COLUMN min_itens INTEGER;
    ALTER TABLE automacao_monitores ADD COLUMN prazo_min_dias INTEGER;
    ALTER TABLE automacao_monitores ADD COLUMN dias_encerramento INTEGER NOT NULL DEFAULT 3;
    ALTER TABLE automacao_monitores ADD COLUMN horarios_envio TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN modo_envio TEXT NOT NULL DEFAULT 'imediato';
    ALTER TABLE automacao_monitores ADD COLUMN fuso TEXT NOT NULL DEFAULT 'America/Cuiaba';
    ALTER TABLE automacao_monitores ADD COLUMN tipos_notificacao TEXT NOT NULL
        DEFAULT 'nova,alta_prioridade,alteracao,republicacao,prazo,encerramento';
    ALTER TABLE automacao_monitores ADD COLUMN acoes TEXT NOT NULL DEFAULT 'registrar_radar,whatsapp';
    ALTER TABLE automacao_monitores ADD COLUMN proximo_resumo_diario TEXT;
    ALTER TABLE automacao_monitores ADD COLUMN oportunidades INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE automacao_monitores ADD COLUMN alertas_enviados INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE automacao_monitores ADD COLUMN ultimo_status TEXT;
    ALTER TABLE automacao_vistos ADD COLUMN classificacao TEXT;
    ALTER TABLE automacao_vistos ADD COLUMN alteracoes INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE automacao_vistos ADD COLUMN ultima_alteracao TEXT;
    ALTER TABLE automacao_vistos ADD COLUMN resumo TEXT;
    ALTER TABLE automacao_vistos ADD COLUMN oportunidade INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE automacao_execucoes ADD COLUMN fonte TEXT;
    ALTER TABLE automacao_execucoes ADD COLUMN descartados INTEGER;
    ALTER TABLE automacao_execucoes ADD COLUMN analises_ia INTEGER;
    ALTER TABLE automacao_execucoes ADD COLUMN falhas TEXT;
    ALTER TABLE automacao_notificacoes ADD COLUMN detalhe TEXT;
    ALTER TABLE radar_pontuacoes ADD COLUMN detalhes TEXT;
    CREATE INDEX IF NOT EXISTS ix_automacao_exec_data ON automacao_execucoes(iniciada_em);
    CREATE INDEX IF NOT EXISTS ix_automacao_vistos_op ON automacao_vistos(monitor_id, oportunidade);
    -- alertas aguardando o próximo horário de envio (modo "resumo")
    CREATE TABLE IF NOT EXISTS automacao_fila_alertas (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        monitor_id         INTEGER NOT NULL REFERENCES automacao_monitores(id) ON DELETE CASCADE,
        numero_controle    TEXT NOT NULL,
        tipo               TEXT NOT NULL,
        chave              TEXT NOT NULL UNIQUE,
        detalhe            TEXT,
        pontuacao          INTEGER,
        criado_em          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        enviado_em         TEXT
    );
    CREATE INDEX IF NOT EXISTS ix_automacao_fila_pend ON automacao_fila_alertas(monitor_id, enviado_em);
    -- quem já recebeu cada ocorrência (evita repetir a mesma licitação vinda de duas automações)
    CREATE TABLE IF NOT EXISTS automacao_entregas (
        numero             TEXT NOT NULL,
        numero_controle    TEXT NOT NULL,
        tipo               TEXT NOT NULL,
        assinatura         TEXT NOT NULL DEFAULT '',
        monitor_id         INTEGER,
        mensagem_id        INTEGER,
        quando             TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        PRIMARY KEY (numero, numero_controle, tipo, assinatura)
    );
    CREATE INDEX IF NOT EXISTS ix_automacao_entregas_nc ON automacao_entregas(numero_controle);
"""

# v2.9 - monitoramento de licitações pelos itens (produtos monitorados, cache completo de itens, correspondências)
MIGRACOES[15] = """
    CREATE TABLE IF NOT EXISTS radar_produtos (
        id                 INTEGER PRIMARY KEY AUTOINCREMENT,
        nome               TEXT NOT NULL UNIQUE COLLATE NOCASE,
        incluir            TEXT NOT NULL DEFAULT '',      -- termos equivalentes (um por linha ou ';')
        excluir            TEXT NOT NULL DEFAULT '',
        codigos            TEXT NOT NULL DEFAULT '',      -- CATMAT/CATSER opcionais
        correspondencia    TEXT NOT NULL DEFAULT 'qualquer' CHECK (correspondencia IN ('qualquer','todos','exata')),
        ativo              INTEGER NOT NULL DEFAULT 1,
        criado_em          TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    -- itens compatíveis encontrados (contratação × item × produto)
    CREATE TABLE IF NOT EXISTS radar_itens_match (
        numero_controle    TEXT NOT NULL,
        numero_item        INTEGER NOT NULL,
        produto_id         INTEGER NOT NULL REFERENCES radar_produtos(id) ON DELETE CASCADE,
        modo               TEXT NOT NULL DEFAULT '',      -- 'item (termo)', 'item (código)', 'objeto'
        termo              TEXT NOT NULL DEFAULT '',
        primeira_vez       TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        PRIMARY KEY (numero_controle, numero_item, produto_id)
    );
    CREATE INDEX IF NOT EXISTS ix_radar_itens_match_prod ON radar_itens_match(produto_id);
    -- estado do cache de itens de cada contratação (só lista completa vale como cache)
    ALTER TABLE radar_licitacoes ADD COLUMN itens_em TEXT;
    ALTER TABLE radar_licitacoes ADD COLUMN itens_completos INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE radar_licitacoes ADD COLUMN itens_ref TEXT;  -- data de atualização da fonte quando os itens foram lidos
    -- automações: produtos monitorados reaproveitados (sem duplicar palavras-chave) e onde pesquisar
    ALTER TABLE automacao_monitores ADD COLUMN produtos TEXT NOT NULL DEFAULT '';
    ALTER TABLE automacao_monitores ADD COLUMN modo_pesquisa TEXT NOT NULL DEFAULT 'objeto';
    ALTER TABLE automacao_vistos ADD COLUMN itens TEXT NOT NULL DEFAULT '';
"""

# v16 - Mapa de cotação: validade/data/frete por cotação, código de catálogo do item,
#       preços de referência (Radar/Compras.gov.br) e pedidos de cotação enviados aos fornecedores
MIGRACOES[16] = """
    ALTER TABLE cotacoes ADD COLUMN data_cotacao TEXT NOT NULL DEFAULT '';      -- AAAA-MM-DD ('' = não informado)
    ALTER TABLE cotacoes ADD COLUMN validade_ate TEXT NOT NULL DEFAULT '';      -- AAAA-MM-DD ('' = não informado)
    ALTER TABLE cotacoes ADD COLUMN frete_valor TEXT;                           -- frete informado (NULL = não informado)
    ALTER TABLE itens ADD COLUMN codigo_catalogo TEXT NOT NULL DEFAULT '';      -- CATMAT/CATSER (opcional)
    CREATE TABLE IF NOT EXISTS referencias_preco (
        item_id        INTEGER NOT NULL REFERENCES itens(id) ON DELETE CASCADE,
        fonte          TEXT NOT NULL,               -- 'compras' (preços homologados) | 'radar' (valores estimados)
        codigo         TEXT NOT NULL DEFAULT '',
        amostras       INTEGER NOT NULL DEFAULT 0,
        minimo         TEXT,
        mediana        TEXT,
        maximo         TEXT,
        detalhes       TEXT NOT NULL DEFAULT '',    -- JSON com as amostras usadas
        consultado_em  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        PRIMARY KEY (item_id, fonte)
    );
    CREATE TABLE IF NOT EXISTS pedidos_cotacao (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        licitacao_id   INTEGER NOT NULL REFERENCES licitacoes(id) ON DELETE CASCADE,
        fornecedor_id  INTEGER REFERENCES fornecedores(id) ON DELETE SET NULL,
        fornecedor     TEXT NOT NULL DEFAULT '',
        itens          TEXT NOT NULL DEFAULT '',    -- ids dos itens (JSON)
        prazo_resposta TEXT NOT NULL DEFAULT '',    -- AAAA-MM-DD
        canal          TEXT NOT NULL DEFAULT '',    -- arquivo | email | whatsapp
        arquivos       TEXT NOT NULL DEFAULT '',
        situacao       TEXT NOT NULL DEFAULT 'aguardando',  -- aguardando | respondido | cancelado
        criado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_pedidos_cotacao_lic ON pedidos_cotacao(licitacao_id);
"""

# v17 - Copiloto AtivaLICITEI: histórico local das conversas (opcional) e consumo de IA do Copiloto
MIGRACOES[17] = """
    CREATE TABLE IF NOT EXISTS copiloto_mensagens (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        modulo         TEXT NOT NULL DEFAULT '',
        licitacao_id   INTEGER,
        item_id        INTEGER,
        papel          TEXT NOT NULL CHECK (papel IN ('usuario', 'copiloto')),
        texto          TEXT NOT NULL DEFAULT '',
        origem         TEXT NOT NULL DEFAULT '',     -- local | ia:<provedor> | acao:<nome>
        tokens         INTEGER NOT NULL DEFAULT 0,
        criado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_copiloto_mensagens_data ON copiloto_mensagens(criado_em);
    CREATE TABLE IF NOT EXISTS copiloto_consumo (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        provedor       TEXT NOT NULL DEFAULT '',
        modelo         TEXT NOT NULL DEFAULT '',
        tokens         INTEGER NOT NULL DEFAULT 0,
        criado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
"""

# v3.2: credenciais das integrações criptografadas no SQLite (DPAPI + AES-256-GCM). Nenhuma coluna guarda o valor
# em texto puro; a chave mestra fica protegida pela DPAPI do usuário do Windows.
MIGRACOES[18] = """
    CREATE TABLE IF NOT EXISTS credenciais_api (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        provedor             TEXT NOT NULL,
        nome_credencial      TEXT NOT NULL,
        valor_criptografado  BLOB NOT NULL,
        metodo_criptografia  TEXT NOT NULL,
        versao_criptografia  INTEGER NOT NULL DEFAULT 1,
        ativo                INTEGER NOT NULL DEFAULT 1,
        origem               TEXT NOT NULL DEFAULT '',      -- cadastro | migracao:<mecanismo> | importacao
        criado_em            TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        atualizado_em        TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        ultimo_uso           TEXT,
        ultimo_teste         TEXT,
        status_conexao       TEXT NOT NULL DEFAULT '',
        UNIQUE (provedor, nome_credencial)
    );
    CREATE TABLE IF NOT EXISTS credenciais_chave_mestra (
        versao               INTEGER PRIMARY KEY,
        chave_protegida      BLOB NOT NULL,                 -- chave AES-256 protegida pela DPAPI (nunca em claro)
        metodo_protecao      TEXT NOT NULL,
        criado_em            TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE TABLE IF NOT EXISTS credenciais_eventos (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        provedor             TEXT NOT NULL DEFAULT '',
        nome_credencial      TEXT NOT NULL DEFAULT '',
        acao                 TEXT NOT NULL,                 -- cadastro, alteracao, exclusao, teste, migracao, falha...
        detalhe              TEXT NOT NULL DEFAULT '',      -- nunca contém o segredo
        criado_em            TEXT NOT NULL DEFAULT (datetime('now','localtime'))
    );
    CREATE INDEX IF NOT EXISTS ix_credenciais_eventos_data ON credenciais_eventos(criado_em);
"""

MIGRACOES[19] = """
    CREATE TABLE portfolio_categorias (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL COLLATE NOCASE UNIQUE,
        descricao TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE portfolio_itens (
        id INTEGER PRIMARY KEY,
        nome TEXT NOT NULL,
        tipo TEXT NOT NULL CHECK(tipo IN ('Produto', 'Serviço')),
        categoria_id INTEGER REFERENCES portfolio_categorias(id) ON DELETE RESTRICT,
        fornecedor_id INTEGER REFERENCES fornecedores(id) ON DELETE RESTRICT,
        marca TEXT NOT NULL DEFAULT '',
        modelo TEXT NOT NULL DEFAULT '',
        unidade TEXT NOT NULL DEFAULT '',
        compra TEXT,
        venda TEXT,
        imposto TEXT,
        ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0, 1)),
        dados TEXT NOT NULL DEFAULT '{}'
    );
    CREATE INDEX ix_portfolio_fornecedor ON portfolio_itens(fornecedor_id);
    CREATE INDEX ix_portfolio_categoria ON portfolio_itens(categoria_id);
"""

MIGRACOES[20] = """
    ALTER TABLE itens ADD COLUMN natureza TEXT NOT NULL DEFAULT '';
    ALTER TABLE itens ADD COLUMN referencias_portfolio TEXT NOT NULL DEFAULT '{}';
"""

MIGRACOES[21] = """
    ALTER TABLE fornecedores ADD COLUMN razao_social TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN cep TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN logradouro TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN numero TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN complemento TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN bairro TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN municipio TEXT NOT NULL DEFAULT '';
    ALTER TABLE fornecedores ADD COLUMN uf TEXT NOT NULL DEFAULT '';
"""

# v22: Backup e migração (exportar todos os dados para instalar o AtivaLICITEI em outro computador e importar lá).
# Só o histórico das operações; nenhuma senha ou credencial é registrada aqui.
MIGRACOES[22] = """
    CREATE TABLE IF NOT EXISTS backup_historico (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em      TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        operacao       TEXT NOT NULL DEFAULT 'exportacao',  -- exportacao | importacao
        arquivo        TEXT NOT NULL DEFAULT '',
        caminho        TEXT NOT NULL DEFAULT '',
        tamanho        INTEGER,
        sha256         TEXT NOT NULL DEFAULT '',
        versao_app     TEXT NOT NULL DEFAULT '',
        versao_banco   INTEGER,
        computador     TEXT NOT NULL DEFAULT '',
        criptografado  INTEGER NOT NULL DEFAULT 0,
        credenciais    INTEGER NOT NULL DEFAULT 0,             -- quantidade exportada/importada
        arquivos       INTEGER,
        resultado      TEXT NOT NULL DEFAULT 'concluido',      -- concluido | falha | cancelado
        mensagem       TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS ix_backup_historico_data ON backup_historico(criado_em);
"""

# v23 - Amplia os tipos de provedor e preserva os registros existentes.
MIGRACOES[23] = """
    CREATE TABLE provedores_ia_v23 (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        nome             TEXT NOT NULL,
        tipo             TEXT NOT NULL CHECK (tipo IN ('gemini', 'groq', 'openrouter', 'ollama', 'openai', 'anthropic', 'deepseek', 'nvidia')),
        endpoint         TEXT NOT NULL DEFAULT '',
        modelo           TEXT NOT NULL DEFAULT '',
        prioridade       INTEGER NOT NULL DEFAULT 1,
        ativo            INTEGER NOT NULL DEFAULT 0,
        modalidade       TEXT NOT NULL DEFAULT 'gratuita' CHECK (modalidade IN ('gratuita', 'paga', 'local')),
        pago_autorizado  INTEGER NOT NULL DEFAULT 0,
        limite_tokens_mes INTEGER,
        custo_entrada_1m TEXT,
        custo_saida_1m   TEXT,
        timeout          INTEGER NOT NULL DEFAULT 90,
        max_tentativas   INTEGER NOT NULL DEFAULT 2,
        max_tokens       INTEGER NOT NULL DEFAULT 8000,
        indisponivel_ate TEXT,
        ultimo_erro      TEXT NOT NULL DEFAULT '',
        limite_custo_mes TEXT                         -- US$ por mês; NULL = sem limite de gastos
    );
    INSERT INTO provedores_ia_v23
        SELECT * FROM provedores_ia;
    DROP TABLE provedores_ia;
    ALTER TABLE provedores_ia_v23 RENAME TO provedores_ia;
"""


# v24 - Habilita o provedor Qwen em instalações novas e existentes.
MIGRACOES[24] = """
    CREATE TABLE provedores_ia_v24 (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        nome             TEXT NOT NULL,
        tipo             TEXT NOT NULL CHECK (tipo IN ('gemini', 'groq', 'openrouter', 'ollama', 'openai', 'anthropic', 'deepseek', 'nvidia', 'qwen')),
        endpoint         TEXT NOT NULL DEFAULT '',
        modelo           TEXT NOT NULL DEFAULT '',
        prioridade       INTEGER NOT NULL DEFAULT 1,
        ativo            INTEGER NOT NULL DEFAULT 0,
        modalidade       TEXT NOT NULL DEFAULT 'gratuita' CHECK (modalidade IN ('gratuita', 'paga', 'local')),
        pago_autorizado  INTEGER NOT NULL DEFAULT 0,
        limite_tokens_mes INTEGER,
        custo_entrada_1m TEXT,
        custo_saida_1m   TEXT,
        timeout          INTEGER NOT NULL DEFAULT 90,
        max_tentativas   INTEGER NOT NULL DEFAULT 2,
        max_tokens       INTEGER NOT NULL DEFAULT 8000,
        indisponivel_ate TEXT,
        ultimo_erro      TEXT NOT NULL DEFAULT '',
        limite_custo_mes TEXT                         -- US$ por mês; NULL = sem limite de gastos
    );
    INSERT INTO provedores_ia_v24
        SELECT * FROM provedores_ia;
    DROP TABLE provedores_ia;
    ALTER TABLE provedores_ia_v24 RENAME TO provedores_ia;
"""


# v25 - Promove o perfil oficial NVIDIA NIM com os parâmetros de prototipagem.
MIGRACOES[25] = """
    UPDATE provedores_ia
       SET modelo = 'nvidia/nemotron-3.5-super-vl-120b-a12b',
           ativo = 1,
           modalidade = 'gratuita',
           prioridade = (SELECT MIN(prioridade) - 1 FROM provedores_ia),
           max_tokens = 16384,
           indisponivel_ate = NULL,
           ultimo_erro = ''
     WHERE tipo = 'nvidia'
       AND rtrim(endpoint, '/') = 'https://integrate.api.nvidia.com/v1'
       AND modelo = 'nvidia/nemotron-3-super-120b-a12b';
"""


# v26: Central de Conectividade e Modo Offline. Parâmetros, estado compartilhado entre o programa e o Worker e
# histórico de eventos (sem tokens, cabeçalhos ou URLs com parâmetros).
MIGRACOES[26] = """
    CREATE TABLE IF NOT EXISTS conectividade_config (
        chave  TEXT PRIMARY KEY,
        valor  TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS conectividade_estado (
        servico        TEXT PRIMARY KEY,               -- internet, pncp, compras, ia:<id>, evolution...
        estado         TEXT NOT NULL,
        latencia_ms    INTEGER,
        tipo_falha     TEXT NOT NULL DEFAULT '',
        mensagem       TEXT NOT NULL DEFAULT '',
        verificado_ts  REAL NOT NULL,                  -- epoch (time.time()) da verificação
        verificado_em  TEXT NOT NULL,
        processo       TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS conectividade_eventos (
        id            INTEGER PRIMARY KEY AUTOINCREMENT,
        criado_em     TEXT NOT NULL DEFAULT (datetime('now','localtime')),
        servico       TEXT NOT NULL,
        estado        TEXT NOT NULL,
        latencia_ms   INTEGER,
        tipo_falha    TEXT NOT NULL DEFAULT '',
        recuperacao   INTEGER NOT NULL DEFAULT 0,
        mensagem      TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS ix_conectividade_eventos_data ON conectividade_eventos(criado_em);
"""

VERSAO_ATUAL = max(MIGRACOES)

CONFIG_PADRAO = {
    "impostos_padrao": "",          # percentuais padrão para novos itens (vazio = não preencher)
    "margem_padrao": "",
    "margem_minima_padrao": "",
    "empresa": "",
    "licitacao_ativa": "",
    "modelo_criado": "0",
    # estratégia de lances definida na base de conhecimento (alteráveis pelo administrador)
    "lance_margem_ideal": "30",
    "lance_margem_competitivo": "20",
    "margem_minima_referencia": "10",
    "ia_base_conhecimento": "",     # vazio = texto padrão (conhecimento_ia.BASE_PADRAO)
}


# --------------------------------------------------------------------------
# Conexão
# --------------------------------------------------------------------------

def _garantir_pastas():
    for pasta in (DB_DIR, EXPORT_DIR, BACKUP_DIR):
        os.makedirs(pasta, exist_ok=True)


def inicializar(caminho: str = None, *, criar_modelo: bool = False) -> sqlite3.Connection:
    """Abre (ou cria) o banco, aplica migrações pendentes e dados iniciais."""
    global _conexao, _caminho
    _garantir_pastas()
    if caminho:
        _caminho = caminho
    caminho_atual = Path(_caminho)
    caminho_atual.parent.mkdir(parents=True, exist_ok=True)
    if caminho_atual == get_db_path(criar=False) and not caminho_atual.exists():
        legado = legacy_db_path()
        if legado.is_file() and legado.stat().st_size:
            _publicar_copia_sqlite(legado, caminho_atual)
    existia = caminho_atual.exists() and caminho_atual.stat().st_size > 0

    con = conectar(_caminho)
    try:
        _modo_wal(con)
        with con:
            con.execute("BEGIN IMMEDIATE")
            versao = con.execute("PRAGMA user_version").fetchone()[0]
            if versao > VERSAO_ATUAL:
                raise sqlite3.DatabaseError("O banco foi atualizado por uma versão mais recente do AtivaLICITEI.")
            if (existia or versao > 0) and versao < VERSAO_ATUAL:
                _backup_antes_migracao(caminho_atual)

            for numero, script in sorted(MIGRACOES.items()):
                if numero <= versao:
                    continue
                trecho = ""
                for linha in script.splitlines(keepends=True):
                    trecho += linha
                    if sqlite3.complete_statement(trecho):
                        con.execute(trecho)
                        trecho = ""
                if trecho.strip() and any(l.strip() and not l.lstrip().startswith("--")
                                          for l in trecho.splitlines()):
                    raise sqlite3.DatabaseError(f"SQL incompleto na migração v{numero}.")
                con.execute(f"PRAGMA user_version = {numero}")

            con.executemany("INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES (?, ?)", CONFIG_PADRAO.items())
    except BaseException:
        con.close()
        raise

    _conexao = con
    _semear_tipos_despesa(con)
    _semear_provedores_ia(con, permitir_legado=existia)
    for tipo in ("anthropic", "deepseek", "nvidia", "qwen"):
        _garantir_provedor(con, tipo)
    if criar_modelo:  # instalação limpa: banco vazio, sem dados comerciais de exemplo
        _criar_licitacao_modelo(con)
    return con


def conectar(caminho: str = None) -> sqlite3.Connection:
    """Nova conexão com as opções do sistema. O banco é usado ao mesmo tempo pela interface e pelo Worker
    (outro processo): espera até 30 s por um bloqueio em vez de falhar na hora (busy_timeout)."""
    con = sqlite3.connect(caminho or _caminho, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 30000")
    _modo_wal(con)
    return con


def _modo_wal(con) -> None:
    """WAL: leitores não bloqueiam o gravador (interface + Worker). Persistente no arquivo do banco.

    Sem WAL (modo DELETE, que a importação de backup grava no arquivo), a gravação de uma busca grande do Radar em
    segundo plano bloqueia as leituras da interface por até 30 s: as telas param de responder. Por isso o modo é
    conferido em toda conexão; se outra conexão aberta impedir a troca, a próxima tenta de novo."""
    try:
        modo = con.execute("PRAGMA journal_mode").fetchone()[0]
        if str(modo).lower() != "wal":
            con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.DatabaseError:
        pass  # sistemas de arquivos sem suporte (ex.: rede) ou banco ocupado: segue no modo atual


_local = threading.local()


def conexao() -> sqlite3.Connection:
    """Conexão da thread atual. A thread principal usa a conexão do programa; outras threads (consultas em
    segundo plano, Worker) recebem uma conexão própria, pois o sqlite3 não compartilha conexões entre threads."""
    if _conexao is None:
        inicializar()
    if threading.current_thread() is threading.main_thread():
        return _conexao
    con = getattr(_local, "con", None)
    if con is None or getattr(_local, "caminho", None) != _caminho:
        con = conectar(_caminho)
        _local.con, _local.caminho = con, _caminho
    return con


def caminho_banco() -> str:
    return _caminho


def fechar():
    global _conexao
    if _conexao is not None:
        _conexao.close()
        _conexao = None


# --------------------------------------------------------------------------
# Configurações
# --------------------------------------------------------------------------

def obter_config(chave: str, padrao: str = "") -> str:
    linha = conexao().execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    if linha is None or linha["valor"] is None:
        return padrao
    return linha["valor"]


def salvar_config(chave: str, valor) -> None:
    con = conexao()
    with con:
        con.execute(
            "INSERT INTO configuracoes (chave, valor) VALUES (?, ?) "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
            (chave, "" if valor is None else str(valor)),
        )


# --------------------------------------------------------------------------
# Dados iniciais
# --------------------------------------------------------------------------

LICITACAO_MODELO = {
    "numero": "MODELO-001",
    "orgao": "Licitação modelo (substitua pelos dados reais)",
    "objeto": "Painéis interativos, painel LED outdoor e serviços de manutenção, suporte técnico e gestão operacional",
    "municipio": "",
    "status": "Em análise",
    "valor_maximo_global": "706080.18",
    "observacoes": "Licitação de exemplo criada automaticamente. Preencha cotações, custos, impostos e margens com informações reais.",
}

ITENS_MODELO = [
    ("01", "Painel interativo móvel 65″", "un", "2", "17920.83"),
    ("02", "Painel interativo 86″", "un", "4", "30914.62"),
    ("03", "Painel LED outdoor 3 × 4 metros", "un", "2", "132625.00"),
    ("04", "Manutenção preventiva, corretiva e suporte técnico", "mês", "12", "23444.17"),
]


def _criar_licitacao_modelo(con: sqlite3.Connection) -> None:
    """Cria a licitação modelo apenas uma vez e só se o banco não tiver licitações."""
    if obter_config("modelo_criado") == "1":
        return
    existentes = con.execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0]
    with con:
        if existentes == 0:
            m = LICITACAO_MODELO
            cur = con.execute(
                "INSERT INTO licitacoes (numero, orgao, objeto, municipio, status, valor_maximo_global, observacoes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (m["numero"], m["orgao"], m["objeto"], m["municipio"], m["status"],
                 m["valor_maximo_global"], m["observacoes"]),
            )
            lic_id = cur.lastrowid
            for numero, desc, unidade, qtd, teto in ITENS_MODELO:
                cur = con.execute(
                    "INSERT INTO itens (licitacao_id, numero_item, descricao, unidade, quantidade, valor_max_unit) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (lic_id, numero, desc, unidade, qtd, teto),
                )
                con.execute("INSERT INTO custos (item_id) VALUES (?)", (cur.lastrowid,))
                con.execute("INSERT INTO precificacao (item_id) VALUES (?)", (cur.lastrowid,))
            con.execute("UPDATE configuracoes SET valor = ? WHERE chave = 'licitacao_ativa'", (str(lic_id),))
        con.execute("UPDATE configuracoes SET valor = '1' WHERE chave = 'modelo_criado'")


# --------------------------------------------------------------------------
# Backup e estatísticas
# --------------------------------------------------------------------------

def _publicar_copia_sqlite(origem: Path, destino: Path) -> bool:
    """Publica a cópia consistente somente após terminar e sem sobrescrever."""
    with tempfile.TemporaryDirectory(dir=destino.parent) as pasta:
        temporario = Path(pasta) / "copia.sqlite3"
        from contextlib import closing

        with closing(sqlite3.connect(origem.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)) as fonte:
            with closing(sqlite3.connect(temporario)) as copia:
                fonte.backup(copia)
        try:
            if os.name == "nt":
                os.rename(temporario, destino)
            else:
                os.link(temporario, destino)
        except FileExistsError:
            return False
    return True


def _backup_antes_migracao(origem: Path) -> Path:
    pasta = Path(BACKUP_DIR)
    pasta.mkdir(parents=True, exist_ok=True)
    horario = datetime.now()
    while True:
        destino = pasta / f"backup_{horario:%Y%m%d_%H%M%S}.sqlite3"
        if _publicar_copia_sqlite(origem, destino):
            break
        horario += timedelta(seconds=1)
    backups = sorted(p for p in pasta.iterdir() if p.is_file()
                     and re.fullmatch(r"backup_\d{8}_\d{6}\.sqlite3", p.name))
    for antigo in backups[:-10]:
        antigo.unlink(missing_ok=True)
    return destino


def fazer_backup(destino: str = None) -> str:
    """Cópia consistente do banco (API de backup do SQLite). Retorna o caminho gerado."""
    if not destino:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        destino = os.path.join(BACKUP_DIR, f"ativalicitei_{datetime.now():%Y%m%d_%H%M%S}.db")
    alvo = sqlite3.connect(destino)
    try:
        conexao().backup(alvo)
    finally:
        alvo.close()
    return destino


#: tipos criados por módulos posteriores (código definido na hora, sem colidir com os existentes)
TIPOS_EXTRAS = (
    ("deslocamento", "Logística e deslocamento", "operacional", "personalizado", "valor_total", "licitacao", 0),
)


def _semear_tipos_despesa(con) -> None:
    """Garante os tipos iniciais (sem duplicar por chave, código ou descrição)."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tipos_despesa'").fetchone():
        return
    with con:
        for t in TIPOS_INICIAIS:
            con.execute(_sql_tipo(t))
        for chave, desc, cat, mod, base, apl, ess in TIPOS_EXTRAS:
            if con.execute("SELECT 1 FROM tipos_despesa WHERE chave = ? OR lower(descricao) = lower(?)",
                           (chave, desc)).fetchone():
                continue
            nums = [int(r[0]) for r in con.execute("SELECT codigo FROM tipos_despesa") if str(r[0]).isdigit()]
            codigo = f"{(max(nums) + 1) if nums else 1:02d}"
            con.execute("INSERT INTO tipos_despesa (chave, codigo, descricao, categoria, modalidade, base_calculo, "
                        "aplicacao, essencial) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (chave, codigo, desc, cat, mod, base, apl, ess))


def _semear_provedores_ia(con, *, permitir_legado: bool = True) -> None:
    """Cria os 5 provedores de IA na primeira execução. A configuração anterior do ChatGPT é preservada:
    quem já tinha a chave da OpenAI cadastrada continua com ela ativa (autorização dada antes)."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='provedores_ia'").fetchone():
        return
    if con.execute("SELECT COUNT(*) FROM provedores_ia").fetchone()[0]:
        return
    import ia_provedores as IP
    import segredos

    def cfg(chave, padrao):
        r = con.execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
        return (r[0] if r and r[0] else padrao)

    try:
        tinha_openai = permitir_legado and bool(segredos.obter("openai"))
    except Exception:  # noqa: BLE001
        tinha_openai = False
    with con:
        for tipo, d in IP.PADROES.items():
            modelo, timeout, tokens = d["modelo"], d.get("timeout", 90), d.get("max_tokens", 8000)
            ativo, pago = d["ativo"], 0
            if tipo == "openai":
                modelo = cfg("ia_modelo", modelo)
                timeout, tokens = int(cfg("ia_timeout", 90)), int(cfg("ia_max_tokens", 8000))
                ativo = pago = 1 if tinha_openai else 0
            con.execute("INSERT INTO provedores_ia (nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, "
                        "pago_autorizado, timeout, max_tentativas, max_tokens, custo_entrada_1m, custo_saida_1m) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (d["nome"], tipo, d["endpoint"], modelo, d["prioridade"], ativo, d["modalidade"], pago,
                         timeout, 2, tokens, d.get("custo_entrada_1m"), d.get("custo_saida_1m")))
        if tinha_openai and not con.execute("SELECT 1 FROM configuracoes WHERE chave='ia_nuvem_autorizada'").fetchone():
            con.execute("INSERT INTO configuracoes (chave, valor) VALUES ('ia_nuvem_autorizada', '1')")


def _garantir_provedor(con, tipo) -> None:
    """Inclui um provedor novo uma vez, mesmo em instalações existentes."""
    import ia_provedores as IP

    d = IP.PADROES[tipo]
    marcador = "ia_claude_semeado" if tipo == "anthropic" else f"ia_{tipo}_semeado"
    with con:
        criado = con.execute(
            "INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES (?, '1')", (marcador,)
        ).rowcount
        if criado and not con.execute("SELECT 1 FROM provedores_ia WHERE tipo=?", (tipo,)).fetchone():
            if tipo == "nvidia":
                prox = con.execute("SELECT COALESCE(MIN(prioridade), 1) - 1 FROM provedores_ia").fetchone()[0]
            else:
                prox = con.execute("SELECT COALESCE(MAX(prioridade), 0) + 1 FROM provedores_ia").fetchone()[0]
            con.execute("INSERT INTO provedores_ia (nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, "
                        "pago_autorizado, timeout, max_tentativas, max_tokens, custo_entrada_1m, custo_saida_1m) "
                        "VALUES (?,?,?,?,?,?,?,0,?,2,?,?,?)",
                        (d["nome"], tipo, d["endpoint"], d["modelo"], prox, d["ativo"], d["modalidade"], d.get("timeout", 90),
                         d.get("max_tokens", 8000), d.get("custo_entrada_1m"), d.get("custo_saida_1m")))


def marcar_analises_desatualizadas(licitacao_id=None, item_id=None) -> None:
    """Marca como desatualizadas as análises de uma licitação (após alteração de custos/dados)."""
    con = conexao()
    if licitacao_id is None and item_id is not None:
        r = con.execute("SELECT licitacao_id FROM itens WHERE id = ?", (item_id,)).fetchone()
        licitacao_id = r[0] if r else None
    if licitacao_id is None:
        return
    with con:
        con.execute("UPDATE analises SET desatualizada = 1 WHERE licitacao_id = ?", (licitacao_id,))


def estatisticas() -> dict:
    con = conexao()
    contar = lambda tabela: con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]  # noqa: E731
    tamanho = os.path.getsize(_caminho) if os.path.exists(_caminho) else 0
    return {
        "caminho": _caminho,
        "licitacoes": contar("licitacoes"),
        "itens": contar("itens"),
        "fornecedores": contar("fornecedores"),
        "tamanho_kb": tamanho / 1024,
        "versao": con.execute("PRAGMA user_version").fetchone()[0],
    }
