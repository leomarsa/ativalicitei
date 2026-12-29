"""
Dashboard — tela inicial do AtivaLICITEI ("Visão geral").

Interface em Tkinter/ttk (mesmo framework do restante do sistema). Atualizações independentes por after():
relógio (1 s), indicadores internos, agenda de prazos, dólar, clima e Radar, cada uma com o seu intervalo
configurável. Consultas externas rodam em threads (radar.Tarefa: Thread + Queue + after()), nunca em paralelo
com elas mesmas, e todos os temporizadores são cancelados quando o painel é destruído.
Sem dados fictícios: quando não há valor válido, o painel mostra "Dado indisponível".
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import ttk

from paths import data_atualizacao_instalada

import dashboard_api as A
import dashboard_dados as D
import database
import ui_icons as UI
import estilo as E
from calculos import fmt_moeda

# Paleta do Dashboard (especificação v2.4)
AZUL = "#102B49"
VERDE = "#16A34A"
VERDE_ESC = "#15803D"
VERDE_CLARO = "#DCFCE7"
BRANCO = "#FFFFFF"
FUNDO = "#F8FAFC"
BORDA = "#E2E8F0"
TEXTO = "#0F172A"
SUAVE = "#64748B"
ALERTA = "#F59E0B"
CRITICO = "#DC2626"
CINZA_BARRA = "#E2E8F0"
FONTE = "Segoe UI"

CORES_FAIXA = {  # (fundo, texto)
    "normal": ("#DCFCE7", "#166534"), "atencao": ("#FEF3C7", "#92400E"), "urgente": ("#FFEDD5", "#C2410C"),
    "critico": ("#FEE2E2", "#B91C1C"), "encerrado": ("#FEE2E2", "#B91C1C"),
}
CORES_NIVEL = {"critico": CRITICO, "atencao": ALERTA, "info": "#2563EB"}
INDISPONIVEL = "Dado indisponível"


def _ajustar_wrap(rotulo, largura):
    if int(rotulo.cget("wraplength")) != largura:
        rotulo.configure(wraplength=largura)


def moeda_curta(v) -> str:
    if v is None:
        return INDISPONIVEL
    f = float(v)
    if abs(f) >= 1_000_000:
        return f"R$ {f / 1_000_000:,.2f} mi".replace(",", "X").replace(".", ",").replace("X", ".")
    if abs(f) >= 10_000:
        return f"R$ {f / 1_000:,.1f} mil".replace(",", "X").replace(".", ",").replace("X", ".")
    return fmt_moeda(v)


def num_br(v, casas=2) -> str:
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _estilos(widget):
    st = ttk.Style(widget)
    st.configure("Painel.Treeview", background=BRANCO, fieldbackground=BRANCO, foreground=TEXTO, rowheight=23,
                 bordercolor=BORDA, font=(FONTE, 10))
    st.map("Painel.Treeview", background=[("selected", "#E7F6EC")], foreground=[("selected", TEXTO)])
    st.configure("Painel.Treeview.Heading", background="#F1F5F9", foreground=TEXTO, font=(FONTE, 9, "bold"),
                 relief="flat", padding=(4, 3), bordercolor=BORDA)
    st.map("Painel.Treeview.Heading", background=[("active", "#E2E8F0")])
    # Botão principal: verde-petróleo em todas as telas (decisão do Leomar, 2026-12-18). O nome do estilo foi mantido
    # para não mexer nas telas; o verde #16A34A continua só em ícones e indicadores de situação.
    principal, escuro = E.VERDE_PETROLEO, E.VERDE_PETROLEO_ESCURO
    st.configure("Verde.TButton", background=principal, foreground=BRANCO, bordercolor=principal, lightcolor=principal,
                 darkcolor=principal, font=(FONTE, 10, "bold"), padding=(9, 4))
    st.map("Verde.TButton", background=[("active", escuro), ("disabled", "#9BBFC1")],
           lightcolor=[("active", escuro)], darkcolor=[("active", escuro)], foreground=[("disabled", BRANCO)])
    st.configure("Claro.TButton", background=BRANCO, foreground=TEXTO, bordercolor="#CBD5E1", padding=(8, 4),
                 font=(FONTE, 10))
    st.map("Claro.TButton", background=[("active", "#F1F5F9")])
    # botão discreto "♡ Apoie o projeto": contorno e texto azul-marinho, sem cor chamativa
    st.configure("Apoio.TButton", background=BRANCO, foreground="#102B49", bordercolor="#102B49", padding=(8, 4),
                 font=(FONTE, 10, "bold"), lightcolor=BRANCO, darkcolor=BRANCO)
    st.map("Apoio.TButton", background=[("active", "#EEF3F8")])
    st.configure("Mini.TButton", background=BRANCO, foreground=TEXTO, bordercolor="#CBD5E1", padding=(6, 2),
                 font=(FONTE, 9))
    st.map("Mini.TButton", background=[("active", "#F1F5F9")])
    from responsive_layout import aplicar_estilos
    aplicar_estilos(widget)


def _registrar_erro(contexto):
    import os
    import traceback
    try:
        with open(os.path.join(database.DB_DIR, "erros.log"), "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%d/%m/%Y %H:%M:%S}] {contexto}\n{traceback.format_exc()}\n")
    except OSError:
        pass


def caixa(pai, **kw):
    """Cartão branco com borda suave."""
    return tk.Frame(pai, bg=BRANCO, highlightbackground=BORDA, highlightthickness=1, **kw)


def titulo_secao(pai, texto, icone="", cor=VERDE):
    f = tk.Frame(pai, bg=BRANCO)
    if icone:
        UI.icone(f, {"Licitações por etapa":"etapas", "Próximos prazos":"prazos", "Radar Licitei":"radar"}.get(texto, "relatorios"), cor, BRANCO, 15).pack(side="left", padx=(0, 5))
    tk.Label(f, text=texto, bg=BRANCO, fg=TEXTO, font=(FONTE, 11, "bold")).pack(side="left")
    return f


def clicavel(widgets, acao):
    for w in widgets:
        w.configure(cursor="hand2")
        w.bind("<Button-1>", lambda e: acao())


# ==========================================================================
# Ícones desenhados (independem de fontes de símbolos instaladas)
# ==========================================================================

def desenhar_clima(cv: tk.Canvas, icone: str, dia=True):
    cv.delete("all")
    cv.create_rectangle(0, 0, 60, 60, fill=VERDE_CLARO, outline="")
    sol = icone in ("sol", "parcial")
    if sol and dia:
        cx, cy, r = (30, 30, 11) if icone == "sol" else (36, 22, 9)
        for i in range(8):
            import math
            a = i * math.pi / 4
            cv.create_line(cx + math.cos(a) * (r + 3), cy + math.sin(a) * (r + 3), cx + math.cos(a) * (r + 7),
                           cy + math.sin(a) * (r + 7), fill="#F59E0B", width=2)
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#FBBF24", outline="#F59E0B")
    elif sol:  # noite
        cv.create_oval(20, 14, 42, 36, fill="#FDE68A", outline="")
        cv.create_oval(27, 10, 47, 32, fill=VERDE_CLARO, outline="")
    if icone != "sol":
        cor = "#CBD5E1" if icone in ("parcial", "nuvem", "nevoa", "neve") else "#94A3B8"
        y = 30 if icone == "parcial" else 24
        for x0, y0, x1, y1 in ((12, y + 4, 30, y + 20), (22, y - 4, 42, y + 16), (32, y + 4, 50, y + 20)):
            cv.create_oval(x0, y0, x1, y1, fill=cor, outline=cor)
        cv.create_rectangle(20, y + 10, 42, y + 20, fill=cor, outline=cor)
        if icone in ("chuva", "garoa"):
            for x in (20, 30, 40):
                cv.create_line(x, 48, x - 3, 56 if icone == "chuva" else 52, fill="#2563EB", width=2)
        elif icone == "tempestade":
            cv.create_polygon(30, 44, 24, 54, 30, 54, 26, 60, 38, 48, 31, 48, 35, 44, fill="#F59E0B")
        elif icone == "nevoa":
            for yy in (48, 53):
                cv.create_line(14, yy, 48, yy, fill="#94A3B8", width=2)
        elif icone == "neve":
            for x in (20, 30, 40):
                cv.create_text(x, 52, text="*", fill="#3B82F6", font=(FONTE, 10, "bold"))


    cv.scale("all", 0, 0, .6, .6)


def desenhar_relogio(cv: tk.Canvas, h, m, s):
    import math
    cv.delete("all")
    cv.create_rectangle(0, 0, 60, 60, fill=VERDE_CLARO, outline="")
    cv.create_oval(10, 10, 50, 50, outline=VERDE, width=3, fill=BRANCO)
    for ang, comp, larg in (((h % 12 + m / 60) * 30, 11, 3), ((m + s / 60) * 6, 16, 2), (s * 6, 17, 1)):
        a = math.radians(ang - 90)
        cv.create_line(30, 30, 30 + math.cos(a) * comp, 30 + math.sin(a) * comp,
                       fill=VERDE if larg > 1 else CRITICO, width=larg, capstyle="round")
    cv.create_oval(28, 28, 32, 32, fill=VERDE, outline="")


    cv.scale("all", 0, 0, .6, .6)


def desenhar_dolar(cv: tk.Canvas):
    cv.delete("all")
    cv.configure(bg=VERDE_CLARO)
    UI.desenhar(cv, "dolar", VERDE, 30)


def desenhar_serie(cv: tk.Canvas, pontos, largura=150, altura=46):
    """Mini gráfico apenas com histórico real; sem pontos suficientes, não desenha nada inventado."""
    cv.delete("all")
    valores = [v for _, v in pontos or [] if v is not None]
    if len(valores) < 2:
        cv.create_text(largura / 2, altura / 2, text="histórico indisponível", fill=SUAVE, font=(FONTE, 8))
        return
    lo, hi = min(valores), max(valores)
    amp = (hi - lo) or 1
    n = len(valores)
    xy = []
    for i, v in enumerate(valores):
        xy += [4 + i * (largura - 8) / (n - 1), altura - 6 - (v - lo) / amp * (altura - 12)]
    cor = VERDE if valores[-1] >= valores[0] else CRITICO
    cv.create_polygon(*xy, xy[-2], altura, xy[0], altura, fill="#E7F6EC" if cor == VERDE else "#FDECEC", outline="")
    cv.create_line(*xy, fill=cor, width=2, smooth=True)
    cv.create_oval(xy[-2] - 3, xy[-1] - 3, xy[-2] + 3, xy[-1] + 3, fill=cor, outline=cor)


# ==========================================================================
# Painel
# ==========================================================================

class PainelDashboard(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=FUNDO)
        self.app = app
        _estilos(self)
        self._timers = {}
        self._ocupado = set()
        self._tarefas = []
        self.painel = None
        self.bind("<Destroy>", self._ao_destruir)

        # área rolável (resoluções menores que 1920×1080)
        self.canvas = tk.Canvas(self, bg=FUNDO, highlightthickness=0, bd=0)
        self.barra = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.barra.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.barra.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.corpo = tk.Frame(self.canvas, bg=FUNDO, padx=10, pady=8)
        self._janela = self.canvas.create_window(0, 0, window=self.corpo, anchor="nw")
        self.corpo.bind("<Configure>", self._ajustar_rolagem)
        self.canvas.bind("<Configure>", self._ajustar_largura)
        self.bind_all("<MouseWheel>", self._roda, add="+")
        self.bind_all("<Button-4>", lambda e: self._rolar(-1), add="+")
        self.bind_all("<Button-5>", lambda e: self._rolar(1), add="+")

        c = self.corpo
        for col, peso in enumerate((3, 5, 3)):
            c.columnconfigure(col, weight=peso, uniform="col")
        self._montar_cabecalho()
        self._montar_faixa()
        self._montar_cards()
        self._montar_etapas()
        self._montar_prazos()
        self._montar_radar()
        self._montar_ranking()
        self._montar_recentes()
        self._montar_alertas()
        self._montar_insights()
        self._montar_rodape()
        self.bind("<Configure>", lambda e: self._distribuir_widgets(self.winfo_width()))
        self.aplicar_configuracao()

    # ---------------------------------------------------------------- rolagem / temporizadores
    def _ajustar_rolagem(self, _=None):
        regiao = self.canvas.bbox("all")
        if regiao and self.canvas.cget("scrollregion") != " ".join(map(str, regiao)):
            self.canvas.configure(scrollregion=regiao)

    def _ajustar_largura(self, evento):
        self.canvas.itemconfigure(self._janela, width=evento.width)
        self._ajustar_rolagem()

    def _visivel(self):
        try:
            return self.winfo_ismapped()
        except tk.TclError:
            return False

    def _rolar(self, passos):
        if self._visivel():
            self.canvas.yview_scroll(passos, "units")

    def _roda(self, e):
        if not self._visivel():
            return
        w = e.widget
        if isinstance(w, (ttk.Treeview, tk.Text)) or str(w).endswith("treeview"):
            return  # a tabela rola sozinha
        self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), "units")

    def _na_tela(self) -> bool:
        """True se o Dashboard está à vista (não escondido por outra tela nem coberto por uma página integrada).
        Os ciclos automáticos só redesenham quando ele está à vista; ao voltar, abrir_dashboard atualiza tudo."""
        try:
            if not self.winfo_ismapped():
                return False
        except tk.TclError:
            return False
        area = getattr(self.app, "area_dialogos", None)
        return not (area is not None and getattr(area, "paginas", None))

    def _ciclo_indicadores(self):
        if self._na_tela():
            self.atualizar_indicadores()
        else:
            self.agendar("indicadores", D.inteiro("int_indicadores") * 1000, self._ciclo_indicadores)

    def agendar(self, nome, ms, func):
        self.cancelar(nome)
        try:
            self._timers[nome] = self.after(max(50, int(ms)), lambda: (self._timers.pop(nome, None), func()))
        except tk.TclError:
            pass

    def cancelar(self, nome=None):
        nomes = [nome] if nome else list(self._timers)
        for n in nomes:
            tid = self._timers.pop(n, None)
            if tid:
                try:
                    self.after_cancel(tid)
                except tk.TclError:
                    pass

    def _ao_destruir(self, e):
        if e.widget is self:
            self.cancelar()
            for t in self._tarefas:
                try:
                    t.cancelar.set()
                except Exception:  # noqa: BLE001
                    pass

    def _tarefa(self, nome, trabalho, ok, falha):
        """Uma tarefa por fonte: nunca duas consultas simultâneas à mesma API."""
        if nome in self._ocupado:
            return False
        from radar import Tarefa
        self._ocupado.add(nome)

        def fim(func):
            def f(valor):
                self._ocupado.discard(nome)
                func(valor)
            return f

        t = Tarefa(self, trabalho, None, fim(ok), fim(falha))
        self._tarefas = [x for x in self._tarefas if x.ativa] + [t]
        return t

    # ---------------------------------------------------------------- cabeçalho
    def _montar_cabecalho(self):
        topo = tk.Frame(self.corpo, bg=FUNDO)
        topo.grid(row=0, column=0, columnspan=3, sticky="ew")
        topo.columnconfigure(0, weight=1)
        tk.Label(topo, text="Painel de licitações", bg=FUNDO, fg=TEXTO, font=(FONTE, 17, "bold")).grid(row=0, column=0, sticky="w")
        self.lb_saudacao = tk.Label(topo, text="", bg=FUNDO, fg=AZUL, font=(FONTE, 9), anchor="w", justify="left")
        self.lb_saudacao.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3,0))
        self.lb_saudacao.bind("<Configure>", lambda e: _ajustar_wrap(self.lb_saudacao, max(100, e.width - 8)))
        bt = tk.Frame(topo, bg=FUNDO)
        bt.grid(row=2, column=0, sticky="w", pady=(8, 0))
        self.bt_apoie = UI.botao(ttk.Button(bt, style="Apoio.TButton", command=lambda: self.app.sobre(apoio=True)), "apoio", TEXTO, "Apoie o projeto")
        self.bt_apoie.pack(side="left", padx=(0, 5))
        import creditos
        import sobre_ui
        self.dica_apoie = sobre_ui.Dica(self.bt_apoie, creditos.APOIO_TOOLTIP)
        self.bt_sino = UI.botao(ttk.Button(bt, style="Claro.TButton", command=self.ver_alertas, width=4), "alertas", TEXTO, "0")
        self.bt_sino.pack(side="left", padx=(0, 5))
        UI.botao(ttk.Button(bt, style="Claro.TButton", width=2, command=self.configurar), "config", TEXTO, "").pack(side="left", padx=(0, 5))
        UI.botao(ttk.Button(bt, style="Verde.TButton", command=lambda: self.app.nova_licitacao()), "radar", BRANCO, "Buscar e copiar licitação").pack(side="left")

        versao = getattr(self.app, "versao", None)
        if versao:
            atualizada = data_atualizacao_instalada()
            data = atualizada.strftime("%d/%m/%Y às %H:%M") if atualizada else "não registrada"
            tk.Label(topo, text=f"Versão {versao}  ·  Última atualização: {data}", bg=FUNDO,
                     fg=SUAVE, font=(FONTE, 8), anchor="w").grid(row=3, column=0, sticky="w", pady=(6, 0))
        radar_versao = getattr(self.app, "radar_versao", None)
        if radar_versao:
            ttk.Button(topo, textvariable=radar_versao.texto, style="Claro.TButton",
                       command=radar_versao.abrir_ou_verificar).grid(
                row=3, column=1, sticky="e", padx=(8, 0), pady=(6, 0))
        self._montar_aviso_configuracao(topo)

    def _montar_aviso_configuracao(self, pai):
        fundo = "#FFF8E8"
        quadro = self.aviso_configuracao = caixa(pai, padx=10, pady=6)
        quadro.configure(bg=fundo)
        quadro.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        tk.Label(quadro, text="Configurações pendentes", bg=fundo, fg=TEXTO,
                 font=(FONTE, 10, "bold")).pack(anchor="w")
        tk.Label(quadro, text="Você já pode consultar licitações no Radar.",
                 bg=fundo, fg=TEXTO, anchor="w").pack(fill="x")
        self.acoes_configuracao = {}
        for aba, texto in (("emitente", "Cadastrar emitente"), ("ia", "Configurar IA")):
            self.acoes_configuracao[aba] = ttk.Button(
                quadro, text=texto, command=lambda aba=aba: self.app.configuracoes(aba=aba))
        quadro.grid_remove()

    def atualizar_aviso_configuracao(self):
        import ia_provedores as IP
        import logistica

        try:
            ia_configurada = any(IP.pendencia_configuracao(p) is None for p in IP.listar())
        except Exception:  # noqa: BLE001 - um problema de credenciais não deve bloquear o Dashboard
            ia_configurada = False
        pendencias = {
            "emitente": not logistica.emitente_configurado(),
            "ia": not ia_configurada,
        }
        for aba, pendente in pendencias.items():
            botao = self.acoes_configuracao[aba]
            if pendente and not botao.winfo_manager():
                botao.pack(anchor="w", pady=(3, 0))
            elif not pendente:
                botao.pack_forget()
        if any(pendencias.values()):
            self.aviso_configuracao.grid()
        else:
            self.aviso_configuracao.grid_remove()

    def _atualizar_saudacao(self, agora):
        nome = D.nome_usuario()
        empresa = D.nome_empresa()
        texto = f"{A.saudacao(agora.hour)}{', ' + nome if nome else ''}. Acompanhe suas oportunidades e resultados"
        texto += f" — {empresa}." if empresa else "."
        if self.lb_saudacao.cget("text") != texto:
            self.lb_saudacao.configure(text=texto)

    # ---------------------------------------------------------------- clima · relógio · dólar
    def _montar_faixa(self):
        f = caixa(self.corpo)
        self.faixa = f
        f.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.blocos = {}

        def bloco(chave):
            b = tk.Frame(f, bg=BRANCO, padx=8, pady=5)
            cv = tk.Canvas(b, width=36, height=36, bg=BRANCO, highlightthickness=0)
            cv.grid(row=0, column=0, rowspan=4, sticky="nw", padx=(0, 6))
            tit = tk.Label(b, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w")
            tit.grid(row=0, column=1, sticky="w")
            val = tk.Label(b, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 15, "bold"), anchor="w")
            val.grid(row=1, column=1, sticky="w")
            sub = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left")
            sub.grid(row=2, column=1, sticky="w")
            rod = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w", justify="left")
            rod.grid(row=3, column=1, sticky="w")
            b.columnconfigure(1, weight=1)
            self.blocos[chave] = {"frame": b, "canvas": cv, "titulo": tit, "valor": val, "sub": sub, "rodape": rod}
            extra = 40

            def quebrar(e, labels=(tit, sub, rod), extra=extra):
                for w in labels:
                    _ajustar_wrap(w, max(120, e.width - 52 - extra))
            b.bind("<Configure>", quebrar)
            return b

        bloco("clima")
        bloco("relogio")
        b = bloco("dolar")
        self.cv_serie = tk.Canvas(b, width=150, height=19, bg=BRANCO, highlightthickness=0)
        self.cv_serie.grid(row=4, column=1, sticky="ew", pady=(4, 0))
        self.cv_serie.bind("<Configure>", lambda e: self._mostrar_serie())
        self.lb_var = tk.Label(b, text="", bg=BRANCO, font=(FONTE, 11, "bold"), anchor="e")
        self.lb_var.grid(row=1, column=2, sticky="e", padx=(8, 0))
        b.columnconfigure(2, weight=0)
        self.lb_var.grid_forget()
        for chave in ("clima", "dolar"):
            w = self.blocos[chave]
            ttk.Button(w["frame"], text="↻", style="Mini.TButton", width=2,
                       command=(self.atualizar_clima if chave == "clima" else self.atualizar_dolar)).grid(
                row=3, column=2, sticky="e")
        desenhar_dolar(self.blocos["dolar"]["canvas"])
        self._seps = []

    def _distribuir_faixa(self):
        for s in self._seps:
            s.destroy()
        self._seps = []
        visiveis = [k for k, c in (("clima", "mostrar_clima"), ("relogio", "mostrar_relogio"), ("dolar", "mostrar_dolar"))
                    if D.ligado(c)]
        for k, b in self.blocos.items():
            b["frame"].grid_forget()
        for i in range(5):
            self.faixa.columnconfigure(i, weight=0, uniform="")
        if not visiveis:
            self.faixa.grid_remove()
            return
        self.faixa.grid()
        col = 0
        for i, k in enumerate(visiveis):
            if i:
                s = tk.Frame(self.faixa, bg=BORDA, width=1)
                s.grid(row=0, column=col, sticky="ns", pady=12)
                self._seps.append(s)
                col += 1
            self.blocos[k]["frame"].grid(row=0, column=col, sticky="nsew")
            self.faixa.columnconfigure(col, weight=1, uniform="bloco")
            col += 1

    # relógio ---------------------------------------------------------------
    def _tique(self):
        if not self._na_tela():            # escondido: não consulta o banco nem redesenha o relógio a cada segundo
            self.agendar("relogio", 1000, self._tique)
            return
        fuso = D.obter("fuso") or A.FUSO_PADRAO
        agora = A.agora_em(fuso)
        _, exato = A.fuso(fuso)
        b = self.blocos["relogio"]
        loc = D.local_clima()
        b["titulo"].configure(text=f"Hora local — {loc['cidade']}")
        b["valor"].configure(text=agora.strftime("%H:%M:%S"))
        b["sub"].configure(text=f"{A.DIAS_SEMANA[agora.weekday()].capitalize()}, {agora:%d/%m/%Y}")
        b["rodape"].configure(text=A.rotulo_fuso(fuso, agora) + ("" if exato else " (deslocamento fixo — instale tzdata)"))
        desenhar_relogio(b["canvas"], agora.hour, agora.minute, agora.second)
        if agora.second == 0 or not self.lb_saudacao.cget("text"):
            self._atualizar_saudacao(agora)
        passo = D.inteiro("int_relogio")
        self.agendar("relogio", 1000 - agora.microsecond // 1000 if passo == 1 else passo * 1000, self._tique)

    # clima -----------------------------------------------------------------
    def _mostrar_clima(self):
        b = self.blocos["clima"]
        loc = D.local_clima()
        b["titulo"].configure(text=f"Clima em {loc['cidade']}" + (f"/{loc['uf']}" if loc["uf"] else ""))
        c = D.cache("clima")
        d = c["dados"]
        if d and (d.get("_local") or "").lower() != loc["chave"]:
            d = None  # cache de outra cidade
        if not d:
            b["valor"].configure(text=INDISPONIVEL, font=(FONTE, 13, "bold"), fg=SUAVE)
            b["sub"].configure(text=c["erro"] or "Aguardando a primeira consulta…")
            b["rodape"].configure(text="Fonte: Open-Meteo")
            desenhar_clima(b["canvas"], "nuvem")
            return
        b["valor"].configure(text=f"{num_br(d['temperatura'], 0)} °C", font=(FONTE, 15, "bold"), fg=TEXTO)
        partes = [d["condicao"]]
        if d.get("sensacao") is not None:
            partes.append(f"sensação {num_br(d['sensacao'], 0)} °C")
        linha2 = []
        if d.get("minima") is not None and d.get("maxima") is not None:
            linha2.append(f"mín {num_br(d['minima'], 0)}° · máx {num_br(d['maxima'], 0)}°")
        if d.get("umidade") is not None:
            linha2.append(f"umidade {num_br(d['umidade'], 0)} %")
        b["sub"].configure(text=" · ".join(partes) + ("\n" + " · ".join(linha2) if linha2 else ""))
        velho = D.desatualizado(c, D.inteiro("int_clima"))
        hora = (c["obtido_em"] or "")[11:16]
        b["rodape"].configure(text=f"Open-Meteo · atualizado às {hora}" + (" · desatualizado" if velho else ""),
                              fg=ALERTA if velho else SUAVE)
        if self._offline():
            self._rodape_offline("clima", c["obtido_em"])
        desenhar_clima(b["canvas"], d.get("icone") or "nuvem", d.get("dia", True))

    def atualizar_clima(self, agendar=True):
        if agendar:
            self.agendar("clima", D.inteiro("int_clima") * 1000, self.atualizar_clima)
        if not D.ligado("mostrar_clima"):
            return
        loc = D.local_clima()

        def trabalho(cancelar, prog):
            geo = None
            lat, lon = loc["latitude"], loc["longitude"]
            if lat is None:
                geo = A.geocodificar(loc["cidade"], loc["uf"])
                lat, lon = geo["latitude"], geo["longitude"]
            return geo, A.clima(lat, lon, loc["fuso"])

        def ok(res):
            geo, d = res
            if geo:
                D.salvar_geocodificacao(loc["chave"], geo)
            d["_local"] = loc["chave"]
            D.cache_sucesso("clima", d)
            self._mostrar_clima()

        def falha(exc):
            D.cache_falha("clima", str(exc))
            self._registrar_falha("clima", str(exc))
            self._mostrar_clima()

        if self._offline():
            self._mostrar_clima()       # sem internet: não consulta; mostra o último valor válido
            return
        self.blocos["clima"]["rodape"].configure(text="Atualizando…", fg=SUAVE)
        self._tarefa("clima", trabalho, ok, falha)

    # dólar -----------------------------------------------------------------
    def _mostrar_dolar(self):
        b = self.blocos["dolar"]
        c = D.cache("cambio")
        d = c["dados"]
        if not d:
            b["titulo"].configure(text="Dólar — USD/BRL")
            b["valor"].configure(text=INDISPONIVEL, font=(FONTE, 13, "bold"), fg=SUAVE)
            b["sub"].configure(text=c["erro"] or "Aguardando a primeira consulta…")
            b["rodape"].configure(text="Fontes: AwesomeAPI · Banco Central (PTAX)")
            self.lb_var.grid_forget()
            desenhar_serie(self.cv_serie, [], max(120, self.cv_serie.winfo_width()), 19)
            return
        b["titulo"].configure(text=d.get("rotulo") or "Dólar — USD/BRL")
        b["valor"].configure(text=f"R$ {num_br(d['valor'], 4)}", font=(FONTE, 15, "bold"), fg=TEXTO)
        pct = d.get("variacao_pct")
        if pct is not None:
            seta = "▲" if pct > 0 else ("▼" if pct < 0 else "■")
            self.lb_var.configure(text=f"{seta} {num_br(pct, 2)} %", fg=VERDE if pct > 0 else (CRITICO if pct < 0 else SUAVE))
            self.lb_var.grid(row=1, column=2, sticky="e", padx=(8, 0))
        else:
            self.lb_var.grid_forget()
        linha = []
        if d.get("maxima") is not None and d.get("minima") is not None:
            linha.append(f"máx {num_br(d['maxima'], 4)} · mín {num_br(d['minima'], 4)}")
        elif d.get("tipo") == "ptax":
            linha.append("taxa única diária (sem máx./mín.)")
        ref = d.get("referencia_texto") or ""
        if not ref and d.get("referencia"):
            try:
                r = datetime.fromisoformat(d["referencia"])
                ref = (r.astimezone() if r.tzinfo else r).strftime("%d/%m/%Y %H:%M")
            except ValueError:
                ref = d["referencia"]
        elif ref:
            try:
                ref = datetime.strptime(ref, "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
            except ValueError:
                pass
        tipo = "Cotação de mercado (indicativa)" if d.get("tipo") == "mercado" else "Taxa oficial PTAX (venda)"
        b["sub"].configure(text=tipo + "\n" + " · ".join(linha + ([f"ref. {ref}"] if ref else [])))
        velho = D.desatualizado(c, D.inteiro("int_dolar"))
        rod = f"{d.get('fonte')} · {(c['obtido_em'] or '')[11:16]}" + (" · desatualizado" if velho else "")
        if d.get("aviso"):
            rod += " · " + ("AwesomeAPI" if d.get("tipo") == "ptax" else "PTAX") + " indisponível"
        b["rodape"].configure(text=rod, fg=ALERTA if velho or d.get("aviso") else SUAVE)
        if self._offline():
            self._rodape_offline("dolar", c["obtido_em"])
        self._mostrar_serie()

    def _mostrar_serie(self):
        d = D.cache("cambio")["dados"] or {}
        desenhar_serie(self.cv_serie, d.get("historico") or [], max(120, self.cv_serie.winfo_width()), 19)

    def atualizar_dolar(self, agendar=True):
        if agendar:
            self.agendar("dolar", D.inteiro("int_dolar") * 1000, self.atualizar_dolar)
        if not D.ligado("mostrar_dolar"):
            return
        pref = D.obter("fonte_cambio")
        try:
            import segredos
            chave = segredos.obter("awesomeapi") or ""
        except Exception:  # noqa: BLE001
            chave = ""

        def ok(d):
            D.cache_sucesso("cambio", d)
            self._mostrar_dolar()

        def falha(exc):
            D.cache_falha("cambio", str(exc))
            self._registrar_falha("cambio", str(exc))
            self._mostrar_dolar()

        if self._offline():
            self._mostrar_dolar()
            return
        self.blocos["dolar"]["rodape"].configure(text="Atualizando…", fg=SUAVE)
        self._tarefa("cambio", lambda c, p: A.cambio(pref, chave), ok, falha)

    @staticmethod
    def _offline() -> bool:
        try:
            import conectividade
            return not conectividade.permite_rede()
        except Exception:  # noqa: BLE001
            return False

    def _rodape_offline(self, bloco, obtido_em):
        """Sem internet: mantém o último valor válido, com a data, marcado como desatualizado."""
        quando = ""
        if obtido_em:
            quando = f" de {obtido_em[8:10]}/{obtido_em[5:7]} {obtido_em[11:16]}"
        self.blocos[bloco]["rodape"].configure(text=f"● Offline · dados{quando} desatualizados", fg=CRITICO)

    def conectividade_mudou(self, offline: bool, voltou: bool):
        """Avisado pela janela principal: offline marca clima/dólar como desatualizados; na reconexão atualiza."""
        if voltou:
            if D.ligado("mostrar_clima"):
                self.atualizar_clima(agendar=False)
            if D.ligado("mostrar_dolar"):
                self.atualizar_dolar(agendar=False)
        else:
            self._mostrar_clima()
            self._mostrar_dolar()

    def _registrar_falha(self, fonte, erro):
        if self._offline():
            return                      # sem internet não é falha da API: não gera alerta
        if D.ligado("alertas_ativos"):
            D._gravar([D.alerta_api(fonte, erro)], datetime.now())
            self._mostrar_alertas()

    # ---------------------------------------------------------------- cards
    def _montar_cards(self):
        f = tk.Frame(self.corpo, bg=FUNDO)
        f.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        self.faixa_cards = f
        self.cards = {}
        defs = (("analise", "Licitações em análise", "⚖"), ("valor", "Valor estimado em análise", "◈"),
                ("enviadas", "Propostas enviadas", "➤"), ("lucro", "Lucro projetado", "▲"))
        for i, (k, tit, ic) in enumerate(defs):
            c = caixa(f, padx=12, pady=9)
            c.grid(row=0, column=i, sticky="nsew", padx=4, pady=3)
            icl = UI.icone(c, {"analise":"licitacoes", "valor":"valor", "enviadas":"enviadas", "lucro":"lucro"}[k], VERDE, VERDE_CLARO, 21)
            icl.grid(row=0, column=0, sticky="nw", padx=(0, 6))
            t = tk.Label(c, text=tit, bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w", justify="left")
            t.grid(row=0, column=1, sticky="w")
            v = tk.Label(c, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 15, "bold"), anchor="w")
            v.grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 2))
            s = tk.Label(c, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w", justify="left", wraplength=220)
            s.grid(row=2, column=0, columnspan=2, sticky="nw", pady=(2,0))
            c.columnconfigure(1, weight=1)
            self.cards[k] = {"valor": v, "sub": s, "titulo": t, "frame": c}
            clicavel((c, icl, t, v, s), lambda k=k: self._abrir_card(k))

    def _abrir_card(self, k):
        p = self.painel
        if p is None:
            return
        ids, tit = {"analise": (p.em_analise, "em análise"), "valor": (p.em_analise, "em análise"),
                    "enviadas": (p.enviadas, "propostas enviadas"),
                    "lucro": (p.lucro_ids, "com análise completa (lucro projetado)")}[k]
        self.app.abrir_licitacoes_filtradas(ids, tit)

    def _mostrar_cards(self):
        p = self.painel
        c = self.cards
        c["analise"]["valor"].configure(text=str(len(p.em_analise)))
        c["analise"]["sub"].configure(text="Cadastro, cotação e análise de viabilidade")
        c["valor"]["valor"].configure(text=moeda_curta(p.valor_analise) if p.em_analise else "R$ 0,00",
                                      font=(FONTE, 15 if p.valor_analise is not None or not p.em_analise else 12, "bold"))
        sub = "Soma dos itens selecionados (tetos)"
        if p.valor_analise_sem_teto:
            sub += f" · {p.valor_analise_sem_teto} sem valor de referência"
        c["valor"]["sub"].configure(text=sub)
        c["enviadas"]["valor"].configure(text=str(len(p.enviadas)))
        c["enviadas"]["sub"].configure(text="Proposta enviada e em disputa")
        if p.lucro is None:
            c["lucro"]["valor"].configure(text=INDISPONIVEL, font=(FONTE, 12, "bold"))
        else:
            c["lucro"]["valor"].configure(text=moeda_curta(p.lucro), font=(FONTE, 15, "bold"),
                                          fg=CRITICO if p.lucro < 0 else TEXTO)
        c["lucro"]["sub"].configure(text=f"Projetado (não realizado) · {len(p.lucro_ids)} com custos completos"
                                         + (f" · {p.lucro_excluidas} excluída(s) por custos incompletos"
                                            if p.lucro_excluidas else ""))

    # ---------------------------------------------------------------- licitações por etapa
    def _montar_etapas(self):
        f = caixa(self.corpo, padx=8, pady=6)
        self.box_etapas = f
        f.grid(row=4, column=0, sticky="nsew", pady=(8, 0), padx=(0, 4))
        titulo_secao(f, "Licitações por etapa", "▮▮").pack(anchor="w")
        self.cv_etapas = tk.Canvas(f, bg=BRANCO, highlightthickness=0, height=100, width=180)
        self.cv_etapas.pack(fill="both", expand=True, pady=(4, 0))
        self.cv_etapas.bind("<Configure>", lambda e: self._desenhar_etapas())
        self.cv_etapas.bind("<Button-1>", self._clique_etapa)
        self.cv_etapas.bind("<Motion>", self._sobre_etapa)
        self._faixas_etapa = []

    def _desenhar_etapas(self):
        cv = self.cv_etapas
        cv.delete("all")
        self._faixas_etapa = []
        p = self.painel
        if p is None:
            return
        linhas = [(e, len(p.etapas[e])) for e in D.ETAPAS if p.etapas[e]]
        if not linhas:
            cv.configure(height=60)
            cv.create_text(4, 24, anchor="w", text="Nenhuma licitação cadastrada.", fill=SUAVE, font=(FONTE, 10))
            return
        larg = max(cv.winfo_width(), 180)
        alt_linha = 22
        altura = len(linhas) * alt_linha + 4
        if int(cv.cget("height")) != altura:
            cv.configure(height=altura)
        rot_w = 150 if larg > 360 else 118
        maximo = max(n for _, n in linhas)
        x0, x1 = rot_w + 8, larg - 34
        for i, (e, n) in enumerate(linhas):
            y = 4 + i * alt_linha
            cv.create_text(rot_w, y + 10, anchor="e", text=e, fill=TEXTO, font=(FONTE, 9 if rot_w < 150 else 10))
            cv.create_rectangle(x0, y + 3, x1, y + 17, fill=CINZA_BARRA, outline="")
            cor = CRITICO if e in ("Perdida",) else (SUAVE if e in D.ENCERRADAS else VERDE)
            cv.create_rectangle(x0, y + 3, x0 + max(4, (x1 - x0) * n / maximo), y + 17, fill=cor, outline="")
            cv.create_text(larg - 4, y + 10, anchor="e", text=str(n), fill=TEXTO, font=(FONTE, 10, "bold"))
            self._faixas_etapa.append((y, y + alt_linha, e))

    def _etapa_em(self, y):
        for y0, y1, e in self._faixas_etapa:
            if y0 <= y < y1:
                return e
        return None

    def _sobre_etapa(self, ev):
        self.cv_etapas.configure(cursor="hand2" if self._etapa_em(ev.y) else "")

    def _clique_etapa(self, ev):
        e = self._etapa_em(ev.y)
        if e and self.painel:
            self.app.abrir_licitacoes_filtradas(self.painel.etapas[e], f"etapa {e}")

    # ---------------------------------------------------------------- próximos prazos
    COLS_PRAZO = (("quando", "Data/hora", 108, "center"), ("tipo", "Tipo", 130, "w"), ("numero", "Edital", 110, "w"),
                  ("objeto", "Objeto", 170, "w"), ("orgao", "Órgão", 150, "w"), ("restante", "Tempo restante", 112, "w"),
                  ("situacao", "Situação", 100, "w"))

    def _montar_prazos(self):
        f = caixa(self.corpo, padx=8, pady=6)
        self.box_prazos = f
        f.grid(row=4, column=1, sticky="nsew", pady=(8, 0), padx=4)
        cab = tk.Frame(f, bg=BRANCO)
        cab.pack(fill="x")
        titulo_secao(cab, "Próximos prazos", "▦").pack(side="left")
        ttk.Button(cab, text="Gerenciar prazos…", style="Mini.TButton", command=self.gerenciar_prazos).pack(side="right")
        q = tk.Frame(f, bg=BRANCO)
        q.pack(fill="both", expand=True, pady=(4, 0))
        self.tv_prazos = ttk.Treeview(q, columns=[c[0] for c in self.COLS_PRAZO], show="headings", height=5,
                                      style="Painel.Treeview", selectmode="browse")
        for k, t, w, a in self.COLS_PRAZO:
            self.tv_prazos.heading(k, text=t, anchor="w" if a == "w" else "center")
            self.tv_prazos.column(k, width=w, minwidth=60, anchor=a, stretch=k in ("objeto", "orgao"))
        vs = ttk.Scrollbar(q, orient="vertical", command=self.tv_prazos.yview)
        self.tv_prazos.configure(yscrollcommand=vs.set)
        self.tv_prazos.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        q.columnconfigure(0, weight=1)
        q.rowconfigure(0, weight=1)
        for faixa, (fundo, cor) in CORES_FAIXA.items():
            self.tv_prazos.tag_configure(faixa, background=fundo if faixa != "normal" else BRANCO, foreground=cor
                                         if faixa != "normal" else TEXTO)
        self.tv_prazos.bind("<Double-1>", lambda e: self._abrir_prazo())
        self.tv_prazos.bind("<Configure>", lambda e: self._colunas_prazo(e.width))
        self.lb_prazos_vazio = tk.Label(f, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left")
        self.lb_prazos_vazio.pack(fill="x", pady=(4, 0))
        f.bind("<Configure>", lambda e: self.lb_prazos_vazio.configure(wraplength=max(100,e.width-22)) if int(self.lb_prazos_vazio.cget("wraplength") or 0) != max(100,e.width-22) else None)

    LARG_PRAZO = {"quando": 92, "tipo": 140, "numero": 112, "restante": 112, "situacao": 104}

    def _colunas_prazo(self, largura):
        """Colunas responsivas: em telas estreitas saem Situação (a cor da linha já indica), Órgão e Tipo."""
        cols = ["quando", "tipo", "numero", "objeto", "orgao", "restante", "situacao"]
        for limite, col in ((980, "situacao"), (820, "orgao"), (640, "tipo")):
            if largura < limite:
                cols.remove(col)
        if tuple(self.tv_prazos.cget("displaycolumns")) != tuple(cols):
            self.tv_prazos.configure(displaycolumns=cols)
        fixas = sum(self.LARG_PRAZO.get(c, 0) for c in cols)
        livres = [c for c in cols if c not in self.LARG_PRAZO]
        sobra = max(90 * len(livres), largura - fixas - 4)
        for c in cols:
            largura_coluna = self.LARG_PRAZO.get(c) or sobra // len(livres)
            if self.tv_prazos.column(c, 'width') != largura_coluna or self.tv_prazos.column(c, 'stretch'):
                self.tv_prazos.column(c, width=largura_coluna, stretch=False)

    def _mostrar_prazos(self):
        tv = self.tv_prazos
        tv.delete(*tv.get_children())
        agora = datetime.now()
        self._prazos = {}
        for x in self.painel.prazos:
            rest = (x.quando - agora).total_seconds()
            faixa = D.faixa_prazo(rest)
            fmt = "%d/%m" if x.quando.year == agora.year else "%d/%m/%Y"
            quando = x.quando.strftime(fmt + (" %H:%M" if x.hora_informada else ""))
            tipo = x.tipo + (f" · {x.descricao}" if x.tipo == D.TIPOS_PRAZO["validade"] else "")
            iid = tv.insert("", "end", tags=(faixa,), values=(
                quando, tipo, x.numero, " ".join((x.objeto or "").split()), x.orgao, D.tempo_restante(rest),
                D.NOME_FAIXA[faixa]))
            self._prazos[iid] = x
        futuros = sum(1 for x in self.painel.prazos if x.quando > agora)
        if not self.painel.prazos:
            self.lb_prazos_vazio.configure(text="Nenhum prazo monitorado. Prazos vêm da data de abertura das licitações, "
                                                "do PNCP (cópias do Radar), das validades das cotações e dos prazos "
                                                "cadastrados em “Gerenciar prazos…”.")
        else:
            self.lb_prazos_vazio.configure(text=f"{futuros} prazo(s) a vencer · encerrados aparecem por 3 dias, em "
                                                "vermelho · duplo clique abre a licitação")

    def _abrir_prazo(self):
        sel = self.tv_prazos.selection()
        if sel and sel[0] in self._prazos:
            self.app.abrir_licitacao(self._prazos[sel[0]].licitacao_id)

    def gerenciar_prazos(self):
        DialogoPrazos(self, ao_alterar=self.atualizar_indicadores)

    # ---------------------------------------------------------------- Radar
    def _montar_radar(self):
        f = caixa(self.corpo, padx=8, pady=6)
        self.box_radar = f
        f.grid(row=4, column=2, sticky="nsew", pady=(8, 0), padx=(4, 0))
        titulo_secao(f, "Radar Licitei", "◎").pack(anchor="w")
        self.radar_linhas = {}
        metricas = tk.Frame(f,bg=BRANCO)
        metricas.pack(fill="x",pady=(6,4))
        for i,(k,tit) in enumerate((("novas","Novas oportunidades"),("compativeis","Compatíveis com seu perfil"),("favoritos","Favoritos abertos"),("encerrando","Encerrando em até 7 dias"))):
            col = i%2
            metricas.columnconfigure(col,weight=1,uniform="radar")
            lin = tk.Frame(metricas,bg="#F5F8FA",padx=5,pady=3)
            lin.grid(row=i//2,column=col,sticky="nsew",padx=(0,2) if col==0 else (2,0),pady=2)
            t = tk.Label(lin,text=tit,bg="#F5F8FA",fg=SUAVE,font=(FONTE,8),anchor="w",justify="left",wraplength=115)
            t.pack(anchor="w")
            v = tk.Label(lin,text="-",bg="#F5F8FA",fg=TEXTO,font=(FONTE,14,"bold"))
            v.pack(anchor="w")
            self.radar_linhas[k]=v
            clicavel((lin,t,v),lambda:self.app.abrir_radar())
        self.lb_radar_sync = tk.Label(f, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left",
                                      wraplength=240)
        self.lb_radar_sync.pack(fill="x")
        self.lb_radar_fontes = tk.Label(f, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left")
        self.lb_radar_fontes.pack(fill="x", pady=(2, 5))
        acoes = tk.Frame(f,bg=BRANCO)
        acoes.pack(fill="x",pady=(2,0))
        ttk.Button(acoes,text="Explorar Radar",style="Verde.TButton",command=lambda:self.app.abrir_radar()).pack(side="left",fill="x",expand=True)
        self.bt_sync=ttk.Button(acoes,text="Sincronizar",style="Mini.TButton",command=lambda:self.sincronizar_radar(manual=True))
        self.bt_sync.pack(side="right",padx=(4,0))
        f.bind("<Configure>", lambda e: [_ajustar_wrap(w, max(150, e.width - 40))
                                         for w in (self.lb_radar_sync, self.lb_radar_fontes)])

    def _mostrar_radar(self):
        r = self.painel.radar or {}
        if not r.get("sincronizado"):
            for k, v in self.radar_linhas.items():
                v.configure(text="—" if k != "favoritos" else str(r.get("favoritos") or 0))
            self.lb_radar_sync.configure(text="Nenhuma sincronização foi realizada ainda. Faça uma busca no Radar para "
                                              "acompanhar oportunidades aqui.", fg=SUAVE)
            self.lb_radar_fontes.configure(text="PNCP: não consultado · Compras.gov.br: não consultado")
            return
        for k in self.radar_linhas:
            val = r.get(k)
            self.radar_linhas[k].configure(text="—" if val is None else str(val))
        ult = r["consulta"]
        quando = D._fmt_dt(ult.get("concluida_em"))
        f = ult.get("filtros")
        onde = (f.municipio or "") + ("/" if f and f.municipio and f.uf else "") + ((f.uf or "") if f else "")
        txt = f"Última sincronização: {quando}" + (f" · {onde}" if onde else " · Brasil")
        if ult.get("status") != "concluida":
            txt += f" ({ult.get('status')})"
        if not r.get("avaliadas"):
            txt += "\nCompatibilidade: analise os editais com IA no Radar para avaliar o perfil."
        if "radar" in self._ocupado:
            txt = "Sincronizando com PNCP e Compras.gov.br…\n" + txt
        self.lb_radar_sync.configure(text=txt, fg=ALERTA if ult.get("status") != "concluida" else SUAVE)
        simb = {"ok": "● conectado", "falha": "● falha na última consulta", "não consultada": "○ não consultado"}
        self.lb_radar_fontes.configure(text="\n".join(f"{n}: {simb.get(s, s)}" for n, s in r.get("fontes", {}).items()),
                                       fg=CRITICO if "falha" in r.get("fontes", {}).values() else VERDE_ESC)

    def sincronizar_radar(self, manual=False):
        """Refaz a última consulta do Radar (mesmos filtros) em segundo plano. Nunca em paralelo com outra."""
        import radar_api as R
        import radar_dados as RD
        intervalo = D.inteiro("int_radar")
        if not manual:
            self.agendar("radar", intervalo * 1000, self.sincronizar_radar)
            if not D.ligado("radar_sincronizar"):
                return
        if self._offline():
            if manual:
                import conectividade_ui as CU
                CU.DialogoSemInternet.abrir(self, ao_tentar=lambda: self.sincronizar_radar(manual=True))
            return
        ult = RD.ultima_consulta()
        if not ult:
            if manual:
                E.info(self, "Ainda não há consulta no Radar. Abra o Radar Licitei e faça a primeira busca; a partir "
                             "dela o painel passa a sincronizar com os mesmos filtros.", "Radar Licitei")
            return
        filtros = ult["filtros"]
        if not manual:
            fim = D._dt(ult.get("concluida_em"))
            if fim and (datetime.now() - fim).total_seconds() < intervalo:
                return  # dados recentes: nenhuma consulta repetida
            if not filtros.uf:
                return  # consultas nacionais só manualmente (milhares de registros)
        radar_ui = getattr(self.app, "radar", None)
        if radar_ui is not None and getattr(radar_ui.busca, "tarefa", None) is not None and radar_ui.busca.tarefa.ativa:
            return  # o Radar já está consultando
        cfg = RD.configuracao()

        def trabalho(cancelar, prog):
            res = R.buscar(filtros, R.ClienteHTTP(cancelar, cfg.timeout), cfg)
            if not cancelar.is_set():
                # gravação em segundo plano (conexão própria desta thread), como faz a busca do Radar: antes
                # milhares de licitações eram gravadas na thread da interface e as telas paravam de responder
                RD.salvar_resultados(res.registros)
                RD.registrar_logs(res.logs)
                RD.registrar_consulta(filtros, res)
            return res

        def ok(res):
            if tarefa.cancelar.is_set():
                return                        # o usuário buscou pelo Radar: o resultado dele vale
            RD.fim_sincronizacao_painel()
            self.atualizar_indicadores()

        def falha(exc):
            if tarefa.cancelar.is_set():
                return                        # cancelada pela busca manual: não é falha
            RD.fim_sincronizacao_painel()
            self._registrar_falha("radar", str(exc))
            self.atualizar_indicadores()

        tarefa = self._tarefa("radar", trabalho, ok, falha)
        if tarefa:
            RD.registrar_sincronizacao_painel(tarefa)
            if self.painel:
                self._mostrar_radar()

    # ---------------------------------------------------------------- licitações recentes
    COLS_REC = (("edital", "Edital", 120, "w"), ("objeto", "Objeto", 200, "w"), ("orgao", "Órgão", 170, "w"),
                ("municipio", "Município/UF", 120, "w"), ("valor", "Valor selecionado", 128, "e"),
                ("custo", "Custo estimado", 120, "e"), ("margem", "Margem proj.", 104, "e"),
                ("prazo", "Próximo prazo", 110, "center"), ("etapa", "Etapa", 140, "center"),
                ("acoes", "Ações", 60, "center"))

    def _montar_ranking(self):
        painel = caixa(self.corpo, padx=12, pady=10)
        painel.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        titulo_secao(painel, "Panorama de oportunidades").pack(anchor="w")
        filtros = tk.Frame(painel, bg=BRANCO)
        filtros.pack(fill="x", pady=(6, 4))
        self.fonte_ranking = tk.StringVar(self, value="radar")
        for valor, nome in (("radar", "Última busca do Radar"), ("carteira", "Carteira local")):
            ttk.Radiobutton(filtros, text=nome, value=valor, variable=self.fonte_ranking,
                            command=self._mostrar_ranking).pack(side="left", padx=(0, 12))
        self.lb_recorte = tk.Label(painel, bg=BRANCO, fg=SUAVE, justify="left", anchor="w")
        self.lb_recorte.pack(fill="x")
        self.lb_recorte.bind("<Configure>", lambda e: _ajustar_wrap(self.lb_recorte, max(120, e.width)))
        self.grade_ranking = tk.Frame(painel, bg=BRANCO)
        self.grade_ranking.pack(fill="x", pady=(7, 0))
        self.quadros_ranking = []
        for titulo, icone in (("Top 10 por estado", "radar"), ("Top 10 por categoria · modalidade", "licitacoes")):
            quadro = caixa(self.grade_ranking, padx=10, pady=7)
            titulo_secao(quadro, titulo, icone).pack(anchor="w")
            lista = tk.Frame(quadro, bg=BRANCO)
            lista.pack(fill="x", pady=(3, 0))
            self.quadros_ranking.append((quadro, lista))
        self.lb_sistema = tk.Label(painel, bg=BRANCO, fg=SUAVE, justify="left", anchor="w")
        self.lb_sistema.pack(fill="x", pady=(8, 0))
        self.lb_sistema.bind("<Configure>", lambda e: _ajustar_wrap(self.lb_sistema, max(120, e.width)))
        self._distribuir_widgets(self.canvas.winfo_width())

    def _distribuir_widgets(self, largura):
        compacto = largura < 780
        colunas = 2 if compacto else 4
        largura_card = max(120, (largura - 44) // colunas)
        for card in self.cards.values():
            _ajustar_wrap(card["titulo"], largura_card - 56)
            _ajustar_wrap(card["sub"], largura_card - 28)
        if getattr(self, "_widgets_compactos", None) == compacto:
            return
        self._widgets_compactos = compacto
        for coluna in range(4):
            self.faixa_cards.columnconfigure(coluna, weight=int(coluna < colunas),
                                             uniform="card" if coluna < colunas else "")
        for i, card in enumerate(self.cards.values()):
            card["frame"].grid_configure(row=i // colunas, column=i % colunas)
        for i, quadro in enumerate((self.box_etapas, self.box_prazos, self.box_radar)):
            quadro.grid_configure(row=4 + i if compacto else 4, column=0 if compacto else i,
                                  columnspan=3 if compacto else 1, padx=0 if compacto else 4)
        if not D.ligado("mostrar_etapas"):
            self.box_etapas.grid_remove()
        for i, (quadro, _) in enumerate(self.quadros_ranking):
            ativo = i == 0 or not compacto
            self.grade_ranking.columnconfigure(i, weight=int(ativo), uniform="ranking" if ativo else "")
            quadro.grid(row=i if compacto else 0, column=0 if compacto else i, sticky="nsew", padx=4, pady=3)

    def _mostrar_ranking(self):
        if self.painel is None:
            return
        if self.fonte_ranking.get() == "carteira":
            regs = [d["lic"] for d in self.painel.licitacoes]
            recorte = "Licitações copiadas para o sistema"
        else:
            radar = self.painel.radar
            regs = radar.get("registros_consulta", [])
            consulta = radar.get("consulta") or {}
            recorte = "Resultado da última busca" if consulta else "Nenhuma busca no Radar disponível"
            data = D._dt(consulta.get("concluida_em"))
            if data:
                recorte += f" de {data:%d/%m às %H:%M}"
            if consulta.get("status") in ("incompleta", "cancelada"):
                recorte += " · resultado parcial"
        self.lb_recorte.configure(text=f"{recorte} · {len(regs)} registro(s)")
        for campo, (_, lista) in zip(("uf", "modalidade"), self.quadros_ranking):
            for widget in lista.winfo_children():
                widget.destroy()
            ranking = D.ranking_licitacoes(regs, campo)
            if not ranking:
                tk.Label(lista, text="Sem registros para exibir", bg=BRANCO, fg=SUAVE).pack(anchor="w")
                continue
            maximo = ranking[0][1]
            for nome, total in ranking:
                linha = tk.Frame(lista, bg=BRANCO)
                linha.pack(fill="x", pady=2)
                rotulo = tk.Label(linha, text=nome, bg=BRANCO, fg=TEXTO, anchor="w", justify="left", font=(FONTE, 9))
                rotulo.pack(side="left", fill="x", expand=True)
                linha.bind("<Configure>", lambda e, r=rotulo: _ajustar_wrap(r, max(100, e.width - 110)))
                tk.Label(linha, text=str(total), bg=BRANCO, fg=TEXTO, width=5, anchor="e",
                         font=(FONTE, 9, "bold")).pack(side="right")
                barra = tk.Canvas(linha, width=55, height=5, bg=BORDA, highlightthickness=0)
                barra.pack(side="right", padx=(4, 0))
                barra.create_rectangle(0, 0, round(55 * total / maximo), 5, fill=VERDE, width=0)

    def _montar_recentes(self):
        f = caixa(self.corpo, padx=8, pady=6)
        f.grid(row=7, column=0, columnspan=3, sticky="nsew", pady=(8, 0))
        cab = tk.Frame(f, bg=BRANCO)
        cab.pack(fill="x")
        titulo_secao(cab, "Minhas licitações recentes", "≋").pack(side="left")
        ttk.Button(cab, text="Ver todas", style="Mini.TButton", command=lambda: self.app.abrir_licitacoes()).pack(side="right")
        q = tk.Frame(f, bg=BRANCO)
        q.pack(fill="both", expand=True, pady=(4, 0))
        self.tv_rec = ttk.Treeview(q, columns=[c[0] for c in self.COLS_REC], show="headings", height=6,
                                   style="Painel.Treeview", selectmode="browse")
        for k, t, w, a in self.COLS_REC:
            self.tv_rec.heading(k, text=t, anchor="w" if a == "w" else "center")
            self.tv_rec.column(k, width=w, minwidth=50, anchor=a, stretch=k in ("objeto", "orgao"))
        self.tv_rec.grid(row=0, column=0, sticky="nsew")
        hs = ttk.Scrollbar(q, orient="horizontal", command=self.tv_rec.xview)
        vs = ttk.Scrollbar(q, orient="vertical", command=self.tv_rec.yview)
        self.tv_rec.configure(xscrollcommand=hs.set, yscrollcommand=vs.set)
        hs.grid(row=1,column=0,sticky="ew")
        vs.grid(row=0,column=1,sticky="ns")
        q.columnconfigure(0, weight=1)
        q.rowconfigure(0, weight=1)
        self.tv_rec.tag_configure("par", background=BRANCO)
        self.tv_rec.tag_configure("impar", background="#F8FAFC")
        self.tv_rec.bind("<Double-1>", lambda e: self._acao_recente("visualizar"))
        self.tv_rec.bind("<Button-1>", self._clique_recente, add="+")
        self.tv_rec.bind("<Button-3>", self._menu_recente)
        self.tv_rec.bind("<Configure>", lambda e: self._colunas_rec(e.width))
        self.lb_rec_vazio = tk.Label(f, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_rec_vazio.pack(fill="x", pady=(6, 0))
        self.menu_rec = tk.Menu(self, tearoff=0)
        for rot, k in (("Visualizar", "visualizar"), ("Editar", "editar"), ("Continuar cotação", "cotacao"),
                       ("Analisar com IA", "ia"), ("Ver documentos", "documentos"),
                       ("Abrir edital original", "edital")):
            self.menu_rec.add_command(label=rot, command=lambda k=k: self._acao_recente(k))

    def _colunas_rec(self, largura):
        cols = [c[0] for c in self.COLS_REC]
        for limite, col in ((1250, "municipio"), (1100, "orgao"), (960, "prazo"), (840, "custo")):
            if largura < limite:
                cols.remove(col)
        if tuple(self.tv_rec.cget("displaycolumns")) != tuple(cols):
            self.tv_rec.configure(displaycolumns=cols)
        larg = {c[0]: c[2] for c in self.COLS_REC}
        fixas = sum(larg[c] for c in cols if c not in ("objeto", "orgao"))
        livres = [c for c in cols if c in ("objeto", "orgao")]
        sobra = max(140 * len(livres), largura - fixas - 4)
        for c in cols:
            largura_coluna = sobra // len(livres) if c in livres else larg[c]
            if self.tv_rec.column(c, 'width') != largura_coluna or self.tv_rec.column(c, 'stretch'):
                self.tv_rec.column(c, width=largura_coluna, stretch=False)

    def _mostrar_recentes(self):
        tv = self.tv_rec
        tv.delete(*tv.get_children())
        self._recentes = {}
        for n, d in enumerate(self.painel.recentes):
            lic, s, rd = d["lic"], d["resumo"], d["radar"] or {}
            muni = lic.get("municipio") or rd.get("municipio") or ""
            uf = lic.get("uf") or rd.get("uf") or ""
            if uf and not muni.endswith(uf):
                muni = f"{muni}/{uf}" if muni else uf
            if s is None:
                valor = custo = margem = INDISPONIVEL
            else:
                valor = fmt_moeda(s.soma_tetos) if s.soma_tetos is not None else "não informado"
                if s.total_itens and s.itens_cotados == s.total_itens:
                    custo = fmt_moeda(s.custo_total)
                elif s.itens_cotados:
                    custo = f"parcial ({s.itens_cotados}/{s.total_itens})"
                else:
                    custo = "sem cotação"
                margem = (f"{num_br(s.margem_efetiva)} %" if d["completo"] and s.margem_efetiva is not None
                          else "incompleta")
            pz = d.get("proximo_prazo")
            iid = str(lic["id"])
            tv.insert("", "end", iid=iid, tags=("par" if n % 2 == 0 else "impar",), values=(
                lic["numero"], " ".join((lic["objeto"] or "").split()), lic["orgao"], muni, valor, custo, margem,
                pz.quando.strftime("%d/%m/%Y") if pz else "—", d["etapa"], "👁  ⋯"))
            self._recentes[iid] = d
        tv.configure(height=min(max(len(self.painel.recentes), 3), 10))
        self.lb_rec_vazio.configure(text="Nenhuma licitação cadastrada ainda." if not self.painel.recentes else
                                    "Duplo clique: visualizar · clique em “Ações” ou botão direito: mais opções")

    def _clique_recente(self, e):
        if self.tv_rec.identify_region(e.x, e.y) != "cell":
            return
        col = self.tv_rec.identify_column(e.x)
        cols = list(self.tv_rec.cget("displaycolumns"))
        if cols == ["#all"]:
            cols = [c[0] for c in self.COLS_REC]
        try:
            nome = cols[int(col[1:]) - 1]
        except (ValueError, IndexError):
            return
        if nome == "acoes":
            linha = self.tv_rec.identify_row(e.y)
            if linha:
                self.tv_rec.selection_set(linha)
                self.menu_rec.tk_popup(e.x_root, e.y_root)

    def _menu_recente(self, e):
        linha = self.tv_rec.identify_row(e.y)
        if linha:
            self.tv_rec.selection_set(linha)
            self.menu_rec.tk_popup(e.x_root, e.y_root)

    def _acao_recente(self, acao):
        sel = self.tv_rec.selection()
        if not sel or sel[0] not in self._recentes:
            return
        d = self._recentes[sel[0]]
        lid, rd = d["lic"]["id"], d["radar"]
        if acao in ("visualizar", "cotacao"):
            self.app.abrir_licitacao(lid)
        elif acao == "editar":
            import licitacoes
            licitacoes.DialogoLicitacao(self.app, lid, ao_salvar=lambda _=None: self.atualizar_indicadores())
        elif acao == "ia":
            if self.app.abrir_licitacao(lid):
                self.app.abrir_analise("diagnostico")
        elif acao == "documentos":
            if not rd:
                E.info(self, "Esta licitação foi cadastrada manualmente: não há documentos oficiais vinculados.\n"
                             "Copie-a do Radar Licitei para ter acesso aos documentos do PNCP.", "Documentos")
                return
            self.app.abrir_radar()
            self.app.radar.mostrar_detalhes(rd["numero_controle"], aba="documentos")
        elif acao == "edital":
            if not rd:
                E.info(self, "Não há edital oficial vinculado a esta licitação antiga.", "Edital original")
                return
            import radar_api as R
            webbrowser.open(rd.get("link_origem") or R.link_portal(rd))

    # ---------------------------------------------------------------- central de alertas
    def _montar_alertas(self):
        f = caixa(self.corpo, padx=8, pady=6)
        self.box_alertas = f
        f.grid(row=8, column=2, sticky="nsew", pady=(6, 0), padx=(6, 0))
        cab = tk.Frame(f, bg=BRANCO)
        cab.pack(fill="x")
        titulo_secao(cab, "Central de alertas", "!", ALERTA).pack(side="left")
        self.lb_qtd_alertas = tk.Label(cab, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9, "bold"))
        self.lb_qtd_alertas.pack(side="right")
        self.lista_alertas = tk.Frame(f, bg=BRANCO)
        self.lista_alertas.pack(fill="both", expand=True, pady=(4, 0))
        rod = tk.Frame(f, bg=BRANCO)
        rod.pack(fill="x", pady=(6, 0))
        ttk.Button(rod, text="Marcar todos como lidos", style="Mini.TButton",
                   command=lambda: (D.marcar_lido(), self._mostrar_alertas())).pack(side="left")
        ttk.Button(rod, text="Todos…", style="Mini.TButton", command=self.ver_alertas).pack(side="right")

    def _mostrar_alertas(self):
        for w in self.lista_alertas.winfo_children():
            w.destroy()
        ativo = D.ligado("alertas_ativos")
        n = D.nao_lidos() if ativo else 0
        self.bt_sino.configure(text=str(n))
        if not ativo:
            tk.Label(self.lista_alertas, text="Alertas desativados nas configurações do painel.", bg=BRANCO, fg=SUAVE,
                     font=(FONTE, 9)).pack(anchor="w")
            self.lb_qtd_alertas.configure(text="")
            return
        alertas = D.listar_alertas()[:5]
        self.lb_qtd_alertas.configure(text=f" {n} " if n else "", bg=CRITICO if n else BRANCO, fg=BRANCO)
        if not alertas:
            tk.Label(self.lista_alertas, text="✓ Nenhum alerta pendente.", bg=BRANCO, fg=VERDE_ESC,
                     font=(FONTE, 10)).pack(anchor="w")
            return
        larg = max(180, self.box_alertas.winfo_width() - 60)
        for a in alertas:
            lin = tk.Frame(self.lista_alertas, bg=BRANCO)
            lin.pack(fill="x", pady=3)
            tk.Frame(lin, bg=CORES_NIVEL.get(a["nivel"], SUAVE), width=4).pack(side="left", fill="y", padx=(0, 8))
            txt = tk.Frame(lin, bg=BRANCO)
            txt.pack(side="left", fill="x", expand=True)
            t = tk.Label(txt, text=a["titulo"], bg=BRANCO, fg=TEXTO, font=(FONTE, 9, "bold"), anchor="w",
                         justify="left", wraplength=larg)
            t.pack(anchor="w")
            msg = a["mensagem"] if len(a["mensagem"]) <= 90 else a["mensagem"][:88].rstrip() + "…"
            m = tk.Label(txt, text=msg, bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w", justify="left",
                         wraplength=larg)
            m.pack(anchor="w")
            ok = tk.Label(lin, text="✓", bg=BRANCO, fg=SUAVE, font=(FONTE, 11, "bold"), cursor="hand2")
            ok.pack(side="right", anchor="n")
            ok.bind("<Button-1>", lambda e, i=a["id"]: (D.marcar_lido(i), self._mostrar_alertas()))
            clicavel((t, m), lambda a=a: self.abrir_alerta(a))

    def abrir_alerta(self, a):
        D.marcar_lido(a["id"])
        self._mostrar_alertas()
        if a.get("licitacao_id"):
            self.app.abrir_licitacao(a["licitacao_id"])
        elif a.get("numero_controle"):
            self.app.abrir_radar()
            self.app.radar.mostrar_detalhes(a["numero_controle"])
        elif a["tipo"] == "ia_indisp":
            self.app.configuracoes()

    def ver_alertas(self):
        DialogoAlertas(self)

    # ---------------------------------------------------------------- insights da IA
    def _montar_insights(self):
        f = caixa(self.corpo, padx=8, pady=6)
        self.box_insights = f
        f.grid(row=8, column=0, columnspan=2, sticky="new", pady=(6, 0), padx=(0, 6))
        cab = tk.Frame(f, bg=BRANCO)
        cab.pack(fill="x")
        titulo_secao(cab, "Insights da IA", "✦").pack(side="left")
        self.bt_insight = ttk.Button(cab, text="✦ Gerar insights", style="Mini.TButton", command=self.gerar_insights)
        self.bt_insight.pack(side="right")
        self.lb_insight = tk.Label(f, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w", justify="left")
        self.lb_insight.pack(fill="x", pady=(4, 0))
        self.lb_insight_rod = tk.Label(f, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w", justify="left")
        self.lb_insight_rod.pack(fill="x", pady=(6, 0))
        f.bind("<Configure>", lambda e: [_ajustar_wrap(w, max(300, e.width - 40))
                                         for w in (self.lb_insight, self.lb_insight_rod)])

    def _mostrar_insights(self):
        ins = D.ultimo_insight()
        if not ins:
            self.lb_insight.configure(text="Nenhum insight gerado. Clique em “Gerar insights” para que a IA comente os "
                                           "indicadores do painel (opcional, sob demanda).", fg=SUAVE)
            self.lb_insight_rod.configure(text="Os indicadores são calculados pelo motor Python; a IA apenas os "
                                               "interpreta. Nenhuma consulta é feita automaticamente.")
            return
        d = ins["dados"]
        linhas = [d.get("resumo", "")]
        for k, tit in (("destaques", "Destaques"), ("acoes_sugeridas", "Acompanhamento sugerido")):
            if d.get(k):
                linhas.append(f"{tit}: " + " · ".join(d[k][:4]))
        if d.get("pontos_de_atencao"):
            linhas.append("Atenção: " + " · ".join(f"{p['descricao']} ({p['nivel']})" for p in d["pontos_de_atencao"][:4]))
        self.lb_insight.configure(text="\n".join(x for x in linhas if x), fg=TEXTO)
        self.lb_insight_rod.configure(text=f"Gerado em {D._fmt_dt(ins['criado_em'])} por {ins['provedor']} · "
                                           "interpretação da IA sobre indicadores do motor Python · decisões "
                                           "comerciais exigem validação humana.")

    def gerar_insights(self):
        if "insights" in self._ocupado or self.painel is None:
            return
        import dashboard_ia
        motivo = dashboard_ia.motivo_indisponivel()
        if motivo:
            D._gravar([D.alerta_ia(motivo)], datetime.now())
            self._mostrar_alertas()
            E.info(self, f"Nenhum provedor de IA está disponível: {motivo}.\n\nConfigure em Configurações › "
                         "Inteligência Artificial. Os indicadores do painel não dependem da IA.", "Insights da IA")
            return
        indicadores = D.indicadores_para_ia(self.painel)
        self.bt_insight.configure(state="disabled", text="Gerando…")

        def ok(res):
            dados, provedor = res
            D.salvar_insight(dados, provedor, indicadores)
            self.bt_insight.configure(state="normal", text="✦ Gerar insights")
            self._mostrar_insights()

        def falha(exc):
            self.bt_insight.configure(state="normal", text="✦ Gerar insights")
            E.erro(self, f"Não foi possível gerar os insights:\n\n{exc}", "Insights da IA")

        self._tarefa("insights", lambda c, p: dashboard_ia.gerar(indicadores), ok, falha)

    # ---------------------------------------------------------------- rodapé
    def _montar_rodape(self):
        f = tk.Frame(self.corpo, bg=FUNDO)
        f.grid(row=10, column=0, columnspan=3, sticky="ew", pady=(10, 4))
        self.lb_rodape = tk.Label(f, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9, "italic"), anchor="w")
        self.lb_rodape.pack(side="left")
        ttk.Button(f, text="↻ Atualizar tudo", style="Mini.TButton", command=self.atualizar_tudo).pack(side="right")
        import creditos
        dev = tk.Label(self.corpo, text=f"{creditos.COPYRIGHT} · {creditos.SITE_CURTO}", bg=FUNDO, fg=SUAVE,
                       font=(FONTE, 8), cursor="hand2")
        dev.grid(row=11, column=0, columnspan=3, pady=(2, 6))
        dev.bind("<Button-1>", lambda e: creditos.abrir_site())

    # ---------------------------------------------------------------- ciclo de atualização
    def aplicar_configuracao(self):
        self._distribuir_faixa()
        if D.ligado("mostrar_etapas"):
            self.box_etapas.grid()
        else:
            self.box_etapas.grid_remove()
        if D.ligado("mostrar_insights"):
            self.box_insights.grid()
            self._mostrar_insights()
        else:
            self.box_insights.grid_remove()
        self._mostrar_clima()
        self._mostrar_dolar()
        self._tique()
        self.atualizar_indicadores()
        # fontes externas: primeira consulta logo após abrir (se o cache estiver vencido)
        for fonte, func, cfg in (("clima", self.atualizar_clima, "int_clima"), ("cambio", self.atualizar_dolar, "int_dolar")):
            c = D.cache(fonte)
            obtido = D._dt(c["obtido_em"])
            idade = (datetime.now() - obtido).total_seconds() if obtido else None
            restante = 300 if idade is None else max(0, D.inteiro(cfg) - idade)
            self.agendar(fonte, 300 if idade is None or restante == 0 else restante * 1000, func)
        self.agendar("agenda", D.inteiro("int_agenda") * 1000, self._ciclo_agenda)
        self.agendar("radar", 5000, self.sincronizar_radar)

    def atualizar_tudo(self):
        self.atualizar_indicadores()
        self.atualizar_clima()
        self.atualizar_dolar()

    def atualizar_indicadores(self):
        """Recalcula os indicadores internos (SQLite + motor Python) e reprograma o próximo ciclo."""
        self.agendar("indicadores", D.inteiro("int_indicadores") * 1000, self._ciclo_indicadores)
        resumo = getattr(self.app, "resumo_de", None)
        self.painel = D.coletar(resumo)
        if D.ligado("alertas_ativos"):
            try:
                D.gerar_alertas(self.painel)
            except Exception:  # noqa: BLE001 - um alerta com defeito nunca derruba o painel
                _registrar_erro("Dashboard/alertas")
        self.atualizar_aviso_configuracao()
        self._mostrar_cards()
        self._desenhar_etapas()
        self._mostrar_prazos()
        self._mostrar_radar()
        self._mostrar_ranking()
        sistema = database.estatisticas()
        self.lb_sistema.configure(text=(
            f"Base local SQLite · {sistema['licitacoes']} licitações · {sistema['itens']} itens · "
            f"{sistema['fornecedores']} fornecedores · esquema {sistema['versao']}"))
        self._mostrar_recentes()
        self._mostrar_alertas()
        self.lb_rodape.configure(text=f"Indicadores atualizados às {self.painel.gerado_em:%H:%M:%S} · Fontes: banco local "
                                      "(SQLite) · Open-Meteo · AwesomeAPI / Banco Central (PTAX) · PNCP e Compras.gov.br")

    def _ciclo_agenda(self):
        """A cada minuto: tempo restante dos prazos e alertas de prazo (sem recalcular as cotações)."""
        self.agendar("agenda", D.inteiro("int_agenda") * 1000, self._ciclo_agenda)
        if self.painel is None:
            return
        try:
            na_tela = self._na_tela()
            if na_tela:
                self._mostrar_prazos()
            if D.ligado("alertas_ativos"):
                D.gerar_alertas(self.painel)   # alertas continuam sendo gerados com o painel escondido
                if na_tela:
                    self._mostrar_alertas()
        except Exception:  # noqa: BLE001 - ciclo em segundo plano: registra no log, sem janela de erro
            _registrar_erro("Dashboard/agenda")

    def configurar(self):
        DialogoConfigDashboard(self, ao_salvar=self.aplicar_configuracao)


# ==========================================================================
# Diálogos
# ==========================================================================

class DialogoAlertas(E.Dialogo):
    def __init__(self, painel: PainelDashboard):
        super().__init__(painel.winfo_toplevel(), "Central de alertas", 900, 520)
        self.painel = painel
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(1, weight=1)
        self.v_lidos = tk.BooleanVar(value=True)
        topo = ttk.Frame(corpo)
        topo.grid(row=0, column=0, sticky="ew")
        ttk.Label(topo, text="Alertas ativos", style="Titulo.TLabel").pack(side="left")
        ttk.Checkbutton(topo, text="Mostrar também os já lidos", variable=self.v_lidos,
                        command=self.recarregar).pack(side="right")
        cols = (("nivel", "Nível", 80, "center"), ("tipo", "Tipo", 170, "w"), ("titulo", "Alerta", 330, "w"),
                ("quando", "Desde", 120, "center"), ("lido", "Lido", 110, "center"))
        quadro, self.tv = E.tabela_com_rolagem(corpo, cols, 14)
        quadro.grid(row=1, column=0, sticky="nsew", pady=8)
        self.tv.tag_configure("critico", foreground=CRITICO)
        self.tv.tag_configure("atencao", foreground="#B45309")
        self.tv.tag_configure("lido", foreground=SUAVE)
        self.tv.bind("<Double-1>", lambda e: self.abrir())
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._detalhe())
        self.lb = ttk.Label(corpo, text="", wraplength=840, justify="left")
        self.lb.grid(row=2, column=0, sticky="ew")
        bt = ttk.Frame(corpo)
        bt.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(bt, text="Abrir registro", style="Accent.TButton", command=self.abrir).pack(side="left")
        ttk.Button(bt, text="Marcar como lido", command=self.marcar).pack(side="left", padx=6)
        ttk.Button(bt, text="Marcar todos como lidos", command=lambda: (D.marcar_lido(), self.recarregar())).pack(side="left")
        ttk.Button(bt, text="Fechar", command=self.destroy).pack(side="right")
        self.recarregar()
        self.mostrar()

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        self.alertas = {str(a["id"]): a for a in D.listar_alertas(incluir_lidos=self.v_lidos.get(), limite=500)}
        nomes = {"critico": "Crítico", "atencao": "Atenção", "info": "Informação"}
        for iid, a in self.alertas.items():
            self.tv.insert("", "end", iid=iid, tags=("lido" if a["lido_em"] else a["nivel"],), values=(
                nomes.get(a["nivel"], a["nivel"]), D.NOME_TIPO.get(a["tipo"], a["tipo"]), a["titulo"],
                D._fmt_dt(a["criado_em"]), D._fmt_dt(a["lido_em"]) if a["lido_em"] else "não"))
        self.painel._mostrar_alertas()

    def _sel(self):
        s = self.tv.selection()
        return self.alertas.get(s[0]) if s else None

    def _detalhe(self):
        a = self._sel()
        self.lb.configure(text=a["mensagem"] if a else "")

    def marcar(self):
        a = self._sel()
        if a:
            D.marcar_lido(a["id"])
            self.recarregar()

    def abrir(self):
        a = self._sel()
        if a:
            self.destroy()
            self.painel.abrir_alerta(a)


class DialogoPrazos(E.Dialogo):
    """Prazos adicionais por licitação: esclarecimentos, impugnações, entrega de documentos, propostas, sessão."""

    def __init__(self, painel, ao_alterar=None):
        super().__init__(painel.winfo_toplevel(), "Prazos monitorados", 940, 560)
        import licitacoes as L
        self.ao_alterar = ao_alterar
        self.lics = {f"{lic['numero']} — {(lic['objeto'] or '')[:60]}": lic["id"] for lic in L.listar()}
        self.nomes = {v: k for k, v in self.lics.items()}
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(1, weight=1)
        ttk.Label(corpo, text="Prazos cadastrados (somam-se aos prazos automáticos: abertura, PNCP e validade das "
                              "cotações)", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        cols = (("lic", "Licitação", 300, "w"), ("tipo", "Tipo", 160, "w"), ("quando", "Data/hora", 130, "center"),
                ("desc", "Descrição", 200, "w"), ("ok", "Concluído", 80, "center"))
        quadro, self.tv = E.tabela_com_rolagem(corpo, cols, 10)
        quadro.grid(row=1, column=0, sticky="nsew", pady=8)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._carregar())
        form = ttk.LabelFrame(corpo, text="Prazo", padding=10)
        form.grid(row=2, column=0, sticky="ew")
        self.v = {k: tk.StringVar() for k in ("lic", "tipo", "data", "hora", "desc")}
        self.v_ok = tk.BooleanVar()
        ttk.Label(form, text="Licitação").grid(row=0, column=0, sticky="w")
        ttk.Combobox(form, textvariable=self.v["lic"], values=list(self.lics), state="readonly", width=60).grid(
            row=0, column=1, columnspan=3, sticky="w", padx=6)
        ttk.Label(form, text="Tipo").grid(row=1, column=0, sticky="w", pady=4)
        tipos = [t for k, t in D.TIPOS_PRAZO.items() if k != "validade"]
        ttk.Combobox(form, textvariable=self.v["tipo"], values=tipos, state="readonly", width=24).grid(
            row=1, column=1, sticky="w", padx=6)
        ttk.Label(form, text="Data (dd/mm/aaaa)").grid(row=1, column=2, sticky="e")
        ttk.Entry(form, textvariable=self.v["data"], width=12).grid(row=1, column=3, sticky="w", padx=6)
        ttk.Label(form, text="Hora (hh:mm)").grid(row=1, column=4, sticky="e")
        ttk.Entry(form, textvariable=self.v["hora"], width=7).grid(row=1, column=5, sticky="w", padx=6)
        ttk.Label(form, text="Descrição").grid(row=2, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.v["desc"], width=62).grid(row=2, column=1, columnspan=3, sticky="w", padx=6)
        ttk.Checkbutton(form, text="Concluído", variable=self.v_ok).grid(row=2, column=4, columnspan=2, sticky="w")
        bt = ttk.Frame(corpo)
        bt.grid(row=3, column=0, sticky="ew", pady=(4, 0))
        ttk.Button(bt, text="Novo", command=self.novo).pack(side="left")
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="left", padx=6)
        ttk.Button(bt, text="Excluir", style="Perigo.TButton", command=self.excluir).pack(side="left")
        ttk.Button(bt, text="Fechar", command=self.destroy).pack(side="right")
        self.atual = None
        self.recarregar()
        self.novo()
        self.mostrar()

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        self.prazos = {}
        for x in D.listar_prazos_cadastrados():
            self.prazos[str(x["id"])] = x
            dt = D._dt(x["data_hora"])
            self.tv.insert("", "end", iid=str(x["id"]), values=(
                self.nomes.get(x["licitacao_id"], x["licitacao_id"]), D.TIPOS_PRAZO.get(x["tipo"], x["tipo"]),
                dt.strftime("%d/%m/%Y %H:%M") if dt else x["data_hora"], x["descricao"], "sim" if x["concluido"] else ""))

    def novo(self):
        self.atual = None
        for k in ("data", "hora", "desc"):
            self.v[k].set("")
        self.v["tipo"].set(D.TIPOS_PRAZO["esclarecimento"])
        self.v_ok.set(False)
        lid = getattr(self.master, "lic_id", None)
        if lid in self.nomes:
            self.v["lic"].set(self.nomes[lid])

    def _carregar(self):
        s = self.tv.selection()
        if not s:
            return
        x = self.prazos[s[0]]
        self.atual = x["id"]
        self.v["lic"].set(self.nomes.get(x["licitacao_id"], ""))
        self.v["tipo"].set(D.TIPOS_PRAZO.get(x["tipo"], ""))
        dt = D._dt(x["data_hora"])
        self.v["data"].set(dt.strftime("%d/%m/%Y") if dt else "")
        self.v["hora"].set(dt.strftime("%H:%M") if dt else "")
        self.v["desc"].set(x["descricao"])
        self.v_ok.set(bool(x["concluido"]))

    def salvar(self):
        erros = []
        lid = self.lics.get(self.v["lic"].get())
        if not lid:
            erros.append("Escolha a licitação.")
        tipo = next((k for k, t in D.TIPOS_PRAZO.items() if t == self.v["tipo"].get()), None)
        if not tipo:
            erros.append("Escolha o tipo de prazo.")
        try:
            data = datetime.strptime(self.v["data"].get().strip(), "%d/%m/%Y")
            hora = self.v["hora"].get().strip() or "23:59"
            quando = datetime.strptime(f"{data:%Y-%m-%d} {hora}", "%Y-%m-%d %H:%M")
        except ValueError:
            erros.append("Informe a data (dd/mm/aaaa) e a hora (hh:mm).")
            quando = None
        if erros:
            E.erro(self, "\n".join(erros))
            return
        D.salvar_prazo({"id": self.atual, "licitacao_id": lid, "tipo": tipo, "data_hora": quando,
                        "descricao": self.v["desc"].get(), "concluido": self.v_ok.get()})
        self.recarregar()
        self.novo()
        if self.ao_alterar:
            self.ao_alterar()

    def excluir(self):
        if self.atual and E.confirmar(self, "Excluir prazo", "Excluir o prazo selecionado?"):
            D.excluir_prazo(self.atual)
            self.recarregar()
            self.novo()
            if self.ao_alterar:
                self.ao_alterar()


class DialogoConfigDashboard(E.Dialogo):
    INTERVALOS = (("int_relogio", "Relógio (segundos)", 1), ("int_indicadores", "Indicadores internos (minutos)", 60),
                  ("int_agenda", "Agenda de prazos (minutos)", 60), ("int_dolar", "Dólar (minutos)", 60),
                  ("int_clima", "Clima (minutos)", 60), ("int_radar", "Radar Licitei (minutos)", 60))

    def __init__(self, painel, ao_salvar=None):
        super().__init__(painel.winfo_toplevel(), "Configurações do Dashboard", 800, 700)
        self.ao_salvar = ao_salvar
        bt = ttk.Frame(self, padding=(16, 8, 16, 14))
        bt.pack(side="bottom", fill="x")
        ttk.Button(bt, text="Restaurar padrões", command=self.restaurar).pack(side="left")
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        corpo = q.interior
        corpo.columnconfigure(1, weight=1)
        lin = 0
        exib = ttk.LabelFrame(corpo, text="Exibição", padding=10)
        exib.grid(row=lin, column=0, columnspan=2, sticky="ew")
        self.chk = {}
        for i, (k, t) in enumerate((("mostrar_clima", "Clima"), ("mostrar_relogio", "Relógio"),
                                    ("mostrar_dolar", "Dólar"), ("mostrar_etapas", "Gráfico de etapas"),
                                    ("mostrar_insights", "Insights da IA"), ("alertas_ativos", "Central de alertas"),
                                    ("radar_sincronizar", "Sincronizar o Radar automaticamente"))):
            self.chk[k] = tk.BooleanVar(value=D.ligado(k))
            ttk.Checkbutton(exib, text=t, variable=self.chk[k]).grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 18),
                                                                     pady=2)
        lin += 1
        loc = ttk.LabelFrame(corpo, text="Saudação, local e fuso horário", padding=10)
        loc.grid(row=lin, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.v = {k: tk.StringVar(value=D.obter(k)) for k in ("usuario", "cidade", "uf", "fuso", "fonte_cambio",
                                                              "alerta_dias", "recentes")}
        ttk.Label(loc, text="Nome na saudação").grid(row=0, column=0, sticky="w")
        ttk.Entry(loc, textvariable=self.v["usuario"], width=24).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Label(loc, text="(vazio = usuário do Windows)", style="Suave.TLabel").grid(row=0, column=2, columnspan=3,
                                                                                         sticky="w")
        ttk.Label(loc, text="Cidade").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(loc, textvariable=self.v["cidade"], width=24).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(loc, text="UF").grid(row=1, column=2, sticky="e")
        ttk.Combobox(loc, textvariable=self.v["uf"], values=[""] + sorted(A.UF_NOME), width=5, state="readonly").grid(
            row=1, column=3, sticky="w", padx=6)
        ttk.Label(loc, text="(vazio = endereço da empresa; sem endereço: Cuiabá/MT)", style="Suave.TLabel").grid(
            row=2, column=1, columnspan=4, sticky="w")
        ttk.Label(loc, text="Fuso horário").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(loc, textvariable=self.v["fuso"], values=A.FUSOS_BR, width=24).grid(row=3, column=1, sticky="w",
                                                                                          padx=6)
        lin += 1
        fon = ttk.LabelFrame(corpo, text="Fontes de dados", padding=10)
        fon.grid(row=lin, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Label(fon, text="Dólar").grid(row=0, column=0, sticky="w")
        self.fontes = {"AwesomeAPI — comercial de mercado (alternativa: PTAX)": "awesomeapi",
                       "Banco Central — PTAX oficial (alternativa: AwesomeAPI)": "ptax"}
        self.v_fonte = tk.StringVar(value=next((k for k, v in self.fontes.items() if v == D.obter("fonte_cambio")),
                                               list(self.fontes)[0]))
        ttk.Combobox(fon, textvariable=self.v_fonte, values=list(self.fontes), state="readonly", width=52).grid(
            row=0, column=1, sticky="w", padx=6)
        ttk.Label(fon, text="Chave AwesomeAPI (opcional)").grid(row=1, column=0, sticky="w", pady=4)
        import segredos
        self.v_chave = tk.StringVar()
        ttk.Entry(fon, textvariable=self.v_chave, width=36, show="•").grid(row=1, column=1, sticky="w", padx=6)
        atual = segredos.obter("awesomeapi")
        ttk.Label(fon, text=("Salva: " + segredos.mascarar(atual)) if atual else
                  "Sem chave: limite gratuito reduzido. A chave fica protegida pelo Windows (DPAPI).",
                  style="Suave.TLabel", wraplength=460).grid(row=2, column=1, sticky="w", padx=6)
        ttk.Label(fon, text="Clima: Open-Meteo (gratuito, sem chave). Radar: PNCP e Compras.gov.br.",
                  style="Suave.TLabel").grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        lin += 1
        inte = ttk.LabelFrame(corpo, text="Intervalos de atualização e alertas", padding=10)
        inte.grid(row=lin, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.vi = {}
        for i, (k, t, div) in enumerate(self.INTERVALOS):
            self.vi[k] = tk.StringVar(value=str(D.inteiro(k) // div))
            ttk.Label(inte, text=t).grid(row=i // 2, column=(i % 2) * 2, sticky="w", pady=2)
            ttk.Entry(inte, textvariable=self.vi[k], width=7).grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w",
                                                                   padx=(6, 24))
        ttk.Label(inte, text="Alertar prazos com até (dias)").grid(row=3, column=0, sticky="w", pady=2)
        ttk.Entry(inte, textvariable=self.v["alerta_dias"], width=7).grid(row=3, column=1, sticky="w", padx=(6, 24))
        ttk.Label(inte, text="Licitações recentes (linhas)").grid(row=3, column=2, sticky="w")
        ttk.Entry(inte, textvariable=self.v["recentes"], width=7).grid(row=3, column=3, sticky="w", padx=6)
        self.mostrar()

    def salvar(self):
        erros, valores = [], {}
        for k, t, div in self.INTERVALOS:
            try:
                n = int(self.vi[k].get().strip()) * div
            except ValueError:
                erros.append(f"{t}: informe um número inteiro.")
                continue
            lo, hi = D.LIMITES_INTERVALO[k]
            if not lo <= n <= hi:
                erros.append(f"{t}: entre {lo // div} e {hi // div}.")
            valores[k] = n
        for k, (lo, hi) in (("alerta_dias", (1, 30)), ("recentes", (3, 30))):
            try:
                n = int(self.v[k].get().strip())
                if not lo <= n <= hi:
                    raise ValueError
                valores[k] = n
            except ValueError:
                erros.append(f"{'Dias de alerta' if k == 'alerta_dias' else 'Licitações recentes'}: de {lo} a {hi}.")
        fuso = self.v["fuso"].get().strip() or A.FUSO_PADRAO
        if A.fuso(fuso)[0] is None:
            erros.append("Fuso horário desconhecido (use o formato America/Cuiaba).")
        if self.v["uf"].get() and not self.v["cidade"].get().strip():
            erros.append("Informe a cidade junto com a UF.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        for k, var in self.chk.items():
            D.salvar(k, "1" if var.get() else "0")
        for k, n in valores.items():
            D.salvar(k, n)
        D.salvar("usuario", self.v["usuario"].get().strip())
        D.salvar("cidade", self.v["cidade"].get().strip())
        D.salvar("uf", self.v["uf"].get().strip())
        D.salvar("fuso", fuso)
        D.salvar("fonte_cambio", self.fontes[self.v_fonte.get()])
        if self.v_chave.get().strip():
            import segredos
            segredos.salvar("awesomeapi", self.v_chave.get().strip())
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()

    def restaurar(self):
        if E.confirmar(self, "Restaurar padrões", "Voltar todas as configurações do Dashboard aos valores padrão?\n"
                                                  "(A chave da AwesomeAPI, se houver, é mantida.)"):
            D.restaurar_padroes()
            self.destroy()
            if self.ao_salvar:
                self.ao_salvar()
