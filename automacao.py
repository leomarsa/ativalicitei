"""
automacao.py - Motor do Radar Automático (executado pelo Worker ou pelo botão "Executar agora"; sem tkinter).

Para cada monitor:
  1. trava do monitor (impede duas execuções simultâneas, inclusive entre a interface e o Worker);
  2. consulta por estado (UF) com propostas abertas, REUTILIZANDO o cache do Radar (mesma chave de filtros) e,
     se ele estiver vencido, consultando as APIs oficiais com a trava global "radar_api" (uma consulta por vez,
     pausa mínima entre requisições do radar_api e sem repetir 400/422);
  3. filtros locais: palavras de inclusão (qualquer uma), exclusão, municípios, modalidades, faixa de valor;
  4. comparação com as licitações já vistas pelo monitor: novas, alterações no edital (assinatura: objeto,
     valor, situação, datas e data de atualização da fonte) e mudanças de prazo de propostas;
  5. compatibilidade com o portfólio (0-100; IA opcional) e pontuação mínima;
  6. notificações sem duplicidade (chave única por ocorrência): alertas do Dashboard e WhatsApp para os
     números autorizados;
  7. registra a execução e calcula a próxima (agenda persistente no banco).

A primeira execução de um monitor apenas registra o que já está aberto (linha de base) e envia um resumo:
evita dezenas de alertas de licitações antigas.
Nunca envia propostas ou lances e não altera licitações cadastradas.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from decimal import Decimal
from typing import Optional

import automacao_dados as A
import compatibilidade as C
import radar_api as R
import radar_dados as RD

TRAVA_API = "radar_api"
TRAVA_MONITOR = "monitor:{}"
TTL_MONITOR_S = 45 * 60
TTL_API_S = 20 * 60
SITUACOES_ALERTA = ("Suspensa", "Revogada", "Anulada")


# ==========================================================================
# Filtros e comparação
# ==========================================================================

def filtros_do_monitor(m: dict) -> list:
    """Uma consulta por estado (o PNCP não filtra por palavra: o filtro é local). Sem estados = Brasil inteiro."""
    ufs = [u for u in (m.get("ufs") or "").split(",") if u] or [""]
    return [R.Filtros(uf=u, situacao="abertas", fonte=m.get("fontes") or "ambas") for u in ufs]


def _norm(t: str) -> str:
    return " ".join(R.sem_acentos(t or "").split())


def aceita(reg: dict, m: dict) -> bool:
    alvo = _norm(" ".join((reg.get("objeto") or "", reg.get("informacao_complementar") or "")))
    incluir = [_norm(p) for p in A.lista_texto(m.get("palavras"))]
    if incluir and not any(all(w in alvo for w in p.split()) for p in incluir):
        return False
    for p in A.lista_texto(m.get("excluir")):
        if all(w in alvo for w in _norm(p).split()):
            return False
    mun = json.loads(m.get("municipios") or "[]")
    if mun and str(reg.get("codigo_ibge") or "") not in {str(x["codigo"]) for x in mun}:
        return False
    mods = {int(x) for x in (m.get("modalidades") or "").split(",") if x}
    if mods and (reg.get("modalidade_id") is None or int(reg["modalidade_id"]) not in mods):
        return False
    if m.get("valor_min") or m.get("valor_max"):
        if not reg.get("valor_estimado"):
            return False   # sem valor estimado não dá para afirmar que está na faixa
        v = Decimal(str(reg["valor_estimado"]))
        if m.get("valor_min") and v < Decimal(m["valor_min"]):
            return False
        if m.get("valor_max") and v > Decimal(m["valor_max"]):
            return False
    return True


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
        return f"{t[8:10]}/{t[5:7]}/{t[:4]}" + (f" {t[11:16]}" if len(t) >= 16 else "")
    return t or "—"


def _moeda(v) -> str:
    if v in (None, ""):
        return "valor não informado"
    s = f"{Decimal(str(v)):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


# ==========================================================================
# Consulta (cache + APIs)
# ==========================================================================

def obter_registros(filtros: R.Filtros, dono: str, agora: datetime, sessao=None, forcar=False) -> dict:
    """{"registros", "do_cache", "requisicoes", "incompleta", "aviso", "ocupado"}"""
    cc = RD.config_cache()
    if cc.ativo and not forcar:
        c = RD.consulta_cache(filtros, cc.minutos, agora=agora)
        if c is not None:
            return {"registros": c["registros"], "do_cache": True, "requisicoes": 0, "incompleta": False,
                    "aviso": "", "ocupado": False}
    if not A.adquirir_trava(TRAVA_API, dono, TTL_API_S, agora):
        # outra consulta às APIs está em andamento (interface ou outro monitor): usa cache vencido, se houver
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
        res = R.buscar(filtros, cli, cfg)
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
# Execução
# ==========================================================================

def executar_monitor(mid: int, origem: str = "worker", dono: str = None, agora: datetime = None, sessao=None,
                     forcar_api=False, avaliar_ia=None, notificar=True) -> dict:
    """Executa um monitor. Retorna o resumo (também gravado em automacao_execucoes)."""
    agora = agora or datetime.now()
    dono = dono or A.dono_processo(origem)
    m = A.monitor(mid)
    if m is None:
        return {"status": "falha", "mensagem": "Monitor não encontrado."}
    trava = TRAVA_MONITOR.format(mid)
    if not A.adquirir_trava(trava, dono, TTL_MONITOR_S, agora):
        A.registrar_ignorada(m, origem, "Já em execução por outro processo.", agora)
        return {"status": "ignorada", "mensagem": "O monitor já está em execução."}
    t0 = time.monotonic()
    eid = A.iniciar_execucao(m, origem, dono, agora)
    try:
        resumo = _executar(m, dono, agora, sessao, forcar_api, avaliar_ia, notificar)
    except Exception as exc:  # noqa: BLE001 - registra a falha e reagenda (recuperação automática)
        msg = f"{type(exc).__name__}: {exc}"[:300]
        A.concluir_execucao(eid, "falha", datetime.now(), duracao_ms=int((time.monotonic() - t0) * 1000), mensagem=msg)
        A.finalizar_monitor(mid, agora, f"Falha: {msg}")
        A.liberar_trava(trava, dono)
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
                        mensagem=resumo["mensagem"])
    A.finalizar_monitor(mid, agora, resumo["mensagem"])
    A.liberar_trava(trava, dono)
    return dict(resumo, status=status, execucao=eid)


def _executar(m: dict, dono: str, agora: datetime, sessao, forcar_api, avaliar_ia, notificar) -> dict:
    registros, do_cache, req, avisos = {}, True, 0, []
    for f in filtros_do_monitor(m):
        r = obter_registros(f, dono, agora, sessao, forcar_api)
        if r["ocupado"]:
            return {"ocupado": True, "mensagem": r["aviso"]}
        do_cache = do_cache and r["do_cache"]
        req += r["requisicoes"]
        if r["aviso"]:
            avisos.append(r["aviso"])
        for reg in r["registros"]:
            registros[reg["numero_controle"]] = reg
    aceitos = [r for r in registros.values() if aceita(r, m)]
    vistos = A.vistos(m["id"])
    primeira = not vistos and not A.ja_concluiu(m["id"])
    novos, alterados, prazos = comparar(aceitos, vistos)
    if not m["avisar_alteracoes"]:
        alterados = []
    if not m["avisar_prazos"]:
        prazos = []

    # compatibilidade com o portfólio
    usar_ia = bool(m["analise_ia"]) if avaliar_ia is None else bool(avaliar_ia)
    alvo = [r for r, _ in novos] if not primeira else aceitos
    pont = C.avaliar(alvo, usar_ia=usar_ia and not primeira) if alvo else {}
    minimo = int(m.get("pontuacao_minima") or 0)

    def passa(reg):
        p = (pont.get(reg["numero_controle"]) or {}).get("pontuacao")
        if p is None:
            v = vistos.get(reg["numero_controle"]) or {}
            p = v.get("pontuacao")
        return minimo == 0 or (p is not None and p >= minimo)

    novos_ok = [(r, d) for r, d in novos if passa(r)]
    A.gravar_vistos(m["id"], [{"numero_controle": r["numero_controle"], "assinatura": assinatura(r),
                               "data_encerramento": r.get("data_encerramento"), "situacao": r.get("situacao_nome"),
                               "pontuacao": (pont.get(r["numero_controle"]) or {}).get("pontuacao")} for r in aceitos],
                    agora)

    ocorrencias = []
    if primeira:
        ocorrencias = [("base", r, "") for r in aceitos if passa(r)]
    else:
        ocorrencias = [("nova", r, d) for r, d in novos_ok] + [("alterada", r, d) for r, d in alterados] + \
                      [("prazo", r, d) for r, d in prazos]
    enviadas = notificar_ocorrencias(m, ocorrencias, pont, agora, primeira) if notificar else 0
    partes = [f"{len(aceitos)} compatível(is) com os filtros"]
    if primeira:
        partes.append("linha de base registrada")
    else:
        partes.append(f"{len(novos_ok)} nova(s)" + (f" ({len(novos) - len(novos_ok)} abaixo da pontuação mínima)"
                                                     if len(novos) != len(novos_ok) else ""))
        partes.append(f"{len(alterados)} alterada(s)")
        partes.append(f"{len(prazos)} com prazo alterado")
    partes.append("cache local" if do_cache else f"API oficial ({req} requisições)")
    if avisos:
        partes.append("; ".join(sorted(set(avisos)))[:150])
    return {"ocupado": False, "encontrados": len(aceitos), "novos": novos_ok, "alterados": alterados,
            "prazos": prazos, "notificacoes": enviadas, "do_cache": do_cache, "requisicoes": req,
            "mensagem": " · ".join(partes), "primeira": primeira, "pontuacoes": pont}


# ==========================================================================
# Notificações
# ==========================================================================

ROTULO = {"nova": "🆕 Nova", "alterada": "✏️ Alterada", "prazo": "⏰ Prazo alterado", "base": "•"}


def linha_registro(reg: dict, pont: Optional[dict] = None, detalhe: str = "") -> str:
    p = (pont or {}).get("pontuacao")
    comp = f" · compatibilidade {p}/100" if p is not None else ""
    enc = _data_br(reg.get("data_encerramento"))
    txt = (f"{(reg.get('objeto') or '').strip()[:160]}\n   {reg.get('orgao') or ''} – {reg.get('municipio') or ''}/"
           f"{reg.get('uf') or ''} · {reg.get('modalidade') or ''}\n   Valor estimado: {_moeda(reg.get('valor_estimado'))} · "
           f"propostas até {enc}{comp}")
    if detalhe:
        txt += f"\n   {detalhe}"
    txt += f"\n   Nº controle: {reg['numero_controle']}"
    return txt


def notificar_ocorrencias(m: dict, ocorrencias: list, pont: dict, agora: datetime, primeira: bool) -> int:
    """Registra cada ocorrência uma única vez (painel) e agrupa o WhatsApp em uma mensagem por destinatário."""
    import dashboard_dados as DD
    novas = []
    for tipo, reg, det in ocorrencias:
        chave = f"{m['id']}|{reg['numero_controle']}|{tipo}|{assinatura(reg) if tipo != 'base' else ''}"
        if tipo == "base":
            chave = f"{m['id']}|{reg['numero_controle']}|base"
        if A.notificacao_nova(chave, m["id"], reg["numero_controle"], tipo):
            novas.append((tipo, reg, det, chave))
    if not novas:
        return 0
    if m["notificar_painel"] and not primeira:
        itens = []
        for tipo, reg, det, chave in novas:
            nivel = "atencao" if tipo in ("prazo", "alterada") else "info"
            tipo_alerta = {"nova": "radar_auto", "alterada": "edital", "prazo": "radar_prazo"}[tipo]
            titulo = {"nova": f"Nova licitação ({m['nome']})", "alterada": f"Licitação alterada ({m['nome']})",
                      "prazo": f"Prazo alterado ({m['nome']})"}[tipo]
            msg = f"{(reg.get('objeto') or '')[:150]} — {reg.get('orgao') or ''}/{reg.get('uf') or ''}"
            if det:
                msg += f" · {det}"
            itens.append((f"auto:{chave}", tipo_alerta, nivel, titulo, msg, reg.get("licitacao_id"),
                          reg["numero_controle"]))
        DD._gravar(itens, agora)
    enviados = 0
    if m["notificar_whatsapp"]:
        enviados = _whatsapp(m, novas, pont, agora, primeira)
    return enviados or (len(novas) if m["notificar_painel"] and not primeira else 0)


def _whatsapp(m: dict, novas: list, pont: dict, agora: datetime, primeira: bool) -> int:
    try:
        import whatsapp_dados as WD
    except ImportError:
        return 0
    if not (WD.ligado("ativo") and WD.ligado("alertas_radar")):
        return 0
    dest = WD.destinatarios_alertas([n for n in (m.get("destinatarios") or "").split(",") if n])
    if not dest:
        return 0
    limite = A.inteiro("max_notificacoes_execucao", 1, 50)
    if primeira:
        cab = (f"📡 *Radar Automático – {m['nome']}*\nMonitor ativado: {len(novas)} licitação(ões) aberta(s) "
               f"compatível(is) agora. Avisarei sobre novas publicações, alterações e prazos.")
    else:
        cab = f"📡 *Radar Automático – {m['nome']}*\n{len(novas)} ocorrência(s) em {agora:%d/%m/%Y %H:%M}:"
    corpo = []
    for tipo, reg, det, _ in novas[:limite]:
        corpo.append(f"{ROTULO[tipo]} {linha_registro(reg, pont.get(reg['numero_controle']), det)}")
    if len(novas) > limite:
        corpo.append(f"… e mais {len(novas) - limite}. Veja no AtivaLICITEI › Radar Licitei.")
    texto = cab + "\n\n" + "\n\n".join(corpo) + ("\n\nResponda *ajuda* para ver o que posso fazer." if primeira else "")
    chave_lote = hashlib.sha256("|".join(sorted(c for *_, c in novas)).encode()).hexdigest()[:24]
    n = 0
    for d in dest:
        mid, _ = WD.enfileirar_texto(d["numero"], texto, "radar", WD.chave_dedup("radar", m["id"], chave_lote, d["numero"]),
                                     agora)
        if mid:
            n += 1
    return n


# ==========================================================================
# Ciclo do Worker
# ==========================================================================

def ciclo(dono: str, agora: datetime = None, sessao=None, dormir=None, parar=None) -> list:
    """Executa os monitores devidos, um por vez, com pausa entre eles (limites das APIs)."""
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
