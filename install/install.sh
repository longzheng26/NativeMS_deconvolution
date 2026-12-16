#!/usr/bin/env bash
# UniDec-NativeMS install helper (Linux/macOS).
#   ./install/install.sh            -> check Python, print status (nothing required)
#   ./install/install.sh --accel    -> + numpy (optional accelerator)
#   ./install/install.sh --gui      -> + PySide6/pyqtgraph (Qt GUI)
#   ./install/install.sh --raw      -> + epyraw + Thermo runtime DLLs (RAW files)
#   ./install/install.sh --all      -> everything above
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

echo "UniDec-NativeMS install helper"
echo "  app root: $(pwd)"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "ERROR: python3 not found. Install Python 3.9+ first."
  exit 1
fi
"$PY" - <<'EOF'
import sys
print(f"  python:   {sys.version.split()[0]} ({sys.executable})")
if sys.version_info < (3, 9):
    print("  WARNING: Python 3.9+ recommended.")
try:
    import tkinter
    print("  tkinter:  OK (GUI available)")
except Exception:
    print("  tkinter:  MISSING -> install your distro's python3-tk package")
try:
    import numpy
    print("  numpy:    present (accelerator active)")
except Exception:
    print("  numpy:    absent (optional; pure-Python mode)")
EOF

WANT_ACCEL=0; WANT_GUI=0; WANT_RAW=0
for arg in "$@"; do
  case "$arg" in
    --accel) WANT_ACCEL=1 ;;
    --gui)   WANT_GUI=1 ;;
    --raw)   WANT_RAW=1 ;;
    --all)   WANT_ACCEL=1; WANT_GUI=1; WANT_RAW=1 ;;
    *) echo "unknown option: $arg"; exit 1 ;;
  esac
done

if [ "$WANT_ACCEL" = 1 ]; then "$PY" -m pip install "numpy>=1.24"; fi
if [ "$WANT_GUI" = 1 ];   then "$PY" -m pip install "PySide6>=6.5" "pyqtgraph>=0.13"; fi
if [ "$WANT_RAW" = 1 ];   then
  "$PY" -m pip install "epyraw>=0.2"
  "$PY" -m epyraw download || "$PY" -c "import epyraw.cli" 2>/dev/null || true
fi

echo
echo "Done.  Run the app:"
echo "  ./install/nativesms demo        (synthetic demo data)"
echo "  ./install/nativesms batch DIR   (process a folder of .raw)"
echo "  python install/run.py --help    (all commands)"
echo "See docs/INSTALL.md; license: ./license"
