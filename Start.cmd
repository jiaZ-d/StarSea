@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3.11 -m venv .venv
  )
  if errorlevel 1 goto fail
)
if not exist ".venv\installed.txt" goto install
fc /b desktop\requirements.txt .venv\installed.txt >nul
if not errorlevel 1 goto game
:install
".venv\Scripts\python.exe" -m pip install -r desktop\requirements.txt
if errorlevel 1 goto fail
copy /y desktop\requirements.txt .venv\installed.txt >nul
:game
".venv\Scripts\python.exe" desktop\main.py
if not errorlevel 1 exit /b 0
:fail
echo Please check Python 3.11 x64, the package installation, and OpenGL 3.3. See README.md.
pause
exit /b 1
