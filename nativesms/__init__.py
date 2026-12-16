"""UniDec-NativeMS: native mass spectrometry analysis built on UniDec concepts.

Package map (see IMPLEMENTATION_LOG.md for the full record; every module
carrys a SEARCH anchor that maps to a log section):

- ``nativesms.constants``     physical constants (proton mass, 13C spacing)
- ``nativesms.config``        persistent settings, incl. pinned time ranges
- ``nativesms.rawio``         Thermo RAW loading (epyraw backend) + synthetic demo data
- ``nativesms.analysis``      peak finding, charge filter, covariance, deconvolution,
                              auto-labeling and the pipeline that ties them together
- ``nativesms.unidec_bridge`` optional adapter to the real UniDec engine (experimental)
- ``nativesms.ui``            standalone PySide6 + pyqtgraph chromatogram interface
- ``nativesms.cli``           command line entry point (``nativesms ui|batch|demo``)

Quick start::

    from nativesms.analysis.pipeline import run_analysis
    from nativesms.config import AppConfig
    result = run_analysis(frame, AppConfig())
"""

__version__ = "0.1.0"
