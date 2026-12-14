"""Interface do Copiloto v3.1: avatar fixo no menu lateral, painel integrado à janela, contexto do item selecionado,
ação local (comparar fornecedores), pergunta à IA com executar falso em thread, ação de tela que só abre o diálogo
existente e configurações. Nenhuma chamada real de IA ou rede. Exige tkinter e display."""

import os
import sys
import time
import unittest
from decimal import Decimal as D
from types import SimpleNamespace as NS

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestCopilotoUI(BaseBanco):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import estilo as E
        import webbrowser
        import cotacoes
        import database
        import licitacoes
        import ia_provedores as IP
        import mapa_cotacao as MC
        self.E, self.IP = E, IP
        self._orig = (E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open, IP.executar)
        self.msgs = []
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1] if len(a) > 1 else k))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1] if len(a) > 1 else k))
        E.confirmar = lambda *a, **k: True

        def sem_rede(*a, **k):
            raise RuntimeError("rede bloqueada no teste")
        dashboard_api._get_json = sem_rede
        webbrowser.open = lambda *a, **k: None
        self.chamadas_ia = []

        def executar(payload, instr, esquema, validar, lic, prog, **kw):
            self.chamadas_ia.append(payload)
            d = {"resposta": "Resposta simulada.", "confirmados": [], "hipoteses": [], "recomendacoes": [],
                 "pendencias": [], "fontes": []}
            return NS(dados=d, provedor="IA de teste", modelo="simulado", uso={"total": 50})
        IP.executar = executar
        self.lid = licitacoes.salvar({"numero": "PE 21/2026", "orgao": "Órgão", "status": "Em cotação"})
        self.iid = cotacoes.salvar_item(self.lid, {"numero_item": "01", "descricao": "PAINEL INTERATIVO 65",
                                                   "quantidade": D("20"), "valor_max_unit": D("14800")})
        MC.salvar_cotacao_rapida(self.iid, 1, fornecedor="Distribuidora Alfa", preco=D("11900"))
        database.salvar_config("licitacao_ativa", self.lid)
        import main
        self.app = main.App()
        self.app.geometry("1366x728+0+0")
        self.app.deiconify()
        self.girar()

    def tearDown(self):
        import dashboard_api
        import webbrowser
        E = self.E
        E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open, self.IP.executar = self._orig
        try:
            self.app.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            self.app.update()
            time.sleep(0.05)

    def texto(self):
        return self.app.copiloto.painel.txt.get("1.0", "end")

    def test_radar_busca_confirmada_e_abas_contextuais(self):
        from unittest.mock import patch, Mock
        import radar
        app=self.app; cop=app.copiloto
        with patch.object(radar.TelaBusca,"_carregar_estados"), patch.object(radar.TelaBusca,"_restaurar"):
            app.abrir_radar(); self.girar(); cop.abrir(); self.girar()
            self.assertEqual(cop.ctx.modulo,"radar")
            app.radar.busca.buscar=Mock()
            cop.enviar("busque licitações de tela interativa")
            app.radar.busca.buscar.assert_not_called()
            cop.executar("buscar_licitacoes")
            app.radar.busca.buscar.assert_called_once()
            self.assertEqual(app.radar.busca._palavra(),"tela interativa")
        app.abrir_licitacao(self.lid); app._mostrar_mapa(); self.girar()
        self.assertEqual(cop.ctx.etapa,"lista")
        app.abrir_item(self.iid, app.painel.q_cot); self.girar()
        self.assertEqual(cop.ctx.etapa,"fornecedores")
        cop.enviar("Memorizar: confirmar garantia de 36 meses")
        self.assertIn("guardada",self.texto())
        app.painel.nb.select(app.painel.q_pre); self.girar()
        self.assertEqual(cop.ctx.etapa,"preco")
        app.mostrar_lista_licitacoes(); self.girar()
        self.assertEqual(cop.ctx.etapa,"licitacoes")
        self.assertIn("confirmar garantia",repr(cop.ctx.memoria))

    def test_avatar_painel_contexto_e_acoes(self):
        app = self.app
        cop = app.copiloto
        app.abrir_licitacao(self.lid)
        app._mostrar_mapa()
        app.tv.selection_set(str(self.iid))
        self.girar()
        app._selecionou()
        self.girar()
        self.assertTrue(cop.avatar.winfo_ismapped())
        # fixo no menu lateral, centralizado no espaço azul livre abaixo do botão Sair
        lat = app._lateral
        self.assertIs(cop.avatar.master, lat)
        topo = app.bt_sair["frame"].winfo_y() + app.bt_sair["frame"].winfo_height()
        self.assertGreaterEqual(cop.avatar.winfo_y(), topo)
        self.assertLessEqual(cop.avatar.winfo_y() + cop.avatar.winfo_height(), lat.winfo_height())
        centro_x = cop.avatar.winfo_x() + cop.avatar.winfo_width() / 2
        self.assertLessEqual(abs(centro_x - lat.winfo_width() / 2), 2)
        centro_y = cop.avatar.winfo_y() + cop.avatar.winfo_height() / 2
        self.assertLessEqual(abs(centro_y - (topo + (lat.winfo_height() - topo) / 2)), 2)
        # menu recolhido: avatar menor, ainda centralizado e dentro do menu
        app._alternar_lateral(); self.girar()
        self.assertTrue(cop.avatar.winfo_ismapped())
        self.assertLessEqual(cop.avatar.winfo_width(), lat.winfo_width())
        self.assertLessEqual(abs(cop.avatar.winfo_x() + cop.avatar.winfo_width() / 2 - lat.winfo_width() / 2), 2)
        app._alternar_lateral(); self.girar()
        self.assertIn("Item 01", cop.ctx.resumo())
        cop.abrir()
        self.girar()
        self.assertTrue(cop.painel.winfo_ismapped())
        self.assertEqual(cop.painel.winfo_toplevel(), app)              # integrado, sem janela externa
        self.assertIn("Item 01", cop.painel.lb_ctx.cget("text"))
        cop.executar("comparar_fornecedores")
        self.girar()
        self.assertIn("Distribuidora Alfa", self.texto())
        cop.enviar("Qual o principal risco deste item?")
        for _ in range(40):
            self.girar(1)
            if "Resposta simulada" in self.texto():
                break
        self.assertIn("Resposta simulada", self.texto())
        self.assertEqual(len(self.chamadas_ia), 1)
        # ação de tela só oferece/abre o diálogo existente
        aberto = []
        app.pedido_cotacao = lambda somente_sel=False: aberto.append(somente_sel)
        cop.enviar("prepare o pedido de cotação")
        self.girar()
        self.assertEqual(aberto, [])                                     # pede confirmação antes
        cop.executar("preparar_pedido")
        self.assertEqual(aberto, [True])
        cop.minimizar()
        self.girar()
        self.assertFalse(cop.painel.winfo_ismapped())
        self.assertTrue(cop.avatar.winfo_ismapped())

    def test_dica_de_cada_tela(self):
        import copiloto_dicas as CDI
        app, cop = self.app, self.app.copiloto
        cop._fechar_balao()
        app.abrir_portfolio(); self.girar(); time.sleep(0.5); self.girar()
        self.assertIsNotNone(cop._balao)
        def textos_de(w):
            out = [w.cget("text")] if isinstance(w, tk.Label) else []
            for c in w.winfo_children():
                out += textos_de(c)
            return out
        textos = textos_de(cop._balao)
        self.assertIn(CDI.DICAS_TELA[("fornecedores", "")][0], textos)
        # Portfólio abre em janela própria: o balão fica por cima dela, logo à direita do menu lateral
        self.assertIsNotNone(cop._balao_top)
        self.assertGreaterEqual(cop._balao.winfo_rootx(), app._lateral.winfo_rootx() + app._lateral.winfo_width())
        janela = cop._janela_sobreposta()
        janela.destroy(); self.girar()
        self.assertIsNone(cop._balao)                                    # voltou à tela anterior: balão fechado
        # tela dentro da janela principal: balão integrado, à direita do menu
        app.mostrar_lista_licitacoes(); self.girar(); time.sleep(0.5); self.girar()
        self.assertIsNotNone(cop._balao)
        self.assertIsNone(cop._balao_top)
        self.assertGreaterEqual(cop._balao.winfo_x(), app._lateral.winfo_width())
        # mesma tela de novo (sem trocar): não repete
        cop._fechar_balao(); cop.contexto_mudou(); self.girar(); time.sleep(0.5); self.girar()
        self.assertIsNone(cop._balao)
        # desligada nas configurações: nenhuma dica de tela
        import copiloto_dados as CD
        CD.salvar("copiloto_dicas_tela", False)
        app.abrir_dashboard(); self.girar(); time.sleep(0.5); self.girar()
        self.assertIsNone(cop._balao)

    def test_pergunta_interativa_com_botoes_e_apoio(self):
        import copiloto_observador as CO
        app, cop = self.app, self.app.copiloto
        self.assertGreaterEqual(cop.obs.estado["sessoes"], 1)                  # abertura registrada
        self.assertIn("dashboard", cop.obs.estado["telas"])                    # navegação registrada
        abertos = []
        app.sobre = lambda apoio=False: abertos.append(apoio)
        cop._fechar_balao()
        p = CO.Pergunta("apoio", "Você já apoiou o projeto?", [("apoiar", "Quero apoiar"), ("apoiou", "Já apoiei"),
                                                               ("depois", "Agora não")])
        cop.obs.pendentes, cop.obs.ultima_pergunta = [p], None
        app.mostrar_lista_licitacoes(); self.girar(); time.sleep(0.5); self.girar()
        self.assertIsNotNone(cop._balao)
        botoes = {}
        def varrer(w):
            for c in w.winfo_children():
                if isinstance(c, tk.Label) and c.cget("text") in ("Quero apoiar", "Já apoiei", "Agora não"):
                    botoes[c.cget("text")] = c
                varrer(c)
        varrer(cop._balao)
        self.assertEqual(set(botoes), {"Quero apoiar", "Já apoiei", "Agora não"})
        botoes["Quero apoiar"].event_generate("<Button-1>"); self.girar()
        self.assertEqual(abertos, [True])                                      # abriu a tela Apoie
        self.assertTrue(cop.obs.estado["apoio"]["perguntado_em"])
        # contexto da IA leva as últimas telas como DADOS
        import copiloto_contexto as CC
        cop.contexto_mudou(); self.assertIn("navegacao_recente_DADOS", CC.para_ia(cop.ctx))

    def test_modulo_desativado_e_configuracao(self):
        import copiloto
        import copiloto_dados as CD
        cop = self.app.copiloto
        d = copiloto.DialogoConfigCopiloto(self.app)
        d.vm["dashboard"].set(False)
        d.var_lim.set("abc")
        d._salvar()
        self.assertTrue(self.msgs and self.msgs[-1][0] == "erro")
        d.var_lim.set("5000")
        d._salvar()
        self.assertEqual(CD.limite_tokens(), 5000)
        self.app.abrir_dashboard()
        self.girar()
        self.assertFalse(cop.avatar.winfo_ismapped())
        self.app._mostrar_mapa()
        self.girar()
        self.assertTrue(cop.avatar.winfo_ismapped())

    def test_balao_sobre_janela_fechada_sem_erro(self):
        """Regressão: o balão aberto sobre uma janela própria (ex.: Percentuais) morre junto com ela; o
        reposicionamento seguinte (troca de tela, redimensionar) não pode usar o widget destruído."""
        app, cop = self.app, self.app.copiloto
        app._mostrar_mapa(); self.girar()
        self.assertTrue(cop.avatar.winfo_ismapped())
        janela = tk.Toplevel(app)
        janela.geometry("300x200+100+100"); self.girar()
        cop.mostrar_balao("Dica de teste")
        self.assertIsNotNone(cop._balao_top)
        janela.destroy(); self.girar()               # fechada sem avisar o Copiloto
        cop._posicionar_avatar()                     # antes: TclError "bad window path name"
        cop.contexto_mudou("cotacoes"); self.girar()
        self.assertIsNone(cop._balao)
        self.assertIsNone(cop._balao_top)


if __name__ == "__main__":
    unittest.main()
