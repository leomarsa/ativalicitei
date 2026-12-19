"""
backup_manager.py - Backup e migração do AtivaLICITEI: EXPORTAÇÃO (sem interface).

Objetivo: levar TODOS os dados do sistema para outro computador (nova instalação, troca de máquina) num único
arquivo, que depois é importado lá pela mesma tela (backup_restore.py). Também serve como backup manual.

Pacote: AtivaLICITEI_Backup_AAAA-MM-DD_HHMMSS.zip (ou .zip.aes, protegido por senha) com
    manifesto.json                       versão do programa e do banco, data, computador, arquivos (tamanho + SHA-256)
    dados/ativalicitei.db                cópia consistente pela API de backup do SQLite (inclui o que está no WAL):
                                         licitações, itens, cotações, fornecedores, portfólio, despesas, logística,
                                         configurações, Radar, Dashboard, automações, WhatsApp, Copiloto…
    credenciais/credenciais_exportadas.json   (opcional, só com senha) chaves de API cifradas com a senha
    arquivos/exportacoes/…               (opcional) relatórios, planilhas e pedidos de cotação gerados
    arquivos/documentos_radar/…          (opcional) editais e anexos baixados pelo Radar

Credenciais: o cofre do banco é protegido pela DPAPI do Windows (vinculada a este computador e usuário) e não pode
ser lido em outra máquina. Por isso, para levar as chaves de API, o backup precisa de SENHA: elas são exportadas
cifradas (AES-256-GCM, chave derivada da senha por Argon2id/scrypt) e o pacote inteiro também é cifrado. Nunca
há credencial em texto puro no arquivo. Sem senha, as credenciais ficam de fora e devem ser recadastradas.

Nunca entram no pacote: backups anteriores, logs, caches, chave mestra, arquivos .key/.env.
O pacote é montado numa pasta temporária dentro do destino e só ganha o nome final depois de verificado.
"""

import hashlib
import json
import os
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime

import backup_crypto as BC
import database

FORMATO = "AtivaLICITEI-backup"
VERSAO_FORMATO = 1
PREFIXO = "AtivaLICITEI_Backup_"
PREFIXO_TMP = "_ativalicitei_backup_tmp_"
TRAVA = "backup"
MANIFESTO = "manifesto.json"
ARQ_BANCO = "dados/ativalicitei.db"
ARQ_CREDENCIAIS = "credenciais/credenciais_exportadas.json"
FMT = "%Y-%m-%d %H:%M:%S"

#: pastas de arquivos do usuário que acompanham o backup (prefixo no pacote -> função que dá a pasta local)
PASTAS_ARQUIVOS = ("exportacoes", "documentos_radar")
EXTENSOES_EXCLUIDAS = (".tmp", ".temp", ".part", ".db-wal", ".db-shm", ".db-journal", ".log", ".key", ".pem",
                       ".pfx", ".p12", ".alcred", ".aes", ".lock")
ARQUIVOS_EXCLUIDOS = {"thumbs.db", "desktop.ini", ".ds_store", ".env", "chave_mestra.bin"}


class ErroBackup(Exception):
    pass


class ErroDestino(ErroBackup):
    pass


class EmAndamento(ErroBackup):
    pass


Cancelado = BC.Cancelado


@dataclass
class Progresso:
    percentual: int = 0
    etapa: str = ""
    arquivo: str = ""
    inicio: float = field(default_factory=time.monotonic)
    cancelavel: bool = True


class Reporter:
    """Repassa cópias do Progresso ao callback (a interface usa uma fila) e confere o cancelamento."""

    def __init__(self, callback=None, cancelar=None):
        self.cb, self.cancelar, self.p = callback, cancelar, Progresso()

    def checar(self):
        if self.cancelar is not None and self.cancelar.is_set() and self.p.cancelavel:
            raise Cancelado()

    def etapa(self, texto, pct=None, arquivo=""):
        self.p.etapa, self.p.arquivo = texto, arquivo
        if pct is not None:
            self.p.percentual = max(self.p.percentual, min(100, int(pct)))
        if self.cb:
            self.cb(Progresso(self.p.percentual, self.p.etapa, self.p.arquivo, self.p.inicio, self.p.cancelavel))


# ==========================================================================
# Utilitários
# ==========================================================================

def agora_txt(quando: datetime = None) -> str:
    return (quando or datetime.now()).strftime(FMT)


def versao_app() -> str:
    for nome in ("__main__", "main"):          # no executável (PyInstaller) o main.py roda como __main__
        v = getattr(sys.modules.get(nome), "VERSAO", None)
        if isinstance(v, str) and v:
            return v
    try:
        import main
        return main.VERSAO
    except Exception:  # noqa: BLE001 - sem Tk a versão vem do arquivo
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"), encoding="utf-8") as f:
                for linha in f:
                    if linha.startswith("VERSAO = "):
                        return linha.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            pass
    return "?"


def sha256_arquivo(caminho: str, bloco: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for parte in iter(lambda: f.read(bloco), b""):
            h.update(parte)
    return h.hexdigest()


def formatar_bytes(n) -> str:
    if n is None:
        return "—"
    n = float(n)
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return (f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}").replace(".", ",")
        n /= 1024
    return f"{n:.1f} GB"


def nome_arquivo(quando: datetime = None, cifrado: bool = False) -> str:
    nome = f"{PREFIXO}{(quando or datetime.now()):%Y-%m-%d_%H%M%S}.zip"
    return nome + (BC.EXTENSAO if cifrado else "")


def eh_arquivo_de_backup(nome: str) -> bool:
    n = os.path.basename(nome)
    return n.startswith(PREFIXO) and (n.endswith(".zip") or n.endswith(".zip" + BC.EXTENSAO))


def dentro(caminho: str, pasta: str) -> bool:
    try:
        c, p = os.path.normcase(os.path.realpath(caminho)), os.path.normcase(os.path.realpath(pasta))
        return os.path.commonpath([c, p]) == p
    except ValueError:              # unidades diferentes no Windows
        return False


def computador() -> str:
    try:
        return socket.gethostname()
    except OSError:
        return ""


def destino_padrao() -> str:
    return database.BACKUP_DIR


CABECALHO_SQLITE = b"SQLite format 3\x00"


def eh_banco_sqlite(caminho: str) -> bool:
    try:
        with open(caminho, "rb") as f:
            return f.read(16) == CABECALHO_SQLITE
    except OSError:
        return False


def pastas_de_backup() -> list:
    """Pastas de backups do programa: a deste computador e "data\\backups"/"backups" ao lado do programa instalado
    (onde também ficam as cópias simples do banco)."""
    pastas = [database.BACKUP_DIR]
    try:
        from paths import application_dir
        base = str(application_dir())
        pastas += [os.path.join(base, "data", "backups"), os.path.join(base, "backups")]
    except Exception:  # noqa: BLE001
        pass
    return pastas


def pastas_procura() -> list:
    """Onde a importação procura backups sozinha: pastas de backups do programa, Área de Trabalho, Downloads,
    Documentos e a raiz de pendrives/discos (D: a Z:)."""
    pastas = pastas_de_backup()
    casa = os.path.expanduser("~")
    for nome in ("Desktop", "Área de Trabalho", "Downloads", "Documents", "Documentos",
                 os.path.join("OneDrive", "Desktop"), os.path.join("OneDrive", "Área de Trabalho"),
                 os.path.join("OneDrive", "Documentos"), os.path.join("OneDrive", "Documents")):
        pastas.append(os.path.join(casa, nome))
    if os.name == "nt":
        import string
        for letra in string.ascii_uppercase[3:]:
            pastas.append(f"{letra}:\\")
    vistas, saida = set(), []
    for p in pastas:
        chave = os.path.normcase(os.path.abspath(p))
        if chave not in vistas:
            vistas.add(chave)
            saida.append(p)
    return saida


def localizar_backups(pastas=None, pastas_banco=None, limite: int = 200) -> list:
    """[{caminho, arquivo, pasta, tamanho, modificado, tipo}] dos pacotes de backup (e cópias do banco .sqlite3/.db
    nas pastas de backups), mais recentes primeiro. Não entra em subpastas (rápido, também em pendrives)."""
    pastas_backup = {os.path.normcase(os.path.abspath(p)) for p in (pastas_banco or pastas_de_backup())}
    achados = []
    for pasta in (pastas or pastas_procura()):
        try:
            if not os.path.isdir(pasta):
                continue
            nomes = os.listdir(pasta)
        except OSError:
            continue
        for nome in nomes:
            ab = os.path.join(pasta, nome)
            baixo = nome.lower()
            if eh_arquivo_de_backup(nome):
                tipo = "Pacote protegido por senha" if baixo.endswith(BC.EXTENSAO) else "Pacote"
            elif (baixo.endswith((".sqlite3", ".db", ".sqlite"))
                  and os.path.normcase(os.path.abspath(pasta)) in pastas_backup):
                tipo = "Cópia do banco"
            else:
                continue
            try:
                st = os.stat(ab)
            except OSError:
                continue
            if not os.path.isfile(ab):
                continue
            achados.append({"caminho": ab, "arquivo": nome, "pasta": pasta, "tamanho": st.st_size,
                            "modificado": datetime.fromtimestamp(st.st_mtime).strftime(FMT), "tipo": tipo})
    pacotes = sorted((a for a in achados if a["tipo"] != "Cópia do banco"), key=lambda a: a["modificado"],
                     reverse=True)
    copias = sorted((a for a in achados if a["tipo"] == "Cópia do banco"), key=lambda a: a["modificado"],
                    reverse=True)
    return (pacotes + copias)[:limite]


def pasta_local(chave: str) -> str:
    """Pasta deste computador para cada grupo de arquivos do pacote."""
    if chave == "exportacoes":
        return database.EXPORT_DIR
    if chave == "documentos_radar":
        try:
            import radar_dados
            return radar_dados.pasta_documentos()
        except Exception:  # noqa: BLE001 - banco antigo sem a tabela do Radar
            return os.path.join(database.BASE_DIR, "documentos_radar")
    raise KeyError(chave)


def pasta_padrao(chave: str) -> str:
    """Onde a importação grava cada grupo (sempre na pasta de dados padrão do novo computador)."""
    return database.EXPORT_DIR if chave == "exportacoes" else os.path.join(database.BASE_DIR, "documentos_radar")


# ==========================================================================
# Histórico (tabela backup_historico; nunca guarda senha)
# ==========================================================================

def registrar(**r) -> int:
    campos = ("operacao", "arquivo", "caminho", "tamanho", "sha256", "versao_app", "versao_banco", "computador",
              "criptografado", "credenciais", "arquivos", "resultado", "mensagem")
    dados = {k: r[k] for k in campos if k in r and r[k] is not None}
    try:
        con = database.conexao()
        with con:
            cur = con.execute(f"INSERT INTO backup_historico ({', '.join(dados)}) VALUES "
                              f"({', '.join('?' * len(dados))})", list(dados.values()))
        return cur.lastrowid
    except sqlite3.Error:          # histórico é auxiliar: nunca impede o backup
        return 0


def historico(limite: int = 100) -> list:
    try:
        return [dict(r) for r in database.conexao().execute(
            "SELECT * FROM backup_historico ORDER BY id DESC LIMIT ?", (limite,))]
    except sqlite3.Error:
        return []


# ==========================================================================
# Seleção de arquivos e destino
# ==========================================================================

def arquivos_usuario(destino: str = None) -> list:
    """[(caminho_no_pacote, caminho_absoluto, tamanho)] das exportações e documentos do Radar."""
    saida, vistos = [], set()
    for chave in PASTAS_ARQUIVOS:
        raiz = os.path.abspath(pasta_local(chave))
        if not os.path.isdir(raiz):
            continue
        for atual, pastas, arquivos in os.walk(raiz, followlinks=False):
            pastas[:] = sorted(p for p in pastas if not p.startswith(".") and not p.startswith(PREFIXO_TMP)
                               and not os.path.islink(os.path.join(atual, p))
                               and not (destino and dentro(os.path.join(atual, p), destino))
                               and not dentro(os.path.join(atual, p), database.BACKUP_DIR))
            for nome in sorted(arquivos):
                ab = os.path.join(atual, nome)
                baixo = nome.lower()
                if (os.path.islink(ab) or baixo in ARQUIVOS_EXCLUIDOS or baixo.endswith(EXTENSOES_EXCLUIDAS)
                        or eh_arquivo_de_backup(nome) or nome.startswith(PREFIXO_TMP) or baixo.startswith("~$")):
                    continue
                real = os.path.normcase(os.path.realpath(ab))
                if real in vistos:
                    continue
                vistos.add(real)
                try:
                    tamanho = os.path.getsize(ab)
                except OSError:
                    continue
                rel = os.path.relpath(ab, raiz).replace(os.sep, "/")
                saida.append((f"arquivos/{chave}/{rel}", ab, tamanho))
    return saida


def tamanho_banco() -> int:
    total = 0
    for suf in ("", "-wal"):
        try:
            total += os.path.getsize(database.caminho_banco() + suf)
        except OSError:
            pass
    return total


def validar_destino(pasta: str, necessario: int = 0) -> str:
    """Confere se a pasta existe, aceita gravação e tem espaço. Retorna a pasta absoluta ou ErroDestino."""
    pasta = os.path.abspath(os.path.expanduser((pasta or "").strip() or destino_padrao()))
    if not os.path.isdir(pasta):
        if os.path.normcase(pasta) == os.path.normcase(os.path.abspath(destino_padrao())):
            os.makedirs(pasta, exist_ok=True)
        else:
            raise ErroDestino(f"A pasta de destino não está disponível: {pasta}\n\nConfira se o pendrive, disco "
                              "externo ou unidade de rede está conectado, ou escolha outra pasta.")
    teste = os.path.join(pasta, f".{PREFIXO_TMP}teste_{os.getpid()}")
    try:
        with open(teste, "wb") as f:
            f.write(b"ok")
        os.remove(teste)
    except OSError as exc:
        raise ErroDestino(f"Sem permissão de gravação em: {pasta}\n({exc.strerror or exc})") from None
    livre = shutil.disk_usage(pasta).free
    margem = 20 * 1024 * 1024
    if necessario and livre < necessario + margem:
        raise ErroDestino(f"Espaço insuficiente em {pasta}: livres {formatar_bytes(livre)}, necessários cerca de "
                          f"{formatar_bytes(necessario + margem)}.")
    return pasta


# ==========================================================================
# Cópia consistente do banco
# ==========================================================================

def copiar_banco(destino: str, origem: str = None) -> int:
    """API de backup do SQLite (consistente com WAL e com o Worker gravando). Confere a cópia (integrity_check),
    remove dela travas e o estado do Worker e devolve a versão do esquema."""
    o = sqlite3.connect(origem or database.caminho_banco(), timeout=30,
                        uri=bool(origem and origem.startswith("file:")))
    d = sqlite3.connect(destino)
    try:
        # pages=0: um único passo sobre um instantâneo; em passos menores cada gravação do Worker reinicia a cópia
        o.backup(d, pages=0)
        ok = d.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise ErroBackup(f"A cópia do banco não passou na verificação de integridade: {ok}")
        versao = d.execute("PRAGMA user_version").fetchone()[0]
        tabelas = {r[0] for r in d.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with d:
            if "travas" in tabelas:
                d.execute("DELETE FROM travas")
            if "worker_estado" in tabelas:
                d.execute("UPDATE worker_estado SET status = 'parado', parar = 0")
        d.execute("PRAGMA journal_mode = DELETE")       # arquivo único, sem -wal ao lado
    finally:
        d.close()
        o.close()
    return versao


#: o que o resumo do pacote mostra (rótulo, tabela). Todas as configurações do sistema ficam no banco: Geral,
#: Emitente, IA e provedores, base de conhecimento, Copiloto, Dashboard, Radar, WhatsApp, Automações e Worker.
CONTEUDO = (("Licitações", "licitacoes"), ("Itens", "itens"), ("Cotações", "cotacoes"),
            ("Fornecedores", "fornecedores"), ("Fichas do portfólio", "portfolio_itens"),
            ("Despesas", "despesas"), ("Trajetos de logística", "trajetos"), ("Veículos", "veiculos"),
            ("Licitações do Radar", "radar_licitacoes"), ("Prazos", "prazos"),
            ("Provedores de IA", "provedores_ia"), ("Monitores de automação", "automacao_monitores"),
            ("Contatos autorizados do WhatsApp", "whatsapp_autorizados"),
            ("Configurações gerais", "configuracoes"), ("Configurações do Radar", "radar_configuracoes"),
            ("Configurações do Dashboard", "dashboard_config"), ("Configurações do WhatsApp", "whatsapp_config"),
            ("Configurações das automações e do Copiloto", "automacao_config"),
            ("Credenciais no cofre", "credenciais_api"))


def resumo_banco(caminho: str) -> dict:
    """{rótulo: quantidade} das principais tabelas (só as que existem)."""
    saida = {}
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=30)
    try:
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for rotulo, tabela in CONTEUDO:
            if tabela in tabelas:
                saida[rotulo] = con.execute(f"SELECT COUNT(*) FROM {tabela}").fetchone()[0]
    finally:
        con.close()
    return saida


def texto_resumo(conteudo: dict) -> str:
    return "\n".join(f"  • {k}: {v}" for k, v in (conteudo or {}).items() if v)


# ==========================================================================
# Credenciais
# ==========================================================================

def credenciais_exportaveis() -> tuple:
    """(nomes legíveis neste computador, nomes que não puderam ser lidos)."""
    try:
        import credenciais
        linhas = database.conexao().execute(
            "SELECT nome_credencial FROM credenciais_api WHERE ativo = 1 ORDER BY nome_credencial").fetchall()
    except Exception:  # noqa: BLE001 - banco sem cofre
        return [], []
    ok, falha = [], []
    for (nome,) in linhas:
        try:
            (ok if credenciais.obter(nome, "backup") else falha).append(nome)
        except Exception:  # noqa: BLE001 - nome desconhecido ou valor ilegível: só não exporta
            falha.append(nome)
    return ok, falha


# ==========================================================================
# Trava (um backup/importação por vez, também entre interface e Worker)
# ==========================================================================

def dono() -> str:
    return f"{computador()}:{os.getpid()}:{threading.get_ident()}"


def adquirir_trava(quem: str) -> bool:
    try:
        import automacao_dados as A
        return A.adquirir_trava(TRAVA, quem, 6 * 3600)
    except Exception:  # noqa: BLE001 - banco sem a tabela de travas
        return True


def liberar_trava(quem: str) -> None:
    try:
        import automacao_dados as A
        A.liberar_trava(TRAVA, quem)
    except Exception:  # noqa: BLE001
        pass


# ==========================================================================
# Exportação
# ==========================================================================

def ler_manifesto_zip(zf: zipfile.ZipFile) -> dict:
    try:
        info = zf.getinfo(MANIFESTO)
    except KeyError:
        raise ErroBackup("O arquivo não contém o manifesto do backup do AtivaLICITEI.") from None
    if info.file_size > 16 * 1024 * 1024:
        raise ErroBackup("Manifesto do backup grande demais.")
    try:
        return json.loads(zf.read(MANIFESTO).decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ErroBackup("Manifesto do backup corrompido.") from None


def verificar_zip(caminho: str, rep: Reporter = None, faixa=(0, 100)) -> list:
    """Confere cada arquivo do manifesto (tamanho e SHA-256). Devolve a lista de problemas (vazia = íntegro)."""
    problemas = []
    try:
        with zipfile.ZipFile(caminho) as zf:
            m = ler_manifesto_zip(zf)
            arquivos = m.get("arquivos", [])
            nomes = set(zf.namelist())
            for n, a in enumerate(arquivos, 1):
                if rep:
                    rep.checar()
                    rep.etapa("Verificando a integridade (SHA-256)",
                              faixa[0] + (faixa[1] - faixa[0]) * n / max(len(arquivos), 1), a["caminho"])
                if a["caminho"] not in nomes:
                    problemas.append(f"ausente: {a['caminho']}")
                    continue
                h, tamanho = hashlib.sha256(), 0
                with zf.open(a["caminho"]) as f:
                    for parte in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(parte)
                        tamanho += len(parte)
                if tamanho != a.get("tamanho") or h.hexdigest() != a.get("sha256"):
                    problemas.append(f"divergente: {a['caminho']}")
    except (zipfile.BadZipFile, OSError, ErroBackup, KeyError) as exc:
        problemas.append(f"pacote ilegível: {exc}")
    return problemas


def exportar(destino: str = None, senha: str = None, incluir_credenciais: bool = False,
             incluir_arquivos: bool = True, progresso=None, cancelar=None, kdf: dict = None,
             operacao: str = "exportacao") -> dict:
    """Gera o pacote de backup/migração e devolve o registro (arquivo, caminho, tamanho, sha256, avisos…).
    Exceções: ErroDestino, ErroBackup, EmAndamento, Cancelado. Nenhum arquivo parcial fica no destino."""
    if incluir_credenciais and not senha:
        raise ErroBackup("Para levar as credenciais (chaves de API) defina uma senha: elas só saem deste "
                         "computador cifradas.")
    if senha:
        erros = BC.validar_senha(senha)
        if erros:
            raise ErroBackup(" ".join(erros))
        if not BC.disponivel():
            raise ErroBackup("Instale a biblioteca \"cryptography\" para proteger o backup com senha.")
    rep = Reporter(progresso, cancelar)
    inicio, quando = time.monotonic(), datetime.now()
    quem = dono()
    if not adquirir_trava(quem):
        raise EmAndamento("Já existe um backup ou importação em andamento (nesta tela ou no Worker).")
    tmp = None
    registro = {"operacao": operacao, "criptografado": 1 if senha else 0, "versao_app": versao_app(),
                "computador": computador(), "avisos": []}
    try:
        rep.etapa("Validando o destino", 1)
        arquivos = arquivos_usuario(destino or destino_padrao()) if incluir_arquivos else []
        necessario = (tamanho_banco() + sum(t for *_, t in arquivos)) * (2 if senha else 1)
        destino = validar_destino(destino or destino_padrao(), necessario)
        tmp = tempfile.mkdtemp(prefix=PREFIXO_TMP, dir=destino)

        # 1) banco de dados
        rep.checar()
        rep.etapa("Copiando o banco de dados", 5, ARQ_BANCO)
        banco = os.path.join(tmp, "ativalicitei.db")
        registro["versao_banco"] = copiar_banco(banco)
        registro["conteudo"] = resumo_banco(banco)
        itens = [(ARQ_BANCO, banco, os.path.getsize(banco))]

        # 2) credenciais (só com senha; cifradas por ela)
        exportadas = 0
        if incluir_credenciais:
            rep.checar()
            rep.etapa("Exportando as credenciais (cifradas com a senha)", 25)
            import credenciais
            nomes, ilegiveis = credenciais_exportaveis()
            if ilegiveis:
                registro["avisos"].append("Credenciais que não puderam ser lidas neste computador e ficaram de fora: "
                                          + ", ".join(ilegiveis) + ".")
            if nomes:
                cred = os.path.join(tmp, "credenciais.json")
                try:
                    exportadas = credenciais.exportar(cred, senha, nomes=set(nomes), kdf=kdf)
                except credenciais.ErroCredencial as exc:
                    raise ErroBackup(f"Credenciais: {exc}") from None
                itens.append((ARQ_CREDENCIAIS, cred, os.path.getsize(cred)))
        registro["credenciais"] = exportadas
        itens += arquivos

        # 3) pacote ZIP com manifesto (SHA-256 de cada arquivo)
        parcial = os.path.join(tmp, "pacote.zip")
        total = sum(t for *_, t in itens) or 1
        feito = 0
        lista = []
        with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as zf:
            for nome, ab, tam in itens:
                rep.checar()
                rep.etapa("Compactando", 30 + 45 * feito / total, nome)
                h = hashlib.sha256()
                tamanho = 0
                with open(ab, "rb") as fi, zf.open(nome, "w", force_zip64=True) as fo:
                    for parte in iter(lambda: fi.read(1024 * 1024), b""):
                        h.update(parte)
                        fo.write(parte)
                        tamanho += len(parte)
                lista.append({"caminho": nome, "tamanho": tamanho, "sha256": h.hexdigest()})
                feito += tam
            manifesto = {
                "formato": FORMATO, "versao_formato": VERSAO_FORMATO, "finalidade": "migracao",
                "criado_em": agora_txt(quando), "versao_app": registro["versao_app"],
                "versao_banco": registro["versao_banco"], "computador": registro["computador"],
                "criptografado": bool(senha), "credenciais": exportadas, "conteudo": registro["conteudo"],
                "pastas_origem": {c: os.path.abspath(pasta_local(c)) for c in PASTAS_ARQUIVOS},
                "total_bytes": sum(a["tamanho"] for a in lista), "arquivos": lista}
            zf.writestr(MANIFESTO, json.dumps(manifesto, ensure_ascii=False, indent=1))
        registro["arquivos"] = len(lista)

        # 4) verificação antes de publicar
        rep.etapa("Verificando o pacote", 76)
        problemas = verificar_zip(parcial, rep, (76, 86))
        if problemas:
            raise ErroBackup("O pacote gerado não passou na verificação: " + "; ".join(problemas[:3]))
        final = parcial
        if senha:
            rep.etapa("Protegendo com senha (AES-256-GCM)", 87)
            final = os.path.join(tmp, "pacote.zip.aes")
            BC.cifrar_arquivo(parcial, final, senha, kdf=kdf, cancelar=cancelar, nome_original=nome_arquivo(quando),
                              progresso=lambda f, t: rep.etapa("Protegendo com senha (AES-256-GCM)",
                                                               87 + 6 * f / max(t, 1)))
            rep.etapa("Conferindo a autenticação do arquivo protegido", 94)
            BC.decifrar_arquivo(final, None, senha, cancelar=cancelar)
            os.remove(parcial)

        # 5) publica com o nome definitivo (sem sobrescrever)
        nome = nome_arquivo(quando, bool(senha))
        caminho = os.path.join(destino, nome)
        n = 1
        while os.path.exists(caminho):
            nome = nome_arquivo(quando, bool(senha)).replace(".zip", f"_{n}.zip", 1)
            caminho = os.path.join(destino, nome)
            n += 1
        os.replace(final, caminho)
        registro.update(arquivo=nome, caminho=caminho, tamanho=os.path.getsize(caminho),
                        sha256=sha256_arquivo(caminho), resultado="concluido",
                        duracao_s=round(time.monotonic() - inicio, 1),
                        mensagem="Backup gerado e verificado." + (" " + " ".join(registro["avisos"])
                                                                  if registro["avisos"] else ""))
        registrar(**registro)
        rep.etapa("Backup concluído e verificado", 100)
        return registro
    except Cancelado:
        registrar(**registro, resultado="cancelado", mensagem="Cancelado pelo usuário.")
        raise
    except Exception as exc:
        registrar(**registro, resultado="falha", mensagem=f"{type(exc).__name__}: {exc}"[:400])
        raise
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        liberar_trava(quem)
