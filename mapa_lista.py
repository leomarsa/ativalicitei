"""
mapa_lista.py - Dados da tela "Licitações" do Mapa de cotação (navegação em páginas).

Sem widgets: monta, para cada licitação cadastrada, uma linha de resumo com progresso das cotações e os
indicadores financeiros calculados pelo motor Python (calculos.resumir_licitacao). Nada aqui grava no banco.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

import cotacoes
import licitacoes
import mapa_cotacao as MC
from calculos import resumir_licitacao

#: status que encerram a licitação (fora do filtro "Em andamento")
ENCERRADOS = ("Perdida", "Desistência", "Cancelada", "Arquivada")
FILTRO_ANDAMENTO = "Em andamento"
FILTRO_TODAS = "Todas"
FILTROS_STATUS = (FILTRO_ANDAMENTO, FILTRO_TODAS) + tuple(licitacoes.STATUS)


@dataclass
class LinhaLicitacao:
    id: int
    numero: str
    orgao: str
    objeto: str
    municipio: str
    abertura: Optional[str]          # AAAA-MM-DD
    status: str
    total_itens: int = 0
    itens_cotados: int = 0
    itens_precificados: int = 0
    valor_edital: Optional[Decimal] = None
    custo_total: Optional[Decimal] = None
    venda_total: Optional[Decimal] = None
    lucro_total: Optional[Decimal] = None
    margem: Optional[Decimal] = None
    alertas: int = 0                 # itens acima do teto, com prejuízo ou cotação vencida

    @property
    def progresso(self) -> float:
        return self.itens_cotados / self.total_itens if self.total_itens else 0.0

    @property
    def encerrada(self) -> bool:
        return self.status in ENCERRADOS

    def dias_para_abertura(self, hoje: date = None) -> Optional[int]:
        if not self.abertura:
            return None
        try:
            return (date.fromisoformat(self.abertura[:10]) - (hoje or date.today())).days
        except ValueError:
            return None

    def texto_busca(self) -> str:
        return " ".join((self.numero, self.orgao, self.objeto, self.municipio, self.status)).lower()


def resumir(lic: dict) -> LinhaLicitacao:
    """Linha de resumo de uma licitação (lic = registro de licitacoes.listar/obter)."""
    itens = cotacoes.listar_itens(lic["id"])
    resultados = {it["id"]: cotacoes.calcular(it) for it in itens}
    s = resumir_licitacao([(it["numero_item"], resultados[it["id"]]) for it in itens], lic.get("valor_maximo_global"))
    p = MC.progresso(itens, resultados)
    return LinhaLicitacao(
        id=lic["id"], numero=lic.get("numero") or "", orgao=lic.get("orgao") or "", objeto=lic.get("objeto") or "",
        municipio=lic.get("municipio") or "", abertura=lic.get("data_abertura"), status=lic.get("status") or "",
        total_itens=len(itens), itens_cotados=p.cotados, itens_precificados=s.itens_precificados,
        valor_edital=s.valor_edital,
        custo_total=s.custo_total if s.itens_cotados else None,
        venda_total=s.venda_total if s.itens_precificados else None,
        lucro_total=s.lucro_total if s.itens_precificados else None,
        margem=s.margem_efetiva if s.itens_precificados else None,
        alertas=len(set(s.itens_acima_teto) | set(s.itens_prejuizo) | set(p.vencidas)))


def listar(busca: str = "", status: str = FILTRO_ANDAMENTO, ids: Iterable[int] = None) -> list:
    """Linhas da tela de licitações, já filtradas. ids (atalhos do Dashboard) restringe às licitações indicadas."""
    restringir = set(ids) if ids is not None else None
    busca = (busca or "").strip().lower()
    linhas = []
    for lic in licitacoes.listar():
        if restringir is not None and lic["id"] not in restringir:
            continue
        st = lic.get("status") or ""
        if status == FILTRO_ANDAMENTO and st in ENCERRADOS and restringir is None:
            continue
        if status not in (FILTRO_ANDAMENTO, FILTRO_TODAS) and st != status:
            continue
        linha = resumir(lic)
        if busca and busca not in linha.texto_busca():
            continue
        linhas.append(linha)
    return linhas


def totais(linhas) -> dict:
    """Totais exibidos no rodapé da tela de licitações."""
    return {"licitacoes": len(linhas),
            "itens": sum(x.total_itens for x in linhas),
            "cotados": sum(x.itens_cotados for x in linhas),
            "edital": sum((x.valor_edital for x in linhas if x.valor_edital is not None), Decimal("0")),
            "abertas_7d": sum(1 for x in linhas if (d := x.dias_para_abertura()) is not None and 0 <= d <= 7)}
