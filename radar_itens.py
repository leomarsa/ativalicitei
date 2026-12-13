"""
radar_itens.py - Monitoramento de licitações pelos ITENS (AtivaLICITEI 2.9).

Localiza contratações pela descrição individual dos itens, mesmo quando o produto não aparece no objeto do
edital. Reaproveita o motor do Radar (radar_api: PNCP + Compras.gov.br, paginação, novas tentativas, limites) e o
cache do SQLite (radar_dados): a lista de contratações vem do cache das buscas quando válido e a lista de itens
de cada contratação só é consultada de novo quando o cache venceu, quando a lista guardada está incompleta ou
quando o edital foi retificado (data de atualização da fonte diferente).

Regras:
- Pesquisa "itens" e "objeto e itens" NÃO descartam a contratação porque o objeto não contém a palavra.
- Palavras de exclusão valem item a item: um item que não interessa não descarta o edital inteiro.
- Normaliza acentos, maiúsculas/minúsculas, hífens, plural simples e termos colados ("video wall" = "videowall").
- Nenhum código, especificação, valor ou quantidade é inventado: tudo vem dos dados oficiais dos itens.
"""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

import radar_api as R
import radar_dados as D

MODOS = (("objeto", "Somente objeto da licitação"), ("itens", "Somente descrição dos itens"),
         ("ambos", "Objeto e itens da licitação"))
CORRESPONDENCIAS = (("qualquer", "Qualquer termo"), ("todos", "Todos os termos"), ("exata", "Expressão exata"))
CONFIG_PADRAO = {"itens_monitorar": "1", "itens_modo": "ambos", "itens_segundo_plano": "1",
                 "itens_reusar_cache": "1", "itens_notificar": "1", "itens_frequencia_min": "60",
                 "itens_concorrencia": "2", "itens_max_candidatas": "300"}
PALAVRAS_VAZIAS = {"de", "da", "do", "das", "dos", "e", "em", "para", "com", "a", "o", "as", "os", "por", "tipo"}


# ==========================================================================
# Configuração
# ==========================================================================

def obter(chave: str) -> str:
    v = D.obter(chave)
    return v if v not in (None, "") else CONFIG_PADRAO.get(chave, "")


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def inteiro(chave: str, minimo: int, maximo: int) -> int:
    try:
        return max(minimo, min(maximo, int(obter(chave))))
    except ValueError:
        return max(minimo, min(maximo, int(CONFIG_PADRAO[chave])))


# ==========================================================================
# Produtos monitorados
# ==========================================================================

class ErroProduto(Exception):
    pass


def termos(texto) -> list:
    """Termos separados por ';', vírgula ou linha (preserva a grafia original para exibição)."""
    if isinstance(texto, (list, tuple)):
        texto = "\n".join(texto)
    vistos, saida = set(), []
    for t in re.split(r"[;\n,]+", texto or ""):
        t = " ".join(t.split())
        if t and normalizar(t) not in vistos:
            vistos.add(normalizar(t))
            saida.append(t)
    return saida


def codigos(texto) -> list:
    return sorted({c for c in re.split(r"[^0-9]+", texto or "") if c})


def validar_produto(p: dict) -> dict:
    d = dict(p)
    d["nome"] = " ".join((d.get("nome") or "").split())[:80]
    if not d["nome"]:
        raise ErroProduto("Informe o nome do produto ou serviço.")
    inc = termos(d.get("incluir"))
    if not inc:
        inc = [d["nome"]]            # o próprio nome vale como termo
    d["incluir"] = "; ".join(inc)
    d["excluir"] = "; ".join(termos(d.get("excluir")))
    d["codigos"] = ", ".join(codigos(d.get("codigos")))
    d["correspondencia"] = d.get("correspondencia") or "qualquer"
    if d["correspondencia"] not in dict(CORRESPONDENCIAS):
        raise ErroProduto("Tipo de correspondência inválido.")
    d["ativo"] = 0 if d.get("ativo", 1) in (0, False, "0") else 1
    return d


def salvar_produto(p: dict, pid: int = None) -> int:
    d = validar_produto(p)
    con = D._con()
    dup = con.execute("SELECT id FROM radar_produtos WHERE nome = ? COLLATE NOCASE", (d["nome"],)).fetchone()
    if dup and dup["id"] != pid:
        raise ErroProduto("Já existe um produto monitorado com este nome.")
    campos = ("nome", "incluir", "excluir", "codigos", "correspondencia", "ativo")
    antigo = produto(pid) if pid else None
    if antigo and all(str(antigo.get(k)) == str(d[k]) for k in campos):
        return pid                                        # nada mudou
    with con:
        if pid:
            con.execute(f"UPDATE radar_produtos SET {', '.join(f'{k}=?' for k in campos)}, "
                        "atualizado_em=datetime('now','localtime') WHERE id=?", [d[k] for k in campos] + [pid])
        else:
            pid = con.execute(f"INSERT INTO radar_produtos ({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})",
                              [d[k] for k in campos]).lastrowid
        if antigo and any(antigo.get(k) != d[k] for k in ("incluir", "excluir", "codigos", "correspondencia")):
            # termos mudaram: as correspondências antigas deste produto deixam de valer
            con.execute("DELETE FROM radar_itens_match WHERE produto_id = ?", (pid,))
    return pid


def produtos(somente_ativos=False, ids=None) -> list:
    sql, args = "SELECT * FROM radar_produtos", []
    cond = []
    if somente_ativos:
        cond.append("ativo = 1")
    if ids is not None:
        ids = [int(i) for i in ids if str(i).strip()]
        if not ids:
            return []
        cond.append(f"id IN ({', '.join('?' * len(ids))})")
        args += ids
    if cond:
        sql += " WHERE " + " AND ".join(cond)
    return [dict(r) for r in D._con().execute(sql + " ORDER BY nome", args)]


def produto(pid: int) -> Optional[dict]:
    r = D._con().execute("SELECT * FROM radar_produtos WHERE id = ?", (pid,)).fetchone()
    return dict(r) if r else None


def excluir_produto(pid: int) -> None:
    con = D._con()
    with con:
        con.execute("DELETE FROM radar_produtos WHERE id = ?", (pid,))
        # automações que usavam o produto: retira o vínculo (o cadastro da automação permanece)
        for r in con.execute("SELECT id, produtos FROM automacao_monitores WHERE produtos <> ''").fetchall():
            ids = [x for x in r["produtos"].split(",") if x and int(x) != int(pid)]
            con.execute("UPDATE automacao_monitores SET produtos = ? WHERE id = ?", (",".join(ids), r["id"]))


def definir_ativo(pid: int, ativo: bool) -> None:
    con = D._con()
    with con:
        con.execute("UPDATE radar_produtos SET ativo = ?, atualizado_em=datetime('now','localtime') WHERE id = ?",
                    (1 if ativo else 0, pid))


# ==========================================================================
# Correspondência (normalização)
# ==========================================================================

def normalizar(t: str) -> str:
    t = R.sem_acentos(t or "").replace("-", " ").replace("/", " ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def _variantes(w: str) -> set:
    v = {w}
    if len(w) > 3:
        if w.endswith("oes") or w.endswith("aes"):
            v.add(w[:-3] + "ao")
        if w.endswith("is") and len(w) > 4:
            v.add(w[:-2] + "l")              # painéis → painel
        if w.endswith("es"):
            v.add(w[:-2])
        if w.endswith("s"):
            v.add(w[:-1])
    if w.endswith("ao"):
        v.add(w[:-2] + "oes")
    if w.endswith("l"):
        v.add(w[:-1] + "is")
    v.add(w + "s")
    v.add(w + "es")
    return v


def _palavras_termo(termo_norm: str) -> list:
    ws = [w for w in termo_norm.split() if w not in PALAVRAS_VAZIAS]
    return ws or termo_norm.split()


def _tem_termo(alvo: str, termo: str, exata: bool = False) -> bool:
    """alvo e termo já normalizados. exata: a expressão contígua (com tolerância a plural na última palavra)."""
    if not termo:
        return False
    compacto_alvo = alvo.replace(" ", "")
    if exata:
        # palavras na mesma ordem e contíguas; cada uma aceita singular/plural ("lousas interativas")
        padrao = " ".join("(?:" + "|".join(re.escape(v) for v in sorted(_variantes(w))) + ")" for w in termo.split())
        return re.search(rf"(^| ){padrao}( |$)", alvo) is not None
    tokens = alvo.split()
    ws = _palavras_termo(termo)
    if len(ws) == 1:
        if set(tokens) & _variantes(ws[0]):
            return True
    else:
        # termo composto: as palavras precisam aparecer PRÓXIMAS (janela curta, qualquer ordem), para não
        # casar "computador ... portátil" espalhados numa descrição longa
        janela = len(ws) + 2
        posicoes = [[i for i, t in enumerate(tokens) if t in _variantes(w)] for w in ws]
        if all(posicoes):
            for i in posicoes[0]:
                if all(any(abs(j - i) <= janela for j in pos) for pos in posicoes[1:]):
                    return True
    # termos colados ou separados: "video wall" × "videowall"
    junto = "".join(ws)
    return len(junto) >= 6 and junto in compacto_alvo


def corresponde(texto: str, produto_: dict) -> Optional[str]:
    """Termo que casou (texto original) ou None. Aplica a regra do produto: qualquer, todos ou exata."""
    alvo = normalizar(texto)
    if not alvo:
        return None
    lista = termos(produto_.get("incluir")) or [produto_.get("nome") or ""]
    modo = produto_.get("correspondencia") or "qualquer"
    achados = [t for t in lista if _tem_termo(alvo, normalizar(t), exata=(modo == "exata"))]
    if modo == "todos":
        return "; ".join(lista) if len(achados) == len(lista) else None
    return achados[0] if achados else None


def excluido(texto: str, produto_: dict) -> Optional[str]:
    alvo = normalizar(texto)
    for t in termos(produto_.get("excluir")):
        if _tem_termo(alvo, normalizar(t), exata=True) or _tem_termo(alvo, normalizar(t)):
            return t
    return None


def _triagem_portfolio(resultado, texto, produto_):
    ficha = produto_.get("portfolio")
    if ficha:
        from portfolio import triagem

        resultado["triagem"], resultado["evidencias"] = triagem(texto, ficha)
        if ficha.get("tipo") == "Serviço" and resultado["modo"] == "Objeto" and resultado["triagem"] == "Divergência técnica":
            resultado["triagem"] = "Requer revisão"
            resultado["evidencias"].append("Confira a unidade do item ou lote que será disputado")
    return resultado


def casar_item(item: dict, produto_: dict) -> Optional[dict]:
    """Correspondência de UM item com UM produto (exclusão aplicada somente a este item)."""
    ficha = produto_.get("portfolio")
    if ficha:
        natureza = R.natureza_item(item.get("material_servico"))
        if natureza and natureza != ficha.get("tipo"):
            return None
    texto = item.get("descricao") or ""
    if excluido(texto, produto_):
        return None
    cods = set(codigos(produto_.get("codigos")))
    cod_item = str(item.get("catalogo_codigo") or "").strip()
    if cods and cod_item and cod_item in cods:
        return {"modo": "Item (código CATMAT/CATSER)", "termo": cod_item}
    termo = corresponde(texto, produto_)
    if termo:
        return _triagem_portfolio({"modo": "Item (descrição)", "termo": termo}, texto, produto_)
    return None


def casar_objeto(reg: dict, produto_: dict) -> Optional[dict]:
    texto = " ".join((reg.get("objeto") or "", reg.get("informacao_complementar") or ""))
    if excluido(texto, produto_):
        return None
    termo = corresponde(texto, produto_)
    return _triagem_portfolio({"modo": "Objeto", "termo": termo}, texto, produto_) if termo else None


def casar_itens(itens: list, lista_produtos: list) -> list:
    saida = []
    for it in itens:
        for p in lista_produtos:
            c = casar_item(it, p)
            if c:
                saida.append(dict(c, numero_item=it["numero_item"], produto_id=p["id"], produto=p["nome"],
                                  descricao=it.get("descricao") or "", quantidade=it.get("quantidade"),
                                  unidade=it.get("unidade") or "", valor_unitario=it.get("valor_unitario"),
                                  valor_total=it.get("valor_total"), catalogo_codigo=it.get("catalogo_codigo") or "",
                                  material_servico=it.get("material_servico") or ""))
    return saida


# ==========================================================================
# Cache de itens
# ==========================================================================

def tem_identificacao_pncp(reg: dict) -> bool:
    return bool(reg.get("cnpj") and reg.get("ano") and reg.get("sequencial"))


def cache_itens_valido(reg: dict, validade_h: int, agora: datetime = None) -> bool:
    """Só vale a lista COMPLETA, lida depois da última retificação conhecida e dentro da validade."""
    atual = D.obter_licitacao(reg["numero_controle"]) or reg
    if not atual.get("itens_completos") or not atual.get("itens_em"):
        return False
    if (atual.get("itens_ref") or "") != D.referencia_atualizacao(atual):
        return False                                     # edital retificado/atualizado depois da leitura
    try:
        t = datetime.strptime(atual["itens_em"], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return False
    return (agora or datetime.now()) - t < timedelta(hours=validade_h)


def obter_itens(cliente: R.ClienteHTTP, reg: dict, reusar: bool = True, validade_h: int = 24,
                agora: datetime = None) -> tuple:
    """(itens, origem) — origem 'cache' ou 'api'. Levanta R.ErroAPI/R.Cancelado (nada é gravado como completo)."""
    if reusar and cache_itens_valido(reg, validade_h, agora):
        return D.itens(reg["numero_controle"]), "cache"
    lista = R.itens(cliente, reg)
    D.salvar_itens(reg["numero_controle"], lista, completo=True)
    return D.itens(reg["numero_controle"]), "api"


def gravar_correspondencias(nc: str, achados: list, produtos_avaliados: list) -> None:
    """Substitui as correspondências da contratação para os produtos avaliados (mantém a 1ª vez de cada uma)."""
    con = D._con()
    ids = [p["id"] for p in produtos_avaliados]
    if not ids:
        return
    with con:
        manter = set()
        for a in achados:
            num = a.get("numero_item", 0) or 0
            manter.add((num, a["produto_id"]))
            con.execute("INSERT INTO radar_itens_match (numero_controle, numero_item, produto_id, modo, termo) "
                        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(numero_controle, numero_item, produto_id) DO UPDATE SET "
                        "modo=excluded.modo, termo=excluded.termo, atualizado_em=datetime('now','localtime')",
                        (nc, num, a["produto_id"], a["modo"], a["termo"]))
        for r in con.execute(f"SELECT numero_item, produto_id FROM radar_itens_match WHERE numero_controle = ? AND "
                             f"produto_id IN ({', '.join('?' * len(ids))})", [nc] + ids).fetchall():
            if (r["numero_item"], r["produto_id"]) not in manter:
                con.execute("DELETE FROM radar_itens_match WHERE numero_controle=? AND numero_item=? AND produto_id=?",
                            (nc, r["numero_item"], r["produto_id"]))


def _gravar_um(nc: str, a: dict) -> None:
    con = D._con()
    with con:
        con.execute("INSERT INTO radar_itens_match (numero_controle, numero_item, produto_id, modo, termo) "
                    "VALUES (?, ?, ?, ?, ?) ON CONFLICT(numero_controle, numero_item, produto_id) DO UPDATE SET "
                    "modo=excluded.modo, termo=excluded.termo, atualizado_em=datetime('now','localtime')",
                    (nc, a.get("numero_item", 0) or 0, a["produto_id"], a["modo"], a["termo"]))


def produto_avulso(texto: str, correspondencia: str = "qualquer") -> dict:
    """Termo digitado na tela de busca (pesquisa por itens sem produto cadastrado; não é gravado)."""
    return {"id": None, "nome": texto.strip(), "incluir": texto.strip(), "excluir": "", "codigos": "",
            "correspondencia": correspondencia, "ativo": 1}


def correspondencias(nc: str) -> list:
    """Itens compatíveis guardados para a contratação (com os dados oficiais do item)."""
    return [dict(r) for r in D._con().execute(
        "SELECT m.*, p.nome AS produto, i.descricao, i.quantidade, i.unidade, i.valor_unitario, i.valor_total, "
        "i.catalogo_codigo FROM radar_itens_match m JOIN radar_produtos p ON p.id = m.produto_id "
        "LEFT JOIN radar_itens i ON i.numero_controle = m.numero_controle AND i.numero_item = m.numero_item "
        "WHERE m.numero_controle = ? ORDER BY m.numero_item, p.nome", (nc,))]


# ==========================================================================
# Pesquisa (interface, "Testar busca" e automações)
# ==========================================================================

@dataclass
class ResultadoItens:
    registros: list                       # contratações com ao menos uma correspondência
    achados: dict                         # nc -> [correspondências]
    candidatas: int = 0                   # contratações consideradas
    analisadas: int = 0                   # contratações com itens verificados
    itens_analisados: int = 0
    do_cache_itens: int = 0
    requisicoes: int = 0
    incompleta: bool = False
    cancelada: bool = False
    sem_itens: list = field(default_factory=list)       # nc cujos itens não puderam ser lidos
    nao_analisadas: int = 0                              # acima do limite de candidatas
    avisos: list = field(default_factory=list)
    logs: list = field(default_factory=list)
    todas: list = field(default_factory=list)          # todas as candidatas (para "somente compatíveis" na tela)

    def resumo(self) -> str:
        partes = [f"{len(self.registros)} licitação(ões) com itens compatíveis",
                  f"{self.analisadas} de {self.candidatas} licitações analisadas",
                  f"{self.itens_analisados} itens verificados"]
        if self.do_cache_itens:
            partes.append(f"{self.do_cache_itens} listas de itens do cache")
        if self.cancelada:
            partes.append("PESQUISA CANCELADA (resultado parcial)")
        elif self.incompleta:
            partes.append("PESQUISA INCOMPLETA")
        return " · ".join(partes)


def listar_candidatas(filtros: R.Filtros, cliente: R.ClienteHTTP, cfg: R.Configuracao, progresso=None,
                      forcar=False) -> tuple:
    """Contratações dos filtros geográficos/datas/modalidade/situação SEM o filtro de palavra no objeto
    (reaproveita o cache das buscas). Retorna (registros, incompleta, avisos, do_cache)."""
    base = R.Filtros(**{**filtros.__dict__, "palavra": ""})
    cc = D.config_cache()
    if cc.ativo and not forcar:
        c = D.consulta_cache(base, cc.minutos)
        if c is not None:
            return c["registros"], False, [], True
    t0 = time.monotonic()
    iniciada = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    res = R.buscar(base, cliente, cfg, progresso=progresso)
    D.salvar_resultados(res.registros)
    D.registrar_logs(res.logs)
    D.registrar_consulta(base, res, iniciada, int((time.monotonic() - t0) * 1000), lembrar=False)
    regs = D.licitacoes_por_controle([r["numero_controle"] for r in res.registros])
    return D.reavaliar(regs, base), res.incompleta or res.cancelada, list(res.avisos), False


def pesquisar(filtros: R.Filtros, lista_produtos: list, modo: str = "ambos", cancelar: threading.Event = None,
              progresso: Callable = None, candidatos: list = None, cfg: R.Configuracao = None, sessao=None,
              forcar=False, reusar: bool = None, validade_h: int = None, concorrencia: int = None,
              max_candidatas: int = None, cliente: R.ClienteHTTP = None) -> ResultadoItens:
    """Pesquisa por objeto, itens ou ambos. Progresso real: listagem 0–40 %, itens 40–95 %, gravação 95–100 %."""
    cfg = cfg or D.configuracao()
    cancelar = cancelar or threading.Event()
    reusar = ligado("itens_reusar_cache") if reusar is None else reusar
    validade_h = validade_h or inteiro("itens_frequencia_min", 15, 1440) / 60   # itens relidos a cada N minutos
    concorrencia = concorrencia or inteiro("itens_concorrencia", 1, 4)
    max_candidatas = max_candidatas or inteiro("itens_max_candidatas", 10, 5000)
    t0 = time.monotonic()
    estado = {"pct": 0.0}
    trava = threading.Lock()

    def prog(pct=None, **info):
        if not progresso:
            return
        with trava:
            if pct is not None:
                estado["pct"] = max(estado["pct"], min(100.0, pct))
            p = estado["pct"]
        progresso(dict(info, percentual=round(p, 1), decorrido=time.monotonic() - t0))

    res = ResultadoItens([], {})
    if cliente is None:
        cliente = R.ClienteHTTP(cancelar, cfg.timeout, sessao=sessao)
        cliente.intervalo = max(0, cfg.intervalo_ms) / 1000
    else:
        cancelar = cliente.cancelar
    if not lista_produtos:
        res.avisos.append("Nenhum produto monitorado ativo.")
        return res
    # 1) candidatas
    if candidatos is None:
        prog(1, etapa="Listando licitações nas fontes oficiais (sem filtrar pelo objeto)")

        def prog_lista(info):
            p = info.get("percentual")
            prog(None if p is None else 40 * p / 100, etapa=f"Listando · {info.get('etapa') or ''}".strip(" ·"),
                 pagina=info.get("pagina"), total_paginas=info.get("total_paginas"),
                 registros=info.get("registros"))
        try:
            candidatos, inc, avisos, _cache = listar_candidatas(filtros, cliente, cfg, prog_lista, forcar)
        except R.Cancelado:
            res.cancelada = res.incompleta = True
            return res
        res.incompleta, res.avisos = inc, avisos
    res.candidatas = len(candidatos)
    prog(40, etapa=f"{len(candidatos)} licitações candidatas", registros=len(candidatos))

    achados: dict = {}
    # 2) objeto
    if modo in ("objeto", "ambos"):
        for reg in candidatos:
            for p in lista_produtos:
                c = casar_objeto(reg, p)
                if c:
                    achados.setdefault(reg["numero_controle"], []).append(
                        dict(c, numero_item=0, produto_id=p["id"], produto=p["nome"], descricao=reg.get("objeto") or "",
                             quantidade=None, unidade="", valor_unitario=None, valor_total=None, catalogo_codigo=""))
    # 3) itens
    if modo in ("itens", "ambos"):
        alvo = [r for r in candidatos if tem_identificacao_pncp(r)]
        sem_id = len(candidatos) - len(alvo)
        if sem_id:
            res.avisos.append(f"{sem_id} licitação(ões) sem identificação no PNCP: itens não consultáveis.")
            res.incompleta = True
        alvo.sort(key=lambda r: (r.get("data_encerramento") or "9999", r["numero_controle"]))
        if len(alvo) > max_candidatas:
            res.nao_analisadas = len(alvo) - max_candidatas
            res.avisos.append(f"Limite de {max_candidatas} licitações por pesquisa: {res.nao_analisadas} não tiveram "
                              "os itens analisados (refine os filtros ou aumente o limite).")
            res.incompleta = True
            alvo = alvo[:max_candidatas]
        total = max(1, len(alvo))
        feitos = {"n": 0}
        clientes = [cliente] + [cliente.clonar() for _ in range(max(0, concorrencia - 1))]
        livres = list(clientes)
        trava_cli = threading.Lock()

        def tarefa(reg):
            with trava_cli:
                cli = livres.pop()
            try:
                if cancelar.is_set():
                    raise R.Cancelado()
                lst, origem = obter_itens(cli, reg, reusar, validade_h)
                return reg, lst, origem, None
            except R.Cancelado:
                return reg, None, None, "cancelado"
            except R.ErroAPI as exc:
                return reg, None, None, str(exc)
            finally:
                with trava_cli:
                    livres.append(cli)

        with ThreadPoolExecutor(max_workers=len(clientes)) as ex:
            futuros = [ex.submit(tarefa, r) for r in alvo]
            for fut in as_completed(futuros):
                reg, lst, origem, erro = fut.result()
                feitos["n"] += 1
                if erro == "cancelado" or cancelar.is_set():
                    res.cancelada = res.incompleta = True
                elif erro:
                    res.sem_itens.append(reg["numero_controle"])
                    res.incompleta = True
                else:
                    res.analisadas += 1
                    res.itens_analisados += len(lst)
                    res.do_cache_itens += origem == "cache"
                    for c in casar_itens(lst, lista_produtos):
                        achados.setdefault(reg["numero_controle"], []).append(c)
                prog(40 + 55 * feitos["n"] / total, etapa=f"Analisando itens ({feitos['n']} de {len(alvo)})",
                     registros=res.itens_analisados, analisadas=res.analisadas,
                     compativeis=len(achados))
            if cancelar.is_set():
                for f in futuros:
                    f.cancel()
        if res.sem_itens:
            res.avisos.append(f"Itens indisponíveis em {len(res.sem_itens)} licitação(ões) (falha na API).")
        res.logs = [lg for c in clientes for lg in c.logs]
        res.requisicoes = sum(c.requisicoes for c in clientes)
    else:
        res.analisadas = len(candidatos)
    # 4) gravação
    prog(96, etapa="Gravando correspondências")
    por_nc = {r["numero_controle"]: r for r in candidatos}
    salvos = [p for p in lista_produtos if p.get("id")]     # termo avulso da tela de busca: não é gravado
    ids = {p["id"] for p in salvos}
    if salvos and not res.cancelada:
        for nc, lst in achados.items():
            gravar_correspondencias(nc, [a for a in lst if a["produto_id"] in ids], salvos)
        # contratações analisadas sem achados: limpa correspondências antigas desses produtos
        for nc in por_nc:
            if nc not in achados and (modo == "objeto" or nc not in res.sem_itens):
                gravar_correspondencias(nc, [], salvos)
    elif salvos:
        for nc, lst in achados.items():          # cancelada: grava o que achou, sem apagar nada
            for a in lst:
                if a["produto_id"] in ids:
                    _gravar_um(nc, a)
    D.registrar_logs(res.logs)
    res.achados = achados
    res.todas = list(candidatos)
    res.registros = [por_nc[nc] for nc in achados if nc in por_nc]
    res.registros.sort(key=lambda r: (r.get("data_encerramento") or "9999", r["numero_controle"]))
    prog(100 if not res.cancelada else None, etapa="Pesquisa concluída" if not res.cancelada else "Cancelada",
         registros=res.itens_analisados, compativeis=len(res.registros))
    return res


def linhas_resultado(res: ResultadoItens) -> list:
    """Uma linha por item compatível (para a tabela "Itens encontrados")."""
    por_nc = {r["numero_controle"]: r for r in res.registros}
    out = []
    for nc, lst in res.achados.items():
        reg = por_nc.get(nc)
        if not reg:
            continue
        for a in lst:
            descricao = a.get("descricao") or ""
            if a.get("evidencias"):
                descricao += " | " + "; ".join(a["evidencias"])
            out.append(dict(a, descricao=descricao, numero_controle=nc, municipio=reg.get("municipio") or "", uf=reg.get("uf") or "",
                            data_encerramento=reg.get("data_encerramento"), orgao=reg.get("orgao") or "",
                            edital=D.numero_edital(reg)))
    out.sort(key=lambda x: (x.get("data_encerramento") or "9999", x["numero_controle"], x["numero_item"]))
    return out


def chave_itens(lst: list) -> str:
    """Assinatura dos itens compatíveis (mudança de quantidade/valor/item = alteração relevante)."""
    partes = sorted(f"{a.get('numero_item', 0)}:{a['produto_id']}:{a.get('quantidade') or ''}:{a.get('valor_total') or ''}"
                    for a in lst if a.get("numero_item"))
    return ";".join(partes)
