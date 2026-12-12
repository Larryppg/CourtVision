@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not defined COURTVISION_PYTHON if exist ".venv\Scripts\python.exe" set "COURTVISION_PYTHON=.venv\Scripts\python.exe"
if not defined COURTVISION_PYTHON set "COURTVISION_PYTHON=python"
set "DEMO_FLAGS="
if /i "%~1"=="--no-browser" set "DEMO_FLAGS=--no-browser"
if exist "package.json" (
  call npm.cmd run build
  if errorlevel 1 goto failed
)
"%COURTVISION_PYTHON%" -m src.scripts.showcase_server %DEMO_FLAGS%
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo Check the Python dependencies in src\apps\server\requirements.txt and port 5360.
popd
if not defined DEMO_FLAGS pause
exit /b 1
