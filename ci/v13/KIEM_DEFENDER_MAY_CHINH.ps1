# AI VIDEO STUDIO PRO 0.1.9 - Ghi bang chung Defender tren MAY CHINH (truoc va sau khi chay Windows Sandbox)
# Chi doc trang thai Defender va quet thu muc. KHONG tat, KHONG doi cai dat, KHONG them ngoai le, KHONG chay tep nao.
# Cach dung:  TRUOC khi mo Sandbox: chay voi -Buoc Truoc  (quet C:\AIVSP_SANDBOX\VAO)
#             SAU khi Sandbox chay xong: chay voi -Buoc Sau (quet C:\AIVSP_SANDBOX\KET_QUA)
param([string]$Buoc = "", [string]$Goc = "C:\AIVSP_SANDBOX", [switch]$ThuCI, [switch]$TuDong)
# -TuDong: duoc goi tu BAT_DAU (DIEU_PHOI.ps1), khong hoi, khong cho Enter.
$ErrorActionPreference = "Stop"
if ($Buoc -and $Buoc -notin @("Truoc", "Sau")) { Write-Host "Buoc phai la Truoc hoac Sau"; exit 1 }
if (-not $Buoc) {
  Write-Host "AI VIDEO STUDIO PRO - ghi bang chung Defender tren may chinh"
  Write-Host "  1 = TRUOC khi mo Sandbox (quet thu muc VAO)"
  Write-Host "  2 = SAU khi Sandbox chay xong (quet thu muc KET_QUA)"
  $c = Read-Host "Anh go 1 hoac 2 roi bam Enter"
  $Buoc = if ($c -eq "2") { "Sau" } elseif ($c -eq "1") { "Truoc" } else { "" }
  if (-not $Buoc) { Write-Host "Chua chon 1 hoac 2, khong lam gi."; Read-Host "Nhan Enter de dong"; exit 1 }
}
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
  # Can quyen quan tri chi de DOC danh sach ngoai le cua Defender; Windows se hoi anh dong y
  Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Buoc $Buoc -Goc `"$Goc`""
  exit
}
$dir = if ($Buoc -eq "Truoc") { Join-Path $Goc "VAO" } else { Join-Path $Goc "KET_QUA" }
$outFile = Join-Path $Goc ("BANG_CHUNG_DEFENDER_{0}_{1}.txt" -f $Buoc.ToUpper(), (Get-Date -Format yyyyMMdd-HHmmss))
$L = New-Object System.Collections.Generic.List[string]
function W([string]$s) { $L.Add($s); Write-Host $s }
W "BANG CHUNG DEFENDER MAY CHINH - buoc: $Buoc"
W ("Thoi diem: {0}" -f (Get-Date).ToString("o"))
W ("May: {0} | Windows: {1} build {2}" -f $env:COMPUTERNAME, (Get-CimInstance Win32_OperatingSystem).Caption, [Environment]::OSVersion.Version.Build)
W "Thu muc quet: $dir"
if (-not (Test-Path -LiteralPath $dir)) { W "LOI: khong thay thu muc $dir"; $L | Out-File -LiteralPath $outFile -Encoding utf8; if (-not ($ThuCI -or $TuDong)) { Read-Host "Nhan Enter de dong" }; exit 1 }
function St([string]$label) {
  $s = Get-MpComputerStatus
  W ("[{0}] AMServiceEnabled={1} AntivirusEnabled={2} RealTimeProtectionEnabled={3} OnAccessProtectionEnabled={4} IoavProtectionEnabled={5}" -f $label, $s.AMServiceEnabled, $s.AntivirusEnabled, $s.RealTimeProtectionEnabled, $s.OnAccessProtectionEnabled, $s.IoavProtectionEnabled)
  W ("[{0}] Engine={1} ChuKy={2} CapNhatChuKy={3}" -f $label, $s.AMEngineVersion, $s.AntivirusSignatureVersion, $s.AntivirusSignatureLastUpdated)
  return $s
}
$s1 = St "truoc khi quet"
$p = Get-MpPreference
$ex = @($p.ExclusionPath) + @($p.ExclusionProcess) + @($p.ExclusionExtension) | Where-Object { $_ }
$rel = @($ex | Where-Object { $_ -like "*AIVSP*" -or $_ -like "*VAO*" -or $_ -like "*KET_QUA*" -or $_ -like "*.ps1" -or $_ -like "*.py*" -or $_ -like "*ffmpeg*" })
W ("Ngoai le Defender: tong {0}, lien quan AIVSP/VAO/KET_QUA/ps1/py/ffmpeg: {1}" -f $ex.Count, $rel.Count)
foreach ($e in $rel) { W "  ngoai le lien quan: $e" }
W ("DisableRealtimeMonitoring={0}" -f $p.DisableRealtimeMonitoring)
$files = @(Get-ChildItem -LiteralPath $dir -Recurse -File -Force)
W ("So tep trong thu muc: {0}" -f $files.Count)
$t0 = Get-Date
Start-MpScan -ScanType CustomScan -ScanPath $dir
$s2 = St "sau khi quet"
$hits = @(Get-MpThreatDetection | Where-Object { $_.InitialDetectionTime -ge $t0.AddMinutes(-1) })
W ("Phat hien moi tu luc quet: {0}" -f $hits.Count)
foreach ($h in $hits) { W ("  phat hien: {0} | {1}" -f $h.ThreatID, ($h.Resources -join "; ")) }
W "Danh sach tep va SHA256:"
foreach ($f in $files) { W ("  {0}  {1}" -f (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower(), $f.FullName.Substring($dir.Length + 1)) }
$ok = $s1.RealTimeProtectionEnabled -and $s2.RealTimeProtectionEnabled -and $s1.AntivirusEnabled -and $rel.Count -eq 0 -and $hits.Count -eq 0
W ("KET LUAN: {0}" -f $(if ($ok) { "DAT (thoi gian thuc bat truoc va sau, khong ngoai le lien quan, 0 phat hien)" } else { "CHUA DAT - xem cac dong tren" }))
$L | Out-File -LiteralPath $outFile -Encoding utf8
W "Da ghi: $outFile"
if (-not ($ThuCI -or $TuDong)) { Read-Host "Nhan Enter de dong cua so" }
if ($ok) { exit 0 } else { exit 2 }
