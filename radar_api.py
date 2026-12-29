"""
Radar Licitei — motor de consulta das APIs oficiais (sem interface gráfica).

Fontes (somente APIs oficiais; nenhum scraping):
  * IBGE ............ https://servicodados.ibge.gov.br/api/v1/localidades
  * PNCP consulta ... https://pncp.gov.br/api/consulta/v1/contratacoes/proposta | /publicacao
  * PNCP integração . https://pncp.gov.br/pncp-api/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens | /arquivos
  * Compras.gov.br .. https://dadosabertos.compras.gov.br/modulo-contratacoes/1_consultarContratacoes_PNCP_14133

Regras do cliente HTTP:
  * requests.Session, HTTPS com verificação de certificado (padrão do requests — nunca desligada);
  * tempo limite configurável (30 s);
  * até 3 novas tentativas, com espera de 2, 4 e 8 s, para HTTP 500/502/503/504, tempo esgotado e falha de conexão;
  * 400 e 422 nunca são repetidos (erro de parâmetro); 204 = sem resultados; JSON é validado;
  * cancelamento a qualquer momento por threading.Event (inclusive durante as esperas).

Este módulo não toca no banco de dados: devolve dicionários normalizados. A gravação é feita por radar_dados
na thread da interface.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from decimal import Decimal, InvalidOperation
from typing import Callable, Iterable, Optional
from urllib.parse import unquote, urlsplit

try:
    import requests
except ImportError:  # pragma: no cover - instalar.bat instala o requests
    requests = None

IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades"
PNCP_CONSULTA = "https://pncp.gov.br/api/consulta"
PNCP_API = "https://pncp.gov.br/pncp-api/v1"
PNCP_PORTAL = "https://pncp.gov.br/app/editais"
COMPRAS = "https://dadosabertos.compras.gov.br/modulo-contratacoes/1_consultarContratacoes_PNCP_14133"
COMPRAS_ITENS_ID = "https://dadosabertos.compras.gov.br/modulo-contratacoes/2.1_consultarItensContratacoes_PNCP_14133_Id"

AGENTE = "AtivaLICITEI-RadarLicitei/2.3 (+uso interno; consulta a dados abertos)"
STATUS_REPETIR = (500, 502, 503, 504)
STATUS_NAO_REPETIR = (400, 422)
ESPERAS = (2, 4, 8)  # segundos entre as novas tentativas

# Tabela oficial de modalidades do PNCP (GET https://pncp.gov.br/api/pncp/v1/modalidades, consultada em 12/2026)
MODALIDADES_PNCP = {
    1: "Leilão - Eletrônico", 2: "Diálogo Competitivo", 3: "Concurso", 4: "Concorrência - Eletrônica",
    5: "Concorrência - Presencial", 6: "Pregão - Eletrônico", 7: "Pregão - Presencial", 8: "Dispensa",
    9: "Inexigibilidade", 10: "Manifestação de Interesse", 11: "Pré-qualificação", 12: "Credenciamento",
    13: "Leilão - Presencial", 14: "Inaplicabilidade da Licitação", 15: "Chamada pública",
    16: "Concorrência - Eletrônica Internacional", 17: "Concorrência - Presencial Internacional",
    18: "Pregão - Eletrônico Internacional", 19: "Pregão - Presencial Internacional",
    20: "Diálogo Competitivo Internacional",
}
# Compras.gov.br usa códigos próprios em "codigoModalidade" (a resposta traz também "modalidadeIdPncp").
# Correspondência observada nas respostas reais da API (12/2026):
COMPRAS_PARA_PNCP = {3: 4, 5: 6, 6: 8, 7: 9}
CODIGOS_COMPRAS = tuple(range(1, 9))  # códigos aceitos pelo parâmetro obrigatório codigoModalidade

SITUACOES_PNCP = {1: "Divulgada no PNCP", 2: "Revogada", 3: "Anulada", 4: "Suspensa"}
ABERTA, ENCERRADA, SEM_PRAZO = "Aberta", "Encerrada", "Sem prazo informado"

EXTENSOES_PERMITIDAS = {".pdf", ".doc", ".docx", ".rtf", ".odt", ".txt", ".xls", ".xlsx", ".ods", ".csv",
                        ".zip", ".rar", ".7z", ".jpg", ".jpeg", ".png", ".xml", ".html", ".htm"}
ASSINATURAS = {  # validação do conteúdo pelo cabeçalho do arquivo
    ".pdf": (b"%PDF",), ".zip": (b"PK",), ".docx": (b"PK",), ".xlsx": (b"PK",), ".odt": (b"PK",),
    ".ods": (b"PK",), ".rtf": (b"{\\rtf",), ".doc": (b"\xd0\xcf\x11\xe0",), ".xls": (b"\xd0\xcf\x11\xe0",),
    ".rar": (b"Rar!",), ".7z": (b"7z\xbc\xaf",), ".png": (b"\x89PNG",), ".jpg": (b"\xff\xd8",),
    ".jpeg": (b"\xff\xd8",),
}
PROIBIDOS = (b"MZ", b"\x7fELF")  # executáveis nunca são gravados


# ==========================================================================
# Erros
# ==========================================================================

class Cancelado(Exception):
    """Consulta interrompida pelo usuário. `parcial` guarda os registros já lidos na paginação interrompida."""

    def __init__(self, *a, parcial=None):
        super().__init__(*a)
        self.parcial = parcial or []


class ErroAPI(Exception):
    def __init__(self, mensagem, status=None, url="", repetivel=False):
        super().__init__(mensagem)
        self.status = status
        self.url = url
        self.repetivel = repetivel


class ErroArquivo(Exception):
    """Documento recusado pela validação (tipo, tamanho ou nome)."""


# ==========================================================================
# Cliente HTTP
# ==========================================================================

class ClienteHTTP:
    _bloqueios = {}
    _trava_bloqueios = threading.Lock()

    def __init__(self, cancelar: Optional[threading.Event] = None, timeout=30, sessao=None, dormir=None,
                 registrar: Optional[Callable] = None):
        self._sessao_propria = sessao is None
        if sessao is None:
            if requests is None:
                raise ErroAPI("A biblioteca 'requests' não está instalada. Execute instalar.bat.")
            sessao = requests.Session()
            sessao.headers.update({"User-Agent": AGENTE, "Accept": "application/json"})
        self.sessao = sessao
        self.cancelar = cancelar or threading.Event()
        self.timeout = timeout
        self._dormir = dormir
        self.registrar = registrar or (lambda **k: None)
        self.requisicoes = 0
        self.intervalo = 0.0  # pausa mínima entre requisições (evita o bloqueio por excesso no PNCP)
        self._ultima = 0.0
        self.logs = []  # gravados no banco pela thread da interface

    def clonar(self) -> "ClienteHTTP":
        """Cliente para outra thread (sessão própria; mesmo sinal de cancelamento)."""
        c = ClienteHTTP(self.cancelar, self.timeout, None if self._sessao_propria else self.sessao, self._dormir,
                        self.registrar)
        c.intervalo = self.intervalo
        return c

    # ----------------------------------------------------------------- base
    def verificar(self):
        if self.cancelar.is_set():
            raise Cancelado()

    def esperar(self, segundos):
        if self._dormir:
            self._dormir(segundos)
            self.verificar()
        elif self.cancelar.wait(segundos):
            raise Cancelado()

    def _log(self, nivel, origem, mensagem, url="", status=None, ms=None):
        item = {"nivel": nivel, "origem": origem, "mensagem": mensagem[:500], "url": url[:500],
                "status_http": status, "duracao_ms": ms}
        self.logs.append(item)
        self.registrar(**item)

    def _excecoes_rede(self):
        if requests is None:
            return (ConnectionError, TimeoutError, OSError)
        return (requests.exceptions.Timeout, requests.exceptions.ConnectionError)

    def get(self, url, params=None, origem="api", stream=False, aceitar=(200,)):
        """GET com novas tentativas controladas. Devolve o objeto de resposta (status em `aceitar` ou 204)."""
        ultimo = None
        host = urlsplit(url).netloc
        for tentativa in range(len(ESPERAS) + 1):
            self.verificar()
            if self._sessao_propria:
                with self._trava_bloqueios:
                    restante = self._bloqueios.get(host, 0) - time.monotonic()
                if restante > 120:
                    raise ErroAPI("API em pausa após HTTP 429. Aguarde antes de consultar novamente.", 429, url, True)
                if restante > 0:
                    self.esperar(restante)
            if self.intervalo and not self._dormir:
                falta = self.intervalo - (time.monotonic() - self._ultima)
                if falta > 0:
                    self.esperar(falta)
            t0 = time.monotonic()
            self._ultima = t0
            self.requisicoes += 1
            try:
                r = self.sessao.get(url, params=params, timeout=self.timeout, stream=stream)
            except self._excecoes_rede() as exc:
                ms = int((time.monotonic() - t0) * 1000)
                if requests is not None and isinstance(exc, requests.exceptions.SSLError):
                    mensagem = "Falha na validação do certificado HTTPS da API."
                    self._log("erro", origem, mensagem, url, None, ms)
                    raise ErroAPI(mensagem, url=url, repetivel=False) from None
                tipo = "tempo esgotado" if "imeout" in type(exc).__name__ else "falha de conexão"
                ultimo = ErroAPI(f"{tipo} ({type(exc).__name__})", None, url, True)
                self._log("aviso", origem, f"{tipo} — tentativa {tentativa + 1}", url, None, ms)
            else:
                ms = int((time.monotonic() - t0) * 1000)
                st = r.status_code
                if st == 204 or st in aceitar:
                    self._log("info", origem, f"HTTP {st}", r.url if hasattr(r, "url") else url, st, ms)
                    return r
                corpo = _texto_curto(r)
                if st in STATUS_NAO_REPETIR:
                    self._log("erro", origem, f"HTTP {st} (não repetido): {corpo}", url, st, ms)
                    raise ErroAPI(f"Parâmetros recusados pela API (HTTP {st}): {corpo}", st, url, False)
                waf = st == 403 and "html" in (r.headers.get("Content-Type", "") + corpo[:30]).lower()
                if waf:  # bloqueio intermitente do firewall do IBGE (página HTML): nova tentativa controlada
                    ultimo = ErroAPI("Acesso recusado temporariamente pelo servidor (HTTP 403)", st, url, True)
                    self._log("aviso", origem, f"HTTP 403 (firewall) — tentativa {tentativa + 1}", url, st, ms)
                elif st in STATUS_REPETIR or st == 429:
                    ultimo = ErroAPI("Limite de requisições da API atingido (HTTP 429)" if st == 429 else
                                     f"Serviço indisponível (HTTP {st})", st, url, True)
                    self._log("aviso", origem, f"HTTP {st} — tentativa {tentativa + 1}", url, st, ms)
                    if st == 429:
                        self.intervalo = max(1.0, min(10.0, self.intervalo * 2))
                        header = r.headers.get("Retry-After", "")
                        espera = _int(header)
                        if espera is None and header:
                            try:
                                dt = parsedate_to_datetime(header)
                                if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
                                espera = max(0, (dt - datetime.now(timezone.utc)).total_seconds())
                            except (ValueError, TypeError, OverflowError):
                                pass
                        espera = max(ESPERAS[tentativa] if tentativa < len(ESPERAS) else 8,
                                     espera if espera is not None else 15 * 2 ** tentativa)
                        if self._sessao_propria:
                            with self._trava_bloqueios:
                                self._bloqueios[host] = max(self._bloqueios.get(host, 0), time.monotonic() + espera)
                        if tentativa < len(ESPERAS) and espera <= 120:
                            self.esperar(espera)
                            continue
                        raise ultimo
                else:
                    self._log("erro", origem, f"HTTP {st}: {corpo}", url, st, ms)
                    raise ErroAPI(f"Resposta inesperada da API (HTTP {st}): {corpo}", st, url, False)
            if tentativa < len(ESPERAS):
                self.esperar(ESPERAS[tentativa])
        raise ultimo

    def get_json(self, url, params=None, origem="api"):
        """JSON validado ou None para 204 / corpo vazio."""
        r = self.get(url, params, origem)
        if r.status_code == 204 or not (r.content or b"").strip():
            return None
        try:
            return r.json()
        except ValueError:
            self._log("erro", origem, "JSON inválido", url, r.status_code)
            raise ErroAPI("A API devolveu um conteúdo que não é JSON válido.", r.status_code, url, False) from None


def _texto_curto(r) -> str:
    try:
        d = r.json()
        if isinstance(d, dict):
            return str(d.get("detail") or d.get("message") or d.get("title") or d)[:300]
    except Exception:  # noqa: BLE001
        pass
    try:
        return (r.text or "")[:300]
    except Exception:  # noqa: BLE001
        return ""


# ==========================================================================
# Paginação
# ==========================================================================

@dataclass
class Pagina:
    registros: list
    numero: int
    total_paginas: Optional[int]
    restantes: Optional[int]
    total_registros: Optional[int]


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def ler_pagina_pncp(dados, pagina) -> Pagina:
    if dados is None:
        return Pagina([], pagina, None, 0, 0)
    if not isinstance(dados, dict) or not isinstance(dados.get("data"), list):
        raise ErroAPI("Formato inesperado na resposta do PNCP (campo 'data').")
    return Pagina(dados.get("data") or [], _int(dados.get("numeroPagina")) or pagina, _int(dados.get("totalPaginas")),
                  _int(dados.get("paginasRestantes")), _int(dados.get("totalRegistros")))


def ler_pagina_compras(dados, pagina) -> Pagina:
    """Compras.gov.br: metadados próprios ('resultado', 'totalPaginas', 'paginasRestantes', 'totalRegistros')."""
    if dados is None:
        return Pagina([], pagina, None, 0, 0)
    if not isinstance(dados, dict) or not isinstance(dados.get("resultado"), list):
        raise ErroAPI("Formato inesperado na resposta do Compras.gov.br (campo 'resultado').")
    return Pagina(dados.get("resultado") or [], pagina, _int(dados.get("totalPaginas")),
                  _int(dados.get("paginasRestantes")), _int(dados.get("totalRegistros")))


def _assinatura(registros) -> str:
    chaves = [str(r.get("numeroControlePNCP") or r.get("idCompra") or r.get("numeroItem") or
                  r.get("sequencialDocumento") or json.dumps(r, sort_keys=True)[:80]) for r in registros]
    return hashlib.sha1("|".join(chaves).encode()).hexdigest()


@dataclass
class Relato:
    """Resumo de uma paginação: avisos e se ficou incompleta."""
    paginas: int = 0
    total_informado: Optional[int] = None
    incompleta: bool = False
    avisos: list = field(default_factory=list)
    status_http: Optional[int] = None


def paginar(cliente: ClienteHTTP, url, params, leitor, tamanho, rotulo="", progresso=None, limite_paginas=1000,
            origem="api"):
    """Percorre todas as páginas pela informação oficial da API (paginasRestantes/totalPaginas).
    Devolve (registros, Relato). Detecta página repetida e respeita o cancelamento."""
    registros, relato, vistas = [], Relato(), set()
    pagina = 1
    esperada = False
    while True:
        p = dict(params, pagina=pagina, tamanhoPagina=tamanho)
        try:
            cliente.verificar()
            dados = cliente.get_json(url, p, origem)
            pg = leitor(dados, pagina)
        except Cancelado:
            raise Cancelado(parcial=registros) from None
        except ErroAPI as exc:
            if pagina == 1:
                raise
            relato.incompleta = True
            relato.status_http = exc.status
            relato.avisos.append(f"{rotulo}: página {pagina} não pôde ser lida ({exc}). Resultado parcial.")
            break
        if pagina == 1:
            relato.total_informado = pg.total_registros
        if not pg.registros:
            if esperada:
                relato.incompleta = True
                relato.avisos.append(f"{rotulo}: página {pagina} vazia antes do fim informado.")
            break
        assinatura = _assinatura(pg.registros)
        if assinatura in vistas:
            relato.incompleta = True
            relato.avisos.append(f"{rotulo}: a API repetiu a página {pagina}; a paginação foi interrompida.")
            break
        vistas.add(assinatura)
        registros.extend(pg.registros)
        relato.paginas = pagina
        if progresso:
            progresso({"etapa": rotulo, "pagina": pagina, "total_paginas": pg.total_paginas,
                       "registros_etapa": len(registros)})
        if pg.restantes is not None:
            continua = pg.restantes > 0
            esperada = continua
        elif pg.total_paginas is not None:
            continua = pagina < pg.total_paginas
            esperada = continua
        else:  # sem metadados: continua enquanto a página vier cheia
            continua = len(pg.registros) >= tamanho
            esperada = False
        if not continua:
            break
        if pagina >= limite_paginas:
            relato.incompleta = True
            relato.avisos.append(f"{rotulo}: limite de {limite_paginas} páginas atingido. Refine os filtros.")
            break
        pagina += 1
    if relato.total_informado is not None and len(registros) < relato.total_informado and not relato.incompleta:
        # a API às vezes informa um total maior que o entregue (registros removidos entre as páginas)
        relato.avisos.append(f"{rotulo}: a API informou {relato.total_informado} registros e entregou "
                             f"{len(registros)}.")
    return registros, relato


# ==========================================================================
# Normalização
# ==========================================================================

def _dec(v) -> Optional[str]:
    if v is None or v == "":
        return None
    try:
        return str(Decimal(str(v)))
    except (InvalidOperation, ValueError):
        return None


def _data(v) -> Optional[str]:
    """ISO 'AAAA-MM-DDTHH:MM:SS' → 'AAAA-MM-DD HH:MM:SS' (None quando ausente/ inválida)."""
    if not v:
        return None
    s = str(v).replace("T", " ")[:19]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:len(datetime.now().strftime(fmt))], fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return None


def _titulo_municipio(nome: str) -> str:
    if not nome:
        return ""
    if nome.isupper():
        minusculas = {"de", "da", "do", "das", "dos", "e"}
        return " ".join(p.lower() if p.lower() in minusculas and i else p.capitalize()
                        for i, p in enumerate(nome.lower().split()))
    return nome


def numero_controle(cnpj, ano, seq, modelo=None) -> str:
    """Monta o número de controle PNCP (CNPJ-1-SEQUENCIAL/ANO) quando a fonte não o informa."""
    return modelo or f"{cnpj}-1-{int(seq):06d}/{ano}"


def normalizar_pncp(r: dict) -> dict:
    org = r.get("orgaoEntidade") or {}
    uni = r.get("unidadeOrgao") or {}
    amparo = r.get("amparoLegal") or {}
    cnpj, ano, seq = org.get("cnpj") or "", r.get("anoCompra"), r.get("sequencialCompra")
    nc = r.get("numeroControlePNCP") or (numero_controle(cnpj, ano, seq) if cnpj and ano and seq else "")
    return {
        "numero_controle": nc, "id_compras": "", "fonte": "PNCP", "cnpj": cnpj, "ano": _int(ano),
        "sequencial": _int(seq), "numero_compra": str(r.get("numeroCompra") or ""),
        "processo": str(r.get("processo") or ""), "orgao": org.get("razaoSocial") or "",
        "unidade": uni.get("nomeUnidade") or "", "municipio": uni.get("municipioNome") or "",
        "uf": uni.get("ufSigla") or "", "codigo_ibge": str(uni.get("codigoIbge") or ""),
        "modalidade_id": _int(r.get("modalidadeId")), "modalidade": r.get("modalidadeNome") or "",
        "modo_disputa": r.get("modoDisputaNome") or "", "amparo_legal": amparo.get("nome") or "",
        "instrumento": r.get("tipoInstrumentoConvocatorioNome") or "",
        "srp": None if r.get("srp") is None else int(bool(r.get("srp"))), "objeto": (r.get("objetoCompra") or "").strip(),
        "informacao_complementar": (r.get("informacaoComplementar") or "").strip(),
        "valor_estimado": _dec(r.get("valorTotalEstimado")), "data_publicacao": _data(r.get("dataPublicacaoPncp")),
        "data_abertura": _data(r.get("dataAberturaProposta")),
        "data_encerramento": _data(r.get("dataEncerramentoProposta")),
        "situacao_id": _int(r.get("situacaoCompraId")), "situacao_nome": r.get("situacaoCompraNome") or "",
        "link_origem": r.get("linkSistemaOrigem") or "",
        "dados_originais": json.dumps(r, ensure_ascii=False, sort_keys=True),
    }


def normalizar_compras(r: dict) -> dict:
    cnpj, ano, seq = r.get("orgaoEntidadeCnpj") or "", r.get("anoCompraPncp"), r.get("sequencialCompraPncp")
    nc = r.get("numeroControlePNCP") or (numero_controle(cnpj, ano, seq) if cnpj and ano and seq else "")
    mod_pncp = _int(r.get("modalidadeIdPncp")) or COMPRAS_PARA_PNCP.get(_int(r.get("codigoModalidade")))
    return {
        "numero_controle": nc, "id_compras": str(r.get("idCompra") or ""), "fonte": "Compras.gov.br",
        "cnpj": cnpj, "ano": _int(ano), "sequencial": _int(seq), "numero_compra": str(r.get("numeroCompra") or ""),
        "processo": str(r.get("processo") or ""), "orgao": r.get("orgaoEntidadeRazaoSocial") or "",
        "unidade": r.get("unidadeOrgaoNomeUnidade") or "",
        "municipio": _titulo_municipio(r.get("unidadeOrgaoMunicipioNome") or ""),
        "uf": r.get("unidadeOrgaoUfSigla") or "", "codigo_ibge": str(r.get("unidadeOrgaoCodigoIbge") or ""),
        "modalidade_id": mod_pncp, "modalidade": MODALIDADES_PNCP.get(mod_pncp) or r.get("modalidadeNome") or "",
        "modo_disputa": r.get("modoDisputaNomePncp") or "", "amparo_legal": r.get("amparoLegalNome") or "",
        "instrumento": r.get("tipoInstrumentoConvocatorioNome") or "",
        "srp": None if r.get("srp") is None else int(bool(r.get("srp"))), "objeto": (r.get("objetoCompra") or "").strip(),
        "informacao_complementar": (r.get("informacaoComplementar") or "").strip(),
        "valor_estimado": _dec(r.get("valorTotalEstimado")), "data_publicacao": _data(r.get("dataPublicacaoPncp")),
        "data_abertura": _data(r.get("dataAberturaPropostaPncp")),
        "data_encerramento": _data(r.get("dataEncerramentoPropostaPncp")),
        "situacao_id": _int(r.get("situacaoCompraIdPncp")), "situacao_nome": r.get("situacaoCompraNomePncp") or "",
        "link_origem": "", "dados_originais": json.dumps(r, ensure_ascii=False, sort_keys=True),
    }


def mesclar(pncp: dict, compras: dict) -> dict:
    """Mesmo número de controle nas duas fontes: dados do PNCP prevalecem; o idCompra é preservado."""
    m = dict(pncp)
    for k, v in compras.items():
        if k in ("fonte", "dados_originais"):
            continue
        if m.get(k) in (None, "") and v not in (None, ""):
            m[k] = v
    m["id_compras"] = compras.get("id_compras") or m.get("id_compras", "")
    m["fonte"] = "PNCP + Compras.gov.br"
    try:
        orig = {"pncp": json.loads(pncp.get("dados_originais") or "{}"),
                "compras": json.loads(compras.get("dados_originais") or "{}")}
        m["dados_originais"] = json.dumps(orig, ensure_ascii=False, sort_keys=True)
    except ValueError:
        pass
    return m


def _para_dt(s):
    if not s:
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def classificar_situacao(reg: dict, agora: datetime = None) -> str:
    """Aberta somente se a contratação está divulgada (não revogada/anulada/suspensa) E o prazo de recebimento
    de propostas ainda não terminou. A data de publicação nunca é usada como prazo."""
    agora = agora or datetime.now()
    sid = reg.get("situacao_id")
    if sid not in (None, 1):
        return SITUACOES_PNCP.get(sid) or reg.get("situacao_nome") or "Outra"
    fim = _para_dt(reg.get("data_encerramento"))
    if fim is None:
        return SEM_PRAZO
    return ABERTA if fim > agora else ENCERRADA


def dias_para_encerrar(reg: dict, agora: datetime = None) -> Optional[float]:
    fim = _para_dt(reg.get("data_encerramento"))
    if fim is None:
        return None
    return (fim - (agora or datetime.now())).total_seconds() / 86400


def link_portal(reg: dict) -> str:
    if reg.get("cnpj") and reg.get("ano") and reg.get("sequencial"):
        return f"{PNCP_PORTAL}/{reg['cnpj']}/{reg['ano']}/{reg['sequencial']}"
    return ""


def sem_acentos(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t or "") if unicodedata.category(c) != "Mn").lower()


# ==========================================================================
# Busca
# ==========================================================================

FONTES = (("ambas", "Compras.gov.br + PNCP"), ("pncp", "PNCP"), ("compras", "Compras.gov.br"))
SITUACOES_FILTRO = (("abertas", "Abertas"), ("todas", "Todas"), ("encerradas", "Encerradas"),
                    ("canceladas", "Suspensas / revogadas / anuladas"))


@dataclass
class Filtros:
    uf: str = ""                    # '' = todos os estados
    codigo_ibge: str = ""           # '' = todas as cidades
    municipio: str = ""             # nome (só para exibição)
    modalidade: Optional[int] = None  # código PNCP; None = todas
    situacao: str = "abertas"
    fonte: str = "ambas"
    palavra: str = ""
    publicacao_inicio: Optional[date] = None
    publicacao_fim: Optional[date] = None
    valor_min: Optional[Decimal] = None
    valor_max: Optional[Decimal] = None

    def como_dict(self):
        d = dict(self.__dict__)
        for k in ("publicacao_inicio", "publicacao_fim"):
            d[k] = d[k].isoformat() if d[k] else None
        for k in ("valor_min", "valor_max"):
            d[k] = str(d[k]) if d[k] is not None else None
        return d

    @classmethod
    def de_dict(cls, d):
        f = cls()
        for k, v in (d or {}).items():
            if not hasattr(f, k):
                continue
            if k in ("publicacao_inicio", "publicacao_fim") and v:
                v = date.fromisoformat(v)
            if k in ("valor_min", "valor_max") and v not in (None, ""):
                v = Decimal(v)
            setattr(f, k, v)
        return f


@dataclass
class Configuracao:
    horizonte_dias: int = 90          # /proposta: dataFinal = hoje + horizonte
    periodo_pncp_dias: int = 30       # /publicacao: janela padrão quando o período não é informado
    periodo_compras_dias: int = 180   # Compras.gov.br: janela de publicação (máximo da API: 365 dias)
    tamanho_pncp: int = 50
    tamanho_compras: int = 100
    timeout: int = 30
    limite_paginas: int = 1000
    limite_download_mb: int = 200
    intervalo_ms: int = 300           # pausa mínima entre requisições à mesma API


@dataclass
class ResultadoBusca:
    registros: list
    avisos: list
    incompleta: bool
    cancelada: bool
    requisicoes: int
    logs: list


def _filtro_local(reg, f: Filtros, agora) -> bool:
    if f.uf and reg.get("uf") and reg["uf"].upper() != f.uf.upper():
        return False
    if f.codigo_ibge and reg.get("codigo_ibge") and str(reg["codigo_ibge"]) != str(f.codigo_ibge):
        return False
    if f.modalidade and reg.get("modalidade_id") and int(reg["modalidade_id"]) != int(f.modalidade):
        return False
    sit = classificar_situacao(reg, agora)
    if f.situacao == "abertas" and sit != ABERTA:
        return False
    if f.situacao == "encerradas" and sit != ENCERRADA:
        return False
    if f.situacao == "canceladas" and sit not in ("Revogada", "Anulada", "Suspensa"):
        return False
    if f.palavra:
        alvo = sem_acentos(" ".join((reg.get("objeto") or "", reg.get("informacao_complementar") or "",
                                     reg.get("orgao") or "", reg.get("numero_compra") or "")))
        if not all(p in alvo for p in sem_acentos(f.palavra).split()):
            return False
    pub = _para_dt(reg.get("data_publicacao"))
    if f.publicacao_inicio and (pub is None or pub.date() < f.publicacao_inicio):
        return False
    if f.publicacao_fim and (pub is None or pub.date() > f.publicacao_fim):
        return False
    if f.valor_min is not None or f.valor_max is not None:
        v = Decimal(reg["valor_estimado"]) if reg.get("valor_estimado") else None
        if v is None:
            return False
        if f.valor_min is not None and v < f.valor_min:
            return False
        if f.valor_max is not None and v > f.valor_max:
            return False
    return True


def _ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def planejar(f: Filtros, cfg: Configuracao, hoje: date, desde: Optional[date] = None) -> tuple:
    """Lista de consultas (rótulo, url, parâmetros, leitor, tamanho, normalizador, origem) por fonte + avisos.

    desde (atualização incremental): pede às APIs só o que foi publicado a partir dessa data. Para licitações
    abertas no PNCP usa /publicacao (a /proposta não aceita data inicial); quem chamou junta o resultado com a
    consulta completa anterior."""
    pncp, compras, avisos = [], [], []
    if f.fonte in ("ambas", "pncp"):
        if f.situacao == "abertas" and desde is not None:
            base = {"dataInicial": _ymd(desde), "dataFinal": _ymd(hoje)}
            if f.uf:
                base["uf"] = f.uf.upper()
            if f.codigo_ibge:
                base["codigoMunicipioIbge"] = str(f.codigo_ibge)
            for cod in ([int(f.modalidade)] if f.modalidade else sorted(MODALIDADES_PNCP)):
                pncp.append((f"PNCP · novas publicações · {MODALIDADES_PNCP.get(cod, cod)}",
                             f"{PNCP_CONSULTA}/v1/contratacoes/publicacao", dict(base, codigoModalidadeContratacao=cod),
                             ler_pagina_pncp, cfg.tamanho_pncp, normalizar_pncp, "pncp"))
        elif f.situacao == "abertas":
            # contratações com recebimento de propostas em aberto até hoje + horizonte
            params = {"dataFinal": _ymd(hoje + timedelta(days=cfg.horizonte_dias))}
            if f.uf:
                params["uf"] = f.uf.upper()
            if f.codigo_ibge:
                params["codigoMunicipioIbge"] = str(f.codigo_ibge)
            if f.modalidade:
                params["codigoModalidadeContratacao"] = int(f.modalidade)
            # sem o parâmetro (opcional no Swagger), /proposta devolve TODAS as modalidades numa única paginação
            rot = "PNCP · propostas abertas · " + (MODALIDADES_PNCP.get(f.modalidade, str(f.modalidade))
                                                     if f.modalidade else "todas as modalidades")
            pncp.append((rot, f"{PNCP_CONSULTA}/v1/contratacoes/proposta", params, ler_pagina_pncp, cfg.tamanho_pncp,
                         normalizar_pncp, "pncp"))
        else:
            ini = f.publicacao_inicio or (hoje - timedelta(days=cfg.periodo_pncp_dias))
            fim = f.publicacao_fim or hoje
            if desde is not None:
                ini = max(ini, desde)
            base = {"dataInicial": _ymd(ini), "dataFinal": _ymd(fim)}
            if f.uf:
                base["uf"] = f.uf.upper()
            if f.codigo_ibge:
                base["codigoMunicipioIbge"] = str(f.codigo_ibge)
            # /publicacao exige a modalidade: consulta uma a uma
            for cod in ([int(f.modalidade)] if f.modalidade else sorted(MODALIDADES_PNCP)):
                pncp.append((f"PNCP · publicações · {MODALIDADES_PNCP.get(cod, cod)}",
                             f"{PNCP_CONSULTA}/v1/contratacoes/publicacao", dict(base, codigoModalidadeContratacao=cod),
                             ler_pagina_pncp, cfg.tamanho_pncp, normalizar_pncp, "pncp"))
    if f.fonte in ("ambas", "compras"):
        fim = f.publicacao_fim or hoje
        ini = f.publicacao_inicio or (fim - timedelta(days=min(cfg.periodo_compras_dias, 365)))
        if (fim - ini).days > 365:
            ini = fim - timedelta(days=365)
            avisos.append("Compras.gov.br aceita no máximo 365 dias de publicação; o período foi limitado.")
        if desde is not None:
            ini = max(ini, desde)
        base = {"dataPublicacaoPncpInicial": ini.isoformat(), "dataPublicacaoPncpFinal": fim.isoformat()}
        if f.uf:
            base["unidadeOrgaoUfSigla"] = f.uf.upper()
        if f.codigo_ibge:
            base["unidadeOrgaoCodigoIbge"] = int(f.codigo_ibge)
        if f.palavra.strip():
            base["objetoCompra"] = f.palavra.strip()
        if f.modalidade:
            codigos = [c for c, p in COMPRAS_PARA_PNCP.items() if p == int(f.modalidade)] or list(CODIGOS_COMPRAS)
        else:
            codigos = list(CODIGOS_COMPRAS)
        for cod in codigos:
            compras.append((f"Compras.gov.br · modalidade {cod}", COMPRAS, dict(base, codigoModalidade=cod),
                            ler_pagina_compras, cfg.tamanho_compras, normalizar_compras, "compras"))
    return pncp, compras, avisos


def buscar(f: Filtros, cliente: ClienteHTTP, cfg: Configuracao = None, progresso=None, hoje: date = None,
           agora: datetime = None, desde: Optional[date] = None) -> ResultadoBusca:
    """Consulta as fontes escolhidas (PNCP e Compras.gov.br em paralelo), pagina tudo, deduplica por
    numeroControlePNCP e aplica os filtros locais. desde: só publicações a partir dessa data (incremental)."""
    cfg = cfg or Configuracao()
    hoje = hoje or date.today()
    agora = agora or datetime.now()
    cliente.intervalo = max(0, cfg.intervalo_ms) / 1000
    if f.fonte in ("ambas", "pncp") and not f.uf:
        cliente.intervalo = max(1.0, cliente.intervalo)
    plano_pncp, plano_compras, avisos = planejar(f, cfg, hoje, desde)
    trava = threading.Lock()
    estado = {"incompleta": False, "cancelada": False, "lidos": 0, "pct": 5}
    coletados = {"pncp": [], "compras": []}
    # progresso real (nunca regride): consulta e paginação das APIs = 5 % a 90 % (cada etapa do plano, fonte ×
    # modalidade, vale a mesma fração; dentro dela, páginas lidas / total de páginas informado pela API; sem total,
    # metade da etapa até concluí-la); consolidação e remoção de duplicidades = 90 % a 95 %. A gravação no SQLite
    # (95–99 %) e a apresentação (100 %) ficam com quem chamou.
    n_etapas = max(1, len(plano_pncp) + len(plano_compras))
    fracoes: dict = {}

    def percentual(chave, fracao):
        with trava:
            fracoes[chave] = max(fracoes.get(chave, 0.0), min(1.0, fracao))
            pct = min(90, 5 + int(sum(fracoes.values()) * 85 / n_etapas))
            estado["pct"] = max(estado["pct"], pct)
            return estado["pct"]

    def executar(plano, cli, grupo):
        def prog_etapa(chave):
            def prog(info):
                if progresso:
                    tp, pg = info.get("total_paginas"), info.get("pagina") or 1
                    pct = percentual(chave, (pg / tp) if tp else 0.5)
                    with trava:
                        total = estado["lidos"] + info.get("registros_etapa", 0)
                    progresso(dict(info, registros=total, percentual=pct))
            return prog

        def concluir_etapa(chave, rotulo):
            pct = percentual(chave, 1.0)
            if progresso:
                with trava:
                    total = estado["lidos"]
                progresso({"etapa": rotulo, "registros": total, "percentual": pct})

        try:
            for n, (rotulo, url, params, leitor, tamanho, normalizador, origem) in enumerate(plano):
                chave = (grupo, n)
                try:
                    lista, rel = paginar(cli, url, params, leitor, tamanho, rotulo, prog_etapa(chave),
                                         cfg.limite_paginas, origem)
                except ErroAPI as exc:
                    with trava:
                        estado["incompleta"] = True
                        avisos.append(f"{rotulo}: consulta não concluída — {exc}")
                    concluir_etapa(chave, rotulo)
                    if exc.status == 429:
                        break
                    continue
                concluir_etapa(chave, rotulo)
                with trava:
                    coletados[grupo].append((lista, normalizador))
                    estado["lidos"] += len(lista)
                    avisos.extend(rel.avisos)
                    estado["incompleta"] = estado["incompleta"] or rel.incompleta
                if rel.status_http == 429:
                    break
        except Cancelado as exc:
            with trava:
                estado["cancelada"] = estado["incompleta"] = True
                if exc.parcial:
                    coletados[grupo].append((exc.parcial, normalizador))

    paralelo = None
    cli_compras = cliente
    if plano_pncp and plano_compras:
        cli_compras = cliente.clonar()
        paralelo = threading.Thread(target=executar, args=(plano_compras, cli_compras, "compras"), daemon=True)
        paralelo.start()
    executar(plano_pncp, cliente, "pncp")
    if paralelo:
        while paralelo.is_alive():
            paralelo.join(0.2)
    else:
        executar(plano_compras, cli_compras, "compras")
    if estado["cancelada"]:
        avisos.append("Consulta cancelada pelo usuário: os resultados exibidos são parciais.")

    if progresso and not estado["cancelada"]:
        progresso({"etapa": "Consolidando e removendo duplicidades", "registros": estado["lidos"],
                   "percentual": max(90, estado["pct"])})
    por_controle: dict = {}
    for grupo in ("pncp", "compras"):
        for lista, normalizador in coletados[grupo]:
            for bruto in lista:
                if bruto.get("contratacaoExcluida"):
                    continue
                reg = normalizador(bruto)
                nc = reg["numero_controle"]
                if not nc:
                    continue
                atual = por_controle.get(nc)
                if atual is None:
                    por_controle[nc] = reg
                elif atual["fonte"] == "PNCP" and reg["fonte"] == "Compras.gov.br":
                    por_controle[nc] = mesclar(atual, reg)
                elif atual["fonte"] == "Compras.gov.br" and reg["fonte"] == "PNCP":
                    por_controle[nc] = mesclar(reg, atual)
                # mesma fonte repetida (páginas/modalidades): mantém um único registro

    registros = [r for r in por_controle.values() if _filtro_local(r, f, agora)]
    registros.sort(key=lambda r: (r.get("data_encerramento") or "9999", r["numero_controle"]))
    if progresso and not estado["cancelada"]:
        progresso({"etapa": "Resultados consolidados", "registros": len(registros), "percentual": 95})
    logs = cliente.logs + (cli_compras.logs if cli_compras is not cliente else [])
    req = cliente.requisicoes + (cli_compras.requisicoes if cli_compras is not cliente else 0)
    return ResultadoBusca(registros, avisos, estado["incompleta"], estado["cancelada"], req, logs)


# ==========================================================================
# IBGE
# ==========================================================================

def estados_ibge(cliente: ClienteHTTP) -> list:
    dados = cliente.get_json(f"{IBGE}/estados", None, "ibge")
    if not isinstance(dados, list) or not dados:
        raise ErroAPI("O IBGE não devolveu a lista de estados.")
    return [{"codigo": int(e["id"]), "sigla": e["sigla"], "nome": e["nome"],
             "regiao": (e.get("regiao") or {}).get("nome", "")} for e in dados]


def municipios_ibge(cliente: ClienteHTTP, uf: str) -> list:
    dados = cliente.get_json(f"{IBGE}/estados/{uf.upper()}/municipios", None, "ibge")
    if not isinstance(dados, list) or not dados:
        raise ErroAPI(f"O IBGE não devolveu os municípios de {uf}.")
    return [{"codigo": int(m["id"]), "nome": m["nome"], "uf": uf.upper()} for m in dados]


# ==========================================================================
# Itens e documentos (API de integração do PNCP)
# ==========================================================================

def _base_compra(reg) -> str:
    if not (reg.get("cnpj") and reg.get("ano") and reg.get("sequencial")):
        raise ErroAPI("Contratação sem CNPJ/ano/sequencial: itens e documentos não podem ser consultados no PNCP.")
    return f"{PNCP_API}/orgaos/{reg['cnpj']}/compras/{reg['ano']}/{reg['sequencial']}"


def natureza_item(valor):
    """Natureza oficial do item, quando identificada pela fonte."""
    texto = sem_acentos(str(valor or "")).strip().casefold()
    return {"material": "Produto", "produto": "Produto", "m": "Produto",
            "servico": "Serviço", "s": "Serviço"}.get(texto)


def normalizar_item(nc, i: dict) -> dict:
    return {
        "numero_controle": nc, "numero_item": _int(i.get("numeroItem")) or 0, "lote": "",
        "descricao": (i.get("descricao") or "").strip(), "material_servico": i.get("materialOuServicoNome") or "",
        "unidade": (i.get("unidadeMedida") or "").strip(), "quantidade": _dec(i.get("quantidade")),
        "valor_unitario": _dec(i.get("valorUnitarioEstimado")), "valor_total": _dec(i.get("valorTotal")),
        "criterio_julgamento": i.get("criterioJulgamentoNome") or "", "situacao": i.get("situacaoCompraItemNome") or "",
        "catalogo_codigo": str(i.get("catalogoCodigoItem") or ""), "ncm": str(i.get("ncmNbsCodigo") or ""),
        "beneficio": i.get("tipoBeneficioNome") or "", "orcamento_sigiloso": int(bool(i.get("orcamentoSigiloso"))),
        "dados_originais": json.dumps(i, ensure_ascii=False, sort_keys=True),
    }


def itens(cliente: ClienteHTTP, reg: dict, tamanho=50, progresso=None) -> list:
    """Todos os itens da contratação. O endpoint devolve uma lista simples; pagina enquanto vier página cheia,
    conferindo com /itens/quantidade quando disponível."""
    base = _base_compra(reg)
    esperado = None
    try:
        q = cliente.get_json(f"{base}/itens/quantidade", None, "pncp-itens")
        esperado = int(q) if isinstance(q, (int, float, str)) and str(q).strip().isdigit() else None
    except ErroAPI:
        esperado = None
    lidos, vistas, pagina = [], set(), 1
    while True:
        cliente.verificar()
        dados = cliente.get_json(f"{base}/itens", {"pagina": pagina, "tamanhoPagina": tamanho}, "pncp-itens")
        if dados is None:
            break
        if not isinstance(dados, list):
            raise ErroAPI("Formato inesperado na lista de itens do PNCP.")
        if not dados:
            break
        assinatura = _assinatura(dados)
        if assinatura in vistas:
            break
        vistas.add(assinatura)
        lidos.extend(dados)
        if progresso:
            progresso({"etapa": "Itens", "pagina": pagina, "registros": len(lidos)})
        if (esperado is not None and len(lidos) >= esperado) or len(dados) < tamanho:
            break
        pagina += 1
    vistos, saida = set(), []
    for i in lidos:
        n = _int(i.get("numeroItem"))
        if n in vistos:
            continue
        vistos.add(n)
        saida.append(normalizar_item(reg["numero_controle"], i))
    saida.sort(key=lambda x: x["numero_item"])
    return saida


def grupos_compras(cliente: ClienteHTTP, numero_controle_pncp: str) -> dict:
    """Número do grupo (lote) de cada item, quando o Compras.gov.br informa (numeroGrupo > 0).
    O PNCP não publica o agrupamento; sem esta informação a regra de disputa precisa ser validada pelo usuário."""
    grupos, pagina = {}, 1
    while True:
        dados = cliente.get_json(COMPRAS_ITENS_ID, {"tipo": "numeroControlePNCPCompra", "codigo": numero_controle_pncp,
                                                    "pagina": pagina, "tamanhoPagina": 500}, "compras-itens")
        pg = ler_pagina_compras(dados, pagina)
        for i in pg.registros:
            n, g = _int(i.get("numeroItemPncp")), _int(i.get("numeroGrupo"))
            if n is not None and g:
                grupos[n] = str(g)
        if not pg.registros or not pg.restantes:
            break
        pagina += 1
    return grupos


def detectar_lote_texto(descricao: str) -> str:
    """Sugestão de lote quando a descrição começa com 'LOTE 01', 'GRUPO 2'... (o usuário confirma)."""
    m = re.match(r"\s*(?:lote|grupo)\s*(?:n[º°o.]*\s*)?(\d{1,3})\b", descricao or "", re.I)
    return str(int(m.group(1))) if m else ""


def documentos(cliente: ClienteHTTP, reg: dict) -> list:
    dados = cliente.get_json(f"{_base_compra(reg)}/arquivos", None, "pncp-arquivos")
    if dados is None:
        return []
    if not isinstance(dados, list):
        raise ErroAPI("Formato inesperado na lista de documentos do PNCP.")
    saida = []
    for d in dados:
        seq = _int(d.get("sequencialDocumento"))
        if seq is None:
            continue
        saida.append({"numero_controle": reg["numero_controle"], "sequencial": seq,
                      "titulo": (d.get("titulo") or "").strip() or f"Documento {seq}",
                      "tipo": d.get("tipoDocumentoNome") or "", "url": d.get("url") or d.get("uri") or
                      f"{_base_compra(reg)}/arquivos/{seq}",
                      "data_publicacao": _data(d.get("dataPublicacaoPncp")),
                      "ativo": int(d.get("statusAtivo", True) is not False)})
    saida.sort(key=lambda x: x["sequencial"])
    return saida


# ==========================================================================
# Download de documentos
# ==========================================================================

def pasta_contratacao(raiz: str, numero_controle_pncp: str) -> str:
    """Pasta própria por número de controle PNCP (caracteres inválidos trocados por '_')."""
    nome = re.sub(r"[^0-9A-Za-z._-]", "_", numero_controle_pncp or "sem_controle")
    return os.path.join(raiz, nome)


def nome_seguro(nome: str, padrao: str) -> str:
    nome = os.path.basename(unquote(nome or "").replace("\\", "/")).strip().strip(".")
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nome)
    nome = re.sub(r"\s+", " ", nome)[:120]
    return nome or padrao


def _nome_cabecalho(cd: str) -> str:
    if not cd:
        return ""
    m = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)''([^;]+)", cd)
    if m:
        return unquote(m.group(1))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd)
    return m.group(1) if m else ""


def validar_conteudo(extensao: str, inicio: bytes):
    if any(inicio.startswith(p) for p in PROIBIDOS):
        raise ErroArquivo("O arquivo recebido é um executável e foi recusado.")
    esperadas = ASSINATURAS.get(extensao)
    if esperadas and not any(inicio.startswith(a) for a in esperadas):
        raise ErroArquivo(f"O conteúdo não corresponde a um arquivo {extensao}; download recusado.")


def baixar(cliente: ClienteHTTP, doc: dict, raiz: str, limite_mb: int = 200, progresso=None) -> dict:
    """Baixa um documento validando nome, tipo e tamanho. Grava em <raiz>/<numeroControlePNCP>/."""
    limite = int(limite_mb) * 1024 * 1024
    r = cliente.get(doc["url"], None, "pncp-download", stream=True)
    if r.status_code == 204:
        raise ErroArquivo("O PNCP não devolveu conteúdo para este documento.")
    try:
        tamanho = _int(r.headers.get("Content-Length"))
        if tamanho is not None and tamanho > limite:
            raise ErroArquivo(f"Documento com {tamanho / 1048576:.1f} MB excede o limite de {limite_mb} MB.")
        padrao = nome_seguro(doc.get("titulo") or "", f"documento_{doc['sequencial']}")
        nome = nome_seguro(_nome_cabecalho(r.headers.get("Content-Disposition", "")), padrao)
        base, ext = os.path.splitext(nome)
        ext = ext.lower()
        if ext not in EXTENSOES_PERMITIDAS:
            tipo = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            ext = {"application/pdf": ".pdf", "application/zip": ".zip"}.get(tipo, ext)
            if ext not in EXTENSOES_PERMITIDAS:
                raise ErroArquivo(f"Tipo de arquivo não permitido: '{os.path.splitext(nome)[1] or tipo or '?'}'.")
            nome = base + ext
        nome = f"{int(doc['sequencial']):02d} - {nome}"
        pasta = pasta_contratacao(raiz, doc["numero_controle"])
        os.makedirs(pasta, exist_ok=True)
        destino = os.path.join(pasta, nome)
        if os.path.commonpath([os.path.abspath(destino), os.path.abspath(pasta)]) != os.path.abspath(pasta):
            raise ErroArquivo("Nome de arquivo inválido.")
        temporario = destino + ".parcial"
        recebido, inicio = 0, b""
        try:
            with open(temporario, "wb") as fh:
                for bloco in r.iter_content(chunk_size=256 * 1024):
                    cliente.verificar()
                    if not bloco:
                        continue
                    if len(inicio) < 16:
                        inicio += bloco[:16 - len(inicio)]
                        if len(inicio) >= 8:
                            validar_conteudo(ext, inicio)
                    recebido += len(bloco)
                    if recebido > limite:
                        raise ErroArquivo(f"Documento excede o limite de {limite_mb} MB.")
                    fh.write(bloco)
                    if progresso:
                        progresso({"etapa": doc.get("titulo", ""), "bytes": recebido, "total": tamanho})
            if recebido == 0:
                raise ErroArquivo("O documento veio vazio.")
            validar_conteudo(ext, inicio)
            if tamanho is not None and recebido != tamanho:
                raise ErroArquivo("Download incompleto (tamanho diferente do informado pelo servidor).")
            os.replace(temporario, destino)
        except BaseException:
            try:
                os.remove(temporario)
            except OSError:
                pass
            raise
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass
    return {"arquivo_local": destino, "tamanho": recebido, "baixado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}


def total_itens(lista: Iterable[dict]) -> Optional[Decimal]:
    total, algum = Decimal(0), False
    for i in lista:
        if i.get("valor_total"):
            total += Decimal(i["valor_total"])
            algum = True
    return total if algum else None
