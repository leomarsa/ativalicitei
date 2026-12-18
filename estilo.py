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
    w, h = max(200, min(w, sw - 32)), max(160, min(h, sh - 68))
    if pai is not None and pai.winfo_viewable():
        x = pai.winfo_rootx() + (pai.winfo_width() - w) // 2
        y = pai.winfo_rooty() + (pai.winfo_height() - h) // 2
    else:
        x, y = ox + (sw - w) // 2, oy + (sh - h) // 2
    janela.geometry(f"{w}x{h}+{max(ox, min(x, ox+sw-w))}+{max(oy, min(y, oy+sh-h))}")
    agendar(janela, 0, lambda: adaptar_rotulos(janela))


def adaptar_rotulos(widget):
    """Ajusta textos largos à largura real do seu contêiner, sem truncar conteúdo."""
    for filho in widget.winfo_children():
        if isinstance(filho, (tk.Label, ttk.Label)):
            try:
                base = int(filho.cget("wraplength") or 0)
                if base >= 600 and not getattr(filho, "_ativa_wrap", False):
                    filho._ativa_wrap = True
                    def ajustar(ev=None, w=filho, limite=base, pai=widget):
                        if w.winfo_exists() and pai.winfo_width() > 100:
                            w.configure(wraplength=min(limite, max(100, pai.winfo_width()-36)))
                    widget.bind("<Configure>", ajustar, add="+")
                    ajustar()
            except (ValueError, tk.TclError):
                pass
        elif not isinstance(filho, tk.Toplevel):
            adaptar_rotulos(filho)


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


class AreaDialogos(tk.Frame):
    """Pilha de páginas auxiliares na área de trabalho principal."""

    def __init__(self, app):
        super().__init__(app, bg=FUNDO)
        self.paginas = []
        self.encerrando = False
        self.grid_propagate(False)
        app.bind("<Escape>", self._escape, add="+")

    def _escape(self, _evento):
        if self.paginas and self.grab_current() is self.paginas[-1]:
            self.paginas[-1].fechar_pagina()
            return "break"

    def abrir(self, pagina):
        if pagina in self.paginas:
            return
        if self.paginas:
            self.paginas[-1]._pagina.pack_forget()
        else:
            self.grid(row=0, column=1, sticky="nsew")
            self.tkraise()
        self.paginas.append(pagina)
        pagina._pagina.pack(fill="both", expand=True)
        pagina.grab_set()
        pagina.focus_set()

    def destroy(self):
        self.encerrando = True
        super().destroy()

    def remover(self, pagina):
        if pagina not in self.paginas:
            return
        estava_visivel = self.paginas[-1] is pagina
        self.paginas.remove(pagina)
        if estava_visivel and not self.encerrando:
            if self.paginas:
                anterior = self.paginas[-1]
                anterior._pagina.pack(fill="both", expand=True)
                anterior.grab_set()
                anterior.focus_set()
            else:
                self.grid_remove()


class _JanelaDialogoIndependente(tk.Toplevel):
    encerrando = False

    def destroy(self):
        if not self.encerrando:
            self.encerrando = True
            super().destroy()


class Dialogo(tk.Frame):
    """Formulário integrado. Também funciona em raízes independentes de teste."""

    def __init__(self, master, titulo: str, largura=None, altura=None):
        raiz = master.winfo_toplevel()
        self.area_dialogos = getattr(raiz, "area_dialogos", None)
        self.janela_externa = None
        if self.area_dialogos is None:
            self.janela_externa = _JanelaDialogoIndependente(master)
            self.janela_externa.withdraw()
            self.janela_externa.transient(raiz)
        self._pagina = tk.Frame(self.area_dialogos, bg=FUNDO) if self.area_dialogos is not None else None
        super().__init__(self._pagina or self.janela_externa, bg=FUNDO)
        self._dono = master
        self._dimensoes = (largura, altura)
        self._acao_fechar = self.destroy
        self._titulo = titulo
        if self.janela_externa is not None:
            self.janela_externa.title(titulo)
            self.janela_externa.protocol("WM_DELETE_WINDOW", self.fechar_pagina)
            self.janela_externa.bind("<Escape>", lambda e: self.fechar_pagina())
        else:
            cab = ttk.Frame(self._pagina, padding=(12, 8))
            cab.pack(fill="x", side="top")
            ttk.Label(cab, text=titulo, style="Titulo.TLabel").pack(side="left")
            sep = ttk.Separator(self._pagina)
            sep.pack(fill="x", side="top")
            self._cabecalho_pagina = (cab, sep)
            rodape = ttk.Frame(self._pagina, padding=(12, 8))
            rodape.pack(fill="x", side="bottom")
            ttk.Button(rodape, text="Voltar", command=self.fechar_pagina).pack(side="left")
            ttk.Separator(self._pagina).pack(fill="x", side="bottom")
            self.pack(fill="both", expand=True)

    def title(self):
        return self._titulo

    def minsize(self, largura, altura):
        if self.janela_externa is not None:
            self.janela_externa.minsize(largura, altura)

    def protocol(self, nome, funcao):
        if nome == "WM_DELETE_WINDOW":
            self._acao_fechar = funcao

    def fechar_pagina(self):
        self._acao_fechar()

    def destroy(self):
        if not self.winfo_exists():
            return
        cancelar_agendamentos(self)
        if self.grab_current() is self:
            self.grab_release()
        super().destroy()
        if self.area_dialogos is not None:
            self.area_dialogos.remover(self)
            if not self.area_dialogos.encerrando:
                self._pagina.destroy()
        elif self.janela_externa is not None and self.janela_externa.winfo_exists():
            janela = self.janela_externa
            self.janela_externa = None
            janela.destroy()

    def _titulo_repetido(self) -> bool:
        """True se o conteúdo da tela já mostra o próprio título (ex.: "Composição de custos" duas vezes)."""
        alvo = " ".join(str(self._titulo).split()).casefold()
        pilha = [(self, 0)]
        while pilha:
            w, nivel = pilha.pop()
            if nivel > 5:
                continue
            if isinstance(w, (tk.Label, ttk.Label)):
                try:
                    if " ".join(str(w.cget("text")).split()).casefold() == alvo:
                        return True
                except tk.TclError:
                    pass
            pilha.extend((f, nivel + 1) for f in w.winfo_children())
        return False

    def _ocultar_fechar_duplicado(self):
        """Página integrada já tem "Voltar" no rodapé: o botão "Fechar" da própria tela sai (decisão do Leomar,
        2026-12-18). Só o que existe ao abrir; botões que viram "Fechar" depois (fim de um processo) ficam."""
        pilha = [self]
        while pilha:
            w = pilha.pop()
            pilha.extend(w.winfo_children())
            if isinstance(w, (ttk.Button, tk.Button)):
                try:
                    if str(w.cget("text")).strip().casefold() != "fechar":
                        continue
                    gerente = w.winfo_manager()
                    if gerente == "pack":
                        w.pack_forget()
                    elif gerente == "grid":
                        w.grid_remove()
                    elif gerente == "place":
                        w.place_forget()
                except tk.TclError:
                    pass

    def mostrar(self):
        if self.area_dialogos is not None:
            if getattr(self, "_cabecalho_pagina", None) and self._titulo_repetido():
                for w in self._cabecalho_pagina:   # evita o título duplicado no topo da página
                    w.pack_forget()
            self._ocultar_fechar_duplicado()
            self.area_dialogos.abrir(self)
        else:
            janela = self.janela_externa
            self.pack(fill="both", expand=True)
            centralizar(janela, self._dono.winfo_toplevel(), *self._dimensoes)
            janela.deiconify()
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
        row=linha, column=coluna, sticky="w", padx=(0, 6), pady=3)
    ent = ttk.Entry(parent, textvariable=var, width=largura)
    opcoes = {"sticky": "we", "padx": (0, 8), "pady": 3}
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
    """Área de formulário com duas direções de rolagem e barras apenas quando necessárias."""

    def __init__(self, parent, fundo=BRANCO, horizontal=True, **kw):
        super().__init__(parent, **kw)
        self.horizontal = horizontal
        self.canvas = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.barra_h = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.interior = ttk.Frame(self.canvas, style="Branco.TFrame", padding=(10, 8))
        self._janela = self.canvas.create_window(0, 0, window=self.interior, anchor="nw")
        self.canvas.configure(yscrollcommand=self.barra.set, xscrollcommand=self.barra_h.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.interior.bind("<Configure>", self._ajustar)
        self.canvas.bind("<Configure>", self._ajustar)
        self._top = self.winfo_toplevel()
        self._wheel_bind = self._top.bind("<MouseWheel>", self._roda, add="+")
        self.bind("<Destroy>", self._limpar, add="+")

    def _limpar(self, ev):
        if ev.widget is self:
            try: self._top.unbind("<MouseWheel>", self._wheel_bind)
            except tk.TclError: pass

    def _ajustar(self, _=None):
        largura = self.canvas.winfo_width()
        if self.horizontal:
            largura = max(largura, self.interior.winfo_reqwidth())
        self.canvas.itemconfigure(self._janela, width=largura)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        if self.interior.winfo_reqheight() > self.canvas.winfo_height()+2:
            self.barra.grid(row=0, column=1, sticky="ns")
        else:
            self.barra.grid_remove()
            self.canvas.yview_moveto(0)
        if self.horizontal and largura > self.canvas.winfo_width()+2:
            self.barra_h.grid(row=1, column=0, sticky="ew")
        else:
            self.barra_h.grid_remove()
            self.canvas.xview_moveto(0)

    def _roda(self, evento):
        if not self.winfo_ismapped() or not self.barra.winfo_ismapped(): return
        w = evento.widget
        while w is not None:
            if isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)): return
            if w is self:
                self.canvas.yview_scroll(int(-evento.delta/120) or (-1 if evento.delta>0 else 1), "units")
                return "break"
            w = getattr(w, "master", None)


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
