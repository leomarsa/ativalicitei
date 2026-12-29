"""Tela de carregamento da abertura (v3.6.6).

Cobre: importação leve do main.py (a tela aparece antes dos módulos pesados), progresso só por etapas
reais e crescente, janela principal oculta até 100 %, banco novo e existente, abertura sem internet,
falha simulada (tela fechada, log e mensagem, banco preservado), primeiro uso do Emitente depois da
janela visível e o Worker em segundo plano sem Tk. Exige tkinter e display (exceto os testes de processo)."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402
import database  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False

PESADOS = ("dashboard", "radar", "analise_ia", "copiloto", "cotacoes", "logistica", "mapa_cotacao_ui")


def _rodar(codigo, *args):
    return subprocess.run([sys.executable, "-c", codigo, *args], capture_output=True, text=True, cwd=RAIZ,
                          env=dict(os.environ, ATIVALICITEI_TESTES="1"), timeout=180)


class TestProcesso(unittest.TestCase):
    def test_importar_main_nao_carrega_as_telas(self):
        codigo = ("import sys; sys.path.insert(0, %r); import main; "
                  "print([m for m in %r if m in sys.modules])" % (RAIZ, PESADOS))
        saida = _rodar(codigo)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "[]", saida.stderr[-800:])

    def test_tela_nao_depende_de_modulos_pesados(self):
        codigo = ("import sys; sys.path.insert(0, %r); import tela_carregamento; "
                  "print(sorted(m for m in sys.modules if m in %r or m == 'database'))" % (RAIZ, PESADOS))
        saida = _rodar(codigo)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "[]", saida.stderr[-800:])

    def test_acesso_externo_carrega_sob_demanda(self):
        codigo = ("import sys; sys.path.insert(0, %r); import main; "
                  "print(main.dashboard.__name__, main.database.__name__)" % RAIZ)
        saida = _rodar(codigo)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "dashboard database", saida.stderr[-800:])

    def test_worker_nao_abre_interface(self):
        """--worker segue direto para o Worker: nenhum Tk é criado e nenhuma tela é importada."""
        codigo = (
            "import sys, runpy; sys.path.insert(0, %r)\n"
            "import tkinter\n"
            "criados = []\n"
            "orig = tkinter.Tk.__init__\n"
            "tkinter.Tk.__init__ = lambda self, *a, **k: (criados.append(1), orig(self, *a, **k))[1]\n"
            "import worker\n"
            "worker.main = lambda argv=None: (print('WORKER', argv, criados, "
            "[m for m in %r if m in sys.modules]), 0)[1]\n"
            "sys.argv = ['main.py', '--worker', '--uma-vez']\n"
            "try:\n"
            "    runpy.run_path('main.py', run_name='__main__')\n"
            "except SystemExit as e:\n"
            "    print('SAIDA', e.code)\n" % (RAIZ, ("dashboard", "radar", "copiloto")))
        saida = _rodar(codigo)
        linhas = saida.stdout.strip().splitlines()
        self.assertIn("WORKER ['--uma-vez'] [] []", linhas, saida.stdout + saida.stderr[-800:])
        self.assertIn("SAIDA 0", linhas)


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestTela(unittest.TestCase):
    def setUp(self):
        from tela_carregamento import TelaCarregamento
        self.raiz = tk.Tk()
        self.raiz.withdraw()
        self.tela = TelaCarregamento(self.raiz, "9.9.9")

    def tearDown(self):
        self.tela.fechar()
        self.raiz.destroy()

    def test_hierarquia_e_percentual(self):
        c = self.tela.canvas
        textos = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        self.assertIn("Carregando o sistema", textos)
        self.assertIn("0%", textos)
        self.tela.etapa("Preparando o banco de dados…", 32)
        self.assertEqual(c.itemcget(self.tela.txt_msg, "text"), "Preparando o banco de dados…")
        self.assertEqual(c.itemcget(self.tela.txt_pct, "text"), "32%")
        x0, _y0, x1, _y1 = c.coords(self.tela.barra)
        self.assertAlmostEqual((x1 - x0) / (self.tela.barra_x1 - self.tela.barra_x0), 0.32, places=2)

    def test_percentual_nunca_recua_nem_passa_de_100(self):
        self.tela.etapa("a", 50)
        self.tela.etapa("b", 20)
        self.assertEqual(self.tela.percentual, 50)
        self.tela.etapa("c", 180)
        self.assertEqual(self.tela.percentual, 100)

    def test_centralizada_e_cabe_em_1366x768(self):
        j = self.tela.janela
        j.update_idletasks()
        self.assertLessEqual(j.winfo_width(), 1366)
        self.assertLessEqual(j.winfo_height(), 728)
        cx = j.winfo_rootx() + j.winfo_width() / 2
        self.assertAlmostEqual(cx, j.winfo_screenwidth() / 2, delta=4)

    def test_escala_150(self):
        from tela_carregamento import TelaCarregamento, LARGURA
        self.raiz.tk.call("tk", "scaling", 2.0)   # 144 dpi = 150 % no Windows
        t = TelaCarregamento(self.raiz)
        try:
            self.assertAlmostEqual(t.largura / LARGURA, 1.5, places=1)
            self.assertIsNotNone(t._logo)
        finally:
            t.fechar()

    def test_fechar_duas_vezes(self):
        self.tela.fechar()
        self.tela.fechar()
        self.tela.etapa("depois de fechar", 90)   # ignorado, sem TclError
        self.assertFalse(self.tela.aberta)


class _TelaFalsa:
    """Registra o que a tela recebeu e o estado da janela principal a cada etapa."""

    def __init__(self, app):
        self.app, self.etapas, self.fechada = app, [], False

    def etapa(self, msg, pct):
        self.etapas.append((msg, pct, self.app.state()))

    def fechar(self):
        self.fechada = True
        self.estado_ao_fechar = self.app.state()


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestFluxo(BaseBanco):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import estilo as E
        import webbrowser
        import main
        self.main = main
        main.carregar_modulos()
        self.log, self.popups = [], []
        for alvo, nome, valor in (
            (E, "erro", lambda *a, **k: None), (E, "info", lambda *a, **k: None),
            (E, "confirmar", lambda *a, **k: True), (webbrowser, "open", lambda *a, **k: None),
            (dashboard_api, "_get_json", self._sem_rede),
            (main, "registrar_erro", self.log.append),
            (main.messagebox, "showerror", lambda *a, **k: self.popups.append(a)),
        ):
            p = mock.patch.object(alvo, nome, valor)
            p.start()
            self.addCleanup(p.stop)
        self.app = None

    @staticmethod
    def _sem_rede(*a, **k):
        raise OSError("sem internet (teste)")

    def tearDown(self):
        if self.app is not None:
            try:
                self.app.destroy()
            except tk.TclError:
                pass
        super().tearDown()

    def _abrir(self, limite=60):
        self.app = app = self.main.App(inicializar=False)
        tela = _TelaFalsa(app)
        res = {}
        self.main.iniciar_com_carregamento(
            app, tela,
            ao_concluir=lambda: res.setdefault("ok", (app.state(), app.pronto)),
            ao_falhar=lambda etapa, exc: res.setdefault("falha", (etapa, exc)))
        fim = time.time() + limite
        while not res and time.time() < fim:
            app.update()
            time.sleep(0.005)
        return app, tela, res

    def test_inicializacao_limpa(self):
        database.fechar()
        os.remove(database._caminho)
        app, tela, res = self._abrir()
        self.assertIn("ok", res, res)
        self.assertTrue(os.path.exists(database._caminho))
        self._conferir_progresso(app, tela)

    def test_banco_existente_preserva_dados(self):
        database.salvar_config("licitacao_ativa", "")
        database.salvar_config("ui_densidade", "Compacto")
        app, tela, res = self._abrir()
        self.assertIn("ok", res, res)
        self.assertEqual(app.layout.modo, "Compacto")   # preferência carregada antes da montagem
        self._conferir_progresso(app, tela)

    def _conferir_progresso(self, app, tela):
        mensagens = [m for m, _p, _e in tela.etapas]
        esperadas = [m for m, _p in self.main.App.ETAPAS]
        self.assertEqual(mensagens[:-1], esperadas)          # todas as etapas reais, em ordem
        self.assertEqual(tela.etapas[-1][:2], ("Pronto.", 100))
        pcts = [p for _m, p, _e in tela.etapas]
        self.assertEqual(pcts, sorted(pcts))                 # nunca recua
        self.assertNotIn(100, pcts[:-1])                     # 100 % só no fim
        self.assertTrue(all(e == "withdrawn" for _m, _p, e in tela.etapas))   # principal oculta até o fim
        self.assertTrue(tela.fechada)
        self.assertNotEqual(tela.estado_ao_fechar, "withdrawn")   # tela sai com a principal já visível
        self.assertTrue(app.pronto)
        self.assertIsNotNone(app.dashboard)
        self.assertEqual(len(app.tempos_inicializacao), len(esperadas))

    def test_sem_internet_conclui(self):
        """Clima, câmbio, Radar e versão falham sem rede, mas a abertura termina (consultas assíncronas)."""
        import radar_versao
        with mock.patch.object(radar_versao, "consultar_release", side_effect=OSError("offline")):
            app, _tela, res = self._abrir()
        self.assertIn("ok", res, res)
        self.assertEqual(self.popups, [])

    def test_falha_simulada_no_banco(self):
        caminho = database._caminho
        database.salvar_config("marca_teste", "preservado")
        database.fechar()
        antes = os.path.getsize(caminho)
        with mock.patch.object(database, "inicializar", side_effect=sqlite3.DatabaseError("disco cheio")):
            app, tela, res = self._abrir()
        self.assertEqual(res["falha"][0], "Preparando o banco de dados…")
        self.assertTrue(tela.fechada)
        self.assertEqual(app.state(), "withdrawn")
        self.assertFalse(app.pronto)
        self.assertTrue(any("Preparando o banco de dados" in t and "disco cheio" in t for t in self.log))
        texto = self.main._mensagem_falha(*res["falha"])
        self.assertIn("disco cheio", texto)
        self.assertIn("Nenhum dado foi apagado", texto)
        self.assertEqual(os.path.getsize(caminho), antes)
        con = sqlite3.connect(caminho)
        try:
            self.assertEqual(con.execute("SELECT valor FROM configuracoes WHERE chave='marca_teste'")
                             .fetchone()[0], "preservado")
        finally:
            con.close()
        database.inicializar(caminho)   # tearDown do BaseBanco

    def test_falha_simulada_na_tela_inicial(self):
        with mock.patch.object(self.main.App, "abrir_dashboard", side_effect=RuntimeError("quebrou")):
            app, tela, res = self._abrir()
        self.assertEqual(res["falha"][0], "Preparando a tela inicial…")
        self.assertTrue(tela.fechada)
        self.assertEqual(app.state(), "withdrawn")

    def test_main_mostra_mensagem_e_sai_com_erro(self):
        """main(): falha crítica fecha a tela, mostra a mensagem clara e encerra com código 1."""
        with mock.patch.object(database, "inicializar", side_effect=sqlite3.DatabaseError("bloqueado")), \
                self.assertRaises(SystemExit) as saida:
            self.main.main()
        self.assertEqual(saida.exception.code, 1)
        self.assertEqual(len(self.popups), 1)
        self.assertIn("Etapa: Preparando o banco de dados…", self.popups[0][1])
        database.inicializar(os.path.join(self.dir, "t.db"))

    def test_primeiro_uso_abre_emitente_depois_da_janela_visivel(self):
        import logistica
        vistos = []
        with mock.patch.object(logistica, "solicitar_primeiro_emitente",
                               side_effect=lambda app: vistos.append((app.state(), app.pronto))), \
                mock.patch.object(self.main.App, "mainloop", lambda app: self._girar(app)):
            self.main.main()
        self.assertEqual(len(vistos), 1)
        self.assertNotEqual(vistos[0][0], "withdrawn")
        self.assertTrue(vistos[0][1])

    def _girar(self, app, limite=60):
        self.app = app
        fim = time.time() + limite
        while time.time() < fim and not getattr(app, "pronto", False):
            app.update()
            time.sleep(0.005)
        for _ in range(5):
            app.update()


if __name__ == "__main__":
    unittest.main()
