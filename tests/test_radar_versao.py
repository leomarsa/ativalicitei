import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import unittest
from unittest.mock import patch

import httpx

from radar_versao import API, consultar_release


class TestRadarVersao(unittest.TestCase):
    def test_compara_versoes_numericamente(self):
        for tag, esperado in (("v3.10.0", "3.10.0"), ("v3.3.1", None), ("3.2", None)):
            with self.subTest(tag=tag), patch("httpx.get") as get:
                get.return_value = self.resposta(200, {"tag_name": tag})
                self.assertEqual(consultar_release("3.3.1"), esperado)
                self.assertEqual(get.call_args.args, (API,))

    def test_ignora_previa_rascunho_e_ausencia_de_release(self):
        for resposta in (self.resposta(404, {}), self.resposta(200, {"tag_name": "v4.0.0", "draft": True}),
                         self.resposta(200, {"tag_name": "v4.0.0", "prerelease": True})):
            with patch("httpx.get", return_value=resposta):
                self.assertIsNone(consultar_release("3.3.1"))

    def test_distingue_falha_de_consulta_de_ausencia_de_atualizacao(self):
        with patch("httpx.get", return_value=self.resposta(429, {})):
            with self.assertRaises(httpx.HTTPStatusError):
                consultar_release("3.3.1")
        with patch("httpx.get", return_value=self.resposta(200, {"tag_name": "v4.0.0-rc1"})):
            with self.assertRaises(ValueError):
                consultar_release("3.3.1")

    @staticmethod
    def resposta(status, payload):
        return httpx.Response(status, request=httpx.Request("GET", API), json=payload)
