import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import radar
import radar_api


class TestRadarCheckboxPortfolio(unittest.TestCase):
    def test_buscar_com_checkbox_encaminha_filtros_para_portfolio(self):
        tela = SimpleNamespace(tarefa=None, v_portfolio=Mock(), buscar_portfolio=Mock())
        tela.v_portfolio.get.return_value = True
        filtros = radar_api.Filtros(uf="MT", codigo_ibge="5103403", modalidade=6)
        radar.TelaBusca.buscar(tela, filtros)
        tela.buscar_portfolio.assert_called_once_with(filtros, forcar=False)

    def test_portfolio_usa_todo_catalogo_ativo_e_preserva_filtros_oficiais(self):
        tela = SimpleNamespace(buscar_itens=Mock())
        filtros = radar_api.Filtros(uf="MT", modalidade=6, situacao="abertas", palavra="termo manual")
        catalogo = [
            {"nome": "Tela interativa", "modelo": "T1", "termos": "lousa digital", "tipo": "Produto",
             "categoria_id": 1, "fornecedor_id": 2, "fornecedor_uf": "SP", "fornecedor_municipio": "São Paulo",
             "unidade": "un", "compra": "10", "venda": "20"},
            {"nome": "Locação de som", "modelo": "", "termos": "sonorização", "tipo": "Serviço"},
        ]
        with patch("portfolio.itens", return_value=catalogo) as itens:
            radar.TelaBusca.buscar_portfolio(tela, filtros, forcar=True)
        itens.assert_called_once_with(ativos=True)
        args, kwargs = tela.buscar_itens.call_args
        self.assertEqual(args, (radar_api.Filtros(uf="MT", modalidade=6, situacao="abertas"), "itens"))
        self.assertTrue(kwargs["forcar"])
        self.assertEqual([p["incluir"] for p in kwargs["produtos_portfolio"]], ["lousa digital", "sonorização"])

    def test_portfolio_vazio_avisa_e_nao_consulta(self):
        tela = SimpleNamespace(buscar_itens=Mock())
        with patch("portfolio.itens", return_value=[]), patch("radar.E.info") as aviso:
            radar.TelaBusca.buscar_portfolio(tela, radar_api.Filtros())
        aviso.assert_called_once()
        tela.buscar_itens.assert_not_called()

    def test_portfolio_ignora_produtos_incompletos_e_preserva_servicos(self):
        import portfolio

        base = {"nome": "Tela", "modelo": "T1", "termos": "tela interativa", "tipo": "Produto",
                "categoria_id": 1, "fornecedor_id": 2, "fornecedor_uf": "SP", "fornecedor_municipio": "São Paulo",
                "unidade": "un", "compra": "100", "venda": "180"}
        legado = dict(base, nome="Histórico", compra=None, preco_historico="99")
        falta_fiscal = dict(base, nome="Frete pendente", fiscal_ativo=True)
        sem_venda = dict(base, nome="Sem venda", venda=None)
        sem_uf = dict(base, nome="Sem UF", fornecedor_uf="")
        servico = {"nome": "Sonorização", "modelo": "", "termos": "sonorização", "tipo": "Serviço"}
        with patch("portfolio.itens", return_value=[base, legado, falta_fiscal, sem_venda, sem_uf, servico]):
            produtos = portfolio.produtos_e_servicos_radar()
        self.assertEqual([p["nome"] for p in produtos], ["Tela · T1", "Sonorização"])
