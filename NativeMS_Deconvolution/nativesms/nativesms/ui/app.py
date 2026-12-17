"""Main window of the NativeMS Deconvolution chromatogram interface.

SEARCH: gui-main
----------------
Layout::

    +---------------------------------------------------------------+
    | toolbar: Open RAW | Batch folder | Demo | Pin | Clear | Save  |
    +--------------------+------------------------------------------+
    |                    |  deconvolved spectrum (auto labels,      |
    |  TIC/BPC + time    |  species colours)          (req #4)      |
    |  range selector    +------------------------------------------+
    |  + pinned ranges   |  peak table (colour = species)           |
    |  (req #5)          |  + analysis warnings                     |
    +--------------------+------------------------------------------+
    | parameter dock (right): charge bounds, SNR, covariance, mass  |
    | window -- Apply re-analyses with the current file (req #1-3)  |
    +---------------------------------------------------------------+

Pinned time ranges (requirement #5) are stored in AppConfig and re-applied
to every subsequent load; the first pin is the default analysis window.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QDockWidget, QDoubleSpinBox,
                               QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSplitter, QSpinBox,
                               QStatusBar, QTableWidget, QTableWidgetItem,
                               QToolBar, QVBoxLayout, QWidget)
import pyqtgraph as pg

from .. import __version__
from ..config import AppConfig
from ..rawio.loader import discover_raw_files
from .plots import (build_chromatogram, draw_pinned_regions, plot_deconvolved,
                    species_rgb, update_pin_labels)
from .workers import BatchWorker, LoadAnalyseWorker


class MainWindow(QMainWindow):
    def __init__(self, open_file=None, synthetic=False):
        super().__init__()
        self.cfg = AppConfig.load()
        self.res = None
        self.worker = None
        self.batch_worker = None
        self.last_path = None
        self.last_synthetic = False
        self._pinned_items = []

        self.setWindowTitle(f"NativeMS Deconvolution v{__version__}")
        self.resize(1500, 900)

        self._build_toolbar()
        self._build_central()
        self._build_param_dock()
        self.setStatusBar(QStatusBar())

        if synthetic:
            self._start_load(synthetic=True)
        elif open_file:
            self._start_load(path=open_file)

    # ------------------------------------------------------------------ UI
    def _build_toolbar(self):
        tb = QToolBar("Main")
        self.addToolBar(tb)
        self._add_action(tb, "Open RAW...", self.action_open)
        self._add_action(tb, "Batch folder...", self.action_batch)
        self._add_action(tb, "Demo data", self.action_demo)
        tb.addSeparator()
        self._add_action(tb, "Pin time range", self.action_pin)
        self._add_action(tb, "Clear pins", self.action_clear_pins)
        tb.addSeparator()
        self._add_action(tb, "Re-analyse", self.action_reanalyse)
        self._add_action(tb, "Save config", self.action_save_cfg)

    def _add_action(self, tb, text, slot):
        act = QAction(text, self)
        act.triggered.connect(slot)
        tb.addAction(act)
        return act

    def _build_central(self):
        splitter = QSplitter(Qt.Horizontal)

        # left: chromatogram with time-range selector
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        self.chrom_plot, self.tic_curve, self.bpc_curve, self.sel_region = \
            build_chromatogram(left)
        lv.addWidget(self.chrom_plot, stretch=3)
        row = QHBoxLayout()
        self.pin_info = QLabel("No pinned ranges.")
        row.addWidget(self.pin_info)
        self.show_filtered = QCheckBox("Show only charge-filtered peaks")
        self.show_filtered.stateChanged.connect(self._refill_table)
        row.addWidget(self.show_filtered)
        row.addStretch(1)
        lv.addLayout(row)
        splitter.addWidget(left)

        # right: spectrum + table + warnings
        right = QSplitter(Qt.Vertical)
        self.spec_plot = pg.PlotWidget()
        right.addWidget(self.spec_plot)

        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels(
            ["RT (min)", "m/z", "Intensity", "SNR", "z", "Mass (Da)",
             "Species", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        right.addWidget(self.table)

        self.warnings_box = QPlainTextEdit()
        self.warnings_box.setReadOnly(True)
        self.warnings_box.setMaximumHeight(110)
        right.addWidget(self.warnings_box)
        splitter.addWidget(right)
        splitter.setSizes([800, 700])
        self.setCentralWidget(splitter)

    def _build_param_dock(self):
        """Parameter dock (SEARCH: gui-params).

        Every control maps 1:1 onto an AppConfig field; Apply re-runs the
        analysis on the currently loaded data.
        """
        dock = QDockWidget("Native MS parameters", self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        form = QFormLayout(panel)

        def spin(key, lo, hi, step=1, dec=0):
            sb = QDoubleSpinBox() if dec else QSpinBox()
            if dec:
                sb.setRange(float(lo), float(hi))
                sb.setDecimals(dec)
                sb.setSingleStep(float(step))
                sb.setValue(float(getattr(self.cfg, key)))
            else:
                sb.setRange(int(lo), int(hi))
                sb.setSingleStep(int(step))
                sb.setValue(int(getattr(self.cfg, key)))
            return sb

        g1 = QGroupBox("Charge envelope (req #1)")
        f1 = QFormLayout(g1)
        self.sp_minz = spin("min_charge", 0, 200)
        self.sp_maxz = spin("max_charge", 1, 250)
        self.sp_minstates = spin("min_envelope_states", 1, 20)
        # Peaks-per-envelope bounds (SEARCH: charge-filter); 0 = no maximum
        self.sp_minpk = spin("envelope_min_peaks", 0, 200)
        self.sp_maxpk = spin("envelope_max_peaks", 0, 500)
        f1.addRow("Min charge z", self.sp_minz)
        f1.addRow("Max charge z", self.sp_maxz)
        f1.addRow("Min envelope states", self.sp_minstates)
        f1.addRow("Min peaks/envelope", self.sp_minpk)
        f1.addRow("Max peaks/envelope", self.sp_maxpk)

        g2 = QGroupBox("Peak identification (req #2)")
        f2 = QFormLayout(g2)
        self.sp_snr = spin("snr_sigma", 0.5, 20, 0.5, 1)
        self.sp_prom = spin("prominence_frac", 0.0, 0.5, 0.005, 3)
        f2.addRow("SNR threshold (sigma)", self.sp_snr)
        f2.addRow("Prominence (frac)", self.sp_prom)

        g3 = QGroupBox("Covariance / species (req #3)")
        f3 = QFormLayout(g3)
        self.sp_cov = spin("cov_threshold", 0.0, 1.0, 0.05, 2)
        self.sp_bins = spin("cov_time_bins", 5, 200)
        f3.addRow("Correlation threshold", self.sp_cov)
        f3.addRow("Time slices", self.sp_bins)

        g4 = QGroupBox("Mass window")
        f4 = QFormLayout(g4)
        self.sp_mmin = spin("mass_min", 0, 1e7, 1000)
        self.sp_mmax = spin("mass_max", 1000, 1e7, 1000)
        f4.addRow("Mass min (Da)", self.sp_mmin)
        f4.addRow("Mass max (Da)", self.sp_mmax)

        btns = QHBoxLayout()
        b_apply = QPushButton("Apply & re-analyse")
        b_apply.clicked.connect(self.action_reanalyse)
        b_save = QPushButton("Save to config")
        b_save.clicked.connect(self.action_save_cfg)
        btns.addWidget(b_apply)
        btns.addWidget(b_save)

        for g in (g1, g2, g3, g4):
            form.addRow(g)
        form.addRow(btns)
        scroll.setWidget(panel)
        dock.setWidget(scroll)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)

    # ------------------------------------------------------------- actions
    def action_open(self):
        from PySide6.QtWidgets import QFileDialog
        start = self.cfg.last_file or os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Open Thermo RAW",
                                              os.path.dirname(start),
                                              "Thermo RAW (*.raw)")
        if path:
            self.cfg.last_file = path
            self._start_load(path=path)

    def action_batch(self):
        from PySide6.QtWidgets import QFileDialog
        folder = QFileDialog.getExistingDirectory(self, "Folder with RAW files",
                                                  os.path.expanduser("~"))
        if not folder:
            return
        files = discover_raw_files(folder)
        if not files:
            QMessageBox.information(self, "Batch", "No .raw files found.")
            return
        self.batch_worker = BatchWorker(folder, cfg=self.cfg, parent=self)
        self.batch_worker.progress.connect(
            lambda i, n, msg: self.statusBar().showMessage(f"Batch {i}/{n}: {msg}"))
        self.batch_worker.file_done.connect(self._on_batch_file)
        self.batch_worker.finished_all.connect(
            lambda ok, n: (self.statusBar().showMessage(f"Batch done {ok}/{n}"),
                           QMessageBox.information(self, "Batch", f"Processed {ok}/{n} files.")))
        self.batch_worker.start()

    def action_demo(self):
        self._start_load(synthetic=True)

    def action_pin(self):
        """Pin the current selection as a default time range (req #5)."""
        t0, t1 = self.sel_region.getRegion()
        if t1 - t0 < 1e-6:
            self.statusBar().showMessage("Drag the selection region on the chromatogram first.")
            return
        self.cfg.add_pin(float(t0), float(t1))
        self.cfg.save()
        self._redraw_pins()
        self.statusBar().showMessage(
            f"Pinned {t0:.2f}-{t1:.2f} min (applied to every subsequent load).")

    def action_clear_pins(self):
        self.cfg.clear_pins()
        self.cfg.save()
        self._redraw_pins()

    def action_reanalyse(self):
        """Re-run the analysis on the *un-sliced* source frame with new params.

        The worker keeps the full frame on the result (``frame_full``) so a
        changed pinned range can be re-applied without re-reading the RAW.
        """
        self._apply_params_to_cfg()
        src = getattr(self.res, "frame_full", None) if self.res is not None else None
        if src is None:
            if self.last_path and os.path.isfile(self.last_path):
                self._start_load(path=self.last_path)
            else:
                self._start_load(synthetic=True)
            return
        from ..analysis.pipeline import run_analysis
        tr = self.cfg.active_time_range()
        self.res = run_analysis(src, self.cfg, time_range=tr)
        self._display_results()

    def action_save_cfg(self):
        self._apply_params_to_cfg()
        path = self.cfg.save()
        self.statusBar().showMessage(f"Config saved to {path}")

    # -------------------------------------------------------------- loading
    def _apply_params_to_cfg(self):
        self.cfg.min_charge = int(self.sp_minz.value())
        self.cfg.max_charge = int(self.sp_maxz.value())
        self.cfg.min_envelope_states = int(self.sp_minstates.value())
        self.cfg.envelope_min_peaks = int(self.sp_minpk.value())
        self.cfg.envelope_max_peaks = int(self.sp_maxpk.value())
        self.cfg.snr_sigma = float(self.sp_snr.value())
        self.cfg.prominence_frac = float(self.sp_prom.value())
        self.cfg.cov_threshold = float(self.sp_cov.value())
        self.cfg.cov_time_bins = int(self.sp_bins.value())
        self.cfg.mass_min = float(self.sp_mmin.value())
        self.cfg.mass_max = float(self.sp_mmax.value())

    def _start_load(self, path=None, synthetic=False):
        self._apply_params_to_cfg()
        self.last_path = path
        self.last_synthetic = synthetic
        self.worker = LoadAnalyseWorker(path=path, synthetic=synthetic,
                                        cfg=self.cfg, parent=self)
        self.worker.status.connect(lambda m: self.statusBar().showMessage(m))
        self.worker.finished_ok.connect(self._on_loaded)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_loaded(self, res):
        self.res = res
        self._display_results()

    def _on_failed(self, msg):
        QMessageBox.warning(self, "NativeMS Deconvolution", f"Load/analysis failed:\n{msg}")
        self.statusBar().showMessage("Failed.")

    def _on_batch_file(self, path, res):
        name = os.path.basename(path)
        if res is None:
            self.warnings_box.appendPlainText(f"[batch] {name}: FAILED")
            return
        masses = ", ".join(f"{dp.mass:,.0f}" for dp in res.deconv_peaks[:5])
        self.warnings_box.appendPlainText(
            f"[batch] {name}: {len(res.live_peaks)} peaks, "
            f"{res.n_species} species, masses: {masses} Da")

    # ------------------------------------------------------------ display
    def _display_results(self):
        res = self.res
        if res is None:
            return
        frame = res.frame
        # chromatogram
        self.tic_curve.setData(frame.times, frame.tic())
        self.bpc_curve.setData(frame.times, frame.bpc())
        tr = self.cfg.active_time_range()
        if tr:
            self.sel_region.setRegion(tr)
        self._redraw_pins()
        self.chrom_plot.autoRange()
        # spectrum + labels
        plot_deconvolved(self.spec_plot, res)
        # table + warnings
        self._refill_table()
        self.warnings_box.setPlainText("\n".join(res.warnings))
        self.pin_info.setText(
            "; ".join(f"pin {i+1}: {p.start_min:.1f}-{p.end_min:.1f} min"
                      for i, p in enumerate(self.cfg.pinned_ranges)) or "No pinned ranges.")

    def _redraw_pins(self):
        for it in getattr(self, "_pinned_items", []):
            try:
                self.chrom_plot.removeItem(it)
                self.chrom_plot.removeItem(it._label)
            except Exception:
                pass
        self._pinned_items = draw_pinned_regions(self.chrom_plot, self.cfg)
        update_pin_labels(self.chrom_plot, self._pinned_items, self.cfg)

    def _refill_table(self):
        res = self.res
        if res is None:
            return
        only_filtered = self.show_filtered.isChecked()
        rows = []
        kept = set(id(p) for p in res.live_peaks)
        for p in res.peaks:
            if only_filtered and id(p) not in kept:
                continue
            rows.append(p)
        self.table.setRowCount(len(rows))
        for r, p in enumerate(rows):
            vals = [f"{p.rt:.2f}", f"{p.mz:.4f}", f"{p.intensity:.3g}",
                    f"{p.snr:.0f}", str(p.z) if p.z else "-",
                    f"{p.mass:,.0f}" if p.mass else "-",
                    str(p.species) if p.species >= 0 else "-",
                    "kept" if id(p) in kept else "filtered"]
            color = None
            if p.species >= 0 and id(p) in kept:
                rgb = species_rgb(p.species, res.colors)
                color = QColor(*rgb)
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if color is not None:
                    item.setForeground(color)
                self.table.setItem(r, c, item)
        self.table.resizeRowsToContents()


def main(open_file=None, synthetic=False) -> int:
    """Launch the GUI (called from the CLI)."""
    app = QApplication.instance() or QApplication(sys.argv)
    # Arial everywhere (v0.6.0), matching the tkinter GUI
    try:
        from PySide6.QtGui import QFont
        app.setFont(QFont("Arial", 9))
    except Exception:
        pass
    win = MainWindow(open_file=open_file, synthetic=synthetic)
    win.show()
    return app.exec()
