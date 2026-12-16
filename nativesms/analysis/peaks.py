"""Peak identification with an absolute SNR threshold (requirement #2).

SEARCH: snr
-----------
Native MS spectra are noisy but simple; a sigma-multiplier threshold on the
*absolute* signal level keeps peak calling stable across samples with
different noise floors.

Algorithm (pure Python — SEARCH: numpy-optional):
  1. Per-spectrum noise estimate: robust sigma = 1.4826 * MAD.
  2. Candidates: local maxima above ``snr_sigma`` * sigma with windowed
     prominence >= ``prominence_frac`` * spectrum max.
  3. Candidates are merged across scans into peaks (greedy RT/m-z
     clustering, streaming scan-by-scan so memory stays O(peaks)).

Tune via AppConfig.snr_sigma / prominence_frac (SEARCH: config).
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .. import _mathx as mx
from ..config import AppConfig
from ..rawio.base import SpectrumFrame


@dataclass
class Peak:
    """One LC-MS peak (merged across scans)."""
    rt: float                 # apex retention time, minutes
    mz: float                 # apex m/z (intensity-weighted mean)
    intensity: float          # summed intensity over member scans
    n_scans: int = 0
    snr: float = 0.0          # peak SNR at apex
    z: Optional[int] = None   # charge state, filled by analysis.charge
    mass: Optional[float] = None  # neutral mass once z known
    species: int = -1         # covariance cluster id
    group: int = -1           # mass-group id
    adduct: str = ""          # adduct type this peak carries (SEARCH: adducts)
    adduct_n: int = 0         # copies of that adduct


def spectrum_noise_sigma(intensities) -> float:
    """Robust per-spectrum noise sigma (1.4826 * MAD)."""
    return mx.mad_sigma(intensities)


def find_spectrum_peaks(mzs, intens, cfg: AppConfig) -> List[Tuple[float, float, float]]:
    """Candidate peaks of one scan: [(mz, intensity, snr), ...].

    SEARCH: snr
    Detection runs on a **valley-aware** series: centroids are binned to
    ``peak_bin_da`` and a zero is inserted wherever the gap to the previous
    occupied bin exceeds ``peak_valley_da`` (the valley a resolved peak pair
    shows in continuous space).  That makes shoulder peaks -- e.g. Na/K
    adduct doublets ~1 Da apart, where the adduct sits lower than its apo
    partner -- detectable local maxima instead of invisible steps between
    taller peaks.  Detected bins snap back to the strongest centroid inside
    the bin, so m/z precision is kept.
    """
    sigma = spectrum_noise_sigma(intens)
    if sigma <= 0 or not intens:
        return []
    threshold = cfg.snr_sigma * sigma
    imax = max(intens)
    prom = max(cfg.prominence_frac * imax, threshold)
    bin_da = float(getattr(cfg, "peak_bin_da", 0.1))
    valley_da = float(getattr(cfg, "peak_valley_da", 0.3))

    bins = {}
    for mz, it in zip(mzs, intens):
        k = int(round(float(mz) / bin_da))
        cur = bins.get(k)
        if cur is None or it > cur[1]:
            bins[k] = (float(mz), float(it))
    ks = sorted(bins)

    # valley-aware series: 0.0 inserted between occupied bins separated by a
    # real gap; `slots` maps every series position back to its bin (None for
    # inserted valleys)
    series, slots = [], []
    for j, k in enumerate(ks):
        if j and (k - ks[j - 1]) * bin_da > valley_da:
            series.append(0.0)
            slots.append(None)
        series.append(bins[k][1])
        slots.append(k)

    idx = mx.local_maxima(series, height=threshold, prominence=prom)
    order = sorted(range(len(mzs)), key=lambda i: mzs[i])
    mzs_sorted = [float(mzs[i]) for i in order]
    out = []
    for i in idx:
        k = slots[i]
        if k is None:
            continue
        mz0, it0 = bins[k]
        lo = bisect.bisect_left(mzs_sorted, mz0 - bin_da)
        hi = bisect.bisect_right(mzs_sorted, mz0 + bin_da)
        best_mz, best_it = mz0, it0
        for j in range(lo, hi):
            cand_it = float(intens[order[j]])
            if cand_it > best_it:
                best_mz, best_it = mzs_sorted[j], cand_it
        out.append((best_mz, best_it, best_it / sigma))
    return out


def detect_peaks(frame: SpectrumFrame, cfg: AppConfig) -> List[Peak]:
    """Per-spectrum detection with **streaming** merge across scans.

    SEARCH: peak-merge (memory)
    Each scan's candidates fold into the peak list immediately: O(peaks)
    memory, identical greedy rule as the batch :func:`merge_points`.
    """
    peaks: List[Peak] = []
    rt_tol = cfg.rt_merge_tol_min
    for t, (mzs, ints) in zip(frame.times, frame.spectra):
        if len(mzs) < 3:
            continue
        t = float(t)
        for mz, inten, snr in find_spectrum_peaks(mzs, ints, cfg):
            placed = False
            for p in reversed(peaks[-40:]):
                tol_mz = abs(mz) * cfg.peak_merge_ppm * 1e-6
                if (abs(p.mz - mz) <= tol_mz
                        and t - p.rt <= rt_tol * 3 and t >= p.rt - rt_tol):
                    w = inten
                    p.mz = (p.mz * p.intensity + mz * w) / (p.intensity + w)
                    p.rt = (p.rt * p.intensity + t * w) / (p.intensity + w)
                    p.intensity += w
                    p.n_scans += 1
                    if snr > p.snr:
                        p.snr = snr
                    placed = True
                    break
            if not placed:
                peaks.append(Peak(rt=t, mz=float(mz), intensity=float(inten),
                                  n_scans=1, snr=float(snr)))
    peaks = _dedupe(peaks, cfg)
    peaks.sort(key=lambda p: p.rt)
    return peaks


def _dedupe(peaks: List[Peak], cfg: AppConfig) -> List[Peak]:
    """Merge duplicate peaks at the same m/z (SEARCH: peak-merge).

    The streaming merge only searches the last 40 opened peaks; on noisy
    runs the window can fill with noise candidates and open a second object
    for the same physical peak.  Sorting by m/z makes duplicates adjacent,
    so a short backward window over the sorted list merges them reliably.
    """
    tol = cfg.peak_merge_ppm * 1e-6
    rt_span = cfg.rt_merge_tol_min * 3
    peaks = sorted(peaks, key=lambda p: (p.mz, p.rt))
    out: List[Peak] = []
    for p in peaks:
        merged = False
        for q in reversed(out[-60:]):
            if (abs(q.mz - p.mz) <= abs(p.mz) * tol
                    and abs(q.rt - p.rt) <= rt_span):
                tot = q.intensity + p.intensity
                q.mz = (q.mz * q.intensity + p.mz * p.intensity) / tot
                q.rt = (q.rt * q.intensity + p.rt * p.intensity) / tot
                q.intensity = tot
                q.n_scans += p.n_scans
                q.snr = max(q.snr, p.snr)
                merged = True
                break
        if not merged:
            out.append(p)
    return out


def merge_points(pts, cfg: AppConfig) -> List[Peak]:
    """Batch variant: merge a pre-collected list of (rt, mz, inten, snr).

    SEARCH: peak-merge
    Kept for API compatibility; :func:`detect_peaks` streams instead.
    The m/z tolerance (``peak_merge_ppm``) must stay below the isotope
    spacing C13/z so isotopologues remain separate peaks.
    """
    pts = sorted(pts, key=lambda p: p[0])
    peaks: List[Peak] = []
    rt_tol = cfg.rt_merge_tol_min
    for rt, mz, inten, snr in pts:
        placed = False
        for p in reversed(peaks[-40:]):
            tol_mz = abs(mz) * cfg.peak_merge_ppm * 1e-6
            if (abs(p.mz - mz) <= tol_mz
                    and rt - p.rt <= rt_tol * 3 and rt >= p.rt - rt_tol):
                w = inten
                p.mz = (p.mz * p.intensity + mz * w) / (p.intensity + w)
                p.rt = (p.rt * p.intensity + rt * w) / (p.intensity + w)
                p.intensity += w
                p.n_scans += 1
                if snr > p.snr:
                    p.snr = snr
                placed = True
                break
        if not placed:
            peaks.append(Peak(rt=float(rt), mz=float(mz),
                              intensity=float(inten), n_scans=1,
                              snr=float(snr)))
    peaks.sort(key=lambda p: p.rt)
    return peaks
