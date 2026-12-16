@echo off
REM Zero-install launcher for UniDec-NativeMS (Windows).
REM Usage: nativesms.bat demo | batch FOLDER | process FILE.raw | config show
setlocal
where python >nul 2>nul
if errorlevel 1 (
  echo UniDec-NativeMS: Python 3 not found on PATH.
  echo Install Python 3.9+ from https://www.python.org/downloads/ ^(tick "Add to PATH"^).
  exit /b 3
)
python "%~dp0run.py" %*
exit /b %ERRORLEVEL%
