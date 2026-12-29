"""Estabilidade e desempenho da interface (análise geral de 2026-12-18).

Regressões cobertas:
- fechar o programa com uma tela integrada aberta (Portfólio, Composição…) não mostra "Erro inesperado"
  (invalid command name ".!frame…" / bad window path name);
- callbacks tardios sobre widgets destruídos ficam só no log, sem janela de erro;
- o Copiloto agrupa os reposicionamentos (nada de update_idletasks() síncrono a cada troca de tela);
- o Dashboard escondido não redesenha o relógio nem recalcula os indicadores;
- o OpenPyXL não é carregado na abertura do programa.
Exige tkinter e display (exceto o teste de import)."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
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

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


class TestImportLeve(unittest.TestCase):
    def test_relatorios_nao_carrega_openpyxl_ao_importar(self):
        codigo = ("import sys; sys.path.insert(0, %r); import relatorios; "
                  "print('openpyxl' in sys.modules)" % RAIZ)
        saida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, cwd=RAIZ,
                               env=dict(os.environ, ATIVALICITEI_TESTES="1"), timeout=120)
        self.assertEqual(saida.stdout.strip().splitlines()[-1], "False", saida.stderr[-800:])

    def test_widget_destruido_reconhece_so_erros_de_widget_morto(self):
        if not TEM_TK:
            self.skipTest("tkinter indisponível")
        import main
        self.assertTrue(main.widget_destruido(tk.TclError, tk.TclError('invalid command name ".!frame"')))
        self.assertTrue(main.widget_destruido(tk.TclError, tk.TclError('bad window path name ".!x"')))
        self.assertFalse(main.widget_destruido(tk.TclError, tk.TclError("unknown option -foo")))
        self.assertFalse(main.widget_destruido(ValueError, ValueError('invalid command name ".!frame"')))


class TestSincronizacaoRadar(unittest.TestCase):
    def test_busca_manual_interrompe_sincronizacao_do_dashboard(self):
        import threading
        from types import SimpleNamespace
        import radar_dados as RD
        t = SimpleNamespace(ativa=True, cancelar=threading.Event())
        RD.registrar_sincronizacao_painel(t)
        self.assertTrue(RD.sincronizacao_painel_ativa())
        self.assertTrue(RD.interromper_sincronizacao_painel())
        self.assertTrue(t.cancelar.is_set())
        self.assertFalse(RD.EM_ANDAMENTO["painel"])
        self.assertFalse(RD.interromper_sincronizacao_painel())

    def test_indicador_nao_fica_preso_quando_a_tarefa_termina_sem_avisar(self):
        import threading
        from types import SimpleNamespace
        import radar_dados as RD
        t = SimpleNamespace(ativa=True, cancelar=threading.Event())
        RD.registrar_sincronizacao_painel(t)
        t.ativa = False                                # terminou, mas o retorno não chegou ao Dashboard
        self.assertFalse(RD.sincronizacao_painel_ativa())
        self.assertFalse(RD.EM_ANDAMENTO["painel"])


class TestBancoSemTravar(BaseBanco):
    def test_conexao_volta_o_banco_para_wal(self):
        import sqlite3
        import database
        caminho = os.path.join(self.dir, "delete.db")
        c = sqlite3.connect(caminho)
        c.execute("PRAGMA journal_mode = DELETE")       # como a importação de backup deixa o arquivo
        c.execute("CREATE TABLE t (x)")
        c.close()
        con = database.conectar(caminho)
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        con.close()

    def test_gravacao_do_radar_em_lotes_preserva_id_compras(self):
        import radar_dados as RD
        def reg(i, idc=""):
            r = {k: "" for k in RD.CAMPOS}
            r.update(numero_controle=f"NC-{i:05d}", id_compras=idc, fonte="PNCP", objeto=f"Objeto {i}",
                     orgao="Órgão", uf="GO", municipio="Goiânia", cnpj="00000000000191",
                     ano=2026, sequencial=i, numero_compra=str(i), processo="", unidade="", codigo_ibge="",
                     modalidade="Pregão", modo_disputa="", amparo_legal="", instrumento="", srp=0,
                     informacao_complementar="", link_origem="", dados_originais="{}")
            return r
        n = RD.LOTE_GRAVACAO * 2 + 7                    # atravessa vários lotes
        RD.salvar_resultados([reg(i, "IDC") for i in range(n)])
        RD.salvar_resultados([reg(i) for i in range(n)] + [reg(n)])   # só PNCP: não apaga o idCompra
        import database
        con = database.conexao()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_licitacoes").fetchone()[0], n + 1)
        linha = con.execute("SELECT id_compras, fonte FROM radar_licitacoes WHERE numero_controle='NC-00805'").fetchone()
        self.assertEqual((linha["id_compras"], linha["fonte"]), ("IDC", "PNCP + Compras.gov.br"))


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestEstabilidadeUI(BaseBanco):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import estilo as E
        import webbrowser
        import main
        self.E, self.main = E, main
        self._orig = (E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open,
                      main.messagebox.showerror, main.registrar_erro)
        self.popups, self.log = [], []
        E.erro = lambda *a, **k: None
        E.info = lambda *a, **k: None
        E.confirmar = lambda *a, **k: True

        def sem_rede(*a, **k):
            raise RuntimeError("rede bloqueada no teste")
        dashboard_api._get_json = sem_rede
        webbrowser.open = lambda *a, **k: None
        main.messagebox.showerror = lambda *a, **k: self.popups.append(a)
        main.registrar_erro = lambda texto: self.log.append(texto)
        self.app = main.App()
        self.app.geometry("1366x728+0+0")
        self.app.deiconify()
        self.girar()

    def tearDown(self):
        import dashboard_api
        import webbrowser
        E, main = self.E, self.main
        (E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open,
         main.messagebox.showerror, main.registrar_erro) = self._orig
        try:
            self.app.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            try:
                self.app.update()
            except tk.TclError:
                return
            time.sleep(0.02)

    def test_fechar_com_tela_integrada_aberta_nao_mostra_erro(self):
        self.app.abrir_portfolio()
        self.girar()
        self.assertTrue(self.app.area_dialogos.paginas)
        self.app.destroy()
        self.assertEqual(self.popups, [])

    def test_callback_em_widget_destruido_fica_so_no_log(self):
        morto = tk.Frame(self.app)
        nome = str(morto)
        morto.destroy()
        try:
            self.app.tk.call(nome, "configure", "-bg", "red")
        except tk.TclError:
            self.app.report_callback_exception(*sys.exc_info())
        self.assertEqual(self.popups, [])
        self.assertEqual(len(self.log), 1)
        try:                                           # erro real continua aparecendo para o usuário
            raise ValueError("falha de verdade")
        except ValueError:
            self.app.report_callback_exception(*sys.exc_info())
        self.assertEqual(len(self.popups), 1)

    def test_copiloto_agrupa_reposicionamento(self):
        cop = self.app.copiloto
        with mock.patch.object(cop, "_posicionar_avatar") as pos:
            for _ in range(30):                        # rajada de eventos (troca de tela, redimensionamento)
                cop._agendar_posicao()
                cop.atualizar_visibilidade()
            self.assertEqual(pos.call_count, 0)        # nada síncrono
            time.sleep(0.08)
            self.girar()
        self.assertLessEqual(pos.call_count, 1)

    def test_pagina_integrada_sem_fechar_duplicado_e_botao_principal_verde_petroleo(self):
        from tkinter import ttk
        import estilo as E

        class Tela(E.Dialogo):
            def __init__(self, master):
                super().__init__(master, "Tela de teste")
                ttk.Button(self, text="Salvar", style="Verde.TButton").pack()
                ttk.Button(self, text="Fechar", command=self.destroy).pack()
                self.mostrar()
        t = Tela(self.app)
        self.girar()
        textos = {str(w.cget("text")): w.winfo_ismapped() for w in t.winfo_children()}
        self.assertFalse(textos["Fechar"])              # o rodapé da página já tem "Voltar"
        self.assertTrue(textos["Salvar"])
        self.assertEqual(str(ttk.Style(self.app).lookup("Verde.TButton", "background")).upper(),
                         E.VERDE_PETROLEO.upper())
        t.fechar_pagina()

    def test_dashboard_escondido_nao_recalcula(self):
        self.app.abrir_dashboard()
        self.girar()
        painel = self.app.dashboard
        self.assertTrue(painel._na_tela())
        self.app.abrir_portfolio()                     # página integrada cobre o Dashboard
        self.girar()
        self.assertFalse(painel._na_tela())
        with mock.patch.object(painel, "atualizar_indicadores") as atualizar:
            painel._ciclo_indicadores()
        atualizar.assert_not_called()
        self.assertIn("indicadores", painel._timers)   # continua agendado para quando voltar


if __name__ == "__main__":
    unittest.main()
