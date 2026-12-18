"""Dashboard (v2.4) — testes unitários. HTTP simulado: nenhum acesso à internet.

Os testes com as fontes reais (Open-Meteo, AwesomeAPI, PTAX) ficam em test_dashboard_integracao.py.
"""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard_api as A  # noqa: E402
import database  # noqa: E402
from calculos import ResumoLicitacao  # noqa: E402

try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:  # pragma: no cover
    TEM_REQUESTS = False
try:
    import tkinter
    _r = tkinter.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001 - sem tkinter ou sem tela
    TEM_TK = False


class Resp:
    def __init__(self, status=200, dados=None, cabecalhos=None):
        self.status_code = status
        self._dados = dados
        self.headers = cabecalhos or {}

    def json(self):
        if isinstance(self._dados, Exception):
            raise self._dados
        return self._dados


class Sessao:
    """Sessão simulada: respostas por trecho da URL (lista = sequência)."""

    def __init__(self, rotas):
        self.rotas = rotas
        self.chamadas = []

    def get(self, url, params=None, headers=None, timeout=None, verify=None):
        self.chamadas.append({"url": url, "params": params, "headers": headers, "timeout": timeout, "verify": verify})
        for trecho, resp in self.rotas.items():
            if trecho in url:
                if isinstance(resp, list):
                    r = resp.pop(0) if len(resp) > 1 else resp[0]
                else:
                    r = resp
                if isinstance(r, Exception):
                    raise r
                return r
        return Resp(404, {})


METEO = {"current": {"time": "2026-12-10T08:15", "temperature_2m": 32.0, "apparent_temperature": 34.9,
                     "relative_humidity_2m": 55, "weather_code": 2, "is_day": 1},
         "daily": {"time": ["2026-12-10"], "temperature_2m_max": [37.2], "temperature_2m_min": [26.3]}}
AWESOME_LAST = {"USDBRL": {"code": "USD", "codein": "BRL", "bid": "5.4210", "ask": "5.4230", "high": "5.4500",
                           "low": "5.4000", "pctChange": "0.28", "varBid": "0.0151", "timestamp": "1765368000",
                           "create_date": "2026-12-10 09:00:00"}}
AWESOME_DAILY = [{"bid": "5.4210", "timestamp": "1765368000"}, {"bid": "5.4060", "timestamp": "1765281600"},
                 {"bid": "5.4300", "timestamp": "1765195200"}]
PTAX_DADOS = {"value": [{"cotacaoCompra": 5.5424, "cotacaoVenda": 5.5430, "dataHoraCotacao": "2026-12-08 13:21:50.5"},
                        {"cotacaoCompra": 5.5495, "cotacaoVenda": 5.5501, "dataHoraCotacao": "2026-12-09 13:07:36.3"}]}


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestFontesExternas(unittest.TestCase):
    def test_clima_open_meteo(self):
        s = Sessao({"forecast": Resp(200, METEO)})
        d = A.clima(-15.6, -56.1, "America/Cuiaba", sessao=s)
        self.assertEqual(d["temperatura"], 32.0)
        self.assertEqual(d["sensacao"], 34.9)
        self.assertEqual(d["umidade"], 55)
        self.assertEqual((d["minima"], d["maxima"]), (26.3, 37.2))
        self.assertEqual(d["condicao"], "Parcialmente nublado")
        self.assertEqual(d["icone"], "parcial")
        self.assertTrue(s.chamadas[0]["verify"])
        self.assertTrue(s.chamadas[0]["url"].startswith("https://"))
        self.assertEqual(s.chamadas[0]["params"]["timezone"], "America/Cuiaba")
        self.assertTrue(s.chamadas[0]["timeout"])

    def test_clima_sem_temperatura_nao_inventa(self):
        s = Sessao({"forecast": Resp(200, {"current": {}, "daily": {}})})
        with self.assertRaises(A.ErroFonte):
            A.clima(-15.6, -56.1, sessao=s)

    def test_geocodificacao_filtra_pela_uf(self):
        s = Sessao({"search": Resp(200, {"results": [
            {"name": "Cuiabá", "latitude": -18.4, "longitude": -43.7, "admin1": "Minas Gerais", "timezone": "America/Sao_Paulo"},
            {"name": "Cuiabá", "latitude": -15.59, "longitude": -56.09, "admin1": "Mato Grosso", "timezone": "America/Cuiaba"}]})})
        g = A.geocodificar("Cuiabá", "MT", sessao=s)
        self.assertEqual((g["latitude"], g["fuso"]), (-15.59, "America/Cuiaba"))
        with self.assertRaises(A.ErroFonte):
            A.geocodificar("Cuiabá", "RS", sessao=Sessao({"search": Resp(200, {"results": []})}))

    def test_cambio_awesome_com_historico_real(self):
        s = Sessao({"/last/": Resp(200, AWESOME_LAST), "/daily/": Resp(200, AWESOME_DAILY)})
        d = A.cambio("awesomeapi", "", sessao=s)
        self.assertEqual(d["fonte"], "AwesomeAPI")
        self.assertEqual(d["tipo"], "mercado")
        self.assertEqual(d["valor"], 5.421)
        self.assertEqual(d["variacao_pct"], 0.28)
        self.assertEqual((d["maxima"], d["minima"]), (5.45, 5.40))
        self.assertEqual([v for _, v in d["historico"]], [5.43, 5.406, 5.421])  # ordem cronológica, sem inventar
        self.assertFalse(s.chamadas[0]["headers"])  # sem chave: nenhum cabeçalho de autenticação

    def test_chave_awesome_vai_no_cabecalho_e_nunca_na_url(self):
        s = Sessao({"/last/": Resp(200, AWESOME_LAST), "/daily/": Resp(200, AWESOME_DAILY)})
        A.cambio_awesome("segredo123", sessao=s)
        self.assertEqual(s.chamadas[0]["headers"], {"x-api-key": "segredo123"})
        self.assertNotIn("segredo123", s.chamadas[0]["url"])

    def test_429_nao_repete_e_usa_ptax(self):
        s = Sessao({"awesomeapi": Resp(429, {}, {"Retry-After": "60"}), "olinda": Resp(200, PTAX_DADOS)})
        d = A.cambio("awesomeapi", "", sessao=s)
        self.assertEqual(d["tipo"], "ptax")
        self.assertEqual(d["valor"], 5.5501)
        self.assertAlmostEqual(d["variacao"], 5.5501 - 5.5430)
        self.assertIsNone(d["maxima"])  # PTAX não tem máxima/mínima: nada é inventado
        self.assertIn("429", d["aviso"])
        self.assertEqual(sum(1 for c in s.chamadas if "awesomeapi" in c["url"]), 1)

    def test_ptax_preferida(self):
        s = Sessao({"olinda": Resp(200, PTAX_DADOS)})
        d = A.cambio("ptax", sessao=s)
        self.assertEqual(d["fonte"], "Banco Central (PTAX)")
        self.assertEqual(len(d["historico"]), 2)
        self.assertNotIn("aviso", d)

    def test_falha_total(self):
        s = Sessao({"awesomeapi": Resp(503, {}), "olinda": Resp(500, {})})
        with self.assertRaises(A.ErroFonte):
            A.cambio("awesomeapi", sessao=s)

    def test_5xx_tenta_mais_uma_vez_e_4xx_nao(self):
        dormidas = []
        s = Sessao({"x": [Resp(502, {}), Resp(200, {"ok": 1})]})
        self.assertEqual(A._get_json("https://x", sessao=s, dormir=dormidas.append), {"ok": 1})
        self.assertEqual(len(s.chamadas), 2)
        s = Sessao({"x": Resp(400, {})})
        with self.assertRaises(A.ErroFonte):
            A._get_json("https://x", sessao=s, dormir=dormidas.append)
        self.assertEqual(len(s.chamadas), 1)

    def test_timeout_e_diferente_de_falta_de_conexao(self):
        dormidas = []
        s = Sessao({"x": requests.exceptions.ReadTimeout("lento")})
        with self.assertRaisesRegex(A.ErroFonte, "tempo limite esgotado"):
            A._get_json("https://x", sessao=s, dormir=dormidas.append)
        self.assertEqual(len(s.chamadas), 2)
        self.assertEqual(dormidas, [2])

    def test_falha_tls_nao_repete(self):
        dormidas = []
        s = Sessao({"x": requests.exceptions.SSLError("TLS")})
        with self.assertRaisesRegex(A.ErroFonte, "certificado HTTPS"):
            A._get_json("https://x", sessao=s, dormir=dormidas.append)
        self.assertEqual(len(s.chamadas), 1)
        self.assertEqual(dormidas, [])

    def test_sem_conexao(self):
        s = Sessao({"x": requests.exceptions.ConnectionError("offline")})
        with self.assertRaises(A.ErroFonte) as cm:
            A._get_json("https://x", sessao=s, dormir=lambda _: None)
        self.assertIn("sem conexão", str(cm.exception))
        self.assertEqual(len(s.chamadas), 2)


class TestRelogio(unittest.TestCase):
    def test_fuso_cuiaba_utc_menos_4(self):
        base = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        d = A.agora_em("America/Cuiaba", base)
        self.assertEqual((d.hour, d.minute), (8, 0))
        self.assertEqual(d.utcoffset(), timedelta(hours=-4))
        self.assertIn("UTC−04", A.rotulo_fuso("America/Cuiaba", d))

    def test_fuso_brasilia_e_desconhecido(self):
        base = datetime(2026, 12, 10, 12, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(A.agora_em("America/Sao_Paulo", base).hour, 9)
        self.assertEqual(A.fuso("Planeta/Inexistente")[0], None)

    def test_saudacao_e_data(self):
        self.assertEqual(A.saudacao(7), "Bom dia")
        self.assertEqual(A.saudacao(13), "Boa tarde")
        self.assertEqual(A.saudacao(19), "Boa noite")
        self.assertEqual(A.saudacao(2), "Boa noite")
        self.assertEqual(A.data_extenso(datetime(2026, 12, 10)), "Quinta-feira, 10 de dezembro de 2026")


class BaseBanco(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        database.fechar()
        database.inicializar(os.path.join(self.dir, "t.db"), criar_modelo=True)
        import dashboard_dados
        self.D = dashboard_dados
        self.con = database.conexao()

    def tearDown(self):
        database.fechar()
        shutil.rmtree(self.dir, ignore_errors=True)

    def lic(self, numero, status, data_abertura=None):
        with self.con:
            return self.con.execute("INSERT INTO licitacoes (numero, orgao, objeto, status, data_abertura) "
                                    "VALUES (?, 'Órgão', 'Objeto', ?, ?)", (numero, status, data_abertura)).lastrowid


def resumo(total=2, cotados=2, precificados=2, tetos="1000", lucro="100", margem="10", erros=(), prejuizo=()):
    s = ResumoLicitacao(total_itens=total, itens_cotados=cotados, itens_precificados=precificados)
    s.soma_tetos = Decimal(tetos) if tetos is not None else None
    s.lucro_total = Decimal(lucro)
    s.margem_efetiva = Decimal(margem) if margem is not None else None
    s.itens_com_erro = list(erros)
    s.itens_prejuizo = list(prejuizo)
    return s


class TestMigracaoV8(unittest.TestCase):
    def test_v7_para_v8_preserva_registros(self):
        d = tempfile.mkdtemp()
        try:
            caminho = os.path.join(d, "v7.db")
            con = sqlite3.connect(caminho)
            for n in range(1, 8):
                con.executescript(database.MIGRACOES[n])
            con.execute("PRAGMA user_version = 7")
            con.execute("INSERT INTO licitacoes (numero, orgao, status) VALUES ('PE 9/2026', 'Prefeitura', 'Ganha')")
            con.execute("INSERT INTO radar_licitacoes (numero_controle, objeto) VALUES ('X-1-000001/2026', 'obj')")
            con.commit()
            con.close()
            database.fechar()
            con = database.inicializar(caminho)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
            r = con.execute("SELECT numero, status FROM licitacoes WHERE id = 1").fetchone()
            self.assertEqual((r[0], r[1]), ("PE 9/2026", "Ganha"))  # status original preservado
            tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in ("prazos", "alertas", "dashboard_config", "dashboard_cache", "dashboard_insights"):
                self.assertIn(t, tabelas)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_licitacoes").fetchone()[0], 1)
        finally:
            database.fechar()
            shutil.rmtree(d, ignore_errors=True)


class TestEtapasEPrazos(unittest.TestCase):
    def test_mapeamento_sem_alterar_status(self):
        import dashboard_dados as D
        self.assertEqual(D.etapa_de("Em análise"), "Cadastro")
        self.assertEqual(D.etapa_de("Em cotação"), "Cotação")
        self.assertEqual(D.etapa_de("Em cotação", tem_analise=True), "Análise de viabilidade")
        self.assertEqual(D.etapa_de("Ganha"), "Adjudicada")
        self.assertEqual(D.etapa_de("Cancelada"), "Cancelada / arquivada")
        self.assertEqual(D.etapa_de("Proposta enviada", tem_analise=True), "Proposta enviada")
        try:
            import licitacoes  # importa a interface (tkinter)
        except ImportError:
            self.skipTest("tkinter indisponível")
        for st in ("Em análise", "Em cotação", "Proposta enviada", "Em disputa", "Ganha", "Perdida", "Cancelada",
                   "Arquivada"):
            self.assertIn(st, licitacoes.STATUS)  # status antigos continuam válidos
            self.assertIn(D.etapa_de(st), D.ETAPAS)

    def test_faixas_de_prazo(self):
        import dashboard_dados as D
        self.assertEqual(D.faixa_prazo(8 * 86400), "normal")
        self.assertEqual(D.faixa_prazo(7 * 86400), "atencao")
        self.assertEqual(D.faixa_prazo(3 * 86400), "urgente")
        self.assertEqual(D.faixa_prazo(86400), "critico")
        self.assertEqual(D.faixa_prazo(60), "critico")
        self.assertEqual(D.faixa_prazo(0), "encerrado")
        self.assertEqual(D.faixa_prazo(-10), "encerrado")
        self.assertEqual(D.tempo_restante(2 * 86400 + 5), "Faltam 2 dias")
        self.assertEqual(D.tempo_restante(86400 + 1), "Falta 1 dia")
        self.assertEqual(D.tempo_restante(5 * 3600 + 1), "Faltam 5 h")
        self.assertEqual(D.tempo_restante(-2 * 86400), "Encerrado há 2 dias")

    def test_validade_somente_data_explicita(self):
        import dashboard_dados as D
        self.assertEqual(D.data_validade("válida até 31/12/2026"), datetime(2026, 12, 31, 23, 59))
        self.assertEqual(D.data_validade("2027-01-15"), datetime(2027, 1, 15, 23, 59))
        self.assertIsNone(D.data_validade("60 dias"))
        self.assertIsNone(D.data_validade("31/02/2026"))
        self.assertIsNone(D.data_validade(""))


class TestIndicadores(BaseBanco):
    def setUp(self):
        super().setUp()
        with self.con:
            self.con.execute("DELETE FROM licitacoes")  # remove a licitação modelo
        self.a = self.lic("A", "Em análise", (date.today() + timedelta(days=2)).isoformat())
        self.b = self.lic("B", "Em cotação")
        self.c = self.lic("C", "Proposta enviada")
        self.d = self.lic("D", "Perdida")
        self.e = self.lic("E", "Em disputa")
        self.resumos = {self.a: resumo(tetos="1000.10", lucro="150.55"),
                        self.b: resumo(cotados=1, precificados=1, tetos="2000", lucro="999"),  # incompleta
                        self.c: resumo(tetos="500", lucro="50.45"),
                        self.d: resumo(tetos="9999", lucro="9999"),
                        self.e: resumo(tetos=None, lucro="10", erros=["3"])}

    def coletar(self, agora=None):
        return self.D.coletar(lambda lid: self.resumos[lid], agora)

    def test_cards(self):
        p = self.coletar()
        self.assertEqual(sorted(p.em_analise), sorted([self.a, self.b]))
        self.assertEqual(p.valor_analise, Decimal("3000.10"))   # só itens selecionados (tetos), precisão Decimal
        self.assertEqual(sorted(p.enviadas), sorted([self.c, self.e]))
        # lucro: só análises completas e válidas (A e C); B incompleta e E com erro ficam fora; D encerrada
        self.assertEqual(p.lucro, Decimal("201.00"))
        self.assertEqual(sorted(p.lucro_ids), sorted([self.a, self.c]))
        self.assertEqual(p.lucro_excluidas, 2)
        self.assertEqual(p.etapas["Perdida"], [self.d])

    def test_lucro_indisponivel_quando_nenhuma_completa(self):
        for k in self.resumos:
            self.resumos[k] = resumo(cotados=0, precificados=0)
        p = self.coletar()
        self.assertIsNone(p.lucro)  # nunca zero inventado
        self.assertGreater(p.lucro_excluidas, 0)

    def test_valor_sem_teto_fica_indisponivel(self):
        for k in self.resumos:
            self.resumos[k] = resumo(tetos=None)
        p = self.coletar()
        self.assertIsNone(p.valor_analise)
        self.assertEqual(p.valor_analise_sem_teto, 2)

    def test_prazos_encerrados_nao_aparecem_como_futuros(self):
        agora = datetime.now()
        self.D.salvar_prazo({"licitacao_id": self.b, "tipo": "impugnacao", "data_hora": agora + timedelta(hours=5)})
        self.D.salvar_prazo({"licitacao_id": self.b, "tipo": "esclarecimento", "data_hora": agora - timedelta(days=1)})
        self.D.salvar_prazo({"licitacao_id": self.b, "tipo": "outro", "data_hora": agora - timedelta(days=10)})
        self.D.salvar_prazo({"licitacao_id": self.d, "tipo": "documentos", "data_hora": agora + timedelta(days=1)})
        p = self.coletar(agora)
        tipos = [(x.tipo, x.quando > agora) for x in p.prazos]
        self.assertEqual(tipos[0], ("Impugnação", True))
        self.assertIn(("Esclarecimentos", False), tipos)          # encerrado recente: listado como encerrado
        self.assertNotIn("Outro prazo", [t for t, _ in tipos])    # encerrado há mais de 3 dias: some
        self.assertNotIn(self.d, [x.licitacao_id for x in p.prazos])  # licitação perdida não é monitorada
        futuros = [x for x in p.prazos if x.quando > agora]
        self.assertEqual(futuros, sorted(futuros, key=lambda x: x.quando))
        self.assertTrue(all(x.quando <= agora for x in p.prazos[len(futuros):]))

    def test_abertura_e_validade_de_cotacao(self):
        with self.con:
            iid = self.con.execute("INSERT INTO itens (licitacao_id, numero_item, descricao, quantidade) "
                                   "VALUES (?, '1', 'X', '1')", (self.b,)).lastrowid
            self.con.execute("INSERT INTO cotacoes (item_id, posicao, preco_unit, validade_proposta) "
                             "VALUES (?, 1, '10', ?)", (iid, (date.today() + timedelta(days=4)).strftime("%d/%m/%Y")))
            self.con.execute("INSERT INTO cotacoes (item_id, posicao, preco_unit, validade_proposta) "
                             "VALUES (?, 2, '11', '30 dias')", (iid,))
        p = self.coletar()
        tipos = {(x.licitacao_id, x.tipo) for x in p.prazos}
        self.assertIn((self.a, "Abertura da sessão"), tipos)
        self.assertIn((self.b, "Validade da cotação"), tipos)
        self.assertEqual(sum(1 for x in p.prazos if x.tipo == "Validade da cotação"), 1)  # "30 dias" ignorado

    def test_recentes_respeita_configuracao(self):
        self.D.salvar("recentes", "3")
        self.assertEqual(len(self.coletar().recentes), 3)


class TestAlertas(BaseBanco):
    def setUp(self):
        super().setUp()
        with self.con:
            self.con.execute("DELETE FROM licitacoes")
        self.l1 = self.lic("PE 1/2026", "Em cotação")
        self.res = {self.l1: resumo(cotados=1, precificados=1)}

    def painel(self):
        return self.D.coletar(lambda lid: self.res[lid])

    def test_sem_repeticao_e_resolucao(self):
        self.D.gerar_alertas(self.painel())
        self.D.gerar_alertas(self.painel())
        abertos = self.D.listar_alertas()
        self.assertEqual([a["tipo"] for a in abertos].count("cot_pend"), 1)
        n = self.D.nao_lidos()
        self.D.marcar_lido(abertos[0]["id"])
        self.D.gerar_alertas(self.painel())
        self.assertEqual(self.D.nao_lidos(), n - 1)  # alerta lido não volta sozinho
        self.res[self.l1] = resumo()                 # cotação concluída: condição desaparece
        self.D.gerar_alertas(self.painel())
        self.assertNotIn("cot_pend", [a["tipo"] for a in self.D.listar_alertas(incluir_lidos=True)])

    def test_prazo_gera_um_alerta_por_faixa(self):
        agora = datetime.now()
        self.D.salvar_prazo({"licitacao_id": self.l1, "tipo": "proposta", "data_hora": agora + timedelta(days=2)})
        p = self.painel()
        self.D.gerar_alertas(p, agora)
        self.D.gerar_alertas(p, agora + timedelta(minutes=5))
        prazos = [a for a in self.D.listar_alertas() if a["tipo"] == "prazo"]
        self.assertEqual(len(prazos), 1)
        self.assertEqual(prazos[0]["nivel"], "critico")  # ≤ 3 dias

    def test_margem_abaixo_da_minima_e_prejuizo(self):
        database.salvar_config("margem_minima_referencia", "10")
        self.res[self.l1] = resumo(margem="8.5", prejuizo=["2"])
        self.D.gerar_alertas(self.painel())
        tipos = {a["tipo"] for a in self.D.listar_alertas()}
        self.assertIn("margem", tipos)
        self.assertIn("prejuizo", tipos)

    def test_alerta_avulso_nao_encerra_os_demais(self):
        self.D.gerar_alertas(self.painel())
        antes = {a["tipo"] for a in self.D.listar_alertas()}
        self.D._gravar([self.D.alerta_api("clima", "HTTP 503")], datetime.now())
        self.D._gravar([self.D.alerta_ia("sem chave")], datetime.now())
        depois = {a["tipo"] for a in self.D.listar_alertas()}
        self.assertTrue(antes <= depois)

    def test_licitacao_excluida_depois_do_retrato_nao_quebra_alertas(self):
        """Regressão: o ciclo de agenda reaproveita o painel antigo; se a licitação foi excluída
        nesse intervalo, gravar o alerta dava "FOREIGN KEY constraint failed"."""
        l2 = self.lic("PE 2/2026", "Em cotação")
        self.res[l2] = resumo(cotados=0, precificados=0)
        agora = datetime.now()
        self.D.salvar_prazo({"licitacao_id": l2, "tipo": "proposta", "data_hora": agora + timedelta(days=2)})
        p = self.painel()                                  # retrato com as duas licitações
        with self.con:
            self.con.execute("DELETE FROM licitacoes WHERE id = ?", (l2,))
        self.D.gerar_alertas(p, agora)                     # não pode levantar IntegrityError
        self.D._gravar([("edital:X:1", "edital", "atencao", "Edital alterado", "", l2, "X")], agora)
        abertos = self.D.listar_alertas()
        self.assertFalse([a for a in abertos if a["licitacao_id"] == l2])
        self.assertIn(f"cot_pend:{self.l1}", {a["chave"] for a in abertos})
        self.assertIn("edital:X:1", {a["chave"] for a in abertos})  # do Radar: mantido sem o vínculo

    def test_falha_de_api_uma_vez_por_dia(self):
        agora = datetime(2026, 12, 10, 9)
        self.D._gravar([self.D.alerta_api("cambio", "HTTP 429", agora)], agora)
        self.D._gravar([self.D.alerta_api("cambio", "HTTP 429", agora + timedelta(hours=1))], agora)
        self.assertEqual(sum(1 for a in self.D.listar_alertas() if a["tipo"] == "api"), 1)

    def test_edital_alterado_e_suspenso(self):
        import radar_dados as RD
        with self.con:
            self.con.execute("INSERT INTO radar_licitacoes (numero_controle, objeto, situacao_id, licitacao_id, "
                             "data_encerramento) VALUES ('N-1', 'obj', 1, ?, '2026-12-20T10:00:00')", (self.l1,))
        self.D.gerar_alertas(self.painel())       # primeira leitura: só registra a assinatura
        self.assertNotIn("edital", {a["tipo"] for a in self.D.listar_alertas()})
        with self.con:
            self.con.execute("UPDATE radar_licitacoes SET data_encerramento = '2026-12-22T10:00:00', situacao_id = 4")
        self.D.gerar_alertas(self.painel())
        tipos = {a["tipo"] for a in self.D.listar_alertas()}
        self.assertIn("edital", tipos)
        self.assertIn("situacao", tipos)
        self.assertTrue(RD.favoritos() is not None)


class TestConfigECache(BaseBanco):
    def test_intervalos_limitados_e_padroes(self):
        self.assertEqual(self.D.inteiro("int_clima"), 1800)
        self.D.salvar("int_dolar", "5")       # abaixo do mínimo (60 s)
        self.assertEqual(self.D.inteiro("int_dolar"), 60)
        self.D.salvar("int_relogio", "abc")
        self.assertEqual(self.D.inteiro("int_relogio"), 1)
        self.D.salvar("geo_lat", "-15.6")
        self.D.salvar("mostrar_clima", "0")
        self.D.restaurar_padroes()
        self.assertTrue(self.D.ligado("mostrar_clima"))
        self.assertEqual(self.D.obter("geo_lat"), "-15.6")  # dados internos preservados

    def test_cache_mantem_ultimo_valor_valido(self):
        t0 = datetime(2026, 12, 10, 8, 0)
        self.D.cache_sucesso("clima", {"temperatura": 31.5}, t0)
        self.D.cache_falha("clima", "sem conexão (ConnectionError) token=abc123", t0 + timedelta(minutes=30))
        c = self.D.cache("clima")
        self.assertEqual(c["dados"]["temperatura"], 31.5)
        self.assertNotIn("abc123", c["erro"])
        self.assertTrue(self.D.desatualizado(c, 1800, t0 + timedelta(minutes=31)))
        self.D.cache_sucesso("clima", {"temperatura": 30.0}, t0 + timedelta(minutes=40))
        c = self.D.cache("clima")
        self.assertIsNone(c["erro"])
        self.assertFalse(self.D.desatualizado(c, 1800, t0 + timedelta(minutes=50)))
        self.assertTrue(self.D.desatualizado(self.D.cache("cambio"), 300))

    def test_local_padrao_cuiaba(self):
        loc = self.D.local_clima()
        self.assertEqual((loc["cidade"], loc["uf"], loc["fuso"]), ("Cuiabá", "MT", "America/Cuiaba"))
        self.assertEqual((loc["latitude"], loc["longitude"]), A.COORD_PADRAO)
        self.D.salvar("cidade", "Rio de Janeiro")
        self.D.salvar("uf", "RJ")
        loc = self.D.local_clima()
        self.assertIsNone(loc["latitude"])  # será geocodificada (nada inventado)


class TestInsights(BaseBanco):
    def test_validacao_e_payload_agregado(self):
        import dashboard_ia as I
        I.validar({"resumo": "ok", "destaques": [], "pontos_de_atencao": [{"descricao": "x", "nivel": "alto"}],
                   "acoes_sugeridas": ["y"]})
        with self.assertRaises(ValueError):
            I.validar({"resumo": "", "destaques": [], "pontos_de_atencao": [], "acoes_sugeridas": []})
        with self.assertRaises(ValueError):
            I.validar({"resumo": "a", "destaques": [], "pontos_de_atencao": [{"descricao": "x", "nivel": "?"}],
                       "acoes_sugeridas": []})
        p = self.D.coletar(lambda lid: resumo())
        ind = self.D.indicadores_para_ia(p)
        texto = json.dumps(ind, ensure_ascii=False)
        self.assertNotIn("fornecedor", texto.lower())
        self.D.salvar_insight({"resumo": "r"}, "Teste (m)", ind)
        self.assertEqual(self.D.ultimo_insight()["dados"]["resumo"], "r")


@unittest.skipUnless(TEM_TK, "tkinter/tela indisponível")
class TestInterface(BaseBanco):
    def test_ranking_limita_top_10_e_agrupa_rotulos(self):
        registros = [{"uf": nome} for nome in ("mt", " MT ", "SP", "sp", None)]
        registros += [{"uf": chr(65 + i)} for i in range(12)]
        ranking = self.D.ranking_licitacoes(registros, "uf")
        self.assertEqual(ranking[:2], [("MT", 2), ("SP", 2)])
        self.assertEqual(len(ranking), 10)
        self.assertEqual(self.D.ranking_licitacoes([{}, {"modalidade": "  Pregão   Eletrônico  "},
                                                  {"modalidade": "pregão eletrônico"}], "modalidade"),
                         [("Pregão Eletrônico", 2), ("Não informado", 1)])

    def test_painel_monta_e_cancela_temporizadores(self):
        import tkinter as tk
        import dashboard
        raiz = tk.Tk()
        try:
            import estilo as E
            E.aplicar_estilo(raiz)

            class AppFalso:
                radar = None

                def resumo_de(self, lid):
                    return resumo()

            raiz.geometry("1366x768")
            p = dashboard.PainelDashboard(raiz, AppFalso())
            p.pack(fill="both", expand=True)
            # sem rede nos testes: as consultas externas não são disparadas
            p.cancelar("clima")
            p.cancelar("dolar")
            p.cancelar("radar")
            raiz.update()
            self.assertIn("relogio", p._timers)
            self.assertIn("indicadores", p._timers)
            self.assertEqual(p.cards["analise"]["valor"].cget("text"), "1")  # licitação modelo
            self.assertEqual(p.blocos["clima"]["valor"].cget("text"), dashboard.INDISPONIVEL)
            t0 = time.perf_counter()
            p.atualizar_indicadores()
            self.assertLess(time.perf_counter() - t0, 2.0)
            for g in ("1366x768", "1920x1080", "2560x1440"):
                raiz.geometry(g)
                raiz.update()
            raiz.geometry("740x620")
            raiz.update()
            self.assertTrue(p._widgets_compactos)
            self.assertEqual(p.cards["lucro"]["frame"].grid_info()["row"], 1)
            self.assertEqual(p.quadros_ranking[1][0].grid_info()["row"], 1)
            p.fonte_ranking.set("carteira")
            p._mostrar_ranking()
            self.assertIn("1 registro", p.lb_recorte.cget("text"))
            self.assertIn("SQLite", p.lb_sistema.cget("text"))
            p.destroy()
            self.assertEqual(p._timers, {})
        finally:
            raiz.destroy()


if __name__ == "__main__":
    unittest.main()
