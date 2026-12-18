"""Testes do Cadastro de Automações (v2.8): campos novos, operadores, regiões, situações, agendamento com fuso e
horários de envio, resumos, consolidação entre automações, IA (mock), modelos, progresso e preservação do banco.
Sem rede e sem mensagens reais: APIs e IA são simuladas."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False

import automacao_dados as A  # noqa: E402
import automacao_modelos as MOD  # noqa: E402

if TEM_REQUESTS:
    import automacao as AU
    import radar_api as R
    import radar_dados as RD
    from test_radar import Sessao, contratacao_pncp

AGORA = datetime(2026, 12, 10, 10, 0)   # quinta-feira


def auto(**kw):
    d = {"nome": "Painéis LED", "palavras": "painel LED\npainéis de LED\nvideowall", "excluir": "", "ufs": "MT",
         "frequencia": "60", "dias_semana": "0,1,2,3,4,5,6", "status": "ativo", "fuso": "",
         "acoes": "registrar_radar,whatsapp", "notificar_painel": 1}
    d.update(kw)
    return d


class TestCadastro(BaseBanco):
    def test_campos_novos_persistem(self):
        mid = A.salvar_monitor(auto(descricao="Monitoramento de painéis", categoria="Painéis LED", prioridade="alta",
                                    operador="e", regioes="Sudeste", situacoes="recebendo,encerrando",
                                    incluir_sigiloso=0, min_itens="2", prazo_min_dias="5", frequencia="360",
                                    horarios_envio="17:00, 08:00", modo_envio="resumo", fuso="America/Cuiaba",
                                    tipos_notificacao="nova,falha,resumo_diario",
                                    acoes="favoritar,analisar_ia,whatsapp,relatorio"), agora=AGORA)
        m = A.monitor(mid)
        self.assertEqual((m["categoria"], m["prioridade"], m["operador"], m["regioes"]),
                         ("Painéis LED", "alta", "e", "Sudeste"))
        self.assertEqual((m["min_itens"], m["prazo_min_dias"], m["incluir_sigiloso"]), (2, 5, 0))
        self.assertEqual(m["horarios_envio"], "08:00,17:00")
        self.assertEqual(m["tipos_notificacao"], "nova,resumo_diario,falha")
        self.assertEqual(m["acoes"], "registrar_radar,favoritar,analisar_ia,whatsapp,relatorio")
        self.assertEqual((m["analise_ia"], m["notificar_whatsapp"]), (1, 1))
        self.assertEqual(A.ufs_efetivas(m), ["ES", "MG", "MT", "RJ", "SP"])
        # editar: desliga WhatsApp pelas ações
        A.salvar_monitor(dict(m, acoes="registrar_radar"), mid, AGORA)
        self.assertEqual(A.monitor(mid)["notificar_whatsapp"], 0)

    def test_validacoes(self):
        for ruim in (dict(frequencia="7"), dict(fuso="Marte/Base"), dict(modo_envio="resumo", horarios_envio=""),
                     dict(regioes="Atlântida"), dict(ufs="XX"), dict(operador="talvez"), dict(prazo_min_dias="-1"),
                     dict(tipos_notificacao="spam"), dict(acoes="dar_lance")):
            with self.assertRaises(A.ErroMonitor, msg=str(ruim)):
                A.salvar_monitor(auto(**ruim))
        # município de estado fora da seleção
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor(auto(municipios=[{"uf": "SP", "codigo": "3550308", "nome": "São Paulo"}]))
        # mas aceito quando vem de uma região escolhida
        A.salvar_monitor(auto(nome="Sudeste", ufs="", regioes="Sudeste",
                              municipios=[{"uf": "SP", "codigo": "3550308", "nome": "São Paulo"}]))

    def test_frequencias_novas_e_prioridade_na_fila(self):
        a = A.salvar_monitor(auto(nome="Baixa", prioridade="baixa", frequencia="720"), agora=AGORA)
        b = A.salvar_monitor(auto(nome="Alta", prioridade="alta", frequencia="360"), agora=AGORA)
        self.assertEqual([m["id"] for m in A.monitores_devidos(AGORA)], [b, a])
        self.assertEqual(A.proxima_execucao(A.monitor(b), AGORA), AGORA + timedelta(hours=6))
        self.assertEqual(A.proxima_execucao(A.monitor(a), AGORA), AGORA + timedelta(hours=12))

    def test_fuso_cuiaba_nos_horarios(self):
        m = A.validar(auto(frequencia="horarios", horarios="08:00", fuso="America/Cuiaba"))
        base = A.do_fuso(m, datetime(2026, 12, 10, 9, 0))           # 09:00 em Cuiabá, no relógio do computador
        prox = A.proxima_execucao(m, base)
        self.assertEqual(A.para_fuso(m, prox), datetime(2026, 12, 11, 8, 0))   # amanhã 08:00 em Cuiabá

    def test_horarios_de_envio(self):
        m = A.validar(auto(horarios_envio="08:00,12:00,17:00", modo_envio="resumo"))
        self.assertEqual(A.proximo_envio(m, datetime(2026, 12, 10, 12, 30)), datetime(2026, 12, 10, 17, 0))
        self.assertEqual(A.ultimo_envio(m, datetime(2026, 12, 10, 12, 30)), datetime(2026, 12, 10, 12, 0))
        self.assertEqual(A.ultimo_envio(m, datetime(2026, 12, 10, 7, 0)), datetime(2026, 12, 9, 17, 0))

    def test_classificacao(self):
        self.assertEqual([A.classificar(p)[0] for p in (95, 80, 79, 60, 59, 40, 39, 0, None)],
                         ["alta", "alta", "interessante", "interessante", "avaliar", "avaliar", "baixa", "baixa",
                          "nao_avaliada"])

    def test_modelos_validos_e_desativados(self):
        self.assertEqual(len(MOD.MODELOS), 12)
        for nome in MOD.nomes():
            d = MOD.modelo(nome)
            self.assertEqual(d["status"], "pausado")
            self.assertFalse(d.get("valor_min") or d.get("valor_max"))     # sem valores financeiros pré-definidos
            mid = A.salvar_monitor(d, agora=AGORA)
            self.assertEqual(A.monitor(mid)["status"], "pausado")
        self.assertEqual(A.monitores_devidos(AGORA + timedelta(days=1)), [])

    def test_historico_com_filtros_e_central(self):
        mid = A.salvar_monitor(auto(), agora=AGORA)
        m = A.monitor(mid)
        e1 = A.iniciar_execucao(m, "manual", "t", AGORA - timedelta(days=3))
        A.concluir_execucao(e1, "concluida", AGORA - timedelta(days=3), encontrados=2, fonte="PNCP")
        e2 = A.iniciar_execucao(m, "worker", "t", AGORA)
        A.concluir_execucao(e2, "falha", AGORA, mensagem="erro", falhas="erro")
        self.assertEqual([x["id"] for x in A.execucoes(mid, status="falha")], [e2])
        self.assertEqual([x["id"] for x in A.execucoes(desde="2026-12-01", ate="2026-12-08")], [e1])
        c = A.central(AGORA)
        self.assertEqual((c["cadastradas"], c["ativas"], c["pausadas"], c["worker"]), (1, 1, 0, False))


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestFiltros(BaseBanco):
    def reg(self, **kw):
        return dict(R.normalizar_pncp(contratacao_pncp(1, **kw)))

    def test_operadores(self):
        r = self.reg(objeto="Fornecimento de painel de LED outdoor com instalação")
        ou = A.validar(auto(palavras="painel de LED\nlousa digital"))
        e = A.validar(auto(palavras="painel de LED\nlousa digital", operador="e"))
        exata = A.validar(auto(palavras="LED outdoor", operador="exata"))
        exata2 = A.validar(auto(palavras="outdoor LED", operador="exata"))
        self.assertTrue(AU.aceita(r, ou, AGORA))
        self.assertFalse(AU.aceita(r, e, AGORA))
        self.assertTrue(AU.aceita(r, exata, AGORA))
        self.assertFalse(AU.aceita(r, exata2, AGORA))
        # maiúsculas/acentos normalizados sem alterar o dado original
        r2 = self.reg(objeto="AQUISIÇÃO DE PAINÉIS DE LED")
        self.assertTrue(AU.aceita(r2, A.validar(auto(palavras="painéis de led")), AGORA))
        self.assertEqual(r2["objeto"], "AQUISIÇÃO DE PAINÉIS DE LED")

    def test_exclusao_prioritaria_e_por_contexto(self):
        r = self.reg(objeto="Painel LED para auditório e lâmpadas LED de reposição")
        so = self.reg(objeto="Aquisição de lâmpadas LED")
        pri = A.validar(auto(palavras="LED", excluir="lâmpadas LED"))
        ctx = A.validar(auto(palavras="painel LED\nLED", excluir="lâmpadas LED", regra_exclusao="contexto"))
        self.assertEqual(AU.motivo_descarte(r, pri, AGORA), "palavra de exclusão")
        self.assertTrue(AU.aceita(r, ctx, AGORA))          # "painel LED" aparece fora do termo excluído
        self.assertFalse(AU.aceita(so, ctx, AGORA))         # só a lâmpada: descartado

    def test_regioes_estados_e_consulta_nacional(self):
        m = A.validar(auto(ufs="", regioes="Centro-Oeste"))
        self.assertEqual([f.uf for f in AU.filtros_do_monitor(m)], ["DF", "GO", "MS", "MT"])
        muitos = A.validar(auto(ufs="", regioes="Nordeste,Norte"))
        self.assertEqual([f.uf for f in AU.filtros_do_monitor(muitos)], [""])    # 16 UFs: 1 consulta nacional
        self.assertEqual(AU.motivo_descarte(self.reg(uf="BA"), muitos, AGORA), "")
        self.assertEqual(AU.motivo_descarte(self.reg(uf="SP"), muitos, AGORA), "estado")
        brasil = A.validar(auto(ufs=""))
        self.assertEqual([f.uf for f in AU.filtros_do_monitor(brasil)], [""])

    def test_situacoes_prazo_e_sigiloso(self):
        agora = datetime(2026, 12, 10, 10, 0)
        perto = self.reg(encerra="2026-12-12T10:00:00", publicacao="2026-12-08T10:00:00")
        longe = self.reg(encerra="2027-01-30T10:00:00", publicacao="2026-11-01T10:00:00")
        enc = A.validar(auto(situacoes="encerrando", dias_encerramento="3"))
        self.assertTrue(AU.aceita(perto, enc, agora))
        self.assertFalse(AU.aceita(longe, enc, agora))
        rec = A.validar(auto(situacoes="recentes"))
        self.assertTrue(AU.aceita(perto, rec, agora))
        self.assertFalse(AU.aceita(longe, rec, agora))
        prazo = A.validar(auto(prazo_min_dias="5"))
        self.assertEqual(AU.motivo_descarte(perto, prazo, agora), "prazo restante menor que o mínimo")
        self.assertTrue(AU.aceita(longe, prazo, agora))
        rep = self.reg(objeto="REPUBLICAÇÃO - Aquisição de painel LED")
        self.assertTrue(AU.aceita(rep, A.validar(auto(situacoes="republicadas")), agora))
        sig = self.reg(valor=0)
        faixa = A.validar(auto(valor_min="100000", valor_max="1000000"))
        self.assertTrue(AU.aceita(sig, faixa, agora))                  # sigiloso incluído (padrão)
        self.assertFalse(AU.aceita(sig, dict(faixa, incluir_sigiloso=0), agora))
        self.assertEqual(AU.motivo_descarte(self.reg(valor=50), faixa, agora), "valor abaixo do mínimo")

    def test_quantidade_minima_de_itens_quando_conhecida(self):
        r = self.reg()
        m = A.validar(auto(min_itens="3"))
        self.assertTrue(AU.aceita(r, m, AGORA))                         # itens desconhecidos: não descarta
        RD.salvar_resultados([r])
        RD.salvar_itens(r["numero_controle"], [{"numero_item": 1, "descricao": "Painel", "quantidade": 1}])
        self.assertEqual(AU.motivo_descarte(r, m, AGORA), "poucos itens")


class _ResIA:
    def __init__(self, dados, provedor="mock"):
        self.dados, self.provedor = dados, provedor


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestExecucao(BaseBanco):
    def setUp(self):
        super().setUp()
        RD.salvar("intervalo_ms", "0")
        RD.salvar("portfolio", "Painéis LED\nLousas interativas")

    def semear(self, m, contratacoes, quando=None):
        regs = [R.normalizar_pncp(c) for c in contratacoes]
        RD.salvar_resultados(regs)
        for f in AU.filtros_do_monitor(m):
            res = R.ResultadoBusca(regs, [], False, False, 1, [])
            RD.registrar_consulta(f, res, lembrar=False)
        return regs

    def sem_http(self):
        return Sessao(lambda u, p: AssertionError(f"HTTP inesperado: {u}"))

    def rodar(self, mid, agora, **kw):
        return AU.executar_monitor(mid, "manual", "teste", agora, sessao=self.sem_http(), **kw)

    def test_progresso_real_e_monotono(self):
        mid = A.salvar_monitor(auto(), agora=AGORA)
        self.semear(A.monitor(mid), [contratacao_pncp(1)])
        pontos = []
        r = AU.executar_monitor(mid, "manual", "t", datetime.now(), sessao=self.sem_http(), progresso=pontos.append)
        self.assertEqual(r["status"], "concluida")
        pcts = [p["percentual"] for p in pontos]
        self.assertEqual(pcts, sorted(pcts))
        self.assertEqual((pcts[0], pcts[-1]), (0, 100))
        self.assertTrue(all("decorrido" in p and "etapa" in p for p in pontos))
        self.assertEqual(pontos[-1]["compativeis"], 1)

    def test_progresso_com_api_paginada(self):
        from test_radar import pagina_compras, pagina_pncp
        mid = A.salvar_monitor(auto(fontes="pncp"), agora=AGORA)

        def rota(url, params):
            if "pncp.gov.br" in url:
                return pagina_pncp([contratacao_pncp(int(params.get("pagina", 1)))], int(params.get("pagina", 1)), 3)
            return pagina_compras([], 1, 1)
        pontos = []
        r = AU.executar_monitor(mid, "manual", "t", datetime.now(), sessao=Sessao(rota), progresso=pontos.append)
        self.assertEqual(r["status"], "concluida")
        self.assertTrue(any(p.get("pagina") for p in pontos))
        pcts = [p["percentual"] for p in pontos]
        self.assertEqual(pcts, sorted(pcts))

    def test_modo_resumo_alta_prioridade_imediata_e_envio_no_horario(self):
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        mid = A.salvar_monitor(auto(modo_envio="resumo", horarios_envio="08:00,17:00", pontuacao_minima="0"),
                               agora=AGORA)
        m = A.monitor(mid)
        agora = datetime.now().replace(second=0, microsecond=0)
        self.semear(m, [contratacao_pncp(1)])
        self.rodar(mid, agora)                                       # linha de base
        base = len(WD.historico("saida"))
        self.semear(m, [contratacao_pncp(1), contratacao_pncp(2, objeto="Painel LED outdoor"),
                        contratacao_pncp(3, objeto="Aquisição de videowall e projetor")])
        self.rodar(mid, agora + timedelta(minutes=5))
        enviados = WD.historico("saida")
        # "Painel LED outdoor" pontua alto (portfólio) e sai na hora; videowall fica para o resumo
        self.assertEqual(len(enviados), base + 1)
        self.assertIn("alta prioridade", enviados[0]["conteudo"])
        pend = A.alertas_pendentes(mid)
        self.assertEqual(len(pend), 1)
        # o resumo sai no próximo horário de envio (08:00 ou 17:00)
        quando = A.proximo_envio(m, agora + timedelta(minutes=6)) + timedelta(minutes=1)
        self.assertEqual(AU.enviar_resumos(quando), 1)
        self.assertEqual(A.alertas_pendentes(mid), [])
        self.assertIn("Resumo", WD.historico("saida")[0]["conteudo"])
        self.assertEqual(AU.enviar_resumos(quando + timedelta(hours=1)), 0)     # não repete

    def test_consolida_mesma_licitacao_de_duas_automacoes(self):
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        a = A.salvar_monitor(auto(nome="A"), agora=AGORA)
        b = A.salvar_monitor(auto(nome="B", palavras="videowall\npainel LED"), agora=AGORA)
        agora = datetime.now()
        for mid in (a, b):
            self.semear(A.monitor(mid), [contratacao_pncp(1)])
            self.rodar(mid, agora)                                    # linhas de base
        antes = len(WD.historico("saida"))
        for mid in (a, b):
            self.semear(A.monitor(mid), [contratacao_pncp(1), contratacao_pncp(7, objeto="Painel LED indoor")])
            self.rodar(mid, agora + timedelta(minutes=5))
        self.assertEqual(len(WD.historico("saida")), antes + 1)     # B não repete o que A já enviou
        self.assertEqual(len(A.entregas(R.normalizar_pncp(contratacao_pncp(7))["numero_controle"])), 1)

    def test_sem_envio_sem_credenciais_ou_desativado(self):
        import whatsapp_dados as WD
        import segredos
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        segredos.salvar(WD.SEGREDO_CHAVE, "")
        mid = A.salvar_monitor(auto(), agora=AGORA)
        agora = datetime.now()
        self.semear(A.monitor(mid), [contratacao_pncp(1)])
        self.rodar(mid, agora)
        self.assertEqual(WD.historico("saida"), [])

    def test_falha_avisada_quando_habilitado(self):
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        mid = A.salvar_monitor(auto(tipos_notificacao="nova,falha"), agora=AGORA)
        orig = AU._executar
        AU._executar = lambda *a, **k: (_ for _ in ()).throw(OSError("disco cheio"))
        try:
            r = self.rodar(mid, datetime.now())
            self.rodar(mid, datetime.now())                          # mesma hora: não repete o aviso
        finally:
            AU._executar = orig
        self.assertEqual(r["status"], "falha")
        msgs = WD.historico("saida")
        self.assertEqual(len(msgs), 1)
        self.assertIn("Falha de monitoramento", msgs[0]["conteudo"])
        self.assertEqual(A.monitor(mid)["ultimo_status"], "falha")

    def test_ia_pontua_classifica_e_nao_inventa_valores(self):
        mid = A.salvar_monitor(auto(acoes="registrar_radar,analisar_ia,gerar_resumo,favoritar"), agora=AGORA)
        m = A.monitor(mid)
        agora = datetime.now()
        self.semear(m, [contratacao_pncp(1)])
        self.rodar(mid, agora)
        chamadas = []

        def ia(payload, instr, esquema, validar, *_):
            chamadas.append(payload)
            av = [{"numero_controle": c["numero_controle"], "pontuacao": 91, "justificativa": "aderente",
                   "parecer": "Compatível; margem estimada de 25% e custo de R$ 10.000,00", "riscos": ["prazo curto"],
                   "nao_verificado": ["exigências técnicas"]} for c in payload["contratacoes"]]
            av.append({"numero_controle": "inventado-1", "pontuacao": 99, "justificativa": "", "parecer": "",
                       "riscos": [], "nao_verificado": []})
            d = {"avaliacoes": av}
            validar(d)
            return _ResIA(d)
        self.semear(m, [contratacao_pncp(1), contratacao_pncp(5, objeto="Painel de LED para praça")])
        r = AU.executar_monitor(mid, "manual", "t", agora + timedelta(minutes=5), sessao=self.sem_http(),
                                executar_ia=ia)
        self.assertEqual(r["analises_ia"], 1)
        nc = R.normalizar_pncp(contratacao_pncp(5))["numero_controle"]
        p = r["pontuacoes"][nc]
        self.assertEqual((p["pontuacao"], p["metodo"]), (91, "ia"))
        self.assertNotIn("R$", p["detalhes"]["parecer"])
        self.assertNotIn("25%", p["detalhes"]["parecer"])
        self.assertTrue(p["detalhes"]["preliminar"])
        self.assertNotIn("inventado-1", r["pontuacoes"])
        self.assertNotIn("custos_conhecidos", json.dumps(chamadas[0]["contratacoes"]))
        op = [o for o in A.oportunidades(mid) if o["numero_controle"] == nc][0]
        self.assertEqual(op["classificacao"], "alta")
        self.assertIn("preliminar", op["resumo"])
        self.assertIn(nc, RD.favoritos())

    def test_operador_ia_com_mock_e_queda_para_ou(self):
        mid = A.salvar_monitor(auto(palavras="tela de LED gigante", operador="ia"), agora=AGORA)
        m = A.monitor(mid)
        self.semear(m, [contratacao_pncp(1, objeto="Painel LED de grande formato"),
                        contratacao_pncp(2, objeto="Lâmpadas LED tubulares")])

        def ia(payload, instr, esquema, validar, *_):
            av = [{"numero_controle": c["numero_controle"], "aderencia": 90 if "Painel" in c["objeto"] else 10}
                  for c in payload["contratacoes"]]
            return _ResIA({"avaliacoes": av})
        r = AU.executar_monitor(mid, "manual", "t", datetime.now(), sessao=self.sem_http(), executar_ia=ia)
        self.assertEqual(r["encontrados"], 1)

        def quebrada(*a, **k):
            raise RuntimeError("sem provedores")
        A.salvar_monitor(dict(A.monitor(mid), palavras="LED", operador="ia"), mid, AGORA)
        r2 = AU.executar_monitor(mid, "manual", "t", datetime.now() + timedelta(minutes=1), sessao=self.sem_http(),
                                 executar_ia=quebrada)
        self.assertEqual(r2["status"], "concluida")
        self.assertIn("regra OU", r2["mensagem"])

    def test_relatorio_pdf_gerado(self):
        mid = A.salvar_monitor(auto(acoes="registrar_radar,relatorio"), agora=AGORA)
        m = A.monitor(mid)
        reg = R.normalizar_pncp(contratacao_pncp(1))
        destino = os.path.join(self.dir, "rel.pdf")
        AU.gerar_relatorio(m, [reg], {}, AGORA, destino)
        with open(destino, "rb") as f:
            self.assertEqual(f.read(4), b"%PDF")

    def test_encerramento_proximo_avisado_uma_vez(self):
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        mid = A.salvar_monitor(auto(dias_encerramento="3"), agora=AGORA)
        m = A.monitor(mid)
        agora = datetime.now()
        enc = (agora + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
        self.semear(m, [contratacao_pncp(1, encerra=enc)])
        self.rodar(mid, agora)
        antes = len(WD.historico("saida"))
        self.rodar(mid, agora + timedelta(minutes=5))
        self.rodar(mid, agora + timedelta(minutes=10))
        msgs = WD.historico("saida")
        self.assertEqual(len(msgs), antes + 1)
        self.assertIn("Encerramento próximo", msgs[0]["conteudo"])


class TestMigracao(unittest.TestCase):
    def test_banco_v13_preservado_ao_migrar_para_14(self):
        import database
        pasta = tempfile.mkdtemp()
        caminho = os.path.join(pasta, "v13.db")
        con = sqlite3.connect(caminho)
        for n in sorted(database.MIGRACOES):
            if n <= 13:
                con.executescript(database.MIGRACOES[n])
                con.execute(f"PRAGMA user_version = {n}")
        con.execute("INSERT INTO automacao_monitores (nome, palavras, ufs) VALUES ('Antigo', 'painel LED', 'MT')")
        con.execute("INSERT INTO licitacoes (numero, objeto) VALUES ('PE 1/2026', 'Teste')")
        con.commit()
        con.close()
        anterior = database._caminho
        database.fechar()
        try:
            c = database.inicializar(caminho)
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
            m = dict(c.execute("SELECT * FROM automacao_monitores").fetchone())
            self.assertEqual((m["nome"], m["fuso"], m["modo_envio"], m["operador"]),
                             ("Antigo", "America/Cuiaba", "imediato", "ou"))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], 1)
        finally:
            database.fechar()
            database._caminho = anterior


if __name__ == "__main__":
    unittest.main()
