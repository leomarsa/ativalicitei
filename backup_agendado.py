"""
backup_agendado.py - Backup automático do AtivaLICITEI (sem interface).

Usa o mesmo pacote da exportação manual (backup_manager.exportar), sem senha e sem credenciais, numa pasta
escolhida pelo usuário. Quem dispara:
    * o Worker, a cada minuto (tarefa "backup"), quando está ligado;
    * o próprio programa aberto, a cada 15 minutos (numa thread), para quem não usa o Worker.
A trava "backup" do backup_manager impede dois backups ao mesmo tempo (programa × Worker × exportação manual).

Agendamento: diário ou semanal, a partir de um horário. Se o computador estava desligado no horário, o backup
sai na primeira verificação depois dele. Depois de uma falha, nova tentativa só após 30 minutos.

Retenção: guarda os N backups automáticos mais recentes (padrão 7) e apaga só os mais antigos que ELE MESMO criou
(registrados no histórico como "automatico" e dentro da pasta configurada). Backups manuais e arquivos de outras
origens nunca são apagados.
"""

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

import backup_manager as BM
import database

OPERACAO = "automatico"
FREQUENCIAS = {"diario": "Diário", "semanal": "Semanal"}
ESPERA_APOS_FALHA = timedelta(minutes=30)
MANTER_PADRAO = 7

CHAVES = {
    "ativo": "backup_auto_ativo",
    "frequencia": "backup_auto_frequencia",
    "hora": "backup_auto_hora",
    "destino": "backup_auto_destino",
    "manter": "backup_auto_manter",
    "arquivos": "backup_auto_arquivos",
    "ultimo": "backup_auto_ultimo",          # último backup automático CONCLUÍDO (AAAA-MM-DD HH:MM:SS)
    "falha_em": "backup_auto_falha_em",      # última falha (para não repetir a cada minuto)
}


@dataclass
class Config:
    ativo: bool = False
    frequencia: str = "diario"
    hora: str = "12:00"
    destino: str = ""
    manter: int = MANTER_PADRAO
    arquivos: bool = False

    @property
    def pasta(self) -> str:
        return self.destino or BM.destino_padrao()


def _hora(txt: str):
    try:
        h, m = (int(x) for x in str(txt).strip().split(":"))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except (ValueError, TypeError):
        pass
    return None


def _data(txt: str):
    try:
        return datetime.strptime(txt, BM.FMT) if txt else None
    except ValueError:
        return None


def validar(cfg: Config) -> list:
    erros = []
    if cfg.frequencia not in FREQUENCIAS:
        erros.append("Escolha a frequência: diário ou semanal.")
    if _hora(cfg.hora) is None:
        erros.append("Informe o horário no formato HH:MM (ex.: 12:30).")
    if not (1 <= int(cfg.manter) <= 365):
        erros.append("Guarde de 1 a 365 backups automáticos.")
    return erros


def config() -> Config:
    g = database.obter_config
    try:
        manter = int(g(CHAVES["manter"], str(MANTER_PADRAO)) or MANTER_PADRAO)
    except ValueError:
        manter = MANTER_PADRAO
    freq = g(CHAVES["frequencia"], "diario") or "diario"
    return Config(ativo=g(CHAVES["ativo"], "0") == "1",
                  frequencia=freq if freq in FREQUENCIAS else "diario",
                  hora=g(CHAVES["hora"], "12:00") or "12:00",
                  destino=g(CHAVES["destino"], "") or "",
                  manter=min(max(manter, 1), 365),
                  arquivos=g(CHAVES["arquivos"], "0") == "1")


def salvar(cfg: Config) -> None:
    erros = validar(cfg)
    if erros:
        raise ValueError(" ".join(erros))
    s = database.salvar_config
    s(CHAVES["ativo"], "1" if cfg.ativo else "0")
    s(CHAVES["frequencia"], cfg.frequencia)
    h, m = _hora(cfg.hora)
    s(CHAVES["hora"], f"{h:02d}:{m:02d}")
    s(CHAVES["destino"], (cfg.destino or "").strip())
    s(CHAVES["manter"], str(int(cfg.manter)))
    s(CHAVES["arquivos"], "1" if cfg.arquivos else "0")


def ultimo() -> datetime | None:
    return _data(database.obter_config(CHAVES["ultimo"], ""))


def proximo(cfg: Config = None, agora: datetime = None) -> datetime | None:
    """Quando o próximo backup automático deve sair (None se desligado)."""
    cfg = cfg or config()
    if not cfg.ativo:
        return None
    agora = agora or datetime.now()
    h, m = _hora(cfg.hora) or (12, 0)
    anterior = ultimo()
    if anterior is None:
        hoje = agora.replace(hour=h, minute=m, second=0, microsecond=0)
        return hoje if hoje >= agora else agora      # nunca feito: no horário de hoje, ou já
    # primeiro horário marcado depois de meio intervalo: um backup atrasado (computador desligado no horário)
    # não provoca outro poucas horas depois
    base = anterior + (timedelta(hours=12) if cfg.frequencia == "diario" else timedelta(days=6, hours=12))
    alvo = base.replace(hour=h, minute=m, second=0, microsecond=0)
    if alvo <= base:                                   # primeiro horário marcado DEPOIS da base
        alvo += timedelta(days=1)
    return alvo


def devido(cfg: Config = None, agora: datetime = None) -> bool:
    cfg = cfg or config()
    agora = agora or datetime.now()
    alvo = proximo(cfg, agora)
    if alvo is None or agora < alvo:
        return False
    falha = _data(database.obter_config(CHAVES["falha_em"], ""))
    return falha is None or agora - falha >= ESPERA_APOS_FALHA


def aplicar_retencao(cfg: Config = None) -> list:
    """Apaga os backups automáticos além dos N mais recentes. Devolve os caminhos apagados."""
    cfg = cfg or config()
    try:
        linhas = database.conexao().execute(
            "SELECT id, caminho FROM backup_historico WHERE operacao = ? AND resultado = 'concluido' "
            "AND caminho <> '' ORDER BY id DESC", (OPERACAO,)).fetchall()
    except sqlite3.Error:
        return []
    existentes = [(r["id"], r["caminho"]) for r in linhas if os.path.isfile(r["caminho"])]
    apagados = []
    for _id, caminho in existentes[cfg.manter:]:
        if not BM.eh_arquivo_de_backup(os.path.basename(caminho)) or not BM.dentro(caminho, cfg.pasta):
            continue                                   # só o que este agendamento criou, na pasta dele
        try:
            os.remove(caminho)
            apagados.append(caminho)
        except OSError:
            pass
    return apagados


def executar_agendado(agora: datetime = None, progresso=None, cancelar=None) -> dict | None:
    """Faz o backup automático se estiver na hora. Devolve o registro, ou None se não era a hora ou se outro
    backup estava em andamento. Falhas ficam no histórico e adiam a próxima tentativa por 30 minutos."""
    cfg = config()
    agora = agora or datetime.now()
    if not devido(cfg, agora):
        return None
    try:
        registro = BM.exportar(cfg.pasta, incluir_credenciais=False, incluir_arquivos=cfg.arquivos,
                               progresso=progresso, cancelar=cancelar, operacao=OPERACAO)
    except BM.EmAndamento:
        return None
    except Exception:
        database.salvar_config(CHAVES["falha_em"], agora.strftime(BM.FMT))
        raise
    database.salvar_config(CHAVES["ultimo"], agora.strftime(BM.FMT))
    database.salvar_config(CHAVES["falha_em"], "")
    registro["apagados"] = aplicar_retencao(cfg)
    return registro


def resumo(cfg: Config = None, agora: datetime = None) -> str:
    """Texto curto para a tela: situação do backup automático."""
    cfg = cfg or config()
    if not cfg.ativo:
        return "Backup automático desligado."
    partes = []
    u = ultimo()
    partes.append(f"Último: {u.strftime('%d/%m/%Y %H:%M')}" if u else "Ainda não foi feito nenhum")
    p = proximo(cfg, agora)
    if p:
        partes.append(f"próximo: {p.strftime('%d/%m/%Y %H:%M')}")
    falha = _data(database.obter_config(CHAVES["falha_em"], ""))
    if falha:
        partes.append(f"última falha em {falha.strftime('%d/%m/%Y %H:%M')} (veja o histórico)")
    return "; ".join(partes) + "."
