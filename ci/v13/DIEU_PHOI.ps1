#Requires -Version 5.1
# AI VIDEO STUDIO PRO 0.1.9 - BO THU V13 (phieu T-20261219-003, G1.1 Windows)
# Anh Huy chi can bam BAT_DAU.cmd mot lan. Kich ban nay tu lam het:
#   1. Kiem SHA256 cac tep cua bo thu (sai la dung ngay, khong chay gi).
#   2. Tao thu muc moi C:\AIVSP_V13_<ngay-gio> (VAO + KET_QUA), khong dung toi ket qua cu.
#   3. Quet Defender may chinh thu muc VAO TRUOC khi mo Sandbox (ghi BANG_CHUNG_DEFENDER_TRUOC).
#   4. Mo Windows Sandbox, cho bo thu ben trong chay xong, roi tu dong dong Sandbox.
#   5. Quet Defender may chinh thu muc KET_QUA SAU khi dong Sandbox (ghi BANG_CHUNG_DEFENDER_SAU).
#   6. Gom ho so thanh mot tep HO_SO_V13_<...>.zip va mo thu muc Drive de anh keo tep len.
# Khong tat, khong doi cai dat Defender, khong them ngoai le, khong chay tep nao trong KET_QUA tren may chinh.
param([switch]$ThuCI, [string]$GocCha = "C:\")
$ErrorActionPreference = "Stop"
$Kit = $PSScriptRoot
$DriveUrl = "https://drive.google.com/drive/folders/1N2RWHJ1MuAw3bjmC2yKTaPRTpa2lUk4n"
$Hash = @{
  "CHAY_TRONG_SANDBOX.ps1" = "515025d39224768e9559a18a721ef121a8962b7256a30d5c0a5eed18925cd201"
  "KIEM_DEFENDER_MAY_CHINH.ps1" = "402687980eeaeff4f0a5930472080dc71e35d5e73a31c9a4b59c76d1ac694a26"
  "AI_VIDEO_STUDIO_PRO_v0.1.9.zip" = "02335cbcf101923958d5e72cfa3c820441e8f027afb8a10956e3bc23f25f3348"
  "FILES_SHA256_v0.1.9.txt" = "1321fcc7e2e10ef22ef03a46890837e7940cfb1e3a4889b15b161d809a30fdf7"
}
$VaoFiles = @("CHAY_TRONG_SANDBOX.ps1", "AI_VIDEO_STUDIO_PRO_v0.1.9.zip", "FILES_SHA256_v0.1.9.txt")

function Dung([string]$why) {
  Write-Host ""; Write-Host "DUNG: $why" -ForegroundColor Red
  Write-Host "Anh chup man hinh cua so nay gui Claude. Khong can lam gi them." -ForegroundColor Red
  if ($script:NK) { "[{0}] DUNG: {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $why | Out-File -LiteralPath $script:NK -Append -Encoding utf8 }
  if (-not $ThuCI) { Read-Host "Nhan Enter de dong" | Out-Null }; exit 1
}
function B([string]$m, [string]$c = "White") {
  $l = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m; Write-Host $l -ForegroundColor $c
  if ($script:NK) { $l | Out-File -LiteralPath $script:NK -Append -Encoding utf8 }
}

# ---- quyen quan tri (de doc ngoai le Defender) ----
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin -and -not $ThuCI) {
  Write-Host "Windows se hoi quyen quan tri (chi de doc cai dat Defender). Anh bam Yes."
  Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
  exit
}
$Host.UI.RawUI.WindowTitle = "AI VIDEO STUDIO PRO - BO THU V13 (dung dong cua so nay)"
Write-Host "AI VIDEO STUDIO PRO 0.1.9 - BO THU V13. Khoang 30-40 phut. Anh de may chay, khong can bam gi." -ForegroundColor Cyan

# ---- 1. kiem SHA256 bo thu ----
foreach ($n in $Hash.Keys) {
  $p = Join-Path $Kit $n
  if (-not (Test-Path -LiteralPath $p)) { Dung "thieu tep $n trong thu muc bo thu ($Kit). Anh giai nen ca tep ZIP roi bam lai BAT_DAU.cmd." }
  $h = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $Hash[$n]) { Dung "tep $n khong dung ban V13 (SHA256 $h). Anh tai lai tep ZIP bo thu." }
}
if (-not $ThuCI) {
  if (-not (Test-Path "$env:windir\System32\WindowsSandbox.exe")) { Dung "may chua bat Windows Sandbox." }
  $dangMo = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" })
  if ($dangMo.Count) {
    Write-Host "Dang co mot Windows Sandbox mo. Anh dong no (bam X, chon OK) roi bam Enter o day." -ForegroundColor Yellow
    Read-Host | Out-Null
    if (@(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" }).Count) { Dung "Windows Sandbox van dang mo." }
  }
}

# ---- 2. thu muc moi ----
$Stamp = Get-Date -Format yyyyMMdd-HHmmss
$Goc = Join-Path $GocCha "AIVSP_V13_$Stamp"
$Vao = Join-Path $Goc "VAO"; $KQ = Join-Path $Goc "KET_QUA"
New-Item -ItemType Directory -Force -Path $Vao, $KQ | Out-Null
$script:NK = Join-Path $Goc "NHAT_KY_BAT_DAU.txt"
B "Bat dau bo thu V13. Thu muc: $Goc"
B ("SHA256 bo thu khop ({0} tep):" -f $Hash.Count)
foreach ($n in ($Hash.Keys | Sort-Object)) { B ("  {0}  {1}" -f $Hash[$n], $n) }
foreach ($n in $VaoFiles) { Copy-Item -LiteralPath (Join-Path $Kit $n) -Destination $Vao -Force }
Get-ChildItem -LiteralPath $Vao -File | ForEach-Object { try { Unblock-File -LiteralPath $_.FullName } catch { } }
foreach ($n in $VaoFiles) { if ((Get-FileHash -LiteralPath (Join-Path $Vao $n) -Algorithm SHA256).Hash.ToLower() -ne $Hash[$n]) { Dung "chep $n vao VAO bi sai SHA256." } }
B "Da chep 3 tep vao VAO va kiem lai SHA256: khop."
$wsb = Join-Path $Goc "THU_SANDBOX_V13.wsb"
@"
<Configuration>
  <Networking>Default</Networking>
  <MemoryInMB>6144</MemoryInMB>
  <ClipboardRedirection>Disable</ClipboardRedirection>
  <PrinterRedirection>Disable</PrinterRedirection>
  <MappedFolders>
    <MappedFolder><HostFolder>$Vao</HostFolder><SandboxFolder>C:\VAO</SandboxFolder><ReadOnly>true</ReadOnly></MappedFolder>
    <MappedFolder><HostFolder>$KQ</HostFolder><SandboxFolder>C:\KET_QUA</SandboxFolder><ReadOnly>false</ReadOnly></MappedFolder>
  </MappedFolders>
  <LogonCommand>
    <Command>cmd.exe /c start "AI VIDEO STUDIO PRO - thu nghiem" powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\VAO\CHAY_TRONG_SANDBOX.ps1</Command>
  </LogonCommand>
</Configuration>
"@ | Out-File -LiteralPath $wsb -Encoding ascii

# ---- 3. Defender TRUOC ----
$kiem = Join-Path $Kit "KIEM_DEFENDER_MAY_CHINH.ps1"
function Kiem([string]$buoc) {
  $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $kiem, "-Buoc", $buoc, "-Goc", $Goc, "-TuDong"); if ($ThuCI) { $a += "-ThuCI" }
  & powershell.exe @a | Out-Host
  $f = Get-ChildItem -LiteralPath $Goc -Filter ("BANG_CHUNG_DEFENDER_{0}_*.txt" -f $buoc.ToUpper()) | Sort-Object LastWriteTime | Select-Object -Last 1
  if (-not $f) { Dung "khong tao duoc tep BANG_CHUNG_DEFENDER_$($buoc.ToUpper())." }
  $t = Get-Content -LiteralPath $f.FullName -Encoding UTF8
  $kl = ($t | Where-Object { $_ -like "KET LUAN:*" } | Select-Object -Last 1)
  $ph = ($t | Where-Object { $_ -like "Phat hien moi tu luc quet:*" } | Select-Object -Last 1)
  B "Defender $buoc : $kl | $ph"
  if ($ph -ne "Phat hien moi tu luc quet: 0") { Dung "Defender phat hien moi de doa hoac khong quet duoc ($buoc). Khong chay tiep." }
  return $kl
}
B "Buoc 3/6: quet Defender may chinh thu muc VAO (truoc khi mo Sandbox)..." "Cyan"
$klTruoc = Kiem "Truoc"

# ---- 4. Sandbox ----
B "Buoc 4/6: mo Windows Sandbox va cho bo thu ben trong chay xong (khoang 30 phut)..." "Cyan"
$t0 = Get-Date
if ($ThuCI) {
  $ciArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Vao 'CHAY_TRONG_SANDBOX.ps1')`" -ThuCI -ThuKhongDefender -InDir `"$Vao`" -OutDir `"$KQ`""
  $proc = Start-Process powershell.exe -ArgumentList $ciArgs -PassThru -WindowStyle Hidden
} else {
  Start-Process -FilePath $wsb | Out-Null
}
$json = $null; $last = ""; $seenSandbox = $false; $exitedAt = $null
while ($true) {
  Start-Sleep -Seconds 15
  $run = Get-ChildItem -LiteralPath $KQ -Directory -Filter "sandbox-*" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
  if ($run) {
    $nk = Join-Path $run.FullName "NHAT_KY_SANDBOX.txt"
    if (Test-Path -LiteralPath $nk) { $l = Get-Content -LiteralPath $nk -Encoding UTF8 -Tail 1 -ErrorAction SilentlyContinue; if ($l -and $l -ne $last) { Write-Host "  sandbox: $l" -ForegroundColor DarkGray; $last = $l } }
    $jp = Join-Path $run.FullName "KET_QUA_SANDBOX.json"
    if (Test-Path -LiteralPath $jp) { try { $j = Get-Content -LiteralPath $jp -Raw -Encoding UTF8 | ConvertFrom-Json; if (($j.PSObject.Properties.Name -contains "ket_thuc") -and ($j.ket_thuc -ne $false)) { $json = $j; break } } catch { } }
  }
  if ($ThuCI) { if ($proc.HasExited) { if (-not $exitedAt) { $exitedAt = Get-Date } elseif (((Get-Date) - $exitedAt).TotalSeconds -gt 60) { Dung "bo thu ket thuc ma khong ghi ket_thuc." } } }
  else {
    $sb = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" })
    if ($sb.Count) { $seenSandbox = $true } elseif ($seenSandbox -and ((Get-Date) - $t0).TotalMinutes -gt 3) { Dung "Windows Sandbox da bi dong truoc khi bo thu chay xong." }
  }
  if (((Get-Date) - $t0).TotalMinutes -gt 120) { Dung "qua 120 phut ma bo thu trong Sandbox chua xong." }
}
Start-Sleep -Seconds 20   # de bo thu ghi xong lan luu cuoi
$json = Get-Content -LiteralPath (Join-Path $run.FullName "KET_QUA_SANDBOX.json") -Raw -Encoding UTF8 | ConvertFrom-Json
B ("Bo thu trong Sandbox xong: {0}, ket_thuc={1}" -f $json.run, $json.ket_thuc)
if (-not $ThuCI) {
  B "Dong Windows Sandbox..."
  Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" } | Stop-Process -Force -ErrorAction SilentlyContinue
  for ($i = 0; $i -lt 30 -and @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" }).Count; $i++) { Start-Sleep 2 }
  while (@(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" }).Count) {
    Write-Host "Khong tu dong dong duoc Windows Sandbox. Anh bam X o cua so Sandbox, chon OK, roi bam Enter o day." -ForegroundColor Yellow
    Read-Host | Out-Null
  }
  B "Da dong Windows Sandbox."
} else { if (-not $proc.HasExited) { $proc.WaitForExit(60000) | Out-Null } }

# ---- 5. Defender SAU ----
B "Buoc 5/6: quet Defender may chinh thu muc KET_QUA (sau khi dong Sandbox)..." "Cyan"
$klSau = Kiem "Sau"

# ---- 6. Tong hop ho so ----
B "Buoc 6/6: gom ho so nghiem thu..." "Cyan"
$checks = @($json.checks.PSObject.Properties)
$dat = @($checks | Where-Object { $_.Value.ok -eq $true }).Count
$kad = @($checks | Where-Object { $null -eq $_.Value.ok }).Count
$chua = @($checks | Where-Object { $_.Value.ok -eq $false }).Count
$goi = @(Get-ChildItem -LiteralPath (Join-Path $run.FullName "video") -Directory -ErrorAction SilentlyContinue)
$tepVideo = @(Get-ChildItem -LiteralPath (Join-Path $run.FullName "video") -Recurse -File -ErrorAction SilentlyContinue)
$ok = ($json.ket_thuc -eq $true) -and ($chua -eq 0) -and ($klTruoc -like "KET LUAN: DAT*") -and ($klSau -like "KET LUAN: DAT*") -and ($goi.Count -eq 4) -and ($tepVideo.Count -eq 24)
$T = New-Object System.Collections.Generic.List[string]
$T.Add("TONG HOP BO THU V13 - AI VIDEO STUDIO PRO 0.1.9 - phieu T-20261219-003 (G1.1 Windows)")
$T.Add("May: $env:COMPUTERNAME | $((Get-CimInstance Win32_OperatingSystem).Caption) build $([Environment]::OSVersion.Version.Build)")
$T.Add("Thu muc: $Goc")
$T.Add("Lan chay trong Sandbox: $($json.run) | bat dau $($json.started) | ket thuc $($json.finished) | ket_thuc=$($json.ket_thuc)")
$T.Add("kit_sha256 (CHAY_TRONG_SANDBOX.ps1 trong Sandbox): $($json.kit_sha256)")
$T.Add("Cac muc kiem: $($checks.Count) | DAT $dat | KHONG AP DUNG $kad | CHUA DAT $chua")
foreach ($c in $checks) { $T.Add(("  {0,-14} {1}: {2}" -f $(if ($c.Value.ok -eq $true) { "DAT" } elseif ($null -eq $c.Value.ok) { "KHONG AP DUNG" } else { "CHUA DAT" }), $c.Name, $c.Value.detail)) }
$T.Add("Goi video: $($goi.Count) thu muc, $($tepVideo.Count) tep (yeu cau 4 goi x 6 tep = 24)")
$T.Add("Defender TRUOC (VAO): $klTruoc")
$T.Add("Defender SAU (KET_QUA): $klSau")
$T.Add(("KET LUAN BO THU V13: {0}" -f $(if ($ok) { "DAT - du ho so de ChatGPT nghiem thu G1.1" } else { "CHUA DAT - xem cac dong tren" })))
$tong = Join-Path $Goc "TONG_HOP_V13.txt"
$T | Out-File -LiteralPath $tong -Encoding utf8
$ma = Join-Path $Goc "SHA256_HO_SO.txt"
Get-ChildItem -LiteralPath $Goc -Recurse -File | Where-Object { $_.FullName -ne $ma -and $_.FullName -ne $script:NK -and $_.Extension -ne ".zip" } | ForEach-Object { "{0}  {1}" -f (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.FullName.Substring($Goc.Length + 1) } | Out-File -LiteralPath $ma -Encoding utf8
B ("KET LUAN BO THU V13: {0}" -f $(if ($ok) { "DAT" } else { "CHUA DAT" })) $(if ($ok) { "Green" } else { "Yellow" })
$zip = Join-Path $Goc ("HO_SO_V13_{0}.zip" -f $Stamp)
$items = @($KQ, $tong, $ma, $script:NK, $wsb) + @(Get-ChildItem -LiteralPath $Goc -Filter "BANG_CHUNG_DEFENDER_*.txt" | ForEach-Object { $_.FullName })
Compress-Archive -LiteralPath $items -DestinationPath $zip -Force
B ("Da tao ho so: {0} ({1:N0} KB)" -f $zip, ((Get-Item -LiteralPath $zip).Length / 1KB))
if (-not $ThuCI) {
  Start-Process explorer.exe -ArgumentList "/select,`"$zip`""
  Start-Process $DriveUrl
  Write-Host ""
  Write-Host "XONG. Con mot viec: keo tep HO_SO_V13_$Stamp.zip (cua so thu muc vua mo) vao trang Google Drive vua mo." -ForegroundColor Green
  Read-Host "Nhan Enter de dong cua so nay" | Out-Null
}
if ($ok) { exit 0 } else { exit 2 }
