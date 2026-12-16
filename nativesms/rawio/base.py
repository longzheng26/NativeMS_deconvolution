"""In-memory LC-MS data model shared by every backend.

SEARCH: spectrumframe
---------------------
The single data structure the whole analysis chain works on, stored as
**plain Python lists** so the core runs on a stock interpreter with no
third-party packages (numpy-optional policy, SEARCH: numpy-optional):

* ``times``   -- list[float], retention time in minutes, one per scan;
* ``spectra`` -- list of ``(mz_list, int_list)`` per scan.

The constructor normalises numpy inputs (arrays from the epyraw backend or
from tests) into plain lists, so backends and tests keep their convenient
array syntax while the analysis stays numpy-free.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .. import _mathx as mx

try:
    import numpy as _np
except Exception:  # pragma: no cover
    _np = None


def _normalize_spectrum(s):
    """Normalise a scan to ``(array('d') m/z, array('f') intensity)``.

    Accepted input forms (documented convention):

    * numpy 2-D array ``[:, 0]=m/z, [:, 1]=intensity`` (backends/tests);
    * **tuple** ``(mz_sequence, intensity_sequence)``;
    * **list** of ``(mz, intensity)`` pairs.

    Storage is ``array.array`` rather than Python lists (SEARCH: memory):
    a list of floats costs ~32 bytes per value (object header + pointer),
    ``array('d')``/``array('f')`` cost 8/4 bytes.  On a real run (10k scans
    x 5k points) that is the difference between gigabytes and a few hundred
    MB.  Arrays are sequences, so every existing loop (zip, bisect, min,
    max, sum, slicing) keeps working unchanged.
    """
    if _np is not None and isinstance(s, _np.ndarray):
        if s.size == 0:
            return (array("d"), array("f"))
        return (array("d", s[:, 0].astype(float).tolist()),
                array("f", s[:, 1].astype(float).tolist()))
    if isinstance(s, tuple):
        mzs, ints = s[0], s[1]
    else:
        mzs = [p[0] for p in s]
        ints = [p[1] for p in s]
    if isinstance(mzs, array):
        a_mz = mzs if mzs.typecode == "d" else array("d", mzs)
        a_int = ints if isinstance(ints, array) and ints.typecode == "f" \
            else array("f", ints)
        return (a_mz, a_int)
    return (array("d", (float(v) for v in mzs)),
            array("f", (float(v) for v in ints)))


@dataclass
class SpectrumFrame:
    path: str = "<synthetic>"
    times: List[float] = field(default_factory=list)
    # per scan: (array('d') m/z, array('f') intensity)  -- see SEARCH: memory
    spectra: List[Tuple[array, array]] = field(default_factory=list)
    backend: str = "unknown"
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.times = [float(t) for t in self.times]
        self.spectra = [_normalize_spectrum(s) for s in self.spectra]

    # ---------------- basic queries ----------------
    def __len__(self) -> int:
        return len(self.spectra)

    def mz_range(self) -> Tuple[float, float]:
        lo, hi = float("inf"), float("-inf")
        for mzs, _ in self.spectra:
            if mzs:
                lo = min(lo, min(mzs))
                hi = max(hi, max(mzs))
        return (lo, hi) if lo <= hi else (0.0, 0.0)

    def tic(self) -> List[float]:
        """Total ion current per scan."""
        return [sum(ints) for _, ints in self.spectra]

    def bpc(self) -> List[float]:
        """Base peak intensity per scan."""
        return [max(ints) if ints else 0.0 for _, ints in self.spectra]

    # ---------------- slicing ----------------
    def slice_time(self, t0: float, t1: float) -> "SpectrumFrame":
        """Copy restricted to retention time [t0, t1] minutes (req #5)."""
        a, b = min(t0, t1), max(t0, t1)
        idx = [i for i, t in enumerate(self.times) if a <= t <= b]
        out = SpectrumFrame(
            path=self.path,
            times=[self.times[i] for i in idx],
            spectra=[self.spectra[i] for i in idx],
            backend=self.backend,
            meta=dict(self.meta),
        )
        out.meta["sliced_from"] = (float(t0), float(t1))
        return out

    def xic(self, mz_center: float, tol_ppm: float = 60.0):
        """Extracted-ion chromatogram (times, summed intensities)."""
        tol = abs(mz_center) * tol_ppm * 1e-6
        vals = []
        for mzs, ints in self.spectra:
            s = 0.0
            for mz, it in zip(mzs, ints):
                if abs(mz - mz_center) <= tol:
                    s += it
            vals.append(s)
        return list(self.times), vals

    def intensity_at(self, mz_center: float, rt: float,
                     tol_ppm: float = 200.0) -> float:
        if not self.times:
            return 0.0
        i = min(range(len(self.times)),
                key=lambda k: abs(self.times[k] - rt))
        mzs, ints = self.spectra[i]
        tol = abs(mz_center) * tol_ppm * 1e-6
        return sum(it for mz, it in zip(mzs, ints)
                   if abs(mz - mz_center) <= tol)
