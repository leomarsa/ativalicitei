"""
whatsapp_api.py - Cliente da Evolution API v2 (WhatsApp Connect).

Referência: documentação oficial (doc.evolution-api.com, OpenAPI v2) e código-fonte v2.3.x:
  * autenticação pelo cabeçalho ``apikey`` (chave global AUTHENTICATION_API_KEY do servidor);
  * GET  /                                   -> {status, message, version, ...}   (verificação do servidor)
  * POST /instance/create                    -> {instance:{instanceName, instanceId, status}, hash:{apikey}}
  * GET  /instance/connect/{inst}            -> {pairingCode, code, base64 (QR Code em data URL), count}
  * GET  /instance/connectionState/{inst}    -> {instance:{instanceName, state: open|connecting|close}}
  * GET  /instance/fetchInstances            -> lista de instâncias
  * PUT  /instance/restart/{inst}  · DELETE /instance/logout/{inst} · DELETE /instance/delete/{inst}
  * POST /message/sendText/{inst}            {number, text}
  * POST /message/sendMedia/{inst}           {number, mediatype:"document", mimetype, media(base64), fileName, caption}
  * POST /webhook/set/{inst}                 {"webhook": {enabled, url, headers, byEvents, base64, events}}
  * GET  /webhook/find/{inst}

Regras:
  * HTTPS obrigatório fora da rede local (a chave trafega em todas as requisições);
  * a chave nunca aparece em mensagens de erro, logs ou no banco;
  * erros 4xx não são repetidos automaticamente (somente rede, 429 e 5xx são "repetíveis");
  * este módulo não decide nada sozinho: só executa a chamada pedida pela interface, pela fila ou pelo Worker.
"""

from __future__ import annotations

import base64
import ipaddress
import os
import re
from typing import Optional
from urllib.parse import quote, urlparse

import requests

AGENTE = "AtivaLICITEI-WhatsAppConnect/2.7"
EVENTOS_WEBHOOK = ("MESSAGES_UPSERT", "CONNECTION_UPDATE", "QRCODE_UPDATED")
LIMITE_PDF_MB = 16                       # documentos maiores não são enviados pelo WhatsApp Connect
ESTADOS = {"open": "Conectado", "connecting": "Conectando", "close": "Desconectado", "closed": "Desconectado",
           "refused": "Recusado"}


class ErroEvolution(Exception):
    """tipo: config | auth | nao_encontrado | conflito | limite | servidor | rede | instancia | resposta"""

    def __init__(self, mensagem, tipo="resposta", status=None, repetivel=False, retry_after=None, incerto=False):
        super().__init__(mensagem)
        self.tipo, self.status, self.repetivel, self.retry_after = tipo, status, repetivel, retry_after
        # incerto = a requisição pode ter chegado ao servidor (tempo esgotado na leitura): não reenviar às cegas
        self.incerto = incerto


# --------------------------------------------------------------------------
# Validações
# --------------------------------------------------------------------------

def _host_local(host: str) -> bool:
    if not host:
        return False
    if host.lower() in ("localhost",) or host.lower().endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def validar_url(url: str) -> str:
    """Normaliza a URL do servidor. HTTP só é aceito em localhost / rede privada."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise ErroEvolution("Informe a URL da Evolution API.", "config")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ErroEvolution("URL inválida. Exemplo: https://evolution.seudominio.com.br", "config")
    if p.username or p.password:
        raise ErroEvolution("Não coloque usuário/senha na URL; use o campo API Key.", "config")
    if p.query or p.fragment:
        raise ErroEvolution("A URL do servidor não deve ter parâmetros (?…) nem #.", "config")
    if p.scheme == "http" and not _host_local(p.hostname):
        raise ErroEvolution("Use HTTPS: a API Key seria enviada sem criptografia. HTTP só é aceito para "
                            "servidores na rede local (localhost, 192.168.x.x, 10.x.x.x…).", "config")
    return url


def validar_instancia(nome: str) -> str:
    nome = (nome or "").strip()
    if not nome:
        raise ErroEvolution("Informe o nome da instância.", "config")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,60}", nome):
        raise ErroEvolution("O nome da instância aceita letras, números, ponto, hífen e sublinhado "
                            "(sem espaços), até 60 caracteres.", "config")
    return nome


def normalizar_numero(numero: str) -> str:
    """Somente dígitos, com DDI. Números brasileiros sem DDI (10 ou 11 dígitos) recebem 55."""
    dig = re.sub(r"\D", "", numero or "")
    if dig.startswith("00"):
        dig = dig[2:]
    if len(dig) in (10, 11) and not dig.startswith("55"):
        dig = "55" + dig
    if not 10 <= len(dig) <= 15:
        raise ErroEvolution("Número de WhatsApp inválido. Use DDI + DDD + número (ex.: 5565999998888).", "config")
    return dig


def numero_do_jid(jid: str) -> str:
    """'5565999998888@s.whatsapp.net' -> '5565999998888' ('' para grupos, listas e canais)."""
    jid = jid or ""
    if not jid.endswith("@s.whatsapp.net") and not jid.endswith("@c.us"):
        return ""
    return re.sub(r"\D", "", jid.split("@")[0].split(":")[0])


def formatar_numero(numero: str) -> str:
    d = re.sub(r"\D", "", numero or "")
    if d.startswith("55") and len(d) in (12, 13):
        return f"+55 ({d[2:4]}) {d[4:-4]}-{d[-4:]}"
    return f"+{d}" if d else ""


def mascarar_numero(numero: str) -> str:
    d = re.sub(r"\D", "", numero or "")
    return (d[:4] + "•" * max(0, len(d) - 8) + d[-4:]) if len(d) > 8 else d


# --------------------------------------------------------------------------
# Cliente
# --------------------------------------------------------------------------

class ClienteEvolution:
    def __init__(self, url: str, chave: str, timeout: int = 20, sessao=None):
        self.url = validar_url(url)
        if not (chave or "").strip():
            raise ErroEvolution("Informe a API Key da Evolution API.", "config")
        self._chave = chave.strip()
        self.timeout = timeout
        self.sessao = sessao or requests.Session()

    def __repr__(self):  # nunca expõe a chave
        return f"ClienteEvolution({self.url!r})"

    # ------------------------------------------------------------ transporte
    def _req(self, metodo: str, caminho: str, json_=None, params=None, timeout=None):
        url = self.url + caminho
        cab = {"apikey": self._chave, "Accept": "application/json", "User-Agent": AGENTE}
        try:
            r = self.sessao.request(metodo, url, json=json_, params=params, headers=cab,
                                    timeout=timeout or self.timeout)
        except requests.exceptions.SSLError as exc:
            raise ErroEvolution("Falha no certificado HTTPS do servidor Evolution (a verificação de certificado "
                                "permanece ativa).", "rede") from exc
        except requests.exceptions.ConnectTimeout as exc:
            raise ErroEvolution("O servidor Evolution não respondeu dentro do tempo limite de conexão.", "rede",
                                repetivel=True) from exc
        except requests.exceptions.Timeout as exc:
            raise ErroEvolution("O servidor Evolution não respondeu dentro do tempo limite.", "rede",
                                repetivel=True, incerto=metodo.upper() == "POST") from exc
        except requests.exceptions.ConnectionError as exc:
            raise ErroEvolution("Não foi possível conectar ao servidor Evolution. Verifique a URL e a internet.",
                                "rede", repetivel=True) from exc
        except requests.exceptions.RequestException as exc:
            raise ErroEvolution(f"Erro de comunicação: {type(exc).__name__}", "rede", repetivel=True) from exc
        if 200 <= r.status_code < 300:
            if not r.content:
                return {}
            try:
                return r.json()
            except ValueError as exc:
                raise ErroEvolution("O servidor respondeu em formato inesperado (não é JSON). Confira se a URL "
                                    "aponta para a Evolution API.", "resposta", r.status_code) from exc
        raise self._erro(r)

    @staticmethod
    def _detalhe(r) -> str:
        try:
            d = r.json()
        except ValueError:
            return ""
        resp = d.get("response") if isinstance(d, dict) else None
        msg = resp.get("message") if isinstance(resp, dict) else (d.get("message") if isinstance(d, dict) else "")
        if isinstance(msg, list):
            msg = "; ".join(str(m if not isinstance(m, (dict, list)) else m) for m in msg)
        return str(msg or (d.get("error") if isinstance(d, dict) else "") or "")[:300]

    def _erro(self, r) -> ErroEvolution:
        st, det = r.status_code, self._detalhe(r)
        sufixo = f" ({det})" if det else ""
        if st == 401:
            return ErroEvolution("API Key recusada pelo servidor Evolution (HTTP 401).", "auth", st)
        if st == 403:
            return ErroEvolution(f"Operação não permitida pelo servidor (HTTP 403){sufixo}.", "conflito", st)
        baixo = det.lower()
        if any(x in baixo for x in ("connection closed", "not connected", "disconnected", "desconectad")):
            return ErroEvolution("A instância do WhatsApp está desconectada. Reconecte em WhatsApp Connect "
                                 "(as mensagens continuam na fila).", "instancia", st, True)
        if st == 404:
            return ErroEvolution(f"Recurso não encontrado (HTTP 404){sufixo}. Confira o nome da instância e a "
                                 "versão da API.", "nao_encontrado", st)
        if st == 429:
            ra = r.headers.get("Retry-After")
            return ErroEvolution("Limite de requisições do servidor atingido (HTTP 429).", "limite", st, True,
                                 int(ra) if ra and ra.isdigit() else None)
        if st >= 500:
            return ErroEvolution(f"Erro no servidor Evolution (HTTP {st}){sufixo}.", "servidor", st, True)
        return ErroEvolution(f"Requisição recusada (HTTP {st}){sufixo}.", "config", st)

    # ------------------------------------------------------------ servidor
    def verificar(self) -> dict:
        """GET / : confirma que é uma Evolution API e devolve a versão."""
        d = self._req("GET", "/")
        if not isinstance(d, dict) or ("version" not in d and "message" not in d):
            raise ErroEvolution("A URL respondeu, mas não parece ser uma Evolution API.", "resposta")
        return {"versao": str(d.get("version") or ""), "mensagem": str(d.get("message") or "")}

    def instancias(self) -> list:
        d = self._req("GET", "/instance/fetchInstances")
        lista = d if isinstance(d, list) else (d.get("instances") or d.get("response") or []) if isinstance(d, dict) else []
        saida = []
        for i in lista:
            inst = i.get("instance", i) if isinstance(i, dict) else {}
            nome = inst.get("instanceName") or inst.get("name") or ""
            if not nome:
                continue
            estado = inst.get("connectionStatus") or inst.get("status") or inst.get("state") or ""
            dono = inst.get("ownerJid") or inst.get("owner") or ""
            saida.append({"nome": nome, "id": inst.get("instanceId") or inst.get("id") or "",
                          "estado": estado, "numero": numero_do_jid(dono) or re.sub(r"\D", "", inst.get("number") or ""),
                          "perfil": inst.get("profileName") or "", "integracao": inst.get("integration") or ""})
        return saida

    # ------------------------------------------------------------ instâncias
    def criar_instancia(self, nome: str, integracao: str = "WHATSAPP-BAILEYS") -> dict:
        nome = validar_instancia(nome)
        corpo = {"instanceName": nome, "integration": integracao, "qrcode": True,
                 "rejectCall": False, "groupsIgnore": True, "alwaysOnline": False, "readMessages": False,
                 "readStatus": False, "syncFullHistory": False}
        d = self._req("POST", "/instance/create", corpo, timeout=max(self.timeout, 40))
        inst = d.get("instance", {}) if isinstance(d, dict) else {}
        qr = d.get("qrcode") if isinstance(d, dict) else None
        return {"nome": inst.get("instanceName", nome), "id": inst.get("instanceId", ""),
                "estado": inst.get("status", ""), "qrcode": _qr(qr) if isinstance(qr, dict) else None}

    def conectar(self, nome: str, numero: str = "") -> dict:
        """Gera o QR Code (base64 PNG) e/ou código de pareamento."""
        params = {"number": normalizar_numero(numero)} if numero else None
        d = self._req("GET", f"/instance/connect/{quote(validar_instancia(nome))}", params=params)
        if isinstance(d, dict) and d.get("instance", {}).get("state") == "open":
            return {"conectado": True, "png": None, "pareamento": "", "codigo": ""}
        return dict(_qr(d), conectado=False)

    def estado(self, nome: str) -> str:
        d = self._req("GET", f"/instance/connectionState/{quote(validar_instancia(nome))}")
        inst = d.get("instance", d) if isinstance(d, dict) else {}
        return str(inst.get("state") or inst.get("status") or "")

    def reiniciar(self, nome: str) -> dict:
        return self._req("PUT", f"/instance/restart/{quote(validar_instancia(nome))}")

    def desconectar(self, nome: str) -> dict:
        return self._req("DELETE", f"/instance/logout/{quote(validar_instancia(nome))}")

    def excluir_instancia(self, nome: str) -> dict:
        return self._req("DELETE", f"/instance/delete/{quote(validar_instancia(nome))}")

    # ------------------------------------------------------------ mensagens
    def enviar_texto(self, instancia: str, numero: str, texto: str) -> dict:
        texto = (texto or "").strip()
        if not texto:
            raise ErroEvolution("Mensagem vazia.", "config")
        corpo = {"number": normalizar_numero(numero), "text": texto[:4000], "linkPreview": False}
        d = self._req("POST", f"/message/sendText/{quote(validar_instancia(instancia))}", corpo)
        return _envio(d)

    def enviar_documento(self, instancia: str, numero: str, caminho: str, legenda: str = "",
                         nome_arquivo: str = "") -> dict:
        if not caminho or not os.path.isfile(caminho):
            raise ErroEvolution("Arquivo não encontrado para envio.", "config")
        tam = os.path.getsize(caminho)
        if tam > LIMITE_PDF_MB * 1024 * 1024:
            raise ErroEvolution(f"Documento maior que {LIMITE_PDF_MB} MB.", "config")
        with open(caminho, "rb") as f:
            dados = f.read()
        if not dados.startswith(b"%PDF"):
            raise ErroEvolution("Somente documentos PDF podem ser enviados.", "config")
        nome = nome_arquivo or os.path.basename(caminho)
        if not nome.lower().endswith(".pdf"):
            nome += ".pdf"
        corpo = {"number": normalizar_numero(numero), "mediatype": "document", "mimetype": "application/pdf",
                 "caption": (legenda or "")[:1000], "media": base64.b64encode(dados).decode("ascii"),
                 "fileName": nome}
        d = self._req("POST", f"/message/sendMedia/{quote(validar_instancia(instancia))}", corpo,
                      timeout=max(self.timeout, 90))
        return _envio(d)

    def buscar_mensagens(self, instancia: str, numero: str, desde_ts: int = None, limite: int = 20) -> list:
        """POST /chat/findMessages: mensagens RECEBIDAS de um número (modo "consulta periódica", alternativa ao
        webhook quando o computador não pode receber conexões da internet). Exige que o servidor guarde as
        mensagens (DATABASE_SAVE_DATA_NEW_MESSAGE=true)."""
        onde = {"key": {"remoteJid": f"{normalizar_numero(numero)}@s.whatsapp.net"}}
        if desde_ts:
            from datetime import datetime, timedelta
            onde["messageTimestamp"] = {"gte": datetime.fromtimestamp(desde_ts).isoformat(),
                                        "lte": (datetime.now() + timedelta(minutes=5)).isoformat()}
        d = self._req("POST", f"/chat/findMessages/{quote(validar_instancia(instancia))}",
                      {"where": onde, "offset": max(1, min(int(limite), 50)), "page": 1})
        regs = (d.get("messages") or {}).get("records") if isinstance(d, dict) else None
        if regs is None and isinstance(d, list):
            regs = d
        saida = []
        for m in regs or []:
            if not isinstance(m, dict):
                continue
            chave = m.get("key") or {}
            if chave.get("fromMe"):
                continue
            saida.append({"id": chave.get("id") or m.get("id") or "", "jid": chave.get("remoteJid") or "",
                          "jid_alt": chave.get("remoteJidAlt") or "", "nome": m.get("pushName") or "",
                          "texto": texto_da_mensagem(m.get("message")), "tipo": m.get("messageType") or "",
                          "ts": _int(m.get("messageTimestamp"))})
        return saida

    # ------------------------------------------------------------ webhook
    def configurar_webhook(self, instancia: str, url: str, segredo: str, ativo: bool = True) -> dict:
        p = urlparse((url or "").strip())
        if p.scheme not in ("http", "https") or not p.hostname:
            raise ErroEvolution("Informe a URL de retorno (webhook) começando com https://", "config")
        corpo = {"webhook": {"enabled": bool(ativo), "url": url.strip(), "byEvents": False, "base64": False,
                             "headers": {"X-AtivaLICITEI-Token": segredo, "Content-Type": "application/json"},
                             "events": list(EVENTOS_WEBHOOK)}}
        return self._req("POST", f"/webhook/set/{quote(validar_instancia(instancia))}", corpo)

    def consultar_webhook(self, instancia: str) -> dict:
        d = self._req("GET", f"/webhook/find/{quote(validar_instancia(instancia))}") or {}
        if not isinstance(d, dict):
            return {}
        return {"ativo": bool(d.get("enabled")), "url": d.get("url") or "", "eventos": d.get("events") or []}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def texto_da_mensagem(msg) -> str:
    """Somente texto: conversation / extendedTextMessage / legenda. Mídia, áudio etc. -> ''."""
    if not isinstance(msg, dict):
        return ""
    for caminho in (("conversation",), ("extendedTextMessage", "text"), ("imageMessage", "caption"),
                    ("documentMessage", "caption"), ("ephemeralMessage", "message", "conversation"),
                    ("ephemeralMessage", "message", "extendedTextMessage", "text")):
        v = msg
        for k in caminho:
            v = v.get(k) if isinstance(v, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _qr(d) -> dict:
    d = d if isinstance(d, dict) else {}
    b64 = d.get("base64") or ""
    if isinstance(b64, str) and b64.startswith("data:"):
        b64 = b64.split(",", 1)[-1]
    return {"png": b64 or None, "pareamento": d.get("pairingCode") or "", "codigo": d.get("code") or "",
            "tentativa": d.get("count")}


def _envio(d) -> dict:
    d = d if isinstance(d, dict) else {}
    chave = d.get("key") or {}
    return {"id": chave.get("id") or "", "status": d.get("status") or "", "jid": chave.get("remoteJid") or ""}


def nome_estado(estado: Optional[str]) -> str:
    return ESTADOS.get((estado or "").lower(), estado or "Não verificado")
