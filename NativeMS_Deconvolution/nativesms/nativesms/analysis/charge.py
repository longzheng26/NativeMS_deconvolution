"""Charge-state estimation and charge-envelope filtering (requirement #1).

SEARCH: charge-filter
---------------------
Native MS produces far simpler charge envelopes than denatured protein MS,
but noise and contaminants still create *single-species artifacts* -- e.g.
singly-charged detergent/polymer clusters that survive naive peak picking.

Two filters remove them:

1. **Charge bounds** -- each peak's charge state is estimated from the
   isotope spacing of its neighbours in the same scan
   (``z = round(C13_SPACING / delta_mz)``); peaks implying
   ``z < min_charge`` or ``z > max_charge`` are discarded.
2. **Minimum envelope states** -- peaks are grouped by neutral mass
   (``M = z * (m/z - proton)`` within ``mass_group_tol``); a group is kept
   only if it is supported by at least ``min_envelope_states`` *distinct*
   charge states.  A one-off artifact cannot fake a real envelope.

Peaks whose charge cannot be estimated (isolated, no isotope partner) get
``z = None`` and are dropped by the envelope filter by design.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import math

from .. import _mathx as mx

from ..constants import C13_SPACING, PROTON_MASS
from ..config import AppConfig
from .peaks import Peak


@dataclass
class MassGroup:
    """Peaks sharing one neutral mass (a candidate charge envelope)."""
    mass: float
    charges: List[int]
    peak_indices: List[int]

    @property
    def n_states(self) -> int:
        return len(set(self.charges))


def _strong_clusters(peaks: List[Peak], cfg: AppConfig) -> List[List[Peak]]:
    """RT clusters of *strong* peaks only.

    Weak noise peaks occur at every retention time and would chain all
    clusters into one giant blob, burying the real charge ladders.  Keeping
    only peaks above ``ladder_min_intensity_frac`` of the run maximum makes
    the clusters correspond to actual LC peaks (SEARCH: charge-filter).
    """
    if not peaks:
        return []
    imax = max(p.intensity for p in peaks)
    strong = [p for p in peaks if p.intensity >= cfg.ladder_min_intensity_frac * imax]
    window = 3.0 * cfg.rt_merge_tol_min
    clusters: List[List[Peak]] = []
    for p in sorted(strong, key=lambda p: p.rt):
        if clusters and p.rt - clusters[-1][-1].rt <= window:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return clusters


def _build_skeleton(cluster: List[Peak]) -> List[Peak]:
    """Collapse m/z neighbours within 0.5 Da to the most intense member.

    Isotopologue peaks (spacing C13/z < 0.5 Da for z > 2) would otherwise
    break the consecutive-triplet pattern used for charge hypotheses.  The
    isotope pass afterwards re-charges the collapsed members.
    """
    skeleton: List[Peak] = []
    for p in sorted(cluster, key=lambda p: p.mz):
        if skeleton and p.mz - skeleton[-1].mz <= 0.5:
            if p.intensity > skeleton[-1].intensity:
                skeleton[-1] = p
        else:
            skeleton.append(p)
    return skeleton


def _charge_hypotheses(skeleton: List[Peak], cfg: AppConfig) -> List[float]:
    """Neutral masses implied by every valid *pair* of consecutive charges.

    SEARCH: charge-ladder
    For one protein, m/z(z) = M/z + proton.  Take two skeleton peaks a, b
    (ascending m/z, so a carries the higher charge) separated by d and
    *assume* they are consecutive charge states z and z-1.  Then::

        M/(z*(z-1)) = d   and   M/z = m/z_a - proton
        =>  z = (m/z_a - proton)/d + 1 ,   M = z * (m/z_a - proton)

    Keeping only near-integer z within 10% and masses inside the configured
    window yields one mass hypothesis per valid pair.  Pairs -- not
    consecutive triplets -- are used because several protein ladders
    interleave in m/z inside one RT cluster, which breaks triplet walking.
    """
    # (mass, strength) pairs; strength = combined intensity of the pair that
    # produced the hypothesis.  Ranking by strength (instead of truncating by
    # mass) keeps real-protein hypotheses ahead of noise-derived shadows.
    found: List[tuple] = []
    n = len(skeleton)
    for i in range(n):
        a = skeleton[i]
        ma = a.mz - PROTON_MASS
        if ma <= 0:
            continue
        for b in skeleton[i + 1:]:
            d = b.mz - a.mz
            if d <= 0.02:
                continue
            zf = ma / d + 1.0
            z = int(round(zf))
            if z < 2 or z > 200 or abs(zf - z) / zf > 0.10:
                continue
            M = z * ma
            if cfg.mass_min <= M <= cfg.mass_max:
                found.append((M, a.intensity + b.intensity))
    # de-duplicate near-identical hypotheses, keeping the strongest support
    found.sort(key=lambda t: (-t[1], t[0]))
    uniq: List[float] = []
    for m, _strength in found:
        if not uniq or abs(m - uniq[-1]) > 0.5 * cfg.deconv_grid_da:
            uniq.append(m)
    return uniq


def _match_hypothesis(M: float, todo: List[Peak], tol_da: float):
    """Match unassigned peaks against m/z = M/z + proton (O(1) per peak).

    The charge compatible with a peak is obtained by inverting the relation:
    z ~ M / (m/z - proton); only the floor/ceil integers need checking.
    Returns (matches, score) where matches maps peak -> charge (closest z
    wins when a peak is compatible with several charge states).
    """
    matches: dict = {}
    for p in todo:
        denom = p.mz - PROTON_MASS
        if denom <= 0:
            continue
        z_est = M / denom
        best_z, best_err = None, tol_da
        for z in (int(math.floor(z_est)), int(math.ceil(z_est))):
            if 1 <= z <= 200:
                err = abs(p.mz - (M / z + PROTON_MASS))
                if err < best_err:
                    best_z, best_err = z, err
        if best_z is not None:
            matches[id(p)] = (p, best_z)
    score = sum(p.intensity for p, _ in matches.values())
    return matches, score


def _isotope_support(matches: dict, cluster_mz: list,
                     tol: float = 0.015) -> float:
    """Fraction of matched peaks that show a +1 isotopologue at +C13/z.

    This is the discriminator between a true charge hypothesis (M, z) and a
    *shadow* (k*M, k*z): the shadow predicts the isotope satellite at the
    wrong m/z offset, so its support collapses (SEARCH: charge-ladder).
    Peaks without resolved isotopes simply lower every hypothesis's support
    equally; the caller's tie-breakers then decide.
    """
    if not matches or not cluster_mz:
        return 0.0
    hits = 0
    for _key, (p, z) in matches.items():
        target = p.mz + C13_SPACING / z
        j = mx.bisect_left(cluster_mz, target)
        for jj in (j - 1, j):
            if 0 <= jj < len(cluster_mz) and abs(cluster_mz[jj] - target) <= tol:
                hits += 1
                break
    return hits / max(1, len(matches))


def estimate_charges_ladder(peaks: List[Peak], cfg: AppConfig) -> int:
    """Charge-state-ladder estimation (the native-MS workhorse).

    Hypothesis-driven assignment: every valid charge triplet in an RT cluster
    proposes a neutral mass M; each hypothesis is then projected onto *all*
    unassigned peaks (m/z = M/z + proton) and the hypothesis explaining the
    most intensity wins, iteratively.  This stays correct even when several
    protein ladders interleave in m/z -- plain consecutive-triplet walking
    does not (SEARCH: charge-ladder).

    Returns the number of peaks that received a charge state.
    """
    assigned = 0
    for cluster in _strong_clusters(peaks, cfg):
        if len(cluster) < 3:
            continue
        skeleton = _build_skeleton(cluster)
        hypotheses = _charge_hypotheses(skeleton, cfg)
        if not hypotheses:
            continue
        cluster_mz = sorted(p.mz for p in cluster)
        todo = [p for p in skeleton if p.z is None]
        # SEARCH: charge-ladder
        # Hypotheses whose tight re-match assigns nothing are rejected and
        # skipped: without this the same non-productive hypothesis can win
        # the loop forever (todo never shrinks).  Every iteration now either
        # assigns at least one peak or removes one hypothesis, so the loop
        # always terminates.
        rejected = set()
        while todo:
            best, best_key = None, None
            for M in hypotheses:
                if M in rejected:
                    continue
                matches, _score = _match_hypothesis(M, todo, tol_da=0.12)
                # Charge-bound eligibility: a hypothesis whose matches fall
                # outside the user's plausible charge window is a *shadow*
                # (e.g. M' = k*M at z' = k*z explains the same peaks with
                # implausible charges) and must not win.  Only in-bound
                # matches count, both for eligibility and for the score.
                # (SEARCH: charge-ladder)
                eligible = {k: v for k, v in matches.items()
                            if cfg.min_charge <= v[1] <= cfg.max_charge}
                # v0.7.0: charge states of one species co-elute, so a valid
                # hypothesis may only keep matches inside one RT window.
                # Without this, a shadow mass (e.g. 2*M) that happens to
                # align with *other* species' peaks scores higher and steals
                # them at doubled charges.
                if eligible:
                    rt_lo = min(p.rt for p, _z in eligible.values())
                    rt_win = cfg.rt_merge_tol_min * 4.0
                    eligible = {k: v for k, v in eligible.items()
                                if v[0].rt <= rt_lo + rt_win}
                if len(eligible) < 2:
                    continue
                score = sum(p.intensity for p, _z in eligible.values())
                # Isotope fine structure breaks intensity ties between a true
                # hypothesis and its k-fold shadow.
                supp = _isotope_support(eligible, cluster_mz)
                key = (score * (0.5 + 0.5 * supp), len(eligible), -M)
                if best_key is None or key > best_key:
                    best, best_key = (M, eligible), key
            if best is None:
                break
            M, matches = best
            M_requested = M
            # refine M from the matched peaks, then re-match tightly
            if len(matches) >= 3:
                M = float(mx.median([z * (p.mz - PROTON_MASS)
                                     for p, z in matches.values()]))
                matches, _ = _match_hypothesis(M, todo, tol_da=0.03)
                matches = {k: v for k, v in matches.items()
                           if cfg.min_charge <= v[1] <= cfg.max_charge}
            assigned_before = assigned
            for p, z in matches.values():
                if p.z is None:
                    p.z = z
                    p.mass = z * (p.mz - PROTON_MASS)
                    assigned += 1
            if assigned == assigned_before:
                rejected.add(M_requested)
            todo = [p for p in todo if p.z is None]
        for p in skeleton:
            if p.z is not None and p.mass is None:
                p.mass = p.z * (p.mz - PROTON_MASS)
    return assigned


def estimate_charges_isotopes(peaks: List[Peak], cfg: AppConfig) -> int:
    """Isotope-spacing estimation (secondary; needs resolved 13C peaks).

    Two peaks can only be isotopologues of the same ion if they are close
    in *both* m/z (spacing <= C13_SPACING) and RT (same LC peak).  For every
    co-eluting pair the implied charge ``z = C13_SPACING / dmz`` is rounded
    to an integer; a consistent integer (within 15%) sets the charge state.
    """
    assigned = 0
    for cluster in _strong_clusters(peaks, cfg):
        ordered = sorted(cluster, key=lambda p: p.mz)
        for a, b in zip(ordered, ordered[1:]):
            dmz = b.mz - a.mz
            if dmz <= 0 or dmz > C13_SPACING:  # can never be an isotope pair
                continue
            z = C13_SPACING / dmz
            zr = int(round(z))
            if 1 <= zr <= 200 and abs(z - zr) / zr < 0.15:
                if a.z is None:
                    a.z, assigned = zr, assigned + 1
                if b.z is None:
                    b.z, assigned = zr, assigned + 1
    for p in peaks:
        if p.z is not None and p.mass is None:
            p.mass = p.z * (p.mz - PROTON_MASS)
    return assigned


def estimate_charges(peaks: List[Peak], cfg: AppConfig) -> None:
    """Assign ``peak.z`` in-place: charge ladder first, isotopes second."""
    estimate_charges_ladder(peaks, cfg)
    estimate_charges_isotopes(peaks, cfg)


def build_mass_groups(peaks: List[Peak], cfg: AppConfig) -> Tuple[List[MassGroup], List[int]]:
    """Group charge-filtered peaks by neutral mass.

    Returns (kept groups, kept peak indices).  Peaks with unknown charge or
    groups with fewer distinct charge states than ``min_envelope_states``,
    or whose member-peak count falls outside
    [``envelope_min_peaks``, ``envelope_max_peaks``] are excluded -- this is
    the artifact removal of requirement #1.
    """
    known = [(i, p) for i, p in enumerate(peaks) if p.z is not None]
    # hard charge bounds
    known = [(i, p) for i, p in known if cfg.min_charge <= p.z <= cfg.max_charge]
    known.sort(key=lambda ip: ip[1].mass)

    groups: List[MassGroup] = []
    for i, p in known:
        if groups and abs(p.mass - groups[-1].mass) <= cfg.mass_group_tol:
            g = groups[-1]
            g.peak_indices.append(i)
            g.charges.append(p.z)
            # running mass centroid keeps grouping stable along a series
            g.mass = (g.mass * len(g.peak_indices) + p.mass) / (len(g.peak_indices) + 1)
        else:
            groups.append(MassGroup(mass=p.mass, charges=[p.z], peak_indices=[i]))

    def _count_ok(g: MassGroup) -> bool:
        """Peak-count bounds per envelope (SEARCH: charge-filter).

        Requirement #1 (clarified): besides the charge-state bounds, the
        *number of peaks* inside an envelope must lie within
        [envelope_min_peaks, envelope_max_peaks].  Too few peaks = noise
        cluster; too many = merged/over-broad artifact.  0 disables the
        maximum.
        """
        n = len(g.peak_indices)
        if cfg.envelope_min_peaks and n < cfg.envelope_min_peaks:
            return False
        if cfg.envelope_max_peaks and n > cfg.envelope_max_peaks:
            return False
        return True

    kept = [g for g in groups
            if g.n_states >= max(2, cfg.min_envelope_states) and _count_ok(g)]
    kept_idx = sorted(i for g in kept for i in g.peak_indices)
    for gi, g in enumerate(kept):
        for i in g.peak_indices:
            peaks[i].group = gi
    return kept, kept_idx
