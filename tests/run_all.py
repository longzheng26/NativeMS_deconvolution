"""Minimal test runner for environments without pytest.

Usage:  python tests/run_all.py
Imports every test_* function from the tests package and runs it.
"""

import importlib
import pkgutil
import sys
import traceback
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import tests  # noqa: E402


def main():
    passed = failed = 0
    for mod_info in pkgutil.iter_modules(tests.__path__):
        if not mod_info.name.startswith("test_"):
            continue
        mod = importlib.import_module(f"tests.{mod_info.name}")
        for name in sorted(dir(mod)):
            if not name.startswith("test_"):
                continue
            fn = getattr(mod, name)
            if not callable(fn):
                continue
            try:
                fn()
                passed += 1
                print(f"PASS {mod_info.name}.{name}")
            except Exception:
                failed += 1
                print(f"FAIL {mod_info.name}.{name}")
                traceback.print_exc()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
