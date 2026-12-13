"""Validação da aplicação sem consultar credenciais ou serviços externos reais."""
import argparse
import os
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

def main(*, usar_pytest=False):
    with tempfile.TemporaryDirectory(prefix="ativalicitei-testes-") as pasta:
        os.environ["APPDATA"] = pasta
        os.environ["LOCALAPPDATA"] = pasta
        for chave in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                      "DASH_INTEGRACAO", "RADAR_INTEGRACAO", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
            os.environ.pop(chave, None)
        import database
        import segredos
        database.DB_DIR = str(Path(pasta) / "database")
        database.DB_PATH = str(Path(database.DB_DIR) / "testes.db")
        database._caminho = database.DB_PATH
        database.BACKUP_DIR = str(Path(pasta) / "backups")
        database.EXPORT_DIR = str(Path(pasta) / "exports")
        for k in segredos.VARIAVEIS.values():
            os.environ.pop(k, None)
        cofre = {}
        orig_connect = socket.socket.connect
        orig_connect_ex = socket.socket.connect_ex
        def local(addr):
            return isinstance(addr, tuple) and addr[0] in ("127.0.0.1", "::1", "localhost")
        def connect(sock, addr):
            if not local(addr):
                raise OSError("Rede externa bloqueada durante teste")
            return orig_connect(sock, addr)
        def connect_ex(sock, addr):
            if not local(addr):
                return 10051
            return orig_connect_ex(sock, addr)
        try:
            with mock.patch.object(segredos, "_cred_ler", lambda n: cofre.get(n)), \
                 mock.patch.object(segredos, "_cred_gravar", lambda n, v: cofre.__setitem__(n, v) or True), \
                 mock.patch.object(segredos, "_cred_apagar", lambda n: cofre.pop(n, None)), \
                 mock.patch.object(socket.socket, "connect", connect), \
                 mock.patch.object(socket.socket, "connect_ex", connect_ex):
                if usar_pytest:
                    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
                    try:
                        import pytest
                    except ModuleNotFoundError as exc:
                        if exc.name != "pytest":
                            raise
                        print("Instale as dependências de desenvolvimento com "
                              "python -m pip install -r requirements-dev.txt.", file=sys.stderr)
                        return 2
                    return int(pytest.main(["-p", "no:cacheprovider", "--capture=sys", "-ra", "tests"]))
                result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests"))
                return 0 if result.wasSuccessful() else 1
        finally:
            database.fechar()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pytest", action="store_true", help="executa a suíte isolada com Pytest")
    args = parser.parse_args()
    sys.exit(main(usar_pytest=args.pytest))
