@echo off
rem Instala o PC Monitor (cria ambiente virtual, instala dependencias e baixa o LibreHardwareMonitor)
cd /d "%~dp0"
echo === Instalando PC Monitor ===
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% --version || goto erro
%PY% -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" || goto versao
%PY% -m venv .venv || goto erro
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt || goto erro
python setup_lhm.py
echo.
echo Instalacao concluida. Para abrir, de dois cliques em executar.bat
pause
exit /b 0

:versao
echo.
echo Versao do Python nao suportada. Use o Python 3.10 a 3.13 (o pythonnet ainda nao funciona no 3.14).
pause
exit /b 1

:erro
echo.
echo Falha na instalacao. Confira se o Python 3.10 a 3.13 esta instalado (python.org) com "Add Python to PATH".
pause
exit /b 1
