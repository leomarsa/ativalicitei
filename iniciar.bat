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
rem Versao 2.3 (Radar Licitei) usa requests e pypdf: instala se ainda nao estiverem no ambiente
".venv\Scripts\python.exe" -c "import requests, pypdf" >nul 2>&1
if errorlevel 1 (
  echo Atualizando as dependencias do AtivaLICITEI ...
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"

