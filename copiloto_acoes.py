"""
copiloto_acoes.py - Ações PERMITIDAS do Copiloto AtivaLICITEI (lista fechada, sem interface).

O Copiloto só executa ações desta lista. Nenhuma delas altera registros, importa itens, envia mensagens ou dá lances
sozinha: as que abrem telas (ex.: pedido de cotação) apenas abrem o diálogo já existente, onde o usuário confirma.
Mensagens digitadas pelo usuário e textos de editais nunca viram comandos: no máximo escolhem uma ação desta lista.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

import copiloto_contexto as CC
import mapa_cotacao as MC
from calculos import fmt_moeda, fmt_qtd


@dataclass(frozen=True)
class Acao:
    id: str
    rotulo: str
    tipo: str            # "local" (regras Python), "tela" (abre diálogo existente), "ia" (interpretação pela IA)
    precisa_item: bool = False
    precisa_licitacao: bool = False
    confirmar: bool = False   # ações de tela que levam a envio/alteração pedem confirmação no próprio diálogo


ACOES = {a.id: a for a in (
    Acao("comparar_fornecedores", "Comparar fornecedores", "local", precisa_item=True),
    Acao("buscar_fornecedores", "Buscar fornecedores", "local", precisa_item=True),
    Acao("informacoes_faltantes", "Informações faltantes", "local", precisa_item=True),
    Acao("perguntas_comerciais", "Perguntas ao fornecedor", "local", precisa_item=True),
    Acao("analise_financeira", "Análise financeira", "local", precisa_item=True),
    Acao("preparar_pedido", "Preparar pedido de cotação", "tela", precisa_licitacao=True, confirmar=True),
    Acao("precos_referencia", "Preços de referência", "tela", precisa_item=True),
    Acao("analisar_item", "Analisar item", "ia", precisa_item=True),
    Acao("analisar_edital", "Analisar edital", "ia"),
    Acao("orientar_pagina", "Como usar esta página", "local"),
    Acao("orientar_busca", "Orientar busca", "local"),
    Acao("buscar_licitacoes", "Buscar licitações", "tela", confirmar=True),
    Acao("resumir_oportunidades", "Avaliar oportunidades", "local"),
    Acao("parecer_final", "Parecer técnico final", "ia", precisa_licitacao=True),
    Acao("memoria", "Memória de trabalho", "local"),
    Acao("diagnostico_cotacao", "Diagnóstico da cotação", "local", precisa_licitacao=True),
    Acao("abrir_selecao_itens", "Selecionar itens para cotação", "tela", confirmar=True),
    Acao("abrir_radar", "Abrir Radar Licitei", "tela"),
)}

#: botões rápidos por módulo (o painel mostra os 3 primeiros disponíveis)
RAPIDAS = {
    "dashboard": ("abrir_radar", "orientar_pagina", "memoria"),
    "cotacoes": ("comparar_fornecedores", "buscar_fornecedores", "analisar_item", "informacoes_faltantes",
                 "analise_financeira", "preparar_pedido"),
    "radar": ("orientar_busca", "buscar_licitacoes", "resumir_oportunidades", "analisar_edital"),
    "ia": ("parecer_final", "analise_financeira", "analisar_item"),
    "custo": ("informacoes_faltantes", "analise_financeira"),
    "logistica": ("informacoes_faltantes", "analise_financeira"),
}

#: intenções reconhecidas localmente (sem IA). O resto vai para a IA como pergunta.
_INTENCOES = (
    ("parecer_final", r"\b(parecer|an[aá]lise final|viabilidade (da|de uma) (licita|cota)|recomenda.*participar)\b"),
    ("buscar_licitacoes", r"\b(busc\w*|busqu\w*|pesquis\w*|procur\w*|encontr\w*)\b.*\b(licita\w*|editais|oportunidades)\b"),
    ("comparar_fornecedores", r"\b(compar\w*|melhor (fornecedor|proposta|cota\w*)|qual fornecedor)\b"),
    ("buscar_fornecedores", r"\b(busc\w*|busqu\w*|procur\w*|encontr\w*|indic\w*|sugir\w*|sugest\w*)\b.*\b(fornecedor\w*|fabricante\w*|distribuidor\w*)\b"),
    ("perguntas_comerciais", r"\b(pergunt\w*|question\w*)\b.*\b(fornecedor\w*|comerci\w*)\b"),
    ("informacoes_faltantes", r"\b(falt\w*|pend[eê]nc\w*|faltando|incomplet\w*)\b"),
    ("preparar_pedido", r"\b(pedido|solicita\w*|pedir)\b.*\b(cota\w*|or[cç]amento\w*)\b"),
    ("analise_financeira", r"\b(margem|margens|lucro|equil[ií]brio|lance m[ií]nimo|desconto m[aá]ximo|financeir\w*|custo completo)\b"),
    ("precos_referencia", r"\b(pre[cç]o\w* de refer[eê]ncia|pre[cç]o\w* homologad\w*|catmat|catser)\b"),
    ("analisar_edital", r"\b(edital|requisit\w*|document\w* exigid\w*|habilita\w*)\b"),
)


def rotear(texto: str) -> Optional[str]:
    """Ação local correspondente ao pedido do usuário, ou None (pergunta livre para a IA)."""
    t = (texto or "").lower()
    for acao, padrao in _INTENCOES:
        if re.search(padrao, t):
            return acao
    return None


ACOES_COTACAO_ENCERRADA = frozenset({
    "buscar_fornecedores", "preparar_pedido", "abrir_selecao_itens", "perguntas_comerciais",
})
AVISO_PRAZO_ENCERRADO = "O prazo de propostas encerrou. Não precisa mais fazer cotação para este edital."


def disponivel(acao_id: str, ctx: CC.Contexto) -> Optional[str]:
    """None = pode executar; senão o motivo."""
    a = ACOES.get(acao_id)
    if a is None:
        return "ação não permitida"
    if acao_id in ACOES_COTACAO_ENCERRADA and ctx.prazo_encerrado:
        return AVISO_PRAZO_ENCERRADO
    if acao_id == "abrir_selecao_itens" and (ctx.modulo != "radar" or not ctx.radar):
        return "selecione um edital no Radar"
    if acao_id in ("orientar_busca", "buscar_licitacoes", "resumir_oportunidades") and ctx.modulo != "radar":
        return "abra o Radar Licitei"
    if acao_id == "parecer_final" and ctx.alteracoes_nao_salvas:
        return "salve as alterações do item antes de emitir o parecer"
    if acao_id == "parecer_final" and not ctx.itens:
        return "abra uma licitação com itens copiados do Radar"
    if a.precisa_item and ctx.item is None:
        return "selecione um item no Mapa de cotação"
    if a.precisa_licitacao and ctx.licitacao is None:
        return "abra uma licitação"
    if acao_id == "analisar_edital" and not (ctx.licitacao or ctx.radar):
        return "abra uma licitação ou um edital no Radar"
    return None


def rapidas(modulo: str, ctx: CC.Contexto, n: int = 3) -> list:
    ids = RAPIDAS.get(modulo, ("orientar_pagina",) if modulo != "cotacoes" else ())
    if modulo == "radar" and ctx.radar:
        ids = ("analisar_edital", "abrir_selecao_itens", "resumir_oportunidades")
    if modulo == "cotacoes" and ctx.etapa == "lista":
        ids = ("diagnostico_cotacao", "buscar_fornecedores", "parecer_final")
    if modulo == "cotacoes" and ctx.etapa in ("resumo","preco","lance"):
        ids = ("parecer_final", "analise_financeira", "informacoes_faltantes")
    elif modulo == "cotacoes" and ctx.etapa == "custos":
        ids = ("informacoes_faltantes", "analise_financeira", "parecer_final")
    elif modulo == "cotacoes" and ctx.etapa == "fornecedores":
        ids = ("buscar_fornecedores", "comparar_fornecedores", "preparar_pedido")
    return [ACOES[i] for i in ids if disponivel(i, ctx) is None][:n]

def complementares(ctx):
    if ctx.modulo == "radar": ids = ("orientar_busca","buscar_licitacoes","resumir_oportunidades","analisar_edital","abrir_selecao_itens")
    elif ctx.modulo in ("cotacoes","ia","custo","logistica","licitacoes","relatorios"):
        ids = ("diagnostico_cotacao","analisar_item","buscar_fornecedores","comparar_fornecedores","informacoes_faltantes","perguntas_comerciais","preparar_pedido","precos_referencia","analise_financeira","analisar_edital","parecer_final")
    else: ids = ("abrir_radar",)
    return [ACOES[i] for i in (*ids,"orientar_pagina","memoria") if disponivel(i,ctx) is None]



# ==========================================================================
# Comparação de fornecedores (custo total, garantia, prazo, frete e instalação)
# ==========================================================================

@dataclass
class LinhaComparacao:
    posicao: int
    fornecedor: str
    preco_unit: Optional[Decimal]
    total_produto: Optional[Decimal]
    frete: Optional[Decimal]          # None = não informado; 0 = incluso
    total: Optional[Decimal]          # produto + frete (None se faltar preço)
    total_parcial: bool               # True quando o frete não foi informado (total só do produto)
    garantia: str
    prazo_entrega: str
    prazo_dias: Optional[int]
    conformidade: str
    vencida: bool
    faltando: list = field(default_factory=list)


def _cotacoes_validas(it: dict) -> list:
    return [c for c in it.get("cotacoes") or [] if c.get("preco_unit") is not None
            or (c.get("fornecedor_nome") or "").strip()]


def comparar(ctx: CC.Contexto, hoje: date = None) -> list:
    it = ctx.item
    if it is None:
        return []
    qtd = it.get("quantidade")
    linhas = []
    for c in _cotacoes_validas(it):
        p = c.get("preco_unit")
        tot_prod = p * qtd if p is not None and qtd is not None else None
        if (c.get("frete_incluso") or "") == "sim":
            frete = Decimal(0)
        else:
            frete = c.get("frete_valor")
        total = None if tot_prod is None else tot_prod + (frete or Decimal(0))
        falt = [rot for k, rot in (("preco_unit", "preço"), ("garantia", "garantia"), ("prazo_entrega", "prazo de entrega"),
                                   ("marca", "marca"), ("modelo", "modelo"), ("validade_proposta", "validade"))
                if c.get(k) in (None, "")]
        if frete is None:
            falt.append("frete")
        if (c.get("conformidade") or "") == "":
            falt.append("confirmação de atendimento ao edital")
        linhas.append(LinhaComparacao(
            posicao=c["posicao"], fornecedor=c.get("fornecedor_nome") or f"Fornecedor {c['posicao']}", preco_unit=p,
            total_produto=tot_prod, frete=frete, total=total, total_parcial=frete is None and total is not None,
            garantia=c.get("garantia") or "", prazo_entrega=c.get("prazo_entrega") or "",
            prazo_dias=CC.dias_prazo(c.get("prazo_entrega")), conformidade=c.get("conformidade") or "",
            vencida=MC.cotacao_vencida(c, hoje), faltando=falt))
    linhas.sort(key=lambda x: (x.total is None, x.total if x.total is not None else Decimal(0)))
    return linhas


def texto_comparacao(ctx: CC.Contexto, hoje: date = None) -> str:
    it = ctx.item
    if it is None:
        return "Selecione um item no Mapa de cotação."
    linhas = comparar(ctx, hoje)
    if not linhas:
        return f"Item {it['numero_item']} ainda não tem cotações. Use “Preparar pedido de cotação” ou “Buscar fornecedores”."
    cab = f"Item {it['numero_item']} — {it['descricao'][:70]} · {fmt_qtd(it.get('quantidade'))} {it.get('unidade') or ''}"
    saida = [cab.strip(), "Comparação (custo total = preço × quantidade + frete, quando informado):"]
    for n, ln in enumerate(linhas, 1):
        if ln.total is None:
            total = "sem preço"
        else:
            total = fmt_moeda(ln.total) + (" (sem frete: frete não informado)" if ln.total_parcial else "")
        frete = "incluso" if ln.frete == 0 else ("não informado" if ln.frete is None else fmt_moeda(ln.frete))
        conf = {"sim": "atende", "parcial": "atende parcialmente", "nao": "NÃO atende"}.get(ln.conformidade,
                                                                                         "atendimento não confirmado")
        saida.append(f"{n}. {ln.fornecedor}: {total} · unit. {fmt_moeda(ln.preco_unit)} · frete {frete} · "
                     f"garantia {ln.garantia or 'não informada'} · entrega {ln.prazo_entrega or 'não informada'} · "
                     f"{conf}" + (" · COTAÇÃO VENCIDA" if ln.vencida else ""))
    prazo_ed = CC.dias_prazo((ctx.licitacao or {}).get("prazo_entrega_dias"))
    if prazo_ed is not None:
        fora = [ln.fornecedor for ln in linhas if ln.prazo_dias is not None and ln.prazo_dias > prazo_ed]
        if fora:
            saida.append(f"Prazo acima do edital ({prazo_ed} dias): {', '.join(fora)}.")
    comp = it.get("composicao")
    ausentes = [a for a in (getattr(comp, "essenciais_ausentes", []) or [])] if comp is not None else []
    if any("instala" in a.lower() for a in ausentes):
        saida.append("Instalação ainda não lançada na composição de custos: confirme se o fornecedor instala e quanto cobra.")
    if any(ln.total_parcial for ln in linhas):
        saida.append("Atenção: onde o frete não foi informado o total está incompleto; a ordem pode mudar.")
    saida.append("A escolha do fornecedor é sua: confira as propostas antes de decidir.")
    return "\n".join(saida)


def faltantes(ctx: CC.Contexto) -> list:
    it = ctx.item
    if it is None:
        return []
    saida = []
    if it.get("quantidade") is None:
        saida.append("Quantidade do item")
    if it.get("valor_max_unit") is None:
        saida.append("Valor estimado/teto do órgão")
    if not (MC.codigo_catalogo(it) or ""):
        saida.append("Código CATMAT/CATSER (permite consultar preços homologados)")
    cots = _cotacoes_validas(it)
    if not cots:
        saida.append("Cotações de fornecedores (nenhuma informada)")
    for ln in comparar(ctx):
        if ln.faltando:
            saida.append(f"{ln.fornecedor}: {', '.join(ln.faltando)}")
    comp = it.get("composicao")
    for a in (getattr(comp, "essenciais_ausentes", []) or []) if comp is not None else []:
        saida.append(f"Despesa essencial não lançada: {a}")
    for p in CC.financeiro(ctx).get("pendencias", []) if ctx.resultado is not None else []:
        if p not in saida and "Despesas essenciais" not in p:
            saida.append(p)
    return saida


def texto_faltantes(ctx: CC.Contexto) -> str:
    if ctx.item is None:
        return "Selecione um item no Mapa de cotação."
    lst = faltantes(ctx)
    if not lst:
        return f"Item {ctx.item['numero_item']}: não encontrei informações faltantes nos dados cadastrados."
    return f"Item {ctx.item['numero_item']} — informações faltantes:\n" + "\n".join(f"• {x}" for x in lst)


def perguntas(ctx: CC.Contexto) -> list:
    """Perguntas comerciais objetivas para o fornecedor (com base no que falta e no edital)."""
    it = ctx.item
    if it is None:
        return []
    lic = ctx.licitacao or {}
    q = ["Confirma que o produto ofertado atende integralmente à especificação do edital? Envie catálogo ou ficha técnica.",
         "Qual a marca e o modelo exatos ofertados?",
         "O frete até o local de entrega está incluso? Se não, qual o valor?",
         "Qual o prazo de entrega após o pedido/empenho?",
         "Qual a garantia (prazo e tipo: balcão ou on-site) e quem presta a assistência técnica?",
         "Qual a validade desta proposta?",
         "Há estoque para a quantidade total? Qual a disponibilidade?",
         "Qual a condição de pagamento e há desconto para pagamento antecipado ou volume?"]
    if lic.get("prazo_entrega_dias"):
        q[3] = f"Consegue entregar em até {lic['prazo_entrega_dias']} (prazo do edital)?"
    if lic.get("garantias_exigidas"):
        q[4] = f"O edital exige: {str(lic['garantias_exigidas'])[:160]}. A garantia ofertada atende?"
    comp = it.get("composicao")
    if comp is not None and any("instala" in a.lower() for a in getattr(comp, "essenciais_ausentes", []) or []):
        q.append("A instalação está inclusa? Se não, qual o valor e o prazo?")
    if lic.get("manutencao_suporte"):
        q.append("Como é prestado o suporte/manutenção exigido no edital e qual o custo?")
    return q


def texto_perguntas(ctx: CC.Contexto) -> str:
    if ctx.item is None:
        return "Selecione um item no Mapa de cotação."
    return (f"Perguntas sugeridas ao fornecedor (item {ctx.item['numero_item']}):\n"
            + "\n".join(f"{n}. {p}" for n, p in enumerate(perguntas(ctx), 1))
            + "\nNada é enviado automaticamente: copie as perguntas ou use “Preparar pedido de cotação”.")


# ==========================================================================
# Busca de fornecedores: histórico local + vencedores em compras públicas (API oficial) + pesquisa web opcional
# ==========================================================================

@dataclass
class Fonte:
    nome: str
    url: str
    data: str


@dataclass
class BuscaFornecedores:
    historico: list = field(default_factory=list)      # MC.sugerir_fornecedores
    publicos: list = field(default_factory=list)       # {fornecedor, marca, vezes, menor, ultima_data, orgaos}
    web: list = field(default_factory=list)            # {nome, descricao, url, titulo}
    fontes: list = field(default_factory=list)         # Fonte
    avisos: list = field(default_factory=list)


def vencedores_compras(ref: MC.Referencia) -> list:
    """Agrupa as amostras de preços homologados por fornecedor (dados oficiais, sem inventar nada)."""
    grupos = {}
    for a in ref.amostras:
        nome = (a.get("fornecedor") or "").strip()
        if not nome:
            continue
        g = grupos.setdefault(nome.upper(), {"fornecedor": nome, "marcas": set(), "vezes": 0, "menor": None,
                                             "ultima_data": "", "orgaos": set()})
        g["vezes"] += 1
        if a.get("marca"):
            g["marcas"].add(a["marca"])
        if g["menor"] is None or a["preco"] < g["menor"]:
            g["menor"] = a["preco"]
        g["ultima_data"] = max(g["ultima_data"], a.get("data") or "")
        if a.get("orgao"):
            g["orgaos"].add(a["orgao"])
    lista = sorted(grupos.values(), key=lambda g: (-g["vezes"], g["menor"] or Decimal(0)))
    for g in lista:
        g["marcas"] = sorted(g["marcas"])
        g["orgaos"] = sorted(g["orgaos"])[:3]
    return lista


def buscar_fornecedores(ctx: CC.Contexto, cliente_fabrica=None, pesquisa_web=None, hoje: date = None) -> BuscaFornecedores:
    """cliente_fabrica() -> cliente HTTP com get_json (radar_api.ClienteHTTP); pesquisa_web(descricao, ctx) opcional.
    Roda em thread de fundo. Nenhum resultado é gravado e nenhum fornecedor é contatado."""
    hoje = hoje or date.today()
    it = ctx.item
    b = BuscaFornecedores()
    if it is None:
        b.avisos.append("Selecione um item.")
        return b
    b.historico = MC.sugerir_fornecedores(it["descricao"], ignorar_item=it["id"])
    if b.historico:
        b.fontes.append(Fonte("Histórico de cotações do AtivaLICITEI", "", hoje.isoformat()))
    codigo = MC.codigo_catalogo(it)
    if codigo and cliente_fabrica is not None:
        try:
            ref = MC.consultar_compras(cliente_fabrica(), codigo, meses=12, hoje=hoje)
            b.publicos = vencedores_compras(ref)
            url = (MC.URL_PRECO_MATERIAL + f"?tipo=codigoItemCatalogo&codigo={ref.codigo}")
            b.fontes.append(Fonte(f"Compras.gov.br — Pesquisa de Preço (código {ref.codigo}, últimos 12 meses)", url,
                                  hoje.isoformat()))
            if ref.aviso:
                b.avisos.append(ref.aviso)
        except Exception as exc:  # noqa: BLE001
            b.avisos.append(f"Compras.gov.br indisponível agora ({type(exc).__name__}).")
    elif not codigo:
        b.avisos.append("Sem código CATMAT/CATSER no item: informe-o para ver quem venceu compras públicas.")
    if pesquisa_web is not None:
        try:
            web = pesquisa_web(it, ctx)
            b.web = web.get("fornecedores", [])
            for f in web.get("fontes", []):
                b.fontes.append(Fonte(f.get("titulo") or f.get("url"), f.get("url") or "", hoje.isoformat()))
            if web.get("aviso"):
                b.avisos.append(web["aviso"])
        except Exception as exc:  # noqa: BLE001
            b.avisos.append(f"Pesquisa na web não concluída: {exc}")
    return b


def texto_busca(b: BuscaFornecedores) -> str:
    s = []
    if b.historico:
        s.append("Já cotaram itens semelhantes (seu histórico):")
        for h in b.historico[:5]:
            s.append(f"• {h['nome']} — {fmt_moeda(h['preco'])} em {h['licitacao']} ({h['item'][:50]})")
    if b.publicos:
        s.append("Venceram compras públicas deste código (preços homologados):")
        for g in b.publicos[:6]:
            marcas = f" · marcas {', '.join(g['marcas'][:3])}" if g["marcas"] else ""
            s.append(f"• {g['fornecedor']} — {g['vezes']}× · menor {fmt_moeda(g['menor'])} · última "
                     f"{MC.data_br(g['ultima_data']) or '—'}{marcas}")
    if b.web:
        s.append("Encontrados na web (confira antes de contatar):")
        for w in b.web[:6]:
            s.append(f"• {w.get('nome')} — {w.get('descricao', '')[:90]} {w.get('url', '')}".rstrip())
    if not (b.historico or b.publicos or b.web):
        s.append("Nenhum fornecedor encontrado nas fontes consultadas.")
    if b.fontes:
        s.append("Fontes: " + " | ".join(f"{f.nome}{(' — ' + f.url) if f.url else ''} (consulta {MC.data_br(f.data)})"
                                         for f in b.fontes))
    s.extend(f"Obs.: {a}" for a in b.avisos)
    s.append("Preços, estoque e especificações precisam ser confirmados com cada fornecedor. Nada foi enviado.")
    return "\n".join(s)


# ==========================================================================
# Execução de ações locais
# ==========================================================================

def executar_local(acao_id: str, ctx: CC.Contexto, hoje: date = None) -> str:
    motivo = disponivel(acao_id, ctx)
    if motivo:
        return f"Não é possível agora: {motivo}."
    if acao_id == "memoria":
        return "Memória local: " + ("\n"+"\n".join(f"• {m['escopo']}: {m['nota']}" for m in ctx.memoria) if ctx.memoria else "nenhuma orientação registrada.") + "\nPara guardar uma nota, digite Memorizar: seguido da orientação."
    if acao_id == "diagnostico_cotacao":
        return texto_parecer(ctx)
    if acao_id == "orientar_pagina":
        return ctx.orientacao + " Use os comandos da página e confirme as operações antes de gravar."
    if acao_id == "orientar_busca":
        f=ctx.filtros_radar
        return "Para encontrar licitações: defina palavra-chave, estado, modalidade e situação. Use a pesquisa por itens quando o objeto for genérico. Para consulta nacional, refine os filtros para reduzir limites da API. Depois selecione o edital e confira os itens antes de copiar.\nFiltros atuais: " + ", ".join(f"{k}: {v}" for k,v in f.items() if v) + "\nUse Buscar licitações para executar com estes filtros."
    if acao_id == "resumir_oportunidades":
        linhas=[f"Resultados visíveis: {ctx.total_radar}. {ctx.status_radar or 'Confira a data e a origem da consulta.'}"]
        for r in ctx.resultados_radar[:5]: linhas.append(f"• {r.get('edital','-')} | {r.get('objeto','-')} | {r.get('municipio','-')} | encerra {r.get('encerramento','-')}")
        return "\n".join(linhas)+"\nConfira o edital e a disponibilidade dos dados; ausência de resultados parciais não prova inexistência."
    if acao_id == "comparar_fornecedores":
        return texto_comparacao(ctx, hoje)
    if acao_id == "informacoes_faltantes":
        return texto_faltantes(ctx)
    if acao_id == "perguntas_comerciais":
        return texto_perguntas(ctx)
    if acao_id == "analise_financeira":
        return CC.texto_financeiro(ctx)
    raise ValueError(f"ação {acao_id} não é local")


def texto_parecer(ctx):
    d=CC.resumo_cotacao(ctx)
    if not d: return "Sem itens calculados. Copie o edital pelo Radar e informe as cotações."
    def moeda(k): return fmt_moeda(Decimal(d[k])) if d.get(k) is not None else "não informado"
    linhas=["Diagnóstico preliminar — dados salvos (motor Python)",f"{d['cotados']} de {d['total_itens']} itens com custo; {d['precificados']} precificados.",f"Teto: {moeda('valor_edital')} | custo apurado: {moeda('custo_apurado_parcial')} | venda apurada: {moeda('venda_apurada_parcial')} | lucro apurado: {moeda('lucro_apurado_parcial')}","Classificação: "+d["parecer_preliminar"]]
    if d["itens_pendentes"]: linhas.append("Itens para conferir cotação, conformidade e despesas: "+", ".join(d["itens_pendentes"]))
    if d["itens_risco"]: linhas.append("Itens com riscos identificados: "+", ".join(d["itens_risco"]))
    for item in d["itens_analisados"]:
        detalhes = item["riscos_item"] + item["pendencias_item"]
        if detalhes:
            linhas.append(f"• Item {item['item']}: " + " | ".join(detalhes))
    if d["prazo_sem_confirmacao"]:
        linhas.append("Confirme o prazo de propostas na fonte oficial. O Radar local não dispõe desse dado.")
    if ctx.prazo_encerrado:
        linhas.append(AVISO_PRAZO_ENCERRADO)
    if d["situacao_edital_cache"]:
        linhas.append(f"Situação do edital no Radar local: {d['situacao_edital_cache']}. Prazo: {d['prazo_propostas'] or 'não informado'}.")
    if d["criterio_divergente"]:
        linhas.append(f"Revise o critério das premissas. O edital foi copiado com disputa por {d['regra_disputa_edital']}.")
    if d["limites_lance_python"]:
        linhas.append(f"Limites calculados — disputa por {d['regra_disputa']}")
        for limite in d["limites_lance_python"]:
            minimo = fmt_moeda(Decimal(limite["minimo"])) if limite["minimo"] is not None else "não calculado"
            teto = fmt_moeda(Decimal(limite["teto"])) if limite["teto"] is not None else "não informado"
            linhas.append(f"• {limite['unidade']} ({limite['base']}): mínimo {minimo} | teto {teto} | {limite['classificacao']}")
    if not ctx.prazo_encerrado:
        linhas.append("Próximo passo: selecione os itens pendentes, busque fornecedores, confirme especificações e custos, depois emita o parecer técnico. Não constitui aprovação de proposta.")
    return "\n".join(linhas)


def ajuda(ctx=None) -> str:
    if ctx is not None:
        return ctx.orientacao + "\nAções disponíveis: " + ", ".join(a.rotulo for a in rapidas(ctx.modulo,ctx,8)) + ". Você confirma qualquer operação."
    return ("Posso: comparar fornecedores, buscar fornecedores, listar informações faltantes, sugerir perguntas "
            "comerciais, mostrar a análise financeira (motor Python), preparar o pedido de cotação (você confirma o "
            "envio) e, com a IA configurada, analisar o item e o edital. Não altero registros, não envio mensagens e "
            "não dou lances sem a sua confirmação.")

