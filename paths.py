"""Paths shared by the source application and the Windows bundle."""

import os
import sys
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def application_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return PROJECT_DIR


def data_atualizacao_instalada():
    """Data registrada pelo Setup no computador onde ele foi executado."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        registro = application_dir() / "atualizado_em.txt"
        return datetime.fromisoformat(registro.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def resource_path(rel_path: str) -> Path:
    base = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else PROJECT_DIR
    return base / rel_path


def get_data_dir(*, criar: bool = True) -> Path:
    teste = os.environ.get("ATIVALICITEI_DADOS_TESTE")
    if teste and not getattr(sys, "frozen", False):     # testes automáticos: nunca a pasta de dados real
        pasta = Path(teste)
        if criar:
            pasta.mkdir(parents=True, exist_ok=True)
        return pasta
    base = PROJECT_DIR
    if getattr(sys, "frozen", False):
        local = os.environ.get("LOCALAPPDATA")
        base = (Path(local) if local else Path.home() / "AppData" / "Local") / "AtivaLICITEI"
    pasta = base / "data"
    if criar:
        pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def get_db_path(*, criar: bool = True) -> Path:
    return get_data_dir(criar=criar) / "database.sqlite3"


def get_backup_dir(*, criar: bool = True) -> Path:
    pasta = get_data_dir(criar=criar) / "backups"
    if criar:
        pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def legacy_db_path() -> Path:
    if not getattr(sys, "frozen", False):
        return PROJECT_DIR / "database" / "ativalicitei.db"
    return (get_data_dir(criar=False).parent.parent / "Programs" / "AtivaLICITEI"
            / "database" / "ativalicitei.db")


def registrar_mutex_instalador():
    """Mantém o mutex aberto até o processo encerrar, inclusive no Worker."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    criar = ctypes.WinDLL("kernel32", use_last_error=True).CreateMutexW
    criar.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    criar.restype = wintypes.HANDLE
    if not criar(None, False, "AtivaLICITEI.App"):
        raise ctypes.WinError(ctypes.get_last_error())
