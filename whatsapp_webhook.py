"""
whatsapp_webhook.py - Recebimento de mensagens do WhatsApp Connect.

Dois modos (Configurações › WhatsApp Connect › Webhook):
  * webhook  - receptor HTTP local (executado pelo Worker). A Evolution API chama a URL de retorno com o cabeçalho
               X-AtivaLICITEI-Token; sem o token correto a requisição é recusada (401). Aceita somente POST JSON
               de até 1 MB, da instância configurada, e só os eventos messages.upsert / connection.update /
               qrcode.updated. O conteúdo bruto NÃO é gravado (ele traz a chave da instância).
  * consulta - sem expor o computador à internet: o Worker consulta periodicamente as mensagens recebidas
               dos números autorizados (POST /chat/findMessages).

As mensagens aceitas são apenas registradas (whatsapp_dados.registrar_recebida). Quem interpreta é o agente
(agente_whatsapp.py), que só reconhece intenções do AtivaLICITEI: nenhum texto recebido é executado como
comando do sistema operacional.
"""

from __future__ import annotations

import hmac
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import whatsapp_api as W
import whatsapp_dados as D

CABECALHO_TOKEN = "X-AtivaLICITEI-Token"
CAMINHO = "/webhook/evolution"
LIMITE_CORPO = 1024 * 1024
EVENTOS = {"messages.upsert", "connection.update", "qrcode.updated"}


def _evento(nome: str) -> str:
    return (nome or "").strip().lower().replace("_", ".")


def _token_valido(recebido: str) -> bool:
    esperado = D.segredo_webhook(criar=False)
    if not esperado or not recebido:
        return False
    return hmac.compare_digest(recebido.encode("utf-8"), esperado.encode("utf-8"))


def processar(corpo: bytes, cabecalhos: dict, caminho: str = CAMINHO, ip: str = "", agora: datetime = None) -> tuple:
    """Valida e registra uma chamada do webhook. Retorna (status_http, resposta_dict)."""
    cab = {k.lower(): v for k, v in (cabecalhos or {}).items()}
    rota = urlparse(caminho or "").path.rstrip("/")
    token = cab.get(CABECALHO_TOKEN.lower(), "")
    if rota.startswith(CAMINHO + "/"):          # compatibilidade: token no final da URL
        token = token or rota[len(CAMINHO) + 1:]
        rota = CAMINHO
    if rota != CAMINHO:
        return 404, {"erro": "não encontrado"}
    if not _token_valido(token):
        D.registrar_evento("", "", False, "token inválido ou ausente", ip)
        return 401, {"erro": "não autorizado"}
    if not D.ligado("ativo"):
        D.registrar_evento("", "", False, "integração desativada", ip)
        return 200, {"status": "ignorado"}
    if len(corpo or b"") > LIMITE_CORPO:
        return 413, {"erro": "conteúdo muito grande"}
    try:
        dados = json.loads((corpo or b"").decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        D.registrar_evento("", "", False, "JSON inválido", ip)
        return 400, {"erro": "JSON inválido"}
    if not isinstance(dados, dict):
        return 400, {"erro": "formato inválido"}
    evento, instancia = _evento(dados.get("event")), str(dados.get("instance") or "")
    if instancia != D.obter("instancia"):
        D.registrar_evento(evento, instancia, False, "instância diferente da configurada", ip)
        return 200, {"status": "ignorado"}
    if evento not in EVENTOS:
        D.registrar_evento(evento, instancia, True, "evento não utilizado", ip)
        return 200, {"status": "ignorado"}
    if evento == "connection.update":
        estado = str((dados.get("data") or {}).get("state") or "")
        D.registrar_estado_instancia(estado, agora)
        D.registrar_evento(evento, instancia, True, f"estado: {estado}", ip)
        return 200, {"status": "ok"}
    if evento == "qrcode.updated":
        D.registrar_evento(evento, instancia, True, "QR Code atualizado", ip)
        return 200, {"status": "ok"}
    itens = dados.get("data")
    itens = itens if isinstance(itens, list) else [itens]
    resumo = []
    for m in itens:
        resumo.append(registrar_mensagem(instancia, m, agora))
    D.registrar_evento(evento, instancia, True, ", ".join(resumo)[:200], ip)
    return 200, {"status": "ok"}


def registrar_mensagem(instancia: str, m, agora=None) -> str:
    if not isinstance(m, dict):
        return "ignorada (formato)"
    chave = m.get("key") or {}
    if chave.get("fromMe"):
        return "ignorada (enviada por esta conta)"
    jid = chave.get("remoteJid") or ""
    if "@lid" in jid and (chave.get("remoteJidAlt") or chave.get("senderPn")):
        jid = chave.get("remoteJidAlt") or chave.get("senderPn")
    numero = W.numero_do_jid(jid)
    if not numero:
        return "ignorada (grupo, lista ou canal)"
    texto = W.texto_da_mensagem(m.get("message"))
    mid, status = D.registrar_recebida(instancia, numero, texto, chave.get("id") or "", m.get("pushName") or "", agora)
    return "duplicada" if mid is None else status


# ==========================================================================
# Modo "consulta periódica"
# ==========================================================================

def consultar(cli: W.ClienteEvolution = None, agora=None) -> dict:
    """Busca mensagens recebidas dos números autorizados (modo consulta). Duplicadas são descartadas pelo
    índice único (instância + id da mensagem)."""
    res = {"novas": 0, "erros": 0}
    if not D.ligado("ativo") or D.obter("recebimento") != "consulta":
        return res
    cli = cli or D.cliente()
    instancia = D.obter("instancia")
    agora_ts = int((agora or datetime.now()).timestamp())
    ultimo = D.obter("consulta_ultimo_ts")
    desde = int(ultimo) - 120 if ultimo.isdigit() else agora_ts - 3600   # primeira vez: última hora
    for a in D.autorizados(True):
        if not a["usar_agente"]:
            continue
        try:
            lista = cli.buscar_mensagens(instancia, a["numero"], desde)
        except W.ErroEvolution:
            res["erros"] += 1
            continue
        for m in sorted(lista, key=lambda x: x.get("ts") or 0):
            if m.get("ts") and m["ts"] < desde:
                continue
            mid, _ = D.registrar_recebida(instancia, a["numero"], m["texto"], m["id"], m["nome"], agora)
            if mid:
                res["novas"] += 1
    if not res["erros"]:
        D.salvar("consulta_ultimo_ts", agora_ts)
    return res


# ==========================================================================
# Servidor HTTP local
# ==========================================================================

class _Manipulador(BaseHTTPRequestHandler):
    server_version = "AtivaLICITEI"
    sys_version = ""

    def log_message(self, *args):  # não registra caminhos (podem conter o token) nem IPs no console
        pass

    def _responder(self, status, dados):
        corpo = json.dumps(dados).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):  # noqa: N802
        if urlparse(self.path).path == "/saude":
            self._responder(200, {"status": "ok", "servico": "AtivaLICITEI WhatsApp Connect"})
        else:
            self._responder(404, {"erro": "não encontrado"})

    def do_POST(self):  # noqa: N802
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            tamanho = -1
        if tamanho < 0 or tamanho > LIMITE_CORPO:
            self._responder(413, {"erro": "conteúdo muito grande"})
            return
        corpo = self.rfile.read(tamanho) if tamanho else b""
        try:
            status, resp = processar(corpo, dict(self.headers.items()), self.path, self.client_address[0])
        except Exception:  # noqa: BLE001 - nunca derruba o receptor
            status, resp = 500, {"erro": "falha interna"}
        self._responder(status, resp)

    def do_PUT(self):  # noqa: N802
        self._responder(405, {"erro": "método não permitido"})

    do_DELETE = do_PATCH = do_PUT


class Receptor:
    """Receptor HTTP em thread própria. Usado pelo Worker (e pelos testes)."""

    def __init__(self, host: str = None, porta: int = None):
        self.host = host or D.obter("webhook_host") or "127.0.0.1"
        self.porta = int(porta if porta is not None else D.inteiro("webhook_porta", 0, 65535))
        self.servidor = None
        self.thread = None

    def iniciar(self):
        self.servidor = ThreadingHTTPServer((self.host, self.porta), _Manipulador)
        self.servidor.daemon_threads = True
        self.porta = self.servidor.server_address[1]
        self.thread = threading.Thread(target=self.servidor.serve_forever, name="webhook", daemon=True)
        self.thread.start()
        return self

    def parar(self):
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()
            self.servidor = None

    @property
    def ativo(self) -> bool:
        return self.servidor is not None
