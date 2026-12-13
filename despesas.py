"""
despesas.py - Tipos de despesas (cadastro) e composição de custos da licitação (dados + janelas).

O cálculo fica em despesas_calc.py (puro, Decimal). Aqui ficam o acesso ao SQLite e as telas:
  * Configurações › Tipos de Despesas  (JanelaTiposDespesa)
  * Composição de custos da licitação  (JanelaComposicao + DialogoLancamento)
"""

import sqlite3
import tkinter as tk
from decimal import Decimal
from tkinter import ttk

import database
import estilo as E
from calculos import de_db, fmt_moeda, fmt_pct, fmt_qtd, para_campo, para_db
from despesas_calc import (APLICACOES, BASE_PADRAO, BASES, CATEGORIAS, MODALIDADES, MODALIDADES_COM_RATEIO,
                           NOME_APLICACAO, NOME_BASE, NOME_CATEGORIA, NOME_MODALIDADE, NOME_RATEIO, NOME_SITUACAO,
                           RATEIOS, SITUACOES, Lancamento, TipoDespesa, compor, rateio_manual_de_texto,
                           rateio_manual_para_texto, validar_lancamento)

CEM = Decimal("100")


def _inv(pares):
    return {v: k for k, v in pares}


# ==========================================================================
# Dados: tipos de despesa
# ==========================================================================

def _tipo(r) -> TipoDespesa:
    return TipoDespesa(id=r["id"], codigo=r["codigo"], descricao=r["descricao"], categoria=r["categoria"],
                       modalidade=r["modalidade"], base_calculo=r["base_calculo"] or "",
                       valor_padrao=de_db(r["valor_padrao"]), aplicacao=r["aplicacao"],
                       observacoes=r["observacoes"] or "", ativo=bool(r["ativo"]), essencial=bool(r["essencial"]),
                       chave=r["chave"] or "")


def listar_tipos(incluir_inativos=True) -> list:
    sql = "SELECT * FROM tipos_despesa"
    if not incluir_inativos:
        sql += " WHERE ativo = 1"
    sql += " ORDER BY codigo COLLATE NOCASE"
    return [_tipo(r) for r in database.conexao().execute(sql)]


def obter_tipo(tid):
    r = database.conexao().execute("SELECT * FROM tipos_despesa WHERE id = ?", (tid,)).fetchone()
    return _tipo(r) if r else None


def uso_tipo(tid) -> int:
    return database.conexao().execute("SELECT COUNT(*) FROM despesas WHERE tipo_id = ?", (tid,)).fetchone()[0]


def validar_tipo(d: dict) -> list:
    erros = []
    if not (d.get("codigo") or "").strip():
        erros.append("Informe o código.")
    if not (d.get("descricao") or "").strip():
        erros.append("Informe a descrição.")
    if d.get("categoria") not in NOME_CATEGORIA:
        erros.append("Escolha a categoria.")
    if d.get("modalidade") not in NOME_MODALIDADE:
        erros.append("Escolha a modalidade de cálculo.")
    if d.get("aplicacao") not in NOME_APLICACAO:
        erros.append("Escolha a aplicação.")
    v = d.get("valor_padrao")
    if v is not None:
        if v < 0:
            erros.append("O valor padrão não pode ser negativo.")
        elif d.get("modalidade") in ("pct_aquisicao", "pct_faturamento", "provisao") and v >= CEM:
            erros.append("O percentual padrão deve ser menor que 100 %.")
    return erros


def salvar_tipo(d: dict, tid=None) -> int:
    con = database.conexao()
    valores = (d["codigo"].strip(), d["descricao"].strip(), d["categoria"], d["modalidade"],
               d.get("base_calculo") or "", para_db(d.get("valor_padrao")), d["aplicacao"],
               1 if d.get("essencial") else 0, (d.get("observacoes") or "").strip(), 1 if d.get("ativo", True) else 0)
    try:
        with con:
            if tid:
                con.execute("UPDATE tipos_despesa SET codigo=?, descricao=?, categoria=?, modalidade=?, base_calculo=?, "
                            "valor_padrao=?, aplicacao=?, essencial=?, observacoes=?, ativo=? WHERE id=?",
                            valores + (tid,))
            else:
                tid = con.execute("INSERT INTO tipos_despesa (codigo, descricao, categoria, modalidade, base_calculo, "
                                  "valor_padrao, aplicacao, essencial, observacoes, ativo) "
                                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", valores).lastrowid
            # a categoria/essencialidade influencia as análises: marcar como desatualizadas
            con.execute("UPDATE analises SET desatualizada = 1")
    except sqlite3.IntegrityError as exc:
        raise ValueError("Já existe um tipo de despesa com esse código.") from exc
    return tid


def definir_ativo(tid, ativo: bool):
    """Inativar não apaga lançamentos: eles continuam valendo nas licitações (histórico preservado)."""
    con = database.conexao()
    with con:
        con.execute("UPDATE tipos_despesa SET ativo = ? WHERE id = ?", (1 if ativo else 0, tid))
        con.execute("UPDATE analises SET desatualizada = 1")


def proximo_codigo() -> str:
    cods = [r[0] for r in database.conexao().execute("SELECT codigo FROM tipos_despesa")]
    nums = [int(c) for c in cods if str(c).strip().isdigit()]
    return f"{(max(nums) + 1) if nums else 1:02d}"


# ==========================================================================
# Dados: lançamentos (despesas da licitação)
# ==========================================================================

def _lancamento(r, tipos: dict) -> Lancamento:
    return Lancamento(id=r["id"], tipo=tipos[r["tipo_id"]], escopo=r["escopo"], item_id=r["item_id"],
                      lote=r["lote"] or "", situacao=r["situacao"], modalidade=r["modalidade"],
                      base_calculo=r["base_calculo"] or "", valor=de_db(r["valor"]), percentual=de_db(r["percentual"]),
                      meses=de_db(r["meses"]), rateio=r["rateio"], rateio_manual=rateio_manual_de_texto(r["rateio_manual"]),
                      recuperavel=bool(r["recuperavel"]), descricao=r["descricao"] or "",
                      trajeto_id=r["trajeto_id"] if "trajeto_id" in r.keys() else None)


def listar_lancamentos(lic_id) -> list:
    tipos = {t.id: t for t in listar_tipos()}
    rows = database.conexao().execute("SELECT * FROM despesas WHERE licitacao_id = ? ORDER BY id", (lic_id,))
    return [_lancamento(r, tipos) for r in rows]


def obter_lancamento(did):
    r = database.conexao().execute("SELECT * FROM despesas WHERE id = ?", (did,)).fetchone()
    if not r:
        return None, ""
    return _lancamento(r, {t.id: t for t in listar_tipos()}), r["observacoes"] or ""


def salvar_lancamento(lic_id, l: Lancamento, observacoes="", did=None) -> int:
    erros = validar_lancamento(l)
    if erros:
        raise ValueError("\n".join(erros))
    con = database.conexao()
    valores = (l.tipo.id, l.escopo, l.item_id if l.escopo == "item" else None,
               (l.lote or "").strip() if l.escopo == "lote" else "", l.situacao, l.modalidade, l.base_calculo or "",
               para_db(l.valor), para_db(l.percentual), para_db(l.meses), l.rateio,
               rateio_manual_para_texto(l.rateio_manual) if l.rateio == "manual" else "",
               1 if l.recuperavel else 0, (l.descricao or "").strip(), (observacoes or "").strip())
    database.marcar_analises_desatualizadas(lic_id)
    with con:
        if did:
            con.execute("UPDATE despesas SET tipo_id=?, escopo=?, item_id=?, lote=?, situacao=?, modalidade=?, "
                        "base_calculo=?, valor=?, percentual=?, meses=?, rateio=?, rateio_manual=?, recuperavel=?, "
                        "descricao=?, observacoes=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                        valores + (did,))
            return did
        return con.execute("INSERT INTO despesas (tipo_id, escopo, item_id, lote, situacao, modalidade, base_calculo, "
                           "valor, percentual, meses, rateio, rateio_manual, recuperavel, descricao, observacoes, "
                           "licitacao_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           valores + (lic_id,)).lastrowid


def excluir_lancamento(did):
    con = database.conexao()
    r = con.execute("SELECT licitacao_id FROM despesas WHERE id = ?", (did,)).fetchone()
    if r:
        database.marcar_analises_desatualizadas(r[0])
    with con:
        con.execute("DELETE FROM despesas WHERE id = ?", (did,))


def trajeto_de(did):
    r = database.conexao().execute("SELECT trajeto_id FROM despesas WHERE id = ?", (did,)).fetchone()
    return r[0] if r and r[0] else None


def bloqueado_pela_logistica(pai, did) -> bool:
    """Lançamentos gerados por um trajeto só são alterados na Logística (evita divergência e duplicidade)."""
    if not trajeto_de(did):
        return False
    E.info(pai, "Este lançamento é gerado automaticamente por um trajeto da Logística e deslocamento.\n\n"
                "Para alterar ou excluir, use Licitações › Logística e deslocamento: o valor é recalculado "
                "a partir da distância, do veículo e da equipe.", "Despesa gerada pela Logística")
    return True


def premissas_basicas(lic_id) -> dict:
    r = database.conexao().execute("SELECT contingencia_pct, comissao_pct FROM premissas_licitacao "
                                   "WHERE licitacao_id = ?", (lic_id,)).fetchone()
    if not r:
        return {"contingencia_pct": None, "comissao_pct": None}
    return {"contingencia_pct": de_db(r["contingencia_pct"]), "comissao_pct": de_db(r["comissao_pct"])}


def compor_licitacao(lic_id, bases: list):
    """Composição de custos da licitação a partir do banco. bases: [despesas_calc.BaseItem]."""
    return compor(bases, listar_lancamentos(lic_id), listar_tipos(), premissas_basicas(lic_id))


def texto_valor(l: Lancamento) -> str:
    """Valor/percentual digitado, para listas."""
    if l.situacao != "informada":
        return NOME_SITUACAO[l.situacao]
    m = l.modalidade
    if m == "pct_aquisicao":
        return f"{fmt_pct(l.percentual)} da aquisição"
    if m == "pct_faturamento":
        return f"{fmt_pct(l.percentual)} do faturamento"
    if m == "unitario":
        return f"{fmt_moeda(l.valor)} por unidade"
    if m == "mensal":
        return f"{fmt_moeda(l.valor)}/mês × {fmt_qtd(l.meses)}"
    if m == "provisao" and l.percentual is not None:
        return f"{fmt_pct(l.percentual)} a.m. × {fmt_qtd(l.meses)} meses"
    return fmt_moeda(l.valor)


def texto_escopo(l: Lancamento, numeros: dict) -> str:
    if l.escopo == "item":
        return f"Item {numeros.get(l.item_id, '?')}"
    if l.escopo == "lote":
        return f"Lote {l.lote}"
    return "Licitação inteira"


# ==========================================================================
# Janela: Configurações › Tipos de Despesas
# ==========================================================================

class JanelaTiposDespesa(E.Dialogo):
    def __init__(self, master, ao_alterar=None):
        super().__init__(master, "Tipos de Despesas", 1480, 700)
        self.ao_alterar = ao_alterar
        self.tid = None
        self.v = {k: tk.StringVar() for k in ("codigo", "descricao", "categoria", "modalidade", "base_calculo",
                                               "valor_padrao", "aplicacao", "observacoes")}
        self.ativo = tk.StringVar(value="1")
        self.essencial = tk.BooleanVar(value=False)
        self.mostrar_inativos = tk.BooleanVar(value=True)

        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=3)
        corpo.columnconfigure(1, weight=2)
        corpo.rowconfigure(1, weight=1)
        ttk.Label(corpo, text="Tipos de Despesas", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(corpo, text="Mostrar inativos", variable=self.mostrar_inativos,
                        command=self.recarregar).grid(row=0, column=0, sticky="e", padx=12)

        cols = [("codigo", "Código", 55, "center"), ("descricao", "Descrição", 200, "w"),
                ("categoria", "Categoria", 100, "w"), ("modalidade", "Modalidade", 240, "w"),
                ("aplicacao", "Aplicação", 105, "w"), ("padrao", "Valor padrão", 90, "e"),
                ("ess", "Essencial", 65, "center"), ("situacao", "Situação", 65, "center"), ("usos", "Usos", 45, "center")]
        quadro, self.tv = E.tabela_com_rolagem(corpo, cols, 18)
        quadro.grid(row=1, column=0, sticky="nsew", padx=(0, 12), pady=(8, 0))
        self.tv.tag_configure("inativo", foreground="#9AA6B2")
        self.tv.bind("<<TreeviewSelect>>", self._selecionar)

        form = ttk.LabelFrame(corpo, text="Dados do tipo de despesa", padding=12)
        form.grid(row=1, column=1, sticky="nsew", pady=(8, 0))
        form.columnconfigure(1, weight=1)
        E.campo(form, 0, 0, "Código *", self.v["codigo"], 10, sticky="w")
        E.campo(form, 1, 0, "Descrição *", self.v["descricao"], 36)
        self._combo(form, 2, "Categoria *", "categoria", CATEGORIAS)
        self._combo(form, 3, "Modalidade de cálculo *", "modalidade", MODALIDADES)
        self._combo(form, 4, "Base de cálculo", "base_calculo", BASES)
        E.campo(form, 5, 0, "Valor padrão (opcional)", self.v["valor_padrao"], 14, sticky="w")
        self._combo(form, 6, "Aplicação *", "aplicacao", APLICACOES)
        E.campo(form, 7, 0, "Observações", self.v["observacoes"], 36)
        ttk.Checkbutton(form, text="Essencial: obrigatória em todo item (valor, zero ou\nnão aplicável) para recomendar participação",
                        variable=self.essencial).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(6, 2))
        sit = ttk.Frame(form)
        sit.grid(row=9, column=0, columnspan=2, sticky="w", pady=4)
        ttk.Label(sit, text="Situação:").pack(side="left", padx=(0, 8))
        ttk.Radiobutton(sit, text="Ativo", value="1", variable=self.ativo).pack(side="left")
        ttk.Radiobutton(sit, text="Inativo", value="0", variable=self.ativo).pack(side="left", padx=8)
        self.lb_dica = ttk.Label(form, style="Suave.TLabel", wraplength=420, justify="left")
        self.lb_dica.grid(row=10, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.v["modalidade"].trace_add("write", lambda *a: self._dica())
        botoes = ttk.Frame(form)
        botoes.grid(row=11, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(botoes, text="Novo", command=self.limpar).pack(side="left", padx=4)
        self.bt_ativo = ttk.Button(botoes, text="Inativar", command=self.alternar)
        self.bt_ativo.pack(side="left", padx=4)
        ttk.Button(botoes, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="left", padx=4)
        ttk.Label(corpo, text="Tipos inativos não aparecem em novos lançamentos, mas as despesas já lançadas "
                              "continuam valendo nas licitações. Nenhum valor é preenchido automaticamente.",
                  style="Suave.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.limpar()
        self.recarregar()
        self.mostrar()

    def _combo(self, form, linha, rotulo, chave, pares):
        ttk.Label(form, text=rotulo).grid(row=linha, column=0, sticky="w", padx=(0, 6), pady=4)
        cb = ttk.Combobox(form, textvariable=self.v[chave], values=[n for _, n in pares], state="readonly", width=34)
        cb.grid(row=linha, column=1, sticky="w", pady=4)
        return cb

    def _dica(self):
        m = _inv(MODALIDADES).get(self.v["modalidade"].get())
        dicas = {
            "fixo": "Valor em R$ do escopo. Em lote/licitação é rateado entre os itens.",
            "unitario": "Valor em R$ por unidade, multiplicado pela quantidade de cada item.",
            "pct_aquisicao": "Percentual aplicado sobre o custo de aquisição de cada item.",
            "pct_faturamento": "Percentual sobre o preço de venda: entra no divisor do preço, como impostos "
                               "e comissões (margem sobre receita, não markup).",
            "mensal": "Valor mensal × meses de vigência do contrato; em lote/licitação é rateado.",
            "provisao": "Provisão financeira: taxa % ao mês × meses × base (aquisição ou valor de referência).",
            "personalizado": "Valor em R$ calculado por você (registre a memória de cálculo nas observações).",
        }
        self.lb_dica.configure(text=dicas.get(m, ""))
        if m and not self.v["base_calculo"].get():
            self.v["base_calculo"].set(NOME_BASE[BASE_PADRAO[m]])

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        for n, t in enumerate(listar_tipos(self.mostrar_inativos.get())):
            padrao = ""
            if t.valor_padrao is not None:
                padrao = fmt_pct(t.valor_padrao) if t.modalidade in ("pct_aquisicao", "pct_faturamento", "provisao") \
                    else fmt_moeda(t.valor_padrao)
            tags = ("par" if n % 2 == 0 else "impar",) + (() if t.ativo else ("inativo",))
            self.tv.insert("", "end", iid=str(t.id), tags=tags, values=(
                t.codigo, t.descricao, NOME_CATEGORIA[t.categoria], NOME_MODALIDADE[t.modalidade],
                NOME_APLICACAO[t.aplicacao], padrao, "Sim" if t.essencial else "", "Ativo" if t.ativo else "Inativo",
                uso_tipo(t.id)))

    def _selecionar(self, _=None):
        sel = self.tv.selection()
        if not sel:
            return
        t = obter_tipo(int(sel[0]))
        self.tid = t.id
        self.v["codigo"].set(t.codigo)
        self.v["descricao"].set(t.descricao)
        self.v["categoria"].set(NOME_CATEGORIA[t.categoria])
        self.v["base_calculo"].set(NOME_BASE.get(t.base_calculo, ""))
        self.v["modalidade"].set(NOME_MODALIDADE[t.modalidade])
        self.v["valor_padrao"].set(para_campo(t.valor_padrao))
        self.v["aplicacao"].set(NOME_APLICACAO[t.aplicacao])
        self.v["observacoes"].set(t.observacoes)
        self.essencial.set(t.essencial)
        self.ativo.set("1" if t.ativo else "0")
        self.bt_ativo.configure(text="Inativar" if t.ativo else "Ativar")

    def limpar(self):
        self.tid = None
        for k, v in self.v.items():
            v.set("")
        self.v["codigo"].set(proximo_codigo())
        self.v["aplicacao"].set(NOME_APLICACAO["item"])
        self.essencial.set(False)
        self.ativo.set("1")
        self.bt_ativo.configure(text="Inativar")
        self.tv.selection_remove(*self.tv.selection())

    def _dados(self, erros):
        return {"codigo": self.v["codigo"].get(), "descricao": self.v["descricao"].get(),
                "categoria": _inv(CATEGORIAS).get(self.v["categoria"].get()),
                "modalidade": _inv(MODALIDADES).get(self.v["modalidade"].get()),
                "base_calculo": _inv(BASES).get(self.v["base_calculo"].get(), ""),
                "valor_padrao": E.ler_decimal(self.v["valor_padrao"], "Valor padrão", erros),
                "aplicacao": _inv(APLICACOES).get(self.v["aplicacao"].get()),
                "observacoes": self.v["observacoes"].get(), "essencial": self.essencial.get(),
                "ativo": self.ativo.get() == "1"}

    def salvar(self):
        erros = []
        d = self._dados(erros)
        erros += validar_tipo(d)
        if erros:
            E.erro(self, "\n".join(dict.fromkeys(erros)))
            return
        try:
            self.tid = salvar_tipo(d, self.tid)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.recarregar()
        if self.tv.exists(str(self.tid)):
            self.tv.selection_set(str(self.tid))
            self.tv.see(str(self.tid))
        if self.ao_alterar:
            self.ao_alterar()

    def alternar(self):
        if not self.tid:
            E.erro(self, "Selecione um tipo de despesa na lista.")
            return
        t = obter_tipo(self.tid)
        definir_ativo(self.tid, not t.ativo)
        self.recarregar()
        if self.tv.exists(str(self.tid)):
            self.tv.selection_set(str(self.tid))
        self._selecionar()
        if self.ao_alterar:
            self.ao_alterar()


# ==========================================================================
# Diálogo: lançamento de despesa
# ==========================================================================

class DialogoLancamento(E.Dialogo):
    def __init__(self, master, lic_id, itens, did=None, item_id=None, ao_salvar=None):
        super().__init__(master, "Despesa da licitação", 860, 700)
        self.lic_id, self.itens, self.did, self.ao_salvar = lic_id, itens, did, ao_salvar
        self.numeros = {it["id"]: it["numero_item"] for it in itens}
        atual, obs = obter_lancamento(did) if did else (None, "")
        tipos = listar_tipos()
        self.tipos = [t for t in tipos if t.ativo or (atual and t.id == atual.tipo.id)]
        self.rot_tipo = {f"{t.codigo} — {t.descricao}" + ("" if t.ativo else " (inativo)"): t for t in self.tipos}
        self.rot_item = {f"Item {it['numero_item']} — {it['descricao'][:60]}": it["id"] for it in itens}
        self.lotes = sorted({(it.get("lote") or "").strip() for it in itens if (it.get("lote") or "").strip()})
        self.v = {k: tk.StringVar() for k in ("tipo", "item", "lote", "modalidade", "base", "valor", "percentual",
                                               "meses", "rateio", "descricao", "observacoes")}
        self.escopo = tk.StringVar(value="item")
        self.situacao = tk.StringVar(value="informada")
        self.recuperavel = tk.BooleanVar(value=False)
        self.manual = {}

        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        c = q.interior
        c.columnconfigure(1, weight=1)
        ttk.Label(c, text="Tipo de despesa *").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_tipo = ttk.Combobox(c, textvariable=self.v["tipo"], values=list(self.rot_tipo), state="readonly", width=60)
        self.cb_tipo.grid(row=0, column=1, columnspan=3, sticky="w", pady=4)
        self.cb_tipo.bind("<<ComboboxSelected>>", lambda e: self._tipo_escolhido())
        E.campo(c, 1, 0, "Complemento (opcional)", self.v["descricao"], 40, sticky="w")

        esc = ttk.LabelFrame(c, text="Aplicação", padding=8)
        esc.grid(row=2, column=0, columnspan=4, sticky="we", pady=6)
        ttk.Radiobutton(esc, text="Item específico", value="item", variable=self.escopo,
                        command=self._atualizar).grid(row=0, column=0, sticky="w")
        self.cb_item = ttk.Combobox(esc, textvariable=self.v["item"], values=list(self.rot_item), state="readonly", width=60)
        self.cb_item.grid(row=0, column=1, sticky="w", padx=8, pady=2)
        ttk.Radiobutton(esc, text="Lote", value="lote", variable=self.escopo,
                        command=self._atualizar).grid(row=1, column=0, sticky="w")
        self.cb_lote = ttk.Combobox(esc, textvariable=self.v["lote"], values=self.lotes, width=20)
        self.cb_lote.grid(row=1, column=1, sticky="w", padx=8, pady=2)
        ttk.Radiobutton(esc, text="Licitação inteira", value="licitacao", variable=self.escopo,
                        command=self._atualizar).grid(row=2, column=0, sticky="w")
        for w in (self.cb_item, self.cb_lote):
            w.bind("<<ComboboxSelected>>", lambda e: self._atualizar())

        sit = ttk.LabelFrame(c, text="Situação", padding=8)
        sit.grid(row=3, column=0, columnspan=4, sticky="we", pady=6)
        for j, (k, n) in enumerate(SITUACOES):
            ttk.Radiobutton(sit, text=n, value=k, variable=self.situacao, command=self._atualizar).grid(
                row=0, column=j, sticky="w", padx=(0, 18))

        val = ttk.LabelFrame(c, text="Cálculo", padding=8)
        val.grid(row=4, column=0, columnspan=4, sticky="we", pady=6)
        ttk.Label(val, text="Modalidade").grid(row=0, column=0, sticky="w", pady=3)
        self.cb_mod = ttk.Combobox(val, textvariable=self.v["modalidade"], values=[n for _, n in MODALIDADES],
                                   state="readonly", width=38)
        self.cb_mod.grid(row=0, column=1, columnspan=3, sticky="w", pady=3)
        self.cb_mod.bind("<<ComboboxSelected>>", lambda e: self._atualizar())
        self.e_valor = E.campo(val, 1, 0, "Valor (R$)", self.v["valor"], 16, sticky="w")
        self.e_pct = E.campo(val, 1, 2, "Percentual (%)", self.v["percentual"], 10, sticky="w")
        self.e_meses = E.campo(val, 2, 0, "Meses (vigência/prazo)", self.v["meses"], 10, sticky="w")
        ttk.Label(val, text="Base da provisão").grid(row=2, column=2, sticky="w")
        self.cb_base = ttk.Combobox(val, textvariable=self.v["base"], state="readonly", width=24,
                                    values=[NOME_BASE["aquisicao"], NOME_BASE["referencia"]])
        self.cb_base.grid(row=2, column=3, sticky="w")
        ttk.Label(val, text="Rateio (despesa geral)").grid(row=3, column=0, sticky="w", pady=3)
        self.cb_rateio = ttk.Combobox(val, textvariable=self.v["rateio"], values=[n for _, n in RATEIOS],
                                      state="readonly", width=38)
        self.cb_rateio.grid(row=3, column=1, columnspan=2, sticky="w", pady=3)
        self.cb_rateio.bind("<<ComboboxSelected>>", lambda e: self._atualizar())
        self.bt_manual = ttk.Button(val, text="Distribuição manual…", command=self._editar_manual)
        self.bt_manual.grid(row=3, column=3, sticky="w")
        ttk.Checkbutton(val, variable=self.recuperavel, command=self._atualizar,
                        text="Garantia financeira RECUPERÁVEL (caução/depósito devolvido no fim do contrato): "
                             "não entra no custo,\nsó no capital de giro. Prêmio de seguro-garantia ou tarifa de "
                             "fiança é custo efetivo: deixe desmarcado.").grid(row=4, column=0, columnspan=4,
                                                                               sticky="w", pady=(6, 0))
        for k in ("valor", "percentual", "meses"):
            self.v[k].trace_add("write", lambda *a: self._previa())
        E.campo(c, 5, 0, "Observações / memória de cálculo", self.v["observacoes"], 60, sticky="we", columnspan=3)
        self.lb_previa = tk.Label(c, text="", bg="#EEF7F6", fg=E.TEXTO, font=E.F_NORMAL, justify="left",
                                  anchor="w", wraplength=780, padx=10, pady=8)
        self.lb_previa.grid(row=6, column=0, columnspan=4, sticky="we", pady=(10, 0))
        bot = ttk.Frame(c)
        bot.grid(row=7, column=0, columnspan=4, sticky="e", pady=(14, 0))
        ttk.Button(bot, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(bot, text="Salvar despesa", style="Accent.TButton", command=self.salvar).pack(side="left", padx=4)

        if atual:
            self._carregar(atual, obs)
        else:
            if item_id:
                self.v["item"].set(next((k for k, v in self.rot_item.items() if v == item_id), ""))
            elif self.rot_item:
                self.v["item"].set(next(iter(self.rot_item)))
            self.v["rateio"].set(NOME_RATEIO["aquisicao"])
            self.v["base"].set(NOME_BASE["aquisicao"])
        self._atualizar()
        self.mostrar()

    # ------------------------------------------------------------------
    def _carregar(self, l: Lancamento, obs):
        self.v["tipo"].set(next(k for k, t in self.rot_tipo.items() if t.id == l.tipo.id))
        self.escopo.set(l.escopo)
        self.v["item"].set(next((k for k, v in self.rot_item.items() if v == l.item_id), ""))
        self.v["lote"].set(l.lote)
        self.situacao.set(l.situacao)
        self.v["modalidade"].set(NOME_MODALIDADE[l.modalidade])
        self.v["base"].set(NOME_BASE.get(l.base_calculo if l.base_calculo in ("aquisicao", "referencia") else "aquisicao"))
        self.v["valor"].set(para_campo(l.valor))
        self.v["percentual"].set(para_campo(l.percentual))
        self.v["meses"].set(para_campo(l.meses) if l.meses is not None else "")
        self.v["rateio"].set(NOME_RATEIO[l.rateio])
        self.v["descricao"].set(l.descricao)
        self.v["observacoes"].set(obs)
        self.recuperavel.set(l.recuperavel)
        self.manual = dict(l.rateio_manual)

    def _tipo_escolhido(self):
        t = self.rot_tipo.get(self.v["tipo"].get())
        if not t:
            return
        self.v["modalidade"].set(NOME_MODALIDADE[t.modalidade])
        if self.did is None:
            self.escopo.set(t.aplicacao if (t.aplicacao != "lote" or self.lotes) else "licitacao")
            if self.escopo.get() == "lote" and not self.v["lote"].get() and self.lotes:
                self.v["lote"].set(self.lotes[0])
            if t.valor_padrao is not None:
                alvo = "percentual" if t.modalidade in ("pct_aquisicao", "pct_faturamento", "provisao") else "valor"
                if not self.v[alvo].get():
                    self.v[alvo].set(para_campo(t.valor_padrao))
        self._atualizar()

    def _mod(self):
        return _inv(MODALIDADES).get(self.v["modalidade"].get(), "fixo")

    def _atualizar(self):
        m, sit, esc = self._mod(), self.situacao.get(), self.escopo.get()
        inf = sit == "informada"
        self.cb_item.configure(state="readonly" if esc == "item" else "disabled")
        self.cb_lote.configure(state="normal" if esc == "lote" else "disabled")
        usa_valor = inf and m in ("fixo", "unitario", "mensal", "personalizado", "provisao")
        usa_pct = inf and m in ("pct_aquisicao", "pct_faturamento", "provisao")
        usa_meses = inf and m in ("mensal", "provisao")
        for w, ok in ((self.e_valor, usa_valor), (self.e_pct, usa_pct), (self.e_meses, usa_meses)):
            w.configure(state="normal" if ok else "disabled")
        self.cb_base.configure(state="readonly" if inf and m == "provisao" else "disabled")
        geral = esc != "item" and inf and m in MODALIDADES_COM_RATEIO + ("provisao",)
        self.cb_rateio.configure(state="readonly" if geral else "disabled")
        manual = geral and _inv(RATEIOS).get(self.v["rateio"].get()) == "manual"
        self.bt_manual.state(["!disabled"] if manual else ["disabled"])
        self._previa()

    def _alvos(self):
        esc = self.escopo.get()
        if esc == "item":
            iid = self.rot_item.get(self.v["item"].get())
            return [it for it in self.itens if it["id"] == iid]
        if esc == "lote":
            lote = self.v["lote"].get().strip()
            return [it for it in self.itens if (it.get("lote") or "").strip() == lote]
        return list(self.itens)

    def _editar_manual(self):
        alvos = self._alvos()
        if not alvos:
            E.erro(self, "Nenhum item no escopo escolhido.")
            return
        DialogoRateioManual(self, alvos, self.manual, self._manual_salvo)

    def _manual_salvo(self, d):
        self.manual = d
        self._previa()

    def _montar(self, erros):
        t = self.rot_tipo.get(self.v["tipo"].get())
        if not t:
            erros.append("Escolha o tipo de despesa.")
            return None
        m = self._mod()
        alvos = {it["id"] for it in self._alvos()}
        return Lancamento(
            id=self.did or 0, tipo=t, escopo=self.escopo.get(), item_id=self.rot_item.get(self.v["item"].get()),
            lote=self.v["lote"].get().strip(), situacao=self.situacao.get(), modalidade=m,
            base_calculo=_inv(BASES).get(self.v["base"].get(), "") if m == "provisao" else BASE_PADRAO[m],
            valor=E.ler_decimal(self.v["valor"], "Valor", erros) if str(self.e_valor.cget("state")) == "normal" else None,
            percentual=(E.ler_decimal(self.v["percentual"], "Percentual", erros)
                        if str(self.e_pct.cget("state")) == "normal" else None),
            meses=E.ler_decimal(self.v["meses"], "Meses", erros) if str(self.e_meses.cget("state")) == "normal" else None,
            rateio=_inv(RATEIOS).get(self.v["rateio"].get(), "aquisicao"),
            rateio_manual={k: v for k, v in self.manual.items() if k in alvos},
            recuperavel=self.recuperavel.get(), descricao=self.v["descricao"].get().strip())

    def _previa(self):
        erros = []
        l = self._montar(erros)
        if l is None:
            self.lb_previa.configure(text="Escolha o tipo de despesa.")
            return
        erros += validar_lancamento(l)
        if erros:
            self.lb_previa.configure(text="Prévia: " + "; ".join(dict.fromkeys(erros)), fg=E.NEGATIVO)
            return
        import cotacoes
        bases = cotacoes.bases_composicao(self.itens)
        alvos_ids = {it["id"] for it in self._alvos()}
        res = compor([b for b in bases if b.id in alvos_ids], [l], [], {})
        partes = []
        for b in bases:
            ci = res.itens.get(b.id)
            if not ci:
                continue
            for ln in ci.linhas:
                if ln.lancamento_id is None:
                    continue
                if ln.pct_faturamento is not None:
                    partes.append(f"Item {b.numero}: {fmt_pct(ln.pct_faturamento)} sobre o faturamento")
                elif ln.valor is not None:
                    partes.append(f"Item {b.numero}: {fmt_moeda(ln.valor)}")
                else:
                    partes.append(f"Item {b.numero}: {NOME_SITUACAO[ln.situacao].lower()}")
            partes += [f"Item {b.numero}: {p}" for p in ci.pendencias]
        r = res.lancamentos.get(l.id)
        cab = "Prévia"
        if r and r.erros:
            self.lb_previa.configure(text="Prévia: " + "; ".join(r.erros), fg=E.NEGATIVO)
            return
        if r and r.total is not None and l.situacao == "informada":
            cab += f" — total {fmt_moeda(r.total)}" + (" (garantia recuperável: fora do custo)" if l.recuperavel else "")
        self.lb_previa.configure(text=cab + ":  " + ("   ·   ".join(partes[:12]) or "—")
                                 + ("   …" if len(partes) > 12 else ""), fg=E.TEXTO)

    def salvar(self):
        erros = []
        l = self._montar(erros)
        if l is not None:
            erros += validar_lancamento(l)
            if not self._alvos():
                erros.append("Nenhum item no escopo escolhido.")
        if erros:
            E.erro(self, "\n".join(dict.fromkeys(erros)))
            return
        try:
            salvar_lancamento(self.lic_id, l, self.v["observacoes"].get(), self.did)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


class DialogoRateioManual(E.Dialogo):
    def __init__(self, master, itens, atual, ao_salvar):
        super().__init__(master, "Distribuição manual", 520, min(140 + 34 * len(itens), 640))
        self.ao_salvar = ao_salvar
        c = ttk.Frame(self, padding=16)
        c.pack(fill="both", expand=True)
        ttk.Label(c, text="Percentual da despesa atribuído a cada item (soma = 100 %)",
                  style="Negrito.TLabel" if "Negrito.TLabel" in ttk.Style().element_names() else "TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.v = {}
        for i, it in enumerate(itens, start=1):
            var = tk.StringVar(value=para_campo(atual.get(it["id"])))
            var.trace_add("write", lambda *a: self._soma())
            self.v[it["id"]] = var
            E.campo(c, i, 0, f"Item {it['numero_item']} — {it['descricao'][:40]}", var, 10, sticky="w")
        self.lb = ttk.Label(c, font=E.F_NEGRITO)
        self.lb.grid(row=len(itens) + 1, column=0, columnspan=2, sticky="w", pady=8)
        b = ttk.Frame(c)
        b.grid(row=len(itens) + 2, column=0, columnspan=2, sticky="e")
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Aplicar", style="Accent.TButton", command=self.salvar).pack(side="left", padx=4)
        self._soma()
        self.mostrar()

    def _ler(self, erros):
        return {k: E.ler_decimal(v, "Percentual", erros) for k, v in self.v.items()}

    def _soma(self):
        erros = []
        d = self._ler(erros)
        soma = sum((x for x in d.values() if x is not None), Decimal(0))
        self.lb.configure(text=f"Soma: {fmt_pct(soma)}", foreground=E.POSITIVO if soma == CEM else E.NEGATIVO)

    def salvar(self):
        erros = []
        d = self._ler(erros)
        soma = sum((x for x in d.values() if x is not None), Decimal(0))
        if erros or soma != CEM:
            E.erro(self, "\n".join(erros) or "Os percentuais devem somar exatamente 100 %.")
            return
        self.destroy()
        self.ao_salvar({k: v for k, v in d.items() if v is not None})


# ==========================================================================
# Janela: Composição de custos da licitação
# ==========================================================================

RATEIO_CURTO = {"aquisicao": "Por aquisição", "quantidade": "Por quantidade", "referencia": "Por referência",
                "manual": "Manual (%)"}


class JanelaComposicao(tk.Toplevel):
    COLS_L = [("tipo", "Tipo de despesa", 260, "w"), ("cat", "Categoria", 105, "w"), ("esc", "Aplicação", 120, "w"),
              ("mod", "Modalidade", 230, "w"), ("sit", "Situação", 170, "w"), ("valor", "Valor informado", 190, "e"),
              ("rateio", "Rateio", 120, "w"), ("total", "Total calculado", 120, "e"), ("rec", "Recuperável", 85, "center"),
              ("obs", "Alertas", 260, "w")]
    COLS_I = [("item", "Item", 60, "center"), ("desc", "Descrição", 220, "w"), ("aquis", "Aquisição", 115, "e"),
              ("participacao", "Participação", 105, "e"), ("aquisicao", "Aquisição extra", 105, "e"),
              ("operacional", "Operacional", 105, "e"), ("administrativa", "Administrativa", 110, "e"),
              ("tributaria", "Tributária (R$)", 105, "e"), ("financeira", "Financeira", 100, "e"),
              ("desp", "Total despesas", 115, "e"), ("custo", "Custo (aquis. + desp.)", 140, "e"),
              ("pct", "% s/ faturamento", 110, "e"), ("rec", "Garantias recuperáveis", 140, "e"),
              ("pend", "Pendências", 300, "w")]

    def __init__(self, master, lic_id, ao_alterar=None):
        super().__init__(master)
        self.lic_id, self.ao_alterar = lic_id, ao_alterar
        import licitacoes
        self.lic = licitacoes.obter(lic_id)
        self.title(f"Composição de custos — Licitação {self.lic['numero']}")
        self.configure(bg=E.FUNDO)
        E.centralizar(self, master.winfo_toplevel(), min(1480, self.winfo_screenwidth() - 40),
                      min(860, self.winfo_screenheight() - 80))
        self.bind("<Escape>", lambda e: self.destroy())

        topo = tk.Frame(self, bg=E.AZUL_PETROLEO)
        topo.pack(fill="x")
        tk.Label(topo, text="Composição de custos", bg=E.AZUL_PETROLEO, fg=E.BRANCO, font=(E.FONTE, 14, "bold")).pack(
            side="left", padx=10, pady=6)
        tk.Label(topo, text=f"Licitação {self.lic['numero']} · {self.lic['objeto'][:80]}", bg=E.AZUL_PETROLEO,
                 fg="#C9D6DF", font=E.F_NORMAL).pack(side="left")
        barra = ttk.Frame(self, padding=(16, 10, 16, 0))
        barra.pack(fill="x")
        ttk.Button(barra, text="+ Nova despesa", style="Accent.TButton", command=self.nova).pack(side="left")
        ttk.Button(barra, text="Editar", command=self.editar).pack(side="left", padx=6)
        ttk.Button(barra, text="Excluir", style="Perigo.TButton", command=self.excluir).pack(side="left")
        ttk.Button(barra, text="Tipos de Despesas…", command=lambda: JanelaTiposDespesa(self, self.recarregar)).pack(
            side="right")
        self.cards = tk.Frame(self, bg=E.FUNDO)
        self.cards.pack(fill="x", padx=8, pady=5)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=16, pady=(0, 6))
        f1 = ttk.Frame(self.nb, padding=8)
        self.nb.add(f1, text="  Lançamentos  ")
        q, self.tv = E.tabela_com_rolagem(f1, self.COLS_L, 14)
        q.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", lambda e: self.editar())
        self.tv.tag_configure("erro", foreground=E.NEGATIVO)
        self.tv.tag_configure("pendente", foreground=E.AMARELO)
        self.tv.tag_configure("na", foreground="#8A97A3")
        f2 = ttk.Frame(self.nb, padding=8)
        self.nb.add(f2, text="  Custo completo por item  ")
        q, self.tv_i = E.tabela_com_rolagem(f2, self.COLS_I, 14)
        q.pack(fill="both", expand=True)
        self.tv_i.tag_configure("total", font=E.F_NEGRITO)
        self.tv_i.tag_configure("pend", foreground=E.AMARELO)
        f3 = ttk.Frame(self.nb, padding=8)
        self.nb.add(f3, text="  Alertas e duplicidades  ")
        self.txt = tk.Text(f3, wrap="word", font=E.F_NORMAL, bg=E.BRANCO, relief="flat", padx=12, pady=10)
        self.txt.pack(fill="both", expand=True)
        for tag, cor in (("alto", E.NEGATIVO), ("medio", E.LARANJA), ("baixo", E.TEXTO_SUAVE), ("tit", E.AZUL_PETROLEO)):
            self.txt.tag_configure(tag, foreground=cor)
        self.txt.tag_configure("tit", font=(E.FONTE, 11, "bold"))
        ttk.Label(self, style="Suave.TLabel", padding=(16, 0, 16, 10), wraplength=1400, justify="left", text=(
            "Despesas de lote/licitação são rateadas uma única vez entre os itens. Percentuais sobre o faturamento "
            "entram no divisor do preço (margem sobre a receita). Garantias recuperáveis ficam fora do custo. "
            "Qualquer alteração recalcula a precificação e marca as análises salvas como desatualizadas.")).pack(fill="x")
        self.recarregar()

    def recarregar(self):
        import cotacoes
        self.itens = cotacoes.listar_itens(self.lic_id)
        self.res = cotacoes.ULTIMA_COMPOSICAO.get(self.lic_id)
        self.lancs = listar_lancamentos(self.lic_id)
        numeros = {it["id"]: it["numero_item"] for it in self.itens}
        avisos_l = {}
        for it in self.itens:
            for nivel, texto in it["composicao"].avisos:
                avisos_l.setdefault(texto, nivel)
        self.tv.delete(*self.tv.get_children())
        for n, l in enumerate(self.lancs):
            r = self.res.lancamentos.get(l.id) if self.res else None
            tags = ["par" if n % 2 == 0 else "impar"]
            if r and r.erros:
                tags.append("erro")
            elif l.situacao == "pendente":
                tags.append("pendente")
            elif l.situacao == "nao_aplicavel":
                tags.append("na")
            total = "" if not r or r.total is None else fmt_moeda(r.total)
            if l.situacao == "informada" and l.modalidade == "pct_faturamento":
                total = "no preço"
            geral = l.escopo != "item" and l.modalidade in MODALIDADES_COM_RATEIO + ("provisao",) \
                and l.situacao == "informada" and not (l.modalidade == "provisao" and l.percentual is not None)
            alerta = "; ".join(r.erros) if r and r.erros else ""
            if l.trajeto_id:
                alerta = ("Gerado pela Logística (editar por lá)" + ("; " + alerta if alerta else ""))
            self.tv.insert("", "end", iid=str(l.id), tags=tuple(tags), values=(
                l.tipo.descricao + (f" — {l.descricao}" if l.descricao else "") + ("" if l.tipo.ativo else " (tipo inativo)"),
                NOME_CATEGORIA[l.tipo.categoria], texto_escopo(l, numeros), NOME_MODALIDADE.get(l.modalidade, ""),
                NOME_SITUACAO[l.situacao], texto_valor(l), RATEIO_CURTO[l.rateio] if geral else "",
                total, "Sim" if l.recuperavel else "", alerta))
        # por item
        self.tv_i.delete(*self.tv_i.get_children())
        tot = {k: Decimal(0) for k, *_ in self.COLS_I}
        for n, it in enumerate(self.itens):
            ci, r = it["composicao"], it["resultado"]
            cat = ci.por_categoria
            vals = [it["numero_item"], it["descricao"], fmt_moeda(r.compra_total)]
            for k, _ in CATEGORIAS:
                vals.append(fmt_moeda(cat.get(k)) if k in cat else "")
                tot[k] += cat.get(k, Decimal(0))
            vals += [fmt_moeda(ci.despesas_total), fmt_moeda(r.custo_total), fmt_pct(ci.pct_faturamento) if ci.pct_faturamento else "",
                     fmt_moeda(ci.recuperaveis) if ci.recuperaveis else "", "; ".join(ci.pendencias)]
            tot["aquis"] += r.compra_total or 0
            tot["desp"] += ci.despesas_total
            tot["custo"] += r.custo_total or 0
            tot["rec"] += ci.recuperaveis
            tags = ("par" if n % 2 == 0 else "impar",) + (("pend",) if ci.pendencias else ())
            self.tv_i.insert("", "end", values=vals, tags=tags)
        self.tv_i.insert("", "end", tags=("total",), values=(
            "", "TOTAL", fmt_moeda(tot["aquis"]), *[fmt_moeda(tot[k]) for k, _ in CATEGORIAS], fmt_moeda(tot["desp"]),
            fmt_moeda(tot["custo"]), "", fmt_moeda(tot["rec"]) if tot["rec"] else "", ""))
        # cards
        for w in self.cards.winfo_children():
            w.destroy()
        cards = [("Aquisição", fmt_moeda(tot["aquis"]))] + [(n, fmt_moeda(tot[k])) for k, n in CATEGORIAS if k != "aquisicao"] + \
                [("Total de despesas", fmt_moeda(tot["desp"])), ("Garantias recuperáveis", fmt_moeda(tot["rec"]))]
        for i, (rot, val) in enumerate(cards):
            f = tk.Frame(self.cards, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
            f.grid(row=0, column=i, sticky="nsew", padx=(0, 8))
            self.cards.columnconfigure(i, weight=1)
            tk.Label(f, text=rot, bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA).pack(anchor="w", padx=10, pady=(6, 0))
            tk.Label(f, text=val, bg=E.BRANCO, fg=E.TEXTO, font=(E.FONTE, 12, "bold")).pack(anchor="w", padx=10, pady=(0, 6))
        # alertas
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if self.res and self.res.erros:
            self.txt.insert("end", "Lançamentos com erro\n", "tit")
            for e in self.res.erros:
                self.txt.insert("end", "● " + e + "\n", "alto")
            self.txt.insert("end", "\n")
        self.txt.insert("end", "Duplicidades e custos excessivos\n", "tit")
        if avisos_l:
            for texto, nivel in avisos_l.items():
                self.txt.insert("end", f"● [{nivel}] {texto}\n", "alto" if nivel == "alto" else "medio")
        else:
            self.txt.insert("end", "Nenhuma duplicidade identificada.\n", "baixo")
        self.txt.insert("end", "\nPendências por item\n", "tit")
        alguma = False
        for it in self.itens:
            for p in it["composicao"].pendencias:
                alguma = True
                self.txt.insert("end", f"● Item {it['numero_item']}: {p}\n", "medio")
        if not alguma:
            self.txt.insert("end", "Sem pendências de despesas.\n", "baixo")
        self.txt.insert("end", "\nTipos ativos ainda não lançados (verifique se foram esquecidos)\n", "tit")
        nl = {}
        for it in self.itens:
            for nome in it["composicao"].nao_lancados:
                nl.setdefault(nome, []).append(it["numero_item"])
        for nome, nums in nl.items():
            self.txt.insert("end", f"● {nome}: itens {', '.join(nums)}\n", "baixo")
        self.txt.configure(state="disabled")

    def _sel(self):
        s = self.tv.selection()
        return int(s[0]) if s else None

    def _alterou(self):
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar()

    def nova(self):
        if not self.itens:
            E.erro(self, "Cadastre os itens da licitação antes de lançar despesas.")
            return
        DialogoLancamento(self, self.lic_id, self.itens, ao_salvar=self._alterou)

    def editar(self):
        did = self._sel()
        if not did:
            E.erro(self, "Selecione uma despesa na lista.")
            return
        if bloqueado_pela_logistica(self, did):
            return
        DialogoLancamento(self, self.lic_id, self.itens, did=did, ao_salvar=self._alterou)

    def excluir(self):
        did = self._sel()
        if not did:
            E.erro(self, "Selecione uma despesa na lista.")
            return
        if bloqueado_pela_logistica(self, did):
            return
        if not E.confirmar(self, "Excluir despesa", "Excluir este lançamento de despesa?\n\n"
                                                    "A precificação será recalculada e as análises salvas ficarão desatualizadas."):
            return
        excluir_lancamento(did)
        self._alterou()
