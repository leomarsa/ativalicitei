"""
relatorio_estrategico.py - Exportação do Relatório Estratégico de Lances (PDF e Excel).
Uso interno da Ativa Soluções Tech. Inclui data da análise e premissas financeiras.
"""

import os
import re
import unicodedata
from datetime import datetime

import analise_ia as A
import calculos_viabilidade as V
import creditos
import database
from calculos import CEM, fmt_moeda, fmt_numero, fmt_pct, fmt_qtd

HEX = {V.VERDE: "188658", V.AMARELO: "C99A06", V.LARANJA: "E46A12", V.VERMELHO: "DC2626", V.CINZA: "8A97A3"}
FUNDO = {V.VERDE: "EAF6EF", V.AMARELO: "FFF7E0", V.LARANJA: "FFEEDD", V.VERMELHO: "FDECEC", V.CINZA: "F0F2F4"}
AZUL, VERDE_P = "142D3B", "087E83"


def _arquivo(lic, ext):
    nome = unicodedata.normalize("NFKD", lic["numero"]).encode("ascii", "ignore").decode()
    nome = re.sub(r"[^A-Za-z0-9_-]+", "_", nome).strip("_") or "licitacao"
    os.makedirs(database.EXPORT_DIR, exist_ok=True)
    return os.path.join(database.EXPORT_DIR, f"Relatorio_estrategico_{nome}_{datetime.now():%Y%m%d_%H%M%S}.{ext}")


def linhas_estrategia(analise):
    """Linhas da tabela de estratégia: unidades (lotes/global) seguidas de seus itens."""
    por_item = {u.itens[0]: u for u in analise.itens}
    saida = []
    for u in analise.unidades:
        if u.tipo != "item":
            saida.append(u)
            saida += [por_item[n] for n in u.itens]
        else:
            saida.append(u)
    return saida


CABECALHO = ["Item/Lote", "Descrição", "Qtd.", "Fornecedor", "Aquisição unit.", "Aquisição total", "Despesas",
             "Contingência", "Custo compl. unit.", "Custo compl. total", "Impostos %", "Teto unit.", "Teto total",
             "Margem desej.", "Margem mín. autorizada", "Lance inicial", "Lance ideal", "Lance competitivo",
             "Lance intermediário", "Lance mínimo autorizado", "Equilíbrio", "Desconto máx. R$", "Desconto máx. %", "Lucro unit.", "Lucro total", "Margem efetiva",
             "Classificação", "Parecer"]


def _valores(u):
    un = u.tipo == "item"
    def p(campo):  # preço unitário para itens, total para conjuntos
        return getattr(u, f"{campo}_unit" if un else f"{campo}_total")
    return [u.rotulo, u.descricao, u.quantidade if un else None, u.fornecedor if un else "", u.aquisicao_unit if un else None,
            u.aquisicao_total, u.despesas_total, u.contingencia, u.custo_completo_unit if un else None,
            u.custo_completo_total, u.impostos_pct, u.teto_unit if un else None, u.teto_total, u.margem_pct,
            u.margem_minima_pct, p("inicial"), p("lance_ideal"), p("lance_competitivo"), p("intermediario"), p("minimo"),
            p("equilibrio"), u.desconto_max,
            u.desconto_max_pct, u.lucro_unit if un else None, u.lucro_total, u.margem_efetiva, u.classificacao,
            u.parecer]


CAB_COMPOSICAO = ["Item", "Descrição", "Aquisição", "Participação", "Aquisição compl.", "Operacional",
                  "Administrativa", "Tributos (R$)", "Financeira", "Total despesas", "Contingência",
                  "Custo completo total", "Custo completo unit.", "Impostos e comissões (lance inicial)",
                  "Garantias recuperáveis", "Capital de giro"]


def linhas_composicao(analise):
    saida = []
    for u in analise.itens:
        cat = u.despesas_categoria or {}
        imp = None if u.impostos_total is None else (u.impostos_total or 0) + (u.comissao_total or 0)
        saida.append([u.rotulo, u.descricao, u.aquisicao_total] + [cat.get(k) for k, _ in A.GRUPOS_RELATORIO]
                     + [u.despesas_total, u.contingencia, u.custo_completo_total, u.custo_completo_unit, imp,
                        u.recuperaveis, u.capital_giro])
    c = analise.consolidado
    cat = c.despesas_categoria or {}
    saida.append(["TOTAL", "unidades com dados completos", c.aquisicao_total] + [cat.get(k) for k, _ in A.GRUPOS_RELATORIO]
                 + [c.despesas_total, c.contingencia_total, c.custo_total, None, c.impostos_total + c.comissao_total,
                    c.recuperaveis_total, c.capital_giro_total])
    return saida


CAB_MARGENS = ["Item/Lote", "Descrição", "Qtd.", "Custo compl. unit.", "Custo compl. total", "Teto unit.", "Teto total",
               "Margem", "Lance unit.", "Lance total", "Lucro unit.", "Lucro total", "Desconto s/ teto", "Situação",
               "Margem efetiva do lance informado"]


def linhas_margens(analise):
    """Uma linha por unidade × margem simulada (10/20/30 % por padrão). Unit. só para itens."""
    saida = []
    for u in linhas_estrategia(analise):
        un = u.tipo == "item"
        efetiva = u.lance.margem if (un and u.lance is not None) else None
        for cm in u.margens:
            if cm.erro:
                situacao = ("Inconclusivo (dados essenciais pendentes)" if cm.erro == "inconclusiva"
                            else "Inconclusivo: " + cm.erro)
                cor = V.CINZA
            elif cm.dentro_teto is None:
                situacao, cor = "Sem teto informado", V.CINZA
            elif cm.dentro_teto:
                situacao, cor = "Dentro do teto", V.VERDE
            else:
                situacao, cor = "Acima do teto", V.VERMELHO
            saida.append((u, cor, [u.rotulo, u.descricao, u.quantidade if un else None,
                                   u.custo_completo_unit if un else None, u.custo_completo_total,
                                   u.teto_unit if un else None, u.teto_total, cm.margem_pct,
                                   cm.preco_unit if un else None, cm.preco_total, cm.lucro_unit if un else None,
                                   cm.lucro_total, cm.desconto_pct, situacao, efetiva]))
    return saida


# ==========================================================================
# Excel
# ==========================================================================

CAB_LOGISTICA = ["Finalidade", "Origem", "Destino (município/UF)", "Aplicação", "Km ida", "Retorno", "Viagens",
                 "Km total", "Veículo", "Fonte da distância", "Custo por viagem", "Custo total", "Pendências"]


def linhas_logistica(lic):
    """[valores] por trajeto + linha TOTAL (vazio se não houver trajetos)."""
    d = A.dados_logistica(lic)
    if not d.get("trajetos"):
        return []
    out = [[t["finalidade"], t["origem"], t["destino_municipio_uf"], t["aplicacao"], t["distancia_ida_km"],
            "Sim" if t["considera_retorno"] else "Não", t["viagens"], t["km_total"], t["veiculo"] or "—",
            t["fonte_distancia"], t["custo_por_viagem"], t["custo_total"], "; ".join(t["pendencias"])]
           for t in d["trajetos"]]
    out.append(["TOTAL", "", "", "", None, "", d["viagens_total"], d["km_total"], "", "", None, d["total_logistica"],
                f"{d['trajetos_pendentes']} trajeto(s) pendente(s)" if d["trajetos_pendentes"] else ""])
    return out


def exportar_excel(lic, analise, ia=None, destino=None) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    MO, PC = '"R$" #,##0.00;[Red]-"R$" #,##0.00', '0.00%'
    f_tit = Font(name="Segoe UI", size=14, bold=True, color=AZUL)
    f_cab = Font(name="Segoe UI", size=9, bold=True, color="FFFFFF")
    f_n = Font(name="Segoe UI", size=9)
    f_b = Font(name="Segoe UI", size=10, bold=True)
    data = datetime.now().strftime("%d/%m/%Y %H:%M")
    c = analise.consolidado
    wb = Workbook()

    ws = wb.active
    ws.title = "Resumo"
    ws["A1"] = "AtivaLICITEI AI — Relatório Estratégico de Lances (uso interno)"
    ws["A1"].font = f_tit
    ws["A2"] = f"Licitação {lic['numero']} · {lic['objeto'] or ''} · análise em {data} · versão dos dados {analise.versao_dados}"
    ws["A2"].font = Font(name="Segoe UI", size=9, color="6B7C8A")
    ws["A4"] = f"Parecer: {c.classificacao}"
    ws["A4"].font = Font(name="Segoe UI", size=12, bold=True, color=HEX[c.cor])
    ws["A5"] = c.diagnostico
    linha = 7
    for rot, val, fmt in (("Valor máximo global", c.valor_maximo_global, MO), ("Valor total dos custos", c.custo_total, MO),
                          ("Custo de aquisição", c.aquisicao_total, MO), ("Despesas operacionais", c.despesas_total, MO),
                          ("Reserva de contingência", c.contingencia_total, MO),
                          *[(n, v, MO) for n, v in A.grupos_custos(c)],
                          ("Impostos e comissões (lance inicial)", c.impostos_total + c.comissao_total, MO),
                          ("Garantias recuperáveis (fora do custo)", c.recuperaveis_total, MO),
                          ("Capital de giro estimado", c.capital_giro_total, MO),
                          ("Valor inicial recomendado da proposta", c.inicial_total, MO),
                          ("Valor intermediário", c.intermediario_total, MO),
                          ("Valor mínimo global recomendado", c.minimo_total, MO),
                          ("Ponto de equilíbrio", c.equilibrio_total, MO), ("Impostos estimados", c.impostos_total, MO),
                          ("Lucro estimado", c.lucro_total, MO),
                          ("Margem ponderada", None if c.margem_ponderada is None else c.margem_ponderada / CEM, PC),
                          ("Desconto máximo (R$)", c.desconto_max, MO),
                          ("Percentual máximo de desconto", None if c.desconto_max_pct is None else c.desconto_max_pct / CEM, PC),
                          ("Recomendados", ", ".join(c.viaveis) or "—", None),
                          ("Com riscos/ressalvas", ", ".join(c.com_riscos) or "—", None),
                          ("Não recomendados", ", ".join(c.nao_recomendados) or "—", None),
                          ("Dados insuficientes", ", ".join(c.inconclusivos) or "—", None)):
        ws.cell(row=linha, column=1, value=rot).font = f_b
        cel = ws.cell(row=linha, column=2, value=val)
        cel.font = f_n
        if fmt:
            cel.number_format = fmt
        linha += 1
    linha += 1
    ws.cell(row=linha, column=1, value="Premissas financeiras").font = f_b
    for t in A.premissas_texto(analise.premissas):
        linha += 1
        ws.cell(row=linha, column=1, value="• " + t).font = f_n
    if ia:
        linha += 2
        ws.cell(row=linha, column=1, value=f"Justificativa da IA ({ia['modelo']})").font = f_b
        dd = ia["dados"]
        textos_ia = [dd.get("resumo_executivo") or dd.get("parecer_viabilidade") or "",
                     dd.get("justificativa_parecer") or "", dd.get("conclusao_executiva") or ""]
        for t in [x for x in textos_ia if x]:
            linha += 1
            cel = ws.cell(row=linha, column=1, value=t)
            cel.alignment = Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=linha, start_column=1, end_row=linha, end_column=4)
            ws.row_dimensions[linha].height = 75
    linha += 2
    ws.cell(row=linha, column=1, value=A.AVISO_HUMANO).font = Font(name="Segoe UI", size=9, italic=True, color="7A5B00")
    ws.column_dimensions["A"].width = 40
    ws.column_dimensions["B"].width = 60

    # Estratégia
    we = wb.create_sheet("Estratégia de lances")
    we["A1"] = f"Estratégia de lances — Licitação {lic['numero']} — {data}"
    we["A1"].font = f_tit
    for col, t in enumerate(CABECALHO, start=1):
        cel = we.cell(row=3, column=col, value=t)
        cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=AZUL)
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    we.row_dimensions[3].height = 34
    pcts = {11, 14, 15, 23, 26}
    textos = {1, 2, 4, 27, 28}
    for r, u in enumerate(linhas_estrategia(analise), start=4):
        for col, v in enumerate(_valores(u), start=1):
            if col in pcts and v is not None:
                v = v / CEM
            cel = we.cell(row=r, column=col, value=v)
            cel.font = Font(name="Segoe UI", size=9, bold=u.tipo != "item", color=HEX[u.cor] if col == 27 else "243746")
            cel.fill = PatternFill("solid", fgColor=FUNDO[u.cor])
            if col in pcts:
                cel.number_format = PC
            elif col == 3:
                cel.number_format = "#,##0.####"
            elif col not in textos:
                cel.number_format = MO
            if col in (2, 28):
                cel.alignment = Alignment(wrap_text=True, vertical="top")
    larguras = [10, 34, 7, 18] + [14] * 22 + [26, 50]
    for i, w in enumerate(larguras, start=1):
        we.column_dimensions[get_column_letter(i)].width = w
    we.freeze_panes = "C4"

    # Composição de custos
    wk = wb.create_sheet("Composição de custos", 2)
    wk["A1"] = f"Composição de custos por item — Licitação {lic['numero']} — {data}"
    wk["A1"].font = f_tit
    for col, t in enumerate(CAB_COMPOSICAO, start=1):
        cel = wk.cell(row=3, column=col, value=t)
        cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=AZUL)
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wk.row_dimensions[3].height = 34
    r = 4
    for vals in linhas_composicao(analise):
        for col, v in enumerate(vals, start=1):
            cel = wk.cell(row=r, column=col, value=v)
            cel.font = Font(name="Segoe UI", size=9, bold=vals[0] == "TOTAL")
            if col > 2:
                cel.number_format = MO
        r += 1
    r += 1
    wk.cell(row=r, column=1, value="Lançamentos considerados em cada item").font = f_b
    r += 1
    for col, t in enumerate(["Item", "Tipo de despesa", "Categoria", "Origem", "Situação", "Valor no item",
                             "% s/ faturamento", "Recuperável"], start=1):
        cel = wk.cell(row=r, column=col, value=t)
        cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=VERDE_P)
    r += 1
    from despesas_calc import NOME_CATEGORIA, NOME_SITUACAO
    for u in analise.itens:
        for ln in u.composicao:
            vals = [u.rotulo, ln["tipo"], NOME_CATEGORIA.get(ln["categoria"], ln["categoria"]), ln["origem"],
                    "Automático (já considerado)" if ln["automatico"] else NOME_SITUACAO.get(ln["situacao"]),
                    ln["valor"], None if ln["pct_faturamento"] is None else ln["pct_faturamento"] / CEM,
                    "Sim" if ln["recuperavel"] else ""]
            for col, v in enumerate(vals, start=1):
                cel = wk.cell(row=r, column=col, value=v)
                cel.font = Font(name="Segoe UI", size=9, color="8A97A3" if ln["automatico"] else "243746")
                if col == 6:
                    cel.number_format = MO
                elif col == 7:
                    cel.number_format = PC
            r += 1
    for i, w in enumerate([10, 34, 30, 15, 22, 15, 15, 15, 15, 15, 15, 16, 16, 18, 16, 16], start=1):
        wk.column_dimensions[get_column_letter(i)].width = w
    wk.freeze_panes = "C4"

    # Cenários de margem (10/20/30 %)
    wm = wb.create_sheet("Cenários de margem", 3)
    wm["A1"] = f"Cenários automáticos de margem — Licitação {lic['numero']} — {data}"
    wm["A1"].font = f_tit
    wm["A2"] = ("Preço = custo completo ÷ (1 − impostos − comissões − margem). Verde: dentro do teto; "
                "vermelho: acima do teto; cinza: dados essenciais pendentes (nenhum valor é estimado).")
    wm["A2"].font = Font(name="Segoe UI", size=9, color="6B7C8A")
    for col, t in enumerate(CAB_MARGENS, start=1):
        cel = wm.cell(row=4, column=col, value=t)
        cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=AZUL)
        cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wm.row_dimensions[4].height = 34
    for r, (u, corm, vals) in enumerate(linhas_margens(analise), start=5):
        for col, v in enumerate(vals, start=1):
            if col in (8, 13, 15) and v is not None:
                v = v / CEM
            cel = wm.cell(row=r, column=col, value=v)
            destaque = col in (9, 10, 13, 14)
            cel.font = Font(name="Segoe UI", size=9, bold=u.tipo != "item" or destaque,
                            color=HEX[corm] if destaque else "243746")
            if destaque:
                cel.fill = PatternFill("solid", fgColor=FUNDO[corm])
            if col in (8, 13, 15):
                cel.number_format = PC
            elif col == 3:
                cel.number_format = "#,##0.####"
            elif col not in (1, 2, 14):
                cel.number_format = MO
    for i, w in enumerate([10, 34, 7] + [15] * 10 + [26, 16], start=1):
        wm.column_dimensions[get_column_letter(i)].width = w
    wm.freeze_panes = "C5"

    # Logística e deslocamento
    ll = linhas_logistica(lic)
    if ll:
        wl = wb.create_sheet("Logística", 4)
        wl["A1"] = f"Logística e deslocamento — Licitação {lic['numero']} — {data}"
        wl["A1"].font = f_tit
        wl["A2"] = ("Distâncias rodoviárias (consultadas no serviço de rotas ou digitadas). Os custos já estão na "
                    "composição de custos e nos lances; não somar de novo.")
        wl["A2"].font = Font(name="Segoe UI", size=9, color="6B7C8A")
        for col, t in enumerate(CAB_LOGISTICA, start=1):
            cel = wl.cell(row=4, column=col, value=t)
            cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=AZUL)
            cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        for r, vals in enumerate(ll, start=5):
            for col, v in enumerate(vals, start=1):
                cel = wl.cell(row=r, column=col, value=v)
                cel.font = f_b if vals[0] == "TOTAL" else f_n
                if col in (11, 12):
                    cel.number_format = MO
                elif col in (5, 8):
                    cel.number_format = "#,##0.0"
        for i, w in enumerate([22, 24, 24, 16, 9, 8, 9, 10, 16, 22, 15, 15, 50], start=1):
            wl.column_dimensions[get_column_letter(i)].width = w
        wl.freeze_panes = "A5"

    # Cenários
    wc = wb.create_sheet("Cenários")
    cab = ["Unidade", "Aumento de custos", "Custo completo", "Lucro (lance inicial)", "Margem", "Novo lance mínimo",
           "Novo desconto máx.", "Desconto %", "Classificação"]
    for col, t in enumerate(cab, start=1):
        cel = wc.cell(row=1, column=col, value=t)
        cel.font, cel.fill = f_cab, PatternFill("solid", fgColor=AZUL)
        wc.column_dimensions[get_column_letter(col)].width = 18
    r = 2
    for u, cens in [(x.rotulo, x.cenarios) for x in analise.unidades] + [("Consolidado", c.cenarios)]:
        for cen in cens:
            vals = [u, cen.aumento_pct / CEM, cen.custo_completo, cen.lucro,
                    None if cen.margem is None else cen.margem / CEM, cen.minimo_total, cen.desconto_max,
                    None if cen.desconto_max_pct is None else cen.desconto_max_pct / CEM, cen.classificacao]
            for col, v in enumerate(vals, start=1):
                cel = wc.cell(row=r, column=col, value=v)
                cel.font = f_n
                cel.fill = PatternFill("solid", fgColor=FUNDO[cen.cor])
                cel.number_format = PC if col in (2, 5, 8) else (MO if col in (3, 4, 6, 7) else "General")
            r += 1

    # Parecer completo
    wp = wb.create_sheet("Parecer")
    r = 1
    for titulo, linhas in A.gerar_relatorio(lic, analise, ia, data):
        wp.cell(row=r, column=1, value=titulo).font = Font(name="Segoe UI", size=11, bold=True, color=AZUL)
        r += 1
        for t in linhas:
            cel = wp.cell(row=r, column=1, value=t)
            cel.font = f_n
            cel.alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        r += 1
    wp.column_dimensions["A"].width = 160

    for planilha in wb.worksheets:
        planilha.sheet_view.showGridLines = False
        planilha.page_setup.orientation = "landscape"
        planilha.sheet_properties.pageSetUpPr.fitToPage = True
        planilha.page_setup.fitToHeight = 0
    destino = destino or _arquivo(lic, "xlsx")
    creditos.propriedades_excel(wb, "Relatório estratégico AtivaLICITEI")
    wb.save(destino)
    return destino


# ==========================================================================
# PDF (ReportLab)
# ==========================================================================

def _registrar_fontes():
    """Usa Segoe UI do Windows se disponível (acentos e símbolos); senão Helvetica."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pasta = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    candidatos = [("Segoe", os.path.join(pasta, "segoeui.ttf"), os.path.join(pasta, "segoeuib.ttf")),
                  ("DejaVu", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    for nome, normal, negrito in candidatos:
        if os.path.exists(normal) and os.path.exists(negrito):
            try:
                pdfmetrics.registerFont(TTFont(nome, normal))
                pdfmetrics.registerFont(TTFont(nome + "-B", negrito))
                return nome, nome + "-B"
            except Exception:  # noqa: BLE001
                continue
    return "Helvetica", "Helvetica-Bold"


def exportar_pdf(lic, analise, ia=None, destino=None) -> str:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)
    from xml.sax.saxutils import escape

    fonte, negrito = _registrar_fontes()
    cor = lambda h: colors.HexColor("#" + h)  # noqa: E731
    st_t = ParagraphStyle("t", fontName=negrito, fontSize=16, leading=20, textColor=cor(AZUL), spaceAfter=2)
    st_s = ParagraphStyle("s", fontName=fonte, fontSize=8.5, textColor=cor("6B7C8A"), spaceAfter=6)
    st_h = ParagraphStyle("h", fontName=negrito, fontSize=11, textColor=cor(AZUL), spaceBefore=8, spaceAfter=4)
    st_n = ParagraphStyle("n", fontName=fonte, fontSize=8.5, leading=11, alignment=TA_LEFT)
    st_c = ParagraphStyle("c", fontName=fonte, fontSize=6.8, leading=8.2)
    st_cb = ParagraphStyle("cb", parent=st_c, fontName=negrito, textColor=colors.white)
    data = datetime.now().strftime("%d/%m/%Y %H:%M")
    c = analise.consolidado

    destino = destino or _arquivo(lic, "pdf")
    doc = SimpleDocTemplate(destino, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=14 * mm, title=f"Relatório estratégico {lic['numero']}",
                            author="AtivaLICITEI", creator=f"AtivaLICITEI — {creditos.DESENVOLVEDOR}")
    P = lambda t, s=st_n: Paragraph(escape(str(t)), s)  # noqa: E731
    h = []
    logo = os.path.join(database.ASSETS_DIR, "logo_original.png")
    if os.path.exists(logo):
        from reportlab.platypus import Image
        img = Image(logo, width=48 * mm, height=16 * mm)
        img.hAlign = "LEFT"
        h.append(img)
    h.append(P("Relatório Estratégico de Participação e Lances", st_t))
    h.append(P(f"Licitação {lic['numero']} · {lic['orgao'] or ''} · {lic['objeto'] or ''} · Análise em {data} · "
               f"versão dos dados {analise.versao_dados} · USO INTERNO — Ativa Soluções Tech", st_s))
    selo = Table([[P(f"PARECER: {c.classificacao}", ParagraphStyle("d", fontName=negrito, fontSize=12, leading=15,
                                                                      textColor=colors.white)),
                   P(c.diagnostico, ParagraphStyle("dd", fontName=fonte, fontSize=9))]],
                 colWidths=[70 * mm, None])
    selo.setStyle(TableStyle([("BACKGROUND", (0, 0), (0, 0), cor(HEX[c.cor])), ("BACKGROUND", (1, 0), (1, 0), cor(FUNDO[c.cor])),
                              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                              ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    h += [selo, Spacer(1, 6)]

    resumo = [("Valor máximo global", fmt_moeda(c.valor_maximo_global)), ("Custos totais", fmt_moeda(c.custo_total)),
              ("Proposta inicial", fmt_moeda(c.inicial_total)), ("Valor mínimo global", fmt_moeda(c.minimo_total)),
              ("Ponto de equilíbrio", fmt_moeda(c.equilibrio_total)), ("Lucro estimado", fmt_moeda(c.lucro_total)),
              ("Margem ponderada", fmt_pct(c.margem_ponderada)),
              ("Desconto máximo", f"{fmt_moeda(c.desconto_max)} ({fmt_pct(c.desconto_max_pct)})")]
    t = Table([[P(k, ParagraphStyle("k", fontName=fonte, fontSize=7.5, textColor=cor("6B7C8A"))) for k, _ in resumo],
               [P(v, ParagraphStyle("v", fontName=negrito, fontSize=10)) for _, v in resumo]])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, cor("DCE3EA")), ("BACKGROUND", (0, 0), (-1, -1), cor("F5F7FA"))]))
    h += [t, Spacer(1, 4)]
    h.append(P("Recomendados: " + (", ".join(c.viaveis) or "—") + "   ·   Com ressalvas: " + (", ".join(c.com_riscos) or "—")
               + "   ·   Não recomendados: " + (", ".join(c.nao_recomendados) or "—") + "   ·   Dados insuficientes: "
               + (", ".join(c.inconclusivos) or "—")))

    # tabela de estratégia
    h.append(P("Estratégia de lances (valores unitários para itens; totais para lotes/global)", st_h))
    cab = ["Item/Lote", "Descrição", "Qtd.", "Fornecedor", "Custo compl. unit.", "Custo compl. total", "Teto",
           "Lance inicial", "Lance ideal", "Competitivo", "Intermediário", "Mínimo autorizado", "Equilíbrio",
           "Desc. máx.", "Lucro (inicial)", "Margem", "Parecer"]
    dados = [[P(x, st_cb) for x in cab]]
    estilos = [("BACKGROUND", (0, 0), (-1, 0), cor(AZUL)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
               ("GRID", (0, 0), (-1, -1), 0.25, cor("DCE3EA")), ("LEFTPADDING", (0, 0), (-1, -1), 3),
               ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    for i, u in enumerate(linhas_estrategia(analise), start=1):
        un = u.tipo == "item"
        g = lambda campo: fmt_moeda(getattr(u, f"{campo}_unit" if un else f"{campo}_total"))  # noqa: E731
        dados.append([P(x, st_c) for x in (
            u.rotulo, u.descricao, fmt_qtd(u.quantidade) if un else "", u.fornecedor if un else "",
            fmt_moeda(u.custo_completo_unit) if un else "", fmt_moeda(u.custo_completo_total),
            fmt_moeda(u.teto_unit if un else u.teto_total), g("inicial") + (" (teto)" if un and u.inicial_limitado_teto else ""),
            g("lance_ideal") + (" (acima do teto)" if u.lance_ideal_situacao.startswith("inviável") else ""),
            g("lance_competitivo") + (" (acima do teto)" if u.lance_competitivo_situacao.startswith("inviável") else ""),
            g("intermediario"), g("minimo"), g("equilibrio"),
            f"{fmt_moeda(u.desconto_max)} ({fmt_pct(u.desconto_max_pct)})", fmt_moeda(u.lucro_total),
            fmt_pct(u.margem_efetiva), u.classificacao)])
        estilos.append(("BACKGROUND", (0, i), (-1, i), cor(FUNDO[u.cor])))
        estilos.append(("LINEBEFORE", (0, i), (0, i), 3, cor(HEX[u.cor])))
    larg = [12, 24, 8, 16, 15, 16, 16, 16, 16, 16, 15, 17, 15, 20, 16, 11, 22]   # soma 271 mm (A4 paisagem útil 273)
    larg = [x * mm for x in larg]
    tab = Table(dados, colWidths=larg, repeatRows=1)
    tab.setStyle(TableStyle(estilos))
    h.append(tab)
    legenda = "   ".join(f'<font color="#{HEX[k]}">■</font> {escape(V.SIGNIFICADO_COR[k])}'
                           for k in (V.VERDE, V.AMARELO, V.LARANJA, V.VERMELHO, V.CINZA))
    h.append(Paragraph(legenda, st_s))

    # composição de custos por item
    h.append(P("Composição de custos por item (custo completo = aquisição + despesas + contingência; "
               "garantias recuperáveis ficam fora do custo)", st_h))
    cabc = ["Item", "Aquisição", "Participação", "Aquis. compl.", "Operacional", "Administrativa", "Tributos R$",
            "Financeira", "Total despesas", "Contingência", "Custo completo", "Custo unit.", "Imp. + comissões",
            "Recuperáveis", "Capital de giro"]
    dc = [[P(x, st_cb) for x in cabc]]
    ec = [("BACKGROUND", (0, 0), (-1, 0), cor(AZUL)), ("GRID", (0, 0), (-1, -1), 0.25, cor("DCE3EA")),
          ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    for i, v in enumerate(linhas_composicao(analise), start=1):
        st = ParagraphStyle(f"cc{i}", parent=st_c, fontName=negrito) if v[0] == "TOTAL" else st_c
        dc.append([P(v[0], st)] + [P(fmt_moeda(x) if x is not None else "", st) for x in v[2:]])
        if i % 2 == 0:
            ec.append(("BACKGROUND", (0, i), (-1, i), cor("F5F7FA")))
    tc = Table(dc, colWidths=[16 * mm] + [18.2 * mm] * 14, repeatRows=1)
    tc.setStyle(TableStyle(ec))
    h.append(tc)

    # cenários de margem
    lm = linhas_margens(analise)
    if lm:
        h.append(P("Cenários automáticos de margem (preço = custo completo ÷ (1 − impostos − comissões − margem); "
                   "verde = dentro do teto, vermelho = acima do teto)", st_h))
        cabm = ["Item/Lote", "Descrição", "Custo compl. unit.", "Custo compl. total", "Teto unit.", "Teto total",
                "Margem", "Lance unit.", "Lance total", "Lucro unit.", "Lucro total", "Desc. s/ teto", "Situação",
                "Margem do lance informado"]
        dm = [[P(x, st_cb) for x in cabm]]
        em = [("BACKGROUND", (0, 0), (-1, 0), cor(AZUL)), ("VALIGN", (0, 0), (-1, -1), "TOP"),
              ("GRID", (0, 0), (-1, -1), 0.25, cor("DCE3EA")), ("LEFTPADDING", (0, 0), (-1, -1), 3),
              ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        for i, (u, corm, v) in enumerate(lm, start=1):
            st_v = ParagraphStyle(f"m{i}", parent=st_c, fontName=negrito, textColor=cor(HEX[corm]))
            dm.append([P(v[0], st_c), P(v[1], st_c)] + [P(fmt_moeda(x) if x is not None else "", st_c) for x in v[3:7]]
                      + [P(fmt_pct(v[7]), st_c), P(fmt_moeda(v[8]) if v[8] is not None else "", st_v),
                         P(fmt_moeda(v[9]), st_v), P(fmt_moeda(v[10]) if v[10] is not None else "", st_c),
                         P(fmt_moeda(v[11]), st_c), P(fmt_pct(v[12]), st_v), P(v[13], st_v),
                         P(fmt_pct(v[14]) if v[14] is not None else "", st_c)])
            em.append(("BACKGROUND", (7, i), (8, i), cor(FUNDO[corm])))
            em.append(("BACKGROUND", (11, i), (12, i), cor(FUNDO[corm])))
            em.append(("LINEBEFORE", (0, i), (0, i), 3, cor(HEX[corm])))
        lw = [14, 30, 19, 21, 20, 21, 12, 19, 21, 17, 20, 14, 22, 15]
        lw = [x * mm for x in lw]
        tm = Table(dm, colWidths=lw, repeatRows=1)
        tm.setStyle(TableStyle(em))
        h.append(tm)

    # logística e deslocamento
    ll = linhas_logistica(lic)
    if ll:
        h.append(P("Logística e deslocamento (distância rodoviária; custos já incluídos na composição)", st_h))
        cabl = ["Finalidade", "Origem", "Destino", "Aplicação", "Km ida", "Ret.", "Viagens", "Km total", "Veículo",
                "Fonte", "Custo/viagem", "Custo total", "Pendências"]
        dl = [[P(x, st_cb) for x in cabl]]
        el = [("BACKGROUND", (0, 0), (-1, 0), cor(AZUL)), ("GRID", (0, 0), (-1, -1), 0.25, cor("DCE3EA")),
              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3),
              ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        for i, v in enumerate(ll, start=1):
            st = ParagraphStyle(f"lg{i}", parent=st_c, fontName=negrito) if v[0] == "TOTAL" else st_c
            num = lambda x, c=1: "" if x is None else fmt_numero(x, c)  # noqa: E731
            dl.append([P(str(v[0]), st), P(v[1], st), P(v[2], st), P(v[3], st),
                       P(num(v[4]), st), P(v[5], st), P(num(v[6], 0), st), P(num(v[7]), st), P(v[8], st),
                       P(v[9], st), P(fmt_moeda(v[10]) if v[10] is not None else "", st),
                       P(fmt_moeda(v[11]) if v[11] is not None else "pendente", st), P(v[12], st)])
            if i % 2 == 0:
                el.append(("BACKGROUND", (0, i), (-1, i), cor("F5F7FA")))
        tl = Table(dl, colWidths=[x * mm for x in (24, 24, 26, 20, 13, 9, 14, 15, 20, 22, 21, 20, 42)], repeatRows=1)
        tl.setStyle(TableStyle(el))
        h.append(tl)

    # parecer completo
    for titulo, linhas in A.gerar_relatorio(lic, analise, ia, data):
        bloco = [P(titulo, st_h)] + [P(x) for x in linhas if x is not None]
        h.append(KeepTogether(bloco[:6]))
        h += bloco[6:]

    def rodape(canvas, doc_):
        canvas.saveState()
        canvas.setFont(fonte, 7)
        canvas.setFillColor(cor("6B7C8A"))
        canvas.drawString(12 * mm, 7 * mm, "AtivaLICITEI — uso interno. " + A.AVISO_HUMANO[:150])
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 7 * mm, f"Página {doc_.page}")
        canvas.drawString(12 * mm, 3.8 * mm, f"Sistema AtivaLICITEI · {creditos.COPYRIGHT} · {creditos.SITE_CURTO}")
        canvas.restoreState()
    doc.build(h, onFirstPage=rodape, onLaterPages=rodape)
    return destino
