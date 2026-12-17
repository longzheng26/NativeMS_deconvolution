#!/usr/bin/env bash
# NativeMS Deconvolution -- clickable launcher (Linux/macOS).
#
# Double-click this file (or run it in a terminal) to open the GUI.
# Pass arguments to use command-line mode instead, e.g.:
#     ./run_linux.sh batch /data/runs
#     ./run_linux.sh process run1.raw
#     ./run_linux.sh config show
# Needs nothing installed: stock Python 3.9+ (SEARCH: launcher).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "ERROR: python3 not found. Install Python 3.9+ first."
  exit 1
fi
if [ "$#" -eq 0 ]; then
  exec "$PY" install/run.py ui
fi
exec "$PY" install/run.py "$@"
