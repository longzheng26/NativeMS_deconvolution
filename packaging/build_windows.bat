@echo off
REM Build a standalone UniDec-NativeMS executable on Windows.
REM Usage: packaging\build_windows.bat
cd /d "%~dp0.."
python -m pip install --upgrade pyinstaller
REM Optional extras get BUNDLED if present at build time:
REM   pip install numpy             -> accelerator included
REM   pip install PySide6 pyqtgraph -> Qt GUI included
REM   pip install epyraw && epyraw download -> Thermo RAW DLLs included
python -m PyInstaller packaging\nativesms.spec --noconfirm
echo.
if exist dist\nativesms.exe (
  echo Verifying the self-contained bundle:
  dist\nativesms.exe --selftest
)
echo Built: dist\nativesms.exe  (own Python + dependencies, no install needed)
echo Thermo RAW: build after 'epyraw download' to bundle the runtime DLLs,
echo or drop a thermo_runtimes folder next to the executable.
