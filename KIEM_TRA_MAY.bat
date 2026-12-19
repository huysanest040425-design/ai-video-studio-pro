@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\test.ps1
.venv\Scripts\python.exe -m app doctor > docs\DOCTOR_WINDOWS.json
echo.
echo Da xong. Gui 2 file docs\TEST_RUN_WINDOWS.txt va docs\DOCTOR_WINDOWS.json cho Claude.
pause
