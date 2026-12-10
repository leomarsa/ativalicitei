"""
automacao_modelos.py - Modelos opcionais de automação para o portfólio da Ativa Soluções Tech.

Os modelos NÃO são gravados no banco: ao escolher um modelo, o formulário de cadastro é preenchido e a automação
nasce DESATIVADA (status pausado), para ser revisada/personalizada antes de iniciar o monitoramento.
Sem valores financeiros pré-definidos (faixa de valor em branco).
"""

from __future__ import annotations

_COMUM = {"operador": "ou", "regra_exclusao": "prioritaria", "ufs": "MT", "regioes": "", "modalidades": "6,8,4",
          "fontes": "ambas", "frequencia": "60", "dias_semana": "0,1,2,3,4", "hora_inicio": "07:00",
          "hora_fim": "19:00", "horarios_envio": "08:00,12:00,17:00", "modo_envio": "resumo",
          "fuso": "America/Cuiaba", "situacoes": "abertas", "incluir_sigiloso": 1, "pontuacao_minima": 60,
          "prioridade": "media", "status": "pausado", "notificar_painel": 1,
          "tipos_notificacao": "nova,alta_prioridade,alteracao,republicacao,prazo,encerramento",
          "acoes": "registrar_radar,analisar_ia,gerar_resumo,whatsapp", "dias_encerramento": 3}

MODELOS = [
    {"nome": "Painéis LED indoor e outdoor", "categoria": "Painéis LED", "prioridade": "alta",
     "palavras": "painel LED\npainel de LED\npainéis de LED\nLED outdoor\nLED indoor\nvideowall\nvideo wall\n"
                 "display digital\ntela de LED",
     "excluir": "lâmpada LED\nlâmpadas LED\niluminação pública\nluminária\nluminárias\nrefletor\nfarol automotivo"},
    {"nome": "Lousas digitais e telas interativas", "categoria": "Lousas e telas interativas", "prioridade": "alta",
     "palavras": "lousa digital\nlousa interativa\nquadro interativo\ntela interativa\nmonitor interativo\n"
                 "painel interativo\nsmart board",
     "excluir": "quadro branco\nquadro de avisos\nlousa de vidro"},
    {"nome": "Totens digitais e de autoatendimento", "categoria": "Totens",
     "palavras": "totem digital\ntotem de autoatendimento\ntotem interativo\nquiosque digital\nsinalização digital\n"
                 "digital signage",
     "excluir": "totem de álcool\ntotem de álcool em gel\ntotem dispenser"},
    {"nome": "Sonorização e iluminação", "categoria": "Som e iluminação",
     "palavras": "sonorização\nsistema de som\ncaixa de som\nmesa de som\niluminação cênica\nmoving head\n"
                 "equipamentos de áudio",
     "excluir": "iluminação pública\nlâmpada\nluminária pública"},
    {"nome": "Locação de equipamentos para eventos", "categoria": "Eventos",
     "palavras": "locação de equipamentos para eventos\nlocação de som\nlocação de palco\nlocação de painel de LED\n"
                 "locação de gerador\nestrutura para eventos",
     "excluir": "locação de veículos\nlocação de imóvel\nlocação de máquinas pesadas"},
    {"nome": "Computadores, notebooks e tablets", "categoria": "Informática",
     "palavras": "computador\ncomputadores\nnotebook\nnotebooks\ntablet\ntablets\nmicrocomputador\nestação de trabalho\n"
                 "chromebook",
     "excluir": "manutenção de computadores\nlocação de impressoras\nsuprimentos de informática\ncartucho\ntoner"},
    {"nome": "CFTV e segurança eletrônica", "categoria": "Segurança eletrônica",
     "palavras": "CFTV\ncircuito fechado de televisão\ncâmeras de segurança\nvideomonitoramento\nalarme monitorado\n"
                 "controle de acesso\nsegurança eletrônica",
     "excluir": "vigilância armada\nvigilância patrimonial\nsegurança armada"},
    {"nome": "Infraestrutura de redes e telecomunicações", "categoria": "Redes e telecom",
     "palavras": "cabeamento estruturado\nrede lógica\nfibra óptica\nswitch\nroteador\nrede sem fio\nwi-fi\n"
                 "telecomunicações\naccess point",
     "excluir": "rede de esgoto\nrede de água\nrede elétrica de distribuição\ntelefonia móvel pessoal"},
    {"nome": "Estruturas de eventos, palcos e treliças", "categoria": "Estruturas para eventos",
     "palavras": "palco\npalcos\ntreliça\ntreliças\ngrid de alumínio\nestrutura metálica para eventos\ntenda\n"
                 "arquibancada",
     "excluir": "treliça para construção civil\nestrutura metálica de cobertura predial"},
    {"nome": "Sistemas de gestão, software e automação", "categoria": "Software",
     "palavras": "sistema de gestão\nsoftware\nlicença de software\nsistema informatizado\nautomação de processos\n"
                 "solução tecnológica\nplataforma digital",
     "excluir": "software de folha de pagamento\nsistema contábil público"},
    {"nome": "Climatizadores", "categoria": "Climatização",
     "palavras": "climatizador\nclimatizadores\nclimatizador evaporativo\nclimatização evaporativa",
     "excluir": "ar condicionado split\nmanutenção de ar condicionado\nPMOC"},
    {"nome": "Mobiliário tecnológico e púlpitos digitais", "categoria": "Mobiliário tecnológico",
     "palavras": "púlpito digital\npúlpito eletrônico\nmesa interativa\nmobiliário tecnológico\nrack para TV\n"
                 "suporte para TV\ncarrinho de recarga",
     "excluir": "mobiliário escolar comum\ncadeira escolar\nmesa de escritório"},
]


def nomes() -> list:
    return [m["nome"] for m in MODELOS]


def modelo(nome: str) -> dict:
    """Cópia completa do modelo (campos comuns + específicos), DESATIVADA e sem destinatários."""
    for m in MODELOS:
        if m["nome"] == nome:
            d = dict(_COMUM)
            d.update(m)
            d["descricao"] = (f"Modelo “{m['nome']}”: revise estados, palavras-chave, destinatários e horários antes "
                              "de ativar.")
            d["destinatarios"] = ""
            d["municipios"] = "[]"
            return d
    raise KeyError(nome)
