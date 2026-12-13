import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
"""Configurações (v3.4.1): Salvar/Cancelar sempre visíveis mesmo em tela pequena, abas Emitente e Veículos
(vindas da Logística), gravação só do que mudou, atalhos antigos da Logística e validação dos percentuais."""

import os
import sys
import time
import unittest
from decimal import Decimal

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


@unittest.skipUnless(TEM_TK, "tkinter indisponível")
class TestValidacao(unittest.TestCase):
    def test_validar_geral(self):
        import configuracoes_ui as C
        self.assertEqual(C.validar_geral({"impostos_padrao": Decimal(10), "margem_padrao": Decimal(20)}), [])
        self.assertTrue(C.validar_geral({"margem_padrao": Decimal(100)}))
        self.assertTrue(C.validar_geral({"impostos_padrao": Decimal(50), "margem_padrao": Decimal(50)}))
        self.assertTrue(C.validar_geral({"margem_minima_referencia": Decimal(15), "lance_margem_ideal": Decimal(10)}))
        self.assertEqual(C.validar_geral({}), [])


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestJanelaConfiguracoes(BaseBanco):
    def setUp(self):
        super().setUp()
        import estilo as E
        self.msgs = []
        self._orig = (E.erro, E.info, E.confirmar)
        E.erro = lambda pai, m, *a, **k: self.msgs.append(("erro", m))
        E.info = lambda pai, m, *a, **k: self.msgs.append(("info", m))
        E.confirmar = lambda *a, **k: True
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)
        self.raiz.geometry("1280x600+0+0")

    def tearDown(self):
        import configuracoes_ui
        import estilo as E
        E.erro, E.info, E.confirmar = self._orig
        configuracoes_ui._instancia = None
        self.raiz.destroy()
        super().tearDown()

    def girar(self, n=5):
        for _ in range(n):
            self.raiz.update()
            time.sleep(0.02)

    def test_botoes_sempre_visiveis_em_todas_as_abas(self):
        import configuracoes_ui as C
        w = C.abrir(self.raiz)
        w.geometry("1100x520+0+0")                 # menor que as abas mais altas (IA)
        for aba in C.ABAS:
            w.selecionar(aba)
            self.girar()
            for bt in (w.bt_salvar, w.bt_cancelar):
                self.assertTrue(bt.winfo_viewable(), aba)
                fim = bt.winfo_rooty() + bt.winfo_height()
                self.assertLessEqual(fim, w.winfo_rooty() + w.winfo_height(), aba)
        self.assertEqual([w.nb.tab(t, "text").strip() for t in w.nb.tabs()],
                         ["Geral", "Emitente", "Veículos", "Inteligência Artificial", "Segurança e Credenciais"])

    def test_salvar_grava_geral_e_emitente_sem_perder_dados(self):
        import configuracoes_ui as C
        import database
        import logistica
        logistica.salvar_empresa({"razao_social": "ATIVA TESTE", "nome_fantasia": "ATIVA", "cnpj": "",
                                  "municipio": "Cuiabá", "uf": "MT"})
        logistica.salvar_financeiros_empresa({"regime_tributario": "Simples Nacional",
                                              "capital_giro_disponivel": Decimal("50000")})
        w = C.abrir(self.raiz)
        self.girar()
        self.assertEqual(w.emitente.v["razao_social"].get(), "ATIVA TESTE")      # dados existentes carregados
        self.assertEqual(w.emitente.end.dados([])["municipio"], "Cuiabá")
        self.assertFalse(w.alterado())
        w.emitente.v["cnpj"].set("12.345.678/0001-90")
        w.v["margem_padrao"].set("15")
        self.assertTrue(w.alterado())
        w.salvar()
        self.girar()
        self.assertFalse(w.winfo_exists())
        emp = logistica.obter_empresa()
        self.assertEqual(emp["cnpj"], "12.345.678/0001-90")
        self.assertEqual(emp["municipio"], "Cuiabá")
        self.assertEqual(logistica.dados_financeiros_empresa()["regime_tributario"], "Simples Nacional")
        self.assertEqual(Decimal(database.obter_config("margem_padrao")), Decimal("15"))
        self.assertEqual(database.obter_config("empresa"), "ATIVA")     # nome definido pelo emitente preservado

    def test_tributos_nao_marcam_analises_sem_alteracao(self):
        import configuracoes_ui as C
        import logistica
        w = C.abrir(self.raiz)
        self.girar()
        self.assertEqual(w.emitente.salvar_tudo(), [])                # nada mudou: nada gravado
        w.emitente.fv["capital_giro_disponivel"].set("-5")
        w.salvar()
        self.girar()
        self.assertTrue(w.winfo_exists())                              # erro: janela continua aberta
        self.assertTrue(any("negativos" in m for t, m in self.msgs if t == "erro"))
        self.assertIsNone(logistica.dados_financeiros_empresa()["capital_giro_disponivel"])

    def test_atalhos_da_logistica_abrem_configuracoes(self):
        import logistica
        chamadas = []
        j = logistica.JanelaEmpresa(self.raiz, ao_alterar=lambda: chamadas.append(1), aba=2)
        self.girar()
        self.assertEqual(j.nb.index(j.nb.select()), 1)                       # aba Emitente
        self.assertEqual(j.emitente.nb.index(j.emitente.nb.select()), 2)     # sub-aba Locais de saída
        self.assertIs(logistica.JanelaVeiculos(self.raiz), j)                 # mesma janela, aba Veículos
        self.assertEqual(j.nb.index(j.nb.select()), 2)
        v = j.veiculos
        v.v["descricao"].set("Van teste")
        v.v["consumo_km_l"].set("9")
        v.v["preco_litro"].set("6,50")
        v.salvar()
        self.assertEqual([x["descricao"] for x in logistica.listar_veiculos()], ["Van teste"])
        self.assertEqual(chamadas, [1])                                       # logística avisada na hora
        j.cancelar()


if __name__ == "__main__":
    unittest.main()
