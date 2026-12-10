@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Primeira execucao: instalando o ambiente do AtivaLICITEI ...
  call "%~dp0instalar.bat"
)
if not exist ".venv\Scripts\pythonw.exe" (
  echo Nao foi possivel preparar o ambiente. Execute instalar.bat e verifique as mensagens.
  pause
  exit /b 1
)
rem 2.3 (Radar) usa requests e pypdf; 2.4 (Dashboard) usa tzdata; 2.5 (Claude) usa anthropic; 2.7 (Worker) usa apscheduler
".venv\Scripts\python.exe" -c "import requests, pypdf, tzdata, anthropic, apscheduler" >nul 2>&1
if errorlevel 1 (
  echo Atualizando as dependencias do AtivaLICITEI ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
