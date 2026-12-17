"""Thermo Fisher RAW backend built on ``epyraw`` (RawFileReader wrapper).

SEARCH: raw-backend
-------------------
Works on Windows, Linux and macOS.  The backend ships with a **vendored**
everything-stack (SEARCH: raw-vendor): ``epyraw`` itself, its Python.NET /
clr_loader dependencies, a private .NET 8 runtime and Thermo's RawFileReader
DLLs all live inside the repository under ``vendor/``.  Nothing has to be
pip-installed and no ``epyraw download`` step is needed --
:func:`_ensure_vendored_raw_stack` wires it all up on first use.

A system-wide installation (``pip install epyraw`` + a system .NET/mono
runtime) is still honoured and takes precedence over the vendored copy.

The backend streams centroid spectra into a :class:`~nativesms.rawio.base.SpectrumFrame`.
Scans can be strided (``scan_stride``) for fast overviews of long gradients.
If no RAW stack can be found at all, :func:`load_raw` raises with install
hints -- the GUI catches this and offers the synthetic demo instead.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

from .base import SpectrumFrame

# repository root = parent of the ``nativesms`` package directory
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Where the vendored RAW stack may live, in priority order.  ``vendor/`` is
# the shipped-in-repo location; ``.libs/`` and ``thermo_runtimes/`` next to
# the package cover frozen (PyInstaller) bundles built by packaging/.
_LIB_CANDIDATES = (
    os.path.join(_ROOT, "vendor", "libs"),
    os.path.join(_ROOT, ".libs"),
)
_DOTNET_CANDIDATES = (
    os.path.join(_ROOT, "vendor", "dotnet"),
)
_THERMO_CANDIDATES = (
    os.path.join(_ROOT, "vendor", "thermo_runtimes", "net8old"),
    os.path.join(_ROOT, ".epyraw", "runtimes", "net8old"),
    os.path.join(_ROOT, "thermo_runtimes"),          # frozen bundles
    os.path.join(os.path.expanduser("~"), ".epyraw", "runtimes", "net8old"),
)


def _looks_like_thermo_runtime(d: str) -> bool:
    return os.path.isfile(os.path.join(
        d, "ThermoFisher.CommonCore.RawFileReader.dll"))


def _ensure_vendored_raw_stack() -> None:
    """Make the vendored epyraw/.NET/Thermo stack importable, if present.

    SEARCH: raw-vendor
    Must run BEFORE ``import epyraw`` / ``import clr``: pythonnet resolves
    the runtime and DOTNET_ROOT once, at first import, so every env var has
    to be in place beforehand.  Everything uses ``setdefault`` / existence
    checks, so a user-installed epyraw or system .NET always wins.

    Notes:
    * ``DOTNET_ROOT`` is pointed at the bundled .NET 8 runtime when no
      system-wide one is configured.
    * ``DOTNET_GCHeapHardLimit`` caps the CoreCLR heap reservation.  Some
      hosts (containers, VMs, WSL) put a hard ``ulimit -v`` on virtual
      memory; CoreCLR's default reservation then fails with
      ``0x8007000E (E_OUTOFMEMORY)`` before any managed code runs.  The
      cap is far above anything RawFileReader needs (spectra stream through
      small buffers), so this only trades unreachable headroom for
      reliability.
    * ``EPYRAW_RUNTIME_PATH`` points epyraw at Thermo's RawFileReader DLLs
      (also used by the frozen-bundle path in ``packaging/nativesms.spec``).
    """
    # 1) vendored Python packages (epyraw, pythonnet, clr_loader, cffi, ...)
    try:
        import epyraw  # noqa: F401
    except ImportError:
        for lib in _LIB_CANDIDATES:
            if os.path.isdir(os.path.join(lib, "epyraw")):
                if lib not in sys.path:
                    sys.path.append(lib)  # append: real site-packages wins
                break

    # 2) .NET runtime for pythonnet (system locations already probed by
    #    epyraw/clr_loader itself; we only add the bundled one)
    if not os.environ.get("DOTNET_ROOT"):
        for d in _DOTNET_CANDIDATES:
            if os.path.isfile(os.path.join(d, "dotnet")) or \
               os.path.isfile(os.path.join(d, "host", "fxr")):
                os.environ["DOTNET_ROOT"] = d
                break

    # 3) GC heap reservation cap (see docstring; harmless elsewhere)
    os.environ.setdefault("DOTNET_GCHeapHardLimit", "80000000")  # 2 GiB, hex

    # 4) Thermo RawFileReader DLLs
    if not os.environ.get("EPYRAW_RUNTIME_PATH"):
        for d in _THERMO_CANDIDATES:
            if _looks_like_thermo_runtime(d):
                os.environ["EPYRAW_RUNTIME_PATH"] = d
                return


def _ensure_bundled_runtime() -> None:
    """When frozen (PyInstaller), point epyraw at bundled RawFileReader DLLs.

    SEARCH: raw-backend
    UniDec's distributed app bundles Thermo's runtime DLLs inside the
    executable.  We cannot commit proprietary binaries to a source repo, so
    the packaging build injects them (packaging/nativesms.spec collects them
    into ``thermo_runtimes/``) and this hook re-exports
    ``EPYRAW_RUNTIME_PATH`` at runtime.  No-op in source mode.
    """
    if not getattr(sys, "frozen", False):
        return
    bases = [getattr(sys, "_MEIPASS", ""), os.path.dirname(sys.executable)]
    for base in bases:
        if not base:
            continue
        cand = os.path.join(base, "thermo_runtimes")
        if os.path.isdir(cand):
            os.environ.setdefault("EPYRAW_RUNTIME_PATH", cand)
            return


def epyraw_available() -> bool:
    _ensure_vendored_raw_stack()
    try:
        import epyraw  # noqa: F401
        return True
    except Exception:
        return False


def load_raw(path: str, scan_stride: int = 1, max_scans: Optional[int] = None) -> SpectrumFrame:
    """Read a Thermo .raw file into a SpectrumFrame (centroided MS1 scans)."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    _ensure_vendored_raw_stack()
    _ensure_bundled_runtime()
    try:
        from epyraw import RawFile, Device
    except Exception as exc:
        raise ImportError(
            "epyraw is required to read Thermo RAW files, and the vendored "
            "copy in vendor/ could not be imported.\n"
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
