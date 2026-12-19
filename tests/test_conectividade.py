"""Central de Conectividade e Modo Offline. Nenhuma rede real: transporte e DNS são simulados.

Cenários: normal, offline, falha de DNS, falha de HTTPS, conexão lenta, API fora do ar, 401/403, 429, tempo
esgotado, queda no meio da consulta, recuperação, cache offline, preservação de dados, sem mensagens duplicadas,
interface responsiva e encerramento durante a verificação.
"""
import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import gc
import os
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco, SessaoFalsa, Resposta, URL, CHAVE  # noqa: E402

import conectividade as C  # noqa: E402
import conectividade_dados as CD  # noqa: E402

try:
    import tkinter as tk
    _r = tk.Tk()
    _r.destroy()
    TEM_TK = True
except Exception:  # noqa: BLE001
    TEM_TK = False


class Rede:
    """Transporte simulado: modo = normal | offline | dns | https | lento | timeout | tls."""

    def __init__(self, modo="normal", latencia=80):
        self.modo, self.latencia = modo, latencia
        self.chamadas = []
        self.status = {}          # trecho da URL -> status HTTP
        self.lock = threading.Lock()

    def resolver(self, host, timeout):
        return self.modo not in ("offline", "dns")

    def transporte(self, url, cab=None, timeout=None, metodo="HEAD"):
        with self.lock:
            self.chamadas.append((url, dict(cab or {})))
        if self.modo in ("offline", "dns"):
            raise C.FalhaRede("dns" if self.modo == "dns" else "conexao", "sem rede")
        if self.modo == "https":
            raise C.FalhaRede("conexao", "conexão recusada")
        if self.modo == "timeout":
            raise C.FalhaRede("timeout", "tempo esgotado")
        if self.modo == "tls":
            raise C.FalhaRede("tls", "certificado")
        for trecho, st in self.status.items():
            if trecho in url:
                if isinstance(st, Exception):
                    raise st
                return st, self.latencia
        return 204, (1500 if self.modo == "lento" else self.latencia)


class BaseConectividade(BaseBanco):
    def setUp(self):
        super().setUp()
        self.rede = Rede()
        self.m = C.Monitor(transporte=self.rede.transporte, resolver=self.rede.resolver, dormir=lambda s: None,
                           detectar_proxy=lambda url: False)
        C.redefinir(self.m)
        with C._circuitos_lock:
            C._circuitos.clear()

    def tearDown(self):
        C.redefinir(None)
        super().tearDown()


class TestDiagnostico(BaseConectividade):
    def test_normal(self):
        d = self.m.diagnosticar(forcar=True)
        self.assertEqual(d.estado, C.ONLINE)
        self.assertEqual(d.latencia_ms, 80)
        self.assertEqual(d.qualidade, "boa")
        self.assertEqual(len(d.destinos), 3)
        self.assertTrue(C.permite_rede())

    def test_offline_dns_https_timeout_tls(self):
        casos = {"offline": (C.OFFLINE, "dns"), "dns": (C.OFFLINE, "dns"), "https": (C.OFFLINE, "https"),
                 "timeout": (C.OFFLINE, "timeout"), "tls": (C.INDETERMINADO, "tls")}
        for modo, (estado, falha) in casos.items():
            self.rede.modo = modo
            d = self.m.diagnosticar(forcar=True)
            self.assertEqual((d.estado, d.tipo_falha), (estado, falha), modo)
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        self.assertFalse(C.permite_rede())
        with self.assertRaises(C.SemInternet):
            C.exigir_internet()

    def test_dns_falha_com_proxy_nao_e_conclusivo(self):
        """Com proxy corporativo o DNS local pode falhar e o HTTPS funcionar: o HTTPS decide."""
        self.m.detectar_proxy = lambda url: True
        self.rede.modo = "dns"
        self.assertEqual(self.m.diagnosticar(forcar=True).tipo_falha, "https")

    def test_lento_nao_e_offline(self):
        self.rede.modo = "lento"
        d = self.m.diagnosticar(forcar=True)
        self.assertEqual(d.estado, C.INSTAVEL)
        self.assertEqual(d.qualidade, "alta")
        self.assertTrue(C.permite_rede())

    def test_destinos_parciais_e_instavel(self):
        self.rede.status = {"google": C.FalhaRede("conexao"), "cloudflare": C.FalhaRede("conexao")}
        d = self.m.diagnosticar(forcar=True)
        self.assertEqual(d.estado, C.INSTAVEL)
        self.assertIn("1 de 3", d.mensagem)

    def test_retentativas_limitadas_com_espera_progressiva(self):
        esperas = []
        self.m._dormir = esperas.append
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        self.assertEqual(esperas, [1, 2])                         # tentativas = 2 (padrão)
        self.assertEqual(len(self.rede.chamadas), 9)              # 3 destinos × 3 rodadas

    def test_cache_de_30_segundos_e_forcar(self):
        self.m.diagnosticar(forcar=True)
        n = len(self.rede.chamadas)
        self.m.diagnosticar()
        self.assertEqual(len(self.rede.chamadas), n)              # dentro da validade: sem rede
        self.m.atual.verificado_ts -= 31
        self.m.diagnosticar()
        self.assertGreater(len(self.rede.chamadas), n)

    def test_um_diagnostico_por_vez(self):
        lento = threading.Event()
        original = self.rede.transporte

        def devagar(*a, **k):
            lento.wait(0.3)
            return original(*a, **k)
        self.m.transporte = devagar
        res = []
        ts = [threading.Thread(target=lambda: res.append(self.m.diagnosticar(forcar=True))) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(len(res), 4)
        self.assertEqual(len(self.rede.chamadas), 3)              # uma única rodada para todos

    def test_recuperacao_registra_eventos_sanitizados(self):
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        self.rede.modo = "normal"
        d = self.m.diagnosticar(forcar=True)
        self.assertEqual(d.estado, C.ONLINE)
        ev = CD.historico()
        self.assertEqual([e["estado"] for e in ev][:2], [C.ONLINE, C.OFFLINE])
        self.assertEqual(ev[0]["recuperacao"], 1)
        self.assertIn("restabelecida", ev[0]["mensagem"])

    def test_estado_compartilhado_entre_processos(self):
        CD.salvar_estado("internet", C.OFFLINE, None, "dns", "falha de DNS", time.time())
        con = __import__("database").conexao()
        with con:
            con.execute("UPDATE conectividade_estado SET processo='outro:1'")
        self.assertEqual(self.m.estado_rapido().estado, C.OFFLINE)
        self.assertEqual(self.m.estado_rapido().origem, "compartilhado")
        # um estado antigo (Worker parado há horas) não bloqueia nada
        with con:
            con.execute("UPDATE conectividade_estado SET verificado_ts=?", (time.time() - 4 * 3600,))
        self.assertTrue(C.permite_rede())

    def test_encerrar_durante_verificacao(self):
        parar = threading.Event()
        original = self.rede.transporte

        def transp(*a, **k):
            parar.set()                       # pede o encerramento no meio da rodada
            return original(*a, **k)
        self.m.transporte = transp
        d = self.m.diagnosticar(forcar=True, cancelar=parar)
        self.assertEqual(d.estado, C.INDETERMINADO)               # o diagnóstico anterior foi mantido
        self.assertLessEqual(len(self.rede.chamadas), 1)
        self.m.iniciar(atraso_s=10)
        t0 = time.monotonic()
        self.m.parar(1)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertFalse(self.m.ativo)


class TestServicos(BaseConectividade):
    def test_api_fora_do_ar_401_429_timeout(self):
        self.rede.status = {"pncp.gov.br": 503, "dadosabertos": 429, "ibge": C.FalhaRede("timeout"),
                            "open-meteo": 400}
        lista = {s.chave: s for s in C.verificar_servicos()}
        self.assertEqual(lista["pncp"].estado, C.INDISPONIVEL)
        self.assertEqual(lista["compras"].estado, C.LIMITE_REQUISICOES)
        self.assertEqual(lista["ibge"].estado, C.TIMEOUT)
        self.assertEqual(lista["clima"].estado, C.DISPONIVEL)    # 400 sem parâmetros prova que responde
        self.assertEqual(lista["evolution"].estado, C.NAO_CONFIGURADO)
        # nada disso é "sem internet"
        self.assertEqual(self.m.atual.estado, C.ONLINE)

    def test_ia_401_e_chave_fica_fora_da_url(self):
        import ia_provedores as IP
        import segredos
        p = next(x for x in IP.listar() if x.tipo == "gemini")
        p.ativo = True
        IP.salvar(p)
        segredos.salvar("gemini", "AIzaChaveFicticiaDeTeste0000000000")
        self.rede.status = {"generativelanguage": 403}
        lista = {s.chave: s for s in C.verificar_servicos()}
        s = lista[f"ia:{p.id}"]
        self.assertEqual(s.estado, C.ERRO_AUTENTICACAO)
        url, cab = next(c for c in self.rede.chamadas if "generativelanguage" in c[0])
        self.assertNotIn("AIza", url)
        self.assertEqual(cab.get("x-goog-api-key"), "AIzaChaveFicticiaDeTeste0000000000")
        self.assertTrue(url.endswith("/models"))                  # listagem gratuita, nunca geração
        bruto = str(CD.historico()) + str(CD.estados())
        self.assertNotIn("AIza", bruto)

    def test_offline_nao_testa_apis(self):
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        n = len(self.rede.chamadas)
        lista = C.verificar_servicos()
        self.assertEqual(len(self.rede.chamadas), n)
        self.assertTrue(all("sem acesso" in s.detalhe for s in lista))

    def test_circuito(self):
        relogio = [0.0]
        c = C.Circuito("x", falhas=2, pausa_s=60, relogio=lambda: relogio[0])
        c.falha()
        self.assertTrue(c.permitir())
        c.falha()
        self.assertFalse(c.permitir())
        relogio[0] = 61
        self.assertTrue(c.permitir())                             # uma prova
        self.assertFalse(c.permitir())
        c.sucesso()
        self.assertTrue(c.permitir())

    def test_classificacao(self):
        self.assertEqual(C.classificar_status(401), C.ERRO_AUTENTICACAO)
        self.assertEqual(C.classificar_status(403), C.ERRO_AUTENTICACAO)
        self.assertEqual(C.classificar_status(429), C.LIMITE_REQUISICOES)
        self.assertEqual(C.classificar_status(502), C.INDISPONIVEL)
        self.assertEqual(C.classificar_status(504), C.TIMEOUT)
        self.assertEqual(C.classificar_status(200), C.DISPONIVEL)


class TestDados(BaseConectividade):
    def test_config_validacao(self):
        self.assertEqual(CD.config().intervalo_s, 60)
        self.assertEqual(CD.config().timeout_conexao_s, 5)
        self.assertEqual(CD.config().cache_s, 30)
        self.assertTrue(CD.salvar_config({"intervalo_s": "5"}))
        self.assertTrue(CD.salvar_config({"latencia_boa_ms": "900", "latencia_atencao_ms": "800"}))
        self.assertTrue(CD.salvar_config({"destinos": "http://inseguro.com"}))
        self.assertTrue(CD.salvar_config({"destinos": "https://x.com/?token=1"}))
        self.assertEqual(CD.salvar_config({"intervalo_s": "120", "destinos": "https://a.com/\nhttps://b.com/"}), [])
        self.assertEqual(CD.config().intervalo_s, 120)
        self.assertEqual(CD.config().destinos, ["https://a.com/", "https://b.com/"])

    def test_sanitizar(self):
        t = CD.sanitizar("Falha em https://api.x.com/v1?key=AIzaSECRETO123456789 Authorization: Bearer sk-abc123456789 "
                         "apikey=evo-123456")
        for segredo in ("AIzaSECRETO", "sk-abc", "evo-123456", "key=AIza"):
            self.assertNotIn(segredo, t)

    def test_retencao(self):
        CD.registrar_evento("internet", C.OFFLINE, mensagem="antigo")
        con = __import__("database").conexao()
        with con:
            con.execute("UPDATE conectividade_eventos SET criado_em='2020-01-01 00:00:00'")
        CD.registrar_evento("internet", C.ONLINE, mensagem="novo")
        self.assertEqual(CD.limpar_antigos(30), 1)
        self.assertEqual([e["mensagem"] for e in CD.historico()], ["novo"])


class TestIntegracoes(BaseConectividade):
    def test_ia_offline_sem_alternar_provedor(self):
        import ia_provedores as IP
        provs = [p for p in IP.listar() if p.tipo in ("gemini", "groq")]
        for p in provs:
            p.ativo = True
            IP.salvar(p)
        chamados = []
        orig = IP.chamar
        IP.chamar = lambda p, *a, **k: chamados.append(p.nome) or ({}, {})
        try:
            self.rede.modo = "offline"
            self.m.diagnosticar(forcar=True)
            with self.assertRaises(IP.IAOffline) as ctx:
                IP.executar({"x": 1}, "i", {})
            self.assertEqual(chamados, [])                       # nenhuma chamada e nenhuma alternância
            self.assertIn("motor Python", str(ctx.exception))
            self.assertIsInstance(ctx.exception, IP.SemIADisponivel)
        finally:
            IP.chamar = orig

    def test_ia_queda_no_meio_nao_pausa_provedor(self):
        import ia_provedores as IP
        import segredos
        provs = [p for p in IP.listar() if p.tipo in ("gemini", "groq")]
        for p in provs:
            p.ativo = True
            p.max_tentativas = 1
            IP.salvar(p)
            segredos.salvar(p.tipo, "chave-ficticia-0000000000")
        IP.autorizar_nuvem(True)
        self.m.ligado = True
        chamados = []

        def chamar(p, *a, **k):
            chamados.append(p.nome)
            self.rede.modo = "offline"                           # a internet cai durante a análise
            raise IP.ErroProvedor("temporario", "sem conexão (rede)")
        orig = IP.chamar
        IP.chamar = chamar
        try:
            with self.assertRaises(IP.IAOffline):
                IP.executar({"x": 1}, "i", {})
            self.assertEqual(len(chamados), 1)                   # não alternou para o segundo provedor
            self.assertFalse(any(p.indisponivel_ate for p in IP.listar() if p.ativo))
        finally:
            IP.chamar = orig

    def test_whatsapp_offline_mantem_fila_sem_duplicar(self):
        import whatsapp_api as W
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.enfileirar_texto("5565999990001", "alerta")
        s = SessaoFalsa([("POST", "sendText", Resposta(201, {"key": {"id": "A"}}))])
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        r = WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertIn("sem acesso à internet", r["motivo"])
        self.assertEqual(s.chamadas, [])
        self.assertEqual(WD.historico("saida")[0]["status"], "pendente")
        self.rede.modo = "normal"                                 # reconexão
        self.m.diagnosticar(forcar=True)
        r = WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        r2 = WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual((r["enviadas"], r2["enviadas"], len(s.chamadas)), (1, 0, 1))

    def test_whatsapp_resultado_incerto_nao_reenvia(self):
        import requests
        import whatsapp_api as W
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        WD.enfileirar_texto("5565999990001", "alerta")
        s = SessaoFalsa([("POST", "sendText", requests.exceptions.ReadTimeout("lento"))])
        r = WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        m = WD.historico("saida")[0]
        self.assertEqual(m["status"], "falha")
        self.assertIn("incerto", m["erro"])
        WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        self.assertEqual(len(s.chamadas), 1)                       # revisão humana, nunca reenvio automático
        self.assertEqual(r["falhas"], 1)

    def test_whatsapp_queda_sem_internet_x_servidor_fora(self):
        import requests
        import whatsapp_api as W
        import whatsapp_dados as WD
        self.configurar_whatsapp()
        self.m.ligado = True
        WD.enfileirar_texto("5565999990001", "alerta")
        s = SessaoFalsa([("POST", "sendText", requests.exceptions.ConnectionError("caiu"))])
        self.rede.modo = "normal"                                 # internet ok: é o servidor Evolution
        WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        m = WD.historico("saida")[0]
        self.assertEqual((m["status"], m["tentativas"]), ("pendente", 1))
        self.assertIn("servidor Evolution", m["erro"])
        WD.enfileirar_texto("5565999990001", "outro")
        con = __import__("database").conexao()
        with con:
            con.execute("UPDATE whatsapp_mensagens SET proxima_tentativa=NULL")
        self.rede.modo = "offline"                                # agora caiu a internet durante o envio
        self.m.atual = C.Diagnostico(estado=C.ONLINE, verificado_ts=time.time())
        WD.processar_fila(W.ClienteEvolution(URL, CHAVE, sessao=s), dormir=lambda x: None)
        m = WD.historico("saida")[-1]
        self.assertEqual(m["status"], "pendente")
        self.assertIn("internet", m["erro"])
        self.assertEqual(m["tentativas"], 1)                      # sem internet não gasta tentativa

    def test_worker_suspende_e_retoma(self):
        import automacao_dados as A
        import worker
        w = worker.Worker()
        chamadas = []
        orig = worker.automacao.ciclo
        worker.automacao.ciclo = lambda *a, **k: chamadas.append(1) or []
        try:
            self.rede.modo = "offline"
            self.m.diagnosticar(forcar=True)
            w.monitores()
            w.monitores()
            self.assertEqual(chamadas, [])
            eventos = [e["mensagem"] for e in A.eventos_worker(50)] if hasattr(A, "eventos_worker") else []
            self.rede.modo = "normal"
            self.m.diagnosticar(forcar=True)
            w.monitores()
            self.assertEqual(chamadas, [1])
            if eventos:
                self.assertEqual(sum("suspensas" in e for e in eventos), 1)   # avisa uma vez por queda
        finally:
            worker.automacao.ciclo = orig


@unittest.skipUnless(TEM_TK, "tkinter/display indisponível")
class TestInterface(BaseConectividade):
    def setUp(self):
        super().setUp()
        import estilo as E
        self.E = E
        self._orig = (E.erro, E.info, E.confirmar)
        E.erro = E.info = lambda *a, **k: None
        E.confirmar = lambda *a, **k: True
        # Variáveis Tk de testes anteriores coletadas numa thread de diagnóstico abortam o Tcl
        # ("Tcl_AsyncDelete: async handler deleted by the wrong thread"): coleta aqui, na thread principal.
        gc.collect()
        self.raiz = tk.Tk()
        E.aplicar_estilo(self.raiz)

    def tearDown(self):
        self.E.erro, self.E.info, self.E.confirmar = self._orig
        self.m.parar(1.0)                       # nenhuma thread de diagnóstico sobrevive à janela
        self.raiz.destroy()
        gc.collect()
        super().tearDown()

    def girar(self, seg=0.4):
        fim = time.monotonic() + seg
        while time.monotonic() < fim:
            self.raiz.update()
            time.sleep(0.02)

    def test_alerta_sem_internet_tentar_e_cache(self):
        import conectividade_ui as CU
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        repetidas, cache = [], []
        self.assertFalse(CU.verificar_antes(self.raiz, lambda: repetidas.append(1), lambda: cache.append(1)))
        d = CU.DialogoSemInternet._aberto
        self.assertIsNotNone(d)
        # não empilha alertas
        self.assertFalse(CU.verificar_antes(self.raiz, lambda: repetidas.append(1)))
        self.assertIs(CU.DialogoSemInternet._aberto, d)
        d.tentar()                                                # ainda offline
        self.girar(0.6)
        self.assertTrue(d.winfo_exists())
        self.assertIn("Ainda sem acesso", d.lb_status.cget("text"))
        self.rede.modo = "normal"
        d.tentar()
        self.girar(0.6)
        self.assertFalse(d.winfo_exists())
        self.assertEqual(repetidas, [1])                          # repetiu a ação original uma vez
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        CU.verificar_antes(self.raiz, lambda: None, lambda: cache.append(1))
        CU.DialogoSemInternet._aberto.bt_cache.invoke()
        self.assertEqual(cache, [1])

    def test_interface_responsiva_durante_verificacao(self):
        import conectividade_ui as CU
        original = self.rede.transporte

        def devagar(*a, **k):
            time.sleep(0.25)
            return original(*a, **k)
        self.m.transporte = devagar
        central = CU.CentralConectividade.abrir(self.raiz)
        self.girar(0.1)
        t0 = time.monotonic()
        central.testar()
        self.assertLess(time.monotonic() - t0, 0.15)              # a thread do Tk não espera a rede
        self.assertEqual(str(central.bt_testar.cget("state")), "disabled")
        self.girar(1.5)
        self.assertEqual(central.lb_estado.cget("text"), "Online")
        self.assertIs(CU.CentralConectividade.abrir(self.raiz), central)    # instância única
        central.atualizar_servicos()
        self.girar(2.5)
        self.assertGreater(len(central.tv.get_children()), 5)
        central.fechar()                                          # encerrar com verificação pendente é seguro
        self.girar(0.2)

    def test_indicador_do_rodape(self):
        import conectividade_ui as CU
        aberto = []
        ind = CU.IndicadorRodape(self.raiz, ao_clicar=lambda: aberto.append(1))
        ind.pack()
        lig = CU.Ligacao(self.raiz, lambda d, a: ind.atualizar(d), intervalo_ms=50)
        self.rede.modo = "offline"
        threading.Thread(target=lambda: self.m.diagnosticar(forcar=True)).start()
        self.girar(0.6)
        self.assertEqual(ind.texto.cget("text"), "Sem internet")
        self.assertEqual(ind.ponto.cget("fg"), CU.VERMELHO)
        self.rede.modo = "lento"
        threading.Thread(target=lambda: self.m.diagnosticar(forcar=True)).start()
        self.girar(0.6)
        self.assertIn("Instável", ind.texto.cget("text"))
        ind.texto.event_generate("<Button-1>")
        self.assertEqual(aberto, [1])
        lig.desligar()

    def test_historico_e_configuracoes(self):
        import conectividade_ui as CU
        self.rede.modo = "offline"
        self.m.diagnosticar(forcar=True)
        h = CU.DialogoHistorico(self.raiz)
        self.assertGreaterEqual(len(h.tv.get_children()), 1)
        h.destroy()
        cfg = CU.DialogoConfig(self.raiz)
        cfg.vars["intervalo_s"].set("90")
        cfg.salvar()
        self.assertEqual(CD.config().intervalo_s, 90)


class TestRadarOffline(BaseConectividade):
    def test_cache_preservado_em_queda_no_meio(self):
        """Queda no meio: a exceção é marcada como falta de internet e o cache anterior não é tocado."""
        self.m.ligado = True
        self.rede.modo = "offline"
        exc = ConnectionError("conexão interrompida")
        C.marcar_offline(exc)
        self.assertTrue(getattr(exc, "sem_internet", False))
        self.rede.modo = "normal"
        exc2 = RuntimeError("HTTP 422 parâmetros inválidos")       # erro da API não é "sem internet"
        C.marcar_offline(exc2)
        self.assertFalse(getattr(exc2, "sem_internet", False))


if __name__ == "__main__":
    unittest.main()
