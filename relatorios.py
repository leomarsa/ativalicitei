"""
relatorios.py - Exportação e importação de planilhas Excel (OpenPyXL).
"""

import os
import re
import unicodedata
from datetime import datetime
from decimal import Decimal

import cotacoes
import creditos
import database
import fornecedores
import licitacoes
from calculos import CEM, ErroValor, parse_decimal, resumir_licitacao

MOEDA = '"R$" #,##0.00;[Red]-"R$" #,##0.00'
PCT = '0.00%;[Red]-0.00%'
QTD = '#,##0.####'

AZUL = "142D3B"
VERDE = "087E83"
_CARREGADO = False


def _carregar_openpyxl():
    """Importa o OpenPyXL (e o NumPy que ele arrasta) só na primeira exportação/importação.

    Antes o import acontecia na abertura do programa e custava cerca de 1 s no Windows."""
    global _CARREGADO, Workbook, load_workbook, Alignment, Border, Font, PatternFill, Side, get_column_letter
    global F_TITULO, F_SUB, F_CAB, F_NORMAL, F_NEGRITO, P_CAB, P_ALT, P_TOTAL, P_ALERTA, P_PENDENTE, P_MENOR, BORDA
    if _CARREGADO:
        return
    from openpyxl import Workbook, load_workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    F_TITULO = Font(name="Segoe UI", size=14, bold=True, color=AZUL)
    F_SUB = Font(name="Segoe UI", size=10, color="6B7C8A")
    F_CAB = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
    F_NORMAL = Font(name="Segoe UI", size=10)
    F_NEGRITO = Font(name="Segoe UI", size=10, bold=True)
    P_CAB = PatternFill("solid", fgColor=AZUL)
    P_ALT = PatternFill("solid", fgColor="F2F6F9")
    P_TOTAL = PatternFill("solid", fgColor="E3F1F1")
    P_ALERTA = PatternFill("solid", fgColor="FDECEC")
    P_PENDENTE = PatternFill("solid", fgColor="FFF7E6")
    P_MENOR = PatternFill("solid", fgColor="EAF6EF")
    BORDA = Border(bottom=Side(style="thin", color="DCE3EA"))
    _CARREGADO = True


def _pct(valor):
    """Percentual (15) -> fração (0,15) para o formato % do Excel."""
    return None if valor is None else valor / CEM


def _nome_arquivo(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9_-]+", "_", texto).strip("_") or "licitacao"


def _cabecalho(ws, linha, titulos, larguras):
    for col, (titulo, larg) in enumerate(zip(titulos, larguras), start=1):
        c = ws.cell(row=linha, column=col, value=titulo)
        c.font, c.fill = F_CAB, P_CAB
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = larg
    ws.row_dimensions[linha].height = 32


def _titulo(ws, lic, subtitulo):
    ws["A1"] = f"AtivaLICITEI — {subtitulo}"
    ws["A1"].font = F_TITULO
    ws["A2"] = f"Licitação {lic['numero']} · {lic['orgao'] or ''}".strip(" ·")
    ws["A2"].font = F_NEGRITO
    ws["A3"] = (f"Objeto: {lic['objeto'] or '—'}   |   Gerado em {datetime.now():%d/%m/%Y %H:%M} "
                f"por {database.obter_config('empresa', 'Ativa Soluções Tech')}")
    ws["A3"].font = F_SUB


def _escrever_linha(ws, linha, valores, formatos, preenchimento=None):
    for col, (v, fmt) in enumerate(zip(valores, formatos), start=1):
        c = ws.cell(row=linha, column=col, value=v)
        c.font = F_NORMAL
        c.border = BORDA
        if fmt:
            c.number_format = fmt
        if preenchimento:
            c.fill = preenchimento
        if fmt in (MOEDA, PCT, QTD):
            c.alignment = Alignment(horizontal="right")


def exportar_licitacao(licitacao_id, destino=None) -> str:
    """Gera a planilha completa da licitação. Retorna o caminho do arquivo."""
    _carregar_openpyxl()
    lic = licitacoes.obter(licitacao_id)
    itens = cotacoes.listar_itens(licitacao_id)
    calc = [(it, cotacoes.calcular(it)) for it in itens]
    resumo = resumir_licitacao([(it["numero_item"], r) for it, r in calc], lic["valor_maximo_global"])

    wb = Workbook()

    # ------------------------------------------------------------ Mapa de cotação
    ws = wb.active
    ws.title = "Mapa de cotação"
    _titulo(ws, lic, "Mapa de cotação")
    titulos = ["Item", "Descrição", "Unid.", "Qtd.", "Teto unitário", "Teto total",
               "Fornecedor 1", "Cotação 1", "Fornecedor 2", "Cotação 2", "Fornecedor 3", "Cotação 3",
               "Menor preço", "Fornecedor escolhido", "Valor unit. aquisição", "Custo de aquisição",
               "Despesas adicionais", "Custo operacional", "Impostos %", "Margem desejada %", "Margem mínima %",
               "Venda unitária", "Venda total", "Impostos R$", "Lucro estimado", "Margem efetiva",
               "Preço mínimo unit.", "Preço equilíbrio unit.", "Status"]
    larg = [7, 40, 7, 8, 15, 16, 20, 14, 20, 14, 20, 14, 14, 22, 15, 16, 15, 16, 10, 10, 10, 15, 16, 14, 16, 11,
            15, 15, 18]
    fmts = [None, None, None, QTD, MOEDA, MOEDA, None, MOEDA, None, MOEDA, None, MOEDA, MOEDA, None, MOEDA, MOEDA,
            MOEDA, MOEDA, PCT, PCT, PCT, MOEDA, MOEDA, MOEDA, MOEDA, PCT, MOEDA, MOEDA, None]
    LC = 5
    _cabecalho(ws, LC, titulos, larg)
    linha = LC + 1
    for n, (it, r) in enumerate(calc):
        cot = it["cotacoes"]
        if r.aquisicao_manual:
            escolhido = "Aquisição manual"
        elif r.idx_usado is not None:
            escolhido = cot[r.idx_usado]["fornecedor_nome"] or f"Fornecedor {r.idx_usado + 1}"
        else:
            escolhido = ""
        p = it["preco"]
        valores = [it["numero_item"], it["descricao"], it["unidade"], it["quantidade"], it["valor_max_unit"],
                   r.teto_total,
                   cot[0]["fornecedor_nome"], cot[0]["preco_unit"], cot[1]["fornecedor_nome"], cot[1]["preco_unit"],
                   cot[2]["fornecedor_nome"], cot[2]["preco_unit"], r.menor_preco, escolhido, r.preco_compra_unit,
                   r.compra_total, r.despesas if r.despesas_informadas else None, r.custo_total,
                   _pct(p["impostos_pct"]), _pct(p["margem_pct"]), _pct(p["margem_minima_pct"]),
                   r.venda_unit, r.venda_total, r.impostos_valor, r.lucro, _pct(r.margem_efetiva),
                   r.minimo_unit, r.equilibrio_unit, r.situacao]
        if r.situacao in ("Prejuízo", "Acima do teto", "Inviável (mín. > teto)", "Erro nos dados"):
            fundo = P_ALERTA
        elif r.situacao != "OK":
            fundo = P_PENDENTE
        else:
            fundo = P_ALT if n % 2 else None
        _escrever_linha(ws, linha, valores, fmts, fundo)
        ws.cell(row=linha, column=2).alignment = Alignment(wrap_text=True, vertical="top")
        if r.idx_menor is not None:
            ws.cell(row=linha, column=8 + 2 * r.idx_menor).fill = P_MENOR
            ws.cell(row=linha, column=8 + 2 * r.idx_menor).font = Font(name="Segoe UI", size=10, bold=True,
                                                                       color="188658")
        linha += 1
    # Totais
    soma = {6: resumo.soma_tetos, 16: sum((r.compra_total for _, r in calc if r.compra_total is not None), Decimal(0)),
            17: sum((r.despesas for _, r in calc if r.despesas_informadas), Decimal(0)),
            18: resumo.custo_total, 23: resumo.venda_total,
            24: sum((r.impostos_valor for _, r in calc if r.impostos_valor is not None), Decimal(0)),
            25: resumo.lucro_total, 26: _pct(resumo.margem_efetiva)}
    ws.cell(row=linha, column=1, value="TOTAL").font = F_NEGRITO
    for col in range(1, len(titulos) + 1):
        c = ws.cell(row=linha, column=col)
        c.fill = P_TOTAL
        if col in soma:
            c.value = soma[col]
            c.number_format = PCT if col == 26 else MOEDA
            c.font = F_NEGRITO
    ws.freeze_panes = ws.cell(row=LC + 1, column=3)
    ws.auto_filter.ref = f"A{LC}:{get_column_letter(len(titulos))}{max(linha - 1, LC)}"

    # ------------------------------------------------------------ Cotações detalhadas
    wc = wb.create_sheet("Cotações detalhadas")
    _titulo(wc, lic, "Cotações detalhadas")
    t2 = ["Item", "Descrição", "Pos.", "Empresa", "CNPJ", "Marca", "Modelo", "Preço unitário", "Preço total",
          "Prazo de entrega", "Condição de pagamento", "Link do produto", "Observações", "Menor?", "Escolhido?"]
    _cabecalho(wc, LC, t2, [7, 34, 6, 24, 20, 14, 18, 15, 16, 16, 20, 36, 30, 9, 10])
    f2 = [None, None, None, None, None, None, None, MOEDA, MOEDA, None, None, None, None, None, None]
    cnpj = {f["nome"]: f["cnpj"] for f in fornecedores.listar()}
    linha = LC + 1
    for it, r in calc:
        for j, c in enumerate(it["cotacoes"]):
            if not c["fornecedor_nome"] and c["preco_unit"] is None:
                continue
            total = None if c["preco_unit"] is None else c["preco_unit"] * it["quantidade"]
            _escrever_linha(wc, linha, [it["numero_item"], it["descricao"], j + 1, c["fornecedor_nome"],
                                        cnpj.get(c["fornecedor_nome"], ""), c["marca"], c["modelo"], c["preco_unit"],
                                        total, c["prazo_entrega"], c["condicao_pagamento"], c["link"],
                                        c["observacoes"], "Sim" if r.idx_menor == j else "",
                                        "Sim" if r.idx_usado == j and not r.aquisicao_manual else ""], f2,
                            P_MENOR if r.idx_menor == j else None)
            linha += 1
    if linha == LC + 1:
        wc.cell(row=linha, column=1, value="Nenhuma cotação registrada.").font = F_SUB
    wc.freeze_panes = wc.cell(row=LC + 1, column=3)

    # ------------------------------------------------------------ Custos
    wk = wb.create_sheet("Custos")
    _titulo(wk, lic, "Composição de custos")
    from despesas_calc import CATEGORIAS
    t3 = (["Item", "Descrição", "Qtd.", "Valor unit. aquisição", "Custo de aquisição"] + [n for _, n in CATEGORIAS]
          + ["% s/ faturamento", "Garantias recuperáveis", "Total despesas", "Custo operacional",
             "Custo operacional unit.", "Pendências de despesas"])
    _cabecalho(wk, LC, t3, [7, 36, 8] + [15] * (len(t3) - 4) + [50])
    f3 = [None, None, QTD] + [MOEDA] * (len(CATEGORIAS) + 2) + [PCT, MOEDA, MOEDA, MOEDA, MOEDA, None]
    linha = LC + 1
    for it, r in calc:
        comp = it.get("composicao")
        cat = comp.por_categoria if comp else {}
        _escrever_linha(wk, linha, [it["numero_item"], it["descricao"], it["quantidade"], r.preco_compra_unit,
                                    r.compra_total, *[cat.get(k) for k, _ in CATEGORIAS],
                                    (comp.pct_faturamento / 100) if comp and comp.pct_faturamento else None,
                                    comp.recuperaveis if comp and comp.recuperaveis else None,
                                    r.despesas if r.despesas_informadas else None,
                                    r.custo_total, r.custo_unit, "; ".join(comp.pendencias) if comp else ""], f3)
        linha += 1

    # ------------------------------------------------------------ Negociação
    wn = wb.create_sheet("Negociação")
    _titulo(wn, lic, "Limites para negociação no pregão")
    t4 = ["Item", "Descrição", "Qtd.", "Teto unitário", "Preço ideal unit.", "Preço mínimo unit.",
          "Preço equilíbrio unit.", "Venda considerada unit.", "Diferença p/ teto unit.", "Margem efetiva", "Status"]
    _cabecalho(wn, LC, t4, [7, 40, 8, 15, 15, 15, 16, 16, 16, 12, 20])
    f4 = [None, None, QTD, MOEDA, MOEDA, MOEDA, MOEDA, MOEDA, MOEDA, PCT, None]
    linha = LC + 1
    for it, r in calc:
        _escrever_linha(wn, linha, [it["numero_item"], it["descricao"], it["quantidade"], it["valor_max_unit"],
                                    r.sugerido_unit, r.minimo_unit, r.equilibrio_unit, r.venda_unit,
                                    r.diferenca_teto_unit, _pct(r.margem_efetiva), r.situacao], f4,
                        P_ALERTA if (r.acima_teto or r.minimo_acima_teto) else None)
        linha += 1

    # ------------------------------------------------------------ Resumo
    wr = wb.create_sheet("Resumo", 0)
    _titulo(wr, lic, "Resumo da licitação")
    dados = [
        ("Número", lic["numero"], None), ("Órgão contratante", lic["orgao"], None),
        ("Município", lic["municipio"], None),
        ("Data de abertura", licitacoes.data_iso_para_br(lic["data_abertura"]), None),
        ("Status", lic["status"], None), ("", None, None),
        ("Valor máximo do edital", resumo.valor_edital, MOEDA),
        ("Soma dos tetos dos itens", resumo.soma_tetos, MOEDA),
        ("Custo total operacional", resumo.custo_total, MOEDA),
        ("Valor total de venda", resumo.venda_total, MOEDA),
        ("Lucro líquido estimado", resumo.lucro_total, MOEDA),
        ("Margem efetiva", _pct(resumo.margem_efetiva), PCT), ("", None, None),
        ("Itens", resumo.total_itens, None), ("Itens com custo apurado", resumo.itens_cotados, None),
        ("Itens com preço formado", resumo.itens_precificados, None),
        ("Itens acima do teto", ", ".join(resumo.itens_acima_teto) or "Nenhum", None),
        ("Itens com prejuízo", ", ".join(resumo.itens_prejuizo) or "Nenhum", None),
    ]
    for i, (rot, val, fmt) in enumerate(dados, start=5):
        a = wr.cell(row=i, column=1, value=rot)
        a.font = F_NEGRITO
        b = wr.cell(row=i, column=2, value=val)
        b.font = F_NORMAL
        if fmt:
            b.number_format = fmt
            b.alignment = Alignment(horizontal="right")
    wr.column_dimensions["A"].width = 30
    wr.column_dimensions["B"].width = 60
    if resumo.venda_acima_edital:
        c = wr.cell(row=len(dados) + 6, column=1, value="ATENÇÃO: o valor total de venda ultrapassa o valor do edital.")
        c.font = Font(name="Segoe UI", size=10, bold=True, color="DC2626")

    for planilha in wb.worksheets:
        planilha.sheet_view.showGridLines = False
        planilha.page_setup.orientation = "landscape"
        planilha.page_setup.fitToWidth = 1
        planilha.sheet_properties.pageSetUpPr.fitToPage = True
        planilha.page_setup.fitToHeight = 0

    if not destino:
        os.makedirs(database.EXPORT_DIR, exist_ok=True)
        destino = os.path.join(database.EXPORT_DIR,
                               f"Cotacao_{_nome_arquivo(lic['numero'])}_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
    creditos.propriedades_excel(wb)
    wb.save(destino)
    return destino


# --------------------------------------------------------------------------
# Importação de itens
# --------------------------------------------------------------------------

def _normalizar(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _tipo_coluna(cab: str):
    c = _normalizar(cab)
    if not c:
        return None
    if "total" in c:
        return None  # teto total é recalculado
    if c in ("item", "n", "no", "num", "numero", "n item", "numero do item", "item n"):
        return "numero_item"
    if "descri" in c or c.startswith("produto") or "especifica" in c or c == "objeto":
        return "descricao"
    if c.startswith("qtd") or c.startswith("quant") or c == "qt":
        return "quantidade"
    if c == "lote" or c.startswith("lote "):
        return "lote"
    if c.startswith("unid") or c in ("und", "un", "um", "u m", "unidade de medida"):
        return "unidade"
    if "teto" in c or "maximo" in c or ("unit" in c and "valor" in c) or "estimado" in c or "referencia" in c:
        return "valor_max_unit"
    return None


def importar_itens(caminho):
    """Lê itens de uma planilha XLSX. Retorna (itens, avisos).

    Procura, nas primeiras 20 linhas de cada aba, um cabeçalho com pelo menos
    'Descrição' e 'Quantidade' (aceita variações como 'Qtd.', 'Teto unitário',
    'Valor máximo unitário', 'Item', 'Unidade').
    """
    _carregar_openpyxl()
    wb = load_workbook(caminho, data_only=True, read_only=True)
    try:
        for ws in wb.worksheets:
            linhas = list(ws.iter_rows(values_only=True))
            for idx, linha in enumerate(linhas[:20]):
                mapa = {}
                for col, cab in enumerate(linha or ()):
                    tipo = _tipo_coluna(cab)
                    if tipo and tipo not in mapa:
                        mapa[tipo] = col
                if "descricao" in mapa and "quantidade" in mapa:
                    return _ler_linhas(linhas[idx + 1:], mapa, idx + 2, ws.title)
    finally:
        wb.close()
    raise ValueError("Não encontrei um cabeçalho com as colunas 'Descrição' e 'Quantidade' na planilha.\n"
                     "Use o modelo em Arquivo › Gerar planilha modelo de importação.")


def _ler_linhas(linhas, mapa, primeira, aba):
    itens, avisos = [], []
    for n, linha in enumerate(linhas, start=primeira):
        valor = lambda k: linha[mapa[k]] if k in mapa and mapa[k] < len(linha) else None  # noqa: E731
        desc = str(valor("descricao") or "").strip()
        if not desc:
            continue
        if _normalizar(desc).startswith(("total", "valor global", "valor maximo global")):
            continue
        erro = None
        try:
            qtd = parse_decimal(valor("quantidade"), "Quantidade")
            teto = parse_decimal(valor("valor_max_unit"), "Teto unitário") if "valor_max_unit" in mapa else None
        except ErroValor as exc:
            erro = str(exc)
        if erro or qtd is None or qtd <= 0:
            avisos.append(f"Aba '{aba}', linha {n}: ignorada ({erro or 'quantidade inválida'}).")
            continue
        num = valor("numero_item")
        if isinstance(num, float) and num.is_integer():
            num = int(num)
        num = str(num).strip() if num not in (None, "") else ""
        if num.isdigit():
            num = f"{int(num):02d}"
        itens.append({"numero_item": num, "descricao": desc, "quantidade": qtd,
                      "unidade": str(valor("unidade") or "un").strip() or "un", "valor_max_unit": teto,
                      "lote": str(valor("lote") or "").strip(), "observacoes": ""})
    if not itens:
        raise ValueError("Nenhum item válido encontrado na planilha.")
    return itens, avisos


def gerar_modelo_importacao(destino=None) -> str:
    _carregar_openpyxl()
    wb = Workbook()
    ws = wb.active
    ws.title = "Itens"
    _cabecalho(ws, 1, ["Item", "Descrição", "Unidade", "Quantidade", "Teto unitário"], [8, 50, 10, 12, 16])
    exemplos = [("01", "Painel interativo móvel 65″", "un", 2, 17920.83),
                ("02", "Painel interativo 86″", "un", 4, 30914.62)]
    for i, ex in enumerate(exemplos, start=2):
        _escrever_linha(ws, i, ex, [None, None, None, QTD, MOEDA])
    destino = destino or os.path.join(database.EXPORT_DIR, "Modelo_importacao_itens.xlsx")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    creditos.propriedades_excel(wb)
    wb.save(destino)
    return destino
