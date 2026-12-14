"""
copiloto_dados.py - Configurações, histórico local e consumo de IA do Copiloto AtivaLICITEI (sem interface).
"""

from datetime import datetime
from typing import Optional

import database

#: módulos onde o Copiloto pode aparecer (chave da navegação -> rótulo)
MODULOS = {
    "dashboard": "Dashboard", "radar": "Radar Licitei", "licitacoes": "Licitações", "fornecedores": "Fornecedores",
    "cotacoes": "Mapa de cotação", "custo": "Despesas", "logistica": "Logística", "ia": "Análise IA",
    "relatorios": "Relatórios", "automacoes": "Automações", "whatsapp": "WhatsApp Connect",
}
FREQUENCIAS = {"baixa": 300, "normal": 120, "alta": 45}   # segundos mínimos entre dicas automáticas

CONFIG_PADRAO = {
    "copiloto_ativo": "1",
    "copiloto_avatar": "1",
    "copiloto_dicas": "1",
    "copiloto_dicas_tela": "1",
    "copiloto_animacao": "1",           # flutuação suave do avatar no menu lateral
    "copiloto_observar": "1",           # registra localmente as telas abertas para oferecer ajuda (copiloto_observador)
    "copiloto_uso": "",                 # JSON do registro local de uso (copiloto_observador.Observador)
    "copiloto_frequencia": "normal",
    "copiloto_provedor": "",            # id do provedor preferencial ('' = ordem configurada em Provedores de IA)
    "copiloto_limite_tokens": "",       # tokens por mês usados pelo Copiloto ('' = sem limite próprio)
    "copiloto_historico": "1",
    "copiloto_modulos": ",".join(MODULOS),
    "copiloto_pesquisa_web": "0",       # pesquisa externa de fornecedores pela IA com busca na web (opcional)
    "copiloto_posicao": "",             # "x,y" do avatar (vazio = canto inferior direito)
}


def obter(chave: str) -> str:
    v = database.obter_config(chave, None)
    return CONFIG_PADRAO.get(chave, "") if v is None else v


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def salvar(chave: str, valor) -> None:
    if chave not in CONFIG_PADRAO:
        raise KeyError(chave)
    if isinstance(valor, bool):
        valor = "1" if valor else "0"
    database.salvar_config(chave, str(valor))


def modulos() -> set:
    return {m for m in obter("copiloto_modulos").split(",") if m in MODULOS}


def disponivel_em(modulo: str) -> bool:
    return ligado("copiloto_ativo") and (modulo in modulos())


def intervalo_dicas() -> int:
    return FREQUENCIAS.get(obter("copiloto_frequencia"), FREQUENCIAS["normal"])


def limite_tokens() -> Optional[int]:
    v = obter("copiloto_limite_tokens").strip()
    return int(v) if v.isdigit() and int(v) > 0 else None


def validar_config(dados: dict) -> list:
    erros = []
    lim = str(dados.get("copiloto_limite_tokens", "")).strip()
    if lim and (not lim.isdigit() or int(lim) <= 0):
        erros.append("Limite de consumo: informe um número inteiro de tokens por mês (ou deixe em branco).")
    if dados.get("copiloto_frequencia", "normal") not in FREQUENCIAS:
        erros.append("Frequência das dicas inválida.")
    prov = str(dados.get("copiloto_provedor", "")).strip()
    if prov and not prov.isdigit():
        erros.append("Provedor preferencial inválido.")
    return erros


def salvar_config(dados: dict) -> None:
    erros = validar_config(dados)
    if erros:
        raise ValueError("\n".join(erros))
    for k, v in dados.items():
        salvar(k, v)


# ==========================================================================
# Consumo (tokens do mês usados pelo Copiloto)
# ==========================================================================

def registrar_consumo(provedor: str, modelo: str, tokens: int) -> None:
    con = database.conexao()
    with con:
        con.execute("INSERT INTO copiloto_consumo (provedor, modelo, tokens) VALUES (?, ?, ?)",
                    (provedor or "", modelo or "", int(tokens or 0)))


def tokens_mes(agora: datetime = None) -> int:
    agora = agora or datetime.now()
    r = database.conexao().execute("SELECT COALESCE(SUM(tokens), 0) FROM copiloto_consumo WHERE criado_em >= ?",
                                   (agora.strftime("%Y-%m-01"),)).fetchone()
    return int(r[0] or 0)


def limite_atingido(agora: datetime = None) -> bool:
    lim = limite_tokens()
    return lim is not None and tokens_mes(agora) >= lim


# ==========================================================================
# Histórico local
# ==========================================================================

def registrar_mensagem(papel: str, texto: str, modulo: str = "", licitacao_id=None, item_id=None, origem: str = "",
                       tokens: int = 0) -> Optional[int]:
    """Grava só se o histórico local estiver ativado."""
    if not ligado("copiloto_historico"):
        return None
    con = database.conexao()
    with con:
        return con.execute(
            "INSERT INTO copiloto_mensagens (modulo, licitacao_id, item_id, papel, texto, origem, tokens) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (modulo, licitacao_id, item_id, papel, (texto or "")[:20000], origem, int(tokens or 0))).lastrowid


def historico(limite: int = 60) -> list:
    linhas = database.conexao().execute(
        "SELECT * FROM copiloto_mensagens ORDER BY id DESC LIMIT ?", (int(limite),)).fetchall()
    return [dict(r) for r in reversed(linhas)]


def historico_contexto(ctx, limite=30):
    # Radar não possui coluna de controle do edital no histórico legado: não reutilizar conversas de outros editais.
    if ctx.modulo == "radar": return []
    linhas=database.conexao().execute("SELECT * FROM copiloto_mensagens WHERE modulo=? AND licitacao_id IS ? AND item_id IS ? ORDER BY id DESC LIMIT ?",(ctx.modulo,ctx.lic_id,ctx.item_id,int(limite))).fetchall()
    return [dict(r) for r in reversed(linhas)]


def memorizar(texto, ctx, global_=False):
    """Nota explícita do usuário; usa o histórico local existente, sem treinamento remoto."""
    if not ligado("copiloto_historico"): return False
    registrar_mensagem("usuario",texto[:1000],"memoria",None if global_ else ctx.lic_id,None if global_ else ctx.item_id,"memoria_usuario")
    return True


def memoria_contexto(ctx, limite=12, todos_itens=False):
    if not ligado("copiloto_historico"): return []
    filtro = "" if todos_itens else " AND (item_id IS NULL OR item_id=?)"
    params = (ctx.lic_id,) if todos_itens else (ctx.lic_id,ctx.item_id)
    linhas=database.conexao().execute("SELECT texto,licitacao_id,item_id FROM copiloto_mensagens WHERE origem='memoria_usuario' AND (licitacao_id IS NULL OR (licitacao_id=?"+filtro+")) ORDER BY id DESC LIMIT ?",(*params,int(limite))).fetchall()
    return [{"escopo":"geral" if r["licitacao_id"] is None else "item" if r["item_id"] else "licitação", "nota":r["texto"]} for r in linhas]


def limpar_historico() -> int:
    con = database.conexao()
    with con:
        return con.execute("DELETE FROM copiloto_mensagens").rowcount
