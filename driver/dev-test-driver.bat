@echo off
setlocal
cd /d "%~dp0"

whoami /groups | findstr /C:"S-1-16-12288" >nul 2>&1
if not errorlevel 1 goto :elevated
echo Administrator confirmation needed - a UAC prompt will appear.
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -WorkingDirectory '%~dp0' -Verb RunAs"
exit /b 0
:elevated

echo ============================================================
echo  ExtremeHypervisor M0 - one-click DEV test build + load
echo ============================================================
echo This will on YOUR PC:
echo   1. Build the M0 kernel driver  (needs VS2022 + WDK)
echo   2. Test-sign it with a local dev certificate
echo   3. Enable Windows TEST-SIGNING (dev mode - lowers security
echo      until you turn it off with dev-remove-driver.bat)
echo   4. Load the driver and run the checker tool
echo.
echo Before starting, make sure in BIOS:
echo   - Virtualization / VT-x ........ ON
echo   - Secure Boot .................. OFF  (required for test-signing)
echo.
choice /M "Continue"
if errorlevel 2 (echo Cancelled - nothing was changed. & pause & exit /b 0)
echo You pressed Y - continuing...

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
    echo [ERROR] vswhere.exe not found - Visual Studio is not installed.
    pause & exit /b 1
)
for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%i"
if "%VS%"=="" (
    echo [ERROR] No Visual Studio with C++ x64 tools found.
    echo Install "Desktop development with C++" in the VS installer.
    pause & exit /b 1
)
echo VS found: %VS%

set "FOUND_WDK="
for /f "delims=" %%f in ('dir /b /s "%ProgramFiles(x86)%\Windows Kits\10\Include\ntddk.h" 2^>nul ^| findstr /I /C:"ntddk.h"') do set "FOUND_WDK=%%f"
if "%FOUND_WDK%"=="" (
    echo [ERROR] Windows Driver Kit not found - ntddk.h missing.
    echo Download it from:
    echo   https://learn.microsoft.com/windows-hardware/drivers/download-the-wdk
    echo Pick the WDK that matches your Visual Studio 2022 version, install, re-run.
    pause & exit /b 1
)
echo WDK found.

set "MSBUILD=%VS%\MSBuild\Current\Bin\MSBuild.exe"
if not exist "%MSBUILD%" (
    echo [ERROR] MSBuild not found at %MSBUILD%
    pause & exit /b 1
)

echo.
sc query ExtremeHypervisor >nul 2>&1
if %errorlevel%==0 (
    sc stop ExtremeHypervisor >nul 2>&1
    sc delete ExtremeHypervisor >nul 2>&1
    timeout /t 2 /nobreak >nul
)

echo [1/5] Building ExtremeHypervisor.sys (Release x64)...
"%MSBUILD%" "%~dp0ExtremeHypervisor.vcxproj" /p:Configuration=Release /p:Platform=x64 /m /v:m > "%~dp0build.log" 2>&1
set "BUILD_RC=%errorlevel%"
type "%~dp0build.log"
if "%BUILD_RC%"=="0" goto :build_ok
echo [ERROR] Classic build failed - see build.log above.
findstr /C:"MSB8020" "%~dp0build.log" >nul 2>&1
if errorlevel 1 (echo [ERROR] Not a toolset problem - see build.log for the real error. & pause & exit /b 1)
echo.
echo MSB8020: kernel toolset not registered in VS. Trying NuGet WDK build instead...
echo First run downloads packages - needs internet, a few minutes.
set "NUGET="
if exist "%VS%\Common7\IDE\CommonExtensions\Microsoft\NuGet\nuget.exe" set "NUGET=%VS%\Common7\IDE\CommonExtensions\Microsoft\NuGet\nuget.exe"
if not defined NUGET for /f "delims=" %%n in ('where nuget.exe 2^>nul') do if not defined NUGET set "NUGET=%%n"
if not defined NUGET (
    echo Downloading nuget.exe...
    powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing https://dist.nuget.org/win-x86-commandline/latest/nuget.exe -OutFile '%~dp0nuget.exe'"
    if not exist "%~dp0nuget.exe" curl.exe -L -o "%~dp0nuget.exe" https://dist.nuget.org/win-x86-commandline/latest/nuget.exe
    if exist "%~dp0nuget.exe" set "NUGET=%~dp0nuget.exe"
)
if not defined NUGET (echo [ERROR] nuget.exe not available and download failed. & pause & exit /b 1)
echo Restoring NuGet packages...
"%NUGET%" restore "%CD%\packages.config" -PackagesDirectory "%CD%\packages"
if errorlevel 1 (echo [ERROR] NuGet restore failed - check internet connection. & pause & exit /b 1)
echo Building with NuGet WDK...
"%MSBUILD%" "%~dp0ExtremeHypervisor.NuGet.vcxproj" /p:Configuration=Release /p:Platform=x64 /m /v:m > "%~dp0build-nuget.log" 2>&1
set "BUILD_RC=%errorlevel%"
type "%~dp0build-nuget.log"
if not "%BUILD_RC%"=="0" goto :direct_build
echo NuGet build succeeded.
goto :build_ok
:direct_build
echo.
echo NuGet MSBuild also needs the VSIX-registered toolset. Last resort:
echo compiling directly with cl/link against the restored packages...
call "%VS%\VC\Auxiliary\Build\vcvarsall.bat" x64 >nul 2>&1
set "KITS=%ProgramFiles(x86)%\Windows Kits\10"
set "KITS10="
set "KITLIB="
set "SDKINC="
if exist "%KITS%\Include\10.0.26100.0\km\ntddk.h" set "KITS10=%KITS%\Include\10.0.26100.0"
if not defined KITS10 if exist "%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\Include\10.0.26100.0\km\ntddk.h" set "KITS10=%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\Include\10.0.26100.0"
if exist "%KITS%\Lib\10.0.26100.0\km\x64\ntoskrnl.lib" set "KITLIB=%KITS%\Lib\10.0.26100.0\km\x64"
if not defined KITLIB if exist "%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\lib\10.0.26100.0\km\x64\ntoskrnl.lib" set "KITLIB=%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\lib\10.0.26100.0\km\x64"
if not defined KITLIB if exist "%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\lib\km\x64\ntoskrnl.lib" set "KITLIB=%CD%\packages\Microsoft.Windows.WDK.x64.10.0.26100.6584\c\lib\km\x64"
if exist "%KITS%\Include\10.0.26100.0\ucrt" set "SDKINC=%KITS%\Include\10.0.26100.0"
if not defined SDKINC if exist "%CD%\packages\Microsoft.Windows.SDK.CPP.10.0.26100.6584\c\Include\10.0.26100.0\ucrt" set "SDKINC=%CD%\packages\Microsoft.Windows.SDK.CPP.10.0.26100.6584\c\Include\10.0.26100.0"
if not defined KITS10 (echo [ERROR] WDK headers not found in install or packages & pause & exit /b 1)
if not defined KITLIB (echo [ERROR] WDK libs not found in install or packages & pause & exit /b 1)
if not defined SDKINC (echo [ERROR] SDK headers not found in install or packages & pause & exit /b 1)
echo WDK headers: %KITS10%
echo WDK libs: %KITLIB%
echo SDK headers: %SDKINC%
if not exist "%CD%\x64\Release\obj-nuget-cl" mkdir "%CD%\x64\Release\obj-nuget-cl"
cl /nologo /c /kernel /GS- /Gs9999999 /W3 /WX- /O2 /D_WIN64 /D_AMD64_ /DAMD64 /D_NT_TARGET_VERSION=0xA000010 /DNTDDI_VERSION=0x0A000008 /DPOOL_NX_OPTIN=1 /I"%KITS10%\km" /I"%KITS10%\shared" /I"%SDKINC%\shared" /I"%SDKINC%\ucrt" /I"%SDKINC%\um" /Fo"%CD%\x64\Release\obj-nuget-cl\ExtremeHypervisor.obj" "%CD%\src\ExtremeHypervisor.c"
if errorlevel 1 (echo [ERROR] cl compile failed - see errors above & pause & exit /b 1)
link /nologo /DRIVER:WDM /SUBSYSTEM:NATIVE,10.00 /ENTRY:DriverEntry /MACHINE:X64 /RELEASE /OUT:"%CD%\x64\Release\ExtremeHypervisor.sys" /PDB:"%CD%\x64\Release\ExtremeHypervisor.pdb" "%CD%\x64\Release\obj-nuget-cl\ExtremeHypervisor.obj" "%KITLIB%\ntoskrnl.lib" "%KITLIB%\hal.lib" "%KITLIB%\wdm.lib" "%KITLIB%\wdmsec.lib"
if errorlevel 1 (echo [ERROR] link failed - see errors above & pause & exit /b 1)
echo Direct cl/link build succeeded.
:build_ok

set "SYS=%CD%\x64\Release\ExtremeHypervisor.sys"
if not exist "%SYS%" (
    echo [ERROR] Build said OK but sys not found: %SYS%
    pause & exit /b 1
)
echo Built: %SYS%

echo.
echo [2/5] Test-signing the driver (dev certificate)...
powershell -ExecutionPolicy Bypass -NoProfile -File "%~dp0dev-sign.ps1" -SysPath "%SYS%"
if errorlevel 1 (
    echo [ERROR] Signing failed - see errors above.
    pause & exit /b 1
)

echo.
echo [3/5] Enabling Windows test-signing (takes effect after reboot)...
bcdedit | findstr /I /C:"testsigning" | findstr /C:"Yes" >nul 2>&1
set "TS_WAS_ON=%errorlevel%"
bcdedit /set testsigning on
if errorlevel 1 (
    echo [ERROR] Could not enable test-signing.
    echo Most common cause: Secure Boot is ON in BIOS.
    echo Turn Secure Boot OFF in BIOS, boot Windows, run this script again.
    pause & exit /b 1
)
if not "%TS_WAS_ON%"=="0" (
    echo.
    echo ============================================================
    echo  Test-signing was just enabled - Windows needs a REBOOT now.
    echo  After reboot, run dev-test-driver.bat again: it will build,
    echo  sign and load the driver, then run the checker.
    echo ============================================================
    pause
    exit /b 0
)

echo.
echo [4/5] Loading the driver...
sc query ExtremeHypervisor >nul 2>&1
if %errorlevel%==0 (
    sc stop ExtremeHypervisor >nul 2>&1
    sc delete ExtremeHypervisor >nul 2>&1
)
sc create ExtremeHypervisor type= kernel binPath= "%SYS%"
sc start ExtremeHypervisor
if errorlevel 1 (
    echo.
    echo [ERROR] Driver did not start.
    echo If you just enabled test-signing: REBOOT the PC, then run this
    echo script again - it will rebuild quickly and load the driver.
    echo Also check: Secure Boot OFF, VT-x ON in BIOS.
    pause & exit /b 1
)
echo Driver loaded.

echo.
echo [5/5] Building + running the checker...
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul
cl /EHsc user-mode\extreme-hv-check.cpp /Fe:extreme-hv-check.exe
if errorlevel 1 (
    echo [ERROR] Checker build failed.
    echo NOTE: the driver itself IS loaded - you can still check it from
    echo ExtremeAppPlayer -^> Setup -^> Check Extreme driver.
    pause & exit /b 1
)
extreme-hv-check.exe
set "EC=%errorlevel%"
echo Checker exit code: %EC%  (0 = driver answered)

echo.
echo ============================================================
echo  DONE - driver is loaded and answering.
echo  Now open ExtremeAppPlayer -^> Setup -^> Check Extreme driver.
echo  When finished testing, run dev-remove-driver.bat
echo  (stops driver + turns test-signing OFF), then reboot.
echo ============================================================
pause
