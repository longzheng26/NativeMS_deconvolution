"""pyqtgraph construction helpers for the NativeMS Deconvolution GUI.

SEARCH: gui-plots
-----------------
Three views, all built here so the main window stays readable:

* :func:`build_chromatogram` -- TIC/BPC plot with a draggable time-range
  selector and the pinned-range overlays (requirement #5);
* :func:`plot_deconvolved` -- deconvolved native spectrum with automatic,
  species-coloured peak labels (requirement #4);
* :func:`species_rgb` -- maps a species id to an (r, g, b) 0-255 tuple.
"""

from __future__ import annotations

import pyqtgraph as pg

from ..analysis.labeling import format_label


def species_rgb(species_id: int, colors: dict):
    """Species id -> (r, g, b) 0-255 tuple (gray when unassigned)."""
    rgb = colors.get(species_id)
    if rgb is None:
        return (100, 100, 100)
    return tuple(int(round(c * 255)) for c in rgb)


def build_chromatogram(parent=None):
    """Return (plot_widget, tic_curve, bpc_curve, selection_region)."""
    pw = pg.PlotWidget(parent)
    pw.setLabel("bottom", "Retention time (min)")
    pw.setLabel("left", "Intensity (a.u.)")
    pw.addLegend(offset=(-10, 10))
    tic = pw.plot(pen=pg.mkPen("#4c78a8", width=1.5), name="TIC")
    bpc = pw.plot(pen=pg.mkPen("#f58518", width=1, style=pg.QtCore.Qt.DashLine),
                  name="BPC")
    # Draggable selector for the analysis time window (requirement #5).
    sel = pg.LinearRegionItem(brush=pg.mkBrush(76, 120, 168, 60),
                              pen=pg.mkPen("#4c78a8", width=2))
    pw.addItem(sel)
    return pw, tic, bpc, sel


def draw_pinned_regions(pw, cfg):
    """Overlay every pinned time range; returns list of region items."""
    items = []
    for i, pin in enumerate(cfg.pinned_ranges):
        reg = pg.LinearRegionItem(values=pin.as_tuple(), brush=pg.mkBrush(245, 135, 24, 30),
                                  pen=pg.mkPen("#f58518", width=1.5, style=pg.QtCore.Qt.DotLine),
                                  movable=False)
        lab = pg.TextItem(text=pin.label or f"pin {i + 1}", color=(245, 135, 24), anchor=(0, 1))
        reg._label = lab  # keep a reference so it is not garbage collected
        pw.addItem(reg)
        pw.addItem(lab)
        items.append(reg)
    return items


def update_pin_labels(pw, items, cfg):
    """Position the pin labels at the top of each pinned region."""
    for reg, pin in zip(items, cfg.pinned_ranges):
        t0, t1 = reg.getRegion()
        try:
            _, ymax = pw.viewBox().viewRange()[1]
            reg._label.setText(pin.label or f"{t0:.1f}-{t1:.1f} min")
            reg._label.setPos(t0, ymax * 0.92)
        except Exception:
            pass


def plot_deconvolved(pw, res):
    """Draw the deconvolved spectrum with auto labels (requirement #4).

    Each deconvolved peak becomes a scatter point and a text label coloured
    by its species; labels read e.g. ``45,012 Da (z=18+)``.
    """
    pw.clear()
    pw.setLabel("bottom", "Neutral mass (Da)")
    pw.setLabel("left", "Deconvolved intensity")
    if res.deconv_masses.size == 0:
        return
    # colour every point by species
    x = res.deconv_masses
    y = res.deconv_intensities
    for sp in sorted({dp.species for dp in res.deconv_peaks} | set(res.colors)):
        if sp < 0:
            continue
        rgb = species_rgb(sp, res.colors)
        pts = [dp for dp in res.deconv_peaks if dp.species == sp]
        if not pts:
            continue
        px = [dp.mass for dp in pts]
        py = [dp.intensity for dp in pts]
        pw.plot(px, py, pen=None, symbol="o", symbolSize=9,
                symbolBrush=pg.mkBrush(*rgb), symbolPen=pg.mkPen("k", width=1))
        # auto-labels: mass + dominant charge, species colour
        for dp in pts:
            txt = format_label(dp.mass, dp.dominant_charge)
            t = pg.TextItem(txt, color=rgb, anchor=(0.5, 1.0))
            t.setPos(dp.mass, dp.intensity)
            pw.addItem(t)
    # faint full-spectrum trace underneath
    pw.plot(x, y, pen=pg.mkPen("#777777", width=1))
    pw.autoRange()
