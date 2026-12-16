"""Tests for SNR-based peak identification (requirement #2).

SEARCH: tests-snr
"""

import random

from nativesms.config import AppConfig
from nativesms.analysis.peaks import (detect_peaks, find_spectrum_peaks,
                                      spectrum_noise_sigma)
from nativesms.rawio.synthetic import make_synthetic_frame


def test_noise_sigma_robust():
    rng = random.Random(1)
    clean = [rng.gauss(0.0, 100.0) for _ in range(5000)]
    spike = [0.0] * 5000
    spike[2500] = 1e6
    sigma = spectrum_noise_sigma(clean)
    assert abs(sigma - 100.0) <= 10.0, f"sigma {sigma} not ~100"
    # a single huge spike must not inflate the robust sigma
    assert spectrum_noise_sigma(spike) < 10.0


def test_snr_threshold_removes_noise():
    """Raising snr_sigma must reduce the number of called peaks."""
    frame = make_synthetic_frame()
    lo = detect_peaks(frame, AppConfig(snr_sigma=2.0))
    hi = detect_peaks(frame, AppConfig(snr_sigma=8.0))
    assert len(hi) < len(lo)
    assert all(p.snr >= 8.0 * 0.999 for p in hi)


def test_detect_peaks_finds_real_species_positions():
    frame = make_synthetic_frame()
    cfg = AppConfig()
    peaks = detect_peaks(frame, cfg)
    # species A apex ~6 min: some peak must sit near its z=18 m/z
    target = (45000 + 18 * 1.007276) / 18
    near = [p for p in peaks if abs(p.mz - target) < 0.2 and abs(p.rt - 6.0) < 2.0]
    assert near, "no peak detected at species A z=18 position"


def test_find_spectrum_peaks_empty_input():
    assert find_spectrum_peaks([], [], AppConfig()) == []


def test_find_local_maxima_internal_implementation():
    """The pure-Python peak picker (SEARCH: snr / numpy-optional)."""
    from nativesms._mathx import local_maxima
    y = [0.0] * 200
    y[50], y[150] = 10.0, 4.0
    y[49] = y[51] = y[149] = y[151] = 0.5
    idx = local_maxima(y)
    assert list(idx) == [50, 150]
    # height gate drops the weak peak
    assert list(local_maxima(y, height=5.0)) == [50]
    # prominence gate: a bump on a high pedestal is rejected
    y2 = [8.0] * 100
    y2[50] = 9.0
    assert len(local_maxima(y2, prominence=2.0)) == 0
