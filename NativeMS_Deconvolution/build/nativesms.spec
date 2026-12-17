# -*- mode: python -*-
"""Self-contained NativeMS Deconvolution app (onedir, click-and-run).

Bundles: its own Python interpreter, numpy (float32 accelerator), the
tkinter GUI, and the Thermo RAW stack (curated vendor/libs: epyraw,
pythonnet, clr_loader, cffi, pandas, dateutil, tzdata -- numpy excluded
here because the bundle carries its own; vendor/dotnet .NET 8 runtime;
vendor/thermo_runtimes Thermo RawFileReader DLLs, exactly one copy).
"""
from PyInstaller.utils.hooks import collect_all
import importlib.util as _ilu
import os as _os

_spec_dir = globals().get("SPECPATH")
if _spec_dir and _os.path.basename(_os.path.normpath(_spec_dir)) == "packaging":
    _ROOT = _os.path.dirname(_os.path.normpath(_spec_dir))
else:
    _ROOT = _os.getcwd()

# --- curated vendor stack -> <bundle>/vendor/... (single copies) ----------
datas = [
    (_os.path.join(_ROOT, "vendor", "libs"), "vendor/libs"),
    (_os.path.join(_ROOT, "vendor", "dotnet"), "vendor/dotnet"),
    (_os.path.join(_ROOT, "vendor", "thermo_runtimes"), "vendor/thermo_runtimes"),
]

hiddenimports, binaries = [], []
for _mod in ("numpy", "zoneinfo", "nativesms.engine_bridge"):
    try:
        if _ilu.find_spec(_mod) is not None:
            hiddenimports.append(_mod)
    except Exception:
        pass

# --- Tcl/Tk shared libraries (SEARCH: gui-tk) -----------------------------
# Only add what PyInstaller's own resolver did not already pick up, to keep
# exactly one copy of each library in the bundle.
try:
    from PyInstaller.utils.hooks.tcl_tk import tcltk_info as _tkt
    _tcl_libdir = _os.path.dirname(_tkt.tcl_data_dir)
    for _f in _os.listdir(_tcl_libdir):
        if _f.startswith(("libtcl", "libtk", "tcl", "tk")) and \
                _f.endswith((".so", ".dylib", ".dll")):
            binaries.append((_os.path.join(_tcl_libdir, _f), "."))
            print(f"[spec] bundling Tcl/Tk lib: {_f}")
except Exception as _exc:
    print(f"[spec] WARNING: Tcl/Tk lib collection skipped: {_exc}")

a = Analysis(
    [_os.path.join(_ROOT, "nativesms", "__main__.py")],
    pathex=[_ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # tkinter must NOT be excluded -- it is the GUI of the self-contained app
    excludes=["matplotlib", "PySide6", "PyQt5", "scipy"],
    cipher=None,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,   # onedir: click-and-run executable + _internal/
    name="nativesms",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="nativesms",
)
