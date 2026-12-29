"""Sobre o AtivaLICITEI e Apoie o projeto (v3.3): dados centralizados em creditos.py, janela de instância única,
ESC/✕/Fechar, cópia da chave PIX e do endereço do projeto, links (navegador simulado), botão do Dashboard com
dica e destaque do card de apoio, crédito do rodapé abrindo a janela. Nada é aberto de verdade no navegador."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import re
import sys
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import creditos  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


class TestCreditos(unittest.TestCase):
    def test_dados_oficiais(self):
        self.assertEqual(creditos.DESENVOLVEDOR, "Leomar Soares de Almeida")
        self.assertEqual(creditos.WHATSAPP, "(65) 99676-0062")
        self.assertEqual(creditos.WHATSAPP_URL, "https://wa.me/5565996760062")
        self.assertEqual(creditos.PIX, "leomarsa@gmail.com")
        self.assertEqual(creditos.PIX_TIPO, "E-mail")
        self.assertEqual(creditos.PIX_BENEFICIARIO, creditos.DESENVOLVEDOR)
        self.assertEqual(creditos.GITHUB, "https://github.com/leomarsa/ativalicitei")
        self.assertEqual(creditos.LICENCA, "MIT")
        self.assertIn("análise estratégica de licitações públicas", creditos.DESCRICAO)
        self.assertEqual(creditos.APOIO_TOOLTIP, "Ajude a manter o AtivaLICITEI gratuito")
        self.assertTrue(creditos.DOCUMENTACAO.startswith(creditos.GITHUB))
        self.assertTrue(creditos.VERSOES.startswith(creditos.GITHUB))

    def test_sem_contatos_duplicados_no_codigo(self):
        """Contatos, PIX e URL do repositório só existem em creditos.py."""
        padrao = re.compile(r"leomarsa@gmail|99676-0062|5565996760062|github\.com/leomarsa")
        for nome in os.listdir(RAIZ):
            if nome.endswith(".py") and nome != "creditos.py":
                with open(os.path.join(RAIZ, nome), encoding="utf-8") as f:
                    self.assertIsNone(padrao.search(f.read()), nome)

    def test_pix_estatico_confere_com_vetor_do_banco_central(self):
        from sobre_ui import pix_copia_e_cola
        codigo = pix_copia_e_cola("123e4567-e12b-12d1-a456-426655440000", "Fulano de Tal", "BRASÍLIA")
        self.assertEqual(codigo, "00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000"
                                 "5204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***6304"
                                 "1D3D")

    def test_links(self):
        import webbrowser
        abertos, orig = [], webbrowser.open
        webbrowser.open = lambda url, *a, **k: abertos.append(url)
        try:
            creditos.abrir_whatsapp()
            creditos.abrir_email()
            creditos.abrir_site()
            creditos.abrir_documentacao()
            creditos.abrir_versoes()
        finally:
            webbrowser.open = orig
        self.assertEqual(abertos, ["https://wa.me/5565996760062", "mailto:leomarsa@gmail.com?subject=AtivaLICITEI",
                                   creditos.GITHUB, creditos.DOCUMENTACAO, creditos.VERSOES])


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestJanelaSobre(BaseBanco):
    def setUp(self):
        super().setUp()
        import webbrowser
        import estilo as E
        self.abertos = []
        self._web = webbrowser.open
        webbrowser.open = lambda url, *a, **k: self.abertos.append(url)
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)
        self.raiz.geometry("1366x728+0+0")

    def tearDown(self):
        import webbrowser
        import sobre_ui
        webbrowser.open = self._web
        sobre_ui._instancia = None
        self.raiz.destroy()
        super().tearDown()

    def girar(self, n=5):
        for _ in range(n):
            self.raiz.update()
            time.sleep(0.02)

    def test_abre_instancia_unica_e_fecha(self):
        import sobre_ui
        d = sobre_ui.abrir(self.raiz, "9.9")
        self.girar()
        self.assertTrue(d.winfo_viewable())
        self.assertEqual(d.lb_versao.cget("text"), "AtivaLICITEI 9.9")
        import database
        versao = database.conexao().execute("PRAGMA user_version").fetchone()[0]
        self.assertIn(f"versão {versao}", d.lb_banco.cget("text"))
        self.assertIs(sobre_ui.abrir(self.raiz, "9.9"), d)       # não abre uma segunda janela
        janelas, pilha = [], [self.raiz]                         # integrado ou em janela própria
        while pilha:
            w = pilha.pop()
            pilha.extend(w.winfo_children())
            if isinstance(w, sobre_ui.DialogoSobre):
                janelas.append(w)
        self.assertEqual(len(janelas), 1)
        d.event_generate("<Escape>")
        self.girar()
        self.assertFalse(d.winfo_exists())
        self.assertIsNone(sobre_ui._instancia)
        d2 = sobre_ui.abrir(self.raiz, "9.9")                   # reabre depois de fechada
        self.girar()
        self.assertIsNot(d2, d)
        d2.bt_x.event_generate("<Button-1>")
        self.girar()
        self.assertFalse(d2.winfo_exists())
        d3 = sobre_ui.abrir(self.raiz, "9.9")
        self.girar()
        d3.bt_fechar.invoke()
        self.girar()
        self.assertFalse(d3.winfo_exists())

    def test_copiar_pix_compartilhar_e_links(self):
        import sobre_ui
        d = sobre_ui.abrir(self.raiz, "3.3")
        self.girar()
        d.bt_pix.invoke()
        self.girar()
        self.assertEqual(d.clipboard_get(), "leomarsa@gmail.com")
        self.assertIn("obrigado", d.lb_aviso.cget("text").lower())
        self.assertIn("copiada", d.bt_pix.cget("text"))
        d.bt_compartilhar.invoke()
        self.girar()
        self.assertEqual(d.clipboard_get(), creditos.GITHUB)
        self.assertIn("copiado", d.lb_aviso.cget("text"))
        for chave in ("whatsapp", "email", "github", "documentacao", "versoes"):
            d.botoes[chave].invoke()
        d.lk_whatsapp.event_generate("<Button-1>")
        self.girar()
        self.assertEqual(self.abertos, ["https://wa.me/5565996760062", "mailto:leomarsa@gmail.com?subject=AtivaLICITEI",
                                        creditos.GITHUB, creditos.DOCUMENTACAO, creditos.VERSOES,
                                        "https://wa.me/5565996760062"])
        d.fechar()

    def test_tela_apoio_com_qr_e_chave_sem_botoes(self):
        import sobre_ui
        d = sobre_ui.abrir(self.raiz, "3.3", apoio=True)
        self.girar(10)
        self.assertIsInstance(d, sobre_ui.DialogoApoio)
        self.assertEqual(d.chave_pix.get(), creditos.PIX)
        self.assertGreater(len(d.qr_pix.find_all()), 100)
        self.assertFalse(hasattr(d, "botoes"))
        self.assertFalse(hasattr(d, "bt_pix"))
        self.assertLessEqual(d.winfo_height(), d.winfo_screenheight())
        # Reabrir mantém a mesma janela de apoio.
        self.assertIs(sobre_ui.abrir(self.raiz, "3.3", apoio=True), d)
        d.fechar()

    def test_dica(self):
        import sobre_ui
        b = tk.Button(self.raiz, text="x")
        b.pack()
        dica = sobre_ui.Dica(b, creditos.APOIO_TOOLTIP, atraso=1)
        self.girar()
        dica.mostrar()
        self.girar()
        self.assertIsNotNone(dica._janela)
        dica._fechar()
        self.assertIsNone(dica._janela)


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestSobreNoApp(BaseBanco):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import webbrowser
        import estilo as E
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open)
        E.erro = E.info = lambda *a, **k: None
        E.confirmar = lambda *a, **k: True

        def sem_rede(*a, **k):
            raise RuntimeError("rede bloqueada no teste")
        dashboard_api._get_json = sem_rede
        self.abertos = []
        webbrowser.open = lambda url, *a, **k: self.abertos.append(url)
        import main
        self.app = main.App()
        self.app.geometry("1366x728+0+0")
        self.app.deiconify()
        self.girar()

    def tearDown(self):
        import dashboard_api
        import webbrowser
        import sobre_ui
        E = self.E
        E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open = self._orig
        sobre_ui._instancia = None
        try:
            self.app.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            self.app.update()
            time.sleep(0.03)

    def test_botao_do_dashboard_e_rodape(self):
        import sobre_ui
        app = self.app
        app.abrir_dashboard()
        self.girar()
        bt = app.dashboard.bt_apoie
        self.assertIn("Apoie o projeto", bt.cget("text"))
        self.assertEqual(app.dashboard.dica_apoie.texto, "Ajude a manter o AtivaLICITEI gratuito")
        bt.invoke()
        self.girar(10)
        d = sobre_ui._instancia
        self.assertIsNotNone(d)
        self.assertIsInstance(d, sobre_ui.DialogoApoio)
        self.assertEqual(d.chave_pix.get(), creditos.PIX)
        d.fechar()
        self.girar()
        # crédito do rodapé: "Desenvolvido por Leomar Soares de Almeida" abre a janela Sobre
        self.assertEqual(app.rodape.lb_site.cget("text"), "Leomar Soares de Almeida")
        app.rodape.lb_site.event_generate("<Button-1>")
        self.girar()
        self.assertIsNotNone(sobre_ui._instancia)
        self.assertEqual(self.abertos, [])                         # nada foi aberto no navegador
        sobre_ui._instancia.fechar()


if __name__ == "__main__":
    unittest.main()
