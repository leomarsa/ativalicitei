"""
mapa_lista_ui.py - Tela "Licitações" do Mapa de cotação (navegação em páginas).

Primeiro nível da navegação Licitações › Itens da licitação › Item: um grid com todas as licitações,
progresso das cotações e indicadores financeiros. Duplo clique (ou Enter / "Abrir") abre os itens.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import estilo as E
import licitacoes
import mapa_lista as ML
from calculos import fmt_moeda, fmt_pct

COLUNAS = [("numero", "Número", 92, "w"), ("orgao", "Órgão", 140, "w"), ("objeto", "Objeto", 140, "w"),
           ("abertura", "Abertura", 132, "center"), ("status", "Status", 104, "w"), ("itens", "Itens", 48, "center"),
           ("cotados", "Cotados", 104, "w"), ("edital", "Valor do edital", 110, "e"),
           ("lucro", "Lucro", 100, "e"), ("margem", "Margem", 70, "e"), ("alertas", "Alertas", 58, "center"),
           ("venda", "Venda prevista", 110, "e"), ("municipio", "Município", 120, "w")]
VISOES = {
    "Acompanhamento": ("numero", "orgao", "objeto", "municipio", "abertura", "status",
                       "cotados", "alertas"),
    "Financeiro": ("numero", "orgao", "objeto", "edital", "venda", "lucro", "margem", "itens"),
}


def barra_progresso(feitos: int, total: int, blocos: int = 5) -> str:
    """Barra textual (cabe numa célula do Treeview): ■■■□□□ 3/6."""
    if not total:
        return "—"
    cheios = round(feitos / total * blocos)
    return "■" * cheios + "□" * (blocos - cheios) + f"  {feitos}/{total}"


def texto_prazo(linha: ML.LinhaLicitacao) -> str:
    d = linha.dias_para_abertura()
    if d is None or d < 0:
        return ""
    if d == 0:
        return "hoje"
    return "amanhã" if d == 1 else f"{d} dias"


def texto_abertura(linha: ML.LinhaLicitacao) -> str:
    """Data de abertura com a contagem regressiva: 16/12/2026 · 3 dias."""
    data = licitacoes.data_iso_para_br(linha.abertura) or "—"
    prazo = texto_prazo(linha)
    return f"{data} · {prazo}" if prazo else data


class PaginaLicitacoes(ttk.Frame):
    """Lista de licitações. app = App principal (abre a licitação, edita, exclui, Radar)."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.linhas: list = []
        self.filtro_ids = None
        self._ordem = (None, False)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        topo = ttk.Frame(self)
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(0, weight=1)
        tk.Label(topo, text="Carteira de licitações", font=(E.FONTE, 17, "bold"), bg=E.FUNDO, fg=E.TEXTO).grid(
            row=0, column=0, sticky="w")
        tk.Label(topo, text="Acompanhe prazos, cotações e valores da sua carteira.",
                 font=E.F_PEQUENA, bg=E.FUNDO, fg=E.TEXTO_SUAVE).grid(row=1, column=0, sticky="w")
        ttk.Button(topo, text="＋ Buscar e copiar do Radar", style="Accent.TButton",
                   command=lambda: app.abrir_radar(copia=True)).grid(row=0, column=1, rowspan=2, sticky="e")

        cards = ttk.Frame(self)
        cards.grid(row=1, column=0, sticky="ew", pady=(8, 6))
        self.cards = {}
        for i, (k, titulo) in enumerate((("licitacoes", "Licitações na lista"), ("cotados", "Itens cotados"),
                                         ("edital", "Valor dos editais"), ("abertas_7d", "Abertura em até 7 dias"))):
            cards.columnconfigure(i, weight=1, uniform="c")
            f = tk.Frame(cards, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
            f.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0 if i == 3 else 4))
            tk.Label(f, text=titulo, font=E.F_PEQUENA, bg=E.BRANCO, fg=E.TEXTO_SUAVE).pack(anchor="w", padx=10,
                                                                                            pady=(5, 0))
            v = tk.Label(f, text="—", font=(E.FONTE, 14, "bold"), bg=E.BRANCO, fg=E.TEXTO)
            v.pack(anchor="w", padx=10, pady=(0, 5))
            self.cards[k] = v

        barra = tk.Frame(self, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        barra.grid(row=2, column=0, sticky="ew")
        filtros = ttk.Frame(barra, style="Branco.TFrame", padding=(8, 6))
        filtros.pack(fill="x")
        ttk.Label(filtros, text="Buscar").pack(side="left", padx=(0, 5))
        self.var_busca = tk.StringVar()
        ent = ttk.Entry(filtros, textvariable=self.var_busca, width=29)
        ent.pack(side="left", padx=(0, 12))
        self._placeholder(ent, "Número, órgão, objeto ou cidade")
        ttk.Label(filtros, text="Situação").pack(side="left", padx=(0, 5))
        self.var_status = tk.StringVar(value=ML.FILTRO_ANDAMENTO)
        cb = ttk.Combobox(filtros, textvariable=self.var_status, values=ML.FILTROS_STATUS, state="readonly", width=20)
        cb.pack(side="left", padx=(0, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: self.recarregar())
        ttk.Label(filtros, text="Exibição").pack(side="left", padx=(0, 5))
        self.var_visao = tk.StringVar(value="Acompanhamento")
        visao = ttk.Combobox(filtros, textvariable=self.var_visao, values=tuple(VISOES), state="readonly", width=17)
        visao.pack(side="left")
        visao.bind("<<ComboboxSelected>>", self._mudar_visao)
        self.lb_filtro = tk.Label(barra, text="", bg=E.BRANCO, fg=E.VERDE_PETROLEO,
                                 font=E.F_NEGRITO, cursor="hand2")
        self.lb_filtro.bind("<Button-1>", lambda e: self.limpar_filtro_ids())
        self.var_busca.trace_add("write", lambda *a: None if self._sem_trace else self.recarregar())

        caixa = tk.Frame(self, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        caixa.grid(row=3, column=0, sticky="nsew")
        caixa.rowconfigure(0, weight=1)
        caixa.columnconfigure(0, weight=1)
        quadro, self.tv = E.tabela_com_rolagem(caixa, COLUNAS, alturas=12, selectmode="browse")
        quadro.grid(row=0, column=0, sticky="nsew")
        self.tv.column("objeto", stretch=True)
        self.tv.configure(displaycolumns=VISOES[self.var_visao.get()])
        for chave, titulo, _, _ in COLUNAS:
            self.tv.heading(chave, text=titulo, command=lambda c=chave: self.ordenar(c))
        self.tv.tag_configure("encerrada", foreground=E.TEXTO_SUAVE)
        self.tv.tag_configure("urgente", foreground="#9A3412")
        self.tv.tag_configure("ativa", background="#E3F1F1")
        self.tv.bind("<Double-1>", lambda e: self.abrir() if self.tv.identify_row(e.y) else None)
        self.tv.bind("<Return>", lambda e: self.abrir())
        self.tv.bind("<Delete>", lambda e: self.excluir())
        self.tv.bind("<Button-3>", self._menu_contexto)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Abrir itens", command=self.abrir)
        self.menu.add_command(label="Editar licitação…", command=self.editar)
        self.menu.add_separator()
        self.menu.add_command(label="Excluir licitação…", command=self.excluir)

        rodape = ttk.Frame(self, padding=(0, 5))
        rodape.grid(row=4, column=0, sticky="ew")
        rodape.columnconfigure(0, weight=1)
        ttk.Button(rodape, text="Abrir itens", style="Accent.TButton", command=self.abrir).grid(
            row=0, column=3, padx=(6, 0), sticky="e")
        ttk.Button(rodape, text="Editar licitação", command=self.editar).grid(row=0, column=2, sticky="e")
        acoes = ttk.Menubutton(rodape, text="Mais ações")
        menu_acoes = tk.Menu(acoes, tearoff=0)
        menu_acoes.add_command(label="Excluir licitação…", command=self.excluir)
        acoes.configure(menu=menu_acoes)
        acoes.grid(row=0, column=1, padx=6, sticky="e")
        self.lb_rodape = tk.Label(rodape, text="", font=E.F_PEQUENA, bg=E.FUNDO, fg=E.TEXTO_SUAVE, anchor="w")
        self.lb_rodape.grid(row=0, column=0, sticky="ew")
        self.lb_rodape.bind("<Configure>", lambda e: self.lb_rodape.configure(wraplength=max(100, e.width - 6)))

    def _mudar_visao(self, _=None):
        colunas = VISOES[self.var_visao.get()]
        self.tv.configure(displaycolumns=colunas)
        self.tv.xview_moveto(0)
        if self._ordem[0] and self._ordem[0] not in colunas:
            self._ordem = (None, False)
            for chave, titulo, _, _ in COLUNAS:
                self.tv.heading(chave, text=titulo)
            self.recarregar()


    # ---------------------------------------------------------------- busca
    _sem_trace = False

    def _placeholder(self, entry, texto):
        self._texto_vazio = texto

        def definir(v, cor):
            self._sem_trace = True
            self.var_busca.set(v)
            self._sem_trace = False
            entry.configure(foreground=cor)

        entry.bind("<FocusIn>", lambda e: definir("", E.TEXTO) if entry.cget("foreground") == E.TEXTO_SUAVE else None)
        entry.bind("<FocusOut>", lambda e: definir(texto, E.TEXTO_SUAVE) if not self.var_busca.get() else None)
        definir(texto, E.TEXTO_SUAVE)

    def busca(self) -> str:
        b = self.var_busca.get()
        return "" if b == self._texto_vazio else b

    # ---------------------------------------------------------------- dados
    def filtrar_ids(self, ids, titulo: str):
        """Atalhos do Dashboard: mostra só as licitações indicadas (clique no aviso para limpar)."""
        self.filtro_ids = list(ids)
        self.var_status.set(ML.FILTRO_TODAS)
        self.lb_filtro.pack(anchor="w", padx=8, pady=(0, 5))
        self.lb_filtro.configure(text=f"Filtro: {titulo}  ✕")
        self.recarregar()

    def limpar_filtro_ids(self):
        self.filtro_ids = None
        self.lb_filtro.pack_forget()
        self.var_status.set(ML.FILTRO_ANDAMENTO)
        self.recarregar()

    def recarregar(self, selecionar=None):
        sel = selecionar or (int(self.tv.selection()[0]) if self.tv.selection() else self.app.lic_id)
        self.linhas = ML.listar(self.busca(), self.var_status.get(), self.filtro_ids)
        col, rev = self._ordem
        if col:
            self.linhas.sort(key=lambda x, c=col: self._chave(x, c), reverse=rev)
        self.tv.delete(*self.tv.get_children())
        for n, x in enumerate(self.linhas):
            d = x.dias_para_abertura()
            tags = ["par" if n % 2 == 0 else "impar"]
            if x.encerrada:
                tags.append("encerrada")
            elif d is not None and 0 <= d <= 3:
                tags.append("urgente")
            if x.id == self.app.lic_id:
                tags.append("ativa")
            moeda = lambda v: fmt_moeda(v).replace("R$ ", "") if v is not None else "—"  # noqa: E731
            self.tv.insert("", "end", iid=str(x.id), tags=tags, values=(
                x.numero, x.orgao, x.objeto, texto_abertura(x), x.status, x.total_itens,
                barra_progresso(x.itens_cotados, x.total_itens), moeda(x.valor_edital), moeda(x.lucro_total),
                fmt_pct(x.margem).replace(" %", "%") if x.margem is not None else "—",
                f"⚠ {x.alertas}" if x.alertas else "", moeda(x.venda_total), x.municipio))
        if sel and self.tv.exists(str(sel)):
            self.tv.selection_set(str(sel))
            self.tv.see(str(sel))
        elif self.tv.get_children():
            self.tv.selection_set(self.tv.get_children()[0])
        t = ML.totais(self.linhas)
        self.cards["licitacoes"].configure(text=str(t["licitacoes"]))
        self.cards["cotados"].configure(text=f"{t['cotados']} de {t['itens']}")
        self.cards["edital"].configure(text=fmt_moeda(t["edital"]) if self.linhas else "—")
        self.cards["abertas_7d"].configure(text=str(t["abertas_7d"]),
                                           fg="#9A3412" if t["abertas_7d"] else E.TEXTO)
        self.lb_rodape.configure(text=(f"{len(self.linhas)} licitação(ões)  ·  Enter ou duplo clique abre os itens  ·  "
                                       "clique no título da coluna para ordenar") if self.linhas else
                                 "Nenhuma licitação neste filtro. Use “Buscar e copiar do Radar” para buscar e copiar.")

    @staticmethod
    def _chave(x, col):
        v = {"numero": x.numero, "orgao": x.orgao.lower(), "objeto": x.objeto.lower(), "municipio": x.municipio,
             "abertura": x.abertura or "9999", "status": x.status,
             "itens": x.total_itens, "cotados": x.progresso, "edital": x.valor_edital, "venda": x.venda_total,
             "lucro": x.lucro_total, "margem": x.margem, "alertas": x.alertas}[col]
        return (v is None, v if v is not None else 0)

    def ordenar(self, col):
        atual, rev = self._ordem
        self._ordem = (col, not rev if atual == col else False)
        for chave, titulo, _, _ in COLUNAS:
            seta = (" ▼" if self._ordem[1] else " ▲") if chave == col else ""
            self.tv.heading(chave, text=titulo + seta)
        self.recarregar()

    # ---------------------------------------------------------------- ações
    def selecionada(self, avisar=True):
        sel = self.tv.selection()
        if not sel:
            if avisar:
                E.erro(self.app, "Selecione uma licitação na lista.", "Licitações")
            return None
        return int(sel[0])

    def _menu_contexto(self, ev):
        iid = self.tv.identify_row(ev.y)
        if iid:
            self.tv.selection_set(iid)
            self.menu.tk_popup(ev.x_root, ev.y_root)

    def abrir(self):
        lid = self.selecionada()
        if lid:
            self.app.abrir_licitacao(lid)

    def editar(self):
        lid = self.selecionada()
        if lid:
            licitacoes.DialogoLicitacao(self.app, lid, ao_salvar=lambda _l: self.app.licitacoes_alteradas())

    def excluir(self):
        lid = self.selecionada()
        if lid:
            self.app.excluir_licitacao(lid)
