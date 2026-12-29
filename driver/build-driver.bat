@echo off
setlocal
cd /d "%~dp0"
echo ============================================================
echo  ExtremeHypervisor M0 probe driver - build helper
echo  Requirements: Visual Studio 2022 + Windows Driver Kit (WDK)
echo  https://learn.microsoft.com/windows-hardware/drivers/download-the-wdk
echo ============================================================
echo.
echo Option A (recommended): open src\ExtremeHypervisor.c in a new
echo   "Empty Project" (Kernel Mode Driver, WDM, x64) in Visual Studio,
echo   add ExtremeHypervisor.c, then Build Solution.
echo.
echo Option B: if the WDK MSBuild props are installed, run:
echo   msbuild src\ExtremeHypervisor.c /t:ClCompile /p:Configuration=Release /p:Platform=x64
echo   (a full .vcxproj is intentionally not shipped: WDK project files
echo    vary per VS/WDK version and break silently - the VS route above
echo    generates a correct one for YOUR toolchain in 2 minutes.)
echo.
echo Loading for development (NOT for production machines):
echo   1. Generate a test cert and sign the .sys (VS does this for you
echo      in a Driver project with "Test Sign" enabled).
echo   2. Admin prompt:  bcdedit /set testsigning on   ^& reboot
echo   3. sc create ExtremeHypervisor type=kernel binPath= ^"%CD%\x64\Release\ExtremeHypervisor.sys^"
echo      sc start ExtremeHypervisor
echo   4. Run extreme-hv-check.exe (built by CI) or the app ^> Setup ^> Check driver.
echo   5. Stop/remove: sc stop ExtremeHypervisor ^& sc delete ExtremeHypervisor
echo      then     bcdedit /set testsigning off ^& reboot when done.
echo.
echo Production Windows 11 will NOT load test-signed drivers without
echo test-signing mode. End-user shipping needs an EV code-signing
echo certificate + WHQL attestation - see driver\README.md.
pause
