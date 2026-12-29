@echo off
rem Dev-run ExtremeAppPlayer from source (Windows, no build needed):
rem   1. Install Python 3.12 from python.org (tick "Add python.exe to PATH")
rem   2. Double-click this file.
cd /d "%~dp0"
where python >nul 2>&1 || (
  echo Python not found. Install Python 3.12 from https://www.python.org/downloads/
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m app.main
