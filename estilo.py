"""
estilo.py - Identidade visual e pequenos utilitários de interface (Tkinter/TTK).
"""

import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from calculos import ErroValor, parse_decimal

# Paleta oficial
AZUL_PETROLEO = "#142D3B"
VERDE_PETROLEO = "#087E83"
VERDE_PETROLEO_ESCURO = "#066A6E"
FUNDO = "#F5F7FA"
BRANCO = "#FFFFFF"
TEXTO = "#243746"
POSITIVO = "#188658"
NEGATIVO = "#DC2626"
# Tons auxiliares discretos
TEXTO_SUAVE = "#6B7C8A"
BORDA = "#DCE3EA"
LINHA_ALTERNADA = "#F2F6F9"
FUNDO_PENDENTE = "#FFF7E6"
FUNDO_NEGATIVO = "#FDECEC"
FUNDO_POSITIVO = "#EAF6EF"
AMARELO = "#C99A06"
LARANJA = "#E46A12"

FONTE = "Segoe UI"
F_NORMAL = (FONTE, 10)
F_NEGRITO = (FONTE, 10, "bold")
F_PEQUENA = (FONTE, 9)
F_TITULO = (FONTE, 12, "bold")


def aplicar_estilo(root: tk.Tk) -> ttk.Style:
    root.configure(bg=FUNDO)
    root.option_add("*Font", F_NORMAL)
    root.option_add("*TCombobox*Listbox.font", F_NORMAL)
    st = ttk.Style(root)
    st.theme_use("clam")

    st.configure(".", font=F_NORMAL, background=FUNDO, foreground=TEXTO, bordercolor=BORDA)
    st.configure("TFrame", background=FUNDO)
    st.configure("Branco.TFrame", background=BRANCO)
    st.configure("Header.TFrame", background=AZUL_PETROLEO)
    st.configure("TLabel", background=FUNDO, foreground=TEXTO)
    st.configure("Branco.TLabel", background=BRANCO)
    st.configure("Suave.TLabel", foreground=TEXTO_SUAVE, font=F_PEQUENA)
    st.configure("SuaveBranco.TLabel", background=BRANCO, foreground=TEXTO_SUAVE, font=F_PEQUENA)
    st.configure("Titulo.TLabel", font=F_TITULO)
    st.configure("Valor.TLabel", background=BRANCO, font=F_NEGRITO)
    st.configure("TLabelframe", background=FUNDO, bordercolor=BORDA)
    st.configure("TLabelframe.Label", background=FUNDO, foreground=AZUL_PETROLEO, font=F_NEGRITO)
    st.configure("Branco.TLabelframe", background=BRANCO)
    st.configure("Branco.TLabelframe.Label", background=BRANCO, foreground=AZUL_PETROLEO, font=F_NEGRITO)
    st.configure("TRadiobutton", background=FUNDO)
    st.configure("Branco.TRadiobutton", background=BRANCO)
    st.configure("TCheckbutton", background=FUNDO)
    st.configure("Branco.TCheckbutton", background=BRANCO)
    st.configure("Progresso.Horizontal.TProgressbar", background=VERDE_PETROLEO, troughcolor="#E3EAF0",
                 bordercolor=BORDA, lightcolor=VERDE_PETROLEO, darkcolor=VERDE_PETROLEO)

    # Botões
    st.configure("TButton", padding=(12, 6), relief="solid", borderwidth=1, background=BRANCO,
                 foreground=TEXTO, bordercolor="#C3CED7", lightcolor=BRANCO, darkcolor=BRANCO, focuscolor=BRANCO)
    st.map("TButton", background=[("active", "#E8EEF3"), ("disabled", FUNDO)])
    st.configure("Accent.TButton", background=VERDE_PETROLEO, foreground=BRANCO, bordercolor=VERDE_PETROLEO,
                 lightcolor=VERDE_PETROLEO, darkcolor=VERDE_PETROLEO, font=F_NEGRITO)
    st.map("Accent.TButton", background=[("active", VERDE_PETROLEO_ESCURO), ("disabled", "#9BBFC1")],
           lightcolor=[("active", VERDE_PETROLEO_ESCURO)], darkcolor=[("active", VERDE_PETROLEO_ESCURO)],
           foreground=[("disabled", BRANCO)])
    st.configure("Perigo.TButton", foreground=NEGATIVO)
    st.configure("Contorno.TButton", foreground=VERDE_PETROLEO, bordercolor=VERDE_PETROLEO, font=F_NEGRITO)
    st.configure("Header.TButton", background=VERDE_PETROLEO, foreground=BRANCO,
                 bordercolor=VERDE_PETROLEO, padding=(10, 4))
    st.map("Header.TButton", background=[("active", VERDE_PETROLEO_ESCURO)])

    # Campos
    st.configure("TEntry", fieldbackground=BRANCO, bordercolor=BORDA, padding=4)
    st.map("TEntry", bordercolor=[("focus", VERDE_PETROLEO)], lightcolor=[("focus", VERDE_PETROLEO)])
    st.configure("Erro.TEntry", fieldbackground="#FFF1F1", bordercolor=NEGATIVO)
    st.configure("TCombobox", fieldbackground=BRANCO, background=BRANCO, bordercolor=BORDA, padding=4,
                 arrowcolor=AZUL_PETROLEO)
    st.map("TCombobox", fieldbackground=[("readonly", BRANCO)], bordercolor=[("focus", VERDE_PETROLEO)])

    # Abas
    st.configure("TNotebook", background=FUNDO, bordercolor=BORDA)
    st.configure("TNotebook.Tab", padding=(14, 6), background="#E6ECF1", foreground=TEXTO)
    st.map("TNotebook.Tab", background=[("selected", BRANCO)], foreground=[("selected", AZUL_PETROLEO)])

    # Tabela
    st.configure("Treeview", background=BRANCO, fieldbackground=BRANCO, foreground=TEXTO,
                 rowheight=28, bordercolor=BORDA, font=F_NORMAL)
    st.map("Treeview", background=[("selected", VERDE_PETROLEO)], foreground=[("selected", BRANCO)])
    st.configure("Treeview.Heading", background=AZUL_PETROLEO, foreground=BRANCO,
                 font=(FONTE, 9, "bold"), relief="flat", padding=(6, 6))
    st.map("Treeview.Heading", background=[("active", "#1E4054")])
    return st


def centralizar(janela: tk.Toplevel, pai=None, largura=None, altura=None):
    janela.update_idletasks()
    w = largura or janela.winfo_reqwidth()
    h = altura or janela.winfo_reqheight()
    from responsive_layout import area_util
    ox, oy, sw, sh = area_util(pai or janela)
    w, h = min(w, sw - 40), min(h, sh - 80)
    if pai is not None and pai.winfo_viewable():
        x = pai.winfo_rootx() + (pai.winfo_width() - w) // 2
        y = pai.winfo_rooty() + (pai.winfo_height() - h) // 2
    else:
        x, y = ox + (sw - w) // 2, oy + (sh - h) // 2
    janela.geometry(f"{w}x{h}+{max(ox, min(x, ox+sw-w))}+{max(oy, min(y, oy+sh-h))}")


def agendar(widget, atraso, callback):
    """Agenda no Tk e cancela automaticamente ao destruir o widget."""
    if not hasattr(widget, "_ativa_agendamentos"):
        widget._ativa_agendamentos = set()
        def ao_destruir(evento):
            if evento.widget is widget:
                for ident in tuple(widget._ativa_agendamentos):
                    try:
                        widget.after_cancel(ident)
                    except tk.TclError:
                        pass
                widget._ativa_agendamentos.clear()
        widget.bind("<Destroy>", ao_destruir, add="+")
    def executar():
        widget._ativa_agendamentos.discard(ident)
        if widget.winfo_exists():
            callback()
    ident = widget.after(atraso, executar)
    widget._ativa_agendamentos.add(ident)
    return ident


def cancelar_agendamentos(widget):
    """Cancela callbacks Tcl registrados pelo widget e seus descendentes."""
    try:
        comandos = {}
        pendentes = [widget]
        while pendentes:
            atual = pendentes.pop()
            comandos.update({nome: atual for nome in (getattr(atual, "_tclCommands", None) or ())})
            pendentes.extend(atual.winfo_children())
        for ident in widget.tk.splitlist(widget.tk.call("after", "info")):
            try:
                info = widget.tk.splitlist(widget.tk.call("after", "info", ident))
                if info and info[0] in comandos:
                    comandos[info[0]].after_cancel(ident)
            except tk.TclError:
                pass
    except tk.TclError:
        pass


class Dialogo(tk.Toplevel):
    """Janela modal padrão (fundo claro, centralizada, Esc fecha)."""

    def __init__(self, master, titulo: str, largura=None, altura=None):
        super().__init__(master)
        self.withdraw()
        self.title(titulo)
        self.configure(bg=FUNDO)
        self.transient(master.winfo_toplevel())
        self.bind("<Escape>", lambda e: self.destroy())
        self._dimensoes = (largura, altura)

    def destroy(self):
        cancelar_agendamentos(self)
        super().destroy()

    def mostrar(self):
        centralizar(self, self.master.winfo_toplevel(), *self._dimensoes)
        self.deiconify()
        self.grab_set()
        self.focus_set()


def ler_decimal(var: tk.StringVar, campo: str, erros: list):
    """Lê um StringVar como Decimal; registra o erro (sem exceção) se inválido."""
    try:
        return parse_decimal(var.get(), campo)
    except ErroValor as exc:
        erros.append(str(exc))
        return None


def confirmar(pai, titulo, mensagem) -> bool:
    return messagebox.askyesno(titulo, mensagem, parent=pai, icon="warning")


def erro(pai, mensagem, titulo="Verifique os dados"):
    messagebox.showerror(titulo, mensagem, parent=pai)


def info(pai, mensagem, titulo="AtivaLICITEI"):
    messagebox.showinfo(titulo, mensagem, parent=pai)


def campo(parent, linha, coluna, rotulo, var, largura=18, estilo_fundo="", **grid):
    """Cria rótulo + Entry em grade. Retorna o Entry."""
    ttk.Label(parent, text=rotulo, style=estilo_fundo + "TLabel" if estilo_fundo else "TLabel").grid(
        row=linha, column=coluna, sticky="w", padx=(0, 6), pady=4)
    ent = ttk.Entry(parent, textvariable=var, width=largura)
    opcoes = {"sticky": "we", "padx": (0, 14), "pady": 4}
    opcoes.update(grid)
    ent.grid(row=linha, column=coluna + 1, **opcoes)
    return ent


def tabela_com_rolagem(parent, colunas, alturas=12, **kw):
    """Treeview com barras de rolagem vertical e horizontal dentro de um Frame."""
    quadro = ttk.Frame(parent)
    tv = ttk.Treeview(quadro, columns=[c[0] for c in colunas], show="headings", height=alturas, **kw)
    vs = ttk.Scrollbar(quadro, orient="vertical", command=tv.yview)
    hs = ttk.Scrollbar(quadro, orient="horizontal", command=tv.xview)
    tv.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
    for chave, titulo, largura, alinh in colunas:
        tv.heading(chave, text=titulo, anchor="center")
        tv.column(chave, width=largura, minwidth=40, anchor=alinh, stretch=False)
    tv.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    quadro.rowconfigure(0, weight=1)
    quadro.columnconfigure(0, weight=1)
    tv.tag_configure("par", background=BRANCO)
    tv.tag_configure("impar", background=LINHA_ALTERNADA)
    return quadro, tv


class QuadroRolavel(ttk.Frame):
    """Frame com rolagem vertical automática (para abas com muitos campos)."""

    def __init__(self, parent, fundo=BRANCO, horizontal=False, **kw):
        super().__init__(parent, **kw)
        self.horizontal = horizontal
        self.canvas = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.interior = ttk.Frame(self.canvas, style="Branco.TFrame", padding=(16, 12))
        self._janela = self.canvas.create_window(0, 0, window=self.interior, anchor="nw")
        self.canvas.configure(yscrollcommand=self.barra.set)
        if horizontal:
            self.barra_h = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
            self.canvas.configure(xscrollcommand=self.barra_h.set)
            self.barra_h.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.interior.bind("<Configure>", self._ajustar)
        self.canvas.bind("<Configure>", self._ajustar)
        self.interior.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._roda))
        self.interior.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _ajustar(self, _=None):
        largura = self.canvas.winfo_width()
        if self.horizontal:
            largura = max(largura, self.interior.winfo_reqwidth())
        self.canvas.itemconfigure(self._janela, width=largura)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        precisa = self.interior.winfo_reqheight() > self.canvas.winfo_height() + 2
        if precisa and not self.barra.winfo_ismapped():
            self.barra.pack(side="right", fill="y")
        elif not precisa and self.barra.winfo_ismapped():
            self.barra.pack_forget()
            self.canvas.yview_moveto(0)

    def _roda(self, evento):
        if self.barra.winfo_ismapped():
            self.canvas.yview_scroll(int(-evento.delta / 120), "units")


def em_segundo_plano(widget, tarefa, ao_concluir, ao_falhar=None, intervalo=120):
    """Executa tarefa() numa thread (sem travar a interface) e chama ao_concluir(resultado) ou
    ao_falhar(exceção) de volta na thread do Tkinter (a fila é lida com after())."""
    import queue
    import threading
    fila = queue.Queue()

    def rodar():
        try:
            fila.put((True, tarefa()))
        except Exception as exc:  # noqa: BLE001
            fila.put((False, exc))

    def verificar():
        try:
            ok, valor = fila.get_nowait()
        except queue.Empty:
            try:
                agendar(widget, intervalo, verificar)
            except tk.TclError:
                pass
            return
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        if ok:
            ao_concluir(valor)
        elif ao_falhar:
            ao_falhar(valor)

    threading.Thread(target=rodar, daemon=True).start()
    agendar(widget, intervalo, verificar)


def abrir_no_sistema(caminho):
    """Abre arquivo/pasta com o programa padrão do sistema operacional."""
    if sys.platform.startswith("win"):
        os.startfile(caminho)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", caminho])
    else:
        subprocess.Popen(["xdg-open", caminho])
