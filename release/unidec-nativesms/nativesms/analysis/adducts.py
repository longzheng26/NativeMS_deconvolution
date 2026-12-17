"""Adduct detection and apo-mass correction (SEARCH: adducts).

In native MS a protein often carries salt/buffer adducts: an ion with
``n`` copies of an adduct of ion mass ``a`` sits at
``m/z = (M + n*a + z*proton) / z``, i.e. its apparent neutral mass is
``M + n*a``.  Left untreated those peaks form spurious offset groups (or,
with a loose mass tolerance, pollute the apo envelope).  This module links
each such peak back to its apo mass so it classifies as the **same species**.

Method (pure Python, no numpy -- SEARCH: numpy-optional):
  1. For every charged peak, apparent neutral mass ``M = z*(m/z - proton)``.
  2. For every *enabled* adduct and ``n`` in 1..n_max, test whether some
     other charged peak's mass matches ``M - n*a`` within ``adduct_tol_da``.
  3. On a match the peak is relabelled: ``mass`` becomes the apo mass and
     ``adduct``/``adduct_n`` record the assignment (shown in reports).

The pipeline calls :func:`apply_adduct_correction` before grouping, so
covariance, deconvolution and the table all see corrected masses; toggling
an adduct in the GUI re-runs the analysis on the cached frame, which is how
the table updates retroactively.
"""

from __future__ import annotations

import bisect
from typing import List, Tuple

from ..config import AppConfig
from .peaks import Peak


def find_adduct_links(peaks: List[Peak],
                      cfg: AppConfig) -> List[Tuple[int, float, str, int]]:
    """Return (peak_index, apo_mass, adduct_name, n) links for enabled adducts.

    A peak links when ``M - n*a`` coincides (within ``adduct_tol_da``) with
    another charged peak's apparent mass -- i.e. the apo (or lower adduct)
    form is present in the data.
    """
    known = [(i, p) for i, p in enumerate(peaks)
             if p.z is not None and p.mass is not None]
    if len(known) < 2:
        return []
    enabled = [a for a in cfg.adduct_list if a.enabled]
    if not enabled:
        return []
    sorted_masses = sorted(p.mass for _, p in known)
    tol = cfg.adduct_tol_da
    links: List[Tuple[int, float, str, int]] = []
    for i, p in known:
        for a in enabled:
            done = False
            for n in range(1, max(1, a.n_max) + 1):
                target = p.mass - n * a.mass
                j = bisect.bisect_left(sorted_masses, target - tol)
                if j < len(sorted_masses) and \
                        sorted_masses[j] <= target + tol:
                    links.append((i, target, a.name, n))
                    done = True
                    break
            if done:
                break
    return links


def apply_adduct_correction(peaks: List[Peak], cfg: AppConfig) -> int:
    """Relabel adduct-carrying peaks to their apo masses; return count.

    Idempotent per analysis run (peaks are freshly detected each run);
    clears any previous adduct labels first.
    """
    for p in peaks:
        p.adduct = ""
        p.adduct_n = 0
    links = find_adduct_links(peaks, cfg)
    for i, target, name, n in links:
        p = peaks[i]
        p.mass = target
        p.adduct = name
        p.adduct_n = n
    return len(links)
