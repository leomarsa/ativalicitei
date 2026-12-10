"""
database.py - Conexão, criação/migração do banco SQLite, dados iniciais e backup.

O banco fica em  <pasta do programa>\\database\\ativalicitei.db  e é criado
automaticamente na primeira execução. As alterações de estrutura são feitas
por migrações numeradas (PRAGMA user_version): um banco existente nunca é
recriado, apenas atualizado - e antes de qualquer migração é feita uma cópia
de segurança em backups\\.

Valores monetários e percentuais são gravados como TEXTO (representação exata
do Decimal). NULL significa "não informado" e é diferente de "0".
"""

import os
import shutil
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "database")
DB_PATH = os.path.join(DB_DIR, "ativalicitei.db")
EXPORT_DIR = os.path.join(BASE_DIR, "exports")
BACKUP_DIR = os.path.join(BASE_DIR, "backups")
ASSETS_DIR = os.path.join(BASE_DIR, "assets")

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
    for pasta in (DB_DIR, EXPORT_DIR, BACKUP_DIR, ASSETS_DIR):
        os.makedirs(pasta, exist_ok=True)


def inicializar(caminho: str = None, *, criar_modelo: bool = False) -> sqlite3.Connection:
    """Abre (ou cria) o banco, aplica migrações pendentes e dados iniciais."""
    global _conexao, _caminho
    _garantir_pastas()
    if caminho:
        _caminho = caminho
    os.makedirs(os.path.dirname(_caminho), exist_ok=True)
    existia = os.path.exists(_caminho) and os.path.getsize(_caminho) > 0

    con = sqlite3.connect(_caminho)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")

    versao = con.execute("PRAGMA user_version").fetchone()[0]
    if existia and versao < VERSAO_ATUAL:
        con.close()
        _copiar_backup(f"antes_migracao_v{versao}")
        con = sqlite3.connect(_caminho)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")

    for numero in sorted(MIGRACOES):
        if numero > versao:
            with con:
                con.executescript(MIGRACOES[numero])
                con.execute(f"PRAGMA user_version = {int(numero)}")

    with con:
        for chave, valor in CONFIG_PADRAO.items():
            con.execute("INSERT OR IGNORE INTO configuracoes (chave, valor) VALUES (?, ?)", (chave, valor))

    _conexao = con
    _semear_tipos_despesa(con)
    _semear_provedores_ia(con, permitir_legado=existia)
    if criar_modelo:
        _criar_licitacao_modelo(con)
    return con


def conexao() -> sqlite3.Connection:
    if _conexao is None:
        inicializar()
    return _conexao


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

def _copiar_backup(sufixo: str) -> str:
    os.makedirs(BACKUP_DIR, exist_ok=True)
    destino = os.path.join(BACKUP_DIR, f"ativalicitei_{datetime.now():%Y%m%d_%H%M%S}_{sufixo}.db")
    shutil.copy2(_caminho, destino)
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
            modelo, timeout, tokens = d["modelo"], 90, 8000
            ativo, pago = d["ativo"], 0
            if tipo == "openai":
                modelo = cfg("ia_modelo", modelo)
                timeout, tokens = int(cfg("ia_timeout", 90)), int(cfg("ia_max_tokens", 8000))
                ativo = pago = 1 if tinha_openai else 0
            con.execute("INSERT INTO provedores_ia (nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, "
                        "pago_autorizado, timeout, max_tentativas, max_tokens) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (d["nome"], tipo, d["endpoint"], modelo, d["prioridade"], ativo, d["modalidade"], pago,
                         timeout, 2, tokens))
        if tinha_openai and not con.execute("SELECT 1 FROM configuracoes WHERE chave='ia_nuvem_autorizada'").fetchone():
            con.execute("INSERT INTO configuracoes (chave, valor) VALUES ('ia_nuvem_autorizada', '1')")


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

