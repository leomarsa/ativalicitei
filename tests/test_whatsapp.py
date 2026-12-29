"""WhatsApp Connect (Evolution API) — cliente, configuração protegida, fila, autorização e webhook.
Tudo com sessão HTTP simulada: nenhuma mensagem real é enviada."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import sqlite3
import sys
import unittest
import urllib.request
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False

from apoio_automacao import CHAVE, URL, BaseBanco, Resposta, SessaoFalsa  # noqa: E402
import database  # noqa: E402

if TEM_REQUESTS:
    import whatsapp_api as W
    import whatsapp_dados as D
    import whatsapp_webhook as WH

PNG_1PX = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def upsert(numero="5565999990001", texto="oportunidades de hoje", mid="ABC1", from_me=False, inst="AtivaLICITEI",
           jid=None):
    return {"event": "messages.upsert", "instance": inst, "apikey": "token-da-instancia-NAO-GRAVAR",
            "data": {"key": {"remoteJid": jid or f"{numero}@s.whatsapp.net", "fromMe": from_me, "id": mid},
                     "pushName": "Leo", "message": {"conversation": texto}, "messageType": "conversation"}}


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestCliente(unittest.TestCase):
    def cli(self, sessao):
        return W.ClienteEvolution(URL, CHAVE, sessao=sessao)

    def test_validacoes_url_e_instancia(self):
        self.assertEqual(W.validar_url("https://evo.x.com/"), "https://evo.x.com")
        with self.assertRaises(W.ErroEvolution):
            W.validar_url("http://evo.exemplo.com")          # HTTP fora da rede local: recusado
        self.assertEqual(W.validar_url("http://192.168.0.10:8080"), "http://192.168.0.10:8080")
        self.assertEqual(W.validar_url("http://localhost:8080"), "http://localhost:8080")
        with self.assertRaises(W.ErroEvolution):
            W.validar_url("https://user:pw@evo.x.com")
        with self.assertRaises(W.ErroEvolution):
            W.validar_instancia("nome com espaço")
        with self.assertRaises(W.ErroEvolution):
            W.ClienteEvolution(URL, "")

    def test_numeros(self):
        self.assertEqual(W.normalizar_numero("(65) 99999-0001"), "5565999990001")
        self.assertEqual(W.normalizar_numero("+55 65 99999-0001"), "5565999990001")
        self.assertEqual(W.numero_do_jid("5565999990001@s.whatsapp.net"), "5565999990001")
        self.assertEqual(W.numero_do_jid("1203630@g.us"), "")
        with self.assertRaises(W.ErroEvolution):
            W.normalizar_numero("123")

    def test_verificar_envia_apikey_e_le_versao(self):
        s = SessaoFalsa([("GET", "/", Resposta(200, {"status": 200, "message": "Welcome", "version": "2.3.8"}))])
        info = self.cli(s).verificar()
        self.assertEqual(info["versao"], "2.3.8")
        self.assertEqual(s.chamadas[0]["headers"]["apikey"], CHAVE)
        self.assertNotIn(CHAVE, repr(self.cli(s)))

    def test_erros_classificados_sem_repetir_4xx(self):
        s = SessaoFalsa([("GET", "/", Resposta(401, {"status": 401, "error": "Unauthorized",
                                                     "response": {"message": "Unauthorized"}}))])
        with self.assertRaises(W.ErroEvolution) as c:
            self.cli(s).verificar()
        self.assertEqual(c.exception.tipo, "auth")
        self.assertFalse(c.exception.repetivel)
        self.assertNotIn(CHAVE, str(c.exception))
        s = SessaoFalsa([("POST", "sendText", Resposta(503, {}))])
        with self.assertRaises(W.ErroEvolution) as c:
            self.cli(s).enviar_texto("AtivaLICITEI", "5565999990001", "oi")
        self.assertTrue(c.exception.repetivel)
        import requests
        s = SessaoFalsa([("GET", "/", requests.exceptions.ConnectionError("x"))])
        with self.assertRaises(W.ErroEvolution) as c:
            self.cli(s).verificar()
        self.assertEqual(c.exception.tipo, "rede")

    def test_criar_conectar_qr_e_estado(self):
        s = SessaoFalsa([
            ("POST", "/instance/create", Resposta(201, {"instance": {"instanceName": "AtivaLICITEI", "instanceId": "id1",
                                                                     "status": "created"}, "hash": {"apikey": "tok"}})),
            ("GET", "/instance/connect/", Resposta(200, {"pairingCode": "WZYEH1YY", "code": "2@x",
                                                         "base64": "data:image/png;base64," + PNG_1PX, "count": 1})),
            ("GET", "/instance/connectionState/", Resposta(200, {"instance": {"instanceName": "AtivaLICITEI",
                                                                              "state": "open"}}))])
        c = self.cli(s)
        r = c.criar_instancia("AtivaLICITEI")
        self.assertEqual(r["id"], "id1")
        corpo = s.chamadas[0]["json"]
        self.assertEqual(corpo["integration"], "WHATSAPP-BAILEYS")
        self.assertTrue(corpo["qrcode"])
        qr = c.conectar("AtivaLICITEI")
        self.assertEqual(qr["png"], PNG_1PX)
        self.assertEqual(qr["pareamento"], "WZYEH1YY")
        self.assertEqual(c.estado("AtivaLICITEI"), "open")

    def test_enviar_texto_e_pdf(self):
        s = SessaoFalsa([("POST", "/message/sendText/", Resposta(201, {"key": {"id": "M1", "remoteJid": "x"},
                                                                       "status": "PENDING"})),
                         ("POST", "/message/sendMedia/", Resposta(201, {"key": {"id": "M2"}}))])
        c = self.cli(s)
        self.assertEqual(c.enviar_texto("AtivaLICITEI", "65999990001", "Olá")["id"], "M1")
        self.assertEqual(s.chamadas[0]["json"]["number"], "5565999990001")
        import tempfile
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as f:
            f.write(b"%PDF-1.4 teste")
        try:
            self.assertEqual(c.enviar_documento("AtivaLICITEI", "5565999990001", f.name, "Relatório")["id"], "M2")
            corpo = s.chamadas[1]["json"]
            self.assertEqual((corpo["mediatype"], corpo["mimetype"]), ("document", "application/pdf"))
            self.assertTrue(corpo["fileName"].endswith(".pdf"))
        finally:
            os.unlink(f.name)
        with tempfile.NamedTemporaryFile("wb", suffix=".pdf", delete=False) as f:
            f.write(b"MZ executavel")
        try:
            with self.assertRaises(W.ErroEvolution):
                c.enviar_documento("AtivaLICITEI", "5565999990001", f.name)
        finally:
            os.unlink(f.name)

    def test_webhook_formato_v2(self):
        s = SessaoFalsa([("POST", "/webhook/set/", Resposta(201, {"id": "w"}))])
        self.cli(s).configurar_webhook("AtivaLICITEI", "https://meu.tunel.com/webhook/evolution", "segredo")
        wh = s.chamadas[0]["json"]["webhook"]
        self.assertTrue(wh["enabled"])
        self.assertEqual(wh["headers"]["X-AtivaLICITEI-Token"], "segredo")
        self.assertIn("MESSAGES_UPSERT", wh["events"])
        self.assertFalse(wh["byEvents"])

    def test_buscar_mensagens_ignora_enviadas(self):
        s = SessaoFalsa([("POST", "/chat/findMessages/", Resposta(200, {"messages": {"total": 2, "records": [
            {"key": {"id": "A", "fromMe": False, "remoteJid": "5565999990001@s.whatsapp.net"},
             "message": {"conversation": "oi"}, "messageTimestamp": 100},
            {"key": {"id": "B", "fromMe": True}, "message": {"conversation": "eu"}}]}}))])
        r = self.cli(s).buscar_mensagens("AtivaLICITEI", "5565999990001", 50)
        self.assertEqual([m["id"] for m in r], ["A"])
        self.assertEqual(r[0]["texto"], "oi")


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestConfiguracao(BaseBanco):
    def test_desativado_por_padrao_e_chave_fora_do_banco(self):
        self.assertFalse(D.configuracao().ativo)
        self.assertEqual(D.situacao()["codigo"], "nao_configurado")
        D.salvar_configuracao(URL, "AtivaLICITEI", CHAVE)
        self.assertTrue(D.configuracao().tem_chave)
        # a chave nunca é gravada no SQLite
        con = sqlite3.connect(database.caminho_banco())
        for (tabela,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for linha in con.execute(f"SELECT * FROM {tabela}"):
                self.assertNotIn(CHAVE, " ".join(str(v) for v in linha), tabela)
        con.close()
        self.assertEqual(D.situacao()["codigo"], "desativado")
        D.salvar_configuracao(URL, "AtivaLICITEI", None)        # None mantém a chave
        self.assertTrue(D.configuracao().tem_chave)

    def test_persistencia_da_configuracao(self):
        D.salvar_configuracao(URL, "Outra", CHAVE)
        D.salvar_webhook("https://tunel.exemplo.com/webhook/evolution", "127.0.0.1", 8899, "consulta")
        database.fechar()
        database.inicializar(os.path.join(self.dir, "t.db"))
        c = D.configuracao()
        self.assertEqual((c.url, c.instancia, c.webhook_porta, c.recebimento), (URL, "Outra", 8899, "consulta"))
        with self.assertRaises(W.ErroEvolution):
            D.salvar_webhook("", "127.0.0.1", 80)

    def test_segredo_webhook_gerado_uma_vez(self):
        s1 = D.segredo_webhook()
        self.assertGreater(len(s1), 30)
        self.assertEqual(D.segredo_webhook(), s1)
        self.assertNotEqual(D.novo_segredo_webhook(), s1)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestFila(BaseBanco):
    def setUp(self):
        super().setUp()
        self.configurar_whatsapp()

    def sessao_ok(self):
        return SessaoFalsa([("POST", "sendText", Resposta(201, {"key": {"id": "X"}}))])

    def test_somente_numeros_autorizados(self):
        mid, motivo = D.enfileirar_texto("5511988887777", "oi")
        self.assertIsNone(mid)
        self.assertIn("não autorizado", motivo)
        mid, _ = D.enfileirar_texto("65999990001", "oi")       # sem DDI: normalizado e aceito
        self.assertIsNotNone(mid)

    def test_desativado_nao_enfileira(self):
        D.salvar("ativo", "0")
        self.assertIsNone(D.enfileirar_texto("5565999990001", "oi")[0])

    def test_duplicidade(self):
        chave = D.chave_dedup("radar", 1, "NC-1", "nova")
        self.assertIsNotNone(D.enfileirar_texto("5565999990001", "a", "radar", chave)[0])
        mid, motivo = D.enfileirar_texto("5565999990001", "a", "radar", chave)
        self.assertIsNone(mid)
        self.assertIn("duplicada", motivo)

    def test_envio_e_historico(self):
        D.enfileirar_texto("5565999990001", "um")
        D.enfileirar_texto("5565999990001", "dois")
        s = self.sessao_ok()
        r = D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(r["enviadas"], 2)
        self.assertEqual(len(s.chamadas), 2)
        self.assertTrue(all(m["status"] == "enviada" for m in D.historico("saida")))
        # processar de novo não reenvia
        r = D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(r["enviadas"], 0)
        self.assertEqual(len(s.chamadas), 2)

    def test_falha_temporaria_reagenda_e_depois_envia(self):
        agora = datetime(2026, 12, 10, 10, 0)
        D.enfileirar_texto("5565999990001", "oi", agora=agora)
        s = SessaoFalsa([("POST", "sendText", [Resposta(503, {}), Resposta(201, {"key": {"id": "Z"}})])])
        cli = W.ClienteEvolution(URL, CHAVE, sessao=s)
        r = D.processar_fila(cli, agora=agora, dormir=lambda x: None)
        self.assertEqual(r["reagendadas"], 1)
        m = D.historico("saida")[0]
        self.assertEqual((m["status"], m["tentativas"]), ("pendente", 1))
        # antes da espera não tenta
        r = D.processar_fila(cli, agora=agora + timedelta(seconds=10), dormir=lambda x: None)
        self.assertEqual(len(s.chamadas), 1)
        r = D.processar_fila(cli, agora=agora + timedelta(seconds=31), dormir=lambda x: None)
        self.assertEqual(r["enviadas"], 1)

    def test_erro_de_configuracao_nao_repete(self):
        D.enfileirar_texto("5565999990001", "oi")
        s = SessaoFalsa([("POST", "sendText", Resposta(400, {"response": {"message": ["número inválido"]}}))])
        r = D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(r["falhas"], 1)
        self.assertEqual(D.historico("saida")[0]["status"], "falha")
        D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(len(s.chamadas), 1)

    def test_tentativas_esgotadas(self):
        agora = datetime(2026, 12, 10, 10, 0)
        D.salvar("max_tentativas", "2")
        D.enfileirar_texto("5565999990001", "oi", agora=agora)
        s = SessaoFalsa([("POST", "sendText", Resposta(502, {}))])
        cli = W.ClienteEvolution(URL, CHAVE, sessao=s)
        D.processar_fila(cli, agora=agora, dormir=lambda x: None)
        D.processar_fila(cli, agora=agora + timedelta(minutes=5), dormir=lambda x: None)
        self.assertEqual(D.historico("saida")[0]["status"], "falha")
        D.processar_fila(cli, agora=agora + timedelta(hours=1), dormir=lambda x: None)
        self.assertEqual(len(s.chamadas), 2)

    def test_limite_por_hora(self):
        D.salvar("limite_hora", "1")
        D.enfileirar_texto("5565999990001", "1")
        D.enfileirar_texto("5565999990001", "2")
        r = D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=self.sessao_ok()), dormir=lambda x: None)
        self.assertEqual((r["enviadas"], r["adiadas"]), (1, 1))

    def test_reserva_entre_processos(self):
        """Duas filas concorrentes (interface e Worker) não enviam a mesma mensagem duas vezes."""
        mid, _ = D.enfileirar_texto("5565999990001", "oi")
        self.assertTrue(D._reservar(mid, "worker", datetime.now()))
        self.assertFalse(D._reservar(mid, "gui", datetime.now()))

    def test_envio_interrompido_nao_reenvia_as_cegas(self):
        agora = datetime(2026, 12, 10, 10, 0)
        mid, _ = D.enfileirar_texto("5565999990001", "oi", agora=agora)
        D._reservar(mid, "worker-morto", agora)
        self.assertEqual(D.recuperar_interrompidas(agora + timedelta(minutes=11)), 1)
        self.assertEqual(D.historico("saida")[0]["status"], "falha")
        self.assertTrue(D.reenviar(mid))

    def test_numero_desautorizado_depois_de_enfileirar(self):
        D.enfileirar_texto("5565999990001", "oi")
        a = D.autorizados()[0]
        D.salvar_autorizado(a["numero"], a["nome"], ativo=False, aid=a["id"])
        s = self.sessao_ok()
        D.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(len(s.chamadas), 0)
        self.assertEqual(D.historico("saida")[0]["status"], "cancelada")

    def test_nono_digito(self):
        self.assertIsNotNone(D.autorizado("556599990001"))     # sem o 9: mesmo celular


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestWebhook(BaseBanco):
    def setUp(self):
        super().setUp()
        self.configurar_whatsapp()
        self.token = D.segredo_webhook()

    def chamar(self, dados, token=None, caminho=WH.CAMINHO):
        cab = {WH.CABECALHO_TOKEN: self.token if token is None else token} if token != "" else {}
        return WH.processar(json.dumps(dados).encode("utf-8"), cab, caminho, "10.0.0.1")

    def test_token_obrigatorio(self):
        self.assertEqual(self.chamar(upsert(), token="")[0], 401)
        self.assertEqual(self.chamar(upsert(), token="errado")[0], 401)
        self.assertEqual(D.historico("entrada"), [])
        self.assertEqual(self.chamar(upsert())[0], 200)
        self.assertEqual(len(D.historico("entrada")), 1)

    def test_token_no_caminho_compatibilidade(self):
        st, _ = WH.processar(json.dumps(upsert()).encode(), {}, f"{WH.CAMINHO}/{self.token}")
        self.assertEqual(st, 200)

    def test_autorizado_vira_pendente_e_outros_ignorados(self):
        self.chamar(upsert(mid="1"))
        self.chamar(upsert(numero="5511988887777", mid="2"))
        rec = {m["mensagem_id"]: m for m in D.historico("entrada")}
        self.assertEqual(rec["1"]["status"], "recebida")
        self.assertEqual(rec["2"]["status"], "ignorada")
        self.assertEqual([m["mensagem_id"] for m in D.recebidas_pendentes()], ["1"])

    def test_duplicidade_e_ignorados(self):
        self.chamar(upsert(mid="1"))
        self.chamar(upsert(mid="1"))                 # a Evolution reenvia o mesmo evento
        self.chamar(upsert(mid="2", from_me=True))   # mensagem enviada pela própria conta
        self.chamar(upsert(mid="3", jid="12036@g.us"))  # grupo
        self.chamar(upsert(mid="4", inst="OutraInstancia"))
        self.assertEqual(len(D.historico("entrada")), 1)

    def test_payload_bruto_e_apikey_nao_gravados(self):
        self.chamar(upsert())
        con = sqlite3.connect(database.caminho_banco())
        for (tabela,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for linha in con.execute(f"SELECT * FROM {tabela}"):
                self.assertNotIn("token-da-instancia-NAO-GRAVAR", " ".join(str(v) for v in linha))
        con.close()

    def test_json_invalido_e_rota(self):
        self.assertEqual(WH.processar(b"{x", {WH.CABECALHO_TOKEN: self.token}, WH.CAMINHO)[0], 400)
        self.assertEqual(self.chamar(upsert(), caminho="/outra")[0], 404)

    def test_desativado_ignora(self):
        D.salvar("ativo", "0")
        self.assertEqual(self.chamar(upsert())[1]["status"], "ignorado")
        self.assertEqual(D.historico("entrada"), [])

    def test_connection_update(self):
        self.chamar({"event": "connection.update", "instance": "AtivaLICITEI", "data": {"state": "open"}})
        self.assertEqual(D.obter("instancia_estado"), "open")

    def test_texto_nao_e_executado(self):
        """Comandos de sistema chegam como texto e só ficam registrados."""
        self.chamar(upsert(texto="rm -rf / ; del C:\\*.* && shutdown /s"))
        m = D.historico("entrada")[0]
        self.assertEqual(m["conteudo"], "rm -rf / ; del C:\\*.* && shutdown /s")

    def test_receptor_http_real_local(self):
        r = WH.Receptor("127.0.0.1", 0).iniciar()
        try:
            url = f"http://127.0.0.1:{r.porta}{WH.CAMINHO}"
            req = urllib.request.Request(url, data=json.dumps(upsert(mid="h1")).encode(), method="POST",
                                         headers={"Content-Type": "application/json", WH.CABECALHO_TOKEN: self.token})
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
            req = urllib.request.Request(url, data=b"{}", method="POST", headers={WH.CABECALHO_TOKEN: "x"})
            with self.assertRaises(urllib.error.HTTPError) as c:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(c.exception.code, 401)
        finally:
            r.parar()
        self.assertEqual(D.historico("entrada")[0]["mensagem_id"], "h1")

    def test_modo_consulta(self):
        D.salvar("recebimento", "consulta")
        s = SessaoFalsa([("POST", "/chat/findMessages/", Resposta(200, {"messages": {"records": [
            {"key": {"id": "C1", "fromMe": False, "remoteJid": "5565999990001@s.whatsapp.net"},
             "message": {"conversation": "encerram amanhã"}, "messageTimestamp": int(datetime.now().timestamp())}]}}))])
        cli = W.ClienteEvolution(URL, CHAVE, sessao=s)
        self.assertEqual(WH.consultar(cli)["novas"], 1)
        self.assertEqual(WH.consultar(cli)["novas"], 0)       # mesma mensagem: não duplica
        self.assertEqual(D.recebidas_pendentes()[0]["conteudo"], "encerram amanhã")


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestMigracao(BaseBanco):
    def test_banco_v10_migra_sem_perder_dados(self):
        caminho = os.path.join(self.dir, "antigo.db")
        database.fechar()
        con = sqlite3.connect(caminho)
        for n in sorted(database.MIGRACOES):
            if n <= 10:
                con.executescript(database.MIGRACOES[n])
                con.execute(f"PRAGMA user_version = {n}")
        con.execute("INSERT INTO licitacoes (numero, orgao, objeto) VALUES ('PE 1/2026', 'Órgão', 'Painéis')")
        con.commit()
        con.close()
        database.inicializar(caminho)
        con = database.conexao()
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
        self.assertEqual(con.execute("SELECT numero FROM licitacoes WHERE numero='PE 1/2026'").fetchone()[0], "PE 1/2026")
        for t in ("whatsapp_mensagens", "automacao_monitores", "worker_estado", "agente_confirmacoes"):
            con.execute(f"SELECT * FROM {t}")
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        backups = [f for f in os.listdir(self.dir) if f.startswith("backup_") and f.endswith(".sqlite3")]
        self.assertEqual(len(backups), 1)
        b = sqlite3.connect(os.path.join(self.dir, backups[0]))
        self.assertEqual(b.execute("SELECT COUNT(*) FROM licitacoes WHERE numero='PE 1/2026'").fetchone()[0], 1)
        b.close()


if __name__ == "__main__":
    unittest.main()
