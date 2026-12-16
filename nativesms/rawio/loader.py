"""Backend selection and folder discovery.

SEARCH: loader
--------------
``discover_raw_files`` implements the *folder batch* behaviour (requirement
#5): scan a directory for ``*.raw`` (case-insensitive, non-recursive by
default) and hand each file to :func:`load_data`.  :func:`load_data` picks
the backend by extension; only Thermo RAW is in scope (requirement #6).
"""

from __future__ import annotations

import os
from typing import List, Optional

from .. import _mathx as mx
from .base import SpectrumFrame
from .synthetic import make_synthetic_frame

RAW_EXTENSIONS = (".raw",)


def discover_raw_files(folder: str, recursive: bool = False) -> List[str]:
    if not os.path.isdir(folder):
        raise NotADirectoryError(folder)
    found: List[str] = []
    if recursive:
        for root, _dirs, files in os.walk(folder):
            found += [os.path.join(root, f) for f in files
                      if f.lower().endswith(RAW_EXTENSIONS)]
    else:
        found = [os.path.join(folder, f) for f in sorted(os.listdir(folder))
                 if f.lower().endswith(RAW_EXTENSIONS)
                 and os.path.isfile(os.path.join(folder, f))]
    return sorted(found)


def average_spectra(spectra, times, window: int, bin_da: float = 0.02):
    """Average every ``window`` consecutive scans into one binned spectrum.

    SEARCH: raw-backend (memory)
    UniDec's RAW path offers the same idea (``raw_process(..., binsize)``):
    consecutive scans are combined so a long gradient costs a fraction of
    the memory.  Intensities are binned onto a shared ``bin_da`` grid and
    averaged; the resulting frame feeds the identical analysis chain.
    Pure Python (SEARCH: numpy-optional): dict binning.
    """
    import math as _m
    if window <= 1 or not spectra:
        return list(times), spectra
    out_s = []
    out_t = []
    for start in range(0, len(spectra), window):
        grp = [g for g in spectra[start:start + window] if g[0]]
        if not grp:
            continue
        acc = {}
        for g in grp:
            for mz, it in zip(g[0], g[1]):
                k = int(_m.floor(mz / bin_da))
                acc[k] = acc.get(k, 0.0) + it
        n = len(grp)
        keys = sorted(acc)
        out_s.append(([k * bin_da for k in keys],
                      [acc[k] / n for k in keys]))
        out_t.append(float(times[min(start, len(times) - 1)]))
    return out_t, out_s


def load_data(path: Optional[str] = None, synthetic: bool = False,
              scan_stride: int = 1, scan_averaging: int = 1) -> SpectrumFrame:
    """Load data from *path* (Thermo RAW) or generate synthetic data.

    Memory handling (SEARCH: raw-backend): frames are stored as float32 and
    optionally scan-averaged (UniDec ``binsize`` analogue) -- the analysis
    chain is unchanged, data is never limited or dropped.
    """
    if synthetic or path is None:
        frame = make_synthetic_frame()
    else:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".raw":
            from .epyraw_backend import load_raw
            frame = load_raw(path, scan_stride=scan_stride)
        else:
            raise ValueError(
                f"Unsupported file type '{ext}'. UniDec-NativeMS supports "
                "only Thermo Fisher .raw files (and the built-in synthetic "
                "demo data). See IMPLEMENTATION_LOG.md, SEARCH: scope, for "
                "how to add backends."
            )
    if scan_averaging and scan_averaging > 1:
        frame.times, frame.spectra = average_spectra(
            frame.spectra, frame.times, scan_averaging)
    # Intensities are stored float32 and m/z float64 by SpectrumFrame
    # itself (SEARCH: memory) -- no separate down-cast step is needed.
    return frame
