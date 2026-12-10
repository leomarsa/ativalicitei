"""
despesas_calc.py - Motor da composição de custos por tipos de despesa (puro, sem banco e sem interface).

Tudo em Decimal. Percentuais em pontos percentuais (15 = 15 %).

Situações de um lançamento:
  informada      -> tem valor/percentual e entra no custo
  zero           -> zero confirmado (conta como informada, valor R$ 0,00)
  nao_aplicavel  -> a despesa não se aplica (não entra no custo, mas não é pendência)
  pendente       -> a despesa existe, mas o valor ainda não foi informado (bloqueia a recomendação)

Modalidades de cálculo:
  fixo            valor em R$ (total do escopo; rateado se o escopo tiver vários itens)
  unitario        valor × quantidade de cada item
  pct_aquisicao   % × custo de aquisição de cada item
  pct_faturamento % sobre o faturamento: entra no DENOMINADOR do preço (como impostos/comissões),
                  nunca como valor fixo — assim a margem continua sendo sobre a receita, não markup
  mensal          valor mensal × meses de vigência (total do escopo; rateado)
  provisao        provisão financeira: taxa % ao mês × meses × base (aquisição ou valor de referência)
                  de cada item; sem taxa, usa o valor em R$ informado (rateado)
  personalizado   valor em R$ calculado pelo usuário (memória de cálculo nas observações; rateado)

Despesas de lote ou da licitação inteira são rateadas UMA única vez entre os itens do escopo (por custo
de aquisição, quantidade, valor de referência ou percentuais manuais). A soma rateada é sempre igual ao
total lançado: a diferença de arredondamento vai para o último item.

Garantias financeiras recuperáveis (caução em dinheiro, depósito devolvido no fim do contrato) não são
custo: ficam separadas como capital imobilizado. O prêmio de seguro-garantia ou a tarifa de fiança são
custos efetivos e entram normalmente.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

ZERO = Decimal("0")
CEM = Decimal("100")
CENT = Decimal("0.01")

CATEGORIAS = (
    ("participacao", "Participação"),
    ("aquisicao", "Aquisição"),
    ("operacional", "Operacional"),
    ("administrativa", "Administrativa"),
    ("tributaria", "Tributária"),
    ("financeira", "Financeira"),
)
NOME_CATEGORIA = dict(CATEGORIAS)

MODALIDADES = (
    ("fixo", "Valor fixo em reais"),
    ("unitario", "Valor unitário × quantidade"),
    ("pct_aquisicao", "Percentual sobre o custo de aquisição"),
    ("pct_faturamento", "Percentual sobre o faturamento"),
    ("mensal", "Valor mensal × vigência contratual"),
    ("provisao", "Provisão financeira"),
    ("personalizado", "Valor personalizado"),
)
NOME_MODALIDADE = dict(MODALIDADES)

BASES = (
    ("valor_total", "Valor total informado"),
    ("quantidade", "Quantidade do item"),
    ("aquisicao", "Custo de aquisição"),
    ("faturamento", "Faturamento (preço de venda)"),
    ("vigencia", "Meses de vigência"),
    ("referencia", "Valor de referência (teto)"),
)
NOME_BASE = dict(BASES)
BASE_PADRAO = {"fixo": "valor_total", "unitario": "quantidade", "pct_aquisicao": "aquisicao",
               "pct_faturamento": "faturamento", "mensal": "vigencia", "provisao": "aquisicao",
               "personalizado": "valor_total"}

APLICACOES = (("item", "Por item"), ("lote", "Por lote"), ("licitacao", "Licitação inteira"))
NOME_APLICACAO = dict(APLICACOES)

SITUACOES = (
    ("informada", "Informada"),
    ("zero", "Zero confirmado"),
    ("nao_aplicavel", "Não aplicável"),
    ("pendente", "Não informada (pendente)"),
)
NOME_SITUACAO = dict(SITUACOES)

RATEIOS = (
    ("aquisicao", "Proporcional ao custo de aquisição"),
    ("quantidade", "Proporcional à quantidade"),
    ("referencia", "Proporcional ao valor de referência"),
    ("manual", "Distribuição manual (%)"),
)
NOME_RATEIO = dict(RATEIOS)

#: modalidades que produzem um valor TOTAL para o escopo (precisam de rateio quando há vários itens)
MODALIDADES_COM_RATEIO = ("fixo", "mensal", "personalizado")


def _q(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def _fmt(v: Optional[Decimal]) -> str:
    if v is None:
        return "—"
    t = f"{_q(Decimal(v)):,.2f}"
    return "R$ " + t.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _pct(v: Optional[Decimal]) -> str:
    if v is None:
        return "—"
    t = f"{_q(Decimal(v)):,.2f}"
    return t.replace(",", "\x00").replace(".", ",").replace("\x00", ".") + " %"


# ==========================================================================
# Estruturas
# ==========================================================================

@dataclass
class TipoDespesa:
    id: int
    codigo: str
    descricao: str
    categoria: str
    modalidade: str
    base_calculo: str = ""
    valor_padrao: Optional[Decimal] = None
    aplicacao: str = "item"
    observacoes: str = ""
    ativo: bool = True
    essencial: bool = False
    chave: str = ""            # identificador interno dos tipos iniciais (ex.: "comissao")


@dataclass
class Lancamento:
    id: int
    tipo: TipoDespesa
    escopo: str                         # item | lote | licitacao
    item_id: Optional[int] = None
    lote: str = ""
    situacao: str = "informada"
    modalidade: str = "fixo"
    base_calculo: str = ""
    valor: Optional[Decimal] = None     # R$ (fixo, unitário, mensal, personalizado, provisão sem taxa)
    percentual: Optional[Decimal] = None
    meses: Optional[Decimal] = None
    rateio: str = "aquisicao"
    rateio_manual: dict = field(default_factory=dict)   # {item_id: percentual}
    recuperavel: bool = False
    descricao: str = ""
    trajeto_id: Optional[int] = None    # gerado pela Logística (editado só por lá)


@dataclass
class BaseItem:
    id: int
    numero: str
    lote: str = ""
    quantidade: Optional[Decimal] = None
    aquisicao_total: Optional[Decimal] = None   # da cotação escolhida (ou valor manual)
    teto_total: Optional[Decimal] = None
    impostos_pct: Optional[Decimal] = None      # da precificação do item


@dataclass
class LinhaComposicao:
    lancamento_id: Optional[int]
    tipo_id: Optional[int]
    tipo: str
    categoria: str
    origem: str                         # "Item", "Lote 1", "Licitação", "Automático"
    modalidade: str
    situacao: str
    valor: Optional[Decimal] = None     # R$ atribuído ao item (None = sem valor)
    pct_faturamento: Optional[Decimal] = None
    recuperavel: bool = False
    automatico: bool = False            # linha informativa (aquisição/impostos/premissas): não soma
    memoria: str = ""


@dataclass
class ComposicaoItem:
    item_id: int
    numero: str
    linhas: list = field(default_factory=list)
    despesas_total: Decimal = ZERO          # custos efetivos em R$ (sem recuperáveis)
    informadas: bool = False                # há ao menos um lançamento informado/zero/não aplicável
    por_categoria: dict = field(default_factory=dict)   # categoria -> R$
    pct_impostos: Decimal = ZERO            # % sobre faturamento de categoria tributária
    pct_encargos: Decimal = ZERO            # demais % sobre faturamento (comissões, taxas...)
    recuperaveis: Decimal = ZERO
    pendencias: list = field(default_factory=list)
    essenciais_ausentes: list = field(default_factory=list)
    nao_lancados: list = field(default_factory=list)
    avisos: list = field(default_factory=list)          # (nivel, texto)

    @property
    def pct_faturamento(self) -> Decimal:
        return self.pct_impostos + self.pct_encargos

    def resumo_dict(self) -> dict:
        return {"despesas_total": self.despesas_total, "por_categoria": dict(self.por_categoria),
                "pct_impostos_lancados": self.pct_impostos, "pct_encargos_lancados": self.pct_encargos,
                "garantias_recuperaveis": self.recuperaveis}


@dataclass
class ResumoLancamento:
    total: Optional[Decimal] = None     # total calculado em R$ (None para % sobre faturamento)
    alocado: Decimal = ZERO
    itens: list = field(default_factory=list)
    erros: list = field(default_factory=list)


@dataclass
class ResultadoComposicao:
    itens: dict = field(default_factory=dict)          # item_id -> ComposicaoItem
    lancamentos: dict = field(default_factory=dict)    # lancamento_id -> ResumoLancamento
    erros: list = field(default_factory=list)
    avisos: list = field(default_factory=list)         # (nivel, texto) gerais

    def totais_por_categoria(self) -> dict:
        tot = {}
        for c in self.itens.values():
            for k, v in c.por_categoria.items():
                tot[k] = tot.get(k, ZERO) + v
        return tot


# ==========================================================================
# Validação de um lançamento (usada pela tela e pelo motor)
# ==========================================================================

def validar_lancamento(l: Lancamento) -> list:
    erros = []
    if l.escopo not in ("item", "lote", "licitacao"):
        erros.append("Escopo inválido.")
    if l.escopo == "item" and not l.item_id:
        erros.append("Escolha o item.")
    if l.escopo == "lote" and not (l.lote or "").strip():
        erros.append("Informe o lote.")
    if l.situacao not in NOME_SITUACAO:
        erros.append("Situação inválida.")
    if l.modalidade not in NOME_MODALIDADE:
        erros.append("Modalidade de cálculo inválida.")
    for nome, v in (("Valor", l.valor), ("Percentual", l.percentual), ("Meses", l.meses)):
        if v is not None and v < ZERO:
            erros.append(f"{nome} não pode ser negativo.")
    if l.percentual is not None and l.percentual >= CEM:
        erros.append("O percentual deve ser menor que 100 %.")
    if l.situacao != "informada":
        return erros
    m = l.modalidade
    if m in ("fixo", "unitario", "personalizado") and l.valor is None:
        erros.append("Informe o valor em R$ (ou marque zero confirmado / não aplicável / pendente).")
    if m in ("pct_aquisicao", "pct_faturamento") and l.percentual is None:
        erros.append("Informe o percentual.")
    if m == "mensal":
        if l.valor is None:
            erros.append("Informe o valor mensal.")
        if l.meses is None or l.meses <= ZERO:
            erros.append("Informe os meses de vigência (maior que zero).")
    if m == "provisao":
        if l.percentual is None and l.valor is None:
            erros.append("Informe a taxa mensal (%) ou o valor da provisão em R$.")
        if l.percentual is not None and (l.meses is None or l.meses <= ZERO):
            erros.append("Informe o prazo em meses da provisão.")
    if m == "pct_faturamento" and l.recuperavel:
        erros.append("Percentual sobre faturamento não pode ser garantia recuperável.")
    if (l.escopo != "item" and m in MODALIDADES_COM_RATEIO + ("provisao",) and l.rateio == "manual"):
        soma = sum((Decimal(str(v)) for v in l.rateio_manual.values() if v is not None), ZERO)
        if soma != CEM:
            erros.append(f"A distribuição manual precisa somar 100 % (soma atual: {_pct(soma)}).")
    if l.rateio not in NOME_RATEIO:
        erros.append("Critério de rateio inválido.")
    return erros


def rateio_manual_de_texto(texto: str) -> dict:
    if not texto:
        return {}
    try:
        bruto = json.loads(texto)
    except ValueError:
        return {}
    return {int(k): Decimal(str(v)) for k, v in bruto.items() if v not in (None, "")}


def rateio_manual_para_texto(d: dict) -> str:
    return json.dumps({str(k): str(v) for k, v in d.items() if v is not None}) if d else ""


# ==========================================================================
# Rateio
# ==========================================================================

def ratear(total: Decimal, alvos: list, criterio: str, manual: Optional[dict] = None):
    """Distribui 'total' entre os itens. Devolve ({item_id: valor}, erro|None). Soma exata = total."""
    if len(alvos) == 1:
        return {alvos[0].id: _q(total)}, None
    if criterio == "manual":
        pesos = [(manual or {}).get(a.id) for a in alvos]
        nome = "percentual manual"
    elif criterio == "quantidade":
        pesos, nome = [a.quantidade for a in alvos], "quantidade"
    elif criterio == "referencia":
        pesos, nome = [a.teto_total for a in alvos], "valor de referência"
    else:
        pesos, nome = [a.aquisicao_total for a in alvos], "custo de aquisição"
    faltam = [a.numero for a, p in zip(alvos, pesos) if p is None]
    if faltam:
        return {}, f"rateio por {nome} sem dado nos itens {', '.join(faltam)}"
    soma = sum(pesos, ZERO)
    if soma <= ZERO:
        return {}, f"rateio por {nome}: soma dos pesos igual a zero"
    out, acumulado = {}, ZERO
    total = _q(total)
    for a, p in zip(alvos[:-1], pesos[:-1]):
        v = _q(total * p / soma)
        out[a.id] = v
        acumulado += v
    out[alvos[-1].id] = total - acumulado
    return out, None


# ==========================================================================
# Composição
# ==========================================================================

def _alvos(l: Lancamento, itens: list):
    if l.escopo == "item":
        return [i for i in itens if i.id == l.item_id]
    if l.escopo == "lote":
        return [i for i in itens if (i.lote or "").strip() == (l.lote or "").strip()]
    return list(itens)


def _origem(l: Lancamento) -> str:
    return {"item": "Item", "lote": f"Lote {l.lote}", "licitacao": "Licitação"}.get(l.escopo, l.escopo)


def compor(itens: list, lancamentos: list, tipos: list, premissas: Optional[dict] = None) -> ResultadoComposicao:
    """
    itens: [BaseItem]; lancamentos: [Lancamento]; tipos: [TipoDespesa] (todos, ativos e inativos);
    premissas: {"contingencia_pct": Decimal|None, "comissao_pct": Decimal|None} da licitação.
    """
    premissas = premissas or {}
    res = ResultadoComposicao()
    comp = {i.id: ComposicaoItem(item_id=i.id, numero=i.numero) for i in itens}
    res.itens = comp
    cobertura = {i.id: {} for i in itens}       # item_id -> {tipo_id: [(origem, lancamento)]}

    for l in lancamentos:
        resumo = ResumoLancamento()
        res.lancamentos[l.id] = resumo
        nome = l.tipo.descricao + (f" — {l.descricao}" if l.descricao else "")
        erros = validar_lancamento(l)
        alvos = _alvos(l, itens)
        if not alvos:
            erros.append("nenhum item no escopo" + (f" (lote {l.lote})" if l.escopo == "lote" else ""))
        if erros:
            resumo.erros = erros
            res.erros.append(f"{nome} ({_origem(l)}): " + "; ".join(erros))
            for a in alvos:
                comp[a.id].pendencias.append(f"Despesa com erro: {nome}")
            continue
        resumo.itens = [a.numero for a in alvos]
        for a in alvos:
            cobertura[a.id].setdefault(l.tipo.id, []).append((_origem(l), l))
        base = dict(lancamento_id=l.id, tipo_id=l.tipo.id, tipo=nome, categoria=l.tipo.categoria,
                    origem=_origem(l), modalidade=l.modalidade, situacao=l.situacao, recuperavel=l.recuperavel)

        if l.situacao in ("nao_aplicavel", "pendente", "zero"):
            for a in alvos:
                c = comp[a.id]
                linha = LinhaComposicao(**base, valor=ZERO if l.situacao == "zero" else None,
                                        memoria=NOME_SITUACAO[l.situacao])
                c.linhas.append(linha)
                if l.situacao == "pendente":
                    c.pendencias.append(f"{nome}: valor não informado")
                else:
                    c.informadas = True
            resumo.total = ZERO if l.situacao == "zero" else None
            continue

        # ---- informada -------------------------------------------------------
        m = l.modalidade
        valores = {}             # item_id -> (valor R$, memória)
        pcts = {}                # item_id -> % sobre faturamento
        if m == "pct_faturamento":
            for a in alvos:
                pcts[a.id] = l.percentual
        elif m == "unitario":
            for a in alvos:
                if a.quantidade is None:
                    comp[a.id].pendencias.append(f"{nome}: item sem quantidade")
                    continue
                valores[a.id] = (_q(l.valor * a.quantidade), f"{_fmt(l.valor)} × {a.quantidade}")
        elif m == "pct_aquisicao":
            for a in alvos:
                if a.aquisicao_total is None:
                    comp[a.id].pendencias.append(f"{nome}: sem custo de aquisição para aplicar o percentual")
                    continue
                valores[a.id] = (_q(a.aquisicao_total * l.percentual / CEM),
                                 f"{_pct(l.percentual)} × aquisição {_fmt(a.aquisicao_total)}")
        elif m == "provisao" and l.percentual is not None:
            usa_ref = l.base_calculo == "referencia"
            for a in alvos:
                b = a.teto_total if usa_ref else a.aquisicao_total
                if b is None:
                    comp[a.id].pendencias.append(f"{nome}: sem {'valor de referência' if usa_ref else 'custo de aquisição'} "
                                                 "para calcular a provisão")
                    continue
                valores[a.id] = (_q(b * l.percentual / CEM * l.meses),
                                 f"{_pct(l.percentual)} a.m. × {l.meses} meses × {_fmt(b)}")
        else:
            total = l.valor * l.meses if m == "mensal" else l.valor
            memo = f"{_fmt(l.valor)} × {l.meses} meses" if m == "mensal" else NOME_MODALIDADE[m]
            resumo.total = _q(total)
            partes, erro = ratear(total, alvos, l.rateio, l.rateio_manual)
            if erro:
                resumo.erros.append(erro)
                res.erros.append(f"{nome} ({_origem(l)}): {erro}")
                for a in alvos:
                    comp[a.id].pendencias.append(f"{nome}: {erro}")
                continue
            for a in alvos:
                extra = "" if len(alvos) == 1 else f" — rateio ({NOME_RATEIO[l.rateio].lower()}) de {_fmt(total)}"
                valores[a.id] = (partes[a.id], memo + extra)

        for a in alvos:
            c = comp[a.id]
            if a.id in pcts:
                c.linhas.append(LinhaComposicao(**base, pct_faturamento=pcts[a.id],
                                                memoria=f"{_pct(pcts[a.id])} sobre o faturamento (no denominador do preço)"))
                if l.tipo.categoria == "tributaria":
                    c.pct_impostos += pcts[a.id]
                else:
                    c.pct_encargos += pcts[a.id]
                c.informadas = True
            elif a.id in valores:
                v, memo = valores[a.id]
                c.linhas.append(LinhaComposicao(**base, valor=v, memoria=memo))
                c.informadas = True
                resumo.alocado += v
                if l.recuperavel:
                    c.recuperaveis += v
                else:
                    c.despesas_total += v
                    c.por_categoria[l.tipo.categoria] = c.por_categoria.get(l.tipo.categoria, ZERO) + v
        if resumo.total is None and valores:
            resumo.total = resumo.alocado

    _automaticos_e_controles(itens, comp, cobertura, tipos, premissas)
    return res


def _automaticos_e_controles(itens, comp, cobertura, tipos, premissas):
    por_chave = {t.chave: t for t in tipos if t.chave}
    cont = premissas.get("contingencia_pct")
    comis = premissas.get("comissao_pct")
    for i in itens:
        c = comp[i.id]
        cob = cobertura[i.id]
        # ---- linhas automáticas (informativas, não somam) -------------------
        auto = []
        if i.aquisicao_total is not None:
            auto.append(("aquisicao", "Aquisição (cotação selecionada)", "aquisicao", i.aquisicao_total, None))
        if i.impostos_pct is not None:
            auto.append(("impostos", "Impostos (aba Precificação)", "tributaria", None, i.impostos_pct))
        if comis is not None:
            auto.append(("comissao", "Comissão (Premissas da análise)", "participacao", None, comis))
        if cont is not None:
            auto.append(("reserva", "Reserva de contingência (Premissas)", "administrativa", None, None))
        for chave, nome, cat, valor, pct in reversed(auto):
            t = por_chave.get(chave)
            memo = ("Calculado pelo sistema (não soma de novo)" if chave != "reserva" else
                    f"{_pct(cont)} sobre aquisição + despesas, aplicada pela análise (não soma de novo)")
            c.linhas.insert(0, LinhaComposicao(None, t.id if t else None, nome, cat, "Automático",
                                               "pct_faturamento" if pct is not None else "fixo", "informada",
                                               valor=valor, pct_faturamento=pct, automatico=True, memoria=memo))
        cobertos_auto = {por_chave[k].id for k, *_ in auto if k in por_chave}

        # ---- duplicidades ---------------------------------------------------
        for tipo_id, lista in cob.items():
            origens = {o for o, _ in lista}
            nome = lista[0][1].tipo.descricao
            if len(origens) > 1:
                c.avisos.append(("moderado", f"Possível duplicidade: {nome} lançado em {' e '.join(sorted(origens))}."))
            vistos = {}
            for o, l in lista:
                chave = (o, l.descricao, l.modalidade, l.valor, l.percentual, l.meses, l.situacao)
                if chave in vistos and l.situacao == "informada":
                    c.avisos.append(("alto", f"Lançamento repetido: {nome} ({o}) com os mesmos valores."))
                vistos[chave] = True
        lanc_por_chave = {}
        for lista in cob.values():
            for _, l in lista:
                if l.situacao == "informada" and l.tipo.chave:
                    lanc_por_chave.setdefault(l.tipo.chave, l)
        if "aquisicao" in lanc_por_chave and i.aquisicao_total is not None:
            c.avisos.append(("moderado", "Há lançamento de 'Aquisição de mercadorias' além da cotação: confirme "
                                      "que não repete o custo do produto."))
        if c.pct_impostos > ZERO and (i.impostos_pct or ZERO) > ZERO:
            c.avisos.append(("alto", "Impostos lançados na composição E na aba Precificação: possível dupla "
                                     "contagem de tributos."))
        if "comissao" in lanc_por_chave and (comis or ZERO) > ZERO:
            c.avisos.append(("alto", "Comissão lançada na composição E nas Premissas: possível dupla contagem."))
        if "reserva" in lanc_por_chave and (cont or ZERO) > ZERO:
            c.avisos.append(("alto", "Reserva para imprevistos lançada na composição E nas Premissas: "
                                     "possível dupla contagem."))
        if (i.aquisicao_total and i.aquisicao_total > ZERO
                and c.despesas_total > i.aquisicao_total * Decimal("0.5")):
            c.avisos.append(("moderado", f"Despesas adicionais ({_fmt(c.despesas_total)}) acima de 50 % do custo "
                                      f"de aquisição: verifique se há custo excessivo."))

        # ---- cobertura: essenciais e não lançados --------------------------
        for t in tipos:
            if not t.ativo:
                continue
            coberto = t.id in cob or t.id in cobertos_auto
            if coberto:
                continue
            if t.essencial:
                c.essenciais_ausentes.append(t.descricao)
            else:
                c.nao_lancados.append(t.descricao)
        if c.essenciais_ausentes:
            c.pendencias.append("Despesas essenciais não lançadas: " + ", ".join(c.essenciais_ausentes)
                                + " (lance como zero ou não aplicável quando for o caso)")
        c.despesas_total = _q(c.despesas_total)

