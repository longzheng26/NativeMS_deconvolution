# -*- mode: python -*-
"""PyInstaller spec for a standalone UniDec-NativeMS executable.

Build (from the repository root):

    pip install pyinstaller
    pyinstaller packaging/nativesms.spec     # Linux
    pyinstaller packaging/nativesms.spec     # Windows (run from cmd)

Output: dist/nativesms  (Linux)  /  dist/nativesms.exe  (Windows).

Note on RAW reading: the bundled app still needs the Thermo RawFileReader
runtime DLLs at run time.  Ship them next to the executable and point
EPYRAW_RUNTIME_PATH at that folder (see README, section "RAW files").
"""

from PyInstaller.utils.hooks import collect_all
import importlib.util as _ilu0

block_cipher = None

# PySide6/pyqtgraph/epyraw need their data files and hidden imports collected
# (only if actually installed at build time -- SEARCH: launcher).
datas, hiddenimports, binaries = [], [], []
for pkg in ("pyqtgraph", "epyraw"):
    try:
        if _ilu0.find_spec(pkg) is None:
            continue
        d, h, b = collect_all(pkg)
        datas += d
        hiddenimports += h
        binaries += b
    except Exception:
        pass

# Hidden imports are added only when the module is actually installed at
# build time, so a bundle can be built with or without the optional Qt GUI
# or numpy (SEARCH: launcher).
import importlib.util as _ilu
for _mod in ("PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
             "numpy", "nativesms.unidec_bridge"):
    try:
        if _ilu.find_spec(_mod) is not None:
            hiddenimports.append(_mod)
    except Exception:
        pass

# --- Bundle Thermo RawFileReader runtime DLLs, like UniDec's app does ----
# SEARCH: raw-backend
# Thermo's DLLs are proprietary: we must not commit them to the source repo,
# but a *built* artifact may carry them.  If `epyraw download` has been run
# on the build machine (or EPYRAW_RUNTIME_PATH is set), collect the runtime
# folder into thermo_runtimes/ inside the bundle; nativesms.rawio.
# epyraw_backend._ensure_bundled_runtime() re-points the env var at it when
# frozen.  Source-mode users instead run `epyraw download` once.
import glob as _glob
import os as _os

_runtime_root = (_os.environ.get("EPYRAW_RUNTIME_PATH")
                 or _os.path.join(_os.path.expanduser("~"), ".epyraw", "runtimes"))
if _os.path.isdir(_runtime_root):
    for _pat in ("*.dll", "*.so", "*.dylib", "*.json", "*.config"):
        for _f in _glob.glob(_os.path.join(_runtime_root, "**", _pat),
                             recursive=True):
            datas.append((_f, "thermo_runtimes"))
else:
    print("[spec] WARNING: no epyraw runtime found "
          f"({_runtime_root}); the built app will need `epyraw download` "
          "on the target machine for RAW support.")

# --- Tcl/Tk shared libraries (SEARCH: gui-tk) ---------------------------
# PyInstaller's dependency resolver cannot always locate libtcl*/libtk* for
# non-system Pythons (e.g. uv/standalone builds keep them next to the
# interpreter).  The Tcl *data* files are collected by PyInstaller's own
# hook; only the binaries need this explicit help.  The library directory
# is the parent of the Tcl data dir reported by PyInstaller's tcl_tk info.
try:
    from PyInstaller.utils.hooks.tcl_tk import tcltk_info as _tkt
    _tcl_libdir = _os.path.dirname(_tkt.tcl_data_dir)
    for _f in _os.listdir(_tcl_libdir):
        if _f.startswith(("libtcl", "libtk", "tcl", "tk")) and \
                _f.endswith((".so", ".dylib", ".dll")):
            binaries.append((_os.path.join(_tcl_libdir, _f), "."))
            print(f"[spec] bundling Tcl/Tk lib: {_f}")
except Exception as _exc:  # pragma: no cover
    print(f"[spec] WARNING: Tcl/Tk lib collection skipped: {_exc}")

# Anchor the app root from the spec's own location (SEARCH: launcher).
# PyInstaller >= 6 does not define __file__ inside specs; it provides
# SPECPATH.  Fall back to the cwd (the build scripts cd to the app root).
import os as _os_spec
_spec_dir = globals().get("SPECPATH")
if _spec_dir and _os_spec.path.basename(_os_spec.path.normpath(_spec_dir)) == "packaging":
    _ROOT = _os_spec.path.dirname(_os_spec.path.normpath(_spec_dir))
else:
    _ROOT = _os_spec.getcwd()

a = Analysis(
    [_os_spec.path.join(_ROOT, "nativesms", "__main__.py")],
    pathex=[_ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # NOTE: tkinter must NOT be excluded -- it is the fallback GUI that the
    # self-contained bundle relies on (SEARCH: gui-tk).
    excludes=["matplotlib"],
    cipher=block_cipher,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="nativesms",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # GUI app; set True for a console build
)
