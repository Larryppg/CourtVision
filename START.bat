@echo off
setlocal
pushd "%~dp0" || exit /b 1
where.exe node.exe >nul 2>&1
if errorlevel 1 goto missing_node
node.exe "src\scripts\windows-launcher.mjs" start
set "result=%errorlevel%"
goto finish

:missing_node
echo CourtVision requires Node.js 20.19+ on the 20.x series or Node.js 22.12+.
echo Install Node.js with npm and open START.bat again. See README.md.
set "result=1"

:finish
popd
if not "%result%"=="0" if /i not "%~1"=="--no-pause" pause
exit /b %result%
