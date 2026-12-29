import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from decimal import Decimal

import mapa_cotacao as mapa


class MapaPortfolioTest(unittest.TestCase):
    def test_copia_apenas_com_unidades_equivalentes(self):
        oferta = {"id": 1, "tipo": "Serviço", "nome": "Locação", "unidade": "mensalidade",
                  "compra": "2800", "escopo": "Motorista incluído"}
        ficha = mapa.ficha_portfolio({"natureza": "Serviço", "unidade": "mês"}, oferta, True)
        oferta["escopo"] = "Nova condição"
        self.assertTrue(ficha["custo_copiado"])
        self.assertEqual(Decimal(ficha["compra"]), Decimal("2800"))
        self.assertEqual(ficha["escopo"], "Motorista incluído")
        with self.assertRaises(ValueError):
            mapa.ficha_portfolio({"natureza": "Serviço", "unidade": "km"}, oferta, True)

    def test_oferta_sem_custo_e_natureza_diferente(self):
        oferta = {"tipo": "Produto", "nome": "Tela", "unidade": "un"}
        self.assertFalse(mapa.ficha_portfolio({"unidade": "un"}, oferta)["custo_copiado"])
        with self.assertRaises(ValueError):
            mapa.ficha_portfolio({"unidade": "un"}, oferta, True)
        with self.assertRaises(ValueError):
            mapa.ficha_portfolio({"natureza": "Serviço", "unidade": "un"}, oferta)
