@echo off
REM NativeMS Deconvolution -- clickable launcher (Windows).
REM
REM Double-click this file to open the GUI.
REM Or pass arguments for command-line mode, e.g.:
REM     run_windows.bat batch C:\data\runs
REM     run_windows.bat process run1.raw
REM     run_windows.bat config show
REM Needs nothing installed: stock Python 3.9+ (SEARCH: launcher).
setlocal
cd /d "%~dp0"
set PY=python
where python >nul 2>nul
if errorlevel 1 set PY=py
where %PY% >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python not found. Install Python 3.9+ from python.org
  echo        and tick "Add to PATH" during installation.
  pause
  exit /b 1
)
if "%~1"=="" (
  %PY% install\run.py ui
) else (
  %PY% install\run.py %*
)
if errorlevel 1 pause
