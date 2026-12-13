"""
worker.py - AtivaLICITEI Worker: serviço independente da interface (funciona com o programa fechado).

Executa, com APScheduler (BackgroundScheduler; sem ele, um agendador interno equivalente):
  * monitores do Radar Automático devidos (agenda persistente no SQLite: proxima_execucao de cada monitor);
  * fila de envio do WhatsApp Connect;
  * mensagens recebidas para o agente de IA;
  * consulta periódica de mensagens (modo "consulta") ou receptor HTTP do webhook (modo "webhook");
  * batimento (heartbeat), pedido de parada vindo da interface e limpeza diária.

Garantias:
  * uma única instância por banco (trava "worker" renovada a cada batimento; expira se o processo cair);
  * cada tarefa com max_instances=1 e coalesce (não se sobrepõe nem acumula execuções atrasadas);
  * cada monitor com trava própria e uma consulta às APIs por vez (automacao.py);
  * recuperação após queda: execuções e envios interrompidos são marcados na inicialização;
  * SQLite em modo WAL com busy_timeout (interface e Worker usam o banco ao mesmo tempo);
  * logs em logs\\worker.log (rotativo) e eventos na tela Automações › Worker - nunca registra chaves.

Uso:  pythonw worker.py            (segundo plano; iniciado pela interface ou pelo Windows)
      python worker.py --uma-vez   (um ciclo e encerra; útil para diagnóstico)
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import sys
import threading
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import automacao  # noqa: E402
import automacao_dados as A  # noqa: E402
import database  # noqa: E402

VERSAO = "2.7"
LOG_DIR = os.path.join(BASE_DIR, "logs")
TRAVA = "worker"
TTL_TRAVA_S = 150
BATIMENTO_S = 30

log = logging.getLogger("ativalicitei.worker")


def configurar_log(pasta: str = LOG_DIR) -> None:
    if log.handlers:
        return
    os.makedirs(pasta, exist_ok=True)
    h = RotatingFileHandler(os.path.join(pasta, "worker.log"), maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)


class AgendadorSimples:
    """Equivalente mínimo do BackgroundScheduler (usado só se o APScheduler não estiver instalado):
    intervalos fixos, uma execução por vez de cada tarefa, sem acumular atrasos."""

    def __init__(self):
        self.tarefas, self._parar, self._threads = [], threading.Event(), []

    def add_job(self, func, trigger, seconds, id, **_):
        self.tarefas.append((func, seconds, id))

    def start(self):
        for func, seg, nome in self.tarefas:
            t = threading.Thread(target=self._laco, args=(func, seg), name=nome, daemon=True)
            t.start()
            self._threads.append(t)

    def _laco(self, func, seg):
        while not self._parar.is_set():
            func()
            self._parar.wait(seg)

    def shutdown(self, wait=True):
        self._parar.set()
        if wait:
            for t in self._threads:
                t.join(timeout=60)


def _intervalo_conectividade() -> int:
    try:
        import conectividade_dados as CCD
        return CCD.config().intervalo_s
    except Exception:  # noqa: BLE001
        return 60


def _novo_agendador():
    try:
        from apscheduler.executors.pool import ThreadPoolExecutor
        from apscheduler.schedulers.background import BackgroundScheduler
        return BackgroundScheduler(executors={"default": ThreadPoolExecutor(4)},
                                   job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 120}), "APScheduler"
    except ImportError:
        return AgendadorSimples(), "agendador interno"


class Worker:
    def __init__(self, sessao_radar=None, sessao_whatsapp=None):
        self.dono = f"worker@{socket.gethostname()}:{os.getpid()}"
        self.parar_evento = threading.Event()
        self.agendador = None
        self.receptor = None
        self._receptor_cfg = None
        self.sessao_radar, self.sessao_whatsapp = sessao_radar, sessao_whatsapp
        self.motor = ""
        self._offline_avisado = False

    # ------------------------------------------------------------------ ciclo de vida
    def iniciar(self) -> bool:
        database.conexao()
        agora = datetime.now()
        if not A.adquirir_trava(TRAVA, self.dono, TTL_TRAVA_S, agora):
            dono = next((t["dono"] for t in A.travas() if t["nome"] == TRAVA), "?")
            log.warning("Outro Worker já está em execução (%s). Encerrando.", dono)
            return False
        rec = A.recuperar_execucoes_interrompidas(agora, minutos=0, prefixo_dono="worker@")
        try:
            import whatsapp_dados as WD
            env = WD.recuperar_interrompidas(agora + timedelta(minutes=WD.RECUPERAR_APOS_MIN + 1))
        except ImportError:
            env = 0
        if rec or env:
            A.evento(f"Recuperação após encerramento inesperado: {rec} execução(ões) e {env} envio(s) interrompido(s).",
                     "aviso")
        A.gravar_estado_worker(pid=os.getpid(), maquina=socket.gethostname(), versao=VERSAO,
                               iniciado_em=agora.strftime(A.FMT), batimento=agora.strftime(A.FMT), status="executando",
                               parar=0, mensagem="")
        self.agendador, self.motor = _novo_agendador()
        ag = self.agendador
        ag.add_job(self.batimento, "interval", seconds=BATIMENTO_S, id="batimento")
        ag.add_job(self.monitores, "interval", seconds=A.inteiro("worker_ciclo_s", 30, 3600), id="monitores")
        ag.add_job(self.fila, "interval", seconds=A.inteiro("worker_fila_s", 5, 600), id="fila")
        ag.add_job(self.agente, "interval", seconds=10, id="agente")
        ag.add_job(self.recebimento, "interval", seconds=30, id="recebimento")
        ag.add_job(self.limpeza, "interval", seconds=6 * 3600, id="limpeza")
        ag.add_job(self.resumos, "interval", seconds=60, id="resumos")
        ag.add_job(self.conectividade, "interval", seconds=_intervalo_conectividade(), id="conectividade")
        ag.add_job(self.backup, "interval", seconds=60, id="backup")
        ag.start()
        self.ajustar_receptor()
        A.evento(f"Worker iniciado (PID {os.getpid()}, {self.motor}).")
        log.info("Worker iniciado (PID %s, %s).", os.getpid(), self.motor)
        return True

    def executar(self) -> int:
        if not self.iniciar():
            return 2
        try:
            while not self.parar_evento.wait(1):
                pass
        finally:
            self.finalizar()
        return 0

    def parar(self):
        self.parar_evento.set()

    def finalizar(self):
        if self.agendador:
            try:
                self.agendador.shutdown(wait=True)
            except Exception:  # noqa: BLE001
                log.exception("Falha ao parar o agendador")
            self.agendador = None
        if self.receptor:
            self.receptor.parar()
            self.receptor = None
        A.gravar_estado_worker(status="parado", batimento=datetime.now().strftime(A.FMT), parar=0,
                               mensagem="Encerrado normalmente")
        A.liberar_trava(TRAVA, self.dono)
        A.evento("Worker encerrado.")
        log.info("Worker encerrado.")

    # ------------------------------------------------------------------ tarefas
    def _protegido(nome):  # noqa: N805 - decorador interno
        def deco(func):
            def envolvido(self, *a, **k):
                try:
                    return func(self, *a, **k)
                except Exception as exc:  # noqa: BLE001 - uma tarefa com erro nunca derruba o Worker
                    log.exception("Erro na tarefa %s", nome)
                    try:
                        A.evento(f"Erro na tarefa {nome}: {type(exc).__name__}: {str(exc)[:200]}", "erro")
                    except Exception:  # noqa: BLE001
                        pass
            envolvido.__name__ = func.__name__
            return envolvido
        return deco

    def _internet(self, tarefa: str) -> bool:
        """Tarefas externas ficam suspensas quando o diagnóstico global indica OFFLINE (registra o motivo uma vez
        por queda e avisa a retomada)."""
        try:
            import conectividade
            livre = conectividade.permite_rede()
        except Exception:  # noqa: BLE001
            return True
        if not livre and not self._offline_avisado:
            self._offline_avisado = True
            A.evento("Sem acesso à internet: tarefas externas suspensas (Radar automático, fila e consulta do "
                     f"WhatsApp). Primeira tarefa adiada: {tarefa}.", "aviso")
            log.warning("Sem acesso à internet: tarefas externas suspensas (%s).", tarefa)
        elif livre and self._offline_avisado:
            self._offline_avisado = False
            A.evento("Conexão restabelecida: tarefas externas retomadas.", "info")
            log.info("Conexão restabelecida: tarefas externas retomadas.")
        return livre

    @_protegido("conectividade")
    def conectividade(self):
        import conectividade
        import conectividade_dados as CCD
        if not conectividade.monitoramento_permitido():
            return
        conectividade.iniciar_monitor(laco=False)
        if CCD.config().monitorar:
            conectividade.monitor().diagnosticar(forcar=True, cancelar=self.parar_evento)
        self._internet("verificação")

    @_protegido("backup")
    def backup(self):
        """Backup automático (Central de Backup): roda no horário configurado e recupera o que foi perdido com o
        computador desligado. Não depende de internet."""
        if self.parar_evento.is_set():
            return
        import backup_manager
        r = backup_manager.executar_agendado(cancelar=self.parar_evento)
        if r:
            A.evento(f"Backup automático concluído: {r['arquivo']}.")
            log.info("Backup automático concluído: %s", r["arquivo"])

    @_protegido("batimento")
    def batimento(self):
        agora = datetime.now()
        if not A.adquirir_trava(TRAVA, self.dono, TTL_TRAVA_S, agora):
            log.error("A trava do Worker foi assumida por outro processo; encerrando.")
            self.parar()
            return
        e = A.estado_worker()
        if e.get("parar"):
            A.evento("Parada solicitada pela interface.")
            self.parar()
            return
        A.gravar_estado_worker(batimento=agora.strftime(A.FMT), status="executando")
        self.ajustar_receptor()

    @_protegido("monitores")
    def monitores(self):
        if self.parar_evento.is_set():
            return
        if not self._internet("Radar automático"):
            return
        for nome, r in automacao.ciclo(self.dono, sessao=self.sessao_radar, parar=self.parar_evento.is_set,
                                       dormir=lambda s: self.parar_evento.wait(s)):
            nivel = "erro" if r.get("status") == "falha" else "info"
            A.evento(f"Automação “{nome}”: {r.get('status')} — {r.get('mensagem', '')}"[:480], nivel, "radar")

    @_protegido("resumos")
    def resumos(self):
        """Alertas agrupados (horários de envio de cada automação) e resumos diários."""
        n = automacao.enviar_resumos() + automacao.enviar_resumos_diarios()
        if n:
            A.evento(f"Resumos das automações: {n} mensagem(ns) na fila do WhatsApp.", "info", "radar")

    @_protegido("fila")
    def fila(self):
        import whatsapp_dados as WD
        if not WD.ligado("ativo"):
            return
        if not self._internet("fila do WhatsApp"):
            return
        cli = None
        if self.sessao_whatsapp is not None:
            cli = WD.cliente(self.sessao_whatsapp)
        r = WD.processar_fila(cli, dono=self.dono, dormir=lambda s: self.parar_evento.wait(s))
        if r["enviadas"] or r["falhas"]:
            A.evento(f"Fila do WhatsApp: {r['enviadas']} enviada(s), {r['falhas']} falha(s), "
                     f"{r['reagendadas']} reagendada(s). {r['motivo']}".strip(), "erro" if r["falhas"] else "info",
                     "whatsapp")

    @_protegido("agente")
    def agente(self):
        import agente_whatsapp
        n = agente_whatsapp.processar_pendentes(self.dono)
        if n:
            A.evento(f"Agente de IA: {n} mensagem(ns) respondida(s).", "info", "agente")

    @_protegido("recebimento")
    def recebimento(self):
        import whatsapp_dados as WD
        import whatsapp_webhook as WH
        if WD.ligado("ativo") and WD.obter("recebimento") == "consulta" and self._internet("consulta de mensagens"):
            cli = WD.cliente(self.sessao_whatsapp) if self.sessao_whatsapp is not None else None
            r = WH.consultar(cli)
            if r["novas"]:
                log.info("Consulta de mensagens: %s nova(s)", r["novas"])

    @_protegido("limpeza")
    def limpeza(self):
        con = database.conexao()
        limite = (datetime.now() - timedelta(days=90)).strftime(A.FMT)
        with con:
            con.execute("DELETE FROM automacao_execucoes WHERE iniciada_em < ? AND status IN ('concluida','ignorada')",
                        (limite,))
            con.execute("UPDATE agente_confirmacoes SET status='expirada' WHERE status='pendente' AND expira_em < ?",
                        (datetime.now().strftime(A.FMT),))

    def ajustar_receptor(self):
        """Liga/desliga/reinicia o receptor do webhook conforme a configuração atual."""
        import whatsapp_dados as WD
        import whatsapp_webhook as WH
        quer = WD.ligado("ativo") and WD.obter("recebimento") == "webhook"
        cfg = (WD.obter("webhook_host") or "127.0.0.1", WD.inteiro("webhook_porta", 1024, 65535)) if quer else None
        if cfg == self._receptor_cfg:
            return
        if self.receptor:
            self.receptor.parar()
            self.receptor = None
            A.evento("Receptor do webhook desligado.", "info", "whatsapp")
        self._receptor_cfg = cfg
        if cfg:
            try:
                self.receptor = WH.Receptor(*cfg).iniciar()
                A.evento(f"Receptor do webhook ativo em {cfg[0]}:{self.receptor.porta}{WH.CAMINHO}.", "info", "whatsapp")
            except OSError as exc:
                self.receptor = None
                A.evento(f"Não foi possível abrir a porta {cfg[1]} do webhook: {exc}", "erro", "whatsapp")

    def uma_vez(self):
        """Um ciclo completo, sem agendador (diagnóstico)."""
        if not self.iniciar_sem_agendador():
            return 2
        try:
            self.monitores()
            self.resumos()
            self.recebimento()
            self.agente()
            self.fila()
        finally:
            A.gravar_estado_worker(status="parado", mensagem="Ciclo único concluído")
            A.liberar_trava(TRAVA, self.dono)
        return 0

    def iniciar_sem_agendador(self) -> bool:
        database.conexao()
        if not A.adquirir_trava(TRAVA, self.dono, TTL_TRAVA_S):
            return False
        A.gravar_estado_worker(pid=os.getpid(), maquina=socket.gethostname(), versao=VERSAO,
                               iniciado_em=datetime.now().strftime(A.FMT), batimento=datetime.now().strftime(A.FMT),
                               status="executando", parar=0, mensagem="ciclo único")
        return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AtivaLICITEI Worker")
    ap.add_argument("--uma-vez", action="store_true", help="executa um ciclo e encerra")
    args = ap.parse_args(argv)
    configurar_log()
    try:
        database.inicializar()
    except Exception:  # noqa: BLE001
        log.exception("Falha ao abrir o banco")
        return 1
    try:   # v3.2: cofre de credenciais (o Worker roda no mesmo usuário do Windows, dono da proteção DPAPI)
        import credenciais
        migradas = credenciais.preparar()
        if migradas:
            log.info("Credenciais migradas para o cofre: %s", ", ".join(n for n, ok, _ in migradas if ok))
    except Exception as exc:  # noqa: BLE001 - nunca registra o segredo
        log.warning("Cofre de credenciais indisponível: %s", type(exc).__name__)
    w = Worker()
    if args.uma_vez:
        return w.uma_vez()
    for sinal in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sinal, lambda *a: w.parar())
        except (ValueError, OSError):
            pass
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *a: w.parar())
    try:
        return w.executar()
    except Exception:  # noqa: BLE001
        log.exception("Falha fatal no Worker")
        try:
            A.gravar_estado_worker(status="falha", mensagem="Falha fatal: consulte logs\\worker.log")
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
