@echo off
setlocal
set "PYTHON=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%PYTHON%" (
  "%PYTHON%" "%~dp0studio_cli.py" %*
) else (
  py -3 "%~dp0studio_cli.py" %*
)
exit /b %errorlevel%
