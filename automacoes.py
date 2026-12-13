"""
automacoes.py - Telas "Automações" (central de automações, editor de monitores, controle do Worker),
"Agente de IA" (configuração, teste local e histórico de interações) e "Histórico" (execuções, mensagens,
eventos do Worker e do webhook). Mesma identidade visual do Dashboard / WhatsApp Connect.
"""

from __future__ import annotations

import json
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import automacao_dados as A
import estilo as E
import painel_ui as U
import radar_api as R
import radar_itens as RI
from painel_ui import BRANCO, FONTE, FUNDO, SUAVE, TEXTO, VERDE


def _fmt_moeda(v) -> str:
    if not v:
        return ""
    from decimal import Decimal
    return f"{Decimal(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ==========================================================================
# Automações
# ==========================================================================

class PainelAutomacoes(tk.Frame):
    """Central de Automações (indicadores, lista, histórico, oportunidades, Worker). O cadastro de automação abre
    como página dentro da mesma área (sem janela extra), conforme o mockup."""

    CARDS = (("cadastradas", "Automações cadastradas", "camadas"), ("ativas", "Ativas", "raio"),
             ("pausadas", "Pausadas", "relogio"), ("oportunidades", "Oportunidades identificadas", "escudo"),
             ("alertas", "Alertas enviados", "sino"), ("ultima", "Última execução", "relogio"),
             ("proxima", "Próxima execução", "relogio"), ("worker", "Serviço (Worker)", "engrenagem"))

    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        U.estilos(self)
        self._timer = None
        self.cadastro = None
        self.central = tk.Frame(self, bg=FUNDO, padx=10, pady=8)
        self.central.pack(fill="both", expand=True)
        corpo = self.central
        topo, self.selo, direita = U.cabecalho(corpo, "Central de Automações",
                                               "Radar Automático, análise por IA e alertas pelo WhatsApp", "raio")
        topo.pack(fill="x", pady=(0, 8))
        l1 = tk.Frame(direita, bg=FUNDO)
        l1.pack(anchor="e")
        ttk.Button(l1, text="＋ Nova automação", style="Verde.TButton", command=self.novo).pack(side="left",
                                                                                               padx=(0, 16))
        self.var_pausa = tk.BooleanVar(value=A.ligado("automacoes_pausadas"))
        tk.Label(l1, text="Pausar todas", bg=FUNDO, fg=TEXTO, font=(FONTE, 10)).pack(side="left", padx=(0, 8))
        U.Interruptor(l1, self.var_pausa, self._pausa_geral, fundo=FUNDO).pack(side="left")
        # Agente de IA e Histórico completo saíram do menu lateral (v2.8) e ficam acessíveis aqui
        l2 = tk.Frame(direita, bg=FUNDO)
        l2.pack(anchor="e", pady=(4, 0))
        for i, (txt, metodo) in enumerate((("Agente de IA", "abrir_agente"),
                                           ("Histórico completo (mensagens, Worker, webhook)", "abrir_historico"))):
            if i:
                tk.Label(l2, text="·", bg=FUNDO, fg=SUAVE, font=(FONTE, 9)).pack(side="left", padx=4)
            lk = tk.Label(l2, text=txt, bg=FUNDO, fg="#102B49", font=(FONTE, 9, "underline"), cursor="hand2")
            lk.pack(side="left")
            lk.bind("<Button-1>", lambda e, mt=metodo: getattr(self.app, mt)() if self.app else None)

        cards = tk.Frame(corpo, bg=FUNDO)
        cards.pack(fill="x", pady=(0, 10))
        self.cards = {}
        for i, (k, tit, ic) in enumerate(self.CARDS):
            lin, col = divmod(i, 4)
            cards.columnconfigure(col, weight=1, uniform="c")
            c = U.caixa(cards)
            c.grid(row=lin, column=col, sticky="ew", padx=(0 if col == 0 else 5, 0 if col == 3 else 5),
                   pady=(0, 8 if lin == 0 else 0))
            U.icone(c, ic, 24, VERDE).pack(side="left", padx=(14, 10), pady=9)
            t = tk.Frame(c, bg=BRANCO)
            t.pack(side="left")
            tk.Label(t, text=tit, bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(anchor="w")
            v = tk.Label(t, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 14, "bold"))
            v.pack(anchor="w")
            self.cards[k] = v

        self.nb = ttk.Notebook(corpo, style="Painel.TNotebook")
        self.nb.pack(fill="both", expand=True)
        self.aba_mon = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_mon, text="Automações")
        self.aba_exec = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_exec, text="Histórico")
        self.aba_op = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_op, text="Oportunidades")
        self.aba_worker = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_worker, text="Worker")
        self._montar_monitores(self.aba_mon)
        self.execucoes = TabelaExecucoes(self.aba_exec, filtros=True)
        self.execucoes.pack(fill="both", expand=True, pady=(10, 0))
        self.oport = TabelaOportunidades(self.aba_op)
        self.oport.pack(fill="both", expand=True, pady=(10, 0))
        self._montar_worker(self.aba_worker)
        self.atualizar()

    # ------------------------------------------------------------------ lista
    def _montar_monitores(self, pai):
        bar = tk.Frame(pai, bg=FUNDO)
        bar.pack(fill="x", pady=(10, 8))
        ttk.Button(bar, text="▶ Executar agora", style="Verde.TButton", command=self.executar_agora).pack(side="left")
        for txt, cmd in (("Editar", self.editar), ("Duplicar", self.duplicar), ("Pausar / retomar", self.alternar),
                         ("Histórico", self.ver_historico), ("Excluir", self.excluir)):
            ttk.Button(bar, text=txt, style="Claro.TButton", command=cmd).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="↻", style="Claro.TButton", width=3, command=self.atualizar).pack(side="right")
        caixa = U.caixa(pai)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("nome", "Nome", 210, "w"), ("cat", "Categoria", 140, "w"),
                                      ("reg", "Região", 130, "w"), ("freq", "Frequência", 120, "center"),
                                      ("ult", "Última execução", 118, "center"),
                                      ("prox", "Próxima execução", 118, "center"),
                                      ("op", "Oportunidades", 92, "center"), ("status", "Status", 100, "center")), 10)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.tv.tag_configure("executando", foreground="#1D4ED8")
        self.tv.bind("<Double-1>", lambda e: self.editar())
        self.lb_mon = tk.Label(pai, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left")
        self.lb_mon.pack(fill="x", pady=(6, 0))
        self.lb_mon.bind("<Configure>", lambda e: self.lb_mon.configure(wraplength=max(300, e.width - 10)))

    @staticmethod
    def regiao_texto(m) -> str:
        partes = [f"Região {r}" for r in A.lista_texto((m.get("regioes") or "").replace(",", "\n"))]
        ufs = [u for u in (m.get("ufs") or "").split(",") if u]
        if ufs:
            partes.append(", ".join(ufs[:6]) + (f" +{len(ufs) - 6}" if len(ufs) > 6 else ""))
        mun = json.loads(m.get("municipios") or "[]")
        if mun:
            partes.append(f"{len(mun)} município(s)")
        return " · ".join(partes) or "Brasil inteiro"

    @staticmethod
    def status_texto(m, rodando: set) -> tuple:
        if m["id"] in rodando:
            return "⟳ Executando", "executando"
        if m.get("ultimo_status") == "falha" and m["status"] == "ativo":
            return "⚠ Erro", "falha"
        return ("● Ativa", "ok") if m["status"] == "ativo" else ("⏸ Pausada", "suave")

    def atualizar(self):
        ms = A.monitores()
        tv = self.tv
        sel = tv.selection()
        tv.delete(*tv.get_children())
        try:
            rodando = A.em_execucao()
        except Exception:  # noqa: BLE001
            rodando = set()
        pausa = A.ligado("automacoes_pausadas")
        for m in ms:
            freq = A.NOME_FREQ.get(m["frequencia"], m["frequencia"])
            if m["frequencia"] in ("diaria", "horarios") and m["horarios"]:
                freq += f" ({m['horarios']})"
            st, tag = self.status_texto(m, rodando)
            tv.insert("", "end", iid=str(m["id"]), values=(
                m["nome"], m.get("categoria") or "—", self.regiao_texto(m), freq,
                U.data_br(m["ultima_execucao"]) or "—",
                U.data_br(m["proxima_execucao"]) if m["status"] == "ativo" and not pausa else "—",
                m.get("oportunidades") or 0, st), tags=(tag,))
        if sel and tv.exists(sel[0]):
            tv.selection_set(sel[0])
        c = A.central()
        for k in ("cadastradas", "ativas", "pausadas", "oportunidades", "alertas"):
            self.cards[k].configure(text=str(c[k]))
        self.cards["ultima"].configure(text=U.data_br(c["ultima"]) or "—")
        self.cards["proxima"].configure(text=("pausadas" if pausa else U.data_br(c["proxima"]) or "—"))
        import worker_controle as WC
        st = WC.situacao()
        self.cards["worker"].configure(text=st["texto"], fg=VERDE if st["ativo"] else U.CRITICO if st["codigo"] == "erro"
                                       else TEXTO)
        self.var_pausa.set(pausa)
        if pausa:
            self.selo.definir("Pausadas", "alerta")
        elif st["ativo"]:
            self.selo.definir("Worker em execução", "ok")
        else:
            self.selo.definir("Worker parado", "neutro")
        self.lb_mon.configure(text="As automações rodam no AtivaLICITEI Worker (mesmo com o programa fechado). As "
                                   "consultas reutilizam o cache do Radar e acontecem uma por vez. Nenhum lance ou "
                                   "proposta é enviado automaticamente." +
                              ("" if st["ativo"] else "  ⚠ O Worker está parado: inicie-o na aba Worker."))
        self._atualizar_worker(st)
        self.execucoes.carregar()
        self.oport.carregar()
        if self._timer:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
        self._timer = self.after(15000, self._auto)

    def _auto(self):
        try:
            if self.winfo_ismapped() and self.cadastro is None:
                self.atualizar()
            else:
                self._timer = self.after(15000, self._auto)
        except tk.TclError:
            pass

    def _pausa_geral(self):
        A.salvar("automacoes_pausadas", "1" if self.var_pausa.get() else "0")
        A.evento("Automações " + ("pausadas" if self.var_pausa.get() else "retomadas") + " pela interface.", "info",
                 "interface")
        self.atualizar()

    def _sel(self):
        s = self.tv.selection()
        if not s:
            E.erro(self, "Selecione uma automação na lista.", "Automações")
            return None
        return int(s[0])

    # ------------------------------------------------------------------ cadastro (página)
    def abrir_cadastro(self, mid=None):
        self.fechar_cadastro(atualizar=False)
        self.central.pack_forget()
        self.cadastro = CadastroAutomacao(self, mid, self.fechar_cadastro)
        self.cadastro.pack(fill="both", expand=True)

    def fechar_cadastro(self, atualizar=True):
        if self.cadastro is not None:
            self.cadastro.destroy()
            self.cadastro = None
        if not self.central.winfo_ismapped():
            self.central.pack(fill="both", expand=True)
        if atualizar:
            self.atualizar()

    def novo(self):
        self.abrir_cadastro(None)

    def editar(self):
        mid = self._sel()
        if mid:
            self.abrir_cadastro(mid)

    def duplicar(self):
        mid = self._sel()
        if mid:
            novo = A.duplicar_monitor(mid)
            self.atualizar()
            if self.tv.exists(str(novo)):
                self.tv.selection_set(str(novo))

    def alternar(self):
        mid = self._sel()
        if mid:
            m = A.monitor(mid)
            A.definir_status(mid, "pausado" if m["status"] == "ativo" else "ativo")
            self.atualizar()

    def excluir(self):
        mid = self._sel()
        if mid and E.confirmar(self, "Excluir automação", f"Excluir a automação “{A.monitor(mid)['nome']}”?\n"
                               "O histórico de execuções e as licitações do Radar são mantidos."):
            A.excluir_monitor(mid)
            self.atualizar()

    def ver_historico(self):
        s = self.tv.selection()
        if s:
            self.execucoes.filtrar_automacao(int(s[0]))
        self.nb.select(self.aba_exec)

    def executar_agora(self):
        mid = self._sel()
        if mid:
            DialogoProgresso(self, mid, self.atualizar)

    # ------------------------------------------------------------------ worker
    def _montar_worker(self, pai):
        pai.columnconfigure(0, weight=2, uniform="w")
        pai.columnconfigure(1, weight=3, uniform="w")
        pai.rowconfigure(0, weight=1)
        card, b, cab = U.cartao(pai, "AtivaLICITEI Worker", "engrenagem")
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(12, 0))
        self.selo_worker = U.Selo(cab, "Parado", "neutro")
        self.selo_worker.pack(side="right")
        self.lb_worker = tk.Label(b, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10), justify="left", anchor="w")
        self.lb_worker.pack(fill="x", pady=(0, 12))
        bt = tk.Frame(b, bg=BRANCO)
        bt.pack(fill="x")
        self.bt_iniciar = ttk.Button(bt, text="▶ Iniciar Worker", style="Verde.TButton", command=self.iniciar_worker)
        self.bt_iniciar.pack(side="left")
        ttk.Button(bt, text="■ Parar", style="Claro.TButton", command=self.parar_worker).pack(side="left", padx=8)
        ttk.Button(bt, text="Abrir logs", style="Claro.TButton", command=self.abrir_logs).pack(side="left")
        opc = tk.Frame(b, bg=BRANCO)
        opc.pack(fill="x", pady=(18, 0))
        self.var_auto = tk.BooleanVar(value=A.ligado("worker_autoiniciar"))
        self.var_com_app = tk.BooleanVar(value=A.ligado("worker_iniciar_com_app"))
        for i, (txt, var, cmd) in enumerate((("Iniciar com o Windows (usuário atual)", self.var_auto, self._autoiniciar),
                                             ("Iniciar junto com o AtivaLICITEI", self.var_com_app, self._com_app))):
            tk.Label(opc, text=txt, bg=BRANCO, fg=TEXTO, font=(FONTE, 10)).grid(row=i, column=0, sticky="w", pady=6)
            U.Interruptor(opc, var, cmd).grid(row=i, column=1, sticky="e", padx=(16, 0))
        opc.columnconfigure(0, weight=1)
        par = tk.Frame(b, bg=BRANCO)
        par.pack(fill="x", pady=(14, 0))
        self.vars_int = {}
        for i, (k, txt) in enumerate((("worker_ciclo_s", "Verificação das automações (s)"),
                                      ("worker_fila_s", "Fila do WhatsApp (s)"),
                                      ("pausa_entre_monitores_s", "Pausa entre automações (s)"))):
            tk.Label(par, text=txt, bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).grid(row=i, column=0, sticky="w", pady=3)
            v = tk.StringVar(value=A.obter(k))
            ttk.Entry(par, textvariable=v, width=7).grid(row=i, column=1, sticky="w", padx=8)
            self.vars_int[k] = v
        ttk.Button(par, text="Salvar intervalos", style="Mini.TButton", command=self._salvar_intervalos).grid(
            row=3, column=0, sticky="w", pady=(8, 0))
        tk.Label(b, text="O Worker roda em segundo plano, sem janela, e continua com o programa fechado. Apenas uma "
                         "instância é permitida; se ele cair, a próxima inicialização recupera as tarefas interrompidas.",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 8), wraplength=360, justify="left", anchor="w").pack(fill="x", pady=(14, 0))

        card, b, _ = U.cartao(pai, "Eventos do Worker", "relogio")
        card.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(12, 0))
        f, self.tv_ev = U.tabela(b, (("quando", "Data/hora", 130, "center"), ("nivel", "Nível", 70, "center"),
                                     ("origem", "Origem", 90, "center"), ("msg", "Mensagem", 420, "w")), 14)
        f.pack(fill="both", expand=True)

    def _atualizar_worker(self, st=None):
        import worker_controle as WC
        st = st or WC.situacao()
        self.selo_worker.definir(st["texto"], st["codigo"])
        linhas = [f"Situação: {st['texto']}"]
        if st.get("pid"):
            linhas.append(f"Processo: PID {st['pid']} · {st.get('maquina') or ''} · versão {st.get('versao') or ''}")
        if st.get("iniciado_em"):
            linhas.append(f"Iniciado em: {U.data_br(st['iniciado_em'])}")
        if st.get("batimento"):
            linhas.append(f"Último sinal: {U.data_br(st['batimento'])}")
        if st.get("mensagem"):
            linhas.append(st["mensagem"])
        self.lb_worker.configure(text="\n".join(linhas))
        self.bt_iniciar.configure(state="disabled" if st["ativo"] else "normal")
        tv = self.tv_ev
        tv.delete(*tv.get_children())
        for e in A.eventos(200):
            tv.insert("", "end", values=(U.data_br(e["quando"]), e["nivel"], e["origem"] or "", e["mensagem"]),
                      tags=("falha",) if e["nivel"] == "erro" else ())

    def iniciar_worker(self):
        import worker_controle as WC
        try:
            pid = WC.iniciar()
        except OSError as exc:
            E.erro(self, f"Não foi possível iniciar o Worker: {exc}", "Worker")
            return
        self.lb_worker.configure(text=f"Iniciando o Worker (PID {pid})…")
        self.after(4000, self.atualizar)

    def parar_worker(self):
        import worker_controle as WC
        if E.confirmar(self, "Parar o Worker", "Parar o Worker? As automações e as respostas do agente ficam suspensas "
                                               "até ele ser iniciado novamente."):
            WC.parar()
            self.after(3000, self.atualizar)

    def abrir_logs(self):
        import os
        import worker
        os.makedirs(worker.LOG_DIR, exist_ok=True)
        E.abrir_no_sistema(worker.LOG_DIR)

    def _autoiniciar(self):
        import worker_controle as WC
        try:
            WC.definir_autoiniciar(self.var_auto.get())
        except OSError as exc:
            self.var_auto.set(False)
            E.erro(self, str(exc), "Worker")

    def _com_app(self):
        A.salvar("worker_iniciar_com_app", "1" if self.var_com_app.get() else "0")

    def _salvar_intervalos(self):
        limites = {"worker_ciclo_s": (30, 3600), "worker_fila_s": (5, 600), "pausa_entre_monitores_s": (0, 600)}
        for k, v in self.vars_int.items():
            try:
                n = int(v.get())
            except ValueError:
                E.erro(self, "Informe números inteiros.", "Worker")
                return
            lo, hi = limites[k]
            if not lo <= n <= hi:
                E.erro(self, f"Valor fora do intervalo permitido ({lo} a {hi}).", "Worker")
                return
            A.salvar(k, n)
        E.info(self, "Intervalos salvos. Valem a partir da próxima inicialização do Worker.", "Worker")

    def destroy(self):
        if self._timer:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
        super().destroy()


PERIODOS = (("Hoje", 0), ("Últimos 7 dias", 7), ("Últimos 30 dias", 30), ("Últimos 90 dias", 90), ("Todo o período", None))


class TabelaExecucoes(tk.Frame):
    """Histórico das execuções (com filtros por período, automação e situação)."""

    def __init__(self, pai, filtros=False):
        super().__init__(pai, bg=FUNDO)
        U.estilos(self)
        self._mids = {}
        if filtros:
            bar = tk.Frame(self, bg=FUNDO)
            bar.pack(fill="x", pady=(0, 8))
            tk.Label(bar, text="Período", bg=FUNDO, fg=SUAVE, font=(FONTE, 9)).pack(side="left")
            self.var_per = tk.StringVar(value="Últimos 30 dias")
            cb = ttk.Combobox(bar, textvariable=self.var_per, values=[p for p, _ in PERIODOS], width=16,
                              state="readonly")
            cb.pack(side="left", padx=(6, 14))
            cb.bind("<<ComboboxSelected>>", lambda e: self.carregar())
            tk.Label(bar, text="Automação", bg=FUNDO, fg=SUAVE, font=(FONTE, 9)).pack(side="left")
            self.var_aut = tk.StringVar(value="Todas")
            self.cb_aut = ttk.Combobox(bar, textvariable=self.var_aut, width=28, state="readonly")
            self.cb_aut.pack(side="left", padx=(6, 14))
            self.cb_aut.bind("<<ComboboxSelected>>", lambda e: self.carregar())
            tk.Label(bar, text="Status", bg=FUNDO, fg=SUAVE, font=(FONTE, 9)).pack(side="left")
            self.var_st = tk.StringVar(value="Todos")
            cb = ttk.Combobox(bar, textvariable=self.var_st, values=["Todos"] + list(A.NOME_STATUS_EXEC.values()),
                              width=14, state="readonly")
            cb.pack(side="left", padx=(6, 0))
            cb.bind("<<ComboboxSelected>>", lambda e: self.carregar())
            self.lb_total = tk.Label(bar, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9))
            self.lb_total.pack(side="right")
        self.filtros = filtros
        caixa = U.caixa(self)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("mon", "Automação", 180, "w"), ("ini", "Início", 128, "center"),
                                      ("fim", "Fim", 128, "center"), ("dur", "Duração", 66, "center"),
                                      ("fonte", "Fonte", 150, "center"), ("enc", "Registros", 70, "center"),
                                      ("nov", "Novas", 55, "center"), ("desc", "Descart.", 65, "center"),
                                      ("ia", "Análises IA", 80, "center"), ("not", "Notific.", 65, "center"),
                                      ("fal", "Falhas", 55, "center"), ("st", "Status", 95, "center"),
                                      ("orig", "Origem", 70, "center"), ("msg", "Mensagem", 360, "w")), 13)
        f.pack(fill="both", expand=True, padx=1, pady=1)

    def filtrar_automacao(self, mid):
        if self.filtros:
            m = A.monitor(mid)
            if m:
                self._atualizar_lista()
                self.var_aut.set(m["nome"])
        self.carregar()

    def _atualizar_lista(self):
        self._mids = {m["nome"]: m["id"] for m in A.monitores()}
        self.cb_aut.configure(values=["Todas"] + list(self._mids))

    def carregar(self):
        kw = {"limite": 500}
        if self.filtros:
            self._atualizar_lista()
            dias = dict(PERIODOS).get(self.var_per.get())
            if dias is not None:
                from datetime import timedelta
                kw["desde"] = (datetime.now() - timedelta(days=dias)).strftime("%Y-%m-%d")
            if self.var_aut.get() != "Todas":
                kw["monitor_id"] = self._mids.get(self.var_aut.get(), -1)
            if self.var_st.get() != "Todos":
                kw["status"] = next((k for k, v in A.NOME_STATUS_EXEC.items() if v == self.var_st.get()), None)
        tv = self.tv
        tv.delete(*tv.get_children())
        lista = A.execucoes(**kw)
        for e in lista:
            dur = f"{e['duracao_ms'] / 1000:.1f} s" if e["duracao_ms"] is not None else ""
            fonte = e.get("fonte") or ("cache" if e["do_cache"] else ("API" if e["status"] == "concluida" else ""))
            num = lambda k: "" if e.get(k) is None else e[k]  # noqa: E731
            tv.insert("", "end", values=(e["monitor_nome"] or "", U.data_br(e["iniciada_em"]),
                                         U.data_br(e["concluida_em"]), dur, fonte, num("encontrados"), num("novos"),
                                         num("descartados"), num("analises_ia"), num("notificacoes"), num("falhas"),
                                         A.NOME_STATUS_EXEC.get(e["status"], e["status"]), e["origem"],
                                         e["mensagem"] or ""),
                      tags=("falha",) if e["status"] in ("falha", "interrompida") else
                      (("suave",) if e["status"] == "ignorada" else ()))
        if self.filtros:
            self.lb_total.configure(text=f"{len(lista)} execução(ões)")


class TabelaOportunidades(tk.Frame):
    """Oportunidades identificadas pelas automações (dados oficiais do Radar + compatibilidade)."""

    def __init__(self, pai):
        super().__init__(pai, bg=FUNDO)
        U.estilos(self)
        caixa = U.caixa(self)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("quando", "Identificada em", 120, "center"), ("aut", "Automação", 170, "w"),
                                      ("cls", "Classificação", 165, "w"), ("pt", "Compat.", 64, "center"),
                                      ("obj", "Objeto", 300, "w"), ("org", "Órgão", 190, "w"),
                                      ("mun", "Município/UF", 150, "w"), ("valor", "Valor estimado", 120, "e"),
                                      ("nc", "Nº de controle PNCP", 210, "w")), 14)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        tk.Label(self, text="Duplo clique abre o edital no PNCP. Valores são os estimados pelo órgão (não são custos de "
                            "aquisição). A decisão de participar é sempre sua.", bg=FUNDO, fg=SUAVE,
                 font=(FONTE, 9), anchor="w").pack(fill="x", pady=(6, 0))
        self.tv.bind("<Double-1>", self._abrir)

    def carregar(self):
        tv = self.tv
        tv.delete(*tv.get_children())
        for o in A.oportunidades(limite=500):
            _, rot = A.classificar(o.get("pontuacao"))
            mun = "/".join(x for x in (o.get("municipio"), o.get("uf")) if x)
            tv.insert("", "end", iid=f"{o['monitor_id']}|{o['numero_controle']}", values=(
                U.data_br(o.get("primeira_vez")), o.get("automacao") or "", rot,
                "" if o.get("pontuacao") is None else o["pontuacao"], (o.get("objeto") or "")[:200],
                o.get("orgao") or "", mun, _fmt_moeda(o.get("valor_estimado")) or "sigiloso / não informado",
                o["numero_controle"]))

    def _abrir(self, _=None):
        s = self.tv.selection()
        if not s:
            return
        import automacao
        nc = s[0].split("|", 1)[1]
        link = automacao.link_edital({"numero_controle": nc})
        if link:
            import webbrowser
            webbrowser.open(link)


# ==========================================================================
# Execução manual com barra de progresso
# ==========================================================================

class DialogoProgresso(E.Dialogo):
    """Executa a automação numa thread; o progresso real chega por uma fila lida com after()."""

    def __init__(self, master, mid, ao_concluir=None):
        import queue
        import threading
        m = A.monitor(mid)
        super().__init__(master, "Executar automação", 560, 330)
        U.estilos(self)
        self.ao_concluir, self.fila, self.fim = ao_concluir, queue.Queue(), False
        self.protocol("WM_DELETE_WINDOW", self._fechar)
        self.bind("<Escape>", lambda e: self._fechar())
        c = tk.Frame(self, bg=BRANCO, padx=22, pady=18, highlightbackground="#E2E8F0", highlightthickness=1)
        c.pack(fill="both", expand=True, padx=14, pady=14)
        tk.Label(c, text=m["nome"], bg=BRANCO, fg=TEXTO, font=(FONTE, 13, "bold"), anchor="w").pack(fill="x")
        self.lb_etapa = tk.Label(c, text="Preparando…", bg=BRANCO, fg="#475569", font=(FONTE, 10), anchor="w")
        self.lb_etapa.pack(fill="x", pady=(4, 10))
        lin = tk.Frame(c, bg=BRANCO)
        lin.pack(fill="x")
        self.var_pct = tk.DoubleVar(value=0)
        ttk.Style(self).configure("Verde.Horizontal.TProgressbar", background=VERDE, troughcolor="#E2E8F0",
                                  bordercolor="#E2E8F0", lightcolor=VERDE, darkcolor=VERDE, thickness=14)
        ttk.Progressbar(lin, variable=self.var_pct, maximum=100, style="Verde.Horizontal.TProgressbar").pack(
            side="left", fill="x", expand=True)
        self.lb_pct = tk.Label(lin, text="0%", bg=BRANCO, fg=TEXTO, font=(FONTE, 11, "bold"), width=6, anchor="e")
        self.lb_pct.pack(side="left")
        grade = tk.Frame(c, bg=BRANCO)
        grade.pack(fill="x", pady=(14, 0))
        self.campos = {}
        for i, (k, rot) in enumerate((("fonte", "Fonte"), ("pagina", "Página"), ("registros", "Registros"),
                                      ("tempo", "Tempo decorrido"), ("compativeis", "Oportunidades compatíveis"))):
            tk.Label(grade, text=rot, bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).grid(row=i // 2, column=(i % 2) * 2,
                                                                                sticky="w", pady=2)
            v = tk.Label(grade, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold"))
            v.grid(row=i // 2, column=(i % 2) * 2 + 1, sticky="w", padx=(8, 24))
            self.campos[k] = v
        rod = tk.Frame(self, bg=FUNDO)
        rod.pack(fill="x", padx=14, pady=(0, 12))
        self.bt = ttk.Button(rod, text="Executar em segundo plano", style="Claro.TButton", command=self._fechar)
        self.bt.pack(side="right")
        self.lb_rodape = tk.Label(rod, text="A tela continua respondendo durante a consulta.", bg=FUNDO, fg=SUAVE,
                                  font=(FONTE, 9))
        self.lb_rodape.pack(side="left")
        self.mostrar()

        import automacao

        def rodar():
            try:
                r = automacao.executar_monitor(mid, "manual", progresso=lambda d: self.fila.put(("p", d)))
                self.fila.put(("fim", r))
            except Exception as exc:  # noqa: BLE001
                self.fila.put(("erro", exc))
        threading.Thread(target=rodar, daemon=True, name=f"automacao-{mid}").start()
        self.after(120, self._ler)

    def _mostrar(self, d: dict):
        pct = d.get("percentual") or 0
        self.var_pct.set(pct)
        self.lb_pct.configure(text=f"{pct:.0f}%")
        if d.get("etapa"):
            self.lb_etapa.configure(text=d["etapa"])
        self.campos["fonte"].configure(text=d.get("fonte") or "—")
        pg, tot = d.get("pagina"), d.get("total_paginas")
        self.campos["pagina"].configure(text=f"{pg} de {tot}" if pg and tot else (str(pg) if pg else "—"))
        self.campos["registros"].configure(text=str(d.get("registros") or 0))
        s = int(d.get("decorrido") or 0)
        self.campos["tempo"].configure(text=f"{s // 60:02d}:{s % 60:02d}")
        comp = d.get("compativeis")
        self.campos["compativeis"].configure(text="—" if comp is None else str(comp))

    def _ler(self):
        import queue
        try:
            while True:
                tipo, valor = self.fila.get_nowait()
                if tipo == "p":
                    self._mostrar(valor)
                    continue
                self.fim = True
                if tipo == "fim":
                    ok = valor.get("status") in ("concluida", "ignorada")
                    if ok:
                        self.var_pct.set(100)
                        self.lb_pct.configure(text="100%")
                    self.lb_etapa.configure(text=f"{A.NOME_STATUS_EXEC.get(valor.get('status'), valor.get('status'))}: "
                                                 f"{valor.get('mensagem', '')}", wraplength=500, justify="left",
                                            fg=TEXTO if ok else U.CRITICO)
                else:
                    self.lb_etapa.configure(text=f"Falha: {valor}", fg=U.CRITICO, wraplength=500, justify="left")
                self.bt.configure(text="Fechar", style="Verde.TButton")
                self.lb_rodape.configure(text="Resultado gravado no histórico.")
                if self.ao_concluir:
                    try:
                        self.ao_concluir()
                    except tk.TclError:
                        pass
                return
        except queue.Empty:
            pass
        except tk.TclError:
            return
        try:
            self.after(150, self._ler)
        except tk.TclError:
            pass

    def _fechar(self):
        # a execução continua na thread (o resultado vai para o histórico); a janela só deixa de acompanhar
        if not self.fim and self.ao_concluir:
            self.master.after(3000, lambda: _seguro(self.ao_concluir))
        self.destroy()


def _seguro(f):
    try:
        f()
    except tk.TclError:
        pass


# ==========================================================================
# Cadastro de automação (página no padrão do mockup)
# ==========================================================================

FUSOS = (("America/Cuiaba", "Cuiabá (MT/MS) — UTC−4"), ("America/Sao_Paulo", "Brasília — UTC−3"),
         ("America/Manaus", "Manaus (AM) — UTC−4"), ("America/Porto_Velho", "Porto Velho (RO) — UTC−4"),
         ("America/Rio_Branco", "Rio Branco (AC) — UTC−5"), ("America/Belem", "Belém (PA/AP) — UTC−3"),
         ("America/Fortaleza", "Fortaleza (NE) — UTC−3"), ("America/Noronha", "Fernando de Noronha — UTC−2"),
         ("", "Relógio do computador"))
BRASIL = "Brasil inteiro"
NOVO_PADRAO = {"frequencia": "60", "dias_semana": "0,1,2,3,4", "fontes": "ambas", "notificar_whatsapp": 1,
               "notificar_painel": 1, "analise_ia": 0, "pontuacao_minima": 0, "status": "ativo", "hora_inicio": "07:00",
               "hora_fim": "19:00", "operador": "ou", "regra_exclusao": "prioritaria", "prioridade": "media",
               "incluir_sigiloso": 1, "dias_encerramento": 3, "modo_envio": "imediato", "fuso": A.FUSO_PADRAO,
               "tipos_notificacao": A.TIPOS_PADRAO, "acoes": "registrar_radar,whatsapp", "municipios": "[]"}


class CadastroAutomacao(tk.Frame):
    def __init__(self, master, mid, ao_fechar):
        super().__init__(master, bg=FUNDO)
        U.estilos(self)
        self.mid, self.ao_fechar = mid, ao_fechar
        m = A.monitor(mid) if mid else dict(NOVO_PADRAO)
        self._mun_cache = {}

        topo = tk.Frame(self, bg=FUNDO, padx=10)
        topo.pack(fill="x", pady=(12, 6))
        tit = tk.Frame(topo, bg=FUNDO)
        tit.pack(side="left")
        tk.Label(tit, text="Editar automação" if mid else "Cadastro de automação", bg=FUNDO, fg=TEXTO,
                 font=(FONTE, 17, "bold")).pack(anchor="w")
        tk.Label(tit, text="Configure uma automação para monitorar licitações, analisar com IA e enviar alertas pelo "
                           "WhatsApp.", bg=FUNDO, fg="#475569", font=(FONTE, 11)).pack(anchor="w")
        dir_ = tk.Frame(topo, bg=FUNDO)
        dir_.pack(side="right")
        import automacao_modelos as MOD
        self.MOD = MOD
        tk.Label(dir_, text="Usar modelo", bg=FUNDO, fg=SUAVE, font=(FONTE, 9)).pack(anchor="w")
        self.var_modelo = tk.StringVar()
        cb = ttk.Combobox(dir_, textvariable=self.var_modelo, values=MOD.nomes(), width=34, state="readonly")
        cb.pack()
        cb.bind("<<ComboboxSelected>>", self._usar_modelo)

        rod = tk.Frame(self, bg=FUNDO, padx=10)
        rod.pack(side="bottom", fill="x", pady=(6, 12))
        ttk.Button(rod, text="Salvar automação", style="Verde.TButton", command=self.salvar).pack(side="right")
        ttk.Button(rod, text="Cancelar", style="Claro.TButton", command=self.cancelar).pack(side="right", padx=8)
        tk.Label(rod, text="Nenhum lance, proposta ou importação é feito automaticamente.", bg=FUNDO, fg=SUAVE,
                 font=(FONTE, 9)).pack(side="left")

        area = U.AreaRolavel(self, largura_min=980)
        area.pack(fill="both", expand=True, padx=(22, 8))
        c = area.corpo
        c.configure(padx=0, pady=4)
        c.columnconfigure(0, weight=1, uniform="m")
        c.columnconfigure(1, weight=1, uniform="m")
        self._montar(c)
        self.preencher(m)

    # ------------------------------------------------------------------ montagem
    def _card(self, c, linha, col, titulo, icone, obrig=False, span=1):
        card, b, cab = U.cartao(c, titulo, icone, compacto=True, obrigatorio=obrig)
        card.grid(row=linha, column=col, columnspan=span, sticky="nsew",
                  padx=(0, 7) if col == 0 and span == 1 else (7, 0) if span == 1 else 0, pady=(0, 12))
        return b, cab

    def _montar(self, c):
        def lbl(pai, t, quebra=False):
            """Rótulo em cinza; com quebra=True (dicas longas, sempre com fill="x") quebra conforme a largura."""
            r = tk.Label(pai, text=t, bg=BRANCO, fg=SUAVE, font=(FONTE, 9), anchor="w", justify="left")
            if quebra:
                r.bind("<Configure>", lambda e: r.configure(wraplength=max(160, e.width - 4)))
            return r

        # ---- dados da automação + "Como funciona?"
        b, _ = self._card(c, 0, 0, "Dados da automação", "raio", span=2)
        b.columnconfigure(0, weight=3)
        b.columnconfigure(1, weight=2)
        esq = tk.Frame(b, bg=BRANCO)
        esq.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        esq.columnconfigure(0, weight=1)
        esq.columnconfigure(1, weight=1)
        lin = tk.Frame(esq, bg=BRANCO)
        lin.grid(row=0, column=0, columnspan=2, sticky="ew")
        tk.Label(lin, text="Nome da automação", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold")).pack(side="left")
        tk.Label(lin, text="*", bg=BRANCO, fg=U.CRITICO, font=(FONTE, 10, "bold")).pack(side="left")
        self.var_nome = tk.StringVar()
        ttk.Entry(esq, textvariable=self.var_nome, font=(FONTE, 11)).grid(row=1, column=0, columnspan=2, sticky="ew",
                                                                          pady=(2, 8))
        lbl(esq, "Descrição").grid(row=2, column=0, columnspan=2, sticky="w")
        self.var_desc = tk.StringVar()
        ttk.Entry(esq, textvariable=self.var_desc).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(2, 8))
        lbl(esq, "Categoria").grid(row=4, column=0, sticky="w")
        lbl(esq, "Prioridade").grid(row=4, column=1, sticky="w", padx=(10, 0))
        self.var_cat = tk.StringVar()
        cats = sorted({x["categoria"] for x in self.MOD.MODELOS} | {m.get("categoria") for m in A.monitores()
                                                                    if m.get("categoria")})
        ttk.Combobox(esq, textvariable=self.var_cat, values=cats).grid(row=5, column=0, sticky="ew", pady=(2, 8))
        self.var_prio = tk.StringVar()
        ttk.Combobox(esq, textvariable=self.var_prio, values=[t for _, t in A.PRIORIDADES], state="readonly").grid(
            row=5, column=1, sticky="ew", padx=(10, 0), pady=(2, 8))
        st = tk.Frame(esq, bg=BRANCO)
        st.grid(row=6, column=0, columnspan=2, sticky="w")
        self.var_ativo = tk.BooleanVar(value=True)
        U.Interruptor(st, self.var_ativo, self._rotulo_ativo).pack(side="left")
        self.lb_ativo = tk.Label(st, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10))
        self.lb_ativo.pack(side="left", padx=8)
        info = tk.Frame(b, bg="#ECFDF5", highlightbackground="#A7F3D0", highlightthickness=1, padx=14, pady=10)
        info.grid(row=0, column=1, sticky="nsew")
        tk.Label(info, text="ⓘ  Como funciona?", bg="#ECFDF5", fg="#065F46", font=(FONTE, 10, "bold")).pack(anchor="w")
        tk.Label(info, text="1. O Worker consulta o PNCP e o Compras.gov.br na frequência escolhida, reaproveitando o "
                            "cache do Radar.\n2. Os filtros abaixo selecionam as licitações; a IA (opcional) pontua a "
                            "compatibilidade de 0 a 100.\n3. Os alertas vão apenas para os números autorizados, "
                            "imediatamente ou nos horários de envio.\n4. Nada é importado, cotado ou enviado ao órgão "
                            "sem a sua confirmação.", bg="#ECFDF5", fg="#065F46", font=(FONTE, 9), justify="left",
                 wraplength=360, anchor="w").pack(anchor="w", pady=(4, 0))

        # ---- palavras
        b, cab = self._card(c, 1, 0, "Palavras-chave de inclusão", "raio", obrig=True)
        self.ch_inc = U.Chips(b, "verde", "Digite uma palavra e pressione Enter")
        self.ch_inc.pack(fill="x")
        lo = tk.Frame(b, bg=BRANCO)
        lo.pack(fill="x", pady=(8, 0))
        lbl(lo, "Regra:").pack(side="left")
        self.var_oper = tk.StringVar()
        ttk.Combobox(lo, textvariable=self.var_oper, values=[t for _, t in A.OPERADORES], state="readonly",
                     width=36).pack(side="left", padx=6)
        # v2.9: produtos do Radar › Monitoramento de itens (cadastro único: sem duplicar palavras-chave)
        lp = tk.Frame(b, bg=BRANCO)
        lp.pack(fill="x", pady=(10, 0))
        lp.columnconfigure(1, weight=1)
        lbl(lp, "Produtos monitorados").grid(row=0, column=0, sticky="w")
        prods = [(p["id"], p["nome"] + ("" if p["ativo"] else " (inativo)")) for p in RI.produtos()]
        self.ms_prod = U.MultiSelecao(lp, prods, vazio="Nenhum (somente palavras-chave)" if prods else
                                      "Nenhum produto cadastrado", largura=34)
        self.ms_prod.grid(row=0, column=1, sticky="ew", padx=6)
        lbl(lp, "Pesquisar em").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.var_pesq = tk.StringVar(value=dict(RI.MODOS)["objeto"])
        ttk.Combobox(lp, textvariable=self.var_pesq, values=[t for _, t in RI.MODOS], state="readonly",
                     width=34).grid(row=1, column=1, sticky="w", padx=6, pady=(6, 0))
        lbl(b, "Cadastre os produtos em Radar Licitei › Configurações › Monitoramento de itens. Na pesquisa pelos "
               "itens, a licitação não é descartada só porque o objeto não cita o produto.", True).pack(
            fill="x", pady=(4, 0))
        b, cab = self._card(c, 1, 1, "Palavras-chave de exclusão", "escudo")
        self.ch_exc = U.Chips(b, "vermelho", "Digite uma palavra e pressione Enter")
        self.ch_exc.pack(fill="x")
        lo = tk.Frame(b, bg=BRANCO)
        lo.pack(fill="x", pady=(8, 0))
        lbl(lo, "Regra:").pack(side="left")
        self.var_regra = tk.StringVar()
        ttk.Combobox(lo, textvariable=self.var_regra, values=[t for _, t in A.REGRAS_EXCLUSAO], state="readonly",
                     width=40).pack(side="left", padx=6)

        # ---- local
        b, _ = self._card(c, 2, 0, "Estados", "camadas", obrig=True)
        opcoes = [BRASIL] + [f"Região {r}" for r in A.REGIOES] + list(A.UFS)
        self.ch_uf = U.Chips(b, "azul", opcoes=opcoes, livre=False, validar=self._valida_local,
                             ao_mudar=self._locais_mudaram, largura_entrada=30)
        self.ch_uf.pack(fill="x")
        self.lb_uf = lbl(b, "", True)
        self.lb_uf.pack(fill="x", pady=(6, 0))
        b, _ = self._card(c, 2, 1, "Municípios", "camadas")
        self.ch_mun = U.Chips(b, "azul", opcoes=[], livre=False, validar=self._valida_mun, largura_entrada=30)
        self.ch_mun.pack(fill="x")
        self.lb_mun = lbl(b, "", True)
        self.lb_mun.pack(fill="x", pady=(6, 0))

        # ---- modalidade / situação / valores
        b, _ = self._card(c, 3, 0, "Modalidade e situação", "camadas", obrig=True)
        lbl(b, "Modalidades (nenhuma marcada = todas)").pack(anchor="w")
        self.ms_mod = U.MultiSelecao(b, sorted(R.MODALIDADES_PNCP.items(), key=lambda x: x[1]), vazio="Todas as "
                                     "modalidades", largura=44)
        self.ms_mod.pack(fill="x", pady=(2, 8))
        lbl(b, "Situação da licitação (nenhuma marcada = todas)").pack(anchor="w")
        self.ms_sit = U.MultiSelecao(b, A.SITUACOES, vazio="Todas as situações", largura=44)
        self.ms_sit.pack(fill="x", pady=(2, 0))
        b, _ = self._card(c, 3, 1, "Valor da contratação (R$)", "escudo")
        g = tk.Frame(b, bg=BRANCO)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)
        lbl(g, "Valor mínimo").grid(row=0, column=0, sticky="w")
        lbl(g, "Valor máximo").grid(row=0, column=1, sticky="w", padx=(10, 0))
        self.var_vmin, self.var_vmax = tk.StringVar(), tk.StringVar()
        ttk.Entry(g, textvariable=self.var_vmin).grid(row=1, column=0, sticky="ew", pady=(2, 6))
        ttk.Entry(g, textvariable=self.var_vmax).grid(row=1, column=1, sticky="ew", padx=(10, 0), pady=(2, 6))
        lbl(g, "Mínimo de itens").grid(row=2, column=0, sticky="w")
        lbl(g, "Prazo mínimo restante (dias)").grid(row=2, column=1, sticky="w", padx=(10, 0))
        self.var_itens, self.var_prazo = tk.StringVar(), tk.StringVar()
        ttk.Entry(g, textvariable=self.var_itens).grid(row=3, column=0, sticky="ew", pady=(2, 6))
        ttk.Entry(g, textvariable=self.var_prazo).grid(row=3, column=1, sticky="ew", padx=(10, 0), pady=(2, 6))
        self.var_sig = tk.BooleanVar(value=True)
        ttk.Checkbutton(b, text="Incluir licitações com valor sigiloso ou não informado", variable=self.var_sig,
                        style="Branco.TCheckbutton").pack(anchor="w")
        lbl(b, "Valores vazios = sem limite. O mínimo de itens só é aplicado quando os itens já são conhecidos.",
            quebra=True).pack(fill="x", pady=(2, 0))

        # ---- fonte / frequência
        b, _ = self._card(c, 4, 0, "Fonte de dados", "servidor", obrig=True)
        self.var_pncp, self.var_compras = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(b, text="PNCP — Portal Nacional de Contratações Públicas", variable=self.var_pncp,
                        style="Branco.TCheckbutton").pack(anchor="w")
        ttk.Checkbutton(b, text="Compras.gov.br — Dados Abertos", variable=self.var_compras,
                        style="Branco.TCheckbutton").pack(anchor="w")
        lbl(b, "Usa o mesmo motor do Radar Licitei (cache, paginação, novas tentativas e remoção de duplicadas).",
            quebra=True).pack(fill="x", pady=(6, 0))
        b, _ = self._card(c, 4, 1, "Frequência de busca", "relogio", obrig=True)
        g = tk.Frame(b, bg=BRANCO)
        g.pack(fill="x")
        g.columnconfigure(0, weight=1)
        g.columnconfigure(1, weight=1)
        self.var_freq = tk.StringVar()
        cbf = ttk.Combobox(g, textvariable=self.var_freq, values=[t for _, t in A.FREQUENCIAS], state="readonly")
        cbf.grid(row=0, column=0, sticky="ew")
        cbf.bind("<<ComboboxSelected>>", lambda e: self._freq_mudou())
        self.var_hor = tk.StringVar()
        self.ent_hor = ttk.Entry(g, textvariable=self.var_hor)
        self.ent_hor.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        self.lb_hor = lbl(g, "Horários (ex.: 08:00, 13:30)")
        self.lb_hor.grid(row=1, column=1, sticky="w", padx=(10, 0))
        hf = tk.Frame(b, bg=BRANCO)
        hf.pack(fill="x", pady=(8, 0))
        lbl(hf, "Funcionamento das").pack(side="left")
        self.var_hi, self.var_hf = tk.StringVar(), tk.StringVar()
        ttk.Entry(hf, textvariable=self.var_hi, width=6).pack(side="left", padx=4)
        lbl(hf, "às").pack(side="left")
        ttk.Entry(hf, textvariable=self.var_hf, width=6).pack(side="left", padx=4)
        ff = tk.Frame(b, bg=BRANCO)
        ff.pack(fill="x", pady=(8, 0))
        lbl(ff, "Fuso horário").pack(side="left", padx=(0, 6))
        self.var_fuso = tk.StringVar()
        ttk.Combobox(ff, textvariable=self.var_fuso, values=[t for _, t in FUSOS], state="readonly", width=30).pack(
            side="left")
        df = tk.Frame(b, bg=BRANCO)
        df.pack(fill="x", pady=(6, 0))
        self.vars_dia = []
        for d in A.DIAS:
            v = tk.BooleanVar()
            self.vars_dia.append(v)
            ttk.Checkbutton(df, text=d, variable=v, style="Branco.TCheckbutton").pack(side="left")

        # ---- envio / destinatários
        b, _ = self._card(c, 5, 0, "Horários de envio", "sino", obrig=True)
        self.ch_envio = U.Chips(b, "azul", "Ex.: 08:00 e Enter", validar=self._valida_hora)
        self.ch_envio.pack(fill="x")
        lo = tk.Frame(b, bg=BRANCO)
        lo.pack(fill="x", pady=(8, 0))
        lbl(lo, "Envio:").pack(side="left")
        self.var_modo = tk.StringVar()
        ttk.Combobox(lo, textvariable=self.var_modo, values=[t for _, t in A.MODOS_ENVIO], state="readonly",
                     width=34).pack(side="left", padx=6)
        lbl(b, "A busca segue a frequência; no modo agrupado os avisos saem nos horários acima (alta prioridade sai "
               "na hora).", quebra=True).pack(fill="x", pady=(6, 0))
        b, _ = self._card(c, 5, 1, "Destinatários do WhatsApp", "whatsapp", obrig=True)
        self._dest = {}
        try:
            import whatsapp_api as W
            import whatsapp_dados as WD
            for a in WD.autorizados(True):
                if a["receber_alertas"]:
                    self._dest[a["numero"]] = f"{W.formatar_numero(a['numero'])}" + (f" · {a['nome']}" if a["nome"]
                                                                                     else "")
        except Exception:  # noqa: BLE001
            pass
        self.ch_dest = U.Chips(b, "verde", opcoes=list(self._dest.values()), livre=False,
                               validar=self._valida_dest, largura_entrada=34)
        self.ch_dest.pack(fill="x")
        lbl(b, "Somente números autorizados no WhatsApp Connect (nenhum = todos os autorizados a receber alertas)."
            if self._dest else "Nenhum número autorizado: cadastre em WhatsApp Connect › Números autorizados.",
            quebra=True).pack(fill="x", pady=(6, 0))
        self.var_wpp = tk.BooleanVar()
        ttk.Checkbutton(b, text="Enviar alertas pelo WhatsApp", variable=self.var_wpp,
                        style="Branco.TCheckbutton").pack(anchor="w", pady=(4, 0))
        self.var_painel = tk.BooleanVar()
        ttk.Checkbutton(b, text="Mostrar alertas no Dashboard", variable=self.var_painel,
                        style="Branco.TCheckbutton").pack(anchor="w")

        # ---- IA / notificações e ações
        b, _ = self._card(c, 6, 0, "Análise IA", "robo")
        lin = tk.Frame(b, bg=BRANCO)
        lin.pack(fill="x")
        self.var_ia = tk.BooleanVar()
        U.Interruptor(lin, self.var_ia, self._rotulo_ia).pack(side="left")
        self.lb_ia = tk.Label(lin, text="", bg=BRANCO, fg=TEXTO, font=(FONTE, 10, "bold"))
        self.lb_ia.pack(side="left", padx=8)
        tk.Label(b, text="Avalia compatibilidade com o portfólio, localização, valor, exigências técnicas, prazo de "
                         "entrega, instalação e riscos, usando os provedores de IA configurados (com fallback). A IA "
                         "não inventa custos, valores ou margens: sem dados financeiros a análise é preliminar.",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 9), wraplength=430, justify="left", anchor="w").pack(
            fill="x", pady=(6, 6))
        pf = tk.Frame(b, bg=BRANCO)
        pf.pack(fill="x")
        lbl(pf, "Pontuação mínima (0–100):").pack(side="left")
        self.var_pont = tk.StringVar()
        ttk.Spinbox(pf, from_=0, to=100, increment=5, textvariable=self.var_pont, width=5).pack(side="left", padx=6)
        tk.Label(b, text="80–100 alta prioridade · 60–79 interessante · 40–59 necessita avaliação · 0–39 baixa",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w").pack(fill="x", pady=(4, 0))
        b, _ = self._card(c, 6, 1, "Notificações e ações automáticas", "sino")
        g = tk.Frame(b, bg=BRANCO)
        g.pack(fill="x")
        self.vars_tipo = {}
        for i, (k, t) in enumerate(A.TIPOS_NOTIFICACAO):
            v = tk.BooleanVar()
            self.vars_tipo[k] = v
            ttk.Checkbutton(g, text=t, variable=v, style="Branco.TCheckbutton").grid(row=i // 2, column=i % 2,
                                                                                    sticky="w", padx=(0, 10))
        de = tk.Frame(b, bg=BRANCO)
        de.pack(fill="x", pady=(4, 6))
        lbl(de, "Encerramento próximo: avisar").pack(side="left")
        self.var_denc = tk.StringVar()
        ttk.Spinbox(de, from_=1, to=60, textvariable=self.var_denc, width=4).pack(side="left", padx=4)
        lbl(de, "dia(s) antes").pack(side="left")
        tk.Frame(b, bg="#E2E8F0", height=1).pack(fill="x", pady=4)
        g = tk.Frame(b, bg=BRANCO)
        g.pack(fill="x")
        self.vars_acao = {}
        visiveis = [(k, t) for k, t in A.ACOES if k not in ("analisar_ia", "whatsapp")]
        for i, (k, t) in enumerate(visiveis):
            v = tk.BooleanVar()
            self.vars_acao[k] = v
            cbx = ttk.Checkbutton(g, text=t, variable=v, style="Branco.TCheckbutton")
            cbx.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 10))
            if k == "registrar_radar":
                v.set(True)
                cbx.state(["disabled"])

    # ------------------------------------------------------------------ validações dos chips
    def _valida_local(self, texto):
        t = texto.strip()
        if t == BRASIL:
            self.ch_uf.definir([])
            return None
        if t.startswith("Região "):
            return ("REG:" + t[7:], t) if t[7:] in A.REGIOES else None
        u = t.upper()
        return (u, u) if u in A.UFS else None

    def _locais_mudaram(self):
        ufs = self._ufs_efetivas()
        self.lb_uf.configure(text="Sem estados = Brasil inteiro (uma consulta nacional)." if not ufs else
                             f"{len(ufs)} estado(s): " + ", ".join(ufs[:12]) + ("…" if len(ufs) > 12 else ""))
        # municípios fora dos estados escolhidos saem da seleção
        if ufs:
            manter = [(v, t) for v, t in self.ch_mun.itens if v["uf"] in ufs]
            if len(manter) != len(self.ch_mun.itens):
                self.ch_mun.definir(manter)
        self._carregar_municipios(ufs)

    def _ufs_efetivas(self):
        vals = self.ch_uf.valores()
        regs = ",".join(v[4:] for v in vals if v.startswith("REG:"))
        return A.ufs_efetivas({"ufs": ",".join(v for v in vals if not v.startswith("REG:")), "regioes": regs})

    def _carregar_municipios(self, ufs):
        import radar_dados as RD
        if not ufs or len(ufs) > 6:
            self.ch_mun.opcoes([])
            self.lb_mun.configure(text="Escolha até 6 estados para selecionar municípios. Nenhum município = todos.")
            return
        faltam = []
        for uf in ufs:
            if uf not in self._mun_cache:
                lst = RD.municipios(uf)
                if lst:
                    self._mun_cache[uf] = lst
                else:
                    faltam.append(uf)
        self._opcoes_mun(ufs)
        if faltam:
            self.lb_mun.configure(text="Baixando a lista oficial de municípios do IBGE: " + ", ".join(faltam) + "…")

            def baixar():
                out = {}
                for uf in faltam:
                    lst = R.municipios_ibge(R.ClienteHTTP(timeout=20), uf)
                    RD.salvar_municipios(uf, lst)
                    out[uf] = RD.municipios(uf)
                return out

            def ok(out):
                self._mun_cache.update(out)
                self._opcoes_mun(self._ufs_efetivas())

            def falha(exc):
                self.lb_mun.configure(text=f"Não foi possível baixar os municípios agora ({exc}). Tente novamente.")
            E.em_segundo_plano(self, baixar, ok, falha)

    def _opcoes_mun(self, ufs):
        nomes = [f"{x['nome']}/{x['uf']}" for uf in ufs for x in self._mun_cache.get(uf, [])]
        self.ch_mun.opcoes(nomes)
        self.lb_mun.configure(text="Nenhum município selecionado = todos os municípios dos estados escolhidos.")

    def _valida_mun(self, texto):
        nome, _, uf = texto.rpartition("/")
        for x in self._mun_cache.get(uf, []):
            if x["nome"] == nome:
                return {"uf": uf, "codigo": str(x["codigo"]), "nome": nome}, texto
        return None

    @staticmethod
    def _valida_hora(texto):
        h = A._horario(texto)
        return (h.strftime("%H:%M"), h.strftime("%H:%M")) if h else None

    def _valida_dest(self, texto):
        n = next((k for k, v in self._dest.items() if v == texto), None)
        return (n, texto) if n else None

    def _rotulo_ativo(self):
        self.lb_ativo.configure(text="Automação ativa" if self.var_ativo.get() else "Automação pausada (não executa)")

    def _rotulo_ia(self):
        self.lb_ia.configure(text="Ativada" if self.var_ia.get() else "Desativada",
                             fg=VERDE if self.var_ia.get() else SUAVE)

    def _freq_mudou(self):
        cod = next((k for k, t in A.FREQUENCIAS if t == self.var_freq.get()), "60")
        estado = "normal" if cod in ("diaria", "horarios") else "disabled"
        self.ent_hor.configure(state=estado)
        self.lb_hor.configure(text="Horário da busca diária" if cod == "diaria" else "Horários (ex.: 08:00, 13:30)")

    # ------------------------------------------------------------------ dados
    def preencher(self, m: dict):
        tx = lambda lista, k: dict(lista).get(k, k)  # noqa: E731
        self.var_nome.set(m.get("nome") or "")
        self.var_desc.set(m.get("descricao") or "")
        self.var_cat.set(m.get("categoria") or "")
        self.var_prio.set(tx(A.PRIORIDADES, m.get("prioridade") or "media"))
        self.var_ativo.set((m.get("status") or "ativo") == "ativo")
        self._rotulo_ativo()
        self.ch_inc.definir(A.lista_texto(m.get("palavras")))
        self.ch_exc.definir(A.lista_texto(m.get("excluir")))
        self.var_oper.set(tx(A.OPERADORES, m.get("operador") or "ou"))
        self.var_regra.set(tx(A.REGRAS_EXCLUSAO, m.get("regra_exclusao") or "prioritaria"))
        self.ms_prod.definir([int(x) for x in str(m.get("produtos") or "").split(",") if x.strip().isdigit()])
        self.var_pesq.set(tx(RI.MODOS, m.get("modo_pesquisa") or "objeto"))
        locais = [("REG:" + r, f"Região {r}") for r in (m.get("regioes") or "").split(",") if r]
        locais += [(u, u) for u in (m.get("ufs") or "").split(",") if u]
        self.ch_uf.definir(locais)
        mun = m.get("municipios") or "[]"
        mun = json.loads(mun) if isinstance(mun, str) else mun
        self._locais_mudaram()
        self.ch_mun.definir([({"uf": x["uf"], "codigo": str(x["codigo"]), "nome": x["nome"]},
                              f"{x['nome']}/{x['uf']}") for x in mun])
        self.ms_mod.definir([int(x) for x in (m.get("modalidades") or "").split(",") if x])
        self.ms_sit.definir([x for x in (m.get("situacoes") or "").split(",") if x])
        self.var_vmin.set(_fmt_moeda(m.get("valor_min")))
        self.var_vmax.set(_fmt_moeda(m.get("valor_max")))
        self.var_itens.set("" if m.get("min_itens") is None else str(m["min_itens"]))
        self.var_prazo.set("" if m.get("prazo_min_dias") is None else str(m["prazo_min_dias"]))
        self.var_sig.set(bool(m.get("incluir_sigiloso", 1)))
        fontes = m.get("fontes") or "ambas"
        self.var_pncp.set(fontes in ("ambas", "pncp"))
        self.var_compras.set(fontes in ("ambas", "compras"))
        self.var_freq.set(A.NOME_FREQ.get(m.get("frequencia") or "60", A.NOME_FREQ["60"]))
        self.var_hor.set(m.get("horarios") or "")
        self._freq_mudou()
        self.var_hi.set(m.get("hora_inicio") or "")
        self.var_hf.set(m.get("hora_fim") or "")
        fuso = m.get("fuso", A.FUSO_PADRAO)
        self.var_fuso.set(dict(FUSOS).get(fuso or "", fuso))
        dias = {int(x) for x in (m.get("dias_semana") or "").split(",") if x}
        for i, v in enumerate(self.vars_dia):
            v.set(i in dias)
        self.ch_envio.definir([h for h in (m.get("horarios_envio") or "").split(",") if h])
        self.var_modo.set(tx(A.MODOS_ENVIO, m.get("modo_envio") or "imediato"))
        dest = [n for n in (m.get("destinatarios") or "").split(",") if n]
        self.ch_dest.definir([(n, self._dest.get(n, n)) for n in dest])
        acoes = set((m.get("acoes") or "").split(","))
        self.var_wpp.set(bool(m.get("notificar_whatsapp")) or "whatsapp" in acoes)
        self.var_painel.set(bool(m.get("notificar_painel", 1)))
        self.var_ia.set(bool(m.get("analise_ia")) or "analisar_ia" in acoes)
        self._rotulo_ia()
        self.var_pont.set(str(m.get("pontuacao_minima") or 0))
        tipos = set((m.get("tipos_notificacao") or A.TIPOS_PADRAO).split(","))
        for k, v in self.vars_tipo.items():
            v.set(k in tipos)
        self.var_denc.set(str(m.get("dias_encerramento") or 3))
        for k, v in self.vars_acao.items():
            v.set(k == "registrar_radar" or k in acoes)

    def _usar_modelo(self, _=None):
        nome = self.var_modelo.get()
        if not nome:
            return
        if self.var_nome.get().strip() and not E.confirmar(
                self, "Usar modelo", f"Preencher o formulário com o modelo “{nome}”? Os campos atuais serão "
                                     "substituídos (nada é salvo até você clicar em Salvar automação)."):
            return
        m = self.MOD.modelo(nome)
        self.preencher(m)

    def dados(self) -> dict:
        rev = lambda lista, t, padrao: next((k for k, x in lista if x == t), padrao)  # noqa: E731
        vals = self.ch_uf.valores()
        fontes = "ambas" if self.var_pncp.get() and self.var_compras.get() else \
            "pncp" if self.var_pncp.get() else "compras" if self.var_compras.get() else ""
        if not fontes:
            raise A.ErroMonitor("Escolha ao menos uma fonte de dados (PNCP e/ou Compras.gov.br).")
        acoes = {k for k, v in self.vars_acao.items() if v.get()}
        if self.var_ia.get():
            acoes.add("analisar_ia")
        if self.var_wpp.get():
            acoes.add("whatsapp")
        return {
            "nome": self.var_nome.get(), "descricao": self.var_desc.get(), "categoria": self.var_cat.get(),
            "prioridade": rev(A.PRIORIDADES, self.var_prio.get(), "media"),
            "status": "ativo" if self.var_ativo.get() else "pausado",
            "palavras": "\n".join(self.ch_inc.valores()), "excluir": "\n".join(self.ch_exc.valores()),
            "operador": rev(A.OPERADORES, self.var_oper.get(), "ou"),
            "regra_exclusao": rev(A.REGRAS_EXCLUSAO, self.var_regra.get(), "prioritaria"),
            "produtos": ",".join(str(x) for x in self.ms_prod.valores()),
            "modo_pesquisa": rev(RI.MODOS, self.var_pesq.get(), "objeto"),
            "ufs": ",".join(v for v in vals if not v.startswith("REG:")),
            "regioes": ",".join(v[4:] for v in vals if v.startswith("REG:")),
            "municipios": self.ch_mun.valores(),
            "modalidades": ",".join(str(x) for x in self.ms_mod.valores()),
            "situacoes": ",".join(self.ms_sit.valores()),
            "valor_min": self.var_vmin.get(), "valor_max": self.var_vmax.get(),
            "min_itens": self.var_itens.get(), "prazo_min_dias": self.var_prazo.get(),
            "incluir_sigiloso": int(self.var_sig.get()), "fontes": fontes,
            "frequencia": rev(A.FREQUENCIAS, self.var_freq.get(), "60"), "horarios": self.var_hor.get(),
            "hora_inicio": self.var_hi.get(), "hora_fim": self.var_hf.get(),
            "fuso": rev(FUSOS, self.var_fuso.get(), A.FUSO_PADRAO),
            "dias_semana": ",".join(str(i) for i, v in enumerate(self.vars_dia) if v.get()),
            "horarios_envio": ",".join(self.ch_envio.valores()),
            "modo_envio": rev(A.MODOS_ENVIO, self.var_modo.get(), "imediato"),
            "destinatarios": ",".join(self.ch_dest.valores()),
            "notificar_painel": int(self.var_painel.get()), "pontuacao_minima": self.var_pont.get(),
            "tipos_notificacao": ",".join(k for k, v in self.vars_tipo.items() if v.get()),
            "dias_encerramento": self.var_denc.get(), "acoes": ",".join(sorted(acoes)),
            "avisar_alteracoes": 1, "avisar_prazos": 1,
        }

    def salvar(self):
        try:
            d = self.dados()
            mid = A.salvar_monitor(d, self.mid)
        except (A.ErroMonitor, ValueError) as exc:
            E.erro(self, str(exc), "Cadastro de automação")
            return
        A.evento(f"Automação “{d['nome'].strip()}” {'atualizada' if self.mid else 'cadastrada'} pela interface.",
                 "info", "interface")
        self.mid = mid
        self.ao_fechar()

    def cancelar(self):
        self.ao_fechar()



# ==========================================================================
# Agente de IA
# ==========================================================================

class PainelAgente(tk.Frame):
    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        U.estilos(self)
        area = U.AreaRolavel(self, largura_min=1000)
        area.pack(fill="both", expand=True)
        c = area.corpo
        c.configure(padx=10, pady=8)
        c.columnconfigure(0, weight=1, uniform="a")
        c.columnconfigure(1, weight=1, uniform="a")
        topo, self.selo, _ = U.cabecalho(c, "Agente de IA", "Assistente de licitações pelo WhatsApp", "robo")
        topo.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        card, b, _ = U.cartao(c, "Configuração do agente", "robo")
        card.grid(row=1, column=0, sticky="nsew", padx=(0, 10), pady=(0, 14))
        b.columnconfigure(0, weight=1)
        self.vars = {}
        for i, (k, txt) in enumerate((
                ("agente_ativo", "Agente ativo (responde mensagens dos números autorizados)"),
                ("agente_usar_ia", "Interpretar frases livres com a IA (provedores configurados)"),
                ("agente_permitir_importar", "Permitir importar licitações (com confirmação)"),
                ("agente_permitir_monitores", "Permitir criar / pausar monitores (com confirmação)"),
                ("agente_permitir_relatorios", "Permitir enviar relatórios em PDF"))):
            v = tk.BooleanVar(value=A.ligado(k))
            self.vars[k] = v
            tk.Label(b, text=txt, bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w").grid(row=i, column=0, sticky="w", pady=5)
            U.Interruptor(b, v, self.salvar).grid(row=i, column=1, sticky="e")
        g = tk.Frame(b, bg=BRANCO)
        g.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        tk.Label(g, text="Validade do código de confirmação (min):", bg=BRANCO, font=(FONTE, 9)).grid(row=0, column=0, sticky="w")
        self.var_val = tk.StringVar(value=A.obter("agente_confirmacao_min"))
        ttk.Spinbox(g, from_=1, to=240, textvariable=self.var_val, width=5).grid(row=0, column=1, padx=6, sticky="w")
        tk.Label(g, text="Resultados por resposta:", bg=BRANCO, font=(FONTE, 9)).grid(row=1, column=0, sticky="w", pady=4)
        self.var_max = tk.StringVar(value=A.obter("agente_max_resultados"))
        ttk.Spinbox(g, from_=1, to=15, textvariable=self.var_max, width=5).grid(row=1, column=1, padx=6, sticky="w")
        U.rotulo(b, "Saudação (opcional)").grid(row=7, column=0, columnspan=2, sticky="w", pady=(10, 2))
        self.var_saud = tk.StringVar(value=A.obter("agente_saudacao"))
        ttk.Entry(b, textvariable=self.var_saud).grid(row=8, column=0, columnspan=2, sticky="ew")
        ttk.Button(b, text="Salvar", style="Verde.TButton", command=lambda: self.salvar(True)).grid(
            row=9, column=0, sticky="w", pady=(12, 0))
        self.lb_req = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), justify="left", wraplength=480)
        self.lb_req.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))

        card, b, _ = U.cartao(c, "Portfólio da empresa (compatibilidade 0–100)", "escudo")
        card.grid(row=1, column=1, sticky="nsew", padx=(10, 0), pady=(0, 14))
        tk.Label(b, text="Um produto ou serviço por linha. Usado pelo Radar, pelos monitores e pelo agente.",
                 bg=BRANCO, fg=SUAVE, font=(FONTE, 9), wraplength=380, justify="left").pack(anchor="w")
        self.txt_port = tk.Text(b, height=9, font=(FONTE, 10), relief="solid", bd=1, wrap="word")
        self.txt_port.pack(fill="both", expand=True, pady=(4, 8))
        import radar_dados as RD
        self.txt_port.insert("1.0", RD.obter("portfolio"))
        ttk.Button(b, text="Salvar portfólio", style="Claro.TButton", command=self.salvar_portfolio).pack(anchor="w")

        card, b, _ = U.cartao(c, "Testar o agente (simulação local, nada é enviado)", "whatsapp")
        card.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(0, 14))
        lin = tk.Frame(b, bg=BRANCO)
        lin.pack(fill="x")
        self.var_teste = tk.StringVar(value="oportunidades de hoje")
        ent = ttk.Entry(lin, textvariable=self.var_teste, font=(FONTE, 11))
        ent.pack(side="left", fill="x", expand=True)
        ent.bind("<Return>", lambda e: self.testar())
        ttk.Button(lin, text="Simular", style="Verde.TButton", command=self.testar).pack(side="left", padx=(8, 0))
        self.txt_resp = tk.Text(b, height=9, font=(FONTE, 10), relief="flat", bg="#F1F5F9", wrap="word")
        self.txt_resp.pack(fill="both", expand=True, pady=(8, 0))
        tk.Label(b, text="A simulação não executa ações confirmáveis (importar, monitorar, pausar): apenas mostra o "
                         "pedido de confirmação.", bg=BRANCO, fg=SUAVE, font=(FONTE, 8)).pack(anchor="w", pady=(4, 0))

        card, b, _ = U.cartao(c, "Interações recentes", "relogio")
        card.grid(row=3, column=0, columnspan=2, sticky="nsew")
        f, self.tv = U.tabela(b, (("quando", "Data/hora", 130, "center"), ("num", "Número", 150, "center"),
                                  ("perg", "Mensagem", 300, "w"), ("int", "Intenção", 130, "center"),
                                  ("prov", "IA", 110, "center"), ("resp", "Resposta", 420, "w")), 8)
        f.pack(fill="both", expand=True)
        self.carregar()

    def carregar(self):
        import agente_whatsapp as AG
        import whatsapp_api as W
        import whatsapp_dados as WD
        tv = self.tv
        tv.delete(*tv.get_children())
        for i in AG.interacoes(100):
            tv.insert("", "end", values=(U.data_br(i["quando"]), W.formatar_numero(i["numero"]), i["pergunta"],
                                         i["intencao"], i["provedor"] or "—", " ".join((i["resposta"] or "").split())[:200]))
        req = []
        if not WD.ligado("ativo"):
            req.append("ative a integração no WhatsApp Connect")
        if not WD.ligado("respostas_agente"):
            req.append("ligue “Respostas do agente de IA” em WhatsApp Connect › Notificações e segurança")
        import worker_controle as WC
        if not WC.situacao()["ativo"]:
            req.append("inicie o Worker (Automações › Worker)")
        ok = A.ligado("agente_ativo") and not req
        self.selo.definir("Respondendo" if ok else ("Ativo — pendências" if A.ligado("agente_ativo") else "Desativado"),
                          "ok" if ok else ("alerta" if A.ligado("agente_ativo") else "neutro"))
        self.lb_req.configure(text=("Para responder no WhatsApp: " + "; ".join(req) + ".") if req else
                              "Pronto: o Worker responde as mensagens dos números autorizados.")

    def salvar(self, avisar=False):
        for k, v in self.vars.items():
            A.salvar(k, "1" if v.get() else "0")
        try:
            A.salvar("agente_confirmacao_min", max(1, min(240, int(self.var_val.get()))))
            A.salvar("agente_max_resultados", max(1, min(15, int(self.var_max.get()))))
        except ValueError:
            E.erro(self, "Informe números inteiros.", "Agente de IA")
            return
        A.salvar("agente_saudacao", self.var_saud.get().strip()[:300])
        self.carregar()
        if avisar:
            E.info(self, "Configuração do agente salva.", "Agente de IA")

    def salvar_portfolio(self):
        import radar_dados as RD
        RD.salvar("portfolio", self.txt_port.get("1.0", "end").strip())
        E.info(self, "Portfólio salvo. As próximas pontuações usam o novo texto.", "Agente de IA")

    def testar(self):
        import agente_whatsapp as AG
        texto = self.var_teste.get().strip()
        if not texto:
            return
        self.txt_resp.delete("1.0", "end")
        self.txt_resp.insert("1.0", "Processando…")

        def tarefa():
            p = AG.interpretar(texto)
            if p["intencao"] in ("confirmar", "cancelar_confirmacao"):
                return "Na simulação, confirmações não são executadas.", p
            r, intencao, par, prov = AG.responder("simulacao", texto)
            if intencao in ("monitorar", "pausar", "retomar", "importar"):
                import database
                con = database.conexao()
                with con:
                    con.execute("UPDATE agente_confirmacoes SET status='cancelada', resultado='simulação' "
                                "WHERE numero='simulacao' AND status='pendente'")
            extra = "".join(f"\n📎 {d[1]}" for d in r.documentos)
            return r.texto + extra, dict(par, intencao=intencao, provedor=prov)

        def ok(res):
            txt, par = res
            self.txt_resp.delete("1.0", "end")
            self.txt_resp.insert("1.0", f"[intenção: {par.get('intencao')}]\n\n{txt}")
        E.em_segundo_plano(self, tarefa, ok, lambda exc: (self.txt_resp.delete("1.0", "end"),
                                                          self.txt_resp.insert("1.0", f"Falha: {exc}")))


# ==========================================================================
# Histórico
# ==========================================================================

class PainelHistorico(tk.Frame):
    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        U.estilos(self)
        corpo = tk.Frame(self, bg=FUNDO, padx=10, pady=8)
        corpo.pack(fill="both", expand=True)
        topo, self.selo, direita = U.cabecalho(corpo, "Histórico", "Execuções, mensagens e eventos das automações",
                                               "relogio")
        topo.pack(fill="x", pady=(0, 10))
        ttk.Button(direita, text="↻ Atualizar", style="Claro.TButton", command=self.carregar).pack()
        self.nb = ttk.Notebook(corpo, style="Painel.TNotebook")
        self.nb.pack(fill="both", expand=True)
        a1 = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(a1, text="Execuções do Radar Automático")
        self.execucoes = TabelaExecucoes(a1)
        self.execucoes.pack(fill="both", expand=True, pady=(12, 0))
        a2 = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(a2, text="Mensagens WhatsApp")
        import whatsapp
        self.mensagens = whatsapp.TabelaMensagens(a2, permitir_acoes=True)
        self.mensagens.pack(fill="both", expand=True, pady=(12, 0))
        a3 = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(a3, text="Eventos do Worker")
        caixa = U.caixa(a3)
        caixa.pack(fill="both", expand=True, pady=(12, 0))
        f, self.tv_ev = U.tabela(caixa, (("quando", "Data/hora", 130, "center"), ("nivel", "Nível", 70, "center"),
                                         ("origem", "Origem", 100, "center"), ("msg", "Mensagem", 800, "w")), 16)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        a4 = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(a4, text="Webhook")
        caixa = U.caixa(a4)
        caixa.pack(fill="both", expand=True, pady=(12, 0))
        f, self.tv_wh = U.tabela(caixa, (("quando", "Recebido em", 130, "center"), ("ev", "Evento", 160, "center"),
                                         ("inst", "Instância", 140, "center"), ("ok", "Válido", 70, "center"),
                                         ("res", "Resultado", 420, "w"), ("ip", "Origem", 120, "center")), 16)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.carregar()

    def carregar(self):
        self.execucoes.carregar()
        self.mensagens.carregar()
        tv = self.tv_ev
        tv.delete(*tv.get_children())
        for e in A.eventos(500):
            tv.insert("", "end", values=(U.data_br(e["quando"]), e["nivel"], e["origem"] or "", e["mensagem"]),
                      tags=("falha",) if e["nivel"] == "erro" else ())
        import whatsapp_dados as WD
        tv = self.tv_wh
        tv.delete(*tv.get_children())
        for e in WD.eventos(500):
            tv.insert("", "end", values=(U.data_br(e["recebido_em"]), e["evento"] or "—", e["instancia"] or "—",
                                         "Sim" if e["valido"] else "Não", e["resultado"] or "", e["origem_ip"] or ""),
                      tags=() if e["valido"] else ("falha",))
        self.selo.definir(f"{len(A.execucoes(limite=10000))} execuções", "info")
