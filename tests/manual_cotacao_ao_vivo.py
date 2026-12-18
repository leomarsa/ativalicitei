"""Teste MANUAL e AO VIVO da Cotação com IA (usa a chave do Claude configurada no AtivaLICITEI e gera custo de API).

Roda o fluxo completo (anexos do Radar → leitura local/OCR → extração pelo Claude → pesquisa por item → gravação)
numa CÓPIA do banco, em pasta temporária. O banco real nunca é aberto para escrita.

Uso (na pasta do AtivaLICITEI):
    .venv\\Scripts\\python.exe tests\\manual_cotacao_ao_vivo.py --licitacao "005/SMSOCIAL" --autorizar-envio [--itens 2]

--autorizar-envio  : autoriza enviar páginas em PDF ao Claude quando o OCR local não bastar (sem ele, recusa).
--itens N          : pesquisa só os N primeiros itens verificáveis (para economizar).
"""

import argparse
import os
import shutil
import sqlite3
import sys
import tempfile
import threading

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)


def copiar_banco(origem: str, destino: str):
    """Cópia consistente (inclui o WAL) pela API de backup do SQLite, lendo de uma cópia temporária."""
    tmp = tempfile.mkdtemp(prefix="ativalicitei-vivo-src-")
    for suf in ("", "-wal", "-shm"):
        if os.path.exists(origem + suf):
            shutil.copy2(origem + suf, os.path.join(tmp, "db.sqlite3" + suf))
    src = sqlite3.connect(os.path.join(tmp, "db.sqlite3"))
    dst = sqlite3.connect(destino)
    src.backup(dst)
    dst.close()
    src.close()
    shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--licitacao", required=True, help="trecho do número da licitação (ex.: 005/SMSOCIAL)")
    ap.add_argument("--autorizar-envio", action="store_true")
    ap.add_argument("--itens", type=int, default=0)
    ap.add_argument("--banco", default="", help="banco de origem (padrão: o do programa)")
    ap.add_argument("--reabrir-prazo", action="store_true",
                    help="SÓ NA CÓPIA: adia o encerramento da licitação em 7 dias para permitir a gravação de teste")
    a = ap.parse_args()

    import database
    origem = a.banco or database.DB_PATH
    pasta = tempfile.mkdtemp(prefix="ativalicitei-vivo-")
    copia = os.path.join(pasta, "copia.sqlite3")
    copiar_banco(origem, copia)
    database.BACKUP_DIR = os.path.join(pasta, "backups")
    database.inicializar(copia)
    print(f"Banco de origem (somente leitura): {origem}\nCópia isolada: {copia}\n")

    import copiloto_contexto as CC
    import cotacao_ia_fluxo as F
    import leitura_edital as LE

    con = database.conexao()
    lic = con.execute("SELECT id, numero FROM licitacoes WHERE numero LIKE ? ORDER BY id DESC",
                      (f"%{a.licitacao}%",)).fetchone()
    if not lic:
        sys.exit(f"Licitação '{a.licitacao}' não encontrada.")
    if a.reabrir_prazo:
        nc = con.execute("SELECT numero_controle_pncp FROM licitacoes WHERE id=?", (lic["id"],)).fetchone()[0]
        with con:
            con.execute("UPDATE radar_licitacoes SET data_encerramento=strftime('%Y-%m-%dT%H:%M:%S', 'now', "
                        "'localtime', '+7 days') WHERE numero_controle=?", (nc,))
        print("Prazo adiado em 7 dias SOMENTE na cópia do banco.")
    itens = [dict(r) for r in con.execute("SELECT * FROM itens WHERE licitacao_id=? ORDER BY id", (lic["id"],))]
    ctx = CC.montar("cotacoes", lic["id"], itens=itens)
    print(f"Prazo encerrado: {ctx.prazo_encerrado}")
    print(f"Licitação {lic['numero']} · {len(itens)} itens · OCR local: {'sim' if LE.ocr_disponivel() else 'não'}\n")

    def evento(tipo, dado):
        if tipo == "etapa":
            print(f"== {dado[0]} ({int(dado[1])}%)")
        elif tipo == "linha":
            print(dado)
        elif tipo == "item":
            item, oferta, aviso = dado
            if oferta:
                f = oferta["fornecedor"]
                print(f"Item {item['numero_item']} · OFERTA {oferta['marca']} {oferta['modelo']} R$ {oferta['preco']} · "
                      f"{f['nome']} {f['cnpj']} · {oferta['link']}" + (" · ACIMA DO TETO" if oferta.get("acima_teto") else ""))
            else:
                print(f"Item {item['numero_item']} · sem oferta: {aviso}")
        print(flush=True)

    def autorizar(lista):
        print("Pedido de envio ao Claude:", lista, "→", "AUTORIZADO" if a.autorizar_envio else "RECUSADO")
        return a.autorizar_envio

    pesquisar = None
    if a.itens:
        import copiloto_ia as CI
        feitos = []

        def pesquisar(item, ctx, **kw):
            if len(feitos) >= a.itens:
                return {"oferta": None, "aviso": "fora da amostra deste teste", "fontes": []}
            feitos.append(item["numero_item"])
            return CI.pesquisar_fornecedores_web(item, ctx, **kw)

    try:
        r = F.executar(ctx, evento, threading.Event(), autorizar, pesquisar=pesquisar)
    except LE.LeituraInterrompida as exc:
        sys.exit(f"INTERROMPIDA: {exc} · pendentes: {exc.pendentes}")
    salvos, sem_pos = F.gravar(ctx, r["ofertas"])
    print(f"\nRESULTADO: {len(r['ofertas'])} oferta(s) válidas · gravadas na CÓPIA: {salvos} · sem posição: {sem_pos}")
    for n, m in r["pendentes"].items():
        print(f"  pendente item {n}: {m[:300]}")
    for row in con.execute("SELECT i.numero_item, c.posicao, f.nome, f.cnpj, c.preco_unit, c.link FROM cotacoes c "
                           "JOIN itens i ON i.id=c.item_id LEFT JOIN fornecedores f ON f.id=c.fornecedor_id "
                           "WHERE i.licitacao_id=? ORDER BY i.id, c.posicao", (lic["id"],)):
        print("  cotação:", dict(row))
    custo = con.execute("SELECT COUNT(*), COALESCE(SUM(tokens_total),0), GROUP_CONCAT(DISTINCT custo_estimado IS NULL) "
                        "FROM uso_ia WHERE data >= datetime('now','localtime','-3 hours')").fetchone()
    print(f"\nChamadas registradas na cópia (últimas 3 h): {custo[0]} · tokens: {custo[1]}")


if __name__ == "__main__":
    main()
