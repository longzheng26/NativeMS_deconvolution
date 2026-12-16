"""Synthetic native-MS data generator (demo + tests, no instrument needed).

SEARCH: synthetic-data
----------------------
Generates a plausible LC-MS native run:

* three protein charge envelopes (45k, 78k, 120k Da) eluting at 6/10/14 min
  with Gaussian LC peaks, resolved 13C isotopologue multiplets (the
  evidence charge estimation consumes) and a bell-shaped charge-state
  intensity weight (typical native-MS appearance);
* one *artifact*: a series of singly-charged detergent/polymer-like ions
  (z = 1) that the min-charge filter (requirement #1) removes;
* Gaussian baseline noise so the SNR threshold (requirement #2) is
  exercised.

Pure standard library (SEARCH: numpy-optional): ``random.Random(seed)`` is
deterministic across platforms, so tests and demos are reproducible.
Spectra are stored in the internal ``(mz_list, int_list)`` form.
"""

from __future__ import annotations

import math
import random

from ..constants import C13_SPACING, PROTON_MASS
from .base import SpectrumFrame

# (mass Da, rt_min, sigma_min, z_lo, z_hi, rel_intensity)
_SPECIES = [
    (45_000.0, 6.0, 1.2, 12, 24, 1.0),
    (78_000.0, 10.0, 1.5, 20, 38, 0.7),
    (120_000.0, 14.0, 1.8, 30, 50, 0.35),
]
_ARTIFACT_MZ = [842.0, 886.0, 930.0, 974.0]  # z=1 contaminant series, RT ~8

# Resolved 13C isotopologue intensities relative to the monoisotopic peak.
_ISOTOPE_REL = [1.0, 0.55, 0.25, 0.10]


def make_synthetic_frame(seed: int = 0, n_scans: int = 700, t_max: float = 20.0,
                         noise_rel: float = 0.006) -> SpectrumFrame:
    rng = random.Random(seed)
    times = [0.5 + (t_max - 0.5) * k / max(1, n_scans - 1)
             for k in range(n_scans)]
    base_scale = 5.0e5
    spectra = []
    for t in times:
        pts = []
        for mass, rt0, sig, z_lo, z_hi, rel in _SPECIES:
            lc = math.exp(-0.5 * ((t - rt0) / sig) ** 2) * rel
            if lc < 1e-3:
                continue
            zc = (z_lo + z_hi) / 2.0
            for z in range(z_lo, z_hi + 1):
                wz = math.exp(-0.5 * ((z - zc) / ((z_hi - z_lo) / 4.0)) ** 2)
                mz0 = (mass + z * PROTON_MASS) / z
                base = base_scale * lc * wz * (0.9 + 0.2 * rng.random())
                for k, rel_k in enumerate(_ISOTOPE_REL):
                    pts.append((mz0 + k * C13_SPACING / z, base * rel_k))
        # artifact: singly charged contaminants (no meaningful isotope series)
        if abs(t - 8.0) < 2.5:
            lc = math.exp(-0.5 * ((t - 8.0) / 1.6) ** 2)
            for mz in _ARTIFACT_MZ:
                pts.append((mz, base_scale * 0.5 * lc * (0.9 + 0.2 * rng.random())))
        # baseline noise across a synthetic m/z grid
        if pts:
            lo = min(p[0] for p in pts) - 50.0
            hi = max(p[0] for p in pts) + 50.0
            n_grid = 1200
            sigma = noise_rel * base_scale * 0.05
            for k in range(n_grid):
                mz = lo + (hi - lo) * k / max(1, n_grid - 1)
                pts.append((mz, abs(rng.gauss(0.0, sigma))))
        pts.sort(key=lambda p: p[0])
        spectra.append(([p[0] for p in pts], [p[1] for p in pts]))

    return SpectrumFrame(path="<synthetic native run>", times=times,
                         spectra=spectra, backend="synthetic")
