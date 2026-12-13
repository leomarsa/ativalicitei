@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
set "ISCC=%ProgramFiles%\Inno Setup 7\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo Compilador ISCC.exe nao encontrado.
    exit /b 1
)
if not exist "%PY%" (
    echo Ambiente .venv nao encontrado. Consulte BUILD_WINDOWS.md.
    exit /b 1
)
echo [1/3] Instalando dependencias...
"%PY%" -m pip install --disable-pip-version-check -r requirements.txt -r requirements-dev.txt -r requirements-build.txt
if errorlevel 1 exit /b 1
echo [2/3] Gerando executavel...
call build_exe.bat
if errorlevel 1 exit /b 1
echo [3/3] Gerando instalador...
set "APP_VERSION="
for /f "tokens=3" %%V in ('findstr /B /C:"VERSAO = " main.py') do set "APP_VERSION=%%~V"
if not defined APP_VERSION (
    echo Nao foi possivel identificar a versao em main.py.
    exit /b 1
)
"%ISCC%" "/DAppVersion=%APP_VERSION%" "%~dp0installer.iss"
if errorlevel 1 exit /b 1
if not exist "dist\installer\AtivaLICITEI-Setup-x64.exe" exit /b 1
echo Instalador gerado em "%~dp0dist\installer\AtivaLICITEI-Setup-x64.exe"
exit /b 0
