"""
whatsapp_dados.py - Configuração, números autorizados, fila de envio e histórico do WhatsApp Connect.

Regras de segurança:
  * a integração nasce DESATIVADA; nada é enviado enquanto o usuário não a ativar;
  * a API Key da Evolution e o segredo do webhook ficam no cofre criptografado (segredos.py → credenciais.py:
    AES-256-GCM + DPAPI), nunca em texto puro no banco, no código ou em logs;
  * mensagens só são enviadas para números AUTORIZADOS e ativos;
  * cada envio tem uma chave anti-duplicidade (UNIQUE): o mesmo alerta nunca entra duas vezes na fila;
  * mensagens recebidas são DADOS: só ficam registradas para o agente interpretar (nunca viram comandos do
    sistema operacional); números não autorizados são ignorados.
  * fila segura entre processos (interface e Worker): cada mensagem é "reservada" com UPDATE condicional
    antes do envio; uma mensagem interrompida no meio do envio não é reenviada às cegas (vira falha a revisar).
"""

from __future__ import annotations

import hashlib
import os
import secrets
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import database
import segredos
import whatsapp_api as W

SEGREDO_CHAVE = "evolution"
SEGREDO_WEBHOOK = "evolution_webhook"
FMT = "%Y-%m-%d %H:%M:%S"

CONFIG_PADRAO = {
    "ativo": "0",                    # integração desativada por padrão
    "url": "",
    "instancia": "AtivaLICITEI",
    "versao_api": "v2",
    "timeout": "20",
    "recebimento": "webhook",        # webhook | consulta (consulta periódica /chat/findMessages)
    "webhook_url": "",               # URL pública que a Evolution chama (aponta para o receptor local)
    "webhook_ativo": "0",
    "webhook_host": "127.0.0.1",
    "webhook_porta": "8787",
    "alertas_radar": "0",            # enviar alertas do Radar Automático
    "respostas_agente": "0",         # o agente de IA responde mensagens recebidas
    "somente_autorizados": "1",      # sempre ligado: a interface não permite desligar
    "intervalo_envio_s": "3",        # pausa entre mensagens enviadas pela fila
    "limite_hora": "60",             # máximo de mensagens enviadas por hora
    "max_tentativas": "3",
    # estado (atualizado pelas verificações)
    "servidor_status": "", "servidor_versao": "", "servidor_verificado_em": "", "servidor_erro": "",
    "instancia_estado": "", "instancia_verificada_em": "",
    "consulta_ultimo_ts": "",
}
ESPERAS_REENVIO = (30, 120, 600)     # segundos até a 2ª, 3ª e 4ª tentativa
RECUPERAR_APOS_MIN = 10              # "enviando" há mais que isso = processo interrompido
LIMITE_TEXTO_ENTRADA = 2000
ORIGENS = {"manual": "Manual", "teste": "Teste", "radar": "Radar Automático", "agente": "Agente de IA",
           "relatorio": "Relatório", "worker": "Worker"}
NOME_STATUS = {"pendente": "Na fila", "enviando": "Enviando", "enviada": "Enviada", "falha": "Falha",
               "cancelada": "Cancelada", "recebida": "Recebida", "ignorada": "Ignorada", "processada": "Respondida"}


def _con():
    return database.conexao()


def _agora(agora=None) -> datetime:
    return agora or datetime.now()


def _fmt(d: datetime) -> str:
    return d.strftime(FMT)


# ==========================================================================
# Configuração
# ==========================================================================

def obter(chave: str) -> str:
    r = _con().execute("SELECT valor FROM whatsapp_config WHERE chave = ?", (chave,)).fetchone()
    if r is None or r["valor"] is None:
        return CONFIG_PADRAO.get(chave, "")
    return r["valor"]


def salvar(chave: str, valor) -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO whatsapp_config (chave, valor) VALUES (?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (chave, "" if valor is None else str(valor)))


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def inteiro(chave: str, minimo=0, maximo=10 ** 9) -> int:
    try:
        return max(minimo, min(maximo, int(obter(chave))))
    except ValueError:
        return max(minimo, min(maximo, int(CONFIG_PADRAO.get(chave) or minimo)))


@dataclass
class Configuracao:
    ativo: bool
    url: str
    instancia: str
    versao_api: str
    timeout: int
    recebimento: str
    webhook_url: str
    webhook_ativo: bool
    webhook_host: str
    webhook_porta: int
    alertas_radar: bool
    respostas_agente: bool
    tem_chave: bool


def configuracao() -> Configuracao:
    return Configuracao(ativo=ligado("ativo"), url=obter("url"), instancia=obter("instancia"),
                        versao_api=obter("versao_api"), timeout=inteiro("timeout", 5, 120),
                        recebimento=obter("recebimento") if obter("recebimento") in ("webhook", "consulta") else "webhook",
                        webhook_url=obter("webhook_url"), webhook_ativo=ligado("webhook_ativo"),
                        webhook_host=obter("webhook_host") or "127.0.0.1", webhook_porta=inteiro("webhook_porta", 1024, 65535),
                        alertas_radar=ligado("alertas_radar"), respostas_agente=ligado("respostas_agente"),
                        tem_chave=bool(segredos.obter(SEGREDO_CHAVE)))


def salvar_configuracao(url: str, instancia: str, chave: Optional[str] = None, versao_api: str = "v2") -> None:
    """Valida e grava. chave=None mantém a chave atual; '' apaga."""
    url = W.validar_url(url)
    instancia = W.validar_instancia(instancia)
    if versao_api != "v2":
        raise W.ErroEvolution("Somente a Evolution API v2 é suportada.", "config")
    if chave is not None:
        segredos.salvar(SEGREDO_CHAVE, chave)
    salvar("url", url)
    salvar("instancia", instancia)
    salvar("versao_api", versao_api)


def salvar_webhook(url: str, host: str, porta, recebimento: str = "webhook") -> None:
    url = (url or "").strip()
    if url:
        from urllib.parse import urlparse
        p = urlparse(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            raise W.ErroEvolution("A URL de retorno deve começar com https://", "config")
    host = (host or "127.0.0.1").strip()
    if host not in ("127.0.0.1", "0.0.0.0", "localhost") and not _ip_valido(host):
        raise W.ErroEvolution("Endereço local inválido para o receptor (use 127.0.0.1 ou 0.0.0.0).", "config")
    try:
        porta = int(porta)
    except (TypeError, ValueError):
        raise W.ErroEvolution("Porta inválida.", "config") from None
    if not 1024 <= porta <= 65535:
        raise W.ErroEvolution("A porta do receptor deve estar entre 1024 e 65535.", "config")
    if recebimento not in ("webhook", "consulta"):
        raise W.ErroEvolution("Modo de recebimento inválido.", "config")
    salvar("webhook_url", url)
    salvar("webhook_host", host)
    salvar("webhook_porta", porta)
    salvar("recebimento", recebimento)


def _ip_valido(host) -> bool:
    try:
        socket.inet_aton(host)
        return True
    except OSError:
        return False


def segredo_webhook(criar: bool = True) -> str:
    """Token que a Evolution envia no cabeçalho X-AtivaLICITEI-Token (gerado uma vez, guardado protegido)."""
    s = segredos.obter(SEGREDO_WEBHOOK)
    if not s and criar:
        s = secrets.token_urlsafe(32)
        segredos.salvar(SEGREDO_WEBHOOK, s)
    return s or ""


def novo_segredo_webhook() -> str:
    s = secrets.token_urlsafe(32)
    segredos.salvar(SEGREDO_WEBHOOK, s)
    return s


def cliente(sessao=None) -> W.ClienteEvolution:
    chave = segredos.obter(SEGREDO_CHAVE)
    if not obter("url"):
        raise W.ErroEvolution("Configure a URL da Evolution API.", "config")
    if not chave:
        raise W.ErroEvolution("Cadastre a API Key da Evolution API.", "config")
    return W.ClienteEvolution(obter("url"), chave, timeout=inteiro("timeout", 5, 120), sessao=sessao)


def registrar_verificacao(ok: bool, versao: str = "", erro: str = "", agora=None) -> None:
    salvar("servidor_status", "ok" if ok else "erro")
    salvar("servidor_versao", versao if ok else obter("servidor_versao"))
    salvar("servidor_erro", "" if ok else erro[:300])
    salvar("servidor_verificado_em", _fmt(_agora(agora)))


def registrar_estado_instancia(estado: str, agora=None) -> None:
    salvar("instancia_estado", estado or "")
    salvar("instancia_verificada_em", _fmt(_agora(agora)))
    con = _con()
    with con:
        con.execute("UPDATE whatsapp_instancias SET estado = ?, verificada_em = ? WHERE nome = ?",
                    (estado, _fmt(_agora(agora)), obter("instancia")))


def situacao() -> dict:
    """Resumo para o selo do cabeçalho e o rodapé da tela."""
    c = configuracao()
    if not c.url or not c.tem_chave:
        return {"codigo": "nao_configurado", "texto": "Não configurado"}
    if not c.ativo:
        return {"codigo": "desativado", "texto": "Desativado"}
    if obter("instancia_estado") == "open":
        return {"codigo": "conectado", "texto": "Conectado"}
    return {"codigo": "configurado", "texto": "Ativo · sem conexão"}


# ==========================================================================
# Instâncias (espelho local da lista do servidor)
# ==========================================================================

def sincronizar_instancias(lista: list, agora=None) -> None:
    con = _con()
    quando = _fmt(_agora(agora))
    with con:
        for i in lista:
            con.execute("INSERT INTO whatsapp_instancias (nome, instance_id, integracao, numero, perfil, estado, verificada_em) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(nome) DO UPDATE SET instance_id=excluded.instance_id, "
                        "integracao=excluded.integracao, numero=excluded.numero, perfil=excluded.perfil, "
                        "estado=excluded.estado, verificada_em=excluded.verificada_em",
                        (i["nome"], i.get("id"), i.get("integracao") or "WHATSAPP-BAILEYS", i.get("numero"),
                         i.get("perfil"), i.get("estado"), quando))
        nomes = [i["nome"] for i in lista]
        if nomes:
            con.execute(f"DELETE FROM whatsapp_instancias WHERE nome NOT IN ({','.join('?' * len(nomes))})", nomes)
        else:
            con.execute("DELETE FROM whatsapp_instancias")


def instancias() -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM whatsapp_instancias ORDER BY nome")]


# ==========================================================================
# Números autorizados
# ==========================================================================

def autorizados(somente_ativos=False) -> list:
    sql = "SELECT * FROM whatsapp_autorizados" + (" WHERE ativo = 1" if somente_ativos else "") + " ORDER BY nome, numero"
    return [dict(r) for r in _con().execute(sql)]


def salvar_autorizado(numero: str, nome: str = "", receber_alertas=True, usar_agente=True, ativo=True,
                      aid: int = None) -> int:
    numero = W.normalizar_numero(numero)
    nome = (nome or "").strip()[:80]
    con = _con()
    dup = con.execute("SELECT id FROM whatsapp_autorizados WHERE numero = ?", (numero,)).fetchone()
    if dup and dup["id"] != aid:
        raise W.ErroEvolution("Este número já está cadastrado.", "config")
    with con:
        if aid:
            con.execute("UPDATE whatsapp_autorizados SET numero=?, nome=?, receber_alertas=?, usar_agente=?, ativo=? "
                        "WHERE id=?", (numero, nome, int(bool(receber_alertas)), int(bool(usar_agente)),
                                       int(bool(ativo)), aid))
            return aid
        return con.execute("INSERT INTO whatsapp_autorizados (numero, nome, receber_alertas, usar_agente, ativo) "
                           "VALUES (?, ?, ?, ?, ?)", (numero, nome, int(bool(receber_alertas)), int(bool(usar_agente)),
                                                      int(bool(ativo)))).lastrowid


def excluir_autorizado(aid: int) -> None:
    con = _con()
    with con:
        con.execute("DELETE FROM whatsapp_autorizados WHERE id = ?", (aid,))


def autorizado(numero: str) -> Optional[dict]:
    try:
        n = W.normalizar_numero(numero)
    except W.ErroEvolution:
        return None
    r = _con().execute("SELECT * FROM whatsapp_autorizados WHERE numero = ? AND ativo = 1", (n,)).fetchone()
    if r is None and n.startswith("55") and len(n) in (12, 13):
        # celulares brasileiros: o WhatsApp pode informar o número com ou sem o 9º dígito
        alt = n[:4] + n[5:] if len(n) == 13 else n[:4] + "9" + n[4:]
        r = _con().execute("SELECT * FROM whatsapp_autorizados WHERE numero = ? AND ativo = 1", (alt,)).fetchone()
    return dict(r) if r else None


def destinatarios_alertas(numeros: list = None) -> list:
    """Números autorizados e ativos que recebem alertas (opcionalmente restritos a uma lista)."""
    lista = [a for a in autorizados(True) if a["receber_alertas"]]
    if numeros:
        alvo = set()
        for n in numeros:
            try:
                alvo.add(W.normalizar_numero(n))
            except W.ErroEvolution:
                continue
        lista = [a for a in lista if a["numero"] in alvo]
    return lista


# ==========================================================================
# Fila de envio
# ==========================================================================

def chave_dedup(*partes) -> str:
    return hashlib.sha256("|".join(str(p) for p in partes).encode("utf-8")).hexdigest()[:40]


def _pode_enfileirar(numero: str) -> tuple:
    if not ligado("ativo"):
        return None, "A integração WhatsApp está desativada."
    a = autorizado(numero)
    if not a:
        return None, "Número não autorizado."
    return a, ""


def enfileirar_texto(numero: str, texto: str, origem: str = "manual", chave: str = None, agora=None) -> tuple:
    """Retorna (id, motivo). id=None quando recusado (integração desativada, número não autorizado,
    mensagem vazia ou duplicada)."""
    texto = (texto or "").strip()
    if not texto:
        return None, "Mensagem vazia."
    a, motivo = _pode_enfileirar(numero)
    if not a:
        return None, motivo
    return _inserir(a["numero"], "texto", texto[:4000], None, None, origem, chave, agora)


def enfileirar_documento(numero: str, caminho: str, legenda: str = "", origem: str = "relatorio",
                         chave: str = None, nome_arquivo: str = None, agora=None) -> tuple:
    if not caminho or not os.path.isfile(caminho):
        return None, "Arquivo não encontrado."
    a, motivo = _pode_enfileirar(numero)
    if not a:
        return None, motivo
    return _inserir(a["numero"], "documento", (legenda or "")[:1000], os.path.abspath(caminho),
                    nome_arquivo or os.path.basename(caminho), origem, chave, agora)


def _inserir(numero, tipo, conteudo, arquivo, nome_arquivo, origem, chave, agora) -> tuple:
    con = _con()
    with con:
        cur = con.execute(
            "INSERT OR IGNORE INTO whatsapp_mensagens (direcao, instancia, numero, tipo, conteudo, arquivo, nome_arquivo, "
            "origem, chave_dedup, status, max_tentativas, proxima_tentativa, criada_em) "
            "VALUES ('saida', ?, ?, ?, ?, ?, ?, ?, ?, 'pendente', ?, ?, ?)",
            (obter("instancia"), numero, tipo, conteudo, arquivo, nome_arquivo, origem, chave,
             inteiro("max_tentativas", 1, 10), _fmt(_agora(agora)), _fmt(_agora(agora))))
    if cur.rowcount == 0:
        return None, "Mensagem duplicada (já está na fila ou foi enviada)."
    return cur.lastrowid, ""


def cancelar(mid: int) -> bool:
    con = _con()
    with con:
        return con.execute("UPDATE whatsapp_mensagens SET status='cancelada', erro='Cancelada pelo usuário' "
                           "WHERE id=? AND direcao='saida' AND status IN ('pendente','falha')", (mid,)).rowcount > 0


def reenviar(mid: int, agora=None) -> bool:
    con = _con()
    with con:
        return con.execute("UPDATE whatsapp_mensagens SET status='pendente', tentativas=0, erro=NULL, "
                           "proxima_tentativa=? WHERE id=? AND direcao='saida' AND status IN ('falha','cancelada')",
                           (_fmt(_agora(agora)), mid)).rowcount > 0


def recuperar_interrompidas(agora=None) -> int:
    """Mensagens presas em 'enviando' (processo encerrado no meio do envio). Não reenvia às cegas: o servidor
    pode ter entregado; o usuário decide reenviar no histórico."""
    limite = _fmt(_agora(agora) - timedelta(minutes=RECUPERAR_APOS_MIN))
    con = _con()
    with con:
        return con.execute("UPDATE whatsapp_mensagens SET status='falha', dono=NULL, erro='Envio interrompido (o "
                           "programa foi fechado durante o envio). Confira no WhatsApp antes de reenviar.' "
                           "WHERE direcao='saida' AND status='enviando' AND COALESCE(proxima_tentativa, criada_em) < ?",
                           (limite,)).rowcount


def enviadas_ultima_hora(agora=None) -> int:
    desde = _fmt(_agora(agora) - timedelta(hours=1))
    return _con().execute("SELECT COUNT(*) FROM whatsapp_mensagens WHERE direcao='saida' AND status='enviada' "
                          "AND enviada_em >= ?", (desde,)).fetchone()[0]


def _reservar(mid: int, dono: str, agora) -> bool:
    con = _con()
    with con:
        return con.execute("UPDATE whatsapp_mensagens SET status='enviando', dono=?, proxima_tentativa=? "
                           "WHERE id=? AND status='pendente'", (dono, _fmt(agora), mid)).rowcount == 1


def processar_fila(cli: W.ClienteEvolution = None, agora=None, limite: int = 10, dono: str = None,
                   dormir=None) -> dict:
    """Envia as mensagens pendentes (chamado pelo Worker e pelo botão "Processar fila").
    Falhas de rede, 429 e 5xx são repetidas com espera crescente; erros de configuração (4xx) não."""
    import time
    res = {"enviadas": 0, "falhas": 0, "reagendadas": 0, "adiadas": 0, "motivo": ""}
    if not ligado("ativo"):
        res["motivo"] = "integração desativada"
        return res
    agora = _agora(agora)
    dono = dono or f"{socket.gethostname()}:{os.getpid()}"
    dormir = dormir if dormir is not None else time.sleep
    recuperar_interrompidas(agora)
    if _sem_internet():
        res["motivo"] = "sem acesso à internet — as mensagens continuam na fila e serão enviadas na reconexão"
        return res
    pendentes = [dict(r) for r in _con().execute(
        "SELECT * FROM whatsapp_mensagens WHERE direcao='saida' AND status='pendente' AND "
        "(proxima_tentativa IS NULL OR proxima_tentativa <= ?) ORDER BY id LIMIT ?", (_fmt(agora), int(limite)))]
    if not pendentes:
        return res
    usadas = enviadas_ultima_hora(agora)
    limite_hora = inteiro("limite_hora", 1, 10000)
    intervalo = inteiro("intervalo_envio_s", 0, 60)
    if cli is None:
        try:
            cli = cliente()
        except W.ErroEvolution as exc:
            res["motivo"] = str(exc)
            return res
    primeira = True
    for m in pendentes:
        if usadas >= limite_hora:
            res["adiadas"] += 1
            res["motivo"] = f"limite de {limite_hora} mensagens por hora"
            continue
        if not autorizado(m["numero"]):  # o número pode ter sido desautorizado depois de entrar na fila
            _finalizar(m["id"], "cancelada", erro="Número não está mais autorizado.")
            continue
        if not _reservar(m["id"], dono, agora):
            continue  # outro processo pegou
        if not primeira and intervalo:
            dormir(intervalo)
        primeira = False
        try:
            if m["tipo"] == "documento":
                r = cli.enviar_documento(m["instancia"] or obter("instancia"), m["numero"], m["arquivo"],
                                         m["conteudo"] or "", m["nome_arquivo"] or "")
            else:
                r = cli.enviar_texto(m["instancia"] or obter("instancia"), m["numero"], m["conteudo"])
        except W.ErroEvolution as exc:
            tent = m["tentativas"] + 1
            if getattr(exc, "incerto", False):
                # o servidor pode ter entregado: nunca reenvia automaticamente (evita mensagem duplicada)
                _finalizar(m["id"], "falha", tentativas=tent, erro="Resultado do envio incerto (tempo esgotado "
                           "aguardando a resposta do servidor). Confira no WhatsApp antes de reenviar.")
                res["falhas"] += 1
                res["motivo"] = str(exc)
                break
            if exc.tipo == "rede" and _confirmar_offline():
                # sem internet: volta para a fila sem gastar tentativa
                _finalizar(m["id"], "pendente", erro="Sem acesso à internet — aguardando a reconexão.",
                           proxima=_fmt(agora + timedelta(seconds=60)))
                res["reagendadas"] += 1
                res["motivo"] = "sem acesso à internet — mensagens mantidas na fila"
                break
            if exc.tipo == "instancia":
                _finalizar(m["id"], "pendente", erro=str(exc), proxima=_fmt(agora + timedelta(minutes=5)))
                res["reagendadas"] += 1
                res["motivo"] = str(exc)
                break
            if exc.repetivel and tent < m["max_tentativas"]:
                espera = exc.retry_after or ESPERAS_REENVIO[min(tent - 1, len(ESPERAS_REENVIO) - 1)]
                _finalizar(m["id"], "pendente", erro=str(exc), tentativas=tent,
                           proxima=_fmt(agora + timedelta(seconds=espera)))
                res["reagendadas"] += 1
            else:
                _finalizar(m["id"], "falha", erro=str(exc), tentativas=tent)
                res["falhas"] += 1
            if exc.tipo in ("auth", "rede", "servidor"):
                res["motivo"] = str(exc)
                break  # servidor indisponível: não insiste nas demais agora
            continue
        except Exception as exc:  # noqa: BLE001 - nunca deixa a mensagem presa em "enviando"
            _finalizar(m["id"], "falha", erro=f"Erro inesperado: {type(exc).__name__}", tentativas=m["tentativas"] + 1)
            res["falhas"] += 1
            continue
        _finalizar(m["id"], "enviada", mensagem_id=r.get("id"), tentativas=m["tentativas"] + 1, enviada=_fmt(_agora()))
        usadas += 1
        res["enviadas"] += 1
    return res


def _sem_internet() -> bool:
    try:
        import conectividade
        return not conectividade.permite_rede()
    except Exception:  # noqa: BLE001
        return False


def _confirmar_offline() -> bool:
    """Separa "sem internet" de "servidor Evolution fora do ar" refazendo o diagnóstico global."""
    try:
        import conectividade
        return conectividade.confirmar_offline()
    except Exception:  # noqa: BLE001
        return False


def _finalizar(mid, status, erro=None, tentativas=None, proxima=None, mensagem_id=None, enviada=None):
    con = _con()
    with con:
        con.execute("UPDATE whatsapp_mensagens SET status=?, erro=?, tentativas=COALESCE(?, tentativas), "
                    "proxima_tentativa=COALESCE(?, proxima_tentativa), mensagem_id=COALESCE(?, mensagem_id), "
                    "enviada_em=COALESCE(?, enviada_em), dono=NULL WHERE id=?",
                    (status, erro, tentativas, proxima, mensagem_id, enviada, mid))


# ==========================================================================
# Mensagens recebidas
# ==========================================================================

def registrar_recebida(instancia: str, numero: str, texto: str, mensagem_id: str, nome: str = "",
                       agora=None) -> tuple:
    """Grava a mensagem recebida. Retorna (id, status). id=None se já registrada (duplicidade de webhook).
    Números não autorizados ficam como 'ignorada' e não chegam ao agente."""
    texto = (texto or "").strip()[:LIMITE_TEXTO_ENTRADA]
    a = autorizado(numero) if numero else None
    if not numero:
        status, erro = "ignorada", "Remetente não identificado."
    elif not a:
        status, erro = "ignorada", "Número não autorizado."
    elif not a["usar_agente"]:
        status, erro = "ignorada", "Número sem permissão para usar o agente."
    elif not texto:
        status, erro = "ignorada", "Somente mensagens de texto são interpretadas."
    else:
        status, erro = "recebida", None
    con = _con()
    with con:
        cur = con.execute(
            "INSERT OR IGNORE INTO whatsapp_mensagens (direcao, instancia, numero, nome_contato, tipo, conteudo, origem, "
            "mensagem_id, status, erro, criada_em) VALUES ('entrada', ?, ?, ?, 'texto', ?, 'webhook', ?, ?, ?, ?)",
            (instancia, a["numero"] if a else (numero or "?"), (nome or "")[:80], texto, mensagem_id or None, status,
             erro, _fmt(_agora(agora))))
    if cur.rowcount == 0:
        return None, "duplicada"
    return cur.lastrowid, status


def recebidas_pendentes(limite=20) -> list:
    return [dict(r) for r in _con().execute(
        "SELECT * FROM whatsapp_mensagens WHERE direcao='entrada' AND status='recebida' ORDER BY id LIMIT ?", (limite,))]


def reservar_recebida(mid: int, dono: str) -> bool:
    con = _con()
    with con:
        return con.execute("UPDATE whatsapp_mensagens SET status='processada', dono=?, "
                           "processada_em=datetime('now','localtime') WHERE id=? AND status='recebida'",
                           (dono, mid)).rowcount == 1


def registrar_evento(evento: str, instancia: str, valido: bool, resultado: str, ip: str = "") -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO whatsapp_eventos (evento, instancia, valido, resultado, origem_ip) VALUES (?, ?, ?, ?, ?)",
                    ((evento or "")[:60], (instancia or "")[:60], int(bool(valido)), (resultado or "")[:200], (ip or "")[:45]))
        con.execute("DELETE FROM whatsapp_eventos WHERE id <= (SELECT MAX(id) - 5000 FROM whatsapp_eventos)")


def eventos(limite=200) -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM whatsapp_eventos ORDER BY id DESC LIMIT ?", (limite,))]


# ==========================================================================
# Histórico
# ==========================================================================

def historico(direcao: str = "", status: str = "", texto: str = "", limite: int = 500) -> list:
    sql, args = "SELECT * FROM whatsapp_mensagens WHERE 1=1", []
    if direcao:
        sql += " AND direcao = ?"
        args.append(direcao)
    if status:
        sql += " AND status = ?"
        args.append(status)
    if texto:
        sql += " AND (conteudo LIKE ? OR numero LIKE ? OR nome_contato LIKE ?)"
        args += [f"%{texto}%"] * 3
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limite))
    return [dict(r) for r in _con().execute(sql, args)]


def contagens() -> dict:
    r = _con().execute(
        "SELECT SUM(direcao='saida' AND status='pendente') pend, SUM(direcao='saida' AND status='falha') falhas, "
        "SUM(direcao='saida' AND status='enviada' AND date(enviada_em)=date('now','localtime')) hoje, "
        "SUM(direcao='entrada' AND date(criada_em)=date('now','localtime')) recebidas FROM whatsapp_mensagens").fetchone()
    return {k: r[k] or 0 for k in ("pend", "falhas", "hoje", "recebidas")}
