@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
)
start "" ".venv\Scripts\pythonw.exe" -m app.ui
