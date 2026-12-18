"""Interface v2.8 — Cadastro de automação (ida e volta pelo formulário), Central de Automações, barra de
progresso e rodapé global. Exige tkinter e um display (no Linux: xvfb-run); sem eles os testes são ignorados.
Nada é enviado: a execução e o navegador são simulados."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001 - sem tkinter ou sem display
    TEM_TK = False
try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


@unittest.skipUnless(TEM_TK and TEM_REQUESTS, "tkinter/display ou requests indisponível")
class TestCadastroInterface(BaseBanco):
    def setUp(self):
        super().setUp()
        import estilo as E
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar)
        self.msgs = []
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1]))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1]))
        E.confirmar = lambda *a, **k: True
        import radar_api as R
        self.R, self._mun = R, R.municipios_ibge
        R.municipios_ibge = lambda cliente, uf: [{"codigo": 5103403 if uf == "MT" else 1, "nome": "Cuiabá", "uf": uf}]
        self.root = tk.Tk()
        self.root.geometry("1366x728")

    def tearDown(self):
        self.R.municipios_ibge = self._mun
        self.E.erro, self.E.info, self.E.confirmar = self._orig
        self.root.destroy()
        super().tearDown()

    def girar(self, n=5):
        for _ in range(n):
            self.root.update()
            time.sleep(0.02)

    def test_ida_e_volta_pelo_formulario(self):
        import automacao_dados as A
        import automacao_modelos as MOD
        import automacoes
        p = automacoes.PainelAutomacoes(self.root)
        p.pack(fill="both", expand=True)
        p.novo()
        c = p.cadastro
        self.girar()
        c.var_modelo.set(MOD.nomes()[0])
        c._usar_modelo()
        c.var_nome.set("LED Centro-Oeste")
        c.ch_uf.definir([("REG:Centro-Oeste", "Região Centro-Oeste"), ("SP", "SP")])
        c.ch_inc.adicionar("telão")
        c.ch_exc.adicionar("lâmpada")
        c.ms_mod.definir([6, 8])
        c.ms_sit.definir(["abertas", "encerrando"])
        c.var_vmin.set("10.000,00")
        c.var_compras.set(False)
        c.var_ia.set(True)
        c.var_pont.set("70")
        c.ch_envio.definir(["08:00", "17:00"])
        c.var_fuso.set(dict(automacoes.FUSOS)["America/Sao_Paulo"])
        c.vars_acao["favoritar"].set(True)
        c.salvar()
        self.assertEqual(self.msgs, [])
        self.assertIsNone(p.cadastro)                      # voltou para a Central
        m = A.monitor_por_nome("LED Centro-Oeste")
        self.assertEqual(m["regioes"], "Centro-Oeste")
        self.assertEqual(m["ufs"], "SP")
        self.assertIn("telão", m["palavras"])
        self.assertIn("lâmpada", m["excluir"])
        self.assertEqual(m["modalidades"], "6,8")
        self.assertEqual(m["situacoes"], "abertas,encerrando")
        self.assertEqual(m["valor_min"], "10000.00")
        self.assertEqual(m["fontes"], "pncp")
        self.assertEqual((m["analise_ia"], m["pontuacao_minima"]), (1, 70))
        self.assertEqual(m["horarios_envio"], "08:00,17:00")
        self.assertEqual(m["fuso"], "America/Sao_Paulo")
        self.assertTrue(A.tem(m, "acoes", "favoritar"))
        self.assertTrue(A.tem(m, "acoes", "registrar_radar"))
        # reabrir para edição mostra os mesmos dados
        p.abrir_cadastro(m["id"])
        c = p.cadastro
        self.assertEqual(c.var_nome.get(), "LED Centro-Oeste")
        self.assertIn("REG:Centro-Oeste", c.ch_uf.valores())
        self.assertEqual(sorted(c.ms_mod.valores()), [6, 8])
        self.assertFalse(c.var_compras.get())
        c.cancelar()
        self.assertEqual(p.tv.item(str(m["id"]), "values")[2], "Região Centro-Oeste · SP")

    def test_validacao_aparece_sem_salvar(self):
        import automacao_dados as A
        import automacoes
        p = automacoes.PainelAutomacoes(self.root)
        p.novo()
        c = p.cadastro
        c.var_nome.set("Sem fonte")
        c.ch_inc.adicionar("led")
        c.var_pncp.set(False)
        c.var_compras.set(False)
        c.salvar()
        self.assertTrue(self.msgs and "fonte" in self.msgs[-1][1])
        self.assertIsNotNone(p.cadastro)
        self.assertIsNone(A.monitor_por_nome("Sem fonte"))

    def test_barra_de_progresso_com_fila(self):
        import automacao
        import automacao_dados as A
        import automacoes
        mid = A.salvar_monitor({"nome": "P", "palavras": "led", "ufs": "MT", "dias_semana": "0,1,2,3,4"})
        original = automacao.executar_monitor

        def falso(m, origem="manual", progresso=None, **k):
            for pct in (20, 55, 90):
                progresso({"percentual": pct, "etapa": f"etapa {pct}", "fonte": "PNCP", "pagina": 1,
                           "total_paginas": 2, "registros": pct, "compativeis": 1, "decorrido": 1})
            return {"status": "concluida", "mensagem": "ok"}
        automacao.executar_monitor = falso
        try:
            automacoes.DialogoProgresso.mostrar = lambda self: None
            d = automacoes.DialogoProgresso(self.root, mid)
            fim = time.time() + 5
            while not d.fim and time.time() < fim:
                self.girar(1)
                time.sleep(0.05)
            self.assertTrue(d.fim)
            self.assertEqual(d.var_pct.get(), 100)
            self.assertEqual(d.campos["registros"].cget("text"), "90")
            d.destroy()
        finally:
            automacao.executar_monitor = original


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestRodapeGlobal(unittest.TestCase):
    def test_link_centralizado_e_abreviacao(self):
        import webbrowser
        import main
        abertos = []
        orig = webbrowser.open
        webbrowser.open = lambda u, *a, **k: abertos.append(u)
        root = tk.Tk()
        try:
            root.geometry("1100x60")
            r = main.RodapeGlobal(root)
            r.pack(fill="x", side="bottom")
            r.definir_status(r"C:\AtivaLICITEI\database\ativalicitei.db",
                             "1 licitações · 4 itens · 3 fornecedores  ·  1888 KB  ·  atualizado às 10:00:00")
            for _ in range(5):
                root.update()
            # o crédito fica no centro da largura total
            meio = r.centro.winfo_x() + r.centro.winfo_width() / 2
            self.assertLess(abs(meio - r.winfo_width() / 2), 3)
            # o texto da direita não invade o centro
            self.assertGreaterEqual(r.lb_status.winfo_x(), r.centro.winfo_x() + r.centro.winfo_width())
            self.assertIn("1888 KB", r.lb_status.cget("text"))
            r.lb_site.event_generate("<Button-1>")
            root.update()
            self.assertEqual(abertos, ["https://github.com/leomarsa/ativalicitei"])
            self.assertEqual(r.lb_site.cget("text"), "Leomar Soares de Almeida")
        finally:
            webbrowser.open = orig
            root.destroy()


if __name__ == "__main__":
    unittest.main()
