"""Detalhes do Radar: PDF, fila autorizada, navegação e interface (sem serviços externos)."""
import os
from pathlib import Path
import sys
import threading
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apoio_automacao import BaseBanco, CHAVE, URL, Resposta, SessaoFalsa

import radar
import radar_api as R
import radar_dados as D
import radar_pdf

REG = {"numero_controle": "17947581000176-1-000273/2026", "modalidade_id": 6,
       "modalidade": "Pregão eletrônico", "numero_compra": "PRE 108", "ano": 2026,
       "cnpj": "17947581000176", "sequencial": 273, "situacao_id": 1,
       "orgao": "Município de Muriaé", "municipio": "Muriaé", "uf": "MG",
       "unidade": "Secretaria Municipal de Educação", "modo_disputa": "Aberto-Fechado",
       "fonte": "PNCP", "objeto": "Inspeção veicular <escolar> & transporte",
       "data_encerramento": "2026-12-21 12:59:00", "data_publicacao": "2026-12-03 16:04:00",
       "data_abertura": "2026-12-07 00:00:00", "valor_estimado": "0"}
ITENS = [{"numero_item": 1, "descricao": "Inspeção veicular", "quantidade": "10", "unidade": "UN",
          "valor_unitario": "150", "valor_total": "1500", "custo_interno": "CUSTO_INTERNO_PRIVADO"}]
DOCS = [{"titulo": "Edital oficial", "tipo": "Edital", "arquivo_local": "CAMINHO_LOCAL_PRIVADO", "ativo": 1}]


class TestPDFRadar(BaseBanco):
    def test_pdf_dados_oficiais_sem_informacao_interna(self):
        from pypdf import PdfReader
        caminho = radar_pdf.gerar(REG, ITENS, DOCS, self.dir, datetime(2026, 12, 21, 11))
        self.assertTrue(Path(caminho).read_bytes().startswith(b"%PDF"))
        with open(caminho, "rb") as arq:
            texto = " ".join(p.extract_text() for p in PdfReader(arq).pages)
        for trecho in ("PRE 108/2026", "Inspeção veicular <escolar> & transporte", "Muriaé",
                       "21/12/2026 12:59", "R$ 0,00", "R$ 1.500,00", "Edital oficial",
                       "Não substitui o edital original", "Aberta"):
            self.assertIn(trecho, texto)
        self.assertNotIn("CUSTO_INTERNO_PRIVADO", texto)
        self.assertNotIn("CAMINHO_LOCAL_PRIVADO", texto)
        self.assertNotIn(CHAVE, texto)

    def test_fila_real_com_envio_simulado(self):
        WD = self.configurar_whatsapp()
        mid = radar_pdf.enfileirar(REG, ITENS, DOCS, "5565999990001", pasta=self.dir)
        pendentes = WD.historico(direcao="saida", status="pendente")
        self.assertEqual(len(pendentes), 1)
        msg = pendentes[0]
        self.assertEqual(msg["id"], mid)
        self.assertEqual(msg["tipo"], "documento")
        self.assertEqual(msg["origem"], "radar")
        self.assertEqual(msg["numero"], "5565999990001")
        self.assertTrue(os.path.isfile(msg["arquivo"]))
        import whatsapp_api as W
        sessao = SessaoFalsa([("POST", "sendMedia", Resposta(201, {"key": {"id": "PDF_TESTE"}}))])
        resultado = WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=sessao), dormir=lambda _: None)
        self.assertEqual(resultado["enviadas"], 1)
        self.assertEqual(len(sessao.de("sendMedia")), 1)
        self.assertEqual(WD.historico(direcao="saida", status="enviada")[0]["id"], mid)

    def test_nao_gera_ou_enfileira_sem_autorizacao(self):
        WD = self.configurar_whatsapp()
        with self.assertRaisesRegex(RuntimeError, "não autorizado"):
            radar_pdf.enfileirar(REG, ITENS, DOCS, "5511988887777", pasta=self.dir)
        WD.salvar("ativo", "0")
        with self.assertRaisesRegex(RuntimeError, "WhatsApp Connect"):
            radar_pdf.enfileirar(REG, ITENS, DOCS, "5565999990001", pasta=self.dir)
        self.assertEqual(WD.historico(direcao="saida"), [])
        self.assertEqual(list(Path(self.dir).glob("*.pdf")), [])

    def test_cancelamento_e_falha_fila_sem_arquivo_orfao(self):
        WD = self.configurar_whatsapp()
        cancelar = threading.Event()
        cancelar.set()
        with self.assertRaisesRegex(RuntimeError, "cancelada"):
            radar_pdf.enfileirar(REG, ITENS, DOCS, "5565999990001", cancelar=cancelar, pasta=self.dir)
        with patch.object(WD, "enfileirar_documento", return_value=(None, "Fila recusada")):
            with self.assertRaisesRegex(RuntimeError, "Fila recusada"):
                radar_pdf.enfileirar(REG, ITENS, DOCS, "5565999990001", pasta=self.dir)
        self.assertEqual(WD.historico(direcao="saida"), [])
        self.assertEqual(list(Path(self.dir).glob("*.pdf")), [])


class TestComandosDetalhes(unittest.TestCase):
    def test_voltar_origem_dashboard(self):
        painel = Mock()
        retorno = Mock()
        painel._detalhes_da_importacao = False
        painel._retorno_detalhes = retorno
        radar.PainelRadar.voltar_detalhes(painel)
        painel.mostrar_busca.assert_called_once_with()
        retorno.assert_called_once_with()

    def test_voltar_radar_e_preservar_detalhes_da_cotacao(self):
        painel = Mock()
        painel._detalhes_da_importacao = False
        painel._retorno_detalhes = None
        radar.PainelRadar.voltar_detalhes(painel)
        painel.mostrar_busca.assert_called_once_with()
        detalhes, importacao = painel.detalhes, painel.importacao
        radar.PainelRadar.voltar_importacao(painel)
        importacao.destroy.assert_called_once()
        self.assertIsNone(painel.importacao)
        painel._trocar.assert_called_once_with(detalhes)

    def test_portal_valido_e_endereco_ausente(self):
        tela = Mock(reg=REG)
        with patch.object(radar, "abrir_link") as abrir, patch.object(radar.E, "info") as info:
            radar.TelaDetalhes.abrir_portal(tela)
            abrir.assert_called_once_with(R.link_portal(REG))
            tela.reg = {"link_origem": "file:///tmp/segredo"}
            radar.TelaDetalhes.abrir_portal(tela)
            self.assertEqual(abrir.call_count, 1)
            info.assert_called_once()

    def test_dialogo_cancelado_nao_inicia_tarefa(self):
        import whatsapp_dados as WD
        tela = Mock(reg=REG, tarefa=None)
        cfg = Mock(ativo=True, url=URL, instancia="teste", tem_chave=True)
        with patch.object(WD, "configuracao", return_value=cfg), \
             patch.object(WD, "autorizados", return_value=[{"numero": "5565999990001"}]), \
             patch.object(radar, "DialogoDestinoPDF", return_value=Mock(result=None)), \
             patch.object(radar, "Tarefa") as tarefa:
            radar.TelaDetalhes.enviar_pdf_whatsapp(tela)
            tarefa.assert_not_called()
            tela._ocupado.assert_not_called()

    def test_confirmacao_usa_tarefa_e_fila_existente(self):
        import whatsapp_dados as WD
        tela = Mock(reg=REG, itens=ITENS, docs=DOCS, tarefa=None)
        cfg = Mock(ativo=True, url=URL, instancia="teste", tem_chave=True)
        contato = {"numero": "5565999990001"}
        with patch.object(WD, "configuracao", return_value=cfg), \
             patch.object(WD, "autorizados", return_value=[contato]), \
             patch.object(radar, "DialogoDestinoPDF", return_value=Mock(result=contato)), \
             patch.object(radar, "Tarefa") as tarefa, \
             patch.object(radar_pdf, "enfileirar", return_value=123) as fila, \
             patch.object(radar.E, "info"):
            radar.TelaDetalhes.enviar_pdf_whatsapp(tela)
            _, trabalho, _, ok, _ = tarefa.call_args.args
            evento = threading.Event()
            ok(trabalho(evento, Mock()))
            fila.assert_called_once_with(REG, ITENS, DOCS, contato["numero"], cancelar=evento)
            tela.bt_whatsapp.configure.assert_called_with(state="normal")
            self.assertIn("fila", tela.lb_status.configure.call_args.kwargs["text"])


try:
    import tkinter as tk
    root = tk.Tk()
    root.destroy()
    TEM_TK = True
except Exception:
    TEM_TK = False


@unittest.skipUnless(TEM_TK, "Tkinter sem display disponível")
class TestTelaDetalhes(BaseBanco):
    def test_abas_botoes_e_resolucoes(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        radar.E.aplicar_estilo(root)
        # Congela a rede oficial: dados de teste já consultados.
        from test_radar import contratacao_pncp
        reg = R.normalizar_pncp(contratacao_pncp(1, objeto="Objeto de contratação de teste"))
        D.salvar_resultados([reg])
        nc = reg["numero_controle"]
        D.salvar_itens(nc, ITENS)
        D.detalhes_atualizados(nc)
        painel = radar.PainelRadar(root, None)
        painel.pack(fill="both", expand=True)
        painel.mostrar_detalhes(nc, aba="documentos")
        det = painel.detalhes
        self.assertEqual(det.nb.index(det.nb.select()), 2)
        for largura, altura in ((1120, 650), (900, 650), (1600, 900)):
            root.geometry(f"{largura}x{altura}")
            root.update_idletasks()
            root.update()
            for bt in (det.bt_voltar, det.bt_portal, det.bt_baixar, det.bt_whatsapp, det.bt_ia, det.bt_cotar):
                self.assertTrue(bt.winfo_ismapped())
                self.assertLessEqual(bt.winfo_rootx()+bt.winfo_width(), root.winfo_rootx()+root.winfo_width()+2)
                self.assertLessEqual(bt.winfo_rooty()+bt.winfo_height(), root.winfo_rooty()+root.winfo_height()+2)
        self.assertIn("1 item", det.resumo["Itens / Documentos"].cget("text"))
        det.bt_fav.invoke()
        self.assertIn(nc, D.favoritos())
        det.bt_voltar.invoke()
        self.assertIsNone(painel.detalhes)
