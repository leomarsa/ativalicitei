@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" exit /b 1
".venv\Scripts\python.exe" validar_isolado.py %* > validacao.log 2>&1
set "RC=%ERRORLEVEL%"
type validacao.log
exit /b %RC%
