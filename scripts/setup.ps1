# Tạo môi trường Python riêng cho dự án. Không cần quyền Admin, không đổi cấu hình Windows.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$py = $null
foreach ($v in @("3.12","3.11","3.13")) { try { & py -$v -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { $py = @("py","-$v"); break } } catch {} }
if (-not $py) { if (Get-Command python -ErrorAction SilentlyContinue) { $py = @("python") } else { Write-Host "Chưa có Python 3.11+. Cài từ python.org rồi chạy lại." -ForegroundColor Red; exit 1 } }
if (-not (Test-Path ".venv")) { if ($py.Count -gt 1) { & $py[0] $py[1] -m venv .venv } else { & $py[0] -m venv .venv } }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m app doctor
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -and -not (Test-Path "tools\ffmpeg\bin\ffmpeg.exe")) {
  Write-Host "Chưa có FFmpeg. Cách cài (anh tự quyết): winget install Gyan.FFmpeg  hoặc giải nén bản FFmpeg vào tools\ffmpeg\bin" -ForegroundColor Yellow
}
