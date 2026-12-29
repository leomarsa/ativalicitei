"""
backup_ui.py - Aba "Backup e migração" de Configurações.

Exportar: gera um único arquivo com todos os dados (banco, relatórios, documentos do Radar e, com senha, as
credenciais cifradas) para levar a outro computador ou guardar como backup.
Importar: abre esse arquivo numa instalação (nova ou existente), confere, substitui os dados e reinicia o programa.
O trabalho pesado roda numa thread; a interface acompanha o progresso por uma fila (after()).
"""

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, simpledialog, ttk

import backup_crypto as BC
import backup_manager as BM
import backup_restore as BR
import database
import estilo as E

TEXTO_EXPORTAR = ("Gera um único arquivo com todos os dados do AtivaLICITEI: licitações, itens, cotações, "
                  "fornecedores, portfólio, despesas, logística, Radar, automações e configurações. Leve-o num "
                  "pendrive, disco externo ou nuvem para o novo computador.")
TEXTO_SENHA = ("As credenciais (chaves de API) ficam protegidas pelo Windows deste computador e não funcionam em "
               "outro. Com senha, elas vão no backup cifradas (AES-256-GCM) e o arquivo inteiro fica protegido. "
               "Guarde a senha: sem ela o backup não pode ser aberto.")
TEXTO_IMPORTAR = ("No computador novo: instale o AtivaLICITEI, copie o arquivo AtivaLICITEI_Backup_….zip (ou "
                  ".zip.aes) para a Área de Trabalho, Downloads ou um pendrive, escolha-o abaixo e clique em "
                  "Importar. Os dados atuais deste computador são substituídos pelos do arquivo (uma cópia do banco "
                  "atual fica guardada) e o programa reinicia.")


OPERACOES = {"exportacao": "Exportação", "importacao": "Importação", "automatico": "Automático"}
TEXTO_AUTOMATICO = ("O programa (ou o Worker, se estiver ligado) gera sozinho uma cópia de todos os dados no horário "
                    "marcado. A cópia automática não leva as credenciais nem tem senha; para migrar de computador, use "
                    "a exportação acima. Só os backups automáticos mais antigos são apagados; os manuais ficam.")


def mensagem_erro(exc) -> str:
    if isinstance(exc, BC.ErroSenha):
        return "Senha incorreta (ou arquivo adulterado)."
    if isinstance(exc, (BM.ErroBackup, BR.ErroRestauracao, BC.ErroCripto)):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


class AbaBackup(ttk.Frame):
    COLS = [("criado_em", "Data", 125, "w"), ("operacao", "Operação", 85, "w"), ("arquivo", "Arquivo", 250, "w"),
            ("tamanho", "Tamanho", 70, "e"), ("protegido", "Senha", 50, "center"),
            ("credenciais", "Credenciais", 75, "center"), ("resultado", "Resultado", 80, "w"),
            ("mensagem", "Detalhe", 150, "w")]

    COLS_ACHADOS = [("arquivo", "Arquivo", 280, "w"), ("tipo", "Tipo", 140, "w"), ("modificado", "Data", 120, "w"),
                    ("tamanho", "Tamanho", 70, "e"), ("pasta", "Pasta", 200, "w")]

    def __init__(self, master, app=None):
        super().__init__(master, padding=14)
        self.app = app
        self.fila = queue.Queue()
        self.cancelar = None
        self.ocupado = False
        self.columnconfigure(0, weight=1)
        ttk.Label(self, text="Backup e migração", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(self, text="Para instalar o AtivaLICITEI em outro computador: exporte aqui, instale o programa lá e "
                             "importe o arquivo. Também serve como cópia de segurança.", style="Suave.TLabel",
                  wraplength=860, justify="left").grid(row=1, column=0, sticky="w", pady=(2, 10))

        # ---------------------------------------------------------------- exportar
        ex = ttk.LabelFrame(self, text=" 1. Exportar (neste computador) ", padding=10)
        ex.grid(row=2, column=0, sticky="ew")
        ex.columnconfigure(1, weight=1)
        ttk.Label(ex, text=TEXTO_EXPORTAR, style="Suave.TLabel", wraplength=820, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        ttk.Label(ex, text="Salvar em").grid(row=1, column=0, sticky="w")
        self.v_destino = tk.StringVar(value=BM.destino_padrao())
        ttk.Entry(ex, textvariable=self.v_destino).grid(row=1, column=1, sticky="ew", padx=6)
        ttk.Button(ex, text="Escolher pasta…", command=self.escolher_destino).grid(row=1, column=2, sticky="e")
        self.v_arquivos = tk.BooleanVar(value=True)
        ttk.Checkbutton(ex, text="Incluir relatórios exportados e documentos baixados pelo Radar",
                        variable=self.v_arquivos).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.v_senha_on = tk.BooleanVar(value=True)
        ttk.Checkbutton(ex, text="Proteger com senha e levar as credenciais (recomendado)",
                        variable=self.v_senha_on, command=self._senha_estado).grid(
            row=3, column=0, columnspan=3, sticky="w")
        ttk.Label(ex, text=TEXTO_SENHA, style="Suave.TLabel", wraplength=820, justify="left").grid(
            row=4, column=0, columnspan=3, sticky="w", padx=(22, 0))
        fs = ttk.Frame(ex)
        fs.grid(row=5, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(4, 0))
        self.v_senha, self.v_senha2 = tk.StringVar(), tk.StringVar()
        ttk.Label(fs, text="Senha").pack(side="left")
        self.en_senha = ttk.Entry(fs, textvariable=self.v_senha, show="•", width=26)
        self.en_senha.pack(side="left", padx=(6, 14))
        ttk.Label(fs, text="Confirmar").pack(side="left")
        self.en_senha2 = ttk.Entry(fs, textvariable=self.v_senha2, show="•", width=26)
        self.en_senha2.pack(side="left", padx=6)
        ttk.Label(fs, text="mín. 12, letras e números", style="Suave.TLabel").pack(side="left")
        self.bt_exportar = ttk.Button(ex, text="Exportar backup agora", style="Accent.TButton", command=self.exportar)
        self.bt_exportar.grid(row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))

        # ---------------------------------------------------------------- importar
        im = ttk.LabelFrame(self, text=" 2. Importar (no computador novo) ", padding=10)
        im.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        im.columnconfigure(0, weight=1)
        ttk.Label(im, text=TEXTO_IMPORTAR, style="Suave.TLabel", wraplength=820, justify="left").grid(
            row=0, column=0, sticky="w")
        ttk.Label(im, text="Backups encontrados (pasta de backups, pasta do programa, Área de Trabalho, Downloads, "
                           "Documentos e pendrives). Se o seu não aparecer, use Procurar arquivo.",
                  style="Suave.TLabel", wraplength=820, justify="left").grid(row=1, column=0, sticky="w", pady=(6, 2))
        q, self.tv_achados = E.tabela_com_rolagem(im, self.COLS_ACHADOS, alturas=4)
        q.grid(row=2, column=0, sticky="ew")
        self.tv_achados.bind("<Double-1>", lambda e: self.importar_selecionado())
        self.achados = {}
        bi = ttk.Frame(im)
        bi.grid(row=3, column=0, sticky="w", pady=(8, 0))
        self.bt_importar = ttk.Button(bi, text="Importar selecionado", style="Accent.TButton",
                                      command=self.importar_selecionado)
        self.bt_importar.pack(side="left")
        self.bt_verificar = ttk.Button(bi, text="Só verificar",
                                       command=lambda: self.importar_selecionado(so_verificar=True))
        self.bt_verificar.pack(side="left", padx=(8, 0))
        self.bt_procurar = ttk.Button(bi, text="Procurar arquivo…", command=self.importar)
        self.bt_procurar.pack(side="left", padx=(8, 0))
        ttk.Button(bi, text="Atualizar lista", command=self.procurar_backups).pack(side="left", padx=(8, 0))

        # ---------------------------------------------------------------- automático
        self._montar_automatico(row=4)

        # ---------------------------------------------------------------- progresso
        pr = ttk.Frame(self)
        pr.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        pr.columnconfigure(0, weight=1)
        self.pb = ttk.Progressbar(pr, maximum=100)
        self.pb.grid(row=0, column=0, sticky="ew")
        self.bt_cancelar = ttk.Button(pr, text="Cancelar", command=self.cancelar_operacao, state="disabled")
        self.bt_cancelar.grid(row=0, column=1, padx=(8, 0))
        self.lb_etapa = ttk.Label(pr, text="", style="Suave.TLabel", wraplength=820, justify="left")
        self.lb_etapa.grid(row=1, column=0, columnspan=2, sticky="w")

        # ---------------------------------------------------------------- histórico
        hb = ttk.Frame(self)
        hb.grid(row=6, column=0, sticky="ew", pady=(10, 2))
        ttk.Label(hb, text="Histórico", style="Titulo.TLabel").pack(side="left")
        ttk.Button(hb, text="Abrir pasta de backups", command=self.abrir_pasta).pack(side="right")
        q, self.tv = E.tabela_com_rolagem(self, self.COLS, alturas=6)
        q.grid(row=7, column=0, sticky="nsew")
        self.tv.tag_configure("falha", foreground=E.NEGATIVO)
        self.carregar()
        self.procurar_backups()

    def _montar_automatico(self, row):
        import backup_agendado as BA
        au = ttk.LabelFrame(self, text=" 3. Backup automático (neste computador) ", padding=10)
        au.grid(row=row, column=0, sticky="ew", pady=(10, 0))
        au.columnconfigure(1, weight=1)
        ttk.Label(au, text=TEXTO_AUTOMATICO, style="Suave.TLabel", wraplength=820, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        cfg = BA.config()
        self.v_auto = tk.BooleanVar(value=cfg.ativo)
        ttk.Checkbutton(au, text="Fazer backup automático", variable=self.v_auto).grid(
            row=1, column=0, columnspan=3, sticky="w")
        linha = ttk.Frame(au)
        linha.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        rotulos = {v: k for k, v in BA.FREQUENCIAS.items()}
        self.v_auto_freq = tk.StringVar(value=BA.FREQUENCIAS[cfg.frequencia])
        ttk.Label(linha, text="Frequência").pack(side="left")
        ttk.Combobox(linha, textvariable=self.v_auto_freq, values=list(rotulos), state="readonly", width=10).pack(
            side="left", padx=(6, 14))
        ttk.Label(linha, text="Horário").pack(side="left")
        self.v_auto_hora = tk.StringVar(value=cfg.hora)
        ttk.Entry(linha, textvariable=self.v_auto_hora, width=7).pack(side="left", padx=(6, 14))
        ttk.Label(linha, text="Guardar os últimos").pack(side="left")
        self.v_auto_manter = tk.StringVar(value=str(cfg.manter))
        ttk.Spinbox(linha, from_=1, to=365, textvariable=self.v_auto_manter, width=5).pack(side="left", padx=6)
        ttk.Label(linha, text="backups automáticos").pack(side="left")
        ttk.Label(au, text="Pasta").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.v_auto_destino = tk.StringVar(value=cfg.destino)
        ttk.Entry(au, textvariable=self.v_auto_destino).grid(row=3, column=1, sticky="ew", padx=6, pady=(6, 0))
        ttk.Button(au, text="Escolher pasta…", command=self._escolher_destino_auto).grid(
            row=3, column=2, sticky="e", pady=(6, 0))
        ttk.Label(au, text="Em branco: a pasta de backups do programa. De preferência, um disco externo ou uma pasta "
                           "sincronizada com a nuvem.", style="Suave.TLabel").grid(
            row=4, column=1, columnspan=2, sticky="w", padx=6)
        self.v_auto_arquivos = tk.BooleanVar(value=cfg.arquivos)
        ttk.Checkbutton(au, text="Incluir relatórios exportados e documentos baixados pelo Radar (arquivo maior)",
                        variable=self.v_auto_arquivos).grid(row=5, column=0, columnspan=3, sticky="w", pady=(4, 0))
        ba = ttk.Frame(au)
        ba.grid(row=6, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        ttk.Button(ba, text="Salvar agendamento", style="Accent.TButton", command=self.salvar_automatico).pack(
            side="left")
        self.lb_auto = ttk.Label(ba, text=BA.resumo(cfg), style="Suave.TLabel", wraplength=600, justify="left")
        self.lb_auto.pack(side="left", padx=(12, 0))
        self._rotulos_freq = rotulos

    def _escolher_destino_auto(self):
        pasta = filedialog.askdirectory(parent=self, title="Pasta dos backups automáticos",
                                        initialdir=self.v_auto_destino.get() or BM.destino_padrao())
        if pasta:
            self.v_auto_destino.set(pasta)

    def salvar_automatico(self) -> bool:
        import backup_agendado as BA
        try:
            manter = int(self.v_auto_manter.get())
        except ValueError:
            manter = 0
        cfg = BA.Config(ativo=self.v_auto.get(), frequencia=self._rotulos_freq.get(self.v_auto_freq.get(), ""),
                        hora=self.v_auto_hora.get(), destino=self.v_auto_destino.get().strip(), manter=manter,
                        arquivos=self.v_auto_arquivos.get())
        erros = BA.validar(cfg)
        if not erros and cfg.ativo:
            try:
                BM.validar_destino(cfg.pasta)
            except BM.ErroBackup as exc:
                erros.append(str(exc))
        if erros:
            E.erro(self, "\n".join(erros), "Backup automático")
            return False
        BA.salvar(cfg)
        self.lb_auto.configure(text="Agendamento salvo. " + BA.resumo())
        return True

    # ------------------------------------------------------------------ utilidades
    def carregar(self):
        self.tv.delete(*self.tv.get_children())
        for r in BM.historico():
            self.tv.insert("", "end", iid=str(r["id"]), tags=("falha",) if r["resultado"] == "falha" else (),
                           values=(r["criado_em"], OPERACOES.get(r["operacao"], r["operacao"]),
                                   r["arquivo"], BM.formatar_bytes(r["tamanho"]),
                                   "sim" if r["criptografado"] else "não", r["credenciais"] or 0,
                                   {"concluido": "Concluído", "falha": "Falha", "cancelado": "Cancelado"}.get(
                                       r["resultado"], r["resultado"]), r["mensagem"]))

    def procurar_backups(self):
        """Procura em segundo plano (pendrive ou unidade de rede lenta não trava a tela)."""
        def mostrar(lista):
            self.tv_achados.delete(*self.tv_achados.get_children())
            self.achados = {}
            for n, a in enumerate(lista):
                iid = str(n)
                self.achados[iid] = a["caminho"]
                self.tv_achados.insert("", "end", iid=iid, values=(a["arquivo"], a["tipo"], a["modificado"],
                                                                   BM.formatar_bytes(a["tamanho"]), a["pasta"]))
            if lista:
                self.tv_achados.selection_set("0")
        E.em_segundo_plano(self, BM.localizar_backups, mostrar, lambda exc: mostrar([]))

    def importar_selecionado(self, so_verificar: bool = False):
        sel = self.tv_achados.selection()
        if not sel or sel[0] not in self.achados:
            return self.importar(so_verificar=so_verificar)
        return self.importar(self.achados[sel[0]], so_verificar=so_verificar)

    def _senha_estado(self):
        estado = "normal" if self.v_senha_on.get() else "disabled"
        self.en_senha.configure(state=estado)
        self.en_senha2.configure(state=estado)

    def escolher_destino(self):
        pasta = filedialog.askdirectory(parent=self, title="Onde salvar o backup",
                                        initialdir=self.v_destino.get() or BM.destino_padrao())
        if pasta:
            self.v_destino.set(pasta)

    def abrir_pasta(self):
        pasta = BM.destino_padrao()
        os.makedirs(pasta, exist_ok=True)
        E.abrir_no_sistema(pasta)

    def _ocupar(self, sim: bool):
        self.ocupado = sim
        for b in (self.bt_exportar, self.bt_importar, self.bt_verificar, self.bt_procurar):
            b.configure(state="disabled" if sim else "normal")
        self.bt_cancelar.configure(state="normal" if sim else "disabled")
        if not sim:
            self.cancelar = None
        pagina = self.master
        while pagina is not None and not isinstance(pagina, E.Dialogo):
            pagina = getattr(pagina, "master", None)
        if pagina is not None:
            pagina.protocol("WM_DELETE_WINDOW", self._aviso_ocupado if sim else pagina.destroy)

    def _aviso_ocupado(self):
        E.info(self, "Aguarde o fim do backup/importação (ou clique em Cancelar) antes de fechar.", "Em andamento")

    def cancelar_operacao(self):
        if self.cancelar is not None:
            self.cancelar.set()
            self.lb_etapa.configure(text="Cancelando…")

    def _rodar(self, tarefa, ao_concluir, ao_falhar):
        """tarefa(progresso, cancelar) numa thread; o progresso chega pela fila."""
        self._ocupar(True)
        self.cancelar = threading.Event()
        cancelar = self.cancelar
        fila = self.fila

        def progresso(p):
            fila.put(("p", p))

        def rodar():
            try:
                fila.put(("ok", tarefa(progresso, cancelar)))
            except BaseException as exc:  # noqa: BLE001 - vai para a interface
                fila.put(("erro", exc))

        threading.Thread(target=rodar, daemon=True).start()
        E.agendar(self, 100, lambda: self._ler_fila(ao_concluir, ao_falhar))

    def _ler_fila(self, ao_concluir, ao_falhar):
        try:
            while True:
                tipo, valor = self.fila.get_nowait()
                if tipo == "p":
                    self.pb["value"] = valor.percentual
                    self.lb_etapa.configure(text=f"{valor.etapa}{' — ' + valor.arquivo if valor.arquivo else ''}")
                    if not valor.cancelavel:
                        self.bt_cancelar.configure(state="disabled")
                    continue
                self._ocupar(False)
                (ao_concluir if tipo == "ok" else ao_falhar)(valor)
                return
        except queue.Empty:
            pass
        E.agendar(self, 100, lambda: self._ler_fila(ao_concluir, ao_falhar))

    # ------------------------------------------------------------------ exportar
    def exportar(self):
        if self.ocupado:
            return
        senha = None
        if self.v_senha_on.get():
            senha = self.v_senha.get()
            if senha != self.v_senha2.get():
                return E.erro(self, "A senha e a confirmação não conferem.")
            erros = BC.validar_senha(senha)
            if erros:
                return E.erro(self, " ".join(erros))
        destino, arquivos = self.v_destino.get().strip(), self.v_arquivos.get()

        def tarefa(progresso, cancelar):
            return BM.exportar(destino, senha=senha, incluir_credenciais=bool(senha), incluir_arquivos=arquivos,
                               progresso=progresso, cancelar=cancelar)

        def ok(r):
            self.v_senha.set("")
            self.v_senha2.set("")
            self.carregar()
            texto = (f"Backup gerado e verificado:\n{r['caminho']}\n\nTamanho: {BM.formatar_bytes(r['tamanho'])}\n"
                     f"Credenciais incluídas: {r.get('credenciais', 0)}\n\nConteúdo:\n"
                     f"{BM.texto_resumo(r.get('conteudo'))}"
                     + ("\nProtegido por senha: guarde-a, ela será pedida na importação." if senha else
                        "\nSem senha: as credenciais (chaves de API) não foram incluídas.")
                     + ("\n\n" + "\n".join(r["avisos"]) if r.get("avisos") else ""))
            self.lb_etapa.configure(text=f"Backup concluído: {r['arquivo']}")
            if E.confirmar(self, "Backup concluído", texto + "\n\nAbrir a pasta do arquivo?"):
                E.abrir_no_sistema(os.path.dirname(r["caminho"]))

        def falha(exc):
            self.carregar()
            self.pb["value"] = 0
            if isinstance(exc, BM.Cancelado):
                self.lb_etapa.configure(text="Backup cancelado. Nenhum arquivo foi gerado.")
                return
            self.lb_etapa.configure(text="Falha no backup.")
            E.erro(self, mensagem_erro(exc), "Backup não gerado")

        self._rodar(tarefa, ok, falha)

    # ------------------------------------------------------------------ importar
    def importar(self, caminho: str = None, senha: str = None, so_verificar: bool = False):
        if self.ocupado:
            return
        caminho = caminho or filedialog.askopenfilename(
            parent=self, title="Escolha o backup do AtivaLICITEI", initialdir=BM.destino_padrao(),
            filetypes=[("Backup do AtivaLICITEI", ("*.zip", "*.aes")),
                       ("Cópia do banco", ("*.sqlite3", "*.db")), ("Todos os arquivos", "*.*")])
        if not caminho:
            return
        if BC.eh_cifrado(caminho) and senha is None:
            senha = simpledialog.askstring("Backup protegido", "Senha usada na exportação:", show="•", parent=self)
            if not senha:
                return

        def ok(pacote):
            if so_verificar:
                info = BR.informacoes(pacote)
                BR.descartar(pacote)
                self.lb_etapa.configure(text=f"Backup íntegro: {info['arquivo']}")
                return E.info(self, f"O backup está íntegro (SHA-256 de todos os arquivos conferido"
                                    f"{' e senha correta' if info['criptografado'] else ''}).\n\n"
                                    f"Criado em {info['criado_em']} no computador {info['computador'] or '—'} "
                                    f"(versão {info['versao_app']}).\nCredenciais: {info['credenciais']}  ·  "
                                    f"relatórios e documentos: {info['documentos']}\n\nConteúdo:\n"
                                    f"{BM.texto_resumo(info['conteudo'])}\n\nNada foi alterado.", "Backup verificado")
            self._confirmar_importacao(pacote)

        def falha(exc):
            self.pb["value"] = 0
            if isinstance(exc, BC.ErroSenha):
                self.lb_etapa.configure(text="Senha incorreta.")
                if E.confirmar(self, "Senha incorreta", "Senha incorreta (ou arquivo adulterado). Tentar de novo?"):
                    self.importar(caminho, so_verificar=so_verificar)
                return
            if isinstance(exc, BM.Cancelado):
                self.lb_etapa.configure(text="Importação cancelada. Nada foi alterado.")
                return
            self.lb_etapa.configure(text="O backup não pôde ser aberto. Nada foi alterado.")
            E.erro(self, mensagem_erro(exc), "Backup inválido")

        self._rodar(lambda p, c: BR.preparar(caminho, senha, progresso=p, cancelar=c), ok, falha)

    def _confirmar_importacao(self, pacote):
        info, comp = BR.informacoes(pacote), BR.compatibilidade(pacote.manifesto)
        resumo = (f"Arquivo: {info['arquivo']}\nCriado em: {info['criado_em']} no computador "
                  f"{info['computador'] or '—'}\nVersão do programa: {info['versao_app']}  ·  banco: "
                  f"{info['versao_banco']}\nRelatórios e documentos: {info['documentos']}  ·  credenciais: "
                  f"{info['credenciais']}\nTamanho: {BM.formatar_bytes(info['tamanho'])}\n\nConteúdo:\n"
                  f"{BM.texto_resumo(info['conteudo'])}")
        if comp["bloqueios"]:
            BR.descartar(pacote)
            self.lb_etapa.configure(text="Importação não permitida. Nada foi alterado.")
            return E.erro(self, resumo + "\n\n" + "\n".join(comp["bloqueios"]), "Importação não permitida")
        if not E.confirmar(self, "Importar backup", resumo + "\n\n" + "\n\n".join(comp["avisos"])
                           + "\n\nImportar agora? O AtivaLICITEI será reiniciado no final."):
            BR.descartar(pacote)
            self.lb_etapa.configure(text="Importação cancelada. Nada foi alterado.")
            return None

        def tarefa(progresso, cancelar):
            try:
                return BR.importar(pacote, progresso=progresso, cancelar=cancelar)
            finally:
                BR.descartar(pacote)

        def ok(r):
            self.lb_etapa.configure(text="Importação concluída.")
            texto = ("Dados importados com sucesso.\n\n"
                     f"Credenciais importadas: {r.get('credenciais', 0)}\n"
                     f"Relatórios e documentos copiados: {r.get('arquivos', 0)}\n"
                     f"Cópia dos dados anteriores: {r.get('copia_anterior', '')}"
                     + ("\n\n" + "\n".join(r["avisos"]) if r.get("avisos") else "")
                     + "\n\nO AtivaLICITEI será reiniciado agora.")
            E.info(self, texto, "Importação concluída")
            reiniciar_programa(self.app or self.winfo_toplevel().master)

        def falha(exc):
            self.carregar()
            self.pb["value"] = 0
            if isinstance(exc, BM.Cancelado):
                self.lb_etapa.configure(text="Importação cancelada. Nada foi alterado.")
                return
            self.lb_etapa.configure(text="Falha na importação.")
            E.erro(self, mensagem_erro(exc), "Importação não concluída")

        self._rodar(tarefa, ok, falha)


def comando_reinicio() -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")]


def reiniciar_programa(app, popen=subprocess.Popen):
    """Fecha o AtivaLICITEI sem gravar nada e abre de novo (depois de importar um backup).

    Ao destruir a janela principal, eventos pendentes (Copiloto, menu lateral, layout adaptável, fechamento de
    Configurações) ainda podem chegar a widgets já destruídos e gerar TclError; durante o encerramento eles são
    ignorados em silêncio, sem abrir janelas de "Erro inesperado"."""
    database.fechar()
    if app is not None:
        try:
            app.report_callback_exception = lambda *a: None
            app._encerrando = True
            app.withdraw()
        except tk.TclError:
            pass
        try:
            app.destroy()
        except tk.TclError:
            pass
    try:
        opcoes = {"close_fds": True, "cwd": os.path.dirname(comando_reinicio()[-1])}
        if sys.platform == "win32":
            opcoes["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
        popen(comando_reinicio(), **opcoes)
    except OSError:
        pass                     # sem reinício automático: o usuário abre o programa de novo
