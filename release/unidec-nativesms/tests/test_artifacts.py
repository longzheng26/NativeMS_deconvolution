"""Tests for charge smoothing + artifact suppression (UniDec-derived).

SEARCH: tests-artifacts
"""

import math

from nativesms.config import AppConfig
from nativesms.analysis.peaks import Peak
from nativesms.analysis.charge import MassGroup
from nativesms.analysis.artifacts import (gaussian_filter1d,
                                          smooth_charge_profile,
                                          suppress_artifacts)


def _envelope(n_states=5, z0=10, base=1000.0):
    """A smooth 5-state envelope (Gaussian in z) + one off-envelope spike."""
    zs = list(range(z0, z0 + n_states))
    inten = [base * math.exp(-0.5 * ((z - (z0 + 2)) / 1.2) ** 2) for z in zs]
    peaks = [Peak(rt=5.0, mz=1000.0 + z, intensity=float(iv), z=z,
                  mass=45000.0) for z, iv in zip(zs, inten)]
    # spike: same mass window, lands on z0+2 but at 1% of the envelope value
    spike = Peak(rt=5.05, mz=1000.0 + z0 + 2 + 0.001, intensity=0.01 * base,
                 z=z0 + 2, mass=45000.0)
    peaks.append(spike)
    g = MassGroup(mass=45000.0, charges=zs + [z0 + 2],
                  peak_indices=list(range(len(peaks))))
    return peaks, [g]


def test_gaussian_filter_preserves_length_and_smooths():
    y = [0.0] * 200
    y[100] = 10.0
    out = gaussian_filter1d(y, 3.0)
    assert len(out) == len(y)
    assert out[100] < 10.0            # spike flattened
    assert out[99] > 0 and out[101] > 0   # spread to neighbours
    assert abs(sum(out) - sum(y)) < 1e-6  # sum preserved ('same' kernel)
    # short series with a wide kernel must not change length (regression:
    # np.convolve 'same' returns the LONGER argument)
    assert len(gaussian_filter1d([1.0, 1.0, 1.0], 6.0)) == 3


def test_smooth_charge_profile_monotone_decay():
    zs = list(range(10, 16))
    inten = [100.0, 80.0, 60.0, 40.0, 20.0, 10.0]
    prof = smooth_charge_profile(zs, inten, 1.0)
    assert len(prof) == len(zs)
    assert all(prof[i + 1] - prof[i] < 1e-6 for i in range(len(prof) - 1))


def test_suppression_removes_off_envelope_spike():
    peaks, groups = _envelope()
    cfg = AppConfig(charge_smoothing=True, artifact_suppression=True,
                    artifact_min_ratio=0.15)
    rep = suppress_artifacts(peaks, groups, cfg)
    assert len(rep.removed) == 1
    assert rep.removed[0] == 5            # the spike
    assert "off-envelope" in rep.reasons[5]


def test_suppression_toggles_off_keep_everything():
    peaks, groups = _envelope()
    cfg = AppConfig(charge_smoothing=False, artifact_suppression=False)
    rep = suppress_artifacts(peaks, groups, cfg)
    assert rep.removed == []


def test_suppression_topx_removes_weakest():
    peaks, groups = _envelope()
    cfg = AppConfig(charge_smoothing=True, artifact_suppression=False,
                    artifact_topx_frac=0.2)
    rep = suppress_artifacts(peaks, groups, cfg)
    # the spike (1% of base) and the weakest true state (10 at z=14, ~1%)
    assert rep.removed, "top-x suppression removed nothing"
    assert all(peaks[i].intensity <= 0.2 * 1000.0 for i in rep.removed)
