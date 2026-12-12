@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title AtivaLICITEI - Instalacao
echo ==================================================
echo   AtivaLICITEI - instalacao das dependencias
echo ==================================================
echo.

if exist ".venv\Scripts\python.exe" goto :preparar_dependencias

set "PY="
py -3 -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo E necessario Python 3.9 ou superior com Tkinter.
  echo Instale pelo site https://www.python.org/downloads/ e habilite a opcao Tcl/Tk.
  pause
  exit /b 1
)

echo Criando ambiente virtual em .venv ...
%PY% -m venv .venv
if errorlevel 1 (
  echo Falha ao criar o ambiente virtual.
  pause
  exit /b 1
)

:preparar_dependencias
".venv\Scripts\python.exe" -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if errorlevel 1 (
  echo O ambiente .venv precisa usar Python 3.9 ou superior com Tkinter.
  pause
  exit /b 1
)

echo Instalando dependencias ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-dev.txt
if errorlevel 1 (
  echo Falha ao instalar as dependencias. Verifique a conexao com a internet.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -m pip check
if errorlevel 1 (
  echo Foram encontrados conflitos entre as dependencias instaladas.
  pause
  exit /b 1
)

echo PyMuPDF: licenca AGPL ou comercial. Consulte a secao de instalacao do README.
echo.
echo Validando a aplicacao ...
call validar.bat
if errorlevel 1 (
  echo Dependencias instaladas, mas a validacao falhou.
  pause
  exit /b 1
)
echo.
echo Instalacao concluida. Use iniciar.bat para abrir o AtivaLICITEI.
pause
