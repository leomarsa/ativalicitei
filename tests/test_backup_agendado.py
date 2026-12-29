"""Backup automático (backup_agendado.py): horário, atraso por computador desligado, espera após falha, retenção
que só apaga os automáticos mais antigos (nunca os manuais), trava compartilhada e aba de Configurações."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import backup_agendado as BA  # noqa: E402
import backup_manager as BM  # noqa: E402
import database  # noqa: E402


class BaseAgendado(BaseBanco):
    def setUp(self):
        super().setUp()
        self.pasta = tempfile.mkdtemp(dir=self.dir)

    def ligar(self, **k):
        cfg = BA.Config(ativo=True, frequencia=k.get("frequencia", "diario"), hora=k.get("hora", "12:00"),
                        destino=self.pasta, manter=k.get("manter", 7), arquivos=False)
        BA.salvar(cfg)
        return cfg


class TestAgendamento(BaseAgendado):
    def test_desligado_nunca_faz_backup(self):
        self.assertIsNone(BA.proximo())
        self.assertIsNone(BA.executar_agendado(datetime(2026, 12, 20, 13, 0)))
        self.assertEqual(os.listdir(self.pasta), [])

    def test_primeiro_backup_no_horario_e_depois_no_dia_seguinte(self):
        self.ligar(hora="12:00")
        self.assertFalse(BA.devido(agora=datetime(2026, 12, 20, 11, 59)))
        r = BA.executar_agendado(datetime(2026, 12, 20, 12, 1))
        self.assertEqual(r["operacao"], "automatico")
        self.assertTrue(os.path.isfile(r["caminho"]))
        self.assertEqual(os.path.dirname(r["caminho"]), self.pasta)
        self.assertEqual(r["credenciais"], 0)
        self.assertEqual(BA.proximo(agora=datetime(2026, 12, 20, 12, 2)), datetime(2026, 12, 21, 12, 0))
        self.assertIsNone(BA.executar_agendado(datetime(2026, 12, 20, 18, 0)))     # já feito hoje

    def test_computador_desligado_no_horario_faz_ao_voltar_sem_repetir_logo_depois(self):
        self.ligar(hora="12:00")
        database.salvar_config(BA.CHAVES["ultimo"], "2026-12-18 12:00:00")
        self.assertTrue(BA.devido(agora=datetime(2026, 12, 20, 9, 0)))            # perdeu o dia 19
        database.salvar_config(BA.CHAVES["ultimo"], "2026-12-20 09:00:00")
        self.assertFalse(BA.devido(agora=datetime(2026, 12, 20, 12, 30)))         # não repete 3 h depois
        self.assertEqual(BA.proximo(agora=datetime(2026, 12, 20, 12, 30)), datetime(2026, 12, 21, 12, 0))

    def test_semanal(self):
        self.ligar(frequencia="semanal", hora="08:00")
        database.salvar_config(BA.CHAVES["ultimo"], "2026-12-14 08:00:00")
        self.assertEqual(BA.proximo(), datetime(2026, 12, 21, 8, 0))

    def test_falha_espera_30_minutos(self):
        self.ligar()
        agora = datetime(2026, 12, 20, 12, 5)
        with mock.patch.object(BM, "exportar", side_effect=BM.ErroDestino("pendrive desconectado")):
            with self.assertRaises(BM.ErroDestino):
                BA.executar_agendado(agora)
        self.assertFalse(BA.devido(agora=agora + timedelta(minutes=10)))
        self.assertTrue(BA.devido(agora=agora + timedelta(minutes=31)))
        self.assertIn("falha", BA.resumo(agora=agora))

    def test_outro_backup_em_andamento_nao_e_falha(self):
        self.ligar()
        with mock.patch.object(BM, "exportar", side_effect=BM.EmAndamento("ocupado")):
            self.assertIsNone(BA.executar_agendado(datetime(2026, 12, 20, 12, 5)))
        self.assertEqual(database.obter_config(BA.CHAVES["falha_em"], ""), "")

    def test_validacao(self):
        self.assertTrue(BA.validar(BA.Config(hora="25:00")))
        self.assertTrue(BA.validar(BA.Config(frequencia="mensal")))
        self.assertTrue(BA.validar(BA.Config(manter=0)))
        self.assertEqual(BA.validar(BA.Config(hora="7:05")), [])


class TestRetencao(BaseAgendado):
    def test_apaga_so_os_automaticos_mais_antigos(self):
        self.ligar(manter=2)
        manual = BM.exportar(self.pasta, incluir_arquivos=False)                  # manual: nunca é apagado
        feitos = []
        for dia in (20, 21, 22):
            database.salvar_config(BA.CHAVES["ultimo"], "")
            with mock.patch.object(BM, "nome_arquivo",
                                   side_effect=lambda q=None, c=False, d=dia: f"{BM.PREFIXO}2026-12-{d}_120000.zip"):
                feitos.append(BA.executar_agendado(datetime(2026, 12, dia, 12, 1)))
        self.assertTrue(os.path.isfile(manual["caminho"]))
        self.assertFalse(os.path.exists(feitos[0]["caminho"]))
        self.assertTrue(os.path.isfile(feitos[1]["caminho"]))
        self.assertTrue(os.path.isfile(feitos[2]["caminho"]))
        self.assertEqual(feitos[2]["apagados"], [feitos[0]["caminho"]])

    def test_nao_apaga_fora_da_pasta_configurada(self):
        self.ligar(manter=1)
        outra = tempfile.mkdtemp(dir=self.dir)
        BM.registrar(operacao="automatico", arquivo="x", caminho=os.path.join(outra, f"{BM.PREFIXO}antigo.zip"),
                     resultado="concluido")
        with open(os.path.join(outra, f"{BM.PREFIXO}antigo.zip"), "wb") as f:
            f.write(b"x")
        BA.executar_agendado(datetime(2026, 12, 20, 12, 1))
        self.assertTrue(os.path.isfile(os.path.join(outra, f"{BM.PREFIXO}antigo.zip")))


class TestTela(BaseAgendado):
    def test_aba_salva_agendamento(self):
        import tkinter as tk
        try:
            raiz = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(raiz.destroy)
        import estilo
        estilo.aplicar_estilo(raiz)
        import backup_ui
        aba = backup_ui.AbaBackup(raiz)
        aba.v_auto.set(True)
        aba.v_auto_freq.set("Semanal")
        aba.v_auto_hora.set("7:30")
        aba.v_auto_destino.set(self.pasta)
        aba.v_auto_manter.set("4")
        self.assertTrue(aba.salvar_automatico())
        cfg = BA.config()
        self.assertEqual((cfg.ativo, cfg.frequencia, cfg.hora, cfg.destino, cfg.manter),
                         (True, "semanal", "07:30", self.pasta, 4))
        aba.v_auto_hora.set("99:00")
        with mock.patch("estilo.erro") as erro:
            self.assertFalse(aba.salvar_automatico())
        erro.assert_called_once()
        aba.v_auto_hora.set("07:30")
        aba.v_auto_destino.set(os.path.join(self.pasta, "nao_existe"))
        with mock.patch("estilo.erro") as erro:
            self.assertFalse(aba.salvar_automatico())               # pendrive desconectado: avisa
        erro.assert_called_once()


if __name__ == "__main__":
    unittest.main()
