"""Persistent user configuration for UniDec-NativeMS.

SEARCH: config
--------------
All tunable workflow parameters live in :class:`AppConfig`.  The config is
stored as JSON in the per-user config directory so that *pinned time ranges*
and analysis parameters survive restarts and apply to every subsequent data
load (requirement #5).

How to add a new parameter:
  1. Add a field to :class:`AppConfig` with a sane default.
  2. It is automatically persisted/loaded (dataclasses.asdict round-trip).
  3. Expose it in the GUI parameter dock (``nativesms/ui/app.py``,
     SEARCH: gui-params) and, if it affects analysis, in the pipeline.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple

from .constants import DEFAULT_MASS_MIN, DEFAULT_MASS_MAX

try:  # platformdirs is a hard dep but keep an import-safe fallback
    from platformdirs import user_config_dir

    def _config_dir() -> str:
        return os.path.join(user_config_dir("UniDecNativeMS", appauthor=False), "")
except Exception:  # pragma: no cover
    def _config_dir() -> str:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        if not os.path.isabs(base):  # guard against relative XDG_CONFIG_HOME
            base = os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "UniDecNativeMS") + os.sep

CONFIG_FILENAME = "config.json"


@dataclass
class Adduct:
    """One adduct type in the user-editable adduct list (SEARCH: adducts).

    ``mass`` is the *ion* mass in Da (e.g. Na+ = 22.9892).  An ion carrying
    ``n`` copies of this adduct has neutral-equivalent mass
    ``M_true + n * mass``; the analysis subtracts it back so the peak joins
    the apo species envelope.  ``n_max`` caps how many copies are considered.
    """

    name: str
    mass: float
    enabled: bool = True
    n_max: int = 2


@dataclass
class PinnedRange:
    """A user-pinned analysis time window (requirement #5).

    Pinned ranges are applied automatically to every subsequent data load.
    The first pinned range is used as the default analysis window; all pins
    are drawn on the chromatogram for reference.
    """

    start_min: float
    end_min: float
    label: str = ""

    def as_tuple(self) -> Tuple[float, float]:
        return (float(self.start_min), float(self.end_min))


@dataclass
class AppConfig:
    # ---- adducts (v0.7.0) ----
    # SEARCH: adducts
    # User-editable list; each entry toggleable on/off.  Enabled adducts
    # reassign adduct-carrying peaks to their apo neutral mass before
    # grouping/deconvolution, so adduct series classify as the same species;
    # toggling re-runs the (cached-frame) analysis and updates the table.
    adduct_list: List[Adduct] = field(default_factory=lambda: [
        Adduct("Na+", 22.9892), Adduct("K+", 38.9637), Adduct("NH4+", 18.0338)])
    adduct_tol_da: float = 1.5   # apo-match tolerance for adduct correction

    # ---- charge envelope controls (requirement #1) ----
    # SEARCH: charge-filter
    min_charge: int = 4          # discard peaks implying z < min_charge
    max_charge: int = 60         # discard peaks implying z > max_charge
    min_envelope_states: int = 2  # a mass group needs >= this many distinct z
    # SEARCH: charge-filter
    # Peak-count bounds per charge envelope (user clarification of req #1:
    # the bounds are about the *number of peaks* in an envelope, in addition
    # to the charge-state bounds above).  An envelope whose member-peak count
    # falls outside [envelope_min_peaks, envelope_max_peaks] is removed as an
    # artifact; 0 means "no bound" for the maximum.
    envelope_min_peaks: int = 2
    envelope_max_peaks: int = 0

    # ---- charge smoothing & artifact suppression (UniDec-derived) ----
    # SEARCH: artifacts
    # Mechanisms adapted from UniDec (tools.gsmooth, the z/m-smoothing
    # toggles and the suppression_satellite/topx family; see
    # IMPLEMENTATION_LOG.md entry v0.3.0 for the attribution and the
    # citation UniDec's license requires us to pass on).
    charge_smoothing: bool = True     # smooth intensity across charge states
    charge_smooth_sigma: float = 1.5  # Gaussian sigma in charge-state units
    artifact_suppression: bool = True  # drop peaks off the smooth envelope
    artifact_min_ratio: float = 0.15   # peak < ratio x smoothed profile -> drop
    artifact_topx_frac: float = 0.0    # 0 = off; else drop peaks < frac x group max

    # ---- automatic outputs (HTML report / images / Excel) ----
    # SEARCH: outputs
    # Generated when a file is processed (load, slice-final, batch), named
    # after the input file: <stem>_report.html, <stem>_deconvolution.png,
    # <stem>_charge_envelope.png, <stem>_table.xlsx.
    auto_outputs: bool = True
    out_html: bool = True
    out_images: bool = True
    out_excel: bool = True
    image_scale: float = 3.0          # PNG supersampling factor (high-res)

    # ---- peak identification (requirement #2) ----
    # SEARCH: snr
    snr_sigma: float = 3.0       # peak must exceed noise_mean + snr_sigma*noise_sigma
    prominence_frac: float = 0.02  # local-max prominence as fraction of spectrum max

    # ---- covariance / species grouping (requirement #3) ----
    # SEARCH: covariance
    cov_threshold: float = 0.70  # Pearson r below which two peaks are different species
    cov_time_bins: int = 30      # time slices used to build intensity traces

    # ---- mass windows ----
    mass_min: float = DEFAULT_MASS_MIN
    mass_max: float = DEFAULT_MASS_MAX
    mass_group_tol: float = 50.0   # Da; grouping peaks into one neutral-mass group

    # ---- acquisition / matching ----
    # Peak detection binning (SEARCH: snr): centroids are binned and zero
    # valleys inserted where the m/z gap exceeds peak_valley_da, so resolved
    # shoulder peaks (e.g. adduct doublets ~1 Da apart) become detectable
    # local maxima instead of invisible shoulders between taller peaks.
    peak_bin_da: float = 0.1
    peak_valley_da: float = 0.3
    mz_tol_ppm: float = 60.0     # m/z matching tolerance for XIC extraction & deconvolution
    peak_merge_ppm: float = 20.0  # tighter tolerance when merging per-scan peaks;
                                  # must stay below isotope spacing (C13/z) so that
                                  # isotopologues remain separate peaks (SEARCH: charge-filter)
    rt_merge_tol_min: float = 1.0   # RT tracking window when merging per-scan
                                    # peaks; peaks follow the LC envelope within
                                    # +/-3x this value (SEARCH: peak-merge)
    ladder_min_intensity_frac: float = 0.002
    # Charge estimation only considers peaks at least this fraction of the
    # run's strongest peak.  Weak noise peaks never receive a charge state
    # and are therefore removed by the envelope filter -- exactly the
    # single-species-artifact behaviour of requirement #1.
    # (SEARCH: charge-filter)

    # ---- deconvolution ----
    deconv_grid_da: float = 10.0  # mass grid spacing of the native deconvolution
    deconv_prominence: float = 0.05  # prominence (fraction of max) for deconv peak picking

    # ---- time ranges (requirement #5) ----
    # SEARCH: pinned-ranges
    pinned_ranges: List[PinnedRange] = field(default_factory=list)
    default_time_range: Optional[Tuple[float, float]] = None  # (start, end) minutes

    # ---- misc ----
    output_dir: str = ""
    last_file: str = ""
    scan_averaging: int = 1   # average N consecutive scans at load (memory)

    # ---------------- persistence ----------------
    @property
    def config_path(self) -> str:
        return os.path.join(_config_dir(), CONFIG_FILENAME)

    def save(self, path: Optional[str] = None) -> str:
        path = path or self.config_path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        data = asdict(self)
        data["default_time_range"] = list(self.default_time_range) if self.default_time_range else None
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        return path

    @classmethod
    def load(cls, path: Optional[str] = None) -> "AppConfig":
        path = path or cls().config_path
        cfg = cls()
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                pins = [PinnedRange(**p) for p in data.pop("pinned_ranges", [])]
                dtr = data.pop("default_time_range", None)
                adducts = [Adduct(**a) for a in data.pop("adduct_list", [])]
                for k, v in data.items():
                    if hasattr(cfg, k):
                        setattr(cfg, k, v)
                cfg.pinned_ranges = pins
                cfg.default_time_range = tuple(dtr) if dtr else None
                if adducts:
                    cfg.adduct_list = adducts
            except Exception as exc:  # corrupt config must never brick the app
                print(f"[config] could not read {path}: {exc}; using defaults")
        return cfg

    # ---------------- convenience ----------------
    def active_time_range(self) -> Optional[Tuple[float, float]]:
        """Window to apply on load: first pinned range wins, else default."""
        if self.pinned_ranges:
            return self.pinned_ranges[0].as_tuple()
        return self.default_time_range

    def add_pin(self, start_min: float, end_min: float, label: str = "") -> None:
        if end_min < start_min:
            start_min, end_min = end_min, start_min
        self.pinned_ranges.append(PinnedRange(start_min, end_min, label))

    def clear_pins(self) -> None:
        self.pinned_ranges = []
