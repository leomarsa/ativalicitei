"""Testes do provedor "Claude — Anthropic": semeio/migração, autorizações, limite de gastos, chamada pelo SDK
oficial (cliente simulado), recusa, créditos esgotados, erros sem repetição e alternância para o próximo provedor.
Nenhuma chamada real é feita (a integração real é testada à parte, com a chave do usuário)."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database  # noqa: E402
import ia_provedores as IP  # noqa: E402
import segredos  # noqa: E402

try:
    import anthropic
    import httpx2
except ImportError:  # pragma: no cover
    anthropic = httpx2 = None

ESQ = {"type": "object", "additionalProperties": False, "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
CHAVE = "sk-ant-" + "teste-sem-credencial"


def mensagem(texto='{"ok": true}', stop="end_turn", ent=1200, sai=300):
    return SimpleNamespace(
        stop_reason=stop, stop_details=None,
        content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=texto)],
        usage=SimpleNamespace(input_tokens=ent, output_tokens=sai, cache_creation_input_tokens=0,
                              cache_read_input_tokens=0))


class FluxoFalso:
    def __init__(self, resultado):
        self.resultado = resultado

    def __enter__(self):
        if isinstance(self.resultado, Exception):
            raise self.resultado
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.resultado


class ClienteFalso:
    def __init__(self, teste):
        self.teste = teste
        self.messages = self

    def stream(self, **kw):
        self.teste.requisicoes.append(kw)
        fila = self.teste.respostas
        r = fila.pop(0) if len(fila) > 1 else fila[0]
        return FluxoFalso(r)


def erro_api(cls, status, tipo, msg, cab=None):
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    resp = httpx2.Response(status, request=req, headers=cab or {})
    return cls(msg, response=resp, body={"type": "error", "error": {"type": tipo, "message": msg}})


@unittest.skipIf(anthropic is None, "SDK anthropic não instalado")
class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        database.fechar()
        self._bk = database.BACKUP_DIR
        database.BACKUP_DIR = self.dir
        self._obter, self._cli, self._dormir, self._http = (IP.segredos.obter, IP._cliente_anthropic, IP._dormir,
                                                            IP._http)
        IP.segredos.obter = lambda nome: None
        database.inicializar(os.path.join(self.dir, "t.db"))
        IP.segredos.obter = lambda nome: CHAVE if nome == "anthropic" else None
        IP._dormir = lambda s: None
        IP.autorizar_nuvem(True)
        self.requisicoes, self.respostas, self.clientes = [], [mensagem()], []

        def cliente(chave, endpoint, timeout):
            self.clientes.append((chave, endpoint, timeout))
            return ClienteFalso(self)
        IP._cliente_anthropic = cliente
        IP._http = lambda *a, **k: (_ for _ in ()).throw(AssertionError("HTTP inesperado"))

    def tearDown(self):
        IP.segredos.obter, IP._cliente_anthropic, IP._dormir, IP._http = (self._obter, self._cli, self._dormir,
                                                                          self._http)
        database.fechar()
        database.BACKUP_DIR = self._bk
        shutil.rmtree(self.dir, ignore_errors=True)

    def claude(self, **mudar):
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        for k, v in mudar.items():
            setattr(p, k, v)
        IP.salvar(p)
        return IP.obter(p.id)

    def so_claude(self, **mudar):
        for p in IP.listar():
            if p.tipo != "anthropic" and p.ativo:
                p.ativo = False
                IP.salvar(p)
        return self.claude(ativo=True, pago_autorizado=True, **mudar)

    def executar(self):
        return IP.executar({"item": "notebook", "custo": "3500.00"}, "instr", ESQ, lic_id=None)


class TestSemeio(Base):
    def test_claude_semeado_inativo_pago_e_sem_autorizacao(self):
        self.assertEqual(len(IP.listar()), len(IP.PADROES))
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        self.assertEqual((p.nome, p.modelo, p.modalidade), ("Claude — Anthropic", "claude-opus-5-5", "paga"))
        self.assertFalse(p.ativo)
        self.assertFalse(p.pago_autorizado)
        self.assertEqual((p.custo_entrada_1m, p.custo_saida_1m), (Decimal("4"), Decimal("20")))
        self.assertIsNone(p.limite_custo_mes)
        self.assertEqual(IP.ordenados()[-1].modalidade, "paga")     # pagos por último

    def test_modelos_oficiais(self):
        self.assertEqual(set(IP.MODELOS_CLAUDE), {"claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"})

    def test_modalidade_obrigatoriamente_paga(self):
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        p.modalidade = "gratuita"
        self.assertTrue(any("paga" in e.lower() for e in IP.validar(p)))

    def test_limite_de_gastos_exige_custos(self):
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        p.custo_entrada_1m, p.limite_custo_mes = None, Decimal("5")
        self.assertTrue(any("custos por milhão" in e for e in IP.validar(p)))


@unittest.skipIf(anthropic is None, "SDK anthropic não instalado")
class TestMigracaoV9(unittest.TestCase):
    def test_banco_v8_recebe_claude_sem_alterar_os_outros(self):
        d = tempfile.mkdtemp()
        bk = database.BACKUP_DIR
        try:
            database.fechar()
            database.BACKUP_DIR = d
            caminho = os.path.join(d, "v8.db")
            con = sqlite3.connect(caminho)
            for n in sorted(database.MIGRACOES):
                if n <= 8:
                    con.executescript(database.MIGRACOES[n])
            con.execute("PRAGMA user_version = 8")
            for i, (tipo, dd) in enumerate((tipo, IP.PADROES[tipo]) for tipo in ("gemini", "groq", "openrouter", "ollama", "openai")):
                con.execute("INSERT INTO provedores_ia (nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, "
                            "pago_autorizado, limite_tokens_mes) VALUES (?,?,?,?,?,?,?,?,?)",
                            (dd["nome"], tipo, dd["endpoint"], dd["modelo"] + "-meu", i + 1, 1, dd["modalidade"],
                             1 if dd["modalidade"] == "paga" else 0, 1000 * (i + 1)))
            con.commit()
            antes = [tuple(r) for r in con.execute("SELECT * FROM provedores_ia ORDER BY id")]
            con.close()
            con = database.inicializar(caminho)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
            depois = [tuple(r)[:len(antes[0])] for r in con.execute("SELECT * FROM provedores_ia ORDER BY id")]
            self.assertEqual(depois[:5], antes)                       # nada muda nos provedores existentes
            self.assertEqual(len(depois), len(IP.PADROES))
            c = con.execute("SELECT * FROM provedores_ia WHERE tipo='anthropic'").fetchone()
            self.assertEqual((c["ativo"], c["pago_autorizado"], c["prioridade"]), (0, 0, 6))
            # excluído pelo usuário: não volta na próxima abertura
            con.execute("DELETE FROM provedores_ia WHERE tipo='anthropic'")
            con.commit()
            database.fechar()
            con = database.inicializar(caminho)
            self.assertIsNone(con.execute("SELECT 1 FROM provedores_ia WHERE tipo='anthropic'").fetchone())
            self.assertTrue(any(f.startswith("backup_") and f.endswith(".sqlite3")
                                for f in os.listdir(d)))
        finally:
            database.fechar()
            database.BACKUP_DIR = bk
            shutil.rmtree(d, ignore_errors=True)


class TestAutorizacao(Base):
    def test_pago_sem_autorizacao_nao_e_usado(self):
        p = self.claude(ativo=True, pago_autorizado=False)
        self.assertEqual(IP.elegibilidade(p), "modelo pago sem autorização prévia")

    def test_sem_autorizacao_de_nuvem(self):
        p = self.so_claude()
        IP.autorizar_nuvem(False)
        self.assertIn("nuvem", IP.elegibilidade(p))
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(self.requisicoes, [])

    def test_sem_chave(self):
        p = self.so_claude()
        IP.segredos.obter = lambda nome: None
        self.assertEqual(IP.elegibilidade(p), "chave de API não configurada")


class TestChamada(Base):
    def test_requisicao_pelo_sdk_com_esquema_json_e_sem_ferramentas(self):
        self.so_claude(modelo="claude-sonnet-5-5")
        r = self.executar()
        self.assertEqual((r.provedor, r.modelo, r.dados), ("Claude — Anthropic", "claude-sonnet-5-5", {"ok": True}))
        kw = self.requisicoes[0]
        self.assertEqual(kw["model"], "claude-sonnet-5-5")
        self.assertEqual(kw["system"], "instr")
        self.assertEqual(kw["output_config"], {"format": {"type": "json_schema", "schema": ESQ}})
        self.assertNotIn("tools", kw)                 # sem ferramentas: não executa comandos nem altera arquivos
        self.assertIn('"custo": "3500.00"', kw["messages"][0]["content"])
        self.assertEqual(self.clientes[0], (CHAVE, "https://api.anthropic.com", 180))
        self.assertEqual(r.uso, {"entrada": 1200, "saida": 300, "total": 1500})
        log = database.conexao().execute("SELECT provedor, sucesso, custo_estimado, motivo FROM uso_ia").fetchone()
        # 1200 * 4 / 1M + 300 * 20 / 1M = 0.0108
        self.assertEqual(tuple(log), ("Claude — Anthropic", 1, "0.010800", "ok"))

    def test_cliente_real_sem_novas_tentativas_no_sdk(self):
        IP._cliente_anthropic = self._cli
        c = IP._cliente_anthropic("x", "https://api.anthropic.com", 30)
        self.assertEqual(c.max_retries, 0)

    def test_recusa_passa_ao_proximo_provedor(self):
        self.so_claude(prioridade=0)                       # Claude antes do OpenAI (ambos pagos)
        oa = next(p for p in IP.listar() if p.tipo == "openai")
        oa.ativo = oa.pago_autorizado = True
        IP.salvar(oa)
        IP.segredos.obter = lambda nome: CHAVE if nome == "anthropic" else ("sk-oa" if nome == "openai" else None)
        self.respostas = [mensagem(stop="refusal")]
        IP._http = lambda *a, **k: {"status": "completed", "usage": {}, "output": [{"type": "message", "content": [
            {"type": "output_text", "text": '{"ok": true}'}]}]}
        r = self.executar()
        self.assertEqual(r.provedor, "OpenAI (ChatGPT)")
        self.assertEqual(len(self.requisicoes), 1)
        self.assertIn("recusou", r.tentativas[0]["motivo"])

    def test_limite_de_tokens(self):
        self.so_claude()
        self.respostas = [mensagem('{"ok": tr', stop="max_tokens")]
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        self.assertIn("limite de tokens", str(ctx.exception))

    def test_creditos_esgotados_nao_repete_e_pausa(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.BadRequestError, 400, "invalid_request_error",
                                   "Your credit balance is too low to access the Anthropic API.")]
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(len(self.requisicoes), 1)
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        self.assertIn("créditos", p.ultimo_erro)
        self.assertIn("em pausa", IP.elegibilidade(p))
        with self.assertRaises(IP.SemIADisponivel):     # nova análise: nem tenta
            self.executar()
        self.assertEqual(len(self.requisicoes), 1)

    def test_402_billing(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.APIStatusError, 402, "billing_error", "billing")]
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(len(self.requisicoes), 1)

    def test_requisicao_invalida_nao_e_repetida(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.BadRequestError, 400, "invalid_request_error", "schema inválido")]
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        self.assertEqual(len(self.requisicoes), 1)
        self.assertIn("HTTP 400", str(ctx.exception))

    def test_chave_recusada(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.AuthenticationError, 401, "authentication_error", "invalid x-api-key")]
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        self.assertIn("chave recusada", str(ctx.exception))
        self.assertEqual(len(self.requisicoes), 1)

    def test_sobrecarga_tenta_de_novo_com_limite(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.OverloadedError, 529, "overloaded_error", "Overloaded")]
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(len(self.requisicoes), 2)        # max_tentativas = 2
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        self.assertIn("em pausa", IP.elegibilidade(p))

    def test_sobrecarga_depois_sucesso(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.OverloadedError, 529, "overloaded_error", "Overloaded"), mensagem()]
        r = self.executar()
        self.assertEqual(r.dados, {"ok": True})
        self.assertEqual(len(self.requisicoes), 2)

    def test_429_respeita_retry_after(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.RateLimitError, 429, "rate_limit_error", "rate limited",
                                   {"retry-after": "30"})]
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(len(self.requisicoes), 1)
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        self.assertIsNotNone(p.indisponivel_ate)

    def test_sem_conexao(self):
        self.so_claude()
        self.respostas = [anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))]
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        self.assertIn("sem conexão", str(ctx.exception))

    def test_chave_nunca_vai_para_o_registro(self):
        self.so_claude()
        self.respostas = [erro_api(anthropic.AuthenticationError, 401, "authentication_error", "invalid x-api-key")]
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.respostas = [mensagem()]
        IP.liberar(next(p for p in IP.listar() if p.tipo == "anthropic").id)
        self.executar()
        con = database.conexao()
        texto = json.dumps([list(r) for r in con.execute("SELECT * FROM uso_ia")] +
                           [list(r) for r in con.execute("SELECT * FROM provedores_ia")] +
                           [list(r) for r in con.execute("SELECT * FROM configuracoes")], default=str)
        self.assertNotIn(CHAVE, texto)
        self.assertNotIn("SEGREDO", texto)

    def test_teste_de_conexao(self):
        p = self.so_claude()
        txt = IP.testar(p)
        self.assertIn("Claude — Anthropic respondeu", txt)
        self.assertEqual(self.requisicoes[0]["max_tokens"], 1024)


class TestLimiteGastos(Base):
    def _gasto(self, valor):
        con = database.conexao()
        with con:
            con.execute("INSERT INTO uso_ia (licitacao_id, modelo, tokens_entrada, tokens_saida, tokens_total, provedor,"
                        " sucesso, motivo, tempo_ms, custo_estimado) VALUES (NULL,'claude-opus-5-5',0,0,0,"
                        "'Claude — Anthropic',1,'ok',1,?)", (valor,))

    def test_limite_atingido_bloqueia(self):
        self.so_claude(limite_custo_mes=Decimal("1.00"))
        self._gasto("0.60")
        self._gasto("0.40")
        p = next(p for p in IP.listar() if p.tipo == "anthropic")
        self.assertIn("limite de gastos", IP.elegibilidade(p))
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(self.requisicoes, [])

    def test_chamada_que_poderia_ultrapassar_e_ignorada(self):
        # pior caso: 16000 tokens de saída * US$ 20/1M = US$ 0,32 > saldo de US$ 0,10
        self.so_claude(limite_custo_mes=Decimal("1.00"))
        self._gasto("0.90")
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        self.assertIn("ultrapassar o limite de gastos", str(ctx.exception))
        self.assertEqual(self.requisicoes, [])

    def test_dentro_do_limite(self):
        self.so_claude(limite_custo_mes=Decimal("5"))
        self._gasto("1.00")
        self.assertEqual(self.executar().provedor, "Claude — Anthropic")
        self.assertEqual(IP.custo_mes(next(p for p in IP.listar() if p.tipo == "anthropic")), Decimal("1.0108"))


class TestSegredos(unittest.TestCase):
    """v3.2: segredos.py é a fachada do cofre criptografado (credenciais.py); o armazenamento anterior só é lido
    (e migrado com conferência)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._env = os.environ.get("APPDATA"), os.environ.pop("ANTHROPIC_API_KEY", None)
        os.environ["APPDATA"] = self.dir
        import credenciais
        credenciais.esquecer_chave_em_memoria()
        database.fechar()
        database.inicializar(os.path.join(self.dir, "t.db"))

    def tearDown(self):
        import credenciais
        database.fechar()
        credenciais.esquecer_chave_em_memoria()
        if self._env[0] is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = self._env[0]
        if self._env[1] is not None:
            os.environ["ANTHROPIC_API_KEY"] = self._env[1]
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_variavel_de_ambiente_tem_prioridade(self):
        segredos.salvar("anthropic", "cofre-1234567890")
        os.environ["ANTHROPIC_API_KEY"] = "ambiente"
        try:
            self.assertEqual(segredos.obter("anthropic"), "ambiente")
            self.assertIn("ANTHROPIC_API_KEY", segredos.origem("anthropic"))
        finally:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        self.assertEqual(segredos.obter("anthropic"), "cofre-1234567890")

    def test_salvar_vai_para_o_cofre_e_nao_para_o_anterior(self):
        cofre = {}
        orig = (segredos._windows, segredos._cred_gravar, segredos._cred_ler, segredos._cred_apagar)
        segredos._windows = lambda: True
        segredos._cred_gravar = lambda n, v: cofre.__setitem__(n, v) or True
        segredos._cred_ler = lambda n: cofre.get(n)
        segredos._cred_apagar = lambda n: cofre.pop(n, None)
        try:
            segredos.salvar("anthropic", "sk-ant-x-0000000000")
            self.assertEqual(cofre, {})                                          # nada no mecanismo anterior
            self.assertFalse(os.path.exists(segredos._arquivo("anthropic")))
            self.assertEqual(segredos.obter("anthropic"), "sk-ant-x-0000000000")
            self.assertEqual(segredos.origem("anthropic"), "cofre criptografado (SQLite)")
            bruto = database.conexao().execute("SELECT valor_criptografado FROM credenciais_api").fetchone()[0]
            self.assertNotIn(b"sk-ant-x", bytes(bruto))
            segredos.salvar("anthropic", "")
            self.assertEqual(segredos.origem("anthropic"), "não configurada")
        finally:
            segredos._windows, segredos._cred_gravar, segredos._cred_ler, segredos._cred_apagar = orig

    def test_chave_do_gerenciador_anterior_e_migrada_sem_apagar(self):
        cofre = {"anthropic": "sk-ant-antiga-123456"}
        orig = (segredos._windows, segredos._cred_ler, segredos._cred_apagar)
        segredos._windows = lambda: True
        segredos._cred_ler = lambda n: cofre.get(n)
        segredos._cred_apagar = lambda n: cofre.pop(n, None)
        import credenciais
        try:
            self.assertEqual(segredos.obter("anthropic"), "sk-ant-antiga-123456")
            self.assertTrue(credenciais.existe("anthropic"))
            self.assertIn("anthropic", cofre)                                    # anterior preservado
            self.assertEqual([n for n, _ in credenciais.legado_pendente()], ["anthropic"])
            self.assertTrue(credenciais.remover_legado("anthropic"))
            self.assertEqual(cofre, {})
            self.assertEqual(segredos.obter("anthropic"), "sk-ant-antiga-123456")
        finally:
            segredos._windows, segredos._cred_ler, segredos._cred_apagar = orig


if __name__ == "__main__":
    unittest.main()
