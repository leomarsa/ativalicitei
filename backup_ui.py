"""
backup_ui.py - Central de Backup e Restauração (v3.5).

Tela dentro da área principal (como WhatsApp/Automações), aberta por Configurações › Backup e Restauração e
por Arquivo › Backup e Restauração. Toda operação demorada (criar, verificar, restaurar) roda numa thread; o
progresso chega por uma fila lida com after() — a interface nunca congela. O cancelamento só é aceito nas etapas
seguras (antes do ponto sem retorno).
"""

import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

import backup_crypto as BC
import backup_dados as BD
import backup_manager as BM
import backup_restore as BR
import estilo as E
import painel_ui as U
from painel_ui import AZUL, BORDA, BRANCO, CRITICO, FONTE, FUNDO, SUAVE, TEXTO, VERDE

TEAL = E.VERDE_PETROLEO
TEAL_CLARO = "#E6F4F4"
NOME_RETENCAO = {"diario": "reter_diario", "semanal": "reter_semanal", "mensal": "reter_mensal"}
COPIAS = [f"{n} cópias" for n in (1, 2, 3, 4, 5, 7, 10, 14, 15, 20, 30, 60, 90)]


def data_hora(txt) -> str:
    t = (txt or "").strip()
    if len(t) >= 16 and t[4] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]} • {t[11:16]}"
    return t or "—"


def quando_curto(dt) -> str:
    if dt is None:
        return "Desativado"
    from datetime import datetime, timedelta
    hoje = datetime.now().date()
    if dt.date() == hoje:
        dia = "Hoje"
    elif dt.date() == hoje + timedelta(days=1):
        dia = "Amanhã"
    else:
        dia = dt.strftime("%d/%m/%Y")
    return f"{dia} • {dt:%H:%M}"


def _estilos(w):
    U.estilos(w)
    st = ttk.Style(w)
    st.configure("Teal.TButton", background=TEAL, foreground=BRANCO, bordercolor=TEAL, lightcolor=TEAL,
                 darkcolor=TEAL, font=(FONTE, 10, "bold"), padding=(14, 8))
    st.map("Teal.TButton", background=[("active", E.VERDE_PETROLEO_ESCURO), ("disabled", "#9BBFC1")],
           lightcolor=[("active", E.VERDE_PETROLEO_ESCURO)], darkcolor=[("active", E.VERDE_PETROLEO_ESCURO)],
           foreground=[("disabled", BRANCO)])
    st.configure("ContornoTeal.TButton", background=BRANCO, foreground=TEAL, bordercolor=TEAL, lightcolor=BRANCO,
                 darkcolor=BRANCO, font=(FONTE, 10, "bold"), padding=(14, 7))
    st.map("ContornoTeal.TButton", background=[("active", TEAL_CLARO)])
    st.configure("PerigoBk.TButton", background=BRANCO, foreground=CRITICO, bordercolor="#CBD5E1",
                 font=(FONTE, 10, "bold"), padding=(14, 7))
    st.map("PerigoBk.TButton", background=[("active", "#FEF2F2")])
    st.configure("Backup.Treeview", background=BRANCO, fieldbackground=BRANCO, foreground=TEXTO, rowheight=30,
                 bordercolor=BORDA, font=(FONTE, 10))
    st.map("Backup.Treeview", background=[("selected", TEAL)], foreground=[("selected", BRANCO)])
    st.configure("Backup.Treeview.Heading", background=AZUL, foreground=BRANCO, font=(FONTE, 10, "bold"),
                 relief="flat", padding=(6, 7))
    st.map("Backup.Treeview.Heading", background=[("active", "#1E3A5F")])
    st.configure("Backup.Horizontal.TProgressbar", background=TEAL, troughcolor="#E3EAF0", bordercolor=BORDA,
                 lightcolor=TEAL, darkcolor=TEAL, thickness=16)


def icone_banco(cv: tk.Canvas, x, y, r, cor=AZUL):
    w = max(2, r // 8)
    for k in (-0.55, 0.0, 0.55):
        cv.create_arc(x - r, y + k * r - r * .28, x + r, y + k * r + r * .28, start=180, extent=180, style="arc",
                      outline=cor, width=w)
    cv.create_oval(x - r, y - r * .55 - r * .28, x + r, y - r * .55 + r * .28, outline=cor, width=w)
    cv.create_line(x - r, y - r * .55, x - r, y + r * .55, fill=cor, width=w)
    cv.create_line(x + r, y - r * .55, x + r, y + r * .55, fill=cor, width=w)


def icone_calendario(cv: tk.Canvas, x, y, r, cor=TEAL):
    w = max(2, r // 8)
    cv.create_rectangle(x - r, y - r * .8, x + r, y + r, outline=cor, width=w)
    cv.create_line(x - r, y - r * .3, x + r, y - r * .3, fill=cor, width=w)
    cv.create_line(x - r * .45, y - r * 1.05, x - r * .45, y - r * .6, fill=cor, width=w)
    cv.create_line(x + r * .45, y - r * 1.05, x + r * .45, y - r * .6, fill=cor, width=w)


# ==========================================================================
# Senha
# ==========================================================================

class DialogoSenha(E.Dialogo):
    """Pede a senha (com confirmação ao criar). self.senha fica None se cancelado. Nada é gravado."""

    def __init__(self, master, titulo="Senha do backup", texto="", confirmar=True):
        super().__init__(master, titulo, 520, 330 if confirmar else 250)
        self.configure(bg=BRANCO)
        self.senha, self.confirmar = None, confirmar
        c = tk.Frame(self, bg=BRANCO, padx=24, pady=18)
        c.pack(fill="both", expand=True)
        tk.Label(c, text=titulo, bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold")).pack(anchor="w")
        tk.Label(c, text=texto or ("Mínimo de 12 caracteres, com letras e números ou símbolos. Guarde-a em local "
                                   "seguro: sem ela o backup não pode ser restaurado."
                                   if confirmar else "Informe a senha usada ao criar o backup."),
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 9), wraplength=460, justify="left").pack(anchor="w", pady=(4, 10))
        self.v1, self.v2 = tk.StringVar(), tk.StringVar()
        tk.Label(c, text="Senha", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold")).pack(anchor="w")
        self.e1 = ttk.Entry(c, textvariable=self.v1, show="•", width=48)
        self.e1.pack(anchor="w", fill="x", pady=(2, 8))
        if confirmar:
            tk.Label(c, text="Confirme a senha", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold")).pack(anchor="w")
            self.e2 = ttk.Entry(c, textvariable=self.v2, show="•", width=48)
            self.e2.pack(anchor="w", fill="x", pady=(2, 4))
        self.lb_erro = tk.Label(c, text="", bg=BRANCO, fg=CRITICO, font=(FONTE, 9), wraplength=460, justify="left")
        self.lb_erro.pack(anchor="w")
        bt = tk.Frame(self, bg=BRANCO, padx=24, pady=12)
        bt.pack(side="bottom", fill="x")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right")
        self.bt_ok = ttk.Button(bt, text="Continuar", style="Teal.TButton", command=self.ok)
        self.bt_ok.pack(side="right", padx=8)
        self.bind("<Return>", lambda e: self.ok())
        _estilos(self)
        self.mostrar()
        self.e1.focus_set()

    def ok(self):
        s = self.v1.get()
        if self.confirmar:
            erros = BC.validar_senha(s)
            if s != self.v2.get():
                erros = ["As senhas não conferem."] + erros
            if erros:
                self.lb_erro.configure(text=" ".join(erros))
                return
        elif not s:
            self.lb_erro.configure(text="Informe a senha.")
            return
        self.senha = s
        self.destroy()


def pedir_senha(master, **kw):
    d = DialogoSenha(master, **kw)
    master.wait_window(d)
    return d.senha


# ==========================================================================
# Execução em segundo plano com progresso
# ==========================================================================

class Execucao:
    """Thread + fila + after(): tarefa(progresso, cancelar) roda fora da thread do Tk."""

    def __init__(self, widget, tarefa, ao_progresso, ao_fim, intervalo=80):
        self.widget, self.ao_progresso, self.ao_fim, self.intervalo = widget, ao_progresso, ao_fim, intervalo
        self.fila, self.cancelar = queue.Queue(), threading.Event()
        self.ativa = True

        fila, cancelar = self.fila, self.cancelar

        # a thread não guarda referência a widgets nem a variáveis do Tk: se ela fosse a última a soltá-los, o Tcl
        # seria finalizado fora da thread principal ("Tcl_AsyncDelete: async handler deleted by the wrong thread")
        def rodar(tarefa=tarefa):
            try:
                r = tarefa(lambda p: fila.put(("p", p)), cancelar)
                fila.put(("ok", r))
            except BaseException as exc:  # noqa: BLE001 - qualquer erro volta para a interface
                fila.put(("erro", exc))
            finally:
                tarefa = None

        self.thread = threading.Thread(target=rodar, daemon=True, name="backup")
        self.thread.start()
        self._id = widget.after(intervalo, self._ler)

    def _ler(self):
        ultimo = None
        try:
            while True:
                tipo, valor = self.fila.get_nowait()
                if tipo == "p":
                    ultimo = valor
                    continue
                if ultimo is not None:
                    self.ao_progresso(ultimo)
                self.ativa = False
                self.ao_fim(tipo == "ok", valor)
                return
        except queue.Empty:
            pass
        if ultimo is not None:
            self.ao_progresso(ultimo)
        try:
            self._id = self.widget.after(self.intervalo, self._ler)
        except tk.TclError:
            pass


class DialogoProgresso(E.Dialogo):
    """Progresso 0–100 %, etapa, arquivo, quantidade, volume, tempo e verificação. Cancelar só nas etapas seguras.
    Fecha sozinho ao terminar e chama ao_fim(ok, resultado)."""

    def __init__(self, master, titulo, tarefa, ao_fim=None):
        super().__init__(master, titulo, 620, 330)
        self.configure(bg=BRANCO)
        _estilos(self)
        self.ao_fim_cb, self.inicio, self.resultado, self.ok = ao_fim, time.monotonic(), None, None
        self.protocol("WM_DELETE_WINDOW", self.cancelar)
        self.unbind("<Escape>")
        c = tk.Frame(self, bg=BRANCO, padx=24, pady=18)
        c.pack(fill="both", expand=True)
        tk.Label(c, text=titulo, bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold")).pack(anchor="w")
        self.lb_etapa = tk.Label(c, text="Iniciando…", bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w")
        self.lb_etapa.pack(fill="x", pady=(8, 6))
        linha = tk.Frame(c, bg=BRANCO)
        linha.pack(fill="x")
        self.var = tk.DoubleVar(value=0)
        self.barra = ttk.Progressbar(linha, variable=self.var, maximum=100, style="Backup.Horizontal.TProgressbar")
        self.barra.pack(side="left", fill="x", expand=True)
        self.lb_pct = tk.Label(linha, text="0 %", width=6, bg=BRANCO, fg=TEAL, font=(FONTE, 11, "bold"))
        self.lb_pct.pack(side="left", padx=(10, 0))
        self.lb_arquivo = tk.Label(c, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_arquivo.pack(fill="x", pady=(8, 0))
        grade = tk.Frame(c, bg=BRANCO)
        grade.pack(fill="x", pady=(8, 0))
        self.vals = {}
        for i, (k, rot) in enumerate((("arquivos", "Arquivos"), ("volume", "Volume"), ("tempo", "Tempo decorrido"),
                                      ("verificacao", "Verificação"))):
            tk.Label(grade, text=rot, bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).grid(row=0, column=i, sticky="w",
                                                                                 padx=(0, 26))
            self.vals[k] = tk.Label(grade, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold"))
            self.vals[k].grid(row=1, column=i, sticky="w", padx=(0, 26))
        bt = tk.Frame(self, bg=BRANCO, padx=24, pady=12)
        bt.pack(side="bottom", fill="x")
        self.bt_cancelar = ttk.Button(bt, text="Cancelar", command=self.cancelar)
        self.bt_cancelar.pack(side="right")
        self.lb_aviso = tk.Label(bt, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9))
        self.lb_aviso.pack(side="left")
        self.mostrar()
        self.execucao = Execucao(self, tarefa, self.progresso, self._fim)
        self._relogio()

    def _relogio(self):
        if not self.winfo_exists():
            return
        s = int(time.monotonic() - self.inicio)
        self.vals["tempo"].configure(text=f"{s // 60:02d}:{s % 60:02d}")
        if self.execucao.ativa:
            self.after(500, self._relogio)

    def progresso(self, p):
        if not self.winfo_exists():
            return
        self.var.set(p.percentual)
        self.lb_pct.configure(text=f"{p.percentual} %")
        self.lb_etapa.configure(text=p.etapa)
        self.lb_arquivo.configure(text=p.arquivo or "")
        if p.arquivos_total:
            self.vals["arquivos"].configure(text=f"{p.arquivos_feitos} de {p.arquivos_total}")
        if p.bytes_total:
            self.vals["volume"].configure(text=f"{BM.formatar_bytes(p.bytes_feitos)} de "
                                               f"{BM.formatar_bytes(p.bytes_total)}")
        self.vals["verificacao"].configure(text=p.verificacao or "pendente")
        if not p.cancelavel and not self.execucao.cancelar.is_set():
            self.bt_cancelar.configure(state="disabled")
            self.lb_aviso.configure(text="Etapa final: aguarde a conclusão (não pode ser interrompida).")

    def cancelar(self):
        if not self.execucao.ativa:
            self.destroy()
            return
        if str(self.bt_cancelar.cget("state")) == "disabled":
            return
        self.execucao.cancelar.set()
        self.bt_cancelar.configure(state="disabled")
        self.lb_aviso.configure(text="Cancelando com segurança…")

    def _fim(self, ok, resultado):
        self.ok, self.resultado = ok, resultado
        cb = self.ao_fim_cb
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        if cb:
            cb(ok, resultado)


def mensagem_erro(exc) -> str:
    if isinstance(exc, BC.Cancelado):
        return "Operação cancelada. Nenhum arquivo parcial foi mantido."
    if isinstance(exc, BC.ErroSenha):
        return "Senha incorreta (ou o arquivo foi adulterado)."
    return str(exc) or type(exc).__name__


# ==========================================================================
# Agendamento (todas as opções)
# ==========================================================================

class DialogoAgendamento(E.Dialogo):
    def __init__(self, master, ao_salvar=None):
        super().__init__(master, "Backup automático — agendamento", 720, 640)
        self.configure(bg=FUNDO)
        _estilos(self)
        self.ao_salvar = ao_salvar
        cfg = BD.config()
        bt = tk.Frame(self, bg=BRANCO, highlightbackground=BORDA, highlightthickness=1, padx=18, pady=10)
        bt.pack(side="bottom", fill="x")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right")
        self.bt_salvar = ttk.Button(bt, text="Salvar", style="Teal.TButton", command=self.salvar)
        self.bt_salvar.pack(side="right", padx=8)
        area = U.AreaRolavel(self, largura_min=600)
        area.pack(fill="both", expand=True)
        corpo = tk.Frame(area.corpo, bg=FUNDO, padx=18, pady=14)
        corpo.pack(fill="both", expand=True)
        self.v = {k: tk.StringVar(value=cfg.get(k, "")) for k in BD.PADROES}
        self.b = {k: tk.BooleanVar(value=cfg.get(k) == "1") for k in
                  ("ativo", "criptografar_agendado", "exportar_credenciais", "ao_encerrar", "antes_atualizar",
                   "notificar_whatsapp", "notificar_copiloto")}

        c1, b1, _ = U.cartao(corpo, "Quando", "relogio", compacto=True)
        c1.pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(b1, text="Ativar backup automático (executado pelo AtivaLICITEI Worker)",
                        variable=self.b["ativo"], style="Branco.TCheckbutton").grid(row=0, column=0, columnspan=4,
                                                                                    sticky="w", pady=(0, 6))
        self.cb_freq = self._combo(b1, 1, "Frequência", [n for _, n in BD.FREQUENCIAS],
                                   dict(BD.FREQUENCIAS).get(cfg["frequencia"], "Diariamente"))
        self.cb_freq.bind("<<ComboboxSelected>>", lambda e: self._dias())
        tk.Label(b1, text="Horário (HH:MM)", bg=BRANCO, fg=TEXTO).grid(row=2, column=0, sticky="w", pady=3)
        self.e_hora = ttk.Entry(b1, textvariable=self.v["horario"], width=8)
        self.e_hora.grid(row=2, column=1, sticky="w")
        self.cb_semana = self._combo(b1, 3, "Dia da semana", list(BD.DIAS_SEMANA),
                                     BD.DIAS_SEMANA[BD.inteiro("dia_semana", 0, 6)])
        tk.Label(b1, text="Dia do mês (1 a 28)", bg=BRANCO, fg=TEXTO).grid(row=4, column=0, sticky="w", pady=3)
        self.sp_mes = ttk.Spinbox(b1, from_=1, to=28, textvariable=self.v["dia_mes"], width=6)
        self.sp_mes.grid(row=4, column=1, sticky="w")
        self.cb_tipo = self._combo(b1, 5, "Tipo", [n for _, n in BD.TIPOS],
                                   BD.NOME_TIPO.get(cfg["tipo_agendado"], "Backup rápido"))
        tk.Label(b1, text="Se o computador estiver desligado no horário, o backup é feito assim que o Worker voltar.",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).grid(row=6, column=0, columnspan=4, sticky="w", pady=(6, 0))

        c2, b2, _ = U.cartao(corpo, "Retenção (cópias mantidas por política)", "camadas", compacto=True)
        c2.pack(fill="x", pady=(0, 10))
        for i, (k, rot) in enumerate((("reter_diario", "Diários"), ("reter_semanal", "Semanais"),
                                      ("reter_mensal", "Mensais"), ("reter_outros", "Preventivos/outros"))):
            tk.Label(b2, text=rot, bg=BRANCO, fg=TEXTO).grid(row=0, column=i, sticky="w", padx=(0, 14))
            ttk.Spinbox(b2, from_=1, to=365, textvariable=self.v[k], width=6).grid(row=1, column=i, sticky="w",
                                                                                     padx=(0, 14))
        tk.Label(b2, text="Backups manuais nunca são apagados automaticamente, e a última cópia íntegra nunca é "
                          "excluída pela retenção.", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), wraplength=600,
                 justify="left").grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))

        c3, b3, _ = U.cartao(corpo, "Proteção", "cadeado", compacto=True)
        c3.pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(b3, text="Proteger os backups automáticos com senha (AES-256-GCM + Argon2id/scrypt)",
                        variable=self.b["criptografar_agendado"], style="Branco.TCheckbutton").pack(anchor="w")
        ttk.Checkbutton(b3, text="Incluir as credenciais de API exportadas (protegidas pela mesma senha)",
                        variable=self.b["exportar_credenciais"], style="Branco.TCheckbutton").pack(anchor="w")
        linha = tk.Frame(b3, bg=BRANCO)
        linha.pack(anchor="w", pady=(6, 0))
        self.lb_senha = tk.Label(linha, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9))
        self.lb_senha.pack(side="left")
        ttk.Button(linha, text="Definir senha…", style="Claro.TButton", command=self.definir_senha).pack(
            side="left", padx=10)
        self._situacao_senha()
        tk.Label(b3, text="A senha fica no cofre criptografado de credenciais deste computador (nunca em texto "
                          "simples).", bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(anchor="w", pady=(4, 0))

        c4, b4, _ = U.cartao(corpo, "Momentos extras e avisos", "sino", compacto=True)
        c4.pack(fill="x", pady=(0, 10))
        for k, rot in (("ao_encerrar", "Fazer backup rápido ao encerrar o programa"),
                       ("antes_atualizar", "Fazer backup antes de atualizar o sistema (instalar.bat)"),
                       ("notificar_whatsapp", "Avisar por WhatsApp (somente destinatários autorizados a receber "
                                              "alertas)"),
                       ("notificar_copiloto", "Mostrar avisos no Copiloto (backup desatualizado ou com falha)")):
            ttk.Checkbutton(b4, text=rot, variable=self.b[k], style="Branco.TCheckbutton").pack(anchor="w")
        linha = tk.Frame(b4, bg=BRANCO)
        linha.pack(anchor="w", pady=(6, 0))
        tk.Label(linha, text="Considerar desatualizado após", bg=BRANCO, fg=TEXTO).pack(side="left")
        ttk.Spinbox(linha, from_=1, to=365, textvariable=self.v["alerta_dias"], width=5).pack(side="left", padx=6)
        tk.Label(linha, text="dias sem backup", bg=BRANCO, fg=TEXTO).pack(side="left")
        tk.Label(b4, text="Antes de cada migração do banco o sistema continua fazendo a cópia automática do banco.",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(anchor="w", pady=(4, 0))
        self.lb_erro = tk.Label(bt, text="", bg=BRANCO, fg=CRITICO, font=(FONTE, 9))
        self.lb_erro.pack(side="left")
        self._dias()
        self.mostrar()

    def _combo(self, pai, linha, rotulo, valores, atual):
        tk.Label(pai, text=rotulo, bg=BRANCO, fg=TEXTO).grid(row=linha, column=0, sticky="w", pady=3, padx=(0, 12))
        cb = ttk.Combobox(pai, values=valores, state="readonly", width=22)
        cb.set(atual)
        cb.grid(row=linha, column=1, sticky="w")
        return cb

    def _freq(self):
        return {n: k for k, n in BD.FREQUENCIAS}.get(self.cb_freq.get(), "diario")

    def _dias(self):
        f = self._freq()
        self.cb_semana.configure(state="readonly" if f == "semanal" else "disabled")
        self.sp_mes.configure(state="normal" if f == "mensal" else "disabled")

    def _situacao_senha(self):
        try:
            import credenciais
            tem = credenciais.existe(BD.SEGREDO_SENHA)
        except Exception:  # noqa: BLE001
            tem = False
        self.lb_senha.configure(text="Senha definida no cofre." if tem else "Nenhuma senha definida.",
                                fg=U.VERDE_ESC if tem else SUAVE)

    def definir_senha(self):
        s = pedir_senha(self, titulo="Senha dos backups automáticos")
        if not s:
            return
        try:
            import segredos
            segredos.salvar(BD.SEGREDO_SENHA, s)
        except Exception as exc:  # noqa: BLE001
            E.erro(self, f"Não foi possível guardar a senha no cofre: {exc}")
            return
        self._situacao_senha()

    def valores(self) -> dict:
        v = {k: var.get().strip() for k, var in self.v.items() if k in (
            "horario", "dia_mes", "reter_diario", "reter_semanal", "reter_mensal", "reter_outros", "alerta_dias")}
        v.update({k: "1" if b.get() else "0" for k, b in self.b.items()})
        v["frequencia"] = self._freq()
        v["dia_semana"] = str(BD.DIAS_SEMANA.index(self.cb_semana.get()))
        v["tipo_agendado"] = {n: k for k, n in BD.TIPOS}.get(self.cb_tipo.get(), "rapido")
        return v

    def salvar(self):
        v = self.valores()
        try:
            v["horario"] = BD.validar_horario(v["horario"])
            for k, (mn, mx) in {"dia_mes": (1, 28), "reter_diario": (1, 365), "reter_semanal": (1, 260),
                                "reter_mensal": (1, 120), "reter_outros": (1, 100), "alerta_dias": (1, 365)}.items():
                n = int(v[k])
                if not mn <= n <= mx:
                    raise ValueError(f"Valor fora do intervalo ({mn} a {mx}).")
        except ValueError as exc:
            self.lb_erro.configure(text=str(exc))
            return
        if v["criptografar_agendado"] == "1" and not BM.senha_agendada_definida():
            self.lb_erro.configure(text="Defina a senha dos backups automáticos protegidos.")
            return
        BD.salvar_varios(v)
        cb = self.ao_salvar
        self.destroy()
        if cb:
            cb()


# ==========================================================================
# Assistente de restauração (12 passos)
# ==========================================================================

PASSOS = ("Selecionar o arquivo", "Senha", "Verificar a integridade", "Informações do backup",
          "Compatibilidade", "Tipo de restauração", "Confirmação", "Backup preventivo",
          "Interromper o Worker", "Restaurar", "Validar o banco", "Reiniciar")


class AssistenteRestauracao(E.Dialogo):
    def __init__(self, master, app=None, caminho=None, reiniciar=None):
        super().__init__(master, "Restaurar backup — AtivaLICITEI", 900, 600)
        self.configure(bg=FUNDO)
        _estilos(self)
        self.app, self.reiniciar_cb = app, reiniciar
        self.caminho, self.senha, self.pacote, self.comp, self.registro = caminho, None, None, None, None
        self.modo = tk.StringVar(value="rapido")
        self.preventivo = tk.BooleanVar(value=True)
        self.importar_cred = tk.BooleanVar(value=False)
        self.ciente = tk.BooleanVar(value=False)
        self.rebaixar = tk.BooleanVar(value=False)
        self.execucao = None
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.unbind("<Escape>")
        lateral = tk.Frame(self, bg=AZUL, width=230)
        lateral.pack(side="left", fill="y")
        lateral.pack_propagate(False)
        tk.Label(lateral, text="Restauração", bg=AZUL, fg=BRANCO, font=(FONTE, 14, "bold")).pack(
            anchor="w", padx=18, pady=(18, 10))
        self.lb_passos = []
        for i, nome in enumerate(PASSOS, 1):
            lb = tk.Label(lateral, text=f"{i:>2}. {nome}", bg=AZUL, fg="#93A4B8", font=(FONTE, 10), anchor="w")
            lb.pack(fill="x", padx=18, pady=2)
            self.lb_passos.append(lb)
        self.rodape = tk.Frame(self, bg=BRANCO, highlightbackground=BORDA, highlightthickness=1, padx=18, pady=10)
        self.rodape.pack(side="bottom", fill="x")
        self.bt_fechar = ttk.Button(self.rodape, text="Fechar", command=self.fechar)
        self.bt_fechar.pack(side="left")
        self.bt_avancar = ttk.Button(self.rodape, text="Avançar", style="Teal.TButton", command=self.avancar)
        self.bt_avancar.pack(side="right")
        self.bt_voltar = ttk.Button(self.rodape, text="Voltar", command=self.voltar)
        self.bt_voltar.pack(side="right", padx=8)
        self.corpo = tk.Frame(self, bg=BRANCO, padx=26, pady=20)
        self.corpo.pack(fill="both", expand=True)
        self.passo = 0
        self.mostrar()
        self.ir(1)

    # ---------------------------------------------------------------- navegação
    def _limpar(self, titulo, sub=""):
        for w in self.corpo.winfo_children():
            w.destroy()
        tk.Label(self.corpo, text=titulo, bg=BRANCO, fg=TEXTO, font=(FONTE, 16, "bold")).pack(anchor="w")
        if sub:
            tk.Label(self.corpo, text=sub, bg=BRANCO, fg=SUAVE, font=(FONTE, 10), wraplength=600,
                     justify="left").pack(anchor="w", pady=(4, 12))

    def _marcar(self, n):
        self.passo = n
        for i, lb in enumerate(self.lb_passos, 1):
            lb.configure(fg=BRANCO if i == n else ("#86EFAC" if i < n else "#93A4B8"),
                         font=(FONTE, 10, "bold" if i == n else "normal"))

    def ir(self, n):
        if n == 2 and not (self.caminho and BC.eh_cifrado(self.caminho)):
            n = 3
        self._marcar(n)
        getattr(self, f"_passo{min(n, 12) if n not in (9, 10, 11) else 8}")()

    def avancar(self):
        acao = getattr(self, f"_validar{self.passo}", None)
        if acao is not None and not acao():
            return
        self.ir(self.passo + 1)

    def voltar(self):
        if self.passo in (2, 3, 4, 5, 6, 7):
            if self.passo in (3, 4, 5) or self.passo == 2:
                self._descartar()
                self.ir(1)
            else:
                self.ir(self.passo - 1)

    def _botoes(self, avancar=True, voltar=True, texto="Avançar", fechar=True):
        self.bt_avancar.configure(state="normal" if avancar else "disabled", text=texto)
        self.bt_voltar.configure(state="normal" if voltar else "disabled")
        self.bt_fechar.configure(state="normal" if fechar else "disabled")

    def _descartar(self):
        if self.pacote is not None:
            BR.descartar(self.pacote)
            self.pacote = None

    def fechar(self):
        if self.execucao is not None and self.execucao.ativa:
            return
        self._descartar()
        self.destroy()

    # ---------------------------------------------------------------- 1. arquivo
    def _passo1(self):
        self._limpar("Selecione o backup", "Escolha um arquivo AtivaLICITEI_Backup_*.zip ou *.zip.aes. Nada é "
                                           "alterado até a confirmação.")
        self.var_arq = tk.StringVar(value=self.caminho or "")
        linha = tk.Frame(self.corpo, bg=BRANCO)
        linha.pack(fill="x")
        ttk.Entry(linha, textvariable=self.var_arq, width=70).pack(side="left", fill="x", expand=True)
        ttk.Button(linha, text="Procurar…", command=self._procurar).pack(side="left", padx=8)
        self.lb_erro = tk.Label(self.corpo, text="", bg=BRANCO, fg=CRITICO, font=(FONTE, 9), wraplength=600,
                                justify="left")
        self.lb_erro.pack(anchor="w", pady=(8, 0))
        self._botoes(voltar=False)

    def _procurar(self):
        p = filedialog.askopenfilename(parent=self, title="Selecionar backup", initialdir=BD.destino(),
                                       filetypes=[("Backups do AtivaLICITEI", "*.zip *.aes"), ("Todos", "*.*")])
        if p:
            self.var_arq.set(p)

    def _validar1(self):
        p = self.var_arq.get().strip()
        if not p or not os.path.isfile(p):
            self.lb_erro.configure(text="Selecione um arquivo de backup existente.")
            return False
        self.caminho, self.senha = p, None
        return True

    # ---------------------------------------------------------------- 2. senha
    def _passo2(self):
        self._limpar("Senha do backup", "Este backup é protegido por AES-256-GCM. Informe a senha usada ao criá-lo.")
        self.var_senha = tk.StringVar()
        e = ttk.Entry(self.corpo, textvariable=self.var_senha, show="•", width=40)
        e.pack(anchor="w")
        e.focus_set()
        self.lb_erro = tk.Label(self.corpo, text="", bg=BRANCO, fg=CRITICO, font=(FONTE, 9))
        self.lb_erro.pack(anchor="w", pady=(8, 0))
        self._botoes()

    def _validar2(self):
        if not self.var_senha.get():
            self.lb_erro.configure(text="Informe a senha.")
            return False
        self.senha = self.var_senha.get()
        return True

    # ---------------------------------------------------------------- 3. verificação
    def _passo3(self):
        self._limpar("Verificando a integridade", "Decifrando (se protegido), conferindo o SHA-256 de cada arquivo e "
                                                  "extraindo para uma pasta temporária segura.")
        self.var_p = tk.DoubleVar(value=0)
        ttk.Progressbar(self.corpo, variable=self.var_p, maximum=100, style="Backup.Horizontal.TProgressbar").pack(
            fill="x")
        self.lb_etapa = tk.Label(self.corpo, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_etapa.pack(fill="x", pady=(6, 0))
        self._botoes(avancar=False, voltar=False, fechar=False)
        caminho, senha = self.caminho, self.senha

        def tarefa(prog, cancelar):
            return BR.preparar(caminho, senha, prog, cancelar)

        def prog(p):
            if self.winfo_exists():
                self.var_p.set(p.percentual)
                self.lb_etapa.configure(text=f"{p.etapa} {p.arquivo or ''}")

        def fim(ok, r):
            if not self.winfo_exists():
                if ok:
                    BR.descartar(r)
                return
            if ok:
                self.pacote = r
                self.ir(4)
                return
            self._limpar("Não foi possível usar este backup", mensagem_erro(r))
            self._botoes(avancar=False)
            if isinstance(r, BC.ErroSenha):
                self.bt_voltar.configure(command=lambda: (self.bt_voltar.configure(command=self.voltar), self.ir(2)))

        self.execucao = Execucao(self, tarefa, prog, fim)

    # ---------------------------------------------------------------- 4. informações
    def _passo4(self):
        info = BR.informacoes(self.pacote)
        self._limpar("Informações do backup", "Backup íntegro: todos os arquivos conferem com o manifesto.")
        g = tk.Frame(self.corpo, bg=BRANCO)
        g.pack(anchor="w")
        linhas = (("Arquivo", info["arquivo"]), ("Tipo", info["tipo"]), ("Criado em", data_hora(
            info["criado_em"].replace("T", " "))), ("Versão do programa", info["versao_app"]),
            ("Versão do banco", info["versao_banco"]), ("Computador", info["computador"]),
            ("Arquivos", info["arquivos"]), ("Volume", BM.formatar_bytes(info["tamanho"])),
            ("Proteção", "AES-256-GCM (senha)" if info["criptografado"] else "Sem criptografia"),
            ("Credenciais exportadas", "Sim" if info["credenciais"] else "Não"))
        for i, (k, v) in enumerate(linhas):
            tk.Label(g, text=k, bg=BRANCO, fg=SUAVE).grid(row=i, column=0, sticky="w", pady=2, padx=(0, 20))
            tk.Label(g, text=str(v), bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold")).grid(row=i, column=1, sticky="w")
        self._botoes()

    # ---------------------------------------------------------------- 5/6. compatibilidade e tipo
    def _passo5(self):
        self._limpar("Compatibilidade", "Conferência da versão do banco e do programa.")
        if self.pacote.manifesto.get("tipo") != "completo":
            self.modo.set("rapido")
        self.comp = BR.compatibilidade(self.pacote.manifesto, self.modo.get())
        rapido = BR.compatibilidade(self.pacote.manifesto, "rapido")
        completo = BR.compatibilidade(self.pacote.manifesto, "completo")
        self._lista("Restauração rápida", rapido)
        self._lista("Restauração completa", completo)
        self._botoes(avancar=not (rapido["bloqueios"] and completo["bloqueios"]))

    def _lista(self, titulo, comp):
        tk.Label(self.corpo, text=titulo, bg=BRANCO, fg=AZUL, font=(FONTE, 11, "bold")).pack(anchor="w",
                                                                                           pady=(8, 2))
        if not comp["bloqueios"] and not comp["avisos"]:
            tk.Label(self.corpo, text="✓ Compatível.", bg=BRANCO, fg=U.VERDE_ESC).pack(anchor="w")
        for b in comp["bloqueios"]:
            tk.Label(self.corpo, text="✕ " + b, bg=BRANCO, fg=CRITICO, wraplength=600, justify="left").pack(anchor="w")
        for a in comp["avisos"]:
            tk.Label(self.corpo, text="! " + a, bg=BRANCO, fg="#92400E", wraplength=600, justify="left").pack(
                anchor="w")

    def _passo6(self):
        self._limpar("Tipo de restauração")
        completo_ok = not BR.compatibilidade(self.pacote.manifesto, "completo")["bloqueios"]
        rapido_ok = not BR.compatibilidade(self.pacote.manifesto, "rapido")["bloqueios"]
        if not rapido_ok and completo_ok:
            self.modo.set("completo")
        for valor, texto, desc, ok in (
                ("rapido", "Restauração rápida", "Somente o banco de dados (licitações, itens, fornecedores, "
                                                 "cotações, despesas, configurações, automações e histórico).",
                 rapido_ok),
                ("completo", "Restauração completa", "Banco de dados e arquivos do programa (código, logotipos, "
                                                     "documentos, relatórios e scripts).", completo_ok)):
            ttk.Radiobutton(self.corpo, text=texto, variable=self.modo, value=valor, style="Branco.TRadiobutton",
                            state="normal" if ok else "disabled").pack(anchor="w", pady=(8, 0))
            tk.Label(self.corpo, text=desc, bg=BRANCO, fg=SUAVE, font=(FONTE, 9), wraplength=600,
                     justify="left").pack(anchor="w", padx=(24, 0))
        if self.pacote.credenciais:
            ttk.Checkbutton(self.corpo, text="Importar as credenciais de API exportadas neste backup",
                            variable=self.importar_cred, style="Branco.TCheckbutton").pack(anchor="w", pady=(14, 0))
        tk.Label(self.corpo, text="Credenciais protegidas só pela DPAPI do Windows funcionam apenas na mesma conta "
                                  "do Windows. Em outro computador, importe as credenciais exportadas ou cadastre-as "
                                  "novamente em Configurações › Segurança e Credenciais.", bg=BRANCO, fg=SUAVE,
                 font=(FONTE, 9), wraplength=600, justify="left").pack(anchor="w", pady=(10, 0))
        self._botoes()

    # ---------------------------------------------------------------- 7. confirmação
    def _passo7(self):
        self.comp = BR.compatibilidade(self.pacote.manifesto, self.modo.get())
        self._limpar("Confirmação", f"{BR.NOME_MODO[self.modo.get()]} a partir de "
                                    f"{os.path.basename(self.caminho)}.")
        ttk.Checkbutton(self.corpo, text="Fazer um backup preventivo do sistema atual antes (recomendado)",
                        variable=self.preventivo, style="Branco.TCheckbutton").pack(anchor="w")
        if self.comp["rebaixamento"]:
            ttk.Checkbutton(self.corpo, text="Confirmo que o programa voltará para a versão do backup",
                            variable=self.rebaixar, style="Branco.TCheckbutton").pack(anchor="w", pady=(6, 0))
        tk.Label(self.corpo, text="Os dados atuais serão substituídos pelos do backup. O Worker será interrompido e o "
                                  "AtivaLICITEI será reiniciado ao final. Se algo falhar, o sistema anterior é "
                                  "recolocado automaticamente.", bg=BRANCO, fg=TEXTO, wraplength=600,
                 justify="left").pack(anchor="w", pady=(14, 6))
        ttk.Checkbutton(self.corpo, text="Entendi e quero restaurar este backup", variable=self.ciente,
                        style="Branco.TCheckbutton").pack(anchor="w")
        self.lb_erro = tk.Label(self.corpo, text="", bg=BRANCO, fg=CRITICO, font=(FONTE, 9))
        self.lb_erro.pack(anchor="w", pady=(8, 0))
        self._botoes(texto="Restaurar")

    def _validar7(self):
        if not self.ciente.get():
            self.lb_erro.configure(text="Marque a confirmação para continuar.")
            return False
        if self.comp["rebaixamento"] and not self.rebaixar.get():
            self.lb_erro.configure(text="Confirme a volta para a versão do backup.")
            return False
        return True

    # ---------------------------------------------------------------- 8–11. execução
    def _passo8(self):
        self._limpar("Restaurando", "Não feche o programa. O cancelamento só é possível antes de o sistema ser "
                                    "alterado.")
        self.var_p = tk.DoubleVar(value=0)
        ttk.Progressbar(self.corpo, variable=self.var_p, maximum=100, style="Backup.Horizontal.TProgressbar").pack(
            fill="x")
        self.lb_etapa = tk.Label(self.corpo, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w")
        self.lb_etapa.pack(fill="x", pady=(8, 0))
        self.lb_arq = tk.Label(self.corpo, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_arq.pack(fill="x")
        self.bt_cancelar = ttk.Button(self.corpo, text="Cancelar", command=self._cancelar)
        self.bt_cancelar.pack(anchor="w", pady=(12, 0))
        self._botoes(avancar=False, voltar=False, fechar=False)
        pacote, modo = self.pacote, self.modo.get()
        opcoes = dict(preventivo=self.preventivo.get(), importar_credenciais=self.importar_cred.get(),
                      permitir_rebaixar=self.rebaixar.get())

        def tarefa(prog, cancelar):
            return BR.restaurar(pacote, modo, progresso=prog, cancelar=cancelar, **opcoes)

        def prog(p):
            if not self.winfo_exists():
                return
            self.var_p.set(p.percentual)
            self.lb_etapa.configure(text=f"{p.percentual} % · {p.etapa}")
            self.lb_arq.configure(text=p.arquivo or "")
            et = p.etapa.lower()
            n = 8 if "preventivo" in et else 9 if "worker" in et or "cópia do banco" in et else \
                11 if "valid" in et or "importando" in et else 10
            self._marcar(n)
            if not p.cancelavel:
                self.bt_cancelar.configure(state="disabled")

        def fim(ok, r):
            self._descartar()
            if not self.winfo_exists():
                return
            if ok:
                self.registro = r
                self.ir(12)
                return
            self._limpar("A restauração não foi concluída", mensagem_erro(r))
            self._botoes(avancar=False, voltar=False)

        self.execucao = Execucao(self, tarefa, prog, fim)

    def _cancelar(self):
        if self.execucao is not None and self.execucao.ativa:
            self.execucao.cancelar.set()
            self.bt_cancelar.configure(state="disabled", text="Cancelando…")

    # ---------------------------------------------------------------- 12. reinício
    def _passo12(self):
        r = self.registro or {}
        self._limpar("Restauração concluída", "O banco foi validado. Reinicie o AtivaLICITEI para carregar os dados "
                                              "restaurados.")
        for a in r.get("avisos", []):
            tk.Label(self.corpo, text="! " + a, bg=BRANCO, fg="#92400E", wraplength=600, justify="left").pack(
                anchor="w")
        if r.get("credenciais_importadas"):
            tk.Label(self.corpo, text=f"{r['credenciais_importadas']} credencial(is) importada(s).", bg=BRANCO,
                     fg=U.VERDE_ESC).pack(anchor="w")
        if r.get("aviso_credenciais"):
            tk.Label(self.corpo, text=r["aviso_credenciais"], bg=BRANCO, fg="#92400E").pack(anchor="w")
        self._botoes(voltar=False, texto="Reiniciar agora", fechar=False)
        self.bt_avancar.configure(command=self.reiniciar)

    def reiniciar(self):
        cb = self.reiniciar_cb
        self.destroy()
        if cb:
            cb()


# ==========================================================================
# Tela principal
# ==========================================================================

class PainelBackup(tk.Frame):
    COLUNAS = (("quando", "Data e hora", 150, "w"), ("tipo", "Tipo", 100, "w"), ("motivo", "Origem", 150, "w"),
               ("tamanho", "Tamanho", 90, "e"), ("protecao", "Proteção", 130, "w"),
               ("integridade", "Integridade", 140, "w"), ("status", "Status", 110, "w"))

    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        _estilos(self)
        self.itens = {}
        rolagem = U.AreaRolavel(self, largura_min=1000)
        rolagem.pack(fill="both", expand=True)
        corpo = tk.Frame(rolagem.corpo, bg=FUNDO, padx=22, pady=14)
        corpo.pack(fill="both", expand=True)

        topo = tk.Frame(corpo, bg=FUNDO)
        topo.pack(fill="x", pady=(0, 12))
        cv = tk.Canvas(topo, width=56, height=56, bg=FUNDO, highlightthickness=0)
        cv.pack(side="left", padx=(0, 14))
        icone_banco(cv, 28, 28, 18)
        tit = tk.Frame(topo, bg=FUNDO)
        tit.pack(side="left")
        tk.Label(tit, text="Backup e Restauração", bg=FUNDO, fg=TEXTO, font=(FONTE, 22, "bold")).pack(anchor="w")
        tk.Label(tit, text="Proteja seus dados e a instalação do AtivaLICITEI.", bg=FUNDO, fg="#475569",
                 font=(FONTE, 12)).pack(anchor="w")
        ttk.Button(topo, text="↻ Atualizar", style="Claro.TButton", command=self.carregar).pack(side="right")

        cards = tk.Frame(corpo, bg=FUNDO)
        cards.pack(fill="x", pady=(0, 12))
        self.cards = {}
        for i, (k, rot, ic) in enumerate((("ultimo", "Último backup", "banco"), ("situacao", "Situação", "escudo"),
                                          ("quantidade", "Backups armazenados", "camadas"),
                                          ("proximo", "Próximo backup", "calendario"))):
            cards.columnconfigure(i, weight=1, uniform="cards")
            c = U.caixa(cards)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            q = tk.Frame(c, bg=TEAL_CLARO, width=48, height=48)
            q.pack(side="left", padx=(10, 8), pady=14)
            q.pack_propagate(False)
            if ic == "banco":
                cvi = tk.Canvas(q, width=40, height=40, bg=TEAL_CLARO, highlightthickness=0)
                icone_banco(cvi, 20, 20, 12, TEAL)
            elif ic == "calendario":
                cvi = tk.Canvas(q, width=40, height=40, bg=TEAL_CLARO, highlightthickness=0)
                icone_calendario(cvi, 20, 22, 13, TEAL)
            else:
                cvi = U.icone(q, ic, 34, TEAL, TEAL_CLARO)
            cvi.place(relx=0.5, rely=0.5, anchor="center")
            t = tk.Frame(c, bg=BRANCO)
            t.pack(side="left", fill="x", expand=True, pady=10)
            tk.Label(t, text=rot, bg=BRANCO, fg=TEXTO, font=(FONTE, 10)).pack(anchor="w")
            v = tk.Label(t, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 13, "bold"), anchor="w")
            v.pack(anchor="w")
            d = tk.Label(t, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
            d.pack(anchor="w")
            self.cards[k] = (v, d)

        meio = tk.Frame(corpo, bg=FUNDO)
        meio.pack(fill="x", pady=(0, 12))
        meio.columnconfigure(0, weight=11)
        meio.columnconfigure(1, weight=10)
        self._montar_criar(meio)
        self._montar_automatico(meio)

        hist = U.caixa(corpo)
        hist.pack(fill="both", expand=True)
        tk.Label(hist, text="Histórico de backups", bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold")).pack(
            anchor="w", padx=20, pady=(14, 8))
        f = tk.Frame(hist, bg=BRANCO)
        f.pack(fill="both", expand=True, padx=20)
        self.tv = ttk.Treeview(f, columns=[c[0] for c in self.COLUNAS], show="headings", height=7,
                               style="Backup.Treeview", selectmode="browse")
        for chave, titulo, larg, anc in self.COLUNAS:
            self.tv.heading(chave, text=titulo, anchor="w" if anc == "w" else "e")
            self.tv.column(chave, width=larg, minwidth=60, anchor=anc, stretch=True)
        sb = ttk.Scrollbar(f, orient="vertical", command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tv.tag_configure("falha", foreground=CRITICO)
        self.tv.tag_configure("par", background="#F8FAFC")
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._estado_botoes())
        self.tv.bind("<Double-1>", lambda e: self.restaurar())
        bts = tk.Frame(hist, bg=BRANCO)
        bts.pack(fill="x", padx=20, pady=12)
        self.bt_restaurar = ttk.Button(bts, text="Restaurar backup", style="ContornoTeal.TButton",
                                       command=self.restaurar)
        self.bt_restaurar.pack(side="left")
        self.bt_verificar = ttk.Button(bts, text="Verificar integridade", style="Claro.TButton",
                                       command=self.verificar)
        self.bt_verificar.pack(side="left", padx=8)
        ttk.Button(bts, text="Abrir pasta", style="Claro.TButton", command=self.abrir_pasta).pack(side="left")
        self.bt_excluir = ttk.Button(bts, text="Excluir", style="PerigoBk.TButton", command=self.excluir)
        self.bt_excluir.pack(side="left", padx=8)
        self.faixa = tk.Frame(hist, bg="#E8F5F3", highlightbackground="#CDE7E3", highlightthickness=1)
        self.faixa.pack(fill="x", padx=14, pady=(0, 14))
        U.icone(self.faixa, "escudo", 22, TEAL, "#E8F5F3").pack(side="left", padx=(14, 8), pady=8)
        self.lb_faixa = tk.Label(self.faixa, text="", bg="#E8F5F3", fg=E.VERDE_PETROLEO_ESCURO,
                                 font=(FONTE, 10, "bold"), anchor="w", justify="left")
        self.lb_faixa.pack(side="left", fill="x", expand=True)
        self.carregar()

    # ---------------------------------------------------------------- cartões de ação
    def _montar_criar(self, pai):
        c = U.caixa(pai)
        c.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        b = tk.Frame(c, bg=BRANCO, padx=20, pady=14)
        b.pack(fill="both", expand=True)
        tk.Label(b, text="Criar backup", bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold")).grid(row=0, column=0,
                                                                                         columnspan=3, sticky="w")
        cfg = BD.config()
        self.var_tipo = tk.StringVar(value=cfg.get("tipo_manual") or "completo")
        for i, (valor, rot, desc) in enumerate((("rapido", "Backup rápido", "(Banco e configurações)"),
                                                ("completo", "Backup completo",
                                                 "(Aplicação, banco, documentos e recursos)")), 1):
            linha = tk.Frame(b, bg=BRANCO)
            linha.grid(row=i, column=0, columnspan=3, sticky="w", pady=(6 if i == 1 else 2, 0))
            ttk.Radiobutton(linha, text=rot, variable=self.var_tipo, value=valor,
                            style="Branco.TRadiobutton").pack(side="left")
            tk.Label(linha, text=desc, bg=BRANCO, fg=SUAVE).pack(side="left")
        tk.Label(b, text="Pasta destino:", bg=BRANCO, fg=TEXTO).grid(row=3, column=0, sticky="w", pady=(12, 0))
        self.var_destino = tk.StringVar(value=BD.destino())
        ttk.Entry(b, textvariable=self.var_destino, width=22).grid(row=3, column=1, sticky="we", padx=8,
                                                                   pady=(12, 0))
        ttk.Button(b, text="Procurar…", style="Claro.TButton", command=self.procurar_destino).grid(
            row=3, column=2, sticky="e", pady=(12, 0))
        b.columnconfigure(1, weight=1)
        self.var_cripto = tk.BooleanVar(value=cfg.get("criptografar") == "1")
        self.var_cred = tk.BooleanVar(value=cfg.get("exportar_credenciais") == "1")
        ttk.Checkbutton(b, text="Criptografar com senha", variable=self.var_cripto, style="Branco.TCheckbutton",
                        command=self._estado_cred).grid(row=4, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.ck_cred = ttk.Checkbutton(b, text="Incluir credenciais de API (protegidas pela senha do backup)",
                                       variable=self.var_cred, style="Branco.TCheckbutton")
        self.ck_cred.grid(row=5, column=0, columnspan=3, sticky="w", padx=(22, 0))
        self.bt_backup = ttk.Button(b, text="Realizar backup agora", style="Teal.TButton", command=self.fazer_backup)
        self.bt_backup.grid(row=6, column=0, columnspan=3, sticky="we", pady=(12, 0))
        self._estado_cred()

    def _estado_cred(self):
        self.ck_cred.configure(state="normal" if self.var_cripto.get() else "disabled")

    def _montar_automatico(self, pai):
        c = U.caixa(pai)
        c.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        b = tk.Frame(c, bg=BRANCO, padx=20, pady=14)
        b.pack(fill="both", expand=True)
        tk.Label(b, text="Backup automático", bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        cfg = BD.config()
        self.var_ativo = tk.BooleanVar(value=cfg.get("ativo") == "1")
        ttk.Checkbutton(b, text="Ativar backup automático", variable=self.var_ativo,
                        style="Branco.TCheckbutton").grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 4))
        tk.Label(b, text="Frequência:", bg=BRANCO, fg=TEXTO).grid(row=2, column=0, sticky="w", pady=3)
        self.cb_freq = ttk.Combobox(b, values=[n for _, n in BD.FREQUENCIAS], state="readonly", width=16)
        self.cb_freq.set(dict(BD.FREQUENCIAS).get(cfg.get("frequencia"), "Diariamente"))
        self.cb_freq.grid(row=2, column=1, sticky="we", padx=(12, 0))
        self.cb_freq.bind("<<ComboboxSelected>>", lambda e: self._mostrar_retencao())
        tk.Label(b, text="Horário:", bg=BRANCO, fg=TEXTO).grid(row=3, column=0, sticky="w", pady=3)
        self.var_hora = tk.StringVar(value=cfg.get("horario") or "18:00")
        horas = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 30)]
        self.sp_hora = ttk.Spinbox(b, values=horas, textvariable=self.var_hora, wrap=True, width=16)
        self.sp_hora.grid(row=3, column=1, sticky="we", padx=(12, 0))
        tk.Label(b, text="Retenção:", bg=BRANCO, fg=TEXTO).grid(row=4, column=0, sticky="w", pady=3)
        self.cb_ret = ttk.Combobox(b, values=COPIAS, state="readonly", width=16)
        self.cb_ret.grid(row=4, column=1, sticky="we", padx=(12, 0))
        b.columnconfigure(1, weight=1)
        bts = tk.Frame(b, bg=BRANCO)
        bts.grid(row=5, column=0, columnspan=2, sticky="we", pady=(12, 0))
        self.bt_salvar_auto = ttk.Button(bts, text="Salvar configuração", style="ContornoTeal.TButton",
                                         command=self.salvar_automatico)
        self.bt_salvar_auto.pack(side="left", fill="x", expand=True)
        ttk.Button(bts, text="Configurar agendamento…", style="Claro.TButton", command=self.agendamento).pack(
            side="left", padx=(8, 0))
        self.lb_auto = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_auto.grid(row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._mostrar_retencao()

    def _freq(self):
        return {n: k for k, n in BD.FREQUENCIAS}.get(self.cb_freq.get(), "diario")

    def _mostrar_retencao(self):
        n = BD.inteiro(NOME_RETENCAO[self._freq()], 1, 365)
        self.cb_ret.set(f"{n} cópias")

    def salvar_automatico(self):
        try:
            hora = BD.validar_horario(self.var_hora.get())
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        if self.var_ativo.get() and BD.ligado("criptografar_agendado") and not BM.senha_agendada_definida():
            E.erro(self, "Os backups automáticos estão configurados com senha, mas a senha não foi definida. "
                         "Use \"Configurar agendamento…\".")
            return
        freq = self._freq()
        BD.salvar_varios({"ativo": "1" if self.var_ativo.get() else "0", "frequencia": freq, "horario": hora,
                          NOME_RETENCAO[freq]: self.cb_ret.get().split()[0]})
        self.lb_auto.configure(text="Configuração salva.", fg=U.VERDE_ESC)
        self.carregar()

    def agendamento(self):
        DialogoAgendamento(self, ao_salvar=self._apos_agendamento)

    def _apos_agendamento(self):
        cfg = BD.config()
        self.var_ativo.set(cfg.get("ativo") == "1")
        self.cb_freq.set(dict(BD.FREQUENCIAS).get(cfg.get("frequencia"), "Diariamente"))
        self.var_hora.set(cfg.get("horario"))
        self._mostrar_retencao()
        self.carregar()

    def procurar_destino(self):
        p = filedialog.askdirectory(parent=self, title="Pasta de destino dos backups",
                                    initialdir=self.var_destino.get() or BD.destino(), mustexist=True)
        if not p:
            return
        try:
            BM.validar_destino(p, criar_padrao=False)
        except BM.ErroDestino as exc:
            E.erro(self, str(exc), "Destino indisponível")
            return
        self.var_destino.set(os.path.normpath(p))
        BD.salvar("destino", os.path.normpath(p))
        self.carregar()

    # ---------------------------------------------------------------- dados
    def carregar(self):
        try:
            import copiloto_dicas
            copiloto_dicas.invalidar_backup()
        except Exception:  # noqa: BLE001
            pass
        s = BM.situacao()
        u = s["ultimo"]
        v, d = self.cards["ultimo"]
        v.configure(text=data_hora(u["criado_em"]) if u else "Nenhum")
        d.configure(text=f"{BD.NOME_TIPO.get(u['tipo'], '')} · {BM.formatar_bytes(u.get('tamanho'))}" if u else
                    "Faça o primeiro backup")
        v, d = self.cards["situacao"]
        v.configure(text=s["estado"], fg={"ok": TEXTO, "alerta": "#B45309", "erro": CRITICO}[s["cor"]])
        d.configure(text=("Protegido por senha" if s["protegido"] else "Sem criptografia") if u else "")
        v, d = self.cards["quantidade"]
        v.configure(text=str(s["quantidade"]))
        d.configure(text=f"{BM.formatar_bytes(s['espaco'])} utilizados")
        v, d = self.cards["proximo"]
        v.configure(text="Em instantes" if s.get("pendente") else quando_curto(s["proximo"]))
        d.configure(text=(f"{dict(BD.FREQUENCIAS).get(BD.obter('frequencia'), '')} · "
                          f"{BD.NOME_TIPO.get(BD.obter('tipo_agendado'), '')}") if s["proximo"] else
                    "Ative o backup automático")
        self.var_destino.set(s["destino"])
        self.tv.delete(*self.tv.get_children())
        self.itens = {}
        for i, b in enumerate(BM.listar_backups() + self._falhas()):
            iid = f"b{i}"
            self.itens[iid] = b
            integ = {"valida": "SHA-256 válido", "falha": "Falha (SHA-256)"}.get(b.get("integridade"),
                                                                                 "Não verificado")
            status = {"concluido": "✓ Concluído", "falha": "✕ Falha", "cancelado": "Cancelado"}.get(
                b.get("resultado"), b.get("resultado") or "")
            tags = ("falha",) if b.get("resultado") != "concluido" or b.get("integridade") == "falha" else \
                (("par",) if i % 2 else ())
            self.tv.insert("", "end", iid=iid, tags=tags, values=(
                data_hora(b.get("criado_em")), "Completo" if b.get("tipo") == "completo" else "Rápido",
                BD.MOTIVOS.get(b.get("motivo"), "Importado" if b.get("motivo") == "externo" else b.get("motivo")),
                BM.formatar_bytes(b.get("tamanho")) if b.get("tamanho") else "—",
                "Criptografado" if b.get("criptografado") else "Sem criptografia", integ, status))
        filhos = self.tv.get_children()
        if filhos:
            self.tv.selection_set(filhos[0])
        partes = ["Credenciais protegidas", "Verificação SHA-256"]
        if not s["destino_ok"]:
            partes = [f"Destino indisponível: {s['destino_msg']}"]
            self.lb_faixa.configure(fg=CRITICO)
        elif s["estado"] in ("Desatualizado", "Sem backup", "Falha no último backup", "Falha na integridade"):
            partes.insert(0, s["estado"])
            self.lb_faixa.configure(fg="#B45309")
        else:
            self.lb_faixa.configure(fg=E.VERDE_PETROLEO_ESCURO)
        self.lb_faixa.configure(text="  •  ".join(partes))
        self._estado_botoes()

    def _falhas(self):
        """Últimas falhas/cancelamentos (sem arquivo) para o histórico mostrar o que deu errado."""
        return [b for b in BD.backups(limite=50) if b["resultado"] in ("falha", "cancelado")][:10]

    def selecionado(self):
        sel = self.tv.selection()
        return self.itens.get(sel[0]) if sel else None

    def _estado_botoes(self):
        b = self.selecionado()
        tem = bool(b and b.get("resultado") == "concluido" and b.get("caminho") and os.path.isfile(b["caminho"]))
        for bt in (self.bt_verificar, self.bt_excluir):
            bt.configure(state="normal" if tem else "disabled")

    # ---------------------------------------------------------------- ações
    def fazer_backup(self, senha=None):
        tipo = self.var_tipo.get()
        destino = self.var_destino.get().strip() or None
        if destino and os.path.normpath(destino) != os.path.normpath(BD.destino()):
            BD.salvar("destino", os.path.normpath(destino))
        BD.salvar_varios({"tipo_manual": tipo, "criptografar": "1" if self.var_cripto.get() else "0",
                          "exportar_credenciais": "1" if self.var_cred.get() else "0"})
        if self.var_cripto.get() and senha is None:
            if not BC.disponivel():
                E.erro(self, "Para proteger o backup com senha, instale a biblioteca \"cryptography\" executando o "
                             "instalar.bat.")
                return None
            senha = pedir_senha(self, titulo="Senha do backup")
            if not senha:
                return None
        cred = self.var_cripto.get() and self.var_cred.get()

        def tarefa(prog, cancelar):
            return BM.criar_backup(tipo, destino=destino, senha=senha or None, exportar_credenciais=cred,
                                   progresso=prog, cancelar=cancelar)

        return DialogoProgresso(self, "Realizando backup", tarefa, self._backup_fim)

    def _backup_fim(self, ok, r):
        self.carregar()
        if ok:
            E.info(self, f"Backup concluído e verificado (SHA-256).\n\n{r['caminho']}\n"
                         f"{BM.formatar_bytes(r['tamanho'])} · {r['arquivos']} arquivo(s)", "Backup")
        else:
            E.erro(self, mensagem_erro(r), "Backup não realizado")

    def verificar(self):
        b = self.selecionado()
        if not b:
            return None
        senha = None
        if BC.eh_cifrado(b["caminho"]):
            senha = pedir_senha(self, titulo="Senha do backup", confirmar=False)
            if not senha:
                return None
        caminho = b["caminho"]

        def tarefa(prog, cancelar):
            return BM.verificar_backup(caminho, senha, prog, cancelar)

        def fim(ok, v):
            self.carregar()
            if ok and v.ok:
                E.info(self, v.mensagem, "Verificar integridade")
            else:
                E.erro(self, v.mensagem if ok else mensagem_erro(v), "Verificar integridade")

        return DialogoProgresso(self, "Verificando a integridade", tarefa, fim)

    def restaurar(self):
        b = self.selecionado()
        caminho = b["caminho"] if b and b.get("caminho") and os.path.isfile(b["caminho"]) else None
        reiniciar = getattr(self.app, "reiniciar", None)
        return AssistenteRestauracao(self, self.app, caminho, reiniciar=reiniciar)

    def abrir_pasta(self):
        pasta = BD.destino()
        os.makedirs(pasta, exist_ok=True)
        E.abrir_no_sistema(pasta)

    def excluir(self):
        b = self.selecionado()
        if not b or not b.get("caminho"):
            return False
        ultimo = BM.ultimo_integro()
        aviso = "\n\nATENÇÃO: esta é a última cópia íntegra." if ultimo and ultimo.get("caminho") == b["caminho"] \
            else ""
        if not E.confirmar(self, "Excluir backup", f"Excluir definitivamente o arquivo\n{b['arquivo']}?{aviso}"):
            return False
        try:
            BM.excluir_backup(b["caminho"])
        except (BM.ErroBackup, OSError) as exc:
            E.erro(self, str(exc))
            return False
        self.carregar()
        return True


# ==========================================================================
# Integração com a janela principal
# ==========================================================================

def abrir(app):
    return app._abrir_painel("backup", PainelBackup, "Backup e Restauração")


def backup_rapido(app):
    """Arquivo › Backup rápido agora (sem senha, no destino configurado)."""
    def tarefa(prog, cancelar):
        return BM.criar_backup("rapido", progresso=prog, cancelar=cancelar)

    def fim(ok, r):
        if ok:
            E.info(app, f"Backup rápido concluído e verificado:\n{r['caminho']}", "Backup")
        else:
            E.erro(app, mensagem_erro(r), "Backup não realizado")
        p = getattr(app, "paineis", {}).get("backup")
        if p is not None:
            p.carregar()

    return DialogoProgresso(app, "Backup rápido", tarefa, fim)


def backup_ao_encerrar(app, depois):
    """Se configurado, faz um backup rápido antes de fechar (com progresso) e então chama depois()."""
    try:
        ligado = BD.ligado("ao_encerrar")
    except Exception:  # noqa: BLE001 - banco indisponível: encerra normalmente
        ligado = False
    if not ligado:
        depois()
        return None

    def tarefa(prog, cancelar):
        return BM.criar_backup("rapido", motivo="encerramento", politica="outros", progresso=prog,
                               cancelar=cancelar, notificar=False)

    def fim(ok, r):
        if not ok and not isinstance(r, BC.Cancelado):
            if not E.confirmar(app, "Backup ao encerrar", f"O backup ao encerrar falhou:\n{mensagem_erro(r)}\n\n"
                                                         "Encerrar mesmo assim?"):
                return
        depois()

    return DialogoProgresso(app, "Backup ao encerrar", tarefa, fim)


def reiniciar_programa(app):
    """Fecha e abre de novo o AtivaLICITEI (após restaurar)."""
    import subprocess
    principal = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    exe = sys.executable
    if sys.platform.startswith("win") and exe.lower().endswith("python.exe"):
        alt = exe[:-10] + "pythonw.exe"
        exe = alt if os.path.isfile(alt) else exe
    subprocess.Popen([exe, principal], cwd=os.path.dirname(principal), close_fds=True)
    app.destroy()
