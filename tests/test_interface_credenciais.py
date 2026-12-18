"""Tela Segurança e Credenciais (v3.2): tabela sempre mascarada, cadastro com campo mascarado, ativar/desativar e
exclusão com confirmação. Credenciais fictícias; exige tkinter, display e a biblioteca cryptography."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import credenciais as C  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


@unittest.skipUnless(TEM_TK and C.aesgcm_disponivel(), "tkinter/display ou cryptography indisponível")
class TestTelaCredenciais(BaseBanco):
    def setUp(self):
        super().setUp()
        import estilo as E
        C.esquecer_chave_em_memoria()
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar)
        self.msgs, self.resposta = [], True
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1] if len(a) > 1 else k))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1] if len(a) > 1 else k))
        E.confirmar = lambda *a, **k: self.resposta
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)

    def tearDown(self):
        self.E.erro, self.E.info, self.E.confirmar = self._orig
        self.raiz.destroy()
        C.esquecer_chave_em_memoria()
        super().tearDown()

    def girar(self):
        for _ in range(4):
            self.raiz.update()
            time.sleep(0.02)

    def test_cadastro_mascara_e_exclusao(self):
        import credenciais_ui as CU
        C.salvar("evolution", "EVO-FICTICIA-123456789")
        aba = CU.AbaCredenciais(self.raiz)
        aba.pack()
        self.girar()
        vals = aba.tv.item("evolution", "values")
        self.assertNotIn("EVO-FICTICIA-123456789", " ".join(map(str, vals)))
        self.assertEqual(vals[2], "EVO••••••6789")
        d = CU.DialogoCredencial(aba, None, ao_salvar=aba.carregar)
        self.assertEqual(str(d.ent.cget("show")), "•")
        d.var_int.set(next(k for k, v in d.opcoes.items() if v == "openai"))
        d.var_val.set("sk-FICTICIA-0000000000001")
        d.salvar()
        self.girar()
        self.assertEqual(C.obter("openai"), "sk-FICTICIA-0000000000001")
        self.assertTrue(aba.tv.exists("openai"))
        aba.tv.selection_set("openai")
        self.resposta = False
        aba.excluir()
        self.assertTrue(C.existe("openai"))
        self.resposta = True
        aba.excluir()
        self.assertFalse(C.existe("openai", somente_ativa=False))
        aba.tv.selection_set("evolution")
        aba.alternar()
        self.assertFalse(C.existe("evolution"))
        self.assertEqual(aba.tv.set("evolution", "situacao"), "Inativa")


if __name__ == "__main__":
    unittest.main()
