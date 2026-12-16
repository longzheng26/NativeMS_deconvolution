"""Thermo Fisher RAW backend built on ``epyraw`` (RawFileReader wrapper).

SEARCH: raw-backend
-------------------
Works on Windows, Linux and macOS (Linux/macOS need Mono or .NET 8 plus the
RawFileReader runtime DLLs; run ``epyraw download`` once after pip install).

The backend streams centroid spectra into a :class:`~nativesms.rawio.base.SpectrumFrame`.
Scans can be strided (``scan_stride``) for fast overviews of long gradients.
If ``epyraw`` is not installed, :func:`load_raw` raises with install hints --
the GUI catches this and offers the synthetic demo instead.
"""

from __future__ import annotations

import os
from typing import Optional

from .base import SpectrumFrame


def _ensure_bundled_runtime() -> None:
    """When frozen (PyInstaller), point epyraw at bundled RawFileReader DLLs.

    SEARCH: raw-backend
    UniDec's distributed app bundles Thermo's runtime DLLs inside the
    executable.  We cannot commit proprietary binaries to a source repo, so
    the packaging build injects them (packaging/nativesms.spec collects them
    into ``thermo_runtimes/``) and this hook re-exports
    ``EPYRAW_RUNTIME_PATH`` at runtime.  No-op in source mode.
    """
    import sys as _sys
    if not getattr(_sys, "frozen", False):
        return
    bases = [getattr(_sys, "_MEIPASS", ""),
             _os.path.dirname(_sys.executable)]
    for base in bases:
        if not base:
            continue
        cand = _os.path.join(base, "thermo_runtimes")
        if _os.path.isdir(cand):
            _os.environ.setdefault("EPYRAW_RUNTIME_PATH", cand)
            return


def epyraw_available() -> bool:
    try:
        import epyraw  # noqa: F401
        return True
    except Exception:
        return False


def load_raw(path: str, scan_stride: int = 1, max_scans: Optional[int] = None) -> SpectrumFrame:
    """Read a Thermo .raw file into a SpectrumFrame (centroided MS1 scans)."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    _ensure_bundled_runtime()
    try:
        from epyraw import RawFile, Device
    except Exception as exc:
        raise ImportError(
            "epyraw is required to read Thermo RAW files.\n"
            "  pip install epyraw && epyraw download\n"
            "(Linux/macOS also need mono-runtime or .NET 8.)\n"
            f"Original error: {exc}"
        ) from exc

    times = []
    spectra = []
    with RawFile(str(path)) as rf:
        rf.select_instrument(Device.MS, 1)
        rh = rf.run_header
        first, last = int(rh.first_spectrum), int(rh.last_spectrum)
        for n in range(first, last + 1, max(1, int(scan_stride))):
            try:
                sp = rf.get_spectrum(n, centroid=True)
            except Exception:
                continue  # skip unreadable scans rather than abort the run
            if sp is None or sp.num_peaks == 0:
                continue
            try:
                rt = float(rf.retention_time_from_scan_number(n))
            except Exception:
                rt = float(n)
            # plain lists: the core is numpy-optional (SEARCH: numpy-optional)
            times.append(rt)
            spectra.append(([float(v) for v in sp.masses],
                            [float(v) for v in sp.intensities]))
            if max_scans and len(spectra) >= max_scans:
                break

    frame = SpectrumFrame(
        path=str(path),
        times=[float(t) for t in times],
        spectra=spectra,
        backend="epyraw/thermo-raw",
        meta={"first_scan": first, "last_scan": last},
    )
    return frame
