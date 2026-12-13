"""
analise_ia.py - Tela "Análise com IA" (AtivaLICITEI AI — Analista de Viabilidade),
relatório estratégico de lances, premissas, histórico e aba de configuração da IA.

Os dados vêm diretamente do SQLite (nenhum formulário redundante). Os cálculos são
feitos por calculos_viabilidade.py; a IA (agente_ia.py) apenas interpreta.
"""

import json
import re
import sys
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from decimal import Decimal
from tkinter import ttk

import agente_ia
import analise_complementar
import calculos_viabilidade as V
import cotacoes
import database
import estilo as E
import licitacoes
from despesas_calc import NOME_SITUACAO
from calculos import ErroValor, de_db, fmt_moeda, fmt_numero, fmt_pct, fmt_qtd, para_campo, para_db, parse_decimal

CORES = {V.VERDE: E.POSITIVO, V.AMARELO: E.AMARELO, V.LARANJA: E.LARANJA, V.VERMELHO: E.NEGATIVO,
         V.CINZA: "#8A97A3"}
FUNDOS = {V.VERDE: "#EAF6EF", V.AMARELO: "#FFF7E0", V.LARANJA: "#FFEEDD", V.VERMELHO: "#FDECEC",
          V.CINZA: "#F0F2F4"}
CRITERIOS = {"item": "Por item", "lote": "Por lote", "global": "Global"}
AVISO_HUMANO = ("Apoio à decisão para uso interno. A participação e cada lance exigem validação humana; "
                "nenhum lance é enviado automaticamente e a IA não altera custos, margens ou cotações.")


# ==========================================================================
# Dados
# ==========================================================================

def obter_premissas(lic_id) -> V.Premissas:
    lic = licitacoes.obter(lic_id)
    r = database.conexao().execute("SELECT * FROM premissas_licitacao WHERE licitacao_id = ?", (lic_id,)).fetchone()
    p = V.Premissas(valor_global=lic["valor_maximo_global"] if lic else None)
    regra = (lic or {}).get("regra_disputa")
    p.margem_lance_ideal = de_db(database.obter_config("lance_margem_ideal") or None)
    p.margem_lance_competitivo = de_db(database.obter_config("lance_margem_competitivo") or None)
    p.margem_minima_referencia = de_db(database.obter_config("margem_minima_referencia") or None)
    if r:
        p.contingencia_pct = de_db(r["contingencia_pct"])
        p.comissao_pct = de_db(r["comissao_pct"])
        p.margem_intermediaria_pct = de_db(r["margem_intermediaria_pct"])
        p.casas_decimais = int(r["casas_decimais"])
        p.criterio = r["criterio"]
        try:
            p.cenarios = tuple(Decimal(x) for x in r["cenarios"].split(";") if x.strip())
        except Exception:  # noqa: BLE001
            p.cenarios = (Decimal("5"), Decimal("10"), Decimal("15"))
        try:
            p.margens_simuladas = tuple(Decimal(x) for x in r["margens_simuladas"].split(";") if x.strip())
        except Exception:  # noqa: BLE001
            p.margens_simuladas = (Decimal("10"), Decimal("20"), Decimal("30"))
    if not r and regra in ("item", "lote", "global"):
        p.criterio = regra
    return p


def salvar_premissas(lic_id, p: V.Premissas):
    con = database.conexao()
    database.marcar_analises_desatualizadas(lic_id)
    with con:
        con.execute(
            "INSERT INTO premissas_licitacao (licitacao_id, contingencia_pct, comissao_pct, margem_intermediaria_pct, "
            "casas_decimais, criterio, cenarios, margens_simuladas) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(licitacao_id) DO UPDATE SET "
            "contingencia_pct=excluded.contingencia_pct, comissao_pct=excluded.comissao_pct, "
            "margem_intermediaria_pct=excluded.margem_intermediaria_pct, casas_decimais=excluded.casas_decimais, "
            "criterio=excluded.criterio, cenarios=excluded.cenarios, margens_simuladas=excluded.margens_simuladas",
            (lic_id, para_db(p.contingencia_pct), para_db(p.comissao_pct), para_db(p.margem_intermediaria_pct),
             p.casas_decimais, p.criterio, ";".join(str(c) for c in p.cenarios),
             ";".join(str(m) for m in p.margens_simuladas)))


def executar_analise(lic_id):
    """Lê tudo do SQLite e executa o motor financeiro. Retorna (licitação, itens, análise)."""
    lic = licitacoes.obter(lic_id)
    itens = cotacoes.listar_itens(lic_id)
    resultados = {it["id"]: cotacoes.calcular(it) for it in itens}
    analise = V.analisar(V.entradas_de_itens(itens, resultados), obter_premissas(lic_id))
    analise.complemento = analise_complementar.complementar(lic, itens, resultados, analise)
    return lic, itens, analise


def salvar_analise(lic_id, analise, parecer: str, ia=None) -> int:
    origem = (f"IA: {ia['modelo']}" if ia else
              "Python (parecer de IA indisponível)" if getattr(analise, "aviso_ia", None) else "Python (sem IA)")
    con = database.conexao()
    with con:
        return con.execute(
            "INSERT INTO analises (licitacao_id, classificacao, origem, versao_dados, premissas_json, resultado_json, "
            "ia_json, parecer) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (lic_id, analise.consolidado.classificacao, origem, analise.versao_dados,
             json.dumps(V.para_dict(analise.premissas), ensure_ascii=False),
             json.dumps({"consolidado": V.para_dict(analise.consolidado),
                         "unidades": [V.para_dict(u) for u in analise.unidades]}, ensure_ascii=False),
             json.dumps(ia, ensure_ascii=False) if ia else None, parecer)).lastrowid


def listar_analises(lic_id=None):
    sql = ("SELECT a.id, a.criada_em, a.classificacao, a.origem, a.versao_dados, a.desatualizada, a.validada_por, "
           "a.validada_em, l.numero FROM analises a JOIN licitacoes l ON l.id = a.licitacao_id")
    args = ()
    if lic_id:
        sql += " WHERE a.licitacao_id = ?"
        args = (lic_id,)
    out = [dict(r) for r in database.conexao().execute(sql + " ORDER BY a.id DESC", args)]
    for r in out:
        r["classificacao"] = V.normalizar_classificacao(r["classificacao"])
    return out


def obter_analise(aid):
    r = database.conexao().execute("SELECT * FROM analises WHERE id = ?", (aid,)).fetchone()
    return dict(r) if r else None


def validar_analise(aid, nome):
    con = database.conexao()
    with con:
        con.execute("UPDATE analises SET validada_por = ?, validada_em = datetime('now','localtime') WHERE id = ?",
                    (nome.strip(), aid))


def data_br(iso):
    try:
        return datetime.strptime(iso, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return iso or ""


# ==========================================================================
# Parecer / relatório estratégico (texto em seções, reutilizado no PDF/Excel)
# ==========================================================================

def _m(v):
    return fmt_moeda(v)


def premissas_texto(p: V.Premissas) -> list:
    return [
        f"Critério de julgamento: {CRITERIOS.get(p.criterio, p.criterio)}",
        "Reserva de contingência: " + (fmt_pct(p.contingencia_pct) if p.contingencia_pct is not None else "NÃO INFORMADA"),
        "Comissões sobre a venda: " + (fmt_pct(p.comissao_pct) if p.comissao_pct is not None else "não aplicável"),
        "Margem intermediária: " + (fmt_pct(p.margem_intermediaria_pct) if p.margem_intermediaria_pct is not None
                                    else "média entre a desejada e a mínima de cada item"),
        f"Precisão dos lances: {p.casas_decimais} casas decimais (preços unitários arredondados para cima)",
        "Cenários de aumento de custos: " + ", ".join(fmt_pct(c) for c in p.cenarios),
        "Cenários automáticos de margem de lucro: " + " / ".join(fmt_pct(m) for m in p.margens_simuladas),
        "Margens desejada e mínima, impostos e despesas: conforme cadastro de cada item",
    ]


GRUPOS_RELATORIO = (("participacao", "Despesas de participação"), ("aquisicao", "Aquisição complementar"),
                    ("operacional", "Despesas operacionais"), ("administrativa", "Despesas administrativas"),
                    ("tributaria", "Tributos em R$"), ("financeira", "Custos financeiros"))


def grupos_custos(u) -> list:
    """[(rótulo, valor)] dos grupos de custo de uma unidade/consolidado (só os que têm valor)."""
    cat = u.despesas_categoria or {}
    return [(n, cat[k]) for k, n in GRUPOS_RELATORIO if k in cat]


TITULOS_RELATORIO = ("Resumo executivo", "Identificação da licitação", "Fornecedores", "Composição detalhada de custos",
                     "Logística", "Análise tributária", "Margem por item", "Simulações de margem (10 %, 20 % e 30 %)",
                     "Estratégia de lances", "Limite mínimo de lance", "Desconto máximo", "Capital de giro", "Riscos",
                     "Dados pendentes", "Recomendações de redução de custos", "Parecer final")
SN = {"sim": "Sim", "nao": "Não", "parcial": "Parcialmente", "": "não informado", None: "não informado"}


def _ia_dados(ia):
    return (ia or {}).get("dados") or {}


def _parecer_ia(d):
    return V.normalizar_classificacao(d.get("parecer_final") or d.get("classificacao_sugerida") or "")


def divergencias(analise, ia) -> list:
    return analise_complementar.verificar_divergencia(analise, ia) if ia else []


def _preco(u, campo):
    return _m(getattr(u, f"{campo}_unit" if u.tipo == "item" else f"{campo}_total"))


def gerar_relatorio(lic, analise, ia=None, data=None) -> list:
    """Retorna [(título, [linhas])] com as 16 seções do relatório estratégico (base de conhecimento)."""
    c, p = analise.consolidado, analise.premissas
    comp = getattr(analise, "complemento", None) or {}
    d = _ia_dados(ia)
    div = divergencias(analise, ia)
    cap = comp.get("capital") or getattr(analise, "capital", None)
    pend = comp.get("dados_pendentes", [])
    data = data or datetime.now().strftime("%d/%m/%Y %H:%M")
    S = {}

    # 1. Resumo executivo ------------------------------------------------
    criticos = [r for r in analise.riscos if r.nivel in ("crítico", "alto")]
    L = [f"PARECER DO SISTEMA: {c.classificacao}" + (" — NÃO CONCLUSIVO (divergência com a IA)" if div else ""),
         c.diagnostico,
         f"Valor máximo: {_m(c.valor_maximo_global)} · Custo completo: {_m(c.custo_total)} · Proposta inicial: "
         f"{_m(c.inicial_total)} · Lance mínimo autorizado: {_m(c.minimo_total)}",
         f"Lucro estimado no lance inicial: {_m(c.lucro_total)} ({fmt_pct(c.margem_ponderada)}) · Desconto máximo: "
         f"{_m(c.desconto_max)} ({fmt_pct(c.desconto_max_pct)})",
         f"Capital de giro: necessidade {_m(cap.necessidade) if cap else '—'} · risco {cap.nivel if cap else '—'}",
         f"Riscos altos/críticos: {len(criticos)} · Dados pendentes: {len(pend)}"]
    if d.get("resumo_executivo"):
        L += ["", "[IA] " + d["resumo_executivo"]]
    L += ["⚠ " + x for x in div]
    S[1] = L

    # 2. Identificação -----------------------------------------------------
    ed = comp.get("edital") or {}
    L = [f"Licitação: {lic['numero']}", f"Órgão: {lic['orgao'] or '—'}", f"Objeto: {lic['objeto'] or '—'}",
         f"Município/UF: {lic['municipio'] or '—'}{' / ' + lic['uf'] if lic.get('uf') else ''}",
         f"Abertura: {licitacoes.data_iso_para_br(lic['data_abertura']) or '—'}   ·   Status: {lic['status']}",
         f"Modalidade: {ed.get('modalidade') or 'não informada'} · Critério de julgamento: "
         f"{CRITERIOS.get(p.criterio, p.criterio)}",
         f"Prazo de entrega/execução: {_dias(ed.get('prazo_entrega_dias'))} · Recebimento: "
         f"{_dias(ed.get('prazo_recebimento_dias'))} · Vigência: "
         f"{str(ed['vigencia_meses']) + ' meses' if ed.get('vigencia_meses') is not None else 'não informada'}",
         f"Condição de pagamento do órgão: {ed.get('condicao_pagamento_orgao') or 'não informada'}",
         f"Equipe presencial: {SN.get(ed.get('equipe_presencial'), '—')} · Terceirização permitida: "
         f"{SN.get(ed.get('terceirizacao_permitida'), '—')}"]
    for k, rot in licitacoes.CAMPOS_TEXTO_EDITAL:
        L.append(f"{rot}: {ed.get(k) or 'não informado'}")
    L += [f"Data da análise: {data}   ·   Versão dos dados: {analise.versao_dados}", "Premissas financeiras:"]
    L += ["   • " + x for x in premissas_texto(p)]
    if d.get("identificacao_licitacao"):
        L.append("[IA] " + d["identificacao_licitacao"])
    S[2] = L

    # 3. Fornecedores --------------------------------------------------------
    L = []
    for f in comp.get("fornecedores", []):
        L.append(f"Item {f['item']} — {f['descricao']}")
        for ct in f["cotacoes"]:
            marca = " ".join(x for x in (ct["marca"], ct["modelo"]) if x)
            L.append(f"   {'► ' if ct['usado'] else '   '}{ct['fornecedor']}{' (' + marca + ')' if marca else ''}: "
                     f"{_m(ct['preco_unit'])}{' · menor preço' if ct['menor'] else ''} · atende ao edital "
                     f"{SN.get(ct['conformidade'])} · frete {SN.get(ct['frete_incluso'])} · seguro "
                     f"{SN.get(ct['seguro_incluso'])} · prazo {ct['prazo_entrega'] or '—'} · estoque "
                     f"{ct['estoque'] or '—'} · garantia {ct['garantia'] or '—'} · pagamento "
                     f"{ct['condicao_pagamento'] or '—'} · validade {ct['validade_proposta'] or '—'}")
        L += ["      ⚠ " + o for o in f["observacoes"]]
    if not L:
        L = [f"{u.rotulo}: {u.fornecedor or 'sem fornecedor selecionado'} — {_m(u.aquisicao_unit)} unit."
             for u in analise.itens]
    L += [f"[IA] Item {x['item']}: {x['avaliacao']}" for x in d.get("analise_fornecedores", [])]
    S[3] = L

    # 4. Composição de custos ---------------------------------------------
    L = [f"Aquisição: {_m(c.aquisicao_total)} · Despesas: {_m(c.despesas_total)} · Reserva de contingência: "
         f"{_m(c.contingencia_total)} · Custo completo: {_m(c.custo_total)}",
         "Despesas por grupo: " + (" · ".join(f"{n} {_m(v)}" for n, v in grupos_custos(c)) or "nenhuma lançada"),
         f"Impostos e comissões no lance inicial: {_m(c.impostos_total + c.comissao_total)} · Garantias recuperáveis "
         f"(fora do custo): {_m(c.recuperaveis_total)}"]
    for u in analise.itens:
        L.append(f"{u.rotulo} — {u.descricao} ({fmt_qtd(u.quantidade)} {u.unidade_medida})")
        L.append(f"   Aquisição: {_m(u.aquisicao_unit)} unit. / {_m(u.aquisicao_total)} total · Despesas: "
                 f"{_m(u.despesas_total)} · Contingência: {_m(u.contingencia)} · Custo completo: "
                 f"{_m(u.custo_completo_unit)} unit. / {_m(u.custo_completo_total)} total")
        grupos = grupos_custos(u)
        if grupos:
            L.append("   Grupos: " + " · ".join(f"{n} {_m(v)}" for n, v in grupos))
        for ln in u.composicao:
            if ln["automatico"]:
                continue
            valor = (fmt_pct(ln["pct_faturamento"]) + " s/ faturamento" if ln["pct_faturamento"] is not None
                     else _m(ln["valor"]) if ln["valor"] is not None else "—")
            L.append(f"      - {ln['tipo']} ({ln['origem']}, {NOME_SITUACAO.get(ln['situacao'], ln['situacao'])}): "
                     f"{valor}{' — garantia recuperável, fora do custo' if ln['recuperavel'] else ''}")
    ac = d.get("analise_custos")
    if ac:
        L += ["[IA] Custos diretos: " + ac["custos_diretos"], "[IA] Custos indiretos: " + ac["custos_indiretos"]]
        L += ["[IA] Possível duplicidade: " + x for x in ac["possiveis_duplicidades"]]
        L += ["[IA] Custo possivelmente excessivo: " + x for x in ac["custos_excessivos"]]
    S[4] = L

    # 5. Logística -----------------------------------------------------------
    S[5] = linhas_logistica(lic, ia, comp.get("logistica"))

    # 6. Tributária ----------------------------------------------------------
    tb = comp.get("tributaria") or {}
    L = [f"Regime tributário: {tb.get('regime') or 'NÃO INFORMADO'} · Validado pela contabilidade: "
         f"{'sim' + (' (' + tb['validado_em'] + ')' if tb.get('validado_em') else '') if tb.get('validado') else 'NÃO'}",
         f"UF de origem: {tb.get('uf_origem') or '—'} · UF de destino: {tb.get('uf_destino') or '—'}"]
    for x in tb.get("itens", []):
        L.append(f"   Item {x['item']} ({x['natureza_presumida']}): impostos {fmt_pct(x['impostos_pct'])}"
                 + (f" + tributos lançados {fmt_pct(x['tributos_lancados_pct'])}" if x["tributos_lancados_pct"] else "")
                 + f" = {fmt_pct(x['total_pct'])} sobre o faturamento")
    L += ["Validar: " + x for x in tb.get("validar", [])]
    L += ["⚠ " + x for x in tb.get("pendencias", [])]
    if tb.get("observacoes"):
        L.append("Observações: " + tb["observacoes"])
    L.append("Nenhuma alíquota é presumida: só são usados os percentuais cadastrados em cada item.")
    at = d.get("analise_tributaria")
    if at:
        L += ["[IA] " + at["situacao"]] + ["[IA] Validar: " + x for x in at["pontos_a_validar"]]
    S[6] = L

    # 7. Margem por item -----------------------------------------------------
    L = [f"{u.rotulo}: desejada {fmt_pct(u.margem_pct)} · intermediária {fmt_pct(u.margem_intermediaria_pct)} · "
         f"mínima autorizada {fmt_pct(u.margem_minima_pct)} · efetiva no lance inicial {fmt_pct(u.margem_efetiva)} · "
         f"máxima possível no teto {fmt_pct(u.margem_no_teto)} · lucro {_m(u.lucro_unit)} unit. / {_m(u.lucro_total)} "
         "total" for u in analise.itens]
    L += ["   ℹ " + o for u in analise.itens for o in u.observacoes]
    S[7] = L

    # 8. Simulações ---------------------------------------------------------
    L = ["Preço = custo completo ÷ (1 − impostos − comissões − margem); margem sobre a receita."]
    for u in analise.unidades:
        partes = []
        for cm in u.margens:
            if cm.erro:
                partes.append(f"{fmt_pct(cm.margem_pct)}: {cm.erro}")
            else:
                preco = cm.preco_unit if u.tipo == "item" else cm.preco_total
                partes.append(f"{fmt_pct(cm.margem_pct)}: {_m(preco)} ({'dentro do teto' if cm.dentro_teto else 'ACIMA DO TETO'}"
                              f", lucro {_m(cm.lucro_total)}, desconto {fmt_pct(cm.desconto_pct)})")
        L.append(f"   • {u.rotulo}: " + " · ".join(partes))
    if d.get("avaliacao_cenarios_margem"):
        L.append("[IA] " + d["avaliacao_cenarios_margem"])
    S[8] = L

    # 9. Estratégia de lances --------------------------------------------------
    L = [f"Margens configuradas: ideal {fmt_pct(p.margem_lance_ideal) if p.margem_lance_ideal is not None else '—'} · "
         f"competitivo {fmt_pct(p.margem_lance_competitivo) if p.margem_lance_competitivo is not None else '—'} · "
         f"mínima de referência {fmt_pct(p.margem_minima_referencia) if p.margem_minima_referencia is not None else '—'}"]
    for u in analise.unidades:
        suf = " unit." if u.tipo == "item" else " total"
        ini = (f"SEM lance autorizado dentro do teto (mínimo autorizado acima do teto)" if u.sem_desconto_aceitavel
               else f"{_preco(u, 'inicial')}{suf}{' (limitado ao teto)' if u.inicial_limitado_teto else ''}")
        L.append(f"{u.rotulo} [{u.classificacao}]"
                 f"{' (valores parciais: há dados pendentes)' if u.classificacao == V.DADOS_INSUFICIENTES else ''}:"
                 f" 1) Inicial {ini} · 2) Ideal {_preco(u, 'lance_ideal')}"
                 f"{' — ' + u.lance_ideal_situacao if u.lance_ideal_situacao else ''} · 3) Competitivo "
                 f"{_preco(u, 'lance_competitivo')}{' — ' + u.lance_competitivo_situacao if u.lance_competitivo_situacao else ''}"
                 f" · 4) Mínimo autorizado {_preco(u, 'minimo')} · Equilíbrio {_preco(u, 'equilibrio')}")
        if u.lance is not None and not u.lance.erros:
            L.append(f"   Lance informado {_m(u.lance.lance_unit)}: lucro {_m(u.lance.lucro)}, margem "
                     f"{fmt_pct(u.lance.margem)} — {u.lance.mensagem}")
    L.append("Nenhum lance é enviado automaticamente; preços acima do teto não são recomendados.")
    if d.get("estrategia_lances") or d.get("estrategia_negociacao"):
        L.append("[IA] " + (d.get("estrategia_lances") or d.get("estrategia_negociacao")))
    for it in d.get("itens", []):
        L.append(f"[IA] {it['unidade']} — {it['recomendacao']}: {it['estrategia']} (cenário: "
                 f"{it['cenario_margem_recomendado']})")
    S[9] = L

    # 10. Limite mínimo de lance --------------------------------------------
    L = []
    for u in analise.unidades:
        L.append(f"{u.rotulo}: NÃO descer abaixo de {_m(u.minimo_unit)} unit. / {_m(u.minimo_total)} total "
                 f"(margem mínima autorizada {fmt_pct(u.margem_minima_pct) if u.tipo == 'item' else 'por item'}; "
                 f"margem efetiva {fmt_pct(u.margem_no_minimo)})"
                 + (" — acima do teto: não existe lance autorizado" if u.sem_desconto_aceitavel else ""))
    L.append("Preços unitários arredondados para cima (nunca reduzem a margem).")
    for it in d.get("itens", []):
        if it.get("margem_minima_sugerida_pct") is not None:
            L.append(f"[IA] {it['unidade']}: sugere margem mínima de {it['margem_minima_sugerida_pct']} % "
                     "(NÃO aplicada automaticamente)")
    S[10] = L

    # 11. Desconto máximo ---------------------------------------------------
    L = ["Desconto máximo (%) = (1 − lance mínimo autorizado ÷ valor de referência) × 100."]
    L += [f"{u.rotulo}: {_m(u.desconto_max)} ({fmt_pct(u.desconto_max_pct)})"
          + (" — NÃO existe desconto financeiramente aceitável nas condições cadastradas." if u.sem_desconto_aceitavel else "")
          for u in analise.unidades]
    L.append(f"Global: {_m(c.desconto_max)} ({fmt_pct(c.desconto_max_pct)})")
    S[11] = L

    # 12. Capital de giro --------------------------------------------------
    S[12] = linhas_capital(cap, d)

    # 13. Riscos -------------------------------------------------------------
    L = [f"[{r.nivel.upper()}] {r.unidade} ({getattr(r, 'categoria', '') or 'financeiro'}): {r.texto}"
         for r in analise.riscos] or ["Nenhum risco relevante detectado."]
    if c.cenarios:
        L.append("Cenários adversos de aumento de custos (lance inicial mantido):")
        for cen in c.cenarios:
            L.append(f"   • +{fmt_pct(cen.aumento_pct)}: custo {_m(cen.custo_completo)}, lucro {_m(cen.lucro)}, margem "
                     f"{fmt_pct(cen.margem)}, novo mínimo {_m(cen.minimo_total)}, desconto máx. "
                     f"{fmt_pct(cen.desconto_max_pct)} — {cen.classificacao}")
    for r in d.get("riscos", d.get("riscos_financeiros", [])):
        L.append(f"[IA · {r['nivel'].upper()}{' · ' + r['categoria'] if r.get('categoria') else ''}] {r['descricao']}")
    S[13] = L

    # 14. Dados pendentes -------------------------------------------------
    L = ["   • " + x for x in pend] or ["Nenhum dado pendente identificado pelo sistema."]
    L += ["[IA] " + x for x in d.get("dados_pendentes", [])]
    L += ["[IA] Despesa possivelmente esquecida: " + x for x in d.get("despesas_possivelmente_esquecidas", [])]
    L += ["[IA] Inconsistência: " + x for x in d.get("inconsistencias", [])]
    S[14] = L

    # 15. Redução de custos ------------------------------------------------
    L = ["   • " + x for x in comp.get("reducao_custos", [])]
    L += ["[IA] " + x for x in d.get("reducao_custos", [])]
    S[15] = L or ["—"]

    # 16. Parecer final ------------------------------------------------------
    L = [f"PARECER: {c.classificacao}" + (" — NÃO CONCLUSIVO até validação humana (divergência)" if div else ""),
         c.diagnostico]
    if comp.get("ressalvas_parecer"):
        L.append("Ressalvas: " + "; ".join(comp["ressalvas_parecer"]) + ".")
    L += ["Recomendações:"] + ["   • " + r for r in analise.recomendacoes]
    if ia:
        L += ["", f"Parecer da IA ({ia['modelo']}): {_parecer_ia(d) or '—'}"]
        for chave in ("justificativa_parecer", "parecer_viabilidade"):
            if d.get(chave):
                L.append(d[chave])
        if d.get("recomendacao_participacao"):
            L.append("Recomendação de participação: " + d["recomendacao_participacao"])
        for it in d.get("itens", []):
            L.append(f"   • {it['unidade']} — {it['recomendacao']}: {it['justificativa']}")
        if d.get("conclusao_executiva"):
            L.append("Conclusão executiva: " + d["conclusao_executiva"])
        L += ["⚠ " + a for a in div + ia.get("avisos", [])]
    elif getattr(analise, "aviso_ia", None):
        L += ["", "⚠ " + analise.aviso_ia]
    L += ["", AVISO_HUMANO]
    S[16] = L
    vazio = re.compile(r"^\[IA[^\]]*\]\s*([^:]*:)?\s*$")
    return [(f"{n}. {TITULOS_RELATORIO[n - 1]}", [x for x in S[n] if not vazio.match(x)] or ["—"])
            for n in range(1, 17)]


def _dias(v):
    return "não informado" if v is None else f"{v} dias"


def linhas_capital(cap, d=None) -> list:
    if cap is None:
        return ["Capital de giro não analisado."]
    L = [f"Necessidade antes do recebimento (aquisição + despesas + garantias): {_m(cap.necessidade)}",
         f"Capital de giro disponível: {_m(cap.disponivel) if cap.disponivel is not None else 'NÃO INFORMADO'}"
         + (f" · saldo {_m(cap.saldo)} · comprometimento {fmt_pct(cap.comprometimento_pct)}" if cap.saldo is not None else ""),
         f"Prazos: entrega {_dias(cap.prazo_entrega_dias)} · recebimento {_dias(cap.prazo_recebimento_dias)} · "
         f"exposição estimada {_dias(cap.dias_exposicao)}",
         f"Custo financeiro mensal: {fmt_pct(cap.taxa_mensal_pct) if cap.taxa_mensal_pct is not None else 'não informado'}"
         + (f" · custo do capital no prazo normal {_m(cap.custo_financeiro)}" if cap.custo_financeiro is not None else ""),
         f"Nível de risco: {cap.nivel.upper()}", "Atraso no pagamento do órgão (cenários adversos):"]
    for a in cap.atrasos:
        L.append(f"   • +{a.atraso_dias} dias: exposição {_dias(a.dias_exposicao)} · custo extra "
                 f"{_m(a.custo_financeiro_extra) if a.custo_financeiro_extra is not None else 'não calculável'}"
                 + (f" · lucro {_m(a.lucro_apos)} ({fmt_pct(a.margem_apos)})" if a.lucro_apos is not None else ""))
    L += ["⚠ " + x for x in cap.pendencias] + ["ℹ " + x for x in cap.observacoes]
    L.append("Faturamento não é caixa: o desembolso ocorre antes do recebimento; garantias recuperáveis imobilizam "
             "capital, mas não são despesa.")
    d = d or {}
    if d.get("capital_giro"):
        L.append("[IA] " + d["capital_giro"])
    elif (d.get("analise_custos") or {}).get("necessidade_capital_giro"):
        L.append("[IA] " + d["analise_custos"]["necessidade_capital_giro"])
    return L


def dados_logistica(lic) -> dict:
    try:
        import logistica
        return logistica.dados_ia(lic["id"])
    except Exception:  # noqa: BLE001
        return {"trajetos": []}


def linhas_logistica(lic, ia=None, dados=None) -> list:
    d = dados if dados is not None else dados_logistica(lic)
    if not d.get("trajetos"):
        linhas = ["Nenhum deslocamento cadastrado (Licitações › Logística e deslocamento)."]
    else:
        linhas = [f"Custo logístico total (trajetos completos): {_m(d['total_logistica'])} · {fmt_qtd(d['viagens_total'])}"
                  f" viagem(ns) · {fmt_numero(d['km_total'], 1)} km rodoviários · trajetos pendentes: "
                  f"{d['trajetos_pendentes']}",
                  "Por finalidade: " + (" · ".join(f"{k} {_m(v)}" for k, v in d["por_finalidade"].items()) or "—")]
        for t in d["trajetos"]:
            viag = (f"{fmt_qtd(t['visitas_mes'])}/mês × {fmt_qtd(t['meses'])} meses" if t["contrato_continuado"]
                    else f"{fmt_qtd(t['viagens']) or '?'} viagem(ns)")
            linhas.append(f"   • {t['finalidade']} [{t.get('modal', 'Rodoviário')}] — {t['origem']} → {t['destino_municipio_uf'] or 'destino'} "
                          f"({t['aplicacao']}): {fmt_numero(t['distancia_ida_km'], 1, '?')} km ida"
                          f"{' + volta' if t['considera_retorno'] else ''} [{t['fonte_distancia']}], {viag}, veículo "
                          f"{t['veiculo'] or '—'} · por viagem {_m(t['custo_por_viagem'])} · total {_m(t['custo_total'])}")
            for p in t["pendencias"]:
                linhas.append(f"      ⚠ Pendente: {p}")
        linhas.append("Os custos logísticos já estão na composição de custos (não são somados duas vezes).")
    ex = d.get("alternativas_execucao")
    if ex:
        linhas.append("Comparação de execução (equipe própria × equipe local × fornecedor):")
        for o in ex["opcoes"]:
            linhas.append(f"   • {o['alternativa']}: {_m(o['valor']) if o['valor'] is not None else '—'} ({o['situacao']})"
                          + (f" · prazo {o['prazo']}" if o.get("prazo") else ""))
        linhas.append("   " + ex["conclusao"])
    al = (ia or {}).get("dados", {}).get("analise_logistica") if ia else None
    if al:
        linhas += ["[IA] Impacto da distância: " + al["impacto_distancia"],
                   "[IA] Custos de deslocamento: " + al["custos_deslocamento"],
                   "[IA] Visitas técnicas e manutenção: " + al["visitas_e_manutencao"]]
        if al.get("comparacao_execucao"):
            linhas.append("[IA] Equipe própria × local × fornecedor: " + al["comparacao_execucao"])
        linhas += ["[IA] Risco logístico: " + x for x in al["riscos_logisticos"]]
        linhas += ["[IA] Otimização: " + x for x in al["otimizacao_viagens"]]
    return linhas


def relatorio_em_texto(secoes) -> str:
    return "\n\n".join(t + "\n" + "\n".join(l) for t, l in secoes)


# ==========================================================================
# Janela principal do módulo
# ==========================================================================

class JanelaAnaliseIA(tk.Toplevel):
    COLS = [("unidade", "Item/Lote", 80, "w"), ("descricao", "Descrição", 220, "w"), ("qtd", "Qtd.", 50, "center"),
            ("forn", "Fornecedor", 130, "w"), ("custo_u", "Custo compl. unit.", 120, "e"),
            ("custo_t", "Custo compl. total", 125, "e"), ("teto", "Teto unit.", 110, "e"),
            ("inicial", "Lance inicial", 115, "e"), ("ideal", "Lance ideal", 115, "e"),
            ("compet", "Competitivo", 115, "e"), ("inter", "Intermediário", 115, "e"),
            ("final", "Mínimo autorizado", 125, "e"), ("equil", "Equilíbrio", 110, "e"),
            ("m_teto", "Margem no teto", 100, "e"), ("lucro", "Lucro (inicial)", 115, "e"),
            ("margem", "Margem", 75, "e"), ("desc", "Desconto máx.", 115, "e"), ("desc_p", "Desc. %", 70, "e"),
            ("lance", "Lance informado", 115, "e"), ("m_lance", "Margem lance", 90, "e"),
            ("classe", "Classificação", 170, "w")]

    def __init__(self, master, lic_id, aba="diagnostico", com_chatgpt=False, ao_alterar=None, disponiveis=None):
        super().__init__(master)
        self.title("Análise com IA — AtivaLICITEI AI")
        self.configure(bg=E.FUNDO)
        disponiveis = licitacoes.listar() if disponiveis is None else disponiveis
        self._licitacoes = {l["id"]: l for l in disponiveis}
        self.lic_id = lic_id if lic_id in self._licitacoes else next(iter(self._licitacoes), None)
        self.ao_alterar = ao_alterar
        self.contexto = {}
        self.analise = self.lic = self.itens = None
        self.ia = None
        self._fila = queue.Queue()
        self._ocupado = False
        self._id_parecer = None
        self._inicio_parecer = None
        largura, altura = min(1500, self.winfo_screenwidth() - 40), min(900, self.winfo_screenheight() - 80)
        E.centralizar(self, master.winfo_toplevel(), largura, altura)
        try:
            self.state("zoomed")
        except tk.TclError:
            pass
        self._montar()
        self.bind("<Escape>", lambda e: self.destroy())
        self.analisar()
        self.nb.select({"diagnostico": 0, "margens": 1, "estrategia": 2, "parecer": 5}.get(aba, 0))
        if com_chatgpt:
            alvo = self.lic_id
            self.after(300, lambda: self.analisar_chatgpt() if self.lic_id == alvo else None)

    # ---------------------------------------------------------------- layout
    def _montar(self):
        topo = ttk.Frame(self, padding=(14, 8, 14, 5))
        topo.pack(fill="x")
        topo.columnconfigure(1, weight=1)
        ttk.Label(topo, text="Viabilidade e Estratégia de Lances", style="Titulo.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(topo, text="Licitação").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(5, 0))
        self.cb_licitacao = ttk.Combobox(topo, state="readonly", width=40, values=[
            f'{l["numero"]} · {l.get("orgao") or "Órgão não informado"} · {l.get("municipio") or "Município não informado"} · #{lid}'
            for lid, l in self._licitacoes.items()])
        self.cb_licitacao.grid(row=1, column=1, sticky="ew", pady=(5, 0))
        if self.lic_id is not None:
            self.cb_licitacao.current(list(self._licitacoes).index(self.lic_id))
        self.cb_licitacao.bind("<<ComboboxSelected>>", self._trocar_licitacao)
        self.lb_lic = ttk.Label(topo, style="Suave.TLabel")
        self.lb_lic.grid(row=2, column=0, columnspan=2, sticky="w", pady=(5, 0))

        barra = ttk.Frame(self, padding=(14, 3, 14, 4))
        barra.pack(fill="x")
        estado = ttk.Frame(barra)
        estado.pack(fill="x")
        acoes = ttk.Frame(barra)
        acoes.pack(fill="x", pady=(3,0))
        self.selo = tk.Label(estado, text="", font=(E.FONTE, 12, "bold"), fg=E.BRANCO, bg=CORES[V.CINZA],
                             padx=8, pady=3)
        self.selo.pack(side="left")
        self.lb_estado = tk.Label(estado, text="", font=E.F_PEQUENA, bg=E.FUNDO, fg=E.TEXTO_SUAVE, justify="left")
        self.lb_estado.pack(side="left", padx=12)
        self.bt_gpt = ttk.Button(acoes, text="Gerar parecer com IA", style="Accent.TButton",
                                 command=self.analisar_chatgpt)
        self.bt_gpt.pack(side="left", padx=(0, 6))
        ttk.Button(acoes, text="Atualizar diagnóstico", command=self.analisar).pack(side="left", padx=(0, 6))
        ttk.Button(acoes, text="Premissas", command=self.premissas).pack(side="left", padx=(0, 6))
        ttk.Button(acoes, text="Salvar análise", command=self.salvar).pack(side="left")
        exportar = ttk.Menubutton(acoes, text="Relatórios e exportação")
        menu = tk.Menu(exportar, tearoff=False)
        menu.add_command(label="Gerar relatório", command=self.gerar_relatorio)
        menu.add_command(label="Exportar PDF", command=self.exportar_pdf)
        menu.add_command(label="Exportar Excel", command=self.exportar_excel)
        exportar.configure(menu=menu)
        exportar.pack(side="right")

        self.lb_diag = tk.Label(self, text="", bg=E.FUNDO, fg=E.TEXTO, font=(E.FONTE, 10), anchor="w",
                                justify="left", wraplength=1400)
        self.lb_diag.pack(fill="x", padx=20, pady=(0, 6))

        self.faixa_parecer = ttk.Frame(self, padding=(8, 4))
        self.faixa_parecer.columnconfigure(0, weight=1)
        self.lb_etapa_parecer = ttk.Label(self.faixa_parecer, anchor="w")
        self.lb_etapa_parecer.grid(row=0, column=0, sticky="ew")
        self.lb_tempo_parecer = ttk.Label(self.faixa_parecer, style="Suave.TLabel")
        self.lb_tempo_parecer.grid(row=0, column=1, sticky="e", padx=(10, 0))
        self.barra_parecer = ttk.Progressbar(self.faixa_parecer, mode="indeterminate")
        self.barra_parecer.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        cards = ttk.Frame(self, padding=(8, 0, 8, 4))
        cards.pack(fill="x")
        self.cards = {}
        defs = (("edital", "Valor máximo do edital"), ("custo", "Custo completo"), ("inicial", "Proposta inicial"),
                ("minimo", "Valor mínimo global"), ("lucro", "Lucro estimado"), ("desconto", "Desconto máximo"))
        for i, (k, t) in enumerate(defs):
            cards.columnconfigure(i, weight=1, uniform="c")
            f = tk.Frame(cards, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
            f.grid(row=0, column=i, sticky="nsew", padx=4)
            tk.Label(f, text=t, bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA).pack(anchor="w", padx=12, pady=(8, 0))
            v = tk.Label(f, text="—", bg=E.BRANCO, fg=E.TEXTO, font=(E.FONTE, 14, "bold"))
            v.pack(anchor="w", padx=12)
            sub = tk.Label(f, text="", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA)
            sub.pack(anchor="w", padx=12, pady=(0, 8))
            self.cards[k] = (v, sub)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=18, pady=(0, 6))
        self._aba_diagnostico()
        self._aba_margens()
        self._aba_estrategia()
        self._aba_cenarios()
        self._aba_riscos()
        self._aba_parecer()
        self._aba_historico()
        self._aba_contexto()

        rod = tk.Frame(self, bg="#FFF7E0")
        rod.pack(fill="x")
        tk.Label(rod, text="⚠  " + AVISO_HUMANO, bg="#FFF7E0", fg="#7A5B00", font=E.F_PEQUENA, anchor="w",
                 wraplength=1400, justify="left").pack(fill="x", padx=18, pady=6)

    def _aba_diagnostico(self):
        f = ttk.Frame(self.nb, padding=12)
        self.nb.add(f, text="  Diagnóstico  ")
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        self.ind = {}
        esq = ttk.LabelFrame(f, text="Indicadores financeiros (calculados pelo Python)", padding=12)
        esq.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        linhas = (("edital", "Valor máximo do edital"), ("aquis", "Custo de aquisição"),
                  ("desp", "Custos operacionais (despesas)"), ("cont", "Reserva de contingência"),
                  ("custo", "Custo completo"), ("imp", "Impostos estimados"), ("com", "Comissões"),
                  ("ideal", "Preço ideal de venda"), ("inicial", "Proposta inicial (limitada ao teto)"),
                  ("minimo", "Preço mínimo aceitável"), ("equil", "Ponto de equilíbrio"),
                  ("desc", "Desconto máximo (R$)"), ("desc_p", "Desconto máximo (%)"),
                  ("lucro", "Lucro estimado"), ("margem", "Margem de lucro efetiva (ponderada)"))
        for i, (k, t) in enumerate(linhas):
            ttk.Label(esq, text=t).grid(row=i, column=0, sticky="w", pady=2)
            lb = ttk.Label(esq, text="—", font=E.F_NEGRITO)
            lb.grid(row=i, column=1, sticky="e", padx=(30, 0), pady=2)
            self.ind[k] = lb
        dir_ = ttk.LabelFrame(f, text="Classificação por item/lote", padding=12)
        dir_.grid(row=0, column=1, sticky="nsew")
        self.txt_classes = tk.Text(dir_, height=18, wrap="word", font=E.F_NORMAL, relief="flat", bg=E.FUNDO, bd=0)
        self.txt_classes.pack(fill="both", expand=True)
        for cor, hexa in CORES.items():
            self.txt_classes.tag_configure(cor, foreground=hexa, font=E.F_NEGRITO)
        legenda = ttk.Frame(f)
        legenda.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        for cor in (V.VERDE, V.AMARELO, V.LARANJA, V.VERMELHO, V.CINZA):
            tk.Label(legenda, text="●", fg=CORES[cor], bg=E.FUNDO, font=(E.FONTE, 12)).pack(side="left")
            tk.Label(legenda, text=V.SIGNIFICADO_COR[cor] + "    ", bg=E.FUNDO, fg=E.TEXTO_SUAVE,
                     font=E.F_PEQUENA).pack(side="left")

    def _aba_margens(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Cenários de margem  ")
        topo = ttk.Frame(f)
        topo.pack(fill="x")
        self.lb_margens = ttk.Label(topo, text="", font=E.F_NEGRITO)
        self.lb_margens.pack(side="left")
        self.var_visao = tk.StringVar(value="unit")
        for txt, val in (("Valores totais", "total"), ("Valores unitários", "unit")):
            ttk.Radiobutton(topo, text=txt, value=val, variable=self.var_visao,
                            command=self._preencher_margens).pack(side="right", padx=6)
        ttk.Label(f, text="Preço de lance = custo completo ÷ (1 − impostos − comissões − margem), arredondado para cima. "
                          "Verde: dentro do teto do edital · Vermelho: acima do teto · Cinza: dados pendentes.",
                  style="Suave.TLabel").pack(anchor="w", pady=(2, 6))
        self.q_margens = E.QuadroRolavel(f, horizontal=True)
        self.q_margens.pack(fill="both", expand=True)

    def _preencher_margens(self):
        a = self.analise
        if a is None:
            return
        grade = self.q_margens.interior
        for w in grade.winfo_children():
            w.destroy()
        unit = self.var_visao.get() == "unit"
        margens = a.premissas.margens_simuladas
        self.lb_margens.configure(text="Margens de referência: " + " / ".join(fmt_pct(m) for m in margens)
                                  + f"   ·   {CRITERIOS[a.premissas.criterio]}")
        cab = ["Item / Descrição", "Qtd.", "Custo completo", "Teto do edital"]
        for m in margens:
            cab += [f"Lance {fmt_pct(m)}", f"Lucro {fmt_pct(m)}", f"Desc. {fmt_pct(m)}"]
        cab += ["Lance informado", "Margem do lance"]
        for j, t in enumerate(cab):
            tk.Label(grade, text=t, bg=E.AZUL_PETROLEO, fg=E.BRANCO, font=(E.FONTE, 9, "bold"), padx=8, pady=6,
                     anchor="e" if j > 0 else "w").grid(row=0, column=j, sticky="nsew")
        por_item = {u.itens[0]: u for u in a.itens}
        linhas = []
        for u in a.unidades:
            if u.tipo != "item":
                linhas.append((u, True))
                linhas += [(por_item[n], False) for n in u.itens]
            else:
                linhas.append((u, False))
        linhas.append((a.consolidado, True))
        for i, (u, grupo) in enumerate(linhas, start=1):
            fundo = E.BRANCO if i % 2 else E.LINHA_ALTERNADA
            fonte = (E.FONTE, 10, "bold") if grupo else (E.FONTE, 10)
            eh_cons = isinstance(u, V.Consolidado)
            item = not eh_cons and u.tipo == "item"
            mostra_unit = unit and item
            rotulo = "TOTAL GERAL" if eh_cons else (f"{u.rotulo} • {u.descricao}" if item else u.rotulo)
            qtd = fmt_qtd(u.quantidade) if item else ""
            custo = (u.custo_completo_unit if mostra_unit else u.custo_completo_total) if not eh_cons else u.custo_total
            teto = (u.teto_unit if mostra_unit else u.teto_total) if not eh_cons else u.valor_maximo_global
            valores = [(rotulo if len(rotulo) <= 44 else rotulo[:43] + "…", None), (qtd, None), (fmt_moeda(custo), None), (fmt_moeda(teto), None)]
            for cm in u.margens:
                if cm.erro:
                    valores += [("inconclusiva" if cm.erro == "inconclusiva" else "erro", "cinza"), ("—", None), ("—", None)]
                    continue
                preco = cm.preco_unit if mostra_unit else cm.preco_total
                lucro = cm.lucro_unit if mostra_unit else cm.lucro_total
                tag = None if cm.dentro_teto is None else ("ok" if cm.dentro_teto else "acima")
                valores += [(fmt_moeda(preco), tag), (fmt_moeda(lucro), None), (fmt_pct(cm.desconto_pct), tag)]
            lance = getattr(u, "lance", None)
            if item and lance is not None and not lance.erros:
                valores += [(fmt_moeda(u.lance_unit if unit else lance.receita), None),
                            (fmt_pct(lance.margem), "ok" if lance.cor in (V.VERDE, V.AMARELO) else "acima")]
            else:
                valores += [("—", None), ("—", None)]
            for j, (txt, tag) in enumerate(valores):
                bg, fg = fundo, E.TEXTO
                if tag == "ok":
                    fg = E.POSITIVO
                elif tag == "acima":
                    bg, fg = E.FUNDO_NEGATIVO, E.NEGATIVO
                elif tag == "cinza":
                    fg = "#8A97A3"
                tk.Label(grade, text=txt, bg=bg, fg=fg, font=(fonte[0], fonte[1], "bold") if tag in ("ok", "acima") else fonte,
                         padx=8, pady=5, anchor="e" if j > 0 else "w").grid(row=i, column=j, sticky="nsew")
        quadro = tk.Frame(grade, bg=E.BRANCO)
        quadro.grid(row=len(linhas) + 1, column=0, columnspan=len(cab), sticky="ew", pady=(12, 0))
        texto = "Parecer da IA sobre os cenários: "
        if self.ia:
            texto += self.ia["dados"].get("avaliacao_cenarios_margem", "")
        else:
            acima = [f"{u.rotulo} ({fmt_pct(cm.margem_pct)})" for u in a.unidades for cm in u.margens
                     if cm.dentro_teto is False]
            texto = ("Sistema: " + ("cenários acima do teto — " + ", ".join(acima) if acima else
                                    "todos os cenários calculados cabem no teto.")
                     + "  Use “Analisar com IA” para a avaliação da IA.")
        tk.Label(quadro, text=texto, bg="#EEF7F6", fg=E.TEXTO, font=E.F_NORMAL, wraplength=1100, justify="left",
                 anchor="w", padx=12, pady=10).pack(fill="x")

    def _aba_estrategia(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Estratégia de lances por item  ")
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        quadro, self.tv = E.tabela_com_rolagem(f, self.COLS, alturas=10, selectmode="browse")
        quadro.grid(row=0, column=0, sticky="nsew")
        for cor in CORES:
            self.tv.tag_configure(cor, background=FUNDOS[cor], foreground=CORES[cor] if cor != V.VERDE else E.TEXTO)
        self.tv.tag_configure("grupo", font=E.F_NEGRITO)
        self.tv.bind("<<TreeviewSelect>>", self._selecionar_item)

        # lance dinâmico
        din = ttk.LabelFrame(f, text="Análise dinâmica do lance (recalcula a cada digitação)", padding=10)
        din.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.lb_item_lance = ttk.Label(din, text="Selecione um item na tabela.", font=E.F_NEGRITO)
        self.lb_item_lance.grid(row=0, column=0, columnspan=8, sticky="w")
        ttk.Label(din, text="Lance unitário (R$)").grid(row=1, column=0, sticky="w", pady=6)
        self.var_lance = tk.StringVar()
        ttk.Entry(din, textvariable=self.var_lance, width=16, font=(E.FONTE, 12)).grid(row=1, column=1, sticky="w", padx=6)
        self.var_lance.trace_add("write", lambda *a: self._recalcular_lance())
        ttk.Button(din, text="Registrar lance", command=self._registrar_lance).grid(row=1, column=2, padx=4)
        ttk.Button(din, text="Limpar", command=lambda: self._registrar_lance(limpar=True)).grid(row=1, column=3, padx=4)
        self.res_lance = {}
        for i, (k, t) in enumerate((("receita", "Receita prevista"), ("impostos", "Impostos"), ("lucro", "Lucro/prejuízo"),
                                    ("margem", "Margem efetiva"), ("desconto", "Desconto aplicado"),
                                    ("dist", "Distância até o lance mínimo"))):
            ttk.Label(din, text=t, style="Suave.TLabel").grid(row=2, column=i, sticky="w", padx=(0, 18))
            lb = ttk.Label(din, text="—", font=E.F_NEGRITO)
            lb.grid(row=3, column=i, sticky="w", padx=(0, 18))
            self.res_lance[k] = lb
        self.alerta_lance = tk.Label(din, text="", bg=E.FUNDO, font=E.F_NEGRITO, anchor="w", padx=10, pady=6)
        self.alerta_lance.grid(row=4, column=0, columnspan=8, sticky="ew", pady=(8, 0))

    def _aba_cenarios(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Cenários  ")
        f.rowconfigure(1, weight=1)
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text="Aumento de custos sobre o custo completo, mantendo o lance inicial. Altere os percentuais em "
                          "Premissas.", style="Suave.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        cols = [("unidade", "Item/Lote", 110, "w"), ("aum", "Aumento", 80, "e"), ("custo", "Custo completo", 140, "e"),
                ("lucro", "Lucro no lance inicial", 150, "e"), ("margem", "Margem", 90, "e"),
                ("minimo", "Novo lance mínimo (total)", 170, "e"), ("desc", "Novo desconto máx.", 150, "e"),
                ("desc_p", "Desc. %", 80, "e"), ("classe", "Classificação", 180, "w")]
        quadro, self.tv_cen = E.tabela_com_rolagem(f, cols, alturas=12)
        quadro.grid(row=1, column=0, sticky="nsew")
        for cor in CORES:
            self.tv_cen.tag_configure(cor, background=FUNDOS[cor])

    def _aba_riscos(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Riscos e recomendações  ")
        f.columnconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)
        f.rowconfigure(0, weight=1)
        self.txt_riscos = tk.Text(f, wrap="word", font=E.F_NORMAL, relief="solid", bd=1, padx=10, pady=8)
        self.txt_riscos.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.txt_recs = tk.Text(f, wrap="word", font=E.F_NORMAL, relief="solid", bd=1, padx=10, pady=8)
        self.txt_recs.grid(row=0, column=1, sticky="nsew")
        for t in (self.txt_riscos, self.txt_recs):
            t.tag_configure("titulo", font=E.F_TITULO, foreground=E.AZUL_PETROLEO)
            t.tag_configure("crítico", foreground=E.NEGATIVO, font=E.F_NEGRITO)
            t.tag_configure("alto", foreground=E.NEGATIVO)
            t.tag_configure("moderado", foreground=E.LARANJA)
            t.tag_configure("médio", foreground=E.LARANJA)
            t.tag_configure("baixo", foreground=E.TEXTO_SUAVE)
            t.tag_configure("ia", foreground=E.VERDE_PETROLEO)

    def _aba_parecer(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Relatório / Parecer  ")
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        self.txt_parecer = tk.Text(f, wrap="word", font=E.F_NORMAL, relief="solid", bd=1, padx=14, pady=10)
        sb = ttk.Scrollbar(f, command=self.txt_parecer.yview)
        self.txt_parecer.configure(yscrollcommand=sb.set)
        self.txt_parecer.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.txt_parecer.tag_configure("secao", font=E.F_TITULO, foreground=E.AZUL_PETROLEO, spacing1=10)

    def _aba_historico(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="  Histórico  ")
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        cols = [("data", "Data", 130, "w"), ("classe", "Classificação", 180, "w"), ("origem", "Origem", 200, "w"),
                ("versao", "Versão dos dados", 120, "center"), ("estado", "Situação", 120, "w"),
                ("valid", "Validação humana", 260, "w")]
        quadro, self.tv_hist = E.tabela_com_rolagem(f, cols, alturas=10)
        quadro.grid(row=0, column=0, sticky="nsew")
        self.tv_hist.tag_configure("desatualizada", foreground="#8A97A3")
        bt = ttk.Frame(f)
        bt.grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Button(bt, text="Abrir parecer salvo", command=self._abrir_salvo).pack(side="left")
        ttk.Button(bt, text="Registrar validação humana", style="Accent.TButton",
                   command=self._validar).pack(side="left", padx=8)

    # ---------------------------------------------------------------- análise
    def _trocar_licitacao(self, _=None):
        posicao = self.cb_licitacao.current()
        if self._ocupado or posicao < 0:
            return
        self.lic_id = list(self._licitacoes)[posicao]
        self.analisar()

    def _aba_contexto(self):
        aba = ttk.Frame(self.nb, padding=10)
        self.nb.add(aba, text="  Portfólio e localização  ")
        self.lb_contexto = ttk.Label(aba, justify="left")
        self.lb_contexto.pack(anchor="w", pady=(0, 8))
        quadro, self.tv_contexto = E.tabela_com_rolagem(aba, [
            ("item", "Item", 65, "w"), ("ficha", "Ficha do Portfólio", 240, "w"),
            ("origem", "Origem da referência", 175, "w"), ("unidade", "Portfólio / edital", 135, "w"),
            ("custo", "Custo ref.", 105, "e"), ("venda", "Venda ref.", 105, "e"),
            ("imposto", "Imposto ref.", 90, "e"), ("triagem", "Triagem", 155, "w"),
        ], alturas=7)
        quadro.pack(fill="both", expand=True)
        self.lb_evidencia = ttk.Label(aba, justify="left", wraplength=720)
        self.lb_evidencia.pack(anchor="w", pady=(6, 0))
        self.tv_contexto.bind("<<TreeviewSelect>>", self._mostrar_evidencias)

    def _mostrar_evidencias(self, _=None):
        sel = self.tv_contexto.selection()
        self.lb_evidencia.configure(text=self._evidencias_contexto.get(sel[0], "") if sel else "")

    def _preencher_contexto(self):
        def local(k, vazio):
            d = self.contexto[k]
            return "/".join(filter(None, (d["municipio"], d["uf"]))) or vazio

        base = local("base_empresa", "cadastre o município do emitente")
        destino = local("municipio_licitacao", "município não informado")
        self.lb_contexto.configure(text=f"Base da empresa · {base}    Município do edital · {destino}\n"
                                       "Valores do Portfólio são referências. Confira a composição da cotação e a logística.")
        self.tv_contexto.delete(*self.tv_contexto.get_children())
        self._evidencias_contexto = {}
        self.lb_evidencia.configure(text="")
        for grupo in self.contexto["correspondencias"]:
            for ficha in grupo["fichas"]:
                imposto = de_db(ficha.get("imposto_referencia_pct"))
                linha = self.tv_contexto.insert("", "end", values=(
                    grupo["item"], ficha.get("nome"), ficha["origem"],
                    f'{ficha.get("unidade") or "—"} / {grupo["unidade_edital"] or "—"}',
                    fmt_moeda(de_db(ficha.get("custo_referencia"))),
                    fmt_moeda(de_db(ficha.get("venda_referencia"))), fmt_pct(imposto),
                    ficha.get("triagem") or "Vinculada",
                ))
                partes = list(ficha.get("evidencias") or [])
                fiscal = ficha.get("composicao_fiscal")
                if fiscal:
                    base = fmt_moeda(de_db(fiscal["subtotal_conhecido"]))
                    frete = fmt_moeda(de_db(fiscal["frete"]))
                    partes.append(f'Base conhecida {base} (frete {frete}) · {fiscal["estado"]}')
                    if fiscal["cenarios"]:
                        partes.append(" · ".join(f'{c["nome"]}: {fmt_moeda(de_db(c["preco_unitario"]))}'
                                                 for c in fiscal["cenarios"]))
                    if fiscal["pendencias"]:
                        partes.append("A confirmar: " + "; ".join(fiscal["pendencias"]))
                if grupo["outras_fichas"]:
                    partes = [*partes, f'{grupo["outras_fichas"]} outra(s) referência(s) neste item']
                self._evidencias_contexto[linha] = " · ".join(partes)
            if not grupo["fichas"]:
                self.tv_contexto.insert("", "end", values=(grupo["item"], "Sem ficha relacionada"))

    def analisar(self):
        if self._ocupado or self.lic_id is None:
            return
        self.faixa_parecer.pack_forget()
        self._recalcular_analise()

    def _recalcular_analise(self):
        self.lic, self.itens, self.analise = executar_analise(self.lic_id)
        self.contexto = agente_ia.contexto_viabilidade(self.lic, self.itens)
        self._preencher_contexto()
        self.ia = None
        self._preencher()

    def _preencher(self):
        a, c, lic = self.analise, self.analise.consolidado, self.lic
        self.lb_lic.configure(text=f"Licitação {lic['numero']}  ·  {CRITERIOS[a.premissas.criterio]}")
        self.selo.configure(text=c.classificacao, bg=CORES[c.cor])
        self.lb_diag.configure(text=c.diagnostico)
        salvas = listar_analises(self.lic_id)
        if salvas:
            ult = salvas[0]
            atual = ult["versao_dados"] == a.versao_dados and not ult["desatualizada"]
            self.lb_estado.configure(
                text=f"Última análise salva: {data_br(ult['criada_em'])} ({ult['origem']})\n"
                     + ("Atualizada com os dados atuais" if atual else "DESATUALIZADA: custos ou lances mudaram desde então"),
                fg=E.POSITIVO if atual else E.NEGATIVO)
        else:
            self.lb_estado.configure(text="Nenhuma análise salva para esta licitação.", fg=E.TEXTO_SUAVE)

        k = self.cards
        k["edital"][0].configure(text=fmt_moeda(c.valor_maximo_global))
        k["edital"][1].configure(text=f"Referência analisada {fmt_moeda(c.referencia_total)}")
        k["custo"][0].configure(text=fmt_moeda(c.custo_total))
        k["custo"][1].configure(text=f"Contingência {fmt_moeda(c.contingencia_total)}")
        k["inicial"][0].configure(text=fmt_moeda(c.inicial_total))
        k["inicial"][1].configure(text=f"Intermediária {fmt_moeda(c.intermediario_total)}")
        k["minimo"][0].configure(text=fmt_moeda(c.minimo_total))
        k["minimo"][1].configure(text=f"Equilíbrio {fmt_moeda(c.equilibrio_total)}")
        cor = E.POSITIVO if c.lucro_total > 0 else (E.NEGATIVO if c.lucro_total < 0 else E.TEXTO)
        k["lucro"][0].configure(text=fmt_moeda(c.lucro_total), fg=cor)
        k["lucro"][1].configure(text=f"Margem ponderada {fmt_pct(c.margem_ponderada)}")
        k["desconto"][0].configure(text=fmt_pct(c.desconto_max_pct))
        k["desconto"][1].configure(text=fmt_moeda(c.desconto_max))

        vals = {"edital": c.valor_maximo_global, "aquis": c.aquisicao_total, "desp": c.despesas_total,
                "cont": c.contingencia_total, "custo": c.custo_total, "imp": c.impostos_total, "com": c.comissao_total,
                "ideal": c.ideal_total, "inicial": c.inicial_total, "minimo": c.minimo_total,
                "equil": c.equilibrio_total, "desc": c.desconto_max, "lucro": c.lucro_total}
        for chave, v in vals.items():
            self.ind[chave].configure(text=fmt_moeda(v))
        self.ind["desc_p"].configure(text=fmt_pct(c.desconto_max_pct))
        self.ind["margem"].configure(text=fmt_pct(c.margem_ponderada))
        if c.inconclusivos:
            self.ind["custo"].configure(text=fmt_moeda(c.custo_total) + "  (somente unidades completas)")

        t = self.txt_classes
        t.configure(state="normal")
        t.delete("1.0", "end")
        for u in a.unidades:
            t.insert("end", f"● {u.rotulo} — {u.classificacao}\n", u.cor)
            t.insert("end", f"   {u.parecer}\n\n")
        t.configure(state="disabled")

        self.tv.delete(*self.tv.get_children())
        por_item = {u.itens[0]: u for u in a.itens}
        for u in a.unidades:
            membros = [por_item[n] for n in u.itens] if u.tipo != "item" else [u]
            if u.tipo != "item":
                self.tv.insert("", "end", iid=f"g:{u.rotulo}", tags=(u.cor, "grupo"), open=True,
                               values=self._linha(u))
            for m in membros:
                self.tv.insert("", "end", iid=f"i:{m.itens[0]}", tags=(m.cor,), values=self._linha(m))

        self.tv_cen.delete(*self.tv_cen.get_children())
        for u in a.unidades + ([] if len(a.unidades) == 1 else [None]):
            cens = c.cenarios if u is None else u.cenarios
            rot = "Consolidado" if u is None else u.rotulo
            for cen in cens:
                self.tv_cen.insert("", "end", tags=(cen.cor,), values=(
                    rot, "+" + fmt_pct(cen.aumento_pct), fmt_moeda(cen.custo_completo), fmt_moeda(cen.lucro),
                    fmt_pct(cen.margem), fmt_moeda(cen.minimo_total), fmt_moeda(cen.desconto_max),
                    fmt_pct(cen.desconto_max_pct), cen.classificacao))

        self._preencher_margens()
        self._preencher_riscos()
        self._preencher_parecer()
        self._preencher_historico()
        self._recalcular_lance()

    def _linha(self, u):
        un = u.tipo == "item"
        def m(campo):
            return fmt_moeda(getattr(u, f"{campo}_unit" if un else f"{campo}_total"))
        lance = u.lance
        return (u.rotulo, u.descricao, fmt_qtd(u.quantidade) if un else "", u.fornecedor if un else "",
                fmt_moeda(u.custo_completo_unit) if un else "", fmt_moeda(u.custo_completo_total),
                fmt_moeda(u.teto_unit) if un else fmt_moeda(u.teto_total),
                m("inicial") + (" ▲teto" if u.inicial_limitado_teto and un else ""),
                m("lance_ideal") + (" ✕teto" if u.lance_ideal_situacao.startswith("inviável") else ""),
                m("lance_competitivo") + (" ✕teto" if u.lance_competitivo_situacao.startswith("inviável") else ""),
                m("intermediario"), m("minimo"),
                m("equilibrio"), fmt_pct(u.margem_no_teto) if un else "", fmt_moeda(u.lucro_total),
                fmt_pct(u.margem_efetiva), fmt_moeda(u.desconto_max), fmt_pct(u.desconto_max_pct),
                fmt_moeda(u.lance_unit) if un and u.lance_unit is not None else "",
                fmt_pct(lance.margem) if lance and not lance.erros else "", u.classificacao)

    def _preencher_riscos(self):
        a = self.analise
        t = self.txt_riscos
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "Riscos encontrados\n", "titulo")
        for r in a.riscos:
            t.insert("end", f"● [{r.nivel}] {r.unidade} ({r.categoria}): ", r.nivel)
            t.insert("end", r.texto + "\n")
        if not a.riscos:
            t.insert("end", "Nenhum risco relevante detectado.\n")
        t.insert("end", "\nDespesas potencialmente esquecidas\n", "titulo")
        for x in a.despesas_esquecidas or ["Nenhuma despesa em branco."]:
            t.insert("end", "• " + x + "\n")
        if self.ia:
            d = self.ia["dados"]
            t.insert("end", "\nRiscos apontados pela IA\n", "titulo")
            for r in d.get("riscos", d.get("riscos_financeiros", [])):
                t.insert("end", f"● [{r['nivel']}] ", V.nivel_risco(r["nivel"]))
                t.insert("end", r["descricao"] + "\n", "ia")
            for x in d.get("despesas_possivelmente_esquecidas", []):
                t.insert("end", "• Possível despesa esquecida: " + x + "\n", "ia")
            for x in d.get("inconsistencias", []):
                t.insert("end", "• Inconsistência: " + x + "\n", "ia")
            ac = d.get("analise_custos")
            if ac:
                t.insert("end", "\nAnálise de custos pela IA\n", "titulo")
                t.insert("end", "Custos diretos: " + ac["custos_diretos"] + "\n", "ia")
                t.insert("end", "Custos indiretos: " + ac["custos_indiretos"] + "\n", "ia")
                for x in ac["possiveis_duplicidades"]:
                    t.insert("end", "• Possível duplicidade: " + x + "\n", "ia")
                for x in ac["custos_excessivos"]:
                    t.insert("end", "• Custo possivelmente excessivo: " + x + "\n", "ia")
                t.insert("end", "Capital de giro: " + ac["necessidade_capital_giro"] + "\n", "ia")
            al = d.get("analise_logistica")
            if al:
                t.insert("end", "\nLogística pela IA\n", "titulo")
                for rot, chave in (("Impacto da distância", "impacto_distancia"),
                                   ("Custos de deslocamento", "custos_deslocamento"),
                                   ("Visitas e manutenção", "visitas_e_manutencao")):
                    t.insert("end", f"{rot}: {al[chave]}\n", "ia")
                for x in al["riscos_logisticos"]:
                    t.insert("end", "• Risco logístico: " + x + "\n", "ia")
                for x in al["otimizacao_viagens"]:
                    t.insert("end", "• Otimização: " + x + "\n", "ia")
        t.insert("end", "\nCapital de giro (sistema)\n", "titulo")
        cap = (getattr(a, "complemento", None) or {}).get("capital") or a.capital
        for x in linhas_capital(cap):
            t.insert("end", x + "\n", "crítico" if "CRÍTICO" in x else "")
        pend = (getattr(a, "complemento", None) or {}).get("dados_pendentes", [])
        if pend:
            t.insert("end", "\nDados pendentes\n", "titulo")
            for x in pend:
                t.insert("end", "• " + x + "\n", "moderado")
        t.configure(state="disabled")

        t = self.txt_recs
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", "Recomendações (sistema)\n", "titulo")
        for r in a.recomendacoes:
            t.insert("end", "• " + r + "\n")
        if self.ia:
            d = self.ia["dados"]
            t.insert("end", f"\nRecomendações da IA ({self.ia['modelo']})\n", "titulo")
            t.insert("end", f"Parecer da IA: {_parecer_ia(d) or '—'}\n", "ia")
            for x in divergencias(a, self.ia):
                t.insert("end", "⚠ " + x + "\n", "crítico")
            t.insert("end", d.get("recomendacao_participacao", "") + "\n\n", "ia")
            for it in d.get("itens", []):
                t.insert("end", f"• {it['unidade']} — {it['recomendacao']}: ", "ia")
                t.insert("end", f"{it['justificativa']} {it['estrategia']}\n")
                if it.get("margem_minima_sugerida_pct") is not None:
                    t.insert("end", f"   Sugestão de margem mínima: {it['margem_minima_sugerida_pct']} % "
                                    "(não aplicada automaticamente)\n", "moderado")
            t.insert("end", "\nEstratégia de lances: " + (d.get("estrategia_lances") or d.get("estrategia_negociacao", ""))
                     + "\n", "ia")
            for x in d.get("reducao_custos", []):
                t.insert("end", "• Redução de custos: " + x + "\n", "ia")
            for av in self.ia.get("avisos", []):
                t.insert("end", "⚠ " + av + "\n", "alto")
        else:
            t.insert("end", "\nClique em “Analisar com IA” para acrescentar a interpretação da IA.\n", "baixo")
        t.configure(state="disabled")

    def _preencher_parecer(self, texto_salvo=None):
        t = self.txt_parecer
        t.configure(state="normal")
        t.delete("1.0", "end")
        if texto_salvo is not None:
            t.insert("end", texto_salvo)
        else:
            for titulo, linhas in gerar_relatorio(self.lic, self.analise, self.ia):
                t.insert("end", titulo + "\n", "secao")
                t.insert("end", "\n".join(linhas) + "\n")
        t.configure(state="disabled")

    def _preencher_historico(self):
        self.tv_hist.delete(*self.tv_hist.get_children())
        for h in listar_analises(self.lic_id):
            desat = h["desatualizada"] or h["versao_dados"] != self.analise.versao_dados
            valid = f"{h['validada_por']} em {data_br(h['validada_em'])}" if h["validada_por"] else "pendente"
            self.tv_hist.insert("", "end", iid=str(h["id"]), tags=("desatualizada",) if desat else (), values=(
                data_br(h["criada_em"]), h["classificacao"], h["origem"], h["versao_dados"],
                "Desatualizada" if desat else "Atual", valid))

    # ---------------------------------------------------------------- lance dinâmico
    def _unidade_sel(self):
        sel = self.tv.selection()
        if not sel or not sel[0].startswith("i:"):
            return None
        num = sel[0][2:]
        return next((u for u in self.analise.itens if u.itens[0] == num), None)

    def _selecionar_item(self, _=None):
        u = self._unidade_sel()
        if not u:
            self.lb_item_lance.configure(text="Selecione um item (não um lote) para simular o lance.")
            return
        self.lb_item_lance.configure(text=f"{u.rotulo} — {u.descricao}   ·   lance final (mínimo) "
                                          f"{fmt_moeda(u.minimo_unit)} · teto {fmt_moeda(u.teto_unit)}")
        self.var_lance.set(para_campo(u.lance_unit) if u.lance_unit is not None else "")

    def _recalcular_lance(self):
        u = self._unidade_sel() if self.analise else None
        if not u or not self.var_lance.get().strip():
            for lb in self.res_lance.values():
                lb.configure(text="—", foreground=E.TEXTO)
            self.alerta_lance.configure(text="", bg=E.FUNDO)
            return
        try:
            lance = parse_decimal(self.var_lance.get(), "Lance")
        except ErroValor as exc:
            self.alerta_lance.configure(text=str(exc), bg=FUNDOS[V.VERMELHO], fg=E.NEGATIVO)
            return
        r = V.analisar_lance(u, lance)
        if r.erros:
            for lb in self.res_lance.values():
                lb.configure(text="—")
            self.alerta_lance.configure(text=r.mensagem, bg=FUNDOS[V.CINZA], fg=E.TEXTO)
            return
        cor = CORES[r.cor]
        self.res_lance["receita"].configure(text=fmt_moeda(r.receita))
        self.res_lance["impostos"].configure(text=fmt_moeda(r.impostos))
        self.res_lance["lucro"].configure(text=fmt_moeda(r.lucro), foreground=E.POSITIVO if r.lucro >= 0 else E.NEGATIVO)
        self.res_lance["margem"].configure(text=fmt_pct(r.margem), foreground=cor)
        self.res_lance["desconto"].configure(text=f"{fmt_moeda(r.desconto)} ({fmt_pct(r.desconto_pct)})")
        self.res_lance["dist"].configure(text=fmt_moeda(r.distancia_minimo_unit),
                                         foreground=E.NEGATIVO if (r.distancia_minimo_unit or 0) < 0 else E.TEXTO)
        self.alerta_lance.configure(text="●  " + r.mensagem, bg=cor, fg=E.BRANCO)

    def _registrar_lance(self, limpar=False):
        u = self._unidade_sel()
        if not u:
            E.erro(self, "Selecione um item na tabela.")
            return
        valor = None
        if not limpar:
            try:
                valor = parse_decimal(self.var_lance.get(), "Lance")
            except ErroValor as exc:
                E.erro(self, str(exc))
                return
            if valor is None or valor <= 0:
                E.erro(self, "Informe um lance maior que zero.")
                return
        item_id = next(it["id"] for it in self.itens if it["numero_item"] == u.itens[0])
        cotacoes.salvar_lance(item_id, valor)
        sel = self.tv.selection()
        self.analisar()
        if sel and self.tv.exists(sel[0]):
            self.tv.selection_set(sel[0])
        if self.ao_alterar:
            self.ao_alterar()

    # ---------------------------------------------------------------- IA
    def analisar_chatgpt(self):
        if self._ocupado or self.lic_id is None:
            return
        self._ocupado = True
        self.cb_licitacao.configure(state="disabled")
        self.bt_gpt.state(["disabled"])
        self.bt_gpt.configure(text="Gerando parecer…")
        self._inicio_parecer = time.monotonic()
        self.faixa_parecer.pack(fill="x", padx=14, pady=(0, 5), after=self.lb_diag)
        self.lb_etapa_parecer.configure(text="Preparando os dados da análise…")
        self._atualizar_tempo_parecer()
        self.barra_parecer.configure(mode="indeterminate", value=0)
        self.barra_parecer.start(14)
        self._id_parecer = self.after(40, self._iniciar_parecer)

    def _atualizar_tempo_parecer(self):
        minutos, segundos = divmod(int(time.monotonic() - self._inicio_parecer), 60)
        self.lb_tempo_parecer.configure(text=f"{minutos:02}:{segundos:02}")

    def _iniciar_parecer(self):
        self._id_parecer = None
        try:
            self._recalcular_analise()
            payload = agente_ia.montar_payload(self.lic, self.itens, self.analise, contexto=self.contexto)
        except Exception:
            self._encerrar_progresso("Não foi possível preparar a análise.")
            self._root().report_callback_exception(*sys.exc_info())
            return

        self.lb_etapa_parecer.configure(text="Aguardando o provedor de IA…")
        lic_id = self.lic_id

        def progresso(txt):
            self._fila.put(("prog", txt))

        def tarefa():
            try:
                self._fila.put(("ok", agente_ia.analisar(payload, lic_id, progresso)))
            except agente_ia.SemIADisponivel as exc:
                self._fila.put(("sem_ia", exc))
            except Exception as exc:  # noqa: BLE001
                self._fila.put(("erro", f"Erro inesperado na chamada da IA: {type(exc).__name__}"))
        threading.Thread(target=tarefa, daemon=True).start()
        self._id_parecer = self.after(150, self._verificar_fila)

    def _encerrar_progresso(self, texto, concluido=False):
        self._atualizar_tempo_parecer()
        self.barra_parecer.stop()
        self.barra_parecer.configure(mode="determinate", value=100 if concluido else 0)
        self.lb_etapa_parecer.configure(text=texto)
        self._ocupado = False
        self.cb_licitacao.configure(state="readonly")
        self.bt_gpt.state(["!disabled"])
        self.bt_gpt.configure(text="Gerar parecer com IA")

    def _verificar_fila(self):
        self._id_parecer = None
        self._atualizar_tempo_parecer()
        while True:
            try:
                tipo, dado = self._fila.get_nowait()
            except queue.Empty:
                self._id_parecer = self.after(150, self._verificar_fila)
                return
            if tipo != "prog":
                break
            self.lb_etapa_parecer.configure(text=dado)
        estados = {"ok": "Parecer concluído.", "erro": "Falha ao gerar o parecer.",
                   "sem_ia": "Parecer de IA indisponível."}
        self._encerrar_progresso(estados[tipo], concluido=tipo == "ok")
        if tipo == "erro":
            self.lb_diag.configure(text=self.analise.consolidado.diagnostico)
            E.erro(self, dado + "\n\nOs cálculos do sistema continuam válidos.", "Análise com IA")
            return
        if tipo == "sem_ia":
            motivos = [f"{t['provedor']}: {t['motivo']}" for t in dado.tentativas] or [
                "nenhum provedor ativo e autorizado (Configurações › Inteligência Artificial)"]
            self.analise.aviso_ia = "Parecer de IA indisponível — relatório gerado somente com os cálculos do " \
                                    "sistema (Python). Motivos: " + "; ".join(motivos)
            self.ia = None
            self._preencher()
            self.lb_diag.configure(text=self.analise.consolidado.diagnostico + "   ·   Parecer de IA indisponível")
            E.info(self, "Nenhum provedor de IA respondeu:\n\n• " + "\n• ".join(motivos) +
                   "\n\nO relatório foi gerado só com os cálculos do sistema, marcado como "
                   "“Parecer de IA indisponível”.", "Parecer de IA indisponível")
            self.nb.select(5)
            return
        self.ia = dado
        self._preencher()
        uso = dado.get("uso") or {}
        div = divergencias(self.analise, dado)
        self.lb_diag.configure(text=self.analise.consolidado.diagnostico +
                               f"   ·   IA: {dado['modelo']} ({uso.get('total', 0)} tokens)"
                               + ("   ·   ⚠ DIVERGÊNCIA: parecer não conclusivo" if div else ""))
        self.nb.select(5)

    def destroy(self):
        if self._id_parecer is not None:
            self.after_cancel(self._id_parecer)
            self._id_parecer = None
        if hasattr(self, "barra_parecer"):
            self.barra_parecer.stop()
        super().destroy()

    # ---------------------------------------------------------------- ações
    def premissas(self):
        DialogoPremissas(self, self.lic_id, ao_salvar=self.analisar)

    def gerar_relatorio(self):
        self._preencher_parecer()
        self.nb.select(5)

    def salvar(self):
        texto = relatorio_em_texto(gerar_relatorio(self.lic, self.analise, self.ia))
        salvar_analise(self.lic_id, self.analise, texto, self.ia)
        self._preencher()
        E.info(self, "Análise salva no histórico.\nRegistre a validação humana antes de usar os valores no pregão.")

    def _abrir_salvo(self):
        sel = self.tv_hist.selection()
        if not sel:
            E.erro(self, "Selecione uma análise no histórico.")
            return
        a = obter_analise(int(sel[0]))
        self._preencher_parecer(f"ANÁLISE SALVA EM {data_br(a['criada_em'])} — {a['origem']} — versão {a['versao_dados']}"
                                + (" — DESATUALIZADA" if a["desatualizada"] else "") + "\n\n" + a["parecer"])
        self.nb.select(5)

    def _validar(self):
        sel = self.tv_hist.selection()
        if not sel:
            E.erro(self, "Selecione uma análise salva no histórico.")
            return
        DialogoValidacao(self, int(sel[0]), ao_salvar=self._preencher_historico)

    def _exportar(self, tipo):
        import relatorio_estrategico as R
        try:
            caminho = (R.exportar_pdf if tipo == "pdf" else R.exportar_excel)(self.lic, self.analise, self.ia)
        except PermissionError:
            E.erro(self, "Não foi possível gravar o arquivo. Feche-o se estiver aberto e tente novamente.")
            return
        except ImportError:
            E.erro(self, "Biblioteca de PDF não instalada. Execute instalar.bat novamente.")
            return
        from tkinter import messagebox
        if messagebox.askyesno("Relatório gerado", f"Arquivo salvo em:\n{caminho}\n\nDeseja abri-lo agora?", parent=self):
            E.abrir_no_sistema(caminho)

    def exportar_pdf(self):
        self._exportar("pdf")

    def exportar_excel(self):
        self._exportar("excel")


# ==========================================================================
# Diálogos
# ==========================================================================

class DialogoPremissas(E.Dialogo):
    def __init__(self, master, lic_id, ao_salvar=None):
        super().__init__(master, "Premissas da análise", 640, 500)
        self.lic_id, self.ao_salvar = lic_id, ao_salvar
        p = obter_premissas(lic_id)
        self.v = {"cont": tk.StringVar(value=para_campo(p.contingencia_pct)),
                  "com": tk.StringVar(value=para_campo(p.comissao_pct)),
                  "mmed": tk.StringVar(value=para_campo(p.margem_intermediaria_pct)),
                  "casas": tk.StringVar(value=str(p.casas_decimais)),
                  "crit": tk.StringVar(value=CRITERIOS[p.criterio]),
                  "cen": tk.StringVar(value="; ".join(para_campo(c).replace(",00", "") for c in p.cenarios)),
                  "marg": tk.StringVar(value="; ".join(para_campo(m).replace(",00", "") for m in p.margens_simuladas))}
        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        c = q.interior
        c.columnconfigure(1, weight=1)
        ttk.Label(c, text="Premissas da licitação", style="Titulo.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(c, text="Impostos e margens desejada/mínima vêm do cadastro de cada item (aba Precificação).",
                  style="Suave.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))
        E.campo(c, 2, 0, "Reserva de contingência (% sobre custos)", self.v["cont"], 10, sticky="w")
        E.campo(c, 3, 0, "Comissões sobre a venda (%)", self.v["com"], 10, sticky="w")
        E.campo(c, 4, 0, "Margem intermediária (%)", self.v["mmed"], 10, sticky="w")
        ttk.Label(c, text="Em branco = média entre a desejada e a mínima de cada item.", style="Suave.TLabel").grid(
            row=5, column=1, sticky="w")
        E.campo(c, 6, 0, "Casas decimais dos lances", self.v["casas"], 6, sticky="w")
        ttk.Label(c, text="Critério de julgamento").grid(row=7, column=0, sticky="w", pady=4)
        ttk.Combobox(c, textvariable=self.v["crit"], values=list(CRITERIOS.values()), state="readonly",
                     width=14).grid(row=7, column=1, sticky="w")
        E.campo(c, 8, 0, "Cenários de aumento de custos (%)", self.v["cen"], 18, sticky="w")
        ttk.Label(c, text="Separe por ponto e vírgula. Ex.: 5; 10; 15", style="Suave.TLabel").grid(row=9, column=1, sticky="w")
        E.campo(c, 10, 0, "Cenários automáticos de margem (%)", self.v["marg"], 18, sticky="w")
        bt = ttk.Frame(c)
        bt.grid(row=11, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="left", padx=4)
        self.mostrar()

    def salvar(self):
        erros = []
        p = obter_premissas(self.lic_id)
        p.contingencia_pct = E.ler_decimal(self.v["cont"], "Contingência", erros)
        p.comissao_pct = E.ler_decimal(self.v["com"], "Comissão", erros)
        p.margem_intermediaria_pct = E.ler_decimal(self.v["mmed"], "Margem intermediária", erros)
        for nome, val in (("Contingência", p.contingencia_pct), ("Comissão", p.comissao_pct),
                          ("Margem intermediária", p.margem_intermediaria_pct)):
            if val is not None and not (0 <= val < 100):
                erros.append(f"{nome} deve estar entre 0 e 99,99 %.")
        try:
            p.casas_decimais = int(self.v["casas"].get())
            if not 0 <= p.casas_decimais <= 4:
                raise ValueError
        except ValueError:
            erros.append("Casas decimais: informe um número de 0 a 4.")
        p.criterio = {v: k for k, v in CRITERIOS.items()}[self.v["crit"].get()]
        try:
            cen = [parse_decimal(x, "Cenário") for x in self.v["cen"].get().split(";") if x.strip()]
            if not cen or any(x is None or x < 0 or x > 300 for x in cen):
                raise ErroValor("x")
            p.cenarios = tuple(cen[:6])
        except ErroValor:
            erros.append("Cenários: informe percentuais entre 0 e 300, separados por ponto e vírgula.")
        try:
            marg = [parse_decimal(x, "Margem") for x in self.v["marg"].get().split(";") if x.strip()]
            if not marg or any(x is None or x < 0 or x >= 100 for x in marg):
                raise ErroValor("x")
            p.margens_simuladas = tuple(marg[:5])
        except ErroValor:
            erros.append("Margens simuladas: informe percentuais entre 0 e 99, separados por ponto e vírgula.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        salvar_premissas(self.lic_id, p)
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


class DialogoValidacao(E.Dialogo):
    def __init__(self, master, aid, ao_salvar=None):
        super().__init__(master, "Validação humana", 560, 260)
        self.aid, self.ao_salvar = aid, ao_salvar
        self.nome = tk.StringVar()
        self.ok = tk.BooleanVar()
        c = ttk.Frame(self, padding=18)
        c.pack(fill="both", expand=True)
        ttk.Label(c, text="Registrar validação humana", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(c, text="Responsável pela validação:").pack(anchor="w", pady=(10, 2))
        ttk.Entry(c, textvariable=self.nome, width=40).pack(anchor="w")
        ttk.Checkbutton(c, variable=self.ok, text="Revisei custos, premissas e limites de lance; a decisão comercial "
                                                  "é minha.").pack(anchor="w", pady=10)
        bt = ttk.Frame(c)
        bt.pack(anchor="e")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(bt, text="Registrar", style="Accent.TButton", command=self.salvar).pack(side="left")
        self.mostrar()

    def salvar(self):
        if not self.nome.get().strip() or not self.ok.get():
            E.erro(self, "Informe o responsável e confirme a revisão.")
            return
        validar_analise(self.aid, self.nome.get())
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


# ==========================================================================
# Aba "Inteligência Artificial" da janela de Configurações
# ==========================================================================

# A aba de configuração da IA (provedores, prioridade, autorizações e consumo) fica em ia_config.py.
import ia_config  # noqa: E402
AbaConfigIA = ia_config.AbaConfigIA
