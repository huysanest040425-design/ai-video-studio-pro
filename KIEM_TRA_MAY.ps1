#Requires -Version 5.1
<#
  KIỂM TRA MÁY + CÀI ĐẶT AI VIDEO STUDIO PRO (Windows 10/11, Windows PowerShell 5.1, không cần quyền Admin)
  Cách chạy: chuột phải tệp này > "Run with PowerShell"
  Hoặc tự động: powershell -NoProfile -ExecutionPolicy Bypass -File .\KIEM_TRA_MAY.ps1 -NoPause
  (-ExecutionPolicy Bypass chỉ áp dụng cho lần chạy này, không đổi chính sách hệ thống.)
  - Mỗi lần chạy: vô hiệu lối tắt và báo cáo cũ trước, cài môi trường MỚI (.venv-moi), chỉ thay .venv khi mọi thứ đạt.
  - Thư viện khóa phiên bản + SHA256 (requirements*.lock), kiểm bằng pip check.
  - Báo cáo mang mã lần chạy; script đối chiếu mã này trước khi kết luận.
  - Kết quả: docs\SETUP_LOG.txt, docs\DOCTOR_WINDOWS.json, docs\TEST_RUN.txt, docs\TEST_REPORT.json
#>
param([switch]$NoPause)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location -LiteralPath $Root
$Docs = Join-Path $Root "docs"
New-Item -ItemType Directory -Force -Path $Docs | Out-Null
$RunId = [guid]::NewGuid().ToString()
$Stamp = Get-Date -Format yyyyMMdd-HHmmss
$env:AIVSP_RUN_ID = $RunId
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$Log = Join-Path $Docs "SETUP_LOG.txt"

# 0) Vô hiệu kết quả lần trước: lối tắt và báo cáo cũ chuyển vào docs\cu-<thời điểm>
$Old = Join-Path $Docs "cu-$Stamp"
foreach ($f in @((Join-Path $Root "START_STUDIO.bat"), $Log, (Join-Path $Docs "DOCTOR_WINDOWS.json"), (Join-Path $Docs "TEST_REPORT.json"), (Join-Path $Docs "TEST_RUN.txt"))) {
  if (Test-Path -LiteralPath $f) {
    New-Item -ItemType Directory -Force -Path $Old | Out-Null
    Move-Item -LiteralPath $f -Destination $Old -Force
  }
}
"[$(Get-Date -Format s)] Bat dau. Ma lan chay $RunId. PowerShell $($PSVersionTable.PSVersion)" | Out-File -LiteralPath $Log -Encoding utf8

function Say([string]$m, [string]$c = "Gray") { Write-Host $m -ForegroundColor $c; $m | Out-File -LiteralPath $Log -Append -Encoding utf8 }
function Done([int]$code) {
  Say "KET THUC, ma thoat $code"
  if (-not $NoPause) { Read-Host "Nhan Enter de dong" | Out-Null }
  exit $code
}
function Invoke-Native([string]$exe, [string[]]$argv, [string]$logTo) {
  $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
  try {
    if ($logTo) { & $exe @argv 2>&1 | ForEach-Object { "$_" } | Out-File -LiteralPath $logTo -Append -Encoding utf8 }
    else { & $exe @argv 2>&1 | Out-Null }
    return $LASTEXITCODE
  } finally { $ErrorActionPreference = $old }
}
function Get-PyId([string]$exe, [string[]]$pre) {
  $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
  try {
    $probe = "import sys,struct;print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P')*8))"
    $out = & $exe @pre -c $probe 2>$null
    if ($LASTEXITCODE -eq 0) { return "$out".Trim() } else { return "" }
  } catch { return "" } finally { $ErrorActionPreference = $old }
}
function Test-RunId([string]$jsonPath) {
  if (-not (Test-Path -LiteralPath $jsonPath)) { return $false }
  $j = Get-Content -LiteralPath $jsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
  return ($j.run_id -eq $RunId)
}

try {
  # 1) Python 64-bit 3.11-3.13 (chạy thử, không tin alias Microsoft Store)
  $py = $null; $pyPre = @()
  foreach ($c in @(@("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("python"))) {
    $exe = $c[0]; $a = @(); if ($c.Count -gt 1) { $a = @($c[1..($c.Count - 1)]) }
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
    $id = Get-PyId $exe $a
    if ($id -match '^3\.(11|12|13) 64$') { $py = $exe; $pyPre = $a; Say "Python: $id ($exe $a)" "Green"; break }
  }
  if (-not $py) { Say "Chua co Python 64-bit 3.11/3.12/3.13. Cai tu python.org (Windows installer 64-bit) roi chay lai." "Red"; Done 10 }

  # 2) Môi trường MỚI cho lần chạy này
  $NewDir = Join-Path $Root ".venv-moi"
  if (Test-Path -LiteralPath $NewDir) { Rename-Item -LiteralPath $NewDir -NewName ".venv-moi-hong-$Stamp" }
  $code = Invoke-Native $py (@($pyPre) + @("-m", "venv", $NewDir)) $Log
  $VPy = Join-Path $NewDir "Scripts\python.exe"
  if ($code -ne 0 -or -not (Test-Path -LiteralPath $VPy)) { Say "Tao moi truong that bai (ma $code)" "Red"; Done 11 }

  # 3) Thư viện khóa hash (cần Internet)
  foreach ($lock in @("requirements.lock", "requirements-test.lock")) {
    $code = Invoke-Native $VPy @("-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--no-cache-dir", "--only-binary=:all:", "--require-hashes", "--no-deps", "-r", (Join-Path $Root $lock)) $Log
    if ($code -ne 0) { Say "Cai thu vien tu $lock that bai (ma $code). Xem docs\SETUP_LOG.txt" "Red"; Done 12 }
  }
  $code = Invoke-Native $VPy @("-m", "pip", "check", "--disable-pip-version-check") $Log
  if ($code -ne 0) { Say "pip check bao loi (ma $code)" "Red"; Done 13 }
  Say "Da cai thu vien vao moi truong moi (khoa hash, pip check dat)." "Green"

  # 4) Kiểm tra máy
  $doc = Join-Path $Docs "DOCTOR_WINDOWS.json"
  $doctorCode = Invoke-Native $VPy @("-m", "app", "doctor", "--out", $doc) $null
  if ($doctorCode -ne 0 -or -not (Test-RunId $doc)) { Say "Kiem tra may CHUA DAT (ma $doctorCode). Xem muc problems trong docs\DOCTOR_WINDOWS.json" "Yellow"; Done 20 }
  Say "Kiem tra may: DAT" "Green"

  # 5) Toàn bộ kiểm thử bắt buộc
  $testCode = Invoke-Native $VPy @("-m", "app", "selftest", "--out", $Docs) $null
  if ($testCode -ne 0 -or -not (Test-RunId (Join-Path $Docs "TEST_REPORT.json"))) { Say "Kiem thu CHUA DAT (ma $testCode). Xem docs\TEST_REPORT.json" "Yellow"; Done 21 }
  Say "Kiem thu: DAT" "Green"

  # 6) Mọi thứ đạt: thay .venv cũ bằng môi trường mới, rồi mới tạo lối tắt
  $VDir = Join-Path $Root ".venv"
  if (Test-Path -LiteralPath $VDir) { Rename-Item -LiteralPath $VDir -NewName ".venv-cu-$Stamp" }
  Rename-Item -LiteralPath $NewDir -NewName ".venv"
  $bat = "@echo off`r`ncd /d `"%~dp0`"`r`nstart `"`" `".venv\Scripts\pythonw.exe`" -m app.ui`r`n"
  [System.IO.File]::WriteAllText((Join-Path $Root "START_STUDIO.bat"), $bat, [System.Text.Encoding]::ASCII)
  Say "Xong (ma lan chay $RunId). Da tao START_STUDIO.bat. Gui 4 tep trong docs (SETUP_LOG.txt, DOCTOR_WINDOWS.json, TEST_REPORT.json, TEST_RUN.txt) cho Claude Duet." "Cyan"
  Done 0
} catch {
  Say "LOI PowerShell: $($_.Exception.Message)" "Red"
  Done 30
}
