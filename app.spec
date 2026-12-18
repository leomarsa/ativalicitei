# -*- mode: python ; coding: utf-8 -*-
from importlib.util import find_spec
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata

root = Path(SPECPATH)
libraries = {
    "APScheduler": "apscheduler",
    "OpenPyXL": "openpyxl",
    "HTTPX": "httpx",
    "Tenacity": "tenacity",
    "Pytest": "pytest",
    "beautifulsoup4": "bs4",
    "Pandas": "pandas",
    "RapidFuzz": "rapidfuzz",
}
datas = [(str(root / "assets"), "assets"), (str(root / "catalogos"), "catalogos")]
for package in libraries:
    datas += copy_metadata(package)

# OCR local (RapidOCR + ONNX Runtime + pypdfium2) entra no executável quando instalado na .venv.
# Sem ele, o build continua desde que a leitura alternativa pelo Claude (SDK "anthropic") esteja disponível:
# as páginas digitalizadas passam a ser lidas pelo Claude, com autorização do usuário em cada envio.
ocr_ausentes = [nome for nome in ("pypdfium2", "rapidocr", "onnxruntime") if find_spec(nome) is None]
ocr_binaries, ocr_hidden = [], []
if ocr_ausentes:
    if find_spec("anthropic") is None:
        raise SystemExit("Build interrompido. OCR local ausente (" + ", ".join(ocr_ausentes) + ") e SDK "
                         "\"anthropic\" ausente: nenhum leitor de PDF digitalizado. Consulte BUILD_WINDOWS.md.")
    print("AVISO: OCR local ausente na .venv (" + ", ".join(ocr_ausentes) + "). O executável lerá PDFs "
          "digitalizados somente pelo Claude, com autorização do usuário.")
else:
    for pacote in ("rapidocr", "pypdfium2", "pypdfium2_raw"):
        if find_spec(pacote) is None:
            continue
        pdatas, pbins, phidden = collect_all(pacote)
        datas += pdatas
        ocr_binaries += pbins
        ocr_hidden += phidden
    ocr_hidden.append("onnxruntime")

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=datas,
    binaries=ocr_binaries,
    excludes=["pymupdf", "fitz"],
    hiddenimports=["tkinter", "sqlite3", "apscheduler.executors.pool",
                   "apscheduler.schedulers.background", "backup_ui", "backup_manager",
                   "backup_restore", "backup_crypto", "leitura_edital", "cotacao_ia_fluxo", "cadastro_cnpj",
                   # Pillow carrega o _tkinter_finder pelo módulo C (_imagingtk): o PyInstaller não o detecta e
                   # o ImageTk falha no executável ("No module named PIL._tkinter_finder") nos ícones do Dashboard.
                   "PIL._tkinter_finder", "tela_carregamento", *ocr_hidden, *libraries.values()],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="AtivaLICITEI",
    console=False,
    upx=False,
    icon=str(root / "assets" / "icone.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="AtivaLICITEI")
