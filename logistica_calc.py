"""
logistica_calc.py - Motor de custos de logística e deslocamento (puro, Decimal, sem banco e sem interface).

Um TRAJETO é uma viagem-tipo (origem -> destino) repetida N vezes:
  * N = quantidade de viagens informada; ou
  * contrato continuado: visitas por mês × meses de vigência.

Por viagem:
  km da viagem      = distância rodoviária de ida × (2 se considerar retorno)
  combustível       = km / consumo (km/l) × preço do litro
  desgaste          = km × manutenção por km
  depreciação       = km × depreciação por km
  outros do veículo = km × outros custos por km
  pedágios          = pedágio de ida × (2 se considerar retorno)
  estacionamento    = valor por viagem
  equipe            = horas de deslocamento × profissionais × custo da hora
                      (horas informadas; ou tempo de ida × (2 se retorno) / 60)
  hospedagem        = diárias × profissionais × valor da diária
  alimentação       = dias de trabalho × profissionais × valor por dia
  outros            = valor por viagem
Modal (v6):
  rodoviário próprio : veículo da empresa (combustível, desgaste, pedágios...)
  aéreo              : passagens (ida e volta) × profissionais + locação de veículo + transporte local
  transportadora     : frete cobrado pela transportadora (sem veículo próprio)
Em qualquer modal: seguro de carga e carga/descarga por viagem (em branco = não aplicável, R$ 0,00).
Total = custo por viagem × N.

Regras (nada é inventado):
  * a distância é SEMPRE a rodoviária (API de rotas ou digitada). A distância em linha reta só aparece
    como referência e nunca entra no cálculo;
  * sem distância, consumo, preço do combustível ou número de viagens o trajeto fica PENDENTE;
  * quando há quantidade (diárias, dias, profissionais) sem o respectivo valor, também fica pendente;
  * custos por km do veículo em branco não bloqueiam, mas são listados como "não informados".
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

ZERO = Decimal("0")
CENT = Decimal("0.01")
DOIS = Decimal("2")
SESSENTA = Decimal("60")

FINALIDADES = (
    ("entrega", "Entrega"),
    ("instalacao", "Instalação"),
    ("manutencao_preventiva", "Manutenção preventiva"),
    ("manutencao_corretiva", "Manutenção corretiva"),
    ("visita_tecnica", "Visita técnica"),
    ("outra", "Outro deslocamento"),
)
NOME_FINALIDADE = dict(FINALIDADES)

#: tipo de despesa (chave) sugerido para cada finalidade — o usuário pode trocar no trajeto
TIPO_POR_FINALIDADE = {"entrega": "frete", "instalacao": "instalacao", "manutencao_preventiva": "manutencao",
                       "manutencao_corretiva": "manutencao", "visita_tecnica": "deslocamento",
                       "outra": "deslocamento"}

FONTES = (("manual", "Digitada"), ("google", "Google Maps (Routes API)"), ("ors", "OpenRouteService"))
NOME_FONTE = dict(FONTES)

MODAIS = (("rodoviario", "Rodoviário (veículo próprio)"), ("aereo", "Aéreo (passagens + transporte local)"),
          ("transportadora", "Transportadora / frete contratado"))
NOME_MODAL = dict(MODAIS)

#: partes do custo por viagem (chave, rótulo) — mesma ordem em telas e relatórios
PARTES = (
    ("combustivel", "Combustível"),
    ("desgaste", "Desgaste / manutenção do veículo"),
    ("depreciacao", "Depreciação"),
    ("outros_km", "Outros custos do veículo"),
    ("pedagios", "Pedágios"),
    ("estacionamento", "Estacionamento"),
    ("equipe", "Horas de deslocamento da equipe"),
    ("passagens", "Passagens aéreas"),
    ("locacao_veiculo", "Locação de veículo"),
    ("transporte_local", "Transporte local"),
    ("frete_transportadora", "Frete (transportadora)"),
    ("seguro_carga", "Seguro de carga"),
    ("carga_descarga", "Carga e descarga"),
    ("hospedagem", "Hospedagem"),
    ("alimentacao", "Alimentação"),
    ("outros", "Outros custos"),
)
NOME_PARTE = dict(PARTES)


def q2(v: Optional[Decimal]) -> Optional[Decimal]:
    return None if v is None else Decimal(v).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Veiculo:
    descricao: str = ""
    consumo_km_l: Optional[Decimal] = None
    preco_litro: Optional[Decimal] = None
    manutencao_km: Optional[Decimal] = None
    depreciacao_km: Optional[Decimal] = None
    outros_km: Optional[Decimal] = None


@dataclass
class EntradaTrajeto:
    distancia_ida_km: Optional[Decimal] = None
    tempo_ida_min: Optional[Decimal] = None
    retorno: bool = True
    recorrente: bool = False
    viagens: Optional[Decimal] = None
    visitas_mes: Optional[Decimal] = None
    meses: Optional[Decimal] = None
    veiculo: Optional[Veiculo] = None
    profissionais: Optional[Decimal] = None
    dias_trabalho: Optional[Decimal] = None
    diarias: Optional[Decimal] = None
    valor_diaria: Optional[Decimal] = None
    alimentacao_dia: Optional[Decimal] = None
    pedagio_ida: Optional[Decimal] = None
    estacionamento: Optional[Decimal] = None
    horas_equipe: Optional[Decimal] = None      # por viagem; vazio = calcula pelo tempo de deslocamento
    custo_hora: Optional[Decimal] = None        # custo da hora de um profissional
    outros: Optional[Decimal] = None
    modal: str = "rodoviario"
    passagem_valor: Optional[Decimal] = None    # ida e volta, por profissional
    locacao_veiculo: Optional[Decimal] = None
    transporte_local: Optional[Decimal] = None
    frete_transportadora: Optional[Decimal] = None
    seguro_carga: Optional[Decimal] = None
    carga_descarga: Optional[Decimal] = None


@dataclass
class ResultadoTrajeto:
    km_viagem: Optional[Decimal] = None
    km_total: Optional[Decimal] = None
    litros_viagem: Optional[Decimal] = None
    horas_viagem: Optional[Decimal] = None       # horas de deslocamento da equipe por viagem
    n_viagens: Optional[Decimal] = None
    partes: dict = field(default_factory=dict)  # chave -> R$ por viagem (None = não calculável)
    custo_viagem: Optional[Decimal] = None       # soma das partes calculáveis
    total: Optional[Decimal] = None              # custo por viagem × N (None se pendente)
    total_parcial: Optional[Decimal] = None      # o que já dá para somar, mesmo pendente
    pendencias: list = field(default_factory=list)
    nao_informados: list = field(default_factory=list)
    erros: list = field(default_factory=list)

    @property
    def completo(self) -> bool:
        return not self.pendencias and not self.erros

    def total_parte(self, chave) -> Optional[Decimal]:
        v = self.partes.get(chave)
        return None if v is None or self.n_viagens is None else q2(v * self.n_viagens)


def _neg(nome, v, erros):
    if v is not None and v < 0:
        erros.append(f"{nome} não pode ser negativo.")


def validar(e: EntradaTrajeto) -> list:
    erros = []
    for nome, v in (("A distância", e.distancia_ida_km), ("O tempo de deslocamento", e.tempo_ida_min),
                    ("A quantidade de viagens", e.viagens), ("As visitas por mês", e.visitas_mes),
                    ("Os meses", e.meses), ("Os profissionais", e.profissionais),
                    ("Os dias de trabalho", e.dias_trabalho), ("As diárias", e.diarias),
                    ("O valor da diária", e.valor_diaria), ("A alimentação", e.alimentacao_dia),
                    ("O pedágio", e.pedagio_ida), ("O estacionamento", e.estacionamento),
                    ("As horas da equipe", e.horas_equipe), ("O custo da hora", e.custo_hora),
                    ("Outros custos", e.outros), ("A passagem", e.passagem_valor),
                    ("A locação de veículo", e.locacao_veiculo), ("O transporte local", e.transporte_local),
                    ("O frete da transportadora", e.frete_transportadora), ("O seguro de carga", e.seguro_carga),
                    ("A carga e descarga", e.carga_descarga)):
        _neg(nome, v, erros)
    if e.modal not in NOME_MODAL:
        erros.append("Modal de deslocamento inválido.")
    if e.veiculo is not None:
        v = e.veiculo
        if v.consumo_km_l is not None and v.consumo_km_l <= 0:
            erros.append("O consumo do veículo (km/l) deve ser maior que zero.")
        for nome, x in (("O preço do litro", v.preco_litro), ("A manutenção por km", v.manutencao_km),
                        ("A depreciação por km", v.depreciacao_km), ("Outros custos por km", v.outros_km)):
            _neg(nome, x, erros)
    return erros


def calcular(e: EntradaTrajeto) -> ResultadoTrajeto:
    r = ResultadoTrajeto()
    r.erros = validar(e)
    if r.erros:
        return r
    fator = DOIS if e.retorno else Decimal(1)
    pend, nao = r.pendencias, r.nao_informados

    # número de viagens
    if e.recorrente:
        if e.visitas_mes is None or e.meses is None:
            pend.append("Informe as visitas por mês e os meses de vigência (contrato continuado).")
        else:
            r.n_viagens = e.visitas_mes * e.meses
    elif e.viagens is None:
        pend.append("Informe a quantidade de viagens.")
    else:
        r.n_viagens = e.viagens

    rodoviario = e.modal == "rodoviario"
    # distância (obrigatória só no rodoviário próprio; nos demais é informativa)
    if e.distancia_ida_km is None:
        if rodoviario:
            pend.append("Informe a distância rodoviária de ida (calcule a rota ou digite).")
    else:
        r.km_viagem = e.distancia_ida_km * fator
        if r.n_viagens is not None:
            r.km_total = r.km_viagem * r.n_viagens

    # veículo
    p = r.partes
    v = e.veiculo if rodoviario else None
    if not rodoviario:
        for k in ("combustivel", "desgaste", "depreciacao", "outros_km", "pedagios"):
            p[k] = ZERO
    elif v is None:
        pend.append("Escolha o veículo.")
        for k in ("combustivel", "desgaste", "depreciacao", "outros_km"):
            p[k] = None
    else:
        if v.consumo_km_l is None:
            pend.append(f"Informe o consumo (km/l) do veículo {v.descricao}.".replace("  ", " "))
        if v.preco_litro is None:
            pend.append(f"Informe o preço do litro do combustível do veículo {v.descricao}.".replace("  ", " "))
        if r.km_viagem is not None and v.consumo_km_l:
            r.litros_viagem = r.km_viagem / v.consumo_km_l
        p["combustivel"] = (r.litros_viagem * v.preco_litro
                            if r.litros_viagem is not None and v.preco_litro is not None else None)
        for chave, valor, rot in (("desgaste", v.manutencao_km, "manutenção/desgaste por km"),
                                  ("depreciacao", v.depreciacao_km, "depreciação por km"),
                                  ("outros_km", v.outros_km, "outros custos por km")):
            if valor is None:
                nao.append(f"Veículo sem {rot}.")
                p[chave] = ZERO if r.km_viagem is not None else None
            else:
                p[chave] = r.km_viagem * valor if r.km_viagem is not None else None

    # pedágios e estacionamento
    if not rodoviario:
        pass
    elif e.pedagio_ida is None:
        nao.append("Pedágios não informados (considerados R$ 0,00).")
        p["pedagios"] = ZERO
    else:
        p["pedagios"] = e.pedagio_ida * fator
    p["estacionamento"] = e.estacionamento if e.estacionamento is not None else ZERO

    # equipe
    prof = e.profissionais or ZERO
    if e.horas_equipe is not None:
        r.horas_viagem = e.horas_equipe
    elif e.tempo_ida_min is not None and rodoviario:
        r.horas_viagem = e.tempo_ida_min * fator / SESSENTA
    if prof > 0 and not rodoviario and e.custo_hora is None:
        p["equipe"] = ZERO
        nao.append("Custo das horas de deslocamento da equipe não informado (considerado R$ 0,00).")
    elif prof > 0:
        if r.horas_viagem is None:
            pend.append("Informe as horas de deslocamento da equipe (ou calcule a rota para obter o tempo).")
            p["equipe"] = None
        elif e.custo_hora is None:
            pend.append("Informe o custo da hora dos profissionais.")
            p["equipe"] = None
        else:
            p["equipe"] = r.horas_viagem * prof * e.custo_hora
    else:
        p["equipe"] = ZERO
        if e.custo_hora is not None or e.diarias or e.dias_trabalho:
            pend.append("Informe a quantidade de profissionais.")

    # aéreo, transportadora, seguro e carga/descarga
    p["passagens"] = p["locacao_veiculo"] = p["transporte_local"] = p["frete_transportadora"] = ZERO
    if e.modal == "aereo":
        if prof <= 0:
            pend.append("Informe a quantidade de profissionais que viajam (modal aéreo).")
            p["passagens"] = None
        elif e.passagem_valor is None:
            pend.append("Informe o valor da passagem aérea de ida e volta por profissional.")
            p["passagens"] = None
        else:
            p["passagens"] = e.passagem_valor * prof
        p["locacao_veiculo"] = e.locacao_veiculo or ZERO
        p["transporte_local"] = e.transporte_local or ZERO
        if e.locacao_veiculo is None and e.transporte_local is None:
            nao.append("Locação de veículo e transporte local no destino não informados (considerados R$ 0,00).")
    elif e.modal == "transportadora":
        if e.frete_transportadora is None:
            pend.append("Informe o valor do frete cotado com a transportadora (por viagem).")
            p["frete_transportadora"] = None
        else:
            p["frete_transportadora"] = e.frete_transportadora
    p["seguro_carga"] = e.seguro_carga or ZERO
    p["carga_descarga"] = e.carga_descarga or ZERO

    # hospedagem e alimentação
    diarias = e.diarias or ZERO
    if diarias > 0 and prof > 0:
        if e.valor_diaria is None:
            pend.append("Informe o valor da diária de hospedagem.")
            p["hospedagem"] = None
        else:
            p["hospedagem"] = diarias * prof * e.valor_diaria
    else:
        p["hospedagem"] = ZERO
    dias = e.dias_trabalho or ZERO
    if dias > 0 and prof > 0:
        if e.alimentacao_dia is None:
            pend.append("Informe o valor de alimentação por dia.")
            p["alimentacao"] = None
        else:
            p["alimentacao"] = dias * prof * e.alimentacao_dia
    else:
        p["alimentacao"] = ZERO
    p["outros"] = e.outros if e.outros is not None else ZERO

    conhecidas = [x for x in p.values() if x is not None]
    soma = sum(conhecidas, ZERO)
    r.custo_viagem = q2(soma) if len(conhecidas) == len(p) else None
    n = r.n_viagens if r.n_viagens is not None else Decimal(1)
    r.total_parcial = q2(soma * n)
    if not pend:
        r.total = q2(soma * r.n_viagens)
    for k in p:
        p[k] = q2(p[k])
    return r


def memoria(e: EntradaTrajeto, r: ResultadoTrajeto) -> str:
    """Memória de cálculo resumida (vai para as observações do lançamento e para a IA)."""
    def f(v, casas=2):
        if v is None:
            return "?"
        t = f"{Decimal(v).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP):,.{casas}f}"
        return t.replace(",", "\x00").replace(".", ",").replace("\x00", ".")

    linhas = []
    if e.modal != "rodoviario":
        linhas.append(f"Modal: {NOME_MODAL.get(e.modal, e.modal)}.")
    ida = f"{f(e.distancia_ida_km, 1)} km de ida" + (" + retorno" if e.retorno else " (sem retorno)")
    linhas.append(f"{ida} = {f(r.km_viagem, 1)} km por viagem; {f(r.n_viagens, 0)} viagem(ns)"
                  + (f" ({f(e.visitas_mes, 1)}/mês × {f(e.meses, 0)} meses)" if e.recorrente else "")
                  + f"; {f(r.km_total, 1)} km no total.")
    if e.veiculo is not None and e.modal == "rodoviario":
        linhas.append(f"Veículo {e.veiculo.descricao}: {f(e.veiculo.consumo_km_l)} km/l × "
                      f"R$ {f(e.veiculo.preco_litro)}/l -> {f(r.litros_viagem)} l por viagem.")
    partes = "; ".join(f"{NOME_PARTE[k]} R$ {f(v)}" for k, v in r.partes.items() if v)
    if partes:
        linhas.append(f"Por viagem: {partes}.")
    linhas.append(f"Custo por viagem R$ {f(r.custo_viagem)}; total R$ {f(r.total)}.")
    return "\n".join(linhas)


# ==========================================================================
# Distância em linha reta (SÓ referência visual — nunca usada no custo)
# ==========================================================================

def linha_reta_km(lat1, lon1, lat2, lon2) -> Optional[Decimal]:
    try:
        a1, o1, a2, o2 = (math.radians(float(x)) for x in (lat1, lon1, lat2, lon2))
    except (TypeError, ValueError):
        return None
    h = math.sin((a2 - a1) / 2) ** 2 + math.cos(a1) * math.cos(a2) * math.sin((o2 - o1) / 2) ** 2
    return Decimal(str(round(2 * 6371.0088 * math.asin(math.sqrt(h)), 1)))


# ==========================================================================
# Consolidação da licitação
# ==========================================================================

@dataclass
class ResumoLogistica:
    trajetos: int = 0
    pendentes: int = 0
    viagens: Decimal = ZERO
    km_total: Decimal = ZERO
    total: Decimal = ZERO                       # só trajetos completos
    por_finalidade: dict = field(default_factory=dict)  # finalidade -> R$
    por_parte: dict = field(default_factory=dict)       # parte -> R$
    pendencias: list = field(default_factory=list)


def resumir(lista) -> ResumoLogistica:
    """lista: [(finalidade, rotulo, ResultadoTrajeto)]"""
    s = ResumoLogistica()
    for fin, rotulo, r in lista:
        s.trajetos += 1
        if not r.completo:
            s.pendentes += 1
            for p in (r.erros or r.pendencias):
                s.pendencias.append(f"{rotulo}: {p}")
            continue
        s.viagens += r.n_viagens or ZERO
        s.km_total += r.km_total or ZERO
        s.total += r.total
        s.por_finalidade[fin] = s.por_finalidade.get(fin, ZERO) + r.total
        for k, _ in PARTES:
            v = r.total_parte(k)
            if v:
                s.por_parte[k] = s.por_parte.get(k, ZERO) + v
    return s

