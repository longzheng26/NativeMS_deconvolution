"""Output generation for NativeMS Deconvolution (HTML report, images, Excel).

SEARCH: outputs
---------------
Everything here is dependency-free (numpy + stdlib only):

* ``png``    -- a tiny pure-python PNG rasteriser (Bresenham lines, filled
  circles, embedded 5x7 bitmap font) used for the high-resolution
  deconvolution and charge-envelope images;
* ``xlsx``   -- a minimal OOXML spreadsheet writer (zip + sheet XML);
* ``report`` -- :func:`generate_outputs`, the orchestrator: when a file is
  processed it writes, named after the input file,
  ``<stem>_report.html`` (embeds the images as base64),
  ``<stem>_deconvolution.png``, ``<stem>_charge_envelope.png`` and
  ``<stem>_table.xlsx``.  Auto-generation is toggleable in AppConfig
  (``auto_outputs``, ``out_html``, ``out_images``, ``out_excel``).
"""

from .report import generate_outputs, output_stem

__all__ = ["generate_outputs", "output_stem"]
