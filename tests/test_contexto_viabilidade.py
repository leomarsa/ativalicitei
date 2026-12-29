import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from unittest.mock import patch

import agente_ia


class TestContextoViabilidade(unittest.TestCase):
    def test_portfolio_localizacao_e_valores_por_item(self):
        catalogo = [
            {"id": 1, "tipo": "Produto", "nome": "Tela interativa", "modelo": "T1", "unidade": "un",
             "termos": "tela interativa", "compra": "13410.00", "venda": "15000.00", "imposto": "5",
             "fornecedor": "Nome comercial excluído"},
            {"id": 2, "tipo": "Serviço", "nome": "Locação de som", "modelo": "", "unidade": "diária",
             "termos": "sonorização", "escopo": "Som e operador", "compra": None},
        ]
        dados = [
            {"numero_item": "1", "descricao": "Tela interativa para escola", "natureza": "Produto", "unidade": "un"},
            {"numero_item": "2", "descricao": "Sonorização de eventos", "natureza": "Serviço", "unidade": "diária"},
            {"numero_item": "3", "descricao": "Aquisição de papel", "natureza": "Produto", "unidade": "resma"},
        ]
        with patch("logistica.obter_empresa", return_value={"municipio": "Cuiabá", "uf": "MT", "cnpj": "omitido"}), patch(
            "portfolio.itens", return_value=catalogo
        ):
            contexto = agente_ia.contexto_viabilidade({"municipio": "Poconé", "uf": "MT"}, dados)
        self.assertEqual(contexto["base_empresa"]["municipio"], "Cuiabá")
        self.assertEqual(contexto["municipio_licitacao"]["municipio"], "Poconé")
        self.assertNotIn("cnpj", contexto["base_empresa"])
        produto, servico, sem_ficha = contexto["correspondencias"]
        ficha, = produto["fichas"]
        self.assertEqual((ficha["custo_referencia"], ficha["venda_referencia"], ficha["imposto_referencia_pct"]),
                         ("13410.00", "15000.00", "5"))
        self.assertNotIn("fornecedor", ficha)
        self.assertIsNone(servico["fichas"][0]["custo_referencia"])
        self.assertEqual(servico["fichas"][0]["escopo"], "Som e operador")
        self.assertEqual(sem_ficha["fichas"], [])

    def test_parecer_usa_subtotal_sem_tratar_encargos_pendentes_como_zero(self):
        item = {
            "id": 5, "nome": "Lousa interativa Aurola", "modelo": "", "tipo": "Produto",
            "unidade": "un", "termos": "lousa interativa", "compra": "9590", "fiscal_ativo": True,
            "frete_entrada": "600", "fornecedor_uf": "SP", "uf_destino": "MT", "uf_fornecedor": "",
        }
        edital = [{"numero_item": "1", "descricao": "Lousa interativa 65 polegadas",
                   "natureza": "Produto", "unidade": "unidade", "valor_max_unit": "13000"}]
        padroes = {"impostos_padrao": "8", "margem_minima_padrao": "10", "margem_padrao": "30"}
        with patch("logistica.obter_empresa", return_value={"municipio": "Cuiabá", "uf": "MT"}), patch(
            "portfolio.itens", return_value=[item]
        ), patch("agente_ia.database.obter_config", side_effect=padroes.get):
            contexto = agente_ia.contexto_viabilidade({"uf": "MT"}, edital)
            edital[0]["unidade"] = "lote"
            outro = agente_ia.contexto_viabilidade({"uf": "MT"}, edital)
        fiscal = contexto["correspondencias"][0]["fichas"][0]["composicao_fiscal"]
        self.assertEqual(fiscal["subtotal_conhecido"], "10190")
        self.assertEqual(fiscal["fornecedor_uf"], "SP")
        self.assertIsNone(fiscal["uf_fornecedor"])
        self.assertIsNone(fiscal["custo_entrada_completo"])
        self.assertIsNone(fiscal["icms_entrada"])
        self.assertIn("DAS efetivo da operação", fiscal["pendencias"])
        self.assertEqual(fiscal["cenarios"][1]["preco_unitario"], "12426.83")
        self.assertEqual(fiscal["cenarios"][1]["diferenca_ate_teto"], "573.17")
        self.assertEqual(fiscal["cenarios"][2]["preco_unitario"], "16435.49")
        self.assertIsNone(outro["correspondencias"][0]["fichas"][0]["composicao_fiscal"]["teto_unitario_comparavel"])
