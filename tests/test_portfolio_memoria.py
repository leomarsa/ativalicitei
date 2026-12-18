"""Memória do portfólio para as IAs: junta o texto "Portfólio da empresa" e as fichas do Portfólio.
Usa banco temporário (BaseBanco); nenhuma credencial ou banco real é tocado."""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest

from apoio_automacao import BaseBanco
import compatibilidade
import conhecimento_ia as K
import copiloto_ia
import fornecedores
import portfolio as P
import portfolio_memoria as M
import radar_dados


class TestPortfolioMemoria(BaseBanco):
    def _cadastrar(self):
        radar_dados.salvar("portfolio", "Totens de autoatendimento\nSistemas de gestão de filas")
        cat = P.salvar_categoria("Sistemas de atendimento")
        forn = fornecedores.salvar({"nome": "Fornecedor Secreto Ltda", "municipio": "Cuiabá", "uf": "MT"})
        P.salvar_item({"tipo": "Serviço", "nome": "AtivaSGA gestão de atendimento", "categoria_id": cat,
                       "fornecedor_id": forn, "unidade": "mês", "venda": "1.234,56",
                       "termos": "senha eletrônica; painel de chamada"})
        P.salvar_item({"tipo": "Produto", "nome": "Totem FT3", "categoria_id": cat, "fornecedor_id": forn,
                       "unidade": "un", "compra": "9.876,54", "termos": "quiosque interativo", "ativo": False})

    def test_bloco_tem_as_duas_fontes_sem_valores_nem_fornecedores(self):
        self._cadastrar()
        b = M.bloco()
        self.assertIn("Totens de autoatendimento", b)
        self.assertIn("AtivaSGA gestão de atendimento", b)
        self.assertIn("Totem FT3", b)
        self.assertIn("rascunho", b)
        self.assertIn("ativa no Radar", b)
        for proibido in ("1.234,56", "1234.56", "9.876,54", "9876.54", "Fornecedor Secreto"):
            self.assertNotIn(proibido, b)

    def test_bloco_vazio_sem_portfolio(self):
        self.assertEqual(M.bloco(), "")
        self.assertNotIn("PORTFÓLIO DA EMPRESA", K.instrucoes())

    def test_bloco_respeita_limites(self):
        lista = [{"tipo": "Produto", "nome": f"Item {n:03d}", "ativo": 1} for n in range(200)]
        b = M.bloco(texto="x" * 10000, lista=lista)
        self.assertLessEqual(len(b), M.LIMITE_BLOCO)
        self.assertIn("resumido", b)

    def test_instrucoes_de_todas_as_ias_incluem_a_memoria(self):
        self._cadastrar()
        inst = K.instrucoes()
        self.assertIn("PORTFÓLIO DA EMPRESA", inst)
        self.assertIn("Totem FT3", inst)
        self.assertTrue(inst.rstrip().endswith(K.REGRAS_FIXAS.rstrip()))
        self.assertIn("AtivaSGA", copiloto_ia.instrucoes())

    def test_compatibilidade_usa_fichas_ativas(self):
        self._cadastrar()
        texto = compatibilidade.portfolio()
        self.assertIn("Totens de autoatendimento", texto)
        self.assertIn("painel de chamada", texto)
        self.assertNotIn("quiosque interativo", texto)       # rascunho não pontua no Radar
        self.assertGreater(compatibilidade.pontuar({"objeto": "Aquisição de painel de chamada de senha"}), 0)

    def test_compatibilidade_so_com_fichas(self):
        P.salvar_item({"tipo": "Serviço", "nome": "Desenvolvimento de software sob demanda"})
        self.assertIn("Desenvolvimento de software", compatibilidade.portfolio())

    def test_contexto_licitacao_inclui_texto(self):
        self._cadastrar()
        ctx = M.contexto_licitacao({"objeto": "Contratação de sistema de gestão de filas"}, [])
        self.assertIn("Sistemas de gestão de filas", ctx)


if __name__ == "__main__":
    unittest.main()
