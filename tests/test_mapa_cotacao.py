"""Mapa de cotação v3.0 (sem interface): itens idênticos, replicação, edição rápida, progresso, faixa de desconto,
validade, sugestão de fornecedores, preços de referência (Radar e Compras.gov.br com cliente falso) e pedido de
cotação. Nenhum acesso à rede e nenhuma mensagem real."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import sys
import unittest
from datetime import date
from decimal import Decimal as D

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import database  # noqa: E402
import mapa_cotacao as MC  # noqa: E402

LOUSA = "LOUSA INTERATIVA 86 POLEGADAS, TELA TOUCH 4K, SISTEMA ANDROID"


class Base(BaseBanco):
    def setUp(self):
        super().setUp()
        self.con = database.conexao()
        with self.con:
            self.lid = self.con.execute("INSERT INTO licitacoes (numero, orgao) VALUES ('PE 18/2026', 'Órgão')").lastrowid

    def item(self, numero, descricao=LOUSA, qtd="300", teto="31475.00", unidade="un", obs=""):
        with self.con:
            iid = self.con.execute(
                "INSERT INTO itens (licitacao_id, numero_item, descricao, unidade, quantidade, valor_max_unit, observacoes)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)", (self.lid, numero, descricao, unidade, qtd, teto, obs)).lastrowid
            self.con.execute("INSERT INTO custos (item_id) VALUES (?)", (iid,))
            self.con.execute("INSERT INTO precificacao (item_id, margem_pct) VALUES (?, '18')", (iid,))
        return iid

    def cots(self, iid):
        return {r["posicao"]: (r["nome"], r["preco_unit"]) for r in self.con.execute(
            "SELECT c.posicao, f.nome, c.preco_unit FROM cotacoes c LEFT JOIN fornecedores f ON f.id = c.fornecedor_id "
            "WHERE c.item_id = ?", (iid,))}

    def itens_dict(self):
        """Estrutura mínima usada pelas regras (sem importar a interface)."""
        lista = []
        for r in self.con.execute("SELECT * FROM itens WHERE licitacao_id = ? ORDER BY numero_item", (self.lid,)):
            it = dict(r)
            it["valor_max_unit"] = D(it["valor_max_unit"]) if it["valor_max_unit"] else None
            it["cotacoes"] = []
            for p in (1, 2, 3):
                c = self.con.execute("SELECT c.*, f.nome AS fornecedor_nome FROM cotacoes c LEFT JOIN fornecedores f "
                                     "ON f.id = c.fornecedor_id WHERE item_id = ? AND posicao = ?", (it["id"], p)).fetchone()
                c = dict(c) if c else {"posicao": p}
                c["preco_unit"] = D(c["preco_unit"]) if c.get("preco_unit") else None
                c["fornecedor_nome"] = c.get("fornecedor_nome") or ""
                lista_c = c
                it["cotacoes"].append(lista_c)
            lista.append(it)
        return lista


class TestMigracao(Base):
    def test_colunas_e_tabelas_v16(self):
        cols = {r[1] for r in self.con.execute("PRAGMA table_info(cotacoes)")}
        self.assertTrue({"data_cotacao", "validade_ate", "frete_valor"} <= cols)
        self.assertIn("codigo_catalogo", {r[1] for r in self.con.execute("PRAGMA table_info(itens)")})
        tabs = {r[0] for r in self.con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"referencias_preco", "pedidos_cotacao"} <= tabs)
        self.assertGreaterEqual(self.con.execute("PRAGMA user_version").fetchone()[0], 16)


class TestIdenticos(Base):
    def test_grupos_por_descricao_e_unidade(self):
        a, b = self.item("01"), self.item("02", descricao=LOUSA.lower() + "  ")
        c = self.item("03", unidade="kit")
        d = self.item("04", descricao="SUPORTE")
        g = MC.grupos_identicos(self.itens_dict())
        self.assertEqual(g[a]["ids"], [a, b])
        self.assertNotIn(c, g)
        self.assertNotIn(d, g)

    def test_replicar_copia_cotacoes_sem_mexer_em_custos(self):
        a, b, c = self.item("01"), self.item("02"), self.item("03")
        MC.salvar_cotacao_rapida(a, 1, fornecedor="Alfa", preco=D("27900"))
        MC.salvar_cotacao_rapida(a, 2, fornecedor="Beta", preco=D("29850"))
        with self.con:
            self.con.execute("UPDATE cotacoes SET validade_ate='2027-01-10', frete_valor='500' WHERE item_id=? AND posicao=1", (a,))
            self.con.execute("UPDATE itens SET fornecedor_selecionado = 2 WHERE id = ?", (a,))
        MC.salvar_cotacao_rapida(c, 3, fornecedor="Gama", preco=D("1"))
        self.assertEqual(MC.replicar_cotacoes(a, [b, c, a]), 2)
        for x in (b, c):
            self.assertEqual(self.cots(x), {1: ("Alfa", "27900"), 2: ("Beta", "29850")})
            r = self.con.execute("SELECT validade_ate, frete_valor FROM cotacoes WHERE item_id=? AND posicao=1", (x,)).fetchone()
            self.assertEqual(tuple(r), ("2027-01-10", "500"))
            self.assertEqual(self.con.execute("SELECT fornecedor_selecionado FROM itens WHERE id=?", (x,)).fetchone()[0], 2)
            self.assertEqual(self.con.execute("SELECT margem_pct FROM precificacao WHERE item_id=?", (x,)).fetchone()[0], "18")


class TestEdicaoRapida(Base):
    def test_preco_exige_fornecedor_e_nunca_vira_zero(self):
        a = self.item("01")
        with self.assertRaises(ValueError):
            MC.salvar_cotacao_rapida(a, 1, preco=D("10"))
        MC.salvar_cotacao_rapida(a, 1, fornecedor="Novo Fornecedor")
        self.assertIsNotNone(self.con.execute("SELECT id FROM fornecedores WHERE nome='Novo Fornecedor'").fetchone())
        MC.salvar_cotacao_rapida(a, 1, preco=D("10.50"))
        self.assertEqual(self.cots(a)[1], ("Novo Fornecedor", "10.50"))
        MC.salvar_cotacao_rapida(a, 1, preco=None)
        self.assertEqual(self.cots(a)[1], ("Novo Fornecedor", None))
        with self.assertRaises(ValueError):
            MC.salvar_cotacao_rapida(a, 1, preco=D("-1"))
        with self.assertRaises(ValueError):
            MC.salvar_cotacao_rapida(a, 4, fornecedor="X")

    def test_esvaziar_posicao_escolhida_volta_para_automatico(self):
        a = self.item("01")
        MC.salvar_cotacao_rapida(a, 2, fornecedor="Beta", preco=D("5"))
        with self.con:
            self.con.execute("UPDATE itens SET fornecedor_selecionado = 2 WHERE id = ?", (a,))
        MC.salvar_cotacao_rapida(a, 2, fornecedor="", preco=None)
        self.assertIsNone(self.con.execute("SELECT fornecedor_selecionado FROM itens WHERE id=?", (a,)).fetchone()[0])


class Res:
    def __init__(self, menor=None, compra=None, minimo_acima_teto=False):
        self.menor_preco, self.preco_compra_unit, self.minimo_acima_teto = menor, compra, minimo_acima_teto


class TestProgressoFaixa(Base):
    def test_progresso_e_vencidas(self):
        a, b, c = self.item("01"), self.item("02"), self.item("03")
        MC.salvar_cotacao_rapida(a, 1, fornecedor="Alfa", preco=D("1"))
        for p in (1, 2, 3):
            MC.salvar_cotacao_rapida(b, p, fornecedor=f"F{p}", preco=D("2"))
        with self.con:
            self.con.execute("UPDATE cotacoes SET validade_ate='2026-12-01' WHERE item_id=? AND posicao=2", (b,))
        itens = self.itens_dict()
        res = {it["id"]: Res(compra=D("1") if it["id"] != c else None) for it in itens}
        p = MC.progresso(itens, res, hoje=date(2026, 12, 11))
        self.assertEqual((p.total, p.cotados, p.sem, p.um, p.tres), (3, 2, 1, 1, 1))
        self.assertEqual(p.vencidas, ["02"])
        self.assertIn("2 de 3 itens cotados", p.texto)
        self.assertEqual(MC.progresso(itens, res, hoje=date(2026, 11, 30)).vencidas, [])

    def test_faixas(self):
        it = {"valor_max_unit": D("100")}
        self.assertEqual(MC.faixa(it, Res(menor=D("101")), D("10")), ("acima", D("-1.00")))
        self.assertEqual(MC.faixa(it, Res(menor=D("80"), minimo_acima_teto=True), D("10"))[0], "inviavel")
        self.assertEqual(MC.faixa(it, Res(menor=D("95")), D("10")), ("apertado", D("5.00")))
        self.assertEqual(MC.faixa(it, Res(menor=D("80")), D("10")), ("folga", D("20.00")))
        self.assertEqual(MC.faixa(it, Res(menor=D("95")), None)[0], "folga")
        self.assertEqual(MC.faixa(it, Res(), D("10")), (None, None))           # sem preço: sem cor, sem zero
        self.assertEqual(MC.faixa({"valor_max_unit": None}, Res(menor=D("5")), D("10")), (None, None))
        self.assertEqual(MC.faixa(it, Res(compra=D("70")), D("10")), ("folga", D("30.00")))   # aquisição manual

    def test_validade_somente_quando_informada(self):
        self.assertEqual(MC.validade_por_prazo("2026-12-01", "30 dias"), "2026-12-31")
        self.assertIsNone(MC.validade_por_prazo("2026-12-01", "conforme proposta"))
        self.assertIsNone(MC.validade_por_prazo("", "30 dias"))
        self.assertEqual(MC.data_iso("05/01/2027"), "2027-01-05")
        self.assertIsNone(MC.data_iso(""))
        with self.assertRaises(ValueError):
            MC.data_iso("31/02/2027")

    def test_codigo_catalogo(self):
        self.assertEqual(MC.codigo_catalogo({"codigo_catalogo": "", "observacoes": "Item oficial. Catálogo: 150550."}),
                         "150550")
        self.assertEqual(MC.codigo_catalogo({"codigo_catalogo": "777", "observacoes": "Catálogo: 1."}), "777")
        self.assertEqual(MC.codigo_catalogo({}), "")


class TestSugestoes(Base):
    def test_historico_de_itens_semelhantes(self):
        with self.con:
            outra = self.con.execute("INSERT INTO licitacoes (numero) VALUES ('PE 2/2026')").lastrowid
        antigo = self.item("01", descricao="LOUSAS INTERATIVAS 75 POLEGADAS")
        with self.con:
            self.con.execute("UPDATE itens SET licitacao_id = ? WHERE id = ?", (outra, antigo))
        cadeira = self.item("02", descricao="CADEIRA GIRATÓRIA")
        MC.salvar_cotacao_rapida(antigo, 1, fornecedor="Alfa Lousas", preco=D("20000"))
        MC.salvar_cotacao_rapida(cadeira, 1, fornecedor="Móveis Beta", preco=D("500"))
        atual = self.item("03", descricao="LOUSA INTERATIVA 86 POLEGADAS")
        s = MC.sugerir_fornecedores("LOUSA INTERATIVA 86 POLEGADAS", ignorar_item=atual)
        self.assertEqual([x["nome"] for x in s], ["Alfa Lousas"])
        self.assertEqual(s[0]["preco"], D("20000"))
        self.assertEqual(s[0]["licitacao"], "PE 2/2026")
        self.assertIn("Alfa Lousas", MC.texto_sugestoes(s))
        self.assertEqual(MC.sugerir_fornecedores(""), [])


class ClienteFalso:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = []

    def get_json(self, url, params=None, origem=""):
        self.chamadas.append((url, dict(params or {})))
        return self.respostas.pop(0) if self.respostas else None


class TestReferencias(Base):
    def _radar(self, nc, n, descricao, valor, sigiloso=0, catalogo=""):
        with self.con:
            self.con.execute("INSERT OR IGNORE INTO radar_licitacoes (numero_controle, orgao, uf, data_publicacao) "
                             "VALUES (?, 'Prefeitura X', 'MT', '2026-11-01')", (nc,))
            self.con.execute("INSERT INTO radar_itens (numero_controle, numero_item, descricao, quantidade, "
                             "valor_unitario, orcamento_sigiloso, catalogo_codigo) VALUES (?, ?, ?, '10', ?, ?, ?)",
                             (nc, n, descricao, valor, sigiloso, catalogo))

    def test_radar_ignora_propria_licitacao_sigiloso_e_zero(self):
        self._radar("A", 1, "LOUSA INTERATIVA 75 POLEGADAS TOUCH", "20000", catalogo="111")
        self._radar("A", 2, "LOUSA INTERATIVA 86 POLEGADAS", "30000", catalogo="111")
        self._radar("B", 1, "LOUSA INTERATIVA 86", "0")
        self._radar("C", 1, "LOUSA INTERATIVA DIGITAL", "99999", sigiloso=1)
        self._radar("PROPRIA", 1, "LOUSA INTERATIVA 86 POLEGADAS", "31475")
        self._radar("D", 1, "SUPORTE PARA LOUSA INTERATIVA", "900")
        r = MC.referencia_radar("LOUSA INTERATIVA 86 POLEGADAS", ignorar="PROPRIA")
        self.assertEqual(sorted(a["preco"] for a in r.amostras), [D("20000"), D("30000")])
        self.assertEqual((r.minimo, r.mediana, r.maximo), (D("20000"), D("25000.00"), D("30000")))
        self.assertEqual(r.codigos_sugeridos, [("111", 2)])
        self.assertEqual(MC.referencia_radar("PRODUTO INEXISTENTE XYZ").n, 0)

    def test_compras_material_e_depois_servico(self):
        vazio = {"resultado": [], "totalRegistros": 0, "paginasRestantes": 0}
        dados = {"resultado": [
            {"precoUnitario": 10.5, "dataResultado": "2026-11-20", "nomeOrgao": "Órgão A", "estado": "MT",
             "quantidade": 5, "nomeFornecedor": "F1", "descricaoItem": "X"},
            {"precoUnitario": 0, "dataResultado": "2026-11-21", "nomeOrgao": "Órgão B"},
            {"precoUnitario": 20, "dataCompra": "2026-10-01", "nomeOrgao": "Órgão C"}],
            "totalRegistros": 3, "paginasRestantes": 0}
        cli = ClienteFalso([vazio, dados])
        r = MC.consultar_compras(cli, "CAT 4066-05", uf="MT", meses=12, hoje=date(2026, 12, 11))
        self.assertEqual(r.codigo, "406605")
        self.assertEqual([a["preco"] for a in r.amostras], [D("10.5"), D("20")])   # preço zero ignorado
        self.assertEqual(r.mediana, D("15.25"))
        (u1, p1), (u2, p2) = cli.chamadas
        self.assertTrue(u1.endswith("1_consultarMaterial"))
        self.assertEqual((p1["tipo"], p1["codigo"], p1["estado"]), ("codigoItemCatalogo", "406605", "MT"))
        self.assertEqual(p1["dataCompraFim"], "2026-12-11")
        self.assertTrue(u2.endswith("3_consultarServico"))
        self.assertEqual(p2["codigoItemCatalogo"], "406605")
        self.assertEqual(MC.consultar_compras(ClienteFalso([]), "").aviso, "Informe o código CATMAT/CATSER do item.")

    def test_salvar_e_resumo(self):
        a = self.item("01")
        ref = MC.Referencia(fonte="radar", amostras=[{"preco": D("10"), "data": "2026-01-01"}],
                            minimo=D("10"), mediana=D("10"), maximo=D("10"))
        MC.salvar_referencia(a, ref)
        refs = MC.referencias(self.lid)
        self.assertEqual(refs[a]["radar"]["mediana"], D("10"))
        self.assertEqual(MC.texto_referencia(refs[a]), "10,00 est.")
        MC.salvar_referencia(a, MC.Referencia(fonte="compras", codigo="1", amostras=[{"preco": D("8")}], mediana=D("8")))
        self.assertEqual(MC.texto_referencia(MC.referencias(self.lid)[a]), "8,00")
        self.assertEqual(MC.texto_referencia(None), "—")


class TestPedido(Base):
    def test_arquivos_e_texto_sem_teto(self):
        a = self.item("01")
        itens = [{"id": a, "numero_item": "01", "descricao": LOUSA, "unidade": "un", "quantidade": D("300"),
                  "valor_max_unit": D("31475")}]
        lic = {"id": self.lid, "numero": "PE 18/2026"}
        texto = MC.texto_pedido(lic, itens, "2026-12-15", "Alfa")
        self.assertIn("Responder até 15/12/2026", texto)
        self.assertNotIn("31", texto.replace("300", "").replace("PE 18", ""))   # teto não vai ao fornecedor
        self.assertNotIn("valor_max_unit", json.dumps(MC.linhas_pedido(itens), default=str))
        x = MC.gerar_pedido_excel(lic, itens, "2026-12-15", "Alfa", os.path.join(self.dir, "p.xlsx"))
        self.assertTrue(os.path.getsize(x) > 0)
        try:
            import reportlab  # noqa: F401
            p = MC.gerar_pedido_pdf(lic, itens, "2026-12-15", "Alfa", os.path.join(self.dir, "p.pdf"))
            with open(p, "rb") as f:
                self.assertEqual(f.read(4), b"%PDF")
        except ImportError:
            pass
        url = MC.url_email("compras@alfa.com.br", "Pedido", "Olá\nItem 1")
        self.assertTrue(url.startswith("mailto:compras@alfa.com.br?subject=Pedido&body=Ol%C3%A1%0AItem%201"))
        pid = MC.registrar_pedido(self.lid, "Alfa", [a], "2026-12-01", "arquivo", [x])
        self.assertEqual(MC.resumo_pedidos(self.lid, hoje=date(2026, 12, 11)), {"aguardando": 1, "atrasados": 1})
        MC.marcar_pedido(pid, "respondido")
        self.assertEqual(MC.resumo_pedidos(self.lid), {"aguardando": 0, "atrasados": 0})
        with self.assertRaises(ValueError):
            MC.marcar_pedido(pid, "qualquer")


if __name__ == "__main__":
    unittest.main()
