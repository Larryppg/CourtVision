@echo off
setlocal
pushd "%~dp0" || exit /b 1
node.exe "src\scripts\windows-launcher.mjs" stop
set "result=%errorlevel%"
popd
if not "%result%"=="0" if /i not "%~1"=="--no-pause" pause
exit /b %result%
