@echo off
setlocal

net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] This script needs Administrator rights.
    echo Right-click dev-remove-driver.bat -^> Run as administrator.
    pause
    exit /b 1
)

echo Stopping + removing ExtremeHypervisor driver service...
sc stop ExtremeHypervisor >nul 2>&1
sc delete ExtremeHypervisor

echo Turning test-signing OFF...
bcdedit /set testsigning off

echo Removing dev certificates created by dev-sign.ps1...
powershell -NoProfile -Command "Get-ChildItem Cert:\LocalMachine\TrustedPublisher, Cert:\LocalMachine\Root, Cert:\CurrentUser\My -ErrorAction SilentlyContinue | Where-Object { $_.Subject -eq 'CN=ExtremeAppPlayer Dev Test' } | Remove-Item -ErrorAction SilentlyContinue"

echo.
echo Done. REBOOT now - the test-signing watermark disappears after reboot
echo and Windows security returns to normal.
pause
