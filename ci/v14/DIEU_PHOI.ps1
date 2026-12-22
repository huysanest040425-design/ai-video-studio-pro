﻿#Requires -Version 5.1
# AI VIDEO STUDIO PRO 0.1.9 - BO THU V14 (phieu T-20261219-003, G1.1 Windows)
# Anh Huy chi can bam BAT_DAU.cmd mot lan. Kich ban nay tu lam het:
#   1. BAT_DAU.cmd kiem SHA256 cua tep nay; tep nay kiem SHA256 4 tep con lai va kiem noi dung BAT_DAU.cmd
#      (SHA256 cua BAT_DAU.cmd voi o ma bam de trong) - tat ca TRUOC khi xin quyen quan tri.
#   2. Tao thu muc moi C:\AIVSP_V14_<ngay-gio> (VAO + KET_QUA), khong dung toi ket qua cu.
#   3. Quet Defender may chinh thu muc VAO TRUOC khi mo Sandbox. KHONG DAT la DUNG, khong mo Sandbox.
#   4. Mo Windows Sandbox, cho bo thu ben trong chay xong, roi dong DUNG phien Sandbox cua lan thu nay.
#   5. Quet Defender may chinh thu muc KET_QUA SAU khi dong Sandbox.
#   6. Gom ho so (SHA256 khop dung tung tep trong ZIP), mo thu muc va trang Drive de anh keo mot tep len.
# Loi o bat ky buoc nao sau buoc 2: van dong Sandbox cua lan thu nay, van quet sau (neu da mo Sandbox), van gom ho so, ket luan CHUA DAT.
# Khong tat, khong doi cai dat Defender, khong them ngoai le, khong chay tep nao trong KET_QUA tren may chinh.
param([switch]$ThuCI, [string]$GocCha = "C:\", [switch]$ThuBoQuaCong, [string]$ChiTongHop = "")
# Chi dung khi thu tren GitHub (-ThuCI): -ThuBoQuaCong cho chay tiep du Defender may GitHub khong dat; -ChiTongHop <thu muc> chi chay buoc 6.
$ErrorActionPreference = "Stop"
$Kit = $PSScriptRoot
$DriveUrl = "https://drive.google.com/drive/folders/1N2RWHJ1MuAw3bjmC2yKTaPRTpa2lUk4n"
$Hash = @{
  "CHAY_TRONG_SANDBOX.ps1" = "020dbc1d3eff4cbfce1fea69647b44e35e3c54e256ec61fc915aa7af5c1e529b"
  "KIEM_DEFENDER_MAY_CHINH.ps1" = "5961536f76c25f0a2b36d6e4a083bc048303c77d9b42136db65ac3eb2556b703"
  "AI_VIDEO_STUDIO_PRO_v0.1.9.zip" = "02335cbcf101923958d5e72cfa3c820441e8f027afb8a10956e3bc23f25f3348"
  "FILES_SHA256_v0.1.9.txt" = "1321fcc7e2e10ef22ef03a46890837e7940cfb1e3a4889b15b161d809a30fdf7"
}
$BatNorm = "06c99a73a1dbf472cd286b9b51d3657a569ce9aa89541a6de123d18ebfda9c5b"   # SHA256 cua BAT_DAU.cmd sau khi thay ma bam DIEU_PHOI trong do bang 64 so 0
$VaoFiles = @("CHAY_TRONG_SANDBOX.ps1", "AI_VIDEO_STUDIO_PRO_v0.1.9.zip", "FILES_SHA256_v0.1.9.txt")
$KitSha = $Hash["CHAY_TRONG_SANDBOX.ps1"]
# Danh sach bai thu da thong nhat (21 muc). 16 muc phai DAT; 5 muc Defender BEN TRONG Sandbox chi duoc KHONG AP DUNG (NOT AVAILABLE) hoac DAT.
$PhaiDat = @("Windows client 10/11", "PowerShell 5.1", "SHA256 ZIP", "Doi chieu tung tep", "Chu ky trinh cai Python", "Cai Python 3.12.10",
  "SHA256 FFmpeg (gyan.dev)", "FFmpeg", "Tai khoan thuong", "Lan 1: cai sach (tai khoan thuong)", "Thieu FFmpeg: bao loi, vo hieu loi tat",
  "Lan 2: cai lai, bao cao cu duoc cat rieng", "Da ngat mang", "Khong mang: kiem thu bat buoc", "Khong mang: 4 video demo 9:16/16:9/4:5/1:1",
  "Giao dien mo bang START_STUDIO.bat (tai khoan thuong)")
$DefTrong = @{ "Defender trong Sandbox" = "Defender bat, thoi gian thuc"; "Quet ZIP" = "Quet ZIP"; "Quet thu muc giai nen" = "Quet thu muc giai nen"; "Quet FFmpeg" = "Quet FFmpeg"; "Defender cuoi" = "Defender cuoi: van bat, khong phat hien" }
$PkgFiles = @("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")

$script:NhatKyDieuPhoi = $null; $script:Goc = $null; $script:Loi = New-Object System.Collections.Generic.List[string]
function B([string]$m, [string]$c = "White") {
  $l = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m; Write-Host $l -ForegroundColor $c
  if ($script:NhatKyDieuPhoi) { $l | Out-File -LiteralPath $script:NhatKyDieuPhoi -Append -Encoding utf8 }
}
function Dung([string]$why) {
  if ($script:Goc) { throw "V14DUNG: $why" }
  Write-Host ""; Write-Host "DUNG: $why" -ForegroundColor Red
  Write-Host "Chua tao hay chay gi tren may. Anh chup man hinh cua so nay gui Claude." -ForegroundColor Red
  if (-not $ThuCI) { Read-Host "Nhan Enter de dong" | Out-Null }; exit 1
}
function SbProcs { @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "WindowsSandbox*" }) }

# ---- 1. kiem bo thu TRUOC khi xin quyen quan tri (va kiem lai sau khi co quyen) ----
$batP = Join-Path $Kit "BAT_DAU.cmd"
if (-not (Test-Path -LiteralPath $batP)) { Dung "thieu tep BAT_DAU.cmd trong thu muc bo thu ($Kit)." }
$batT = [IO.File]::ReadAllText($batP)
$batN = [regex]::Replace($batT, 'set "H=[0-9a-f]{64}"', ('set "H=' + ('0' * 64) + '"'))
$batH = ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($batN)))).Replace("-", "").ToLower()
if ($batH -ne $BatNorm) { Dung "tep BAT_DAU.cmd khong dung ban V14. Anh tai lai tep ZIP bo thu." }
foreach ($n in $Hash.Keys) {
  $p = Join-Path $Kit $n
  if (-not (Test-Path -LiteralPath $p)) { Dung "thieu tep $n trong thu muc bo thu ($Kit). Anh giai nen ca tep ZIP roi bam lai BAT_DAU.cmd." }
  $h = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower()
  if ($h -ne $Hash[$n]) { Dung "tep $n khong dung ban V14 (SHA256 $h). Anh tai lai tep ZIP bo thu." }
}
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin -and -not $ThuCI) {
  Write-Host "Windows se hoi quyen quan tri (chi de doc cai dat va quet Defender). Anh bam Yes."
  Start-Process powershell.exe -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
  exit
}
try { $Host.UI.RawUI.WindowTitle = "AI VIDEO STUDIO PRO - BO THU V14 (dung dong cua so nay)" } catch { }

function Kiem([string]$buoc) {
  $a = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $Kit "KIEM_DEFENDER_MAY_CHINH.ps1"), "-Buoc", $buoc, "-Goc", $script:Goc, "-TuDong"); if ($ThuCI) { $a += "-ThuCI" }
  & powershell.exe @a | Out-Host
  $code = $LASTEXITCODE
  $f = Get-ChildItem -LiteralPath $script:Goc -Filter ("BANG_CHUNG_DEFENDER_{0}_*.txt" -f $buoc.ToUpper()) -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
  if (-not $f) { return [pscustomobject]@{ ok = $false; kl = "KHONG CO TEP BANG_CHUNG_DEFENDER_$($buoc.ToUpper())"; code = $code } }
  $t = Get-Content -LiteralPath $f.FullName -Encoding UTF8
  $kl = "$($t | Where-Object { $_ -like 'KET LUAN:*' } | Select-Object -Last 1)"
  $ok = ($code -eq 0) -and ($kl -like "KET LUAN: DAT*")
  B ("Defender {0}: {1} (ma thoat {2})" -f $buoc, $kl, $code) $(if ($ok) { "Green" } else { "Yellow" })
  return [pscustomobject]@{ ok = $ok; kl = $kl; code = $code }
}

function TongHop([string]$goc) {
  # ---- 6. Tong hop: dieu kien DAT chat, SHA256 khop dung tung tep trong ZIP ----
  $kq = Join-Path $goc "KET_QUA"; $ly = New-Object System.Collections.Generic.List[string]
  foreach ($x in $script:Loi) { $ly.Add("loi khi chay: $x") }
  $runs = @(Get-ChildItem -LiteralPath $kq -Directory -Filter "sandbox-*" -ErrorAction SilentlyContinue)
  if ($runs.Count -ne 1) { $ly.Add("KET_QUA co $($runs.Count) thu muc lan chay (yeu cau dung 1)") }
  $run = $runs | Select-Object -First 1
  $json = $null
  if ($run) { foreach ($nf in "KET_QUA_SANDBOX.json", "BAO_CAO_SANDBOX.txt", "NHAT_KY_SANDBOX.txt", "anh\giao_dien_START_STUDIO.png") { if (-not (Test-Path -LiteralPath (Join-Path $run.FullName $nf))) { $ly.Add("thieu tep ket qua $nf") } }
    try { $json = Get-Content -LiteralPath (Join-Path $run.FullName "KET_QUA_SANDBOX.json") -Raw -Encoding UTF8 | ConvertFrom-Json } catch { } }
  if (-not $json) { $ly.Add("khong doc duoc KET_QUA_SANDBOX.json") }
  $T = New-Object System.Collections.Generic.List[string]
  $T.Add("TONG HOP BO THU V14 - AI VIDEO STUDIO PRO 0.1.9 - phieu T-20261219-003 (G1.1 Windows)")
  if ($ThuCI) { $T.Add("CHE DO THU TREN GITHUB (-ThuCI): KHONG PHAI KET LUAN NGHIEM THU WINDOWS THAT") }
  $T.Add("May: $env:COMPUTERNAME | $((Get-CimInstance Win32_OperatingSystem).Caption) build $([Environment]::OSVersion.Version.Build)")
  $T.Add("Thu muc: $goc")
  $T.Add("SHA256 bo thu (4 tep do DIEU_PHOI kiem; DIEU_PHOI do BAT_DAU kiem; BAT_DAU kiem theo noi dung):"); foreach ($n in ($Hash.Keys | Sort-Object)) { $T.Add("  $($Hash[$n])  $n") }
  if ($json) {
    $T.Add("Lan chay trong Sandbox: $($json.run) | bat dau $($json.started) | ket thuc $($json.finished) | ket_thuc=$($json.ket_thuc)")
    $T.Add("kit_sha256 trong ket qua: $($json.kit_sha256) (phai = $KitSha)")
    if (-not (($json.ket_thuc -is [bool]) -and $json.ket_thuc)) { $ly.Add("bo thu trong Sandbox chua ket thuc binh thuong (ket_thuc=$($json.ket_thuc))") }
    if ("$($json.kit_sha256)" -ne $KitSha) { $ly.Add("kit_sha256 khong dung ban V14") }
    $checks = @($json.checks.PSObject.Properties)
    $T.Add("Cac muc kiem: $($checks.Count)")
    foreach ($c in $checks) { $T.Add(("  {0,-14} {1}: {2}" -f $(if ($c.Value.ok -eq $true) { "DAT" } elseif ($null -eq $c.Value.ok) { "KHONG AP DUNG" } else { "CHUA DAT" }), $c.Name, $c.Value.detail)) }
    $map = @{}; foreach ($c in $checks) { $map[$c.Name] = $c.Value }
    foreach ($k in $PhaiDat) { if (-not $map.ContainsKey($k)) { $ly.Add("thieu bai thu: $k") } elseif ($map[$k].ok -ne $true) { $ly.Add("chua dat: $k") } }
    foreach ($k in $DefTrong.Keys) {
      $alt = $DefTrong[$k]
      if ($map.ContainsKey($k) -and $null -eq $map[$k].ok -and "$($map[$k].detail)" -like "*NOT AVAILABLE*") { continue }
      if ($map.ContainsKey($alt) -and $map[$alt].ok -eq $true) { continue }
      $ly.Add("muc Defender trong Sandbox khong hop le: $k")
    }
    $cho = @($PhaiDat) + @($DefTrong.Keys) + @($DefTrong.Values)
    foreach ($c in $checks) { if ($c.Name -notin $cho) { $ly.Add("muc la ngoai danh sach: $($c.Name)") } }
  }
  if ($run) {
    $goi = @(Get-ChildItem -LiteralPath (Join-Path $run.FullName "video") -Directory -ErrorAction SilentlyContinue)
    if ($goi.Count -ne 4) { $ly.Add("co $($goi.Count) goi video (yeu cau 4)") }
    $tong = 0
    foreach ($g in $goi) {
      $miss = @($PkgFiles | Where-Object { -not (Test-Path -LiteralPath (Join-Path $g.FullName $_)) }); $tong += 6 - $miss.Count
      if ($miss.Count) { $ly.Add("goi $($g.Name) thieu: $($miss -join ', ')") ; continue }
      try { $pm = Get-Content -LiteralPath (Join-Path $g.FullName "project_manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($hf in $PkgFiles[0..4]) { $want = "$($pm.files_sha256.$hf)".ToLower(); $got = (Get-FileHash -LiteralPath (Join-Path $g.FullName $hf) -Algorithm SHA256).Hash.ToLower()
          if (-not $want -or $want -ne $got) { $ly.Add("goi $($g.Name): $hf sai SHA256 so voi manifest") } }
        $q = Get-Content -LiteralPath (Join-Path $g.FullName "qa_report.json") -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not (($q.technical_pass -is [bool]) -and $q.technical_pass)) { $ly.Add("goi $($g.Name): technical_pass khong phai true") }
      } catch { $ly.Add("goi $($g.Name): khong doc duoc manifest/qa_report") }
    }
    $T.Add("Goi video: $($goi.Count) goi, $tong/24 tep (doi chieu SHA256 tung tep voi project_manifest, technical_pass)")
  }
  foreach ($b in "TRUOC", "SAU") {
    $f = Get-ChildItem -LiteralPath $goc -Filter "BANG_CHUNG_DEFENDER_${b}_*.txt" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    if (-not $f) { $ly.Add("thieu BANG_CHUNG_DEFENDER_$b"); $T.Add("Defender $b : KHONG CO TEP"); continue }
    $kl = "$(Get-Content -LiteralPath $f.FullName -Encoding UTF8 | Where-Object { $_ -like 'KET LUAN:*' } | Select-Object -Last 1)"
    $T.Add("Defender $b ($($f.Name)): $kl")
    if ($kl -notlike "KET LUAN: DAT*") { $ly.Add("Defender may chinh $b chua dat") }
  }
  $ok = ($ly.Count -eq 0) -and (-not $ThuCI)
  foreach ($x in $ly) { $T.Add("LY DO CHUA DAT: $x") }
  $T.Add(("KET LUAN BO THU V14: {0}" -f $(if ($ok) { "DAT - du ho so de ChatGPT nghiem thu G1.1" } elseif ($ThuCI -and $ly.Count -eq 0) { "CHE DO THU CI - KHONG KET LUAN (khong co ly do chua dat ngoai che do thu)" } else { "CHUA DAT - xem LY DO CHUA DAT" })))
  return [pscustomobject]@{ ok = $ok; lines = $T; ly = $ly }
}

function DongGoi([string]$goc, $th) {
  # Thu muc ho so chua DUNG cac tep ban giao; SHA256_HO_SO.txt liet ke dung cac tep do; ZIP lay dung thu muc do; kiem lai ZIP.
  $stamp = Split-Path $goc -Leaf
  $ho = Join-Path $goc "HO_SO_$stamp"
  if (Test-Path -LiteralPath $ho) { Remove-Item -LiteralPath $ho -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $ho | Out-Null
  $th.lines | Out-File -LiteralPath (Join-Path $ho "TONG_HOP_V14.txt") -Encoding utf8
  if (Test-Path -LiteralPath (Join-Path $goc "KET_QUA")) { Copy-Item -LiteralPath (Join-Path $goc "KET_QUA") -Destination $ho -Recurse }
  Get-ChildItem -LiteralPath $goc -File | Where-Object { $_.Name -like "BANG_CHUNG_DEFENDER_*.txt" -or $_.Extension -eq ".wsb" } | ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $ho }
  B "Dong goi ho so (nhat ky dieu phoi dong lai tai day)..."
  $nkdp = $script:NhatKyDieuPhoi; $script:NhatKyDieuPhoi = $null
  if ($nkdp -and (Test-Path -LiteralPath $nkdp)) { Copy-Item -LiteralPath $nkdp -Destination $ho }
  $ma = Join-Path $ho "SHA256_HO_SO.txt"
  $lst = @(Get-ChildItem -LiteralPath $ho -Recurse -File | Sort-Object FullName | ForEach-Object { "{0}  {1}" -f (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.FullName.Substring($ho.Length + 1) })
  $lst | Out-File -LiteralPath $ma -Encoding utf8
  $zip = Join-Path $goc ("$( Split-Path $ho -Leaf ).zip")
  if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
  Compress-Archive -Path (Join-Path $ho "*") -DestinationPath $zip
  # kiem lai: moi tep trong ZIP (tru SHA256_HO_SO.txt) co trong danh sach va khop hash; so luong bang nhau
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  $want = @{}; foreach ($l in $lst) { $want[$l.Substring(66).Replace("/", "\")] = $l.Substring(0, 64) }
  $z = [IO.Compression.ZipFile]::OpenRead($zip); $okz = 0; $sai = @()
  try { foreach ($e in $z.Entries) { if ($e.FullName.EndsWith("/") -or $e.FullName.EndsWith("\")) { continue }
      $nm = $e.FullName.Replace("/", "\"); if ($nm -eq "SHA256_HO_SO.txt") { continue }
      $s = $e.Open(); $hh = ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($s))).Replace("-", "").ToLower(); $s.Close()
      if ($want[$nm] -eq $hh) { $okz++ } else { $sai += $nm } } } finally { $z.Dispose() }
  $msg = "Kiem lai ZIP: {0}/{1} tep khop SHA256_HO_SO, sai {2}" -f $okz, $want.Count, $sai.Count
  Write-Host $msg -ForegroundColor $(if ($okz -eq $want.Count -and -not $sai.Count) { "Green" } else { "Red" })
  return [pscustomobject]@{ zip = $zip; ok = ($okz -eq $want.Count -and -not $sai.Count); msg = $msg }
}

# ---- che do chi tong hop (chi dung khi thu CI) ----
if ($ChiTongHop) {
  if (-not $ThuCI) { Write-Host "-ChiTongHop chi dung khi thu CI"; exit 1 }
  $script:Goc = $ChiTongHop
  $th = TongHop $ChiTongHop; $th.lines | ForEach-Object { Write-Host $_ }
  $dg = DongGoi $ChiTongHop $th
  if ($th.ly.Count -eq 0) { exit 0 } else { exit 2 }
}

Write-Host "AI VIDEO STUDIO PRO 0.1.9 - BO THU V14. Khoang 35-45 phut. Anh de may chay, khong can bam gi." -ForegroundColor Cyan
if (-not $ThuCI) {
  if (-not (Test-Path "$env:windir\System32\WindowsSandbox.exe")) { Dung "may chua bat Windows Sandbox." }
  if ((SbProcs).Count) {
    Write-Host "Dang co mot Windows Sandbox mo. Anh dong no (bam X, chon OK) roi bam Enter o day." -ForegroundColor Yellow
    Read-Host | Out-Null
    if ((SbProcs).Count) { Dung "Windows Sandbox van dang mo. Bo thu khong dong phien Sandbox khong phai cua minh." }
  }
}

# ---- 2. thu muc moi ----
$Stamp = Get-Date -Format yyyyMMdd-HHmmss
$Goc = Join-Path $GocCha "AIVSP_V14_$Stamp"; $Vao = Join-Path $Goc "VAO"; $KQ = Join-Path $Goc "KET_QUA"
New-Item -ItemType Directory -Force -Path $Vao, $KQ | Out-Null
$script:Goc = $Goc; $script:NhatKyDieuPhoi = Join-Path $Goc "NHAT_KY_DIEU_PHOI.txt"
$sbStarted = $false; $ourPids = @(); $preIds = @((SbProcs) | ForEach-Object { $_.Id })
try {
  B "Bat dau bo thu V14. Thu muc: $Goc"
  B "Bo thu khop: DIEU_PHOI.ps1 (BAT_DAU.cmd da kiem), BAT_DAU.cmd (noi dung), 4 tep SHA256:"
  foreach ($n in ($Hash.Keys | Sort-Object)) { B ("  {0}  {1}" -f $Hash[$n], $n) }
  foreach ($n in $VaoFiles) { Copy-Item -LiteralPath (Join-Path $Kit $n) -Destination $Vao -Force }
  Get-ChildItem -LiteralPath $Vao -File | ForEach-Object { try { Unblock-File -LiteralPath $_.FullName } catch { } }
  foreach ($n in $VaoFiles) { if ((Get-FileHash -LiteralPath (Join-Path $Vao $n) -Algorithm SHA256).Hash.ToLower() -ne $Hash[$n]) { Dung "chep $n vao VAO bi sai SHA256." } }
  B "Da chep 3 tep vao VAO va kiem lai SHA256: khop."
  $wsb = Join-Path $Goc "THU_SANDBOX_V14.wsb"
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

  # ---- 3. Defender TRUOC: khong dat la dung ----
  B "Buoc 3/6: quet Defender may chinh thu muc VAO (truoc khi mo Sandbox)..." "Cyan"
  $dT = Kiem "Truoc"
  if (-not $dT.ok) {
    if ($ThuCI -and $ThuBoQuaCong) { B "THU CI: bo qua cong Defender (may GitHub tat thoi gian thuc) de thu cac buoc sau" "Yellow" }
    else { Dung "Defender may chinh khong dat truoc khi mo Sandbox ($($dT.kl)). Khong mo Sandbox." }
  }

  # ---- 4. Sandbox ----
  B "Buoc 4/6: mo Windows Sandbox va cho bo thu ben trong chay xong (khoang 30 phut)..." "Cyan"
  $t0 = Get-Date
  if ($ThuCI) {
    $ciArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $Vao 'CHAY_TRONG_SANDBOX.ps1')`" -ThuCI -ThuKhongDefender -InDir `"$Vao`" -OutDir `"$KQ`""
    $proc = Start-Process powershell.exe -ArgumentList $ciArgs -PassThru -WindowStyle Hidden
  } else {
    Start-Process -FilePath $wsb | Out-Null
  }
  $sbStarted = $true
  $last = ""; $exitedAt = $null; $done = $false
  while (-not $done) {
    Start-Sleep -Seconds 15
    if (-not $ThuCI) { foreach ($p in (SbProcs)) { if ($p.Id -notin $preIds -and $p.Id -notin $ourPids) { $ourPids += $p.Id } } }
    $run = Get-ChildItem -LiteralPath $KQ -Directory -Filter "sandbox-*" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime | Select-Object -Last 1
    if ($run) {
      $sbNhatKy = Join-Path $run.FullName "NHAT_KY_SANDBOX.txt"
      if (Test-Path -LiteralPath $sbNhatKy) { $l = Get-Content -LiteralPath $sbNhatKy -Encoding UTF8 -Tail 1 -ErrorAction SilentlyContinue; if ($l -and $l -ne $last) { Write-Host "  sandbox: $l" -ForegroundColor DarkGray; $last = $l } }
      $jp = Join-Path $run.FullName "KET_QUA_SANDBOX.json"
      if (Test-Path -LiteralPath $jp) { try { $j = Get-Content -LiteralPath $jp -Raw -Encoding UTF8 | ConvertFrom-Json; if (($j.PSObject.Properties.Name -contains "ket_thuc") -and ($j.ket_thuc -ne $false)) { $done = $true; continue } } catch { } }
    }
    if ($ThuCI) { if ($proc.HasExited) { if (-not $exitedAt) { $exitedAt = Get-Date } elseif (((Get-Date) - $exitedAt).TotalSeconds -gt 60) { Dung "bo thu ket thuc ma khong ghi ket_thuc." } } }
    else { $live = @((SbProcs) | Where-Object { $_.Id -in $ourPids }); if ($ourPids.Count -and -not $live.Count) { Dung "Windows Sandbox da bi dong truoc khi bo thu chay xong." } }
    if (((Get-Date) - $t0).TotalMinutes -gt 120) { Dung "qua 120 phut ma bo thu trong Sandbox chua xong." }
  }
  Start-Sleep -Seconds 20   # de bo thu ghi xong lan luu cuoi
  B "Bo thu trong Sandbox da ket thuc."
} catch {
  $m = $_.Exception.Message; if ($m -like "V14DUNG:*") { $m = $m.Substring(9).Trim() }
  $script:Loi.Add($m); B "DUNG: $m" "Red"
} finally {
  # ---- don dep: chi dong phien Sandbox cua lan thu nay ----
  if ($sbStarted -and -not $ThuCI) {
    foreach ($p in (SbProcs)) { if ($p.Id -notin $preIds -and $p.Id -notin $ourPids) { $ourPids += $p.Id } }
    B ("Dong Windows Sandbox cua lan thu nay (tien trinh: {0})..." -f ($ourPids -join ", "))
    foreach ($id in $ourPids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 30 -and @((SbProcs) | Where-Object { $_.Id -in $ourPids }).Count; $i++) { Start-Sleep 2 }
    while (@((SbProcs) | Where-Object { $_.Id -in $ourPids }).Count) {
      Write-Host "Khong tu dong dong duoc Windows Sandbox. Anh bam X o cua so Sandbox, chon OK, roi bam Enter o day." -ForegroundColor Yellow
      Read-Host | Out-Null
    }
    B "Da dong Windows Sandbox."
  }
  if ($ThuCI -and $proc -and -not $proc.HasExited) { $proc.WaitForExit(60000) | Out-Null; if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } }
}

# ---- 5. Defender SAU (neu da mo Sandbox) ----
if ($sbStarted) {
  B "Buoc 5/6: quet Defender may chinh thu muc KET_QUA (sau khi dong Sandbox)..." "Cyan"
  try { $dS = Kiem "Sau"; if (-not $dS.ok) { $script:Loi.Add("Defender may chinh khong dat sau khi chay ($($dS.kl))") } } catch { $script:Loi.Add("khong quet duoc Defender sau: $($_.Exception.Message)") }
}

# ---- 6. Tong hop + dong goi ----
B "Buoc 6/6: gom ho so nghiem thu..." "Cyan"
$th = TongHop $Goc
$th.lines | ForEach-Object { Write-Host $_ }
$dg = DongGoi $Goc $th
Write-Host ("Ho so: {0} ({1:N0} KB). {2}" -f $dg.zip, ((Get-Item -LiteralPath $dg.zip).Length / 1KB), $dg.msg)
if (-not $ThuCI) {
  Start-Process explorer.exe -ArgumentList "/select,`"$($dg.zip)`""
  Start-Process $DriveUrl
  Write-Host ""
  Write-Host ("XONG ({0}). Con mot viec: keo tep {1} (cua so thu muc vua mo) vao trang Google Drive vua mo." -f $(if ($th.ok) { "DAT" } else { "CHUA DAT, van gui ho so de Claude xem" }), (Split-Path $dg.zip -Leaf)) -ForegroundColor Green
  Read-Host "Nhan Enter de dong cua so nay" | Out-Null
}
if ($script:Loi.Count) { exit 1 } elseif ($th.ok) { exit 0 } else { exit 2 }
