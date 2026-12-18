"""
Tela de carregamento exibida na abertura do AtivaLICITEI (v3.6.6).

Janela compacta e centralizada, desenhada só com Tkinter (Canvas), que acompanha as etapas reais da
inicialização em main.App.etapas_inicializacao(): marca, título "Carregando o sistema", mensagem da
etapa atual e barra com percentual. Não importa módulos pesados (nem o estilo do sistema) para aparecer
assim que o Tkinter estiver disponível. Todas as chamadas acontecem na thread principal.
"""

import os
import tkinter as tk
from tkinter import font as tkfont

from paths import resource_path

# Paleta: azul-marinho com destaque em verde-petróleo (identidade do AtivaLICITEI em fundo escuro)
FUNDO = "#0B1B36"
BORDA = "#1E355A"
DESTAQUE = "#19C2AE"        # verde-petróleo claro: contraste AA sobre o azul-marinho
LINHA_DECOR = "#14706F"
TRILHA = "#26385A"
TEXTO = "#FFFFFF"
TEXTO_SUAVE = "#B4C1D4"
FONTE = "Segoe UI"

LARGURA, ALTURA = 600, 320  # em pixels lógicos (96 dpi); multiplicados pela escala do Windows
MARGEM = 44
LOGOS = ((1.0, "assets/logo_carregamento.png"), (1.5, "assets/logo_carregamento_150.png"),
         (2.0, "assets/logo_carregamento_200.png"))


def escala_da_tela(widget) -> float:
    """Fator da escala do Windows (1.0 = 100 %, 1.5 = 150 %…). Com o processo ciente de DPI, o Tk
    informa a densidade real do monitor."""
    try:
        return max(1.0, min(3.0, float(widget.winfo_fpixels("1i")) / 96.0))
    except (tk.TclError, ValueError):
        return 1.0


def arquivo_logo(escala: float):
    """PNG da marca mais próximo da escala (sem redimensionar em tempo de execução)."""
    candidatos = sorted(LOGOS, key=lambda par: abs(par[0] - escala))
    for _fator, relativo in candidatos:
        caminho = str(resource_path(relativo))
        if os.path.exists(caminho):
            return caminho
    return None


class TelaCarregamento:
    """Janela sem bordas filha da raiz (oculta) do aplicativo."""

    def __init__(self, master, versao: str = ""):
        self.master = master
        self.percentual = 0
        self.mensagem = ""
        self._fechada = False
        self.escala = s = escala_da_tela(master)
        self.largura, self.altura = round(LARGURA * s), round(ALTURA * s)

        self.janela = j = tk.Toplevel(master, bg=FUNDO)
        j.withdraw()
        j.overrideredirect(True)
        j.title("AtivaLICITEI — Carregando")
        j.configure(cursor="watch")
        self.canvas = c = tk.Canvas(j, width=self.largura, height=self.altura, bg=FUNDO,
                                    highlightthickness=1, highlightbackground=BORDA, bd=0)
        c.pack(fill="both", expand=True)

        def px(v):
            return round(v * s)

        self._px = px
        familias = set(tkfont.families(j))
        familia = FONTE if FONTE in familias else "TkDefaultFont"
        f_titulo = (familia, 20, "bold")
        f_msg = (familia, 11)
        f_pct = (familia, 13, "bold")
        f_versao = (familia, 8)

        # linhas decorativas (canto superior direito), como no mockup
        w, h = self.largura, self.altura
        for dx, cor in ((0, LINHA_DECOR), (px(46), "#10524F")):
            c.create_line(w - px(150) + dx, px(150), w - px(70) + dx, 0, fill=cor, width=max(1, px(1.2)))
            c.create_line(w - px(150) + dx, px(150), w - px(110) + dx, px(214), fill=cor,
                          width=max(1, px(1.2)))

        # marca oficial (PNG branco); sem a imagem, o nome em texto com o mesmo peso visual
        x, y = px(MARGEM), px(36)
        self._logo = None
        caminho = arquivo_logo(s)
        if caminho:
            try:
                self._logo = tk.PhotoImage(master=j, file=caminho)
            except tk.TclError:
                self._logo = None
        if self._logo is not None:
            c.create_image(x, y, image=self._logo, anchor="nw")
            y_base = y + self._logo.height()
        else:
            ativa = c.create_text(x, y, text="Ativa", fill=TEXTO, anchor="nw", font=(familia, 26))
            x2 = c.bbox(ativa)[2]
            c.create_text(x2, y, text="LICITEI", fill=TEXTO, anchor="nw", font=(familia, 26, "bold"))
            y_base = c.bbox(ativa)[3]
        y = y_base + px(12)
        c.create_rectangle(x, y, x + px(72), y + px(3), fill=DESTAQUE, outline="")

        y += px(28)
        self.txt_titulo = c.create_text(x, y, text="Carregando o sistema", fill=TEXTO, anchor="nw",
                                        font=f_titulo)
        y = c.bbox(self.txt_titulo)[3] + px(4)
        self.txt_msg = c.create_text(x, y, text="Iniciando…", fill=TEXTO_SUAVE, anchor="nw", font=f_msg,
                                     width=w - x - px(MARGEM))

        # barra de progresso + percentual
        self.txt_pct = c.create_text(w - px(MARGEM), h - px(46), text="0%", fill=TEXTO, anchor="e",
                                     font=f_pct)
        larg_pct = tkfont.Font(root=j, font=f_pct).measure("100%")
        self.barra_x0, self.barra_x1 = x, w - px(MARGEM) - larg_pct - px(18)
        yb, alt = h - px(46), max(4, px(7))
        self.barra_y0, self.barra_y1 = yb - alt // 2, yb - alt // 2 + alt
        c.create_rectangle(self.barra_x0, self.barra_y0, self.barra_x1, self.barra_y1, fill=TRILHA, outline="")
        self.barra = c.create_rectangle(self.barra_x0, self.barra_y0, self.barra_x0, self.barra_y1,
                                        fill=DESTAQUE, outline="")
        if versao:
            c.create_text(w - px(10), h - px(8), text=f"v{versao}", fill="#5D7091", anchor="se", font=f_versao)

        self._centralizar()
        j.deiconify()
        j.lift()
        j.update_idletasks()

    # ------------------------------------------------------------------ API
    def _centralizar(self):
        j = self.janela
        try:
            # área do monitor principal; em várias telas, a raiz fica no principal
            sw, sh = j.winfo_screenwidth(), j.winfo_screenheight()
        except tk.TclError:
            sw, sh = self.largura, self.altura
        x = max(0, (sw - self.largura) // 2)
        y = max(0, (sh - self.altura) // 2)
        j.geometry(f"{self.largura}x{self.altura}+{x}+{y}")

    def etapa(self, mensagem: str, percentual: int):
        """Mostra a etapa em andamento e o percentual já concluído (nunca recua)."""
        if self._fechada:
            return
        self.percentual = max(self.percentual, max(0, min(100, int(percentual))))
        self.mensagem = mensagem
        c = self.canvas
        try:
            c.itemconfigure(self.txt_msg, text=mensagem)
            c.itemconfigure(self.txt_pct, text=f"{self.percentual}%")
            fim = self.barra_x0 + (self.barra_x1 - self.barra_x0) * self.percentual / 100
            c.coords(self.barra, self.barra_x0, self.barra_y0, fim, self.barra_y1)
            c.update_idletasks()  # redesenha só esta janela; a principal continua oculta
        except tk.TclError:
            self._fechada = True

    def fechar(self):
        if self._fechada:
            return
        self._fechada = True
        try:
            self.janela.destroy()
        except tk.TclError:
            pass

    @property
    def aberta(self) -> bool:
        return not self._fechada
