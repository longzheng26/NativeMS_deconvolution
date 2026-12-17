"""Tests for covariance-based species assignment (requirement #3).

SEARCH: tests-covariance
"""

import math

from nativesms.config import AppConfig
from nativesms.analysis.covariance import (build_traces, pairwise_scores,
                                           cluster_species,
                                           species_from_mass_groups)
from nativesms.analysis.peaks import Peak


def _traces(shapes):
    """Build a fake trace matrix from normalised 1-D shapes (pure Python)."""
    t = [10.0 * k / 39.0 for k in range(40)]
    mat = []
    for (center, width, amp) in shapes:
        mat.append([amp * math.exp(-0.5 * ((x - center) / width) ** 2)
                    for x in t])
    return mat


def test_correlated_peaks_score_high_uncorrelated_low():
    mat = _traces([(5, 1.0, 1.0), (5.1, 1.0, 0.9), (2.0, 1.0, 1.0)])
    r = pairwise_scores(mat)
    assert r[0][1] > 0.9, "co-eluting peaks must correlate"
    assert r[0][2] < 0.3, "differently-eluting peaks must not correlate"


def test_cluster_species_splits_by_threshold():
    mat = _traces([(5, 1.0, 1.0), (5.1, 1.0, 0.9), (2.0, 1.0, 1.0)])
    r = pairwise_scores(mat)
    labels = cluster_species(r, 0.7)
    assert labels[0] == labels[1]
    assert labels[0] != labels[2]


def test_species_from_mass_groups_validates_and_splits():
    """High-covariance group -> one species; low -> split (isobaric case)."""
    cfg = AppConfig(cov_threshold=0.7)
    # two peaks, same mass group, co-eluting -> one species
    peaks = [Peak(rt=5, mz=1000, intensity=1, z=20, mass=45000, group=0),
             Peak(rt=5, mz=1100, intensity=1, z=19, mass=45000, group=0)]
    r = [[1.0, 0.95], [0.95, 1.0]]
    labels, warns = species_from_mass_groups(peaks, r, cfg)
    assert labels[0] == labels[1] and not warns

    # same group but uncorrelated traces -> split + warning
    r2 = [[1.0, 0.1], [0.1, 1.0]]
    labels2, warns2 = species_from_mass_groups(peaks, r2, cfg)
    assert labels2[0] != labels2[1]
    assert warns2, "low-covariance split must warn"


def test_cluster_species_labels_are_compact():
    """The scipy-free average-linkage clustering (SEARCH: covariance)."""
    mat = _traces([(2, 0.8, 1.0), (2.1, 0.8, 1.0), (8, 0.8, 1.0)])
    r = pairwise_scores(mat)
    labels = cluster_species(r, 0.7)
    assert sorted(set(labels)) == list(range(len(set(labels))))
    assert labels[0] == labels[1] != labels[2]


def test_compute_view_zoom_reset_and_set():
    """Headless test of the chromatogram view arithmetic (SEARCH: gui-tk-view)."""
    from nativesms.ui.tk_app import compute_view
    full = (0.0, 20.0)
    # reset / None current -> full
    assert compute_view(full, None, "in") == (0.0, 20.0)
    assert compute_view(full, (5.0, 10.0), "reset") == (0.0, 20.0)
    # zoom in around the centre halves the span
    assert compute_view(full, (5.0, 10.0), "in") == (6.25, 8.75)
    # zoom out doubles the span around the centre, clamped to the data
    assert compute_view(full, (5.0, 10.0), "out") == (2.5, 12.5)
    assert compute_view(full, (0.0, 16.0), "out") == (0.0, 20.0)
    # zoom in around a focus point keeps that point centred
    v = compute_view(full, (0.0, 20.0), "in", focus=10.0)
    assert abs((v[0] + v[1]) / 2 - 10.0) < 1e-9 and v[1] - v[0] < 20.0
    # numeric set is clamped and ordered
    assert compute_view(full, None, "set", focus=(12.0, 4.0)) == (4.0, 12.0)
    assert compute_view(full, (5, 6), "set", focus=(-5.0, 100.0)) == (0.0, 20.0)


def test_build_traces_shape():
    from nativesms.rawio.synthetic import make_synthetic_frame
    frame = make_synthetic_frame(n_scans=200)
    peaks = [Peak(rt=6, mz=2501.0, intensity=1), Peak(rt=10, mz=2690.0, intensity=1)]
    centres, mat = build_traces(frame, peaks, AppConfig(cov_time_bins=20))
    assert len(mat) == 2 and all(len(row) == 20 for row in mat)
    assert len(centres) == 20
