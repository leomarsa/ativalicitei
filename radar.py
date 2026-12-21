"""
Radar Licitei — interface (Tkinter).

Telas exibidas na área principal da janela, ao lado do menu lateral:
  * TelaBusca ....... filtros, indicadores, resultados (mockup "Radar Licitei para compras públicas")
  * TelaDetalhes .... Visão geral / Itens / Documentos / Análise IA (mockup "Detalhes da licitação")
  * TelaImportacao .. seleção de itens por item/lote/valor global e "Criar Licitação e Cotar"

Consultas e downloads rodam em threads; a interface é atualizada por uma fila lida com after().
"""

from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
import webbrowser
from urllib.parse import urlsplit
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from tkinter import filedialog, simpledialog, ttk

import creditos
import database
import estilo as E
import radar_api as R
import radar_dados as D
import radar_itens as RI
from calculos import ErroValor, de_db, fmt_moeda, fmt_pct, fmt_qtd, parse_decimal

POR_PAGINA = 50
TODOS_ESTADOS, TODAS_CIDADES, TODAS_MODALIDADES = "Todos os estados", "Todas as cidades", "Todas"
AZUL_CLARO, VERDE_CLARO, AMARELO_CLARO = "#E8F0FB", "#E3F4EA", "#FFF4D6"


# ==========================================================================
# Utilitários
# ==========================================================================

def data_br(iso, hora=True) -> str:
    if not iso:
        return "—"
    try:
        dt = datetime.strptime(iso[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            dt = datetime.strptime(iso[:10], "%Y-%m-%d")
            hora = False
        except ValueError:
            return iso
    return dt.strftime("%d/%m/%Y %H:%M" if hora and (dt.hour or dt.minute) else "%d/%m/%Y")


def moeda_curta(v) -> str:
    if v is None:
        return "—"
    v = Decimal(v)
    for limite, sufixo in ((Decimal("1e9"), "bi"), (Decimal("1e6"), "mi"), (Decimal("1e3"), "mil")):
        if abs(v) >= limite:
            n = (v / limite).quantize(Decimal("0.1"))
            return f"R$ {str(n).replace('.', ',')} {sufixo}"
    return fmt_moeda(v)


def ler_data(texto: str, nome: str, erros: list):
    texto = (texto or "").strip()
    if not texto:
        return None
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    erros.append(f"{nome}: use o formato dd/mm/aaaa.")
    return None


def ler_valor(texto: str, nome: str, erros: list):
    try:
        return parse_decimal(texto, nome)
    except ErroValor as exc:
        erros.append(str(exc))
        return None


class Tarefa:
    """Executa trabalho em thread; progresso e resultado voltam para o Tkinter por Queue + after()."""

    def __init__(self, widget, trabalho, ao_progresso=None, ao_concluir=None, ao_falhar=None):
        self.widget = widget
        self.cancelar = threading.Event()
        self.fila = queue.Queue()
        self.ao_progresso, self.ao_concluir, self.ao_falhar = ao_progresso, ao_concluir, ao_falhar
        self.ativa = True

        def rodar():
            try:
                res = trabalho(self.cancelar, lambda info: self.fila.put(("prog", info)))
                self.fila.put(("ok", res))
            except Exception as exc:  # noqa: BLE001
                self.fila.put(("erro", exc))

        threading.Thread(target=rodar, daemon=True).start()
        def ao_destruir(evento):
            if evento.widget is widget:
                self.cancelar.set()
                self.ativa = False
        widget.bind("<Destroy>", ao_destruir, add="+")
        E.agendar(widget, 100, self._ler)

    def _ler(self):
        try:
            existe = self.widget.winfo_exists()
        except tk.TclError:
            existe = False
        if not existe:
            self.cancelar.set()
            return
        ultimo_prog = None
        try:
            while True:
                tipo, valor = self.fila.get_nowait()
                if tipo == "prog":
                    ultimo_prog = valor
                    continue
                if ultimo_prog and self.ao_progresso:
                    self.ao_progresso(ultimo_prog)
                self.ativa = False
                if tipo == "ok" and self.ao_concluir:
                    self.ao_concluir(valor)
                elif tipo == "erro" and self.ao_falhar:
                    self.ao_falhar(valor)
                return
        except queue.Empty:
            pass
        if ultimo_prog and self.ao_progresso:
            self.ao_progresso(ultimo_prog)
        E.agendar(self.widget, 120, self._ler)


def cartao(pai, titulo, icone, cor_icone, cor_fundo):
    f = tk.Frame(pai, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
    ic = tk.Label(f, text=icone, font=(E.FONTE, 13), fg=cor_icone, bg=cor_fundo, width=3)
    ic.grid(row=0, column=0, rowspan=3, padx=(6, 4), pady=2, ipady=1, sticky="w")
    tk.Label(f, text=titulo, font=(E.FONTE, 10), fg=E.TEXTO, bg=E.BRANCO).grid(row=0, column=1, sticky="sw", pady=(2, 0))
    valor = tk.Label(f, text="—", font=(E.FONTE, 13, "bold"), fg=E.TEXTO, bg=E.BRANCO)
    valor.grid(row=1, column=1, sticky="w")
    sub = tk.Label(f, text="", font=E.F_PEQUENA, fg=E.TEXTO_SUAVE, bg=E.BRANCO)
    sub.grid(row=2, column=1, sticky="nw", pady=(0, 2))
    f.columnconfigure(1, weight=1)
    return {"frame": f, "valor": valor, "sub": sub}


def rotulo_campo(pai, texto, obrigatorio=False, opcional=False):
    f = tk.Frame(pai, bg=E.BRANCO)
    tk.Label(f, text=texto, font=E.F_NEGRITO, fg=E.TEXTO, bg=E.BRANCO).pack(side="left")
    if obrigatorio:
        tk.Label(f, text=" *", font=E.F_NEGRITO, fg=E.NEGATIVO, bg=E.BRANCO).pack(side="left")
    if opcional:
        tk.Label(f, text=" (opcional)", font=E.F_NORMAL, fg=E.TEXTO_SUAVE, bg=E.BRANCO).pack(side="left")
    return f


def abrir_link(url):
    if url:
        webbrowser.open(url)


# ==========================================================================
# Container
# ==========================================================================

class PainelRadar(ttk.Frame):
    """Área principal do Radar: alterna entre busca, detalhes e importação."""

    def __init__(self, master, app):
        super().__init__(master, padding=(8, 4, 8, 4))
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.busca = TelaBusca(self)
        self.busca.grid(row=0, column=0, sticky="nsew")
        self.detalhes = None
        self.importacao = None
        self._retorno_detalhes = None
        self._detalhes_da_importacao = False

    def _trocar(self, tela):
        for t in (self.busca, self.detalhes, self.importacao):
            if t is not None and t is not tela:
                t.grid_remove()
        tela.grid(row=0, column=0, sticky="nsew")
        cop=getattr(self.app,"copiloto",None)
        if cop is not None: E.agendar(self,0,lambda:cop.contexto_mudou())

    def mostrar_busca(self):
        for t in (self.detalhes, self.importacao):
            if t is not None:
                t.destroy()
        self.detalhes = self.importacao = None
        self._retorno_detalhes = None
        self._detalhes_da_importacao = False
        self._trocar(self.busca)
        self.busca.atualizar_tabela()

    def mostrar_detalhes(self, nc, aba="visao", analisar=False, ao_voltar=None):
        if self.importacao is not None:
            self.importacao.destroy()
            self.importacao = None
        if self.detalhes is not None:
            self.detalhes.destroy()
        self._retorno_detalhes = ao_voltar
        self._detalhes_da_importacao = False
        self.detalhes = TelaDetalhes(self, nc, aba=aba, analisar=analisar)
        self._trocar(self.detalhes)

    def voltar_detalhes(self):
        if self._detalhes_da_importacao and self.importacao is not None:
            tela, self.detalhes = self.detalhes, None
            self._detalhes_da_importacao = False
            if tela is not None:
                tela.destroy()
            self._trocar(self.importacao)
            return
        retorno = self._retorno_detalhes
        self.mostrar_busca()
        if retorno is not None:
            retorno()

    def detalhes_da_importacao(self):
        if self.detalhes is None:
            self._detalhes_da_importacao = True
            self.detalhes = TelaDetalhes(self, self.importacao.nc)
        self._trocar(self.detalhes)

    def voltar_importacao(self):
        if self.detalhes is None or self._detalhes_da_importacao:
            self.mostrar_busca()
            return
        if self.importacao is not None:
            self.importacao.destroy()
            self.importacao = None
        self._trocar(self.detalhes)

    def mostrar_importacao(self, nc, preselecao=None):
        if self._detalhes_da_importacao and self.importacao is not None and preselecao is None:
            self.voltar_detalhes()
            return
        if self.importacao is not None:
            self.importacao.destroy()
        self._detalhes_da_importacao = False
        self.importacao = TelaImportacao(self, nc, preselecao)
        self._trocar(self.importacao)

    def modo_copia(self, ativo=True):
        self.busca.modo_copia(ativo)

    def licitacao_criada(self, lid):
        self.mostrar_busca()
        self.app.licitacao_importada(lid)


# ==========================================================================
# Tela 1 — Busca
# ==========================================================================

class TelaBusca(ttk.Frame):
    COLUNAS = (("edital", "Edital", 100, "w"), ("orgao", "Órgão", 125, "w"),
               ("objeto", "Objeto", 150, "w"), ("valor", "Valor estimado", 126, "e"),
               ("municipio", "Cidade", 84, "w"),
               ("uf", "UF", 40, "center"), ("situacao", "Status", 80, "w"),
               ("publicacao", "Publicação", 78, "center"), ("abertura", "Abertura", 90, "center"),
               ("encerramento", "Encerramento", 104, "center"), ("modalidade", "Modalidade", 110, "w"))

    def __init__(self, painel: PainelRadar):
        super().__init__(painel)
        self.painel = painel
        self.registros = []        # resultado da última consulta
        self.visiveis = []         # após o filtro de texto e ordenação
        self.favs = D.favoritos()
        self.pagina = 1
        self.ordem = ("encerramento", False)
        self.tarefa = None
        self.ultima = None
        self.estados = []
        self.municipios = []
        self._ultima_busca_portfolio = None
        self.achados = None        # pesquisa por itens: nc -> correspondências (None = pesquisa só pelo objeto)
        self.res_itens = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(5, weight=1)
        self._montar()
        self._carregar_estados()
        self._restaurar()

    # ---------------------------------------------------------------- layout
    def _montar(self):
        topo = ttk.Frame(self, padding=(2, 4, 2, 6))
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(0, weight=1)
        ttk.Label(topo, text="Radar Licitei", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(topo, text="PNCP e Compras.gov.br", style="Suave.TLabel").grid(row=1, column=0, sticky="w")
        bt = ttk.Frame(topo)
        bt.grid(row=0, column=1, rowspan=2, sticky="e")
        self.bt_favs = ttk.Button(bt, text="Favoritas", command=self.mostrar_favoritas)
        self.bt_favs.pack(side="left", padx=(0, 6))
        ttk.Button(bt, text="Configurações", command=lambda: DialogoConfigRadar(self)).pack(side="left")
        self.banner = tk.Label(self, text="", bg=AMARELO_CLARO, fg=E.TEXTO, font=E.F_NEGRITO, anchor="w", padx=12,
                               pady=6)

        filtros = ttk.Frame(self, style="Branco.TFrame", padding=(10, 7))
        filtros.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        filtros.columnconfigure(0, weight=1)

        busca = ttk.Frame(filtros, style="Branco.TFrame")
        busca.grid(row=0, column=0, sticky="ew")
        busca.columnconfigure(0, weight=1)
        self.v_palavra = tk.StringVar()
        self.en_palavra = ttk.Entry(busca, textvariable=self.v_palavra, font=(E.FONTE, 9))
        self.en_palavra.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self._placeholder(self.en_palavra, self.v_palavra, "Palavra-chave: tela interativa, sonorização, totens…")
        self.en_palavra.bind("<Return>", lambda e: self.buscar())
        self.v_portfolio = tk.BooleanVar(self, value=False)
        self.v_pesq = tk.StringVar(value=dict(RI.MODOS)["objeto"])
        self._escopo_sem_portfolio = self.v_pesq.get()
        ttk.Checkbutton(busca, text="Portfólio", variable=self.v_portfolio, style="Branco.TCheckbutton",
                        command=self._alterar_modo_portfolio).grid(row=0, column=1, padx=(0, 10))
        self.bt_buscar = ttk.Button(busca, text="Buscar licitações", style="Accent.TButton", command=self.buscar)
        self.bt_buscar.grid(row=0, column=2, sticky="e")

        campos = ttk.Frame(filtros, style="Branco.TFrame")
        campos.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.v_estado = tk.StringVar(value=TODOS_ESTADOS)
        self.v_cidade = tk.StringVar(value=TODAS_CIDADES)
        self.v_modalidade = tk.StringVar(value=TODAS_MODALIDADES)
        self.v_situacao = tk.StringVar(value=R.SITUACOES_FILTRO[0][1])
        self.v_fonte = tk.StringVar(value=R.FONTES[0][1])
        definicoes = (
            ("Estado", self.v_estado, (), 2, 12),
            ("Cidade", self.v_cidade, (), 3, 14),
            ("Modalidade", self.v_modalidade, [TODAS_MODALIDADES] + [n for _, n in sorted(R.MODALIDADES_PNCP.items())], 2, 9),
            ("Situação", self.v_situacao, [n for _, n in R.SITUACOES_FILTRO], 2, 8),
            ("Fonte", self.v_fonte, [n for _, n in R.FONTES], 2, 10),
            ("Pesquisar em", self.v_pesq, [t for _, t in RI.MODOS], 3, 19),
        )
        combos = []
        for col, (titulo, var, opcoes, peso, largura) in enumerate(definicoes):
            campos.columnconfigure(col, weight=peso)
            padx = (0, 8) if col < len(definicoes) - 1 else 0
            ttk.Label(campos, text=titulo, style="SuaveBranco.TLabel").grid(row=0, column=col, sticky="w", padx=padx)
            combo = ttk.Combobox(campos, textvariable=var, values=opcoes, width=largura,
                                 state="normal" if var is self.v_cidade else "readonly", font=(E.FONTE, 9))
            combo.grid(row=1, column=col, sticky="ew", padx=padx)
            combos.append(combo)
        self.cb_estado, self.cb_cidade, _, _, _, self.cb_pesq = combos
        self.cb_estado.bind("<<ComboboxSelected>>", lambda e: self._estado_alterado())
        self.cb_cidade.bind("<KeyRelease>", self._filtrar_cidades)

        acoes = ttk.Frame(filtros, style="Branco.TFrame")
        acoes.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        mais = ttk.Frame(filtros, style="Branco.TFrame")
        mais.grid(row=3, column=0, sticky="ew", pady=(6, 1))
        self.v_pub_ini, self.v_pub_fim, self.v_vmin, self.v_vmax = (tk.StringVar() for _ in range(4))
        for col, (titulo, var) in enumerate((
                ("Publicação de", self.v_pub_ini), ("Publicação até", self.v_pub_fim),
                ("Valor mínimo (R$)", self.v_vmin), ("Valor máximo (R$)", self.v_vmax))):
            mais.columnconfigure(col, weight=1)
            ttk.Label(mais, text=titulo, style="SuaveBranco.TLabel").grid(row=0, column=col, sticky="w", padx=(0, 8))
            ttk.Entry(mais, textvariable=var, width=12).grid(row=1, column=col, sticky="ew", padx=(0, 8))
        mais.grid_remove()

        def alternar(quadro, botao, titulo):
            if quadro.winfo_manager():
                quadro.grid_remove()
                botao.configure(text=f"{titulo} ▸")
            else:
                quadro.grid()
                botao.configure(text=f"{titulo} ▾")

        avancados = ttk.Button(acoes, text="Filtros avançados ▸",
                               command=lambda: alternar(mais, avancados, "Filtros avançados"))
        avancados.pack(side="left")
        ttk.Button(acoes, text="Exportar Excel", command=self.exportar).pack(side="right")
        ttk.Button(acoes, text="Limpar filtros", command=self.limpar).pack(side="right", padx=(6, 6))

        # ---- progresso
        prog = ttk.Frame(self)
        prog.grid(row=3, column=0, sticky="ew")
        prog.columnconfigure(2, weight=1)
        self.barra = ttk.Progressbar(prog, mode="determinate", length=300, maximum=100)
        self.lb_pct = tk.Label(prog, text="", bg=E.FUNDO, fg=E.VERDE_PETROLEO, font=(E.FONTE, 9, "bold"), width=5,
                               anchor="w")
        self.bt_cancelar = ttk.Button(prog, text="✖ Cancelar consulta", style="Perigo.TButton", command=self.cancelar,
                                      state="disabled")
        self.lb_prog = tk.Label(prog, text="", bg=E.FUNDO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, anchor="w",
                                justify="left")
        self.lb_prog.grid(row=0, column=2, sticky="ew")
        # indicadores: origem dos dados, última atualização e quantidade de registros
        info = tk.Frame(prog, bg=E.FUNDO)
        info.grid(row=1, column=0, columnspan=4, sticky="w", pady=(2, 0))
        self.lb_origem = tk.Label(info, text="", bg=E.FUNDO, font=(E.FONTE, 9, "bold"), padx=8, pady=1)
        self.lb_origem.pack(side="left")
        self.lb_quando = tk.Label(info, text="", bg=E.FUNDO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA)
        self.lb_quando.pack(side="left", padx=(10, 0))
        self.lb_qtd = tk.Label(info, text="", bg=E.FUNDO, fg=E.TEXTO, font=(E.FONTE, 9, "bold"))
        self.lb_qtd.pack(side="left", padx=(10, 0))
        ttk.Button(prog, text="↻ Atualizar resultados", command=self.atualizar).grid(row=1, column=3, sticky="e",
                                                                                   pady=(2, 0))
        self.prog_frame = prog
        self._inicio = None
        self._ultimo_info = {}

        # ---- cartões
        cards = ttk.Frame(self)
        cards.grid(row=4, column=0, sticky="ew", pady=(2, 2))
        indicadores = ttk.Button(acoes, text="Indicadores ▸",
                                 command=lambda: alternar(cards, indicadores, "Indicadores"))
        indicadores.pack(side="left", padx=(6, 0))
        self.cards = {}
        for i, (k, t, ic, cor, fundo) in enumerate((
                ("total", "Licitações encontradas", "▤", E.POSITIVO, VERDE_CLARO),
                ("prazo", "Encerram em 7 dias", "◷", E.AMARELO, AMARELO_CLARO),
                ("valor", "Valor estimado", "$", E.VERDE_PETROLEO, "#E3F1F1"),
                ("fav", "Favoritas", "★", "#2F6FD6", AZUL_CLARO))):
            cards.columnconfigure(i, weight=1, uniform="c")
            self.cards[k] = cartao(cards, t, ic, cor, fundo)
            self.cards[k]["frame"].grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 7, 0 if i == 3 else 7))
        cards.grid_remove()
        for w in [self.cards["fav"]["frame"]] + list(self.cards["fav"]["frame"].winfo_children()):
            w.configure(cursor="hand2")
            w.bind("<Button-1>", lambda e: self.mostrar_favoritas())

        # ---- tabela
        caixa = ttk.Frame(self)
        caixa.grid(row=5, column=0, sticky="nsew")
        caixa.columnconfigure(0, weight=1)
        caixa.rowconfigure(1, weight=1)
        busca = ttk.Frame(caixa)
        busca.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(busca, text="Filtrar resultados:").pack(side="left")
        self.v_texto = tk.StringVar()
        en = ttk.Entry(busca, textvariable=self.v_texto, width=22)
        en.pack(side="left", padx=8)
        self.v_texto.trace_add("write", lambda *a: self._aplicar_texto())
        self.lb_contagem = ttk.Label(busca, text="", style="Suave.TLabel")
        self.lb_contagem.pack(side="left", padx=8)
        self.bt_itens = ttk.Button(busca, text="📦 Itens encontrados", command=self.itens_encontrados,
                                   state="disabled")
        self.bt_itens.pack(side="right")
        self.v_so_itens = tk.BooleanVar(value=True)
        self.cb_so_itens = ttk.Checkbutton(busca, text="Somente com itens compatíveis", variable=self.v_so_itens,
                        command=self._aplicar_texto)
        self.cb_so_itens.pack(side="right", padx=(0, 10))
        self.cb_so_itens.configure(state="disabled")
        self.v_so_favs = tk.BooleanVar(value=False)
        ttk.Checkbutton(busca, text="★ Somente favoritas", variable=self.v_so_favs,
                        command=self._aplicar_texto).pack(side="right", padx=(0, 10))

        quadro, self.tv = E.tabela_com_rolagem(caixa, self.COLUNAS, alturas=10)
        quadro.grid(row=1, column=0, sticky="nsew")
        for chave, titulo, _, _ in self.COLUNAS:
            self.tv.heading(chave, text=titulo, command=lambda k=chave: self._ordenar(k))
        self.tv.column("objeto", stretch=True)
        self.tv.tag_configure("urgente", background=E.FUNDO_PENDENTE)
        self.tv.tag_configure("compativel", background=E.FUNDO_POSITIVO)
        self.tv.tag_configure("encerrada", foreground=E.TEXTO_SUAVE)
        self.tv.tag_configure("cancelada", foreground=E.NEGATIVO)
        self._previa = None
        self._previa_timer = None
        self._previa_iid = ""
        self._linhas_radar = {}
        self.tv.bind("<Motion>", self._agendar_previa)
        for evento in ("<Leave>", "<ButtonPress>", "<MouseWheel>", "<Unmap>", "<Destroy>"):
            self.tv.bind(evento, self._fechar_previa, add="+")
        self.tv.bind("<Double-1>", lambda e: self.visualizar() if self.tv.identify_region(e.x, e.y) == "cell" else None)
        self.tv.bind("<Button-3>", self._menu_contexto)
        self.tv.bind("<<TreeviewSelect>>", lambda e: getattr(self.painel.app,"copiloto",None) and self.painel.app.copiloto.contexto_mudou(), add="+")

        # ---- rodapé: paginação + ações
        rod = ttk.Frame(self)
        rod.grid(row=6, column=0, sticky="ew", pady=(2, 2))
        rod.columnconfigure(1, weight=1)
        self.lb_fonte = tk.Label(rod, text="", bg=E.FUNDO, fg=E.TEXTO_SUAVE, font=(E.FONTE, 9, "italic"), anchor="w",
                                 justify="left", wraplength=360)
        self.lb_fonte.grid(row=1, column=0, columnspan=3, sticky="w")
        self.pager = ttk.Frame(rod)
        self.pager.grid(row=0, column=0, padx=2, sticky="w")
        acoes = ttk.Frame(rod)
        acoes.grid(row=0, column=1, columnspan=2, sticky="e")
        ttk.Button(acoes, text="⧉  Visualizar edital", command=self.visualizar).pack(side="left", padx=(0, 8))
        ttk.Button(acoes, text="⭳  Copiar para cotação", command=self.importar).pack(side="left", padx=(0, 8))
        ttk.Button(acoes, text="✦  Analisar com IA", style="Accent.TButton", command=self.analisar).pack(side="left")

    def _placeholder(self, entry, var, texto):
        def mostrar(_=None):
            if not var.get():
                entry.configure(foreground=E.TEXTO_SUAVE)
                var.set(texto)
                entry._ph = True

        def esconder(_=None):
            if getattr(entry, "_ph", False):
                var.set("")
                entry.configure(foreground=E.TEXTO)
                entry._ph = False

        entry.bind("<FocusIn>", esconder)
        entry.bind("<FocusOut>", mostrar)
        entry._ph_texto = texto
        mostrar()

    def _palavra(self) -> str:
        return "" if getattr(self.en_palavra, "_ph", False) else self.v_palavra.get().strip()

    def modo_copia(self, ativo):
        if ativo:
            self.banner.configure(text="Nova licitação · Copiar do Radar Licitei: pesquise, selecione a licitação e "
                                       "clique em “Copiar para cotação”.")
            self.banner.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        else:
            self.banner.grid_remove()

    # ---------------------------------------------------------------- IBGE
    def _carregar_estados(self):
        self.estados = D.estados()
        if self.estados:
            self._preencher_estados()
            return
        self.cb_estado.configure(values=["Carregando estados do IBGE…"])
        self._status("Carregando a lista oficial de estados do IBGE…")

        timeout = D.configuracao().timeout  # leitura do banco na thread da interface

        def trabalho(cancelar, prog):
            return R.estados_ibge(R.ClienteHTTP(cancelar, timeout))

        def ok(lista):
            D.salvar_estados(lista)
            self.estados = D.estados()
            self._preencher_estados()
            self._status("")

        def falha(exc):
            self.cb_estado.configure(values=[TODOS_ESTADOS], postcommand=self._tentar_estados)
            self._status(f"Não foi possível carregar os estados do IBGE: {exc}. Clique na lista de estados para "
                         "tentar novamente.")

        Tarefa(self, trabalho, ao_concluir=ok, ao_falhar=falha)

    def _tentar_estados(self):
        if not self.estados:
            self.cb_estado.configure(postcommand="")
            self._carregar_estados()

    def _preencher_estados(self):
        self.cb_estado.configure(values=[TODOS_ESTADOS] + [f"{e['nome']} ({e['sigla']})" for e in self.estados])

    def _uf(self) -> str:
        v = self.v_estado.get()
        e = next((e for e in self.estados if f"{e['nome']} ({e['sigla']})" == v), None)
        return e["sigla"] if e else ""

    def _estado_alterado(self, cidade=None):
        uf = self._uf()
        self.v_cidade.set(TODAS_CIDADES)
        self.municipios = []
        if not uf:
            self.cb_cidade.configure(values=[TODAS_CIDADES])
            return
        lista = D.municipios(uf)
        if lista:
            self._preencher_cidades(lista, cidade)
            return
        self.cb_cidade.configure(values=["Carregando municípios…"])

        timeout = D.configuracao().timeout

        def trabalho(cancelar, prog):
            return R.municipios_ibge(R.ClienteHTTP(cancelar, timeout), uf)

        def ok(lst):
            D.salvar_municipios(uf, lst)
            if self._uf() == uf:
                self._preencher_cidades(D.municipios(uf), cidade)

        def falha(exc):
            self.cb_cidade.configure(values=[TODAS_CIDADES])
            self._status(f"Não foi possível carregar os municípios de {uf} no IBGE: {exc}")

        Tarefa(self, trabalho, ao_concluir=ok, ao_falhar=falha)

    def _preencher_cidades(self, lista, cidade=None):
        self.municipios = lista
        self.cb_cidade.configure(values=[TODAS_CIDADES] + [m["nome"] for m in lista])
        if cidade and any(m["nome"] == cidade for m in lista):
            self.v_cidade.set(cidade)

    def _filtrar_cidades(self, evento):
        if evento.keysym in ("Up", "Down", "Return", "Escape", "Tab"):
            return
        t = R.sem_acentos(self.v_cidade.get())
        nomes = [m["nome"] for m in self.municipios if t in R.sem_acentos(m["nome"])] if t else \
            [m["nome"] for m in self.municipios]
        self.cb_cidade.configure(values=[TODAS_CIDADES] + nomes)

    def _cidade(self):
        nome = self.v_cidade.get().strip()
        if not nome or nome == TODAS_CIDADES:
            return "", ""
        m = next((m for m in self.municipios if m["nome"] == nome), None) or \
            next((m for m in self.municipios if R.sem_acentos(m["nome"]) == R.sem_acentos(nome)), None)
        return (str(m["codigo"]), m["nome"]) if m else (None, nome)

    # ---------------------------------------------------------------- filtros
    def _filtros(self):
        erros = []
        uf = self._uf()
        codigo, nome = self._cidade()
        if codigo is None:
            erros.append(f"Cidade “{nome}” não encontrada na lista oficial do IBGE para o estado selecionado.")
        mod = self.v_modalidade.get()
        modalidade = next((k for k, n in R.MODALIDADES_PNCP.items() if n == mod), None)
        f = R.Filtros(
            uf=uf, codigo_ibge=codigo or "", municipio=nome if codigo else "", modalidade=modalidade,
            situacao=next(k for k, n in R.SITUACOES_FILTRO if n == self.v_situacao.get()),
            fonte=next(k for k, n in R.FONTES if n == self.v_fonte.get()), palavra=self._palavra(),
            publicacao_inicio=ler_data(self.v_pub_ini.get(), "Publicação de", erros),
            publicacao_fim=ler_data(self.v_pub_fim.get(), "Publicação até", erros),
            valor_min=ler_valor(self.v_vmin.get(), "Valor mínimo", erros),
            valor_max=ler_valor(self.v_vmax.get(), "Valor máximo", erros))
        if f.publicacao_inicio and f.publicacao_fim and f.publicacao_inicio > f.publicacao_fim:
            erros.append("O início do período de publicação é posterior ao fim.")
        if f.valor_min is not None and f.valor_max is not None and f.valor_min > f.valor_max:
            erros.append("O valor mínimo é maior que o valor máximo.")
        return f, erros

    def _aplicar_filtros_na_tela(self, f: R.Filtros):
        est = next((e for e in self.estados if e["sigla"] == f.uf), None)
        self.v_estado.set(f"{est['nome']} ({est['sigla']})" if est else TODOS_ESTADOS)
        if est:
            self._estado_alterado(cidade=f.municipio or None)
        self.v_modalidade.set(R.MODALIDADES_PNCP.get(f.modalidade, TODAS_MODALIDADES) if f.modalidade else
                              TODAS_MODALIDADES)
        self.v_situacao.set(dict(R.SITUACOES_FILTRO).get(f.situacao, R.SITUACOES_FILTRO[0][1]))
        self.v_fonte.set(dict(R.FONTES).get(f.fonte, R.FONTES[0][1]))
        if f.palavra:
            self.en_palavra._ph = False
            self.en_palavra.configure(foreground=E.TEXTO)
            self.v_palavra.set(f.palavra)
        self.v_pub_ini.set(f.publicacao_inicio.strftime("%d/%m/%Y") if f.publicacao_inicio else "")
        self.v_pub_fim.set(f.publicacao_fim.strftime("%d/%m/%Y") if f.publicacao_fim else "")
        self.v_vmin.set(str(f.valor_min).replace(".", ",") if f.valor_min is not None else "")
        self.v_vmax.set(str(f.valor_max).replace(".", ",") if f.valor_max is not None else "")

    def _restaurar(self):
        """Reabre com a última consulta (cache local) ou com o estado/cidade da empresa."""
        self.ultima = D.ultima_consulta()
        if self.ultima:
            if self.estados:
                self._aplicar_filtros_na_tela(self.ultima["filtros"])
            # prazos reavaliados: o que encerrou desde a consulta não aparece mais como aberto
            self.registros = D.reavaliar(D.licitacoes_por_controle(self.ultima["controles"]), self.ultima["filtros"])
            self._mostrar_resultado(self.ultima["concluida_em"] or self.ultima["iniciada_em"], self.ultima["status"],
                                    cache=True)
            if self.ultima["status"] == "incompleta" and D.config_cache().usar_anterior:
                regs = D.resultados_locais_parciais(self.ultima["filtros"])
                self.registros = list({r["numero_controle"]: r for r in self.registros + regs}.values())
                self._origem(True, self.ultima["concluida_em"], len(self.registros))
                self._status("Consulta incompleta — registros locais anteriores, sem confirmação de cobertura total.")
                self.atualizar_tabela()
        else:
            emp = database.conexao().execute("SELECT uf, municipio FROM empresa WHERE id = 1").fetchone()
            if emp and emp["uf"] and self.estados:
                self._aplicar_filtros_na_tela(R.Filtros(uf=emp["uf"], municipio=emp["municipio"]))
            self._atualizar_cards()
            self.lb_fonte.configure(text="Nenhuma consulta realizada ainda. Escolha o estado e a cidade e clique em "
                                         "Buscar licitações.")

    def _alterar_modo_portfolio(self):
        ativo = self.v_portfolio.get()
        if ativo:
            self._escopo_sem_portfolio = self.v_pesq.get()
            self.v_pesq.set(dict(RI.MODOS)["itens"])
        else:
            self.v_pesq.set(self._escopo_sem_portfolio)
        self.cb_pesq.configure(state="disabled" if ativo else "readonly")
        self.en_palavra.configure(state="disabled" if ativo else "normal")
        self.bt_buscar.configure(text="Buscar no Portfólio" if ativo else "Buscar licitações")

    def limpar(self):
        if self.v_portfolio.get():
            self.v_portfolio.set(False)
            self._alterar_modo_portfolio()
        self._ultima_busca_portfolio = None
        self.v_estado.set(TODOS_ESTADOS)
        self.v_cidade.set(TODAS_CIDADES)
        self.cb_cidade.configure(values=[TODAS_CIDADES])
        self.municipios = []
        self.v_modalidade.set(TODAS_MODALIDADES)
        self.v_fonte.set(R.FONTES[0][1])
        self.v_situacao.set(R.SITUACOES_FILTRO[0][1])
        self.v_palavra.set("")
        self.en_palavra._ph = False
        self.en_palavra.event_generate("<FocusOut>")
        for v in (self.v_pub_ini, self.v_pub_fim, self.v_vmin, self.v_vmax, self.v_texto):
            v.set("")

    # ---------------------------------------------------------------- consulta
    def _status(self, texto):
        self.lb_prog.configure(text=texto)

    def _progresso_visivel(self, sim):
        if sim:
            self.barra.grid(row=0, column=0, padx=(0, 8))
            self.lb_pct.grid(row=0, column=1, padx=(0, 6))
        else:
            self.barra.grid_remove()
            self.lb_pct.grid_remove()

    def _percentual(self, pct):
        pct = max(int(self.barra["value"]), int(pct))     # nunca regride
        self.barra.configure(value=pct)
        self.lb_pct.configure(text=f"{pct}%")
        return pct

    def _origem(self, cache: bool, quando, qtd, vencido=False):
        if cache:
            self.lb_origem.configure(text="● CACHE LOCAL" + (" (vencido)" if vencido else ""),
                                     bg=AMARELO_CLARO if vencido else AZUL_CLARO, fg=E.TEXTO)
        else:
            self.lb_origem.configure(text="● API OFICIAL", bg=VERDE_CLARO, fg=E.POSITIVO)
        self.lb_quando.configure(text=f"Última atualização: {data_br(quando)}" if quando else "")
        self.lb_qtd.configure(text=f"{qtd} registro{'s' if qtd != 1 else ''}")

    def _decorrido(self) -> str:
        if self._inicio is None:
            return ""
        s = int(time.monotonic() - self._inicio)
        return f"{s // 60}:{s % 60:02d}"

    def _relogio(self):
        """Atualiza só o tempo decorrido (o percentual vem exclusivamente do processamento real)."""
        self._id_relogio = None
        if self._inicio is None or not self.winfo_exists():
            return
        self._mostrar_progresso(self._ultimo_info)
        self._id_relogio = self.after(1000, self._relogio)

    def _mostrar_progresso(self, info):
        self._ultimo_info = info
        pct = self._percentual(info.get("percentual", 0))
        pag = ""
        if info.get("pagina"):
            pag = f" · página {info['pagina']}" + (f" de {info['total_paginas']}" if info.get("total_paginas") else "")
        reg = f" · {info['registros']} registros" if info.get("registros") is not None else ""
        if info.get("analisadas") is not None:
            reg = f" · {info['analisadas']} licitações e {info.get('registros') or 0} itens analisados"
        self._status(f"{info.get('etapa', '')}{pag}{reg} · {self._decorrido()} decorrido"
                     if pct < 100 else info.get("etapa", ""))

    def buscar(self, filtros=None, forcar=False):
        """Busca com cache inteligente. forcar=False: se a mesma busca (filtros normalizados) foi concluída dentro
        da validade, mostra o resultado guardado sem consultar as APIs. “Atualizar resultados” usa forcar=True."""
        if self.tarefa is not None and self.tarefa.ativa:
            return
        if filtros is None:
            filtros, erros = self._filtros()
            if erros:
                E.erro(self, "\n".join(erros))
                return
        if self.v_portfolio.get():
            self.buscar_portfolio(filtros, forcar=forcar)
            return
        self._ultima_busca_portfolio = None
        modo = next((k for k, t in RI.MODOS if t == self.v_pesq.get()), "objeto")
        if modo != "objeto":
            self.buscar_itens(filtros, modo, forcar)
            return
        self.achados = self.res_itens = None
        self.cb_so_itens.configure(state="disabled")
        self.bt_itens.configure(state="disabled", text="📦 Itens encontrados")
        cc = D.config_cache()
        self.barra.configure(value=0)
        if cc.ativo and not forcar:
            self._progresso_visivel(True)
            self._mostrar_progresso({"etapa": "Verificando o cache local", "percentual": 0})
            c = D.consulta_cache(filtros, cc.minutos, permitir_vencido=not cc.auto_atualizar)
            if c is not None:
                self._usar_cache(c, vencido=c["vencido"])
                return
            self._progresso_visivel(False)
        D.interromper_sincronizacao_painel()   # a busca do usuário tem prioridade sobre a sincronização automática
        if not filtros.uf and not E.confirmar(
                self, "Consulta nacional", "Nenhum estado foi escolhido: a consulta será feita em todo o Brasil e pode "
                                           "levar vários minutos (milhares de registros).\n\nDeseja continuar?"):
            return
        cfg = D.configuracao()
        iniciada = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.bt_buscar.configure(state="disabled")
        self.bt_cancelar.configure(state="normal")
        self.bt_cancelar.grid(row=0, column=3, padx=(10, 0), pady=(4, 0))
        self.barra.configure(value=0)
        self._progresso_visivel(True)
        self._inicio = t0 = time.monotonic()
        self._mostrar_progresso({"etapa": "Iniciando a consulta às APIs oficiais", "percentual": 5})
        self._id_relogio = self.after(1000, self._relogio)

        def trabalho(cancelar, prog):
            cliente = R.ClienteHTTP(cancelar, cfg.timeout)
            res = R.buscar(filtros, cliente, cfg, progresso=prog)
            # gravação no SQLite em segundo plano (conexão própria desta thread): 95 % → 99 %
            if not res.cancelada:
                prog({"etapa": "Gravando no banco local", "percentual": 96, "registros": len(res.registros)})
            D.salvar_resultados(res.registros)
            D.registrar_logs(res.logs)
            cid = D.registrar_consulta(filtros, res, iniciada, int((time.monotonic() - t0) * 1000))
            if not res.cancelada:
                prog({"etapa": "Preparando a apresentação", "percentual": 99, "registros": len(res.registros)})
            return res, cid

        def ok(resultado):
            res, _ = resultado
            self.ultima = D.ultima_consulta()
            status = "cancelada" if res.cancelada else ("incompleta" if res.incompleta else "concluida")
            controles = [r["numero_controle"] for r in res.registros]
            anterior = None
            if status == "incompleta" and cc.usar_anterior:
                anterior = D.consulta_cache(filtros, cc.minutos, permitir_vencido=True)
            if anterior is not None:
                # fonte indisponível: preserva o último resultado completo e acrescenta o que foi lido agora
                controles = list(dict.fromkeys(anterior["controles"] + controles))
            locais = D.resultados_locais_parciais(filtros) if status == "incompleta" and cc.usar_anterior and anterior is None else []
            locais = [r for r in locais if r["numero_controle"] not in controles]
            controles = list(dict.fromkeys(controles + [r["numero_controle"] for r in locais]))
            self.registros = D.reavaliar(D.licitacoes_por_controle(controles), filtros)
            decorrido = self._decorrido()
            self._fim_consulta()
            self._mostrar_resultado(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), status)
            if status == "concluida":
                self._progresso_visivel(True)
                self._percentual(100)
                self._status(f"Consulta concluída em {decorrido} · {len(self.registros)} registros · resultado "
                             f"guardado no cache por {cc.minutos} min" if cc.ativo else
                             f"Consulta concluída em {decorrido} · {len(self.registros)} registros")
            elif anterior is not None:
                self._origem(True, anterior["concluida_em"], len(self.registros), anterior["vencido"])
                self._status(f"Consulta parcial: uma fonte ficou indisponível. Exibindo o último resultado completo "
                             f"({data_br(anterior['concluida_em'])}) somado aos registros lidos agora.")
            if locais:
                self.lb_origem.configure(text="API PARCIAL + CACHE LOCAL", bg=AMARELO_CLARO, fg=E.TEXTO)
                self._status("Consulta parcial: resultados oficiais e registros locais anteriores. Refine os filtros ou tente mais tarde.")
            elif status == "incompleta" and not self.registros:
                self._status("Consulta incompleta — nenhum resultado confirmado. Refine estado, modalidade ou tente mais tarde.")
            if res.avisos and (res.incompleta or res.cancelada):
                E.info(self, "A consulta terminou com avisos:\n\n• " + "\n• ".join(res.avisos[:12]) +
                       ("\n\nOs resultados exibidos podem estar incompletos." if res.incompleta and anterior is None
                        else "") +
                       ("\n\nComo a API estava indisponível, o último resultado completo guardado foi mantido."
                        if anterior is not None else ""), "Radar Licitei — consulta parcial")

        def falha(exc):
            self._fim_consulta()
            anterior = D.consulta_cache(filtros, cc.minutos, permitir_vencido=True) if cc.usar_anterior else None
            if anterior is not None:
                self._usar_cache(anterior, vencido=anterior["vencido"], sucesso=False, aviso=(
                    f"Falha na consulta ({exc}). Exibindo o último resultado completo guardado, de "
                    f"{data_br(anterior['concluida_em'])}."))
                return
            self._status(f"Falha na consulta: {exc}")
            E.erro(self, f"Não foi possível concluir a consulta:\n{exc}", "Radar Licitei")

        self.tarefa = Tarefa(self, trabalho, self._mostrar_progresso, ok, falha)

    def buscar_portfolio(self, filtros, forcar=False):
        import portfolio

        produtos = portfolio.produtos_e_servicos_radar()
        if not produtos:
            E.info(self, "Nenhum item está disponível para a busca pelo Portfólio. Ative um serviço ou complete e ative um produto.", "Radar Licitei")
            return
        self.buscar_itens(replace(filtros, palavra=""), "itens", forcar=forcar,
                          produtos_portfolio=produtos)

    def buscar_itens(self, filtros, modo, forcar=False, *, produtos_portfolio=None):
        """Pesquisa pela descrição dos ITENS (e/ou objeto): não descarta a licitação porque o objeto não cita o
        produto. Usa o termo digitado ou os produtos monitorados; listas de itens do cache quando válidas."""
        D.interromper_sincronizacao_painel()   # a busca do usuário tem prioridade sobre a sincronização automática
        palavra = filtros.palavra.strip()
        produtos = produtos_portfolio
        if produtos is None:
            produtos = [RI.produto_avulso(palavra)] if palavra else RI.produtos(somente_ativos=True)
        if not produtos:
            E.info(self, "Digite uma palavra-chave ou cadastre produtos em ⚙ Configurações do radar › Monitoramento "
                         "de itens.", "Pesquisa por itens")
            return
        maximo = RI.inteiro("itens_max_candidatas", 10, 5000)
        if not filtros.uf and not E.confirmar(
                self, "Pesquisa nacional por itens", "Nenhum estado foi escolhido: serão listadas as licitações de todo "
                f"o Brasil e lidos os itens de até {maximo} delas. Pode levar vários minutos.\n\nDeseja continuar?"):
            return
        self.bt_buscar.configure(state="disabled")
        self.bt_cancelar.configure(state="normal")
        self.bt_cancelar.grid(row=0, column=3, padx=(10, 0), pady=(4, 0))
        self.barra.configure(value=0)
        self._progresso_visivel(True)
        self._inicio = time.monotonic()
        rot = f"“{palavra}”" if palavra else f"{len(produtos)} produto(s) monitorado(s)"
        if produtos_portfolio is not None:
            self._ultima_busca_portfolio = filtros
            rot = f"{len(produtos_portfolio)} item(ns) do Portfólio"
        self._mostrar_progresso({"etapa": f"Pesquisa por itens: {rot}", "percentual": 1})
        self._id_relogio = self.after(1000, self._relogio)

        def trabalho(cancelar, prog):
            return RI.pesquisar(filtros, produtos, modo, cancelar=cancelar, progresso=prog, forcar=forcar)

        def ok(res):
            decorrido = self._decorrido()
            self._fim_consulta()
            self.res_itens, self.achados = res, res.achados
            self.cb_so_itens.configure(state="normal")
            self.registros = res.registros if produtos_portfolio is not None else res.todas
            status = "cancelada" if res.cancelada else ("incompleta" if res.incompleta else "concluida")
            self._mostrar_resultado(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), status)
            n_itens = len({(nc, a["numero_item"]) for nc, lst in res.achados.items()
                           for a in lst if a.get("numero_item")})
            self.bt_itens.configure(state="normal" if res.achados else "disabled",
                                    text=f"📦 Itens encontrados ({n_itens})")
            self._progresso_visivel(True)
            if not res.cancelada:
                self._percentual(100)
            self._status(f"{res.resumo()} · {decorrido}")
            if res.avisos and (res.incompleta or res.cancelada):
                E.info(self, "A pesquisa por itens terminou com avisos:\n\n• " + "\n• ".join(res.avisos[:10]) +
                       "\n\nO resultado pode estar incompleto.", "Radar Licitei — pesquisa por itens")

        def falha(exc):
            self._fim_consulta()
            self._status(f"Falha na pesquisa por itens: {exc}")
            E.erro(self, f"Não foi possível concluir a pesquisa por itens:\n{exc}", "Radar Licitei")

        self.tarefa = Tarefa(self, trabalho, self._mostrar_progresso, ok, falha)

    def itens_encontrados(self):
        if self.res_itens is not None:
            DialogoPesquisaItens(self, titulo="Itens encontrados — pesquisa por itens", resultado=self.res_itens,
                                 ao_abrir=lambda nc: self.painel.mostrar_detalhes(nc, aba="itens"))

    def _usar_cache(self, c, vencido=False, aviso=None, sucesso=True):
        """Resultado recuperado integralmente do banco local: 100 % depois de carregar. sucesso=False: a consulta
        às APIs falhou e o cache anterior é só um recurso (a barra não chega a 100 %)."""
        D.marcar_consulta_usada(c["id"])
        self.ultima = D.ultima_consulta()
        self.registros = c["registros"]
        if self.estados:
            self._aplicar_filtros_na_tela(c["filtros"])
        self._mostrar_resultado(c["concluida_em"], "concluida", cache=True, vencido=vencido)
        if sucesso:
            self._progresso_visivel(True)
            self._percentual(100)
        if aviso:
            self._status(aviso)
        elif vencido:
            self._status("Resultado guardado já vencido (a atualização automática está desligada). Clique em "
                         "“Atualizar resultados” para consultar as APIs agora.")
        else:
            self._status(f"Recuperado do cache local, sem consultar as APIs · válido até {c['valido_ate']:%d/%m %H:%M}")

    def _parar_relogio(self):
        if getattr(self, "_id_relogio", None):
            try:
                self.after_cancel(self._id_relogio)
            except tk.TclError:
                pass
        self._id_relogio = None

    def destroy(self):
        self._parar_relogio()
        super().destroy()

    def _fim_consulta(self):
        self._parar_relogio()
        self._inicio = None
        self.barra.configure(value=0)
        self._progresso_visivel(False)
        self.bt_cancelar.grid_remove()
        self.bt_buscar.configure(state="normal")
        self.bt_cancelar.configure(state="disabled")

    def cancelar(self):
        if self.tarefa is not None and self.tarefa.ativa:
            self.tarefa.cancelar.set()
            self._status("Cancelando com segurança… (os registros já lidos serão exibidos como resultado parcial)")

    def atualizar(self):
        """Refaz a última consulta com os mesmos filtros, ignorando o cache (dados atualizados das APIs)."""
        if self.tarefa is not None and self.tarefa.ativa:
            return
        if self._ultima_busca_portfolio is not None:
            self.buscar_portfolio(self._ultima_busca_portfolio, forcar=True)
        elif self.ultima:
            self.buscar(self.ultima["filtros"], forcar=True)
        else:
            self.buscar(forcar=True)

    def _mostrar_resultado(self, quando, status, cache=False, vencido=False):
        avisos = {"concluida": "", "incompleta": " · CONSULTA INCOMPLETA (veja os avisos)",
                  "cancelada": " · consulta cancelada (resultado parcial)"}.get(status, "")
        self.lb_fonte.configure(text=f"Dados oficiais PNCP / Compras.gov.br · consulta de {data_br(quando)}"
                                     f"{' (cache local)' if cache else ''}{avisos}")
        self._origem(cache, quando, len(self.registros), vencido)
        if status == "incompleta" and not cache:
            self.lb_origem.configure(text="API PARCIAL", bg=AMARELO_CLARO, fg=E.TEXTO)
        self._status("" if not avisos else avisos.strip(" ·"))
        self.pagina = 1
        self.atualizar_tabela()

    # ---------------------------------------------------------------- tabela
    def _linha(self, r):
        sit = R.classificar_situacao(r)
        dias = R.dias_para_encerrar(r)
        def limpo(t):
            return " ".join((t or "").split())

        edital = D.numero_edital(r)
        if r["numero_controle"] in self.favs:
            edital = f"★ {edital}"
        valor = fmt_moeda(de_db(r.get("valor_estimado")), "—")
        return (edital, limpo(r["orgao"]), limpo(r["objeto"]), valor, r["municipio"], r["uf"], sit,
                data_br(r["data_publicacao"], False), data_br(r["data_abertura"], False),
                data_br(r["data_encerramento"], False), r["modalidade"]), sit, dias

    def _rotulo_itens(self, nc) -> str:
        if self.achados is None:
            return ""
        lst = self.achados.get(nc) or []
        comparados = [a for a in lst if a.get("triagem")]
        por_item = [a for a in comparados if a.get("numero_item")]
        status = {a["triagem"] for a in por_item or comparados}
        if status:
            return next(s for s in ("Potencial", "Requer revisão", "Divergência técnica") if s in status)
        n = len({a["numero_item"] for a in lst if a.get("numero_item")})
        if n:
            return f"{n} item" + ("s" if n > 1 else "")
        return "objeto" if lst else "—"

    def _chave_ordem(self, k):
        def valor(r):
            if k == "valor":
                v = de_db(r["valor_estimado"])
                return (v is None, v or 0)
            campo = {"fav": None, "edital": "numero_compra", "publicacao": "data_publicacao",
                     "abertura": "data_abertura", "encerramento": "data_encerramento"}.get(k, k)
            if k == "fav":
                return r["numero_controle"] not in self.favs
            if k == "situacao":
                return R.classificar_situacao(r)
            if k == "itens":
                return -len((self.achados or {}).get(r["numero_controle"]) or [])
            v = r.get(campo)
            return (v is None or v == "", R.sem_acentos(str(v or "")))
        return valor

    def _ordenar(self, k):
        desc = self.ordem[0] == k and not self.ordem[1]
        self.ordem = (k, desc)
        for chave, titulo, _, _ in self.COLUNAS:
            self.tv.heading(chave, text=titulo + ((" ▼" if desc else " ▲") if chave == k else ""))
        self.atualizar_tabela()

    def _aplicar_texto(self):
        self.pagina = 1
        self.atualizar_tabela()

    def atualizar_tabela(self):
        self.favs = D.favoritos()
        t = R.sem_acentos(self.v_texto.get().strip())
        lista = self.registros
        if self.achados is not None and self.v_so_itens.get():
            lista = [r for r in lista if r["numero_controle"] in self.achados]
        if self.v_so_favs.get():
            lista = [r for r in lista if r["numero_controle"] in self.favs]
        if t:
            lista = [r for r in lista if all(p in R.sem_acentos(" ".join(str(r.get(c) or "") for c in (
                "objeto", "orgao", "municipio", "modalidade", "numero_compra", "numero_controle", "unidade")))
                                         for p in t.split())]
        lista = sorted(lista, key=self._chave_ordem(self.ordem[0]), reverse=self.ordem[1])
        self.visiveis = lista
        paginas = max(1, -(-len(lista) // POR_PAGINA))
        self.pagina = min(self.pagina, paginas)
        self._fechar_previa()
        self.tv.delete(*self.tv.get_children())
        pagina = lista[(self.pagina - 1) * POR_PAGINA:self.pagina * POR_PAGINA]
        self._linhas_radar = {r["numero_controle"]: r for r in pagina}
        for n, r in enumerate(pagina):
            valores, sit, dias = self._linha(r)
            tags = ["par" if n % 2 == 0 else "impar"]
            if sit == R.ABERTA and dias is not None and dias <= 7:
                tags = ["urgente"]
            elif sit == R.ENCERRADA:
                tags.append("encerrada")
            elif sit in ("Revogada", "Anulada", "Suspensa"):
                tags.append("cancelada")
            if self.achados and r["numero_controle"] in self.achados and tags != ["urgente"]:
                tags = ["compativel"]
            self.tv.insert("", "end", iid=r["numero_controle"], values=valores, tags=tags)
        self.lb_contagem.configure(text=f"{len(lista)} de {len(self.registros)} licitações")
        self._montar_pager(paginas)
        self._atualizar_cards()

    def _montar_pager(self, paginas):
        for w in self.pager.winfo_children():
            w.destroy()
        if paginas <= 1:
            return

        def ir(p):
            self.pagina = max(1, min(paginas, p))
            self.atualizar_tabela()

        ttk.Button(self.pager, text="‹", width=2, command=lambda: ir(self.pagina - 1)).pack(side="left", padx=2)
        ini = max(1, min(self.pagina - 2, paginas - 4))
        for p in range(ini, min(paginas, ini + 4) + 1):
            ttk.Button(self.pager, text=str(p), width=2, style="Accent.TButton" if p == self.pagina else "TButton",
                       command=lambda p=p: ir(p)).pack(side="left", padx=2)
        ttk.Button(self.pager, text="›", width=2, command=lambda: ir(self.pagina + 1)).pack(side="left", padx=2)

    def _atualizar_cards(self):
        regs = self.registros
        abertas = [r for r in regs if R.classificar_situacao(r) == R.ABERTA]
        prox = [r for r in abertas if (R.dias_para_encerrar(r) or 99) <= 7]
        total = sum((de_db(r["valor_estimado"]) or Decimal(0) for r in regs), Decimal(0))
        sem_valor = sum(1 for r in regs if r["valor_estimado"] is None)
        self.cards["total"]["valor"].configure(text=str(len(regs)))
        self.cards["total"]["sub"].configure(text=f"{len(abertas)} abertas para propostas")
        self.cards["prazo"]["valor"].configure(text=str(len(prox)))
        self.cards["prazo"]["sub"].configure(text="prazo de propostas até 7 dias")
        self.cards["valor"]["valor"].configure(text=moeda_curta(total) if regs else "—")
        self.cards["valor"]["sub"].configure(text=f"{fmt_moeda(total)}" + (f" · {sem_valor} sem valor (sigiloso)"
                                                                            if sem_valor else ""))
        self.cards["fav"]["valor"].configure(text=str(len(self.favs)))
        self.bt_favs.configure(text=f"Favoritas ({len(self.favs)})")
        self.cards["fav"]["sub"].configure(text=f"{sum(1 for r in regs if r['numero_controle'] in self.favs)} "
                                                "nesta consulta")

    def _fechar_previa(self, evento=None):
        self._previa_iid = ""
        if self._previa_timer is not None:
            self.tv.after_cancel(self._previa_timer)
            self._previa_timer = None
        if self._previa is not None:
            self._previa.destroy()
            self._previa = None

    def _agendar_previa(self, e):
        iid = self.tv.identify_row(e.y) if self.tv.identify_region(e.x, e.y) == "cell" else ""
        if iid == self._previa_iid:
            return
        self._fechar_previa()
        if iid:
            self._previa_iid = iid
            self._previa_timer = self.tv.after(420, lambda: self._mostrar_previa(iid))

    def _mostrar_previa(self, iid):
        self._previa_timer = None
        x, y = self.tv.winfo_pointerxy()
        if self.tv.identify_row(y - self.tv.winfo_rooty()) != iid:
            return
        r = self._linhas_radar.get(iid)
        if not r:
            return
        janela = self._previa = tk.Toplevel(self.tv)
        janela.overrideredirect(True)
        janela.transient(self.winfo_toplevel())
        janela.bind("<Enter>", self._fechar_previa)
        corpo = ttk.Frame(janela, padding=12, relief="solid", borderwidth=1)
        corpo.pack()
        ttk.Label(corpo, text=f"{D.numero_edital(r)}  ·  {R.classificar_situacao(r)}",
                  font=E.F_NEGRITO, wraplength=460).pack(anchor="w")
        ttk.Label(corpo, text=f"{r['orgao']} · {r['municipio']}/{r['uf']} · {r['modalidade']}",
                  wraplength=460).pack(anchor="w", pady=(4, 6))
        objeto = " ".join((r.get("objeto") or "").split())
        if len(objeto) > 820:
            objeto = objeto[:820].rsplit(" ", 1)[0] + "…"
        ttk.Label(corpo, text=objeto, wraplength=460, justify="left").pack(anchor="w")
        prazos = (f"Publicação  {data_br(r.get('data_publicacao'), False)}\n"
                  f"Abertura  {data_br(r.get('data_abertura'))}    Encerramento  {data_br(r.get('data_encerramento'))}\n"
                  f"Valor estimado  {fmt_moeda(de_db(r.get('valor_estimado')), 'Sigiloso/-')}    Fonte  {r.get('fonte') or '-'}")
        ttk.Label(corpo, text=prazos, wraplength=460, justify="left").pack(anchor="w", pady=(6, 0))
        itens = self._rotulo_itens(iid)
        if itens and itens != "-":
            ttk.Label(corpo, text=f"Itens compatíveis  {itens}", wraplength=460).pack(anchor="w")
        ttk.Label(corpo, text="Duplo clique para abrir os detalhes", style="Suave.TLabel").pack(anchor="w", pady=(6, 0))
        janela.update_idletasks()
        largura, altura = janela.winfo_reqwidth(), janela.winfo_reqheight()
        direita = self.tv.winfo_vrootx() + self.tv.winfo_vrootwidth()
        inferior = self.tv.winfo_vrooty() + self.tv.winfo_vrootheight()
        px = min(x + 14, direita - largura)
        py = y + 18 if y + 18 + altura <= inferior else y - altura - 12
        janela.geometry(f"{px:+d}{py:+d}")

    def _menu_contexto(self, e):
        iid = self.tv.identify_row(e.y)
        if not iid:
            return
        self.tv.selection_set(iid)
        reg = next((r for r in self.registros if r["numero_controle"] == iid), {})
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Visualizar detalhes", command=self.visualizar)
        m.add_command(label="Copiar para cotação…", command=self.importar)
        m.add_command(label="Abrir portal oficial (PNCP)", command=lambda: abrir_link(R.link_portal(reg)))
        if reg.get("link_origem"):
            m.add_command(label="Abrir sistema de origem", command=lambda: abrir_link(reg["link_origem"]))
        m.add_command(label="Favoritar / desfavoritar", command=lambda: (D.alternar_favorito(iid),
                                                                         self.atualizar_tabela()))
        m.add_command(label="Copiar número de controle PNCP",
                      command=lambda: (self.clipboard_clear(), self.clipboard_append(iid)))
        m.tk_popup(e.x_root, e.y_root)

    def mostrar_favoritas(self):
        """Lista TODAS as licitações favoritas guardadas (independe da última busca)."""
        self.achados = None
        self.v_so_favs.set(False)
        self.registros = D.lista_favoritos()
        self._origem(True, None, len(self.registros))
        self.lb_fonte.configure(text="Exibindo as licitações favoritas (cache local). Selecione uma e clique em "
                                     "“Copiar para cotação”." if self.registros else
                                "Nenhuma favorita ainda: clique na ☆ da primeira coluna para favoritar.")
        self.pagina = 1
        self.atualizar_tabela()

    # ---------------------------------------------------------------- ações
    def _selecionado(self):
        sel = self.tv.selection()
        if not sel:
            E.info(self, "Selecione uma licitação na tabela.")
            return None
        return sel[0]

    def visualizar(self):
        nc = self._selecionado()
        if nc:
            self.painel.mostrar_detalhes(nc)

    def importar(self):
        nc = self._selecionado()
        if nc:
            self.painel.mostrar_importacao(nc)

    def analisar(self):
        nc = self._selecionado()
        if nc:
            self.painel.mostrar_detalhes(nc, aba="ia", analisar=True)

    def exportar(self):
        if not self.visiveis:
            E.info(self, "Não há resultados para exportar.")
            return
        os.makedirs(database.EXPORT_DIR, exist_ok=True)
        caminho = filedialog.asksaveasfilename(
            parent=self, title="Exportar resultados do Radar", defaultextension=".xlsx",
            initialdir=database.EXPORT_DIR, initialfile=f"radar_licitei_{datetime.now():%Y%m%d_%H%M}.xlsx",
            filetypes=[("Planilha Excel", "*.xlsx")])
        if not caminho:
            return
        try:
            exportar_excel(self.visiveis, caminho, self.favs, self.lb_fonte.cget("text"))
        except OSError as exc:
            E.erro(self, f"Não foi possível gravar a planilha:\n{exc}")
            return
        if E.confirmar(self, "Exportar Excel", f"Planilha gravada:\n{caminho}\n\nDeseja abri-la agora?"):
            E.abrir_no_sistema(caminho)


def exportar_excel(registros, caminho, favs=frozenset(), legenda=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = "Radar Licitei"
    cab = ["Favorita", "Edital", "Nº de controle PNCP", "ID Compras.gov.br", "Órgão", "Unidade", "Objeto", "Município",
           "UF", "Modalidade", "Valor estimado (R$)", "Publicação", "Abertura das propostas",
           "Encerramento das propostas", "Situação", "Fonte", "Portal oficial"]
    ws.append(["Radar Licitei — " + legenda])
    ws.append(cab)
    for c in range(1, len(cab) + 1):
        cel = ws.cell(row=2, column=c)
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor="142D3B")
        cel.alignment = Alignment(vertical="center", wrap_text=True)
    for r in registros:
        v = de_db(r["valor_estimado"])

        def dt(s):
            try:
                return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S") if s else None
            except ValueError:
                return s
        ws.append(["Sim" if r["numero_controle"] in favs else "", D.numero_edital(r), r["numero_controle"],
                   r["id_compras"], r["orgao"], r["unidade"], r["objeto"], r["municipio"], r["uf"], r["modalidade"],
                   float(v) if v is not None else None, dt(r["data_publicacao"]), dt(r["data_abertura"]),
                   dt(r["data_encerramento"]), R.classificar_situacao(r), r["fonte"], R.link_portal(r)])
    larguras = [9, 16, 30, 20, 40, 32, 70, 20, 5, 24, 18, 17, 20, 20, 16, 22, 50]
    for i, w in enumerate(larguras, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=3):
        row[10].number_format = '#,##0.00'
        for c in (11, 12, 13):
            row[c].number_format = "dd/mm/yyyy hh:mm"
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = f"A2:{get_column_letter(len(cab))}{ws.max_row}"
    creditos.propriedades_excel(wb, "Radar Licitei")
    wb.save(caminho)


# ==========================================================================
# Tela 2 — Detalhes da licitação
# ==========================================================================

class DialogoDestinoPDF(simpledialog.Dialog):
    """Seleção explícita de destinatário ativo; cancelar não gera nem enfileira um PDF."""

    def __init__(self, pai, contatos):
        self.contatos = contatos
        super().__init__(pai, title="Enviar PDF pelo WhatsApp")

    def body(self, master):
        ttk.Label(master, text="Enviar resumo da licitação em PDF", font=E.F_TITULO).pack(anchor="w")
        ttk.Label(master, text="O PDF contém dados públicos do edital, itens e documentos consultados. "
                  "O envio será registrado na fila do WhatsApp.", wraplength=420, justify="left").pack(
            anchor="w", pady=(6, 12))
        ttk.Label(master, text="Destinatário autorizado").pack(anchor="w")
        self.combo = ttk.Combobox(master, state="readonly", width=42, values=[
            f"{c.get('nome') or 'Contato'} — {c['numero']}" for c in self.contatos])
        self.combo.pack(fill="x", pady=(3, 4))
        return self.combo

    def buttonbox(self):
        box = ttk.Frame(self, padding=(8, 4))
        ttk.Button(box, text="Cancelar", command=self.cancel).pack(side="right", padx=(6, 0))
        ttk.Button(box, text="Gerar e enfileirar PDF", style="Accent.TButton", command=self.ok).pack(side="right")
        box.pack(fill="x")
        self.bind("<Escape>", self.cancel)
        self.bind("<Return>", self.ok)

    def validate(self):
        if self.combo.current() < 0:
            E.info(self, "Selecione o destinatário antes de continuar.", "WhatsApp")
            return False
        return True

    def apply(self):
        self.result = self.contatos[self.combo.current()]


class TelaDetalhes(ttk.Frame):
    def __init__(self, painel: PainelRadar, nc, aba="visao", analisar=False):
        super().__init__(painel)
        self.painel = painel
        self.nc = nc
        self.reg = D.obter_licitacao(nc) or {}
        self.itens = D.itens(nc)
        self.docs = D.documentos(nc)
        self.match = self._correspondencias()
        self.tarefa = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self._montar()
        self._preencher()
        self.nb.select({"visao": 0, "itens": 1, "docs": 2, "documentos": 2, "ia": 3}.get(aba, 0))
        self._modo_compacto = None
        self._modo_acoes = None
        self.bind("<Configure>", self._adaptar, add="+")
        self._atualizar_prazo()
        if self.reg.get("detalhes_em"):
            self.lb_status.configure(text=f"Itens e documentos consultados em {data_br(self.reg['detalhes_em'])}.")
        # itens e documentos guardados no sistema: só consulta o PNCP se nunca consultou ou se a validade do
        # cache venceu (e ainda falta algo); “Recarregar itens e documentos” sempre consulta
        if (not self.itens or not self.docs) and not D.detalhes_recentes(self.reg):
            self.after(50, self.carregar_oficiais)
        if analisar:
            self.after(120, self.analisar)

    def _montar(self):
        topo = ttk.Frame(self, padding=(8, 5, 8, 0))
        topo.grid(row=0, column=0, sticky="ew")
        topo.columnconfigure(0, weight=1)
        ttk.Label(topo, text="Radar Licitei  ›  Detalhes do edital", style="Suave.TLabel").grid(
            row=0, column=0, sticky="w")
        self.bt_fav = ttk.Button(topo, command=self.alternar_favorito)
        self.bt_fav.grid(row=0, column=1, rowspan=2, sticky="ne", padx=(8, 0))
        linha = ttk.Frame(topo)
        linha.grid(row=1, column=0, sticky="ew", pady=(3, 0))
        self.lb_titulo = ttk.Label(linha, font=(E.FONTE, 19, "bold"), justify="left")
        self.lb_titulo.pack(side="left", fill="x")
        self.lb_situacao = tk.Label(linha, font=E.F_NEGRITO, padx=9, pady=3)
        self.lb_situacao.pack(side="left", padx=(10, 0))
        self.lb_subtitulo = ttk.Label(topo, style="Suave.TLabel", justify="left")
        self.lb_subtitulo.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(1, 4))
        self.lb_subtitulo.bind("<Configure>", lambda e: self.lb_subtitulo.configure(wraplength=max(100, e.width-2)))

        self.faixa_resumo = ttk.Frame(self, padding=(8, 0))
        self.faixa_resumo.grid(row=1, column=0, sticky="ew", pady=(5, 8))
        self.resumo, self.cartoes_resumo, self.sub_resumo = {}, [], {}
        for titulo, icone, cor, fundo, sub in (
            ("Valor estimado", "R$", E.VERDE_PETROLEO, VERDE_CLARO, "Valor publicado pela fonte oficial"),
            ("Encerramento das propostas", "◷", "#98650A", E.FUNDO_PENDENTE, "Prazo oficial"),
            ("Local", "⌖", E.VERDE_PETROLEO, VERDE_CLARO, "Município / UF"),
            ("Itens / Documentos", "▤", E.VERDE_PETROLEO, VERDE_CLARO, "Registros disponíveis"),
        ):
            c = cartao(self.faixa_resumo, titulo, icone, cor, fundo)
            self.cartoes_resumo.append(c["frame"])
            self.resumo[titulo], self.sub_resumo[titulo] = c["valor"], c["sub"]
            c["sub"].configure(text=sub)
            # Evita texto cortado em municípios/valores longos.
            c["frame"].bind("<Configure>", lambda e, c=c: (
                c["valor"].configure(wraplength=max(75, e.width-58), justify="left"),
                c["sub"].configure(wraplength=max(75, e.width-58), justify="left")))
        self._organizar_cartoes(4)
        self._rotulo_fav()

        # ---- abas
        st = ttk.Style(self)
        st.configure("Radar.TNotebook.Tab", padding=(12, 6), font=(E.FONTE, 10))
        st.map("Radar.TNotebook.Tab", background=[("selected", E.VERDE_PETROLEO)],
               foreground=[("selected", E.BRANCO)])
        self.nb = ttk.Notebook(self, style="Radar.TNotebook")
        self.nb.grid(row=3, column=0, sticky="nsew")
        self.ab_visao = ttk.Frame(self.nb, style="Branco.TFrame", padding=6)
        self.ab_itens = ttk.Frame(self.nb, style="Branco.TFrame", padding=4)
        self.ab_docs = ttk.Frame(self.nb, style="Branco.TFrame", padding=4)
        self.ab_ia = ttk.Frame(self.nb, style="Branco.TFrame", padding=4)
        self.nb.add(self.ab_visao, text="ⓘ  Visão geral")
        self.nb.add(self.ab_itens, text="☰  Itens")
        self.nb.add(self.ab_docs, text="▤  Documentos")
        self.nb.add(self.ab_ia, text="✦  Análise IA")

        visao = E.QuadroRolavel(self.ab_visao, fundo=E.FUNDO, horizontal=False)
        visao.pack(fill="both", expand=True)
        self.visao = visao.interior
        self.visao.configure(style="TFrame", padding=(4, 6))
        self.visao.bind("<Configure>", self._adaptar_visao, add="+")

        # itens
        self.ab_itens.columnconfigure(0, weight=1)
        self.ab_itens.rowconfigure(0, weight=1)
        q, self.tv_itens = E.tabela_com_rolagem(self.ab_itens, (
            ("item", "Item", 56, "center"), ("lote", "Lote", 56, "center"), ("desc", "Descrição do produto ou serviço",
                                                                             340, "w"),
            ("un", "Unidade", 80, "center"), ("qtd", "Quantidade", 90, "e"), ("vu", "Valor unitário", 120, "e"),
            ("vt", "Valor total", 130, "e"), ("cat", "Catálogo", 90, "center"), ("crit", "Critério", 130, "w"),
            ("tipo", "Tipo", 80, "center"), ("prod", "Produto monitorado", 160, "w")), alturas=7)
        self.tv_itens.column("desc", stretch=True)
        self.tv_itens.configure(displaycolumns=("item", "desc", "un", "qtd", "vu", "vt", "lote", "cat", "crit", "tipo", "prod"))
        self.tv_itens.tag_configure("compativel", background=E.FUNDO_POSITIVO, font=E.F_NEGRITO)
        q.grid(row=0, column=0, sticky="nsew")
        tot = tk.Frame(self.ab_itens, bg=VERDE_CLARO)
        tot.grid(row=1, column=0, sticky="ew", pady=(4, 0))
        self.lb_total_itens = tk.Label(tot, text="", font=(E.FONTE, 11, "bold"), bg=VERDE_CLARO, fg=E.TEXTO)
        self.lb_total_itens.pack(side="right", padx=8, pady=2)
        tk.Label(tot, text="Valores estimados pelo órgão (teto de referência) — não são custos de aquisição.",
                 font=E.F_PEQUENA, bg=VERDE_CLARO, fg=E.TEXTO_SUAVE).pack(side="left", padx=12)
        bi = ttk.Frame(self.ab_itens, style="Branco.TFrame")
        bi.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        bi.columnconfigure(0, weight=1)
        self.lb_match = tk.Label(bi, text="", font=E.F_PEQUENA, bg=E.BRANCO, fg=E.POSITIVO,
                                 anchor="w", justify="left")
        self.lb_match.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
        self.lb_match.bind("<Configure>", lambda e: self.lb_match.configure(wraplength=max(100, e.width-4)))
        ttk.Button(bi, text="Importar itens selecionados", command=lambda: self.importar_itens(False)).grid(
            row=1, column=0, sticky="e", padx=(0, 6))
        self.bt_imp_comp = ttk.Button(bi, text="⭳ Importar itens compatíveis", style="Accent.TButton",
                                      command=lambda: self.importar_itens(True))
        self.bt_imp_comp.grid(row=1, column=1, sticky="e")
        self.tv_itens.configure(selectmode="extended")

        # documentos
        self.ab_docs.columnconfigure(0, weight=1)
        self.ab_docs.rowconfigure(0, weight=1)
        q, self.tv_docs = E.tabela_com_rolagem(self.ab_docs, (
            ("seq", "Nº", 44, "center"), ("titulo", "Título", 360, "w"), ("tipo", "Tipo", 170, "w"),
            ("pub", "Publicado em", 130, "center"), ("local", "Arquivo local", 380, "w")), alturas=7)
        self.tv_docs.column("local", stretch=True)
        self.tv_docs.bind("<Double-1>", lambda e: self.abrir_documento())
        q.grid(row=0, column=0, sticky="nsew")
        bd = ttk.Frame(self.ab_docs, style="Branco.TFrame")
        bd.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.botoes_docs = [
            ttk.Button(bd, text="Baixar selecionado", command=lambda: self.baixar(somente_selecionado=True)),
            ttk.Button(bd, text="Baixar todos", command=self.baixar),
            ttk.Button(bd, text="Abrir arquivo", command=self.abrir_documento),
            ttk.Button(bd, text="Abrir pasta", command=self.abrir_pasta),
            ttk.Button(bd, text="Recarregar itens e documentos", command=lambda: self.carregar_oficiais(True)),
        ]
        for i, botao in enumerate(self.botoes_docs):
            botao.grid(row=0, column=i, sticky="w", padx=(0, 5), pady=2)
        bd.bind("<Configure>", self._adaptar_docs, add="+")

        # análise IA
        self.ab_ia.columnconfigure(0, weight=1)
        self.ab_ia.rowconfigure(1, weight=1)
        bi = ttk.Frame(self.ab_ia, style="Branco.TFrame")
        bi.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        orientacao = ttk.Label(bi, text="A IA interpreta o edital (requisitos, documentos, prazos, pagamento, garantias, riscos). "
                           "Baixe o edital antes para que o texto seja lido. Nenhum preço ou lance é definido.",
                  style="SuaveBranco.TLabel", justify="left")
        orientacao.pack(fill="x")
        orientacao.bind("<Configure>", lambda e: orientacao.configure(wraplength=max(100, e.width-4)))
        self.txt_ia = tk.Text(self.ab_ia, wrap="word", font=E.F_NORMAL, relief="flat", bg=E.BRANCO, height=8)
        sb = ttk.Scrollbar(self.ab_ia, orient="vertical", command=self.txt_ia.yview)
        self.txt_ia.configure(yscrollcommand=sb.set)
        self.txt_ia.grid(row=1, column=0, sticky="nsew")
        sb.grid(row=1, column=1, sticky="ns")

        # Rodapé fixo, separado das abas roláveis.
        rod = ttk.Frame(self, padding=(8, 3, 8, 2))
        rod.grid(row=5, column=0, sticky="ew")
        rod.columnconfigure(0, weight=1)
        ttk.Separator(rod).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        self.lb_status = tk.Label(rod, text="", bg=E.FUNDO, fg=E.TEXTO_SUAVE,
                                  font=E.F_PEQUENA, anchor="w", justify="left")
        self.lb_status.grid(row=1, column=0, sticky="ew", pady=(0, 3))
        self.lb_status.bind("<Configure>", lambda e: self.lb_status.configure(wraplength=max(100, e.width-4)))
        self.barra = ttk.Progressbar(rod, mode="indeterminate", length=120)
        self.acoes = ttk.Frame(rod)
        self.acoes.grid(row=2, column=0, columnspan=2, sticky="ew")
        self.acoes.columnconfigure(0, weight=1)
        self.acoes_esq = ttk.Frame(self.acoes)
        self.acoes_dir = ttk.Frame(self.acoes)
        self.bt_voltar = ttk.Button(self.acoes_esq, text="←  Voltar", command=self.painel.voltar_detalhes)
        self.bt_voltar.pack(side="left", padx=(0, 5))
        self.bt_portal = ttk.Button(self.acoes_esq, text="Abrir portal oficial", command=self.abrir_portal)
        self.bt_portal.pack(side="left")
        self.bt_baixar = ttk.Button(self.acoes_dir, text="Baixar anexos", command=self.baixar)
        self.bt_whatsapp = ttk.Button(self.acoes_dir, text="Enviar PDF pelo WhatsApp", command=self.enviar_pdf_whatsapp)
        self.bt_ia = ttk.Button(self.acoes_dir, text="Analisar com IA", command=self.analisar)
        self.bt_cotar = ttk.Button(self.acoes_dir, text="Copiar para cotação", style="Accent.TButton",
                                 command=lambda: self.painel.mostrar_importacao(self.nc))
        self.botoes_acoes = (self.bt_baixar, self.bt_whatsapp, self.bt_ia, self.bt_cotar)
        for i, bt in enumerate(self.botoes_acoes):
            bt.grid(row=0, column=i, padx=(5, 0), sticky="ew")
        self.acoes_esq.grid(row=0, column=0, sticky="w")
        self.acoes_dir.grid(row=0, column=1, sticky="e")

    def _organizar_cartoes(self, colunas):
        for i in range(4):
            self.faixa_resumo.columnconfigure(i, weight=int(i < colunas), uniform="resumo" if i < colunas else "")
        for i, frame in enumerate(self.cartoes_resumo):
            frame.grid(row=i//colunas, column=i%colunas, sticky="nsew", padx=(0, 8 if i%colunas < colunas-1 else 0),
                       pady=(0, 5 if i//colunas == 0 and colunas == 2 else 0))

    def _adaptar(self, evento):
        if evento.widget is not self or evento.width < 2:
            return
        largura = evento.width
        compacto = largura < 960
        self.lb_titulo.configure(wraplength=max(140, largura-300), font=(E.FONTE, 17 if compacto else 19, "bold"))
        if compacto != self._modo_compacto:
            self._modo_compacto = compacto
            self._organizar_cartoes(2 if compacto else 4)
        largura_dir = sum(bt.winfo_reqwidth()+5 for bt in self.botoes_acoes)
        lado_a_lado = largura >= self.acoes_esq.winfo_reqwidth() + largura_dir + 35
        colunas_acoes = 4 if largura >= largura_dir+30 else 2
        modo = (lado_a_lado, colunas_acoes)
        if self._modo_acoes != modo:
            self._modo_acoes = modo
            self.acoes_dir.grid(row=0 if lado_a_lado else 1, column=1 if lado_a_lado else 0,
                                sticky="e", pady=(0 if lado_a_lado else 4, 0))
            for i, bt in enumerate(self.botoes_acoes):
                bt.grid(row=i//colunas_acoes, column=i%colunas_acoes, pady=2 if colunas_acoes == 2 else 0)
        self._adaptar_visao()

    def _adaptar_docs(self, evento):
        if evento.width < 2:
            return
        colunas = 3 if evento.width < 850 else 5
        for n, bt in enumerate(self.botoes_docs):
            bt.grid(row=n//colunas, column=n%colunas)

    def _adaptar_visao(self, _evento=None):
        if not hasattr(self, "principal"):
            return
        empilhar = 1 < self.visao.winfo_width() < 680
        if getattr(self, "_visao_empilhada", None) == empilhar:
            return
        self._visao_empilhada = empilhar
        self.visao.columnconfigure(0, weight=2, uniform="visao" if not empilhar else "")
        self.visao.columnconfigure(1, weight=0 if empilhar else 1, uniform="" if empilhar else "visao")
        self.principal.grid(row=0, column=0, sticky="nsew", padx=(0, 0 if empilhar else 12))
        self.dados.grid(row=1 if empilhar else 0, column=0 if empilhar else 1, sticky="new",
                        pady=(10 if empilhar else 0, 0))

    def _atualizar_resumo_contagem(self):
        ni, nd = len(self.itens), len(self.docs)
        self.resumo["Itens / Documentos"].configure(
            text=f"{ni} {'item' if ni == 1 else 'itens'} · {nd} {'doc.' if nd == 1 else 'docs.'}")
        baixados = sum(os.path.isfile(d.get("arquivo_local") or "") for d in self.docs)
        self.sub_resumo["Itens / Documentos"].configure(text=f"{baixados} de {nd} documentos baixados")

    def _atualizar_prazo(self):
        if not self.winfo_exists():
            return
        situacao = R.classificar_situacao(self.reg) if self.reg else "—"
        cor, fundo = (E.POSITIVO, E.FUNDO_POSITIVO) if situacao == R.ABERTA else (
            (E.NEGATIVO, E.FUNDO_NEGATIVO) if situacao in (R.ENCERRADA, "Revogada", "Anulada") else
            (E.TEXTO_SUAVE, E.FUNDO_PENDENTE))
        self.lb_situacao.configure(text=situacao, fg=cor, bg=fundo)
        dias = R.dias_para_encerrar(self.reg)
        if situacao == R.ABERTA and dias is not None:
            texto = "Menos de 24 h restantes" if dias < 1 else f"Restam {int(dias)} dia(s)"
            self.resumo["Encerramento das propostas"].configure(fg="#98650A" if dias < 1 else E.TEXTO)
        else:
            texto = situacao
            self.resumo["Encerramento das propostas"].configure(fg=E.NEGATIVO if situacao == R.ENCERRADA else E.TEXTO)
        self.sub_resumo["Encerramento das propostas"].configure(text=texto)
        E.agendar(self, 60000, self._atualizar_prazo)

    def abrir_portal(self):
        url = R.link_portal(self.reg) or self.reg.get("link_origem") or ""
        try:
            partes = urlsplit(url)
            valido = partes.scheme in ("http", "https") and bool(partes.netloc)
        except ValueError:
            valido = False
        if not valido:
            E.info(self, "O endereço do portal oficial não está disponível para esta contratação.")
            return
        abrir_link(url)

    def _preencher(self):
        r = self.reg
        edital = D.numero_edital(r) if r else self.nc
        self.lb_titulo.configure(text=edital)
        self.lb_subtitulo.configure(text=f"{r.get('modalidade') or 'Contratação'}  ·  {r.get('orgao') or '—'}")
        self.resumo["Valor estimado"].configure(text=fmt_moeda(de_db(r.get("valor_estimado")), "Não informado"))
        self.resumo["Encerramento das propostas"].configure(text=data_br(r.get("data_encerramento")))
        self.resumo["Local"].configure(text=f"{r.get('municipio') or '—'}/{r.get('uf') or '—'}")

        for widget in self.visao.winfo_children():
            widget.destroy()
        def secao(pai):
            borda = tk.Frame(pai, bg=E.BRANCO, highlightthickness=1, highlightbackground=E.BORDA)
            interior = ttk.Frame(borda, style="Branco.TFrame", padding=12)
            interior.pack(fill="both", expand=True)
            return borda, interior

        self.principal = ttk.Frame(self.visao)
        self.dados, dados = secao(self.visao)
        obj_borda, principal = secao(self.principal)
        obj_borda.pack(fill="x")
        prazo_borda, cronograma = secao(self.principal)
        prazo_borda.pack(fill="x", pady=(10, 0))
        self._visao_empilhada = None
        self._adaptar_visao()

        def campo(pai, titulo, valor):
            ttk.Label(pai, text=titulo, style="SuaveBranco.TLabel").pack(anchor="w", pady=(8, 1))
            lb = ttk.Label(pai, text=str(valor if valor not in (None, "") else "—"), justify="left", style="Branco.TLabel")
            lb.pack(fill="x")
            lb.bind("<Configure>", lambda e: lb.configure(wraplength=max(80, e.width - 2)))

        def titulo(pai, texto):
            tk.Label(pai, text=texto, font=(E.FONTE, 12, "bold"), bg=E.BRANCO, fg=E.AZUL_PETROLEO).pack(anchor="w")

        titulo(principal, "Objeto da contratação")
        objeto = ttk.Label(principal, text=r.get("objeto") or "—", justify="left", style="Branco.TLabel")
        objeto.pack(fill="x", pady=(8, 2))
        objeto.bind("<Configure>", lambda e: objeto.configure(wraplength=max(80, e.width - 2)))

        titulo(cronograma, "Cronograma da licitação")
        etapas = ttk.Frame(cronograma, style="Branco.TFrame")
        etapas.pack(fill="x", pady=(10, 0))
        for i, (nome, chave) in enumerate((
            ("Publicação", "data_publicacao"), ("Abertura de propostas", "data_abertura"),
            ("Encerramento", "data_encerramento"),
        )):
            etapas.columnconfigure(i, weight=1, uniform="etapas")
            f = tk.Frame(etapas, bg=E.BRANCO)
            f.grid(row=0, column=i, sticky="nsew", padx=(0, 6 if i < 2 else 0))
            cor = E.VERDE_PETROLEO if i < 2 else "#98650A"
            tk.Frame(f, bg=cor, height=3).pack(fill="x", pady=(0, 6))
            lb = tk.Label(f, text=nome, bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA,
                          anchor="w", justify="left")
            lb.pack(fill="x")
            dt = tk.Label(f, text=data_br(r.get(chave)), bg=E.BRANCO, fg=E.TEXTO, font=E.F_NEGRITO,
                          anchor="w", justify="left")
            dt.pack(fill="x", pady=(3, 0))
            f.bind("<Configure>", lambda e, a=lb, b=dt: (
                a.configure(wraplength=max(50, e.width-2)), b.configure(wraplength=max(50, e.width-2))))

        titulo(dados, "Dados do edital")
        campo(dados, "Número PNCP", r.get("numero_controle"))
        campo(dados, "Unidade compradora", r.get("unidade"))
        campo(dados, "Modo de disputa", r.get("modo_disputa"))
        campo(dados, "Fonte", r.get("fonte"))
        extras = ttk.Frame(dados, style="Branco.TFrame")
        for titulo, valor in (
            ("ID Compras.gov.br", r.get("id_compras")), ("Número da compra", r.get("numero_compra")),
            ("Processo", r.get("processo")), ("Código IBGE", r.get("codigo_ibge")),
            ("Instrumento convocatório", r.get("instrumento")), ("Amparo legal", r.get("amparo_legal")),
            ("Registro de preços (SRP)", {1: "Sim", 0: "Não"}.get(r.get("srp"))),
            ("Situação no PNCP", r.get("situacao_nome")), ("Portal oficial", R.link_portal(r)),
            ("Sistema de origem", r.get("link_origem")), ("Informação complementar", r.get("informacao_complementar")),
        ):
            campo(extras, titulo, valor)
        copias = D.copias_existentes(self.nc)
        if copias:
            campo(extras, "Cotações vinculadas", " · ".join(
                f"{c['numero']} ({data_br(c['criado_em'])}, {c['itens']} itens)" for c in copias))
        elif r.get("licitacao_id"):
            campo(extras, "Licitação interna vinculada", r["licitacao_id"])

        def alternar_extras():
            if extras.winfo_manager():
                extras.pack_forget()
                botao.configure(text="Ver dados complementares")
            else:
                extras.pack(fill="x")
                botao.configure(text="Recolher dados complementares")

        botao = ttk.Button(dados, text="Ver dados complementares", command=alternar_extras)
        botao.pack(anchor="w", pady=(12, 0))
        self._preencher_itens()
        self._preencher_docs()
        self._mostrar_analise(D.analise(self.nc))

    def _correspondencias(self) -> dict:
        """numero_item -> produtos monitorados compatíveis (gravados pela pesquisa/monitoramento por itens)."""
        m = {}
        for c in RI.correspondencias(self.nc):
            if c.get("numero_item"):
                m.setdefault(c["numero_item"], []).append(c["produto"])
        return m

    def _preencher_itens(self):
        self.match = self._correspondencias()
        self.tv_itens.delete(*self.tv_itens.get_children())
        for n, i in enumerate(self.itens):
            prods = self.match.get(i["numero_item"]) or []
            self.tv_itens.insert("", "end", iid=str(i["numero_item"]), values=(
                f"{i['numero_item']:02d}", i.get("lote") or "", i["descricao"], i["unidade"],
                fmt_qtd(de_db(i["quantidade"])), fmt_moeda(de_db(i["valor_unitario"]), "Sigiloso"),
                fmt_moeda(de_db(i["valor_total"]), "Sigiloso"), i.get("catalogo_codigo") or "",
                i.get("criterio_julgamento") or "", i.get("material_servico") or "",
                ("✔ " + ", ".join(sorted(set(prods)))) if prods else ""),
                tags=("compativel",) if prods else ("par" if n % 2 == 0 else "impar",))
        comp = sum(1 for i in self.itens if i["numero_item"] in self.match)
        primeiro = next((str(i["numero_item"]) for i in self.itens if i["numero_item"] in self.match), None)
        if primeiro:
            self.tv_itens.see(primeiro)                  # leva a tabela até o 1º item compatível
        self.lb_match.configure(text=f"✔ {comp} item(ns) compatível(is) com os produtos monitorados (destacados)"
                                if comp else "Nenhum item compatível registrado pelo monitoramento de itens.")
        self.bt_imp_comp.configure(state="normal" if comp else "disabled")
        self.nb.tab(1, text=f"☰  Itens ({len(self.itens)})" + (f" · ✔ {comp}" if comp else ""))
        tot = R.total_itens(self.itens)
        self.lb_total_itens.configure(text=f"Total   {fmt_moeda(tot)}" if tot is not None else "Total   —")
        self._atualizar_resumo_contagem()

    def _rotulo_fav(self):
        self.bt_fav.configure(text="★  Favorita" if self.nc in D.favoritos() else "☆  Favoritar")

    def alternar_favorito(self):
        D.alternar_favorito(self.nc)
        self._rotulo_fav()

    def importar_itens(self, compativeis: bool):
        """Leva para a tela de criação com os itens pré-selecionados (nada é criado sem a sua confirmação)."""
        if compativeis:
            sel = {n for n in self.match if any(i["numero_item"] == n for i in self.itens)}
        else:
            sel = {int(x) for x in self.tv_itens.selection()}
        if not sel:
            E.info(self, "Selecione um ou mais itens na tabela (Ctrl+clique para vários).")
            return
        self.painel.mostrar_importacao(self.nc, sel)

    def _preencher_docs(self):
        self.tv_docs.delete(*self.tv_docs.get_children())
        for n, d in enumerate(self.docs):
            self.tv_docs.insert("", "end", iid=str(d["sequencial"]), values=(
                d["sequencial"], d["titulo"], d["tipo"], data_br(d.get("data_publicacao")),
                d["arquivo_local"] or ("(inativo)" if not d.get("ativo", 1) else "não baixado")),
                tags=("par" if n % 2 == 0 else "impar",))
        self.nb.tab(2, text=f"▤  Documentos ({len(self.docs)})")
        self._atualizar_resumo_contagem()

    def _ocupado(self, texto):
        self.lb_status.configure(text=texto)
        if texto:
            self.barra.grid(row=1, column=1, sticky="e", padx=4)
            self.barra.start(12)
        else:
            self.barra.stop()
            self.barra.grid_remove()

    def carregar_oficiais(self, forcar=False):
        if self.tarefa is not None and self.tarefa.ativa:
            return
        reg = dict(self.reg)
        if not reg:
            return
        cfg = D.configuracao()
        self._ocupado("Consultando itens e documentos no PNCP…")

        def trabalho(cancelar, prog):
            cli = R.ClienteHTTP(cancelar, cfg.timeout)
            erros = []
            lst_itens = lst_docs = None
            try:
                lst_itens = R.itens(cli, reg, progresso=prog)
                try:
                    grupos = R.grupos_compras(cli, reg["numero_controle"])
                except R.ErroAPI:
                    grupos = {}
                for i in lst_itens:
                    if grupos.get(i["numero_item"]):
                        i["lote"] = grupos[i["numero_item"]]
            except R.ErroAPI as exc:
                erros.append(f"itens: {exc}")
            try:
                lst_docs = R.documentos(cli, reg)
            except R.ErroAPI as exc:
                erros.append(f"documentos: {exc}")
            return lst_itens, lst_docs, erros, cli.logs

        def ok(res):
            lst_itens, lst_docs, erros, logs = res
            D.registrar_logs(logs)
            if lst_itens is not None:
                D.salvar_itens(self.nc, lst_itens)
                self.itens = D.itens(self.nc)
            if lst_docs is not None:
                D.salvar_documentos(self.nc, lst_docs)
                self.docs = D.documentos(self.nc)
            if lst_itens is not None and lst_docs is not None:
                D.detalhes_atualizados(self.nc)
                self.reg = D.obter_licitacao(self.nc) or self.reg
            self._preencher_itens()
            self._preencher_docs()
            self._ocupado("")
            self.lb_status.configure(text=("Falha parcial — " + "; ".join(erros)) if erros else
                                     f"Itens e documentos oficiais carregados em {datetime.now():%d/%m/%Y %H:%M}.")

        def falha(exc):
            self._ocupado("")
            self.lb_status.configure(text=f"Não foi possível consultar o PNCP: {exc}")

        self.tarefa = Tarefa(self, trabalho, lambda i: self.lb_status.configure(
            text=f"Lendo itens… {i.get('registros', '')}"), ok, falha)

    # ---------------------------------------------------------------- documentos
    def _doc(self, seq):
        return next((d for d in self.docs if str(d["sequencial"]) == str(seq)), None)

    def _abrir_ou_baixar(self, d):
        if d["arquivo_local"]:
            E.abrir_no_sistema(d["arquivo_local"])
        else:
            self.baixar(lista=[d])

    def abrir_documento(self):
        sel = self.tv_docs.selection()
        d = self._doc(sel[0]) if sel else None
        if not d:
            E.info(self, "Selecione um documento.")
        elif d["arquivo_local"] and os.path.isfile(d["arquivo_local"]):
            E.abrir_no_sistema(d["arquivo_local"])
        elif d.get("ativo", 1):
            self.baixar(lista=[d])
        else:
            E.info(self, "Este documento está inativo e não possui arquivo local disponível.")

    def abrir_pasta(self):
        pasta = R.pasta_contratacao(D.pasta_documentos(), self.nc)
        os.makedirs(pasta, exist_ok=True)
        E.abrir_no_sistema(pasta)

    def baixar(self, somente_selecionado=False, lista=None):
        if self.tarefa is not None and self.tarefa.ativa:
            E.info(self, "Aguarde a operação em andamento terminar.")
            return
        if lista is None:
            if somente_selecionado:
                sel = self.tv_docs.selection()
                lista = [self._doc(s) for s in sel if self._doc(s)]
                if not lista:
                    E.info(self, "Selecione um documento na aba Documentos.")
                    return
            else:
                lista = [d for d in self.docs if d.get("ativo", 1) and not os.path.isfile(d["arquivo_local"] or "")]
                if not lista:
                    E.info(self, "Todos os documentos ativos já foram baixados." if self.docs else
                           "Não há documentos publicados para esta contratação.")
                    return
        cfg = D.configuracao()
        raiz = D.pasta_documentos()
        self._ocupado(f"Baixando {len(lista)} documento(s)…")

        def trabalho(cancelar, prog):
            cli = R.ClienteHTTP(cancelar, max(cfg.timeout, 60))
            feitos, erros = [], []
            for d in lista:
                try:
                    feitos.append((d, R.baixar(cli, d, raiz, cfg.limite_download_mb, prog)))
                except (R.ErroAPI, R.ErroArquivo, OSError) as exc:
                    erros.append(f"{d['titulo']}: {exc}")
            return feitos, erros, cli.logs

        def progresso(i):
            mb = i.get("bytes", 0) / 1048576
            total = f" de {i['total'] / 1048576:.1f} MB" if i.get("total") else " MB"
            self.lb_status.configure(text=f"Baixando “{i.get('etapa', '')}” · {mb:.1f}{total}")

        def ok(res):
            feitos, erros, logs = res
            D.registrar_logs(logs)
            for d, info in feitos:
                D.marcar_baixado(self.nc, d["sequencial"], info)
            self.docs = D.documentos(self.nc)
            self._preencher_docs()
            self._ocupado("")
            msg = f"{len(feitos)} documento(s) salvos em {R.pasta_contratacao(raiz, self.nc)}"
            self.lb_status.configure(text=msg)
            if erros:
                E.erro(self, "Alguns documentos não foram baixados:\n\n• " + "\n• ".join(erros), "Download")

        def falha(exc):
            self._ocupado("")
            E.erro(self, f"Falha no download:\n{exc}", "Download")

        self.tarefa = Tarefa(self, trabalho, progresso, ok, falha)

    # ---------------------------------------------------------------- WhatsApp (fila existente, não envia automaticamente)
    def enviar_pdf_whatsapp(self):
        if self.tarefa is not None and self.tarefa.ativa:
            E.info(self, "Aguarde a operação em andamento terminar.")
            return
        if not self.reg:
            E.info(self, "Os dados oficiais da licitação não estão disponíveis.", "WhatsApp")
            return
        try:
            import whatsapp_dados as WD
            import radar_pdf
            cfg = WD.configuracao()
            if not (cfg.ativo and cfg.url and cfg.instancia and cfg.tem_chave):
                E.info(self, "Ative e configure a conexão em WhatsApp Connect antes de enviar o PDF.", "WhatsApp")
                return
            contatos = WD.autorizados(somente_ativos=True)
        except Exception as exc:
            E.erro(self, f"Não foi possível consultar a configuração do WhatsApp ({type(exc).__name__}).", "WhatsApp")
            return
        if not contatos:
            E.info(self, "Cadastre um destinatário ativo e autorizado em WhatsApp Connect.", "WhatsApp")
            return
        contato = DialogoDestinoPDF(self, contatos).result
        if contato is None:
            return
        reg, itens, docs = dict(self.reg), list(self.itens), list(self.docs)
        self._ocupado("Gerando PDF e registrando na fila do WhatsApp…")
        self.bt_whatsapp.configure(state="disabled")

        def trabalho(cancelar, prog):
            return radar_pdf.enfileirar(reg, itens, docs, contato["numero"], cancelar=cancelar)

        def ok(mid):
            self._ocupado("")
            self.bt_whatsapp.configure(state="normal")
            self.lb_status.configure(text=f"PDF registrado na fila do WhatsApp (envio nº {mid}).")
            E.info(self, "O PDF foi colocado na fila. Acompanhe o envio e eventuais falhas em WhatsApp Connect.",
                   "WhatsApp")

        def falha(exc):
            self._ocupado("")
            self.bt_whatsapp.configure(state="normal")
            self.lb_status.configure(text="Não foi possível registrar o PDF na fila do WhatsApp.")
            E.erro(self, f"Falha ao preparar o envio:\n{exc}", "WhatsApp")

        self.tarefa = Tarefa(self, trabalho, None, ok, falha)

    # ---------------------------------------------------------------- IA
    def _mostrar_analise(self, a):
        import radar_ia
        self.txt_ia.configure(state="normal")
        self.txt_ia.delete("1.0", "end")
        self.txt_ia.insert("end", radar_ia.texto_relatorio(a) if a else
                           "Nenhuma análise realizada. Clique em “Analisar com IA”.")
        self.txt_ia.configure(state="disabled")

    def analisar(self):
        if self.tarefa is not None and self.tarefa.ativa:
            E.info(self, "Aguarde a operação em andamento terminar.")
            return
        import radar_ia
        self.nb.select(3)
        if not any(d["arquivo_local"] for d in self.docs) and not E.confirmar(
                self, "Analisar com IA", "Nenhum documento foi baixado: a IA analisará apenas os dados e itens "
                                         "publicados na API (sem o texto do edital).\n\nDeseja continuar mesmo assim?"
                                         "\n(Para incluir o edital, clique em Não e use “Baixar anexos”.)"):
            return
        import portfolio_memoria

        reg, itens, docs = dict(self.reg), list(self.itens), list(self.docs)
        portfolio = portfolio_memoria.contexto_licitacao(reg, itens)
        self._ocupado("Analisando o edital com IA…")
        self.bt_ia.configure(state="disabled")

        def trabalho(cancelar, prog):
            return radar_ia.analisar(reg, itens, docs, portfolio, progresso=lambda t: prog({"texto": t}))

        def ok(dados):
            D.salvar_analise(self.nc, dados)
            self._mostrar_analise(D.analise(self.nc))
            self._ocupado("")
            self.bt_ia.configure(state="normal")
            self.lb_status.configure(text="Análise concluída — confira as informações no edital antes de decidir.")

        def falha(exc):
            self._ocupado("")
            self.bt_ia.configure(state="normal")
            import ia_provedores
            if isinstance(exc, ia_provedores.SemIADisponivel):
                det = "\n".join(f"• {t['provedor']}: {t['motivo']}" for t in exc.tentativas) or \
                    "• nenhum provedor ativo/autorizado"
                E.erro(self, "Nenhum provedor de IA disponível respondeu.\n\n" + det +
                       "\n\nConfira em Configurações › Provedores de IA.", "Analisar com IA")
            else:
                E.erro(self, f"A análise não foi concluída:\n{exc}", "Analisar com IA")

        self.tarefa = Tarefa(self, trabalho, lambda i: self.lb_status.configure(text=i.get("texto", "")), ok, falha)


# ==========================================================================
# Tela 3 — Criar licitação a partir do Radar (seleção de itens)
# ==========================================================================

class TelaImportacao(ttk.Frame):
    def __init__(self, painel: PainelRadar, nc, preselecao=None):
        super().__init__(painel)
        self.painel = painel
        self.nc = nc
        self.preselecao = set(preselecao or ())      # itens compatíveis escolhidos nos detalhes (v2.9)
        self.reg = D.obter_licitacao(nc) or {}
        self.itens = D.itens(nc)
        self.sel = set()
        self.regra = tk.StringVar(value=D.NOME_REGRA[""])
        self.v_todos = tk.BooleanVar(value=False)
        self.tarefa = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self._montar()
        if self.itens:
            self._inicializar()
        else:
            self._carregar()

    def _montar(self):
        r = self.reg
        topo = ttk.Frame(self)
        topo.grid(row=0, column=0, sticky="ew")
        ttk.Button(topo, text="←", width=3, command=self.painel.voltar_importacao).grid(row=0, column=0, rowspan=2,
                                                                                    padx=(0, 14))
        tk.Label(topo, text="Nova licitação — copiar do Radar", font=(E.FONTE, 16, "bold"), bg=E.FUNDO,
                 fg=E.TEXTO).grid(row=0, column=1, sticky="w")
        tk.Label(topo, text="Selecione os itens em que vai participar. Será criada uma cópia local independente, "
                            "ligada à contratação oficial.", font=E.F_PEQUENA, bg=E.FUNDO,
                 fg=E.TEXTO_SUAVE).grid(row=1, column=1, sticky="w")

        cab = tk.Frame(self, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        cab.grid(row=1, column=0, sticky="ew", pady=(4, 4))
        cab.columnconfigure(1, weight=1)
        tk.Label(cab, text=f"{r.get('modalidade') or ''} — {D.numero_edital(r) if r else self.nc}",
                 font=(E.FONTE, 13, "bold"), bg=E.BRANCO, fg=E.TEXTO).grid(row=0, column=0, columnspan=2, sticky="w",
                                                                            padx=8, pady=(4, 0))
        dados = (f"Órgão: {r.get('orgao') or '—'}   ·   Local: {r.get('municipio') or '—'}/{r.get('uf') or '—'}   ·   "
                 f"Encerramento: {data_br(r.get('data_encerramento'))}\nNº de controle PNCP: {self.nc}   ·   "
                 f"Fonte: {r.get('fonte') or '—'}" + (f"   ·   ID Compras.gov.br: {r['id_compras']}"
                                                       if r.get("id_compras") else "") +
                 f"\nObjeto: {(r.get('objeto') or '')[:260]}")
        lb_dados = tk.Label(cab, text=dados, font=E.F_NORMAL, bg=E.BRANCO, fg=E.TEXTO, justify="left", anchor="w",
                            wraplength=1000)
        lb_dados.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(2, 3))
        cab.bind("<Configure>", lambda e: lb_dados.configure(wraplength=max(400, e.width - 40)))
        regra = tk.Frame(cab, bg=E.BRANCO)
        regra.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
        tk.Label(regra, text="Regra de disputa:", font=E.F_NEGRITO, bg=E.BRANCO, fg=E.TEXTO).pack(side="left")
        cb = ttk.Combobox(regra, textvariable=self.regra, state="readonly", width=22, values=[n for _, n in D.REGRAS])
        cb.pack(side="left", padx=8)
        cb.bind("<<ComboboxSelected>>", lambda e: self._regra_alterada())
        self.lb_regra = tk.Label(regra, text="", font=E.F_PEQUENA, bg=E.BRANCO, fg=E.TEXTO_SUAVE, justify="left",
                                 wraplength=640)
        self.lb_regra.pack(side="left", padx=8)

        # ---- cartões dinâmicos
        cards = ttk.Frame(self)
        cards.grid(row=2, column=0, sticky="ew", pady=(0, 4))
        self.cards = {}
        for i, (k, t, ic, cor, fundo) in enumerate((
                ("qtd", "Itens selecionados", "☑", E.POSITIVO, VERDE_CLARO),
                ("orig", "Valor total original do edital", "▤", E.AZUL_PETROLEO, AZUL_CLARO),
                ("sel", "Valor estimado selecionado", "$", E.VERDE_PETROLEO, "#E3F1F1"),
                ("nao", "Valor não selecionado", "−", E.LARANJA, AMARELO_CLARO),
                ("pct", "% do valor original", "%", "#2F6FD6", AZUL_CLARO))):
            cards.columnconfigure(i, weight=1, uniform="c")
            self.cards[k] = cartao(cards, t, ic, cor, fundo)
            self.cards[k]["frame"].grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 5, 0 if i == 4 else 5))

        # ---- tabela de itens
        caixa = ttk.Frame(self)
        caixa.grid(row=3, column=0, sticky="nsew")
        caixa.columnconfigure(0, weight=1)
        caixa.rowconfigure(1, weight=1)
        barra = ttk.Frame(caixa)
        barra.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.ck_todos = ttk.Checkbutton(barra, text="Selecionar todos", variable=self.v_todos, command=self._todos)
        self.ck_todos.pack(side="left")
        ttk.Label(barra, text="Clique na linha para marcar ou desmarcar o item · duplo clique na coluna Lote para "
                              "informar o lote/grupo", style="Suave.TLabel").pack(side="right")
        q, self.tv = E.tabela_com_rolagem(caixa, (
            ("ck", "☐", 40, "center"), ("item", "Item", 56, "center"), ("lote", "Lote", 60, "center"),
            ("desc", "Descrição", 460, "w"), ("un", "Unidade", 80, "center"), ("qtd", "Quantidade", 90, "e"),
            ("vu", "Valor unit. estimado", 140, "e"), ("vt", "Valor total estimado", 150, "e"),
            ("crit", "Critério", 130, "w")), alturas=8)
        self.tv.column("desc", stretch=True)
        self.tv.tag_configure("marcado", background="#E7F6EE")
        q.grid(row=1, column=0, sticky="nsew")
        self.tv.bind("<Button-1>", self._clique)
        self.tv.heading("ck", command=lambda: (self.v_todos.set(not self.v_todos.get()), self._todos()))
        self.tv.bind("<space>", lambda e: [self._alternar(int(i)) for i in self.tv.selection()])
        self.tv.bind("<Double-1>", self._duplo)

        rod = ttk.Frame(self)
        rod.grid(row=4, column=0, sticky="ew", pady=(3, 2))
        rod.columnconfigure(0, weight=1)
        self.lb_msg = tk.Label(rod, text="", bg=E.FUNDO, fg=E.LARANJA, font=E.F_NEGRITO, anchor="w", justify="left",
                               wraplength=560)
        self.lb_msg.grid(row=1, column=0, columnspan=2, sticky="ew")
        ac = ttk.Frame(rod)
        ac.grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Button(ac, text="←  Voltar", command=self.painel.voltar_importacao).pack(side="left", padx=(0, 8))
        ttk.Button(ac, text="Ver detalhes", command=self.painel.detalhes_da_importacao).pack(side="left",
                                                                                                      padx=(0, 8))
        self.bt_criar = ttk.Button(ac, text="✔  Criar Licitação e Cotar", style="Accent.TButton", command=self.criar)
        self.bt_criar.pack(side="left")

    # ---------------------------------------------------------------- dados
    def _carregar(self):
        self.lb_msg.configure(text="Carregando os itens oficiais no PNCP…", fg=E.TEXTO_SUAVE)
        self.bt_criar.configure(state="disabled")
        reg, cfg = dict(self.reg), D.configuracao()

        def trabalho(cancelar, prog):
            cli = R.ClienteHTTP(cancelar, cfg.timeout)
            lst = R.itens(cli, reg)
            try:
                grupos = R.grupos_compras(cli, reg["numero_controle"])
            except R.ErroAPI:
                grupos = {}
            for i in lst:
                if grupos.get(i["numero_item"]):
                    i["lote"] = grupos[i["numero_item"]]
            docs = []
            try:
                docs = R.documentos(cli, reg)
            except R.ErroAPI:
                pass
            return lst, docs, cli.logs

        def ok(res):
            lst, docs, logs = res
            D.registrar_logs(logs)
            D.salvar_itens(self.nc, lst)
            if docs:
                D.salvar_documentos(self.nc, docs)
            self.itens = D.itens(self.nc)
            self.bt_criar.configure(state="normal")
            self._inicializar()

        def falha(exc):
            self.lb_msg.configure(text=f"Não foi possível carregar os itens no PNCP: {exc}", fg=E.NEGATIVO)

        self.tarefa = Tarefa(self, trabalho, None, ok, falha)

    def _inicializar(self):
        oficiais = any(i.get("lote") for i in self.itens)
        if not oficiais:  # sugestão a partir da descrição (“LOTE 01 - …”), sempre sujeita a confirmação
            for i in self.itens:
                i["lote"] = R.detectar_lote_texto(i["descricao"])
        else:
            for i in self.itens:
                i["_lote_oficial"] = bool(i.get("lote"))
        self.regra.set(D.NOME_REGRA[D.sugerir_regra(self.itens)])
        self._regra_alterada(inicial=True)
        if self.preselecao and self._codigo_regra() != "global":
            msgs = []
            for n in sorted(self.preselecao):
                if n not in self.sel:
                    self.sel, msg = D.alternar_item(self.itens, self.sel, n, self._codigo_regra())
                    if msg:
                        msgs.append(msg)
            self._redesenhar(" ".join(msgs[:2]) or f"{len(self.preselecao)} item(ns) compatível(is) pré-selecionado(s) "
                             "pelo monitoramento de itens. Confira antes de criar a licitação.")

    def _codigo_regra(self):
        return next(k for k, n in D.REGRAS if n == self.regra.get())

    def _regra_alterada(self, inicial=False):
        regra = self._codigo_regra()
        textos = {
            "item": "Cada item é disputado separadamente: selecione livremente os itens em que vai participar.",
            "lote": "Itens do mesmo lote são disputados juntos: ao marcar um item, todos os itens obrigatórios do lote "
                    "são marcados. Informe o lote de cada item (duplo clique na coluna Lote) conforme o edital.",
            "global": "A proposta exige a totalidade da contratação: todos os itens ficam selecionados.",
            "": "Não informada nos dados oficiais: confira no edital. Se não escolher aqui, ela será perguntada ao "
                "criar a licitação.",
        }
        self.lb_regra.configure(text=textos[regra], fg=E.LARANJA if regra == "" else E.TEXTO_SUAVE)
        if regra == "global":
            self.sel = {i["numero_item"] for i in self.itens}
        elif regra == "lote" and not inicial:
            # mantém só lotes completos
            lotes = {}
            for i in self.itens:
                lotes.setdefault(i.get("lote") or "", set()).add(i["numero_item"])
            self.sel = set().union(*[n for l, n in lotes.items() if l and n & self.sel]) if self.sel else set()
        self.ck_todos.configure(state="disabled" if regra == "global" else "normal")
        self._redesenhar()

    def _redesenhar(self, msg=""):
        self.tv.delete(*self.tv.get_children())
        for n, i in enumerate(self.itens):
            marcado = i["numero_item"] in self.sel
            self.tv.insert("", "end", iid=str(i["numero_item"]), values=(
                "☑" if marcado else "☐", f"{i['numero_item']:02d}", i.get("lote") or "", i["descricao"], i["unidade"],
                fmt_qtd(de_db(i["quantidade"])), fmt_moeda(de_db(i["valor_unitario"]), "Sigiloso"),
                fmt_moeda(de_db(i["valor_total"]), "Sigiloso"), i.get("criterio_julgamento") or ""),
                tags=("marcado",) if marcado else ("par" if n % 2 == 0 else "impar",))
        t = D.calcular_totais(self.itens, self.sel, self.reg.get("valor_estimado"))
        self.v_todos.set(bool(self.itens) and t.selecionados == t.total_itens)
        self.cards["qtd"]["valor"].configure(text=f"{t.selecionados} de {t.total_itens}")
        self.cards["qtd"]["sub"].configure(text=f"{t.sem_valor} sem valor estimado" if t.sem_valor else "itens")
        self.cards["orig"]["valor"].configure(text=moeda_curta(t.valor_original))
        self.cards["orig"]["sub"].configure(text=fmt_moeda(t.valor_original))
        self.cards["sel"]["valor"].configure(text=moeda_curta(t.valor_selecionado))
        self.cards["sel"]["sub"].configure(text=fmt_moeda(t.valor_selecionado))
        self.cards["nao"]["valor"].configure(text=moeda_curta(t.valor_nao_selecionado))
        self.cards["nao"]["sub"].configure(text=fmt_moeda(t.valor_nao_selecionado))
        self.cards["pct"]["valor"].configure(text=fmt_pct(t.percentual))
        self.cards["pct"]["sub"].configure(text="do valor estimado do edital")
        regra = self._codigo_regra()
        erros = [x for x in D.validar_selecao(self.itens, self.sel, regra) if regra or "regra" not in x] \
            if self.sel else []
        if msg or erros:
            self.lb_msg.configure(text=msg or "\n".join(erros), fg=E.LARANJA)
        elif not self.sel:
            self.lb_msg.configure(text="Marque os itens (clique na linha ou em “Selecionar todos”) e depois clique "
                                       "em “Criar Licitação e Cotar”.", fg=E.TEXTO_SUAVE)
        else:
            self.lb_msg.configure(text=f"{len(self.sel)} item(ns) marcado(s). Clique em “Criar Licitação e Cotar”."
                                  + ("" if regra else " A regra de disputa será confirmada em seguida."),
                                  fg=E.POSITIVO)

    def _alternar(self, numero):
        self.sel, msg = D.alternar_item(self.itens, self.sel, numero, self._codigo_regra())
        self._redesenhar(msg)

    def _clique(self, e):
        """Clique em qualquer coluna da linha marca/desmarca o item (a coluna Lote fica para o duplo clique)."""
        if self.tv.identify_region(e.x, e.y) == "cell" and self.tv.identify_column(e.x) != "#3":
            iid = self.tv.identify_row(e.y)
            if iid:
                self._alternar(int(iid))

    def _duplo(self, e):
        iid = self.tv.identify_row(e.y)
        if not iid or self.tv.identify_column(e.x) != "#3":
            return
        item = next(i for i in self.itens if i["numero_item"] == int(iid))
        novo = simpledialog.askstring("Lote / grupo", f"Lote do item {iid} conforme o edital (vazio = sem lote):",
                                      initialvalue=item.get("lote") or "", parent=self)
        if novo is None:
            return
        item["lote"] = novo.strip()[:10]
        if self._codigo_regra() == "lote":
            self.sel.discard(item["numero_item"])
        self._redesenhar()

    def _todos(self):
        if self._codigo_regra() == "global":
            return
        self.sel = D.selecionar_todos(self.itens, self.v_todos.get())
        self._redesenhar()

    def escolher_regra(self):
        """Pergunta a regra de disputa quando os dados oficiais não a informam (o usuário confere no edital)."""
        dlg = DialogoRegra(self)
        self.wait_window(dlg)
        return dlg.escolha

    def criar(self):
        if not self.sel:
            E.info(self, "Nenhum item marcado.\n\nClique nas linhas dos itens em que vai participar (ou em "
                         "“Selecionar todos”) e depois em “Criar Licitação e Cotar”.", "Copiar para cotação")
            return
        regra = self._codigo_regra()
        if regra == "":
            escolha = self.escolher_regra()
            if not escolha:
                return
            self.regra.set(D.NOME_REGRA[escolha])
            self._regra_alterada()
            regra = escolha
        erros = D.validar_selecao(self.itens, self.sel, regra)
        if erros:
            E.erro(self, "\n\n".join(erros), "Criar Licitação e Cotar")
            return
        copias = D.copias_existentes(self.nc)
        if copias:
            lista = "\n".join(f"• {c['numero']} — criada em {data_br(c['criado_em'])} ({c['itens']} itens)"
                              for c in copias)
            if not E.confirmar(self, "Possível duplicidade",
                               f"Esta contratação (nº de controle {self.nc}) já foi copiada para o cadastro:\n\n{lista}"
                               "\n\nDeseja criar OUTRA cópia independente mesmo assim?"):
                return
        t = D.calcular_totais(self.itens, self.sel, self.reg.get("valor_estimado"))
        if not E.confirmar(self, "Criar Licitação e Cotar",
                           f"Criar a licitação com {t.selecionados} de {t.total_itens} itens "
                           f"({fmt_moeda(t.valor_selecionado)} estimados, {fmt_pct(t.percentual)} do edital)?\n\n"
                           "Os valores estimados serão usados apenas como teto dos itens. As cotações dos 3 "
                           "fornecedores ficam em branco para você preencher."):
            return
        try:
            lid = D.criar_licitacao(self.reg, self.itens, self.sel, regra)
        except Exception as exc:  # noqa: BLE001 - transação já desfeita
            E.erro(self, f"A licitação não foi criada (nenhum dado foi gravado):\n{exc}", "Criar Licitação e Cotar")
            return
        self.painel.licitacao_criada(lid)


class DialogoRegra(E.Dialogo):
    """Escolha da regra de disputa conferida no edital (nada é presumido pelo sistema)."""

    def __init__(self, master):
        super().__init__(master, "Regra de disputa", 620, 330)
        self.escolha = None
        corpo = ttk.Frame(self, padding=18)
        corpo.pack(fill="both", expand=True)
        tk.Label(corpo, text="Como é a disputa desta licitação?", font=(E.FONTE, 13, "bold"), bg=E.FUNDO,
                 fg=E.TEXTO).pack(anchor="w")
        tk.Label(corpo, text="Os dados oficiais não informam a regra. Confira no edital e escolha:", bg=E.FUNDO,
                 fg=E.TEXTO_SUAVE, font=E.F_NORMAL).pack(anchor="w", pady=(2, 10))
        self.v = tk.StringVar(value="")
        for cod, txt in (("item", "Por item — cada item é disputado separadamente (marque só os que quiser)"),
                         ("lote", "Por lote / grupo — os itens do mesmo lote vão juntos (informe o lote de cada item)"),
                         ("global", "Por valor global — a proposta inclui todos os itens")):
            ttk.Radiobutton(corpo, text=txt, value=cod, variable=self.v).pack(anchor="w", pady=3)
        bt = ttk.Frame(corpo)
        bt.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(bt, text="Confirmar", style="Accent.TButton", command=self._ok).pack(side="right")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right", padx=8)
        self.mostrar()

    def _ok(self):
        if not self.v.get():
            return
        self.escolha = self.v.get()
        self.destroy()


# ==========================================================================
# Configurações do radar
# ==========================================================================

class DialogoConfigRadar(E.Dialogo):
    CAMPOS = (("horizonte_dias", "Horizonte de prazo das propostas (dias)"),
              ("periodo_pncp_dias", "Período padrão de publicação no PNCP (dias)"),
              ("periodo_compras_dias", "Período de publicação no Compras.gov.br (dias, máx. 365)"),
              ("tamanho_pncp", "Registros por página — PNCP (10 a 50)"),
              ("tamanho_compras", "Registros por página — Compras.gov.br (10 a 500)"),
              ("timeout", "Tempo limite de cada requisição (segundos)"),
              ("intervalo_ms", "Pausa entre requisições (milissegundos)"),
              ("limite_download_mb", "Tamanho máximo de documento (MB)"))

    def __init__(self, master):
        super().__init__(master, "Configurações do Radar Licitei", 1000, 700)
        self.master_busca = master
        # botões no rodapé primeiro: nunca ficam escondidos se a janela for menor
        bt = ttk.Frame(self, padding=(18, 8, 18, 14))
        bt.pack(side="bottom", fill="x")
        ttk.Button(bt, text="Registro de consultas (log)", command=lambda: DialogoLogs(self)).pack(side="left")
        ttk.Button(bt, text="Atualizar lista do IBGE", command=self._limpar_ibge).pack(side="left", padx=8)
        ttk.Button(bt, text="Salvar", style="Accent.TButton", command=self.salvar).pack(side="right")
        ttk.Button(bt, text="Cancelar", command=self.destroy).pack(side="right", padx=8)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=12, pady=(12, 0))
        q = E.QuadroRolavel(nb)
        corpo = q.interior
        q_cache = E.QuadroRolavel(nb)
        aba_cache = q_cache.interior
        aba_itens = ttk.Frame(nb, padding=(16, 10, 16, 10))
        nb.add(q, text="Consultas")
        nb.add(q_cache, text="Cache das buscas")
        nb.add(aba_itens, text="Monitoramento de itens")
        self.nb = nb
        self._montar_cache(aba_cache)
        self.aba_itens = AbaMonitoramentoItens(aba_itens, self)
        self.aba_itens.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        self.v = {}
        for n, (k, rot) in enumerate(self.CAMPOS):
            self.v[k] = tk.StringVar(value=D.obter(k))
            ttk.Label(corpo, text=rot).grid(row=n, column=0, sticky="w", pady=3)
            ttk.Entry(corpo, textvariable=self.v[k], width=10).grid(row=n, column=1, sticky="w", padx=8)
        n = len(self.CAMPOS)
        ttk.Label(corpo, text="Pasta dos documentos baixados").grid(row=n, column=0, sticky="w", pady=(10, 3))
        self.v["pasta_documentos"] = tk.StringVar(value=D.pasta_documentos())
        pf = ttk.Frame(corpo)
        pf.grid(row=n, column=1, sticky="ew", padx=8, pady=(10, 3))
        ttk.Entry(pf, textvariable=self.v["pasta_documentos"]).pack(side="left", fill="x", expand=True)
        ttk.Button(pf, text="…", width=3, command=self._pasta).pack(side="left", padx=4)
        ttk.Label(corpo, text="Portfólio da empresa (usado pela IA para avaliar a compatibilidade do edital)").grid(
            row=n + 1, column=0, columnspan=2, sticky="w", pady=(12, 3))
        self.txt = tk.Text(corpo, height=6, wrap="word", font=E.F_NORMAL)
        self.txt.grid(row=n + 2, column=0, columnspan=2, sticky="nsew")
        self.txt.insert("1.0", D.obter("portfolio"))
        corpo.rowconfigure(n + 2, weight=1)
        ttk.Label(corpo, text="Ex.: painéis LED, painéis interativos, totens de autoatendimento, sonorização, "
                              "instalação e manutenção.", style="Suave.TLabel").grid(row=n + 3, column=0, columnspan=2,
                                                                                     sticky="w")
        self.mostrar()

    def _montar_cache(self, f):
        cc = D.config_cache()
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text="Cache inteligente das buscas", style="Titulo.TLabel").grid(row=0, column=0, columnspan=2,
                                                                                     sticky="w")
        ttk.Label(f, style="Suave.TLabel", wraplength=680, justify="left", text=(
            "Cada busca concluída fica guardada no banco local (também depois de fechar o sistema). Repetindo os "
            "mesmos filtros dentro da validade, o resultado aparece na hora, sem consultar as APIs. Os prazos são "
            "sempre reavaliados: licitações já encerradas não aparecem como abertas.")).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 10))
        self.c_ativo = tk.BooleanVar(value=cc.ativo)
        self.c_auto = tk.BooleanVar(value=cc.auto_atualizar)
        self.c_anterior = tk.BooleanVar(value=cc.usar_anterior)
        self.c_min = tk.StringVar(value=f"{cc.minutos} minutos")
        ttk.Checkbutton(f, text="Usar o cache das buscas", variable=self.c_ativo).grid(row=2, column=0, columnspan=2,
                                                                                       sticky="w", pady=3)
        ttk.Label(f, text="Validade do cache").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Combobox(f, textvariable=self.c_min, state="readonly", width=14,
                     values=[f"{m} minutos" for m in D.VALIDADES_CACHE]).grid(row=3, column=1, sticky="w", padx=8)
        ttk.Checkbutton(f, variable=self.c_auto, text=(
            "Atualizar automaticamente pelas APIs quando o cache da busca estiver vencido")).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=3)
        ttk.Checkbutton(f, variable=self.c_anterior, text=(
            "Se uma API estiver indisponível, mostrar o último resultado completo guardado")).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=3)
        caixa = tk.Frame(f, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        caixa.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(14, 6))
        self.lb_est = tk.Label(caixa, bg=E.BRANCO, fg=E.TEXTO, font=E.F_NORMAL, justify="left", anchor="w",
                               padx=12, pady=10)
        self.lb_est.pack(fill="x")
        ttk.Button(f, text="Limpar somente o cache…", style="Perigo.TButton", command=self._limpar_cache).grid(
            row=7, column=0, sticky="w", pady=(4, 0))
        ttk.Label(f, style="Suave.TLabel", wraplength=680, justify="left", text=(
            "A limpeza apaga o histórico de buscas e as licitações do Radar que não têm vínculo. Nunca apaga "
            "favoritas, licitações importadas para cotação, análises de IA, documentos baixados, licitações "
            "cadastradas, cotações, fornecedores, configurações ou chaves.")).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._estatisticas()

    def _estatisticas(self):
        e = D.estatisticas_cache()
        self.lb_est.configure(text=(
            f"Consultas armazenadas: {e['consultas']} ({e['completas']} completas)\n"
            f"Licitações armazenadas: {e['licitacoes']} ({e['protegidas']} protegidas: favoritas, importadas, "
            f"analisadas ou com documentos baixados)\n"
            f"Itens: {e['itens']} · Documentos: {e['documentos']}"))

    def _limpar_cache(self):
        e = D.estatisticas_cache()
        if not E.confirmar(self, "Limpar cache do Radar", (
                f"Apagar {e['consultas']} consultas guardadas e {e['licitacoes'] - e['protegidas']} licitações do "
                f"Radar sem vínculo?\n\nSerão mantidas {e['protegidas']} licitações protegidas (favoritas, importadas, "
                "analisadas ou com documentos baixados). Nada fora do Radar é apagado.\n\nConfirmar?")):
            return
        r = D.limpar_cache()
        self._estatisticas()
        busca = getattr(self.master_busca, "registros", None)
        if busca is not None:
            self.master_busca.ultima = None
            self.master_busca.registros = []
            self.master_busca.lb_fonte.configure(text="Cache limpo. Faça uma nova busca.")
            self.master_busca._origem(False, None, 0)
            self.master_busca.lb_origem.configure(text="", bg=E.FUNDO)
            self.master_busca.atualizar_tabela()
        E.info(self, f"Cache limpo: {r['consultas']} consultas e {r['licitacoes']} licitações removidas. "
                     f"{r['mantidas']} licitações protegidas foram mantidas.")

    def _pasta(self):
        p = filedialog.askdirectory(parent=self, initialdir=self.v["pasta_documentos"].get())
        if p:
            self.v["pasta_documentos"].set(p)

    def _limpar_ibge(self):
        con = database.conexao()
        with con:
            con.execute("DELETE FROM ibge_municipios")
            con.execute("DELETE FROM ibge_estados")
        E.info(self, "A lista de estados e municípios será baixada novamente do IBGE ao reabrir o Radar.")

    def salvar(self):
        erros = []
        limites = {"periodo_compras_dias": (1, 365), "tamanho_pncp": (10, 50), "tamanho_compras": (10, 500),
                   "timeout": (5, 300), "intervalo_ms": (0, 10000)}
        for k, rot in self.CAMPOS:
            try:
                v = int(self.v[k].get().strip())
                mn, mx = limites.get(k, (1, 100000))
                if not mn <= v <= mx:
                    raise ValueError
            except ValueError:
                erros.append(f"{rot}: informe um número inteiro válido.")
        erros_itens = self.aba_itens.validar()
        if erros or erros_itens:
            if erros_itens and not erros:
                self.nb.select(2)
            E.erro(self, "\n".join(erros + erros_itens))
            return
        try:
            self.aba_itens.salvar()
        except RI.ErroProduto as exc:
            self.nb.select(2)
            E.erro(self, str(exc))
            return
        for k, _ in self.CAMPOS:
            D.salvar(k, self.v[k].get().strip())
        pasta = self.v["pasta_documentos"].get().strip()
        D.salvar("pasta_documentos", "" if pasta == os.path.join(database.BASE_DIR, "documentos_radar") else pasta)
        D.salvar("portfolio", self.txt.get("1.0", "end").strip())
        D.salvar("cache_ativo", "1" if self.c_ativo.get() else "0")
        D.salvar("cache_minutos", self.c_min.get().split()[0])
        D.salvar("cache_auto_atualizar", "1" if self.c_auto.get() else "0")
        D.salvar("cache_usar_anterior", "1" if self.c_anterior.get() else "0")
        self.destroy()


class AbaMonitoramentoItens(ttk.Frame):
    """Aba "Monitoramento de itens": produtos/serviços monitorados (cadastro único, reaproveitado pelas automações)
    e estratégia da pesquisa por itens. As alterações só são gravadas no botão Salvar do diálogo."""

    COLS = (("nome", "Produto monitorado", 200, "w"), ("termos", "Termos equivalentes", 400, "w"),
            ("cod", "CATMAT/CATSER", 130, "w"), ("sit", "Situação", 90, "w"))

    def __init__(self, pai, dialogo):
        super().__init__(pai)
        self.dialogo = dialogo
        self.lista = [dict(p, _k=f"p{p['id']}") for p in RI.produtos()]
        self.removidos = []
        self.atual = None
        self._seq = 0
        self._montar()
        self._recarregar_tabela()
        if self.lista:
            self.tv.selection_set(self.lista[0]["_k"])

    # ---------------------------------------------------------------- layout
    def _montar(self):
        tk.Label(self, text="Produtos e serviços monitorados", font=(E.FONTE, 15, "bold"), fg=E.VERDE_PETROLEO,
                 bg=E.FUNDO).pack(anchor="w")
        ttk.Label(self, text="Localize oportunidades pela descrição dos itens, mesmo quando não aparecem no objeto do "
                             "edital.", style="Suave.TLabel").pack(anchor="w")
        self.v_monitorar = tk.BooleanVar(value=RI.ligado("itens_monitorar"))
        ttk.Checkbutton(self, text="Monitorar itens das licitações", variable=self.v_monitorar).pack(
            anchor="w", pady=(6, 6))
        q, self.tv = E.tabela_com_rolagem(self, self.COLS, alturas=5)
        self.tv.column("termos", stretch=True)
        self.tv.tag_configure("inativo", foreground=E.TEXTO_SUAVE)
        q.pack(fill="x")
        self.tv.bind("<<TreeviewSelect>>", self._selecionou)
        self.tv.bind("<Double-1>", lambda e: self.editar())
        bt = ttk.Frame(self)
        bt.pack(fill="x", pady=(8, 8))
        ttk.Button(bt, text="Novo item", style="Accent.TButton", command=self.novo).pack(side="left")
        ttk.Button(bt, text="Editar", command=self.editar).pack(side="left", padx=(8, 0))
        ttk.Button(bt, text="Remover", command=self.remover).pack(side="left", padx=(8, 0))
        self.bt_ativo = ttk.Button(bt, text="Desativar", command=self.alternar_ativo)
        self.bt_ativo.pack(side="left", padx=(8, 0))
        ttk.Button(bt, text="Testar busca", command=self.testar).pack(side="left", padx=(8, 0))

        baixo = ttk.Frame(self)
        baixo.pack(fill="both", expand=True)
        baixo.columnconfigure(0, weight=1, uniform="b")
        baixo.columnconfigure(1, weight=1, uniform="b")
        fo = tk.Frame(baixo, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1, padx=12, pady=8)
        fo.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        fo.columnconfigure(1, weight=1)
        self.v_nome, self.v_corr, self.v_cod = tk.StringVar(), tk.StringVar(), tk.StringVar()

        def rot(texto, linha):
            tk.Label(fo, text=texto, bg=E.BRANCO, fg=E.TEXTO, font=E.F_NORMAL, justify="left", anchor="nw").grid(
                row=linha, column=0, sticky="nw", pady=3, padx=(0, 10))
        rot("Nome do produto", 0)
        self.en_nome = ttk.Entry(fo, textvariable=self.v_nome)
        self.en_nome.grid(row=0, column=1, sticky="ew", pady=3)
        rot("Termos de inclusão", 1)
        self.tx_inc = tk.Text(fo, height=2, wrap="word", font=E.F_NORMAL, relief="solid", bd=1)
        self.tx_inc.grid(row=1, column=1, sticky="ew", pady=3)
        rot("Termos de exclusão", 2)
        self.tx_exc = tk.Text(fo, height=2, wrap="word", font=E.F_NORMAL, relief="solid", bd=1)
        self.tx_exc.grid(row=2, column=1, sticky="ew", pady=3)
        rot("Correspondência", 3)
        ttk.Combobox(fo, textvariable=self.v_corr, state="readonly", values=[t for _, t in RI.CORRESPONDENCIAS]).grid(
            row=3, column=1, sticky="ew", pady=3)
        rot("Código CATMAT/CATSER\n(opcional)", 4)
        ttk.Entry(fo, textvariable=self.v_cod).grid(row=4, column=1, sticky="ew", pady=3)
        tk.Label(fo, text="Separe os termos com “;”. Exclusões valem item a item (não descartam o edital inteiro).",
                 bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, anchor="w").grid(row=5, column=0, columnspan=2,
                                                                                    sticky="w", pady=(2, 0))
        self._campos_estado("disabled")

        es = tk.Frame(baixo, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1, padx=12, pady=8)
        es.grid(row=0, column=1, sticky="nsew")
        tk.Label(es, text="Estratégia de monitoramento", font=(E.FONTE, 12, "bold"), fg=E.VERDE_PETROLEO,
                 bg=E.BRANCO).pack(anchor="w", pady=(0, 4))
        self.v_ambos = tk.BooleanVar(value=RI.obter("itens_modo") == "ambos")
        self.v_fundo = tk.BooleanVar(value=RI.ligado("itens_segundo_plano"))
        self.v_cache = tk.BooleanVar(value=RI.ligado("itens_reusar_cache"))
        self.v_notif = tk.BooleanVar(value=RI.ligado("itens_notificar"))
        for txt, var in (("Pesquisar objeto e itens da licitação", self.v_ambos),
                         ("Consultar itens em segundo plano (sem bloquear as consultas)", self.v_fundo),
                         ("Reutilizar cache dos itens (quando disponível)", self.v_cache),
                         ("Notificar novas correspondências via automações WhatsApp", self.v_notif)):
            tk.Checkbutton(es, text=txt, variable=var, bg=E.BRANCO, fg=E.TEXTO, font=E.F_NORMAL, anchor="w",
                           justify="left", wraplength=390, activebackground=E.BRANCO, selectcolor=E.BRANCO,
                           highlightthickness=0).pack(fill="x", pady=1)
        fr = tk.Frame(es, bg=E.BRANCO)
        fr.pack(anchor="w", pady=(8, 0))
        tk.Label(fr, text="Frequência de consulta", bg=E.BRANCO, fg=E.TEXTO, font=E.F_NORMAL).pack(side="left")
        self.v_freq = tk.StringVar(value=str(RI.inteiro("itens_frequencia_min", 15, 1440)))
        ttk.Spinbox(fr, from_=15, to=1440, increment=15, textvariable=self.v_freq, width=6).pack(side="left", padx=8)
        tk.Label(fr, text="minutos", bg=E.BRANCO, fg=E.TEXTO, font=E.F_NORMAL).pack(side="left")
        tk.Label(es, text="Intervalo mínimo para reler os itens de cada licitação.", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, justify="left",
                 wraplength=360, anchor="w").pack(fill="x", pady=(4, 0))

    def _campos_estado(self, estado):
        self.en_nome.configure(state=estado)
        for t in (self.tx_inc, self.tx_exc):
            t.configure(state=estado, bg=E.BRANCO if estado == "normal" else "#F1F5F9")

    # ---------------------------------------------------------------- dados
    def _item(self, k):
        return next((p for p in self.lista if p["_k"] == k), None)

    def _recarregar_tabela(self):
        self.tv.delete(*self.tv.get_children())
        for n, p in enumerate(self.lista):
            self.tv.insert("", "end", iid=p["_k"], values=(
                p.get("nome") or "(novo produto)", (p.get("incluir") or "").replace("\n", "; "),
                p.get("codigos") or "-", "Ativo" if p.get("ativo", 1) else "Inativo"),
                tags=("inativo",) if not p.get("ativo", 1) else ("par" if n % 2 == 0 else "impar",))

    def _gravar_form(self):
        """Leva o formulário para o produto em edição (memória; o banco só no Salvar)."""
        p = self._item(self.atual) if self.atual else None
        if p is None:
            return
        p["nome"] = self.v_nome.get().strip()
        p["incluir"] = self.tx_inc.get("1.0", "end").strip()
        p["excluir"] = self.tx_exc.get("1.0", "end").strip()
        p["correspondencia"] = next((k for k, t in RI.CORRESPONDENCIAS if t == self.v_corr.get()), "qualquer")
        p["codigos"] = self.v_cod.get().strip()
        if self.tv.exists(p["_k"]):
            self.tv.item(p["_k"], values=(p["nome"] or "(novo produto)", p["incluir"].replace("\n", "; "),
                                          p["codigos"] or "-", "Ativo" if p.get("ativo", 1) else "Inativo"))

    def _mostrar_form(self, p):
        self._campos_estado("normal")
        self.v_nome.set(p.get("nome") or "")
        for t, v in ((self.tx_inc, p.get("incluir")), (self.tx_exc, p.get("excluir"))):
            t.delete("1.0", "end")
            t.insert("1.0", v or "")
        self.v_corr.set(dict(RI.CORRESPONDENCIAS).get(p.get("correspondencia") or "qualquer"))
        self.v_cod.set(p.get("codigos") or "")
        self.bt_ativo.configure(text="Desativar" if p.get("ativo", 1) else "Ativar")

    def _selecionou(self, _=None):
        sel = self.tv.selection()
        if not sel or sel[0] == self.atual:
            return
        self._gravar_form()
        self.atual = sel[0]
        self._mostrar_form(self._item(self.atual))

    def novo(self):
        self._gravar_form()
        self._seq += 1
        p = {"_k": f"n{self._seq}", "id": None, "nome": "", "incluir": "", "excluir": "", "codigos": "",
             "correspondencia": "qualquer", "ativo": 1}
        self.lista.append(p)
        self._recarregar_tabela()
        self.atual = None
        self.tv.selection_set(p["_k"])
        self.tv.see(p["_k"])
        self._selecionou()
        self.en_nome.focus_set()

    def editar(self):
        if not self.atual:
            E.info(self, "Selecione um produto na tabela.")
            return
        self.en_nome.focus_set()
        self.en_nome.icursor("end")

    def remover(self):
        p = self._item(self.atual) if self.atual else None
        if p is None:
            E.info(self, "Selecione um produto na tabela.")
            return
        if not E.confirmar(self, "Remover produto", f"Remover “{p.get('nome') or 'novo produto'}” do monitoramento?\n\n"
                                                    "As automações que usam o produto deixam de pesquisá-lo (o "
                                                    "cadastro das automações é mantido). A remoção vale ao clicar em "
                                                    "Salvar."):
            return
        if p.get("id"):
            self.removidos.append(p["id"])
        self.lista.remove(p)
        self.atual = None
        self._recarregar_tabela()
        for v in (self.v_nome, self.v_cod, self.v_corr):
            v.set("")
        for t in (self.tx_inc, self.tx_exc):
            t.delete("1.0", "end")
        self._campos_estado("disabled")

    def alternar_ativo(self):
        p = self._item(self.atual) if self.atual else None
        if p is None:
            E.info(self, "Selecione um produto na tabela.")
            return
        self._gravar_form()
        p["ativo"] = 0 if p.get("ativo", 1) else 1
        self._recarregar_tabela()
        self.tv.selection_set(p["_k"])
        self.bt_ativo.configure(text="Desativar" if p["ativo"] else "Ativar")

    def validar(self) -> list:
        self._gravar_form()
        erros, nomes = [], set()
        for p in self.lista:
            try:
                d = RI.validar_produto(p)
            except RI.ErroProduto as exc:
                erros.append(f"Monitoramento de itens: {exc}")
                continue
            chave = R.sem_acentos(d["nome"]).lower()
            if chave in nomes:
                erros.append(f"Monitoramento de itens: produto “{d['nome']}” repetido.")
            nomes.add(chave)
        try:
            f = int(self.v_freq.get())
            if not 15 <= f <= 1440:
                raise ValueError
        except ValueError:
            erros.append("Frequência de consulta dos itens: informe de 15 a 1440 minutos.")
        return erros

    def salvar(self):
        for pid in self.removidos:
            RI.excluir_produto(pid)
        self.removidos = []
        for p in self.lista:
            p["id"] = RI.salvar_produto(p, p.get("id"))
        D.salvar("itens_monitorar", "1" if self.v_monitorar.get() else "0")
        D.salvar("itens_modo", "ambos" if self.v_ambos.get() else "itens")
        D.salvar("itens_segundo_plano", "1" if self.v_fundo.get() else "0")
        D.salvar("itens_reusar_cache", "1" if self.v_cache.get() else "0")
        D.salvar("itens_notificar", "1" if self.v_notif.get() else "0")
        D.salvar("itens_frequencia_min", str(int(self.v_freq.get())))

    # ---------------------------------------------------------------- teste
    def testar(self):
        p = self._item(self.atual) if self.atual else None
        if p is None:
            E.info(self, "Selecione (ou cadastre) um produto para testar a busca.")
            return
        self._gravar_form()
        try:
            prod = dict(RI.validar_produto(p), id=None)        # teste: nada é gravado como correspondência
        except RI.ErroProduto as exc:
            E.erro(self, str(exc))
            return
        busca = self.dialogo.master_busca
        filtros = None
        if hasattr(busca, "_filtros"):
            filtros, erros = busca._filtros()
            if erros:
                filtros = None
        filtros = R.Filtros(**{**(filtros or R.Filtros()).__dict__, "palavra": ""})
        if not filtros.uf and not E.confirmar(self, "Testar busca", (
                "Nenhum estado escolhido na tela de busca do Radar: o teste listará as licitações abertas de todo o "
                "Brasil e lerá os itens de até "
                f"{RI.inteiro('itens_max_candidatas', 10, 5000)} delas (pode levar vários minutos).\n\nContinuar?")):
            return
        DialogoPesquisaItens(self, filtros, [prod], "ambos" if self.v_ambos.get() else "itens",
                             titulo=f"Testar busca — {prod['nome']}")


def _valor_item(v) -> str:
    """Valor oficial do item; 0 ou ausente = sigiloso/não informado (nunca tratado como preço zero)."""
    d = de_db(v)
    return fmt_moeda(d) if d else ("—" if d is None else "sigiloso/não inf.")


class DialogoPesquisaItens(E.Dialogo):
    """Pesquisa por itens com progresso real (0–100 %), cancelamento seguro e a lista dos itens encontrados.
    Com `resultado` pronto, apenas mostra os itens (botão “Itens encontrados” da busca)."""

    COLS = (("produto", "Produto ou serviço", 190, "w"), ("edital", "Edital", 130, "w"), ("item", "Item", 56, "center"),
            ("desc", "Descrição do item", 300, "w"), ("qtd", "Quantidade", 90, "e"), ("vu", "Valor unitário", 110, "e"),
            ("vt", "Valor total", 120, "e"), ("modo", "Correspondência", 150, "w"), ("mun", "Município/UF", 140, "w"),
            ("enc", "Encerramento", 120, "center"))

    def __init__(self, master, filtros=None, produtos=None, modo="itens", titulo="Pesquisa por itens",
                 resultado=None, ao_abrir=None):
        super().__init__(master, titulo, 1060, 600)
        self.ao_abrir, self.tarefa, self.res = ao_abrir, None, None
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(3, weight=1)
        pr = ttk.Frame(corpo)
        pr.grid(row=0, column=0, sticky="ew")
        pr.columnconfigure(1, weight=1)
        self.barra = ttk.Progressbar(pr, mode="determinate", maximum=100, length=320)
        self.barra.grid(row=0, column=0, sticky="w")
        self.lb_pct = tk.Label(pr, text="0%", bg=E.FUNDO, fg=E.VERDE_PETROLEO, font=(E.FONTE, 11, "bold"), width=5,
                               anchor="w")
        self.lb_pct.grid(row=0, column=1, sticky="w", padx=6)
        self.bt_cancelar = ttk.Button(pr, text="✖ Cancelar", style="Perigo.TButton", command=self.cancelar)
        self.bt_cancelar.grid(row=0, column=2, sticky="e")
        self.lb_etapa = tk.Label(corpo, text="", bg=E.FUNDO, fg=E.TEXTO, font=E.F_NORMAL, anchor="w")
        self.lb_etapa.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        self.lb_cont = tk.Label(corpo, text="", bg=E.FUNDO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, anchor="w",
                                justify="left", wraplength=1000)
        self.lb_cont.grid(row=2, column=0, sticky="ew", pady=(2, 8))
        q, self.tv = E.tabela_com_rolagem(corpo, self.COLS, alturas=12)
        self.tv.column("desc", stretch=True)
        q.grid(row=3, column=0, sticky="nsew")
        self.tv.bind("<Double-1>", lambda e: self.abrir())
        rod = ttk.Frame(corpo)
        rod.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(rod, text="Dados oficiais dos itens (PNCP). Valores estimados pelo órgão — não são custos de "
                            "aquisição.", style="Suave.TLabel").pack(side="left")
        ttk.Button(rod, text="Fechar", command=self.fechar).pack(side="right")
        if ao_abrir:
            ttk.Button(rod, text="Abrir detalhes da licitação", style="Accent.TButton", command=self.abrir).pack(
                side="right", padx=8)
        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self.mostrar()
        if resultado is not None:
            self._concluir(resultado)
        else:
            self._iniciar(filtros, produtos, modo)

    def _iniciar(self, filtros, produtos, modo):
        self.lb_etapa.configure(text="Iniciando…")

        def trabalho(cancelar, prog):
            return RI.pesquisar(filtros, produtos, modo, cancelar=cancelar, progresso=prog)
        self.tarefa = Tarefa(self, trabalho, self._progresso, self._concluir,
                             lambda exc: (self._parar(), self.lb_etapa.configure(text=f"Falha na pesquisa: {exc}",
                                                                                 fg=E.NEGATIVO)))

    def _progresso(self, info):
        pct = max(int(self.barra["value"]), int(info.get("percentual") or 0))
        self.barra.configure(value=pct)
        self.lb_pct.configure(text=f"{pct}%")
        self.lb_etapa.configure(text=info.get("etapa") or "")
        partes = []
        if info.get("analisadas") is not None:
            partes.append(f"{info['analisadas']} licitações analisadas")
        if info.get("registros") is not None:
            partes.append(f"{info['registros']} registros/itens lidos")
        if info.get("compativeis") is not None:
            partes.append(f"{info['compativeis']} com correspondência")
        partes.append(f"{int(info.get('decorrido') or 0)} s")
        self.lb_cont.configure(text=" · ".join(partes))

    def _parar(self):
        self.bt_cancelar.configure(state="disabled")

    def _concluir(self, res):
        self._parar()
        self.res = res
        if not res.cancelada:
            self.barra.configure(value=100)
            self.lb_pct.configure(text="100%")
        aviso = res.cancelada or res.incompleta
        self.lb_etapa.configure(text=res.resumo(), fg=E.LARANJA if aviso else E.POSITIVO)
        self.lb_cont.configure(text=" · ".join(res.avisos[:4]) if res.avisos else
                               f"{res.itens_analisados} itens verificados em {res.analisadas} licitações; "
                               f"{res.do_cache_itens} listas reaproveitadas do cache.")
        self.tv.delete(*self.tv.get_children())
        for n, l in enumerate(RI.linhas_resultado(res)):
            q = de_db(l.get("quantidade"))
            self.tv.insert("", "end", iid=f"{l['numero_controle']}|{l['numero_item']}|{n}", values=(
                l["produto"], l["edital"], l["numero_item"] or "—", " ".join((l.get("descricao") or "").split()),
                f"{fmt_qtd(q)} {l.get('unidade') or ''}".strip() if q is not None else "—",
                _valor_item(l.get("valor_unitario")), _valor_item(l.get("valor_total")),
                l.get("triagem") or l["modo"], f"{l['municipio']}/{l['uf']}", data_br(l.get("data_encerramento"))),
                tags=("par" if n % 2 == 0 else "impar",))

    def cancelar(self):
        if self.tarefa is not None and self.tarefa.ativa:
            self.tarefa.cancelar.set()
            self.lb_etapa.configure(text="Cancelando com segurança… (o que já foi lido é mantido)")

    def _devolver_foco(self):
        dono = self.master.winfo_toplevel()
        self.destroy()
        if isinstance(dono, E.Dialogo):        # o diálogo de configurações volta a ser modal
            try:
                dono.grab_set()
            except tk.TclError:
                pass

    def fechar(self):
        self.cancelar()
        self._devolver_foco()

    def abrir(self):
        sel = self.tv.selection()
        if not sel or not self.ao_abrir:
            return
        nc = sel[0].split("|")[0]
        self._devolver_foco()
        self.ao_abrir(nc)


class DialogoLogs(E.Dialogo):
    def __init__(self, master):
        super().__init__(master, "Radar Licitei — registro de consultas", 1000, 560)
        corpo = ttk.Frame(self, padding=12)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(0, weight=1)
        q, tv = E.tabela_com_rolagem(corpo, (("data", "Data", 140, "center"), ("nivel", "Nível", 60, "center"),
                                             ("origem", "Origem", 110, "w"), ("http", "HTTP", 50, "center"),
                                             ("ms", "ms", 70, "e"), ("msg", "Mensagem", 260, "w"),
                                             ("url", "URL", 500, "w")), alturas=16)
        q.grid(row=0, column=0, sticky="nsew")
        for n, l in enumerate(D.logs()):
            tv.insert("", "end", values=(data_br(l["data"]), l["nivel"], l["origem"], l["status_http"] or "",
                                         l["duracao_ms"] or "", l["mensagem"], l["url"]),
                      tags=("par" if n % 2 == 0 else "impar",))
        self.mostrar()


# ==========================================================================
