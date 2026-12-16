"""Background workers: single-file load+analyse and folder batch runs.

SEARCH: gui-workers
-------------------
Both workers are QThreads so the GUI never blocks while a RAW file is read
or a folder is processed.  They emit plain Python objects (frames, results,
progress strings) and never touch Qt widgets themselves.
"""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from ..config import AppConfig
from ..rawio.loader import discover_raw_files, load_data
from ..analysis.pipeline import run_analysis, export_csv
import os


class LoadAnalyseWorker(QThread):
    """Load one file (or synthetic data), apply the active time range, analyse."""

    finished_ok = Signal(object)    # NativeMSAnalysis
    failed = Signal(str)
    status = Signal(str)

    def __init__(self, path=None, synthetic=False, cfg=None, parent=None):
        super().__init__(parent)
        self.path = path
        self.synthetic = synthetic
        self.cfg = cfg or AppConfig.load()

    def run(self):
        try:
            self.status.emit(f"Loading {self.path or 'synthetic data'} ...")
            frame = load_data(self.path, synthetic=self.synthetic)
            self.status.emit("Analysing ...")
            tr = self.cfg.active_time_range()
            res = run_analysis(frame, self.cfg, time_range=tr)
            res.frame_full = frame  # keep the un-sliced frame for re-analysis
            if tr:
                res.warnings.insert(0, f"Applied time range {tr[0]:.2f}-{tr[1]:.2f} min "
                                       "(pinned/default).")
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


class BatchWorker(QThread):
    """Process every RAW file in a folder (requirement #5, batch mode)."""

    progress = Signal(int, int, str)   # done, total, message
    file_done = Signal(str, object)    # path, NativeMSAnalysis (or None)
    finished_all = Signal(int, int)    # ok, total

    def __init__(self, folder, out_dir="", recursive=False, stride=1, cfg=None,
                 parent=None):
        super().__init__(parent)
        self.folder = folder
        self.out_dir = out_dir
        self.recursive = recursive
        self.stride = stride
        self.cfg = cfg or AppConfig.load()

    def run(self):
        files = discover_raw_files(self.folder, recursive=self.recursive)
        total = len(files)
        ok = 0
        if self.out_dir:
            os.makedirs(self.out_dir, exist_ok=True)
        from ..reporting import generate_outputs
        for i, f in enumerate(files):
            self.progress.emit(i, total, os.path.basename(f))
            try:
                frame = load_data(f, scan_stride=self.stride,
                                  scan_averaging=self.cfg.scan_averaging)
                tr = self.cfg.active_time_range()
                res = run_analysis(frame, self.cfg, time_range=tr)
                stem = os.path.splitext(os.path.basename(f))[0]
                dest = os.path.join(self.out_dir or os.path.dirname(f) or ".",
                                    stem + "_nativesms.csv")
                export_csv(res, dest)
                # auto report/images/Excel named after the input (v0.3.0)
                generate_outputs(res, f, self.cfg, out_dir=self.out_dir or None)
                self.file_done.emit(f, res)
                ok += 1
            except Exception as exc:
                self.file_done.emit(f, None)
                self.progress.emit(i + 1, total, f"FAILED: {exc}")
        self.progress.emit(total, total, "done")
        self.finished_all.emit(ok, total)
