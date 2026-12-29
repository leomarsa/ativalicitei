"""
Radar Licitei — persistência local (SQLite) e cópia de uma contratação oficial para o cadastro de licitações.

Tudo aqui roda na thread da interface (database.conexao()). As consultas às APIs ficam em radar_api.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import database
import radar_api as R
from calculos import de_db

CONFIG_PADRAO = {
    "horizonte_dias": "90", "periodo_pncp_dias": "30", "periodo_compras_dias": "180", "tamanho_pncp": "50",
    "tamanho_compras": "100", "timeout": "30", "limite_paginas": "1000", "limite_download_mb": "200",
    "intervalo_ms": "300", "pasta_documentos": "", "portfolio": "", "ultimos_filtros": "",
    # cache inteligente das buscas (persistente no SQLite)
    "cache_ativo": "1", "cache_minutos": "30", "cache_auto_atualizar": "1", "cache_usar_anterior": "1",
    # atualização incremental: até N horas depois de uma consulta completa, as APIs só devolvem o que foi
    # publicado desde ela (0 = sempre consulta completa)
    "cache_incremental_horas": "24",
}
INCREMENTAL_HORAS = (0, 6, 12, 24, 48)   # opções oferecidas na configuração
VALIDADES_CACHE = (5, 15, 30, 60, 120)   # minutos oferecidos na configuração
LIMITE_LOGS = 5000
#: o Dashboard sincroniza o Radar em segundo plano (compatibilidade: True enquanto a sincronização roda)
EM_ANDAMENTO = {"painel": False}
_SINCRONIZACAO_PAINEL = {"tarefa": None}


def registrar_sincronizacao_painel(tarefa) -> None:
    """O Dashboard começou a sincronizar o Radar com esta tarefa (radar.Tarefa)."""
    _SINCRONIZACAO_PAINEL["tarefa"] = tarefa
    EM_ANDAMENTO["painel"] = True


def fim_sincronizacao_painel() -> None:
    _SINCRONIZACAO_PAINEL["tarefa"] = None
    EM_ANDAMENTO["painel"] = False


def sincronizacao_painel_ativa() -> bool:
    t = _SINCRONIZACAO_PAINEL["tarefa"]
    ativa = bool(t is not None and getattr(t, "ativa", False) and not t.cancelar.is_set())
    if not ativa and EM_ANDAMENTO["painel"]:
        fim_sincronizacao_painel()     # tarefa terminou/cancelou sem avisar: o indicador não fica preso
    return ativa


def interromper_sincronizacao_painel() -> bool:
    """A busca feita pelo usuário no Radar tem prioridade: cancela a sincronização automática do Dashboard
    (que repetiria a mesma consulta) em vez de bloquear o usuário. Retorna True se havia uma em andamento."""
    t = _SINCRONIZACAO_PAINEL["tarefa"]
    havia = sincronizacao_painel_ativa()
    if havia:
        t.cancelar.set()
        t.ativa = False
    fim_sincronizacao_painel()
    return havia

REGRAS = (("item", "Por item"), ("lote", "Por lote / grupo"), ("global", "Por valor global"),
          ("", "Não identificada"))
NOME_REGRA = dict(REGRAS)


_local = threading.local()


def _con():
    """Conexão válida na thread atual: a busca grava o resultado em segundo plano (a interface não trava) e o
    sqlite3 não permite usar a conexão da interface em outra thread."""
    if threading.current_thread() is threading.main_thread():
        return database.conexao()
    con = getattr(_local, "con", None)
    if con is None or getattr(_local, "caminho", None) != database.caminho_banco():
        con = database.conectar(database.caminho_banco())   # mesmas opções (WAL, busy_timeout) da interface
        _local.con, _local.caminho = con, database.caminho_banco()
    return con


# ==========================================================================
# Configurações do radar
# ==========================================================================

def obter(chave: str) -> str:
    r = _con().execute("SELECT valor FROM radar_configuracoes WHERE chave = ?", (chave,)).fetchone()
    if r is None or r["valor"] is None:
        return CONFIG_PADRAO.get(chave, "")
    return r["valor"]


def salvar(chave: str, valor) -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO radar_configuracoes (chave, valor) VALUES (?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (chave, "" if valor is None else str(valor)))


def configuracao() -> R.Configuracao:
    c = R.Configuracao()
    for campo in c.__dataclass_fields__:
        try:
            v = int(obter(campo))
            if v > 0 or campo == "intervalo_ms":
                setattr(c, campo, v)
        except (TypeError, ValueError):
            pass
    c.periodo_compras_dias = min(c.periodo_compras_dias, 365)
    c.tamanho_compras = max(10, min(c.tamanho_compras, 500))
    c.tamanho_pncp = max(10, min(c.tamanho_pncp, 50))
    return c


def pasta_documentos() -> str:
    return obter("pasta_documentos").strip() or os.path.join(database.BASE_DIR, "documentos_radar")


# ==========================================================================
# IBGE (cache local)
# ==========================================================================

def estados() -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM ibge_estados ORDER BY nome")]


def salvar_estados(lista) -> None:
    con = _con()
    with con:
        for e in lista:
            con.execute("INSERT INTO ibge_estados (codigo, sigla, nome, regiao) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(codigo) DO UPDATE SET sigla=excluded.sigla, nome=excluded.nome, "
                        "regiao=excluded.regiao, atualizado_em=datetime('now','localtime')",
                        (e["codigo"], e["sigla"], e["nome"], e.get("regiao", "")))


def municipios(uf: str) -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM ibge_municipios WHERE uf = ? ORDER BY nome", (uf.upper(),))]


def salvar_municipios(uf: str, lista) -> None:
    con = _con()
    with con:
        for m in lista:
            con.execute("INSERT INTO ibge_municipios (codigo, nome, uf) VALUES (?, ?, ?) "
                        "ON CONFLICT(codigo) DO UPDATE SET nome=excluded.nome, uf=excluded.uf, "
                        "atualizado_em=datetime('now','localtime')", (m["codigo"], m["nome"], uf.upper()))


# ==========================================================================
# Contratações encontradas (cache local, deduplicado pelo número de controle PNCP)
# ==========================================================================

CAMPOS = ("numero_controle", "id_compras", "fonte", "cnpj", "ano", "sequencial", "numero_compra", "processo", "orgao",
          "unidade", "municipio", "uf", "codigo_ibge", "modalidade_id", "modalidade", "modo_disputa", "amparo_legal",
          "instrumento", "srp", "objeto", "informacao_complementar", "valor_estimado", "data_publicacao",
          "data_abertura", "data_encerramento", "situacao_id", "situacao_nome", "link_origem", "dados_originais")


LOTE_GRAVACAO = 400   # abaixo do limite de 999 parâmetros do SQLite antigo no IN (...)


def salvar_resultados(registros) -> None:
    """Insere ou atualiza (mesmo numeroControlePNCP = mesmo registro). Preserva favoritos, análise e vínculos;
    um idCompra já conhecido nunca é apagado por uma consulta só ao PNCP."""
    con = _con()
    registros = list(registros)
    sets = ", ".join(f"{k}=?" for k in CAMPOS[1:])
    # Lotes curtos: cada transação libera o banco logo em seguida. Uma busca nacional traz dezenas de milhares de
    # licitações; numa transação única a interface (e o Worker) ficavam esperando o fim da gravação inteira.
    for i in range(0, len(registros), LOTE_GRAVACAO):
        lote = registros[i:i + LOTE_GRAVACAO]
        with con:
            ncs = [r["numero_controle"] for r in lote]
            atuais = {row["numero_controle"]: row for row in con.execute(
                f"SELECT numero_controle, id_compras, fonte FROM radar_licitacoes "
                f"WHERE numero_controle IN ({', '.join('?' * len(ncs))})", ncs)}
            for r in lote:
                d = {k: r.get(k) for k in CAMPOS}
                atual = atuais.get(d["numero_controle"])
                if atual:
                    if not d["id_compras"] and atual["id_compras"]:
                        d["id_compras"] = atual["id_compras"]
                        if d["fonte"] == "PNCP":
                            d["fonte"] = "PNCP + Compras.gov.br"
                    con.execute(f"UPDATE radar_licitacoes SET {sets}, atualizado_em=datetime('now','localtime') "
                                "WHERE numero_controle = ?", [d[k] for k in CAMPOS[1:]] + [d["numero_controle"]])
                else:
                    con.execute(f"INSERT INTO radar_licitacoes ({', '.join(CAMPOS)}) "
                                f"VALUES ({', '.join('?' * len(CAMPOS))})", [d[k] for k in CAMPOS])
                    atuais[d["numero_controle"]] = d   # repetido no mesmo lote vira atualização


def obter_licitacao(nc: str) -> Optional[dict]:
    r = _con().execute("SELECT * FROM radar_licitacoes WHERE numero_controle = ?", (nc,)).fetchone()
    return dict(r) if r else None


def licitacoes_por_controle(lista) -> list:
    if not lista:
        return []
    con = _con()
    saida = []
    for i in range(0, len(lista), 500):
        parte = lista[i:i + 500]
        saida += [dict(r) for r in con.execute(
            f"SELECT * FROM radar_licitacoes WHERE numero_controle IN ({', '.join('?' * len(parte))})", parte)]
    ordem = {nc: n for n, nc in enumerate(lista)}
    saida.sort(key=lambda r: ordem.get(r["numero_controle"], 0))
    return saida


def registrar_consulta(filtros: R.Filtros, res: R.ResultadoBusca, iniciada_em: str = None,
                       duracao_ms: int = None, lembrar: bool = True) -> int:
    """lembrar=False (Radar Automático): grava a consulta no cache sem trocar os filtros exibidos na tela."""
    status = "cancelada" if res.cancelada else ("incompleta" if res.incompleta else "concluida")
    con = _con()
    with con:
        cid = con.execute(
            "INSERT INTO radar_consultas (parametros, chave, iniciada_em, concluida_em, status, total, requisicoes, "
            "avisos, resultado, duracao_ms) VALUES (?, ?, COALESCE(?, datetime('now','localtime')), "
            "datetime('now','localtime'), ?, ?, ?, ?, ?, ?)",
            (json.dumps(filtros.como_dict(), ensure_ascii=False), chave_filtros(filtros), iniciada_em, status,
             len(res.registros), res.requisicoes, "\n".join(res.avisos),
             json.dumps([r["numero_controle"] for r in res.registros]), duracao_ms)).lastrowid
    if lembrar:
        salvar("ultimos_filtros", json.dumps(filtros.como_dict(), ensure_ascii=False))
    return cid


def ultima_consulta() -> Optional[dict]:
    """Consulta exibida por último: a mais recente, ou a reaberta do cache se nenhuma nova foi feita depois."""
    con = _con()
    maior = con.execute("SELECT MAX(id) FROM radar_consultas").fetchone()[0]
    r = None
    usada, marca = obter("ultima_consulta_id"), obter("ultima_consulta_marca")
    if usada.isdigit() and marca == str(maior):
        r = con.execute("SELECT * FROM radar_consultas WHERE id = ? AND status != 'erro'", (int(usada),)).fetchone()
    if r is None:
        r = _con().execute("SELECT * FROM radar_consultas WHERE status != 'erro' ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return None
    d = dict(r)
    try:
        d["controles"] = json.loads(d["resultado"] or "[]")
        d["filtros"] = R.Filtros.de_dict(json.loads(d["parametros"] or "{}"))
    except (ValueError, TypeError):
        return None
    return d


# ==========================================================================
# Cache inteligente das buscas
# ==========================================================================

@dataclass
class ConfigCache:
    ativo: bool = True
    minutos: int = 30
    auto_atualizar: bool = True      # cache vencido: consulta as APIs automaticamente
    usar_anterior: bool = True       # API indisponível: mostra o último resultado completo guardado
    incremental_horas: int = 24      # janela da atualização incremental (0 = desligada)


def config_cache() -> ConfigCache:
    try:
        minutos = int(obter("cache_minutos"))
    except (TypeError, ValueError):
        minutos = 30
    if minutos not in VALIDADES_CACHE:
        minutos = min(VALIDADES_CACHE, key=lambda v: abs(v - minutos))
    try:
        horas = max(0, min(72, int(obter("cache_incremental_horas"))))
    except (TypeError, ValueError):
        horas = 24
    return ConfigCache(obter("cache_ativo") != "0", minutos, obter("cache_auto_atualizar") != "0",
                       obter("cache_usar_anterior") != "0", horas)


def chave_filtros(filtros: R.Filtros) -> str:
    """Identificação normalizada da busca: estado, código IBGE, palavras-chave (sem acento, sem ordem, sem
    repetição), modalidade, situação, fonte, período de publicação e faixa de valores. O nome do município é só
    exibição (o código IBGE identifica a cidade)."""
    d = filtros.como_dict()
    d.pop("municipio", None)
    d["uf"] = (d.get("uf") or "").upper()
    d["codigo_ibge"] = str(d.get("codigo_ibge") or "")
    d["palavra"] = " ".join(sorted(set(R.sem_acentos(d.get("palavra") or "").split())))
    d["modalidade"] = int(d["modalidade"]) if d.get("modalidade") not in (None, "") else None
    for k in ("valor_min", "valor_max"):
        if d.get(k) not in (None, ""):
            d[k] = format(Decimal(d[k]).normalize(), "f")
    return json.dumps(d, sort_keys=True, ensure_ascii=False)


def _preencher_chaves() -> None:
    """Consultas gravadas antes da versão 10 recebem a chave normalizada (uma vez)."""
    con = _con()
    linhas = con.execute("SELECT id, parametros FROM radar_consultas WHERE chave IS NULL").fetchall()
    if not linhas:
        return
    with con:
        for r in linhas:
            try:
                ch = chave_filtros(R.Filtros.de_dict(json.loads(r["parametros"] or "{}")))
            except (ValueError, TypeError, ArithmeticError):
                ch = ""
            con.execute("UPDATE radar_consultas SET chave = ? WHERE id = ?", (ch, r["id"]))


def reavaliar(registros, filtros: R.Filtros, agora: datetime = None) -> list:
    """Reaplica os filtros sobre os registros guardados: prazos vencidos deixam de aparecer como abertos."""
    agora = agora or datetime.now()
    return [r for r in registros if R._filtro_local(r, filtros, agora)]


def resultados_locais_parciais(filtros, agora=None):
    """Registros já conhecidos, sem afirmar cobertura completa ou atualizar sua data."""
    agora = agora or datetime.now()
    linhas = _con().execute("SELECT * FROM radar_licitacoes WHERE atualizado_em >= ?", ((agora - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S"),))
    regs = [dict(r) for r in linhas]
    fonte = {"pncp": "PNCP", "compras": "Compras.gov.br"}.get(filtros.fonte)
    if fonte:
        regs = [r for r in regs if fonte in (r.get("fonte") or "")]
    return reavaliar(regs, filtros, agora)


def consulta_cache(filtros: R.Filtros, minutos: int = None, permitir_vencido=False, agora: datetime = None):
    """Consulta COMPLETA mais recente com os mesmos filtros (inclusive sem resultados). Incompletas e canceladas
    nunca servem de cache. Devolve None ou dict com registros reavaliados, `vencido` e `valido_ate`."""
    agora = agora or datetime.now()
    minutos = config_cache().minutos if minutos is None else minutos
    _preencher_chaves()
    for row in _con().execute("SELECT * FROM radar_consultas WHERE chave = ? AND status = 'concluida' "
                              "ORDER BY id DESC LIMIT 20", (chave_filtros(filtros),)):
        d = dict(row)
        try:
            fim = datetime.strptime(d["concluida_em"], "%Y-%m-%d %H:%M:%S")
            controles = json.loads(d["resultado"] or "[]")
        except (ValueError, TypeError):
            continue
        idade = (agora - fim).total_seconds()
        vencido = idade > minutos * 60 or idade < -300
        if vencido and not permitir_vencido:
            return None   # a mais recente venceu: as anteriores também
        guardados = licitacoes_por_controle(controles)
        if len(guardados) != len(controles):
            continue      # parte dos registros foi limpa: não é um cache completo
        d.update(controles=controles, filtros=filtros, vencido=vencido,
                 valido_ate=fim + timedelta(minutes=minutos), registros=reavaliar(guardados, filtros, agora))
        return d
    return None


def _palavras(texto) -> set:
    return set(R.sem_acentos(texto or "").split())


def cobre(base: R.Filtros, f: R.Filtros) -> bool:
    """True quando o resultado COMPLETO da consulta `base` contém tudo o que a consulta `f` traria das APIs, de
    modo que basta filtrar localmente o que já está guardado. Precisam ser iguais: fonte, situação e período de
    publicação (o que as APIs consultam). Podem ser mais amplos na base: estado, cidade, modalidade, palavra-chave
    (vazia; ou contida, quando só o PNCP é consultado, porque ele não filtra palavra) e faixa de valores."""
    if base.fonte != f.fonte or base.situacao != f.situacao:
        return False
    if (base.publicacao_inicio, base.publicacao_fim) != (f.publicacao_inicio, f.publicacao_fim):
        return False
    if base.uf and base.uf.upper() != (f.uf or "").upper():
        return False
    if base.codigo_ibge and str(base.codigo_ibge) != str(f.codigo_ibge or ""):
        return False
    if base.modalidade not in (None, "") and (f.modalidade in (None, "") or int(base.modalidade) != int(f.modalidade)):
        return False
    pb, pf = _palavras(base.palavra), _palavras(f.palavra)
    if pb and pb != pf and not (base.fonte == "pncp" and pb <= pf):
        return False
    if base.valor_min is not None and (f.valor_min is None or f.valor_min < base.valor_min):
        return False
    if base.valor_max is not None and (f.valor_max is None or f.valor_max > base.valor_max):
        return False
    return True


def consulta_derivada(filtros: R.Filtros, minutos: int = None, agora: datetime = None):
    """Sem cache exato: procura uma consulta completa e válida MAIS AMPLA (ex.: mesma busca sem palavra-chave, ou
    o Brasil inteiro) e filtra localmente o que ela guardou, sem baixar tudo de novo. A filtragem vira uma
    consulta própria (mesma data da base, para vencer junto com ela) e é devolvida como cache normal."""
    agora = agora or datetime.now()
    minutos = config_cache().minutos if minutos is None else minutos
    limite = (agora - timedelta(minutes=minutos)).strftime("%Y-%m-%d %H:%M:%S")
    chave = chave_filtros(filtros)
    for row in _con().execute("SELECT * FROM radar_consultas WHERE status = 'concluida' AND concluida_em >= ? "
                              "AND chave != ? ORDER BY id DESC LIMIT 200", (limite, chave)):
        d = dict(row)
        try:
            base = R.Filtros.de_dict(json.loads(d["parametros"] or "{}"))
        except (ValueError, TypeError, ArithmeticError):
            continue
        if not cobre(base, filtros):
            continue
        try:
            controles = json.loads(d["resultado"] or "[]")
        except (ValueError, TypeError):
            continue
        guardados = licitacoes_por_controle(controles)
        if len(guardados) != len(controles):
            continue      # parte dos registros foi limpa: a base não está completa
        registros = reavaliar(guardados, filtros, agora)
        con = _con()
        with con:
            con.execute(
                "INSERT INTO radar_consultas (parametros, chave, iniciada_em, concluida_em, status, total, "
                "requisicoes, avisos, resultado, duracao_ms) VALUES (?, ?, ?, ?, 'concluida', ?, 0, ?, ?, 0)",
                (json.dumps(filtros.como_dict(), ensure_ascii=False), chave, d["iniciada_em"], d["concluida_em"],
                 len(registros), f"Filtrada localmente da consulta #{d['id']}, sem consultar as APIs.",
                 json.dumps([r["numero_controle"] for r in registros])))
        salvar("ultimos_filtros", json.dumps(filtros.como_dict(), ensure_ascii=False))
        c = consulta_cache(filtros, minutos, agora=agora)
        if c is not None:
            c["derivada_de"] = d
        return c
    return None


def base_incremental(filtros: R.Filtros, horas: int = None, agora: datetime = None):
    """Consulta completa com os mesmos filtros feita há no máximo `horas` (configuração): a próxima atualização
    pede às APIs só o que foi publicado desde ela. None = fazer a consulta completa."""
    horas = config_cache().incremental_horas if horas is None else horas
    if horas <= 0:
        return None
    return consulta_cache(filtros, horas * 60, agora=agora)


AVISO_INCREMENTAL = "Atualização incremental: só o publicado"


def desde_incremental(base: dict):
    """Data inicial da atualização incremental: o dia anterior ao da consulta base (margem para publicações
    que chegam às APIs com atraso)."""
    fim = datetime.strptime(base["concluida_em"], "%Y-%m-%d %H:%M:%S")
    return (fim - timedelta(days=1)).date()


def juntar_incremental(base: dict, res: R.ResultadoBusca, filtros: R.Filtros, agora: datetime = None):
    """Resultado da consulta completa anterior (reavaliado: prazos vencidos saem) + o que as APIs trouxeram agora
    (versão nova prevalece). Devolve um ResultadoBusca com a lista completa, pronto para registrar_consulta."""
    from dataclasses import replace as _replace
    novos = {r["numero_controle"]: r for r in res.registros}
    antigos = [r for r in reavaliar(licitacoes_por_controle(base["controles"]), filtros, agora)
               if r["numero_controle"] not in novos]
    juntos = antigos + list(novos.values())
    juntos.sort(key=lambda r: (r.get("data_encerramento") or "9999", r["numero_controle"]))
    aviso = f"{AVISO_INCREMENTAL} desde {base['concluida_em'][:16]} (consulta #{base['id']})."
    return _replace(res, registros=juntos, avisos=[aviso] + list(res.avisos)), len(novos)


def estimativa_consulta(filtros: R.Filtros) -> Optional[dict]:
    """Duração da última consulta completa parecida (mesma fonte e situação, mesmo alcance: Brasil inteiro ou o
    mesmo estado), para avisar quanto tempo a busca deve levar. None = sem histórico."""
    uf = (filtros.uf or "").upper()
    for row in _con().execute("SELECT parametros, duracao_ms, total, concluida_em FROM radar_consultas "
                              "WHERE status = 'concluida' AND duracao_ms > 0 AND avisos NOT LIKE ? "
                              "ORDER BY id DESC LIMIT 300", (AVISO_INCREMENTAL + "%",)):
        try:
            p = R.Filtros.de_dict(json.loads(row["parametros"] or "{}"))
        except (ValueError, TypeError, ArithmeticError):
            continue
        if p.fonte == filtros.fonte and p.situacao == filtros.situacao and (p.uf or "").upper() == uf:
            return {"segundos": row["duracao_ms"] / 1000, "total": row["total"], "quando": row["concluida_em"]}
    return None


def marcar_consulta_usada(cid: int) -> None:
    """A consulta reaberta do cache passa a ser a "última" (a que o Radar reabre e o Dashboard sincroniza),
    até que uma consulta nova seja feita."""
    salvar("ultima_consulta_id", cid)
    salvar("ultima_consulta_marca", _con().execute("SELECT MAX(id) FROM radar_consultas").fetchone()[0])


def estatisticas_cache() -> dict:
    con = _con()

    def n(sql):
        return con.execute(sql).fetchone()[0]
    return {"consultas": n("SELECT COUNT(*) FROM radar_consultas"),
            "completas": n("SELECT COUNT(*) FROM radar_consultas WHERE status = 'concluida'"),
            "licitacoes": n("SELECT COUNT(*) FROM radar_licitacoes"),
            "itens": n("SELECT COUNT(*) FROM radar_itens"),
            "documentos": n("SELECT COUNT(*) FROM radar_documentos"),
            "protegidas": n(f"SELECT COUNT(*) FROM radar_licitacoes WHERE {_PROTEGIDA}")}


#: registros do Radar que a limpeza do cache nunca apaga: favoritos, importados para cotação (cadastro de
#: licitação), vinculados a uma licitação, com análise de IA ou com documento baixado no computador
_PROTEGIDA = ("(numero_controle IN (SELECT numero_controle FROM radar_favoritos) "
              "OR numero_controle IN (SELECT numero_controle_pncp FROM licitacoes "
              "WHERE numero_controle_pncp IS NOT NULL AND numero_controle_pncp != '') "
              "OR licitacao_id IS NOT NULL OR analise_ia != '' "
              "OR numero_controle IN (SELECT numero_controle FROM radar_documentos WHERE arquivo_local != ''))")


def limpar_cache() -> dict:
    """Apaga somente o cache: histórico de buscas e registros do Radar não protegidos (com seus itens e
    documentos). Favoritos, importados, vinculados, analisados e baixados permanecem. Nada fora do Radar é
    tocado (licitações, cotações, fornecedores, configurações e credenciais)."""
    antes = estatisticas_cache()
    con = _con()
    with con:
        livres = f"SELECT numero_controle FROM radar_licitacoes WHERE NOT {_PROTEGIDA}"
        con.execute(f"DELETE FROM radar_itens WHERE numero_controle IN ({livres})")
        con.execute(f"DELETE FROM radar_documentos WHERE numero_controle IN ({livres})")
        con.execute(f"DELETE FROM radar_licitacoes WHERE NOT {_PROTEGIDA}")
        con.execute("DELETE FROM radar_itens_match WHERE numero_controle NOT IN "
                    "(SELECT numero_controle FROM radar_licitacoes)")
        con.execute("DELETE FROM radar_consultas")
        con.execute("DELETE FROM radar_configuracoes WHERE chave IN ('ultima_consulta_id', 'ultima_consulta_marca')")
    depois = estatisticas_cache()
    return {"consultas": antes["consultas"] - depois["consultas"],
            "licitacoes": antes["licitacoes"] - depois["licitacoes"], "mantidas": depois["licitacoes"]}


def detalhes_atualizados(nc: str) -> None:
    con = _con()
    with con:
        con.execute("UPDATE radar_licitacoes SET detalhes_em = datetime('now','localtime') WHERE numero_controle = ?",
                    (nc,))


def detalhes_recentes(reg: dict, agora: datetime = None) -> bool:
    """Itens e documentos já consultados no PNCP dentro da validade do cache?"""
    cfg = config_cache()
    quando = (reg or {}).get("detalhes_em")
    if not cfg.ativo or not quando:
        return False
    try:
        t = datetime.strptime(quando, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return (agora or datetime.now()) - t < timedelta(minutes=cfg.minutos)


def registrar_logs(logs) -> None:
    if not logs:
        return
    con = _con()
    with con:
        con.executemany("INSERT INTO radar_logs (nivel, origem, mensagem, url, status_http, duracao_ms) "
                        "VALUES (:nivel, :origem, :mensagem, :url, :status_http, :duracao_ms)", logs)
        con.execute("DELETE FROM radar_logs WHERE id <= (SELECT MAX(id) FROM radar_logs) - ?", (LIMITE_LOGS,))


def logs(limite=300) -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM radar_logs ORDER BY id DESC LIMIT ?", (limite,))]


# ---------------------------------------------------------------- favoritos
def favoritos() -> set:
    return {r[0] for r in _con().execute("SELECT numero_controle FROM radar_favoritos")}


def alternar_favorito(nc: str) -> bool:
    con = _con()
    with con:
        if con.execute("SELECT 1 FROM radar_favoritos WHERE numero_controle = ?", (nc,)).fetchone():
            con.execute("DELETE FROM radar_favoritos WHERE numero_controle = ?", (nc,))
            return False
        con.execute("INSERT INTO radar_favoritos (numero_controle) VALUES (?)", (nc,))
        return True


def lista_favoritos() -> list:
    return [dict(r) for r in _con().execute(
        "SELECT l.* FROM radar_favoritos f JOIN radar_licitacoes l ON l.numero_controle = f.numero_controle "
        "ORDER BY l.data_encerramento")]


# ---------------------------------------------------------------- itens e documentos
CAMPOS_ITEM = ("numero_controle", "numero_item", "lote", "descricao", "material_servico", "unidade", "quantidade",
               "valor_unitario", "valor_total", "criterio_julgamento", "situacao", "catalogo_codigo", "ncm",
               "beneficio", "orcamento_sigiloso", "dados_originais")


def referencia_atualizacao(reg: dict) -> str:
    """Data de atualização informada pela fonte (muda quando o edital é retificado)."""
    try:
        d = json.loads((reg or {}).get("dados_originais") or "{}")
    except ValueError:
        return ""
    for fonte in (d, d.get("pncp") or {}, d.get("compras") or {}):
        if isinstance(fonte, dict):
            for k in ("dataAtualizacaoGlobal", "dataAtualizacao", "dataAtualizacaoPncp"):
                if fonte.get(k):
                    return str(fonte[k])
    return ""


def salvar_itens(nc: str, lista, completo: bool = True) -> None:
    """Grava a lista de itens. completo=True (lista inteira lida da API) marca o cache de itens como válido,
    com a referência de atualização do edital (uma retificação posterior invalida o cache)."""
    con = _con()
    with con:
        if completo:
            reg = con.execute("SELECT dados_originais FROM radar_licitacoes WHERE numero_controle = ?",
                              (nc,)).fetchone()
            con.execute("UPDATE radar_licitacoes SET itens_em = datetime('now','localtime'), itens_completos = 1, "
                        "itens_ref = ? WHERE numero_controle = ?",
                        (referencia_atualizacao(dict(reg)) if reg else "", nc))
        numeros = []
        for i in lista:
            numeros.append(i["numero_item"])
            d = {k: i.get(k, "") for k in CAMPOS_ITEM}
            d["numero_controle"] = nc
            # lista sem o campo "lote" (leitura só dos itens): preserva o lote já identificado nos detalhes
            sets = ", ".join(f"{k}=excluded.{k}" for k in CAMPOS_ITEM[2:] if k != "lote" or "lote" in i)
            con.execute(f"INSERT INTO radar_itens ({', '.join(CAMPOS_ITEM)}) VALUES ({', '.join('?' * len(CAMPOS_ITEM))}) "
                        f"ON CONFLICT(numero_controle, numero_item) DO UPDATE SET {sets}, "
                        "atualizado_em=datetime('now','localtime')", [d[k] for k in CAMPOS_ITEM])
        if numeros:
            con.execute(f"DELETE FROM radar_itens WHERE numero_controle = ? AND numero_item NOT IN "
                        f"({', '.join('?' * len(numeros))})", [nc] + numeros)


def itens(nc: str) -> list:
    return [dict(r) for r in _con().execute("SELECT * FROM radar_itens WHERE numero_controle = ? ORDER BY numero_item",
                                            (nc,))]


def salvar_documentos(nc: str, lista) -> None:
    con = _con()
    with con:
        for d in lista:
            con.execute("INSERT INTO radar_documentos (numero_controle, sequencial, titulo, tipo, url, data_publicacao, "
                        "ativo) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(numero_controle, sequencial) DO UPDATE SET "
                        "titulo=excluded.titulo, tipo=excluded.tipo, url=excluded.url, "
                        "data_publicacao=excluded.data_publicacao, ativo=excluded.ativo, "
                        "atualizado_em=datetime('now','localtime')",
                        (nc, d["sequencial"], d["titulo"], d["tipo"], d["url"], d.get("data_publicacao"),
                         d.get("ativo", 1)))


def documentos(nc: str) -> list:
    saida = []
    for r in _con().execute("SELECT * FROM radar_documentos WHERE numero_controle = ? ORDER BY sequencial", (nc,)):
        d = dict(r)
        if d["arquivo_local"] and not os.path.exists(d["arquivo_local"]):
            d["arquivo_local"] = ""  # arquivo removido fora do sistema
        saida.append(d)
    return saida


def marcar_baixado(nc: str, seq: int, info: dict) -> None:
    con = _con()
    with con:
        con.execute("UPDATE radar_documentos SET arquivo_local=?, tamanho=?, baixado_em=? WHERE numero_controle=? "
                    "AND sequencial=?", (info["arquivo_local"], info["tamanho"], info["baixado_em"], nc, seq))


def salvar_analise(nc: str, dados: dict) -> None:
    con = _con()
    with con:
        con.execute("UPDATE radar_licitacoes SET analise_ia=?, analise_ia_em=datetime('now','localtime') "
                    "WHERE numero_controle=?", (json.dumps(dados, ensure_ascii=False), nc))


def analise(nc: str) -> Optional[dict]:
    r = obter_licitacao(nc)
    if not r or not r.get("analise_ia"):
        return None
    try:
        return dict(json.loads(r["analise_ia"]), _em=r["analise_ia_em"])
    except ValueError:
        return None


# ==========================================================================
# Seleção de itens (regras de disputa) e totais
# ==========================================================================

@dataclass
class Totais:
    selecionados: int
    total_itens: int
    valor_original: Optional[Decimal]      # valor estimado total da contratação (todos os itens)
    valor_selecionado: Optional[Decimal]
    valor_nao_selecionado: Optional[Decimal]
    percentual: Optional[Decimal]          # % do valor original que foi selecionado
    sem_valor: int                         # itens selecionados sem valor estimado (sigiloso/não informado)


def _valor_item(i) -> Optional[Decimal]:
    v = de_db(i.get("valor_total"))
    if v is None:
        q, u = de_db(i.get("quantidade")), de_db(i.get("valor_unitario"))
        v = q * u if q is not None and u is not None else None
    return v


def calcular_totais(lista, selecionados: set, valor_contratacao=None) -> Totais:
    soma_sel, soma_nao, sem_valor, algum = Decimal(0), Decimal(0), 0, False
    for i in lista:
        v = _valor_item(i)
        if v is None:
            if i["numero_item"] in selecionados:
                sem_valor += 1
            continue
        algum = True
        if i["numero_item"] in selecionados:
            soma_sel += v
        else:
            soma_nao += v
    original = (soma_sel + soma_nao) if algum else de_db(valor_contratacao)
    sel = soma_sel if algum else None
    nao = soma_nao if algum else None
    pct = (sel / original * 100).quantize(Decimal("0.01")) if sel is not None and original else None
    return Totais(len([i for i in lista if i["numero_item"] in selecionados]), len(lista), original, sel, nao, pct,
                  sem_valor)


def alternar_item(lista, selecionados: set, numero: int, regra: str) -> tuple:
    """Marca/desmarca um item respeitando a regra de disputa. Devolve (novo conjunto, mensagem ou '')."""
    sel = set(selecionados)
    if regra == "global":
        return {i["numero_item"] for i in lista}, ("Disputa por valor global: a proposta exige a totalidade da "
                                                   "contratação, por isso todos os itens permanecem selecionados.")
    item = next((i for i in lista if i["numero_item"] == numero), None)
    if item is None:
        return sel, ""
    marcar = numero not in sel
    if regra == "lote":
        lote = (item.get("lote") or "").strip()
        if not lote:
            return sel, (f"O item {numero} não tem lote informado. Informe o lote (duplo clique na coluna Lote) "
                         "ou altere a regra de disputa.")
        grupo = {i["numero_item"] for i in lista if (i.get("lote") or "").strip() == lote}
        sel = (sel | grupo) if marcar else (sel - grupo)
        return sel, f"Lote {lote}: {len(grupo)} item(ns) {'selecionados' if marcar else 'retirados'} em conjunto."
    sel = (sel | {numero}) if marcar else (sel - {numero})
    return sel, ""


def selecionar_todos(lista, marcar: bool) -> set:
    return {i["numero_item"] for i in lista} if marcar else set()


def validar_selecao(lista, selecionados: set, regra: str) -> list:
    """Erros que impedem criar a licitação (lista vazia = pode criar)."""
    erros = []
    if not selecionados:
        erros.append("Selecione ao menos um item.")
    if regra == "":
        erros.append("A regra de disputa (item, lote ou valor global) não foi identificada. Confira no edital e "
                     "informe a regra antes de confirmar a participação.")
    if regra == "global" and selecionados != {i["numero_item"] for i in lista}:
        erros.append("Disputa por valor global: todos os itens da contratação devem ser incluídos.")
    if regra == "lote":
        lotes = {}
        for i in lista:
            lotes.setdefault((i.get("lote") or "").strip(), set()).add(i["numero_item"])
        sem_lote = lotes.get("", set()) & selecionados
        if sem_lote:
            erros.append("Itens selecionados sem lote informado: " + ", ".join(str(n) for n in sorted(sem_lote)) + ".")
        for lote, nums in lotes.items():
            if lote and (nums & selecionados) and not nums <= selecionados:
                erros.append(f"Lote {lote}: todos os itens do lote devem ser selecionados juntos.")
    return erros


def sugerir_regra(lista) -> str:
    """Só sugere 'lote' quando a fonte oficial informou grupos; caso contrário não presume nada."""
    if lista and all((i.get("lote") or "").strip() for i in lista) and any(i.get("_lote_oficial") for i in lista):
        return "lote"
    return ""


# ==========================================================================
# Cópia local (Criar Licitação e Cotar)
# ==========================================================================

MAPA_MODALIDADE = {6: "Pregão eletrônico", 7: "Pregão presencial", 18: "Pregão eletrônico", 19: "Pregão presencial",
                   4: "Concorrência", 5: "Concorrência", 16: "Concorrência", 17: "Concorrência",
                   8: "Dispensa eletrônica", 9: "Inexigibilidade", 12: "Credenciamento"}


def copias_existentes(nc: str) -> list:
    return [dict(r) for r in _con().execute(
        "SELECT l.id, l.numero, l.criado_em, (SELECT COUNT(*) FROM itens i WHERE i.licitacao_id = l.id) AS itens "
        "FROM licitacoes l WHERE l.numero_controle_pncp = ? ORDER BY l.id", (nc,))]


def numero_edital(reg: dict) -> str:
    sigla = {6: "PE", 18: "PE", 7: "PP", 19: "PP", 4: "CE", 16: "CE", 5: "CP", 17: "CP", 8: "DL", 9: "IN",
             12: "CR"}.get(reg.get("modalidade_id"), "")
    num = (reg.get("numero_compra") or "").strip()
    base = f"{num}/{reg['ano']}" if num and reg.get("ano") and "/" not in num else (num or reg["numero_controle"])
    return f"{sigla} nº {base}".strip() if sigla else base


def _data_iso(texto) -> Optional[str]:
    return texto[:10] if texto else None


def criar_licitacao(reg: dict, lista_itens: list, selecionados: set, regra: str) -> int:
    """Cria uma cópia local independente com os itens selecionados, numa única transação.
    Valores estimados do edital vão para o TETO do item (valor máximo), nunca para custo de aquisição:
    as três cotações de fornecedores ficam em branco para cotação."""
    erros = validar_selecao(lista_itens, selecionados, regra)
    if erros:
        raise ValueError("\n".join(erros))
    escolhidos = [i for i in lista_itens if i["numero_item"] in selecionados]
    sem_qtd = [str(i["numero_item"]) for i in escolhidos if de_db(i.get("quantidade")) is None]
    if sem_qtd:
        raise ValueError("A fonte oficial não informou a quantidade dos itens " + ", ".join(sem_qtd) + ".")
    tot = calcular_totais(lista_itens, selecionados, reg.get("valor_estimado"))
    con = _con()
    municipio = reg.get("municipio") or ""
    obs = [f"Copiado do Radar Licitei em {datetime.now():%d/%m/%Y %H:%M}.",
           f"Fonte: {reg.get('fonte') or 'PNCP'} · Nº de controle PNCP: {reg['numero_controle']}"
           + (f" · ID Compras.gov.br: {reg['id_compras']}" if reg.get("id_compras") else ""),
           f"Regra de disputa: {NOME_REGRA.get(regra, regra)} · {tot.selecionados} de {tot.total_itens} itens.",
           "Valores estimados do edital foram usados apenas como valor máximo (teto) dos itens; "
           "não são custos de aquisição.",
           f"Portal oficial: {R.link_portal(reg)}"]
    modalidade_app = MAPA_MODALIDADE.get(reg.get("modalidade_id"), "Outra" if reg.get("modalidade") else "")
    padroes = [database.obter_config(k) or None for k in ("impostos_padrao", "margem_padrao", "margem_minima_padrao")]
    if con.in_transaction:
        con.commit()
    try:
        con.execute("BEGIN")
        lid = con.execute(
            "INSERT INTO licitacoes (numero, orgao, objeto, municipio, uf, data_abertura, status, valor_maximo_global, "
            "observacoes, modalidade, numero_controle_pncp, fonte_dados, id_compras, regra_disputa, "
            "valor_original_edital) VALUES (?, ?, ?, ?, ?, ?, 'Em cotação', ?, ?, ?, ?, ?, ?, ?, ?)",
            (numero_edital(reg), reg.get("orgao") or "", reg.get("objeto") or "", municipio, (reg.get("uf") or "").upper(),
             _data_iso(reg.get("data_encerramento")),
             str(tot.valor_selecionado) if tot.valor_selecionado is not None and not tot.sem_valor else None,
             "\n".join(obs), modalidade_app, reg["numero_controle"], reg.get("fonte") or "PNCP",
             reg.get("id_compras") or "", regra,
             str(tot.valor_original) if tot.valor_original is not None else None)).lastrowid
        for i in escolhidos:
            obs_item = [f"Item oficial nº {i['numero_item']} ({reg['numero_controle']})."]
            if i.get("catalogo_codigo"):
                obs_item.append(f"Catálogo: {i['catalogo_codigo']}.")
            if i.get("criterio_julgamento"):
                obs_item.append(f"Critério: {i['criterio_julgamento']}.")
            if i.get("orcamento_sigiloso"):
                obs_item.append("Orçamento sigiloso: teto não divulgado.")
            iid = con.execute(
                "INSERT INTO itens (licitacao_id, numero_item, descricao, unidade, quantidade, valor_max_unit, "
                "observacoes, lote, origem_externa) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (lid, str(i["numero_item"]), i.get("descricao") or f"Item {i['numero_item']}",
                 (i.get("unidade") or "un")[:30], i["quantidade"], i.get("valor_unitario"),
                 " ".join(obs_item), (i.get("lote") or "").strip() if regra == "lote" else "",
                 f"PNCP:{reg['numero_controle']}#{i['numero_item']}")).lastrowid
            cat = "".join(ch for ch in str(i.get("catalogo_codigo") or "") if ch.isdigit())
            tipo = R.natureza_item(i.get("material_servico"))
            if tipo:
                con.execute("UPDATE itens SET natureza=? WHERE id=?", (tipo, iid))
            if cat:  # v3.0: código CATMAT/CATSER oficial (consulta de preços praticados)
                con.execute("UPDATE itens SET codigo_catalogo = ? WHERE id = ?", (cat, iid))
            con.execute("INSERT INTO custos (item_id) VALUES (?)", (iid,))
            con.execute("INSERT INTO precificacao (item_id, impostos_pct, margem_pct, margem_minima_pct) "
                        "VALUES (?, ?, ?, ?)", (iid, *padroes))
        con.execute("UPDATE radar_licitacoes SET licitacao_id = ? WHERE numero_controle = ?", (lid, reg["numero_controle"]))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return lid
