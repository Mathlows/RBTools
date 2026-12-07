@echo off
rem Double-clique sur ce fichier pour lancer RB Tools (Windows).
chcp 65001 >nul
cd /d "%~dp0"
title RB Tools

rem --- Trouver Python : lanceur "py" ou "python" ---
py -3 --version >nul 2>nul
if not errorlevel 1 goto :usepy
python --version >nul 2>nul
if not errorlevel 1 goto :usepython
goto :nopython
:usepy
set "PY=py -3"
goto :setup
:usepython
set "PY=python"
:setup

rem --- Premiere installation (ou installation incomplete) ---
if exist ".venv\installed.ok" goto :run
echo Premiere installation, patiente une a deux minutes...
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 goto :err
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -e .
if errorlevel 1 goto :err
echo ok> ".venv\installed.ok"

:run
echo.
echo RB Tools demarre... Le navigateur va s'ouvrir. Ferme cette fenetre pour quitter.
echo.
if "%~1"=="--check" goto :check
".venv\Scripts\python.exe" -m rbtools
if errorlevel 1 goto :crash
exit /b 0

:check
".venv\Scripts\python.exe" -m rbtools --help
if errorlevel 1 exit /b 1
exit /b 0

:nopython
echo Python 3 est introuvable.
echo Installe-le depuis https://www.python.org/downloads/
echo Pendant l'installation, coche la case "Add python.exe to PATH", puis relance ce fichier.
pause
exit /b 1

:err
echo.
echo L'installation a echoue. Copie le message d'erreur ci-dessus et envoie-le.
pause
exit /b 1

:crash
echo.
echo RB Tools s'est arrete avec une erreur. Copie le message ci-dessus et envoie-le.
pause
exit /b 1
