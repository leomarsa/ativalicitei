"""CRUD do Portfólio: produtos, serviços, categorias, fornecedores, preço por margem e importação de fichas.
Usa banco temporário (BaseBanco); nenhuma credencial ou banco real é tocado."""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import tempfile
import tkinter as tk
import unittest
from decimal import Decimal
from unittest.mock import patch

from apoio_automacao import BaseBanco
import database
import estilo
import fornecedores
import portfolio as P

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestPortfolioCrud(BaseBanco):
    def _base(self):
        cat = P.salvar_categoria("Telas interativas")
        forn = fornecedores.salvar({"nome": "Fornecedor Teste", "municipio": "São Paulo", "uf": "SP"})
        return cat, forn

    def _produto(self, **extra):
        cat, forn = self._base() if not hasattr(self, "_ids") else self._ids
        self._ids = (cat, forn)
        dados = {"tipo": "Produto", "nome": "Lousa 65", "categoria_id": cat, "fornecedor_id": forn,
                 "unidade": "un", "compra": "10.000,00", "termos": "lousa digital", "ativo": False}
        dados.update(extra)
        return P.salvar_item(dados)

    def test_preco_por_margem_reproduz_a_margem(self):
        ident = self._produto()
        item = P._dados_edicao(ident)
        venda = P.preco_por_margem(item, "20", "6")
        self.assertEqual(venda, Decimal("13513.52"))
        margem = P.margem(dict(item, venda=str(venda), imposto="6"))
        self.assertAlmostEqual(float(margem), 20.0, places=2)
        with self.assertRaises(ValueError):
            P.preco_por_margem(item, "20")  # sem imposto cadastrado
        with self.assertRaises(ValueError):
            P.preco_por_margem(item, "95", "6")

    def test_aplicar_preco_grava_venda_imposto_e_preserva_dados(self):
        ident = self._produto(polegadas="65", preco_historico="9.000,00")
        sem_custo = self._produto(nome="Sem custo", compra="")
        atualizados, falhas = P.aplicar_preco([ident, sem_custo], "25", "6,5")
        self.assertEqual(atualizados, 1)
        self.assertEqual(falhas[0][0], "Sem custo")
        item = P._dados_edicao(ident)
        self.assertEqual(item["imposto"], Decimal("6.5"))
        self.assertEqual(item["compra"], Decimal("10000"))
        self.assertEqual(item["polegadas"], "65")
        self.assertEqual(item["preco_historico"], Decimal("9000"))
        gravado = next(i for i in P.itens() if i["id"] == ident)
        self.assertAlmostEqual(float(P.margem(gravado)), 25, 1)

    def test_imposto_zero_nao_vira_vazio(self):
        ident = self._produto(imposto="0", venda="12000")
        P.definir_ativo(ident, False)
        self.assertEqual(P._dados_edicao(ident)["imposto"], Decimal("0"))

    def test_ativar_desativar_e_duplicar(self):
        ident = self._produto()
        with self.assertRaises(ValueError):
            P.definir_ativo(ident, True)  # sem venda
        P.aplicar_preco([ident], "20", "6")
        P.definir_ativo(ident, True)
        self.assertEqual(P._dados_edicao(ident)["ativo"], 1)
        copia = P.duplicar_item(ident)
        dup = P._dados_edicao(copia)
        self.assertEqual(dup["nome"], "Lousa 65 (cópia)")
        self.assertEqual(dup["ativo"], 0)
        P.definir_ativo(ident, False)
        self.assertEqual(P._dados_edicao(ident)["ativo"], 0)

    def test_excluir_servico_e_bloqueio_por_cotacao(self):
        servico = P.salvar_item({"tipo": "Serviço", "nome": "Instalação", "unidade": "hora", "ativo": False})
        P.excluir_item(servico)
        self.assertFalse(any(i["id"] == servico for i in P.itens()))
        produto = self._produto()
        con = database.conexao()
        lic = con.execute("INSERT INTO licitacoes (numero, orgao) VALUES ('1/2026', 'Órgão')").lastrowid
        con.execute("INSERT INTO itens (licitacao_id, numero_item, descricao, quantidade, referencias_portfolio) "
                    "VALUES (?, '1', 'x', '1', ?)", (lic, json.dumps({"1": {"id": produto}})))
        con.commit()
        with self.assertRaisesRegex(ValueError, "vinculado"):
            P.excluir_item(produto)
        with self.assertRaises(ValueError):
            P.excluir_item(999999)

    def test_excluir_categoria(self):
        ident = self._produto()
        cat = self._ids[0]
        with self.assertRaisesRegex(ValueError, "usada"):
            P.excluir_categoria(cat)
        P.excluir_item(ident)
        P.excluir_categoria(cat)
        self.assertEqual(P.categorias(), [])

    def test_importar_catalogos_do_repositorio(self):
        fornecedores.salvar({"nome": "QUALIPIX"})
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "qualipix_totens.json"))
        self.assertEqual(len(r["fichas"]), 3)
        totens = [i for i in P.itens() if i["categoria"] == "Totens interativos"]
        self.assertEqual({i["polegadas"] for i in totens}, {"32", "43", "55"})
        self.assertTrue(all(i["fornecedor"] == "QUALIPIX" and not i["ativo"] for i in totens))
        self.assertEqual({de for de in (i["compra"] for i in totens)}, {"10440.00", "11390.50", "12340.50"})
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "novalogi_totem_ft3.json"))
        self.assertEqual(r["fornecedores"], ["NOVALOGI"])
        nova = fornecedores.obter(fornecedores.id_por_nome("NOVALOGI", criar=False))
        self.assertEqual(nova["cnpj"], "60.064.366/0001-56")
        self.assertEqual((nova["municipio"], nova["uf"]), ("São Paulo", "SP"))
        ft3 = next(i for i in P.itens() if i["modelo"] == "FT3")
        self.assertEqual(ft3["compra"], "8200.00")
        # reimportar não duplica nem sobrescreve
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "qualipix_totens.json"))
        self.assertEqual((len(r["fichas"]), len(r["ignoradas"])), (0, 3))
        self.assertEqual(len(P.itens()), 4)

    def test_importar_servico_proprio_ativasga(self):
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "ativa_ativasga.json"))
        self.assertEqual(r["fornecedores"], ["ATIVA SOLUÇÕES TECH"])
        servico, = P.itens()
        self.assertEqual((servico["tipo"], servico["unidade"], servico["fornecedor"]),
                         ("Serviço", "mês", "ATIVA SOLUÇÕES TECH"))
        self.assertIn("Essencial (6 atendentes)", servico["medicao"])
        self.assertFalse(servico["ativo"])
        status, _ = P.triagem("Sistema de gerenciamento de filas, mensalidade", servico)
        self.assertEqual(status, "Requer revisão")

    def test_importar_servicos_ativa(self):
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "ativa_servicos.json"))
        self.assertEqual(len(r["fichas"]), 9)
        servicos = P.itens()
        self.assertTrue(all(i["tipo"] == "Serviço" and not i["ativo"] and i["compra"] is None for i in servicos))
        self.assertTrue(all(i["termos"] and i["escopo"] and i["unidade"] for i in servicos))
        gerador = next(i for i in servicos if "geradores" in i["nome"])
        self.assertEqual(P.triagem("Locação de grupo gerador por diárias", gerador)[0], "Requer revisão")
        r = P.importar_arquivo(os.path.join(RAIZ, "catalogos", "ativa_servicos.json"))
        self.assertEqual((len(r["fichas"]), len(r["ignoradas"])), (0, 9))

    def test_importar_arquivo_invalido(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"fichas": "x"}, f)
        self.addCleanup(os.remove, f.name)
        with self.assertRaises(ValueError):
            P.importar_arquivo(f.name)


class TestJanelaPortfolio(BaseBanco):
    def test_botoes_de_crud_em_todas_as_abas(self):
        try:
            raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(raiz.destroy)
        estilo.aplicar_estilo(raiz)
        import portfolio_ui

        cat = P.salvar_categoria("Totens")
        forn = fornecedores.salvar({"nome": "Fornecedor UI", "municipio": "Uberlândia", "uf": "MG"})
        ident = P.salvar_item({"tipo": "Produto", "nome": "Totem UI", "categoria_id": cat, "fornecedor_id": forn,
                               "unidade": "un", "compra": "1000", "termos": "totem", "ativo": False})
        janela = portfolio_ui.JanelaPortfolio(raiz)
        self.addCleanup(lambda: janela.winfo_exists() and janela.destroy())
        raiz.update()

        def botoes(nome):
            aba = janela.abas.nametowidget(janela.abas.tabs()[["Produtos", "Serviços", "Fornecedores", "Categorias"].index(nome)])
            achados = []
            pilha = [aba]
            while pilha:
                w = pilha.pop()
                pilha.extend(w.winfo_children())
                if w.winfo_class() == "TButton":
                    achados.append(w.cget("text"))
            return set(achados)

        for nome in ("Produtos", "Serviços"):
            self.assertTrue({"Novo cadastro", "Editar", "Excluir", "Duplicar", "Ativar / desativar",
                             "Formar preço de venda", "Importar fichas"} <= botoes(nome), nome)
        for nome in ("Fornecedores", "Categorias"):
            self.assertTrue({"Editar", "Excluir"} <= botoes(nome), nome)
        tabela = janela.tabelas["Produtos"][0]
        self.assertEqual(tabela.item(str(ident), "values")[5], "R$ 1.000,00")
        self.assertEqual(tabela.item(str(ident), "values")[6], "—")
        # Formar preço pelo diálogo
        tabela.selection_set(str(ident))
        with patch("estilo.info"):
            dialogo = portfolio_ui.DialogoPreco(janela, [ident])
            dialogo.margem.set("20")
            dialogo.imposto.set("6")
            raiz.update()
            self.assertEqual(dialogo.tabela.item(dialogo.tabela.get_children()[0], "values")[4], "R$ 1.351,36")
            dialogo.aplicar()
        valores = tabela.item(str(ident), "values")
        self.assertEqual(valores[6:9], ("R$ 1.351,36", "6,00 %", "20,00 %"))
        # Busca e filtro de situação
        janela.buscas["Produtos"].set("inexistente")
        self.assertEqual(tabela.get_children(), ())
        janela.buscas["Produtos"].set("")
        janela.situacoes["Produtos"].set("Ativo")
        self.assertEqual(tabela.get_children(), ())
        janela.situacoes["Produtos"].set("Todas")
        # Editor de fornecedor salva dentro do Portfólio
        editor = portfolio_ui.EditorFornecedor(janela, forn)
        editor.vars["telefone"].set("(34) 3333-0000")
        editor.salvar()
        self.assertEqual(fornecedores.obter(forn)["telefone"], "(34) 3333-0000")
        # Excluir categoria em uso é bloqueado; excluir produto libera
        janela.tabelas["Categorias"][0].selection_set(str(cat))
        with patch("estilo.confirmar", return_value=True), patch("estilo.erro") as erro:
            janela._excluir_categoria()
            erro.assert_called_once()
            tabela.selection_set(str(ident))
            janela._excluir_itens("Produto")
            janela.tabelas["Categorias"][0].selection_set(str(cat))
            janela._excluir_categoria()
        self.assertEqual(P.categorias(), [])

    def test_editor_calcula_venda_pela_margem(self):
        try:
            raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(raiz.destroy)
        estilo.aplicar_estilo(raiz)
        import portfolio_ui

        janela = portfolio_ui.JanelaPortfolio(raiz)
        editor = portfolio_ui.EditorItem(janela, None, "Serviço")
        editor.vars["compra"].set("100")
        editor.vars["imposto"].set("10")
        editor.margem_desejada.set("20")
        editor._calcular_venda()
        self.assertEqual(editor.vars["venda"].get(), "142,86")
        self.assertIn("20,00 %", editor.lb_margem.cget("text"))


if __name__ == "__main__":
    unittest.main()
