import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from decimal import Decimal

import mapa_cotacao as M
import portfolio_fiscal as F


class TestPortfolioFiscal(unittest.TestCase):
    def ficha(self, **ajustes):
        entradas = dict(fiscal_ativo=True, frete_entrada="500", ipi_entrada="0",
                        icms_entrada="0", outros_entrada="0", outros_pct_saida="0",
                        despesa_fixa_saida="0", margem_alvo="15")
        entradas.update(ajustes)
        return dict(F.normalizar(entradas), compra="13410", imposto="7.30")

    def test_custo_e_preco_minimo_com_margem_na_receita(self):
        r = F.calcular(self.ficha())
        self.assertEqual(r["custo"], Decimal("13910"))
        self.assertEqual(r["equilibrio"], Decimal("15005.40"))
        self.assertEqual(r["minimo"], Decimal("17902.19"))

    def test_pp_deducoes_e_encargos_efetivos_sem_dupla_contagem(self):
        r = F.calcular(self.ficha(ipi_entrada="50", icms_entrada="200", ipi_pct="10",
                                 aliquota_interestadual="7", exclusao_icms="2,5", exclusao_pis_cofins="0,5"))
        self.assertEqual(r["custo"], Decimal("14160"))
        self.assertEqual(r["das_liquido"], Decimal("4.30"))

    def test_entrada_pendente_impede_copiar_custo_bruto(self):
        ficha = dict(self.ficha(icms_entrada=""), tipo="Produto", unidade="un")
        self.assertIsNone(F.calcular(ficha)["custo"])
        with self.assertRaises(ValueError):
            M.ficha_portfolio({"unidade": "un"}, ficha, copiar_preco=True)

    def test_mapa_copia_custo_completo_quando_confirmado(self):
        ficha = dict(self.ficha(icms_entrada="75"), tipo="Produto", unidade="un")
        refer = M.ficha_portfolio({"unidade": "unidade"}, ficha, copiar_preco=True)
        self.assertEqual(refer["custo_final"], "13985")
        self.assertEqual(refer["compra"], "13410")

    def test_rejeita_deducao_maior_que_das_ou_margem_inviavel(self):
        for ajustes in ({"exclusao_icms": "8"}, {"margem_alvo": "94"}):
            with self.subTest(ajustes=ajustes), self.assertRaises(ValueError):
                F.calcular(self.ficha(**ajustes))

    def test_rateio_de_frete_total_e_campos_exclusivos(self):
        fiscal = self.ficha(frete_entrada="", frete_total_entrada="100", qtd_frete_entrada="3")
        resultado = F.calcular(fiscal)
        self.assertEqual(resultado["frete_unitario"], Decimal("33.34"))
        self.assertEqual(resultado["custo"], Decimal("13443.34"))
        self.assertIsNone(F.calcular(dict(fiscal, qtd_frete_entrada=""))["custo"])
        with self.assertRaises(ValueError):
            F.calcular(dict(fiscal, frete_entrada="25"))
        with self.assertRaises(ValueError):
            F.calcular(dict(fiscal, qtd_frete_entrada="0"))
