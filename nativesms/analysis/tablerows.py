"""Table grouping helper shared by the GUI and the reporting package.

SEARCH: gui-tk-table
--------------------
Moved out of ``ui/tk_app.py`` so head-less consumers (batch CLI, the Excel
/HTML report) do not need to import tkinter.  :func:`build_mass_table_rows`
groups charge-filtered peaks by their deconvolved mass: one dict per
deconvolved peak with the member peaks' RT range, charge-state range, peak
count and summed intensity.
"""

from __future__ import annotations

from typing import Dict, List


def build_mass_table_rows(deconv_peaks, live_peaks) -> List[Dict]:
    """Group peaks by deconvolved mass (pure; unit-tested head-less)."""
    rows = []
    for dp in deconv_peaks:
        members = [live_peaks[i] for i in dp.peak_indices
                   if 0 <= i < len(live_peaks)]
        if not members:
            continue
        rts = [p.rt for p in members]
        zs = [p.z for p in members if p.z is not None]
        rows.append({
            "mass": float(dp.mass),
            "rt0": min(rts), "rt1": max(rts),
            "z0": min(zs) if zs else None,
            "z1": max(zs) if zs else None,
            "n": len(members),
            "n_adduct": sum(1 for p in members
                            if getattr(p, "adduct", "")),
            "inten": float(sum(p.intensity for p in members)),
            "species": int(getattr(dp, "species", -1)),
        })
    return rows
