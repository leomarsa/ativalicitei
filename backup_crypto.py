"""
backup_crypto.py - Proteção por senha do pacote de backup e migração.

Formato do arquivo cifrado (extensão .zip.aes):

    MAGIA (5 bytes "ALBK\\x01") | tamanho do cabeçalho (4 bytes, big-endian) | cabeçalho JSON |
    blocos: tamanho (4 bytes) + texto cifrado AES-256-GCM (com a etiqueta de 16 bytes)

* A chave de 256 bits é derivada da senha por Argon2id (64 MiB, 3 iterações) ou, sem suporte a Argon2id na
  biblioteca, por scrypt (N=2^17). Os parâmetros e o sal aleatório ficam no cabeçalho. A senha nunca é gravada.
* Cada bloco (1 MiB) usa nonce = prefixo aleatório (8 bytes) + contador (4 bytes) e dados associados =
  cabeçalho + contador + marca de último bloco. Assim, blocos trocados, removidos, repetidos ou truncados e
  cabeçalho alterado são detectados (criptografia autenticada), e o arquivo é processado sem carregar tudo na
  memória.
* Reaproveita a derivação de chave e a política de senha do cofre de credenciais (credenciais._kdf,
  credenciais.kdf_padrao, credenciais.validar_senha) — não há uma segunda implementação.
"""

import base64
import json
import os
import secrets
import struct

import credenciais

MAGIA = b"ALBK\x01"
FORMATO = "AtivaLICITEI-backup-cifrado"
VERSAO = 1
BLOCO = 1024 * 1024
EXTENSAO = ".aes"


class ErroCripto(Exception):
    pass


class ErroSenha(ErroCripto):
    """Senha incorreta (ou cabeçalho adulterado: indistinguível, por segurança)."""


class ErroIntegridade(ErroCripto):
    """Arquivo cifrado corrompido, truncado ou adulterado."""


class Cancelado(Exception):
    pass


def disponivel() -> bool:
    return credenciais.aesgcm_disponivel()


def validar_senha(senha: str) -> list:
    return credenciais.validar_senha(senha)


def eh_cifrado(caminho: str) -> bool:
    try:
        with open(caminho, "rb") as f:
            return f.read(len(MAGIA)) == MAGIA
    except OSError:
        return False


def _ler_cabecalho(f) -> tuple:
    if f.read(len(MAGIA)) != MAGIA:
        raise ErroIntegridade("O arquivo não é um backup cifrado do AtivaLICITEI.")
    bruto = f.read(4)
    if len(bruto) != 4:
        raise ErroIntegridade("Cabeçalho do backup cifrado truncado.")
    n = struct.unpack(">I", bruto)[0]
    if not 0 < n <= 64 * 1024:
        raise ErroIntegridade("Cabeçalho do backup cifrado inválido.")
    cab_bytes = f.read(n)
    try:
        cab = json.loads(cab_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ErroIntegridade("Cabeçalho do backup cifrado corrompido.") from None
    if cab.get("formato") != FORMATO or cab.get("cifra") != "AES-256-GCM":
        raise ErroIntegridade("Formato de backup cifrado desconhecido.")
    if int(cab.get("versao", 0)) > VERSAO:
        raise ErroIntegridade("Backup cifrado criado por uma versão mais nova do AtivaLICITEI.")
    return cab, cab_bytes


def cabecalho(caminho: str) -> dict:
    with open(caminho, "rb") as f:
        return _ler_cabecalho(f)[0]


def _aad(cab_bytes: bytes, contador: int, ultimo: bool) -> bytes:
    return cab_bytes + struct.pack(">IB", contador, 1 if ultimo else 0)


def _nonce(prefixo: bytes, contador: int) -> bytes:
    return prefixo + struct.pack(">I", contador)


def cifrar_arquivo(origem: str, destino: str, senha: str, kdf: dict = None, progresso=None, cancelar=None,
                   nome_original: str = "") -> int:
    """Cifra origem → destino. progresso(bytes_feitos, total). Retorna o tamanho do arquivo gerado."""
    erros = validar_senha(senha)
    if erros:
        raise ErroCripto(" ".join(erros))
    if not disponivel():
        raise ErroCripto("Instale a biblioteca \"cryptography\" (execute o instalar.bat) para proteger o backup "
                         "com senha.")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    kdf = kdf or credenciais.kdf_padrao()
    sal, prefixo = secrets.token_bytes(16), secrets.token_bytes(8)
    cab = {"formato": FORMATO, "versao": VERSAO, "cifra": "AES-256-GCM", "kdf": kdf,
           "sal": base64.b64encode(sal).decode(), "nonce": base64.b64encode(prefixo).decode(), "bloco": BLOCO,
           "nome_original": os.path.basename(nome_original or "")}
    cab_bytes = json.dumps(cab, ensure_ascii=False, sort_keys=True).encode("utf-8")
    aes = AESGCM(credenciais._kdf(senha, sal, kdf))
    total = os.path.getsize(origem)
    feito = contador = 0
    with open(origem, "rb") as fi, open(destino, "wb") as fo:
        fo.write(MAGIA + struct.pack(">I", len(cab_bytes)) + cab_bytes)
        atual = fi.read(BLOCO)
        while True:
            if cancelar is not None and cancelar.is_set():
                raise Cancelado()
            proximo = fi.read(BLOCO) if atual else b""
            ultimo = not proximo
            ct = aes.encrypt(_nonce(prefixo, contador), atual, _aad(cab_bytes, contador, ultimo))
            fo.write(struct.pack(">I", len(ct)) + ct)
            feito += len(atual)
            contador += 1
            if progresso:
                progresso(feito, total)
            if ultimo:
                break
            atual = proximo
        fo.flush()
        os.fsync(fo.fileno())
    return os.path.getsize(destino)


def _kdf_aceitavel(kdf) -> None:
    """Recusa parâmetros de derivação absurdos vindos do arquivo (evita travar o computador com um arquivo forjado)."""
    try:
        if kdf["nome"] == "scrypt" and 2 ** 10 <= int(kdf["n"]) <= 2 ** 20 and 1 <= int(kdf["r"]) <= 16 \
                and 1 <= int(kdf["p"]) <= 4:
            return
        if kdf["nome"] == "argon2id" and 1 <= int(kdf["iteracoes"]) <= 10 and 1 <= int(kdf["paralelismo"]) <= 16 \
                and 8 * 1024 <= int(kdf["memoria_kib"]) <= 1024 * 1024:
            return
    except (KeyError, TypeError, ValueError):
        pass
    raise ErroIntegridade("Parâmetros de criptografia do backup inválidos ou fora dos limites seguros.")


def decifrar_arquivo(origem: str, destino, senha: str, progresso=None, cancelar=None) -> int:
    """Decifra origem → destino (caminho) ou, com destino=None, só confere a autenticidade de todo o arquivo.
    ErroSenha se a senha estiver errada; ErroIntegridade se o arquivo estiver corrompido ou truncado."""
    if not disponivel():
        raise ErroCripto("Instale a biblioteca \"cryptography\" (execute o instalar.bat) para abrir backups "
                         "protegidos por senha.")
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    total = os.path.getsize(origem)
    with open(origem, "rb") as fi:
        cab, cab_bytes = _ler_cabecalho(fi)
        _kdf_aceitavel(cab.get("kdf"))
        try:
            chave = credenciais._kdf(senha or "", base64.b64decode(cab["sal"]), cab["kdf"])
            prefixo = base64.b64decode(cab["nonce"])
        except (KeyError, ValueError, TypeError, credenciais.ErroCredencial):
            raise ErroIntegridade("Cabeçalho do backup cifrado corrompido.") from None
        aes = AESGCM(chave)
        fo = open(destino, "wb") if destino else None
        try:
            contador, gravado, terminou = 0, 0, False
            while True:
                if cancelar is not None and cancelar.is_set():
                    raise Cancelado()
                bruto = fi.read(4)
                if not bruto:
                    break
                if len(bruto) != 4:
                    raise ErroIntegridade("Backup cifrado truncado.")
                n = struct.unpack(">I", bruto)[0]
                if n < 16 or n > BLOCO + 16:
                    raise ErroIntegridade("Bloco do backup cifrado inválido.")
                ct = fi.read(n)
                if len(ct) != n:
                    raise ErroIntegridade("Backup cifrado truncado.")
                if terminou:
                    raise ErroIntegridade("Dados extras após o último bloco do backup cifrado.")
                texto = None
                for ultimo in (False, True):
                    try:
                        texto = aes.decrypt(_nonce(prefixo, contador), ct, _aad(cab_bytes, contador, ultimo))
                        terminou = ultimo
                        break
                    except InvalidTag:
                        continue
                if texto is None:
                    if contador == 0:
                        raise ErroSenha("Senha incorreta ou arquivo adulterado.")
                    raise ErroIntegridade("O backup cifrado está corrompido ou foi alterado (falha na autenticação "
                                          f"do bloco {contador + 1}).")
                if fo:
                    fo.write(texto)
                gravado += len(texto)
                contador += 1
                if progresso:
                    progresso(fi.tell(), total)
            if not terminou:
                raise ErroIntegridade("Backup cifrado incompleto (o último bloco está faltando).")
            if fo:
                fo.flush()
                os.fsync(fo.fileno())
        finally:
            if fo:
                fo.close()
    return gravado
