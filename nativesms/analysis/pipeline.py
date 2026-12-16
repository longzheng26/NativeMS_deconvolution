"""End-to-end analysis pipeline for UniDec-NativeMS.

SEARCH: pipeline
----------------
Wires the analysis modules together in the fixed order documented under
SEARCH: pipeline-overview.  :func:`run_analysis` takes a loaded
:class:`~nativesms.rawio.base.SpectrumFrame` plus an :class:`AppConfig`
and returns a :class:`NativeMSAnalysis` holding everything the GUI and the
batch exporter need.

The pipeline never touches the network, the GUI or instrument drivers --
it is pure computation, which is what makes it unit-testable and safe to
run from the CLI in batch mode.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from ..config import AppConfig
from ..rawio.base import SpectrumFrame
from .peaks import Peak, detect_peaks
from .charge import estimate_charges, build_mass_groups, MassGroup
from .covariance import pairwise_scores, build_traces, species_from_mass_groups
from .deconv import deconvolve, pick_deconv_peaks, DeconvPeak
from .labeling import species_colors
from .adducts import apply_adduct_correction
from .artifacts import suppress_artifacts


@dataclass
class NativeMSAnalysis:
    """Everything produced by one :func:`run_analysis` call."""
    frame: SpectrumFrame
    peaks: List[Peak] = field(default_factory=list)            # all detected peaks
    kept_indices: List[int] = field(default_factory=list)      # passed the charge filter
    groups: List[MassGroup] = field(default_factory=list)      # mass groups (envelopes)
    live_peaks: List[Peak] = field(default_factory=list)       # kept peaks (subset of peaks)
    r_matrix: Optional[list] = None                            # pairwise covariance scores
    deconv_masses: list = field(default_factory=list)
    deconv_intensities: list = field(default_factory=list)
    deconv_peaks: List[DeconvPeak] = field(default_factory=list)
    colors: dict = field(default_factory=dict)                 # species id -> RGB
    warnings: List[str] = field(default_factory=list)
    frame_full: object = None   # un-sliced source frame (set by the GUI worker)
    mz_spec: object = None      # precomputed slice mass-spectrum bins (GUI)

    @property
    def n_species(self) -> int:
        return len({p.species for p in self.live_peaks if p.species >= 0})


def run_analysis(frame: SpectrumFrame, cfg: Optional[AppConfig] = None,
                 time_range: Optional[Tuple[float, float]] = None) -> NativeMSAnalysis:
    """Run the full native-MS chain on *frame*.

    Parameters
    ----------
    frame : SpectrumFrame
        Loaded data (already sliced to the pinned/default time range if any).
    cfg : AppConfig
        Tunables; a default config is used when omitted.
    time_range : tuple, optional
        Override the frame's own window (start, end minutes) before analysis.
    """
    cfg = cfg or AppConfig()
    res = NativeMSAnalysis(frame=frame)

    if time_range is not None:
        frame = frame.slice_time(*time_range)
        res.frame = frame
    if not len(frame.times):
        res.warnings.append("No spectra in the selected time range.")
        return res

    # 1. peak identification with absolute SNR threshold   (SEARCH: snr)
    res.peaks = detect_peaks(frame, cfg)
    if not res.peaks:
        res.warnings.append(f"No peaks above {cfg.snr_sigma} sigma. "
                            "Lower the SNR threshold or check the data.")
        return res

    # 2. charge estimation + charge-envelope filter        (SEARCH: charge-filter)
    estimate_charges(res.peaks, cfg)

    # 2a. adduct correction (v0.7.0): reassign adduct-carrying peaks to their
    #     apo neutral mass so adduct series classify as the same species.
    #     SEARCH: adducts
    n_adduct = apply_adduct_correction(res.peaks, cfg)
    if n_adduct:
        enabled = ", ".join(a.name for a in cfg.adduct_list if a.enabled)
        res.warnings.append(
            f"Adducts: {n_adduct} peaks reassigned to apo masses "
            f"(enabled: {enabled or 'none'}, tol {cfg.adduct_tol_da} Da).")

    res.groups, res.kept_indices = build_mass_groups(res.peaks, cfg)
    res.live_peaks = [res.peaks[i] for i in res.kept_indices]
    n_removed = len(res.peaks) - len(res.live_peaks)

    # 2b. charge smoothing + artifact suppression (UniDec-derived)
    #     SEARCH: artifacts
    rep = suppress_artifacts(res.peaks, res.groups, cfg)
    if rep.removed:
        drop = set(rep.removed)
        res.kept_indices = [i for i in res.kept_indices if i not in drop]
        res.live_peaks = [res.peaks[i] for i in res.kept_indices]
        res.warnings.append(
            f"Artifact suppression (UniDec-derived, "
            f"charge smoothing {'on' if cfg.charge_smoothing else 'off'}): "
            f"removed {len(rep.removed)} off-envelope peaks, "
            f"{len(res.live_peaks)} kept.")

    pk_max_txt = cfg.envelope_max_peaks if cfg.envelope_max_peaks else "inf"
    res.warnings.append(
        f"Charge filter (z {cfg.min_charge}..{cfg.max_charge}, "
        f">= {max(2, cfg.min_envelope_states)} envelope states, "
        f"{cfg.envelope_min_peaks}..{pk_max_txt} peaks per envelope): "
        f"{len(res.peaks)} peaks -> {len(res.live_peaks)} kept "
        f"({n_removed} removed as artifacts), {len(res.groups)} envelopes.")
    if not res.live_peaks:
        res.warnings.append("All peaks were removed by the charge filter.")
        return res

    # 3. covariance across time slices -> species labels  (SEARCH: covariance)
    # Species = mass groups validated by trace correlation; low-covariance
    # groups are split (isobaric interference) instead of silently merged.
    _centres, traces = build_traces(frame, res.live_peaks, cfg)
    res.r_matrix = pairwise_scores(traces)
    labels, cov_warnings = species_from_mass_groups(res.live_peaks, res.r_matrix, cfg)
    for p, lab in zip(res.live_peaks, labels):
        p.species = int(lab)
    res.warnings.extend(cov_warnings)

    # 4. deconvolution + peak picking                      (SEARCH: deconv)
    masses, intensities, live, contrib = deconvolve(res.live_peaks, cfg)
    res.deconv_masses, res.deconv_intensities = masses, intensities
    res.deconv_peaks = pick_deconv_peaks(masses, intensities, live, contrib, cfg)

    # 5. stable species colours                            (SEARCH: labeling)
    res.colors = species_colors([p.species for p in res.live_peaks])
    return res


def export_csv(res: NativeMSAnalysis, out_path: str) -> str:
    """Write the peak table + deconvolved spectrum of one analysis to CSV."""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["# UniDec-NativeMS peak table", res.frame.path])
        w.writerow(["rt_min", "mz", "intensity", "snr", "charge", "mass_da",
                    "species", "group"])
        for p in res.peaks:
            w.writerow([f"{p.rt:.3f}", f"{p.mz:.5f}", f"{p.intensity:.4g}",
                        f"{p.snr:.1f}", p.z if p.z is not None else "",
                        f"{p.mass:.2f}" if p.mass else "", p.species, p.group])
        w.writerow([])
        w.writerow(["# deconvolved spectrum"])
        w.writerow(["mass_da", "intensity"])
        for m, i in zip(res.deconv_masses, res.deconv_intensities):
            if i > 0:
                w.writerow([f"{m:.1f}", f"{i:.6g}"])
    return out_path
