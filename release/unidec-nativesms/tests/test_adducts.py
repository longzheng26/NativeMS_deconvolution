"""Tests for adduct detection + apo-mass correction (SEARCH: adducts)."""

import os
import tempfile

from nativesms.config import AppConfig, Adduct
from nativesms.constants import PROTON_MASS
from nativesms.rawio.base import SpectrumFrame
from nativesms.analysis.pipeline import run_analysis
from nativesms.analysis.adducts import find_adduct_links, \
    apply_adduct_correction
from nativesms.analysis.peaks import Peak

M, ZS = 45000.0, (18, 19, 20)
NA = 22.9892


def _charged_peaks():
    peaks = []
    for z in ZS:
        peaks.append(Peak(rt=5.0, mz=(M + z * PROTON_MASS) / z,
                          intensity=1.0, z=z, mass=M))
        peaks.append(Peak(rt=5.0, mz=(M + NA + z * PROTON_MASS) / z,
                          intensity=0.4, z=z, mass=M + NA))
    return peaks


def _frame():
    """Apo envelope (z 18-20) + its Na adduct series + noise floor."""
    spec = []
    for z in ZS:
        spec.append(((M + z * PROTON_MASS) / z, 1000.0))
        spec.append(((M + NA + z * PROTON_MASS) / z, 400.0))
    spec += [(3000.0 + 5.0 * k, 1.0 + 0.001 * (k % 7)) for k in range(200)]
    spec.sort()
    return SpectrumFrame(times=[5.0, 5.1], spectra=[spec, spec])


def test_adduct_links_to_apo_mass():
    links = find_adduct_links(_charged_peaks(), AppConfig())
    assert len(links) == 3
    assert all(l[2] == "Na+" and abs(l[1] - M) < 1e-6 for l in links)


def test_disabled_adduct_produces_no_links():
    cfg = AppConfig()
    cfg.adduct_list = [Adduct("Na+", NA, enabled=False)]
    assert find_adduct_links(_charged_peaks(), cfg) == []


def test_correction_relabels_masses_and_is_idempotent():
    peaks = _charged_peaks()
    cfg = AppConfig()
    n = apply_adduct_correction(peaks, cfg)
    assert n == 3
    adducted = [p for p in peaks if p.adduct]
    assert len(adducted) == 3
    assert all(abs(p.mass - M) < 1e-6 for p in adducted)
    # second application must not compound the correction
    assert apply_adduct_correction(peaks, cfg) == 0


def test_pipeline_folds_adduct_into_same_species():
    frame = _frame()
    res_on = run_analysis(frame, AppConfig())
    masses_on = sorted(round(dp.mass) for dp in res_on.deconv_peaks)
    assert masses_on == [round(M)], masses_on
    assert len([p for p in res_on.live_peaks if p.adduct]) == 3

    cfg_off = AppConfig()
    for a in cfg_off.adduct_list:
        a.enabled = False
    res_off = run_analysis(frame, cfg_off)
    masses_off = sorted(round(dp.mass) for dp in res_off.deconv_peaks)
    assert any(abs(m - M) < 2 for m in masses_off), masses_off
    # with adducts off the Na series stays a separate (grid-rounded) mass
    assert any(m > M + 10 for m in masses_off), masses_off


def test_adduct_config_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "config.json")
        cfg = AppConfig()
        cfg.adduct_list = [Adduct("Cs+", 132.905, enabled=False, n_max=1)]
        cfg.save(path)
        cfg2 = AppConfig.load(path)
        assert cfg2.adduct_list[0].name == "Cs+"
        assert cfg2.adduct_list[0].mass == 132.905
        assert cfg2.adduct_list[0].enabled is False
        assert cfg2.adduct_list[0].n_max == 1
