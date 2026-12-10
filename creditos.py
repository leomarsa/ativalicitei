"""
creditos.py - Informações do desenvolvedor do AtivaLICITEI (exibidas no sistema, no "Sobre" e nos relatórios).
"""

DESENVOLVEDOR = "LSA PRODUTOS E SERVIÇOS DE TECNOLOGIA LTDA"
CNPJ = "35.121.945/0001-46"
SITE = "https://lsabrasil.com.br/"
SITE_CURTO = "lsabrasil.com.br"
ANO = 2026

#: linha oficial de direitos autorais
COPYRIGHT = f"© {ANO} {DESENVOLVEDOR} · CNPJ {CNPJ}"
#: versão curta para espaços estreitos (barra lateral)
CURTO = f"© {ANO} LSA Tecnologia"


def abrir_site():
    import webbrowser
    webbrowser.open(SITE)


def propriedades_excel(wb, titulo=""):
    """Grava autoria nas propriedades do arquivo Excel (Arquivo › Informações)."""
    p = wb.properties
    p.creator = "AtivaLICITEI"
    p.lastModifiedBy = "AtivaLICITEI"
    if titulo:
        p.title = titulo
    p.description = f"Gerado pelo AtivaLICITEI. {COPYRIGHT} · {SITE}"
    p.keywords = "AtivaLICITEI; LSA"
