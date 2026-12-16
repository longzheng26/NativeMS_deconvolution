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

# tab20 qualitative palette as RGB tuples (0..1), embedded so the package
# has no matplotlib dependency, plus a fixed permutation so that adjacent
# species ids never receive similar hues.
# Matte species palette (v0.6.0): desaturated, low-gloss colours that stay
# distinguishable on the warm matte UI background (SEARCH: labeling).
_TAB20 = [
    (0.373, 0.490, 0.612), (0.690, 0.478, 0.353), (0.443, 0.569, 0.443),
    (0.659, 0.388, 0.361), (0.510, 0.439, 0.580), (0.569, 0.518, 0.439),
    (0.682, 0.510, 0.569), (0.522, 0.522, 0.498), (0.643, 0.600, 0.380),
    (0.388, 0.569, 0.569), (0.643, 0.639, 0.510), (0.729, 0.608, 0.459),
    (0.561, 0.639, 0.510), (0.710, 0.529, 0.490), (0.612, 0.557, 0.639),
    (0.659, 0.647, 0.620), (0.706, 0.682, 0.529), (0.569, 0.659, 0.670),
    (0.639, 0.510, 0.569), (0.580, 0.573, 0.549),
]
_PERM = [0, 3, 1, 4, 2, 6, 8, 5, 10, 12, 7, 13, 9, 15, 11, 17, 16, 18, 19, 14]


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
