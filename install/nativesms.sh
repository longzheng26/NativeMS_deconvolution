#!/usr/bin/env bash
# Zero-install launcher for UniDec-NativeMS (Linux/macOS).
# Usage: ./install/nativesms demo | batch FOLDER | process FILE.raw | config show
# (also runnable from inside install/: ./nativesms ...)
set -euo pipefail
PY="${PYTHON:-python3}"
exec "$PY" "$(dirname "$0")/run.py" "$@"
