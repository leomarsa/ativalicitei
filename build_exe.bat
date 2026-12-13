@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Prepare o ambiente conforme BUILD_WINDOWS.md.
    exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean app.spec
exit /b %ERRORLEVEL%
