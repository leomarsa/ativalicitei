"""Radar Licitei — cache inteligente das buscas e progresso percentual (HTTP simulado; sem internet)."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from decimal import Decimal

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

import database  # noqa: E402
import radar_api as R  # noqa: E402
from test_radar import (Resp, cliente, contratacao_compras, contratacao_pncp, pagina_compras,  # noqa: E402
                        pagina_pncp, TEM_REQUESTS)

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TELA = True
except Exception:  # noqa: BLE001  (sem tkinter ou sem monitor)
    TEM_TELA = False


def resultado(registros, incompleta=False, cancelada=False):
    return R.ResultadoBusca(registros, [], incompleta, cancelada, 3, [])


def reg(n, encerra=None, **kw):
    """Registro normalizado como o motor devolve."""
    return R.normalizar_pncp(contratacao_pncp(n, encerra=encerra, **kw))


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        database.fechar()
        self._bk = database.BACKUP_DIR
        database.BACKUP_DIR = self.dir
        database.inicializar(os.path.join(self.dir, "t.db"))
        import radar_dados
        self.D = radar_dados

    def tearDown(self):
        database.fechar()
        database.BACKUP_DIR = self._bk
        shutil.rmtree(self.dir, ignore_errors=True)

    def gravar(self, filtros, registros, **kw):
        self.D.salvar_resultados(registros)
        return self.D.registrar_consulta(filtros, resultado(registros, **kw))


@unittest.skipUnless(hasattr(R, "normalizar_pncp"), "normalizador indisponível")
class TestCache(Base):
    def test_config_padrao_30_minutos(self):
        cc = self.D.config_cache()
        self.assertEqual((cc.ativo, cc.minutos, cc.auto_atualizar, cc.usar_anterior), (True, 30, True, True))
        self.D.salvar("cache_minutos", "47")
        self.assertEqual(self.D.config_cache().minutos, 60)       # arredonda para uma das opções 5/15/30/60/120

    def test_cache_valido_e_filtros_equivalentes(self):
        f = R.Filtros(uf="MT", codigo_ibge="5103403", municipio="Cuiabá", palavra="aquisicao LED")
        self.gravar(f, [reg(1), reg(2)])
        eq = R.Filtros(uf="mt", codigo_ibge="5103403", municipio="CUIABÁ", palavra="led  Aquisição aquisicao")
        c = self.D.consulta_cache(eq, 30)
        self.assertIsNotNone(c)
        self.assertEqual(len(c["registros"]), 2)
        self.assertFalse(c["vencido"])

    def test_filtros_diferentes_nao_usam_cache(self):
        base = dict(uf="MT", codigo_ibge="5103403", palavra="led")
        self.gravar(R.Filtros(**base), [reg(1)])
        for mudanca in ({"uf": "RJ"}, {"codigo_ibge": "5108402"}, {"palavra": "notebook"}, {"modalidade": 6},
                        {"situacao": "todas"}, {"fonte": "pncp"},
                        {"publicacao_inicio": datetime(2026, 12, 1).date()}, {"valor_min": Decimal("100")},
                        {"valor_max": Decimal("5000")}):
            with self.subTest(mudanca=mudanca):
                self.assertIsNone(self.D.consulta_cache(R.Filtros(**{**base, **mudanca}), 30))

    def test_expiracao(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1)])
        futuro = datetime.now() + timedelta(minutes=31)
        self.assertIsNone(self.D.consulta_cache(f, 30, agora=futuro))
        venc = self.D.consulta_cache(f, 30, permitir_vencido=True, agora=futuro)
        self.assertTrue(venc["vencido"])
        self.assertIsNotNone(self.D.consulta_cache(f, 60, agora=futuro))   # validade maior configurada

    def test_consulta_sem_resultados_tambem_e_cache(self):
        f = R.Filtros(uf="AC", palavra="inexistente")
        self.gravar(f, [])
        c = self.D.consulta_cache(f, 30)
        self.assertIsNotNone(c)
        self.assertEqual(c["registros"], [])

    def test_registros_locais_parciais_nao_sao_cache_completo(self):
        f = R.Filtros(uf="MT", situacao="todas")
        self.gravar(f, [reg(1)], incompleta=True)
        self.assertIsNone(self.D.consulta_cache(f, permitir_vencido=True))
        locais = self.D.resultados_locais_parciais(f)
        self.assertEqual(len(locais), 1)
        self.assertEqual(self.D.resultados_locais_parciais(R.Filtros(uf="RJ", situacao="todas")), [])

    def test_incompleta_ou_cancelada_nao_e_cache(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1)], incompleta=True)
        self.assertIsNone(self.D.consulta_cache(f, 30))
        self.gravar(f, [reg(1)], incompleta=True, cancelada=True)
        self.assertIsNone(self.D.consulta_cache(f, 30, permitir_vencido=True))

    def test_completa_anterior_continua_valendo_depois_de_parcial(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1), reg(2)])
        self.gravar(f, [reg(1)], incompleta=True)
        self.assertEqual(len(self.D.consulta_cache(f, 30)["registros"]), 2)

    def test_prazos_reavaliados(self):
        f = R.Filtros(uf="MT", situacao="abertas")
        logo = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S")
        self.gravar(f, [reg(1, encerra=logo), reg(2)])
        self.assertEqual(len(self.D.consulta_cache(f, 30)["registros"]), 2)
        depois = datetime.now() + timedelta(minutes=20)
        c = self.D.consulta_cache(f, 30, agora=depois)
        self.assertEqual([r["numero_controle"] for r in c["registros"]], [reg(2)["numero_controle"]])

    def test_sem_duplicidade_e_atualiza_pelo_numero_de_controle(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1), reg(2)])
        self.gravar(f, [reg(1, valor=2500.0), reg(2)])
        con = database.conexao()
        self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_licitacoes").fetchone()[0], 2)
        v = con.execute("SELECT valor_estimado FROM radar_licitacoes WHERE numero_controle = ?",
                        (reg(1)["numero_controle"],)).fetchone()[0]
        self.assertEqual(Decimal(v), Decimal("2500"))

    def test_favoritos_e_importadas_preservados_ao_atualizar_e_ao_limpar(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1), reg(2), reg(3), reg(4)])
        nc1, nc2, nc3, nc4 = (reg(n)["numero_controle"] for n in (1, 2, 3, 4))
        self.D.alternar_favorito(nc1)
        con = database.conexao()
        with con:
            con.execute("INSERT INTO licitacoes (numero, orgao, numero_controle_pncp) VALUES ('PE 9/2026','X',?)",
                        (nc2,))
            con.execute("UPDATE radar_licitacoes SET analise_ia = '{}' WHERE numero_controle = ?", (nc3,))
        self.D.salvar_itens(nc4, [{"numero_item": 1, "descricao": "Painel"}])
        self.gravar(f, [reg(1), reg(2), reg(3), reg(4)])          # nova busca: favoritos intactos
        self.assertIn(nc1, self.D.favoritos())
        lic_antes = con.execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0]
        r = self.D.limpar_cache()
        self.assertEqual(r["licitacoes"], 1)                        # só o 4 (sem vínculo)
        restantes = {x[0] for x in con.execute("SELECT numero_controle FROM radar_licitacoes")}
        self.assertEqual(restantes, {nc1, nc2, nc3})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_itens WHERE numero_controle = ?",
                                     (nc4,)).fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_consultas").fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], lic_antes)
        self.assertIn(nc1, self.D.favoritos())
        self.assertIsNone(self.D.consulta_cache(f, 30))
        e = self.D.estatisticas_cache()
        self.assertEqual((e["consultas"], e["licitacoes"], e["protegidas"]), (0, 3, 3))

    def test_cache_parcialmente_limpo_nao_e_usado(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1), reg(2)])
        con = database.conexao()
        with con:
            con.execute("DELETE FROM radar_licitacoes WHERE numero_controle = ?", (reg(2)["numero_controle"],))
        self.assertIsNone(self.D.consulta_cache(f, 30))

    def test_chave_preenchida_em_consultas_antigas(self):
        f = R.Filtros(uf="MT", palavra="led")
        self.gravar(f, [reg(1)])
        con = database.conexao()
        with con:
            con.execute("UPDATE radar_consultas SET chave = NULL")
        self.assertIsNotNone(self.D.consulta_cache(f, 30))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_consultas WHERE chave IS NULL").fetchone()[0], 0)

    def test_ultima_consulta_reaberta_do_cache(self):
        fa, fb = R.Filtros(uf="MT"), R.Filtros(uf="RJ")
        ca = self.gravar(fa, [reg(1)])
        self.gravar(fb, [])
        self.D.marcar_consulta_usada(ca)
        self.assertEqual(self.D.ultima_consulta()["id"], ca)
        cn = self.gravar(fb, [])                                     # consulta nova vira a última
        self.assertEqual(self.D.ultima_consulta()["id"], cn)

    def test_detalhes_recentes(self):
        self.gravar(R.Filtros(uf="MT"), [reg(1)])
        nc = reg(1)["numero_controle"]
        self.assertFalse(self.D.detalhes_recentes(self.D.obter_licitacao(nc)))
        self.D.detalhes_atualizados(nc)
        self.assertTrue(self.D.detalhes_recentes(self.D.obter_licitacao(nc)))
        self.assertFalse(self.D.detalhes_recentes(self.D.obter_licitacao(nc),
                                                  agora=datetime.now() + timedelta(minutes=31)))

    def test_persiste_apos_fechar_e_reabrir(self):
        f = R.Filtros(uf="MT")
        self.gravar(f, [reg(1)])
        caminho = database.caminho_banco()
        database.fechar()
        database.inicializar(caminho)
        self.assertIsNotNone(self.D.consulta_cache(f, 30))

    def test_gravacao_em_segundo_plano(self):
        import threading
        f = R.Filtros(uf="MT")
        erro = []

        def rodar():
            try:
                self.gravar(f, [reg(1), reg(2)])
            except Exception as exc:  # noqa: BLE001
                erro.append(exc)
        t = threading.Thread(target=rodar)
        t.start()
        t.join()
        self.assertEqual(erro, [])
        self.assertEqual(len(self.D.consulta_cache(f, 30)["registros"]), 2)


class TestMigracaoV10(unittest.TestCase):
    def test_v9_para_v10_nao_destrutiva(self):
        d = tempfile.mkdtemp()
        bk = database.BACKUP_DIR
        try:
            database.fechar()
            database.BACKUP_DIR = d
            caminho = os.path.join(d, "v9.db")
            con = sqlite3.connect(caminho)
            for n in range(1, 10):
                con.executescript(database.MIGRACOES[n])
            con.execute("PRAGMA user_version = 9")
            con.execute("INSERT INTO radar_licitacoes (numero_controle, objeto) VALUES ('X-1-000001/2026', 'LED')")
            con.execute("INSERT INTO radar_favoritos (numero_controle) VALUES ('X-1-000001/2026')")
            con.execute("INSERT INTO radar_consultas (parametros, status, total, resultado) VALUES "
                        "('{\"uf\": \"MT\"}', 'concluida', 1, '[\"X-1-000001/2026\"]')")
            con.commit()
            con.close()
            con = database.inicializar(caminho)
            self.assertGreaterEqual(con.execute("PRAGMA user_version").fetchone()[0], 10)
            self.assertEqual(con.execute("SELECT objeto FROM radar_licitacoes").fetchone()[0], "LED")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM radar_favoritos").fetchone()[0], 1)
            cols = {r[1] for r in con.execute("PRAGMA table_info(radar_consultas)")}
            self.assertTrue({"chave", "duracao_ms"} <= cols)
            idx = {r[1] for r in con.execute("PRAGMA index_list(radar_consultas)")}
            self.assertIn("ix_radar_consultas_chave", idx)
        finally:
            database.fechar()
            database.BACKUP_DIR = bk
            shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestProgresso(unittest.TestCase):
    def rota(self, paginas=3, falhar_compras=False):
        def r(u, p):
            if "pncp.gov.br" in u:
                pg = int(p.get("pagina", 1))
                return pagina_pncp([contratacao_pncp(pg * 10 + i) for i in range(2)], pg, paginas)
            if falhar_compras:
                return Resp(503)
            if p.get("codigoModalidade") == 5:
                return pagina_compras([contratacao_compras(500)], 1, 1)
            return pagina_compras([], 1, 0)
        return r

    def test_percentual_real_sem_regressao(self):
        c, _ = cliente(self.rota())
        ev = []
        res = R.buscar(R.Filtros(uf="MT"), c, progresso=ev.append)
        pcts = [e["percentual"] for e in ev]
        self.assertEqual(pcts, sorted(pcts))
        self.assertTrue(all(5 <= p <= 95 for p in pcts))
        self.assertEqual(pcts[-1], 95)                    # 95–100 % ficam para a gravação e a apresentação
        api = [e for e in ev if e["percentual"] < 90]
        self.assertTrue(any(e.get("total_paginas") == 3 for e in api))
        self.assertIn("Consolidando", " ".join(e["etapa"] for e in ev))
        self.assertGreater(len(set(pcts)), 3)              # avança de verdade, página a página
        self.assertFalse(res.incompleta)

    def test_falha_de_api_continua_sem_regredir(self):
        c, _ = cliente(self.rota(falhar_compras=True))
        ev = []
        res = R.buscar(R.Filtros(uf="MT"), c, progresso=ev.append)
        pcts = [e["percentual"] for e in ev]
        self.assertEqual(pcts, sorted(pcts))
        self.assertTrue(res.incompleta)
        self.assertTrue(res.registros)                     # o PNCP respondeu

    def test_cancelamento_nao_chega_a_95(self):
        import threading
        cancelar = threading.Event()
        ev = []

        def prog(info):
            ev.append(info)
            if info.get("pagina") == 1:
                cancelar.set()
        c, _ = cliente(self.rota(paginas=5), cancelar)
        res = R.buscar(R.Filtros(uf="MT", fonte="pncp"), c, progresso=prog)
        self.assertTrue(res.cancelada)
        self.assertTrue(all(e["percentual"] < 90 for e in ev))


@unittest.skipUnless(TEM_TELA and TEM_REQUESTS, "sem interface gráfica")
class TestTelaBusca(Base):
    def setUp(self):
        super().setUp()
        import estilo as E
        import radar
        self.E, self.radar = E, radar
        self.msgs = []
        self._orig = (E.info, E.erro, E.confirmar, R.ClienteHTTP)
        E.info = lambda *a, **k: self.msgs.append(("info", a))
        E.erro = lambda *a, **k: self.msgs.append(("erro", a))
        E.confirmar = lambda *a, **k: True
        self.chamadas = 0
        self.urls = []
        self.falhar = False
        teste = self
        original = R.ClienteHTTP

        class Falso(original):
            def __init__(self, cancelar=None, timeout=30, **kw):
                def rota(u, p):
                    teste.chamadas += 1
                    teste.urls.append(u)
                    if teste.falhar:
                        return ConnectionError("rede fora")
                    if "pncp.gov.br" in u:
                        return pagina_pncp([contratacao_pncp(1), contratacao_pncp(2)], 1, 1)
                    return pagina_compras([], 1, 0)
                from test_radar import Sessao
                super().__init__(cancelar, timeout, sessao=Sessao(rota), dormir=lambda s: None)
        R.ClienteHTTP = Falso
        self.root = tk.Tk()
        self.root.withdraw()
        E.aplicar_estilo(self.root)
        app = type("App", (), {"licitacao_importada": lambda *a: None})()
        self.painel = radar.PainelRadar(self.root, app)
        self.busca = self.painel.busca

    def tearDown(self):
        self.E.info, self.E.erro, self.E.confirmar, R.ClienteHTTP = self._orig
        self.root.destroy()
        super().tearDown()

    def esperar(self):
        fim = time.time() + 20
        while self.busca.tarefa is not None and self.busca.tarefa.ativa and time.time() < fim:
            self.root.update()
            time.sleep(0.02)
        for _ in range(5):
            self.root.update()
            time.sleep(0.02)

    def test_segunda_busca_vem_do_cache_e_atualizar_ignora(self):
        f = R.Filtros(uf="MT", fonte="pncp")
        self.busca.buscar(f)
        self.esperar()
        self.assertGreater(self.chamadas, 0)
        self.assertEqual(int(self.busca.barra["value"]), 100)
        self.assertIn("API OFICIAL", self.busca.lb_origem.cget("text"))
        self.assertEqual(len(self.busca.registros), 2)
        antes = self.chamadas
        self.busca.buscar(R.Filtros(uf="mt", fonte="pncp"))
        self.esperar()
        self.assertEqual(self.chamadas, antes)                      # nenhuma requisição: cache
        self.assertIn("CACHE LOCAL", self.busca.lb_origem.cget("text"))
        self.assertEqual(int(self.busca.barra["value"]), 100)
        self.assertEqual(len(self.busca.registros), 2)
        self.busca.atualizar()                                      # manual: ignora o cache
        self.esperar()
        self.assertGreater(self.chamadas, antes)

    def test_api_indisponivel_mostra_cache_anterior(self):
        f = R.Filtros(uf="MT", fonte="pncp")
        self.busca.buscar(f)
        self.esperar()
        self.falhar = True
        self.busca.atualizar()
        self.esperar()
        self.assertEqual(len(self.busca.registros), 2)              # resultado anterior preservado
        self.assertIn("CACHE LOCAL", self.busca.lb_origem.cget("text"))
        self.assertNotEqual(int(self.busca.barra["value"]), 100)    # consulta parcial não chega a 100 %

    def test_busca_mais_restrita_filtra_o_que_ja_foi_baixado(self):
        self.busca.buscar(R.Filtros(uf="MT", fonte="pncp"))
        self.esperar()
        antes = self.chamadas
        self.busca.buscar(R.Filtros(uf="MT", fonte="pncp", palavra="led", modalidade=6))
        self.esperar()
        self.assertEqual(self.chamadas, antes)                      # nada baixado de novo
        self.assertEqual(len(self.busca.registros), 2)
        self.assertIn("Filtrado da consulta", self.busca.lb_prog.cget("text"))

    def test_atualizar_traz_so_o_publicado_desde_a_ultima(self):
        self.busca.buscar(R.Filtros(uf="MT", fonte="pncp"))
        self.esperar()
        self.assertTrue(any("/proposta" in u for u in self.urls))
        self.urls.clear()
        self.busca.atualizar()
        self.esperar()
        self.assertTrue(self.urls and all("/publicacao" in u for u in self.urls))   # incremental
        self.assertEqual(len(self.busca.registros), 2)
        ultima = self.D.ultima_consulta()
        self.assertEqual(ultima["status"], "concluida")
        self.assertTrue(ultima["avisos"].startswith(self.D.AVISO_INCREMENTAL))
        self.D.salvar("cache_incremental_horas", "0")               # desligada: volta a ser completa
        self.urls.clear()
        self.busca.atualizar()
        self.esperar()
        self.assertTrue(any("/proposta" in u for u in self.urls))

    def test_cache_desligado_sempre_consulta(self):
        self.D.salvar("cache_ativo", "0")
        f = R.Filtros(uf="MT", fonte="pncp")
        self.busca.buscar(f)
        self.esperar()
        antes = self.chamadas
        self.busca.buscar(f)
        self.esperar()
        self.assertGreater(self.chamadas, antes)


if __name__ == "__main__":
    unittest.main()
