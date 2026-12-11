"""Janela "Sobre o AtivaLICITEI" com o card "Apoie o AtivaLICITEI" (v3.3).

Todas as informações (desenvolvedor, contatos, PIX, licença, textos) vêm de ``creditos.py``. A janela funciona
offline: nada é baixado; os botões apenas abrem o navegador/cliente de e-mail ou copiam texto.
Só existe uma janela Sobre por vez (``abrir``). Fecha com Fechar, ✕ ou ESC. Não lê nem altera registros do
banco além da consulta da versão da estrutura (PRAGMA user_version).
"""
import os
import tkinter as tk
from tkinter import ttk

import creditos
import database
import estilo as E

AZUL = "#102B49"
AZUL_HOVER = "#1B3D63"
PETROLEO = E.VERDE_PETROLEO
VERDE = "#16A34A"
VERDE_HOVER = "#12873D"
VERDE_ESCURO = "#0F6B3A"
FUNDO_APOIO = "#EAF8EF"
BORDA_APOIO = "#B7E4C7"
FUNDO_SELO = "#DDF4F1"
BRANCO = E.BRANCO
SUAVE = E.TEXTO_SUAVE

_instancia = None


def abrir(master, versao: str, apoio: bool = False):
    """Abre (ou traz para a frente) a janela Sobre. ``apoio=True`` destaca o card de contribuição."""
    global _instancia
    if _instancia is not None:
        try:
            if _instancia.winfo_exists():
                _instancia.deiconify()
                _instancia.lift()
                _instancia.focus_set()
                if apoio:
                    _instancia.destacar_apoio()
                return _instancia
        except tk.TclError:
            pass
    _instancia = DialogoSobre(master, versao, apoio=apoio)
    return _instancia


def versao_banco() -> str:
    try:
        return str(database.estatisticas().get("versao", ""))
    except Exception:  # noqa: BLE001 - a janela deve abrir mesmo sem banco
        return "—"


def imagem(caminho: str, altura: int, fundo: str):
    """PhotoImage redimensionada com Pillow (qualidade) e, sem Pillow, com subsample do Tk. None se faltar."""
    if not os.path.exists(caminho):
        return None
    try:
        from PIL import Image, ImageTk
        img = Image.open(caminho).convert("RGBA")
        largura = max(1, round(img.width * altura / img.height))
        img = img.resize((largura, altura), Image.LANCZOS)
        base = Image.new("RGBA", img.size, fundo)
        base.alpha_composite(img)
        return ImageTk.PhotoImage(base.convert("RGB"))
    except ImportError:
        try:
            img = tk.PhotoImage(file=caminho)
            fator = max(1, -(-img.height() // altura))
            return img.subsample(fator, fator) if fator > 1 else img
        except tk.TclError:
            return None
    except Exception:  # noqa: BLE001
        return None


def botao(pai, texto, comando, fundo=AZUL, frente=BRANCO, hover=AZUL_HOVER, borda=None, **kw):
    """Botão plano colorido (tk.Button aceita foco por teclado e cores no Windows)."""
    b = tk.Button(pai, text=texto, command=comando, bg=fundo, fg=frente, activebackground=hover,
                  activeforeground=frente, relief="flat", bd=0, cursor="hand2", font=E.F_NEGRITO,
                  padx=kw.pop("padx", 14), pady=kw.pop("pady", 6), highlightthickness=1 if borda else 0,
                  highlightbackground=borda or fundo, highlightcolor=borda or fundo, takefocus=1, **kw)
    b.bind("<Enter>", lambda e: b.configure(bg=hover))
    b.bind("<Leave>", lambda e: b.configure(bg=fundo))
    return b


def icone_coracao(pai, tam=40, cor=VERDE, fundo=FUNDO_APOIO):
    cv = tk.Canvas(pai, width=tam, height=tam, bg=fundo, highlightthickness=0, bd=0)
    r = tam * 0.24
    cv.create_oval(tam * 0.08, tam * 0.14, tam * 0.08 + 2 * r, tam * 0.14 + 2 * r, fill=cor, outline=cor)
    cv.create_oval(tam * 0.92 - 2 * r, tam * 0.14, tam * 0.92, tam * 0.14 + 2 * r, fill=cor, outline=cor)
    cv.create_polygon(tam * 0.1, tam * 0.44, tam * 0.9, tam * 0.44, tam * 0.5, tam * 0.9, fill=cor, outline=cor)
    return cv


def icone_pessoa(pai, tam=30, cor=AZUL, fundo=BRANCO):
    cv = tk.Canvas(pai, width=tam, height=tam, bg=fundo, highlightthickness=0, bd=0)
    w = max(1.6, tam / 14)
    cv.create_oval(tam * .32, tam * .1, tam * .68, tam * .46, outline=cor, width=w)
    cv.create_arc(tam * .12, tam * .52, tam * .88, tam * 1.3, start=0, extent=180, style="arc", outline=cor, width=w)
    return cv


class Link(tk.Label):
    """Texto clicável (sublinha ao passar o mouse; Enter/Espaço também ativam)."""

    def __init__(self, pai, texto, comando, fundo=BRANCO, cor=AZUL, fonte=E.F_NORMAL):
        super().__init__(pai, text=texto, bg=fundo, fg=cor, cursor="hand2", font=fonte, takefocus=1)
        self._fonte = fonte
        self.comando = comando
        self.bind("<Button-1>", lambda e: comando())
        self.bind("<Return>", lambda e: comando())
        self.bind("<space>", lambda e: comando())
        self.bind("<Enter>", lambda e: self.configure(font=(*fonte[:2], *fonte[2:], "underline")))
        self.bind("<Leave>", lambda e: self.configure(font=fonte))


class DialogoSobre(E.Dialogo):
    """Sobre o AtivaLICITEI + Apoie o AtivaLICITEI (modal, instância única)."""

    def __init__(self, master, versao: str, apoio: bool = False):
        super().__init__(master, "Sobre o AtivaLICITEI", 800, 700)
        self.versao = versao
        self.configure(bg=BRANCO)
        self.minsize(660, 420)
        self._imagens = []
        self._aviso_id = None
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.bind("<Escape>", lambda e: self.fechar())
        self._cabecalho()
        self._rodape()
        self.rolagem = E.QuadroRolavel(self, fundo=BRANCO)
        self.rolagem.pack(fill="both", expand=True)
        corpo = tk.Frame(self.rolagem.interior, bg=BRANCO, padx=8, pady=4)
        corpo.pack(fill="both", expand=True)
        self._identidade(corpo)
        ttk.Separator(corpo).pack(fill="x", pady=12)
        self._desenvolvedor(corpo)
        self._apoio(corpo)
        tk.Label(corpo, text=f"{creditos.COPYRIGHT} · Licença {creditos.LICENCA} · {creditos.SITE_CURTO}",
                 bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA).pack(anchor="w", pady=(10, 0))
        self._ajustar_altura()
        self.mostrar()
        if apoio:
            self.after(60, self.destacar_apoio)

    # ------------------------------------------------------------------ estrutura
    def _cabecalho(self):
        cab = tk.Frame(self, bg=AZUL, height=48)
        cab.pack(fill="x", side="top")
        cab.pack_propagate(False)
        tk.Label(cab, text="Sobre o AtivaLICITEI", bg=AZUL, fg=BRANCO, font=(E.FONTE, 14, "bold")).pack(
            side="left", padx=20)
        x = tk.Label(cab, text="✕", bg=AZUL, fg=BRANCO, font=(E.FONTE, 14), cursor="hand2", padx=16, takefocus=1)
        x.pack(side="right", fill="y")
        x.bind("<Button-1>", lambda e: self.fechar())
        x.bind("<Return>", lambda e: self.fechar())
        x.bind("<Enter>", lambda e: x.configure(bg=AZUL_HOVER))
        x.bind("<Leave>", lambda e: x.configure(bg=AZUL))
        self.bt_x = x

    def _rodape(self):
        rod = tk.Frame(self, bg=BRANCO, padx=24, pady=12)
        rod.pack(fill="x", side="bottom")
        ttk.Separator(self).pack(fill="x", side="bottom")
        self.bt_fechar = ttk.Button(rod, text="Fechar", command=self.fechar)
        self.bt_fechar.pack(side="right")
        esq = tk.Frame(rod, bg=BRANCO)
        esq.pack(side="left")
        icone_coracao(esq, 16, PETROLEO, BRANCO).pack(side="left", padx=(0, 6))
        tk.Label(esq, text=creditos.APOIO_RODAPE, bg=BRANCO, fg=SUAVE, font=E.F_NORMAL).pack(side="left")

    def _identidade(self, pai):
        topo = tk.Frame(pai, bg=BRANCO)
        topo.pack(fill="x", pady=(8, 0))
        logo = imagem(os.path.join(database.ASSETS_DIR, "logo_original.png"), 70, BRANCO)
        if logo is not None:
            self._imagens.append(logo)
            tk.Label(topo, image=logo, bg=BRANCO).pack(side="left")
        else:
            tk.Label(topo, text="AtivaLICITEI", bg=BRANCO, fg=AZUL, font=(E.FONTE, 26, "bold")).pack(side="left")
        tk.Frame(topo, bg=E.BORDA, width=1).pack(side="left", fill="y", padx=16, pady=4)
        avatar = imagem(os.path.join(database.ASSETS_DIR, "copiloto_ia.png"), 120, BRANCO)
        if avatar is not None:
            self._imagens.append(avatar)
            tk.Label(topo, image=avatar, bg=BRANCO).pack(side="right")
        info = tk.Frame(topo, bg=BRANCO)
        info.pack(side="left", fill="both", expand=True)
        self.lb_versao = tk.Label(info, text=f"AtivaLICITEI {self.versao}", bg=BRANCO, fg=AZUL,
                                  font=(E.FONTE, 18, "bold"))
        self.lb_versao.pack(anchor="w")
        tk.Label(info, text=creditos.DESCRICAO, bg=BRANCO, fg=SUAVE, font=E.F_NORMAL, wraplength=250,
                 justify="left").pack(anchor="w", pady=(2, 0))
        linha = tk.Frame(pai, bg=BRANCO)
        linha.pack(fill="x", pady=(8, 0))
        selo = tk.Label(linha, text=f"</>  {creditos.SELO}", bg=FUNDO_SELO, fg=PETROLEO,
                        font=(E.FONTE, 11, "bold"), padx=16, pady=5)
        selo.pack(side="left")
        self.lb_banco = tk.Label(linha, text=f"Estrutura do banco de dados: versão {versao_banco()}", bg=BRANCO,
                                 fg=SUAVE, font=E.F_PEQUENA)
        self.lb_banco.pack(side="left", padx=14)

    def _desenvolvedor(self, pai):
        dev = tk.Frame(pai, bg=BRANCO)
        dev.pack(fill="x")
        dev.columnconfigure(1, weight=1)
        quem = tk.Frame(dev, bg=BRANCO)
        quem.grid(row=0, column=0, sticky="nw", padx=(0, 18))
        icone_pessoa(quem).pack(side="left", padx=(0, 8), anchor="n")
        txt = tk.Frame(quem, bg=BRANCO)
        txt.pack(side="left")
        tk.Label(txt, text="Desenvolvido por", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA).pack(anchor="w")
        tk.Label(txt, text=creditos.DESENVOLVEDOR, bg=BRANCO, fg=AZUL, font=(E.FONTE, 12, "bold")).pack(anchor="w")
        contatos = tk.Frame(dev, bg=BRANCO)
        contatos.grid(row=0, column=1, sticky="nw")
        self.lk_whatsapp = Link(contatos, f"✆  WhatsApp: {creditos.WHATSAPP}", creditos.abrir_whatsapp)
        self.lk_whatsapp.pack(anchor="w")
        self.lk_email = Link(contatos, f"✉  E-mail: {creditos.EMAIL}", creditos.abrir_email)
        self.lk_email.pack(anchor="w", pady=(2, 0))
        self.lk_github = Link(contatos, f"⌂  GitHub: {creditos.SITE_CURTO}", creditos.abrir_site)
        self.lk_github.pack(anchor="w", pady=(2, 0))
        acoes = tk.Frame(dev, bg=BRANCO)
        acoes.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.botoes = {}
        for i, (chave, texto, cmd, estilo) in enumerate((
                ("whatsapp", "✆  WhatsApp", creditos.abrir_whatsapp, "verde"),
                ("email", "✉  E-mail", creditos.abrir_email, "claro"),
                ("github", "GitHub", creditos.abrir_site, "azul"),
                ("documentacao", "Documentação", creditos.abrir_documentacao, "claro"),
                ("versoes", "Versões disponíveis", creditos.abrir_versoes, "claro"))):
            if estilo == "azul":
                b = botao(acoes, texto, cmd, padx=6)
            elif estilo == "verde":
                b = botao(acoes, texto, cmd, fundo=VERDE, hover=VERDE_HOVER, padx=6)
            else:
                b = botao(acoes, texto, cmd, fundo=BRANCO, frente=AZUL, hover="#EEF3F8", borda=E.BORDA, padx=6)
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            acoes.columnconfigure(i, weight=1, uniform="a")
            self.botoes[chave] = b

    def _apoio(self, pai):
        card = self.card_apoio = tk.Frame(pai, bg=FUNDO_APOIO, padx=16, pady=14, highlightthickness=2,
                                          highlightbackground=BORDA_APOIO, highlightcolor=BORDA_APOIO)
        card.pack(fill="x", pady=(14, 0))
        card.columnconfigure(1, weight=1)
        icone_coracao(card, 44).grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 12))
        tk.Label(card, text=creditos.APOIO_TITULO, bg=FUNDO_APOIO, fg=VERDE_ESCURO,
                 font=(E.FONTE, 15, "bold")).grid(row=0, column=1, sticky="w")
        avatar = imagem(os.path.join(database.ASSETS_DIR, "copiloto_ia.png"), 74, FUNDO_APOIO)
        if avatar is not None:
            self._imagens.append(avatar)
            tk.Label(card, image=avatar, bg=FUNDO_APOIO).grid(row=0, column=2, rowspan=2, sticky="ne")
        self.lb_mensagem = tk.Label(card, text=creditos.APOIO_MENSAGEM, bg=FUNDO_APOIO, fg=E.TEXTO,
                                    font=E.F_NORMAL, wraplength=560, justify="left")
        self.lb_mensagem.grid(row=1, column=1, sticky="w", pady=(4, 0))
        tk.Label(card, text=creditos.APOIO_CHAMADA, bg=FUNDO_APOIO, fg=VERDE_ESCURO,
                 font=(E.FONTE, 12, "bold")).grid(row=2, column=1, columnspan=2, sticky="w", pady=(10, 4))
        dados = tk.Frame(card, bg=FUNDO_APOIO)
        dados.grid(row=3, column=1, columnspan=2, sticky="ew")
        for i, (rot, val) in enumerate((("Beneficiário", creditos.PIX_BENEFICIARIO),
                                        ("Tipo de chave", creditos.PIX_TIPO))):
            tk.Label(dados, text=f"{rot}:", bg=FUNDO_APOIO, fg=SUAVE, font=E.F_NORMAL).grid(
                row=i, column=0, sticky="w")
            tk.Label(dados, text=val, bg=FUNDO_APOIO, fg=AZUL, font=E.F_NEGRITO).grid(
                row=i, column=1, sticky="w", padx=(6, 0))
        caixa = tk.Frame(card, bg=BRANCO, highlightthickness=1, highlightbackground=BORDA_APOIO, padx=10, pady=6)
        caixa.grid(row=4, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        tk.Label(caixa, text="Chave PIX:", bg=BRANCO, fg=SUAVE, font=E.F_NORMAL).pack(side="left")
        self.var_pix = tk.StringVar(value=creditos.PIX)
        ent = tk.Entry(caixa, textvariable=self.var_pix, state="readonly", readonlybackground=BRANCO, fg=AZUL,
                       relief="flat", bd=0, highlightthickness=0, font=(E.FONTE, 13, "bold"), width=24)
        ent.pack(side="left", padx=(8, 0), fill="x", expand=True)
        acoes = tk.Frame(card, bg=FUNDO_APOIO)
        acoes.grid(row=5, column=1, columnspan=2, sticky="ew", pady=(10, 0))
        self.bt_pix = botao(acoes, "⧉  Copiar chave PIX", self.copiar_pix, fundo=VERDE, hover=VERDE_HOVER,
                            padx=18, pady=7)
        self.bt_pix.pack(side="left")
        self.bt_compartilhar = botao(acoes, "↗  Compartilhar projeto", self.compartilhar, fundo=BRANCO,
                                     frente=AZUL, hover="#EEF3F8", borda=BORDA_APOIO, padx=16, pady=7)
        self.bt_compartilhar.pack(side="left", padx=(8, 0))
        self.lb_aviso = tk.Label(card, text="", bg=FUNDO_APOIO, fg=VERDE_ESCURO, font=E.F_NEGRITO,
                                 wraplength=600, justify="left")
        self.lb_aviso.grid(row=6, column=1, columnspan=2, sticky="w", pady=(8, 0))

    def _ajustar_altura(self):
        """A janela cabe na tela em qualquer escala do Windows; o conteúdo rola quando faltar espaço."""
        try:
            alt_tela = self.winfo_screenheight()
            larg_tela = self.winfo_screenwidth()
        except tk.TclError:
            return
        largura, altura = self._dimensoes
        self._dimensoes = (min(largura, larg_tela - 40), min(altura, alt_tela - 80))

    # ------------------------------------------------------------------ ações
    def _copiar(self, texto: str) -> bool:
        try:
            self.clipboard_clear()
            self.clipboard_append(texto)
            self.update_idletasks()
            return True
        except tk.TclError:
            return False

    def _avisar(self, texto: str):
        self.lb_aviso.configure(text=texto)
        if self._aviso_id is not None:
            self.after_cancel(self._aviso_id)
        self._aviso_id = self.after(8000, lambda: self.lb_aviso.winfo_exists() and self.lb_aviso.configure(text=""))

    def copiar_pix(self):
        if self._copiar(creditos.PIX):
            self.bt_pix.configure(text="✓  Chave PIX copiada")
            self.after(2500, lambda: self.bt_pix.winfo_exists() and self.bt_pix.configure(
                text="⧉  Copiar chave PIX"))
            self._avisar(f"✓  {creditos.AGRADECIMENTO}")
        else:
            self._avisar(f"Não foi possível copiar. Chave PIX: {creditos.PIX}")

    def compartilhar(self):
        if self._copiar(creditos.GITHUB):
            self._avisar(f"✓  {creditos.COMPARTILHADO}")
        else:
            self._avisar(f"Não foi possível copiar. Endereço: {creditos.GITHUB}")

    def destacar_apoio(self):
        """Rola até o card de apoio, dá foco ao botão do PIX e realça a borda por alguns instantes."""
        try:
            self.update_idletasks()
            total = max(1, self.rolagem.interior.winfo_reqheight())
            y = self.card_apoio.winfo_y() + self.card_apoio.master.winfo_y()
            self.rolagem.canvas.yview_moveto(max(0.0, min(1.0, (y - 8) / total)))
            self.bt_pix.focus_set()
            self.card_apoio.configure(highlightbackground=VERDE, highlightcolor=VERDE)
            self.after(1800, lambda: self.card_apoio.winfo_exists() and self.card_apoio.configure(
                highlightbackground=BORDA_APOIO, highlightcolor=BORDA_APOIO))
        except tk.TclError:
            pass

    def fechar(self):
        global _instancia
        if _instancia is self:
            _instancia = None
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class Dica:
    """Dica (tooltip) simples que aparece após uma pausa com o mouse sobre o widget."""

    def __init__(self, widget, texto: str, atraso=450):
        self.widget, self.texto, self.atraso = widget, texto, atraso
        self._janela = None
        self._id = None
        widget.bind("<Enter>", self._agendar, add="+")
        widget.bind("<Leave>", self._fechar, add="+")
        widget.bind("<ButtonPress>", self._fechar, add="+")

    def _agendar(self, _=None):
        self._fechar()
        self._id = self.widget.after(self.atraso, self.mostrar)

    def mostrar(self):
        self._id = None
        if self._janela is not None or not self.widget.winfo_exists():
            return
        t = self._janela = tk.Toplevel(self.widget)
        t.wm_overrideredirect(True)
        tk.Label(t, text=self.texto, bg=AZUL, fg=BRANCO, font=E.F_PEQUENA, padx=8, pady=4).pack()
        t.update_idletasks()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2 - t.winfo_reqwidth() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        t.wm_geometry(f"+{max(0, x)}+{y}")

    def _fechar(self, _=None):
        if self._id is not None:
            self.widget.after_cancel(self._id)
            self._id = None
        if self._janela is not None:
            self._janela.destroy()
            self._janela = None
