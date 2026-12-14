"""Navegação em páginas - Dados da tela "Licitações" do Mapa de cotação (banco temporário). Exige tkinter,
porque cotacoes/licitacoes importam a interface."""

import os
import sys
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import tkinter  # noqa: F401
    TEM_TK = True
except ImportError:  # VM de validação sem tkinter
    TEM_TK = False


@unittest.skipUnless(TEM_TK, "tkinter indisponível")
class TestMapaLista(BaseBanco):
    def setUp(self):
        super().setUp()
        import cotacoes
        import licitacoes
        hoje = date.today()
        self.a = licitacoes.salvar({"numero": "PE 1/2026", "orgao": "Prefeitura de Cuiabá", "objeto": "Lousas",
                                    "municipio": "Cuiabá", "status": "Em cotação",
                                    "data_abertura": (hoje + timedelta(days=3)).isoformat()})
        self.b = licitacoes.salvar({"numero": "PE 2/2026", "orgao": "Tribunal", "objeto": "Totens",
                                    "status": "Perdida", "data_abertura": (hoje - timedelta(days=5)).isoformat()})
        self.i1 = cotacoes.salvar_item(self.a, {"numero_item": "1", "descricao": "LOUSA", "quantidade": D("10"),
                                                "valor_max_unit": D("100")})
        self.i2 = cotacoes.salvar_item(self.a, {"numero_item": "2", "descricao": "SUPORTE", "quantidade": D("2"),
                                                "valor_max_unit": D("50")})
        cotacoes.salvar_item(self.b, {"numero_item": "1", "descricao": "TOTEM", "quantidade": D("1"),
                                      "valor_max_unit": D("900")})
        it = cotacoes.obter_item(self.i1)
        cots = [dict(c) for c in it["cotacoes"]]
        cots[0].update(fornecedor_nome="Alfa", preco_unit=D("60"))
        cotacoes.salvar_detalhes(self.i1, cots, None, it["custos"], it["preco"])

    def test_filtros_busca_e_resumo(self):
        import mapa_lista as ML
        andamento = ML.listar()
        self.assertEqual([x.id for x in andamento], [self.a])          # Perdida fica fora de "Em andamento"
        todas = ML.listar(status=ML.FILTRO_TODAS)
        self.assertEqual({x.id for x in todas}, {self.a, self.b})
        self.assertEqual([x.id for x in ML.listar(status="Perdida")], [self.b])
        self.assertEqual([x.id for x in ML.listar("cuiab", ML.FILTRO_TODAS)], [self.a])
        self.assertEqual([x.id for x in ML.listar(ids=[self.b])], [self.b])   # atalho do Dashboard ignora status
        x = andamento[0]
        self.assertEqual((x.total_itens, x.itens_cotados), (2, 1))
        self.assertEqual(x.valor_edital, D("1100.00"))
        self.assertAlmostEqual(x.progresso, 0.5)
        self.assertEqual(x.dias_para_abertura(), 3)
        self.assertFalse(x.encerrada)
        t = ML.totais(todas)
        self.assertEqual((t["licitacoes"], t["itens"], t["cotados"], t["abertas_7d"]), (2, 3, 1, 1))

    def test_textos_da_grade(self):
        import mapa_lista as ML
        import mapa_lista_ui as UI
        self.assertEqual(UI.barra_progresso(2, 2), "■■■■■  2/2")
        self.assertEqual(UI.barra_progresso(0, 0), "—")
        linha = ML.listar()[0]
        self.assertTrue(UI.texto_abertura(linha).endswith("· 3 dias"))
        perdida = ML.listar(status="Perdida")[0]
        self.assertNotIn("·", UI.texto_abertura(perdida))


if __name__ == "__main__":
    unittest.main()
