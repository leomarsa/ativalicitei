"""Central global de conectividade e modo offline (v3.4) — motor, sem tkinter.

Diagnóstico da internet por HTTPS (TLS sempre verificado, proxy do sistema respeitado), resolução DNS e latência
em vários destinos — não apenas ping. Um computador lento NÃO é tratado como offline: latência alta vira
INSTAVEL. Falhas de autenticação, créditos ou limite de uma API nunca são confundidas com falta de internet.

Estados da conexão: ONLINE, INSTAVEL, OFFLINE, VERIFICANDO, INDETERMINADO.
Estados de serviço: DISPONIVEL, INDISPONIVEL, TIMEOUT, LIMITE_REQUISICOES, ERRO_AUTENTICACAO, NAO_CONFIGURADO.

Regras:
  * um único diagnóstico por vez no processo (os demais aguardam o resultado); cache de ``cache_s`` segundos;
  * em falha total, no máximo ``tentativas`` novas tentativas com espera progressiva (cancelável);
  * o estado é gravado no SQLite (conectividade_estado) e lido pelo outro processo (programa × Worker);
  * mudanças de estado e recuperações vão para o histórico, com mensagens sanitizadas;
  * nenhuma chamada paga de IA é feita no diagnóstico (só listagem de modelos, gratuita, quando há chave);
  * a rede nunca roda na thread do Tk: a interface recebe os resultados por fila (conectividade_ui).
"""
import os
import socket
import statistics
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

import conectividade_dados as CD

ONLINE, INSTAVEL, OFFLINE, VERIFICANDO, INDETERMINADO = "ONLINE", "INSTAVEL", "OFFLINE", "VERIFICANDO", "INDETERMINADO"
DISPONIVEL, INDISPONIVEL, TIMEOUT = "DISPONIVEL", "INDISPONIVEL", "TIMEOUT"
LIMITE_REQUISICOES, ERRO_AUTENTICACAO, NAO_CONFIGURADO = "LIMITE_REQUISICOES", "ERRO_AUTENTICACAO", "NAO_CONFIGURADO"

ROTULOS = {
    ONLINE: "Conectado", INSTAVEL: "Conexão instável", OFFLINE: "Sem internet", VERIFICANDO: "Verificando…",
    INDETERMINADO: "Conexão não verificada", DISPONIVEL: "Disponível", INDISPONIVEL: "Indisponível",
    TIMEOUT: "Tempo esgotado", LIMITE_REQUISICOES: "Limite de requisições", ERRO_AUTENTICACAO: "Erro de autenticação",
    NAO_CONFIGURADO: "Não configurado",
}
MENSAGEM_OFFLINE = ("O computador está sem acesso à internet. Verifique sua conexão de rede antes de realizar uma "
                    "nova consulta. As funcionalidades locais e consultas anteriores armazenadas em cache continuam "
                    "disponíveis.")

# Testes desligam o início automático do monitor (nenhuma rede real).
AUTOINICIAR = True


class SemInternet(Exception):
    """Operação externa recusada porque o diagnóstico global indica que não há internet."""

    def __init__(self, mensagem: str = MENSAGEM_OFFLINE):
        super().__init__(mensagem)


class FalhaRede(Exception):
    """tipo: dns | conexao | timeout | tls | proxy | http"""

    def __init__(self, tipo: str, mensagem: str = "", status: int = None, retry_after=None):
        super().__init__(mensagem or tipo)
        self.tipo, self.status, self.retry_after = tipo, status, retry_after


@dataclass
class ResultadoDestino:
    url: str
    host: str
    dns_ok: Optional[bool] = None
    https_ok: bool = False
    status: Optional[int] = None
    latencia_ms: Optional[int] = None
    falha: str = ""          # tipo da FalhaRede
    mensagem: str = ""


@dataclass
class Diagnostico:
    estado: str = INDETERMINADO
    latencia_ms: Optional[int] = None
    qualidade: str = ""              # boa | atencao | alta
    tipo_falha: str = ""
    mensagem: str = ""
    verificado_ts: float = 0.0
    destinos: list = field(default_factory=list)
    proxy: bool = False
    origem: str = "local"            # local | compartilhado

    @property
    def verificado_em(self) -> str:
        return datetime.fromtimestamp(self.verificado_ts).strftime("%d/%m/%Y %H:%M:%S") if self.verificado_ts else ""

    @property
    def rotulo(self) -> str:
        return ROTULOS.get(self.estado, self.estado)

    @property
    def offline(self) -> bool:
        return self.estado == OFFLINE

    def resumo(self) -> str:
        if self.estado in (ONLINE, INSTAVEL) and self.latencia_ms is not None:
            ok = sum(1 for d in self.destinos if d.https_ok)
            return f"{self.rotulo} · {self.latencia_ms} ms" + (f" · {ok}/{len(self.destinos)} destinos"
                                                               if self.destinos else "")
        return self.rotulo + (f" · {self.mensagem}" if self.mensagem else "")


@dataclass
class EstadoServico:
    chave: str
    nome: str
    estado: str
    latencia_ms: Optional[int] = None
    detalhe: str = ""
    verificado_ts: float = 0.0

    @property
    def rotulo(self) -> str:
        return ROTULOS.get(self.estado, self.estado)


# ==========================================================================
# Transporte (substituível nos testes)
# ==========================================================================

def proxy_em_uso(url: str = "https://www.gov.br/") -> bool:
    try:
        import urllib.request
        host = urllib.parse.urlsplit(url).hostname or ""
        if urllib.request.proxy_bypass(host):
            return False
        return bool(urllib.request.getproxies().get("https"))
    except Exception:  # noqa: BLE001
        return False


def _resolver(host: str, timeout: float) -> bool:
    """DNS com tempo limite (getaddrinfo não tem timeout próprio: roda numa thread auxiliar)."""
    res = {}

    def alvo():
        try:
            socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
            res["ok"] = True
        except OSError:
            res["ok"] = False

    t = threading.Thread(target=alvo, daemon=True, name=f"dns-{host}")
    t.start()
    t.join(timeout)
    return bool(res.get("ok"))


def _http_get(url: str, cabecalhos: dict = None, timeout=(5, 15), metodo: str = "HEAD") -> tuple:
    """Uma requisição HTTPS. Retorna (status, latência_ms). Qualquer status HTTP prova conectividade; quem
    interpreta 401/429/5xx é o chamador. Lança FalhaRede (dns/conexao/timeout/tls/proxy)."""
    t0 = time.monotonic()
    try:
        import requests
    except ImportError:
        requests = None
    if requests is not None:
        try:
            r = requests.request(metodo, url, headers={"User-Agent": "AtivaLICITEI-conectividade/1",
                                                       **(cabecalhos or {})},
                                 timeout=timeout, allow_redirects=False, stream=True)
            st = r.status_code
            r.close()
            if st == 405 and metodo == "HEAD":
                return _http_get(url, cabecalhos, timeout, "GET")
            return st, int((time.monotonic() - t0) * 1000)
        except requests.exceptions.SSLError as exc:
            raise FalhaRede("tls", "falha na verificação do certificado HTTPS") from exc
        except requests.exceptions.ProxyError as exc:
            raise FalhaRede("proxy", "o proxy da rede recusou ou não respondeu") from exc
        except requests.exceptions.ConnectTimeout as exc:
            raise FalhaRede("timeout", "tempo limite de conexão esgotado") from exc
        except requests.exceptions.ReadTimeout as exc:
            raise FalhaRede("timeout", "tempo limite de leitura esgotado") from exc
        except requests.exceptions.ConnectionError as exc:
            texto = str(exc).lower()
            tipo = "dns" if any(x in texto for x in ("name or service", "getaddrinfo", "nodename", "name resolution",
                                                      "no address", "11001")) else "conexao"
            raise FalhaRede(tipo, "falha de DNS" if tipo == "dns" else "conexão recusada ou interrompida") from exc
        except requests.exceptions.RequestException as exc:
            raise FalhaRede("conexao", type(exc).__name__) from exc
    import ssl
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, method=metodo, headers={"User-Agent": "AtivaLICITEI-conectividade/1",
                                                              **(cabecalhos or {})})
    try:
        with urllib.request.urlopen(req, timeout=max(timeout) if isinstance(timeout, tuple) else timeout,
                                    context=ssl.create_default_context()) as r:   # noqa: S310 - só HTTPS
            st = r.status
    except urllib.error.HTTPError as exc:
        st = exc.code
    except urllib.error.URLError as exc:
        motivo = getattr(exc, "reason", exc)
        if isinstance(motivo, ssl.SSLError):
            raise FalhaRede("tls", "falha na verificação do certificado HTTPS") from exc
        if isinstance(motivo, socket.gaierror):
            raise FalhaRede("dns", "falha de DNS") from exc
        if isinstance(motivo, TimeoutError) or "timed out" in str(motivo):
            raise FalhaRede("timeout", "tempo limite esgotado") from exc
        raise FalhaRede("conexao", "conexão recusada ou interrompida") from exc
    except TimeoutError as exc:
        raise FalhaRede("timeout", "tempo limite esgotado") from exc
    except OSError as exc:
        raise FalhaRede("conexao", "falha de rede") from exc
    return st, int((time.monotonic() - t0) * 1000)


# ==========================================================================
# Classificação
# ==========================================================================

def qualidade(latencia_ms, cfg: CD.Config) -> str:
    if latencia_ms is None:
        return ""
    if latencia_ms <= cfg.latencia_boa_ms:
        return "boa"
    if latencia_ms <= cfg.latencia_atencao_ms:
        return "atencao"
    return "alta"


def classificar(destinos: list, cfg: CD.Config, proxy: bool = False) -> Diagnostico:
    """Regra única para o estado global a partir dos resultados por destino."""
    d = Diagnostico(destinos=destinos, proxy=proxy, verificado_ts=time.time())
    ok = [x for x in destinos if x.https_ok]
    if ok:
        lat = [x.latencia_ms for x in ok if x.latencia_ms is not None]
        d.latencia_ms = int(statistics.median(lat)) if lat else None
        d.qualidade = qualidade(d.latencia_ms, cfg)
        parcial = len(ok) * 2 < len(destinos)
        if d.qualidade == "alta" or parcial:
            d.estado = INSTAVEL
            d.mensagem = ("latência alta" if d.qualidade == "alta" else
                          f"somente {len(ok)} de {len(destinos)} destinos responderam")
        else:
            d.estado = ONLINE
        return d
    if not destinos:
        d.estado, d.mensagem = INDETERMINADO, "nenhum destino configurado"
        return d
    tipos = {x.falha for x in destinos}
    if tipos <= {"tls"}:
        d.estado, d.tipo_falha = INDETERMINADO, "tls"
        d.mensagem = "os certificados HTTPS não puderam ser verificados (rede com inspeção ou data do computador)"
    elif "proxy" in tipos and proxy:
        d.estado, d.tipo_falha = INDETERMINADO, "proxy"
        d.mensagem = "o proxy da rede não respondeu"
    elif all(x.dns_ok is False for x in destinos) and not proxy:
        d.estado, d.tipo_falha, d.mensagem = OFFLINE, "dns", "falha na resolução de nomes (DNS)"
    elif tipos <= {"timeout"}:
        d.estado, d.tipo_falha, d.mensagem = OFFLINE, "timeout", "nenhum destino respondeu dentro do tempo limite"
    else:
        d.estado, d.tipo_falha, d.mensagem = OFFLINE, "https", "nenhum destino HTTPS respondeu"
    return d


def classificar_status(status: int) -> str:
    """Estado de um serviço a partir do HTTP. 401/403 = autenticação; 429 = limite; 5xx = indisponível."""
    if status is None:
        return INDISPONIVEL
    if status in (401, 403, 407):
        return ERRO_AUTENTICACAO
    if status == 429:
        return LIMITE_REQUISICOES
    if status in (408, 504):
        return TIMEOUT
    if status >= 500:
        return INDISPONIVEL
    return DISPONIVEL


def falha_de_rede(exc: BaseException) -> bool:
    """Heurística para erros de transporte (sem resposta HTTP) de qualquer biblioteca usada no programa."""
    if isinstance(exc, (FalhaRede, ConnectionError, TimeoutError, socket.gaierror)):
        return True
    nome = type(exc).__name__.lower()
    texto = str(exc).lower()
    if any(x in nome for x in ("connection", "timeout", "proxy", "ssl")):
        return True
    return any(x in texto for x in ("sem conexão", "falha de rede", "tempo limite", "timed out", "name resolution",
                                    "getaddrinfo", "connection refused", "connection reset", "não foi possível "
                                    "conectar", "network is unreachable", "sem acesso à internet"))


# ==========================================================================
# Circuit breaker
# ==========================================================================

class Circuito:
    """Depois de ``falhas`` erros seguidos o serviço fica bloqueado por ``pausa_s``; uma tentativa de prova é
    liberada ao fim da pausa (meio-aberto). Sucesso fecha o circuito."""

    def __init__(self, nome: str, falhas: int = 3, pausa_s: int = 120, relogio=time.monotonic):
        self.nome, self.limite, self.pausa_s, self.relogio = nome, falhas, pausa_s, relogio
        self.erros = 0
        self.aberto_ate = 0.0
        self._lock = threading.Lock()

    def permitir(self) -> bool:
        with self._lock:
            if self.erros < self.limite:
                return True
            if self.relogio() >= self.aberto_ate:
                self.aberto_ate = self.relogio() + self.pausa_s   # uma prova por pausa
                return True
            return False

    def sucesso(self):
        with self._lock:
            self.erros, self.aberto_ate = 0, 0.0

    def falha(self):
        with self._lock:
            self.erros += 1
            if self.erros >= self.limite:
                self.aberto_ate = self.relogio() + self.pausa_s

    @property
    def aberto(self) -> bool:
        return self.erros >= self.limite and self.relogio() < self.aberto_ate


_circuitos = {}
_circuitos_lock = threading.Lock()


def circuito(nome: str) -> Circuito:
    with _circuitos_lock:
        c = _circuitos.get(nome)
        if c is None:
            cfg = CD.config()
            c = _circuitos[nome] = Circuito(nome, cfg.circuito_falhas, cfg.circuito_pausa_s)
        return c


# ==========================================================================
# Monitor (um por processo)
# ==========================================================================

class Monitor:
    def __init__(self, transporte: Callable = None, resolver: Callable = None, dormir: Callable = None,
                 detectar_proxy: Callable = None):
        self.transporte = transporte
        self.resolver = resolver
        self.detectar_proxy = detectar_proxy or proxy_em_uso
        self._dormir = dormir
        self.atual = Diagnostico()
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._em_andamento = False
        self._ouvintes = []
        self._parar = threading.Event()
        self._thread = None
        self._ultima_limpeza = 0.0
        self.ligado = False              # True no programa e no Worker (monitoramento habilitado neste processo)

    # --------------------------------------------------------- ouvintes
    def ouvir(self, func: Callable):
        if func not in self._ouvintes:
            self._ouvintes.append(func)

    def esquecer(self, func: Callable):
        if func in self._ouvintes:
            self._ouvintes.remove(func)

    def _avisar(self, diag: Diagnostico):
        for f in list(self._ouvintes):
            try:
                f(diag)
            except Exception:  # noqa: BLE001 - um ouvinte com erro não interrompe os outros
                pass

    # --------------------------------------------------------- consulta rápida (sem rede)
    def estado_rapido(self) -> Diagnostico:
        """Último diagnóstico conhecido, local ou do outro processo (o mais recente). Nunca acessa a rede."""
        local = self.atual
        cfg = CD.config()
        validade = max(3 * cfg.intervalo_s, 180)          # um diagnóstico antigo não bloqueia nada
        agora = time.time()
        r = CD.ler_estado("internet")
        if (r and r["verificado_ts"] > local.verificado_ts + 0.5 and r.get("processo") != CD.PROCESSO
                and agora - r["verificado_ts"] < validade):
            return Diagnostico(estado=r["estado"], latencia_ms=r["latencia_ms"], tipo_falha=r["tipo_falha"],
                               mensagem=r["mensagem"], verificado_ts=r["verificado_ts"], origem="compartilhado")
        if local.verificado_ts and agora - local.verificado_ts >= validade:
            return Diagnostico(estado=INDETERMINADO, mensagem="último diagnóstico expirado",
                               verificado_ts=local.verificado_ts)
        return local

    def permite_rede(self) -> bool:
        return self.estado_rapido().estado != OFFLINE

    # --------------------------------------------------------- diagnóstico
    def diagnosticar(self, forcar: bool = False, cancelar: threading.Event = None) -> Diagnostico:
        cfg = CD.config()
        with self._cond:
            idade = time.time() - self.atual.verificado_ts
            if not forcar and self.atual.verificado_ts and idade < cfg.cache_s:
                return self.atual
            if not forcar:
                compart = self.estado_rapido()
                if compart.origem == "compartilhado" and time.time() - compart.verificado_ts < cfg.cache_s:
                    return compart
            if self._em_andamento:          # outro diagnóstico em curso: aguarda e reaproveita
                self._cond.wait(timeout=cfg.timeout_conexao_s + cfg.timeout_leitura_s + 10)
                return self.atual
            self._em_andamento = True
        anterior = self.atual
        try:
            diag = self._executar(cfg, cancelar)
        except Exception as exc:  # noqa: BLE001
            diag = Diagnostico(estado=INDETERMINADO, mensagem=CD.sanitizar(f"falha no diagnóstico: {exc}"),
                               verificado_ts=time.time())
        with self._cond:
            if not (cancelar is not None and cancelar.is_set()):
                self.atual = diag
            self._em_andamento = False
            self._cond.notify_all()
        if cancelar is not None and cancelar.is_set():
            return anterior
        self._registrar(anterior, diag, cfg)
        self._avisar(diag)
        return diag

    def _executar(self, cfg: CD.Config, cancelar) -> Diagnostico:
        transporte = self.transporte or _http_get
        resolver = self.resolver or _resolver
        dormir = self._dormir or (lambda s: (cancelar.wait(s) if cancelar is not None else time.sleep(s)))
        proxy = self.detectar_proxy(cfg.destinos[0])
        diag = None
        for n in range(cfg.tentativas + 1):
            if cancelar is not None and cancelar.is_set():
                break
            resultados = []
            for url in cfg.destinos:
                if cancelar is not None and cancelar.is_set():
                    break
                host = urllib.parse.urlsplit(url).hostname or ""
                r = ResultadoDestino(url=url, host=host)
                r.dns_ok = resolver(host, cfg.timeout_conexao_s)
                try:
                    r.status, r.latencia_ms = transporte(url, None, (cfg.timeout_conexao_s, cfg.timeout_leitura_s))
                    r.https_ok = True
                except FalhaRede as exc:
                    r.falha, r.mensagem = exc.tipo, str(exc)
                resultados.append(r)
            diag = classificar(resultados, cfg, proxy)
            if diag.estado in (ONLINE, INSTAVEL, INDETERMINADO) or n >= cfg.tentativas:
                break
            dormir(min(2 ** n, 8))           # espera progressiva: 1 s, 2 s, 4 s…
        return diag or Diagnostico(estado=INDETERMINADO, mensagem="verificação cancelada", verificado_ts=time.time())

    def _registrar(self, anterior: Diagnostico, diag: Diagnostico, cfg: CD.Config):
        CD.salvar_estado("internet", diag.estado, diag.latencia_ms, diag.tipo_falha, diag.mensagem, diag.verificado_ts)
        mudou = anterior.estado != diag.estado
        if mudou and diag.estado != VERIFICANDO:
            recuperou = anterior.estado == OFFLINE and diag.estado in (ONLINE, INSTAVEL)
            CD.registrar_evento("internet", diag.estado, diag.latencia_ms, diag.tipo_falha, recuperou,
                                ("Conexão restabelecida. " if recuperou else "") + (diag.mensagem or diag.rotulo))
        if time.time() - self._ultima_limpeza > 6 * 3600:
            self._ultima_limpeza = time.time()
            CD.limpar_antigos(cfg.retencao_dias)

    # --------------------------------------------------------- laço de fundo
    def iniciar(self, atraso_s: float = 2.0):
        if self._thread is not None and self._thread.is_alive():
            return
        self._parar.clear()
        self._thread = threading.Thread(target=self._laco, args=(atraso_s,), daemon=True, name="conectividade")
        self._thread.start()

    def _laco(self, atraso_s):
        if self._parar.wait(atraso_s):
            return
        while not self._parar.is_set():
            cfg = CD.config()
            if cfg.monitorar:
                self.diagnosticar(forcar=True, cancelar=self._parar)
            if self._parar.wait(cfg.intervalo_s):
                return

    def parar(self, aguardar_s: float = 1.0):
        self._parar.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(aguardar_s)
        self._thread = None

    @property
    def ativo(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


_monitor = None
_monitor_lock = threading.Lock()


def monitor() -> Monitor:
    global _monitor
    with _monitor_lock:
        if _monitor is None:
            _monitor = Monitor()
        return _monitor


def redefinir(m: Monitor = None):
    """Troca o monitor do processo (testes)."""
    global _monitor
    with _monitor_lock:
        if _monitor is not None:
            _monitor.parar(0.2)
        _monitor = m


def estado_rapido() -> Diagnostico:
    return monitor().estado_rapido()


def permite_rede() -> bool:
    return monitor().permite_rede()


def exigir_internet():
    """Lança SemInternet se o último diagnóstico indicar OFFLINE (não acessa a rede)."""
    if not permite_rede():
        raise SemInternet()


def confirmar_offline(exc: BaseException = None) -> bool:
    """Depois de uma falha de transporte, refaz o diagnóstico (ignorando o cache) para separar "sem internet" de
    "serviço fora do ar". Só deve ser chamada fora da thread do Tk."""
    if exc is not None and not falha_de_rede(exc):
        return False
    m = monitor()
    if not m.ligado:                     # processo sem monitoramento (scripts, testes): só o estado conhecido
        return m.estado_rapido().offline
    return m.diagnosticar(forcar=True).offline


def marcar_offline(exc: BaseException) -> bool:
    """Numa thread de fundo, depois de uma falha: marca ``exc.sem_internet = True`` quando o motivo é a falta de
    internet (e não a API fora do ar). Retorna o mesmo valor."""
    try:
        sim = confirmar_offline(exc)
    except Exception:  # noqa: BLE001
        sim = False
    if sim:
        try:
            exc.sem_internet = True
        except AttributeError:
            pass
    return sim


# ==========================================================================
# Serviços
# ==========================================================================

SERVICOS_PUBLICOS = (
    ("pncp", "PNCP", "https://pncp.gov.br/api/pncp/v1/modalidades"),
    ("compras", "Compras.gov.br (dados abertos)", "https://dadosabertos.compras.gov.br/"),
    ("ibge", "IBGE (localidades)", "https://servicodados.ibge.gov.br/api/v1/localidades/regioes"),
    ("clima", "Clima (Open-Meteo)", "https://api.open-meteo.com/v1/forecast"),
    ("dolar", "Dólar (AwesomeAPI)", "https://economia.awesomeapi.com.br/"),
    ("ptax", "Dólar PTAX (Banco Central)", "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"),
)


def _verificar_url(chave, nome, url, cfg, cabecalhos=None, transporte=None, metodo="HEAD") -> EstadoServico:
    transporte = transporte or _http_get
    circ = circuito(chave)
    if not circ.permitir():
        return EstadoServico(chave, nome, INDISPONIVEL, detalhe="pausado após falhas seguidas (circuito aberto)",
                             verificado_ts=time.time())
    try:
        try:
            st, ms = transporte(url, cabecalhos, (cfg.timeout_conexao_s, cfg.timeout_leitura_s), metodo)
        except TypeError:                   # transportes simplificados (testes) sem o parâmetro método
            st, ms = transporte(url, cabecalhos, (cfg.timeout_conexao_s, cfg.timeout_leitura_s))
    except FalhaRede as exc:
        circ.falha()
        estado = TIMEOUT if exc.tipo == "timeout" else INDISPONIVEL
        return EstadoServico(chave, nome, estado, detalhe=CD.sanitizar(str(exc)), verificado_ts=time.time())
    estado = classificar_status(st)
    if estado == DISPONIVEL or estado == ERRO_AUTENTICACAO and not cabecalhos:
        circ.sucesso()
        estado = DISPONIVEL
    elif estado in (INDISPONIVEL, TIMEOUT):
        circ.falha()
    detalhe = {DISPONIVEL: f"HTTP {st}", ERRO_AUTENTICACAO: f"chave recusada (HTTP {st})",
               LIMITE_REQUISICOES: "limite de requisições atingido (HTTP 429)",
               INDISPONIVEL: f"serviço fora do ar (HTTP {st})", TIMEOUT: f"tempo esgotado (HTTP {st})"}[estado]
    return EstadoServico(chave, nome, estado, ms, detalhe, time.time())


def _servicos_ia(cfg, transporte) -> list:
    """Provedores de IA ativos: só listagem de modelos (gratuita). Sem chave = NAO_CONFIGURADO."""
    try:
        import ia_provedores as IP
    except Exception:  # noqa: BLE001
        return []
    out = []
    for p in IP.listar():
        if not p.ativo:
            continue
        chave_srv, nome = f"ia:{p.id}", f"IA — {p.nome}"
        base = (p.endpoint or "").rstrip("/")
        if p.tipo == "ollama":
            out.append(_verificar_url(chave_srv, nome, f"{base}/api/tags", cfg, None, transporte, "GET"))
            continue
        if not base.lower().startswith("https://"):
            out.append(EstadoServico(chave_srv, nome, NAO_CONFIGURADO, detalhe="endereço sem HTTPS",
                                     verificado_ts=time.time()))
            continue
        try:
            segredo = p.chave()
        except Exception:  # noqa: BLE001
            segredo = None
        if not segredo:
            out.append(EstadoServico(chave_srv, nome, NAO_CONFIGURADO, detalhe="chave de API não cadastrada",
                                     verificado_ts=time.time()))
            continue
        if p.tipo == "anthropic":
            url, cab = f"{base}/v1/models", {"x-api-key": segredo, "anthropic-version": "2023-06-01"}
        elif p.tipo == "gemini":
            url, cab = f"{base}/models", {"x-goog-api-key": segredo}       # chave no cabeçalho, nunca na URL
        else:
            url, cab = f"{base}/models", {"Authorization": f"Bearer {segredo}"}
        r = _verificar_url(chave_srv, nome, url, cfg, cab, transporte, "GET")
        if r.estado == DISPONIVEL:
            r.detalhe = "servidor e chave aceitos (listagem de modelos, sem custo)"
        out.append(r)
    return out


def _servico_evolution(cfg, transporte) -> EstadoServico:
    nome = "WhatsApp — Evolution API"
    try:
        import whatsapp_dados as WD
        import segredos
        url = (WD.obter("url") or "").rstrip("/")
        chave = segredos.obter("evolution")
    except Exception:  # noqa: BLE001
        url, chave = "", None
    if not url or not chave:
        return EstadoServico("evolution", nome, NAO_CONFIGURADO, detalhe="URL ou API Key não configurada",
                             verificado_ts=time.time())
    r = _verificar_url("evolution", nome, url + "/instance/fetchInstances", cfg, {"apikey": chave}, transporte, "GET")
    if r.estado == INDISPONIVEL and "circuito" not in r.detalhe:
        r.detalhe = "servidor Evolution fora do ar ou inacessível — " + r.detalhe
    return r


def verificar_servicos(transporte: Callable = None, cancelar: threading.Event = None) -> list:
    """Verifica os serviços externos (somente sob demanda, nunca no laço periódico). Se a internet estiver
    OFFLINE, os serviços remotos não são testados — evita confundir falta de rede com falha da API."""
    cfg = CD.config()
    m = monitor()
    diag = m.diagnosticar(forcar=False)
    out = []
    if diag.offline:
        for chave, nome, _ in SERVICOS_PUBLICOS:
            out.append(EstadoServico(chave, nome, INDISPONIVEL, detalhe="sem acesso à internet",
                                     verificado_ts=time.time()))
        return out
    for chave, nome, url in SERVICOS_PUBLICOS:
        if cancelar is not None and cancelar.is_set():
            return out
        out.append(_verificar_url(chave, nome, url, cfg, None, transporte or m.transporte))
    out += _servicos_ia(cfg, transporte or m.transporte)
    out.append(_servico_evolution(cfg, transporte or m.transporte))
    anteriores = CD.estados()
    for s in out:
        ant = (anteriores.get(s.chave) or {}).get("estado")
        CD.salvar_estado(s.chave, s.estado, s.latencia_ms, "", s.detalhe, s.verificado_ts)
        if ant != s.estado:
            CD.registrar_evento(s.chave, s.estado, s.latencia_ms, "", ant not in (None, DISPONIVEL) and
                                s.estado == DISPONIVEL, f"{s.nome}: {s.detalhe}")
    return out


def servicos_salvos() -> list:
    nomes = {c: n for c, n, _ in SERVICOS_PUBLICOS}
    nomes["evolution"] = "WhatsApp — Evolution API"
    try:
        import ia_provedores as IP
        for p in IP.listar():
            nomes[f"ia:{p.id}"] = f"IA — {p.nome}"
    except Exception:  # noqa: BLE001
        pass
    out = []
    for chave, r in CD.estados().items():
        if chave == "internet":
            continue
        out.append(EstadoServico(chave, nomes.get(chave, chave), r["estado"], r["latencia_ms"], r["mensagem"],
                                 r["verificado_ts"]))
    ordem = list(nomes)
    out.sort(key=lambda s: ordem.index(s.chave) if s.chave in ordem else 99)
    return out


def monitoramento_permitido() -> bool:
    return AUTOINICIAR and not os.environ.get("ATIVALICITEI_SEM_MONITOR")


def iniciar_monitor(laco: bool = True):
    """Liga o monitoramento deste processo. laco=False (Worker): o agendador do Worker chama diagnosticar()."""
    if monitoramento_permitido():
        m = monitor()
        m.ligado = True
        if laco:
            m.iniciar()
