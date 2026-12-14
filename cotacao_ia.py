"""Pesquisa comercial e lançamento de ofertas confirmadas no Mapa de Cotação."""
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import copiloto_ia as CI
import cotacao_ia_fluxo as F
import leitura_edital as LE
from cotacao_ia_fluxo import CAMPOS, gravar, validar  # noqa: F401  (compatibilidade)


def texto_autorizacao(lista) -> str:
    linhas = [f"• {e['arquivo']} — páginas {', '.join(map(str, e['paginas']))} ({len(e['paginas'])} pág., "
              f"~{e['tamanho_kb']} KB)" + (f"\n   Motivo: {e['motivo']}" if e.get("motivo") else "") for e in lista]
    return ("Estas páginas dos anexos oficiais não puderam ser lidas com segurança no computador (PDF digitalizado "
            "sem OCR local ou com trechos ilegíveis no OCR):\n\n" + "\n".join(linhas) + "\n\n"
            "Para continuar, somente essas páginas serão enviadas como PDF ao provedor Claude (Anthropic), com as "
            "credenciais e os limites de consumo já configurados. Nenhum outro arquivo é enviado.\n\n"
            "Autoriza o envio? Se recusar, o documento ou os itens afetados ficam pendentes.")


def abrir(master, ctx, ao_salvar):
    if not ctx.itens or ctx.prazo_encerrado:
        messagebox.showinfo("Cotação com IA", "Selecione uma licitação com itens e prazo aberto.", parent=master)
        return
    motivo = CI.pesquisa_web_disponivel()
    if motivo:
        messagebox.showinfo("Cotação com IA", motivo, parent=master)
        return
    if not messagebox.askokcancel("Cotação com IA",
            "Ler o edital e o Termo de Referência e pesquisar as ofertas dos itens com o Claude?\n\n"
            "O texto lido no computador e as descrições dos itens serão enviados ao provedor. PDFs digitalizados só "
            "serão enviados depois de uma nova autorização.\n\nAo final, o sistema cadastrará os fornecedores "
            "identificados e lançará as ofertas aprovadas como cotações de compra, em posições livres.", parent=master):
        return
    janela = tk.Toplevel(master)
    janela.title("Cotação com IA")
    janela.transient(master)
    janela.grab_set()
    status = tk.StringVar(master=janela, value="Preparando a leitura dos anexos oficiais…")
    ttk.Label(janela, textvariable=status).pack(fill="x", padx=12, pady=(8, 2))
    etapas_txt = tk.StringVar(master=janela, value="")
    ttk.Label(janela, textvariable=etapas_txt, foreground="#475569").pack(fill="x", padx=12, pady=(0, 6))
    andamento = tk.DoubleVar(master=janela, value=0)
    percentual = tk.StringVar(master=janela, value="0%")
    faixa = ttk.Frame(janela)
    faixa.pack(fill="x", padx=12, pady=(0, 8))
    ttk.Label(faixa, textvariable=percentual, width=5, anchor="e").pack(side="right")
    ttk.Progressbar(faixa, variable=andamento, maximum=100).pack(side="left", fill="x", expand=True)
    previa = ScrolledText(janela, width=86, height=18, wrap="word", state="disabled")
    previa.pack(fill="both", expand=True, padx=12)
    acoes = ttk.Frame(janela)
    acoes.pack(fill="x", padx=12, pady=8)
    parar = threading.Event()
    fila = queue.Queue()
    estado = {"etapa": "", "feitas": [], "resultado": None, "gravando": False}

    def progresso(valor):
        andamento.set(valor)
        percentual.set(f"{int(valor)}%")

    def mostrar_etapas():
        marcas = []
        for nome in F.ETAPAS:
            if nome == estado["etapa"]:
                marcas.append(f"▶ {nome}")
            elif nome in estado["feitas"]:
                marcas.append(f"✓ {nome}")
            else:
                marcas.append(f"○ {nome}")
        etapas_txt.set("   ".join(marcas))

    def fechar():
        parar.set()
        janela.destroy()

    botao = ttk.Button(acoes, text="Cancelar", command=fechar)
    botao.pack(side="right")
    janela.protocol("WM_DELETE_WINDOW", fechar)

    def autorizar(lista):
        """Chamada pela thread de fundo: pergunta na thread da interface e espera a resposta."""
        pronto, resposta = threading.Event(), {"ok": False}
        fila.put(("autorizar", (lista, pronto, resposta)))
        while not pronto.wait(0.2):
            if parar.is_set():
                return False
        return resposta["ok"]

    def trabalhar():
        try:
            r = F.executar(ctx, lambda tipo, dado: fila.put((tipo, dado)), parar, autorizar)
        except LE.Cancelado:
            fila.put(("cancelado", None))
        except LE.LeituraInterrompida as exc:
            pend = "; ".join(p for p in exc.pendentes if p)
            fila.put(("falha", f"Cotação interrompida: {exc}" + (f"\nDocumento pendente: {pend}." if pend else "")))
        except Exception as exc:  # noqa: BLE001
            fila.put(("falha", f"Cotação interrompida: {exc}"))
        else:
            fila.put(("fim", r))

    def linha(texto):
        previa.configure(state="normal")
        previa.insert("end", texto + "\n\n")
        previa.configure(state="disabled")
        previa.see("end")

    def concluir():
        if parar.is_set():
            return
        r = estado["resultado"]
        ofertas = r["ofertas"]
        botao.configure(state="disabled")
        try:
            salvos, sem_posicao = gravar(ctx, ofertas)
        except Exception as exc:  # noqa: BLE001
            status.set("As ofertas não foram gravadas")
            linha(str(exc))
            botao.configure(text="Fechar", state="normal")
            return
        botao.configure(text="Fechar", state="normal")
        estado["feitas"].append("Gravação")
        estado["etapa"] = ""
        mostrar_etapas()
        progresso(100)
        status.set(f"Cotação concluída · {len(salvos)} cotação(ões) gravada(s)")
        if salvos:
            linha("Itens gravados: " + ", ".join(salvos) + ".")
            ao_salvar()
        if sem_posicao:
            linha("Sem posição livre ou item removido: " + ", ".join(sem_posicao) + ".")
        if ofertas and not salvos and not sem_posicao:
            linha("As ofertas encontradas já estavam cadastradas.")
        pend = r["pendentes"]
        if pend:
            linha("Pendências:\n" + "\n".join(f"• Item {n}: {m}" for n, m in pend.items()))

    linha("Consultando e lendo os anexos oficiais do edital.")

    def ler():
        if not janela.winfo_exists():
            return
        while not fila.empty():
            evento, dado = fila.get_nowait()
            if evento == "fim":
                estado["resultado"] = dado
                if estado["etapa"] and estado["etapa"] not in estado["feitas"]:
                    estado["feitas"].append(estado["etapa"])
                if dado["ofertas"] and not parar.is_set():
                    estado["etapa"] = "Gravação"
                    mostrar_etapas()
                    status.set("Gravação: cadastrando fornecedores e lançando preços…")
                    linha(f"Gravação: {len(dado['ofertas'])} oferta(s) com fornecedor validado.")
                    janela.after(120, concluir)
                else:
                    estado["etapa"] = ""
                    mostrar_etapas()
                    progresso(100)
                    botao.configure(text="Fechar")
                    status.set("Cotação concluída · nenhuma oferta elegível para gravação")
                    if dado["pendentes"]:
                        linha("Pendências:\n" + "\n".join(f"• Item {n}: {m}" for n, m in dado["pendentes"].items()))
                return
            if evento in ("falha", "cancelado"):
                status.set("Cotação interrompida · nenhuma oferta gravada")
                botao.configure(text="Fechar")
                if dado:
                    linha(dado)
                return
            if evento == "autorizar":
                lista, pronto, resposta = dado
                resposta["ok"] = messagebox.askyesno("Cotação com IA — enviar PDF ao Claude?",
                                                     texto_autorizacao(lista), parent=janela, icon="warning")
                linha("Envio ao Claude autorizado." if resposta["ok"] else "Envio ao Claude recusado.")
                pronto.set()
            elif evento == "etapa":
                nome, pct = dado
                if estado["etapa"] and estado["etapa"] != nome and estado["etapa"] not in estado["feitas"]:
                    estado["feitas"].append(estado["etapa"])
                estado["etapa"] = nome
                mostrar_etapas()
                status.set(f"{nome}…")
                progresso(pct)
            elif evento == "linha":
                linha(dado)
            elif evento == "item":
                item, oferta, aviso = dado
                numero = item["numero_item"]
                if oferta:
                    f = oferta["fornecedor"]
                    linha(f"Item {numero} · {item['quantidade']} {item['unidade']} · teto R$ {item['valor_max_unit']}\n"
                          f"{oferta['marca']} {oferta['modelo']} · R$ {oferta['preco']} por unidade"
                          + (" · ACIMA DO TETO (referência de compra)" if oferta.get("acima_teto") else "") + "\n"
                          f"{f['nome']} · {f['cnpj']} · {f['municipio']}/{f['uf']}\n"
                          f"{oferta['link']}\nAderência: {oferta['aderencia']}. {oferta['observacoes']}")
                else:
                    linha(f"Item {numero} · {aviso or 'Oferta com vendedor, preço e cadastro verificáveis não encontrada.'}")
        janela.after(120, ler)

    mostrar_etapas()
    threading.Thread(target=trabalhar, daemon=True).start()
    ler()
