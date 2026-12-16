"""Analysis subpackage: the UniDec-NativeMS processing chain.

SEARCH: pipeline-overview
-------------------------
Order of operations (see pipeline.run_analysis for the wiring):

1. ``peaks``      -- per-spectrum local maxima above an SNR threshold,
                     merged across scans into LC-MS peaks        (req #2)
2. ``charge``     -- charge-state estimation from isotope spacing,
                     min/max charge + min envelope states filter (req #1)
3. ``covariance`` -- per-peak intensity traces over time slices,
                     Pearson correlation, hierarchical clustering (req #3)
4. ``deconv``     -- grid-projection deconvolution restricted to the
                     surviving peaks, deconv peak picking         (req #4)
5. ``labeling``   -- automatic, colour-matched peak labels        (req #4)

Every module is pure numpy/scipy and unit-testable without a GUI.
"""
