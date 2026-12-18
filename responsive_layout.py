import tkinter as tk
from tkinter import ttk
import sys

MODOS = ('Automático', 'Compacto', 'Normal', 'Confortável')

def area_util(root):
    if sys.platform == 'win32':
        try:
            import ctypes as c
            from ctypes import wintypes as w
            class Info(c.Structure):
                _fields_ = [('cbSize', w.DWORD), ('rcMonitor', w.RECT), ('rcWork', w.RECT), ('dwFlags', w.DWORD)]
            u = c.windll.user32
            u.MonitorFromWindow.restype = w.HANDLE
            u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
            u.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(Info)]
            info = Info(); info.cbSize = c.sizeof(info)
            if u.GetMonitorInfoW(u.MonitorFromWindow(root.winfo_id(), 2), c.byref(info)):
                r = info.rcWork
                return r.left, r.top, r.right-r.left, r.bottom-r.top
        except (OSError, AttributeError, tk.TclError):
            pass
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()

def densidade(modo, largura, altura, dpi=1):
    if modo in MODOS[1:]:
        return modo
    if largura/dpi < 1450 or altura/dpi < 820:
        return 'Compacto'
    if largura/dpi >= 1900 and altura/dpi >= 1000:
        return 'Confortável'
    return 'Normal'

class ResponsiveLayoutManager:
    def __init__(self, root, modo='Automático', salvar=None):
        self.root, self.salvar = root, salvar
        self.modo = modo if modo in MODOS else MODOS[0]
        self.atual = None
        self.job = None
        root.bind('<Configure>', self._evento, add='+')
        self.aplicar()

    def _evento(self, ev):
        if ev.widget is self.root:
            if self.job: self.root.after_cancel(self.job)
            self.job = self.root.after(100, self.aplicar)

    def escolher(self, modo):
        if modo not in MODOS: raise ValueError(modo)
        self.modo = modo
        if self.salvar: self.salvar(modo)
        self.aplicar()

    def aplicar(self):
        self.job = None
        if getattr(self.root, '_encerrando', False):
            return  # janela fechando: o after() pendente não mexe em widgets destruídos
        try:
            self._aplicar()
        except tk.TclError:
            pass  # a janela foi destruída entre o agendamento e a execução

    def _aplicar(self):
        _, _, w, h = area_util(self.root)
        if self.root.winfo_width() > 100:
            w, h = min(w, self.root.winfo_width()), min(h, self.root.winfo_height())
        dpi = float(self.root.tk.call('tk','scaling')) / (96/72)
        modo = densidade(self.modo, w, h, dpi)
        if modo == self.atual: return
        self.atual = modo
        aplicar_estilos(self.root, modo, dpi)
        if hasattr(self.root, '_atualizar_lateral'): self.root._atualizar_lateral()
        self.root.event_generate('<<ResponsiveLayout>>', when='tail')


def aplicar_estilos(widget, modo=None, dpi=None):
    """Tokens comuns para TTK e estilos especializados de todos os módulos."""
    root = widget.winfo_toplevel()
    gestor = getattr(root, "layout", None)
    modo = modo or getattr(gestor, "atual", None) or "Compacto"
    dpi = dpi if dpi is not None else float(root.tk.call("tk", "scaling"))/(96/72)
    p, v, row, fonte = {"Compacto": (6,2,22,9), "Normal": (12,6,28,10), "Confortável": (15,8,34,11)}[modo]
    st = ttk.Style(root)
    st.configure(".", font=("Segoe UI", fonte))
    for nome in ("TButton", "Header.TButton", "Verde.TButton", "Claro.TButton", "Apoio.TButton", "Contorno.Verde.TButton", "Cinza.TButton"):
        st.configure(nome, padding=(p,v))
    for nome in ("TEntry", "TCombobox"): st.configure(nome, padding=v)
    for nome in ("TNotebook.Tab", "Painel.TNotebook.Tab", "Radar.TNotebook.Tab"):
        st.configure(nome, padding=(p,v))
    for nome in ("Treeview", "Painel.Treeview"):
        st.configure(nome, rowheight=max(18,round(row*dpi)), font=("Segoe UI",fonte))
        st.configure(nome+".Heading", padding=(p,v))


def tooltip(widget, texto, habilitado=lambda: True):
    janela = None
    def mostrar(ev):
        nonlocal janela
        if not habilitado(): return
        janela = tk.Toplevel(widget)
        janela.overrideredirect(True)
        janela.geometry(f'+{ev.x_root+12}+{ev.y_root+12}')
        ttk.Label(janela, text=texto, padding=4).pack()
    def fechar(ev):
        nonlocal janela
        if janela is not None:
            janela.destroy(); janela = None
    widget.bind('<Enter>', mostrar, add='+')
    widget.bind('<Leave>', fechar, add='+')
    widget.bind('<Destroy>', fechar, add='+')
