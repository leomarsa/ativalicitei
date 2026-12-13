"""Diálogos Sobre e Apoie do AtivaLICITEI, com informações centralizadas em creditos.py."""
import os
from binascii import crc_hqx
from unicodedata import normalize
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
    """Abre a janela Sobre ou a contribuição Pix, mantendo um único diálogo ativo."""
    global _instancia
    if _instancia is not None:
        try:
            if _instancia.winfo_exists():
                if isinstance(_instancia, DialogoApoio) == apoio:
                    _instancia.deiconify()
                    _instancia.lift()
                    _instancia.focus_set()
                    return _instancia
                _instancia.destroy()
        except tk.TclError:
            pass
    _instancia = DialogoApoio(master) if apoio else DialogoSobre(master, versao)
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


def cabecalho_marca(pai, titulo, tamanho=12):
    """Identidade visual em uma faixa compacta para os diálogos institucionais."""
    faixa = tk.Frame(pai, bg=BRANCO, padx=8, pady=6)
    faixa.pack(fill="x")
    logo = imagem(os.path.join(database.ASSETS_DIR, "logo_original.png"), 34, BRANCO)
    avatar = imagem(os.path.join(database.ASSETS_DIR, "copiloto_ia.png"), 38, BRANCO)
    if logo is not None:
        marca = tk.Label(faixa, image=logo, bg=BRANCO)
        marca.image = logo
        marca.pack(side="left", padx=(0, 10))
    if avatar is not None:
        copiloto = tk.Label(faixa, image=avatar, bg=BRANCO)
        copiloto.image = avatar
        copiloto.pack(side="right", padx=(10, 0))
    rotulo = tk.Label(faixa, text=titulo, bg=BRANCO, fg=AZUL, font=(E.FONTE, tamanho, "bold"),
                        justify="center", wraplength=260)
    rotulo.pack(fill="x", expand=True)
    ttk.Separator(pai).pack(fill="x", padx=8, pady=(0, 6))
    return rotulo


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


def pix_copia_e_cola(chave, recebedor, cidade):
    """Payload estático BR Code, com valor definido pelo pagador."""
    def campo(codigo, valor):
        return f"{codigo}{len(valor.encode('utf-8')):02d}{valor}"

    def texto(valor, limite):
        return normalize("NFKD", valor).encode("ascii", "ignore").decode()[:limite]

    conta = campo("00", "br.gov.bcb.pix") + campo("01", chave)
    payload = "".join((
        campo("00", "01"), campo("26", conta), campo("52", "0000"), campo("53", "986"),
        campo("58", "BR"), campo("59", texto(recebedor, 25)), campo("60", texto(cidade, 15)),
        campo("62", campo("05", "***")), "6304",
    ))
    return f"{payload}{crc_hqx(payload.encode('utf-8'), 0xFFFF):04X}"


class DialogoApoio(E.Dialogo):
    """Contribuição Pix, com QR Code desenhado localmente pelo ReportLab."""

    def __init__(self, master):
        from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

        super().__init__(master, creditos.APOIO_TITULO, 560, 480)
        self.configure(bg=BRANCO)
        corpo = E.QuadroRolavel(self, fundo=BRANCO, horizontal=False)
        corpo.pack(fill="both", expand=True)
        painel = corpo.interior
        cabecalho_marca(painel, creditos.APOIO_TITULO)
        convite = tk.Label(painel, text=creditos.APOIO_CONVITE, bg=BRANCO, fg=E.TEXTO,
                           font=E.F_NORMAL, justify="center", wraplength=480)
        convite.pack(padx=10, pady=(2, 6))
        def ajustar_convite(evento):
            if evento.width <= 1:
                return
            largura = max(120, min(480, evento.width - 24))
            if int(convite.cget("wraplength")) != largura:
                convite.configure(wraplength=largura)
        painel.bind("<Configure>", ajustar_convite, add="+")
        qr = QRCode(None, QRErrorCorrectLevel.M)
        qr.addData(pix_copia_e_cola(creditos.PIX, creditos.PIX_BENEFICIARIO, creditos.PIX_CIDADE))
        qr.make()
        escala, margem = 4, 4
        lado = (qr.getModuleCount() + 2 * margem) * escala
        self.qr_pix = tk.Canvas(painel, width=lado, height=lado, bg="white", highlightthickness=0)
        self.qr_pix.pack(pady=(8, 4))
        for linha, modulos in enumerate(qr.modules, start=margem):
            for coluna, ativo in enumerate(modulos, start=margem):
                if ativo:
                    x, y = coluna * escala, linha * escala
                    self.qr_pix.create_rectangle(x, y, x + escala, y + escala, fill="black", width=0)
        tk.Label(painel, text=creditos.PIX_BENEFICIARIO, bg=BRANCO, fg=AZUL,
                 font=E.F_NEGRITO).pack()
        tk.Label(painel, text="Chave Pix (e-mail)", bg=BRANCO, fg=SUAVE,
                 font=E.F_PEQUENA).pack(pady=(8, 2))
        self.var_pix = tk.StringVar(self, value=creditos.PIX)
        self.chave_pix = ttk.Entry(painel, textvariable=self.var_pix, state="readonly", justify="center", width=30)
        self.chave_pix.pack(pady=(0, 10))
        self.update_idletasks()
        self._dimensoes = (560, painel.winfo_reqheight() + 12)
        self.mostrar()

    def destroy(self):
        global _instancia
        if _instancia is self:
            _instancia = None
        super().destroy()

    fechar = destroy


class DialogoSobre(E.Dialogo):
    """Sobre o AtivaLICITEI + Apoie o AtivaLICITEI (modal, instância única)."""

    def __init__(self, master, versao: str):
        super().__init__(master, "Sobre o AtivaLICITEI", 700, 465)
        self.versao = versao
        self.configure(bg=BRANCO)
        self.minsize(520, 360)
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
        ttk.Separator(corpo).pack(fill="x", pady=8)
        self._desenvolvedor(corpo)
        self._apoio(corpo)
        tk.Label(corpo, text=f"{creditos.COPYRIGHT} · Licença {creditos.LICENCA} · {creditos.SITE_CURTO}",
                 bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA).pack(anchor="w", pady=(10, 0))
        self._ajustar_altura()
        self.mostrar()

    # ------------------------------------------------------------------ estrutura
    def _cabecalho(self):
        cab = tk.Frame(self, bg=AZUL, height=36)
        cab.pack(fill="x", side="top")
        cab.pack_propagate(False)
        tk.Label(cab, text="Sobre o AtivaLICITEI", bg=AZUL, fg=BRANCO, font=(E.FONTE, 12, "bold")).pack(
            side="left", padx=20)
        x = tk.Label(cab, text="✕", bg=AZUL, fg=BRANCO, font=(E.FONTE, 14), cursor="hand2", padx=16, takefocus=1)
        x.pack(side="right", fill="y")
        x.bind("<Button-1>", lambda e: self.fechar())
        x.bind("<Return>", lambda e: self.fechar())
        x.bind("<Enter>", lambda e: x.configure(bg=AZUL_HOVER))
        x.bind("<Leave>", lambda e: x.configure(bg=AZUL))
        self.bt_x = x

    def _rodape(self):
        rod = tk.Frame(self, bg=BRANCO, padx=12, pady=6)
        rod.pack(fill="x", side="bottom")
        ttk.Separator(self).pack(fill="x", side="bottom")
        self.bt_fechar = ttk.Button(rod, text="Fechar", command=self.fechar)
        self.bt_fechar.pack(side="right")
        esq = tk.Frame(rod, bg=BRANCO)
        esq.pack(side="left")
        icone_coracao(esq, 16, PETROLEO, BRANCO).pack(side="left", padx=(0, 6))
        tk.Label(esq, text=creditos.APOIO_RODAPE, bg=BRANCO, fg=SUAVE, font=E.F_NORMAL).pack(side="left")

    def _identidade(self, pai):
        self.lb_versao = cabecalho_marca(pai, f"AtivaLICITEI {self.versao}", tamanho=11)
        info = tk.Frame(pai, bg=BRANCO)
        info.pack(fill="x", padx=8)
        tk.Label(info, text=creditos.SELO, bg=BRANCO, fg=PETROLEO, font=E.F_NEGRITO).pack(anchor="w", pady=(3,0))
        self.lb_banco = tk.Label(info, text=f"Banco de dados: versão {versao_banco()}", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA)
        self.lb_banco.pack(anchor="w")

    def _desenvolvedor(self, pai):
        dev = tk.Frame(pai, bg=BRANCO)
        dev.pack(fill="x")
        tk.Label(dev, text="Desenvolvido por", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA).pack(anchor="w")
        tk.Label(dev, text=creditos.DESENVOLVEDOR, bg=BRANCO, fg=AZUL, font=E.F_NEGRITO).pack(anchor="w", pady=(0,4))
        acoes = tk.Frame(dev, bg=BRANCO)
        acoes.pack(fill="x")
        self.botoes = {}
        defs = (("whatsapp", "WhatsApp", creditos.abrir_whatsapp), ("email", "E-mail", creditos.abrir_email),
                ("github", "GitHub", creditos.abrir_site), ("documentacao", "Documentação", creditos.abrir_documentacao),
                ("versoes", "Versões", creditos.abrir_versoes))
        for i,(chave,texto,cmd) in enumerate(defs):
            b = ttk.Button(acoes, text=texto, command=cmd)
            b.grid(row=0,column=i,sticky="ew",padx=(0 if i==0 else 4,0))
            acoes.columnconfigure(i,weight=1,uniform="acoes")
            self.botoes[chave] = b
        self.lk_whatsapp = self.botoes["whatsapp"]
        self.lk_email = self.botoes["email"]
        self.lk_github = self.botoes["github"]
        for b in (self.lk_whatsapp,self.lk_email,self.lk_github):
            b.bind("<Button-1>", lambda e,b=b: (b.invoke(), "break")[1])

    def _apoio(self, pai):
        card = self.card_apoio = tk.Frame(pai, bg=FUNDO_APOIO, padx=12, pady=9, highlightthickness=1,
                                          highlightbackground=BORDA_APOIO, highlightcolor=BORDA_APOIO)
        card.pack(fill="x", pady=(10, 0))
        card.columnconfigure(0, weight=1)
        tk.Label(card, text=creditos.APOIO_TITULO, bg=FUNDO_APOIO, fg=VERDE_ESCURO, font=(E.FONTE,12,"bold")).grid(row=0,column=0,sticky="w")
        self.lb_mensagem = tk.Label(card, text="Contribua voluntariamente para manter o projeto gratuito e em evolução.", bg=FUNDO_APOIO, fg=E.TEXTO, font=E.F_PEQUENA, justify="left", wraplength=530)
        self.lb_mensagem.grid(row=1,column=0,sticky="w",pady=(3,4))
        tk.Label(card,text=f"Beneficiário: {creditos.PIX_BENEFICIARIO}",bg=FUNDO_APOIO,fg=SUAVE,font=E.F_PEQUENA).grid(row=2,column=0,sticky="w")
        caixa = tk.Frame(card,bg=BRANCO,padx=8,pady=4,highlightthickness=1,highlightbackground=BORDA_APOIO)
        caixa.grid(row=3,column=0,sticky="ew",pady=(3,0))
        tk.Label(caixa,text="PIX (e-mail)",bg=BRANCO,fg=SUAVE,font=E.F_PEQUENA).pack(side="left")
        self.var_pix = tk.StringVar(value=creditos.PIX)
        tk.Entry(caixa,textvariable=self.var_pix,state="readonly",readonlybackground=BRANCO,fg=AZUL,relief="flat",bd=0,font=E.F_NEGRITO).pack(side="left",fill="x",expand=True,padx=8)
        acoes = tk.Frame(card,bg=FUNDO_APOIO)
        acoes.grid(row=4,column=0,sticky="ew",pady=(6,0))
        self.bt_pix = botao(acoes,"Copiar chave PIX",self.copiar_pix,fundo=VERDE,hover=VERDE_HOVER,padx=10,pady=4)
        self.bt_pix.pack(side="left")
        self.bt_compartilhar = ttk.Button(acoes,text="Compartilhar projeto",command=self.compartilhar)
        self.bt_compartilhar.pack(side="left",padx=6)
        self.lb_aviso = tk.Label(card,text="",bg=FUNDO_APOIO,fg=VERDE_ESCURO,font=E.F_PEQUENA,wraplength=530,justify="left")
        self.lb_aviso.grid(row=5,column=0,sticky="w")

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
