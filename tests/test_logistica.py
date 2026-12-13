"""Testes da logística: motor de custo (Decimal), serviços de CEP/rota (simulados) e integração com despesas."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import importlib.util
import os
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logistica_calc as LC  # noqa: E402
import rotas  # noqa: E402

TEM_TK = importlib.util.find_spec("tkinter") is not None
FIORINO = LC.Veiculo("Fiorino", D("10"), D("6.20"), D("0.15"), D("0.20"), None)


def entrada(**kw):
    base = dict(distancia_ida_km=D("120"), tempo_ida_min=D("90"), viagens=D("3"), veiculo=FIORINO)
    base.update(kw)
    return LC.EntradaTrajeto(**base)


class TestMotor(unittest.TestCase):
    def test_calculo_completo(self):
        r = LC.calcular(entrada(profissionais=D("2"), custo_hora=D("25"), dias_trabalho=D("1"),
                                alimentacao_dia=D("40"), pedagio_ida=D("12.50")))
        self.assertEqual(r.km_viagem, D("240"))
        self.assertEqual(r.km_total, D("720"))
        self.assertEqual(r.partes["combustivel"], D("148.80"))      # 240/10 × 6,20
        self.assertEqual(r.partes["desgaste"], D("36.00"))
        self.assertEqual(r.partes["depreciacao"], D("48.00"))
        self.assertEqual(r.partes["pedagios"], D("25.00"))          # ida e volta
        self.assertEqual(r.partes["equipe"], D("150.00"))           # 3 h × 2 × 25
        self.assertEqual(r.partes["alimentacao"], D("80.00"))
        self.assertEqual(r.custo_viagem, D("487.80"))
        self.assertEqual(r.total, D("1463.40"))
        self.assertTrue(r.completo)

    def test_sem_retorno(self):
        r = LC.calcular(entrada(retorno=False, pedagio_ida=D("10")))
        self.assertEqual(r.km_viagem, D("120"))
        self.assertEqual(r.partes["pedagios"], D("10.00"))

    def test_contrato_continuado(self):
        r = LC.calcular(entrada(recorrente=True, visitas_mes=D("2"), meses=D("12"), viagens=None))
        self.assertEqual(r.n_viagens, D("24"))
        self.assertEqual(r.total, LC.q2(r.custo_viagem * 24))

    def test_nao_inventa_distancia_nem_combustivel(self):
        r = LC.calcular(entrada(distancia_ida_km=None))
        self.assertIsNone(r.total)
        self.assertTrue(any("distância" in p for p in r.pendencias))
        r = LC.calcular(entrada(veiculo=LC.Veiculo("X", D("10"), None)))
        self.assertIsNone(r.total)
        self.assertTrue(any("preço do litro" in p for p in r.pendencias))
        r = LC.calcular(entrada(veiculo=None))
        self.assertIsNone(r.total)

    def test_quantidade_sem_valor_fica_pendente(self):
        r = LC.calcular(entrada(profissionais=D("2"), custo_hora=D("30"), diarias=D("2")))
        self.assertIsNone(r.total)
        self.assertTrue(any("diária" in p for p in r.pendencias))

    def test_negativos(self):
        self.assertTrue(LC.calcular(entrada(distancia_ida_km=D("-1"))).erros)

    def test_linha_reta_so_referencia(self):
        self.assertAlmostEqual(float(LC.linha_reta_km(-15.6, -56.1, -22.9, -43.2)), 1580, delta=15)

    def test_resumo(self):
        r1 = LC.calcular(entrada())
        r2 = LC.calcular(entrada(distancia_ida_km=None))
        s = LC.resumir([("entrega", "a", r1), ("instalacao", "b", r2)])
        self.assertEqual(s.total, r1.total)
        self.assertEqual(s.pendentes, 1)


class TestServicos(unittest.TestCase):
    def setUp(self):
        self._http, self._obter = rotas._http, rotas.segredos.obter

    def tearDown(self):
        rotas._http, rotas.segredos.obter = self._http, self._obter

    def test_viacep(self):
        rotas._http = lambda url, *a, **k: {"cep": "78005-000", "logradouro": "Av. Getúlio Vargas",
                                            "bairro": "Centro", "localidade": "Cuiabá", "uf": "MT"}
        d = rotas.consultar_cep("78005000")
        self.assertEqual((d["municipio"], d["uf"]), ("Cuiabá", "MT"))
        rotas._http = lambda url, *a, **k: {"erro": True}
        with self.assertRaises(rotas.ErroRota):
            rotas.consultar_cep("00000000")
        with self.assertRaises(rotas.ErroRota):
            rotas.consultar_cep("123")

    def test_google_com_pedagio(self):
        enviado = {}

        def http(url, dados=None, cab=None, **k):
            enviado.update(url=url, dados=dados, cab=cab)
            return {"routes": [{"distanceMeters": 1924000, "duration": "100800s", "travelAdvisory": {
                "tollInfo": {"estimatedPrice": [{"currencyCode": "BRL", "units": "312", "nanos": 500000000}]}}}]}
        rotas._http = http
        rotas.segredos.obter = lambda n: "K"
        r = rotas.calcular_rota({"municipio": "Cuiabá", "uf": "MT"}, {"latitude": "-22.9", "longitude": "-43.2"},
                                "google")
        self.assertEqual(r.distancia_km, D("1924.0"))
        self.assertEqual(r.tempo_min, D("1680"))
        self.assertEqual(r.pedagio, D("312.50"))
        self.assertIn("TOLLS", enviado["dados"]["extraComputations"])
        self.assertIn("tollInfo", enviado["cab"]["X-Goog-FieldMask"])

    def test_ors_sem_pedagio(self):
        def http(url, dados=None, cab=None, **k):
            if "geocode" in url:
                return {"features": [{"geometry": {"coordinates": [-56.1, -15.6]}}]}
            return {"routes": [{"summary": {"distance": 1950000.0, "duration": 99000.0}}]}
        rotas._http = http
        rotas.segredos.obter = lambda n: "K"
        r = rotas.calcular_rota({"municipio": "Cuiabá", "uf": "MT"}, {"municipio": "Rio de Janeiro", "uf": "RJ"}, "ors")
        self.assertEqual(r.distancia_km, D("1950.0"))
        self.assertIsNone(r.pedagio)

    def test_manual_e_sem_chave(self):
        with self.assertRaises(rotas.ErroRota):
            rotas.calcular_rota({"municipio": "A"}, {"municipio": "B"}, "manual")
        rotas.segredos.obter = lambda n: None
        with self.assertRaises(rotas.ErroRota):
            rotas.calcular_rota({"municipio": "A"}, {"municipio": "B"}, "google")


@unittest.skipUnless(TEM_TK, "tkinter ausente (integração com o banco usa o módulo de telas)")
class TestIntegracaoDespesas(unittest.TestCase):
    def setUp(self):
        import database
        self.dir = tempfile.mkdtemp()
        self.database = database
        database.fechar()
        self._backup = database.BACKUP_DIR
        database.BACKUP_DIR = self.dir
        database.inicializar(os.path.join(self.dir, "t.db"), criar_modelo=True)

    def tearDown(self):
        self.database.fechar()
        self.database.BACKUP_DIR = self._backup
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_trajeto_vira_um_lancamento_rateado(self):
        import cotacoes
        import logistica as L
        con = self.database.conexao()
        lic = con.execute("SELECT id FROM licitacoes").fetchone()[0]
        vid = L.salvar_veiculo({"descricao": "Van", "consumo_km_l": D("8"), "preco_litro": D("6")})
        tid = L.salvar_trajeto(lic, {"finalidade": "entrega", "veiculo_id": vid, "distancia_ida_km": D("100"),
                                     "viagens": D("2"), "escopo": "licitacao", "rateio": "quantidade"})
        rows = con.execute("SELECT situacao, valor FROM despesas WHERE trajeto_id = ?", (tid,)).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(D(rows[0]["valor"]), D("300.00"))          # 200 km × 2 / 8 × 6
        itens = cotacoes.listar_itens(lic)
        self.assertEqual(sum(it["composicao"].despesas_total for it in itens), D("300.00"))  # sem duplicar
        L.salvar_veiculo({"descricao": "Van", "consumo_km_l": D("8"), "preco_litro": D("8")}, vid)
        self.assertEqual(D(con.execute("SELECT valor FROM despesas WHERE trajeto_id = ?", (tid,)).fetchone()[0]),
                         D("400.00"))
        L.salvar_trajeto(lic, {**L.obter_trajeto(tid), "distancia_ida_km": None}, tid)
        self.assertEqual(con.execute("SELECT situacao FROM despesas WHERE trajeto_id = ?", (tid,)).fetchone()[0],
                         "pendente")
        L.excluir_trajeto(tid)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM despesas").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()

