"""Unit tests for the UniDec-NativeMS analysis core.

Run with:  python -m pytest tests/ -q   (or python tests/run_all.py)

SEARCH: tests
-------------
No GUI, no instrument files: everything runs on the synthetic frame from
``nativesms.rawio.synthetic``.  Tests encode the acceptance behaviour of
requirements #1-#4 so future changes can be verified mechanically.
"""
