"""Interface da Central de Conectividade (v3.4): alerta "Sem acesso à internet", indicador do rodapé, Central,
histórico e configurações. Toda verificação de rede roda em segundo plano (thread + fila + after); a thread do Tk
nunca espera a rede.
"""
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk

import conectividade as C
import conectividade_dados as CD
import database
import estilo as E

AZUL = "#102B49"
VERDE = "#16A34A"
AMARELO = "#C99A06"
VERMELHO = "#DC2626"
CINZA = "#94A3B8"
BRANCO = E.BRANCO
SUAVE = E.TEXTO_SUAVE

COR_ESTADO = {
    C.ONLINE: VERDE, C.INSTAVEL: AMARELO, C.OFFLINE: VERMELHO, C.VERIFICANDO: CINZA, C.INDETERMINADO: CINZA,
    C.DISPONIVEL: VERDE, C.INDISPONIVEL: VERMELHO, C.TIMEOUT: AMARELO, C.LIMITE_REQUISICOES: AMARELO,
    C.ERRO_AUTENTICACAO: VERMELHO, C.NAO_CONFIGURADO: CINZA,
}
TEXTO_RODAPE = {C.ONLINE: "Internet", C.INSTAVEL: "Instável", C.OFFLINE: "Sem internet",
                C.VERIFICANDO: "Verificando…", C.INDETERMINADO: "Internet não verificada"}


def em_fundo(widget, tarefa, ao_concluir, ao_falhar=None):
    E.em_segundo_plano(widget, tarefa, ao_concluir, ao_falhar or (lambda exc: ao_concluir(None)))


def desenhar_sem_wifi(cv: tk.Canvas, cx, cy, r, cor=VERMELHO):
    """Ícone de Wi-Fi cortado (desenhado, sem imagem externa)."""
    w = max(3, r // 7)
    for k in (1.0, 0.68, 0.36):
        rr = r * k
        cv.create_arc(cx - rr, cy - rr, cx + rr, cy + rr, start=45, extent=90, style="arc", outline=cor, width=w)
    cv.create_oval(cx - w, cy - w * 0.2, cx + w, cy + w * 1.8, fill=cor, outline=cor)
    cv.create_line(cx - r * 0.62, cy + r * 0.12, cx + r * 0.62, cy - r * 0.95, fill=BRANCO, width=w * 2.2)
    cv.create_line(cx - r * 0.62, cy + r * 0.12, cx + r * 0.62, cy - r * 0.95, fill=cor, width=w)


# ==========================================================================
# Alerta "Sem acesso à internet"
# ==========================================================================

class DialogoSemInternet(E.Dialogo):
    """Alerta único (não empilha): Tentar novamente / Consultar cache / Fechar."""

    _aberto = None

    def __init__(self, master, ao_tentar=None, ao_cache=None):
        super().__init__(master, "AtivaLICITEI — Sem acesso à internet", 560, 330)
        self.configure(bg=BRANCO)
        self.ao_tentar, self.ao_cache = ao_tentar, ao_cache
        c = tk.Frame(self, bg=BRANCO, padx=26, pady=18)
        c.pack(fill="both", expand=True)
        cv = tk.Canvas(c, width=110, height=78, bg=BRANCO, highlightthickness=0)
        cv.pack()
        desenhar_sem_wifi(cv, 55, 66, 52)
        tk.Label(c, text="Sem acesso à internet", bg=BRANCO, fg=E.TEXTO, font=(E.FONTE, 18, "bold")).pack(pady=(6, 4))
        tk.Label(c, text="O computador está sem acesso à internet. Verifique sua conexão de rede antes de realizar "
                         "uma nova consulta.", bg=BRANCO, fg=E.TEXTO, font=(E.FONTE, 11), wraplength=500,
                 justify="center").pack()
        tk.Label(c, text="As funcionalidades locais e consultas anteriores armazenadas em cache continuam "
                         "disponíveis.", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA, wraplength=500,
                 justify="center").pack(pady=(6, 0))
        self.lb_status = tk.Label(c, text="", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA)
        self.lb_status.pack(pady=(4, 0))
        bt = tk.Frame(c, bg=BRANCO)
        bt.pack(pady=(12, 0))
        self.bt_fechar = ttk.Button(bt, text="Fechar", command=self.destroy)
        self.bt_fechar.pack(side="left", padx=6)
        self.bt_cache = ttk.Button(bt, text="Consultar cache", command=self._cache)
        self.bt_cache.pack(side="left", padx=6)
        if ao_cache is None:
            self.bt_cache.configure(state="disabled")
        self.bt_tentar = ttk.Button(bt, text="Tentar novamente", style="Accent.TButton", command=self.tentar)
        self.bt_tentar.pack(side="left", padx=6)
        DialogoSemInternet._aberto = self
        self.bind("<Destroy>", self._destruido, add="+")
        self.mostrar()
        self.bt_tentar.focus_set()

    @classmethod
    def abrir(cls, master, ao_tentar=None, ao_cache=None):
        d = cls._aberto
        try:
            if d is not None and d.winfo_exists():
                d.ao_tentar, d.ao_cache = ao_tentar, ao_cache
                d.lift()
                return d
        except tk.TclError:
            pass
        return cls(master, ao_tentar, ao_cache)

    def _destruido(self, e):
        if e.widget is self and DialogoSemInternet._aberto is self:
            DialogoSemInternet._aberto = None

    def _cache(self):
        cb = self.ao_cache
        self.destroy()
        if cb:
            cb()

    def tentar(self):
        """Refaz o diagnóstico em segundo plano; se a internet voltou, fecha e repete a ação original."""
        self.bt_tentar.configure(state="disabled")
        self.lb_status.configure(text="Verificando a conexão…")

        def fim(diag):
            if not self.winfo_exists():
                return
            if diag is not None and not diag.offline:
                cb = self.ao_tentar
                self.destroy()
                if cb:
                    cb()
                return
            self.bt_tentar.configure(state="normal")
            self.lb_status.configure(text="Ainda sem acesso à internet" + (
                f" ({diag.mensagem})." if diag is not None and diag.mensagem else "."))

        em_fundo(self, lambda: C.monitor().diagnosticar(forcar=True), fim)


def verificar_antes(master, acao, ao_cache=None) -> bool:
    """Antes de uma consulta externa: se o último diagnóstico indica OFFLINE, mostra o alerta e devolve False.
    Não acessa a rede (usa o estado do monitor)."""
    if C.permite_rede():
        return True
    DialogoSemInternet.abrir(master, ao_tentar=acao, ao_cache=ao_cache)
    return False


# ==========================================================================
# Indicador do rodapé
# ==========================================================================

class IndicadorRodape(tk.Frame):
    def __init__(self, master, ao_clicar=None):
        super().__init__(master, bg=BRANCO, cursor="hand2")
        self.ponto = tk.Label(self, text="●", bg=BRANCO, fg=CINZA, font=(E.FONTE, 11), cursor="hand2")
        self.ponto.pack(side="left", padx=(14, 4))
        self.texto = tk.Label(self, text=TEXTO_RODAPE[C.INDETERMINADO], bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA,
                              cursor="hand2")
        self.texto.pack(side="left")
        self.ao_clicar = ao_clicar
        self.estado = C.INDETERMINADO
        self._dica = None
        self.detalhe = ""
        for w in (self, self.ponto, self.texto):
            w.bind("<Button-1>", lambda e: self.ao_clicar and self.ao_clicar())
            w.bind("<Enter>", self._mostrar_dica)
            w.bind("<Leave>", self._fechar_dica)

    def atualizar(self, diag: C.Diagnostico):
        self.estado = diag.estado
        cor = COR_ESTADO.get(diag.estado, CINZA)
        self.ponto.configure(fg=cor)
        txt = TEXTO_RODAPE.get(diag.estado, diag.rotulo)
        if diag.estado == C.INSTAVEL and diag.latencia_ms:
            txt += f" · {diag.latencia_ms} ms"
        self.texto.configure(text=txt, fg=cor if diag.estado in (C.OFFLINE, C.INSTAVEL) else SUAVE)
        self.detalhe = diag.resumo() + (f"\nÚltima verificação: {diag.verificado_em}" if diag.verificado_em else "") + \
            "\nClique para abrir a Central de Conectividade."

    def _mostrar_dica(self, _=None):
        self._fechar_dica()
        if not self.detalhe:
            return
        t = self._dica = tk.Toplevel(self)
        t.wm_overrideredirect(True)
        tk.Label(t, text=self.detalhe, bg=AZUL, fg=BRANCO, font=E.F_PEQUENA, padx=8, pady=4, justify="left").pack()
        t.update_idletasks()
        t.wm_geometry(f"+{self.winfo_rootx()}+{self.winfo_rooty() - t.winfo_reqheight() - 4}")

    def _fechar_dica(self, _=None):
        if self._dica is not None:
            self._dica.destroy()
            self._dica = None


class Ligacao:
    """Liga o monitor do processo à janela principal: os avisos chegam da thread do monitor numa fila e são
    aplicados pela thread do Tk com after()."""

    def __init__(self, app, ao_mudar=None, intervalo_ms=500):
        self.app, self.ao_mudar, self.intervalo = app, ao_mudar, intervalo_ms
        self.fila = queue.Queue()
        self.ultimo = None
        self._id = None
        C.monitor().ouvir(self._ouvinte)
        self._ler()

    def _ouvinte(self, diag):
        self.fila.put(diag)

    def _ler(self):
        try:
            if not self.app.winfo_exists():
                return
        except tk.TclError:
            return
        diag = None
        try:
            while True:
                diag = self.fila.get_nowait()
        except queue.Empty:
            pass
        if diag is not None:
            anterior, self.ultimo = self.ultimo, diag
            if self.ao_mudar:
                try:
                    self.ao_mudar(diag, anterior)
                except Exception:  # noqa: BLE001
                    pass
        self._id = self.app.after(self.intervalo, self._ler)

    def desligar(self):
        C.monitor().esquecer(self._ouvinte)
        if self._id is not None:
            try:
                self.app.after_cancel(self._id)
            except tk.TclError:
                pass
            self._id = None


# ==========================================================================
# Central de Conectividade
# ==========================================================================

class CentralConectividade(E.Dialogo):
    _instancia = None

    def __init__(self, master):
        super().__init__(master, "Central de Conectividade", 980, 640)
        self.configure(bg=E.FUNDO)
        self.minsize(820, 520)
        self.cancelar = threading.Event()
        self._img = None
        self._cabecalho()
        rod = tk.Frame(self, bg=E.FUNDO, padx=18, pady=12)
        rod.pack(side="bottom", fill="x")
        self.bt_testar = ttk.Button(rod, text="⟳  Testar conexão", style="Accent.TButton", command=self.testar)
        self.bt_testar.pack(side="left")
        self.bt_servicos = ttk.Button(rod, text="Atualizar serviços", command=self.atualizar_servicos)
        self.bt_servicos.pack(side="left", padx=(8, 0))
        ttk.Button(rod, text="Histórico", command=lambda: DialogoHistorico(self)).pack(side="left", padx=(8, 0))
        ttk.Button(rod, text="Configurações", command=lambda: DialogoConfig(self, self._apos_config)).pack(
            side="left", padx=(8, 0))
        ttk.Button(rod, text="Fechar", command=self.fechar).pack(side="right")
        self.lb_status = tk.Label(rod, text="", bg=E.FUNDO, fg=SUAVE, font=E.F_PEQUENA)
        self.lb_status.pack(side="right", padx=12)
        corpo = tk.Frame(self, bg=E.FUNDO, padx=18, pady=12)
        corpo.pack(fill="both", expand=True)
        self._cartao_geral(corpo)
        tk.Label(corpo, text="Serviços utilizados pelo AtivaLICITEI", bg=E.FUNDO, fg=AZUL, font=E.F_TITULO).pack(
            anchor="w", pady=(14, 6))
        cols = (("servico", "Serviço", 250), ("estado", "Situação", 190), ("latencia", "Latência", 80),
                ("detalhe", "Detalhe", 300), ("verificado", "Verificado", 110))
        fr, self.tv = E.tabela_com_rolagem(corpo, [(c, t, w, "center" if c in ("latencia", "verificado") else "w")
                                                   for c, t, w in cols], alturas=9)
        self.tv.column("detalhe", stretch=True)
        for est, cor in COR_ESTADO.items():
            self.tv.tag_configure(est, foreground=cor)
        fr.pack(fill="both", expand=True)
        tk.Label(corpo, text="O diagnóstico não faz chamadas pagas de IA: para os provedores é usada apenas a listagem "
                             "de modelos (gratuita). Falhas de autenticação, créditos ou limite de uma API não "
                             "significam falta de internet.", bg=E.FUNDO, fg=SUAVE, font=E.F_PEQUENA, wraplength=920,
                 justify="left").pack(anchor="w", pady=(6, 0))
        CentralConectividade._instancia = self
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.bind("<Escape>", lambda e: self.fechar())
        self.mostrar_diagnostico(C.monitor().atual)
        self.mostrar_servicos(C.servicos_salvos())
        self.mostrar()
        if not C.monitor().atual.verificado_ts:
            self.after(100, self.testar)

    @classmethod
    def abrir(cls, master):
        d = cls._instancia
        try:
            if d is not None and d.winfo_exists():
                d.lift()
                return d
        except tk.TclError:
            pass
        return cls(master)

    def _cabecalho(self):
        cab = tk.Frame(self, bg=AZUL, height=56)
        cab.pack(fill="x")
        cab.pack_propagate(False)
        try:
            self._img = tk.PhotoImage(master=self, file=os.path.join(database.ASSETS_DIR, "logo.png"))
            fator = max(1, -(-self._img.height() // 34))
            if fator > 1:
                self._img = self._img.subsample(fator, fator)
            tk.Label(cab, image=self._img, bg=AZUL).pack(side="left", padx=(18, 12))
        except tk.TclError:
            pass
        tk.Label(cab, text="Central de Conectividade", bg=AZUL, fg=BRANCO, font=(E.FONTE, 15, "bold")).pack(
            side="left")
        tk.Label(cab, text="Internet, APIs oficiais, IA e WhatsApp", bg=AZUL, fg="#BFD3E6", font=E.F_PEQUENA).pack(
            side="left", padx=12)

    def _cartao_geral(self, pai):
        card = tk.Frame(pai, bg=BRANCO, highlightthickness=1, highlightbackground=E.BORDA, padx=18, pady=14)
        card.pack(fill="x")
        self.cv = tk.Canvas(card, width=58, height=58, bg=BRANCO, highlightthickness=0)
        self.cv.grid(row=0, column=0, rowspan=3, padx=(0, 16))
        self.lb_estado = tk.Label(card, text="", bg=BRANCO, fg=E.TEXTO, font=(E.FONTE, 18, "bold"))
        self.lb_estado.grid(row=0, column=1, sticky="w")
        self.lb_msg = tk.Label(card, text="", bg=BRANCO, fg=SUAVE, font=E.F_NORMAL, wraplength=520, justify="left")
        self.lb_msg.grid(row=1, column=1, sticky="w")
        self.lb_verif = tk.Label(card, text="", bg=BRANCO, fg=SUAVE, font=E.F_PEQUENA)
        self.lb_verif.grid(row=2, column=1, sticky="w")
        card.columnconfigure(1, weight=1)
        met = tk.Frame(card, bg=BRANCO)
        met.grid(row=0, column=2, rowspan=3, sticky="e")
        self.metricas = {}
        for i, (k, t) in enumerate((("latencia", "Latência"), ("dns", "DNS"), ("https", "HTTPS"),
                                    ("proxy", "Proxy"))):
            f = tk.Frame(met, bg=E.FUNDO, padx=12, pady=8)
            f.grid(row=0, column=i, padx=4)
            tk.Label(f, text=t, bg=E.FUNDO, fg=SUAVE, font=E.F_PEQUENA).pack(anchor="w")
            v = tk.Label(f, text="—", bg=E.FUNDO, fg=AZUL, font=(E.FONTE, 12, "bold"))
            v.pack(anchor="w")
            self.metricas[k] = v

    # ------------------------------------------------------------ apresentação
    def mostrar_diagnostico(self, d: C.Diagnostico):
        cor = COR_ESTADO.get(d.estado, CINZA)
        self.cv.delete("all")
        if d.estado == C.OFFLINE:
            desenhar_sem_wifi(self.cv, 29, 50, 26)
        else:
            self.cv.create_oval(6, 6, 52, 52, fill=cor, outline=cor)
            self.cv.create_text(29, 29, text="✓" if d.estado == C.ONLINE else ("!" if d.estado == C.INSTAVEL else "?"),
                                fill=BRANCO, font=(E.FONTE, 20, "bold"))
        self.lb_estado.configure(text={C.ONLINE: "Online", C.INSTAVEL: "Instável", C.OFFLINE: "Offline",
                                       C.VERIFICANDO: "Verificando…"}.get(d.estado, "Indeterminado"), fg=cor)
        msg = d.mensagem or {C.ONLINE: "A internet está funcionando normalmente.",
                             C.INDETERMINADO: "Ainda não há diagnóstico. Clique em “Testar conexão”."}.get(d.estado, "")
        if d.estado == C.OFFLINE:
            msg = f"{d.mensagem}. As funções locais e o cache continuam disponíveis." if d.mensagem else msg
        self.lb_msg.configure(text=msg)
        self.lb_verif.configure(text=f"Última verificação: {d.verificado_em}" + (
            " (pelo Worker)" if d.origem == "compartilhado" else "") if d.verificado_em else "")
        q = {"boa": "boa", "atencao": "atenção", "alta": "alta"}.get(d.qualidade, "")
        self.metricas["latencia"].configure(text=f"{d.latencia_ms} ms" + (f" ({q})" if q else "")
                                            if d.latencia_ms is not None else "—")
        if d.destinos:
            dns = sum(1 for x in d.destinos if x.dns_ok)
            ok = sum(1 for x in d.destinos if x.https_ok)
            self.metricas["dns"].configure(text=f"{dns}/{len(d.destinos)}")
            self.metricas["https"].configure(text=f"{ok}/{len(d.destinos)}")
        self.metricas["proxy"].configure(text="em uso" if d.proxy else "não")

    def mostrar_servicos(self, lista):
        self.tv.delete(*self.tv.get_children())
        from datetime import datetime
        for s in lista:
            verif = datetime.fromtimestamp(s.verificado_ts).strftime("%d/%m %H:%M:%S") if s.verificado_ts else ""
            self.tv.insert("", "end", iid=s.chave, tags=(s.estado,),
                           values=(s.nome, "● " + s.rotulo, f"{s.latencia_ms} ms" if s.latencia_ms else "—",
                                   s.detalhe, verif))
        if not lista:
            self.tv.insert("", "end", values=("Clique em “Atualizar serviços” para verificar as APIs.", "", "", "", ""))

    # ------------------------------------------------------------ ações
    def _ocupado(self, sim: bool, texto=""):
        estado = "disabled" if sim else "normal"
        self.bt_testar.configure(state=estado)
        self.bt_servicos.configure(state=estado)
        self.lb_status.configure(text=texto)

    def testar(self):
        self._ocupado(True, "Verificando a conexão…")
        self.mostrar_diagnostico(C.Diagnostico(estado=C.VERIFICANDO))

        def fim(d):
            if not self.winfo_exists():
                return
            self._ocupado(False, "")
            self.mostrar_diagnostico(d or C.monitor().atual)

        em_fundo(self, lambda: C.monitor().diagnosticar(forcar=True, cancelar=self.cancelar), fim)

    def atualizar_servicos(self):
        self._ocupado(True, "Verificando os serviços…")

        def fim(lista):
            if not self.winfo_exists():
                return
            self._ocupado(False, "")
            self.mostrar_diagnostico(C.monitor().atual)
            self.mostrar_servicos(lista if lista is not None else C.servicos_salvos())

        em_fundo(self, lambda: C.verificar_servicos(cancelar=self.cancelar), fim)

    def _apos_config(self):
        with C._circuitos_lock:
            C._circuitos.clear()

    def fechar(self):
        self.cancelar.set()
        if CentralConectividade._instancia is self:
            CentralConectividade._instancia = None
        self.destroy()


class DialogoHistorico(E.Dialogo):
    def __init__(self, master):
        super().__init__(master, "Histórico de conectividade", 900, 480)
        c = ttk.Frame(self, padding=14)
        c.pack(fill="both", expand=True)
        cols = (("data", "Data", 130), ("servico", "Serviço", 140), ("estado", "Estado", 130),
                ("latencia", "Latência", 70), ("falha", "Falha", 80), ("rec", "Recuperação", 90),
                ("msg", "Mensagem", 300))
        fr, self.tv = E.tabela_com_rolagem(c, [(k, t, w, "w") for k, t, w in cols], alturas=14)
        self.tv.column("msg", stretch=True)
        for est, cor in COR_ESTADO.items():
            self.tv.tag_configure(est, foreground=cor)
        fr.pack(fill="both", expand=True)
        bar = ttk.Frame(c)
        bar.pack(fill="x", pady=(10, 0))
        ttk.Button(bar, text="Fechar", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Apagar eventos antigos", command=self.limpar).pack(side="left")
        self.lb = ttk.Label(bar, text="")
        self.lb.pack(side="left", padx=10)
        self.carregar()
        self.mostrar()

    def carregar(self):
        self.tv.delete(*self.tv.get_children())
        ev = CD.historico(500)
        for e in ev:
            self.tv.insert("", "end", tags=(e["estado"],), values=(
                e["criado_em"][8:10] + "/" + e["criado_em"][5:7] + "/" + e["criado_em"][:4] + e["criado_em"][10:16],
                e["servico"], C.ROTULOS.get(e["estado"], e["estado"]),
                f"{e['latencia_ms']} ms" if e["latencia_ms"] else "—", e["tipo_falha"],
                "sim" if e["recuperacao"] else "", e["mensagem"]))
        self.lb.configure(text=f"{len(ev)} evento(s) · retenção de {CD.config().retencao_dias} dias")

    def limpar(self):
        n = CD.limpar_antigos()
        self.carregar()
        self.lb.configure(text=f"{n} evento(s) antigo(s) apagado(s).")


class DialogoConfig(E.Dialogo):
    def __init__(self, master, ao_salvar=None):
        super().__init__(master, "Configurações de conectividade", 560, 600)
        self.ao_salvar = ao_salvar
        cfg = CD.config()
        c = ttk.Frame(self, padding=16)
        c.pack(fill="both", expand=True)
        self.vars = {}
        for i, (k, (_, mn, mx, rot)) in enumerate(CD.LIMITES.items()):
            ttk.Label(c, text=f"{rot} ({mn}–{mx})").grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=str(getattr(cfg, k)))
            ttk.Entry(c, textvariable=v, width=10).grid(row=i, column=1, sticky="w", padx=(10, 0))
            self.vars[k] = v
        n = len(CD.LIMITES)
        self.v_mon = tk.BooleanVar(value=cfg.monitorar)
        ttk.Checkbutton(c, text="Monitorar a conexão automaticamente", variable=self.v_mon).grid(
            row=n, column=0, columnspan=2, sticky="w", pady=(8, 4))
        ttk.Label(c, text="Destinos de verificação (HTTPS, um por linha):").grid(row=n + 1, column=0, columnspan=2,
                                                                                 sticky="w", pady=(6, 2))
        self.txt = tk.Text(c, height=4, width=60, font=E.F_NORMAL)
        self.txt.insert("1.0", "\n".join(cfg.destinos))
        self.txt.grid(row=n + 2, column=0, columnspan=2, sticky="ew")
        bar = ttk.Frame(c)
        bar.grid(row=n + 3, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        ttk.Button(bar, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right")
        ttk.Button(bar, text="Cancelar", command=self.destroy).pack(side="right", padx=8)
        ttk.Button(bar, text="Restaurar padrões", command=self.padroes).pack(side="left")
        self.mostrar()

    def padroes(self):
        for k, (p, *_r) in CD.LIMITES.items():
            self.vars[k].set(str(p))
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", "\n".join(CD.DESTINOS_PADRAO))
        self.v_mon.set(True)

    def salvar(self):
        valores = {k: v.get() for k, v in self.vars.items()}
        valores["destinos"] = self.txt.get("1.0", "end")
        valores["monitorar"] = self.v_mon.get()
        erros = CD.salvar_config(valores)
        if erros:
            E.erro(self, "\n".join(erros))
            return
        if self.ao_salvar:
            self.ao_salvar()
        self.destroy()
