"""
Dashboard — indicadores internos, prazos, Radar, central de alertas, configurações e cache (SQLite).

Roda na thread da interface (database.conexao()). Todos os números vêm do banco e do motor de cálculo em
Python (calculos / cotacoes): nada é estimado, nada é inventado. Um valor desconhecido fica None e a tela
mostra "Dado indisponível" — nunca zero.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, Optional

import database
from calculos import ZERO, de_db

# ==========================================================================
# Configurações do painel (tabela dashboard_config)
# ==========================================================================

CONFIG_PADRAO = {
    "mostrar_clima": "1", "mostrar_relogio": "1", "mostrar_dolar": "1", "mostrar_etapas": "1",
    "mostrar_insights": "1", "alertas_ativos": "1",
    "usuario": "",                    # nome na saudação (vazio = usuário do Windows)
    "cidade": "", "uf": "",           # vazio = cidade da empresa (Dados da empresa) ou Cuiabá/MT
    "fuso": "America/Cuiaba",
    "fonte_cambio": "awesomeapi",     # awesomeapi (mercado) | ptax (Banco Central)
    "int_relogio": "1", "int_indicadores": "300", "int_agenda": "60", "int_dolar": "300",
    "int_clima": "1800", "int_radar": "3600",   # segundos
    "radar_sincronizar": "1",         # refaz a última consulta do Radar no intervalo (só se já houve consulta)
    "alerta_dias": "7",               # prazos a partir de quantos dias geram alerta
    "recentes": "8",                  # linhas em "Minhas licitações recentes"
    # internos (não aparecem na tela de configuração)
    "geo_chave": "", "geo_lat": "", "geo_lon": "", "geo_fuso": "",
}
LIMITES_INTERVALO = {"int_relogio": (1, 60), "int_indicadores": (30, 3600), "int_agenda": (30, 3600),
                     "int_dolar": (60, 86400), "int_clima": (600, 86400), "int_radar": (900, 86400)}
INTERNOS = ("geo_chave", "geo_lat", "geo_lon", "geo_fuso")


def _con():
    return database.conexao()


def obter(chave: str) -> str:
    r = _con().execute("SELECT valor FROM dashboard_config WHERE chave = ?", (chave,)).fetchone()
    if r is None or r["valor"] is None:
        return CONFIG_PADRAO.get(chave, "")
    return r["valor"]


def salvar(chave: str, valor) -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO dashboard_config (chave, valor) VALUES (?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (chave, "" if valor is None else str(valor)))


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def inteiro(chave: str) -> int:
    padrao = int(CONFIG_PADRAO.get(chave) or 0)
    try:
        v = int(str(obter(chave)).strip())
    except ValueError:
        return padrao
    lo, hi = LIMITES_INTERVALO.get(chave, (1, 10 ** 6))
    return min(max(v, lo), hi)


def restaurar_padroes() -> None:
    con = _con()
    with con:
        con.execute(f"DELETE FROM dashboard_config WHERE chave NOT IN ({','.join('?' * len(INTERNOS))})", INTERNOS)


# ==========================================================================
# Cache das fontes externas (último valor válido + última falha)
# ==========================================================================

def cache(fonte: str) -> dict:
    r = _con().execute("SELECT * FROM dashboard_cache WHERE fonte = ?", (fonte,)).fetchone()
    if not r:
        return {"dados": None, "obtido_em": None, "erro": None, "erro_em": None}
    try:
        dados = json.loads(r["dados"]) if r["dados"] else None
    except ValueError:
        dados = None
    return {"dados": dados, "obtido_em": r["obtido_em"], "erro": r["erro"], "erro_em": r["erro_em"]}


def cache_sucesso(fonte: str, dados: dict, quando: datetime = None) -> None:
    quando = (quando or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    con = _con()
    with con:
        con.execute("INSERT INTO dashboard_cache (fonte, dados, obtido_em, erro, erro_em) VALUES (?, ?, ?, NULL, NULL) "
                    "ON CONFLICT(fonte) DO UPDATE SET dados = excluded.dados, obtido_em = excluded.obtido_em, "
                    "erro = NULL, erro_em = NULL", (fonte, json.dumps(dados, ensure_ascii=False), quando))


def cache_falha(fonte: str, erro: str, quando: datetime = None) -> None:
    quando = (quando or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    erro = re.sub(r"(?i)(token|key|chave)=\S+", r"\1=***", str(erro))[:300]
    con = _con()
    with con:
        con.execute("INSERT INTO dashboard_cache (fonte, erro, erro_em) VALUES (?, ?, ?) "
                    "ON CONFLICT(fonte) DO UPDATE SET erro = excluded.erro, erro_em = excluded.erro_em",
                    (fonte, erro, quando))


def desatualizado(c: dict, intervalo_s: int, agora: datetime = None) -> bool:
    """Valor antigo: houve falha depois dele ou passou mais de 2 intervalos desde a obtenção."""
    if not c.get("obtido_em"):
        return True
    agora = agora or datetime.now()
    obtido = _dt(c["obtido_em"])
    if c.get("erro_em") and _dt(c["erro_em"]) and obtido and _dt(c["erro_em"]) > obtido:
        return True
    return obtido is None or (agora - obtido).total_seconds() > 2 * intervalo_s


# ==========================================================================
# Local do clima / relógio
# ==========================================================================

def local_clima() -> dict:
    """Cidade/UF do painel: configuração > endereço da empresa > Cuiabá/MT."""
    import dashboard_api as A
    cidade, uf = obter("cidade").strip(), obter("uf").strip().upper()
    lat = lon = None
    if not cidade:
        try:
            emp = _con().execute("SELECT municipio, uf, latitude, longitude FROM empresa WHERE id = 1").fetchone()
        except Exception:  # noqa: BLE001 - banco sem a tabela (versões antigas)
            emp = None
        if emp and (emp["municipio"] or "").strip():
            cidade, uf = emp["municipio"].strip(), (emp["uf"] or "").strip().upper()
            lat, lon = _float(emp["latitude"]), _float(emp["longitude"])
        else:
            cidade, uf = A.CIDADE_PADRAO, A.UF_PADRAO
    chave = f"{cidade}|{uf}".lower()
    if lat is None and obter("geo_chave") == chave:
        lat, lon = _float(obter("geo_lat")), _float(obter("geo_lon"))
    if lat is None and chave == f"{A.CIDADE_PADRAO}|{A.UF_PADRAO}".lower():
        lat, lon = A.COORD_PADRAO
    return {"cidade": cidade, "uf": uf, "latitude": lat, "longitude": lon, "chave": chave,
            "fuso": obter("fuso") or A.FUSO_PADRAO}


def salvar_geocodificacao(chave: str, geo: dict) -> None:
    salvar("geo_chave", chave)
    salvar("geo_lat", geo["latitude"])
    salvar("geo_lon", geo["longitude"])
    salvar("geo_fuso", geo.get("fuso") or "")


def nome_usuario() -> str:
    nome = obter("usuario").strip()
    if nome:
        return nome
    import getpass
    try:
        bruto = getpass.getuser()
    except Exception:  # noqa: BLE001
        return ""
    return bruto.split(".")[0].split("_")[0].capitalize() if bruto else ""


def nome_empresa() -> str:
    try:
        r = _con().execute("SELECT nome_fantasia, razao_social FROM empresa WHERE id = 1").fetchone()
    except Exception:  # noqa: BLE001
        r = None
    if r and ((r["nome_fantasia"] or "").strip() or (r["razao_social"] or "").strip()):
        return (r["nome_fantasia"] or r["razao_social"]).strip()
    return database.obter_config("empresa", "")


# ==========================================================================
# Etapas
# ==========================================================================

ETAPAS = ("Cadastro", "Cotação", "Análise de viabilidade", "Aguardando disputa", "Proposta enviada", "Em disputa",
          "Adjudicada", "Homologada", "Contratada", "Perdida", "Desistência", "Cancelada / arquivada")
EM_ANALISE = ("Cadastro", "Cotação", "Análise de viabilidade")
ENVIADAS = ("Proposta enviada", "Em disputa")
ENCERRADAS = ("Perdida", "Desistência", "Cancelada / arquivada")
STATUS_ETAPA = {"Em análise": "Cadastro", "Em cotação": "Cotação", "Análise de viabilidade": "Análise de viabilidade",
                "Aguardando disputa": "Aguardando disputa", "Proposta enviada": "Proposta enviada",
                "Em disputa": "Em disputa", "Ganha": "Adjudicada", "Adjudicada": "Adjudicada",
                "Homologada": "Homologada", "Contratada": "Contratada", "Perdida": "Perdida",
                "Desistência": "Desistência", "Cancelada": "Cancelada / arquivada",
                "Arquivada": "Cancelada / arquivada"}


def etapa_de(status: str, tem_analise: bool = False) -> str:
    """Mapeia o status gravado para a etapa do painel, sem alterar o registro. Uma licitação 'Em cotação' que
    já tem análise de viabilidade salva (e não desatualizada) aparece na etapa 'Análise de viabilidade'."""
    etapa = STATUS_ETAPA.get(status or "", "Cadastro")
    if etapa == "Cotação" and tem_analise:
        return "Análise de viabilidade"
    return etapa


# ==========================================================================
# Prazos
# ==========================================================================

TIPOS_PRAZO = {"proposta": "Limite de propostas", "sessao": "Abertura da sessão", "esclarecimento": "Esclarecimentos",
               "impugnacao": "Impugnação", "documentos": "Entrega de documentos", "outro": "Outro prazo",
               "validade": "Validade da cotação"}


def faixa_prazo(restante_s: float) -> str:
    """encerrado | critico (≤ 24 h) | urgente (≤ 3 dias) | atencao (≤ 7 dias) | normal."""
    if restante_s <= 0:
        return "encerrado"
    if restante_s <= 86400:
        return "critico"
    if restante_s <= 3 * 86400:
        return "urgente"
    if restante_s <= 7 * 86400:
        return "atencao"
    return "normal"


NOME_FAIXA = {"encerrado": "Encerrado", "critico": "Menos de 24 h", "urgente": "Até 3 dias", "atencao": "Até 7 dias",
              "normal": "No prazo"}


def tempo_restante(restante_s: float) -> str:
    if restante_s <= 0:
        passado = -restante_s
        if passado < 3600:
            return "Encerrado agora"
        if passado < 86400:
            return f"Encerrado há {int(passado // 3600)} h"
        d = int(passado // 86400)
        return f"Encerrado há {d} dia{'s' if d > 1 else ''}"
    if restante_s < 3600:
        return f"Faltam {max(1, int(restante_s // 60))} min"
    if restante_s < 86400:
        return f"Faltam {int(restante_s // 3600)} h"
    d = int(restante_s // 86400)
    return f"Falta{'m' if d > 1 else ''} {d} dia{'s' if d > 1 else ''}"


def _dt(texto) -> Optional[datetime]:
    if not texto:
        return None
    if isinstance(texto, datetime):
        return texto.replace(tzinfo=None)
    t = str(texto).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(t[:len(datetime(2000, 1, 1).strftime(fmt))], fmt)
        except ValueError:
            continue
    return None


def data_validade(texto: str) -> Optional[datetime]:
    """Validade de cotação somente quando for uma data explícita (dd/mm/aaaa ou aaaa-mm-dd).
    Textos como '60 dias' não têm data de início registrada e por isso não são convertidos."""
    t = (texto or "").strip()
    m = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", t)
    try:
        if m:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), 23, 59)
        m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
        if m:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), 23, 59)
    except ValueError:
        return None
    return None


def listar_prazos_cadastrados(licitacao_id=None) -> list:
    sql = "SELECT * FROM prazos" + (" WHERE licitacao_id = ?" if licitacao_id else "") + " ORDER BY data_hora"
    return [dict(r) for r in _con().execute(sql, (licitacao_id,) if licitacao_id else ())]


def salvar_prazo(d: dict) -> int:
    tipo = d.get("tipo") if d.get("tipo") in TIPOS_PRAZO else "outro"
    quando = _dt(d.get("data_hora"))
    if quando is None:
        raise ValueError("Data/hora inválida.")
    vals = (int(d["licitacao_id"]), tipo, quando.strftime("%Y-%m-%d %H:%M"), (d.get("descricao") or "").strip(),
            1 if d.get("concluido") else 0)
    con = _con()
    with con:
        if d.get("id"):
            con.execute("UPDATE prazos SET licitacao_id=?, tipo=?, data_hora=?, descricao=?, concluido=? WHERE id=?",
                        vals + (int(d["id"]),))
            return int(d["id"])
        return con.execute("INSERT INTO prazos (licitacao_id, tipo, data_hora, descricao, concluido) "
                           "VALUES (?, ?, ?, ?, ?)", vals).lastrowid


def excluir_prazo(pid: int) -> None:
    con = _con()
    with con:
        con.execute("DELETE FROM prazos WHERE id = ?", (pid,))


# ==========================================================================
# Coleta dos indicadores
# ==========================================================================

@dataclass
class Prazo:
    chave: str
    licitacao_id: int
    numero: str
    objeto: str
    orgao: str
    tipo: str
    quando: datetime
    hora_informada: bool
    descricao: str = ""
    prazo_id: Optional[int] = None


@dataclass
class Painel:
    gerado_em: datetime
    licitacoes: list = field(default_factory=list)      # dicts com lic, resumo, etapa, completo...
    etapas: dict = field(default_factory=dict)          # etapa -> [ids]
    em_analise: list = field(default_factory=list)
    valor_analise: Optional[Decimal] = None
    valor_analise_sem_teto: int = 0
    enviadas: list = field(default_factory=list)
    lucro: Optional[Decimal] = None
    lucro_ids: list = field(default_factory=list)
    lucro_excluidas: int = 0
    prazos: list = field(default_factory=list)          # [Prazo] futuros + encerrados recentes
    recentes: list = field(default_factory=list)
    radar: dict = field(default_factory=dict)


def _ultimas_analises() -> dict:
    sql = ("SELECT a.licitacao_id, a.classificacao, a.desatualizada FROM analises a "
           "JOIN (SELECT licitacao_id, MAX(id) AS mid FROM analises GROUP BY licitacao_id) u ON u.mid = a.id")
    res = {}
    for r in _con().execute(sql):
        from calculos_viabilidade import normalizar_classificacao
        res[r["licitacao_id"]] = {"classificacao": normalizar_classificacao(r["classificacao"]),
                                  "desatualizada": bool(r["desatualizada"])}
    return res


def _radar_por_licitacao() -> dict:
    """licitacao_id -> registro do Radar (cópia oficial), pelo vínculo ou pelo número de controle."""
    res = {}
    try:
        for r in _con().execute(
                "SELECT r.*, l.id AS lid FROM licitacoes l JOIN radar_licitacoes r "
                "ON r.licitacao_id = l.id OR (l.numero_controle_pncp != '' AND r.numero_controle = l.numero_controle_pncp)"):
            res.setdefault(r["lid"], dict(r))
    except Exception:  # noqa: BLE001 - banco anterior ao Radar
        pass
    return res


def completo(s) -> bool:
    """Análise financeira completa: todos os itens cotados e precificados, sem erros nos dados."""
    return bool(s and s.total_itens and s.itens_cotados == s.total_itens and s.itens_precificados == s.total_itens
                and not s.itens_com_erro)


def _resumo_padrao(lid):
    import cotacoes
    import licitacoes
    from calculos import resumir_licitacao
    lic = licitacoes.obter(lid)
    itens = cotacoes.listar_itens(lid)
    return resumir_licitacao([(i["numero_item"], cotacoes.calcular(i)) for i in itens], lic["valor_maximo_global"])


def _validades(ids) -> list:
    if not ids:
        return []
    marc = ",".join("?" * len(ids))
    return [dict(r) for r in _con().execute(
        "SELECT c.id, c.validade_proposta, c.posicao, i.numero_item, i.licitacao_id, f.nome AS fornecedor "
        "FROM cotacoes c JOIN itens i ON i.id = c.item_id LEFT JOIN fornecedores f ON f.id = c.fornecedor_id "
        f"WHERE i.licitacao_id IN ({marc}) AND c.validade_proposta != '' AND c.preco_unit IS NOT NULL", list(ids))]


def _listar_licitacoes() -> list:
    """Licitações cadastradas (leitura direta: este módulo não depende da interface Tkinter)."""
    return [dict(r) for r in _con().execute(
        "SELECT l.* FROM licitacoes l ORDER BY l.data_abertura IS NULL, l.data_abertura DESC, l.id DESC")]


def coletar(resumo_func: Callable = None, agora: datetime = None, dias_encerrados: int = 3) -> Painel:
    agora = agora or datetime.now()
    resumo_func = resumo_func or _resumo_padrao
    p = Painel(gerado_em=agora, etapas={e: [] for e in ETAPAS})
    analises = _ultimas_analises()
    radar_lic = _radar_por_licitacao()
    lista = _listar_licitacoes()
    por_id = {}
    for lic in lista:
        try:
            s = resumo_func(lic["id"])
        except Exception:  # noqa: BLE001 - dado corrompido não derruba o painel
            s = None
        an = analises.get(lic["id"])
        etapa = etapa_de(lic["status"], bool(an and not an["desatualizada"]))
        d = {"lic": lic, "resumo": s, "etapa": etapa, "completo": completo(s), "analise": an,
             "radar": radar_lic.get(lic["id"])}
        p.licitacoes.append(d)
        por_id[lic["id"]] = d
        p.etapas[etapa].append(lic["id"])

    # ---- cards
    p.em_analise = [i for e in EM_ANALISE for i in p.etapas[e]]
    tetos = []
    for lid in p.em_analise:
        s = por_id[lid]["resumo"]
        if s is not None and s.soma_tetos is not None:
            tetos.append(s.soma_tetos)
        else:
            p.valor_analise_sem_teto += 1
    p.valor_analise = sum(tetos, ZERO) if tetos else None
    p.enviadas = [i for e in ENVIADAS for i in p.etapas[e]]
    ativos = p.em_analise + [i for e in ("Aguardando disputa",) + ENVIADAS for i in p.etapas[e]]
    lucros = []
    for lid in ativos:
        d = por_id[lid]
        if d["completo"]:
            lucros.append(d["resumo"].lucro_total)
            p.lucro_ids.append(lid)
        else:
            p.lucro_excluidas += 1
    p.lucro = sum(lucros, ZERO) if lucros else None

    # ---- prazos (licitações não encerradas)
    abertas = {d["lic"]["id"]: d for d in p.licitacoes if d["etapa"] not in ENCERRADAS}
    cad = [x for x in listar_prazos_cadastrados() if not x["concluido"] and x["licitacao_id"] in abertas]
    tipos_cad = {(x["licitacao_id"], x["tipo"]) for x in cad}
    prazos = []

    def add(chave, lid, tipo, quando, hora, desc="", pid=None):
        lic = abertas[lid]["lic"]
        prazos.append(Prazo(chave, lid, lic["numero"], lic["objeto"], lic["orgao"], tipo, quando, hora, desc, pid))

    for x in cad:
        q = _dt(x["data_hora"])
        if q:
            add(f"p{x['id']}", x["licitacao_id"], TIPOS_PRAZO.get(x["tipo"], "Outro prazo"), q, True,
                x["descricao"], x["id"])
    for lid, d in abertas.items():
        lic, rd = d["lic"], d["radar"]
        if rd and rd.get("data_encerramento") and (lid, "proposta") not in tipos_cad:
            q = _dt(rd["data_encerramento"])
            if q:
                add(f"r{lid}", lid, TIPOS_PRAZO["proposta"], q, len(str(rd["data_encerramento"])) > 10,
                    "Encerramento do recebimento de propostas (PNCP)")
        copia_do_pncp = bool(rd and str(rd.get("data_encerramento") or "")[:10] == str(lic.get("data_abertura") or "")[:10])
        if lic.get("data_abertura") and (lid, "sessao") not in tipos_cad and not copia_do_pncp:
            q = _dt(lic["data_abertura"])
            if q:
                add(f"a{lid}", lid, TIPOS_PRAZO["sessao"], q, len(str(lic["data_abertura"])) > 10,
                    "Data de abertura do cadastro da licitação")
    ativos_validade = [lid for lid in abertas if abertas[lid]["etapa"] in EM_ANALISE + ("Aguardando disputa",) + ENVIADAS]
    for v in _validades(ativos_validade):
        q = data_validade(v["validade_proposta"])
        if q:
            fornecedor = v["fornecedor"] or f"fornecedor {v['posicao']}"
            add(f"v{v['id']}", v["licitacao_id"], TIPOS_PRAZO["validade"], q, False,
                f"Item {v['numero_item']} · {fornecedor}")
    limite_passado = agora - timedelta(days=dias_encerrados)
    futuros = sorted((x for x in prazos if x.quando > agora), key=lambda x: x.quando)
    passados = sorted((x for x in prazos if limite_passado <= x.quando <= agora), key=lambda x: x.quando, reverse=True)
    p.prazos = futuros + passados

    # ---- recentes
    proximo = {}
    for x in futuros:
        proximo.setdefault(x.licitacao_id, x)
    ordem = sorted(p.licitacoes, key=lambda d: (d["lic"].get("atualizado_em") or d["lic"].get("criado_em") or "",
                                                d["lic"]["id"]), reverse=True)
    for d in ordem[:max(1, inteiro("recentes"))]:
        d = dict(d)
        d["proximo_prazo"] = proximo.get(d["lic"]["id"])
        p.recentes.append(d)
    p.radar = resumo_radar(agora)
    return p


# ==========================================================================
# Radar Licitei (somente o cache local: nenhuma consulta às APIs aqui)
# ==========================================================================

def ranking_licitacoes(registros, campo):
    """Até dez grupos, por quantidade decrescente e nome como desempate."""
    categorias = {}
    contagem = Counter()
    for registro in registros:
        rotulo = " ".join((registro.get(campo) or "").split()) or "Não informado"
        if campo == "uf" and rotulo != "Não informado":
            rotulo = rotulo.upper()
        chave = rotulo.casefold()
        categorias.setdefault(chave, rotulo)
        contagem[chave] += 1
    ordem = sorted(contagem, key=lambda chave: (-contagem[chave], chave))
    return [(categorias[chave], contagem[chave]) for chave in ordem[:10]]


def resumo_radar(agora: datetime = None) -> dict:
    import radar_api as R
    import radar_dados as RD
    agora = agora or datetime.now()
    try:
        ult = RD.ultima_consulta()
    except Exception:  # noqa: BLE001 - banco anterior ao Radar
        return {"sincronizado": False}
    res = {"sincronizado": bool(ult), "consulta": ult}
    favs = RD.favoritos()
    if not ult:
        res.update(novas=None, compativeis=None, favoritos=len(favs), encerrando=None, abertas=None, fontes={})
        return res
    controles = list(dict.fromkeys(ult["controles"] + sorted(favs)))
    regs = RD.licitacoes_por_controle(controles) if controles else []
    abertas = [r for r in regs if R.classificar_situacao(r, agora) == R.ABERTA]
    da_consulta = set(ult["controles"])
    anterior = _con().execute("SELECT concluida_em FROM radar_consultas WHERE status != 'erro' AND id < ? "
                              "ORDER BY id DESC LIMIT 1", (ult["id"],)).fetchone()
    corte = _dt(anterior["concluida_em"]) if anterior else None
    novas = [r for r in abertas if r["numero_controle"] in da_consulta
             and (corte is None or (_dt(r.get("criado_em")) or agora) > corte)]
    compat, avaliadas = [], 0
    for r in abertas:
        try:
            a = json.loads(r.get("analise_ia") or "null")
        except ValueError:
            a = None
        nivel = ((a or {}).get("compatibilidade_portfolio") or {}).get("nivel")
        if nivel and nivel != "não avaliada":
            avaliadas += 1
        if nivel in ("alta", "média"):
            compat.append(r)
    encerrando = [r for r in abertas if (R.dias_para_encerrar(r, agora) or 99) <= 7]
    res.update(novas=len(novas), compativeis=len(compat), avaliadas=avaliadas,
               favoritos=len([r for r in abertas if r["numero_controle"] in favs]),
               encerrando=len(encerrando), abertas=len([r for r in abertas if r["numero_controle"] in da_consulta]),
               registros_compat=compat, registros_encerrando=encerrando, fontes=status_fontes(ult),
               registros_consulta=[r for r in regs if r["numero_controle"] in da_consulta])
    return res


def status_fontes(ult: dict) -> dict:
    """Situação de cada fonte na última consulta: ok | falha | não consultada."""
    fonte = (ult.get("filtros").fonte if ult.get("filtros") else "ambas") if ult else "ambas"
    avisos = (ult.get("avisos") or "").lower() if ult else ""
    res = {}
    for chave, nome in (("pncp", "PNCP"), ("compras", "Compras.gov.br")):
        if fonte not in ("ambas", chave):
            res[nome] = "não consultada"
        elif nome.lower() in avisos and ult.get("status") != "concluida":
            res[nome] = "falha"
        else:
            res[nome] = "ok"
    return res


# ==========================================================================
# Central de alertas
# ==========================================================================

#: tipos que deixam de valer quando a condição desaparece (os demais ficam até serem lidos)
CONDICIONAIS = ("prazo", "cot_pend", "custo_inc", "margem", "prejuizo", "ia_indisp", "radar_compat", "radar_fim")
NOME_TIPO = {"prazo": "Prazo próximo", "cot_pend": "Cotação pendente", "cot_venc": "Cotação vencida",
             "custo_inc": "Custos incompletos", "margem": "Margem abaixo da mínima", "prejuizo": "Risco de prejuízo",
             "edital": "Edital alterado", "situacao": "Contratação suspensa/cancelada",
             "radar_compat": "Oportunidade compatível", "radar_fim": "Favorito encerrando",
             "api": "Falha de conexão", "radar_incompleta": "Consulta do Radar incompleta",
             "ia_indisp": "IA indisponível", "radar_auto": "Radar Automático: nova licitação",
             "radar_prazo": "Radar Automático: prazo alterado"}


def _assinatura(r: dict) -> str:
    base = "|".join(str(r.get(k) or "") for k in ("situacao_id", "data_encerramento", "data_abertura",
                                                    "valor_estimado", "objeto", "modalidade_id"))
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:16]


def gerar_alertas(p: Painel, agora: datetime = None, extras: list = None) -> None:
    """Grava as ocorrências atuais (sem duplicar: chave única) e encerra as que deixaram de valer."""
    agora = agora or datetime.now()
    novos = []  # (chave, tipo, nivel, titulo, mensagem, licitacao_id, numero_controle)
    limite = max(1, min(30, int(obter("alerta_dias") or 7))) * 86400
    for x in p.prazos:
        rest = (x.quando - agora).total_seconds()
        if 0 < rest <= limite:
            faixa = faixa_prazo(rest)
            nivel = "critico" if faixa in ("critico", "urgente") else "atencao"
            quando = x.quando.strftime("%d/%m/%Y %H:%M" if x.hora_informada else "%d/%m/%Y")
            novos.append((f"prazo:{x.chave}:{x.quando:%Y%m%d%H%M}:{faixa}", "prazo", nivel,
                          f"{x.tipo} — {x.numero}", f"{tempo_restante(rest)} ({quando}). {x.objeto[:90]}",
                          x.licitacao_id, None))
        elif x.tipo == TIPOS_PRAZO["validade"] and rest <= 0:
            novos.append((f"cot_venc:{x.chave}", "cot_venc", "atencao", f"Cotação vencida — {x.numero}",
                          f"{x.descricao}: validade até {x.quando:%d/%m/%Y}. Atualize a cotação antes da proposta.",
                          x.licitacao_id, None))
    ref = de_db(database.obter_config("margem_minima_referencia", "")) if database.obter_config(
        "margem_minima_referencia", "") else None
    for d in p.licitacoes:
        lic, s, lid = d["lic"], d["resumo"], d["lic"]["id"]
        if d["etapa"] in ENCERRADAS or s is None:
            continue
        ativo = d["etapa"] in EM_ANALISE + ("Aguardando disputa",) + ENVIADAS
        if not ativo:
            continue
        if s.total_itens and s.itens_cotados < s.total_itens and d["etapa"] in EM_ANALISE:
            novos.append((f"cot_pend:{lid}", "cot_pend", "atencao", f"Cotação pendente — {lic['numero']}",
                          f"{s.total_itens - s.itens_cotados} de {s.total_itens} item(ns) sem cotação.", lid, None))
        an = d["analise"] or {}
        if (s.itens_cotados and s.itens_precificados < s.itens_cotados) or s.itens_com_erro or \
                an.get("classificacao") == "DADOS INSUFICIENTES":
            novos.append((f"custo_inc:{lid}", "custo_inc", "atencao", f"Custos incompletos — {lic['numero']}",
                          "Há itens sem precificação, com erro nos dados ou análise com DADOS INSUFICIENTES. "
                          "O lucro desta licitação não entra no lucro projetado.", lid, None))
        if d["completo"] and ref is not None and s.margem_efetiva is not None and s.margem_efetiva < ref:
            novos.append((f"margem:{lid}", "margem", "atencao", f"Margem abaixo da mínima — {lic['numero']}",
                          f"Margem projetada {s.margem_efetiva:.2f} % (mínima de referência {ref:.2f} %).".replace(".", ","),
                          lid, None))
        if s.itens_prejuizo or an.get("classificacao") == "NÃO RECOMENDADO":
            motivo = (f"itens com prejuízo: {', '.join(map(str, s.itens_prejuizo[:6]))}" if s.itens_prejuizo
                      else "última análise de viabilidade: NÃO RECOMENDADO")
            novos.append((f"prejuizo:{lid}", "prejuizo", "critico", f"Risco de prejuízo — {lic['numero']}",
                          motivo[:1].upper() + motivo[1:] + ".", lid, None))
    # ---- Radar (cache local)
    try:
        import radar_api as R
        import radar_dados as RD
        rad = p.radar or {}
        for r in rad.get("registros_compat") or []:
            novos.append((f"radar_compat:{r['numero_controle']}", "radar_compat", "info",
                          f"Oportunidade compatível — {r.get('orgao', '')[:60]}",
                          f"{(r.get('objeto') or '')[:120]} · encerra {_fmt_dt(r.get('data_encerramento'))}", None,
                          r["numero_controle"]))
        favs = RD.favoritos()
        for r in rad.get("registros_encerrando") or []:
            if r["numero_controle"] in favs and (R.dias_para_encerrar(r, agora) or 99) <= 3:
                novos.append((f"radar_fim:{r['numero_controle']}", "radar_fim", "atencao",
                              f"Favorito encerrando — {r.get('orgao', '')[:60]}",
                              f"Propostas até {_fmt_dt(r.get('data_encerramento'))}. {(r.get('objeto') or '')[:100]}",
                              None, r["numero_controle"]))
        con = _con()
        monitorados = [dict(r) for r in con.execute(
            "SELECT * FROM radar_licitacoes WHERE licitacao_id IS NOT NULL "
            "OR numero_controle IN (SELECT numero_controle FROM radar_favoritos)")]
        with con:
            for r in monitorados:
                sig = _assinatura(r)
                if r.get("assinatura_painel") and r["assinatura_painel"] != sig:
                    novos.append((f"edital:{r['numero_controle']}:{sig}", "edital", "atencao",
                                  f"Edital alterado — {r.get('orgao', '')[:60]}",
                                  "Dados oficiais mudaram desde a última verificação (situação, datas, valor ou "
                                  "objeto). Confira o edital antes de prosseguir.", r.get("licitacao_id"),
                                  r["numero_controle"]))
                if r.get("assinatura_painel") != sig:
                    con.execute("UPDATE radar_licitacoes SET assinatura_painel = ? WHERE numero_controle = ?",
                                (sig, r["numero_controle"]))
                if r.get("situacao_id") in (2, 3, 4):
                    nome = R.SITUACOES_PNCP.get(r["situacao_id"], r.get("situacao_nome") or "")
                    novos.append((f"situacao:{r['numero_controle']}:{r['situacao_id']}", "situacao", "critico",
                                  f"Contratação {nome.lower()} — {r.get('orgao', '')[:60]}",
                                  f"{(r.get('objeto') or '')[:120]}", r.get("licitacao_id"), r["numero_controle"]))
        ult = rad.get("consulta")
        if ult and ult.get("status") == "incompleta":
            novos.append((f"radar_incompleta:{ult['id']}", "radar_incompleta", "info",
                          "Consulta do Radar incompleta",
                          "Uma das fontes oficiais não respondeu por completo. Os resultados podem estar incompletos.",
                          None, None))
    except Exception:  # noqa: BLE001 - o Radar nunca impede os demais alertas
        pass
    # ---- provedores de IA: só alerta se o usuário ativou algum e nenhum está apto
    try:
        import ia_provedores as IP
        ativos = [p_ for p_ in IP.ordenados() if p_.ativo]
        motivos = [f"{p_.nome}: {IP.elegibilidade(p_, agora)}" for p_ in ativos]
        if ativos and all(IP.elegibilidade(p_, agora) for p_ in ativos):
            novos.append(alerta_ia("; ".join(motivos[:3])))
    except Exception:  # noqa: BLE001
        pass
    for e in extras or []:
        novos.append(e)
    _gravar(novos, agora, resolver=True)


def alerta_api(fonte: str, erro: str, agora: datetime = None) -> tuple:
    agora = agora or datetime.now()
    nome = {"clima": "Clima (Open-Meteo)", "cambio": "Dólar (AwesomeAPI / PTAX)", "radar": "Radar Licitei"}.get(fonte, fonte)
    return (f"api:{fonte}:{agora:%Y-%m-%d}", "api", "info", f"Falha de conexão — {nome}",
            f"{erro}. O painel mostra o último valor válido, quando existir.", None, None)


def alerta_ia(motivo: str) -> tuple:
    return ("ia_indisp", "ia_indisp", "info", "IA indisponível",
            f"Nenhum provedor de IA está apto ({motivo}). Os cálculos continuam no motor Python.", None, None)


def _gravar(novos, agora: datetime, resolver: bool = False) -> None:
    """Grava ocorrências. resolver=True (lista completa) encerra as condicionais que deixaram de valer."""
    con = _con()
    quando = agora.strftime("%Y-%m-%d %H:%M:%S")
    vistos = set()
    # O painel é um retrato tirado no último ciclo de indicadores; o ciclo de agenda (a cada minuto)
    # reaproveita esse retrato. Se uma licitação foi excluída nesse intervalo (ou a base foi trocada
    # por uma importação de backup), o alerta apontaria para um id inexistente e o INSERT falharia
    # com "FOREIGN KEY constraint failed". Alertas de licitação que não existe mais são descartados.
    existentes = {r[0] for r in con.execute("SELECT id FROM licitacoes")}
    with con:
        for chave, tipo, nivel, titulo, msg, lid, nc in novos:
            if lid is not None and lid not in existentes:
                if nc is None:
                    continue
                lid = None  # alerta do Radar: mantém pelo número de controle, sem o vínculo
            if chave in vistos:
                continue
            vistos.add(chave)
            atual = con.execute("SELECT id, resolvido_em FROM alertas WHERE chave = ?", (chave,)).fetchone()
            if atual is None:
                con.execute("INSERT INTO alertas (chave, tipo, nivel, titulo, mensagem, licitacao_id, numero_controle, "
                            "criado_em, atualizado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (chave, tipo, nivel, titulo, msg, lid, nc, quando, quando))
            elif atual["resolvido_em"]:
                # a condição voltou: nova ocorrência (será exibida de novo uma única vez)
                con.execute("UPDATE alertas SET resolvido_em = NULL, lido_em = NULL, titulo = ?, mensagem = ?, "
                            "nivel = ?, atualizado_em = ? WHERE id = ?", (titulo, msg, nivel, quando, atual["id"]))
            else:
                con.execute("UPDATE alertas SET titulo = ?, mensagem = ?, nivel = ? WHERE id = ?",
                            (titulo, msg, nivel, atual["id"]))
        if not resolver:
            return
        marc = ",".join("?" * len(CONDICIONAIS))
        abertos = con.execute(f"SELECT id, chave FROM alertas WHERE resolvido_em IS NULL AND tipo IN ({marc})",
                              CONDICIONAIS).fetchall()
        for a in abertos:
            if a["chave"] not in vistos:
                con.execute("UPDATE alertas SET resolvido_em = ? WHERE id = ?", (quando, a["id"]))


ORDEM_NIVEL = {"critico": 0, "atencao": 1, "info": 2}


def listar_alertas(incluir_lidos=False, limite=100) -> list:
    sql = "SELECT * FROM alertas WHERE resolvido_em IS NULL" + ("" if incluir_lidos else " AND lido_em IS NULL")
    lista = [dict(r) for r in _con().execute(sql + " ORDER BY id DESC LIMIT ?", (limite,))]
    lista.sort(key=lambda a: (a["lido_em"] is not None, ORDEM_NIVEL.get(a["nivel"], 3), a["criado_em"]))
    return lista


def nao_lidos() -> int:
    return _con().execute("SELECT COUNT(*) FROM alertas WHERE resolvido_em IS NULL AND lido_em IS NULL").fetchone()[0]


def marcar_lido(aid=None) -> None:
    con = _con()
    with con:
        if aid is None:
            con.execute("UPDATE alertas SET lido_em = datetime('now','localtime') WHERE lido_em IS NULL")
        else:
            con.execute("UPDATE alertas SET lido_em = datetime('now','localtime') WHERE id = ? AND lido_em IS NULL",
                        (aid,))


def _fmt_dt(texto) -> str:
    d = _dt(texto)
    if not d:
        return "data não informada"
    return d.strftime("%d/%m/%Y %H:%M") if len(str(texto)) > 10 else d.strftime("%d/%m/%Y")


def _float(v) -> Optional[float]:
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


# ==========================================================================
# Insights da IA (sob demanda; resultados armazenados)
# ==========================================================================

def indicadores_para_ia(p: Painel) -> dict:
    """Somente agregados calculados em Python. Não envia fornecedores, preços de compra nem dados pessoais."""
    def dec(v):
        return None if v is None else str(v)

    lic = []
    for d in p.licitacoes:
        if d["etapa"] in ENCERRADAS:
            continue
        s = d["resumo"]
        lic.append({"edital": d["lic"]["numero"], "objeto": (d["lic"]["objeto"] or "")[:160], "etapa": d["etapa"],
                    "itens": s.total_itens if s else None, "itens_cotados": s.itens_cotados if s else None,
                    "itens_precificados": s.itens_precificados if s else None,
                    "valor_itens_selecionados": dec(s.soma_tetos) if s else None,
                    "analise_completa": d["completo"],
                    "margem_projetada_pct": dec(s.margem_efetiva) if s and d["completo"] else None,
                    "lucro_projetado": dec(s.lucro_total) if s and d["completo"] else None,
                    "parecer_viabilidade": (d["analise"] or {}).get("classificacao")})
    agora = p.gerado_em
    return {
        "gerado_em": agora.strftime("%Y-%m-%d %H:%M"),
        "licitacoes_por_etapa": {e: len(v) for e, v in p.etapas.items() if v},
        "em_analise": len(p.em_analise), "valor_estimado_em_analise": dec(p.valor_analise),
        "propostas_enviadas": len(p.enviadas), "lucro_projetado_analises_completas": dec(p.lucro),
        "licitacoes_excluidas_do_lucro_por_custos_incompletos": p.lucro_excluidas,
        "proximos_prazos": [{"edital": x.numero, "tipo": x.tipo, "quando": x.quando.strftime("%Y-%m-%d %H:%M"),
                             "dias_restantes": round((x.quando - agora).total_seconds() / 86400, 1)}
                            for x in p.prazos[:12] if x.quando > agora],
        "radar": {k: p.radar.get(k) for k in ("sincronizado", "novas", "compativeis", "favoritos", "encerrando")},
        "licitacoes": lic[:30],
        "margem_minima_referencia_pct": database.obter_config("margem_minima_referencia", "") or None,
    }


def salvar_insight(dados: dict, provedor: str, indicadores: dict) -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO dashboard_insights (provedor, dados, indicadores) VALUES (?, ?, ?)",
                    (provedor, json.dumps(dados, ensure_ascii=False), json.dumps(indicadores, ensure_ascii=False)))
        con.execute("DELETE FROM dashboard_insights WHERE id <= (SELECT MAX(id) FROM dashboard_insights) - 50")


def ultimo_insight() -> Optional[dict]:
    r = _con().execute("SELECT * FROM dashboard_insights ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    d = dict(r)
    try:
        d["dados"] = json.loads(d["dados"])
    except ValueError:
        return None
    return d
