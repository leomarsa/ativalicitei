"""
calculos.py - Regras de cálculo do AtivaLICITEI.

Módulo puro (sem interface e sem banco de dados), todo baseado em Decimal.

Convenções:
  * None significa "valor ausente / não informado"; Decimal("0") significa zero.
  * Percentuais são recebidos em pontos percentuais (ex.: 15 = 15 %) e
    convertidos para fração (0,15) antes de qualquer cálculo.
  * Valores monetários de resultado são arredondados ao centavo (ROUND_HALF_UP).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext
from typing import Optional, Sequence

getcontext().prec = 28

CENTAVO = Decimal("0.01")
CEM = Decimal("100")
ZERO = Decimal("0")
UM = Decimal("1")


class ErroValor(ValueError):
    """Valor digitado que não pode ser interpretado como número."""


# --------------------------------------------------------------------------
# Conversão de texto <-> Decimal (padrão brasileiro)
# --------------------------------------------------------------------------

def parse_decimal(valor, campo: str = "Valor") -> Optional[Decimal]:
    """Converte texto (pt-BR ou não) em Decimal. Texto vazio -> None.

    Aceita: "17.920,83", "17920,83", "17920.83", "R$ 1.234,56", "15%", "12".
    """
    if valor is None:
        return None
    if isinstance(valor, Decimal):
        return valor
    if isinstance(valor, bool):
        raise ErroValor(f"{campo}: valor inválido.")
    if isinstance(valor, int):
        return Decimal(valor)
    if isinstance(valor, float):
        return Decimal(str(valor))

    s = str(valor).strip()
    for lixo in ("R$", "%", " ", " "):
        s = s.replace(lixo, "")
    if s == "":
        return None

    negativo = s.startswith("-")
    if negativo:
        s = s[1:]

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):        # 1.234,56 (pt-BR)
            s = s.replace(".", "").replace(",", ".")
        else:                                  # 1,234.56 (en-US)
            s = s.replace(",", "")
    elif "," in s:                             # 1234,56
        if s.count(",") > 1:
            raise ErroValor(f"{campo}: valor inválido '{valor}'.")
        s = s.replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # 17.920 -> milhar
        s = s.replace(".", "")

    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", s):
        raise ErroValor(f"{campo}: valor inválido '{valor}'.")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:  # pragma: no cover - protegido pelo regex
        raise ErroValor(f"{campo}: valor inválido '{valor}'.") from exc
    return -d if negativo else d


def para_db(valor: Optional[Decimal]) -> Optional[str]:
    """Decimal -> texto para gravar no SQLite (exato). None continua None."""
    return None if valor is None else str(valor)


def de_db(valor) -> Optional[Decimal]:
    """Texto do SQLite -> Decimal. NULL/vazio -> None."""
    if valor is None or valor == "":
        return None
    return Decimal(str(valor))


def arredondar(valor: Optional[Decimal], casas: int = 2) -> Optional[Decimal]:
    if valor is None:
        return None
    return valor.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)


def fmt_numero(valor: Optional[Decimal], casas: int = 2, vazio: str = "") -> str:
    """Formata no padrão brasileiro: 1.234,56."""
    if valor is None:
        return vazio
    q = arredondar(Decimal(valor), casas)
    texto = f"{q:,.{casas}f}"
    return texto.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def fmt_moeda(valor: Optional[Decimal], vazio: str = "—") -> str:
    if valor is None:
        return vazio
    return "R$ " + fmt_numero(valor, 2)


def fmt_pct(valor: Optional[Decimal], vazio: str = "—") -> str:
    if valor is None:
        return vazio
    return fmt_numero(valor, 2) + " %"


def fmt_qtd(valor: Optional[Decimal], vazio: str = "") -> str:
    """Quantidade sem casas desnecessárias: 12 -> '12', 2,5 -> '2,5'."""
    if valor is None:
        return vazio
    v = Decimal(valor)
    if v == v.to_integral_value():
        return fmt_numero(v, 0)
    casas = min(max(-v.normalize().as_tuple().exponent, 0), 6)
    return fmt_numero(v, casas)


def para_campo(valor: Optional[Decimal], casas: int = 2) -> str:
    """Texto para preencher um campo de edição (sem 'R$')."""
    if valor is None:
        return ""
    return fmt_numero(valor, casas)




# --------------------------------------------------------------------------
# Cálculo de um item
# --------------------------------------------------------------------------

#: Nomes dos custos adicionais (valores TOTAIS do item/lote, nunca unitários).
DESPESAS = (
    ("frete", "Frete e logística"),
    ("instalacao", "Instalação"),
    ("configuracao", "Configuração"),
    ("materiais", "Materiais e acessórios"),
    ("mao_obra", "Mão de obra"),
    ("garantia", "Garantia e manutenção"),
    ("financeiros", "Custos financeiros"),
    ("indiretas", "Despesas indiretas"),
    ("outras", "Outras despesas"),
)

#: Despesas que precisam ser informadas (use 0 quando não se aplicar) para recomendar participação.
DESPESAS_ESSENCIAIS = ("frete", "instalacao", "garantia", "financeiros")


@dataclass
class EntradaItem:
    quantidade: Optional[Decimal]
    teto_unitario: Optional[Decimal] = None
    precos: Sequence[Optional[Decimal]] = (None, None, None)
    selecionado: Optional[int] = None            # 0, 1, 2 ou None (= menor preço)
    aquisicao_manual_unit: Optional[Decimal] = None  # substitui a cotação, se informado
    despesas: dict = field(default_factory=dict)     # chave de DESPESAS -> Decimal|None
    impostos_pct: Optional[Decimal] = None
    margem_pct: Optional[Decimal] = None
    margem_minima_pct: Optional[Decimal] = None
    preco_manual_unit: Optional[Decimal] = None     # preço de venda definido pelo usuário
    encargos_pct: Optional[Decimal] = None          # % sobre faturamento lançados na composição de custos


@dataclass
class ResultadoItem:
    teto_total: Optional[Decimal] = None
    menor_preco: Optional[Decimal] = None
    idx_menor: Optional[int] = None
    idx_usado: Optional[int] = None
    aquisicao_manual: bool = False
    preco_compra_unit: Optional[Decimal] = None
    compra_total: Optional[Decimal] = None          # custo total de aquisição
    despesas: Decimal = ZERO                        # total de despesas adicionais
    despesas_informadas: bool = False
    encargos_pct: Optional[Decimal] = None          # % sobre faturamento somados aos impostos no preço
    custo_total: Optional[Decimal] = None           # custo operacional total
    custo_unit: Optional[Decimal] = None            # custo operacional unitário
    sugerido_total: Optional[Decimal] = None
    sugerido_unit: Optional[Decimal] = None
    minimo_total: Optional[Decimal] = None
    minimo_unit: Optional[Decimal] = None
    equilibrio_total: Optional[Decimal] = None
    equilibrio_unit: Optional[Decimal] = None
    preco_manual: bool = False
    venda_total: Optional[Decimal] = None           # venda considerada (manual ou sugerida)
    venda_unit: Optional[Decimal] = None
    impostos_valor: Optional[Decimal] = None
    lucro: Optional[Decimal] = None
    margem_efetiva: Optional[Decimal] = None
    diferenca_teto_unit: Optional[Decimal] = None   # teto - venda (positivo = abaixo do teto)
    diferenca_teto_total: Optional[Decimal] = None
    acima_teto: bool = False
    minimo_acima_teto: bool = False
    erros: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

    @property
    def situacao(self) -> str:
        if self.erros:
            return "Erro nos dados"
        if self.preco_compra_unit is None:
            return "Cotação pendente"
        if self.venda_total is None:
            return "Precificação pendente"
        if self.lucro is not None and self.lucro < ZERO:
            return "Prejuízo"
        if self.minimo_acima_teto:
            return "Inviável (mín. > teto)"
        if self.acima_teto:
            return "Acima do teto"
        return "OK"


def validar_percentual(valor: Optional[Decimal], nome: str, erros: list) -> Optional[Decimal]:
    """Valida um percentual (0 <= p < 100) e devolve a FRAÇÃO (15 -> 0,15)."""
    if valor is None:
        return None
    if valor < ZERO:
        erros.append(f"{nome} não pode ser negativo.")
        return None
    if valor >= CEM:
        erros.append(f"{nome} deve ser menor que 100 %.")
        return None
    return valor / CEM


def _preco_por_margem(custo: Decimal, imp: Decimal, marg: Decimal, nome: str, erros: list):
    """custo ÷ (1 − impostos − margem). Retorna None se o denominador não for positivo."""
    den = UM - imp - marg
    if den <= ZERO:
        erros.append(f"Impostos + {nome} devem somar menos de 100 %.")
        return None
    return arredondar(custo / den)


def calcular_item(e: EntradaItem) -> ResultadoItem:
    r = ResultadoItem()

    # ---- quantidade e teto ------------------------------------------------
    qtd = e.quantidade
    if qtd is None:
        r.erros.append("Informe a quantidade.")
    elif qtd <= ZERO:
        r.erros.append("A quantidade deve ser maior que zero.")
        qtd = None

    teto = e.teto_unitario
    if teto is not None and teto < ZERO:
        r.erros.append("O valor máximo unitário não pode ser negativo.")
        teto = None
    elif teto is None:
        r.avisos.append("Valor máximo (teto) do edital não informado.")
    if teto is not None and qtd is not None:
        r.teto_total = arredondar(qtd * teto)

    # ---- cotações: menor preço válido (em branco NÃO é zero) --------------
    precos = (list(e.precos) + [None, None, None])[:3]
    for i, p in enumerate(precos):
        if p is not None and p < ZERO:
            r.erros.append(f"Cotação {i + 1}: o preço não pode ser negativo.")
            precos[i] = None
    validos = [(p, i) for i, p in enumerate(precos) if p is not None]
    if validos:
        r.menor_preco, r.idx_menor = min(validos)

    if e.selecionado is not None:
        if e.selecionado not in (0, 1, 2):
            r.erros.append("Fornecedor selecionado inválido.")
        elif precos[e.selecionado] is None:
            r.erros.append(f"O fornecedor {e.selecionado + 1} foi selecionado, mas não tem preço informado.")
        else:
            r.idx_usado = e.selecionado
    else:
        r.idx_usado = r.idx_menor

    if e.aquisicao_manual_unit is not None:
        if e.aquisicao_manual_unit < ZERO:
            r.erros.append("O valor unitário de aquisição não pode ser negativo.")
        else:
            r.preco_compra_unit = e.aquisicao_manual_unit
            r.aquisicao_manual = True
    elif r.idx_usado is not None:
        r.preco_compra_unit = precos[r.idx_usado]
        if r.preco_compra_unit > r.menor_preco:
            r.avisos.append("O fornecedor escolhido não é o de menor preço.")

    # ---- percentuais (convertidos para fração) ----------------------------
    imp = validar_percentual(e.impostos_pct, "Impostos", r.erros)
    marg = validar_percentual(e.margem_pct, "Margem desejada", r.erros)
    marg_min = validar_percentual(e.margem_minima_pct, "Margem mínima", r.erros)
    if (marg is not None and marg_min is not None and marg_min > marg):
        r.avisos.append("A margem mínima está maior que a margem desejada.")

    # ---- encargos sobre faturamento da composição (somados aos impostos) ----
    if imp is not None and e.encargos_pct:
        if e.encargos_pct < ZERO:
            r.erros.append("Encargos sobre o faturamento não podem ser negativos.")
        else:
            r.encargos_pct = e.encargos_pct
            imp = imp + e.encargos_pct / CEM
            if imp >= UM:
                r.erros.append("Impostos + encargos sobre o faturamento devem somar menos de 100 %.")
                imp = None

    # ---- despesas adicionais (totais do item) -----------------------------
    nomes_desp = dict(DESPESAS)
    for chave, v in e.despesas.items():
        nome = nomes_desp.get(chave, "Despesas da composição")
        if v is None:
            continue
        if v < ZERO:
            r.erros.append(f"{nome} não pode ser negativo.")
            continue
        r.despesas_informadas = True
        r.despesas += v

    if e.preco_manual_unit is not None and e.preco_manual_unit <= ZERO:
        r.erros.append("O preço de venda manual deve ser maior que zero.")

    if qtd is None or r.preco_compra_unit is None:
        return r

    # ---- custos -----------------------------------------------------------
    r.compra_total = arredondar(qtd * r.preco_compra_unit)
    r.custo_total = arredondar(r.compra_total + r.despesas)
    r.custo_unit = arredondar(r.custo_total / qtd)
    if not r.despesas_informadas:
        r.avisos.append("Nenhuma despesa lançada na composição de custos (considerada R$ 0,00).")

    if e.impostos_pct is None:
        r.avisos.append("Informe o percentual de impostos para formar o preço.")
        return r
    if imp is None:
        return r

    # ---- preços de referência ----------------------------------------------
    r.equilibrio_total = _preco_por_margem(r.custo_total, imp, ZERO, "zero", r.erros)
    if r.equilibrio_total is not None:
        r.equilibrio_unit = arredondar(r.equilibrio_total / qtd)

    if marg is not None:
        r.sugerido_total = _preco_por_margem(r.custo_total, imp, marg, "margem desejada", r.erros)
        if r.sugerido_total is not None:
            r.sugerido_unit = arredondar(r.sugerido_total / qtd)
    elif e.margem_pct is None:
        r.avisos.append("Informe a margem desejada para calcular o preço sugerido.")

    if marg_min is not None:
        r.minimo_total = _preco_por_margem(r.custo_total, imp, marg_min, "margem mínima", r.erros)
        if r.minimo_total is not None:
            r.minimo_unit = arredondar(r.minimo_total / qtd)
    elif e.margem_minima_pct is None:
        r.avisos.append("Informe a margem mínima para calcular o preço mínimo de negociação.")

    # ---- venda considerada: manual (se houver) ou sugerida ----------------
    if e.preco_manual_unit is not None and e.preco_manual_unit > ZERO:
        r.preco_manual = True
        r.venda_unit = e.preco_manual_unit
        r.venda_total = arredondar(qtd * e.preco_manual_unit)
    elif r.sugerido_total is not None:
        r.venda_unit = r.sugerido_unit
        r.venda_total = r.sugerido_total

    if r.venda_total is not None:
        r.impostos_valor = arredondar(r.venda_total * imp)
        r.lucro = r.venda_total - r.custo_total - r.impostos_valor
        if r.venda_total > ZERO:
            r.margem_efetiva = arredondar(r.lucro / r.venda_total * CEM)
        if teto is not None:
            r.diferenca_teto_unit = teto - r.venda_unit
            if r.teto_total is not None:
                r.diferenca_teto_total = r.teto_total - r.venda_total
            r.acima_teto = r.venda_unit > teto
    if teto is not None and r.minimo_unit is not None:
        r.minimo_acima_teto = r.minimo_unit > teto

    # ---- alertas ------------------------------------------------------------
    if r.lucro is not None and r.lucro < ZERO:
        r.avisos.insert(0, "ATENÇÃO: o preço de venda considerado gera prejuízo.")
    if r.minimo_acima_teto:
        r.avisos.insert(0, "ATENÇÃO: mesmo o preço mínimo ultrapassa o teto do edital.")
    elif r.acima_teto:
        r.avisos.insert(0, "ATENÇÃO: o preço de venda ultrapassa o teto do edital.")
    return r


# --------------------------------------------------------------------------
# Simulador de lance
# --------------------------------------------------------------------------

NIVEL_VERDE, NIVEL_AMARELO, NIVEL_LARANJA, NIVEL_VERMELHO = "verde", "amarelo", "laranja", "vermelho"


@dataclass
class ResultadoLance:
    total: Optional[Decimal] = None
    impostos: Optional[Decimal] = None
    lucro: Optional[Decimal] = None
    margem: Optional[Decimal] = None
    desconto_teto_pct: Optional[Decimal] = None
    nivel: Optional[str] = None
    mensagem: str = ""
    erros: list = field(default_factory=list)


def simular_lance(lance_unit: Optional[Decimal], quantidade: Optional[Decimal],
                  custo_total: Optional[Decimal], impostos_pct: Optional[Decimal],
                  margem_pct: Optional[Decimal] = None, margem_minima_pct: Optional[Decimal] = None,
                  teto_unit: Optional[Decimal] = None) -> ResultadoLance:
    """Calcula o resultado de um lance unitário durante o pregão."""
    r = ResultadoLance()
    if lance_unit is None:
        r.erros.append("Informe o valor do lance unitário.")
    elif lance_unit <= ZERO:
        r.erros.append("O lance deve ser maior que zero.")
    if quantidade is None or quantidade <= ZERO:
        r.erros.append("Item sem quantidade válida.")
    if custo_total is None:
        r.erros.append("Item sem custo operacional (falta cotação).")
    imp = validar_percentual(impostos_pct, "Impostos", r.erros)
    if impostos_pct is None:
        r.erros.append("Informe o percentual de impostos do item (Formação de preço).")
    marg = validar_percentual(margem_pct, "Margem desejada", r.erros)
    marg_min = validar_percentual(margem_minima_pct, "Margem mínima", r.erros)
    if r.erros:
        return r

    r.total = arredondar(lance_unit * quantidade)
    r.impostos = arredondar(r.total * imp)
    r.lucro = r.total - custo_total - r.impostos
    r.margem = arredondar(r.lucro / r.total * CEM)
    if teto_unit is not None and teto_unit > ZERO:
        r.desconto_teto_pct = arredondar((teto_unit - lance_unit) / teto_unit * CEM)

    if r.lucro < ZERO:
        r.nivel, r.mensagem = NIVEL_VERMELHO, "Prejuízo: o lance não cobre custos e impostos."
    elif marg_min is not None and r.margem < marg_min * CEM:
        r.nivel, r.mensagem = NIVEL_LARANJA, "Margem abaixo da mínima aceitável."
    elif marg is not None and r.margem < marg * CEM:
        r.nivel, r.mensagem = NIVEL_AMARELO, "Margem abaixo da desejada."
    else:
        r.nivel, r.mensagem = NIVEL_VERDE, "Margem satisfatória."
    if teto_unit is not None and lance_unit > teto_unit:
        r.mensagem += " Lance acima do teto do edital!"
    return r


# --------------------------------------------------------------------------
# Resumo da licitação (cards)
# --------------------------------------------------------------------------

@dataclass
class ResumoLicitacao:
    valor_edital: Optional[Decimal] = None
    soma_tetos: Optional[Decimal] = None
    custo_total: Decimal = ZERO
    venda_total: Decimal = ZERO
    lucro_total: Decimal = ZERO
    margem_efetiva: Optional[Decimal] = None
    total_itens: int = 0
    itens_cotados: int = 0
    itens_precificados: int = 0
    itens_acima_teto: list = field(default_factory=list)
    itens_prejuizo: list = field(default_factory=list)
    itens_com_erro: list = field(default_factory=list)
    venda_acima_edital: bool = False


def resumir_licitacao(itens_resultados, valor_global: Optional[Decimal] = None) -> ResumoLicitacao:
    """itens_resultados: lista de (rotulo_item, ResultadoItem)."""
    s = ResumoLicitacao(total_itens=len(itens_resultados))
    tetos = [r.teto_total for _, r in itens_resultados if r.teto_total is not None]
    s.soma_tetos = sum(tetos, ZERO) if tetos else None
    s.valor_edital = valor_global if valor_global is not None else s.soma_tetos
    for rotulo, r in itens_resultados:
        if r.erros:
            s.itens_com_erro.append(rotulo)
        if r.custo_total is not None:
            s.itens_cotados += 1
            s.custo_total += r.custo_total
        if r.venda_total is not None and r.lucro is not None:
            s.itens_precificados += 1
            s.venda_total += r.venda_total
            s.lucro_total += r.lucro
            if r.lucro < ZERO:
                s.itens_prejuizo.append(rotulo)
        if r.acima_teto or r.minimo_acima_teto:
            s.itens_acima_teto.append(rotulo)
    if s.venda_total > ZERO:
        s.margem_efetiva = arredondar(s.lucro_total / s.venda_total * CEM)
    if s.valor_edital is not None and s.venda_total > s.valor_edital:
        s.venda_acima_edital = True
    return s

