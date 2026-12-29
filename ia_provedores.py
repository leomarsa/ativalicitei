"""
ia_provedores.py - Gerenciador de provedores de IA com alternância automática (AIProviderManager).

Provedores: Google Gemini, GroqCloud, OpenRouter, Ollama (local), OpenAI (ChatGPT) e Claude — Anthropic
(API oficial via SDK "anthropic"; não depende do Claude Code CLI).

Fluxo de cada análise:
  1. provedores ativos ordenados: gratuitos/locais primeiro, depois pagos; dentro de cada grupo, pela prioridade;
  2. verificação de elegibilidade (chave, autorização de nuvem, autorização de modelo pago, modelo :free no
     OpenRouter gratuito, limite mensal de tokens, pausa temporária);
  3. usa o primeiro elegível; valida a resposta (JSON + esquema);
  4. falhou (créditos esgotados, limite de requisições, modelo indisponível, erro HTTP, tempo esgotado, JSON
     inválido)? registra o motivo e passa ao próximo;
  5. para na primeira resposta válida;
  6. nenhum funcionou -> SemIADisponivel (a interface gera o relatório só com os cálculos do Python e o aviso
     "Parecer de IA indisponível").

Regras de segurança/custo:
  * mesma estrutura de dados e mesmas instruções para todos os provedores (agente_ia.INSTRUCOES/ESQUEMA);
  * chaves só em segredos.py (DPAPI/variáveis de ambiente), nunca no banco nem em logs;
  * nada vai para a nuvem sem a autorização "ia_nuvem_autorizada" (Ollama local funciona sem ela);
  * modelo pago só com pago_autorizado = 1 no provedor; no OpenRouter em modo gratuito, só modelos ":free";
  * créditos esgotados (402/insufficient_quota) não são repetidos: o provedor entra em pausa longa;
  * limite de requisições (429): respeita Retry-After; erros temporários: novas tentativas limitadas + pausa;
  * limite de gastos mensal (US$) por provedor: bloqueia quando atingido ou quando a chamada poderia ultrapassá-lo;
  * requisição inválida (400/413) nunca é repetida automaticamente.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import database
import segredos

TIPOS = (("gemini", "Google Gemini"), ("groq", "GroqCloud"), ("openrouter", "OpenRouter"),
         ("ollama", "Ollama (local)"), ("openai", "OpenAI (ChatGPT)"), ("anthropic", "Claude — Anthropic"),
         ("deepseek", "DeepSeek"), ("nvidia", "NVIDIA Nemotron"), ("qwen", "Qwen"))
NOME_TIPO = dict(TIPOS)
MODALIDADES = (("gratuita", "Gratuita"), ("paga", "Paga"), ("local", "Local"))
NOME_MODALIDADE = dict(MODALIDADES)

PADROES = {
    "gemini": {"nome": "Google Gemini", "endpoint": "https://generativelanguage.googleapis.com/v1beta",
               "modelo": "gemini-2.5-flash", "modalidade": "gratuita", "prioridade": 1, "ativo": 1},
    "groq": {"nome": "GroqCloud", "endpoint": "https://api.groq.com/openai/v1",
             "modelo": "openai/gpt-oss-120b", "modalidade": "gratuita", "prioridade": 2, "ativo": 1},
    "openrouter": {"nome": "OpenRouter", "endpoint": "https://openrouter.ai/api/v1",
                   "modelo": "openai/gpt-oss-120b:free", "modalidade": "gratuita", "prioridade": 3, "ativo": 1},
    "ollama": {"nome": "Ollama (local)", "endpoint": "http://localhost:11434",
               "modelo": "llama3.1", "modalidade": "local", "prioridade": 4, "ativo": 0},
    "openai": {"nome": "OpenAI (ChatGPT)", "endpoint": "https://api.openai.com/v1",
               "modelo": "gpt-5.4-mini", "modalidade": "paga", "prioridade": 5, "ativo": 0},
    "anthropic": {"nome": "Claude — Anthropic", "endpoint": "https://api.anthropic.com",
                  "modelo": "claude-opus-5-5", "modalidade": "paga", "prioridade": 6, "ativo": 0,
                  "timeout": 180, "max_tokens": 16000, "custo_entrada_1m": "4", "custo_saida_1m": "20"},
    "deepseek": {"nome": "DeepSeek", "endpoint": "https://api.deepseek.com",
                 "modelo": "deepseek-flash", "modalidade": "paga", "prioridade": 7, "ativo": 0},
    "nvidia": {"nome": "NVIDIA Nemotron", "endpoint": "https://integrate.api.nvidia.com/v1",
               "modelo": "nvidia/nemotron-3.5-super-vl-120b-a12b", "modalidade": "gratuita", "prioridade": 0,
               "ativo": 1, "max_tokens": 16384},
    "qwen": {"nome": "Qwen", "endpoint": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
             "modelo": "qwen-plus", "modalidade": "paga", "prioridade": 9, "ativo": 0},
}
SEGREDO = {"gemini": "gemini", "groq": "groq", "openrouter": "openrouter", "openai": "openai", "ollama": None,
           "anthropic": "anthropic", "deepseek": "deepseek", "nvidia": "nvidia", "qwen": "qwen"}

#: Modelos oficiais da Anthropic (IDs da documentação) -> (rótulo, US$/1M entrada, US$/1M saída).
#: Os preços preenchem os campos de custo para a estimativa de gasto; o usuário pode ajustá-los.
MODELOS_CLAUDE = {
    "claude-haiku-5-5": ("Claude Haiku 5.5 — rápido e econômico", "0.10", "0.50"),
    "claude-sonnet-5-5": ("Claude Sonnet 5.5 — equilíbrio custo/qualidade", "2", "10"),
    "claude-opus-5-5": ("Claude Opus 5.5 — análise mais profunda", "4", "20"),
}

PAUSA_CREDITOS = timedelta(hours=12)     # créditos/cota esgotados: não insiste
PAUSA_LIMITE = timedelta(seconds=60)     # 429 sem Retry-After
PAUSA_TEMPORARIO = timedelta(minutes=5)  # 5xx / timeout depois das tentativas
FMT = "%Y-%m-%d %H:%M:%S"


class ErroProvedor(Exception):
    """categoria: auth | creditos | limite | modelo | temporario | resposta | config"""

    def __init__(self, categoria, mensagem, espera=None):
        super().__init__(mensagem)
        self.categoria, self.espera = categoria, espera


class SemIADisponivel(Exception):
    def __init__(self, tentativas):
        self.tentativas = tentativas
        resumo = "; ".join(f"{t['provedor']}: {t['motivo']}" for t in tentativas) or "nenhum provedor ativo"
        super().__init__("Parecer de IA indisponível — nenhum provedor respondeu. " + resumo)


@dataclass
class IAOffline(SemIADisponivel):
    """Sem acesso à internet: a IA em nuvem fica suspensa (sem alternar de provedor numa queda geral)."""

    def __init__(self, tentativas=None):
        self.tentativas = tentativas or []
        Exception.__init__(self, "Sem acesso à internet: a análise com IA em nuvem está suspensa. Os cálculos do "
                                 "motor Python e as funções locais continuam disponíveis.")


def _offline() -> bool:
    """Último diagnóstico global (sem acessar a rede)."""
    try:
        import conectividade
        return not conectividade.permite_rede()
    except Exception:  # noqa: BLE001
        return False


def _confirmar_offline() -> bool:
    try:
        import conectividade
        return conectividade.confirmar_offline()
    except Exception:  # noqa: BLE001
        return False


def _erro_de_rede(exc) -> bool:
    texto = str(exc)
    return exc.categoria == "temporario" and any(x in texto for x in ("sem conexão", "falha de rede",
                                                                         "tempo limite"))


@dataclass
class Provedor:
    id: int
    nome: str
    tipo: str
    endpoint: str
    modelo: str
    prioridade: int = 1
    ativo: bool = False
    modalidade: str = "gratuita"
    pago_autorizado: bool = False
    limite_tokens_mes: Optional[int] = None
    custo_entrada_1m: Optional[Decimal] = None
    custo_saida_1m: Optional[Decimal] = None
    timeout: int = 90
    max_tentativas: int = 2
    max_tokens: int = 8000
    indisponivel_ate: Optional[str] = None
    ultimo_erro: str = ""
    limite_custo_mes: Optional[Decimal] = None   # US$ por mês; None = sem limite de gastos

    @property
    def nuvem(self) -> bool:
        return self.tipo != "ollama"

    def chave(self):
        nome = SEGREDO.get(self.tipo)
        return segredos.obter(nome) if nome else None


@dataclass
class Resultado:
    dados: dict
    provedor: str
    modelo: str
    uso: dict = field(default_factory=dict)
    tentativas: list = field(default_factory=list)


# ==========================================================================
# Banco
# ==========================================================================

_local = threading.local()


def _con():
    """Conexão do SQLite válida na thread atual: a análise roda em segundo plano (Tkinter não trava) e o
    sqlite3 não permite usar a conexão da interface em outra thread."""
    if threading.current_thread() is threading.main_thread():
        return database.conexao()
    con = getattr(_local, "con", None)
    if con is None or getattr(_local, "caminho", None) != database.caminho_banco():
        con = sqlite3.connect(database.caminho_banco(), timeout=15)
        con.row_factory = sqlite3.Row
        _local.con, _local.caminho = con, database.caminho_banco()
    return con


def _dec(v):
    try:
        return None if v in (None, "") else Decimal(str(v))
    except Exception:  # noqa: BLE001
        return None


def _prov(r) -> Provedor:
    return Provedor(id=r["id"], nome=r["nome"], tipo=r["tipo"], endpoint=r["endpoint"], modelo=r["modelo"],
                    prioridade=r["prioridade"], ativo=bool(r["ativo"]), modalidade=r["modalidade"],
                    pago_autorizado=bool(r["pago_autorizado"]), limite_tokens_mes=r["limite_tokens_mes"],
                    custo_entrada_1m=_dec(r["custo_entrada_1m"]), custo_saida_1m=_dec(r["custo_saida_1m"]),
                    timeout=r["timeout"], max_tentativas=r["max_tentativas"], max_tokens=r["max_tokens"],
                    indisponivel_ate=r["indisponivel_ate"], ultimo_erro=r["ultimo_erro"] or "",
                    limite_custo_mes=_dec(r["limite_custo_mes"]) if "limite_custo_mes" in r.keys() else None)


def listar() -> list:
    return [_prov(r) for r in _con().execute("SELECT * FROM provedores_ia ORDER BY prioridade, id")]


def obter(pid) -> Optional[Provedor]:
    r = _con().execute("SELECT * FROM provedores_ia WHERE id = ?", (pid,)).fetchone()
    return _prov(r) if r else None


def validar(p: Provedor) -> list:
    erros = []
    if not p.nome.strip():
        erros.append("Informe o nome do provedor.")
    if p.tipo not in NOME_TIPO:
        erros.append("Tipo de provedor inválido.")
    if not p.endpoint.strip().lower().startswith(("https://", "http://localhost", "http://127.0.0.1")):
        erros.append("O endpoint deve usar https:// (ou http://localhost para o Ollama).")
    if not p.modelo.strip():
        erros.append("Informe o modelo.")
    if p.modalidade not in NOME_MODALIDADE:
        erros.append("Modalidade inválida.")
    if p.tipo == "ollama" and p.modalidade != "local":
        erros.append("O Ollama roda localmente: use a modalidade Local.")
    if p.tipo != "ollama" and p.modalidade == "local":
        erros.append("Somente o Ollama é local.")
    if p.tipo in ("deepseek", "nvidia", "qwen") and not p.endpoint.strip().lower().startswith("https://"):
        erros.append("O endpoint do provedor deve usar HTTPS.")
    if p.tipo in ("deepseek", "qwen") and p.modalidade != "paga":
        erros.append("Use a modalidade Paga para este provedor.")
    if p.tipo == "anthropic" and p.modalidade != "paga":
        erros.append("A API do Claude (Anthropic) é paga por uso: use a modalidade Paga.")
    if p.tipo == "anthropic" and not p.endpoint.strip().lower().startswith("https://"):
        erros.append("O endpoint da Anthropic deve usar https://.")
    if p.limite_custo_mes is not None and p.limite_custo_mes < 0:
        erros.append("Limite de gastos não pode ser negativo.")
    if p.limite_custo_mes is not None and (p.custo_entrada_1m is None or p.custo_saida_1m is None):
        erros.append("Para usar o limite de gastos, informe os custos por milhão de tokens (entrada e saída).")
    if p.tipo == "openrouter" and p.modalidade == "gratuita" and not p.modelo.strip().endswith(":free"):
        erros.append("No OpenRouter em modo gratuito o modelo deve terminar em \":free\" (modelos pagos bloqueados).")
    if not (5 <= int(p.timeout) <= 600):
        erros.append("Timeout entre 5 e 600 segundos.")
    if not (1 <= int(p.max_tentativas) <= 5):
        erros.append("Máximo de tentativas entre 1 e 5.")
    if p.limite_tokens_mes is not None and p.limite_tokens_mes < 0:
        erros.append("Limite de consumo não pode ser negativo.")
    return erros


def salvar(p: Provedor) -> int:
    erros = validar(p)
    if erros:
        raise ValueError("\n".join(erros))
    if p.modalidade != "paga":
        p.pago_autorizado = False
    vals = (p.nome.strip(), p.tipo, p.endpoint.strip().rstrip("/"), p.modelo.strip(), int(p.prioridade),
            1 if p.ativo else 0, p.modalidade, 1 if p.pago_autorizado else 0, p.limite_tokens_mes,
            None if p.custo_entrada_1m is None else str(p.custo_entrada_1m),
            None if p.custo_saida_1m is None else str(p.custo_saida_1m), int(p.timeout), int(p.max_tentativas),
            int(p.max_tokens), None if p.limite_custo_mes is None else str(p.limite_custo_mes))
    con = _con()
    with con:
        if p.id:
            con.execute("UPDATE provedores_ia SET nome=?, tipo=?, endpoint=?, modelo=?, prioridade=?, ativo=?, "
                        "modalidade=?, pago_autorizado=?, limite_tokens_mes=?, custo_entrada_1m=?, custo_saida_1m=?, "
                        "timeout=?, max_tentativas=?, max_tokens=?, limite_custo_mes=?, indisponivel_ate=NULL WHERE id=?", vals + (p.id,))
            return p.id
        return con.execute("INSERT INTO provedores_ia (nome, tipo, endpoint, modelo, prioridade, ativo, modalidade, "
                           "pago_autorizado, limite_tokens_mes, custo_entrada_1m, custo_saida_1m, timeout, "
                           "max_tentativas, max_tokens, limite_custo_mes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           vals).lastrowid


def excluir(pid):
    con = _con()
    with con:
        con.execute("DELETE FROM provedores_ia WHERE id = ?", (pid,))


def mover(pid, delta: int):
    """Sobe (-1) ou desce (+1) o provedor na ordem de prioridade."""
    lista = listar()
    ids = [p.id for p in lista]
    i = ids.index(pid)
    j = max(0, min(len(ids) - 1, i + delta))
    ids[i], ids[j] = ids[j], ids[i]
    con = _con()
    with con:
        for n, x in enumerate(ids, start=1):
            con.execute("UPDATE provedores_ia SET prioridade = ? WHERE id = ?", (n, x))


def nuvem_autorizada() -> bool:
    r = _con().execute("SELECT valor FROM configuracoes WHERE chave = 'ia_nuvem_autorizada'").fetchone()
    return bool(r) and r[0] == "1"


def autorizar_nuvem(sim: bool):
    database.salvar_config("ia_nuvem_autorizada", "1" if sim else "0")


def _pausar(p: Provedor, ate: Optional[datetime], erro: str):
    con = _con()
    with con:
        con.execute("UPDATE provedores_ia SET indisponivel_ate = ?, ultimo_erro = ? WHERE id = ?",
                    (ate.strftime(FMT) if ate else None, erro[:300], p.id))


def liberar(pid):
    con = _con()
    with con:
        con.execute("UPDATE provedores_ia SET indisponivel_ate = NULL, ultimo_erro = '' WHERE id = ?", (pid,))


def tokens_mes(p: Provedor) -> int:
    r = _con().execute(
        "SELECT COALESCE(SUM(tokens_total), 0) FROM uso_ia WHERE provedor = ? AND modelo = ? "
        "AND strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')", (p.nome, p.modelo)).fetchone()
    return int(r[0] or 0)


def custo_mes(p: Provedor) -> Decimal:
    """Gasto estimado (US$) do provedor no mês corrente, somado do registro de chamadas."""
    total = Decimal(0)
    for (c,) in _con().execute(
            "SELECT custo_estimado FROM uso_ia WHERE provedor = ? AND custo_estimado IS NOT NULL "
            "AND strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')", (p.nome,)):
        total += _dec(c) or 0
    return total


def custo_maximo_chamada(p: Provedor, payload, instrucoes) -> Optional[Decimal]:
    """Pior caso de uma chamada: entrada estimada (~3 caracteres por token) + todo o limite de saída."""
    texto = (instrucoes or "") + json.dumps(payload, ensure_ascii=False, default=str)
    return custo_estimado(p, {"entrada": len(texto) // 3 + 500, "saida": int(p.max_tokens)})


def registrar(lic_id, p: Provedor, uso: dict, sucesso: bool, motivo: str, tempo_ms: int):
    custo = custo_estimado(p, uso)
    con = _con()
    with con:
        con.execute("INSERT INTO uso_ia (licitacao_id, modelo, tokens_entrada, tokens_saida, tokens_total, provedor, "
                    "sucesso, motivo, tempo_ms, custo_estimado) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (lic_id, p.modelo, uso.get("entrada", 0), uso.get("saida", 0), uso.get("total", 0), p.nome,
                     1 if sucesso else 0, motivo[:300], tempo_ms, None if custo is None else str(custo)))


def custo_estimado(p: Provedor, uso: dict) -> Optional[Decimal]:
    if p.modalidade in ("gratuita", "local"):
        return Decimal("0")
    if p.custo_entrada_1m is None or p.custo_saida_1m is None:
        return None
    milhao = Decimal(1_000_000)
    return ((Decimal(uso.get("entrada", 0)) * p.custo_entrada_1m + Decimal(uso.get("saida", 0)) * p.custo_saida_1m)
            / milhao).quantize(Decimal("0.000001"))


def historico(limite=200) -> list:
    return [dict(r) for r in _con().execute(
        "SELECT data, provedor, modelo, tokens_entrada, tokens_saida, custo_estimado, tempo_ms, sucesso, motivo "
        "FROM uso_ia ORDER BY id DESC LIMIT ?", (limite,))]


# ==========================================================================
# Elegibilidade e ordem
# ==========================================================================

def pendencia_configuracao(p: Provedor) -> Optional[str]:
    """Motivos que exigem ajuste do usuário, sem considerar limites temporários."""
    if not p.ativo:
        return "inativo"
    if p.nuvem and not nuvem_autorizada():
        return "envio de dados para IA em nuvem não autorizado"
    if p.nuvem and not p.chave():
        return "chave de API não configurada"
    if p.modalidade == "paga" and not p.pago_autorizado:
        return "modelo pago sem autorização prévia"
    if p.tipo == "openrouter" and p.modalidade == "gratuita" and not p.modelo.endswith(":free"):
        return "modelo pago bloqueado no modo gratuito do OpenRouter"
    return None


def elegibilidade(p: Provedor, agora: datetime = None) -> Optional[str]:
    """None = pode ser usado; senão o motivo (texto) de não usar."""
    motivo = pendencia_configuracao(p)
    if motivo:
        return motivo
    agora = agora or datetime.now()
    if p.indisponivel_ate:
        try:
            ate = datetime.strptime(p.indisponivel_ate, FMT)
        except ValueError:
            ate = None
        if ate and ate > agora:
            return f"em pausa até {ate.strftime('%d/%m %H:%M')} ({p.ultimo_erro or 'falha anterior'})"
    if p.limite_tokens_mes and tokens_mes(p) >= p.limite_tokens_mes:
        return "limite mensal de tokens atingido"
    if p.limite_custo_mes is not None and p.modalidade == "paga":
        gasto = custo_mes(p)
        if gasto >= p.limite_custo_mes:
            return f"limite de gastos do mês atingido (US$ {gasto:.4f} de US$ {p.limite_custo_mes})"
    return None


def provedor_padrao() -> Optional[int]:
    valor = database.obter_config("ia_provedor_padrao")
    return int(valor) if str(valor).isdecimal() else None


def definir_provedor_padrao(provedor_id: Optional[int]) -> None:
    if provedor_id is not None and obter(provedor_id) is None:
        raise ValueError("Selecione um provedor existente.")
    database.salvar_config("ia_provedor_padrao", "" if provedor_id is None else str(provedor_id))


def ordenados(lista=None, *, preferido=None) -> list:
    lista = listar() if lista is None else lista
    padrao = provedor_padrao()
    return sorted(lista, key=lambda p: (p.id != padrao, p.id != preferido,
                                        p.modalidade == "paga", p.prioridade, p.id))


# ==========================================================================
# HTTP
# ==========================================================================

def _http(metodo, url, corpo=None, cabecalhos=None, timeout=60):
    """Retorna o JSON. Lança ErroProvedor já classificado. Substituível nos testes."""
    dados = None if corpo is None else json.dumps(corpo).encode("utf-8")
    req = urllib.request.Request(url, data=dados, method=metodo)
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "AtivaLICITEI/2")
    if dados is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (cabecalhos or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (endpoints configurados)
            texto = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        try:
            corpo_erro = exc.read().decode("utf-8", "replace")[:2000]
        except Exception:  # noqa: BLE001
            corpo_erro = ""
        raise classificar(exc.code, corpo_erro, exc.headers.get("Retry-After") if exc.headers else None) from None
    except TimeoutError:
        raise ErroProvedor("temporario", "tempo limite esgotado") from None
    except urllib.error.URLError as exc:
        motivo = getattr(exc, "reason", exc)
        if isinstance(motivo, TimeoutError) or "timed out" in str(motivo):
            raise ErroProvedor("temporario", "tempo limite esgotado") from None
        raise ErroProvedor("temporario", f"sem conexão ({motivo})") from None
    except OSError as exc:
        raise ErroProvedor("temporario", f"falha de rede ({exc})") from None
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        raise ErroProvedor("resposta", "resposta HTTP não é JSON") from None


def classificar(status: int, corpo: str = "", retry_after=None) -> ErroProvedor:
    baixo = (corpo or "").lower()
    espera = None
    try:
        espera = int(float(retry_after)) if retry_after else None
    except (TypeError, ValueError):
        espera = None
    sem_credito = any(x in baixo for x in ("insufficient_quota", "insufficient credits", "credit", "billing",
                                            "exceeded your current quota", "quota exceeded", "limit_source"))
    por_minuto = any(x in baixo for x in ("per minute", "perminute", "per_minute", "rate limit", "rate_limit"))
    if status == 429 and por_minuto:
        return ErroProvedor("limite", "limite de requisições por minuto atingido (HTTP 429)", espera)
    if status == 402 or (status in (403, 429) and sem_credito):
        return ErroProvedor("creditos", f"créditos/cota esgotados (HTTP {status})")
    if status in (401, 403):
        return ErroProvedor("auth", f"chave recusada ou sem permissão (HTTP {status})")
    if status == 429:
        return ErroProvedor("limite", "limite de requisições atingido (HTTP 429)", espera)
    if status == 404 or (status == 400 and "model" in baixo):
        return ErroProvedor("modelo", f"modelo indisponível ou não encontrado (HTTP {status})")
    if status == 408 or status >= 500:
        return ErroProvedor("temporario", f"serviço indisponível (HTTP {status})", espera)
    return ErroProvedor("config", f"requisição recusada (HTTP {status})")


# ==========================================================================
# Adaptadores (mesmas instruções e mesmo esquema para todos)
# ==========================================================================

def _instrucoes_json(instrucoes, esquema):
    return (instrucoes + "\n\nFORMATO DA RESPOSTA: responda SOMENTE com um objeto JSON válido (sem markdown, sem "
            "texto fora do JSON) que siga exatamente este JSON Schema:\n" + json.dumps(esquema, ensure_ascii=False))


def _mensagem(payload):
    return "Analise os dados desta licitação (JSON) e emita o parecer:\n" + json.dumps(payload, ensure_ascii=False)


def _chamar_openai(p, chave, payload, instrucoes, esquema):
    d = _http("POST", f"{p.endpoint}/responses", {
        "model": p.modelo, "instructions": instrucoes, "input": [{"role": "user", "content": _mensagem(payload)}],
        "text": {"format": {"type": "json_schema", "name": "parecer_licitacao", "schema": esquema, "strict": True}},
        "max_output_tokens": p.max_tokens, "store": False}, {"Authorization": f"Bearer {chave}"}, p.timeout)
    if d.get("status") == "incomplete":
        raise ErroProvedor("resposta", "resposta interrompida pelo limite de tokens")
    texto = "".join(c.get("text", "") for o in d.get("output", []) if o.get("type") == "message"
                    for c in o.get("content", []) if c.get("type") == "output_text")
    u = d.get("usage") or {}
    return texto, {"entrada": u.get("input_tokens", 0), "saida": u.get("output_tokens", 0)}


def _chamar_chat(p, chave, payload, instrucoes, esquema):
    """Provedores compatíveis com Chat Completions."""
    cab = {"Authorization": f"Bearer {chave}"}
    if p.tipo == "openrouter":
        cab.update({"X-Title": "AtivaLICITEI"})
    corpo = {
        "model": p.modelo, "temperature": 0.2, "max_tokens": p.max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": _instrucoes_json(instrucoes, esquema)},
                     {"role": "user", "content": _mensagem(payload)}]}
    if p.tipo == "deepseek":
        corpo["thinking"] = {"type": "disabled"}
    elif p.tipo == "qwen":
        corpo["enable_thinking"] = False
    elif p.tipo == "nvidia":
        # O formato JSON é pedido no prompt e validado no fluxo comum.
        corpo.pop("response_format")
        if p.modelo == PADROES["nvidia"]["modelo"]:
            corpo["chat_template_kwargs"] = {"enable_thinking": False}
    d = _http("POST", f"{p.endpoint.rstrip('/')}/chat/completions", corpo, cab, p.timeout)
    if d.get("error"):
        e = d["error"]
        raise classificar(int(e.get("code") or 500) if str(e.get("code", "")).isdigit() else 500, json.dumps(e))
    esc = (d.get("choices") or [{}])[0]
    if esc.get("finish_reason") == "length":
        raise ErroProvedor("resposta", "resposta interrompida pelo limite de tokens")
    u = d.get("usage") or {}
    return (esc.get("message") or {}).get("content") or "", {"entrada": u.get("prompt_tokens", 0),
                                                             "saida": u.get("completion_tokens", 0)}


def _chamar_gemini(p, chave, payload, instrucoes, esquema):
    d = _http("POST", f"{p.endpoint}/models/{p.modelo}:generateContent", {
        "systemInstruction": {"parts": [{"text": _instrucoes_json(instrucoes, esquema)}]},
        "contents": [{"role": "user", "parts": [{"text": _mensagem(payload)}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2,
                             "maxOutputTokens": p.max_tokens}}, {"x-goog-api-key": chave}, p.timeout)
    if (d.get("promptFeedback") or {}).get("blockReason"):
        raise ErroProvedor("resposta", "solicitação bloqueada pelo filtro do Gemini")
    cand = (d.get("candidates") or [{}])[0]
    if cand.get("finishReason") == "MAX_TOKENS":
        raise ErroProvedor("resposta", "resposta interrompida pelo limite de tokens")
    texto = "".join(x.get("text", "") for x in (cand.get("content") or {}).get("parts", []))
    u = d.get("usageMetadata") or {}
    return texto, {"entrada": u.get("promptTokenCount", 0), "saida": u.get("candidatesTokenCount", 0)}


def _chamar_ollama(p, chave, payload, instrucoes, esquema):
    d = _http("POST", f"{p.endpoint}/api/chat", {
        "model": p.modelo, "stream": False, "format": esquema, "options": {"temperature": 0.2, "num_predict": p.max_tokens},
        "messages": [{"role": "system", "content": _instrucoes_json(instrucoes, esquema)},
                     {"role": "user", "content": _mensagem(payload)}]}, None, p.timeout)
    if d.get("error"):
        raise ErroProvedor("modelo", str(d["error"])[:200])
    return (d.get("message") or {}).get("content") or "", {"entrada": d.get("prompt_eval_count", 0),
                                                           "saida": d.get("eval_count", 0)}


# --------------------------------------------------------------------------
# Claude — Anthropic (SDK oficial "anthropic"; sem Claude Code CLI; nenhuma ferramenta é oferecida ao modelo,
# então ele não executa comandos, não altera arquivos e não dá lances: só devolve o parecer em JSON)
# --------------------------------------------------------------------------

def _cliente_anthropic(chave, endpoint, timeout):
    """Cria o cliente do SDK. Substituível nos testes. Sem novas tentativas no SDK: quem decide repetir
    (só erros temporários, com limite) é o executar()."""
    try:
        import anthropic
    except ImportError:
        raise ErroProvedor("config", "biblioteca \"anthropic\" não instalada — execute instalar.bat") from None
    return anthropic.Anthropic(api_key=chave, base_url=endpoint or None, timeout=float(timeout), max_retries=0)


#: nomes de exceções do SDK que indicam créditos/limite de gastos da conta (não adianta repetir)
_ERROS_CREDITO = ("PaymentRequired", "SpendLimit", "Billing", "OrganizationOnHold", "RampLimitExceeded")


def _erro_anthropic(exc) -> ErroProvedor:
    """Converte exceções do SDK em ErroProvedor (mensagem sem chave nem conteúdo enviado)."""
    nome = type(exc).__name__
    if nome == "APITimeoutError":
        return ErroProvedor("temporario", "tempo limite esgotado")
    if nome == "APIConnectionError":
        return ErroProvedor("temporario", "sem conexão com a API da Anthropic")
    status = getattr(exc, "status_code", None)
    if status is None:
        return ErroProvedor("resposta", f"falha no SDK da Anthropic ({nome})")
    tipo, msg = "", ""
    corpo = getattr(exc, "body", None)
    if isinstance(corpo, dict):
        e = corpo.get("error") if isinstance(corpo.get("error"), dict) else corpo
        tipo, msg = str(e.get("type") or ""), str(e.get("message") or "")
    tipo = tipo or str(getattr(exc, "type", "") or "")
    baixo = (tipo + " " + msg).lower()
    if any(x in nome for x in _ERROS_CREDITO) or status == 402 or "billing" in baixo \
            or "credit balance" in baixo or "spend limit" in baixo:
        detalhe = (": " + msg[:200]) if msg else ""
        return ErroProvedor("creditos", f"créditos ou limite de gastos da conta Anthropic esgotados (HTTP {status})"
                                        f"{detalhe}")
    if status == 413:
        return ErroProvedor("config", "solicitação grande demais para a API (HTTP 413)")
    if status == 529 or tipo == "overloaded_error":
        return ErroProvedor("temporario", "API da Anthropic sobrecarregada (HTTP 529)")
    if status == 429:
        cab = getattr(getattr(exc, "response", None), "headers", None) or {}
        try:
            retry = cab.get("retry-after")
        except Exception:  # noqa: BLE001
            retry = None
        return classificar(429, "rate_limit", retry)
    if status == 400:
        if "model" in baixo:
            return ErroProvedor("modelo", "modelo inválido ou indisponível para esta conta (HTTP 400)")
        detalhe = (": " + msg[:160]) if msg else ""
        return ErroProvedor("config", f"requisição recusada pela API (HTTP 400){detalhe}")
    return classificar(status, baixo)


def _chamar_anthropic(p, chave, payload, instrucoes, esquema):
    cliente = _cliente_anthropic(chave, p.endpoint, p.timeout)
    try:
        # streaming + get_final_message: evita estouro de tempo em respostas longas
        with cliente.messages.stream(
                model=p.modelo, max_tokens=int(p.max_tokens), system=instrucoes,
                messages=[{"role": "user", "content": _mensagem(payload)}],
                output_config={"format": {"type": "json_schema", "schema": esquema}}) as fluxo:
            msg = fluxo.get_final_message()
    except ErroProvedor:
        raise
    except Exception as exc:  # noqa: BLE001 - exceções do SDK/httpx
        raise _erro_anthropic(exc) from None
    if msg.stop_reason == "refusal":
        raise ErroProvedor("resposta", "o Claude recusou a solicitação (refusal)")
    if msg.stop_reason == "max_tokens":
        raise ErroProvedor("resposta", "resposta interrompida pelo limite de tokens")
    texto = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    u = msg.usage
    entrada = int(getattr(u, "input_tokens", 0) or 0) + int(getattr(u, "cache_creation_input_tokens", 0) or 0) \
        + int(getattr(u, "cache_read_input_tokens", 0) or 0)
    return texto, {"entrada": entrada, "saida": int(getattr(u, "output_tokens", 0) or 0)}


ADAPTADORES = {"openai": _chamar_openai, "groq": _chamar_chat, "openrouter": _chamar_chat,
               "gemini": _chamar_gemini, "ollama": _chamar_ollama, "anthropic": _chamar_anthropic,
               "deepseek": _chamar_chat, "nvidia": _chamar_chat, "qwen": _chamar_chat}


def _extrair_json(texto: str) -> dict:
    t = (texto or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("{"):] if "{" in t else t
    ini, fim = t.find("{"), t.rfind("}")
    if ini < 0 or fim < ini:
        raise ErroProvedor("resposta", "a IA não retornou JSON")
    try:
        d = json.loads(t[ini:fim + 1])
    except json.JSONDecodeError:
        raise ErroProvedor("resposta", "a IA retornou JSON inválido") from None
    if not isinstance(d, dict):
        raise ErroProvedor("resposta", "a IA retornou JSON inválido")
    return d


def consultar_saldo_openrouter(p: Provedor) -> dict:
    """GET /key (oficial): créditos restantes, uso e se a conta é gratuita."""
    chave = p.chave()
    if not chave:
        raise ErroProvedor("config", "chave do OpenRouter não configurada")
    return (_http("GET", f"{p.endpoint}/key", None, {"Authorization": f"Bearer {chave}"}, 20) or {}).get("data") or {}


# ==========================================================================
# Execução com alternância automática
# ==========================================================================

_dormir = time.sleep   # substituível nos testes


def chamar(p: Provedor, payload, instrucoes, esquema, validar_fn=None):
    """Uma chamada ao provedor (sem alternância). Retorna (dados, uso)."""
    chave = p.chave() if p.nuvem else None
    texto, uso = ADAPTADORES[p.tipo](p, chave, payload, instrucoes, esquema)
    uso["total"] = int(uso.get("entrada") or 0) + int(uso.get("saida") or 0)
    dados = _extrair_json(texto)
    if validar_fn:
        try:
            validar_fn(dados)
        except Exception as exc:  # noqa: BLE001
            raise ErroProvedor("resposta", f"resposta fora do formato: {exc}") from None
    return dados, uso


def _payload_emitente(payload, provedor, emitente):
    if not emitente:
        return payload
    try:
        host = urlsplit(provedor.endpoint).hostname
    except ValueError:
        host = None
    local = (not provedor.nuvem and host in {"localhost", "127.0.0.1", "::1"}
             and (not urllib.request.getproxies() or urllib.request.proxy_bypass(host)))
    autorizado = database.obter_config("emitente_ia_nuvem", "0") == "1" and nuvem_autorizada()
    dados = emitente if local or autorizado else {k: emitente[k] for k in ("municipio", "uf") if k in emitente}
    return {**payload, "emitente_DADOS": dados} if dados else payload


def executar(payload, instrucoes, esquema, validar_fn=None, lic_id=None, progresso=None, preferido=None, *, emitente=None) -> Resultado:
    """Percorre os provedores na ordem até obter uma resposta válida. preferido = id do provedor a tentar primeiro
    (as mesmas regras de elegibilidade e autorização valem para ele)."""
    tentativas = []
    agora = datetime.now()

    def avisar(txt):
        if progresso:
            try:
                progresso(txt)
            except Exception:  # noqa: BLE001
                pass

    fila = ordenados(preferido=int(preferido) if preferido else None)
    offline = _offline()
    for p in fila:
        if offline and p.nuvem:
            if p.ativo:
                tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": "suspenso: sem acesso à internet"})
            continue
        motivo = elegibilidade(p, agora)
        if motivo:
            if p.ativo:
                tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": f"ignorado: {motivo}"})
            continue
        dados_envio = _payload_emitente(payload, p, emitente)
        if p.limite_custo_mes is not None and p.modalidade == "paga":
            maximo = custo_maximo_chamada(p, dados_envio, instrucoes)
            if maximo is not None and custo_mes(p) + maximo > p.limite_custo_mes:
                tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": (
                    f"ignorado: esta análise poderia ultrapassar o limite de gastos do mês (até US$ {maximo:.4f})")})
                continue
        if p.tipo == "openrouter" and p.modalidade == "paga":
            try:
                saldo = consultar_saldo_openrouter(p)
                rest = saldo.get("limit_remaining")
                if rest is not None and float(rest) <= 0:
                    _pausar(p, datetime.now() + PAUSA_CREDITOS, "créditos esgotados (consulta /key)")
                    tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": "créditos esgotados"})
                    continue
            except ErroProvedor:
                pass  # consulta opcional: segue para a chamada
        for n in range(1, max(1, p.max_tentativas) + 1):
            avisar(f"Consultando {p.nome} ({p.modelo})" + (f" — tentativa {n}" if n > 1 else "") + "…")
            t0 = time.monotonic()
            try:
                dados, uso = chamar(p, dados_envio, instrucoes, esquema, validar_fn)
            except ErroProvedor as exc:
                ms = int((time.monotonic() - t0) * 1000)
                registrar(lic_id, p, {}, False, f"{exc.categoria}: {exc}", ms)
                if p.nuvem and _erro_de_rede(exc) and _confirmar_offline():
                    # queda geral da internet: não pausa o provedor nem alterna para outro
                    tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": "sem acesso à internet"})
                    raise IAOffline(tentativas)
                if exc.categoria == "temporario" and n < p.max_tentativas:
                    _dormir(min(2 ** (n - 1), 8))
                    continue
                if exc.categoria == "creditos":
                    _pausar(p, datetime.now() + PAUSA_CREDITOS, str(exc))
                elif exc.categoria == "limite":
                    _pausar(p, datetime.now() + (timedelta(seconds=exc.espera) if exc.espera else PAUSA_LIMITE),
                            str(exc))
                elif exc.categoria == "temporario":
                    _pausar(p, datetime.now() + PAUSA_TEMPORARIO, str(exc))
                else:
                    _pausar(p, None, str(exc))
                tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": str(exc)})
                break
            ms = int((time.monotonic() - t0) * 1000)
            registrar(lic_id, p, uso, True, "ok" if not tentativas else
                      "alternância: " + "; ".join(f"{t['provedor']} ({t['motivo']})" for t in tentativas), ms)
            if p.ultimo_erro:
                liberar(p.id)
            tentativas.append({"provedor": p.nome, "modelo": p.modelo, "motivo": "resposta válida"})
            return Resultado(dados, p.nome, p.modelo, uso, tentativas)
    falhas = [t for t in tentativas if t["motivo"] != "resposta válida"]
    if offline and not any(not p.nuvem and p.ativo for p in fila):
        raise IAOffline(falhas)
    raise SemIADisponivel(falhas)


def testar(p: Provedor) -> str:
    """Teste rápido de conexão (sem dados de licitação)."""
    esquema = {"type": "object", "additionalProperties": False, "required": ["ok"],
               "properties": {"ok": {"type": "boolean"}}}
    # o Claude raciocina antes de responder (thinking adaptativo): precisa de margem maior de tokens no teste
    q = Provedor(**{**p.__dict__, "max_tokens": 1024 if p.tipo == "anthropic" else 200, "timeout": min(p.timeout, 60)})
    t0 = time.monotonic()
    dados, uso = chamar(q, {"teste": "conexão"}, "Responda apenas {\"ok\": true}.", esquema)
    ms = int((time.monotonic() - t0) * 1000)
    registrar(None, p, uso, True, "teste de conexão", ms)
    return f"{p.nome} respondeu em {ms / 1000:.1f} s ({uso.get('total', 0)} tokens)."


def resumo_uso() -> dict:
    con = _con()
    r = con.execute("SELECT COUNT(*), COALESCE(SUM(tokens_total),0), COALESCE(SUM(sucesso),0) FROM uso_ia "
                    "WHERE strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')").fetchone()
    custo = Decimal(0)
    for (c,) in con.execute("SELECT custo_estimado FROM uso_ia WHERE custo_estimado IS NOT NULL AND "
                            "strftime('%Y-%m', data) = strftime('%Y-%m', 'now', 'localtime')"):
        custo += _dec(c) or 0
    return {"chamadas_mes": r[0], "tokens_mes": r[1], "sucessos_mes": r[2], "custo_mes": custo}
