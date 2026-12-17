"""Pure-python PNG rasteriser + embedded 5x7 bitmap font.

SEARCH: outputs-png
-------------------
No matplotlib/PIL: images are rasterised into an RGB buffer and encoded
with zlib + struct (PNG, colour type 2).  "High resolution" comes from
rendering at a supersampling factor (``AppConfig.image_scale``, default
3x -> ~300 dpi-equivalent for the default page size).  A hard floor of
2K (2560x1440) is enforced regardless of the configured scale, so every
written PNG is at least 2K resolution.  The 5x7 font below
is a compact public-domain-style glyph set; unknown characters render as
space.  Verified visually by rendering a glyph test sheet (see
IMPLEMENTATION_LOG.md entry v0.3.0).
"""

from __future__ import annotations

import struct
import zlib
from typing import List, Optional, Tuple

# ---------------------------------------------------------------- font ----
# glyph = 7 rows of 5 bits (MSB left).  Unknown chars -> space.
_G: dict = {
    " ": (0, 0, 0, 0, 0, 0, 0),
    # punctuation needed by report labels ("z=10+", "22,500", "0.36 - 0.38");
    # unknown chars fall back to space, so these MUST exist (SEARCH: outputs-png)
    "-": (0, 0, 0, 0b01110, 0, 0, 0),
    "+": (0, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0),
    "=": (0, 0, 0b11111, 0, 0b11111, 0, 0),
    ".": (0, 0, 0, 0, 0, 0b00110, 0b00110),
    ",": (0, 0, 0, 0, 0b00110, 0b00110, 0b01100),
    ":": (0, 0b00110, 0b00110, 0, 0b00110, 0b00110, 0),
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111),
    "3": (0b11111, 0b00010, 0b00100, 0b00010, 0b00001, 0b10001, 0b01110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110),
    "6": (0b00110, 0b01000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100),
    "A": (0b01110, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "B": (0b11110, 0b10001, 0b10001, 0b11110, 0b10001, 0b10001, 0b11110),
    "C": (0b01110, 0b10001, 0b10000, 0b10000, 0b10000, 0b10001, 0b01110),
    "D": (0b11110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b11110),
    "E": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b11111),
    "F": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000),
    "G": (0b01110, 0b10001, 0b10000, 0b10111, 0b10001, 0b10001, 0b01111),
    "H": (0b10001, 0b10001, 0b10001, 0b11111, 0b10001, 0b10001, 0b10001),
    "I": (0b01110, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "J": (0b00111, 0b00010, 0b00010, 0b00010, 0b00010, 0b10010, 0b01100),
    "K": (0b10001, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010, 0b10001),
    "L": (0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b10000, 0b11111),
    "M": (0b10001, 0b11011, 0b10101, 0b10101, 0b10001, 0b10001, 0b10001),
    "N": (0b10001, 0b11001, 0b10101, 0b10011, 0b10001, 0b10001, 0b10001),
    "O": (0b01110, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "P": (0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000, 0b10000),
    "Q": (0b01110, 0b10001, 0b10001, 0b10001, 0b10101, 0b10010, 0b01101),
    "R": (0b11110, 0b10001, 0b10001, 0b11110, 0b10100, 0b10010, 0b10001),
    "S": (0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110),
    "T": (0b11111, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100),
    "U": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01110),
    "V": (0b10001, 0b10001, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100),
    "W": (0b10001, 0b10001, 0b10001, 0b10101, 0b10101, 0b11011, 0b10001),
    "X": (0b10001, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001, 0b10001),
    "Y": (0b10001, 0b10001, 0b01010, 0b00100, 0b00100, 0b00100, 0b00100),
    "Z": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b11111),
    "a": (0b00000, 0b00000, 0b01110, 0b00001, 0b01111, 0b10001, 0b01111),
    "b": (0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b10001, 0b11110),
    "c": (0b00000, 0b00000, 0b01111, 0b10000, 0b10000, 0b10000, 0b01111),
    "d": (0b00001, 0b00001, 0b01111, 0b10001, 0b10001, 0b10001, 0b01111),
    "e": (0b00000, 0b00000, 0b01110, 0b10001, 0b11111, 0b10000, 0b01110),
    "f": (0b00110, 0b01001, 0b01000, 0b11110, 0b01000, 0b01000, 0b01000),
    "g": (0b00000, 0b01111, 0b10001, 0b10001, 0b01111, 0b00001, 0b01110),
    "h": (0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b10001, 0b10001),
    "i": (0b00100, 0b00000, 0b01100, 0b00100, 0b00100, 0b00100, 0b01110),
    "j": (0b00010, 0b00000, 0b00110, 0b00010, 0b00010, 0b10010, 0b01100),
    "k": (0b10000, 0b10000, 0b10010, 0b10100, 0b11000, 0b10100, 0b10010),
    "l": (0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "m": (0b00000, 0b00000, 0b11010, 0b10101, 0b10101, 0b10101, 0b10001),
    "n": (0b00000, 0b00000, 0b11110, 0b10001, 0b10001, 0b10001, 0b10001),
    "o": (0b00000, 0b00000, 0b01110, 0b10001, 0b10001, 0b10001, 0b01110),
    "p": (0b00000, 0b11110, 0b10001, 0b10001, 0b11110, 0b10000, 0b10000),
    "q": (0b00000, 0b01111, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001),
    "r": (0b00000, 0b00000, 0b10110, 0b11000, 0b10000, 0b10000, 0b10000),
    "s": (0b00000, 0b00000, 0b01111, 0b10000, 0b01110, 0b00001, 0b11110),
    "t": (0b01000, 0b01000, 0b11110, 0b01000, 0b01000, 0b01001, 0b00110),
    "u": (0b00000, 0b00000, 0b10001, 0b10001, 0b10001, 0b10001, 0b01111),
    "v": (0b00000, 0b00000, 0b10001, 0b10001, 0b10001, 0b01010, 0b00100),
    "w": (0b00000, 0b00000, 0b10001, 0b10001, 0b10101, 0b10101, 0b01010),
    "x": (0b00000, 0b00000, 0b10001, 0b01010, 0b00100, 0b01010, 0b10001),
    "y": (0b00000, 0b00000, 0b10001, 0b10001, 0b01111, 0b00001, 0b01110),
    "z": (0b00000, 0b00000, 0b11111, 0b00010, 0b00100, 0b01000, 0b11111),
    "+": (0, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0),
    "-": (0, 0, 0, 0b11111, 0, 0, 0),
    ".": (0, 0, 0, 0, 0, 0b01100, 0b01100),
    ",": (0, 0, 0, 0, 0b01100, 0b00100, 0b01000),
    ":": (0, 0b01100, 0b01100, 0, 0b01100, 0b01100, 0),
    "/": (0b00001, 0b00010, 0b00010, 0b00100, 0b01000, 0b01000, 0b10000),
    "(": (0b00010, 0b00100, 0b01000, 0b01000, 0b01000, 0b00100, 0b00010),
    ")": (0b01000, 0b00100, 0b00010, 0b00010, 0b00010, 0b00100, 0b01000),
    "%": (0b11001, 0b11010, 0b00010, 0b00100, 0b01000, 0b10110, 0b00110),
    "=": (0, 0, 0b11111, 0, 0b11111, 0, 0),
    "'": (0b00100, 0b00100, 0, 0, 0, 0, 0),
    "!": (0b00100, 0b00100, 0b00100, 0b00100, 0b00100, 0, 0b00100),
    "?": (0b01110, 0b10001, 0b00001, 0b00110, 0b00100, 0, 0b00100),
    "#": (0b01010, 0b11111, 0b01010, 0b01010, 0b11111, 0b01010, 0),
    "&": (0b01100, 0b10010, 0b10100, 0b01000, 0b10101, 0b10010, 0b01101),
    "*": (0, 0b10101, 0b01110, 0b11111, 0b01110, 0b10101, 0),
    "<": (0b00010, 0b00100, 0b01000, 0b10000, 0b01000, 0b00100, 0b00010),
    ">": (0b01000, 0b00100, 0b00010, 0b00001, 0b00010, 0b00100, 0b01000),
    "[": (0b01110, 0b01000, 0b01000, 0b01000, 0b01000, 0b01000, 0b01110),
    "]": (0b01110, 0b00010, 0b00010, 0b00010, 0b00010, 0b00010, 0b01110),
    "_": (0, 0, 0, 0, 0, 0, 0b11111),
    ";": (0, 0b01100, 0b01100, 0, 0b01100, 0b01000, 0b10000),
    '"': (0b01010, 0b01010, 0, 0, 0, 0, 0),
}


class PNG:
    """Tiny RGB rasteriser.  Coordinates are in *device* pixels."""

    def __init__(self, width: int, height: int, bg=(255, 255, 255)):
        self.w, self.h = int(width), int(height)
        self.buf = bytearray(bytes(bg) * (self.w * self.h))

    def _px(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.buf[i] = color[0]
            self.buf[i + 1] = color[1]
            self.buf[i + 2] = color[2]

    def line(self, x0, y0, x1, y1, color, width=1):
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        while True:
            if width <= 1:
                self._px(x0, y0, color)
            else:
                r = width // 2
                for ox in range(-r, r + 1):
                    for oy in range(-r, r + 1):
                        self._px(x0 + ox, y0 + oy, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def circle(self, cx, cy, r, color, fill=True):
        cx, cy, r = int(cx), int(cy), int(r)
        for y in range(cy - r, cy + r + 1):
            for x in range(cx - r, cx + r + 1):
                d2 = (x - cx) ** 2 + (y - cy) ** 2
                if (d2 <= r * r) if fill else (d2 <= r * r and d2 >= (r - 1) ** 2):
                    self._px(x, y, color)

    def text(self, x, y, s, color, scale=1):
        """Draw ``s`` with the 5x7 font; (x, y) is the top-left pixel."""
        cx = int(x)
        for ch in s:
            rows = _G.get(ch, _G[" "])
            for ry in range(7):
                bits = rows[ry]
                for rx in range(5):
                    if bits & (1 << (4 - rx)):
                        for sy in range(scale):
                            for sx in range(scale):
                                self._px(cx + rx * scale + sx,
                                         int(y) + ry * scale + sy, color)
            cx += 6 * scale
        return cx

    def text_width(self, s, scale=1):
        return len(s) * 6 * scale

    def save(self, path) -> str:
        """Encode and write the PNG; returns the path."""
        raw = bytearray()
        stride = self.w * 3
        for y in range(self.h):
            raw.append(0)  # filter type 0 (None)
            raw += self.buf[y * stride:(y + 1) * stride]

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            return c

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
               + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
               + chunk(b"IEND", b""))
        with open(path, "wb") as fh:
            fh.write(png)
        return str(path)


# ------------------------------------------------------------ plotting ----
def _hex_to_rgb(c):
    c = c.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def _frame_axes(png: PNG, x0, y0, x1, y1, color=(51, 51, 51)):
    png.line(x0, y1, x1, y1, color)
    png.line(x0, y0, x0, y1, color)


# Minimum output resolution: every rendered PNG is at least 2K (2560x1440),
# no matter what ``AppConfig.image_scale`` says (SEARCH: outputs-png).
MIN_W, MIN_H = 2560, 1440


def _min_scale(base_w: int, base_h: int, scale: float) -> float:
    """Smallest scale factor that keeps the output at or above 2K."""
    return max(float(scale), MIN_W / base_w, MIN_H / base_h)


def render_deconvolution(res, colors: dict, scale: float = 3.0,
                         title: str = "Deconvolved native mass spectrum"
                         ) -> bytes:
    """High-res PNG bytes of the deconvolved spectrum (SEARCH: outputs-png).

    Output is guaranteed to be at least 2K (2560x1440) resolution.
    """
    scale = _min_scale(1000, 460, scale)
    W, H = int(1000 * scale), int(460 * scale)
    png = PNG(W, H)
    x0, y0, x1, y1 = int(70 * scale), int(36 * scale), W - int(16 * scale), H - int(44 * scale)
    png.text(x0, int(8 * scale), title, (30, 30, 30), max(1, int(scale * 0.8)))
    dps = res.deconv_peaks
    if not dps:
        png.text((x0 + x1) // 2 - int(60 * scale), (y0 + y1) // 2,
                 "no deconvolved peaks", (150, 150, 150), max(1, int(scale)))
        return _encode(png)
    mmax = max(dp.mass for dp in dps)
    mmin = min(0.0, min(dp.mass for dp in dps))
    imax = max(dp.intensity for dp in dps) or 1.0
    mx0, mx1 = mmin * 0.98, mmax * 1.02
    px = lambda m: x0 + (m - mx0) / max(1e-9, mx1 - mx0) * (x1 - x0)
    py = lambda v: y1 - (v / imax) * (y1 - y0) * 0.8
    _frame_axes(png, x0, y0, x1, y1)
    for dp in dps:
        color = _hex_to_rgb(colors.get(dp.species, "#666666"))
        X, Y = px(dp.mass), py(dp.intensity)
        png.line(X, y1, X, Y, color, max(1, int(scale)))
        png.circle(X, Y, int(4 * scale), color)
        z = dp.dominant_charge
        label = f"{dp.mass:,.0f} Da" + (f" (z={z}+)" if z else "")
        sc = max(1, int(scale))
        tw = png.text_width(label, sc)
        # keep the label fully inside the plot area (v0.3.0: right-edge clipping)
        lx = min(max(X - tw // 2, x0 + 2), max(x0 + 2, x1 - tw - 2))
        png.text(lx, max(Y - int(14 * scale), y0 + 2),
                 label, color, sc)
    png.text((x0 + x1) // 2 - int(60 * scale), y1 + int(16 * scale),
             "Neutral mass (Da)", (51, 51, 51), max(1, int(scale)))
    return _encode(png)


def render_envelopes(res, colors: dict, scale: float = 3.0,
                     title: str = "Charge envelopes" ) -> bytes:
    """High-res PNG bytes: every species' envelope overlaid (SEARCH: outputs-png).

    Output is guaranteed to be at least 2K (2560x1440) resolution.
    """
    from ..analysis.envelope import build_envelope
    scale = _min_scale(1000, 420, scale)
    W, H = int(1000 * scale), int(420 * scale)
    png = PNG(W, H)
    x0, y0, x1, y1 = int(70 * scale), int(36 * scale), W - int(16 * scale), H - int(44 * scale)
    png.text(x0, int(8 * scale), title, (30, 30, 30), max(1, int(scale * 0.8)))
    envs = {sp: build_envelope(res.live_peaks, sp)
            for sp in sorted({dp.species for dp in res.deconv_peaks})}
    envs = {sp: e for sp, e in envs.items() if e}
    # representative neutral mass per species (for the legend)
    sp_mass = {}
    for p in res.live_peaks:
        if p.species >= 0 and p.mass:
            sp_mass.setdefault(p.species, []).append(p.mass)
    sp_mass = {sp: sum(v) / len(v) for sp, v in sp_mass.items()}
    if not envs:
        png.text((x0 + x1) // 2 - int(40 * scale), (y0 + y1) // 2,
                 "no envelopes", (150, 150, 150), max(1, int(scale)))
        return _encode(png)
    all_z = [z for e in envs.values() for z in e]
    all_i = [d["inten"] for e in envs.values() for d in e.values()]
    z0, z1 = min(all_z) - 1, max(all_z) + 1
    imax = max(all_i) or 1.0
    px = lambda z: x0 + (z - z0) / max(1e-9, z1 - z0) * (x1 - x0)
    py = lambda v: y1 - (v / imax) * (y1 - y0) * 0.8
    _frame_axes(png, x0, y0, x1, y1)
    # species legend (with representative neutral mass)
    lx = x0 + int(8 * scale)
    for sp, e in envs.items():
        color = _hex_to_rgb(colors.get(sp, "#666666"))
        mass = sp_mass.get(sp)
        txt = (f"species {sp}" + (f" ({mass:,.0f} Da)" if mass else ""))
        png.circle(lx, y0 + int(10 * scale), int(3 * scale), color)
        png.text(lx + int(10 * scale), y0 + int(4 * scale), txt, color,
                 max(1, int(scale)))
        lx += png.text_width(txt, max(1, int(scale))) + int(24 * scale)
    for sp, e in envs.items():
        color = _hex_to_rgb(colors.get(sp, "#666666"))
        for z in sorted(e):
            X, Y = px(z), py(e[z]["inten"])
            png.line(X, y1, X, Y, color, max(1, int(scale)))
            png.circle(X, Y, int(3 * scale), color)
            # label every charge state with its charge and representative
            # m/z (same convention as the GUI envelope view, SEARCH:
            # gui-tk-env).  m/z sits under the apex, clamped inside the plot.
            sc = max(1, int(scale * 0.7))
            lab = f"z={z}+"
            mz = f"{e[z]['mz']:,.0f}"
            png.text(X - png.text_width(lab, sc) // 2,
                     max(Y - int(16 * scale), y0 + 2), lab, color, sc)
            Ylab = min(Y + int(6 * scale), y1 - int(9 * scale))
            png.text(X - png.text_width(mz, sc) // 2, Ylab, mz,
                     (90, 90, 90), sc)
    png.text((x0 + x1) // 2 - int(40 * scale), y1 + int(16 * scale),
             "charge state z", (51, 51, 51), max(1, int(scale)))
    return _encode(png)


def _encode(png: PNG) -> bytes:
    """PNG-encode without touching disk (used by the HTML report)."""
    import io
    raw = bytearray()
    stride = png.w * 3
    for y in range(png.h):
        raw.append(0)
        raw += png.buf[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        c += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return c

    ihdr = struct.pack(">IIBBBBB", png.w, png.h, 8, 2, 0, 0, 0)
    bio = io.BytesIO()
    bio.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
              + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    return bio.getvalue()
