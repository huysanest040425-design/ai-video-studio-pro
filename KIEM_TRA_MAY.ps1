#Requires -Version 5.1
<#
  KIỂM TRA MÁY + CÀI ĐẶT AI VIDEO STUDIO PRO (Windows 10/11, PowerShell 5.1, không cần quyền Admin)
  Cách chạy: chuột phải tệp này > "Run with PowerShell".
  - Chỉ cài vào thư mục .venv bên trong thư mục phần mềm; không đổi Python khác, không đổi chính sách hệ thống.
  - Thư viện được khóa phiên bản và kiểm SHA256 (requirements*.lock).
  - Kết quả: docs\DOCTOR_WINDOWS.json, docs\TEST_RUN.txt, docs\TEST_REPORT.json, docs\SETUP_LOG.txt
#>
$ErrorActionPreference = "Continue"
$Root = $PSScriptRoot
Set-Location -LiteralPath $Root
$Docs = Join-Path $Root "docs"
New-Item -ItemType Directory -Force -Path $Docs | Out-Null
$Log = Join-Path $Docs "SETUP_LOG.txt"
"[$(Get-Date -Format s)] Bat dau" | Out-File -LiteralPath $Log -Encoding utf8

function Say([string]$m, [string]$c = "Gray") { Write-Host $m -ForegroundColor $c; $m | Out-File -LiteralPath $Log -Append -Encoding utf8 }
function Stop-With([string]$m, [int]$code) { Say $m "Red"; Say "KET THUC voi ma loi $code"; Read-Host "Nhan Enter de dong"; exit $code }

# 1) Tìm Python 64-bit 3.11-3.13 (không tin alias Microsoft Store)
$probe = "import sys,struct;print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P')*8))"
$py = $null; $pyArgs = @()
foreach ($c in @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))) {
  $exe = $c[0]; $a = @(); if ($c.Count -gt 1) { $a = $c[1..($c.Count - 1)] }
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
  $ver = & $exe @a -c $probe 2>$null
  if ($LASTEXITCODE -eq 0 -and "$ver" -match '^3\.(11|12|13) 64$') { $py = $exe; $pyArgs = $a; Say "Python: $ver ($exe $a)" "Green"; break }
}
if (-not $py) { Stop-With "Chua co Python 64-bit 3.11/3.12/3.13. Anh cai tu python.org (ban Windows installer 64-bit) roi chay lai." 10 }

# 2) Môi trường riêng .venv
$VPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VPy)) {
  & $py @pyArgs -m venv (Join-Path $Root ".venv")
  if ($LASTEXITCODE -ne 0) { Stop-With "Tao .venv that bai (ma $LASTEXITCODE)" 11 }
}

# 3) Cài thư viện đã khóa hash (cần Internet lần đầu)
foreach ($lock in @("requirements.lock", "requirements-test.lock")) {
  & $VPy -m pip install --disable-pip-version-check --no-input --only-binary=:all: --require-hashes --no-deps -r (Join-Path $Root $lock) 2>&1 | Out-File -LiteralPath $Log -Append -Encoding utf8
  if ($LASTEXITCODE -ne 0) { Stop-With "Cai thu vien tu $lock that bai (ma $LASTEXITCODE). Xem docs\SETUP_LOG.txt" 12 }
}
Say "Da cai thu vien." "Green"

# 4) Kiểm tra máy
& $VPy -m app doctor --out (Join-Path $Docs "DOCTOR_WINDOWS.json") | Out-Null
$doctorCode = $LASTEXITCODE
if ($doctorCode -ne 0) { Say "Kiem tra may CHUA DAT (ma $doctorCode). Xem docs\DOCTOR_WINDOWS.json (muc problems)." "Yellow" } else { Say "Kiem tra may: DAT" "Green" }

# 5) Chạy toàn bộ kiểm thử (không tính bài bỏ qua là đạt)
if ($doctorCode -eq 0) {
  & $VPy -m app selftest --out $Docs | Out-Null
  $testCode = $LASTEXITCODE
  if ($testCode -ne 0) { Say "Kiem thu CHUA DAT (ma $testCode). Xem docs\TEST_REPORT.json" "Yellow" } else { Say "Kiem thu: DAT" "Green" }
} else { $testCode = 20 }

# 6) Tạo lối tắt khởi động (ASCII, có ngoặc kép đường dẫn)
$bat = "@echo off`r`ncd /d `"%~dp0`"`r`nstart `"`" `".venv\Scripts\pythonw.exe`" -m app.ui`r`n"
[System.IO.File]::WriteAllText((Join-Path $Root "START_STUDIO.bat"), $bat, [System.Text.Encoding]::ASCII)

Say "Xong. Gui 3 tep trong thu muc docs (DOCTOR_WINDOWS.json, TEST_REPORT.json, TEST_RUN.txt) cho Claude Duet." "Cyan"
$final = [Math]::Max($doctorCode, $testCode)
Read-Host "Nhan Enter de dong"
exit $final
