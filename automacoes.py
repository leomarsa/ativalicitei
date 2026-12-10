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
    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        U.estilos(self)
        self._timer = None
        corpo = tk.Frame(self, bg=FUNDO, padx=22, pady=14)
        corpo.pack(fill="both", expand=True)
        topo, self.selo, direita = U.cabecalho(corpo, "Automações", "Radar Automático e AtivaLICITEI Worker", "raio")
        topo.pack(fill="x", pady=(0, 10))
        self.var_pausa = tk.BooleanVar(value=A.ligado("automacoes_pausadas"))
        tk.Label(direita, text="Pausar todas", bg=FUNDO, fg=TEXTO, font=(FONTE, 10)).pack(side="left", padx=(0, 8))
        U.Interruptor(direita, self.var_pausa, self._pausa_geral, fundo=FUNDO).pack(side="left")

        # cartões de resumo
        cards = tk.Frame(corpo, bg=FUNDO)
        cards.pack(fill="x", pady=(0, 12))
        self.cards = {}
        for i, (k, tit, ic) in enumerate((("ativos", "Monitores ativos", "raio"), ("hoje", "Execuções hoje", "relogio"),
                                          ("novas", "Novidades hoje", "sino"), ("worker", "Worker", "engrenagem"))):
            cards.columnconfigure(i, weight=1, uniform="c")
            c = U.caixa(cards)
            c.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0 if i == 3 else 6))
            U.icone(c, ic, 30, VERDE).pack(side="left", padx=(16, 12), pady=14)
            t = tk.Frame(c, bg=BRANCO)
            t.pack(side="left")
            tk.Label(t, text=tit, bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(anchor="w")
            v = tk.Label(t, text="—", bg=BRANCO, fg=TEXTO, font=(FONTE, 16, "bold"))
            v.pack(anchor="w")
            self.cards[k] = v

        self.nb = ttk.Notebook(corpo, style="Painel.TNotebook")
        self.nb.pack(fill="both", expand=True)
        self.aba_mon = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_mon, text="Monitores")
        self.aba_exec = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_exec, text="Execuções")
        self.aba_worker = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_worker, text="Worker")
        self._montar_monitores(self.aba_mon)
        self.execucoes = TabelaExecucoes(self.aba_exec)
        self.execucoes.pack(fill="both", expand=True, pady=(12, 0))
        self._montar_worker(self.aba_worker)
        self.atualizar()

    # ------------------------------------------------------------------ monitores
    def _montar_monitores(self, pai):
        bar = tk.Frame(pai, bg=FUNDO)
        bar.pack(fill="x", pady=(12, 8))
        ttk.Button(bar, text="＋ Novo monitor", style="Verde.TButton", command=self.novo).pack(side="left")
        for txt, cmd in (("Editar", self.editar), ("Duplicar", self.duplicar), ("Pausar / retomar", self.alternar),
                         ("▶ Executar agora", self.executar_agora), ("Excluir", self.excluir)):
            ttk.Button(bar, text=txt, style="Claro.TButton", command=cmd).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="↻", style="Claro.TButton", width=3, command=self.atualizar).pack(side="right")
        caixa = U.caixa(pai)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("nome", "Monitor", 230, "w"), ("status", "Situação", 90, "center"),
                                      ("filtros", "Palavras · estados", 300, "w"), ("freq", "Frequência", 150, "center"),
                                      ("prox", "Próxima execução", 130, "center"), ("ult", "Última", 130, "center"),
                                      ("res", "Último resultado", 360, "w")), 12)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.tv.bind("<Double-1>", lambda e: self.editar())
        self.lb_mon = tk.Label(pai, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_mon.pack(fill="x", pady=(6, 0))

    def atualizar(self):
        ms = A.monitores()
        tv = self.tv
        sel = tv.selection()
        tv.delete(*tv.get_children())
        for m in ms:
            pal = ", ".join(A.lista_texto(m["palavras"]))[:80]
            freq = A.NOME_FREQ.get(m["frequencia"], m["frequencia"])
            if m["frequencia"] in ("diaria", "horarios") and m["horarios"]:
                freq += f" ({m['horarios']})"
            tv.insert("", "end", iid=str(m["id"]), values=(
                m["nome"], "▶ Ativo" if m["status"] == "ativo" else "⏸ Pausado", f"{pal} · {m['ufs'] or 'todos'}", freq,
                U.data_br(m["proxima_execucao"]) if m["status"] == "ativo" else "—", U.data_br(m["ultima_execucao"]) or "—",
                m["ultimo_resultado"] or ""), tags=() if m["status"] == "ativo" else ("suave",))
        if sel and tv.exists(sel[0]):
            tv.selection_set(sel[0])
        import database
        con = database.conexao()
        hoje = datetime.now().strftime("%Y-%m-%d")
        self.cards["ativos"].configure(text=str(sum(1 for m in ms if m["status"] == "ativo")))
        self.cards["hoje"].configure(text=str(con.execute(
            "SELECT COUNT(*) FROM automacao_execucoes WHERE substr(iniciada_em,1,10)=?", (hoje,)).fetchone()[0]))
        self.cards["novas"].configure(text=str(con.execute(
            "SELECT COUNT(*) FROM automacao_notificacoes WHERE substr(criada_em,1,10)=? AND tipo IN ('nova','alterada',"
            "'prazo')", (hoje,)).fetchone()[0]))
        import worker_controle as WC
        st = WC.situacao()
        self.cards["worker"].configure(text=st["texto"], fg=VERDE if st["ativo"] else U.CRITICO if st["codigo"] == "erro"
                                       else TEXTO)
        pausa = A.ligado("automacoes_pausadas")
        self.var_pausa.set(pausa)
        if pausa:
            self.selo.definir("Pausadas", "alerta")
        elif st["ativo"]:
            self.selo.definir("Worker em execução", "ok")
        else:
            self.selo.definir("Worker parado", "neutro")
        self.lb_mon.configure(text="Os monitores rodam no AtivaLICITEI Worker (mesmo com o programa fechado). Consultas "
                                   "reutilizam o cache do Radar e acontecem uma por vez." +
                              ("" if st["ativo"] else "  ⚠ O Worker está parado: inicie-o na aba Worker."))
        self._atualizar_worker(st)
        self.execucoes.carregar()
        if self._timer:
            try:
                self.after_cancel(self._timer)
            except tk.TclError:
                pass
        self._timer = self.after(15000, self._auto)

    def _auto(self):
        try:
            if self.winfo_ismapped():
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
            E.erro(self, "Selecione um monitor.", "Automações")
            return None
        return int(s[0])

    def novo(self):
        DialogoMonitor(self, None, self.atualizar)

    def editar(self):
        mid = self._sel()
        if mid:
            DialogoMonitor(self, mid, self.atualizar)

    def duplicar(self):
        mid = self._sel()
        if mid:
            A.duplicar_monitor(mid)
            self.atualizar()

    def alternar(self):
        mid = self._sel()
        if mid:
            m = A.monitor(mid)
            A.definir_status(mid, "pausado" if m["status"] == "ativo" else "ativo")
            self.atualizar()

    def excluir(self):
        mid = self._sel()
        if mid and E.confirmar(self, "Excluir monitor", f"Excluir o monitor “{A.monitor(mid)['nome']}”?\n"
                               "O histórico de execuções é mantido."):
            A.excluir_monitor(mid)
            self.atualizar()

    def executar_agora(self):
        mid = self._sel()
        if not mid:
            return
        import automacao
        self.lb_mon.configure(text=f"Executando “{A.monitor(mid)['nome']}”… (consulta o cache do Radar ou as APIs oficiais)")
        self.configure(cursor="watch")

        def ok(r):
            self.configure(cursor="")
            self.atualizar()
            E.info(self, f"{r.get('status', '').capitalize()}: {r.get('mensagem', '')}", "Executar agora")

        def falha(exc):
            self.configure(cursor="")
            self.atualizar()
            E.erro(self, f"Falha: {exc}", "Executar agora")
        E.em_segundo_plano(self, lambda: automacao.executar_monitor(mid, "manual"), ok, falha)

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
        for i, (k, txt) in enumerate((("worker_ciclo_s", "Verificação dos monitores (s)"),
                                      ("worker_fila_s", "Fila do WhatsApp (s)"),
                                      ("pausa_entre_monitores_s", "Pausa entre monitores (s)"))):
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
        if E.confirmar(self, "Parar o Worker", "Parar o Worker? Monitores e respostas do agente ficam suspensos até "
                                               "ele ser iniciado novamente."):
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


class TabelaExecucoes(tk.Frame):
    def __init__(self, pai):
        super().__init__(pai, bg=FUNDO)
        U.estilos(self)
        caixa = U.caixa(self)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("ini", "Início", 130, "center"), ("mon", "Monitor", 200, "w"),
                                      ("orig", "Origem", 80, "center"), ("st", "Situação", 100, "center"),
                                      ("enc", "Encontr.", 70, "center"), ("nov", "Novas", 60, "center"),
                                      ("alt", "Alter.", 60, "center"), ("pz", "Prazos", 60, "center"),
                                      ("not", "Avisos", 60, "center"), ("fonte", "Fonte", 80, "center"),
                                      ("dur", "Duração", 70, "center"), ("msg", "Mensagem", 380, "w")), 14)
        f.pack(fill="both", expand=True, padx=1, pady=1)

    def carregar(self):
        tv = self.tv
        tv.delete(*tv.get_children())
        for e in A.execucoes(limite=300):
            dur = f"{e['duracao_ms'] / 1000:.1f} s" if e["duracao_ms"] is not None else ""
            tv.insert("", "end", values=(U.data_br(e["iniciada_em"]), e["monitor_nome"] or "", e["origem"],
                                         A.NOME_STATUS_EXEC.get(e["status"], e["status"]),
                                         *("" if e[k] is None else e[k] for k in ("encontrados", "novos", "alterados",
                                                                                  "prazos", "notificacoes")),
                                         "cache" if e["do_cache"] else ("API" if e["status"] == "concluida" else ""),
                                         dur, e["mensagem"] or ""),
                      tags=("falha",) if e["status"] in ("falha", "interrompida") else
                      (("suave",) if e["status"] == "ignorada" else ()))


# ==========================================================================
# Editor de monitor
# ==========================================================================

class DialogoMonitor(E.Dialogo):
    def __init__(self, master, mid, ao_salvar):
        super().__init__(master, "Editar monitor" if mid else "Novo monitor", 940, 720)
        U.estilos(self)
        self.mid, self.ao_salvar = mid, ao_salvar
        m = A.monitor(mid) if mid else {"frequencia": "60", "dias_semana": "0,1,2,3,4", "fontes": "ambas",
                                         "notificar_whatsapp": 1, "notificar_painel": 1, "avisar_alteracoes": 1,
                                         "avisar_prazos": 1, "analise_ia": 0, "pontuacao_minima": 0, "status": "ativo",
                                         "hora_inicio": "07:00", "hora_fim": "19:00"}
        self.municipios = json.loads(m.get("municipios") or "[]")
        area = U.AreaRolavel(self, largura_min=880)
        area.pack(fill="both", expand=True)
        c = area.corpo
        c.configure(padx=18, pady=12)
        c.columnconfigure(0, weight=1, uniform="m")
        c.columnconfigure(1, weight=1, uniform="m")

        # ---- identificação e palavras
        card, b, _ = U.cartao(c, "O que monitorar", "raio")
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        U.rotulo(b, "Nome do monitor").pack(anchor="w")
        self.var_nome = tk.StringVar(value=m.get("nome", ""))
        ttk.Entry(b, textvariable=self.var_nome, font=(FONTE, 11)).pack(fill="x", pady=(2, 8))
        U.rotulo(b, "Inclusão (uma por linha; basta uma)").pack(anchor="w")
        self.txt_inc = tk.Text(b, height=4, font=(FONTE, 10), relief="solid", bd=1, wrap="word")
        self.txt_inc.pack(fill="x", pady=(2, 8))
        self.txt_inc.insert("1.0", m.get("palavras", ""))
        U.rotulo(b, "Palavras de exclusão (uma por linha)").pack(anchor="w")
        self.txt_exc = tk.Text(b, height=3, font=(FONTE, 10), relief="solid", bd=1, wrap="word")
        self.txt_exc.pack(fill="x", pady=(2, 0))
        self.txt_exc.insert("1.0", m.get("excluir", ""))

        # ---- local e valores
        card, b, _ = U.cartao(c, "Onde e quanto", "camadas")
        card.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        U.rotulo(b, "Estados (siglas separadas por vírgula; vazio = todos)").pack(anchor="w")
        self.var_ufs = tk.StringVar(value=m.get("ufs", ""))
        ttk.Entry(b, textvariable=self.var_ufs, font=(FONTE, 11)).pack(fill="x", pady=(2, 8))
        U.rotulo(b, "Municípios (opcional)").pack(anchor="w")
        lm = tk.Frame(b, bg=BRANCO)
        lm.pack(fill="x", pady=(2, 4))
        self.var_uf_mun = tk.StringVar()
        cb = ttk.Combobox(lm, textvariable=self.var_uf_mun, values=sorted(R_UFS), width=5, state="readonly")
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", self._carregar_mun)
        self.var_mun = tk.StringVar()
        self.cb_mun = ttk.Combobox(lm, textvariable=self.var_mun, width=18)
        self.cb_mun.pack(side="left", padx=6)
        ttk.Button(lm, text="+", width=3, style="Mini.TButton", command=self._add_mun).pack(side="left")
        ttk.Button(lm, text="−", width=3, style="Mini.TButton", command=self._rem_mun).pack(side="left", padx=4)
        self.lst_mun = tk.Listbox(b, height=3, font=(FONTE, 9), relief="solid", bd=1)
        self.lst_mun.pack(fill="x")
        self._listar_mun()
        U.rotulo(b, "Modalidades (nenhuma marcada = todas)").pack(anchor="w", pady=(8, 2))
        mods = tk.Frame(b, bg=BRANCO)
        mods.pack(fill="x")
        marcadas = {int(x) for x in (m.get("modalidades") or "").split(",") if x}
        self.vars_mod = {}
        principais = (6, 8, 4, 9, 7, 12, 5, 15)
        for i, cod in enumerate(principais):
            v = tk.BooleanVar(value=cod in marcadas)
            self.vars_mod[cod] = v
            ttk.Checkbutton(mods, text=R.MODALIDADES_PNCP[cod], variable=v, style="Branco.TCheckbutton").grid(
                row=i // 2, column=i % 2, sticky="w")
        vv = tk.Frame(b, bg=BRANCO)
        vv.pack(fill="x", pady=(8, 0))
        self.var_vmin, self.var_vmax = tk.StringVar(value=_fmt_moeda(m.get("valor_min"))), \
            tk.StringVar(value=_fmt_moeda(m.get("valor_max")))
        tk.Label(vv, text="Valor estimado de R$", bg=BRANCO, font=(FONTE, 9)).pack(side="left")
        ttk.Entry(vv, textvariable=self.var_vmin, width=12).pack(side="left", padx=4)
        tk.Label(vv, text="até R$", bg=BRANCO, font=(FONTE, 9)).pack(side="left")
        ttk.Entry(vv, textvariable=self.var_vmax, width=12).pack(side="left", padx=4)
        fo = tk.Frame(b, bg=BRANCO)
        fo.pack(fill="x", pady=(8, 0))
        self.var_fontes = tk.StringVar(value=m.get("fontes") or "ambas")
        for val, txt in A.FONTES:
            ttk.Radiobutton(fo, text=txt, value=val, variable=self.var_fontes, style="Branco.TRadiobutton").pack(
                anchor="w")

        # ---- agenda
        card, b, _ = U.cartao(c, "Quando executar", "relogio")
        card.grid(row=1, column=0, sticky="nsew", padx=(0, 8), pady=(0, 12))
        self.var_freq = tk.StringVar(value=A.NOME_FREQ.get(m.get("frequencia") or "60"))
        U.rotulo(b, "Frequência").pack(anchor="w")
        ttk.Combobox(b, textvariable=self.var_freq, values=[t for _, t in A.FREQUENCIAS], state="readonly").pack(
            fill="x", pady=(2, 8))
        U.rotulo(b, "Horários (ex.: 08:00, 13:30)").pack(anchor="w")
        self.var_hor = tk.StringVar(value=m.get("horarios", ""))
        ttk.Entry(b, textvariable=self.var_hor).pack(fill="x", pady=(2, 8))
        hf = tk.Frame(b, bg=BRANCO)
        hf.pack(fill="x")
        tk.Label(hf, text="Horário de funcionamento: das", bg=BRANCO, font=(FONTE, 9)).pack(side="left")
        self.var_hi, self.var_hf = tk.StringVar(value=m.get("hora_inicio", "")), tk.StringVar(value=m.get("hora_fim", ""))
        ttk.Entry(hf, textvariable=self.var_hi, width=6).pack(side="left", padx=4)
        tk.Label(hf, text="às", bg=BRANCO, font=(FONTE, 9)).pack(side="left")
        ttk.Entry(hf, textvariable=self.var_hf, width=6).pack(side="left", padx=4)
        df = tk.Frame(b, bg=BRANCO)
        df.pack(fill="x", pady=(8, 0))
        dias = {int(x) for x in (m.get("dias_semana") or "").split(",") if x}
        self.vars_dia = []
        for i, d in enumerate(A.DIAS):
            v = tk.BooleanVar(value=i in dias)
            self.vars_dia.append(v)
            ttk.Checkbutton(df, text=d, variable=v, style="Branco.TCheckbutton").pack(side="left")

        # ---- notificações e IA
        card, b, _ = U.cartao(c, "Avisos e análise", "sino")
        card.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=(0, 12))
        self.vars_bool = {}
        for k, txt in (("notificar_whatsapp", "Enviar pelo WhatsApp"), ("notificar_painel", "Alertas no Dashboard"),
                       ("avisar_alteracoes", "Avisar alterações no edital / situação"),
                       ("avisar_prazos", "Avisar mudanças no prazo de propostas"),
                       ("analise_ia", "Análise automática de compatibilidade por IA (provedores configurados)")):
            v = tk.BooleanVar(value=bool(m.get(k)))
            self.vars_bool[k] = v
            ttk.Checkbutton(b, text=txt, variable=v, style="Branco.TCheckbutton").pack(anchor="w")
        pf = tk.Frame(b, bg=BRANCO)
        pf.pack(fill="x", pady=(6, 6))
        tk.Label(pf, text="Pontuação mínima de compatibilidade (0–100):", bg=BRANCO, font=(FONTE, 9)).pack(side="left")
        self.var_pont = tk.StringVar(value=str(m.get("pontuacao_minima") or 0))
        ttk.Spinbox(pf, from_=0, to=100, increment=5, textvariable=self.var_pont, width=5).pack(side="left", padx=6)
        U.rotulo(b, "Destinatários (números autorizados que recebem alertas; nenhum = todos)").pack(anchor="w")
        try:
            import whatsapp_dados as WD
            import whatsapp_api as W
            lista = [a for a in WD.autorizados(True) if a["receber_alertas"]]
        except Exception:  # noqa: BLE001
            lista, W = [], None
        marc = set((m.get("destinatarios") or "").split(","))
        self.vars_dest = {}
        dfr = tk.Frame(b, bg=BRANCO)
        dfr.pack(fill="x")
        for i, a in enumerate(lista):
            v = tk.BooleanVar(value=a["numero"] in marc)
            self.vars_dest[a["numero"]] = v
            ttk.Checkbutton(dfr, text=f"{a['nome'] or ''} {W.formatar_numero(a['numero'])}", variable=v,
                            style="Branco.TCheckbutton").grid(row=i // 2, column=i % 2, sticky="w")
        if not lista:
            tk.Label(dfr, text="Nenhum número autorizado cadastrado (WhatsApp Connect › Números autorizados).",
                     bg=BRANCO, fg=SUAVE, font=(FONTE, 8)).pack(anchor="w")
        self.var_ativo = tk.BooleanVar(value=(m.get("status") or "ativo") == "ativo")
        ttk.Checkbutton(b, text="Monitor ativo", variable=self.var_ativo, style="Branco.TCheckbutton").pack(
            anchor="w", pady=(8, 0))

        rod = tk.Frame(self, bg=FUNDO)
        rod.pack(fill="x", padx=18, pady=(0, 14))
        ttk.Button(rod, text="Salvar monitor", style="Verde.TButton", command=self.salvar).pack(side="right")
        ttk.Button(rod, text="Cancelar", style="Claro.TButton", command=self.destroy).pack(side="right", padx=8)
        tk.Label(rod, text="Nenhum lance ou proposta é enviado automaticamente.", bg=FUNDO, fg=SUAVE,
                 font=(FONTE, 9)).pack(side="left")
        self.mostrar()

    def _carregar_mun(self, _=None):
        import radar_dados as RD
        uf = self.var_uf_mun.get()
        self._mun_uf = {x["nome"]: x for x in RD.municipios(uf)}
        self.cb_mun.configure(values=list(self._mun_uf))
        if not self._mun_uf:
            self.var_mun.set("")
            E.info(self, "Os municípios deste estado ainda não foram carregados. Abra o Radar Licitei e escolha o "
                         "estado uma vez para baixar a lista oficial do IBGE.", "Municípios")

    def _add_mun(self):
        x = getattr(self, "_mun_uf", {}).get(self.var_mun.get())
        if x and not any(str(y["codigo"]) == str(x["codigo"]) for y in self.municipios):
            self.municipios.append({"uf": x["uf"], "codigo": str(x["codigo"]), "nome": x["nome"]})
            ufs = {u.strip().upper() for u in self.var_ufs.get().split(",") if u.strip()}
            if x["uf"] not in ufs:
                self.var_ufs.set(", ".join(sorted(ufs | {x["uf"]})))
            self._listar_mun()

    def _rem_mun(self):
        s = self.lst_mun.curselection()
        if s:
            del self.municipios[s[0]]
            self._listar_mun()

    def _listar_mun(self):
        self.lst_mun.delete(0, "end")
        for x in self.municipios:
            self.lst_mun.insert("end", f"{x['nome']}/{x['uf']}")

    def salvar(self):
        freq = next(k for k, t in A.FREQUENCIAS if t == self.var_freq.get())
        d = {"nome": self.var_nome.get(), "palavras": self.txt_inc.get("1.0", "end"),
             "excluir": self.txt_exc.get("1.0", "end"), "ufs": self.var_ufs.get(), "municipios": self.municipios,
             "modalidades": ",".join(str(k) for k, v in self.vars_mod.items() if v.get()),
             "valor_min": self.var_vmin.get(), "valor_max": self.var_vmax.get(), "fontes": self.var_fontes.get(),
             "frequencia": freq, "horarios": self.var_hor.get(), "hora_inicio": self.var_hi.get(),
             "hora_fim": self.var_hf.get(), "dias_semana": ",".join(str(i) for i, v in enumerate(self.vars_dia) if v.get()),
             "destinatarios": ",".join(n for n, v in self.vars_dest.items() if v.get()),
             "pontuacao_minima": self.var_pont.get(), "status": "ativo" if self.var_ativo.get() else "pausado"}
        d.update({k: int(v.get()) for k, v in self.vars_bool.items()})
        try:
            A.salvar_monitor(d, self.mid)
        except (A.ErroMonitor, ValueError) as exc:
            E.erro(self, str(exc), "Monitor")
            return
        self.destroy()
        self.ao_salvar()


R_UFS = ("AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI",
         "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO")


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
        c.configure(padx=22, pady=14)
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
        corpo = tk.Frame(self, bg=FUNDO, padx=22, pady=14)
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
