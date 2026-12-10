"""
automacao.py - Motor das Automações / Radar Automático (executado pelo Worker ou pelo botão "Executar agora";
sem tkinter).

Para cada automação:
  1. trava da automação (impede duas execuções simultâneas, inclusive entre a interface e o Worker);
  2. consulta por estado (ou nacional, quando há muitos estados) com propostas abertas, REUTILIZANDO o Radar
     Licitei (mesmo cliente HTTP, paginação, normalização, cache SQLite, retentativas e trava global
     "radar_api": uma consulta às APIs do governo por vez);
  3. filtros locais: palavras de inclusão (OU / E / expressão exata / correspondência inteligente por IA),
     exclusão (com prioridade ou por contexto), regiões/estados/municípios, modalidades, situação (abertas,
     em recebimento, recentes, retificadas, republicadas, encerramento próximo), faixa de valor, valor sigiloso,
     quantidade mínima de itens e prazo mínimo restante. Textos normalizados (sem acento/maiúsculas) apenas para
     comparar: os dados originais do edital não são alterados;
  4. comparação com o que a automação já viu: novas, alterações/republicações, mudanças de prazo e encerramento
     próximo;
  5. compatibilidade com o portfólio (0-100, classificação 80/60/40) e, se habilitada, análise por IA com os
     provedores já configurados (com alternância); sem dados financeiros o parecer é sempre PRELIMINAR;
  6. ações automáticas configuradas: registrar no Radar, favoritar, gerar resumo, relatório PDF, alertas
     (Dashboard e WhatsApp, imediatos ou agrupados nos horários de envio) e pedido de aprovação para importar;
  7. registra a execução (histórico) e calcula a próxima (agenda persistente no banco, no fuso da automação).

Cada ocorrência é avisada uma única vez por destinatário, mesmo que duas automações encontrem a mesma licitação.
A primeira execução apenas registra a linha de base e envia um resumo.
Nunca envia propostas, lances ou participa de licitações; não altera licitações cadastradas.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional

import automacao_dados as A
import compatibilidade as C
import radar_api as R
import radar_dados as RD
import radar_itens as RI

TRAVA_API = "radar_api"
TRAVA_MONITOR = "monitor:{}"
TTL_MONITOR_S = 45 * 60
TTL_API_S = 20 * 60
SITUACOES_ALERTA = ("Suspensa", "Revogada", "Anulada")
MAX_UFS_SEPARADAS = 9          # acima disso, uma consulta nacional é mais eficiente que uma por estado
DIAS_RECENTES = 7
RE_REPUBLICACAO = re.compile(r"\b(republica\w*|reabertura|reaberta|nova data|novo prazo)\b")
LINK_PNCP = "https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}"


# ==========================================================================
# Filtros
# ==========================================================================

def filtros_do_monitor(m: dict) -> list:
    """Uma consulta por estado (o PNCP não filtra por palavra: o filtro é local). Sem estados = Brasil inteiro.
    Com muitos estados, uma única consulta nacional evita dezenas de paginações redundantes."""
    ufs = A.ufs_efetivas(m)
    if not ufs or len(ufs) > MAX_UFS_SEPARADAS:
        ufs = [""]
    mods = [int(x) for x in (m.get("modalidades") or "").split(",") if x]
    modalidade = mods[0] if len(mods) == 1 else None
    return [R.Filtros(uf=u, situacao="abertas", fonte=m.get("fontes") or "ambas", modalidade=modalidade) for u in ufs]


def _norm(t: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", R.sem_acentos(t or "")).split())


def _texto(reg: dict) -> str:
    return _norm(" ".join((reg.get("objeto") or "", reg.get("informacao_complementar") or "")))


def _tem_palavras(alvo: str, termo: str) -> bool:
    """Todas as palavras do termo presentes (em qualquer ordem)."""
    palavras = set(alvo.split())
    return all(w in palavras or _plural(w) in palavras or _singular(w) in palavras for w in termo.split())


def _plural(w: str) -> str:
    return w + "s" if not w.endswith("s") else w


def _singular(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def _tem_frase(alvo: str, termo: str) -> bool:
    return bool(termo) and f" {termo} " in f" {alvo} "


def _inclui(alvo: str, termos: list, operador: str) -> bool:
    if not termos:
        return True
    if operador == "e":
        return all(_tem_palavras(alvo, t) for t in termos)
    if operador == "exata":
        return any(_tem_frase(alvo, t) for t in termos)
    if operador == "ia":   # pré-seleção ampla; a IA decide depois (ver _correspondencia_ia)
        return any(_tem_palavras(alvo, t) for t in termos) or \
            any(w in alvo.split() for t in termos for w in t.split() if len(w) >= 3)
    return any(_tem_palavras(alvo, t) for t in termos)


def sigiloso(reg: dict) -> bool:
    """Sem valor estimado divulgado (orçamento sigiloso ou não informado)."""
    v = reg.get("valor_estimado")
    try:
        return v in (None, "") or Decimal(str(v)) == 0
    except InvalidOperation:
        return True


def _dt(t) -> Optional[datetime]:
    t = (t or "")[:19].replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(t[:len(datetime(2000, 1, 1).strftime(fmt))], fmt)
        except ValueError:
            continue
    return None


def republicada(reg: dict) -> bool:
    return bool(RE_REPUBLICACAO.search(_texto(reg)))


def retificada(reg: dict) -> bool:
    """Atualizada na fonte depois da publicação (retificação / alteração do edital)."""
    pub, atu = _dt(reg.get("data_publicacao")), _dt(_atualizacao_fonte(reg))
    return bool(pub and atu and atu - pub > timedelta(hours=12))


def _situacao_ok(reg: dict, m: dict, agora: datetime) -> bool:
    escolhidas = [x for x in (m.get("situacoes") or "").split(",") if x]
    if not escolhidas:
        return True
    enc, abe, pub = _dt(reg.get("data_encerramento")), _dt(reg.get("data_abertura")), _dt(reg.get("data_publicacao"))
    dias = int(m.get("dias_encerramento") or 3)
    testes = {
        "abertas": enc is None or enc >= agora,
        "recebendo": (abe is None or abe <= agora) and (enc is None or enc >= agora),
        "recentes": pub is not None and agora - pub <= timedelta(days=DIAS_RECENTES),
        "retificadas": retificada(reg),
        "republicadas": republicada(reg),
        "encerrando": enc is not None and agora <= enc <= agora + timedelta(days=dias),
    }
    return any(testes.get(x, False) for x in escolhidas)


def motivo_descarte(reg: dict, m: dict, agora: datetime = None, ignorar_palavras: bool = False) -> str:
    """'' quando a licitação passa pelos filtros; senão, o motivo (para auditoria e testes).
    ignorar_palavras=True: aplica só os filtros geográficos/modalidade/valor/prazo/situação (candidatas da pesquisa
    por itens: a licitação não é descartada só porque o objeto geral não contém a palavra-chave)."""
    agora = agora or datetime.now()
    alvo = _texto(reg)
    incluir = [_norm(p) for p in A.lista_texto(m.get("palavras"))]
    operador = m.get("operador") or "ou"
    if not ignorar_palavras and not _inclui(alvo, incluir, operador):
        return "palavras de inclusão"
    excluir = [_norm(p) for p in A.lista_texto(m.get("excluir"))]
    presentes = [t for t in excluir if _tem_frase(alvo, t)] if not ignorar_palavras else []
    if presentes:
        if (m.get("regra_exclusao") or "prioritaria") == "prioritaria":
            return "palavra de exclusão"
        resto = alvo
        for t in presentes:
            resto = f" {resto} ".replace(f" {t} ", " ")
        if not _inclui(" ".join(resto.split()), incluir, "ou" if operador == "ia" else operador):
            return "palavra de exclusão"
    mun = json.loads(m.get("municipios") or "[]")
    if mun and str(reg.get("codigo_ibge") or "") not in {str(x["codigo"]) for x in mun}:
        return "município"
    ufs = A.ufs_efetivas(m)
    if ufs and not mun and (reg.get("uf") or "") not in ufs:
        return "estado"
    mods = {int(x) for x in (m.get("modalidades") or "").split(",") if x}
    if mods and (reg.get("modalidade_id") is None or int(reg["modalidade_id"]) not in mods):
        return "modalidade"
    if sigiloso(reg):
        if not int(m.get("incluir_sigiloso", 1)):
            return "valor sigiloso/não informado"
    elif m.get("valor_min") or m.get("valor_max"):
        v = Decimal(str(reg["valor_estimado"]))
        if m.get("valor_min") and v < Decimal(m["valor_min"]):
            return "valor abaixo do mínimo"
        if m.get("valor_max") and v > Decimal(m["valor_max"]):
            return "valor acima do máximo"
    if m.get("prazo_min_dias") not in (None, ""):
        enc = _dt(reg.get("data_encerramento"))
        if enc is not None and enc - agora < timedelta(days=int(m["prazo_min_dias"])):
            return "prazo restante menor que o mínimo"
    if m.get("min_itens") not in (None, "", 0):
        n = _qtd_itens(reg["numero_controle"])
        if n is not None and n < int(m["min_itens"]):
            return "poucos itens"
    if not _situacao_ok(reg, m, agora):
        return "situação"
    return ""


def aceita(reg: dict, m: dict, agora: datetime = None) -> bool:
    return motivo_descarte(reg, m, agora) == ""


def _qtd_itens(nc: str) -> Optional[int]:
    """Quantidade de itens quando já conhecida (detalhes baixados pelo Radar); None = desconhecida."""
    try:
        n = len(RD.itens(nc))
    except Exception:  # noqa: BLE001
        return None
    return n or None


# ==========================================================================
# Comparação
# ==========================================================================

def _atualizacao_fonte(reg: dict) -> str:
    try:
        d = json.loads(reg.get("dados_originais") or "{}")
    except ValueError:
        return ""
    for fonte in (d, d.get("pncp") or {}, d.get("compras") or {}):
        if isinstance(fonte, dict):
            for k in ("dataAtualizacaoGlobal", "dataAtualizacao", "dataAtualizacaoPncp"):
                if fonte.get(k):
                    return str(fonte[k])
    return ""


def assinatura(reg: dict) -> str:
    partes = [reg.get("objeto") or "", str(reg.get("valor_estimado") or ""), reg.get("situacao_nome") or "",
              reg.get("data_abertura") or "", reg.get("data_encerramento") or "", _atualizacao_fonte(reg)]
    return hashlib.sha256("|".join(partes).encode("utf-8")).hexdigest()[:20]


def comparar(registros: list, vistos: dict) -> tuple:
    """(novos, alterados, prazos) - listas de (reg, detalhe)."""
    novos, alterados, prazos = [], [], []
    for r in registros:
        v = vistos.get(r["numero_controle"])
        if v is None:
            novos.append((r, ""))
            continue
        if (v.get("data_encerramento") or "") != (r.get("data_encerramento") or "") and r.get("data_encerramento"):
            prazos.append((r, f"prazo de propostas: {_data_br(v.get('data_encerramento'))} → "
                              f"{_data_br(r.get('data_encerramento'))}"))
        elif v.get("assinatura") != assinatura(r):
            sit = r.get("situacao_nome") or ""
            det = f"situação: {sit}" if sit in SITUACOES_ALERTA and sit != v.get("situacao") else "edital/dados atualizados na fonte"
            alterados.append((r, det))
    return novos, alterados, prazos


def _data_br(t) -> str:
    t = (t or "")[:16]
    if len(t) >= 10 and t[4] == "-":
        return f"{t[8:10]}/{t[5:7]}/{t[:4]}" + (f" às {t[11:16]}" if len(t) >= 16 and t[11:16] != "00:00" else "")
    return t or "—"


def _moeda(v) -> str:
    if v in (None, ""):
        return "não informado"
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return "não informado"
    if d == 0:
        return "sigiloso / não informado"
    s = f"{d:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def link_edital(reg: dict) -> str:
    if reg.get("cnpj") and reg.get("ano") and reg.get("sequencial"):
        return LINK_PNCP.format(cnpj=reg["cnpj"], ano=reg["ano"], seq=reg["sequencial"])
    return reg.get("link_origem") or ""


# ==========================================================================
# Consulta (cache + APIs, sempre pelo Radar Licitei)
# ==========================================================================

def obter_registros(filtros: R.Filtros, dono: str, agora: datetime, sessao=None, forcar=False,
                    progresso: Callable = None) -> dict:
    """{"registros", "do_cache", "requisicoes", "incompleta", "aviso", "ocupado"}"""
    cc = RD.config_cache()
    if cc.ativo and not forcar:
        c = RD.consulta_cache(filtros, cc.minutos, agora=agora)
        if c is not None:
            return {"registros": c["registros"], "do_cache": True, "requisicoes": 0, "incompleta": False,
                    "aviso": "", "ocupado": False}
    if not A.adquirir_trava(TRAVA_API, dono, TTL_API_S, agora):
        # outra consulta às APIs está em andamento (interface ou outra automação): usa cache vencido, se houver
        c = RD.consulta_cache(filtros, cc.minutos, permitir_vencido=True, agora=agora)
        if c is not None:
            return {"registros": c["registros"], "do_cache": True, "requisicoes": 0, "incompleta": False,
                    "aviso": "cache anterior (APIs ocupadas)", "ocupado": False}
        return {"registros": [], "do_cache": False, "requisicoes": 0, "incompleta": True,
                "aviso": "APIs ocupadas por outra consulta", "ocupado": True}
    try:
        cfg = RD.configuracao()
        t0 = time.monotonic()
        cli = R.ClienteHTTP(timeout=cfg.timeout, sessao=sessao)
        iniciada = agora.strftime(A.FMT)
        res = R.buscar(filtros, cli, cfg, progresso=progresso)
        RD.salvar_resultados(res.registros)
        RD.registrar_logs(res.logs)
        RD.registrar_consulta(filtros, res, iniciada, int((time.monotonic() - t0) * 1000), lembrar=False)
    finally:
        A.liberar_trava(TRAVA_API, dono)
    registros = res.registros
    aviso = "; ".join(res.avisos)
    if res.incompleta and cc.usar_anterior:
        ant = RD.consulta_cache(filtros, cc.minutos, permitir_vencido=True, agora=agora)
        if ant is not None:   # fonte fora do ar: completa com o último resultado completo
            vistos = {r["numero_controle"] for r in registros}
            registros = registros + [r for r in ant["registros"] if r["numero_controle"] not in vistos]
            aviso = "consulta incompleta: complementada com o cache anterior" + ("; " + aviso if aviso else "")
    return {"registros": registros, "do_cache": False, "requisicoes": res.requisicoes, "incompleta": res.incompleta,
            "aviso": aviso, "ocupado": False}


# ==========================================================================
# Progresso (execução manual)
# ==========================================================================

class Progresso:
    """Percentual real: consulta às APIs 0–80 % (cada estado/consulta vale a mesma fração; dentro dela, o
    percentual informado pelo Radar), filtros 80–85 %, análise de compatibilidade/IA 85–95 %, ações e
    notificações 95–100 %. Nunca regride."""

    def __init__(self, callback: Callable = None, nome: str = ""):
        self.cb, self.nome, self.t0, self.pct = callback, nome, time.monotonic(), 0.0
        self.info = {"automacao": nome, "etapa": "", "fonte": "", "pagina": None, "total_paginas": None,
                     "registros": 0, "compativeis": None}

    def __call__(self, pct: float = None, **info):
        if pct is not None:
            self.pct = max(self.pct, min(100.0, float(pct)))
        self.info.update({k: v for k, v in info.items() if v is not None})
        if self.cb:
            self.cb(dict(self.info, percentual=round(self.pct, 1), decorrido=time.monotonic() - self.t0))

    def faixa(self, inicio: float, fim: float, fonte: str):
        def interno(d: dict):
            p = d.get("percentual")
            pct = inicio + (fim - inicio) * (max(0, min(100, p)) / 100) if p is not None else None
            etapa = d.get("etapa") or ""
            self(pct, etapa=f"Consultando {etapa}".strip(), fonte=fonte if not etapa else etapa,
                 pagina=d.get("pagina"), total_paginas=d.get("total_paginas"), registros=d.get("registros"))
        return interno


# ==========================================================================
# Execução
# ==========================================================================

def executar_monitor(mid: int, origem: str = "worker", dono: str = None, agora: datetime = None, sessao=None,
                     forcar_api=False, avaliar_ia=None, notificar=True, progresso: Callable = None,
                     executar_ia=None) -> dict:
    """Executa uma automação. Retorna o resumo (também gravado em automacao_execucoes)."""
    agora = agora or datetime.now()
    dono = dono or A.dono_processo(origem)
    m = A.monitor(mid)
    if m is None:
        return {"status": "falha", "mensagem": "Automação não encontrada."}
    prog = Progresso(progresso, m["nome"])
    trava = TRAVA_MONITOR.format(mid)
    if not A.adquirir_trava(trava, dono, TTL_MONITOR_S, agora):
        A.registrar_ignorada(m, origem, "Já em execução por outro processo.", agora)
        return {"status": "ignorada", "mensagem": "A automação já está em execução."}
    t0 = time.monotonic()
    eid = A.iniciar_execucao(m, origem, dono, agora)
    prog(0, etapa="Iniciando")
    try:
        resumo = _executar(m, dono, agora, sessao, forcar_api, avaliar_ia, notificar, prog, executar_ia)
    except Exception as exc:  # noqa: BLE001 - registra a falha e reagenda (recuperação automática)
        msg = f"{type(exc).__name__}: {exc}"[:300]
        A.concluir_execucao(eid, "falha", datetime.now(), duracao_ms=int((time.monotonic() - t0) * 1000), mensagem=msg,
                            falhas=msg)
        A.finalizar_monitor(mid, agora, f"Falha: {msg}", "falha")
        A.liberar_trava(trava, dono)
        if notificar:
            _avisar_falha(m, msg, agora)
        prog(etapa="Falha")
        return {"status": "falha", "mensagem": msg}
    if resumo.get("ocupado"):
        A.concluir_execucao(eid, "ignorada", datetime.now(), mensagem="APIs ocupadas por outra consulta; nova "
                            "tentativa em 2 minutos.")
        A.adiar_monitor(mid, agora, 2)
        A.liberar_trava(trava, dono)
        return dict(resumo, status="ignorada")
    status = "concluida"
    A.concluir_execucao(eid, status, datetime.now(), encontrados=resumo["encontrados"], novos=len(resumo["novos"]),
                        alterados=len(resumo["alterados"]), prazos=len(resumo["prazos"]),
                        notificacoes=resumo["notificacoes"], do_cache=int(resumo["do_cache"]),
                        requisicoes=resumo["requisicoes"], duracao_ms=int((time.monotonic() - t0) * 1000),
                        mensagem=resumo["mensagem"], fonte=resumo["fonte"], descartados=resumo["descartados"],
                        analises_ia=resumo["analises_ia"], falhas=resumo["falhas"] or None)
    A.finalizar_monitor(mid, agora, resumo["mensagem"], status)
    if not _dt(m.get("proximo_resumo_diario")):
        A.agendar_resumo_diario(A.monitor(mid), agora)
    A.liberar_trava(trava, dono)
    prog(100, etapa="Concluída", compativeis=resumo["encontrados"])
    return dict(resumo, status=status, execucao=eid)


def _executar(m: dict, dono: str, agora: datetime, sessao, forcar_api, avaliar_ia, notificar, prog: Progresso,
              executar_ia) -> dict:
    registros, do_cache, req, avisos = {}, True, 0, []
    filtros = filtros_do_monitor(m)
    fonte_nome = {"ambas": "PNCP + Compras.gov.br", "pncp": "PNCP", "compras": "Compras.gov.br"}[m.get("fontes") or "ambas"]
    produtos = produtos_do_monitor(m)
    modo = m.get("modo_pesquisa") or "objeto"
    aviso_itens = ("monitoramento de itens desativado ou produtos inativos (Radar › Configurações)"
                   if (m.get("produtos") or "").strip() and not produtos else "")
    pesquisa_itens = bool(produtos) and modo in ("itens", "ambos")
    teto = 45 if pesquisa_itens else 80          # com itens, a leitura dos itens ocupa 45–80 %
    for i, f in enumerate(filtros):
        ini, fim = teto * i / len(filtros), teto * (i + 1) / len(filtros)
        rotulo = f"{fonte_nome} · {f.uf or 'Brasil'}"
        prog(ini, etapa=f"Consultando {rotulo}", fonte=rotulo)
        r = obter_registros(f, dono, agora, sessao, forcar_api, progresso=prog.faixa(ini, fim, rotulo))
        if r["ocupado"]:
            return {"ocupado": True, "mensagem": r["aviso"]}
        do_cache = do_cache and r["do_cache"]
        req += r["requisicoes"]
        if r["aviso"]:
            avisos.append(r["aviso"])
        for reg in r["registros"]:
            registros[reg["numero_controle"]] = reg
        prog(fim, etapa=f"{rotulo}: {'cache local' if r['do_cache'] else 'API oficial'}",
             registros=len(registros))

    prog(teto, etapa="Aplicando filtros", registros=len(registros))
    tem_palavras = bool(A.lista_texto(m.get("palavras")))
    aceitos = ([r for r in registros.values() if aceita(r, m, agora)]
               if tem_palavras and modo in ("objeto", "ambos") else [])
    analises_ia = 0
    usar_ia = bool(m["analise_ia"]) if avaliar_ia is None else bool(avaliar_ia)
    if (m.get("operador") == "ia") and aceitos:
        prog(teto + 1, etapa="Correspondência inteligente por IA")
        aceitos, n, aviso = _correspondencia_ia(aceitos, m, executar_ia)
        analises_ia += n
        if aviso:
            avisos.append(aviso)
    itens_info = {"analisadas": 0, "itens": 0, "incompleta": False}
    if produtos:
        # produtos monitorados: as candidatas passam por TODOS os filtros, menos as palavras do objeto
        candidatas = [r for r in registros.values() if motivo_descarte(r, m, agora, ignorar_palavras=True) == ""]
        r_itens = _pesquisar_itens(m, candidatas, produtos, modo, dono, agora, sessao, prog, teto)
        if r_itens is None:
            return {"ocupado": True, "mensagem": "APIs ocupadas por outra consulta"}
        req += r_itens.requisicoes
        avisos += r_itens.avisos
        itens_info = {"analisadas": r_itens.analisadas, "itens": r_itens.itens_analisados,
                      "incompleta": r_itens.incompleta}
        if r_itens.requisicoes:
            do_cache = False
        ja = {r["numero_controle"] for r in aceitos}
        for reg in r_itens.registros:
            if reg["numero_controle"] not in ja:
                aceitos.append(reg)
                ja.add(reg["numero_controle"])
        for reg in aceitos:
            reg["_itens"] = [a for a in r_itens.achados.get(reg["numero_controle"], []) if a.get("numero_item")]
    prog(85, etapa="Comparando com execuções anteriores", compativeis=len(aceitos))
    vistos = A.vistos(m["id"])
    primeira = not vistos and not A.ja_concluiu(m["id"])
    novos, alterados, prazos = comparar(aceitos, vistos)
    if not m["avisar_alteracoes"]:
        alterados = []
    if not m["avisar_prazos"]:
        prazos = []

    # compatibilidade com o portfólio (0-100) e análise por IA
    prog(86, etapa="Avaliando compatibilidade" + (" com IA" if usar_ia and not primeira else ""))
    alvo = [r for r, _ in novos] if not primeira else aceitos
    pont = C.avaliar(alvo, usar_ia=usar_ia and not primeira, executar=executar_ia) if alvo else {}
    analises_ia += sum(1 for v in pont.values() if v.get("metodo") == "ia")
    minimo = int(m.get("pontuacao_minima") or 0)

    def pontos(reg):
        p = (pont.get(reg["numero_controle"]) or {}).get("pontuacao")
        if p is None:
            p = (vistos.get(reg["numero_controle"]) or {}).get("pontuacao")
        return p

    def passa(reg):
        p = pontos(reg)
        return minimo == 0 or (p is not None and p >= minimo)

    novos_ok = [(r, d) for r, d in novos if passa(r)]
    gerar = A.tem(m, "acoes", "gerar_resumo")
    alter = {r["numero_controle"]: d for r, d in alterados + prazos}
    A.gravar_vistos(m["id"], [{"numero_controle": r["numero_controle"], "assinatura": assinatura(r),
                               "data_encerramento": r.get("data_encerramento"), "situacao": r.get("situacao_nome"),
                               "pontuacao": (pont.get(r["numero_controle"]) or {}).get("pontuacao"),
                               "oportunidade": passa(r),
                               "resumo": resumo_oportunidade(r, pont.get(r["numero_controle"])) if gerar and passa(r)
                               else None,
                               "alteracao": alter.get(r["numero_controle"], ""),
                               "itens": RI.chave_itens(r["_itens"]) if produtos else None} for r in aceitos], agora)
    prog(95, etapa="Executando ações e notificações")

    # ocorrências
    if primeira:
        ocorrencias = [("base", r, "") for r in aceitos if passa(r)]
    else:
        ocorrencias = [("nova", r, d) for r, d in novos_ok]
        for r, d in alterados:
            ocorrencias.append(("republicacao" if republicada(r) else "alteracao", r, d))
        ocorrencias += [("prazo", r, d) for r, d in prazos]
        if produtos:
            novos_nc = {r["numero_controle"] for r, _ in novos}
            for r in aceitos:
                if r["numero_controle"] in novos_nc or not r.get("_itens"):
                    continue
                det = itens_alterados(r["_itens"], (vistos.get(r["numero_controle"]) or {}).get("itens") or "")
                if det and passa(r):
                    ocorrencias.append(("item", r, det))
        if A.tem(m, "tipos_notificacao", "encerramento"):
            dias = int(m.get("dias_encerramento") or 3)
            for r in aceitos:
                enc = _dt(r.get("data_encerramento"))
                if enc and agora <= enc <= agora + timedelta(days=dias) and passa(r):
                    ocorrencias.append(("encerramento", r, f"encerra em {_data_br(r.get('data_encerramento'))}"))
    oportunidades_exec = [r for r in aceitos if passa(r)] if primeira else [r for r, _ in novos_ok]
    if A.tem(m, "acoes", "favoritar"):
        _favoritar(oportunidades_exec)
    relatorio = None
    if A.tem(m, "acoes", "relatorio") and oportunidades_exec and not primeira:
        try:
            relatorio = gerar_relatorio(m, oportunidades_exec, pont, agora)
        except Exception as exc:  # noqa: BLE001 - o relatório é complementar: a execução continua
            avisos.append(f"relatório não gerado: {exc}"[:150])
    enviadas = notificar_ocorrencias(m, ocorrencias, pont, agora, primeira, relatorio) if notificar else 0
    partes = [f"{len(aceitos)} compatível(is) com os filtros"]
    if primeira:
        partes.append("linha de base registrada")
    else:
        partes.append(f"{len(novos_ok)} nova(s)" + (f" ({len(novos) - len(novos_ok)} abaixo da pontuação mínima)"
                                                     if len(novos) != len(novos_ok) else ""))
        partes.append(f"{len(alterados)} alterada(s)")
        partes.append(f"{len(prazos)} com prazo alterado")
    if aviso_itens:
        partes.append(aviso_itens)
    if produtos and modo != "objeto":
        partes.append(f"itens: {itens_info['analisadas']} licitação(ões) e {itens_info['itens']} item(ns) analisados"
                      + (" (pesquisa INCOMPLETA)" if itens_info["incompleta"] else ""))
    partes.append("cache local" if do_cache else f"API oficial ({req} requisições)")
    if avisos:
        partes.append("; ".join(sorted(set(avisos)))[:150])
    return {"ocupado": False, "encontrados": len(aceitos), "novos": novos_ok, "alterados": alterados,
            "prazos": prazos, "notificacoes": enviadas, "do_cache": do_cache, "requisicoes": req,
            "mensagem": " · ".join(partes), "primeira": primeira, "pontuacoes": pont,
            "fonte": fonte_nome + (" (cache)" if do_cache else ""), "descartados": len(registros) - len(aceitos),
            "analises_ia": analises_ia, "falhas": "; ".join(sorted(set(avisos)))[:500], "relatorio": relatorio}


def produtos_do_monitor(m: dict) -> list:
    """Produtos monitorados selecionados na automação (cadastro único no Radar; somente os ativos)."""
    ids = [int(x) for x in re.split(r"[,; ]+", str(m.get("produtos") or "")) if x.strip().isdigit()]
    if not ids or not RI.ligado("itens_monitorar"):
        return []
    return RI.produtos(somente_ativos=True, ids=ids)


def _pesquisar_itens(m, candidatas, produtos, modo, dono, agora, sessao, prog, teto):
    """Pesquisa por itens nas candidatas (cache de itens + API, sob a trava global). None = APIs ocupadas."""
    def faixa(d):
        p = d.get("percentual")
        prog(None if p is None else teto + (80 - teto) * max(0, min(100, p)) / 100,
             etapa=d.get("etapa") or "Analisando itens", registros=d.get("registros"),
             compativeis=d.get("compativeis"))
    if modo == "objeto":
        return RI.pesquisar(None, produtos, "objeto", candidatos=candidatas, progresso=faixa)
    if not A.adquirir_trava(TRAVA_API, dono, TTL_API_S, agora):
        return None
    try:
        return RI.pesquisar(None, produtos, modo, candidatos=candidatas, sessao=sessao, progresso=faixa)
    finally:
        A.liberar_trava(TRAVA_API, dono)


def itens_alterados(itens: list, assinatura_anterior: str) -> str:
    """Detalhe da ocorrência 'item' quando surgem itens compatíveis novos ou com quantidade/valor alterados."""
    antes = set(filter(None, (assinatura_anterior or "").split(";")))
    agora_ = set(filter(None, RI.chave_itens(itens).split(";")))
    novos = agora_ - antes
    if not novos:
        return ""
    nums = sorted({int(x.split(":")[0]) for x in novos})
    rot = ", ".join(str(n) for n in nums[:8]) + ("…" if len(nums) > 8 else "")
    return f"{len(nums)} item(ns) compatível(is) novo(s) ou alterado(s): nº {rot}"


def _correspondencia_ia(aceitos: list, m: dict, executar_ia=None) -> tuple:
    """Operador 'IA': a IA julga se o objeto corresponde às palavras-chave (semântica). Sem IA disponível,
    volta para a regra OU (avisando)."""
    termos = "\n".join(A.lista_texto(m.get("palavras")))
    try:
        notas = C.avaliar_com_termos(aceitos, termos, executar=executar_ia)
    except Exception as exc:  # noqa: BLE001
        ok = [r for r in aceitos if _inclui(_texto(r), [_norm(p) for p in A.lista_texto(m.get("palavras"))], "ou")]
        return ok, 0, f"correspondência por IA indisponível ({str(exc)[:80]}); usada a regra OU"
    ok = [r for r in aceitos if (notas.get(r["numero_controle"]) or 0) >= 50]
    return ok, len(notas), ""


def _favoritar(registros: list) -> None:
    con = RD._con()
    with con:
        for r in registros:
            con.execute("INSERT OR IGNORE INTO radar_favoritos (numero_controle) VALUES (?)", (r["numero_controle"],))


# ==========================================================================
# Textos (modelo de mensagem)
# ==========================================================================

PRIORIDADE_CURTA = {"alta": "Alta", "interessante": "Média (oportunidade interessante)",
                    "avaliar": "Necessita avaliação", "baixa": "Baixa", "nao_avaliada": "Não avaliada"}
EMOJI_CLASSE = {"alta": "🟢", "interessante": "🟡", "avaliar": "🟠", "baixa": "⚪", "nao_avaliada": "⚪"}
TITULO_TIPO = {"nova": "Nova oportunidade", "alta": "Oportunidade de alta prioridade", "alteracao": "Alteração de edital",
               "republicacao": "Republicação", "prazo": "Mudança de prazo", "encerramento": "Encerramento próximo",
               "base": "Oportunidade aberta", "item": "Novo item compatível"}


def _identificacao(reg: dict) -> str:
    num = reg.get("numero_compra") or ""
    ano = reg.get("ano") or ""
    nome = reg.get("modalidade") or "Licitação"
    return f"{nome} nº {num}/{ano}" if num else nome


def parecer_preliminar(reg: dict, pont: Optional[dict]) -> str:
    """Parecer sempre PRELIMINAR: a automação não tem custos nem margens (não inventa valores)."""
    pont = pont or {}
    p = pont.get("pontuacao")
    detalhes = pont.get("detalhes") or {}
    base = (detalhes.get("parecer") or "").strip()
    if not base:
        cod, _ = A.classificar(p)
        base = {"alta": "oportunidade compatível com o portfólio cadastrado",
                "interessante": "oportunidade interessante, com aderência parcial ao portfólio",
                "avaliar": "aderência incerta ao portfólio",
                "baixa": "baixa aderência ao portfólio",
                "nao_avaliada": "compatibilidade não avaliada (cadastre o portfólio da empresa)"}[cod]
    return (base.rstrip(".") + ". Necessário validar os custos e as exigências técnicas (análise preliminar, "
            "sem dados de custo).")


def formatar_oportunidade(reg: dict, pont: Optional[dict], m: dict, tipo: str = "nova", detalhe: str = "",
                          aprovar: bool = False) -> str:
    p = (pont or {}).get("pontuacao")
    cod, rot = A.classificar(p)
    titulo = TITULO_TIPO["alta"] if tipo == "nova" and cod == "alta" else TITULO_TIPO.get(tipo, "Oportunidade")
    linhas = [f"🔔 *AtivaLICITEI — {titulo}*", "", f"📋 {_identificacao(reg)}", "",
              f"🏛 Órgão: {reg.get('orgao') or 'não informado'}", "",
              f"📍 Município: {reg.get('municipio') or '—'}/{reg.get('uf') or '—'}", "",
              f"📦 Objeto: {(reg.get('objeto') or '').strip()[:300]}", "",
              f"💰 Valor estimado: {_moeda(reg.get('valor_estimado'))}", "",
              f"📅 Encerramento: {_data_br(reg.get('data_encerramento'))}", ""]
    if detalhe:
        linhas += [f"✏️ {detalhe[0].upper() + detalhe[1:]}", ""]
    linhas += linhas_itens(reg.get("_itens") or [])
    linhas += [f"🎯 Compatibilidade: {p}/100" if p is not None else "🎯 Compatibilidade: não avaliada", "",
               f"{EMOJI_CLASSE[cod]} Prioridade: {PRIORIDADE_CURTA[cod]}", "",
               f"🤖 Parecer preliminar: {parecer_preliminar(reg, pont)}", ""]
    link = link_edital(reg)
    if link:
        linhas += [f"🔗 Edital: {link}", ""]
    if aprovar:
        linhas += [f"📥 Para importar, responda: *importar {reg['numero_controle']} por item* (ou *por lote* / "
                   f"*global*, conforme o edital). A importação só ocorre após a confirmação.", ""]
    linhas.append(f"_Automação: {m['nome']}_")
    return "\n".join(linhas)


def linhas_itens(itens: list, limite: int = 6) -> list:
    """Itens compatíveis com os dados OFICIAIS do edital (descrição, quantidade e valores como publicados;
    valor não informado aparece como "não informado", nunca como zero)."""
    if not itens:
        return []
    out = [f"📦 Itens compatíveis ({len(itens)}):"]
    for a in itens[:limite]:
        q = a.get("quantidade")
        qtd = f"{_num(q)} {a.get('unidade') or ''}".strip() if q not in (None, "") else "qtd. não informada"
        out.append(f"  • Item {a.get('numero_item')}: {(a.get('descricao') or '').strip()[:140]} — {qtd} × "
                   f"{_moeda(a.get('valor_unitario'))} = {_moeda(a.get('valor_total'))} · produto: {a.get('produto') or ''}")
    if len(itens) > limite:
        out.append(f"  … e mais {len(itens) - limite} item(ns) (veja no Radar Licitei).")
    return out + [""]


def _num(v) -> str:
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return str(v)
    t = f"{d:,.4f}".rstrip("0").rstrip(".") if d != d.to_integral() else f"{d:,.0f}"
    return t.replace(",", "X").replace(".", ",").replace("X", ".")


def resumo_oportunidade(reg: dict, pont: Optional[dict]) -> str:
    p = (pont or {}).get("pontuacao")
    return (f"{_identificacao(reg)} · {reg.get('orgao') or ''} ({reg.get('municipio') or ''}/{reg.get('uf') or ''}) · "
            f"{(reg.get('objeto') or '')[:160]} · valor {_moeda(reg.get('valor_estimado'))} · encerra "
            f"{_data_br(reg.get('data_encerramento'))} · compatibilidade {p if p is not None else 'n/a'} "
            f"({A.classificar(p)[1]}) · {parecer_preliminar(reg, pont)}")[:900]


def linha_registro(reg: dict, pont: Optional[dict] = None, detalhe: str = "") -> str:
    """Linha compacta (usada pelo agente e nos resumos longos)."""
    p = (pont or {}).get("pontuacao")
    comp = f" · compatibilidade {p}/100" if p is not None else ""
    enc = _data_br(reg.get("data_encerramento"))
    txt = (f"{(reg.get('objeto') or '').strip()[:160]}\n   {reg.get('orgao') or ''} – {reg.get('municipio') or ''}/"
           f"{reg.get('uf') or ''} · {reg.get('modalidade') or ''}\n   Valor estimado: {_moeda(reg.get('valor_estimado'))} · "
           f"propostas até {enc}{comp}")
    if detalhe:
        txt += f"\n   {detalhe}"
    if reg.get("_itens"):
        txt += "\n" + "\n".join("   " + x.strip() for x in linhas_itens(reg["_itens"], 3) if x.strip())
    txt += f"\n   Nº controle: {reg['numero_controle']}"
    return txt


# ==========================================================================
# Relatório PDF das oportunidades
# ==========================================================================

def gerar_relatorio(m: dict, registros: list, pont: dict, agora: datetime, destino: str = None) -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    import database
    from xml.sax.saxutils import escape
    pasta = os.path.join(database.BASE_DIR, "exports", "automacoes")
    os.makedirs(pasta, exist_ok=True)
    nome = re.sub(r"[^A-Za-z0-9_-]+", "_", R.sem_acentos(m["nome"]))[:40] or "automacao"
    destino = destino or os.path.join(pasta, f"oportunidades_{nome}_{agora:%Y%m%d_%H%M%S}.pdf")
    est = getSampleStyleSheet()
    story = []
    logo = os.path.join(database.ASSETS_DIR, "logo_original.png")
    if os.path.exists(logo):
        story.append(Image(logo, width=5 * cm, height=1.4 * cm, kind="proportional"))
    story += [Paragraph(f"Oportunidades — {escape(m['nome'])}", est["Title"]),
              Paragraph(f"Gerado em {agora:%d/%m/%Y %H:%M}. Dados das fontes oficiais (PNCP / Compras.gov.br). "
                        "Pareceres preliminares: custos e exigências técnicas precisam ser validados. Nenhuma proposta "
                        "ou lance é enviado automaticamente.", est["Normal"]), Spacer(1, 10)]
    linhas = [["Licitação", "Órgão / local", "Valor estimado", "Encerramento", "Compat."]]
    for r in registros:
        p = (pont.get(r["numero_controle"]) or {}).get("pontuacao")
        linhas.append([Paragraph(escape(f"{_identificacao(r)} — {(r.get('objeto') or '')[:180]}"), est["BodyText"]),
                       Paragraph(escape(f"{r.get('orgao') or ''} — {r.get('municipio') or ''}/{r.get('uf') or ''}"),
                                 est["BodyText"]),
                       _moeda(r.get("valor_estimado")), _data_br(r.get("data_encerramento")),
                       f"{p}/100" if p is not None else "—"])
    t = Table(linhas, colWidths=[7 * cm, 4.5 * cm, 2.8 * cm, 2.5 * cm, 1.4 * cm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#102B49")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1"))]))
    story.append(t)
    try:
        import creditos
        story += [Spacer(1, 12), Paragraph(escape(creditos.COPYRIGHT), est["Italic"])]
    except Exception:  # noqa: BLE001
        pass
    SimpleDocTemplate(destino, pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm).build(story)
    return destino


# ==========================================================================
# Notificações
# ==========================================================================

ROTULO = {"nova": "🆕 Nova", "alteracao": "✏️ Alterada", "republicacao": "🔁 Republicada", "prazo": "⏰ Prazo alterado",
          "encerramento": "⌛ Encerramento próximo", "base": "•", "item": "📦 Item compatível"}
TIPO_ALERTA = {"nova": "radar_auto", "alteracao": "edital", "republicacao": "edital", "prazo": "radar_prazo",
               "encerramento": "radar_prazo", "item": "radar_auto"}


def _tipo_permitido(m: dict, tipo: str, pontuacao) -> bool:
    if tipo == "base":
        return True
    if tipo == "item":
        return A.tem(m, "tipos_notificacao", "item") and RI.ligado("itens_notificar")
    if tipo == "nova":
        alta = pontuacao is not None and pontuacao >= 80
        return A.tem(m, "tipos_notificacao", "nova") or (alta and A.tem(m, "tipos_notificacao", "alta_prioridade"))
    return A.tem(m, "tipos_notificacao", tipo)


def _chave(m: dict, tipo: str, reg: dict) -> str:
    if tipo == "base":
        return f"{m['id']}|{reg['numero_controle']}|base"
    if tipo == "encerramento":
        return f"{m['id']}|{reg['numero_controle']}|encerramento|{(reg.get('data_encerramento') or '')[:16]}"
    if tipo == "item":
        return f"{m['id']}|{reg['numero_controle']}|item|{hashlib.sha256(RI.chave_itens(reg.get('_itens') or []).encode()).hexdigest()[:20]}"
    return f"{m['id']}|{reg['numero_controle']}|{tipo}|{assinatura(reg)}"


def notificar_ocorrencias(m: dict, ocorrencias: list, pont: dict, agora: datetime, primeira: bool,
                          relatorio: str = None) -> int:
    """Registra cada ocorrência uma única vez (painel) e envia o WhatsApp: imediato (agrupado por destinatário)
    ou na fila de resumos (horários de envio). Alta prioridade é sempre imediata."""
    import dashboard_dados as DD
    novas = []
    for tipo, reg, det in ocorrencias:
        p = (pont.get(reg["numero_controle"]) or {}).get("pontuacao")
        if not _tipo_permitido(m, tipo, p):
            continue
        chave = _chave(m, tipo, reg)
        if A.notificacao_nova(chave, m["id"], reg["numero_controle"], tipo):
            novas.append((tipo, reg, det, chave))
    if not novas and not relatorio:
        return 0
    if m["notificar_painel"] and not primeira and novas:
        itens = []
        for tipo, reg, det, chave in novas:
            nivel = "atencao" if tipo in ("prazo", "alteracao", "republicacao", "encerramento") else "info"
            titulo = f"{TITULO_TIPO.get(tipo, 'Licitação')} ({m['nome']})"
            msg = f"{(reg.get('objeto') or '')[:150]} — {reg.get('orgao') or ''}/{reg.get('uf') or ''}"
            if det:
                msg += f" · {det}"
            itens.append((f"auto:{chave}", TIPO_ALERTA[tipo] if tipo in TIPO_ALERTA else "radar_auto", nivel, titulo,
                          msg, reg.get("licitacao_id"), reg["numero_controle"]))
        DD._gravar(itens, agora)
    enviados = 0
    if m["notificar_whatsapp"] and novas:
        if primeira or m.get("modo_envio") != "resumo":
            enviados = enviar_whatsapp(m, novas, pont, agora, primeira)
        else:
            imediatas = [n for n in novas if n[0] == "nova" and
                         ((pont.get(n[1]["numero_controle"]) or {}).get("pontuacao") or 0) >= 80]
            for tipo, reg, det, chave in novas:
                if (tipo, reg, det, chave) in imediatas:
                    continue
                A.enfileirar_alerta(m["id"], reg["numero_controle"], tipo, chave, det,
                                    (pont.get(reg["numero_controle"]) or {}).get("pontuacao"))
            if imediatas:
                enviados = enviar_whatsapp(m, imediatas, pont, agora, False)
    if relatorio and m["notificar_whatsapp"]:
        enviados += _enviar_documento(m, relatorio, agora)
    A.somar_alertas(m["id"], enviados)
    return enviados or (len(novas) if m["notificar_painel"] and not primeira else 0)


def _whatsapp_pronto():
    try:
        import whatsapp_dados as WD
    except ImportError:
        return None
    c = WD.configuracao()
    if not (WD.ligado("ativo") and WD.ligado("alertas_radar") and c.url and c.tem_chave):
        return None   # integração desativada ou sem credenciais: nada é enviado
    return WD


def _destinatarios(m: dict, WD) -> list:
    return WD.destinatarios_alertas([n for n in (m.get("destinatarios") or "").split(",") if n])


def enviar_whatsapp(m: dict, novas: list, pont: dict, agora: datetime, primeira: bool, titulo: str = None) -> int:
    """Uma mensagem por destinatário com as ocorrências que ELE ainda não recebeu (de nenhuma automação)."""
    WD = _whatsapp_pronto()
    if WD is None:
        return 0
    dest = _destinatarios(m, WD)
    if not dest:
        return 0
    limite = A.inteiro("max_notificacoes_execucao", 1, 50)
    aprovar = A.tem(m, "acoes", "aprovar_importacao")
    n = 0
    for d in dest:
        numero = d["numero"]
        proprias = []
        for x in novas:
            tipo, reg = x[0], x[1]
            if tipo == "item" and not primeira:
                # por contratação, item e destinatário: só os itens que ELE ainda não recebeu
                pend = [a for a in reg.get("_itens") or []
                        if not _ja_entregue(numero, reg["numero_controle"], "item", _assin_item(a))]
                if pend:
                    proprias.append((tipo, dict(reg, _itens=pend)) + tuple(x[2:]))
            elif primeira or not _ja_entregue(numero, reg["numero_controle"], tipo, _assin_entrega(tipo, reg)):
                proprias.append(x)
        if not proprias:
            continue
        texto = _montar_texto(m, proprias, pont, agora, primeira, limite, aprovar, titulo)
        chave_lote = hashlib.sha256("|".join(sorted(c for *_, c in proprias)).encode()).hexdigest()[:24]
        mid, _ = WD.enfileirar_texto(numero, texto, "radar", WD.chave_dedup("radar", m["id"], chave_lote, numero), agora)
        if mid:
            n += 1
            for tipo, reg, _det, _c in proprias:
                if tipo != "item":
                    A.entrega_nova(numero, reg["numero_controle"], tipo, _assin_entrega(tipo, reg), m["id"], agora)
                for a in reg.get("_itens") or []:      # itens já informados (inclusive numa licitação nova)
                    A.entrega_nova(numero, reg["numero_controle"], "item", _assin_item(a), m["id"], agora)
    return n


def _assin_item(a: dict) -> str:
    return f"{a.get('numero_item')}:{a.get('produto_id')}:{a.get('quantidade') or ''}:{a.get('valor_total') or ''}"


def _assin_entrega(tipo: str, reg: dict) -> str:
    if tipo in ("nova", "base"):
        return ""
    if tipo == "encerramento":
        return (reg.get("data_encerramento") or "")[:16]
    return assinatura(reg)


def _ja_entregue(numero: str, nc: str, tipo: str, assin: str) -> bool:
    tipos = ("nova", "base") if tipo in ("nova", "base") else (tipo,)
    con = A._con()
    q = ",".join("?" * len(tipos))
    return con.execute(f"SELECT 1 FROM automacao_entregas WHERE numero=? AND numero_controle=? AND tipo IN ({q}) "
                       "AND assinatura=? LIMIT 1", (numero, nc, *tipos, assin or "")).fetchone() is not None


def _montar_texto(m, novas, pont, agora, primeira, limite, aprovar, titulo=None) -> str:
    if primeira:
        cab = (f"📡 *AtivaLICITEI — {m['nome']}*\nAutomação ativada: {len(novas)} licitação(ões) aberta(s) "
               f"compatível(is) agora. Avisarei sobre novas publicações, alterações e prazos.")
        corpo = [f"• {linha_registro(reg, pont.get(reg['numero_controle']), det)}" for _t, reg, det, _c in novas[:limite]]
        rodape = "\n\nResponda *ajuda* para ver o que posso fazer."
    elif len(novas) == 1 and not titulo:
        tipo, reg, det, _c = novas[0]
        return formatar_oportunidade(reg, pont.get(reg["numero_controle"]) or _pont_salva(reg), m, tipo, det, aprovar)
    else:
        cab = titulo or f"🔔 *AtivaLICITEI — {len(novas)} ocorrência(s)* ({agora:%d/%m/%Y %H:%M})"
        corpo = [formatar_oportunidade(reg, pont.get(reg["numero_controle"]) or _pont_salva(reg), m, tipo, det, aprovar)
                 for tipo, reg, det, _c in novas[:limite]]
        rodape = ""
    if len(novas) > limite:
        corpo.append(f"… e mais {len(novas) - limite}. Veja no AtivaLICITEI › Automações.")
    return cab + "\n\n" + "\n\n────────\n\n".join(corpo) + rodape


def _pont_salva(reg: dict) -> dict:
    s = C.salva(reg["numero_controle"])
    if not s:
        return {}
    d = dict(s)
    try:
        d["detalhes"] = json.loads(s.get("detalhes") or "{}")
    except ValueError:
        d["detalhes"] = {}
    return d


def _enviar_documento(m: dict, caminho: str, agora: datetime) -> int:
    WD = _whatsapp_pronto()
    if WD is None:
        return 0
    n = 0
    for d in _destinatarios(m, WD):
        mid, _ = WD.enfileirar_documento(d["numero"], caminho, f"Relatório de oportunidades — {m['nome']}", "radar",
                                         WD.chave_dedup("relatorio", m["id"], os.path.basename(caminho), d["numero"]),
                                         agora=agora)
        n += 1 if mid else 0
    return n


def _avisar_falha(m: dict, msg: str, agora: datetime) -> None:
    if not (A.tem(m, "tipos_notificacao", "falha") and m.get("notificar_whatsapp")):
        return
    WD = _whatsapp_pronto()
    if WD is None:
        return
    hora = agora.strftime("%Y%m%d%H")
    texto = (f"⚠️ *AtivaLICITEI — Falha de monitoramento*\nAutomação: {m['nome']}\nQuando: {agora:%d/%m/%Y %H:%M}\n"
             f"Motivo: {msg[:300]}\nUma nova tentativa ocorrerá no próximo horário agendado.")
    for d in _destinatarios(m, WD):
        WD.enfileirar_texto(d["numero"], texto, "radar", WD.chave_dedup("falha", m["id"], hora, d["numero"]), agora)


def enviar_resumos(agora: datetime = None) -> int:
    """Worker: envia os alertas agrupados das automações em modo resumo, no horário de envio."""
    agora = agora or datetime.now()
    total = 0
    for m, ult in A.resumos_devidos(agora):
        pend = A.alertas_pendentes(m["id"], ult)
        novas, pont = [], {}
        for a in pend:
            reg = RD.obter_licitacao(a["numero_controle"])
            if reg:
                reg = _com_itens(reg, m)
                novas.append((a["tipo"], reg, a.get("detalhe") or "", a["chave"]))
                sal = _pont_salva(reg)
                if sal:
                    pont[reg["numero_controle"]] = sal
        enviados = 0
        if novas and m["notificar_whatsapp"]:
            titulo = f"🗓 *AtivaLICITEI — Resumo {ult:%H:%M}* · {m['nome']} · {len(novas)} ocorrência(s)"
            enviados = enviar_whatsapp(m, novas, pont, agora, False, titulo)
        A.marcar_alertas_enviados([a["id"] for a in pend], agora)
        A.somar_alertas(m["id"], enviados)
        total += enviados
    return total


def _com_itens(reg: dict, m: dict) -> dict:
    """Recompõe os itens compatíveis gravados (produtos da automação) para alertas enviados depois."""
    ids = {p["id"] for p in produtos_do_monitor(m)}
    if not ids:
        return reg
    itens = [dict(c, produto_id=c["produto_id"]) for c in RI.correspondencias(reg["numero_controle"])
             if c["produto_id"] in ids and c.get("numero_item")]
    return dict(reg, _itens=itens)


def enviar_resumos_diarios(agora: datetime = None) -> int:
    """Worker: resumo diário (oportunidades identificadas nas últimas 24 h) de cada automação que o pediu."""
    agora = agora or datetime.now()
    total = 0
    for m in A.monitores():
        if not A.resumo_diario_devido(m, agora):
            continue
        WD = _whatsapp_pronto() if m["notificar_whatsapp"] and A.tem(m, "tipos_notificacao", "resumo_diario") else None
        if WD is not None:
            desde = (agora - timedelta(days=1)).strftime(A.FMT)
            ops = [o for o in A.oportunidades(m["id"], 200) if (o.get("primeira_vez") or "") >= desde]
            linhas = [f"🗓 *AtivaLICITEI — Resumo diário* ({agora:%d/%m/%Y})", f"Automação: {m['nome']}",
                      f"Oportunidades identificadas nas últimas 24 h: {len(ops)}"]
            for o in sorted(ops, key=lambda x: -(x.get("pontuacao") or 0))[:5]:
                linhas.append(f"• {(o.get('objeto') or '')[:120]} — {o.get('municipio') or ''}/{o.get('uf') or ''} · "
                              f"{_moeda(o.get('valor_estimado'))} · compat. "
                              f"{o['pontuacao'] if o.get('pontuacao') is not None else 'n/a'}")
            linhas.append("Pareceres preliminares: valide custos e exigências no AtivaLICITEI.")
            for d in _destinatarios(m, WD):
                mid, _ = WD.enfileirar_texto(d["numero"], "\n".join(linhas), "radar",
                                             WD.chave_dedup("diario", m["id"], agora.strftime("%Y%m%d"), d["numero"]),
                                             agora)
                total += 1 if mid else 0
        A.agendar_resumo_diario(m, agora + timedelta(minutes=1))
    return total


# ==========================================================================
# Ciclo do Worker
# ==========================================================================

def ciclo(dono: str, agora: datetime = None, sessao=None, dormir=None, parar=None) -> list:
    """Executa as automações devidas (alta prioridade primeiro), uma por vez, com pausa entre elas."""
    dormir = dormir if dormir is not None else time.sleep
    resultados = []
    devidos = A.monitores_devidos(agora or datetime.now())
    for i, m in enumerate(devidos):
        if parar is not None and parar():
            break
        if i:
            dormir(A.inteiro("pausa_entre_monitores_s", 0, 600))
        r = executar_monitor(m["id"], "worker", dono, agora or datetime.now(), sessao)
        resultados.append((m["nome"], r))
    return resultados
