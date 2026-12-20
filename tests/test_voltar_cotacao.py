"""Regressão do retorno contextual na página de itens da cotação (sem display)."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main


def widget(visivel):
    return Mock(winfo_ismapped=Mock(return_value=visivel))


class TestVoltarCotacao(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(
            area=widget(True), radar=None, dashboard=None, paineis={},
            pagina_mapa="lista", _origem_itens=None, lic_id=42,
            mostrar_lista_licitacoes=Mock(return_value=True),
            abrir_dashboard=Mock(), abrir_radar=Mock(),
            abrir_whatsapp=Mock(), abrir_automacoes=Mock(),
            abrir_agente=Mock(), abrir_historico=Mock(),
            _confirmar_descarte=Mock(return_value=True), _mostrar_mapa=Mock(),
            _mostrar_pagina=Mock(), carregar_licitacoes=Mock(),
            tv=Mock(), title=Mock(),
        )
        self.app._origem_cotacao = lambda: main.App._origem_cotacao(self.app)
        self.app.abrir_itens = lambda **kw: main.App.abrir_itens(self.app, **kw)
        self.licitacoes = Mock()
        self.licitacoes.obter.return_value = {"numero": "PE 12/2026"}
        p = patch.dict(main.__dict__, {"licitacoes": self.licitacoes})
        p.start()
        self.addCleanup(p.stop)

    def test_carteira_para_cotacao_e_voltar(self):
        self.assertTrue(main.App.abrir_licitacao(self.app, 42))
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.mostrar_lista_licitacoes.assert_called_once_with()

    def test_dashboard_e_origem_capturada_antes_da_troca(self):
        self.app.area.winfo_ismapped.return_value = False
        self.app.dashboard = widget(True)

        def mostrar_mapa():
            self.app.area.winfo_ismapped.return_value = True
            self.app.dashboard.winfo_ismapped.return_value = False

        self.app._mostrar_mapa.side_effect = mostrar_mapa
        self.assertTrue(main.App.abrir_licitacao(self.app, 42))
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.abrir_dashboard.assert_called_once_with()
        self.app.mostrar_lista_licitacoes.assert_not_called()

    def test_radar_preserva_modo_de_copia(self):
        self.app.area.winfo_ismapped.return_value = False
        self.app.radar = widget(True)
        self.app.radar.busca.banner.winfo_ismapped.return_value = True
        self.app._origem_itens = self.app._origem_cotacao()
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.abrir_radar.assert_called_once_with(copia=True)

    def test_retornar_do_item_nao_apaga_origem(self):
        self.app.pagina_mapa = "item"
        self.app._origem_itens = self.app.abrir_dashboard
        main.App._voltar_mapa(self.app)
        self.app._mostrar_pagina.assert_called_once_with("itens")
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.abrir_dashboard.assert_called_once_with()

    def test_cancelar_alteracoes_nao_muda_origem(self):
        self.app.pagina_mapa = "item"
        self.app._origem_itens = self.app.abrir_dashboard
        self.app._confirmar_descarte.return_value = False
        self.assertFalse(self.app.abrir_itens())
        self.app._mostrar_mapa.assert_not_called()
        self.assertIs(self.app._origem_itens, self.app.abrir_dashboard)

    def test_sem_origem_usa_carteira(self):
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.mostrar_lista_licitacoes.assert_called_once_with()

    def test_painel_anterior(self):
        self.app.area.winfo_ismapped.return_value = False
        self.app.paineis["automacoes"] = widget(True)
        self.app._origem_itens = self.app._origem_cotacao()
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.abrir_automacoes.assert_called_once_with()

    def test_reabertura_a_partir_da_carteira_substitui_origem(self):
        self.app._origem_itens = self.app.abrir_dashboard
        self.assertTrue(self.app.abrir_itens())
        self.app.pagina_mapa = "itens"
        main.App._voltar_mapa(self.app)
        self.app.mostrar_lista_licitacoes.assert_called_once_with()
        self.app.abrir_dashboard.assert_not_called()


if __name__ == "__main__":
    unittest.main()
