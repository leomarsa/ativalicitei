"""
worker_controle.py - Controle do AtivaLICITEI Worker a partir da interface (sem tkinter).

  * situacao(): em execução / parado / sem resposta (pelo batimento gravado no banco);
  * iniciar(): abre `pythonw worker.py` como processo separado, sem janela, independente da interface;
  * parar(): pedido de parada pelo banco (o Worker encerra ao concluir a tarefa em andamento);
  * inicialização com o Windows: valor em HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
    (somente do usuário atual; não exige administrador; removível pela própria tela).
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime

import automacao_dados as A

from paths import application_dir

BASE_DIR = str(application_dir())
SCRIPT = os.path.join(BASE_DIR, "worker.py")
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_RUN = "AtivaLICITEI Worker"


def interpretador_sem_janela() -> str:
    exe = sys.executable or "python"
    if sys.platform.startswith("win"):
        pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(pw):
            return pw
        venv = os.path.join(BASE_DIR, ".venv", "Scripts", "pythonw.exe")
        if os.path.exists(venv):
            return venv
    return exe


def comando() -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker"]
    return [interpretador_sem_janela(), SCRIPT]


def situacao(agora: datetime = None) -> dict:
    e = A.estado_worker()
    ativo = A.worker_ativo(agora)
    if ativo:
        texto, codigo = "Em execução", "ok"
    elif e.get("status") in ("executando", "iniciando"):
        texto, codigo = "Sem resposta", "alerta"
    elif e.get("status") == "falha":
        texto, codigo = "Falhou", "erro"
    else:
        texto, codigo = "Parado", "neutro"
    return dict(e, ativo=ativo, texto=texto, codigo=codigo)


def iniciar(popen=None) -> int:
    """Inicia o Worker se ele não estiver ativo. Retorna o PID (0 se já estava rodando)."""
    if A.worker_ativo():
        return 0
    A.gravar_estado_worker(status="iniciando", parar=0, batimento=datetime.now().strftime(A.FMT),
                           mensagem="Iniciado pela interface")
    popen = popen or subprocess.Popen
    opcoes = {"cwd": BASE_DIR, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True}
    if sys.platform.startswith("win"):
        opcoes["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0x8)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
                                   | getattr(subprocess, "CREATE_NO_WINDOW", 0x8000000))
    else:
        opcoes["start_new_session"] = True
    p = popen(comando(), **opcoes)
    A.evento(f"Worker iniciado pela interface (PID {getattr(p, 'pid', '?')}).", "info", "interface")
    return getattr(p, "pid", 0)


def parar() -> None:
    A.pedir_parada()
    A.evento("Parada do Worker solicitada pela interface.", "info", "interface")


# ---------------------------------------------------------------- inicialização com o Windows
def _winreg():
    if not sys.platform.startswith("win"):
        raise OSError("A inicialização automática está disponível somente no Windows.")
    import winreg
    return winreg


def linha_run() -> str:
    return subprocess.list2cmdline(comando())


def autoiniciar_ativo() -> bool:
    try:
        wr = _winreg()
        with wr.OpenKey(wr.HKEY_CURRENT_USER, CHAVE_RUN, 0, wr.KEY_READ) as k:
            valor, _ = wr.QueryValueEx(k, NOME_RUN)
            return bool(valor)
    except OSError:
        return False


def definir_autoiniciar(ativo: bool) -> None:
    wr = _winreg()
    with wr.CreateKeyEx(wr.HKEY_CURRENT_USER, CHAVE_RUN, 0, wr.KEY_SET_VALUE) as k:
        if ativo:
            wr.SetValueEx(k, NOME_RUN, 0, wr.REG_SZ, linha_run())
        else:
            try:
                wr.DeleteValue(k, NOME_RUN)
            except FileNotFoundError:
                pass
    A.salvar("worker_autoiniciar", "1" if ativo else "0")
