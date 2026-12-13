"""
copiloto.py - Interface do Copiloto AtivaLICITEI: avatar flutuante, balão de dicas, painel integrado e configurações.

- O avatar oficial (assets/copiloto_ia.png) fica no canto inferior direito, acima do rodapé; pode ser arrastado,
  minimizado ou ocultado (botão direito).
- O painel abre DENTRO da janela principal (lado direito), sem janela externa obrigatória.
- Consultas (IA, Compras.gov.br, pesquisa web) rodam em threads; a interface recebe os resultados por fila + after().
- O Copiloto não altera registros, não envia mensagens e não dá lances: as ações de tela abrem os diálogos já
  existentes, onde o usuário confirma.
"""

import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import copiloto_acoes as AC
import copiloto_contexto as CC
import copiloto_dados as CD
import copiloto_dicas as CDI
import database
import estilo as E

AZUL = "#102B49"
TEAL = "#0FA3A3"
FUNDO_DICA = "#FFF7E6"
BORDA_DICA = "#F2C46D"
LARGURA_PAINEL = 360
ALTURA_AVATAR = 96
RODAPE = 30


def caminho_avatar() -> str:
    return os.path.join(database.ASSETS_DIR, "copiloto_ia.png")


def carregar_avatar(altura: int, fundo: str = E.FUNDO):
    """PhotoImage do avatar oficial (Pillow), redimensionado e composto sobre a cor de fundo. None se faltar."""
    try:
        from PIL import Image, ImageTk
    except ImportError:
        return None
    p = caminho_avatar()
    if not os.path.exists(p):
        return None
    try:
        img = Image.open(p).convert("RGBA")
        largura = max(1, round(img.width * altura / img.height))
        img = img.resize((largura, altura), Image.LANCZOS)
        base = Image.new("RGBA", img.size, fundo)
        base.alpha_composite(img)
        return ImageTk.PhotoImage(base.convert("RGB"))
    except Exception:  # noqa: BLE001
        return None


class Copiloto:
    """Controlador ligado à janela principal (main.App)."""

    def __init__(self, app):
        self.app = app
        self.modulo = "dashboard"
        self.ctx = CC.contexto_vazio(self.modulo)
        self.dicas = []
        self.agendador = CDI.Agendador(CD.intervalo_dicas())
        self.fila = queue.Queue()
        self.ocupado = False
        self.minimizado = False
        self.painel = None
        self._balao = None
        self._balao_id = None
        self._arraste = None
        self.img = carregar_avatar(48 if getattr(getattr(app, "layout", None), "atual", "") == "Compacto" else ALTURA_AVATAR)
        self.img_mini = carregar_avatar(30, AZUL)
        if self.img is not None:
            self.avatar = tk.Label(app, image=self.img, bg=E.FUNDO, bd=0, cursor="hand2")
        else:
            self.avatar = tk.Label(app, text="🤖", font=(E.FONTE, 28), bg=E.FUNDO, fg=AZUL, cursor="hand2")
        self.avatar.bind("<ButtonPress-1>", self._inicio_arraste)
        self.avatar.bind("<B1-Motion>", self._arrastar)
        self.avatar.bind("<ButtonRelease-1>", self._fim_arraste)
        self.avatar.bind("<Button-3>", self._menu)
        self.menu = tk.Menu(app, tearoff=0)
        self.menu.add_command(label="Abrir o Copiloto", command=self.abrir)
        self.menu.add_command(label="Minimizar", command=self.minimizar)
        self.menu.add_command(label="Voltar à posição padrão", command=self.posicao_padrao)
        self.menu.add_command(label="Ocultar avatar", command=self.ocultar_avatar)
        self.menu.add_separator()
        self.menu.add_command(label="Configurações do Copiloto…", command=self.configurar)
        app.bind("<Configure>", self._janela_mudou, add="+")
        self._after_fila = E.agendar(app, 300, self._ler_fila)
        app.bind("<Destroy>", self._destruida, add="+")
        E.agendar(app, 800, self.atualizar_visibilidade)

    # ------------------------------------------------------------ posição e visibilidade
    def _offset(self):
        v = CD.obter("copiloto_posicao")
        try:
            dx, dy = (int(x) for x in v.split(","))
            return dx, dy
        except (ValueError, AttributeError):
            return 18, RODAPE + 10

    def _posicionar_avatar(self):
        dx, dy = self._offset()
        w, h = self.app.winfo_width(), self.app.winfo_height()
        aw = self.avatar.winfo_reqwidth()
        ah = self.avatar.winfo_reqheight()
        x = min(max(getattr(getattr(self.app, "_lateral", None), "winfo_width", lambda: 240)(), w - aw - dx), max(getattr(getattr(self.app, "_lateral", None), "winfo_width", lambda: 240)(), w - aw))
        y = min(max(0, h - ah - dy), max(0, h - ah - RODAPE))
        self.avatar.place(x=x, y=y)
        self.avatar.lift()
        if self._balao is not None:
            self._posicionar_balao()

    def _janela_mudou(self, ev):
        if ev.widget is not self.app:
            return
        if self.avatar.winfo_ismapped():
            self._posicionar_avatar()
        if self.painel is not None and self.painel.winfo_ismapped():
            self._posicionar_painel()

    def disponivel(self) -> bool:
        return CD.disponivel_em(self.modulo)

    def atualizar_visibilidade(self):
        if self.disponivel() and CD.ligado("copiloto_avatar"):
            self._posicionar_avatar()
        else:
            self.avatar.place_forget()
            self._fechar_balao()
        if not self.disponivel() and self.painel is not None:
            self.painel.place_forget()

    def posicao_padrao(self):
        CD.salvar("copiloto_posicao", "")
        self._posicionar_avatar()

    def ocultar_avatar(self):
        CD.salvar("copiloto_avatar", False)
        self.atualizar_visibilidade()
        E.info(self.app, "Avatar oculto. Para mostrar de novo: Configurações › Copiloto IA.", "Copiloto")

    def _inicio_arraste(self, ev):
        self._arraste = (ev.x_root, ev.y_root, self.avatar.winfo_x(), self.avatar.winfo_y(), False)

    def _arrastar(self, ev):
        if not self._arraste:
            return
        x0, y0, ax, ay, moveu = self._arraste
        dx, dy = ev.x_root - x0, ev.y_root - y0
        if abs(dx) + abs(dy) > 4:
            moveu = True
        self._arraste = (x0, y0, ax, ay, moveu)
        if moveu:
            nx = min(max(getattr(getattr(self.app, "_lateral", None), "winfo_width", lambda: 240)(), ax + dx), self.app.winfo_width() - self.avatar.winfo_width())
            ny = min(max(0, ay + dy), self.app.winfo_height() - self.avatar.winfo_height() - RODAPE)
            self.avatar.place(x=nx, y=ny)
            self._fechar_balao()

    def _fim_arraste(self, _ev):
        if not self._arraste:
            return
        moveu = self._arraste[4]
        self._arraste = None
        if moveu:
            dx = self.app.winfo_width() - self.avatar.winfo_x() - self.avatar.winfo_width()
            dy = self.app.winfo_height() - self.avatar.winfo_y() - self.avatar.winfo_height()
            CD.salvar("copiloto_posicao", f"{dx},{dy}")
        else:
            self.alternar()

    def _menu(self, ev):
        self.menu.tk_popup(ev.x_root, ev.y_root)

    # ------------------------------------------------------------ contexto
    def contexto_mudou(self, modulo: str = None):
        """Chamado pela janela ao trocar de módulo, de licitação ou de item."""
        if modulo is not None:
            if modulo not in CD.MODULOS:
                return            # telas auxiliares (ex.: Configurações) não mudam o contexto
            if modulo != self.modulo: self._fechar_balao()
            self.modulo = modulo
        try:
            self.ctx = self._montar_contexto()
        except Exception:  # noqa: BLE001 - contexto é auxiliar: nunca derruba a tela
            self.ctx = CC.contexto_vazio(self.modulo)
        self.dicas = CDI.verificar(self.ctx) if self.ctx.item or self.ctx.radar or self.ctx.licitacao else []
        self.atualizar_visibilidade()
        if self.painel is not None and self.painel.winfo_ismapped():
            self.painel.lift()
            self.painel.atualizar_contexto()
        elif self.disponivel() and CD.ligado("copiloto_dicas") and CD.ligado("copiloto_avatar"):
            self.agendador.intervalo_s = CD.intervalo_dicas()
            d = self.agendador.proxima(self.dicas, time.monotonic())
            if d is not None:
                self.mostrar_balao(d.texto)

    def _item_atual(self):
        tv = getattr(self.app, "tv", None)
        if tv is None:
            return None
        try:
            sel = tv.selection()
        except tk.TclError:
            return None
        return int(sel[0]) if sel and str(sel[0]).isdigit() else None

    def _radar_nc(self) -> str:
        r = getattr(self.app, "radar", None)
        if self.modulo != "radar" or r is None:
            return ""
        try:
            for nome in ("detalhes", "importacao"):
                d = getattr(r,nome,None)
                if d is not None and d.winfo_ismapped(): return getattr(d,"nc","")
            sel=r.busca.tv.selection()
            return str(sel[0]) if sel else ""
        except (tk.TclError, AttributeError):
            return ""

    def _montar_contexto(self) -> CC.Contexto:
        com_mapa = self.modulo in ("cotacoes", "custo", "logistica", "ia", "relatorios", "licitacoes")
        ctx=CC.montar(self.modulo, getattr(self.app,"lic_id",None) if com_mapa else None,
                      getattr(self.app,"itens",[]) if com_mapa else [], getattr(self.app,"resultados",{}) if com_mapa else {},
                      self._item_atual() if com_mapa else None,self._radar_nc())
        if self.modulo == "cotacoes":
            p=self.app.painel
            if hasattr(self.app,"etapa_mapa"):   # v3.4+: Licitações › Itens › Item
                ctx.etapa=self.app.etapa_mapa()
            else:
                abas={str(p.q_detalhes):"detalhes",str(p.q_cot):"fornecedores",str(p.q_cus):"custos",str(p.q_pre):"preco",str(p.q_lan):"lance"}
                ctx.etapa=abas.get(p.nb.select(),"")
            ctx.alteracoes_nao_salvas=bool(p.alterado)
        elif self.modulo == "radar" and getattr(self.app,"radar",None):
            r=self.app.radar
            ctx.etapa="importacao" if r.importacao is not None and r.importacao.winfo_ismapped() else "edital" if r.detalhes is not None and r.detalhes.winfo_ismapped() else "busca"
            b=r.busca
            ctx.filtros_radar={"estado":b.v_estado.get(),"cidade":b.v_cidade.get(),"palavra":b._palavra(),"modalidade":b.v_modalidade.get(),"fonte":b.v_fonte.get(),"situacao":b.v_situacao.get(),"pesquisar_em":b.v_pesq.get()}
            ctx.status_radar=b.lb_prog.cget("text") or b.lb_fonte.cget("text")
            ctx.total_radar=len(b.visiveis)
            import radar_dados as D
            ctx.resultados_radar=[{"edital":D.numero_edital(x),"objeto":(x.get("objeto") or "")[:220],"municipio":x.get("municipio"),"encerramento":x.get("data_encerramento"),"fonte":x.get("fonte")} for x in b.visiveis[:12]]
        ctx.memoria = CD.memoria_contexto(ctx)
        return ctx

    # ------------------------------------------------------------ balão de dicas
    def mostrar_balao(self, texto: str, segundos: int = 12):
        self._fechar_balao()
        b = tk.Frame(self.app, bg=E.BRANCO, highlightbackground=TEAL, highlightthickness=1, cursor="hand2")
        lb = tk.Label(b, text=texto, bg=E.BRANCO, fg=E.TEXTO, font=E.F_PEQUENA, wraplength=230, justify="left")
        lb.pack(side="left", padx=(10, 4), pady=8)
        x = tk.Label(b, text="✕", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, cursor="hand2")
        x.pack(side="right", anchor="n", padx=(0, 6), pady=4)
        for w in (b, lb):
            w.bind("<Button-1>", lambda e: (self._fechar_balao(), self.abrir()))
        x.bind("<Button-1>", lambda e: self._fechar_balao())
        self._balao = b
        self._posicionar_balao()
        self._balao_id = self.app.after(segundos * 1000, self._fechar_balao)

    def _posicionar_balao(self):
        if self._balao is None or not self.avatar.winfo_ismapped():
            return
        self._balao.update_idletasks()
        bw = self._balao.winfo_reqwidth()
        x = max(getattr(getattr(self.app, "_lateral", None), "winfo_width", lambda: 240)(), self.avatar.winfo_x() - bw - 6)
        y = max(0, self.avatar.winfo_y() + 8)
        self._balao.place(x=x, y=y)
        self._balao.lift()

    def _fechar_balao(self):
        if self._balao_id:
            try:
                self.app.after_cancel(self._balao_id)
            except tk.TclError:
                pass
            self._balao_id = None
        if self._balao is not None:
            self._balao.destroy()
            self._balao = None

    # ------------------------------------------------------------ painel
    def _posicionar_painel(self):
        h = self.app.winfo_height()
        topo = 12
        altura = max(320, h - topo - RODAPE - 12)
        self.painel.place(x=self.app.winfo_width() - LARGURA_PAINEL - 14, y=topo, width=LARGURA_PAINEL,
                          height=altura)
        self.painel.lift()

    def abrir(self):
        if not CD.ligado("copiloto_ativo"):
            E.info(self.app, "O Copiloto está desativado (Configurações › Copiloto IA).", "Copiloto")
            return
        self._fechar_balao()
        if self.painel is None:
            self.painel = PainelCopiloto(self.app, self)
        self.contexto_mudou()
        self._posicionar_painel()
        self.painel.atualizar_contexto()
        self.avatar.place_forget()
        self.painel.focar()

    def minimizar(self):
        if self.painel is not None:
            self.painel.place_forget()
        self.atualizar_visibilidade()

    def alternar(self):
        if self.painel is not None and self.painel.winfo_ismapped():
            self.minimizar()
        else:
            self.abrir()

    def configurar(self):
        DialogoConfigCopiloto(self.app, ao_salvar=self._config_alterada).mostrar()

    def _config_alterada(self):
        self.agendador.intervalo_s = CD.intervalo_dicas()
        self.contexto_mudou()

    # ------------------------------------------------------------ ações e conversa
    def _em_fundo(self, rotulo: str, funcao, ao_concluir):
        if self.ocupado:
            return
        self.ocupado = True
        if self.painel is not None:
            self.painel.status(rotulo)

        def rodar():
            try:
                self.fila.put((ao_concluir, funcao(), None))
            except Exception as exc:  # noqa: BLE001
                self.fila.put((ao_concluir, None, exc))
        threading.Thread(target=rodar, daemon=True).start()

    def _ler_fila(self):
        try:
            while True:
                fn, res, exc = self.fila.get_nowait()
                self.ocupado = False
                if self.painel is not None:
                    self.painel.status("")
                try:
                    fn(res, exc)
                except tk.TclError:
                    pass
        except queue.Empty:
            pass
        try:
            self._after_fila = E.agendar(self.app, 200, self._ler_fila)
        except tk.TclError:
            pass

    def _destruida(self, ev):
        if ev.widget is self.app and self._after_fila:
            try:
                self.app.after_cancel(self._after_fila)
            except tk.TclError:
                pass
            self._after_fila = None

    def responder(self, texto: str, origem: str = "local", tokens: int = 0, ctx=None):
        ctx = ctx or self.ctx
        if self.painel is not None and ctx.chave == self.ctx.chave:
            self.painel.mensagem("copiloto", texto)
        CD.registrar_mensagem("copiloto", texto, ctx.modulo, ctx.lic_id, ctx.item_id, origem, tokens)

    def executar(self, acao_id: str):
        self.contexto_mudou()
        a = AC.ACOES.get(acao_id)
        if a is None:
            return
        if self.painel is not None:
            self.painel.mensagem("usuario", a.rotulo)
        CD.registrar_mensagem("usuario", a.rotulo, self.modulo, self.ctx.lic_id, self.ctx.item_id, "acao")
        motivo = AC.disponivel(acao_id, self.ctx)
        if motivo:
            self.responder(motivo if motivo == AC.AVISO_PRAZO_ENCERRADO else f"Para isso, {motivo}.")
            return
        if a.tipo == "local" and acao_id != "buscar_fornecedores":
            self.responder(AC.executar_local(acao_id, self.ctx))
        elif acao_id == "buscar_fornecedores":
            self._buscar_fornecedores()
        elif acao_id == "abrir_radar":
            self.app.abrir_radar()
        elif acao_id == "abrir_selecao_itens":
            self.app.radar.mostrar_importacao(self.ctx.radar["numero_controle"])
            self.responder("Selecione os itens que pretende cotar e confirme a criação da licitação na tela. Nada foi importado automaticamente.")
        elif acao_id == "buscar_licitacoes":
            r = self.app.radar
            r.mostrar_busca()
            termo = getattr(self,"_termo_busca","")
            self._termo_busca = ""
            if termo:
                r.busca.en_palavra._ph=False
                r.busca.v_palavra.set(termo)
            self.responder("Vou consultar as fontes oficiais com os filtros atuais. A consulta nacional exige confirmação.")
            r.busca.buscar()
        elif acao_id == "preparar_pedido":
            self.responder("Abri o pedido de cotação. Confira os itens e fornecedores; nada é enviado sem a sua "
                           "confirmação.")
            self.app.pedido_cotacao(somente_sel=bool(self.ctx.item))
        elif acao_id == "precos_referencia":
            self.responder("Abri os preços de referência do item (Compras.gov.br e editais do Radar).")
            self.app.precos_referencia()
        elif a.tipo == "ia":
            if acao_id == "parecer_final": self.responder(AC.texto_parecer(self.ctx))
            import copiloto_ia as CI
            self._perguntar_ia(CI.PEDIDOS[acao_id], incluir_documentos=acao_id in ("analisar_edital","parecer_final"))

    def enviar(self, texto: str):
        texto = (texto or "").strip()
        if not texto:
            return
        self.contexto_mudou()
        if self.painel is not None:
            self.painel.mensagem("usuario", texto)
        CD.registrar_mensagem("usuario", texto, self.modulo, self.ctx.lic_id, self.ctx.item_id, "chat")
        if texto.lower() in ("ajuda", "help", "?", "o que você faz", "o que voce faz"):
            self.responder(AC.ajuda(self.ctx))
            return
        if texto.lower().startswith(("memorizar:","memorizar global:")):
            global_=texto.lower().startswith("memorizar global:")
            nota=texto.split(":",1)[1].strip()
            if not nota:
                self.responder("Informe a orientação a memorizar."); return
            if not global_ and not self.ctx.lic_id:
                self.responder("Abra uma licitação ou use Memorizar global: para uma preferência geral."); return
            if CD.memorizar(nota,self.ctx,global_): self.responder("Orientação guardada na memória local.")
            else: self.responder("Histórico local está desativado; a nota não foi guardada.")
            return
        if texto.lower() in ("memória","memoria","mostrar memória"):
            self.responder(AC.executar_local("memoria",self.ctx)); return
        acao = AC.rotear(texto)
        if acao in AC.ACOES_COTACAO_ENCERRADA and self.ctx.prazo_encerrado:
            self.responder(AC.AVISO_PRAZO_ENCERRADO)
            return
        if acao in ("parecer_final","buscar_licitacoes") and AC.disponivel(acao,self.ctx) is not None:
            self.responder("Para isso, " + AC.disponivel(acao,self.ctx) + "."); return
        if texto.lower() in ("diagnóstico","diagnostico","diagnóstico da cotação"):
            self.responder(AC.executar_local("diagnostico_cotacao", self.ctx)); return
        if acao == "parecer_final" and AC.disponivel(acao,self.ctx) is None:
            import copiloto_ia as CI
            self.responder(AC.texto_parecer(self.ctx))
            self._perguntar_ia(CI.PEDIDOS[acao], incluir_documentos=True)
            return
        if acao == "buscar_licitacoes" and AC.disponivel(acao,self.ctx) is None:
            import re
            m=re.search(r"(?:licitaç(?:ão|ões)|editais|oportunidades)\s+(?:de|sobre|para)\s+(.+)",texto,re.I)
            self._termo_busca=m.group(1).strip()[:180] if m else ""
            self.responder("Posso executar a busca com os filtros da página" + (f" e palavra-chave: {self._termo_busca}" if self._termo_busca else "") + ". Confirme abaixo.")
            if self.painel is not None: self.painel.oferecer(acao)
            return
        if acao in ("comparar_fornecedores", "informacoes_faltantes", "perguntas_comerciais", "analise_financeira") \
                and AC.disponivel(acao, self.ctx) is None:
            self.responder(AC.executar_local(acao, self.ctx))
            return
        if acao == "buscar_fornecedores" and AC.disponivel(acao, self.ctx) is None:
            self._buscar_fornecedores()
            return
        if acao in ("preparar_pedido", "precos_referencia") and AC.disponivel(acao, self.ctx) is None:
            self.responder(f"Posso abrir “{AC.ACOES[acao].rotulo}”. Use o botão abaixo para confirmar.")
            if self.painel is not None:
                self.painel.oferecer(acao)
            return
        self._perguntar_ia(texto, incluir_documentos=acao == "analisar_edital")

    def _buscar_fornecedores(self):
        import radar_api as R
        import copiloto_ia as CI
        ctx = self.ctx
        web = CI.pesquisar_fornecedores_web if CI.pesquisa_web_disponivel() == "" else None
        self._em_fundo("Buscando fornecedores (histórico, Compras.gov.br" + (", web" if web else "") + ")…",
                       lambda: AC.buscar_fornecedores(ctx, cliente_fabrica=lambda: R.ClienteHTTP(timeout=30),
                                                      pesquisa_web=web),
                       lambda res, exc: self.responder(
                           AC.texto_busca(res) if exc is None else f"Não consegui buscar agora: {exc}", "busca",ctx=ctx))

    def _perguntar_ia(self, pergunta: str, incluir_documentos: bool = False):
        import copiloto_ia as CI
        import ia_provedores as IP
        ctx = self.ctx
        if pergunta == CI.PEDIDOS["parecer_final"]:
            from dataclasses import replace
            ctx = replace(ctx, memoria=CD.memoria_contexto(ctx, todos_itens=True))
        conversa = CD.historico_contexto(ctx,8) if CD.ligado("copiloto_historico") else []

        def fim(res, exc):
            if exc is None:
                self.responder(res.formatada(), "ia", res.tokens,ctx=ctx)
            elif isinstance(exc, CI.LimiteCopiloto):
                self.responder(str(exc),ctx=ctx)
            elif isinstance(exc, IP.SemIADisponivel):
                self.responder(CI.aviso_indisponivel(exc) + " Os recursos locais do Copiloto continuam disponíveis.", ctx=ctx)
            else:
                self.responder(f"Não consegui consultar a IA: {str(exc)[:300]}",ctx=ctx)

        self._em_fundo("Consultando a IA…", lambda: CI.perguntar(pergunta, ctx, conversa, incluir_documentos), fim)


class PainelCopiloto(tk.Frame):
    """Painel lateral integrado à janela principal (cabeçalho, contexto, dica, ações rápidas, conversa, campo)."""

    def __init__(self, master, cop: Copiloto):
        super().__init__(master, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        self.cop = cop
        cab = tk.Frame(self, bg=AZUL)
        cab.pack(fill="x")
        if cop.img_mini is not None:
            tk.Label(cab, image=cop.img_mini, bg=AZUL).pack(side="left", padx=(10, 6), pady=6)
        tk.Label(cab, text="Copiloto AtivaLICITEI", bg=AZUL, fg=E.BRANCO, font=(E.FONTE, 11, "bold")).pack(
            side="left", padx=(0 if cop.img_mini else 12, 0), pady=8)
        for txt, cmd, dica in (("✕", cop.minimizar, "Fechar"), ("—", cop.minimizar, "Minimizar"),
                               ("⚙", cop.configurar, "Configurações")):
            b = tk.Label(cab, text=txt, bg=AZUL, fg=E.BRANCO, font=(E.FONTE, 11), cursor="hand2", padx=8)
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, c=cmd: c())
        corpo = tk.Frame(self, bg=E.BRANCO)
        corpo.pack(fill="both", expand=True, padx=12, pady=10)
        # contexto
        cc = tk.Frame(corpo, bg="#EEF5FB", highlightbackground="#D5E4F2", highlightthickness=1)
        cc.pack(fill="x")
        tk.Label(cc, text="Contexto em uso", bg="#EEF5FB", fg=E.TEXTO_SUAVE, font=(E.FONTE, 8)).pack(
            anchor="w", padx=10, pady=(6, 0))
        self.lb_ctx = tk.Label(cc, text="", bg="#EEF5FB", fg=AZUL, font=(E.FONTE, 10, "bold"), wraplength=310,
                               justify="left")
        self.lb_ctx.pack(anchor="w", padx=10, pady=(0, 3))
        self.lb_perfil=tk.Label(cc,text="",bg="#EEF5FB",fg=E.VERDE_PETROLEO,font=E.F_PEQUENA,wraplength=310,justify="left")
        self.lb_perfil.pack(anchor="w",padx=10,pady=(0,5))
        # dica
        self.fr_dica = tk.Frame(corpo, bg=FUNDO_DICA, highlightbackground=BORDA_DICA, highlightthickness=1)
        self.lb_dica = tk.Label(self.fr_dica, text="", bg=FUNDO_DICA, fg=E.TEXTO, font=E.F_PEQUENA, wraplength=300,
                                justify="left")
        self.lb_dica.pack(anchor="w", padx=10, pady=6)
        self.lb_mais = tk.Label(self.fr_dica, text="", bg=FUNDO_DICA, fg=E.VERDE_PETROLEO, font=(E.FONTE, 8, "bold"),
                                cursor="hand2")
        self.lb_mais.pack(anchor="w", padx=10, pady=(0, 6))
        self.lb_mais.bind("<Button-1>", lambda e: self.mostrar_dicas())
        # ações rápidas
        self.fr_acoes = tk.Frame(corpo, bg=E.BRANCO)
        self.fr_acoes.pack(fill="x", pady=(8, 4))
        self.fr_oferta = tk.Frame(corpo, bg=E.BRANCO)
        self.fr_oferta.pack(fill="x")
        # conversa
        fc = tk.Frame(corpo, bg=E.BRANCO)
        fc.pack(fill="both", expand=True, pady=(6, 6))
        self.txt = tk.Text(fc, wrap="word", bg="#FAFBFC", fg=E.TEXTO, font=E.F_PEQUENA, relief="flat",
                           highlightthickness=1, highlightbackground=E.BORDA, padx=8, pady=6, height=8)
        sb = ttk.Scrollbar(fc, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set, state="disabled")
        self.txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.txt.tag_configure("usuario", foreground=AZUL, font=(E.FONTE, 9, "bold"), spacing1=6)
        self.txt.tag_configure("copiloto", foreground=E.TEXTO, spacing1=4, lmargin1=4, lmargin2=4)
        self.txt.tag_configure("rotulo", foreground=E.VERDE_PETROLEO, font=(E.FONTE, 8, "bold"), spacing1=8)
        self.lb_status = tk.Label(corpo, text="", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=(E.FONTE, 8), anchor="w")
        self.lb_status.pack(fill="x")
        # campo
        fe = tk.Frame(corpo, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        fe.pack(fill="x", pady=(4, 0))
        self.var = tk.StringVar()
        self.ent = tk.Entry(fe, textvariable=self.var, relief="flat", font=E.F_NORMAL, bg=E.BRANCO, fg=E.TEXTO,
                            highlightthickness=0)
        self.ent.pack(side="left", fill="x", expand=True, padx=(8, 4), ipady=7)
        self._vazio = "Pergunte ao Copiloto…"
        self._placeholder(True)
        self.ent.bind("<FocusIn>", lambda e: self._placeholder(False))
        self.ent.bind("<FocusOut>", lambda e: self._placeholder(True))
        self.ent.bind("<Return>", lambda e: self._enviar())
        bt = tk.Label(fe, text="➤", bg=TEAL, fg=E.BRANCO, font=(E.FONTE, 12), cursor="hand2", padx=10)
        bt.pack(side="right", fill="y")
        bt.bind("<Button-1>", lambda e: self._enviar())
        tk.Label(corpo, text="Sugestões da IA exigem a sua validação. Nada é alterado ou enviado sem confirmação.",
                 bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=(E.FONTE, 7), wraplength=320, justify="left").pack(
            anchor="w", pady=(4, 0))
        self._chave_conversa = None

    # ---------------------------------------------------------------- apoio
    def _placeholder(self, mostrar: bool):
        if mostrar and not self.var.get():
            self.ent.configure(fg=E.TEXTO_SUAVE)
            self.var.set(self._vazio)
        elif not mostrar and self.var.get() == self._vazio:
            self.var.set("")
            self.ent.configure(fg=E.TEXTO)

    def _enviar(self):
        t = self.var.get()
        if t == self._vazio or not t.strip():
            return
        self.var.set("")
        self.cop.enviar(t)

    def focar(self):
        self.ent.focus_set()

    def status(self, texto: str):
        self.lb_status.configure(text=texto)

    def _carregar_historico(self):
        if not CD.ligado("copiloto_historico"):
            self.mensagem("copiloto", "Olá! Sou o Copiloto AtivaLICITEI. " + AC.ajuda(self.cop.ctx))
            return
        msgs = CD.historico_contexto(self.cop.ctx,30)
        for m in msgs:
            self.mensagem(m["papel"], m["texto"])
        if not msgs:
            self.mensagem("copiloto", "Olá! Sou o Copiloto AtivaLICITEI. " + AC.ajuda(self.cop.ctx))

    def mensagem(self, papel: str, texto: str):
        self.txt.configure(state="normal")
        if papel == "usuario":
            self.txt.insert("end", "Você\n", "rotulo")
            self.txt.insert("end", texto.strip() + "\n", "usuario")
        else:
            self.txt.insert("end", "Copiloto\n", "rotulo")
            self.txt.insert("end", texto.strip() + "\n", "copiloto")
        self.txt.configure(state="disabled")
        self.txt.see("end")

    def limpar_conversa(self):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")

    def oferecer(self, acao_id: str):
        for w in self.fr_oferta.winfo_children():
            w.destroy()
        a = AC.ACOES[acao_id]
        ttk.Button(self.fr_oferta, text=f"Abrir: {a.rotulo}", style="Accent.TButton",
                   command=lambda: (self._limpar_oferta(), self.cop.executar(acao_id))).pack(side="left")
        ttk.Button(self.fr_oferta, text="Agora não", command=self._limpar_oferta).pack(side="left", padx=6)

    def _limpar_oferta(self):
        for w in self.fr_oferta.winfo_children():
            w.destroy()

    def mostrar_dicas(self):
        if not self.cop.dicas:
            return
        self.mensagem("copiloto", "Pontos de atenção:\n" + "\n".join(f"• {d.texto}" for d in self.cop.dicas[:10]))

    def atualizar_contexto(self):
        ctx = self.cop.ctx
        self.lb_ctx.configure(text=ctx.resumo())
        self.lb_perfil.configure(text="Consultor sênior • " + ctx.perfil)
        if self._chave_conversa != ctx.chave:
            self._chave_conversa = ctx.chave
            self.limpar_conversa()
            self._limpar_oferta()
            self.cop._termo_busca = ""
            self._carregar_historico()
        dicas = self.cop.dicas
        if dicas:
            self.lb_dica.configure(text=("⚠ " if dicas[0].nivel == "alerta" else "💡 ") + dicas[0].texto)
            self.lb_mais.configure(text=f"Ver todas ({len(dicas)})" if len(dicas) > 1 else "")
            self.fr_dica.pack(fill="x", pady=(8, 0), after=self.lb_ctx.master)
        else:
            self.fr_dica.pack_forget()
        for w in self.fr_acoes.winfo_children():
            w.destroy()
        rap = AC.rapidas(self.cop.modulo, ctx)
        for i in range(3):
            self.fr_acoes.columnconfigure(i, weight=1, uniform="ac")
        for i, a in enumerate(rap):
            cor_fundo, cor_texto = (TEAL, E.BRANCO) if i == 0 else (E.BRANCO, E.VERDE_PETROLEO)
            b = tk.Label(self.fr_acoes, text=a.rotulo, bg=cor_fundo, fg=cor_texto, font=(E.FONTE, 9, "bold"),
                         wraplength=96, justify="center", cursor="hand2", highlightthickness=1,
                         highlightbackground=TEAL, padx=4, pady=6, height=2)
            b.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 4, 0))
            b.bind("<Button-1>", lambda e, x=a.id: self.cop.executar(x))
        extras = ttk.Menubutton(self.fr_acoes, text="Mais ações")
        menu = tk.Menu(extras, tearoff=False)
        for a in AC.complementares(ctx):
            if a not in rap: menu.add_command(label=a.rotulo,command=lambda x=a.id:self.cop.executar(x))
        extras.configure(menu=menu)
        extras.grid(row=1,column=0,columnspan=3,sticky="ew",pady=(4,0))


class DialogoConfigCopiloto(E.Dialogo):
    """Configurações do Copiloto (também em Configurações › Copiloto IA)."""

    def __init__(self, master, ao_salvar=None):
        super().__init__(master, "Copiloto IA — configurações", 620, 640)
        import ia_provedores as IP
        self.ao_salvar = ao_salvar
        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        corpo = q.interior
        ttk.Label(corpo, text="Copiloto AtivaLICITEI", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(corpo, text="Assistente contextual. Usa os provedores de IA configurados (com alternância "
                              "automática) e só envia à IA os dados necessários.", style="Suave.TLabel",
                  wraplength=560).pack(anchor="w", pady=(2, 10))
        self.v = {}
        for chave, rotulo in (("copiloto_ativo", "Ativar o Copiloto"),
                              ("copiloto_avatar", "Mostrar o avatar flutuante"),
                              ("copiloto_dicas", "Dicas automáticas (verificações locais, sem IA)"),
                              ("copiloto_historico", "Guardar o histórico das conversas neste computador"),
                              ("copiloto_pesquisa_web", "Pesquisa de fornecedores na web (Claude; envia só a descrição do item)")):
            var = tk.BooleanVar(value=CD.ligado(chave))
            self.v[chave] = var
            ttk.Checkbutton(corpo, text=rotulo, variable=var).pack(anchor="w", pady=2)
        g = ttk.Frame(corpo)
        g.pack(fill="x", pady=(10, 4))
        g.columnconfigure(1, weight=1)
        ttk.Label(g, text="Frequência das dicas").grid(row=0, column=0, sticky="w", pady=4)
        self.var_freq = tk.StringVar(value=CD.obter("copiloto_frequencia"))
        ttk.Combobox(g, textvariable=self.var_freq, values=list(CD.FREQUENCIAS), state="readonly", width=12).grid(
            row=0, column=1, sticky="w", padx=8)
        ttk.Label(g, text="Provedor preferencial").grid(row=1, column=0, sticky="w", pady=4)
        self.provs = [("", "Ordem de Provedores de IA (padrão)")] + [(str(p.id), f"{p.nome} — {p.modelo}")
                                                                     for p in IP.listar()]
        atual = CD.obter("copiloto_provedor")
        self.var_prov = tk.StringVar(value=next((r for i, r in self.provs if i == atual), self.provs[0][1]))
        ttk.Combobox(g, textvariable=self.var_prov, values=[r for _, r in self.provs], state="readonly",
                     width=42).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(g, text="Limite de consumo (tokens/mês)").grid(row=2, column=0, sticky="w", pady=4)
        self.var_lim = tk.StringVar(value=CD.obter("copiloto_limite_tokens"))
        ttk.Entry(g, textvariable=self.var_lim, width=14).grid(row=2, column=1, sticky="w", padx=8)
        ttk.Label(g, text=f"Usado neste mês: {CD.tokens_mes():,} tokens".replace(",", "."), style="Suave.TLabel").grid(
            row=3, column=1, sticky="w", padx=8)
        fm = ttk.LabelFrame(corpo, text=" Módulos onde o Copiloto aparece ", padding=8)
        fm.pack(fill="x", pady=(10, 4))
        ativos = CD.modulos()
        self.vm = {}
        for n, (k, rot) in enumerate(CD.MODULOS.items()):
            var = tk.BooleanVar(value=k in ativos)
            self.vm[k] = var
            ttk.Checkbutton(fm, text=rot, variable=var).grid(row=n // 3, column=n % 3, sticky="w", padx=(0, 16), pady=1)
        ttk.Label(corpo, text="Limites de gastos, autorização de nuvem e modelos pagos continuam valendo conforme "
                              "Configurações › Provedores de IA.", style="Suave.TLabel", wraplength=560).pack(
            anchor="w", pady=(6, 0))
        bts = ttk.Frame(corpo)
        bts.pack(fill="x", side="bottom", pady=(12, 0))
        ttk.Button(bts, text="Limpar histórico", command=self._limpar).pack(side="left")
        ttk.Button(bts, text="Salvar", style="Accent.TButton", command=self._salvar).pack(side="right")
        ttk.Button(bts, text="Cancelar", command=self.destroy).pack(side="right", padx=8)

    def _limpar(self):
        if E.confirmar(self, "Limpar histórico", "Apagar todo o histórico de conversas do Copiloto neste computador?"):
            n = CD.limpar_historico()
            cop = getattr(self.master, "copiloto", None)
            if cop is not None and cop.painel is not None:
                cop.painel.limpar_conversa()
            E.info(self, f"{n} mensagem(ns) apagada(s).")

    def dados(self) -> dict:
        d = {k: v.get() for k, v in self.v.items()}
        d["copiloto_frequencia"] = self.var_freq.get()
        d["copiloto_provedor"] = next((i for i, r in self.provs if r == self.var_prov.get()), "")
        d["copiloto_limite_tokens"] = self.var_lim.get().strip()
        d["copiloto_modulos"] = ",".join(k for k, v in self.vm.items() if v.get())
        return d

    def _salvar(self):
        try:
            CD.salvar_config(self.dados())
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar()
