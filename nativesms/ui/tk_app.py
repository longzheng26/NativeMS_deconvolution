"""Tkinter fallback GUI -- runs on a stock Python installation (stdlib only).

SEARCH: gui-tk
--------------
The PySide6 GUI (``ui/app.py``, SEARCH: gui-main) is the recommended
interface; this module exists so the package *runs as-is* on machines
without Qt.  v0.2.0 rewrite after user feedback (see IMPLEMENTATION_LOG
entry 2026-12-15 (3)):

* **Scaling fixed** -- every canvas redraws on ``<Configure>`` (resize) and
  after realisation, so plots always match the actual widget pixels;
  spectrum labels are clamped inside the canvas.
* **Charge envelope view** (new :class:`EnvelopeCanvas`): shows the selected
  species' envelope (charge state vs intensity) with *every point labelled*
  (``z=NN+`` and its m/z) and vertical min/max bound lines.
  **Hovering a deconvolved peak highlights the matching charge state** in
  the envelope and switches the envelope to that peak's species;
  clicking a deconvolved peak locks the selection.
* **Chromatogram controls**: Zoom in / Zoom out / Reset buttons, mouse-wheel
  zoom centred on the cursor, and numeric Start/End entries to type an exact
  time range ("Set range" zooms the view and sets the analysis selection).
* **Editable charge bounds**: a dedicated "Charge envelope bounds" frame
  (min/max z spinboxes + Apply) re-runs the analysis and redraws the
  envelope with the new bounds (requirement #1 tunable, now first-class).
* **v0.2.6 — slice-driven views**: selecting a slice on the chromatogram
  retroactively re-analyses it and refreshes every right-hand view.  The
  right column is now, top to bottom: the centroid **mass spectrum (m/z)**
  of the slice, the **deconvolved chart**, and the **table grouped by
  deconvolved mass** (RT and charge states shown as ranges).  The charge
  envelope view moved to the left column.

Only the Python standard library (tkinter/ttk) plus this package's numpy
core is required.  Heavy work runs in worker threads; the UI updates via
``root.after`` so tkinter stays single-threaded.

Pure, head-less-testable helpers live at module level:
:func:`zoom_view` and :func:`build_envelope` (covered by tests/test_tk_gui.py).
"""

from __future__ import annotations

import bisect
import os
import sys
import threading

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from ..config import AppConfig
from ..rawio.loader import discover_raw_files, load_data
from ..analysis.pipeline import run_analysis, export_csv

# Matte UI palette (v0.6.0): desaturated, non-glossy colours throughout
# (SEARCH: gui-tk).  Windows 11 / macOS round widget corners natively; on
# other platforms the rounded look comes from the rounded plot cards drawn
# by _rounded_card().
_BG_PANEL = "#efece6"    # window / panel background (warm matte)
_BG_CANVAS = "#f7f5f1"   # canvas background
_CARD = "#fbfaf7"        # rounded plot card
_GRID = "#6b665e"        # gridlines and minor ticks (darkened: was too
                         # light to read as bins on the matte card)
_AXIS = "#000000"        # axis lines, tick marks, tick text, marker outlines
_MUTED = "#55524a"       # secondary text (darkened for legibility)
_PLACE = "#8b867c"       # placeholder text (darkened for legibility)
_BG_PIN = "#eed49f"      # pinned range band (saturated sand)
_BG_SEL = "#c2d2e6"      # current selection band (saturated blue-grey)
_EDGE_SEL = "#2f62a8"    # selection edge / trace blue (stronger)
_HILITE = "#c43a14"      # hover highlight (stronger terracotta)
_BOUND = "#a56a14"       # charge-bound lines (stronger ochre)

UI_FONT_FAMILY = "Arial"  # every font in the app (SEARCH: gui)


def _rgb01(rgb):
    """(0..1 float triple) -> '#rrggbb' string for tkinter."""
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c * 255)))) for c in rgb)


def _rounded_card(cv, x0, y0, x1, y1, r, fill):
    """Rounded-rectangle card background (SEARCH: gui-tk).

    Tk widgets are rectangular at OS level; this gives the display areas a
    rounded silhouette on every platform (Win 11 / macOS add native window
    rounding on top).
    """
    if x1 - x0 < 2 * r or y1 - y0 < 2 * r:
        cv.create_rectangle(x0, y0, x1, y1, fill=fill, outline="")
        return
    cv.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline="")
    cv.create_rectangle(x0, y0 + r, x1, y1 - r, fill=fill, outline="")
    for cx, cy, a1 in ((x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270),
                       (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90)):
        cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=a1, extent=90,
                      fill=fill, outline="")


def _draw_card(cv):
    """Rounded plot-card background covering the whole canvas (v0.6.0)."""
    w = cv.winfo_width() or cv.winfo_reqwidth()
    h = cv.winfo_height() or cv.winfo_reqheight()
    _rounded_card(cv, 3, 3, w - 3, h - 3, 12, _CARD)


def _fmt_intensity(v):
    """Human-readable TRUE intensity value for an axis tick (v0.6.3)."""
    if v == 0:
        return "0"
    if abs(v) >= 10:
        return f"{v:,.0f}"
    if abs(v) >= 1:
        return f"{v:.1f}"
    return f"{v:.3g}"


def _draw_fixed_y_axis(cv, x0, y0, x1, y1, vmax):
    """Equally-spaced y axis in TRUE data units (SEARCH: gui-tk).

    Five equally spaced bins and five sub-bins per bin -- but the tick
    *values* are the real intensities of the displayed data: the axis top
    equals the visible maximum ``vmax``, major ticks sit at k/5 * vmax and
    minor ticks at k/25 * vmax.  (v0.6.3: replaces the normalised 0-1 axis,
    which hid the true TIC scale.)
    """
    vmax = float(vmax) if vmax and vmax > 0 else 1.0
    for k in range(6):
        yv = y1 - (y1 - y0) * k / 5.0
        cv.create_line(x0, yv, x1, yv, fill=_GRID)
        cv.create_line(x0 - 4, yv, x0, yv, fill=_AXIS)
        cv.create_text(x0 - 6, yv, text=_fmt_intensity(vmax * k / 5.0),
                       anchor="e", fill=_AXIS, font=(UI_FONT_FAMILY, 7))
    # sub-bins per major bin adapt to the pixel height: 5 (short) .. 10 (tall)
    n_sub = min(10, max(5, int((y1 - y0) // 60)))
    for k in range(1, 5 * n_sub + 1):
        if k % n_sub == 0:
            continue
        yv = y1 - (y1 - y0) * k / (5.0 * n_sub)
        cv.create_line(x0 - 2, yv, x0, yv, fill=_GRID)


def _x_subbin_count(w_px):
    """5-10 sub-bins per major X interval, adapting to pixel width (v0.6.4)."""
    return min(10, max(5, int(w_px // 90)))


def _draw_x_minor_ticks(cv, x0, x1, y1, n_major=5):
    """Minor ticks between the major X intervals (v0.6.4).

    Sub-bin count adapts to the pixel width so ticks stay legible:
    5 on narrow plots, up to 10 on wide ones.
    """
    n_sub = _x_subbin_count(x1 - x0)
    for k in range(1, n_major * n_sub + 1):
        if k % n_sub == 0:
            continue
        xv = x0 + (x1 - x0) * k / (n_major * n_sub)
        cv.create_line(xv, y1, xv, y1 - 3, fill=_GRID)


def configure_table_style(root):
    """Global ttk styling (SEARCH: gui).

    * Arial as the app font family (named fonts, so every widget and
      canvas label inherits it);
    * matte panel/card colours;
    * Treeview rowheight measured from the real font metrics (fixes the
      v0.2.3 half-clipped-cell defect on HiDPI / non-Clam themes).
    """
    import tkinter.font as tkfont
    for _name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont",
                  "TkMenuFont", "TkCaptionFont", "TkSmallCaptionFont",
                  "TkTooltipFont", "TkIconFont"):
        try:
            tkfont.nametofont(_name).configure(family=UI_FONT_FAMILY)
        except Exception:
            pass
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    font = tkfont.nametofont("TkDefaultFont")
    try:
        linespace = int(font.metrics("linespace"))
    except Exception:
        linespace = 16
    style.configure("Treeview", rowheight=max(22, linespace + 8), font=font,
                    background=_CARD, fieldbackground=_CARD)
    style.configure("Treeview.Heading",
                    font=(font["family"], font["size"], "bold"),
                    background=_BG_PANEL)
    style.configure("TFrame", background=_BG_PANEL)
    style.configure("TLabel", background=_BG_PANEL, foreground=_AXIS)
    style.configure("TButton", background=_BG_PANEL, bordercolor=_GRID,
                    focusthickness=0, padding=(6, 2))
    style.configure("TCheckbutton", background=_BG_PANEL)
    style.configure("TEntry", fieldbackground=_CARD, bordercolor=_GRID)
    style.configure("TSpinbox", fieldbackground=_CARD, bordercolor=_GRID,
                    arrowcolor=_AXIS)
    style.configure("TLabelframe", background=_BG_PANEL,
                    bordercolor=_GRID)


# --------------------------------------------------------------------------
# pure helpers (unit-tested without a display)
# --------------------------------------------------------------------------
def zoom_view(view, factor, center, bounds):
    """Zoom a time-window *view* by ``factor`` around ``center`` minutes.

    factor > 1 zooms in, factor < 1 zooms out; the result is clamped to
    ``bounds = (t_min, t_max)`` and never narrower than 2% of the full span
    nor wider than it.  Pure function -- tested in tests/test_tk_gui.py.
    """
    a, b = view
    full = bounds[1] - bounds[0]
    if full <= 0:
        return (a, b)
    span = max(b - a, 1e-9)
    new_span = span / factor
    new_span = min(full, max(0.02 * full, new_span))
    frac = (center - a) / span
    frac = min(1.0, max(0.0, frac))
    na = center - frac * new_span
    nb = na + new_span
    if na < bounds[0]:
        nb += bounds[0] - na
        na = bounds[0]
    if nb > bounds[1]:
        na -= nb - bounds[1]
        nb = bounds[1]
    return (max(na, bounds[0]), min(nb, bounds[1]))


def compute_view(full, view, action, focus=None):
    """Chromatogram view arithmetic: zoom in/out, reset, numeric set.

    SEARCH: gui-tk-view
    Pure function (head-less tested by
    ``tests/test_covariance.py::test_compute_view_zoom_reset_and_set``).

    Parameters
    ----------
    full : (t_min, t_max)
        Data bounds the view can never leave.
    view : (t0, t1) or None
        Current view; None means "no zoom state yet".
    action : "in" | "out" | "reset" | "set"
        "in"/"out" scale the span by 2 around ``focus`` (a centre time, or
        the view centre when None); "reset" returns ``full``; "set" applies
        ``focus = (a, b)`` as an exact, ordered, clamped range.

    Contract notes (from the spec test):
      * ``compute_view(full, None, "in")`` is a no-op returning ``full`` --
        with no zoom state the buttons only act once a view exists (the GUI
        passes an explicit base view, so wheel/button zoom still works from
        the full range);
      * "set" re-orders and clamps its focus pair to ``full``.
    """
    full = (float(full[0]), float(full[1]))
    if action == "reset":
        return full
    if action == "set":
        a, b = sorted(float(x) for x in focus)
        return (max(full[0], a), min(full[1], b))
    if view is None:
        return full  # spec: no-op without a zoom state (see above)
    a, b = float(view[0]), float(view[1])
    span = max(1e-9, b - a)
    center = float(focus) if focus is not None else 0.5 * (a + b)
    factor = 2.0 if action == "in" else 0.5
    new_span = span / factor
    floor = 0.02 * (full[1] - full[0])
    new_span = min(full[1] - full[0], max(floor, new_span))
    frac = min(1.0, max(0.0, (center - a) / span))
    na = center - frac * new_span
    nb = na + new_span
    if na < full[0]:
        nb += full[0] - na
        na = full[0]
    if nb > full[1]:
        na -= nb - full[1]
        nb = full[1]
    return (max(na, full[0]), min(nb, full[1]))


# build_envelope lives in analysis/envelope.py (shared with the reporting
# package); re-exported for tests and older callers.  SEARCH: gui-tk-env
from ..analysis.envelope import build_envelope  # noqa: E402,F401


def build_mass_spectrum(frame, bin_da=0.02):
    """Bin-sum every spectrum of a frame into one centroid m/z spectrum.

    SEARCH: gui-tk-mz
    The top 'mass spectrum' view draws exactly this for the analysed
    slice.  Pure function (tested head-less in tests/test_tk_gui.py).
    """
    if not len(frame):
        return []
    acc = {}
    for mzs, ints in frame.spectra:
        for mz, it in zip(mzs, ints):
            k = round(mz / bin_da)
            acc[k] = acc.get(k, 0.0) + it
    return sorted((k * bin_da, v) for k, v in acc.items())


# build_mass_table_rows lives in analysis/tablerows.py (shared with the
# reporting package); re-exported here because tests and older code import
# it from this module.  SEARCH: gui-tk-table
from ..analysis.tablerows import build_mass_table_rows  # noqa: E402,F401


def _fit_label(canvas, x, y, text, color, font, anchor="s", pad=5):
    """Create a text item and nudge it fully inside the canvas.

    SEARCH: gui-tk
    Labels near the plot edges used to press against (or clip at) the canvas
    border; this keeps every label at least ``pad`` px away from all four
    edges after creation (v0.5.1 display-area tweak).
    """
    item = canvas.create_text(x, y, text=text, fill=color, anchor=anchor,
                              font=font)
    try:
        w = canvas.winfo_width() or 800
        h = canvas.winfo_height() or 300
        box = canvas.bbox(item)
    except Exception:
        return item
    if not box:
        return item
    bx0, by0, bx1, by1 = box
    dx = dy = 0
    if bx1 > w - pad:
        dx = (w - pad) - bx1
    elif bx0 < pad:
        dx = pad - bx0
    if by0 < pad:
        dy = pad - by0
    elif by1 > h - pad:
        dy = (h - pad) - by1
    if dx or dy:
        canvas.move(item, dx, dy)
    return item


# --------------------------------------------------------------------------
# chromatogram canvas: TIC + selection + pins + zoom
# --------------------------------------------------------------------------
class ChromatogramCanvas(tk.Canvas):
    """TIC plot with drag-selection, pin overlays and x-axis zoom.

    SEARCH: gui-tk-chrom
    Interaction model:
      * drag            -> set the analysis time selection (blue band)
      * mouse wheel     -> zoom around the cursor
      * view state      -> ``self.view`` (t0, t1) or None (= full data range)
    """

    MARGIN = dict(l=72, r=30, t=32, b=44)

    def __init__(self, master, on_select=None, on_selection_changed=None, **kw):
        super().__init__(master, bg=_BG_PANEL, highlightthickness=1,
                         highlightbackground=_GRID, **kw)
        self.on_select = on_select
        self.on_selection_changed = on_selection_changed
        self.times: list = []
        self.tic: list = []
        self.pins: list = []
        self.selection = None
        self.view = None            # (t0, t1) or None = full range
        self._drag_start = None
        self._press_px = None
        self._prev_selection = None
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", lambda e: self.reset_zoom())
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", self._wheel)   # Linux
        self.bind("<Button-5>", self._wheel)   # Linux
        self.bind("<Configure>", lambda e: self.draw())  # scaling fix

    # -- data -----------------------------------------------------------
    def set_data(self, times, tic, pins, selection, keep_view=False):
        same = (list(times) == self.times)
        self.times = list(times)
        self.tic = list(tic)
        self.pins = list(pins)
        self.selection = selection
        # v0.2.6: slice re-analysis keeps the user's zoom when the underlying
        # chromatogram source has not changed.
        if not (keep_view and same):
            self.view = None        # new data -> reset zoom
        self.draw()

    def data_bounds(self):
        if not self.times:
            return (0.0, 1.0)
        return (min(self.times), max(self.times))

    # -- zoom -------------------------------------------------------------
    def current_view(self):
        return self.view if self.view else self.data_bounds()

    def zoom(self, action, focus=None):
        """Button zoom: action is "in" or "out" (SEARCH: gui-tk-view).

        Uses :func:`compute_view`; an explicit base view is passed even when
        ``self.view`` is None so that zooming works from the full range
        (the bare-function no-op rule applies only to the pure API).
        """
        if not self.times:
            return
        full = self.data_bounds()
        base = self.view if self.view else full
        self.view = compute_view(full, base, action, focus=focus)
        self.draw()

    def wheel_zoom(self, factor, center_t):
        """Continuous wheel zoom centred on the cursor."""
        if not self.times:
            return
        bounds = self.data_bounds()
        view = self.current_view()
        self.view = zoom_view(view, factor, center_t, bounds)
        self.draw()

    def reset_zoom(self):
        self.view = None
        self.draw()

    def set_view(self, t0, t1):
        """Type-in range: clamp to data bounds and apply as view+selection."""
        if not self.times:
            return False
        full = self.data_bounds()
        new = compute_view(full, self.view, "set", focus=(t0, t1))
        if new[1] - new[0] <= 0:
            return False
        self.view = new
        self.selection = new
        self.draw()
        if self.on_selection_changed:
            self.on_selection_changed(new[0], new[1])
        return True

    # -- geometry ---------------------------------------------------------
    def _bounds(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:      # not yet realised -> sane placeholder
            w, h = 800, 320
        m = self.MARGIN
        return m["l"], m["t"], w - m["r"], h - m["b"]

    def _xscale(self):
        x0, _, x1, _ = self._bounds()
        t0, t1 = self.current_view()
        if t1 <= t0:
            t1 = t0 + 1.0
        return t0, t1, x0, x1

    def _t_to_px(self, t):
        t0, t1, x0, x1 = self._xscale()
        return x0 + (t - t0) / (t1 - t0) * (x1 - x0)

    def _px_to_t(self, px):
        t0, t1, x0, x1 = self._xscale()
        return t0 + (px - x0) / max(1.0, (x1 - x0)) * (t1 - t0)

    # -- drawing ----------------------------------------------------------
    def draw(self):
        self.delete("all")
        _draw_card(self)
        x0, y0, x1, y1 = self._bounds()
        if not self.times:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text="no data",
                             fill=_PLACE)
            return
        v0, v1 = self.current_view()
        # y-scale from data inside the current view; if the window happens
        # to contain no scans, fall back to the global maximum (v0.2.5: the
        # old `else 1.0` flattened the trace against the top of the plot).
        vis = [v for t, v in zip(self.times, self.tic) if v0 <= t <= v1]
        tmax = max(vis) if vis else 0.0
        if tmax <= 0:
            tmax = max(self.tic) if self.tic and max(self.tic) > 0 else 1.0

        # pinned range bands (behind everything)
        for (pa, pb) in self.pins:
            xa, xb = self._t_to_px(pa), self._t_to_px(pb)
            xa = min(max(xa, x0), x1)
            xb = min(max(xb, x0), x1)
            if xb > xa:
                self.create_rectangle(xa, y0, xb, y1, fill=_BG_PIN, outline="")
        # current selection band
        if self.selection:
            sa, sb = self.selection
            xa, xb = self._t_to_px(sa), self._t_to_px(sb)
            xa, xb = min(max(xa, x0), x1), min(max(xb, x0), x1)
            if xb > xa:
                self.create_rectangle(xa, y0, xb, y1, fill=_BG_SEL,
                                      outline=_EDGE_SEL)

        # axes
        self.create_line(x0, y1, x1, y1, fill=_AXIS)
        self.create_line(x0, y0, x0, y1, fill=_AXIS)
        for k in range(6):
            tv = v0 + (v1 - v0) * k / 5.0
            px = self._t_to_px(tv)
            self.create_line(px, y1, px, y1 + 4, fill=_AXIS)
            self.create_text(px, y1 + 14, text=f"{tv:.2f}", fill=_AXIS,
                             font=(UI_FONT_FAMILY, 8))
        self.create_text((x0 + x1) / 2, y1 + 28, text="Retention time (min)",
                         fill=_AXIS, font=(UI_FONT_FAMILY, 8))
        _draw_x_minor_ticks(self, x0, x1, y1)
        _draw_fixed_y_axis(self, x0, y0, x1, y1, tmax)

        # TIC polyline CLIPPED to the visible time window (v0.2.5 fix: the
        # old version mapped every point regardless of the view, so when
        # zoomed in the line was painted across the margins and axis
        # labels and the plot looked scrambled).
        def y_of(v):
            return min(max(y1 - (v / tmax) * (y1 - y0), y0), y1)

        pts = []
        for t, v in zip(self.times, self.tic):
            if v0 <= t <= v1:  # skip points outside the zoom window
                X = min(max(self._t_to_px(t), x0), x1)
                pts.extend([X, y_of(v)])
        if len(pts) >= 4:
            self.create_line(*pts, fill=_EDGE_SEL, width=2, tags=("tic",))
        self.create_text(x0 + 6, y0 + 10, text="TIC", anchor="w",
                         fill=_EDGE_SEL, font=(UI_FONT_FAMILY, 8))
        if self.selection:
            _fit_label(self, (x0 + x1) / 2, y0 + 10,
                       f"selection {self.selection[0]:.2f} - "
                       f"{self.selection[1]:.2f} min  (drag to change)",
                       _EDGE_SEL, (UI_FONT_FAMILY, 8), anchor="s")

    # -- interaction --------------------------------------------------------
    MIN_DRAG_PX = 4  # SEARCH: gui-tk-view — below this a "drag" is a
                     # stray click and must not collapse the selection

    def _press(self, ev):
        self._drag_start = ev.x
        self._press_px = ev.x
        self._prev_selection = self.selection
        t = self._px_to_t(ev.x)
        self.selection = (t, t)
        self.draw()

    def _drag(self, ev):
        if self._drag_start is None:
            return
        a = self._px_to_t(min(self._drag_start, ev.x))
        b = self._px_to_t(max(self._drag_start, ev.x))
        self.selection = (a, b)
        self.draw()

    def _release(self, ev):
        self._drag_start = None
        # v0.2.5 fix: a click without a real drag used to leave a zero-width
        # selection behind, which then poisoned "Set range", pins and the
        # y-scale.  Restore the previous selection instead.
        if abs(ev.x - getattr(self, "_press_px", ev.x)) < self.MIN_DRAG_PX:
            self.selection = self._prev_selection
            self.draw()
            return
        if self.selection and self.on_select:
            self.on_select(*self.selection)
        if self.selection and self.on_selection_changed:
            self.on_selection_changed(*self.selection)

    def _wheel(self, ev):
        """Mouse-wheel zoom centred on the cursor (Windows + Linux)."""
        if not self.times:
            return
        delta = getattr(ev, "delta", 0)
        if delta > 0 or ev.num == 4:
            factor = 1.25
        elif delta < 0 or ev.num == 5:
            factor = 0.8
        else:
            return
        center = self._px_to_t(ev.x)
        self.wheel_zoom(factor, center)


# --------------------------------------------------------------------------
# deconvolved spectrum canvas with hover -> charge envelope highlighting
# --------------------------------------------------------------------------
class SpectrumCanvas(tk.Canvas):
    """Deconvolved spectrum with auto labels and hover/click interaction.

    SEARCH: gui-tk-spec
    Hovering a peak calls ``on_hover(species, charge)``; clicking calls
    ``on_click(species, charge)`` (locks the envelope view).  The hovered
    peak gets a red halo.  LABELS ARE CLAMPED INSIDE THE CANVAS so tall
    peaks near the top never push their label out of view (v0.2.0 fix).
    """

    MARGIN = dict(l=76, r=30, t=36, b=46)
    HOVER_RADIUS = 14

    def __init__(self, master, on_hover=None, on_click=None, **kw):
        super().__init__(master, bg=_BG_PANEL, highlightthickness=1,
                         highlightbackground=_GRID, **kw)
        self.on_hover = on_hover
        self.on_click = on_click
        self.peaks = []        # (mass, intensity, species, charge, label, color)
        self.hover_index = None
        self.lock_index = None
        self._px = []          # cached pixel positions from the last draw
        self.bind("<Motion>", self._motion)
        self.bind("<Button-1>", self._click)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Configure>", lambda e: self.draw())  # scaling fix

    def set_peaks(self, peaks):
        self.peaks = list(peaks)
        self.hover_index = None
        self.lock_index = None
        self.draw()

    # -- geometry ---------------------------------------------------------
    def _bounds(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            w, h = 700, 300
        m = self.MARGIN
        return m["l"], m["t"], w - m["r"], h - m["b"]

    def _scales(self):
        x0, y0, x1, y1 = self._bounds()
        if not self.peaks:
            return x0, y0, x1, y1, 0.0, 1.0, 1.0
        mmax = max(p[0] for p in self.peaks)
        mmin = min(0.0, min(p[0] for p in self.peaks))
        imax = max(p[1] for p in self.peaks) or 1.0
        mx0, mx1 = mmin * 0.98, mmax * 1.02

        def px(m):
            return x0 + (m - mx0) / max(1e-9, mx1 - mx0) * (x1 - x0)

        def py(v):
            return y1 - (v / imax) * (y1 - y0)

        return x0, y0, x1, y1, px, py, imax

    # -- drawing ------------------------------------------------------------
    def draw(self):
        self.delete("all")
        _draw_card(self)
        x0, y0, x1, y1 = self._bounds()
        self._px = []
        if not self.peaks:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2,
                             text="no deconvolved peaks", fill=_PLACE)
            return
        _, _, _, _, px, py, imax = self._scales()

        self.create_line(x0, y1, x1, y1, fill=_AXIS)
        self.create_line(x0, y0, x0, y1, fill=_AXIS)
        _draw_fixed_y_axis(self, x0, y0, x1, y1, imax)
        mmax = max(p[0] for p in self.peaks)
        mmin = min(0.0, min(p[0] for p in self.peaks))
        mx0, mx1 = mmin * 0.98, mmax * 1.02
        for k in range(6):
            mv = mx0 + (mx1 - mx0) * k / 5.0
            self.create_text(px(mv), y1 + 14, text=f"{mv:,.0f}", fill=_AXIS)
        self.create_text((x0 + x1) / 2, y1 + 30, text="Neutral mass (Da)",
                         fill=_AXIS)
        _draw_x_minor_ticks(self, x0, x1, y1)

        for i, (mass, inten, sp, charge, label, color) in enumerate(self.peaks):
            X, Y = px(mass), py(inten)
            self._px.append((X, Y, sp, charge, i))
            hovered = (i == self.hover_index)
            locked = (i == self.lock_index)
            # stem + marker
            self.create_line(X, y1, X, Y, fill=color, width=2)
            if hovered or locked:
                r = 8
                self.create_oval(X - r, Y - r, X + r, Y + r,
                                 outline=_HILITE, width=2)
            r = 4
            self.create_oval(X - r, Y - r, X + r, Y + r, fill=color,
                             outline=_AXIS)
            # label, edge-fitted and slightly smaller (v0.5.1 display tweak)
            font = (UI_FONT_FAMILY, 7, "bold") if (hovered or locked) \
                else (UI_FONT_FAMILY, 7)
            _fit_label(self, X, max(Y - 10, y0 + 6), label,
                       _HILITE if hovered else color, font, anchor="s")

    # -- interaction ----------------------------------------------------------
    def _nearest(self, x, y):
        best, best_d = None, self.HOVER_RADIUS
        for (X, Y, sp, charge, i) in self._px:
            d = ((X - x) ** 2 + (Y - y) ** 2) ** 0.5
            if d < best_d:
                best, best_d = i, d
        return best

    def _set_hover(self, idx):
        if idx != self.hover_index:
            self.hover_index = idx
            self.draw()

    def _motion(self, ev):
        idx = self._nearest(ev.x, ev.y)
        self._set_hover(idx)
        if idx is not None and self.on_hover:
            _X, _Y, sp, charge, _i = self._px[idx]
            self.on_hover(sp, charge)

    def _click(self, ev):
        idx = self._nearest(ev.x, ev.y)
        if idx is not None:
            self.lock_index = idx
            _X, _Y, sp, charge, _i = self._px[idx]
            self.draw()
            if self.on_click:
                self.on_click(sp, charge)


# --------------------------------------------------------------------------
# mass spectrum canvas (m/z of the selected slice)
# --------------------------------------------------------------------------
class MassSpectrumCanvas(tk.Canvas):
    """Centroid mass spectrum (m/z) of the selected slice.

    SEARCH: gui-tk-mz
    Stems per binned m/z; species-coloured when the bin matches a
    charge-filtered peak, grey otherwise; the strongest peaks carry m/z
    labels (chosen by :meth:`TkApp._fill_mz_from_spec`).  Redraws on
    resize like the other canvases (scaling fix).
    """

    MARGIN = dict(l=76, r=30, t=36, b=46)

    def __init__(self, master, **kw):
        super().__init__(master, bg=_BG_PANEL, highlightthickness=1,
                         highlightbackground=_GRID, **kw)
        self.peaks = []  # (mz, intensity, color, label or None)
        self.bind("<Configure>", lambda e: self.draw())

    def set_peaks(self, peaks):
        self.peaks = list(peaks)
        self.draw()

    def _bounds(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            w, h = 700, 240
        m = self.MARGIN
        return m["l"], m["t"], w - m["r"], h - m["b"]

    def draw(self):
        self.delete("all")
        _draw_card(self)
        x0, y0, x1, y1 = self._bounds()
        if not self.peaks:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2,
                             text="no mass spectrum (select a slice)",
                             fill=_PLACE)
            return
        mz0 = min(p[0] for p in self.peaks)
        mz1 = max(p[0] for p in self.peaks)
        imax = max(p[1] for p in self.peaks) or 1.0
        pad = max(1.0, (mz1 - mz0) * 0.02)
        mz0, mz1 = mz0 - pad, mz1 + pad

        def px(m):
            return x0 + (m - mz0) / max(1e-9, mz1 - mz0) * (x1 - x0)

        def py(v):
            return y1 - (v / imax) * (y1 - y0)

        self.create_line(x0, y1, x1, y1, fill=_AXIS)
        self.create_line(x0, y0, x0, y1, fill=_AXIS)
        _draw_fixed_y_axis(self, x0, y0, x1, y1, imax)
        for k in range(6):
            mv = mz0 + (mz1 - mz0) * k / 5.0
            self.create_text(px(mv), y1 + 14, text=f"{mv:,.1f}",
                             fill=_AXIS, font=(UI_FONT_FAMILY, 8))
        self.create_text((x0 + x1) / 2, y1 + 30, text="m/z", fill=_AXIS,
                         font=(UI_FONT_FAMILY, 8))
        _draw_x_minor_ticks(self, x0, x1, y1)
        self.create_text(x0 + 6, y0 + 8, text="MS1 (slice)", anchor="w",
                         fill=_EDGE_SEL, font=(UI_FONT_FAMILY, 7, "bold"))
        for mz, inten, color, label in self.peaks:
            X, Y = px(mz), py(inten)
            self.create_line(X, y1, X, Y, fill=color, width=1)
            if label:
                _fit_label(self, X, max(Y - 6, y0 + 8), label, color,
                           (UI_FONT_FAMILY, 7), anchor="s")


# --------------------------------------------------------------------------
# charge envelope canvas
# --------------------------------------------------------------------------
class EnvelopeCanvas(tk.Canvas):
    """Charge envelope of one species: charge state vs intensity.

    SEARCH: gui-tk-env
    Every point is labelled with its charge state (``z=NN+``) and its
    representative m/z (requirement: label the charge envelope).  Vertical
    dashed lines mark the user's min/max charge bounds (requirement #1).
    The charge state matching the hovered deconvolved peak is highlighted
    in red (requirement: hover -> envelope highlight).
    """

    MARGIN = dict(l=72, r=30, t=36, b=48)

    def __init__(self, master, **kw):
        super().__init__(master, bg=_BG_PANEL, highlightthickness=1,
                         highlightbackground=_GRID, **kw)
        self.env: dict = {}          # {z: {inten, mz, n}}
        self.title_text = "Charge envelope - hover a deconvolved peak"
        self.bounds = (0, 60)
        self.highlight_z = None
        self.scale = None            # fixed (z0, z1, imax) across hovers
        self.bind("<Configure>", lambda e: self.draw())  # scaling fix

    def set_envelope(self, env, title, bounds, highlight_z=None, scale=None):
        """Update the view.

        ``scale`` is a fixed (z0, z1, imax) axis range shared by *all*
        species envelopes: hover-highlighting then never rescales the view
        (v0.2.2: "keep the charge envelope zoom the same").  When None the
        range is derived from this envelope only.
        """
        self.env = dict(env)
        self.title_text = title
        self.bounds = bounds
        self.highlight_z = highlight_z
        self.scale = scale
        self.draw()

    def _bounds_px(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            w, h = 700, 260
        m = self.MARGIN
        return m["l"], m["t"], w - m["r"], h - m["b"]

    def draw(self):
        self.delete("all")
        _draw_card(self)
        x0, y0, x1, y1 = self._bounds_px()
        _fit_label(self, (x0 + x1) / 2, y0 - 12 if y0 > 14 else 8,
                   self.title_text, _AXIS,
                   (UI_FONT_FAMILY, 8, "bold"), anchor="s")
        if not self.env:
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2,
                             text="no envelope (load data / hover a peak)",
                             fill=_PLACE)
            return
        zs = sorted(self.env)
        if self.scale:
            z0, z1, imax = self.scale
        else:
            z0, z1 = min(zs) - 1, max(zs) + 1
            imax = max(e["inten"] for e in self.env.values()) or 1.0

        def px(z):
            return x0 + (z - z0) / max(1e-9, z1 - z0) * (x1 - x0)

        def py(v):
            return y1 - (v / imax) * (y1 - y0)

        # axes
        self.create_line(x0, y1, x1, y1, fill=_AXIS)
        self.create_line(x0, y0, x0, y1, fill=_AXIS)
        self.create_text((x0 + x1) / 2, y1 + 26, text="charge state z",
                         fill=_AXIS)
        _draw_fixed_y_axis(self, x0, y0, x1, y1, imax)

        # min/max charge bound lines (requirement #1, editable in the GUI)
        for bval, lab in ((self.bounds[0], "min z"), (self.bounds[1], "max z")):
            if z0 <= bval <= z1:
                X = px(bval)
                self.create_line(X, y0, X, y1, fill=_BOUND, width=1,
                                 dash=(4, 3))
                self.create_text(X, y0 + 8, text=lab, fill=_BOUND,
                                 font=(UI_FONT_FAMILY, 7))

        # envelope shown as PEAKS (stems from the baseline with a marker at
        # the apex) -- the common native-MS convention; no connecting line
        # between charge states (v0.2.2 user feedback).
        for z in zs:
            e = self.env[z]
            X, Y = px(z), py(e["inten"])
            hot = (z == self.highlight_z)
            color = _HILITE if hot else _EDGE_SEL
            self.create_line(X, y1, X, Y, fill=color, width=3 if hot else 2)
            r = 6 if hot else 4
            self.create_oval(X - r, Y - r, X + r, Y + r, fill=color,
                             outline=_AXIS if not hot else _HILITE)
            # label above: charge state; below: representative m/z
            # (edge-fitted, slightly smaller -- v0.5.1 display tweak)
            _fit_label(self, X, max(Y - r - 4, y0 + 6), f"z={z}+", color,
                       (UI_FONT_FAMILY, 7, "bold" if hot else "normal"),
                       anchor="s")
            _fit_label(self, X, min(Y + r + 4, y1 - 4), f"{e['mz']:,.0f}",
                       _MUTED, (UI_FONT_FAMILY, 7), anchor="n")


# --------------------------------------------------------------------------
# main window
# --------------------------------------------------------------------------
class TkApp:
    def __init__(self, root, open_file=None, synthetic=False):
        self.root = root
        configure_table_style(root)   # before any Treeview is created
        self.cfg = AppConfig.load()
        root.title("UniDec-NativeMS (tkinter)")
        root.geometry("1500x920")
        root.configure(bg=_BG_PANEL)  # matte window background (v0.6.0)
        self.frame_full = None     # un-sliced source frame
        self.res = None
        self.busy = False
        self.envelopes = {}        # species -> {z: {...}}
        self.species_mass = {}     # species -> representative mass
        self.env_scale = None      # fixed axis scale shared by all species
        self.locked = None         # (species, charge) locked by click
        self.current_selection = None  # (t0, t1) of the live slice (v0.2.6)
        self.last_input_path = None
        self.last_frame = None
        self.last_tr = None
        self._redraw_pending = False

        self._build_toolbar()
        self._build_body()
        self._build_menu()
        self._log("Ready.  Help menu: demo data, documentation, install "
                  "guide.  Drag on the "
                  "chromatogram to select a time range; hover deconvolved "
                  "peaks to inspect their charge envelopes.")

        if synthetic:
            self._load_async(synthetic=True)
        elif open_file:
            self._load_async(path=open_file)

    # ------------------------------------------------------------- toolbar
    def _build_toolbar(self):
        bar = ttk.Frame(self.root, padding=4)
        bar.pack(side="top", fill="x")

        def btn(text, cmd):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)

        btn("Open RAW...", self.action_open)
        btn("Batch folder...", self.action_batch)
        # Demo data lives in the Help menu (v0.4.0 shipping layout)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        btn("Apply & re-analyse", self.action_apply)
        btn("Save config", self.action_save)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=4)
        self.var_auto_out = tk.BooleanVar(value=bool(self.cfg.auto_outputs))
        ttk.Checkbutton(bar, text="Auto outputs",
                        variable=self.var_auto_out,
                        command=lambda: setattr(
                            self.cfg, "auto_outputs",
                            bool(self.var_auto_out.get()))).pack(side="left")
        btn("Export...", self.action_export)

        # global analysis parameters (charge bounds live by the envelope view)
        self.vars = {}
        specs = [("snr_sigma", "SNR sigma", 0.5, 20.0, 0.5),
                 ("cov_threshold", "cov r>=", 0.0, 1.0, 0.05),
                 ("mass_min", "mass min", 0, 1e7, 1000.0),
                 ("mass_max", "mass max", 1000, 1e7, 1000.0)]
        for key, label, lo, hi, step in specs:
            ttk.Label(bar, text=label).pack(side="left", padx=(6, 1))
            v = tk.DoubleVar(value=float(getattr(self.cfg, key)))
            tk.Spinbox(bar, from_=lo, to=hi, increment=step, width=7,
                       textvariable=v).pack(side="left")
            self.vars[key] = v

    def _build_body(self):
        body = ttk.PanedWindow(self.root, orient="horizontal")
        body.pack(fill="both", expand=True)

        # ---------------- left: chromatogram + its controls ----------------
        left = ttk.Frame(body)
        body.add(left, weight=1)

        ctrl = ttk.Frame(left)
        ctrl.pack(side="top", fill="x", padx=4, pady=(4, 0))
        ttk.Button(ctrl, text="Zoom in", command=self._zoom_in).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Zoom out", command=self._zoom_out).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Reset zoom", command=self._zoom_reset).pack(side="left", padx=2)
        ttk.Separator(ctrl, orient="vertical").pack(side="left", fill="y", padx=4)
        ttk.Label(ctrl, text="Range:").pack(side="left")
        self.ent_start = tk.Entry(ctrl, width=8)
        self.ent_end = tk.Entry(ctrl, width=8)
        self.ent_start.pack(side="left", padx=(2, 1))
        self.ent_end.pack(side="left", padx=1)
        ttk.Button(ctrl, text="Set range", command=self._set_range).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Deconvolve slice", command=self.action_deconvolve).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Pin selection", command=self.action_pin).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Clear pins", command=self.action_clear_pins).pack(side="left", padx=2)
        ttk.Button(ctrl, text="Adducts...", command=self.action_adducts).pack(side="left", padx=2)

        self.pin_info = ttk.Label(left, text="No pinned ranges.", padding=4)
        self.pin_info.pack(side="top", fill="x")

        # Left column is a vertical PanedWindow (v0.6.0): drag the sash to
        # change the chromatogram / MS1 panel heights.  The chromatogram
        # starts at twice its old height (user request).
        left_paned = ttk.PanedWindow(left, orient="vertical")
        left_paned.pack(side="top", fill="both", expand=True)
        chrom_host = ttk.Frame(left_paned)
        left_paned.add(chrom_host, weight=3)
        mz_host = ttk.Frame(left_paned)
        left_paned.add(mz_host, weight=2)

        self.chrom = ChromatogramCanvas(
            chrom_host, on_select=lambda a, b: None,
            on_selection_changed=self._on_selection_changed,
            width=780, height=400)
        self.chrom.pack(side="top", fill="both", expand=True, padx=4, pady=4)

        # MS1 centroid spectrum directly under the chromatogram (v0.3.2).
        self.mz_plot = MassSpectrumCanvas(mz_host, width=780, height=260)
        self.mz_plot.pack(side="top", fill="both", expand=True,
                          padx=4, pady=(0, 4))

        # ---------------- right: deconvolution / envelope / table ----
        right = ttk.PanedWindow(body, orient="vertical")
        body.add(right, weight=1)

        # TOP: deconvolved chart (neutral mass, auto labels, hover)
        self.spec = SpectrumCanvas(right, on_hover=self._on_hover,
                                   on_click=self._on_click,
                                   width=660, height=260)
        right.add(self.spec, weight=2)

        # MIDDLE: charge envelope + bounds.  Moved here in v0.3.2: the stem
        # plot used to sit under the chromatogram and read as a duplicate MS
        # view; beside the deconvolution it is also where hover
        # highlighting is most useful.
        env_frame = ttk.Frame(right)
        right.add(env_frame, weight=1)
        # Row 1: charge-state bounds (SEARCH: charge-filter)
        bounds_bar = ttk.Frame(env_frame)
        bounds_bar.pack(side="top", fill="x", padx=4, pady=(4, 0))
        ttk.Label(bounds_bar, text="Charge bounds (z):").pack(side="left")
        self.var_minz = tk.IntVar(value=int(self.cfg.min_charge))
        self.var_maxz = tk.IntVar(value=int(self.cfg.max_charge))
        tk.Spinbox(bounds_bar, from_=0, to=200, increment=1, width=5,
                   textvariable=self.var_minz).pack(side="left", padx=(4, 1))
        ttk.Label(bounds_bar, text="to").pack(side="left")
        tk.Spinbox(bounds_bar, from_=1, to=250, increment=1, width=5,
                   textvariable=self.var_maxz).pack(side="left", padx=4)

        # Row 2: peaks-per-envelope bounds (requirement #1 clarification:
        # bound the NUMBER OF PEAKS in an envelope, not just the charge z)
        pk_bar = ttk.Frame(env_frame)
        pk_bar.pack(side="top", fill="x", padx=4, pady=(2, 0))
        ttk.Label(pk_bar, text="Peaks per envelope:").pack(side="left")
        self.var_minpk = tk.IntVar(
            value=int(getattr(self.cfg, "envelope_min_peaks", 2)))
        self.var_maxpk = tk.IntVar(
            value=int(getattr(self.cfg, "envelope_max_peaks", 0)))
        tk.Spinbox(pk_bar, from_=0, to=200, increment=1, width=5,
                   textvariable=self.var_minpk).pack(side="left", padx=(4, 1))
        ttk.Label(pk_bar, text="to").pack(side="left")
        tk.Spinbox(pk_bar, from_=0, to=500, increment=1, width=5,
                   textvariable=self.var_maxpk).pack(side="left", padx=4)
        ttk.Label(pk_bar, text="(0 = no max)", foreground=_MUTED).pack(
            side="left", padx=2)
        ttk.Button(pk_bar, text="Apply bounds & re-analyse",
                   command=self.action_apply_bounds).pack(side="left", padx=6)

        self.env_plot = EnvelopeCanvas(env_frame, width=660, height=200)
        self.env_plot.pack(fill="both", expand=True, padx=4, pady=4)

        # BOTTOM: table grouped by deconvolved mass (v0.2.6)
        tbl_frame = ttk.Frame(right)
        right.add(tbl_frame, weight=1)
        tbl_bar = ttk.Frame(tbl_frame)
        tbl_bar.pack(side="top", fill="x", padx=4, pady=(4, 0))
        ttk.Label(tbl_bar, text="Table",
                  font=(UI_FONT_FAMILY, 9, "bold")).pack(side="left")
        self.var_table_individual = tk.BooleanVar(value=False)
        ttk.Checkbutton(tbl_bar, text="individual peaks",
                        variable=self.var_table_individual,
                        command=self._refill_table_from_res).pack(
            side="left", padx=6)
        self.var_show_filtered = tk.BooleanVar(value=True)
        ttk.Checkbutton(tbl_bar, text="only charge-filtered (kept) peaks",
                        variable=self.var_show_filtered,
                        command=self._refill_table_from_res).pack(
            side="left", padx=6)
        self.table_count = ttk.Label(tbl_bar, text="", foreground=_MUTED)
        self.table_count.pack(side="left", padx=6)

        # Two table modes (v0.2.6): grouped-by-deconvolved-mass (default,
        # RT and charge shown as ranges) and the per-peak detail view.
        self.cols_grouped = ("mass", "rtrange", "zrange", "npeaks", "nadd",
                             "inten", "species")
        self.heads_grouped = {"mass": "Mass (Da)", "rtrange": "RT range (min)",
                              "zrange": "Charge range", "npeaks": "Peaks",
                              "nadd": "Adduct peaks", "inten": "Sum Intensity",
                              "species": "Species"}
        self.widths_grouped = {"mass": 100, "rtrange": 130, "zrange": 100,
                               "npeaks": 60, "nadd": 80, "inten": 100,
                               "species": 70}
        self.cols_individual = ("rt", "mz", "inten", "snr", "z", "mass",
                                "species", "status")
        self.heads_individual = {"rt": "RT (min)", "mz": "m/z",
                                 "inten": "Intensity", "snr": "SNR",
                                 "z": "z", "mass": "Mass (Da)",
                                 "species": "Species", "status": "Status"}
        self.widths_individual = {"rt": 70, "mz": 90, "inten": 95, "snr": 55,
                                  "z": 45, "mass": 95, "species": 65,
                                  "status": 75}
        tbl_wrap = ttk.Frame(tbl_frame)
        tbl_wrap.pack(fill="both", expand=True, padx=4, pady=4)
        self.table = ttk.Treeview(tbl_wrap, columns=self.cols_grouped,
                                  show="headings", height=10,
                                  selectmode="browse")
        yscroll = ttk.Scrollbar(tbl_wrap, orient="vertical",
                                command=self.table.yview)
        xscroll = ttk.Scrollbar(tbl_wrap, orient="horizontal",
                                command=self.table.xview)
        self.table.configure(yscrollcommand=yscroll.set,
                             xscrollcommand=xscroll.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        tbl_wrap.rowconfigure(0, weight=1)
        tbl_wrap.columnconfigure(0, weight=1)
        self._apply_table_columns()

        self.warnings = tk.Text(right, height=5, wrap="word",
                                bg="#fbfbfb", state="disabled")
        right.add(self.warnings, weight=0)

    # --------------------------------------------------------------- menu
    def _build_menu(self):
        """Menu bar (v0.4.0): demo data + help + documentation live here.

        SEARCH: gui
        """
        menubar = tk.Menu(self.root)
        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Demo data (synthetic run)",
                              command=self.action_demo)
        help_menu.add_separator()
        help_menu.add_command(label="Documentation...",
                              command=lambda: self._show_doc("README.md"))
        help_menu.add_command(label="Install guide...",
                              command=lambda: self._show_doc("INSTALL.md"))
        help_menu.add_command(label="Implementation log...",
                              command=lambda: self._show_doc(
                                  "IMPLEMENTATION_LOG.md"))
        help_menu.add_separator()
        help_menu.add_command(label="About UniDec-NativeMS",
                              command=self._about)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menubar)

    def _docs_dir(self):
        """Locate the docs/ folder next to the package (source layout)."""
        pkg = os.path.dirname(os.path.abspath(__file__))
        root = os.path.dirname(pkg)
        for cand in (os.path.join(root, "docs"),
                     os.path.join(os.path.dirname(root), "docs")):
            if os.path.isdir(cand):
                return cand
        return None

    def _show_doc(self, name):
        """Show a docs/ file in a scrollable window (no external viewer)."""
        d = self._docs_dir()
        path = os.path.join(d, name) if d else None
        if path and os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        else:
            text = (f"{name} is not available in this installation.\n\n"
                    "The docs/ folder ships with the source distribution "
                    "(README.md, INSTALL.md, IMPLEMENTATION_LOG.md).")
        win = tk.Toplevel(self.root)
        win.title(f"{name} — UniDec-NativeMS")
        win.geometry("900x680")
        txt = tk.Text(win, wrap="word", padx=8, pady=8)
        ys = ttk.Scrollbar(win, command=txt.yview)
        txt.configure(yscrollcommand=ys.set)
        txt.insert("1.0", text)
        txt.configure(state="disabled")
        txt.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")

    def _about(self):
        from . import __version__
        messagebox.showinfo(
            "About UniDec-NativeMS",
            f"UniDec-NativeMS v{__version__}\n\n"
            "Native mass spectrometry analysis (Thermo RAW) built on UniDec "
            "concepts.\nCharge smoothing / artifact suppression derived from "
            "UniDec\n(Marty et al., Anal. Chem. 2015, 87, 4370, "
            "DOI: 10.1021/acs.analchem.5b00140).\n\n"
            "License: see the 'license' file at the app root.")

    # ------------------------------------------------------------- helpers
    def _log(self, msg):
        self.warnings.configure(state="normal")
        self.warnings.insert("end", msg + "\n")
        self.warnings.see("end")
        self.warnings.configure(state="disabled")

    def _apply_params(self):
        for key, var in self.vars.items():
            try:
                setattr(self.cfg, key, float(var.get()))
            except Exception:
                pass

    # ------------------------------------------------------------- actions
    def action_open(self):
        path = filedialog.askopenfilename(
            title="Open Thermo RAW",
            filetypes=[("Thermo RAW", "*.raw"), ("All files", "*.*")])
        if path:
            self.cfg.last_file = path
            self._load_async(path=path)

    def action_demo(self):
        self._load_async(synthetic=True)

    def action_pin(self):
        if not self.chrom.selection:
            self._log("Drag on the chromatogram (or type a range) first.")
            return
        a, b = self.chrom.selection
        self.cfg.add_pin(float(a), float(b))
        self.cfg.save()
        self._refresh_pins()
        self._log(f"Pinned {a:.2f}-{b:.2f} min (applied to every subsequent load).")
        # v0.6.1: pinning stores the range only; deconvolution stays an
        # explicit click (Deconvolve slice / Apply & re-analyse).

    def action_adducts(self):
        """Adduct list editor (v0.7.0): toggles apply retroactively.

        SEARCH: adducts
        Each row: enable toggle, name, ion mass (Da), max copies.  *Apply &
        update* rewrites ``cfg.adduct_list`` and re-runs the cached analysis,
        so the table / deconvolution / envelope update without reloading.
        """
        from ..config import Adduct
        win = tk.Toplevel(self.root)
        win.title("Adducts — same-species classification")
        win.configure(bg=_BG_PANEL)
        win.geometry("560x400")
        hdr = ttk.Frame(win)
        hdr.pack(side="top", fill="x", padx=8, pady=(8, 0))
        for col, w in (("on", 3), ("name", 10), ("mass (Da)", 11),
                       ("max n", 6), ("", 4)):
            ttk.Label(hdr, text=col, width=w).pack(side="left")
        body = ttk.Frame(win)
        body.pack(side="top", fill="both", expand=True, padx=8, pady=4)
        rows = []

        def add_row(name="", mass=0.0, enabled=True, n_max=2):
            f = ttk.Frame(body)
            f.pack(side="top", fill="x", pady=1)
            var_on = tk.BooleanVar(value=bool(enabled))
            tk.Checkbutton(f, variable=var_on).pack(side="left")
            var_name = tk.StringVar(value=name)
            tk.Entry(f, textvariable=var_name, width=10).pack(side="left", padx=2)
            var_mass = tk.StringVar(value=f"{mass:.4f}")
            tk.Entry(f, textvariable=var_mass, width=10).pack(side="left", padx=2)
            var_n = tk.IntVar(value=int(n_max))
            tk.Spinbox(f, from_=1, to=9, width=3,
                       textvariable=var_n).pack(side="left", padx=2)
            rows.append((var_on, var_name, var_mass, var_n, f))

        for a in self.cfg.adduct_list:
            add_row(a.name, a.mass, a.enabled, a.n_max)
        add_row()

        btns = ttk.Frame(win)
        btns.pack(side="bottom", fill="x", padx=8, pady=8)

        def del_row():
            if rows:
                rows.pop()[4].destroy()

        def apply():
            new_list = []
            for var_on, var_name, var_mass, var_n, _f in rows:
                name = var_name.get().strip()
                if not name:
                    continue
                try:
                    mass = float(var_mass.get())
                except ValueError:
                    mass = 0.0
                new_list.append(Adduct(name, mass, bool(var_on.get()),
                                       int(var_n.get())))
            self.cfg.adduct_list = new_list
            self.cfg.save()
            win.destroy()
            self._log("Adduct list updated; re-running analysis ...")
            self._retro_update()

        ttk.Button(btns, text="Add row", command=add_row).pack(side="left", padx=2)
        ttk.Button(btns, text="Remove last",
                   command=del_row).pack(side="left", padx=2)
        ttk.Button(btns, text="Apply & update",
                   command=apply).pack(side="left", padx=6)
        ttk.Button(btns, text="Close", command=win.destroy).pack(side="left", padx=2)

    def _retro_update(self):
        """Re-run the cached analysis so config toggles update views now."""
        if getattr(self, "last_frame", None) is not None:
            self._analyse_async(self.last_frame,
                                getattr(self, "last_tr", None))

    def action_clear_pins(self):
        self.cfg.clear_pins()
        self.cfg.save()
        self._refresh_pins()
        self._log("All pinned ranges cleared.")

    def action_apply(self):
        self._apply_params()
        if self.frame_full is None:
            self._reload_default()
            return
        # threaded (v0.3.2): re-analysis must never block the UI thread
        self._analyse_async(self.frame_full, self.cfg.active_time_range())

    def _analyse_async(self, frame, tr):
        self.busy = True
        # remember what we analysed so adduct toggles update retroactively
        self.last_frame = frame
        self.last_tr = tr
        self._set_status("Re-analysing ...")

        def work():
            try:
                res = run_analysis(frame, self.cfg, time_range=tr)
                # v0.6.2: the chromatogram source must stay the FULL run even
                # when the analysis ran on a slice -- otherwise the display
                # (and its zoom) gets locked to the slice.
                res.frame_full = self.frame_full if self.frame_full is not None else frame
                res.mz_spec = build_mass_spectrum(res.frame)
                self.root.after(0, self._on_analyse_done, res, None)
            except Exception as exc:
                self.root.after(0, self._on_analyse_done, None, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_analyse_done(self, res, err):
        self.busy = False
        if err:
            self._set_status("Failed")
            self._log(f"Re-analysis failed: {err}")
            return
        self.res = res
        self._display(res)

    def action_apply_bounds(self):
        """Bounds spinboxes -> config -> re-analysis -> envelope redraw.

        Covers both bound families (SEARCH: charge-filter): the charge-state
        window [min_charge, max_charge] and the peaks-per-envelope window
        [envelope_min_peaks, envelope_max_peaks] (0 = no maximum).
        """
        try:
            zmin = int(self.var_minz.get())
            zmax = int(self.var_maxz.get())
            pkmin = int(self.var_minpk.get())
            pkmax = int(self.var_maxpk.get())
        except Exception:
            messagebox.showerror("Bounds", "All bounds must be integers.")
            return
        if zmin >= zmax:
            messagebox.showerror("Bounds", "min charge must be < max charge.")
            return
        if pkmin < 0 or pkmax < 0:
            messagebox.showerror("Bounds", "Peak bounds cannot be negative.")
            return
        if pkmax and pkmin > pkmax:
            messagebox.showerror("Bounds",
                                 "min peaks must be <= max peaks (0 = no max).")
            return
        self.cfg.min_charge = zmin
        self.cfg.max_charge = zmax
        self.cfg.envelope_min_peaks = pkmin
        self.cfg.envelope_max_peaks = pkmax
        self._log(f"Envelope bounds set: z={zmin}..{zmax}, "
                  f"{pkmin}..{pkmax or 'inf'} peaks per envelope "
                  "(re-analysing).")
        self.action_apply()

    def action_save(self):
        self._apply_params()
        path = self.cfg.save()
        self._log(f"Config saved to {path}")

    def action_export(self):
        """Manual export of the current result (SEARCH: outputs)."""
        from ..reporting import generate_outputs
        if self.res is None:
            self._log("Nothing to export - load data first.")
            return
        paths = generate_outputs(self.res, self.last_input_path, self.cfg)
        self._log("Exported: " + (", ".join(os.path.basename(p) for p in paths)
                                 if paths else "(outputs disabled in config)"))

    def _auto_outputs_thread(self, res, path):
        try:
            from ..reporting import generate_outputs
            paths = generate_outputs(res, path, self.cfg)
            self.root.after(0, self._log,
                            "[auto] wrote " + ", ".join(
                                os.path.basename(p) for p in paths))
        except Exception as exc:
            self.root.after(0, self._log,
                            f"[auto] output generation failed: {exc}")

    def action_batch(self):
        folder = filedialog.askdirectory(title="Folder with RAW files")
        if not folder:
            return
        files = discover_raw_files(folder)
        if not files:
            messagebox.showinfo("Batch", "No .raw files found.")
            return
        self._set_status(f"Batch: 0/{len(files)}")
        threading.Thread(target=self._batch_thread, args=(folder, files),
                         daemon=True).start()

    def _batch_thread(self, folder, files):
        ok = 0
        for i, f in enumerate(files, 1):
            self.root.after(0, self._set_status,
                            f"Batch {i}/{len(files)}: {os.path.basename(f)}")
            try:
                frame = load_data(f)
                tr = self.cfg.active_time_range()
                res = run_analysis(frame, self.cfg, time_range=tr)
                stem = os.path.splitext(os.path.basename(f))[0]
                dest = os.path.join(folder, stem + "_nativesms.csv")
                export_csv(res, dest)
                masses = ", ".join(f"{dp.mass:,.0f}" for dp in res.deconv_peaks[:5])
                self.root.after(0, self._log,
                                f"[batch] {os.path.basename(f)}: "
                                f"{len(res.live_peaks)} peaks, masses {masses} Da -> {dest}")
                ok += 1
            except Exception as exc:
                self.root.after(0, self._log, f"[batch] {f}: FAILED {exc}")
        self.root.after(0, self._set_status, f"Batch done {ok}/{len(files)}")
        self.root.after(0, self._log, f"[batch] processed {ok}/{len(files)} files")

    # -------------------------------------------------------------- loading
    def _reload_default(self):
        if self.cfg.last_file and os.path.isfile(self.cfg.last_file):
            self._load_async(path=self.cfg.last_file)
        else:
            self._load_async(synthetic=True)

    def _load_async(self, path=None, synthetic=False):
        if self.busy:
            return
        self.busy = True
        self.last_input_path = path
        self._set_status("Loading ...")

        def work():
            try:
                frame = load_data(path, synthetic=synthetic,
                                  scan_averaging=self.cfg.scan_averaging)
                tr = self.cfg.active_time_range()
                res = run_analysis(frame, self.cfg, time_range=tr)
                res.frame_full = frame
                # heavy binning for the MS1 view happens OFF the UI thread
                res.mz_spec = build_mass_spectrum(res.frame)
                if tr:
                    res.warnings.insert(0, f"Applied time range {tr[0]:.2f}-"
                                           f"{tr[1]:.2f} min (pinned/default).")
                self.root.after(0, self._on_loaded, res, frame, None)
            except Exception as exc:
                self.root.after(0, self._on_loaded, None, None, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_loaded(self, res, frame, err):
        self.busy = False
        if err:
            self._set_status("Failed")
            self._log(f"Load/analysis failed: {err}")
            return
        self.frame_full = frame
        self.last_input_path = frame.path
        self.current_selection = None  # new file -> pinned/default range
        self.last_frame = frame
        self.last_tr = None
        self._display(res)
        self._set_status(f"Loaded {os.path.basename(frame.path)} "
                         f"({len(frame)} scans)")
        # auto-generate report/images/Excel named after the input (v0.3.0)
        if self.cfg.auto_outputs:
            threading.Thread(target=self._auto_outputs_thread,
                             args=(res, frame.path), daemon=True).start()

    # ------------------------------------------------------------- display
    def _display(self, res):
        self.res = res
        colors = {sp: _rgb01(rgb) for sp, rgb in res.colors.items()}
        # The chromatogram always shows the FULL loaded run (frame_full);
        # the zoom state survives slice re-analysis (v0.2.6).
        src = getattr(res, "frame_full", None) or res.frame
        sel = self.current_selection or self.cfg.active_time_range()
        self.chrom.set_data(list(src.times), src.tic(),
                            [p.as_tuple() for p in self.cfg.pinned_ranges],
                            sel, keep_view=True)
        # sync the numeric range entries with the active selection
        if sel:
            self._set_entries(sel[0], sel[1])

        # TOP view: centroid mass spectrum (m/z) of the analysed slice
        self._fill_mz_from_spec(
            getattr(res, "mz_spec", None) or build_mass_spectrum(res.frame), res)

        # deconvolved spectrum peaks (labels: mass + dominant charge)
        peaks = []
        for dp in res.deconv_peaks:
            color = colors.get(dp.species, _MUTED)
            z = dp.dominant_charge
            label = f"{dp.mass:,.0f} Da" + (f" (z={z}+)" if z else "")
            peaks.append((dp.mass, dp.intensity, dp.species, z, label, color))
        self.spec.set_peaks(peaks)

        # charge envelopes per species + representative masses
        self.envelopes = {}
        self.species_mass = {}
        for p in res.live_peaks:
            if p.species >= 0 and p.mass:
                self.species_mass.setdefault(p.species, []).append(p.mass)
        for sp in sorted({dp.species for dp in res.deconv_peaks} | set(res.colors)):
            self.envelopes[sp] = build_envelope(res.live_peaks, sp)
        self.species_mass = {sp: sum(v) / len(v)
                             for sp, v in self.species_mass.items()}
        # Fixed axis scale across ALL species so hover-highlighting keeps the
        # envelope zoom exactly the same (v0.2.2 user feedback).
        zs_all = [z for env in self.envelopes.values() for z in env]
        is_all = [d["inten"] for env in self.envelopes.values()
                  for d in env.values()]
        self.env_scale = ((min(zs_all) - 1, max(zs_all) + 1, max(is_all) or 1.0)
                          if zs_all else None)

        # default envelope view: strongest deconvolved peak's species
        self.locked = None
        if res.deconv_peaks:
            dp = res.deconv_peaks[0]
            self._show_envelope(dp.species, dp.dominant_charge)

        self._fill_table(res, colors)
        self.warnings.configure(state="normal")
        self.warnings.delete("1.0", "end")
        self.warnings.configure(state="disabled")
        for w in res.warnings:
            self._log(w)
        self._refresh_pins()
        # redraw once the windows are realised (scaling fix); coalesced so
        # rapid updates cannot queue up redraws (GUI smoothness, v0.3.0)
        self._schedule_redraw()

    def _schedule_redraw(self):
        """Coalesce redraw requests into a single idle callback."""
        if getattr(self, "_redraw_pending", False):
            return
        self._redraw_pending = True
        self.root.after_idle(self._do_redraw)

    def _do_redraw(self):
        self._redraw_pending = False
        self._redraw_all()

    def _redraw_all(self):
        self.chrom.draw()
        self.mz_plot.draw()
        self.spec.draw()
        self.env_plot.draw()

    MAX_TABLE_ROWS = 5000   # cap keeps Treeview responsive on noisy runs
    MAX_LABELS_MZ = 20      # m/z labels on the mass-spectrum view

    def _refill_table_from_res(self):
        """Checkbox handler: re-fill the table from the current result."""
        if self.res is not None:
            colors = {sp: _rgb01(rgb) for sp, rgb in self.res.colors.items()}
            self._fill_table(self.res, colors)

    def _apply_table_columns(self):
        """Switch Treeview columns between grouped and individual modes."""
        individual = self.var_table_individual.get()
        cols = self.cols_individual if individual else self.cols_grouped
        heads = self.heads_individual if individual else self.heads_grouped
        widths = self.widths_individual if individual else self.widths_grouped
        self.table.configure(columns=cols)
        for c in cols:
            self.table.heading(c, text=heads[c], anchor="e")
            self.table.column(c, width=widths[c], minwidth=40,
                              stretch=True, anchor="e")

    def _fill_table(self, res, colors):
        """Bottom table (SEARCH: gui-tk-table).

        Default mode groups the peaks by their **deconvolved mass**: one row
        per deconvolved peak (species) showing the RT *range* and the
        charge-state *range* of its member peaks, plus peak count and summed
        intensity (v0.2.6 user request).  The "individual peaks" checkbox
        switches to the per-peak detail view (kept-peaks filter + row cap).
        """
        self._apply_table_columns()
        self.table.delete(*self.table.get_children())
        for sp, color in colors.items():
            self.table.tag_configure(f"sp{sp}", foreground=color)

        if self.var_table_individual.get():
            kept = {id(p) for p in res.live_peaks}
            only_kept = getattr(self, "var_show_filtered", None)
            only_kept = only_kept.get() if only_kept is not None else True
            rows = [p for p in res.peaks if (id(p) in kept or not only_kept)]
            rows.sort(key=lambda p: p.rt)
            shown = rows[:self.MAX_TABLE_ROWS]
            for p in shown:
                status = "kept" if id(p) in kept else "filtered"
                tags = ()
                if p.species >= 0 and id(p) in kept:
                    tags = (f"sp{p.species}",)
                self.table.insert("", "end", values=(
                    f"{p.rt:.2f}", f"{p.mz:.4f}", f"{p.intensity:.3g}",
                    f"{p.snr:.0f}",
                    # ASCII dashes: the forced app font (SEARCH: gui) has no
                    # glyph for U+2013/U+2014 on every platform, and Tk's
                    # per-glyph fallback renders them as garbage boxes.
                    p.z if p.z else "-", f"{p.mass:,.0f}" if p.mass else "-",
                    p.species if p.species >= 0 else "-", status), tags=tags)
            suffix = ""
            if len(rows) > len(shown):
                suffix = f" - capped at {self.MAX_TABLE_ROWS}"
            self.table_count.configure(
                text=f"showing {len(shown)} of {len(rows)} peaks{suffix}")
            return

        # grouped mode: one row per deconvolved mass
        rows = build_mass_table_rows(res.deconv_peaks, res.live_peaks)
        rows.sort(key=lambda r: -r["inten"])
        for r in rows:
            rt_txt = (f"{r['rt0']:.2f} - {r['rt1']:.2f}"
                      if r["rt1"] - r["rt0"] > 0.005 else f"{r['rt0']:.2f}")
            if r["z0"] is None:
                z_txt = "-"
            elif r["z1"] > r["z0"]:
                z_txt = f"{r['z0']} - {r['z1']}"
            else:
                z_txt = f"z={r['z0']}"
            values = (f"{r['mass']:,.0f}", rt_txt, z_txt, str(r["n"]),
                      str(r.get("n_adduct", 0)), f"{r['inten']:.3g}",
                      str(r["species"]) if r["species"] >= 0 else "-")
            tags = (f"sp{r['species']}",) if r["species"] >= 0 else ()
            self.table.insert("", "end", values=values, tags=tags)
        self.table_count.configure(
            text=f"{len(rows)} deconvolved masses · "
                 f"{len(res.live_peaks)} peaks in slice")

    def _fill_mz_from_spec(self, spec, res):
        """Map a binned MS1 spectrum onto the canvas (SEARCH: gui-tk-mz).

        Used both after a deconvolution (``res`` set) and after a cheap
        slice selection (``res`` may be None -> neutral grey bins, v0.6.1):
        all scans of the slice are bin-summed (:func:`build_mass_spectrum`);
        each bin is coloured by its species when it matches a charge-filtered
        peak (nearest live peak within 0.08 Da / 30 ppm), grey otherwise.
        The strongest peaks (top ``MAX_LABELS_MZ`` above 3% of max) get m/z
        labels.
        """
        colors = ({sp: _rgb01(rgb) for sp, rgb in res.colors.items()}
                  if res is not None else {})
        peaks = []
        if spec:
            live = res.live_peaks if res is not None else []
            live_sorted = sorted(live, key=lambda p: p.mz)
            live_mz = [p.mz for p in live_sorted]
            order = sorted(range(len(spec)), key=lambda i: -spec[i][1])
            imax = float(spec[order[0]][1]) if order else 1.0
            labeled = 0
            for i in order:
                mz, inten = float(spec[i][0]), float(spec[i][1])
                color, sp = _MUTED, None
                if live_mz:
                    j = bisect.bisect_left(live_mz, mz)
                    cands = [k for k in (j - 1, j) if 0 <= k < len(live_mz)]
                    if cands:
                        j = min(cands, key=lambda k: abs(live_mz[k] - mz))
                        if abs(live_mz[j] - mz) <= max(0.08, mz * 30e-6):
                            sp = int(live_sorted[j].species)
                            color = colors.get(sp, _MUTED)
                label = None
                if labeled < self.MAX_LABELS_MZ and inten >= 0.03 * imax:
                    label = f"{mz:,.1f}"
                    labeled += 1
                peaks.append((mz, inten, color, label))
            peaks.sort(key=lambda p: p[0])
        self.mz_plot.set_peaks(peaks)

    def _refresh_pins(self):
        if self.res is not None:
            pins = [p.as_tuple() for p in self.cfg.pinned_ranges]
            self.chrom.pins = pins
            self.chrom.draw()
        self.pin_info.configure(text="; ".join(
            f"pin {i + 1}: {p.start_min:.1f}-{p.end_min:.1f} min"
            for i, p in enumerate(self.cfg.pinned_ranges)) or "No pinned ranges.")

    # --------------------------------------------------- envelope hover/click
    def _show_envelope(self, species, highlight_z=None):
        env = self.envelopes.get(species, {})
        mass = self.species_mass.get(species)
        title = (f"Charge envelope - species {species}"
                 + (f" ({mass:,.0f} Da)" if mass else "")
                 + (f"   |   highlighted: z={highlight_z}+" if highlight_z else ""))
        self.env_plot.set_envelope(env, title,
                                   (int(self.cfg.min_charge), int(self.cfg.max_charge)),
                                   highlight_z, scale=self.env_scale)

    def _on_hover(self, species, charge):
        # hovering is transient unless a click locked a species
        if self.locked and self.locked[0] != species:
            return
        self._show_envelope(species, charge)

    def _on_click(self, species, charge):
        self.locked = (species, charge)
        self._show_envelope(species, charge)
        self._log(f"Locked charge envelope: species {species}"
                  + (f" (z={charge}+)" if charge else "")
                  + " - hover other peaks to compare; click again to switch.")

    # --------------------------------------------------- chromatogram controls
    def _zoom_in(self):
        self.chrom.zoom("in")

    def _zoom_out(self):
        self.chrom.zoom("out")

    def _zoom_reset(self):
        self.chrom.reset_zoom()
        b = self.chrom.data_bounds()
        self._set_entries(b[0], b[1])

    def _set_entries(self, a, b):
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, f"{a:.2f}")
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, f"{b:.2f}")

    def _set_range(self):
        """Type-in numeric time range -> view + analysis selection."""
        try:
            a = float(self.ent_start.get())
            b = float(self.ent_end.get())
        except ValueError:
            messagebox.showerror("Range", "Start/End must be numbers (minutes).")
            return
        if not self.chrom.set_view(a, b):
            messagebox.showerror("Range", "Range is outside the loaded data.")
            return
        self._log(f"Range set to {a:.2f}-{b:.2f} min. "
                  "Press 'Pin selection' to keep it, or it applies to the "
                  "current view only.")

    def _on_selection_changed(self, a, b):
        self._set_entries(a, b)
        self.current_selection = (a, b)
        # v0.6.1: a selection only refreshes the MS1 spectrum (cheap binning
        # in a worker thread).  The expensive chain (charge ladder,
        # covariance, deconvolution) runs on an explicit click --
        # "Deconvolve slice" or "Apply & re-analyse" -- to save CPU/memory.
        if self.frame_full is not None and not self.busy:
            self._slice_spec_async(a, b)

    def _slice_spec_async(self, a, b):
        """Bin-sum the selected slice for the MS1 view only (v0.6.1)."""
        self.busy = True
        self._set_status(f"MS1 slice {a:.2f}-{b:.2f} min ...")

        def work():
            try:
                frame = self.frame_full.slice_time(a, b)
                spec = build_mass_spectrum(frame)
                self.root.after(0, self._on_slice_spec, spec, None)
            except Exception as exc:
                self.root.after(0, self._on_slice_spec, None, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _on_slice_spec(self, spec, err):
        self.busy = False
        if err:
            self._set_status("Slice failed")
            self._log(f"MS1 slice failed: {err}")
            return
        self._fill_mz_from_spec(spec, self.res)
        if self.current_selection:
            a, b = self.current_selection
            self._set_status(f"MS1 slice {a:.2f}-{b:.2f} min")

    def action_deconvolve(self):
        """Explicit deconvolution trigger (v0.6.1).

        Runs the full chain over the selected slice (or the pinned/default
        range, or the whole run) -- selection alone no longer does.
        """
        self._apply_params()
        if self.frame_full is None:
            self._reload_default()
            return
        tr = None
        if self.current_selection:
            a, b = self.current_selection
            frame = self.frame_full.slice_time(a, b)
        else:
            frame = self.frame_full
            tr = self.cfg.active_time_range()
        self._analyse_async(frame, tr)

    def _set_status(self, msg):
        self.root.title(f"UniDec-NativeMS (tk) — {msg}")


def main(open_file=None, synthetic=False) -> int:
    """Launch the tkinter GUI (stdlib-only fallback)."""
    root = tk.Tk()
    configure_table_style(root)
    TkApp(root, open_file=open_file, synthetic=synthetic)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
