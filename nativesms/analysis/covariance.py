"""Covariance of peak intensities across time slices (requirement #3).

SEARCH: covariance
------------------
Mechanistic aside: ions of one protein species co-elute, so the intensities
of their charge-state peaks rise and fall *together* across the
chromatographic time axis.  Two peaks whose intensity traces have a low
Pearson correlation over independent time slices almost certainly come from
different species, even if their masses *look* compatible.

Method
  1. Split the analysis window into ``cov_time_bins`` equal time slices.
  2. Build each peak's trace: summed signal within ``mz_tol_ppm`` per slice
     (single pass over scans with bisect windows -- pure Python, see
     SEARCH: numpy-optional).
  3. Pearson correlation matrix over traces -> pairwise covariance score.
  4. Agglomerative clustering (average linkage on 1 - r); clusters whose
     members all score >= ``cov_threshold`` are merged into one species.

The pairwise score matrix is surfaced in the GUI and reports so a human can
overrule a merge when two species co-elute.
"""

from __future__ import annotations

import bisect
import math
from typing import Dict, List, Tuple

from .. import _mathx as mx
from ..config import AppConfig
from ..rawio.base import SpectrumFrame
from .peaks import Peak


def build_traces(frame: SpectrumFrame, peaks: List[Peak],
                 cfg: AppConfig) -> Tuple[List[float], List[List[float]]]:
    """Return (bin_centres, trace_matrix[n_peaks][n_bins]).

    SEARCH: covariance (memory/speed)
    One pass over the scans; per scan each peak is located with two
    bisect calls and only its matching points are accumulated --
    O(scans x (P log n + matched points)) in pure Python.
    """
    if not frame.times or not peaks:
        return [], [[] for _ in peaks]
    t0, t1 = min(frame.times), max(frame.times)
    nb = cfg.cov_time_bins
    edges = [t0 + (t1 - t0) * k / nb for k in range(nb + 1)]
    centres = [0.5 * (edges[k] + edges[k + 1]) for k in range(nb)]
    mat = [[0.0] * nb for _ in peaks]

    order = sorted(range(len(peaks)), key=lambda j: peaks[j].mz)
    sorted_mz = [peaks[j].mz for j in order]
    tf = cfg.mz_tol_ppm * 1e-6

    for i, (mzs, ints) in enumerate(frame.spectra):
        if not mzs:
            continue
        b = min(max(bisect.bisect_left(edges, frame.times[i]) - 1, 0), nb - 1)
        for jj, j in enumerate(order):
            mz_j = sorted_mz[jj]
            a = bisect.bisect_left(mzs, mz_j * (1.0 - tf))
            e = bisect.bisect_right(mzs, mz_j * (1.0 + tf))
            if e > a:
                s = 0.0
                for v in ints[a:e]:
                    s += v
                mat[j][b] += s

    # Light 3-bin moving average (np.convolve-'same' semantics: edges keep
    # dividing by 3 with fewer terms).  Weak envelope-edge states have noisy
    # traces; unsmoothed noise shaves r below the threshold and fragments one
    # species into several.  (SEARCH: covariance)
    if nb >= 3:
        for row in mat:
            sm = [0.0] * nb
            for k in range(nb):
                acc = row[k]
                if k > 0:
                    acc += row[k - 1]
                if k < nb - 1:
                    acc += row[k + 1]
                sm[k] = acc / 3.0
            row[:] = sm
    return centres, mat


def pairwise_scores(traces: List[List[float]]) -> List[List[float]]:
    """Pearson correlation matrix of intensity traces (rows = peaks).

    Zero-variance traces correlate 0 with everything and 1 with themselves
    (same semantics as the previous numpy implementation).
    """
    n = len(traces)
    if n == 0:
        return []
    if n < 2 or (traces and len(traces[0]) < 3):
        return [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    means = [sum(r) / len(r) for r in traces]
    centred = [[v - means[i] for v in row]
               for i, row in enumerate(traces)]
    norms = [math.sqrt(sum(c * c for c in row)) for row in centred]
    r = [[0.0] * n for _ in range(n)]
    for i in range(n):
        r[i][i] = 1.0
        if norms[i] <= 0:
            continue
        ci = centred[i]
        for j in range(i + 1, n):
            if norms[j] <= 0:
                continue
            dot = 0.0
            for a, b in zip(ci, centred[j]):
                dot += a * b
            val = dot / (norms[i] * norms[j])
            val = max(-1.0, min(1.0, val))
            r[i][j] = val
            r[j][i] = val
    return r


def cluster_species(r_matrix: List[List[float]], threshold: float) -> List[int]:
    """Cluster peaks into species: labels 0..k-1 (average linkage, cut at
    1 - threshold).  Pure-Python mirror of the previous numpy version.
    """
    n = len(r_matrix)
    if n == 0:
        return []
    if n == 1:
        return [0]
    D = [[max(0.0, 1.0 - r_matrix[i][j]) for j in range(n)] for i in range(n)]
    for i in range(n):
        D[i][i] = 0.0
    cut = max(1e-9, 1.0 - threshold)

    members: Dict[int, List[int]] = {i: [i] for i in range(n)}
    labels = list(range(n))
    active = list(range(n))
    while len(active) > 1:
        best = None
        for ai in range(len(active)):
            a = active[ai]
            Da = D[a]
            for bj in range(ai + 1, len(active)):
                b = active[bj]
                d = Da[b]
                if best is None or d < best[0]:
                    best = (d, a, b)
        d, a, b = best
        if d > cut:
            break  # next merge would violate the covariance threshold
        na, nb = len(members[a]), len(members[b])
        Da, Db = D[a], D[b]
        for k in active:
            if k == a or k == b:
                continue
            D[a][k] = D[k][a] = (Da[k] * na + Db[k] * nb) / (na + nb)
        D[a][a] = 0.0
        members[a] = members[a] + members[b]
        for m in members[b]:
            labels[m] = a
        members.pop(b)
        active.remove(b)

    uniq = sorted(set(labels))
    remap = {u: i for i, u in enumerate(uniq)}
    return [remap[l] for l in labels]


def species_from_mass_groups(peaks: List[Peak], r_matrix: List[List[float]],
                             cfg: AppConfig) -> Tuple[List[int], List[str]]:
    """Species = mass groups *validated* by covariance (requirement #3).

    * mean pairwise r inside a group >= ``cov_threshold`` -> one species;
    * otherwise the group is *split* by covariance clustering (isobaric
      interference) and a warning is returned.
    """
    labels = [-1] * len(peaks)
    warnings: List[str] = []
    by_group: Dict[int, List[int]] = {}
    for i, p in enumerate(peaks):
        if p.group >= 0:
            by_group.setdefault(p.group, []).append(i)
    next_id = 0
    for _g, idxs in sorted(by_group.items()):
        if len(idxs) == 1:
            labels[idxs[0]] = next_id
            next_id += 1
            continue
        pairs = [r_matrix[i][j] for a_i, i in enumerate(idxs)
                 for j in idxs[a_i + 1:]]
        mean_r = sum(pairs) / len(pairs) if pairs else 0.0
        if mean_r >= cfg.cov_threshold:
            for i in idxs:
                labels[i] = next_id
        else:
            sub = [[r_matrix[i][j] for j in idxs] for i in idxs]
            sub_labels = cluster_species(sub, cfg.cov_threshold)
            n_sub = max(sub_labels) + 1
            for i, sl in zip(idxs, sub_labels):
                labels[i] = next_id + sl
            warnings.append(
                f"Mass group near {peaks[idxs[0]].mass:,.0f} Da has low mean "
                f"covariance (r={mean_r:.2f} < {cfg.cov_threshold}); split into "
                f"{n_sub} species -- possible isobaric interference.")
            next_id += n_sub
        next_id += 1
    return labels, warnings
