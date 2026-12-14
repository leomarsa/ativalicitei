"""Pesquisa comercial e lançamento de ofertas confirmadas no Mapa de Cotação."""
import queue
import re
import threading
import tkinter as tk
from datetime import date
from decimal import Decimal, InvalidOperation
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from urllib.parse import urlsplit

import copiloto_contexto as CC
import copiloto_ia as CI
import database

CAMPOS = ("nome", "razao_social", "cnpj", "cep", "logradouro", "numero", "complemento",
          "bairro", "municipio", "uf", "telefone", "email", "website")


def _digitos(texto):
    return "".join(c for c in texto if c in "0123456789")


def _url(texto):
    try:
        p = urlsplit(texto)
        return p.scheme in ("https", "http") and bool(p.hostname)
    except ValueError:
        return False


def validar(resultado):
    oferta = resultado.get("oferta")
    if not isinstance(oferta, dict) or not isinstance(oferta.get("fornecedor"), dict):
        return None
    if oferta.get("aderencia") not in ("comprovada", "pendente"):
        return None
    dados = {k: str(oferta["fornecedor"].get(k) or "").strip() for k in CAMPOS}
    if any(not dados[k] for k in CAMPOS if k != "complemento"):
        return None
    cnpj = _digitos(dados["cnpj"])
    if len(cnpj) != 14 or len(set(cnpj)) == 1:
        return None
    for n, pesos in ((12, (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)),
                     (13, (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2))):
        resto = sum(int(d) * p for d, p in zip(cnpj, pesos)) % 11
        if int(cnpj[n]) != (11 - resto if resto >= 2 else 0):
            return None
    if (len(_digitos(dados["cep"])) != 8 or len(_digitos(dados["telefone"])) < 10
            or len(dados["uf"]) != 2 or "@" not in dados["email"] or not _url(dados["website"])):
        return None
    valores = {k: str(oferta.get(k) or "").strip() for k in
               ("marca", "modelo", "preco", "link", "fonte_cadastro", "observacoes", "pagamento")}
    citadas = {f["url"].rstrip("/") for f in resultado.get("fontes", [])}
    if any(not _url(valores[k]) or valores[k].rstrip("/") not in citadas
           for k in ("link", "fonte_cadastro")) or not valores["modelo"]:
        return None
    try:
        preco = Decimal(valores["preco"])
        if not preco.is_finite() or not 0 < preco < 10**9 or preco != preco.quantize(Decimal("0.01")):
            return None
    except InvalidOperation:
        return None
    dados.update(nome=dados["nome"].upper(), uf=dados["uf"].upper(),
                 cnpj=f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}")
    return dict(valores, fornecedor=dados, preco=format(preco, ".2f"), aderencia=oferta["aderencia"])


def gravar(ctx, ofertas):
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
            atuais = con.execute("SELECT posicao, link FROM cotacoes WHERE item_id=?", (item["id"],)).fetchall()
            if any(r["link"] and r["link"].rstrip("/") == o["link"].rstrip("/") for r in atuais):
                continue
            ocupado = {r["posicao"] for r in atuais}
            pos = next((n for n in (1, 2, 3) if n not in ocupado), None)
            if pos is None:
                pendentes.append(str(item["numero_item"]))
                continue
            f = o["fornecedor"]
            existentes = con.execute(
                "SELECT * FROM fornecedores WHERE replace(replace(replace(cnpj,'.',''),'/',''),'-','')=? ORDER BY id",
                (_digitos(f["cnpj"]),)).fetchall()
            if existentes:
                fornecedor_id = existentes[0]["id"]
                faltantes = [k for k in CAMPOS if k != "cnpj" and not str(existentes[0][k] or "").strip() and f[k]]
                if faltantes:
                    con.execute("UPDATE fornecedores SET " + ", ".join(k + "=?" for k in faltantes)
                                + " WHERE id=?", (*[f[k] for k in faltantes], fornecedor_id))
            else:
                fornecedor_id = con.execute(
                    "INSERT INTO fornecedores (" + ", ".join(CAMPOS) + ") VALUES ("
                    + ", ".join("?" for _ in CAMPOS) + ")", tuple(f[k] for k in CAMPOS)).lastrowid
            con.execute("""INSERT INTO cotacoes
                (item_id,posicao,fornecedor_id,marca,modelo,preco_unit,link,observacoes,condicao_pagamento,data_cotacao)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (item["id"], pos, fornecedor_id, o["marca"], o["modelo"], o["preco"], o["link"],
                 f"Pesquisa preliminar com IA. {o['observacoes']} Cadastro: {o['fonte_cadastro']}",
                 o["pagamento"], date.today().isoformat()))
            salvos.append(str(item["numero_item"]))
    return salvos, pendentes


def ler_pdfs(documentos, parar, aviso):
    from pypdf import PdfReader

    from ocr_documentos import OCRDocumento

    ocr = OCRDocumento()
    saida, tamanho = [], 0
    for doc in documentos:
        titulo = doc["titulo"]
        aviso(f"Lendo {titulo}.")
        caminho = doc.get("arquivo_local") or ""
        if not caminho.lower().endswith(".pdf"):
            raise ValueError(f"{titulo}: disponibilize o documento oficial em PDF.")
        paginas = []
        pdf_ocr = None
        try:
            for n, pagina in enumerate(PdfReader(caminho).pages, 1):
                if parar.is_set():
                    return []
                texto = " ".join((pagina.extract_text() or "").split())
                if not texto and pagina.images:
                    aviso(f"Reconhecendo texto na página {n} de {titulo} (OCR local).")
                    if pdf_ocr is None:
                        from pypdfium2 import PdfDocument
                        pdf_ocr = PdfDocument(caminho)
                    texto = ocr.reconhecer(pdf_ocr, n - 1)
                    if not texto:
                        raise ValueError(f"{titulo}, página {n}: o OCR não conseguiu reconhecer texto.")
                if not texto:
                    continue
                trecho = f"[p. {n}] {texto}"
                tamanho += len(trecho) + 1
                if tamanho > 160000:
                    raise ValueError("Os PDFs excedem o limite de texto desta pesquisa. Disponibilize o edital e o Termo de Referência em arquivos menores.")
                paginas.append(trecho)
        finally:
            if pdf_ocr is not None:
                pdf_ocr.close()
        if not paginas:
            raise ValueError(f"{titulo}: PDF sem texto extraível. Use uma versão com OCR para pesquisar.")
        aviso(f"{titulo}: {len(paginas)} página(s) com texto lido.")
        saida.append({"documento": titulo, "texto": "\n".join(paginas)})
    return saida


def carregar_documentos(ctx, parar, aviso):
    """Recupera PDFs oficiais pelo mesmo fluxo de download do Radar."""
    import radar_api as radar
    import radar_dados as dados

    nc = (ctx.licitacao or {}).get("numero_controle_pncp") or ""
    if not nc:
        return ler_pdfs(ctx.documentos, parar, aviso)

    cfg = dados.configuracao()
    cliente = radar.ClienteHTTP(parar, max(cfg.timeout, 60))
    documentos = dados.documentos(nc)
    if not documentos:
        try:
            chave = re.fullmatch(r"(\d{14})-1-(\d+)/(\d{4})", nc)
            if not chave:
                raise radar.ErroAPI("Número de controle PNCP inválido.")
            cnpj, sequencial, ano = chave.groups()
            lista = radar.documentos(cliente, {"numero_controle": nc, "cnpj": cnpj,
                                               "sequencial": int(sequencial), "ano": int(ano)})
            dados.salvar_documentos(nc, lista)
            documentos = dados.documentos(nc)
        except (radar.ErroAPI, OSError) as exc:
            aviso(f"Não foi possível consultar os anexos do PNCP: {exc}")
    def ordem(doc):
        titulo = radar.sem_acentos(doc["titulo"]).casefold()
        termo = "termo de referencia" in titulo or re.match(r"^tr(?:[^a-z0-9]|$)", titulo)
        prioridade = 0 if termo else 1 if "edital" in titulo else 2
        return prioridade, doc["sequencial"]

    ativos = sorted((d for d in documentos if d["ativo"]), key=ordem)
    principais = [d for d in ativos if ordem(d)[0] < 2]
    pdfs = principais or ativos
    legiveis = []
    for doc in pdfs:
        if parar.is_set():
            break
        if not doc["arquivo_local"]:
            try:
                if urlsplit(doc["url"]).hostname not in ("pncp.gov.br", "www.pncp.gov.br"):
                    raise ValueError(f"{doc['titulo']}: link oficial do PNCP indisponível.")
                aviso(f"Baixando {doc['titulo']} do PNCP.")
                info = radar.baixar(cliente, doc, dados.pasta_documentos(), min(cfg.limite_download_mb, 25))
                dados.marcar_baixado(nc, doc["sequencial"], info)
                doc = dict(doc, arquivo_local=info["arquivo_local"])
            except (radar.ErroAPI, radar.ErroArquivo, OSError) as exc:
                raise ValueError(f"{doc['titulo']}: download indisponível ({exc}).") from exc
        legiveis.append(doc)
    return ler_pdfs(legiveis, parar, aviso)


def abrir(master, ctx, ao_salvar):
    if not ctx.itens or ctx.prazo_encerrado:
        messagebox.showinfo("Cotação com IA", "Selecione uma licitação com itens e prazo aberto.", parent=master)
        return
    motivo = CI.pesquisa_web_disponivel()
    if motivo:
        messagebox.showinfo("Cotação com IA", motivo, parent=master)
        return
    if not messagebox.askokcancel("Cotação com IA",
            "Pesquisar as ofertas dos itens com o Claude? As descrições e os trechos locais do edital serão enviados "
            "ao provedor. Ao final, o sistema cadastrará os fornecedores identificados e lançará as ofertas aprovadas pelos critérios da pesquisa em posições livres.", parent=master):
        return
    janela = tk.Toplevel(master)
    janela.title("Cotação com IA")
    janela.transient(master)
    janela.grab_set()
    status = tk.StringVar(master=janela, value="Lendo os documentos locais do edital…")
    ttk.Label(janela, textvariable=status).pack(fill="x", padx=12, pady=8)
    andamento = tk.DoubleVar(master=janela, value=0)
    percentual = tk.StringVar(master=janela, value="0%")
    faixa = ttk.Frame(janela)
    faixa.pack(fill="x", padx=12, pady=(0, 8))
    ttk.Label(faixa, textvariable=percentual, width=5, anchor="e").pack(side="right")
    ttk.Progressbar(faixa, variable=andamento, maximum=100).pack(side="left", fill="x", expand=True)
    total = len(ctx.itens)

    def progresso(valor):
        andamento.set(valor)
        percentual.set(f"{int(valor)}%")

    previa = ScrolledText(janela, width=76, height=15, wrap="word", state="disabled")
    previa.pack(fill="both", expand=True, padx=12)
    acoes = ttk.Frame(janela)
    acoes.pack(fill="x", padx=12, pady=8)
    parar = threading.Event()
    fila = queue.Queue()
    ofertas = []

    def fechar():
        parar.set()
        janela.destroy()

    botao = ttk.Button(acoes, text="Cancelar", command=fechar)
    botao.pack(side="right")
    janela.protocol("WM_DELETE_WINDOW", fechar)

    def pesquisar():
        try:
            documentos = carregar_documentos(ctx, parar, lambda texto: fila.put(("linha", texto)))
            if not documentos:
                raise ValueError("Nenhum PDF oficial com texto legível ficou disponível. Confira os anexos do edital e do Termo de Referência.")
            fila.put(("progresso", 10))
            for n, item in enumerate(ctx.itens, 1):
                if parar.is_set():
                    break
                fila.put(("status", f"Pesquisando item {n} de {len(ctx.itens)}…"))
                resultado = CI.pesquisar_fornecedores_web(item, ctx, oferta=True, documentos=documentos)
                fila.put(("item", (item, validar(resultado), resultado.get("aviso"))))
                fila.put(("progresso", 10 + 80 * n / total))
        except Exception as exc:
            fila.put(("falha", f"Pesquisa interrompida: {exc}"))
        else:
            fila.put(("fim", None))

    def linha(texto):
        previa.configure(state="normal")
        previa.insert("end", texto + "\n\n")
        previa.configure(state="disabled")
        previa.see("end")

    def concluir():
        if parar.is_set():
            return
        try:
            salvos, pendentes = gravar(ctx, ofertas)
        except Exception as exc:
            status.set("As ofertas não foram gravadas")
            linha(str(exc))
            botao.configure(text="Fechar")
            return
        progresso(100)
        botao.configure(text="Fechar")
        status.set(f"Pesquisa concluída · {len(salvos)} nova(s) cotação(ões)")
        if salvos:
            linha("Preços gravados nos itens " + ", ".join(salvos) + ".")
            ao_salvar()
        if pendentes:
            linha("Itens indisponíveis para gravação: " + ", ".join(pendentes) + ".")
        if not salvos and not pendentes:
            linha("As ofertas encontradas já estavam cadastradas.")

    linha("Consultando e lendo os anexos oficiais do edital.")

    def ler():
        while not fila.empty():
            evento, dado = fila.get_nowait()
            if evento == "fim":
                if ofertas:
                    status.set("Cadastrando fornecedores e lançando preços…")
                    linha(f"Gravando {len(ofertas)} oferta(s) com fornecedor validado.")
                    janela.after(120, concluir)
                else:
                    progresso(100)
                    botao.configure(text="Fechar")
                    status.set("Pesquisa concluída · nenhuma oferta elegível para gravação")
                return
            if evento == "falha":
                status.set("Pesquisa interrompida · nenhuma oferta gravada")
                botao.configure(text="Fechar")
                linha(dado)
                return
            if evento == "status":
                status.set(dado)
                linha(dado)
            elif evento == "progresso":
                progresso(dado)
            elif evento == "linha":
                linha(dado)
            else:
                item, oferta, aviso = dado
                numero = item["numero_item"]
                if oferta:
                    ofertas.append((item, oferta))
                    f = oferta["fornecedor"]
                    linha(f"Item {numero} · {item['quantidade']} {item['unidade']} · teto R$ {item['valor_max_unit']}\n"
                          f"{oferta['marca']} {oferta['modelo']} · R$ {oferta['preco']} por unidade\n"
                          f"{f['nome']} · {f['cnpj']} · {f['municipio']}/{f['uf']}\n"
                          f"{oferta['link']}\nAderência: {oferta['aderencia']}. {oferta['observacoes']}")
                else:
                    linha(f"Item {numero} · {aviso or 'Oferta com vendedor, preço e cadastro verificáveis não encontrada.'}")
        janela.after(120, ler)

    threading.Thread(target=pesquisar, daemon=True).start()
    ler()
