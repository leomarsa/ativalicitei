import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from apoio_automacao import BaseBanco
import database
import estilo
import ia_provedores
import logistica
import rotas
from main import DialogoPercentuais


class TestConfiguracoes(BaseBanco):
    def test_salvar_disponivel_em_cada_aba_na_area_util_compacta(self):
        try:
            raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(raiz.destroy)
        estilo.aplicar_estilo(raiz)
        database.salvar_config("empresa", "Empresa anterior")
        with patch("responsive_layout.area_util", return_value=(0, 0, 854, 448)):
            janela = DialogoPercentuais(raiz)
        abas = next(w for w in janela.winfo_children() if isinstance(w, ttk.Notebook))
        geral, emitente, veiculos, ia, seguranca, backup = abas.tabs()
        cadastro = janela.form_emitente
        cadastro.v["razao_social"].set("Empresa de teste")
        cadastro.v["cnpj"].set("11.222.333/0001-81")
        janela.v["impostos_padrao"].set("8")
        frota = janela.form_veiculos
        frota.v["descricao"].set("Van de teste")
        frota.v["consumo_km_l"].set("9")
        for aba in (ia, seguranca, backup, veiculos, emitente, geral):
            with self.subTest(aba=abas.tab(aba, "text")):
                abas.select(aba)
                raiz.update()
                botao = janela.bt_salvar
                self.assertTrue(botao.winfo_viewable())
                self.assertLessEqual(
                    botao.winfo_rooty() + botao.winfo_height(),
                    janela.winfo_rooty() + janela.winfo_height(),
                )
                botao.invoke()
                if aba in (ia, seguranca, backup):
                    self.assertTrue(janela.winfo_exists())
                    self.assertEqual(database.obter_config("empresa"), "Empresa anterior")
                    self.assertEqual(cadastro.v["razao_social"].get(), "Empresa de teste")
                if aba == emitente:
                    self.assertTrue(janela.winfo_exists())
                    self.assertEqual(logistica.obter_empresa()["cnpj"], "11222333000181")
                if aba == veiculos:
                    self.assertTrue(janela.winfo_exists())
                    self.assertEqual([v["descricao"] for v in logistica.listar_veiculos()], ["Van de teste"])
        self.assertEqual(database.obter_config("empresa"), "Empresa de teste")
        self.assertEqual(database.obter_config("impostos_padrao"), "8")

    def test_cnpj_preenche_so_campos_comerciais(self):
        def resposta():
            return {"cnpj": "11222333000181", "razao_social": "Cadastro exemplo",
                    "cnae_fiscal": 6201501, "cep": "78000000", "ddd_telefone_1": "65990000000",
                    "qsa": [{"nome_socio": "Dado de terceiro"}]}
        with patch("requests.get") as get:
            get.return_value.status_code = 200
            get.return_value.json.side_effect = resposta
            dados = rotas.consultar_cnpj("11.222.333/0001-81")
        self.assertEqual(dados["cnae_fiscal"], "6201501")
        self.assertEqual(dados["cep"], "78000-000")
        self.assertNotIn("qsa", dados)
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertEqual(rotas.normalizar_cnpj("12.ABC.345/01DE-35"), "12ABC34501DE35")
        with self.assertRaises(ValueError):
            rotas.normalizar_cnpj("11.222.333/0001-80")

    def test_emitente_reduzido_para_provedor_externo_sem_autorizacao(self):
        p = ia_provedores.Provedor(1, "Externo", "ollama", "http://192.0.2.1:11434", "teste")
        local = ia_provedores.Provedor(2, "Local", "ollama", "http://127.0.0.1:11434", "teste")
        cadastro = {"municipio": "Cuiabá", "uf": "MT", "cnpj": "11222333000181", "email": "teste@example.com"}
        self.assertEqual(ia_provedores._payload_emitente({}, p, cadastro)["emitente_DADOS"],
                         {"municipio": "Cuiabá", "uf": "MT"})
        with patch("urllib.request.getproxies", return_value={}):
            self.assertEqual(ia_provedores._payload_emitente({}, local, cadastro)["emitente_DADOS"], cadastro)
        database.salvar_config(logistica.AUTORIZACAO_EMITENTE_IA, "1")
        ia_provedores.autorizar_nuvem(True)
        self.assertEqual(ia_provedores._payload_emitente({}, p, cadastro)["emitente_DADOS"], cadastro)


class TestVeiculosEmConfiguracoes(BaseBanco):
    def test_menu_veiculos_abre_a_aba_de_configuracoes_e_logistica_usa_o_mesmo_cadastro(self):
        try:
            raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(raiz.destroy)
        estilo.aplicar_estilo(raiz)
        janela = DialogoPercentuais(raiz, aba="veiculos")
        abas = next(w for w in janela.winfo_children() if isinstance(w, ttk.Notebook))
        self.assertEqual(abas.tab(abas.select(), "text"), "Veículos")
        avulsa = logistica.JanelaVeiculos(raiz)
        self.addCleanup(lambda: avulsa.winfo_exists() and avulsa.destroy())
        self.assertIsInstance(avulsa.form, logistica.FormVeiculos)
        avulsa.form.v["descricao"].set("Utilitário")
        self.assertTrue(avulsa.form.salvar())
        janela.form_veiculos.recarregar()
        self.assertEqual(len(janela.form_veiculos.tv.get_children()), 1)
        janela.form_veiculos.limpar()
        with patch("estilo.erro") as erro:
            self.assertFalse(janela.form_veiculos.salvar())  # sem descrição: não grava
        erro.assert_called_once()
