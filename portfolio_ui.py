"""Interface Tkinter do Portfólio."""
import os
import sqlite3
import tkinter as tk
from tkinter import ttk

import estilo as E
import fornecedores
import portfolio as P
import portfolio_fiscal as F
from calculos import ErroValor, fmt_moeda, fmt_pct, para_campo, de_db, parse_decimal

CAMPOS = {
    "nome": "Nome", "tipo": "Tipo", "categoria_id": "Categoria", "fornecedor_id": "Fornecedor",
    "marca": "Marca", "modelo": "Modelo", "unidade": "Unidade", "sku": "Referência do fornecedor",
    "compra": "Custo de compra unitário (R$)", "venda": "Venda de referência (R$)",
    "preco_historico": "Preço histórico (R$, apenas referência)",
    "nota_comercial": "Condição e observações", "imposto": "Imposto sobre venda (%)", "data_preco": "Data de referência do preço",
    **P.TECNICOS, **P.SERVICO, "termos": "Termos de busca, separados por ponto e vírgula",
    "oferta": "Link da oferta", "datasheet": "Link da ficha técnica", "ficha": "Descrição técnica",
}


SITUACOES = ("Todas", "Ativo", "Inativo", "Cadastro pendente")


class JanelaPortfolio(E.Dialogo):
    """Cadastro completo do Portfólio: produtos, serviços, fornecedores e categorias."""

    def __init__(self, master, ao_alterar=None):
        super().__init__(master, "Portfólio", 1180, 660)
        self.ao_alterar = ao_alterar
        self.tabelas = {}
        self.contadores = {}
        corpo = ttk.Frame(self, padding=12)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Produtos, serviços, fornecedores e categorias do catálogo.",
                  style="Suave.TLabel").pack(anchor="w")
        self.abas = ttk.Notebook(corpo)
        self.abas.pack(fill="both", expand=True, pady=8)
        self.buscas = {nome: tk.StringVar(self) for nome in ("Produtos", "Serviços", "Fornecedores", "Categorias")}
        self.situacoes = {nome: tk.StringVar(self, value="Todas") for nome in ("Produtos", "Serviços")}
        valores = [("compra", "Custo de entrada", 112), ("venda", "Venda", 95),
                   ("imposto", "Imposto", 75), ("margem", "Margem após imposto", 130),
                   ("ativo", "Situação no Radar", 124)]
        acoes_item = lambda tipo: (
            ("Novo cadastro", "Accent.TButton", lambda: EditorItem(self, None, tipo)),
            ("Editar", None, lambda: self._editar(tipo)),
            ("Duplicar", None, lambda: self._duplicar(tipo)),
            ("Ativar / desativar", None, lambda: self._alternar_ativo(tipo)),
            ("Formar preço de venda", "Contorno.TButton", lambda: self._formar_preco(tipo)),
            ("Importar fichas", None, self._importar),
            ("Excluir", "Perigo.TButton", lambda: self._excluir_itens(tipo)),
        )
        self._aba("Produtos", [
            ("nome", "Produto", 200), ("fabricante", "Marca / modelo", 165),
            ("categoria", "Categoria", 115), ("fornecedor", "Fornecedor", 140),
            ("unidade", "Unidade", 70), *valores],
            acoes_item("Produto"), lambda i: EditorItem(self, i, "Produto"))
        self._aba("Serviços", [
            ("nome", "Serviço", 220), ("categoria", "Categoria", 115),
            ("modalidade_servico", "Forma de execução", 140), ("unidade", "Medição", 100),
            ("abrangencia", "Área de atendimento", 150), *valores],
            acoes_item("Serviço"), lambda i: EditorItem(self, i, "Serviço"))
        self._aba("Fornecedores", [
            ("nome", "Fornecedor", 190), ("razao_social", "Razão social", 200), ("cnpj", "CNPJ", 145),
            ("municipio", "Município", 130), ("uf", "UF", 45),
            ("telefone", "Telefone", 120), ("email", "E-mail", 190), ("itens", "Itens no Portfólio", 115)],
            (("Novo", None, lambda: EditorFornecedor(self, None)),
             ("Editar", None, lambda: self._com_selecao("Fornecedores", lambda i: EditorFornecedor(self, i))),
             ("Excluir", "Perigo.TButton", self._excluir_fornecedor),
             ("Janela completa de fornecedores", None,
              lambda: fornecedores.JanelaFornecedores(self, ao_alterar=self._alterado))),
            lambda i: EditorFornecedor(self, i), multipla=False)
        self._aba("Categorias", [("nome", "Categoria", 250), ("descricao", "Descrição", 520),
                                 ("itens", "Itens", 80)],
                  (("Nova", None, lambda: EditorCategoria(self, None)),
                   ("Editar", None, lambda: self._com_selecao("Categorias", lambda i: EditorCategoria(self, i))),
                   ("Excluir", "Perigo.TButton", self._excluir_categoria)),
                  lambda i: EditorCategoria(self, i), multipla=False)
        for var in (*self.buscas.values(), *self.situacoes.values()):
            var.trace_add("write", lambda *_: self.recarregar())
        self.recarregar()
        self.mostrar()

    # ------------------------------------------------------------------ montagem
    def _aba(self, nome, colunas, acoes, editar, multipla=True):
        frame = ttk.Frame(self.abas, padding=8)
        self.abas.add(frame, text=nome)
        filtros = ttk.Frame(frame)
        filtros.pack(fill="x")
        ttk.Label(filtros, text=f"Buscar em {nome}").pack(side="left")
        busca = ttk.Entry(filtros, textvariable=self.buscas[nome], width=34)
        busca.pack(side="left", padx=8)
        if nome in self.situacoes:
            ttk.Label(filtros, text="Situação").pack(side="left", padx=(12, 6))
            ttk.Combobox(filtros, textvariable=self.situacoes[nome], values=SITUACOES,
                         state="readonly", width=18).pack(side="left")
        ttk.Button(filtros, text="Limpar filtros", command=lambda: self._limpar_filtros(nome)).pack(
            side="left", padx=8)
        barra = ttk.Frame(frame)
        barra.pack(fill="x", pady=8)
        for texto, estilo, comando in acoes:
            ttk.Button(barra, text=texto, style=estilo or "TButton", command=comando).pack(
                side="left", padx=(0, 6))
        q, tabela = E.tabela_com_rolagem(frame, [(k, t, w, "w") for k, t, w in colunas],
                                         selectmode="extended" if multipla else "browse")
        q.pack(fill="both", expand=True)
        self.contadores[nome] = ttk.Label(frame, style="Suave.TLabel")
        self.contadores[nome].pack(anchor="w", pady=(6, 0))
        self.tabelas[nome] = (tabela, [k for k, _, _ in colunas])

        def abrir(_=None):
            sel = tabela.selection()
            if sel:
                editar(int(sel[0]))

        tabela.bind("<Double-1>", abrir)
        tabela.bind("<Return>", abrir)
        tabela.bind("<Delete>", lambda _: dict((a[0], a[2]) for a in acoes).get("Excluir", lambda: None)())

    def _limpar_filtros(self, nome):
        self.buscas[nome].set("")
        if nome in self.situacoes:
            self.situacoes[nome].set("Todas")

    # ------------------------------------------------------------------ seleção
    def _selecionados(self, nome, aviso="Selecione um registro na lista."):
        sel = [int(i) for i in self.tabelas[nome][0].selection()]
        if not sel:
            E.info(self, aviso)
        return sel

    def _com_selecao(self, nome, acao):
        sel = self._selecionados(nome)
        if sel:
            acao(sel[0])

    @staticmethod
    def _aba_tipo(tipo):
        return "Produtos" if tipo == "Produto" else "Serviços"

    def _alterado(self):
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar()

    def _retomar(self):
        """Devolve o foco modal à janela depois de um diálogo filho."""
        if self.winfo_exists():
            self.grab_set()

    # ------------------------------------------------------------------ ações de itens
    def _editar(self, tipo):
        self._com_selecao(self._aba_tipo(tipo), lambda i: EditorItem(self, i, tipo))

    def _duplicar(self, tipo):
        sel = self._selecionados(self._aba_tipo(tipo))
        if not sel:
            return
        try:
            novo = P.duplicar_item(sel[0])
        except (ValueError, sqlite3.IntegrityError) as exc:
            E.erro(self, str(exc))
            return
        self._alterado()
        EditorItem(self, novo, tipo)

    def _alternar_ativo(self, tipo):
        sel = self._selecionados(self._aba_tipo(tipo))
        if not sel:
            return
        itens = {i["id"]: i for i in P.itens()}
        ativar = not all(itens.get(i, {}).get("ativo") for i in sel)
        falhas = []
        for ident in sel:
            try:
                P.definir_ativo(ident, ativar)
            except (ValueError, sqlite3.IntegrityError) as exc:
                falhas.append(f"• {itens.get(ident, {}).get('nome', ident)}: {exc}")
        self._alterado()
        if falhas:
            E.erro(self, "Alguns itens não foram alterados:\n\n" + "\n".join(falhas), "Ativação no Radar")

    def _formar_preco(self, tipo):
        sel = self._selecionados(self._aba_tipo(tipo), "Selecione um ou mais itens para formar o preço.")
        if sel:
            DialogoPreco(self, sel)

    def _excluir_itens(self, tipo):
        nome_aba = self._aba_tipo(tipo)
        sel = self._selecionados(nome_aba)
        if not sel:
            return
        tabela = self.tabelas[nome_aba][0]
        nomes = [tabela.item(str(i), "values")[0] for i in sel]
        texto = nomes[0] if len(nomes) == 1 else f"{len(nomes)} itens selecionados"
        if not E.confirmar(self, f"Excluir {tipo.lower()}", f"Excluir {texto} do Portfólio?"):
            return
        falhas = []
        for ident, nome in zip(sel, nomes):
            try:
                P.excluir_item(ident)
            except ValueError as exc:
                falhas.append(f"• {nome}: {exc}")
        self._alterado()
        if falhas:
            E.erro(self, "\n".join(falhas), "Exclusão não permitida")

    def _importar(self):
        from tkinter import filedialog

        from paths import resource_path

        caminhos = filedialog.askopenfilenames(
            parent=self, title="Importar fichas do Portfólio", initialdir=str(resource_path("catalogos")),
            filetypes=[("Fichas do Portfólio (JSON)", "*.json")])
        if not caminhos:
            return
        r = {"fichas": [], "ignoradas": [], "fornecedores": [], "fornecedores_completados": []}
        for caminho in caminhos:
            try:
                parcial = P.importar_arquivo(caminho)
            except (OSError, ValueError, sqlite3.IntegrityError) as exc:
                self._alterado()
                E.erro(self, f"Não foi possível importar {os.path.basename(caminho)}.\n\n{exc}")
                return
            for k in r:
                r[k] += parcial[k]
        self._alterado()
        linhas = []
        if r["fornecedores"]:
            linhas.append("Fornecedores cadastrados: " + ", ".join(r["fornecedores"]) + ".")
        if r["fornecedores_completados"]:
            linhas.append("Fornecedores com dados completados: " + ", ".join(r["fornecedores_completados"]) + ".")
        linhas.append(f"{len(r['fichas'])} ficha(s) cadastrada(s) como rascunho (inativas no Radar).")
        if r["ignoradas"]:
            linhas.append("Já existiam e foram mantidas sem alteração:\n" + "\n".join(f"• {n}" for n in r["ignoradas"]))
        if r["fichas"]:
            linhas.append("Próximo passo: selecione as fichas e use Formar preço de venda.")
        msg = "\n\n".join(linhas)
        E.info(self, msg, "Importação concluída")

    # ------------------------------------------------------------------ fornecedores e categorias
    def _excluir_fornecedor(self):
        sel = self._selecionados("Fornecedores")
        if not sel:
            return
        nome = self.tabelas["Fornecedores"][0].item(str(sel[0]), "values")[0]
        if not E.confirmar(self, "Excluir fornecedor", f"Excluir o fornecedor \"{nome}\"?"):
            return
        try:
            fornecedores.excluir(sel[0])
        except ValueError as exc:
            E.erro(self, str(exc), "Exclusão não permitida")
            return
        self._alterado()

    def _excluir_categoria(self):
        sel = self._selecionados("Categorias")
        if not sel:
            return
        nome = self.tabelas["Categorias"][0].item(str(sel[0]), "values")[0]
        if not E.confirmar(self, "Excluir categoria", f"Excluir a categoria \"{nome}\"?"):
            return
        try:
            P.excluir_categoria(sel[0])
        except ValueError as exc:
            E.erro(self, str(exc), "Exclusão não permitida")
            return
        self._alterado()

    # ------------------------------------------------------------------ listagem
    def recarregar(self):
        por_tipo = {"Produtos": [], "Serviços": []}
        totais = {"Produtos": 0, "Serviços": 0}
        for item in P.itens():
            aba = "Produtos" if item["tipo"] == "Produto" else "Serviços"
            totais[aba] += 1
            busca = self.buscas[aba].get().strip().casefold()
            if not any(busca in (item.get(k) or "").casefold()
                       for k in ("nome", "modelo", "marca", "categoria", "fornecedor", "termos", "escopo",
                                 "modalidade_servico", "abrangencia", "sku")):
                continue
            try:
                pendente = bool(P.pendencias_radar(item))
                margem = P.margem(item)
            except ValueError:
                pendente, margem = True, None
            situacao = "Cadastro pendente" if pendente else "Ativo" if item["ativo"] else "Inativo"
            if self.situacoes[aba].get() not in ("Todas", situacao):
                continue
            por_tipo[aba].append(dict(item, fabricante=" ".join(filter(None, (item["marca"], item["modelo"]))),
                              compra=fmt_moeda(de_db(item["compra"]), "—"),
                              venda=fmt_moeda(de_db(item["venda"]), "—"),
                              imposto=fmt_pct(de_db(item["imposto"]), "—"),
                              margem=fmt_pct(margem, "—"), ativo=situacao))
        uso_forn = {}
        for item in P.itens():
            if item.get("fornecedor_id"):
                uso_forn[item["fornecedor_id"]] = uso_forn.get(item["fornecedor_id"], 0) + 1
        uso_cat = P.uso_categorias()
        lista_forn = fornecedores.listar(self.buscas["Fornecedores"].get().strip())
        busca_cat = self.buscas["Categorias"].get().strip().casefold()
        todas_cat = P.categorias()
        lista_cat = [c for c in todas_cat
                     if busca_cat in f"{c['nome']} {c.get('descricao') or ''}".casefold()]
        dados_abas = {
            **por_tipo,
            "Fornecedores": [dict(f, itens=uso_forn.get(f["id"], 0)) for f in lista_forn],
            "Categorias": [dict(c, itens=uso_cat.get(c["id"], 0)) for c in lista_cat],
        }
        totais.update(Fornecedores=len(fornecedores.listar()), Categorias=len(todas_cat))
        for nome, dados in dados_abas.items():
            tabela, chaves = self.tabelas[nome]
            selecao = tabela.selection()
            tabela.delete(*tabela.get_children())
            for n, d in enumerate(dados):
                tabela.insert("", "end", iid=d["id"], tags=("par" if n % 2 == 0 else "impar",),
                              values=[d.get(k) if d.get(k) not in (None, "") else "" for k in chaves])
            existentes = [i for i in selecao if tabela.exists(i)]
            if existentes:
                tabela.selection_set(existentes)
            self.contadores[nome].configure(
                text=f"{len(dados)} de {totais[nome]} registro(s) exibido(s)." +
                     (" Duplo clique abre a ficha; selecione várias linhas com Ctrl ou Shift."
                      if nome in por_tipo else " Duplo clique para editar."))


class DialogoPreco(E.Dialogo):
    """Calcula a venda pela margem desejada após imposto e grava nos itens selecionados."""

    def __init__(self, janela, idents):
        super().__init__(janela, "Formar preço de venda", 860, 500)
        self.janela, self.idents = janela, idents
        self.itens = [i for i in P.itens() if i["id"] in idents]
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Formar preço de venda", style="Titulo.TLabel").pack(anchor="w")
        ttk.Label(corpo, style="Suave.TLabel", wraplength=780, justify="left", text=(
            "Venda = custo de entrada ÷ (1 − (imposto + margem) ÷ 100), arredondada para cima ao centavo. "
            "Com a composição fiscal ativa, entram também as taxas e a despesa de saída da ficha. "
            "Deixe o imposto em branco para manter o percentual já cadastrado em cada item.")).pack(
                anchor="w", pady=(2, 10))
        campos = ttk.Frame(corpo)
        campos.pack(fill="x")
        self.margem = tk.StringVar(self)
        self.imposto = tk.StringVar(self)
        E.campo(campos, 0, 0, "Margem desejada após imposto (%)", self.margem, 10)
        E.campo(campos, 0, 2, "Imposto sobre a venda (%)", self.imposto, 10)
        rodape = ttk.Frame(corpo)
        rodape.pack(side="bottom", fill="x")
        q, self.tabela = E.tabela_com_rolagem(corpo, [
            ("nome", "Item", 250, "w"), ("custo", "Custo de entrada", 115, "e"),
            ("imposto", "Imposto", 70, "e"), ("atual", "Venda atual", 105, "e"),
            ("nova", "Nova venda", 105, "e"), ("obs", "Observação", 300, "w")], alturas=8)
        q.pack(fill="both", expand=True, pady=10)
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right")
        self.bt_aplicar = ttk.Button(rodape, text="Aplicar preços", style="Accent.TButton", command=self.aplicar)
        self.bt_aplicar.pack(side="right", padx=6)
        for var in (self.margem, self.imposto):
            var.trace_add("write", lambda *_: self.previsualizar())
        self.previsualizar()
        self.mostrar()

    def previsualizar(self):
        self.tabela.delete(*self.tabela.get_children())
        validos = 0
        for item in self.itens:
            imposto = self.imposto.get().strip() or item.get("imposto")
            try:
                custo = P.custo_unitario(item)
            except ValueError:
                custo = None
            nova, obs = "", ""
            if self.margem.get().strip():
                try:
                    nova = fmt_moeda(P.preco_por_margem(item, self.margem.get(), self.imposto.get().strip() or None))
                    validos += 1
                except ValueError as exc:
                    obs = str(exc)
            else:
                obs = "Informe a margem desejada."
            try:
                imposto_txt = fmt_pct(parse_decimal(imposto, "Imposto"), "—") if imposto else "—"
            except ErroValor:
                imposto_txt = "inválido"
            self.tabela.insert("", "end", values=(
                item["nome"], fmt_moeda(custo, "—"), imposto_txt,
                fmt_moeda(de_db(item.get("venda")), "—"), nova, obs))
        self.bt_aplicar.state(["!disabled"] if validos else ["disabled"])

    def aplicar(self):
        try:
            atualizados, falhas = P.aplicar_preco(self.idents, self.margem.get(), self.imposto.get().strip() or None)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        self.janela._alterado()
        self.janela._retomar()
        msg = f"Preço de venda gravado em {atualizados} item(ns)."
        if falhas:
            msg += "\n\nNão alterados:\n" + "\n".join(f"• {n}: {m}" for n, m in falhas)
        E.info(self.janela, msg, "Formar preço de venda")


class EditorFornecedor(E.Dialogo):
    """Inclusão e edição de fornecedor sem sair do Portfólio."""

    def __init__(self, janela, ident):
        super().__init__(janela, "Fornecedor do Portfólio", 560, 470)
        self.janela, self.ident = janela, ident
        atual = fornecedores.obter(ident) if ident is not None else {}
        self.vars = {k: tk.StringVar(self, value=(atual or {}).get(k) or "") for k in fornecedores.COLUNAS}
        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=12, pady=12)
        for titulo, campos in (("Cadastro e contato", fornecedores.CAMPOS), ("Endereço", fornecedores.ENDERECO)):
            quadro = E.QuadroRolavel(abas, horizontal=False)
            abas.add(quadro, text=titulo)
            interior = quadro.interior
            interior.columnconfigure(1, weight=1)
            for i, (k, rotulo, largura) in enumerate(campos):
                if k == "uf":
                    ttk.Label(interior, text=rotulo).grid(row=i, column=0, sticky="w")
                    ttk.Combobox(interior, textvariable=self.vars[k], values=("", *F.UFS),
                                 state="readonly", width=5).grid(row=i, column=1, sticky="w", pady=3)
                else:
                    E.campo(interior, i, 0, rotulo, self.vars[k], largura)
            if titulo == "Endereço":
                self.bt_cep = ttk.Button(interior, text="Buscar CEP", command=self.buscar_cep)
                self.bt_cep.grid(row=len(campos), column=1, sticky="w", pady=5)
                self.lb_cep = ttk.Label(interior, style="Suave.TLabel", wraplength=360)
                self.lb_cep.grid(row=len(campos) + 1, column=0, columnspan=2, sticky="w")
        rodape = ttk.Frame(self, padding=(12, 0, 12, 12))
        rodape.pack(fill="x")
        ttk.Button(rodape, text="Cancelar", command=self.destroy).pack(side="right")
        ttk.Button(rodape, text="Salvar fornecedor", style="Accent.TButton", command=self.salvar).pack(
            side="right", padx=6)
        self.mostrar()

    def buscar_cep(self):
        import re

        import rotas

        cep = self.vars["cep"].get().strip()
        if not re.fullmatch(r"[0-9]{5}-?[0-9]{3}", cep):
            self.lb_cep.configure(text="Informe um CEP com 8 dígitos.")
            return
        self.bt_cep.state(["disabled"])
        self.lb_cep.configure(text="Consultando CEP…")

        def ok(dados):
            self.bt_cep.state(["!disabled"])
            for k in ("cep", "logradouro", "bairro", "municipio", "uf"):
                if dados.get(k):
                    self.vars[k].set(dados[k])
            self.lb_cep.configure(text="Endereço localizado. Confira o número e o complemento.")

        def falha(exc):
            self.bt_cep.state(["!disabled"])
            self.lb_cep.configure(text=str(exc))

        E.em_segundo_plano(self, lambda: rotas.consultar_cep(cep), ok, falha)

    def salvar(self):
        try:
            fornecedores.salvar({k: v.get() for k, v in self.vars.items()}, self.ident)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        self.janela._alterado()
        self.janela._retomar()


class EditorItem(E.Dialogo):
    def __init__(self, janela, ident, tipo):
        super().__init__(janela, f"Ficha de {tipo.lower()}", 790, 650)
        self.tipo = tipo
        self.janela, self.ident = janela, ident
        item = next((i for i in P.itens() if i["id"] == ident), {})
        abas = ttk.Notebook(self)
        abas.pack(fill="both", expand=True, padx=12, pady=12)
        self.opcoes = {
            "camera": {"": "", "Sim": "Sim", "Não": "Não"},
            "microfone": {"": "", "Sim": "Sim", "Não": "Não"},
        }
        self._fornecedores = {v["id"]: v for v in fornecedores.listar()}
        for campo, registros in (("categoria_id", P.categorias()), ("fornecedor_id", self._fornecedores.values())):
            self.opcoes[campo] = {"": None, **{d["nome"]: d["id"] for d in registros}}
        self.vars = {}
        self.ativo = tk.BooleanVar(self, value=bool(item.get("ativo", tipo == "Serviço")) and not P.pendencias_radar(item))
        self.textos = {}
        financeiro = ("Valores", ("compra", "venda", "imposto", "data_preco", "nota_comercial"))
        if tipo == "Serviço":
            rotulos = dict(CAMPOS, unidade="Unidade de medição (ex.: km, mês, hora, diária)",
                           fornecedor_id="Fornecedor ou parceiro (opcional)",
                           compra="Custo por unidade de medição (R$)",
                           venda="Preço por unidade de medição (R$)", ficha="Descrição complementar")
            grupos = (
                ("Cadastro", ("nome", "categoria_id", "fornecedor_id", "modalidade_servico", "unidade", "abrangencia")),
                ("Escopo e execução", ("escopo", "medicao", "prazo", "equipe", "recursos", "nivel_servico", "habilitacao")),
                ("Radar e referências", ("termos", "oferta", "datasheet", "ficha")), financeiro,
            )
        else:
            rotulos = dict(CAMPOS, imposto="DAS efetivo antes das segregações (%)")
            grupos = (
                ("Cadastro", ("nome", "categoria_id", "fornecedor_id", "marca", "modelo", "unidade", "sku")),
                ("Ficha técnica e Radar", (*P.TECNICOS, "termos", "oferta", "datasheet", "ficha")),
                ("Valores", (*financeiro[1], "preco_historico")),
            )
        for titulo, campos in grupos:
            quadro = E.QuadroRolavel(abas, horizontal=False)
            abas.add(quadro, text=titulo)
            corpo = quadro.interior
            corpo.columnconfigure(1, weight=1)
            for linha, campo in enumerate(campos):
                ttk.Label(corpo, text=rotulos[campo]).grid(row=linha, column=0, sticky="nw", padx=(0, 10), pady=4)
                valor = item.get(campo)
                if campo in ("ficha", "escopo", "medicao", "equipe", "recursos", "habilitacao"):
                    caixa = self.textos[campo] = tk.Text(corpo, height=4, width=35, wrap="word")
                    caixa.insert("1.0", valor or "")
                    caixa.grid(row=linha, column=1, sticky="ew", pady=4)
                    continue
                opcoes = self.opcoes.get(campo)
                if opcoes:
                    valor = next((k for k, v in opcoes.items() if v == valor), "Produto" if campo == "tipo" else "")
                elif campo in ("compra", "venda", "imposto", "preco_historico"):
                    valor = para_campo(de_db(valor))
                var = self.vars[campo] = tk.StringVar(self, value=valor or "")
                widget = (ttk.Combobox(corpo, textvariable=var, values=list(opcoes), state="readonly")
                          if opcoes else ttk.Entry(corpo, textvariable=var))
                widget.grid(row=linha, column=1, sticky="ew", pady=4)
            if titulo == "Valores":
                self._calculadora(corpo, len(campos), item)
            if titulo == "Cadastro":
                self.lb_fornecedor_cadastro = ttk.Label(
                    corpo, style="SuaveBranco.TLabel", wraplength=600, justify="left")
                self.lb_fornecedor_cadastro.grid(row=len(campos), column=0, columnspan=2, sticky="ew", pady=(8, 0))
                self.vars["fornecedor_id"].trace_add("write", self._mostrar_fornecedor_cadastro)
                self._mostrar_fornecedor_cadastro()
        if self.tipo == "Produto":
            self._aba_fiscal(abas, item)
        rodape = ttk.Frame(self, padding=(12, 0, 12, 12))
        rodape.pack(fill="x")
        ttk.Checkbutton(rodape, text="Ativo nas buscas do Radar", variable=self.ativo).pack(side="left")
        ttk.Button(rodape, text="Salvar item", style="Accent.TButton", command=self.salvar).pack(side="right")
        self.mostrar()

    def _calculadora(self, corpo, linha, item):
        """Forma a venda pela margem desejada e mostra a margem resultante enquanto se digita."""
        quadro = ttk.LabelFrame(corpo, text="Formação do preço de venda", padding=8)
        quadro.grid(row=linha, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.margem_desejada = tk.StringVar(self, value=para_campo(de_db(item.get("margem_alvo"))))
        ttk.Label(quadro, text="Margem desejada após imposto (%)").grid(row=0, column=0, sticky="w")
        ttk.Entry(quadro, textvariable=self.margem_desejada, width=10).grid(row=0, column=1, sticky="w", padx=6)
        ttk.Button(quadro, text="Calcular venda", command=self._calcular_venda).grid(row=0, column=2, sticky="w")
        self.lb_margem = ttk.Label(quadro, style="Suave.TLabel", wraplength=560, justify="left")
        self.lb_margem.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        for k in ("compra", "venda", "imposto"):
            self.vars[k].trace_add("write", lambda *_: self._mostrar_margem())
        self._mostrar_margem()

    def _ficha_atual(self):
        ficha = {"tipo": self.tipo}
        for k in ("compra", "venda", "imposto"):
            v = parse_decimal(self.vars[k].get(), k.capitalize())
            ficha[k] = str(v) if v is not None else None
        if self.tipo == "Produto" and hasattr(self, "fiscal_ativo") and self.fiscal_ativo.get():
            ficha.update(F.normalizar({k: self.vars[k].get() for k in (*F.IDENTIFICACAO, *F.NUMERICOS)}))
            ficha["fiscal_ativo"] = True
        return ficha

    def _calcular_venda(self):
        try:
            venda = P.preco_por_margem(self._ficha_atual(), self.margem_desejada.get())
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.vars["venda"].set(para_campo(venda))

    def _mostrar_margem(self):
        if not hasattr(self, "lb_margem"):
            return
        try:
            margem = P.margem(self._ficha_atual())
        except ValueError:
            margem = None
        self.lb_margem.configure(text=(
            f"Margem após imposto com os valores atuais: {fmt_pct(margem)}." if margem is not None else
            "Informe custo, venda e imposto para ver a margem após imposto. "
            "Ou digite a margem desejada e clique em Calcular venda."))

    def _aba_fiscal(self, abas, item):
        aba = ttk.Frame(abas, padding=8)
        abas.add(aba, text="Fiscal e custo final")
        self.fiscal_ativo = tk.BooleanVar(self, value=bool(item.get("fiscal_ativo")))
        ttk.Checkbutton(aba, text="Usar composição fiscal no custo do produto", variable=self.fiscal_ativo,
                        command=self._atualizar_fiscal).pack(anchor="w")
        origem = ttk.Frame(aba)
        origem.pack(fill="x", pady=(4, 0))
        self.lb_endereco_fornecedor = ttk.Label(origem, style="Suave.TLabel", wraplength=490)
        self.lb_endereco_fornecedor.pack(side="left", fill="x", expand=True)
        self.bt_usar_uf = ttk.Button(origem, text="Usar UF do cadastro", command=self._usar_uf_fornecedor)
        self.bt_usar_uf.pack(side="right", padx=(8, 0))

        quadro = E.QuadroRolavel(aba, horizontal=False)
        quadro.pack(fill="both", expand=True, pady=(5, 0))
        corpo = quadro.interior
        corpo.columnconfigure(1, weight=1)
        ttk.Label(corpo, text="Use o preço do produto na aba Valores. Informe apenas acréscimos ainda não incluídos "
                  "nesse preço, por unidade. Use 0 quando confirmar que o encargo não se aplica.",
                  style="SuaveBranco.TLabel", wraplength=610, justify="left").grid(
                      row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        grupos = (("Frete da compra · informe por unidade ou total e quantidade", F.FRETE),
                  ("Encargos de entrada por unidade", F.ENTRADA),
                  ("Dados da operação", F.IDENTIFICACAO), ("Alíquotas e receita de referência", F.DECLARATORIOS),
                  ("Tributos de saída e simulação", F.SAIDA))
        linha = 1
        for titulo, campos in grupos:
            ttk.Label(corpo, text=titulo, style="Branco.TLabel", font=E.F_NEGRITO).grid(
                row=linha, column=0, columnspan=2, sticky="w", pady=(8, 3))
            for campo, rotulo in campos.items():
                linha += 1
                ttk.Label(corpo, text=rotulo, style="Branco.TLabel", wraplength=310).grid(
                    row=linha, column=0, sticky="w", padx=(0, 10), pady=3)
                opcoes = F.OPCOES.get(campo)
                if campo in ("uf_fornecedor", "uf_destino"):
                    opcoes = ("", *F.UFS)
                inicial = item.get(campo) or ""
                if campo in F.NUMERICOS and inicial:
                    inicial = inicial.replace(".", ",")
                var = self.vars[campo] = tk.StringVar(self, value=inicial)
                entrada = (ttk.Combobox(corpo, values=opcoes, textvariable=var, state="readonly")
                           if opcoes else ttk.Entry(corpo, textvariable=var))
                entrada.grid(row=linha, column=1, sticky="ew", pady=3)
                var.trace_add("write", lambda *_: self._atualizar_fiscal())
            linha += 1
        self.lb_fiscal = ttk.Label(aba, justify="left", wraplength=660)
        self.lb_fiscal.pack(anchor="w", fill="x", pady=(6, 0))
        for k in ("compra", "imposto"):
            self.vars[k].trace_add("write", lambda *_: self._atualizar_fiscal())
        self.vars["fornecedor_id"].trace_add("write", self._mostrar_endereco_fornecedor)
        self._mostrar_endereco_fornecedor()
        self._atualizar_fiscal()

    def _fornecedor_selecionado(self):
        fid = self.opcoes["fornecedor_id"].get(self.vars["fornecedor_id"].get())
        return self._fornecedores.get(fid) or {}

    def _mostrar_fornecedor_cadastro(self, *_):
        f = self._fornecedor_selecionado()
        if not f:
            self.lb_fornecedor_cadastro.configure(text="")
            return
        partes = (", ".join(filter(None, (f.get("logradouro"), f.get("numero"), f.get("complemento")))),
                  f.get("bairro"), "/".join(filter(None, (f.get("municipio"), f.get("uf")))), f.get("cep"))
        endereco = " · ".join(filter(None, partes))
        texto = f'{f.get("razao_social") or f["nome"]} · {f.get("cnpj") or "CNPJ não informado"}'
        self.lb_fornecedor_cadastro.configure(text=texto + "\n" + (endereco or "Endereço a preencher no fornecedor."))

    def _mostrar_endereco_fornecedor(self, *_):
        f = self._fornecedor_selecionado()
        local = "/".join(filter(None, (f.get("municipio"), f.get("uf"))))
        self.lb_endereco_fornecedor.configure(
            text=f"Endereço cadastrado: {local or 'município e UF a preencher'}. Confira a UF de emissão na NF-e.")
        self.bt_usar_uf.state(["!disabled"] if f.get("uf") else ["disabled"])

    def _usar_uf_fornecedor(self):
        uf = self._fornecedor_selecionado().get("uf")
        atual = self.vars["uf_fornecedor"].get()
        if uf and (not atual or atual == uf or E.confirmar(
                self, "UF de emissão", f"Substituir a UF informada ({atual}) pela UF do cadastro ({uf})?")):
            self.vars["uf_fornecedor"].set(uf)

    def _atualizar_fiscal(self):
        if not self.fiscal_ativo.get():
            self.lb_fiscal.configure(text="Composição fiscal desativada. O custo usa o valor da aba Valores.")
            return
        try:
            dados = F.normalizar({k: self.vars[k].get() for k in (*F.IDENTIFICACAO, *F.NUMERICOS)}
                                  | {"fiscal_ativo": True})
            for k in ("compra", "imposto"):
                dados[k] = parse_decimal(self.vars[k].get(), "Compra" if k == "compra" else "DAS efetivo")
            resultado = F.calcular(dados)
        except (ValueError, ErroValor) as exc:
            self.lb_fiscal.configure(text=str(exc))
            return
        frete = fmt_moeda(resultado["frete_unitario"], "pendente")
        if resultado["falta_entrada"]:
            self.lb_fiscal.configure(text=f"Frete por unidade  {frete}\nCusto de entrada pendente · "
                                          + "; ".join(resultado["falta_entrada"]))
            return
        custo = fmt_moeda(resultado["custo"])
        das = fmt_pct(resultado["das_liquido"], "pendente")
        equilibrio = fmt_moeda(resultado["equilibrio"], "pendente")
        minimo = fmt_moeda(resultado["minimo"], "pendente")
        tributos = fmt_moeda(resultado["tributos_taxas_no_minimo"], "pendente")
        self.lb_fiscal.configure(text=f"Custo final de entrada  {custo}     Frete por unidade  {frete}     DAS líquido  {das}\n"
                                      f"Ponto de equilíbrio  {equilibrio}     Preço mínimo com margem  {minimo}\n"
                                      f"Tributos e taxas no preço mínimo  {tributos}")

    def salvar(self):
        dados = {k: self.opcoes[k][v.get()] if k in self.opcoes else v.get() for k, v in self.vars.items()}
        dados.update({k: campo.get("1.0", "end-1c") for k, campo in self.textos.items()})
        if self.ident is not None:
            anterior = next(i for i in P.itens() if i["id"] == self.ident)
            for k in ("marca", "modelo"):
                dados.setdefault(k, anterior[k])
        dados.update(tipo=self.tipo, ativo=self.ativo.get())
        if self.tipo == "Produto":
            dados["fiscal_ativo"] = self.fiscal_ativo.get()
        try:
            P.salvar_item(dados, self.ident)
        except (ValueError, ErroValor, sqlite3.IntegrityError) as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        self.janela._alterado()
        self.janela._retomar()


class EditorCategoria(E.Dialogo):
    def __init__(self, janela, ident):
        super().__init__(janela, "Categoria do Portfólio", 510, 245)
        categoria = next((i for i in P.categorias() if i["id"] == ident), {})
        nome = tk.StringVar(self, value=categoria.get("nome", ""))
        descricao = tk.StringVar(self, value=categoria.get("descricao", ""))
        corpo = ttk.Frame(self, padding=14)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(1, weight=1)
        E.campo(corpo, 0, 0, "Nome", nome, 28)
        E.campo(corpo, 1, 0, "Descrição", descricao, 28)

        def salvar():
            try:
                P.salvar_categoria(nome.get(), descricao.get(), ident)
            except ValueError as exc:
                E.erro(self, str(exc))
                return
            except sqlite3.IntegrityError:
                E.erro(self, "Já existe uma categoria com esse nome.")
                return
            self.destroy()
            janela._alterado()
            janela._retomar()

        ttk.Button(corpo, text="Salvar categoria", style="Accent.TButton", command=salvar).grid(row=2, column=1, pady=10)
        self.mostrar()
