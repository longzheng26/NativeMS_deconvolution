"""Charge smoothing and artifact suppression (UniDec-derived mechanisms).

SEARCH: artifacts
-----------------
Ported/adapted from **UniDec** (Universal Deconvolution, Marty et al.,
Anal. Chem. 2015, 87, 4370; github.com/michaelmarty/UniDec), which is
distributed under a BSD-3-Clause-style license whose clause 4 requires
that any software incorporating UniDec indicate this to end users and pass
on the citation request.  See README.md "Attribution" and
IMPLEMENTATION_LOG.md entry v0.3.0.

What was taken from UniDec and how it maps here:

* ``unidec/tools.py::gsmooth`` — Gaussian filtering of an intensity series.
  UniDec applies it along the mass axis (``smooth``/``m_smooth``) or the
  charge axis (``z_smooth``).  We port the same Gaussian filter (pure
  numpy, no scipy) and apply it along the **charge-state axis** of each
  mass group: :func:`smooth_charge_profile`.
* The ``suppression_satellite`` / ``suppression_topx`` family of UniDec
  engine settings (studied via ``PublicScripts/ArtifactSuppression``):
  peaks that are inconsistent with their charge envelope, or that fall
  below a top-x fraction of their envelope's maximum, are suppressed.
  Implemented as :func:`suppress_artifacts` with the toggles
  ``charge_smoothing``, ``artifact_suppression``, ``artifact_min_ratio``
  and ``artifact_topx_frac`` (AppConfig, SEARCH: config).

Mechanism
---------
For every mass group (candidate envelope) we build the intensity-vs-charge
series of its member peaks, Gaussian-smooth it along z, and score each
member by ``intensity / smoothed_profile(z)``.  A peak sitting far below
the smooth envelope (a satellite/noise spike that happened to land in the
mass window) gets a low score and is suppressed; peaks on the smooth
Gaussian-like envelope itself score ~1 regardless of how steeply the
envelope decays at its edges.  ``artifact_topx_frac`` optionally mirrors
UniDec's top-x suppression by dropping the weakest members of each group.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from .. import _mathx as mx
from ..config import AppConfig
from .peaks import Peak
from .charge import MassGroup


def gaussian_filter1d(y, sigma: float):
    """Gaussian filter along the series (port of UniDec tools.gsmooth).

    SEARCH: artifacts
    Pure Python (SEARCH: numpy-optional): normalised kernel + centre-aligned
    'same'-mode convolution with the short-series trim.
    """
    y = [float(v) for v in y]
    if sigma <= 0 or not y:
        return y
    kernel = mx.gaussian_kernel(sigma)
    return mx.convolve_same(y, kernel)


def group_charge_series(group: MassGroup, peaks: List[Peak]) -> Tuple[list, list]:
    """(charges, intensities) of one mass group, one row per distinct z."""
    by_z: Dict[int, float] = {}
    for i in group.peak_indices:
        p = peaks[i]
        if p.z is None:
            continue
        by_z[p.z] = by_z.get(p.z, 0.0) + p.intensity
    if not by_z:
        return [], []
    zs = sorted(by_z)
    inten = [by_z[z] for z in zs]
    return zs, inten


def smooth_charge_profile(zs, inten, sigma: float):
    """Smoothed intensity evaluated at each observed charge state.

    SEARCH: artifacts
    The z axis is resampled to a fine grid (0.25 charge-state steps) so the
    Gaussian filter sees a properly sampled series, then evaluated back at
    the observed zs.  This mirrors UniDec's z-smoothing intent (a smooth
    charge-state envelope) without requiring contiguous charge states.
    """
    if not zs:
        return []
    if len(zs) < 3 or sigma <= 0:
        return list(inten)
    z0, z1 = zs[0], zs[-1]
    grid = []
    g = z0 - 2.0
    while g <= z1 + 3.0 + 1e-9:
        grid.append(g)
        g += 0.25
    coarse = [mx.interp(g, zs, inten) for g in grid]  # resample onto grid
    smooth = gaussian_filter1d(coarse, sigma / 0.25)
    return [mx.interp(z, grid, smooth) for z in zs]   # evaluate at observed zs


def score_group_members(group: MassGroup, peaks: List[Peak],
                        profile_by_z: Dict[int, float]) -> List[Tuple[int, float]]:
    """Per-member score = intensity / smoothed profile value at its z."""
    out = []
    for i in group.peak_indices:
        p = peaks[i]
        if p.z is None:
            continue
        ref = profile_by_z.get(p.z, 0.0)
        score = (p.intensity / ref) if ref > 0 else 0.0
        out.append((i, score))
    return out


@dataclass
class SuppressionReport:
    removed: List[int] = field(default_factory=list)   # indices (into peaks)
    reasons: Dict[int, str] = field(default_factory=dict)  # index -> reason
    n_groups: int = 0


def suppress_artifacts(peaks: List[Peak], groups: List[MassGroup],
                       cfg: AppConfig) -> SuppressionReport:
    """Apply charge smoothing + artifact suppression (toggles in cfg).

    Returns a report of removed peak indices and why.  Peaks removed here
    are *in addition* to the charge-envelope filter of
    :func:`nativesms.analysis.charge.build_mass_groups`.
    """
    report = SuppressionReport()
    if not groups:
        return report
    report.n_groups = len(groups)
    if not (cfg.charge_smoothing or cfg.artifact_suppression
            or cfg.artifact_topx_frac):
        return report

    for g in groups:
        zs, inten = group_charge_series(g, peaks)
        profile = smooth_charge_profile(zs, inten, cfg.charge_smooth_sigma)
        profile_by_z = {int(z): float(v) for z, v in zip(zs, profile)}
        gmax = float(max(inten)) if inten else 0.0

        remove: List[Tuple[int, str]] = []
        if cfg.artifact_suppression:
            for i, score in score_group_members(g, peaks, profile_by_z):
                if score < cfg.artifact_min_ratio:
                    remove.append((i, f"off-envelope score {score:.2f} "
                                      f"< {cfg.artifact_min_ratio}"))
        if cfg.artifact_topx_frac:
            thr = cfg.artifact_topx_frac * gmax
            for i in g.peak_indices:
                p = peaks[i]
                if p.intensity < thr:
                    remove.append((i, f"below top-x fraction "
                                      f"({p.intensity:.3g} < {thr:.3g})"))
        # dedupe by index, first reason wins
        seen = set()
        for i, why in remove:
            if i in seen:
                continue
            seen.add(i)
            report.removed.append(i)
            report.reasons[i] = why
    return report
