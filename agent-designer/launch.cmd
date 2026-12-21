@echo off
setlocal
set "PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%PYTHON%" (
  "%PYTHON%" "%~dp0app.py"
) else (
  py -3 "%~dp0app.py"
)
if errorlevel 1 pause
