"""
rotas.py - Serviços web de endereço e rota (ViaCEP, Google Maps Routes API, OpenRouteService).

* Apenas a biblioteca padrão (urllib) — nada novo para instalar.
* Chaves de API ficam no cofre criptografado (segredos.py → credenciais.py), nunca em texto puro nem em logs.
* A distância retornada é SEMPRE a rodoviária calculada pelo serviço. Quando nenhum serviço está
  configurado, o usuário digita a distância (modo manual). Nenhuma distância é estimada.
* Somente o necessário é enviado: endereço/coordenadas de origem e destino (nada da licitação).
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

import segredos

URL_VIACEP = "https://viacep.com.br/ws/{cep}/json/"
URL_GOOGLE = "https://routes.googleapis.com/directions/v2:computeRoutes"
URL_ORS_ROTA = "https://api.openrouteservice.org/v2/directions/driving-car"
URL_ORS_GEO = "https://api.openrouteservice.org/geocode/search"

PROVEDORES = (("manual", "Manual (digitar distância e pedágios)"),
              ("google", "Google Maps — Routes API (calcula pedágios)"),
              ("ors", "OpenRouteService (gratuito, sem pedágios)"))
NOME_PROVEDOR = dict(PROVEDORES)
SEGREDO = {"google": "rotas_google", "ors": "rotas_ors"}
TIMEOUT = 20


class ErroRota(Exception):
    pass


@dataclass
class ResultadoRota:
    distancia_km: Decimal
    tempo_min: Optional[Decimal]
    pedagio: Optional[Decimal]          # valor de ida; None = serviço não informou
    moeda_pedagio: str = ""
    fonte: str = "manual"
    aviso: str = ""


def _http(url, dados=None, cabecalhos=None, timeout=TIMEOUT):
    """GET (dados=None) ou POST JSON. Retorna o JSON decodificado. Substituível nos testes."""
    corpo = None if dados is None else json.dumps(dados).encode("utf-8")
    req = urllib.request.Request(url, data=corpo, method="GET" if corpo is None else "POST")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", "AtivaLICITEI/2")
    if corpo is not None:
        req.add_header("Content-Type", "application/json")
    for k, v in (cabecalhos or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URLs fixas https)
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detalhe = ""
        try:
            detalhe = exc.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa: BLE001
            pass
        raise ErroRota(_msg_http(exc.code, detalhe)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ErroRota(f"Sem conexão com o serviço ({getattr(exc, 'reason', exc)}).") from None
    except json.JSONDecodeError:
        raise ErroRota("O serviço devolveu uma resposta inválida.") from None


def _msg_http(codigo, detalhe):
    if codigo in (401, 403):
        return "Chave de API recusada pelo serviço de rotas (verifique a chave e se a API está ativada)."
    if codigo == 429:
        return "Limite de consultas do serviço de rotas atingido. Tente mais tarde ou digite a distância."
    if codigo == 404:
        return "Rota não encontrada para esses endereços."
    return f"Erro {codigo} no serviço de rotas. {detalhe}".strip()


# ==========================================================================
# CEP
# ==========================================================================

def limpar_cep(cep) -> str:
    return re.sub(r"\D", "", cep or "")


def formatar_cep(cep) -> str:
    c = limpar_cep(cep)
    return f"{c[:5]}-{c[5:]}" if len(c) == 8 else (cep or "")


def consultar_cep(cep) -> dict:
    """ViaCEP -> {cep, logradouro, complemento, bairro, municipio, uf}."""
    c = limpar_cep(cep)
    if len(c) != 8:
        raise ErroRota("O CEP deve ter 8 dígitos.")
    d = _http(URL_VIACEP.format(cep=c))
    if not isinstance(d, dict) or d.get("erro") in (True, "true"):
        raise ErroRota("CEP não encontrado.")
    return {"cep": formatar_cep(d.get("cep") or c), "logradouro": d.get("logradouro") or "",
            "complemento": d.get("complemento") or "", "bairro": d.get("bairro") or "",
            "municipio": d.get("localidade") or "", "uf": d.get("uf") or ""}


# ==========================================================================
# Endereços
# ==========================================================================

def texto_endereco(e: dict) -> str:
    """Endereço em uma linha (para geocodificação e telas)."""
    partes = []
    rua = ", ".join(x for x in ((e.get("logradouro") or "").strip(), (e.get("numero") or "").strip()) if x)
    for x in (rua, e.get("bairro"), e.get("municipio")):
        if x and x.strip():
            partes.append(x.strip())
    if (e.get("uf") or "").strip():
        partes.append(e["uf"].strip())
    if limpar_cep(e.get("cep")):
        partes.append(formatar_cep(e.get("cep")))
    texto = " - ".join(partes) if partes else (e.get("endereco") or "").strip()
    if texto and "brasil" not in texto.lower():
        texto += ", Brasil"
    return texto


def coordenadas(e: dict):
    try:
        lat, lon = e.get("latitude"), e.get("longitude")
        if lat in (None, "") or lon in (None, ""):
            return None
        lat, lon = float(str(lat).replace(",", ".")), float(str(lon).replace(",", "."))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        return lat, lon
    except (TypeError, ValueError):
        return None


def tem_local(e: dict) -> bool:
    return coordenadas(e) is not None or bool(texto_endereco(e))


# ==========================================================================
# Provedores de rota
# ==========================================================================

def _ponto_google(e):
    c = coordenadas(e)
    if c:
        return {"location": {"latLng": {"latitude": c[0], "longitude": c[1]}}}
    return {"address": texto_endereco(e)}


def _segundos(texto) -> Optional[Decimal]:
    m = re.match(r"^(\d+(?:\.\d+)?)s$", str(texto or ""))
    return Decimal(m.group(1)) if m else None


def rota_google(origem: dict, destino: dict, chave: str) -> ResultadoRota:
    corpo = {"origin": _ponto_google(origem), "destination": _ponto_google(destino), "travelMode": "DRIVE",
             "routingPreference": "TRAFFIC_UNAWARE", "extraComputations": ["TOLLS"],
             "routeModifiers": {"vehicleInfo": {"emissionType": "GASOLINE"}},
             "languageCode": "pt-BR", "units": "METRIC"}
    d = _http(URL_GOOGLE, corpo, {"X-Goog-Api-Key": chave,
                                  "X-Goog-FieldMask": "routes.duration,routes.distanceMeters,"
                                                      "routes.travelAdvisory.tollInfo"})
    rotas = (d or {}).get("routes") or []
    if not rotas or "distanceMeters" not in rotas[0]:
        raise ErroRota("O Google Maps não encontrou rota entre esses endereços.")
    r = rotas[0]
    km = (Decimal(str(r["distanceMeters"])) / 1000).quantize(Decimal("0.1"))
    seg = _segundos(r.get("duration"))
    tempo = (seg / 60).quantize(Decimal("1")) if seg is not None else None
    pedagio, moeda, aviso = None, "", ""
    info = (r.get("travelAdvisory") or {}).get("tollInfo")
    if info is None:
        aviso = "O Google não informou pedágios para esta rota (confira e digite, se houver)."
    else:
        precos = info.get("estimatedPrice") or []
        brl = [p for p in precos if p.get("currencyCode") == "BRL"] or precos
        if brl:
            p = brl[0]
            pedagio = Decimal(str(p.get("units") or "0")) + Decimal(int(p.get("nanos") or 0)) / Decimal(10 ** 9)
            pedagio = pedagio.quantize(Decimal("0.01"))
            moeda = p.get("currencyCode") or ""
        else:
            aviso = "A rota tem pedágio, mas o Google não informou o valor. Digite o valor."
    return ResultadoRota(km, tempo, pedagio, moeda, "google", aviso)


def geocodificar_ors(e: dict, chave: str):
    c = coordenadas(e)
    if c:
        return c
    texto = texto_endereco(e)
    if not texto:
        raise ErroRota("Endereço vazio: informe o endereço ou as coordenadas.")
    url = URL_ORS_GEO + "?" + urllib.parse.urlencode({"api_key": chave, "text": texto,
                                                      "boundary.country": "BR", "size": 1})
    d = _http(url)
    feats = (d or {}).get("features") or []
    if not feats:
        raise ErroRota(f"Endereço não localizado: {texto}")
    lon, lat = feats[0]["geometry"]["coordinates"][:2]
    return float(lat), float(lon)


def rota_ors(origem: dict, destino: dict, chave: str) -> ResultadoRota:
    a, b = geocodificar_ors(origem, chave), geocodificar_ors(destino, chave)
    d = _http(URL_ORS_ROTA, {"coordinates": [[a[1], a[0]], [b[1], b[0]]], "units": "m"},
              {"Authorization": chave})
    rotas = (d or {}).get("routes") or []
    if not rotas:
        raise ErroRota("O OpenRouteService não encontrou rota entre esses endereços.")
    s = rotas[0].get("summary") or {}
    if "distance" not in s:
        raise ErroRota("O OpenRouteService não devolveu a distância.")
    km = (Decimal(str(s["distance"])) / 1000).quantize(Decimal("0.1"))
    tempo = (Decimal(str(s["duration"])) / 60).quantize(Decimal("1")) if "duration" in s else None
    return ResultadoRota(km, tempo, None, "", "ors",
                         "O OpenRouteService não calcula pedágios: digite o valor, se houver.")


def calcular_rota(origem: dict, destino: dict, provedor: str) -> ResultadoRota:
    if provedor not in ("google", "ors"):
        raise ErroRota("Nenhum serviço de rotas configurado. Digite a distância rodoviária ou configure "
                       "o serviço em Configurações › Dados da empresa › Rotas e mapas.")
    if not tem_local(origem):
        raise ErroRota("Origem sem endereço. Preencha os dados da empresa ou do local de saída.")
    if not tem_local(destino):
        raise ErroRota("Destino sem endereço. Preencha o endereço de entrega/execução.")
    chave = segredos.obter(SEGREDO[provedor])
    if not chave:
        raise ErroRota(f"Chave de API do {NOME_PROVEDOR[provedor].split(' —')[0].split(' (')[0]} não configurada.")
    return rota_google(origem, destino, chave) if provedor == "google" else rota_ors(origem, destino, chave)
