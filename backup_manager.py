"""
backup_manager.py - Criação, verificação, retenção e agendamento de backups do AtivaLICITEI (v3.5).

Sem interface: usado pela Central de Backup (backup_ui.py), pelo Worker (backup automático), pela janela principal
(backup ao encerrar) e pelo instalar.bat (backup antes de atualizar: python backup_manager.py --antes-atualizacao).

Pacote: AtivaLICITEI_Backup_<Rapido|Completo>_AAAA-MM-DD_HHMMSS.zip (ou .zip.aes, protegido por senha) com
    manifesto.json                versão do programa e do banco, data, tipo, arquivos (tamanho + SHA-256), runtime
    dados/ativalicitei.db         cópia consistente pela API de backup do SQLite (inclui o que está no WAL)
    credenciais/…                 (opcional) credenciais exportáveis, cifradas com a senha do backup
    aplicacao/…                   (completo) código, assets, documentos, editais, relatórios, planilhas, docs
    ambiente/…                    (completo) versões exatas das dependências e script para recriar o ambiente
    appdata/…                     (só em backup cifrado) arquivos locais do usuário em %APPDATA%\\AtivaLICITEI

O arquivo é montado numa pasta temporária dentro do destino e só ganha o nome final depois de verificado
(SHA-256 de cada arquivo e autenticação AES-GCM). Backups anteriores, ambiente virtual, caches, temporários, logs e
metadados do Git nunca entram no pacote.
"""

import hashlib
import json
import os
import platform
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import backup_crypto as BC
import backup_dados as BD
import database

FORMATO = "AtivaLICITEI-backup"
VERSAO_FORMATO = 1
PREFIXO = "AtivaLICITEI_Backup_"
PREFIXO_TMP = "_ativalicitei_backup_tmp_"
TRAVA = "backup"
MANIFESTO = "manifesto.json"
ARQ_BANCO = "dados/ativalicitei.db"

PASTAS_EXCLUIDAS = {".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
                    "node_modules", "backups", "database", "logs", "cache", ".idea", ".vscode", "build", "dist"}
EXTENSOES_EXCLUIDAS = (".pyc", ".pyo", ".tmp", ".temp", ".bak", ".db", ".db-wal", ".db-shm", ".db-journal",
                       ".sqlite", ".sqlite3", ".log", ".key", ".pem", ".pfx", ".p12", ".alcred", ".aes", ".lock")
ARQUIVOS_EXCLUIDOS = {"thumbs.db", "desktop.ini", ".ds_store", ".env", "chave_mestra.bin"}


class ErroBackup(Exception):
    pass


class ErroDestino(ErroBackup):
    pass


class ErroEspaco(ErroDestino):
    pass


class EmAndamento(ErroBackup):
    pass


Cancelado = BC.Cancelado


@dataclass
class Progresso:
    """Estado enviado à interface (pela fila) durante backup, verificação ou restauração."""
    percentual: int = 0
    etapa: str = ""
    arquivo: str = ""
    arquivos_feitos: int = 0
    arquivos_total: int = 0
    bytes_feitos: int = 0
    bytes_total: int = 0
    inicio: float = field(default_factory=time.monotonic)
    verificacao: str = "pendente"          # pendente | verificando | válida | falhou
    cancelavel: bool = True

    @property
    def decorrido(self) -> float:
        return time.monotonic() - self.inicio


class _Reporter:
    """Agrupa as faixas de percentual de cada etapa e repassa cópias do Progresso ao callback."""

    def __init__(self, callback, cancelar):
        self.cb, self.cancelar, self.p = callback, cancelar, Progresso()

    def checar(self):
        if self.cancelar is not None and self.cancelar.is_set() and self.p.cancelavel:
            raise Cancelado()

    def etapa(self, texto, pct=None, **kw):
        self.p.etapa = texto
        if pct is not None:
            self.p.percentual = max(self.p.percentual, min(100, int(pct)))
        for k, v in kw.items():
            setattr(self.p, k, v)
        self.enviar()

    def enviar(self):
        if self.cb:
            self.cb(Progresso(**{k: getattr(self.p, k) for k in self.p.__dataclass_fields__}))


# ==========================================================================
# Utilitários
# ==========================================================================

def versao_app() -> str:
    try:
        import main
        return main.VERSAO
    except Exception:  # noqa: BLE001 - sem Tk (Worker em servidor) a versão vem do arquivo
        try:
            with open(os.path.join(database.BASE_DIR, "main.py"), encoding="utf-8") as f:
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
    for unidade in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unidade == "TB":
            return (f"{n:.0f} {unidade}" if unidade == "B" else f"{n:.1f} {unidade}").replace(".", ",")
        n /= 1024
    return f"{n:.1f} TB"


def nome_arquivo(tipo: str, quando: datetime = None, cifrado: bool = False) -> str:
    quando = quando or datetime.now()
    nome = f"{PREFIXO}{'Completo' if tipo == 'completo' else 'Rapido'}_{quando:%Y-%m-%d_%H%M%S}.zip"
    return nome + (BC.EXTENSAO if cifrado else "")


def eh_arquivo_de_backup(nome: str) -> bool:
    n = os.path.basename(nome)
    return n.startswith(PREFIXO) and (n.endswith(".zip") or n.endswith(".zip" + BC.EXTENSAO))


def _dentro(caminho: str, pasta: str) -> bool:
    try:
        c, p = os.path.normcase(os.path.realpath(caminho)), os.path.normcase(os.path.realpath(pasta))
        return os.path.commonpath([c, p]) == p
    except ValueError:              # unidades diferentes no Windows
        return False


def pasta_appdata() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "AtivaLICITEI")


# ==========================================================================
# Destino
# ==========================================================================

def validar_destino(pasta: str, necessario: int = 0, criar_padrao: bool = True) -> str:
    """Confere disponibilidade, permissão de escrita e espaço livre. Retorna a pasta absoluta ou ErroDestino."""
    pasta = os.path.abspath(os.path.expanduser((pasta or "").strip() or BD.destino()))
    padrao = os.path.normcase(pasta) == os.path.normcase(os.path.abspath(database.BACKUP_DIR))
    if not os.path.isdir(pasta):
        if padrao and criar_padrao:
            os.makedirs(pasta, exist_ok=True)
        else:
            raise ErroDestino(f"O destino do backup está indisponível: {pasta}\n\nConfira se o disco externo, "
                              "pendrive ou unidade de rede está conectado, ou escolha outra pasta.")
    teste = os.path.join(pasta, f".{PREFIXO_TMP}teste_{os.getpid()}")
    try:
        with open(teste, "wb") as f:
            f.write(b"ok")
        os.remove(teste)
    except OSError as exc:
        raise ErroDestino(f"Sem permissão de gravação no destino do backup: {pasta}\n({exc.strerror or exc})") from None
    livre = shutil.disk_usage(pasta).free
    margem = 50 * 1024 * 1024
    if necessario and livre < necessario + margem:
        raise ErroEspaco(f"Espaço insuficiente no destino do backup: livres {formatar_bytes(livre)}, necessários "
                         f"cerca de {formatar_bytes(necessario + margem)}.")
    return pasta


# ==========================================================================
# Seleção de arquivos
# ==========================================================================

def arquivos_aplicacao(raiz: str = None, destino: str = None) -> list:
    """[(caminho_relativo_com_barra, caminho_absoluto, tamanho)] dos arquivos da instalação que entram no backup
    completo. Exclui banco (vai pela API de backup), backups anteriores, ambiente virtual, caches, temporários,
    logs, chaves e metadados do Git."""
    raiz = os.path.abspath(raiz or database.BASE_DIR)
    excluir_abs = [os.path.abspath(database.BACKUP_DIR), os.path.abspath(database.DB_DIR)]
    if destino:
        excluir_abs.append(os.path.abspath(destino))
    excluir_abs = [e for e in excluir_abs if not _dentro(raiz, e)]     # nunca exclui a própria instalação
    saida = []
    for atual, pastas, arquivos in os.walk(raiz, followlinks=False):
        manter = []
        for p in pastas:
            ab = os.path.join(atual, p)
            if (p.lower() in PASTAS_EXCLUIDAS or p.startswith(PREFIXO_TMP) or p.startswith(".")
                    or os.path.islink(ab) or any(_dentro(ab, e) for e in excluir_abs)):
                continue
            manter.append(p)
        pastas[:] = sorted(manter)
        for nome in sorted(arquivos):
            ab = os.path.join(atual, nome)
            baixo = nome.lower()
            if (os.path.islink(ab) or baixo in ARQUIVOS_EXCLUIDOS or baixo.endswith(EXTENSOES_EXCLUIDAS)
                    or eh_arquivo_de_backup(nome) or nome.startswith(PREFIXO_TMP) or baixo.startswith("~$")):
                continue
            try:
                tamanho = os.path.getsize(ab)
            except OSError:
                continue
            rel = os.path.relpath(ab, raiz).replace(os.sep, "/")
            saida.append((rel, ab, tamanho))
    return saida


def arquivos_appdata() -> list:
    pasta = pasta_appdata()
    saida = []
    if os.path.isdir(pasta):
        for nome in sorted(os.listdir(pasta)):
            ab = os.path.join(pasta, nome)
            if os.path.isfile(ab) and not os.path.islink(ab) and not nome.endswith(".tmp"):
                saida.append((nome, ab, os.path.getsize(ab)))
    return saida


def tamanho_banco() -> int:
    total = 0
    for suf in ("", "-wal"):
        try:
            total += os.path.getsize(database._caminho + suf)
        except OSError:
            pass
    return total


def estimar_tamanho(tipo: str, raiz: str = None, destino: str = None) -> int:
    total = tamanho_banco()
    if tipo == "completo":
        total += sum(t for _, _, t in arquivos_aplicacao(raiz, destino))
    return total


def dependencias() -> list:
    """Versões exatas dos pacotes instalados no ambiente atual ("nome==versão")."""
    try:
        from importlib import metadata
        nomes = {}
        for d in metadata.distributions():
            nome = (d.metadata.get("Name") or "").strip()
            if nome and nome.lower() not in ("pip", "setuptools", "wheel"):
                nomes[nome.lower()] = f"{nome}=={d.version}"
        return [nomes[k] for k in sorted(nomes)]
    except Exception:  # noqa: BLE001
        return []


def runtime() -> dict:
    return {"python": platform.python_version(), "implementacao": platform.python_implementation(),
            "sistema": platform.system(), "versao_sistema": platform.release(), "arquitetura": platform.machine(),
            "sqlite": sqlite3.sqlite_version, "executavel_em_venv": sys.prefix != getattr(sys, "base_prefix", "")}


SCRIPT_AMBIENTE = r"""@echo off
rem Recria o ambiente Python do AtivaLICITEI com as versoes exatas do backup.
rem Uso: execute na pasta da instalacao restaurada (onde esta o main.py).
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" python -m venv .venv
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r "ambiente\requirements-lock.txt" || ".venv\Scripts\python.exe" -m pip install -r requirements.txt
echo Ambiente pronto. Use iniciar.bat para abrir o AtivaLICITEI.
pause
"""


# ==========================================================================
# Cópia consistente do banco
# ==========================================================================

def copiar_banco(destino: str, reporter: _Reporter = None, faixa=(5, 25)) -> int:
    """API de backup do SQLite (consistente inclusive com WAL e com o programa/Worker gravando). Confere a cópia
    com PRAGMA integrity_check. Retorna a versão do esquema copiado."""
    origem = sqlite3.connect(database._caminho, timeout=30)
    alvo = sqlite3.connect(destino)
    try:
        def andamento(status, restantes, total):
            if reporter:
                reporter.checar()
                feito = (total - restantes) / total if total else 1
                reporter.etapa("Copiando o banco de dados (API de backup do SQLite)",
                               faixa[0] + (faixa[1] - faixa[0]) * feito, arquivo=ARQ_BANCO)
        # pages=0: cópia em um único passo, sobre um instantâneo consistente. Em passos menores, cada gravação de
        # outro processo (Worker) reinicia a cópia e um banco muito ativo nunca terminaria de ser copiado.
        if reporter:
            reporter.checar()
            reporter.etapa("Copiando o banco de dados (API de backup do SQLite)", faixa[0], arquivo=ARQ_BANCO)
        origem.backup(alvo, pages=0, progress=andamento)
        ok = alvo.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise ErroBackup(f"A cópia do banco não passou na verificação de integridade: {ok}")
        versao = alvo.execute("PRAGMA user_version").fetchone()[0]
        tabelas = {r[0] for r in alvo.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with alvo:                       # a cópia não leva travas nem o estado da operação em andamento
            if "travas" in tabelas:
                alvo.execute("DELETE FROM travas")
            if "backup_execucao" in tabelas:
                alvo.execute("DELETE FROM backup_execucao")
    finally:
        alvo.close()
        origem.close()
    return versao


# ==========================================================================
# Criação
# ==========================================================================

def _trava(dono: str) -> bool:
    try:
        import automacao_dados as A
        return A.adquirir_trava(TRAVA, dono, 6 * 3600)
    except Exception:  # noqa: BLE001 - banco sem a tabela de travas (instalação antiga em migração)
        return True


def _liberar(dono: str):
    try:
        import automacao_dados as A
        A.liberar_trava(TRAVA, dono)
    except Exception:  # noqa: BLE001
        pass


def _dono() -> str:
    return f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"


def criar_backup(tipo: str = "rapido", destino: str = None, senha: str = None, exportar_credenciais: bool = False,
                 motivo: str = "manual", politica: str = "manual", progresso=None, cancelar=None, raiz: str = None,
                 kdf: dict = None, notificar: bool = True) -> dict:
    """Cria o backup e devolve o registro do histórico. Exceções: ErroDestino/ErroEspaco, ErroBackup, Cancelado,
    EmAndamento. Nenhum arquivo parcial fica no destino."""
    if tipo not in ("rapido", "completo"):
        raise ValueError("tipo deve ser rapido ou completo")
    if senha:
        erros = BC.validar_senha(senha)
        if erros:
            raise ErroBackup(" ".join(erros))
        if not BC.disponivel():
            raise ErroBackup("Instale a biblioteca \"cryptography\" (execute o instalar.bat) para proteger o backup "
                             "com senha.")
    rep = _Reporter(progresso, cancelar)
    inicio, quando = time.monotonic(), datetime.now()
    dono = _dono()
    if not _trava(dono):
        raise EmAndamento("Já existe um backup ou restauração em andamento (no programa ou no Worker).")
    tmp = None
    registro = {"tipo": tipo, "motivo": motivo, "politica": politica, "criptografado": 1 if senha else 0,
                "versao_app": versao_app(), "criado_em": BD.agora_txt(quando)}
    try:
        BD.gravar_execucao("backup", "executando", "Validando o destino", 0, dono)
        rep.etapa("Validando o destino", 1, verificacao="pendente")
        destino = validar_destino(destino or BD.destino(), estimar_tamanho(tipo, raiz, destino) * (2 if senha else 1))
        registro["destino"] = destino
        app = arquivos_aplicacao(raiz, destino) if tipo == "completo" else []
        extra = arquivos_appdata() if senha else []
        rep.etapa("Preparando", 3, arquivos_total=len(app) + len(extra) + 1,
                  bytes_total=tamanho_banco() + sum(t for *_, t in app) + sum(t for *_, t in extra))
        tmp = tempfile.mkdtemp(prefix=PREFIXO_TMP, dir=destino)

        # 1) banco de dados
        banco = os.path.join(tmp, "ativalicitei.db")
        versao_banco = copiar_banco(banco, rep, (4, 25))
        registro["versao_banco"] = versao_banco

        # 2) credenciais exportáveis (cifradas com a senha do backup)
        cred = None
        if senha and exportar_credenciais:
            rep.etapa("Exportando credenciais protegidas pela senha do backup", 26)
            import credenciais
            cred = os.path.join(tmp, "credenciais.json")
            try:
                credenciais.exportar(cred, senha, kdf=kdf)
            except credenciais.ErroCredencial as exc:
                raise ErroBackup(f"Credenciais: {exc}") from None

        # 3) pacote ZIP + manifesto
        parcial_zip = os.path.join(tmp, "pacote.zip.parcial")
        itens = [(ARQ_BANCO, banco, os.path.getsize(banco))]
        if cred:
            itens.append(("credenciais/credenciais_exportadas.json", cred, os.path.getsize(cred)))
        itens += [("aplicacao/" + rel, ab, t) for rel, ab, t in app]
        itens += [("appdata/" + rel, ab, t) for rel, ab, t in extra]
        ambiente = {}
        if tipo == "completo":
            ambiente = {"ambiente/requirements-lock.txt": "\n".join(dependencias()) + "\n",
                        "ambiente/runtime.json": json.dumps(runtime(), ensure_ascii=False, indent=1),
                        "ambiente/restaurar_ambiente.bat": SCRIPT_AMBIENTE.replace("\n", "\r\n")}
        lista, total_bytes, feitos = [], sum(t for *_, t in itens) or 1, 0
        rep.p.bytes_total = total_bytes
        with zipfile.ZipFile(parcial_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
                             allowZip64=True) as zf:
            for n, (nome, ab, _t) in enumerate(itens, 1):
                rep.checar()
                h, tamanho = hashlib.sha256(), 0
                info = zipfile.ZipInfo.from_file(ab, nome)
                info.compress_type = zipfile.ZIP_DEFLATED
                try:
                    with open(ab, "rb") as fi, zf.open(info, "w", force_zip64=True) as fo:
                        for parte in iter(lambda: fi.read(1024 * 1024), b""):
                            rep.checar()
                            h.update(parte)
                            fo.write(parte)
                            tamanho += len(parte)
                            feitos += len(parte)
                            rep.p.bytes_feitos = feitos
                except (PermissionError, FileNotFoundError) as exc:
                    if nome.startswith("aplicacao/") or nome.startswith("appdata/"):
                        lista.append({"caminho": nome, "ignorado": True, "motivo": type(exc).__name__})
                        continue
                    raise
                lista.append({"caminho": nome, "tamanho": tamanho, "sha256": h.hexdigest()})
                rep.etapa("Compactando arquivos", 27 + 48 * feitos / total_bytes, arquivo=nome, arquivos_feitos=n)
            for nome, conteudo in ambiente.items():
                dados = conteudo.encode("utf-8")
                zf.writestr(nome, dados)
                lista.append({"caminho": nome, "tamanho": len(dados), "sha256": hashlib.sha256(dados).hexdigest()})
            arquivos = [x for x in lista if not x.get("ignorado")]
            manifesto = {
                "formato": FORMATO, "versao_formato": VERSAO_FORMATO, "aplicativo": "AtivaLICITEI",
                "versao_app": registro["versao_app"], "versao_banco": versao_banco,
                "criado_em": quando.isoformat(timespec="seconds"), "tipo": tipo, "motivo": motivo,
                "computador": socket.gethostname(), "criptografado": bool(senha),
                "credenciais_exportadas": bool(cred), "runtime": runtime(),
                "compatibilidade": {"versao_banco": versao_banco, "versao_formato_minima": 1,
                                    "restauracao_rapida": True, "restauracao_completa": tipo == "completo",
                                    "observacao": "Credenciais protegidas só pela DPAPI do Windows funcionam apenas na "
                                                  "mesma conta do Windows; em outro computador, use as credenciais "
                                                  "exportadas com a senha do backup ou cadastre-as novamente."},
                "arquivos": arquivos,
                "ignorados": [x for x in lista if x.get("ignorado")],
                "total_bytes": sum(x["tamanho"] for x in arquivos),
            }
            zf.writestr(MANIFESTO, json.dumps(manifesto, ensure_ascii=False, indent=1).encode("utf-8"))
        registro["arquivos"] = len(arquivos)

        # 4) verificação do ZIP (SHA-256 de cada arquivo)
        rep.etapa("Verificando a integridade (SHA-256)", 76, verificacao="verificando", arquivo="")
        problemas = _verificar_zip(parcial_zip, rep, (76, 88))
        if problemas:
            raise ErroBackup("O pacote gerado não passou na verificação: " + "; ".join(problemas[:3]))

        # 5) criptografia autenticada (opcional) e conferência do arquivo cifrado
        final_tmp = parcial_zip
        if senha:
            rep.etapa("Protegendo o pacote com AES-256-GCM", 88)
            final_tmp = os.path.join(tmp, "pacote.zip.aes.parcial")
            BC.cifrar_arquivo(parcial_zip, final_tmp, senha, kdf=kdf, cancelar=cancelar,
                              nome_original=nome_arquivo(tipo, quando),
                              progresso=lambda f, t: rep.etapa("Protegendo o pacote com AES-256-GCM",
                                                               88 + 5 * f / max(t, 1)))
            rep.etapa("Conferindo o pacote protegido", 94)
            BC.decifrar_arquivo(final_tmp, None, senha, cancelar=cancelar)

        # 6) disponibiliza com o nome definitivo (troca atômica na mesma pasta)
        rep.checar()
        rep.p.cancelavel = False
        nome = nome_arquivo(tipo, quando, bool(senha))
        final = os.path.join(destino, nome)
        n = 1
        while os.path.exists(final):
            n += 1
            final = os.path.join(destino, nome.replace(".zip", f"_{n}.zip", 1))
        rep.etapa("Finalizando", 97)
        os.replace(final_tmp, final)
        registro.update(arquivo=os.path.basename(final), caminho=final, tamanho=os.path.getsize(final),
                        sha256=sha256_arquivo(final), integridade="valida", verificado_em=BD.agora_txt(),
                        resultado="concluido", mensagem="Backup concluído e verificado.",
                        duracao_s=round(time.monotonic() - inicio, 1))
        registro["id"] = BD.registrar_backup(registro)
        rep.etapa("Backup concluído e verificado", 100, verificacao="válida")
        try:
            removidos = aplicar_retencao(destino)
            if removidos:
                registro["retencao_removidos"] = removidos
        except Exception:  # noqa: BLE001 - a retenção nunca invalida um backup já concluído
            pass
        if notificar:
            notificar_evento("concluido", f"Backup {BD.NOME_TIPO[tipo].split()[-1]} concluído: {registro['arquivo']} "
                                          f"({formatar_bytes(registro['tamanho'])}).")
        return registro
    except Cancelado:
        registro.update(resultado="cancelado", mensagem="Cancelado pelo usuário antes da conclusão.",
                        duracao_s=round(time.monotonic() - inicio, 1))
        BD.registrar_backup(registro)
        raise
    except ErroEspaco as exc:
        registro.update(resultado="falha", mensagem=str(exc), duracao_s=round(time.monotonic() - inicio, 1))
        BD.registrar_backup(registro)
        if notificar:
            notificar_evento("espaco", f"Backup não realizado por falta de espaço. {exc}")
        raise
    except Exception as exc:
        registro.update(resultado="falha", mensagem=f"{type(exc).__name__}: {exc}"[:500],
                        duracao_s=round(time.monotonic() - inicio, 1))
        BD.registrar_backup(registro)
        if notificar:
            notificar_evento("falha", f"Falha na criação do backup: {str(exc)[:200]}")
        raise
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        try:
            BD.gravar_execucao("backup", "ocioso", "", 0, "")
        except Exception:  # noqa: BLE001
            pass
        _liberar(dono)


# ==========================================================================
# Verificação
# ==========================================================================

def _ler_manifesto_zip(zf: zipfile.ZipFile) -> dict:
    try:
        manifesto = json.loads(zf.read(MANIFESTO).decode("utf-8"))
    except KeyError:
        raise ErroBackup("O pacote não tem o manifesto (manifesto.json): não é um backup do AtivaLICITEI.") from None
    except (ValueError, UnicodeDecodeError):
        raise ErroBackup("O manifesto do backup está corrompido.") from None
    if manifesto.get("formato") != FORMATO:
        raise ErroBackup("O arquivo não é um backup do AtivaLICITEI.")
    return manifesto


def _verificar_zip(caminho: str, rep: _Reporter = None, faixa=(0, 100)) -> list:
    """Lista de problemas (vazia = íntegro): manifesto, arquivos faltando ou inesperados e SHA-256."""
    problemas = []
    try:
        with zipfile.ZipFile(caminho) as zf:
            manifesto = _ler_manifesto_zip(zf)
            esperados = {a["caminho"]: a for a in manifesto.get("arquivos", [])}
            nomes = set(zf.namelist())
            for extra in sorted(nomes - set(esperados) - {MANIFESTO}):
                problemas.append(f"arquivo inesperado: {extra}")
            total = sum(a.get("tamanho", 0) for a in esperados.values()) or 1
            feito = 0
            for n, (nome, a) in enumerate(esperados.items(), 1):
                if rep:
                    rep.checar()
                if nome not in nomes:
                    problemas.append(f"faltando: {nome}")
                    continue
                h, tamanho = hashlib.sha256(), 0
                with zf.open(nome) as f:
                    for parte in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(parte)
                        tamanho += len(parte)
                feito += tamanho
                if h.hexdigest() != a.get("sha256") or tamanho != a.get("tamanho"):
                    problemas.append(f"SHA-256 diferente: {nome}")
                if rep:
                    rep.etapa("Verificando a integridade (SHA-256)", faixa[0] + (faixa[1] - faixa[0]) * feito / total,
                              arquivo=nome, arquivos_feitos=n, arquivos_total=len(esperados))
    except zipfile.BadZipFile:
        problemas.append("o arquivo ZIP está corrompido ou incompleto")
    except ErroBackup as exc:
        problemas.append(str(exc))
    except (zlib.error, OSError, EOFError) as exc:
        problemas.append(f"erro ao ler o pacote ({type(exc).__name__})")
    return problemas


@dataclass
class Verificacao:
    ok: bool
    mensagem: str
    manifesto: dict = None
    problemas: list = field(default_factory=list)
    cifrado: bool = False


def verificar_backup(caminho: str, senha: str = None, progresso=None, cancelar=None,
                     registrar: bool = True) -> Verificacao:
    """Confere o pacote inteiro. Backup cifrado exige a senha (autenticação AES-GCM + SHA-256 de cada arquivo)."""
    rep = _Reporter(progresso, cancelar)
    cifrado = BC.eh_cifrado(caminho)
    if not os.path.isfile(caminho):
        return Verificacao(False, "Arquivo de backup não encontrado.", cifrado=cifrado)
    tmp = None
    try:
        alvo = caminho
        if cifrado:
            if not senha:
                return Verificacao(False, "Este backup é protegido por senha. Informe a senha para verificar.",
                                   cifrado=True)
            tmp = tempfile.mkdtemp(prefix=PREFIXO_TMP)
            alvo = os.path.join(tmp, "pacote.zip")
            rep.etapa("Conferindo a autenticação AES-256-GCM", 2, verificacao="verificando")
            try:
                BC.decifrar_arquivo(caminho, alvo, senha, cancelar=cancelar,
                                    progresso=lambda f, t: rep.etapa("Conferindo a autenticação AES-256-GCM",
                                                                     2 + 38 * f / max(t, 1)))
            except BC.ErroSenha:
                return Verificacao(False, "Senha incorreta (ou o arquivo foi adulterado).", cifrado=True)
            except BC.ErroIntegridade as exc:
                v = Verificacao(False, str(exc), cifrado=True, problemas=[str(exc)])
                _registrar_verificacao(caminho, v, registrar)
                return v
        rep.etapa("Verificando a integridade (SHA-256)", 40 if cifrado else 2, verificacao="verificando")
        problemas = _verificar_zip(alvo, rep, (40 if cifrado else 2, 99))
        manifesto = None
        if not problemas:
            with zipfile.ZipFile(alvo) as zf:
                manifesto = _ler_manifesto_zip(zf)
        v = Verificacao(not problemas, "Backup íntegro: todos os arquivos conferem com o SHA-256 do manifesto."
                        if not problemas else "Falha na verificação: " + "; ".join(problemas[:5]),
                        manifesto, problemas, cifrado)
        rep.etapa("Verificação concluída", 100, verificacao="válida" if v.ok else "falhou")
        _registrar_verificacao(caminho, v, registrar)
        return v
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def _registrar_verificacao(caminho: str, v: Verificacao, registrar: bool):
    if not registrar:
        return
    try:
        b = BD.backup_por_caminho(caminho)
        if b:
            BD.atualizar_backup(b["id"], integridade="valida" if v.ok else "falha", verificado_em=BD.agora_txt())
        if not v.ok:
            notificar_evento("integridade", f"Falha na verificação de integridade do backup "
                                            f"{os.path.basename(caminho)}: {v.mensagem[:200]}")
    except Exception:  # noqa: BLE001
        pass


def ler_manifesto(caminho: str) -> dict:
    """Manifesto de um backup NÃO cifrado (para cifrados use verificar_backup com a senha)."""
    with zipfile.ZipFile(caminho) as zf:
        return _ler_manifesto_zip(zf)


# ==========================================================================
# Listagem, exclusão e retenção
# ==========================================================================

def listar_backups(destino: str = None) -> list:
    """Backups do histórico (ainda presentes) + arquivos de backup encontrados no destino sem registro
    (ex.: copiados de outro computador)."""
    destino = os.path.abspath(destino or BD.destino())
    saida, conhecidos = [], set()
    for b in BD.backups(somente_concluidos=True):
        if b["caminho"] and os.path.isfile(b["caminho"]):
            b["existe"] = True
            saida.append(b)
            conhecidos.add(os.path.normcase(os.path.abspath(b["caminho"])))
    if os.path.isdir(destino):
        for nome in os.listdir(destino):
            ab = os.path.join(destino, nome)
            if eh_arquivo_de_backup(nome) and os.path.isfile(ab) and os.path.normcase(ab) not in conhecidos:
                st = os.stat(ab)
                saida.append({"id": None, "arquivo": nome, "caminho": ab, "destino": destino,
                              "tipo": "completo" if "_Completo_" in nome else "rapido", "motivo": "externo",
                              "politica": "manual", "tamanho": st.st_size, "criptografado": int(BC.eh_cifrado(ab)),
                              "integridade": "nao_verificada", "resultado": "concluido", "existe": True,
                              "criado_em": datetime.fromtimestamp(st.st_mtime).strftime(BD.FMT), "mensagem": ""})
    saida.sort(key=lambda b: (b.get("criado_em") or "", b.get("id") or 0), reverse=True)
    return saida


def ultimo_integro(destino: str = None):
    for b in listar_backups(destino):
        if b.get("integridade") == "valida":
            return b
    return None


def excluir_backup(caminho: str) -> None:
    """Exclusão pedida pelo usuário (a interface confirma antes)."""
    if not eh_arquivo_de_backup(caminho):
        raise ErroBackup("Só arquivos de backup do AtivaLICITEI podem ser excluídos por aqui.")
    if os.path.isfile(caminho):
        os.remove(caminho)
    b = BD.backup_por_caminho(caminho)
    if b:
        BD.atualizar_backup(b["id"], excluido=1)


def aplicar_retencao(destino: str = None) -> list:
    """Mantém os N mais recentes de cada política (diário 7, semanal 4, mensal 3, outros 5 — configuráveis).
    Backups manuais nunca são removidos automaticamente, e a última cópia íntegra NUNCA é excluída."""
    limites = {"diario": BD.inteiro("reter_diario", 1, 365), "semanal": BD.inteiro("reter_semanal", 1, 260),
               "mensal": BD.inteiro("reter_mensal", 1, 120), "outros": BD.inteiro("reter_outros", 1, 100)}
    destino = os.path.abspath(destino or BD.destino())
    todos = [b for b in listar_backups(destino) if b.get("id") and _dentro(b["caminho"], destino)]
    protegido = ultimo_integro(destino)
    removidos = []
    for politica, limite in limites.items():
        grupo = [b for b in todos if b.get("politica") == politica]
        for b in grupo[limite:]:
            if protegido and b["id"] == protegido.get("id"):
                continue
            try:
                os.remove(b["caminho"])
            except OSError:
                continue
            BD.atualizar_backup(b["id"], excluido=1, mensagem=(b.get("mensagem") or "") + " Removido pela política "
                                                                                          "de retenção.")
            removidos.append(b["arquivo"])
    return removidos


def espaco_utilizado(destino: str = None) -> int:
    return sum(b.get("tamanho") or 0 for b in listar_backups(destino))


# ==========================================================================
# Agendamento (executado pelo Worker)
# ==========================================================================

def _horario() -> tuple:
    try:
        h, m = BD.validar_horario(BD.obter("horario")).split(":")
        return int(h), int(m)
    except ValueError:
        return 18, 0


def ultima_ocorrencia(agora: datetime = None) -> datetime:
    """Momento programado mais recente que já passou (base para recuperar backups perdidos com o PC desligado)."""
    agora = agora or datetime.now()
    h, m = _horario()
    freq = BD.obter("frequencia")
    base = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    if freq == "semanal":
        dia = BD.inteiro("dia_semana", 0, 6)
        base -= timedelta(days=(base.weekday() - dia) % 7)
        if base > agora:
            base -= timedelta(days=7)
        return base
    if freq == "mensal":
        dia = BD.inteiro("dia_mes", 1, 28)
        base = base.replace(day=dia)
        if base > agora:
            mes_ant = (base.replace(day=1) - timedelta(days=1))
            base = mes_ant.replace(day=dia, hour=h, minute=m)
        return base
    return base if base <= agora else base - timedelta(days=1)


def proximo_agendado(agora: datetime = None):
    if not BD.ligado("ativo"):
        return None
    agora = agora or datetime.now()
    ult = ultima_ocorrencia(agora)
    if deve_executar(agora):
        return agora                       # atrasado: roda na próxima verificação do Worker
    freq = BD.obter("frequencia")
    if freq == "semanal":
        return ult + timedelta(days=7)
    if freq == "mensal":
        prox = (ult.replace(day=1) + timedelta(days=32)).replace(day=ult.day)
        return prox
    return ult + timedelta(days=1)


def deve_executar(agora: datetime = None) -> bool:
    if not BD.ligado("ativo"):
        return False
    agora = agora or datetime.now()
    ult = ultima_ocorrencia(agora)
    feito = BD.ultimo("concluido", "agendado")
    if feito and feito["criado_em"] >= BD.agora_txt(ult):
        return False
    falha = BD.ultimo("falha", "agendado")      # após uma falha, nova tentativa só depois de 1 hora
    if falha and falha["criado_em"] >= BD.agora_txt(max(ult, agora - timedelta(hours=1))):
        return False
    return True


def senha_agendada():
    if not BD.ligado("criptografar_agendado"):
        return None
    try:
        import segredos
        return segredos.obter(BD.SEGREDO_SENHA)
    except Exception:  # noqa: BLE001
        return None


def senha_agendada_definida() -> bool:
    try:
        import credenciais
        return credenciais.existe(BD.SEGREDO_SENHA)
    except Exception:  # noqa: BLE001
        return False


def executar_agendado(agora: datetime = None, cancelar=None):
    """Chamado periodicamente pelo Worker. Retorna o registro do backup feito ou None."""
    if not deve_executar(agora):
        return None
    senha = senha_agendada()
    if BD.ligado("criptografar_agendado") and not senha:
        BD.registrar_backup({"tipo": BD.obter("tipo_agendado"), "motivo": "agendado",
                             "politica": BD.obter("frequencia"), "resultado": "falha",
                             "mensagem": "Backup automático protegido por senha, mas a senha não está no cofre de "
                                         "credenciais. Defina-a em Backup e Restauração.",
                             "versao_app": versao_app()})
        notificar_evento("falha", "Backup automático não realizado: a senha dos backups automáticos não foi definida.")
        return None
    try:
        return criar_backup(BD.obter("tipo_agendado") or "rapido", senha=senha,
                            exportar_credenciais=bool(senha) and BD.ligado("exportar_credenciais"),
                            motivo="agendado", politica=BD.obter("frequencia") or "diario", cancelar=cancelar)
    except (ErroBackup, OSError, Cancelado):
        return None


# ==========================================================================
# Situação (cartões da Central) e notificações
# ==========================================================================

def situacao(agora: datetime = None) -> dict:
    agora = agora or datetime.now()
    lista = listar_backups()
    ultimo_ok = next((b for b in lista if b.get("resultado") == "concluido"), None)
    ult_registro = (BD.backups(limite=1) or [None])[0]
    dias = BD.inteiro("alerta_dias", 1, 365)
    if not ultimo_ok:
        estado, cor = "Sem backup", "alerta"
    elif ult_registro and ult_registro["resultado"] == "falha":
        estado, cor = "Falha no último backup", "erro"
    elif ultimo_ok.get("integridade") == "falha":
        estado, cor = "Falha na integridade", "erro"
    elif ultimo_ok["criado_em"] < BD.agora_txt(agora - timedelta(days=dias)):
        estado, cor = "Desatualizado", "alerta"
    elif ultimo_ok.get("integridade") == "valida":
        estado, cor = "Íntegro", "ok"
    else:
        estado, cor = "Não verificado", "alerta"
    try:
        validar_destino(BD.destino(), criar_padrao=True)
        destino_ok, destino_msg = True, ""
    except ErroDestino as exc:
        destino_ok, destino_msg = False, str(exc)
    return {"ultimo": ultimo_ok, "estado": estado, "cor": cor, "quantidade": len(lista),
            "espaco": sum(b.get("tamanho") or 0 for b in lista), "proximo": proximo_agendado(agora),
            "destino": BD.destino(), "destino_ok": destino_ok, "destino_msg": destino_msg,
            "protegido": bool(ultimo_ok and ultimo_ok.get("criptografado")), "pendente": deve_executar(agora)}


def desatualizado(agora: datetime = None) -> bool:
    s = situacao(agora)
    return s["estado"] in ("Sem backup", "Desatualizado", "Falha no último backup", "Falha na integridade")


def notificar_evento(evento: str, texto: str) -> int:
    """WhatsApp (somente destinatários autorizados, quando habilitado). Retorna quantos foram enfileirados."""
    if not BD.ligado("notificar_whatsapp"):
        return 0
    try:
        import whatsapp_dados as WD
        n = 0
        chave_base = WD.chave_dedup("backup", evento, texto, datetime.now().strftime("%Y-%m-%d %H"))
        for d in WD.destinatarios_alertas():
            mid, _ = WD.enfileirar_texto(d["numero"], f"AtivaLICITEI · Backup\n{texto}", origem="backup",
                                         chave=WD.chave_dedup(chave_base, d["numero"]))
            n += 1 if mid else 0
        return n
    except Exception:  # noqa: BLE001 - notificação nunca derruba o backup
        return 0


# ==========================================================================
# Linha de comando (instalar.bat)
# ==========================================================================

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--antes-atualizacao" in argv:
        if not os.path.isfile(database._caminho):
            print("Nenhum banco encontrado: nada a proteger antes da atualização.")
            return 0
        try:
            database.inicializar()
            if not BD.ligado("antes_atualizar"):
                print("Backup antes de atualizar desativado em Backup e Restauração.")
                return 0
            r = criar_backup("rapido", motivo="atualizacao", politica="outros", notificar=False)
            print(f"Backup antes da atualização: {r['caminho']}")
        except Exception as exc:  # noqa: BLE001 - a instalação continua; o banco também tem backup por migração
            print(f"Aviso: não foi possível criar o backup antes da atualização ({exc}).")
        finally:
            database.fechar()
        return 0
    print("Uso: python backup_manager.py --antes-atualizacao")
    return 2


if __name__ == "__main__":
    sys.exit(main())
