#!/usr/bin/env python3
"""Zero-install launcher for UniDec-NativeMS.

SEARCH: launcher
----------------
Run the package directly from a checkout -- no ``pip install`` step::

    python run.py demo              # GUI (Qt if present, else tkinter)
    python run.py batch /data/runs  # folder batch processing
    python run.py process run.raw
    python run.py config show

NOTHING is installed automatically and NOTHING is required beyond a stock
Python 3.9+: the analysis core, GUI (tkinter fallback), outputs and tests
are pure standard library (SEARCH: numpy-optional).  numpy is an optional
accelerator: when importable it is used for the float32 storage path and
the UniDec bridge; when absent the package runs in pure-Python mode (a
notice is printed once, no install is attempted).

Optional extras and their fallbacks:

  * numpy   -> pure-Python core (slower on very large runs)
  * PySide6 + pyqtgraph -> recommended GUI; missing -> stdlib tkinter GUI
  * scipy   -> not needed at all (internal implementations)
  * epyraw  -> Thermo RAW reading; missing -> clear message
  * platformdirs -> config-dir fallback built in
"""

import os
import sys

# run.py lives in install/; the app root is its parent (SEARCH: layout)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _have(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except ImportError:
        return False


def main(argv=None) -> int:
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    if not _have("numpy") and "--quiet" not in (argv or []):
        print("[run] numpy not found: running in pure-Python mode (no "
              "install attempted).  For faster processing of very large "
              "runs:  python -m pip install numpy  (optional).")
    from nativesms.cli import main as cli_main
    return cli_main(argv)


if __name__ == "__main__":
    sys.exit(main())
