#Requires -Version 5.1
<#
  AI VIDEO STUDIO PRO 0.1.9 · thử nghiệm thu P1-04 trong Windows Sandbox (Windows 10/11 Pro)
  Chạy TỰ ĐỘNG khi Sandbox mở (THU_SANDBOX.wsb). Mọi thứ nằm trong Sandbox; đóng Sandbox là xóa sạch.
  Không đụng máy chính. Kết quả ghi ra C:\KET_QUA (= C:\AIVSP_SANDBOX\KET_QUA trên máy chính).
  Dừng ngay (fail-closed) nếu: sai SHA256 gói, Defender không bật được bảo vệ thời gian thực, quét phát hiện mối đe dọa.
#>
param([switch]$ThuCI, [switch]$ThuKhongDefender, [string]$InDir = "C:\VAO", [string]$OutDir = "C:\KET_QUA")
# -ThuCI: chạy thử kịch bản trên máy Windows Server của GitHub (không phải nghiệm thu): ghi nhận Defender nhưng không dừng, không ngắt mạng.
$ErrorActionPreference = "Stop"
$ZipName   = "AI_VIDEO_STUDIO_PRO_v0.1.9.zip"
$ZipSha    = "02335cbcf101923958d5e72cfa3c820441e8f027afb8a10956e3bc23f25f3348"
$Manifest  = "FILES_SHA256_v0.1.9.txt"
$PyUrl     = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
$FfUrl     = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
$In = $InDir; $Out = $OutDir; $Work = "C:\AIVSP"
$AppParent = Join-Path $Work "Thư mục thử O'Brien có dấu"
$App = Join-Path $AppParent "AI_VIDEO_STUDIO_PRO_v0.1.9"
$UOut = Join-Path $Work "out"
$Stamp = Get-Date -Format yyyyMMdd-HHmmss
$Res = [ordered]@{ run = "sandbox-$Stamp"; kit_sha256 = ""; started = (Get-Date).ToString("o"); ket_thuc = $false; checks = [ordered]@{} }
# Mỗi lần chạy một thư mục riêng trong KET_QUA (không lẫn kết quả giữa các lần chạy)
$Out = Join-Path $OutDir $Res.run
New-Item -ItemType Directory -Force -Path $Out, $Work, $UOut | Out-Null
try { $Res.kit_sha256 = (Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLower() } catch { }
$Log = Join-Path $Out "NHAT_KY_SANDBOX.txt"
function Say([string]$m, [string]$c = "Gray") { $l = "[$(Get-Date -Format "yyyy-MM-dd HH:mm:ss")] [$($Res.run)] $m"; Write-Host $l -ForegroundColor $c; $l | Out-File -LiteralPath $Log -Append -Encoding utf8 }
function Check([string]$k, [bool]$ok, [string]$detail) {
  $Res.checks[$k] = [ordered]@{ ok = $ok; detail = $detail }
  Say ("{0} {1}: {2}" -f ($(if ($ok) { "DAT  " } else { "CHUA DAT" })), $k, $detail) $(if ($ok) { "Green" } else { "Red" })
}
$NoDefInside = $false
function Note([string]$k, [string]$detail) {
  # Hạng mục KHÔNG ÁP DỤNG: ghi riêng, không tính là ĐẠT (theo tiêu chí ChatGPT 21/12/2026)
  $Res.checks[$k] = [ordered]@{ ok = $null; detail = $detail }
  Say ("KHONG AP DUNG {0}: {1}" -f $k, $detail) "Yellow"
}
function Save { $Res.saved_at = (Get-Date).ToString("o"); $Res | ConvertTo-Json -Depth 6 | Out-File -LiteralPath (Join-Path $Out "KET_QUA_SANDBOX.json") -Encoding utf8 }
function Stop-All([string]$why) {
  Check "DUNG_SOM" $false $why
  $Res.finished = (Get-Date).ToString("o"); $Res.ket_thuc = "DUNG_SOM"; Save; Write-Report
  Say "DA DUNG: $why. Gui cho Claude tep BAO_CAO_SANDBOX.txt trong C:\AIVSP_SANDBOX\KET_QUA\$($Res.run)." "Red"
  if (-not $ThuCI) { Read-Host "Nhan Enter de dong cua so (Sandbox van mo)" | Out-Null }; exit 1
}
function Write-Report {
  $lines = @("BAO CAO THU NGHIEM AI VIDEO STUDIO PRO 0.1.9 TRONG WINDOWS SANDBOX", "Ma lan chay: $($Res.run)", "Bat dau: $($Res.started)  Ket thuc: $($Res.finished)", "")
  foreach ($k in $Res.checks.Keys) { $c = $Res.checks[$k]; $lines += ("{0,-13} {1}: {2}" -f ($(if ($null -eq $c.ok) { "KHONG AP DUNG" } elseif ($c.ok) { "DAT" } else { "CHUA DAT" })), $k, $c.detail) }
  if ($NoDefInside) { $lines += ""; $lines += "Defender ben trong Sandbox: NOT AVAILABLE. Bang chung Defender MAY CHINH (bat buoc, anh Huy chup): Windows Security bat thoi gian thuc + cap nhat; quet thu muc VAO truoc khi mo Sandbox; quet thu muc KET_QUA sau khi chay." }
  $lines += ""; $lines += "Chi tiet: NHAT_KY_SANDBOX.txt, KET_QUA_SANDBOX.json, thu muc lan_chay_*, video\, anh\."
  $lines | Out-File -LiteralPath (Join-Path $Out "BAO_CAO_SANDBOX.txt") -Encoding utf8
}
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }
function Scan([string]$path, [string]$label) {
  # Fail-closed: không quét được hoặc phát hiện mối đe dọa => dừng (trừ chế độ -ThuCI chỉ ghi nhận)
  if ($NoDefInside) { Note $label "Defender NOT AVAILABLE trong Sandbox; quet bang Defender may chinh"; return }
  try {
    Start-MpScan -ScanType CustomScan -ScanPath $path -ErrorAction Stop
    $t = Threats $Work
    Check $label ($t.Count -eq 0) "phat hien $($t.Count)"
    if ($t.Count) { Stop-All "Defender phat hien moi de doa ($label)" }
  } catch {
    Check $label $false "khong quet duoc: $($_.Exception.Message)"
    if (-not $ThuCI) { Stop-All "Defender khong quet duoc ($label)" }
  }
}
function Threats([string]$under) {
  $t = Get-MpThreatDetection -ErrorAction Stop | Where-Object { ($_.Resources -join ";") -like "*$under*" }
  return @($t)
}

try {
  # ---------- 0. Môi trường ----------
  $os = Get-CimInstance Win32_OperatingSystem
  $Res.os = "$($os.Caption) $($os.Version) build $($os.BuildNumber)"
  Check "Windows client 10/11" ($os.ProductType -eq 1 -and $os.Caption -match "Windows 1[01]") $Res.os
  Check "PowerShell 5.1" ($PSVersionTable.PSVersion.Major -eq 5 -and $PSVersionTable.PSVersion.Minor -eq 1) "$($PSVersionTable.PSVersion)"

  # ---------- 1. SHA256 đúng gói phát hành, TRƯỚC khi quét/giải nén ----------
  $zipIn = Join-Path $In $ZipName
  if (-not (Test-Path -LiteralPath $zipIn)) { Stop-All "khong thay $ZipName trong C:\AIVSP_SANDBOX\VAO" }
  $got = (Get-FileHash -LiteralPath $zipIn -Algorithm SHA256).Hash.ToLower()
  Check "SHA256 ZIP" ($got -eq $ZipSha) "$got"
  if ($got -ne $ZipSha) { Stop-All "SHA256 ZIP khong khop" }
  $zip = Join-Path $Work $ZipName; Copy-Item -LiteralPath $zipIn -Destination $zip -Force

  # ---------- 2. Defender: bật bảo vệ thời gian thực, cập nhật chữ ký ----------
  try {
    # Chỉ khi thử trên CI: giả lập "không có Defender" để kiểm tra nhánh Sandbox (không bao giờ giả lập ĐẠT)
    if ($ThuCI -and $ThuKhongDefender) { throw "Provider load failure (gia lap khi thu CI)" }
    $s = Get-MpComputerStatus
    if (-not $s.RealTimeProtectionEnabled) { Set-MpPreference -DisableRealtimeMonitoring $false; Start-Sleep 3; $s = Get-MpComputerStatus }
    try { Update-MpSignature -ErrorAction Stop; $upd = "da cap nhat" } catch { $upd = "khong cap nhat duoc: $($_.Exception.Message)" }
    $s = Get-MpComputerStatus
    $Res.defender = [ordered]@{ AMServiceEnabled = $s.AMServiceEnabled; AntivirusEnabled = $s.AntivirusEnabled; RealTimeProtectionEnabled = $s.RealTimeProtectionEnabled
      OnAccessProtectionEnabled = $s.OnAccessProtectionEnabled; AMEngineVersion = $s.AMEngineVersion; AntivirusSignatureVersion = $s.AntivirusSignatureVersion
      AntivirusSignatureLastUpdated = "$($s.AntivirusSignatureLastUpdated)"; update = $upd }
    $okDef = $s.AMServiceEnabled -and $s.AntivirusEnabled -and $s.RealTimeProtectionEnabled
    Check "Defender bat, thoi gian thuc" $okDef ("engine {0}, chu ky {1} ({2}), {3}" -f $s.AMEngineVersion, $s.AntivirusSignatureVersion, $s.AntivirusSignatureLastUpdated, $upd)
  } catch {
    $okDef = $false
    if ($env:USERNAME -eq "WDAGUtilityAccount" -or ($ThuCI -and $ThuKhongDefender)) {
      # Windows Sandbox không chạy Defender bên trong: ghi NOT AVAILABLE, Defender máy chính là hạng mục riêng (ChatGPT chấp thuận 21/12)
      $NoDefInside = $true; $okDef = $true
      $Res.defender = [ordered]@{ trong_sandbox = "NOT AVAILABLE"; loi = "$($_.Exception.Message.Trim())"
        may_chinh = "BAT BUOC: anh chup Windows Security (thoi gian thuc bat, chu ky moi), quet VAO truoc va KET_QUA sau" }
      Note "Defender trong Sandbox" "NOT AVAILABLE ($($_.Exception.Message.Trim())); dung Defender may chinh"
    } else { Check "Defender bat, thoi gian thuc" $false "khong doc duoc Defender: $($_.Exception.Message)" }
  }
  if (-not $okDef -and -not $ThuCI) { Stop-All "Defender khong bat duoc bao ve thoi gian thuc" }

  # ---------- 3. Quét ZIP -> giải nén -> đối chiếu từng tệp -> quét thư mục ----------
  Scan $zip "Quet ZIP"
  New-Item -ItemType Directory -Force -Path $AppParent | Out-Null
  Expand-Archive -LiteralPath $zip -DestinationPath $AppParent -Force
  $want = @{}
  foreach ($line in Get-Content -LiteralPath (Join-Path $In $Manifest) -Encoding UTF8) {
    if ($line -match '^([0-9a-f]{64})\s+\.?/?(.+)$') { $want[$Matches[2].Replace('/', '\')] = $Matches[1] }
  }
  $have = @{}
  Get-ChildItem -LiteralPath $App -Recurse -File -Force | ForEach-Object { $have[$_.FullName.Substring($App.Length + 1)] = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLower() }
  $bad = @($want.Keys | Where-Object { $have[$_] -ne $want[$_] }); $extra = @($have.Keys | Where-Object { -not $want.ContainsKey($_) })
  Check "Doi chieu tung tep" ($bad.Count -eq 0 -and $extra.Count -eq 0 -and $want.Count -gt 0) "$($want.Count) tep, sai/thieu $($bad.Count), thua $($extra.Count)"
  if ($bad.Count -or $extra.Count) { Stop-All "tep giai nen khong khop danh sach SHA256" }
  Scan $App "Quet thu muc giai nen"
  Save

  # ---------- 4. Chuẩn bị máy (quyền quản trị của Sandbox, giống anh tự cài Python + FFmpeg) ----------
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  $ProgressPreference = "SilentlyContinue"
  $py = Join-Path $Work "python-3.12.10-amd64.exe"
  Invoke-WebRequest -Uri $PyUrl -OutFile $py -UseBasicParsing
  $sig = Get-AuthenticodeSignature -LiteralPath $py
  $okSig = $sig.Status -eq "Valid" -and $sig.SignerCertificate.Subject -match "Python Software Foundation"
  Check "Chu ky trinh cai Python" $okSig "$($sig.Status) $($sig.SignerCertificate.Subject)"
  if (-not $okSig) { Stop-All "trinh cai Python khong co chu ky hop le" }
  $p = Start-Process -FilePath $py -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1 Include_test=0" -Wait -PassThru
  Check "Cai Python 3.12.10" ($p.ExitCode -eq 0) "ma $($p.ExitCode)"
  $ff = Join-Path $Work "ffmpeg.zip"
  Invoke-WebRequest -Uri $FfUrl -OutFile $ff -UseBasicParsing
  $ffWant = ((Invoke-WebRequest -Uri "$FfUrl.sha256" -UseBasicParsing).Content.Trim() -split '\s+')[0].ToLower()
  $ffGot = (Get-FileHash -LiteralPath $ff -Algorithm SHA256).Hash.ToLower()
  Check "SHA256 FFmpeg (gyan.dev)" ($ffGot -eq $ffWant) $ffGot
  if ($ffGot -ne $ffWant) { Stop-All "SHA256 FFmpeg khong khop" }
  Scan $ff "Quet FFmpeg"
  Expand-Archive -LiteralPath $ff -DestinationPath "C:\Tools" -Force
  $ffBin = (Get-ChildItem "C:\Tools" -Directory | Where-Object Name -like "ffmpeg-*" | Select-Object -First 1).FullName + "\bin"
  [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path", "Machine") + ";$ffBin", "Machine")
  Refresh-Path
  Check "FFmpeg" (Test-Path (Join-Path $ffBin "ffmpeg.exe")) ((& (Join-Path $ffBin "ffmpeg.exe") -version | Select-Object -First 1))

  # ---------- 5. Tài khoản THƯỜNG (không quản trị) để cài và chạy phần mềm ----------
  Add-Type -AssemblyName System.Web
  $plain = [System.Web.Security.Membership]::GeneratePassword(24, 4)   # mật khẩu ngẫu nhiên, chỉ tồn tại trong Sandbox
  $sec = ConvertTo-SecureString $plain -AsPlainText -Force; $plain = $null
  New-LocalUser -Name "aivsp" -Password $sec -FullName "AIVSP thu nghiem" -PasswordNeverExpires | Out-Null
  Add-LocalGroupMember -SID "S-1-5-32-545" -Member "aivsp"
  $cred = New-Object System.Management.Automation.PSCredential ("$env:COMPUTERNAME\aivsp", $sec)
  Start-Service seclogon
  & icacls $Work /grant "aivsp:(OI)(CI)M" /T /Q | Out-Null
  $isAdminUser = (Get-LocalGroupMember -SID "S-1-5-32-544" | Where-Object { $_.Name -like "*\aivsp" }).Count -gt 0
  Check "Tai khoan thuong" (-not $isAdminUser) "aivsp khong thuoc nhom Administrators"

  # Bộ chạy dưới tài khoản thường: ghi mã thoát + quyền thực tế ra tệp
  $wrap = Join-Path $Work "chay_tai_khoan_thuong.ps1"
  @'
param([string]$App, [string]$UOut, [string]$Mode)
$ErrorActionPreference = "Continue"
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
"user=$($id.Name) admin=$admin" | Out-File -LiteralPath "$UOut\who_$Mode.txt" -Encoding utf8
whoami /groups | Out-File -LiteralPath "$UOut\who_$Mode.txt" -Append -Encoding utf8
Set-Location -LiteralPath $App
$log = "$UOut\log_$Mode.txt"
$code = 99
switch ($Mode) {
  { $_ -like "cai*" } { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$App\KIEM_TRA_MAY.ps1" -NoPause *>&1 | Out-File -LiteralPath $log -Encoding utf8; $code = $LASTEXITCODE }
  "thieu_ffmpeg" { $env:Path = (($env:Path -split ';') | Where-Object { $_ -notmatch 'ffmpeg' }) -join ';'
                   & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$App\KIEM_TRA_MAY.ps1" -NoPause *>&1 | Out-File -LiteralPath $log -Encoding utf8; $code = $LASTEXITCODE }
  "offline_selftest" { & "$App\.venv\Scripts\python.exe" -m app selftest --out "$App\docs\offline" *>&1 | Out-File -LiteralPath $log -Encoding utf8; $code = $LASTEXITCODE }
  "demo" { $code = 0
           foreach ($a in "9:16", "16:9", "4:5", "1:1") { & "$App\.venv\Scripts\python.exe" -m app demo --aspect $a *>&1 | Out-File -LiteralPath $log -Append -Encoding utf8
                                                         if ($LASTEXITCODE -ne 0) { $code = $LASTEXITCODE } } }
}
"$code" | Out-File -LiteralPath "$UOut\exit_$Mode.txt" -Encoding ascii
exit $code
'@ | Out-File -LiteralPath $wrap -Encoding utf8
  function As-User([string]$mode) {
    Remove-Item -LiteralPath "$UOut\exit_$mode.txt" -ErrorAction SilentlyContinue
    Say "Chay duoi tai khoan thuong: $mode ..." "Cyan"
    $p = Start-Process -FilePath "powershell.exe" -Credential $cred -LoadUserProfile -WorkingDirectory $Work -Wait -PassThru `
      -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$wrap`"", "-App", "`"$App`"", "-UOut", "`"$UOut`"", "-Mode", $mode)
    $f = "$UOut\exit_$mode.txt"
    $c = if (Test-Path $f) { [int](Get-Content $f -Raw).Trim() } else { -1 }
    $who = if (Test-Path "$UOut\who_$mode.txt") { (Get-Content "$UOut\who_$mode.txt" -TotalCount 1) } else { "?" }
    $dst = Join-Path $Out "lan_chay_$mode"; New-Item -ItemType Directory -Force -Path $dst | Out-Null
    Copy-Item "$UOut\*_$mode.txt" $dst -ErrorAction SilentlyContinue
    foreach ($f2 in "SETUP_LOG.txt", "DOCTOR_WINDOWS.json", "TEST_REPORT.json", "TEST_RUN.txt") { Copy-Item (Join-Path $App "docs\$f2") $dst -ErrorAction SilentlyContinue }
    return @{ code = $c; proc = $p.ExitCode; who = $who; launcher = (Test-Path (Join-Path $App "START_STUDIO.bat")) }
  }
  function Report-Tests([string]$mode, [string]$json) {
    if (-not (Test-Path $json)) { return "khong co TEST_REPORT" }
    $j = Get-Content $json -Raw -Encoding UTF8 | ConvertFrom-Json
    return "passed $($j.passed), failed $($j.failed), skipped $($j.skipped), run_id $($j.run_id), chua dat: $(@($j.not_passed) -join ' ')"
  }

  # ---------- 6. Lần 1: cài sạch ----------
  $r = As-User "cai_lan_1"
  Check "Lan 1: cai sach (tai khoan thuong)" ($r.code -eq 0 -and $r.launcher -and $r.who -match "admin=False") ("ma {0}, {1}, loi tat: {2}; {3}" -f $r.code, $r.who, $r.launcher, (Report-Tests "1" (Join-Path $App "docs\TEST_REPORT.json")))
  # ---------- 7. Tình huống lỗi: thiếu FFmpeg -> phải dừng, vô hiệu lối tắt ----------
  $r = As-User "thieu_ffmpeg"
  Check "Thieu FFmpeg: bao loi, vo hieu loi tat" ($r.code -eq 20 -and -not $r.launcher) "ma $($r.code) (mong doi 20), loi tat con: $($r.launcher)"
  # ---------- 8. Lần 2: cài lại khi đã có lối tắt/báo cáo cũ ----------
  $r = As-User "cai_lan_2"
  $old = @(Get-ChildItem -LiteralPath (Join-Path $App "docs") -Directory -Filter "cu-*").Count
  Check "Lan 2: cai lai, bao cao cu duoc cat rieng" ($r.code -eq 0 -and $r.launcher -and $old -ge 2) ("ma {0}, loi tat: {1}, thu muc cu: {2}; {3}" -f $r.code, $r.launcher, $old, (Report-Tests "2" (Join-Path $App "docs\TEST_REPORT.json")))
  Save

  # ---------- 9. Ngắt mạng ----------
  if (-not $ThuCI) { Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Disable-NetAdapter -Confirm:$false -ErrorAction SilentlyContinue; Start-Sleep 5 }
  # V14 (V13-04): ngắt mạng phải thấy ở cả 4 lớp: không card nào Up, không tuyến mặc định, không vào được pypi.org, không mở được TCP tới 1.1.1.1:443
  $up = @(Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq "Up" })
  $routes = @(Get-NetRoute -PolicyStore ActiveStore -ErrorAction SilentlyContinue | Where-Object { $_.DestinationPrefix -in @("0.0.0.0/0", "::/0") })
  $online = $true; try { Invoke-WebRequest -Uri "https://pypi.org" -UseBasicParsing -TimeoutSec 8 | Out-Null } catch { $online = $false }
  $tcp = $false; try { $tc = New-Object System.Net.Sockets.TcpClient; $ar = $tc.BeginConnect("1.1.1.1", 443, $null, $null); $tcp = $ar.AsyncWaitHandle.WaitOne(4000) -and $tc.Connected; $tc.Close() } catch { $tcp = $false }
  $cut = (-not $online) -and (-not $tcp) -and ($up.Count -eq 0) -and ($routes.Count -eq 0)
  Check "Da ngat mang" $cut ("card mang Up: {0} ({1}); tuyen mac dinh: {2}; pypi.org: {3}; TCP 1.1.1.1:443: {4}" -f $up.Count, (($up | ForEach-Object { $_.Name }) -join ", "), $routes.Count, $online, $tcp)
  if (-not $cut -and -not $ThuCI) { Stop-All "khong ngat duoc mang trong Sandbox: khong chay phan kiem thu khong mang" }

  # ---------- 10. Không mạng: kiểm thử lại + 4 video demo ----------
  $r = As-User "offline_selftest"
  Check "Khong mang: kiem thu bat buoc" ($r.code -eq 0) ("ma {0}; {1}" -f $r.code, (Report-Tests "off" (Join-Path $App "docs\offline\TEST_REPORT.json")))
  Copy-Item (Join-Path $App "docs\offline\*") (Join-Path $Out "lan_chay_offline_selftest") -ErrorAction SilentlyContinue
  $r = As-User "demo"
  $vids = Join-Path $Out "video"; New-Item -ItemType Directory -Force -Path $vids | Out-Null
  $outs = Select-String -LiteralPath "$UOut\log_demo.txt" -Pattern '^Xong: (.+)$' | ForEach-Object { $_.Matches[0].Groups[1].Value.Trim() }
  $n = 0; $qa = @()
  $PkgFiles = @("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")
  $HashFiles = @("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json")
  $pkgOk = 0
  foreach ($o in $outs) { $n++; $name = Split-Path $o -Leaf
    # Chép NGUYÊN gói 6 tệp và đối chiếu SHA256 với project_manifest.json
    $dst = Join-Path $vids $name; New-Item -ItemType Directory -Force -Path $dst | Out-Null
    foreach ($pf in $PkgFiles) { Copy-Item -LiteralPath (Join-Path $o $pf) -Destination (Join-Path $dst $pf) -ErrorAction SilentlyContinue }
    $have = @($PkgFiles | Where-Object { Test-Path -LiteralPath (Join-Path $dst $_) }).Count
    # V14 (V13-05): manifest phải liệt kê ĐỦ 5 tệp cần đối chiếu, mọi hash khớp, technical_pass phải đúng là true
    $bad = 0; $thieu = @()
    try { $pm = Get-Content (Join-Path $dst "project_manifest.json") -Raw -Encoding UTF8 | ConvertFrom-Json
      $names = @($pm.files_sha256.PSObject.Properties | ForEach-Object { $_.Name })
      $thieu = @($HashFiles | Where-Object { $_ -notin $names })
      foreach ($hf in $HashFiles) {
        $want = "$($pm.files_sha256.$hf)".ToLower()
        $h = (Get-FileHash -LiteralPath (Join-Path $dst $hf) -Algorithm SHA256 -ErrorAction SilentlyContinue).Hash
        if (-not $want -or -not $h -or $h.ToLower() -ne $want) { $bad++ } } } catch { $bad = 99; $thieu = @("doc manifest loi") }
    $tp = $null; try { $q = Get-Content (Join-Path $dst "qa_report.json") -Raw -Encoding UTF8 | ConvertFrom-Json; $tp = $q.technical_pass } catch { }
    $tpOk = ($tp -is [bool]) -and $tp
    if ($have -eq 6 -and $bad -eq 0 -and $thieu.Count -eq 0 -and $tpOk) { $pkgOk++ }
    $qa += "$name=$tp ($have/6 tep, manifest thieu $($thieu.Count), sai hash $bad)" }
  Check "Khong mang: 4 video demo 9:16/16:9/4:5/1:1" ($r.code -eq 0 -and $n -eq 4 -and $pkgOk -eq 4) ("ma {0}; goi dat {1}/4; {2}" -f $r.code, $pkgOk, ($qa -join ", "))

  # ---------- 11. Mở giao diện bằng START_STUDIO.bat dưới tài khoản thường ----------
  # V14 (V13-06): phải thấy CỬA SỔ thật (tiêu đề AI VIDEO STUDIO PRO, có handle, kích thước > 0) của tài khoản aivsp,
  # đưa cửa sổ lên trước, chụp ảnh và kiểm ảnh trong vùng cửa sổ không trống (đủ nhiều màu khác nhau).
  Add-Type -AssemblyName System.Windows.Forms, System.Drawing
  Add-Type @"
using System; using System.Runtime.InteropServices;
public static class W14 { [StructLayout(LayoutKind.Sequential)] public struct R { public int L, T, Ri, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out R r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h); }
"@
  Start-Process -FilePath "cmd.exe" -Credential $cred -LoadUserProfile -WorkingDirectory $App -ArgumentList "/c `"$App\START_STUDIO.bat`""
  $win = $null; $seen = @()
  foreach ($i in 1..30) { Start-Sleep 3
    $all = @(Get-Process -IncludeUserName -ErrorAction SilentlyContinue | Where-Object { $_.UserName -like "*\aivsp" })
    $seen += ($all | ForEach-Object { "$($_.ProcessName)" })
    $win = $all | Where-Object { $_.ProcessName -eq "pythonw" -and $_.MainWindowHandle -ne [IntPtr]::Zero -and $_.MainWindowTitle -like "AI VIDEO STUDIO PRO*" } | Select-Object -First 1
    if ($win) { break } }
  Say ("Tien trinh cua aivsp da thay: " + (($seen | Sort-Object -Unique) -join ", "))
  New-Item -ItemType Directory -Force -Path (Join-Path $Out "anh") | Out-Null
  $guiOk = $false; $gd = "khong thay cua so AI VIDEO STUDIO PRO cua aivsp sau 90 giay"
  if ($win) {
    [W14]::ShowWindow($win.MainWindowHandle, 9) | Out-Null; [W14]::SetForegroundWindow($win.MainWindowHandle) | Out-Null; Start-Sleep 3
    $rc = New-Object W14+R; [W14]::GetWindowRect($win.MainWindowHandle, [ref]$rc) | Out-Null
    $vis = [W14]::IsWindowVisible($win.MainWindowHandle)
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save((Join-Path $Out "anh\giao_dien_START_STUDIO.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $w = $rc.Ri - $rc.L; $hgt = $rc.B - $rc.T; $colors = @{}
    if ($w -gt 0 -and $hgt -gt 0) { for ($yy = [Math]::Max(0, $rc.T); $yy -lt [Math]::Min($b.Height, $rc.B); $yy += 8) { for ($xx = [Math]::Max(0, $rc.L); $xx -lt [Math]::Min($b.Width, $rc.Ri); $xx += 8) { $colors[$bmp.GetPixel($xx, $yy).ToArgb()] = 1 } } }
    $guiOk = $vis -and $w -ge 300 -and $hgt -ge 200 -and $colors.Count -ge 20
    $gd = ("cua so: {0} [{1}] pid {2}; hien: {3}; vung {4}x{5} tai ({6},{7}); so mau trong vung: {8}; anh: anh\giao_dien_START_STUDIO.png" -f $win.MainWindowTitle, $win.UserName, $win.Id, $vis, $w, $hgt, $rc.L, $rc.T, $colors.Count)
  } else {
    $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds; $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save((Join-Path $Out "anh\giao_dien_START_STUDIO.png"), [System.Drawing.Imaging.ImageFormat]::Png)
  }
  Check "Giao dien mo bang START_STUDIO.bat (tai khoan thuong)" $guiOk $gd

  # ---------- 12. Defender lần cuối ----------
  if ($NoDefInside) { Note "Defender cuoi" "NOT AVAILABLE trong Sandbox; anh quet KET_QUA bang Defender may chinh" }
  else { try {
    $s = Get-MpComputerStatus; $t = Threats $Work
    Check "Defender cuoi: van bat, khong phat hien" ($s.RealTimeProtectionEnabled -and $t.Count -eq 0) "thoi gian thuc $($s.RealTimeProtectionEnabled), phat hien $($t.Count)"
  } catch { Check "Defender cuoi: van bat, khong phat hien" $false "khong doc duoc: $($_.Exception.Message)" } }
} catch {
  Check "LOI_KICH_BAN" $false "$($_.Exception.Message) (dong $($_.InvocationInfo.ScriptLineNumber))"
}
$Res.finished = (Get-Date).ToString("o"); $Res.ket_thuc = $true
Save; Write-Report
$fail = @($Res.checks.Values | Where-Object { $_.ok -eq $false }).Count
Say ("XONG. {0} muc, {1} chua dat. Ket qua o thu muc KET_QUA\$($Res.run) tren may chinh." -f $Res.checks.Count, $fail) $(if ($fail) { "Yellow" } else { "Green" })
Say "Cua so BAT_DAU tren may chinh se tu dong dong Sandbox, quet Defender va gom ho so. Anh khong can lam gi o day." "Cyan"
if ($NoDefInside) {
  $Res.ket_luan = "CHUA DU DE NGHIEM THU: thieu bang chung Defender may chinh"
  Say "Bang chung Defender MAY CHINH (quet VAO truoc, KET_QUA sau) do BAT_DAU tu ghi." "Yellow"
  Say "KHONG mo hay chay tep nao trong KET_QUA tren may chinh." "Yellow"
  Save
}
if ($ThuCI) { exit $fail } else { Read-Host "Nhan Enter de dong cua so nay (Sandbox van mo de anh xem)" | Out-Null }
