"""Optional bridge to the real UniDec engine (experimental, off by default).

SEARCH: engine-bridge
--------------
UniDec (Marty et al., github.com/michaelmarty/UniDec) ships a pure-Python
Bayesian deconvolution engine on PyPI (``pip install UniDec``).  This module
adapts NativeMS Deconvolution data to that engine so users who want the full
Bayesian treatment can get it without leaving this package:

* :func:`engine_available` -- is the engine importable?
* :func:`deconvolve_with_engine` -- hand the *filtered* peak list (after the
  charge-envelope filter, requirement #1) to UniDec's ``pass_data_in`` and
  run its pipeline.  Only peaks that survived our filters are passed in, so
  UniDec sees the clean native-MS spectrum.

The bridge is deliberately lazy: importing this module never requires UniDec,
and every entry point degrades to ``None`` with an explanation when the
engine is missing.  The default analysis path (analysis/deconv.py) does NOT
depend on this module.
"""

from __future__ import annotations

from typing import List, Optional

try:  # numpy is optional everywhere else; the bridge needs it for hand-off
    import numpy as np
except Exception:  # pragma: no cover
    np = None


def engine_available() -> bool:
    try:
        import unidec  # noqa: F401
        return True
    except Exception:
        return False


def deconvolve_with_engine(peaks_mz: np.ndarray, peaks_int: np.ndarray,
                           **kwargs):
    """Run the UniDec engine on a centroid peak list.

    Parameters
    ----------
    peaks_mz, peaks_int : np.ndarray
        Centroided m/z and intensity of the *filtered* native-MS spectrum
        (e.g. one spectrum slice, or the deconvolution input built by the
        caller).  UniDec accepts (m/z, intensity) text-format data.

    Returns
    -------
    engine or None
        The configured ``unidec.UniDec`` engine instance (its ``.data`` and
        ``.pks`` hold the results), or None when UniDec is not installed.
    """
    if not engine_available():
        print("[engine_bridge] UniDec engine not installed; "
              "pip install UniDec to enable this path.")
        return None
    if np is None:
        raise RuntimeError("the engine bridge needs numpy (pip install numpy)")
    import tempfile, os
    from unidec import engine as ud_engine

    data = np.column_stack([peaks_mz, peaks_int])
    with tempfile.TemporaryDirectory() as td:
        eng = ud_engine.UniDec(ignore_args=True)
        eng.pass_data_in(data, n=1, dirname=td, fname="native_ms.txt", silent=True)
        eng.config.minmz, eng.config.maxmz = "", ""
        # native-MS defaults: wide mass window, conservative smoothing
        try:
            eng.config.smooth_val = kwargs.get("smooth", 10)
            eng.config.mass_min = kwargs.get("mass_min", 5_000)
            eng.config.mass_max = kwargs.get("mass_max", 250_000)
        except Exception:
            pass
        eng.autorun(silent=True)
    return eng
