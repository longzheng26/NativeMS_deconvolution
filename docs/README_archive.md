# UniDec-NativeMS

A stand-alone Python package for **native mass spectrometry** workflow, built
around the concepts of [UniDec](https://github.com/michaelmarty/UniDec)
(Bayesian/charge-envelope deconvolution of mass spectra) but tailored to the
much simpler charge envelopes of native MS.  It runs directly on **Linux and
Windows**, reads **Thermo Fisher RAW** files, and ships a chromatogram-first
GUI plus a folder batch mode.

> Every design decision, algorithm and debugging story is recorded in
> **[IMPLEMENTATION_LOG.md](IMPLEMENTATION_LOG.md)** with searchable
> `SEARCH:` anchors that match annotated sections in the source code, so
> future changes (human or LLM) can be traced and made safely.

## Features (mapped to the workflow requirements)

| # | Requirement | Where it lives | Tunables |
|---|-------------|----------------|----------|
| 1 | Min/max charges in an envelope remove single-species artifacts | `nativesms/analysis/charge.py` (`SEARCH: charge-filter`) | `min_charge`, `max_charge`, `min_envelope_states` |
| 2 | Absolute SNR threshold for peak identification | `nativesms/analysis/peaks.py` (`SEARCH: snr`) | `snr_sigma`, `prominence_frac` |
| 3 | Covariance of peak intensities across time slices groups peaks by species | `nativesms/analysis/covariance.py` (`SEARCH: covariance`) | `cov_threshold`, `cov_time_bins` |
| 4 | Auto-labelled deconvolved spectra, matched colours per species | `nativesms/analysis/deconv.py`, `labeling.py`, `ui/plots.py` (`SEARCH: deconv`, `SEARCH: labeling`) | `deconv_grid_da`, `deconv_prominence` |
| 5 | Chromatogram interface with pickable/pinnable time ranges (persisted) + folder batch | `nativesms/ui/app.py`, `nativesms/cli.py`, `nativesms/config.py` (`SEARCH: pinned-ranges`) | pinned ranges in config |
| 6 | Thermo RAW only, stand-alone interface | `nativesms/rawio/` (`SEARCH: raw-backend`) | — |
| 7 | Standalone package for Linux + Windows, all deps bundled | `pyproject.toml`, `packaging/` | — |

## Run as-is — no installation step

The package runs **directly from this folder** with any stock Python 3.9+:

**Clickable launchers at the app root** (double-click or run):

* Linux/macOS: `./run_linux.sh` → GUI (pass args for CLI mode)
* Windows: `run_windows.bat` → GUI (same)

```bash
python install/run.py demo              # GUI (Qt if present, tkinter fallback)
python install/run.py batch /data/runs  # folder batch processing
python install/run.py process run1.raw  # single file -> CSV + outputs
python install/run.py config show       # configuration
```

Linux/macOS: `./install/nativesms demo …`  Windows: `install\nativesms.bat demo …`
Install helper (optional extras): `./install/install.sh --raw` /
`install\install.bat --raw` — see `docs/INSTALL.md`.

**Dependency policy (requirement #7) — nothing is required:**

| Component | Needed? | Behaviour when missing |
|-----------|---------|------------------------|
| Python 3.9+ | yes | the only real prerequisite |
| *anything else* | **no** | the core (analysis, GUI via tkinter, outputs, tests) is pure stdlib (`SEARCH: numpy-optional`) |
| numpy | no (optional accelerator) | used for the float32 storage path + UniDec bridge when importable; identical results without it |
| PySide6 + pyqtgraph | no | GUI automatically falls back to the **stdlib tkinter interface** |
| scipy | no | never used — internal implementations (`SEARCH: snr`, `SEARCH: covariance`) |
| platformdirs | no | built-in config-dir fallback |
| epyraw | only for `.raw` files | clear error message; synthetic demo, GUI, outputs & tests all still work |

### "Do I need to install anything to load Thermo RAW?" — Yes, exactly one thing

Thermo's own **RawFileReader DLLs** are proprietary and cannot be bundled
with this package (licence terms).  To open `.raw` files you therefore need,
one time:

```bash
python -m pip install epyraw     # the Python wrapper around RawFileReader
epyraw download                  # fetches Thermo's runtime DLLs once
```

plus a .NET host on the OS:

* **Windows**: .NET 8 Runtime (usually already present; free download from Microsoft)
* **Linux**: `sudo apt install mono-runtime` (or .NET 8)
* **macOS**: Mono or .NET 8

That install affects **RAW loading only**.  Everything else — GUI, demo data,
batch, HTML/PNG/Excel outputs, tests — runs with zero installs on a stock
Python.  (No internet on the instrument PC?  Copy the `epyraw` wheel and the
`~/.epyraw` runtime folder from another machine; nothing else is needed.)

## Usage

```bash
python install/run.py ui                  # open the GUI (Qt preferred, tkinter fallback)
python install/run.py ui run1.raw         # GUI with a file pre-loaded
python install/run.py demo                # GUI with synthetic native-MS data
python install/run.py demo --tk           # force the stdlib tkinter GUI
python install/run.py batch /data/runs    # auto-discover and process every .raw
python install/run.py batch /data/runs -o results/ --stride 4
python install/run.py process run1.raw    # single file, writes run1_nativesms.csv
python install/run.py config show         # print active configuration
python install/run.py config set snr_sigma 4.0
python install/run.py --tk                # (also: nativesms --help after pip install)
python -m pytest tests -q         # run the test suite
```

(After `pip install -e .` the same commands work as `nativesms …`.)

### In the GUI

Both interfaces (Qt and tkinter) share the workflow; the tkinter one
(`SEARCH: gui-tk`) is the one that runs everywhere:

1. **Open RAW…** (or **Demo data**).  The TIC chromatogram appears with a
   draggable blue selection region.
2. **Time range**: drag on the chromatogram, or type exact Start/End minutes
   into the **Range** entries and press **Set range** (clamped to the data).
   **Zoom in / Zoom out / Reset zoom** buttons and mouse-wheel zoom (centred
   on the cursor) change the view only.
3. Click **Pin selection**.  Pins are stored in your user config and
   re-applied automatically to **every subsequent load** (the first pin is
   the default window); orange bands show all pins.
4. **Layout** (v0.3.2): left column = the (deliberately short, wide)
   chromatogram with the **MS1 mass spectrum (m/z) directly under it**;
   right column = the **deconvolved chart** on top, the **charge envelope +
   bounds controls** in the middle, and the **table grouped by deconvolved
   mass** at the bottom (one row per species with **RT range**,
   **charge-state range**, peak count and summed intensity; an *individual
   peaks* checkbox restores the per-peak view).
5. **Selection is cheap, deconvolution is explicit** (v0.6.1): dragging a
   slice (or typing a range) refreshes only the **MS1 spectrum** under the
   chromatogram (a bin-sum in a worker thread).  The full chain (charge
   ladder, covariance, deconvolution, table) runs only when you click
   **Deconvolve slice** (or *Apply & re-analyse*) — over the selected slice,
   the pinned/default range, or the whole run — saving CPU and memory.
   **Charge envelope view**: each envelope is
   drawn as **peaks** (stems per charge state), every point labelled
   `z=NN+` with its m/z.  *Hover* any deconvolved peak to **highlight the
   matching charge state** — the axis scale stays fixed across species;
   *click* to lock.  The bounds rows above it: **Charge bounds (z)** and
   **Peaks per envelope** (0 = no max) — press **Apply bounds &
   re-analyse**.
6. Set **SNR threshold (sigma)** and the **covariance threshold** in the top
   bar, then **Apply & re-analyse**.
7. **Peak table** (bottom right): scrollable, resizable columns, sorted by
   RT, colour-coded per species.  By default it shows only the
   **charge-filtered (kept)** peaks; uncheck "only charge-filtered (kept)
   peaks" to inspect what the filter removed (capped at 5 000 rows with an
   explicit count label).
8. **Batch folder…** processes a whole directory in the background; CSV
   results are written next to each file (or into the chosen folder).

### Standalone executable (requirement #7)

```bash
bash packaging/build_linux.sh        # -> dist/nativesms
packaging\build_windows.bat          # -> dist\nativesms.exe
```

PyInstaller bundles the interpreter, all Python dependencies (Qt included)
and the package itself.  The Thermo RawFileReader **runtime DLLs** are not
bundled (Thermo licence terms); copy the folder produced by `epyraw download`
next to the executable and set `EPYRAW_RUNTIME_PATH` to it.

## Project layout

```
install/              run + install scripts (the only scripts outside folders)
  run.py              zero-install launcher                  (SEARCH: launcher)
  nativesms.sh/.bat   one-word launchers (Linux / Windows)
  install.sh/.bat     optional-extras installer helper
docs/                 documentation (GUI Help menu reads these)
  README.md           full documentation
  INSTALL.md          Windows/Linux install guide + license summary
  IMPLEMENTATION_LOG.md  engineering record
license               full license statement (app root)
nativesms/
  constants.py        proton mass, 13C spacing          (SEARCH: constants)
  config.py           persistent settings + pins        (SEARCH: config)
  _mathx.py           pure-Python math (numpy optional) (SEARCH: numpy-optional)
  rawio/              RAW loading + synthetic data      (SEARCH: rawio)
  analysis/
    peaks.py          SNR peak identification           (SEARCH: snr)
    charge.py         charge ladder + envelope filter   (SEARCH: charge-filter)
    artifacts.py      charge smoothing + suppression    (SEARCH: artifacts)
    covariance.py     time-slice covariance species     (SEARCH: covariance)
    deconv.py         grid-projection deconvolution     (SEARCH: deconv)
    labeling.py       auto labels + species colours     (SEARCH: labeling)
    envelope.py / tablerows.py  shared GUI/report helpers
    pipeline.py       end-to-end chain                  (SEARCH: pipeline)
  reporting/          HTML report, PNG images, Excel    (SEARCH: outputs)
  unidec_bridge.py    optional real-UniDec adapter      (SEARCH: unidec)
  ui/app.py           PySide6 GUI (recommended)         (SEARCH: gui-main)
  ui/tk_app.py        stdlib tkinter GUI                (SEARCH: gui-tk)
  cli.py              command line                      (SEARCH: cli)
tests/               unit + acceptance tests            (SEARCH: tests)
packaging/           PyInstaller spec + build scripts + requirements
pyproject.toml       packaging metadata (must stay at root for pip)
IMPLEMENTATION_LOG.md  the full engineering record
```

## Adducts (same-species classification)

Native-MS proteins often carry salt/buffer adducts (Na⁺, K⁺, NH₄⁺, …).
Each adduct-carrying ion sits at `m/z = (M + n·a + z·proton)/z`, i.e. its
apparent neutral mass is `M + n·a`.  UniDec-NativeMS links such peaks back
to their apo mass so they classify as the **same species**:

* the adduct list is user-editable (name, ion mass, max copies) with a
  per-adduct **on/off toggle** — toolbar **Adducts…**;
* enabled adducts reassign peaks to apo masses before grouping/deconvolution
  (tolerance `adduct_tol_da`), so one envelope, one deconvolved mass and one
  table row cover apo + adducts;
* toggling re-runs the cached analysis and updates the table retroactively;
* the grouped table shows an **Adduct peaks** column, and peaks carry
  `adduct`/`adduct_n` fields for reports.

Detection of closely-spaced shoulder peaks (adduct doublets ~1 Da apart) is
valley-aware: centroids are binned (`peak_bin_da`) and zero valleys inserted
across real gaps (`peak_valley_da`), so a lower adduct peak next to a taller
apo peak is found instead of being an invisible step.

## Automatic outputs

When a file is processed (GUI load, batch run, or `nativesms process`),
UniDec-NativeMS auto-generates artifacts **named after the input file**:

| File | Content |
|------|---------|
| `<name>_report.html` | self-contained report: grouped table, parameters, warnings, embedded images |
| `<name>_deconvolution.png` | high-resolution deconvolved spectrum (species-coloured, labelled) |
| `<name>_charge_envelope.png` | high-resolution charge envelopes of all species |
| `<name>_table.xlsx` | Excel workbook: deconvolved-mass summary + per-peak sheets |

Toggle in the GUI toolbar (**Auto outputs**) or in config
(`auto_outputs`, `out_html`, `out_images`, `out_excel`, `image_scale`).
The **Export…** button regenerates them manually for the current result.

## Memory policy (large / real data)

Data is never limited or dropped.  Instead: spectra are stored as
float32, peak merging streams scan-by-scan, covariance traces are assigned
in one vectorised pass, and optional **scan averaging**
(`scan_averaging = N`, the UniDec `binsize` analogue) combines consecutive
scans on a shared m/z grid.

## Self-contained shipping (own Python + dependencies)

Like PyMOL's distributed app, UniDec-NativeMS can ship as a **single
executable with its own embedded Python and dependencies** — no Python,
no pip, nothing else on the target machine:

```bash
# Linux (produces and self-verifies dist/nativesms)
bash packaging/build_linux.sh

# Windows (run on any Windows machine with Python installed)
packaging\build_windows.bat          # -> dist\nativesms.exe
```

What gets embedded is whatever is installed **on the build machine**:

| Build machine has | Bundle gets |
|---|---|
| stock Python | embedded CPython + the pure-stdlib core + tkinter GUI |
| numpy | the float32 accelerator |
| PySide6 + pyqtgraph | the Qt GUI |
| epyraw (+ `epyraw download`) | Thermo RAW support incl. the RawFileReader runtime DLLs |

Verify any bundle headlessly: `./dist/nativesms --selftest` (prints the
embedded Python version and runs the analysis chain; exit 0 = healthy).
Without a frozen build the same commands run from source on system Python
(`./run_linux.sh`, `run_windows.bat`).  PyInstaller cannot cross-compile:
build the Windows bundle on Windows, the Linux bundle on Linux.

## Attribution

Charge smoothing and artifact suppression are derived from **UniDec**
(Marty et al., *Anal. Chem.* 2015, 87, 4370,
DOI: 10.1021/acs.analchem.5b00140; github.com/michaelmarty/UniDec),
© University of Oxford / Arizona Board of Regents / UT Austin,
BSD-3-Clause-style license.  Per UniDec's license clause 4, publications
using this software should cite Marty et al. 2015, and this notice is
passed on to end users (it also appears in generated HTML reports).
See `IMPLEMENTATION_LOG.md` entry v0.3.0 for the exact mapping of
mechanisms.

## License

MIT for this package.  Thermo RawFileReader libraries remain subject to
Thermo Fisher's terms of use.  UniDec-derived mechanisms retain their
upstream attribution above.
