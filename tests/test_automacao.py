"""Radar Automático — monitores, agenda, travas, cache, detecção de novidades e notificações sem duplicidade.
HTTP simulado; nenhuma mensagem real é enviada."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import sys
import threading
import unittest
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False

import automacao_dados as A  # noqa: E402

if TEM_REQUESTS:
    import automacao as AU
    import radar_api as R
    import radar_dados as RD
    from test_radar import Sessao, contratacao_pncp, pagina_pncp, pagina_compras

AGORA = datetime(2026, 12, 10, 10, 0)          # quinta-feira


def monitor_base(**kw):
    d = {"nome": "Painéis LED MT", "palavras": "painel LED, painéis LED\nlousa interativa", "excluir": "locação",
         "ufs": "MT", "frequencia": "60", "dias_semana": "0,1,2,3,4", "status": "ativo", "notificar_whatsapp": 1,
         "notificar_painel": 1, "fuso": ""}   # fuso "" = relógio do computador (testes independem do TZ)
    d.update(kw)
    return d


class TestMonitores(BaseBanco):
    def test_validacao(self):
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(nome=""))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(palavras=""))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(valor_min="10.000,00", valor_max="5000"))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(frequencia="horarios", horarios=""))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(hora_inicio="18:00", hora_fim="08:00"))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base(ufs="Mato Grosso"))
        mid = A.salvar_monitor(monitor_base(valor_min="10.000,50", ufs="mt, ms"))
        m = A.monitor(mid)
        self.assertEqual((m["valor_min"], m["ufs"]), ("10000.50", "MS,MT"))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(monitor_base())               # nome repetido

    def test_varios_monitores_independentes_e_persistencia(self):
        a = A.salvar_monitor(monitor_base(nome="A"))
        b = A.salvar_monitor(monitor_base(nome="B", palavras="projetor", frequencia="15"))
        A.definir_status(b, "pausado")
        import database
        database.fechar()
        database.inicializar(os.path.join(self.dir, "t.db"))
        self.assertEqual({m["nome"]: m["status"] for m in A.monitores()}, {"A": "ativo", "B": "pausado"})
        self.assertNotEqual(A.monitor(a)["frequencia"], A.monitor(b)["frequencia"])
        c = A.duplicar_monitor(a)
        self.assertEqual(A.monitor(c)["status"], "pausado")

    def test_agenda_intervalos(self):
        m = A.validar(monitor_base(frequencia="30"))
        self.assertEqual(A.proxima_execucao(m, AGORA), AGORA + timedelta(minutes=30))
        m = A.validar(monitor_base(frequencia="120", hora_inicio="08:00", hora_fim="18:00"))
        self.assertEqual(A.proxima_execucao(m, datetime(2026, 12, 10, 17, 30)), datetime(2026, 12, 11, 8, 0))
        # sexta 17:30 -> segunda 08:00 (fim de semana fora)
        self.assertEqual(A.proxima_execucao(m, datetime(2026, 12, 11, 17, 30)), datetime(2026, 12, 14, 8, 0))

    def test_agenda_diaria_e_horarios(self):
        m = A.validar(monitor_base(frequencia="diaria", horarios="07:30"))
        self.assertEqual(A.proxima_execucao(m, AGORA), datetime(2026, 12, 11, 7, 30))
        m = A.validar(monitor_base(frequencia="horarios", horarios="08:00, 13:30, 17:00"))
        self.assertEqual(A.proxima_execucao(m, AGORA), datetime(2026, 12, 10, 13, 30))
        self.assertEqual(A.proxima_execucao(m, datetime(2026, 12, 11, 17, 5)), datetime(2026, 12, 14, 8, 0))

    def test_devidos_e_pausa_geral(self):
        mid = A.salvar_monitor(monitor_base(), agora=AGORA)
        self.assertEqual([m["id"] for m in A.monitores_devidos(AGORA)], [mid])
        A.salvar("automacoes_pausadas", "1")
        self.assertEqual(A.monitores_devidos(AGORA), [])

    def test_travas_entre_processos(self):
        self.assertTrue(A.adquirir_trava("x", "worker", 60, AGORA))
        self.assertTrue(A.adquirir_trava("x", "worker", 60, AGORA))          # o mesmo dono renova
        res = []
        t = threading.Thread(target=lambda: res.append(A.adquirir_trava("x", "gui", 60, AGORA)))  # outra conexão
        t.start()
        t.join()
        self.assertEqual(res, [False])
        self.assertTrue(A.adquirir_trava("x", "gui", 60, AGORA + timedelta(seconds=61)))   # expirou
        A.liberar_trava("x", "gui")
        self.assertEqual(A.travas(), [])

    def test_execucao_interrompida_recuperada(self):
        mid = A.salvar_monitor(monitor_base())
        eid = A.iniciar_execucao(A.monitor(mid), "worker", "w", AGORA)
        self.assertEqual(A.recuperar_execucoes_interrompidas(AGORA + timedelta(hours=1)), 1)
        self.assertEqual(A.execucoes(mid)[0]["status"], "interrompida")
        self.assertEqual(A.execucoes(mid)[0]["id"], eid)

    def test_estado_worker(self):
        A.gravar_estado_worker(pid=123, status="executando", batimento=AGORA.strftime(A.FMT))
        self.assertTrue(A.worker_ativo(AGORA + timedelta(seconds=30)))
        self.assertFalse(A.worker_ativo(AGORA + timedelta(minutes=10)))
        A.pedir_parada()
        self.assertEqual(A.estado_worker()["parar"], 1)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestMotor(BaseBanco):
    def setUp(self):
        super().setUp()
        RD.salvar("intervalo_ms", "0")
        RD.salvar("portfolio", "Painéis LED\nLousas interativas\nProjetores")
        self.mid = A.salvar_monitor(monitor_base(), agora=AGORA)

    def regs(self, *contratacoes):
        return [R.normalizar_pncp(c) for c in contratacoes]

    def semear_cache(self, registros, quando=None):
        """Grava uma consulta completa no cache do Radar (mesma chave que o monitor usa)."""
        f = AU.filtros_do_monitor(A.monitor(self.mid))[0]
        RD.salvar_resultados(registros)
        res = R.ResultadoBusca(registros, [], False, False, 2, [])
        cid = RD.registrar_consulta(f, res, lembrar=False)
        if quando:
            import database
            con = database.conexao()
            with con:
                con.execute("UPDATE radar_consultas SET concluida_em=? WHERE id=?", (quando.strftime(A.FMT), cid))
        return cid

    def sessao(self, registros_pncp):
        def rota(url, params):
            if "pncp.gov.br" in url:
                return pagina_pncp(registros_pncp, 1, 1)
            return pagina_compras([], 1, 1)
        return Sessao(rota)

    def executar(self, agora, sessao=None, **kw):
        if sessao is None:
            sessao = Sessao(lambda u, p: AssertionError(f"HTTP inesperado: {u}"))
        return AU.executar_monitor(self.mid, "manual", "teste", agora, sessao=sessao, **kw)

    def test_filtros_locais(self):
        m = A.monitor(self.mid)
        base = dict(R.normalizar_pncp(contratacao_pncp(1)))
        self.assertTrue(AU.aceita(base, m))
        self.assertFalse(AU.aceita(dict(base, objeto="Locação de painéis LED"), m))      # exclusão
        self.assertFalse(AU.aceita(dict(base, objeto="Material de limpeza"), m))
        self.assertTrue(AU.aceita(dict(base, objeto="Aquisição de LOUSA INTERATIVA"), m))
        m2 = A.validar(dict(m, valor_min="5000"))
        self.assertFalse(AU.aceita(base, m2))                                          # 1.000 < 5.000
        self.assertTrue(AU.aceita(dict(base, valor_estimado=None), m2))                # sigiloso: incluído (padrão)
        self.assertFalse(AU.aceita(dict(base, valor_estimado=None), dict(m2, incluir_sigiloso=0)))
        m3 = A.validar(dict(m, municipios=[{"uf": "MT", "codigo": "5108402", "nome": "Várzea Grande"}]))
        self.assertFalse(AU.aceita(base, m3))
        m4 = A.validar(dict(m, modalidades="8"))
        self.assertFalse(AU.aceita(base, m4))

    def test_reutiliza_cache_sem_http(self):
        agora = datetime.now()
        self.semear_cache(self.regs(contratacao_pncp(1), contratacao_pncp(2, objeto="Material de limpeza")))
        r = self.executar(agora)
        self.assertEqual(r["status"], "concluida")
        self.assertTrue(r["do_cache"])
        self.assertEqual(r["encontrados"], 1)
        self.assertEqual(A.execucoes(self.mid)[0]["requisicoes"], 0)

    def test_cache_vencido_consulta_api_e_grava_cache(self):
        agora = datetime.now()
        self.semear_cache(self.regs(contratacao_pncp(1)), quando=agora - timedelta(hours=3))
        s = self.sessao([contratacao_pncp(1), contratacao_pncp(3, objeto="Lousas interativas 86 polegadas")])
        r = self.executar(agora, s)
        self.assertFalse(r["do_cache"])
        self.assertGreater(len(s.chamadas), 0)
        self.assertEqual(r["encontrados"], 2)
        # a consulta virou cache: a próxima execução não chama a API
        s2 = Sessao(lambda u, p: AssertionError("não devia consultar"))
        r2 = self.executar(agora + timedelta(minutes=1), s2)
        self.assertTrue(r2["do_cache"])
        self.assertEqual(s2.chamadas, [])
        # o filtro exibido na tela do Radar não foi trocado pelo monitor
        self.assertEqual(RD.obter("ultimos_filtros"), "")

    def test_linha_de_base_depois_novas_alteracoes_e_prazos(self):
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        agora = datetime.now()
        c1, c2 = contratacao_pncp(1), contratacao_pncp(2, objeto="Lousa interativa")
        self.semear_cache(self.regs(c1, c2))
        r = self.executar(agora)
        self.assertTrue(r["primeira"])
        msgs = WD.historico("saida")
        self.assertEqual(len(msgs), 1)                      # um resumo, não um alerta por licitação
        self.assertIn("Automação ativada", msgs[0]["conteudo"])

        # nova licitação + prazo alterado + edital alterado
        novo_prazo = (datetime.now() + timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%S")
        c1b = contratacao_pncp(1, encerra=novo_prazo)
        c2b = dict(c2, objetoCompra="Lousa interativa 75 polegadas (retificado)")
        c3 = contratacao_pncp(3, objeto="Painel LED outdoor")
        self.semear_cache(self.regs(c1b, c2b, c3))
        r = self.executar(agora + timedelta(minutes=5))
        self.assertFalse(r["primeira"])
        self.assertEqual((len(r["novos"]), len(r["alterados"]), len(r["prazos"])), (1, 1, 1))
        msgs = WD.historico("saida")
        self.assertEqual(len(msgs), 2)
        texto = msgs[0]["conteudo"]
        for trecho in ("Oportunidade de alta prioridade", "Alteração de edital", "Mudança de prazo", "Painel LED outdoor",
                       "Parecer preliminar", "pncp.gov.br/app/editais/"):
            self.assertIn(trecho, texto)
        import dashboard_dados as DD
        tipos = {a["tipo"] for a in DD.listar_alertas()}
        self.assertTrue({"radar_auto", "edital", "radar_prazo"} <= tipos)

        # mesma situação de novo: nenhuma notificação duplicada
        self.semear_cache(self.regs(c1b, c2b, c3))
        r = self.executar(agora + timedelta(minutes=10))
        self.assertEqual(r["notificacoes"], 0)
        self.assertEqual(len(WD.historico("saida")), 2)

    def test_pontuacao_minima(self):
        RD.salvar("portfolio", "Painéis LED outdoor de alta resolução")
        A.salvar_monitor(dict(A.monitor(self.mid), pontuacao_minima=80), self.mid, AGORA)
        agora = datetime.now()
        self.semear_cache(self.regs(contratacao_pncp(1)))
        self.executar(agora)                                                  # linha de base
        fraca = contratacao_pncp(5, objeto="Aquisição de painéis LED")
        forte = contratacao_pncp(6, objeto="Painel LED outdoor de alta resolução")
        self.semear_cache(self.regs(contratacao_pncp(1), fraca, forte))
        r = self.executar(agora + timedelta(minutes=1))
        nomes = [x["numero_controle"] for x, _ in r["novos"]]
        self.assertEqual(len(nomes), 1)
        self.assertIn("000006", nomes[0])
        self.assertIn("abaixo da pontuação mínima", r["mensagem"])

    def test_sem_portfolio_nao_inventa_pontuacao(self):
        RD.salvar("portfolio", "")
        import compatibilidade as C
        reg = self.regs(contratacao_pncp(1))[0]
        self.assertIsNone(C.avaliar([reg])[reg["numero_controle"]]["pontuacao"])

    def test_ia_opcional_respeita_registros(self):
        import compatibilidade as C
        reg = self.regs(contratacao_pncp(1))[0]

        class Res:
            provedor, dados = "Simulado", {"avaliacoes": [
                {"numero_controle": reg["numero_controle"], "pontuacao": 92, "justificativa": "objeto igual"},
                {"numero_controle": "INVENTADO-1", "pontuacao": 100, "justificativa": "x"}]}
        r = C.avaliar([reg], usar_ia=True, executar=lambda *a: Res())
        self.assertEqual(r[reg["numero_controle"]]["pontuacao"], 92)
        self.assertNotIn("INVENTADO-1", r)

        def falha(*a):
            raise RuntimeError("sem provedor")
        import database
        database.conexao().execute("DELETE FROM radar_pontuacoes")
        r = C.avaliar([reg], usar_ia=True, executar=falha)
        self.assertEqual(r[reg["numero_controle"]]["metodo"], "termos")
        self.assertIn("IA indisponível", r[reg["numero_controle"]]["justificativa"])

    def test_execucao_simultanea_bloqueada(self):
        self.semear_cache(self.regs(contratacao_pncp(1)))
        A.adquirir_trava(AU.TRAVA_MONITOR.format(self.mid), "outro-processo", 600, datetime.now())
        r = self.executar(datetime.now())
        self.assertEqual(r["status"], "ignorada")
        self.assertEqual(A.execucoes(self.mid)[0]["status"], "ignorada")

    def test_apis_ocupadas_adia(self):
        A.adquirir_trava(AU.TRAVA_API, "radar-da-interface", 600, datetime.now())
        r = self.executar(datetime.now())
        self.assertEqual(r["status"], "ignorada")
        prox = datetime.strptime(A.monitor(self.mid)["proxima_execucao"], A.FMT)
        self.assertLessEqual(prox, datetime.now() + timedelta(minutes=3))

    def test_falha_registrada_e_reagendada(self):
        orig = AU.obter_registros
        AU.obter_registros = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disco cheio"))
        try:
            r = self.executar(AGORA)
        finally:
            AU.obter_registros = orig
        self.assertEqual(r["status"], "falha")
        e = A.execucoes(self.mid)[0]
        self.assertEqual(e["status"], "falha")
        self.assertIn("disco cheio", e["mensagem"])
        self.assertEqual(A.travas(), [])                     # trava liberada
        self.assertEqual(A.monitor(self.mid)["proxima_execucao"], (AGORA + timedelta(hours=1)).strftime(A.FMT))

    def test_api_fora_do_ar_usa_cache_anterior(self):
        agora = datetime.now()
        self.semear_cache(self.regs(contratacao_pncp(1)), quando=agora - timedelta(hours=3))
        import requests as rq
        s = Sessao(lambda u, p: rq.exceptions.ConnectionError("fora do ar"))
        orig = R.ESPERAS
        R.ESPERAS = (0, 0, 0)
        try:
            r = self.executar(agora, s)
        finally:
            R.ESPERAS = orig
        self.assertEqual(r["status"], "concluida")
        self.assertEqual(r["encontrados"], 1)
        self.assertIn("cache anterior", r["mensagem"])

    def test_ciclo_do_worker(self):
        self.semear_cache(self.regs(contratacao_pncp(1)))
        outro = A.salvar_monitor(monitor_base(nome="Pausado"), agora=AGORA)
        A.definir_status(outro, "pausado")
        A._con().execute("UPDATE automacao_monitores SET proxima_execucao = '2000-01-01 00:00:00' WHERE id = ?",
                         (self.mid,))   # devido agora, independentemente do relógio da máquina
        A._con().commit()
        esperas = []
        res = AU.ciclo("worker-teste", datetime.now(), dormir=esperas.append)
        self.assertEqual([n for n, _ in res], ["Painéis LED MT"])
        self.assertEqual(A.monitores_devidos(datetime.now()), [])     # reagendado


if __name__ == "__main__":
    unittest.main()
