"""
segredos.py - Fachada de compatibilidade para as chaves de API (OpenAI, Claude, Gemini, Groq, OpenRouter, Evolution,
mapas, AwesomeAPI...). Todos os módulos continuam chamando segredos.obter/salvar/origem/mascarar.

v3.2: o armazenamento oficial é o cofre central criptografado no SQLite (credenciais.py: AES-256-GCM com chave
mestra protegida pela DPAPI). Ordem de leitura:
  1. variável de ambiente (compatibilidade, tem prioridade);
  2. cofre criptografado (tabela credenciais_api);
  3. armazenamento ANTERIOR (Gerenciador de Credenciais do Windows "AtivaLICITEI/<nome>" ou arquivo DPAPI em
     %APPDATA%\\AtivaLICITEI\\<nome>.key) — só leitura: ao ser encontrada, a chave é migrada para o cofre (com
     conferência) e a cópia antiga só é removida quando o usuário pedir.
Nunca grava chaves no código, em arquivos de configuração ou em logs.
"""

import base64
import os
import sys

#: nome do segredo -> variável de ambiente que tem prioridade
VARIAVEIS = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY",
             "openrouter": "OPENROUTER_API_KEY", "rotas_google": "GOOGLE_MAPS_API_KEY",
             "rotas_ors": "ORS_API_KEY", "awesomeapi": "AWESOMEAPI_TOKEN", "anthropic": "ANTHROPIC_API_KEY",
             "evolution": "EVOLUTION_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "nvidia": "NVIDIA_API_KEY", "qwen": "DASHSCOPE_API_KEY"}

#: segredos guardados no Gerenciador de Credenciais do Windows (Credential Manager)
GERENCIADOR = {"anthropic", "evolution", "evolution_webhook"}
_ALVO = "AtivaLICITEI/{}"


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


# --------------------------------------------------------------------------
# Gerenciador de Credenciais do Windows (advapi32 CredWriteW / CredReadW / CredDeleteW)
# --------------------------------------------------------------------------

def _windows() -> bool:
    return sys.platform.startswith("win")


def modo_teste() -> bool:
    """Durante os testes automáticos (tests/isolamento.py) o Gerenciador de Credenciais REAL nunca é lido, gravado
    nem apagado: as funções abaixo se comportam como se ele estivesse vazio."""
    return os.environ.get("ATIVALICITEI_TESTES") == "1"


def _advapi():
    if modo_teste():
        raise RuntimeError("Gerenciador de Credenciais desativado durante os testes")
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
    api.CredWriteW.restype = wintypes.BOOL
    api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                              ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    api.CredDeleteW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    return ctypes, CREDENTIAL, api


_CRED_GENERICA, _PERSISTIR_LOCAL, _NAO_ENCONTRADA = 1, 2, 1168


def _cred_gravar(nome: str, valor: str) -> bool:
    try:
        ctypes, CREDENTIAL, api = _advapi()
        dados = valor.encode("utf-8")
        buf = ctypes.create_string_buffer(dados, len(dados))
        c = CREDENTIAL()
        c.Type, c.Persist = _CRED_GENERICA, _PERSISTIR_LOCAL
        c.TargetName, c.UserName, c.Comment = _ALVO.format(nome), "AtivaLICITEI", "Chave de API do AtivaLICITEI"
        c.CredentialBlobSize = len(dados)
        c.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))
        return bool(api.CredWriteW(ctypes.byref(c), 0))
    except Exception:  # noqa: BLE001
        return False


def _cred_ler(nome: str):
    try:
        ctypes, CREDENTIAL, api = _advapi()
        p = ctypes.POINTER(CREDENTIAL)()
        if not api.CredReadW(_ALVO.format(nome), _CRED_GENERICA, 0, ctypes.byref(p)):
            return None
        try:
            return ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize).decode("utf-8") or None
        finally:
            api.CredFree(p)
    except Exception:  # noqa: BLE001
        return None


def _cred_apagar(nome: str) -> None:
    try:
        ctypes, _, api = _advapi()
        api.CredDeleteW(_ALVO.format(nome), _CRED_GENERICA, 0)
    except Exception:  # noqa: BLE001
        pass


def _usa_gerenciador(nome: str) -> bool:
    return nome in GERENCIADOR and _windows()


def _legado_salvar(nome: str, valor: str) -> None:
    """Gravação no mecanismo ANTERIOR — mantida só para testes de migração; o programa não grava mais aqui."""
    valor = (valor or "").strip()
    caminho = _arquivo(nome)
    if _usa_gerenciador(nome) and _cred_gravar(nome, valor):
        if os.path.exists(caminho):
            os.remove(caminho)
        return
    if sys.platform.startswith("win"):
        conteudo = b"DPAPI:" + base64.b64encode(_dpapi(valor.encode("utf-8"), True))
    else:
        conteudo = b"B64:" + base64.b64encode(valor.encode("utf-8"))     # só fora do Windows (desenvolvimento)
    with open(caminho, "wb") as f:
        f.write(conteudo)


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


def legado_obter(nome: str) -> tuple:
    """(valor, mecanismo) no armazenamento anterior; (None, '') se não houver. Sem variável de ambiente."""
    if _usa_gerenciador(nome):
        v = _cred_ler(nome)
        if v:
            return v, "gerenciador-credenciais"
    v = _salvo(nome)
    if v:
        return v, "dpapi-arquivo" if sys.platform.startswith("win") else "arquivo"
    return None, ""


def legado_apagar(nome: str) -> None:
    if _usa_gerenciador(nome):
        _cred_apagar(nome)
    caminho = _arquivo(nome)
    if os.path.exists(caminho):
        os.remove(caminho)


# --------------------------------------------------------------------------
# API pública (usada por todos os módulos)
# --------------------------------------------------------------------------

def salvar(nome: str, valor: str) -> None:
    """Grava no cofre criptografado. Valor vazio = remover a credencial (a tela confirma antes)."""
    import credenciais as C
    valor = (valor or "").strip()
    if not valor:
        C.excluir(nome)
        legado_apagar(nome)            # não deixa a chave antiga "ressuscitar" pela leitura de compatibilidade
        return
    try:
        C.salvar(nome, valor)
    except C.ErroCredencial as exc:
        raise ErroSegredo(str(exc)) from None


def obter(nome: str):
    var = VARIAVEIS.get(nome)
    if var and os.environ.get(var):
        return os.environ[var]
    import credenciais as C
    try:
        v = C.obter(nome)
    except C.ErroCredencial:
        v = None                       # ilegível (outro usuário/computador ou adulterada): tenta o anterior
    if v:
        return v
    if C.existe(nome, somente_ativa=False) and not C.existe(nome):
        return None                    # desativada pelo usuário
    try:
        antigo, mecanismo = legado_obter(nome)
    except ErroSegredo:
        return None
    if antigo and not C.existe(nome, somente_ativa=False):
        try:                           # migração automática e conferida; a cópia antiga continua até o usuário remover
            C.salvar(nome, antigo, origem=f"migracao:{mecanismo}")
        except C.ErroCredencial:
            pass
    return antigo


def origem(nome: str) -> str:
    var = VARIAVEIS.get(nome)
    if var and os.environ.get(var):
        return f"variável de ambiente {var}"
    import credenciais as C
    if C.existe(nome, somente_ativa=False):
        if not C.existe(nome):
            return "cofre criptografado (desativada)"
        try:
            C.obter(nome)
            return "cofre criptografado (SQLite)"
        except C.ErroCredencial:
            return "cofre: credencial ilegível — cadastre novamente"
    try:
        v, mec = legado_obter(nome)
    except ErroSegredo:
        return "chave salva ilegível"
    if v:
        return "Gerenciador de Credenciais do Windows" if mec == "gerenciador-credenciais" else \
            ("armazenamento protegido do Windows" if sys.platform.startswith("win") else "arquivo do usuário")
    return "não configurada"


def mascarar(chave: str) -> str:
    import credenciais as C
    return C.mascarar(chave)
