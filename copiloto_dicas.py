"""
copiloto_dicas.py - Sugestões proativas do Copiloto: verificações LOCAIS e determinísticas (sem IA).

Cada dica tem uma chave estável (para não repetir a mesma dica a cada clique), um nível e, quando houver, a ação
interna sugerida (sempre uma ação da lista permitida em copiloto_acoes).
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional

import copiloto_contexto as CC
import mapa_cotacao as MC
from calculos import fmt_moeda, fmt_pct

NIVEIS = ("info", "atencao", "alerta")


@dataclass
class Dica:
    chave: str
    nivel: str
    texto: str
    acao: str = ""      # id em copiloto_acoes.ACOES

    @property
    def peso(self) -> int:
        return NIVEIS.index(self.nivel) if self.nivel in NIVEIS else 0


def _dias_limite_edital(ctx: CC.Contexto, hoje: date) -> Optional[int]:
    if ctx.radar and ctx.radar.get("data_encerramento"):
        return CC.dias_para(ctx.radar["data_encerramento"], hoje)
    if ctx.licitacao and ctx.licitacao.get("data_abertura"):
        return CC.dias_para(ctx.licitacao["data_abertura"], hoje)
    return None


def verificar(ctx: CC.Contexto, hoje: date = None, dias_alerta_edital: int = 3) -> list:
    """Lista de dicas, da mais grave para a mais leve."""
    hoje = hoje or date.today()
    dicas = []
    d = _dias_limite_edital(ctx, hoje)
    if d is not None and 0 <= d <= dias_alerta_edital:
        quando = "hoje" if d == 0 else ("amanhã" if d == 1 else f"em {d} dias")
        dicas.append(Dica("edital_prazo", "alerta", f"O prazo do edital termina {quando}. Priorize as cotações "
                                                    "pendentes e a conferência dos documentos."))
    it, r = ctx.item, ctx.resultado
    if it is not None:
        num = it["numero_item"]
        cots = [c for c in it.get("cotacoes") or [] if c.get("preco_unit") is not None]
        if not cots and (r is None or r.preco_compra_unit is None):
            dicas.append(Dica(f"sem_cotacao:{it['id']}", "atencao", f"Item {num} sem cotação. Informe as cotações e "
                              "confirme frete, garantia e instalação.", "preparar_pedido"))
        elif len(cots) == 1:
            dicas.append(Dica(f"uma_cotacao:{it['id']}", "info", f"Item {num} tem só 1 cotação. Uma segunda proposta "
                              "ajuda a negociar e a comprovar o preço.", "buscar_fornecedores"))
        for c in cots:
            nome = c.get("fornecedor_nome") or f"Fornecedor {c['posicao']}"
            if not (c.get("garantia") or "").strip():
                dicas.append(Dica(f"garantia:{it['id']}:{c['posicao']}", "info",
                                  f"{nome}: garantia não informada no item {num}.", "perguntas_comerciais"))
            if (c.get("conformidade") or "") != "sim":
                txt = ("não atende" if c.get("conformidade") == "nao" else
                       "atende parcialmente" if c.get("conformidade") == "parcial" else "não confirmou")
                dicas.append(Dica(f"especificacao:{it['id']}:{c['posicao']}",
                                  "alerta" if c.get("conformidade") == "nao" else "atencao",
                                  f"{nome} {txt} a especificação técnica do edital (item {num}). Peça catálogo ou "
                                  "ficha técnica que comprove.", "perguntas_comerciais"))
            if MC.cotacao_vencida(c, hoje):
                dicas.append(Dica(f"vencida:{it['id']}:{c['posicao']}", "atencao",
                                  f"Cotação de {nome} vencida (item {num}). Peça a revalidação do preço."))
            prazo_ed = CC.dias_prazo((ctx.licitacao or {}).get("prazo_entrega_dias"))
            prazo_f = CC.dias_prazo(c.get("prazo_entrega"))
            if prazo_ed is not None and prazo_f is not None and prazo_f > prazo_ed:
                dicas.append(Dica(f"prazo:{it['id']}:{c['posicao']}", "alerta",
                                  f"Prazo de entrega de {nome} ({prazo_f} dias) maior que o do edital "
                                  f"({prazo_ed} dias) no item {num}."))
        comp = it.get("composicao")
        frete_ok = any((c.get("frete_incluso") or "") == "sim" for c in cots)
        if cots and comp is not None:
            ausentes = [a.lower() for a in (getattr(comp, "essenciais_ausentes", []) or [])]
            sem_frete = any("frete" in a or "transporte" in a for a in ausentes) and not frete_ok
            sem_inst = any("instala" in a for a in ausentes)
            if sem_frete or sem_inst:
                quais = ("Frete e instalação não calculados" if sem_frete and sem_inst else
                         "Frete não calculado" if sem_frete else "Instalação não calculada")
                dicas.append(Dica(f"frete_inst:{it['id']}", "atencao", f"{quais} para o item {num}. Lance em "
                                  "Composição de custos ou Logística.", "informacoes_faltantes"))
            for nivel, texto in getattr(comp, "avisos", []) or []:
                if "duplic" in texto.lower():
                    dicas.append(Dica(f"duplicado:{it['id']}:{hash(texto) & 0xffff}", "atencao",
                                      f"Possível custo duplicado no item {num}: {texto}"))
        if r is not None and r.margem_efetiva is not None:
            minima = (it.get("preco") or {}).get("margem_minima_pct")
            ref = ctx.premissas.margem_minima_referencia if ctx.premissas else None
            limite = minima if minima is not None else ref
            if limite is not None and r.margem_efetiva < limite:
                dicas.append(Dica(f"margem:{it['id']}", "alerta",
                                  f"Margem do item {num} ({fmt_pct(r.margem_efetiva)}) abaixo da mínima "
                                  f"({fmt_pct(limite)}).", "analise_financeira"))
        lance = it.get("lance_unit")
        u = ctx.unidade
        equil = getattr(u, "equilibrio_unit", None) if u is not None else (r.equilibrio_unit if r else None)
        if lance is not None and equil is not None and lance < equil:
            dicas.append(Dica(f"lance:{it['id']}", "alerta", f"Lance de {fmt_moeda(lance)} no item {num} fica abaixo do "
                              f"ponto de equilíbrio ({fmt_moeda(equil)}): potencialmente deficitário.",
                              "analise_financeira"))
    dicas.sort(key=lambda x: -x.peso)
    # sem repetição de chave
    vistos, saida = set(), []
    for x in dicas:
        if x.chave not in vistos:
            vistos.add(x.chave)
            saida.append(x)
    return saida


_CACHE_BACKUP = {"quando": 0.0, "dicas": []}


def dicas_backup(agora_mono: float = None, validade_s: float = 600) -> list:
    """v3.5: aviso de backup desatualizado ou com falha (Central de Backup), se ligado em Backup › Agendamento.
    Consulta local (sem rede), guardada por 10 minutos para não pesar a troca de telas."""
    import time as _t
    agora_mono = _t.monotonic() if agora_mono is None else agora_mono
    if _CACHE_BACKUP["quando"] and agora_mono - _CACHE_BACKUP["quando"] < validade_s:
        return list(_CACHE_BACKUP["dicas"])
    dicas = []
    try:
        import backup_dados as BD
        import backup_manager as BM
        if BD.ligado("notificar_copiloto"):
            s = BM.situacao()
            if s["estado"] in ("Sem backup", "Desatualizado"):
                dicas.append(Dica("backup_desatualizado", "atencao",
                                  "Seus dados estão sem backup recente. Abra Configurações › Backup e Restauração e "
                                  "faça um backup agora."))
            elif s["estado"] in ("Falha no último backup", "Falha na integridade"):
                dicas.append(Dica("backup_falha", "alerta", f"Backup: {s['estado'].lower()}. Confira a Central de "
                                                            "Backup e Restauração."))
            if not s["destino_ok"]:
                dicas.append(Dica("backup_destino", "alerta", f"Destino dos backups indisponível: "
                                                              f"{s['destino_msg']}"))
    except Exception:  # noqa: BLE001 - dica é auxiliar
        dicas = []
    _CACHE_BACKUP.update(quando=agora_mono, dicas=dicas)
    return list(dicas)


def invalidar_backup() -> None:
    _CACHE_BACKUP["quando"] = 0.0


class Agendador:
    """Controla a frequência das dicas automáticas e evita repetir a mesma dica."""

    def __init__(self, intervalo_s: int):
        self.intervalo_s = intervalo_s
        self.ultima = None
        self.mostradas = set()

    def proxima(self, dicas: list, agora: float) -> Optional[Dica]:
        if self.ultima is not None and agora - self.ultima < self.intervalo_s:
            return None
        for d in dicas:
            if d.chave not in self.mostradas:
                self.mostradas.add(d.chave)
                self.ultima = agora
                return d
        return None
