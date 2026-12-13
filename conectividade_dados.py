"""Persistência da Central de Conectividade (v3.4): parâmetros, estado compartilhado e histórico de eventos.

Sem tkinter. Nada de tokens, cabeçalhos, chaves ou URLs com parâmetros é gravado: as mensagens passam por
``sanitizar`` antes de ir para o banco. O estado de cada serviço fica em ``conectividade_estado`` para que o
programa e o Worker (processos diferentes) aproveitem a verificação um do outro.
"""
import re
import socket
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import database

FMT = "%Y-%m-%d %H:%M:%S"

DESTINOS_PADRAO = (
    "https://www.google.com/generate_204",
    "https://www.cloudflare.com/cdn-cgi/trace",
    "https://www.gov.br/",
)

# chave: (padrão, mínimo, máximo, rótulo)
LIMITES = {
    "intervalo_s": (60, 15, 3600, "Intervalo do monitoramento (s)"),
    "timeout_conexao_s": (5, 1, 30, "Tempo limite de conexão (s)"),
    "timeout_leitura_s": (15, 3, 120, "Tempo limite de leitura (s)"),
    "cache_s": (30, 5, 300, "Validade do diagnóstico (s)"),
    "latencia_boa_ms": (300, 50, 3000, "Latência boa até (ms)"),
    "latencia_atencao_ms": (800, 100, 10000, "Latência de atenção até (ms)"),
    "tentativas": (2, 0, 5, "Novas tentativas em falha total"),
    "circuito_falhas": (3, 1, 10, "Falhas seguidas para abrir o circuito"),
    "circuito_pausa_s": (120, 10, 3600, "Pausa do circuito aberto (s)"),
    "retencao_dias": (30, 1, 365, "Retenção do histórico (dias)"),
}


@dataclass
class Config:
    intervalo_s: int = 60
    timeout_conexao_s: int = 5
    timeout_leitura_s: int = 15
    cache_s: int = 30
    latencia_boa_ms: int = 300
    latencia_atencao_ms: int = 800
    tentativas: int = 2
    circuito_falhas: int = 3
    circuito_pausa_s: int = 120
    retencao_dias: int = 30
    monitorar: bool = True
    destinos: list = field(default_factory=lambda: list(DESTINOS_PADRAO))


def _aberto() -> bool:
    """False depois que o programa fechou o banco (threads de fundo não devem reabri-lo)."""
    return database._conexao is not None


def _con():
    return database.conexao()


def _ler(chave: str, padrao: str = "") -> str:
    try:
        r = _con().execute("SELECT valor FROM conectividade_config WHERE chave=?", (chave,)).fetchone()
    except Exception:  # noqa: BLE001 - banco antigo (antes da migração) ou fechado
        return padrao
    return r[0] if r else padrao


def validar_destino(url: str) -> str:
    """Erro (texto) ou "" se o destino é aceitável: somente HTTPS, sem usuário/senha e sem parâmetros."""
    u = (url or "").strip()
    if not u.lower().startswith("https://"):
        return f"{u or '(vazio)'}: use somente endereços HTTPS."
    resto = u[8:]
    host = resto.split("/", 1)[0]
    if not host or "@" in host or " " in u:
        return f"{u}: endereço inválido."
    if "?" in u or "#" in u:
        return f"{u}: não use parâmetros no endereço de verificação."
    return ""


def config() -> Config:
    c = Config()
    for chave, (padrao, minimo, maximo, _) in LIMITES.items():
        try:
            v = int(_ler(chave, str(padrao)))
        except ValueError:
            v = padrao
        setattr(c, chave, max(minimo, min(maximo, v)))
    if c.latencia_atencao_ms <= c.latencia_boa_ms:
        c.latencia_atencao_ms = c.latencia_boa_ms + 100
    c.monitorar = _ler("monitorar", "1") != "0"
    destinos = [d.strip() for d in _ler("destinos", "").splitlines() if d.strip()]
    destinos = [d for d in destinos if not validar_destino(d)]
    c.destinos = destinos or list(DESTINOS_PADRAO)
    return c


def salvar_config(valores: dict) -> list:
    """Valida e grava. Retorna a lista de erros (vazia = gravado)."""
    erros, novos = [], {}
    for chave, (padrao, minimo, maximo, rotulo) in LIMITES.items():
        if chave not in valores:
            continue
        try:
            v = int(str(valores[chave]).strip())
        except ValueError:
            erros.append(f"{rotulo}: informe um número inteiro.")
            continue
        if not minimo <= v <= maximo:
            erros.append(f"{rotulo}: use um valor entre {minimo} e {maximo}.")
            continue
        novos[chave] = str(v)
    boa = int(novos.get("latencia_boa_ms", config().latencia_boa_ms))
    atencao = int(novos.get("latencia_atencao_ms", config().latencia_atencao_ms))
    if atencao <= boa:
        erros.append("A latência de atenção deve ser maior que a latência boa.")
    if "destinos" in valores:
        lista = [d.strip() for d in str(valores["destinos"]).splitlines() if d.strip()]
        if not lista:
            erros.append("Informe ao menos um destino de verificação.")
        erros += [e for e in (validar_destino(d) for d in lista) if e]
        if len(lista) > 8:
            erros.append("Use no máximo 8 destinos de verificação.")
        novos["destinos"] = "\n".join(lista)
    if "monitorar" in valores:
        novos["monitorar"] = "1" if valores["monitorar"] else "0"
    if erros:
        return erros
    con = _con()
    with con:
        for k, v in novos.items():
            con.execute("INSERT INTO conectividade_config(chave, valor) VALUES(?,?) "
                        "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (k, v))
    return []


# --------------------------------------------------------------------------
# Sanitização
# --------------------------------------------------------------------------

_PADROES = (
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+"), r"\1 ***"),
    (re.compile(r"(?i)\b(api[_-]?key|apikey|x-api-key|x-goog-api-key|authorization|token|key|senha|password|"
                r"secret)\b(\s*[:=]\s*)[^\s,;&\"']+"), r"\1=***"),
    (re.compile(r"\?[^\s\"']*"), "?…"),                          # parâmetros de URL
    (re.compile(r"\b(sk|pk|rk|gsk|AIza|ghp|xox[abp])[-_A-Za-z0-9]{8,}"), "***"),
    (re.compile(r"\b[A-Za-z0-9_-]{32,}\b"), "***"),              # sequências longas (prováveis chaves)
)


def sanitizar(texto: str, limite: int = 300) -> str:
    t = str(texto or "").replace("\n", " ").strip()
    for padrao, troca in _PADROES:
        t = padrao.sub(troca, t)
    return t[:limite]


# --------------------------------------------------------------------------
# Estado compartilhado entre processos
# --------------------------------------------------------------------------

PROCESSO = f"{socket.gethostname()}:{os.getpid()}"


def salvar_estado(servico: str, estado: str, latencia_ms=None, tipo_falha: str = "", mensagem: str = "",
                  ts: float = None):
    if not _aberto():
        return
    ts = ts or time.time()
    try:
        con = _con()
        with con:
            con.execute(
                "INSERT INTO conectividade_estado(servico, estado, latencia_ms, tipo_falha, mensagem, verificado_ts, "
                "verificado_em, processo) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(servico) DO UPDATE SET "
                "estado=excluded.estado, latencia_ms=excluded.latencia_ms, tipo_falha=excluded.tipo_falha, "
                "mensagem=excluded.mensagem, verificado_ts=excluded.verificado_ts, "
                "verificado_em=excluded.verificado_em, processo=excluded.processo",
                (servico, estado, latencia_ms, tipo_falha or "", sanitizar(mensagem), ts,
                 datetime.fromtimestamp(ts).strftime(FMT), PROCESSO))
    except Exception:  # noqa: BLE001 - o monitoramento nunca derruba o programa
        pass


def ler_estado(servico: str = "internet"):
    if not _aberto():
        return None
    try:
        r = _con().execute("SELECT * FROM conectividade_estado WHERE servico=?", (servico,)).fetchone()
    except Exception:  # noqa: BLE001
        return None
    return dict(r) if r else None


def estados() -> dict:
    try:
        return {r["servico"]: dict(r) for r in _con().execute("SELECT * FROM conectividade_estado")}
    except Exception:  # noqa: BLE001
        return {}


# --------------------------------------------------------------------------
# Histórico
# --------------------------------------------------------------------------

def registrar_evento(servico: str, estado: str, latencia_ms=None, tipo_falha: str = "", recuperacao=False,
                     mensagem: str = ""):
    if not _aberto():
        return
    try:
        con = _con()
        with con:
            con.execute("INSERT INTO conectividade_eventos(criado_em, servico, estado, latencia_ms, tipo_falha, "
                        "recuperacao, mensagem) VALUES(?,?,?,?,?,?,?)",
                        (datetime.now().strftime(FMT), servico[:40], estado, latencia_ms, tipo_falha or "",
                         1 if recuperacao else 0, sanitizar(mensagem)))
    except Exception:  # noqa: BLE001
        pass


def historico(limite: int = 300, servico: str = None) -> list:
    sql = "SELECT * FROM conectividade_eventos"
    par = []
    if servico:
        sql += " WHERE servico=?"
        par.append(servico)
    sql += " ORDER BY id DESC LIMIT ?"
    par.append(int(limite))
    try:
        return [dict(r) for r in _con().execute(sql, par)]
    except Exception:  # noqa: BLE001
        return []


def limpar_antigos(dias: int = None, agora: datetime = None) -> int:
    if not _aberto():
        return 0
    dias = dias or config().retencao_dias
    limite = ((agora or datetime.now()) - timedelta(days=dias)).strftime(FMT)
    try:
        con = _con()
        with con:
            return con.execute("DELETE FROM conectividade_eventos WHERE criado_em < ?", (limite,)).rowcount
    except Exception:  # noqa: BLE001
        return 0
