#!/usr/bin/env bash
# Build a standalone UniDec-NativeMS executable on Linux.
# Usage: bash packaging/build_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m pip install --upgrade pyinstaller
# Optional extras get BUNDLED if present at build time (self-contained ship):
#   pip install numpy            -> accelerator included
#   pip install PySide6 pyqtgraph-> Qt GUI included
#   pip install epyraw && epyraw download -> Thermo RAW runtime DLLs included
python3 -m PyInstaller packaging/nativesms.spec --noconfirm
echo
if [ -x dist/nativesms ]; then
  echo "Verifying the self-contained bundle:"
  ./dist/nativesms --selftest || echo "SELFTEST FAILED"
fi
echo
 echo "Built: dist/nativesms  (own Python + dependencies, no install needed)"
 echo "Thermo RAW: build after 'epyraw download' to bundle the runtime DLLs,"
 echo "or drop a thermo_runtimes/ folder next to the executable."
