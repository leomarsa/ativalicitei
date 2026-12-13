import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
try:
    import tkinter as tk
    import estilo as E
except ImportError as exc:  # computador/VM sem tkinter: os testes de interface são pulados
    raise unittest.SkipTest(f"tkinter indisponível: {exc}")

class TestAgendamentos(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tkinter/display indisponível")
        self.addCleanup(self.root.destroy)
    def test_destruir_widget_cancela_callback_sem_afetar_outros(self):
        w = tk.Frame(self.root)
        outro = tk.Frame(self.root)
        chamado=[]
        ident=E.agendar(w, 0, lambda: chamado.append("destruido"))
        E.agendar(outro, 0, lambda: chamado.append("outro"))
        w.destroy()
        self.root.update()
        self.assertNotIn(ident, self.root.tk.splitlist(self.root.tk.call("after","info")))
        self.assertEqual(chamado, ["outro"])
    def test_cancelar_agendamentos_respeita_dono(self):
        w=tk.Frame(self.root)
        ident=w.after(1000, lambda: None)
        E.cancelar_agendamentos(self.root)
        self.assertNotIn(ident, self.root.tk.splitlist(self.root.tk.call("after","info")))
        w.destroy()
