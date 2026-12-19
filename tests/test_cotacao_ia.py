"""Cotação com IA: leitura do edital/TR (texto nativo, OCR ausente, leitura pelo Claude com autorização), extração
estruturada, cruzamento com os itens, pesquisa simulada e gravação. Banco isolado e cliente da API simulado:
nenhuma chamada real à Anthropic ou ao PNCP.

PDFs reais (opcionais, fora do repositório): defina ATIVALICITEI_PDF_TEXTO (PDF com texto) e
ATIVALICITEI_PDF_TR_PETI (TR_COMPRA_D_PETI da DL 005/SMSOCIAL, digitalizado) para rodar TestPdfsReais."""

import isolamento  # noqa: F401,I001 - isola o ambiente real; precisa ser o primeiro import
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

from apoio_automacao import BaseBanco  # noqa: E402

import copiloto_contexto as CC  # noqa: E402
import copiloto_dados as CD  # noqa: E402
import cotacao_ia_fluxo as F  # noqa: E402
import database  # noqa: E402
import ia_provedores as IP  # noqa: E402
import leitura_edital as LE  # noqa: E402

CNPJ = "11.222.333/0001-81"


# --------------------------------------------------------------------------
# PDFs sintéticos
# --------------------------------------------------------------------------

def pdf_texto(caminho, paginas):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(caminho, pagesize=A4)
    for texto in paginas:
        y = 800
        for ln in texto.split("\n"):
            c.drawString(40, y, ln)
            y -= 16
        c.showPage()
    c.save()


def pdf_digitalizado(caminho, n_paginas):
    """PDF só com imagens (sem camada de texto), como um documento escaneado."""
    from PIL import Image, ImageDraw
    imagens = []
    for i in range(n_paginas):
        im = Image.new("RGB", (620, 877), "white")
        ImageDraw.Draw(im).text((40, 40), f"PAGINA DIGITALIZADA {i + 1}", fill="black")
        imagens.append(im)
    imagens[0].save(caminho, "PDF", save_all=True, append_images=imagens[1:], resolution=72)


# --------------------------------------------------------------------------
# Cliente da API simulado
# --------------------------------------------------------------------------

class Bloco:
    type = "text"

    def __init__(self, text):
        self.text = text


class Uso:
    input_tokens, output_tokens = 1200, 300


class Mensagem:
    def __init__(self, texto, stop="end_turn"):
        self.content = [Bloco(texto)]
        self.stop_reason = stop
        self.usage = Uso()


class Fluxo:
    def __init__(self, resposta):
        self.resposta = resposta

    def __enter__(self):
        if isinstance(self.resposta, Exception):
            raise self.resposta
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.resposta


class ClienteFalso:
    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.pedidos = []
        self.messages = self

    def stream(self, **kw):
        self.pedidos.append(kw)
        r = self.respostas.pop(0) if len(self.respostas) > 1 else self.respostas[0]
        return Fluxo(r)


def campo(valor, arquivo, pagina, situacao="legivel"):
    return {"valor": valor, "situacao": situacao, "arquivo": arquivo, "pagina": pagina}


def item_extraido(numero, descricao, qtd, un, arquivo, pagina, requisitos=(), modelo=None):
    return {"numero": campo(numero, arquivo, pagina), "quantidade": campo(qtd, arquivo, pagina),
            "unidade": campo(un, arquivo, pagina), "descricao": campo(descricao, arquivo, pagina),
            "modelo_referencia": campo(modelo, arquivo, pagina, "legivel" if modelo else "ausente"),
            "garantia": campo("12 meses", arquivo, pagina),
            "prazo_entrega": campo(None, None, None, "ausente"), "local_entrega": campo(None, None, None, "ausente"),
            "requisitos": [dict({"obrigatorio": True, "situacao": "legivel", "arquivo": arquivo, "pagina": pagina}, **r)
                           for r in requisitos],
            "acessorios": [], "certificacoes": [], "observacoes": ""}


def resposta(itens, ilegiveis=()):
    return Mensagem(json.dumps({"itens": itens, "paginas_ilegiveis": list(ilegiveis), "observacoes": ""}))


class Provedor:
    nome, modelo, tipo, modalidade = "Claude — Anthropic", "claude-teste", "anthropic", "paga"
    max_tokens, limite_tokens_mes, limite_custo_mes = 4000, None, None
    custo_entrada_1m = custo_saida_1m = None


# --------------------------------------------------------------------------
# Base com banco isolado
# --------------------------------------------------------------------------

class Base(BaseBanco):
    def setUp(self):
        super().setUp()
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta, True)
        con = database.conexao()
        with con:
            self.lid = con.execute("INSERT INTO licitacoes (numero, orgao) VALUES ('DL 005/SMSOCIAL', 'Município')").lastrowid
            for n, desc, q, un, teto in (("1", "CAIXA DE SOM ATIVA 300W ALTO-FALANTE 15 POLEGADAS", "1", "UN", "1860.93"),
                                         ("2", "MICROFONE PROFISSIONAL COM FIO DINAMICO", "2", "UN", "382.82")):
                con.execute("INSERT INTO itens (licitacao_id, numero_item, descricao, quantidade, unidade, valor_max_unit) "
                            "VALUES (?,?,?,?,?,?)", (self.lid, n, desc, q, un, teto))
        self.itens = [dict(r) for r in con.execute("SELECT * FROM itens WHERE licitacao_id=? ORDER BY id", (self.lid,))]
        self.ctx = CC.montar("cotacoes", self.lid, itens=self.itens)
        import cadastro_cnpj
        self.consultar_real = cadastro_cnpj.consultar
        p = mock.patch.object(cadastro_cnpj, "consultar", return_value=None)   # nunca consulta a rede nos testes
        p.start()
        self.addCleanup(p.stop)
        for alvo, valor in ((IP, "elegibilidade"), (IP, "registrar"), (CD, "registrar_consumo")):
            p = mock.patch.object(alvo, valor, return_value=None)
            p.start()
            self.addCleanup(p.stop)

    def caminho(self, nome):
        return os.path.join(self.pasta, nome)

    def itens_ok(self, arquivo, pagina):
        return [item_extraido("1", "CAIXA DE SOM ATIVA 300W RMS ALTO-FALANTE 15 POLEGADAS", "1", "UN", arquivo, pagina,
                              [{"texto": "Potência mínima de 300 W RMS"}], modelo="ATIVA CSX300"),
                item_extraido("2", "MICROFONE PROFISSIONAL DINAMICO COM FIO", "2", "UN", arquivo, pagina,
                              [{"texto": "Cabo de no mínimo 5 m"}])]


# --------------------------------------------------------------------------
# Leitura local
# --------------------------------------------------------------------------

class TestLeituraLocal(Base):
    def test_pdf_com_texto_nao_precisa_do_claude(self):
        c = self.caminho("tr.pdf")
        pdf_texto(c, ["TERMO DE REFERENCIA - ITEM 1 CAIXA DE SOM ATIVA 300W", "ITEM 2 MICROFONE PROFISSIONAL COM FIO"])
        d = LE.ler_local("TR", c, usar_ocr=False)
        self.assertEqual(d.total_paginas, 2)
        self.assertEqual(sorted(d.paginas), [1, 2])
        self.assertEqual(d.sem_texto, [])

    def test_digitalizado_sem_ocr_marca_paginas_para_o_claude(self):
        c = self.caminho("tr.pdf")
        pdf_digitalizado(c, 3)
        avisos = []
        with mock.patch.object(LE, "ocr_disponivel", return_value=False):
            d = LE.ler_local("TR", c, aviso=avisos.append)
        self.assertEqual(d.sem_texto, [1, 2, 3])
        self.assertEqual(d.paginas, {})

    def test_falha_de_importacao_do_ocr_vira_leitura_pelo_claude(self):
        class OCRQuebrado:
            def reconhecer(self, *a):
                raise RuntimeError("OCR indisponível nesta instalação")
        c = self.caminho("tr.pdf")
        pdf_digitalizado(c, 2)
        avisos = []
        d = LE.ler_local("TR", c, aviso=avisos.append, ocr=OCRQuebrado(), usar_ocr=True)
        self.assertEqual(d.sem_texto, [1, 2])
        self.assertTrue(any("OCR indisponível" in a for a in avisos))

    def test_ocr_local_quando_disponivel(self):
        class OCRFalso:
            def reconhecer(self, doc, i):
                return f"ITEM {i + 1} TEXTO RECONHECIDO PELO OCR LOCAL COM SUCESSO"
        c = self.caminho("tr.pdf")
        pdf_digitalizado(c, 2)
        d = LE.ler_local("TR", c, ocr=OCRFalso(), usar_ocr=True)
        self.assertEqual(d.ocr, [1, 2])
        self.assertEqual(d.sem_texto, [])

    def test_pdf_com_titulo_sem_extensao(self):
        c = self.caminho("TR_COMPRA_D_PETI")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W POTENCIA"])
        self.assertTrue(LE.e_pdf(c))
        with open(self.caminho("anexo.rar"), "wb") as fh:
            fh.write(b"Rar!\x1a\x07\x00")
        self.assertFalse(LE.e_pdf(self.caminho("anexo.rar")))

    def test_divisao_preserva_numeracao_original(self):
        c = self.caminho("grande.pdf")
        pdf_digitalizado(c, 25)
        partes = LE.partes_pdf(c, list(range(1, 26)))
        self.assertEqual([p for _, p in partes], [list(range(1, 21)), list(range(21, 26))])
        from pypdf import PdfReader
        import io
        self.assertEqual(len(PdfReader(io.BytesIO(partes[1][0])).pages), 5)
        # limite de bytes pequeno: divide ao meio até caber
        partes = LE.partes_pdf(c, [3, 4, 5, 6], max_bytes=len(partes[1][0]) // 3)
        self.assertEqual(sum(len(p) for _, p in partes), 4)
        self.assertTrue(all(p == sorted(p) for _, p in partes))


# --------------------------------------------------------------------------
# Leitura pelo Claude e extração
# --------------------------------------------------------------------------

class TestLeituraClaude(Base):
    def doc_digitalizado(self, n=3, nome="TR_COMPRA_D_PETI"):
        c = self.caminho(nome + ".pdf")
        pdf_digitalizado(c, n)
        with mock.patch.object(LE, "ocr_disponivel", return_value=False):
            return LE.ler_local(nome, c)

    def test_envia_pdf_como_document_com_autorizacao(self):
        d = self.doc_digitalizado()
        cliente = ClienteFalso([resposta(self.itens_ok("TR_COMPRA_D_PETI", 2))])
        pedidos = []
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: pedidos.append(l) or True)
        self.assertEqual(pedidos[0][0]["arquivo"], "TR_COMPRA_D_PETI")
        self.assertEqual(pedidos[0][0]["paginas"], [1, 2, 3])
        conteudo = cliente.pedidos[0]["messages"][0]["content"]
        doc = next(b for b in conteudo if b["type"] == "document")
        self.assertEqual(doc["source"]["type"], "base64")
        self.assertEqual(doc["source"]["media_type"], "application/pdf")
        self.assertIn("páginas originais 1–3", " ".join(b.get("text", "") for b in conteudo))
        self.assertIn("json_schema", json.dumps(cliente.pedidos[0]["output_config"]))
        self.assertEqual([i["numero"]["valor"] for i in r["itens"]], ["1", "2"])
        self.assertEqual(r["itens"][0]["requisitos"][0]["pagina"], 2)

    def test_pagina_fora_da_parte_enviada_vira_pendente(self):
        d = self.doc_digitalizado(25)
        itens = self.itens_ok("TR_COMPRA_D_PETI", 22)       # página 22 não está na 1ª parte (1–20)
        cliente = ClienteFalso([resposta(itens), resposta([])])
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertEqual(len(cliente.pedidos), 2)
        textos = [" ".join(b.get("text", "") for b in p["messages"][0]["content"]) for p in cliente.pedidos]
        self.assertIn("páginas originais 21–25", textos[1])
        self.assertIn("página 1 do PDF anexado = página original 21", textos[1])
        req = r["itens"][0]["requisitos"][0]
        self.assertIsNone(req["pagina"])
        self.assertEqual(req["situacao"], "pendente")

    def test_envio_recusado_interrompe_com_documento_pendente(self):
        d = self.doc_digitalizado()
        cliente = ClienteFalso([resposta([])])
        with self.assertRaises(LE.LeituraInterrompida) as e:
            LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: False)
        self.assertEqual(e.exception.pendentes, ["TR_COMPRA_D_PETI"])
        self.assertIn("não autorizado", str(e.exception))
        self.assertEqual(cliente.pedidos, [])

    def test_resposta_ilegivel(self):
        d = self.doc_digitalizado()
        cliente = ClienteFalso([Mensagem("Não consegui ler o documento.")])
        with self.assertRaises(LE.LeituraInterrompida) as e:
            LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertIn("ilegível", str(e.exception))
        self.assertEqual(e.exception.pendentes, ["TR_COMPRA_D_PETI"])

    def test_sem_internet_ou_provedor_indisponivel(self):
        class APIConnectionError(Exception):
            pass
        d = self.doc_digitalizado()
        cliente = ClienteFalso([APIConnectionError("rede")])
        with self.assertRaises(LE.LeituraInterrompida) as e:
            LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertIn("sem conexão", str(e.exception))
        self.assertEqual(e.exception.pendentes, ["TR_COMPRA_D_PETI"])

    def test_cache_evita_reenvio_e_nova_autorizacao(self):
        d = self.doc_digitalizado()
        cliente = ClienteFalso([resposta(self.itens_ok("TR_COMPRA_D_PETI", 1))])
        LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        cliente2 = ClienteFalso([AssertionError("não deveria chamar")])
        r = LE.extrair([d], self.itens, Provedor(), cliente2, autorizar=lambda l: self.fail("pediu de novo"))
        self.assertEqual(len(r["itens"]), 2)
        self.assertEqual(cliente2.pedidos, [])

    def test_texto_nativo_nao_pede_autorizacao_de_pdf(self):
        c = self.caminho("edital.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W", "ITEM 2 MICROFONE"])
        d = LE.ler_local("Edital", c, usar_ocr=False)
        cliente = ClienteFalso([resposta(self.itens_ok("Edital", 1))])
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: self.fail("não há PDF a enviar"))
        conteudo = cliente.pedidos[0]["messages"][0]["content"]
        self.assertFalse(any(b["type"] == "document" for b in conteudo))
        self.assertIn("[ARQUIVO: Edital | PÁGINA ORIGINAL: 1]", conteudo[0]["text"])
        self.assertEqual(conteudo[0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(len(r["itens"]), 2)

    def test_esquema_sem_tipos_uniao(self):
        """HTTP 400 real (3.6.1): "Schemas contains too many parameters with union types (30 ...)"."""
        self.assertEqual(LE.tipos_uniao(LE.ESQUEMA_EXTRACAO), 0)
        self.assertEqual(LE.tipos_uniao({"a": {"type": ["string", "null"]}, "b": {"anyOf": []}}), 2)
        d = self.doc_digitalizado()
        cliente = ClienteFalso([resposta(self.itens_ok("TR_COMPRA_D_PETI", 1))])
        LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        esquema = cliente.pedidos[0]["output_config"]["format"]["schema"]
        self.assertEqual(LE.tipos_uniao(esquema), 0)

    def test_vazio_e_pagina_zero_viram_ausente_e_sem_fonte(self):
        d = self.doc_digitalizado()
        ext = self.itens_ok("TR_COMPRA_D_PETI", 1)
        ext[0]["garantia"] = campo("", "", 0, "ausente")
        ext[0]["requisitos"].append({"texto": "Alça para transporte", "obrigatorio": True, "situacao": "legivel",
                                     "arquivo": "", "pagina": 0})
        cliente = ClienteFalso([resposta(ext)])
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertEqual(r["itens"][0]["garantia"]["valor"], None)
        req = r["itens"][0]["requisitos"][1]
        self.assertEqual((req["pagina"], req["situacao"]), (None, "pendente"))

    def test_requisicao_recusada_pela_api(self):
        class BadRequestError(Exception):
            status_code = 400
            body = {"error": {"type": "invalid_request_error", "message": "Schemas contains too many parameters"}}
        c = self.caminho("edital.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W"])
        d = LE.ler_local("Edital", c, usar_ocr=False)
        with self.assertRaises(LE.LeituraInterrompida) as e:
            LE.extrair([d], self.itens, Provedor(), ClienteFalso([BadRequestError()]), autorizar=lambda l: True)
        self.assertIn("extração pelo Claude indisponível", str(e.exception))
        self.assertIn("HTTP 400", str(e.exception))

    def test_resposta_cortada_divide_os_itens(self):
        """Erro real (3.6.2): "resposta interrompida pelo limite de tokens" com 10 itens num só pedido."""
        c = self.caminho("edital.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W", "ITEM 2 MICROFONE"])
        d = LE.ler_local("Edital", c, usar_ocr=False)
        ok = self.itens_ok("Edital", 1)
        cliente = ClienteFalso([Mensagem('{"itens": [', stop="max_tokens"), resposta(ok[:1]), resposta(ok[1:])])
        avisos = []
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True, aviso=avisos.append)
        self.assertEqual(len(cliente.pedidos), 3)
        pedidos = [" ".join(b.get("text", "") for b in p["messages"][0]["content"]) for p in cliente.pedidos]
        self.assertIn("SOMENTE os itens de número 1, 2", pedidos[0])
        self.assertIn("SOMENTE os itens de número 1.", pedidos[1])
        self.assertIn("SOMENTE os itens de número 2.", pedidos[2])
        self.assertEqual([i["numero"]["valor"] for i in r["itens"]], ["1", "2"])
        self.assertTrue(any("dividindo" in a for a in avisos))
        self.assertGreaterEqual(cliente.pedidos[0]["max_tokens"], 32000)

    def test_itens_em_grupos(self):
        c = self.caminho("edital.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W", "ITEM 2 MICROFONE"])
        d = LE.ler_local("Edital", c, usar_ocr=False)
        cliente = ClienteFalso([resposta(self.itens_ok("Edital", 1))])
        with mock.patch.object(LE, "ITENS_POR_PEDIDO", 1):
            LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertEqual(len(cliente.pedidos), 2)

    def test_um_item_ainda_cortado_interrompe(self):
        c = self.caminho("edital.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W"])
        d = LE.ler_local("Edital", c, usar_ocr=False)
        cliente = ClienteFalso([Mensagem("{", stop="max_tokens")])
        with self.assertRaises(LE.LeituraInterrompida) as e:
            LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertIn("cortada pelo limite de tokens", str(e.exception))
        self.assertEqual(len(cliente.pedidos), 2)                 # [1,2] cortado → [1] cortado → interrompe

    def test_limite_de_tokens_do_copiloto(self):
        d = self.doc_digitalizado()
        cliente = ClienteFalso([resposta([])])
        with mock.patch.object(CD, "limite_tokens", return_value=1000), \
                mock.patch.object(CD, "tokens_mes", return_value=900):
            with self.assertRaises(LE.LeituraInterrompida) as e:
                LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: True)
        self.assertIn("limite mensal", str(e.exception))
        self.assertEqual(cliente.pedidos, [])


# --------------------------------------------------------------------------
# Cruzamento
# --------------------------------------------------------------------------

class TestCruzamento(Base):
    def test_divergencia_de_quantidade_vale_o_documento(self):
        ext = self.itens_ok("TR", 3)
        ext[1]["quantidade"] = campo("4", "TR", 3)
        r = LE.cruzar(self.itens, LE.mesclar([{"itens": ext}]))
        self.assertFalse(r[1]["pendente"])
        self.assertIn("quantidade: licitação 2 × documento oficial 4 (TR, p. 3)", r[1]["divergencias"][0])

    def test_requisito_obrigatorio_ilegivel_deixa_pendente_e_segue(self):
        ext = self.itens_ok("TR", 3)
        ext[0]["requisitos"].append({"texto": "Certificação ANATEL", "obrigatorio": True, "situacao": "pendente",
                                     "arquivo": "TR", "pagina": 3})
        r = LE.cruzar(self.itens, LE.mesclar([{"itens": ext}]))
        self.assertTrue(r[0]["pendente"])
        self.assertIn("requisito obrigatório ilegível", r[0]["pendencias"][0])
        self.assertFalse(r[1]["pendente"])

    def test_duvida_na_correspondencia(self):
        ext = self.itens_ok("TR", 3)
        ext[1]["descricao"] = campo("PROJETOR MULTIMIDIA 4000 LUMENS", "TR", 3)
        r = LE.cruzar(self.itens, LE.mesclar([{"itens": ext}]))
        self.assertTrue(r[1]["pendente"])
        self.assertIn("dúvida na correspondência", r[1]["pendencias"][0])

    def test_item_nao_localizado(self):
        r = LE.cruzar(self.itens, LE.mesclar([{"itens": self.itens_ok("TR", 1)[:1]}]))
        self.assertTrue(r[1]["pendente"])

    def test_mescla_de_partes_une_requisitos(self):
        a = self.itens_ok("TR", 1)[:1]
        b = self.itens_ok("TR", 2)[:1]
        b[0]["requisitos"] = [{"texto": "Bluetooth 5.0", "obrigatorio": True, "situacao": "legivel",
                               "arquivo": "TR", "pagina": 2}]
        m = LE.mesclar([{"itens": a}, {"itens": b}])
        self.assertEqual(len(m), 1)
        self.assertEqual({x["texto"] for x in m[0]["requisitos"]}, {"Potência mínima de 300 W RMS", "Bluetooth 5.0"})

    def test_quantidades_brasileiras(self):
        self.assertEqual(str(LE._qtd_documento("1.000 unidades")), "1000")
        self.assertEqual(str(LE._qtd_documento("2,5")), "2.5")
        self.assertEqual(str(LE._qtd_cadastro("2.000")), "2.000")


# --------------------------------------------------------------------------
# Fluxo completo e gravação
# --------------------------------------------------------------------------

def oferta(preco="1500.00", link="https://loja.exemplo.com.br/caixa", nome="Loja Exemplo Ltda"):
    return {"oferta": {"marca": "ATIVA", "modelo": "CSX300", "preco": preco, "link": link,
                       "fonte_cadastro": "https://loja.exemplo.com.br/empresa", "observacoes": "Frete pendente.",
                       "pagamento": "à vista", "aderencia": "comprovada",
                       "fornecedor": {"nome": nome, "razao_social": "loja exemplo comercio ltda", "cnpj": CNPJ,
                                      "cep": "78000-000", "logradouro": "Rua A", "numero": "10", "complemento": "",
                                      "bairro": "Centro", "municipio": "Cuiabá", "uf": "mt",
                                      "telefone": "(65) 3333-4444", "email": "vendas@exemplo.com.br",
                                      "website": "https://loja.exemplo.com.br"}},
            "fontes": [{"url": link}, {"url": "https://loja.exemplo.com.br/empresa"}], "aviso": ""}


class TestFluxo(Base):
    def preparar(self):
        c = self.caminho("TR_COMPRA_D_PETI")                  # título sem extensão, como no PNCP
        pdf_digitalizado(c, 2)
        self.docs = [{"titulo": "TR_COMPRA_D_PETI", "arquivo_local": c}]
        self.cliente = ClienteFalso([resposta(self.itens_ok("TR_COMPRA_D_PETI", 1))])
        self.eventos = []

    def executar(self, pesquisar, parar=None, autorizar=lambda l: True):
        with mock.patch.object(LE, "ocr_disponivel", return_value=False):
            return F.executar(self.ctx, lambda t, d: self.eventos.append((t, d)), parar or threading.Event(),
                              autorizar, cliente=self.cliente, provedor=Provedor(), pesquisar=pesquisar,
                              documentos=self.docs)

    def test_fluxo_completo_grava_e_reutiliza_fornecedor(self):
        self.preparar()
        con = database.conexao()
        with con:
            fid = con.execute("INSERT INTO fornecedores (nome, cnpj) VALUES ('LOJA EXEMPLO LTDA', ?)", (CNPJ,)).lastrowid
        recebidos = []

        def pesquisar(item, ctx, oferta=True, documentos=()):
            recebidos.append(documentos[0])
            return globals()["oferta"]() if item["numero_item"] == "1" else globals()["oferta"](
                preco="400.00", link="https://loja.exemplo.com.br/mic")
        r = self.executar(pesquisar)
        self.assertEqual(recebidos[0]["modelo_referencia"]["valor"], "ATIVA CSX300")
        self.assertEqual(recebidos[0]["requisitos"][0]["fonte"], "TR_COMPRA_D_PETI, p. 1")
        etapas = [d[0] for t, d in self.eventos if t == "etapa"]
        for nome in ("Download", "Leitura local", "Leitura pelo Claude", "Extração", "Pesquisa por item"):
            self.assertIn(nome, etapas)
        self.assertTrue(r["ofertas"][1][1]["acima_teto"])            # 400,00 > teto 382,82
        salvos, pend = F.gravar(self.ctx, r["ofertas"])
        self.assertEqual((salvos, pend), (["1", "2"], []))
        linhas = con.execute("SELECT fornecedor_id, observacoes, preco_unit FROM cotacoes ORDER BY item_id").fetchall()
        self.assertEqual({x["fornecedor_id"] for x in linhas}, {fid})
        self.assertEqual(con.execute("SELECT COUNT(*) FROM fornecedores").fetchone()[0], 1)
        self.assertIn("ACIMA DO TETO", linhas[1]["observacoes"])
        self.assertIn("TR_COMPRA_D_PETI, p. 1", linhas[0]["observacoes"])
        self.assertEqual(con.execute("SELECT razao_social FROM fornecedores").fetchone()[0], "LOJA EXEMPLO COMERCIO LTDA")
        # nova gravação: sem duplicatas
        self.assertEqual(F.gravar(self.ctx, r["ofertas"]), ([], []))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM cotacoes").fetchone()[0], 2)

    def test_preserva_posicoes_ocupadas(self):
        self.preparar()
        con = database.conexao()
        with con:
            outro = con.execute("INSERT INTO fornecedores (nome) VALUES ('OUTRO')").lastrowid
            con.execute("INSERT INTO cotacoes (item_id, posicao, fornecedor_id, preco_unit) VALUES (?,1,?,'1700.00')",
                        (self.itens[0]["id"], outro))
        r = self.executar(lambda item, ctx, oferta=True, documentos=(): globals()["oferta"]()
                          if item["numero_item"] == "1" else {"oferta": None, "aviso": "sem oferta"})
        self.assertEqual(F.gravar(self.ctx, r["ofertas"]), (["1"], []))
        pos = con.execute("SELECT posicao, preco_unit FROM cotacoes WHERE item_id=? ORDER BY posicao",
                          (self.itens[0]["id"],)).fetchall()
        self.assertEqual([(p["posicao"], p["preco_unit"]) for p in pos], [(1, "1700.00"), (2, "1500.00")])
        self.assertEqual(r["pendentes"], {"2": "sem oferta"})

    def test_cancelar_antes_da_gravacao(self):
        self.preparar()
        parar = threading.Event()

        def pesquisar(item, ctx, oferta=True, documentos=()):
            parar.set()                                     # usuário cancelou durante a pesquisa
            return globals()["oferta"]()
        with self.assertRaises(LE.Cancelado):
            self.executar(pesquisar, parar)
        self.assertEqual(database.conexao().execute("SELECT COUNT(*) FROM cotacoes").fetchone()[0], 0)

    def test_recusa_interrompe_sem_pesquisar(self):
        self.preparar()
        with self.assertRaises(LE.LeituraInterrompida) as e:
            self.executar(lambda *a, **k: self.fail("não deveria pesquisar"), autorizar=lambda l: False)
        self.assertEqual(e.exception.pendentes, ["TR_COMPRA_D_PETI"])

    def test_oferta_divergente_e_descartada(self):
        self.preparar()
        o = oferta()
        o["oferta"]["aderencia"] = "divergente"
        r = self.executar(lambda *a, **k: o)
        self.assertEqual(r["ofertas"], [])

    def test_anexo_nao_pdf_fica_fora(self):
        self.preparar()
        rar = self.caminho("edital.rar")
        with open(rar, "wb") as fh:
            fh.write(b"Rar!\x1a\x07\x00")
        self.docs.append({"titulo": "Edital compactado", "arquivo_local": rar})
        self.executar(lambda *a, **k: {"oferta": None, "aviso": ""})
        self.assertTrue(any(t == "linha" and "Edital compactado não é um PDF" in d for t, d in self.eventos))


class TestJanela(Base):
    """Janela de progresso: autorização pedida na thread da interface, etapas e gravação no fim."""

    def setUp(self):
        super().setUp()
        try:
            import tkinter as tk
            self.root = tk.Tk()
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"tkinter indisponível: {exc}")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def rodar(self, executar, gravar_resultado=(["1"], [])):
        import cotacao_ia
        gravados, perguntas = [], []

        def gravar(ctx, ofertas):
            gravados.append(ofertas)
            return gravar_resultado
        with mock.patch.object(cotacao_ia.CI, "pesquisa_web_disponivel", return_value=""), \
                mock.patch.object(cotacao_ia.messagebox, "askokcancel", return_value=True), \
                mock.patch.object(cotacao_ia.messagebox, "askyesno",
                                  side_effect=lambda *a, **k: perguntas.append(a[1]) or True), \
                mock.patch.object(cotacao_ia.F, "executar", executar), \
                mock.patch.object(cotacao_ia, "gravar", gravar):
            cotacao_ia.abrir(self.root, self.ctx, lambda: None)
            import time
            fim = time.monotonic() + 10
            while time.monotonic() < fim and not gravados:
                self.root.update()
                time.sleep(0.02)
            for _ in range(20):
                self.root.update()
        return gravados, perguntas

    def test_autoriza_e_grava(self):
        def executar(ctx, evento, parar, autorizar, **k):
            evento("etapa", ("Download", 2))
            evento("etapa", ("Leitura local", 8))
            ok = autorizar([{"arquivo": "TR_COMPRA_D_PETI", "paginas": [1, 2], "tamanho_kb": 50}])
            evento("etapa", ("Leitura pelo Claude", 20))
            o = F.validar(oferta())
            return {"ofertas": [(self.itens[0], o)] if ok else [], "pendentes": {"2": "requisito ilegível"}}
        gravados, perguntas = self.rodar(executar)
        self.assertIn("TR_COMPRA_D_PETI", perguntas[0])
        self.assertIn("Claude (Anthropic)", perguntas[0])
        self.assertEqual(len(gravados), 1)


class TestRevisao364(Base):
    """3.6.4: correção de OCR "conferir", releitura das páginas pelo Claude, motivo da recusa e limite de buscas."""

    def doc_ocr(self, n=2):
        class OCRFalso:
            def reconhecer(self, doc, i):
                return f"ITEM {i + 1} CAIXA DE SOM ENTRADAS XLR E TRS 1 1/24 TEXTO RECONHECIDO PELO OCR"
        c = self.caminho("TR_COMPRA_D_PETI.pdf")
        pdf_digitalizado(c, n)
        return LE.ler_local("TR_COMPRA_D_PETI", c, ocr=OCRFalso(), usar_ocr=True)

    def test_conferir_nao_bloqueia_e_aparece(self):
        ext = self.itens_ok("TR", 1)
        ext[0]["requisitos"].append({"texto": 'Entradas XLR e TRS 1/4" [OCR: 1½4]', "obrigatorio": True,
                                     "situacao": "conferir", "arquivo": "TR", "pagina": 1})
        r = LE.cruzar(self.itens, LE.mesclar([{"itens": ext}]))
        self.assertFalse(r[0]["pendente"])
        self.assertTrue(any("conferir no documento" in d for d in r[0]["divergencias"]))

    def test_releitura_da_pagina_do_ocr_resolve_pendencia(self):
        d = self.doc_ocr()
        self.assertEqual(d.ocr, [1, 2])
        primeiro = self.itens_ok("TR_COMPRA_D_PETI", 1)
        primeiro[0]["requisitos"].append({"texto": "Entradas TRS 1½4 (ilegível)", "obrigatorio": True,
                                          "situacao": "pendente", "arquivo": "TR_COMPRA_D_PETI", "pagina": 1})
        relido = self.itens_ok("TR_COMPRA_D_PETI", 1)[:1]
        relido[0]["requisitos"].append({"texto": 'Entradas TRS 1/4"', "obrigatorio": True, "situacao": "legivel",
                                        "arquivo": "TR_COMPRA_D_PETI", "pagina": 1})
        cliente = ClienteFalso([resposta(primeiro), resposta(relido)])
        pedidos = []
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: pedidos.append(l) or True)
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(pedidos[0][0]["paginas"], [1])
        self.assertIn("trechos ilegíveis no OCR", pedidos[0][0]["motivo"])
        self.assertTrue(any(b["type"] == "document" for b in cliente.pedidos[1]["messages"][0]["content"]))
        cruz = LE.cruzar(self.itens, r["itens"])
        self.assertFalse(cruz[0]["pendente"], cruz[0]["pendencias"])
        self.assertIn('Entradas TRS 1/4"', [x["texto"] for x in r["itens"][0]["requisitos"]])

    def test_releitura_recusada_mantem_pendente_sem_interromper(self):
        d = self.doc_ocr()
        primeiro = self.itens_ok("TR_COMPRA_D_PETI", 1)
        primeiro[0]["requisitos"].append({"texto": "Entradas TRS 1½4", "obrigatorio": True, "situacao": "pendente",
                                          "arquivo": "TR_COMPRA_D_PETI", "pagina": 2})
        cliente = ClienteFalso([resposta(primeiro)])
        avisos = []
        r = LE.extrair([d], self.itens, Provedor(), cliente, autorizar=lambda l: False, aviso=avisos.append)
        self.assertEqual(len(cliente.pedidos), 1)
        self.assertTrue(LE.cruzar(self.itens, r["itens"])[0]["pendente"])
        self.assertTrue(any("não autorizada" in a for a in avisos))

    def test_motivo_da_recusa_da_oferta(self):
        o = oferta()
        o["oferta"]["fornecedor"]["telefone"] = ""
        self.assertEqual(F.avaliar(o), (None, "cadastro do vendedor incompleto (falta telefone)"))
        o = oferta()
        o["fontes"] = []
        self.assertIn("não veio das páginas consultadas", F.avaliar(o)[1])
        o["urls_ferramentas"] = ["https://loja.exemplo.com.br/caixa", "https://loja.exemplo.com.br/empresa/"]
        self.assertIsNotNone(F.avaliar(o)[0])                 # link aberto pelo web_fetch também vale

    def test_log_informa_limite_e_motivo(self):
        c = self.caminho("tr.pdf")
        pdf_texto(c, ["ITEM 1 CAIXA DE SOM ATIVA 300W", "ITEM 2 MICROFONE"])
        cliente = ClienteFalso([resposta(self.itens_ok("tr", 1))])
        eventos = []
        res = {"oferta": None, "aviso": "sem cadastro", "limite_ferramenta": ["busca"], "fontes": []}
        with mock.patch.object(LE, "ocr_disponivel", return_value=False):
            r = F.executar(self.ctx, lambda t, d: eventos.append((t, d)), threading.Event(), lambda l: True,
                           cliente=cliente, provedor=Provedor(), pesquisar=lambda *a, **k: res,
                           documentos=[{"titulo": "tr", "arquivo_local": c}])
        self.assertIn("Limite de busca por item atingido", r["pendentes"]["1"])

    def test_pesquisa_coleta_urls_das_ferramentas_e_limite(self):
        import copiloto_ia as CI

        class Obj:
            def __init__(self, **k):
                self.__dict__.update(k)
        texto = 'Oferta. {"oferta": null, "aviso": "faltou cadastro"}'
        resp = Obj(stop_reason="end_turn", usage=Obj(input_tokens=10, output_tokens=5), content=[
            Obj(type="web_search_tool_result", content=Obj(type="web_search_tool_result_error",
                                                           error_code="max_uses_exceeded")),
            Obj(type="web_fetch_tool_result", content=Obj(type="web_fetch_result", url="https://loja.exemplo.com.br/x")),
            Obj(type="text", text=texto, citations=[])])
        enviados = []

        class Cli:
            class messages:
                @staticmethod
                def create(**kw):
                    enviados.append(kw)
                    return resp
        with mock.patch.object(CI, "pesquisa_web_disponivel", return_value=""), \
                mock.patch.object(CI, "provedor_busca", return_value=Provedor()):
            r = CI.pesquisar_fornecedores_web(self.itens[0], self.ctx, Cli(), oferta=True, documentos=[{}])
        self.assertEqual(r["limite_ferramenta"], ["busca"])
        self.assertEqual(r["urls_ferramentas"], ["https://loja.exemplo.com.br/x"])
        nomes = [t["name"] for t in enviados[0]["tools"]]
        self.assertEqual(nomes, ["web_search", "web_fetch"])
        self.assertGreaterEqual(enviados[0]["tools"][0]["max_uses"], 8)


class TestCadastroCNPJ(Base):
    """3.6.4: cadastro do vendedor completado pela consulta pública do CNPJ (sem buscas da IA)."""
    RECEITA = {"razao_social": "LOJA EXEMPLO COMERCIO LTDA", "nome_fantasia": "LOJA EXEMPLO", "cep": "78005000",
               "descricao_tipo_de_logradouro": "AVENIDA", "logradouro": "GETULIO VARGAS", "numero": "100",
               "complemento": "", "bairro": "CENTRO", "municipio": "CUIABA", "uf": "MT",
               "ddd_telefone_1": "6533334444", "email": None, "descricao_situacao_cadastral": "ATIVA"}

    def test_completa_endereco_e_telefone_pela_receita(self):
        o = oferta()
        for k in ("razao_social", "cep", "logradouro", "numero", "bairro", "municipio", "uf", "telefone"):
            o["oferta"]["fornecedor"][k] = ""
        o["fontes"] = [{"url": "https://loja.exemplo.com.br/caixa"}]        # página cadastral não citada
        self.assertIsNone(F.avaliar(o)[0])
        res, nota = F.completar_cadastro(o, lambda c: dict(self.RECEITA))
        self.assertIn("situação ATIVA", nota)
        ok, motivo = F.avaliar(res)
        self.assertEqual(motivo, "")
        f = ok["fornecedor"]
        self.assertEqual((f["logradouro"], f["cep"], f["telefone"], f["municipio"]),
                         ("AVENIDA GETULIO VARGAS", "78005-000", "(65) 3333-4444", "CUIABA"))
        self.assertEqual(ok["fonte_cadastro"], "https://brasilapi.com.br/api/cnpj/v1/11222333000181")

    def test_cnpj_baixado_ou_inexistente_recusa(self):
        import cadastro_cnpj as CN
        res, nota = F.completar_cadastro(oferta(), lambda c: dict(self.RECEITA, descricao_situacao_cadastral="BAIXADA"))
        self.assertIn("BAIXADA", nota)
        self.assertIn("CNPJ do vendedor recusado", F.avaliar(res)[1])

        def nao_existe(c):
            raise CN.CNPJNaoEncontrado("CNPJ 11.222.333/0001-81 não encontrado na Receita")
        res, nota = F.completar_cadastro(oferta(), nao_existe)
        self.assertIsNone(F.avaliar(res)[0])

    def test_servico_indisponivel_mantem_dados_da_loja(self):
        res, nota = F.completar_cadastro(oferta(), lambda c: None)
        self.assertIn("indisponível", nota)
        self.assertIsNotNone(F.avaliar(res)[0])

    def test_consulta_http(self):
        import cadastro_cnpj as CN

        class R:
            def __init__(self, st, d=None):
                self.status_code, self._d = st, d

            def json(self):
                return self._d

        class S:
            def __init__(self, r):
                self.r, self.urls = r, []

            def get(self, url, **k):
                self.urls.append(url)
                return self.r
        s = S(R(200, {"razao_social": "X"}))
        self.assertEqual(self.consultar_real("11.222.333/0001-81", sessao=s)["razao_social"], "X")
        self.assertEqual(s.urls, ["https://brasilapi.com.br/api/cnpj/v1/11222333000181"])
        with self.assertRaises(CN.CNPJNaoEncontrado):
            self.consultar_real(CNPJ, sessao=S(R(404)))
        self.assertIsNone(self.consultar_real(CNPJ, sessao=S(R(503))))

    def test_ou_similar_nao_e_conflito(self):
        a = self.itens_ok("TR", 1)[1:]
        b = self.itens_ok("TR", 2)[1:]
        b[0]["descricao"] = campo("MICROFONE PROFISSIONAL DINAMICO COM FIO OU SIMILAR DE QUALIDADE NAO INFERIOR", "TR", 2)
        m = LE.mesclar([{"itens": a}, {"itens": b}])
        self.assertEqual(m[0]["conflitos"], [])
        self.assertIn("OU SIMILAR", m[0]["descricao"]["valor"])
        self.assertFalse(LE.cruzar(self.itens, m)[1]["pendente"])


@unittest.skipUnless(os.environ.get("ATIVALICITEI_PDF_TEXTO") and os.environ.get("ATIVALICITEI_PDF_TR_PETI"),
                     "PDFs reais não informados")
class TestPdfsReais(Base):
    def test_pdf_com_texto(self):
        d = LE.ler_local("TR texto", os.environ["ATIVALICITEI_PDF_TEXTO"], usar_ocr=False)
        self.assertEqual(d.sem_texto, [])
        self.assertGreater(len(d.paginas), 5)

    def test_tr_peti_sem_ocr_vai_para_o_claude_preservando_paginas(self):
        caminho = os.environ["ATIVALICITEI_PDF_TR_PETI"]
        d = LE.ler_local("TR_COMPRA_D_PETI", caminho, usar_ocr=False)
        self.assertEqual(d.sem_texto, list(range(1, d.total_paginas + 1)))
        lotes = LE.montar_lotes([d])
        self.assertEqual([l.paginas_pdf for l in lotes if l.pdf], [list(range(1, d.total_paginas + 1))])
        self.assertLess(len(lotes[0].pdf), LE.MAX_BYTES_PARTE)

    @unittest.skipUnless(LE.ocr_disponivel(), "OCR local não instalado")
    def test_tr_peti_com_ocr_local(self):
        d = LE.ler_local("TR_COMPRA_D_PETI", os.environ["ATIVALICITEI_PDF_TR_PETI"])
        self.assertEqual(d.sem_texto, [])
        self.assertIn("TERMO DE REFER", " ".join(d.paginas.values()).upper())


if __name__ == "__main__":
    unittest.main()
