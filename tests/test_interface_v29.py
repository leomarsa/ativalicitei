"""Interface v2.9 — aba "Monitoramento de itens" (cadastro em memória gravado só no Salvar), Testar busca,
pesquisa por itens na tela de busca, destaque dos itens nos detalhes e importação com pré-seleção, e produtos na
automação. Exige tkinter e display (xvfb-run); sem eles os testes são ignorados. Nenhum acesso à rede."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import time
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False
try:
    import requests  # noqa: F401
    TEM_REQUESTS = True
except ImportError:
    TEM_REQUESTS = False


@unittest.skipUnless(TEM_TK and TEM_REQUESTS, "tkinter/display ou requests indisponível")
class TestInterfaceItens(BaseBanco):
    def setUp(self):
        super().setUp()
        import estilo as E
        import radar_api as R
        import radar_dados as RD
        import radar_itens as RI
        self.E, self.R, self.RD, self.RI = E, R, RD, RI
        self._orig = (E.erro, E.info, E.confirmar, RI.pesquisar, R.municipios_ibge, R.estados_ibge)
        self.msgs = []
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1]))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1]))
        E.confirmar = lambda *a, **k: True
        R.municipios_ibge = lambda cliente, uf: [{"codigo": 5103403, "nome": "Cuiabá", "uf": uf}]
        R.estados_ibge = lambda cliente: [{"codigo": 51, "sigla": "MT", "nome": "Mato Grosso",
                                           "regiao": "Centro-Oeste"}]
        self.root = tk.Tk()
        self.root.geometry("1366x728")

    def tearDown(self):
        E, R, RI = self.E, self.R, self.RI
        E.erro, E.info, E.confirmar, RI.pesquisar, R.municipios_ibge, R.estados_ibge = self._orig
        self.root.destroy()
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            self.root.update()
            time.sleep(0.03)

    def _reg(self, n=1, objeto="Aquisição de equipamentos"):
        from test_radar import contratacao_pncp
        reg = self.R.normalizar_pncp(contratacao_pncp(n, objeto=objeto))
        self.RD.salvar_resultados([reg])
        return self.RD.obter_licitacao(reg["numero_controle"])

    def _resultado(self, reg, pid=None):
        RI = self.RI
        achado = {"numero_item": 2, "produto_id": pid, "produto": "Painel LED", "modo": "Item (descrição)",
                  "termo": "painel de led", "descricao": "Painel de LED P3", "quantidade": "2", "unidade": "UN",
                  "valor_unitario": "1500", "valor_total": "3000", "catalogo_codigo": ""}
        return RI.ResultadoItens([reg], {reg["numero_controle"]: [achado]}, candidatas=3, analisadas=3,
                                 itens_analisados=7, todas=[reg, self._reg(2, "Outro objeto")])

    def test_detalhes_compactos_notebook(self):
        import radar
        from responsive_layout import ResponsiveLayoutManager
        self.root.geometry("1176x650+0+0")
        self.E.aplicar_estilo(self.root)
        layout = ResponsiveLayoutManager(self.root, "Compacto")
        reg = self._reg(objeto="Aquisição de equipamentos para escolas. " * 15)
        nc = reg["numero_controle"]
        self.RD.salvar_itens(nc, [{"numero_item": n, "descricao": "Equipamento modelo"} for n in range(1, 21)])
        self.RD.detalhes_atualizados(nc)
        painel = radar.PainelRadar(self.root, None)
        painel.pack(fill="both", expand=True)
        painel.mostrar_detalhes(nc, aba="itens")
        self.girar()
        det = painel.detalhes
        self.assertGreaterEqual(sum(bool(det.tv_itens.bbox(i)) for i in det.tv_itens.get_children()), 8)
        self.assertLessEqual(det.bt_ia.winfo_rootx() + det.bt_ia.winfo_width(), self.root.winfo_rootx() + self.root.winfo_width())
        textos = []
        pilha = [det.visao]
        while pilha:
            w = pilha.pop()
            pilha.extend(w.winfo_children())
            try:
                textos.append(str(w.cget("text")))
            except tk.TclError:
                pass
        self.assertIn("equipamentos", " ".join(textos).lower())   # objeto em destaque na visão geral
        self.assertEqual(det.tv_itens["displaycolumns"][:3], ("item", "desc", "un"))

    def test_aba_cadastra_so_no_salvar_e_grava_estrategia(self):
        import radar
        RI = self.RI
        d = radar.DialogoConfigRadar(self.root)
        self.girar()
        aba = d.aba_itens
        aba.novo()
        aba.v_nome.set("Painel LED")
        aba.tx_inc.insert("1.0", "painel de led; videowall")
        aba.tx_exc.insert("1.0", "lâmpada")
        aba.novo()                                   # leva o 1º para a memória e abre outro
        aba.v_nome.set("Notebook")
        self.assertEqual(RI.produtos(), [])          # nada gravado antes do Salvar
        aba.v_ambos.set(False)
        aba.v_freq.set("90")
        aba.alternar_ativo()                         # Notebook inativo
        d.salvar()
        self.girar()
        nomes = {p["nome"]: p for p in RI.produtos()}
        self.assertEqual(set(nomes), {"Painel LED", "Notebook"})
        self.assertEqual(nomes["Painel LED"]["excluir"], "lâmpada")
        self.assertEqual(nomes["Notebook"]["ativo"], 0)
        self.assertEqual((RI.obter("itens_modo"), RI.obter("itens_frequencia_min")), ("itens", "90"))

    def test_validacao_impede_nome_repetido(self):
        import radar
        RI = self.RI
        RI.salvar_produto({"nome": "Painel LED", "incluir": "painel"})
        d = radar.DialogoConfigRadar(self.root)
        self.girar()
        d.aba_itens.novo()
        d.aba_itens.v_nome.set("painel led")
        d.salvar()
        self.assertTrue(any("repetido" in m for t, m in self.msgs if t == "erro"))
        self.assertEqual(len(RI.produtos()), 1)
        d.destroy()

    def test_testar_busca_mostra_itens_sem_gravar(self):
        import radar
        RI = self.RI
        reg = self._reg()
        chamadas = []

        def falso(filtros, produtos, modo, cancelar=None, progresso=None, **kw):
            chamadas.append((filtros, produtos, modo))
            progresso({"percentual": 50, "etapa": "Analisando itens (1 de 2)", "analisadas": 1, "registros": 4})
            return self._resultado(reg)
        RI.pesquisar = falso
        d = radar.DialogoConfigRadar(self.root)
        self.girar()
        d.aba_itens.novo()
        d.aba_itens.v_nome.set("Painel LED")
        d.aba_itens.testar()
        self.girar(15)
        filtros, produtos, modo = chamadas[0]
        self.assertIsNone(produtos[0]["id"])          # teste não grava correspondências
        self.assertEqual(filtros.palavra, "")
        dlg, pilha = [], [self.root]          # o diálogo pode estar numa janela própria ou integrado
        while pilha:
            w = pilha.pop()
            pilha.extend(w.winfo_children())
            if isinstance(w, radar.DialogoPesquisaItens):
                dlg.append(w)
        self.assertTrue(dlg)
        tv = dlg[0].tv
        self.assertEqual(len(tv.get_children()), 1)
        self.assertIn("Painel de LED P3", tv.item(tv.get_children()[0], "values")[3])
        self.assertEqual(int(dlg[0].barra["value"]), 100)

    def test_busca_por_itens_filtra_compativeis_e_detalhes_destacam(self):
        import radar
        RI = self.RI
        pid = RI.salvar_produto({"nome": "Painel LED", "incluir": "painel de led"})
        reg = self._reg()
        nc = reg["numero_controle"]
        self.RD.salvar_itens(nc, [{"numero_item": 1, "descricao": "Cadeira"},
                                  {"numero_item": 2, "descricao": "Painel de LED P3"}])
        import database
        con = database.conexao()
        with con:      # detalhes já consultados: a tela não chama o PNCP
            con.execute("UPDATE radar_licitacoes SET detalhes_em = datetime('now','localtime') WHERE numero_controle=?",
                        (nc,))
        RI.gravar_correspondencias(nc, [{"numero_item": 2, "produto_id": pid, "modo": "Item (descrição)",
                                         "termo": "painel de led"}], RI.produtos())
        RI.pesquisar = lambda filtros, produtos, modo, cancelar=None, progresso=None, **kw: self._resultado(reg, pid)

        class App:
            def licitacao_importada(self, lid):
                pass
        painel = radar.PainelRadar(self.root, App())
        painel.pack(fill="both", expand=True)
        self.girar()
        b = painel.busca
        b.v_pesq.set(dict(RI.MODOS)["itens"])
        b.buscar()
        self.girar(15)
        self.assertEqual(b.tv.get_children(), (nc,))                 # somente com itens compatíveis
        self.assertIn("(1)", b.bt_itens.cget("text"))                 # a grade não tem coluna de itens
        b.v_so_itens.set(False)
        b._aplicar_texto()
        self.assertEqual(len(b.tv.get_children()), 2)
        self.assertEqual(str(b.bt_itens["state"]), "normal")
        painel.mostrar_detalhes(nc, aba="itens")
        self.girar()
        det = painel.detalhes
        self.assertIn("compativel", det.tv_itens.item("2", "tags"))
        self.assertNotIn("compativel", det.tv_itens.item("1", "tags"))
        det.importar_itens(True)
        self.girar()
        self.assertEqual(painel.importacao.sel, {2})                 # pré-seleção; nada criado sem confirmar
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM licitacoes").fetchone()[0], 0)

    def test_cadastro_de_automacao_seleciona_produtos(self):
        import automacao_dados as A
        import automacoes
        RI = self.RI
        pid = RI.salvar_produto({"nome": "Painel LED", "incluir": "painel de led"})
        p = automacoes.PainelAutomacoes(self.root)
        p.pack(fill="both", expand=True)
        p.novo()
        c = p.cadastro
        self.girar()
        c.var_nome.set("Só itens")
        c.ch_uf.definir([("MT", "MT")])
        c.ms_prod.definir([pid])
        c.var_pesq.set(dict(RI.MODOS)["itens"])
        c.salvar()
        self.girar()
        m = [x for x in A.monitores() if x["nome"] == "Só itens"][0]
        self.assertEqual((m["produtos"], m["modo_pesquisa"], m["palavras"]), (str(pid), "itens", ""))
        p.abrir_cadastro(m["id"])
        self.girar()
        self.assertEqual(p.cadastro.ms_prod.valores(), [pid])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(TEM_TK and TEM_REQUESTS, "tkinter/display ou requests indisponível")
class TestCopiarParaCotacao(TestInterfaceItens):
    """Fluxo "Copiar para cotação" e lista de favoritas (pedido do Leomar em 11/12/2026)."""

    # reaproveita só o setUp/tearDown da classe acima (sem repetir os testes dela)
    test_aba_cadastra_so_no_salvar_e_grava_estrategia = None
    test_validacao_impede_nome_repetido = None
    test_testar_busca_mostra_itens_sem_gravar = None
    test_busca_por_itens_filtra_compativeis_e_detalhes_destacam = None
    test_cadastro_de_automacao_seleciona_produtos = None

    def _reg(self, n=1, objeto="Aquisição de equipamentos"):
        reg = super()._reg(n, objeto)
        import database
        con = database.conexao()
        with con:      # detalhes já consultados: nenhuma chamada ao PNCP
            con.execute("UPDATE radar_licitacoes SET detalhes_em = datetime('now','localtime') WHERE numero_controle=?",
                        (reg["numero_controle"],))
        return self.RD.obter_licitacao(reg["numero_controle"])

    def _painel(self):
        import radar
        criadas = []

        class App:
            def licitacao_importada(self, lid):
                criadas.append(lid)
        painel = radar.PainelRadar(self.root, App())
        painel.pack(fill="both", expand=True)
        self.girar()
        return painel, criadas

    def _tela(self, painel, nc):
        self.RD.salvar_itens(nc, [{"numero_item": n, "descricao": f"Lousa interativa {n}", "quantidade": "2",
                                   "valor_unitario": "100", "valor_total": "200", "unidade": "UN"}
                                  for n in (1, 2, 3)])
        painel.mostrar_importacao(nc)
        self.girar()
        return painel.importacao

    def test_clique_na_linha_marca_e_regra_e_perguntada(self):
        painel, criadas = self._painel()
        reg = self._reg()
        t = self._tela(painel, reg["numero_controle"])
        t.criar()                                               # nada marcado: orienta, não cria
        self.assertTrue(any("Nenhum item marcado" in m for _, m in self.msgs))
        self.assertEqual(criadas, [])
        t.tv.update()
        bbox = t.tv.bbox("2", "desc")
        ev = type("Ev", (), {"x": bbox[0] + 5, "y": bbox[1] + 5})()
        t._clique(ev)                                           # clique na descrição marca o item
        self.assertEqual(t.sel, {2})
        perguntas = []
        t.escolher_regra = lambda: perguntas.append(1) or "item"
        t.criar()
        self.assertEqual(perguntas, [1])                        # regra não identificada: perguntada, não bloqueia
        self.assertEqual(len(criadas), 1)
        import database
        n = database.conexao().execute("SELECT COUNT(*) FROM itens WHERE licitacao_id = ?", (criadas[0],)).fetchone()[0]
        self.assertEqual(n, 1)

    def test_cancelar_regra_nao_cria(self):
        painel, criadas = self._painel()
        t = self._tela(painel, self._reg()["numero_controle"])
        t.v_todos.set(True)
        t._todos()
        t.escolher_regra = lambda: None
        t.criar()
        self.assertEqual(criadas, [])

    def test_lista_e_filtro_de_favoritas(self):
        painel, _ = self._painel()
        a, b = self._reg(1), self._reg(2, "Outro objeto")
        self.RD.alternar_favorito(b["numero_controle"])
        busca = painel.busca
        busca.mostrar_favoritas()
        self.assertEqual(busca.tv.get_children(), (b["numero_controle"],))
        self.assertIn("(1)", busca.bt_favs.cget("text"))
        busca.registros = [a, b]
        busca.v_so_favs.set(True)
        busca._aplicar_texto()
        self.assertEqual(busca.tv.get_children(), (b["numero_controle"],))
        painel.mostrar_detalhes(a["numero_controle"])
        self.girar()
        painel.detalhes.alternar_favorito()
        self.assertIn(a["numero_controle"], self.RD.favoritos())
        self.assertIn("Favorita", painel.detalhes.bt_fav.cget("text"))
