"""Interface v2.9 — aba "Monitoramento de itens" (cadastro em memória gravado só no Salvar), Testar busca,
pesquisa por itens na tela de busca, destaque dos itens nos detalhes e importação com pré-seleção, e produtos na
automação. Exige tkinter e display (xvfb-run); sem eles os testes são ignorados. Nenhum acesso à rede."""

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
        dlg = [w for w in d.winfo_children() if isinstance(w, radar.DialogoPesquisaItens)] or \
              [w for w in d.aba_itens.winfo_children() if isinstance(w, radar.DialogoPesquisaItens)]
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
        self.assertEqual(b.tv.set(nc, "itens"), "1 item")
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
