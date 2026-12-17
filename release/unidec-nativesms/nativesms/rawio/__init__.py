"""Raw I/O subpackage for UniDec-NativeMS.

SEARCH: rawio
-------------
Scope decision (requirement #6): only Thermo Fisher ``.raw`` is supported,
via the cross-platform ``epyraw`` wrapper around Thermo's RawFileReader.
A synthetic backend ships with the package so the GUI and tests can run
without instrument files.

Modules:
  base       -- :class:`SpectrumFrame`, the in-memory LC-MS data model
  epyraw_backend -- Thermo RAW reader (Windows / Linux / macOS)
  synthetic  -- generated native-MS demo data (3 proteins + 1 artifact)
  loader     -- backend selection and folder discovery
"""

from .base import SpectrumFrame

__all__ = ["SpectrumFrame"]
