"""Tests for the outputs package (HTML / PNG / XLSX, name matching).

SEARCH: tests-outputs
"""

import os
import tempfile
import zipfile
import xml.dom.minidom

from nativesms.config import AppConfig
from nativesms.rawio.synthetic import make_synthetic_frame
from nativesms.analysis.pipeline import run_analysis
from nativesms.reporting import generate_outputs, output_stem


def _res():
    return run_analysis(make_synthetic_frame(), AppConfig())


def test_output_stem_matching():
    assert output_stem("/data/runs/BSA_gradient_01.raw") == "BSA_gradient_01"
    assert output_stem("my run 2.raw") == "my_run_2"
    assert output_stem("<synthetic native run>") == "synthetic_demo"
    assert output_stem(None) == "synthetic_demo"


def test_generate_outputs_writes_all_four_named_files():
    res = _res()
    cfg = AppConfig()
    with tempfile.TemporaryDirectory() as td:
        paths = generate_outputs(res, os.path.join(td, "sample_run.raw"), cfg,
                                 out_dir=td)
        names = sorted(os.path.basename(p) for p in paths)
        assert names == ["sample_run_charge_envelope.png",
                         "sample_run_deconvolution.png",
                         "sample_run_report.html",
                         "sample_run_table.xlsx"]
        # PNG magic bytes
        for p in paths:
            if p.endswith(".png"):
                assert open(p, "rb").read(8) == b"\x89PNG\r\n\x1a\n"
        # HTML is self-contained (base64 images embedded)
        html = open([p for p in paths if p.endswith(".html")][0]).read()
        assert "data:image/png;base64," in html
        assert "45,000" in html          # grouped table content
        # XLSX is a valid zip with parseable sheet XML
        x = [p for p in paths if p.endswith(".xlsx")][0]
        with zipfile.ZipFile(x) as z:
            assert "xl/worksheets/sheet1.xml" in z.namelist()
            xml.dom.minidom.parseString(z.read("xl/worksheets/sheet1.xml"))
            xml.dom.minidom.parseString(z.read("[Content_Types].xml"))


def test_generate_outputs_respects_toggles():
    res = _res()
    with tempfile.TemporaryDirectory() as td:
        cfg = AppConfig(auto_outputs=False)
        assert generate_outputs(res, "x.raw", cfg, out_dir=td) == []
        cfg = AppConfig(out_html=False, out_images=False, out_excel=False)
        assert generate_outputs(res, "x.raw", cfg, out_dir=td) == []
        cfg = AppConfig(out_images=False, out_excel=False)
        paths = generate_outputs(res, "x.raw", cfg, out_dir=td)
        assert all(p.endswith(".html") for p in paths)


def test_image_scale_changes_resolution():
    res = _res()
    with tempfile.TemporaryDirectory() as td:
        # scales 4.0 and 5.0 are both above the 2K floor, so the pixel
        # dimensions scale linearly with the supersampling factor
        d4, d5 = os.path.join(td, "s4"), os.path.join(td, "s5")
        cfg4 = AppConfig(out_html=False, out_excel=False, image_scale=4.0)
        cfg5 = AppConfig(out_html=False, out_excel=False, image_scale=5.0)
        p4 = generate_outputs(res, "s.raw", cfg4, out_dir=d4)[0]
        p5 = generate_outputs(res, "s.raw", cfg5, out_dir=d5)[0]
        assert os.path.getsize(p5) > os.path.getsize(p4)
        import struct

        def dims(p):
            with open(p, "rb") as fh:
                return struct.unpack(">II", fh.read(24)[16:24])

        w4, h4 = dims(p4)
        w5, h5 = dims(p5)
        # larger scale -> larger image
        assert (w5, h5) > (w4, h4)
        # 5x vs 4x supersampling -> 5/4 the pixel dimensions in the header
        assert w5 * 4 == w4 * 5 and h5 * 4 == h4 * 5


def test_images_at_least_2k_even_at_scale_one():
    """Every output PNG is at least 2K (2560x1440) regardless of scale."""
    res = _res()
    with tempfile.TemporaryDirectory() as td:
        cfg = AppConfig(out_html=False, out_excel=False, image_scale=1.0)
        paths = generate_outputs(res, "s.raw", cfg, out_dir=td)
        import struct
        for p in paths:
            with open(p, "rb") as fh:
                w, h = struct.unpack(">II", fh.read(24)[16:24])
            assert w >= 2560 and h >= 1440, (p, w, h)
