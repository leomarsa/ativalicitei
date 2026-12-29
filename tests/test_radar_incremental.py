"""Radar Licitei — busca derivada do cache, atualização incremental e estimativa da consulta nacional."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

import radar_api as R  # noqa: E402
from test_radar_cache import Base, reg, resultado  # noqa: E402


def agora_menos(**kw):
    return (datetime.now() - timedelta(**kw)).strftime("%Y-%m-%d %H:%M:%S")


class TestCobre(unittest.TestCase):
    def test_base_mais_ampla_cobre(self):
        br = R.Filtros()
        import radar_dados as D
        self.assertTrue(D.cobre(br, R.Filtros(uf="MT", palavra="led", modalidade=6)))

    def test_regras(self):
        import radar_dados as D
        base = R.Filtros(uf="MT")
        self.assertTrue(D.cobre(base, R.Filtros(uf="mt", codigo_ibge="5103403", valor_min=Decimal("10"))))
        self.assertFalse(D.cobre(base, R.Filtros(uf="RJ")))
        self.assertFalse(D.cobre(base, R.Filtros()))                       # base de um estado não cobre o Brasil
        self.assertFalse(D.cobre(base, R.Filtros(uf="MT", fonte="pncp")))  # fonte diferente
        self.assertFalse(D.cobre(base, R.Filtros(uf="MT", situacao="encerradas")))
        self.assertFalse(D.cobre(base, R.Filtros(uf="MT", publicacao_inicio=date(2026, 1, 1))))
        self.assertFalse(D.cobre(R.Filtros(modalidade=6), R.Filtros()))
        self.assertTrue(D.cobre(R.Filtros(modalidade=6), R.Filtros(modalidade="6")))
        # palavra: só o PNCP aceita base com palavras contidas (Compras.gov.br filtra a palavra na API)
        self.assertFalse(D.cobre(R.Filtros(palavra="led"), R.Filtros(palavra="led painel")))
        self.assertTrue(D.cobre(R.Filtros(palavra="led", fonte="pncp"), R.Filtros(palavra="Painel LED", fonte="pncp")))
        self.assertTrue(D.cobre(R.Filtros(palavra="LÉD"), R.Filtros(palavra="led")))
        self.assertFalse(D.cobre(R.Filtros(valor_max=Decimal("100")), R.Filtros()))
        self.assertTrue(D.cobre(R.Filtros(valor_min=Decimal("10")), R.Filtros(valor_min=Decimal("20"))))
        self.assertFalse(D.cobre(R.Filtros(valor_min=Decimal("10")), R.Filtros(valor_min=Decimal("5"))))


class TestDerivada(Base):
    def test_filtra_a_base_sem_consultar_apis(self):
        br = R.Filtros()
        regs = [reg(1, objeto="Painéis LED"), reg(2, objeto="Notebooks"), reg(3, uf="RJ", objeto="Painel LED")]
        self.gravar(br, regs)
        f = R.Filtros(uf="MT", palavra="led")
        self.assertIsNone(self.D.consulta_cache(f, 30))
        c = self.D.consulta_derivada(f, 30)
        self.assertIsNotNone(c)
        self.assertEqual([r["numero_controle"] for r in c["registros"]], [regs[0]["numero_controle"]])
        self.assertEqual(c["derivada_de"]["chave"], self.D.chave_filtros(br))
        # a filtragem vira cache exato, com a mesma validade da base
        c2 = self.D.consulta_cache(f, 30)
        self.assertEqual(len(c2["registros"]), 1)
        self.assertEqual(c2["concluida_em"], c["derivada_de"]["concluida_em"])

    def test_base_vencida_ou_incompleta_nao_serve(self):
        br = R.Filtros()
        cid = self.gravar(br, [reg(1)])
        con = self.D._con()
        with con:
            con.execute("UPDATE radar_consultas SET concluida_em = ? WHERE id = ?", (agora_menos(minutes=40), cid))
        self.assertIsNone(self.D.consulta_derivada(R.Filtros(uf="MT"), 30))
        self.gravar(br, [reg(2)], incompleta=True)
        self.assertIsNone(self.D.consulta_derivada(R.Filtros(uf="MT"), 30))

    def test_base_com_registro_limpo_nao_serve(self):
        self.gravar(R.Filtros(), [reg(1), reg(2)])
        con = self.D._con()
        with con:
            con.execute("DELETE FROM radar_licitacoes WHERE numero_controle = ?", (reg(2)["numero_controle"],))
        self.assertIsNone(self.D.consulta_derivada(R.Filtros(uf="MT"), 30))


class TestIncremental(Base):
    def test_planejar_desde(self):
        cfg, hoje, desde = R.Configuracao(), date(2026, 12, 29), date(2026, 12, 28)
        pncp, compras, _ = R.planejar(R.Filtros(), cfg, hoje, desde)
        self.assertTrue(pncp and all("/publicacao" in p[1] for p in pncp))     # /proposta não aceita data inicial
        self.assertEqual(len(pncp), len(R.MODALIDADES_PNCP))
        self.assertTrue(all(p[2]["dataInicial"] == "20261228" and p[2]["dataFinal"] == "20261229" for p in pncp))
        self.assertTrue(all(c[2]["dataPublicacaoPncpInicial"] == "2026-12-28" for c in compras))
        pncp, _, _ = R.planejar(R.Filtros(uf="MT", modalidade=6, fonte="pncp"), cfg, hoje, desde)
        self.assertEqual(len(pncp), 1)
        self.assertEqual((pncp[0][2]["uf"], pncp[0][2]["codigoModalidadeContratacao"]), ("MT", 6))
        # sem desde: continua a /proposta numa única paginação
        pncp, _, _ = R.planejar(R.Filtros(), cfg, hoje)
        self.assertEqual(len(pncp), 1)
        self.assertIn("/proposta", pncp[0][1])
        # encerradas: a data inicial não volta para antes do período escolhido
        pncp, _, _ = R.planejar(R.Filtros(situacao="encerradas", publicacao_inicio=date(2026, 12, 29)), cfg, hoje,
                                desde)
        self.assertTrue(all(p[2]["dataInicial"] == "20261229" for p in pncp))

    def test_base_e_juncao(self):
        f = R.Filtros(uf="MT")
        antigos = [reg(1), reg(2, objeto="Antigo")]
        self.gravar(f, antigos)
        base = self.D.base_incremental(f, 24)
        self.assertIsNotNone(base)
        self.assertIsNone(self.D.base_incremental(f, 0))                   # desligada
        self.assertEqual(self.D.desde_incremental(base), (datetime.now() - timedelta(days=1)).date())
        novo = reg(2, objeto="Alterado")
        res, n = self.D.juntar_incremental(base, resultado([novo, reg(3)]), f)
        self.assertEqual(n, 2)
        por_nc = {r["numero_controle"]: r for r in res.registros}
        self.assertEqual(len(por_nc), 3)
        self.assertEqual(por_nc[novo["numero_controle"]]["objeto"], "Alterado")   # a versão nova prevalece
        self.assertTrue(res.avisos[0].startswith(self.D.AVISO_INCREMENTAL))

    def test_base_antiga_nao_e_incremental(self):
        f = R.Filtros(uf="MT")
        cid = self.gravar(f, [reg(1)])
        con = self.D._con()
        with con:
            con.execute("UPDATE radar_consultas SET concluida_em = ? WHERE id = ?", (agora_menos(hours=25), cid))
        self.assertIsNone(self.D.base_incremental(f, 24))
        self.assertIsNotNone(self.D.base_incremental(f, 48))

    def test_config(self):
        self.assertEqual(self.D.config_cache().incremental_horas, 24)
        self.D.salvar("cache_incremental_horas", "0")
        self.assertEqual(self.D.config_cache().incremental_horas, 0)
        self.D.salvar("cache_incremental_horas", "abc")
        self.assertEqual(self.D.config_cache().incremental_horas, 24)


class TestEstimativa(Base):
    def test_usa_ultima_consulta_completa_parecida(self):
        self.assertIsNone(self.D.estimativa_consulta(R.Filtros()))
        self.D.salvar_resultados([reg(1), reg(2)])
        self.D.registrar_consulta(R.Filtros(), resultado([reg(1), reg(2)]), duracao_ms=480000)
        self.D.registrar_consulta(R.Filtros(uf="MT"), resultado([reg(1)]), duracao_ms=20000)
        inc = resultado([reg(1)])
        inc.avisos.append(self.D.AVISO_INCREMENTAL + " desde ontem.")
        self.D.registrar_consulta(R.Filtros(), inc, duracao_ms=30000)  # incremental não serve de estimativa
        est = self.D.estimativa_consulta(R.Filtros(palavra="led"))
        self.assertEqual((est["segundos"], est["total"]), (480, 2))
        self.assertEqual(self.D.estimativa_consulta(R.Filtros(uf="mt"))["segundos"], 20)
        self.assertIsNone(self.D.estimativa_consulta(R.Filtros(fonte="pncp")))

    def test_texto_do_aviso_nacional(self):
        try:
            import radar
        except ImportError:
            self.skipTest("sem tkinter")
        self.assertIn("Ainda não há uma consulta parecida", radar.texto_consulta_nacional(R.Filtros()))
        self.D.registrar_consulta(R.Filtros(), resultado([]), duracao_ms=480000)
        self.assertIn("cerca de 8 minutos", radar.texto_consulta_nacional(R.Filtros()))
        base = self.D.base_incremental(R.Filtros(), 24)
        self.assertIn("atualização incremental", radar.texto_consulta_nacional(R.Filtros(), base))
        self.assertEqual(radar.rotulo_incremental(0), "Desligada (sempre completa)")
        self.assertEqual(radar.duracao_aproximada(20), "menos de 1 minuto")


if __name__ == "__main__":
    unittest.main()
