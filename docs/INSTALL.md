# UniDec-NativeMS — Installation (Windows & Linux)

UniDec-NativeMS runs **with nothing installed**.  Copy the app folder and run
it with any stock Python 3.9+.

## Linux

```bash
cd /path/to/app
./run_linux.sh                    # double-clickable: opens the GUI
./install/nativesms demo          # GUI with synthetic data
./install/nativesms batch /data/runs
./install/install.sh              # optional: checks your Python, installs extras
```

If the GUI complains about tkinter: `sudo apt install python3-tk`
(Debian/Ubuntu) or the equivalent for your distro.

## Windows

```bat
cd C:\path\to\app
run_windows.bat                   # double-clickable: opens the GUI
nativesms.bat demo
nativesms.bat batch C:\data\runs
install\install.bat               # optional: checks Python, installs extras
```

Install Python 3.9+ from python.org and tick *"Add to PATH"*.

## Optional extras (never required)

| Flag / package | What it adds |
|----------------|--------------|
| `--accel` (numpy) | faster float32 path on very large runs |
| `--gui` (PySide6 + pyqtgraph) | Qt GUI (tkinter GUI is used otherwise) |
| `--raw` (epyraw) | **the only install needed to open Thermo `.raw` files** — installs the wrapper and downloads Thermo's RawFileReader runtime DLLs once; Windows also needs the .NET 8 Runtime, Linux/macOS mono-runtime or .NET 8 |
| `--all` | everything above |

Building a self-contained double-click executable (bundles the Thermo DLLs,
like UniDec's app): `bash packaging/build_linux.sh` or
`packaging\build_windows.bat`.

## No Python on the target machine?

Build the self-contained executable (embeds its own Python + whatever
extras were installed on the build machine):

* Linux: `bash packaging/build_linux.sh` → `dist/nativesms`
* Windows: `packaging\build_windows.bat` → `dist\nativesms.exe` (run on a
  Windows machine; PyInstaller cannot cross-compile)

Then verify with `./dist/nativesms --selftest` (exit 0 = healthy) and copy
the single file anywhere.

## Verifying

```bash
python install/run.py config show   # prints settings; no errors = healthy
python -m pytest tests -q           # full test suite (pytest optional)
python tests/run_all.py             # same suite without pytest
```

## License (summary)

UniDec-NativeMS is provided under an MIT-style license for its own code.
Some mechanisms (charge smoothing, artifact suppression) are derived from
**UniDec** (Marty et al., *Anal. Chem.* 2015, 87, 4370,
DOI: 10.1021/acs.analchem.5b00140), © University of Oxford / Arizona Board
of Regents / UT Austin, under a BSD-3-Clause-style license; publications
using this software should cite that paper.  Thermo RawFileReader DLLs
(fetched by `--raw`) remain Thermo Fisher's property under their terms of
use.  The **full license statement is in the file `license`** at the app
root.
