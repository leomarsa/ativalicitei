import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
"""Os testes nunca tocam o ambiente real: credenciais do Windows, variáveis de ambiente com chaves, banco,
backups, exportações e %APPDATA% ficam isolados (v3.4.1)."""

import ast
import os
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)

import database  # noqa: E402
import segredos  # noqa: E402


class TestIsolamento(unittest.TestCase):
    def test_todo_modulo_de_teste_importa_isolamento_primeiro(self):
        for nome in sorted(os.listdir(AQUI)):
            if not (nome.startswith("test_") and nome.endswith(".py")) and nome != "apoio_automacao.py":
                continue
            with open(os.path.join(AQUI, nome), encoding="utf-8") as f:
                arvore = ast.parse(f.read())
            imports = [n for n in arvore.body if isinstance(n, (ast.Import, ast.ImportFrom))]
            self.assertTrue(imports, nome)
            primeiro = imports[0]
            self.assertIsInstance(primeiro, ast.Import, nome)
            self.assertEqual(primeiro.names[0].name, "isolamento", nome)

    def test_gerenciador_de_credenciais_real_inacessivel(self):
        self.assertTrue(isolamento.ativo())
        self.assertTrue(segredos.modo_teste())
        with self.assertRaises(RuntimeError):
            segredos._advapi()                       # a API do Windows nunca é carregada nos testes
        if getattr(segredos._cred_ler, "__module__", "") != "segredos":
            return                                   # validar_isolado.py já trocou o cofre por um dicionário
        orig = segredos._windows
        segredos._windows = lambda: True             # mesmo "no Windows"…
        try:
            self.assertIsNone(segredos._cred_ler("anthropic"))           # …nada é lido
            self.assertFalse(segredos._cred_gravar("anthropic", "x"))    # …nada é gravado
            segredos._cred_apagar("anthropic")                           # …nada é apagado (sem erro)
            self.assertEqual(segredos.legado_obter("anthropic"), (None, ""))
        finally:
            segredos._windows = orig

    def test_variaveis_de_ambiente_com_chaves_removidas(self):
        for var in segredos.VARIAVEIS.values():
            self.assertNotIn(var, os.environ)

    def test_pastas_reais_nao_sao_usadas(self):
        temp = os.path.realpath(tempfile.gettempdir())
        for caminho in (os.environ["APPDATA"], database.DB_PATH, database.BACKUP_DIR, database.EXPORT_DIR,
                        segredos._pasta()):
            self.assertTrue(os.path.realpath(caminho).startswith(temp), caminho)
        self.assertNotEqual(os.path.dirname(database.DB_PATH), os.path.join(RAIZ, "database"))

    def test_importacao_nao_procura_backups_reais(self):
        import backup_manager
        temp = os.path.realpath(tempfile.gettempdir())
        for p in backup_manager.pastas_procura() + backup_manager.pastas_de_backup():
            self.assertTrue(os.path.realpath(p).startswith(temp), p)
        self.assertIn(database.BACKUP_DIR, backup_manager.pastas_procura())


if __name__ == "__main__":
    unittest.main()
