"""
automacao_dados.py - Persistência do Radar Automático e do Worker (sem tkinter: roda no Worker).

  * monitores (CRUD, validação, cálculo da próxima execução: 15/30/60/120 min, diária ou horários
    personalizados, respeitando o horário de funcionamento e os dias da semana);
  * execuções (histórico), licitações já vistas por monitor e notificações já emitidas (sem duplicidade);
  * travas entre processos (tabela `travas`, transação SQLite): impedem execuções simultâneas do mesmo monitor
    e mais de uma consulta às APIs do governo ao mesmo tempo, mesmo com a interface e o Worker abertos;
  * estado do Worker (batimento, pedido de parada) e eventos.
"""

from __future__ import annotations

import json
import os
import re
import socket
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Optional

import database

FMT = "%Y-%m-%d %H:%M:%S"
FREQUENCIAS = (("15", "A cada 15 minutos"), ("30", "A cada 30 minutos"), ("60", "A cada 1 hora"),
               ("120", "A cada 2 horas"), ("diaria", "Diária"), ("horarios", "Horários personalizados"))
NOME_FREQ = dict(FREQUENCIAS)
DIAS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
FONTES = (("ambas", "PNCP + Compras.gov.br"), ("pncp", "Somente PNCP"), ("compras", "Somente Compras.gov.br"))
NOME_STATUS_EXEC = {"executando": "Em execução", "concluida": "Concluída", "falha": "Falha", "ignorada": "Ignorada",
                    "interrompida": "Interrompida"}

CONFIG_PADRAO = {
    # Worker
    "worker_autoiniciar": "0",          # iniciar com o Windows (registro HKCU\\...\\Run)
    "worker_iniciar_com_app": "0",      # a interface inicia o Worker ao abrir, se ele não estiver rodando
    "worker_ciclo_s": "60",             # verificação dos monitores devidos
    "worker_fila_s": "15",              # processamento da fila de envio
    "pausa_entre_monitores_s": "20",    # respeito aos limites das APIs entre um monitor e outro
    "automacoes_pausadas": "0",         # pausa geral (comando "pausar automação")
    "max_notificacoes_execucao": "10",
    # Agente de IA
    "agente_ativo": "0",
    "agente_usar_ia": "1",              # interpretar mensagens livres com a IA (provedores configurados)
    "agente_confirmacao_min": "15",     # validade do código de confirmação
    "agente_max_resultados": "5",
    "agente_permitir_importar": "1",
    "agente_permitir_monitores": "1",
    "agente_permitir_relatorios": "1",
    "agente_saudacao": "",
}

_SEG_POR_FREQ = {"15": 15, "30": 30, "60": 60, "120": 120}


def _con():
    return database.conexao()


def _fmt(d: datetime) -> str:
    return d.strftime(FMT)


def _dt(texto) -> Optional[datetime]:
    try:
        return datetime.strptime((texto or "")[:19], FMT)
    except ValueError:
        return None


def dono_processo(rotulo: str = "") -> str:
    return f"{rotulo or 'app'}@{socket.gethostname()}:{os.getpid()}"


# ==========================================================================
# Configuração
# ==========================================================================

def obter(chave: str) -> str:
    r = _con().execute("SELECT valor FROM automacao_config WHERE chave = ?", (chave,)).fetchone()
    if r is None or r["valor"] is None:
        return CONFIG_PADRAO.get(chave, "")
    return r["valor"]


def salvar(chave: str, valor) -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO automacao_config (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET "
                    "valor = excluded.valor", (chave, "" if valor is None else str(valor)))


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def inteiro(chave: str, minimo=0, maximo=10 ** 9) -> int:
    try:
        return max(minimo, min(maximo, int(obter(chave))))
    except ValueError:
        return max(minimo, min(maximo, int(CONFIG_PADRAO.get(chave) or minimo)))


# ==========================================================================
# Monitores
# ==========================================================================

class ErroMonitor(Exception):
    pass


def lista_texto(texto: str) -> list:
    """'painel LED, lousa interativa\\nprojetor' -> ['painel LED', 'lousa interativa', 'projetor']"""
    return [t.strip() for t in re.split(r"[,;\n]+", texto or "") if t.strip()]


def _horario(t: str) -> Optional[time]:
    t = (t or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{1,2})[:h](\d{2})", t)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ErroMonitor(f"Horário inválido: {t} (use HH:MM).")
    return time(int(m.group(1)), int(m.group(2)))


def _decimal(v) -> Optional[str]:
    v = (str(v) if v is not None else "").strip().replace("R$", "").replace(" ", "")
    if not v:
        return None
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    try:
        d = Decimal(v)
    except InvalidOperation:
        raise ErroMonitor(f"Valor inválido: {v}") from None
    if d < 0:
        raise ErroMonitor("Os valores mínimo e máximo não podem ser negativos.")
    return str(d)


def validar(m: dict) -> dict:
    """Normaliza e valida os campos do monitor (levanta ErroMonitor)."""
    d = dict(m)
    d["nome"] = (d.get("nome") or "").strip()[:80]
    if not d["nome"]:
        raise ErroMonitor("Informe o nome do monitor.")
    d["palavras"] = "\n".join(lista_texto(d.get("palavras")))
    d["excluir"] = "\n".join(lista_texto(d.get("excluir")))
    if not d["palavras"]:
        raise ErroMonitor("Informe ao menos uma palavra-chave de inclusão.")
    ufs = sorted({u.strip().upper() for u in re.split(r"[,; ]+", d.get("ufs") or "") if u.strip()})
    if any(not re.fullmatch(r"[A-Z]{2}", u) for u in ufs):
        raise ErroMonitor("Estados inválidos: use siglas separadas por vírgula (ex.: MT, MS).")
    d["ufs"] = ",".join(ufs)
    mun = d.get("municipios") or []
    if isinstance(mun, str):
        mun = json.loads(mun) if mun.strip().startswith("[") else []
    d["municipios"] = json.dumps([{"uf": x["uf"], "codigo": str(x["codigo"]), "nome": x.get("nome", "")}
                                  for x in mun if x.get("codigo")], ensure_ascii=False)
    for x in json.loads(d["municipios"]):
        if ufs and x["uf"] not in ufs:
            raise ErroMonitor(f"O município {x['nome']} não pertence aos estados selecionados.")
    mods = sorted({int(x) for x in re.split(r"[,; ]+", str(d.get("modalidades") or "")) if str(x).strip()})
    d["modalidades"] = ",".join(str(x) for x in mods)
    d["valor_min"], d["valor_max"] = _decimal(d.get("valor_min")), _decimal(d.get("valor_max"))
    if d["valor_min"] and d["valor_max"] and Decimal(d["valor_min"]) > Decimal(d["valor_max"]):
        raise ErroMonitor("O valor mínimo é maior que o valor máximo.")
    d["fontes"] = d.get("fontes") or "ambas"
    if d["fontes"] not in dict(FONTES):
        raise ErroMonitor("Fonte inválida.")
    d["frequencia"] = str(d.get("frequencia") or "60")
    if d["frequencia"] not in NOME_FREQ:
        raise ErroMonitor("Frequência inválida.")
    hs = [_horario(h) for h in lista_texto(d.get("horarios"))]
    d["horarios"] = ",".join(sorted({h.strftime("%H:%M") for h in hs if h}))
    if d["frequencia"] == "horarios" and not d["horarios"]:
        raise ErroMonitor("Informe os horários personalizados (ex.: 08:00, 13:30).")
    if d["frequencia"] == "diaria" and len(d["horarios"].split(",")) > 1:
        d["horarios"] = d["horarios"].split(",")[0]
    hi, hf = _horario(d.get("hora_inicio")), _horario(d.get("hora_fim"))
    if (hi is None) != (hf is None):
        raise ErroMonitor("Informe o início e o fim do horário de funcionamento (ou deixe ambos vazios).")
    if hi and hf and hi >= hf:
        raise ErroMonitor("O início do horário de funcionamento deve ser antes do fim.")
    d["hora_inicio"], d["hora_fim"] = (hi.strftime("%H:%M") if hi else ""), (hf.strftime("%H:%M") if hf else "")
    dias = sorted({int(x) for x in re.split(r"[,; ]+", str(d.get("dias_semana") or "")) if str(x).strip()})
    if not dias or any(x < 0 or x > 6 for x in dias):
        raise ErroMonitor("Escolha ao menos um dia da semana.")
    d["dias_semana"] = ",".join(str(x) for x in dias)
    d["destinatarios"] = ",".join(sorted({re.sub(r"\D", "", n) for n in re.split(r"[,; \n]+", d.get("destinatarios") or "")
                                          if re.sub(r"\D", "", n)}))
    try:
        d["pontuacao_minima"] = max(0, min(100, int(d.get("pontuacao_minima") or 0)))
    except ValueError:
        raise ErroMonitor("A pontuação mínima deve ser um número de 0 a 100.") from None
    for k in ("notificar_whatsapp", "notificar_painel", "analise_ia", "avisar_alteracoes", "avisar_prazos"):
        d[k] = 1 if d.get(k, 1 if k != "analise_ia" else 0) in (1, True, "1") else 0
    d["status"] = d.get("status") or "ativo"
    if d["status"] not in ("ativo", "pausado"):
        raise ErroMonitor("Situação inválida.")
    return d


CAMPOS = ("nome", "palavras", "excluir", "ufs", "municipios", "modalidades", "valor_min", "valor_max", "fontes",
          "frequencia", "horarios", "hora_inicio", "hora_fim", "dias_semana", "destinatarios", "notificar_whatsapp",
          "notificar_painel", "analise_ia", "pontuacao_minima", "avisar_alteracoes", "avisar_prazos", "status")


def salvar_monitor(m: dict, mid: int = None, agora: datetime = None) -> int:
    d = validar(m)
    con = _con()
    dup = con.execute("SELECT id FROM automacao_monitores WHERE nome = ? COLLATE NOCASE", (d["nome"],)).fetchone()
    if dup and dup["id"] != mid:
        raise ErroMonitor("Já existe um monitor com este nome.")
    agora = agora or datetime.now()
    with con:
        if mid:
            sets = ", ".join(f"{k}=?" for k in CAMPOS)
            con.execute(f"UPDATE automacao_monitores SET {sets}, atualizado_em=? WHERE id=?",
                        [d[k] for k in CAMPOS] + [_fmt(agora), mid])
        else:
            mid = con.execute(f"INSERT INTO automacao_monitores ({', '.join(CAMPOS)}) VALUES ({', '.join('?' * len(CAMPOS))})",
                              [d[k] for k in CAMPOS]).lastrowid
    # nova agenda: a primeira execução acontece no próximo ciclo permitido
    reagendar(mid, agora, imediata=True)
    return mid


def monitor(mid: int) -> Optional[dict]:
    r = _con().execute("SELECT * FROM automacao_monitores WHERE id = ?", (mid,)).fetchone()
    return dict(r) if r else None


def monitor_por_nome(nome: str) -> Optional[dict]:
    r = _con().execute("SELECT * FROM automacao_monitores WHERE nome = ? COLLATE NOCASE", ((nome or "").strip(),)).fetchone()
    return dict(r) if r else None


def monitores() -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM automacao_monitores ORDER BY status, nome")]


def excluir_monitor(mid: int) -> None:
    con = _con()
    with con:
        con.execute("DELETE FROM automacao_monitores WHERE id = ?", (mid,))


def definir_status(mid: int, status: str, agora: datetime = None) -> None:
    if status not in ("ativo", "pausado"):
        raise ErroMonitor("Situação inválida.")
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET status=?, atualizado_em=? WHERE id=?",
                    (status, _fmt(agora or datetime.now()), mid))
    if status == "ativo":
        reagendar(mid, agora or datetime.now(), imediata=True)


def duplicar_monitor(mid: int) -> int:
    m = monitor(mid)
    base, n = m["nome"] + " (cópia)", 2
    nome = base
    while monitor_por_nome(nome):
        nome, n = f"{base} {n}", n + 1
    m["nome"], m["status"] = nome, "pausado"
    return salvar_monitor(m)


# ---------------------------------------------------------------- agenda
def _permitido(m: dict, quando: datetime) -> bool:
    dias = {int(x) for x in (m.get("dias_semana") or "0,1,2,3,4,5,6").split(",") if x != ""}
    if quando.weekday() not in dias:
        return False
    if m.get("hora_inicio") and m.get("hora_fim"):
        hi, hf = _horario(m["hora_inicio"]), _horario(m["hora_fim"])
        if not hi <= quando.time() <= hf:
            return False
    return True


def proxima_execucao(m: dict, depois: datetime) -> datetime:
    """Próximo horário permitido estritamente depois de `depois` (agenda persistente: grava-se no banco)."""
    freq = m.get("frequencia") or "60"
    depois = depois.replace(second=0, microsecond=0)
    if freq in ("diaria", "horarios"):
        hs = [_horario(h) for h in (m.get("horarios") or "").split(",") if h.strip()] or [time(7, 0)]
        for dia in range(0, 15):
            data = (depois + timedelta(days=dia)).date()
            for h in sorted(hs):
                c = datetime.combine(data, h)
                if c > depois and _permitido(dict(m, hora_inicio="", hora_fim=""), c):
                    return c
        return depois + timedelta(days=1)
    passo = timedelta(minutes=_SEG_POR_FREQ.get(freq, 60))
    c = depois + passo
    for _ in range(0, 4 * 24 * 15):          # no máximo 15 dias à frente
        if _permitido(m, c):
            return c
        # fora da janela: pula para o início do horário de funcionamento (ou para o próximo passo)
        if m.get("hora_inicio") and m.get("hora_fim"):
            hi = _horario(m["hora_inicio"])
            inicio_hoje = datetime.combine(c.date(), hi)
            c = inicio_hoje if c < inicio_hoje else datetime.combine(c.date() + timedelta(days=1), hi)
            if _permitido(m, c):
                return c
        else:
            c = datetime.combine(c.date() + timedelta(days=1), time(0, 0))
            if _permitido(m, c):
                return c
    return depois + timedelta(days=1)


def reagendar(mid: int, agora: datetime, imediata=False) -> Optional[datetime]:
    m = monitor(mid)
    if not m:
        return None
    if imediata and _permitido(m, agora) and m["frequencia"] not in ("diaria", "horarios"):
        prox = agora.replace(second=0, microsecond=0)
    else:
        prox = proxima_execucao(m, agora)
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET proxima_execucao=? WHERE id=?", (_fmt(prox), mid))
    return prox


def monitores_devidos(agora: datetime) -> list:
    if ligado("automacoes_pausadas"):
        return []
    return [dict(r) for r in _con().execute(
        "SELECT * FROM automacao_monitores WHERE status='ativo' AND (proxima_execucao IS NULL OR proxima_execucao <= ?) "
        "ORDER BY proxima_execucao, id", (_fmt(agora),))]


# ==========================================================================
# Travas entre processos
# ==========================================================================

def adquirir_trava(nome: str, dono: str, segundos: int, agora: datetime = None) -> bool:
    """Atômica entre processos (transação SQLite): expiradas são removidas; o mesmo dono renova."""
    agora = agora or datetime.now()
    con = _con()
    with con:
        con.execute("DELETE FROM travas WHERE nome = ? AND expira_em < ?", (nome, _fmt(agora)))
        cur = con.execute("INSERT OR IGNORE INTO travas (nome, dono, adquirida_em, expira_em) VALUES (?, ?, ?, ?)",
                          (nome, dono, _fmt(agora), _fmt(agora + timedelta(seconds=segundos))))
        if cur.rowcount == 1:
            return True
        r = con.execute("SELECT dono FROM travas WHERE nome = ?", (nome,)).fetchone()
        if r and r["dono"] == dono:
            con.execute("UPDATE travas SET expira_em = ? WHERE nome = ?",
                        (_fmt(agora + timedelta(seconds=segundos)), nome))
            return True
    return False


def liberar_trava(nome: str, dono: str) -> None:
    con = _con()
    with con:
        con.execute("DELETE FROM travas WHERE nome = ? AND dono = ?", (nome, dono))


def travas() -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM travas ORDER BY nome")]


# ==========================================================================
# Execuções, vistos e notificações
# ==========================================================================

def iniciar_execucao(m: dict, origem: str, dono: str, agora: datetime = None) -> int:
    con = _con()
    with con:
        return con.execute("INSERT INTO automacao_execucoes (monitor_id, monitor_nome, origem, dono, iniciada_em, status) "
                           "VALUES (?, ?, ?, ?, ?, 'executando')",
                           (m["id"], m["nome"], origem, dono, _fmt(agora or datetime.now()))).lastrowid


def concluir_execucao(eid: int, status: str, agora: datetime = None, **valores) -> None:
    campos = ("encontrados", "novos", "alterados", "prazos", "notificacoes", "do_cache", "requisicoes", "duracao_ms",
              "mensagem")
    sets = ", ".join(f"{k}=?" for k in campos)
    con = _con()
    with con:
        con.execute(f"UPDATE automacao_execucoes SET status=?, concluida_em=?, {sets} WHERE id=?",
                    [status, _fmt(agora or datetime.now())] + [valores.get(k, 0 if k == "do_cache" else None) for k in campos]
                    + [eid])


def registrar_ignorada(m: dict, origem: str, motivo: str, agora: datetime = None) -> int:
    eid = iniciar_execucao(m, origem, dono_processo(origem), agora)
    concluir_execucao(eid, "ignorada", agora, mensagem=motivo)
    return eid


def execucoes(monitor_id: int = None, limite: int = 300) -> list:
    sql, args = "SELECT * FROM automacao_execucoes", []
    if monitor_id:
        sql += " WHERE monitor_id = ?"
        args.append(monitor_id)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limite)
    return [dict(r) for r in _con().execute(sql, args)]


def ja_concluiu(mid: int) -> bool:
    return _con().execute("SELECT 1 FROM automacao_execucoes WHERE monitor_id = ? AND status = 'concluida' LIMIT 1",
                          (mid,)).fetchone() is not None


def recuperar_execucoes_interrompidas(agora: datetime = None, minutos: int = 45, prefixo_dono: str = "") -> int:
    """Execuções 'executando' de um processo que caiu (iniciadas há mais que `minutos`). O Worker, ao iniciar,
    recupera as de Workers anteriores (prefixo 'worker@'), sem tocar numa execução manual da interface."""
    limite = _fmt((agora or datetime.now()) - timedelta(minutes=minutos))
    con = _con()
    with con:
        return con.execute("UPDATE automacao_execucoes SET status='interrompida', concluida_em=iniciada_em, "
                           "mensagem='Processo encerrado durante a execução (recuperado na inicialização)' "
                           "WHERE status='executando' AND iniciada_em <= ? AND COALESCE(dono, '') LIKE ?",
                           (limite, prefixo_dono + "%")).rowcount


def vistos(mid: int) -> dict:
    return {r["numero_controle"]: dict(r) for r in _con().execute(
        "SELECT * FROM automacao_vistos WHERE monitor_id = ?", (mid,))}


def gravar_vistos(mid: int, linhas: list, agora: datetime) -> None:
    con = _con()
    q = _fmt(agora)
    with con:
        for x in linhas:
            con.execute("INSERT INTO automacao_vistos (monitor_id, numero_controle, assinatura, data_encerramento, situacao, "
                        "pontuacao, primeira_vez, ultima_vez) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                        "ON CONFLICT(monitor_id, numero_controle) DO UPDATE SET assinatura=excluded.assinatura, "
                        "data_encerramento=excluded.data_encerramento, situacao=excluded.situacao, "
                        "pontuacao=COALESCE(excluded.pontuacao, pontuacao), ultima_vez=excluded.ultima_vez",
                        (mid, x["numero_controle"], x["assinatura"], x.get("data_encerramento"), x.get("situacao"),
                         x.get("pontuacao"), q, q))


def notificacao_nova(chave: str, mid: int, nc: str, tipo: str) -> bool:
    """True na primeira vez que a ocorrência é notificada (UNIQUE)."""
    con = _con()
    with con:
        return con.execute("INSERT OR IGNORE INTO automacao_notificacoes (chave, monitor_id, numero_controle, tipo) "
                           "VALUES (?, ?, ?, ?)", (chave, mid, nc, tipo)).rowcount == 1


def finalizar_monitor(mid: int, agora: datetime, resumo: str) -> None:
    m = monitor(mid)
    if not m:
        return
    prox = proxima_execucao(m, agora)
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET ultima_execucao=?, proxima_execucao=?, ultimo_resultado=? WHERE id=?",
                    (_fmt(agora), _fmt(prox), resumo[:300], mid))


def adiar_monitor(mid: int, agora: datetime, minutos: int = 2) -> None:
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET proxima_execucao=? WHERE id=?",
                    (_fmt(agora + timedelta(minutes=minutos)), mid))


# ==========================================================================
# Worker: estado e eventos
# ==========================================================================

def estado_worker() -> dict:
    r = _con().execute("SELECT * FROM worker_estado WHERE id = 1").fetchone()
    return dict(r) if r else {}


def gravar_estado_worker(**valores) -> None:
    con = _con()
    campos = ("pid", "maquina", "versao", "iniciado_em", "batimento", "status", "parar", "mensagem")
    atual = estado_worker()
    dados = {k: valores.get(k, atual.get(k)) for k in campos}
    with con:
        con.execute("INSERT INTO worker_estado (id, pid, maquina, versao, iniciado_em, batimento, status, parar, mensagem) "
                    "VALUES (1, ?, ?, ?, ?, ?, ?, COALESCE(?, 0), ?) ON CONFLICT(id) DO UPDATE SET pid=excluded.pid, "
                    "maquina=excluded.maquina, versao=excluded.versao, iniciado_em=excluded.iniciado_em, "
                    "batimento=excluded.batimento, status=excluded.status, parar=excluded.parar, mensagem=excluded.mensagem",
                    [dados[k] for k in campos])


def worker_ativo(agora: datetime = None, tolerancia_s: int = 150) -> bool:
    e = estado_worker()
    b = _dt(e.get("batimento"))
    return bool(e) and e.get("status") in ("executando", "iniciando") and b is not None and \
        (agora or datetime.now()) - b <= timedelta(seconds=tolerancia_s)


def pedir_parada() -> None:
    con = _con()
    with con:
        con.execute("UPDATE worker_estado SET parar = 1 WHERE id = 1")


def evento(mensagem: str, nivel: str = "info", origem: str = "worker") -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO worker_eventos (nivel, origem, mensagem) VALUES (?, ?, ?)",
                    (nivel, origem, (mensagem or "")[:500]))
        con.execute("DELETE FROM worker_eventos WHERE id <= (SELECT MAX(id) - 5000 FROM worker_eventos)")


def eventos(limite: int = 300) -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM worker_eventos ORDER BY id DESC LIMIT ?", (limite,))]
