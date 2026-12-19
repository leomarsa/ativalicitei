"""Cofre de credenciais v3.2 (credenciais.py + fachada segredos.py): criptografia AES-256-GCM, ausência de texto puro
no banco, chave mestra fora do banco, migração idempotente do armazenamento anterior, atualização e exclusão,
adulteração detectada, falhas de decifragem, caminho DPAPI (simulado), exportação por senha, instalação limpa,
preservação dos dados, provedores de IA e Worker usando o cofre. Somente credenciais fictícias."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import credenciais as C  # noqa: E402
import database  # noqa: E402
import segredos  # noqa: E402

FICTICIA = "sk-teste-FICTICIA-0123456789abcdef"
KDF_RAPIDO = {"nome": "scrypt", "n": 2 ** 12, "r": 8, "p": 1}


@unittest.skipUnless(C.aesgcm_disponivel(), "biblioteca cryptography indisponível")
class Base(BaseBanco):
    def setUp(self):
        super().setUp()
        C.esquecer_chave_em_memoria()
        self._envs = {k: os.environ.pop(k, None) for k in segredos.VARIAVEIS.values()}

    def tearDown(self):
        C.esquecer_chave_em_memoria()
        for k, v in self._envs.items():
            if v is not None:
                os.environ[k] = v
        super().tearDown()

    def bytes_banco(self) -> bytes:
        con = database.conexao()
        con.execute("PRAGMA wal_checkpoint(FULL)")
        dados = b""
        for suf in ("", "-wal"):
            p = database.caminho_banco() + suf
            if os.path.exists(p):
                with open(p, "rb") as f:
                    dados += f.read()
        return dados


class TestCriptografia(Base):
    def test_cifra_decifra_e_sem_texto_puro(self):
        C.salvar("openai", FICTICIA)
        self.assertEqual(C.obter("openai"), FICTICIA)
        r = database.conexao().execute("SELECT * FROM credenciais_api").fetchone()
        self.assertEqual(r["metodo_criptografia"], "dpapi+aes-256-gcm" if C._windows() else "aes-256-gcm+arquivo-local")
        self.assertTrue(bytes(r["valor_criptografado"]).startswith(C.CABECALHO))
        self.assertNotIn(FICTICIA.encode(), self.bytes_banco())
        self.assertNotIn(b"FICTICIA", self.bytes_banco())
        # chave mestra: o banco guarda só o marcador, nunca os 32 bytes
        _, chave = C.chave_mestra()
        m = database.conexao().execute("SELECT chave_protegida FROM credenciais_chave_mestra").fetchone()[0]
        self.assertNotEqual(bytes(m), chave)
        self.assertNotIn(chave, self.bytes_banco())

    def test_nonce_aleatorio(self):
        a, _, _ = C.cifrar(FICTICIA, "OpenAI", "openai")
        b, _, _ = C.cifrar(FICTICIA, "OpenAI", "openai")
        self.assertNotEqual(a, b)

    def test_adulteracao_detectada(self):
        C.salvar("openai", FICTICIA)
        con = database.conexao()
        blob = bytearray(con.execute("SELECT valor_criptografado FROM credenciais_api").fetchone()[0])
        blob[-1] ^= 0x01
        with con:
            con.execute("UPDATE credenciais_api SET valor_criptografado = ?", (bytes(blob),))
        with self.assertRaises(C.ErroCredencial) as cm:
            C.obter("openai")
        self.assertIn("Cadastre-a novamente", str(cm.exception))
        self.assertIsNone(segredos.obter("openai"))
        self.assertIn("ilegível", segredos.origem("openai"))
        self.assertTrue(any(e["acao"] == "falha" for e in C.eventos()))

    def test_troca_de_linhas_detectada(self):
        C.salvar("openai", FICTICIA)
        C.salvar("groq", "gsk-outra-ficticia-000000")
        con = database.conexao()
        b_openai = con.execute("SELECT valor_criptografado FROM credenciais_api WHERE nome_credencial='openai'").fetchone()[0]
        with con:
            con.execute("UPDATE credenciais_api SET valor_criptografado = ? WHERE nome_credencial = 'groq'", (b_openai,))
        with self.assertRaises(C.ErroCredencial):
            C.obter("groq")

    def test_chave_mestra_perdida(self):
        C.salvar("openai", FICTICIA)
        C.esquecer_chave_em_memoria()
        if C._windows():
            con = database.conexao()
            with con:
                con.execute("UPDATE credenciais_chave_mestra SET chave_protegida = ?", (b"DPAPI invalid",))
        else:
            os.remove(C._arquivo_mestra())
        with self.assertRaises(C.ErroCredencial):
            C.obter("openai")
        self.assertTrue(C.listar()[0]["integridade"].startswith("ilegível"))

    def test_nome_desconhecido_negado(self):
        with self.assertRaises(C.ErroCredencial):
            C.obter("../../etc/passwd")
        with self.assertRaises(C.ErroCredencial):
            C.salvar("qualquer", "x")


class TestOperacoes(Base):
    def test_atualizar_desativar_excluir_e_mascara(self):
        C.salvar("evolution", "chave-evolution-ficticia-1")
        C.salvar("evolution", "chave-evolution-ficticia-2")
        self.assertEqual(C.obter("evolution"), "chave-evolution-ficticia-2")
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM credenciais_api").fetchone()[0], 1)
        linha = C.listar()[0]
        self.assertEqual(linha["mascarada"], "cha••••••ia-2")
        self.assertNotIn("chave-evolution-ficticia-2", repr(C.listar()))
        C.ativar("evolution", False)
        self.assertIsNone(C.obter("evolution"))
        self.assertIsNone(segredos.obter("evolution"))
        C.ativar("evolution", True)
        self.assertTrue(C.excluir("evolution"))
        self.assertIsNone(segredos.obter("evolution"))
        acoes = [e["acao"] for e in C.eventos()]
        for a in ("cadastro", "alteracao", "desativacao", "ativacao", "exclusao"):
            self.assertIn(a, acoes)
        self.assertNotIn("ficticia", repr(C.eventos()))

    def test_valores_invalidos(self):
        for v in ("", "a\nb", "x" * 5000):
            with self.assertRaises(C.ErroCredencial):
                C.salvar("openai", v)

    def test_credencial_personalizada(self):
        C.salvar("custom_buscador", "tok-ficticio-123456", provedor="Buscador X")
        self.assertEqual(C.obter("custom_buscador"), "tok-ficticio-123456")
        self.assertEqual(C.integracao("custom_buscador").provedor, "Buscador X")

    def test_teste_de_conexao_sem_vazar_chave(self):
        C.salvar("awesomeapi", "token-awesome-ficticio-99")
        import dashboard_api

        def falha(chave, dias=1):
            raise RuntimeError(f"HTTP 401 para a chave {chave}")
        with mock.patch.object(dashboard_api, "cambio_awesome", falha):
            ok, msg = C.testar("awesomeapi")
        self.assertFalse(ok)
        self.assertNotIn("token-awesome-ficticio-99", msg)
        self.assertIn("Falha", C.listar()[0]["status_conexao"])
        with mock.patch.object(dashboard_api, "cambio_awesome", lambda chave, dias=1: {"atual": 5.1}):
            ok, msg = C.testar("awesomeapi")
        self.assertTrue(ok)
        self.assertTrue(C.listar()[0]["ultimo_teste"])


class TestMigracao(Base):
    def test_migracao_idempotente_e_conferida(self):
        segredos._legado_salvar("gemini", "gemini-ficticia-0000001")
        segredos._legado_salvar("rotas_ors", "ors-ficticia-0000002")
        r1 = C.migrar_legado()
        self.assertEqual(sorted(n for n, ok, _ in r1 if ok), ["gemini", "rotas_ors"])
        self.assertEqual(C.migrar_legado(), [])                      # idempotente
        self.assertEqual(C.obter("gemini"), "gemini-ficticia-0000001")
        self.assertTrue(os.path.exists(segredos._arquivo("gemini")))   # anterior preservado até o usuário pedir
        self.assertEqual(sorted(n for n, _ in C.legado_pendente()), ["gemini", "rotas_ors"])
        self.assertTrue(C.remover_legado("gemini"))
        self.assertFalse(os.path.exists(segredos._arquivo("gemini")))
        self.assertEqual(segredos.obter("gemini"), "gemini-ficticia-0000001")
        origem = database.conexao().execute(
            "SELECT origem FROM credenciais_api WHERE nome_credencial='gemini'").fetchone()[0]
        self.assertTrue(origem.startswith("migracao:"))

    def test_remover_legado_recusa_se_diferente(self):
        segredos._legado_salvar("groq", "groq-antiga-000000001")
        C.migrar_legado()
        C.salvar("groq", "groq-nova-0000000002")
        with self.assertRaises(C.ErroCredencial):
            C.remover_legado("groq")
        self.assertTrue(os.path.exists(segredos._arquivo("groq")))

    def test_variavel_de_ambiente_nao_e_copiada(self):
        os.environ["GROQ_API_KEY"] = "do-ambiente"
        try:
            C.migrar_legado()
            self.assertFalse(C.existe("groq"))
            self.assertEqual(segredos.obter("groq"), "do-ambiente")
        finally:
            os.environ.pop("GROQ_API_KEY", None)


class TestDPAPISimulada(Base):
    """Caminhos do Windows com a DPAPI simulada (reversível com entropia), sem chamar o sistema."""

    def setUp(self):
        super().setUp()

        def dpapi(dados, proteger, entropia=b""):
            if proteger:
                return b"DPAPI" + entropia[:8] + dados[::-1]
            if not dados.startswith(b"DPAPI" + entropia[:8]):
                raise C.ErroCredencial("entropia diferente")
            return dados[5 + len(entropia[:8]):][::-1]
        self.p = [mock.patch.object(C, "_windows", lambda: True), mock.patch.object(C, "_dpapi", dpapi)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        super().tearDown()

    def test_dpapi_mais_aesgcm(self):
        C.salvar("anthropic", FICTICIA)
        r = database.conexao().execute("SELECT metodo_criptografia FROM credenciais_api").fetchone()[0]
        self.assertEqual(r, "dpapi+aes-256-gcm")
        m = database.conexao().execute("SELECT metodo_protecao FROM credenciais_chave_mestra").fetchone()[0]
        self.assertEqual(m, "dpapi")
        C.esquecer_chave_em_memoria()
        self.assertEqual(C.obter("anthropic"), FICTICIA)
        self.assertEqual(C.rotacionar_chave(), 1)
        self.assertEqual(C.obter("anthropic"), FICTICIA)
        self.assertEqual(database.conexao().execute("SELECT versao_criptografia FROM credenciais_api").fetchone()[0], 2)

    def test_somente_dpapi_sem_cryptography(self):
        with mock.patch.object(C, "aesgcm_disponivel", lambda: False):
            C.salvar("anthropic", FICTICIA)
            r = database.conexao().execute("SELECT metodo_criptografia FROM credenciais_api").fetchone()[0]
            self.assertEqual(r, "dpapi")
            self.assertEqual(C.obter("anthropic"), FICTICIA)


class TestExportacao(Base):
    def test_exportar_importar_e_senha_errada(self):
        C.salvar("openai", FICTICIA)
        C.salvar("evolution", "evo-ficticia-000000001")
        arq = os.path.join(self.dir, "cred.alcred")
        with self.assertRaises(C.ErroCredencial):
            C.exportar(arq, "curta", kdf=KDF_RAPIDO)
        self.assertEqual(C.exportar(arq, "Senha-Forte-2026!", kdf=KDF_RAPIDO), 2)
        with open(arq, "rb") as f:
            conteudo = f.read()
        self.assertNotIn(FICTICIA.encode(), conteudo)
        with self.assertRaises(C.ErroCredencial):
            C.ler_exportacao(arq, "senha-errada-123")
        dados = C.ler_exportacao(arq, "Senha-Forte-2026!")
        C.excluir("openai")
        self.assertEqual(C.importar(dados), 2)
        self.assertEqual(C.obter("openai"), FICTICIA)

    def test_arquivo_corrompido(self):
        arq = os.path.join(self.dir, "x.alcred")
        with open(arq, "w") as f:
            f.write("{nao e json")
        with self.assertRaises(C.ErroCredencial):
            C.ler_exportacao(arq, "qualquer-senha-123")


class TestInstalacaoEIntegracao(Base):
    def test_instalacao_limpa_sem_credenciais(self):
        con = database.conexao()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM credenciais_api").fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM credenciais_chave_mestra").fetchone()[0], 0)
        self.assertGreaterEqual(con.execute("PRAGMA user_version").fetchone()[0], 18)

    def test_dados_preservados_na_reabertura(self):
        con = database.conexao()
        with con:
            con.execute("INSERT INTO licitacoes (numero, orgao) VALUES ('PE 1/2026', 'Órgão')")
        C.salvar("openai", FICTICIA)
        caminho = database.caminho_banco()
        database.fechar()
        C.esquecer_chave_em_memoria()
        database.inicializar(caminho)
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM licitacoes WHERE numero='PE 1/2026'").fetchone()[0], 1)
        self.assertEqual(C.obter("openai"), FICTICIA)

    def test_provedores_de_ia_leem_do_cofre(self):
        import ia_provedores as IP
        C.salvar("groq", "gsk-ficticia-000000000001")
        p = next(x for x in IP.listar() if x.tipo == "groq")
        self.assertEqual(p.chave(), "gsk-ficticia-000000000001")

    def test_worker_prepara_o_cofre(self):
        import worker
        chamado = []
        with mock.patch.object(worker, "configurar_log", lambda *a, **k: None), \
                mock.patch.object(worker.database, "inicializar", lambda *a, **k: None), \
                mock.patch.object(C, "preparar", lambda: chamado.append(1) or []), \
                mock.patch.object(worker, "Worker", lambda: NS(uma_vez=lambda: 0)):
            self.assertEqual(worker.main(["--uma-vez"]), 0)
        self.assertEqual(chamado, [1])

    def test_preparar_cria_chave_e_migra(self):
        segredos._legado_salvar("awesomeapi", "awesome-ficticia-00001")
        r = C.preparar()
        self.assertEqual([n for n, ok, _ in r if ok], ["awesomeapi"])
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM credenciais_chave_mestra").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
