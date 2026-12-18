"""
cotacao_ia_fluxo.py - Fluxo da Cotação com IA sem interface (testável sem tkinter).

Etapas: download (cache de anexos do Radar) → leitura local (pypdf + OCR) → leitura pelo Claude (só com
autorização) → extração técnica e cruzamento com os itens → pesquisa de ofertas por item → gravação.
A gravação é chamada pela interface somente depois do fim da pesquisa e se o usuário não cancelou.
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import copiloto_contexto as CC
import database
import leitura_edital as LE

CAMPOS = ("nome", "razao_social", "cnpj", "cep", "logradouro", "numero", "complemento",
          "bairro", "municipio", "uf", "telefone", "email", "website")

ETAPAS = ("Download", "Leitura local", "Leitura pelo Claude", "Extração", "Pesquisa por item", "Gravação")

#: categorias de erro do provedor que encerram a pesquisa dos demais itens (repetir não adianta)
ERROS_FATAIS = ("auth", "creditos", "config", "modelo")
#: estimativa de entrada de uma pesquisa por item (buscas + páginas abertas), usada só para respeitar os limites
TOKENS_PESQUISA_ITEM = 60000


def _digitos(texto):
    return "".join(c for c in str(texto or "") if c in "0123456789")


def _url(texto):
    try:
        p = urlsplit(texto)
        return p.scheme in ("https", "http") and bool(p.hostname)
    except ValueError:
        return False


def _dec(v):
    try:
        d = Decimal(str(v).strip().replace(",", "."))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def validar(resultado):
    """Oferta só passa com vendedor completo, CNPJ válido, links verificáveis e preço em reais."""
    return avaliar(resultado)[0]


def avaliar(resultado):
    """(oferta normalizada, '') ou (None, motivo objetivo da recusa)."""
    oferta = resultado.get("oferta")
    if not isinstance(oferta, dict):
        return None, ""
    if not isinstance(oferta.get("fornecedor"), dict):
        return None, "oferta sem dados do vendedor"
    if oferta.get("aderencia") == "recusada_cnpj":
        return None, "CNPJ do vendedor recusado na consulta pública"
    if oferta.get("aderencia") not in ("comprovada", "pendente"):
        return None, "incompatibilidade técnica comprovada com o edital"
    dados = {k: str(oferta["fornecedor"].get(k) or "").strip() for k in CAMPOS}
    faltam = [k for k in CAMPOS if k != "complemento" and not dados[k]]
    if faltam:
        return None, "cadastro do vendedor incompleto (falta " + ", ".join(faltam) + ")"
    cnpj = _digitos(dados["cnpj"])
    if len(cnpj) != 14 or len(set(cnpj)) == 1:
        return None, f"CNPJ inválido ({dados['cnpj']})"
    for n, pesos in ((12, (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)),
                     (13, (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))):
        resto = sum(int(d) * p for d, p in zip(cnpj, pesos)) % 11
        if int(cnpj[n]) != (11 - resto if resto >= 2 else 0):
            return None, f"CNPJ com dígito verificador inválido ({dados['cnpj']})"
    for campo, ok in (("CEP", len(_digitos(dados["cep"])) == 8), ("telefone", len(_digitos(dados["telefone"])) >= 10),
                      ("UF", len(dados["uf"]) == 2), ("e-mail", "@" in dados["email"]),
                      ("site", _url(dados["website"]))):
        if not ok:
            return None, f"{campo} do vendedor inválido"
    valores = {k: str(oferta.get(k) or "").strip() for k in
               ("marca", "modelo", "preco", "link", "fonte_cadastro", "observacoes", "pagamento")}
    # o link precisa ter sido citado ou devolvido pelas ferramentas de busca/leitura (nunca inventado)
    verificaveis = ({f["url"].rstrip("/") for f in resultado.get("fontes", [])}
                    | {u.rstrip("/") for u in resultado.get("urls_ferramentas", [])})
    for k, rotulo in (("link", "anúncio"), ("fonte_cadastro", "página cadastral")):
        if not _url(valores[k]):
            return None, f"link da {rotulo} ausente"
        if valores[k].rstrip("/") not in verificaveis:
            return None, f"link da {rotulo} não veio das páginas consultadas ({valores[k][:90]})"
    if not valores["modelo"]:
        return None, "modelo não informado"
    try:
        preco = Decimal(valores["preco"])
        if not preco.is_finite() or not 0 < preco < 10**9 or preco != preco.quantize(Decimal("0.01")):
            return None, f"preço inválido ({valores['preco']})"
    except InvalidOperation:
        return None, f"preço inválido ({valores['preco']})"
    dados.update(nome=dados["nome"].upper(), razao_social=dados["razao_social"].upper(), uf=dados["uf"].upper(),
                 cnpj=f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}")
    return dict(valores, fornecedor=dados, preco=format(preco, ".2f"), aderencia=oferta["aderencia"]), ""


def completar_cadastro(res, consultar):
    """Completa o vendedor com a consulta pública do CNPJ (Receita, via BrasilAPI). Devolve (res, nota)."""
    import cadastro_cnpj as CN
    oferta = res.get("oferta")
    if not isinstance(oferta, dict) or not isinstance(oferta.get("fornecedor"), dict):
        return res, ""
    cnpj = _digitos(oferta["fornecedor"].get("cnpj"))
    if len(cnpj) != 14:
        return res, ""
    try:
        dados = consultar(cnpj)
    except CN.CNPJNaoEncontrado as exc:
        return dict(res, oferta=dict(oferta, aderencia="recusada_cnpj")), f"{exc}"
    if not dados:
        return res, "consulta pública do CNPJ indisponível; cadastro conforme a página da loja"
    sit = CN.situacao(dados)
    if sit and sit != "ATIVA":
        return dict(res, oferta=dict(oferta, aderencia="recusada_cnpj")), f"CNPJ {oferta['fornecedor'].get('cnpj')} com situação {sit} na Receita"
    url = CN.url_consulta(cnpj)
    oferta = dict(oferta, fornecedor=CN.completar(oferta["fornecedor"], dados))
    verificaveis = {f["url"].rstrip("/") for f in res.get("fontes", [])} | {
        u.rstrip("/") for u in res.get("urls_ferramentas", [])}
    if str(oferta.get("fonte_cadastro") or "").rstrip("/") not in verificaveis:
        oferta["fonte_cadastro"] = url
    res = dict(res, oferta=oferta, urls_ferramentas=list(res.get("urls_ferramentas", [])) + [url])
    return res, f"cadastro conferido na Receita (situação {sit or 'não informada'})"


def marcar_teto(item, oferta):
    """Oferta acima do teto unitário fica como referência de compra (comparação feita em Python)."""
    teto, preco = _dec(item.get("valor_max_unit")), _dec(oferta["preco"])
    if teto is not None and teto > 0 and preco is not None and preco > teto:
        oferta = dict(oferta, acima_teto=True)
        if "ACIMA DO TETO" not in oferta["observacoes"].upper():
            oferta["observacoes"] = (f"ACIMA DO TETO (teto R$ {teto:.2f}): referência de compra. "
                                     + oferta["observacoes"]).strip()
    return oferta


def gravar(ctx, ofertas):
    """Grava as ofertas como cotações de compra (nunca lances). Reutiliza o fornecedor pelo CNPJ, usa só posições
    livres e ignora duplicatas (mesmo link ou mesmo fornecedor no item). Devolve (salvos, pendentes)."""
    con = database.conexao()
    if CC.montar("cotacoes", ctx.lic_id).prazo_encerrado:
        raise ValueError("O prazo de propostas encerrou.")
    salvos, pendentes = [], []
    with con:
        con.execute("BEGIN IMMEDIATE")
        for item, o in ofertas:
            if not con.execute("SELECT 1 FROM itens WHERE id=? AND licitacao_id=?",
                               (item["id"], ctx.lic_id)).fetchone():
                pendentes.append(str(item["numero_item"]))
                continue
            atuais = con.execute("SELECT posicao, link, fornecedor_id FROM cotacoes WHERE item_id=?",
                                 (item["id"],)).fetchall()
            if any(r["link"] and r["link"].rstrip("/") == o["link"].rstrip("/") for r in atuais):
                continue
            f = o["fornecedor"]
            existentes = con.execute(
                "SELECT * FROM fornecedores WHERE replace(replace(replace(cnpj,'.',''),'/',''),'-','')=? ORDER BY id",
                (_digitos(f["cnpj"]),)).fetchall()
            if existentes and any(r["fornecedor_id"] == existentes[0]["id"] for r in atuais):
                continue                                # fornecedor já cotado neste item
            ocupado = {r["posicao"] for r in atuais}
            pos = next((n for n in (1, 2, 3) if n not in ocupado), None)
            if pos is None:
                pendentes.append(str(item["numero_item"]))
                continue
            if not existentes:
                homonimo = con.execute("SELECT * FROM fornecedores WHERE nome=?", (f["nome"],)).fetchone()
                if homonimo is not None:
                    if _digitos(homonimo["cnpj"]):      # mesmo nome, outro CNPJ: não mistura cadastros
                        pendentes.append(str(item["numero_item"]))
                        continue
                    existentes = [homonimo]             # cadastro antigo sem CNPJ: completa
                    if any(r["fornecedor_id"] == homonimo["id"] for r in atuais):
                        continue
            if existentes:
                fornecedor_id = existentes[0]["id"]
                faltantes = [k for k in CAMPOS if not str(existentes[0][k] or "").strip() and f[k]]
                if faltantes:
                    con.execute("UPDATE fornecedores SET " + ", ".join(k + "=?" for k in faltantes)
                                + " WHERE id=?", (*[f[k] for k in faltantes], fornecedor_id))
            else:
                fornecedor_id = con.execute(
                    "INSERT INTO fornecedores (" + ", ".join(CAMPOS) + ") VALUES ("
                    + ", ".join("?" for _ in CAMPOS) + ")", tuple(f[k] for k in CAMPOS)).lastrowid
            fontes = o.get("fontes_edital") or ""
            con.execute("""INSERT INTO cotacoes
                (item_id,posicao,fornecedor_id,marca,modelo,preco_unit,link,observacoes,condicao_pagamento,data_cotacao)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (item["id"], pos, fornecedor_id, o["marca"], o["modelo"], o["preco"], o["link"],
                 (f"Pesquisa preliminar com IA (preço de compra). {o['observacoes']} Cadastro: {o['fonte_cadastro']}"
                  + (f" Requisitos conferidos em: {fontes}." if fontes else "")).strip(),
                 o["pagamento"], date.today().isoformat()))
            salvos.append(str(item["numero_item"]))
    return salvos, pendentes


# ==========================================================================
# Documentos oficiais (mesmo download e cache do Radar Licitei)
# ==========================================================================

def _prioridade(doc):
    import radar_api as radar
    titulo = radar.sem_acentos(doc.get("titulo") or "").casefold()
    termo = "termo de referencia" in titulo or re.match(r"^tr(?:[^a-z0-9]|$)", titulo)
    return (0 if termo else 1 if "edital" in titulo else 2), doc.get("sequencial") or 0


def localizar_documentos(ctx, parar, aviso):
    """[{titulo, arquivo_local}] dos anexos oficiais: TR e edital primeiro; baixa o que faltar pelo Radar."""
    import radar_api as radar
    import radar_dados as dados

    nc = (ctx.licitacao or {}).get("numero_controle_pncp") or ""
    if not nc:
        return [d for d in ctx.documentos if d.get("arquivo_local")]
    cfg = dados.configuracao()
    cliente = radar.ClienteHTTP(parar, max(cfg.timeout, 60))
    documentos = dados.documentos(nc)
    if not documentos:
        try:
            chave = re.fullmatch(r"(\d{14})-1-(\d+)/(\d{4})", nc)
            if not chave:
                raise radar.ErroAPI("Número de controle PNCP inválido.")
            cnpj, sequencial, ano = chave.groups()
            aviso("Download: consultando a lista de anexos no PNCP.")
            lista = radar.documentos(cliente, {"numero_controle": nc, "cnpj": cnpj,
                                               "sequencial": int(sequencial), "ano": int(ano)})
            dados.salvar_documentos(nc, lista)
            documentos = dados.documentos(nc)
        except (radar.ErroAPI, radar.Cancelado, OSError) as exc:
            raise LE.LeituraInterrompida(f"Não foi possível consultar os anexos do PNCP ({exc}).") from None
    ativos = sorted((d for d in documentos if d["ativo"]), key=_prioridade)
    principais = [d for d in ativos if _prioridade(d)[0] < 2]
    saida = []
    for doc in principais or ativos:
        if parar.is_set():
            raise LE.Cancelado()
        if doc["arquivo_local"]:
            aviso(f"Download: {doc['titulo']} já está no cache do Radar.")
        else:
            try:
                if urlsplit(doc["url"]).hostname not in ("pncp.gov.br", "www.pncp.gov.br"):
                    raise ValueError("link oficial do PNCP indisponível")
                aviso(f"Download: baixando {doc['titulo']} do PNCP.")
                info = radar.baixar(cliente, doc, dados.pasta_documentos(), min(cfg.limite_download_mb, 25))
                dados.marcar_baixado(nc, doc["sequencial"], info)
                doc = dict(doc, arquivo_local=info["arquivo_local"])
            except radar.Cancelado:
                raise LE.Cancelado() from None
            except (radar.ErroAPI, radar.ErroArquivo, OSError, ValueError) as exc:
                raise LE.LeituraInterrompida(f"{doc['titulo']}: download indisponível ({exc}). Documento pendente.",
                                             [doc["titulo"]]) from None
        saida.append(doc)
    return saida


# ==========================================================================
# Orquestração (roda em thread de fundo; eventos vão para a janela de progresso)
# ==========================================================================

def executar(ctx, evento, parar, autorizar, *, cliente=None, provedor=None, pesquisar=None, documentos=None,
             consultar_cnpj=None):
    """evento(tipo, dado): ("etapa", (nome, percentual)), ("linha", texto), ("item", (item, oferta|None, motivo)).

    Devolve {"ofertas": [(item, oferta)], "pendentes": {numero: motivo}}. Levanta LE.LeituraInterrompida
    (cotação interrompida com documento pendente) ou LE.Cancelado."""
    import copiloto_ia as CI
    import ia_provedores as IP

    def linha(t):
        evento("linha", t)

    def etapa(nome, pct):
        evento("etapa", (nome, pct))

    def checar():
        if parar.is_set():
            raise LE.Cancelado()

    etapa("Download", 2)
    docs = documentos if documentos is not None else localizar_documentos(ctx, parar, linha)
    pdfs = []
    for d in docs:
        caminho = d.get("arquivo_local") or ""
        if caminho and LE.e_pdf(caminho):
            pdfs.append(d)
        else:
            linha(f"Download: {d.get('titulo')} não é um PDF legível (compactado ou outro formato); fica fora da leitura.")
    if not pdfs:
        raise LE.LeituraInterrompida("Nenhum PDF oficial do edital ou do Termo de Referência ficou disponível.",
                                     [d.get("titulo") for d in docs])
    checar()

    etapa("Leitura local", 8)
    lidos = []
    for d in pdfs:
        linha(f"Leitura local: {d['titulo']}.")
        doc = LE.ler_local(d["titulo"], d["arquivo_local"], parar, linha)
        partes = [f"{len(doc.paginas) - len(doc.ocr)} com texto nativo"]
        if doc.ocr:
            partes.append(f"{len(doc.ocr)} por OCR local")
        if doc.sem_texto:
            partes.append(f"{len(doc.sem_texto)} sem texto (p. {', '.join(map(str, doc.sem_texto))})")
        linha(f"Leitura local: {d['titulo']} · {doc.total_paginas} página(s): " + "; ".join(partes) + ".")
        lidos.append(doc)
    checar()

    provedor = provedor or CI.provedor_busca()
    if provedor is None:
        pend = [d.titulo for d in lidos if d.sem_texto]
        motivo = ("OCR local indisponível e nenhum provedor Claude ativo e autorizado para ler as páginas "
                  "digitalizadas" if pend else "nenhum provedor Claude ativo e autorizado")
        raise LE.LeituraInterrompida(f"{motivo}.", pend)
    if cliente is None:
        try:
            cliente = IP._cliente_anthropic(provedor.chave(), provedor.endpoint, provedor.timeout)
        except IP.ErroProvedor as exc:
            raise LE.LeituraInterrompida(f"Claude indisponível: {exc}.", [d.titulo for d in lidos]) from None

    etapa("Leitura pelo Claude" if any(d.sem_texto for d in lidos) else "Extração", 20)
    extr = LE.extrair(lidos, ctx.itens, provedor, cliente, autorizar=autorizar, aviso=linha, parar=parar,
                      lic_id=ctx.lic_id, etapa=lambda nome, n, t: etapa(nome, 20 + 16 * n / max(t, 1)))
    for p in extr["paginas_ilegiveis"]:
        linha(f"Extração: página {p['pagina']} de {p['arquivo']} ilegível; requisitos dela ficam pendentes.")

    etapa("Extração", 38)
    cruz = LE.cruzar(ctx.itens, extr["itens"])
    pendentes = {}
    for c in cruz:
        n = str(c["item"].get("numero_item"))
        for dv in c["divergencias"]:
            linha(f"Item {n} · divergência — {dv}.")
        if c["pendente"]:
            pendentes[n] = "; ".join(c["pendencias"])
            linha(f"Item {n} · pendente: {pendentes[n]}.")
    verificaveis = [c for c in cruz if not c["pendente"]]
    linha(f"Extração: {len(extr['itens'])} item(ns) nos documentos; {len(verificaveis)} de {len(cruz)} "
          "item(ns) da licitação verificáveis.")
    checar()

    pesquisar = pesquisar or CI.pesquisar_fornecedores_web
    if consultar_cnpj is None:
        import cadastro_cnpj as CN
        consultar_cnpj = CN.consultar
    cache_cnpj = {}

    def consultar(cnpj):
        if cnpj not in cache_cnpj:
            cache_cnpj[cnpj] = consultar_cnpj(cnpj)
        return cache_cnpj[cnpj]
    ofertas = []
    for n, c in enumerate(verificaveis, 1):
        checar()
        item = c["item"]
        etapa("Pesquisa por item", 40 + 55 * (n - 1) / max(len(verificaveis), 1))
        linha(f"Pesquisa por item ({n}/{len(verificaveis)}): item {item.get('numero_item')}.")
        try:
            LE.verificar_limites(provedor, TOKENS_PESQUISA_ITEM, 8000)
        except LE.LeituraInterrompida as exc:
            for resto in verificaveis[n - 1:]:
                pendentes[str(resto["item"].get("numero_item"))] = f"pesquisa não realizada ({exc})"
            linha(f"Pesquisa encerrada: {exc} Itens restantes ficam pendentes.")
            break
        try:
            res = pesquisar(item, ctx, oferta=True, documentos=[LE.ficha_para_pesquisa(c)])
        except IP.ErroProvedor as exc:
            pendentes[str(item.get("numero_item"))] = f"pesquisa indisponível ({exc})"
            evento("item", (item, None, f"pesquisa indisponível ({exc})"))
            if exc.categoria in ERROS_FATAIS:
                for resto in verificaveis[n:]:
                    pendentes[str(resto["item"].get("numero_item"))] = "pesquisa não realizada"
                linha("Pesquisa encerrada: o provedor recusou o pedido. Itens restantes ficam pendentes.")
                break
            continue
        checar()
        res, nota = completar_cadastro(res, consultar)
        if nota:
            linha(f"Item {item.get('numero_item')} · {nota}.")
        oferta, motivo = avaliar(res)
        aviso = str(res.get("aviso") or "").strip()
        limite = res.get("limite_ferramenta") or []
        if limite and not oferta:
            aviso = (f"Limite de {' e '.join(limite)} por item atingido antes de concluir. " + aviso).strip()
        if motivo:
            aviso = (f"Oferta descartada: {motivo}. " + aviso).strip()
        res = dict(res, aviso=aviso)
        if oferta:
            fontes = sorted({LE._fonte(r) for r in (c["extraido"] or {}).get("requisitos", []) if r.get("pagina")})
            oferta = marcar_teto(item, dict(oferta, fontes_edital="; ".join(fontes)[:400]))
            ofertas.append((item, oferta))
        else:
            pendentes[str(item.get("numero_item"))] = (res.get("aviso") or
                                                       "oferta com vendedor, preço e cadastro verificáveis não encontrada")
        evento("item", (item, oferta, res.get("aviso")))
    checar()
    etapa("Pesquisa por item", 95)
    return {"ofertas": ofertas, "pendentes": pendentes}
