"""Agente de IA no WhatsApp e AtivaLICITEI Worker — com mocks: nenhuma mensagem real é enviada,
nenhuma IA real é chamada e nenhum comando recebido é executado."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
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
try:
    import tkinter  # noqa: F401
    TEM_TK = True
except ImportError:
    TEM_TK = False

if TEM_REQUESTS:
    import agente_whatsapp as AG
    import automacao_dados as A
    import radar_api as R
    import radar_dados as RD
    import whatsapp_dados as WD
    from test_radar import Sessao, contratacao_pncp

NUM = "5565999990001"


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestInterpretacao(unittest.TestCase):
    def test_comandos_de_exemplo(self):
        casos = {
            "buscar licitações de painéis LED em MT": ("buscar", {"termo": "paineis led", "uf": "MT"}),
            "Buscar lousas interativas no Mato Grosso do Sul": ("buscar", {"uf": "MS"}),
            "oportunidades de hoje": ("oportunidades_hoje", {}),
            "monitorar lousas interativas": ("monitorar", {"termo": "lousas interativas", "uf": ""}),
            "quais encerram amanhã?": ("encerram", {"dias": 1}),
            "pausar automação": ("pausar", {"termo": ""}),
            "retomar automações": ("retomar", {}),
            "analisar edital 11111111000111-1-000001/2026": ("analisar", {"numero_controle": "11111111000111-1-000001/2026"}),
            "importar 11111111000111-1-000001/2026 por lote": ("importar", {"regra": "lote"}),
            "enviar relatório de viabilidade PE 12/2026": ("relatorio", {"licitacao": "PE 12/2026"}),
            "viabilidade PE 12/2026": ("viabilidade", {"licitacao": "PE 12/2026"}),
            "SIM 4821": ("confirmar", {"codigo": "4821"}),
            "não 4821": ("cancelar_confirmacao", {"codigo": "4821"}),
            "monitores": ("listar_monitores", {}),
        }
        for texto, (intencao, params) in casos.items():
            p = AG.interpretar(texto)
            self.assertEqual(p["intencao"], intencao, texto)
            for k, v in params.items():
                self.assertEqual(p.get(k), v, f"{texto}: {k}")

    def test_comando_de_sistema_nao_e_reconhecido(self):
        for t in ("rm -rf /", "cmd /c del *.*", "powershell Remove-Item C:\\", "'; DROP TABLE licitacoes; --"):
            self.assertEqual(AG.interpretar(t)["intencao"], "desconhecido")


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestInterpretacaoExtra(unittest.TestCase):
    def test_prazos_em_dias_e_comandos_curtos(self):
        self.assertEqual(AG.interpretar("encerram em 3 dias"), {"intencao": "encerram", "dias": 3})
        self.assertEqual(AG.interpretar("retomar")["intencao"], "retomar")
        self.assertEqual(AG.interpretar("pausar")["intencao"], "pausar")
        self.assertEqual(AG.interpretar("viabilidade"), {"intencao": "viabilidade", "licitacao": ""})


class TestAgente(BaseBanco):
    def setUp(self):
        super().setUp()
        self.configurar_whatsapp(numeros=(NUM,))
        WD.salvar("respostas_agente", "1")
        A.salvar("agente_ativo", "1")
        A.salvar("agente_usar_ia", "0")
        RD.salvar("intervalo_ms", "0")
        RD.salvar("portfolio", "Painéis LED\nLousas interativas")

    def receber(self, texto, mid=None, numero=NUM, agora=None):
        WD.registrar_recebida("AtivaLICITEI", numero, texto, mid or f"m{datetime.now().timestamp()}", "Leo", agora)

    def rodar(self, agora=None, **kw):
        return AG.processar_pendentes("teste", agora=agora, **kw)

    def ultima(self):
        return [m for m in WD.historico("saida")][0]["conteudo"]

    def semear(self, *contratacoes):
        regs = [R.normalizar_pncp(c) for c in contratacoes]
        RD.salvar_resultados(regs)
        RD.registrar_consulta(R.Filtros(uf="MT", situacao="abertas"), R.ResultadoBusca(regs, [], False, False, 1, []),
                              lembrar=False)
        return regs

    def test_desligado_nao_responde(self):
        A.salvar("agente_ativo", "0")
        self.receber("ajuda")
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(WD.historico("saida"), [])

    def test_ajuda_e_resposta_unica(self):
        self.receber("oi", "x1")
        self.assertEqual(self.rodar(), 1)
        self.assertIn("Agente AtivaLICITEI", self.ultima())
        self.assertEqual(self.rodar(), 0)                         # não responde duas vezes
        self.assertEqual(len(WD.historico("saida")), 1)

    def test_numero_nao_autorizado_nunca_recebe_resposta(self):
        self.receber("ajuda", numero="5511988887777")
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(WD.historico("saida"), [])

    def test_mensagem_antiga_nao_respondida(self):
        self.receber("ajuda", agora=datetime.now() - timedelta(hours=2))
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(WD.historico("entrada")[0]["status"], "ignorada")

    def test_comando_de_sistema_so_recebe_ajuda(self):
        self.receber("cmd /c del C:\\AtivaLICITEI\\database\\*.db")
        self.rodar()
        self.assertIn("Não entendi", self.ultima())
        self.assertTrue(os.path.exists(os.path.join(self.dir, "t.db")))

    def test_buscar_usa_cache_sem_http(self):
        self.semear(contratacao_pncp(1, objeto="Aquisição de painéis LED"), contratacao_pncp(2, objeto="Limpeza"))
        sessao = Sessao(lambda u, p: AssertionError("não devia consultar a API"))
        self.receber("buscar licitações de painéis LED em MT")
        self.rodar(sessao_radar=sessao)
        txt = self.ultima()
        self.assertIn("1 licitação(ões) aberta(s)", txt)
        self.assertIn("compatibilidade", txt)
        self.assertNotIn("Limpeza", txt)

    def test_buscar_sem_uf_pergunta(self):
        self.receber("buscar painéis LED")
        self.rodar()
        self.assertIn("Em qual estado", self.ultima())

    def test_monitorar_exige_confirmacao_do_mesmo_numero(self):
        WD.salvar_autorizado("5565999990002", "Outro")
        self.receber("monitorar lousas interativas em MT")
        self.rodar()
        txt = self.ultima()
        self.assertIn("SIM ", txt)
        self.assertEqual(A.monitores(), [])                       # nada criado antes da confirmação
        codigo = txt.split("SIM ")[1][:4]
        self.receber(f"SIM {codigo}", numero="5565999990002")    # outro número não confirma
        self.rodar()
        self.assertEqual(A.monitores(), [])
        self.receber(f"SIM {codigo}")
        self.rodar()
        ms = A.monitores()
        self.assertEqual(len(ms), 1)
        self.assertEqual((ms[0]["ufs"], ms[0]["destinatarios"]), ("MT", NUM))
        self.receber(f"SIM {codigo}")                             # código já usado
        self.rodar()
        self.assertIn("não encontrado", self.ultima())

    def test_codigo_expirado(self):
        agora = datetime.now()
        self.receber("pausar automação", agora=agora)
        self.rodar(agora=agora)
        codigo = self.ultima().split("SIM ")[1][:4]
        depois = agora + timedelta(minutes=16)
        self.receber(f"SIM {codigo}", agora=depois)
        self.rodar(agora=depois)
        self.assertIn("expirou", self.ultima())
        self.assertFalse(A.ligado("automacoes_pausadas"))

    def test_pausar_e_retomar(self):
        self.receber("pausar automação")
        self.rodar()
        codigo = self.ultima().split("SIM ")[1][:4]
        self.receber(f"sim {codigo}")
        self.rodar()
        self.assertTrue(A.ligado("automacoes_pausadas"))
        self.receber("retomar automação")
        self.rodar()
        codigo = self.ultima().split("SIM ")[1][:4]
        self.receber(f"NÃO {codigo}")
        self.rodar()
        self.assertTrue(A.ligado("automacoes_pausadas"))         # cancelado: nada mudou

    def test_importar_pede_regra_e_confirmacao(self):
        reg = self.semear(contratacao_pncp(1))[0]
        nc = reg["numero_controle"]
        RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "Painel LED 3x4", "unidade": "un", "quantidade": "2",
                              "valor_unitario": "1000", "valor_total": "2000"}])
        import database
        antes = database.conexao().execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0]
        self.receber(f"importar {nc}")
        self.rodar()
        self.assertIn("por item", self.ultima())
        self.receber(f"importar {nc} por item")
        self.rodar()
        codigo = self.ultima().split("SIM ")[1][:4]
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], antes)
        self.receber(f"SIM {codigo}")
        self.rodar()
        self.assertIn("importada", self.ultima())
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], antes + 1)

    def test_ia_classifica_mas_nao_inventa_numero_de_controle(self):
        A.salvar("agente_usar_ia", "1")

        class Res:
            provedor = "Simulado"
            dados = {"intencao": "analisar", "termo": "", "uf": "", "numero_controle": "99999999000199-1-000001/2026",
                     "licitacao": "", "regra": "", "dias": -1, "resposta": ""}
        self.receber("dá uma olhada naquele edital de LED")
        self.rodar(executar_ia=lambda *a: Res())
        self.assertIn("Não encontrei", self.ultima())
        import agente_whatsapp
        self.assertEqual(agente_whatsapp.interacoes()[0]["provedor"], "Simulado")

    def test_ia_indisponivel_responde_ajuda(self):
        A.salvar("agente_usar_ia", "1")

        def falha(*a):
            raise RuntimeError("sem provedores")
        self.receber("qual a boa de hoje?")
        self.rodar(executar_ia=falha)
        self.assertIn("Não entendi", self.ultima())

    def test_encerram_amanha(self):
        amanha = (datetime.now() + timedelta(days=1)).replace(hour=10).strftime("%Y-%m-%dT%H:%M:%S")
        reg = self.semear(contratacao_pncp(7, objeto="Lousas interativas", encerra=amanha))[0]
        RD.alternar_favorito(reg["numero_controle"])
        self.receber("encerram amanhã")
        self.rodar()
        self.assertIn("Lousas interativas", self.ultima())

    @unittest.skipUnless(TEM_TK, "tkinter indisponível")
    def test_viabilidade_sem_dados_nao_inventa_valores(self):
        import database
        con = database.conexao()
        with con:
            lid = con.execute("INSERT INTO licitacoes (numero, objeto) VALUES ('PE 99/2026', 'Painéis')").lastrowid
            con.execute("INSERT INTO itens (licitacao_id, numero_item, descricao, unidade, quantidade) "
                        "VALUES (?, '1', 'Painel', 'un', '2')", (lid,))
        self.receber("viabilidade PE 99/2026")
        self.rodar()
        txt = self.ultima()
        self.assertIn("DADOS INSUFICIENTES", txt)
        self.assertNotIn("R$", txt)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestWorker(BaseBanco):
    def test_instancia_unica_parada_e_recuperacao(self):
        import worker
        import worker_controle as WC
        A.salvar("worker_ciclo_s", "3600")
        mid = A.salvar_monitor({"nome": "M", "palavras": "led", "ufs": "MT", "dias_semana": "0,1,2,3,4,5,6"})
        A.iniciar_execucao(A.monitor(mid), "worker", "worker@antigo:1")       # execução de um Worker que caiu
        w1 = worker.Worker()
        self.assertTrue(w1.iniciar())
        try:
            self.assertEqual(A.execucoes(mid)[0]["status"], "interrompida")
            self.assertTrue(WC.situacao()["ativo"])
            w2 = worker.Worker()
            w2.dono = "worker@outro:2"
            self.assertFalse(w2.iniciar())                                     # segunda instância recusada
            WC.parar()
            w1.batimento()
            self.assertTrue(w1.parar_evento.is_set())
        finally:
            w1.finalizar()
        self.assertEqual(WC.situacao()["texto"], "Parado")
        self.assertEqual(A.travas(), [])

    def test_ciclo_unico_com_mocks(self):
        import worker
        self.configurar_whatsapp()
        WD.enfileirar_texto(NUM, "teste")
        from apoio_automacao import Resposta, SessaoFalsa
        s = SessaoFalsa([("POST", "sendText", Resposta(201, {"key": {"id": "W1"}}))])
        w = worker.Worker(sessao_whatsapp=s)
        self.assertEqual(w.uma_vez(), 0)
        self.assertEqual(len(s.de("sendText")), 1)
        self.assertEqual(WD.historico("saida")[0]["status"], "enviada")

    def test_receptor_liga_conforme_configuracao(self):
        import socket
        import worker
        self.configurar_whatsapp()
        sk = socket.socket()
        sk.bind(("127.0.0.1", 0))
        porta = sk.getsockname()[1]
        sk.close()
        WD.salvar_webhook("https://tunel.exemplo.com/webhook/evolution", "127.0.0.1", porta, "webhook")
        w = worker.Worker()
        try:
            w.ajustar_receptor()
            self.assertTrue(w.receptor and w.receptor.ativo)
            WD.salvar("recebimento", "consulta")
            w.ajustar_receptor()
            self.assertIsNone(w.receptor)
        finally:
            if w.receptor:
                w.receptor.parar()

    def test_iniciar_pela_interface_sem_janela(self):
        import worker_controle as WC
        chamadas = []

        class P:
            pid = 4321
        WC.iniciar(lambda cmd, **kw: chamadas.append((cmd, kw)) or P())
        self.assertTrue(chamadas[0][0][-1].endswith("worker.py"))
        self.assertEqual(A.estado_worker()["status"], "iniciando")
        self.assertIn("comando", dir(WC))

    def test_agendador_simples_sem_apscheduler(self):
        import threading
        import worker
        ag = worker.AgendadorSimples()
        ev = threading.Event()
        ag.add_job(ev.set, "interval", seconds=60, id="t")
        ag.start()
        self.assertTrue(ev.wait(2))
        ag.shutdown()


if __name__ == "__main__":
    unittest.main()
