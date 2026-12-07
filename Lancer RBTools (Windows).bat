@echo off
rem Double-clique sur ce fichier pour lancer RB Tools (Windows).
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel% neq 0 (
  echo Python 3 est introuvable. Installe-le depuis https://www.python.org/downloads/ (coche "Add python.exe to PATH").
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Premiere installation, patiente une minute...
  py -3 -m venv .venv || goto :err
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -e . || goto :err
)
".venv\Scripts\python.exe" -m rbtools
exit /b 0
:err
echo L'installation a echoue.
pause
exit /b 1
