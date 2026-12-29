@echo off
setlocal
cd /d "%~dp0..\.."
echo [1/3] Installing build dependencies...
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt || goto :err

echo [2/3] Building ExtremeAppPlayer.exe (PyInstaller)...
python -m PyInstaller ExtremeAppPlayer.spec --noconfirm || goto :err

echo [3/3] Building installer (Inno Setup)...
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  echo Inno Setup 6 not found. Install it from https://jrsoftware.org/isdl.php then re-run.
  echo Portable build is ready in dist\ExtremeAppPlayer\
  goto :eof
)
"%ISCC%" packaging\windows\ExtremeAppPlayer.iss || goto :err
echo.
echo DONE: Output\ExtremeAppPlayer-Setup.exe
goto :eof

:err
echo.
echo BUILD FAILED - see errors above.
exit /b 1
