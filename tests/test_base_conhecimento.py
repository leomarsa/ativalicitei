"""Testes da fase 5: base de conhecimento do AtivaLICITEI AI (pareceres, lances, capital de giro,
modais de logística, instrução permanente, migração v6 e relatório de 16 seções)."""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calculos_viabilidade as V  # noqa: E402
import logistica_calc as LC  # noqa: E402

try:
    import tkinter  # noqa: F401
    TEM_TK = True
except ImportError:  # shell sem interface gráfica
    TEM_TK = False

DESP_OK = {"frete": D("500"), "instalacao": D("300"), "garantia": D("0"), "financeiros": D("0")}


def item(**kw):
    d = dict(id=1, numero="01", descricao="Painel", unidade="un", quantidade=D("2"), teto_unit=D("17920.83"),
             fornecedor="Fornecedor 2", aquisicao_unit=D("9000"), qtd_cotacoes=3, menor_cotacao=D("9000"),
             maior_cotacao=D("10000"), despesas=dict(DESP_OK), impostos_pct=D("10"), margem_pct=D("20"),
             margem_minima_pct=D("12"))
    d.update(kw)
    return V.ItemEntrada(**d)


def prem(**kw):
    d = dict(contingencia_pct=D("5"), comissao_pct=None, margem_lance_ideal=D("30"),
             margem_lance_competitivo=D("20"), margem_minima_referencia=D("10"))
    d.update(kw)
    return V.Premissas(**d)


class TestPareceres(unittest.TestCase):
    def test_nomes_da_base_de_conhecimento(self):
        self.assertEqual(V.PARECERES, ("RECOMENDADO", "RECOMENDADO COM RESSALVAS", "NÃO RECOMENDADO",
                                       "DADOS INSUFICIENTES"))
        self.assertEqual(V.normalizar_classificacao("VIÁVEL"), V.RECOMENDADO)
        self.assertEqual(V.normalizar_classificacao("INCONCLUSIVA"), V.DADOS_INSUFICIENTES)

    def test_niveis_de_risco(self):
        self.assertEqual(V.Risco("médio", "x", "y").nivel, "moderado")
        self.assertEqual(V.Risco("crítico", "x", "y").nivel, "crítico")
        u = V.calcular_item(item(teto_unit=D("10000")), prem())
        self.assertTrue(any(r.nivel == "crítico" for r in u.riscos))


class TestLances(unittest.TestCase):
    def test_lance_ideal_30_e_competitivo_20(self):
        u = V.calcular_item(item(teto_unit=D("20000")), prem())
        # custo completo 19740; ideal: 19740 / (1 - 0,10 - 0,30) / 2 = 16450,00
        self.assertEqual(u.lance_ideal_unit, D("16450.00"))
        # competitivo: 19740 / 0,70 / 2 = 14100,00
        self.assertEqual(u.lance_competitivo_unit, D("14100.00"))
        self.assertEqual(u.lance_ideal_total, D("32900.00"))
        self.assertEqual(u.lance_ideal_situacao, "")

    def test_acima_do_teto_e_inviavel(self):
        u = V.calcular_item(item(teto_unit=D("15000")), prem())
        self.assertTrue(u.lance_ideal_situacao.startswith("inviável"))
        self.assertEqual(u.lance_competitivo_situacao, "")

    def test_minimo_autorizado_usa_referencia_quando_vazio(self):
        u = V.calcular_item(item(margem_minima_pct=None), prem())
        self.assertTrue(u.referencia_minima_aplicada)
        self.assertEqual(u.margem_minima_pct, D("10"))
        # 19740 / 0,80 / 2 = 12337,50
        self.assertEqual(u.minimo_unit, D("12337.50"))
        self.assertNotEqual(u.classificacao, V.DADOS_INSUFICIENTES)
        self.assertTrue(u.observacoes)

    def test_minimo_do_item_abaixo_da_referencia_sobe(self):
        u = V.calcular_item(item(margem_minima_pct=D("8")), prem())
        self.assertEqual(u.margem_minima_pct, D("10"))
        self.assertGreaterEqual(u.margem_no_minimo, D("10"))

    def test_minimo_do_item_maior_prevalece(self):
        u = V.calcular_item(item(margem_minima_pct=D("15")), prem())
        self.assertFalse(u.referencia_minima_aplicada)
        self.assertEqual(u.margem_minima_pct, D("15"))

    def test_competitivo_nunca_abaixo_do_minimo(self):
        u = V.calcular_item(item(margem_minima_pct=D("19.99"), margem_pct=D("25")),
                            prem(margem_lance_competitivo=D("12")))
        self.assertEqual(u.lance_competitivo_unit, u.minimo_unit)
        self.assertIn("mínimo", u.lance_competitivo_situacao)

    def test_sem_referencia_mantem_regra_antiga(self):
        u = V.calcular_item(item(margem_minima_pct=None), prem(margem_minima_referencia=None))
        self.assertEqual(u.classificacao, V.DADOS_INSUFICIENTES)

    def test_lote_soma_lances(self):
        a = V.analisar([item(lote="1"), item(id=2, numero="02", lote="1")], prem(criterio="lote"))
        lote = a.unidades[0]
        self.assertEqual(lote.lance_ideal_total, a.itens[0].lance_ideal_total * 2)

    def test_desconto_maximo_formula(self):
        u = V.calcular_item(item(), prem())
        esperado = ((1 - u.minimo_total / u.teto_total) * 100).quantize(D("0.01"))
        self.assertEqual(u.desconto_max_pct, esperado)


class TestCapitalGiro(unittest.TestCase):
    def analise(self):
        return V.analisar([item()], prem())

    def test_deficit_e_critico(self):
        a = self.analise()
        g = V.analisar_capital_giro(a, disponivel=D("1000"), prazo_entrega_dias=30, prazo_recebimento_dias=30,
                                    taxa_mensal_pct=D("2"))
        self.assertEqual(g.nivel, "crítico")
        self.assertLess(g.saldo, 0)
        self.assertEqual(g.dias_exposicao, 60)
        self.assertEqual(len(g.atrasos), 3)
        # custo extra de 30 dias = necessidade × 2 %
        self.assertEqual(g.atrasos[0].custo_financeiro_extra, (g.necessidade * D("0.02")).quantize(D("0.01")))
        self.assertTrue(any(r.nivel == "crítico" for r in V.riscos_capital(g)))

    def test_sem_dados_nao_inventa(self):
        g = V.analisar_capital_giro(self.analise())
        self.assertIsNone(g.saldo)
        self.assertIsNone(g.custo_financeiro)
        self.assertTrue(all(x.custo_financeiro_extra is None for x in g.atrasos))
        self.assertGreaterEqual(len(g.pendencias), 3)

    def test_folga_e_baixo(self):
        g = V.analisar_capital_giro(self.analise(), disponivel=D("1000000"), prazo_entrega_dias=10,
                                    prazo_recebimento_dias=30)
        self.assertEqual(g.nivel, "baixo")


class TestModais(unittest.TestCase):
    def test_aereo(self):
        e = LC.EntradaTrajeto(modal="aereo", viagens=D("2"), profissionais=D("2"), passagem_valor=D("1500"),
                              locacao_veiculo=D("400"), transporte_local=D("100"), diarias=D("3"),
                              valor_diaria=D("250"), seguro_carga=D("50"))
        r = LC.calcular(e)
        self.assertTrue(r.completo, r.pendencias)
        self.assertEqual(r.partes["passagens"], D("3000.00"))
        self.assertEqual(r.partes["combustivel"], D("0.00"))
        # 3000 + 400 + 100 + 1500 (hospedagem) + 50 = 5050 por viagem
        self.assertEqual(r.custo_viagem, D("5050.00"))
        self.assertEqual(r.total, D("10100.00"))

    def test_aereo_sem_passagem_fica_pendente(self):
        r = LC.calcular(LC.EntradaTrajeto(modal="aereo", viagens=D("1"), profissionais=D("1")))
        self.assertFalse(r.completo)

    def test_transportadora(self):
        r = LC.calcular(LC.EntradaTrajeto(modal="transportadora", viagens=D("1"), frete_transportadora=D("3200"),
                                          carga_descarga=D("300")))
        self.assertTrue(r.completo, r.pendencias)
        self.assertEqual(r.total, D("3500.00"))
        r = LC.calcular(LC.EntradaTrajeto(modal="transportadora", viagens=D("1")))
        self.assertFalse(r.completo)

    def test_rodoviario_continua_exigindo_distancia(self):
        r = LC.calcular(LC.EntradaTrajeto(viagens=D("1")))
        self.assertTrue(any("distância" in p for p in r.pendencias))


class ComBanco(unittest.TestCase):
    def setUp(self):
        import database
        self.dir = tempfile.mkdtemp()
        self.db = database
        database.fechar()
        database.inicializar(os.path.join(self.dir, "t.db"), criar_modelo=True)

    def tearDown(self):
        self.db.fechar()
        shutil.rmtree(self.dir, ignore_errors=True)


class TestBaseConhecimento(ComBanco):
    def test_instrucao_permanente_com_regras_fixas(self):
        import conhecimento_ia as K
        txt = K.instrucoes()
        self.assertIn("Ganhar uma licitação não é mais importante", txt)
        self.assertIn("REGRAS FIXAS", txt)
        K.salvar_base("Texto personalizado " * 20)
        self.assertTrue(K.personalizada())
        txt = K.instrucoes()
        self.assertIn("Texto personalizado", txt)
        self.assertIn("REGRAS FIXAS", txt)          # não removíveis
        K.restaurar_padrao()
        self.assertFalse(K.personalizada())

    def test_instrucao_lida_em_segundo_plano(self):
        import threading
        import conhecimento_ia as K
        K.salvar_base("Base em thread " * 30)
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("txt", K.instrucoes()))
        t.start()
        t.join()
        self.assertIn("Base em thread", out["txt"])

    def test_migracao_v6_e_padroes(self):
        con = self.db.conexao()
        self.assertGreaterEqual(con.execute("PRAGMA user_version").fetchone()[0], 6)
        cols = {r[1] for r in con.execute("PRAGMA table_info(licitacoes)")}
        self.assertTrue({"prazo_recebimento_dias", "penalidades", "equipe_presencial"} <= cols)
        cols = {r[1] for r in con.execute("PRAGMA table_info(cotacoes)")}
        self.assertTrue({"validade_proposta", "frete_incluso", "conformidade"} <= cols)
        cols = {r[1] for r in con.execute("PRAGMA table_info(empresa)")}
        self.assertTrue({"regime_tributario", "capital_giro_disponivel"} <= cols)
        self.assertEqual(self.db.obter_config("lance_margem_ideal"), "30")
        self.assertEqual(self.db.obter_config("lance_margem_competitivo"), "20")
        self.assertEqual(self.db.obter_config("margem_minima_referencia"), "10")
        # percentuais ilustrativos (13 %) NÃO viram padrão
        self.assertEqual(self.db.obter_config("margem_padrao"), "")
        self.assertEqual(self.db.obter_config("impostos_padrao"), "")

    def test_esquema_tem_16_secoes_e_pareceres(self):
        import agente_ia
        req = agente_ia.ESQUEMA["required"]
        for k in ("resumo_executivo", "analise_fornecedores", "analise_tributaria", "capital_giro", "dados_pendentes",
                  "reducao_custos", "parecer_final", "estrategia_lances"):
            self.assertIn(k, req)
        self.assertEqual(agente_ia.ESQUEMA["properties"]["parecer_final"]["enum"], list(V.PARECERES))


@unittest.skipUnless(TEM_TK, "tkinter indisponível neste ambiente")
class TestRelatorio(ComBanco):
    def test_relatorio_16_secoes_e_divergencia(self):
        import analise_ia
        import analise_complementar
        lic = self.db.conexao().execute("SELECT id FROM licitacoes").fetchone()
        lic_obj, itens, a = analise_ia.executar_analise(lic[0])
        secoes = analise_ia.gerar_relatorio(lic_obj, a)
        self.assertEqual(len(secoes), 16)
        self.assertTrue(secoes[0][0].startswith("1. Resumo executivo"))
        self.assertTrue(secoes[15][0].startswith("16. Parecer final"))
        self.assertIn(a.consolidado.classificacao, V.PARECERES)
        self.assertIsNotNone(a.capital)
        self.assertTrue(a.complemento["dados_pendentes"])
        ia = {"dados": {"parecer_final": "RECOMENDADO"}, "avisos": [], "modelo": "x"}
        if a.consolidado.classificacao != "RECOMENDADO":
            self.assertTrue(analise_complementar.verificar_divergencia(a, ia))
            texto = analise_ia.relatorio_em_texto(analise_ia.gerar_relatorio(lic_obj, a, ia))
            self.assertIn("NÃO CONCLUSIVO", texto)

    def test_parecer_rebaixado_sem_validacao_tributaria(self):
        import analise_complementar as AC
        a = V.analisar([item()], prem())
        self.assertEqual(a.consolidado.classificacao, V.RECOMENDADO)
        motivos = AC._ajustar_parecer(a, {"validado": False})
        self.assertTrue(motivos)
        self.assertEqual(a.consolidado.classificacao, V.RECOMENDADO_RESSALVAS)


if __name__ == "__main__":
    unittest.main()

