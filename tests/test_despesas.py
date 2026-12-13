"""Testes da composição de custos por tipos de despesa (despesas_calc) e da integração com os cálculos."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calculos_viabilidade as V  # noqa: E402
from calculos import EntradaItem, calcular_item  # noqa: E402
from despesas_calc import (BaseItem, Lancamento, TipoDespesa, compor, ratear,  # noqa: E402
                           validar_lancamento)


def tipo(tid, desc="Frete", cat="operacional", mod="fixo", essencial=False, chave="", ativo=True):
    return TipoDespesa(id=tid, codigo=f"{tid:02d}", descricao=desc, categoria=cat, modalidade=mod,
                       essencial=essencial, chave=chave, ativo=ativo)


FRETE = tipo(1, "Frete e transporte", essencial=True, chave="frete")
IMPOSTOS = tipo(2, "Impostos", "tributaria", "pct_faturamento", chave="impostos")
ADM = tipo(3, "Despesas administrativas", "administrativa", chave="administrativas")
FIN = tipo(4, "Custos financeiros", "financeira", "provisao", chave="financeiros")
SEGURO = tipo(5, "Seguro-garantia", "financeira", chave="seguro_garantia")
COMISSAO = tipo(6, "Comissão comercial", "participacao", "pct_faturamento", chave="comissao")
TIPOS = [FRETE, IMPOSTOS, ADM, FIN, SEGURO, COMISSAO]

ITENS = [BaseItem(1, "01", "1", D("10"), D("1000.00"), D("2000.00"), D("10")),
         BaseItem(2, "02", "1", D("5"), D("3000.00"), D("5000.00"), D("10")),
         BaseItem(3, "03", "", D("1"), D("6000.00"), D("9000.00"), D("10"))]


def lanc(lid, t, escopo="item", item_id=1, **kw):
    kw.setdefault("modalidade", t.modalidade)
    return Lancamento(id=lid, tipo=t, escopo=escopo, item_id=item_id, **kw)


class TestModalidades(unittest.TestCase):
    def test_fixo_no_item(self):
        r = compor(ITENS, [lanc(1, FRETE, valor=D("150"))], TIPOS)
        self.assertEqual(r.itens[1].despesas_total, D("150.00"))
        self.assertEqual(r.itens[1].por_categoria["operacional"], D("150.00"))
        self.assertEqual(r.itens[2].despesas_total, D("0"))

    def test_unitario_vezes_quantidade(self):
        r = compor(ITENS, [lanc(1, FRETE, modalidade="unitario", valor=D("2.50"), escopo="licitacao")], TIPOS)
        self.assertEqual([r.itens[i].despesas_total for i in (1, 2, 3)], [D("25.00"), D("12.50"), D("2.50")])

    def test_percentual_sobre_aquisicao(self):
        r = compor(ITENS, [lanc(1, ADM, modalidade="pct_aquisicao", percentual=D("2"), escopo="licitacao")], TIPOS)
        self.assertEqual([r.itens[i].despesas_total for i in (1, 2, 3)], [D("20.00"), D("60.00"), D("120.00")])

    def test_percentual_sobre_faturamento_vai_para_o_denominador(self):
        r = compor(ITENS, [lanc(1, IMPOSTOS, percentual=D("3")), lanc(2, COMISSAO, percentual=D("2"))], TIPOS)
        c = r.itens[1]
        self.assertEqual(c.despesas_total, D("0"))
        self.assertEqual(c.pct_impostos, D("3"))
        self.assertEqual(c.pct_encargos, D("2"))

    def test_mensal_com_rateio_por_aquisicao(self):
        r = compor(ITENS, [lanc(1, ADM, escopo="licitacao", modalidade="mensal", valor=D("100"), meses=D("12"))], TIPOS)
        vals = [r.itens[i].despesas_total for i in (1, 2, 3)]
        self.assertEqual(sum(vals), D("1200.00"))            # contabilizada uma única vez
        self.assertEqual(vals, [D("120.00"), D("360.00"), D("720.00")])

    def test_provisao_financeira(self):
        r = compor(ITENS, [lanc(1, FIN, percentual=D("1.5"), meses=D("2"))], TIPOS)
        self.assertEqual(r.itens[1].despesas_total, D("30.00"))  # 1000 × 1,5 % × 2

    def test_provisao_sobre_referencia(self):
        r = compor(ITENS, [lanc(1, FIN, percentual=D("1"), meses=D("3"), base_calculo="referencia")], TIPOS)
        self.assertEqual(r.itens[1].despesas_total, D("60.00"))  # 2000 × 1 % × 3


class TestRateio(unittest.TestCase):
    def test_soma_exata(self):
        alvos = [BaseItem(i, str(i), quantidade=D("1"), aquisicao_total=D("1")) for i in (1, 2, 3)]
        partes, erro = ratear(D("100"), alvos, "aquisicao")
        self.assertIsNone(erro)
        self.assertEqual(sum(partes.values()), D("100.00"))
        self.assertEqual(partes[3], D("33.34"))

    def test_por_lote(self):
        r = compor(ITENS, [lanc(1, FRETE, escopo="lote", lote="1", valor=D("300"), rateio="quantidade")], TIPOS)
        self.assertEqual(r.itens[1].despesas_total, D("200.00"))
        self.assertEqual(r.itens[2].despesas_total, D("100.00"))
        self.assertEqual(r.itens[3].despesas_total, D("0"))

    def test_manual_precisa_somar_100(self):
        l = lanc(1, ADM, escopo="licitacao", valor=D("100"), rateio="manual", rateio_manual={1: D("50"), 2: D("30")})
        self.assertTrue(validar_lancamento(l))
        l.rateio_manual[3] = D("20")
        self.assertEqual(validar_lancamento(l), [])
        r = compor(ITENS, [l], TIPOS)
        self.assertEqual([r.itens[i].despesas_total for i in (1, 2, 3)], [D("50.00"), D("30.00"), D("20.00")])

    def test_rateio_sem_aquisicao_gera_pendencia(self):
        itens = ITENS[:2] + [BaseItem(3, "03", "", D("1"), None, D("9000"))]
        r = compor(itens, [lanc(1, ADM, escopo="licitacao", valor=D("100"))], TIPOS)
        self.assertTrue(r.erros)
        self.assertTrue(any("rateio" in p for p in r.itens[1].pendencias))
        self.assertEqual(r.itens[1].despesas_total, D("0"))


class TestSituacoes(unittest.TestCase):
    def test_tres_estados_distintos(self):
        r = compor(ITENS, [lanc(1, FRETE, item_id=1, situacao="zero"),
                           lanc(2, FRETE, item_id=2, situacao="nao_aplicavel"),
                           lanc(3, FRETE, item_id=3, situacao="pendente")], TIPOS)
        self.assertEqual(r.itens[1].pendencias, [])
        self.assertTrue(r.itens[1].informadas)
        self.assertEqual(r.itens[2].pendencias, [])
        self.assertTrue(any("não informado" in p for p in r.itens[3].pendencias))

    def test_essencial_ausente(self):
        r = compor(ITENS, [], TIPOS)
        self.assertEqual(r.itens[1].essenciais_ausentes, ["Frete e transporte"])
        self.assertTrue(r.itens[1].pendencias)

    def test_recuperavel_fora_do_custo(self):
        r = compor(ITENS, [lanc(1, SEGURO, valor=D("500"), recuperavel=True), lanc(2, SEGURO, valor=D("80"))], TIPOS)
        c = r.itens[1]
        self.assertEqual(c.recuperaveis, D("500.00"))
        self.assertEqual(c.despesas_total, D("80.00"))       # prêmio do seguro é custo efetivo

    def test_tipo_inativo_mantem_historico(self):
        velho = tipo(9, "Taxa antiga", ativo=False)
        r = compor(ITENS, [lanc(1, velho, valor=D("40"))], TIPOS + [velho])
        self.assertEqual(r.itens[1].despesas_total, D("40.00"))
        self.assertNotIn("Taxa antiga", r.itens[2].nao_lancados)


class TestDuplicidades(unittest.TestCase):
    def test_mesmo_tipo_em_dois_niveis(self):
        r = compor(ITENS, [lanc(1, FRETE, valor=D("10")), lanc(2, FRETE, escopo="licitacao", valor=D("90"))], TIPOS)
        self.assertTrue(any("duplicidade" in t for _, t in r.itens[1].avisos))
        self.assertFalse(any("duplicidade" in t for _, t in r.itens[3].avisos))

    def test_impostos_na_composicao_e_na_precificacao(self):
        r = compor(ITENS, [lanc(1, IMPOSTOS, percentual=D("5"))], TIPOS)
        self.assertTrue(any(n == "alto" and "Impostos" in t for n, t in r.itens[1].avisos))

    def test_comissao_nas_premissas_e_lancada(self):
        r = compor(ITENS, [lanc(1, COMISSAO, percentual=D("2"))], TIPOS, {"comissao_pct": D("3")})
        self.assertTrue(any("Comissão" in t for _, t in r.itens[1].avisos))

    def test_lancamento_repetido(self):
        r = compor(ITENS, [lanc(1, ADM, valor=D("10")), lanc(2, ADM, valor=D("10"))], TIPOS)
        self.assertTrue(any("repetido" in t for _, t in r.itens[1].avisos))


class TestIntegracao(unittest.TestCase):
    def test_encargos_no_preco_do_mapa(self):
        r = calcular_item(EntradaItem(quantidade=D("1"), teto_unitario=D("5000"), precos=[D("1000"), None, None],
                                      despesas={"composicao": D("200")}, encargos_pct=D("5"),
                                      impostos_pct=D("10"), margem_pct=D("20"), margem_minima_pct=D("10")))
        self.assertEqual(r.custo_total, D("1200.00"))
        self.assertEqual(r.sugerido_total, D("1846.15"))     # 1200 / (1 − 0,10 − 0,05 − 0,20)

    def test_cenarios_de_margem_com_composicao(self):
        comp = compor(ITENS[:1], [lanc(1, FRETE, valor=D("100")), lanc(2, COMISSAO, percentual=D("5"))], TIPOS).itens[1]
        e = V.ItemEntrada(id=1, numero="01", descricao="x", unidade="un", quantidade=D("10"), teto_unit=D("200"),
                          aquisicao_unit=D("100"), qtd_cotacoes=2, despesas={"composicao": comp.despesas_total},
                          impostos_pct=D("10"), margem_pct=D("20"), margem_minima_pct=D("10"),
                          **V._campos_composicao(comp))
        p = V.Premissas(contingencia_pct=D("0"), comissao_pct=None)
        u = V.calcular_item(e, p)
        self.assertEqual(u.custo_completo_total, D("1100.00"))
        m10 = u.margens[0]
        self.assertEqual(m10.preco_unit, D("146.67"))        # 1100 / (1 − 0,10 − 0,05 − 0,10) / 10, para cima
        self.assertTrue(m10.dentro_teto)
        self.assertEqual(u.despesas_categoria["operacional"], D("100.00"))
        self.assertEqual(u.capital_giro, D("1100.00"))

    def test_essencial_pendente_deixa_inconclusivo(self):
        comp = compor(ITENS[:1], [], TIPOS).itens[1]
        e = V.ItemEntrada(id=1, numero="01", descricao="x", unidade="un", quantidade=D("10"), teto_unit=D("200"),
                          aquisicao_unit=D("100"), qtd_cotacoes=2, despesas={}, impostos_pct=D("10"),
                          margem_pct=D("20"), margem_minima_pct=D("10"), **V._campos_composicao(comp))
        u = V.calcular_item(e, V.Premissas(contingencia_pct=D("0")))
        self.assertEqual(u.classificacao, V.INCONCLUSIVA)
        self.assertEqual(u.despesas_ausentes, ["Frete e transporte"])


class TestMigracao(unittest.TestCase):
    def test_custos_antigos_viram_lancamentos_sem_duplicar_tipos(self):
        import database
        pasta = tempfile.mkdtemp()
        caminho = os.path.join(pasta, "v2.db")
        con = sqlite3.connect(caminho)
        for n in (1, 2):
            con.executescript(database.MIGRACOES[n])
        con.execute("PRAGMA user_version = 2")
        con.execute("INSERT INTO licitacoes (numero) VALUES ('X')")
        con.execute("INSERT INTO itens (licitacao_id, numero_item, descricao, quantidade) VALUES (1, '01', 'a', '1')")
        con.execute("INSERT INTO custos (item_id, frete, instalacao, configuracao, materiais, garantia) "
                    "VALUES (1, '50', '0', '30', '12.5', NULL)")
        con.commit()
        con.close()
        antigo = database.BACKUP_DIR, database._conexao, database._caminho
        database.BACKUP_DIR, database._conexao = os.path.join(pasta, "bk"), None
        try:
            c = database.inicializar(caminho)
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], database.VERSAO_ATUAL)
            linhas = {(r[0], r[1], r[2]) for r in c.execute(
                "SELECT t.chave, d.situacao, d.valor FROM despesas d JOIN tipos_despesa t ON t.id = d.tipo_id")}
            self.assertEqual(linhas, {("frete", "informada", "50"), ("instalacao", "zero", "0"),
                                      ("instalacao", "informada", "30"), ("materiais", "informada", "12.5")})
            n = c.execute("SELECT COUNT(*) FROM tipos_despesa").fetchone()[0]
            self.assertEqual(n, 17)       # 15 iniciais + "Materiais" (havia dado antigo) + "Logística e deslocamento"
            database._semear_tipos_despesa(c)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM tipos_despesa").fetchone()[0], 17)
            c.close()
        finally:
            database.BACKUP_DIR, database._conexao, database._caminho = antigo


if __name__ == "__main__":
    unittest.main()

