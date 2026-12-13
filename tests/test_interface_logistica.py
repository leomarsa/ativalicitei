import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
"""Janela Logística e deslocamento no padrão visual atual (v3.4.2): cabeçalho com atalhos para Configurações,
cartões de indicadores, etapas do fluxo e resumo sempre visível. Os cálculos não mudam."""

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


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestJanelaLogistica(BaseBanco):
    def setUp(self):
        super().setUp()
        import database
        import estilo as E
        database.fechar()
        database.inicializar(os.path.join(self.dir, "m.db"), criar_modelo=True)
        self.lic = database.conexao().execute("SELECT id FROM licitacoes ORDER BY id LIMIT 1").fetchone()[0]
        self._orig = (E.erro, E.info, E.confirmar)
        E.erro = E.info = lambda *a, **k: None
        E.confirmar = lambda *a, **k: True
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)
        self.raiz.geometry("1366x728+0+0")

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

    def test_etapas_cartoes_e_atalhos(self):
        import logistica
        j = logistica.JanelaLogistica(self.raiz, self.lic)
        self.girar()
        self.assertEqual(len(j.cards.winfo_children()), 5)
        self.assertEqual(j.etapa_ok, {"Origem (Emitente)": False, "Veículos": False, "Destino da licitação": False,
                                      "Trajetos": False})
        logistica.salvar_empresa({"razao_social": "X", "municipio": "Cuiabá", "uf": "MT"})
        vid = logistica.salvar_veiculo({"descricao": "Van", "consumo_km_l": Decimal("9"), "preco_litro": Decimal("6"),
                                        "ativo": True})
        logistica.salvar_endereco_licitacao(self.lic, {"municipio": "Várzea Grande", "uf": "MT"})
        logistica.salvar_trajeto(self.lic, {"finalidade": "entrega", "escopo": "licitacao", "veiculo_id": vid,
                                            "distancia_ida_km": Decimal("28"), "retorno": 1,
                                            "viagens": Decimal("2")})
        j.recarregar()
        self.girar()
        self.assertTrue(all(j.etapa_ok.values()), j.etapa_ok)
        self.assertEqual(len(j.tv.get_children()), 1)
        self.assertTrue(j.txt.winfo_viewable())                       # resumo visível mesmo em 1366×768
        # atalhos do cabeçalho abrem Configurações nas abas certas
        j.lk_emitente.event_generate("<Button-1>")
        self.girar()
        import configuracoes_ui
        cfg = configuracoes_ui._instancia
        self.assertEqual(cfg.nb.tab(cfg.nb.select(), "text").strip(), "Emitente")
        cfg.destroy()                                                  # Configurações é modal: fecha antes
        self.girar()
        j.lk_veiculos.event_generate("<Button-1>")
        self.girar()
        cfg = configuracoes_ui._instancia
        self.assertEqual(cfg.nb.tab(cfg.nb.select(), "text").strip(), "Veículos")
        cfg.destroy()
        j.destroy()


if __name__ == "__main__":
    unittest.main()
