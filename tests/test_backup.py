"""Central de Backup e Restauração (v3.5): banco em uso (API de backup do SQLite), backup completo com manifesto e
SHA-256, restauração rápida e completa numa instalação de teste, criptografia AES-256-GCM, senha incorreta,
arquivos corrompidos, falta de espaço, interrupção durante a cópia, reversão após falha, compatibilidade de
versões, preservação das credenciais, agendamento pelo Worker, retenção, extração segura (zip-slip/links) e
ausência de dados de produção no pacote do programa. Tudo em pastas temporárias: nada real é lido ou alterado."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import hashlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from collections import namedtuple
from datetime import datetime, timedelta
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, RAIZ)
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import backup_crypto as BC  # noqa: E402
import backup_dados as BD  # noqa: E402
import backup_manager as BM  # noqa: E402
import backup_restore as BR  # noqa: E402
import database  # noqa: E402

SENHA = "Senha-Forte-de-Teste-2026!"
KDF_LEVE = {"nome": "scrypt", "n": 2 ** 12, "r": 8, "p": 1}      # testes rápidos (padrão real: Argon2id/scrypt)
TEM_CRIPTO = BC.disponivel()

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


def _instalacao(pasta):
    """Instalação fictícia do programa (com coisas que NÃO podem ir para o pacote)."""
    arquivos = {
        "main.py": "print('ok')\n", "estilo.py": "x = 1\n", "assets/logo.png": b"\x89PNG-logo",
        "assets/copiloto/avatar.png": b"\x89PNG-avatar", "docs/LEIA.md": "# docs\n", "iniciar.bat": "@echo off\r\n",
        "relatorios/r1.pdf": b"%PDF-1.4", "exports/planilha.xlsx": b"PK-xlsx",
        # excluídos
        ".git/config": "[core]", ".venv/pyvenv.cfg": "home=x", "__pycache__/m.cpython-312.pyc": b"\x00",
        "backups/antigo.db": b"SQLite", "database/ativalicitei.db": b"SQLite", "logs/worker.log": "log",
        ".env": "OPENAI_API_KEY=sk-x", "chave_mestra.bin": b"k", "x.db-wal": b"w",
        "AtivaLICITEI_Backup_Rapido_2026-01-01_000000.zip": b"PK", "cache/c.json": "{}",
    }
    for rel, conteudo in arquivos.items():
        ab = os.path.join(pasta, *rel.split("/"))
        os.makedirs(os.path.dirname(ab), exist_ok=True)
        with open(ab, "wb" if isinstance(conteudo, bytes) else "w") as f:
            f.write(conteudo)
    return pasta


class BaseBackup(BaseBanco):
    def setUp(self):
        super().setUp()
        self.destino = os.path.join(self.dir, "destino")
        os.makedirs(self.destino)
        BD.salvar("destino", self.destino)
        self.raiz = _instalacao(os.path.join(self.dir, "instalacao"))
        con = database.conexao()
        with con:
            con.execute("INSERT INTO configuracoes (chave, valor) VALUES ('marcador', 'original')")

    def marcador(self):
        return database.obter_config("marcador")

    def definir_marcador(self, valor):
        database.salvar_config("marcador", valor)

    def sem_restos(self):
        return [n for n in os.listdir(self.destino) if not BM.eh_arquivo_de_backup(n)]


# ==========================================================================
# Criação
# ==========================================================================

class TestCriacao(BaseBackup):
    def test_backup_rapido_com_manifesto_e_sha256(self):
        prog = []
        r = BM.criar_backup("rapido", progresso=prog.append)
        self.assertEqual(r["resultado"], "concluido")
        self.assertTrue(r["arquivo"].startswith("AtivaLICITEI_Backup_Rapido_"))
        self.assertRegex(r["arquivo"], r"_\d{4}-\d{2}-\d{2}_\d{6}\.zip$")
        self.assertEqual(os.path.dirname(r["caminho"]), self.destino)
        self.assertEqual(r["integridade"], "valida")
        self.assertEqual(prog[-1].percentual, 100)
        self.assertEqual([p.percentual for p in prog], sorted(p.percentual for p in prog))
        with zipfile.ZipFile(r["caminho"]) as zf:
            m = json.loads(zf.read("manifesto.json"))
            self.assertEqual(m["versao_banco"], database.VERSAO_ATUAL)
            self.assertEqual(m["tipo"], "rapido")
            for a in m["arquivos"]:
                self.assertEqual(hashlib.sha256(zf.read(a["caminho"])).hexdigest(), a["sha256"])
            self.assertEqual([a["caminho"] for a in m["arquivos"]], ["dados/ativalicitei.db"])
        for k in ("versao_app", "criado_em", "runtime", "compatibilidade", "total_bytes"):
            self.assertIn(k, m)
        self.assertEqual(self.sem_restos(), [])
        self.assertEqual(BD.ultimo()["arquivo"], r["arquivo"])

    def test_banco_em_uso_e_wal(self):
        """Outro processo gravando sem parar (WAL): a cópia usa a API de backup do SQLite e sai consistente."""
        con = sqlite3.connect(database.caminho_banco(), timeout=30)
        con.execute("CREATE TABLE IF NOT EXISTS carga (id INTEGER PRIMARY KEY, txt TEXT)")
        con.commit()
        con.close()
        parar = threading.Event()

        def gravar():
            c = sqlite3.connect(database.caminho_banco(), timeout=30)
            while not parar.is_set():
                c.execute("INSERT INTO carga (txt) VALUES (?)", ("x" * 2000,))
                c.commit()
            c.close()
        t = threading.Thread(target=gravar)
        t.start()
        try:
            time.sleep(0.2)
            r = BM.criar_backup("rapido")
        finally:
            parar.set()
            t.join()
        p = BR.preparar(r["caminho"])
        try:
            con = sqlite3.connect(p.banco)
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertGreater(con.execute("SELECT COUNT(*) FROM carga").fetchone()[0], 0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM travas").fetchone()[0], 0)
            con.close()
        finally:
            BR.descartar(p)

    def test_backup_completo_exclui_o_que_nao_deve(self):
        r = BM.criar_backup("completo", raiz=self.raiz)
        self.assertIn("_Completo_", r["arquivo"])
        nomes = set(zipfile.ZipFile(r["caminho"]).namelist())
        for esperado in ("aplicacao/main.py", "aplicacao/assets/logo.png", "aplicacao/assets/copiloto/avatar.png",
                         "aplicacao/docs/LEIA.md", "aplicacao/iniciar.bat", "aplicacao/relatorios/r1.pdf",
                         "aplicacao/exports/planilha.xlsx", "ambiente/requirements-lock.txt",
                         "ambiente/runtime.json", "ambiente/restaurar_ambiente.bat", "dados/ativalicitei.db",
                         "manifesto.json"):
            self.assertIn(esperado, nomes)
        proibidos = (".git", ".venv", "__pycache__", "backups/", "database/", "logs/", ".env", "chave_mestra",
                     ".db-wal", "AtivaLICITEI_Backup_", "cache/")
        for n in nomes:
            if n.startswith("aplicacao/"):
                for p in proibidos:
                    self.assertNotIn(p, n)
        self.assertFalse(any(n.startswith("appdata/") for n in nomes))    # só com senha

    def test_nunca_inclui_backups_anteriores_do_destino_dentro_da_instalacao(self):
        destino = os.path.join(self.raiz, "meus_backups")
        os.makedirs(destino)
        BM.criar_backup("rapido", destino=destino)
        r = BM.criar_backup("completo", destino=destino, raiz=self.raiz)
        self.assertFalse(any("meus_backups" in n for n in zipfile.ZipFile(r["caminho"]).namelist()))

    def test_destino_indisponivel_e_sem_espaco(self):
        with self.assertRaises(BM.ErroDestino):
            BM.criar_backup("rapido", destino=os.path.join(self.dir, "nao", "existe"))
        Uso = namedtuple("Uso", "total used free")
        with mock.patch.object(BM.shutil, "disk_usage", return_value=Uso(10 ** 9, 10 ** 9 - 1000, 1000)):
            with self.assertRaises(BM.ErroEspaco):
                BM.criar_backup("rapido")
        self.assertEqual(self.sem_restos(), [])
        self.assertEqual(BD.ultimo("falha")["resultado"], "falha")
        self.assertIn("espaço", BD.ultimo("falha")["mensagem"].lower())

    def test_interrupcao_durante_a_copia_nao_deixa_restos(self):
        cancelar = threading.Event()

        def prog(p):
            if p.etapa.startswith("Compactando"):
                cancelar.set()
        with self.assertRaises(BC.Cancelado):
            BM.criar_backup("completo", raiz=self.raiz, progresso=prog, cancelar=cancelar)
        self.assertEqual(os.listdir(self.destino), [])
        self.assertEqual(BD.ultimo("cancelado")["resultado"], "cancelado")
        # falha inesperada no meio da gravação (ex.: disco removido)
        with mock.patch.object(BM, "_verificar_zip", side_effect=OSError("dispositivo removido")):
            with self.assertRaises(OSError):
                BM.criar_backup("rapido")
        self.assertEqual(os.listdir(self.destino), [])
        self.assertEqual(BD.execucao()["estado"], "ocioso")
        BM.criar_backup("rapido")             # a trava foi liberada

    def test_trava_impede_dois_backups_simultaneos(self):
        import automacao_dados as A
        self.assertTrue(A.adquirir_trava(BM.TRAVA, "outro-processo", 600))
        with self.assertRaises(BM.EmAndamento):
            BM.criar_backup("rapido")
        A.liberar_trava(BM.TRAVA, "outro-processo")

    def test_nomes_unicos_no_mesmo_segundo(self):
        a = BM.criar_backup("rapido")
        b = BM.criar_backup("rapido")
        self.assertNotEqual(a["caminho"], b["caminho"])

    def test_linha_de_comando_antes_de_atualizar(self):
        with mock.patch("sys.stdout", new=io.StringIO()):
            self.assertEqual(BM.main(["--antes-atualizacao"]), 0)
        self.assertEqual(BD.ultimo()["motivo"], "atualizacao")
        BD.salvar("antes_atualizar", "0")
        database.inicializar(database.caminho_banco())
        n = len(BD.backups())
        with mock.patch("sys.stdout", new=io.StringIO()):
            BM.main(["--antes-atualizacao"])
        self.assertEqual(len(BD.backups()), n)


# ==========================================================================
# Criptografia
# ==========================================================================

@unittest.skipUnless(TEM_CRIPTO, "biblioteca cryptography indisponível")
class TestCriptografia(BaseBackup):
    def test_backup_cifrado_e_senha_incorreta(self):
        r = BM.criar_backup("completo", raiz=self.raiz, senha=SENHA, kdf=KDF_LEVE)
        self.assertTrue(r["arquivo"].endswith(".zip.aes"))
        self.assertTrue(BC.eh_cifrado(r["caminho"]))
        with open(r["caminho"], "rb") as f:
            bruto = f.read()
        self.assertNotIn(b"SQLite format 3", bruto)
        self.assertNotIn(b"manifesto.json", bruto)
        self.assertNotIn(SENHA.encode(), bruto)
        self.assertTrue(BM.verificar_backup(r["caminho"], SENHA).ok)
        v = BM.verificar_backup(r["caminho"], "Senha-Errada-123456")
        self.assertFalse(v.ok)
        self.assertIn("Senha incorreta", v.mensagem)
        with self.assertRaises(BC.ErroSenha):
            BR.preparar(r["caminho"], "Senha-Errada-123456")
        with self.assertRaises(BC.ErroSenha):
            BR.preparar(r["caminho"], None)
        self.assertFalse(BM.verificar_backup(r["caminho"]).ok)       # sem senha

    def test_senha_fraca_recusada(self):
        with self.assertRaises(BM.ErroBackup):
            BM.criar_backup("rapido", senha="123")
        self.assertEqual(os.listdir(self.destino), [])

    def test_senha_nunca_gravada_no_banco(self):
        BM.criar_backup("rapido", senha=SENHA, kdf=KDF_LEVE)
        con = sqlite3.connect(database.caminho_banco())
        for (tabela,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for linha in con.execute(f"SELECT * FROM {tabela}"):
                self.assertNotIn(SENHA, " ".join(str(x) for x in linha), tabela)
        con.close()

    def test_arquivo_cifrado_corrompido_ou_truncado(self):
        r = BM.criar_backup("rapido", senha=SENHA, kdf=KDF_LEVE)
        with open(r["caminho"], "rb") as f:
            dados = bytearray(f.read())
        c = os.path.join(self.dir, "corrompido.zip.aes")
        dados2 = bytearray(dados)
        dados2[-40] ^= 0xFF
        with open(c, "wb") as f:
            f.write(dados2)
        self.assertFalse(BM.verificar_backup(c, SENHA, registrar=False).ok)
        t = os.path.join(self.dir, "truncado.zip.aes")
        with open(t, "wb") as f:
            f.write(dados[:-100])
        v = BM.verificar_backup(t, SENHA, registrar=False)
        self.assertFalse(v.ok)

    def test_parametros_de_kdf_forjados_sao_recusados(self):
        r = BM.criar_backup("rapido", senha=SENHA, kdf=KDF_LEVE)
        with open(r["caminho"], "rb") as f:
            dados = f.read()
        cab = BC.cabecalho(r["caminho"])
        cab["kdf"] = {"nome": "scrypt", "n": 2 ** 30, "r": 8, "p": 1}
        novo = json.dumps(cab, sort_keys=True, ensure_ascii=False).encode()
        n_antigo = int.from_bytes(dados[len(BC.MAGIA):len(BC.MAGIA) + 4], "big")
        forjado = BC.MAGIA + len(novo).to_bytes(4, "big") + novo + dados[len(BC.MAGIA) + 4 + n_antigo:]
        p = os.path.join(self.dir, "forjado.zip.aes")
        with open(p, "wb") as f:
            f.write(forjado)
        with self.assertRaises(BC.ErroIntegridade):
            BC.decifrar_arquivo(p, None, SENHA)

    def test_credenciais_exportadas_com_a_senha_e_importadas(self):
        import credenciais as C
        C.salvar("openai", "sk-teste-ficticia-0123456789")
        r = BM.criar_backup("rapido", senha=SENHA, exportar_credenciais=True, kdf=KDF_LEVE)
        p = BR.preparar(r["caminho"], SENHA)
        try:
            self.assertIsNotNone(p.credenciais)
            with open(p.credenciais, encoding="utf-8") as f:
                self.assertNotIn("sk-teste-ficticia", f.read())
            C.excluir("openai")
            self.assertIsNone(C.obter("openai"))
            reg = BR.restaurar(p, "rapido", preventivo=False, importar_credenciais=True)
        finally:
            BR.descartar(p)
        self.assertGreaterEqual(reg["credenciais_importadas"], 1)
        self.assertEqual(C.obter("openai"), "sk-teste-ficticia-0123456789")

    def test_agendado_cifrado_exige_senha_no_cofre(self):
        BD.salvar_varios({"ativo": "1", "criptografar_agendado": "1", "horario": "00:00"})
        self.assertIsNone(BM.executar_agendado())
        self.assertIn("senha", BD.ultimo("falha", "agendado")["mensagem"])
        import segredos
        segredos.salvar(BD.SEGREDO_SENHA, SENHA)
        self.assertTrue(BM.senha_agendada_definida())
        BD.atualizar_backup(BD.ultimo("falha", "agendado")["id"], criado_em="2000-01-01 00:00:00")
        with mock.patch.object(BC, "cifrar_arquivo", wraps=lambda *a, **k: BC_cifrar(*a, **dict(k, kdf=KDF_LEVE))):
            r = BM.executar_agendado()
        self.assertTrue(r["arquivo"].endswith(".zip.aes"))
        self.assertTrue(BM.verificar_backup(r["caminho"], SENHA).ok)


BC_cifrar = BC.cifrar_arquivo


# ==========================================================================
# Verificação e extração segura
# ==========================================================================

def _zip_malicioso(caminho, extras, manifestar=True, link=None):
    arquivos = []
    with zipfile.ZipFile(caminho, "w") as zf:
        db = b"x"
        zf.writestr("dados/ativalicitei.db", db)
        arquivos.append({"caminho": "dados/ativalicitei.db", "tamanho": len(db),
                         "sha256": hashlib.sha256(db).hexdigest()})
        for nome, dados in extras.items():
            zf.writestr(nome, dados)
            if manifestar:
                arquivos.append({"caminho": nome, "tamanho": len(dados), "sha256": hashlib.sha256(dados).hexdigest()})
        if link:
            info = zipfile.ZipInfo(link)
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, "/etc/passwd")
            arquivos.append({"caminho": link, "tamanho": 11, "sha256": hashlib.sha256(b"/etc/passwd").hexdigest()})
        zf.writestr("manifesto.json", json.dumps({"formato": BM.FORMATO, "versao_formato": 1, "versao_banco": 1,
                                                  "tipo": "completo", "arquivos": arquivos}))


class TestVerificacaoEExtracao(BaseBackup):
    def test_zip_corrompido_e_sha_divergente(self):
        r = BM.criar_backup("rapido")
        with open(r["caminho"], "rb") as f:
            dados = bytearray(f.read())
        c = os.path.join(self.destino, "AtivaLICITEI_Backup_Rapido_2000-01-01_000000.zip")
        dados[len(dados) // 3] ^= 0xFF
        with open(c, "wb") as f:
            f.write(dados)
        self.assertFalse(BM.verificar_backup(c).ok)
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(c)
        t = os.path.join(self.dir, "truncado.zip")
        with open(t, "wb") as f:
            f.write(bytes(dados[: len(dados) // 2]))
        self.assertFalse(BM.verificar_backup(t).ok)

    def test_verificacao_registra_falha_e_notifica(self):
        r = BM.criar_backup("rapido")
        with open(r["caminho"], "r+b") as f:
            f.seek(40)
            f.write(b"\xff\xff\xff")
        self.assertFalse(BM.verificar_backup(r["caminho"]).ok)
        self.assertEqual(BD.backup(r["id"])["integridade"], "falha")
        self.assertEqual(BM.situacao()["estado"], "Falha na integridade")

    def test_caminhos_maliciosos_sao_recusados(self):
        casos = [{"../fora.txt": b"x"}, {"/etc/abs.txt": b"x"}, {"aplicacao/../../x.py": b"x"},
                 {"aplicacao\\..\\x.py": b"x"}, {"C:/Windows/x.py": b"x"}, {"outra_pasta/x.py": b"x"}]
        for extras in casos:
            z = os.path.join(self.dir, "mal.zip")
            _zip_malicioso(z, extras)
            alvo = tempfile.mkdtemp(dir=self.dir)
            with self.assertRaises(BR.ErroRestauracao, msg=str(extras)):
                BR.extrair_seguro(z, alvo)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "fora.txt")))

    def test_link_simbolico_e_arquivo_fora_do_manifesto(self):
        z = os.path.join(self.dir, "link.zip")
        _zip_malicioso(z, {}, link="aplicacao/link.py")
        with self.assertRaises(BR.ErroRestauracao):
            BR.extrair_seguro(z, tempfile.mkdtemp(dir=self.dir))
        _zip_malicioso(z, {"aplicacao/escondido.py": b"import os"}, manifestar=False)
        with self.assertRaises(BR.ErroRestauracao):
            BR.extrair_seguro(z, tempfile.mkdtemp(dir=self.dir))

    def test_listagem_inclui_arquivo_copiado_de_outro_computador(self):
        r = BM.criar_backup("rapido")
        copia = os.path.join(self.destino, "AtivaLICITEI_Backup_Rapido_2001-01-01_000000.zip")
        shutil.copy2(r["caminho"], copia)
        externos = [b for b in BM.listar_backups() if b["motivo"] == "externo"]
        self.assertEqual([b["caminho"] for b in externos], [copia])
        BM.excluir_backup(copia)
        self.assertFalse(os.path.exists(copia))
        with self.assertRaises(BM.ErroBackup):
            BM.excluir_backup(os.path.join(self.dir, "t.db"))      # só arquivos de backup


# ==========================================================================
# Restauração
# ==========================================================================

class TestRestauracao(BaseBackup):
    def test_restauracao_rapida_com_preventivo(self):
        r = BM.criar_backup("rapido")
        self.definir_marcador("alterado")
        p = BR.preparar(r["caminho"])
        try:
            reg = BR.restaurar(p, "rapido")
        finally:
            BR.descartar(p)
        self.assertEqual(reg["resultado"], "concluido")
        self.assertEqual(self.marcador(), "original")
        prev = BD.ultimo("concluido", "preventivo")
        self.assertIsNotNone(prev)
        hist = BD.restauracoes()[0]
        self.assertEqual(hist["resultado"], "concluido")
        self.assertEqual(hist["preventivo"], prev["caminho"])
        # o histórico continua completo depois de restaurar (não volta ao do backup)
        self.assertEqual({b["motivo"] for b in BD.backups()}, {"manual", "preventivo"})
        self.assertFalse(os.path.exists(p.pasta))
        # o preventivo desfaz a restauração
        p2 = BR.preparar(prev["caminho"])
        try:
            BR.restaurar(p2, "rapido", preventivo=False)
        finally:
            BR.descartar(p2)
        self.assertEqual(self.marcador(), "alterado")

    def test_restauracao_completa_em_instalacao_de_teste(self):
        r = BM.criar_backup("completo", raiz=self.raiz)
        with open(os.path.join(self.raiz, "main.py"), "w") as f:
            f.write("quebrado")
        os.remove(os.path.join(self.raiz, "assets", "logo.png"))
        with open(os.path.join(self.raiz, "novo_local.py"), "w") as f:
            f.write("mantido")
        self.definir_marcador("alterado")
        p = BR.preparar(r["caminho"])
        try:
            reg = BR.restaurar(p, "completo", raiz=self.raiz)
        finally:
            BR.descartar(p)
        self.assertEqual(reg["resultado"], "concluido")
        with open(os.path.join(self.raiz, "main.py")) as f:
            self.assertEqual(f.read(), "print('ok')\n")
        self.assertTrue(os.path.isfile(os.path.join(self.raiz, "assets", "logo.png")))
        self.assertTrue(os.path.isfile(os.path.join(self.raiz, "novo_local.py")))      # nada é apagado
        self.assertEqual(self.marcador(), "original")
        self.assertFalse([n for n in os.listdir(self.raiz) if n.startswith(BM.PREFIXO_TMP)])

    def test_falha_depois_do_ponto_sem_retorno_reverte_tudo(self):
        r = BM.criar_backup("completo", raiz=self.raiz)
        with open(os.path.join(self.raiz, "main.py"), "w") as f:
            f.write("versao atual")
        self.definir_marcador("atual")
        p = BR.preparar(r["caminho"])
        try:
            with mock.patch.object(BR, "_validar_banco", side_effect=BR.ErroRestauracao("banco inválido")):
                with self.assertRaises(BR.ErroRestauracao) as ctx:
                    BR.restaurar(p, "completo", raiz=self.raiz, preventivo=False)
        finally:
            BR.descartar(p)
        self.assertIn("recolocado", str(ctx.exception))
        self.assertEqual(self.marcador(), "atual")
        with open(os.path.join(self.raiz, "main.py")) as f:
            self.assertEqual(f.read(), "versao atual")
        self.assertEqual(BD.restauracoes()[0]["resultado"], "falha")
        self.assertEqual(BD.execucao()["estado"], "ocioso")

    def test_cancelar_antes_de_alterar_nao_muda_nada(self):
        r = BM.criar_backup("rapido")
        self.definir_marcador("atual")
        p = BR.preparar(r["caminho"])
        cancelar = threading.Event()

        def prog(pr):
            if "preventivo" in pr.etapa.lower():
                cancelar.set()
        try:
            with self.assertRaises(BC.Cancelado):
                BR.restaurar(p, "rapido", progresso=prog, cancelar=cancelar)
        finally:
            BR.descartar(p)
        self.assertEqual(self.marcador(), "atual")
        self.assertEqual(BD.restauracoes()[0]["resultado"], "cancelado")

    def test_worker_e_interrompido_antes_de_restaurar(self):
        import automacao_dados as A
        r = BM.criar_backup("rapido")
        A.gravar_estado_worker(status="executando", batimento=datetime.now().strftime(A.FMT), parar=0)
        pedidos = []

        def parar():
            pedidos.append(1)
            A.gravar_estado_worker(status="parado")
        p = BR.preparar(r["caminho"])
        try:
            with mock.patch("worker_controle.parar", side_effect=parar):
                reg = BR.restaurar(p, "rapido", preventivo=False)
        finally:
            BR.descartar(p)
        self.assertEqual(pedidos, [1])
        self.assertTrue(reg["worker_estava_ativo"])
        # Worker que não para: nada é alterado
        A.gravar_estado_worker(status="executando", batimento=datetime.now().strftime(A.FMT), parar=0)
        self.definir_marcador("atual")
        p = BR.preparar(r["caminho"])
        try:
            with mock.patch("worker_controle.parar"):
                with self.assertRaises(BR.ErroRestauracao):
                    BR.restaurar(p, "rapido", preventivo=False, espera_worker_s=0.3)
        finally:
            BR.descartar(p)
        self.assertEqual(self.marcador(), "atual")

    def test_preserva_credenciais_do_cofre(self):
        import credenciais as C
        C.salvar("gemini", "AIzaChaveFicticiaDeTesteBackup000")
        r = BM.criar_backup("rapido")
        C.excluir("gemini")
        p = BR.preparar(r["caminho"])
        try:
            BR.restaurar(p, "rapido", preventivo=False)
        finally:
            BR.descartar(p)
        self.assertEqual(C.obter("gemini"), "AIzaChaveFicticiaDeTesteBackup000")


class TestCompatibilidade(BaseBackup):
    def _m(self, **kw):
        m = {"formato": BM.FORMATO, "versao_formato": 1, "versao_banco": database.VERSAO_ATUAL, "tipo": "completo",
             "versao_app": BM.versao_app(), "computador": __import__("socket").gethostname()}
        m.update(kw)
        return m

    def test_banco_mais_novo_bloqueia_restauracao_rapida(self):
        c = BR.compatibilidade(self._m(versao_banco=database.VERSAO_ATUAL + 1), "rapido")
        self.assertTrue(c["bloqueios"])
        self.assertFalse(BR.compatibilidade(self._m(versao_banco=database.VERSAO_ATUAL + 1), "completo")["bloqueios"])

    def test_banco_mais_antigo_avisa_migracao(self):
        c = BR.compatibilidade(self._m(versao_banco=10), "rapido")
        self.assertFalse(c["bloqueios"])
        self.assertTrue(any("atualizado" in a for a in c["avisos"]))

    def test_formato_desconhecido_e_tipo(self):
        self.assertTrue(BR.compatibilidade(self._m(versao_formato=99), "rapido")["bloqueios"])
        self.assertTrue(BR.compatibilidade(self._m(formato="outro"), "rapido")["bloqueios"])
        self.assertTrue(BR.compatibilidade(self._m(tipo="rapido"), "completo")["bloqueios"])

    def test_versao_antiga_do_programa_exige_confirmacao(self):
        c = BR.compatibilidade(self._m(versao_app="1.0"), "completo")
        self.assertTrue(c["rebaixamento"])
        r = BM.criar_backup("completo", raiz=self.raiz)
        p = BR.preparar(r["caminho"])
        try:
            p.manifesto["versao_app"] = "1.0"
            with self.assertRaises(BR.ErroCompatibilidade):
                BR.restaurar(p, "completo", raiz=self.raiz, preventivo=False)
            reg = BR.restaurar(p, "completo", raiz=self.raiz, preventivo=False, permitir_rebaixar=True)
        finally:
            BR.descartar(p)
        self.assertEqual(reg["resultado"], "concluido")

    def test_outro_computador_avisa_sobre_dpapi(self):
        c = BR.compatibilidade(self._m(computador="OUTRO-PC"), "rapido")
        self.assertTrue(any("DPAPI" in a for a in c["avisos"]))


# ==========================================================================
# Agendamento, retenção e notificações
# ==========================================================================

class TestAgendamento(BaseBackup):
    def test_desligado_nao_executa(self):
        self.assertFalse(BM.deve_executar())
        self.assertIsNone(BM.proximo_agendado())
        self.assertIsNone(BM.executar_agendado())

    def test_diario_semanal_mensal(self):
        BD.salvar_varios({"ativo": "1", "frequencia": "diario", "horario": "18:00"})
        agora = datetime(2026, 12, 10, 17, 0)
        self.assertEqual(BM.ultima_ocorrencia(agora), datetime(2026, 12, 9, 18, 0))
        BD.salvar_varios({"frequencia": "semanal", "dia_semana": "4"})        # sexta
        self.assertEqual(BM.ultima_ocorrencia(datetime(2026, 12, 10, 12, 0)), datetime(2026, 12, 4, 18, 0))
        BD.salvar_varios({"frequencia": "mensal", "dia_mes": "15"})
        self.assertEqual(BM.ultima_ocorrencia(datetime(2026, 12, 10, 12, 0)), datetime(2026, 11, 15, 18, 0))
        self.assertEqual(BM.ultima_ocorrencia(datetime(2026, 12, 20, 12, 0)), datetime(2026, 12, 15, 18, 0))

    def test_executa_uma_vez_e_recupera_perdido(self):
        BD.salvar_varios({"ativo": "1", "frequencia": "diario", "horario": "00:00"})
        self.assertTrue(BM.deve_executar())                  # nunca rodou: recupera
        r = BM.executar_agendado()
        self.assertEqual(r["motivo"], "agendado")
        self.assertEqual(r["politica"], "diario")
        self.assertFalse(BM.deve_executar())
        self.assertIsNone(BM.executar_agendado())
        prox = BM.proximo_agendado()
        self.assertEqual((prox.hour, prox.minute), (0, 0))
        self.assertGreater(prox, datetime.now())

    def test_falha_espera_uma_hora(self):
        BD.salvar_varios({"ativo": "1", "horario": "00:00"})
        with mock.patch.object(BM, "validar_destino", side_effect=BM.ErroDestino("pendrive removido")):
            self.assertIsNone(BM.executar_agendado())
        self.assertFalse(BM.deve_executar())
        self.assertTrue(BM.deve_executar(datetime.now() + timedelta(hours=1, minutes=1)))

    def test_worker_tem_a_tarefa_de_backup(self):
        try:
            import worker
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"worker indisponível: {exc}")
        w = worker.Worker()
        with mock.patch.object(BM, "executar_agendado", return_value=None) as m:
            w.backup()
        m.assert_called_once()
        self.assertIs(m.call_args.kwargs["cancelar"], w.parar_evento)
        with open(os.path.join(RAIZ, "worker.py"), encoding="utf-8") as f:
            self.assertIn('ag.add_job(self.backup, "interval"', f.read())

    def test_retencao_mantem_ultimo_integro_e_manuais(self):
        manual = BM.criar_backup("rapido")
        feitos = []
        for i in range(4):
            r = BM.criar_backup("rapido", motivo="agendado", politica="diario")
            BD.atualizar_backup(r["id"], criado_em=f"2030-01-0{i + 1} 18:00:00")
            feitos.append(r)
        BD.salvar_varios({"reter_diario": "2"})
        BM.aplicar_retencao()
        existentes = {b["caminho"] for b in BM.listar_backups()}
        self.assertIn(manual["caminho"], existentes)
        self.assertEqual([r["caminho"] in existentes for r in feitos], [False, False, True, True])
        # a última cópia íntegra nunca é removida, mesmo acima do limite
        BD.salvar_varios({"reter_diario": "1"})
        for r in feitos[2:]:
            BD.atualizar_backup(r["id"], integridade="falha")
        BD.atualizar_backup(manual["id"], integridade="falha")
        BD.atualizar_backup(feitos[2]["id"], integridade="valida")
        BM.aplicar_retencao()
        self.assertTrue(os.path.exists(feitos[2]["caminho"]))

    def test_situacao_desatualizado(self):
        self.assertEqual(BM.situacao()["estado"], "Sem backup")
        r = BM.criar_backup("rapido")
        self.assertEqual(BM.situacao()["estado"], "Íntegro")
        BD.atualizar_backup(r["id"], criado_em="2000-01-01 00:00:00")
        self.assertTrue(BM.desatualizado())

    def test_dica_do_copiloto(self):
        import copiloto_dicas as CDI
        CDI.invalidar_backup()
        self.assertEqual([d.chave for d in CDI.dicas_backup()], ["backup_desatualizado"])
        BM.criar_backup("rapido")
        self.assertEqual(len(CDI.dicas_backup()), 1)          # guardado por 10 minutos (troca de telas leve)
        CDI.invalidar_backup()
        self.assertEqual(CDI.dicas_backup(), [])
        BD.salvar("notificar_copiloto", "0")
        BD.atualizar_backup(BD.ultimo()["id"], criado_em="2000-01-01 00:00:00")
        CDI.invalidar_backup()
        self.assertEqual(CDI.dicas_backup(), [])

    def test_notificacao_whatsapp_somente_autorizados(self):
        self.assertEqual(BM.notificar_evento("falha", "x"), 0)          # desligado por padrão
        D = self.configurar_whatsapp(numeros=("5565999990001",))
        BD.salvar("notificar_whatsapp", "1")
        BM.criar_backup("rapido")
        fila = database.conexao().execute("SELECT numero, conteudo FROM whatsapp_mensagens").fetchall()
        self.assertTrue(fila)
        self.assertTrue(all(n == "5565999990001" for n, _ in fila))
        self.assertTrue(any("Backup" in (t or "") for _, t in fila))


# ==========================================================================
# Pacote do programa e repositório: sem dados de produção
# ==========================================================================

class TestSemDadosDeProducao(unittest.TestCase):
    def test_programa_nao_leva_bancos_logs_chaves_ou_backups(self):
        destino = tempfile.mkdtemp()
        try:
            arquivos = [rel for rel, _ab, _t in BM.arquivos_aplicacao(RAIZ, destino)]
        finally:
            shutil.rmtree(destino, ignore_errors=True)
        self.assertIn("main.py", arquivos)
        proibidos = (".db", ".db-wal", ".db-shm", ".log", ".key", ".aes", ".env", ".pem", ".pfx", "chave_mestra.bin")
        for rel in arquivos:
            self.assertFalse(rel.lower().endswith(proibidos), rel)
            self.assertFalse(os.path.basename(rel).startswith(BM.PREFIXO), rel)
            for pasta in (".git/", ".venv/", "backups/", "database/", "logs/", "__pycache__/"):
                self.assertFalse(rel.startswith(pasta) or ("/" + pasta) in rel, rel)

    def test_gitignore_protege_backups(self):
        with open(os.path.join(RAIZ, ".gitignore"), encoding="utf-8") as f:
            linhas = {x.strip() for x in f}
        for padrao in ("AtivaLICITEI_Backup_*", "*.aes", "*.db", "/backups/", "*.log", ".env"):
            self.assertIn(padrao, linhas)

    def test_instalar_bat_faz_backup_antes_de_atualizar(self):
        with open(os.path.join(RAIZ, "instalar.bat"), "rb") as f:
            txt = f.read()
        self.assertIn(b"backup_manager.py --antes-atualizacao", txt)
        self.assertLess(txt.index(b"--antes-atualizacao"), txt.index(b"pip install"))
        self.assertNotIn(b"\n", txt.replace(b"\r\n", b""))           # CRLF (Windows)


# ==========================================================================
# Interface
# ==========================================================================

@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestInterface(BaseBackup):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import estilo as E
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar, dashboard_api._get_json)
        self.msgs = []
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1] if len(a) > 1 else ""))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1] if len(a) > 1 else ""))
        E.confirmar = lambda *a, **k: True

        def sem_rede(*a, **k):
            raise RuntimeError("rede bloqueada no teste")
        dashboard_api._get_json = sem_rede
        import main
        self.app = main.App()
        self.app.geometry("1366x728+0+0")
        self.girar()

    def tearDown(self):
        import dashboard_api
        E = self.E
        E.erro, E.info, E.confirmar, dashboard_api._get_json = self._orig
        try:
            self.app.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            self.app.update()
            time.sleep(0.02)

    def esperar(self, cond, limite=30):
        t0 = time.time()
        while not cond() and time.time() - t0 < limite:
            self.girar(2)
        self.assertTrue(cond())

    def test_tela_menus_e_backup_pela_interface(self):
        app = self.app
        rotulos = []
        menu = app.nametowidget(app.cget("menu"))
        for i in range(menu.index("end") + 1):
            if menu.type(i) == "cascade":
                sub = app.nametowidget(menu.entrycget(i, "menu"))
                rotulos += [sub.entrycget(j, "label") for j in range(sub.index("end") + 1)
                            if sub.type(j) == "command"]
        self.assertGreaterEqual(rotulos.count("Backup e Restauração…"), 2)      # Arquivo e Configurações
        p = app.abrir_backup()
        self.girar()
        self.assertTrue(p.winfo_ismapped())
        self.assertEqual(p.cards["ultimo"][0].cget("text"), "Nenhum")
        self.assertEqual(p.cards["situacao"][0].cget("text"), "Sem backup")
        p.var_tipo.set("rapido")
        dlg = p.fazer_backup()
        self.esperar(lambda: not dlg.winfo_exists())
        self.assertEqual(self.msgs[-1][0], "info")
        self.girar()
        self.assertEqual(len(p.tv.get_children()), 1)
        self.assertEqual(p.cards["situacao"][0].cget("text"), "Íntegro")
        self.assertEqual(p.cards["quantidade"][0].cget("text"), "1")
        dlg = p.verificar()
        self.esperar(lambda: not dlg.winfo_exists())
        self.assertEqual(self.msgs[-1][0], "info")
        # salvar configuração automática
        p.var_ativo.set(True)
        p.var_hora.set("07:30")
        p.cb_ret.set("10 cópias")
        p.salvar_automatico()
        self.assertEqual((BD.obter("ativo"), BD.obter("horario"), BD.obter("reter_diario")), ("1", "07:30", "10"))
        p.var_hora.set("25:00")
        p.salvar_automatico()
        self.assertEqual(self.msgs[-1][0], "erro")
        self.assertTrue(p.excluir())
        self.assertEqual(len([b for b in BM.listar_backups()]), 0)

    def test_assistente_de_restauracao_completo(self):
        import backup_ui
        r = BM.criar_backup("rapido")
        self.definir_marcador("alterado")
        reinicios = []
        a = backup_ui.AssistenteRestauracao(self.app, self.app, r["caminho"], reiniciar=lambda: reinicios.append(1))
        self.girar()
        a.avancar()                                  # 1 -> 3 (sem senha)
        self.esperar(lambda: a.passo == 4)
        a.avancar()                                  # 5
        a.avancar()                                  # 6
        a.avancar()                                  # 7
        a.avancar()                                  # sem confirmação: fica no 7
        self.assertEqual(a.passo, 7)
        a.ciente.set(True)
        a.avancar()
        self.esperar(lambda: a.passo == 12)
        self.assertEqual(self.marcador(), "original")
        a.bt_avancar.invoke()
        self.assertEqual(reinicios, [1])

    def test_progresso_cancelavel_somente_em_etapa_segura(self):
        import backup_ui
        evento = threading.Event()

        def tarefa(prog, cancelar):
            prog(BM.Progresso(percentual=10, etapa="a"))
            while not cancelar.is_set():
                time.sleep(0.01)
            raise BC.Cancelado()
        fim = []
        d = backup_ui.DialogoProgresso(self.app, "Teste", tarefa, lambda ok, r: fim.append((ok, r)))
        self.girar(5)
        d.cancelar()
        self.esperar(lambda: fim)
        self.assertFalse(fim[0][0])
        self.assertIsInstance(fim[0][1], BC.Cancelado)

        def tarefa2(prog, cancelar):
            prog(BM.Progresso(percentual=97, etapa="final", cancelavel=False))
            evento.wait(5)
            return "ok"
        fim.clear()
        d = backup_ui.DialogoProgresso(self.app, "Teste", tarefa2, lambda ok, r: fim.append((ok, r)))
        self.girar(8)
        self.assertEqual(str(d.bt_cancelar.cget("state")), "disabled")
        d.cancelar()
        self.assertFalse(d.execucao.cancelar.is_set())
        evento.set()
        self.esperar(lambda: fim)
        self.assertEqual(fim[0], (True, "ok"))

    def test_configuracoes_tem_atalho_e_backup_ao_encerrar(self):
        import configuracoes_ui
        cfg = self.app.configuracoes()
        self.girar()
        self.assertTrue(cfg.bt_backup.winfo_ismapped())
        cfg.bt_backup.invoke()
        self.girar()
        configuracoes_ui._instancia = None
        self.assertTrue(self.app.paineis["backup"].winfo_ismapped())
        BD.salvar("ao_encerrar", "1")
        fechou = []
        with mock.patch.object(self.app, "_encerrar", side_effect=lambda: fechou.append(1)):
            import backup_ui
            d = backup_ui.backup_ao_encerrar(self.app, self.app._encerrar)
            self.esperar(lambda: fechou)
        self.assertFalse(d.winfo_exists())
        self.assertEqual(BD.ultimo()["motivo"], "encerramento")


if __name__ == "__main__":
    unittest.main()
