"""Tests for the native deconvolution (requirement #4 support).

SEARCH: tests-deconv
"""

from nativesms.config import AppConfig
from nativesms.constants import PROTON_MASS
from nativesms.analysis.peaks import Peak
from nativesms.analysis.deconv import deconvolve, pick_deconv_peaks


def test_projection_uses_assigned_charge_only():
    """A single peak must project to exactly one mass, not a comb of M/z."""
    cfg = AppConfig(mass_min=10_000, mass_max=100_000, deconv_grid_da=5.0)
    z, M = 20, 45_000.0
    p = Peak(rt=5.0, mz=(M + z * PROTON_MASS) / z, intensity=100.0,
             z=z, mass=M)
    masses, inten, live, contrib = deconvolve([p], cfg)
    hot = [m for m, i in zip(masses, inten) if i > 0]
    assert len(hot) == 1, f"phantom comb: {hot}"
    assert abs(hot[0] - M) < cfg.deconv_grid_da


def test_pick_deconv_peaks_prominence():
    cfg = AppConfig(mass_min=0, mass_max=50_000, deconv_grid_da=10.0,
                    deconv_prominence=0.2)
    peaks = [Peak(rt=5, mz=(45000 + 20 * PROTON_MASS) / 20, intensity=100.0,
                  z=20, mass=45000.0, species=0),
             Peak(rt=5, mz=(10000 + 10 * PROTON_MASS) / 10, intensity=1.0,
                  z=10, mass=10000.0, species=1)]
    masses, inten, live, contrib = deconvolve(peaks, cfg)
    dps = pick_deconv_peaks(masses, inten, live, contrib, cfg)
    assert dps and abs(dps[0].mass - 45000) < 20
    assert all(dp.mass > 5000 for dp in dps)
