@echo off
rem AtivaLICITEI Worker: Radar Automatico, fila do WhatsApp e agente de IA, sem janela.
rem Tambem pode ser iniciado em Automacoes > Worker. Apenas uma instancia roda por vez.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Ambiente nao encontrado. Execute instalar.bat primeiro.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import apscheduler" >nul 2>&1
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
start "" ".venv\Scripts\pythonw.exe" "%~dp0worker.py"
