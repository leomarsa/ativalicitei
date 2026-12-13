"""Isolamento dos testes automáticos em relação ao ambiente REAL do computador (v3.4.1).

Importado no topo de TODOS os módulos de teste (há um teste que confere isso). Antes de qualquer módulo do
AtivaLICITEI ser usado, este módulo:

* liga ATIVALICITEI_TESTES=1: o Gerenciador de Credenciais do Windows nunca é lido, gravado nem apagado
  (segredos.modo_teste);
* remove as variáveis de ambiente com chaves de API (OPENAI_API_KEY, ANTHROPIC_API_KEY…) só neste processo;
* aponta APPDATA/LOCALAPPDATA para uma pasta temporária (chave mestra, arquivos .key e configurações locais);
* aponta o banco, os backups, as exportações e os logs do Worker para a pasta temporária;
* desliga o monitor de conectividade real (nenhuma requisição de rede automática), o registro do Windows
  (inicialização automática do Worker) e o navegador.

Assim os testes nunca leem nem alteram as credenciais, o banco ou os arquivos reais do usuário."""

import atexit
import os
import shutil
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
for _p in (RAIZ, AQUI):
    if _p not in sys.path:
        sys.path.insert(0, _p)

PASTA = tempfile.mkdtemp(prefix="ativalicitei_testes_")
atexit.register(shutil.rmtree, PASTA, True)

os.environ["ATIVALICITEI_TESTES"] = "1"
os.environ["ATIVALICITEI_SEM_MONITOR"] = "1"
os.environ["APPDATA"] = os.path.join(PASTA, "appdata")
os.environ["LOCALAPPDATA"] = os.path.join(PASTA, "localappdata")
for _d in (os.environ["APPDATA"], os.environ["LOCALAPPDATA"]):
    os.makedirs(_d, exist_ok=True)

import segredos  # noqa: E402

VARIAVEIS_REMOVIDAS = sorted(set(segredos.VARIAVEIS.values()))
for _v in VARIAVEIS_REMOVIDAS:
    os.environ.pop(_v, None)

import database  # noqa: E402

database.DB_DIR = os.path.join(PASTA, "database")
database.DB_PATH = os.path.join(database.DB_DIR, "ativalicitei.db")
database._caminho = database.DB_PATH
database.BACKUP_DIR = os.path.join(PASTA, "backups")
database.EXPORT_DIR = os.path.join(PASTA, "exports")
os.makedirs(database.DB_DIR, exist_ok=True)

try:
    import worker  # noqa: E402
    worker.LOG_DIR = os.path.join(PASTA, "logs")
    worker.configurar_log.__defaults__ = (worker.LOG_DIR,)
except Exception:  # noqa: BLE001 - dependências opcionais (apscheduler/requests) podem faltar
    pass


def _sem_registro():
    raise OSError("Registro do Windows indisponível durante os testes.")


try:
    import worker_controle  # noqa: E402
    worker_controle._winreg = _sem_registro      # nunca grava a inicialização automática (HKCU\...\Run) real
except Exception:  # noqa: BLE001
    pass

import webbrowser  # noqa: E402

webbrowser.open = lambda *a, **k: True           # nenhum navegador é aberto de verdade

try:
    import conectividade  # noqa: E402
    conectividade.AUTOINICIAR = False
except Exception:  # noqa: BLE001
    pass


def ativo() -> bool:
    return os.environ.get("ATIVALICITEI_TESTES") == "1" and segredos.modo_teste()
