@echo off
rem Double-clique sur ce fichier pour lancer RB Tools (Windows).
chcp 65001 >nul
cd /d "%~dp0"
title RB Tools

rem --- Trouver un Python compatible (3.10 a 3.14 : la librairie qui lit la base
rem --- Rekordbox n'existe pas encore pour les versions plus recentes) ---
set "PY="
if exist ".venv\installed.ok" goto :run
for %%v in (3.13 3.14 3.12 3.11 3.10) do call :trypy %%v
if defined PY goto :setup
python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto :setup
rem Aucun Python compatible : on tente d'installer Python 3.13 via le gestionnaire Python
py install --help >nul 2>nul
if errorlevel 1 goto :nopython
echo Installation de Python 3.13 (compatible avec Rekordbox)...
py install 3.13
call :trypy 3.13
if not defined PY goto :nopython

:setup
rem --- Premiere installation (ou reprise d'une installation ratee) ---
echo Premiere installation avec %PY%, patiente une a deux minutes...
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv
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
echo Aucun Python compatible trouve : RB Tools a besoin de Python 3.10 a 3.14.
echo Installe Python 3.13 depuis https://www.python.org/downloads/ (choisis une version 3.13.x)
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

:trypy
if defined PY goto :eof
py -%1 --version >nul 2>nul
if errorlevel 1 goto :eof
set "PY=py -%1"
goto :eof
