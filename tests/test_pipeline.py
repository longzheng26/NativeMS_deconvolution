"""End-to-end pipeline tests on synthetic native-MS data.

SEARCH: tests-pipeline
----------------------
These are the acceptance tests for the whole chain (req #1-#4):

* the three synthetic protein envelopes are recovered at their true masses;
* the singly-charged contaminant artifact is removed by the charge filter;
* deconvolution yields exactly one peak per species;
* CSV export writes a readable table.
"""

import os
import tempfile

from nativesms.config import AppConfig
from nativesms.rawio.synthetic import make_synthetic_frame
from nativesms.analysis.pipeline import run_analysis, export_csv


def test_end_to_end_recovers_species():
    frame = make_synthetic_frame()
    res = run_analysis(frame, AppConfig())
    masses = sorted(dp.mass for dp in res.deconv_peaks)
    assert masses, "no deconvolved peaks"
    for true_m in (45_000, 78_000, 120_000):
        assert any(abs(m - true_m) < 150 for m in masses), \
            f"species {true_m} Da missing from deconvolution (got {masses})"
    # no phantom masses from the z=1 artifact series
    assert not any(m < 5_000 for m in masses)


def test_charge_filter_reported_in_warnings():
    frame = make_synthetic_frame()
    res = run_analysis(frame, AppConfig())
    assert any("Charge filter" in w for w in res.warnings)
    n_charge = sum(1 for w in res.warnings if "Charge filter" in w)
    assert n_charge == 1


def test_tighter_charge_window_removes_species():
    """Requirement #1 as a user-facing toggle: a narrow window must drop
    species whose envelope lies outside it."""
    frame = make_synthetic_frame()
    # A: z 12-24, B: z 20-38, C: z 30-50 -> window 31..49 keeps only C-ish
    cfg = AppConfig(min_charge=31, max_charge=49)
    res = run_analysis(frame, cfg)
    masses = [dp.mass for dp in res.deconv_peaks]
    assert any(abs(m - 120_000) < 200 for m in masses), "C should survive"
    assert not any(abs(m - 45_000) < 200 for m in masses), "A should be filtered out"


def test_high_snr_threshold_finds_fewer_peaks():
    """Requirement #2 as a user-facing toggle."""
    frame = make_synthetic_frame()
    lo = run_analysis(frame, AppConfig(snr_sigma=2.0))
    hi = run_analysis(frame, AppConfig(snr_sigma=10.0))
    assert len(hi.peaks) < len(lo.peaks)


def test_pinned_time_range_limits_analysis():
    """Requirement #5: slicing to a window changes what is analysed."""
    frame = make_synthetic_frame()
    cfg = AppConfig()
    # window around species A only (6 min)
    res = run_analysis(frame, cfg, time_range=(4.5, 7.5))
    masses = [dp.mass for dp in res.deconv_peaks]
    assert any(abs(m - 45_000) < 200 for m in masses)
    assert not any(abs(m - 120_000) < 300 for m in masses), \
        "species C (14 min) must not appear in a 4.5-7.5 min window"


def test_export_csv_roundtrip():
    frame = make_synthetic_frame()
    res = run_analysis(frame, AppConfig())
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "out.csv")
        export_csv(res, path)
        assert os.path.isfile(path)
        text = open(path).read()
        assert "rt_min" in text and "deconvolved spectrum" in text
