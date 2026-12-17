"""
credenciais.py - Cofre central das credenciais das integrações (chaves de API, tokens), criptografadas no SQLite.

Arquitetura (sem algoritmos próprios; só bibliotecas consolidadas):
- Uma CHAVE MESTRA aleatória de 256 bits (secrets.token_bytes) por instalação. Ela é guardada na tabela
  credenciais_chave_mestra SOMENTE protegida pela DPAPI do Windows (vinculada ao usuário logado). Fora do Windows
  (desenvolvimento/testes) fica num arquivo do usuário com permissão 600, nunca no banco.
- Cada credencial é cifrada com AES-256-GCM (biblioteca "cryptography"), nonce aleatório de 96 bits e dados
  associados (provedor, nome e versão): adulterar o conteúdo ou trocar linhas é detectado na leitura.
- Sem a biblioteca "cryptography" no Windows, cada valor é protegido diretamente pela DPAPI (também autenticada),
  com entropia vinculada à linha. Base64 nunca é usado como proteção.
- O valor só é decifrado quando uma requisição autorizada precisa dele (obter) ou para mascarar na tela.
- Eventos (cadastro, alteração, exclusão, teste, migração, falha) são registrados SEM o segredo.

Limite: a criptografia em repouso protege o banco e os backups contra leitura por ferramentas de banco de dados ou
em outro computador. Ela NÃO protege contra o comprometimento do próprio usuário do Windows ou do processo do
AtivaLICITEI, que conseguem decifrar as chaves como o programa faz.
"""

import json
import os
import secrets
import sys
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import database

FMT = "%Y-%m-%d %H:%M:%S"
CABECALHO = b"ALC1"            # formato do valor cifrado com AES-256-GCM
VERSAO_FORMATO = 1


class ErroCredencial(Exception):
    pass


@dataclass(frozen=True)
class Integracao:
    nome: str            # identificador interno (o mesmo usado por segredos.py)
    provedor: str        # nome do serviço
    rotulo: str          # identificação exibida
    variavel: str = ""   # variável de ambiente que tem prioridade (compatibilidade)
    teste: str = ""      # como testar a conexão
    gerado: bool = False  # gerado pelo sistema (ex.: token do webhook)


CATALOGO = {i.nome: i for i in (
    Integracao("openai", "OpenAI", "Chave de API (ChatGPT)", "OPENAI_API_KEY", "ia:openai"),
    Integracao("anthropic", "Anthropic Claude", "Chave de API (Claude)", "ANTHROPIC_API_KEY", "ia:anthropic"),
    Integracao("gemini", "Google Gemini", "Chave de API (Gemini)", "GEMINI_API_KEY", "ia:gemini"),
    Integracao("groq", "Groq", "Chave de API (Groq)", "GROQ_API_KEY", "ia:groq"),
    Integracao("qwen", "Qwen", "Chave de API (DashScope)", "DASHSCOPE_API_KEY", "ia:qwen"),
    Integracao("deepseek", "DeepSeek", "Chave de API (DeepSeek)", "DEEPSEEK_API_KEY", "ia:deepseek"),
    Integracao("nvidia", "NVIDIA Nemotron", "Chave de API (NVIDIA)", "NVIDIA_API_KEY", "ia:nvidia"),
    Integracao("openrouter", "OpenRouter", "Chave de API (OpenRouter)", "OPENROUTER_API_KEY", "ia:openrouter"),
    Integracao("evolution", "Evolution API", "Chave global da Evolution API", "EVOLUTION_API_KEY", "evolution"),
    Integracao("evolution_webhook", "Evolution API", "Token de autenticação do webhook", "", "", gerado=True),
    Integracao("rotas_google", "Google Maps", "Chave da Routes API", "GOOGLE_MAPS_API_KEY", "rotas:google"),
    Integracao("rotas_ors", "OpenRouteService", "Chave de API (rotas)", "ORS_API_KEY", "rotas:ors"),
    Integracao("awesomeapi", "AwesomeAPI", "Token de cotação do dólar", "AWESOMEAPI_TOKEN", "awesomeapi"),
    Integracao("pesquisa_fornecedores", "Pesquisa de fornecedores", "Chave do serviço de pesquisa", "", ""),
)}


def integracao(nome: str) -> Integracao:
    """Só nomes do catálogo ou personalizados válidos (controle de acesso: nada fora desta lista é lido)."""
    if nome in CATALOGO:
        return CATALOGO[nome]
    if nome.startswith("custom_") and 8 <= len(nome) <= 60 and all(c.isalnum() or c in "_-" for c in nome):
        r = database.conexao().execute("SELECT provedor FROM credenciais_api WHERE nome_credencial = ?",
                                       (nome,)).fetchone()
        return Integracao(nome, r[0] if r else "Personalizada", "Credencial personalizada")
    raise ErroCredencial(f"Credencial desconhecida: {nome}")


# ==========================================================================
# Proteção da chave mestra (DPAPI no Windows)
# ==========================================================================

def _windows() -> bool:
    return sys.platform.startswith("win")


def aesgcm_disponivel() -> bool:
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        return True
    except ImportError:
        return False


def _dpapi(dados: bytes, proteger: bool, entropia: bytes = b"") -> bytes:
    """CryptProtectData/CryptUnprotectData (escopo do usuário, sem interface). Substituível nos testes."""
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(b):
        buf = ctypes.create_string_buffer(b, len(b))
        return BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    entrada, _b1 = blob(dados)
    ent, _b2 = blob(entropia) if entropia else (None, None)
    saida = BLOB()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    func = crypt32.CryptProtectData if proteger else crypt32.CryptUnprotectData
    if not func(ctypes.byref(entrada), None, ctypes.byref(ent) if ent else None, None, None, 0x1, ctypes.byref(saida)):
        raise ErroCredencial("A proteção do Windows (DPAPI) não conseguiu " + ("proteger" if proteger else "abrir")
                             + " a chave neste usuário.")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        kernel32.LocalFree(saida.pbData)


def _arquivo_mestra() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    pasta = os.path.join(base, "AtivaLICITEI")
    os.makedirs(pasta, exist_ok=True)
    return os.path.join(pasta, "chave_mestra.bin")


_trava = threading.Lock()
_cache_mestra = {}      # caminho do banco -> (versão, chave) — só a chave mestra fica em memória, nunca as credenciais


def metodo_atual() -> str:
    if _windows():
        return "dpapi+aes-256-gcm" if aesgcm_disponivel() else "dpapi"
    if aesgcm_disponivel():
        return "aes-256-gcm+arquivo-local"
    raise ErroCredencial("Instale a biblioteca \"cryptography\" (execute instalar.bat) para guardar credenciais.")


def _proteger_mestra(chave: bytes) -> tuple:
    if _windows():
        return _dpapi(chave, True, b"AtivaLICITEI-chave-mestra"), "dpapi"
    caminho = _arquivo_mestra()
    fd = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(chave)
    return b"ARQUIVO-LOCAL", "arquivo-local"      # o banco guarda só o marcador, nunca a chave


def _abrir_mestra(protegida: bytes, metodo: str) -> bytes:
    if metodo == "dpapi":
        if not _windows():
            raise ErroCredencial("Estas credenciais foram protegidas pela DPAPI do Windows e não podem ser lidas aqui.")
        return _dpapi(protegida, False, b"AtivaLICITEI-chave-mestra")
    if metodo == "arquivo-local":
        try:
            with open(_arquivo_mestra(), "rb") as f:
                chave = f.read()
        except OSError:
            chave = b""
        if len(chave) != 32:
            raise ErroCredencial("A chave mestra local não foi encontrada neste usuário. Cadastre as credenciais "
                                 "novamente.")
        return chave
    raise ErroCredencial(f"Proteção da chave mestra desconhecida: {metodo}")


def chave_mestra(criar: bool = True) -> tuple:
    """(versão, chave de 32 bytes). Cria na primeira vez (cada computador tem a sua; nada vem do instalador)."""
    caminho = database.caminho_banco()
    with _trava:
        if caminho in _cache_mestra:
            return _cache_mestra[caminho]
        con = database.conexao()
        r = con.execute("SELECT versao, chave_protegida, metodo_protecao FROM credenciais_chave_mestra "
                        "ORDER BY versao DESC LIMIT 1").fetchone()
        if r is None:
            if not criar:
                raise ErroCredencial("Nenhuma chave mestra criada.")
            nova = secrets.token_bytes(32)
            protegida, metodo = _proteger_mestra(nova)
            with con:
                con.execute("INSERT OR IGNORE INTO credenciais_chave_mestra (versao, chave_protegida, metodo_protecao) "
                            "VALUES (1, ?, ?)", (protegida, metodo))
            r = con.execute("SELECT versao, chave_protegida, metodo_protecao FROM credenciais_chave_mestra "
                            "ORDER BY versao DESC LIMIT 1").fetchone()     # outro processo pode ter criado antes
        chave = _abrir_mestra(bytes(r[1]), r[2])
        _cache_mestra[caminho] = (int(r[0]), chave)
        return _cache_mestra[caminho]


def _chave_versao(versao: int) -> bytes:
    v, chave = chave_mestra()
    if v == versao:
        return chave
    r = database.conexao().execute("SELECT chave_protegida, metodo_protecao FROM credenciais_chave_mestra "
                                   "WHERE versao = ?", (versao,)).fetchone()
    if r is None:
        raise ErroCredencial("Versão da chave mestra não encontrada.")
    return _abrir_mestra(bytes(r[0]), r[1])


def esquecer_chave_em_memoria() -> None:
    with _trava:
        _cache_mestra.clear()


# ==========================================================================
# Cifrar / decifrar
# ==========================================================================

def _aad(provedor: str, nome: str, versao: int) -> bytes:
    return f"AtivaLICITEI|{provedor}|{nome}|v{versao}".encode("utf-8")


def cifrar(valor: str, provedor: str, nome: str) -> tuple:
    """(blob, método, versão). O texto puro não é guardado em lugar nenhum."""
    metodo = metodo_atual()
    dados = valor.encode("utf-8")
    if metodo == "dpapi":
        return _dpapi(dados, True, _aad(provedor, nome, 0)), metodo, 0
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    versao, chave = chave_mestra()
    nonce = secrets.token_bytes(12)
    return CABECALHO + nonce + AESGCM(chave).encrypt(nonce, dados, _aad(provedor, nome, versao)), metodo, versao


def decifrar(blob: bytes, metodo: str, versao: int, provedor: str, nome: str) -> str:
    blob = bytes(blob)
    try:
        if metodo == "dpapi":
            if not _windows():
                raise ErroCredencial("protegida pela DPAPI de outro computador/usuário")
            return _dpapi(blob, False, _aad(provedor, nome, 0)).decode("utf-8")
        if not blob.startswith(CABECALHO) or len(blob) < len(CABECALHO) + 12 + 16:
            raise ErroCredencial("formato inválido")
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce, ct = blob[4:16], blob[16:]
        try:
            return AESGCM(_chave_versao(int(versao))).decrypt(nonce, ct, _aad(provedor, nome, int(versao))).decode("utf-8")
        except InvalidTag:
            raise ErroCredencial("conteúdo adulterado ou chave mestra diferente (verificação de integridade falhou)") \
                from None
    except ErroCredencial:
        raise
    except ImportError:
        raise ErroCredencial("biblioteca \"cryptography\" não instalada — execute instalar.bat") from None
    except Exception as exc:  # noqa: BLE001 - nunca propaga o conteúdo
        raise ErroCredencial(f"não foi possível decifrar ({type(exc).__name__})") from None


# ==========================================================================
# Eventos (sem segredo)
# ==========================================================================

def registrar_evento(nome: str, acao: str, detalhe: str = "") -> None:
    try:
        integ = CATALOGO.get(nome)
        con = database.conexao()
        with con:
            con.execute("INSERT INTO credenciais_eventos (provedor, nome_credencial, acao, detalhe) VALUES (?, ?, ?, ?)",
                        (integ.provedor if integ else "", nome, acao, (detalhe or "")[:300]))
    except Exception:  # noqa: BLE001 - registro de auditoria nunca derruba a operação
        pass


def eventos(limite: int = 200) -> list:
    return [dict(r) for r in database.conexao().execute(
        "SELECT criado_em, provedor, nome_credencial, acao, detalhe FROM credenciais_eventos ORDER BY id DESC LIMIT ?",
        (int(limite),))]


# ==========================================================================
# Operações
# ==========================================================================

def _linha(nome: str):
    return database.conexao().execute("SELECT * FROM credenciais_api WHERE nome_credencial = ?", (nome,)).fetchone()


def existe(nome: str, somente_ativa: bool = True) -> bool:
    r = _linha(nome)
    return r is not None and (bool(r["ativo"]) or not somente_ativa)


def salvar(nome: str, valor: str, origem: str = "cadastro", provedor: str = None) -> None:
    """Cifra, grava e confere a leitura antes de confirmar a transação."""
    valor = (valor or "").strip()
    if not valor:
        raise ErroCredencial("Informe a credencial.")
    if len(valor) > 4096 or any(c in valor for c in "\r\n\x00"):
        raise ErroCredencial("Credencial inválida (muito longa ou com quebras de linha).")
    integ = integracao(nome) if provedor is None else Integracao(nome, provedor.strip()[:60] or "Personalizada", "")
    blob, metodo, versao = cifrar(valor, integ.provedor, nome)
    if decifrar(blob, metodo, versao, integ.provedor, nome) != valor:      # validação antes de gravar
        raise ErroCredencial("Falha na verificação da criptografia; nada foi gravado.")
    con = database.conexao()
    antes = _linha(nome)
    agora = datetime.now().strftime(FMT)
    with con:
        con.execute(
            "INSERT INTO credenciais_api (provedor, nome_credencial, valor_criptografado, metodo_criptografia, "
            "versao_criptografia, ativo, origem, criado_em, atualizado_em, status_conexao) VALUES (?,?,?,?,?,1,?,?,?,'') "
            "ON CONFLICT(provedor, nome_credencial) DO UPDATE SET valor_criptografado=excluded.valor_criptografado, "
            "metodo_criptografia=excluded.metodo_criptografia, versao_criptografia=excluded.versao_criptografia, "
            "ativo=1, origem=excluded.origem, atualizado_em=excluded.atualizado_em, status_conexao='', ultimo_teste=NULL",
            (integ.provedor, nome, blob, metodo, versao, origem, agora, agora))
        r = con.execute("SELECT valor_criptografado, metodo_criptografia, versao_criptografia FROM credenciais_api "
                        "WHERE provedor = ? AND nome_credencial = ?", (integ.provedor, nome)).fetchone()
        if decifrar(r[0], r[1], r[2], integ.provedor, nome) != valor:   # dentro da transação: falhou = desfaz
            raise ErroCredencial("Falha ao conferir a credencial gravada; a alteração foi desfeita.")
    registrar_evento(nome, "alteracao" if antes else ("migracao" if origem.startswith("migracao") else "cadastro"),
                     f"origem: {origem}; método: {metodo}")


def obter(nome: str, finalidade: str = "") -> Optional[str]:
    """Valor decifrado (None se não existir ou estiver desativada). Lança ErroCredencial se não puder ser lida."""
    integracao(nome)                       # só nomes permitidos
    r = _linha(nome)
    if r is None or not r["ativo"]:
        return None
    try:
        valor = decifrar(r["valor_criptografado"], r["metodo_criptografia"], r["versao_criptografia"],
                         r["provedor"], nome)
    except ErroCredencial as exc:
        registrar_evento(nome, "falha", f"leitura: {exc}")
        raise ErroCredencial(f"A credencial \"{nome}\" não pôde ser lida ({exc}). Cadastre-a novamente em "
                             "Configurações › Segurança e Credenciais.") from None
    _marcar_uso(nome, r["ultimo_uso"])
    return valor


def _marcar_uso(nome: str, ultimo: Optional[str]) -> None:
    agora = datetime.now()
    try:
        if ultimo and (agora - datetime.strptime(ultimo, FMT)).total_seconds() < 60:
            return
        con = database.conexao()
        with con:
            con.execute("UPDATE credenciais_api SET ultimo_uso = ? WHERE nome_credencial = ?",
                        (agora.strftime(FMT), nome))
    except Exception:  # noqa: BLE001
        pass


def excluir(nome: str) -> bool:
    """Remove a credencial (a interface pede confirmação antes)."""
    con = database.conexao()
    with con:
        n = con.execute("DELETE FROM credenciais_api WHERE nome_credencial = ?", (nome,)).rowcount
    if n:
        registrar_evento(nome, "exclusao")
    return bool(n)


def ativar(nome: str, ativo: bool) -> None:
    con = database.conexao()
    with con:
        con.execute("UPDATE credenciais_api SET ativo = ?, atualizado_em = ? WHERE nome_credencial = ?",
                    (1 if ativo else 0, datetime.now().strftime(FMT), nome))
    registrar_evento(nome, "ativacao" if ativo else "desativacao")


def mascarar(valor: Optional[str]) -> str:
    if not valor:
        return ""
    if len(valor) < 12:
        return "•" * 6 + valor[-2:]
    return valor[:3] + "•" * 6 + valor[-4:]


def descricao_metodo(metodo: str) -> str:
    return {"dpapi+aes-256-gcm": "AES-256-GCM + DPAPI", "dpapi": "DPAPI (Windows)",
            "aes-256-gcm+arquivo-local": "AES-256-GCM (chave local)"}.get(metodo, metodo)


def listar(mascarar_valores: bool = True) -> list:
    """Linhas para a tela: nunca a chave completa."""
    saida = []
    for r in database.conexao().execute("SELECT * FROM credenciais_api ORDER BY provedor, nome_credencial"):
        d = {k: r[k] for k in ("id", "provedor", "nome_credencial", "metodo_criptografia", "versao_criptografia",
                               "ativo", "origem", "criado_em", "atualizado_em", "ultimo_uso", "ultimo_teste",
                               "status_conexao")}
        integ = CATALOGO.get(r["nome_credencial"])
        d["rotulo"] = integ.rotulo if integ else "Credencial personalizada"
        d["mascarada"], d["integridade"] = "", "não verificada"
        if mascarar_valores:
            try:
                d["mascarada"] = mascarar(decifrar(r["valor_criptografado"], r["metodo_criptografia"],
                                                   r["versao_criptografia"], r["provedor"], r["nome_credencial"]))
                d["integridade"] = "íntegra"
            except ErroCredencial as exc:
                d["integridade"] = f"ilegível: {exc}"
        d["criptografia"] = descricao_metodo(r["metodo_criptografia"])
        saida.append(d)
    return saida


def registrar_teste(nome: str, ok: bool, mensagem: str) -> None:
    con = database.conexao()
    with con:
        con.execute("UPDATE credenciais_api SET ultimo_teste = ?, status_conexao = ? WHERE nome_credencial = ?",
                    (datetime.now().strftime(FMT), ("OK: " if ok else "Falha: ") + mensagem[:200], nome))
    registrar_evento(nome, "teste", ("ok" if ok else "falha") + ": " + mensagem[:200])


def testar(nome: str) -> tuple:
    """(ok, mensagem). Usa os testes que cada integração já tem; a mensagem nunca contém a chave."""
    integ = integracao(nome)
    if not existe(nome):
        return False, "credencial não cadastrada ou desativada"
    try:
        msg = _testar(integ)
        ok = True
    except Exception as exc:  # noqa: BLE001
        ok, msg = False, _sem_segredo(str(exc), nome)[:200]
    registrar_teste(nome, ok, msg)
    return ok, msg


def _sem_segredo(texto: str, nome: str) -> str:
    try:
        v = obter(nome)
    except ErroCredencial:
        v = None
    return texto.replace(v, mascarar(v)) if v else texto


def _testar(integ: Integracao) -> str:
    t = integ.teste
    if t.startswith("ia:"):
        import ia_provedores as IP
        tipo = t[3:]
        p = next((x for x in IP.listar() if x.tipo == tipo), None)
        if p is None:
            raise ErroCredencial("cadastre o provedor em Configurações › Inteligência Artificial")
        return IP.testar(p)
    if t == "evolution":
        import whatsapp_dados
        n = len(whatsapp_dados.cliente().instancias())       # exige a API Key válida
        return f"Evolution API respondeu ({n} instância(s))"
    if t.startswith("rotas:"):
        import rotas
        a = {"latitude": "-15.5961", "longitude": "-56.0967"}     # dois pontos públicos fixos (Cuiabá)
        b = {"latitude": "-15.6037", "longitude": "-56.1201"}
        chave = obter(integ.nome)
        r = rotas.rota_google(a, b, chave) if t.endswith("google") else rota_ors_teste(rotas, a, b, chave)
        return f"rota de teste calculada ({getattr(r, 'distancia_km', '') or 'ok'} km)"
    if t == "awesomeapi":
        import dashboard_api
        d = dashboard_api.cambio_awesome(obter(integ.nome), dias=1)
        return "AwesomeAPI respondeu" + (f" (dólar {d.get('atual')})" if isinstance(d, dict) and d.get("atual") else "")
    raise ErroCredencial("esta integração não tem teste automático")


def rota_ors_teste(rotas, a, b, chave):
    return rotas.rota_ors(a, b, chave)


# ==========================================================================
# Migração a partir do armazenamento anterior (segredos.py)
# ==========================================================================

def migrar_legado() -> list:
    """Idempotente: para cada credencial ainda fora do cofre, lê pelo mecanismo anterior (Gerenciador de
    Credenciais / arquivo DPAPI), cifra, grava, confere a leitura e confirma. O armazenamento anterior NÃO é apagado
    aqui: a remoção só é oferecida depois (remover_legado). Variáveis de ambiente continuam valendo e não são copiadas."""
    import segredos
    resultado = []
    for nome in CATALOGO:
        if _linha(nome) is not None:
            continue
        try:
            valor, mecanismo = segredos.legado_obter(nome)
        except Exception as exc:  # noqa: BLE001
            registrar_evento(nome, "falha", f"migração: leitura anterior falhou ({type(exc).__name__})")
            resultado.append((nome, False, "não foi possível ler o armazenamento anterior"))
            continue
        if not valor:
            continue
        try:
            salvar(nome, valor, origem=f"migracao:{mecanismo}")
            if obter(nome) != valor:
                raise ErroCredencial("conferência falhou")
            resultado.append((nome, True, mecanismo))
        except ErroCredencial as exc:
            if _linha(nome) is not None:
                excluir(nome)               # não deixa no cofre uma cópia que não confere
            registrar_evento(nome, "falha", f"migração: {exc}")
            resultado.append((nome, False, str(exc)))
    return resultado


def legado_pendente() -> list:
    """Credenciais já no cofre cujo armazenamento anterior ainda existe (pode ser removido com segurança)."""
    import segredos
    pend = []
    for nome in CATALOGO:
        if _linha(nome) is None:
            continue
        try:
            valor, mecanismo = segredos.legado_obter(nome)
        except Exception:  # noqa: BLE001
            continue
        if valor:
            pend.append((nome, mecanismo))
    return pend


def remover_legado(nome: str) -> bool:
    """Remove a cópia antiga só se a do cofre puder ser lida e for idêntica (a interface confirma antes)."""
    import segredos
    valor, _ = segredos.legado_obter(nome)
    if not valor:
        return False
    if obter(nome) != valor:
        raise ErroCredencial("A cópia do cofre é diferente da anterior; nada foi removido.")
    segredos.legado_apagar(nome)
    registrar_evento(nome, "remocao_legado")
    return True


# ==========================================================================
# Versões da chave mestra (rotação)
# ==========================================================================

def rotacionar_chave() -> int:
    """Cria nova chave mestra e recifra todas as credenciais numa única transação. Retorna a quantidade."""
    if metodo_atual() != "dpapi+aes-256-gcm":
        raise ErroCredencial("Rotação disponível no Windows com AES-256-GCM (biblioteca cryptography instalada).")
    con = database.conexao()
    linhas = con.execute("SELECT * FROM credenciais_api").fetchall()
    valores = [(r["nome_credencial"], r["provedor"], decifrar(r["valor_criptografado"], r["metodo_criptografia"],
                                                              r["versao_criptografia"], r["provedor"],
                                                              r["nome_credencial"])) for r in linhas]
    atual, _ = chave_mestra()
    nova = secrets.token_bytes(32)
    protegida, metodo_p = _proteger_mestra(nova)
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    v = atual + 1
    with con:
        con.execute("INSERT INTO credenciais_chave_mestra (versao, chave_protegida, metodo_protecao) VALUES (?,?,?)",
                    (v, protegida, metodo_p))
        for nome, prov, valor in valores:
            nonce = secrets.token_bytes(12)
            blob = CABECALHO + nonce + AESGCM(nova).encrypt(nonce, valor.encode("utf-8"), _aad(prov, nome, v))
            con.execute("UPDATE credenciais_api SET valor_criptografado=?, versao_criptografia=?, "
                        "metodo_criptografia='dpapi+aes-256-gcm', atualizado_em=? WHERE nome_credencial=?",
                        (blob, v, datetime.now().strftime(FMT), nome))
    esquecer_chave_em_memoria()
    for nome, _, _ in valores:
        registrar_evento(nome, "rotacao", f"chave mestra v{v}")
    return len(valores)


# ==========================================================================
# Exportação protegida por senha (transferência entre computadores)
# ==========================================================================

FORMATO_EXPORTACAO = "AtivaLICITEI-credenciais"


def _kdf(senha: str, sal: bytes, kdf: dict) -> bytes:
    if kdf["nome"] == "argon2id":
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
        return Argon2id(salt=sal, length=32, iterations=kdf["iteracoes"], lanes=kdf["paralelismo"],
                        memory_cost=kdf["memoria_kib"]).derive(senha.encode("utf-8"))
    if kdf["nome"] == "scrypt":
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        return Scrypt(salt=sal, length=32, n=kdf["n"], r=kdf["r"], p=kdf["p"]).derive(senha.encode("utf-8"))
    raise ErroCredencial("Derivação de chave desconhecida no arquivo.")


def kdf_padrao() -> dict:
    try:
        from cryptography.hazmat.primitives.kdf.argon2 import Argon2id  # noqa: F401
        return {"nome": "argon2id", "iteracoes": 3, "paralelismo": 4, "memoria_kib": 65536}
    except ImportError:
        return {"nome": "scrypt", "n": 2 ** 17, "r": 8, "p": 1}


def validar_senha(senha: str) -> list:
    erros = []
    if len(senha or "") < 12:
        erros.append("Use uma senha com pelo menos 12 caracteres.")
    if senha and (senha.isdigit() or senha.isalpha()):
        erros.append("Misture letras, números ou símbolos.")
    return erros


def exportar(caminho: str, senha: str, nomes=None, kdf: dict = None) -> int:
    """Arquivo JSON com as credenciais cifradas por AES-256-GCM e chave derivada da senha (Argon2id ou scrypt).
    Nunca grava texto puro. Retorna a quantidade exportada."""
    erros = validar_senha(senha)
    if erros:
        raise ErroCredencial(" ".join(erros))
    if not aesgcm_disponivel():
        raise ErroCredencial("Instale a biblioteca \"cryptography\" (instalar.bat) para exportar.")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    dados = {}
    for r in database.conexao().execute("SELECT nome_credencial, provedor FROM credenciais_api WHERE ativo = 1"):
        if nomes and r[0] not in nomes:
            continue
        v = obter(r[0])
        if v:
            dados[r[0]] = {"provedor": r[1], "valor": v}
    kdf = kdf or kdf_padrao()
    sal, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    chave = _kdf(senha, sal, kdf)
    aad = FORMATO_EXPORTACAO.encode()
    ct = AESGCM(chave).encrypt(nonce, json.dumps(dados, ensure_ascii=False).encode("utf-8"), aad)
    import base64
    pacote = {"formato": FORMATO_EXPORTACAO, "versao": VERSAO_FORMATO, "kdf": kdf, "cifra": "AES-256-GCM",
              "sal": base64.b64encode(sal).decode(), "nonce": base64.b64encode(nonce).decode(),
              "dados": base64.b64encode(ct).decode(), "quantidade": len(dados),
              "criado_em": datetime.now().strftime(FMT)}
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(pacote, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)
    for n in dados:
        registrar_evento(n, "exportacao", os.path.basename(caminho))
    return len(dados)


def ler_exportacao(caminho: str, senha: str) -> dict:
    """{nome: {"provedor", "valor"}} — a interface confirma antes de gravar (importar)."""
    import base64
    try:
        with open(caminho, encoding="utf-8") as f:
            pacote = json.load(f)
    except (OSError, ValueError):
        raise ErroCredencial("Arquivo inválido ou ilegível.") from None
    if pacote.get("formato") != FORMATO_EXPORTACAO or pacote.get("cifra") != "AES-256-GCM":
        raise ErroCredencial("Este arquivo não é uma exportação de credenciais do AtivaLICITEI.")
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    try:
        chave = _kdf(senha, base64.b64decode(pacote["sal"]), pacote["kdf"])
        txt = AESGCM(chave).decrypt(base64.b64decode(pacote["nonce"]), base64.b64decode(pacote["dados"]),
                                    FORMATO_EXPORTACAO.encode())
    except InvalidTag:
        raise ErroCredencial("Senha incorreta ou arquivo adulterado.") from None
    except (KeyError, ValueError, TypeError):
        raise ErroCredencial("Arquivo de exportação corrompido.") from None
    dados = json.loads(txt.decode("utf-8"))
    return {k: v for k, v in dados.items() if isinstance(v, dict) and v.get("valor")}


def importar(dados: dict) -> int:
    n = 0
    for nome, d in dados.items():
        try:
            integracao(nome)
            salvar(nome, d["valor"], origem="importacao")
        except ErroCredencial:
            if nome.startswith("custom_"):
                salvar(nome, d["valor"], origem="importacao", provedor=d.get("provedor") or "Personalizada")
            else:
                continue
        n += 1
    return n


# ==========================================================================
# Instalação e diagnóstico
# ==========================================================================

def preparar() -> list:
    """Chamado ao abrir o programa e o Worker: cria a chave mestra (se possível) e migra o armazenamento anterior."""
    try:
        metodo_atual()
        chave_mestra()
    except ErroCredencial as exc:
        registrar_evento("", "falha", f"preparação: {exc}")
        return []
    return migrar_legado()


def resumo() -> dict:
    con = database.conexao()
    total = con.execute("SELECT COUNT(*) FROM credenciais_api").fetchone()[0]
    ativas = con.execute("SELECT COUNT(*) FROM credenciais_api WHERE ativo = 1").fetchone()[0]
    try:
        metodo = descricao_metodo(metodo_atual())
    except ErroCredencial as exc:
        metodo = str(exc)
    return {"total": total, "ativas": ativas, "metodo": metodo, "aesgcm": aesgcm_disponivel(),
            "windows": _windows(), "usuario": os.environ.get("USERNAME") or os.environ.get("USER") or ""}


def restringir_acesso_banco() -> str:
    """Restringe a pasta do banco ao usuário atual (Windows: icacls com argumentos fixos; outros: chmod 700/600).
    A interface pede confirmação antes. Não executa nada vindo de dados externos."""
    pasta = os.path.dirname(database.caminho_banco())
    if _windows():
        import subprocess
        usuario = os.environ.get("USERNAME", "")
        dominio = os.environ.get("USERDOMAIN", "")
        if not usuario:
            raise ErroCredencial("Usuário do Windows não identificado.")
        conta = f"{dominio}\\{usuario}" if dominio else usuario
        cmd = ["icacls", pasta, "/inheritance:r", "/grant:r", f"{conta}:(OI)(CI)F", "/grant:r", "SYSTEM:(OI)(CI)F",
               "/grant:r", "*S-1-5-32-544:(OI)(CI)F", "/T", "/C", "/Q"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, shell=False)
        if r.returncode != 0:
            raise ErroCredencial("O Windows não aplicou a restrição: " + (r.stderr or r.stdout)[:200])
        registrar_evento("", "acesso_banco", f"pasta restrita a {conta}, SYSTEM e Administradores")
        return f"Pasta do banco restrita a {conta}, SYSTEM e Administradores."
    os.chmod(pasta, 0o700)
    for n in os.listdir(pasta):
        p = os.path.join(pasta, n)
        if os.path.isfile(p):
            os.chmod(p, 0o600)
    return "Permissões ajustadas para o usuário atual."

