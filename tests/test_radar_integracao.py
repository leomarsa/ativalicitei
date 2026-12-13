"""Radar Licitei — testes de integração com DADOS REAIS das APIs oficiais (IBGE, PNCP e Compras.gov.br).

Precisam de internet e são lentos (as APIs públicas podem levar dezenas de segundos). Por isso só rodam quando
a variável de ambiente RADAR_INTEGRACAO=1 está definida:

    set RADAR_INTEGRACAO=1            (Windows)
    python -m unittest tests.test_radar_integracao -v
"""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import radar_api as R  # noqa: E402

ATIVO = os.environ.get("RADAR_INTEGRACAO") == "1"
CUIABA = "5103403"


@unittest.skipUnless(ATIVO, "defina RADAR_INTEGRACAO=1 para consultar as APIs reais")
class TestIntegracaoReal(unittest.TestCase):
    cache = {}

    def cli(self):
        return R.ClienteHTTP(timeout=60)

    def _cuiaba(self):
        if "cuiaba" not in self.cache:
            self.cache["cuiaba"] = R.buscar(R.Filtros(uf="MT", codigo_ibge=CUIABA, fonte="pncp"), self.cli())
        return self.cache["cuiaba"]

    def test_01_ibge_estados_e_municipios(self):
        est = R.estados_ibge(self.cli())
        self.assertEqual(len(est), 27)
        self.assertIn(("MT", 51), {(e["sigla"], e["codigo"]) for e in est})
        mun = R.municipios_ibge(self.cli(), "MT")
        self.assertGreaterEqual(len(mun), 141)
        self.assertIn(int(CUIABA), {m["codigo"] for m in mun})

    def test_02_municipio_paginacao_completa(self):
        res = self._cuiaba()
        self.assertFalse(res.cancelada)
        self.assertTrue(res.registros, "nenhuma contratação aberta em Cuiabá — verifique as APIs")
        self.assertTrue(all(r["codigo_ibge"] == CUIABA for r in res.registros))
        self.assertTrue(all(R.classificar_situacao(r) == R.ABERTA for r in res.registros))
        ncs = [r["numero_controle"] for r in res.registros]
        self.assertEqual(len(ncs), len(set(ncs)))  # sem duplicidade

    def test_03_todas_modalidades_equivale_a_soma_por_modalidade(self):
        """/proposta sem modalidade (uma paginação) = união das consultas modalidade a modalidade."""
        todas = {r["numero_controle"] for r in self._cuiaba().registros}
        uniao = set()
        for cod in sorted(R.MODALIDADES_PNCP):
            res = R.buscar(R.Filtros(uf="MT", codigo_ibge=CUIABA, fonte="pncp", modalidade=cod), self.cli())
            self.assertFalse(res.incompleta, res.avisos)
            uniao |= {r["numero_controle"] for r in res.registros}
        # tolera contratações que encerraram/abriram entre as duas consultas
        self.assertLessEqual(len(todas ^ uniao), max(2, len(todas) // 20), todas ^ uniao)

    def test_04_estado_compras_gov(self):
        hoje = date.today()
        res = R.buscar(R.Filtros(uf="MT", situacao="todas", fonte="compras", publicacao_inicio=hoje - timedelta(days=15),
                                 publicacao_fim=hoje), self.cli())
        self.assertTrue(res.registros)
        self.assertTrue(all(r["uf"] == "MT" and r["id_compras"] for r in res.registros))
        self.assertTrue(all(r["modalidade_id"] in R.MODALIDADES_PNCP for r in res.registros if r["modalidade_id"]))

    def test_05_ambas_as_fontes_mescla_pelo_numero_de_controle(self):
        res = R.buscar(R.Filtros(uf="MT", codigo_ibge=CUIABA), self.cli())
        fontes = {r["fonte"] for r in res.registros}
        self.assertIn("PNCP + Compras.gov.br", fontes, fontes)
        ncs = [r["numero_controle"] for r in res.registros]
        self.assertEqual(len(ncs), len(set(ncs)))

    def test_06_nacional_primeira_pagina_e_limite(self):
        c = self.cli()
        regs, rel = R.paginar(c, f"{R.PNCP_CONSULTA}/v1/contratacoes/proposta",
                              {"dataFinal": (date.today() + timedelta(days=90)).strftime("%Y%m%d")},
                              R.ler_pagina_pncp, 50, "nacional", limite_paginas=1)
        self.assertEqual(len(regs), 50)
        self.assertTrue(rel.incompleta)  # limite atingido é informado, nunca silencioso
        self.assertGreater(rel.total_informado, 1000)
        self.assertGreater(len({r["unidadeOrgao"]["ufSigla"] for r in regs}), 1)

    def test_07_erro_422_real_nao_repetido(self):
        c = self.cli()
        with self.assertRaises(R.ErroAPI) as ctx:
            c.get_json(f"{R.PNCP_CONSULTA}/v1/contratacoes/proposta", {"dataFinal": "xx", "pagina": 1})
        self.assertIn(ctx.exception.status, (400, 422))
        self.assertEqual(c.requisicoes, 1)

    def test_08_204_real_pagina_inexistente(self):
        c = self.cli()
        dados = c.get_json(f"{R.PNCP_CONSULTA}/v1/contratacoes/proposta",
                           {"dataFinal": (date.today() + timedelta(days=90)).strftime("%Y%m%d"),
                            "codigoMunicipioIbge": CUIABA, "pagina": 999, "tamanhoPagina": 50})
        self.assertIsNone(dados)

    def test_09_itens_documentos_e_download(self):
        regs = [r for r in self._cuiaba().registros if r["modalidade_id"] in (6, 4, 8)]
        self.assertTrue(regs)
        c = self.cli()
        alvo = None
        for r in regs[:8]:
            docs = R.documentos(c, r)
            if docs:
                alvo, docs_alvo = r, docs
                break
        self.assertIsNotNone(alvo, "nenhuma contratação com documentos entre as primeiras")
        itens = R.itens(c, alvo)
        self.assertTrue(itens)
        self.assertEqual([i["numero_item"] for i in itens], sorted({i["numero_item"] for i in itens}))
        self.assertTrue(all(i["descricao"] for i in itens))
        pasta = tempfile.mkdtemp()
        try:
            info = R.baixar(c, docs_alvo[0], pasta, 200)
            self.assertTrue(os.path.getsize(info["arquivo_local"]) == info["tamanho"] > 0)
            self.assertIn(R.pasta_contratacao(pasta, alvo["numero_controle"]), info["arquivo_local"])
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def test_10_publicacao_todas_as_modalidades(self):
        ontem = date.today() - timedelta(days=1)
        res = R.buscar(R.Filtros(uf="MT", situacao="todas", fonte="pncp", publicacao_inicio=ontem,
                                 publicacao_fim=ontem), self.cli())
        self.assertFalse(res.cancelada)
        self.assertTrue(all(r["data_publicacao"][:10] == ontem.isoformat() for r in res.registros))


if __name__ == "__main__":
    unittest.main()

