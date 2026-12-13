"""Testes do gerenciador de provedores de IA: alternância automática, créditos esgotados, todos fora do ar,
autorizações (nuvem/pago) e bloqueio de modelo pago no OpenRouter gratuito. HTTP sempre simulado."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database  # noqa: E402
import ia_provedores as IP  # noqa: E402

ESQ = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
RESPOSTA_OK = json.dumps({"ok": True})


def resposta(tipo, texto=RESPOSTA_OK):
    if tipo == "gemini":
        return {"candidates": [{"content": {"parts": [{"text": texto}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20}}
    if tipo == "ollama":
        return {"message": {"content": texto}, "prompt_eval_count": 50, "eval_count": 10}
    if tipo == "openai":
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": texto}]}],
                "usage": {"input_tokens": 80, "output_tokens": 15}}
    return {"choices": [{"message": {"content": texto}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 12}}


def tipo_da_url(url):
    for t, frag in (("gemini", "generativelanguage"), ("groq", "groq.com"), ("openrouter", "openrouter.ai"),
                    ("ollama", "localhost"), ("openai", "api.openai.com")):
        if frag in url:
            return t


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        database.fechar()
        self._bk = database.BACKUP_DIR
        database.BACKUP_DIR = self.dir
        self._obter, self._http, self._dormir = IP.segredos.obter, IP._http, IP._dormir
        IP.segredos.obter = lambda nome: None       # nenhuma chave no semeio
        database.inicializar(os.path.join(self.dir, "t.db"))
        IP.segredos.obter = lambda nome: "CHAVE-" + nome
        IP._dormir = lambda s: None
        IP.autorizar_nuvem(True)
        self.chamadas = []
        self.comportamento = {}          # tipo -> lista de ações ("ok" | ErroProvedor | texto)

        def http(metodo, url, corpo=None, cab=None, timeout=60):
            t = tipo_da_url(url)
            self.chamadas.append(t)
            fila = self.comportamento.get(t, ["ok"])
            acao = fila.pop(0) if len(fila) > 1 else fila[0]
            if isinstance(acao, Exception):
                raise acao
            if acao == "ok":
                return resposta(t)
            return resposta(t, acao)
        IP._http = http

    def tearDown(self):
        IP.segredos.obter, IP._http, IP._dormir = self._obter, self._http, self._dormir
        database.fechar()
        database.BACKUP_DIR = self._bk
        shutil.rmtree(self.dir, ignore_errors=True)

    def prov(self, tipo):
        return next(p for p in IP.listar() if p.tipo == tipo)

    def executar(self):
        return IP.executar({"x": 1}, "instr", ESQ, validar_fn=None, lic_id=None)


class TestSemeio(Base):
    def test_cinco_provedores_gratuitos_primeiro(self):
        ps = IP.listar()
        self.assertEqual({p.tipo for p in ps}, {"gemini", "groq", "openrouter", "ollama", "openai", "anthropic"})
        o = self.prov("openai")
        self.assertFalse(o.ativo)                    # sem chave anterior: não ativa pago
        self.assertFalse(o.pago_autorizado)
        self.assertTrue(self.prov("openrouter").modelo.endswith(":free"))
        self.assertEqual(IP.ordenados()[-1].modalidade, "paga")


class TestAlternancia(Base):
    def test_primeiro_disponivel(self):
        r = self.executar()
        self.assertEqual(r.provedor, "Google Gemini")
        self.assertEqual(self.chamadas, ["gemini"])
        log = database.conexao().execute("SELECT provedor, sucesso, tokens_total, custo_estimado FROM uso_ia").fetchall()
        self.assertEqual(tuple(log[0]), ("Google Gemini", 1, 120, "0"))

    def test_creditos_esgotados_nao_repete_e_pausa(self):
        self.comportamento["gemini"] = [IP.classificar(429, '{"error":{"status":"RESOURCE_EXHAUSTED","message":'
                                                             '"You exceeded your current quota"}}')]
        r = self.executar()
        self.assertEqual(r.provedor, "GroqCloud")
        self.assertEqual(self.chamadas, ["gemini", "groq"])     # uma única tentativa no Gemini
        g = self.prov("gemini")
        self.assertIsNotNone(g.indisponivel_ate)
        self.assertIn("em pausa", IP.elegibilidade(g))
        self.chamadas.clear()
        self.executar()
        self.assertEqual(self.chamadas, ["groq"])                # pausado: nem tenta

    def test_402_openrouter(self):
        e = IP.classificar(402, '{"error":{"code":402,"message":"Insufficient credits"}}')
        self.assertEqual(e.categoria, "creditos")

    def test_rate_limit_respeita_retry_after(self):
        e = IP.classificar(429, "rate limit per minute", "30")
        self.assertEqual((e.categoria, e.espera), ("limite", 30))
        self.comportamento["gemini"] = [e]
        self.assertEqual(self.executar().provedor, "GroqCloud")

    def test_erro_temporario_tenta_de_novo(self):
        self.comportamento["gemini"] = [IP.ErroProvedor("temporario", "HTTP 503"), "ok"]
        r = self.executar()
        self.assertEqual(r.provedor, "Google Gemini")
        self.assertEqual(self.chamadas, ["gemini", "gemini"])

    def test_timeout_esgota_tentativas_e_passa(self):
        self.comportamento["gemini"] = [IP.ErroProvedor("temporario", "tempo limite esgotado")]
        r = self.executar()
        self.assertEqual(self.chamadas, ["gemini", "gemini", "groq"])   # max_tentativas = 2
        self.assertEqual(r.provedor, "GroqCloud")

    def test_json_invalido_vai_para_o_proximo(self):
        self.comportamento["gemini"] = ["isto não é json"]
        self.assertEqual(self.executar().provedor, "GroqCloud")

    def test_resposta_fora_do_esquema(self):
        def validar(d):
            if "obrigatorio" not in d:
                raise ValueError("campo ausente")
        self.comportamento["gemini"] = [json.dumps({"ok": True})]
        self.comportamento["groq"] = [json.dumps({"obrigatorio": 1})]
        r = IP.executar({}, "i", ESQ, validar_fn=validar)
        self.assertEqual(r.provedor, "GroqCloud")

    def test_todos_fora_do_ar(self):
        for t in ("gemini", "groq", "openrouter", "ollama", "openai"):
            self.comportamento[t] = [IP.ErroProvedor("temporario", "sem conexão")]
        for t in ("ollama", "openai"):
            o = self.prov(t)
            o.ativo = True
            IP.salvar(o)
        with self.assertRaises(IP.SemIADisponivel) as ctx:
            self.executar()
        motivos = {t["provedor"]: t["motivo"] for t in ctx.exception.tentativas}
        self.assertIn("Google Gemini", motivos)
        self.assertIn("OpenAI (ChatGPT)", motivos)              # pago não autorizado: só ignorado
        self.assertNotIn("openai", self.chamadas)
        self.assertIn("Parecer de IA indisponível", str(ctx.exception))
        falhas = database.conexao().execute("SELECT COUNT(*) FROM uso_ia WHERE sucesso = 0").fetchone()[0]
        self.assertGreater(falhas, 0)


class TestSegundoPlano(Base):
    def test_executa_em_thread(self):
        import threading
        saida = {}

        def rodar():
            try:
                saida["r"] = self.executar()
            except Exception as exc:  # noqa: BLE001
                saida["e"] = exc
        t = threading.Thread(target=rodar)
        t.start()
        t.join(10)
        self.assertNotIn("e", saida, saida.get("e"))
        self.assertEqual(saida["r"].provedor, "Google Gemini")


class TestAutorizacoes(Base):
    def test_sem_autorizacao_de_nuvem_so_local(self):
        IP.autorizar_nuvem(False)
        o = self.prov("ollama")
        o.ativo = True
        IP.salvar(o)
        r = self.executar()
        self.assertEqual(r.provedor, "Ollama (local)")
        self.assertEqual(self.chamadas, ["ollama"])

    def test_sem_nuvem_e_sem_local_nao_envia_nada(self):
        IP.autorizar_nuvem(False)
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertEqual(self.chamadas, [])

    def test_pago_so_com_autorizacao(self):
        for t in ("gemini", "groq", "openrouter"):
            self.comportamento[t] = [IP.ErroProvedor("auth", "chave recusada")]
        o = self.prov("openai")
        o.ativo = True
        IP.salvar(o)
        with self.assertRaises(IP.SemIADisponivel):
            self.executar()
        self.assertNotIn("openai", self.chamadas)
        o = self.prov("openai")
        o.pago_autorizado = True
        IP.salvar(o)
        for t in ("gemini", "groq", "openrouter"):
            IP.liberar(self.prov(t).id)
        self.assertEqual(self.executar().provedor, "OpenAI (ChatGPT)")

    def test_openrouter_gratuito_bloqueia_modelo_pago(self):
        p = self.prov("openrouter")
        p.modelo = "openai/gpt-4o"
        self.assertTrue(any(":free" in e for e in IP.validar(p)))
        with self.assertRaises(ValueError):
            IP.salvar(p)
        database.conexao().execute("UPDATE provedores_ia SET modelo = 'openai/gpt-4o' WHERE id = ?", (p.id,))
        self.assertIn("bloqueado", IP.elegibilidade(self.prov("openrouter")))

    def test_sem_chave_ignora(self):
        IP.segredos.obter = lambda nome: None if nome == "gemini" else "K"
        self.assertEqual(self.executar().provedor, "GroqCloud")

    def test_limite_mensal(self):
        g = self.prov("gemini")
        g.limite_tokens_mes = 100
        IP.salvar(g)
        self.executar()                       # 120 tokens -> estoura
        self.chamadas.clear()
        self.assertEqual(self.executar().provedor, "GroqCloud")
        self.assertEqual(self.chamadas, ["groq"])

    def test_custo_estimado_pago(self):
        o = self.prov("openai")
        o.modalidade, o.custo_entrada_1m, o.custo_saida_1m = "paga", IP.Decimal("0.40"), IP.Decimal("1.60")
        self.assertEqual(IP.custo_estimado(o, {"entrada": 1_000_000, "saida": 500_000}), IP.Decimal("1.200000"))


def resposta_minima(esq):
    """Resposta válida mínima gerada a partir do esquema (strings vazias, listas vazias, 1º valor do enum)."""
    t = esq.get("type")
    t = t[0] if isinstance(t, list) else t
    if "enum" in esq:
        return esq["enum"][0]
    if t == "object":
        return {k: resposta_minima(v) for k, v in esq["properties"].items()}
    return {"array": [], "string": "", "number": 0, "null": None}[t]


class TestAgente(Base):
    def test_mesmo_esquema_para_todos_e_aviso_de_alternancia(self):
        import agente_ia
        enviados = []
        base = IP._http

        def http(metodo, url, corpo=None, cab=None, timeout=60):
            enviados.append(json.dumps(corpo))
            if "generativelanguage" in url:
                raise IP.classificar(402, "")
            return base(metodo, url, corpo, cab, timeout)
        IP._http = http
        dados = resposta_minima(agente_ia.ESQUEMA)
        dados["parecer_final"] = "DADOS INSUFICIENTES"
        self.comportamento["groq"] = [json.dumps(dados)]
        r = agente_ia.analisar({"licitacao": {}}, None)
        self.assertEqual(r["provedor"], "GroqCloud")
        self.assertTrue(any("Alternância" in a for a in r["avisos"]))
        self.assertTrue(all("analise_logistica" in e for e in enviados))   # instruções/esquema idênticos
        self.assertTrue(all("REGRAS FIXAS" in e and "Ganhar uma licita" in e for e in enviados))


if __name__ == "__main__":
    unittest.main()
