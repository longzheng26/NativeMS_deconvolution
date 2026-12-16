"""Charge-envelope aggregation shared by the GUI and the reporting package.

SEARCH: gui-tk-env
------------------
Moved out of ``ui/tk_app.py`` so head-less consumers (the PNG renderer in
``reporting/png.py``, batch runs) never need to import tkinter.
"""

from __future__ import annotations


def build_envelope(peaks, species):
    """Aggregate one species' peaks into a charge envelope.

    Parameters
    ----------
    peaks : iterable of objects with ``.species, .z, .mz, .intensity``
    species : int

    Returns
    -------
    dict {z: {"inten": float, "mz": float, "n": int}} where ``mz`` is the
    intensity-weighted representative m/z of that charge state.  Pure
    function -- tested head-less in tests/test_tk_gui.py.
    """
    env: dict = {}
    for p in peaks:
        if getattr(p, "species", -1) != species or p.z is None:
            continue
        e = env.setdefault(p.z, {"inten": 0.0, "mz_w": 0.0, "n": 0})
        e["inten"] += p.intensity
        e["mz_w"] += p.mz * p.intensity
        e["n"] += 1
    out = {}
    for z, e in env.items():
        out[z] = {"inten": e["inten"],
                  "mz": e["mz_w"] / e["inten"] if e["inten"] else 0.0,
                  "n": e["n"]}
    return out
