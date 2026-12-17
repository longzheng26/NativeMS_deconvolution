"""Output orchestrator: HTML report + high-res images + Excel table.

SEARCH: outputs
---------------
:func:`generate_outputs` is called whenever a data file is *processed*
(GUI load, batch run, CLI ``process``/``batch``).  Every artifact is named
after the input file (``<stem>_report.html``, ``<stem>_deconvolution.png``,
``<stem>_charge_envelope.png``, ``<stem>_table.xlsx``) and auto-generation
is controlled by AppConfig (``auto_outputs`` master toggle plus
``out_html`` / ``out_images`` / ``out_excel``; SEARCH: config).

The HTML report is fully self-contained: the PNGs are embedded as base64
data URIs, so the file can be emailed or archived on its own.
"""

from __future__ import annotations

import base64
import os
import re
from typing import List, Optional

from ..config import AppConfig
from ..analysis.pipeline import NativeMSAnalysis
from .png import render_deconvolution, render_envelopes
from .xlsx import write_xlsx


SYNTHETIC_STEM = "synthetic_demo"


def output_stem(input_path: Optional[str]) -> str:
    """File-system-safe stem used to name every output (SEARCH: outputs)."""
    if not input_path:
        return SYNTHETIC_STEM
    name = os.path.basename(str(input_path))
    stem = os.path.splitext(name)[0]
    if not stem or stem.startswith("<"):
        return SYNTHETIC_STEM
    return re.sub(r"[^A-Za-z0-9._-]+", "_", stem)


def _output_dir(cfg: AppConfig, input_path: Optional[str],
                out_dir: Optional[str]) -> str:
    d = out_dir or cfg.output_dir
    if not d:
        # abspath: a bare filename like "run.raw" has an empty dirname,
        # which would crash makedirs("") (SEARCH: outputs)
        d = os.path.dirname(os.path.abspath(str(input_path))) if input_path else "."
    os.makedirs(d, exist_ok=True)
    return d


def _grouped_rows(res: NativeMSAnalysis):
    from ..analysis.tablerows import build_mass_table_rows
    rows = build_mass_table_rows(res.deconv_peaks, res.live_peaks)
    rows.sort(key=lambda r: -r["inten"])
    header = ["Mass (Da)", "RT range (min)", "Charge range", "Peaks",
              "Sum intensity", "Species"]
    body = []
    for r in rows:
        rt = (f"{r['rt0']:.2f} - {r['rt1']:.2f}"
              if r["rt1"] - r["rt0"] > 0.005 else f"{r['rt0']:.2f}")
        if r["z0"] is None:
            z = "-"
        elif r["z1"] > r["z0"]:
            z = f"{r['z0']} - {r['z1']}"
        else:
            z = f"z={r['z0']}"
        body.append([round(r["mass"], 1), rt, z, r["n"],
                     float(f"{r['inten']:.6g}"), r["species"]])
    return header, body


def _peak_rows(res: NativeMSAnalysis):
    header = ["RT (min)", "m/z", "Intensity", "SNR", "z", "Mass (Da)",
              "Species", "Status"]
    kept = {id(p) for p in res.live_peaks}
    body = [[round(p.rt, 3), round(p.mz, 5), float(f"{p.intensity:.6g}"),
             round(p.snr, 1), p.z if p.z else "",
             round(p.mass, 1) if p.mass else "", p.species,
             "kept" if id(p) in kept else "filtered"]
            for p in res.peaks]
    return header, body


def _html_report(res: NativeMSAnalysis, cfg: AppConfig, input_path: str,
                 png_b64: dict) -> str:
    colors = {sp: "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb)
              for sp, rgb in res.colors.items()}
    _header, body = _grouped_rows(res)
    rows_html = ""
    for r in body:
        sp = r[5]
        col = colors.get(sp, "#333") if isinstance(sp, int) and sp >= 0 else "#333"
        mass = f"{r[0]:,.0f}"
        rows_html += (f'<tr><td style="color:{col};font-weight:bold">{mass}</td>'
                      f"<td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td>"
                      f"<td>{r[4]:.3g}</td>"
                      f'<td style="color:{col};font-weight:bold">{sp}</td></tr>')
    warn_html = "".join(f"<li>{w}</li>" for w in res.warnings)
    img_html = ""
    for key, cap in (("deconv", "Deconvolved spectrum"),
                     ("env", "Charge envelopes")):
        if key in png_b64:
            img_html += (f'<h2>{cap}</h2><img style="max-width:100%" '
                         f'src="data:image/png;base64,{png_b64[key]}">')
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<title>NativeMS Deconvolution report - {input_path}</title>
<style>
 body {{ font-family: sans-serif; margin: 24px; color: #111; }}
 h1 {{ font-size: 20px; }} h2 {{ font-size: 16px; margin-top: 28px; }}
 table {{ border-collapse: collapse; margin-top: 8px; }}
 td, th {{ border: 1px solid #888; padding: 4px 10px; font-size: 13px; }}
 th {{ background: #d7e3f0; color: #0b2545; }}
 tr:nth-child(even) td {{ background: #f4f4f0; }}
 .meta {{ color: #333; font-size: 13px; }}
</style></head><body>
<h1>NativeMS Deconvolution report</h1>
<p class="meta">Input: <b>{input_path}</b><br>
Charge bounds z={cfg.min_charge}..{cfg.max_charge} | peaks/envelope
{cfg.envelope_min_peaks}..{cfg.envelope_max_peaks or 'inf'} |
SNR {cfg.snr_sigma} sigma | covariance r&ge;{cfg.cov_threshold} |
charge smoothing {'on' if cfg.charge_smoothing else 'off'} |
artifact suppression {'on' if cfg.artifact_suppression else 'off'}
(UniDec-derived, see report footer).</p>
<h2>Deconvolved masses</h2>
<table><tr><th>Mass (Da)</th><th>RT range (min)</th><th>Charge range</th>
<th>Peaks</th><th>Sum intensity</th><th>Species</th></tr>
{rows_html}
</table>
<h2>Analysis notes</h2><ul>{warn_html}</ul>
{img_html}
<p class="meta">Generated by NativeMS Deconvolution. Charge smoothing and artifact
suppression mechanisms are derived from UniDec (Marty et al., Anal. Chem.
2015, 87, 4370, DOI: 10.1021/acs.analchem.5b00140; github.com/michaelmarty/UniDec,
University of Oxford / Arizona Board of Regents / UT Austin, BSD-3-Clause-style
license).</p>
</body></html>"""


def generate_outputs(res: NativeMSAnalysis, input_path: Optional[str],
                     cfg: Optional[AppConfig] = None,
                     out_dir: Optional[str] = None) -> List[str]:
    """Write report/images/Excel for *res*; returns the paths written.

    Honours ``cfg.auto_outputs`` (master) and the per-type toggles; when
    every toggle is off nothing is written and an empty list is returned.
    """
    cfg = cfg or AppConfig()
    if not cfg.auto_outputs:
        return []
    d = _output_dir(cfg, input_path, out_dir)
    stem = output_stem(input_path)
    written: List[str] = []
    colors = {sp: "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb)
              for sp, rgb in res.colors.items()}

    png_b64 = {}
    if cfg.out_images:
        scale = float(cfg.image_scale or 1.0)
        p1 = os.path.join(d, f"{stem}_deconvolution.png")
        data = render_deconvolution(res, colors, scale=scale)
        with open(p1, "wb") as fh:
            fh.write(data)
        written.append(p1)
        p2 = os.path.join(d, f"{stem}_charge_envelope.png")
        data2 = render_envelopes(res, colors, scale=scale)
        with open(p2, "wb") as fh:
            fh.write(data2)
        written.append(p2)
        png_b64["deconv"] = base64.b64encode(data).decode()
        png_b64["env"] = base64.b64encode(data2).decode()

    if cfg.out_excel:
        p3 = os.path.join(d, f"{stem}_table.xlsx")
        header, body = _grouped_rows(res)
        pheader, pbody = _peak_rows(res)
        write_xlsx(p3, [("Deconvolved masses", [header] + body),
                        ("Peaks", [pheader] + pbody)])
        written.append(p3)

    if cfg.out_html:
        p4 = os.path.join(d, f"{stem}_report.html")
        html = _html_report(res, cfg, str(input_path or SYNTHETIC_STEM),
                            png_b64)
        with open(p4, "w", encoding="utf-8") as fh:
            fh.write(html)
        written.append(p4)
    return written
