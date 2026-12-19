"""
logistica.py - Logística e deslocamento (dados + janelas).

  * Configurações › Dados da empresa (empresa, locais de saída, serviço de rotas e chaves)
  * Configurações › Veículos
  * Licitações › Logística e deslocamento (trajetos, endereços e destinos)

Cálculo em logistica_calc.py (puro, Decimal); serviços web em rotas.py.

INTEGRAÇÃO COM A COMPOSIÇÃO DE CUSTOS: cada trajeto gera/atualiza UM lançamento na tabela `despesas`
(vinculado por trajeto_id, tipo de despesa frete/instalação/manutenção/deslocamento, valor total do
trajeto, aplicação por item/lote/licitação com rateio). O custo logístico entra no preço uma única vez,
pelo mesmo caminho das demais despesas — não existe um segundo cálculo paralelo.
"""

import tkinter as tk
from decimal import Decimal
from tkinter import ttk

import database
import despesas
import estilo as E
import logistica_calc as LC
import rotas
import segredos
from calculos import de_db, fmt_moeda, fmt_numero, fmt_qtd, para_campo, para_db
from despesas_calc import NOME_RATEIO, RATEIOS, Lancamento, rateio_manual_de_texto, rateio_manual_para_texto

CAMPOS_END = ("cep", "logradouro", "numero", "complemento", "bairro", "municipio", "uf", "latitude", "longitude")
CAMPOS_EMITENTE = ("razao_social", "nome_fantasia", "cnpj", "telefone", "email")
CAMPOS_COMPLEMENTARES = ("inscricao_estadual", "inscricao_municipal", "cnae_fiscal", "site")
AUTORIZACAO_EMITENTE_IA = "emitente_ia_nuvem"
TIPOS_LOCAL = (("deposito", "Depósito"), ("filial", "Filial"), ("fornecedor", "Fornecedor"), ("outro", "Outro"))
NOME_TIPO_LOCAL = dict(TIPOS_LOCAL)
DEC_TRAJETO = ("distancia_ida_km", "tempo_ida_min", "viagens", "visitas_mes", "meses", "profissionais",
               "dias_trabalho", "diarias", "valor_diaria", "alimentacao_dia", "pedagio_ida", "estacionamento",
               "horas_equipe", "custo_hora", "outros", "passagem_valor", "locacao_veiculo", "transporte_local",
               "frete_transportadora", "seguro_carga", "carga_descarga")
DEC_VEICULO = ("consumo_km_l", "preco_litro", "manutencao_km", "depreciacao_km", "outros_km")


def _limpo(v):
    return (v or "").strip() if isinstance(v, str) or v is None else v


# ==========================================================================
# Dados: empresa e locais de saída
# ==========================================================================

CAMPOS_FISCAIS = ("regime_tributario", "tributos_validados", "tributos_validados_em", "observacoes_tributarias",
                  "capital_giro_disponivel", "taxa_financeira_mensal")
REGIMES = ("Simples Nacional", "Lucro Presumido", "Lucro Real", "MEI", "Outro")


def dados_financeiros_empresa() -> dict:
    """Regime tributário, validação da contabilidade e capital de giro (None/'' = não informado)."""
    emp = obter_empresa()
    d = {k: emp.get(k) for k in CAMPOS_FISCAIS}
    d["regime_tributario"] = d.get("regime_tributario") or ""
    d["tributos_validados"] = bool(d.get("tributos_validados"))
    d["tributos_validados_em"] = d.get("tributos_validados_em") or ""
    d["observacoes_tributarias"] = d.get("observacoes_tributarias") or ""
    d["capital_giro_disponivel"] = de_db(d.get("capital_giro_disponivel"))
    d["taxa_financeira_mensal"] = de_db(d.get("taxa_financeira_mensal"))
    d["uf"] = (emp.get("uf") or "").strip().upper()
    return d


def salvar_financeiros_empresa(d: dict):
    obter = obter_empresa()
    con = database.conexao()
    with con:
        if not con.execute("SELECT 1 FROM empresa WHERE id = 1").fetchone():
            con.execute("INSERT INTO empresa (id, razao_social) VALUES (1, ?)", (obter.get("razao_social") or "",))
        con.execute("UPDATE empresa SET regime_tributario=?, tributos_validados=?, tributos_validados_em=?, "
                    "observacoes_tributarias=?, capital_giro_disponivel=?, taxa_financeira_mensal=? WHERE id = 1",
                    (_limpo(d.get("regime_tributario")), 1 if d.get("tributos_validados") else 0,
                     _limpo(d.get("tributos_validados_em")), _limpo(d.get("observacoes_tributarias")),
                     para_db(d.get("capital_giro_disponivel")), para_db(d.get("taxa_financeira_mensal"))))
        con.execute("UPDATE analises SET desatualizada = 1")

def obter_empresa() -> dict:
    r = database.conexao().execute("SELECT * FROM empresa WHERE id = 1").fetchone()
    d = dict(r) if r else dict.fromkeys(CAMPOS_EMITENTE + CAMPOS_END, "")
    if not d.get("razao_social") and not d.get("nome_fantasia"):
        d["razao_social"] = database.obter_config("empresa", "")
    d.update({k: database.obter_config(f"emitente_{k}", "") for k in CAMPOS_COMPLEMENTARES})
    return d


def contexto_emitente_ia():
    """Campos comerciais do emitente, sem coordenadas nem dados financeiros."""
    d = obter_empresa()
    campos = CAMPOS_EMITENTE + CAMPOS_COMPLEMENTARES + CAMPOS_END[:-2]
    return {k: str(d[k])[:240] for k in campos if d.get(k)}


def salvar_empresa(d: dict):
    cols = CAMPOS_EMITENTE + CAMPOS_END
    vals = [(_limpo(d.get(c)) or None) if c in ("latitude", "longitude") else _limpo(d.get(c)) for c in cols]
    con = database.conexao()
    with con:
        con.execute(f"INSERT INTO empresa (id, {', '.join(cols)}) VALUES (1, {', '.join('?' * len(cols))}) "
                    f"ON CONFLICT(id) DO UPDATE SET {', '.join(c + '=excluded.' + c for c in cols)}", vals)
        con.executemany("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES (?, ?)",
                        [(f"emitente_{k}", _limpo(d[k])) for k in CAMPOS_COMPLEMENTARES if k in d])
        if AUTORIZACAO_EMITENTE_IA in d:
            con.execute("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES (?, ?)",
                        (AUTORIZACAO_EMITENTE_IA, "1" if d[AUTORIZACAO_EMITENTE_IA] else "0"))
        if _limpo(d.get("nome_fantasia")) or _limpo(d.get("razao_social")):
            con.execute("INSERT OR REPLACE INTO configuracoes (chave, valor) VALUES ('empresa', ?)",
                        (_limpo(d.get("nome_fantasia")) or _limpo(d.get("razao_social")),))
    ressincronizar_todos()


def listar_locais(incluir_inativos=True) -> list:
    sql = "SELECT * FROM locais_saida" + ("" if incluir_inativos else " WHERE ativo = 1") + " ORDER BY nome COLLATE NOCASE"
    return [dict(r) for r in database.conexao().execute(sql)]


def obter_local(lid):
    r = database.conexao().execute("SELECT * FROM locais_saida WHERE id = ?", (lid,)).fetchone()
    return dict(r) if r else None


def salvar_local(d: dict, lid=None) -> int:
    if not _limpo(d.get("nome")):
        raise ValueError("Informe o nome do local de saída.")
    cols = ("nome", "tipo", "ativo") + CAMPOS_END
    vals = [_limpo(d.get("nome")), d.get("tipo") or "deposito", 1 if d.get("ativo", True) else 0] + \
           [(_limpo(d.get(c)) or None) if c in ("latitude", "longitude") else _limpo(d.get(c)) for c in CAMPOS_END]
    con = database.conexao()
    with con:
        if lid:
            con.execute(f"UPDATE locais_saida SET {', '.join(c + '=?' for c in cols)} WHERE id = ?", vals + [lid])
        else:
            lid = con.execute(f"INSERT INTO locais_saida ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              vals).lastrowid
    for t in _trajetos_onde("origem_local_id", lid):
        sincronizar_trajeto(t)
    return lid


# ==========================================================================
# Dados: veículos
# ==========================================================================

def _veiculo(r) -> dict:
    d = dict(r)
    for k in DEC_VEICULO:
        d[k] = de_db(d[k])
    return d


def listar_veiculos(incluir_inativos=True) -> list:
    sql = "SELECT * FROM veiculos" + ("" if incluir_inativos else " WHERE ativo = 1") + " ORDER BY descricao COLLATE NOCASE"
    return [_veiculo(r) for r in database.conexao().execute(sql)]


def obter_veiculo(vid):
    r = database.conexao().execute("SELECT * FROM veiculos WHERE id = ?", (vid,)).fetchone()
    return _veiculo(r) if r else None


def validar_veiculo(d: dict) -> list:
    erros = []
    if not _limpo(d.get("descricao")):
        erros.append("Informe a descrição do veículo.")
    if d.get("consumo_km_l") is not None and d["consumo_km_l"] <= 0:
        erros.append("O consumo (km/l) deve ser maior que zero.")
    for k, nome in (("preco_litro", "O preço do litro"), ("manutencao_km", "A manutenção por km"),
                    ("depreciacao_km", "A depreciação por km"), ("outros_km", "Outros custos por km")):
        if d.get(k) is not None and d[k] < 0:
            erros.append(f"{nome} não pode ser negativo.")
    return erros


def salvar_veiculo(d: dict, vid=None) -> int:
    erros = validar_veiculo(d)
    if erros:
        raise ValueError("\n".join(erros))
    cols = ("descricao", "placa", "tipo", "combustivel") + DEC_VEICULO + ("ativo",)
    vals = [_limpo(d.get(c)) for c in cols[:4]] + [para_db(d.get(c)) for c in DEC_VEICULO] + \
           [1 if d.get("ativo", True) else 0]
    con = database.conexao()
    with con:
        if vid:
            con.execute(f"UPDATE veiculos SET {', '.join(c + '=?' for c in cols)} WHERE id = ?", vals + [vid])
        else:
            vid = con.execute(f"INSERT INTO veiculos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                              vals).lastrowid
    for t in _trajetos_onde("veiculo_id", vid):     # preço do combustível mudou -> custos atualizados
        sincronizar_trajeto(t)
    return vid


def uso_veiculo(vid) -> int:
    return database.conexao().execute("SELECT COUNT(*) FROM trajetos WHERE veiculo_id = ?", (vid,)).fetchone()[0]


# ==========================================================================
# Dados: endereços da licitação e destinos
# ==========================================================================

def salvar_endereco_licitacao(lic_id, d: dict):
    con = database.conexao()
    with con:
        con.execute("UPDATE licitacoes SET cep=?, municipio=?, uf=?, endereco_entrega=?, endereco_execucao=?, "
                    "latitude=?, longitude=?, atualizado_em=datetime('now','localtime') WHERE id=?",
                    (rotas.formatar_cep(_limpo(d.get("cep"))), _limpo(d.get("municipio")), _limpo(d.get("uf")).upper(),
                     _limpo(d.get("endereco_entrega")), _limpo(d.get("endereco_execucao")),
                     _limpo(d.get("latitude")) or None, _limpo(d.get("longitude")) or None, lic_id))


def endereco_licitacao(lic: dict, qual="entrega") -> dict:
    """Endereço de entrega/execução da licitação no formato aceito por rotas.texto_endereco."""
    texto = (lic.get(f"endereco_{qual}") or "").strip()
    if not texto and qual == "execucao":
        texto = (lic.get("endereco_entrega") or "").strip()
    return {"logradouro": texto, "municipio": lic.get("municipio") or "", "uf": lic.get("uf") or "",
            "cep": lic.get("cep") or "", "latitude": lic.get("latitude"), "longitude": lic.get("longitude")}


def listar_destinos(lic_id) -> list:
    return [dict(r) for r in database.conexao().execute(
        "SELECT * FROM destinos WHERE licitacao_id = ? ORDER BY nome COLLATE NOCASE", (lic_id,))]


def obter_destino(did):
    r = database.conexao().execute("SELECT * FROM destinos WHERE id = ?", (did,)).fetchone()
    return dict(r) if r else None


def salvar_destino(lic_id, d: dict, did=None) -> int:
    if not _limpo(d.get("nome")):
        raise ValueError("Informe um nome para o destino (ex.: Escola Municipal X).")
    esc = d.get("escopo") or "licitacao"
    if esc == "item" and not d.get("item_id"):
        raise ValueError("Escolha o item deste endereço.")
    if esc == "lote" and not _limpo(d.get("lote")):
        raise ValueError("Informe o lote deste endereço.")
    cols = ("nome", "escopo", "item_id", "lote") + CAMPOS_END
    vals = [_limpo(d.get("nome")), esc, d.get("item_id") if esc == "item" else None,
            _limpo(d.get("lote")) if esc == "lote" else ""] + \
           [(_limpo(d.get(c)) or None) if c in ("latitude", "longitude") else _limpo(d.get(c)) for c in CAMPOS_END]
    con = database.conexao()
    with con:
        if did:
            con.execute(f"UPDATE destinos SET {', '.join(c + '=?' for c in cols)} WHERE id = ?", vals + [did])
        else:
            did = con.execute(f"INSERT INTO destinos (licitacao_id, {', '.join(cols)}) "
                              f"VALUES (?, {', '.join('?' * len(cols))})", [lic_id] + vals).lastrowid
    return did


def excluir_destino(did):
    con = database.conexao()
    with con:
        con.execute("UPDATE trajetos SET destino_tipo = 'entrega', destino_id = NULL WHERE destino_id = ?", (did,))
        con.execute("DELETE FROM destinos WHERE id = ?", (did,))


# ==========================================================================
# Dados: trajetos
# ==========================================================================

def _trajeto(r) -> dict:
    d = dict(r)
    d["modal"] = d.get("modal") or "rodoviario"
    for k in DEC_TRAJETO:
        d[k] = de_db(d[k])
    d["retorno"], d["recorrente"] = bool(d["retorno"]), bool(d["recorrente"])
    d["rateio_manual"] = rateio_manual_de_texto(d.get("rateio_manual") or "")
    return d


def listar_trajetos(lic_id) -> list:
    return [_trajeto(r) for r in database.conexao().execute(
        "SELECT * FROM trajetos WHERE licitacao_id = ? ORDER BY id", (lic_id,))]


def obter_trajeto(tid):
    r = database.conexao().execute("SELECT * FROM trajetos WHERE id = ?", (tid,)).fetchone()
    return _trajeto(r) if r else None


def _trajetos_onde(coluna, valor) -> list:
    return [_trajeto(r) for r in database.conexao().execute(f"SELECT * FROM trajetos WHERE {coluna} = ?", (valor,))]


def origem_trajeto(t: dict) -> tuple:
    """(rótulo, endereço) da origem: local de saída ou sede da empresa."""
    if t.get("origem_local_id"):
        loc = obter_local(t["origem_local_id"])
        if loc:
            return f"{loc['nome']} ({NOME_TIPO_LOCAL.get(loc['tipo'], loc['tipo'])})", loc
    emp = obter_empresa()
    return "Sede da empresa", emp


def destino_trajeto(t: dict, lic: dict = None) -> tuple:
    if t.get("destino_tipo") == "destino" and t.get("destino_id"):
        d = obter_destino(t["destino_id"])
        if d:
            return d["nome"], d
    if lic is None:
        import licitacoes
        lic = licitacoes.obter(t["licitacao_id"])
    qual = "execucao" if t.get("destino_tipo") == "execucao" else "entrega"
    return ("Local de execução" if qual == "execucao" else "Local de entrega"), endereco_licitacao(lic, qual)


def entrada(t: dict) -> LC.EntradaTrajeto:
    v = obter_veiculo(t["veiculo_id"]) if t.get("veiculo_id") else None
    veic = None if not v else LC.Veiculo(v["descricao"], v["consumo_km_l"], v["preco_litro"], v["manutencao_km"],
                                         v["depreciacao_km"], v["outros_km"])
    return LC.EntradaTrajeto(veiculo=veic, retorno=t["retorno"], recorrente=t["recorrente"],
                             modal=t.get("modal") or "rodoviario", **{k: t.get(k) for k in DEC_TRAJETO})


def calcular(t: dict):
    e = entrada(t)
    return e, LC.calcular(e)


def rotulo_trajeto(t: dict, lic=None) -> str:
    o, _ = origem_trajeto(t)
    d, _ = destino_trajeto(t, lic)
    return f"{LC.NOME_FINALIDADE.get(t['finalidade'], t['finalidade'])}: {o} → {d}"


def tipo_padrao(finalidade):
    chave = LC.TIPO_POR_FINALIDADE.get(finalidade, "deslocamento")
    tipos = despesas.listar_tipos(incluir_inativos=False)
    for ch in (chave, "deslocamento", "frete"):
        t = next((t for t in tipos if t.chave == ch), None)
        if t:
            return t
    return tipos[0] if tipos else None


def validar_trajeto(d: dict) -> list:
    erros = LC.validar(LC.EntradaTrajeto(modal=d.get("modal") or "rodoviario", **{k: d.get(k) for k in DEC_TRAJETO}))
    if d.get("finalidade") not in LC.NOME_FINALIDADE:
        erros.append("Escolha a finalidade do deslocamento.")
    esc = d.get("escopo") or "licitacao"
    if esc == "item" and not d.get("item_id"):
        erros.append("Escolha o item ao qual o deslocamento se aplica.")
    if esc == "lote" and not _limpo(d.get("lote")):
        erros.append("Informe o lote ao qual o deslocamento se aplica.")
    if esc != "item" and d.get("rateio") == "manual":
        soma = sum((Decimal(str(v)) for v in (d.get("rateio_manual") or {}).values() if v is not None), Decimal(0))
        if soma != 100:
            erros.append(f"A distribuição manual precisa somar 100 % (soma atual: {fmt_numero(soma)} %).")
    if d.get("destino_tipo") == "destino" and not d.get("destino_id"):
        erros.append("Escolha o destino cadastrado.")
    return erros


def salvar_trajeto(lic_id, d: dict, tid=None) -> int:
    erros = validar_trajeto(d)
    if erros:
        raise ValueError("\n".join(erros))
    esc = d.get("escopo") or "licitacao"
    cols = ("finalidade", "origem_local_id", "destino_tipo", "destino_id", "veiculo_id", "fonte_distancia",
            "retorno", "recorrente", "tipo_despesa_id", "escopo", "item_id", "lote", "rateio", "rateio_manual",
            "observacoes", "modal") + DEC_TRAJETO
    vals = [d["finalidade"], d.get("origem_local_id"), d.get("destino_tipo") or "entrega",
            d.get("destino_id") if d.get("destino_tipo") == "destino" else None, d.get("veiculo_id"),
            d.get("fonte_distancia") or "manual", 1 if d.get("retorno", True) else 0,
            1 if d.get("recorrente") else 0, d.get("tipo_despesa_id"), esc,
            d.get("item_id") if esc == "item" else None, _limpo(d.get("lote")) if esc == "lote" else "",
            d.get("rateio") or "aquisicao",
            rateio_manual_para_texto(d.get("rateio_manual") or {}) if d.get("rateio") == "manual" else "",
            _limpo(d.get("observacoes")), d.get("modal") or "rodoviario"] + [para_db(d.get(k)) for k in DEC_TRAJETO]
    con = database.conexao()
    with con:
        if tid:
            con.execute(f"UPDATE trajetos SET {', '.join(c + '=?' for c in cols)}, "
                        f"atualizado_em=datetime('now','localtime') WHERE id = ?", vals + [tid])
        else:
            tid = con.execute(f"INSERT INTO trajetos (licitacao_id, {', '.join(cols)}) "
                              f"VALUES (?, {', '.join('?' * len(cols))})", [lic_id] + vals).lastrowid
    sincronizar_trajeto(obter_trajeto(tid))
    return tid


def excluir_trajeto(tid):
    con = database.conexao()
    r = con.execute("SELECT licitacao_id FROM trajetos WHERE id = ?", (tid,)).fetchone()
    if not r:
        return
    database.marcar_analises_desatualizadas(r[0])
    with con:
        con.execute("DELETE FROM despesas WHERE trajeto_id = ?", (tid,))
        con.execute("DELETE FROM trajetos WHERE id = ?", (tid,))


def lancamento_do_trajeto(tid):
    r = database.conexao().execute("SELECT id FROM despesas WHERE trajeto_id = ?", (tid,)).fetchone()
    return r[0] if r else None


def sincronizar_trajeto(t: dict):
    """Cria/atualiza o lançamento da Composição de custos correspondente ao trajeto."""
    if not t:
        return None
    e, r = calcular(t)
    tipo = despesas.obter_tipo(t["tipo_despesa_id"]) if t.get("tipo_despesa_id") else None
    tipo = tipo or tipo_padrao(t["finalidade"])
    if tipo is None:
        return None
    n = fmt_qtd(r.n_viagens) if r.n_viagens is not None else "?"
    desc = f"Logística · {rotulo_trajeto(t)} · {n} {'viagem' if n in ('1', '?') else 'viagens'}"
    completo = r.completo
    situacao = "informada" if completo and r.total else ("zero" if completo else "pendente")
    lanc = Lancamento(id=0, tipo=tipo, escopo=t["escopo"], item_id=t.get("item_id"), lote=t.get("lote") or "",
                      situacao=situacao, modalidade="personalizado", base_calculo="valor_total",
                      valor=r.total if situacao == "informada" else None, rateio=t.get("rateio") or "aquisicao",
                      rateio_manual=t.get("rateio_manual") or {}, descricao=desc[:180])
    obs = LC.memoria(e, r)
    if not completo:
        obs = "PENDENTE: " + " ".join(r.erros or r.pendencias) + "\n" + obs
    did = lancamento_do_trajeto(t["id"])
    did = despesas.salvar_lancamento(t["licitacao_id"], lanc, obs, did)
    con = database.conexao()
    with con:
        con.execute("UPDATE despesas SET trajeto_id = ? WHERE id = ?", (t["id"], did))
    return did


def ressincronizar_licitacao(lic_id):
    for t in listar_trajetos(lic_id):
        sincronizar_trajeto(t)


def ressincronizar_todos():
    for t in [_trajeto(r) for r in database.conexao().execute("SELECT * FROM trajetos")]:
        sincronizar_trajeto(t)


def resumo_licitacao(lic_id):
    """(linhas, resumo): linhas = [(trajeto, EntradaTrajeto, ResultadoTrajeto, rótulo)]."""
    import licitacoes
    lic = licitacoes.obter(lic_id)
    linhas = []
    for t in listar_trajetos(lic_id):
        e, r = calcular(t)
        linhas.append((t, e, r, rotulo_trajeto(t, lic)))
    return linhas, LC.resumir([(t["finalidade"], rot, r) for t, e, r, rot in linhas])


def dados_ia(lic_id, numeros=None) -> dict:
    """Resumo logístico para a IA e relatórios: só números calculados pelo sistema e dados informados.
    Endereços completos não são enviados (apenas município/UF), nem placas de veículos."""
    linhas, s = resumo_licitacao(lic_id)
    if numeros is None:
        numeros = {r[0]: r[1] for r in database.conexao().execute(
            "SELECT id, numero_item FROM itens WHERE licitacao_id = ?", (lic_id,))}
    trajetos = []
    for t, e, r, rot in linhas:
        _, dest = destino_trajeto(t)
        trajetos.append({
            "finalidade": LC.NOME_FINALIDADE.get(t["finalidade"], t["finalidade"]),
            "modal": LC.NOME_MODAL.get(e.modal, e.modal),
            "origem": origem_trajeto(t)[0], "destino_municipio_uf": " / ".join(
                x for x in ((dest.get("municipio") or "").strip(), (dest.get("uf") or "").strip()) if x),
            "aplicacao": ("item " + str(numeros.get(t.get("item_id"), "?")) if t["escopo"] == "item" else
                          ("lote " + t["lote"] if t["escopo"] == "lote" else "licitação inteira")),
            "fonte_distancia": LC.NOME_FONTE.get(t["fonte_distancia"], t["fonte_distancia"]),
            "distancia_ida_km": e.distancia_ida_km, "tempo_ida_min": e.tempo_ida_min,
            "considera_retorno": e.retorno, "contrato_continuado": e.recorrente,
            "visitas_mes": e.visitas_mes, "meses": e.meses, "viagens": r.n_viagens, "km_total": r.km_total,
            "veiculo": e.veiculo.descricao if e.veiculo else None,
            "consumo_km_l": e.veiculo.consumo_km_l if e.veiculo else None,
            "preco_litro": e.veiculo.preco_litro if e.veiculo else None,
            "profissionais": e.profissionais, "dias_trabalho": e.dias_trabalho, "diarias": e.diarias,
            "custo_por_viagem": r.custo_viagem, "custo_total": r.total,
            "partes_por_viagem": {LC.NOME_PARTE[k]: v for k, v in r.partes.items()},
            "pendencias": r.erros + r.pendencias, "nao_informados": r.nao_informados})
    return {"trajetos": trajetos, "total_logistica": s.total, "km_total": s.km_total, "viagens_total": s.viagens,
            "trajetos_pendentes": s.pendentes, "alternativas_execucao": comparar_execucao(lic_id, s),
            "por_finalidade": {LC.NOME_FINALIDADE.get(k, k): v for k, v in s.por_finalidade.items()},
            "observacao": "Custos logísticos já incluídos na composição de custos (tipos frete/instalação/"
                          "manutenção/deslocamento). Não somar novamente."}


# ==========================================================================
# Dados: alternativas de execução (equipe própria × equipe local × fornecedor)
# ==========================================================================

TIPOS_ALTERNATIVA = (("equipe_local", "Equipe local terceirizada"),
                     ("fornecedor", "Entrega/instalação pelo fornecedor"), ("outra", "Outra alternativa"))
NOME_ALTERNATIVA = dict(TIPOS_ALTERNATIVA)


def listar_alternativas(lic_id) -> list:
    out = []
    for r in database.conexao().execute("SELECT * FROM alternativas_execucao WHERE licitacao_id = ? ORDER BY id",
                                        (lic_id,)):
        d = dict(r)
        d["valor"] = de_db(d["valor"])
        out.append(d)
    return out


def salvar_alternativa(lic_id, d: dict, aid=None) -> int:
    if d.get("tipo") not in NOME_ALTERNATIVA:
        raise ValueError("Escolha o tipo de alternativa.")
    if d.get("valor") is not None and d["valor"] < 0:
        raise ValueError("O valor não pode ser negativo.")
    vals = (d["tipo"], _limpo(d.get("descricao")), para_db(d.get("valor")), _limpo(d.get("prazo")),
            _limpo(d.get("observacoes")))
    con = database.conexao()
    with con:
        if aid:
            con.execute("UPDATE alternativas_execucao SET tipo=?, descricao=?, valor=?, prazo=?, observacoes=?, "
                        "atualizado_em=datetime('now','localtime') WHERE id = ?", vals + (aid,))
        else:
            aid = con.execute("INSERT INTO alternativas_execucao (licitacao_id, tipo, descricao, valor, prazo, "
                              "observacoes) VALUES (?, ?, ?, ?, ?, ?)", (lic_id,) + vals).lastrowid
    database.marcar_analises_desatualizadas(lic_id)
    return aid


def excluir_alternativa(aid):
    con = database.conexao()
    r = con.execute("SELECT licitacao_id FROM alternativas_execucao WHERE id = ?", (aid,)).fetchone()
    with con:
        con.execute("DELETE FROM alternativas_execucao WHERE id = ?", (aid,))
    if r:
        database.marcar_analises_desatualizadas(r[0])


def comparar_execucao(lic_id, resumo=None) -> dict:
    """Equipe própria (trajetos cadastrados) comparada com as alternativas cotadas manualmente.
    Só compara valores informados; o custo da equipe própria é o total dos trajetos completos."""
    if resumo is None:
        resumo = resumo_licitacao(lic_id)[1]
    propria_ok = resumo.trajetos > 0 and resumo.pendentes == 0
    opcoes = [{"alternativa": "Equipe própria (saindo da empresa)", "tipo": "equipe_propria",
               "valor": resumo.total if propria_ok else None,
               "situacao": ("calculado pela Logística" if propria_ok else
                            "sem trajetos cadastrados" if not resumo.trajetos else
                            f"{resumo.pendentes} trajeto(s) pendente(s)"), "prazo": "", "observacoes": ""}]
    for a in listar_alternativas(lic_id):
        opcoes.append({"alternativa": NOME_ALTERNATIVA.get(a["tipo"], a["tipo"]) +
                       (f" — {a['descricao']}" if a["descricao"] else ""), "tipo": a["tipo"], "valor": a["valor"],
                       "situacao": "cotado" if a["valor"] is not None else "não cotado", "prazo": a["prazo"],
                       "observacoes": a["observacoes"][:200]})
    validas = [o for o in opcoes if o["valor"] is not None]
    menor = min(validas, key=lambda o: o["valor"]) if len(validas) >= 2 else None
    conclusao = (f"Menor custo informado: {menor['alternativa']} ({fmt_moeda(menor['valor'])}). Confirme prazo, "
                 "qualidade e responsabilidade técnica antes de decidir; o custo considerado na precificação continua "
                 "sendo o lançado na Composição de custos." if menor else
                 "Comparação indisponível: é preciso ao menos duas alternativas com custo informado.")
    return {"opcoes": opcoes, "menor_custo": menor["alternativa"] if menor else None, "conclusao": conclusao}


def provedor_rotas() -> str:
    return database.obter_config("rotas_provedor", "manual") or "manual"


# ==========================================================================
# Interface: componentes
# ==========================================================================

def _ler(var, nome, erros):
    return E.ler_decimal(var, nome, erros)


class FormEndereco(ttk.Frame):
    """Campos de endereço com busca de CEP (ViaCEP) em segundo plano."""

    def __init__(self, parent, estilo="", **kw):
        super().__init__(parent, style=(estilo + "TFrame") if estilo else "TFrame", **kw)
        self.v = {k: tk.StringVar() for k in CAMPOS_END}
        lab = (estilo + "TLabel") if estilo else "TLabel"
        self._lab = lab
        for c in (1, 3, 5):
            self.columnconfigure(c, weight=1)
        ttk.Label(self, text="CEP", style=lab).grid(row=0, column=0, sticky="w", pady=3)
        cep = ttk.Frame(self, style=(estilo + "TFrame") if estilo else "TFrame")
        cep.grid(row=0, column=1, sticky="w", pady=3)
        ttk.Entry(cep, textvariable=self.v["cep"], width=12).pack(side="left")
        self.bt_cep = ttk.Button(cep, text="Buscar CEP", command=self.buscar_cep)
        self.bt_cep.pack(side="left", padx=6)
        self.lb = ttk.Label(self, text="", style="Suave.TLabel" if not estilo else "SuaveBranco.TLabel")
        self.lb.grid(row=0, column=2, columnspan=4, sticky="w")
        self._e(1, 0, "Logradouro", "logradouro", 40, 3)
        self._e(1, 4, "Número", "numero", 10)
        self._e(2, 0, "Complemento", "complemento", 20)
        self._e(2, 2, "Bairro", "bairro", 22, 3)
        self._e(3, 0, "Município", "municipio", 24)
        self._e(3, 2, "UF", "uf", 4)
        self._e(4, 0, "Latitude", "latitude", 14)
        self._e(4, 2, "Longitude", "longitude", 14)
        ttk.Label(self, style="Suave.TLabel" if not estilo else "SuaveBranco.TLabel",
                  text="Coordenadas opcionais (ex.: -25,4284). Com elas a rota fica mais precisa.").grid(
            row=5, column=0, columnspan=6, sticky="w")

    def _e(self, linha, col, rotulo, chave, largura, span=1):
        ttk.Label(self, text=rotulo, style=self._lab).grid(
            row=linha, column=col, sticky="w", padx=(0, 6), pady=3)
        ttk.Entry(self, textvariable=self.v[chave], width=largura).grid(
            row=linha, column=col + 1, columnspan=span, sticky="we", padx=(0, 12), pady=3)

    def buscar_cep(self):
        cep = self.v["cep"].get()
        self.bt_cep.state(["disabled"])
        self.lb.configure(text="Consultando ViaCEP…")

        def ok(d):
            self.bt_cep.state(["!disabled"])
            for k in ("cep", "logradouro", "bairro", "municipio", "uf"):
                if d.get(k):
                    self.v[k].set(d[k])
            if d.get("complemento") and not self.v["complemento"].get():
                self.v["complemento"].set(d["complemento"])
            self.lb.configure(text="Endereço preenchido pelo CEP. Confira o número.")

        def falha(exc):
            self.bt_cep.state(["!disabled"])
            self.lb.configure(text=str(exc))

        E.em_segundo_plano(self, lambda: rotas.consultar_cep(cep), ok, falha)

    def carregar(self, d: dict):
        for k in CAMPOS_END:
            self.v[k].set(d.get(k) or "" if d else "")

    def dados(self, erros: list) -> dict:
        d = {k: self.v[k].get().strip() for k in CAMPOS_END}
        d["uf"] = d["uf"].upper()
        d["cep"] = rotas.formatar_cep(d["cep"])
        for k in ("latitude", "longitude"):
            d[k] = d[k].replace(",", ".")
        if (d["latitude"] or d["longitude"]) and rotas.coordenadas(d) is None:
            erros.append("Latitude/longitude inválidas (use graus decimais, ex.: -25.4284 e -49.2733).")
        if d["uf"] and len(d["uf"]) != 2:
            erros.append("UF deve ter 2 letras.")
        return d


def _card(pai, coluna, rotulo, valor, cor=None):
    f = tk.Frame(pai, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
    f.grid(row=0, column=coluna, sticky="nsew", padx=(0, 8))
    pai.columnconfigure(coluna, weight=1)
    tk.Label(f, text=rotulo, bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA).pack(anchor="w", padx=10, pady=(6, 0))
    tk.Label(f, text=valor, bg=E.BRANCO, fg=cor or E.TEXTO, font=(E.FONTE, 12, "bold")).pack(anchor="w", padx=10,
                                                                                            pady=(0, 6))


# ==========================================================================
# Janela: Configurações › Dados da empresa
# ==========================================================================

class FormEmitente(ttk.Frame):
    """Cadastro compartilhado pelas configurações e pela logística."""

    def __init__(self, master):
        super().__init__(master, padding=6)
        empresa = obter_empresa()
        self.v = {k: tk.StringVar(self, value=empresa.get(k) or "")
                  for k in CAMPOS_EMITENTE + CAMPOS_COMPLEMENTARES}
        dados = ttk.LabelFrame(self, text="Identificação e contato", padding=10)
        dados.pack(fill="x")
        dados.columnconfigure(1, weight=1)
        dados.columnconfigure(3, weight=1)
        ttk.Label(dados, text="CNPJ").grid(row=0, column=0, sticky="w")
        busca = ttk.Frame(dados)
        busca.grid(row=0, column=1, columnspan=3, sticky="w")
        ttk.Entry(busca, textvariable=self.v["cnpj"], width=20).pack(side="left")
        self.bt_cnpj = ttk.Button(busca, text="Buscar CNPJ", command=self.buscar_cnpj)
        self.bt_cnpj.pack(side="left", padx=6)
        E.campo(dados, 1, 0, "Razão social", self.v["razao_social"], 30, columnspan=3)
        E.campo(dados, 2, 0, "Nome fantasia", self.v["nome_fantasia"], 26, columnspan=3)
        E.campo(dados, 3, 0, "E-mail", self.v["email"], 24)
        E.campo(dados, 3, 2, "Telefone", self.v["telefone"], 14)
        E.campo(dados, 4, 0, "Inscrição estadual", self.v["inscricao_estadual"], 16)
        E.campo(dados, 4, 2, "Inscrição municipal", self.v["inscricao_municipal"], 14)
        E.campo(dados, 5, 0, "Site", self.v["site"], 18)
        E.campo(dados, 5, 2, "CNAE principal", self.v["cnae_fiscal"], 14)
        self.status = ttk.Label(dados, style="Suave.TLabel", wraplength=620, justify="left")
        self.status.grid(row=6, column=0, columnspan=4, sticky="w", pady=(4, 0))
        endereco = ttk.LabelFrame(self, text="Endereço da sede", padding=10)
        endereco.pack(fill="x", pady=(10, 0))
        self.end = FormEndereco(endereco)
        self.end.pack(fill="x")
        self.end.carregar(empresa)

        privacidade = ttk.LabelFrame(self, text="Uso pelo Copiloto", padding=10)
        privacidade.pack(fill="x", pady=(10, 0))
        self.nuvem = tk.BooleanVar(self, value=database.obter_config(AUTORIZACAO_EMITENTE_IA, "0") == "1")
        ttk.Checkbutton(privacidade, variable=self.nuvem,
                        text="Autorizar dados completos do emitente em provedores externos").pack(anchor="w")
        ttk.Label(privacidade, style="Suave.TLabel", wraplength=620, justify="left", text=(
            "Sem essa autorização, somente município e UF são enviados para fora do computador. "
            "Um provedor local pode usar o cadastro completo. A IA em nuvem também exige a autorização geral."
        )).pack(anchor="w", pady=(3, 0))

    def buscar_cnpj(self):
        try:
            cnpj = rotas.normalizar_cnpj(self.v["cnpj"].get())
        except ValueError as exc:
            self.status.configure(text=str(exc))
            return
        campos = {**self.v, **self.end.v}
        antes = {k: v.get() for k, v in campos.items()}
        self.bt_cnpj.state(["disabled"])
        self.status.configure(text="Consultando BrasilAPI…")

        def ok(dados):
            self.bt_cnpj.state(["!disabled"])
            if self.v["cnpj"].get() != antes["cnpj"]:
                self.status.configure(text="O CNPJ mudou durante a busca. Consulte novamente.")
                return
            for chave, valor in dados.items():
                if chave in campos and valor and campos[chave].get() == antes[chave]:
                    campos[chave].set(valor)
            self.status.configure(text="Dados encontrados. Confira o cadastro antes de salvar.")

        def falha(exc):
            self.bt_cnpj.state(["!disabled"])
            self.status.configure(text=str(exc))

        E.em_segundo_plano(self, lambda: rotas.consultar_cnpj(cnpj), ok, falha)

    def salvar(self):
        erros = []
        d = {k: v.get().strip() for k, v in self.v.items()}
        d.update(self.end.dados(erros))
        anterior = obter_empresa()
        if d["cnpj"] and d["cnpj"] != anterior.get("cnpj"):
            try:
                d["cnpj"] = rotas.normalizar_cnpj(d["cnpj"])
            except ValueError as exc:
                erros.append(str(exc))
        email = d["email"]
        if email and email != anterior.get("email"):
            nome, _, dominio = email.partition("@")
            if not nome or "." not in dominio or "@" in dominio or any(c.isspace() for c in email):
                erros.append("Informe um e-mail válido.")
        if d["cep"] and d["cep"] != anterior.get("cep") and len(rotas.limpar_cep(d["cep"])) != 8:
            erros.append("O CEP deve ter 8 dígitos.")
        if erros:
            E.erro(self, "\n".join(erros))
            return False
        d[AUTORIZACAO_EMITENTE_IA] = self.nuvem.get()
        salvar_empresa(d)
        self.status.configure(text="Dados do emitente salvos.")
        return True


class DialogoPrimeiroEmitente(E.Dialogo):
    """Cadastro inicial com as mesmas consultas da aba Emitente."""

    def __init__(self, master):
        super().__init__(master, "Configuração inicial — Emitente", 850, 610)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        ttk.Label(self, text="Cadastre os dados da empresa para usar nas cotações e nos relatórios.",
                  style="Titulo.TLabel", wraplength=720).grid(
            row=0, column=0, sticky="w", padx=16, pady=(12, 8))
        quadro = E.QuadroRolavel(self)
        quadro.grid(row=1, column=0, sticky="nsew", padx=16)
        self.emitente = FormEmitente(quadro.interior)
        self.emitente.pack(fill="x")
        rodape = ttk.Frame(self, padding=(16, 8))
        rodape.grid(row=2, column=0, sticky="ew")
        ttk.Button(rodape, text="Salvar emitente", style="Accent.TButton",
                   command=self.salvar).pack(side="right")
        ttk.Button(rodape, text="Configurar depois", command=self.destroy).pack(side="right", padx=8)
        self.mostrar()

    def salvar(self):
        if not self.emitente.v["razao_social"].get().strip() or not self.emitente.v["cnpj"].get().strip():
            E.erro(self, "Informe a razão social e o CNPJ para concluir o cadastro.")
            return
        if self.emitente.salvar():
            self.destroy()


def emitente_configurado():
    empresa = obter_empresa()
    return all(str(empresa.get(campo) or "").strip() for campo in ("cnpj", "razao_social"))


def solicitar_primeiro_emitente(master):
    if not emitente_configurado():
        return DialogoPrimeiroEmitente(master)
    return None


class JanelaEmpresa(E.Dialogo):
    def __init__(self, master, ao_alterar=None, aba=0):
        super().__init__(master, "Dados da empresa", 940, 660)
        self.ao_alterar = ao_alterar
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=12, pady=12)

        # --- Empresa
        q = E.QuadroRolavel(nb)
        nb.add(q, text="  Empresa  ")
        self.emitente = FormEmitente(q.interior)
        self.emitente.pack(fill="x")
        ttk.Button(q.interior, text="Salvar dados da empresa", style="Accent.TButton",
                   command=self.salvar).pack(anchor="e", pady=(8, 0))

        # --- Tributos e capital de giro
        q = E.QuadroRolavel(nb)
        nb.add(q, text="  Tributos e capital de giro  ")
        t = q.interior
        t.columnconfigure(1, weight=1)
        fin = dados_financeiros_empresa()
        self.fv = {"regime_tributario": tk.StringVar(value=fin["regime_tributario"]),
                   "tributos_validados_em": tk.StringVar(value=fin["tributos_validados_em"]),
                   "observacoes_tributarias": tk.StringVar(value=fin["observacoes_tributarias"]),
                   "capital_giro_disponivel": tk.StringVar(value=para_campo(fin["capital_giro_disponivel"])
                                                           if fin["capital_giro_disponivel"] is not None else ""),
                   "taxa_financeira_mensal": tk.StringVar(value=para_campo(fin["taxa_financeira_mensal"])
                                                          if fin["taxa_financeira_mensal"] is not None else "")}
        self.f_validados = tk.BooleanVar(value=fin["tributos_validados"])
        ttk.Label(t, text="Regime tributário").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(t, textvariable=self.fv["regime_tributario"], values=REGIMES, width=24).grid(
            row=0, column=1, sticky="w", pady=4)
        ttk.Checkbutton(t, text="Parâmetros tributários (alíquotas dos itens e tributos lançados) validados pela "
                                "contabilidade", variable=self.f_validados).grid(row=1, column=0, columnspan=2,
                                                                                 sticky="w", pady=4)
        E.campo(t, 2, 0, "Validado em / por", self.fv["tributos_validados_em"], 30, sticky="w")
        E.campo(t, 3, 0, "Observações tributárias", self.fv["observacoes_tributarias"], 60, sticky="we")
        E.campo(t, 4, 0, "Capital de giro disponível (R$)", self.fv["capital_giro_disponivel"], 16, sticky="w")
        E.campo(t, 5, 0, "Custo financeiro do capital (% ao mês)", self.fv["taxa_financeira_mensal"], 8, sticky="w")
        ttk.Label(t, style="Suave.TLabel", wraplength=860, justify="left", text=(
            "Nada aqui é preenchido automaticamente. Sem a validação da contabilidade, o relatório sinaliza a "
            "necessidade de validar ICMS, DIFAL, ICMS-ST e ISS. O capital de giro disponível é comparado com o "
            "desembolso estimado antes do recebimento; a taxa mensal (opcional) permite estimar o custo de atrasos "
            "de pagamento do órgão.")).grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Button(t, text="Salvar tributos e capital", style="Accent.TButton", command=self._salvar_fin).grid(
            row=7, column=1, sticky="e", pady=(14, 0))

        # --- Locais de saída
        g = ttk.Frame(nb, padding=12)
        nb.add(g, text="  Locais de saída  ")
        g.columnconfigure(0, weight=1)
        g.rowconfigure(1, weight=1)
        ttk.Label(g, text="Depósitos, filiais e fornecedores de onde os deslocamentos podem partir.",
                  style="Suave.TLabel").grid(row=0, column=0, sticky="w")
        q, self.tv = E.tabela_com_rolagem(g, [("nome", "Nome", 220, "w"), ("tipo", "Tipo", 100, "w"),
                                              ("mun", "Município/UF", 180, "w"), ("end", "Endereço", 300, "w"),
                                              ("ativo", "Ativo", 60, "center")], 6)
        q.grid(row=1, column=0, sticky="nsew", pady=6)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._sel_local())
        fl = ttk.LabelFrame(g, text="Local", padding=10)
        fl.grid(row=2, column=0, sticky="we")
        fl.columnconfigure(1, weight=1)
        self.lv = {"nome": tk.StringVar(), "tipo": tk.StringVar(value=NOME_TIPO_LOCAL["deposito"])}
        self.l_ativo = tk.BooleanVar(value=True)
        E.campo(fl, 0, 0, "Nome *", self.lv["nome"], 30, sticky="w")
        ttk.Combobox(fl, textvariable=self.lv["tipo"], values=[n for _, n in TIPOS_LOCAL], state="readonly",
                     width=14).grid(row=0, column=2, sticky="w")
        ttk.Checkbutton(fl, text="Ativo", variable=self.l_ativo).grid(row=0, column=3, sticky="w", padx=10)
        self.l_end = FormEndereco(fl)
        self.l_end.grid(row=1, column=0, columnspan=4, sticky="we")
        bl = ttk.Frame(g)
        bl.grid(row=3, column=0, sticky="e", pady=(8, 0))
        ttk.Button(bl, text="Novo", command=self._novo_local).pack(side="left", padx=4)
        ttk.Button(bl, text="Salvar local", style="Accent.TButton", command=self._salvar_local).pack(side="left")
        self.local_id = None
        self._recarregar_locais()

        # --- Rotas e mapas
        h = ttk.Frame(nb, padding=16)
        nb.add(h, text="  Rotas e mapas  ")
        h.columnconfigure(1, weight=1)
        ttk.Label(h, text="Serviço para calcular a distância RODOVIÁRIA, o tempo e os pedágios",
                  style="Titulo.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        self.prov = tk.StringVar(value=provedor_rotas())
        for i, (k, n) in enumerate(rotas.PROVEDORES):
            ttk.Radiobutton(h, text=n, value=k, variable=self.prov).grid(row=1 + i, column=0, columnspan=3, sticky="w")
        self.chaves = {}
        linha = 5
        for prov, rot in (("google", "Chave da API Google Maps (Routes API)"),
                          ("ors", "Chave da API OpenRouteService")):
            nome = rotas.SEGREDO[prov]
            ttk.Label(h, text=rot).grid(row=linha, column=0, sticky="w", pady=(10, 2))
            var = tk.StringVar()
            ttk.Entry(h, textvariable=var, show="•", width=50).grid(row=linha, column=1, sticky="we", pady=(10, 2))
            ttk.Label(h, text=f"Situação: {segredos.origem(nome)}", style="Suave.TLabel").grid(
                row=linha + 1, column=1, sticky="w")
            self.chaves[nome] = var
            linha += 2
        ttk.Label(h, style="Suave.TLabel", wraplength=860, justify="left", text=(
            "As chaves ficam no armazenamento protegido do Windows (DPAPI) do seu usuário — nunca no banco, no código "
            "ou em logs. Deixe em branco para manter a chave atual. Somente os endereços/coordenadas de origem e destino "
            "são enviados ao serviço. O Google Maps informa pedágios quando disponíveis; o OpenRouteService não informa "
            "pedágios. Sem serviço, digite a distância rodoviária (nunca use a distância em linha reta).")).grid(
            row=linha, column=0, columnspan=3, sticky="w", pady=(12, 0))
        bh = ttk.Frame(h)
        bh.grid(row=linha + 1, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(bh, text="Remover chaves salvas", style="Perigo.TButton", command=self._remover_chaves).pack(
            side="left", padx=6)
        ttk.Button(bh, text="Salvar configuração de rotas", style="Accent.TButton", command=self._salvar_rotas).pack(
            side="left")
        nb.select(aba)
        self.mostrar()

    def _salvar_fin(self):
        erros = []
        d = {k: self.fv[k].get().strip() for k in ("regime_tributario", "tributos_validados_em",
                                                    "observacoes_tributarias")}
        d["capital_giro_disponivel"] = _ler(self.fv["capital_giro_disponivel"], "Capital de giro disponível", erros)
        d["taxa_financeira_mensal"] = _ler(self.fv["taxa_financeira_mensal"], "Custo financeiro mensal", erros)
        d["tributos_validados"] = self.f_validados.get()
        for k in ("capital_giro_disponivel", "taxa_financeira_mensal"):
            if d[k] is not None and d[k] < 0:
                erros.append("Valores não podem ser negativos.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        salvar_financeiros_empresa(d)
        E.info(self, "Tributos e capital de giro salvos. As análises salvas foram marcadas como desatualizadas.")
        if self.ao_alterar:
            self.ao_alterar()

    def salvar(self):
        if self.emitente.salvar():
            E.info(self, "Dados da empresa salvos. O endereço da sede é a origem padrão dos deslocamentos.")
            if self.ao_alterar:
                self.ao_alterar()

    def _recarregar_locais(self):
        self.tv.delete(*self.tv.get_children())
        for n, l in enumerate(listar_locais()):
            self.tv.insert("", "end", iid=str(l["id"]), tags=("par" if n % 2 == 0 else "impar",), values=(
                l["nome"], NOME_TIPO_LOCAL.get(l["tipo"], l["tipo"]),
                " / ".join(x for x in (l["municipio"], l["uf"]) if x),
                ", ".join(x for x in (l["logradouro"], l["numero"], l["bairro"]) if x), "Sim" if l["ativo"] else "Não"))

    def _sel_local(self):
        s = self.tv.selection()
        if not s:
            return
        l = obter_local(int(s[0]))
        self.local_id = l["id"]
        self.lv["nome"].set(l["nome"])
        self.lv["tipo"].set(NOME_TIPO_LOCAL.get(l["tipo"], NOME_TIPO_LOCAL["outro"]))
        self.l_ativo.set(bool(l["ativo"]))
        self.l_end.carregar(l)

    def _novo_local(self):
        self.local_id = None
        self.tv.selection_remove(*self.tv.selection())
        self.lv["nome"].set("")
        self.lv["tipo"].set(NOME_TIPO_LOCAL["deposito"])
        self.l_ativo.set(True)
        self.l_end.carregar({})

    def _salvar_local(self):
        erros = []
        d = self.l_end.dados(erros)
        d.update(nome=self.lv["nome"].get(), ativo=self.l_ativo.get(),
                 tipo={v: k for k, v in TIPOS_LOCAL}.get(self.lv["tipo"].get(), "outro"))
        if erros:
            E.erro(self, "\n".join(erros))
            return
        try:
            self.local_id = salvar_local(d, self.local_id)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self._recarregar_locais()
        self.tv.selection_set(str(self.local_id))
        if self.ao_alterar:
            self.ao_alterar()

    def _salvar_rotas(self):
        database.salvar_config("rotas_provedor", self.prov.get())
        for nome, var in self.chaves.items():
            if var.get().strip():
                try:
                    segredos.salvar(nome, var.get().strip())
                except segredos.ErroSegredo as exc:
                    E.erro(self, str(exc))
                    return
                var.set("")
        E.info(self, f"Serviço de rotas: {rotas.NOME_PROVEDOR[self.prov.get()]}.")

    def _remover_chaves(self):
        if E.confirmar(self, "Remover chaves", "Remover as chaves de mapas salvas neste computador?"):
            for nome in self.chaves:
                segredos.salvar(nome, "")
            E.info(self, "Chaves removidas (variáveis de ambiente, se existirem, continuam valendo).")


# ==========================================================================
# Janela: Configurações › Veículos
# ==========================================================================

class FormVeiculos(ttk.Frame):
    """Cadastro de veículos: aba Configurações › Veículos e janela avulsa aberta pela Logística."""
    COLS = [("desc", "Descrição", 200, "w"), ("placa", "Placa", 85, "center"), ("tipo", "Tipo", 110, "w"),
            ("comb", "Combustível", 100, "w"), ("cons", "Consumo km/l", 100, "e"), ("preco", "R$/litro", 85, "e"),
            ("man", "Manutenção/km", 105, "e"), ("dep", "Depreciação/km", 110, "e"), ("out", "Outros/km", 85, "e"),
            ("custo", "Custo/km total", 110, "e"), ("ativo", "Ativo", 55, "center")]

    def __init__(self, master, ao_alterar=None, *, botao_salvar=True):
        super().__init__(master)
        self.ao_alterar, self.vid = ao_alterar, None
        c = self
        c.columnconfigure(0, weight=1)
        c.rowconfigure(1, weight=1)
        ttk.Label(c, text="Veículos usados nos deslocamentos", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        q, self.tv = E.tabela_com_rolagem(c, self.COLS, 9)
        q.grid(row=1, column=0, sticky="nsew", pady=8)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self._sel())
        f = ttk.LabelFrame(c, text="Veículo", padding=10)
        f.grid(row=2, column=0, sticky="we")
        self.v = {k: tk.StringVar() for k in ("descricao", "placa", "tipo", "combustivel") + DEC_VEICULO}
        self.ativo = tk.BooleanVar(value=True)
        E.campo(f, 0, 0, "Descrição *", self.v["descricao"], 26, sticky="w")
        E.campo(f, 0, 2, "Placa", self.v["placa"], 10, sticky="w")
        ttk.Label(f, text="Tipo").grid(row=0, column=4, sticky="w")
        ttk.Combobox(f, textvariable=self.v["tipo"], width=14, values=(
            "Carro", "Utilitário", "Van", "Caminhonete", "Caminhão", "Moto")).grid(row=0, column=5, sticky="w")
        ttk.Label(f, text="Combustível").grid(row=1, column=0, sticky="w")
        ttk.Combobox(f, textvariable=self.v["combustivel"], width=14, values=(
            "Gasolina", "Etanol", "Diesel", "Flex", "GNV", "Elétrico")).grid(row=1, column=1, sticky="w", pady=4)
        E.campo(f, 1, 2, "Consumo (km/l)", self.v["consumo_km_l"], 10, sticky="w")
        E.campo(f, 1, 4, "Preço do litro (R$)", self.v["preco_litro"], 10, sticky="w")
        E.campo(f, 2, 0, "Manutenção/desgaste por km (R$)", self.v["manutencao_km"], 10, sticky="w")
        E.campo(f, 2, 2, "Depreciação por km (R$)", self.v["depreciacao_km"], 10, sticky="w")
        E.campo(f, 2, 4, "Outros custos por km (R$)", self.v["outros_km"], 10, sticky="w")
        ttk.Checkbutton(f, text="Ativo", variable=self.ativo).grid(row=3, column=0, sticky="w")
        ttk.Label(f, style="Suave.TLabel", text=(
            "Nenhum valor é preenchido automaticamente. Ao alterar o preço do combustível, os trajetos que usam o "
            "veículo são recalculados.")).grid(row=3, column=1, columnspan=5, sticky="w")
        b = ttk.Frame(c)
        b.grid(row=3, column=0, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Novo veículo", command=self.limpar).pack(side="left", padx=4)
        if botao_salvar:          # na aba de Configurações, o Salvar fica na barra fixa da janela
            ttk.Button(b, text="Salvar veículo", style="Accent.TButton", command=self.salvar).pack(side="left")
        self.recarregar()

    def recarregar(self):
        self.tv.delete(*self.tv.get_children())
        for n, v in enumerate(listar_veiculos()):
            km = None
            if v["consumo_km_l"] and v["preco_litro"] is not None:
                km = v["preco_litro"] / v["consumo_km_l"] + sum(
                    (v[k] or Decimal(0) for k in ("manutencao_km", "depreciacao_km", "outros_km")), Decimal(0))
            self.tv.insert("", "end", iid=str(v["id"]), tags=("par" if n % 2 == 0 else "impar",), values=(
                v["descricao"], v["placa"], v["tipo"], v["combustivel"], fmt_numero(v["consumo_km_l"], 2, "—"),
                fmt_moeda(v["preco_litro"]), fmt_moeda(v["manutencao_km"]), fmt_moeda(v["depreciacao_km"]),
                fmt_moeda(v["outros_km"]), fmt_moeda(km) if km is not None else "pendente",
                "Sim" if v["ativo"] else "Não"))

    def _sel(self):
        s = self.tv.selection()
        if not s:
            return
        v = obter_veiculo(int(s[0]))
        self.vid = v["id"]
        for k in ("descricao", "placa", "tipo", "combustivel"):
            self.v[k].set(v[k] or "")
        for k in DEC_VEICULO:
            self.v[k].set(para_campo(v[k], 4 if k.endswith("_km") else 2))
        self.ativo.set(bool(v["ativo"]))

    def limpar(self):
        self.vid = None
        self.tv.selection_remove(*self.tv.selection())
        for var in self.v.values():
            var.set("")
        self.ativo.set(True)

    def salvar(self):
        erros = []
        d = {k: self.v[k].get() for k in ("descricao", "placa", "tipo", "combustivel")}
        nomes = {"consumo_km_l": "Consumo", "preco_litro": "Preço do litro", "manutencao_km": "Manutenção por km",
                 "depreciacao_km": "Depreciação por km", "outros_km": "Outros custos por km"}
        for k in DEC_VEICULO:
            d[k] = _ler(self.v[k], nomes[k], erros)
        d["ativo"] = self.ativo.get()
        erros += validar_veiculo(d) if not erros else []
        if erros:
            E.erro(self, "\n".join(erros))
            return False
        n = uso_veiculo(self.vid) if self.vid else 0
        self.vid = salvar_veiculo(d, self.vid)
        self.recarregar()
        self.tv.selection_set(str(self.vid))
        if n:
            E.info(self, f"Veículo salvo. {n} trajeto(s) que usam este veículo foram recalculados; as análises "
                         "das licitações afetadas ficaram desatualizadas.")
        if self.ao_alterar:
            self.ao_alterar()
        return True


class JanelaVeiculos(E.Dialogo):
    """Janela avulsa (botão "Veículos…" da Logística) com o mesmo cadastro da aba Configurações › Veículos."""

    def __init__(self, master, ao_alterar=None):
        super().__init__(master, "Veículos", 1160, 640)
        self.form = FormVeiculos(self, ao_alterar)
        self.form.configure(padding=14)
        self.form.pack(fill="both", expand=True)
        self.tv = self.form.tv
        self.mostrar()


# ==========================================================================
# Diálogo: destino específico (item/lote)
# ==========================================================================

class DialogoDestino(E.Dialogo):
    def __init__(self, master, lic_id, itens, did=None, ao_salvar=None):
        super().__init__(master, "Endereço de destino", 820, 470)
        self.lic_id, self.did, self.ao_salvar = lic_id, did, ao_salvar
        self.rot_item = {f"Item {it['numero_item']} — {it['descricao'][:50]}": it["id"] for it in itens}
        lotes = sorted({(it.get("lote") or "").strip() for it in itens if (it.get("lote") or "").strip()})
        q = E.QuadroRolavel(self)
        q.pack(fill="both", expand=True)
        c = q.interior
        c.columnconfigure(1, weight=1)
        self.nome, self.item, self.lote = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.escopo = tk.StringVar(value="item" if itens else "licitacao")
        E.campo(c, 0, 0, "Nome do destino *", self.nome, 40, sticky="w", columnspan=3)
        a = ttk.LabelFrame(c, text="Vale para", padding=8)
        a.grid(row=1, column=0, columnspan=4, sticky="we", pady=6)
        ttk.Radiobutton(a, text="Item", value="item", variable=self.escopo).grid(row=0, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.item, values=list(self.rot_item), state="readonly", width=56).grid(
            row=0, column=1, sticky="w", padx=8)
        ttk.Radiobutton(a, text="Lote", value="lote", variable=self.escopo).grid(row=1, column=0, sticky="w")
        ttk.Combobox(a, textvariable=self.lote, values=lotes, width=16).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Radiobutton(a, text="Licitação inteira", value="licitacao", variable=self.escopo).grid(
            row=2, column=0, columnspan=2, sticky="w")
        self.end = FormEndereco(c)
        self.end.grid(row=2, column=0, columnspan=4, sticky="we", pady=6)
        b = ttk.Frame(c)
        b.grid(row=3, column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        ttk.Button(b, text="Salvar destino", style="Accent.TButton", command=self.salvar).pack(side="left")
        if did:
            d = obter_destino(did)
            self.nome.set(d["nome"])
            self.escopo.set(d["escopo"])
            self.item.set(next((k for k, v in self.rot_item.items() if v == d["item_id"]), ""))
            self.lote.set(d["lote"])
            self.end.carregar(d)
        self.mostrar()

    def salvar(self):
        erros = []
        d = self.end.dados(erros)
        d.update(nome=self.nome.get(), escopo=self.escopo.get(), item_id=self.rot_item.get(self.item.get()),
                 lote=self.lote.get())
        if not erros:
            try:
                did = salvar_destino(self.lic_id, d, self.did)
            except ValueError as exc:
                erros.append(str(exc))
        if erros:
            E.erro(self, "\n".join(erros))
            return
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar(did)


# ==========================================================================
# Diálogo: trajeto
# ==========================================================================

class DialogoTrajeto(E.Dialogo):
    NUM = (("distancia_ida_km", "Distância de ida (km)"), ("tempo_ida_min", "Tempo de ida (min)"),
           ("viagens", "Quantidade de viagens"), ("visitas_mes", "Visitas por mês"), ("meses", "Meses de vigência"),
           ("profissionais", "Profissionais"), ("horas_equipe", "Horas na estrada/viagem"),
           ("custo_hora", "Custo hora/pessoa (R$)"), ("dias_trabalho", "Dias de trabalho/viagem"),
           ("diarias", "Diárias hospedagem/viagem"), ("valor_diaria", "Valor da diária (R$)"),
           ("alimentacao_dia", "Alimentação dia/pessoa (R$)"), ("pedagio_ida", "Pedágios na ida (R$)"),
           ("estacionamento", "Estacionamento/viagem (R$)"), ("outros", "Outros custos/viagem (R$)"),
           ("passagem_valor", "Passagem ida+volta/pessoa (R$)"), ("locacao_veiculo", "Locação veículo/viagem (R$)"),
           ("transporte_local", "Transporte local/viagem (R$)"), ("frete_transportadora", "Frete transportadora/viagem (R$)"),
           ("seguro_carga", "Seguro de carga/viagem (R$)"), ("carga_descarga", "Carga e descarga/viagem (R$)"))

    def __init__(self, master, lic_id, itens, tid=None, ao_salvar=None):
        super().__init__(master, "Trajeto de deslocamento", 1240, 800)
        import licitacoes
        self.lic_id, self.itens, self.tid, self.ao_salvar = lic_id, itens, tid, ao_salvar
        self.lic = licitacoes.obter(lic_id)
        atual = obter_trajeto(tid) if tid else None
        self.manual = dict(atual["rateio_manual"]) if atual else {}
        self.fonte = atual["fonte_distancia"] if atual else "manual"

        self.rot_origem = {"Sede da empresa": None}
        for l in listar_locais():
            if l["ativo"] or (atual and atual["origem_local_id"] == l["id"]):
                self.rot_origem[f"{l['nome']} ({NOME_TIPO_LOCAL.get(l['tipo'], l['tipo'])})"] = l["id"]
        self.rot_destino = {"Local de entrega da licitação": ("entrega", None),
                            "Local de execução da licitação": ("execucao", None)}
        for d in listar_destinos(lic_id):
            self.rot_destino[f"Destino: {d['nome']}"] = ("destino", d["id"])
        self.rot_veic = {"(sem veículo)": None}
        for v in listar_veiculos():
            if v["ativo"] or (atual and atual["veiculo_id"] == v["id"]):
                self.rot_veic[v["descricao"] + (f" — {v['placa']}" if v["placa"] else "")] = v["id"]
        self.tipos = [t for t in despesas.listar_tipos() if t.ativo or (atual and t.id == atual["tipo_despesa_id"])]
        self.rot_tipo = {f"{t.codigo} — {t.descricao}": t.id for t in self.tipos}
        self.rot_item = {f"Item {it['numero_item']} — {it['descricao'][:50]}": it["id"] for it in itens}
        self.lotes = sorted({(it.get("lote") or "").strip() for it in itens if (it.get("lote") or "").strip()})
        self.rot_fin = {n: k for k, n in LC.FINALIDADES}

        self.v = {k: tk.StringVar() for k, _ in self.NUM}
        self.rot_modal = {n: k for k, n in LC.MODAIS}
        for k in ("finalidade", "origem", "destino", "veiculo", "tipo", "item", "lote", "rateio", "observacoes", "modal"):
            self.v[k] = tk.StringVar()
        self.retorno, self.recorrente = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
        self.escopo = tk.StringVar(value="licitacao")

        corpo = ttk.Frame(self, padding=(12, 12, 12, 0))
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=5)
        corpo.columnconfigure(1, weight=3)
        corpo.rowconfigure(0, weight=1)
        qr = E.QuadroRolavel(corpo, fundo=E.BRANCO)
        qr.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        f = qr.interior
        f.columnconfigure(0, weight=1)

        def combo(linha, col, rot, chave, valores, largura=36, span=1, livre=False):
            ttk.Label(g(), text=rot, style="Branco.TLabel").grid(row=linha, column=col, sticky="w", pady=3, padx=(0, 6))
            cb = ttk.Combobox(g(), textvariable=self.v[chave], values=list(valores), width=largura,
                              state="normal" if livre else "readonly")
            cb.grid(row=linha, column=col + 1, columnspan=span, sticky="w", pady=3)
            cb.bind("<<ComboboxSelected>>", lambda e: self._mudou())
            return cb

        def num(linha, col, chave):
            rot = dict(self.NUM)[chave]
            ttk.Label(g(), text=rot, style="Branco.TLabel").grid(row=linha, column=col, sticky="w", pady=3, padx=(0, 6))
            ent = ttk.Entry(g(), textvariable=self.v[chave], width=9)
            ent.grid(row=linha, column=col + 1, sticky="w", pady=3, padx=(0, 10))
            return ent

        def secao(linha, texto):
            ttk.Label(f, text=texto, style="Branco.TLabel", foreground=E.AZUL_PETROLEO, font=E.F_NEGRITO).grid(
                row=2 * linha, column=0, sticky="w", pady=(12, 2))
            self._sec = ttk.Frame(f, style="Branco.TFrame")
            self._sec.grid(row=2 * linha + 1, column=0, sticky="we")

        def g():
            return self._sec

        secao(0, "Deslocamento")
        combo(1, 0, "Finalidade", "finalidade", self.rot_fin, 30)
        combo(2, 0, "Modal", "modal", self.rot_modal, 40, 3)
        combo(3, 0, "Origem", "origem", self.rot_origem, 40, 3)
        combo(4, 0, "Destino", "destino", self.rot_destino, 40, 3)
        combo(5, 0, "Veículo", "veiculo", self.rot_veic, 40, 3)

        secao(5, "Distância rodoviária")
        num(6, 0, "distancia_ida_km")
        num(6, 2, "tempo_ida_min")
        lr = ttk.Frame(g(), style="Branco.TFrame")
        lr.grid(row=7, column=0, columnspan=4, sticky="we")
        self.bt_rota = ttk.Button(lr, text="Calcular rota", style="Contorno.TButton", command=self.calcular_rota)
        self.bt_rota.pack(side="left")
        self.lb_rota = ttk.Label(lr, text="", style="SuaveBranco.TLabel", wraplength=400, justify="left")
        self.lb_rota.pack(side="left", padx=10)
        ttk.Checkbutton(g(), text="Considerar retorno (ida e volta)", variable=self.retorno,
                        command=self._mudou).grid(row=8, column=0, columnspan=2, sticky="w", pady=3)

        secao(9, "Viagens")
        ttk.Checkbutton(g(), text="Contrato continuado (visitas recorrentes ao longo da vigência)",
                        variable=self.recorrente, command=self._mudou).grid(row=10, column=0, columnspan=4, sticky="w")
        self.e_viagens = num(11, 0, "viagens")
        self.e_visitas = num(12, 0, "visitas_mes")
        self.e_meses = num(12, 2, "meses")

        secao(13, "Equipe")
        num(14, 0, "profissionais")
        num(14, 2, "custo_hora")
        num(15, 0, "horas_equipe")
        ttk.Label(g(), text="vazio = tempo da rota", style="SuaveBranco.TLabel").grid(row=15, column=2, sticky="w")
        num(16, 0, "dias_trabalho")
        num(16, 2, "alimentacao_dia")
        num(17, 0, "diarias")
        num(17, 2, "valor_diaria")

        secao(18, "Outros custos")
        num(19, 0, "pedagio_ida")
        num(19, 2, "estacionamento")
        num(20, 0, "outros")
        num(20, 2, "seguro_carga")
        num(21, 0, "carga_descarga")
        ttk.Label(g(), text="Modal aéreo", style="SuaveBranco.TLabel").grid(row=22, column=0, sticky="w", pady=(8, 0))
        num(23, 0, "passagem_valor")
        num(23, 2, "locacao_veiculo")
        num(24, 0, "transporte_local")
        ttk.Label(g(), text="Transportadora", style="SuaveBranco.TLabel").grid(row=25, column=0, sticky="w", pady=(8, 0))
        num(26, 0, "frete_transportadora")

        secao(27, "Lançamento na Composição de custos")
        combo(28, 0, "Tipo de despesa", "tipo", self.rot_tipo, 40, 3)
        esc = ttk.Frame(g(), style="Branco.TFrame")
        esc.grid(row=29, column=0, columnspan=4, sticky="we")
        ttk.Radiobutton(esc, text="Item", value="item", variable=self.escopo, style="Branco.TRadiobutton",
                        command=self._mudou).grid(row=0, column=0, sticky="w")
        ttk.Combobox(esc, textvariable=self.v["item"], values=list(self.rot_item), state="readonly", width=44).grid(
            row=0, column=1, sticky="w", padx=6, pady=2)
        ttk.Radiobutton(esc, text="Lote", value="lote", variable=self.escopo, style="Branco.TRadiobutton",
                        command=self._mudou).grid(row=1, column=0, sticky="w")
        ttk.Combobox(esc, textvariable=self.v["lote"], values=self.lotes, width=14).grid(row=1, column=1, sticky="w",
                                                                                        padx=6, pady=2)
        ttk.Radiobutton(esc, text="Licitação inteira (viagem compartilhada, rateada sem duplicar)", value="licitacao",
                        variable=self.escopo, style="Branco.TRadiobutton", command=self._mudou).grid(
            row=2, column=0, columnspan=2, sticky="w")
        combo(30, 0, "Rateio entre os itens", "rateio", [n for _, n in RATEIOS], 36, 2)
        ttk.Button(g(), text="Distribuição manual…", command=self._manual).grid(row=30, column=3, sticky="w")
        E.campo(g(), 31, 0, "Observações", self.v["observacoes"], 40, estilo_fundo="Branco.", sticky="we", columnspan=3)

        # painel de resultado
        lado = tk.Frame(corpo, bg=E.BRANCO, highlightbackground=E.BORDA, highlightthickness=1)
        lado.grid(row=0, column=1, sticky="nsew")
        tk.Label(lado, text="Custo calculado", bg=E.BRANCO, fg=E.AZUL_PETROLEO, font=E.F_TITULO).pack(
            anchor="w", padx=14, pady=(12, 4))
        self.lb_total = tk.Label(lado, text="", bg=E.BRANCO, fg=E.TEXTO, font=(E.FONTE, 20, "bold"))
        self.lb_total.pack(anchor="w", padx=14)
        self.lb_sub = tk.Label(lado, text="", bg=E.BRANCO, fg=E.TEXTO_SUAVE, font=E.F_PEQUENA, justify="left")
        self.lb_sub.pack(anchor="w", padx=14, pady=(0, 8))
        self.txt = tk.Text(lado, wrap="word", font=E.F_NORMAL, bg=E.BRANCO, relief="flat", padx=14, pady=6,
                           height=24, width=40)
        self.txt.pack(fill="both", expand=True)
        for tag, cor in (("pend", E.LARANJA), ("erro", E.NEGATIVO), ("suave", E.TEXTO_SUAVE), ("tit", E.AZUL_PETROLEO)):
            self.txt.tag_configure(tag, foreground=cor)
        self.txt.tag_configure("tit", font=E.F_NEGRITO)
        self.txt.tag_configure("dir", tabs=("300", "right"))

        bot = ttk.Frame(self, padding=12)
        bot.pack(fill="x")
        ttk.Label(bot, style="Suave.TLabel", text="Use sempre a distância rodoviária. Campos vazios não são "
                  "inventados: o trajeto fica pendente até ser completado.").pack(side="left")
        ttk.Button(bot, text="Salvar trajeto", style="Accent.TButton", command=self.salvar).pack(side="right")
        ttk.Button(bot, text="Cancelar", command=self.destroy).pack(side="right", padx=6)

        for k, _ in self.NUM:
            self.v[k].trace_add("write", lambda *a: self._mudou())
        self._carregar(atual)
        self._mudou()
        self.mostrar()

    # ------------------------------------------------------------------
    def _carregar(self, t):
        inv = lambda d, val: next((k for k, v in d.items() if v == val), "")  # noqa: E731
        self.v["modal"].set(LC.NOME_MODAL.get((t or {}).get("modal") or "rodoviario"))
        if not t:
            self.v["finalidade"].set(LC.NOME_FINALIDADE["entrega"])
            self.v["origem"].set("Sede da empresa")
            self.v["destino"].set("Local de entrega da licitação")
            ativos = [k for k, v in self.rot_veic.items() if v]
            self.v["veiculo"].set(ativos[0] if len(ativos) == 1 else "(sem veículo)")
            self.v["viagens"].set("1")
            self.v["rateio"].set(NOME_RATEIO["aquisicao"])
            tp = tipo_padrao("entrega")
            self.v["tipo"].set(inv(self.rot_tipo, tp.id) if tp else "")
            return
        self.v["finalidade"].set(LC.NOME_FINALIDADE.get(t["finalidade"], ""))
        self.v["origem"].set(inv(self.rot_origem, t["origem_local_id"]) or "Sede da empresa")
        self.v["destino"].set(inv(self.rot_destino, (t["destino_tipo"], t["destino_id"]))
                              or "Local de entrega da licitação")
        self.v["veiculo"].set(inv(self.rot_veic, t["veiculo_id"]) or "(sem veículo)")
        for k, _ in self.NUM:
            casas = 1 if k in ("distancia_ida_km",) else 2
            self.v[k].set(para_campo(t[k], casas) if t[k] is not None else "")
        self.retorno.set(t["retorno"])
        self.recorrente.set(t["recorrente"])
        self.escopo.set(t["escopo"])
        self.v["item"].set(inv(self.rot_item, t["item_id"]))
        self.v["lote"].set(t["lote"])
        self.v["rateio"].set(NOME_RATEIO.get(t["rateio"], NOME_RATEIO["aquisicao"]))
        self.v["tipo"].set(inv(self.rot_tipo, t["tipo_despesa_id"]) or "")
        self.v["observacoes"].set(t["observacoes"])
        self.lb_rota.configure(text=f"Fonte da distância: {LC.NOME_FONTE.get(self.fonte, self.fonte)}")

    def _dados(self, erros) -> dict:
        d = {k: _ler(self.v[k], rot, erros) for k, rot in self.NUM}
        dest = self.rot_destino.get(self.v["destino"].get(), ("entrega", None))
        d.update(finalidade=self.rot_fin.get(self.v["finalidade"].get()),
                 origem_local_id=self.rot_origem.get(self.v["origem"].get()),
                 destino_tipo=dest[0], destino_id=dest[1], veiculo_id=self.rot_veic.get(self.v["veiculo"].get()),
                 fonte_distancia=self.fonte, retorno=self.retorno.get(), recorrente=self.recorrente.get(),
                 tipo_despesa_id=self.rot_tipo.get(self.v["tipo"].get()), escopo=self.escopo.get(),
                 item_id=self.rot_item.get(self.v["item"].get()), lote=self.v["lote"].get(),
                 rateio={n: k for k, n in RATEIOS}.get(self.v["rateio"].get(), "aquisicao"),
                 rateio_manual=self.manual, observacoes=self.v["observacoes"].get(), licitacao_id=self.lic_id,
                 modal=self.rot_modal.get(self.v["modal"].get(), "rodoviario"))
        return d

    def _mudou(self):
        rec = self.recorrente.get()
        for w in (self.e_visitas, self.e_meses):
            w.state(["!disabled"] if rec else ["disabled"])
        self.e_viagens.state(["disabled"] if rec else ["!disabled"])
        if not hasattr(self, "txt"):
            return
        erros = []
        d = self._dados(erros)
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if erros:
            self.lb_total.configure(text="—", fg=E.TEXTO_SUAVE)
            self.lb_sub.configure(text="")
            for e in erros:
                self.txt.insert("end", "● " + e + "\n", "erro")
            self.txt.configure(state="disabled")
            return
        e, r = calcular(d)
        if r.total is not None:
            self.lb_total.configure(text=fmt_moeda(r.total), fg=E.TEXTO)
        else:
            self.lb_total.configure(text="Pendente", fg=E.LARANJA)
        self.lb_sub.configure(text=(f"{fmt_qtd(r.n_viagens) or '?'} viagem(ns) · "
                                    f"{fmt_numero(r.km_viagem, 1, '?')} km por viagem · "
                                    f"{fmt_numero(r.km_total, 1, '?')} km no total"
                                    + (f"\nParcial já calculado: {fmt_moeda(r.total_parcial)}"
                                       if r.total is None and r.total_parcial else "")))
        self.txt.insert("end", "Por viagem\n", "tit")
        for k, rot in LC.PARTES:
            val = r.partes.get(k)
            self.txt.insert("end", f"{rot}\t{fmt_moeda(val) if val is not None else 'pendente'}\n",
                            ("dir",) if val is not None else ("dir", "pend"))
        self.txt.insert("end", f"Custo por viagem\t{fmt_moeda(r.custo_viagem)}\n", ("dir", "tit"))
        if r.litros_viagem is not None:
            self.txt.insert("end", f"\nCombustível: {fmt_numero(r.litros_viagem, 2)} litros por viagem\n", "suave")
        if r.horas_viagem is not None:
            self.txt.insert("end", f"Deslocamento da equipe: {fmt_numero(r.horas_viagem, 2)} h por viagem\n", "suave")
        if r.pendencias or r.erros:
            self.txt.insert("end", "\nPendências\n", "tit")
            for p in r.erros + r.pendencias:
                self.txt.insert("end", "● " + p + "\n", "pend")
        if r.nao_informados:
            self.txt.insert("end", "\nNão informados (considerados zero)\n", "tit")
            for p in r.nao_informados:
                self.txt.insert("end", "● " + p + "\n", "suave")
        self.txt.configure(state="disabled")

    def _enderecos(self):
        d = {"origem_local_id": self.rot_origem.get(self.v["origem"].get()), "licitacao_id": self.lic_id}
        dest = self.rot_destino.get(self.v["destino"].get(), ("entrega", None))
        d.update(destino_tipo=dest[0], destino_id=dest[1])
        return origem_trajeto(d)[1], destino_trajeto(d, self.lic)[1]

    def calcular_rota(self):
        prov = provedor_rotas()
        if prov == "manual":
            E.info(self, "Nenhum serviço de rotas configurado. Digite a distância RODOVIÁRIA de ida (não a distância "
                         "em linha reta) ou configure o Google Maps/OpenRouteService em Configurações › Dados da "
                         "empresa › Rotas e mapas.")
            return
        orig, dest = self._enderecos()
        self.bt_rota.state(["disabled"])
        self.lb_rota.configure(text=f"Consultando {rotas.NOME_PROVEDOR[prov].split(' (')[0]}…")

        def ok(res):
            self.bt_rota.state(["!disabled"])
            self.fonte = res.fonte
            self.v["distancia_ida_km"].set(para_campo(res.distancia_km, 1))
            if res.tempo_min is not None:
                self.v["tempo_ida_min"].set(para_campo(res.tempo_min, 0))
            if res.pedagio is not None:
                self.v["pedagio_ida"].set(para_campo(res.pedagio))
            txt = (f"Rota rodoviária: {fmt_numero(res.distancia_km, 1)} km, "
                   f"{fmt_numero(res.tempo_min, 0, '?')} min ({LC.NOME_FONTE[res.fonte]}).")
            reta = None
            co, cd = rotas.coordenadas(orig), rotas.coordenadas(dest)
            if co and cd:
                reta = LC.linha_reta_km(co[0], co[1], cd[0], cd[1])
            if reta is not None:
                txt += f" Linha reta (só referência): {fmt_numero(reta, 1)} km."
            if res.pedagio is not None:
                txt += f" Pedágios na ida: {fmt_moeda(res.pedagio)}."
            if res.aviso:
                txt += " " + res.aviso
            self.lb_rota.configure(text=txt)

        def falha(exc):
            self.bt_rota.state(["!disabled"])
            self.lb_rota.configure(text=f"{exc} Você pode digitar a distância rodoviária manualmente.")

        E.em_segundo_plano(self, lambda: rotas.calcular_rota(orig, dest, prov), ok, falha)

    def _manual(self):
        esc = self.escopo.get()
        if esc == "item":
            E.info(self, "A distribuição manual vale para trajetos de lote ou da licitação inteira.")
            return
        alvos = [it for it in self.itens if esc == "licitacao" or (it.get("lote") or "").strip() == self.v["lote"].get().strip()]
        if not alvos:
            E.erro(self, "Nenhum item no escopo escolhido.")
            return
        self.v["rateio"].set(NOME_RATEIO["manual"])
        despesas.DialogoRateioManual(self, alvos, self.manual, lambda d: setattr(self, "manual", d))

    def salvar(self):
        erros = []
        d = self._dados(erros)
        if not erros and not d.get("tipo_despesa_id"):
            erros.append("Escolha o tipo de despesa em que o custo será lançado.")
        if erros:
            E.erro(self, "\n".join(erros))
            return
        _, r = calcular(d)
        if not r.completo and not E.confirmar(self, "Trajeto incompleto", "O trajeto será salvo como PENDENTE "
                                              "(a análise ficará inconclusiva até completar):\n\n• "
                                              + "\n• ".join(r.erros + r.pendencias) + "\n\nSalvar assim mesmo?"):
            return
        try:
            tid = salvar_trajeto(self.lic_id, d, self.tid)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self.destroy()
        if self.ao_salvar:
            self.ao_salvar(tid)


# ==========================================================================
# Janela: Logística e deslocamento da licitação
# ==========================================================================

class JanelaLogistica(E.Dialogo):
    COLS = [("fin", "Finalidade", 150, "w"), ("orig", "Origem", 150, "w"), ("dest", "Destino", 190, "w"),
            ("veic", "Veículo", 130, "w"), ("km", "Km ida", 70, "e"), ("ret", "Retorno", 65, "center"),
            ("viag", "Viagens", 70, "e"), ("kmt", "Km total", 85, "e"), ("viagem", "Custo/viagem", 110, "e"),
            ("total", "Custo total", 115, "e"), ("apl", "Aplicação", 130, "w"), ("tipo", "Lançado como", 160, "w"),
            ("sit", "Situação", 260, "w")]

    def __init__(self, master, lic_id, ao_alterar=None):
        super().__init__(master, "Logística e deslocamento", 1200, 720)
        import licitacoes
        self.lic_id, self.ao_alterar = lic_id, ao_alterar
        self.lic = licitacoes.obter(lic_id)
        self.configure(bg=E.FUNDO)
        self.bind("<Escape>", lambda e: self.destroy())
        topo = tk.Frame(self, bg=E.AZUL_PETROLEO)
        topo.pack(fill="x")
        tk.Label(topo, text="Logística e deslocamento", bg=E.AZUL_PETROLEO, fg=E.BRANCO,
                 font=(E.FONTE, 14, "bold")).pack(side="left", padx=10, pady=6)
        tk.Label(topo, text=f"Licitação {self.lic['numero']} · {(self.lic['objeto'] or '')[:80]}",
                 bg=E.AZUL_PETROLEO, fg="#C9D6DF", font=E.F_NORMAL).pack(side="left")
        self.cards = tk.Frame(self, bg=E.FUNDO)
        self.cards.pack(fill="x", padx=8, pady=5)
        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=16, pady=(0, 6))

        f1 = ttk.Frame(self.nb, padding=8)
        self.nb.add(f1, text="  Trajetos  ")
        barra = ttk.Frame(f1)
        barra.pack(fill="x", pady=(0, 6))
        ttk.Button(barra, text="+ Novo trajeto", style="Accent.TButton", command=self.novo).pack(side="left")
        ttk.Button(barra, text="Editar", command=self.editar).pack(side="left", padx=6)
        ttk.Button(barra, text="Duplicar", command=self.duplicar).pack(side="left")
        ttk.Button(barra, text="Excluir", style="Perigo.TButton", command=self.excluir).pack(side="left", padx=6)
        ttk.Button(barra, text="Veículos…", command=lambda: JanelaVeiculos(self, self._alterou)).pack(side="right")
        ttk.Button(barra, text="Dados da empresa…", command=lambda: JanelaEmpresa(self, self._alterou)).pack(
            side="right", padx=6)
        q, self.tv = E.tabela_com_rolagem(f1, self.COLS, 12)
        q.pack(fill="both", expand=True)
        self.tv.bind("<Double-1>", lambda e: self.editar())
        self.tv.tag_configure("pend", foreground=E.LARANJA)
        self.txt = tk.Text(f1, wrap="word", font=E.F_NORMAL, bg=E.BRANCO, relief="flat", padx=12, pady=8, height=7)
        self.txt.pack(fill="x", pady=(8, 0))
        self.txt.tag_configure("tit", foreground=E.AZUL_PETROLEO, font=E.F_NEGRITO)
        self.txt.tag_configure("pend", foreground=E.LARANJA)
        self.txt.tag_configure("suave", foreground=E.TEXTO_SUAVE)

        f2 = ttk.Frame(self.nb, padding=12)
        self.nb.add(f2, text="  Endereços e destinos  ")
        f2.columnconfigure(0, weight=1)
        f2.rowconfigure(1, weight=1)
        le = ttk.LabelFrame(f2, text="Endereços da licitação", padding=10)
        le.grid(row=0, column=0, sticky="we")
        self.end = FormLicitacaoEndereco(le, self.lic)
        self.end.pack(fill="x")
        ttk.Button(le, text="Salvar endereços", style="Accent.TButton", command=self._salvar_end).pack(anchor="e",
                                                                                                    pady=(6, 0))
        ld = ttk.LabelFrame(f2, text="Destinos específicos por item ou lote", padding=10)
        ld.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        ld.columnconfigure(0, weight=1)
        ld.rowconfigure(0, weight=1)
        q2, self.tv_d = E.tabela_com_rolagem(ld, [("nome", "Destino", 240, "w"), ("apl", "Vale para", 200, "w"),
                                                  ("mun", "Município/UF", 180, "w"), ("end", "Endereço", 420, "w")], 5)
        q2.grid(row=0, column=0, sticky="nsew")
        self.tv_d.bind("<Double-1>", lambda e: self._editar_destino())
        bd = ttk.Frame(ld)
        bd.grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(bd, text="+ Novo destino", command=self._novo_destino).pack(side="left")
        ttk.Button(bd, text="Editar", command=self._editar_destino).pack(side="left", padx=6)
        ttk.Button(bd, text="Excluir", style="Perigo.TButton", command=self._excluir_destino).pack(side="left")

        f3 = ttk.Frame(self.nb, padding=12)
        self.nb.add(f3, text="  Alternativas de execução  ")
        f3.columnconfigure(0, weight=1)
        f3.rowconfigure(1, weight=1)
        ttk.Label(f3, style="Suave.TLabel", wraplength=1380, justify="left", text=(
            "Compare a equipe própria saindo da empresa (custo calculado pelos trajetos) com uma equipe local "
            "terceirizada ou com a entrega/instalação feita pelo fornecedor. Informe apenas valores cotados: nada é "
            "estimado. A comparação é informativa; o custo da precificação continua sendo o da Composição de custos.")
                  ).grid(row=0, column=0, sticky="w")
        q3, self.tv_a = E.tabela_com_rolagem(f3, [("alt", "Alternativa", 360, "w"), ("valor", "Custo total", 130, "e"),
                                                  ("sit", "Situação", 220, "w"), ("prazo", "Prazo", 140, "w"),
                                                  ("obs", "Observações", 420, "w")], 6)
        q3.grid(row=1, column=0, sticky="nsew", pady=6)
        self.tv_a.bind("<<TreeviewSelect>>", lambda e: self._sel_alt())
        self.lb_comp = ttk.Label(f3, text="", wraplength=1380, justify="left")
        self.lb_comp.grid(row=2, column=0, sticky="w", pady=(0, 6))
        fa = ttk.LabelFrame(f3, text="Alternativa cotada", padding=10)
        fa.grid(row=3, column=0, sticky="we")
        self.av = {k: tk.StringVar() for k in ("tipo", "descricao", "valor", "prazo", "observacoes")}
        ttk.Label(fa, text="Tipo").grid(row=0, column=0, sticky="w")
        ttk.Combobox(fa, textvariable=self.av["tipo"], values=[n for _, n in TIPOS_ALTERNATIVA], state="readonly",
                     width=34).grid(row=0, column=1, sticky="w", padx=6)
        E.campo(fa, 0, 2, "Descrição / empresa", self.av["descricao"], 30, sticky="w")
        E.campo(fa, 1, 0, "Custo total (R$)", self.av["valor"], 14, sticky="w")
        E.campo(fa, 1, 2, "Prazo", self.av["prazo"], 20, sticky="w")
        E.campo(fa, 2, 0, "Observações", self.av["observacoes"], 70, sticky="we", columnspan=3)
        ba = ttk.Frame(fa)
        ba.grid(row=3, column=0, columnspan=4, sticky="e", pady=(6, 0))
        ttk.Button(ba, text="Novo", command=self._nova_alt).pack(side="left")
        ttk.Button(ba, text="Excluir", style="Perigo.TButton", command=self._excluir_alt).pack(side="left", padx=6)
        ttk.Button(ba, text="Salvar alternativa", style="Accent.TButton", command=self._salvar_alt).pack(side="left")
        self.alt_id = None

        ttk.Label(self, style="Suave.TLabel", padding=(16, 0, 16, 10), wraplength=1400, justify="left", text=(
            "Cada trajeto vira um lançamento na Composição de custos (frete, instalação, manutenção ou deslocamento). "
            "Viagens compartilhadas por vários itens são lançadas uma única vez no lote/licitação e rateadas. "
            "Qualquer alteração recalcula a precificação e marca as análises salvas como desatualizadas.")).pack(fill="x")
        self.recarregar()
        self.mostrar()

    def _itens(self):
        import cotacoes
        return cotacoes.listar_itens(self.lic_id)

    def recarregar(self):
        import licitacoes
        self.lic = licitacoes.obter(self.lic_id)
        self.itens = self._itens()
        numeros = {it["id"]: it["numero_item"] for it in self.itens}
        tipos = {t.id: t for t in despesas.listar_tipos()}
        linhas, s = resumo_licitacao(self.lic_id)
        self.tv.delete(*self.tv.get_children())
        for n, (t, e, r, rot) in enumerate(linhas):
            o, _ = origem_trajeto(t)
            d, _ = destino_trajeto(t, self.lic)
            apl = (f"Item {numeros.get(t['item_id'], '?')}" if t["escopo"] == "item" else
                   f"Lote {t['lote']}" if t["escopo"] == "lote" else "Licitação (rateio)")
            did = lancamento_do_trajeto(t["id"])
            tp = None
            if did:
                row = database.conexao().execute("SELECT tipo_id FROM despesas WHERE id = ?", (did,)).fetchone()
                tp = tipos.get(row[0]) if row else None
            sit = "OK" if r.completo else "Pendente: " + "; ".join(r.erros + r.pendencias)
            tags = ("par" if n % 2 == 0 else "impar",) + (() if r.completo else ("pend",))
            self.tv.insert("", "end", iid=str(t["id"]), tags=tags, values=(
                LC.NOME_FINALIDADE.get(t["finalidade"], t["finalidade"]), o, d, e.veiculo.descricao if e.veiculo else "—",
                fmt_numero(e.distancia_ida_km, 1, "—"), "Sim" if e.retorno else "Não",
                fmt_qtd(r.n_viagens) or "—", fmt_numero(r.km_total, 1, "—"), fmt_moeda(r.custo_viagem),
                fmt_moeda(r.total), apl, tp.descricao if tp else "—", sit))
        for w in self.cards.winfo_children():
            w.destroy()
        for i, (rot, val, cor) in enumerate((
                ("Trajetos", str(s.trajetos), None), ("Viagens", fmt_qtd(s.viagens) or "0", None),
                ("Km rodados (total)", fmt_numero(s.km_total, 1), None),
                ("Custo logístico total", fmt_moeda(s.total), E.VERDE_PETROLEO),
                ("Trajetos pendentes", str(s.pendentes), E.LARANJA if s.pendentes else E.POSITIVO))):
            _card(self.cards, i, rot, val, cor)
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        if s.por_finalidade:
            self.txt.insert("end", "Por finalidade: ", "tit")
            self.txt.insert("end", " · ".join(f"{LC.NOME_FINALIDADE.get(k, k)} {fmt_moeda(v)}"
                                              for k, v in s.por_finalidade.items()) + "\n")
        if s.por_parte:
            self.txt.insert("end", "Por natureza: ", "tit")
            self.txt.insert("end", " · ".join(f"{LC.NOME_PARTE[k]} {fmt_moeda(v)}" for k, v in s.por_parte.items()) + "\n")
        if s.pendencias:
            self.txt.insert("end", "Pendências\n", "tit")
            for p in s.pendencias:
                self.txt.insert("end", "● " + p + "\n", "pend")
        if not linhas:
            self.txt.insert("end", "Nenhum trajeto cadastrado. Cadastre a empresa (origem), os veículos e o endereço "
                                   "de entrega/execução e clique em “+ Novo trajeto”.", "suave")
        self.txt.configure(state="disabled")
        self.tv_d.delete(*self.tv_d.get_children())
        for n, d in enumerate(listar_destinos(self.lic_id)):
            apl = (f"Item {numeros.get(d['item_id'], '?')}" if d["escopo"] == "item" else
                   f"Lote {d['lote']}" if d["escopo"] == "lote" else "Licitação inteira")
            self.tv_d.insert("", "end", iid=str(d["id"]), tags=("par" if n % 2 == 0 else "impar",), values=(
                d["nome"], apl, " / ".join(x for x in (d["municipio"], d["uf"]) if x),
                ", ".join(x for x in (d["logradouro"], d["numero"], d["bairro"]) if x)))

        self._recarregar_alt(s)

    def _recarregar_alt(self, resumo=None):
        comp = comparar_execucao(self.lic_id, resumo)
        self.tv_a.delete(*self.tv_a.get_children())
        alts = listar_alternativas(self.lic_id)
        for n, o in enumerate(comp["opcoes"]):
            iid = "propria" if o["tipo"] == "equipe_propria" else str(alts[n - 1]["id"])
            self.tv_a.insert("", "end", iid=iid, tags=("par" if n % 2 == 0 else "impar",), values=(
                o["alternativa"], fmt_moeda(o["valor"]) if o["valor"] is not None else "—", o["situacao"],
                o["prazo"] or "—", o["observacoes"]))
        self.lb_comp.configure(text=comp["conclusao"])

    def _sel_alt(self):
        s = self.tv_a.selection()
        if not s or s[0] == "propria":
            return
        a = next((x for x in listar_alternativas(self.lic_id) if x["id"] == int(s[0])), None)
        if not a:
            return
        self.alt_id = a["id"]
        self.av["tipo"].set(NOME_ALTERNATIVA.get(a["tipo"], ""))
        self.av["descricao"].set(a["descricao"])
        self.av["valor"].set(para_campo(a["valor"]) if a["valor"] is not None else "")
        self.av["prazo"].set(a["prazo"])
        self.av["observacoes"].set(a["observacoes"])

    def _nova_alt(self):
        self.alt_id = None
        for v in self.av.values():
            v.set("")
        self.tv_a.selection_remove(*self.tv_a.selection())

    def _salvar_alt(self):
        erros = []
        d = {"tipo": {n: k for k, n in TIPOS_ALTERNATIVA}.get(self.av["tipo"].get()),
             "descricao": self.av["descricao"].get(), "valor": _ler(self.av["valor"], "Custo total", erros),
             "prazo": self.av["prazo"].get(), "observacoes": self.av["observacoes"].get()}
        if erros:
            E.erro(self, "\n".join(erros))
            return
        try:
            self.alt_id = salvar_alternativa(self.lic_id, d, self.alt_id)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self._recarregar_alt()
        if self.ao_alterar:
            self.ao_alterar()

    def _excluir_alt(self):
        if not self.alt_id:
            E.erro(self, "Selecione uma alternativa cotada.")
            return
        if E.confirmar(self, "Excluir alternativa", "Excluir esta alternativa de execução?"):
            excluir_alternativa(self.alt_id)
            self._nova_alt()
            self._recarregar_alt()

    def _alterou(self, *_):
        self.recarregar()
        if self.ao_alterar:
            self.ao_alterar()

    def _sel(self, tv=None):
        s = (tv or self.tv).selection()
        return int(s[0]) if s else None

    def novo(self):
        if not self.itens:
            E.erro(self, "Cadastre os itens da licitação antes de lançar deslocamentos.")
            return
        DialogoTrajeto(self, self.lic_id, self.itens, ao_salvar=self._alterou)

    def editar(self):
        tid = self._sel()
        if not tid:
            E.erro(self, "Selecione um trajeto na lista.")
            return
        DialogoTrajeto(self, self.lic_id, self.itens, tid=tid, ao_salvar=self._alterou)

    def duplicar(self):
        tid = self._sel()
        if not tid:
            E.erro(self, "Selecione um trajeto na lista.")
            return
        t = obter_trajeto(tid)
        try:
            salvar_trajeto(self.lic_id, t)
        except ValueError as exc:
            E.erro(self, str(exc))
            return
        self._alterou()

    def excluir(self):
        tid = self._sel()
        if not tid:
            E.erro(self, "Selecione um trajeto na lista.")
            return
        if E.confirmar(self, "Excluir trajeto", "Excluir este trajeto e o lançamento correspondente na Composição de "
                                                "custos?\n\nA precificação será recalculada."):
            excluir_trajeto(tid)
            self._alterou()

    def _salvar_end(self):
        erros = []
        d = self.end.dados(erros)
        if erros:
            E.erro(self, "\n".join(erros))
            return
        salvar_endereco_licitacao(self.lic_id, d)
        ressincronizar_licitacao(self.lic_id)
        self._alterou()
        E.info(self, "Endereços da licitação salvos.")

    def _novo_destino(self):
        DialogoDestino(self, self.lic_id, self.itens, ao_salvar=self._alterou)

    def _editar_destino(self):
        did = self._sel(self.tv_d)
        if not did:
            E.erro(self, "Selecione um destino.")
            return
        DialogoDestino(self, self.lic_id, self.itens, did, ao_salvar=self._alterou)

    def _excluir_destino(self):
        did = self._sel(self.tv_d)
        if did and E.confirmar(self, "Excluir destino", "Excluir este destino? Trajetos que o usavam passam a ir "
                                                        "para o local de entrega da licitação."):
            excluir_destino(did)
            ressincronizar_licitacao(self.lic_id)
            self._alterou()


class FormLicitacaoEndereco(ttk.Frame):
    """CEP, município, UF, endereços de entrega e execução e coordenadas da licitação."""

    CAMPOS = ("cep", "municipio", "uf", "endereco_entrega", "endereco_execucao", "latitude", "longitude")

    def __init__(self, parent, lic=None, **kw):
        super().__init__(parent, **kw)
        self.v = {k: tk.StringVar(value=(lic or {}).get(k) or "") for k in self.CAMPOS}
        self.columnconfigure(1, weight=1)
        self.columnconfigure(3, weight=1)
        ttk.Label(self, text="CEP").grid(row=0, column=0, sticky="w", pady=3)
        cep = ttk.Frame(self)
        cep.grid(row=0, column=1, sticky="w")
        ttk.Entry(cep, textvariable=self.v["cep"], width=12).pack(side="left")
        self.bt = ttk.Button(cep, text="Buscar CEP", command=self.buscar)
        self.bt.pack(side="left", padx=6)
        self.lb = ttk.Label(self, text="", style="Suave.TLabel")
        self.lb.grid(row=0, column=2, columnspan=2, sticky="w")
        E.campo(self, 1, 0, "Município", self.v["municipio"], 26)
        E.campo(self, 1, 2, "UF", self.v["uf"], 4, sticky="w")
        E.campo(self, 2, 0, "Endereço de entrega", self.v["endereco_entrega"], 60, columnspan=3)
        E.campo(self, 3, 0, "Endereço de execução", self.v["endereco_execucao"], 60, columnspan=3)
        E.campo(self, 4, 0, "Latitude", self.v["latitude"], 14, sticky="w")
        E.campo(self, 4, 2, "Longitude", self.v["longitude"], 14, sticky="w")
        ttk.Label(self, style="Suave.TLabel", text="Execução vazia = mesmo local da entrega. Endereços diferentes por "
                  "item ou lote: cadastre em “Destinos específicos” (aba Logística).").grid(
            row=5, column=0, columnspan=4, sticky="w")

    def buscar(self):
        cep = self.v["cep"].get()
        self.bt.state(["disabled"])
        self.lb.configure(text="Consultando ViaCEP…")

        def ok(d):
            self.bt.state(["!disabled"])
            self.v["cep"].set(d["cep"])
            self.v["municipio"].set(d["municipio"])
            self.v["uf"].set(d["uf"])
            if not self.v["endereco_entrega"].get().strip():
                self.v["endereco_entrega"].set(", ".join(x for x in (d["logradouro"], d["bairro"]) if x))
            self.lb.configure(text="Preenchido pelo CEP. Complete o número no endereço.")

        def falha(exc):
            self.bt.state(["!disabled"])
            self.lb.configure(text=str(exc))

        E.em_segundo_plano(self, lambda: rotas.consultar_cep(cep), ok, falha)

    def dados(self, erros: list) -> dict:
        d = {k: v.get().strip() for k, v in self.v.items()}
        d["uf"] = d["uf"].upper()
        for k in ("latitude", "longitude"):
            d[k] = d[k].replace(",", ".")
        if (d["latitude"] or d["longitude"]) and rotas.coordenadas(d) is None:
            erros.append("Latitude/longitude da licitação inválidas.")
        if d["uf"] and len(d["uf"]) != 2:
            erros.append("UF deve ter 2 letras.")
        return d
