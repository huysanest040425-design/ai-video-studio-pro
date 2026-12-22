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
$sigAge = $s1.AntivirusSignatureAge
W ("Tuoi chu ky (ngay): {0} (yeu cau <= 3)" -f $sigAge)
# V14 (V13-03): ngoại lệ được coi là ẢNH HƯỞNG nếu che thư mục quét (kể cả cả ổ C:, thư mục cha, ký tự đại diện),
# trùng đuôi của bất kỳ tệp nào trong thư mục quét (ví dụ .zip, .ps1, .mp4), hoặc là tiến trình liên quan.
$p = Get-MpPreference
$exPath = @($p.ExclusionPath | Where-Object { $_ }); $exExt = @($p.ExclusionExtension | Where-Object { $_ }); $exProc = @($p.ExclusionProcess | Where-Object { $_ })
$unreadable = @($exPath + $exExt + $exProc | Where-Object { "$_" -like "*Must be an administrator*" }).Count -gt 0
$files = @(Get-ChildItem -LiteralPath $dir -Recurse -File -Force)
$dirFull = [IO.Path]::GetFullPath($dir).TrimEnd("\") + "\"
$exts = @($files | ForEach-Object { $_.Extension.TrimStart(".").ToLower() } | Where-Object { $_ } | Sort-Object -Unique)
$rel = New-Object System.Collections.Generic.List[string]
foreach ($e in $exPath) {
  $x = [Environment]::ExpandEnvironmentVariables("$e").Trim()
  if ($x -match '[\*\?]') { if ($dirFull -like ($x.TrimEnd("\") + "*") -or ($files | Where-Object { $_.FullName -like $x } | Select-Object -First 1)) { $rel.Add("duong dan (ky tu dai dien): $e") }; continue }
  try { $xf = [IO.Path]::GetFullPath($x).TrimEnd("\") + "\" } catch { $rel.Add("duong dan khong doc duoc: $e"); continue }
  if ($dirFull.StartsWith($xf, [StringComparison]::OrdinalIgnoreCase) -or $xf.StartsWith($dirFull, [StringComparison]::OrdinalIgnoreCase)) { $rel.Add("duong dan: $e") }
}
foreach ($e in $exExt) { $x = "$e".Trim().TrimStart("*").TrimStart(".").ToLower(); if ($x -in $exts -or $x -eq "*") { $rel.Add("duoi tep: $e") } }
foreach ($e in $exProc) { if ("$e" -match '(?i)powershell|pwsh|python|ffmpeg|cmd\.exe|explorer|\*') { $rel.Add("tien trinh: $e") } }
W ("Ngoai le Defender: duong dan {0}, duoi tep {1}, tien trinh {2}; anh huong toi pham vi quet: {3}{4}" -f $exPath.Count, $exExt.Count, $exProc.Count, $rel.Count, $(if ($unreadable) { " (KHONG DOC DUOC danh sach ngoai le)" } else { "" }))
foreach ($e in $rel) { W "  ngoai le anh huong: $e" }
W ("Duoi tep trong thu muc quet: {0}" -f ($exts -join ", "))
W ("DisableRealtimeMonitoring={0}" -f $p.DisableRealtimeMonitoring)
W ("So tep trong thu muc: {0}" -f $files.Count)
$t0 = Get-Date
Start-MpScan -ScanType CustomScan -ScanPath $dir
$t1 = Get-Date
$s2 = St "sau khi quet"
# V14 (V13-03): xác nhận lần quét HOÀN TẤT bằng nhật ký sự kiện Defender: 1001 = quét xong; 1002 = bị hủy; 1005 = lỗi
$ev = @(); $evErr = ""
try { $ev = @(Get-WinEvent -FilterHashtable @{ LogName = "Microsoft-Windows-Windows Defender/Operational"; Id = 1000, 1001, 1002, 1005; StartTime = $t0.AddSeconds(-5) } -ErrorAction Stop | Where-Object { $_.TimeCreated -le $t1.AddSeconds(30) }) } catch { $evErr = $_.Exception.Message }
$e1001 = @($ev | Where-Object { $_.Id -eq 1001 }); $eBad = @($ev | Where-Object { $_.Id -in 1002, 1005 })
W ("Su kien Defender tu luc quet: 1000 bat dau={0}, 1001 hoan tat={1}, 1002 huy={2}, 1005 loi={3}{4}" -f @($ev | Where-Object { $_.Id -eq 1000 }).Count, $e1001.Count, @($ev | Where-Object { $_.Id -eq 1002 }).Count, @($ev | Where-Object { $_.Id -eq 1005 }).Count, $(if ($evErr) { " (khong doc duoc nhat ky: $evErr)" } else { "" }))
foreach ($x in $e1001) { W ("  1001 luc {0}: {1}" -f $x.TimeCreated.ToString("o"), (($x.Message -split "`r?`n" | Where-Object { $_ -match "Scan (ID|Type|Parameters)|Quét" } | Select-Object -First 3) -join " | ")) }
$hits = @(Get-MpThreatDetection | Where-Object { $_.InitialDetectionTime -ge $t0.AddMinutes(-1) })
W ("Phat hien moi tu luc quet: {0}" -f $hits.Count)
foreach ($h in $hits) { W ("  phat hien: {0} | {1}" -f $h.ThreatID, ($h.Resources -join "; ")) }
W "Danh sach tep va SHA256:"
foreach ($f in $files) { W ("  {0}  {1}" -f (Get-FileHash -LiteralPath $f.FullName -Algorithm SHA256).Hash.ToLower(), $f.FullName.Substring($dir.Length + 1)) }
$ok = $s1.RealTimeProtectionEnabled -and $s2.RealTimeProtectionEnabled -and $s1.AntivirusEnabled -and $s1.AMServiceEnabled -and ($sigAge -le 3) -and (-not $unreadable) -and $rel.Count -eq 0 -and $e1001.Count -ge 1 -and $eBad.Count -eq 0 -and $hits.Count -eq 0
W ("KET LUAN: {0}" -f $(if ($ok) { "DAT (thoi gian thuc bat truoc va sau, chu ky <= 3 ngay, khong ngoai le anh huong, quet hoan tat (su kien 1001), 0 phat hien)" } else { "CHUA DAT - xem cac dong tren" }))
$L | Out-File -LiteralPath $outFile -Encoding utf8
W "Da ghi: $outFile"
if (-not ($ThuCI -or $TuDong)) { Read-Host "Nhan Enter de dong cua so" }
if ($ok) { exit 0 } else { exit 2 }
