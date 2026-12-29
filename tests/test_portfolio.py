import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from decimal import Decimal

import portfolio
import radar_itens


class TestPortfolio(unittest.TestCase):
    def test_radar_cruza_mesma_busca_com_dois_modelos(self):
        base = {"nome": "Tela 65", "polegadas": "65", "termos": "painel interativo"}
        produtos = portfolio.produtos_radar([
            dict(base, modelo="A", toques="20", android="8"),
            dict(base, modelo="B", toques="50", android="13"),
        ])
        resultado = radar_itens.casar_itens([
            {"numero_item": 1, "descricao": "Painel interativo 65 polegadas, 40 pontos de toque, Android 13"},
        ], produtos)
        self.assertEqual([r["triagem"] for r in resultado], ["Divergência técnica", "Potencial"])
        self.assertTrue(all(r["produto_id"] is None for r in resultado))

    def test_nao_confirma_campo_ausente_ou_alternativas(self):
        status, _ = portfolio.triagem("65 ou 75 polegadas e câmera integrada", {"polegadas": "65"})
        self.assertEqual(status, "Requer revisão")

    def test_margem_apos_imposto(self):
        self.assertEqual(portfolio.margem({"compra": "28000", "venda": "40000", "imposto": "6"}), Decimal("24"))
        self.assertIsNone(portfolio.margem({"compra": "28000", "venda": None, "imposto": None}))

    def test_servico_com_medicoes_diferentes_no_mesmo_objeto(self):
        ficha = {"tipo": "Serviço", "nome": "Locação de ônibus escolar", "modelo": "",
                 "termos": "locação de ônibus escolar", "unidade": "km"}
        produto, = portfolio.produtos_radar([ficha])
        objeto = "Locação de ônibus escolar, por quilômetro efetivamente rodado, e caminhão baú por mensalidade"
        resultado = radar_itens.casar_objeto({"objeto": objeto}, produto)
        self.assertEqual(resultado["triagem"], "Requer revisão")
        self.assertIn("km", resultado["evidencias"][0])
        self.assertIn("mensalidade", resultado["evidencias"][0])

    def test_servico_separa_unidade_do_objeto_e_do_item_oficial(self):
        ficha = {"tipo": "Serviço", "nome": "Consultoria", "modelo": "", "termos": "consultoria", "unidade": "mês"}
        produto, = portfolio.produtos_radar([ficha])
        texto = "Consultoria especializada medida em horas de consultoria"
        self.assertEqual(radar_itens.casar_objeto({"objeto": texto}, produto)["triagem"], "Requer revisão")
        self.assertEqual(radar_itens.casar_item({"descricao": texto}, produto)["triagem"], "Divergência técnica")
