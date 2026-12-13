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

%PY% -c "import sys, tkinter; assert sys.version_info >= (3, 9)" >nul 2>&1
if errorlevel 1 (
  echo E necessario Python 3.9 ou superior com Tkinter - opcao "tcl/tk and IDLE" do instalador.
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

if exist "database\ativalicitei.db" if exist "backup_manager.py" (
  echo Fazendo backup rapido dos dados antes de atualizar ...
  ".venv\Scripts\python.exe" backup_manager.py --antes-atualizacao
)

echo Instalando dependencias ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo Falha ao instalar as dependencias. Verifique a conexao com a internet.
  pause
  exit /b 1
)

echo.
echo Executando os testes automatizados (nao usam suas credenciais nem o banco real) ...
if not exist "logs" mkdir "logs"
".venv\Scripts\python.exe" -m unittest discover -s tests > "logs\testes_instalacao.txt" 2>&1
if errorlevel 1 (
  type "logs\testes_instalacao.txt"
  echo.
  echo Alguns testes falharam. O resultado completo ficou em logs\testes_instalacao.txt
) else (
  echo Testes concluidos sem falhas. Resultado em logs\testes_instalacao.txt
)
echo.
echo Instalacao concluida. Use iniciar.bat para abrir o AtivaLICITEI.
pause
