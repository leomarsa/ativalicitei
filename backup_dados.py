"""
backup_dados.py - Persistência da Central de Backup e Restauração (v3.5, esquema 20).

Tabelas (criadas pela migração 20 em database.py, sem apagar nada):
  backup_config           parâmetros (destino, agendamento, retenção, notificações). Nunca guarda senhas: a senha
                          dos backups automáticos fica no cofre de credenciais (credenciais.py, AES-256-GCM).
  backup_historico        cada backup criado: arquivo, destino, data, tamanho, tipo, versões, SHA-256, integridade,
                          resultado e mensagem.
  restauracao_historico   cada restauração: arquivo, modo, backup preventivo, resultado e mensagem.
  backup_execucao         estado da operação em andamento (compartilhado entre o programa e o Worker).
Sem interface (pode ser usado pelo Worker).
"""

import os
from datetime import datetime

import database

FMT = "%Y-%m-%d %H:%M:%S"
SEGREDO_SENHA = "backup_senha"      # nome no cofre de credenciais (senha dos backups automáticos cifrados)

FREQUENCIAS = (("diario", "Diariamente"), ("semanal", "Semanalmente"), ("mensal", "Mensalmente"))
DIAS_SEMANA = ("Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo")
TIPOS = (("rapido", "Backup rápido"), ("completo", "Backup completo"))
NOME_TIPO = dict(TIPOS)
MOTIVOS = {"manual": "Manual", "agendado": "Agendado", "preventivo": "Preventivo (antes de restaurar)",
           "encerramento": "Ao encerrar", "atualizacao": "Antes de atualizar", "migracao": "Antes de migrar o banco"}

PADROES = {
    "destino": "",                   # vazio = pasta de dados da instalação (database.BACKUP_DIR)
    "tipo_manual": "completo",
    "criptografar": "0",
    "exportar_credenciais": "0",     # inclui credenciais exportáveis protegidas pela senha do backup
    "ativo": "0",                    # backup automático pelo Worker
    "frequencia": "diario",
    "horario": "18:00",
    "dia_semana": "4",               # 0 = segunda … 6 = domingo
    "dia_mes": "1",                  # 1 a 28
    "tipo_agendado": "rapido",
    "criptografar_agendado": "0",    # exige a senha guardada no cofre
    "reter_diario": "7",
    "reter_semanal": "4",
    "reter_mensal": "3",
    "reter_outros": "5",             # preventivos, ao encerrar e antes de atualizar
    "ao_encerrar": "0",
    "antes_atualizar": "1",
    "notificar_whatsapp": "0",
    "notificar_copiloto": "1",
    "alerta_dias": "7",              # backup "desatualizado" depois de N dias
}


def _con():
    return database.conexao()


def agora_txt(agora: datetime = None) -> str:
    return (agora or datetime.now()).strftime(FMT)


# ---------------------------------------------------------------- configuração
def obter(chave: str) -> str:
    r = _con().execute("SELECT valor FROM backup_config WHERE chave = ?", (chave,)).fetchone()
    return r[0] if r is not None else PADROES.get(chave, "")


def salvar(chave: str, valor) -> None:
    if chave not in PADROES:
        raise KeyError(chave)
    valor = "1" if valor is True else "0" if valor is False else str(valor if valor is not None else "")
    con = _con()
    with con:
        con.execute("INSERT INTO backup_config (chave, valor) VALUES (?, ?) "
                    "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor", (chave, valor))


def salvar_varios(valores: dict) -> None:
    for k, v in valores.items():
        salvar(k, v)


def ligado(chave: str) -> bool:
    return obter(chave) == "1"


def inteiro(chave: str, minimo: int = 0, maximo: int = 10 ** 6) -> int:
    try:
        v = int(obter(chave))
    except ValueError:
        v = int(PADROES.get(chave) or 0)
    return max(minimo, min(maximo, v))


def config() -> dict:
    return {k: obter(k) for k in PADROES}


def destino() -> str:
    return obter("destino").strip() or database.BACKUP_DIR


def validar_horario(txt: str) -> str:
    """'18:00' → '18:00'; ValueError se inválido."""
    try:
        h, m = (int(x) for x in (txt or "").strip().split(":"))
    except ValueError:
        raise ValueError("Horário inválido. Use HH:MM, por exemplo 18:00.") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError("Horário inválido. Use HH:MM, por exemplo 18:00.")
    return f"{h:02d}:{m:02d}"


# ---------------------------------------------------------------- histórico de backups
def registrar_backup(d: dict) -> int:
    cols = ("criado_em", "arquivo", "caminho", "destino", "tipo", "motivo", "politica", "tamanho", "sha256",
            "versao_app", "versao_banco", "criptografado", "integridade", "verificado_em", "resultado", "mensagem",
            "duracao_s", "arquivos")
    d = dict(d)
    d.setdefault("criado_em", agora_txt())
    for c in ("criptografado", "tamanho", "arquivos", "versao_banco", "duracao_s"):
        if d.get(c) is None:
            d[c] = 0
    for c in ("tipo", "motivo", "politica", "resultado"):
        d[c] = d.get(c) or ""
    vals = [d.get(c) for c in cols]
    con = _con()
    with con:
        cur = con.execute(f"INSERT INTO backup_historico ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                          [("" if v is None and c in ("arquivo", "caminho", "destino", "sha256", "mensagem",
                                                      "versao_app", "integridade", "verificado_em") else v)
                           for c, v in zip(cols, vals)])
    return cur.lastrowid


def atualizar_backup(bid: int, **campos) -> None:
    if not campos:
        return
    con = _con()
    with con:
        con.execute(f"UPDATE backup_historico SET {', '.join(k + ' = ?' for k in campos)} WHERE id = ?",
                    list(campos.values()) + [bid])


def backups(incluir_excluidos: bool = False, somente_concluidos: bool = False, limite: int = 500) -> list:
    sql = "SELECT * FROM backup_historico WHERE 1=1"
    if not incluir_excluidos:
        sql += " AND excluido = 0"
    if somente_concluidos:
        sql += " AND resultado = 'concluido'"
    sql += " ORDER BY criado_em DESC, id DESC LIMIT ?"
    return [dict(r) for r in _con().execute(sql, (limite,))]


def backup(bid: int):
    r = _con().execute("SELECT * FROM backup_historico WHERE id = ?", (bid,)).fetchone()
    return dict(r) if r else None


def backup_por_caminho(caminho: str):
    alvo = os.path.normcase(os.path.abspath(caminho))
    for b in backups(incluir_excluidos=True):
        if b["caminho"] and os.path.normcase(os.path.abspath(b["caminho"])) == alvo:
            return b
    return None


def ultimo(resultado: str = "concluido", motivo: str = None):
    sql = "SELECT * FROM backup_historico WHERE resultado = ?"
    args = [resultado]
    if motivo:
        sql += " AND motivo = ?"
        args.append(motivo)
    r = _con().execute(sql + " ORDER BY criado_em DESC, id DESC LIMIT 1", args).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------- restaurações
def registrar_restauracao(d: dict) -> int:
    cols = ("iniciado_em", "concluido_em", "arquivo", "modo", "versao_backup", "versao_app", "preventivo",
            "resultado", "mensagem")
    d = dict(d)
    d.setdefault("iniciado_em", agora_txt())
    con = _con()
    with con:
        cur = con.execute(f"INSERT INTO restauracao_historico ({', '.join(cols)}) VALUES "
                          f"({', '.join('?' * len(cols))})", [d.get(c) if d.get(c) is not None else "" for c in cols])
    return cur.lastrowid


def atualizar_restauracao(rid: int, **campos) -> None:
    validos = {"concluido_em", "preventivo", "resultado", "mensagem"}
    campos = {k: ("" if v is None else v) for k, v in campos.items() if k in validos}
    if not campos:
        return
    con = _con()
    with con:
        con.execute(f"UPDATE restauracao_historico SET {', '.join(k + ' = ?' for k in campos)} WHERE id = ?",
                    [*campos.values(), rid])


def restauracoes(limite: int = 200) -> list:
    return [dict(r) for r in _con().execute(
        "SELECT * FROM restauracao_historico ORDER BY iniciado_em DESC, id DESC LIMIT ?", (limite,))]


# ---------------------------------------------------------------- operação em andamento
def gravar_execucao(operacao: str, estado: str, etapa: str = "", percentual: int = 0, processo: str = "") -> None:
    con = _con()
    with con:
        con.execute("INSERT INTO backup_execucao (id, operacao, estado, etapa, percentual, atualizado_em, processo) "
                    "VALUES (1, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET operacao = excluded.operacao, "
                    "estado = excluded.estado, etapa = excluded.etapa, percentual = excluded.percentual, "
                    "atualizado_em = excluded.atualizado_em, processo = excluded.processo",
                    (operacao, estado, etapa[:200], int(percentual), agora_txt(), processo))


def execucao() -> dict:
    r = _con().execute("SELECT * FROM backup_execucao WHERE id = 1").fetchone()
    return dict(r) if r else {"operacao": "", "estado": "ocioso", "etapa": "", "percentual": 0,
                              "atualizado_em": "", "processo": ""}
