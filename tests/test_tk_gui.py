"""Headless tests for the tkinter GUI's pure logic (no display needed).

SEARCH: tests-gui
------------------
Only the display-independent helpers are tested here (:func:`zoom_view`
and :func:`build_envelope` from ``nativesms.ui.tk_app``); importing the
module works without an X server because tkinter import itself does not
require one.
"""

import types

from nativesms.ui.tk_app import zoom_view, build_envelope


def test_zoom_view_in_out_and_clamping():
    bounds = (0.0, 20.0)
    v = (5.0, 15.0)
    # zoom in around the centre keeps the centre, shrinks the span
    z = zoom_view(v, 2.0, 10.0, bounds)
    assert abs((z[1] - z[0]) - 5.0) < 1e-9
    assert abs(0.5 * (z[0] + z[1]) - 10.0) < 1e-9
    # zoom out twice returns (approximately) to the original span
    z2 = zoom_view(z, 0.5, 10.0, bounds)
    assert abs((z2[1] - z2[0]) - 10.0) < 1e-9
    # clamped at the bounds
    z3 = zoom_view((0.0, 20.0), 0.5, 10.0, bounds)
    assert z3 == (0.0, 20.0)
    z4 = zoom_view((0.5, 1.0), 2.0, 0.5, bounds)
    assert z4[0] >= 0.0
    # never narrower than 2% of the full span, never wider than it
    z5 = zoom_view((9.9, 10.1), 2.0, 10.0, bounds)
    assert z5[1] - z5[0] >= 0.02 * 20.0 - 1e-9
    z6 = zoom_view((0.0, 20.0), 0.001, 10.0, bounds)
    assert z6[1] - z6[0] <= 20.0 + 1e-9


def test_zoom_button_roundtrip_returns_to_full():
    """Zoom in x3 then out x3 must land exactly back on the full range.

    Regression for the v0.2.5 'zoom is broken / reset not working' report.
    """
    from nativesms.ui.tk_app import compute_view
    full = (4.54, 7.77)
    v = full
    for _ in range(3):
        v = compute_view(full, v, "in")
        assert v[1] - v[0] < (full[1] - full[0]) + 1e-12
    for _ in range(3):
        v = compute_view(full, v, "out")
    assert abs(v[0] - full[0]) < 1e-9 and abs(v[1] - full[1]) < 1e-9
    assert compute_view(full, v, "reset") == full


def test_wheel_zoom_roundtrip_returns_to_full():
    """Repeated wheel zoom-out must always terminate at the data bounds."""
    from nativesms.ui.tk_app import zoom_view
    bounds = (0.0, 20.0)
    w = (5.0, 15.0)
    for _ in range(6):
        w = zoom_view(w, 1.25, 10.0, bounds)
    for _ in range(10):
        w = zoom_view(w, 0.8, 10.0, bounds)
    assert abs(w[0] - bounds[0]) < 1e-6 and abs(w[1] - bounds[1]) < 1e-6


def test_zoom_never_leaves_data_bounds():
    from nativesms.ui.tk_app import compute_view, zoom_view
    full = (-3.0, 25.0)
    v = (24.0, 25.0)
    for _ in range(5):
        v = zoom_view(v, 0.8, 24.5, full)
        assert v[0] >= full[0] - 1e-9 and v[1] <= full[1] + 1e-9
    v2 = compute_view(full, v, "out")
    assert v2[0] >= full[0] - 1e-9 and v2[1] <= full[1] + 1e-9


def test_build_mass_spectrum_bins_and_sums():
    """The top mass-spectrum view's aggregation (SEARCH: gui-tk-mz)."""
    from nativesms.ui.tk_app import build_mass_spectrum
    from nativesms.rawio.base import SpectrumFrame
    f = SpectrumFrame(
        times=[1.0, 2.0],
        spectra=[([1000.0, 2000.0], [10.0, 5.0]),
                 ([1000.005, 3000.0], [10.0, 1.0])])
    spec = build_mass_spectrum(f, bin_da=0.02)
    mzs = [s[0] for s in spec]
    assert all(mzs[i] < mzs[i + 1] for i in range(len(mzs) - 1))
    i = min(range(len(spec)), key=lambda k: abs(spec[k][0] - 1000.0))
    assert abs(spec[i][1] - 20.0) < 1e-6     # both scans binned together
    j = min(range(len(spec)), key=lambda k: abs(spec[k][0] - 2000.0))
    assert abs(spec[j][1] - 5.0) < 1e-6
    assert build_mass_spectrum(SpectrumFrame()) == []


def test_build_mass_table_rows_ranges():
    """Grouped table rows: RT and charge shown as ranges (v0.2.6)."""
    from nativesms.ui.tk_app import build_mass_table_rows
    from nativesms.analysis.peaks import Peak
    from nativesms.analysis.deconv import DeconvPeak
    p1 = Peak(rt=5.9, mz=2501.0, intensity=100.0, z=18, mass=45000.0,
              species=0)
    p2 = Peak(rt=6.3, mz=2648.0, intensity=50.0, z=17, mass=45000.0,
              species=0)
    dp = DeconvPeak(mass=45000.0, intensity=150.0, charges=[17, 18],
                    species=0, peak_indices=[0, 1])
    rows = build_mass_table_rows([dp], [p1, p2])
    assert len(rows) == 1
    r = rows[0]
    assert r["z0"] == 17 and r["z1"] == 18
    assert abs(r["rt0"] - 5.9) < 1e-9 and abs(r["rt1"] - 6.3) < 1e-9
    assert r["n"] == 2 and abs(r["inten"] - 150.0) < 1e-9


def _peak(species, z, mz, inten):
    return types.SimpleNamespace(species=species, z=z, mz=mz, intensity=inten)


def test_build_envelope_aggregates_by_charge():
    peaks = [
        _peak(0, 18, 2501.00, 100.0),
        _peak(0, 18, 2501.05, 50.0),    # isotope of the same z -> merged
        _peak(0, 19, 2369.40, 200.0),
        _peak(1, 30, 4001.00, 70.0),    # other species -> ignored
        _peak(0, None, 1234.0, 10.0),   # uncharged -> ignored
    ]
    env = build_envelope(peaks, 0)
    assert set(env) == {18, 19}
    assert env[18]["inten"] == 150.0
    assert env[18]["n"] == 2
    # intensity-weighted representative m/z
    assert abs(env[18]["mz"] - (2501.00 * 100 + 2501.05 * 50) / 150) < 1e-9
    assert env[19]["mz"] == 2369.40
    assert build_envelope(peaks, 99) == {}
