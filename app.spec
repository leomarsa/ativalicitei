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

ocr_ausentes = [nome for nome in ("pypdfium2", "rapidocr", "onnxruntime") if find_spec(nome) is None]
if ocr_ausentes:
    raise SystemExit("Build interrompido. Dependências de OCR ausentes na .venv: "
                     + ", ".join(ocr_ausentes) + ". Consulte BUILD_WINDOWS.md.")

ocr_datas, ocr_binaries, ocr_hidden = collect_all("rapidocr")
datas += ocr_datas

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=datas,
    binaries=ocr_binaries,
    excludes=["pymupdf", "fitz"],
    hiddenimports=["tkinter", "sqlite3", "apscheduler.executors.pool",
                   "apscheduler.schedulers.background", "backup_ui", "backup_manager",
                   "backup_restore", "backup_crypto", "onnxruntime", *ocr_hidden, *libraries.values()],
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
