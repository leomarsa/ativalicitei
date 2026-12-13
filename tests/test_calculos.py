"""Testes do módulo de cálculos. Executar:  python -m unittest discover -s tests"""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from calculos import (EntradaItem, ErroValor, calcular_item, fmt_moeda, fmt_pct, fmt_qtd,  # noqa: E402
                      parse_decimal, resumir_licitacao, simular_lance)


class TestConversao(unittest.TestCase):
    def test_parse_formatos(self):
        self.assertEqual(parse_decimal("17.920,83"), D("17920.83"))
        self.assertEqual(parse_decimal("R$ 1.234.567,89"), D("1234567.89"))
        self.assertEqual(parse_decimal("17920.83"), D("17920.83"))
        self.assertEqual(parse_decimal("17.920"), D("17920"))
        self.assertEqual(parse_decimal("1,234.56"), D("1234.56"))
        self.assertEqual(parse_decimal("15%"), D("15"))
        self.assertEqual(parse_decimal("0"), D("0"))
        self.assertEqual(parse_decimal(2.5), D("2.5"))

    def test_vazio_e_none(self):
        self.assertIsNone(parse_decimal(""))
        self.assertIsNone(parse_decimal("   "))
        self.assertIsNone(parse_decimal(None))

    def test_invalido(self):
        for txt in ("abc", "1,2,3", "12a", "--5"):
            with self.assertRaises(ErroValor):
                parse_decimal(txt)

    def test_formatacao(self):
        self.assertEqual(fmt_moeda(D("706080.18")), "R$ 706.080,18")
        self.assertEqual(fmt_moeda(D("0.005")), "R$ 0,01")
        self.assertEqual(fmt_moeda(None), "—")
        self.assertEqual(fmt_pct(D("12.5")), "12,50 %")
        self.assertEqual(fmt_qtd(D("12")), "12")
        self.assertEqual(fmt_qtd(D("2.50")), "2,5")


def item_base(**kw):
    dados = dict(quantidade=D("2"), teto_unitario=D("17920.83"),
                 precos=(D("10000"), D("9000"), None),
                 despesas={"frete": D("500"), "instalacao": D("300")},
                 impostos_pct=D("10"), margem_pct=D("20"), margem_minima_pct=D("8"))
    dados.update(kw)
    return EntradaItem(**dados)


class TestItem(unittest.TestCase):
    def test_fluxo_completo(self):
        r = calcular_item(item_base())
        self.assertEqual(r.teto_total, D("35841.66"))
        self.assertEqual(r.menor_preco, D("9000"))
        self.assertEqual(r.idx_menor, 1)
        self.assertEqual(r.idx_usado, 1)
        self.assertEqual(r.compra_total, D("18000.00"))
        self.assertEqual(r.despesas, D("800"))
        self.assertEqual(r.custo_total, D("18800.00"))
        self.assertEqual(r.custo_unit, D("9400.00"))
        # 18800 / (1 - 0,10 - 0,20) = 26857,142857...
        self.assertEqual(r.sugerido_total, D("26857.14"))
        self.assertEqual(r.sugerido_unit, D("13428.57"))
        # 18800 / (1 - 0,10 - 0,08) = 22926,829...
        self.assertEqual(r.minimo_total, D("22926.83"))
        self.assertEqual(r.minimo_unit, D("11463.42"))
        # 18800 / 0,90 = 20888,888...
        self.assertEqual(r.equilibrio_total, D("20888.89"))
        self.assertEqual(r.impostos_valor, D("2685.71"))
        self.assertEqual(r.lucro, D("26857.14") - D("18800.00") - D("2685.71"))
        self.assertEqual(r.margem_efetiva, D("20.00"))  # margem sobre a receita, não markup
        self.assertFalse(r.acima_teto)
        self.assertEqual(r.diferenca_teto_unit, D("17920.83") - D("13428.57"))
        self.assertEqual(r.situacao, "OK")

    def test_lucro_no_equilibrio_e_zero(self):
        r = calcular_item(item_base(margem_pct=D("0")))
        self.assertEqual(r.sugerido_total, r.equilibrio_total)
        self.assertLessEqual(abs(r.lucro), D("0.01"))

    def test_selecao_manual(self):
        r = calcular_item(item_base(selecionado=0))
        self.assertEqual(r.idx_usado, 0)
        self.assertEqual(r.compra_total, D("20000.00"))
        self.assertIn("O fornecedor escolhido não é o de menor preço.", r.avisos)

    def test_selecionado_sem_preco(self):
        r = calcular_item(item_base(selecionado=2))
        self.assertTrue(any("não tem preço" in e for e in r.erros))
        self.assertIsNone(r.custo_total)

    def test_branco_nao_e_zero(self):
        r = calcular_item(item_base(precos=(None, D("9000"), None)))
        self.assertEqual(r.menor_preco, D("9000"))
        r = calcular_item(item_base(precos=(D("0"), D("9000"), None)))
        self.assertEqual(r.menor_preco, D("0"))
        self.assertEqual(r.idx_menor, 0)

    def test_sem_cotacao(self):
        r = calcular_item(item_base(precos=(None, None, None)))
        self.assertIsNone(r.custo_total)
        self.assertEqual(r.situacao, "Cotação pendente")

    def test_sem_impostos_nao_assume_zero(self):
        r = calcular_item(item_base(impostos_pct=None))
        self.assertIsNotNone(r.custo_total)
        self.assertIsNone(r.sugerido_total)
        self.assertIsNone(r.equilibrio_total)
        self.assertEqual(r.situacao, "Precificação pendente")

    def test_impostos_zero_e_valido(self):
        r = calcular_item(item_base(impostos_pct=D("0")))
        self.assertEqual(r.equilibrio_total, r.custo_total)

    def test_denominador_invalido(self):
        r = calcular_item(item_base(impostos_pct=D("40"), margem_pct=D("60")))
        self.assertTrue(any("menos de 100" in e for e in r.erros))
        self.assertIsNone(r.sugerido_total)
        r = calcular_item(item_base(impostos_pct=D("100")))
        self.assertTrue(any("menor que 100" in e for e in r.erros))

    def test_quantidade_invalida(self):
        for q in (None, D("0"), D("-1")):
            r = calcular_item(item_base(quantidade=q))
            self.assertTrue(r.erros)
            self.assertIsNone(r.custo_total)

    def test_negativos(self):
        r = calcular_item(item_base(precos=(D("-1"), None, None)))
        self.assertTrue(r.erros)
        r = calcular_item(item_base(despesas={"frete": D("-10")}))
        self.assertTrue(r.erros)
        r = calcular_item(item_base(margem_pct=D("-5")))
        self.assertTrue(r.erros)

    def test_alerta_teto(self):
        r = calcular_item(item_base(teto_unitario=D("12000")))
        self.assertTrue(r.acima_teto)
        self.assertFalse(r.minimo_acima_teto)
        self.assertEqual(r.situacao, "Acima do teto")
        self.assertTrue(r.avisos[0].startswith("ATENÇÃO"))
        r = calcular_item(item_base(teto_unitario=D("11000")))
        self.assertTrue(r.minimo_acima_teto)
        self.assertEqual(r.situacao, "Inviável (mín. > teto)")

    def test_preco_manual(self):
        r = calcular_item(item_base(preco_manual_unit=D("12000")))
        self.assertTrue(r.preco_manual)
        self.assertEqual(r.venda_total, D("24000.00"))
        self.assertEqual(r.impostos_valor, D("2400.00"))
        self.assertEqual(r.lucro, D("2800.00"))
        self.assertEqual(r.margem_efetiva, D("11.67"))
        self.assertEqual(r.sugerido_unit, D("13428.57"))  # sugerido continua visível

    def test_preco_manual_prejuizo(self):
        r = calcular_item(item_base(preco_manual_unit=D("9000")))
        self.assertLess(r.lucro, 0)
        self.assertEqual(r.situacao, "Prejuízo")

    def test_aquisicao_manual(self):
        r = calcular_item(item_base(aquisicao_manual_unit=D("8000")))
        self.assertTrue(r.aquisicao_manual)
        self.assertEqual(r.compra_total, D("16000.00"))

    def test_despesas_ausentes(self):
        r = calcular_item(item_base(despesas={}))
        self.assertFalse(r.despesas_informadas)
        self.assertEqual(r.custo_total, D("18000.00"))
        r = calcular_item(item_base(despesas={"frete": D("0")}))
        self.assertTrue(r.despesas_informadas)


class TestLance(unittest.TestCase):
    def args(self, lance):
        return dict(lance_unit=D(lance), quantidade=D("2"), custo_total=D("18800"),
                    impostos_pct=D("10"), margem_pct=D("20"), margem_minima_pct=D("8"),
                    teto_unit=D("17920.83"))

    def test_niveis(self):
        self.assertEqual(simular_lance(**self.args("14000")).nivel, "verde")
        self.assertEqual(simular_lance(**self.args("12000")).nivel, "amarelo")
        self.assertEqual(simular_lance(**self.args("11000")).nivel, "laranja")
        self.assertEqual(simular_lance(**self.args("10000")).nivel, "vermelho")

    def test_valores(self):
        r = simular_lance(**self.args("12000"))
        self.assertEqual(r.total, D("24000.00"))
        self.assertEqual(r.impostos, D("2400.00"))
        self.assertEqual(r.lucro, D("2800.00"))
        self.assertEqual(r.margem, D("11.67"))
        self.assertEqual(r.desconto_teto_pct, D("33.04"))

    def test_lance_invalido(self):
        self.assertTrue(simular_lance(**{**self.args("1"), "lance_unit": None}).erros)
        self.assertTrue(simular_lance(**{**self.args("1"), "lance_unit": D("0")}).erros)
        self.assertTrue(simular_lance(**{**self.args("1"), "impostos_pct": None}).erros)


class TestResumo(unittest.TestCase):
    def test_modelo(self):
        tetos = [("01", "2", "17920.83"), ("02", "4", "30914.62"),
                 ("03", "2", "132625.00"), ("04", "12", "23444.17")]
        res = [(n, calcular_item(EntradaItem(quantidade=D(q), teto_unitario=D(t)))) for n, q, t in tetos]
        s = resumir_licitacao(res)
        self.assertEqual(s.soma_tetos, D("706080.18"))
        self.assertEqual(s.valor_edital, D("706080.18"))
        self.assertEqual(s.itens_cotados, 0)

    def test_totais(self):
        res = [("01", calcular_item(item_base())), ("02", calcular_item(item_base(preco_manual_unit=D("9000"))))]
        s = resumir_licitacao(res, D("100000"))
        self.assertEqual(s.valor_edital, D("100000"))
        self.assertEqual(s.custo_total, D("37600.00"))
        self.assertEqual(s.itens_prejuizo, ["02"])


if __name__ == "__main__":
    unittest.main()

