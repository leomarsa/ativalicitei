import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
try:
    from responsive_layout import densidade, MODOS
except ImportError as exc:  # computador/VM sem tkinter: os testes de interface são pulados
    raise unittest.SkipTest(f"tkinter indisponível: {exc}")

class TestAdaptive(unittest.TestCase):
    def test_matriz(self):
        for w,h in [(1280,720),(1366,768),(1440,900),(1600,900),(1920,1080),(2560,1440),(3840,2160)]:
            for dpi in (1,1.25,1.5):
                with self.subTest(w=w,h=h,dpi=dpi):
                    self.assertIn(densidade('Automático',w,h-40,dpi),MODOS[1:])
                    for modo in MODOS[1:]: self.assertEqual(densidade(modo,w,h,dpi),modo)
        self.assertEqual(densidade('Automático',1366,728),'Compacto')
        self.assertEqual(densidade('Automático',1920,1040),'Confortável')

    def test_radar_geometria(self):
        import tkinter as tk
        from unittest.mock import patch
        from types import SimpleNamespace
        import estilo as E, radar
        from responsive_layout import ResponsiveLayoutManager
        try: root = tk.Tk()
        except tk.TclError: self.skipTest('display indisponível')
        try:
            root.geometry('1176x650+0+0')
            E.aplicar_estilo(root)
            layout = ResponsiveLayoutManager(root, 'Compacto')
            with patch.object(radar.D, 'favoritos', return_value=set()), patch.object(radar.TelaBusca, '_carregar_estados'), patch.object(radar.TelaBusca, '_restaurar'):
                painel = radar.PainelRadar(root, SimpleNamespace())
                painel.pack(fill='both', expand=True)
                for i in range(20): painel.busca.tv.insert('', 'end', values=(i, 'Teste'))
                root.update()
                self.assertGreaterEqual(sum(bool(painel.busca.tv.bbox(i)) for i in painel.busca.tv.get_children()), 8)
                self.assertTrue(painel.busca.tv.winfo_ismapped())
        finally: root.destroy()

    def test_rolagem_bidirecional_formulario(self):
        import tkinter as tk
        import estilo as E
        try: root = tk.Tk()
        except tk.TclError: self.skipTest('display indisponível')
        try:
            root.geometry('500x300+0+0')
            q = E.QuadroRolavel(root)
            q.pack(fill='both', expand=True)
            for i in range(40): tk.Label(q.interior, text='Campo muito longo ' * 20).grid(row=i,column=0)
            for _ in range(4): root.update()
            self.assertTrue(q.barra.winfo_ismapped())
            self.assertTrue(q.barra_h.winfo_ismapped())
            q.canvas.yview_moveto(1); q.canvas.xview_moveto(1)
            self.assertGreater(q.canvas.yview()[0], 0)
            self.assertGreater(q.canvas.xview()[0], 0)
        finally: root.destroy()

    def test_nova_licitacao_direciona_ao_radar(self):
        from unittest.mock import Mock
        from types import SimpleNamespace
        from main import App
        from licitacoes import DialogoLicitacao
        app = SimpleNamespace(abrir_radar=Mock())
        App.nova_licitacao(app)
        app.abrir_radar.assert_called_once_with(copia=True)
        with self.assertRaises(ValueError): DialogoLicitacao(None)
