"""
licitacoes.py - Cadastro de licitações (dados + janelas).
"""

import tkinter as tk
from datetime import datetime
from tkinter import ttk

import database
import estilo as E
from calculos import de_db, fmt_moeda, para_campo, para_db

STATUS = ("Em análise", "Em cotação", "Análise de viabilidade", "Aguardando disputa", "Proposta enviada",
          "Em disputa", "Ganha", "Adjudicada", "Homologada", "Contratada", "Perdida", "Desistência",
          "Cancelada", "Arquivada")
# v2.4: os oito status originais continuam válidos; os novos são opcionais (etapas do Dashboard).


# --------------------------------------------------------------------------
# Dados
# --------------------------------------------------------------------------

def _converter(row):
    d = dict(row)
    d["valor_maximo_global"] = de_db(d.get("valor_maximo_global"))
    return d


def listar():
    sql = ("SELECT l.*, (SELECT COUNT(*) FROM itens i WHERE i.licitacao_id = l.id) AS qtd_itens "
           "FROM licitacoes l ORDER BY l.data_abertura IS NULL, l.data_abertura DESC, l.id DESC")
    return [_converter(r) for r in database.conexao().execute(sql)]


def obter(lid):
    r = database.conexao().execute("SELECT * FROM licitacoes WHERE id = ?", (lid,)).fetchone()
    return _converter(r) if r else None


def rotulo(lic) -> str:
    texto = f"Licitação {lic['numero']}"
    if lic.get("objeto"):
        obj = lic["objeto"]
        texto += " — " + (obj[:48] + "…" if len(obj) > 48 else obj)
    return texto


def data_br_para_iso(texto: str):
    texto = (texto or "").strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError("Data de abertura inválida. Use o formato DD/MM/AAAA.")


def data_iso_para_br(iso) -> str:
    if not iso:
        return ""
    try:
        return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return iso


def salvar(dados: dict, lid=None) -> int:
    con = database.conexao()
    valores = (dados["numero"].strip(), dados.get("orgao", "").strip(), dados.get("objeto", "").strip(),
               dados.get("municipio", "").strip(), dados.get("data_abertura"), dados.get("status") or STATUS[0],
               para_db(dados.get("valor_maximo_global")), dados.get("observacoes", "").strip())
    with con:
        if lid:
            con.execute(
                "UPDATE licitacoes SET numero=?, orgao=?, objeto=?, municipio=?, data_abertura=?, status=?, "
                "valor_maximo_global=?, observacoes=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                valores + (lid,))
            return lid
        return con.execute(
            "INSERT INTO licitacoes (numero, orgao, objeto, municipio, data_abertura, status, "
            "valor_maximo_global, observacoes) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", valores).lastrowid


MODALIDADES = ("Pregão eletrônico", "Pregão presencial", "Concorrência", "Dispensa eletrônica", "Inexigibilidade",
               "Credenciamento", "Adesão a ata (carona)", "Outra")
SIM_NAO = {"": "Não informado", "sim": "Sim", "nao": "Não"}
CAMPOS_PRAZO = (("prazo_entrega_dias", "Prazo de entrega/execução (dias)"),
                ("prazo_recebimento_dias", "Prazo de recebimento do órgão (dias)"),
                ("vigencia_meses", "Vigência do contrato (meses)"))
CAMPOS_TEXTO_EDITAL = (("exigencias_tecnicas", "Exigências técnicas"), ("garantias_exigidas", "Garantias exigidas"),
                       ("manutencao_suporte", "Manutenção e suporte"), ("penalidades", "Penalidades"),
                       ("habilitacao", "Exigências de habilitação"))
CAMPOS_EDITAL = (("modalidade", "condicao_pagamento_orgao", "equipe_presencial", "terceirizacao_permitida")
                 + tuple(k for k, _ in CAMPOS_PRAZO) + tuple(k for k, _ in CAMPOS_TEXTO_EDITAL))


def edital(lic: dict) -> dict:
    """Dados do edital ('' / None = não informado; nada é presumido)."""
    d = {k: (lic.get(k) if lic else None) for k in CAMPOS_EDITAL}
    for k in CAMPOS_EDITAL:
        if k not in dict(CAMPOS_PRAZO):
            d[k] = (d[k] or "").strip()
    for k, _ in CAMPOS_PRAZO:
        try:
            d[k] = None if d[k] in (None, "") else int(d[k])
        except (TypeError, ValueError):
            d[k] = None
    return d


def salvar_edital(lid, d: dict):
    vals = []
    for k in CAMPOS_EDITAL:
        v = d.get(k)
        if k in dict(CAMPOS_PRAZO):
            vals.append(None if v is None or str(v).strip() == "" else str(int(v)))
        else:
            vals.append((v or "").strip())
    con = database.conexao()
    with con:
        con.execute(f"UPDATE licitacoes SET {', '.join(k + '=?' for k in CAMPOS_EDITAL)} WHERE id = ?",
                    vals + [lid])
    database.marcar_analises_desatualizadas(lid)


def excluir(lid):
    con = database.conexao()
    with con:  # itens, cotações, custos e precificação são removidos em cascata
        con.execute("DELETE FROM licitacoes WHERE id = ?", (lid,))


# --------------------------------------------------------------------------
# Formulário de licitação
# --------------------------------------------------------------------------

class DialogoLicitacao(E.Dialogo):
    def __init__(self, master, lid=None, ao_salvar=None):
        if not lid:
            raise ValueError("A inclusão de licitações é exclusiva do Radar Licitei.")
        super().__init__(master, "Editar licitação", 820, 820)
        self.lid, self.ao_salvar = lid, ao_salvar
        self.v = {k: tk.StringVar() for k in ("numero", "orgao", "objeto", "municipio", "data_abertura",
                                               "status", "valor_maximo_global")}
        self.v["status"].set(STATUS[0])

        bt = ttk.Frame(self, padding=(18, 8, 18, 14))
        bt.pack(side="bottom", fill="x")
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right", padx=4)
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right", padx=4)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        q = E.QuadroRolavel(self.nb)
        self.nb.add(q, text="  Dados gerais  ")
        corpo = q.interior
        self._aba_edital(obter(lid) if lid else None)
        corpo.columnconfigure(1, weight=1)
        ttk.Label(corpo, text=self.title(), style="Titulo.TLabel").grid(row=0, column=0, columnspan=2,
                                                                         sticky="w", pady=(0, 10))
        E.campo(corpo, 1, 0, "Número da licitação *", self.v["numero"], 20)
        E.campo(corpo, 2, 0, "Órgão contratante", self.v["orgao"], 50)
        E.campo(corpo, 3, 0, "Objeto", self.v["objeto"], 50)
        E.campo(corpo, 4, 0, "Município", self.v["municipio"], 30)
        E.campo(corpo, 5, 0, "Data de abertura (DD/MM/AAAA)", self.v["data_abertura"], 14)
        ttk.Label(corpo, text="Status").grid(row=6, column=0, sticky="w", pady=4)
        ttk.Combobox(corpo, textvariable=self.v["status"], values=STATUS, state="readonly", width=22).grid(
            row=6, column=1, sticky="w", pady=4)
        E.campo(corpo, 7, 0, "Valor máximo global (R$)", self.v["valor_maximo_global"], 20)
        ttk.Label(corpo, text="Se vazio, o valor do edital é a soma dos tetos dos itens.",
                  style="Suave.TLabel").grid(row=8, column=1, sticky="w")
        ttk.Label(corpo, text="Observações").grid(row=9, column=0, sticky="nw", pady=4)
        self.obs = tk.Text(corpo, height=5, width=50, font=E.F_NORMAL, relief="solid", bd=1,
                           highlightthickness=0, wrap="word")
        self.obs.grid(row=9, column=1, sticky="nsew", pady=4)
        corpo.rowconfigure(9, weight=1)
        import logistica
        le = ttk.LabelFrame(corpo, text="Local de entrega / execução (logística)", padding=8)
        le.grid(row=10, column=0, columnspan=2, sticky="we", pady=(8, 0))
        self.end = logistica.FormLicitacaoEndereco(le, obter(lid) if lid else None)
        self.end.pack(fill="x")
        self.end.v["municipio"].trace_add("write", lambda *a: self._sinc_mun(self.end.v["municipio"], self.v["municipio"]))
        self.v["municipio"].trace_add("write", lambda *a: self._sinc_mun(self.v["municipio"], self.end.v["municipio"]))

        self.bind("<Return>", lambda e: self.salvar() if not isinstance(e.widget, tk.Text) else None)

        if lid:
            lic = obter(lid)
            for k in ("numero", "orgao", "objeto", "municipio", "status"):
                self.v[k].set(lic.get(k) or "")
            self.v["data_abertura"].set(data_iso_para_br(lic.get("data_abertura")))
            self.v["valor_maximo_global"].set(para_campo(lic.get("valor_maximo_global")))
            self.obs.insert("1.0", lic.get("observacoes") or "")
        self.mostrar()

    def _aba_edital(self, lic):
        q = E.QuadroRolavel(self.nb)
        self.nb.add(q, text="  Edital: prazos e exigências  ")
        f = q.interior
        f.columnconfigure(1, weight=1)
        ed = edital(lic)
        self.ev = {k: tk.StringVar(value="" if ed[k] is None else str(ed[k]))
                   for k in ("modalidade", "condicao_pagamento_orgao") + tuple(k for k, _ in CAMPOS_PRAZO)}
        for k in ("equipe_presencial", "terceirizacao_permitida"):
            self.ev[k] = tk.StringVar(value=SIM_NAO.get(ed[k], "Não informado"))
        ttk.Label(f, text="Modalidade").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(f, textvariable=self.ev["modalidade"], values=MODALIDADES, width=30).grid(
            row=0, column=1, sticky="w", pady=4)
        for i, (k, rot) in enumerate(CAMPOS_PRAZO, start=1):
            E.campo(f, i, 0, rot, self.ev[k], 8, sticky="w")
        E.campo(f, 4, 0, "Condição de pagamento do órgão", self.ev["condicao_pagamento_orgao"], 50, sticky="we")
        for i, (k, rot) in enumerate((("equipe_presencial", "Exige equipe presencial?"),
                                      ("terceirizacao_permitida", "Permite terceirização/subcontratação?")), start=5):
            ttk.Label(f, text=rot).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Combobox(f, textvariable=self.ev[k], values=list(SIM_NAO.values()), state="readonly",
                         width=16).grid(row=i, column=1, sticky="w", pady=4)
        self.et = {}
        for i, (k, rot) in enumerate(CAMPOS_TEXTO_EDITAL, start=7):
            ttk.Label(f, text=rot).grid(row=i, column=0, sticky="nw", pady=4)
            t = tk.Text(f, height=3, width=50, font=E.F_NORMAL, relief="solid", bd=1, highlightthickness=0,
                        wrap="word")
            t.grid(row=i, column=1, sticky="we", pady=4)
            t.insert("1.0", ed[k])
            self.et[k] = t
        ttk.Label(f, style="Suave.TLabel", wraplength=720, justify="left", text=(
            "Campos em branco significam NÃO INFORMADO: o relatório os lista como dados pendentes e nada é "
            "presumido. O prazo de recebimento é usado na análise de capital de giro.")).grid(
            row=12, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def _dados_edital(self, erros) -> dict:
        d = {"modalidade": self.ev["modalidade"].get(), "condicao_pagamento_orgao": self.ev["condicao_pagamento_orgao"].get()}
        inv = {v: k for k, v in SIM_NAO.items()}
        for k in ("equipe_presencial", "terceirizacao_permitida"):
            d[k] = inv.get(self.ev[k].get(), "")
        for k, rot in CAMPOS_PRAZO:
            txt = self.ev[k].get().strip()
            if not txt:
                d[k] = None
                continue
            try:
                d[k] = int(txt)
                if d[k] < 0:
                    raise ValueError
            except ValueError:
                erros.append(f"{rot}: informe um número inteiro maior ou igual a zero.")
                d[k] = None
        for k, _ in CAMPOS_TEXTO_EDITAL:
            d[k] = self.et[k].get("1.0", "end").strip()
        return d

    def _sinc_mun(self, de, para):
        if para.get() != de.get():
            para.set(de.get())

    def salvar(self):
        erros = []
        end = self.end.dados(erros)
        if not self.v["numero"].get().strip():
            erros.append("Informe o número da licitação.")
        try:
            data = data_br_para_iso(self.v["data_abertura"].get())
        except ValueError as exc:
            erros.append(str(exc))
            data = None
        valor = E.ler_decimal(self.v["valor_maximo_global"], "Valor máximo global", erros)
        ed = self._dados_edital(erros)
        if valor is not None and valor < 0:
            erros.append("O valor máximo global não pode ser negativo.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        dados = {k: v.get() for k, v in self.v.items()}
        dados.update(data_abertura=data, valor_maximo_global=valor,
                     observacoes=self.obs.get("1.0", "end").strip())
        lid = salvar(dados, self.lid)
        salvar_edital(lid, ed)
        import logistica
        end["municipio"] = dados["municipio"]
        logistica.salvar_endereco_licitacao(lid, end)
        if self.lid:
            logistica.ressincronizar_licitacao(lid)
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar(lid)


# --------------------------------------------------------------------------
# Lista de licitações
# --------------------------------------------------------------------------

class JanelaLicitacoes(E.Dialogo):
    """Consulta das licitações cadastradas, com resumo financeiro de cada uma."""

    def __init__(self, master, ao_alterar=None, ao_abrir=None, resumo_func=None, filtro_ids=None, filtro_titulo=""):
        super().__init__(master, "Licitações" + (f" — {filtro_titulo}" if filtro_titulo else ""), 1150, 560)
        self.ao_alterar, self.ao_abrir, self.resumo_func = ao_alterar, ao_abrir, resumo_func
        self.filtro_ids = set(filtro_ids) if filtro_ids is not None else None  # atalhos do Dashboard
        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.rowconfigure(1, weight=1)
        corpo.columnconfigure(0, weight=1)
        ttk.Label(corpo, text=f"Licitações — {filtro_titulo}" if filtro_titulo else "Licitações cadastradas",
                  style="Titulo.TLabel").grid(row=0, column=0, sticky="w")

        cols = [("numero", "Número", 110, "w"), ("orgao", "Órgão", 220, "w"), ("municipio", "Município", 120, "w"),
                ("abertura", "Abertura", 90, "center"), ("status", "Status", 120, "w"),
                ("itens", "Itens", 55, "center"), ("edital", "Valor do edital", 130, "e"),
                ("custo", "Custo total", 120, "e"), ("venda", "Venda prevista", 120, "e"),
                ("lucro", "Lucro estimado", 120, "e")]
        quadro, self.tv = E.tabela_com_rolagem(corpo, cols)
        quadro.grid(row=1, column=0, sticky="nsew", pady=8)
        self.tv.bind("<Double-1>", lambda e: self.abrir())

        bt = ttk.Frame(corpo)
        bt.grid(row=2, column=0, sticky="ew")
        ttk.Button(bt, text="Buscar e copiar", style="Accent.TButton", command=self.nova).pack(side="left")
        ttk.Button(bt, text="Editar", command=self.editar).pack(side="left", padx=6)
        ttk.Button(bt, text="Excluir", style="Perigo.TButton", command=self.excluir).pack(side="left")
        ttk.Button(bt, text="Abrir no mapa de cotação", command=self.abrir).pack(side="right")
        self.recarregar()
        self.mostrar()

    def _selecionado(self):
        sel = self.tv.selection()
        if not sel:
            E.erro(self, "Selecione uma licitação na lista.")
            return None
        return int(sel[0])

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        lista = [lic for lic in listar() if self.filtro_ids is None or lic["id"] in self.filtro_ids]
        for n, lic in enumerate(lista):
            s = self.resumo_func(lic["id"]) if self.resumo_func else None
            self.tv.insert("", "end", iid=str(lic["id"]), tags=("par" if n % 2 == 0 else "impar",), values=(
                lic["numero"], lic["orgao"], lic["municipio"], data_iso_para_br(lic["data_abertura"]),
                lic["status"], lic["qtd_itens"],
                fmt_moeda(s.valor_edital) if s else "",
                fmt_moeda(s.custo_total) if s and s.itens_cotados else "—",
                fmt_moeda(s.venda_total) if s and s.itens_precificados else "—",
                fmt_moeda(s.lucro_total) if s and s.itens_precificados else "—"))

    def _alterado(self, lid=None):
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar(lid)

    def nova(self):
        """A inclusão de licitações sempre começa no Radar."""
        app = self.master
        if hasattr(app, "abrir_radar"):
            self.destroy()
            app.abrir_radar(copia=True)
        else:
            E.info(self, "Use o Radar Licitei para buscar e copiar uma licitação.")

    def editar(self):
        lid = self._selecionado()
        if lid:
            DialogoLicitacao(self, lid, ao_salvar=self._alterado)

    def excluir(self):
        lid = self._selecionado()
        if not lid:
            return
        lic = obter(lid)
        n = self.tv.set(str(lid), "itens")
        if E.confirmar(self, "Excluir licitação",
                       f"Excluir a licitação {lic['numero']} e todos os seus {n} itens, cotações e custos?\n\n"
                       "Esta operação não pode ser desfeita (faça um backup antes, se necessário)."):
            excluir(lid)
            self._alterado(None)

    def abrir(self):
        lid = self._selecionado()
        if lid and self.ao_abrir:
            self.ao_abrir(lid)
            self.destroy()
