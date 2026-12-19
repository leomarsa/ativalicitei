"""Monitoramento de licitações por ITENS (v2.9) — correspondência, exclusão por item, cache de itens, paginação,
cancelamento, limite de candidatas, automações (alerta por item sem duplicar) e migração 15.
HTTP simulado; nenhuma mensagem real é enviada e nenhuma requisição sai da máquina."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import database  # noqa: E402

try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:  # pragma: no cover
    TEM_REQUESTS = False

if TEM_REQUESTS:
    import automacao as AU
    import automacao_dados as A
    import radar_api as R
    import radar_dados as RD
    import radar_itens as RI
    from test_radar import Resp, Sessao, contratacao_pncp, item, pagina_compras, pagina_pncp


def produto(nome, incluir="", excluir="", codigos="", corr="qualquer", ativo=1):
    return {"nome": nome, "incluir": incluir, "excluir": excluir, "codigos": codigos, "correspondencia": corr,
            "ativo": ativo}


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestCorrespondencia(unittest.TestCase):
    def setUp(self):
        self.led = dict(produto("Painel LED", "painel de led; painel led outdoor; videowall",
                                "lâmpada; luminária; iluminação pública"), id=1)

    def test_normaliza_acentos_maiusculas_plural_e_termos_colados(self):
        p = self.led
        self.assertTrue(RI.corresponde("PAINÉIS DE LED para fachada", p))
        self.assertTrue(RI.corresponde("Painel de LED P3 indoor", p))
        self.assertTrue(RI.corresponde("Solução de vídeo wall 3x3", p))         # "videowall" = "vídeo wall"
        self.assertTrue(RI.corresponde("Video-wall com controladora", p))
        self.assertIsNone(RI.corresponde("Cadeira giratória", p))

    def test_termo_composto_exige_palavras_proximas(self):
        p = dict(produto("Notebook", "computador portátil"), id=5)
        self.assertTrue(RI.corresponde("Computador portátil 14 polegadas", p))
        self.assertTrue(RI.corresponde("Portátil, computador tipo notebook", p))
        self.assertIsNone(RI.corresponde("Caixa de som estéreo para computador de mesa, alimentação USB, "
                                         "cabo de 1,5 m, com bolsa portátil", p))

    def test_todos_os_termos_e_expressao_exata(self):
        todos = dict(produto("Notebook i7", "notebook; 16gb", corr="todos"), id=2)
        self.assertTrue(RI.corresponde("Notebook core i7 16GB RAM", todos))
        self.assertIsNone(RI.corresponde("Notebook core i5 8GB", todos))
        exata = dict(produto("Lousa", "lousa interativa", corr="exata"), id=3)
        self.assertTrue(RI.corresponde("Aquisição de LOUSAS INTERATIVAS 86 polegadas", exata))
        self.assertIsNone(RI.corresponde("Lousa de vidro e caneta interativa", exata))

    def test_exclusao_vale_por_item_sem_descartar_a_licitacao(self):
        itens = [{"numero_item": 1, "descricao": "Lâmpada LED tubular 18W", "catalogo_codigo": ""},
                 {"numero_item": 2, "descricao": "Painel de LED outdoor P5", "catalogo_codigo": ""}]
        achados = RI.casar_itens(itens, [self.led])
        self.assertEqual([a["numero_item"] for a in achados], [2])
        self.assertEqual(achados[0]["modo"], "Item (descrição)")

    def test_codigo_catmat_catser(self):
        p = dict(produto("Totem", "totem de autoatendimento", codigos="451234; 99"), id=4)
        it = {"numero_item": 7, "descricao": "Equipamento conforme termo de referência", "catalogo_codigo": "451234"}
        a = RI.casar_itens([it], [p])
        self.assertEqual(a[0]["modo"], "Item (código CATMAT/CATSER)")
        self.assertEqual(a[0]["termo"], "451234")

    def test_nao_inventa_dados_do_item(self):
        it = {"numero_item": 3, "descricao": "Painel de LED", "catalogo_codigo": "", "quantidade": None,
              "valor_unitario": None, "valor_total": None}
        a = RI.casar_itens([it], [self.led])[0]
        self.assertIsNone(a["quantidade"])
        self.assertIsNone(a["valor_total"])
        texto = "\n".join(AU.linhas_itens([dict(a, produto="Painel LED")]))
        self.assertIn("qtd. não informada", texto)
        self.assertIn("não informado", texto)
        self.assertNotIn("R$ 0", texto)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestProdutosECache(BaseBanco):
    def setUp(self):
        super().setUp()
        RD.salvar("intervalo_ms", "0")

    def test_cadastro_valida_duplicidade_e_vinculo_com_automacoes(self):
        pid = RI.salvar_produto(produto("Painel LED", "painel de led"))
        with self.assertRaises(RI.ErroProduto):
            RI.salvar_produto(produto("painel led"))
        with self.assertRaises(RI.ErroProduto):
            RI.salvar_produto(produto(""))
        sem_termos = RI.salvar_produto(produto("Projetor"))
        self.assertEqual(RI.produto(sem_termos)["incluir"], "Projetor")       # o nome vale como termo
        mid = A.salvar_monitor({"nome": "Itens", "produtos": f"{pid},{sem_termos}", "modo_pesquisa": "itens",
                                "ufs": "MT", "frequencia": "60", "dias_semana": "0,1,2,3,4", "fuso": ""})
        self.assertEqual(A.monitor(mid)["palavras"], "")                     # sem duplicar palavras-chave
        RI.excluir_produto(pid)
        self.assertEqual(A.monitor(mid)["produtos"], str(sem_termos))
        with self.assertRaises(A.ErroMonitor):
            A.salvar_monitor({"nome": "Sem nada", "modo_pesquisa": "itens", "frequencia": "60", "dias_semana": "0"})

    def test_cache_de_itens_incompleto_retificado_e_vencido(self):
        reg = R.normalizar_pncp(contratacao_pncp(1))
        RD.salvar_resultados([reg])
        nc = reg["numero_controle"]
        reg = RD.obter_licitacao(nc)
        RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "X"}], completo=False)
        self.assertFalse(RI.cache_itens_valido(reg, 24))                    # lista incompleta não vale
        RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "X"}], completo=True)
        self.assertTrue(RI.cache_itens_valido(reg, 24))
        self.assertFalse(RI.cache_itens_valido(reg, 24, datetime.now() + timedelta(hours=25)))   # vencido
        # edital retificado: a data de atualização da fonte muda e o cache deixa de valer
        c = contratacao_pncp(1)
        c["dataAtualizacaoGlobal"] = "2026-12-20T10:00:00"
        RD.salvar_resultados([R.normalizar_pncp(c)])
        self.assertFalse(RI.cache_itens_valido(RD.obter_licitacao(nc), 24))

    def test_itens_preservam_lote_identificado_nos_detalhes(self):
        reg = R.normalizar_pncp(contratacao_pncp(1))
        RD.salvar_resultados([reg])
        nc = reg["numero_controle"]
        RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "X", "lote": "2"}])
        RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "X atualizado"}])
        i = RD.itens(nc)[0]
        self.assertEqual((i["lote"], i["descricao"]), ("2", "X atualizado"))


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestPesquisa(BaseBanco):
    def setUp(self):
        super().setUp()
        RD.salvar("intervalo_ms", "0")
        self.pid = RI.salvar_produto(produto("Painel LED", "painel de led; videowall", "lâmpada"))
        self.prods = RI.produtos(somente_ativos=True)
        # 3 licitações de objeto genérico: só os ITENS revelam o produto
        self.cont = [contratacao_pncp(n, objeto="Aquisição de equipamentos diversos para a secretaria")
                     for n in (1, 2, 3)]
        self.itens = {1: [item(1, descricao="Lâmpada LED 9W"), item(2, descricao="Painel de LED indoor P2.5")],
                      2: [item(1, descricao="Cadeira"), item(2, descricao="Mesa")],
                      3: [item(1, descricao="Solução videowall 2x2", valorUnitarioEstimado=None, valorTotal=None)]}
        self.lidas = []

    def rota(self, url, params):
        if "/itens" in url:
            seq = int(url.split("/compras/")[1].split("/")[1])
            if url.endswith("/quantidade"):
                return Resp(200, len(self.itens[seq]))
            self.lidas.append(seq)
            return Resp(200, self.itens[seq] if params.get("pagina", 1) == 1 else [])
        if "pncp.gov.br" in url:
            return pagina_pncp(self.cont, 1, 1)
        return pagina_compras([], 1, 1)

    def pesquisar(self, **kw):
        progresso = []
        kw.setdefault("concorrencia", 2)
        res = RI.pesquisar(R.Filtros(uf="MT", palavra="painel"), self.prods, kw.pop("modo", "itens"),
                           sessao=Sessao(self.rota), progresso=progresso.append, **kw)
        return res, progresso

    def test_encontra_pelos_itens_sem_descartar_pelo_objeto(self):
        res, prog = self.pesquisar()
        self.assertEqual(res.candidatas, 3)
        self.assertEqual(res.analisadas, 3)
        self.assertEqual(res.itens_analisados, 5)
        self.assertEqual(sorted(r["sequencial"] for r in res.registros), [1, 3])
        linhas = RI.linhas_resultado(res)
        self.assertEqual([(l["numero_item"], l["produto"]) for l in linhas], [(2, "Painel LED"), (1, "Painel LED")]
                         if linhas[0]["numero_controle"].endswith("000001/2026") else [(1, "Painel LED"),
                                                                                         (2, "Painel LED")])
        self.assertFalse(res.incompleta)
        pcts = [p["percentual"] for p in prog]
        self.assertEqual(pcts, sorted(pcts))                     # nunca regride
        self.assertEqual(pcts[-1], 100)
        # correspondências gravadas e destacáveis nos detalhes
        nc1 = self.cont[0]["numeroControlePNCP"]
        self.assertEqual([c["numero_item"] for c in RI.correspondencias(nc1)], [2])
        # a palavra digitada na busca não foi aplicada à listagem (candidatas sem filtro de objeto)
        self.assertNotIn("painel", str(RD.ultima_consulta() or ""))

    def test_portfolio_busca_produto_e_servico_apenas_nos_itens_oficiais(self):
        import portfolio

        self.prods = portfolio.produtos_radar([
            {"nome": "Painel LED", "modelo": "", "tipo": "Produto", "termos": "painel de led"},
            {"nome": "Locação de som", "modelo": "", "tipo": "Serviço", "termos": "sonorização"},
        ])
        self.cont[1]["objetoCompra"] = "Sonorização"
        self.itens[1] = [
            item(1, descricao="Painel de LED", materialOuServicoNome="Material"),
            item(2, descricao="Painel de LED", materialOuServicoNome="Serviço"),
        ]
        self.itens[3] = [item(1, descricao="Sonorização de evento", materialOuServicoNome="Serviço")]
        res, _ = self.pesquisar()
        linhas = RI.linhas_resultado(res)
        self.assertEqual({(l["produto"], l["numero_item"]) for l in linhas},
                         {("Painel LED", 1), ("Locação de som", 1)})
        self.assertEqual(len(linhas), 2)
        self.assertEqual(sorted(r["sequencial"] for r in res.registros), [1, 3])

    def test_reutiliza_cache_de_itens(self):
        self.pesquisar()
        self.assertEqual(sorted(self.lidas), [1, 2, 3])
        self.lidas.clear()
        res, _ = self.pesquisar()
        self.assertEqual(self.lidas, [])                         # listas completas e válidas: nenhuma releitura
        self.assertEqual(res.do_cache_itens, 3)
        self.lidas.clear()
        self.pesquisar(reusar=False)
        self.assertEqual(sorted(self.lidas), [1, 2, 3])

    def test_paginacao_dos_itens(self):
        muitos = [item(n, descricao="Painel de LED" if n == 7 else f"Item {n}") for n in range(1, 8)]
        self.itens[1] = muitos

        def rota(url, params):
            if "/itens" in url and "/compras/2026/1/" in url and not url.endswith("/quantidade"):
                pg, tam = params.get("pagina", 1), params.get("tamanhoPagina", 7)
                return Resp(200, muitos[(pg - 1) * 3:(pg - 1) * 3 + 3] if tam == 3 else muitos)
            return self.rota(url, params)
        orig = R.itens

        def itens_pag(cli, reg, progresso=None, tamanho=None):
            return orig(cli, reg, progresso=progresso, tamanho=3)
        R.itens = itens_pag
        try:
            res = RI.pesquisar(R.Filtros(uf="MT"), self.prods, "itens", sessao=Sessao(rota), concorrencia=1)
        finally:
            R.itens = orig
        nc1 = self.cont[0]["numeroControlePNCP"]
        self.assertEqual(len(RD.itens(nc1)), 7)
        self.assertIn(7, [a["numero_item"] for a in res.achados[nc1]])

    def test_falha_na_api_marca_pesquisa_incompleta_e_nao_grava_cache(self):
        def rota(url, params):
            if "/compras/2026/2/itens" in url:
                return Resp(422, {"message": "parâmetro inválido"})
            return self.rota(url, params)
        res = RI.pesquisar(R.Filtros(uf="MT"), self.prods, "itens", sessao=Sessao(rota), concorrencia=1)
        self.assertTrue(res.incompleta)
        self.assertEqual(len(res.sem_itens), 1)
        self.assertIn("INCOMPLETA", res.resumo())
        reg2 = RD.obter_licitacao(self.cont[1]["numeroControlePNCP"])
        self.assertFalse(RI.cache_itens_valido(reg2, 24))

    def test_limite_de_candidatas(self):
        res, _ = self.pesquisar(max_candidatas=10)
        self.assertFalse(res.incompleta)
        self.cont += [contratacao_pncp(n, objeto="Diversos") for n in range(4, 15)]
        for n in range(4, 15):
            self.itens[n] = [item(1, descricao="Caneta")]
        res, _ = self.pesquisar(max_candidatas=10, forcar=True)
        self.assertTrue(res.incompleta)
        self.assertEqual(res.nao_analisadas, 4)
        self.assertEqual(res.analisadas, 10)

    def test_cancelamento_seguro(self):
        cancelar = threading.Event()

        def rota(url, params):
            if "/itens" in url and not url.endswith("/quantidade"):
                cancelar.set()
            return self.rota(url, params)
        cli = R.ClienteHTTP(cancelar, 5, sessao=Sessao(rota), dormir=lambda s: None)
        res = RI.pesquisar(R.Filtros(uf="MT"), self.prods, "itens", cliente=cli, concorrencia=1)
        self.assertTrue(res.cancelada)
        self.assertTrue(res.incompleta)
        self.assertIn("CANCELADA", res.resumo())

    def test_modo_objeto_nao_le_itens(self):
        self.cont.append(contratacao_pncp(9, objeto="Aquisição de painéis de LED"))
        res, _ = self.pesquisar(modo="objeto")
        self.assertEqual(self.lidas, [])
        self.assertEqual([r["sequencial"] for r in res.registros], [9])
        self.assertEqual(res.achados[res.registros[0]["numero_controle"]][0]["modo"], "Objeto")

    def test_termo_avulso_nao_grava_correspondencias(self):
        res = RI.pesquisar(R.Filtros(uf="MT"), [RI.produto_avulso("cadeira")], "itens", sessao=Sessao(self.rota))
        self.assertEqual(len(res.registros), 1)
        n = database.conexao().execute("SELECT COUNT(*) FROM radar_itens_match").fetchone()[0]
        self.assertEqual(n, 0)


@unittest.skipUnless(TEM_REQUESTS, "requests não instalado")
class TestAutomacaoPorItens(BaseBanco):
    def setUp(self):
        super().setUp()
        RD.salvar("intervalo_ms", "0")
        RD.salvar("portfolio", "Painéis LED")
        self.pid = RI.salvar_produto(produto("Painel LED", "painel de led", "lâmpada"))
        self.mid = A.salvar_monitor({"nome": "Itens LED", "produtos": str(self.pid), "modo_pesquisa": "itens",
                                     "ufs": "MT", "frequencia": "60", "dias_semana": "0,1,2,3,4,5,6",
                                     "status": "ativo", "notificar_whatsapp": 1, "notificar_painel": 1, "fuso": ""})
        self.cont = [contratacao_pncp(1, objeto="Aquisição de material permanente"),
                     contratacao_pncp(2, objeto="Material de expediente")]
        self.itens = {1: [item(1, descricao="Lâmpada LED"), item(2, descricao="Painel de LED P3", quantidade=2.0,
                                                                  valorUnitarioEstimado=1500.0, valorTotal=3000.0)],
                      2: [item(1, descricao="Papel A4")]}

    def rota(self, url, params):
        if "/itens" in url:
            seq = int(url.split("/compras/")[1].split("/")[1])
            if url.endswith("/quantidade"):
                return Resp(200, len(self.itens[seq]))
            return Resp(200, self.itens[seq] if params.get("pagina", 1) == 1 else [])
        if "pncp.gov.br" in url:
            return pagina_pncp(self.cont, 1, 1)
        return pagina_compras([], 1, 1)

    def executar(self, agora):
        return AU.executar_monitor(self.mid, "manual", "teste", agora, sessao=Sessao(self.rota), forcar_api=True)

    def test_alerta_por_item_sem_duplicar_por_destinatario(self):
        WD = self.configurar_whatsapp(numeros=("5565999990001", "5565999990002"))
        WD.salvar("alertas_radar", "1")
        agora = datetime.now()
        r = self.executar(agora)                                         # linha de base
        self.assertTrue(r["primeira"])
        self.assertEqual(r["encontrados"], 1)
        self.assertIn("itens: 2 licitação(ões) e 3 item(ns) analisados", r["mensagem"])
        base = WD.historico("saida")
        self.assertEqual(len(base), 2)                                   # um resumo por destinatário
        self.assertIn("Painel de LED P3", base[0]["conteudo"])
        self.assertNotIn("Lâmpada", base[0]["conteudo"])                 # exclusão aplicada ao item

        # novo item compatível numa licitação já conhecida + licitação nova (cache de itens desligado para reler)
        RD.salvar("itens_reusar_cache", "0")
        self.itens[1].append(item(3, descricao="Painel de LED outdoor P5"))
        self.cont.append(contratacao_pncp(3, objeto="Equipamentos"))
        self.itens[3] = [item(1, descricao="Painel de LED indoor")]
        r = self.executar(agora + timedelta(minutes=5))
        self.assertEqual(len(r["novos"]), 1)
        msgs = WD.historico("saida")
        self.assertEqual(len(msgs), 4)
        novo = msgs[0]["conteudo"] if "P5" in msgs[0]["conteudo"] else msgs[1]["conteudo"]
        self.assertIn("Item 3", novo)
        self.assertIn("Novo item compatível", novo)
        self.assertNotIn("Item 2: Painel de LED P3", novo)              # item já informado não se repete

        # nada mudou: nenhuma notificação nova
        r = self.executar(agora + timedelta(minutes=10))
        self.assertEqual(len(WD.historico("saida")), 4)
        # entregas registradas por contratação, item e destinatário
        nc1 = self.cont[0]["numeroControlePNCP"]
        ent = [e for e in A.entregas(nc1) if e["tipo"] == "item"]
        self.assertEqual(len(ent), 4)                                    # 2 itens × 2 destinatários

    def test_valor_do_item_vem_dos_dados_oficiais(self):
        WD = self.configurar_whatsapp()
        WD.salvar("alertas_radar", "1")
        self.executar(datetime.now())
        txt = WD.historico("saida")[0]["conteudo"]
        self.assertIn("2 UN × R$ 1.500,00 = R$ 3.000,00", txt)

    def test_monitoramento_desligado_nao_pesquisa_itens(self):
        RD.salvar("itens_monitorar", "0")
        s = Sessao(self.rota)
        r = AU.executar_monitor(self.mid, "manual", "teste", datetime.now(), sessao=s, forcar_api=True)
        self.assertEqual(r["encontrados"], 0)
        self.assertFalse([c for c in s.chamadas if "/itens" in c[0]])
        self.assertIn("monitoramento de itens desativado", r["mensagem"])

    def test_sem_whatsapp_nao_envia(self):
        self.configurar_whatsapp(ativo=False)
        self.executar(datetime.now())
        import whatsapp_dados as WD
        self.assertEqual(WD.historico("saida"), [])


class TestMigracao15(unittest.TestCase):
    def test_v14_para_v15_preserva_dados(self):
        d = tempfile.mkdtemp()
        try:
            caminho = os.path.join(d, "v14.db")
            con = sqlite3.connect(caminho)
            for n in range(1, 15):
                con.executescript(database.MIGRACOES[n])
            con.execute("PRAGMA user_version = 14")
            con.execute("INSERT INTO licitacoes (numero, orgao) VALUES ('PE 9/2026', 'Prefeitura')")
            con.execute("INSERT INTO automacao_monitores (nome, palavras) VALUES ('Antiga', 'painel LED')")
            con.commit()
            con.close()
            database.fechar()
            con = database.inicializar(caminho)
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
            self.assertEqual(con.execute("SELECT numero FROM licitacoes").fetchone()[0], "PE 9/2026")
            m = con.execute("SELECT palavras, produtos, modo_pesquisa FROM automacao_monitores").fetchone()
            self.assertEqual(tuple(m), ("painel LED", "", "objeto"))
            tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"radar_produtos", "radar_itens_match"} <= tabelas)
            cols = {r[1] for r in con.execute("PRAGMA table_info(radar_licitacoes)")}
            self.assertTrue({"itens_em", "itens_completos", "itens_ref"} <= cols)
        finally:
            database.fechar()
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
