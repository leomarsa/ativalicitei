"""Backup e migração (backup_manager.py, backup_restore.py, backup_crypto.py): exportação com manifesto e SHA-256,
proteção por senha, credenciais cifradas (nunca em texto puro), migração para "outro computador" (cofre de lá
descartado e credenciais re-cifradas aqui), restauração no mesmo computador, extração segura, bloqueio de banco mais
novo, reversão em falha e cancelamento. Tudo em pastas temporárias, só com credenciais fictícias."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import backup_crypto as BC  # noqa: E402
import backup_manager as BM  # noqa: E402
import backup_restore as BR  # noqa: E402
import credenciais as C  # noqa: E402
import database  # noqa: E402

FICTICIA = "sk-teste-FICTICIA-0123456789abcdef"
SENHA = "senha-de-teste-123"
KDF_RAPIDO = {"nome": "scrypt", "n": 2 ** 12, "r": 8, "p": 1}


def config(chave):
    r = database.conexao().execute("SELECT valor FROM configuracoes WHERE chave = ?", (chave,)).fetchone()
    return r[0] if r else None


def gravar_config(chave, valor):
    con = database.conexao()
    with con:
        con.execute("INSERT INTO configuracoes (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET "
                    "valor = excluded.valor", (chave, valor))


@unittest.skipUnless(C.aesgcm_disponivel(), "biblioteca cryptography indisponível")
class Base(BaseBanco):
    def setUp(self):
        super().setUp()
        C.esquecer_chave_em_memoria()
        self._dirs = (database.EXPORT_DIR, database.BASE_DIR)
        database.EXPORT_DIR = os.path.join(self.dir, "dados", "exports")
        database.BASE_DIR = os.path.join(self.dir, "dados")
        database.BACKUP_DIR = os.path.join(self.dir, "dados", "backups")
        self.destino = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.destino, True)

    def tearDown(self):
        C.esquecer_chave_em_memoria()
        database.EXPORT_DIR, database.BASE_DIR = self._dirs
        super().tearDown()

    def popular(self):
        gravar_config("empresa", "Empresa de Teste Ltda")
        con = database.conexao()
        with con:
            con.execute("INSERT INTO portfolio_categorias (nome) VALUES ('Totens')")
        C.salvar("openai", FICTICIA)
        os.makedirs(os.path.join(database.EXPORT_DIR, "pedidos_cotacao"), exist_ok=True)
        with open(os.path.join(database.EXPORT_DIR, "pedidos_cotacao", "pedido.txt"), "w") as f:
            f.write("pedido de cotação")
        docs = os.path.join(database.BASE_DIR, "documentos_radar", "123")
        os.makedirs(docs, exist_ok=True)
        self.doc = os.path.join(docs, "edital.pdf")
        with open(self.doc, "wb") as f:
            f.write(b"%PDF-1.4 edital")
        with con:
            con.execute("INSERT INTO radar_documentos (numero_controle, sequencial, titulo, arquivo_local) "
                        "VALUES ('123', 1, 'Edital', ?)", (self.doc,))

    def novo_computador(self):
        """Outro usuário/computador: outra pasta de dados, outro APPDATA (chave mestra diferente), banco novo."""
        database.fechar()
        C.esquecer_chave_em_memoria()
        novo = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, novo, True)
        os.environ["APPDATA"] = novo
        database.BACKUP_DIR = os.path.join(novo, "dados", "backups")
        database.EXPORT_DIR = os.path.join(novo, "dados", "exports")
        database.BASE_DIR = os.path.join(novo, "dados")
        database.inicializar(os.path.join(novo, "novo.db"))
        C.preparar()                  # o programa cria a chave mestra deste computador ao abrir
        return novo


class TestExportar(Base):
    def test_pacote_sem_senha_tem_manifesto_banco_e_arquivos_sem_credenciais(self):
        self.popular()
        r = BM.exportar(self.destino)
        self.assertTrue(r["arquivo"].startswith(BM.PREFIXO) and r["arquivo"].endswith(".zip"))
        self.assertEqual(BM.verificar_zip(r["caminho"]), [])
        with zipfile.ZipFile(r["caminho"]) as zf:
            nomes = set(zf.namelist())
            m = json.loads(zf.read(BM.MANIFESTO))
            bruto = b"".join(zf.read(n) for n in nomes)
        self.assertIn(BM.ARQ_BANCO, nomes)
        self.assertNotIn(BM.ARQ_CREDENCIAIS, nomes)
        self.assertIn("arquivos/exportacoes/pedidos_cotacao/pedido.txt", nomes)
        self.assertIn("arquivos/documentos_radar/123/edital.pdf", nomes)
        self.assertEqual(m["versao_banco"], database.VERSAO_ATUAL)
        self.assertEqual(m["credenciais"], 0)
        self.assertNotIn(FICTICIA.encode(), bruto)
        self.assertEqual(os.listdir(self.destino), [r["arquivo"]])       # nenhuma sobra temporária
        h = BM.historico()
        self.assertEqual((h[0]["operacao"], h[0]["resultado"]), ("exportacao", "concluido"))

    def test_credenciais_exigem_senha(self):
        with self.assertRaises(BM.ErroBackup):
            BM.exportar(self.destino, incluir_credenciais=True)
        with self.assertRaises(BM.ErroBackup):
            BM.exportar(self.destino, senha="curta")

    def test_com_senha_cifra_tudo_e_senha_errada_e_recusada(self):
        self.popular()
        r = BM.exportar(self.destino, senha=SENHA, incluir_credenciais=True, kdf=KDF_RAPIDO)
        self.assertTrue(r["arquivo"].endswith(".zip.aes"))
        self.assertEqual(r["credenciais"], 1)
        self.assertTrue(BC.eh_cifrado(r["caminho"]))
        with open(r["caminho"], "rb") as f:
            bruto = f.read()
        self.assertNotIn(FICTICIA.encode(), bruto)
        self.assertNotIn(b"Empresa de Teste", bruto)
        with self.assertRaises(BC.ErroSenha):
            BR.preparar(r["caminho"], "outra-senha-errada-1")
        with self.assertRaises(BC.ErroSenha):
            BR.preparar(r["caminho"], None)
        p = BR.preparar(r["caminho"], SENHA)
        try:
            self.assertTrue(p.credenciais)
            with open(p.credenciais, "rb") as f:
                self.assertNotIn(FICTICIA.encode(), f.read())        # dentro do pacote continua cifrada
        finally:
            BR.descartar(p)
        self.assertFalse(os.path.exists(p.pasta_temp))

    def test_cancelado_nao_deixa_arquivo(self):
        ev = threading.Event()
        ev.set()
        with self.assertRaises(BM.Cancelado):
            BM.exportar(self.destino, cancelar=ev)
        self.assertEqual(os.listdir(self.destino), [])
        self.assertEqual(BM.historico()[0]["resultado"], "cancelado")

    def test_destino_inexistente(self):
        with self.assertRaises(BM.ErroDestino):
            BM.exportar(os.path.join(self.destino, "pendrive_desconectado"))


class TestMigracao(Base):
    def test_outro_computador_traz_dados_arquivos_e_credenciais(self):
        self.popular()
        r = BM.exportar(self.destino, senha=SENHA, incluir_credenciais=True, kdf=KDF_RAPIDO)
        self.novo_computador()
        self.assertNotEqual(config("empresa"), "Empresa de Teste Ltda")
        p = BR.preparar(r["caminho"], SENHA)
        info = BR.informacoes(p)
        self.assertEqual((info["credenciais"], info["documentos"]), (1, 2))
        comp = BR.compatibilidade(p.manifesto)
        self.assertEqual(comp["bloqueios"], [])
        with mock.patch.object(BM, "computador", return_value="OUTRO-PC"):
            self.assertTrue(any("outro computador" in a for a in BR.compatibilidade(p.manifesto)["avisos"]))
        res = BR.importar(p)
        BR.descartar(p)
        self.assertEqual(res["resultado"], "concluido")
        self.assertEqual(res["credenciais"], 1)
        self.assertTrue(any("descartadas" in a for a in res["avisos"]))      # cofre de lá não abre aqui
        self.assertEqual(config("empresa"), "Empresa de Teste Ltda")
        self.assertEqual(database.conexao().execute("SELECT nome FROM portfolio_categorias").fetchone()[0], "Totens")
        self.assertEqual(C.obter("openai"), FICTICIA)                       # re-cifrada com a chave daqui
        novo_doc = os.path.join(database.BASE_DIR, "documentos_radar", "123", "edital.pdf")
        self.assertTrue(os.path.isfile(novo_doc))
        self.assertTrue(os.path.isfile(os.path.join(database.EXPORT_DIR, "pedidos_cotacao", "pedido.txt")))
        local = database.conexao().execute("SELECT arquivo_local FROM radar_documentos").fetchone()[0]
        self.assertEqual(os.path.realpath(local), os.path.realpath(novo_doc))
        self.assertTrue(os.path.isfile(res["copia_anterior"]))
        ops = [h["operacao"] for h in BM.historico()]
        self.assertIn("importacao", ops)

    def test_sem_senha_em_outro_computador_descarta_cofre_e_avisa(self):
        self.popular()
        r = BM.exportar(self.destino, incluir_arquivos=False)
        self.novo_computador()
        p = BR.preparar(r["caminho"])
        self.assertTrue(any("não traz credenciais" in a for a in BR.compatibilidade(p.manifesto)["avisos"]))
        res = BR.importar(p)
        BR.descartar(p)
        self.assertEqual(res["credenciais"], 0)
        self.assertIsNone(C.obter("openai"))
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM credenciais_api").fetchone()[0], 0)
        C.salvar("anthropic", FICTICIA)                     # o cofre novo funciona depois da importação
        self.assertEqual(C.obter("anthropic"), FICTICIA)

    def test_mesmo_computador_restaura_e_mantem_cofre(self):
        self.popular()
        r = BM.exportar(self.destino)
        gravar_config("empresa", "Alterada depois do backup")
        p = BR.preparar(r["caminho"])
        res = BR.importar(p)
        BR.descartar(p)
        self.assertEqual(res["avisos"], [a for a in res["avisos"] if "descartadas" not in a])
        self.assertEqual(config("empresa"), "Empresa de Teste Ltda")
        self.assertEqual(C.obter("openai"), FICTICIA)

    def test_importar_duas_vezes_e_documento_em_uso(self):
        """Arquivos iguais já presentes são mantidos; um documento bloqueado pelo Windows (WinError 5) não impede a
        importação: fica como estava e vira aviso."""
        self.popular()
        r = BM.exportar(self.destino)
        self.novo_computador()
        for _ in range(2):                              # importação repetida não regrava os mesmos arquivos
            p = BR.preparar(r["caminho"])
            res = BR.importar(p)
            BR.descartar(p)
            self.assertEqual(res["resultado"], "concluido")
        self.assertEqual(res["arquivos"], 0)
        doc = os.path.join(database.BASE_DIR, "documentos_radar", "123", "edital.pdf")
        with open(doc, "wb") as f:
            f.write(b"versao local diferente")
        gravar_config("empresa", "Outra")
        orig = BR._substituir

        def bloqueado(tmp, alvo, **kw):
            if alvo.endswith("edital.pdf"):
                raise PermissionError(5, "Acesso negado")
            return orig(tmp, alvo, **kw)
        p = BR.preparar(r["caminho"])
        with mock.patch.object(BR, "_substituir", side_effect=bloqueado):
            res = BR.importar(p)
        BR.descartar(p)
        self.assertEqual(res["resultado"], "concluido")
        self.assertTrue(any("em uso" in a for a in res["avisos"]))
        self.assertEqual(config("empresa"), "Empresa de Teste Ltda")
        with open(doc, "rb") as f:
            self.assertEqual(f.read(), b"versao local diferente")
        self.assertFalse(os.path.exists(doc + ".importando"))

    def test_substituir_tenta_de_novo(self):
        alvo = os.path.join(self.destino, "a.txt")
        tmp = alvo + ".importando"
        for caminho, txt in ((alvo, "velho"), (tmp, "novo")):
            with open(caminho, "w") as f:
                f.write(txt)
        os.chmod(alvo, 0o444)                           # somente leitura
        real, falhas = os.replace, []

        def replace(a, b):
            if not falhas:
                falhas.append(1)
                raise PermissionError(5, "Acesso negado")
            return real(a, b)
        with mock.patch.object(BR.os, "replace", side_effect=replace):
            BR._substituir(tmp, alvo, espera_s=0)
        with open(alvo) as f:
            self.assertEqual(f.read(), "novo")

    def test_falha_depois_do_ponto_sem_retorno_reverte(self):
        self.popular()
        r = BM.exportar(self.destino)
        gravar_config("empresa", "Dados atuais")
        p = BR.preparar(r["caminho"])
        with mock.patch.object(BR, "_validar_banco", side_effect=BR.ErroRestauracao("falha simulada")):
            with self.assertRaises(BR.ErroRestauracao) as ctx:
                BR.importar(p)
        BR.descartar(p)
        self.assertIn("recolocados", str(ctx.exception))
        self.assertEqual(config("empresa"), "Dados atuais")
        self.assertEqual(C.obter("openai"), FICTICIA)
        self.assertEqual(BM.historico()[0]["resultado"], "falha")

    def test_banco_mais_novo_que_o_programa_e_bloqueado(self):
        r = BM.exportar(self.destino)
        p = BR.preparar(r["caminho"])
        try:
            p.manifesto["versao_banco"] = database.VERSAO_ATUAL + 1
            self.assertTrue(BR.compatibilidade(p.manifesto)["bloqueios"])
            gravar_config("empresa", "Intocada")
            with self.assertRaises(BR.ErroCompatibilidade):
                BR.importar(p)
            self.assertEqual(config("empresa"), "Intocada")
        finally:
            BR.descartar(p)


class TestLocalizarEArquivoSqlite(Base):
    def test_localiza_pacotes_e_copias_do_banco(self):
        outra = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outra, True)
        r = BM.exportar(outra)
        os.makedirs(database.BACKUP_DIR, exist_ok=True)
        copia = os.path.join(database.BACKUP_DIR, "backup_20261213_100712.sqlite3")
        BM.copiar_banco(copia)
        with open(os.path.join(outra, "nada.sqlite3"), "wb") as f:      # fora da pasta de backups: ignorado
            f.write(b"x")
        achados = BM.localizar_backups([database.BACKUP_DIR, os.path.join(self.dir, "nao_existe"), outra,
                                        os.path.join(outra, "nao_existe")])
        self.assertEqual([a["arquivo"] for a in achados], [r["arquivo"], os.path.basename(copia)])
        self.assertEqual(achados[0]["tipo"], "Pacote")
        self.assertEqual(achados[1]["tipo"], "Cópia do banco")
        self.assertIn(database.BACKUP_DIR, BM.pastas_procura())

    def test_importa_copia_simples_do_banco(self):
        self.popular()
        copia = os.path.join(self.destino, "backup_20261213_100712.sqlite3")
        BM.copiar_banco(copia)
        self.novo_computador()
        p = BR.preparar(copia)
        self.assertEqual(BR.informacoes(p)["versao_banco"], database.VERSAO_ATUAL)
        res = BR.importar(p)
        BR.descartar(p)
        self.assertEqual(res["resultado"], "concluido")
        self.assertEqual(config("empresa"), "Empresa de Teste Ltda")
        self.assertIsNone(C.obter("openai"))                     # cofre do outro computador descartado

    def test_sqlite_que_nao_e_do_ativalicitei(self):
        alheio = os.path.join(self.destino, "outro.db")
        c = sqlite3.connect(alheio)
        c.execute("CREATE TABLE x (a)")
        c.commit()
        c.close()
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(alheio)


class TestExtracaoSegura(Base):
    def _zip(self, arquivos: dict, manifesto_arquivos=None):
        import hashlib
        caminho = os.path.join(self.destino, "AtivaLICITEI_Backup_teste.zip")
        lista = manifesto_arquivos if manifesto_arquivos is not None else [
            {"caminho": n, "tamanho": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in arquivos.items()]
        with zipfile.ZipFile(caminho, "w") as zf:
            for n, d in arquivos.items():
                zf.writestr(n, d)
            zf.writestr(BM.MANIFESTO, json.dumps({"formato": BM.FORMATO, "versao_formato": 1, "arquivos": lista}))
        return caminho

    def test_recusa_caminhos_perigosos(self):
        for nome in ("../fora.txt", "/abs.txt", "dados/../../x", "C:/win.txt", "outra_pasta/x.txt"):
            self.assertFalse(BR.nome_seguro(nome), nome)
        self.assertTrue(BR.nome_seguro("arquivos/exportacoes/a.xlsx"))
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(self._zip({"../fora.txt": b"x"}))

    def test_recusa_arquivo_fora_do_manifesto_e_sha_divergente(self):
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(self._zip({"dados/ativalicitei.db": b"x", "arquivos/exportacoes/extra": b"y"},
                                  manifesto_arquivos=[{"caminho": "dados/ativalicitei.db", "tamanho": 1,
                                                       "sha256": "0" * 64}]))
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(self._zip({"dados/ativalicitei.db": b"x"},
                                  manifesto_arquivos=[{"caminho": "dados/ativalicitei.db", "tamanho": 1,
                                                       "sha256": "0" * 64}]))

    def test_arquivo_que_nao_e_backup(self):
        lixo = os.path.join(self.destino, "qualquer.zip")
        with open(lixo, "wb") as f:
            f.write(b"isto nao e zip")
        with self.assertRaises(BR.ErroRestauracao):
            BR.preparar(lixo)
        self.assertEqual([n for n in os.listdir(tempfile.gettempdir())
                          if n.startswith(BM.PREFIXO_TMP + "importacao_") and
                          not os.listdir(os.path.join(tempfile.gettempdir(), n))], [])

    def test_cifrado_adulterado(self):
        r = BM.exportar(self.destino, senha=SENHA, kdf=KDF_RAPIDO)
        with open(r["caminho"], "r+b") as f:
            f.seek(-5, os.SEEK_END)
            f.write(b"XXXXX")
        with self.assertRaises(BC.ErroCripto):
            BR.preparar(r["caminho"], SENHA)


class TestBancoDoPacote(Base):
    def test_ajuste_remove_travas_e_estado_do_worker(self):
        con = database.conexao()
        with con:
            con.execute("INSERT INTO travas (nome, dono, adquirida_em, expira_em) VALUES ('x', 'y', '', '2999-01-01')")
        copia = os.path.join(self.destino, "c.db")
        BM.copiar_banco(copia)
        c = sqlite3.connect(copia)
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM travas").fetchone()[0], 0)
            self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        finally:
            c.close()


try:
    import tkinter as tk
except ImportError:  # pragma: no cover
    tk = None


class TestReinicio(unittest.TestCase):
    def test_comando_de_reinicio(self):
        import importlib
        try:
            backup_ui = importlib.import_module("backup_ui")
        except ImportError:
            self.skipTest("tkinter indisponível")
        chamadas = []
        app = mock.Mock()
        with mock.patch.object(database, "fechar"):
            backup_ui.reiniciar_programa(app, popen=lambda cmd, **kw: chamadas.append((cmd, kw)))
        self.assertTrue(chamadas[0][0][-1].endswith("main.py"))
        app.destroy.assert_called_once()
        app.withdraw.assert_called_once()
        self.assertIsNone(app.report_callback_exception(Exception, Exception("x"), None))   # erros silenciados

    def test_reinicio_sem_janelas_de_erro_com_eventos_pendentes(self):
        """Eventos que chegam a widgets destruídos durante o reinício não abrem "Erro inesperado"."""
        try:
            import backup_ui
            raiz = tk.Tk()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(str(exc))
        erros = []
        raiz.report_callback_exception = lambda *a: erros.append(a)
        filho = tk.Frame(raiz)
        filho.pack()

        def ao_destruir(_):
            filho.winfo_y()                     # widget já destruído: TclError como no Copiloto
        raiz.bind("<Destroy>", ao_destruir, add="+")
        with mock.patch.object(database, "fechar"):
            backup_ui.reiniciar_programa(raiz, popen=lambda *a, **k: None)
        self.assertEqual(erros, [])
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(backup_ui.comando_reinicio(), [sys.executable])


if __name__ == "__main__":
    unittest.main()


try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


@unittest.skipUnless(TEM_TK and C.aesgcm_disponivel(), "tkinter/display ou cryptography indisponível")
class TestTelaBackup(Base):
    def setUp(self):
        super().setUp()
        import estilo as E
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar)
        self.msgs, self.resposta = [], True
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1] if len(a) > 1 else k))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1] if len(a) > 1 else k))
        E.confirmar = lambda *a, **k: self.msgs.append(("confirmar", a[2] if len(a) > 2 else k)) or self.resposta
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)

    def tearDown(self):
        self.E.erro, self.E.info, self.E.confirmar = self._orig
        self.raiz.destroy()
        super().tearDown()

    def esperar(self, aba, limite=30):
        import time
        fim = time.monotonic() + limite
        while aba.ocupado and time.monotonic() < fim:
            self.raiz.update()
            time.sleep(0.02)
        self.assertFalse(aba.ocupado)

    def test_aba_dentro_de_configuracoes(self):
        from tkinter import ttk
        from main import DialogoPercentuais
        janela = DialogoPercentuais(self.raiz, aba="backup")
        abas = next(w for w in janela.winfo_children() if isinstance(w, ttk.Notebook))
        self.assertEqual(abas.tab(abas.select(), "text"), "Backup e migração")
        janela.destroy()

    def test_exportar_verificar_e_importar_pela_tela(self):
        import backup_ui
        self.popular()
        aba = backup_ui.AbaBackup(self.raiz)
        aba.v_destino.set(self.destino)
        aba.v_senha.set(SENHA)
        aba.v_senha2.set("outra-senha-1234")
        aba.exportar()
        self.assertEqual(self.msgs[-1][0], "erro")                    # confirmação diferente
        aba.v_senha2.set(SENHA)
        self.resposta = False                                         # não abrir a pasta
        with mock.patch.object(C, "kdf_padrao", return_value=KDF_RAPIDO):
            aba.exportar()
            self.esperar(aba)
        self.assertIn("Backup concluído", aba.lb_etapa.cget("text"))
        self.assertEqual(aba.v_senha.get(), "")                       # senha não fica na tela
        self.assertEqual(len(aba.tv.get_children()), 1)
        arquivo = os.path.join(self.destino, os.listdir(self.destino)[0])
        with mock.patch.object(BM, "pastas_procura", return_value=[self.destino]):
            aba.procurar_backups()
            for _ in range(100):
                self.raiz.update()
                if aba.achados:
                    break
                import time
                time.sleep(0.02)
        self.assertEqual(list(aba.achados.values()), [arquivo])
        aba.importar(arquivo, senha=SENHA, so_verificar=True)
        self.esperar(aba)
        self.assertIn("íntegro", self.msgs[-1][1] if isinstance(self.msgs[-1][1], str) else "")
        gravar_config("empresa", "Alterada")
        self.resposta = True
        with mock.patch.object(backup_ui, "reiniciar_programa") as reiniciar:
            aba.importar(arquivo, senha=SENHA)
            self.esperar(aba)               # preparação
            self.esperar(aba)               # importação (iniciada após a confirmação)
            reiniciar.assert_called_once()
        self.assertEqual(config("empresa"), "Empresa de Teste Ltda")
        self.assertTrue(any(t == "confirmar" and "Configurações gerais" in str(m)
                            for t, m in self.msgs))
