"""Standalone GUI (PySide6 + pyqtgraph) for NativeMS Deconvolution.

SEARCH: gui
-----------
Chromatogram-first interface (requirement #5): the TIC/BPC view with a
draggable time-range selector is the primary tool; pinned ranges persist in
the config and apply to every subsequent load.  Deconvolved spectra are
auto-labelled with species-matched colours (requirement #4).

Modules:
  workers -- QThread wrappers for load/analyse and folder batch runs
  plots   -- pyqtgraph construction helpers (chromatogram, spectrum, labels)
  app     -- the main window, parameter dock and toolbar wiring

The GUI is optional: every analysis function works head-less via the CLI.
"""
