"""Custos e simulação fiscal unitária com valores fornecidos pelo usuário."""
import re
from decimal import Decimal, ROUND_CEILING

from calculos import de_db, parse_decimal

IDENTIFICACAO = {
    "ncm": "NCM", "cest": "CEST", "uf_fornecedor": "UF de emissão do fornecedor",
    "regime_fornecedor": "Regime do fornecedor", "origem_fiscal": "Origem fiscal da mercadoria",
    "uf_destino": "UF de entrega ao órgão", "destinatario_icms": "Destinatário contribuinte do ICMS?",
    "tratamento_entrada": "Tratamento do ICMS na entrada",
    "tratamento_saida": "DIFAL de saída / responsável",
    "irrf": "IRRF / comprovação perante o órgão", "beneficio_fiscal": "Benefício / fundamento fiscal",
    "acordo_st": "Convênio ou protocolo de ICMS-ST",
    "responsavel_icms": "Responsável pelo recolhimento (se devido)",
    "evidencia_fiscal": "NF-e, proposta ou memória de cálculo", "periodo_fiscal": "Competência / data de referência",
}
FRETE = {
    "frete_entrada": "Frete por unidade (R$)",
    "frete_total_entrada": "Frete total da compra (R$)",
    "qtd_frete_entrada": "Quantidade de unidades no frete",
}
ENTRADA = {
    "ipi_entrada": "IPI adicional por unidade (R$)",
    "icms_entrada": "ICMS-ST / antecipação / DIFAL fora do preço (R$)",
    "outros_entrada": "Outros acréscimos de entrada por unidade (R$)",
}
SAIDA = {
    "exclusao_icms": "Parcela do ICMS excluída do DAS (p.p.)",
    "exclusao_pis_cofins": "Parcela de PIS/Cofins excluída do DAS (p.p.)",
    "outros_pct_saida": "Tributos e taxas adicionais sobre venda (%)",
    "despesa_fixa_saida": "Entrega e outras despesas por unidade (R$)",
    "margem_alvo": "Margem desejada sobre o preço (%)",
}
DECLARATORIOS = {
    "aliquota_interestadual": "Alíquota interestadual de referência (%)",
    "ipi_pct": "Alíquota de IPI da nota (%)",
    "aliquota_interna": "Alíquota interna aplicável (%)",
    "mva": "MVA aplicável (%)",
    "icms_base_entrada": "Base fiscal do ICMS por unidade (R$)",
    "rbt12": "Receita bruta acumulada em 12 meses (R$)",
}
NUMERICOS = {**FRETE, **ENTRADA, **SAIDA, **DECLARATORIOS}
PERCENTUAIS = {"aliquota_interestadual", "aliquota_interna", "ipi_pct", "exclusao_icms", "exclusao_pis_cofins",
               "outros_pct_saida", "margem_alvo"}
OPCOES = {
    "regime_fornecedor": ("", "Simples Nacional", "Lucro Presumido", "Lucro Real", "Outro"),
    "origem_fiscal": ("", "Nacional", "Importada", "Conteúdo de importação acima de 40%", "Outro / confirmar"),
    "destinatario_icms": ("", "Sim", "Não", "A confirmar"),
    "tratamento_entrada": ("", "Sem recolhimento adicional", "ICMS-ST", "Antecipação com encerramento",
                            "Antecipação sem encerramento", "DIFAL", "A confirmar"),
}
UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()


def normalizar(dados, anterior=None):
    """Converte campos editados, preservando os valores canônicos quando omitidos."""
    anterior = anterior or {}
    fiscal = {k: anterior.get(k, "") for k in (*IDENTIFICACAO, *NUMERICOS)}
    for k in IDENTIFICACAO:
        if k in dados:
            fiscal[k] = str(dados[k] or "").strip()
    for k in ("ncm", "cest"):
        fiscal[k] = re.sub(r"[.\s-]", "", fiscal[k])
        tamanho = 8 if k == "ncm" else 7
        if fiscal[k] and not re.fullmatch(rf"[0-9]{{{tamanho}}}", fiscal[k]):
            raise ValueError(f"Informe {k.upper()} com {tamanho} dígitos.")
    for k in ("uf_fornecedor", "uf_destino"):
        fiscal[k] = fiscal[k].upper()
        if fiscal[k] and fiscal[k] not in UFS:
            raise ValueError(f"Selecione uma UF válida em {IDENTIFICACAO[k]}.")
    for k, rotulo in NUMERICOS.items():
        if k not in dados:
            continue
        v = parse_decimal(dados[k], rotulo)
        if v is not None and (not v.is_finite() or v < 0 or (k in PERCENTUAIS and v > 100)):
            raise ValueError(f"Valor inválido em {rotulo}.")
        fiscal[k] = str(v) if v is not None else ""
    fiscal["fiscal_ativo"] = bool(dados.get("fiscal_ativo", anterior.get("fiscal_ativo", False)))
    return fiscal


def frete_unitario(item):
    direto = de_db(item.get("frete_entrada"))
    total = de_db(item.get("frete_total_entrada"))
    quantidade = de_db(item.get("qtd_frete_entrada"))
    if direto is not None and (total is not None or quantidade is not None):
        raise ValueError("Informe o frete unitário ou o frete total com a quantidade.")
    if quantidade is not None and (quantidade <= 0 or quantidade != quantidade.to_integral_value()):
        raise ValueError("Informe uma quantidade inteira e maior que zero para ratear o frete.")
    if total is not None and quantidade is not None:
        return (total / quantidade).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    return direto


def calcular(item):
    compra = de_db(item.get("compra"))
    ativo = bool(item.get("fiscal_ativo"))
    valores = {k: de_db(item.get(k)) for k in (*ENTRADA, *SAIDA)} if ativo else {}
    frete = frete_unitario(item) if ativo else None
    falta_entrada = [ENTRADA[k] for k in ENTRADA if ativo and valores[k] is None]
    if ativo and frete is None:
        falta_entrada.insert(0, "Frete unitário ou frete total e quantidade")
    if compra is None:
        falta_entrada.insert(0, "Preço unitário da mercadoria")
    custo = None if falta_entrada else compra + (frete or Decimal(0)) + sum(
        (valores[k] for k in ENTRADA if ativo), Decimal(0))
    das = de_db(item.get("imposto"))
    if das is not None and (not das.is_finite() or not 0 <= das <= 100):
        raise ValueError("Informe o DAS efetivo entre 0% e 100%.")
    exclusoes = sum((valores.get(k) or Decimal(0) for k in ("exclusao_icms", "exclusao_pis_cofins")), Decimal(0))
    if ativo and das is not None and exclusoes > das:
        raise ValueError("As parcelas excluídas em pontos percentuais superam o DAS efetivo informado.")
    das_liquido = das - exclusoes if das is not None else None
    taxa_adicional = valores.get("outros_pct_saida")
    despesa = valores.get("despesa_fixa_saida")
    taxa_total = das_liquido + taxa_adicional if das_liquido is not None and taxa_adicional is not None else None
    margem = valores.get("margem_alvo")
    if taxa_total is not None and taxa_total >= 100:
        raise ValueError("Os tributos e taxas sobre venda precisam somar menos de 100%.")
    if taxa_total is not None and margem is not None and taxa_total + margem >= 100:
        raise ValueError("A soma de tributos, taxas e margem precisa ser menor que 100%.")
    equilibrio = minimo = tributos_minimo = None
    if ativo and custo is not None and despesa is not None and taxa_total is not None:
        base = custo + despesa
        centavo = Decimal("0.01")
        equilibrio = (base / (1 - taxa_total / 100)).quantize(centavo, rounding=ROUND_CEILING)
        if margem is not None:
            minimo = (base / (1 - (taxa_total + margem) / 100)).quantize(centavo, rounding=ROUND_CEILING)
            tributos_minimo = minimo * taxa_total / 100
    return {"custo": custo, "frete_unitario": frete, "falta_entrada": falta_entrada, "das_liquido": das_liquido,
            "taxa_total": taxa_total, "despesa_saida": despesa, "equilibrio": equilibrio, "minimo": minimo,
            "tributos_taxas_no_minimo": tributos_minimo}


# Dados fiscais estruturados que podem ser congelados na ficha da cotação.
CAMPOS_PARECER = (
    "fiscal_ativo", "fornecedor_uf", "uf_fornecedor", "uf_destino", "ncm", "cest",
    "origem_fiscal", "tratamento_entrada", *FRETE, *ENTRADA, *SAIDA,
)


def parametros_parecer(item, padroes, *, teto=None):
    """Resume custos conhecidos e cenários, sem converter ausências em dados fiscais."""
    calculo = calcular(item)
    compra = de_db(item.get("compra"))
    frete = calculo["frete_unitario"]
    encargos = {k: de_db(item.get(k)) for k in ENTRADA}
    subtotal = compra + sum((v for v in (frete, *encargos.values()) if v is not None), Decimal(0)) if compra is not None else None
    pendencias = list(calculo["falta_entrada"])
    for k, texto in (("ncm", "NCM"), ("uf_fornecedor", "UF de emissão da NF-e"),
                     ("origem_fiscal", "Origem fiscal da mercadoria")):
        if not item.get(k):
            pendencias.append(texto)
    if not item.get("tratamento_entrada") or item["tratamento_entrada"] == "A confirmar":
        pendencias.append("Tratamento do ICMS na entrada")
    if calculo["das_liquido"] is None:
        pendencias.append("DAS efetivo da operação")
    if de_db(item.get("outros_pct_saida")) is None:
        pendencias.append("Outros tributos e taxas sobre a venda")
    if calculo["despesa_saida"] is None:
        pendencias.append("Entrega e outras despesas de saída")

    das = calculo["das_liquido"]
    origem_das = "DAS líquido informado na ficha"
    if das is None:
        das = padroes.get("impostos_padrao")
        origem_das = "Percentual padrão do sistema, usado somente na simulação"
    taxa = das + (de_db(item.get("outros_pct_saida")) or Decimal(0)) if das is not None else None
    margens = [("Equilíbrio", Decimal(0)), ("Margem mínima padrão", padroes.get("margem_minima_padrao")),
               ("Margem desejada padrão", padroes.get("margem_padrao")), ("Margem da ficha", de_db(item.get("margem_alvo")))]
    cenarios = []
    if subtotal is not None and taxa is not None:
        for nome, margem in margens:
            if margem is None or not 0 <= margem < 100 or not 0 <= taxa < 100 - margem:
                continue
            base = subtotal + (calculo["despesa_saida"] or Decimal(0))
            preco = (base / (1 - (taxa + margem) / 100)).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
            cenarios.append({"nome": nome, "margem_pct": str(margem), "preco_unitario": str(preco),
                             "diferenca_ate_teto": str(teto - preco) if teto is not None else None})
    dados = {"compra": compra, "frete": frete, **encargos, "subtotal_conhecido": subtotal,
             "custo_entrada_completo": calculo["custo"], "das_no_cenario_pct": das,
             "taxa_total_no_cenario_pct": taxa, "despesa_saida_informada": calculo["despesa_saida"],
             "teto_unitario_comparavel": teto}
    return {**{k: str(v) if v is not None else None for k, v in dados.items()},
            **{k: item.get(k) or None for k in ("fornecedor_uf", "uf_fornecedor", "uf_destino", "ncm", "cest",
                                               "origem_fiscal", "tratamento_entrada")},
            "origem_das": origem_das if das is not None else None, "pendencias": pendencias,
            "cenarios": cenarios, "estado": "Simulação com pendências" if pendencias else "Simulação com dados informados"}
