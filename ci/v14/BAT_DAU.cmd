@echo off
rem AI VIDEO STUDIO PRO 0.1.9 - BO THU V14. Bam dup tep nay mot lan.
rem Kiem SHA256 cua DIEU_PHOI.ps1 truoc khi chay (chua xin quyen quan tri o buoc nay).
set "H=d168f69b3ddc167cd0d6e89301610759cc13a39ceecfd17bc0710f1bc56d67d0"
certutil -hashfile "%~dp0DIEU_PHOI.ps1" SHA256 | findstr /i /x "%H%" >nul
if errorlevel 1 (
  echo DUNG: tep DIEU_PHOI.ps1 khong dung ban V14. Anh tai lai tep ZIP bo thu. Chua chay gi.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0DIEU_PHOI.ps1"
