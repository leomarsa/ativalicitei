import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

from apoio_automacao import BaseBanco
import database
import estilo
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
        geral, ia, seguranca = abas.tabs()
        janela.v["empresa"].set("Empresa de teste")
        for aba in (ia, seguranca, geral):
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
                if aba != geral:
                    self.assertTrue(janela.winfo_exists())
                    self.assertEqual(database.obter_config("empresa"), "Empresa anterior")
                    self.assertEqual(janela.v["empresa"].get(), "Empresa de teste")
        self.assertEqual(database.obter_config("empresa"), "Empresa de teste")
