"""Lightweight native-MS deconvolution by grid projection (requirement #4).

SEARCH: deconv
--------------
UniDec proper is a Bayesian deconvolution; for the simple, stand-alone native
MS workflow we use a transparent projection instead, which is fast, has no
external executable, and behaves predictably on sparse charge envelopes:

  1. Build a neutral-mass grid from ``mass_min`` to ``mass_max`` in steps of
     ``deconv_grid_da``.
  2. For every charge state z in [min_charge, max_charge] and every grid mass
     M, the expected m/z is ``(M + z*proton) / z``.  Sum the intensity of
     every surviving (charge-filtered, covariance-grouped) peak that falls
     within ``mz_tol_ppm`` of the expected position into that grid cell.
  3. Pick local maxima (prominence >= ``deconv_prominence`` of the maximum)
     and attach the species label / dominant charge of contributing peaks.

The real UniDec engine can be plugged in later via ``nativesms.engine_bridge``
(SEARCH: engine-bridge) without touching this module's interface.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from collections import Counter

from .. import _mathx as mx
from ..constants import PROTON_MASS
from ..config import AppConfig
from .peaks import Peak


@dataclass
class DeconvPeak:
    mass: float
    intensity: float
    charges: List[int] = field(default_factory=list)
    species: int = -1
    peak_indices: List[int] = field(default_factory=list)

    @property
    def dominant_charge(self) -> Optional[int]:
        if not self.charges:
            return None
        counts = Counter(self.charges)
        best = max(counts.items(), key=lambda kv: (kv[1], kv[0]))
        return int(best[0])


def deconvolve(peaks: List[Peak], cfg: AppConfig,
               mass_grid: Optional[list] = None) -> tuple:
    """Project surviving peaks onto a neutral-mass grid.

    Returns (masses, intensities) arrays of the deconvolved spectrum.
    """
    live = [p for p in peaks if p.z is not None and p.mass is not None]
    if mass_grid is None:
        n = int((cfg.mass_max - cfg.mass_min) / cfg.deconv_grid_da) + 1
        mass_grid = [cfg.mass_min + cfg.deconv_grid_da * k for k in range(n)]
    step = float(mass_grid[1] - mass_grid[0]) if len(mass_grid) > 1 else cfg.deconv_grid_da
    m0 = float(mass_grid[0])
    intensities = [0.0] * len(mass_grid)
    contrib: Dict[int, List[int]] = {i: [] for i in range(len(mass_grid))}

    for pi, p in enumerate(live):
        # Project the peak onto its *assigned* charge state only:
        # M = z*(m/z - proton).  Re-projecting onto every z would create a
        # comb of phantom masses at M/z multiples (SEARCH: deconv).
        z = p.z
        # v0.7.0: use the (possibly adduct-corrected) neutral mass when the
        # peak carries one, so adduct series fold onto the apo envelope;
        # otherwise project from m/z at the assigned charge.
        M = p.mass if p.mass is not None else z * (p.mz - PROTON_MASS)
        gi = int(round((M - m0) / step))
        if 0 <= gi < len(mass_grid):
            intensities[gi] += p.intensity / z  # 1/z: comparable per-species scale
            contrib[gi].append(pi)

    return mass_grid, intensities, live, contrib


def pick_deconv_peaks(masses, intensities,
                      live: List[Peak], contrib: Dict[int, List[int]],
                      cfg: AppConfig) -> List[DeconvPeak]:
    """Local maxima of the deconvolved spectrum with species annotation."""
    if not intensities or max(intensities) <= 0:
        return []
    prom = cfg.deconv_prominence * float(max(intensities))
    idx = mx.local_maxima(intensities, prominence=prom)
    out: List[DeconvPeak] = []
    for i in idx:
        members = contrib.get(int(i), [])
        species_vals = [live[m].species for m in members if live[m].species >= 0]
        dp = DeconvPeak(
            mass=float(masses[i]),
            intensity=float(intensities[i]),
            charges=sorted({live[m].z for m in members if live[m].z is not None}),
            species=(Counter(species_vals).most_common(1)[0][0]
                     if species_vals else -1),
            peak_indices=members,
        )
        out.append(dp)
    out.sort(key=lambda d: -d.intensity)
    return out
