"""
calculos_viabilidade.py - Motor financeiro do AtivaLICITEI AI (Analista de Viabilidade)
e do Relatório Estratégico de Lances.

TODOS os valores são calculados aqui, em Python/Decimal. O modelo de IA apenas
interpreta estes resultados; nunca cria ou altera números.

Fórmulas (percentuais convertidos para fração; comissões entram no denominador):
  custo base        = aquisição + despesas (cada despesa contada uma única vez)
  contingência      = custo base × % reserva
  custo completo    = custo base + contingência
  preço p/ margem m = custo completo ÷ (1 − impostos − comissão − m)
  preço ideal       = margem desejada        → lance inicial (limitado ao teto)
  preço intermediário = margem intermediária → lance intermediário
  preço mínimo      = margem mínima          → lance final
  ponto de equilíbrio = margem zero
  lucro             = venda − custo completo − impostos − comissão
  margem efetiva    = lucro ÷ venda × 100
  desconto máximo   = valor de referência (teto) − preço mínimo

Os preços UNITÁRIOS são arredondados PARA CIMA na precisão do edital (casas
decimais), para que o arredondamento nunca reduza a margem; os totais são
preço unitário × quantidade.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, replace
from decimal import ROUND_DOWN, ROUND_UP, Decimal
from typing import Optional

from calculos import CEM, DESPESAS, DESPESAS_ESSENCIAIS, UM, ZERO, arredondar

# Pareceres (base de conhecimento do AtivaLICITEI AI)
VIAVEL = RECOMENDADO = "RECOMENDADO"
RESSALVAS = RECOMENDADO_RESSALVAS = "RECOMENDADO COM RESSALVAS"
NAO_RECOMENDADA = NAO_RECOMENDADO = "NÃO RECOMENDADO"
INCONCLUSIVA = DADOS_INSUFICIENTES = "DADOS INSUFICIENTES"
PARECERES = (RECOMENDADO, RECOMENDADO_RESSALVAS, NAO_RECOMENDADO, DADOS_INSUFICIENTES)
#: nomes usados até a versão 2.1 (análises antigas salvas no histórico)
LEGADO = {"VIÁVEL": VIAVEL, "VIÁVEL COM RESSALVAS": RESSALVAS, "NÃO RECOMENDADA": NAO_RECOMENDADA,
          "INCONCLUSIVA": INCONCLUSIVA}
ORDEM_GRAVIDADE = {VIAVEL: 0, RESSALVAS: 1, NAO_RECOMENDADA: 2, INCONCLUSIVA: 3}


def normalizar_classificacao(texto: str) -> str:
    return LEGADO.get(texto, texto)


# Níveis de risco
NIVEIS_RISCO = ("baixo", "moderado", "alto", "crítico")
ORDEM_RISCO = {n: i for i, n in enumerate(NIVEIS_RISCO)}
RELEVANTES = ("moderado", "alto", "crítico")


def nivel_risco(n: str) -> str:
    n = (n or "").strip().lower()
    return {"médio": "moderado", "medio": "moderado", "critico": "crítico"}.get(n, n if n in NIVEIS_RISCO else "moderado")

# Indicadores de cor
VERDE, AMARELO, LARANJA, VERMELHO, CINZA = "verde", "amarelo", "laranja", "vermelho", "cinza"
SIGNIFICADO_COR = {
    VERDE: "Margem desejada atingida dentro do teto",
    AMARELO: "Margem desejada não cabe no teto, mas a margem mínima é preservada",
    LARANJA: "Teto abaixo da margem mínima (cobre custos, mas não a margem mínima)",
    VERMELHO: "Teto não cobre custos e impostos (prejuízo)",
    CINZA: "Custos ou informações pendentes",
}

NOMES_DESPESAS = dict(DESPESAS)
LIMITE_FOLGA_PCT = Decimal("5")         # desconto máximo abaixo disso = negociação apertada
LIMITE_DISPERSAO_PCT = Decimal("30")    # diferença entre cotações que sugere especificações diferentes


# ==========================================================================
# Estruturas
# ==========================================================================

@dataclass
class Premissas:
    contingencia_pct: Optional[Decimal] = None        # None = não informada (pendência)
    comissao_pct: Optional[Decimal] = None            # None = não aplicável
    margem_intermediaria_pct: Optional[Decimal] = None  # None = média entre desejada e mínima
    casas_decimais: int = 2
    criterio: str = "item"                            # item | lote | global
    cenarios: tuple = (Decimal("5"), Decimal("10"), Decimal("15"))
    valor_global: Optional[Decimal] = None            # valor máximo global do edital (se informado)
    margens_simuladas: tuple = (Decimal("10"), Decimal("20"), Decimal("30"))
    # ---- estratégia de lances (configurável pelo administrador; None = não usar) ----
    margem_lance_ideal: Optional[Decimal] = None          # ex.: 30 % -> lance ideal
    margem_lance_competitivo: Optional[Decimal] = None    # ex.: 20 % -> lance competitivo
    margem_minima_referencia: Optional[Decimal] = None    # ex.: 10 % -> piso do lance mínimo autorizado


@dataclass
class ItemEntrada:
    """Dados de um item, já sem informações pessoais/comerciais desnecessárias."""
    id: int
    numero: str
    descricao: str
    unidade: str
    quantidade: Optional[Decimal]
    teto_unit: Optional[Decimal]
    lote: str = ""
    fornecedor: str = ""                      # rótulo do fornecedor selecionado
    aquisicao_unit: Optional[Decimal] = None  # preço do fornecedor selecionado (ou manual)
    qtd_cotacoes: int = 0
    menor_cotacao: Optional[Decimal] = None
    maior_cotacao: Optional[Decimal] = None
    escolhido_nao_e_menor: bool = False
    prazo_informado: bool = True
    despesas: dict = field(default_factory=dict)  # chave de DESPESAS -> Decimal | None
    impostos_pct: Optional[Decimal] = None
    margem_pct: Optional[Decimal] = None
    margem_minima_pct: Optional[Decimal] = None
    preco_manual_unit: Optional[Decimal] = None
    lance_unit: Optional[Decimal] = None      # lance informado pelo operador (opcional)
    # ---- composição de custos por tipos de despesa (None = entrada antiga, sem composição) ----
    essenciais_ausentes: Optional[list] = None   # tipos essenciais sem lançamento
    despesas_pendentes: list = field(default_factory=list)   # lançamentos "não informados" / com erro
    despesas_nao_lancadas: Optional[list] = None # tipos ativos sem lançamento (possível esquecimento)
    avisos_despesas: list = field(default_factory=list)      # [(nível, texto)] duplicidades, excessos
    despesas_categoria: dict = field(default_factory=dict)   # categoria -> R$
    impostos_extra_pct: Decimal = ZERO           # % tributários lançados sobre o faturamento
    encargos_extra_pct: Decimal = ZERO           # demais % sobre o faturamento (comissões, taxas...)
    recuperaveis: Decimal = ZERO                 # garantias financeiras recuperáveis (fora do custo)
    composicao: list = field(default_factory=list)          # linhas para relatório: dicts


@dataclass
class Risco:
    nivel: str          # baixo | moderado | alto | crítico
    unidade: str        # "Item 01", "Lote 2", "Licitação"
    texto: str
    categoria: str = "financeiro"   # financeiro, tributário, logístico, operacional, contratual, fornecimento,
                                    # preço, pagamento, garantia, capacidade

    def __post_init__(self):
        self.nivel = nivel_risco(self.nivel)


@dataclass
class Cenario:
    aumento_pct: Decimal
    custo_completo: Optional[Decimal] = None
    minimo_total: Optional[Decimal] = None
    desconto_max: Optional[Decimal] = None
    desconto_max_pct: Optional[Decimal] = None
    lucro: Optional[Decimal] = None           # no lance inicial atual
    margem: Optional[Decimal] = None
    cor: str = CINZA
    classificacao: str = INCONCLUSIVA


@dataclass
class CenarioMargem:
    """Lance calculado para uma margem de lucro fixa (ex.: 10 %, 20 %, 30 %)."""
    margem_pct: Decimal
    preco_unit: Optional[Decimal] = None
    preco_total: Optional[Decimal] = None
    lucro_unit: Optional[Decimal] = None
    lucro_total: Optional[Decimal] = None
    desconto_pct: Optional[Decimal] = None     # em relação ao teto (negativo = acima do teto)
    dentro_teto: Optional[bool] = None
    erro: str = ""


@dataclass
class Unidade:
    """Resultado de um item, lote ou da licitação inteira (julgamento global)."""
    tipo: str
    rotulo: str
    itens: list = field(default_factory=list)
    descricao: str = ""
    quantidade: Optional[Decimal] = None
    unidade_medida: str = ""
    fornecedor: str = ""
    aquisicao_unit: Optional[Decimal] = None
    aquisicao_total: Optional[Decimal] = None
    despesas_total: Optional[Decimal] = None
    contingencia: Optional[Decimal] = None
    custo_completo_unit: Optional[Decimal] = None
    custo_completo_total: Optional[Decimal] = None
    impostos_pct: Optional[Decimal] = None
    comissao_pct: Optional[Decimal] = None
    margem_pct: Optional[Decimal] = None
    margem_intermediaria_pct: Optional[Decimal] = None
    margem_minima_pct: Optional[Decimal] = None
    teto_unit: Optional[Decimal] = None
    teto_total: Optional[Decimal] = None
    ideal_unit: Optional[Decimal] = None          # sem limitação ao teto
    ideal_total: Optional[Decimal] = None
    inicial_unit: Optional[Decimal] = None        # lance inicial (limitado ao teto)
    inicial_total: Optional[Decimal] = None
    inicial_limitado_teto: bool = False
    intermediario_unit: Optional[Decimal] = None
    intermediario_total: Optional[Decimal] = None
    minimo_unit: Optional[Decimal] = None         # lance final
    minimo_total: Optional[Decimal] = None
    equilibrio_unit: Optional[Decimal] = None
    equilibrio_total: Optional[Decimal] = None
    impostos_total: Optional[Decimal] = None      # no lance inicial
    comissao_total: Optional[Decimal] = None
    lucro_unit: Optional[Decimal] = None          # no lance inicial
    lucro_total: Optional[Decimal] = None
    margem_efetiva: Optional[Decimal] = None      # no lance inicial
    lucro_minimo_total: Optional[Decimal] = None  # no lance final
    margem_no_minimo: Optional[Decimal] = None
    margem_no_teto: Optional[Decimal] = None      # margem máxima possível no teto do edital
    lance_unit: Optional[Decimal] = None          # lance informado
    lance: Optional["ResultadoLance"] = None
    desconto_max: Optional[Decimal] = None
    desconto_max_pct: Optional[Decimal] = None
    sem_desconto_aceitavel: bool = False
    cor: str = CINZA
    classificacao: str = INCONCLUSIVA
    parecer: str = ""
    pendencias: list = field(default_factory=list)
    despesas_ausentes: list = field(default_factory=list)
    riscos: list = field(default_factory=list)
    cenarios: list = field(default_factory=list)
    margens: list = field(default_factory=list)   # CenarioMargem por margem simulada
    erros: list = field(default_factory=list)
    despesas_categoria: dict = field(default_factory=dict)  # categoria -> R$
    recuperaveis: Optional[Decimal] = None        # garantias recuperáveis (capital imobilizado)
    capital_giro: Optional[Decimal] = None        # desembolso estimado antes do recebimento
    composicao: list = field(default_factory=list)
    # ---- estratégia de lances (margens configuradas) ----
    lance_ideal_unit: Optional[Decimal] = None
    lance_ideal_total: Optional[Decimal] = None
    lance_ideal_situacao: str = ""                # "" ok | acima do teto | ajustado ao mínimo | não calculado
    lance_competitivo_unit: Optional[Decimal] = None
    lance_competitivo_total: Optional[Decimal] = None
    lance_competitivo_situacao: str = ""
    margem_minima_autorizada: Optional[Decimal] = None   # margem efetivamente usada no lance mínimo
    referencia_minima_aplicada: bool = False
    observacoes: list = field(default_factory=list)


@dataclass
class Consolidado:
    criterio: str = "item"
    valor_maximo_global: Optional[Decimal] = None
    aquisicao_total: Decimal = ZERO
    despesas_total: Decimal = ZERO
    contingencia_total: Decimal = ZERO
    custo_total: Decimal = ZERO
    impostos_total: Decimal = ZERO
    comissao_total: Decimal = ZERO
    ideal_total: Decimal = ZERO
    inicial_total: Decimal = ZERO
    intermediario_total: Decimal = ZERO
    minimo_total: Decimal = ZERO
    equilibrio_total: Decimal = ZERO
    referencia_total: Decimal = ZERO          # tetos das unidades com dados completos
    lucro_total: Decimal = ZERO
    margem_ponderada: Optional[Decimal] = None
    desconto_max: Optional[Decimal] = None
    desconto_max_pct: Optional[Decimal] = None
    viaveis: list = field(default_factory=list)
    com_riscos: list = field(default_factory=list)
    nao_recomendados: list = field(default_factory=list)
    inconclusivos: list = field(default_factory=list)
    classificacao: str = INCONCLUSIVA
    cor: str = CINZA
    diagnostico: str = ""
    cenarios: list = field(default_factory=list)
    margens: list = field(default_factory=list)
    despesas_categoria: dict = field(default_factory=dict)
    recuperaveis_total: Decimal = ZERO
    capital_giro_total: Decimal = ZERO
    teto_total: Optional[Decimal] = None
    lance_ideal_total: Optional[Decimal] = None
    lance_competitivo_total: Optional[Decimal] = None


@dataclass
class Analise:
    premissas: Premissas
    unidades: list
    itens: list                 # unidades de cada item (sempre calculadas)
    consolidado: Consolidado
    riscos: list
    despesas_esquecidas: list
    recomendacoes: list
    versao_dados: str
    capital: Optional["CapitalGiro"] = None    # preenchido por analisar_capital_giro (dados da empresa/edital)
    complemento: dict = field(default_factory=dict)   # seções de analise_complementar (edital, tributos...)


# ==========================================================================
# Utilidades
# ==========================================================================

def _q(casas: int) -> Decimal:
    return Decimal(1).scaleb(-int(casas))


def arred_cima(valor: Decimal, casas: int = 2) -> Decimal:
    """Arredonda para cima (nunca reduz o preço) na precisão do edital."""
    return valor.quantize(_q(casas), rounding=ROUND_UP)


def arred_baixo(valor: Decimal, casas: int = 2) -> Decimal:
    return valor.quantize(_q(casas), rounding=ROUND_DOWN)


def fracao(pct: Optional[Decimal]) -> Optional[Decimal]:
    return None if pct is None else pct / CEM


def lucro_em(venda: Decimal, custo: Decimal, imp: Decimal, com: Decimal):
    """(lucro, impostos, comissão) para um valor de venda total."""
    impostos = arredondar(venda * imp)
    comissao = arredondar(venda * com)
    return venda - custo - impostos - comissao, impostos, comissao


def margem_de(lucro: Decimal, venda: Decimal) -> Optional[Decimal]:
    if venda is None or venda <= ZERO:
        return None
    return arredondar(lucro / venda * CEM)


def classificar(teto, ideal, minimo, equilibrio, pendente: bool, riscos_relevantes: bool):
    """Devolve (cor, classificação) comparando o teto com os preços de referência."""
    if pendente or teto is None or minimo is None or equilibrio is None or ideal is None:
        return CINZA, INCONCLUSIVA
    if teto < equilibrio:
        return VERMELHO, NAO_RECOMENDADA
    if teto < minimo:
        return LARANJA, NAO_RECOMENDADA
    if teto < ideal:
        return AMARELO, RESSALVAS
    return VERDE, (RESSALVAS if riscos_relevantes else VIAVEL)


# ==========================================================================
# Cálculo por item
# ==========================================================================

def _validar_pcts(e: ItemEntrada, p: Premissas, u: Unidade):
    """Converte e valida percentuais; registra pendências/erros. Devolve frações ou None."""
    fr = {}
    for nome, valor in (("Impostos", e.impostos_pct), ("Margem desejada", e.margem_pct),
                        ("Margem mínima", e.margem_minima_pct)):
        if valor is None:
            u.pendencias.append(f"{nome} não informado(a)")
        elif valor < ZERO or valor >= CEM:
            u.erros.append(f"{nome} deve estar entre 0 e 100 %.")
        fr[nome] = fracao(valor) if valor is not None and ZERO <= valor < CEM else None
    com = p.comissao_pct if p.comissao_pct is not None else ZERO
    if com < ZERO or com >= CEM:
        u.erros.append("Comissão deve estar entre 0 e 100 %.")
        com = ZERO
    com = com + (e.encargos_extra_pct or ZERO)      # comissões/taxas lançadas na composição
    fr["Comissão"] = fracao(com)
    if fr["Impostos"] is not None and e.impostos_extra_pct:
        fr["Impostos"] = fr["Impostos"] + fracao(e.impostos_extra_pct)   # tributos lançados na composição
        if fr["Impostos"] + fr["Comissão"] >= UM:
            u.erros.append("Impostos + comissões/encargos sobre o faturamento devem somar menos de 100 %.")

    m, mmin = e.margem_pct, e.margem_minima_pct
    if m is not None and mmin is not None and mmin > m:
        u.erros.append("A margem mínima não pode ser maior que a margem desejada."
                       + (f" A margem mínima autorizada de referência da empresa é {_pct(mmin)}: revise a margem desejada"
                          " do item ou a referência em Configurações." if u.referencia_minima_aplicada else ""))
    mmed = p.margem_intermediaria_pct
    if mmed is None and m is not None and mmin is not None:
        mmed = (m + mmin) / 2
    if mmed is not None and m is not None and mmin is not None and not (mmin <= mmed <= m):
        u.erros.append("A margem intermediária deve ficar entre a mínima e a desejada.")
    fr["Intermediária"] = fracao(mmed) if mmed is not None and ZERO <= mmed < CEM else None
    u.impostos_pct = (e.impostos_pct + (e.impostos_extra_pct or ZERO)) if e.impostos_pct is not None else None
    u.margem_pct, u.margem_minima_pct = m, mmin
    u.margem_intermediaria_pct = arredondar(mmed) if mmed is not None else None
    u.comissao_pct = com
    return fr


def _pct(v) -> str:
    from calculos import fmt_pct
    return fmt_pct(v)


def _aplicar_minimo_autorizado(e: ItemEntrada, p: Premissas, u: Unidade) -> ItemEntrada:
    """Lance mínimo autorizado: a margem mínima do item nunca fica abaixo da referência da empresa."""
    ref = p.margem_minima_referencia
    u.margem_minima_autorizada = e.margem_minima_pct
    if ref is None or not (ZERO <= ref < CEM):
        return e
    if e.margem_minima_pct is None:
        u.observacoes.append(f"Margem mínima do item não informada: aplicada a margem mínima de referência "
                             f"autorizada pela empresa ({_pct(ref)}).")
    elif e.margem_minima_pct < ref:
        u.observacoes.append(f"Margem mínima do item ({_pct(e.margem_minima_pct)}) abaixo da referência autorizada "
                             f"({_pct(ref)}): o lance mínimo usa {_pct(ref)}.")
    else:
        return e
    u.referencia_minima_aplicada = True
    u.margem_minima_autorizada = ref
    return replace(e, margem_minima_pct=ref)


def _lance_por_margem(u: Unidade, custo, imp, com, qtd, casas, margem, teto_lance):
    """Lance para uma margem configurada: nunca abaixo do mínimo autorizado; acima do teto = inviável."""
    if margem is None:
        return None, ""
    den = UM - imp - com - margem / CEM
    if den <= ZERO:
        return None, "impostos + comissões + margem ≥ 100 %"
    unit = arred_cima(custo / den / qtd, casas)
    situacao = ""
    if u.minimo_unit is not None and unit < u.minimo_unit:
        unit, situacao = u.minimo_unit, "ajustado ao lance mínimo autorizado"
    if teto_lance is not None and unit > teto_lance:
        situacao = "inviável no teto (preço acima do valor máximo)"
    return unit, situacao


def _preco_unit(custo: Decimal, den: Decimal, qtd: Decimal, casas: int, u: Unidade, nome: str):
    if den <= ZERO:
        u.erros.append(f"Impostos + comissão + {nome} devem somar menos de 100 %.")
        return None
    return arred_cima(custo / den / qtd, casas)


def calcular_item(e: ItemEntrada, p: Premissas) -> Unidade:
    u = Unidade(tipo="item", rotulo=f"Item {e.numero}", itens=[e.numero], descricao=e.descricao,
                quantidade=e.quantidade, unidade_medida=e.unidade, fornecedor=e.fornecedor,
                teto_unit=e.teto_unit)
    casas = p.casas_decimais
    qtd = e.quantidade
    if qtd is None or qtd <= ZERO:
        u.erros.append("Quantidade inválida ou não informada.")
        qtd = None
    if e.teto_unit is None:
        u.pendencias.append("Valor máximo (teto) do edital não informado")
    elif e.teto_unit < ZERO:
        u.erros.append("Teto negativo.")
    elif qtd is not None:
        u.teto_total = arredondar(e.teto_unit * qtd)

    if e.aquisicao_unit is None:
        u.pendencias.append("Sem cotação/valor de aquisição")
    if p.contingencia_pct is None:
        u.pendencias.append("Reserva de contingência não informada (use 0 se não houver)")
    elif not (ZERO <= p.contingencia_pct < CEM):
        u.erros.append("A reserva de contingência deve estar entre 0 e 100 %.")
    if e.essenciais_ausentes is not None:
        u.despesas_ausentes = list(e.essenciais_ausentes)
    else:
        for chave in DESPESAS_ESSENCIAIS:
            if e.despesas.get(chave) is None:
                u.despesas_ausentes.append(NOMES_DESPESAS[chave])
    u.pendencias += list(e.despesas_pendentes)
    if u.despesas_ausentes:
        u.pendencias.append("Despesas essenciais não informadas: " + ", ".join(u.despesas_ausentes)
                            + " (lance como zero confirmado ou não aplicável quando for o caso)")
    e = _aplicar_minimo_autorizado(e, p, u)
    fr = _validar_pcts(e, p, u)

    # ---- custos (cada despesa somada uma única vez) ----------------------
    if qtd is not None and e.aquisicao_unit is not None:
        u.aquisicao_unit = e.aquisicao_unit
        u.aquisicao_total = arredondar(qtd * e.aquisicao_unit)
        desp = ZERO
        for chave, v in e.despesas.items():
            nome = NOMES_DESPESAS.get(chave, "Despesas da composição")
            if v is not None:
                if v < ZERO:
                    u.erros.append(f"{nome} negativo(a).")
                else:
                    desp += v
        u.despesas_total = arredondar(desp)
        base = u.aquisicao_total + u.despesas_total
        cont = p.contingencia_pct if (p.contingencia_pct is not None and ZERO <= p.contingencia_pct < CEM) else ZERO
        u.contingencia = arredondar(base * cont / CEM)
        u.custo_completo_total = base + u.contingencia
        u.custo_completo_unit = arredondar(u.custo_completo_total / qtd)
        u.despesas_categoria = dict(e.despesas_categoria)
        u.recuperaveis = e.recuperaveis
        u.capital_giro = u.aquisicao_total + u.despesas_total + e.recuperaveis
    u.composicao = list(e.composicao)

    if u.custo_completo_total is None or u.erros:
        _finalizar_item(u, e, p)
        return u

    custo = u.custo_completo_total
    imp, com = fr["Impostos"], fr["Comissão"]
    if imp is not None:
        u.equilibrio_unit = _preco_unit(custo, UM - imp - com, qtd, casas, u, "zero")
        if fr["Margem desejada"] is not None:
            u.ideal_unit = _preco_unit(custo, UM - imp - com - fr["Margem desejada"], qtd, casas, u, "margem desejada")
        if fr["Intermediária"] is not None:
            u.intermediario_unit = _preco_unit(custo, UM - imp - com - fr["Intermediária"], qtd, casas, u,
                                               "margem intermediária")
        if fr["Margem mínima"] is not None:
            u.minimo_unit = _preco_unit(custo, UM - imp - com - fr["Margem mínima"], qtd, casas, u, "margem mínima")

    teto_lance = arred_baixo(e.teto_unit, casas) if e.teto_unit is not None else None
    if u.ideal_unit is not None:
        u.inicial_unit = u.ideal_unit
        if teto_lance is not None and u.ideal_unit > teto_lance:
            u.inicial_unit = teto_lance
            u.inicial_limitado_teto = True
    if u.intermediario_unit is not None and teto_lance is not None and u.intermediario_unit > teto_lance:
        u.intermediario_unit = teto_lance
    if u.inicial_unit is not None and u.minimo_unit is not None and u.inicial_unit < u.minimo_unit:
        u.inicial_unit = u.minimo_unit  # teto abaixo do mínimo: não há lance aceitável
    if u.intermediario_unit is not None and u.minimo_unit is not None and u.intermediario_unit < u.minimo_unit:
        u.intermediario_unit = u.minimo_unit

    if imp is not None:
        u.lance_ideal_unit, u.lance_ideal_situacao = _lance_por_margem(
            u, custo, imp, com, qtd, casas, p.margem_lance_ideal, teto_lance)
        u.lance_competitivo_unit, u.lance_competitivo_situacao = _lance_por_margem(
            u, custo, imp, com, qtd, casas, p.margem_lance_competitivo, teto_lance)
    for nome in ("ideal", "inicial", "intermediario", "minimo", "equilibrio", "lance_ideal", "lance_competitivo"):
        unit = getattr(u, f"{nome}_unit")
        if unit is not None:
            setattr(u, f"{nome}_total", arredondar(unit * qtd))

    if u.inicial_total is not None and imp is not None:
        u.lucro_total, u.impostos_total, u.comissao_total = lucro_em(u.inicial_total, custo, imp, com)
        u.lucro_unit = arredondar(u.lucro_total / qtd)
        u.margem_efetiva = margem_de(u.lucro_total, u.inicial_total)
    if u.minimo_total is not None and imp is not None:
        u.lucro_minimo_total = lucro_em(u.minimo_total, custo, imp, com)[0]
        u.margem_no_minimo = margem_de(u.lucro_minimo_total, u.minimo_total)
    if teto_lance is not None and imp is not None and teto_lance > ZERO:
        venda_teto = arredondar(teto_lance * qtd)
        u.margem_no_teto = margem_de(lucro_em(venda_teto, custo, imp, com)[0], venda_teto)
    _desconto(u)
    _margens_item(u, p, imp, com, qtd)
    u.lance_unit = e.lance_unit
    if e.lance_unit is not None:
        u.lance = analisar_lance(u, e.lance_unit)
    _riscos_item(u, e)
    _finalizar_item(u, e, p)
    _cenarios(u, p, imp, com)
    return u


def _margens_item(u: Unidade, p: Premissas, imp, com, qtd):
    """Cenários automáticos de margem: preço = custo completo ÷ (1 − impostos − comissões − margem)."""
    pendente = bool(u.pendencias or u.erros)
    for m in p.margens_simuladas:
        c = CenarioMargem(margem_pct=m)
        if pendente or imp is None:
            c.erro = "inconclusiva"
        else:
            den = UM - imp - com - m / CEM
            if den <= ZERO:
                c.erro = "impostos + comissões + margem ≥ 100 %"
            else:
                c.preco_unit = arred_cima(u.custo_completo_total / den / qtd, p.casas_decimais)
                c.preco_total = arredondar(c.preco_unit * qtd)
                c.lucro_total = lucro_em(c.preco_total, u.custo_completo_total, imp, com)[0]
                c.lucro_unit = arredondar(c.lucro_total / qtd)
                if u.teto_unit is not None:
                    c.dentro_teto = c.preco_unit <= u.teto_unit
                    if u.teto_unit > ZERO:
                        c.desconto_pct = arredondar((u.teto_unit - c.preco_unit) / u.teto_unit * CEM)
        u.margens.append(c)


def _somar_margens(u: Unidade, membros: list, p: Premissas):
    for k, m in enumerate(p.margens_simuladas):
        c = CenarioMargem(margem_pct=m)
        cs = [x.margens[k] for x in membros if len(x.margens) > k]
        if len(cs) != len(membros) or any(x.preco_total is None for x in cs):
            c.erro = "inconclusiva"
        else:
            c.preco_total = sum((x.preco_total for x in cs), ZERO)
            c.lucro_total = sum((x.lucro_total for x in cs), ZERO)
            if u.teto_total is not None:
                c.dentro_teto = c.preco_total <= u.teto_total
                if u.teto_total > ZERO:
                    c.desconto_pct = arredondar((u.teto_total - c.preco_total) / u.teto_total * CEM)
        u.margens.append(c)


def _desconto(u: Unidade):
    if u.teto_total is None or u.minimo_total is None:
        return
    u.desconto_max = u.teto_total - u.minimo_total
    if u.desconto_max < ZERO:
        u.sem_desconto_aceitavel = True
    if u.teto_total > ZERO:
        u.desconto_max_pct = arredondar(u.desconto_max / u.teto_total * CEM)


def _riscos_item(u: Unidade, e: ItemEntrada):
    r = u.riscos
    for nivel, texto in e.avisos_despesas:
        r.append(Risco(nivel, u.rotulo, texto, "financeiro"))
    if (u.capital_giro is not None and u.teto_total and u.teto_total > ZERO
            and u.capital_giro > u.teto_total * Decimal("0.7")):
        r.append(Risco("moderado", u.rotulo, "Alta necessidade de capital de giro: o desembolso antes do recebimento "
                                          "supera 70 % do valor de referência."))
    if e.qtd_cotacoes == 1:
        r.append(Risco("moderado", u.rotulo, "Apenas uma cotação: o custo não foi comparado com outros fornecedores.",
                           "fornecimento"))
    if e.escolhido_nao_e_menor:
        r.append(Risco("baixo", u.rotulo, "O fornecedor escolhido não é o de menor preço (confirme o motivo).",
                           "fornecimento"))
    if (e.qtd_cotacoes >= 2 and e.menor_cotacao and e.maior_cotacao and e.menor_cotacao > ZERO
            and (e.maior_cotacao - e.menor_cotacao) / e.menor_cotacao * CEM > LIMITE_DISPERSAO_PCT):
        r.append(Risco("moderado", u.rotulo, "Cotações com diferença acima de 30 %: verifique se os produtos "
                                          "atendem à mesma especificação do edital.", "fornecimento"))
    if not e.prazo_informado:
        r.append(Risco("baixo", u.rotulo, "Prazo de entrega do fornecedor escolhido não informado.",
                           "fornecimento"))
    if u.inicial_limitado_teto and not u.sem_desconto_aceitavel:
        r.append(Risco("moderado", u.rotulo, f"O preço ideal ultrapassa o teto: margem possível no teto é "
                                          f"{_pct(u.margem_efetiva)}, abaixo da desejada."))
    if (u.desconto_max_pct is not None and ZERO <= u.desconto_max_pct < LIMITE_FOLGA_PCT
            and not u.sem_desconto_aceitavel):
        r.append(Risco("moderado", u.rotulo, f"Pouca margem para negociação: desconto máximo de apenas "
                                          f"{_pct(u.desconto_max_pct)} sobre o teto."))
    if u.sem_desconto_aceitavel:
        r.append(Risco("alto", u.rotulo, "O preço mínimo ultrapassa o teto do edital: não existe desconto "
                                         "financeiramente aceitável nas condições cadastradas."))
    if (u.lucro_total is not None and u.lucro_total < ZERO) or (u.margem_no_teto is not None and u.margem_no_teto < ZERO):
        r.append(Risco("crítico", u.rotulo, "Mesmo vendendo pelo teto do edital o item gera prejuízo (o teto não "
                                            "cobre custos e tributos).", "preço"))
    if (e.preco_manual_unit is not None and u.minimo_unit is not None and e.preco_manual_unit < u.minimo_unit):
        r.append(Risco("alto", u.rotulo, "O preço de venda manual cadastrado está abaixo do lance mínimo "
                                         "calculado com contingência e comissão."))
    if u.lance is not None and u.lance.cor in (LARANJA, VERMELHO) and not u.lance.erros:
        r.append(Risco("alto", u.rotulo, f"Lance informado: {u.lance.mensagem}"))
    if u.teto_total and u.minimo_total and u.minimo_total < u.teto_total * Decimal("0.5"):
        r.append(Risco("baixo", u.rotulo, "Lance mínimo abaixo de 50 % do teto: confirme custos e esteja "
                                          "preparado para comprovar a exequibilidade da proposta."))


def _finalizar_item(u: Unidade, e: ItemEntrada, p: Premissas):
    relevantes = any(r.nivel in RELEVANTES for r in u.riscos)
    pend = bool(u.pendencias or u.erros)
    u.cor, u.classificacao = classificar(u.teto_unit, u.ideal_unit, u.minimo_unit, u.equilibrio_unit, pend, relevantes)
    u.parecer = _parecer_unidade(u)


def _parecer_unidade(u: Unidade) -> str:
    if u.classificacao == INCONCLUSIVA:
        motivos = u.erros + u.pendencias
        return "Dados insuficientes: " + "; ".join(motivos[:3]) + ". Não há parecer conclusivo até completar os dados."
    if u.cor == VERMELHO:
        return "Não recomendado: o teto não cobre os custos e impostos (prejuízo)."
    if u.cor == LARANJA:
        return ("Não recomendado: o teto cobre os custos, mas não a margem mínima autorizada. Não existe desconto "
                "financeiramente aceitável nas condições cadastradas.")
    if u.cor == AMARELO:
        return (f"Recomendado com ressalvas: a margem desejada não cabe no teto; margem possível no lance inicial "
                f"{_pct(u.margem_efetiva)}. Não descer abaixo do lance mínimo autorizado.")
    if u.classificacao == RESSALVAS:
        return "Recomendado com ressalvas: margem desejada atingida, mas há riscos relevantes a verificar."
    return "Recomendado: margem desejada atingida dentro do teto, com custos completos."


def _cenarios(u: Unidade, p: Premissas, imp, com):
    if u.custo_completo_total is None or imp is None:
        return
    for pct in p.cenarios:
        c = Cenario(aumento_pct=pct)
        fator = UM + pct / CEM
        c.custo_completo = arredondar(u.custo_completo_total * fator)
        if u.tipo == "item" and u.quantidade and u.minimo_unit is not None and u.margem_minima_pct is not None:
            den = UM - imp - com - u.margem_minima_pct / CEM
            if den > ZERO:
                c.minimo_total = arredondar(arred_cima(c.custo_completo / den / u.quantidade, p.casas_decimais)
                                            * u.quantidade)
        if u.inicial_total is not None:
            c.lucro = lucro_em(u.inicial_total, c.custo_completo, imp, com)[0]
            c.margem = margem_de(c.lucro, u.inicial_total)
        _fechar_cenario(c, u)
        u.cenarios.append(c)


def _fechar_cenario(c: Cenario, u: Unidade):
    if c.minimo_total is not None and u.teto_total is not None:
        c.desconto_max = u.teto_total - c.minimo_total
        if u.teto_total > ZERO:
            c.desconto_max_pct = arredondar(c.desconto_max / u.teto_total * CEM)
    if c.margem is None or c.minimo_total is None or u.teto_total is None:
        c.cor, c.classificacao = CINZA, INCONCLUSIVA
    elif c.lucro is not None and c.lucro < ZERO:
        c.cor, c.classificacao = VERMELHO, NAO_RECOMENDADA
    elif c.minimo_total > u.teto_total:
        c.cor, c.classificacao = LARANJA, NAO_RECOMENDADA
    elif u.margem_pct is not None and c.margem < u.margem_pct:
        c.cor, c.classificacao = AMARELO, RESSALVAS
    else:
        c.cor, c.classificacao = VERDE, VIAVEL


# ==========================================================================
# Análise dinâmica de um lance informado
# ==========================================================================

@dataclass
class ResultadoLance:
    lance_unit: Optional[Decimal] = None
    receita: Optional[Decimal] = None
    impostos: Optional[Decimal] = None
    comissao: Optional[Decimal] = None
    lucro: Optional[Decimal] = None
    margem: Optional[Decimal] = None
    desconto: Optional[Decimal] = None          # em relação ao teto (total)
    desconto_pct: Optional[Decimal] = None
    distancia_minimo_unit: Optional[Decimal] = None  # lance − lance mínimo (negativo = abaixo do mínimo)
    cor: str = CINZA
    mensagem: str = ""
    erros: list = field(default_factory=list)


def analisar_lance(u: Unidade, lance_unit: Optional[Decimal]) -> ResultadoLance:
    """Recalcula receita, impostos, lucro, margem e descontos para um lance UNITÁRIO de um item."""
    r = ResultadoLance(lance_unit=lance_unit)
    if lance_unit is None:
        r.erros.append("Informe o valor do lance.")
    elif lance_unit <= ZERO:
        r.erros.append("O lance deve ser maior que zero.")
    if u.tipo != "item" or not u.quantidade:
        r.erros.append("Lances são analisados por item.")
    if u.custo_completo_total is None or u.impostos_pct is None:
        r.erros.append("Item sem custo completo ou sem impostos: lance não pode ser avaliado.")
    if r.erros:
        r.mensagem = r.erros[0]
        return r
    imp, com = u.impostos_pct / CEM, (u.comissao_pct or ZERO) / CEM
    r.receita = arredondar(lance_unit * u.quantidade)
    r.lucro, r.impostos, r.comissao = lucro_em(r.receita, u.custo_completo_total, imp, com)
    r.margem = margem_de(r.lucro, r.receita)
    if u.teto_total is not None:
        r.desconto = u.teto_total - r.receita
        if u.teto_total > ZERO:
            r.desconto_pct = arredondar(r.desconto / u.teto_total * CEM)
    if u.minimo_unit is not None:
        r.distancia_minimo_unit = lance_unit - u.minimo_unit
    if r.lucro < ZERO:
        r.cor, r.mensagem = VERMELHO, "PREJUÍZO: o lance não cobre custos, impostos e comissões."
    elif u.minimo_unit is not None and lance_unit < u.minimo_unit:
        r.cor, r.mensagem = LARANJA, "Lance abaixo do mínimo: compromete a margem mínima."
    elif u.ideal_unit is not None and lance_unit < u.ideal_unit:
        r.cor, r.mensagem = AMARELO, "Margem aceitável, abaixo da desejada."
    else:
        r.cor, r.mensagem = VERDE, "Margem desejada preservada."
    if u.teto_unit is not None and lance_unit > u.teto_unit:
        r.cor, r.mensagem = VERMELHO, "Lance ACIMA do teto do edital: proposta seria desclassificada."
    return r


# ==========================================================================
# Agrupamento: lote e global
# ==========================================================================

CAMPOS_SOMA = ("aquisicao_total", "despesas_total", "contingencia", "custo_completo_total", "teto_total",
               "ideal_total", "inicial_total", "intermediario_total", "minimo_total", "equilibrio_total",
               "impostos_total", "comissao_total", "lucro_total", "lucro_minimo_total",
               "lance_ideal_total", "lance_competitivo_total")


def agrupar(tipo: str, rotulo: str, itens: list, p: Premissas, teto_override: Optional[Decimal] = None) -> Unidade:
    u = Unidade(tipo=tipo, rotulo=rotulo, itens=[n for i in itens for n in i.itens],
                descricao=f"{len(itens)} itens")
    for i in itens:
        u.pendencias += [f"{i.rotulo}: {x}" for x in i.pendencias]
        u.erros += [f"{i.rotulo}: {x}" for x in i.erros]
        u.riscos += i.riscos
        u.despesas_ausentes += [f"{i.rotulo}: {x}" for x in i.despesas_ausentes]
    for campo in CAMPOS_SOMA:
        valores = [getattr(i, campo) for i in itens]
        setattr(u, campo, sum(valores, ZERO) if valores and all(v is not None for v in valores) else None)
    u.despesas_categoria = _somar_categorias(itens)
    for campo in ("recuperaveis", "capital_giro"):
        valores = [getattr(i, campo) for i in itens]
        setattr(u, campo, sum(valores, ZERO) if valores and all(v is not None for v in valores) else None)
    if teto_override is not None:
        u.teto_total = teto_override
    u.inicial_limitado_teto = any(i.inicial_limitado_teto for i in itens)
    for nome in ("lance_ideal", "lance_competitivo"):
        tot = getattr(u, f"{nome}_total")
        sit = ""
        if tot is not None and u.teto_total is not None and tot > u.teto_total:
            sit = "inviável no teto (preço acima do valor máximo)"
        elif any(getattr(i, f"{nome}_situacao").startswith("inviável") for i in itens):
            sit = "itens acima do teto unitário"
        setattr(u, f"{nome}_situacao", sit)
    u.referencia_minima_aplicada = any(i.referencia_minima_aplicada for i in itens)
    u.observacoes = [f"{i.rotulo}: {x}" for i in itens for x in i.observacoes]
    if u.lucro_total is not None:
        u.margem_efetiva = margem_de(u.lucro_total, u.inicial_total)
    if u.lucro_minimo_total is not None:
        u.margem_no_minimo = margem_de(u.lucro_minimo_total, u.minimo_total)
    _desconto(u)
    if u.sem_desconto_aceitavel:
        u.riscos.append(Risco("alto", rotulo, "O preço mínimo do conjunto ultrapassa o valor máximo: não existe "
                                             "desconto financeiramente aceitável nas condições cadastradas."))
    relevantes = any(r.nivel in RELEVANTES for r in u.riscos)
    u.cor, u.classificacao = classificar(u.teto_total, u.ideal_total, u.minimo_total, u.equilibrio_total,
                                         bool(u.pendencias or u.erros), relevantes)
    if not (u.pendencias or u.erros) and any(i.cor in (LARANJA, VERMELHO) for i in itens) and u.cor in (VERDE, AMARELO):
        u.riscos.append(Risco("moderado", rotulo, "Há itens do conjunto com preço mínimo acima do teto unitário; "
                                               "verifique se o edital exige respeitar o teto de cada item."))
        u.classificacao = RESSALVAS
        if u.cor == VERDE:
            u.cor = AMARELO
    u.parecer = _parecer_unidade(u)
    _somar_margens(u, itens, p)
    # cenários do conjunto: soma dos cenários dos itens
    for k, pct in enumerate(p.cenarios):
        c = Cenario(aumento_pct=pct)
        cs = [i.cenarios[k] for i in itens if len(i.cenarios) > k]
        if len(cs) == len(itens):
            for campo in ("custo_completo", "minimo_total", "lucro"):
                vals = [getattr(x, campo) for x in cs]
                setattr(c, campo, sum(vals, ZERO) if all(v is not None for v in vals) else None)
            if c.lucro is not None and u.inicial_total:
                c.margem = margem_de(c.lucro, u.inicial_total)
        _fechar_cenario(c, u)
        u.cenarios.append(c)
    return u


def _somar_categorias(unidades) -> dict:
    tot = {}
    for x in unidades:
        for k, v in (x.despesas_categoria or {}).items():
            tot[k] = tot.get(k, ZERO) + v
    return tot


def _chave_lote(item: Unidade, entrada: ItemEntrada) -> str:
    return entrada.lote.strip() or f"__item_{entrada.numero}"


# ==========================================================================
# Análise completa
# ==========================================================================

def versao_dados(entradas: list, p: Premissas) -> str:
    """Impressão digital dos dados analisados (muda quando qualquer custo/premissa muda)."""
    bruto = json.dumps({"p": asdict(p), "i": [asdict(e) for e in entradas]}, default=str, sort_keys=True)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:12]


def analisar(entradas: list, p: Premissas) -> Analise:
    itens = [calcular_item(e, p) for e in entradas]

    if p.criterio == "global":
        unidades = [agrupar("global", "Global", itens, p, p.valor_global)] if itens else []
    elif p.criterio == "lote":
        grupos = {}
        for u, e in zip(itens, entradas):
            grupos.setdefault(_chave_lote(u, e), []).append(u)
        unidades = []
        for chave, membros in grupos.items():
            if chave.startswith("__item_"):
                unidades.append(membros[0])
            else:
                unidades.append(agrupar("lote", f"Lote {chave}", membros, p))
    else:
        unidades = itens

    cons = _consolidar(unidades, p)
    riscos = [r for u in unidades for r in u.riscos]
    riscos = list({(r.unidade, r.texto): r for r in riscos}.values())
    if p.contingencia_pct is None:
        riscos.insert(0, Risco("alto", "Licitação", "Reserva para imprevistos (contingência) não definida."))
    elif p.contingencia_pct == ZERO:
        riscos.append(Risco("moderado", "Licitação", "Reserva para imprevistos igual a 0 %: qualquer variação de "
                                                  "custo reduz diretamente o lucro."))
    if cons.valor_maximo_global is not None and cons.inicial_total > cons.valor_maximo_global:
        riscos.append(Risco("alto", "Licitação", "A soma dos lances iniciais ultrapassa o valor máximo global."))
    esquecidas = _despesas_esquecidas(itens, entradas)
    recs = _recomendacoes(unidades, cons, p)
    return Analise(p, unidades, itens, cons, riscos, esquecidas, recs, versao_dados(entradas, p))


def _consolidar(unidades: list, p: Premissas) -> Consolidado:
    c = Consolidado(criterio=p.criterio)
    tetos = [u.teto_total for u in unidades if u.teto_total is not None]
    c.valor_maximo_global = p.valor_global if p.valor_global is not None else (sum(tetos, ZERO) if tetos else None)
    c.teto_total = c.valor_maximo_global
    completos = [u for u in unidades if u.custo_completo_total is not None and u.minimo_total is not None
                 and u.inicial_total is not None and u.teto_total is not None]
    c.despesas_categoria = _somar_categorias(completos)
    for u in completos:
        c.recuperaveis_total += u.recuperaveis or ZERO
        c.capital_giro_total += u.capital_giro or ZERO
        c.aquisicao_total += u.aquisicao_total or ZERO
        c.despesas_total += u.despesas_total or ZERO
        c.contingencia_total += u.contingencia or ZERO
        c.custo_total += u.custo_completo_total
        c.impostos_total += u.impostos_total or ZERO
        c.comissao_total += u.comissao_total or ZERO
        c.ideal_total += u.ideal_total or ZERO
        c.inicial_total += u.inicial_total
        c.intermediario_total += u.intermediario_total or ZERO
        c.minimo_total += u.minimo_total
        c.equilibrio_total += u.equilibrio_total or ZERO
        c.referencia_total += u.teto_total
        c.lucro_total += u.lucro_total or ZERO
    if c.inicial_total > ZERO:
        c.margem_ponderada = margem_de(c.lucro_total, c.inicial_total)
    if completos:
        c.desconto_max = c.referencia_total - c.minimo_total
        if c.referencia_total > ZERO:
            c.desconto_max_pct = arredondar(c.desconto_max / c.referencia_total * CEM)
    for u in unidades:
        alvo = {VIAVEL: c.viaveis, RESSALVAS: c.com_riscos, NAO_RECOMENDADA: c.nao_recomendados,
                INCONCLUSIVA: c.inconclusivos}[u.classificacao]
        alvo.append(u.rotulo)
    # cenários consolidados (unidades completas)
    for k, pct in enumerate(p.cenarios):
        cen = Cenario(aumento_pct=pct)
        cs = [u.cenarios[k] for u in completos if len(u.cenarios) > k]
        if completos and len(cs) == len(completos) and all(x.minimo_total is not None and x.lucro is not None for x in cs):
            cen.custo_completo = sum((x.custo_completo for x in cs), ZERO)
            cen.minimo_total = sum((x.minimo_total for x in cs), ZERO)
            cen.lucro = sum((x.lucro for x in cs), ZERO)
            cen.margem = margem_de(cen.lucro, c.inicial_total)
            cen.desconto_max = c.referencia_total - cen.minimo_total
            if c.referencia_total > ZERO:
                cen.desconto_max_pct = arredondar(cen.desconto_max / c.referencia_total * CEM)
            n_ruins = sum(1 for x in cs if x.classificacao == NAO_RECOMENDADA)
            cen.classificacao = (NAO_RECOMENDADA if n_ruins == len(cs) else RESSALVAS if n_ruins or any(
                x.classificacao == RESSALVAS for x in cs) else VIAVEL)
            cen.cor = {VIAVEL: VERDE, RESSALVAS: AMARELO, NAO_RECOMENDADA: VERMELHO if cen.lucro < ZERO else LARANJA}[cen.classificacao]
        c.cenarios.append(cen)

    # classificação geral
    if not unidades or c.inconclusivos:
        c.classificacao, c.cor = INCONCLUSIVA, CINZA
    elif len(c.nao_recomendados) == len(unidades):
        c.classificacao = NAO_RECOMENDADA
        c.cor = VERMELHO if any(u.cor == VERMELHO for u in unidades) else LARANJA
    elif len(c.viaveis) == len(unidades):
        c.classificacao, c.cor = VIAVEL, VERDE
    else:
        c.classificacao, c.cor = RESSALVAS, AMARELO
    c.diagnostico = _diagnostico(c, unidades)
    c.margens = []
    if unidades:
        _somar_margens(c, unidades, p)
    return c


def _diagnostico(c: Consolidado, unidades: list) -> str:
    n = len(unidades)
    if c.classificacao == INCONCLUSIVA:
        return (f"DADOS INSUFICIENTES: {len(c.inconclusivos)} de {n} unidade(s) com dados incompletos "
                f"({', '.join(c.inconclusivos[:6])}). Não há parecer conclusivo sem completar custos, "
                "despesas essenciais, impostos e margens.")
    if c.classificacao == NAO_RECOMENDADA:
        return ("Participação NÃO RECOMENDADA: o valor máximo não cobre os custos com a margem mínima autorizada "
                "em nenhuma unidade.")
    if c.classificacao == VIAVEL:
        return "Participação RECOMENDADA: a margem desejada cabe no teto em todas as unidades e os custos estão completos."
    partes = []
    if c.nao_recomendados:
        partes.append(f"não participar de {', '.join(c.nao_recomendados)}")
    if c.com_riscos:
        partes.append(f"atenção a {', '.join(c.com_riscos)}")
    return "Participação RECOMENDADA COM RESSALVAS: " + "; ".join(partes) + "."


def _despesas_esquecidas(itens: list, entradas: list) -> list:
    """Despesas em branco (não informadas) agrupadas por tipo."""
    por_tipo = {}
    if entradas and all(e.despesas_nao_lancadas is not None for e in entradas):
        ess, outras = {}, {}
        for e in entradas:
            for nome in e.essenciais_ausentes or []:
                ess.setdefault(nome, []).append(e.numero)
            for nome in e.despesas_nao_lancadas:
                outras.setdefault(nome, []).append(e.numero)
        linhas = [f"{n} (essencial): não lançada nos itens {', '.join(v)}" for n, v in ess.items()]
        linhas += [f"{n}: sem lançamento nos itens {', '.join(v)}" for n, v in outras.items()]
        return linhas
    for u, e in zip(itens, entradas):
        for chave, nome in DESPESAS:
            if e.despesas.get(chave) is None:
                por_tipo.setdefault(nome, []).append(e.numero)
    linhas = []
    for nome, nums in por_tipo.items():
        essencial = any(nome == NOMES_DESPESAS[k] for k in DESPESAS_ESSENCIAIS)
        if essencial or len(nums) == len(itens):
            linhas.append(f"{nome}{' (essencial)' if essencial else ''}: não informado nos itens {', '.join(nums)}")
    return linhas


def _recomendacoes(unidades: list, c: Consolidado, p: Premissas) -> list:
    from calculos import fmt_moeda, fmt_pct  # importação local: formatação apenas para texto
    recs = []
    for u in unidades:
        if u.classificacao == INCONCLUSIVA:
            recs.append(f"{u.rotulo}: completar os dados antes de decidir ({'; '.join((u.erros + u.pendencias)[:2])}).")
        elif u.classificacao == NAO_RECOMENDADA:
            texto = f"{u.rotulo}: não participar nas condições atuais."
            if u.teto_total is not None and u.minimo_total is not None and u.custo_completo_total:
                excesso = u.minimo_total - u.teto_total
                reducao = arredondar(u.custo_completo_total * excesso / u.minimo_total) if u.minimo_total else None
                if reducao and reducao > ZERO:
                    texto += f" Seria preciso reduzir o custo completo em cerca de {fmt_moeda(reducao)} para preservar a margem mínima."
            recs.append(texto)
        else:
            alvo = "unitário " if u.tipo == "item" else "total "
            ini = u.inicial_unit if u.tipo == "item" else u.inicial_total
            mid = u.intermediario_unit if u.tipo == "item" else u.intermediario_total
            fim = u.minimo_unit if u.tipo == "item" else u.minimo_total
            recs.append(f"{u.rotulo}: abrir em {fmt_moeda(ini)} ({alvo.strip()}), negociar até {fmt_moeda(mid)} e "
                        f"não descer abaixo de {fmt_moeda(fim)} (desconto máximo {fmt_pct(u.desconto_max_pct)}).")
    if p.contingencia_pct is None:
        recs.append("Definir a reserva de contingência (Premissas) antes da decisão.")
    recs.append("Confirmar validade das cotações, prazos de entrega e especificações exigidas pelo edital.")
    recs.append("Esta análise é apoio à decisão: a participação e cada lance exigem validação humana. "
                "Nenhum lance é enviado automaticamente.")
    return recs


# ==========================================================================
# Conversão dos itens do sistema (dicts de cotacoes.listar_itens) para entrada
# ==========================================================================

def entradas_de_itens(itens: list, resultados: dict) -> list:
    """itens: lista de dicts (cotacoes.listar_itens); resultados: {id: calculos.ResultadoItem}."""
    lista = []
    for it in itens:
        r = resultados[it["id"]]
        precos = [c["preco_unit"] for c in it["cotacoes"] if c["preco_unit"] is not None]
        if r.aquisicao_manual:
            forn = "Aquisição manual"
            prazo = True
        elif r.idx_usado is not None:
            forn = it["cotacoes"][r.idx_usado]["fornecedor_nome"] or f"Fornecedor {r.idx_usado + 1}"
            prazo = bool(it["cotacoes"][r.idx_usado]["prazo_entrega"].strip())
        else:
            forn, prazo = "", True
        lista.append(ItemEntrada(
            id=it["id"], numero=it["numero_item"], descricao=it["descricao"], unidade=it["unidade"],
            quantidade=it["quantidade"], teto_unit=it["valor_max_unit"], lote=it.get("lote") or "",
            fornecedor=forn, aquisicao_unit=r.preco_compra_unit, qtd_cotacoes=len(precos),
            menor_cotacao=min(precos) if precos else None, maior_cotacao=max(precos) if precos else None,
            escolhido_nao_e_menor=(r.idx_usado is not None and r.idx_menor is not None and r.idx_usado != r.idx_menor
                                   and not r.aquisicao_manual),
            prazo_informado=prazo,
            despesas=({"composicao": it["composicao"].despesas_total}
                      if it.get("composicao") is not None and it["composicao"].informadas else
                      {} if it.get("composicao") is not None else {k: it["custos"].get(k) for k, _ in DESPESAS}),
            impostos_pct=it["preco"]["impostos_pct"], margem_pct=it["preco"]["margem_pct"],
            margem_minima_pct=it["preco"]["margem_minima_pct"], preco_manual_unit=it["preco"]["preco_manual_unit"],
            lance_unit=it.get("lance_unit"), **_campos_composicao(it.get("composicao"))))
    return lista


def _campos_composicao(comp) -> dict:
    """Converte a composição de custos (despesas_calc.ComposicaoItem) nos campos de ItemEntrada."""
    if comp is None:
        return {}
    linhas = []
    for ln in comp.linhas:
        linhas.append({"tipo": ln.tipo, "categoria": ln.categoria, "origem": ln.origem, "situacao": ln.situacao,
                       "valor": ln.valor, "pct_faturamento": ln.pct_faturamento, "recuperavel": ln.recuperavel,
                       "automatico": ln.automatico})
    return dict(
        essenciais_ausentes=list(comp.essenciais_ausentes),
        despesas_pendentes=[p for p in comp.pendencias if not p.startswith("Despesas essenciais")],
        despesas_nao_lancadas=list(comp.nao_lancados), avisos_despesas=list(comp.avisos),
        despesas_categoria=dict(comp.por_categoria), impostos_extra_pct=comp.pct_impostos,
        encargos_extra_pct=comp.pct_encargos, recuperaveis=comp.recuperaveis, composicao=linhas)


def para_dict(obj):
    """Serializa a análise (Decimal -> texto) para JSON."""
    return json.loads(json.dumps(asdict(obj) if hasattr(obj, "__dataclass_fields__") else obj, default=str))


# ==========================================================================
# Capital de giro e atraso de pagamento (cenários adversos)
# ==========================================================================

ATRASOS_PADRAO = (30, 60, 90)


@dataclass
class CenarioAtraso:
    atraso_dias: int
    dias_exposicao: Optional[int] = None
    custo_financeiro_extra: Optional[Decimal] = None   # None = taxa não informada
    lucro_apos: Optional[Decimal] = None
    margem_apos: Optional[Decimal] = None


@dataclass
class CapitalGiro:
    necessidade: Optional[Decimal] = None        # desembolso antes do recebimento (aquisição + despesas + garantias)
    disponivel: Optional[Decimal] = None         # capital de giro disponível informado pela empresa
    saldo: Optional[Decimal] = None              # disponível − necessidade
    comprometimento_pct: Optional[Decimal] = None
    prazo_entrega_dias: Optional[int] = None
    prazo_recebimento_dias: Optional[int] = None
    prazo_pagamento_fornecedor_dias: Optional[int] = None
    dias_exposicao: Optional[int] = None         # entrega + recebimento − prazo pago pelo fornecedor
    taxa_mensal_pct: Optional[Decimal] = None
    custo_financeiro: Optional[Decimal] = None   # custo do capital no prazo normal (informativo)
    lucro_base: Optional[Decimal] = None
    receita_base: Optional[Decimal] = None
    atrasos: list = field(default_factory=list)
    nivel: str = "moderado"
    pendencias: list = field(default_factory=list)
    observacoes: list = field(default_factory=list)


def _int(v):
    try:
        return None if v is None or str(v).strip() == "" else int(Decimal(str(v)))
    except Exception:  # noqa: BLE001
        return None


def analisar_capital_giro(analise: Analise, disponivel=None, prazo_entrega_dias=None, prazo_recebimento_dias=None,
                          taxa_mensal_pct=None, prazo_pagamento_fornecedor_dias=None,
                          atrasos=ATRASOS_PADRAO) -> CapitalGiro:
    """Compara a necessidade de capital com o disponível e simula atrasos de pagamento do órgão.
    Nada é presumido: sem prazo ou taxa, o respectivo valor fica em branco e vira pendência."""
    c = analise.consolidado
    g = CapitalGiro(disponivel=disponivel, taxa_mensal_pct=taxa_mensal_pct,
                    prazo_entrega_dias=_int(prazo_entrega_dias), prazo_recebimento_dias=_int(prazo_recebimento_dias),
                    prazo_pagamento_fornecedor_dias=_int(prazo_pagamento_fornecedor_dias))
    completos = c.inicial_total > ZERO
    if completos:
        g.necessidade = c.capital_giro_total
        g.lucro_base, g.receita_base = c.lucro_total, c.inicial_total
    else:
        g.pendencias.append("Necessidade de capital de giro indisponível: custos incompletos.")
    if disponivel is None:
        g.pendencias.append("Capital de giro disponível da empresa não informado (Configurações › Dados da empresa).")
    if g.prazo_recebimento_dias is None:
        g.pendencias.append("Prazo de recebimento do órgão não informado (dados do edital).")
    if g.prazo_entrega_dias is None:
        g.pendencias.append("Prazo de entrega/execução não informado (dados do edital).")
    if taxa_mensal_pct is None:
        g.observacoes.append("Taxa de custo financeiro mensal não informada: o custo do capital e dos atrasos não "
                             "é calculado (só a exposição em dias).")
    if g.prazo_recebimento_dias is not None:
        dias = g.prazo_recebimento_dias + (g.prazo_entrega_dias or 0) - (g.prazo_pagamento_fornecedor_dias or 0)
        g.dias_exposicao = max(dias, 0)
    if g.necessidade is not None and taxa_mensal_pct is not None and g.dias_exposicao is not None:
        g.custo_financeiro = arredondar(g.necessidade * taxa_mensal_pct / CEM * Decimal(g.dias_exposicao) / 30)
        g.observacoes.append("Custo do capital no prazo normal é informativo: compare com o lançamento 'Custos "
                             "financeiros' da composição (não é somado de novo ao custo).")
    for atraso in atrasos:
        a = CenarioAtraso(atraso_dias=int(atraso))
        if g.dias_exposicao is not None:
            a.dias_exposicao = g.dias_exposicao + a.atraso_dias
        if g.necessidade is not None and taxa_mensal_pct is not None:
            a.custo_financeiro_extra = arredondar(g.necessidade * taxa_mensal_pct / CEM * Decimal(a.atraso_dias) / 30)
            if g.lucro_base is not None:
                a.lucro_apos = g.lucro_base - a.custo_financeiro_extra
                a.margem_apos = margem_de(a.lucro_apos, g.receita_base)
        g.atrasos.append(a)
    if g.necessidade is not None and disponivel is not None:
        g.saldo = disponivel - g.necessidade
        if disponivel > ZERO:
            g.comprometimento_pct = arredondar(g.necessidade / disponivel * CEM)
    # nível de risco
    if g.saldo is not None and g.saldo < ZERO:
        g.nivel = "crítico"
    elif g.comprometimento_pct is not None and g.comprometimento_pct > Decimal("80"):
        g.nivel = "alto"
    elif any(a.lucro_apos is not None and a.lucro_apos < ZERO for a in g.atrasos):
        g.nivel = "alto"
    elif g.pendencias or (g.comprometimento_pct is not None and g.comprometimento_pct > Decimal("50")):
        g.nivel = "moderado"
    else:
        g.nivel = "baixo"
    return g


def riscos_capital(g: CapitalGiro) -> list:
    from calculos import fmt_moeda  # formatação apenas para texto
    r = []
    if g.saldo is not None and g.saldo < ZERO:
        r.append(Risco("crítico", "Licitação", f"Capital de giro insuficiente: a operação exige {fmt_moeda(g.necessidade)}"
                       f" antes do recebimento e a empresa dispõe de {fmt_moeda(g.disponivel)}.", "financeiro"))
    elif g.nivel == "alto" and g.comprometimento_pct is not None and g.comprometimento_pct > Decimal("80"):
        r.append(Risco("alto", "Licitação", f"A operação compromete {g.comprometimento_pct} % do capital de giro "
                                            "disponível.", "financeiro"))
    piores = [a for a in g.atrasos if a.lucro_apos is not None and a.lucro_apos < ZERO]
    if piores:
        r.append(Risco("alto", "Licitação", f"Com atraso de {piores[0].atraso_dias} dias no pagamento do órgão o custo "
                                            "financeiro consome todo o lucro previsto.", "pagamento"))
    if g.prazo_recebimento_dias is not None and g.prazo_recebimento_dias > 60:
        r.append(Risco("moderado", "Licitação", f"Prazo de recebimento longo ({g.prazo_recebimento_dias} dias).",
                       "pagamento"))
    return r

