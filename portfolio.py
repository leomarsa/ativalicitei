"""Catálogo local e triagem técnica de oportunidades do Portfólio."""
import json
import re
from decimal import Decimal

import database
import portfolio_fiscal as F
from calculos import de_db, parse_decimal

TECNICOS = {
    "polegadas": "Diagonal (polegadas)", "resolucao": "Resolução (ex.: 3840 × 2160)",
    "toques": "Pontos simultâneos de toque", "android": "Versão principal do Android",
    "ram": "Memória RAM (GB)", "armazenamento": "Armazenamento (GB)",
    "camera": "Câmera integrada", "microfone": "Microfone integrado",
}
SERVICO = {
    "modalidade_servico": "Forma de execução",
    "escopo": "Escopo e entregáveis",
    "medicao": "Regras de medição e pagamento",
    "prazo": "Prazo e vigência atendidos",
    "abrangencia": "Área de atendimento",
    "equipe": "Equipe e qualificações",
    "recursos": "Materiais, equipamentos ou licenças",
    "nivel_servico": "Suporte e nível de serviço",
    "habilitacao": "Atestados, registros e certificações",
}
EXTRAS = (*SERVICO, *TECNICOS, "termos", "ficha", "oferta", "datasheet", "data_preco", "sku", "nota_comercial", "preco_historico")
TEXTOS = ("nome", "tipo", "marca", "modelo", "unidade")


def categorias():
    return [dict(r) for r in database.conexao().execute("SELECT * FROM portfolio_categorias ORDER BY nome")]


def salvar_categoria(nome, descricao="", ident=None):
    nome = nome.strip()
    if not nome:
        raise ValueError("Informe o nome da categoria.")
    con = database.conexao()
    with con:
        if ident is not None:
            con.execute("UPDATE portfolio_categorias SET nome=?, descricao=? WHERE id=?", (nome, descricao, ident))
            return ident
        return con.execute("INSERT INTO portfolio_categorias (nome, descricao) VALUES (?, ?)",
                           (nome, descricao)).lastrowid


def itens(ativos=False):
    sql = """SELECT i.*, c.nome AS categoria, f.nome AS fornecedor, f.uf AS fornecedor_uf, f.municipio AS fornecedor_municipio FROM portfolio_itens i
             LEFT JOIN portfolio_categorias c ON c.id=i.categoria_id
             LEFT JOIN fornecedores f ON f.id=i.fornecedor_id"""
    if ativos:
        sql += " WHERE i.ativo=1"
    return [dict(dict(r), **json.loads(r["dados"])) for r in database.conexao().execute(sql + " ORDER BY i.nome, i.id")]


def pendencias_radar(item):
    """Valida os campos comerciais mínimos dos produtos que entram na busca."""
    if item.get("tipo") != "Produto":
        return []
    obrigatorios = {
        "nome": "nome", "categoria_id": "categoria", "fornecedor_id": "fornecedor",
        "unidade": "unidade de fornecimento", "termos": "termos de busca",
    }
    faltam = [rotulo for k, rotulo in obrigatorios.items() if not str(item.get(k) or "").strip()]
    if item.get("fornecedor_id") and (
        item.get("fornecedor_uf") not in F.UFS or not (item.get("fornecedor_municipio") or "").strip()
    ):
        faltam.append("município e UF do fornecedor")
    compra = de_db(item.get("compra"))
    if compra is None or compra <= 0:
        faltam.append("custo de compra positivo")
    elif item.get("fiscal_ativo") and custo_unitario(item) is None:
        faltam.append("composição fiscal de entrada completa")
    venda = de_db(item.get("venda"))
    if venda is None or venda <= 0:
        faltam.append("preço de venda positivo")
    return faltam


def produtos_e_servicos_radar():
    return produtos_radar(i for i in itens(ativos=True) if not pendencias_radar(i))


def excluir_produto(ident):
    con = database.conexao()
    with con:
        resultado = con.execute("""
            DELETE FROM portfolio_itens
            WHERE id=? AND tipo='Produto' AND NOT EXISTS (
                SELECT 1 FROM itens, json_each(itens.referencias_portfolio) AS ficha
                WHERE json_extract(ficha.value, '$.id')=portfolio_itens.id
            )""", (ident,))
        if resultado.rowcount:
            return
        if con.execute("SELECT 1 FROM portfolio_itens WHERE id=? AND tipo='Produto'", (ident,)).fetchone():
            raise ValueError("Este produto está vinculado a uma cotação. Desative-o no Portfólio para preservar o histórico.")
        raise ValueError("O produto selecionado não existe mais.")


def salvar_item(dados, ident=None):
    base = {k: str(dados.get(k) or "").strip() for k in TEXTOS}
    if not base["nome"] or base["tipo"] not in ("Produto", "Serviço"):
        raise ValueError("Informe o nome e o tipo do item.")
    for k in ("categoria_id", "fornecedor_id"):
        base[k] = dados.get(k) or None
    for k in ("compra", "venda", "imposto"):
        v = parse_decimal(dados.get(k) or "", k.capitalize())
        if v is not None and (not v.is_finite() or v < 0 or (k == "imposto" and v > 100)):
            raise ValueError(f"Valor inválido para {k}.")
        base[k] = str(v) if v is not None else None
    anterior = {}
    if ident is not None:
        registro = database.conexao().execute("SELECT dados FROM portfolio_itens WHERE id=?", (ident,)).fetchone()
        if registro is None:
            raise ValueError("O item selecionado não existe mais.")
        anterior = json.loads(registro["dados"])
    extras = {k: str(dados.get(k, anterior.get(k)) or "").strip() for k in EXTRAS}
    if "preco_historico" in dados:
        historico = parse_decimal(dados["preco_historico"], "Preço histórico")
        if historico is not None and (not historico.is_finite() or historico < 0):
            raise ValueError("Preço histórico deve ser positivo ou zero.")
        extras["preco_historico"] = str(historico) if historico is not None else ""
    for k in ("polegadas", "toques", "android", "ram", "armazenamento"):
        valor = extras[k].replace(",", ".")
        if valor and (not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,2})?" if k == "polegadas" else r"[0-9]{1,5}", valor)
                      or Decimal(valor) <= 0):
            raise ValueError(f"Informe um valor positivo em {TECNICOS[k]}.")
        extras[k] = valor
    if base["tipo"] == "Produto":
        extras.update(F.normalizar(dados, anterior))
        F.calcular(dict(base, **extras))
    ativo = bool(dados.get("ativo", base["tipo"] == "Serviço"))
    base.update(ativo=int(ativo), dados=json.dumps(extras, ensure_ascii=False))
    con = database.conexao()
    with con:
        if ativo and base["tipo"] == "Produto":
            fornecedor = con.execute("SELECT uf, municipio FROM fornecedores WHERE id=?",
                                     (base["fornecedor_id"],)).fetchone()
            ficha = dict(base, **extras, fornecedor_uf=fornecedor["uf"] if fornecedor else None,
                         fornecedor_municipio=fornecedor["municipio"] if fornecedor else None)
            faltam = pendencias_radar(ficha)
            if faltam:
                raise ValueError("Para ativar no Radar, preencha: " + "; ".join(faltam) +
                                 ". Para salvar como rascunho, desmarque a ativação.")
        if ident is not None:
            campos = ", ".join(f"{k}=?" for k in base)
            con.execute(f"UPDATE portfolio_itens SET {campos} WHERE id=?", (*base.values(), ident))
            return ident
        marcadores = ", ".join("?" for k in base)
        return con.execute(f"INSERT INTO portfolio_itens ({', '.join(base)}) VALUES ({marcadores})",
                           tuple(base.values())).lastrowid


def custo_unitario(item):
    """Custo fiscal se ativado; preço cadastrado para serviços ou fichas anteriores."""
    return F.calcular(item)["custo"]


def margem(item):
    fiscal = F.calcular(item)
    custo = fiscal["custo"]
    venda = de_db(item.get("venda"))
    if item.get("fiscal_ativo"):
        taxa, despesa = fiscal["taxa_total"], fiscal["despesa_saida"]
    else:
        taxa, despesa = fiscal["das_liquido"], Decimal(0)
    if any(v is None for v in (custo, venda, taxa, despesa)) or venda <= 0:
        return None
    return (Decimal(1) - (custo + despesa) / venda) * 100 - taxa


def produtos_radar(lista):
    return [
        {"id": None, "nome": " · ".join(filter(None, (i["nome"], i["modelo"]))),
         "incluir": i["termos"] or i["nome"], "correspondencia": "qualquer", "portfolio": i}
        for i in lista
    ]


def triagem(texto, item):
    """Reconhece requisitos simples e encaminha descrições ambíguas para revisão."""
    if item.get("tipo") == "Serviço":
        return triagem_servico(texto, item)
    texto = texto.lower().replace("–", "-")
    regras = (
        ("polegadas", r'(\d{2}(?:[.,]\d+)?)\s*(?:polegadas?\b|["″])', True),
        ("toques", r'(\d{1,3})\s+pontos?\s+(?:simultâneos?\s+)?de\s+toque', False),
        ("android", r'\bandroid\s+(\d{1,2})(?:\.\d+)?\b', False),
        ("ram", r'(\d{1,3})\s*gb\s+(?:de\s+)?(?:memória\s+)?ram\b', False),
        ("armazenamento", r'(\d{1,5})\s*gb\s+(?:de\s+)?armazenamento\b', False),
    )
    ambiguo = bool(re.search(r"\b(?:ou|alternativ[ao]s?|entre)\b", texto))
    aceitos, pendentes, conflitos = [], [], []
    for campo, padrao, exato in regras:
        achados = list(re.finditer(padrao, texto))
        if not achados:
            continue
        if len({m[1] for m in achados}) != 1 or ambiguo:
            pendentes.append(TECNICOS[campo])
            continue
        esperado = Decimal(achados[0][1].replace(",", "."))
        valor = item.get(campo)
        minimo = re.search(r"(?:mínim[oa]|a partir de|pelo menos)\D{0,15}$", texto[:achados[0].start()])
        if not valor:
            pendentes.append(TECNICOS[campo])
        elif Decimal(valor) == esperado or (not exato or minimo) and Decimal(valor) >= esperado:
            aceitos.append(TECNICOS[campo])
        else:
            conflitos.append(f"{TECNICOS[campo]}: {valor} no catálogo, {esperado} no texto")
    for campo in ("camera", "microfone"):
        palavra = {"camera": "câmera", "microfone": "microfone"}[campo]
        if not re.search(rf"\b{palavra}s?\s+integrad[ao]s?\b", texto):
            continue
        valor = item.get(campo)
        if ambiguo or not valor or re.search(rf"\bsem\s+{palavra}", texto):
            pendentes.append(TECNICOS[campo])
        elif valor == "Sim":
            aceitos.append(TECNICOS[campo])
        else:
            conflitos.append(TECNICOS[campo])
    resolucao = re.search(r"\b(\d{3,4})\s*[×x]\s*(\d{3,4})\b", texto)
    if resolucao or re.search(r"\b4k\b", texto):
        esperado = tuple(resolucao.groups()) if resolucao else ("3840", "2160")
        valor = re.findall(r"\d+", item.get("resolucao") or "")
        if ambiguo or len(valor) != 2 or tuple(valor) != esperado:
            pendentes.append(TECNICOS["resolucao"])
        else:
            aceitos.append(TECNICOS["resolucao"])
    if conflitos:
        return "Divergência técnica", conflitos
    if pendentes or not aceitos:
        return "Requer revisão", pendentes
    return "Potencial", aceitos


def triagem_servico(texto, item):
    """Sinaliza unidades explícitas sem presumir cobertura de todo o escopo."""
    texto = texto.casefold()
    unidades = {
        "km": r"quil[oô]metr[oa]s?(?: efetivamente)? rodad[oa]s?|km rodad[oa]s?",
        "mensalidade": r"mensalidades?",
        "hora": r"horas?(?:[- ]técnicas?| de consultoria| trabalhadas?)",
        "diária": r"diárias?",
    }
    exigidas = {nome for nome, padrao in unidades.items() if re.search(rf"\b(?:{padrao})\b", texto)}
    oferta = (item.get("unidade") or "").strip().casefold()
    oferta = {"mês": "mensalidade", "mes": "mensalidade", "h": "hora",
              "quilômetro": "km", "quilometro": "km", "dia": "diária"}.get(oferta, oferta)
    if not exigidas:
        return "Requer revisão", ["Confirme escopo, unidade de medição e condições de execução"]
    if len(exigidas) > 1:
        return "Requer revisão", ["Objeto com várias unidades: " + ", ".join(sorted(exigidas))]
    esperada = next(iter(exigidas))
    reconhecida = any(re.fullmatch(padrao, oferta) for padrao in unidades.values()) or oferta in unidades
    atende = oferta == esperada or re.fullmatch(unidades[esperada], oferta)
    if reconhecida and not atende:
        return "Divergência técnica", [f"Unidade cadastrada: {oferta}; unidade no texto: {esperada}"]
    if atende:
        return "Requer revisão", [f"Unidade coincide: {esperada}. Confirme o restante do escopo"]
    return "Requer revisão", [f"Unidade no texto: {esperada}. Confira a medição cadastrada"]


def contexto_ia(reg, linhas):
    """Só envia fichas que coincidem com a oportunidade; exclui valores e fornecedores."""
    import radar_itens

    candidatos = produtos_radar(itens(ativos=True))
    selecionados = []
    for produto in candidatos:
        if not (radar_itens.casar_objeto(reg, produto) or
                any(radar_itens.casar_item(linha, produto) for linha in linhas)):
            continue
        item = produto["portfolio"]
        campos = SERVICO if item["tipo"] == "Serviço" else ("marca", "modelo", *TECNICOS)
        selecionados.append({k: item.get(k) for k in ("nome", "tipo", "unidade", *campos, "ficha", "datasheet")})
    if not selecionados:
        return ""
    return ("Fichas técnicas candidatas do Portfólio. Compare por item com o edital, cite evidências, "
            "aponte divergências e informações ausentes. Correspondência textual não comprova conformidade.\n"
            + json.dumps(selecionados, ensure_ascii=False))
