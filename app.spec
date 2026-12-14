# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata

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

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=datas,
    excludes=["pymupdf", "fitz"],
    hiddenimports=["tkinter", "sqlite3", "apscheduler.executors.pool",
                   "apscheduler.schedulers.background", "backup_ui", "backup_manager",
                   "backup_restore", "backup_crypto", *libraries.values()],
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
