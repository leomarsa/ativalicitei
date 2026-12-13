"""Testes do motor de viabilidade e da estratégia de lances."""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calculos_viabilidade as V  # noqa: E402

DESP_OK = {"frete": D("500"), "instalacao": D("300"), "garantia": D("0"), "financeiros": D("0")}


def item(**kw):
    d = dict(id=1, numero="01", descricao="Painel", unidade="un", quantidade=D("2"), teto_unit=D("17920.83"),
             fornecedor="Fornecedor 2", aquisicao_unit=D("9000"), qtd_cotacoes=2, menor_cotacao=D("9000"),
             maior_cotacao=D("10000"), despesas=dict(DESP_OK), impostos_pct=D("10"), margem_pct=D("20"),
             margem_minima_pct=D("8"))
    d.update(kw)
    return V.ItemEntrada(**d)


def prem(**kw):
    d = dict(contingencia_pct=D("5"), comissao_pct=None)
    d.update(kw)
    return V.Premissas(**d)


class TestItem(unittest.TestCase):
    def test_formulas(self):
        u = V.calcular_item(item(), prem())
        self.assertEqual(u.aquisicao_total, D("18000.00"))
        self.assertEqual(u.despesas_total, D("800.00"))
        self.assertEqual(u.contingencia, D("940.00"))           # 5 % de 18.800
        self.assertEqual(u.custo_completo_total, D("19740.00"))
        # ideal: 19740 / 0,70 / 2 = 14100,00
        self.assertEqual(u.ideal_unit, D("14100.00"))
        # intermediária (14 %): 19740 / 0,76 / 2 = 12986,842... -> 12986,85 (para cima)
        self.assertEqual(u.margem_intermediaria_pct, D("14.00"))
        self.assertEqual(u.intermediario_unit, D("12986.85"))
        # mínimo (8 %): 19740 / 0,82 / 2 = 12036,585... -> 12036,59
        self.assertEqual(u.minimo_unit, D("12036.59"))
        # equilíbrio: 19740 / 0,90 / 2 = 10966,666... -> 10966,67
        self.assertEqual(u.equilibrio_unit, D("10966.67"))
        self.assertEqual(u.inicial_unit, u.ideal_unit)
        self.assertEqual(u.inicial_total, D("28200.00"))
        self.assertEqual(u.lucro_total, D("28200.00") - D("19740.00") - D("2820.00"))
        self.assertEqual(u.margem_efetiva, D("20.00"))
        self.assertEqual(u.desconto_max, u.teto_total - D("24073.18"))
        self.assertEqual(u.cor, V.VERDE)
        self.assertEqual(u.classificacao, V.VIAVEL)

    def test_uma_cotacao_gera_ressalva(self):
        u = V.calcular_item(item(qtd_cotacoes=1), prem())
        self.assertEqual(u.cor, V.VERDE)
        self.assertEqual(u.classificacao, V.RESSALVAS)
    def test_arredondamento_para_cima_preserva_margem(self):
        u = V.calcular_item(item(), prem())
        self.assertGreaterEqual(u.margem_no_minimo, D("8.00"))
        self.assertGreaterEqual(u.equilibrio_total * D("0.9"), u.custo_completo_total - D("0.01"))

    def test_comissao_no_denominador(self):
        u = V.calcular_item(item(), prem(comissao_pct=D("2")))
        # 19740 / (1 - 0,10 - 0,02 - 0,20) / 2 = 14514,705... -> 14514,71
        self.assertEqual(u.ideal_unit, D("14514.71"))
        self.assertEqual(u.comissao_total, D("580.59"))
        self.assertEqual(u.margem_efetiva, D("20.00"))

    def test_teto_limita_lance_inicial(self):
        u = V.calcular_item(item(teto_unit=D("13000")), prem())
        self.assertTrue(u.inicial_limitado_teto)
        self.assertEqual(u.inicial_unit, D("13000.00"))
        self.assertEqual(u.cor, V.AMARELO)
        self.assertEqual(u.classificacao, V.RESSALVAS)
        self.assertLess(u.margem_efetiva, D("20"))
        self.assertEqual(u.margem_no_teto, u.margem_efetiva)

    def test_minimo_acima_do_teto(self):
        u = V.calcular_item(item(teto_unit=D("11500")), prem())
        self.assertEqual(u.cor, V.LARANJA)
        self.assertEqual(u.classificacao, V.NAO_RECOMENDADA)
        self.assertTrue(u.sem_desconto_aceitavel)
        self.assertLess(u.desconto_max, 0)
        self.assertTrue(any("não existe desconto" in r.texto for r in u.riscos))

    def test_prejuizo(self):
        u = V.calcular_item(item(teto_unit=D("10000")), prem())
        self.assertEqual(u.cor, V.VERMELHO)
        self.assertEqual(u.classificacao, V.NAO_RECOMENDADA)

    def test_despesa_essencial_em_branco(self):
        d = dict(DESP_OK)
        d.pop("frete")
        u = V.calcular_item(item(despesas=d), prem())
        self.assertEqual(u.classificacao, V.INCONCLUSIVA)
        self.assertEqual(u.cor, V.CINZA)
        self.assertIn("Frete e logística", u.despesas_ausentes)

    def test_brancos_nao_sao_zero(self):
        for kw in ({"impostos_pct": None}, {"margem_minima_pct": None}, {"aquisicao_unit": None},
                   {"teto_unit": None}):
            u = V.calcular_item(item(**kw), prem())
            self.assertEqual(u.classificacao, V.INCONCLUSIVA, kw)
        u = V.calcular_item(item(), prem(contingencia_pct=None))
        self.assertEqual(u.classificacao, V.INCONCLUSIVA)

    def test_zero_explicito_e_valido(self):
        u = V.calcular_item(item(impostos_pct=D("0")), prem(contingencia_pct=D("0")))
        self.assertNotEqual(u.classificacao, V.INCONCLUSIVA)
        self.assertEqual(u.equilibrio_total, u.custo_completo_total)

    def test_percentuais_invalidos(self):
        u = V.calcular_item(item(impostos_pct=D("50"), margem_pct=D("60")), prem())
        self.assertTrue(u.erros)
        self.assertEqual(u.classificacao, V.INCONCLUSIVA)
        u = V.calcular_item(item(margem_minima_pct=D("25")), prem())
        self.assertTrue(any("mínima" in e for e in u.erros))

    def test_cenarios(self):
        u = V.calcular_item(item(), prem(cenarios=(D("5"), D("10"), D("15"))))
        self.assertEqual([c.aumento_pct for c in u.cenarios], [D("5"), D("10"), D("15")])
        c10 = u.cenarios[1]
        self.assertEqual(c10.custo_completo, D("21714.00"))
        self.assertLess(c10.margem, u.margem_efetiva)
        self.assertGreater(c10.minimo_total, u.minimo_total)
        self.assertLess(c10.desconto_max, u.desconto_max)
        u2 = V.calcular_item(item(), prem(cenarios=(D("40"),)))
        self.assertEqual(u2.cenarios[0].cor, V.VERMELHO)  # custo +40 % gera prejuízo no lance inicial

    def test_lance_dinamico(self):
        u = V.calcular_item(item(), prem())
        r = V.analisar_lance(u, D("13000"))
        self.assertEqual(r.receita, D("26000.00"))
        self.assertEqual(r.impostos, D("2600.00"))
        self.assertEqual(r.lucro, D("3660.00"))
        self.assertEqual(r.margem, D("14.08"))
        self.assertEqual(r.cor, V.AMARELO)
        self.assertEqual(r.distancia_minimo_unit, D("13000") - D("12036.59"))
        self.assertEqual(V.analisar_lance(u, D("11500")).cor, V.LARANJA)
        self.assertEqual(V.analisar_lance(u, D("10000")).cor, V.VERMELHO)
        self.assertEqual(V.analisar_lance(u, D("20000")).cor, V.VERMELHO)  # acima do teto
        self.assertTrue(V.analisar_lance(u, D("0")).erros)


class TestMargens(unittest.TestCase):
    def test_tres_margens(self):
        u = V.calcular_item(item(), prem(contingencia_pct=D("0")))
        self.assertEqual([c.margem_pct for c in u.margens], [D("10"), D("20"), D("30")])
        m10, m20, m30 = u.margens
        # custo 18.800 / (1 - 0,10 - 0,10) / 2 = 11.750,00
        self.assertEqual(m10.preco_unit, D("11750.00"))
        # 18.800 / 0,70 / 2 = 13.428,5714... -> 13.428,58 (para cima)
        self.assertEqual(m20.preco_unit, D("13428.58"))
        # 18.800 / 0,60 / 2 = 15.666,666... -> 15.666,67
        self.assertEqual(m30.preco_unit, D("15666.67"))
        self.assertEqual(m30.preco_total, D("31333.34"))
        self.assertTrue(all(c.dentro_teto for c in u.margens))
        self.assertGreaterEqual(m20.lucro_total, D("18800") * 0)  # lucro positivo
        self.assertGreaterEqual(V.margem_de(m20.lucro_total, m20.preco_total), D("20.00"))
        self.assertEqual(m10.desconto_pct, V.arredondar((D("17920.83") - D("11750")) / D("17920.83") * 100))

    def test_margem_acima_do_teto(self):
        u = V.calcular_item(item(teto_unit=D("14000")), prem(contingencia_pct=D("0")))
        self.assertTrue(u.margens[1].dentro_teto)
        self.assertFalse(u.margens[2].dentro_teto)
        self.assertLess(u.margens[2].desconto_pct, 0)

    def test_comissao_entra_no_denominador(self):
        u = V.calcular_item(item(), prem(contingencia_pct=D("0"), comissao_pct=D("5")))
        self.assertEqual(u.margens[0].preco_unit, D("12533.34"))  # 18.800/0,75/2 = 12.533,333...

    def test_inconclusiva_sem_custo_essencial(self):
        d = dict(DESP_OK)
        d["garantia"] = None
        u = V.calcular_item(item(despesas=d), prem())
        self.assertTrue(all(c.erro == "inconclusiva" and c.preco_unit is None for c in u.margens))

    def test_margens_no_lote(self):
        a = V.analisar([item(id=1, numero="01", lote="A"), item(id=2, numero="02", lote="A")],
                       prem(criterio="lote", contingencia_pct=D("0")))
        lote = a.unidades[0]
        self.assertEqual(lote.margens[0].preco_total, D("47000.00"))
        self.assertEqual(a.consolidado.margens[0].preco_total, D("47000.00"))


class TestAgrupamento(unittest.TestCase):
    def entradas(self):
        return [item(id=1, numero="01", lote="1"),
                item(id=2, numero="02", lote="1", teto_unit=D("11500")),
                item(id=3, numero="03", lote="")]

    def test_por_item(self):
        a = V.analisar(self.entradas(), prem())
        self.assertEqual(len(a.unidades), 3)
        self.assertEqual(a.consolidado.nao_recomendados, ["Item 02"])
        self.assertEqual(a.consolidado.classificacao, V.RESSALVAS)

    def test_por_lote(self):
        a = V.analisar(self.entradas(), prem(criterio="lote"))
        rot = [u.rotulo for u in a.unidades]
        self.assertEqual(rot, ["Lote 1", "Item 03"])
        lote = a.unidades[0]
        self.assertEqual(lote.custo_completo_total, D("39480.00"))
        self.assertEqual(lote.minimo_total, a.itens[0].minimo_total + a.itens[1].minimo_total)

    def test_global_e_consolidado(self):
        a = V.analisar(self.entradas(), prem(criterio="global", valor_global=D("100000")))
        self.assertEqual(len(a.unidades), 1)
        g = a.unidades[0]
        self.assertEqual(g.teto_total, D("100000"))
        c = a.consolidado
        self.assertEqual(c.custo_total, D("59220.00"))
        self.assertEqual(c.margem_ponderada, V.margem_de(c.lucro_total, c.inicial_total))

    def test_inconclusiva_geral(self):
        e = self.entradas()
        e[2].aquisicao_unit = None
        a = V.analisar(e, prem())
        self.assertEqual(a.consolidado.classificacao, V.INCONCLUSIVA)
        self.assertEqual(a.consolidado.inconclusivos, ["Item 03"])

    def test_versao_muda_com_custos(self):
        e = self.entradas()
        v1 = V.analisar(e, prem()).versao_dados
        e[0].despesas["frete"] = D("600")
        self.assertNotEqual(v1, V.analisar(e, prem()).versao_dados)


if __name__ == "__main__":
    unittest.main()

