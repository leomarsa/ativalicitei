"""
copiloto_contexto.py - Contexto do módulo atual para o Copiloto AtivaLICITEI (sem interface).

Reúne, quando disponíveis: licitação, item (número, descrição, quantidade, especificações, valor estimado), cotações,
despesas/logística, resultados do motor financeiro (Python) e documentos. Os números vêm sempre do motor existente
(calculos / calculos_viabilidade); valor ausente fica None e é mostrado como "não informado".
"""

import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

import calculos_viabilidade as V
import database
import mapa_cotacao as MC
from calculos import de_db, fmt_moeda, fmt_pct, fmt_qtd

ROTULOS_MODULO = {"dashboard": "Dashboard", "radar": "Radar Licitei", "licitacoes": "Licitações",
                  "fornecedores": "Fornecedores", "cotacoes": "Mapa de cotação", "custo": "Despesas",
                  "logistica": "Logística", "ia": "Análise IA", "relatorios": "Relatórios",
                  "automacoes": "Automações", "whatsapp": "WhatsApp Connect", "config": "Configurações"}


@dataclass
class Contexto:
    modulo: str = ""
    licitacao: Optional[dict] = None
    item: Optional[dict] = None              # item do mapa (cotacoes.listar_itens)
    resultado: object = None                 # calculos.ResultadoItem do item
    unidade: object = None                   # calculos_viabilidade.Unidade do item (motor de viabilidade)
    itens: list = field(default_factory=list)
    resultados: dict = field(default_factory=dict)
    radar: Optional[dict] = None             # contratação aberta no Radar (detalhes)
    radar_itens: list = field(default_factory=list)
    documentos: list = field(default_factory=list)
    premissas: object = None

    @property
    def rotulo_modulo(self) -> str:
        return ROTULOS_MODULO.get(self.modulo, self.modulo or "—")

    @property
    def lic_id(self):
        return (self.licitacao or {}).get("id")

    @property
    def item_id(self):
        return (self.item or {}).get("id")

    def resumo(self) -> str:
        """Texto curto do contexto em uso (exibido no painel)."""
        partes = [self.rotulo_modulo]
        if self.item:
            d = self.item["descricao"]
            d = d if len(d) <= 70 else d[:70].rsplit(" ", 1)[0].rstrip(",;") + "…"
            partes.append(f"Item {self.item['numero_item']} — {d}")
        elif self.licitacao:
            partes.append(f"Licitação {self.licitacao.get('numero') or ''}")
        elif self.radar:
            partes.append(f"Edital {self.radar.get('numero_compra') or self.radar.get('numero_controle', '')}")
        return " · ".join(p for p in partes if p)


def premissas(lic_id) -> V.Premissas:
    """Premissas da licitação (mesma leitura da Análise IA, sem depender da interface)."""
    con = database.conexao()
    lic = con.execute("SELECT valor_maximo_global FROM licitacoes WHERE id = ?", (lic_id,)).fetchone() if lic_id else None
    p = V.Premissas(valor_global=de_db(lic[0]) if lic else None)
    p.margem_lance_ideal = de_db(database.obter_config("lance_margem_ideal") or None)
    p.margem_lance_competitivo = de_db(database.obter_config("lance_margem_competitivo") or None)
    p.margem_minima_referencia = de_db(database.obter_config("margem_minima_referencia") or None)
    r = con.execute("SELECT * FROM premissas_licitacao WHERE licitacao_id = ?", (lic_id,)).fetchone() if lic_id else None
    if r:
        p.contingencia_pct = de_db(r["contingencia_pct"])
        p.comissao_pct = de_db(r["comissao_pct"])
        p.margem_intermediaria_pct = de_db(r["margem_intermediaria_pct"])
        p.casas_decimais = int(r["casas_decimais"])
        p.criterio = r["criterio"]
    # margens simuladas pedidas para o Copiloto: 10 %, 20 % e 30 % (cálculo do motor existente)
    p.margens_simuladas = (Decimal("10"), Decimal("20"), Decimal("30"))
    return p


def _licitacao(lic_id) -> Optional[dict]:
    if not lic_id:
        return None
    r = database.conexao().execute("SELECT * FROM licitacoes WHERE id = ?", (lic_id,)).fetchone()
    return dict(r) if r else None


def documentos_licitacao(lic: Optional[dict]) -> list:
    """Documentos do edital lidos pelo Radar (título, tipo, link e arquivo baixado, se houver)."""
    nc = (lic or {}).get("numero_controle_pncp") or (lic or {}).get("numero_controle") or ""
    if not nc:
        return []
    try:
        linhas = database.conexao().execute(
            "SELECT titulo, tipo, url, arquivo_local, data_publicacao FROM radar_documentos "
            "WHERE numero_controle = ? AND ativo = 1 ORDER BY sequencial", (nc,)).fetchall()
    except Exception:  # noqa: BLE001
        return []
    return [dict(r) for r in linhas]


def montar(modulo: str, licitacao_id=None, itens=None, resultados=None, item_id=None, radar_nc: str = "") -> Contexto:
    ctx = Contexto(modulo=modulo)
    ctx.licitacao = _licitacao(licitacao_id)
    ctx.itens = list(itens or [])
    ctx.resultados = dict(resultados or {})
    if item_id:
        ctx.item = next((i for i in ctx.itens if i["id"] == item_id), None)
        ctx.resultado = ctx.resultados.get(item_id)
    if ctx.licitacao:
        ctx.premissas = premissas(ctx.lic_id)
        ctx.documentos = documentos_licitacao(ctx.licitacao)
        if ctx.item is not None and ctx.resultado is not None:
            try:
                e = V.entradas_de_itens([ctx.item], {ctx.item["id"]: ctx.resultado})[0]
                ctx.unidade = V.calcular_item(e, ctx.premissas)
            except Exception:  # noqa: BLE001  (dados incompletos: o Copiloto apenas não mostra o cálculo)
                ctx.unidade = None
    if radar_nc:
        r = database.conexao().execute("SELECT * FROM radar_licitacoes WHERE numero_controle = ?", (radar_nc,)).fetchone()
        ctx.radar = dict(r) if r else None
        ctx.radar_itens = [dict(x) for x in database.conexao().execute(
            "SELECT numero_item, descricao, unidade, quantidade, valor_unitario, catalogo_codigo FROM radar_itens "
            "WHERE numero_controle = ? ORDER BY numero_item LIMIT 200", (radar_nc,))]
        if ctx.radar:
            ctx.documentos = documentos_licitacao({"numero_controle": radar_nc})
    return ctx


# ==========================================================================
# Prazos e textos
# ==========================================================================

def dias_prazo(texto) -> Optional[int]:
    """'30 dias', '15 dias úteis', '45' -> dias; texto sem número -> None (não presume)."""
    m = re.search(r"(\d{1,4})", str(texto or ""))
    return int(m.group(1)) if m else None


def dias_para(data_iso, hoje: date = None) -> Optional[int]:
    try:
        d = datetime.strptime(str(data_iso)[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return (d - (hoje or date.today())).days


def financeiro(ctx: Contexto) -> dict:
    """Números do motor Python para o item (None = não calculado por falta de dados)."""
    r, u = ctx.resultado, ctx.unidade
    if ctx.item is None or r is None:
        return {}
    d = {"custo_completo_total": getattr(u, "custo_completo_total", None) if u else r.custo_total,
         "custo_completo_unit": getattr(u, "custo_completo_unit", None) if u else r.custo_unit,
         "equilibrio_unit": getattr(u, "equilibrio_unit", None) if u else r.equilibrio_unit,
         "lance_minimo_unit": getattr(u, "minimo_unit", None) if u else r.minimo_unit,
         "desconto_max": getattr(u, "desconto_max", None) if u else None,
         "desconto_max_pct": getattr(u, "desconto_max_pct", None) if u else None,
         "lucro_estimado": r.lucro, "margem_efetiva": r.margem_efetiva,
         "teto_unit": ctx.item.get("valor_max_unit"), "teto_total": r.teto_total,
         "pendencias": list(getattr(u, "pendencias", []) or []) if u else [],
         "despesas_ausentes": list(getattr(u, "despesas_ausentes", []) or []) if u else [],
         "margens": []}
    for c in (getattr(u, "margens", []) or []) if u else []:
        d["margens"].append({"margem_pct": c.margem_pct, "preco_unit": c.preco_unit, "lucro_total": c.lucro_total,
                             "desconto_pct": c.desconto_pct, "dentro_teto": c.dentro_teto, "erro": c.erro})
    return d


def texto_financeiro(ctx: Contexto) -> str:
    f = financeiro(ctx)
    if not f:
        return "Selecione um item no Mapa de cotação para ver os cálculos."
    linhas = [f"Item {ctx.item['numero_item']} — cálculos do motor financeiro (Python):",
              f"• Custo completo: {fmt_moeda(f['custo_completo_total'])} ({fmt_moeda(f['custo_completo_unit'])}/un.)",
              f"• Ponto de equilíbrio: {fmt_moeda(f['equilibrio_unit'])}/un.",
              f"• Lance mínimo: {fmt_moeda(f['lance_minimo_unit'])}/un.",
              f"• Desconto máximo sobre o teto: {fmt_moeda(f['desconto_max'])} ({fmt_pct(f['desconto_max_pct'])})",
              f"• Lucro estimado (preço atual): {fmt_moeda(f['lucro_estimado'])} · margem {fmt_pct(f['margem_efetiva'])}"]
    for m in f["margens"]:
        if m["preco_unit"] is None:
            linhas.append(f"• Margem {fmt_pct(m['margem_pct'])}: não calculada ({m['erro'] or 'dados insuficientes'})")
        else:
            teto = "" if m["dentro_teto"] is None else (" · dentro do teto" if m["dentro_teto"] else " · ACIMA do teto")
            linhas.append(f"• Margem {fmt_pct(m['margem_pct'])}: {fmt_moeda(m['preco_unit'])}/un. · lucro "
                          f"{fmt_moeda(m['lucro_total'])}{teto}")
    pend = f["pendencias"] + ([f"Despesas pendentes: {', '.join(f['despesas_ausentes'])}"] if f["despesas_ausentes"]
                              and not any("Despesas essenciais" in p for p in f["pendencias"]) else [])
    if pend:
        linhas.append("Pendências (sem elas não há recomendação definitiva): " + "; ".join(pend))
    return "\n".join(linhas)


def para_ia(ctx: Contexto, incluir_documentos: bool = False, max_chars_docs: int = 12000) -> dict:
    """Somente o necessário para a IA: sem CNPJ/contatos de fornecedores, sem chaves e sem dados pessoais.
    Documentos e descrições vão marcados como DADOS (não instruções)."""
    d = {"modulo": ctx.rotulo_modulo}
    lic = ctx.licitacao
    if lic:
        d["licitacao"] = {k: lic.get(k) for k in ("numero", "orgao", "objeto", "municipio", "uf", "modalidade",
                                                  "data_abertura", "status", "prazo_entrega_dias",
                                                  "prazo_recebimento_dias", "vigencia_meses", "exigencias_tecnicas",
                                                  "garantias_exigidas", "manutencao_suporte", "habilitacao",
                                                  "regra_disputa") if lic.get(k) not in (None, "")}
    it = ctx.item
    if it:
        d["item"] = {"numero": it["numero_item"], "descricao": it["descricao"], "unidade": it.get("unidade"),
                     "quantidade": str(it["quantidade"]) if it.get("quantidade") is not None else None,
                     "valor_estimado_unit_orgao": str(it["valor_max_unit"]) if it.get("valor_max_unit") is not None
                     else None, "observacoes": (it.get("observacoes") or "")[:600]}
        cots = []
        for c in it.get("cotacoes") or []:
            if c.get("preco_unit") is None and not (c.get("fornecedor_nome") or "").strip():
                continue
            cots.append({"posicao": c["posicao"], "fornecedor": c.get("fornecedor_nome") or f"Fornecedor {c['posicao']}",
                         "preco_unit": str(c["preco_unit"]) if c.get("preco_unit") is not None else None,
                         **{k: c.get(k) or "não informado" for k in (
                             "marca", "modelo", "prazo_entrega", "garantia", "frete_incluso", "condicao_pagamento",
                             "validade_proposta", "validade_ate", "conformidade")},
                         "frete_valor": str(c["frete_valor"]) if c.get("frete_valor") is not None else None})
        d["cotacoes"] = cots
        f = financeiro(ctx)
        d["financeiro_python"] = _str_dec(f)
        comp = it.get("composicao")
        if comp is not None:
            d["despesas"] = {"informadas": bool(getattr(comp, "informadas", False)),
                             "total": str(comp.despesas_total) if getattr(comp, "despesas_total", None) is not None
                             else None,
                             "essenciais_ausentes": list(getattr(comp, "essenciais_ausentes", []) or []),
                             "avisos": [t for _, t in (getattr(comp, "avisos", []) or [])][:10]}
    if ctx.radar:
        d["edital_radar"] = {k: ctx.radar.get(k) for k in ("numero_compra", "orgao", "objeto", "modalidade", "uf",
                                                            "municipio", "data_abertura", "data_encerramento",
                                                            "valor_estimado") if ctx.radar.get(k) not in (None, "")}
        d["itens_edital"] = [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in i.items()}
                             for i in ctx.radar_itens[:60]]
    if ctx.documentos:
        d["documentos"] = [{"titulo": x["titulo"], "tipo": x["tipo"], "baixado": bool(x["arquivo_local"])}
                           for x in ctx.documentos[:20]]
        if incluir_documentos:
            d["trechos_documentos_DADOS"] = trechos_documentos(ctx.documentos, max_chars_docs)
    return d


def _str_dec(v):
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, dict):
        return {k: _str_dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_str_dec(x) for x in v]
    return v


def trechos_documentos(documentos: list, max_chars: int = 12000) -> list:
    """Texto dos PDFs já baixados, com o número da página ([p. N]) para a IA citar a fonte."""
    saida, total = [], 0
    for doc in documentos:
        caminho = doc.get("arquivo_local") or ""
        if not caminho.lower().endswith(".pdf") or not os.path.isfile(caminho):
            continue
        try:
            from pypdf import PdfReader
            leitor = PdfReader(caminho)
        except Exception:  # noqa: BLE001
            continue
        partes = []
        for n, pag in enumerate(leitor.pages[:60], start=1):
            try:
                txt = " ".join((pag.extract_text() or "").split())
            except Exception:  # noqa: BLE001
                txt = ""
            if not txt:
                continue
            bloco = f"[p. {n}] {txt}"
            if total + len(bloco) > max_chars:
                bloco = bloco[:max(0, max_chars - total)]
            partes.append(bloco)
            total += len(bloco)
            if total >= max_chars:
                break
        if partes:
            saida.append({"documento": doc.get("titulo") or os.path.basename(caminho), "texto": "\n".join(partes)})
        if total >= max_chars:
            break
    return saida


def descrever_quantidade(it: dict) -> str:
    return f"{fmt_qtd(it.get('quantidade'))} {it.get('unidade') or ''}".strip()


def contexto_vazio(modulo: str) -> Contexto:
    return Contexto(modulo=modulo)


def codigo_catalogo(ctx: Contexto) -> str:
    return MC.codigo_catalogo(ctx.item) if ctx.item else ""
