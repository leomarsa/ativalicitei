"""
fornecedores.py - Cadastro simplificado de fornecedores (dados + janela).
"""

import re
import sqlite3
import tkinter as tk
from tkinter import ttk

import database
import estilo as E
import rotas
from portfolio_fiscal import UFS

CAMPOS = (
    ("nome", "Nome comercial *", 25),
    ("razao_social", "Razão social", 25),
    ("cnpj", "CNPJ", 22),
    ("contato", "Nome do contato", 30),
    ("telefone", "Telefone", 20),
    ("whatsapp", "WhatsApp", 20),
    ("email", "E-mail", 30),
    ("website", "Website", 30),
    ("observacoes", "Observações", 40),
)


ENDERECO = (
    ("cep", "CEP", 12), ("logradouro", "Logradouro", 23), ("numero", "Número", 10),
    ("complemento", "Complemento", 20), ("bairro", "Bairro", 20),
    ("municipio", "Município", 20), ("uf", "UF", 5),
)
COLUNAS = tuple(k for k, _, _ in (*CAMPOS, *ENDERECO))


# --------------------------------------------------------------------------
# Dados
# --------------------------------------------------------------------------

def listar(filtro: str = ""):
    sql = ("SELECT f.*, (SELECT COUNT(*) FROM cotacoes c WHERE c.fornecedor_id = f.id) AS usos "
           "FROM fornecedores f")
    args = ()
    if filtro:
        sql += (" WHERE f.nome LIKE ? OR f.cnpj LIKE ? OR f.contato LIKE ? "
                "OR f.razao_social LIKE ? OR f.municipio LIKE ? OR f.uf = UPPER(?)")
        args = (f"%{filtro}%",) * 5 + (filtro,)
    sql += " ORDER BY f.nome COLLATE NOCASE"
    return [dict(r) for r in database.conexao().execute(sql, args)]


def nomes():
    return [r[0] for r in database.conexao().execute(
        "SELECT nome FROM fornecedores ORDER BY nome COLLATE NOCASE")]


def obter(fid):
    r = database.conexao().execute("SELECT * FROM fornecedores WHERE id = ?", (fid,)).fetchone()
    return dict(r) if r else None


def id_por_nome(nome: str, criar: bool = True):
    """Devolve o id do fornecedor com esse nome (cria se não existir). Nome vazio -> None."""
    nome = (nome or "").strip()
    if not nome:
        return None
    con = database.conexao()
    r = con.execute("SELECT id FROM fornecedores WHERE nome = ? COLLATE NOCASE", (nome,)).fetchone()
    if r:
        return r["id"]
    if not criar:
        return None
    with con:
        return con.execute("INSERT INTO fornecedores (nome) VALUES (?)", (nome,)).lastrowid


def validar(dados: dict) -> list:
    erros = []
    if not dados.get("nome", "").strip():
        erros.append("Informe o nome da empresa.")
    cnpj = re.sub(r"\D", "", dados.get("cnpj", ""))
    if cnpj and len(cnpj) != 14:
        erros.append("O CNPJ deve ter 14 dígitos.")
    email = dados.get("email", "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        erros.append("E-mail inválido.")
    cep = (dados.get("cep") or "").strip()
    if cep and not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", cep):
        erros.append("Informe o CEP com 8 dígitos.")
    uf = (dados.get("uf") or "").strip().upper()
    if uf and uf not in UFS:
        erros.append("Informe uma UF brasileira válida.")
    return erros


def formatar_cnpj(texto: str) -> str:
    d = re.sub(r"\D", "", texto or "")
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return (texto or "").strip()


def salvar(dados: dict, fid=None) -> int:
    con = database.conexao()
    try:
        with con:
            antigo = obter(fid) if fid is not None else {}
            if antigo is None:
                raise ValueError("O fornecedor selecionado não existe mais.")
            valores = {k: (dados.get(k, antigo.get(k)) or "").strip() for k in COLUNAS}
            erros = validar(valores)
            if erros:
                raise ValueError("\n".join(erros))
            valores["cnpj"] = formatar_cnpj(valores["cnpj"])
            valores["cep"] = rotas.formatar_cep(valores["cep"])
            valores["uf"] = valores["uf"].upper()
            params = tuple(valores[k] for k in COLUNAS)
            if fid is not None:
                campos = ", ".join(f"{k}=?" for k in COLUNAS)
                con.execute(f"UPDATE fornecedores SET {campos} WHERE id=?", params + (fid,))
                return fid
            marcadores = ", ".join("?" for _ in COLUNAS)
            return con.execute(f"INSERT INTO fornecedores ({', '.join(COLUNAS)}) VALUES ({marcadores})",
                               params).lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError("Já existe um fornecedor com esse nome.") from exc


def excluir(fid):
    con = database.conexao()
    usos = con.execute("SELECT COUNT(*) FROM cotacoes WHERE fornecedor_id = ?", (fid,)).fetchone()[0]
    if usos:
        raise ValueError(f"Este fornecedor é usado em {usos} cotação(ões). "
                         "Remova-o das cotações antes de excluí-lo.")
    with con:
        if con.execute("SELECT 1 FROM portfolio_itens WHERE fornecedor_id=?", (fid,)).fetchone():
            raise ValueError("Este fornecedor está vinculado ao Portfólio. Altere o vínculo antes de excluí-lo.")
        con.execute("DELETE FROM fornecedores WHERE id = ?", (fid,))


# --------------------------------------------------------------------------
# Janela
# --------------------------------------------------------------------------

class JanelaFornecedores(E.Dialogo):
    """Lista + formulário de fornecedores em uma única janela."""

    def __init__(self, master, ao_alterar=None):
        super().__init__(master, "Fornecedores", 1100, 620)
        self.ao_alterar = ao_alterar
        self.fid = None
        self.vars = {k: tk.StringVar(self) for k in COLUNAS}
        self._busca_cep_ativa = False
        self._revisao_form = 0
        self.busca = tk.StringVar()

        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=3)
        corpo.columnconfigure(1, weight=2, minsize=380)   # o formulário nunca corta os botões
        corpo.rowconfigure(1, weight=1)

        ttk.Label(corpo, text="Fornecedores", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        busca = ttk.Frame(corpo)
        busca.grid(row=0, column=0, sticky="e", padx=(0, 12))
        ttk.Label(busca, text="Buscar:").pack(side="left", padx=(0, 6))
        ent = ttk.Entry(busca, textvariable=self.busca, width=26)
        ent.pack(side="left")
        self.busca.trace_add("write", lambda *a: self.recarregar())

        cols = [("nome", "Empresa", 220, "w"), ("cnpj", "CNPJ", 136, "w"),
                ("municipio", "Município", 140, "w"), ("uf", "UF", 42, "center"),
                ("telefone", "Telefone", 100, "w"), ("usos", "Cotações", 70, "center")]
        quadro, self.tv = E.tabela_com_rolagem(corpo, cols)
        quadro.grid(row=1, column=0, sticky="nsew", padx=(0, 12), pady=(8, 0))
        self.tv.bind("<<TreeviewSelect>>", self._selecionar)

        form = ttk.Frame(corpo)
        form.grid(row=1, column=1, sticky="nsew", pady=(8, 0))
        form.columnconfigure(0, weight=1)
        form.rowconfigure(0, weight=1)
        abas = ttk.Notebook(form)
        abas.grid(row=0, column=0, sticky="nsew")
        for titulo, campos in (("Cadastro e contato", CAMPOS), ("Endereço", ENDERECO)):
            quadro_form = E.QuadroRolavel(abas, horizontal=False)
            abas.add(quadro_form, text=titulo)
            campos_form = quadro_form.interior
            campos_form.columnconfigure(1, weight=1)
            for i, (k, rot, larg) in enumerate(campos):
                if k == "uf":
                    ttk.Label(campos_form, text=rot).grid(row=i, column=0, sticky="w")
                    ttk.Combobox(campos_form, textvariable=self.vars[k], values=("", *UFS),
                                 state="readonly", width=5).grid(row=i, column=1, sticky="w", padx=5)
                else:
                    E.campo(campos_form, i, 0, rot, self.vars[k], larg)
            if titulo == "Endereço":
                self.bt_cep = ttk.Button(campos_form, text="Buscar CEP", command=self.buscar_cep)
                self.bt_cep.grid(row=len(campos), column=1, sticky="w", pady=5)
                self.lb_cep = ttk.Label(campos_form, style="Suave.TLabel", wraplength=310)
                self.lb_cep.grid(row=len(campos)+1, column=0, columnspan=2, sticky="w")
        botoes = ttk.Frame(form)
        botoes.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        for i, (txt, estilo, cmd) in enumerate((("Novo", "TButton", self.limpar),
                                                ("Excluir", "Perigo.TButton", self.excluir),
                                                ("Salvar", "Accent.TButton", self.salvar))):
            botoes.columnconfigure(i, weight=1, uniform="bt")
            ttk.Button(botoes, text=txt, style=estilo, command=cmd, width=8).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0 if i == 2 else 4))

        self.recarregar()
        self.mostrar()

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        for n, f in enumerate(listar(self.busca.get().strip())):
            self.tv.insert("", "end", iid=str(f["id"]), tags=("par" if n % 2 == 0 else "impar",),
                           values=(f["nome"], f["cnpj"], f["municipio"], f["uf"], f["telefone"], f["usos"]))

    def _selecionar(self, _=None):
        sel = self.tv.selection()
        if not sel:
            return
        f = obter(int(sel[0]))
        if f:
            self.fid = f["id"]
            self._revisao_form += 1
            self.lb_cep.configure(text="")
            for k, v in self.vars.items():
                v.set(f.get(k) or "")

    def limpar(self):
        self._revisao_form += 1
        self.lb_cep.configure(text="")
        self.fid = None
        for v in self.vars.values():
            v.set("")
        self.tv.selection_remove(*self.tv.selection())

    def buscar_cep(self):
        cep = self.vars["cep"].get().strip()
        if self._busca_cep_ativa:
            return
        if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", cep):
            self.lb_cep.configure(text="Informe um CEP com 8 dígitos.")
            return
        revisao = self._revisao_form
        self._busca_cep_ativa = True
        self.bt_cep.state(["disabled"])
        self.lb_cep.configure(text="Consultando CEP…")

        def liberar():
            self._busca_cep_ativa = False
            self.bt_cep.state(["!disabled"])
            if revisao != self._revisao_form or cep != self.vars["cep"].get().strip():
                self.lb_cep.configure(text="")
                return False
            return True

        def ok(dados):
            if liberar():
                for k in ("cep", "logradouro", "bairro", "municipio", "uf"):
                    if dados.get(k):
                        self.vars[k].set(dados[k])
                self.lb_cep.configure(text="Endereço localizado. Confira o número e o complemento.")

        def falha(exc):
            if liberar():
                self.lb_cep.configure(text=str(exc))

        E.em_segundo_plano(self, lambda: rotas.consultar_cep(cep), ok, falha)

    def salvar(self):
        dados = {k: v.get() for k, v in self.vars.items()}
        erros = validar(dados)
        if erros:
            E.erro(self, "\n".join(erros))
            return
        try:
            self.fid = salvar(dados, self.fid)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.recarregar()
        if self.tv.exists(str(self.fid)):
            self.tv.selection_set(str(self.fid))
            self.tv.see(str(self.fid))
        if self.ao_alterar:
            self.ao_alterar()

    def excluir(self):
        if not self.fid:
            E.erro(self, "Selecione um fornecedor na lista.")
            return
        if not E.confirmar(self, "Excluir fornecedor", f"Excluir o fornecedor \"{self.vars['nome'].get()}\"?"):
            return
        try:
            excluir(self.fid)
        except ValueError as exc:
            E.erro(self, str(exc), "Exclusão não permitida")
            return
        self.limpar()
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar()
