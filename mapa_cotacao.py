"""
mapa_cotacao.py - Regras do Mapa de cotação (v3.0), sem interface gráfica.

* itens idênticos (mesma descrição e unidade) e replicação de cotações entre eles;
* gravação rápida de fornecedor/preço editados direto na tabela;
* progresso das cotações, filtros e faixa de cor pelo desconto do menor preço sobre o teto;
* datas da cotação, validade (aviso de cotação vencida) e frete informado;
* sugestão de fornecedores pelo histórico de cotações;
* preços de referência: valores ESTIMADOS de itens semelhantes lidos pelo Radar (PNCP) e preços
  HOMOLOGADOS do Compras.gov.br (módulo Pesquisa de Preço, pelo código CATMAT/CATSER);
* pedido de cotação aos fornecedores (Excel/PDF, e-mail via programa de e-mail, WhatsApp Connect).

Todos os números vêm de dados gravados ou das fontes oficiais. Valor desconhecido nunca vira zero e nada
aqui altera preços de venda, margens ou lances.
"""

import json
import os
import re
import statistics
import unicodedata
import urllib.parse
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

import database
from calculos import CEM, ZERO, arredondar, de_db, fmt_moeda, fmt_numero, fmt_qtd, para_db

# ==========================================================================
# Utilidades
# ==========================================================================

PALAVRAS_VAZIAS = {"DE", "DA", "DO", "DAS", "DOS", "E", "EM", "COM", "PARA", "POR", "A", "O", "AS", "OS", "UM", "UMA",
                   "NO", "NA", "NOS", "NAS", "AO", "TIPO", "SEM", "OU", "MINIMO", "MINIMA", "MAXIMO", "MAXIMA",
                   "APROXIMADAMENTE", "CONFORME", "TERMO", "REFERENCIA", "ITEM", "UNIDADE", "UN", "CADA", "SUA",
                   "SEU", "QUE", "SER", "DEVE", "DEVERA"}


def normalizar(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().upper()
    t = re.sub(r"[^A-Z0-9]+", " ", t)
    return " ".join(t.split())


def termos(texto, limite: int = None) -> list:
    """Palavras significativas (na ordem em que aparecem, sem repetição)."""
    vistos, lista = set(), []
    for p in normalizar(texto).split():
        if len(p) < 3 or p in PALAVRAS_VAZIAS or p.isdigit() or p in vistos:
            continue
        vistos.add(p)
        lista.append(p)
        if limite and len(lista) >= limite:
            break
    return lista


def raiz(palavra: str) -> str:
    """Raiz simples para comparar singular/plural e masculino/feminino (MAGNETICO x MAGNETICAS)."""
    p = palavra[:-1] if palavra.endswith("S") and len(palavra) > 4 else palavra
    return p[:-1] if len(p) > 4 and p[-1] in "AOE" else p


def similaridade(alvo: str, outro: str, n_alvo: int = 6) -> float:
    """Fração das primeiras palavras significativas do alvo presentes no outro texto (0 a 1).
    As primeiras palavras costumam nomear o produto (ex.: LOUSA INTERATIVA ...); se a primeira palavra
    não aparecer, a pontuação cai pela metade."""
    t = [raiz(p) for p in termos(alvo, n_alvo)]
    if not t:
        return 0.0
    lista = [raiz(p) for p in termos(outro)]
    conj = set(lista)
    achou = sum(1 for p in t if p in conj)
    # o nome do produto (1ª palavra do alvo) deve nomear também o outro item (sua 1ª palavra):
    # evita "SUPORTE PARA NOTEBOOK" como referência de "NOTEBOOK"
    peso = 1.0 if t[0] in lista[:1] else (0.7 if t[0] in lista[1:2] else 0.5)
    return achou / len(t) * peso


def data_iso(texto) -> Optional[str]:
    """DD/MM/AAAA (ou AAAA-MM-DD) -> AAAA-MM-DD; vazio -> None; inválida -> ValueError."""
    texto = (texto or "").strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError("Data inválida. Use DD/MM/AAAA.")


def data_br(iso) -> str:
    if not iso:
        return ""
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return str(iso)


def _data(iso) -> Optional[date]:
    try:
        return datetime.strptime(str(iso)[:10], "%Y-%m-%d").date() if iso else None
    except ValueError:
        return None


def validade_por_prazo(data_cotacao_iso: str, texto_validade: str) -> Optional[str]:
    """Calcula 'válida até' somente quando o fornecedor informou o prazo em dias (ex.: '30 dias').
    Sem data da cotação ou sem prazo em dias -> None (nunca presume)."""
    d = _data(data_cotacao_iso)
    m = re.search(r"(\d{1,3})\s*(dias?|d\b)", (texto_validade or "").lower())
    if not d or not m:
        return None
    return (d + timedelta(days=int(m.group(1)))).isoformat()


def codigo_catalogo(item: dict) -> str:
    """Código CATMAT/CATSER do item (campo próprio ou o registrado pela cópia do Radar nas observações)."""
    cod = (item.get("codigo_catalogo") or "").strip()
    if cod:
        return cod
    m = re.search(r"Cat[aá]logo:\s*(\d+)", item.get("observacoes") or "")
    return m.group(1) if m else ""


# ==========================================================================
# Itens idênticos
# ==========================================================================

def chave_identica(item: dict) -> tuple:
    return normalizar(item.get("descricao")), normalizar(item.get("unidade") or "un")


def grupos_identicos(itens) -> dict:
    """{item_id: {"grupo": 'G1', "ids": [...], "numeros": [...]}} somente para descrições repetidas."""
    por_chave = {}
    for it in itens:
        if normalizar(it.get("descricao")):
            por_chave.setdefault(chave_identica(it), []).append(it)
    saida, n = {}, 0
    for lista in por_chave.values():
        if len(lista) < 2:
            continue
        n += 1
        info = {"grupo": f"G{n}", "ids": [i["id"] for i in lista], "numeros": [i["numero_item"] for i in lista]}
        for i in lista:
            saida[i["id"]] = info
    return saida


def _colunas_cotacao(con) -> list:
    return [r[1] for r in con.execute("PRAGMA table_info(cotacoes)") if r[1] not in ("id", "item_id")]


def replicar_cotacoes(origem_id: int, destinos) -> int:
    """Copia as cotações (fornecedor, preço, marca, prazos, validade...) e o fornecedor escolhido do item de
    origem para os itens de destino, numa única transação. Não altera custos, percentuais ou preços de venda."""
    destinos = [int(d) for d in destinos if int(d) != int(origem_id)]
    if not destinos:
        return 0
    con = database.conexao()
    cols = _colunas_cotacao(con)
    lista = ", ".join(cols)
    sel = con.execute("SELECT fornecedor_selecionado FROM itens WHERE id = ?", (origem_id,)).fetchone()
    if sel is None:
        raise ValueError("Item de origem não encontrado.")
    for d in destinos:
        database.marcar_analises_desatualizadas(item_id=d)
    with con:
        for d in destinos:
            con.execute("DELETE FROM cotacoes WHERE item_id = ?", (d,))
            con.execute(f"INSERT INTO cotacoes (item_id, {lista}) SELECT ?, {lista} FROM cotacoes WHERE item_id = ?",
                        (d, origem_id))
            con.execute("UPDATE itens SET fornecedor_selecionado = ?, atualizado_em = datetime('now','localtime') "
                        "WHERE id = ?", (sel[0], d))
    return len(destinos)


def assinatura_cotacoes(item: dict) -> tuple:
    """Fornecedor e preço de cada posição (para saber se itens idênticos já têm as mesmas cotações)."""
    return tuple(((c.get("fornecedor_nome") or "").strip().lower(), c.get("preco_unit"))
                 for c in item.get("cotacoes") or [])


def tem_cotacao(item: dict) -> bool:
    return any(c.get("preco_unit") is not None for c in item.get("cotacoes") or [])


# ==========================================================================
# Edição rápida na tabela
# ==========================================================================

MANTER = object()


def _id_fornecedor(con, nome: str):
    nome = (nome or "").strip()
    if not nome:
        return None
    r = con.execute("SELECT id FROM fornecedores WHERE nome = ? COLLATE NOCASE", (nome,)).fetchone()
    if r:
        return r[0]
    return con.execute("INSERT INTO fornecedores (nome) VALUES (?)", (nome,)).lastrowid


def salvar_cotacao_rapida(item_id: int, posicao: int, fornecedor=MANTER, preco=MANTER) -> None:
    """Grava só o fornecedor e/ou o preço unitário de uma posição (1 a 3). Preço None = apaga o preço
    (fica não informado, nunca zero). Preço exige fornecedor, como no painel de cotações."""
    if posicao not in (1, 2, 3):
        raise ValueError("Posição de cotação inválida.")
    if preco is not MANTER and preco is not None:
        if not isinstance(preco, Decimal):
            raise ValueError("Preço inválido.")
        if preco < ZERO:
            raise ValueError("O preço não pode ser negativo.")
    con = database.conexao()
    atual = con.execute("SELECT c.preco_unit, f.nome FROM cotacoes c LEFT JOIN fornecedores f ON f.id = c.fornecedor_id "
                        "WHERE c.item_id = ? AND c.posicao = ?", (item_id, posicao)).fetchone()
    nome_final = (fornecedor if fornecedor is not MANTER else (atual[1] if atual else "")) or ""
    preco_final = preco if preco is not MANTER else (de_db(atual[0]) if atual else None)
    if preco_final is not None and not nome_final.strip():
        raise ValueError(f"Informe o fornecedor {posicao} antes do preço.")
    database.marcar_analises_desatualizadas(item_id=item_id)
    with con:
        fid = _id_fornecedor(con, nome_final)
        con.execute("INSERT INTO cotacoes (item_id, posicao, fornecedor_id, preco_unit) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(item_id, posicao) DO UPDATE SET fornecedor_id = excluded.fornecedor_id, "
                    "preco_unit = excluded.preco_unit", (item_id, posicao, fid, para_db(preco_final)))
        if not nome_final.strip() and preco_final is None:
            # posição esvaziada: se era a escolhida, volta para "menor preço automático"
            con.execute("UPDATE itens SET fornecedor_selecionado = NULL WHERE id = ? AND fornecedor_selecionado = ?",
                        (item_id, posicao))
        con.execute("UPDATE itens SET atualizado_em = datetime('now','localtime') WHERE id = ?", (item_id,))


# ==========================================================================
# Progresso, validade e faixa de cor
# ==========================================================================

def n_cotacoes(item: dict) -> int:
    return sum(1 for c in item.get("cotacoes") or [] if c.get("preco_unit") is not None)


def cotacao_vencida(c: dict, hoje: date = None) -> bool:
    d = _data(c.get("validade_ate"))
    return bool(d and c.get("preco_unit") is not None and d < (hoje or date.today()))


def cotacoes_vencidas(item: dict, hoje: date = None) -> list:
    return [c["posicao"] for c in item.get("cotacoes") or [] if cotacao_vencida(c, hoje)]


@dataclass
class Progresso:
    total: int = 0
    cotados: int = 0
    sem: int = 0
    um: int = 0
    dois: int = 0
    tres: int = 0
    vencidas: list = field(default_factory=list)   # números dos itens com cotação vencida

    @property
    def texto(self) -> str:
        if not self.total:
            return "Nenhum item"
        t = f"{self.cotados} de {self.total} itens cotados"
        partes = []
        if self.tres:
            partes.append(f"{self.tres} com 3 cotações")
        if self.um:
            partes.append(f"{self.um} com 1 fornecedor")
        if self.sem:
            partes.append(f"{self.sem} sem cotação")
        return t + (" · " + " · ".join(partes) if partes else "")

    @property
    def fracao(self) -> float:
        return self.cotados / self.total if self.total else 0.0


def progresso(itens, resultados: dict = None, hoje: date = None) -> Progresso:
    """Item cotado = tem ao menos um preço de fornecedor ou valor de aquisição informado manualmente."""
    p = Progresso(total=len(itens))
    for it in itens:
        n = n_cotacoes(it)
        r = (resultados or {}).get(it["id"])
        cotado = n > 0 or (r is not None and r.preco_compra_unit is not None)
        p.cotados += 1 if cotado else 0
        p.sem += 0 if cotado else 1
        p.um += n == 1
        p.dois += n == 2
        p.tres += n == 3
        if cotacoes_vencidas(it, hoje):
            p.vencidas.append(it["numero_item"])
    return p


def desconto_teto(teto: Optional[Decimal], preco: Optional[Decimal]) -> Optional[Decimal]:
    """% do teto que sobra abaixo do preço: (teto − preço) ÷ teto × 100. Negativo = acima do teto."""
    if teto is None or preco is None or teto <= ZERO:
        return None
    return arredondar((teto - preco) / teto * CEM, 2)


def referencia_margem() -> Optional[Decimal]:
    """Margem mínima de referência configurada pelo administrador (Configurações › Percentuais)."""
    try:
        v = database.obter_config("margem_minima_referencia", "")
        return Decimal(str(v).replace(",", ".")) if str(v).strip() else None
    except (InvalidOperation, ValueError):
        return None


def preco_base(r) -> Optional[Decimal]:
    """Menor cotação válida; sem cotação, o valor de aquisição em uso (manual)."""
    return r.menor_preco if r.menor_preco is not None else r.preco_compra_unit


def faixa(item: dict, r, ref: Optional[Decimal] = None) -> tuple:
    """(faixa, desconto%). Faixas: 'acima' (menor preço acima do teto), 'inviavel' (preço mínimo calculado acima
    do teto), 'apertado' (desconto menor que a margem mínima de referência), 'folga'. Sem dados -> (None, None)."""
    preco = preco_base(r)
    d = desconto_teto(item.get("valor_max_unit"), preco)
    if d is None:
        return None, None
    if d < ZERO:
        return "acima", d
    if getattr(r, "minimo_acima_teto", False):
        return "inviavel", d
    if ref is not None and d < ref:
        return "apertado", d
    return "folga", d


# ==========================================================================
# Sugestão de fornecedores (histórico)
# ==========================================================================

def sugerir_fornecedores(descricao: str, ignorar_item: int = None, limite: int = 6, minimo: float = 0.5) -> list:
    """Fornecedores que já cotaram itens semelhantes (dados gravados no sistema), do mais parecido ao menos.
    Cada sugestão: nome, contato, item semelhante, preço cotado, licitação e pontuação."""
    if not termos(descricao):
        return []
    con = database.conexao()
    linhas = con.execute(
        "SELECT f.id AS fid, f.nome, f.email, f.whatsapp, f.telefone, i.id AS iid, i.descricao, c.preco_unit, "
        "c.data_cotacao, l.numero AS licitacao FROM cotacoes c JOIN fornecedores f ON f.id = c.fornecedor_id "
        "JOIN itens i ON i.id = c.item_id JOIN licitacoes l ON l.id = i.licitacao_id "
        "WHERE c.preco_unit IS NOT NULL").fetchall()
    melhores = {}
    for ln in linhas:
        if ignorar_item and ln["iid"] == ignorar_item:
            continue
        s = similaridade(descricao, ln["descricao"])
        if s < minimo:
            continue
        atual = melhores.get(ln["fid"])
        if atual is None or s > atual["pontuacao"]:
            melhores[ln["fid"]] = {"fornecedor_id": ln["fid"], "nome": ln["nome"], "email": ln["email"],
                                   "whatsapp": ln["whatsapp"] or ln["telefone"], "item": ln["descricao"],
                                   "preco": de_db(ln["preco_unit"]), "data": ln["data_cotacao"],
                                   "licitacao": ln["licitacao"], "pontuacao": s, "vezes": 0}
        melhores[ln["fid"]]["vezes"] += 1
    lista = sorted(melhores.values(), key=lambda x: (-x["pontuacao"], -x["vezes"], x["nome"].lower()))
    return lista[:limite]


def texto_sugestoes(lista) -> str:
    if not lista:
        return "Sem histórico de fornecedores para itens semelhantes."
    partes = []
    for s in lista[:3]:
        p = f"{s['nome']} (cotou {fmt_moeda(s['preco'])} em {s['licitacao']})"
        partes.append(p)
    return "Sugestões pelo histórico: " + " · ".join(partes)


# ==========================================================================
# Preços de referência
# ==========================================================================

URL_PRECO_MATERIAL = "https://dadosabertos.compras.gov.br/modulo-pesquisa-preco/1_consultarMaterial"
URL_PRECO_SERVICO = "https://dadosabertos.compras.gov.br/modulo-pesquisa-preco/3_consultarServico"
FONTES = {"compras": "Preços homologados (Compras.gov.br)", "radar": "Valores estimados em outros editais (PNCP)"}


@dataclass
class Referencia:
    fonte: str
    codigo: str = ""
    amostras: list = field(default_factory=list)   # dicts: data, orgao, uf, quantidade, preco, fornecedor, descricao
    minimo: Optional[Decimal] = None
    mediana: Optional[Decimal] = None
    maximo: Optional[Decimal] = None
    codigos_sugeridos: list = field(default_factory=list)   # [(codigo, ocorrências)] (fonte radar)
    total_fonte: int = 0
    aviso: str = ""

    @property
    def n(self) -> int:
        return len(self.amostras)


def estatisticas(valores) -> tuple:
    vals = sorted(v for v in valores if v is not None and v > ZERO)
    if not vals:
        return None, None, None
    med = statistics.median(vals)
    return vals[0], arredondar(Decimal(med), 2), vals[-1]


def _dec(v) -> Optional[Decimal]:
    if v is None or v == "":
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d


def referencia_radar(descricao: str, unidade: str = "", limite: int = 40, minimo: float = 0.75,
                     ignorar: str = "") -> Referencia:
    """Itens semelhantes nos editais já lidos pelo Radar (cache local). São valores ESTIMADOS pelos órgãos,
    não preços de compra nem custo de aquisição. Itens com valor sigiloso/zero são ignorados."""
    ref = Referencia(fonte="radar")
    t = termos(descricao, 6)
    if not t:
        ref.aviso = "Descrição sem palavras suficientes para comparar."
        return ref
    con = database.conexao()
    like = f"%{raiz(t[0])}%"
    linhas = con.execute(
        "SELECT i.numero_controle, i.numero_item, i.descricao, i.unidade, i.quantidade, i.valor_unitario, "
        "i.catalogo_codigo, l.orgao, l.uf, l.municipio, l.data_publicacao FROM radar_itens i "
        "LEFT JOIN radar_licitacoes l ON l.numero_controle = i.numero_controle "
        "WHERE UPPER(i.descricao) LIKE ? AND i.orcamento_sigiloso = 0", (like.upper(),)).fetchall()
    cand, codigos = [], {}
    for ln in linhas:
        if ignorar and ln["numero_controle"] == ignorar:
            continue
        s = similaridade(descricao, ln["descricao"])
        v = _dec(ln["valor_unitario"])
        if s < minimo or v is None or v <= ZERO:
            continue
        cand.append((s, ln, v))
        if ln["catalogo_codigo"]:
            codigos[ln["catalogo_codigo"]] = codigos.get(ln["catalogo_codigo"], 0) + 1
    cand.sort(key=lambda x: str(x[1]["data_publicacao"] or ""), reverse=True)   # mais recentes primeiro
    cand.sort(key=lambda x: -x[0])                                                # mais parecidos primeiro (estável)
    for s, ln, v in cand[:limite]:
        ref.amostras.append({"data": (ln["data_publicacao"] or "")[:10], "orgao": ln["orgao"] or "", "uf": ln["uf"] or "",
                             "municipio": ln["municipio"] or "", "quantidade": _dec(ln["quantidade"]), "preco": v,
                             "fornecedor": "", "descricao": ln["descricao"], "origem": ln["numero_controle"],
                             "similaridade": round(s, 2)})
    ref.total_fonte = len(cand)
    ref.minimo, ref.mediana, ref.maximo = estatisticas(a["preco"] for a in ref.amostras)
    ref.codigos_sugeridos = sorted(codigos.items(), key=lambda x: -x[1])[:5]
    if not ref.amostras:
        ref.aviso = "Nenhum item semelhante nos editais já lidos pelo Radar. Pesquise no Radar para ampliar a base."
    return ref


def consultar_compras(cliente, codigo: str, uf: str = "", meses: int = 12, servico: bool = None,
                      max_paginas: int = 3, hoje: date = None) -> Referencia:
    """Preços unitários HOMOLOGADOS em compras públicas (Compras.gov.br, Pesquisa de Preço) pelo código
    CATMAT (material) ou CATSER (serviço). servico=None tenta material e, sem resultado, serviço."""
    codigo = "".join(ch for ch in str(codigo or "") if ch.isdigit())
    ref = Referencia(fonte="compras", codigo=codigo)
    if not codigo:
        ref.aviso = "Informe o código CATMAT/CATSER do item."
        return ref
    hoje = hoje or date.today()
    inicio = (hoje - timedelta(days=int(meses) * 30)).isoformat() if meses else ""
    tentativas = [False, True] if servico is None else [bool(servico)]
    brutos = []
    for e_servico in tentativas:
        params = {"pagina": 1, "tamanhoPagina": 100}
        if e_servico:
            url = URL_PRECO_SERVICO
            params["codigoItemCatalogo"] = codigo
        else:
            url = URL_PRECO_MATERIAL
            params.update(tipo="codigoItemCatalogo", codigo=codigo)
        if uf:
            params["estado"] = uf
        if inicio:
            params.update(dataCompraInicio=inicio, dataCompraFim=hoje.isoformat())
        for pagina in range(1, max_paginas + 1):
            params["pagina"] = pagina
            dados = cliente.get_json(url, params, origem="pesquisa_preco") or {}
            lote = dados.get("resultado") or []
            ref.total_fonte = int(dados.get("totalRegistros") or ref.total_fonte or 0)
            brutos.extend(lote)
            if not lote or not int(dados.get("paginasRestantes") or 0):
                break
        if brutos:
            break
    for b in brutos:
        p = _dec(b.get("precoUnitario"))
        if p is None or p <= ZERO:
            continue
        ref.amostras.append({"data": str(b.get("dataResultado") or b.get("dataCompra") or "")[:10],
                             "orgao": b.get("nomeOrgao") or b.get("nomeUasg") or "", "uf": b.get("estado") or "",
                             "municipio": b.get("municipio") or "", "quantidade": _dec(b.get("quantidade")),
                             "preco": p, "fornecedor": b.get("nomeFornecedor") or "", "marca": b.get("marca") or "",
                             "descricao": b.get("descricaoItem") or "",
                             "unidade": b.get("siglaUnidadeFornecimento") or b.get("siglaUnidadeMedida") or "",
                             "origem": str(b.get("idCompra") or "")})
    ref.amostras.sort(key=lambda a: a["data"], reverse=True)
    ref.minimo, ref.mediana, ref.maximo = estatisticas(a["preco"] for a in ref.amostras)
    if not ref.amostras:
        ref.aviso = "Nenhum preço homologado encontrado para este código no período."
    return ref


def _json_amostra(a: dict) -> dict:
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in a.items()}


def salvar_referencia(item_id: int, ref: Referencia) -> None:
    con = database.conexao()
    with con:
        con.execute(
            "INSERT INTO referencias_preco (item_id, fonte, codigo, amostras, minimo, mediana, maximo, detalhes, "
            "consultado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now','localtime')) "
            "ON CONFLICT(item_id, fonte) DO UPDATE SET codigo=excluded.codigo, amostras=excluded.amostras, "
            "minimo=excluded.minimo, mediana=excluded.mediana, maximo=excluded.maximo, detalhes=excluded.detalhes, "
            "consultado_em=excluded.consultado_em",
            (item_id, ref.fonte, ref.codigo, ref.n, para_db(ref.minimo), para_db(ref.mediana), para_db(ref.maximo),
             json.dumps([_json_amostra(a) for a in ref.amostras[:60]], ensure_ascii=False)))


def referencias(licitacao_id: int) -> dict:
    """{item_id: {fonte: {amostras, minimo, mediana, maximo, consultado_em, codigo}}}"""
    saida = {}
    for r in database.conexao().execute(
            "SELECT r.* FROM referencias_preco r JOIN itens i ON i.id = r.item_id WHERE i.licitacao_id = ?",
            (licitacao_id,)):
        d = dict(r)
        for k in ("minimo", "mediana", "maximo"):
            d[k] = de_db(d[k])
        saida.setdefault(r["item_id"], {})[r["fonte"]] = d
    return saida


def texto_referencia(refs_item: dict) -> str:
    """Resumo para a tabela: prioriza preços homologados; senão valores estimados (marcados 'est.')."""
    if not refs_item:
        return "—"
    c = refs_item.get("compras")
    if c and c.get("mediana") is not None:
        return fmt_numero(c["mediana"], 2)
    r = refs_item.get("radar")
    if r and r.get("mediana") is not None:
        return fmt_numero(r["mediana"], 2) + " est."
    return "—"


# ==========================================================================
# Pedido de cotação aos fornecedores
# ==========================================================================

def _empresa() -> dict:
    try:
        r = database.conexao().execute("SELECT * FROM empresa WHERE id = 1").fetchone()
    except Exception:  # noqa: BLE001
        r = None
    d = dict(r) if r else {}
    nome = d.get("nome_fantasia") or d.get("razao_social") or database.obter_config("empresa", "")
    return {"nome": nome or "", "cnpj": d.get("cnpj") or "", "telefone": d.get("telefone") or "",
            "email": d.get("email") or ""}


def _nome_arquivo(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "_", t).strip("_")[:40] or "pedido"


def linhas_pedido(itens) -> list:
    """Somente o que o fornecedor precisa para cotar: item, descrição, unidade e quantidade.
    Teto, custos e margens NÃO são enviados (informação comercial interna)."""
    return [{"item": it["numero_item"], "descricao": it["descricao"], "unidade": it.get("unidade") or "un",
             "quantidade": it["quantidade"]} for it in itens]


def texto_pedido(lic: dict, itens, prazo_iso: str, fornecedor: str = "") -> str:
    emp = _empresa()
    linhas = [f"Olá{(' ' + fornecedor) if fornecedor else ''}! Solicitamos cotação para os itens abaixo "
              f"(licitação {lic.get('numero') or ''}).", ""]
    for ln in linhas_pedido(itens):
        linhas.append(f"• Item {ln['item']}: {ln['descricao']} — {fmt_qtd(ln['quantidade'])} {ln['unidade']}")
    linhas += ["", "Por favor, informe preço unitário, marca/modelo, prazo de entrega, validade da proposta, "
                   "condição de pagamento e se o frete está incluso."]
    if prazo_iso:
        linhas.append(f"Responder até {data_br(prazo_iso)}.")
    if emp["nome"]:
        linhas += ["", f"{emp['nome']}" + (f" · {emp['telefone']}" if emp["telefone"] else "")
                   + (f" · {emp['email']}" if emp["email"] else "")]
    return "\n".join(linhas)


def url_email(email: str, assunto: str, corpo: str) -> str:
    """mailto: abre o programa de e-mail do usuário com o texto pronto (o envio é feito por ele)."""
    q = urllib.parse.urlencode({"subject": assunto, "body": corpo}, quote_via=urllib.parse.quote)
    return f"mailto:{urllib.parse.quote(email or '', safe='@.,')}?{q}"


def gerar_pedido_excel(lic: dict, itens, prazo_iso: str, fornecedor: str, destino: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    emp = _empresa()
    wb = Workbook()
    ws = wb.active
    ws.title = "Pedido de cotação"
    ws["A1"] = "Pedido de cotação"
    ws["A1"].font = Font(size=14, bold=True, color="142D3B")
    ws["A2"] = f"Solicitante: {emp['nome'] or '—'}" + (f" · CNPJ {emp['cnpj']}" if emp["cnpj"] else "")
    ws["A3"] = f"Fornecedor: {fornecedor or '—'}   ·   Referência: licitação {lic.get('numero') or ''}"
    ws["A4"] = f"Responder até: {data_br(prazo_iso) or 'não definido'}   ·   Emitido em {datetime.now():%d/%m/%Y}"
    cab = ["Item", "Descrição", "Unid.", "Qtd.", "Preço unitário (R$)", "Preço total (R$)", "Marca / modelo",
           "Prazo de entrega", "Frete incluso? (S/N)", "Observações"]
    larg = [7, 60, 8, 10, 18, 18, 24, 16, 14, 30]
    for c, (t, w) in enumerate(zip(cab, larg), start=1):
        cel = ws.cell(row=6, column=c, value=t)
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor="142D3B")
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[chr(64 + c)].width = w
    for n, ln in enumerate(linhas_pedido(itens), start=7):
        ws.cell(row=n, column=1, value=ln["item"])
        ws.cell(row=n, column=2, value=ln["descricao"]).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=n, column=3, value=ln["unidade"])
        ws.cell(row=n, column=4, value=float(ln["quantidade"]) if ln["quantidade"] is not None else None)
        ws.cell(row=n, column=6, value=f"=IF(E{n}=\"\",\"\",D{n}*E{n})")
        for col in (5, 6):
            ws.cell(row=n, column=col).number_format = '"R$" #,##0.00'
    ult = 7 + len(itens) + 1
    ws.cell(row=ult, column=1, value="Validade da proposta: ____   Condição de pagamento: ____   "
                                     "Contato: ____").font = Font(italic=True, color="6B7C8A")
    wb.properties.creator = "AtivaLICITEI"
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    wb.save(destino)
    return destino


def gerar_pedido_pdf(lic: dict, itens, prazo_iso: str, fornecedor: str, destino: str) -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    try:
        from relatorio_estrategico import _registrar_fontes
        fonte, negrito = _registrar_fontes()
    except Exception:  # noqa: BLE001
        fonte, negrito = "Helvetica", "Helvetica-Bold"
    emp = _empresa()
    st_t = ParagraphStyle("t", fontName=negrito, fontSize=15, leading=19, textColor=colors.HexColor("#142D3B"))
    st_n = ParagraphStyle("n", fontName=fonte, fontSize=9, leading=12)
    st_c = ParagraphStyle("c", fontName=fonte, fontSize=8, leading=10)
    st_cb = ParagraphStyle("cb", parent=st_c, fontName=negrito, textColor=colors.white)
    P = lambda t, s=st_n: Paragraph(escape(str(t)), s)  # noqa: E731
    os.makedirs(os.path.dirname(destino) or ".", exist_ok=True)
    doc = SimpleDocTemplate(destino, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Pedido de cotação {lic.get('numero') or ''}",
                            author=emp["nome"] or "AtivaLICITEI", creator="AtivaLICITEI")
    h = []
    logo = os.path.join(database.ASSETS_DIR, "logo_original.png")
    if os.path.exists(logo):
        img = Image(logo, width=42 * mm, height=14 * mm)
        img.hAlign = "LEFT"
        h.append(img)
    h += [P("Pedido de cotação", st_t), Spacer(1, 4)]
    h.append(P(f"Solicitante: {emp['nome'] or '—'}" + (f" · CNPJ {emp['cnpj']}" if emp["cnpj"] else "")
               + (f" · {emp['telefone']}" if emp["telefone"] else "") + (f" · {emp['email']}" if emp["email"] else "")))
    h.append(P(f"Fornecedor: {fornecedor or '—'} · Referência: licitação {lic.get('numero') or ''}"))
    h.append(P(f"Responder até: {data_br(prazo_iso) or 'não definido'} · Emitido em {datetime.now():%d/%m/%Y}"))
    h.append(Spacer(1, 8))
    dados = [[P(t, st_cb) for t in ("Item", "Descrição", "Unid.", "Qtd.", "Preço unit. (R$)", "Marca / modelo")]]
    for ln in linhas_pedido(itens):
        dados.append([P(ln["item"], st_c), P(ln["descricao"], st_c), P(ln["unidade"], st_c),
                      P(fmt_qtd(ln["quantidade"]), st_c), "", ""])
    t = Table(dados, colWidths=[12 * mm, 88 * mm, 14 * mm, 16 * mm, 26 * mm, 26 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#142D3B")),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#DCE3EA")),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    h += [t, Spacer(1, 10),
          P("Informe também: prazo de entrega, validade da proposta, condição de pagamento, garantia e se o frete "
            "está incluso no preço.")]
    doc.build(h)
    return destino


def registrar_pedido(licitacao_id: int, fornecedor: str, itens_ids, prazo_iso: str, canal: str, arquivos) -> int:
    con = database.conexao()
    fid = None
    if fornecedor:
        r = con.execute("SELECT id FROM fornecedores WHERE nome = ? COLLATE NOCASE", (fornecedor,)).fetchone()
        fid = r[0] if r else None
    with con:
        return con.execute(
            "INSERT INTO pedidos_cotacao (licitacao_id, fornecedor_id, fornecedor, itens, prazo_resposta, canal, arquivos) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (licitacao_id, fid, fornecedor or "", json.dumps([int(i) for i in itens_ids]), prazo_iso or "", canal,
             json.dumps(list(arquivos or []), ensure_ascii=False))).lastrowid


def pedidos(licitacao_id: int) -> list:
    return [dict(r) for r in database.conexao().execute(
        "SELECT * FROM pedidos_cotacao WHERE licitacao_id = ? ORDER BY id DESC", (licitacao_id,))]


def marcar_pedido(pid: int, situacao: str) -> None:
    if situacao not in ("aguardando", "respondido", "cancelado"):
        raise ValueError("Situação inválida.")
    con = database.conexao()
    with con:
        con.execute("UPDATE pedidos_cotacao SET situacao = ? WHERE id = ?", (situacao, pid))


def resumo_pedidos(licitacao_id: int, hoje: date = None) -> dict:
    hoje = hoje or date.today()
    ag = [p for p in pedidos(licitacao_id) if p["situacao"] == "aguardando"]
    atrasados = [p for p in ag if _data(p["prazo_resposta"]) and _data(p["prazo_resposta"]) < hoje]
    return {"aguardando": len(ag), "atrasados": len(atrasados)}

def unidade_portfolio(texto):
    chave = "".join(c for c in unicodedata.normalize("NFKD", (texto or "").casefold())
                    if not unicodedata.combining(c)).strip().rstrip(".")
    return {
        "unidade": "un", "unidades": "un", "und": "un",
        "meses": "mes", "mensalidade": "mes",
        "h": "hora", "horas": "hora",
        "quilometro": "km", "quilometros": "km", "km rodado": "km",
        "dias": "dia", "diarias": "diaria",
    }.get(chave, chave)


def ficha_portfolio(item, oferta, copiar_preco=False):
    """Copia a referência e valida a unidade antes de transferir um custo."""
    import portfolio

    if item.get("natureza") and item["natureza"] != oferta["tipo"]:
        raise ValueError("Selecione uma oferta com a mesma natureza do item do edital.")
    if copiar_preco:
        unidade = unidade_portfolio(item.get("unidade"))
        if not unidade or unidade != unidade_portfolio(oferta.get("unidade")):
            raise ValueError("O custo só pode ser copiado quando as unidades de medição coincidirem.")
        custo = portfolio.custo_unitario(oferta)
        if custo is None or custo < ZERO:
            raise ValueError("A oferta não tem custo de referência completo. Confira os valores no Portfólio.")
    campos = portfolio.SERVICO if oferta["tipo"] == "Serviço" else ("marca", "modelo", *portfolio.TECNICOS)
    ficha = {k: oferta.get(k) for k in (
        "id", "tipo", "nome", "fornecedor", "unidade", "ficha", "oferta", "datasheet",
        "compra", "venda", "imposto", "data_preco", "nota_comercial", *campos)}
    custo_final = portfolio.custo_unitario(oferta)
    if oferta.get("fiscal_ativo"):
        from portfolio_fiscal import CAMPOS_PARECER

        ficha.update({k: oferta.get(k) for k in CAMPOS_PARECER})
    ficha.update(custo_final=str(custo_final) if custo_final is not None else None,
                 custo_copiado=bool(copiar_preco), unidade_edital=item.get("unidade") or "")
    return ficha


def texto_ficha_portfolio(ficha):
    import portfolio

    origem = ficha.get("fornecedor") or "Execução própria"
    custo = fmt_moeda(de_db(ficha.get("custo_final", ficha.get("compra"))), "a confirmar")
    cabecalho = f"{ficha['nome']} · {origem}\nCusto de referência: {custo} por {ficha.get('unidade') or 'unidade a conferir'}"
    if ficha.get("data_preco"):
        cabecalho += f" · {ficha['data_preco']}"
    campos = portfolio.SERVICO if ficha["tipo"] == "Serviço" else {"marca": "Marca", "modelo": "Modelo", **portfolio.TECNICOS}
    linhas = [cabecalho]
    linhas.extend(f"{rotulo}: {ficha[chave]}" for chave, rotulo in campos.items() if ficha.get(chave))
    linhas.extend(ficha[chave] for chave in ("ficha", "nota_comercial", "oferta", "datasheet") if ficha.get(chave))
    return "\n".join(linhas)
