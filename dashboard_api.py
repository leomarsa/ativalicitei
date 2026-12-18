"""
Dashboard — fontes externas (clima, câmbio) e utilitários de horário.

Executado em threads de segundo plano: nenhuma função deste módulo acessa o SQLite nem o Tkinter.
Fontes autorizadas e gratuitas, sempre por HTTPS com certificado validado:
  * Clima ......... Open-Meteo (api.open-meteo.com / geocoding-api.open-meteo.com) — sem chave;
  * Dólar ......... AwesomeAPI (economia.awesomeapi.com.br) — cotação comercial de mercado; chave opcional;
                    alternativa: PTAX do Banco Central (olinda.bcb.gov.br) — taxa oficial de referência.
Regras: tempo limite em toda requisição, no máximo uma nova tentativa em falhas temporárias (5xx, rede),
nenhuma repetição em 4xx (inclusive 429 — a espera indicada pela fonte é devolvida ao chamador), nenhum dado
inventado (valores ausentes ficam None) e nenhuma chave registrada em mensagens de erro.
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
AWESOME = "https://economia.awesomeapi.com.br/json"
PTAX = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
        "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)")
TIMEOUT = 15
AGENTE = "AtivaLICITEI-Dashboard/2.4"

FUSO_PADRAO = "America/Cuiaba"
CIDADE_PADRAO, UF_PADRAO = "Cuiabá", "MT"
COORD_PADRAO = (-15.59611, -56.09667)  # Cuiabá/MT (Open-Meteo Geocoding)

UF_NOME = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
    "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
    "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
    "SE": "Sergipe", "TO": "Tocantins",
}

# Fusos horários brasileiros (IANA) oferecidos na configuração
FUSOS_BR = ("America/Cuiaba", "America/Campo_Grande", "America/Sao_Paulo", "America/Bahia", "America/Fortaleza",
            "America/Recife", "America/Maceio", "America/Belem", "America/Araguaina", "America/Manaus",
            "America/Porto_Velho", "America/Boa_Vista", "America/Rio_Branco", "America/Noronha")
# Deslocamento fixo usado SOMENTE se o banco de fusos (tzdata) não estiver instalado. O Brasil não adota
# horário de verão desde 2019.
OFFSET_FIXO = {"America/Noronha": -2, "America/Sao_Paulo": -3, "America/Bahia": -3, "America/Fortaleza": -3,
               "America/Recife": -3, "America/Maceio": -3, "America/Belem": -3, "America/Araguaina": -3,
               "America/Cuiaba": -4, "America/Campo_Grande": -4, "America/Manaus": -4,
               "America/Porto_Velho": -4, "America/Boa_Vista": -4, "America/Rio_Branco": -5}

DIAS_SEMANA = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro")

# Códigos WMO usados pelo Open-Meteo -> (descrição, ícone)
WMO = {
    0: ("Céu limpo", "sol"), 1: ("Predominantemente limpo", "sol"), 2: ("Parcialmente nublado", "parcial"),
    3: ("Nublado", "nuvem"), 45: ("Nevoeiro", "nevoa"), 48: ("Nevoeiro com geada", "nevoa"),
    51: ("Garoa fraca", "garoa"), 53: ("Garoa moderada", "garoa"), 55: ("Garoa intensa", "garoa"),
    56: ("Garoa congelante", "garoa"), 57: ("Garoa congelante intensa", "garoa"),
    61: ("Chuva fraca", "chuva"), 63: ("Chuva moderada", "chuva"), 65: ("Chuva forte", "chuva"),
    66: ("Chuva congelante", "chuva"), 67: ("Chuva congelante forte", "chuva"),
    71: ("Neve fraca", "neve"), 73: ("Neve moderada", "neve"), 75: ("Neve forte", "neve"), 77: ("Grãos de neve", "neve"),
    80: ("Pancadas de chuva fracas", "chuva"), 81: ("Pancadas de chuva", "chuva"),
    82: ("Pancadas de chuva fortes", "chuva"), 85: ("Pancadas de neve", "neve"), 86: ("Pancadas de neve fortes", "neve"),
    95: ("Trovoadas", "tempestade"), 96: ("Trovoadas com granizo", "tempestade"),
    99: ("Trovoadas com granizo forte", "tempestade"),
}


class ErroFonte(Exception):
    """Falha ao consultar uma fonte externa. retry_after = segundos indicados pela fonte (HTTP 429)."""

    def __init__(self, mensagem, status=None, retry_after=None):
        super().__init__(mensagem)
        self.status = status
        self.retry_after = retry_after


# ==========================================================================
# HTTP
# ==========================================================================

def _sessao():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = AGENTE
    s.headers["Accept"] = "application/json"
    return s


def _get_json(url, params=None, cabecalhos=None, sessao=None, timeout=TIMEOUT, tentativas=2, dormir=time.sleep):
    """GET com certificado validado, tempo limite e uma nova tentativa apenas em falhas temporárias."""
    import requests
    sessao = sessao or _sessao()
    ultimo = None
    for n in range(tentativas):
        try:
            r = sessao.get(url, params=params, headers=cabecalhos or {}, timeout=timeout, verify=True)
        except requests.exceptions.SSLError as exc:  # nunca desativar a verificação
            raise ErroFonte(f"certificado HTTPS inválido ({type(exc).__name__})") from None
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            motivo = "tempo limite esgotado" if isinstance(exc, requests.exceptions.Timeout) else "sem conexão"
            ultimo = ErroFonte(f"{motivo} ({type(exc).__name__})")
            if n + 1 < tentativas:
                dormir(2)
                continue
            raise ultimo from None
        st = r.status_code
        if st == 429:
            espera = None
            try:
                espera = int(r.headers.get("Retry-After") or 0) or None
            except ValueError:
                espera = None
            raise ErroFonte("limite de consultas da fonte atingido (HTTP 429)", 429, espera)
        if 500 <= st < 600:
            ultimo = ErroFonte(f"fonte indisponível (HTTP {st})", st)
            if n + 1 < tentativas:
                dormir(2)
                continue
            raise ultimo
        if st != 200:
            raise ErroFonte(f"resposta inesperada (HTTP {st})", st)
        try:
            return r.json()
        except ValueError:
            raise ErroFonte("resposta inválida (JSON)", st) from None
    raise ultimo or ErroFonte("falha desconhecida")


def _num(v) -> Optional[float]:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


# ==========================================================================
# Relógio / fuso horário
# ==========================================================================

def fuso(nome: str):
    """(tzinfo, exato). Usa zoneinfo (pacote tzdata no Windows); sem ele, deslocamento fixo conhecido."""
    nome = nome or FUSO_PADRAO
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(nome), True
    except Exception:  # noqa: BLE001 - ZoneInfoNotFoundError / ImportError
        horas = OFFSET_FIXO.get(nome)
        if horas is None:
            return None, False
        return timezone(timedelta(hours=horas), f"UTC{horas:+03d}"), False


def agora_em(nome: str, base: datetime = None) -> datetime:
    tz, _ = fuso(nome)
    base = base or datetime.now(timezone.utc)
    if base.tzinfo is None:
        base = base.astimezone()
    return base.astimezone(tz) if tz else base.astimezone()


def data_extenso(d: datetime) -> str:
    return f"{DIAS_SEMANA[d.weekday()].capitalize()}, {d.day:02d} de {MESES[d.month - 1]} de {d.year}"


def saudacao(hora: int) -> str:
    if 5 <= hora < 12:
        return "Bom dia"
    if 12 <= hora < 18:
        return "Boa tarde"
    return "Boa noite"


def rotulo_fuso(nome: str, d: datetime) -> str:
    off = d.utcoffset()
    if off is None:
        return nome
    minutos = int(off.total_seconds() // 60)
    sinal = "+" if minutos >= 0 else "−"
    h, m = divmod(abs(minutos), 60)
    return f"{nome} · UTC{sinal}{h:02d}" + (f":{m:02d}" if m else "")


# ==========================================================================
# Clima — Open-Meteo
# ==========================================================================

def geocodificar(cidade: str, uf: str = "", sessao=None) -> dict:
    """Coordenadas e fuso de uma cidade brasileira (Open-Meteo Geocoding)."""
    if not (cidade or "").strip():
        raise ErroFonte("cidade não informada")
    dados = _get_json(GEOCODING, {"name": cidade.strip(), "count": 10, "language": "pt", "format": "json",
                                  "countryCode": "BR"}, sessao=sessao)
    resultados = dados.get("results") or []
    estado = UF_NOME.get((uf or "").upper())
    if estado:
        resultados = [r for r in resultados if (r.get("admin1") or "").lower() == estado.lower()]
    if not resultados:
        raise ErroFonte(f"cidade não encontrada: {cidade}{'/' + uf if uf else ''}")
    r = resultados[0]
    return {"cidade": r.get("name") or cidade, "uf": (uf or "").upper(), "latitude": r["latitude"],
            "longitude": r["longitude"], "fuso": r.get("timezone") or ""}


def clima(latitude, longitude, fuso_nome=FUSO_PADRAO, sessao=None) -> dict:
    dados = _get_json(OPEN_METEO, {
        "latitude": f"{float(latitude):.5f}", "longitude": f"{float(longitude):.5f}",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min", "timezone": fuso_nome or "auto", "forecast_days": 1,
    }, sessao=sessao)
    atual = dados.get("current") or {}
    diario = dados.get("daily") or {}
    if _num(atual.get("temperature_2m")) is None:
        raise ErroFonte("resposta sem temperatura atual")
    codigo = atual.get("weather_code")
    descricao, icone = WMO.get(codigo, ("Condição não informada", "nuvem"))

    def primeiro(lista):
        return _num(lista[0]) if isinstance(lista, list) and lista else None

    return {
        "temperatura": _num(atual.get("temperature_2m")),
        "sensacao": _num(atual.get("apparent_temperature")),
        "umidade": _num(atual.get("relative_humidity_2m")),
        "codigo": codigo, "condicao": descricao, "icone": icone, "dia": bool(atual.get("is_day", 1)),
        "minima": primeiro(diario.get("temperature_2m_min")),
        "maxima": primeiro(diario.get("temperature_2m_max")),
        "horario_fonte": atual.get("time") or "",          # horário local da medição (fuso informado)
        "fonte": "Open-Meteo",
    }


# ==========================================================================
# Câmbio — AwesomeAPI (mercado) com alternativa PTAX (Banco Central)
# ==========================================================================

def _ts_para_iso(ts) -> Optional[str]:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def cambio_awesome(chave: str = "", dias: int = 30, sessao=None) -> dict:
    """Dólar comercial (USD-BRL) de mercado + histórico diário real (sem interpolação)."""
    cab = {"x-api-key": chave} if chave else None
    sessao = sessao or _sessao()
    atual = _get_json(f"{AWESOME}/last/USD-BRL", cabecalhos=cab, sessao=sessao)
    q = (atual or {}).get("USDBRL") or {}
    valor = _num(q.get("bid"))
    if valor is None:
        raise ErroFonte("resposta sem cotação")
    historico = []
    try:
        serie = _get_json(f"{AWESOME}/daily/USD-BRL/{max(2, min(int(dias), 360))}", cabecalhos=cab, sessao=sessao,
                          tentativas=1)
        por_dia = {}
        for p in serie or []:
            v, iso = _num(p.get("bid")), _ts_para_iso(p.get("timestamp"))
            if v is not None and iso:
                dia = iso[:10]
                if dia not in por_dia or iso > por_dia[dia][0]:
                    por_dia[dia] = (iso, v)
        historico = [(dia, v) for dia, (_, v) in sorted(por_dia.items())]
    except ErroFonte:
        historico = []  # o gráfico some; nada é inventado
    return {
        "valor": valor, "compra": valor, "venda": _num(q.get("ask")),
        "variacao_pct": _num(q.get("pctChange")), "variacao": _num(q.get("varBid")),
        "maxima": _num(q.get("high")), "minima": _num(q.get("low")),
        "referencia": _ts_para_iso(q.get("timestamp")) or "",
        "referencia_texto": q.get("create_date") or "",
        "tipo": "mercado", "rotulo": "Dólar comercial — USD/BRL",
        "nota": "Cotação de mercado com possível atraso; não é a PTAX oficial.",
        "fonte": "AwesomeAPI", "historico": historico,
    }


def cambio_ptax(hoje: date = None, dias: int = 30, sessao=None) -> dict:
    """PTAX de venda (Banco Central). Taxa oficial de referência, publicada nos dias úteis."""
    hoje = hoje or date.today()
    inicio = hoje - timedelta(days=max(7, dias))
    dados = _get_json(PTAX, {"@dataInicial": f"'{inicio:%m-%d-%Y}'", "@dataFinalCotacao": f"'{hoje:%m-%d-%Y}'",
                             "$format": "json"}, sessao=sessao)
    linhas = [v for v in (dados or {}).get("value") or [] if _num(v.get("cotacaoVenda")) is not None]
    if not linhas:
        raise ErroFonte("PTAX sem cotações no período")
    linhas.sort(key=lambda v: v.get("dataHoraCotacao") or "")
    ult = linhas[-1]
    valor = _num(ult["cotacaoVenda"])
    ant = _num(linhas[-2]["cotacaoVenda"]) if len(linhas) > 1 else None
    variacao = (valor - ant) if ant else None
    return {
        "valor": valor, "compra": _num(ult.get("cotacaoCompra")), "venda": valor,
        "variacao_pct": (variacao / ant * 100) if ant else None, "variacao": variacao,
        "maxima": None, "minima": None,  # a PTAX é uma taxa única por dia: não há máxima/mínima
        "referencia": (ult.get("dataHoraCotacao") or "")[:19], "referencia_texto": "",
        "tipo": "ptax", "rotulo": "Dólar PTAX — USD/BRL",
        "nota": "Taxa oficial de referência (venda), publicada nos dias úteis; variação sobre a PTAX anterior.",
        "fonte": "Banco Central (PTAX)",
        "historico": [((v.get("dataHoraCotacao") or "")[:10], _num(v["cotacaoVenda"])) for v in linhas],
    }


def cambio(preferencia: str = "awesomeapi", chave: str = "", sessao=None) -> dict:
    """Consulta a fonte preferida; em falha, a alternativa. O resultado informa a fonte realmente usada."""
    ordem = [("awesomeapi", lambda: cambio_awesome(chave, sessao=sessao)), ("ptax", lambda: cambio_ptax(sessao=sessao))]
    if preferencia == "ptax":
        ordem.reverse()
    falhas = []
    for nome, func in ordem:
        try:
            r = func()
            if falhas:
                r["aviso"] = "Fonte principal indisponível: " + "; ".join(falhas)
            return r
        except ErroFonte as exc:
            falhas.append(f"{'AwesomeAPI' if nome == 'awesomeapi' else 'PTAX'}: {exc}")
    raise ErroFonte(" · ".join(falhas))
