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
    if ctx.prazo_encerrado:
        return [Dica("edital_encerrado", "alerta", "O prazo de propostas encerrou. Não precisa mais fazer cotação para este edital.")]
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


# ---------------------------------------------------------------- dicas de cada tela (v3.4+)
#: (módulo, etapa) -> dicas curtas da tela, mostradas ao abrir a tela (em rodízio a cada visita).
#: Etapa "" vale para o módulo inteiro. Só orientação de uso: nenhum dado é lido nem alterado.
DICAS_TELA = {
    ("dashboard", ""): (
        "Dashboard: comece pelos Próximos prazos e pelos alertas do sino; eles mostram o que vence primeiro.",
        "Use \"Buscar e copiar licitação\" para trazer um edital do Radar já com os itens, sem digitar nada.",
        "O Lucro projetado só aparece quando os itens têm custos completos. Itens incompletos ficam de fora do cálculo.",
    ),
    ("radar", "busca"): (
        "Radar Licitei: filtre por estado, cidade e palavra-chave. Buscas recentes vêm do cache local, por isso repetem mais rápido.",
        "Selecione um resultado e abra os detalhes para ver itens e documentos do edital antes de importar.",
    ),
    ("radar", "edital"): (
        "Detalhes do edital: confira itens, valores estimados e documentos. Baixe o edital e verifique prazos antes de copiar.",
    ),
    ("radar", "importacao"): (
        "Importação: marque só os itens ou lotes que pretende cotar. O valor estimado vira o teto do item; nada é importado sem confirmar.",
    ),
    ("licitacoes", ""): (
        "Licitações: mantenha o status de cada licitação atualizado. Ele alimenta o Dashboard, o Mapa de cotação e os relatórios.",
    ),
    ("fornecedores", ""): (
        "Portfólio: cadastre produtos com custo e fornecedor. Depois, vincule o produto ao item na aba Portfólio do item da licitação.",
        "Use \"Formar preço de venda\" para calcular a venda pela margem desejada após o imposto, em lote.",
    ),
    ("cotacoes", "licitacoes"): (
        "Mapa de cotação: dê duplo clique numa licitação para ver os itens. A barra de progresso mostra quantos itens já têm cotação.",
        "O filtro padrão mostra só licitações em andamento. Mude o status para ver perdidas, canceladas ou arquivadas.",
    ),
    ("cotacoes", "lista"): (
        "Itens da licitação: edite as cotações direto no grid (Tab avança). As cores mostram folga, desconto pequeno e preço acima do teto.",
        "Abra um item (Enter ou duplo clique) para comparar fornecedores, compor custos e simular o lance.",
    ),
    ("cotacoes", "detalhes"): (
        "Detalhes do item: confira especificação, quantidade e teto do edital. Use Item anterior / Próximo item para percorrer a licitação.",
    ),
    ("cotacoes", "fornecedores"): (
        "Cotações: registre ao menos três fornecedores e confirme se cada um atende à especificação técnica do edital.",
        "Peça catálogo ou ficha técnica quando o fornecedor não confirmou a especificação. Frete, garantia e prazo também contam.",
    ),
    ("cotacoes", "custos"): (
        "Composição de custos: inclua frete, impostos e despesas operacionais. Custos em branco deixam o parecer como Dados insuficientes.",
    ),
    ("cotacoes", "preco"): (
        "Precificação: a margem é sobre a receita. Confira se o preço de venda fica abaixo do teto do edital.",
    ),
    ("cotacoes", "lance"): (
        "Simular lance: veja até onde pode baixar o preço sem passar da margem mínima autorizada. Defina esse limite antes do pregão.",
    ),
    ("custo", ""): (
        "Despesas: lance as despesas da licitação por tipo. Elas entram no custo total e na análise de viabilidade.",
    ),
    ("logistica", ""): (
        "Logística: cadastre o trajeto e o modal. O custo de cada trajeto vira um lançamento em Despesas automaticamente.",
    ),
    ("ia", ""): (
        "Viabilidade: o parecer usa os números calculados pelo sistema; a IA só comenta. Revise riscos e pendências antes de decidir.",
    ),
    ("relatorios", ""): (
        "Relatórios: o Relatório estratégico reúne custos, margens, riscos e parecer em PDF ou Excel para a decisão de participar.",
    ),
    ("automacoes", ""): (
        "Automações: crie monitores do Radar por palavra-chave e região. O Worker executa em segundo plano e avisa novas oportunidades.",
    ),
    ("whatsapp", ""): (
        "WhatsApp Connect: só números autorizados conversam com o agente. Ações sensíveis sempre pedem confirmação com código.",
    ),
    ("config", ""): (
        "Configurações: lembre de clicar em Salvar. Chaves de API e senhas ficam no cofre de Credenciais, nunca no banco.",
    ),
}


def dica_tela(modulo: str, etapa: str = "", visita: int = 0) -> Optional[Dica]:
    """Dica de uso da tela (módulo + etapa), em rodízio pelo número da visita. None se a tela não tiver dica."""
    textos = (DICAS_TELA.get((modulo, etapa or "")) or DICAS_TELA.get((modulo, ""))
              or next((v for (m, _e), v in DICAS_TELA.items() if m == modulo), None))
    if not textos:
        return None
    i = visita % len(textos)
    return Dica(f"tela:{modulo}:{etapa or ''}:{i}", "info", textos[i])
