Set-Location (Join-Path $PSScriptRoot "..")
& .\.venv\Scripts\python.exe -m pytest -q tests | Tee-Object -FilePath "docs\TEST_RUN_WINDOWS.txt"
