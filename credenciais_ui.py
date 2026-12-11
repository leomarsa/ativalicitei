"""
credenciais_ui.py - Configurações › Segurança e Credenciais.

Mostra as credenciais SEMPRE mascaradas (nunca a chave completa em tabelas ou logs). Cadastro com campo mascarado,
teste de conexão em segundo plano, ativar/desativar, exclusão com confirmação, remoção do armazenamento anterior
(só depois de conferida a migração), exportação/importação protegidas por senha e restrição de acesso ao banco.
"""

import queue
import re
import threading
import tkinter as tk
from tkinter import filedialog, ttk

import credenciais as C
import estilo as E

AVISO = ("As chaves ficam cifradas no banco (AES-256-GCM, chave mestra protegida pela DPAPI do seu usuário do "
         "Windows). Backups do banco levam só o conteúdo cifrado; em outro computador ou usuário, use a exportação "
         "protegida por senha ou cadastre as chaves de novo. A criptografia em repouso não protege contra o "
         "comprometimento do próprio usuário do Windows ou do processo do programa.")


def _data(txt) -> str:
    """'2026-12-11 01:30:00' -> '11/12/26 01:30'."""
    t = str(txt or "")
    if len(t) < 16:
        return "—"
    return f"{t[8:10]}/{t[5:7]}/{t[2:4]} {t[11:16]}"


class AbaCredenciais(ttk.Frame):
    COLS = [("provedor", "Provedor", 125, "w"), ("rotulo", "Integração", 185, "w"),
            ("mascarada", "Credencial", 125, "w"), ("cripto", "Criptografia", 150, "w"),
            ("integridade", "Integridade", 80, "w"), ("situacao", "Situação", 65, "center"),
            ("conexao", "Conexão", 150, "w"), ("atualizada", "Atualizada", 110, "center"),
            ("teste", "Último teste", 110, "center")]

    def __init__(self, master):
        super().__init__(master, padding=14)
        self.fila = queue.Queue()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        ttk.Label(self, text="Segurança e Credenciais", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        self.lb_resumo = ttk.Label(self, text="", style="Suave.TLabel")
        self.lb_resumo.grid(row=1, column=0, sticky="w", pady=(2, 4))
        ttk.Label(self, text=AVISO, style="Suave.TLabel", wraplength=1000, justify="left").grid(
            row=2, column=0, sticky="w", pady=(0, 8))
        q, self.tv = E.tabela_com_rolagem(self, self.COLS, alturas=9)
        q.grid(row=3, column=0, sticky="nsew")
        self.tv.bind("<Double-1>", lambda e: self.alterar())
        self.tv.tag_configure("inativa", foreground=E.TEXTO_SUAVE)
        self.tv.tag_configure("erro", foreground=E.NEGATIVO)
        bts = ttk.Frame(self)
        bts.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        for txt, cmd, estilo in (("＋ Cadastrar credencial", self.cadastrar, "Accent.TButton"),
                                 ("Alterar", self.alterar, None), ("Testar conexão", self.testar, None),
                                 ("Ativar / desativar", self.alternar, None), ("Excluir", self.excluir, None)):
            ttk.Button(bts, text=txt, command=cmd, **({"style": estilo} if estilo else {})).pack(side="left", padx=(0, 6))
        bt2 = ttk.Frame(self)
        bt2.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        self.bt_legado = ttk.Button(bt2, text="Remover armazenamento anterior…", command=self.remover_legado)
        self.bt_legado.pack(side="left", padx=(0, 6))
        ttk.Button(bt2, text="Exportar com senha…", command=self.exportar).pack(side="left", padx=(0, 6))
        ttk.Button(bt2, text="Importar arquivo…", command=self.importar).pack(side="left", padx=(0, 6))
        ttk.Button(bt2, text="Restringir acesso ao banco…", command=self.restringir).pack(side="left", padx=(0, 6))
        ttk.Button(bt2, text="Eventos", command=self.ver_eventos).pack(side="left")
        self.lb_status = ttk.Label(self, text="", style="Suave.TLabel")
        self.lb_status.grid(row=6, column=0, sticky="w", pady=(6, 0))
        self._after = E.agendar(self, 200, self._ler_fila)
        self.carregar()

    # ------------------------------------------------------------ dados
    def carregar(self):
        r = C.resumo()
        self.lb_resumo.configure(text=f"Proteção: {r['metodo']} · usuário do Windows: {r['usuario'] or '—'} · "
                                      f"{r['ativas']} ativa(s) de {r['total']} credencial(is)")
        self.tv.delete(*self.tv.get_children())
        for d in C.listar():
            tags = ("erro",) if d["integridade"] != "íntegra" else (() if d["ativo"] else ("inativa",))
            self.tv.insert("", "end", iid=d["nome_credencial"], tags=tags, values=(
                d["provedor"], d["rotulo"], d["mascarada"] or "—", d["criptografia"],
                "íntegra" if d["integridade"] == "íntegra" else "ilegível", "Ativa" if d["ativo"] else "Inativa",
                d["status_conexao"] or "não testada", _data(d["atualizado_em"]), _data(d["ultimo_teste"])))
        pend = C.legado_pendente()
        self.bt_legado.configure(state="normal" if pend else "disabled",
                                 text=f"Remover armazenamento anterior ({len(pend)})…" if pend else
                                 "Remover armazenamento anterior…")

    def _sel(self):
        s = self.tv.selection()
        if not s:
            E.erro(self, "Selecione uma credencial na tabela.", "Nenhuma credencial selecionada")
            return None
        return s[0]

    # ------------------------------------------------------------ ações
    def cadastrar(self):
        DialogoCredencial(self, None, ao_salvar=self.carregar).mostrar()

    def alterar(self):
        n = self._sel()
        if n:
            DialogoCredencial(self, n, ao_salvar=self.carregar).mostrar()

    def alternar(self):
        n = self._sel()
        if not n:
            return
        ativa = self.tv.set(n, "situacao") == "Ativa"
        if ativa and not E.confirmar(self, "Desativar credencial", "Desativar esta credencial? As integrações que "
                                                                  "dependem dela deixam de funcionar até reativar."):
            return
        C.ativar(n, not ativa)
        self.carregar()

    def excluir(self):
        n = self._sel()
        if not n:
            return
        if E.confirmar(self, "Excluir credencial", f"Excluir definitivamente a credencial \"{self.tv.set(n, 'rotulo')}\" "
                                                   f"({self.tv.set(n, 'provedor')})?\nEla precisará ser cadastrada de novo."):
            import segredos
            segredos.salvar(n, "")          # remove do cofre e do armazenamento anterior
            self.carregar()

    def testar(self):
        n = self._sel()
        if not n:
            return
        self.lb_status.configure(text=f"Testando {self.tv.set(n, 'provedor')}…")

        def rodar():
            try:
                self.fila.put(C.testar(n))
            except Exception as exc:  # noqa: BLE001
                self.fila.put((False, type(exc).__name__))
        threading.Thread(target=rodar, daemon=True).start()

    def _ler_fila(self):
        try:
            while True:
                ok, msg = self.fila.get_nowait()
                self.lb_status.configure(text=("✔ " if ok else "✖ ") + msg)
                self.carregar()
        except queue.Empty:
            pass
        try:
            self._after = E.agendar(self, 250, self._ler_fila)
        except tk.TclError:
            pass

    def remover_legado(self):
        pend = C.legado_pendente()
        if not pend:
            return
        nomes = ", ".join(n for n, _ in pend)
        if not E.confirmar(self, "Remover armazenamento anterior",
                           f"As credenciais {nomes} já estão no cofre criptografado e foram conferidas.\n\n"
                           "Remover as cópias antigas (Gerenciador de Credenciais do Windows / arquivos DPAPI)?"):
            return
        feitas, erros = [], []
        for n, _ in pend:
            try:
                if C.remover_legado(n):
                    feitas.append(n)
            except C.ErroCredencial as exc:
                erros.append(f"{n}: {exc}")
        self.carregar()
        E.info(self, f"Removidas: {', '.join(feitas) or 'nenhuma'}" + ("\n" + "\n".join(erros) if erros else ""))

    def exportar(self):
        d = DialogoSenha(self, confirmar=True)
        self.wait_window(d)
        if not d.senha:
            return
        caminho = filedialog.asksaveasfilename(parent=self, title="Exportar credenciais (arquivo cifrado)",
                                               defaultextension=".alcred",
                                               filetypes=[("Credenciais AtivaLICITEI", "*.alcred")])
        if not caminho:
            return
        try:
            n = C.exportar(caminho, d.senha)
        except C.ErroCredencial as exc:
            E.erro(self, str(exc))
            return
        E.info(self, f"{n} credencial(is) exportada(s) cifradas com a sua senha.\nGuarde a senha: sem ela o arquivo "
                     "não pode ser aberto.")

    def importar(self):
        caminho = filedialog.askopenfilename(parent=self, title="Importar credenciais",
                                             filetypes=[("Credenciais AtivaLICITEI", "*.alcred"), ("Todos", "*.*")])
        if not caminho:
            return
        d = DialogoSenha(self, confirmar=False)
        self.wait_window(d)
        if not d.senha:
            return
        try:
            dados = C.ler_exportacao(caminho, d.senha)
        except C.ErroCredencial as exc:
            E.erro(self, str(exc))
            return
        existentes = [n for n in dados if C.existe(n, somente_ativa=False)]
        txt = f"Importar {len(dados)} credencial(is)?"
        if existentes:
            txt += f"\nSerão substituídas: {', '.join(existentes)}."
        if E.confirmar(self, "Importar credenciais", txt):
            n = C.importar(dados)
            self.carregar()
            E.info(self, f"{n} credencial(is) importada(s) e cifradas neste computador.")

    def restringir(self):
        if not E.confirmar(self, "Restringir acesso ao banco",
                           "Restringir a pasta do banco de dados ao seu usuário do Windows (mais SYSTEM e "
                           "Administradores)? Outros usuários deste computador deixarão de abrir o banco."):
            return
        try:
            E.info(self, C.restringir_acesso_banco())
        except (C.ErroCredencial, OSError) as exc:
            E.erro(self, str(exc))

    def ver_eventos(self):
        DialogoEventos(self).mostrar()


class DialogoCredencial(E.Dialogo):
    """Cadastrar ou alterar uma credencial (campo mascarado por padrão)."""

    OUTRA = "Outra integração (personalizada)"

    def __init__(self, master, nome=None, ao_salvar=None):
        super().__init__(master, "Alterar credencial" if nome else "Cadastrar credencial", 560, 330)
        self.nome, self.ao_salvar = nome, ao_salvar
        c = ttk.Frame(self, padding=18)
        c.pack(fill="both", expand=True)
        c.columnconfigure(1, weight=1)
        ttk.Label(c, text="Integração").grid(row=0, column=0, sticky="w", pady=4)
        existentes = {d["nome_credencial"] for d in C.listar(mascarar_valores=False)}
        self.opcoes = {f"{i.provedor} — {i.rotulo}": i.nome for i in C.CATALOGO.values()
                       if (nome == i.nome) or (not nome and i.nome not in existentes and not i.gerado)}
        if not nome:
            self.opcoes[self.OUTRA] = ""
        self.var_int = tk.StringVar()
        vals = list(self.opcoes)
        if nome and nome not in C.CATALOGO:
            rot = f"{C.integracao(nome).provedor} — personalizada"
            self.opcoes = {rot: nome}
            vals = [rot]
        self.var_int.set(next((k for k, v in self.opcoes.items() if v == nome), vals[0] if vals else ""))
        cb = ttk.Combobox(c, textvariable=self.var_int, values=vals, state="disabled" if nome else "readonly", width=46)
        cb.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        cb.bind("<<ComboboxSelected>>", lambda e: self._tipo())
        self.fr_outra = ttk.Frame(c)
        self.fr_outra.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.fr_outra.columnconfigure(1, weight=1)
        self.var_prov, self.var_id = tk.StringVar(), tk.StringVar()
        ttk.Label(self.fr_outra, text="Serviço").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(self.fr_outra, textvariable=self.var_prov).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(self.fr_outra, text="Identificador").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(self.fr_outra, textvariable=self.var_id).grid(row=1, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(c, text="Credencial (API Key / token)").grid(row=2, column=0, sticky="w", pady=(10, 4))
        self.var_val = tk.StringVar()
        self.ent = ttk.Entry(c, textvariable=self.var_val, show="•")
        self.ent.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=(10, 4))
        self.var_mostrar = tk.BooleanVar(value=False)
        ttk.Checkbutton(c, text="Mostrar enquanto digito", variable=self.var_mostrar,
                        command=lambda: self.ent.configure(show="" if self.var_mostrar.get() else "•")).grid(
            row=3, column=1, sticky="w", padx=(8, 0))
        ttk.Label(c, text="A chave é cifrada antes de ir para o banco e nunca aparece completa nas telas ou nos logs.",
                  style="Suave.TLabel", wraplength=500).grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        b = ttk.Frame(c)
        b.grid(row=5, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right", padx=8)
        self._tipo()
        self.ent.focus_set()

    def _tipo(self):
        if self.opcoes.get(self.var_int.get(), None) == "":
            self.fr_outra.grid()
        else:
            self.fr_outra.grid_remove()

    def salvar(self):
        valor = self.var_val.get().strip()
        nome = self.opcoes.get(self.var_int.get())
        provedor = None
        if nome == "":
            ident = re.sub(r"[^a-z0-9_]+", "_", self.var_id.get().strip().lower()).strip("_")[:40]
            provedor = self.var_prov.get().strip()
            if not ident or not provedor:
                E.erro(self, "Informe o serviço e um identificador para a credencial personalizada.")
                return
            nome = "custom_" + ident
        if not nome:
            E.erro(self, "Escolha a integração.")
            return
        try:
            C.salvar(nome, valor, provedor=provedor)
        except C.ErroCredencial as exc:
            E.erro(self, str(exc))
            return
        finally:
            self.var_val.set("")              # não mantém a chave na tela
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


class DialogoSenha(E.Dialogo):
    def __init__(self, master, confirmar: bool):
        super().__init__(master, "Senha da exportação", 460, 250 if confirmar else 190)
        self.senha = None
        self.confirmar = confirmar
        c = ttk.Frame(self, padding=18)
        c.pack(fill="both", expand=True)
        c.columnconfigure(1, weight=1)
        self.v1, self.v2 = tk.StringVar(), tk.StringVar()
        ttk.Label(c, text="Senha").grid(row=0, column=0, sticky="w", pady=4)
        e1 = ttk.Entry(c, textvariable=self.v1, show="•")
        e1.grid(row=0, column=1, sticky="ew", padx=(8, 0))
        if confirmar:
            ttk.Label(c, text="Confirme").grid(row=1, column=0, sticky="w", pady=4)
            ttk.Entry(c, textvariable=self.v2, show="•").grid(row=1, column=1, sticky="ew", padx=(8, 0))
            ttk.Label(c, text="Mínimo de 12 caracteres, misturando letras, números ou símbolos. A senha não é "
                              "guardada.", style="Suave.TLabel", wraplength=400).grid(row=2, column=0, columnspan=2,
                                                                                    sticky="w", pady=(8, 0))
        b = ttk.Frame(c)
        b.grid(row=3, column=0, columnspan=2, sticky="e", pady=(14, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(b, text="OK", style="Accent.TButton", command=self.ok).pack(side="right", padx=8)
        e1.focus_set()
        self.mostrar()

    def ok(self):
        s = self.v1.get()
        if self.confirmar:
            erros = C.validar_senha(s)
            if s != self.v2.get():
                erros.append("As senhas não conferem.")
            if erros:
                E.erro(self, "\n".join(erros))
                return
        elif not s:
            return
        self.senha = s
        self.destroy()


class DialogoEventos(E.Dialogo):
    def __init__(self, master):
        super().__init__(master, "Eventos das credenciais", 820, 440)
        c = ttk.Frame(self, padding=14)
        c.pack(fill="both", expand=True)
        c.columnconfigure(0, weight=1)
        c.rowconfigure(0, weight=1)
        q, tv = E.tabela_com_rolagem(c, [("data", "Data", 140, "center"), ("prov", "Provedor", 130, "w"),
                                          ("nome", "Credencial", 130, "w"), ("acao", "Ação", 100, "w"),
                                          ("det", "Detalhe (sem segredos)", 280, "w")], alturas=14)
        q.grid(row=0, column=0, sticky="nsew")
        for e in C.eventos(300):
            tv.insert("", "end", values=(e["criado_em"], e["provedor"], e["nome_credencial"], e["acao"], e["detalhe"]))
        ttk.Button(c, text="Fechar", command=self.destroy).grid(row=1, column=0, sticky="e", pady=(8, 0))


class DialogoCredenciais(E.Dialogo):
    def __init__(self, master):
        super().__init__(master, "Segurança e Credenciais", 1140, 600)
        self.aba = AbaCredenciais(self)
        self.aba.pack(fill="both", expand=True)
