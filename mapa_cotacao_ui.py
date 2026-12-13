"""
mapa_cotacao_ui.py - Componentes de interface do Mapa de cotação (v3.0):
edição direta de fornecedor/preço na tabela, dica com a descrição completa, preços de referência
e pedido de cotação aos fornecedores.
"""

import json
import os
import tkinter as tk
import webbrowser
from datetime import date, timedelta
from tkinter import ttk

import database
import estilo as E
import mapa_cotacao as MC
from calculos import de_db, fmt_moeda, fmt_numero, fmt_qtd, parse_decimal

#: colunas editáveis direto na tabela, na ordem do Tab
EDITAVEIS = ("f1", "c1", "f2", "c2", "f3", "c3")


# ==========================================================================
# Dica (tooltip) da tabela
# ==========================================================================

class DicaTabela:
    """Mostra um texto ao parar o mouse sobre uma célula (descrição completa, detalhes da cotação)."""

    def __init__(self, tv: ttk.Treeview, texto_de):
        self.tv, self.texto_de = tv, texto_de
        self.janela = None
        self._alvo = None
        self._agendado = None
        tv.bind("<Motion>", self._mover, add="+")
        tv.bind("<Leave>", lambda e: self.fechar(), add="+")
        tv.bind("<ButtonPress>", lambda e: self.fechar(), add="+")

    def _mover(self, ev):
        alvo = (self.tv.identify_row(ev.y), self.tv.identify_column(ev.x))
        if alvo == self._alvo:
            return
        self.fechar()
        self._alvo = alvo
        if alvo[0]:
            self._agendado = self.tv.after(450, lambda: self._mostrar(ev.x_root, ev.y_root))

    def _mostrar(self, x, y):
        self._agendado = None
        iid, col = self._alvo or ("", "")
        try:
            texto = self.texto_de(iid, col)
        except tk.TclError:
            texto = ""
        if not texto:
            return
        t = self.janela = tk.Toplevel(self.tv)
        t.wm_overrideredirect(True)
        try:
            t.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(t, text=texto, justify="left", bg="#FFFFF0", fg=E.TEXTO, font=E.F_PEQUENA, relief="solid", bd=1,
                 wraplength=520, padx=8, pady=6).pack()
        t.geometry(f"+{x + 14}+{y + 16}")

    def fechar(self):
        if self._agendado:
            try:
                self.tv.after_cancel(self._agendado)
            except tk.TclError:
                pass
            self._agendado = None
        if self.janela is not None:
            try:
                self.janela.destroy()
            except tk.TclError:
                pass
            self.janela = None
        self._alvo = None


# ==========================================================================
# Edição direta na tabela
# ==========================================================================

class EditorCelula:
    """Campo sobreposto à célula (Fornecedor N = lista com sugestões; Cotação N = preço).
    Tab/Shift+Tab gravam e avançam; Enter grava; Esc cancela. Salvar(iid, coluna, texto) devolve
    a próxima ação: True = gravou, False = manter o campo aberto (erro), "fornecedor" = ir ao fornecedor."""

    def __init__(self, tv: ttk.Treeview, valor_de, opcoes_de, salvar, ao_fechar=None, colunas=EDITAVEIS):
        self.tv, self.valor_de, self.opcoes_de, self.salvar = tv, valor_de, opcoes_de, salvar
        self.ao_fechar = ao_fechar
        self.colunas = colunas
        self.widget = None
        self.iid = self.col = None
        self.var = tk.StringVar()
        self._gravando = False

    @property
    def ativo(self) -> bool:
        return self.widget is not None

    def colunas_visiveis(self) -> list:
        disp = self.tv["displaycolumns"]
        if disp in ("#all", ("#all",)):
            disp = self.tv["columns"]
        return [c for c in disp if c in self.colunas]

    def coluna_em(self, x) -> str:
        return self.nome_coluna(self.tv.identify_column(x))

    def nome_coluna(self, c) -> str:
        """'#3' (posição exibida) -> nome da coluna."""
        if not c or not c.startswith("#") or not c[1:].isdigit():
            return ""
        idx = int(c[1:]) - 1
        disp = self.tv["displaycolumns"]
        if disp in ("#all", ("#all",)):
            disp = self.tv["columns"]
        return disp[idx] if 0 <= idx < len(disp) else ""

    def abrir(self, iid, col, _tentativa=0) -> bool:
        self.cancelar()
        if not iid or col not in self.colunas or not self.tv.exists(iid):
            return False
        self.tv.see(iid)
        self._mostrar_coluna(col)
        self.tv.update_idletasks()
        caixa = self.tv.bbox(iid, col)
        if not caixa:
            # a tabela ainda está sendo redesenhada (rolagem/recarga): tenta de novo em seguida
            if _tentativa < 5:
                self.iid, self.col = iid, col
                self.tv.after(40, lambda: self.abrir(iid, col, _tentativa + 1))
                return True
            return False
        x, y, w, h = caixa
        self.iid, self.col = iid, col
        self.var.set(self.valor_de(iid, col))
        if col.startswith("f"):
            w_ = ttk.Combobox(self.tv, textvariable=self.var, values=self.opcoes_de(iid), font=E.F_NORMAL)
        else:
            w_ = ttk.Entry(self.tv, textvariable=self.var, justify="right", font=E.F_NORMAL)
        w_.place(x=x, y=y, width=max(w, 110 if col.startswith("f") else 90), height=h)
        self.widget = w_
        w_.focus_set()
        try:
            w_.select_range(0, "end")
            w_.icursor("end")
        except tk.TclError:
            pass
        w_.bind("<Tab>", lambda e: self._avancar(1))
        w_.bind("<Shift-Tab>", lambda e: self._avancar(-1))
        w_.bind("<ISO_Left_Tab>", lambda e: self._avancar(-1))
        w_.bind("<Return>", lambda e: self._confirmar())
        w_.bind("<KP_Enter>", lambda e: self._confirmar())
        w_.bind("<Escape>", lambda e: (self.cancelar(), "break")[1])
        w_.bind("<FocusOut>", self._perdeu_foco)
        return True

    def _mostrar_coluna(self, col):
        """Rola na horizontal até a coluna ficar visível."""
        disp = self.colunas_ordem()
        if col not in disp:
            return
        larguras = [int(self.tv.column(c, "width")) for c in disp]
        inicio = sum(larguras[:disp.index(col)])
        total = sum(larguras) or 1
        vis0, vis1 = self.tv.xview()
        if not (vis0 * total <= inicio <= vis1 * total - larguras[disp.index(col)]):
            self.tv.xview_moveto(max(0.0, (inicio - 40) / total))

    def colunas_ordem(self) -> list:
        disp = self.tv["displaycolumns"]
        if disp in ("#all", ("#all",)):
            disp = self.tv["columns"]
        return list(disp)

    def _perdeu_foco(self, _=None):
        if self._gravando or self.widget is None:
            return
        # a lista suspensa do Combobox também tira o foco: só grava se o foco saiu de vez
        foco = self.tv.focus_get()
        if foco is not None and str(foco).startswith(str(self.widget)):
            return
        self.tv.after(120, self._gravar_se_fora)

    def _gravar_se_fora(self):
        if self.widget is None or self._gravando:
            return
        foco = self.tv.focus_get()
        if foco is not None and (foco == self.widget or str(foco).startswith(str(self.widget))
                                 or "popdown" in str(foco)):
            return
        self._gravar()

    def _gravar(self):
        if self.widget is None:
            return True
        self._gravando = True
        iid, col, texto = self.iid, self.col, self.var.get()
        try:
            res = self.salvar(iid, col, texto)
        finally:
            self._gravando = False
        if res is False:
            if self.widget is not None:
                self.widget.focus_set()
            return False
        self.fechar()
        if res == "fornecedor":
            self.tv.after(10, lambda: self.abrir(iid, "f" + col[1:]))
            return False
        return True

    def _proxima(self, iid, col, passo):
        cols = self.colunas_visiveis()
        linhas = list(self.tv.get_children())
        if not cols or iid not in linhas:
            return None, None
        i = cols.index(col) + passo if col in cols else 0
        r = linhas.index(iid)
        if i >= len(cols):
            i, r = 0, r + 1
        elif i < 0:
            i, r = len(cols) - 1, r - 1
        if not 0 <= r < len(linhas):
            return None, None
        return linhas[r], cols[i]

    def _avancar(self, passo):
        iid, col = self.iid, self.col
        destino = self._proxima(iid, col, passo)
        if self._gravar() and destino[0]:
            self.tv.after(10, lambda: self.abrir(*destino))
        return "break"

    def _confirmar(self):
        self._gravar()
        return "break"

    def cancelar(self):
        self.fechar()

    def fechar(self):
        w, self.widget = self.widget, None
        if w is not None:
            try:
                w.destroy()
            except tk.TclError:
                pass
            try:
                self.tv.focus_set()
            except tk.TclError:
                pass
            if self.ao_fechar:
                self.ao_fechar()


def ler_preco(texto):
    """Texto do campo -> Decimal (vazio = None). Aceita 1.234,56 / 1234.56 / R$ 1.234,56."""
    t = (texto or "").replace("R$", "").replace("★", "").replace("⌛", "").strip()
    return parse_decimal(t, "Preço") if t else None


# ==========================================================================
# Preços de referência
# ==========================================================================

class DialogoReferencias(E.Dialogo):
    """Preços de referência do item: valores ESTIMADOS em outros editais (Radar/PNCP, cache local) e preços
    HOMOLOGADOS no Compras.gov.br (Pesquisa de Preço, pelo CATMAT/CATSER). O operador escolhe as amostras;
    nada altera custos, preços de venda ou lances."""

    def __init__(self, master, item: dict, lic: dict, ao_salvar=None, cliente_fabrica=None):
        super().__init__(master, f"Preços de referência — item {item['numero_item']}", 1080, 680)
        self.item, self.lic, self.ao_salvar = item, lic, ao_salvar
        self.cliente_fabrica = cliente_fabrica
        self.refs = {}
        self.usar = {"radar": set(), "compras": set()}
        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(2, weight=1)
        ttk.Label(corpo, text="Preços de referência", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(corpo, text=f"Item {item['numero_item']} · {item['descricao'][:150]} · teto unitário "
                              f"{fmt_moeda(item['valor_max_unit'])}", style="Suave.TLabel",
                  wraplength=1000).grid(row=1, column=0, sticky="w", pady=(2, 8))

        self.nb = ttk.Notebook(corpo)
        self.nb.grid(row=2, column=0, sticky="nsew")
        self.abas = {}
        for fonte in ("compras", "radar"):
            f = ttk.Frame(self.nb, padding=10, style="Branco.TFrame")
            self.nb.add(f, text="  " + MC.FONTES[fonte] + "  ")
            self.abas[fonte] = self._montar_aba(f, fonte)

        rod = ttk.Frame(corpo)
        rod.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(rod, text="Referência é apoio à decisão: não é custo de aquisição nem preço de venda. "
                            "Clique numa linha para incluir/excluir a amostra.", style="Suave.TLabel").pack(side="left")
        ttk.Button(rod, text="Fechar", command=self.destroy).pack(side="right")
        self.mostrar()
        self._radar()
        cod = MC.codigo_catalogo(item)
        if cod:
            self.v_cod.set(cod)
        else:
            self.nb.select(1)

    def _montar_aba(self, f, fonte):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(2, weight=1)
        topo = ttk.Frame(f, style="Branco.TFrame")
        topo.grid(row=0, column=0, sticky="ew")
        w = {}
        if fonte == "compras":
            self.v_cod, self.v_uf, self.v_meses = tk.StringVar(), tk.StringVar(value="Todas"), tk.StringVar(value="12")
            ttk.Label(topo, text="CATMAT/CATSER", style="Branco.TLabel").pack(side="left")
            ttk.Entry(topo, textvariable=self.v_cod, width=12).pack(side="left", padx=(6, 12))
            ttk.Label(topo, text="UF", style="Branco.TLabel").pack(side="left")
            ufs = ["Todas"] + sorted({"AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
                                      "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"})
            ttk.Combobox(topo, textvariable=self.v_uf, values=ufs, state="readonly", width=7).pack(side="left", padx=(6, 12))
            ttk.Label(topo, text="Últimos (meses)", style="Branco.TLabel").pack(side="left")
            ttk.Combobox(topo, textvariable=self.v_meses, values=("6", "12", "24", "36"), state="readonly",
                         width=5).pack(side="left", padx=(6, 12))
            w["bt"] = ttk.Button(topo, text="Consultar Compras.gov.br", style="Accent.TButton", command=self._compras)
            w["bt"].pack(side="left")
        else:
            ttk.Label(topo, text="Itens semelhantes nos editais já lidos pelo Radar Licitei (valor ESTIMADO pelo órgão).",
                      style="Branco.TLabel").pack(side="left")
            w["cods"] = tk.Frame(topo, bg=E.BRANCO)
            w["cods"].pack(side="left", padx=12)
        w["resumo"] = tk.Label(f, text="", bg=E.BRANCO, fg=E.TEXTO, font=E.F_NEGRITO, anchor="w", justify="left")
        w["resumo"].grid(row=1, column=0, sticky="ew", pady=(8, 6))
        cols = [("usar", "Usar", 46, "center"), ("data", "Data", 92, "center"), ("orgao", "Órgão", 220, "w"),
                ("uf", "UF", 40, "center"), ("qtd", "Qtd.", 70, "e"), ("preco", "Preço unit.", 100, "e"),
                ("fornecedor", "Fornecedor / marca", 180, "w"), ("descricao", "Descrição", 330, "w")]
        q, tv = E.tabela_com_rolagem(f, cols, alturas=12)
        q.grid(row=2, column=0, sticky="nsew")
        tv.tag_configure("fora", foreground="#9AA8B3")
        tv.bind("<ButtonRelease-1>", lambda e, fo=fonte: self._alternar(fo, e))
        w["tv"] = tv
        bar = ttk.Frame(f, style="Branco.TFrame")
        bar.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        w["salvar"] = ttk.Button(bar, text="Salvar como referência do item", state="disabled",
                                 command=lambda fo=fonte: self._salvar(fo))
        w["salvar"].pack(side="right")
        DicaTabela(tv, lambda iid, col, t=tv: t.set(iid, "descricao") if iid and col == "#8" else "")
        return w

    # ------------------------------------------------------------------ fontes
    def _radar(self):
        ref = MC.referencia_radar(self.item["descricao"], self.item.get("unidade") or "",
                                  ignorar=(self.lic or {}).get("numero_controle_pncp") or "")
        self._mostrar(ref)
        caixa = self.abas["radar"]["cods"]
        for w in caixa.winfo_children():
            w.destroy()
        if ref.codigos_sugeridos:
            tk.Label(caixa, text="Códigos de catálogo nesses itens:", bg=E.BRANCO, fg=E.TEXTO_SUAVE,
                     font=E.F_PEQUENA).pack(side="left")
            for cod, n in ref.codigos_sugeridos[:3]:
                ttk.Button(caixa, text=f"Usar {cod} ({n}×)", command=lambda c=cod: self._usar_codigo(c)).pack(
                    side="left", padx=(6, 0))

    def _usar_codigo(self, cod):
        self.v_cod.set(cod)
        self.nb.select(0)

    def _compras(self):
        cod = "".join(ch for ch in self.v_cod.get() if ch.isdigit())
        if not cod:
            E.erro(self, "Informe o código CATMAT/CATSER do item (está no edital/termo de referência ou nos itens "
                         "semelhantes da aba do Radar).")
            return
        uf = "" if self.v_uf.get() == "Todas" else self.v_uf.get()
        meses = int(self.v_meses.get() or 12)
        w = self.abas["compras"]
        w["bt"].configure(state="disabled", text="Consultando…")
        w["resumo"].configure(text="Consultando o Compras.gov.br…", fg=E.TEXTO_SUAVE)

        def tarefa():
            import radar_api as R
            cli = self.cliente_fabrica() if self.cliente_fabrica else R.ClienteHTTP(timeout=40)
            return MC.consultar_compras(cli, cod, uf=uf, meses=meses)

        def ok(ref):
            w["bt"].configure(state="normal", text="Consultar Compras.gov.br")
            self._mostrar(ref)

        def falhou(exc):
            w["bt"].configure(state="normal", text="Consultar Compras.gov.br")
            w["resumo"].configure(text=f"Não foi possível consultar: {exc}", fg=E.NEGATIVO)
        E.em_segundo_plano(self, tarefa, ok, falhou)

    # ------------------------------------------------------------------ tabela
    def _mostrar(self, ref: MC.Referencia):
        self.refs[ref.fonte] = ref
        self.usar[ref.fonte] = set(range(len(ref.amostras)))
        w = self.abas[ref.fonte]
        tv = w["tv"]
        tv.delete(*tv.get_children())
        for i, a in enumerate(ref.amostras):
            forn = " · ".join(x for x in (a.get("fornecedor"), a.get("marca")) if x)
            tv.insert("", "end", iid=str(i), values=(
                "☑", MC.data_br(a["data"]), a["orgao"][:60], a["uf"], fmt_qtd(a["quantidade"]) or "—",
                fmt_numero(a["preco"], 2), forn or "—", a["descricao"][:200]))
        w["salvar"].configure(state="normal" if ref.amostras else "disabled")
        self._resumo(ref.fonte)

    def _alternar(self, fonte, ev):
        tv = self.abas[fonte]["tv"]
        iid = tv.identify_row(ev.y)
        if not iid:
            return
        i = int(iid)
        sel = self.usar[fonte]
        if i in sel:
            sel.discard(i)
            tv.set(iid, "usar", "☐")
            tv.item(iid, tags=("fora",))
        else:
            sel.add(i)
            tv.set(iid, "usar", "☑")
            tv.item(iid, tags=())
        self._resumo(fonte)

    def _escolhidas(self, fonte) -> list:
        ref = self.refs.get(fonte)
        return [a for i, a in enumerate(ref.amostras) if i in self.usar[fonte]] if ref else []

    def _resumo(self, fonte):
        ref = self.refs.get(fonte)
        w = self.abas[fonte]
        if ref is None:
            return
        if not ref.amostras:
            w["resumo"].configure(text=ref.aviso or "Sem amostras.", fg=E.TEXTO_SUAVE)
            return
        esc = self._escolhidas(fonte)
        mn, med, mx = MC.estatisticas(a["preco"] for a in esc)
        teto = self.item.get("valor_max_unit")
        extra = ""
        if med is not None and teto:
            d = MC.desconto_teto(teto, med)
            extra = f"   ·   mediana {'abaixo' if d >= 0 else 'acima'} do teto em {fmt_numero(abs(d), 1)} %"
        tipo = "preços homologados" if fonte == "compras" else "valores estimados"
        total = f" (de {ref.total_fonte} na fonte)" if ref.total_fonte > ref.n else ""
        w["resumo"].configure(
            text=(f"{len(esc)} de {ref.n} amostras{total} · {tipo}:  mínimo {fmt_moeda(mn)}   ·   mediana "
                  f"{fmt_moeda(med)}   ·   máximo {fmt_moeda(mx)}{extra}") if esc else "Nenhuma amostra marcada.",
            fg=E.TEXTO)

    def _salvar(self, fonte):
        ref = self.refs.get(fonte)
        esc = self._escolhidas(fonte)
        if not ref or not esc:
            E.erro(self, "Marque ao menos uma amostra.")
            return
        novo = MC.Referencia(fonte=fonte, codigo=ref.codigo, amostras=esc, total_fonte=ref.total_fonte)
        novo.minimo, novo.mediana, novo.maximo = MC.estatisticas(a["preco"] for a in esc)
        MC.salvar_referencia(self.item["id"], novo)
        if fonte == "compras" and ref.codigo and not (self.item.get("codigo_catalogo") or "").strip():
            con = database.conexao()
            with con:
                con.execute("UPDATE itens SET codigo_catalogo = ? WHERE id = ?", (ref.codigo, self.item["id"]))
        if self.ao_salvar:
            self.ao_salvar(self.item["id"])
        E.info(self, f"Referência salva: mediana {fmt_moeda(novo.mediana)} ({novo.n} amostras).\n\n"
                     "Ela aparece na coluna “Ref. mercado” do mapa.")


# ==========================================================================
# Pedido de cotação
# ==========================================================================

def _numero_whatsapp(f: dict) -> str:
    return (f.get("whatsapp") or f.get("telefone") or "").strip()


class DialogoPedido(E.Dialogo):
    """Gera o pedido de cotação (PDF + Excel) por fornecedor e, se o usuário pedir, abre o e-mail pronto ou
    coloca o PDF na fila do WhatsApp Connect (somente números autorizados, com confirmação)."""

    def __init__(self, master, lic: dict, itens: list, selecionados=None, ao_concluir=None):
        super().__init__(master, "Pedido de cotação aos fornecedores", 1040, 660)
        self.lic, self.itens, self.ao_concluir = lic, itens, ao_concluir
        sel = set(selecionados or [])
        if not sel:
            sel = {it["id"] for it in itens if MC.n_cotacoes(it) < 3}
        self.marcados = sel
        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=3)
        corpo.columnconfigure(1, weight=2)
        corpo.rowconfigure(2, weight=1)
        ttk.Label(corpo, text="Pedido de cotação", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(corpo, text="Vão para o fornecedor só item, descrição, unidade e quantidade (teto, custos e margens "
                              "não são enviados).", style="Suave.TLabel").grid(row=1, column=0, columnspan=2,
                                                                                sticky="w", pady=(2, 8))
        # itens
        fi = ttk.LabelFrame(corpo, text=" Itens ", padding=6)
        fi.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
        fi.columnconfigure(0, weight=1)
        fi.rowconfigure(0, weight=1)
        cols = [("ck", "", 34, "center"), ("item", "Item", 50, "center"), ("descricao", "Descrição", 330, "w"),
                ("qtd", "Qtd.", 70, "e"), ("cot", "Cotações", 70, "center")]
        q, self.tv = E.tabela_com_rolagem(fi, cols, alturas=12)
        q.grid(row=0, column=0, sticky="nsew")
        self.tv.bind("<ButtonRelease-1>", self._clique)
        for it in itens:
            self.tv.insert("", "end", iid=str(it["id"]), values=(
                "☑" if it["id"] in sel else "☐", it["numero_item"], it["descricao"][:120], fmt_qtd(it["quantidade"]),
                f"{MC.n_cotacoes(it)} de 3"))
        DicaTabela(self.tv, lambda iid, col: next((i["descricao"] for i in itens if str(i["id"]) == iid), "")
                   if col == "#3" else "")
        # fornecedores
        ff = ttk.LabelFrame(corpo, text=" Fornecedores ", padding=6)
        ff.grid(row=2, column=1, sticky="nsew")
        ff.columnconfigure(0, weight=1)
        ff.rowconfigure(1, weight=1)
        ttk.Label(ff, text="★ = já cotou itens semelhantes (histórico)", style="Suave.TLabel").grid(row=0, column=0,
                                                                                                    sticky="w")
        cols = [("ck", "", 34, "center"), ("nome", "Fornecedor", 200, "w"), ("email", "E-mail", 150, "w"),
                ("zap", "WhatsApp", 110, "w")]
        q2, self.tvf = E.tabela_com_rolagem(ff, cols, alturas=11)
        q2.grid(row=1, column=0, sticky="nsew")
        self.tvf.bind("<ButtonRelease-1>", self._clique_forn)
        self.forn_marcados = set()
        self._carregar_fornecedores()
        # opções
        op = ttk.Frame(corpo)
        op.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.v_prazo = tk.StringVar(value=(date.today() + timedelta(days=3)).strftime("%d/%m/%Y"))
        ttk.Label(op, text="Responder até").pack(side="left")
        ttk.Entry(op, textvariable=self.v_prazo, width=12).pack(side="left", padx=(6, 16))
        self.v_email = tk.BooleanVar(value=False)
        self.v_zap = tk.BooleanVar(value=False)
        ttk.Checkbutton(op, text="Abrir e-mail pronto (programa de e-mail)", variable=self.v_email).pack(side="left")
        ttk.Checkbutton(op, text="Enviar PDF pelo WhatsApp Connect", variable=self.v_zap).pack(side="left", padx=12)
        bt = ttk.Frame(corpo)
        bt.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.lb_msg = ttk.Label(bt, text="", style="Suave.TLabel", wraplength=640, justify="left")
        self.lb_msg.pack(side="left", fill="x", expand=True)
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(bt, text="Gerar pedido", style="Accent.TButton", command=self.gerar).pack(side="right", padx=8)
        self.mostrar()

    def _carregar_fornecedores(self):
        con = database.conexao()
        todos = [dict(r) for r in con.execute("SELECT id, nome, email, whatsapp, telefone FROM fornecedores "
                                              "ORDER BY nome COLLATE NOCASE")]
        sug = set()
        for it in self.itens:
            if it["id"] in self.marcados:
                sug.update(s["fornecedor_id"] for s in MC.sugerir_fornecedores(it["descricao"], ignorar_item=it["id"]))
        todos.sort(key=lambda f: (f["id"] not in sug, f["nome"].lower()))
        self.fornecedores = {str(f["id"]): f for f in todos}
        self.tvf.delete(*self.tvf.get_children())
        for f in todos:
            self.tvf.insert("", "end", iid=str(f["id"]), values=(
                "☑" if f["id"] in self.forn_marcados else "☐", ("★ " if f["id"] in sug else "") + f["nome"],
                f["email"] or "—", _numero_whatsapp(f) or "—"))

    def _clique(self, ev):
        iid = self.tv.identify_row(ev.y)
        if not iid:
            return
        i = int(iid)
        if i in self.marcados:
            self.marcados.discard(i)
        else:
            self.marcados.add(i)
        self.tv.set(iid, "ck", "☑" if i in self.marcados else "☐")

    def _clique_forn(self, ev):
        iid = self.tvf.identify_row(ev.y)
        if not iid:
            return
        i = int(iid)
        if i in self.forn_marcados:
            self.forn_marcados.discard(i)
        else:
            self.forn_marcados.add(i)
        self.tvf.set(iid, "ck", "☑" if i in self.forn_marcados else "☐")

    def gerar(self):
        itens = [it for it in self.itens if it["id"] in self.marcados]
        forns = [self.fornecedores[str(i)] for i in self.forn_marcados if str(i) in self.fornecedores]
        erros = []
        if not itens:
            erros.append("Marque ao menos um item.")
        if not forns:
            erros.append("Marque ao menos um fornecedor (cadastre em Fornecedores, se preciso).")
        try:
            prazo = MC.data_iso(self.v_prazo.get())
        except ValueError:
            prazo = None
            erros.append("Prazo de resposta inválido. Use DD/MM/AAAA.")
        if prazo and prazo < date.today().isoformat():
            erros.append("O prazo de resposta já passou.")
        if self.v_email.get():
            sem = [f["nome"] for f in forns if not (f.get("email") or "").strip()]
            if sem:
                erros.append("Sem e-mail cadastrado: " + ", ".join(sem))
        if erros:
            E.erro(self, "\n".join(erros))
            return
        envio_zap = []
        if self.v_zap.get():
            import whatsapp_dados as WD
            if not WD.ligado("ativo"):
                E.erro(self, "A integração WhatsApp está desativada (WhatsApp Connect). Nada foi enviado.")
                return
            bloqueados = []
            for f in forns:
                num = _numero_whatsapp(f)
                if not num or not WD.autorizado(num):
                    bloqueados.append(f"{f['nome']} ({num or 'sem número'})")
                else:
                    envio_zap.append(f)
            if bloqueados:
                E.erro(self, "Por segurança, o WhatsApp Connect só envia para números autorizados.\n\n"
                             "Sem autorização: " + "; ".join(bloqueados) + "\n\nCadastre o número em WhatsApp Connect › "
                             "Números autorizados (desmarque “Receber alertas” e “Usar agente” se for só fornecedor) "
                             "ou desmarque o envio pelo WhatsApp.")
                return
            nomes = "\n".join(f"• {f['nome']} — {_numero_whatsapp(f)}" for f in envio_zap)
            if not E.confirmar(self, "Confirmar envio", f"Enviar o pedido de cotação (PDF) pelo WhatsApp para:\n\n{nomes}"
                                                        "\n\nAs mensagens entram na fila do WhatsApp Connect."):
                return
        pasta = os.path.join(database.EXPORT_DIR, "pedidos_cotacao")
        gerados = []
        for f in forns:
            base = os.path.join(pasta, f"Pedido_{MC._nome_arquivo(self.lic.get('numero'))}_"
                                       f"{MC._nome_arquivo(f['nome'])}_{date.today():%Y%m%d}")
            pdf = MC.gerar_pedido_pdf(self.lic, itens, prazo, f["nome"], base + ".pdf")
            xlsx = MC.gerar_pedido_excel(self.lic, itens, prazo, f["nome"], base + ".xlsx")
            canais = ["arquivo"]
            texto = MC.texto_pedido(self.lic, itens, prazo, f["nome"])
            if self.v_email.get():
                webbrowser.open(MC.url_email(f["email"], f"Pedido de cotação — licitação {self.lic.get('numero')}",
                                             texto + "\n\n(Planilha e PDF do pedido em anexo.)"))
                canais.append("email")
            if f in envio_zap:
                import whatsapp_dados as WD
                num = _numero_whatsapp(f)
                WD.enfileirar_texto(num, texto, origem="pedido_cotacao",
                                    chave=WD.chave_dedup("pedido", self.lic.get("id"), f["id"], prazo, "txt",
                                                         sorted(self.marcados)))
                mid, motivo = WD.enfileirar_documento(num, pdf, legenda="Pedido de cotação", origem="pedido_cotacao",
                                                      chave=WD.chave_dedup("pedido", self.lic.get("id"), f["id"],
                                                                           prazo, "pdf", sorted(self.marcados)))
                canais.append("whatsapp" if mid else f"whatsapp recusado: {motivo}")
            MC.registrar_pedido(self.lic["id"], f["nome"], [it["id"] for it in itens], prazo, ", ".join(canais),
                                [pdf, xlsx])
            gerados.append((f["nome"], pdf, xlsx, canais))
        if self.ao_concluir:
            self.ao_concluir()
        resumo = "\n".join(f"• {n}: {', '.join(c)}" for n, _, _, c in gerados)
        self.destroy()
        if E.confirmar(self.master, "Pedido de cotação gerado",
                       f"{len(gerados)} pedido(s) gerado(s) em PDF e Excel:\n\n{resumo}\n\n"
                       f"Arquivos em {pasta}\n\nAbrir a pasta agora?"):
            try:
                E.abrir_no_sistema(pasta)
            except Exception:  # noqa: BLE001
                pass


class DialogoPedidos(E.Dialogo):
    """Pedidos de cotação enviados nesta licitação (prazo de resposta e situação)."""

    def __init__(self, master, lic: dict, itens: list, ao_alterar=None):
        super().__init__(master, "Pedidos de cotação", 900, 460)
        self.lic, self.ao_alterar = lic, ao_alterar
        self.numeros = {it["id"]: it["numero_item"] for it in itens}
        corpo = ttk.Frame(self, padding=16)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(1, weight=1)
        ttk.Label(corpo, text=f"Pedidos de cotação — licitação {lic.get('numero')}", style="Titulo.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 8))
        cols = [("data", "Gerado em", 120, "center"), ("forn", "Fornecedor", 220, "w"), ("itens", "Itens", 140, "w"),
                ("prazo", "Responder até", 100, "center"), ("canal", "Canal", 140, "w"),
                ("sit", "Situação", 110, "w")]
        q, self.tv = E.tabela_com_rolagem(corpo, cols, alturas=10)
        q.grid(row=1, column=0, sticky="nsew")
        self.tv.tag_configure("atrasado", foreground=E.NEGATIVO)
        bt = ttk.Frame(corpo)
        bt.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Button(bt, text="Marcar como respondido", command=lambda: self._marcar("respondido")).pack(side="left")
        ttk.Button(bt, text="Cancelar pedido", command=lambda: self._marcar("cancelado")).pack(side="left", padx=8)
        ttk.Button(bt, text="Abrir PDF", command=self._abrir).pack(side="left")
        ttk.Button(bt, text="Fechar", command=self.destroy).pack(side="right")
        self.carregar()
        self.mostrar()

    def carregar(self):
        self.tv.delete(*self.tv.get_children())
        hoje = date.today().isoformat()
        self.lista = {str(p["id"]): p for p in MC.pedidos(self.lic["id"])}
        for p in self.lista.values():
            try:
                ids = json.loads(p["itens"] or "[]")
            except ValueError:
                ids = []
            nums = ", ".join(str(self.numeros.get(i, "?")) for i in ids)
            atrasado = p["situacao"] == "aguardando" and p["prazo_resposta"] and p["prazo_resposta"] < hoje
            sit = {"aguardando": "Aguardando", "respondido": "Respondido", "cancelado": "Cancelado"}.get(
                p["situacao"], p["situacao"]) + (" (prazo vencido)" if atrasado else "")
            self.tv.insert("", "end", iid=str(p["id"]), tags=("atrasado",) if atrasado else (), values=(
                p["criado_em"][:16], p["fornecedor"], nums[:40], MC.data_br(p["prazo_resposta"]), p["canal"], sit))

    def _sel(self):
        s = self.tv.selection()
        return self.lista.get(s[0]) if s else None

    def _marcar(self, situacao):
        p = self._sel()
        if not p:
            return
        MC.marcar_pedido(p["id"], situacao)
        self.carregar()
        if self.ao_alterar:
            self.ao_alterar()

    def _abrir(self):
        p = self._sel()
        if not p:
            return
        try:
            arqs = json.loads(p["arquivos"] or "[]")
        except ValueError:
            arqs = []
        pdf = next((a for a in arqs if a.lower().endswith(".pdf") and os.path.exists(a)), None)
        if pdf:
            E.abrir_no_sistema(pdf)
        else:
            E.erro(self, "Arquivo não encontrado (pode ter sido movido ou apagado).")


class EscolherOfertaPortfolio(E.Dialogo):
    """Seleciona a ficha e, mediante opção explícita, seu custo de referência."""
    def __init__(self, master, item, aplicar):
        import portfolio

        super().__init__(master, "Adicionar oferta do Portfólio", 920, 520)
        corpo = ttk.Frame(self, padding=12)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text=f"Item {item['numero_item']} · {item.get('natureza') or 'Natureza a conferir'} · Unidade do edital: {item.get('unidade') or '—'}",
                  style="Titulo.TLabel").pack(anchor="w")
        registrados = {str(f["id"]) for f in master.referencias_portfolio.values()}
        ofertas = {str(o["id"]): o for o in portfolio.itens(ativos=True)
                   if (not item.get("natureza") or item["natureza"] == o["tipo"]) and str(o["id"]) not in registrados}
        busca = tk.StringVar(self)
        ttk.Entry(corpo, textvariable=busca).pack(fill="x", pady=6)
        caixa, tabela = E.tabela_com_rolagem(corpo, [
            ("nome", "Oferta do Portfólio", 250, "w"), ("tipo", "Tipo", 80, "w"),
            ("fornecedor", "Origem", 170, "w"), ("medicao", "Unidade", 85, "w"),
            ("custo", "Custo de referência", 130, "e"),
        ])
        caixa.pack(fill="both", expand=True)
        copiar = tk.BooleanVar(self)
        ttk.Checkbutton(corpo, text="Copiar também o custo de referência, se a unidade coincidir",
                        variable=copiar).pack(anchor="w", pady=8)

        def carregar(*_):
            tabela.delete(*tabela.get_children())
            for chave, oferta in ofertas.items():
                rotulo = " ".join(filter(None, (oferta["nome"], oferta["modelo"])))
                origem = oferta["fornecedor"] or ("Execução própria" if oferta["tipo"] == "Serviço" else "Fornecedor a cadastrar")
                if busca.get().strip().casefold() in f"{rotulo} {origem} {oferta.get('termos') or ''}".casefold():
                    tabela.insert("", "end", iid=chave, values=(rotulo, oferta["tipo"], origem, oferta["unidade"],
                                                                fmt_moeda(portfolio.custo_unitario(oferta), "A confirmar")))

        def confirmar():
            sel = tabela.selection()
            if not sel:
                E.info(self, "Selecione uma oferta do Portfólio.")
                return
            if aplicar(ofertas[sel[0]], copiar.get()):
                self.destroy()

        busca.trace_add("write", carregar)
        ttk.Button(corpo, text="Usar oferta", style="Accent.TButton", command=confirmar).pack(side="right")
        carregar()
        self.mostrar()
