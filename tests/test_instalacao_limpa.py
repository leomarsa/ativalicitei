import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import tempfile
import unittest
from unittest.mock import patch

import database


class TestInstalacaoLimpa(unittest.TestCase):
    def test_banco_novo_sem_dados_comerciais_e_sem_autorizacao_de_api(self):
        anterior = database._caminho
        database.fechar()
        try:
            with tempfile.TemporaryDirectory() as pasta:
                caminho = os.path.join(pasta, "novo.db")
                with patch("segredos.obter", return_value="CHAVE-FICTICIA") as segredo:
                    con = database.inicializar(caminho)
                    segredo.assert_not_called()
                for tabela in ("licitacoes", "itens", "fornecedores", "cotacoes",
                               "despesas", "analises", "uso_ia", "empresa",
                               "radar_licitacoes", "radar_itens", "radar_documentos"):
                    self.assertEqual(con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0], 0, tabela)
                self.assertNotEqual(database.obter_config("ia_nuvem_autorizada"), "1")
                self.assertEqual(con.execute("SELECT COUNT(*) FROM provedores_ia WHERE pago_autorizado = 1").fetchone()[0], 0)
                database.fechar()
                con = database.inicializar(caminho)
                self.assertEqual(con.execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], 0)
                database.fechar()
        finally:
            database.fechar()
            database._caminho = anterior


if __name__ == "__main__":
    unittest.main()
