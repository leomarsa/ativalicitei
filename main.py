"""
AtivaLICITEI - Gestão de Cotações e Custos para licitações.
Ativa Soluções Tech · uso interno.

Executar:  python main.py   (ou iniciar.bat)
"""

import os
import sys
import threading
import traceback
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, font as tkfont, messagebox, ttk

from paths import get_data_dir, resource_path

BASE_DIR = str(get_data_dir(criar=False))

import creditos  # noqa: E402 - leve; usado no corpo de RodapeGlobal
import estilo as E  # noqa: E402 - leve; base de DialogoPercentuais
from calculos import ErroValor, ZERO, de_db, fmt_moeda, fmt_pct, fmt_qtd, para_campo, resumir_licitacao  # noqa: E402

# v3.6.6: os módulos das telas são importados em etapas, com a tela de carregamento já visível
# (App.etapas_inicializacao). Os nomes abaixo viram globais deste módulo em carregar_modulos().
GRUPOS_MODULOS = ("nucleo", "cotacao", "paineis")
_MODULOS_PREGUICOSOS = frozenset((
    "database", "RadarVersao", "ResponsiveLayoutManager", "MODOS", "tooltip", "UI",
    "MC", "licitacoes", "fornecedores", "cotacoes", "despesas", "logistica", "relatorios", "MCU",
    "mapa_lista_ui", "analise_ia", "dashboard", "radar", "copiloto"))
_grupos_carregados = set()


def carregar_modulos(grupo=None):
    """Importa um grupo de módulos (ou todos) e publica os nomes no módulo. Idempotente."""
    global database, RadarVersao, ResponsiveLayoutManager, MODOS, tooltip, UI
    global MC, licitacoes, fornecedores, cotacoes, despesas, logistica, relatorios, MCU, mapa_lista_ui
    global analise_ia, dashboard, radar, copiloto
    for g in ((grupo,) if grupo else GRUPOS_MODULOS):
        if g in _grupos_carregados:
            continue
        if g == "nucleo":
            import database  # noqa: F811
            from radar_versao import RadarVersao  # noqa: F811
            from responsive_layout import ResponsiveLayoutManager, MODOS, tooltip  # noqa: F811
            import ui_icons as UI  # noqa: F811
        elif g == "cotacao":
            import mapa_cotacao as MC  # noqa: F811
            import licitacoes  # noqa: F811
            import fornecedores  # noqa: F811
            import cotacoes  # noqa: F811
            import despesas  # noqa: F811
            import logistica  # noqa: F811
            import relatorios  # noqa: F811
            import mapa_cotacao_ui as MCU  # noqa: F811
            import mapa_lista_ui  # noqa: F811
        elif g == "paineis":
            import analise_ia  # noqa: F811
            import dashboard  # noqa: F811
            import radar  # noqa: F811
            import copiloto  # noqa: F811
        else:
            raise ValueError(f"Grupo de módulos desconhecido: {g}")
        _grupos_carregados.add(g)


def __getattr__(nome):
    """Acesso externo (main.database, main.dashboard…) antes da abertura carrega os módulos."""
    if nome in _MODULOS_PREGUICOSOS:
        carregar_modulos()
        return globals()[nome]
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


VERSAO = "3.6.6"
LOG = os.path.join(BASE_DIR, "logs", "erros.log")

# Ícones (fonte Segoe MDL2 Assets do Windows; símbolos simples como alternativa)
ICONES_MDL2 = {"visao": "", "licitacoes": "", "fornecedores": "", "cotacoes": "",
               "relatorios": "", "config": "", "edital": "", "custo": "",
               "venda": "", "lucro": "", "titulo": ""}
ICONES_TEXTO = {"visao": "⌂", "licitacoes": "≡", "fornecedores": "◉", "cotacoes": "▤", "relatorios": "▥",
                "config": "⚙", "edital": "▤", "custo": "◎", "venda": "◇", "lucro": "▲", "titulo": "▤"}
ICONES_MDL2["ia"] = ICONES_TEXTO["ia"] = "✦"  # inteligência artificial
ICONES_MDL2["logistica"], ICONES_TEXTO["logistica"] = "\uE804", "➜"  # veículo / deslocamento
ICONES_MDL2["radar"] = ICONES_TEXTO["radar"] = "◎"  # Radar Licitei
ICONES_MDL2["dashboard"], ICONES_TEXTO["dashboard"] = "\uE80F", "⌂"  # página inicial
ICONES_MDL2["despesas"], ICONES_TEXTO["despesas"] = ICONES_MDL2["custo"], ICONES_TEXTO["custo"]
# v2.7 - automações, WhatsApp Connect, agente de IA e histórico
ICONES_MDL2["automacoes"], ICONES_TEXTO["automacoes"] = "\uE945", "ϟ"
ICONES_MDL2["whatsapp"], ICONES_TEXTO["whatsapp"] = "\uE8BD", "✆"
ICONES_MDL2["agente"], ICONES_TEXTO["agente"] = "\uE99A", "☺"
ICONES_MDL2["historico"], ICONES_TEXTO["historico"] = "\uE81C", "↺"
ICONES_MDL2["sair"], ICONES_TEXTO["sair"] = "\uF3B1", "⎋"   # v2.8 - botão Sair do menu lateral
# Barra lateral (paleta do Dashboard v2.4): azul-marinho com item ativo em verde
LATERAL, LATERAL_ATIVO, LATERAL_HOVER = "#102B49", "#1D4961", "#193B56"
LOGO_ALTURA = 39  # logo do menu lateral: 26 px de altura antes, ampliada em 50% (pedido do Leomar)

STATUS_TABELA = {
    "Cotação pendente": "◷ Pendente",
    "Precificação pendente": "◷ Sem preço",
    "OK": "✔ OK",
    "Acima do teto": "▲ Acima do teto",
    "Inviável (mín. > teto)": "✖ Inviável",
    "Prejuízo": "✖ Prejuízo",
    "Erro nos dados": "✖ Erro",
}
FILTROS = ("Todos os itens", "Sem cotação", "Só 1 fornecedor", "Cotação vencida", "Itens idênticos",
           "Cotação pendente", "Precificação pendente", "OK", "Acima do teto / inviável", "Com prejuízo")
#: v3.0 - visões de colunas do mapa (a tabela inteira não cabe na tela)
VISOES = {
    "Cotação": ("item", "grupo", "descricao", "qtd", "teto_unit", "f1", "c1", "f2", "c2", "f3", "c3", "menor",
                "desconto", "ref"),
    "Resultado": ("item", "descricao", "qtd", "teto_unit", "teto_total", "menor", "desconto", "ref", "custo",
                  "venda_unit", "venda_total", "lucro", "margem", "status"),
    "Completa": "#all",
}
#: cor da linha pelo desconto do menor preço sobre o teto
CORES_FAIXA = {"acima": ("#FDECEC", "#B91C1C"), "inviavel": ("#FDEBDD", "#9A3412"),
               "apertado": ("#FFF5D6", "#7A5B00"), "folga": ("#EAF6EF", "#14532D")}


_WIDGET_DESTRUIDO = ("invalid command name", "bad window path name", "application has been destroyed")


def widget_destruido(exc, val) -> bool:
    """True para o TclError de um callback que tocou num widget já destruído."""
    return (isinstance(exc, type) and issubclass(exc, tk.TclError)
            and any(t in str(val) for t in _WIDGET_DESTRUIDO))


def registrar_erro(texto):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now():%d/%m/%Y %H:%M:%S}]\n{texto}\n")
    except OSError:
        pass


def abrir_no_sistema(caminho):
    E.abrir_no_sistema(caminho)


class App(tk.Tk):
    versao = VERSAO

    def __init__(self, *, inicializar=True):
        """Cria a janela principal oculta. Com inicializar=True (testes e uso direto) executa todas as
        etapas e revela a janela; main() passa False para conduzi-las com a tela de carregamento."""
        super().__init__()
        self.withdraw()
        self.title("AtivaLICITEI — Gestão de Cotações e Custos")
        self.minsize(860, 480)
        self.report_callback_exception = self._erro_inesperado
        self.pronto = False
        self.tempos_inicializacao = []   # [(mensagem da etapa, segundos)] para diagnóstico e testes
        if inicializar:
            for _etapa in self.etapas_inicializacao():
                pass
            self.revelar()

    #: etapas reais da abertura: (mensagem exibida, percentual concluído ao INICIAR a etapa).
    #: Os pesos seguem a medição no PC (importações ~35 %, banco ~15 %, montagem das telas ~50 %).
    ETAPAS = (
        ("Carregando componentes do sistema…", 0),
        ("Carregando cotações, custos e relatórios…", 8),
        ("Carregando Radar, Dashboard e Análise IA…", 20),
        ("Preparando o banco de dados…", 32),
        ("Protegendo as credenciais…", 45),
        ("Carregando preferências…", 50),
        ("Montando a interface…", 56),
        ("Carregando licitações…", 70),
        ("Preparando o assistente Copiloto…", 78),
        ("Preparando a tela inicial…", 85),
    )

    def etapas_inicializacao(self):
        """Gerador: anuncia cada etapa (mensagem, % concluído) e a executa quando retomado. Tudo roda na
        thread principal (Tkinter e a conexão SQLite da interface são da thread principal)."""
        import time

        def etapa(i):
            return self.ETAPAS[i]

        relogio = [time.perf_counter()]

        def medir(i):
            agora = time.perf_counter()
            self.tempos_inicializacao.append((self.ETAPAS[i][0], round(agora - relogio[0], 3)))
            relogio[0] = agora

        yield etapa(0)
        carregar_modulos("nucleo")
        medir(0)
        yield etapa(1)
        carregar_modulos("cotacao")
        medir(1)
        yield etapa(2)
        carregar_modulos("paineis")
        medir(2)

        yield etapa(3)
        database.inicializar()                 # cria/migra o banco (backup antes de migrar)
        medir(3)
        yield etapa(4)
        self._preparar_credenciais()
        medir(4)

        yield etapa(5)
        E.aplicar_estilo(self)
        self._definir_icone()
        familias = set(tkfont.families(self))
        self.icones = ICONES_MDL2 if "Segoe MDL2 Assets" in familias else ICONES_TEXTO
        self.fonte_icone = "Segoe MDL2 Assets" if "Segoe MDL2 Assets" in familias else E.FONTE
        self.layout = ResponsiveLayoutManager(self, database.obter_config("ui_densidade", "Automático"),
                                              lambda modo: database.salvar_config("ui_densidade", modo))
        self._lateral_recolhida = False
        self.lic_id = None
        self.itens = []
        self.resultados = {}
        self._mapa_lic = {}
        self._selecao_atual = None
        self._trocando = False
        medir(5)

        yield etapa(6)
        self.radar_versao = RadarVersao(self, self.versao)   # consulta de versão: thread própria, depois
        self._montar_menu()
        self._montar_layout()
        self._atualizar_lateral()
        self._atalhos()
        self.protocol("WM_DELETE_WINDOW", self.sair)
        medir(6)

        yield etapa(7)
        self.carregar_licitacoes(int(database.obter_config("licitacao_ativa") or 0) or None)
        medir(7)
        yield etapa(8)
        self.copiloto = copiloto.Copiloto(self)  # v3.1: assistente contextual com avatar flutuante
        medir(8)

        yield etapa(9)
        self.abrir_dashboard()  # v2.4: o Dashboard é a tela inicial (consultas externas seguem assíncronas)
        self.after(1500, self._iniciar_worker_se_configurado)
        E.agendar(self, 120_000, self._backup_automatico)   # backup agendado também sem o Worker
        self._ligar_conectividade()  # monitor global de conectividade e modo offline
        medir(9)

    def revelar(self):
        """Mostra a janela principal já montada, maximizada, de uma vez (sem passar pelo tamanho normal)."""
        largura, altura = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{largura}x{altura}+0+0")   # o layout já é calculado no tamanho final
        try:
            self.state("zoomed")                    # no Windows, também torna a janela visível
        except tk.TclError:
            self.deiconify()
            try:
                self.attributes("-zoomed", True)
            except tk.TclError:
                pass
        if self.state() == "withdrawn":
            self.deiconify()
        self.pronto = True

    def _ligar_conectividade(self):
        import conectividade
        import conectividade_ui as CU
        self.rodape.indicador.atualizar(conectividade.monitor().estado_rapido())
        self._conectividade = CU.Ligacao(self, self._conectividade_mudou)
        conectividade.iniciar_monitor()
        self.bind("<Destroy>", self._parar_conectividade, add="+")

    def _parar_conectividade(self, e=None):
        if e is not None and e.widget is not self:
            return
        try:
            import conectividade
            conectividade.monitor().parar(0.5)
            if getattr(self, "_conectividade", None) is not None:
                self._conectividade.desligar()
        except Exception:  # noqa: BLE001
            pass

    def _conectividade_mudou(self, diag, anterior):
        """Chamado na thread do Tk quando chega um novo diagnóstico."""
        import conectividade as C
        self.rodape.indicador.atualizar(diag)
        offline = diag.estado == C.OFFLINE
        voltou = anterior is not None and anterior.estado == C.OFFLINE and not offline
        if getattr(self, "copiloto", None) is not None and hasattr(self.copiloto, "definir_offline"):
            self.copiloto.definir_offline(offline)
        dash = getattr(self, "dashboard", None)
        if dash is not None and hasattr(dash, "conectividade_mudou"):
            dash.conectividade_mudou(offline, voltou)

    def abrir_conectividade(self):
        import conectividade_ui as CU
        return CU.CentralConectividade.abrir(self)

    def _preparar_credenciais(self):
        """v3.2: cria a chave mestra do cofre neste usuário e migra as chaves do armazenamento anterior."""
        try:
            import credenciais
            self._credenciais_migradas = credenciais.preparar()
        except Exception:  # noqa: BLE001 - o cofre é auxiliar na abertura; a tela de Segurança mostra o problema
            self._credenciais_migradas = []

    def _definir_icone(self):
        """Ícone da janela e da barra de tarefas (símbolo do logotipo)."""
        try:
            png = resource_path("assets/icone.png")
            if os.path.exists(png):
                self._icone = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icone)
            ico = resource_path("assets/icone.ico")
            if sys.platform.startswith("win") and os.path.exists(ico):
                self.iconbitmap(default=str(ico))
        except tk.TclError:
            pass

    # ================================================================ layout
    # ---------------------------------------------------------------- v3.4+: navegação em páginas do mapa
    # Licitações (lista) › Itens da licitação › Item (abas de cotação, custos, preço e lance)
    def _mostrar_pagina(self, nome):
        paginas = {"lista": self.pg_lista, "itens": self.pg_itens, "item": self.pg_item}
        for k, pg in paginas.items():
            if k != nome:
                pg.grid_remove()
        paginas[nome].grid(row=0, column=0, sticky="nsew")
        self.pagina_mapa = nome
        if getattr(self, "copiloto", None) is not None and self.area.winfo_ismapped():
            self.copiloto.contexto_mudou()

    def etapa_mapa(self) -> str:
        """Etapa do mapa exibida (contexto do Copiloto)."""
        if self.pagina_mapa == "lista":
            return "licitacoes"
        if self.pagina_mapa == "itens":
            return "lista"
        p = self.painel
        return {str(p.q_detalhes): "detalhes", str(p.q_portfolio): "detalhes", str(p.q_cot): "fornecedores",
                str(p.q_cus): "custos", str(p.q_pre): "preco", str(p.q_lan): "lance"}.get(p.nb.select(), "")

    def mostrar_lista_licitacoes(self):
        """Primeiro nível: grid com todas as licitações."""
        if not self._confirmar_descarte():
            return False
        self._mostrar_mapa()
        self.pg_lista.recarregar()
        self._mostrar_pagina("lista")
        self.title("AtivaLICITEI — Mapa de cotação")
        self.pg_lista.tv.focus_set()
        return True

    def abrir_itens(self):
        """Segundo nível: itens da licitação ativa (sem licitação, volta à lista)."""
        if not self.lic_id:
            return self.mostrar_lista_licitacoes()
        if self.pagina_mapa == "item" and not self._confirmar_descarte():
            return False
        self._mostrar_mapa()
        self._mostrar_pagina("itens")
        lic = licitacoes.obter(self.lic_id) or {}
        self.title(f"AtivaLICITEI — Licitação {lic.get('numero', '')}")
        self.tv.focus_set()
        return True

    def abrir_item(self, item_id=None, aba=None):
        """Terceiro nível: o item em tela cheia, com as abas Detalhes/Portfólio/Cotações/Custos/Preço/Lance."""
        if item_id is not None and self.tv.exists(str(item_id)):
            self.tv.selection_set(str(item_id))
            self.tv.see(str(item_id))
        if not self.tv.selection():
            E.erro(self, "Selecione um item na tabela.", "Nenhum item selecionado")
            return False
        self._selecionou()
        if self.painel.item is None or str(self.painel.item["id"]) != self.tv.selection()[0]:
            return False   # o usuário cancelou a troca (alterações não salvas)
        self._mostrar_mapa()
        self._mostrar_pagina("item")
        if aba is not None:
            self.painel.nb.select(aba)
        self.painel._aba_alterada()
        self._atualizar_cab_item()
        return True

    def _navegar_item(self, passo):
        filhos = list(self.tv.get_children())
        if not filhos or not self.tv.selection():
            return
        i = filhos.index(self.tv.selection()[0]) if self.tv.selection()[0] in filhos else 0
        j = i + passo
        if 0 <= j < len(filhos):
            aba = self.painel.nb.select()
            self.abrir_item(int(filhos[j]), aba)

    def _atualizar_cab_item(self):
        if not hasattr(self, "lb_item_titulo"):
            return
        it = self.painel.item
        lic = licitacoes.obter(self.lic_id) if self.lic_id else None
        self.bc_item_lic.configure(text=f"Licitação {lic['numero']}" if lic else "Licitação")
        if not it:
            self.lb_item_titulo.configure(text="Nenhum item selecionado")
            self.lb_item_sub.configure(text="")
            self.bc_item_item.configure(text="Item")
            return
        filhos = list(self.tv.get_children())
        pos = filhos.index(str(it["id"])) + 1 if str(it["id"]) in filhos else 0
        self.bc_item_item.configure(text=f"Item {it['numero_item']}")
        self.lb_item_titulo.configure(text=f"Item {it['numero_item']} — {it['descricao']}")
        r = self.resultados.get(it["id"]) or cotacoes.calcular(it)
        partes = [f"{fmt_qtd(it['quantidade'])} {it.get('unidade') or ''}".strip(),
                  f"teto unitário {fmt_moeda(it['valor_max_unit'])}",
                  f"{MC.n_cotacoes(it)} de 3 cotações", STATUS_TABELA.get(r.situacao, r.situacao)]
        if pos:
            partes.append(f"{pos} de {len(filhos)} na lista")
        self.lb_item_sub.configure(text="  ·  ".join(p for p in partes if p))
        self.bt_item_ant.state(["!disabled"] if pos > 1 else ["disabled"])
        self.bt_item_prox.state(["!disabled"] if 0 < pos < len(filhos) else ["disabled"])

    def _voltar_mapa(self):
        if self.pagina_mapa == "item":
            self.abrir_itens()
        elif self.pagina_mapa == "itens":
            self.mostrar_lista_licitacoes()

    def licitacoes_alteradas(self, lid=None):
        self.carregar_licitacoes(self.lic_id)
        self.pg_lista.recarregar()
        self._dashboard_alterado()

    def _abrir_lista_mapa(self):
        """Compatibilidade: abre os itens da licitação ativa (ou a lista, se não houver)."""
        self.abrir_itens()

    def _abrir_edicao_mapa(self):
        if self.tv.selection():
            self.abrir_item(aba=self.painel.q_cot)

    def _migalha(self, pai, texto, acao=None):
        lb = tk.Label(pai, text=texto, font=(E.FONTE, 10), bg=E.FUNDO,
                      fg=E.VERDE_PETROLEO if acao else E.TEXTO_SUAVE, cursor="hand2" if acao else "")
        if acao:
            lb.bind("<Button-1>", lambda e: acao())
            lb.bind("<Enter>", lambda e: lb.configure(font=(E.FONTE, 10, "underline")))
            lb.bind("<Leave>", lambda e: lb.configure(font=(E.FONTE, 10)))
        lb.pack(side="left")
        return lb

    def _montar_menu(self):
        m = tk.Menu(self)
        arq = tk.Menu(m, tearoff=0)
        arq.add_command(label="Importar itens do Excel…", command=self.importar_excel)
        arq.add_command(label="Gerar planilha modelo de importação", command=self.gerar_modelo)
        arq.add_separator()
        arq.add_command(label="Backup e migração (exportar / importar)…",
                        command=lambda: self.configuracoes(aba="backup"))
        arq.add_command(label="Cópia rápida do banco de dados", command=self.backup)
        arq.add_command(label="Salvar cópia do banco como…", command=lambda: self.backup(escolher=True))
        arq.add_command(label="Abrir pasta de backups", command=lambda: abrir_no_sistema(database.BACKUP_DIR))
        arq.add_separator()
        arq.add_command(label="Sair", command=self.sair_confirmando)
        m.add_cascade(label="Arquivo", menu=arq)

        lic = tk.Menu(m, tearoff=0)
        lic.add_command(label="Carteira de licitações", command=self.abrir_licitacoes)
        lic.add_command(label="Buscar e copiar do Radar…", command=self.nova_licitacao, accelerator="Ctrl+L")
        lic.add_command(label="Abrir Radar Licitei", command=self.abrir_radar)
        lic.add_command(label="Prazos monitorados…", command=lambda: dashboard.DialogoPrazos(
            self, ao_alterar=self._dashboard_alterado))
        lic.add_separator()

        cadastro = tk.Menu(lic, tearoff=0)
        cadastro.add_command(label="Editar licitação ativa…", command=self.editar_licitacao)
        cadastro.add_separator()
        cadastro.add_command(label="Excluir licitação ativa…", command=self.excluir_licitacao)
        lic.add_cascade(label="Licitação ativa", menu=cadastro)

        itens = tk.Menu(lic, tearoff=0)
        itens.add_command(label="Novo item…", command=self.novo_item, accelerator="Ctrl+N")
        itens.add_command(label="Editar item…", command=self.editar_item, accelerator="F2")
        itens.add_separator()
        itens.add_command(label="Excluir item…", command=self.excluir_item, accelerator="Del")
        lic.add_cascade(label="Itens da licitação", menu=itens)

        custos = tk.Menu(lic, tearoff=0)
        custos.add_command(label="Composição de custos…", command=self.abrir_composicao)
        custos.add_command(label="Logística e deslocamento…", command=self.abrir_logistica)
        custos.add_command(label="Aplicar percentuais aos itens…", command=self.aplicar_percentuais)
        lic.add_cascade(label="Custos e precificação", menu=custos)
        m.add_cascade(label="Licitações", menu=lic)

        forn = tk.Menu(m, tearoff=0)
        forn.add_command(label="Abrir Portfólio", command=self.abrir_portfolio)
        m.add_cascade(label="Portfólio", menu=forn)

        rel = tk.Menu(m, tearoff=0)
        rel.add_command(label="Exportar cotação completa (Excel)", command=self.exportar_excel, accelerator="Ctrl+E")
        rel.add_command(label="Relatório estratégico de lances (IA)…", command=lambda: self.abrir_analise("estrategia"))
        rel.add_command(label="Análise com IA…", command=lambda: self.abrir_analise("diagnostico"))
        rel.add_command(label="Visão geral das licitações", command=self.abrir_licitacoes)
        rel.add_command(label="Abrir pasta de exportações", command=lambda: abrir_no_sistema(database.EXPORT_DIR))
        m.add_cascade(label="Relatórios", menu=rel)

        cfg = tk.Menu(m, tearoff=0)
        cfg.add_command(label="Geral e Inteligência Artificial (provedores)…", command=self.configuracoes)
        cfg.add_command(label="Dashboard (tela inicial)…", command=self.configurar_dashboard)
        cfg.add_command(label="Copiloto IA…", command=lambda: self.copiloto.configurar())
        cfg.add_command(label="Segurança e Credenciais…", command=self.seguranca_credenciais)
        cfg.add_command(label="Backup e migração…", command=lambda: self.configuracoes(aba="backup"))
        cfg.add_command(label="Conectividade e modo offline…", command=self.abrir_conectividade)
        cfg.add_command(label="WhatsApp Connect (Evolution API)…", command=self.abrir_whatsapp)
        cfg.add_command(label="Automações e Worker…", command=self.abrir_automacoes)
        cfg.add_command(label="Agente de IA…", command=self.abrir_agente)
        cfg.add_command(label="Histórico (execuções, mensagens e Worker)…", command=self.abrir_historico)
        cfg.add_command(label="Tipos de Despesas…", command=self.tipos_despesa)
        cfg.add_command(label="Dados da empresa e rotas…", command=self.dados_empresa)
        cfg.add_command(label="Veículos…", command=self.veiculos)
        dens = tk.Menu(cfg, tearoff=0)
        for modo in MODOS:
            dens.add_command(label=modo, command=lambda m=modo: self.layout.escolher(m))
        cfg.add_cascade(label="Densidade visual", menu=dens)
        cfg.add_separator()
        cfg.add_command(label="Verificar nova versão", command=lambda: self.radar_versao.verificar(manual=True))
        cfg.add_command(label="Sobre o AtivaLICITEI", command=self.sobre)
        cfg.add_command(label="Apoie o projeto…", command=lambda: self.sobre(apoio=True))
        m.add_cascade(label="Configurações", menu=cfg)
        self.config(menu=m)
        desp = tk.Menu(m, tearoff=0)
        desp.add_command(label="Composição de custos (despesas)…", command=self.abrir_composicao)
        desp.add_command(label="Logística e deslocamento…", command=self.abrir_logistica)
        desp.add_separator()
        desp.add_command(label="Tipos de despesas…", command=self.tipos_despesa)
        self.menus = {"licitacoes": lic, "relatorios": rel, "despesas": desp}

    def _montar_layout(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._montar_lateral()
        self.area_dialogos = E.AreaDialogos(self)

        area = ttk.Frame(self, padding=(8, 6, 8, 0))
        area.grid(row=0, column=1, sticky="nsew")
        self.area = area
        self.radar = None  # Radar Licitei: criado ao abrir (ocupa a mesma área do mapa de cotação)
        self.dashboard = None  # Dashboard (tela inicial): ocupa a mesma área
        self.paineis = {}      # v2.7: WhatsApp Connect, Automações, Agente de IA, Histórico (mesma área)
        area.columnconfigure(0, weight=1)

        # v3.4+: três páginas na mesma área — Licitações › Itens da licitação › Item
        area.rowconfigure(0, weight=1)
        self.pagina_mapa = "lista"
        self.pg_lista = mapa_lista_ui.PaginaLicitacoes(area, self)

        # ---- página 2: itens da licitação
        pg = self.pg_itens = ttk.Frame(area)
        pg.columnconfigure(0, weight=1)
        pg.rowconfigure(4, weight=1)
        trilha = ttk.Frame(pg)
        trilha.grid(row=0, column=0, sticky="ew")
        self._migalha(trilha, "‹ Licitações", self.mostrar_lista_licitacoes)
        topo = ttk.Frame(pg)
        topo.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        topo.columnconfigure(0, weight=1)
        self.lb_lic_titulo = tk.Label(topo, text="", font=(E.FONTE, 17, "bold"), bg=E.FUNDO, fg=E.TEXTO, anchor="w")
        self.lb_lic_titulo.grid(row=0, column=0, sticky="ew")
        self.lb_lic_status = tk.Label(topo, text="", font=E.F_NEGRITO, bg="#E3F1F1", fg=E.VERDE_PETROLEO, padx=8)
        self.lb_lic_status.grid(row=0, column=1, sticky="e", padx=(8, 6))
        ttk.Button(topo, text="Editar licitação", command=self.editar_licitacao).grid(row=0, column=2, sticky="e")
        self.lb_lic_info = tk.Label(topo, text="", font=E.F_PEQUENA, bg=E.FUNDO, fg=E.TEXTO_SUAVE, anchor="w", justify="left")
        self.lb_lic_info.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(1, 0))
        self.lb_lic_info.bind("<Configure>", lambda e: self.lb_lic_info.configure(wraplength=max(100, e.width-8)))

        cards = ttk.Frame(pg)
        cards.grid(row=2, column=0, sticky="ew", pady=(6, 4))
        self.cards = {}
        for i, (k, titulo, icone) in enumerate((("edital", "Valor máximo do edital", "edital"),
                                                ("custo", "Custo total operacional", "custo"),
                                                ("venda", "Valor total de venda", "venda"),
                                                ("lucro", "Lucro líquido estimado", "lucro"))):
            cards.columnconfigure(i, weight=1, uniform="card")
            self.cards[k] = self._card(cards, titulo, icone)
            self.cards[k]["frame"].grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 3, 0 if i == 3 else 3))

        acoes = ttk.Frame(pg)
        acoes.grid(row=3, column=0, sticky="ew", pady=(0, 5))
        ttk.Button(acoes, text="Composição de custos", command=self.abrir_composicao).pack(side="left", padx=(0, 4))
        ttk.Button(acoes, text="Logística", command=self.abrir_logistica).pack(side="left", padx=(0, 4))
        ttk.Button(acoes, text="Analisar licitação", command=lambda: self.abrir_analise("diagnostico")).pack(side="left", padx=(0, 4))
        ttk.Button(acoes, text="Relatório estratégico", command=lambda: self.abrir_analise("estrategia")).pack(side="left")
        ttk.Button(acoes, text="Cotação com IA", style="Accent.TButton", command=self.abrir_cotacao_ia).pack(side="right")
        self._montar_tabela(pg).grid(row=4, column=0, sticky="nsew")

        # ---- página 3: item em tela cheia
        pi = self.pg_item = ttk.Frame(area)
        pi.columnconfigure(0, weight=1)
        pi.rowconfigure(2, weight=1)
        trilha = ttk.Frame(pi)
        trilha.grid(row=0, column=0, sticky="ew")
        self._migalha(trilha, "‹ Licitações", self.mostrar_lista_licitacoes)
        self._migalha(trilha, "  ›  ")
        self.bc_item_lic = self._migalha(trilha, "Licitação", self.abrir_itens)
        self._migalha(trilha, "  ›  ")
        self.bc_item_item = self._migalha(trilha, "Item")
        topo = ttk.Frame(pi)
        topo.grid(row=1, column=0, sticky="ew", pady=(2, 5))
        topo.columnconfigure(0, weight=1)
        self.lb_item_titulo = tk.Label(topo, text="", font=(E.FONTE, 14, "bold"), bg=E.FUNDO, fg=E.TEXTO,
                                       anchor="w", justify="left")
        self.lb_item_titulo.grid(row=0, column=0, sticky="ew")
        self.lb_item_titulo.bind("<Configure>", lambda e: self.lb_item_titulo.configure(wraplength=max(100, e.width-8)))
        self.lb_item_sub = tk.Label(topo, text="", font=E.F_PEQUENA, bg=E.FUNDO, fg=E.TEXTO_SUAVE, anchor="w")
        self.lb_item_sub.grid(row=1, column=0, sticky="ew")
        nav = ttk.Frame(topo)
        nav.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
        self.bt_item_ant = ttk.Button(nav, text="‹ Item anterior", command=lambda: self._navegar_item(-1))
        self.bt_item_ant.pack(side="left")
        self.bt_item_prox = ttk.Button(nav, text="Próximo item ›", command=lambda: self._navegar_item(1))
        self.bt_item_prox.pack(side="left", padx=4)
        ttk.Button(nav, text="Editar dados do item", command=self.editar_item).pack(side="left")
        ttk.Button(nav, text="Voltar aos itens", style="Contorno.TButton", command=self.abrir_itens).pack(side="left", padx=(4, 0))

        self.painel = cotacoes.PainelItem(pi, ao_salvar=self._item_salvo)
        self.painel.grid(row=2, column=0, sticky="nsew")
        nb = self.painel.nb
        nb.select(self.painel.q_detalhes)
        self.painel._aba_alterada()
        nb.bind("<<NotebookTabChanged>>", lambda e: self.copiloto.contexto_mudou() if getattr(self,"copiloto",None) and self.area.winfo_ismapped() else None, add="+")
        self.bind_all("<Alt-Left>", lambda e: self._voltar_mapa() if self.area.winfo_ismapped() else None)
        self._mostrar_pagina("lista")

        # ---- barra de status
        self.rodape = RodapeGlobal(self)
        self.rodape.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.lb_banco, self.lb_status = self.rodape.lb_banco, self.rodape.lb_status

    def _montar_lateral(self):
        lat = tk.Frame(self, bg=LATERAL, width=236)
        self._lateral = lat
        lat.grid(row=0, column=0, rowspan=2, sticky="ns")
        lat.grid_propagate(False)
        lat.pack_propagate(False)
        marca = tk.Frame(lat, bg=LATERAL)
        self._marca = marca
        self._toggle_nav = UI.icone(lat, "menu", "#C8D8E5", LATERAL, 18)
        self._toggle_nav.pack(anchor="e", padx=10, pady=(8, 2))
        self._toggle_nav.bind("<Button-1>", lambda e: self._alternar_lateral())
        tooltip(self._toggle_nav, "Recolher ou expandir menu")
        marca.pack(fill="x", padx=14, pady=(5, 10))
        logo = os.path.join(database.ASSETS_DIR, "logo.png")
        self._logo_img = None
        if os.path.exists(logo):
            import sobre_ui  # redimensiona com Pillow (LANCZOS); sem Pillow, subsample do Tk
            self._logo_img = sobre_ui.imagem(logo, LOGO_ALTURA, LATERAL)
        if self._logo_img:  # logotipo (versão clara) já contém o nome AtivaLICITEI; centralizado no menu
            tk.Label(marca, image=self._logo_img, bg=LATERAL).pack(anchor="center")
        else:
            tk.Label(marca, text="▲", fg="#2EC4B6", bg=LATERAL, font=(E.FONTE, 24, "bold")).pack(
                side="left", padx=(0, 8))
            nome = tk.Frame(marca, bg=LATERAL)
            nome.pack(side="left")
            tk.Label(nome, text="Ativa", fg=E.BRANCO, bg=LATERAL, font=(E.FONTE, 16, "bold")).pack(side="left")
            tk.Label(nome, text="LICITEI", fg="#2EC4B6", bg=LATERAL, font=(E.FONTE, 16)).pack(side="left")
        tk.Frame(lat, bg=LATERAL, height=4).pack(fill="x")   # respiro entre a logomarca e o menu
        # v2.8: abaixo do botão Sair não há mais nada (créditos, versão e banco ficam no rodapé global / Sobre)

        self.nav = {}
        for chave, rotulo, acao in (("dashboard", "Dashboard", self.abrir_dashboard),
                                    ("radar", "Radar Licitei", self.abrir_radar),
                                    ("licitacoes", "Licitações", lambda: self._popup("licitacoes")),
                                    ("fornecedores", "Portfólio", self.abrir_portfolio),
                                    ("cotacoes", "Cotações", self.mostrar_lista_licitacoes),
                                    ("despesas", "Despesas", lambda: self._popup("despesas")),
                                    ("ia", "Viabilidade", lambda: self.abrir_analise("diagnostico")),
                                    ("relatorios", "Relatórios", lambda: self._popup("relatorios")),
                                    ("automacoes", "Automações", self.abrir_automacoes),
                                    ("whatsapp", "WhatsApp Connect", self.abrir_whatsapp),
                                    ("config", "Configurações", self.configuracoes)):
            if chave == "despesas":  # telas que trabalham sobre o mapa de cotação
                acao = (lambda a: lambda: (self._mostrar_mapa(), a()))(acao)
            self.nav[chave] = self._botao_nav(lat, chave, rotulo, acao)
        # Agente de IA e Histórico continuam acessíveis pela Central de Automações e pelo menu Configurações
        tk.Frame(lat, bg="#2C4A6B", height=1).pack(fill="x", padx=20, pady=(10, 8))
        self.bt_sair = self._botao_nav(lat, "sair", "Sair", self.sair_confirmando)
        self._marcar_nav("cotacoes")

    def _botao_nav(self, pai, chave, rotulo, acao):
        f = tk.Frame(pai, bg=LATERAL, cursor="hand2")
        f.pack(fill="x", padx=8, pady=1)
        ic = UI.icone(f, chave, "#C8D8E5", LATERAL, 18)
        ic.pack(side="left", padx=(10, 9), pady=4)
        lb = tk.Label(f, text=rotulo, font=(E.FONTE, 10), fg=E.BRANCO, bg=LATERAL, anchor="w")
        lb.pack(side="left", fill="x", expand=True)
        widgets = (f, ic, lb)

        def pintar(cor):
            if getattr(self, "_encerrando", False) or not f.winfo_exists():
                return                     # menu já destruído (fechamento): nada a pintar
            for w in widgets:
                w.configure(bg=cor)
            UI.desenhar(ic, chave, "#58DBBD" if cor == LATERAL_ATIVO else "#C8D8E5", 18)
            lb.configure(fg=E.BRANCO if cor == LATERAL_ATIVO else "#D7E3EC")

        for w in widgets:
            w.bind("<Button-1>", lambda e: (self._ultimo_nav_xy.__setitem__(0, (e.x_root, e.y_root)), acao()))
            w.bind("<Enter>", lambda e: pintar(LATERAL_HOVER) if f.cget("bg") != LATERAL_ATIVO else None)
            w.bind("<Leave>", lambda e: pintar(LATERAL) if f.cget("bg") != LATERAL_ATIVO else None)
        tooltip(ic, rotulo, lambda: self._lateral_recolhida)
        return {"frame": f, "pintar": pintar, "label": lb, "icon": ic, "rotulo": rotulo}

    def _alternar_lateral(self):
        self._lateral_recolhida = not self._lateral_recolhida
        self._atualizar_lateral()

    def _atualizar_lateral(self):
        if not hasattr(self, 'nav') or not hasattr(self, 'bt_sair') or self._encerrando:
            return
        recolhida = self._lateral_recolhida
        self._lateral.configure(width=56 if recolhida else (190 if self.layout.atual == 'Compacto' else 236))
        if recolhida:
            self._marca.pack_forget()
        elif not self._marca.winfo_manager():
            self._marca.pack(fill='x', padx=14, pady=(5, 10), after=self._toggle_nav)
        for b in [*self.nav.values(), self.bt_sair]:
            if recolhida:
                b['label'].pack_forget()
                b['icon'].pack_configure(padx=2)
            else:
                b['icon'].pack_configure(padx=(10,8))
                b['label'].pack(side='left', fill='x', expand=True)

    _ultimo_nav_xy = [(0, 0)]

    def _marcar_nav(self, chave):
        if self._encerrando:
            return                         # fechando: as telas disparam <Destroy> com o menu já destruído
        if chave == "cotacoes":
            visivel = next((k for k, p in getattr(self, "paineis", {}).items() if p.winfo_ismapped()), None)
            if visivel:
                chave = visivel
            elif getattr(self, "radar", None) is not None and self.radar.winfo_ismapped():
                chave = "radar"
            elif getattr(self, "dashboard", None) is not None and self.dashboard.winfo_ismapped():
                chave = "dashboard"
        if chave in ("agente", "historico"):   # telas abertas a partir de Automações
            chave = "automacoes"
        for k, b in self.nav.items():
            b["pintar"](LATERAL_ATIVO if k == chave else LATERAL)
        if getattr(self, "copiloto", None) is not None:
            self.copiloto.contexto_mudou(chave)

    def _popup(self, menu):
        x, y = self._ultimo_nav_xy[0]
        self.menus[menu].tk_popup(x, y)

    def _card(self, pai, titulo, icone):
        f = tk.Frame(pai, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        ic = tk.Label(f, text=self.icones[icone], font=(self.fonte_icone, 13), fg=E.VERDE_PETROLEO, bg="#E3F1F1",
                      width=3, height=1)
        ic.grid(row=0, column=0, rowspan=3, padx=(6, 6), pady=4, ipady=2)
        tk.Label(f, text=titulo, font=E.F_PEQUENA, fg=E.TEXTO, bg=E.BRANCO).grid(row=0, column=1, sticky="sw",
                                                                                   pady=(3, 0))
        valor = tk.Label(f, text="—", font=(E.FONTE, 14, "bold"), fg=E.TEXTO, bg=E.BRANCO)
        valor.grid(row=1, column=1, sticky="w")
        sub = tk.Label(f, text="", font=E.F_PEQUENA, fg=E.TEXTO_SUAVE, bg=E.BRANCO)
        sub.grid(row=2, column=1, sticky="nw", pady=(0, 3))
        return {"frame": f, "valor": valor, "sub": sub}

    def _montar_tabela(self, pai):
        caixa = tk.Frame(pai, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        caixa.columnconfigure(0, weight=1)
        caixa.rowconfigure(2, weight=1)

        barra = tk.Frame(caixa, bg=E.BRANCO)
        barra.grid(row=0, column=0, sticky="ew", padx=6, pady=4)
        self.var_busca = tk.StringVar()
        busca = ttk.Entry(barra, textvariable=self.var_busca, width=21)
        busca.pack(side="left")
        self._placeholder(busca, self.var_busca, "🔍  Buscar item ou fornecedor…")
        self.var_filtro = tk.StringVar(value=FILTROS[0])
        cb = ttk.Combobox(barra, textvariable=self.var_filtro, values=FILTROS, state="readonly", width=17)
        cb.pack(side="left", padx=(8, 6))
        self.var_visao = tk.StringVar(value=database.obter_config("mapa_visao", "Cotação") or "Cotação")
        if self.var_visao.get() not in VISOES:
            self.var_visao.set("Cotação")
        cbv = ttk.Combobox(barra, textvariable=self.var_visao, values=list(VISOES), state="readonly", width=9)
        cbv.pack(side="left")
        ttk.Button(barra, text="Abrir item ›", style="Contorno.TButton", command=self.abrir_item).pack(side="left", padx=4)
        cbv.bind("<<ComboboxSelected>>", lambda e: self._aplicar_visao(salvar=True))
        cb.bind("<<ComboboxSelected>>", lambda e: self.preencher_tabela())
        self.var_busca.trace_add("write", lambda *a: self.preencher_tabela())

        self.menu_cot = tk.Menu(self, tearoff=0)
        for rot, cmd in (("Replicar cotações para os itens idênticos", self.replicar_identicos),
                         ("Preços de referência do item…", self.precos_referencia),
                         ("Gerar pedido de cotação aos fornecedores…", self.pedido_cotacao),
                         ("Pedidos de cotação enviados…", self.pedidos_enviados),
                         (None, None),
                         ("Importar Excel…", self.importar_excel), ("Exportar Excel", self.exportar_excel)):
            if rot is None:
                self.menu_cot.add_separator()
            else:
                self.menu_cot.add_command(label=rot, command=cmd)
        mb = ttk.Menubutton(barra, text="Ferramentas ▾", menu=self.menu_cot, style="Contorno.TButton")
        mb.pack(side="right")
        ttk.Button(barra, text="Excluir item", style="Perigo.TButton", command=self.excluir_item).pack(side="right")
        ttk.Button(barra, text="Editar item", command=self.editar_item).pack(side="right", padx=6)
        ttk.Button(barra, text="＋ Novo item", style="Accent.TButton", command=self.novo_item).pack(side="right", padx=(6, 0))

        self.lb_alerta = tk.Label(caixa, text="", bg=E.FUNDO_NEGATIVO, fg=E.NEGATIVO, font=E.F_NEGRITO, anchor="w",
                                  padx=6, pady=2)

        colunas = [("item", "Item", 46, "center"), ("grupo", "Idênt.", 50, "center"),
                   ("descricao", "Descrição", 230, "w"),
                   ("qtd", "Qtd.", 52, "center"), ("teto_unit", "Teto unitário", 96, "e"),
                   ("teto_total", "Teto total", 110, "e"),
                   ("f1", "Fornecedor 1", 112, "w"), ("c1", "Cotação 1", 92, "e"),
                   ("f2", "Fornecedor 2", 112, "w"), ("c2", "Cotação 2", 92, "e"),
                   ("f3", "Fornecedor 3", 112, "w"), ("c3", "Cotação 3", 92, "e"),
                   ("menor", "Menor preço", 96, "e"), ("desconto", "Desc. s/ teto", 84, "e"),
                   ("ref", "Ref. mercado", 100, "e"), ("custo", "Custo total", 130, "e"),
                   ("venda_unit", "Venda unitária", 125, "e"), ("venda_total", "Venda total", 130, "e"),
                   ("lucro", "Lucro", 120, "e"), ("margem", "Margem", 80, "e"), ("status", "Status", 135, "w")]
        quadro, self.tv = E.tabela_com_rolagem(caixa, colunas, alturas=8, selectmode="browse")
        quadro.grid(row=2, column=0, sticky="nsew", padx=1, pady=(0, 1))
        self.tv.tag_configure("pendente", background="#FFFBF2")
        self.tv.tag_configure("positivo", foreground=E.TEXTO)
        self.tv.tag_configure("alerta", background=E.FUNDO_NEGATIVO, foreground=E.NEGATIVO)
        self.tv.tag_configure("prejuizo", background=E.FUNDO_NEGATIVO, foreground=E.NEGATIVO)
        for k, (fundo, texto) in CORES_FAIXA.items():
            self.tv.tag_configure("f_" + k, background=fundo, foreground=texto)
        self.tv.tag_configure("vermelho", foreground=E.NEGATIVO)
        self.tv.bind("<<TreeviewSelect>>", self._selecionou)
        self.tv.bind("<Double-1>", self._duplo_clique)
        self.tv.bind("<Return>", lambda e: self.abrir_item())
        self.tv.bind("<Delete>", lambda e: self.excluir_item())
        self.tv.bind("<Button-3>", self._menu_contexto)
        self.editor = MCU.EditorCelula(self.tv, self._valor_celula, self._opcoes_fornecedor, self._salvar_celula,
                                      colunas=("c1", "c2", "c3"))
        self.dica = MCU.DicaTabela(self.tv, self._texto_dica)
        self._aplicar_visao()

        # ---- progresso + legenda das cores
        rod = tk.Frame(caixa, bg=E.BRANCO)
        rod.grid(row=3, column=0, sticky="ew", padx=6, pady=(2, 3))
        self.lb_prog = tk.Label(rod, text="", bg=E.BRANCO, fg=E.TEXTO, font=E.F_NEGRITO, anchor="w")
        self.lb_prog.pack(side="left")
        self.pb_prog = ttk.Progressbar(rod, length=90, maximum=100, style="Progresso.Horizontal.TProgressbar")
        self.pb_prog.pack(side="left", padx=(8, 14))
        ref = MC.referencia_margem()
        for k, rot in (("folga", "folga"), ("apertado", f"desconto < {fmt_pct(ref, '—').replace(' ', '')}"
                                                       if ref is not None else "apertado"),
                       ("inviavel", "mín. > teto"), ("acima", "acima do teto")):
            fundo, texto = CORES_FAIXA[k]
            tk.Label(rod, text=f" {rot} ", bg=fundo, fg=texto, font=E.F_PEQUENA).pack(side="left", padx=(0, 4))
        self.var_replicar = tk.BooleanVar(value=database.obter_config("mapa_replicar_identicos", "1") != "0")
        ttk.Checkbutton(rod, text="Replicar em idênticos", variable=self.var_replicar, style="Branco.TCheckbutton",
                        command=lambda: database.salvar_config("mapa_replicar_identicos",
                                                               "1" if self.var_replicar.get() else "0")).pack(
            side="right")
        return caixa

    def _placeholder(self, entry, var, texto):
        def foco_in(_):
            if entry.cget("foreground") == E.TEXTO_SUAVE:
                entry.configure(foreground=E.TEXTO)
                self._sem_trace = True
                var.set("")
                self._sem_trace = False

        def foco_out(_):
            if not var.get():
                self._sem_trace = True
                var.set(texto)
                self._sem_trace = False
                entry.configure(foreground=E.TEXTO_SUAVE)
        self._sem_trace = True
        var.set(texto)
        self._sem_trace = False
        entry.configure(foreground=E.TEXTO_SUAVE)
        self._texto_busca_vazio = texto
        entry.bind("<FocusIn>", foco_in)
        entry.bind("<FocusOut>", foco_out)

    def _atalhos(self):
        self.bind_all("<Control-n>", lambda e: self.novo_item())
        self.bind_all("<Control-l>", lambda e: self.nova_licitacao())
        self.bind_all("<Control-e>", lambda e: self.exportar_excel())
        self.bind_all("<Control-s>", lambda e: self.painel.salvar())
        self.bind_all("<F2>", lambda e: self.editar_item())

    # ================================================================ dados
    def carregar_licitacoes(self, selecionar=None):
        """Define a licitação ativa (a mesma se ainda existir) e recarrega seus itens."""
        ids = [lic["id"] for lic in licitacoes.listar()]
        if selecionar not in ids:
            selecionar = self.lic_id if self.lic_id in ids else (ids[0] if ids else None)
        if selecionar != self.lic_id:
            self._selecao_atual = None
        self.lic_id = selecionar
        database.salvar_config("licitacao_ativa", selecionar or "")
        self.recarregar_itens()
        if getattr(self, "pg_lista", None) is not None and self.pg_lista.winfo_ismapped():
            self.pg_lista.recarregar()
        if not ids and self.pagina_mapa != "lista":
            self._mostrar_pagina("lista")

    def recarregar_itens(self, manter=None):
        self.itens = cotacoes.listar_itens(self.lic_id) if self.lic_id else []
        self.resultados = {it["id"]: cotacoes.calcular(it) for it in self.itens}
        self.grupos = MC.grupos_identicos(self.itens)
        self.refs = MC.referencias(self.lic_id) if self.lic_id else {}
        self.ref_margem = MC.referencia_margem()
        self.preencher_tabela(manter)
        self.atualizar_cards()
        self.atualizar_status()
        if getattr(self, "copiloto", None) is not None:
            self.copiloto.contexto_mudou()

    def _filtrado(self, it, r):
        busca = self.var_busca.get().strip().lower()
        if busca and busca != self._texto_busca_vazio.lower():
            alvo = " ".join([it["numero_item"], it["descricao"]] +
                            [c["fornecedor_nome"] for c in it["cotacoes"]]).lower()
            if busca not in alvo:
                return False
        f = self.var_filtro.get()
        s = r.situacao
        n = MC.n_cotacoes(it)
        if f == "Sem cotação":
            return r.preco_compra_unit is None
        if f == "Só 1 fornecedor":
            return n == 1
        if f == "Cotação vencida":
            return bool(MC.cotacoes_vencidas(it))
        if f == "Itens idênticos":
            return it["id"] in self.grupos
        return (f == FILTROS[0] or (f == "Cotação pendente" and s == "Cotação pendente")
                or (f == "Precificação pendente" and s == "Precificação pendente") or (f == "OK" and s == "OK")
                or (f == "Acima do teto / inviável" and (r.acima_teto or r.minimo_acima_teto))
                or (f == "Com prejuízo" and r.lucro is not None and r.lucro < ZERO))

    def preencher_tabela(self, manter=None):
        if getattr(self, "_sem_trace", False):
            return
        manter = manter or self._selecao_atual
        self._trocando = True
        self.tv.delete(*self.tv.get_children())
        n = 0
        for it in self.itens:
            r = self.resultados[it["id"]]
            if not self._filtrado(it, r):
                continue
            cot = it["cotacoes"]

            vencidas = MC.cotacoes_vencidas(it)

            def preco(j):
                p = cot[j]["preco_unit"]
                if p is None:
                    return "—"
                return (("⌛ " if j + 1 in vencidas else "") + ("★ " if r.idx_menor == j else "")
                        + fmt_moeda(p).replace("R$ ", ""))

            def forn(j):
                nome = cot[j]["fornecedor_nome"] or ("—" if cot[j]["preco_unit"] is None else f"Fornecedor {j + 1}")
                return ("✔ " if r.idx_usado == j and not r.aquisicao_manual and nome != "—" else "") + nome

            s = r.situacao
            fx, desc = MC.faixa(it, r, self.ref_margem)
            if fx:  # v3.0: cor pelo desconto do menor preço sobre o teto
                tags = ["f_" + fx]
            else:
                tags = ["par" if n % 2 == 0 else "impar"]
                if s in ("Cotação pendente", "Precificação pendente"):
                    tags.append("pendente")
                elif s == "Prejuízo":
                    tags.append("prejuizo")
                elif s != "OK":
                    tags.append("alerta")
            sem = lambda v: fmt_moeda(v).replace("R$ ", "") if v is not None else "—"  # noqa: E731
            g = self.grupos.get(it["id"])
            self.tv.insert("", "end", iid=str(it["id"]), tags=tags, values=(
                it["numero_item"], g["grupo"] if g else "", it["descricao"], fmt_qtd(it["quantidade"]),
                sem(it["valor_max_unit"]),
                sem(r.teto_total), forn(0), preco(0), forn(1), preco(1), forn(2), preco(2), sem(r.menor_preco),
                fmt_pct(desc).replace(" %", "%") if desc is not None else "—",
                MC.texto_referencia(self.refs.get(it["id"])),
                sem(r.custo_total), sem(r.venda_unit), sem(r.venda_total), sem(r.lucro),
                fmt_pct(r.margem_efetiva), STATUS_TABELA.get(s, s)))
            n += 1
        self._trocando = False
        if manter and self.tv.exists(str(manter)):
            self.tv.selection_set(str(manter))
            self.tv.see(str(manter))
            if self.painel.item is None or self.painel.item["id"] != manter:
                self.painel.carregar(manter)
        elif self.tv.get_children():
            primeiro = self.tv.get_children()[0]
            self.tv.selection_set(primeiro)
        else:
            self._selecao_atual = None
            self.painel.carregar(None)
            if self.pagina_mapa == "item":
                self._mostrar_pagina("itens")
        self._atualizar_cab_item()

    def _selecionou(self, _=None):
        if self._trocando:
            return
        sel = self.tv.selection()
        novo = int(sel[0]) if sel else None
        if novo == self._selecao_atual:
            return
        if not self._confirmar_descarte():
            self._trocando = True
            if self._selecao_atual and self.tv.exists(str(self._selecao_atual)):
                self.tv.selection_set(str(self._selecao_atual))
            self._trocando = False
            return
        self._selecao_atual = novo
        self.painel.carregar(novo)
        self._atualizar_cab_item()
        if getattr(self, "copiloto", None) is not None:
            self.copiloto.contexto_mudou()

    def _confirmar_descarte(self) -> bool:
        """Se houver alterações não salvas no painel, pergunta o que fazer. True = pode prosseguir."""
        if not self.painel.alterado:
            return True
        resp = messagebox.askyesnocancel(
            "Alterações não salvas",
            f"O item {self.painel.item['numero_item']} tem alterações não salvas.\n\nDeseja salvá-las agora?",
            parent=self)
        if resp is None:
            return False
        if resp:
            return self.painel.salvar()
        self.painel.alterado = False
        return True

    def _item_salvo(self, item_id):
        self._selecao_atual = item_id
        self.recarregar_itens(manter=item_id)
        g = self.grupos.get(item_id)
        it = self._item(item_id)
        if g and it and MC.tem_cotacao(it):
            difere = [self._item(i) for i in g["ids"] if i != item_id
                      and MC.assinatura_cotacoes(self._item(i)) != MC.assinatura_cotacoes(it)]
            if difere and E.confirmar(self, "Itens idênticos",
                                      f"Os itens {', '.join(d['numero_item'] for d in difere)} têm a mesma descrição. "
                                      f"Replicar neles as cotações do item {it['numero_item']}?"):
                MC.replicar_cotacoes(item_id, [d["id"] for d in difere])
                self.recarregar_itens(manter=item_id)

    def atualizar_progresso(self):
        p = MC.progresso(self.itens, self.resultados)
        self.progresso = p
        self.lb_prog.configure(text=p.texto if self.lic_id else "")
        self.pb_prog.configure(value=round(p.fracao * 100))

    def atualizar_cards(self):
        self.atualizar_progresso()
        lic = licitacoes.obter(self.lic_id) if self.lic_id else None
        if not lic:
            for c in self.cards.values():
                c["valor"].configure(text="—", fg=E.TEXTO)
                c["sub"].configure(text="")
            self.lb_lic_info.configure(text="")
            self.lb_lic_titulo.configure(text="Nenhuma licitação selecionada")
            self.lb_lic_status.configure(text="")
            self.lb_alerta.grid_forget()
            return
        s = resumir_licitacao([(it["numero_item"], self.resultados[it["id"]]) for it in self.itens],
                              lic["valor_maximo_global"])
        c = self.cards
        c["edital"]["valor"].configure(text=fmt_moeda(s.valor_edital))
        c["edital"]["sub"].configure(text="Valor global informado" if lic["valor_maximo_global"] is not None
                                     else f"Soma dos tetos de {s.total_itens} itens")
        c["custo"]["valor"].configure(text=fmt_moeda(s.custo_total) if s.itens_cotados else "—")
        c["custo"]["sub"].configure(text=f"{s.itens_cotados} de {s.total_itens} itens com custo apurado")
        c["venda"]["valor"].configure(text=fmt_moeda(s.venda_total) if s.itens_precificados else "—",
                                      fg=E.NEGATIVO if s.venda_acima_edital else E.TEXTO)
        c["venda"]["sub"].configure(text=("Acima do valor do edital!" if s.venda_acima_edital else
                                          f"{s.itens_precificados} de {s.total_itens} itens precificados"),
                                    fg=E.NEGATIVO if s.venda_acima_edital else E.TEXTO_SUAVE)
        if s.itens_precificados:
            cor = E.POSITIVO if s.lucro_total > ZERO else E.NEGATIVO
            c["lucro"]["valor"].configure(text=fmt_moeda(s.lucro_total), fg=cor)
            c["lucro"]["sub"].configure(text=f"Margem efetiva {fmt_pct(s.margem_efetiva)}")
        else:
            c["lucro"]["valor"].configure(text="—", fg=E.TEXTO)
            c["lucro"]["sub"].configure(text="Aguardando formação de preço")
        info = [lic["orgao"], lic["municipio"],
                f"Abertura {licitacoes.data_iso_para_br(lic['data_abertura'])}" if lic["data_abertura"] else "",
                lic.get("objeto") or ""]
        self.lb_lic_info.configure(text="  ·  ".join(x for x in info if x))
        self.lb_lic_titulo.configure(text=f"Licitação {lic['numero']}")
        self.lb_lic_status.configure(text=lic["status"] or "")

        alertas = []
        if s.itens_acima_teto:
            alertas.append(f"Itens acima do teto: {', '.join(s.itens_acima_teto)}")
        if s.itens_prejuizo:
            alertas.append(f"Itens com prejuízo: {', '.join(s.itens_prejuizo)}")
        if s.venda_acima_edital:
            alertas.append("Venda total acima do valor do edital")
        if self.progresso.vencidas:
            alertas.append(f"Cotações vencidas: itens {', '.join(self.progresso.vencidas)}")
        ped = MC.resumo_pedidos(self.lic_id)
        if ped["atrasados"]:
            alertas.append(f"{ped['atrasados']} pedido(s) de cotação sem resposta no prazo")
        if alertas:
            self.lb_alerta.configure(text="⚠  " + "   |   ".join(alertas))
            self.lb_alerta.grid(row=1, column=0, sticky="ew", padx=6, pady=(0, 3))
        else:
            self.lb_alerta.grid_forget()

    def atualizar_status(self):
        st = database.estatisticas()
        self.rodape.definir_status(
            st['caminho'], f"{st['licitacoes']} licitações · {st['itens']} itens · "
                           f"{st['fornecedores']} fornecedores  ·  {st['tamanho_kb']:.0f} KB  ·  "
                           f"atualizado às {datetime.now():%H:%M:%S}")

    def resumo_de(self, lid):
        lic = licitacoes.obter(lid)
        itens = cotacoes.listar_itens(lid)
        return resumir_licitacao([(i["numero_item"], cotacoes.calcular(i)) for i in itens], lic["valor_maximo_global"])

    # ================================================================ ações
    def _exige_licitacao(self) -> bool:
        if not self.lic_id:
            E.erro(self, "Busque e copie uma licitação pelo Radar ou selecione uma existente.", "Nenhuma licitação")
            return False
        return True

    def _item_selecionado(self):
        sel = self.tv.selection()
        if not sel:
            E.erro(self, "Selecione um item na tabela.", "Nenhum item selecionado")
            return None
        return int(sel[0])

    def nova_licitacao(self):
        self.abrir_radar(copia=True)

    # ---------------------------------------------------------------- Radar Licitei
    def abrir_radar(self, copia=False):
        if not self._confirmar_descarte():
            return
        if self.radar is None:
            self.radar = radar.PainelRadar(self, self)
        self._esconder_paineis()
        self.area.grid_remove()
        if self.dashboard is not None:
            self.dashboard.grid_remove()
        self.radar.grid(row=0, column=1, sticky="nsew")
        self.radar.modo_copia(copia)
        self.title("AtivaLICITEI — Radar Licitei")
        self._marcar_nav("radar")

    def _mostrar_mapa(self):
        trocou = self._esconder_paineis()
        if getattr(self, "radar", None) is not None and self.radar.winfo_ismapped():
            self.radar.grid_remove()
            self.radar.modo_copia(False)
            trocou = True
        if getattr(self, "dashboard", None) is not None and self.dashboard.winfo_ismapped():
            self.dashboard.grid_remove()
            trocou = True
        if trocou:
            self.area.grid()
            self.title("AtivaLICITEI — Gestão de Cotações e Custos")
            self._marcar_nav("cotacoes")

    # ---------------------------------------------------------------- Dashboard (tela inicial)
    def abrir_dashboard(self):
        if not self._confirmar_descarte():
            return
        self._esconder_paineis()
        self.area.grid_remove()
        if self.radar is not None:
            self.radar.grid_remove()
            self.radar.modo_copia(False)
        if self.dashboard is None:
            self.dashboard = dashboard.PainelDashboard(self, self)
            self.dashboard.grid(row=0, column=1, sticky="nsew")
        else:
            self.dashboard.grid(row=0, column=1, sticky="nsew")
            self.dashboard.atualizar_indicadores()  # dados alterados em outras telas
        self.title("AtivaLICITEI — Dashboard")
        self._marcar_nav("dashboard")

    # ---------------------------------------------------------------- v2.7: telas de automação
    def _esconder_paineis(self) -> bool:
        escondeu = False
        for p in getattr(self, "paineis", {}).values():
            if p.winfo_ismapped():
                p.grid_remove()
                escondeu = True
        return escondeu

    def _abrir_painel(self, chave, fabrica, titulo):
        if not self._confirmar_descarte():
            return None
        self._esconder_paineis()
        self.area.grid_remove()
        if self.radar is not None:
            self.radar.grid_remove()
            self.radar.modo_copia(False)
        if self.dashboard is not None:
            self.dashboard.grid_remove()
        p = self.paineis.get(chave)
        if p is None:
            p = self.paineis[chave] = fabrica(self, self)
        elif hasattr(p, "carregar"):
            p.carregar()
        elif hasattr(p, "atualizar"):
            p.atualizar()
        p.grid(row=0, column=1, rowspan=1, sticky="nsew")
        self.title(f"AtivaLICITEI — {titulo}")
        self._marcar_nav(chave)
        return p

    def abrir_whatsapp(self):
        import whatsapp
        self._abrir_painel("whatsapp", whatsapp.PainelWhatsApp, "WhatsApp Connect")

    def abrir_automacoes(self):
        import automacoes
        self._abrir_painel("automacoes", automacoes.PainelAutomacoes, "Automações")

    def abrir_agente(self):
        import automacoes
        self._abrir_painel("agente", automacoes.PainelAgente, "Agente de IA")

    def abrir_historico(self):
        import automacoes
        self._abrir_painel("historico", automacoes.PainelHistorico, "Histórico")

    def _iniciar_worker_se_configurado(self):
        try:
            import automacao_dados
            import worker_controle
            if automacao_dados.ligado("worker_iniciar_com_app") and not automacao_dados.worker_ativo():
                worker_controle.iniciar()
        except Exception as exc:  # noqa: BLE001 - nunca impede a abertura do programa
            registrar_erro(f"Worker não iniciado: {exc}")

    def _dashboard_alterado(self):
        if self.dashboard is not None and self.dashboard.winfo_ismapped():
            self.dashboard.atualizar_indicadores()

    def configurar_dashboard(self):
        if self.dashboard is None:
            self.abrir_dashboard()
        dashboard.DialogoConfigDashboard(self.dashboard, ao_salvar=self.dashboard.aplicar_configuracao)

    def abrir_licitacao(self, lid) -> bool:
        """Abre os itens da licitação (lista de licitações e atalhos do Dashboard). False se o usuário cancelar."""
        if not self._confirmar_descarte():
            return False
        if licitacoes.obter(lid) is None:
            E.erro(self, "A licitação não existe mais.", "Licitação")
            return False
        self._mostrar_mapa()
        self.carregar_licitacoes(lid)
        self.abrir_itens()
        return True

    def abrir_licitacoes_filtradas(self, ids, titulo):
        if self.mostrar_lista_licitacoes():
            self.pg_lista.filtrar_ids(ids, titulo)

    def licitacao_importada(self, lid):
        """Licitação criada pelo Radar: abre no mapa de cotação, pronta para as 3 cotações."""
        self._mostrar_mapa()
        self.carregar_licitacoes(lid)
        self.abrir_itens()
        lic = licitacoes.obter(lid) or {}
        E.info(self, f"Licitação {lic.get('numero', '')} criada com {len(self.itens)} item(ns).\n\n"
                     "Preencha as cotações dos 3 fornecedores de cada item. Custos, despesas, logística, margens e "
                     "limite de lance são calculados somente sobre os itens selecionados.", "Criar Licitação e Cotar")

        if getattr(self,"copiloto",None) and self.copiloto.disponivel():
            self.copiloto.contexto_mudou("cotacoes")
            import copiloto_acoes as AC
            self.copiloto.responder(AC.texto_parecer(self.copiloto.ctx))
            if not (self.copiloto.painel and self.copiloto.painel.winfo_ismapped()) and self.copiloto.avatar.winfo_ismapped():
                self.copiloto.mostrar_balao("Licitação copiada. Abra o Copiloto para conferir o diagnóstico inicial e planejar as cotações.")

    def editar_licitacao(self):
        if self._exige_licitacao():
            licitacoes.DialogoLicitacao(self, self.lic_id, ao_salvar=lambda lid: self.licitacoes_alteradas())

    def excluir_licitacao(self, lid=None):
        lid = lid or self.lic_id
        if not lid:
            return self._exige_licitacao()
        lic = licitacoes.obter(lid)
        if lic is None:
            return False
        n = len(cotacoes.listar_itens(lid))
        if E.confirmar(self, "Excluir licitação",
                       f"Excluir a licitação {lic['numero']} com todos os seus {n} itens, cotações e "
                       "custos?\n\nEsta operação não pode ser desfeita."):
            licitacoes.excluir(lid)
            if lid == self.lic_id:
                self.painel.alterado = False
                self.lic_id = None
                self._selecao_atual = None
                self.carregar_licitacoes()
                if self.pagina_mapa != "lista":
                    self.mostrar_lista_licitacoes()
            self.pg_lista.recarregar()
            self._dashboard_alterado()
            return True
        return False

    def abrir_licitacoes(self):
        """v3.4+: a consulta de licitações é a primeira página do Mapa de cotação."""
        if self.mostrar_lista_licitacoes() and self.pg_lista.filtro_ids is not None:
            self.pg_lista.limpar_filtro_ids()

    def abrir_portfolio(self):
        import portfolio_ui

        self._marcar_nav("fornecedores")   # Copiloto: dica da tela do Portfólio
        janela = portfolio_ui.JanelaPortfolio(self, ao_alterar=self.recarregar_itens)
        janela.bind("<Destroy>", lambda e: self._marcar_nav("cotacoes") if e.widget is janela else None, add="+")

    def abrir_fornecedores(self):
        fornecedores.JanelaFornecedores(self, ao_alterar=lambda: self.recarregar_itens())

    # ================================================================ v3.0 - mapa de cotação
    def _aplicar_visao(self, salvar=False):
        v = self.var_visao.get() if hasattr(self, "var_visao") else "Cotação"
        self.editor.fechar() if getattr(self, "editor", None) else None
        self.tv.configure(displaycolumns=VISOES.get(v, "#all"))
        if salvar:
            database.salvar_config("mapa_visao", v)

    def _item(self, iid):
        return next((i for i in self.itens if str(i["id"]) == str(iid)), None)

    def _duplo_clique(self, ev):
        iid = self.tv.identify_row(ev.y)
        if not iid:
            return
        col = self.editor.coluna_em(ev.x)
        if col in ("f1", "f2", "f3"):
            self.abrir_item(int(iid), self.painel.q_portfolio)
            return "break"
        if col in self.editor.colunas:
            if self.painel.alterado and self.painel.item and str(self.painel.item["id"]) != iid:
                if not self._confirmar_descarte():
                    return
            elif self.painel.alterado and not self._confirmar_descarte():
                return
            self.editor.abrir(iid, col)
            return "break"
        self.abrir_item(int(iid))
        return "break"

    def _valor_celula(self, iid, col):
        it = self._item(iid)
        if not it:
            return ""
        c = it["cotacoes"][int(col[1]) - 1]
        return c["fornecedor_nome"] if col.startswith("f") else para_campo(c["preco_unit"])

    def _opcoes_fornecedor(self, iid):
        it = self._item(iid)
        sug = [s["nome"] for s in MC.sugerir_fornecedores(it["descricao"], ignorar_item=it["id"])] if it else []
        return sug + [n for n in fornecedores.nomes() if n not in sug]

    def _salvar_celula(self, iid, col, texto):
        """Grava a célula editada; replica nos itens idênticos se a opção estiver marcada."""
        it = self._item(iid)
        if not it:
            return True
        pos = int(col[1])
        atual = self._valor_celula(iid, col)
        try:
            if col.startswith("f"):
                novo = texto.strip()
                if novo == (atual or "").strip():
                    return True
                if not novo and it["cotacoes"][pos - 1]["preco_unit"] is not None:
                    if not E.confirmar(self, "Remover fornecedor", f"Apagar o fornecedor {pos} e o preço dele "
                                                                   f"no item {it['numero_item']}?"):
                        return False
                    kw = {"fornecedor": "", "preco": None}
                else:
                    kw = {"fornecedor": novo}
            else:
                preco = MCU.ler_preco(texto)
                if (preco is None and atual == "") or (preco is not None and atual and
                                                       MCU.ler_preco(atual) == preco):
                    return True
                if preco is not None and not it["cotacoes"][pos - 1]["fornecedor_nome"].strip():
                    E.info(self, "Adicione uma oferta na aba Portfólio antes de informar o preço.", "Mapa de cotação")
                    return False
                kw = {"preco": preco}
            alvos = [it["id"]]
            g = self.grupos.get(it["id"])
            if g and self.var_replicar.get():
                # só nos idênticos que estavam iguais a este item nessa posição (ou vazios): nunca sobrescreve
                # um preço diferente já informado em outro item
                antes = it["cotacoes"][pos - 1]
                for i in g["ids"]:
                    o = self._item(i)
                    if i == it["id"] or o is None:
                        continue
                    c = o["cotacoes"][pos - 1]
                    vazio = c["preco_unit"] is None and not c["fornecedor_nome"].strip()
                    igual = (c["preco_unit"] == antes["preco_unit"]
                             and c["fornecedor_nome"].strip().lower() == antes["fornecedor_nome"].strip().lower())
                    if vazio or igual:
                        alvos.append(i)
            for a in alvos:
                MC.salvar_cotacao_rapida(a, pos, **kw)
        except (ValueError, ErroValor) as exc:
            E.erro(self, str(exc))
            return False
        self._selecao_atual = it["id"]
        self.recarregar_itens(manter=it["id"])
        self.painel.carregar(it["id"])
        nums = [self._item(a)["numero_item"] for a in alvos[1:] if self._item(a)]
        extra = f" (replicada nos idênticos {', '.join(nums)})" if nums else ""
        self.rodape.definir_status("Cotação gravada", f"item {it['numero_item']}{extra} · {datetime.now():%H:%M:%S}")
        return True

    def _texto_dica(self, iid, col):
        it = self._item(iid)
        if not it:
            return ""
        nome = self.editor.nome_coluna(col)
        if nome == "descricao":
            g = self.grupos.get(it["id"])
            extra = f"\n\nIdêntico aos itens {', '.join(g['numeros'])} ({g['grupo']})." if g else ""
            cat = MC.codigo_catalogo(it)
            return (f"Item {it['numero_item']} · {fmt_qtd(it['quantidade'])} {it['unidade']}\n{it['descricao']}"
                    + (f"\nCATMAT/CATSER: {cat}" if cat else "") + extra)
        if nome in ("f1", "c1", "f2", "c2", "f3", "c3"):
            c = it["cotacoes"][int(nome[1]) - 1]
            if c["preco_unit"] is None and not c["fornecedor_nome"]:
                return "Sem cotação. Use a aba Portfólio para adicionar uma oferta."
            linhas = [f"{c['fornecedor_nome'] or 'Fornecedor ' + nome[1]}: {fmt_moeda(c['preco_unit'])} (unit.)"]
            for k, rot in (("marca", "Marca"), ("modelo", "Modelo"), ("prazo_entrega", "Prazo de entrega"),
                           ("condicao_pagamento", "Pagamento"), ("garantia", "Garantia")):
                if (c.get(k) or "").strip():
                    linhas.append(f"{rot}: {c[k]}")
            if c.get("data_cotacao"):
                linhas.append(f"Cotado em {MC.data_br(c['data_cotacao'])}")
            if c.get("validade_ate"):
                venc = " — VENCIDA" if MC.cotacao_vencida(c) else ""
                linhas.append(f"Válida até {MC.data_br(c['validade_ate'])}{venc}")
            elif c.get("validade_proposta"):
                linhas.append(f"Validade: {c['validade_proposta']}")
            frete = {"sim": "incluso", "nao": "não incluso"}.get(c.get("frete_incluso"), "não informado")
            if c.get("frete_valor") is not None:
                frete += f" · valor informado {fmt_moeda(c['frete_valor'])}"
            linhas.append(f"Frete: {frete}")
            return "\n".join(linhas)
        if nome == "ref":
            refs = self.refs.get(it["id"]) or {}
            if not refs:
                return "Sem referência. Ferramentas › Preços de referência do item."
            linhas = []
            for fonte, d in refs.items():
                linhas.append(f"{MC.FONTES[fonte]}: mediana {fmt_moeda(d['mediana'])} · mín. {fmt_moeda(d['minimo'])}"
                              f" · máx. {fmt_moeda(d['maximo'])} · {d['amostras']} amostras · {d['consultado_em'][:16]}")
            return "\n".join(linhas)
        if nome == "desconto":
            return ("Desconto do menor preço sobre o teto: (teto − menor) ÷ teto.\n"
                    "Verde: folga · Amarelo: desconto menor que a margem mínima de referência · "
                    "Laranja: preço mínimo calculado acima do teto · Vermelho: menor preço acima do teto.")
        return ""

    def _menu_contexto(self, ev):
        iid = self.tv.identify_row(ev.y)
        if iid:
            self.tv.selection_set(iid)
        m = tk.Menu(self, tearoff=0)
        m.add_command(label="Editar item", command=self.editar_item)
        m.add_command(label="Replicar cotações para os itens idênticos", command=self.replicar_identicos)
        m.add_command(label="Preços de referência…", command=self.precos_referencia)
        m.add_command(label="Pedido de cotação deste item…", command=lambda: self.pedido_cotacao(somente_sel=True))
        m.tk_popup(ev.x_root, ev.y_root)

    def replicar_identicos(self, origem=None):
        iid = origem or self._item_selecionado()
        if not iid or not self._confirmar_descarte():
            return
        it = self._item(iid)
        g = self.grupos.get(iid)
        if not g:
            E.info(self, f"O item {it['numero_item']} não tem itens idênticos (mesma descrição e unidade).")
            return
        outros = [i for i in g["ids"] if i != iid]
        nums = ", ".join(n for n in g["numeros"] if n != it["numero_item"])
        if not MC.tem_cotacao(it):
            E.erro(self, f"O item {it['numero_item']} ainda não tem cotação para replicar.")
            return
        com = [self._item(i)["numero_item"] for i in outros if MC.tem_cotacao(self._item(i))]
        aviso = f"\n\nOs itens {', '.join(com)} já têm cotações, que serão substituídas." if com else ""
        if not E.confirmar(self, "Replicar cotações",
                           f"Copiar as cotações do item {it['numero_item']} (fornecedores, preços, marca, prazos, "
                           f"validade e frete) para os itens idênticos {nums}?{aviso}\n\n"
                           "Custos, percentuais e preços de venda não são alterados."):
            return
        n = MC.replicar_cotacoes(iid, outros)
        self.recarregar_itens(manter=iid)
        E.info(self, f"Cotações replicadas para {n} item(ns).")

    def precos_referencia(self):
        iid = self._item_selecionado()
        if not iid:
            return
        lic = licitacoes.obter(self.lic_id)
        MCU.DialogoReferencias(self, self._item(iid), dict(lic) if lic else {},
                               ao_salvar=lambda i: self.recarregar_itens(manter=i))

    def pedido_cotacao(self, somente_sel=False):
        if not self._exige_licitacao() or not self.itens:
            return
        lic = dict(licitacoes.obter(self.lic_id))
        sel = [self._item_selecionado()] if somente_sel and self._item_selecionado() else None
        MCU.DialogoPedido(self, lic, self.itens, sel, ao_concluir=self.atualizar_cards)

    def pedidos_enviados(self):
        if not self._exige_licitacao():
            return
        MCU.DialogoPedidos(self, dict(licitacoes.obter(self.lic_id)), self.itens, ao_alterar=self.atualizar_cards)

    def novo_item(self):
        if self._exige_licitacao() and self._confirmar_descarte():
            cotacoes.DialogoItem(self, self.lic_id, ao_salvar=self._item_salvo)

    def editar_item(self):
        iid = self._item_selecionado()
        if iid and self._confirmar_descarte():
            cotacoes.DialogoItem(self, self.lic_id, iid, ao_salvar=self._item_salvo)

    def excluir_item(self):
        iid = self._item_selecionado()
        if not iid:
            return
        it = next(i for i in self.itens if i["id"] == iid)
        if E.confirmar(self, "Excluir item", f"Excluir o item {it['numero_item']} — {it['descricao']}?\n\n"
                                             "As cotações, custos e precificação do item também serão excluídos."):
            cotacoes.excluir_item(iid)
            self.painel.alterado = False
            self._selecao_atual = None
            self.recarregar_itens()

    def abrir_composicao(self):
        if not self._exige_licitacao() or not self._confirmar_descarte():
            return
        self._marcar_nav("custo")
        janela = despesas.JanelaComposicao(self, self.lic_id, ao_alterar=self._despesas_alteradas)
        janela.bind("<Destroy>", lambda e: self._marcar_nav("cotacoes") if e.widget is janela else None, add="+")

    def _despesas_alteradas(self):
        """Despesas mudaram: recalcula tabela, cards e o painel do item (precificação automática)."""
        if not self.lic_id:
            return
        self.recarregar_itens()
        if self.painel.item and not self.painel.alterado:
            self.painel.carregar(self.painel.item["id"])

    def abrir_logistica(self):
        if not self._exige_licitacao() or not self._confirmar_descarte():
            return
        self._marcar_nav("logistica")
        janela = logistica.JanelaLogistica(self, self.lic_id, ao_alterar=self._despesas_alteradas)
        janela.bind("<Destroy>", lambda e: self._marcar_nav("cotacoes") if e.widget is janela else None, add="+")

    def dados_empresa(self):
        logistica.JanelaEmpresa(self, ao_alterar=self._despesas_alteradas)

    def veiculos(self):
        self.configuracoes(aba="veiculos")       # Veículos ficam em Configurações

    def tipos_despesa(self):
        self._marcar_nav("config")
        despesas.JanelaTiposDespesa(self, ao_alterar=self._despesas_alteradas)
        self.after(300, lambda: self._marcar_nav("cotacoes"))

    def abrir_cotacao_ia(self):
        if not self._exige_licitacao() or not self._confirmar_descarte():
            return
        import cotacao_ia
        import copiloto_contexto as CC
        ctx = CC.montar("cotacoes", self.lic_id, itens=self.itens)
        cotacao_ia.abrir(self, ctx, self.recarregar_itens)

    def abrir_analise(self, aba="diagnostico", com_chatgpt=False):
        if not self._confirmar_descarte():
            return
        disponiveis = licitacoes.listar()
        if not disponiveis:
            E.info(self, "Copie uma licitação do Radar para começar a análise de viabilidade.")
            return
        self._marcar_nav("ia")
        janela = analise_ia.JanelaAnaliseIA(self, self.lic_id, aba=aba, com_chatgpt=com_chatgpt,
                                            ao_alterar=self.recarregar_itens, disponiveis=disponiveis)
        janela.bind("<Destroy>", lambda e: self._marcar_nav("cotacoes") if e.widget is janela else None, add="+")

    def aplicar_percentuais(self):
        if self._exige_licitacao() and self._confirmar_descarte():
            DialogoPercentuais(self, aplicar_em=self.lic_id, ao_salvar=self._apos_config)

    def configuracoes(self, aba="geral"):
        janela = DialogoPercentuais(self, ao_salvar=self._apos_config, aba=aba)
        self._marcar_nav("config")

        def ao_fechar(evento):
            if evento.widget is janela:
                self._marcar_nav("cotacoes")
                if getattr(self, "dashboard", None) is not None and self.dashboard.winfo_exists():
                    self.dashboard.atualizar_aviso_configuracao()

        janela.bind("<Destroy>", ao_fechar)

    def seguranca_credenciais(self):
        import credenciais_ui
        credenciais_ui.DialogoCredenciais(self).mostrar()

    def _apos_config(self):
        self.painel.alterado = False
        self.recarregar_itens()
        if self._selecao_atual:
            self.painel.carregar(self._selecao_atual)

    def exportar_excel(self):
        if not self._exige_licitacao():
            return
        if self.painel.alterado and not self._confirmar_descarte():
            return
        try:
            caminho = relatorios.exportar_licitacao(self.lic_id)
        except PermissionError:
            E.erro(self, "Não foi possível gravar o arquivo. Feche a planilha no Excel e tente novamente.")
            return
        if messagebox.askyesno("Exportação concluída", f"Planilha gerada em:\n{caminho}\n\nDeseja abri-la agora?",
                               parent=self):
            abrir_no_sistema(caminho)

    def importar_excel(self):
        if not self._exige_licitacao() or not self._confirmar_descarte():
            return
        inicial = BASE_DIR if os.path.exists(os.path.join(BASE_DIR, "Ativa_Licitacao_Cotacao.xlsx")) else None
        caminho = filedialog.askopenfilename(parent=self, title="Importar itens de planilha Excel",
                                             initialdir=inicial, filetypes=[("Planilhas Excel", "*.xlsx *.xlsm")])
        if not caminho:
            return
        try:
            itens, avisos = relatorios.importar_itens(caminho)
        except Exception as exc:  # planilha corrompida, formato inesperado etc.
            E.erro(self, f"Não foi possível importar a planilha:\n\n{exc}", "Importação")
            return
        lic = licitacoes.obter(self.lic_id)
        texto = f"Importar {len(itens)} itens para a licitação {lic['numero']}?"
        if avisos:
            texto += "\n\nAvisos:\n" + "\n".join(avisos[:8]) + ("\n…" if len(avisos) > 8 else "")
        if not messagebox.askyesno("Importar itens", texto, parent=self):
            return
        renumerados = 0
        for it in itens:
            if not it["numero_item"] or cotacoes.numero_em_uso(self.lic_id, it["numero_item"]):
                it["numero_item"] = cotacoes.proximo_numero(self.lic_id)
                renumerados += 1
            cotacoes.salvar_item(self.lic_id, it)
        self.recarregar_itens()
        msg = f"{len(itens)} itens importados."
        if renumerados:
            msg += f"\n{renumerados} item(ns) receberam novo número (vazio ou já existente)."
        E.info(self, msg, "Importação concluída")

    def gerar_modelo(self):
        caminho = relatorios.gerar_modelo_importacao()
        if messagebox.askyesno("Modelo gerado", f"Modelo salvo em:\n{caminho}\n\nAbrir agora?", parent=self):
            abrir_no_sistema(caminho)

    def backup(self, escolher=False):
        destino = None
        if escolher:
            destino = filedialog.asksaveasfilename(
                parent=self, title="Salvar backup do banco", defaultextension=".db",
                initialfile=f"ativalicitei_backup_{datetime.now():%Y%m%d_%H%M}.db", filetypes=[("Banco SQLite", "*.db")])
            if not destino:
                return
        caminho = database.fazer_backup(destino)
        E.info(self, f"Backup gerado com sucesso:\n{caminho}", "Backup")

    def sobre(self, apoio: bool = False):
        """Abre Sobre ou a tela dedicada de contribuição Pix."""
        import sobre_ui
        return sobre_ui.abrir(self, VERSAO, apoio=apoio)

    def sair_confirmando(self):
        """Botão Sair (menu lateral / Arquivo): pede confirmação. O Worker, se ativo, é um processo independente e
        continua rodando; só a interface é encerrada."""
        import automacao_dados as AD
        try:
            worker = AD.worker_ativo()
        except Exception:  # noqa: BLE001
            worker = False
        msg = "Deseja encerrar o AtivaLICITEI?" + (
            "\n\nO AtivaLICITEI Worker continuará executando as automações em segundo plano." if worker else "")
        if E.confirmar(self, "Sair", msg):
            self.sair()

    _encerrando = False

    def _backup_automatico(self):
        """Confere o agendamento do backup automático numa thread e volta a conferir a cada 15 minutos.
        A trava do backup_manager impede duas cópias ao mesmo tempo (programa, Worker e exportação manual)."""
        if self._encerrando:
            return

        def rodar():
            try:
                import backup_agendado
                backup_agendado.executar_agendado()
            except Exception:  # noqa: BLE001 - a falha fica no histórico de backups; nunca derruba a tela
                registrar_erro(traceback.format_exc())

        threading.Thread(target=rodar, daemon=True, name="backup-automatico").start()
        E.agendar(self, 15 * 60_000, self._backup_automatico)

    def destroy(self):
        self._encerrando = True            # callbacks de <Destroy>/after() tardios passam a não fazer nada
        E.cancelar_agendamentos(self)
        super().destroy()

    def sair(self):
        if self._confirmar_descarte():
            self._parar_conectividade()
            database.fechar()
            self.destroy()

    def _erro_inesperado(self, exc, val, tb):
        texto = "".join(traceback.format_exception(exc, val, tb))
        registrar_erro(texto)
        if self._encerrando or widget_destruido(exc, val):
            # Callback atrasado sobre um widget que já saiu da tela (ou programa fechando): não há ação possível
            # para o usuário, então só fica no log. Erros reais continuam aparecendo.
            return
        messagebox.showerror("Erro inesperado",
                             f"Ocorreu um erro inesperado:\n\n{val}\n\nDetalhes registrados em:\n{LOG}", parent=self)


class RodapeGlobal(tk.Frame):
    """Barra de status global (única, abaixo de todas as telas): banco à esquerda, crédito do desenvolvedor
    centralizado na largura total e estatísticas à direita. O texto da direita é abreviado (o caminho primeiro)
    quando falta espaço, para nunca sobrepor o centro."""

    SITE = creditos.GITHUB
    COR_LINK = "#102B49"

    def __init__(self, master):
        carregar_modulos()   # também usada fora da App (testes, telas avulsas)
        import tkinter.font as tkfont
        super().__init__(master, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1, height=28)
        self.pack_propagate(False)
        self.grid_propagate(False)
        self._fonte = tkfont.Font(font=E.F_PEQUENA)
        esq = tk.Frame(self, bg=E.BRANCO)
        esq.place(x=0, rely=0.5, anchor="w")
        self.lb_banco = tk.Label(esq, text="●", fg=E.POSITIVO, bg=E.BRANCO, font=(E.FONTE, 11))
        self.lb_banco.pack(side="left", padx=(16, 4))
        self.lb_banco_txt = tk.Label(esq, text="Banco conectado · SQLite local", fg=E.POSITIVO, bg=E.BRANCO,
                                     font=E.F_PEQUENA)
        self.lb_banco_txt.pack(side="left")
        import conectividade_ui
        self.indicador = conectividade_ui.IndicadorRodape(esq, ao_clicar=self._abrir_conectividade)
        self.indicador.pack(side="left")
        self.esq = esq
        centro = tk.Frame(self, bg=E.BRANCO)
        centro.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(centro, text="Desenvolvido por", fg=E.TEXTO_SUAVE, bg=E.BRANCO, font=E.F_PEQUENA).pack(side="left")
        self.lb_site = tk.Label(centro, text=creditos.DESENVOLVEDOR, fg=self.COR_LINK, bg=E.BRANCO, cursor="hand2",
                                font=(E.FONTE, 9, "bold"))
        self.lb_site.pack(side="left", padx=(4, 0))
        self.lb_site.bind("<Button-1>", lambda e: self.abrir_site())
        self.lb_site.bind("<Enter>", lambda e: self.lb_site.configure(font=(E.FONTE, 9, "bold", "underline")))
        self.lb_site.bind("<Leave>", lambda e: self.lb_site.configure(font=(E.FONTE, 9, "bold")))
        self.centro = centro
        self.lb_status = tk.Label(self, text="", fg=E.TEXTO_SUAVE, bg=E.BRANCO, font=E.F_PEQUENA, anchor="e")
        self.lb_status.place(relx=1.0, x=-16, rely=0.5, anchor="e")
        self.lb_status.bind("<Enter>", self._dica)
        self.lb_status.bind("<Leave>", lambda e: self._fechar_dica())
        self._janela_dica = None
        self._caminho, self._resto = "", ""
        # altura original da barra (rótulos + 4 px de margem), calculada para a escala de fonte do Windows
        self.update_idletasks()
        self.configure(height=max(esq.winfo_reqheight(), centro.winfo_reqheight()) + 10)
        self.bind("<Configure>", lambda e: self._ajustar())

    def _abrir_conectividade(self):
        app = self.winfo_toplevel()
        if hasattr(app, "abrir_conectividade"):
            app.abrir_conectividade()
        else:
            import conectividade_ui
            conectividade_ui.CentralConectividade.abrir(app)

    def abrir_site(self):
        """O crédito do rodapé abre a janela Sobre (que tem os links do GitHub e contatos)."""
        app = self.winfo_toplevel()
        if hasattr(app, "sobre"):
            app.sobre()
        else:
            creditos.abrir_site()

    def _dica(self, _=None):
        """Mostra o texto completo (caminho do banco inteiro) quando ele foi abreviado."""
        self._fechar_dica()
        completo = f"{self._caminho}  ·  {self._resto}" if self._caminho else self._resto
        if not completo or completo == self.lb_status.cget("text"):
            return
        t = self._janela_dica = tk.Toplevel(self)
        t.wm_overrideredirect(True)
        tk.Label(t, text=completo, bg="#102B49", fg="#FFFFFF", font=E.F_PEQUENA, padx=8, pady=4).pack()
        t.update_idletasks()
        x = self.winfo_rootx() + self.winfo_width() - t.winfo_reqwidth() - 8
        t.wm_geometry(f"+{max(0, x)}+{self.winfo_rooty() - t.winfo_reqheight() - 4}")

    def _fechar_dica(self):
        if self._janela_dica is not None:
            self._janela_dica.destroy()
            self._janela_dica = None

    def definir_status(self, caminho: str, resto: str):
        self._caminho, self._resto = caminho or "", resto or ""
        self._ajustar()

    def _ajustar(self):
        total = self.winfo_width()
        cam, resto = self._caminho, self._resto
        if total <= 1:
            self.lb_status.configure(text=f"{cam}  ·  {resto}" if cam else resto)
            return
        cw = self.centro.winfo_reqwidth()
        livre = max(0, total // 2 - cw // 2 - 16 - 16)       # espaço à direita do bloco central
        f = self._fonte
        nome = os.path.basename(cam)
        pasta = os.path.basename(os.path.dirname(cam))
        candidatos = [f"{cam}  ·  {resto}" if cam else resto]
        if cam:                                              # o caminho é abreviado primeiro
            candidatos += [f"…{os.sep}{pasta}{os.sep}{nome}  ·  {resto}", f"{nome}  ·  {resto}",
                           f"{nome}  ·  {resto.replace('atualizado às ', '')}",
                           resto.replace("atualizado às ", "")]   # caminho completo fica na dica (passar o mouse)
        texto = next((t for t in candidatos if f.measure(t) <= livre), None)
        if texto is None:
            texto = candidatos[-1]
            while texto and f.measure(texto + "…") > livre:
                texto = texto[:-1]
            texto = texto + "…" if texto else ""
        self.lb_status.configure(text=texto)
        # o bloco da esquerda nunca encosta no centro: some quando não há espaço
        espaco = total // 2 - cw // 2
        completo = "Banco conectado · SQLite local"
        if self.lb_banco_txt.cget("text") != completo:
            self.lb_banco_txt.configure(text=completo)
        if self.esq.winfo_reqwidth() + 24 > espaco:
            self.lb_banco_txt.configure(text="Banco conectado")     # encurta antes de esconder
        if self.esq.winfo_reqwidth() + 24 > espaco:
            self.esq.place_forget()
        elif not self.esq.winfo_ismapped():
            self.esq.place(x=0, rely=0.5, anchor="w")


class DialogoPercentuais(E.Dialogo):
    """Configurações (abas Geral e Inteligência Artificial) ou aplicação em massa de percentuais."""

    def __init__(self, master, aplicar_em=None, ao_salvar=None, *, aba="geral"):
        carregar_modulos()   # também usada fora da App (testes, telas avulsas)
        titulo = "Aplicar percentuais a todos os itens" if aplicar_em else "Configurações"
        super().__init__(master, titulo, 620 if aplicar_em else 960, 420 if aplicar_em else 620)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.aplicar_em, self.ao_salvar = aplicar_em, ao_salvar
        self.aba_ia = None
        self.v = {k: tk.StringVar() for k in ("impostos_padrao", "margem_padrao", "margem_minima_padrao",
                                               "lance_margem_ideal", "lance_margem_competitivo",
                                               "margem_minima_referencia")}
        if aplicar_em:
            corpo = ttk.Frame(self, padding=18)
            corpo.grid(row=1, column=0, sticky="nsew")
        else:
            ttk.Label(self, text=titulo, style="Titulo.TLabel").grid(
                row=0, column=0, sticky="w", padx=16, pady=(12, 8))
            nb = ttk.Notebook(self)
            nb.grid(row=1, column=0, sticky="nsew", padx=16)
            geral = E.QuadroRolavel(nb, horizontal=False)
            emitente = E.QuadroRolavel(nb)
            veiculos = ttk.Frame(nb, padding=(0, 8, 0, 0))
            ia = E.QuadroRolavel(nb)
            seguranca = E.QuadroRolavel(nb)
            backup = E.QuadroRolavel(nb)
            nb.add(geral, text="Geral")
            nb.add(emitente, text="Emitente")
            self.form_emitente = logistica.FormEmitente(emitente.interior)
            self.form_emitente.pack(fill="x")
            nb.add(veiculos, text="Veículos")
            app = master if hasattr(master, "_despesas_alteradas") else None
            self.form_veiculos = logistica.FormVeiculos(
                veiculos, ao_alterar=app._despesas_alteradas if app else None, botao_salvar=False)
            self.form_veiculos.pack(fill="both", expand=True)
            nb.add(ia, text="Inteligência Artificial")
            nb.add(seguranca, text="Segurança e Credenciais")
            nb.add(backup, text="Backup e migração")
            corpo = geral.interior
            self.aba_ia = analise_ia.AbaConfigIA(ia.interior)
            self.aba_ia.pack(fill="x")
            import credenciais_ui
            aba_credenciais = credenciais_ui.AbaCredenciais(seguranca.interior)
            aba_credenciais.pack(fill="x")
            import backup_ui
            self.aba_backup = backup_ui.AbaBackup(backup.interior, app=master)
            self.aba_backup.pack(fill="x")
            nb.select({"emitente": emitente, "veiculos": veiculos, "ia": ia, "seguranca": seguranca, "backup": backup}.get(aba, geral))
        corpo.columnconfigure(1, weight=1)
        ttk.Label(corpo, text=titulo if aplicar_em else "Percentuais padrão",
                  style="Titulo.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        if aplicar_em:
            texto = ("Os percentuais informados serão gravados em TODOS os itens da licitação ativa.\n"
                     "Deixe um campo em branco para não alterá-lo.")
        else:
            texto = ("Percentuais padrão usados ao cadastrar novos itens (deixe em branco para não preencher).\n"
                     "Eles não alteram itens já cadastrados.")
        ttk.Label(corpo, text=texto, style="Suave.TLabel", wraplength=720, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(4, 12))
        E.campo(corpo, 2, 0, "Impostos sobre faturamento (%)", self.v["impostos_padrao"], 12, sticky="w")
        E.campo(corpo, 3, 0, "Margem de lucro desejada (%)", self.v["margem_padrao"], 12, sticky="w")
        E.campo(corpo, 4, 0, "Margem mínima aceitável (%)", self.v["margem_minima_padrao"], 12, sticky="w")
        if not aplicar_em:
            ttk.Label(corpo, text="Estratégia de lances (administrador)", style="Titulo.TLabel").grid(
                row=6, column=0, columnspan=2, sticky="w", pady=(18, 0))
            ttk.Label(corpo, style="Suave.TLabel", wraplength=720, justify="left", text=(
                "A margem de referência define o lance mínimo autorizado. Se a margem mínima do item for maior, "
                "ela prevalece. Deixe em branco para não usar.")).grid(
                row=7, column=0, columnspan=2, sticky="w", pady=(4, 8))
            E.campo(corpo, 8, 0, "Margem do lance ideal (%)", self.v["lance_margem_ideal"], 12, sticky="w")
            E.campo(corpo, 9, 0, "Margem do lance competitivo (%)", self.v["lance_margem_competitivo"], 12, sticky="w")
            E.campo(corpo, 10, 0, "Margem mínima de referência (%)", self.v["margem_minima_referencia"], 12,
                    sticky="w")
            for k in self.v:
                val = database.obter_config(k)
                self.v[k].set(para_campo(de_db(val)))
        ttk.Separator(self).grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 0))
        bt = ttk.Frame(self, padding=(16, 8, 16, 12))
        bt.grid(row=3, column=0, sticky="ew")
        ttk.Button(bt, text="Cancelar" if aplicar_em else "Fechar", command=self.destroy).pack(side="right")
        self.bt_salvar = ttk.Button(bt, text="Aplicar" if aplicar_em else "Salvar",
                                    style="Accent.TButton", command=self.salvar)
        self.bt_salvar.pack(side="right", padx=8)
        if not aplicar_em:
            aviso = ttk.Label(bt, style="Suave.TLabel", wraplength=360, justify="left")
            aviso.pack(side="left", fill="x", expand=True)
            acoes = {
                str(geral): (self.salvar, ""),
                str(emitente): (self.form_emitente.salvar, ""),
                str(veiculos): (self.form_veiculos.salvar, ""),
                str(ia): (self.aba_ia.salvar, "As ações dos provedores são gravadas na hora."),
                str(seguranca): (aba_credenciais.carregar, "As ações de credenciais são gravadas na hora."),
                str(backup): (self.aba_backup.salvar_automatico,
                              "Salvar grava o agendamento do backup automático; exportar e importar usam os botões "
                              "desta aba."),
            }

            def atualizar_rodape(_=None):
                _, mensagem = acoes[nb.select()]
                aviso.configure(text=mensagem)

            def salvar_aba(_=None):
                aba_ativa = nb.select()
                gravar, mensagem = acoes[aba_ativa]
                resultado = gravar()
                if aba_ativa == str(emitente) and resultado:
                    aviso.configure(text="Dados do emitente salvos.")
                elif aba_ativa == str(veiculos) and resultado:
                    aviso.configure(text="Veículo salvo.")
                elif mensagem:
                    aviso.configure(text="Alterações desta aba já gravadas.")
                return "break"

            self.bt_salvar.configure(command=salvar_aba)
            nb.bind("<<NotebookTabChanged>>", atualizar_rodape)
            self.bind("<Control-s>", salvar_aba)
        self.mostrar()

    def salvar(self):
        erros = []
        nomes = {"impostos_padrao": "Impostos", "margem_padrao": "Margem desejada",
                 "margem_minima_padrao": "Margem mínima"}
        vals = {}
        for k, nome in nomes.items():
            d = E.ler_decimal(self.v[k], nome, erros)
            if d is not None and not (0 <= d < 100):
                erros.append(f"{nome} deve estar entre 0 e 99,99 %.")
            vals[k] = d
        if not self.aplicar_em:
            for k, nome in (("lance_margem_ideal", "Margem do lance ideal"),
                            ("lance_margem_competitivo", "Margem do lance competitivo"),
                            ("margem_minima_referencia", "Margem mínima de referência")):
                d = E.ler_decimal(self.v[k], nome, erros)
                if d is not None and not (0 <= d < 100):
                    erros.append(f"{nome} deve estar entre 0 e 99,99 %.")
                vals[k] = d
            ref = vals.get("margem_minima_referencia")
            for k in ("lance_margem_ideal", "lance_margem_competitivo"):
                if ref is not None and vals.get(k) is not None and vals[k] < ref:
                    erros.append("As margens dos lances ideal e competitivo não podem ficar abaixo da margem mínima "
                                 "de referência.")
                    break
        imp = vals["impostos_padrao"] or 0
        for k, nome in (("margem_padrao", "margem desejada"), ("margem_minima_padrao", "margem mínima")):
            if vals[k] is not None and imp + vals[k] >= 100:
                erros.append(f"Impostos + {nome} devem somar menos de 100 %.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        if self.aplicar_em:
            if all(v is None for v in vals.values()):
                E.erro(self, "Informe ao menos um percentual.")
                return
            if not E.confirmar(self, "Aplicar percentuais", "Substituir os percentuais de todos os itens desta licitação?"):
                return
            n = cotacoes.aplicar_percentuais(self.aplicar_em, vals["impostos_padrao"], vals["margem_padrao"],
                                             vals["margem_minima_padrao"])
            E.info(self, f"Percentuais aplicados em {n} itens.")
        else:
            for k, d in vals.items():
                database.salvar_config(k, "" if d is None else str(d))
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()


def _mensagem_falha(etapa, exc) -> str:
    motivo = str(exc).strip() or exc.__class__.__name__
    return (f"Não foi possível iniciar o AtivaLICITEI.\n\nEtapa: {etapa}\nMotivo: {motivo[:400]}\n\n"
            "Nenhum dado foi apagado: o banco só é alterado em transações e as credenciais continuam no "
            f"cofre do Windows.\nOs detalhes técnicos foram registrados em:\n{LOG}")


def iniciar_com_carregamento(app, tela, ao_concluir=None, ao_falhar=None):
    """Conduz app.etapas_inicializacao() pelo laço de eventos do Tk: cada etapa roda numa chamada
    after_idle, a tela de carregamento é redesenhada entre elas e a janela principal só aparece no fim."""
    etapas = app.etapas_inicializacao()
    atual = {"mensagem": "Iniciando…"}

    def falhar(exc):
        registrar_erro(f"Falha na inicialização ({atual['mensagem']})\n{traceback.format_exc()}")
        tela.fechar()
        if ao_falhar:
            ao_falhar(atual["mensagem"], exc)

    def avancar():
        try:
            mensagem, percentual = next(etapas)
        except StopIteration:
            tela.etapa("Pronto.", 100)
            app.revelar()
            app.update_idletasks()          # a janela principal desenha por cima antes de a tela sair
            tela.fechar()
            if ao_concluir:
                ao_concluir()
            return
        except Exception as exc:  # noqa: BLE001 - falha crítica: fecha a tela, registra e avisa
            falhar(exc)
            return
        atual["mensagem"] = mensagem
        tela.etapa(mensagem, percentual)
        app.after_idle(avancar)

    app.after_idle(avancar)


def main():
    if sys.platform.startswith("win"):
        try:  # textos nítidos em monitores com escala (125 %, 150 %…)
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001 - versões antigas do Windows
            pass
    try:
        app = App(inicializar=False)
        from tela_carregamento import TelaCarregamento
        tela = TelaCarregamento(app, VERSAO)
    except Exception:  # noqa: BLE001 - sem Tk utilizável
        texto = traceback.format_exc()
        registrar_erro(texto)
        try:
            raiz = tk.Tk()
            raiz.withdraw()
            messagebox.showerror("AtivaLICITEI", f"Não foi possível iniciar o sistema.\n\n{texto[-900:]}")
        finally:
            sys.exit(1)

    falhou = []

    def ao_falhar(etapa, exc):
        falhou.append(etapa)
        try:
            messagebox.showerror("AtivaLICITEI", _mensagem_falha(etapa, exc), parent=app)
        except tk.TclError:
            pass
        try:
            database_mod = sys.modules.get("database")
            if database_mod is not None:
                database_mod.fechar()
        finally:
            app.destroy()

    def ao_concluir():
        # primeiro uso: cadastro do Emitente depois que a janela principal está visível
        app.after_idle(lambda: logistica.solicitar_primeiro_emitente(app))

    iniciar_com_carregamento(app, tela, ao_concluir, ao_falhar)
    app.mainloop()
    if falhou:
        sys.exit(1)


if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    from paths import registrar_mutex_instalador

    registrar_mutex_instalador()
    if sys.argv[1:2] == ["--worker"]:
        import worker

        sys.exit(worker.main(sys.argv[2:]))
    main()
