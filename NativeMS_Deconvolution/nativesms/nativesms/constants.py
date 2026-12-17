"""Physical constants for native MS charge-state math.

SEARCH: constants
---------------
Used by charge estimation (isotope spacing -> charge state) and by the
dechargers (m/z -> neutral mass).  Values are CODATA-based; change them
here only and every module picks the change up automatically.
"""

# Proton mass in Da (H+ = hydrogen atom minus one electron)
PROTON_MASS = 1.007276466812

# 13C - 12C mass difference in Da.  Adjacent isotopic peaks of one charge
# state are separated by C13_SPACING / z in m/z, which is how we estimate
# the charge state of an isolated peak series.
C13_SPACING = 1.003354835016

# Default analysis mass window for native proteins (Da).  Kept permissive;
# the user narrows it in the GUI or config.
DEFAULT_MASS_MIN = 5_000.0
DEFAULT_MASS_MAX = 250_000.0
