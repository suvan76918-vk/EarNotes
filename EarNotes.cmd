@echo off
set "ENV=%LOCALAPPDATA%\EarNotes\venv\Scripts"
if not exist "%ENV%\pythonw.exe" (
  echo First run "Setup (run once).cmd" in this folder.
  pause
  exit /b 1
)
set HF_HUB_DISABLE_SYMLINKS_WARNING=1
set PYTHONDONTWRITEBYTECODE=1
start "" "%ENV%\pythonw.exe" "%~dp0app.py"
