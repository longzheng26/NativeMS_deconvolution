"""Package entry point: ``python -m nativesms ...`` and frozen bundles.

SEARCH: launcher
Frozen (PyInstaller) executables run this file as a top-level script with no
package context, so the import must be absolute (works for ``-m nativesms``
*and* for the self-contained bundle).
"""

import sys

try:
    from nativesms.cli import main
except ImportError:  # pragma: no cover - frozen bundle fallback
    from cli import main

if __name__ == "__main__":
    sys.exit(main())
