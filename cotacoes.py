"""
cotacoes.py - Itens da licitação, cotações de fornecedores, custos adicionais,
formação de preço e simulador de lance (dados + componentes de interface).
"""

import json
import tkinter as tk
import webbrowser
from tkinter import ttk

import database
import despesas
import estilo as E
import fornecedores
import mapa_cotacao as MC
from despesas_calc import NOME_CATEGORIA, NOME_SITUACAO, BaseItem
from calculos import (EntradaItem, ZERO, arredondar, calcular_item, de_db, fmt_moeda, fmt_pct,
                      fmt_qtd, para_campo, para_db, simular_lance)

#: última composição de custos calculada por licitação (usada pelas telas e relatórios)
ULTIMA_COMPOSICAO = {}

UNIDADES = ("un", "mês", "kit", "cx", "pç", "m", "m²", "hora", "serviço", "lote", "diária", "licença")
CAMPOS_COTACAO = (
    ("fornecedor_nome", "Empresa"),
    ("preco_unit", "Preço unitário (R$)"),
    ("marca", "Marca"),
    ("modelo", "Modelo"),
    ("prazo_entrega", "Prazo de entrega"),
    ("condicao_pagamento", "Condição de pagamento"),
    ("data_cotacao", "Data da cotação"),
    ("validade_proposta", "Validade da proposta"),
    ("validade_ate", "Válida até"),
    ("estoque", "Estoque / disponibilidade"),
    ("garantia", "Garantia do produto"),
    ("frete_incluso", "Frete incluso no preço?"),
    ("frete_valor", "Valor do frete (R$, total)"),
    ("seguro_incluso", "Seguro incluso no preço?"),
    ("conformidade", "Atende ao edital?"),
    ("link", "Link do produto"),
    ("observacoes", "Observações"),
)
#: campos de escolha (valor gravado -> rótulo); vazio = não informado
OPCOES_COTACAO = {"frete_incluso": {"": "", "sim": "Sim", "nao": "Não"},
                  "seguro_incluso": {"": "", "sim": "Sim", "nao": "Não"},
                  "conformidade": {"": "", "sim": "Sim", "parcial": "Parcialmente", "nao": "Não"}}
CAMPOS_TEXTO_V6 = ("validade_proposta", "estoque", "garantia", "frete_incluso", "seguro_incluso", "conformidade")
#: v16: datas (gravadas AAAA-MM-DD, exibidas DD/MM/AAAA)
CAMPOS_DATA = ("data_cotacao", "validade_ate")
CAMPOS_PRECO = (
    ("impostos_pct", "Impostos sobre faturamento (%)"),
    ("margem_pct", "Margem de lucro desejada (%)"),
    ("margem_minima_pct", "Margem mínima aceitável (%)"),
    ("preco_manual_unit", "Preço de venda manual unitário (R$)"),
)


# ==========================================================================
# Dados
# ==========================================================================

def _cotacao_vazia(pos):
    return {"posicao": pos, "fornecedor_id": None, "fornecedor_nome": "", "marca": "", "modelo": "",
            "preco_unit": None, "prazo_entrega": "", "condicao_pagamento": "", "link": "", "observacoes": "",
            "frete_valor": None, **{k: "" for k in CAMPOS_TEXTO_V6 + CAMPOS_DATA}}


def _montar(item_row, cots, custo, prec):
    it = dict(item_row)
    it["referencias_portfolio"] = json.loads(it.get("referencias_portfolio") or "{}")
    it["quantidade"] = de_db(it["quantidade"])
    it["valor_max_unit"] = de_db(it["valor_max_unit"])
    it["codigo_catalogo"] = it.get("codigo_catalogo") or ""
    lista = [_cotacao_vazia(p) for p in (1, 2, 3)]
    for c in cots:
        c = dict(c)
        c["preco_unit"] = de_db(c["preco_unit"])
        c["fornecedor_nome"] = c.get("fornecedor_nome") or ""
        for k in CAMPOS_TEXTO_V6 + CAMPOS_DATA:
            c[k] = c.get(k) or ""
        c["frete_valor"] = de_db(c.get("frete_valor"))
        lista[c["posicao"] - 1] = c
    it["cotacoes"] = lista
    custo = dict(custo) if custo else {}
    it["custos"] = {"aquisicao_unit": de_db(custo.get("aquisicao_unit"))}
    it["custos"]["observacoes"] = custo.get("observacoes") or ""
    prec = dict(prec) if prec else {}
    it["preco"] = {k: de_db(prec.get(k)) for k, _ in CAMPOS_PRECO}
    it["lance_unit"] = de_db(prec.get("lance_unit"))
    return it


def listar_itens(licitacao_id):
    con = database.conexao()
    itens = con.execute(
        "SELECT * FROM itens WHERE licitacao_id = ? "
        "ORDER BY CAST(numero_item AS INTEGER), numero_item, id", (licitacao_id,)).fetchall()
    cots, custos, precs = {}, {}, {}
    for c in con.execute(
            "SELECT c.*, f.nome AS fornecedor_nome FROM cotacoes c JOIN itens i ON i.id = c.item_id "
            "LEFT JOIN fornecedores f ON f.id = c.fornecedor_id WHERE i.licitacao_id = ?", (licitacao_id,)):
        cots.setdefault(c["item_id"], []).append(c)
    for c in con.execute("SELECT c.* FROM custos c JOIN itens i ON i.id = c.item_id WHERE i.licitacao_id = ?",
                         (licitacao_id,)):
        custos[c["item_id"]] = c
    for p in con.execute("SELECT p.* FROM precificacao p JOIN itens i ON i.id = p.item_id "
                         "WHERE i.licitacao_id = ?", (licitacao_id,)):
        precs[p["item_id"]] = p
    lista = [_montar(i, cots.get(i["id"], []), custos.get(i["id"]), precs.get(i["id"])) for i in itens]
    aplicar_composicao(licitacao_id, lista)
    return lista


def bases_composicao(itens) -> list:
    """Dados de cada item necessários à composição (aquisição calculada SEM despesas)."""
    bases = []
    for it in itens:
        r0 = calcular_item(entrada(dict(it, composicao=None)))
        bases.append(BaseItem(id=it["id"], numero=it["numero_item"], lote=(it.get("lote") or "").strip(),
                              quantidade=it["quantidade"], aquisicao_total=r0.compra_total, teto_total=r0.teto_total,
                              impostos_pct=it["preco"].get("impostos_pct")))
    return bases


def aplicar_composicao(licitacao_id, itens):
    """Calcula a composição de custos (tipos de despesa) e anexa a cada item: it['composicao'], it['resultado']."""
    res = despesas.compor_licitacao(licitacao_id, bases_composicao(itens))
    ULTIMA_COMPOSICAO[licitacao_id] = res
    for it in itens:
        it["composicao"] = res.itens.get(it["id"])
        it["resultado"] = calcular_item(entrada(it))
    return res


def obter_item(item_id):
    r = database.conexao().execute("SELECT licitacao_id FROM itens WHERE id = ?", (item_id,)).fetchone()
    if not r:
        return None
    return next((it for it in listar_itens(r[0]) if it["id"] == item_id), None)


def entrada(item, cotacoes=None, selecionado="?", custos=None, preco=None) -> EntradaItem:
    """Monta a entrada de cálculo de um item (permite substituir partes por valores do formulário)."""
    cotacoes = cotacoes if cotacoes is not None else item["cotacoes"]
    custos = custos if custos is not None else item["custos"]
    preco = preco if preco is not None else item["preco"]
    comp = item.get("composicao")
    if selecionado == "?":
        sel = item.get("fornecedor_selecionado")
        selecionado = sel - 1 if sel else None
    return EntradaItem(
        quantidade=item["quantidade"], teto_unitario=item["valor_max_unit"],
        precos=[c["preco_unit"] for c in cotacoes], selecionado=selecionado,
        aquisicao_manual_unit=custos.get("aquisicao_unit"),
        despesas={"composicao": comp.despesas_total} if comp is not None and comp.informadas else {},
        encargos_pct=comp.pct_faturamento if comp is not None else None,
        impostos_pct=preco.get("impostos_pct"), margem_pct=preco.get("margem_pct"),
        margem_minima_pct=preco.get("margem_minima_pct"), preco_manual_unit=preco.get("preco_manual_unit"))


def calcular(item):
    return calcular_item(entrada(item))


def proximo_numero(licitacao_id) -> str:
    nums = [r[0] for r in database.conexao().execute(
        "SELECT numero_item FROM itens WHERE licitacao_id = ?", (licitacao_id,))]
    inteiros = [int(n) for n in nums if str(n).strip().isdigit()]
    return f"{(max(inteiros) + 1) if inteiros else 1:02d}"


def numero_em_uso(licitacao_id, numero, ignorar_id=None) -> bool:
    r = database.conexao().execute(
        "SELECT id FROM itens WHERE licitacao_id = ? AND TRIM(numero_item) = TRIM(?) AND id IS NOT ?",
        (licitacao_id, numero, ignorar_id)).fetchone()
    return r is not None


def salvar_item(licitacao_id, dados, item_id=None) -> int:
    """Grava os dados básicos do item. Novos itens recebem os percentuais padrão (se configurados)."""
    con = database.conexao()
    valores = (dados["numero_item"].strip(), dados["descricao"].strip(), dados.get("unidade", "").strip() or "un",
               para_db(dados["quantidade"]), para_db(dados.get("valor_max_unit")), dados.get("observacoes", "").strip(),
               (dados.get("lote") or "").strip())
    catalogo = "".join(ch for ch in str(dados.get("codigo_catalogo") or "") if ch.isdigit())
    database.marcar_analises_desatualizadas(licitacao_id)
    with con:
        if item_id:
            con.execute("UPDATE itens SET numero_item=?, descricao=?, unidade=?, quantidade=?, valor_max_unit=?, "
                        "observacoes=?, lote=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                        valores + (item_id,))
            if "codigo_catalogo" in dados:
                con.execute("UPDATE itens SET codigo_catalogo = ? WHERE id = ?", (catalogo, item_id))
            return item_id
        item_id = con.execute("INSERT INTO itens (numero_item, descricao, unidade, quantidade, valor_max_unit, "
                              "observacoes, lote, licitacao_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              valores + (licitacao_id,)).lastrowid
        if catalogo:
            con.execute("UPDATE itens SET codigo_catalogo = ? WHERE id = ?", (catalogo, item_id))
        con.execute("INSERT INTO custos (item_id) VALUES (?)", (item_id,))
        padroes = [database.obter_config(k) or None
                   for k in ("impostos_padrao", "margem_padrao", "margem_minima_padrao")]
        con.execute("INSERT INTO precificacao (item_id, impostos_pct, margem_pct, margem_minima_pct) "
                    "VALUES (?, ?, ?, ?)", (item_id, *padroes))
        return item_id


def salvar_detalhes(item_id, cotacoes, selecionado, custos, preco, referencias=None):
    """Grava cotações, fornecedor escolhido, custos e precificação em uma única transação."""
    con = database.conexao()
    database.marcar_analises_desatualizadas(item_id=item_id)
    with con:
        for c in cotacoes:
            fid = fornecedores.id_por_nome(c["fornecedor_nome"]) if c["fornecedor_nome"].strip() else None
            con.execute(
                "INSERT INTO cotacoes (item_id, posicao, fornecedor_id, marca, modelo, preco_unit, prazo_entrega, "
                "condicao_pagamento, link, observacoes, frete_valor, " + ", ".join(CAMPOS_TEXTO_V6 + CAMPOS_DATA)
                + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?" + ", ?" * len(CAMPOS_TEXTO_V6 + CAMPOS_DATA) + ") "
                "ON CONFLICT(item_id, posicao) DO UPDATE SET fornecedor_id=excluded.fornecedor_id, "
                "marca=excluded.marca, modelo=excluded.modelo, preco_unit=excluded.preco_unit, "
                "prazo_entrega=excluded.prazo_entrega, condicao_pagamento=excluded.condicao_pagamento, "
                "link=excluded.link, observacoes=excluded.observacoes, frete_valor=excluded.frete_valor, "
                + ", ".join(f"{k}=excluded.{k}" for k in CAMPOS_TEXTO_V6 + CAMPOS_DATA),
                (item_id, c["posicao"], fid, c["marca"].strip(), c["modelo"].strip(), para_db(c["preco_unit"]),
                 c["prazo_entrega"].strip(), c["condicao_pagamento"].strip(), c["link"].strip(),
                 c["observacoes"].strip(), para_db(c.get("frete_valor")),
                 *[(c.get(k) or "").strip() for k in CAMPOS_TEXTO_V6 + CAMPOS_DATA]))
        con.execute("UPDATE itens SET fornecedor_selecionado = ?, atualizado_em = datetime('now','localtime') "
                    "WHERE id = ?", (None if selecionado is None else selecionado + 1, item_id))
        if referencias is not None:
            con.execute("UPDATE itens SET referencias_portfolio=? WHERE id=?",
                        (json.dumps(referencias, ensure_ascii=False), item_id))
        chaves = ["aquisicao_unit"]   # despesas ficam na composição de custos (tabela despesas)
        con.execute(
            f"INSERT INTO custos (item_id, {', '.join(chaves)}, observacoes) VALUES (?, {', '.join('?' * len(chaves))}, ?) "
            f"ON CONFLICT(item_id) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in chaves)}, "
            "observacoes=excluded.observacoes",
            (item_id, *[para_db(custos.get(k)) for k in chaves], custos.get("observacoes", "").strip()))
        chaves = [k for k, _ in CAMPOS_PRECO]
        con.execute(
            f"INSERT INTO precificacao (item_id, {', '.join(chaves)}) VALUES (?, ?, ?, ?, ?) "
            f"ON CONFLICT(item_id) DO UPDATE SET {', '.join(f'{k}=excluded.{k}' for k in chaves)}",
            (item_id, *[para_db(preco.get(k)) for k in chaves]))


def salvar_lance(item_id, lance_unit):
    """Registra (ou limpa, com None) o lance informado pelo operador para o item."""
    con = database.conexao()
    database.marcar_analises_desatualizadas(item_id=item_id)
    with con:
        con.execute("INSERT OR IGNORE INTO precificacao (item_id) VALUES (?)", (item_id,))
        con.execute("UPDATE precificacao SET lance_unit = ? WHERE item_id = ?", (para_db(lance_unit), item_id))


def excluir_item(item_id):
    con = database.conexao()
    database.marcar_analises_desatualizadas(item_id=item_id)
    with con:  # cotações, custos e precificação saem em cascata
        con.execute("DELETE FROM itens WHERE id = ?", (item_id,))


def aplicar_percentuais(licitacao_id, impostos=None, margem=None, margem_minima=None) -> int:
    """Aplica percentuais a todos os itens da licitação (None = não altera aquele campo)."""
    con = database.conexao()
    ids = [r[0] for r in con.execute("SELECT id FROM itens WHERE licitacao_id = ?", (licitacao_id,))]
    database.marcar_analises_desatualizadas(licitacao_id)
    with con:
        for iid in ids:
            con.execute("INSERT OR IGNORE INTO precificacao (item_id) VALUES (?)", (iid,))
            for campo_, valor in (("impostos_pct", impostos), ("margem_pct", margem),
                                  ("margem_minima_pct", margem_minima)):
                if valor is not None:
                    con.execute(f"UPDATE precificacao SET {campo_} = ? WHERE item_id = ?", (para_db(valor), iid))
    return len(ids)


# ==========================================================================
# Cadastro do item (janela)
# ==========================================================================

class DialogoItem(E.Dialogo):
    def __init__(self, master, licitacao_id, item_id=None, ao_salvar=None):
        super().__init__(master, "Editar item" if item_id else "Novo item", 660, 560)
        self.lic_id, self.item_id, self.ao_salvar = licitacao_id, item_id, ao_salvar
        self.v = {k: tk.StringVar() for k in ("numero_item", "descricao", "unidade", "quantidade", "valor_max_unit",
                                               "lote", "codigo_catalogo")}
        self.teto_total = tk.StringVar(value="—")

        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        corpo = q.interior
        corpo.columnconfigure(1, weight=1)
        ttk.Label(corpo, text=self.title(), style="Titulo.TLabel").grid(row=0, column=0, columnspan=2,
                                                                         sticky="w", pady=(0, 10))
        E.campo(corpo, 1, 0, "Número do item *", self.v["numero_item"], 10, sticky="w")
        E.campo(corpo, 2, 0, "Descrição *", self.v["descricao"], 50)
        ttk.Label(corpo, text="Unidade de medida").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Combobox(corpo, textvariable=self.v["unidade"], values=UNIDADES, width=12).grid(
            row=3, column=1, sticky="w", pady=4)
        E.campo(corpo, 4, 0, "Quantidade *", self.v["quantidade"], 14, sticky="w")
        E.campo(corpo, 5, 0, "Valor máximo unitário (R$)", self.v["valor_max_unit"], 18, sticky="w")
        ttk.Label(corpo, text="Valor máximo total").grid(row=6, column=0, sticky="w", pady=4)
        ttk.Label(corpo, textvariable=self.teto_total, font=E.F_NEGRITO).grid(row=6, column=1, sticky="w")
        E.campo(corpo, 7, 0, "Lote (opcional)", self.v["lote"], 10, sticky="w")
        ttk.Label(corpo, text="Itens com o mesmo lote são analisados juntos quando o julgamento é por lote.",
                  style="Suave.TLabel").grid(row=8, column=1, sticky="w")
        E.campo(corpo, 9, 0, "Código CATMAT/CATSER", self.v["codigo_catalogo"], 14, sticky="w")
        ttk.Label(corpo, text="Opcional. Usado para consultar preços praticados no Compras.gov.br.",
                  style="Suave.TLabel").grid(row=10, column=1, sticky="w")
        ttk.Label(corpo, text="Observações").grid(row=11, column=0, sticky="nw", pady=4)
        self.obs = tk.Text(corpo, height=4, width=50, font=E.F_NORMAL, relief="solid", bd=1, wrap="word")
        self.obs.grid(row=11, column=1, sticky="nsew", pady=4)
        corpo.rowconfigure(11, weight=1)

        bt = ttk.Frame(corpo)
        bt.grid(row=12, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="left", padx=4)

        for k in ("quantidade", "valor_max_unit"):
            self.v[k].trace_add("write", lambda *a: self._teto())
        if item_id:
            it = obter_item(item_id)
            self.v["numero_item"].set(it["numero_item"])
            self.v["descricao"].set(it["descricao"])
            self.v["unidade"].set(it["unidade"])
            self.v["quantidade"].set(fmt_qtd(it["quantidade"]))
            self.v["valor_max_unit"].set(para_campo(it["valor_max_unit"]))
            self.v["lote"].set(it.get("lote") or "")
            self.v["codigo_catalogo"].set(MC.codigo_catalogo(it))
            self.obs.insert("1.0", it["observacoes"] or "")
        else:
            self.v["numero_item"].set(proximo_numero(licitacao_id))
            self.v["unidade"].set("un")
        self.mostrar()

    def _teto(self):
        erros = []
        q = E.ler_decimal(self.v["quantidade"], "Quantidade", erros)
        t = E.ler_decimal(self.v["valor_max_unit"], "Teto", erros)
        self.teto_total.set(fmt_moeda(arredondar(q * t)) if q is not None and t is not None and not erros else "—")

    def salvar(self):
        erros = []
        numero = self.v["numero_item"].get().strip()
        if not numero:
            erros.append("Informe o número do item.")
        elif numero_em_uso(self.lic_id, numero, self.item_id):
            erros.append(f"Já existe o item {numero} nesta licitação.")
        if not self.v["descricao"].get().strip():
            erros.append("Informe a descrição.")
        qtd = E.ler_decimal(self.v["quantidade"], "Quantidade", erros)
        if qtd is None and not any("Quantidade" in e for e in erros):
            erros.append("Informe a quantidade.")
        elif qtd is not None and qtd <= 0:
            erros.append("A quantidade deve ser maior que zero.")
        teto = E.ler_decimal(self.v["valor_max_unit"], "Valor máximo unitário", erros)
        if teto is not None and teto < 0:
            erros.append("O valor máximo unitário não pode ser negativo.")
        cat = self.v["codigo_catalogo"].get().strip()
        if cat and not cat.isdigit():
            erros.append("O código CATMAT/CATSER deve conter apenas números.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        dados = {k: v.get() for k, v in self.v.items()}
        dados.update(quantidade=qtd, valor_max_unit=teto, observacoes=self.obs.get("1.0", "end"))
        iid = salvar_item(self.lic_id, dados, self.item_id)
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar(iid)


# ==========================================================================
# Simulador de lance (componente reutilizável: aba e janela flutuante)
# ==========================================================================

CORES_NIVEL = {"verde": E.POSITIVO, "amarelo": E.AMARELO, "laranja": E.LARANJA, "vermelho": E.NEGATIVO}


class SimuladorLance(ttk.Frame):
    """Recebe uma função que devolve o contexto atual do item (dict) e simula lances em tempo real."""

    def __init__(self, parent, obter_contexto, fundo="Branco."):
        super().__init__(parent, style=fundo + "TFrame")
        self.obter_contexto = obter_contexto
        self.lance = tk.StringVar()
        self.ref = {k: tk.StringVar(value="—") for k in
                    ("item", "teto", "custo", "ideal", "minimo", "equilibrio")}
        self.res = {k: tk.StringVar(value="—") for k in ("total", "impostos", "lucro", "margem", "desconto")}
        lbl = fundo + "TLabel"

        esq = ttk.Frame(self, style=fundo + "TFrame")
        esq.grid(row=0, column=0, sticky="nw", padx=(0, 10))
        for i, (k, rot) in enumerate((("item", "Item selecionado"), ("teto", "Valor máximo do edital (unit.)"),
                                      ("custo", "Custo operacional (total)"), ("ideal", "Preço ideal (unit.)"),
                                      ("minimo", "Preço mínimo (unit.)"), ("equilibrio", "Preço de equilíbrio (unit.)"))):
            ttk.Label(esq, text=rot, style="Suave" + ("Branco" if fundo else "") + ".TLabel").grid(
                row=i, column=0, sticky="w", pady=2)
            ttk.Label(esq, textvariable=self.ref[k], style=lbl, font=E.F_NEGRITO,
                      wraplength=135).grid(row=i, column=1, sticky="w", padx=(10, 0), pady=2)

        dir_ = ttk.Frame(self, style=fundo + "TFrame")
        dir_.grid(row=0, column=1, sticky="nw")
        ttk.Label(dir_, text="Novo lance unitário (R$)", style=lbl, font=E.F_NEGRITO).grid(row=0, column=0, sticky="w")
        ent = ttk.Entry(dir_, textvariable=self.lance, width=18, font=(E.FONTE, 14))
        ent.grid(row=1, column=0, sticky="w", pady=(2, 6))
        atalhos = ttk.Frame(dir_, style=fundo + "TFrame")
        atalhos.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 8))
        for rot, chave in (("Usar ideal", "ideal_d"), ("Usar mínimo", "minimo_d"), ("Usar equilíbrio", "equilibrio_d")):
            ttk.Button(atalhos, text=rot, command=lambda c=chave: self._usar(c)).pack(side="left", padx=(0, 6))
        for i, (k, rot) in enumerate((("total", "Valor total do lance"), ("impostos", "Impostos estimados"),
                                      ("lucro", "Lucro estimado"), ("margem", "Margem de lucro"),
                                      ("desconto", "Desconto sobre o teto"))):
            ttk.Label(dir_, text=rot, style=lbl).grid(row=3 + i, column=0, sticky="w", pady=2)
            ttk.Label(dir_, textvariable=self.res[k], style=lbl, font=E.F_NEGRITO).grid(
                row=3 + i, column=1, sticky="e", padx=(16, 0), pady=2)
        self.indicador = tk.Label(dir_, text="Informe um lance para simular.", bg=E.FUNDO, fg=E.TEXTO_SUAVE,
                                  font=E.F_NEGRITO, padx=12, pady=8, anchor="w", justify="left", wraplength=260)
        self.indicador.grid(row=8, column=0, columnspan=2, sticky="we", pady=(10, 0))
        self.lance.trace_add("write", lambda *a: self.atualizar())
        self.atualizar()

    def _usar(self, chave):
        ctx = self.obter_contexto() or {}
        if ctx.get(chave) is not None:
            self.lance.set(para_campo(ctx[chave]))

    def atualizar(self):
        ctx = self.obter_contexto() or {}
        rotulo = ctx.get("rotulo") or "Nenhum item selecionado"
        self.ref["item"].set(rotulo if len(rotulo) <= 75 else rotulo[:72] + "…")
        self.ref["teto"].set(fmt_moeda(ctx.get("teto_unit")))
        self.ref["custo"].set(fmt_moeda(ctx.get("custo_total")))
        self.ref["ideal"].set(fmt_moeda(ctx.get("ideal_d")))
        self.ref["minimo"].set(fmt_moeda(ctx.get("minimo_d")))
        self.ref["equilibrio"].set(fmt_moeda(ctx.get("equilibrio_d")))
        if not self.lance.get().strip() or not ctx:
            for v in self.res.values():
                v.set("—")
            self.indicador.configure(text="Informe um lance para simular.", bg=E.FUNDO, fg=E.TEXTO_SUAVE)
            return
        erros = []
        lance = E.ler_decimal(self.lance, "Lance", erros)
        r = simular_lance(lance, ctx.get("quantidade"), ctx.get("custo_total"), ctx.get("impostos_pct"),
                          ctx.get("margem_pct"), ctx.get("margem_minima_pct"), ctx.get("teto_unit"))
        erros += r.erros
        if erros:
            for v in self.res.values():
                v.set("—")
            self.indicador.configure(text="\n".join(erros), bg=E.FUNDO_NEGATIVO, fg=E.NEGATIVO)
            return
        self.res["total"].set(fmt_moeda(r.total))
        self.res["impostos"].set(fmt_moeda(r.impostos))
        self.res["lucro"].set(fmt_moeda(r.lucro))
        self.res["margem"].set(fmt_pct(r.margem))
        self.res["desconto"].set(fmt_pct(r.desconto_teto_pct))
        self.indicador.configure(text="●  " + r.mensagem, bg=CORES_NIVEL[r.nivel], fg=E.BRANCO)


class JanelaSimulador(tk.Toplevel):
    """Pequena janela flutuante do simulador para usar durante o pregão."""

    def __init__(self, master, obter_contexto):
        super().__init__(master)
        self.title("Simular lance — AtivaLICITEI")
        self.configure(bg=E.FUNDO)
        self.resizable(False, False)
        topo = tk.BooleanVar(value=True)
        self.attributes("-topmost", True)
        sim = SimuladorLance(self, obter_contexto, fundo="")
        sim.pack(padx=16, pady=(14, 6))
        rod = ttk.Frame(self)
        rod.pack(fill="x", padx=16, pady=(0, 12))
        ttk.Checkbutton(rod, text="Manter sempre visível", variable=topo,
                        command=lambda: self.attributes("-topmost", topo.get())).pack(side="left")
        ttk.Button(rod, text="Atualizar dados do item", command=sim.atualizar).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        E.centralizar(self, master.winfo_toplevel())


# ==========================================================================
# Painel do item selecionado (parte inferior da tela principal)
# ==========================================================================

class PainelItem(ttk.Frame):
    """Cartão "Item selecionado" + abas Cotações / Composição de custos / Precificação / Simular lance."""

    ABAS = ("cotacoes", "custos", "preco", "lance")

    def __init__(self, parent, ao_salvar=None):
        super().__init__(parent)
        self.ao_salvar = ao_salvar
        self.item = None
        self.alterado = False
        self._carregando = False
        self.resultado = None

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.abas_sem_edicao = ()
        self._montar_abas()
        self._montar_cartao()
        self._montar_portfolio()
        self.carregar(None)

    # ---------------- cartão "Item selecionado" -----------------------------
    def _montar_portfolio(self):
        self.q_portfolio = E.QuadroRolavel(self.nb, horizontal=False)
        self.nb.insert(1, self.q_portfolio, text="  Portfólio  ")
        corpo = self.q_portfolio.interior
        self.lb_natureza = ttk.Label(corpo, style="Branco.TLabel", font=E.F_NEGRITO)
        self.lb_natureza.pack(anchor="w", pady=(0, 6))
        ttk.Button(corpo, text="Adicionar do Portfólio", style="Accent.TButton",
                   command=self.escolher_portfolio).pack(anchor="w")
        self.acoes_referencias = ttk.Frame(corpo)
        self.acoes_referencias.pack(anchor="w", pady=(6, 0))
        self.lb_referencias = ttk.Label(corpo, style="Branco.TLabel", wraplength=640, justify="left")
        self.lb_referencias.pack(anchor="w", pady=10)

    def _atualizar_portfolio(self):
        item = self.item or {}
        referencias = list(self.referencias_portfolio.values())
        tipo = item.get("natureza") or (referencias[0]["tipo"] if referencias else "")
        unidade = item.get("unidade") or "não informada"
        self.lb_natureza.configure(text=f"{tipo or 'Natureza a conferir'} · Unidade do edital: {unidade}")
        self.lb_referencias.configure(text="\n\n".join(MC.texto_ficha_portfolio(ref) for ref in referencias)
                                      or "Nenhuma ficha do Portfólio vinculada.")
        for widget in self.acoes_referencias.winfo_children():
            widget.destroy()
        for chave in self.referencias_portfolio:
            rotulo = "Remover execução própria" if chave == "proprio" else f"Remover oferta {chave}"
            ttk.Button(self.acoes_referencias, text=rotulo,
                       command=lambda k=chave: self._remover_portfolio(k)).pack(side="left", padx=(0, 5))
        servico = tipo == "Serviço"
        for chave in ("marca", "modelo"):
            for widget in self.campos_cot[chave]:
                if servico:
                    widget.grid_remove()
                else:
                    widget.grid()
        for chave, texto in {
            "preco_unit": f"Preço por {unidade} (R$)" if item else "Preço unitário (R$)",
            "prazo_entrega": "Prazo de execução" if servico else "Prazo de entrega",
            "estoque": "Capacidade / disponibilidade" if servico else "Estoque / disponibilidade",
            "garantia": "Garantia do serviço" if servico else "Garantia do produto",
            "link": "Link da proposta" if servico else "Link do produto",
        }.items():
            self.campos_cot[chave][0].configure(text=texto)

    def _remover_portfolio(self, chave):
        ficha = self.referencias_portfolio[chave]
        if not E.confirmar(self, "Remover oferta", "Remover a ficha e os valores vinculados a esta posição?"):
            return
        if chave == "proprio":
            if ficha["custo_copiado"]:
                self.cus_vars["aquisicao_unit"].set("")
        else:
            j = int(chave) - 1
            for campo in self.cot_vars[j].values():
                campo.set("")
            if self.sel.get() == str(j):
                self.sel.set("auto")
        del self.referencias_portfolio[chave]
        self.alterado = True
        self._atualizar_portfolio()
        self.recalcular()

    def escolher_portfolio(self):
        if not self.item:
            return
        import mapa_cotacao_ui

        natureza = self.item.get("natureza") or next(
            (f["tipo"] for f in self.referencias_portfolio.values()), "")
        mapa_cotacao_ui.EscolherOfertaPortfolio(self, dict(self.item, natureza=natureza), self._aplicar_portfolio)

    def _aplicar_portfolio(self, oferta, copiar_preco):
        item = self.item
        try:
            ficha = MC.ficha_portfolio(item, oferta, copiar_preco)
        except ValueError as exc:
            E.erro(self, str(exc))
            return False
        if not oferta["fornecedor_id"]:
            if oferta["tipo"] != "Serviço":
                E.erro(self, "Vincule um fornecedor ao produto no Portfólio.")
                return False
            chave = "proprio"
            if chave in self.referencias_portfolio or (copiar_preco and self.cus_vars["aquisicao_unit"].get()):
                E.erro(self, "O item já tem uma referência ou custo de execução própria.")
                return False
            if copiar_preco:
                self.cus_vars["aquisicao_unit"].set(para_campo(de_db(ficha["custo_final"])))
        else:
            posicao = next((j for j, campos in enumerate(self.cot_vars)
                            if not any(v.get().strip() for v in campos.values())
                            and str(j + 1) not in self.referencias_portfolio), None)
            if posicao is None:
                E.erro(self, "As três posições de cotação estão ocupadas.")
                return False
            chave = str(posicao + 1)
            campos = self.cot_vars[posicao]
            for k, valor in (("fornecedor_nome", oferta["fornecedor"]), ("marca", oferta["marca"]),
                             ("modelo", oferta["modelo"]), ("link", oferta.get("oferta"))):
                campos[k].set(valor or "")
            if copiar_preco:
                campos["preco_unit"].set(para_campo(de_db(ficha["custo_final"])))
        self.referencias_portfolio[chave] = ficha
        self.alterado = True
        self._atualizar_portfolio()
        self.nb.select(self.q_portfolio)
        return True

    def _montar_cartao(self):
        quadro = E.QuadroRolavel(self.nb, horizontal=True)
        self.nb.insert(0, quadro, text="  Detalhes do item  ")
        self.q_detalhes = quadro
        card = quadro.interior
        card.columnconfigure(1, weight=1)
        tk.Label(card, text="Item selecionado", bg=E.BRANCO, fg=E.TEXTO, font=(E.FONTE, 10, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=2, pady=(2, 4))
        self.card = {}
        linhas = (("item", "Item"), ("descricao", "Descrição"), ("quantidade", "Quantidade"),
                  ("teto_unit", "Teto unitário"), ("teto_total", "Teto total"), ("fornecedor", "Fornecedor"),
                  ("custo", "Custo operacional"), ("venda", "Venda unitária"), ("status", "Status"))
        for i, (k, rot) in enumerate(linhas, start=1):
            tk.Label(card, text=rot + ":", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA).grid(
                row=i, column=0, sticky="nw", padx=(2, 4), pady=1)
            lb = tk.Label(card, text="—", bg=E.BRANCO, fg=E.TEXTO, font=E.F_PEQUENA, anchor="w",
                          justify="left", wraplength=760)
            lb.grid(row=i, column=1, sticky="ew", padx=(0, 2), pady=3)
            self.card[k] = lb
        card.rowconfigure(len(linhas) + 1, weight=1)

    # ---------------- abas ----------------------------------------------------
    def _montar_abas(self):
        direita = tk.Frame(self, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        direita.grid(row=0, column=0, sticky="nsew")
        direita.rowconfigure(0, weight=1)
        direita.columnconfigure(0, weight=1)
        self.nb = ttk.Notebook(direita)
        self.nb.grid(row=0, column=0, sticky="nsew")

        self.q_cot = E.QuadroRolavel(self.nb, horizontal=True)
        self.q_cus = E.QuadroRolavel(self.nb, horizontal=True)
        self.q_pre = E.QuadroRolavel(self.nb, horizontal=True)
        self.q_lan = E.QuadroRolavel(self.nb, horizontal=True)
        self.nb.add(self.q_cot, text="  Cotações  ")
        self.nb.add(self.q_cus, text="  Composição de custos  ")
        self.nb.add(self.q_pre, text="  Precificação  ")
        self.nb.add(self.q_lan, text="  Simular lance  ")
        self.nb.bind("<<NotebookTabChanged>>", self._aba_alterada)

        self._aba_cotacoes(self.q_cot.interior)
        self._aba_custos(self.q_cus.interior)
        self._aba_preco(self.q_pre.interior)
        self.simulador = SimuladorLance(self.q_lan.interior, self.contexto_lance)
        self.simulador.grid(row=1, column=0, columnspan=2, sticky="nw")
        self.titulo_lance = ttk.Label(self.q_lan.interior, style="Branco.TLabel", font=E.F_TITULO)
        self.titulo_lance.grid(row=0, column=0, sticky="w", pady=(0, 8))
        ttk.Button(self.q_lan.interior, text="Abrir em janela flutuante",
                   command=lambda: JanelaSimulador(self, self.contexto_lance)).grid(row=0, column=1, sticky="e")
        self.q_lan.interior.columnconfigure(1, weight=1)

        barra = tk.Frame(direita, bg=E.BRANCO)
        self.barra_edicao = barra
        barra.grid(row=1, column=0, sticky="ew", padx=6, pady=3)
        barra.columnconfigure(2, weight=1)
        self.msg = tk.Label(barra, text="", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, anchor="w",
                            justify="left", wraplength=700)
        self.msg.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.msg.bind("<Configure>", lambda e: self.msg.configure(wraplength=max(100, e.width-8)))
        self.bt_salvar = ttk.Button(barra, text="Salvar alterações", style="Accent.TButton", command=self.salvar)
        self.bt_salvar.grid(row=1, column=0, sticky="w")
        self.bt_desfazer = ttk.Button(barra, text="Desfazer", command=lambda: self.carregar(self.item and self.item["id"]))
        self.bt_desfazer.grid(row=1, column=1, sticky="w", padx=4)

    def _aba_alterada(self, _=None):
        if hasattr(self, "simulador"):
            self.simulador.atualizar()
        if hasattr(self, "barra_edicao"):
            if self.nb.select() in self.abas_sem_edicao:
                self.barra_edicao.grid_remove()
            else:
                self.barra_edicao.grid()

    def _var(self):
        v = tk.StringVar()
        v.trace_add("write", self._mudou)
        return v

    def _aba_cotacoes(self, f):
        self.titulo_cot = ttk.Label(f, style="Branco.TLabel", font=E.F_TITULO)
        self.titulo_cot.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        self.cot_vars = [{k: self._var() for k, _ in CAMPOS_COTACAO} for _ in range(3)]
        self.sel = tk.StringVar(value="auto")
        self.sel.trace_add("write", self._mudou)
        self.cab_forn = []
        self.campos_cot = {}
        for j in range(3):
            f.columnconfigure(j + 1, weight=1, uniform="forn")
            lb = tk.Label(f, text=f"Fornecedor {j + 1}", bg=E.BRANCO, fg=E.TEXTO, font=E.F_NEGRITO, anchor="w")
            lb.grid(row=1, column=j + 1, sticky="we", padx=6)
            self.cab_forn.append(lb)
        for i, (k, rot) in enumerate(CAMPOS_COTACAO, start=2):
            rotulo = ttk.Label(f, text=rot, style="Branco.TLabel")
            rotulo.grid(row=i, column=0, sticky="w", padx=(0, 10), pady=3)
            self.campos_cot[k] = [rotulo]
            for j in range(3):
                if k == "fornecedor_nome":
                    w = ttk.Entry(f, textvariable=self.cot_vars[j][k], state="readonly")
                elif k in OPCOES_COTACAO:
                    w = ttk.Combobox(f, textvariable=self.cot_vars[j][k], state="readonly", width=14,
                                     values=list(OPCOES_COTACAO[k].values()))
                elif k == "link":
                    w = ttk.Frame(f, style="Branco.TFrame")
                    ttk.Entry(w, textvariable=self.cot_vars[j][k]).pack(side="left", fill="x", expand=True)
                    ttk.Button(w, text="↗", width=3, command=lambda j=j: self._abrir_link(j)).pack(side="left", padx=(4, 0))
                else:
                    w = ttk.Entry(f, textvariable=self.cot_vars[j][k])
                w.grid(row=i, column=j + 1, sticky="we", padx=6, pady=3)
                self.campos_cot[k].append(w)
        linha = len(CAMPOS_COTACAO) + 2
        ttk.Label(f, text="Fornecedor escolhido", style="Branco.TLabel").grid(row=linha, column=0, sticky="w", pady=(8, 0))
        for j in range(3):
            ttk.Radiobutton(f, text="Usar este fornecedor", value=str(j), variable=self.sel,
                            style="Branco.TRadiobutton").grid(row=linha, column=j + 1, sticky="w", padx=6, pady=(8, 0))
        ttk.Radiobutton(f, text="Automático: usar sempre a menor cotação válida", value="auto", variable=self.sel,
                        style="Branco.TRadiobutton").grid(row=linha + 1, column=1, columnspan=3, sticky="w", padx=6, pady=(4, 0))
        self.lb_menor = ttk.Label(f, style="Branco.TLabel", font=E.F_NEGRITO, foreground=E.POSITIVO)
        self.lb_menor.grid(row=linha + 2, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self.lb_sug = ttk.Label(f, style="SuaveBranco.TLabel", wraplength=760, justify="left")
        self.lb_sug.grid(row=linha + 3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Button(f, text="Adicionar do Portfólio", style="Accent.TButton",
                   command=self.escolher_portfolio).grid(row=linha + 4, column=0, columnspan=4, sticky="w", pady=8)

    def _aba_custos(self, f):
        self.titulo_cus = ttk.Label(f, style="Branco.TLabel", font=E.F_TITULO)
        self.titulo_cus.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        ttk.Label(f, text="Despesas lançadas por tipo para este item, incluindo a parte rateada das despesas do lote "
                       "e da licitação. Lance zero ou \"não aplicável\" quando for o caso: sem lançamento = não informado.",
                  style="SuaveBranco.TLabel", wraplength=900, justify="left").grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(0, 6))
        self.cus_vars = {k: self._var() for k in ("aquisicao_unit", "observacoes")}
        ent = ttk.Frame(f, style="Branco.TFrame")
        ent.grid(row=3, column=0, sticky="nw", pady=(10, 0))
        ttk.Label(ent, text="Valor unitário de aquisição (R$)", style="Branco.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(ent, textvariable=self.cus_vars["aquisicao_unit"], width=16).grid(row=0, column=1, sticky="w", padx=(10, 28))
        ttk.Label(ent, text="Observações", style="Branco.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Entry(ent, textvariable=self.cus_vars["observacoes"], width=40).grid(row=0, column=3, sticky="w", padx=10)
        self.lb_aquis = ttk.Label(ent, style="SuaveBranco.TLabel", wraplength=900, justify="left")
        self.lb_aquis.grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 0))

        lista = ttk.Frame(f, style="Branco.TFrame")
        lista.grid(row=2, column=0, sticky="nsew")
        lista.columnconfigure(0, weight=1)
        cols = [("tipo", "Tipo de despesa", 250, "w"), ("cat", "Categoria", 110, "w"), ("origem", "Origem", 110, "w"),
                ("sit", "Situação", 150, "w"), ("valor", "Valor no item", 130, "e"), ("memo", "Cálculo", 360, "w")]
        q, self.tv_desp = E.tabela_com_rolagem(lista, cols, 8)
        q.grid(row=0, column=0, sticky="nsew")
        self.tv_desp.tag_configure("auto", foreground=E.TEXTO_SUAVE)
        self.tv_desp.tag_configure("pend", foreground=E.AMARELO)
        self.tv_desp.bind("<Double-1>", lambda e: self._editar_despesa())
        bt = ttk.Frame(lista, style="Branco.TFrame")
        bt.grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(bt, text="+ Lançar despesa neste item", style="Accent.TButton",
                   command=self._nova_despesa).pack(side="left")
        ttk.Button(bt, text="Editar lançamento", command=self._editar_despesa).pack(side="left", padx=6)
        ttk.Button(bt, text="Composição da licitação…", command=self._abrir_composicao).pack(side="left")
        self.lb_desp_pend = ttk.Label(lista, style="SuaveBranco.TLabel", foreground=E.AMARELO, wraplength=900,
                                      justify="left")
        self.lb_desp_pend.grid(row=2, column=0, sticky="w", pady=(4, 0))

        res = ttk.Frame(f, style="Branco.TFrame")
        res.grid(row=4, column=0, sticky="w", pady=(10, 0))
        self.cus_res = {}
        for i, (k, rot) in enumerate((("unit", "Aquisição unitária"), ("aquis", "Custo de aquisição"),
                                      ("desp", "Despesas adicionais"), ("op", "Custo operacional"),
                                      ("op_unit", "Custo oper. unitário"))):
            caixa = tk.Frame(res, bg="#F2F7F7", highlightbackground=E.BORDA, highlightthickness=1)
            caixa.grid(row=0, column=i, sticky="nsew", padx=(0, 10))
            tk.Label(caixa, text=rot, bg="#F2F7F7", fg=E.TEXTO_SUAVE, font=E.F_PEQUENA).pack(anchor="w", padx=12, pady=(8, 0))
            lb = tk.Label(caixa, text="—", bg="#F2F7F7", fg=E.TEXTO, font=(E.FONTE, 12, "bold"))
            lb.pack(anchor="w", padx=12, pady=(0, 8))
            self.cus_res[k] = lb

    def _aba_preco(self, f):
        self.titulo_pre = ttk.Label(f, style="Branco.TLabel", font=E.F_TITULO)
        self.titulo_pre.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.pre_vars = {k: self._var() for k, _ in CAMPOS_PRECO}
        ent = ttk.Frame(f, style="Branco.TFrame")
        ent.grid(row=1, column=0, sticky="nw")
        for i, (k, rot) in enumerate(CAMPOS_PRECO):
            ttk.Label(ent, text=rot, style="Branco.TLabel").grid(row=i, column=0, sticky="w", pady=3, padx=(0, 10))
            ttk.Entry(ent, textvariable=self.pre_vars[k], width=14).grid(row=i, column=1, sticky="w", pady=3)
        ttk.Label(ent, text="Preço manual: deixe em branco para usar o preço sugerido.",
                  style="SuaveBranco.TLabel").grid(row=len(CAMPOS_PRECO), column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Button(ent, text="Preencher com os percentuais padrão", command=self._padroes).grid(
            row=len(CAMPOS_PRECO) + 1, column=0, columnspan=2, sticky="w", pady=(8, 0))

        res = ttk.LabelFrame(f, text="Formação de preço", style="Branco.TLabelframe", padding=12)
        res.grid(row=1, column=1, sticky="nw", padx=(36, 0))
        ttk.Label(res, text="Unitário", style="SuaveBranco.TLabel").grid(row=0, column=1, sticky="e", padx=(24, 0))
        ttk.Label(res, text="Total", style="SuaveBranco.TLabel").grid(row=0, column=2, sticky="e", padx=(24, 0))
        self.pre_res = {}
        linhas = (("sugerido", "Preço de venda sugerido"), ("minimo", "Preço mínimo para negociação"),
                  ("equilibrio", "Preço de equilíbrio"), ("venda", "Venda considerada"),
                  ("impostos", "Impostos sobre a venda"), ("lucro", "Lucro estimado"),
                  ("margem", "Margem de lucro efetiva"), ("dif", "Diferença para o teto do edital"))
        for i, (k, rot) in enumerate(linhas, start=1):
            ttk.Label(res, text=rot, style="Branco.TLabel").grid(row=i, column=0, sticky="w", pady=2)
            a = ttk.Label(res, text="", style="Valor.TLabel")
            b = ttk.Label(res, text="", style="Valor.TLabel")
            a.grid(row=i, column=1, sticky="e", padx=(24, 0), pady=2)
            b.grid(row=i, column=2, sticky="e", padx=(24, 0), pady=2)
            self.pre_res[k] = (a, b)

    # ---------------- comportamento ------------------------------------------
    def _abrir_link(self, j):
        url = self.cot_vars[j]["link"].get().strip()
        if url:
            webbrowser.open(url if "://" in url else "https://" + url)

    def _padroes(self):
        for chave, k in (("impostos_padrao", "impostos_pct"), ("margem_padrao", "margem_pct"),
                         ("margem_minima_padrao", "margem_minima_pct")):
            valor = database.obter_config(chave)
            if valor:
                self.pre_vars[k].set(para_campo(de_db(valor)))

    def _mudou(self, *_):
        if self._carregando or not self.item:
            return
        self.alterado = True
        self.recalcular()

    def _habilitar(self, ativo: bool):
        estado = "!disabled" if ativo else "disabled"
        for quadro in (self.q_cot, self.q_cus, self.q_pre, self.q_lan, self.q_portfolio):
            for w in quadro.interior.winfo_children():
                self._estado_rec(w, estado)
        self.bt_salvar.state([estado])
        self.bt_desfazer.state([estado])

    def _estado_rec(self, w, estado):
        try:
            w.state([estado])
        except (AttributeError, tk.TclError):
            pass
        for filho in w.winfo_children():
            self._estado_rec(filho, estado)

    # ---------------- despesas (composição de custos) -------------------------
    def _preencher_despesas(self):
        tv = self.tv_desp
        tv.delete(*tv.get_children())
        it = self.item
        comp = it.get("composicao") if it else None
        if not comp:
            self.lb_desp_pend.configure(text="")
            return
        for n, ln in enumerate(comp.linhas):
            if ln.pct_faturamento is not None:
                valor = fmt_pct(ln.pct_faturamento) + " s/ venda"
            elif ln.valor is not None:
                valor = fmt_moeda(ln.valor) + (" (recuperável)" if ln.recuperavel else "")
            else:
                valor = "—"
            tags = ["par" if n % 2 == 0 else "impar"]
            if ln.automatico:
                tags.append("auto")
            elif ln.situacao == "pendente":
                tags.append("pend")
            iid = f"l{ln.lancamento_id}_{n}" if ln.lancamento_id else f"a{n}"
            tv.insert("", "end", iid=iid, tags=tuple(tags), values=(
                ln.tipo, NOME_CATEGORIA.get(ln.categoria, ln.categoria), ln.origem,
                "Automático" if ln.automatico else NOME_SITUACAO.get(ln.situacao, ln.situacao), valor, ln.memoria))
        avisos = [t for _, t in comp.avisos]
        self.lb_desp_pend.configure(text="  ".join(["⚠ " + p for p in comp.pendencias + avisos]))

    def _antes_de_despesa(self) -> bool:
        if not self.item:
            return False
        if self.alterado:
            if not E.confirmar(self, "Salvar alterações", "Salvar as alterações do item antes de lançar despesas?"):
                return False
            return self.salvar()
        return True

    def _despesa_salva(self):
        iid = self.item["id"]
        self.carregar(iid)
        if self.ao_salvar:
            self.ao_salvar(iid)

    def _nova_despesa(self):
        if self._antes_de_despesa():
            despesas.DialogoLancamento(self, self.item["licitacao_id"], listar_itens(self.item["licitacao_id"]),
                                       item_id=self.item["id"], ao_salvar=self._despesa_salva)

    def _editar_despesa(self):
        sel = self.tv_desp.selection()
        if not sel or not sel[0].startswith("l"):
            E.erro(self, "Selecione um lançamento (as linhas automáticas vêm da cotação, da precificação e das premissas).")
            return
        if self._antes_de_despesa():
            did = int(sel[0][1:].split("_")[0])
            if despesas.bloqueado_pela_logistica(self, did):
                return
            despesas.DialogoLancamento(self, self.item["licitacao_id"], listar_itens(self.item["licitacao_id"]),
                                       did=did, ao_salvar=self._despesa_salva)

    def _abrir_composicao(self):
        if self._antes_de_despesa():
            despesas.JanelaComposicao(self, self.item["licitacao_id"], ao_alterar=self._despesa_salva)

    def carregar(self, item_id):
        """Carrega um item do banco nos campos (None = nenhum item)."""
        self._carregando = True
        self.item = obter_item(item_id) if item_id else None
        it = self.item
        self.referencias_portfolio = dict(it["referencias_portfolio"]) if it else {}
        self._atualizar_portfolio()
        for j in range(3):
            c = it["cotacoes"][j] if it else {}
            for k, _ in CAMPOS_COTACAO:
                val = c.get(k) if it else None
                if k in OPCOES_COTACAO:
                    val = OPCOES_COTACAO[k].get(val or "", "")
                elif k in CAMPOS_DATA:
                    val = MC.data_br(val)
                self.cot_vars[j][k].set(para_campo(val) if k in ("preco_unit", "frete_valor") else (val or ""))
        sel = it.get("fornecedor_selecionado") if it else None
        self.sel.set(str(sel - 1) if sel else "auto")
        for k, v in self.cus_vars.items():
            val = it["custos"].get(k) if it else None
            v.set((val or "") if k == "observacoes" else para_campo(val))
        self._preencher_despesas()
        for k, v in self.pre_vars.items():
            v.set(para_campo(it["preco"].get(k)) if it else "")
        self.lb_sug.configure(text="Inclua a oferta pelo Portfólio." if it else "")
        rot = f"— Item {it['numero_item']}" if it else ""
        self.titulo_cot.configure(text=f"Cotações de fornecedores {rot}")
        self.titulo_cus.configure(text=f"Composição de custos {rot}")
        self.titulo_pre.configure(text=f"Formação de preço {rot}")
        self.titulo_lance.configure(text=f"Simulador de lance {rot}")
        self._carregando = False
        self.alterado = False
        self._habilitar(it is not None)
        self.recalcular()

    def _ler_formulario(self, erros):
        cots = []
        for j in range(3):
            c = {k: self.cot_vars[j][k].get() for k, _ in CAMPOS_COTACAO}
            for k, ops in OPCOES_COTACAO.items():
                c[k] = {v: kk for kk, v in ops.items()}.get(c[k], "")
            c["posicao"] = j + 1
            c["preco_unit"] = E.ler_decimal(self.cot_vars[j]["preco_unit"], f"Preço do fornecedor {j + 1}", erros)
            c["frete_valor"] = E.ler_decimal(self.cot_vars[j]["frete_valor"], f"Frete do fornecedor {j + 1}", erros)
            for k in CAMPOS_DATA:
                try:
                    c[k] = MC.data_iso(c[k]) or ""
                except ValueError:
                    rot = "Data da cotação" if k == "data_cotacao" else "Válida até"
                    erros.append(f"{rot} do fornecedor {j + 1}: use o formato DD/MM/AAAA.")
                    c[k] = ""
            if not c["validade_ate"] and c["data_cotacao"]:
                # derivado do que o fornecedor informou (ex.: "30 dias"), nunca presumido
                c["validade_ate"] = MC.validade_por_prazo(c["data_cotacao"], c["validade_proposta"]) or ""
            cots.append(c)
        sel = None if self.sel.get() == "auto" else int(self.sel.get())
        custos = {"aquisicao_unit": E.ler_decimal(self.cus_vars["aquisicao_unit"], "Valor unitário de aquisição", erros)}
        custos["observacoes"] = self.cus_vars["observacoes"].get()
        preco = {k: E.ler_decimal(self.pre_vars[k], rot, erros) for k, rot in CAMPOS_PRECO}
        return cots, sel, custos, preco

    def recalcular(self):
        it = self.item
        self._atualizar_cartao()
        if not it:
            self.resultado = None
            self.msg.configure(text="Selecione um item na tabela para editar cotações, custos e preço.",
                               fg=E.TEXTO_SUAVE)
            for lb in self.cus_res.values():
                lb.configure(text="—")
            for a, b in self.pre_res.values():
                a.configure(text="")
                b.configure(text="")
            self.lb_menor.configure(text="")
            self.lb_aquis.configure(text="")
            for j, lb in enumerate(self.cab_forn):
                lb.configure(text=f"Fornecedor {j + 1}", fg=E.TEXTO)
            self.simulador.atualizar()
            return
        erros = []
        cots, sel, custos, preco = self._ler_formulario(erros)
        r = calcular_item(entrada(it, cots, sel, custos, preco))
        self.resultado = r
        self._form = (cots, sel, custos, preco)

        # Cotações: destaca a menor e a escolhida
        for j, lb in enumerate(self.cab_forn):
            txt, cor = f"Fornecedor {j + 1}", E.TEXTO
            if r.idx_menor == j:
                txt, cor = txt + "  ★ menor", E.POSITIVO
            if r.idx_usado == j and not r.aquisicao_manual:
                txt += "  ✔ usado"
            lb.configure(text=txt, fg=cor)
        if r.menor_preco is not None:
            nome = cots[r.idx_menor]["fornecedor_nome"] or f"Fornecedor {r.idx_menor + 1}"
            self.lb_menor.configure(text=f"Menor cotação válida: {nome} — {fmt_moeda(r.menor_preco)} (unit.)")
        else:
            self.lb_menor.configure(text="Nenhuma cotação informada. Campos em branco não são considerados zero.")

        # Custos
        self.lb_aquis.configure(text="Valor unitário de aquisição em branco = usa o preço da cotação escolhida." if not r.aquisicao_manual else
                                "Valor unitário de aquisição manual: substitui o preço da cotação escolhida.")
        self.cus_res["unit"].configure(text=fmt_moeda(r.preco_compra_unit))
        self.cus_res["aquis"].configure(text=fmt_moeda(r.compra_total))
        self.cus_res["desp"].configure(text=fmt_moeda(r.despesas) if r.despesas_informadas else "—")
        if r.encargos_pct:
            self.lb_aquis.configure(text=self.lb_aquis.cget("text") + f"   ·   Encargos sobre o faturamento lançados: "
                                                                        f"{fmt_pct(r.encargos_pct)} (somados aos impostos no preço)")
        self.cus_res["op"].configure(text=fmt_moeda(r.custo_total))
        self.cus_res["op_unit"].configure(text=fmt_moeda(r.custo_unit))

        # Precificação
        def par(k, unit, total, cor=None):
            a, b = self.pre_res[k]
            a.configure(text=unit, foreground=cor or E.TEXTO)
            b.configure(text=total, foreground=cor or E.TEXTO)
        par("sugerido", fmt_moeda(r.sugerido_unit), fmt_moeda(r.sugerido_total))
        par("minimo", fmt_moeda(r.minimo_unit), fmt_moeda(r.minimo_total),
            E.NEGATIVO if r.minimo_acima_teto else None)
        par("equilibrio", fmt_moeda(r.equilibrio_unit), fmt_moeda(r.equilibrio_total))
        par("venda", fmt_moeda(r.venda_unit) + (" (manual)" if r.preco_manual else ""), fmt_moeda(r.venda_total),
            E.NEGATIVO if r.acima_teto else None)
        par("impostos", "", fmt_moeda(r.impostos_valor))
        cor_lucro = None if r.lucro is None else (E.POSITIVO if r.lucro > ZERO else E.NEGATIVO)
        par("lucro", "", fmt_moeda(r.lucro), cor_lucro)
        par("margem", "", fmt_pct(r.margem_efetiva), cor_lucro)
        cor_dif = None if r.diferenca_teto_unit is None else (E.POSITIVO if r.diferenca_teto_unit >= 0 else E.NEGATIVO)
        par("dif", fmt_moeda(r.diferenca_teto_unit), fmt_moeda(r.diferenca_teto_total), cor_dif)

        # Mensagens
        linhas = erros + r.erros
        if linhas:
            self.msg.configure(text="✖ " + "  ✖ ".join(linhas), fg=E.NEGATIVO)
        elif r.preco_compra_unit is None:
            self.msg.configure(text="◷ Cotação pendente: informe ao menos um preço de fornecedor "
                                    "(ou o valor unitário de aquisição em Composição de custos).", fg=E.AMARELO)
        elif r.avisos:
            alerta = r.avisos[0].startswith("ATENÇÃO")
            self.msg.configure(text="⚠ " + "  •  ".join(r.avisos[:3]), fg=E.NEGATIVO if alerta else E.AMARELO)
        else:
            self.msg.configure(text="✔ Cálculos completos.", fg=E.POSITIVO)
        if self.alterado:
            self.msg.configure(text=self.msg.cget("text") + "   (alterações não salvas)")
        self.simulador.atualizar()

    def _atualizar_cartao(self):
        it, r = self.item, self.resultado
        if not it:
            for lb in self.card.values():
                lb.configure(text="—", fg=E.TEXTO)
            return
        r = r or calcular(it)
        c = self.card
        c["item"].configure(text=it["numero_item"])
        c["descricao"].configure(text=it["descricao"])
        c["quantidade"].configure(text=f"{fmt_qtd(it['quantidade'])} {it['unidade']}")
        c["teto_unit"].configure(text=fmt_moeda(it["valor_max_unit"]))
        c["teto_total"].configure(text=fmt_moeda(r.teto_total))
        forn = "—"
        if r.aquisicao_manual:
            forn = "Valor de aquisição manual"
        elif r.idx_usado is not None:
            forn = (self.cot_vars[r.idx_usado]["fornecedor_nome"].get().strip()
                    or f"Fornecedor {r.idx_usado + 1}")
        c["fornecedor"].configure(text=forn)
        c["custo"].configure(text=fmt_moeda(r.custo_total))
        c["venda"].configure(text=fmt_moeda(r.venda_unit), fg=E.NEGATIVO if r.acima_teto else E.TEXTO)
        cor = {"OK": E.POSITIVO, "Prejuízo": E.NEGATIVO, "Acima do teto": E.NEGATIVO,
               "Inviável (mín. > teto)": E.NEGATIVO, "Erro nos dados": E.NEGATIVO}.get(r.situacao, E.AMARELO)
        c["status"].configure(text=r.situacao, fg=cor)

    def recalcular_seguro(self):
        """Recalcula sem afetar o estado de 'alterado' (ex.: após mudar padrões)."""
        self.recalcular()

    def contexto_lance(self):
        it, r = self.item, self.resultado
        if not it or r is None:
            return None
        _, _, _, preco = getattr(self, "_form", (None, None, None, it["preco"]))
        return {
            "rotulo": f"{it['numero_item']} — {it['descricao']}",
            "quantidade": it["quantidade"], "teto_unit": it["valor_max_unit"], "custo_total": r.custo_total,
            "ideal_d": r.sugerido_unit, "minimo_d": r.minimo_unit, "equilibrio_d": r.equilibrio_unit,
            "impostos_pct": (None if preco.get("impostos_pct") is None
                             else preco.get("impostos_pct") + (r.encargos_pct or ZERO)),
            "margem_pct": preco.get("margem_pct"),
            "margem_minima_pct": preco.get("margem_minima_pct"),
        }

    def salvar(self) -> bool:
        """Valida e grava cotações, custos e precificação. Retorna True se salvou."""
        if not self.item:
            return True
        erros = []
        cots, sel, custos, preco = self._ler_formulario(erros)
        for c in cots:
            if c["preco_unit"] is not None and not c["fornecedor_nome"].strip():
                erros.append(f"Informe a empresa do fornecedor {c['posicao']} (há preço sem fornecedor).")
        r = calcular_item(entrada(self.item, cots, sel, custos, preco))
        erros += r.erros
        if erros:
            E.erro(self, "Corrija antes de salvar:\n\n• " + "\n• ".join(dict.fromkeys(erros)))
            return False
        if (r.acima_teto or r.minimo_acima_teto) and not E.confirmar(
                self, "Preço acima do teto",
                "O preço de venda ultrapassa o valor máximo do edital para este item.\n\nSalvar mesmo assim?"):
            return False
        salvar_detalhes(self.item["id"], cots, sel, custos, preco, self.referencias_portfolio)
        iid = self.item["id"]
        self.carregar(iid)
        if self.ao_salvar:
            self.ao_salvar(iid)
        return True
