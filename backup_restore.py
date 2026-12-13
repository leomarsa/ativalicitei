"""
backup_restore.py - Restauração segura de backups do AtivaLICITEI (v3.5).

Sem interface: o assistente da Central de Backup (backup_ui.AssistenteRestauracao) chama, em uma thread:

1. preparar(caminho, senha)  -> decifra (se protegido) e extrai para uma pasta TEMPORÁRIA, recusando caminhos
   absolutos, "..", unidades, links simbólicos, arquivos fora do manifesto e tamanhos/SHA-256 divergentes;
2. compatibilidade(manifesto, modo) -> bloqueios e avisos (formato, versão do banco, versão do programa);
3. restaurar(pacote, modo, ...) -> backup preventivo, parada do Worker, cópia do banco pela API de backup do
   SQLite (transação: nunca fica meio restaurado), cópia dos arquivos (modo completo) com pasta de reversão,
   validação (integrity_check, versão) e REVERSÃO automática se algo falhar depois do ponto sem retorno;
4. descartar(pacote) -> apaga a pasta temporária.

Depois de restaurar, o programa precisa ser reiniciado (a interface faz isso)."""

import hashlib
import json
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
import backup_dados as BD
import backup_manager as BM
import database

MODOS = (("rapido", "Restauração rápida (somente dados)"), ("completo", "Restauração completa (dados e programa)"))
NOME_MODO = dict(MODOS)
PREFIXOS_PERMITIDOS = ("dados/", "credenciais/", "aplicacao/", "appdata/", "ambiente/")
#: tabelas que continuam com o conteúdo ATUAL depois da restauração (histórico contínuo, sem travas antigas)
TABELAS_PRESERVADAS = ("backup_historico", "restauracao_historico", "backup_config")
LIMITE_ARQUIVO = 8 * 1024 ** 3           # 8 GiB por arquivo (proteção contra "zip bomb")


class ErroRestauracao(Exception):
    """Restauração recusada ou interrompida com o sistema preservado."""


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

    @property
    def banco(self) -> str:
        return os.path.join(self.pasta, *BM.ARQ_BANCO.split("/"))

    @property
    def credenciais(self) -> str:
        c = os.path.join(self.pasta, "credenciais", "credenciais_exportadas.json")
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
    partes = nome.split("/")
    if any(p in ("", ".", "..") for p in partes):
        return False
    return nome == BM.MANIFESTO or nome.startswith(PREFIXOS_PERMITIDOS)


def _eh_link(info: zipfile.ZipInfo) -> bool:
    modo = info.external_attr >> 16
    return stat.S_ISLNK(modo) if modo else False


def extrair_seguro(zip_caminho: str, pasta: str, rep=None, faixa=(40, 75)) -> dict:
    """Extrai SOMENTE o que está no manifesto, conferindo tamanho e SHA-256 enquanto grava. Devolve o manifesto."""
    raiz = os.path.realpath(pasta)
    with zipfile.ZipFile(zip_caminho) as zf:
        infos = zf.infolist()
        for info in infos:
            if not nome_seguro(info.filename.rstrip("/") if info.is_dir() else info.filename):
                raise ErroRestauracao(f"O pacote contém um caminho não permitido: {info.filename!r}")
            if _eh_link(info):
                raise ErroRestauracao(f"O pacote contém um link simbólico (não permitido): {info.filename!r}")
        manifesto = BM._ler_manifesto_zip(zf)
        esperados = {a["caminho"]: a for a in manifesto.get("arquivos", [])}
        for nome in esperados:
            if not nome_seguro(nome):
                raise ErroRestauracao(f"O manifesto contém um caminho não permitido: {nome!r}")
        por_nome = {i.filename: i for i in infos if not i.is_dir()}
        inesperados = set(por_nome) - set(esperados) - {BM.MANIFESTO}
        if inesperados:
            raise ErroRestauracao("O pacote contém arquivos que não estão no manifesto: "
                                  + ", ".join(sorted(inesperados)[:5]))
        total = sum(a.get("tamanho", 0) for a in esperados.values()) or 1
        feito = 0
        for n, (nome, a) in enumerate(esperados.items(), 1):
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
                rep.etapa("Extraindo para a pasta temporária", faixa[0] + (faixa[1] - faixa[0]) * feito / total,
                          arquivo=nome, arquivos_feitos=n, arquivos_total=len(esperados))
    return manifesto


def preparar(caminho: str, senha: str = None, progresso=None, cancelar=None) -> Pacote:
    """Passos 2–4 do assistente: senha, verificação e leitura das informações. Nada do sistema é alterado."""
    rep = BM._Reporter(progresso, cancelar)
    if not os.path.isfile(caminho):
        raise ErroRestauracao("Arquivo de backup não encontrado.")
    cifrado = BC.eh_cifrado(caminho)
    if cifrado and not senha:
        raise BC.ErroSenha("Este backup é protegido por senha.")
    pasta = tempfile.mkdtemp(prefix=BM.PREFIXO_TMP + "restauracao_")
    try:
        alvo = caminho
        if cifrado:
            alvo = os.path.join(pasta, "_pacote.zip")
            rep.etapa("Conferindo a senha e a autenticação AES-256-GCM", 2, verificacao="verificando")
            BC.decifrar_arquivo(caminho, alvo, senha, cancelar=cancelar,
                                progresso=lambda f, t: rep.etapa("Decifrando o pacote", 2 + 18 * f / max(t, 1)))
        rep.etapa("Verificando a integridade (SHA-256)", 20, verificacao="verificando")
        problemas = BM._verificar_zip(alvo, rep, (20, 40))
        if problemas:
            raise ErroRestauracao("O backup não passou na verificação de integridade: " + "; ".join(problemas[:3]))
        extraido = os.path.join(pasta, "conteudo")
        os.makedirs(extraido)
        manifesto = extrair_seguro(alvo, extraido, rep, (40, 95))
        if alvo != caminho:
            os.remove(alvo)
        if manifesto.get("formato") != BM.FORMATO:
            raise ErroRestauracao("Este arquivo não é um backup do AtivaLICITEI.")
        p = Pacote(caminho, extraido, manifesto, cifrado, senha)
        if not os.path.isfile(p.banco):
            raise ErroRestauracao("O pacote não contém o banco de dados.")
        con = sqlite3.connect(f"file:{p.banco}?mode=ro", uri=True)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
        if ok != "ok":
            raise ErroRestauracao(f"O banco de dados do backup está danificado: {ok}")
        rep.etapa("Backup verificado e pronto para restaurar", 100, verificacao="válida")
        p.pasta_temp = pasta
        return p
    except BaseException:
        shutil.rmtree(pasta, ignore_errors=True)
        raise


def descartar(pacote: Pacote) -> None:
    if pacote is not None:
        shutil.rmtree(getattr(pacote, "pasta_temp", pacote.pasta), ignore_errors=True)


# ==========================================================================
# Compatibilidade
# ==========================================================================

def _versao_tupla(txt) -> tuple:
    try:
        return tuple(int(x) for x in str(txt).split(".") if x.isdigit())
    except ValueError:
        return ()


def compatibilidade(manifesto: dict, modo: str = "rapido") -> dict:
    """{"bloqueios": [...], "avisos": [...], "rebaixamento": bool}. Bloqueios impedem a restauração; um
    rebaixamento (backup mais antigo que o programa) na restauração completa exige confirmação explícita."""
    bloqueios, avisos = [], []
    if manifesto.get("formato") != BM.FORMATO:
        bloqueios.append("O arquivo não é um backup do AtivaLICITEI.")
    if int(manifesto.get("versao_formato") or 0) > BM.VERSAO_FORMATO:
        bloqueios.append("O backup foi criado por uma versão mais nova do AtivaLICITEI com um formato que esta "
                         "versão não conhece. Atualize o programa antes de restaurar.")
    vb = int(manifesto.get("versao_banco") or 0)
    atual = database.VERSAO_ATUAL
    rebaixamento = False
    if modo == "completo" and manifesto.get("tipo") != "completo":
        bloqueios.append("A restauração completa só é possível com um backup completo. Use a restauração rápida.")
    if modo == "rapido":
        if vb > atual:
            bloqueios.append(f"O banco do backup é da versão {vb} e este programa usa a versão {atual}. Atualize o "
                             "AtivaLICITEI (ou use a restauração completa de um backup completo) para restaurar.")
        elif vb < atual:
            avisos.append(f"O banco do backup (versão {vb}) será atualizado para a versão {atual} ao reiniciar, "
                          "sem perda de dados (com cópia de segurança antes da migração).")
    else:
        va, vatual = _versao_tupla(manifesto.get("versao_app")), _versao_tupla(BM.versao_app())
        if va and vatual and va < vatual:
            rebaixamento = True
            avisos.append(f"O backup é da versão {manifesto.get('versao_app')} e o programa instalado é a "
                          f"{BM.versao_app()}: o programa voltará para a versão antiga. Confirme somente se for "
                          "essa a intenção.")
    rt = manifesto.get("runtime") or {}
    if modo == "completo" and rt.get("python"):
        import platform
        if rt["python"].split(".")[:2] != platform.python_version().split(".")[:2]:
            avisos.append(f"O backup foi feito com Python {rt['python']}; este computador usa "
                          f"{platform.python_version()}. Depois de reiniciar, execute ambiente\\restaurar_ambiente.bat "
                          "ou o instalar.bat para recriar as dependências.")
    if manifesto.get("computador") and manifesto.get("computador") != __import__("socket").gethostname():
        avisos.append("O backup veio de outro computador: credenciais protegidas só pela DPAPI do Windows podem não "
                      "funcionar aqui. Importe as credenciais exportadas (se houver) ou cadastre-as novamente.")
    return {"bloqueios": bloqueios, "avisos": avisos, "rebaixamento": rebaixamento}


def informacoes(pacote: Pacote) -> dict:
    m = pacote.manifesto
    return {"arquivo": os.path.basename(pacote.origem), "tipo": BD.NOME_TIPO.get(m.get("tipo"), m.get("tipo")),
            "criado_em": m.get("criado_em", ""), "versao_app": m.get("versao_app", ""),
            "versao_banco": m.get("versao_banco"), "computador": m.get("computador", ""),
            "arquivos": len(m.get("arquivos", [])), "tamanho": m.get("total_bytes", 0),
            "criptografado": pacote.cifrado, "credenciais": bool(pacote.credenciais)}


# ==========================================================================
# Restauração
# ==========================================================================

def _parar_worker(espera_s: float) -> bool:
    """Pede a parada do Worker e espera. Retorna True se ele estava ativo."""
    try:
        import automacao_dados as A
        import worker_controle
    except Exception:  # noqa: BLE001
        return False
    if not A.worker_ativo():
        return False
    worker_controle.parar()
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        if A.estado_worker().get("status") not in ("executando", "iniciando"):
            return True
        time.sleep(0.5)
    raise ErroRestauracao("O Worker não parou a tempo. Feche o Worker (Automações › Worker) e tente novamente; "
                          "nada foi alterado.")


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


def _ajustar_restaurado(caminho: str, anterior: str) -> None:
    """Mantém o histórico de backup/restauração atual, remove travas antigas e zera o estado do Worker."""
    con = sqlite3.connect(caminho, timeout=30)
    try:
        tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        with con:
            if "travas" in tabelas:
                con.execute("DELETE FROM travas")
            if "worker_estado" in tabelas:
                con.execute("UPDATE worker_estado SET status = 'parado', parar = 0")
        if anterior and os.path.isfile(anterior):
            con.execute("ATTACH DATABASE ? AS ant", (anterior,))
            try:
                ant = {r[0] for r in con.execute("SELECT name FROM ant.sqlite_master WHERE type='table'")}
                with con:
                    for t in TABELAS_PRESERVADAS:
                        if t in tabelas and t in ant:
                            cols = [r[1] for r in con.execute(f"PRAGMA main.table_info({t})")]
                            cols_ant = {r[1] for r in con.execute(f"PRAGMA ant.table_info({t})")}
                            comuns = ", ".join(c for c in cols if c in cols_ant)
                            con.execute(f"DELETE FROM main.{t}")
                            con.execute(f"INSERT INTO main.{t} ({comuns}) SELECT {comuns} FROM ant.{t}")
            finally:
                con.execute("DETACH DATABASE ant")
    finally:
        con.close()


def _validar_banco(caminho: str, versao_max: int) -> int:
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True, timeout=30)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            raise ErroRestauracao(f"O banco restaurado não passou na verificação de integridade: {ok}")
        versao = con.execute("PRAGMA user_version").fetchone()[0]
        con.execute("SELECT COUNT(*) FROM configuracoes").fetchone()
    finally:
        con.close()
    if versao > versao_max:
        raise ErroRestauracao(f"O banco restaurado (versão {versao}) é mais novo que o programa ({versao_max}).")
    return versao


def _restaurar_arquivos(pacote: Pacote, prefixo: str, raiz: str, reversao: str, rep, faixa) -> list:
    """Copia os arquivos do pacote para `raiz`. Cada arquivo substituído vai antes para `reversao`.
    Devolve a lista de (destino, copia_anterior_ou_None) para desfazer."""
    feitos = []
    nomes = pacote.arquivos(prefixo)
    raiz_real = os.path.realpath(raiz)
    for n, nome in enumerate(nomes, 1):
        rel = nome[len(prefixo):]
        alvo = os.path.realpath(os.path.join(raiz, *rel.split("/")))
        if os.path.commonpath([alvo, raiz_real]) != raiz_real or os.path.islink(alvo):
            raise ErroRestauracao(f"Destino não permitido: {rel}")
        os.makedirs(os.path.dirname(alvo), exist_ok=True)
        copia = None
        if os.path.exists(alvo):
            copia = os.path.join(reversao, prefixo.strip("/"), *rel.split("/"))
            os.makedirs(os.path.dirname(copia), exist_ok=True)
            shutil.copy2(alvo, copia)
        tmp = alvo + ".restaurando"
        shutil.copy2(os.path.join(pacote.pasta, *nome.split("/")), tmp)
        os.replace(tmp, alvo)
        feitos.append((alvo, copia))
        rep.etapa("Restaurando os arquivos do programa", faixa[0] + (faixa[1] - faixa[0]) * n / max(len(nomes), 1),
                  arquivo=rel, arquivos_feitos=n, arquivos_total=len(nomes))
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


def restaurar(pacote: Pacote, modo: str = "rapido", *, preventivo: bool = True, importar_credenciais: bool = False,
              permitir_rebaixar: bool = False, raiz: str = None, progresso=None, cancelar=None,
              espera_worker_s: float = 60.0) -> dict:
    """Passos 8–11 do assistente. Devolve o registro da restauração. Em falha depois do ponto sem retorno, o
    banco e os arquivos anteriores são recolocados e ErroRestauracao é levantado."""
    if modo not in NOME_MODO:
        raise ValueError("modo deve ser rapido ou completo")
    rep = BM._Reporter(progresso, cancelar)
    comp = compatibilidade(pacote.manifesto, modo)
    if comp["bloqueios"]:
        raise ErroCompatibilidade(" ".join(comp["bloqueios"]))
    if comp["rebaixamento"] and not permitir_rebaixar:
        raise ErroCompatibilidade("O backup é de uma versão mais antiga do programa. Confirme a volta para a "
                                  "versão antiga para continuar.")
    raiz = raiz or database.BASE_DIR
    inicio = time.monotonic()
    registro = {"arquivo": os.path.basename(pacote.origem), "modo": modo,
                "versao_backup": pacote.manifesto.get("versao_app", ""), "versao_app": BM.versao_app(),
                "iniciado_em": BD.agora_txt(), "resultado": "em_andamento"}
    rid = BD.registrar_restauracao(registro)
    dono = BM._dono()
    caminho_banco = database.caminho_banco()
    anterior = None
    feitos = []
    reversao = None
    worker_estava = False
    trava = False
    try:
        # 8) backup preventivo do estado atual
        if preventivo:
            rep.etapa("Criando o backup preventivo do sistema atual", 2)
            r = BM.criar_backup("completo" if modo == "completo" else "rapido", motivo="preventivo",
                                politica="outros", raiz=raiz if modo == "completo" else None, notificar=False,
                                cancelar=cancelar,
                                progresso=lambda p: rep.etapa(f"Backup preventivo: {p.etapa}",
                                                              2 + 28 * p.percentual / 100, arquivo=p.arquivo))
            BD.atualizar_restauracao(rid, preventivo=r["caminho"])
        # 9) interrompe operações concorrentes e o Worker
        rep.etapa("Interrompendo o Worker e as operações em segundo plano", 31)
        if not BM._trava(dono):
            raise BM.EmAndamento("Há um backup ou restauração em andamento. Aguarde e tente novamente.")
        trava = True
        BD.gravar_execucao("restauracao", "executando", "Interrompendo o Worker", 31, dono)
        worker_estava = _parar_worker(espera_worker_s)
        rep.checar()

        # ponto sem retorno: daqui em diante não há cancelamento, só conclusão ou reversão
        rep.p.cancelavel = False
        rep.etapa("Guardando uma cópia do banco atual para reversão", 35)
        os.makedirs(database.BACKUP_DIR, exist_ok=True)
        anterior = os.path.join(database.BACKUP_DIR,
                                f"ativalicitei_{datetime.now():%Y%m%d_%H%M%S}_antes_restauracao.db")
        _copiar_sqlite(caminho_banco, anterior)

        # 10) restauração
        if modo == "completo":
            reversao = tempfile.mkdtemp(prefix=BM.PREFIXO_TMP + "reversao_", dir=raiz)
            feitos += _restaurar_arquivos(pacote, "aplicacao/", raiz, reversao, rep, (40, 70))
            if pacote.arquivos("appdata/"):
                os.makedirs(BM.pasta_appdata(), exist_ok=True)
                feitos += _restaurar_arquivos(pacote, "appdata/", BM.pasta_appdata(), reversao, rep, (70, 74))
        rep.etapa("Restaurando o banco de dados (transação do SQLite)", 75, arquivo=BM.ARQ_BANCO)
        _copiar_sqlite(pacote.banco, caminho_banco)
        _ajustar_restaurado(caminho_banco, anterior)

        # 11) validação
        rep.etapa("Validando o banco restaurado", 88)
        versao_max = database.VERSAO_ATUAL
        if modo == "completo":         # o código restaurado acompanha o esquema do backup
            versao_max = max(versao_max, int(pacote.manifesto.get("versao_banco") or 0))
        _validar_banco(caminho_banco, versao_max)
        importadas = 0
        if importar_credenciais and pacote.credenciais and pacote.senha:
            rep.etapa("Importando as credenciais exportadas", 94)
            import credenciais
            try:
                importadas = credenciais.importar(credenciais.ler_exportacao(pacote.credenciais, pacote.senha))
            except Exception as exc:  # noqa: BLE001 - credenciais podem ser recadastradas; não desfaz os dados
                registro["aviso_credenciais"] = f"Credenciais não importadas: {exc}"
        if reversao:
            shutil.rmtree(reversao, ignore_errors=True)
        registro.update(resultado="concluido", concluido_em=BD.agora_txt(), worker_estava_ativo=worker_estava,
                        credenciais_importadas=importadas, avisos=comp["avisos"],
                        mensagem="Restauração concluída. Reinicie o AtivaLICITEI.",
                        duracao_s=round(time.monotonic() - inicio, 1))
        BD.atualizar_restauracao(rid, resultado="concluido", concluido_em=registro["concluido_em"],
                                 mensagem=registro["mensagem"] + (" " + registro.get("aviso_credenciais", "")
                                                                  if registro.get("aviso_credenciais") else ""))
        rep.etapa("Restauração concluída", 100, verificacao="válida")
        return registro
    except Cancelado:
        BD.atualizar_restauracao(rid, resultado="cancelado", concluido_em=BD.agora_txt(),
                                 mensagem="Cancelada antes de alterar o sistema.")
        raise
    except Exception as exc:
        revertido = _reverter(anterior, caminho_banco, feitos, reversao) if anterior else True
        msg = f"{type(exc).__name__}: {exc}"[:400]
        msg += " O sistema anterior foi recolocado." if anterior and revertido else ""
        if anterior and not revertido:
            msg += f" ATENÇÃO: a reversão automática falhou; use o backup preventivo ou {anterior}."
        try:
            BD.atualizar_restauracao(rid, resultado="falha", concluido_em=BD.agora_txt(), mensagem=msg)
        except Exception:  # noqa: BLE001
            pass
        BM.notificar_evento("restauracao", f"Falha na restauração de {registro['arquivo']}: {msg[:200]}")
        raise ErroRestauracao(msg) from exc
    finally:
        if trava:
            try:
                BD.gravar_execucao("restauracao", "ocioso", "", 0, "")
            except Exception:  # noqa: BLE001
                pass
            BM._liberar(dono)


def _reverter(anterior: str, caminho_banco: str, feitos: list, reversao: str) -> bool:
    ok = True
    _desfazer_arquivos(feitos)
    try:
        _copiar_sqlite(anterior, caminho_banco)
    except sqlite3.Error:
        ok = False
    if reversao:
        shutil.rmtree(reversao, ignore_errors=True)
    return ok


def resumo_json(registro: dict) -> str:
    return json.dumps({k: v for k, v in registro.items() if k != "senha"}, ensure_ascii=False, default=str)
