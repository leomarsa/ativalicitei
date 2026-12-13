"""
copiloto_observador.py - O Copiloto "observa" a navegação para ajudar no momento certo (sem tkinter, sem IA).

O que é registrado, somente neste computador (config ``copiloto_uso``, JSON pequeno):
- quais telas foram abertas (módulo e etapa), quantas vezes e quando; nunca o conteúdo digitado nem dados das
  licitações;
- quantas vezes o sistema foi aberto e desde quando é usado;
- as respostas às perguntas do Copiloto (ex.: "já apoiei o projeto").

Com esse registro o Copiloto percebe padrões simples e pergunta se o usuário quer ajuda:
- ``procurando``: várias telas diferentes em pouco tempo (parece procurar uma função);
- ``voltas``: voltou à mesma tela várias vezes em poucos minutos;
- ``novidade``: uma função importante que o usuário ainda não abriu;
- ``apoio``: depois de alguns dias de uso, pergunta (no máximo a cada 30 dias) se já apoiou o projeto;
- ``boas_vindas``: primeira abertura.

Tudo pode ser desligado em Configurações › Copiloto IA (``copiloto_observar``) e o registro pode ser apagado.
Nada sai deste computador, exceto um resumo das últimas telas que vai junto da pergunta quando o usuário
conversa com a IA do Copiloto.
"""

import json
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable, Optional

#: rótulos amigáveis das telas (módulo, etapa) usados nas perguntas
ROTULOS = {
    "dashboard": "Dashboard", "radar": "Radar Licitei", "licitacoes": "Licitações", "fornecedores": "Portfólio",
    "cotacoes": "Mapa de cotação", "custo": "Despesas", "logistica": "Logística", "ia": "Viabilidade",
    "relatorios": "Relatórios", "automacoes": "Automações", "whatsapp": "WhatsApp Connect",
    "config": "Configurações",
}
ROTULOS_ETAPA = {
    ("cotacoes", "licitacoes"): "Mapa de cotação (lista de licitações)",
    ("cotacoes", "lista"): "Itens da licitação", ("cotacoes", "detalhes"): "Detalhes do item",
    ("cotacoes", "fornecedores"): "Cotações do item", ("cotacoes", "custos"): "Composição de custos",
    ("cotacoes", "preco"): "Precificação", ("cotacoes", "lance"): "Simular lance",
    ("radar", "busca"): "Busca do Radar", ("radar", "edital"): "Detalhes do edital",
    ("radar", "importacao"): "Importação de itens",
}
#: funções que vale a pena apresentar a quem ainda não as abriu (módulo -> convite)
NOVIDADES = (
    ("radar", "Você ainda não usou o Radar Licitei: ele busca editais no PNCP por estado, cidade e palavra-chave e "
              "copia os itens direto para a cotação."),
    ("fornecedores", "Você ainda não abriu o Portfólio: cadastrando seus produtos e serviços, o Radar e as IAs "
                     "passam a indicar os editais compatíveis com a sua empresa."),
    ("ia", "Você ainda não usou a Viabilidade: ela reúne custos, margens e riscos num parecer para decidir se vale "
           "participar."),
    ("automacoes", "Você ainda não criou Automações: um monitor do Radar procura editais novos em segundo plano e "
                   "avisa quando aparecer algo do seu ramo."),
)

JANELA_PROCURANDO_S = 60      # telas diferentes neste intervalo...
TELAS_PROCURANDO = 5          # ...a partir desta quantidade = "procurando"
JANELA_VOLTAS_S = 300         # voltas à mesma tela neste intervalo...
VOLTAS = 3                    # ...a partir desta quantidade = "voltas"
INTERVALO_PERGUNTAS_S = 480   # no máximo uma pergunta a cada 8 minutos
APOIO_SESSOES = 5             # pergunta sobre apoio só depois de 5 aberturas...
APOIO_DIAS_USO = 7            # ...e 7 dias desde o primeiro uso
APOIO_REPETIR_DIAS = 30       # "agora não" volta a perguntar depois de 30 dias
MAX_RECENTES = 30


@dataclass
class Pergunta:
    """Pergunta proativa do Copiloto: texto e respostas (id, rótulo)."""
    tipo: str
    texto: str
    respostas: list = field(default_factory=list)   # [(id, rótulo)]
    tela: tuple = ("", "")
    alvo: str = ""                                  # módulo sugerido (novidade)


def rotulo_tela(modulo: str, etapa: str = "") -> str:
    return ROTULOS_ETAPA.get((modulo, etapa or "")) or ROTULOS.get(modulo, modulo)


def estado_vazio(hoje: date) -> dict:
    return {"inicio": hoje.isoformat(), "sessoes": 0, "telas": {}, "recentes": [], "boas_vindas": False,
            "apoio": {"status": "", "perguntado_em": ""}, "novidade_em": ""}


class Observador:
    """Registro local da navegação + detecção de padrões. ``carregar``/``salvar`` leem e gravam o JSON."""

    def __init__(self, carregar: Callable[[], str], salvar: Callable[[str], None],
                 relogio: Callable[[], float] = time.monotonic, hoje: Callable[[], date] = date.today,
                 agora_txt: Callable[[], str] = lambda: datetime.now().strftime("%Y-%m-%d %H:%M")):
        self._salvar, self.relogio, self.hoje, self.agora_txt = salvar, relogio, hoje, agora_txt
        try:
            self.estado = json.loads(carregar() or "") or {}
        except (ValueError, TypeError):
            self.estado = {}
        base = estado_vazio(hoje())
        for k, v in base.items():
            self.estado.setdefault(k, v)
        self.eventos = deque(maxlen=60)     # (instante, módulo, etapa) desta sessão
        self.ultima_pergunta = None
        self.ja_perguntado = set()          # tipos/telas perguntados nesta sessão
        self.pendentes = []                 # perguntas de abertura (boas-vindas, apoio, novidade)

    # ------------------------------------------------------------ registro
    def gravar(self):
        try:
            self._salvar(json.dumps(self.estado, ensure_ascii=False))
        except Exception:  # noqa: BLE001 - o registro é auxiliar: nunca derruba a tela
            pass

    def iniciar_sessao(self):
        """Uma abertura do sistema. Prepara as perguntas de abertura (mostradas uma de cada vez)."""
        self.estado["sessoes"] = int(self.estado.get("sessoes") or 0) + 1
        self.gravar()
        p = self._pergunta_boas_vindas() or self._pergunta_apoio() or self._pergunta_novidade()
        self.pendentes = [p] if p else []

    def registrar(self, modulo: str, etapa: str = "") -> None:
        t = self.relogio()
        etapa = etapa or ""
        if self.eventos and self.eventos[-1][1:] == (modulo, etapa):
            return
        self.eventos.append((t, modulo, etapa))
        telas = self.estado.setdefault("telas", {})
        telas[modulo] = int(telas.get(modulo) or 0) + 1
        rec = self.estado.setdefault("recentes", [])
        rec.append([self.agora_txt(), modulo, etapa])
        del rec[:-MAX_RECENTES]
        self.gravar()

    def recentes(self, n: int = 8) -> list:
        """Últimas telas (rótulos amigáveis), da mais antiga para a mais recente — vai como DADOS para a IA."""
        return [f"{h} {rotulo_tela(m, e)}" for h, m, e in self.estado.get("recentes", [])[-n:]]

    def apagar(self):
        self.estado = estado_vazio(self.hoje())
        self.estado["sessoes"] = 1
        self.eventos.clear()
        self.gravar()

    # ------------------------------------------------------------ padrões
    def _pode_perguntar(self) -> bool:
        return self.ultima_pergunta is None or self.relogio() - self.ultima_pergunta >= INTERVALO_PERGUNTAS_S

    def proxima_pergunta(self) -> Optional[Pergunta]:
        """Pergunta a fazer agora (ou None). Chamado depois de ``registrar``."""
        if not self._pode_perguntar():
            return None
        p = None
        if self.pendentes:
            p = self.pendentes.pop(0)
        if p is None:
            p = self._procurando() or self._voltas()
        if p is not None:
            self.ultima_pergunta = self.relogio()
            self.ja_perguntado.add((p.tipo, p.tela))
        return p

    def _procurando(self) -> Optional[Pergunta]:
        t = self.relogio()
        janela = [(m, e) for (ti, m, e) in self.eventos if t - ti <= JANELA_PROCURANDO_S]
        if len(set(janela)) < TELAS_PROCURANDO or ("procurando", ("", "")) in self.ja_perguntado:
            return None
        return Pergunta("procurando", "Você passou por várias telas agora há pouco. Está procurando alguma "
                                      "função? Posso ajudar a encontrar.",
                        [("ajuda", "Sim, me ajude"), ("nao", "Agora não")])

    def _voltas(self) -> Optional[Pergunta]:
        if not self.eventos:
            return None
        t, m, e = self.eventos[-1]
        n = sum(1 for (ti, mi, ei) in self.eventos if (mi, ei) == (m, e) and t - ti <= JANELA_VOLTAS_S)
        if n < VOLTAS or ("voltas", (m, e)) in self.ja_perguntado:
            return None
        return Pergunta("voltas", f"Você voltou a {rotulo_tela(m, e)} algumas vezes. Quer que eu explique como "
                                  "usar esta tela?", [("ajuda", "Sim, explique"), ("nao", "Não, obrigado")],
                        tela=(m, e))

    def _pergunta_boas_vindas(self) -> Optional[Pergunta]:
        if self.estado.get("boas_vindas"):
            return None
        return Pergunta("boas_vindas", "Olá! Sou o Copiloto AtivaLICITEI. Vou acompanhar o seu uso e dar dicas "
                                       "pelo caminho. Clique em mim sempre que precisar.",
                        [("ok", "Vamos lá"), ("config", "Ajustar dicas")])

    def _pergunta_apoio(self) -> Optional[Pergunta]:
        a = self.estado.get("apoio") or {}
        if a.get("status") == "apoiou" or int(self.estado.get("sessoes") or 0) < APOIO_SESSOES:
            return None
        hoje = self.hoje()
        try:
            inicio = date.fromisoformat(self.estado.get("inicio") or hoje.isoformat())
        except ValueError:
            inicio = hoje
        if (hoje - inicio).days < APOIO_DIAS_USO:
            return None
        try:
            ultima = date.fromisoformat(a.get("perguntado_em") or "")
            if (hoje - ultima).days < APOIO_REPETIR_DIAS:
                return None
        except ValueError:
            pass
        return Pergunta("apoio", "O AtivaLICITEI é um projeto independente. Você já apoiou o projeto? Qualquer "
                                 "colaboração ajuda a manter novas versões.",
                        [("apoiar", "Quero apoiar"), ("apoiou", "Já apoiei"), ("depois", "Agora não")])

    def _pergunta_novidade(self) -> Optional[Pergunta]:
        if int(self.estado.get("sessoes") or 0) < 2 or self.estado.get("novidade_em") == self.hoje().isoformat():
            return None
        telas = self.estado.get("telas") or {}
        for modulo, texto in NOVIDADES:
            if not telas.get(modulo):
                return Pergunta("novidade", texto, [("mostrar", "Mostrar"), ("depois", "Depois")], alvo=modulo)
        return None

    # ------------------------------------------------------------ respostas
    def responder(self, p: Pergunta, resposta: str) -> None:
        hoje = self.hoje().isoformat()
        if p.tipo == "boas_vindas":
            self.estado["boas_vindas"] = True
        elif p.tipo == "apoio":
            a = self.estado.setdefault("apoio", {})
            a["perguntado_em"] = hoje
            if resposta == "apoiou":
                a["status"] = "apoiou"
        elif p.tipo == "novidade":
            self.estado["novidade_em"] = hoje
        self.gravar()


def dias(n: int) -> timedelta:   # atalho para os testes
    return timedelta(days=n)
