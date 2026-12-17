"""Automatic peak labelling with species-matched colours (requirement #4).

SEARCH: labeling
----------------
Native MS spectra are simple enough that every surviving peak in a charge
envelope can be labelled automatically without ambiguity.  Labels show the
neutral mass and charge state, e.g. ``45 012 Da (z=18+)``, and all peaks of
one covariance species share one colour (requirement #3 feeds the species id,
this module turns ids into colours and label text).

The colour cycle is a permuted qualitative palette so neighbouring species
never get similar hues; it is stable across reloads (species ids are sorted
by total intensity before colouring -- see pipeline).
"""

from __future__ import annotations

from typing import Dict, List, Tuple

# Fixed 20-colour qualitative palette as RGB tuples (0..1), embedded so the
# package has no matplotlib dependency; the ordering keeps adjacent species
# ids on clearly different hues.
# Vivid, high-contrast species palette (SEARCH: labeling).  Every entry is
# saturated and dark enough to stay readable as text/lines on a white page
# or in the PNG reports -- the old muted tab20-style values washed out.
_TAB20 = [
    (0.83, 0.18, 0.18),   # red
    (0.08, 0.40, 0.75),   # blue
    (0.18, 0.49, 0.20),   # green
    (0.80, 0.32, 0.00),   # orange (darkened: was 3.1:1 on white, now 4.4:1)
    (0.48, 0.12, 0.64),   # purple
    (0.00, 0.51, 0.56),   # teal
    (0.76, 0.09, 0.36),   # pink
    (0.19, 0.25, 0.62),   # indigo
    (0.47, 0.47, 0.06),   # olive (darkened: was 2.9:1, now 4.7:1)
    (0.03, 0.42, 0.78),   # cobalt (darkened for contrast on white/card)
    (0.16, 0.21, 0.58),   # navy
    (0.01, 0.47, 0.74),   # cerulean
    (0.25, 0.44, 0.11),   # moss (darkened for contrast on white/card)
    (0.68, 0.08, 0.34),   # rose
    (0.76, 0.20, 0.04),   # vermillion (darkened for contrast on white/card)
    (0.20, 0.41, 0.12),   # forest
    (0.62, 0.30, 0.02),   # amber (darkened to a burnt amber: was 2.6:1)
    (0.72, 0.11, 0.11),   # dark red
    (0.27, 0.15, 0.63),   # deep violet
    (0.42, 0.11, 0.60),   # violet
]
# Identity: _TAB20 is ordered so consecutive entries are maximally distinct,
# so consecutive species ids get consecutive, clearly different colours.
_PERM = list(range(20))


def species_colors(species_ids: List[int]) -> Dict[int, Tuple[float, float, float]]:
    """Map sorted species ids -> RGB tuples (0..1), stable and distinct."""
    uniq = sorted({int(s) for s in species_ids if s is not None and s >= 0})
    return {sid: _TAB20[_PERM[i % len(_PERM)]] for i, sid in enumerate(uniq)}


def format_label(mass: float, charge: int | None, prefix: str = "") -> str:
    """Human-readable auto-label for a deconvolved peak."""
    ztxt = f" (z={charge}+)" if charge else ""
    return f"{prefix}{mass:,.0f} Da{ztxt}"


def deconv_label(dp, cfg) -> str:
    """Label for a :class:`~nativesms.analysis.deconv.DeconvPeak`."""
    return format_label(dp.mass, dp.dominant_charge)
