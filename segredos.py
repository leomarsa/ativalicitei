"""
segredos.py - Armazenamento protegido de chaves de API (OpenAI, Gemini, Groq, OpenRouter, mapas...).

No Windows usa a DPAPI (vinculada ao usuário logado) em %APPDATA%\\AtivaLICITEI\\<nome>.key.
Nunca grava chaves no código, no banco ou em logs. Uma variável de ambiente, quando definida, tem prioridade.
"""

import base64
import os
import sys

#: nome do segredo -> variável de ambiente que tem prioridade
VARIAVEIS = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY",
             "openrouter": "OPENROUTER_API_KEY", "rotas_google": "GOOGLE_MAPS_API_KEY",
             "rotas_ors": "ORS_API_KEY"}


class ErroSegredo(Exception):
    pass


def _pasta() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    pasta = os.path.join(base, "AtivaLICITEI")
    os.makedirs(pasta, exist_ok=True)
    return pasta


def _arquivo(nome: str) -> str:
    seguro = "".join(c for c in nome if c.isalnum() or c in "_-")
    return os.path.join(_pasta(), f"{seguro}.key")


def _dpapi(dados: bytes, proteger: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(dados, len(dados))
    entrada = BLOB(len(dados), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    saida = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    func = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
    if not func(ctypes.byref(entrada), None, None, None, None, 0x1, ctypes.byref(saida)):
        raise ErroSegredo("Não foi possível proteger/ler a chave com o Windows (DPAPI).")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        kernel32.LocalFree(saida.pbData)


def salvar(nome: str, valor: str) -> None:
    valor = (valor or "").strip()
    caminho = _arquivo(nome)
    if not valor:
        if os.path.exists(caminho):
            os.remove(caminho)
        return
    if sys.platform.startswith("win"):
        conteudo = b"DPAPI:" + base64.b64encode(_dpapi(valor.encode("utf-8"), True))
    else:
        conteudo = b"B64:" + base64.b64encode(valor.encode("utf-8"))
    with open(caminho, "wb") as f:
        f.write(conteudo)
    try:
        os.chmod(caminho, 0o600)
    except OSError:
        pass


def _salvo(nome: str):
    caminho = _arquivo(nome)
    if not os.path.exists(caminho):
        return None
    with open(caminho, "rb") as f:
        conteudo = f.read().strip()
    try:
        if conteudo.startswith(b"DPAPI:"):
            return _dpapi(base64.b64decode(conteudo[6:]), False).decode("utf-8")
        if conteudo.startswith(b"B64:"):
            return base64.b64decode(conteudo[4:]).decode("utf-8")
    except Exception as exc:  # noqa: BLE001
        raise ErroSegredo("A chave salva não pôde ser lida neste usuário do Windows. Cadastre-a novamente.") from exc
    return None


def obter(nome: str):
    var = VARIAVEIS.get(nome)
    if var and os.environ.get(var):
        return os.environ[var]
    try:
        return _salvo(nome)
    except ErroSegredo:
        return None


def origem(nome: str) -> str:
    var = VARIAVEIS.get(nome)
    if var and os.environ.get(var):
        return f"variável de ambiente {var}"
    try:
        if _salvo(nome):
            return "armazenamento protegido do Windows" if sys.platform.startswith("win") else "arquivo do usuário"
    except ErroSegredo:
        return "chave salva ilegível"
    return "não configurada"


def mascarar(chave: str) -> str:
    return "" if not chave else chave[:3] + "…" + chave[-4:]

