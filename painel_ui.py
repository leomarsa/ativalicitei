"""
painel_ui.py - Componentes visuais das telas de automação (WhatsApp Connect, Automações, Agente de IA, Histórico).

Mesma identidade do Dashboard: fundo claro, cartões brancos com borda suave, verde #16A34A para ações
principais, azul-marinho #102B49 nos títulos. Os ícones são desenhados em Canvas (não dependem de fontes
de símbolos instaladas no Windows).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import estilo as E
from dashboard import AZUL, BORDA, BRANCO, CRITICO, FONTE, FUNDO, SUAVE, TEXTO, VERDE, VERDE_CLARO, VERDE_ESC, \
    _estilos, caixa  # noqa: F401 - reexportados para as telas

AMARELO = "#F59E0B"
CINZA = "#94A3B8"
SELOS = {  # código -> (fundo, texto, ponto)
    "ok": ("#DCFCE7", "#166534", VERDE),
    "erro": ("#FEE2E2", "#991B1B", CRITICO),
    "alerta": ("#FEF3C7", "#92400E", AMARELO),
    "neutro": ("#E2E8F0", "#334155", "#64748B"),
    "info": ("#DBEAFE", "#1E40AF", "#2563EB"),
}


def estilos(widget):
    _estilos(widget)
    st = ttk.Style(widget)
    st.configure("Contorno.Verde.TButton", background=BRANCO, foreground=E.VERDE_PETROLEO_ESCURO,
                 bordercolor=E.VERDE_PETROLEO, lightcolor=BRANCO, darkcolor=BRANCO, font=(FONTE, 10, "bold"),
                 padding=(8, 4))
    st.map("Contorno.Verde.TButton", background=[("active", "#E6F3F3"), ("disabled", BRANCO)],
           foreground=[("disabled", CINZA)], bordercolor=[("disabled", BORDA)])
    st.configure("Cinza.TButton", background="#E2E8F0", foreground="#64748B", bordercolor="#E2E8F0",
                 lightcolor="#E2E8F0", darkcolor="#E2E8F0", font=(FONTE, 10, "bold"), padding=(8, 4))
    st.map("Cinza.TButton", background=[("active", "#CBD5E1")])
    st.configure("Perigo.Mini.TButton", background=BRANCO, foreground=CRITICO, bordercolor="#FECACA",
                 padding=(6, 2), font=(FONTE, 9))
    st.configure("Painel.TNotebook", background=FUNDO, bordercolor=BORDA, tabmargins=(0, 0, 0, 0))
    st.configure("Painel.TNotebook.Tab", padding=(8, 4), background="#E8EEF4", foreground=SUAVE,
                 font=(FONTE, 10, "bold"))
    st.map("Painel.TNotebook.Tab", background=[("selected", BRANCO)], foreground=[("selected", AZUL)])
    st.configure("Branco.TCheckbutton", background=BRANCO, foreground=TEXTO)
    st.configure("Branco.TRadiobutton", background=BRANCO, foreground=TEXTO)
    from responsive_layout import aplicar_estilos
    aplicar_estilos(widget)


# ==========================================================================
# Ícones desenhados
# ==========================================================================

def icone_whatsapp(cv: tk.Canvas, x, y, r, cor=VERDE, fundo=BRANCO):
    """Balão de conversa com telefone (estilizado, sem reproduzir a marca)."""
    cv.create_oval(x - r, y - r, x + r, y + r, outline=cor, width=max(2, r // 6))
    cv.create_polygon(x - r * 0.75, y + r * 0.55, x - r * 1.05, y + r * 1.05, x - r * 0.25, y + r * 0.9,
                      fill=fundo, outline="")
    cv.create_line(x - r * 0.72, y + r * 0.6, x - r * 1.0, y + r * 1.0, x - r * 0.3, y + r * 0.88, fill=cor,
                   width=max(2, r // 6))
    k = r * 0.42
    cv.create_arc(x - k, y - k, x + k, y + k, start=200, extent=160, style="arc", outline=cor, width=max(2, r // 5))
    cv.create_oval(x - k - 3, y - 3, x - k + 5, y + 5, fill=cor, outline=cor)
    cv.create_oval(x + k - 5, y - 3, x + k + 3, y + 5, fill=cor, outline=cor)


def icone(pai, tipo: str, tam=26, cor=AZUL, fundo=BRANCO) -> tk.Canvas:
    cv = tk.Canvas(pai, width=tam, height=tam, bg=fundo, highlightthickness=0, bd=0)
    m, w = tam / 2, max(1.6, tam / 14)
    if tipo == "servidor":
        for i in range(2):
            y0 = tam * (0.16 + i * 0.36)
            cv.create_rectangle(tam * .14, y0, tam * .86, y0 + tam * .3, outline=cor, width=w)
            cv.create_oval(tam * .24, y0 + tam * .12, tam * .3, y0 + tam * .18, fill=cor, outline=cor)
    elif tipo == "camadas":
        for i in range(3):
            y0 = tam * (0.22 + i * 0.18)
            cv.create_polygon(m, y0, tam * .88, y0 + tam * .16, m, y0 + tam * .32, tam * .12, y0 + tam * .16,
                              outline=cor, fill=fundo, width=w)
    elif tipo == "whatsapp":
        icone_whatsapp(cv, m, m - tam * .04, tam * .36, cor, fundo)
    elif tipo == "link":
        cv.create_oval(tam * .12, tam * .38, tam * .56, tam * .7, outline=cor, width=w)
        cv.create_oval(tam * .44, tam * .3, tam * .88, tam * .62, outline=cor, width=w)
    elif tipo == "escudo":
        cv.create_polygon(m, tam * .1, tam * .86, tam * .26, tam * .8, tam * .62, m, tam * .9, tam * .2, tam * .62,
                          tam * .14, tam * .26, outline=cor, fill=fundo, width=w)
    elif tipo == "sino":
        cv.create_arc(tam * .22, tam * .16, tam * .78, tam * .8, start=0, extent=180, style="arc", outline=cor, width=w)
        cv.create_line(tam * .22, tam * .48, tam * .22, tam * .68, tam * .78, tam * .68, tam * .78, tam * .48,
                       fill=cor, width=w)
        cv.create_oval(m - 2, tam * .72, m + 2, tam * .82, fill=cor, outline=cor)
    elif tipo == "robo":
        cv.create_rectangle(tam * .18, tam * .32, tam * .82, tam * .84, outline=cor, width=w)
        cv.create_line(m, tam * .14, m, tam * .32, fill=cor, width=w)
        cv.create_oval(tam * .32, tam * .5, tam * .42, tam * .6, fill=cor, outline=cor)
        cv.create_oval(tam * .58, tam * .5, tam * .68, tam * .6, fill=cor, outline=cor)
    elif tipo == "cadeado":
        cv.create_arc(tam * .3, tam * .12, tam * .7, tam * .6, start=0, extent=180, style="arc", outline=cor, width=w)
        cv.create_line(tam * .3, tam * .36, tam * .3, tam * .46, fill=cor, width=w)
        cv.create_line(tam * .7, tam * .36, tam * .7, tam * .46, fill=cor, width=w)
        cv.create_rectangle(tam * .2, tam * .46, tam * .8, tam * .88, outline=cor, width=w)
    elif tipo == "raio":
        cv.create_polygon(tam * .58, tam * .08, tam * .22, tam * .56, tam * .48, tam * .56, tam * .4, tam * .92,
                          tam * .8, tam * .42, tam * .52, tam * .42, outline=cor, fill=fundo, width=w)
    elif tipo == "relogio":
        cv.create_oval(tam * .12, tam * .12, tam * .88, tam * .88, outline=cor, width=w)
        cv.create_line(m, m, m, tam * .28, fill=cor, width=w)
        cv.create_line(m, m, tam * .68, m, fill=cor, width=w)
    elif tipo == "engrenagem":
        cv.create_oval(tam * .24, tam * .24, tam * .76, tam * .76, outline=cor, width=w * 1.6)
        cv.create_oval(tam * .4, tam * .4, tam * .6, tam * .6, outline=cor, width=w)
    else:  # info
        cv.create_oval(tam * .12, tam * .12, tam * .88, tam * .88, outline=cor, width=w)
        cv.create_line(m, tam * .44, m, tam * .72, fill=cor, width=w)
        cv.create_oval(m - 1.5, tam * .28, m + 1.5, tam * .34, fill=cor, outline=cor)
    return cv


def desenhar_celular(cv: tk.Canvas, x, y, alt=96, cor="#334155"):
    lar = alt * 0.58
    cv.create_rectangle(x - lar / 2, y - alt / 2, x + lar / 2, y + alt / 2, outline=cor, width=4)
    cv.create_line(x - 8, y - alt / 2 + 9, x + 8, y - alt / 2 + 9, fill=cor, width=3)
    icone_whatsapp(cv, x, y - 2, alt * 0.17, cor, BRANCO)


# ==========================================================================
# Widgets
# ==========================================================================

class Selo(tk.Frame):
    """Selo arredondado com ponto colorido: ● Não configurado / ● Inativo / ● Conectado."""

    def __init__(self, pai, texto="", tipo="neutro", fundo_pai=BRANCO):
        super().__init__(pai, bg=fundo_pai)
        self.cv = tk.Canvas(self, height=28, bg=fundo_pai, highlightthickness=0, bd=0)
        self.cv.pack()
        self.definir(texto, tipo)

    def definir(self, texto, tipo="neutro"):
        fundo, cor_txt, ponto = SELOS.get(tipo, SELOS["neutro"])
        cv = self.cv
        cv.delete("all")
        fonte = (FONTE, 10)
        tmp = cv.create_text(0, 0, text=texto, font=fonte, anchor="nw")
        x0, y0, x1, y1 = cv.bbox(tmp)
        cv.delete(tmp)
        larg = (x1 - x0) + 34
        r = 12
        cv.configure(width=larg + 2)
        cv.create_oval(1, 2, 1 + 2 * r, 2 + 2 * r, fill=fundo, outline=fundo)
        cv.create_oval(larg - 2 * r, 2, larg, 2 + 2 * r, fill=fundo, outline=fundo)
        cv.create_rectangle(1 + r, 2, larg - r, 2 + 2 * r, fill=fundo, outline=fundo)
        cv.create_oval(12, 11, 20, 19, fill=ponto, outline=ponto)
        cv.create_text(25, 14, text=texto, font=fonte, fill=cor_txt, anchor="w")


class Interruptor(tk.Canvas):
    """Chave liga/desliga (toggle) no estilo do mockup."""

    def __init__(self, pai, variavel: tk.BooleanVar, comando=None, bloqueado=False, fundo=BRANCO):
        super().__init__(pai, width=50, height=28, bg=fundo, highlightthickness=0, bd=0,
                         cursor="arrow" if bloqueado else "hand2")
        self.var, self.comando, self.bloqueado = variavel, comando, bloqueado
        self.bind("<Button-1>", self._clicar)
        self.var.trace_add("write", lambda *a: self._desenhar())
        self._desenhar()

    def _clicar(self, _=None):
        if self.bloqueado:
            return
        self.var.set(not self.var.get())
        if self.comando:
            self.comando()

    def _desenhar(self):
        self.delete("all")
        on = bool(self.var.get())
        cor = VERDE if on else "#CBD5E1"
        if self.bloqueado and on:
            cor = "#4ADE80"
        self.create_oval(2, 3, 24, 25, fill=cor, outline=cor)
        self.create_oval(26, 3, 48, 25, fill=cor, outline=cor)
        self.create_rectangle(13, 3, 37, 25, fill=cor, outline=cor)
        x = 37 if on else 13
        self.create_oval(x - 9, 5, x + 9, 23, fill=BRANCO, outline=BRANCO)


def cabecalho(pai, titulo: str, subtitulo: str, tipo_icone="whatsapp") -> tuple:
    """Cabeçalho das telas: ícone grande + título + subtítulo + selo. Retorna (frame, selo, area_direita)."""
    topo = tk.Frame(pai, bg=FUNDO)
    cv = tk.Canvas(topo, width=38, height=38, bg=FUNDO, highlightthickness=0, bd=0)
    cv.grid(row=0, column=0, rowspan=2, padx=(0, 8))
    if tipo_icone == "whatsapp":
        icone_whatsapp(cv, 19, 18, 14, VERDE, FUNDO)
    else:
        c = icone(topo, tipo_icone, 34, VERDE, FUNDO)
        cv.destroy()
        c.grid(row=0, column=0, rowspan=2, padx=(2, 8))
    linha = tk.Frame(topo, bg=FUNDO)
    linha.grid(row=0, column=1, sticky="w")
    tk.Label(linha, text=titulo, bg=FUNDO, fg=TEXTO, font=(FONTE, 17, "bold")).pack(side="left")
    selo = Selo(linha, "", "neutro", FUNDO)
    selo.pack(side="left", padx=(10, 0), pady=(2, 0))
    tk.Label(topo, text=subtitulo, bg=FUNDO, fg="#475569", font=(FONTE, 9)).grid(row=1, column=1, sticky="w")
    direita = tk.Frame(topo, bg=FUNDO)
    direita.grid(row=0, column=2, rowspan=2, sticky="e")
    topo.columnconfigure(2, weight=1)
    return topo, selo, direita


def cartao(pai, titulo: str, tipo_icone: str = "", compacto=False, obrigatorio=False, **kw) -> tuple:
    """Cartão branco com título e ícone. Retorna (cartao, corpo, cabecalho)."""
    c = caixa(pai, **kw)
    cab = tk.Frame(c, bg=BRANCO)
    px, py = (8, (5, 3)) if compacto else (10, (8, 4))
    cab.pack(fill="x", padx=px, pady=py)
    if tipo_icone:
        icone(cab, tipo_icone, 18 if compacto else 22, VERDE_ESC if compacto else AZUL).pack(
            side="left", padx=(0, 10 if compacto else 12))
    tk.Label(cab, text=titulo, bg=BRANCO, fg=TEXTO, font=(FONTE, 11 if compacto else 12, "bold")).pack(side="left")
    if obrigatorio:
        tk.Label(cab, text="*", bg=BRANCO, fg=CRITICO, font=(FONTE, 12, "bold")).pack(side="left", padx=(2, 0))
    corpo = tk.Frame(c, bg=BRANCO)
    corpo.pack(fill="both", expand=True, padx=px, pady=(0, 6 if compacto else 8))
    return c, corpo, cab


def rotulo(pai, texto, negrito=True, fundo=BRANCO, cor=TEXTO, tam=10):
    return tk.Label(pai, text=texto, bg=fundo, fg=cor, font=(FONTE, tam, "bold" if negrito else "normal"), anchor="w")


class CampoIcone(tk.Frame):
    """Entry com borda arredondada visual, ícone à esquerda, texto de exemplo e (opcional) botão olho."""

    def __init__(self, pai, variavel: tk.StringVar, exemplo="", tipo_icone="", senha=False, largura=30):
        super().__init__(pai, bg=BRANCO, highlightbackground="#CBD5E1", highlightthickness=1)
        self.var, self.exemplo, self.senha = variavel, exemplo, senha
        if tipo_icone:
            icone(self, tipo_icone, 20, "#64748B").pack(side="left", padx=(10, 4))
        self.ent = tk.Entry(self, textvariable=variavel, relief="flat", bd=0, bg=BRANCO, fg=TEXTO,
                            font=(FONTE, 11), width=largura, insertbackground=TEXTO,
                            highlightthickness=0)
        self.ent.pack(side="left", fill="x", expand=True, padx=(6, 6), ipady=8)
        self._mostrando = False
        if senha:
            self.olho = tk.Label(self, text="👁", bg=BRANCO, fg="#475569", font=(FONTE, 12), cursor="hand2")
            self.olho.pack(side="right", padx=(0, 10))
            self.olho.bind("<Button-1>", lambda e: self.alternar())
        self.ent.bind("<FocusIn>", self._foco_in)
        self.ent.bind("<FocusOut>", self._foco_out)
        self._foco_out()

    def _vazio_exemplo(self):
        return self.ent.cget("fg") == "#94A3B8"

    def _foco_in(self, _=None):
        self.configure(highlightbackground=VERDE)
        if self._vazio_exemplo():
            self.ent.delete(0, "end")
            self.ent.configure(fg=TEXTO)
            if self.senha and not self._mostrando:
                self.ent.configure(show="•")

    def _foco_out(self, _=None):
        self.configure(highlightbackground="#CBD5E1")
        if not self.var.get() and self.exemplo:
            self.ent.configure(show="", fg="#94A3B8")
            self.ent.insert(0, self.exemplo)
        elif self.senha and not self._mostrando:
            self.ent.configure(show="•")

    def valor(self) -> str:
        return "" if self._vazio_exemplo() else self.var.get().strip()

    def definir(self, texto):
        self.ent.configure(fg=TEXTO, show="•" if self.senha and not self._mostrando else "")
        self.ent.delete(0, "end")
        if texto:
            self.ent.insert(0, texto)
        else:
            self._foco_out()

    def alternar(self):
        self._mostrando = not self._mostrando
        if not self._vazio_exemplo():
            self.ent.configure(show="" if self._mostrando else "•")


def tabela(pai, colunas, altura=10):
    """Treeview no estilo do Dashboard com barra de rolagem. colunas: (chave, título, largura, âncora)."""
    f = tk.Frame(pai, bg=BRANCO)
    tv = ttk.Treeview(f, columns=[c[0] for c in colunas], show="headings", height=altura, style="Painel.Treeview")
    for chave, tit, larg, anc in colunas:
        tv.heading(chave, text=tit, anchor="w" if anc == "w" else "center")
        tv.column(chave, width=larg, minwidth=40, anchor=anc, stretch=(anc == "w"))
    sb = ttk.Scrollbar(f, orient="vertical", command=tv.yview)
    hs = ttk.Scrollbar(f, orient="horizontal", command=tv.xview)
    tv.configure(yscrollcommand=sb.set, xscrollcommand=hs.set)
    tv.grid(row=0, column=0, sticky="nsew")
    sb.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    f.rowconfigure(0, weight=1)
    f.columnconfigure(0, weight=1)
    tv.tag_configure("falha", foreground=CRITICO)
    tv.tag_configure("ok", foreground="#166534")
    tv.tag_configure("suave", foreground=SUAVE)
    return f, tv


def data_br(texto) -> str:
    t = (texto or "").strip()
    if len(t) >= 16 and t[4] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]} {t[11:16]}"
    return t


class Rodape(tk.Frame):
    """Faixa informativa no fim da tela (ícone i + texto + área de ações à direita)."""

    def __init__(self, pai):
        super().__init__(pai, bg="#EEF2F6", highlightbackground="#E2E8F0", highlightthickness=1)
        icone(self, "info", 22, "#334155", "#EEF2F6").pack(side="left", padx=(16, 10), pady=10)
        self.lb = tk.Label(self, text="", bg="#EEF2F6", fg="#334155", font=(FONTE, 10), anchor="w")
        self.lb.pack(side="left", fill="x", expand=True)
        self.acoes = tk.Frame(self, bg="#EEF2F6")
        self.acoes.pack(side="right", padx=12)

    def definir(self, texto):
        self.lb.configure(text=texto)


class AreaRolavel(tk.Frame):
    """Conteúdo rolável verticalmente (telas maiores que 1366×768)."""

    def __init__(self, pai, fundo=FUNDO, largura_min=980):
        super().__init__(pai, bg=fundo)
        self.largura_min = largura_min
        self.canvas = tk.Canvas(self, bg=fundo, highlightthickness=0, bd=0)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.barra_h = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.barra.set, xscrollcommand=self.barra_h.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.corpo = tk.Frame(self.canvas, bg=fundo)
        self._janela = self.canvas.create_window(0, 0, window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", self._ajustar)
        self.canvas.bind("<Configure>", self._ajustar)
        self.bind_all("<MouseWheel>", self._roda, add="+")

    def _ajustar(self, _=None):
        largura = max(self.canvas.winfo_width(), self.largura_min, self.corpo.winfo_reqwidth())
        self.canvas.itemconfigure(self._janela, width=largura)
        if largura > self.canvas.winfo_width()+2:
            self.barra_h.grid(row=1, column=0, sticky="ew")
        else:
            self.barra_h.grid_remove()
            self.canvas.xview_moveto(0)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        precisa = self.corpo.winfo_reqheight() > self.canvas.winfo_height() + 2
        if precisa:
            self.barra.grid(row=0, column=1, sticky="ns")
        else:
            self.barra.grid_remove()
            self.canvas.yview_moveto(0)

    def _roda(self, e):
        try:
            if not self.winfo_ismapped() or not self.barra.winfo_ismapped():
                return
            w = e.widget
            while w is not None:
                if isinstance(w, (ttk.Treeview, tk.Text, tk.Listbox)):
                    return
                if w is self:
                    break
                w = w.master
            else:
                return
            self.canvas.yview_scroll(int(-e.delta / 120), "units")
        except (tk.TclError, AttributeError):
            pass


# ==========================================================================
# Seleção por "chips" (palavras-chave, estados, municípios, horários, destinatários)
# ==========================================================================

CORES_CHIP = {"verde": ("#DCFCE7", "#14532D"), "vermelho": ("#FEE2E2", "#991B1B"), "azul": ("#DBEAFE", "#1E3A8A")}


class Chips(tk.Frame):
    """Campo com etiquetas removíveis (✕). Entrada livre (Enter adiciona; vírgula/; separam) ou lista de opções
    (combobox). Os chips quebram linha conforme a largura (layout fluido)."""

    def __init__(self, pai, cor="verde", exemplo="Digite e pressione Enter", opcoes=None, livre=True,
                 ao_mudar=None, validar=None, largura_entrada=24):
        super().__init__(pai, bg=BRANCO, highlightbackground="#CBD5E1", highlightthickness=1)
        self.cor, self.ao_mudar, self.validar, self.livre = cor, ao_mudar, validar, livre
        self.itens = []          # [(valor, texto)]
        self._chips = []
        self._larg = 0
        self.area = tk.Frame(self, bg=BRANCO, height=1)
        self.area.pack(fill="x", padx=8, pady=(6, 0))
        self.area.bind("<Configure>", self._configurar)
        self.var = tk.StringVar()
        self.exemplo = exemplo
        if opcoes is not None:
            self.ent = ttk.Combobox(self, textvariable=self.var, values=list(opcoes), width=largura_entrada,
                                    state="normal" if livre else "readonly")
            self.ent.bind("<<ComboboxSelected>>", lambda e: self._adicionar_texto())
        else:
            self.ent = tk.Entry(self, textvariable=self.var, relief="flat", bd=0, bg=BRANCO, fg="#94A3B8",
                                font=(FONTE, 10), highlightthickness=0, width=largura_entrada)
            self.var.set(exemplo)
            self.ent.bind("<FocusIn>", self._foco_in)
            self.ent.bind("<FocusOut>", self._foco_out)
        self.ent.pack(fill="x", padx=8, pady=(4, 6))
        self.ent.bind("<Return>", lambda e: self._adicionar_texto())

    # ---- entrada
    def _foco_in(self, _=None):
        if self.ent.cget("fg") == "#94A3B8":
            self.var.set("")
            self.ent.configure(fg=TEXTO)

    def _foco_out(self, _=None):
        if not self.var.get():
            self.ent.configure(fg="#94A3B8")
            self.var.set(self.exemplo)

    def opcoes(self, valores):
        if isinstance(self.ent, ttk.Combobox):
            self.ent.configure(values=list(valores))

    def _adicionar_texto(self):
        texto = self.var.get().strip()
        if isinstance(self.ent, tk.Entry) and self.ent.cget("fg") == "#94A3B8":
            return
        partes = [t.strip() for t in texto.replace(";", ",").split(",")] if isinstance(self.ent, tk.Entry) else [texto]
        for t in partes:
            if t:
                item = self.validar(t) if self.validar else (t, t)
                if item:
                    self.adicionar(*item, avisar=False)
        self.var.set("")
        if self.ao_mudar:
            self.ao_mudar()

    # ---- itens
    def adicionar(self, valor, texto=None, avisar=True):
        if any(v == valor or (isinstance(v, str) and isinstance(valor, str) and v.lower() == valor.lower())
               for v, _ in self.itens):
            return
        self.itens.append((valor, texto if texto is not None else str(valor)))
        self._redesenhar()
        if avisar and self.ao_mudar:
            self.ao_mudar()

    def remover(self, valor):
        self.itens = [(v, t) for v, t in self.itens if v != valor]
        self._redesenhar()
        if self.ao_mudar:
            self.ao_mudar()

    def definir(self, itens):
        self.itens = []
        for it in itens:
            v, t = it if isinstance(it, tuple) else (it, it)
            if not any(x == v for x, _ in self.itens):
                self.itens.append((v, t))
        self._redesenhar()

    def valores(self) -> list:
        return [v for v, _ in self.itens]

    def _redesenhar(self):
        for c in self._chips:
            c.destroy()
        self._chips = []
        fundo, cor = CORES_CHIP.get(self.cor, CORES_CHIP["verde"])
        for v, t in self.itens:
            c = tk.Frame(self.area, bg=fundo)
            tk.Label(c, text=t, bg=fundo, fg=cor, font=(FONTE, 10)).pack(side="left", padx=(8, 4), pady=3)
            x = tk.Label(c, text="✕", bg=fundo, fg=cor, font=(FONTE, 9, "bold"), cursor="hand2")
            x.pack(side="left", padx=(0, 7))
            x.bind("<Button-1>", lambda e, val=v: self.remover(val))
            self._chips.append(c)
        self._fluir()

    def _configurar(self, e):
        if e.width != self._larg:
            self._larg = e.width
            self._fluir()

    def _fluir(self):
        w = self.area.winfo_width()
        if w <= 1:
            w = max(200, self.winfo_reqwidth() - 20)
        x = y = alt = 0
        for c in self._chips:
            c.update_idletasks()
            cw, ch = c.winfo_reqwidth(), c.winfo_reqheight()
            if x and x + cw > w:
                x, y, alt = 0, y + alt + 6, 0
            c.place(x=x, y=y)
            x += cw + 6
            alt = max(alt, ch)
        self.area.configure(height=(y + alt) if self._chips else 1)


class MultiSelecao(ttk.Menubutton):
    """Lista suspensa com várias opções marcáveis (modalidades, situações...). Nenhuma marcada = `vazio`."""

    def __init__(self, pai, opcoes, marcados=(), vazio="Todas", ao_mudar=None, largura=28):
        self.var_txt = tk.StringVar()
        super().__init__(pai, textvariable=self.var_txt, width=largura, style="Selecao.TMenubutton")
        st = ttk.Style(self)
        st.configure("Selecao.TMenubutton", background=BRANCO, foreground=TEXTO, bordercolor="#CBD5E1",
                     arrowcolor="#475569", padding=(8, 6), font=(FONTE, 10), relief="solid")
        self.menu = tk.Menu(self, tearoff=False, font=(FONTE, 10))
        self["menu"] = self.menu
        self.vazio, self.ao_mudar = vazio, ao_mudar
        self.vars = {}
        for valor, texto in opcoes:
            v = tk.BooleanVar(value=valor in set(marcados))
            self.vars[valor] = (v, texto)
            self.menu.add_checkbutton(label=texto, variable=v, command=self._mudou)
        self._resumo()

    def _mudou(self):
        self._resumo()
        if self.ao_mudar:
            self.ao_mudar()

    def _resumo(self):
        sel = [t for v, (var, t) in self.vars.items() if var.get()]
        self.var_txt.set(self.vazio if not sel else ", ".join(sel) if len(", ".join(sel)) <= 40
                         else f"{len(sel)} selecionadas")

    def valores(self) -> list:
        return [v for v, (var, _) in self.vars.items() if var.get()]

    def definir(self, valores):
        alvo = set(valores)
        for v, (var, _) in self.vars.items():
            var.set(v in alvo)
        self._resumo()
