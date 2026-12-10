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
               ("120", "A cada 2 horas"), ("360", "A cada 6 horas"), ("720", "A cada 12 horas"),
               ("diaria", "Uma vez por dia"), ("horarios", "Horários personalizados"))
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

_SEG_POR_FREQ = {"15": 15, "30": 30, "60": 60, "120": 120, "360": 360, "720": 720}   # minutos

FUSO_PADRAO = "America/Cuiaba"
PRIORIDADES = (("alta", "Alta"), ("media", "Média"), ("baixa", "Baixa"))
OPERADORES = (("ou", "OU – qualquer palavra"), ("e", "E – todas as palavras"), ("exata", "Expressão exata"),
              ("ia", "Correspondência inteligente (IA)"))
REGRAS_EXCLUSAO = (("prioritaria", "Exclusão sempre tem prioridade"),
                   ("contexto", "Excluir só se a inclusão aparecer apenas dentro do termo excluído"))
# Regiões do IBGE (siglas oficiais): usadas para expandir a seleção em estados.
REGIOES = {"Norte": ("AC", "AM", "AP", "PA", "RO", "RR", "TO"),
           "Nordeste": ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"),
           "Centro-Oeste": ("DF", "GO", "MS", "MT"),
           "Sudeste": ("ES", "MG", "RJ", "SP"),
           "Sul": ("PR", "RS", "SC")}
UFS = tuple(sorted(u for us in REGIOES.values() for u in us))
SITUACOES = (("abertas", "Abertas"), ("recebendo", "Com propostas em recebimento"),
             ("recentes", "Publicadas recentemente (7 dias)"), ("retificadas", "Retificadas"),
             ("republicadas", "Republicadas"), ("encerrando", "Com encerramento próximo"))
TIPOS_NOTIFICACAO = (("nova", "Nova licitação encontrada"), ("alta_prioridade", "Oportunidade de alta prioridade"),
                     ("alteracao", "Alteração de edital"), ("republicacao", "Republicação"),
                     ("prazo", "Mudança de prazo"), ("encerramento", "Encerramento próximo"),
                     ("item", "Novo item compatível (monitoramento por itens)"),
                     ("resumo_diario", "Resumo diário"), ("falha", "Falha de monitoramento"))
TIPOS_PADRAO = "nova,alta_prioridade,alteracao,republicacao,prazo,encerramento,item"
MODOS_PESQUISA = (("objeto", "Somente objeto da licitação"), ("itens", "Somente descrição dos itens"),
                  ("ambos", "Objeto e itens da licitação"))
ACOES = (("registrar_radar", "Registrar no Radar"), ("favoritar", "Adicionar aos favoritos"),
         ("analisar_ia", "Analisar com IA"), ("gerar_resumo", "Gerar resumo"),
         ("whatsapp", "Enviar alerta WhatsApp"), ("relatorio", "Gerar relatório (PDF)"),
         ("aprovar_importacao", "Solicitar aprovação para importar"))
MODOS_ENVIO = (("imediato", "Imediato (a cada execução)"), ("resumo", "Agrupado nos horários de envio"))
CLASSES = ((80, "alta", "Alta prioridade"), (60, "interessante", "Oportunidade interessante"),
           (40, "avaliar", "Necessita avaliação"), (0, "baixa", "Baixa compatibilidade"))


def classificar(p) -> tuple:
    """(código, rótulo) da faixa de compatibilidade: 80-100 alta, 60-79 interessante, 40-59 avaliar, 0-39 baixa."""
    if p is None:
        return "nao_avaliada", "Não avaliada"
    for minimo, cod, rot in CLASSES:
        if p >= minimo:
            return cod, rot
    return "baixa", "Baixa compatibilidade"


def _conjunto(texto) -> set:
    return {x.strip() for x in re.split(r"[,; ]+", str(texto or "")) if x.strip()}


def ufs_efetivas(m: dict) -> list:
    """Estados escolhidos + estados das regiões escolhidas. Lista vazia = Brasil inteiro."""
    ufs = _conjunto((m.get("ufs") or "").upper())
    for r in [x for x in (m.get("regioes") or "").split(",") if x]:
        ufs |= set(REGIOES.get(r, ()))
    return sorted(ufs)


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
    # v2.9: produtos monitorados (Radar › Monitoramento de itens) reaproveitados sem duplicar palavras-chave
    prods = d.get("produtos") or ""
    if isinstance(prods, (list, tuple, set)):
        prods = ",".join(str(x) for x in prods)
    d["produtos"] = ",".join(sorted({str(int(x)) for x in re.split(r"[,; ]+", str(prods)) if x.strip()}, key=int))
    d["modo_pesquisa"] = d.get("modo_pesquisa") or "objeto"
    if d["modo_pesquisa"] not in dict(MODOS_PESQUISA):
        raise ErroMonitor("Modo de pesquisa inválido.")
    if d["modo_pesquisa"] != "objeto" and not d["produtos"]:
        raise ErroMonitor("Selecione ao menos um produto monitorado para pesquisar nos itens das licitações.")
    if not d["palavras"] and not d["produtos"]:
        raise ErroMonitor("Informe ao menos uma palavra-chave de inclusão (ou selecione produtos monitorados).")
    ufs = sorted({u.strip().upper() for u in re.split(r"[,; ]+", d.get("ufs") or "") if u.strip()})
    if any(not re.fullmatch(r"[A-Z]{2}", u) for u in ufs):
        raise ErroMonitor("Estados inválidos: use siglas separadas por vírgula (ex.: MT, MS).")
    d["ufs"] = ",".join(ufs)
    mun = d.get("municipios") or []
    if isinstance(mun, str):
        mun = json.loads(mun) if mun.strip().startswith("[") else []
    d["municipios"] = json.dumps([{"uf": x["uf"], "codigo": str(x["codigo"]), "nome": x.get("nome", "")}
                                  for x in mun if x.get("codigo")], ensure_ascii=False)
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
    # ---- v2.8: cadastro de automações
    d["descricao"] = (d.get("descricao") or "").strip()[:500]
    d["categoria"] = (d.get("categoria") or "").strip()[:80]
    d["prioridade"] = d.get("prioridade") or "media"
    if d["prioridade"] not in dict(PRIORIDADES):
        raise ErroMonitor("Prioridade inválida.")
    d["operador"] = d.get("operador") or "ou"
    if d["operador"] not in dict(OPERADORES):
        raise ErroMonitor("Operador das palavras-chave inválido.")
    d["regra_exclusao"] = d.get("regra_exclusao") or "prioritaria"
    if d["regra_exclusao"] not in dict(REGRAS_EXCLUSAO):
        raise ErroMonitor("Regra de exclusão inválida.")
    regs = [r.strip() for r in (d.get("regioes") or "").split(",") if r.strip()]
    if any(r not in REGIOES for r in regs):
        raise ErroMonitor("Região inválida.")
    d["regioes"] = ",".join(sorted(set(regs)))
    if any(u not in UFS for u in ufs):
        raise ErroMonitor("Estado inválido: " + ", ".join(u for u in ufs if u not in UFS))
    efetivas = ufs_efetivas(d)
    for x in json.loads(d["municipios"]):
        if efetivas and x["uf"] not in efetivas:
            raise ErroMonitor(f"O município {x['nome']} não pertence aos estados/regiões selecionados.")
    sits = sorted(_conjunto(d.get("situacoes")))
    if any(x not in dict(SITUACOES) for x in sits):
        raise ErroMonitor("Situação de licitação inválida.")
    d["situacoes"] = ",".join(sits)
    d["incluir_sigiloso"] = 0 if d.get("incluir_sigiloso", 1) in (0, False, "0") else 1
    for k, rot, maximo in (("min_itens", "quantidade mínima de itens", 100000),
                           ("prazo_min_dias", "prazo mínimo restante (dias)", 365),
                           ("dias_encerramento", "aviso de encerramento próximo (dias)", 60)):
        v = d.get(k)
        if v in (None, ""):
            d[k] = 3 if k == "dias_encerramento" else None
            continue
        try:
            d[k] = int(str(v).strip())
        except ValueError:
            raise ErroMonitor(f"Informe um número inteiro em {rot}.") from None
        if d[k] < 0 or d[k] > maximo:
            raise ErroMonitor(f"Valor fora do limite em {rot}.")
    he = [_horario(h) for h in lista_texto(d.get("horarios_envio"))]
    d["horarios_envio"] = ",".join(sorted({h.strftime("%H:%M") for h in he if h}))
    d["modo_envio"] = d.get("modo_envio") or "imediato"
    if d["modo_envio"] not in dict(MODOS_ENVIO):
        raise ErroMonitor("Modo de envio inválido.")
    if d["modo_envio"] == "resumo" and not d["horarios_envio"]:
        raise ErroMonitor("Informe os horários de envio dos resumos (ex.: 08:00, 12:00, 17:00).")
    d["fuso"] = (d.get("fuso", FUSO_PADRAO) or "").strip()
    if d["fuso"]:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(d["fuso"])
        except Exception:  # noqa: BLE001
            raise ErroMonitor(f"Fuso horário inválido: {d['fuso']}") from None
    tipos = _conjunto(d.get("tipos_notificacao", TIPOS_PADRAO))
    if any(t not in dict(TIPOS_NOTIFICACAO) for t in tipos):
        raise ErroMonitor("Tipo de notificação inválido.")
    d["tipos_notificacao"] = ",".join(t for t, _ in TIPOS_NOTIFICACAO if t in tipos)
    if "acoes" in m and m.get("acoes") is not None:      # cadastro v2.8: as ações governam os interruptores
        acoes = _conjunto(m.get("acoes"))
        if any(a not in dict(ACOES) for a in acoes):
            raise ErroMonitor("Ação automática inválida.")
        d["analise_ia"] = int("analisar_ia" in acoes)
        d["notificar_whatsapp"] = int("whatsapp" in acoes)
    else:                                                  # registros/chamadas da v2.7
        acoes = {"registrar_radar"} | ({"whatsapp"} if d["notificar_whatsapp"] else set()) | \
                ({"analisar_ia"} if d["analise_ia"] else set())
    acoes.add("registrar_radar")            # o Radar sempre guarda o que foi consultado (cache oficial)
    d["acoes"] = ",".join(a for a, _ in ACOES if a in acoes)
    d["avisar_alteracoes"] = int(bool(d["avisar_alteracoes"]) and ("alteracao" in tipos or "republicacao" in tipos))
    d["avisar_prazos"] = int(bool(d["avisar_prazos"]) and "prazo" in tipos)
    if d["operador"] == "ia" and not d["palavras"] and d["modo_pesquisa"] == "objeto":
        raise ErroMonitor("Informe as palavras-chave para a correspondência inteligente.")
    return d


def tem(m: dict, campo: str, valor: str) -> bool:
    return valor in _conjunto(m.get(campo))


CAMPOS = ("nome", "palavras", "excluir", "ufs", "municipios", "modalidades", "valor_min", "valor_max", "fontes",
          "frequencia", "horarios", "hora_inicio", "hora_fim", "dias_semana", "destinatarios", "notificar_whatsapp",
          "notificar_painel", "analise_ia", "pontuacao_minima", "avisar_alteracoes", "avisar_prazos", "status",
          "descricao", "categoria", "prioridade", "operador", "regra_exclusao", "regioes", "situacoes",
          "incluir_sigiloso", "min_itens", "prazo_min_dias", "dias_encerramento", "horarios_envio", "modo_envio",
          "fuso", "tipos_notificacao", "acoes", "produtos", "modo_pesquisa")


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


def _zona(m: dict):
    nome = (m.get("fuso") or "").strip()
    if not nome:
        return None
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(nome)
    except Exception:  # noqa: BLE001 - fuso inválido/sem tzdata: usa o relógio do computador
        return None


def para_fuso(m: dict, local: datetime) -> datetime:
    """Horário do computador (ingênuo) -> horário no fuso da automação (ingênuo)."""
    z = _zona(m)
    return local.astimezone(z).replace(tzinfo=None) if z else local


def do_fuso(m: dict, no_fuso: datetime) -> datetime:
    """Horário no fuso da automação (ingênuo) -> horário do computador (ingênuo), que é o gravado no banco."""
    z = _zona(m)
    return no_fuso.replace(tzinfo=z).astimezone().replace(tzinfo=None) if z else no_fuso


def permitido(m: dict, quando_local: datetime) -> bool:
    return _permitido(m, para_fuso(m, quando_local))


def proxima_execucao(m: dict, depois: datetime) -> datetime:
    """Próximo horário permitido estritamente depois de `depois` (horário do computador). Dias, janela e
    horários são interpretados no fuso da automação (padrão America/Cuiaba)."""
    return do_fuso(m, _proxima_no_fuso(m, para_fuso(m, depois)))


def proximo_envio(m: dict, depois: datetime) -> Optional[datetime]:
    """Próximo horário de envio de resumos (horários de envio, dias da semana), no horário do computador."""
    hs = [_horario(h) for h in (m.get("horarios_envio") or "").split(",") if h.strip()]
    if not hs:
        return None
    return do_fuso(m, _proxima_no_fuso(dict(m, frequencia="horarios", horarios=m["horarios_envio"]),
                                       para_fuso(m, depois)))


def ultimo_envio(m: dict, ate: datetime) -> Optional[datetime]:
    """Último horário de envio já ocorrido (<= ate), olhando até 8 dias para trás."""
    hs = sorted(_horario(h) for h in (m.get("horarios_envio") or "").split(",") if h.strip())
    if not hs:
        return None
    ate_f = para_fuso(m, ate)
    for dia in range(0, 9):
        data = (ate_f - timedelta(days=dia)).date()
        for h in reversed(hs):
            c = datetime.combine(data, h)
            if c <= ate_f and _permitido(dict(m, hora_inicio="", hora_fim=""), c):
                return do_fuso(m, c)
    return None


def _proxima_no_fuso(m: dict, depois: datetime) -> datetime:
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
    if imediata and permitido(m, agora) and m["frequencia"] not in ("diaria", "horarios"):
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
        "ORDER BY CASE prioridade WHEN 'alta' THEN 0 WHEN 'media' THEN 1 ELSE 2 END, proxima_execucao, id",
        (_fmt(agora),))]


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
              "mensagem", "fonte", "descartados", "analises_ia", "falhas")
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


def execucoes(monitor_id: int = None, limite: int = 300, status: str = None, desde: str = None,
              ate: str = None) -> list:
    """Histórico com filtros por automação, situação e período (datas 'AAAA-MM-DD')."""
    sql, cond, args = "SELECT * FROM automacao_execucoes", [], []
    if monitor_id:
        cond.append("monitor_id = ?")
        args.append(monitor_id)
    if status:
        cond.append("status = ?")
        args.append(status)
    if desde:
        cond.append("iniciada_em >= ?")
        args.append(desde[:10] + " 00:00:00")
    if ate:
        cond.append("iniciada_em <= ?")
        args.append(ate[:10] + " 23:59:59")
    if cond:
        sql += " WHERE " + " AND ".join(cond)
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
    """Primeira identificação, última atualização, pontuação/classificação, alterações relevantes e resumo."""
    con = _con()
    q = _fmt(agora)
    with con:
        for x in linhas:
            p = x.get("pontuacao")
            con.execute("INSERT INTO automacao_vistos (monitor_id, numero_controle, assinatura, data_encerramento, situacao, "
                        "pontuacao, primeira_vez, ultima_vez, classificacao, oportunidade, resumo, alteracoes, "
                        "ultima_alteracao) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL) "
                        "ON CONFLICT(monitor_id, numero_controle) DO UPDATE SET assinatura=excluded.assinatura, "
                        "data_encerramento=excluded.data_encerramento, situacao=excluded.situacao, "
                        "pontuacao=COALESCE(excluded.pontuacao, pontuacao), ultima_vez=excluded.ultima_vez, "
                        "classificacao=COALESCE(excluded.classificacao, classificacao), "
                        "oportunidade=MAX(oportunidade, excluded.oportunidade), "
                        "resumo=COALESCE(excluded.resumo, resumo), "
                        "alteracoes=alteracoes + CASE WHEN ? <> '' THEN 1 ELSE 0 END, "
                        "ultima_alteracao=CASE WHEN ? <> '' THEN ? ELSE ultima_alteracao END",
                        (mid, x["numero_controle"], x["assinatura"], x.get("data_encerramento"), x.get("situacao"),
                         p, q, q, classificar(p)[0] if p is not None else None, int(bool(x.get("oportunidade"))),
                         x.get("resumo"), x.get("alteracao") or "", x.get("alteracao") or "",
                         f"{q} · {x.get('alteracao') or ''}"[:200]))
            if x.get("itens") is not None:      # assinatura dos itens compatíveis (monitoramento por itens)
                con.execute("UPDATE automacao_vistos SET itens = ? WHERE monitor_id = ? AND numero_controle = ?",
                            (x["itens"], mid, x["numero_controle"]))


def oportunidades(mid: int = None, limite: int = 500) -> list:
    """Oportunidades identificadas (licitações que passaram pelos filtros e pela pontuação mínima)."""
    sql = ("SELECT v.*, m.nome AS automacao, r.objeto, r.orgao, r.municipio, r.uf, r.valor_estimado, r.modalidade "
           "FROM automacao_vistos v JOIN automacao_monitores m ON m.id = v.monitor_id "
           "LEFT JOIN radar_licitacoes r ON r.numero_controle = v.numero_controle WHERE v.oportunidade = 1")
    args = []
    if mid:
        sql += " AND v.monitor_id = ?"
        args.append(mid)
    sql += " ORDER BY v.primeira_vez DESC LIMIT ?"
    return [dict(r) for r in _con().execute(sql, args + [limite])]


def contar_oportunidades(mid: int) -> int:
    return _con().execute("SELECT COUNT(*) FROM automacao_vistos WHERE monitor_id = ? AND oportunidade = 1",
                          (mid,)).fetchone()[0]


def somar_alertas(mid: int, n: int) -> None:
    if n:
        con = _con()
        with con:
            con.execute("UPDATE automacao_monitores SET alertas_enviados = alertas_enviados + ? WHERE id = ?", (n, mid))


# ---------------------------------------------------------------- fila de resumos e entregas
def enfileirar_alerta(mid: int, nc: str, tipo: str, chave: str, detalhe: str = "", pontuacao=None) -> bool:
    con = _con()
    with con:
        return con.execute("INSERT OR IGNORE INTO automacao_fila_alertas (monitor_id, numero_controle, tipo, chave, "
                           "detalhe, pontuacao) VALUES (?, ?, ?, ?, ?, ?)",
                           (mid, nc, tipo, chave, detalhe, pontuacao)).rowcount == 1


def alertas_pendentes(mid: int, criados_ate: datetime = None) -> list:
    sql, args = "SELECT * FROM automacao_fila_alertas WHERE monitor_id = ? AND enviado_em IS NULL", [mid]
    if criados_ate:
        sql += " AND criado_em <= ?"
        args.append(_fmt(criados_ate))
    return [dict(r) for r in _con().execute(sql + " ORDER BY id", args)]


def marcar_alertas_enviados(ids: list, agora: datetime) -> None:
    con = _con()
    with con:
        con.executemany("UPDATE automacao_fila_alertas SET enviado_em = ? WHERE id = ?", [(_fmt(agora), i) for i in ids])


def resumos_devidos(agora: datetime) -> list:
    """Automações em modo resumo com alertas criados antes do último horário de envio já ocorrido."""
    saida = []
    for m in monitores():
        if m.get("modo_envio") != "resumo":
            continue
        ult = ultimo_envio(m, agora)
        if ult and alertas_pendentes(m["id"], ult):
            saida.append((m, ult))
    return saida


def entrega_nova(numero: str, nc: str, tipo: str, assin: str, mid: int, agora: datetime = None) -> bool:
    """Registra que `numero` recebeu a ocorrência; False se ele já a recebeu (de qualquer automação)."""
    con = _con()
    with con:
        return con.execute("INSERT OR IGNORE INTO automacao_entregas (numero, numero_controle, tipo, assinatura, "
                           "monitor_id, quando) VALUES (?, ?, ?, ?, ?, ?)",
                           (numero, nc, tipo, assin or "", mid, _fmt(agora or datetime.now()))).rowcount == 1


def entregas(nc: str = None, limite: int = 500) -> list:
    sql, args = "SELECT * FROM automacao_entregas", []
    if nc:
        sql += " WHERE numero_controle = ?"
        args.append(nc)
    return [dict(r) for r in _con().execute(sql + " ORDER BY quando DESC LIMIT ?", args + [limite])]


def resumo_diario_devido(m: dict, agora: datetime) -> bool:
    prox = _dt(m.get("proximo_resumo_diario"))
    return prox is not None and prox <= agora


def agendar_resumo_diario(m: dict, agora: datetime) -> Optional[datetime]:
    """Primeiro horário de envio do dia seguinte (ou 08:00) no fuso da automação."""
    if not tem(m, "tipos_notificacao", "resumo_diario"):
        prox = None
    else:
        base = dict(m, horarios_envio=(m.get("horarios_envio") or "08:00").split(",")[0])
        prox = proximo_envio(base, agora)
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET proximo_resumo_diario = ? WHERE id = ?",
                    (_fmt(prox) if prox else None, m["id"]))
    return prox


def central(agora: datetime = None) -> dict:
    """Indicadores da Central de Automações."""
    agora = agora or datetime.now()
    con = _con()
    um = lambda sql, *a: con.execute(sql, a).fetchone()[0]  # noqa: E731
    return {
        "cadastradas": um("SELECT COUNT(*) FROM automacao_monitores"),
        "ativas": um("SELECT COUNT(*) FROM automacao_monitores WHERE status = 'ativo'"),
        "pausadas": um("SELECT COUNT(*) FROM automacao_monitores WHERE status = 'pausado'"),
        "oportunidades": um("SELECT COUNT(*) FROM automacao_vistos WHERE oportunidade = 1"),
        "alertas": um("SELECT COALESCE(SUM(alertas_enviados), 0) FROM automacao_monitores"),
        "ultima": um("SELECT MAX(ultima_execucao) FROM automacao_monitores"),
        "proxima": None if ligado("automacoes_pausadas") else
        um("SELECT MIN(proxima_execucao) FROM automacao_monitores WHERE status = 'ativo'"),
        "worker": worker_ativo(agora),
    }


def em_execucao() -> set:
    agora = _fmt(datetime.now())
    return {int(r["nome"].split(":")[1]) for r in _con().execute(
        "SELECT nome FROM travas WHERE nome LIKE 'monitor:%' AND expira_em >= ?", (agora,))}


def notificacao_nova(chave: str, mid: int, nc: str, tipo: str) -> bool:
    """True na primeira vez que a ocorrência é notificada (UNIQUE)."""
    con = _con()
    with con:
        return con.execute("INSERT OR IGNORE INTO automacao_notificacoes (chave, monitor_id, numero_controle, tipo) "
                           "VALUES (?, ?, ?, ?)", (chave, mid, nc, tipo)).rowcount == 1


def finalizar_monitor(mid: int, agora: datetime, resumo: str, status: str = "concluida") -> None:
    m = monitor(mid)
    if not m:
        return
    prox = proxima_execucao(m, agora)
    con = _con()
    with con:
        con.execute("UPDATE automacao_monitores SET ultima_execucao=?, proxima_execucao=?, ultimo_resultado=?, "
                    "ultimo_status=?, oportunidades=(SELECT COUNT(*) FROM automacao_vistos WHERE monitor_id=? AND "
                    "oportunidade=1) WHERE id=?", (_fmt(agora), _fmt(prox), resumo[:300], status, mid, mid))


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
