"""Créditos e canais oficiais do desenvolvedor do AtivaLICITEI."""

DESENVOLVEDOR = "Leomar Soares de Almeida"
WHATSAPP = "(65) 99676-0062"
WHATSAPP_URL = "https://wa.me/5565996760062"
EMAIL = "leomarsa@gmail.com"
GITHUB = "https://github.com/leomarsa/ativalicitei"
PIX = EMAIL
PIX_TIPO = "E-mail"
PIX_BENEFICIARIO = DESENVOLVEDOR
PIX_CIDADE = "CUIABA"
SITE = GITHUB
SITE_CURTO = "github.com/leomarsa/ativalicitei"
DOCUMENTACAO = f"{GITHUB}/tree/main/docs"
VERSOES = f"{GITHUB}/blob/main/CHANGELOG.md"
LICENCA = "MIT"
ANO = 2026
COPYRIGHT = f"© {ANO} {DESENVOLVEDOR}"
CURTO = COPYRIGHT

DESCRICAO = ("Sistema inteligente de gestão, monitoramento, cotações e análise estratégica "
             "de licitações públicas.")
SELO = "Gratuito • Código aberto • Licença MIT"
APOIO_TITULO = "Apoie o AtivaLICITEI"
APOIO_MENSAGEM = (
    "O AtivaLICITEI é um projeto gratuito e de código aberto, desenvolvido para facilitar a participação "
    "de empresas em licitações públicas.\n\n"
    "Se este sistema ajuda sua empresa, considere contribuir voluntariamente com sua manutenção, evolução "
    "e desenvolvimento de novas funcionalidades.")
APOIO_CONVITE = (
    "O AtivaLICITEI é gratuito. Se ele ajuda você a encontrar oportunidades e organizar suas cotações, "
    "considere apoiar o desenvolvimento do projeto.\n\n"
    "Sua contribuição ajuda a manter o sistema atualizado e a desenvolver novas funcionalidades. "
    "O apoio é voluntário e qualquer valor é bem-vindo."
)
APOIO_CHAMADA = "Apoie com qualquer valor via PIX."
APOIO_RODAPE = "Contribuição voluntária • O sistema continua gratuito."
APOIO_TOOLTIP = "Ajude a manter o AtivaLICITEI gratuito"
AGRADECIMENTO = "Chave PIX copiada. Muito obrigado pelo seu apoio ao AtivaLICITEI!"
COMPARTILHADO = "Endereço do projeto copiado. Obrigado por divulgar o AtivaLICITEI!"


def abrir_site():
    import webbrowser
    webbrowser.open(GITHUB)


def abrir_whatsapp():
    import webbrowser
    webbrowser.open(WHATSAPP_URL)


def abrir_email():
    import webbrowser
    webbrowser.open(f"mailto:{EMAIL}?subject=AtivaLICITEI")


def abrir_documentacao():
    import webbrowser
    webbrowser.open(DOCUMENTACAO)


def abrir_versoes():
    import webbrowser
    webbrowser.open(VERSOES)


def propriedades_excel(wb, titulo=""):
    """Grava a autoria nas propriedades do Excel."""
    p = wb.properties
    p.creator = DESENVOLVEDOR
    p.lastModifiedBy = "AtivaLICITEI"
    if titulo:
        p.title = titulo
    p.description = f"Gerado pelo AtivaLICITEI. {COPYRIGHT} · {GITHUB}"
    p.keywords = "AtivaLICITEI; licitações"
