"""Créditos e canais oficiais do desenvolvedor do AtivaLICITEI."""

DESENVOLVEDOR = "Leomar Soares de Almeida"
WHATSAPP = "(65) 99676-0062"
WHATSAPP_URL = "https://wa.me/5565996760062"
EMAIL = "leomarsa@gmail.com"
GITHUB = "https://github.com/leomarsa/ativalicitei"
PIX = EMAIL
SITE = GITHUB
SITE_CURTO = "github.com/leomarsa/ativalicitei"
ANO = 2026
COPYRIGHT = f"© {ANO} {DESENVOLVEDOR}"
CURTO = COPYRIGHT


def abrir_site():
    import webbrowser
    webbrowser.open(GITHUB)


def abrir_whatsapp():
    import webbrowser
    webbrowser.open(WHATSAPP_URL)


def abrir_email():
    import webbrowser
    webbrowser.open(f"mailto:{EMAIL}")


def propriedades_excel(wb, titulo=""):
    """Grava a autoria nas propriedades do Excel."""
    p = wb.properties
    p.creator = DESENVOLVEDOR
    p.lastModifiedBy = "AtivaLICITEI"
    if titulo:
        p.title = titulo
    p.description = f"Gerado pelo AtivaLICITEI. {COPYRIGHT} · {GITHUB}"
    p.keywords = "AtivaLICITEI; licitações"
