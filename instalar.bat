@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title AtivaLICITEI - Instalacao
echo ==================================================
echo   AtivaLICITEI - instalacao das dependencias
echo ==================================================
echo.

set "PY="
where py >nul 2>&1
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>&1
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python 3 nao encontrado.
  echo Instale pelo site https://www.python.org/downloads/ marcando "Add python.exe to PATH"
  echo e execute este arquivo novamente.
  pause
  exit /b 1
)

%PY% -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>&1
if errorlevel 1 (
  echo E necessario Python 3.10 ou superior com Tkinter - opcao "tcl/tk and IDLE" do instalador.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual em .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Falha ao criar o ambiente virtual.
    pause
    exit /b 1
  )
)

echo Instalando dependencias ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo Falha ao instalar as dependencias. Verifique a conexao com a internet.
  pause
  exit /b 1
)

echo.
echo Testando o modulo de calculos ...
".venv\Scripts\python.exe" -m unittest discover -s tests
if errorlevel 1 (echo Falha nos testes. & pause & exit /b 1)
echo.
echo Instalacao concluida. Use iniciar.bat para abrir o AtivaLICITEI.
pause

