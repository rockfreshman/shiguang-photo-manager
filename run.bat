@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto run

echo [Shiguang] First launch: creating a local Python environment...
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo [Shiguang] Python 3.11 or newer is required. Install it from https://www.python.org/downloads/
  echo and run this file again.
  pause
  exit /b 1
)

echo [Shiguang] Installing required packages. This only happens on the first launch...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo [Shiguang] Dependency installation failed. Check your internet connection and try again.
  pause
  exit /b 1
)

:run
start "" ".venv\Scripts\pythonw.exe" "%~dp0run.py"
endlocal
