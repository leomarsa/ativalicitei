"""Dashboard — testes com as fontes reais (rede). Executar com DASH_INTEGRACAO=1."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard_api as A  # noqa: E402

ATIVO = os.environ.get("DASH_INTEGRACAO") == "1"


@unittest.skipUnless(ATIVO, "defina DASH_INTEGRACAO=1 para consultar as fontes reais")
class TestFontesReais(unittest.TestCase):
    def test_geocodificacao_cuiaba(self):
        g = A.geocodificar("Cuiabá", "MT")
        self.assertAlmostEqual(g["latitude"], -15.6, delta=0.2)
        self.assertEqual(g["fuso"], "America/Cuiaba")

    def test_clima_cuiaba(self):
        d = A.clima(*A.COORD_PADRAO, "America/Cuiaba")
        self.assertIsNotNone(d["temperatura"])
        self.assertTrue(-10 < d["temperatura"] < 50)
        self.assertIn(d["icone"], {"sol", "parcial", "nuvem", "nevoa", "garoa", "chuva", "neve", "tempestade"})

    def test_ptax(self):
        d = A.cambio_ptax()
        self.assertTrue(3 < d["valor"] < 10)
        self.assertGreaterEqual(len(d["historico"]), 5)

    def test_awesomeapi_ou_limite(self):
        try:
            d = A.cambio_awesome()
        except A.ErroFonte as exc:
            if exc.status == 429:
                self.skipTest("AwesomeAPI: limite gratuito atingido para este IP (HTTP 429)")
            raise
        self.assertTrue(3 < d["valor"] < 10)

    def test_cambio_com_alternativa(self):
        d = A.cambio("awesomeapi")
        self.assertIn(d["tipo"], ("mercado", "ptax"))
        self.assertTrue(3 < d["valor"] < 10)
