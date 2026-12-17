"""Pure-Python math helpers with optional numpy acceleration.

SEARCH: numpy-optional
----------------------
NativeMS Deconvolution runs on a stock Python installation: the analysis core is
pure Python (lists + ``bisect`` + ``math``).  When numpy *is* importable it
is used only where the result is bit-for-bit identical to the pure path
(median/MAD via sorted lists are identical to numpy's for our use; the
heavy per-scan loops stay pure Python but operate on plain lists).

Rule for contributors: **never call numpy directly in analysis modules.**
Add a helper here if you need one, so the numpy-free path keeps working.
"""

from __future__ import annotations

import bisect
import math

try:  # optional accelerator — never required
    import numpy as _np
    HAS_NUMPY = True
except Exception:  # pragma: no cover
    _np = None
    HAS_NUMPY = False


def to_floats(xs):
    """Any array-like -> plain list[float] (numpy arrays included)."""
    if _np is not None and isinstance(xs, _np.ndarray):
        return xs.astype(float).ravel().tolist()
    return [float(v) for v in xs]


def median(xs):
    """Median identical to numpy's (mean of the two middles when even)."""
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    m = s[n // 2]
    return m if n % 2 else 0.5 * (s[n // 2 - 1] + m)


def mad_sigma(xs):
    """Robust noise sigma: 1.4826 * median(|x - median(x)|)."""
    if not xs:
        return 0.0
    med = median(xs)
    return 1.4826 * median([abs(v - med) for v in xs])


def local_maxima(y, height=0.0, prominence=0.0, window=64):
    """Local maxima with height/prominence gates (pure Python).

    SEARCH: snr
    Array *edges* are included (v0.7.0): a peak sitting exactly at index 0
    or n-1 (e.g. the lowest-m/z peak of a narrow crafted spectrum) is a
    local maximum by the usual one-sided comparison; the height and
    prominence gates still apply, so noise edges stay rejected.
    """
    n = len(y)
    out = []
    for i in range(n):
        yi = y[i]
        if yi < height:
            continue
        if i > 0 and yi <= y[i - 1]:
            continue
        if i < n - 1 and yi < y[i + 1]:
            continue
        # array edges: only real maxima (strictly above the single interior
        # neighbour) qualify -- a flat zero edge at prominence 0 is not one
        if i == 0 and n > 1 and not (yi > y[1]):
            continue
        if i == n - 1 and n > 1 and not (yi > y[n - 2]):
            continue
        lo = max(0, i - window)
        hi = min(n, i + window + 1)
        seg = [y[j] for j in range(lo, i)]
        seg.extend(y[j] for j in range(i + 1, hi))
        base = min(seg) if seg else 0.0
        if yi - base >= prominence:
            out.append(i)
    return out


def interp(x, xp, fp):
    """Linear interpolation with end-clamping, np.interp semantics."""
    n = len(xp)
    if n == 0:
        raise ValueError("empty xp")
    if n == 1 or x <= xp[0]:
        return fp[0]
    if x >= xp[-1]:
        return fp[-1]
    j = bisect.bisect_left(xp, x)
    if xp[j] == x:
        return fp[j]
    x0, x1 = xp[j - 1], xp[j]
    y0, y1 = fp[j - 1], fp[j]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def convolve_same(y, kernel):
    """1-D convolution, 'same' length semantics incl. the centre-trim that
    np.convolve('same') needs when the kernel is wider than the signal.
    """
    n = len(y)
    k = len(kernel)
    if n == 0:
        return []
    full = [0.0] * (n + k - 1)
    for i, yi in enumerate(y):
        if yi == 0.0:
            continue
        for j, kj in enumerate(kernel):
            if kj != 0.0:
                full[i + j] += yi * kj
    # trim to input length, centre-aligned (np.convolve 'same' semantics)
    if len(full) > n:
        start = (len(full) - n) // 2
        full = full[start:start + n]
    return full


def gaussian_kernel(sigma):
    radius = max(1, int(4.0 * sigma + 0.5))
    ks = [math.exp(-0.5 * ((x) / sigma) ** 2)
          for x in range(-radius, radius + 1)]
    tot = sum(ks)
    return [v / tot for v in ks]


def bisect_left(xs, x):
    return bisect.bisect_left(xs, x)


def bisect_right(xs, x):
    return bisect.bisect_right(xs, x)
