"""
analise_complementar.py - Seções da base de conhecimento do AtivaLICITEI AI que dependem de dados
do edital, da empresa e das cotações: fornecedores, tributária, capital de giro, alternativas de
execução, dados pendentes, redução de custos e parecer final.

Regras: só usa dados cadastrados; nada é presumido (campo vazio = pendência). Valores em R$ vêm do
motor (calculos_viabilidade) ou do cadastro. Nenhuma alíquota é sugerida.
"""

from __future__ import annotations

import re
from decimal import Decimal

import calculos_viabilidade as V
from calculos import CEM, ZERO, fmt_moeda, fmt_pct

PALAVRAS_SERVICO = re.compile(r"manuten|instala|suporte|servi[cç]o|treinamento|configura|gest[aã]o|loca[cç][aã]o",
                              re.IGNORECASE)
UNIDADES_SERVICO = {"mês", "hora", "serviço", "diária"}
SIM_NAO = {"sim": "sim", "nao": "não", "parcial": "parcialmente", "": "não informado"}


def _txt(v):
    return (v or "").strip()


# ==========================================================================
# Fornecedores
# ==========================================================================

def fornecedores(itens: list, resultados: dict) -> list:
    """Por item: cotações (até 3) com preço, conformidade, frete, seguro, prazo, estoque, garantia,
    pagamento e validade, o fornecedor usado e observações de custo total."""
    saida = []
    for it in itens:
        r = resultados.get(it["id"])
        cots = []
        for j, c in enumerate(it["cotacoes"]):
            if c["preco_unit"] is None and not _txt(c.get("fornecedor_nome")):
                continue
            cots.append({"posicao": j + 1, "fornecedor": _txt(c.get("fornecedor_nome")) or f"Fornecedor {j + 1}",
                         "preco_unit": c["preco_unit"], "marca": _txt(c.get("marca")), "modelo": _txt(c.get("modelo")),
                         "prazo_entrega": _txt(c.get("prazo_entrega")),
                         "condicao_pagamento": _txt(c.get("condicao_pagamento")),
                         "validade_proposta": _txt(c.get("validade_proposta")), "estoque": _txt(c.get("estoque")),
                         "garantia": _txt(c.get("garantia")), "frete_incluso": _txt(c.get("frete_incluso")),
                         "seguro_incluso": _txt(c.get("seguro_incluso")), "conformidade": _txt(c.get("conformidade")),
                         "usado": bool(r and r.idx_usado == j and not r.aquisicao_manual),
                         "menor": bool(r and r.idx_menor == j)})
        obs = []
        usado = next((c for c in cots if c["usado"]), None)
        menor = next((c for c in cots if c["menor"]), None)
        if r and r.aquisicao_manual:
            obs.append("Aquisição informada manualmente (não usa as cotações).")
        if not cots:
            obs.append("Sem cotações cadastradas.")
        elif len([c for c in cots if c["preco_unit"] is not None]) < 3:
            obs.append(f"{len([c for c in cots if c['preco_unit'] is not None])} cotação(ões) com preço: o ideal são 3.")
        if usado:
            faltam = [n for k, n in (("conformidade", "conformidade com o edital"), ("frete_incluso", "frete"),
                                     ("prazo_entrega", "prazo"), ("validade_proposta", "validade"),
                                     ("condicao_pagamento", "condição de pagamento"), ("garantia", "garantia"))
                      if not usado[k]]
            if faltam:
                obs.append("Fornecedor usado sem informação de: " + ", ".join(faltam) + ".")
            if usado["conformidade"] == "nao":
                obs.append("ATENÇÃO: o fornecedor usado NÃO atende ao edital.")
            elif usado["conformidade"] == "parcial":
                obs.append("O fornecedor usado atende apenas parcialmente ao edital.")
            if usado["frete_incluso"] == "nao":
                obs.append("Frete não incluso no preço do fornecedor usado: confirme o lançamento de frete na "
                           "composição de custos.")
            if menor and menor is not usado:
                obs.append("O fornecedor usado não é o de menor preço: o menor preço nem sempre é o menor custo total "
                           "(frete, seguro, prazo, garantia e conformidade); registre o motivo da escolha.")
        if menor and not (usado and usado is menor) and menor["frete_incluso"] == "nao" and usado and \
                usado["frete_incluso"] == "sim":
            obs.append("A cotação de menor preço não inclui frete; a escolhida inclui — compare o custo total.")
        saida.append({"item": it["numero_item"], "descricao": it["descricao"][:120], "cotacoes": cots,
                      "observacoes": obs})
    return saida


# ==========================================================================
# Tributária
# ==========================================================================

def eh_servico(it: dict) -> bool:
    return it.get("unidade") in UNIDADES_SERVICO or bool(PALAVRAS_SERVICO.search(it.get("descricao") or ""))


def tributaria(lic: dict, itens: list, fin: dict) -> dict:
    """Situação tributária (sem sugerir alíquotas): regime, validação, itens sem impostos e pontos a validar."""
    uf_o, uf_d = (fin.get("uf") or "").upper(), _txt(lic.get("uf")).upper()
    pend, validar, riscos, linhas = [], [], [], []
    if not fin.get("regime_tributario"):
        pend.append("Regime tributário da empresa não informado (Configurações › Dados da empresa › Tributos).")
    if not fin.get("tributos_validados"):
        riscos.append(V.Risco("moderado", "Licitação", "Parâmetros tributários ainda não validados pela "
                                                       "contabilidade.", "tributário"))
    produtos = [it for it in itens if not eh_servico(it)]
    servicos = [it for it in itens if eh_servico(it)]
    for it in itens:
        imp = it["preco"]["impostos_pct"]
        comp = it.get("composicao")
        trib_lanc = comp.pct_impostos if comp is not None else ZERO
        natureza = "serviço" if eh_servico(it) else "produto"
        linhas.append({"item": it["numero_item"], "natureza_presumida": natureza, "impostos_pct": imp,
                       "tributos_lancados_pct": trib_lanc if trib_lanc else None,
                       "total_pct": (imp + trib_lanc) if imp is not None else None})
        if imp is None:
            pend.append(f"Item {it['numero_item']}: impostos sobre o faturamento não informados.")
    if produtos:
        if uf_o and uf_d and uf_o != uf_d:
            validar.append(f"Venda interestadual ({uf_o} → {uf_d}): validar ICMS interestadual e DIFAL com a "
                           "contabilidade.")
        elif not (uf_o and uf_d):
            pend.append("UF da empresa ou do órgão não informada: não é possível avaliar ICMS interestadual/DIFAL.")
        validar.append("ICMS-ST: verificar se os produtos estão sujeitos à substituição tributária.")
    if servicos:
        validar.append(f"ISS: {len(servicos)} item(ns) com natureza de serviço — validar alíquota e município de "
                       "incidência (local da prestação) com a contabilidade.")
    validar.append("Retenções na fonte (IR, CSLL, PIS, COFINS, INSS, ISS): separar com a contabilidade o que é tributo "
                   "definitivo do que é retenção compensável.")
    return {"regime": fin.get("regime_tributario") or "", "validado": bool(fin.get("tributos_validados")),
            "validado_em": fin.get("tributos_validados_em") or "", "uf_origem": uf_o, "uf_destino": uf_d,
            "itens": linhas, "validar": validar, "pendencias": pend, "riscos": riscos,
            "observacoes": fin.get("observacoes_tributarias") or ""}


# ==========================================================================
# Edital
# ==========================================================================

def riscos_edital(ed: dict, logistica: dict) -> tuple:
    """(riscos, pendências) a partir dos dados do edital."""
    riscos, pend = [], []
    nomes = {"modalidade": "modalidade", "prazo_entrega_dias": "prazo de entrega/execução",
             "prazo_recebimento_dias": "prazo de recebimento", "vigencia_meses": "vigência",
             "exigencias_tecnicas": "exigências técnicas", "garantias_exigidas": "garantias exigidas",
             "penalidades": "penalidades", "habilitacao": "exigências de habilitação",
             "equipe_presencial": "exigência de equipe presencial",
             "terceirizacao_permitida": "possibilidade de terceirização"}
    faltam = [n for k, n in nomes.items() if ed.get(k) in (None, "")]
    if faltam:
        pend.append("Dados do edital não informados: " + ", ".join(faltam) + ".")
    if ed.get("penalidades"):
        riscos.append(V.Risco("moderado", "Licitação", "O edital prevê penalidades: avaliar multas por atraso e "
                                                       "inexecução frente ao prazo de entrega.", "contratual"))
    if ed.get("garantias_exigidas"):
        riscos.append(V.Risco("baixo", "Licitação", "Garantias exigidas pelo edital: confirmar se o custo está na "
                                                    "composição (garantia técnica/seguro-garantia).", "garantia"))
    km = (logistica or {}).get("km_total") or ZERO
    if ed.get("equipe_presencial") == "sim":
        nivel = "alto" if ed.get("terceirizacao_permitida") == "nao" and km > Decimal("1000") else "moderado"
        riscos.append(V.Risco(nivel, "Licitação", "O edital exige equipe presencial"
                              + (" e não permite terceirização" if ed.get("terceirizacao_permitida") == "nao" else "")
                              + ": avaliar capacidade de execução e custo de deslocamento.", "capacidade"))
    if ed.get("prazo_entrega_dias") is not None and ed["prazo_entrega_dias"] <= 15:
        riscos.append(V.Risco("moderado", "Licitação", f"Prazo de entrega curto ({ed['prazo_entrega_dias']} dias): "
                                                       "confirmar estoque e prazo dos fornecedores.", "fornecimento"))
    return riscos, pend


# ==========================================================================
# Capital de giro
# ==========================================================================

def capital(analise, ed: dict, fin: dict) -> V.CapitalGiro:
    return V.analisar_capital_giro(analise, disponivel=fin.get("capital_giro_disponivel"),
                                   prazo_entrega_dias=ed.get("prazo_entrega_dias"),
                                   prazo_recebimento_dias=ed.get("prazo_recebimento_dias"),
                                   taxa_mensal_pct=fin.get("taxa_financeira_mensal"))


# ==========================================================================
# Redução de custos (regras sobre os dados; nada é estimado)
# ==========================================================================

def reducao_custos(analise, forn: list, comparacao: dict, logistica: dict) -> list:
    recs = []
    for f in forn:
        com_preco = [c for c in f["cotacoes"] if c["preco_unit"] is not None]
        if len(com_preco) < 3:
            recs.append(f"Item {f['item']}: buscar mais cotações ({len(com_preco)} de 3) para reduzir o custo de "
                        "aquisição.")
    if comparacao and comparacao.get("menor_custo") and not comparacao["menor_custo"].startswith("Equipe própria"):
        recs.append(f"Execução: {comparacao['conclusao']}")
    c = analise.consolidado
    tot_log = (logistica or {}).get("total_logistica")
    if tot_log and c.custo_total and tot_log / c.custo_total * CEM > Decimal("10"):
        recs.append(f"Logística representa {fmt_pct(tot_log / c.custo_total * CEM)} do custo completo: agrupar "
                    "entregas e visitas, avaliar transportadora/equipe local ou outro local de saída.")
    cat = c.despesas_categoria or {}
    for chave, nome in (("administrativa", "despesas administrativas"), ("financeira", "custos financeiros")):
        v = cat.get(chave)
        if v and c.aquisicao_total and v / c.aquisicao_total * CEM > Decimal("10"):
            recs.append(f"{nome.capitalize()} acima de 10 % da aquisição ({fmt_moeda(v)}): revisar.")
    for u in analise.itens:
        if u.cor in (V.LARANJA, V.VERMELHO) and u.custo_completo_total and u.teto_total and u.minimo_total:
            red = u.custo_completo_total * (u.minimo_total - u.teto_total) / u.minimo_total
            if red > ZERO:
                recs.append(f"{u.rotulo}: seria preciso reduzir o custo completo em cerca de "
                            f"{fmt_moeda(red.quantize(Decimal('0.01')))} para caber no teto com a margem mínima "
                            "autorizada.")
    if not recs:
        recs.append("Nenhuma oportunidade objetiva identificada com os dados cadastrados.")
    return recs


# ==========================================================================
# Consolidação
# ==========================================================================

def complementar(lic: dict, itens: list, resultados: dict, analise) -> dict:
    """Calcula as seções complementares, acrescenta riscos/pendências e ajusta o parecer final."""
    import licitacoes
    import logistica as L
    ed = licitacoes.edital(lic)
    try:
        fin = L.dados_financeiros_empresa()
    except Exception:  # noqa: BLE001  (banco sem empresa)
        fin = {}
    try:
        logi = L.dados_ia(lic["id"], {it["id"]: it["numero_item"] for it in itens})
    except Exception:  # noqa: BLE001
        logi = {"trajetos": []}
    comp_exec = logi.get("alternativas_execucao")
    forn = fornecedores(itens, resultados)
    trib = tributaria(lic, itens, fin)
    r_ed, p_ed = riscos_edital(ed, logi)
    cap = capital(analise, ed, fin)
    analise.capital = cap
    novos = trib["riscos"] + r_ed + V.riscos_capital(cap)
    conhecidos = {(r.unidade, r.texto) for r in analise.riscos}
    analise.riscos += [r for r in novos if (r.unidade, r.texto) not in conhecidos]
    analise.riscos.sort(key=lambda r: -V.ORDEM_RISCO.get(r.nivel, 1))

    pend = []
    for u in analise.itens:
        pend += [f"{u.rotulo}: {x}" for x in u.erros + u.pendencias]
    pend += analise.despesas_esquecidas and [f"Despesa: {x}" for x in analise.despesas_esquecidas] or []
    pend += p_ed + trib["pendencias"] + cap.pendencias
    pend += [f"Logística: {p}" for t in logi.get("trajetos", []) for p in t.get("pendencias", [])]
    for f in forn:
        pend += [f"Item {f['item']}: {o}" for o in f["observacoes"] if "sem informação" in o or "Sem cotações" in o]
    pend = list(dict.fromkeys(pend))

    ressalvas = _ajustar_parecer(analise, trib)
    return {"edital": ed, "empresa": {k: fin.get(k) for k in ("regime_tributario", "tributos_validados", "uf")},
            "fornecedores": forn, "tributaria": trib, "capital": cap, "logistica": logi,
            "execucao": comp_exec, "dados_pendentes": pend,
            "reducao_custos": reducao_custos(analise, forn, comp_exec, logi), "ressalvas_parecer": ressalvas}


def _ajustar_parecer(analise, trib: dict) -> list:
    """O parecer RECOMENDADO só se mantém sem riscos altos/críticos e com tributos validados."""
    c = analise.consolidado
    motivos = []
    if any(r.nivel == "crítico" for r in analise.riscos):
        motivos.append("há risco crítico")
    elif any(r.nivel == "alto" for r in analise.riscos):
        motivos.append("há risco alto")
    if not trib.get("validado"):
        motivos.append("parâmetros tributários não validados pela contabilidade")
    if motivos and c.classificacao == V.RECOMENDADO:
        c.classificacao, c.cor = V.RECOMENDADO_RESSALVAS, V.AMARELO
        c.diagnostico += " Parecer rebaixado para RECOMENDADO COM RESSALVAS: " + "; ".join(motivos) + "."
    return motivos


def verificar_divergencia(analise, ia: dict) -> list:
    """Compara o parecer da IA com o motor. Divergência = parecer não conclusivo (validação humana)."""
    if not ia:
        return []
    d = ia.get("dados") or {}
    sug = V.normalizar_classificacao(d.get("classificacao_sugerida") or d.get("parecer_final") or "")
    oficial = analise.consolidado.classificacao
    avisos = []
    if sug and sug != oficial:
        avisos.append(f"DIVERGÊNCIA: a IA sugere '{sug}' e o motor matemático calculou '{oficial}'. O parecer NÃO é "
                      "conclusivo até a validação humana dos dados.")
    for a in ia.get("avisos", []):
        if "não consta nos cálculos" in a:
            avisos.append("DIVERGÊNCIA de valores: " + a)
    return avisos

