"""Tests for charge estimation and the charge-envelope filter (req #1).

SEARCH: tests-charge
"""

from nativesms.config import AppConfig
from nativesms.constants import PROTON_MASS, C13_SPACING
from nativesms.analysis import peaks as pk
from nativesms.analysis.charge import (estimate_charges, build_mass_groups,
                                       _charge_hypotheses, _build_skeleton)
from nativesms.rawio.synthetic import make_synthetic_frame


def _synthetic_peaks(cfg=None):
    frame = make_synthetic_frame()
    cfg = cfg or AppConfig()
    peaks = pk.detect_peaks(frame, cfg)
    estimate_charges(peaks, cfg)
    return peaks, cfg


def test_ladder_recovers_true_charges():
    """The charge ladder must recover most of each species' charge states.

    Note: the synthetic masses are harmonically related (45k/78k/120k), so a
    few m/z positions are genuine isobaric collisions (e.g. m/z 3001 =
    A z15 = B z26 = C z40) and the merged peak can only keep one charge.
    The test therefore asks for *most* states per species, not every one.
    """
    peaks, cfg = _synthetic_peaks()
    expectations = [(45_000, 6.0, 12, 24), (78_000, 10.0, 20, 38),
                    (120_000, 14.0, 30, 50)]
    for mass, rt0, z_lo, z_hi in expectations:
        owned = [p for p in peaks
                 if p.z is not None and p.mass is not None
                 and abs(p.mass - mass) < 150 and abs(p.rt - rt0) < 3.0]
        zs = {p.z for p in owned}
        assert len(zs) >= 5, f"species {mass} Da: only {sorted(zs)} recovered"
        assert all(z_lo - 2 <= z <= z_hi + 2 for z in zs), \
            f"species {mass} Da: charges outside envelope {sorted(zs)}"


def test_hypotheses_include_true_masses():
    peaks, cfg = _synthetic_peaks()
    from nativesms.analysis.charge import _strong_clusters
    found = set()
    for cl in _strong_clusters(peaks, cfg):
        sk = _build_skeleton(cl)
        found.update(round(m) for m in _charge_hypotheses(sk, cfg))
    for true_m in (45000, 78000, 120000):
        assert any(abs(m - true_m) <= 5 for m in found), \
            f"true mass {true_m} missing from hypotheses"


def test_charge_bounds_filter_removes_singly_charged_artifact():
    """Requirement #1: min_charge must drop the z=1 contaminant series."""
    peaks, cfg = _synthetic_peaks()
    groups, kept = build_mass_groups(peaks, cfg)
    kept_masses = [peaks[i].mass for i in kept]
    # artifact peaks sit at m/z 842..974 -> neutral masses < 1000 Da
    assert not any(m < 5000 for m in kept_masses), "z=1 artifact survived the filter"
    # and the real species are kept
    for true_m in (45000, 78000, 120000):
        assert any(abs(m - true_m) < 200 for m in kept_masses), \
            f"species {true_m} Da was filtered out"


def test_envelope_peak_count_bounds():
    """Req #1 clarification: bound the NUMBER OF PEAKS per envelope too.

    ``envelope_min_peaks`` / ``envelope_max_peaks`` filter mass groups by
    member-peak count, independent of the charge-state bounds.
    """
    from nativesms.analysis.peaks import Peak

    def pk_at(mass, z):
        return Peak(rt=5.0, mz=(mass + z * PROTON_MASS) / z,
                    intensity=1e6, z=z, mass=mass)

    two = [pk_at(45000.0, 20), pk_at(45000.0, 21)]
    three = two + [pk_at(45000.0, 22)]

    # min_peaks=3 rejects the two-peak group
    cfg = AppConfig(min_charge=1, max_charge=60, min_envelope_states=2,
                    envelope_min_peaks=3)
    groups, kept = build_mass_groups(two, cfg)
    assert not groups and not kept
    groups, kept = build_mass_groups(three, cfg)
    assert len(groups) == 1 and len(kept) == 3

    # max_peaks=2 rejects the three-peak group; 0 means unlimited
    cfg2 = AppConfig(min_charge=1, max_charge=60, min_envelope_states=2,
                     envelope_max_peaks=2)
    groups2, _ = build_mass_groups(three, cfg2)
    assert not groups2
    groups3, _ = build_mass_groups(three, cfg2.__class__(
        min_charge=1, max_charge=60, min_envelope_states=2,
        envelope_min_peaks=2, envelope_max_peaks=0))
    assert len(groups3) == 1


def test_min_envelope_states_drops_single_state_groups():
    """A mass group supported by one charge state must be rejected."""
    from nativesms.analysis.peaks import Peak
    cfg = AppConfig(min_charge=1, max_charge=60, min_envelope_states=3)
    peaks = [
        Peak(rt=5.0, mz=(45000 + 20 * PROTON_MASS) / 20, intensity=1e6, z=20,
             mass=45000.0),                      # alone at z=20 -> must drop
        Peak(rt=5.0, mz=(45000 + 21 * PROTON_MASS) / 21, intensity=1e6, z=21,
             mass=45000.0),
        Peak(rt=5.0, mz=(45000 + 22 * PROTON_MASS) / 22, intensity=1e6, z=22,
             mass=45000.0),
    ]
    groups, kept = build_mass_groups(peaks, cfg)
    assert len(groups) == 1 and len(kept) == 3  # 3 distinct states >= 3
    cfg2 = AppConfig(min_charge=1, max_charge=60, min_envelope_states=4)
    groups2, kept2 = build_mass_groups(peaks, cfg2)
    assert len(groups2) == 0 and len(kept2) == 0
