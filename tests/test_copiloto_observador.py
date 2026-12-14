"""Copiloto interativo: registro local da navegação, padrões (procurando / voltas), boas-vindas, novidades e
pergunta sobre apoio ao projeto. Sem tkinter, sem banco, sem rede."""

import json
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import copiloto_observador as CO  # noqa: E402


class Relogio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TestObservador(unittest.TestCase):
    def novo(self, estado=None, hoje=date(2026, 12, 13)):
        self.salvo = {"v": json.dumps(estado) if estado else ""}
        self.rel = Relogio()
        self.dia = [hoje]
        return CO.Observador(lambda: self.salvo["v"], lambda v: self.salvo.__setitem__("v", v),
                             relogio=self.rel, hoje=lambda: self.dia[0], agora_txt=lambda: "13/12 10:00")

    def test_boas_vindas_na_primeira_abertura_e_so_uma_vez(self):
        o = self.novo()
        o.iniciar_sessao()
        p = o.proxima_pergunta()
        self.assertEqual(p.tipo, "boas_vindas")
        o.responder(p, "ok")
        o2 = CO.Observador(lambda: self.salvo["v"], lambda v: None, relogio=self.rel, hoje=lambda: self.dia[0])
        o2.iniciar_sessao()
        self.assertNotEqual(getattr(o2.proxima_pergunta(), "tipo", None), "boas_vindas")

    def test_registro_local_conta_telas_e_guarda_recentes(self):
        o = self.novo({"boas_vindas": True})
        for m in ("dashboard", "radar", "radar", "cotacoes"):
            o.registrar(m)
        dados = json.loads(self.salvo["v"])
        self.assertEqual(dados["telas"], {"dashboard": 1, "radar": 1, "cotacoes": 1})   # repetida seguida não conta
        self.assertEqual(o.recentes(2), ["13/12 10:00 Radar Licitei", "13/12 10:00 Mapa de cotação"])
        o.apagar()
        self.assertEqual(json.loads(self.salvo["v"])["telas"], {})

    def test_procurando_varias_telas_em_pouco_tempo(self):
        o = self.novo({"boas_vindas": True})
        for m in ("dashboard", "radar", "licitacoes", "fornecedores"):
            o.registrar(m); self.rel.t += 5
            self.assertIsNone(o.proxima_pergunta())
        o.registrar("relatorios")
        p = o.proxima_pergunta()
        self.assertEqual(p.tipo, "procurando")
        self.assertEqual(p.respostas[0][0], "ajuda")
        # no máximo uma pergunta a cada 8 minutos
        o.registrar("ia"); self.assertIsNone(o.proxima_pergunta())

    def test_voltas_a_mesma_tela(self):
        o = self.novo({"boas_vindas": True})
        for _ in range(3):
            o.registrar("ia"); self.rel.t += 40
            o.registrar("dashboard"); self.rel.t += 40
        o.registrar("ia")
        p = o.proxima_pergunta()
        self.assertEqual((p.tipo, p.tela), ("voltas", ("ia", "")))
        self.assertIn("Viabilidade", p.texto)

    def test_apoio_depois_de_dias_de_uso_e_respeita_resposta(self):
        hoje = date(2026, 12, 13)
        base = {"boas_vindas": True, "sessoes": 4, "inicio": (hoje - timedelta(days=10)).isoformat()}
        o = self.novo(base, hoje)
        o.iniciar_sessao()                         # 5ª abertura, 10 dias de uso
        p = o.proxima_pergunta()
        self.assertEqual(p.tipo, "apoio")
        self.assertEqual([r for r, _ in p.respostas], ["apoiar", "apoiou", "depois"])
        o.responder(p, "depois")
        o2 = self.novo(json.loads(self.salvo["v"]), hoje + timedelta(days=5))
        o2.iniciar_sessao()
        self.assertNotEqual(getattr(o2.proxima_pergunta(), "tipo", None), "apoio")   # "agora não": espera 30 dias
        o3 = self.novo(json.loads(self.salvo["v"]), hoje + timedelta(days=31))
        o3.iniciar_sessao()
        p3 = o3.proxima_pergunta()
        self.assertEqual(p3.tipo, "apoio")
        o3.responder(p3, "apoiou")
        o4 = self.novo(json.loads(self.salvo["v"]), hoje + timedelta(days=90))
        o4.iniciar_sessao()
        self.assertNotEqual(getattr(o4.proxima_pergunta(), "tipo", None), "apoio")   # já apoiou: nunca mais

    def test_novidade_para_funcao_nunca_aberta(self):
        o = self.novo({"boas_vindas": True, "sessoes": 1, "telas": {"radar": 3}})
        o.iniciar_sessao()
        p = o.proxima_pergunta()
        self.assertEqual((p.tipo, p.alvo), ("novidade", "fornecedores"))
        o.responder(p, "depois")
        o.iniciar_sessao()
        self.assertFalse(any(x.tipo == "novidade" for x in o.pendentes))      # no máximo uma por dia

    def test_json_corrompido_nao_quebra(self):
        o = CO.Observador(lambda: "{isso não é json", lambda v: None)
        o.iniciar_sessao()
        o.registrar("dashboard")
        self.assertEqual(o.estado["sessoes"], 1)


if __name__ == "__main__":
    unittest.main()
