"""
backup_restore.py - Backup e migração do AtivaLICITEI: IMPORTAÇÃO (sem interface).

Usado pela aba Configurações › Backup e migração (backup_ui.py), em uma thread:

1. preparar(caminho, senha)  -> decifra (se protegido) e extrai para uma pasta TEMPORÁRIA, recusando caminhos
   absolutos, "..", unidades, links simbólicos, arquivos fora do manifesto e tamanhos/SHA-256 divergentes.
   Nada do sistema é alterado.
2. compatibilidade(manifesto) -> bloqueios (formato, banco mais novo que o programa) e avisos.
3. importar(pacote, ...) -> para o Worker, guarda uma cópia do banco atual (reversão), ajusta o banco do pacote
   (cofre de credenciais de outro computador, travas, histórico), grava-o no banco em uso pela API de backup do
   SQLite (transação), copia exportações e documentos do Radar, valida e importa as credenciais exportadas
   (re-cifradas com a chave deste computador). Qualquer falha depois do ponto sem retorno recoloca o banco e os
   arquivos anteriores.
4. descartar(pacote) -> apaga a pasta temporária.

Depois de importar, o programa precisa ser reiniciado (a interface faz isso).
"""

import hashlib
import os
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime

import backup_crypto as BC
import backup_manager as BM
import database

PREFIXOS_PERMITIDOS = ("dados/", "credenciais/", "arquivos/")
#: tabelas que continuam com o conteúdo ATUAL (histórico contínuo deste computador)
TABELAS_PRESERVADAS = ("backup_historico",)
LIMITE_ARQUIVO = 8 * 1024 ** 3           # 8 GiB por arquivo (proteção contra "zip bomb")


class ErroRestauracao(Exception):
    """Importação recusada ou interrompida com o sistema preservado."""


class ErroCompatibilidade(ErroRestauracao):
    pass


Cancelado = BC.Cancelado


@dataclass
class Pacote:
    origem: str
    pasta: str
    manifesto: dict
    cifrado: bool = False
    senha: str = field(default=None, repr=False)     # só em memória (credenciais exportadas)
    pasta_temp: str = ""

    @property
    def banco(self) -> str:
        return os.path.join(self.pasta, *BM.ARQ_BANCO.split("/"))

    @property
    def credenciais(self):
        c = os.path.join(self.pasta, *BM.ARQ_CREDENCIAIS.split("/"))
        return c if os.path.isfile(c) else None

    def arquivos(self, prefixo: str) -> list:
        return [a["caminho"] for a in self.manifesto.get("arquivos", []) if a["caminho"].startswith(prefixo)]


# ==========================================================================
# Extração segura
# ==========================================================================

def nome_seguro(nome: str) -> bool:
    """Somente caminhos relativos simples, com barras normais, dentro das pastas esperadas do pacote."""
    if not nome or "\\" in nome or "\x00" in nome or ":" in nome or nome.startswith("/"):
        return False
    if any(p in ("", ".", "..") for p in nome.split("/")):
        return False
    return nome == BM.MANIFESTO or nome.startswith(PREFIXOS_PERMITIDOS)


def _eh_link(info: zipfile.ZipInfo) -> bool:
    modo = info.external_attr >> 16
    return stat.S_ISLNK(modo) if modo else False


def extrair_seguro(zip_caminho: str, pasta: str, rep=None, faixa=(40, 90)) -> dict:
    """Extrai SOMENTE o que está no manifesto, conferindo tamanho e SHA-256 enquanto grava. Devolve o manifesto."""
    raiz = os.path.realpath(pasta)
    try:
        zf = zipfile.ZipFile(zip_caminho)
    except (zipfile.BadZipFile, OSError):
        raise ErroRestauracao("O arquivo não é um backup do AtivaLICITEI (ZIP inválido ou corrompido).") from None
    with zf:
        infos = zf.infolist()
        for info in infos:
            if not nome_seguro(info.filename.rstrip("/") if info.is_dir() else info.filename):
                raise ErroRestauracao(f"O pacote contém um caminho não permitido: {info.filename!r}")
            if _eh_link(info):
                raise ErroRestauracao(f"O pacote contém um link simbólico (não permitido): {info.filename!r}")
        try:
            manifesto = BM.ler_manifesto_zip(zf)
        except BM.ErroBackup as exc:
            raise ErroRestauracao(str(exc)) from None
        if manifesto.get("formato") != BM.FORMATO:
            raise ErroRestauracao("Este arquivo não é um backup do AtivaLICITEI.")
        esperados = {a["caminho"]: a for a in manifesto.get("arquivos", [])}
        for nome in esperados:
            if not nome_seguro(nome) or nome == BM.MANIFESTO:
                raise ErroRestauracao(f"O manifesto contém um caminho não permitido: {nome!r}")
        por_nome = {i.filename: i for i in infos if not i.is_dir()}
        inesperados = set(por_nome) - set(esperados) - {BM.MANIFESTO}
        if inesperados:
            raise ErroRestauracao("O pacote contém arquivos que não estão no manifesto: "
                                  + ", ".join(sorted(inesperados)[:5]))
        total = sum(a.get("tamanho", 0) for a in esperados.values()) or 1
        feito = 0
        for nome, a in esperados.items():
            if rep:
                rep.checar()
            info = por_nome.get(nome)
            if info is None:
                raise ErroRestauracao(f"Arquivo do manifesto ausente no pacote: {nome}")
            if info.file_size != a.get("tamanho") or info.file_size > LIMITE_ARQUIVO:
                raise ErroRestauracao(f"Tamanho divergente do manifesto: {nome}")
            alvo = os.path.realpath(os.path.join(raiz, *nome.split("/")))
            if os.path.commonpath([alvo, raiz]) != raiz:
                raise ErroRestauracao(f"Caminho fora da pasta temporária: {nome}")
            os.makedirs(os.path.dirname(alvo), exist_ok=True)
            h, tamanho = hashlib.sha256(), 0
            with zf.open(info) as fi, open(alvo, "xb") as fo:
                for parte in iter(lambda: fi.read(1024 * 1024), b""):
                    tamanho += len(parte)
                    if tamanho > a["tamanho"]:
                        raise ErroRestauracao(f"Conteúdo maior que o declarado: {nome}")
                    h.update(parte)
                    fo.write(parte)
            if h.hexdigest() != a.get("sha256") or tamanho != a["tamanho"]:
                raise ErroRestauracao(f"SHA-256 diferente do manifesto: {nome}")
            feito += tamanho
            if rep:
                rep.etapa("Conferindo e extraindo para uma pasta temporária",
                          faixa[0] + (faixa[1] - faixa[0]) * feito / total, nome)
    return manifesto


def preparar(caminho: str, senha: str = None, progresso=None, cancelar=None) -> Pacote:
    """Abre e confere o backup numa pasta temporária. Nada do sistema é alterado."""
    rep = BM.Reporter(progresso, cancelar)
    if not os.path.isfile(caminho):
        raise ErroRestauracao("Arquivo de backup não encontrado.")
    if BM.eh_banco_sqlite(caminho):
        return _preparar_sqlite(caminho, rep)
    cifrado = BC.eh_cifrado(caminho)
    if cifrado and not senha:
        raise BC.ErroSenha("Este backup é protegido por senha. Informe a senha usada na exportação.")
    pasta = tempfile.mkdtemp(prefix=BM.PREFIXO_TMP + "importacao_")
    try:
        alvo = caminho
        if cifrado:
            alvo = os.path.join(pasta, "_pacote.zip")
            rep.etapa("Conferindo a senha e decifrando (AES-256-GCM)", 2)
            BC.decifrar_arquivo(caminho, alvo, senha, cancelar=cancelar,
                                progresso=lambda f, t: rep.etapa("Decifrando o pacote", 2 + 33 * f / max(t, 1)))
        rep.etapa("Conferindo a integridade (SHA-256)", 36)
        conteudo = os.path.join(pasta, "conteudo")
        os.makedirs(conteudo)
        manifesto = extrair_seguro(alvo, conteudo, rep, (36, 92))
        if alvo != caminho:
            os.remove(alvo)
        p = Pacote(caminho, conteudo, manifesto, cifrado, senha, pasta)
        if not os.path.isfile(p.banco):
            raise ErroRestauracao("O pacote não contém o banco de dados.")
        con = sqlite3.connect(f"file:{p.banco}?mode=ro", uri=True)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
        if ok != "ok":
            raise ErroRestauracao(f"O banco de dados do backup está danificado: {ok}")
        rep.etapa("Backup conferido e pronto para importar", 100)
        return p
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        raise


def _preparar_sqlite(caminho: str, rep) -> Pacote:
    """Cópia simples do banco (.sqlite3/.db, ex.: "Cópia rápida do banco" ou cópia antes de migração): vira um
    pacote só com o banco, sem arquivos nem credenciais."""
    from pathlib import Path
    pasta = tempfile.mkdtemp(prefix=BM.PREFIXO_TMP + "importacao_")
    try:
        conteudo = os.path.join(pasta, "conteudo")
        destino = os.path.join(conteudo, *BM.ARQ_BANCO.split("/"))
        os.makedirs(os.path.dirname(destino))
        rep.etapa("Copiando o banco de dados", 10)
        try:
            versao = BM.copiar_banco(destino, origem=Path(os.path.abspath(caminho)).as_uri() + "?mode=ro")
        except (sqlite3.Error, BM.ErroBackup) as exc:
            raise ErroRestauracao(f"A cópia do banco está danificada ou não é do AtivaLICITEI: {exc}") from None
        con = sqlite3.connect(f"file:{destino}?mode=ro", uri=True)
        try:
            tem_config = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='configuracoes'"
                                     ).fetchone()
        finally:
            con.close()
        if not tem_config:
            raise ErroRestauracao("Este arquivo SQLite não é um banco do AtivaLICITEI.")
        manifesto = {"formato": BM.FORMATO, "versao_formato": BM.VERSAO_FORMATO, "finalidade": "copia_banco",
                     "criado_em": datetime.fromtimestamp(os.path.getmtime(caminho)).strftime(BM.FMT),
                     "versao_app": "", "versao_banco": versao, "computador": "", "credenciais": 0,
                     "conteudo": BM.resumo_banco(destino),
                     "arquivos": [{"caminho": BM.ARQ_BANCO, "tamanho": os.path.getsize(destino),
                                   "sha256": BM.sha256_arquivo(destino)}]}
        manifesto["total_bytes"] = manifesto["arquivos"][0]["tamanho"]
        rep.etapa("Cópia do banco conferida e pronta para importar", 100)
        return Pacote(caminho, conteudo, manifesto, False, None, pasta)
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        raise


def descartar(pacote) -> None:
    if pacote is not None:
        shutil.rmtree(pacote.pasta_temp or pacote.pasta, ignore_errors=True)


# ==========================================================================
# Compatibilidade e resumo
# ==========================================================================

def compatibilidade(manifesto: dict) -> dict:
    """{"bloqueios": [...], "avisos": [...]}. Bloqueios impedem a importação."""
    bloqueios, avisos = [], []
    if manifesto.get("formato") != BM.FORMATO:
        bloqueios.append("O arquivo não é um backup do AtivaLICITEI.")
    if int(manifesto.get("versao_formato") or 0) > BM.VERSAO_FORMATO:
        bloqueios.append("O backup foi criado por uma versão mais nova do AtivaLICITEI. Atualize o programa neste "
                         "computador antes de importar.")
    vb, atual = int(manifesto.get("versao_banco") or 0), database.VERSAO_ATUAL
    if vb > atual:
        bloqueios.append(f"O banco do backup é da versão {vb} e este programa usa a versão {atual}. Instale neste "
                         f"computador a mesma versão do AtivaLICITEI (ou mais nova) e importe de novo.")
    elif vb < atual:
        avisos.append(f"O banco do backup (versão {vb}) será atualizado para a versão {atual} ao reiniciar, sem perda "
                      "de dados.")
    if manifesto.get("computador") and manifesto.get("computador") != BM.computador():
        avisos.append(f"O backup veio de outro computador ({manifesto.get('computador')}). As credenciais do cofre "
                      "de lá não funcionam aqui: elas serão trazidas da exportação protegida por senha, se houver; "
                      "senão, cadastre-as de novo em Configurações › Segurança e Credenciais.")
    if not manifesto.get("credenciais"):
        avisos.append("Este backup não traz credenciais (chaves de API). Cadastre-as de novo depois de importar.")
    avisos.append("TODOS os dados atuais deste computador serão substituídos pelos do backup (antes, uma cópia do "
                  "banco atual é guardada na pasta de backups).")
    return {"bloqueios": bloqueios, "avisos": avisos}


def informacoes(pacote: Pacote) -> dict:
    m = pacote.manifesto
    return {"arquivo": os.path.basename(pacote.origem), "criado_em": m.get("criado_em", ""),
            "versao_app": m.get("versao_app", ""), "versao_banco": m.get("versao_banco"),
            "computador": m.get("computador", ""), "arquivos": len(m.get("arquivos", [])),
            "documentos": len(pacote.arquivos("arquivos/")), "tamanho": m.get("total_bytes", 0),
            "criptografado": pacote.cifrado, "credenciais": int(m.get("credenciais") or 0),
            "conteudo": m.get("conteudo") or BM.resumo_banco(pacote.banco)}


# ==========================================================================
# Ajustes do banco do pacote (antes de gravar no banco em uso)
# ==========================================================================

def _cofre_legivel_aqui(con) -> bool:
    """True se a chave mestra do cofre do backup pode ser aberta NESTE computador/usuário e decifra as
    credenciais (mesma máquina). Em outro computador a DPAPI não abre a chave: o cofre é descartado."""
    import credenciais as C
    try:
        linhas = con.execute("SELECT versao, chave_protegida, metodo_protecao FROM credenciais_chave_mestra").fetchall()
        creds = con.execute("SELECT provedor, nome_credencial, valor_criptografado, metodo_criptografia, "
                            "versao_criptografia FROM credenciais_api").fetchall()
    except sqlite3.Error:
        return True                      # banco antigo, sem cofre
    chaves = {}
    for versao, blob, metodo in linhas:
        try:
            chaves[int(versao)] = C._abrir_mestra(bytes(blob), metodo)
        except Exception:  # noqa: BLE001 - DPAPI de outro computador, chave local ausente…
            return False
    for provedor, nome, blob, metodo, versao in creds:
        blob = bytes(blob)
        try:
            if metodo == "dpapi":
                if not C._windows():
                    return False
                C._dpapi(blob, False, C._aad(provedor, nome, 0))
                continue
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            chave = chaves.get(int(versao))
            if chave is None or not blob.startswith(C.CABECALHO):
                return False
            AESGCM(chave).decrypt(blob[4:16], blob[16:], C._aad(provedor, nome, int(versao)))
        except Exception:  # noqa: BLE001
            return False
    return True


def ajustar_banco_pacote(caminho: str) -> dict:
    """Prepara o banco extraído (na pasta temporária) para este computador. Devolve o que foi ajustado."""
    r = {"cofre_descartado": 0}
    con = sqlite3.connect(caminho, timeout=30)
    try:
        tabelas = {x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with con:
            if "travas" in tabelas:
                con.execute("DELETE FROM travas")
            if "worker_estado" in tabelas:
                con.execute("UPDATE worker_estado SET status = 'parado', parar = 0")
        if "credenciais_api" in tabelas and not _cofre_legivel_aqui(con):
            with con:
                r["cofre_descartado"] = con.execute("SELECT COUNT(*) FROM credenciais_api").fetchone()[0]
                con.execute("DELETE FROM credenciais_api")
                con.execute("DELETE FROM credenciais_chave_mestra")
                if "credenciais_eventos" in tabelas:
                    con.execute("INSERT INTO credenciais_eventos (acao, detalhe) VALUES ('importacao', ?)",
                                ("cofre de outro computador descartado na importação do backup "
                                 f"({r['cofre_descartado']} credenciais)",))
        # documentos do Radar passam a ficar na pasta padrão deste computador
        if "radar_configuracoes" in tabelas:
            with con:
                con.execute("DELETE FROM radar_configuracoes WHERE chave = 'pasta_documentos'")
    finally:
        con.close()
    return r


def _corrigir_caminhos_documentos(caminho_banco: str, pastas_origem: dict) -> int:
    """radar_documentos.arquivo_local aponta para a pasta do computador antigo: troca pelo caminho novo."""
    antiga = (pastas_origem or {}).get("documentos_radar")
    if not antiga:
        return 0
    nova = BM.pasta_padrao("documentos_radar")
    con = sqlite3.connect(caminho_banco, timeout=30)
    n = 0
    try:
        try:
            linhas = con.execute("SELECT id, arquivo_local FROM radar_documentos WHERE arquivo_local <> ''").fetchall()
        except sqlite3.Error:
            return 0
        ant = antiga.replace("\\", "/").rstrip("/").lower() + "/"
        with con:
            for i, local in linhas:
                normal = local.replace("\\", "/")
                if normal.lower().startswith(ant):
                    rel = normal[len(ant):]
                    novo = os.path.join(nova, *rel.split("/"))
                    con.execute("UPDATE radar_documentos SET arquivo_local = ? WHERE id = ?",
                                (novo if os.path.isfile(novo) else "", i))
                    n += 1
                elif not os.path.isfile(local):
                    con.execute("UPDATE radar_documentos SET arquivo_local = '' WHERE id = ?", (i,))
                    n += 1
    finally:
        con.close()
    return n


def _preservar_historico(caminho: str, anterior: str) -> None:
    if not (anterior and os.path.isfile(anterior)):
        return
    con = sqlite3.connect(caminho, timeout=30)
    try:
        con.execute("ATTACH DATABASE ? AS ant", (anterior,))
        try:
            tab = {r[0] for r in con.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
            ant = {r[0] for r in con.execute("SELECT name FROM ant.sqlite_master WHERE type='table'")}
            with con:
                for t in TABELAS_PRESERVADAS:
                    if t in tab and t in ant:
                        cols = [r[1] for r in con.execute(f"PRAGMA main.table_info({t})")]
                        cols_ant = {r[1] for r in con.execute(f"PRAGMA ant.table_info({t})")}
                        comuns = ", ".join(c for c in cols if c in cols_ant)
                        con.execute(f"DELETE FROM main.{t}")
                        con.execute(f"INSERT INTO main.{t} ({comuns}) SELECT {comuns} FROM ant.{t}")
        finally:
            con.execute("DETACH DATABASE ant")
    finally:
        con.close()


# ==========================================================================
# Importação
# ==========================================================================

def _parar_worker(espera_s: float) -> bool:
    """Pede a parada do Worker e espera. Retorna True se ele estava ativo."""
    try:
        import automacao_dados as A
        import worker_controle
        if not A.worker_ativo():
            return False
    except Exception:  # noqa: BLE001
        return False
    worker_controle.parar()
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        if A.estado_worker().get("status") not in ("executando", "iniciando"):
            return True
        time.sleep(0.5)
    raise ErroRestauracao("O Worker não parou a tempo. Feche o Worker (Configurações › Automações e Worker) e "
                          "tente novamente; nada foi alterado.")


def _copiar_sqlite(origem: str, destino: str) -> None:
    """API de backup do SQLite: a cópia para o banco em uso é uma transação (falha = banco inalterado)."""
    o = sqlite3.connect(origem, timeout=30)
    d = sqlite3.connect(destino, timeout=30)
    try:
        d.execute("PRAGMA busy_timeout = 30000")
        o.backup(d, pages=0)
    finally:
        d.close()
        o.close()


def _validar_banco(caminho: str) -> int:
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=30)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise ErroRestauracao(f"O banco importado não passou na verificação de integridade: {ok}")
        versao = con.execute("PRAGMA user_version").fetchone()[0]
        con.execute("SELECT COUNT(*) FROM configuracoes").fetchone()
    finally:
        con.close()
    if versao > database.VERSAO_ATUAL:
        raise ErroRestauracao(f"O banco importado (versão {versao}) é mais novo que o programa.")
    return versao


def _substituir(tmp: str, alvo: str, tentativas: int = 6, espera_s: float = 0.5) -> None:
    """os.replace com novas tentativas: no Windows o destino pode estar momentaneamente bloqueado (antivírus,
    indexação, visualizador de PDF aberto) ou marcado como somente leitura (WinError 5 - Acesso negado)."""
    for n in range(tentativas):
        try:
            if os.path.exists(alvo):
                os.chmod(alvo, stat.S_IREAD | stat.S_IWRITE)
            os.replace(tmp, alvo)
            return
        except PermissionError:
            if n == tentativas - 1:
                raise
            time.sleep(espera_s)


def _copiar_arquivos(pacote: Pacote, reversao: str, rep, faixa, avisos: list = None) -> list:
    """Copia arquivos/<grupo>/… para as pastas padrão deste computador. Cada arquivo substituído vai antes para
    `reversao`. Arquivos iguais (mesmo SHA-256) são mantidos; um arquivo em uso que o Windows não deixa substituir
    é mantido como está e vira aviso (documentos não impedem a importação dos dados).
    Devolve [(destino, cópia_anterior_ou_None)] para desfazer."""
    feitos = []
    avisos = avisos if avisos is not None else []
    hashes = {a["caminho"]: a.get("sha256") for a in pacote.manifesto.get("arquivos", [])}
    nomes = pacote.arquivos("arquivos/")
    em_uso = []
    for n, nome in enumerate(nomes, 1):
        partes = nome.split("/")
        grupo, rel = partes[1], partes[2:]
        if grupo not in BM.PASTAS_ARQUIVOS or not rel:
            continue
        raiz = os.path.realpath(BM.pasta_padrao(grupo))
        os.makedirs(raiz, exist_ok=True)
        alvo = os.path.realpath(os.path.join(raiz, *rel))
        if os.path.commonpath([alvo, raiz]) != raiz or os.path.islink(alvo):
            raise ErroRestauracao(f"Destino não permitido: {'/'.join(rel)}")
        os.makedirs(os.path.dirname(alvo), exist_ok=True)
        rep.etapa("Copiando relatórios e documentos", faixa[0] + (faixa[1] - faixa[0]) * n / max(len(nomes), 1),
                  "/".join(rel))
        copia = None
        if os.path.exists(alvo):
            try:
                if hashes.get(nome) and BM.sha256_arquivo(alvo) == hashes[nome]:
                    continue                                  # já é o mesmo arquivo (ex.: importação repetida)
                copia = os.path.join(reversao, grupo, *rel)
                os.makedirs(os.path.dirname(copia), exist_ok=True)
                shutil.copy2(alvo, copia)
            except PermissionError:
                em_uso.append("/".join(rel))
                continue
        tmp = alvo + ".importando"
        shutil.copy2(os.path.join(pacote.pasta, *partes), tmp)
        try:
            _substituir(tmp, alvo)
        except PermissionError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            em_uso.append("/".join(rel))
            continue
        feitos.append((alvo, copia))
    if em_uso:
        avisos.append(f"{len(em_uso)} documento(s) em uso no Windows não foram substituídos e ficaram como estavam "
                      f"(feche o arquivo e importe de novo se precisar): " + ", ".join(em_uso[:3])
                      + ("…" if len(em_uso) > 3 else ""))
    return feitos


def _desfazer_arquivos(feitos: list) -> None:
    for alvo, copia in reversed(feitos):
        try:
            if copia and os.path.isfile(copia):
                shutil.copy2(copia, alvo)
            elif os.path.isfile(alvo):
                os.remove(alvo)
        except OSError:
            pass


def importar(pacote: Pacote, *, importar_credenciais: bool = True, importar_arquivos: bool = True,
             progresso=None, cancelar=None, espera_worker_s: float = 60.0) -> dict:
    """Substitui os dados deste computador pelos do pacote. Devolve o registro. Em falha depois do ponto sem
    retorno, o banco e os arquivos anteriores são recolocados e ErroRestauracao é levantado."""
    rep = BM.Reporter(progresso, cancelar)
    comp = compatibilidade(pacote.manifesto)
    if comp["bloqueios"]:
        raise ErroCompatibilidade(" ".join(comp["bloqueios"]))
    inicio = time.monotonic()
    registro = {"operacao": "importacao", "arquivo": os.path.basename(pacote.origem), "caminho": pacote.origem,
                "versao_app": pacote.manifesto.get("versao_app", ""),
                "versao_banco": pacote.manifesto.get("versao_banco"),
                "computador": pacote.manifesto.get("computador", ""), "criptografado": 1 if pacote.cifrado else 0,
                "avisos": []}
    quem = BM.dono()
    caminho_banco = database.caminho_banco()
    anterior, feitos, reversao, trava = None, [], None, False
    try:
        rep.etapa("Interrompendo o Worker e as operações em segundo plano", 2)
        if not BM.adquirir_trava(quem):
            raise BM.EmAndamento("Há um backup ou importação em andamento. Aguarde e tente novamente.")
        trava = True
        registro["worker_estava_ativo"] = _parar_worker(espera_worker_s)
        rep.checar()

        rep.etapa("Preparando o banco do backup para este computador", 10)
        ajuste = ajustar_banco_pacote(pacote.banco)
        if ajuste["cofre_descartado"]:
            registro["avisos"].append(f"{ajuste['cofre_descartado']} credenciais do cofre do outro computador não "
                                      "podem ser lidas aqui e foram descartadas.")
        rep.checar()

        # ponto sem retorno: daqui em diante não há cancelamento, só conclusão ou reversão
        rep.p.cancelavel = False
        rep.etapa("Guardando uma cópia do banco atual (para reverter)", 20)
        os.makedirs(database.BACKUP_DIR, exist_ok=True)
        anterior = os.path.join(database.BACKUP_DIR,
                                f"ativalicitei_{datetime.now():%Y%m%d_%H%M%S}_antes_importacao.db")
        _copiar_sqlite(caminho_banco, anterior)
        registro["copia_anterior"] = anterior
        _preservar_historico(pacote.banco, anterior)

        if importar_arquivos and pacote.arquivos("arquivos/"):
            reversao = tempfile.mkdtemp(prefix=BM.PREFIXO_TMP + "reversao_", dir=database.BACKUP_DIR)
            feitos = _copiar_arquivos(pacote, reversao, rep, (25, 60), registro["avisos"])
        _corrigir_caminhos_documentos(pacote.banco, pacote.manifesto.get("pastas_origem"))

        rep.etapa("Gravando o banco de dados (transação do SQLite)", 65, BM.ARQ_BANCO)
        _copiar_sqlite(pacote.banco, caminho_banco)
        rep.etapa("Validando o banco importado", 80)
        _validar_banco(caminho_banco)

        importadas = 0
        try:
            import credenciais
            credenciais.esquecer_chave_em_memoria()       # chave mestra do banco anterior não vale mais
        except Exception:  # noqa: BLE001
            credenciais = None
        if importar_credenciais and pacote.credenciais and pacote.senha and credenciais is not None:
            rep.etapa("Importando as credenciais (re-cifradas neste computador)", 90)
            try:
                importadas = credenciais.importar(credenciais.ler_exportacao(pacote.credenciais, pacote.senha))
            except Exception as exc:  # noqa: BLE001 - credenciais podem ser recadastradas; não desfaz os dados
                registro["avisos"].append(f"Credenciais não importadas: {exc}")
        registro["credenciais"] = importadas
        rep.etapa("Reaplicando preferências deste computador", 96)
        _reaplicar_worker(registro)
        if reversao:
            shutil.rmtree(reversao, ignore_errors=True)
        registro.update(resultado="concluido", arquivos=len(feitos), avisos=registro["avisos"] + comp["avisos"][:-1],
                        duracao_s=round(time.monotonic() - inicio, 1),
                        mensagem="Importação concluída. Reinicie o AtivaLICITEI.")
        BM.registrar(**{**registro, "mensagem": registro["mensagem"] + (" " + " ".join(registro["avisos"])
                                                                         if registro["avisos"] else "")})
        rep.etapa("Importação concluída", 100)
        return registro
    except Cancelado:
        BM.registrar(**registro, resultado="cancelado", mensagem="Cancelada antes de alterar o sistema.")
        raise
    except Exception as exc:
        revertido = _reverter(anterior, caminho_banco, feitos, reversao) if anterior else True
        msg = f"{type(exc).__name__}: {exc}"[:400]
        if anterior:
            msg += (" Os dados anteriores foram recolocados." if revertido else
                    f" ATENÇÃO: a reversão automática falhou; a cópia anterior está em {anterior}.")
        BM.registrar(**registro, resultado="falha", mensagem=msg)
        if isinstance(exc, (ErroRestauracao, BM.EmAndamento)) and not anterior:
            raise
        raise ErroRestauracao(msg) from exc
    finally:
        if trava:
            BM.liberar_trava(quem)


def _reaplicar_worker(registro: dict) -> None:
    """A inicialização automática do Worker é uma entrada do Windows (não vai no banco): recria aqui, com o caminho
    deste computador, se estava ligada no backup."""
    try:
        import automacao_dados as A
        if A.obter("worker_autoiniciar") != "1" or os.name != "nt":
            return
        import worker_controle
        worker_controle.definir_autoiniciar(True)
        registro["worker_autoiniciar"] = True
    except Exception as exc:  # noqa: BLE001 - preferência auxiliar
        registro["avisos"].append(f"Ligue de novo a inicialização automática do Worker em Automações ({exc}).")


def _reverter(anterior: str, caminho_banco: str, feitos: list, reversao: str) -> bool:
    ok = True
    _desfazer_arquivos(feitos)
    try:
        _copiar_sqlite(anterior, caminho_banco)
    except sqlite3.Error:
        ok = False
    if reversao:
        shutil.rmtree(reversao, ignore_errors=True)
    try:
        import credenciais
        credenciais.esquecer_chave_em_memoria()
    except Exception:  # noqa: BLE001
        pass
    return ok
