"""Resumo em PDF de uma contratação consultada no Radar Licitei.

Somente dados oficiais já disponíveis; não inclui credenciais, pareceres da IA,
preços internos ou anexos originais. A fila do WhatsApp conserva o arquivo para
eventuais novas tentativas de envio.
"""
from datetime import datetime
from pathlib import Path
import os
import tempfile
from xml.sax.saxutils import escape

import database
import radar_api as R
import radar_dados as D
from calculos import de_db, fmt_moeda, fmt_qtd


def _data(valor):
    if not valor:
        return "Não informado"
    try:
        dt = datetime.fromisoformat(valor)
        return dt.strftime("%d/%m/%Y %H:%M" if len(valor) > 10 else "%d/%m/%Y")
    except (TypeError, ValueError):
        return str(valor)


def gerar(reg, itens, docs, pasta=None, agora=None):
    """Gera um arquivo único e durável; exclui o incompleto em caso de erro."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    agora = agora or datetime.now()
    pasta = Path(pasta or Path(database.EXPORT_DIR) / "radar")
    pasta.mkdir(parents=True, exist_ok=True)
    prefixo = "licitacao_" + "".join(c for c in str(reg.get("numero_controle") or "")
                                   if c.isascii() and (c.isalnum() or c in "-_"))[:60] + "_"
    fd, caminho = tempfile.mkstemp(prefix=prefixo, suffix=".pdf", dir=pasta)
    os.close(fd)
    estilos = getSampleStyleSheet()
    estilos.add(ParagraphStyle("SecaoRadar", parent=estilos["Heading2"], textColor=colors.HexColor("#087E83"),
                               spaceBefore=12, spaceAfter=5))
    estilos["Title"].textColor = colors.HexColor("#142D3B")
    estilos["BodyText"].leading = 14
    historia = []

    def texto(valor, estilo="BodyText"):
        return Paragraph(escape(str(valor if valor not in (None, "") else "Não informado")).replace("\n", "<br/>"),
                         estilos[estilo])

    def campo(titulo, valor):
        historia.append(texto(f"{titulo}: {valor if valor not in (None, '') else 'Não informado'}"))

    def secao(titulo):
        historia.append(texto(titulo, "SecaoRadar"))

    try:
        historia += [texto("AtivaLICITEI | Radar Licitei", "Title"),
                     texto(D.numero_edital(reg), "Heading1"),
                     texto(f"Resumo informativo gerado em {agora:%d/%m/%Y às %H:%M}. "
                           "Não substitui o edital original. Consulte a fonte oficial para confirmar prazos e valores."),
                     Spacer(1, 6)]
        secao("Dados da contratação")
        for titulo, valor in (
            ("Número PNCP", reg.get("numero_controle")), ("Órgão", reg.get("orgao")),
            ("Unidade compradora", reg.get("unidade")), ("Modalidade", reg.get("modalidade")),
            ("Local", f"{reg.get('municipio') or '—'}/{reg.get('uf') or '—'}"),
            ("Situação", R.classificar_situacao(reg, agora)),
            ("Modo de disputa", reg.get("modo_disputa")), ("Fonte", reg.get("fonte")),
            ("Valor estimado", fmt_moeda(de_db(reg.get("valor_estimado")), "Não informado")),
            ("Portal oficial", R.link_portal(reg) or reg.get("link_origem")),
            ("Última consulta de itens e documentos", _data(reg.get("detalhes_em"))),
        ):
            campo(titulo, valor)
        secao("Objeto da contratação")
        historia.append(texto(reg.get("objeto")))
        secao("Cronograma")
        for titulo, chave in (("Publicação", "data_publicacao"), ("Abertura de propostas", "data_abertura"),
                              ("Encerramento das propostas", "data_encerramento")):
            campo(titulo, _data(reg.get(chave)))
        secao(f"Itens disponíveis ({len(itens)})")
        if not itens:
            historia.append(texto("Nenhum item disponível na consulta local."))
        for item in itens:
            historia.append(texto(f"Item {item.get('numero_item', '—')} — {item.get('descricao') or 'Sem descrição'}"))
            campo("Quantidade / unidade", f"{fmt_qtd(de_db(item.get('quantidade')), 'Não informada')} "
                                         f"{item.get('unidade') or ''}")
            campo("Valor unitário / total oficiais", f"{fmt_moeda(de_db(item.get('valor_unitario')), 'Não informado')} / "
                                                  f"{fmt_moeda(de_db(item.get('valor_total')), 'Não informado')}")
            historia.append(Spacer(1, 5))
        secao(f"Documentos disponíveis ({len(docs)})")
        if not docs:
            historia.append(texto("Nenhum documento disponível na consulta local."))
        for doc in docs:
            estado = "" if doc.get("ativo", 1) else " (inativo)"
            historia.append(texto(f"{doc.get('titulo') or 'Documento sem título'}{estado}"
                                  f" — {doc.get('tipo') or 'Tipo não informado'}"))
        historia.append(texto("Os anexos originais não fazem parte deste resumo. Consulte o portal oficial.", "Italic"))

        def rodape(canvas, doc):
            canvas.setFont("Helvetica", 8)
            canvas.setFillColor(colors.HexColor("#6B7C8A"))
            canvas.drawString(36, 26, "AtivaLICITEI — Radar Licitei")
            canvas.drawRightString(A4[0] - 36, 26, f"Página {doc.page}")

        SimpleDocTemplate(caminho, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=36,
                          bottomMargin=42).build(historia, onFirstPage=rodape, onLaterPages=rodape)
    except Exception:
        Path(caminho).unlink(missing_ok=True)
        raise
    return caminho


def enfileirar(reg, itens, docs, numero, cancelar=None, pasta=None):
    """Valida a integração e destinatário e registra o PDF no mecanismo de envio existente."""
    import whatsapp_dados as WD

    cfg = WD.configuracao()
    if not (cfg.ativo and cfg.url and cfg.instancia and cfg.tem_chave):
        raise RuntimeError("Configure a conexão em WhatsApp Connect.")
    if not WD.autorizado(numero):
        raise RuntimeError("Número não autorizado.")
    if cancelar is not None and cancelar.is_set():
        raise RuntimeError("Operação cancelada.")
    caminho = gerar(reg, itens, docs, pasta)
    try:
        if cancelar is not None and cancelar.is_set():
            raise RuntimeError("Operação cancelada.")
        mid, motivo = WD.enfileirar_documento(numero, caminho,
            f"AtivaLICITEI — {D.numero_edital(reg)} · Resumo da licitação", origem="radar")
        if not mid:
            raise RuntimeError(motivo)
        return mid
    except Exception:
        Path(caminho).unlink(missing_ok=True)
        raise
