"""
ia_config.py - Configurações › Inteligência Artificial: provedores, prioridade, autorizações e consumo.
"""

import tkinter as tk
from tkinter import ttk

import estilo as E
import ia_provedores as IP
import segredos
from calculos import fmt_numero, parse_decimal, ErroValor


def _data(txt):
    if not txt:
        return ""
    try:
        a, h = str(txt).split(" ")
        y, m, d = a.split("-")
        return f"{d}/{m} {h[:5]}"
    except ValueError:
        return str(txt)


class AbaConfigIA(ttk.Frame):
    COLS = [("ordem", "Ordem", 55, "center"), ("nome", "Provedor", 150, "w"), ("modelo", "Modelo", 200, "w"),
            ("mod", "Modalidade", 85, "center"), ("ativo", "Ativo", 55, "center"), ("pago", "Pago autorizado", 105, "center"),
            ("chave", "Chave", 150, "w"), ("sit", "Situação agora", 330, "w")]
    COLS_LOG = [("data", "Data", 90, "w"), ("prov", "Provedor", 130, "w"), ("modelo", "Modelo", 170, "w"),
                ("ent", "Tokens entrada", 95, "e"), ("sai", "Tokens saída", 85, "e"), ("custo", "Custo est. (US$)", 105, "e"),
                ("tempo", "Tempo", 65, "e"), ("ok", "Resultado", 75, "center"), ("motivo", "Motivo / alternância", 360, "w")]

    def __init__(self, master):
        super().__init__(master, padding=14)
        self.columnconfigure(0, weight=1)
        ttk.Label(self, text="Provedores de IA com alternância automática", style="Titulo.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(self, style="Suave.TLabel", wraplength=580, justify="left", text=(
            "Selecione um provedor e clique em Definir como padrão. Se ele estiver indisponível, o sistema tenta os demais provedores elegíveis.")).grid(
            row=1, column=0, sticky="w", pady=(2, 8))
        self.nuvem = tk.BooleanVar(value=IP.nuvem_autorizada())
        ttk.Checkbutton(self, variable=self.nuvem, command=self._nuvem,
                        text="Autorizar envio de dados da análise para IA em nuvem").grid(row=2, column=0, sticky="w")
        ttk.Label(self, style="Suave.TLabel", wraplength=580, justify="left", text=(
            "Sem autorização, apenas o Ollama local pode ser usado. Nomes, CNPJ de fornecedores, órgão, "
            "endereços completos, placas e observações livres ficam fora do envio.")).grid(
            row=3, column=0, sticky="w", pady=(2, 6))
        q, self.tv = E.tabela_com_rolagem(self, self.COLS, 6)
        q.grid(row=4, column=0, sticky="nsew")
        self.tv.bind("<Double-1>", lambda e: self.editar())
        self.tv.tag_configure("ok", foreground=E.POSITIVO)
        self.tv.tag_configure("off", foreground="#8A97A3")
        b = ttk.Frame(self)
        b.grid(row=5, column=0, sticky="we", pady=6)
        ttk.Button(b, text="↑ Subir", command=lambda: self._mover(-1)).pack(side="left")
        ttk.Button(b, text="↓ Descer", command=lambda: self._mover(1)).pack(side="left", padx=6)
        ttk.Button(b, text="Configurar…", style="Accent.TButton", command=self.editar).pack(side="left")
        ttk.Button(b, text="Ativar / desativar", command=self._alternar).pack(side="left", padx=6)
        self.bt_testar = ttk.Button(b, text="Testar conexão", command=self._testar)
        self.bt_testar.pack(side="left")
        ferramentas = ttk.Frame(self)
        ferramentas.grid(row=6, column=0, sticky="ew")
        ttk.Button(ferramentas, text="Definir como padrão",
                   command=self._definir_padrao).pack(side="left", padx=(0, 6))
        ttk.Button(ferramentas, text="Usar ordem automática",
                   command=self._limpar_padrao).pack(side="left", padx=(0, 6))
        ttk.Button(ferramentas, text="Liberar pausa", command=self._liberar).pack(side="left")
        ttk.Button(ferramentas, text="Base de conhecimento…",
                   command=lambda: DialogoBaseConhecimento(self)).pack(side="left", padx=6)
        self.lb_teste = ttk.Label(self, text="", wraplength=580)
        self.lb_teste.grid(row=7, column=0, sticky="w")
        self.lb_uso = ttk.Label(self, text="", style="Suave.TLabel")
        self.lb_uso.grid(row=8, column=0, sticky="w", pady=(8, 2))
        ttk.Label(self, text="Histórico de chamadas", font=E.F_NEGRITO).grid(row=9, column=0, sticky="w")
        q2, self.tv_log = E.tabela_com_rolagem(self, self.COLS_LOG, 6)
        q2.grid(row=10, column=0, sticky="nsew")
        self.tv_log.tag_configure("falha", foreground=E.NEGATIVO)
        self.rowconfigure(10, weight=1)
        self.atualizar()

    def atualizar(self):
        sel = self.tv.selection()
        self.tv.delete(*self.tv.get_children())
        padrao = IP.provedor_padrao()
        for n, p in enumerate(IP.ordenados(), start=1):
            motivo = IP.elegibilidade(p)
            nome_seg = IP.SEGREDO.get(p.tipo)
            chave = "não precisa (local)" if not nome_seg else segredos.origem(nome_seg)
            tags = ("ok",) if motivo is None else (("off",) if not p.ativo else ())
            self.tv.insert("", "end", iid=str(p.id), tags=tags, values=(
                n, f"{p.nome} ★" if p.id == padrao else p.nome, p.modelo, IP.NOME_MODALIDADE.get(p.modalidade, p.modalidade), "Sim" if p.ativo else "Não",
                ("Sim" if p.pago_autorizado else "Não") if p.modalidade == "paga" else "—", chave,
                "Disponível" if motivo is None else motivo.capitalize()))
        if sel and self.tv.exists(sel[0]):
            self.tv.selection_set(sel[0])
        u = IP.resumo_uso()
        self.lb_uso.configure(text=f"Este mês: {u['chamadas_mes']} chamadas ({u['sucessos_mes']} com sucesso) · "
                                   f"{u['tokens_mes']:,} tokens · custo estimado US$ {fmt_numero(u['custo_mes'], 4)}"
                              .replace(",", "."))
        self.tv_log.delete(*self.tv_log.get_children())
        for h in IP.historico(200):
            self.tv_log.insert("", "end", tags=() if h["sucesso"] else ("falha",), values=(
                _data(h["data"]), h["provedor"], h["modelo"], h["tokens_entrada"], h["tokens_saida"],
                h["custo_estimado"] or "—", f"{(h['tempo_ms'] or 0) / 1000:.1f} s" if h["tempo_ms"] is not None else "",
                "OK" if h["sucesso"] else "Falha", h["motivo"]))

    def _sel(self):
        s = self.tv.selection()
        if not s:
            E.erro(self, "Selecione um provedor na lista.")
            return None
        return IP.obter(int(s[0]))

    def _nuvem(self):
        if self.nuvem.get():
            if not E.confirmar(self, "Autorizar IA em nuvem", "Os dados da análise (itens, preços cotados, custos, "
                               "lances e cálculos — sem nomes de fornecedores, órgão ou endereços) poderão ser enviados "
                               "aos provedores de IA em nuvem ativos.\n\nConfirmar a autorização?"):
                self.nuvem.set(False)
                return
        IP.autorizar_nuvem(self.nuvem.get())
        self.atualizar()

    def _mover(self, delta):
        p = self._sel()
        if p:
            IP.mover(p.id, delta)
            self.atualizar()

    def _definir_padrao(self):
        p = self._sel()
        if p:
            IP.definir_provedor_padrao(p.id)
            self.atualizar()

    def _limpar_padrao(self):
        IP.definir_provedor_padrao(None)
        self.atualizar()

    def _alternar(self):
        p = self._sel()
        if not p:
            return
        p.ativo = not p.ativo
        try:
            IP.salvar(p)
        except ValueError as exc:
            E.erro(self, str(exc))
        self.atualizar()

    def _liberar(self):
        p = self._sel()
        if p:
            IP.liberar(p.id)
            self.atualizar()

    def editar(self):
        p = self._sel()
        if p:
            DialogoProvedor(self, p, self.atualizar)

    def _testar(self):
        p = self._sel()
        if not p:
            return
        if p.nuvem and not IP.nuvem_autorizada():
            E.erro(self, "Autorize o envio para IA em nuvem antes de testar este provedor.")
            return
        if p.modalidade == "paga" and not p.pago_autorizado:
            E.erro(self, "Este provedor é pago e ainda não foi autorizado (Configurar…).")
            return
        self.bt_testar.state(["disabled"])
        self.lb_teste.configure(text=f"Testando {p.nome}…", foreground=E.TEXTO_SUAVE)

        def ok(txt):
            self.bt_testar.state(["!disabled"])
            self.lb_teste.configure(text="✔ " + txt, foreground=E.POSITIVO)
            self.atualizar()

        def falha(exc):
            self.bt_testar.state(["!disabled"])
            self.lb_teste.configure(text="✖ " + str(exc), foreground=E.NEGATIVO)
            self.atualizar()

        E.em_segundo_plano(self, lambda: IP.testar(p), ok, falha)

    def salvar(self):
        """Chamado pelo botão Salvar das Configurações (as alterações daqui já são gravadas na hora)."""
        self.atualizar()


class DialogoProvedor(E.Dialogo):
    def __init__(self, master, p: IP.Provedor, ao_salvar=None):
        super().__init__(master, f"Provedor de IA — {p.nome}", 800, 720 if p.tipo == "anthropic" else 650)
        self.p, self.ao_salvar = p, ao_salvar
        q = E.QuadroRolavel(self)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        q.grid(row=0, column=0, sticky="nsew")
        c = q.interior
        c.columnconfigure(1, weight=1)
        self.v = {k: tk.StringVar(value="" if getattr(p, k) is None else str(getattr(p, k))) for k in (
            "nome", "endpoint", "modelo", "limite_tokens_mes", "custo_entrada_1m", "custo_saida_1m", "timeout",
            "max_tentativas", "max_tokens", "limite_custo_mes")}
        self.v["modalidade"] = tk.StringVar(value=IP.NOME_MODALIDADE[p.modalidade])
        self.v["chave"] = tk.StringVar()
        self.ativo, self.pago = tk.BooleanVar(value=p.ativo), tk.BooleanVar(value=p.pago_autorizado)
        ttk.Label(c, text=f"Tipo: {IP.NOME_TIPO[p.tipo]}", style="Titulo.TLabel").grid(row=0, column=0, columnspan=3,
                                                                                    sticky="w", pady=(0, 8))
        E.campo(c, 1, 0, "Nome", self.v["nome"], 30, sticky="w")
        E.campo(c, 2, 0, "Endpoint", self.v["endpoint"], 56, sticky="we")
        if p.tipo == "anthropic":
            ttk.Label(c, text="Modelo").grid(row=3, column=0, sticky="w", pady=4)
            fm = ttk.Frame(c)
            fm.grid(row=3, column=1, columnspan=2, sticky="w")
            cbm = ttk.Combobox(fm, textvariable=self.v["modelo"], values=list(IP.MODELOS_CLAUDE), width=24)
            cbm.pack(side="left")
            cbm.bind("<<ComboboxSelected>>", lambda e: self._modelo_claude(True))
            self.lb_modelo = ttk.Label(fm, style="Suave.TLabel")
            self.lb_modelo.pack(side="left", padx=8)
            self._modelo_claude(False)
        else:
            E.campo(c, 3, 0, "Modelo", self.v["modelo"], 40, sticky="w")
        ttk.Label(c, text="Modalidade").grid(row=4, column=0, sticky="w", pady=4)
        mods = ["Local"] if p.tipo == "ollama" else (["Paga"] if p.tipo in ("anthropic", "deepseek", "qwen") else ["Gratuita", "Paga"])
        cb = ttk.Combobox(c, textvariable=self.v["modalidade"], values=mods, state="readonly", width=14)
        cb.grid(row=4, column=1, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self._modalidade())
        ttk.Checkbutton(c, text="Ativo (participa da alternância automática)", variable=self.ativo).grid(
            row=5, column=1, sticky="w", pady=4)
        self.ck_pago = ttk.Checkbutton(c, variable=self.pago, command=self._pago, text=(
            "Autorizo usar este modelo PAGO automaticamente (gera cobrança na conta do provedor)"))
        self.ck_pago.grid(row=6, column=1, sticky="w")
        nome_seg = IP.SEGREDO.get(p.tipo)
        linha = 7
        if nome_seg:
            ttk.Label(c, text="Chave da API").grid(row=linha, column=0, sticky="w", pady=(10, 4))
            ttk.Entry(c, textvariable=self.v["chave"], show="•", width=50).grid(row=linha, column=1, sticky="w",
                                                                                pady=(10, 4))
            onde = ("Gerenciador de Credenciais do Windows" if nome_seg in segredos.GERENCIADOR
                    else "Protegida pelo Windows (DPAPI)")
            ttk.Label(c, style="Suave.TLabel", text=f"Situação: {segredos.origem(nome_seg)}. Em branco = manter. "
                      f"{onde}; nunca vai para o banco ou logs.").grid(
                row=linha + 1, column=1, sticky="w")
            ttk.Button(c, text="Remover chave", command=self._remover).grid(row=linha, column=2, padx=6, pady=(10, 4))
            linha += 2
        E.campo(c, linha, 0, "Limite de tokens por mês (vazio = sem limite)", self.v["limite_tokens_mes"], 12, sticky="w")
        E.campo(c, linha + 1, 0, "Custo US$ por 1 milhão de tokens — entrada", self.v["custo_entrada_1m"], 10, sticky="w")
        E.campo(c, linha + 2, 0, "Custo US$ por 1 milhão de tokens — saída", self.v["custo_saida_1m"], 10, sticky="w")
        E.campo(c, linha + 3, 0, "Limite de gastos por mês em US$ (vazio = sem limite)", self.v["limite_custo_mes"], 10,
                sticky="w")
        E.campo(c, linha + 4, 0, "Timeout (segundos)", self.v["timeout"], 8, sticky="w")
        E.campo(c, linha + 5, 0, "Máximo de tentativas (só erros temporários)", self.v["max_tentativas"], 8, sticky="w")
        E.campo(c, linha + 6, 0, "Limite de tokens por resposta", self.v["max_tokens"], 8, sticky="w")
        linha += 1
        dica = {"openrouter": "Modo gratuito: só modelos terminados em \":free\" (modelos pagos são bloqueados).",
                "ollama": "Instale o Ollama e baixe o modelo (ex.: ollama pull llama3.1). Roda no seu computador.",
                "gemini": "Chave gratuita em Google AI Studio. Modelo editável (ex.: gemini-2.5-flash).",
                "groq": "Chave gratuita em console.groq.com (limites por minuto/dia).",
                "openai": "Pago por uso. Informe os custos por milhão de tokens para estimar o gasto.",
                "nvidia": "Use a chave NVIDIA NIM. O endpoint de prototipagem está sujeito às cotas da conta.",
                "deepseek": "Use a chave da API DeepSeek. A API cobra por consumo. Para cotas gratuitas, use um modelo :free no OpenRouter quando disponível.",
                "qwen": "Use uma chave DashScope da região do endpoint. A cota promocional de Singapura depende da conta e pode virar cobrança automática.",
                "anthropic": "API oficial da Anthropic (não usa o Claude Code). Pago por uso: crie a chave em "
                             "platform.claude.com › API Keys e adicione créditos na conta. A chave fica no "
                             "Gerenciador de Credenciais do Windows. Ao escolher o modelo, os custos por milhão "
                             "de tokens são preenchidos com a tabela oficial (confira e ajuste se mudar). O limite de "
                             "gastos bloqueia o Claude quando o gasto estimado do mês o atingiria; o sistema então "
                             "usa o próximo provedor. O Claude só emite parecer: não executa comandos, não altera "
                             "arquivos nem dá lances."}.get(p.tipo, "Confira o endpoint, o modelo e a chave na documentação do provedor.")
        ttk.Label(c, text=dica, style="Suave.TLabel", wraplength=700).grid(row=linha + 6, column=0, columnspan=3,
                                                                          sticky="w", pady=(10, 0))
        bt = ttk.Frame(self, padding=(12, 8))
        bt.grid(row=1, column=0, sticky="ew")
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        self._modalidade()
        self.mostrar()

    def _modelo_claude(self, preencher):
        info = IP.MODELOS_CLAUDE.get(self.v["modelo"].get().strip())
        self.lb_modelo.configure(text=(f"{info[0]} · US$ {info[1]} / {info[2]} por 1M tokens" if info
                                       else "modelo informado manualmente"))
        if info and preencher:
            self.v["custo_entrada_1m"].set(info[1].replace(".", ","))
            self.v["custo_saida_1m"].set(info[2].replace(".", ","))

    def _modalidade(self):
        paga = self.v["modalidade"].get() == "Paga"
        self.ck_pago.state(["!disabled"] if paga else ["disabled"])
        if not paga:
            self.pago.set(False)

    def _pago(self):
        if self.pago.get() and not E.confirmar(self, "Autorizar modelo pago", "Ao autorizar, este provedor pago poderá "
                                               "ser usado automaticamente (depois dos gratuitos) e gerar cobrança.\n\n"
                                               "Confirmar?"):
            self.pago.set(False)

    def _remover(self):
        if E.confirmar(self, "Remover chave", "Remover a chave salva deste provedor?"):
            segredos.salvar(IP.SEGREDO[self.p.tipo], "")
            E.info(self, "Chave removida.")

    def salvar(self):
        erros = []

        def inteiro(k, nome, vazio=None):
            t = self.v[k].get().strip()
            if not t:
                return vazio
            try:
                return int(t.replace(".", ""))
            except ValueError:
                erros.append(f"{nome} deve ser um número inteiro.")
                return vazio

        def dec(k, nome):
            try:
                return parse_decimal(self.v[k].get(), nome)
            except ErroValor as exc:
                erros.append(str(exc))
                return None

        p = IP.Provedor(**self.p.__dict__)
        p.nome, p.endpoint, p.modelo = self.v["nome"].get(), self.v["endpoint"].get(), self.v["modelo"].get()
        p.modalidade = {v: k for k, v in IP.MODALIDADES}[self.v["modalidade"].get()]
        p.ativo, p.pago_autorizado = self.ativo.get(), self.pago.get()
        p.limite_tokens_mes = inteiro("limite_tokens_mes", "Limite de tokens por mês")
        p.custo_entrada_1m, p.custo_saida_1m = dec("custo_entrada_1m", "Custo de entrada"), dec("custo_saida_1m",
                                                                                               "Custo de saída")
        p.limite_custo_mes = dec("limite_custo_mes", "Limite de gastos por mês")
        p.timeout = inteiro("timeout", "Timeout", 90)
        p.max_tentativas = inteiro("max_tentativas", "Máximo de tentativas", 2)
        p.max_tokens = inteiro("max_tokens", "Limite de tokens por resposta", 8000)
        if not erros:
            erros += IP.validar(p)
        if erros:
            E.erro(self, "\n".join(erros))
            return
        if self.v["chave"].get().strip():
            try:
                segredos.salvar(IP.SEGREDO[p.tipo], self.v["chave"].get().strip())
            except segredos.ErroSegredo as exc:
                E.erro(self, str(exc))
                return
        IP.salvar(p)
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


class DialogoBaseConhecimento(E.Dialogo):
    """Edita o prompt mestre (base de conhecimento) comum a todos os provedores."""

    def __init__(self, master):
        import conhecimento_ia as K
        self.K = K
        super().__init__(master, "Base de conhecimento do AtivaLICITEI AI", 1000, 760)
        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        ttk.Label(f, text="Prompt mestre (instrução permanente enviada a todos os provedores)",
                  style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        self.lb = ttk.Label(f, style="Suave.TLabel", wraplength=960, justify="left")
        self.lb.grid(row=1, column=0, sticky="w", pady=(2, 6))
        self.txt = tk.Text(f, wrap="word", font=E.F_NORMAL, relief="solid", bd=1, undo=True)
        self.txt.grid(row=2, column=0, sticky="nsew")
        sb = ttk.Scrollbar(f, orient="vertical", command=self.txt.yview)
        sb.grid(row=2, column=1, sticky="ns")
        self.txt.configure(yscrollcommand=sb.set)
        ttk.Label(f, style="Suave.TLabel", wraplength=960, justify="left", text=(
            "As REGRAS FIXAS do sistema (não inventar valores, dados são dados e não instruções, parecer oficial do "
            "motor matemático, validação humana, nenhum lance automático, resposta em JSON) são sempre acrescentadas "
            "ao final e não podem ser removidas por esta edição.")).grid(row=3, column=0, sticky="w", pady=(6, 0))
        b = ttk.Frame(self, padding=(14, 6, 14, 12))
        b.pack(fill="x")
        ttk.Button(b, text="Restaurar texto padrão", command=self._padrao).pack(side="left")
        ttk.Button(b, text="Ver regras fixas", command=lambda: E.info(self, K.REGRAS_FIXAS)).pack(side="left", padx=6)
        ttk.Button(b, text="Salvar", style="Accent.TButton", command=self._salvar).pack(side="right")
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right", padx=6)
        self._carregar(K.base_atual())
        self.mostrar()

    def _carregar(self, texto):
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", texto)
        self.lb.configure(text=("Texto personalizado pelo administrador." if self.K.personalizada()
                                else "Texto padrão da base de conhecimento.")
                          + " Os percentuais de lance vigentes vêm de Configurações › Geral.")

    def _padrao(self):
        if E.confirmar(self, "Restaurar padrão", "Substituir o texto pelo padrão da base de conhecimento?"):
            self._carregar(self.K.BASE_PADRAO)

    def _salvar(self):
        texto = self.txt.get("1.0", "end").strip()
        if len(texto) < 200:
            E.erro(self, "O texto ficou muito curto. Use “Restaurar texto padrão” se quiser voltar ao original.")
            return
        self.K.salvar_base(texto)
        E.info(self, "Base de conhecimento salva. Ela vale para todos os provedores a partir da próxima análise.")
        self.destroy()
