"""
whatsapp.py - Tela "WhatsApp Connect" (integração com a Evolution API).

Abas:
  * Conexão            - layout do mockup: Configuração do servidor, Conexão WhatsApp (status + QR Code),
                         Webhook, Notificações e segurança; rodapé com o estado e o botão de ativação.
  * Instâncias         - lista do servidor; criar, conectar, reiniciar, desconectar, excluir, usar como padrão.
  * Números autorizados- únicos que recebem alertas e conversam com o agente.
  * Mensagens          - fila de envio e histórico (reenviar, cancelar, processar a fila agora).

Todas as chamadas à Evolution API rodam em segundo plano (estilo.em_segundo_plano): a interface não trava.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import estilo as E
import painel_ui as U
import whatsapp_api as W
import whatsapp_dados as D
from painel_ui import BRANCO, FONTE, FUNDO, SUAVE, TEXTO, VERDE


class PainelWhatsApp(tk.Frame):
    def __init__(self, master, app=None):
        super().__init__(master, bg=FUNDO)
        self.app = app
        U.estilos(self)
        self._ocupado = False
        self._qr_img = None
        self._poll = None

        corpo = tk.Frame(self, bg=FUNDO, padx=10, pady=8)
        corpo.pack(fill="both", expand=True)
        topo, self.selo, _ = U.cabecalho(corpo, "WhatsApp Connect", "Integração com Evolution API")
        topo.pack(fill="x", pady=(0, 10))

        self.nb = ttk.Notebook(corpo, style="Painel.TNotebook")
        self.nb.pack(fill="both", expand=True)
        self.aba_conexao = U.AreaRolavel(self.nb, largura_min=1000)
        self.nb.add(self.aba_conexao, text="Conexão")
        self.aba_inst = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_inst, text="Instâncias")
        self.aba_aut = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_aut, text="Números autorizados")
        self.aba_msg = tk.Frame(self.nb, bg=FUNDO)
        self.nb.add(self.aba_msg, text="Mensagens")
        self.nb.bind("<<NotebookTabChanged>>", self._trocou_aba)

        self._montar_conexao(self.aba_conexao.corpo)
        self._montar_instancias(self.aba_inst)
        self._montar_autorizados(self.aba_aut)
        self.mensagens = TabelaMensagens(self.aba_msg, permitir_acoes=True)
        self.mensagens.pack(fill="both", expand=True, pady=(12, 0))
        self.carregar()

    # ================================================================== aba Conexão
    def _montar_conexao(self, c):
        c.configure(padx=2, pady=12)
        c.columnconfigure(0, weight=1, uniform="col")
        c.columnconfigure(1, weight=1, uniform="col")

        # ---- Configuração do servidor
        card, b, _ = U.cartao(c, "Configuração do servidor", "servidor")
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 14))
        b.columnconfigure(0, weight=3)
        b.columnconfigure(1, weight=2)
        U.rotulo(b, "URL da Evolution API").grid(row=0, column=0, columnspan=2, sticky="w")
        self.var_url = tk.StringVar()
        self.ent_url = U.CampoIcone(b, self.var_url, "https://evolution.seudominio.com.br", "link")
        self.ent_url.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 12))
        U.rotulo(b, "API Key").grid(row=2, column=0, columnspan=2, sticky="w")
        self.var_chave = tk.StringVar()
        self.ent_chave = U.CampoIcone(b, self.var_chave, "Informe a chave de API", "cadeado", senha=True)
        self.ent_chave.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(4, 2))
        self.lb_chave = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w")
        self.lb_chave.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 8))
        U.rotulo(b, "Nome da instância").grid(row=5, column=0, sticky="w")
        U.rotulo(b, "Versão da API").grid(row=5, column=1, sticky="w", padx=(16, 0))
        self.var_inst = tk.StringVar()
        self.ent_inst = U.CampoIcone(b, self.var_inst, "AtivaLICITEI", largura=18)
        self.ent_inst.grid(row=6, column=0, sticky="ew", pady=(4, 16))
        self.var_versao = tk.StringVar(value="v2")
        cb = ttk.Combobox(b, textvariable=self.var_versao, values=("v2",), state="readonly", font=(FONTE, 11))
        cb.grid(row=6, column=1, sticky="ew", padx=(16, 0), pady=(4, 16), ipady=5)
        bt = tk.Frame(b, bg=BRANCO)
        bt.grid(row=7, column=0, columnspan=2, sticky="ew")
        bt.columnconfigure(0, weight=3)
        bt.columnconfigure(1, weight=2)
        ttk.Button(bt, text="💾  Salvar configuração", style="Verde.TButton", command=self.salvar_config).grid(
            row=0, column=0, sticky="ew")
        self.bt_testar = ttk.Button(bt, text="⚡  Testar conexão", style="Contorno.Verde.TButton",
                                    command=self.testar)
        self.bt_testar.grid(row=0, column=1, sticky="ew", padx=(16, 0))

        # ---- Conexão WhatsApp
        card, b, _ = U.cartao(c, "Conexão WhatsApp", "whatsapp")
        card.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(0, 14))
        st = tk.Frame(b, bg=BRANCO)
        st.pack(fill="x")
        st.columnconfigure(0, weight=1, uniform="s")
        st.columnconfigure(1, weight=1, uniform="s")
        self.st_servidor = self._caixa_status(st, "Status do servidor", "servidor", 0)
        self.st_instancia = self._caixa_status(st, "Status da instância", "camadas", 1)
        self.qr = tk.Frame(b, bg="#EEF2F6", height=230)
        self.qr.pack(fill="both", expand=True, pady=(14, 12))
        self.qr.pack_propagate(False)
        self.qr_cv = tk.Canvas(self.qr, width=240, height=150, bg="#EEF2F6", highlightthickness=0)
        self.qr_cv.pack(pady=(14, 0))
        self.qr_txt = tk.Label(self.qr, text="Conecte uma instância para gerar o QR Code", bg="#EEF2F6",
                               fg="#475569", font=(FONTE, 11))
        self.qr_txt.pack(pady=(4, 8))
        self._mostrar_qr(None, "Conecte uma instância para gerar o QR Code")
        self.bt_conectar = ttk.Button(b, text="▦  Conectar instância", style="Cinza.TButton", command=self.conectar)
        self.bt_conectar.pack(fill="x")
        acoes = tk.Frame(b, bg=BRANCO)
        acoes.pack(fill="x", pady=(8, 0))
        for txt, cmd in (("Verificar status", self.verificar_status), ("Reiniciar", self.reiniciar),
                         ("Desconectar", self.desconectar), ("Enviar teste", self.enviar_teste)):
            ttk.Button(acoes, text=txt, style="Mini.TButton", command=cmd).pack(side="left", padx=(0, 6))

        # ---- Webhook
        card, b, cab = U.cartao(c, "Webhook", "link")
        card.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
        self.selo_webhook = U.Selo(cab, "Inativo", "erro")
        self.selo_webhook.pack(side="right")
        b.columnconfigure(0, weight=1)
        modo = tk.Frame(b, bg=BRANCO)
        modo.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.var_receb = tk.StringVar(value="webhook")
        ttk.Radiobutton(modo, text="Webhook (receptor local)", value="webhook", variable=self.var_receb,
                        style="Branco.TRadiobutton", command=self._modo_receb).pack(side="left")
        ttk.Radiobutton(modo, text="Consulta periódica (sem expor o computador)", value="consulta",
                        variable=self.var_receb, style="Branco.TRadiobutton", command=self._modo_receb).pack(
            side="left", padx=(14, 0))
        U.rotulo(b, "URL de retorno (Webhook)").grid(row=1, column=0, columnspan=3, sticky="w")
        self.var_wh = tk.StringVar()
        self.ent_wh = U.CampoIcone(b, self.var_wh, "Informe a URL de retorno (webhook)", "link")
        self.ent_wh.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(4, 8))
        linha = tk.Frame(b, bg=BRANCO)
        linha.grid(row=3, column=0, columnspan=3, sticky="ew")
        tk.Label(linha, text="Receptor local:", bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(side="left")
        self.var_host = tk.StringVar(value="127.0.0.1")
        ttk.Combobox(linha, textvariable=self.var_host, values=("127.0.0.1", "0.0.0.0"), width=10).pack(
            side="left", padx=(6, 4))
        tk.Label(linha, text="porta", bg=BRANCO, fg=SUAVE, font=(FONTE, 9)).pack(side="left")
        self.var_porta = tk.StringVar(value="8787")
        ttk.Entry(linha, textvariable=self.var_porta, width=7).pack(side="left", padx=(4, 10))
        ttk.Button(linha, text="Copiar token", style="Mini.TButton", command=self.copiar_token).pack(side="left")
        ttk.Button(linha, text="Gerar novo", style="Mini.TButton", command=self.novo_token).pack(side="left", padx=4)
        bt = tk.Frame(b, bg=BRANCO)
        bt.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Button(bt, text="Salvar webhook", style="Claro.TButton", command=self.salvar_webhook).pack(side="left")
        ttk.Button(bt, text="Aplicar na Evolution", style="Contorno.Verde.TButton",
                   command=self.aplicar_webhook).pack(side="left", padx=8)
        ttk.Button(bt, text="Verificar", style="Claro.TButton", command=self.verificar_webhook).pack(side="left")
        self.lb_wh = tk.Label(b, text="", bg=BRANCO, fg=SUAVE, font=(FONTE, 8), anchor="w", justify="left",
                              wraplength=520)
        self.lb_wh.grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # ---- Notificações e segurança
        card, b, _ = U.cartao(c, "Notificações e segurança", "escudo")
        card.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        b.columnconfigure(1, weight=1)
        self.var_alertas = tk.BooleanVar()
        self.var_agente = tk.BooleanVar()
        self.var_restrito = tk.BooleanVar(value=True)
        for i, (ic, txt, var, bloq) in enumerate((
                ("sino", "Alertas do Radar (novas licitações, republicações, retificações)", self.var_alertas, False),
                ("robo", "Respostas do agente de IA (dúvidas, resumos e orientações)", self.var_agente, False),
                ("cadeado", "Permitir somente números autorizados", self.var_restrito, True))):
            U.icone(b, ic, 24, "#334155").grid(row=i, column=0, sticky="w", pady=8, padx=(0, 12))
            tk.Label(b, text=txt, bg=BRANCO, fg=TEXTO, font=(FONTE, 10), anchor="w").grid(row=i, column=1, sticky="w")
            U.Interruptor(b, var, self.salvar_notificacoes, bloqueado=bloq).grid(row=i, column=2, sticky="e")
        tk.Label(b, text="A restrição a números autorizados é obrigatória e não pode ser desligada. Cadastre os "
                         "números na aba “Números autorizados”.", bg=BRANCO, fg=SUAVE, font=(FONTE, 8),
                 wraplength=520, justify="left").grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # ---- rodapé
        self.rodape = U.Rodape(c)
        self.rodape.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(14, 4))
        self.bt_ativar = ttk.Button(self.rodape.acoes, text="Ativar integração", style="Verde.TButton",
                                    command=self.alternar_ativo)
        self.bt_ativar.pack(side="right", pady=6)

    def _caixa_status(self, pai, titulo, ic, col):
        f = tk.Frame(pai, bg=BRANCO, highlightbackground="#E2E8F0", highlightthickness=1)
        f.grid(row=0, column=col, sticky="ew", padx=(0, 8) if col == 0 else (8, 0))
        U.icone(f, ic, 30, "#334155").pack(side="left", padx=(14, 12), pady=12)
        t = tk.Frame(f, bg=BRANCO)
        t.pack(side="left")
        tk.Label(t, text=titulo, bg=BRANCO, fg="#334155", font=(FONTE, 9)).pack(anchor="w")
        lin = tk.Frame(t, bg=BRANCO)
        lin.pack(anchor="w")
        ponto = tk.Label(lin, text="●", bg=BRANCO, fg=U.CRITICO, font=(FONTE, 11))
        ponto.pack(side="left")
        txt = tk.Label(lin, text="Não conectado", bg=BRANCO, fg=TEXTO, font=(FONTE, 12, "bold"))
        txt.pack(side="left", padx=(4, 0))
        return ponto, txt

    @staticmethod
    def _status(par, texto, cor):
        par[0].configure(fg=cor)
        par[1].configure(text=texto)

    # ------------------------------------------------------------------ carregar / estado
    def carregar(self):
        c = D.configuracao()
        self.ent_url.definir(c.url)
        self.ent_inst.definir(c.instancia)
        self.ent_chave.definir("")
        self.var_versao.set(c.versao_api or "v2")
        self.var_receb.set(c.recebimento)
        self.ent_wh.definir(c.webhook_url)
        self.var_host.set(c.webhook_host)
        self.var_porta.set(str(c.webhook_porta))
        self.var_alertas.set(c.alertas_radar)
        self.var_agente.set(c.respostas_agente)
        self._atualizar_estado()
        self.carregar_instancias_locais()
        self.carregar_autorizados()
        self.mensagens.carregar()

    def _atualizar_estado(self):
        c = D.configuracao()
        s = D.situacao()
        tipo = {"nao_configurado": "neutro", "desativado": "alerta", "conectado": "ok"}.get(s["codigo"], "info")
        self.selo.definir(s["texto"], tipo)
        import segredos
        self.lb_chave.configure(text=("Chave salva em: " + segredos.origem(D.SEGREDO_CHAVE) + " — deixe em branco "
                                      "para manter") if c.tem_chave else "A chave é guardada no Gerenciador de "
                                      "Credenciais do Windows (nunca no banco).")
        if D.obter("servidor_status") == "ok":
            self._status(self.st_servidor, f"Online · {D.obter('servidor_versao') or 'v2'}", VERDE)
        elif D.obter("servidor_status") == "erro":
            self._status(self.st_servidor, "Falha na conexão", U.CRITICO)
        else:
            self._status(self.st_servidor, "Não conectado", U.CRITICO)
        est = D.obter("instancia_estado")
        cor = VERDE if est == "open" else (U.AMARELO if est == "connecting" else U.CRITICO)
        self._status(self.st_instancia, W.nome_estado(est) if est else "Não conectado", cor)
        pronto = bool(c.url and c.tem_chave)
        self.bt_conectar.configure(style="Verde.TButton" if pronto and est != "open" else "Cinza.TButton")
        wh = c.webhook_ativo and c.recebimento == "webhook"
        if c.recebimento == "consulta":
            self.selo_webhook.definir("Consulta periódica", "info")
        else:
            self.selo_webhook.definir("Ativo" if wh else "Inativo", "ok" if wh else "erro")
        self.lb_wh.configure(text=self._ajuda_webhook(c))
        self.bt_ativar.configure(text="Desativar integração" if c.ativo else "Ativar integração",
                                 style="Claro.TButton" if c.ativo else "Verde.TButton")
        if not pronto:
            txt = "Integração desativada • Configure o servidor para começar"
        elif not c.ativo:
            txt = "Integração desativada • Teste a conexão e clique em “Ativar integração” quando estiver pronto"
        else:
            n = len(D.autorizados(True))
            cont = D.contagens()
            txt = (f"Integração ativa • {n} número(s) autorizado(s) • {cont['hoje']} enviada(s) hoje • "
                   f"{cont['pend']} na fila" + (f" • {cont['falhas']} com falha" if cont["falhas"] else ""))
        self.rodape.definir(txt)
        self._modo_receb(salvar=False)

    @staticmethod
    def _ajuda_webhook(c) -> str:
        if c.recebimento == "consulta":
            return ("O Worker consulta as mensagens dos números autorizados a cada 30 s (POST /chat/findMessages). "
                    "Não exige abrir portas; o servidor precisa guardar as mensagens (DATABASE_SAVE_DATA_NEW_MESSAGE).")
        return (f"A Evolution chama a URL de retorno com o cabeçalho X-AtivaLICITEI-Token. O receptor do Worker escuta em "
                f"{c.webhook_host}:{c.webhook_porta}{'/webhook/evolution'}; publique-o por um túnel HTTPS ou proxy "
                "reverso. Sem o token correto, a chamada é recusada.")

    def _modo_receb(self, salvar=True):
        estado = "normal" if self.var_receb.get() == "webhook" else "disabled"
        try:
            self.ent_wh.ent.configure(state=estado)
        except tk.TclError:
            pass

    def _trocou_aba(self, _=None):
        aba = self.nb.index("current")
        if aba == 3:
            self.mensagens.carregar()
        elif aba == 2:
            self.carregar_autorizados()

    # ------------------------------------------------------------------ execução em segundo plano
    def _rodar(self, tarefa, ao_concluir, msg="Comunicando com a Evolution API…"):
        if self._ocupado:
            return
        self._ocupado = True
        self.rodape.definir(msg)
        self.configure(cursor="watch")

        def ok(v):
            self._ocupado = False
            self.configure(cursor="")
            ao_concluir(v)

        def falhou(exc):
            self._ocupado = False
            self.configure(cursor="")
            self._atualizar_estado()
            E.erro(self, str(exc) if isinstance(exc, W.ErroEvolution) else f"Falha inesperada: {exc}",
                   "WhatsApp Connect")
        E.em_segundo_plano(self, tarefa, ok, falhou)

    # ------------------------------------------------------------------ ações: servidor
    def salvar_config(self, silencioso=False) -> bool:
        chave = self.ent_chave.valor()
        try:
            D.salvar_configuracao(self.ent_url.valor(), self.ent_inst.valor() or "AtivaLICITEI",
                                  chave if chave else None, self.var_versao.get())
        except W.ErroEvolution as exc:
            E.erro(self, str(exc), "WhatsApp Connect")
            return False
        self.ent_chave.definir("")
        self._atualizar_estado()
        if not silencioso:
            E.info(self, "Configuração salva. A API Key foi guardada de forma protegida.", "WhatsApp Connect")
        return True

    def testar(self):
        if not self.salvar_config(silencioso=True):
            return
        inst = D.obter("instancia")

        def tarefa():
            cli = D.cliente()
            info = cli.verificar()
            lista = cli.instancias()
            estado = ""
            if any(i["nome"] == inst for i in lista):
                estado = cli.estado(inst)
            return info, lista, estado

        def ok(r):
            info, lista, estado = r
            D.registrar_verificacao(True, info["versao"])
            D.sincronizar_instancias(lista)
            if estado:
                D.registrar_estado_instancia(estado)
            self._atualizar_estado()
            self.carregar_instancias_locais()
            existe = any(i["nome"] == inst for i in lista)
            E.info(self, f"Servidor Evolution API online (versão {info['versao'] or 'não informada'}).\n"
                         f"Instâncias no servidor: {len(lista)}.\n"
                         + (f"Instância “{inst}”: {W.nome_estado(estado)}." if existe else
                            f"A instância “{inst}” ainda não existe: use “Conectar instância” para criá-la."),
                   "Teste de conexão")

        def tarefa_segura():
            try:
                return tarefa()
            except W.ErroEvolution as exc:
                D.registrar_verificacao(False, erro=str(exc))
                raise
        self._rodar(tarefa_segura, ok, "Testando a conexão com a Evolution API…")

    def alternar_ativo(self):
        c = D.configuracao()
        if c.ativo:
            D.salvar("ativo", "0")
        else:
            if not (c.url and c.tem_chave):
                E.erro(self, "Configure a URL e a API Key antes de ativar.", "WhatsApp Connect")
                return
            if not D.autorizados(True):
                if not E.confirmar(self, "WhatsApp Connect", "Nenhum número autorizado foi cadastrado. Sem eles, "
                                   "nenhuma mensagem será enviada ou respondida.\n\nAtivar mesmo assim?"):
                    return
            D.salvar("ativo", "1")
        self._atualizar_estado()

    # ------------------------------------------------------------------ ações: instância / QR
    def conectar(self, nome=None):
        c = D.configuracao()
        if not (c.url and c.tem_chave):
            E.erro(self, "Salve a URL e a API Key antes de conectar.", "WhatsApp Connect")
            return
        nome = nome or c.instancia

        def tarefa():
            cli = D.cliente()
            lista = cli.instancias()
            criada = None
            if not any(i["nome"] == nome for i in lista):
                criada = cli.criar_instancia(nome)
                lista = cli.instancias()
            qr = cli.conectar(nome)
            return lista, qr, criada

        def ok(r):
            lista, qr, criada = r
            D.sincronizar_instancias(lista)
            if qr.get("conectado"):
                D.registrar_estado_instancia("open")
                self._mostrar_qr(None, "Instância já conectada ao WhatsApp.")
            else:
                D.registrar_estado_instancia("connecting")
                self._mostrar_qr(qr.get("png"), "Abra o WhatsApp › Aparelhos conectados › Conectar aparelho e "
                                 "leia o QR Code." + (f"\nCódigo de pareamento: {qr['pareamento']}" if qr.get("pareamento") else ""))
                self._acompanhar(nome, 0)
            self._atualizar_estado()
            self.carregar_instancias_locais()
            self.nb.select(0)
        self._rodar(tarefa, ok, "Gerando o QR Code…")

    def _mostrar_qr(self, png_b64, texto):
        cv = self.qr_cv
        cv.delete("all")
        self._qr_img = None
        if png_b64:
            try:
                img = tk.PhotoImage(data=png_b64)
                fator = max(1, -(-max(img.width(), img.height()) // 190))
                self._qr_img = img.subsample(fator, fator) if fator > 1 else img
            except tk.TclError:
                self._qr_img = None
        if self._qr_img:
            cv.configure(width=self._qr_img.width(), height=self._qr_img.height())
            cv.create_image(0, 0, image=self._qr_img, anchor="nw")
            self.qr.configure(height=max(230, self._qr_img.height() + 70))
        else:
            cv.configure(width=240, height=150)
            U.desenhar_celular(cv, 120, 75, 110)
        self.qr_txt.configure(text=texto)

    def _acompanhar(self, nome, n):
        """Consulta o estado a cada 5 s por até 2 min enquanto o QR Code está na tela."""
        if self._poll:
            try:
                self.after_cancel(self._poll)
            except tk.TclError:
                pass
        if n >= 24:
            return

        def tarefa():
            return D.cliente().estado(nome)

        def ok(estado):
            D.registrar_estado_instancia(estado)
            self._atualizar_estado()
            if estado == "open":
                self._mostrar_qr(None, "WhatsApp conectado com sucesso.")
                return
            self._poll = self.after(5000, lambda: self._acompanhar(nome, n + 1))

        def falha(_):
            self._poll = self.after(5000, lambda: self._acompanhar(nome, n + 1))
        self._poll = self.after(10, lambda: E.em_segundo_plano(self, tarefa, ok, falha))

    def verificar_status(self):
        nome = D.obter("instancia")

        def ok(estado):
            D.registrar_verificacao(True, D.obter("servidor_versao"))
            D.registrar_estado_instancia(estado)
            self._atualizar_estado()
            if estado == "open":
                self._mostrar_qr(None, "WhatsApp conectado.")
        self._rodar(lambda: D.cliente().estado(nome), ok, "Verificando o status…")

    def reiniciar(self, nome=None):
        nome = nome or D.obter("instancia")
        self._rodar(lambda: D.cliente().reiniciar(nome), lambda _: (self.verificar_status()), "Reiniciando a instância…")

    def desconectar(self, nome=None):
        nome = nome or D.obter("instancia")
        if not E.confirmar(self, "Desconectar", f"Desconectar o WhatsApp da instância “{nome}”?\n"
                                                "Será preciso ler o QR Code novamente."):
            return

        def ok(_):
            D.registrar_estado_instancia("close")
            self._atualizar_estado()
            self._mostrar_qr(None, "Instância desconectada. Conecte para gerar um novo QR Code.")
            self.carregar_instancias_locais()
        self._rodar(lambda: D.cliente().desconectar(nome), ok, "Desconectando…")

    def enviar_teste(self):
        if not D.ligado("ativo"):
            E.erro(self, "Ative a integração antes de enviar a mensagem de teste.", "WhatsApp Connect")
            return
        lista = D.autorizados(True)
        if not lista:
            E.erro(self, "Cadastre um número autorizado para o teste.", "WhatsApp Connect")
            return
        a = lista[0]
        sel = self.tv_aut.selection() if hasattr(self, "tv_aut") else ()
        if sel:
            a = next((x for x in lista if str(x["id"]) == sel[0]), a)
        if not E.confirmar(self, "Teste de comunicação", f"Enviar uma mensagem de teste para "
                           f"{a['nome'] or ''} {W.formatar_numero(a['numero'])}?"):
            return
        from datetime import datetime
        mid, motivo = D.enfileirar_texto(a["numero"], "✅ AtivaLICITEI: teste de comunicação do WhatsApp Connect "
                                         f"({datetime.now():%d/%m/%Y %H:%M}).", "teste")
        if not mid:
            E.erro(self, motivo, "WhatsApp Connect")
            return
        self._rodar(lambda: D.processar_fila(limite=5), lambda r: (self._atualizar_estado(), self.mensagens.carregar(),
                    E.info(self, "Mensagem de teste enviada." if r["enviadas"] else
                           f"Não enviada agora: {r['motivo'] or 'verifique a aba Mensagens'}.", "WhatsApp Connect")),
                    "Enviando a mensagem de teste…")

    # ------------------------------------------------------------------ ações: webhook
    def salvar_webhook(self, silencioso=False) -> bool:
        try:
            D.salvar_webhook(self.ent_wh.valor(), self.var_host.get(), self.var_porta.get(), self.var_receb.get())
        except W.ErroEvolution as exc:
            E.erro(self, str(exc), "Webhook")
            return False
        D.segredo_webhook()  # garante o token
        self._atualizar_estado()
        if not silencioso:
            E.info(self, "Configuração do recebimento salva. O Worker aplica a mudança em até 1 minuto.", "Webhook")
        return True

    def aplicar_webhook(self):
        if not self.salvar_webhook(silencioso=True):
            return
        url = D.obter("webhook_url")
        if self.var_receb.get() != "webhook" or not url:
            E.erro(self, "Informe a URL de retorno (modo Webhook) antes de aplicar.", "Webhook")
            return
        inst, segredo = D.obter("instancia"), D.segredo_webhook()

        def ok(_):
            D.salvar("webhook_ativo", "1")
            self._atualizar_estado()
            E.info(self, "Webhook configurado na Evolution API (eventos: mensagens recebidas, conexão e QR Code).",
                   "Webhook")
        self._rodar(lambda: D.cliente().configurar_webhook(inst, url, segredo, True), ok, "Configurando o webhook…")

    def verificar_webhook(self):
        inst = D.obter("instancia")

        def ok(d):
            esperado = D.obter("webhook_url")
            ativo = d.get("ativo") and d.get("url") == esperado
            D.salvar("webhook_ativo", "1" if ativo else "0")
            self._atualizar_estado()
            E.info(self, f"Webhook no servidor: {'ativo' if d.get('ativo') else 'inativo'}\nURL: {d.get('url') or '—'}\n"
                         f"Eventos: {', '.join(d.get('eventos') or []) or '—'}"
                         + ("" if ativo or not d.get("url") else "\n\nA URL é diferente da configurada aqui."), "Webhook")
        self._rodar(lambda: D.cliente().consultar_webhook(inst), ok, "Consultando o webhook…")

    def copiar_token(self):
        self.clipboard_clear()
        self.clipboard_append(D.segredo_webhook())
        E.info(self, "Token copiado. Ele já é enviado automaticamente ao aplicar o webhook na Evolution "
                     "(cabeçalho X-AtivaLICITEI-Token).", "Webhook")

    def novo_token(self):
        if E.confirmar(self, "Novo token", "Gerar um novo token? O webhook atual deixará de ser aceito até que "
                                           "você clique em “Aplicar na Evolution”."):
            D.novo_segredo_webhook()
            D.salvar("webhook_ativo", "0")
            self._atualizar_estado()

    def salvar_notificacoes(self):
        D.salvar("alertas_radar", "1" if self.var_alertas.get() else "0")
        D.salvar("respostas_agente", "1" if self.var_agente.get() else "0")
        self._atualizar_estado()

    # ================================================================== aba Instâncias
    def _montar_instancias(self, pai):
        bar = tk.Frame(pai, bg=FUNDO)
        bar.pack(fill="x", pady=(12, 8))
        for txt, cmd, est in (("↻ Atualizar do servidor", self.atualizar_instancias, "Claro.TButton"),
                              ("＋ Criar instância", self.criar_instancia, "Verde.TButton"),
                              ("Usar como padrão", self.usar_instancia, "Claro.TButton"),
                              ("Conectar (QR Code)", lambda: self._acao_inst(self.conectar), "Claro.TButton"),
                              ("Reiniciar", lambda: self._acao_inst(self.reiniciar), "Claro.TButton"),
                              ("Desconectar", lambda: self._acao_inst(self.desconectar), "Claro.TButton"),
                              ("Excluir", self.excluir_instancia, "Claro.TButton")):
            ttk.Button(bar, text=txt, style=est, command=cmd).pack(side="left", padx=(0, 6))
        caixa = U.caixa(pai)
        caixa.pack(fill="both", expand=True)
        f, self.tv_inst = U.tabela(caixa, (("nome", "Instância", 220, "w"), ("estado", "Estado", 130, "center"),
                                           ("numero", "Número", 170, "center"), ("perfil", "Perfil", 200, "w"),
                                           ("integracao", "Integração", 160, "center"),
                                           ("verif", "Verificada em", 140, "center")), 14)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.lb_inst = tk.Label(pai, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb_inst.pack(fill="x", pady=(6, 0))

    def carregar_instancias_locais(self):
        tv = self.tv_inst
        tv.delete(*tv.get_children())
        padrao = D.obter("instancia")
        for i in D.instancias():
            nome = i["nome"] + ("  ★ padrão" if i["nome"] == padrao else "")
            tv.insert("", "end", iid=i["nome"], values=(nome, W.nome_estado(i["estado"]),
                                                        W.formatar_numero(i["numero"]) or "—", i["perfil"] or "—",
                                                        i["integracao"], U.data_br(i["verificada_em"])),
                      tags=("ok",) if i["estado"] == "open" else ())
        self.lb_inst.configure(text=f"Instância padrão: {padrao}. A lista é atualizada a partir do servidor Evolution.")

    def _inst_sel(self):
        s = self.tv_inst.selection()
        if not s:
            E.erro(self, "Selecione uma instância.", "Instâncias")
            return None
        return s[0]

    def _acao_inst(self, func):
        n = self._inst_sel()
        if n:
            func(n)

    def atualizar_instancias(self):
        def ok(lista):
            D.sincronizar_instancias(lista)
            self.carregar_instancias_locais()
        self._rodar(lambda: D.cliente().instancias(), ok, "Atualizando as instâncias…")

    def criar_instancia(self):
        from tkinter import simpledialog
        nome = simpledialog.askstring("Criar instância", "Nome da nova instância (sem espaços):", parent=self)
        if not nome:
            return
        try:
            nome = W.validar_instancia(nome)
        except W.ErroEvolution as exc:
            E.erro(self, str(exc), "Instâncias")
            return

        def tarefa():
            cli = D.cliente()
            cli.criar_instancia(nome)
            return cli.instancias()

        def ok(lista):
            D.sincronizar_instancias(lista)
            self.carregar_instancias_locais()
            E.info(self, f"Instância “{nome}” criada. Use “Conectar (QR Code)” para vincular o WhatsApp.", "Instâncias")
        self._rodar(tarefa, ok, "Criando a instância…")

    def usar_instancia(self):
        n = self._inst_sel()
        if n:
            D.salvar("instancia", n)
            est = next((i["estado"] for i in D.instancias() if i["nome"] == n), "")
            D.registrar_estado_instancia(est or "")
            self.ent_inst.definir(n)
            self.carregar_instancias_locais()
            self._atualizar_estado()

    def excluir_instancia(self):
        n = self._inst_sel()
        if not n or not E.confirmar(self, "Excluir instância", f"Excluir a instância “{n}” do servidor Evolution?\n"
                                    "Esta ação não pode ser desfeita."):
            return

        def tarefa():
            cli = D.cliente()
            cli.excluir_instancia(n)
            return cli.instancias()

        def ok(lista):
            D.sincronizar_instancias(lista)
            if n == D.obter("instancia"):
                D.registrar_estado_instancia("")
            self.carregar_instancias_locais()
            self._atualizar_estado()
        self._rodar(tarefa, ok, "Excluindo a instância…")

    # ================================================================== aba Números autorizados
    def _montar_autorizados(self, pai):
        form = U.caixa(pai)
        form.pack(fill="x", pady=(12, 10))
        g = tk.Frame(form, bg=BRANCO)
        g.pack(fill="x", padx=16, pady=12)
        self.var_num, self.var_nome = tk.StringVar(), tk.StringVar()
        self.var_rec, self.var_usa, self.var_atv = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.BooleanVar(value=True)
        U.rotulo(g, "Número (DDI + DDD + número)").grid(row=0, column=0, sticky="w")
        U.rotulo(g, "Nome").grid(row=0, column=1, sticky="w", padx=(12, 0))
        ttk.Entry(g, textvariable=self.var_num, width=22, font=(FONTE, 11)).grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(g, textvariable=self.var_nome, width=30, font=(FONTE, 11)).grid(row=1, column=1, sticky="w",
                                                                                  padx=(12, 0), pady=4)
        ttk.Checkbutton(g, text="Recebe alertas", variable=self.var_rec, style="Branco.TCheckbutton").grid(
            row=1, column=2, padx=(16, 0))
        ttk.Checkbutton(g, text="Pode usar o agente", variable=self.var_usa, style="Branco.TCheckbutton").grid(
            row=1, column=3, padx=(10, 0))
        ttk.Checkbutton(g, text="Ativo", variable=self.var_atv, style="Branco.TCheckbutton").grid(row=1, column=4,
                                                                                                padx=(10, 0))
        bt = tk.Frame(g, bg=BRANCO)
        bt.grid(row=2, column=0, columnspan=5, sticky="w", pady=(8, 0))
        ttk.Button(bt, text="Salvar número", style="Verde.TButton", command=self.salvar_autorizado).pack(side="left")
        ttk.Button(bt, text="Novo", style="Claro.TButton", command=self._limpar_aut).pack(side="left", padx=6)
        ttk.Button(bt, text="Excluir", style="Claro.TButton", command=self.excluir_autorizado).pack(side="left")
        ttk.Button(bt, text="Enviar teste ao selecionado", style="Claro.TButton", command=self.enviar_teste).pack(
            side="left", padx=6)
        self._aut_id = None
        caixa = U.caixa(pai)
        caixa.pack(fill="both", expand=True)
        f, self.tv_aut = U.tabela(caixa, (("nome", "Nome", 220, "w"), ("numero", "Número", 190, "center"),
                                          ("alertas", "Alertas", 90, "center"), ("agente", "Agente", 90, "center"),
                                          ("ativo", "Situação", 100, "center"), ("criado", "Cadastrado em", 140, "center")), 12)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.tv_aut.bind("<<TreeviewSelect>>", self._sel_aut)
        tk.Label(pai, text="Somente estes números recebem alertas e conversam com o agente. Mensagens de outros números "
                           "são registradas como ignoradas e nunca respondidas.", bg=FUNDO, fg=SUAVE,
                 font=(FONTE, 9), anchor="w").pack(fill="x", pady=(6, 0))

    def carregar_autorizados(self):
        tv = self.tv_aut
        tv.delete(*tv.get_children())
        for a in D.autorizados():
            tv.insert("", "end", iid=str(a["id"]), values=(a["nome"] or "—", W.formatar_numero(a["numero"]),
                                                           "Sim" if a["receber_alertas"] else "Não",
                                                           "Sim" if a["usar_agente"] else "Não",
                                                           "Ativo" if a["ativo"] else "Inativo", U.data_br(a["criado_em"])),
                      tags=() if a["ativo"] else ("suave",))

    def _sel_aut(self, _=None):
        s = self.tv_aut.selection()
        if not s:
            return
        a = next((x for x in D.autorizados() if str(x["id"]) == s[0]), None)
        if a:
            self._aut_id = a["id"]
            self.var_num.set(a["numero"])
            self.var_nome.set(a["nome"])
            self.var_rec.set(bool(a["receber_alertas"]))
            self.var_usa.set(bool(a["usar_agente"]))
            self.var_atv.set(bool(a["ativo"]))

    def _limpar_aut(self):
        self._aut_id = None
        self.var_num.set("")
        self.var_nome.set("")
        for v in (self.var_rec, self.var_usa, self.var_atv):
            v.set(True)
        self.tv_aut.selection_remove(*self.tv_aut.selection())

    def salvar_autorizado(self):
        try:
            D.salvar_autorizado(self.var_num.get(), self.var_nome.get(), self.var_rec.get(), self.var_usa.get(),
                                self.var_atv.get(), self._aut_id)
        except W.ErroEvolution as exc:
            E.erro(self, str(exc), "Números autorizados")
            return
        self._limpar_aut()
        self.carregar_autorizados()
        self._atualizar_estado()

    def excluir_autorizado(self):
        if self._aut_id and E.confirmar(self, "Excluir número", "Remover este número da lista de autorizados?"):
            D.excluir_autorizado(self._aut_id)
            self._limpar_aut()
            self.carregar_autorizados()
            self._atualizar_estado()

    def destroy(self):
        if self._poll:
            try:
                self.after_cancel(self._poll)
            except tk.TclError:
                pass
        super().destroy()


class TabelaMensagens(tk.Frame):
    """Fila de envio + histórico de mensagens (usada no WhatsApp Connect e na tela Histórico)."""

    def __init__(self, pai, permitir_acoes=True):
        super().__init__(pai, bg=FUNDO)
        U.estilos(self)
        bar = tk.Frame(self, bg=FUNDO)
        bar.pack(fill="x", pady=(0, 8))
        self.var_dir, self.var_st, self.var_busca = tk.StringVar(value="Todas"), tk.StringVar(value="Todos"), tk.StringVar()
        ttk.Combobox(bar, textvariable=self.var_dir, values=("Todas", "Enviadas", "Recebidas"), state="readonly",
                     width=11).pack(side="left")
        self._status = {"Todos": ""}
        self._status.update({v: k for k, v in D.NOME_STATUS.items()})
        ttk.Combobox(bar, textvariable=self.var_st, values=list(self._status), state="readonly", width=12).pack(
            side="left", padx=6)
        ent = ttk.Entry(bar, textvariable=self.var_busca, width=26)
        ent.pack(side="left")
        ent.bind("<Return>", lambda e: self.carregar())
        for v in (self.var_dir, self.var_st):
            v.trace_add("write", lambda *a: self.carregar())
        ttk.Button(bar, text="Filtrar", style="Claro.TButton", command=self.carregar).pack(side="left", padx=6)
        if permitir_acoes:
            ttk.Button(bar, text="Processar fila agora", style="Verde.TButton", command=self.processar).pack(side="right")
            ttk.Button(bar, text="Cancelar", style="Claro.TButton", command=self.cancelar).pack(side="right", padx=6)
            ttk.Button(bar, text="Reenviar", style="Claro.TButton", command=self.reenviar).pack(side="right")
        caixa = U.caixa(self)
        caixa.pack(fill="both", expand=True)
        f, self.tv = U.tabela(caixa, (("quando", "Data/hora", 130, "center"), ("dir", "Direção", 90, "center"),
                                      ("numero", "Número", 160, "center"), ("origem", "Origem", 130, "center"),
                                      ("status", "Situação", 100, "center"), ("tent", "Tent.", 50, "center"),
                                      ("conteudo", "Conteúdo / erro", 420, "w")), 14)
        f.pack(fill="both", expand=True, padx=1, pady=1)
        self.lb = tk.Label(self, text="", bg=FUNDO, fg=SUAVE, font=(FONTE, 9), anchor="w")
        self.lb.pack(fill="x", pady=(6, 0))

    def carregar(self):
        d = {"Todas": "", "Enviadas": "saida", "Recebidas": "entrada"}[self.var_dir.get()]
        lista = D.historico(d, self._status.get(self.var_st.get(), ""), self.var_busca.get().strip())
        tv = self.tv
        tv.delete(*tv.get_children())
        for m in lista:
            cont = m["conteudo"] or ""
            if m["tipo"] == "documento":
                cont = f"📄 {m['nome_arquivo'] or 'documento'} " + cont
            if m["erro"] and m["status"] in ("falha", "ignorada", "pendente", "cancelada"):
                cont = f"[{m['erro']}] " + cont
            tag = "falha" if m["status"] == "falha" else ("ok" if m["status"] in ("enviada", "processada") else
                                                         ("suave" if m["status"] in ("ignorada", "cancelada") else ""))
            tv.insert("", "end", iid=str(m["id"]), values=(
                U.data_br(m["enviada_em"] or m["criada_em"]), "→ Enviada" if m["direcao"] == "saida" else "← Recebida",
                W.formatar_numero(m["numero"]) if m["numero"] and m["numero"] != "?" else "—",
                D.ORIGENS.get(m["origem"], "Webhook" if m["origem"] == "webhook" else m["origem"]),
                D.NOME_STATUS.get(m["status"], m["status"]), m["tentativas"] or "", " ".join(cont.split())[:300]),
                tags=(tag,) if tag else ())
        c = D.contagens()
        self.lb.configure(text=f"{len(lista)} mensagem(ns) listada(s) • na fila: {c['pend']} • com falha: {c['falhas']} • "
                               f"enviadas hoje: {c['hoje']} • recebidas hoje: {c['recebidas']}")

    def _sel(self):
        s = self.tv.selection()
        return int(s[0]) if s else None

    def reenviar(self):
        mid = self._sel()
        if mid and D.reenviar(mid):
            self.carregar()
        elif mid:
            E.erro(self, "Somente mensagens enviadas com falha ou canceladas podem voltar para a fila.", "Mensagens")

    def cancelar(self):
        mid = self._sel()
        if mid and D.cancelar(mid):
            self.carregar()
        elif mid:
            E.erro(self, "Somente mensagens na fila ou com falha podem ser canceladas.", "Mensagens")

    def processar(self):
        def ok(r):
            self.carregar()
            E.info(self, f"Enviadas: {r['enviadas']} • reagendadas: {r['reagendadas']} • falhas: {r['falhas']}"
                         + (f"\n{r['motivo']}" if r["motivo"] else ""), "Fila de envio")
        E.em_segundo_plano(self, lambda: D.processar_fila(limite=20), ok,
                           lambda exc: E.erro(self, str(exc), "Fila de envio"))
