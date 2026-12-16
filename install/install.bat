@echo off
REM UniDec-NativeMS install helper (Windows).
REM   install\install.bat            -> check Python, print status (nothing required)
REM   install\install.bat --accel    -> + numpy (optional accelerator)
REM   install\install.bat --gui      -> + PySide6/pyqtgraph (Qt GUI)
REM   install\install.bat --raw      -> + epyraw + Thermo runtime DLLs (RAW files)
REM   install\install.bat --all      -> everything above
setlocal
cd /d "%~dp0.."
set PY=python
where python >nul 2>nul || set PY=py
echo UniDec-NativeMS install helper
echo   app root: %CD%
where %PY% >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python not found. Install Python 3.9+ from python.org
  echo        (tick "Add to PATH" during install).
  exit /b 1
)
%PY% -c "import sys; print('  python:  ', sys.version.split()[0]); import tkinter; print('  tkinter:  OK') 2>nul || echo   tkinter:  MISSING (reinstall Python with tcl/tk included)"
set ACCEL=0
set GUI=0
set RAW=0
:parse
if "%~1"=="" goto endparse
if "%~1"=="--accel" set ACCEL=1
if "%~1"=="--gui" set GUI=1
if "%~1"=="--raw" set RAW=1
if "%~1"=="--all" (set ACCEL=1 & set GUI=1 & set RAW=1)
shift
goto parse
:endparse
if "%ACCEL%"=="1" %PY% -m pip install "numpy>=1.24"
if "%GUI%"=="1" %PY% -m pip install "PySide6>=6.5" "pyqtgraph>=0.13"
if "%RAW%"=="1" (
  %PY% -m pip install "epyraw>=0.2"
  %PY% -m epyraw download
)
echo.
echo Done.  Run the app:
echo   nativesms.bat demo        (synthetic demo data)
echo   nativesms.bat batch DIR   (process a folder of .raw)
echo   python install\run.py --help
echo See docs\INSTALL.md; license: license
