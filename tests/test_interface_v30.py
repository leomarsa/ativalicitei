"""Interface v3.0 do Mapa de cotação: edição direta na tabela (Tab avança, preço exige fornecedor, replicação só
nos idênticos sincronizados), filtros, visões de colunas, painel com data/validade/frete e pedido de cotação com
WhatsApp restrito a números autorizados (apenas fila local; nada é enviado). Exige tkinter e display."""

import os
import sys
import time
import unittest
from decimal import Decimal as D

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

LOUSA = "LOUSA INTERATIVA 86 POLEGADAS"


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestMapaV30(BaseBanco):
    def setUp(self):
        super().setUp()
        import dashboard_api
        import estilo as E
        import webbrowser
        import cotacoes
        import database
        import licitacoes
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open, E.abrir_no_sistema)
        self.msgs = []
        self.resposta = True
        E.erro = lambda *a, **k: self.msgs.append(("erro", a[1] if len(a) > 1 else k))
        E.info = lambda *a, **k: self.msgs.append(("info", a[1] if len(a) > 1 else k))
        E.confirmar = lambda *a, **k: self.resposta

        def sem_rede(*a, **k):
            raise RuntimeError("rede bloqueada no teste")
        dashboard_api._get_json = sem_rede
        self.abertos = []
        webbrowser.open = lambda u, *a, **k: self.abertos.append(u)
        E.abrir_no_sistema = lambda *a, **k: None
        self._export = database.EXPORT_DIR
        database.EXPORT_DIR = self.dir
        self.lid = licitacoes.salvar({"numero": "PE 18/2026", "orgao": "Órgão", "status": "Em cotação"})
        self.ids = [cotacoes.salvar_item(self.lid, {"numero_item": f"0{n}", "descricao": LOUSA, "quantidade": D("300"),
                                                    "valor_max_unit": D("100")}) for n in (1, 2, 3)]
        self.sup = cotacoes.salvar_item(self.lid, {"numero_item": "04", "descricao": "SUPORTE", "quantidade": D("4"),
                                                   "valor_max_unit": D("10")})
        database.salvar_config("licitacao_ativa", self.lid)
        import main
        self.app = main.App()
        self.app.geometry("1366x728+0+0")
        self.app.deiconify()
        self.girar()

    def tearDown(self):
        import dashboard_api
        import webbrowser
        import database
        E = self.E
        E.erro, E.info, E.confirmar, dashboard_api._get_json, webbrowser.open, E.abrir_no_sistema = self._orig
        database.EXPORT_DIR = self._export
        try:
            self.app.destroy()
        except tk.TclError:
            pass
        super().tearDown()

    def girar(self, n=6):
        for _ in range(n):
            self.app.update()
            time.sleep(0.02)

    def cot(self, iid, pos):
        it = next(i for i in self.app.itens if i["id"] == iid)
        c = it["cotacoes"][pos - 1]
        return c["fornecedor_nome"], c["preco_unit"]

    def test_layout_mapa_abas_com_grids_visiveis(self):
        """v3.4+: Licitações › Itens da licitação › Item, cada página usando toda a altura."""
        app = self.app
        app.state("normal")
        app.geometry("1350x680+0+0")
        app.layout.escolher("Compacto")
        app.mostrar_lista_licitacoes()
        self.girar(12)
        self.assertEqual(app.pagina_mapa, "lista")
        self.assertTrue(app.pg_lista.tv.exists(str(self.lid)))
        app.pg_lista.tv.selection_set(str(self.lid))
        app.pg_lista.abrir()
        self.girar(12)
        self.assertEqual(app.pagina_mapa, "itens")
        self.assertGreater(app.tv.winfo_height(), 250)
        self.assertEqual(sum(bool(app.tv.bbox(i)) for i in app.tv.get_children()), 4)
        self.assertFalse(app.painel.winfo_ismapped())
        app.tv.selection_set(str(self.ids[0]))
        self.girar()
        app._abrir_edicao_mapa()
        self.girar()
        self.assertEqual(app.pagina_mapa, "item")
        self.assertEqual(app.painel.nb.select(), str(app.painel.q_cot))
        self.assertGreater(app.painel.q_cot.canvas.winfo_height(), 300)
        self.assertTrue(app.painel.bt_salvar.winfo_ismapped())
        app.painel.cot_vars[0]["fornecedor_nome"].set("Teste não salvo")
        for aba in (app.painel.q_cus, app.painel.q_pre, app.painel.q_lan, app.painel.q_detalhes, app.painel.q_cot):
            app.painel.nb.select(aba)
            self.girar()
        self.assertEqual(app.painel.cot_vars[0]["fornecedor_nome"].get(), "Teste não salvo")
        self.assertTrue(app.painel.alterado)
        self.assertEqual(app.painel.item["id"], self.ids[0])
        self.resposta = None
        import main
        orig = main.messagebox.askyesnocancel
        main.messagebox.askyesnocancel = lambda *a, **k: None   # cancelar: continua no item
        try:
            app._navegar_item(1)
            self.girar()
            self.assertEqual(app.painel.item["id"], self.ids[0])
            app.abrir_itens()
            self.assertEqual(app.pagina_mapa, "item")
            main.messagebox.askyesnocancel = lambda *a, **k: False  # descartar
            app._navegar_item(1)
            self.girar()
        finally:
            main.messagebox.askyesnocancel = orig
        self.assertEqual(app.painel.item["id"], self.ids[1])
        self.assertIn("Item 02", app.lb_item_titulo.cget("text"))
        self.assertIn("2 de 4", app.lb_item_sub.cget("text"))
        app._voltar_mapa()
        self.girar()
        self.assertEqual(app.pagina_mapa, "itens")
        self.assertTrue(app.bt_voltar_itens.winfo_ismapped())
        app.bt_voltar_itens.invoke()
        self.girar()
        self.assertEqual(app.pagina_mapa, "lista")

    def test_botao_voltar_itens_retorna_dashboard(self):
        app = self.app
        app.abrir_dashboard()
        self.girar()
        self.assertTrue(app.dashboard.winfo_ismapped())
        self.assertTrue(app.abrir_licitacao(self.lid))
        self.girar()
        self.assertEqual(app.pagina_mapa, "itens")
        self.assertTrue(app.bt_voltar_itens.winfo_ismapped())
        app.bt_voltar_itens.invoke()
        self.girar()
        self.assertTrue(app.dashboard.winfo_ismapped())
        self.assertFalse(app.area.winfo_ismapped())

    def test_edicao_na_tabela_com_tab_e_replicacao(self):
        app = self.app
        app.var_visao.set("Cotação")
        app._aplicar_visao()
        self.girar()
        a, b, c = self.ids
        self.assertTrue(app.editor.abrir(str(a), "c1"))
        self.girar()
        app.editor.var.set("50,00")
        app.editor._confirmar()                       # preço sem fornecedor: orienta a cadastrar a oferta
        self.girar()
        self.assertIn("Portfólio", self.msgs[-1][1])
        self.assertEqual(self.cot(a, 1), ("", None))
        app.editor.cancelar()                         # o preço não foi gravado; o fornecedor vem da oferta
        import mapa_cotacao as MC
        for i in (a, b, c):
            MC.salvar_cotacao_rapida(i, 1, fornecedor="Alfa")
        app.recarregar_itens()
        self.assertTrue(app.editor.abrir(str(a), "c1"))
        self.girar()
        app.editor.var.set("80,00")
        app.editor._confirmar()
        self.girar()
        for i in (a, b, c):                            # idênticos vazios recebem a mesma cotação
            self.assertEqual(self.cot(i, 1), ("Alfa", D("80.00")))
        self.assertEqual(self.cot(self.sup, 1), ("", None))
        # item 02 recebe preço diferente: os outros (que estavam iguais ao 02) acompanham...
        import mapa_cotacao as MC
        MC.salvar_cotacao_rapida(c, 1, preco=D("70"))   # ...mas o 03 já está diferente e não é sobrescrito
        app.recarregar_itens()
        app.editor.abrir(str(b), "c1")
        self.girar()
        app.editor.var.set("85")
        app.editor._confirmar()
        self.girar()
        self.assertEqual(self.cot(a, 1)[1], D("85"))
        self.assertEqual(self.cot(b, 1)[1], D("85"))
        self.assertEqual(self.cot(c, 1)[1], D("70"))
        # desmarcado: só o item editado
        app.var_replicar.set(False)
        app.editor.abrir(str(a), "c1")
        self.girar()
        app.editor.var.set("90")
        app.editor._confirmar()
        self.girar()
        self.assertEqual((self.cot(a, 1)[1], self.cot(b, 1)[1]), (D("90"), D("85")))

    def test_filtros_cores_progresso_e_visoes(self):
        app = self.app
        import mapa_cotacao as MC
        a, b, c = self.ids
        MC.salvar_cotacao_rapida(a, 1, fornecedor="Alfa", preco=D("95"))
        MC.salvar_cotacao_rapida(b, 1, fornecedor="Alfa", preco=D("120"))
        MC.salvar_cotacao_rapida(b, 2, fornecedor="Beta", preco=D("60"))
        app.recarregar_itens()
        self.assertIn("2 de 4 itens cotados", app.lb_prog.cget("text"))
        self.assertIn("f_apertado", app.tv.item(str(a), "tags"))      # desconto 5 % < 10 % de referência
        self.assertIn("f_folga", app.tv.item(str(b), "tags"))         # menor 60
        self.assertEqual(app.tv.set(str(b), "desconto"), "40,00%")
        self.assertEqual(app.tv.set(str(a), "grupo"), "G1")
        self.assertEqual(app.tv.set(str(self.sup), "grupo"), "")
        for filtro, esperado in (("Sem cotação", {c, self.sup}), ("Só 1 fornecedor", {a}),
                                 ("Itens idênticos", {a, b, c})):
            app.var_filtro.set(filtro)
            app.preencher_tabela()
            self.assertEqual({int(i) for i in app.tv.get_children()}, esperado, filtro)
        app.var_visao.set("Resultado")
        app._aplicar_visao(salvar=True)
        self.assertIn("custo", app.tv["displaycolumns"])
        self.assertNotIn("f1", app.tv["displaycolumns"])
        import database
        self.assertEqual(database.obter_config("mapa_visao"), "Resultado")

    def test_painel_grava_data_validade_e_frete(self):
        app = self.app
        a = self.ids[0]
        app.tv.selection_set(str(a))
        self.girar()
        p = app.painel
        v = p.cot_vars[0]
        v["fornecedor_nome"].set("Alfa")
        v["preco_unit"].set("90,00")
        v["data_cotacao"].set("01/12/2026")
        v["validade_proposta"].set("10 dias")
        v["frete_valor"].set("150,00")
        self.resposta = False        # não replicar nos idênticos
        self.assertTrue(p.salvar())
        self.girar()
        it = next(i for i in app.itens if i["id"] == a)
        c = it["cotacoes"][0]
        self.assertEqual((c["data_cotacao"], c["validade_ate"], c["frete_valor"]), ("2026-12-01", "2026-12-11", D("150.00")))
        self.assertEqual(p.cot_vars[0]["validade_ate"].get(), "11/12/2026")
        v["data_cotacao"].set("31/02/2026")
        self.assertFalse(p.salvar())
        self.assertIn("Data da cotação", self.msgs[-1][1])

    def test_pedido_cotacao_whatsapp_restrito(self):
        import json
        import mapa_cotacao_ui as MCU
        import licitacoes
        import database
        con = database.conexao()
        with con:
            con.execute("INSERT INTO fornecedores (nome, email, whatsapp) VALUES ('Alfa', 'a@alfa.com', '65999990002')")
        W = self.configurar_whatsapp(ativo=True, numeros=("5565999990001",))
        lic = dict(licitacoes.obter(self.lid))
        d = MCU.DialogoPedido(self.app, lic, self.app.itens)
        fid = con.execute("SELECT id FROM fornecedores WHERE nome='Alfa'").fetchone()[0]
        d.forn_marcados.add(fid)
        d.v_zap.set(True)
        d.gerar()                                           # número não autorizado: nada é gerado nem enfileirado
        self.assertIn("só envia para números autorizados", self.msgs[-1][1])
        self.assertEqual(con.execute("SELECT COUNT(*) FROM whatsapp_mensagens").fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM pedidos_cotacao").fetchone()[0], 0)
        W.salvar_autorizado("5565999990002", "Fornecedor Alfa", receber_alertas=False, usar_agente=False)
        d.v_email.set(True)
        self.resposta = False                               # recusa "abrir a pasta" ao final
        d.gerar()
        self.girar()
        msgs = con.execute("SELECT tipo, numero, status, origem FROM whatsapp_mensagens ORDER BY id").fetchall()
        self.assertEqual([m["tipo"] for m in msgs], [])     # confirmação de envio recusada: nada na fila
        self.resposta = True
        d = MCU.DialogoPedido(self.app, lic, self.app.itens)
        d.forn_marcados.add(fid)
        d.v_zap.set(True)
        d.v_email.set(True)
        d.gerar()
        self.girar()
        msgs = con.execute("SELECT tipo, numero, status, origem FROM whatsapp_mensagens ORDER BY id").fetchall()
        self.assertEqual([(m["tipo"], m["status"], m["origem"]) for m in msgs],
                         [("texto", "pendente", "pedido_cotacao"), ("documento", "pendente", "pedido_cotacao")])
        self.assertTrue(self.abertos and self.abertos[-1].startswith("mailto:a@alfa.com"))
        ped = con.execute("SELECT * FROM pedidos_cotacao").fetchall()
        self.assertEqual(len(ped), 1)
        self.assertIn("whatsapp", ped[0]["canal"])
        self.assertTrue(all(os.path.exists(x) for x in json.loads(ped[0]["arquivos"])))


if __name__ == "__main__":
    unittest.main()
