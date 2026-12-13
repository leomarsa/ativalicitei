"""Interface Tkinter do Portfólio."""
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


class JanelaPortfolio(E.Dialogo):
    def __init__(self, master, ao_alterar=None):
        super().__init__(master, "Portfólio", 1120, 640)
        self.ao_alterar = ao_alterar
        self.tabelas = {}
        corpo = ttk.Frame(self, padding=12)
        corpo.pack(fill="both", expand=True)
        ttk.Label(corpo, text="Portfólio", style="Titulo.TLabel").pack(anchor="w")
        abas = ttk.Notebook(corpo)
        abas.pack(fill="both", expand=True, pady=8)
        self.buscas = {nome: tk.StringVar(self) for nome in ("Produtos", "Serviços")}
        valores = [("compra", "Custo de entrada", 112), ("venda", "Venda", 95),
                   ("imposto", "Imposto", 75), ("margem", "Margem após imposto", 130),
                   ("ativo", "Situação no Radar", 124)]
        self._aba(abas, "Produtos", [
            ("nome", "Produto", 200), ("fabricante", "Marca / modelo", 165),
            ("categoria", "Categoria", 115), ("fornecedor", "Fornecedor", 140),
            ("unidade", "Unidade", 85), *valores],
            lambda i: EditorItem(self, i, "Produto"))
        self._aba(abas, "Serviços", [
            ("nome", "Serviço", 220), ("categoria", "Categoria", 115),
            ("modalidade_servico", "Forma de execução", 140), ("unidade", "Medição", 100),
            ("abrangencia", "Área de atendimento", 150), *valores],
            lambda i: EditorItem(self, i, "Serviço"))
        self._aba(abas, "Fornecedores", [
            ("nome", "Fornecedor", 190), ("razao_social", "Razão social", 200), ("cnpj", "CNPJ", 145),
            ("municipio", "Município", 130), ("uf", "UF", 55),
            ("telefone", "Telefone", 130), ("email", "E-mail", 190)],
            lambda _: fornecedores.JanelaFornecedores(self, ao_alterar=self._fornecedores_alterados),
            botao="Gerenciar fornecedores")
        self._aba(abas, "Categorias", [("nome", "Categoria", 250), ("descricao", "Descrição", 550)],
                  lambda i: EditorCategoria(self, i))
        ttk.Button(corpo, text="Fechar", command=self.destroy).pack(side="right")
        for busca in self.buscas.values():
            busca.trace_add("write", lambda *_: self.recarregar())
        self.recarregar()
        self.mostrar()

    def _aba(self, abas, nome, colunas, editar, botao=None):
        frame = ttk.Frame(abas, padding=8)
        abas.add(frame, text=nome)
        barra = ttk.Frame(frame)
        barra.pack(fill="x", pady=(0, 8))
        if nome in self.buscas:
            ttk.Label(barra, text="Buscar no Portfólio").pack(side="left")
            ttk.Entry(barra, textvariable=self.buscas[nome], width=30).pack(side="left", padx=8)
        q, tabela = E.tabela_com_rolagem(frame, [(k, t, w, "w") for k, t, w in colunas])
        q.pack(fill="both", expand=True)
        self.tabelas[nome] = (tabela, [k for k, _, _ in colunas])

        def abrir(_=None):
            if botao:
                editar(None)
            elif tabela.selection():
                editar(int(tabela.selection()[0]))

        ttk.Button(barra, text=botao or "Novo", command=lambda: editar(None)).pack(side="left", padx=(0, 6))
        if not botao:
            ttk.Button(barra, text="Editar selecionado", command=abrir).pack(side="left")
        if nome == "Produtos":
            ttk.Button(barra, text="Excluir produto", style="Perigo.TButton",
                       command=self._excluir_produto).pack(side="left", padx=(6, 0))
        tabela.bind("<Double-1>", abrir)

    def _excluir_produto(self):
        tabela = self.tabelas["Produtos"][0]
        sel = tabela.selection()
        if not sel:
            E.info(self, "Selecione o produto a excluir.")
            return
        ident = int(sel[0])
        nome = tabela.item(sel[0], "values")[0]
        if not E.confirmar(self, "Excluir produto", f"Excluir {nome} do Portfólio?"):
            return
        try:
            P.excluir_produto(ident)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.recarregar()

    def _fornecedores_alterados(self):
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar()

    def recarregar(self):
        por_tipo = {"Produtos": [], "Serviços": []}
        for item in P.itens():
            aba = "Produtos" if item["tipo"] == "Produto" else "Serviços"
            busca = self.buscas[aba].get().strip().casefold()
            if not any(busca in (item.get(k) or "").casefold()
                       for k in ("nome", "modelo", "marca", "categoria", "fornecedor", "termos", "escopo", "modalidade_servico", "abrangencia")):
                continue
            custo = P.custo_unitario(item)
            situacao = ("Cadastro pendente" if P.pendencias_radar(item)
                        else "Ativo" if item["ativo"] else "Inativo")
            por_tipo[aba].append(dict(item, fabricante=" ".join(filter(None, (item["marca"], item["modelo"]))),
                              compra=fmt_moeda(de_db(item["compra"]), "—"),
                              venda=fmt_moeda(de_db(item["venda"]), "—"),
                              imposto=fmt_pct(de_db(item["imposto"]), "—"),
                              margem=fmt_pct(P.margem(item), "—"), ativo=situacao))
        for nome, dados in (*por_tipo.items(), ("Categorias", P.categorias()), ("Fornecedores", fornecedores.listar())):
            tabela, chaves = self.tabelas[nome]
            tabela.delete(*tabela.get_children())
            for d in dados:
                tabela.insert("", "end", iid=d["id"], values=[d.get(k) or "" for k in chaves])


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
        self.janela.recarregar()
        self.janela.grab_set()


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
            janela.recarregar()
            janela.grab_set()

        ttk.Button(corpo, text="Salvar categoria", style="Accent.TButton", command=salvar).grid(row=2, column=1, pady=10)
        self.mostrar()
