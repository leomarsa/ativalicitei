import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database
import paths
import worker_controle


class TestAtualizacaoWindows(unittest.TestCase):
    def test_recursos_dados_e_worker_empacotados(self):
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            exe = base / "Program Files" / "AtivaLICITEI.exe"
            with (patch.object(paths.sys, "frozen", True, create=True),
                  patch.object(paths.sys, "_MEIPASS", str(base / "recursos"), create=True),
                  patch.object(paths.sys, "executable", str(exe)),
                  patch.dict(paths.os.environ, LOCALAPPDATA=str(base / "perfil"))):
                dados = base / "perfil" / "AtivaLICITEI" / "data"
                self.assertEqual(paths.resource_path("assets/icone.ico"), base / "recursos" / "assets" / "icone.ico")
                self.assertEqual(paths.get_db_path(), dados / "database.sqlite3")
                self.assertTrue(dados.is_dir())
                self.assertEqual(paths.get_backup_dir(), dados / "backups")
                self.assertEqual(worker_controle.comando(), [str(exe), "--worker"])

    def test_falha_na_migracao_reverte_ddl_e_preserva_backup(self):
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            arq = base / "database.sqlite3"
            with sqlite3.connect(arq) as con:
                con.executescript("CREATE TABLE original (valor TEXT); INSERT INTO original VALUES ('preservado');"
                                  "PRAGMA user_version = 1;")
            con.close()
            migrations = {2: "CREATE TABLE nova (id INTEGER);\nINSERT INTO inexistente VALUES (1);"}
            with (patch.object(database, "MIGRACOES", migrations),
                  patch.object(database, "VERSAO_ATUAL", 2),
                  patch.object(database, "_caminho", str(arq)),
                  patch.object(database, "BACKUP_DIR", str(base / "backups"))):
                with self.assertRaises(sqlite3.DatabaseError):
                    database.inicializar()
            backup, = (base / "backups").glob("backup_*.sqlite3")
            for caminho in (arq, backup):
                with sqlite3.connect(caminho) as con:
                    self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)
                    self.assertEqual(con.execute("SELECT valor FROM original").fetchone()[0], "preservado")
                    self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name='nova'").fetchone())
                con.close()

    def test_retencao_limita_apenas_backups_automaticos(self):
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            origem = base / "database.sqlite3"
            with sqlite3.connect(origem) as con:
                con.execute("CREATE TABLE original (valor TEXT)")
            con.close()
            backups = base / "backups"
            backups.mkdir()
            manual = backups / "manual.db"
            manual.touch()
            for dia in range(1, 12):
                (backups / f"backup_200001{dia:02d}_000000.sqlite3").touch()
            with patch.object(database, "BACKUP_DIR", str(backups)):
                novo = database._backup_antes_migracao(origem)
            self.assertTrue(novo.is_file())
            self.assertTrue(manual.is_file())
            self.assertEqual(len(list(backups.glob("backup_*.sqlite3"))), 10)
