# IMPLEMENTATION LOG — UniDec-NativeMS

> **How to use this document.**  Every engineering decision, algorithm,
> bug and fix is recorded below with a `SEARCH: <anchor>` tag.  The same
> anchors appear as comments inside the source code (grep the repo for
> `SEARCH:`), so both a human and an LLM can jump from a symptom to the
> exact code section and the reasoning behind it.  When you modify the
> code, **append a new dated entry** — never rewrite history; that is what
> makes the log traceable.

---

## Entry 2026-12-15 — v0.1.0 initial implementation

**Goal.** Build `UniDec-NativeMS`, a stand-alone Python package adapting the
UniDec (Universal Deconvolution, Marty et al.) concept to *native* mass
spectrometry: simple charge envelopes, chromatogram-first interface, Thermo
RAW only, Linux + Windows.

### Requirement → implementation map

| Req | Requirement | Implementation | SEARCH anchor |
|-----|-------------|----------------|---------------|
| 1 | Min/max charge count in an envelope removes single-species artifacts | charge estimation + envelope filter: charge bounds, min distinct charge states per mass group, strong-peak gate | `SEARCH: charge-filter`, `SEARCH: charge-ladder` |
| 2 | Absolute SNR threshold for peak ID (e.g. 3σ) | per-spectrum robust noise (1.4826·MAD), peaks must exceed `snr_sigma`·σ with prominence | `SEARCH: snr` |
| 3 | Covariance of intensities over time slices groups peaks by species | XIC traces over `cov_time_bins` slices, Pearson r, mass groups validated/split by covariance | `SEARCH: covariance` |
| 4 | Auto-labelled, colour-matched peaks in the (simpler) native spectrum | grid-projection deconvolution at assigned charges; labels `M Da (z=…)`; tab20-permuted species colours | `SEARCH: deconv`, `SEARCH: labeling` |
| 5 | Chromatogram interface, pick & pin time ranges persisted across loads; folder batch instead of classic batch UI | `LinearRegionItem` selector + pin overlays stored in `AppConfig`; `BatchWorker` / `nativesms batch` | `SEARCH: pinned-ranges`, `SEARCH: cli`, `SEARCH: gui-main` |
| 6 | Stand-alone interface, Thermo RAW only, reuse existing architecture | single `SpectrumFrame` model; epyraw backend; optional real-UniDec engine adapter | `SEARCH: rawio`, `SEARCH: raw-backend`, `SEARCH: unidec` |
| 7 | Standalone package, Linux + Windows, all deps shipped | pyproject deps, PyInstaller spec + build scripts, cross-platform RAW via epyraw | `SEARCH: scope` |

### Architecture / data flow

```
Thermo .raw ──epyraw backend───┐
                              ├──▶ SpectrumFrame (times, per-scan m/z+intensity)
synthetic generator ──────────┘            │
                                    [1] peaks.detect_peaks      SNR threshold   (req 2)
                                              │  List[Peak]
                                    [2] charge.estimate_charges  ladder+isotopes
                                        charge.build_mass_groups bounds filter (req 1)
                                              │  live peaks, mass groups
                                    [3] covariance.build_traces / pairwise_scores
                                        covariance.species_from_mass_groups (req 3)
                                              │  species labels
                                    [4] deconv.deconvolve / pick_deconv_peaks  (req 4)
                                    [5] labeling.species_colors / format_label (req 4)
                                              │  NativeMSAnalysis
                              ┌───────────────┴────────────────┐
                         ui/app.py (GUI)                 cli.py batch → CSV
```

All analysis modules are pure numpy/scipy, GUI-free and unit-tested; the GUI
and CLI are thin shells over `analysis.pipeline.run_analysis`.

### Module map (grep anchors)

| File | Purpose | Anchors |
|------|---------|---------|
| `nativesms/constants.py` | PROTON_MASS, C13_SPACING, default mass window | `SEARCH: constants` |
| `nativesms/config.py` | AppConfig (all tunables), PinnedRange, JSON persistence in user config dir | `SEARCH: config`, `SEARCH: pinned-ranges` |
| `nativesms/rawio/base.py` | SpectrumFrame: the one data model; TIC/BPC/XIC/slicing | `SEARCH: spectrumframe` |
| `nativesms/rawio/epyraw_backend.py` | Thermo RAW via epyraw (Win/Linux/macOS) | `SEARCH: raw-backend` |
| `nativesms/rawio/synthetic.py` | demo/test data: 3 proteins + z=1 artifact + noise + resolved isotopes | `SEARCH: synthetic-data` |
| `nativesms/rawio/loader.py` | backend selection, `discover_raw_files` folder scan | `SEARCH: loader` |
| `nativesms/analysis/peaks.py` | SNR peak detection, RT/m/z merging | `SEARCH: snr`, `SEARCH: peak-merge` |
| `nativesms/analysis/charge.py` | charge ladder (pair hypotheses), isotope pass, envelope filter | `SEARCH: charge-filter`, `SEARCH: charge-ladder` |
| `nativesms/analysis/covariance.py` | traces, Pearson matrix, clustering, group validation | `SEARCH: covariance` |
| `nativesms/analysis/deconv.py` | grid projection at assigned z, deconv peak picking | `SEARCH: deconv` |
| `nativesms/analysis/labeling.py` | species colours (embedded tab20), label text | `SEARCH: labeling` |
| `nativesms/analysis/pipeline.py` | run_analysis orchestration, CSV export | `SEARCH: pipeline`, `SEARCH: pipeline-overview` |
| `nativesms/unidec_bridge.py` | optional hand-off to the real UniDec engine | `SEARCH: unidec` |
| `nativesms/ui/workers.py` | QThread load/analyse + batch workers | `SEARCH: gui-workers` |
| `nativesms/ui/plots.py` | chromatogram, pinned overlays, labelled deconv spectrum | `SEARCH: gui-plots` |
| `nativesms/ui/app.py` | main window, parameter dock, toolbar | `SEARCH: gui`, `SEARCH: gui-main`, `SEARCH: gui-params` |
| `nativesms/cli.py` | `ui / demo / batch / process / config` subcommands | `SEARCH: cli` |
| `tests/` | 25 unit + acceptance tests | `SEARCH: tests` (+ per-module anchors) |

### Decision log

* **D1 — Own lightweight deconvolution, UniDec optional.**  The PyPI UniDec
  engine (v9.0.2 inspected during development) is GUI/executable-centric and
  its constructor parses `sys.argv`; wrapping it made the package fragile.
  We implement a transparent grid-projection deconvolution instead and keep
  `unidec_bridge.py` as an *optional* adapter (`SEARCH: unidec`) so the full
  Bayesian engine can be plugged in later without touching the pipeline API.
* **D2 — epyraw as RAW backend.**  Pure-.NET wrappers (fisher_py) are
  Windows-only; epyraw (RECETOX, MIT) wraps Thermo's RawFileReader for
  Windows/Linux/macOS via pythonnet + Mono/.NET 8.  Scope stays RAW-only
  (req #6); other formats raise a documented error (`SEARCH: scope`).
* **D3 — One data model (`SpectrumFrame`).**  Backends produce frames; the
  analysis never sees instrument specifics.  This is the "existing
  architecture" hook: adding a format = adding one backend module.
* **D4 — Charge estimation = ladder first, isotopes second.**  Native MS at
  high z often has unresolved isotopes, so the primary estimator uses the
  *charge-state ladder* (pair formula `z = (m/z_a − p)/d + 1`); resolved
  ¹³C spacing is a secondary pass (`SEARCH: charge-ladder`).
* **D5 — Shadow-hypothesis defence.**  A mass M and its multiples kM explain
  the *same* peaks at k·z.  Two guards: (a) only matches inside the user's
  `[min_charge, max_charge]` window are scored; (b) an isotope-support bonus
  — the true z predicts +1 isotopologues at exactly +C13/z (tol 0.015 Da),
  a 2× shadow predicts the wrong offset (`SEARCH: charge-ladder`).
* **D6 — Species = mass group validated by covariance.**  The charge filter
  already groups peaks by neutral mass; covariance then *confirms* co-elution
  (mean pairwise r ≥ threshold) or *splits* a group (isobaric interference)
  with a warning.  Pairwise scores are kept for GUI inspection (req #3).
* **D7 — Covariance traces are 3-bin smoothed.**  Weak envelope-edge states
  have noisy traces; unsmoothed noise fragmented one species into several
  during development (see debug journal).
* **D8 — Pins live in the user config.**  `AppConfig.pinned_ranges` is JSON
  persisted under the platformdirs config dir; the first pin is the default
  analysis window applied on every load (req #5).
* **D9 — Embedded colour palette.**  tab20 RGB values + fixed permutation are
  embedded in `labeling.py` so the package has no matplotlib dependency.

### Debug journal (chronological — read this before touching the analysis)

All entries below happened during v0.1.0 development on synthetic data and
are each covered by a regression test.

1. **Everything filtered out (0 peaks kept).**  Cause: the synthetic data had
   no isotopologue structure, so isotope-spacing charge estimation found
   nothing.  Fix: synthetic generator now emits resolved ¹³C multiplets
   (`SEARCH: synthetic-data`); lesson — *test data must contain the evidence
   the algorithm consumes*.
2. **Ladder never fired (3 assignments).**  Cause: spacing inequality was
   inverted.  Sorted by ascending m/z, charge states *descend*, so spacings
   **grow** (d1 < d2); the closed form is `Z = 2·d2/(d2−d1)`.  Fix in
   `SEARCH: charge-ladder`.
3. **Only part of one envelope assigned.**  Cause: three protein ladders
   *interleave* in m/z inside one RT cluster, so consecutive-triplet walking
   dies at the first interleave.  Fix: hypothesis-driven assignment — every
   valid *pair* proposes a mass, each hypothesis is projected onto all
   unassigned peaks (`m/z = M/z + p`), highest explained intensity wins,
   iteratively.
4. **Phantom 180 kDa / 90 kDa species.**  Cause: k-fold *shadow* hypotheses
   (M′=kM at z′=kz) explain the same peaks.  Fixes D5(a)+(b): charge-bound
   eligibility scoring and the 0.015 Da isotope-support discriminator.  The
   first attempt (tol 0.03 Da) still let 2× shadows hit — the offset error
   C13/(2z) at z≈24 is ≈0.021 Da, hence 0.015.
5. **Peak merging destroyed isotope evidence.**  Cause: merge tolerance
   (60 ppm) exceeded isotope spacing at high z.  Fix: separate, tighter
   `peak_merge_ppm = 20` for merging (`SEARCH: peak-merge`).
6. **Noise chained all RT clusters into one blob.**  Cause: weak noise peaks
   exist at every retention time.  Fix: charge estimation runs only on peaks
   ≥ `ladder_min_intensity_frac` (0.2%) of the run maximum; weak noise never
   receives a charge state and is removed by the envelope filter — which is
   exactly the artifact-removal behaviour of req #1.
7. **Species fragmentation at covariance threshold.**  Cause: unsmoothed weak
   traces dipped below r=0.7.  Fix D7 (3-bin smoothing).
8. **Deconvolution comb of phantom masses.**  Cause: first implementation
   projected every peak onto *every* z.  Fix: project only at the assigned
   charge (`SEARCH: deconv`).

Final synthetic-data acceptance (all in `tests/test_pipeline.py`): 45 000 /
78 000 / 120 000 Da recovered with full ladders, z=1 artifact removed, 3
labelled deconvolution peaks, 25/25 tests green.

### Known limitations & future work

* **Isobaric collisions** (harmonic masses, e.g. m/z 3001 = A z15 = B z26 =
  C z40) merge into one peak that can keep only one charge state.  The
  covariance splitter warns when a group looks wrong.  Future: per-species
  trace deconvolution before merging.
* **Shadow fallback without isotopes**: if the data has no resolved ¹³C
  structure, guard (b) is inert and ties fall back to "more matches, then
  lower mass".  A real 4×-shadow could win on poor data; the GUI lets users
  tighten `min_charge`/`max_charge` to compensate.
* **Batch mode** writes one CSV per file; no combined summary table yet.
* **GUI not yet exercised on target machines** in this environment (no
  display/PySide6 in the dev sandbox); it compiles clean and mirrors the
  CLI code paths.  Smoke-test with `nativesms demo` on first run.
* UniDec engine adapter (`unidec_bridge.py`) is written against UniDec 9.x
  API (`pass_data_in`, `autorun`) but untested against a real install.

### Change recipes

* **Add a tunable**: add a field to `AppConfig` (auto-persisted), expose it
  in the parameter dock (`SEARCH: gui-params`), consume it in the analysis
  module, add/extend a test under `SEARCH: tests`.
* **Add a data format**: implement a module in `nativesms/rawio/` producing
  a `SpectrumFrame` (`SEARCH: spectrumframe`), register it in
  `rawio/loader.py` (`SEARCH: loader`).
* **Change charge logic**: everything is in `analysis/charge.py`; re-run
  `python -m pytest tests/test_charge.py tests/test_pipeline.py -q`.
* **Run everything**: `python -m pytest tests -q` (or `python tests/run_all.py`
  without pytest).

---

## Entry 2026-12-15 (2) — v0.1.1 zero-install / run-as-is refactor

**Trigger (user feedback).**  Requirement #7 says the package must *run as-is*
with all required libraries shipped; the v0.1.0 delivery instead told users to
`pip install -e .` plus four more packages.  This entry records the correction.

### What changed

* **D10 — SciPy removed entirely.**  `scipy.signal.find_peaks` replaced by
  `analysis.peaks.find_local_maxima` (numpy local maxima + windowed
  prominence approximation, `SEARCH: snr`); `scipy.cluster.hierarchy`
  replaced by an internal average-linkage agglomerative clustering in
  `analysis.covariance.cluster_species` (`SEARCH: covariance`).  Both are
  covered by new regression tests.  numpy remains the only hard dependency.
* **D11 — Stdlib tkinter GUI fallback.**  New `ui/tk_app.py` (`SEARCH: gui-tk`)
  implements the same core workflow with pure tkinter/ttk: chromatogram
  canvas with drag-to-select + pin overlays, labelled deconvolved spectrum
  with species colours, colour-coded peak table, parameter spinboxes, batch
  in a worker thread.  `cli._launch_gui` tries PySide6 first, then tkinter,
  then prints headless alternatives (`SEARCH: gui`).
* **D12 — Zero-install launchers.**  `run.py` (`SEARCH: launcher`) adds the
  checkout to `sys.path` and, *only if numpy is missing*, pip-installs it
  into `.libs/` next to the code and retries — first run bootstraps itself,
  every later run is offline.  `nativesms.sh` / `nativesms.bat` wrap it for
  one-word use on Linux/Windows.  `pip install -e .` is now purely optional
  (console command + recommended Qt GUI + pytest).
* **Docs/metadata updated**: pyproject dependencies reduced to numpy with
  `[gui] [raw] [config] [dev]` extras; requirements.txt rewritten around the
  run-as-is contract; README gained a dependency-policy table.

### Verification

* 27/27 tests pass (`python -m pytest tests -q`) with scipy present but
  unreferenced; `grep scipy nativesms/` shows no imports.
* `python run.py config show`, `--help` and the GUI fallback chain verified
  headless: missing PySide6 -> tkinter import OK -> clear "no display"
  message when no X server (expected in this sandbox).
* tkinter event loop itself still needs a smoke test on a machine with a
  display (`python run.py demo`) — see limitations.

### Updated known limitations

* The tkinter GUI is functionally simpler than the Qt one (static tick
  labels, no legend, batch logs to the warnings pane).  It exists so the
  package *runs anywhere*; use Qt where available.
* Everything else from the v0.1.0 entry stands (isobaric collisions, shadow
  fallback without isotopes, RAW runtime DLLs cannot be bundled — Thermo
  licence).

---

## Entry 2026-12-15 (3) — v0.2.1 tkinter GUI bugfix round (user feedback)

**Trigger (user feedback on the tkinter GUI).**  "Scaling is incorrect, no
charge envelope display, hover on a deconvolved peak should highlight the
matching charge envelope, label the envelopes, chromatogram needs zoom
out/reset and numeric range entry, and the charge bounds must be editable."

### What changed (all in `ui/tk_app.py`, anchors `SEARCH: gui-tk-*`)

* **Scaling fix** (`SEARCH: gui-tk`): every canvas binds `<Configure>` and
  redraws on resize/realisation — the old bug was drawing at a placeholder
  size before the window mapped, then never redrawing.  Spectrum labels are
  clamped inside the canvas; envelope labels get headroom via an 82% y-scale.
* **New EnvelopeCanvas** (`SEARCH: gui-tk-env`): charge state vs intensity
  per species; every point labelled `z=NN+` with its representative m/z
  below; dashed orange min/max bound lines; red highlight ring + bold label
  on the charge state matching the hovered deconvolved peak.
* **Hover → envelope link** (`SEARCH: gui-tk-spec`): `SpectrumCanvas` tracks
  peak pixel positions, fires `on_hover(species, charge)` within a 14 px
  radius; clicking locks the envelope (`TkApp.locked`).
* **Chromatogram controls** (`SEARCH: gui-tk-view`): Zoom in / Zoom out /
  Reset buttons, mouse-wheel zoom centred on the cursor (Windows `MouseWheel`
  + Linux `Button-4/5`), and numeric Start/End entries with **Set range**
  (ordered + clamped to data; syncs the view, selection and entries).
* **Editable charge bounds**: dedicated "Charge envelope bounds" frame
  (integer spinboxes + *Apply bounds & re-analyse*) next to the envelope —
  requirement #1's tunable is now visible where it matters and redraws the
  bound lines.
* **New pure function `compute_view(full, view, action, focus)`** implementing
  the spec in `tests/test_covariance.py::test_compute_view_zoom_reset_and_set`
  (added by the user as a head-less contract test).  Contract highlights:
  `reset` → full range; `in`/`out` scale the span ×2 / ÷2 around focus and
  clamp to data; `set` re-orders and clamps; **`view=None` + `in` is a no-op
  returning full** (the GUI passes an explicit base view so button/wheel
  zoom still works from the full range).  The continuous wheel zoom keeps
  the separate `zoom_view` helper.

### Verification

* 30/30 tests pass, including the user-added `compute_view` spec test and
  two new head-less tests (`tests/test_tk_gui.py`: `zoom_view`,
  `build_envelope`).
* `build_envelope` exercised on real pipeline output: species envelopes
  aggregate 13/18/18 charge states with correct representative m/z values.
* GUI event loop still needs a smoke test on a machine with a display.

### Still open

* The Qt GUI (`ui/app.py`) does not yet have the envelope/hover view —
  the tkinter GUI is the reference implementation for now.

---

## Entry 2026-12-15 (4) — v0.2.2 envelope display + peaks-per-envelope bounds

**Trigger (user feedback).**  (1) "charge envelope display should adopt
common practice, show the envelope as peaks, not connected dots";
(2) "when charge envelope is highlighted … keep the charge envelope zoom
the same" (hover must highlight without rescaling); (3) "the charge envelope
bound is to search for the number of peaks in the charge envelope not just
the number of charge bound — keep the charge bound, implement the number of
peaks bound as well."

### What changed

* **Envelope drawn as peaks** (`SEARCH: gui-tk-env`): `EnvelopeCanvas.draw`
  now renders each charge state as a stem from the baseline with a marker at
  the apex (native-MS convention); the grey connecting polyline is gone.
* **Hover never rescales** (`SEARCH: gui-tk-env`): `TkApp._display`
  computes one fixed axis scale `env_scale = (z_min-1, z_max+1, I_max)`
  across *all* species envelopes and passes it to every
  `EnvelopeCanvas.set_envelope` call, so switching/highlighting species on
  hover keeps the zoom identical; `set_envelope(..., scale=None)` still
  auto-ranges for head-less callers.
* **Peaks-per-envelope bounds** (`SEARCH: charge-filter`):
  * `AppConfig.envelope_min_peaks` (default 2) and
    `AppConfig.envelope_max_peaks` (default 0 = unlimited) are new fields;
  * `charge.build_mass_groups` rejects mass groups whose *member-peak
    count* falls outside the window (in addition to the existing charge-z
    bounds and min-envelope-states rule);
  * tkinter GUI: second spinbox row "Peaks per envelope: [min] to [max]
    (0 = no max)" in the bounds frame, validated by
    `action_apply_bounds` (min ≤ max, non-negative);
  * Qt GUI: matching "Min/Max peaks/envelope" rows in the parameter dock;
  * pipeline warning now reports both bound families.
* **Tests**: `tests/test_charge.py::test_envelope_peak_count_bounds`
  (min/max peak-count rejection, 0 = unlimited).  31/31 pass; sanity run on
  synthetic data: `envelope_min_peaks=25` removes everything (no envelope is
  that large), defaults still recover 45 000/78 000/120 000 Da.

### Notes

* "Number of peaks" counts *all member peaks* of a mass group, including
  isotopologue peaks (they are real peaks of the envelope).  If you ever
  want distinct-charge-state counting instead, that is
  `MassGroup.n_states` — swap the counter in `_count_ok`.

---

## Entry 2026-12-15 (5) — v0.2.3 peak table display fix

**Trigger (user feedback).**  "The table is not displayed correctly, fix
the GUI display issue."

### Diagnosis

The tkinter peak table had three display defects:

1. **No scrollbars** (x or y) — columns beyond the pane width were simply
   cut off and long lists unreachable;
2. **Fixed, non-stretching columns** — the table ignored window resizing;
3. **It inserted *every* detected peak** — the synthetic demo alone yields
   ~8 000–10 000 rows, which made the Treeview sluggish and the useful
   (charge-filtered) rows impossible to find.

### Fix (`SEARCH: gui-tk-table`)

* Table rebuilt inside a wrapper frame with **vertical + horizontal
  scrollbars**; columns now `stretch=True` with `minwidth` so they follow
  window resizes.
* New checkbox **"only charge-filtered (kept) peaks"** (default ON): the
  table shows the peaks the analysis actually uses, sorted by RT and
  species-coloured; unchecking reveals filtered peaks too.
* **Row cap** (`MAX_TABLE_ROWS = 5000`) plus a **count label**
  ("showing N of M peaks — capped at 5000") so nothing is hidden silently.
* Header labels/anchors tidied ("RT (min)", right-aligned).

31/31 tests still pass; module imports head-less.

---

## Entry 2026-12-15 (6) — v0.2.4 table row clipping fix (screenshot-driven)

**Trigger (user screenshot).**  Every table cell rendered with its bottom
half cut off (digits sliced horizontally) while headers, scrollbars and
colours were fine.

### Diagnosis

ttk computes a Treeview's `rowheight` from font metrics that can be stale
or wrong under HiDPI scaling / non-Clam themes, so rows end up shorter
than the text they contain — the cells clip.  The v0.2.3 rebuild had
scrollbars, stretch and filtering correct (screenshot confirms), but not
the style-level row height.

### Fix (`SEARCH: gui-tk-table`)

* New `configure_table_style(root)` in `ui/tk_app.py`: measures the real
  `TkDefaultFont` linespace and configures the ttk style explicitly —
  `rowheight = max(22, linespace + 8)`, the same font on cells, bold
  heading font, Clam theme forced.
* Called from both `TkApp.__init__` (before any Treeview exists) and
  `main()`, so it also applies when the app is embedded elsewhere.

31/31 tests pass; module imports head-less.

---

## Entry 2026-12-15 (7) — v0.2.5 chromatogram zoom/reset fixes

**Trigger (user feedback).**  "Reset zoom is not working properly, the zoom
on the chromatogram is broken."

### Diagnosis

The zoom *arithmetic* (`compute_view`, `zoom_view`) was already spec-tested
and correct; the breakage was in the interaction/drawing layer.  Three
defects produced the reported symptoms:

1. **Unclipped TIC polyline** — every point was mapped through `_t_to_px`
   regardless of the view, so when zoomed in, off-screen points got X
   coordinates far outside the plot rectangle and the line was painted
   across the margins and axis labels ("zoom is broken").
2. **Stray clicks collapsed the selection** — a plain click (press+release
   without ≥4 px of movement) set a zero-width selection; that value then
   flowed into "Set range", pinning and the y-scale ("reset zoom not
   working properly").
3. **Y-scale fallback** — a zoom window containing no scan points made
   `tmax` default to 1.0, flattening the trace against the top of the plot.

### Fix (`SEARCH: gui-tk-view`)

* Polyline now skips points outside `[v0, v1]` and clamps X/Y into the plot
  rectangle.
* `_release` treats drags < `MIN_DRAG_PX` (4) as stray clicks and restores
  the pre-press selection.
* Empty-view y-scale falls back to the global TIC maximum.
* **Double-click on the chromatogram = reset zoom** (bonus affordance).
* Regression tests: `tests/test_tk_gui.py` — zoom-in×3/out×3 round-trips to
  the full range exactly; wheel zoom-out terminates at the data bounds;
  zoom never leaves the data bounds.  34/34 pass.

---

## Entry 2026-12-15 (8) — v0.2.6 slice-driven views + grouped table

**Trigger (user request).**  "When I select a slice on the chromatogram,
retroactively update the mass spectrum on the right; mass spectrum on top,
deconvoluted chart in the middle; bottom table organised by deconvolved
mass, with time and charge states displayed as ranges."

### What changed (`SEARCH: gui-tk-mz`, `SEARCH: gui-tk-table`)

* **Retroactive slice update**: dragging a selection (or pressing *Set
  range*) now re-analyses just that slice in a worker thread and refreshes
  **all** right-hand views — no Apply/Pin needed.  `TkApp._on_selection_
  changed` → `_slice_async` → `_on_slice_done` → `_display`.  The
  chromatogram keeps showing the **full run** (`frame_full`) and the user's
  zoom survives (`ChromatogramCanvas.set_data(..., keep_view=True)`).
* **New top view — mass spectrum**: `MassSpectrumCanvas` draws the centroid
  m/z spectrum of the slice.  Pure helper `build_mass_spectrum(frame,
  bin_da)` bin-sums all scans (0.02 Da bins); bins are species-coloured
  when they match a charge-filtered peak (≤0.08 Da / 30 ppm), grey
  otherwise; top-20 peaks above 3% of max get m/z labels.
* **Layout**: right column is now strictly **mass spectrum (top) /
  deconvolved chart (middle) / table (bottom)**; the charge-envelope view
  and its bounds controls moved to the **left column** under the
  chromatogram (hover-highlighting still works).
* **Grouped table**: default rows are now **one per deconvolved mass** —
  columns *Mass (Da) · RT range · Charge range · Peaks · Σ Intensity ·
  Species*, built by pure helper `build_mass_table_rows(deconv_peaks,
  live_peaks)` (member peaks via `DeconvPeak.peak_indices`; RT min–max and
  z min–max as ranges).  The previous per-peak view is kept behind an
  "individual peaks" checkbox (with the kept-peaks filter and row cap).

### Verification

* 36/36 tests pass (2 new: `test_build_mass_spectrum_bins_and_sums`,
  `test_build_mass_table_rows_ranges`).
* End-to-end sanity on a synthetic slice (4.5–7.8 min): grouped table shows
  `M=45,000 · RT 4.53–6.09 · z 12–24 · n=17` and `M=78,000 · RT
  7.22–7.48 · z 20–38 · n=18`; mass-spectrum top peaks are the true
  charge-ladder m/z values (2501.0, 2648.1, 2369.4, …).
* GUI event loop still needs a display smoke test (`python run.py demo`).

---

## Entry 2026-12-15 (9) — v0.3.0 memory rework, UniDec-derived smoothing/suppression, outputs, GUI smoothness

**Trigger (user request).**  Optimize memory for large/real data without
limiting the load; learn from UniDec (open source, ships ThermoSupport and
a bundled Python) and port its charge-smoothing and artifact-suppression
mechanisms with toggles; add HTML report, high-resolution images of the
deconvolution and charge envelope, Excel table export; auto-generate them
on processing with names matching the input; make the GUI smoother than
UniDec's.

### Attribution (UniDec license clause 4)

Mechanisms in this entry are derived from **UniDec** (Universal
Deconvolution; Marty et al., *Anal. Chem.* 2015, 87, 4370,
DOI: 10.1021/acs.analchem.5b00140; github.com/michaelmarty/UniDec),
© University of Oxford / Arizona Board of Regents / UT Austin, under a
BSD-3-Clause-style license.  Per its clause 4, this package indicates
that UniDec mechanisms are used and passes on the citation request (also
shown in the generated HTML report footer).  Sources studied (UniDec
9.0.2 wheel): `unidec/tools.py::gsmooth`, the `z_smooth`/`m_smooth` GUI
toggles (`modules/gui_elements/ud_controls.py`), the
`suppression_satellite/harmonic/topn/topx` setting family studied via
`PublicScripts/ArtifactSuppression/*`, and `engine.raw_process(binsize)`
scan averaging.  UniDec's Thermo path uses the same RawFileReader core
(pythonnet) that our `epyraw` backend wraps — no code was needed there.

### Memory & speed rework (SEARCH: peak-merge, covariance, raw-backend)

* **Streaming peak merge**: `detect_peaks` folds each scan's candidates
  into the peak list immediately; the old code materialised every point of
  every scan first (tens of millions of tuples on real runs).  Same
  results, O(peaks) memory.
* **Vectorised covariance traces**: `build_traces` assigns points to peaks
  with two `searchsorted` calls per scan instead of re-scanning every
  spectrum per peak (O(peaks×scans×points) → O(scans×(log P + matches))).
* **float32 frames**: `load_data` stores spectra as float32 (halves the
  footprint; accumulations promote where needed).
* **Scan averaging** (UniDec `binsize` analogue): `AppConfig.scan_averaging`
  + `loader.average_spectra` combine N consecutive scans onto a shared
  0.02 Da grid — a long gradient costs a fraction of the memory.  Data is
  never limited or dropped (user constraint).
* **Chunked mass-spectrum binning** (GUI top view) avoids concatenating all
  scans.

### Charge smoothing + artifact suppression (SEARCH: artifacts)

New `analysis/artifacts.py`, ported/adapted per the attribution above:

* `gaussian_filter1d` — port of `tools.gsmooth` semantics (pure numpy;
  fixes the `np.convolve('same')` length pitfall for short series);
* `smooth_charge_profile` — Gaussian smoothing along the charge axis of
  each mass group (the z-smoothing intent), resampled on a 0.25-z grid;
* `suppress_artifacts` — peaks scoring below `artifact_min_ratio` of the
  smoothed envelope are removed (satellite/noise spikes that landed in a
  mass window), plus optional UniDec-style top-x removal
  (`artifact_topx_frac`).  Toggles: `charge_smoothing`,
  `artifact_suppression`, `artifact_min_ratio`, `artifact_topx_frac`
  (GUI: config + report footer).

### Outputs (SEARCH: outputs, outputs-png, outputs-xlsx)

New `reporting/` package, dependency-free:

* `png.py` — pure-python PNG rasteriser (Bresenham lines, filled circles,
  embedded 5×7 font) rendering **high-resolution** deconvolution and
  charge-envelope images at `image_scale` (default 3× ≈ 300 dpi-equiv);
  verified visually by rendering and inspecting the images;
* `xlsx.py` — minimal OOXML writer (zip + inline-string sheet XML), two
  sheets: deconvolved masses (grouped) and per-peak list;
* `report.py` — `generate_outputs(res, input_path, cfg)` writes
  `<stem>_report.html` (self-contained: base64-embedded PNGs, grouped
  table, parameters, warnings, UniDec attribution footer),
  `<stem>_deconvolution.png`, `<stem>_charge_envelope.png`,
  `<stem>_table.xlsx` — **named after the input file**; auto-generation
  on load/batch/CLI `process`, toggled by `auto_outputs` +
  `out_html`/`out_images`/`out_excel` (GUI toolbar checkbox + Export…
  button for manual export).

### GUI smoothness (SEARCH: gui-tk)

* Redraws coalesced through a single `after_idle` callback
  (`_schedule_redraw`) so rapid slice updates cannot queue redraws;
* slice analysis, output generation and batch all run in threads with
  status reporting;
* the memory/speed rework above is the main smoothness win on large data.

### Shared-code refactor

`build_mass_table_rows` → `analysis/tablerows.py`, `build_envelope` →
`analysis/envelope.py` (re-exported from `ui/tk_app.py`), so head-less
batch/report consumers never import tkinter.

### Verification

* 45/45 tests pass (new: `tests/test_artifacts.py` ×5, `tests/test_reporting.py` ×4);
* outputs inspected: PNGs rendered and viewed (font/layout/colors OK,
  right-edge label clipping fixed), XLSX re-opened as zip + XML parsed,
  HTML contains base64 images + grouped table;
* naming verified: `sample_run.raw` → `sample_run_report.html` etc.

---

## Entry 2026-12-15 (10) — v0.3.1 zero-dependency core (numpy fully optional)

**Trigger (user request).**  "The code still requires numpy, fix it" +
"clarify if I still need to install anything to load Thermo RAW data."

### What changed (`SEARCH: numpy-optional`)

The analysis core is now **pure Python standard library**; numpy is an
optional accelerator used only for the float32 storage path and the UniDec
bridge.  No install of any kind is required to run the package.

* New `nativesms/_mathx.py`: pure-Python `median`, `mad_sigma`,
  `local_maxima`, `interp`, `convolve_same`, `gaussian_kernel`, bisect
  wrappers — semantics identical to the numpy versions they replace.
* `SpectrumFrame` now stores **plain lists** (`times: list[float]`,
  `spectra: list[(mz_list, int_list)]`); the constructor normalises numpy
  inputs so backends/tests keep their array syntax.
* Rewritten pure: `peaks` (streaming merge on lists), `covariance`
  (bisect-window trace assignment, pure Pearson + average-linkage
  clustering), `deconv`, `artifacts` (Gaussian filter via `_mathx`),
  `charge` (bisect/median), `loader.average_spectra` (dict binning),
  `synthetic` (seeded `random.Random`), GUI `build_mass_spectrum` /
  `_fill_mass_spectrum` (dict binning + bisect), `reporting/png` (no numpy
  at all), `epyraw_backend` (list construction), `run.py` (no auto-install;
  prints an informational note when numpy is absent).
* Fixed two latent bugs found by the rewrite: `convolve_same` kernel-index
  offset (asymmetric smoothing) and `pairwise_scores` mean subtraction.

### Verification

* **45/45 tests pass twice**: with numpy installed, and with numpy *blocked*
  at import time (`PYTHONPATH=tests/block_numpy`, a `sitecustomize.py` that
  raises ImportError for `numpy`).  Same masses, same outputs in both modes.
* End-to-end pure-Python run (300-scan synthetic): 0.3 s, recovers
  45 000 / 78 000 / 120 000 Da, writes all four named outputs.
* `pyproject.toml` `dependencies = []` + `[accel]` extra; requirements.txt
  and README rewritten around the zero-dependency contract, including an
  explicit "what must I install for RAW?" answer (epyraw + runtime DLLs +
  .NET/mono — RAW only).

---

## Entry 2026-12-16 (11) — v0.3.2 layout fix, array storage, no-UI-freeze analysis

**Trigger (user feedback).**  "Duplicate MS window under the chromatogram;
chromatogram takes unnecessary space (make it smaller/more horizontal);
move the MS1 spectrum under the chromatogram and remove the duplicate;
optimize memory — calculation freezes the app, that is instability."

### The "duplicate MS window" explained and fixed (`SEARCH: gui-tk`)

What sat under the chromatogram was the **charge-envelope stem plot** —
visually a spectrum-like chart, hence "duplicate MS window" — packed with
`side="bottom"` *after* the chromatogram was packed with `expand=True`,
which also mis-ordered the left column.  Changes:

* Chromatogram: fixed short height (200 px, wide) — no longer expands.
* **MS1 mass spectrum moved to the left column, directly under the
  chromatogram** (grows into the remaining space).
* Envelope plot + bounds controls **moved to the right column**, between
  the deconvolution chart and the table (kept — hover highlighting stays,
  and it now sits next to the chart that drives it).  Nothing was deleted;
  removing it entirely would be a one-line change if ever wanted.
* Pack order corrected (top→bottom: controls, pin info, chromatogram, MS1).

### Memory (`SEARCH: memory`)

`SpectrumFrame` now stores spectra as `array('d')` m/z + `array('f')`
intensities instead of Python float lists (a list element costs ~32 bytes:
object header + pointer; an array element costs 8/4).  Measured on a
500 000-point frame: **6.0 MB stored vs ~32 MB** as lists (5.4×).  Arrays
are sequences, so every loop (zip/bisect/min/max/sum/slice) is unchanged.
`loader._as_float32` removed — float32 intensities are now the default
storage, numpy-free.

### No more UI freeze (`SEARCH: gui-tk`)

* The MS1 binning (`build_mass_spectrum`) now runs **inside the worker
  threads** (load / slice / re-analyse) and is carried on
  `NativeMSAnalysis.mz_spec`; the UI thread only draws.
* `action_apply` (and therefore Apply-bounds) is threaded via
  `_analyse_async` — previously it ran `run_analysis` on the main thread.
* Slice updates were already threaded; the main thread now only does light
  drawing (table rows, canvas items, coalesced redraws).

### Verification

45/45 tests pass with numpy and with numpy blocked (pure-Python storage
path exercised); analysis results identical (45 000 / 78 000 / 120 000 Da).

---

## Entry 2026-12-16 (12) — v0.4.0 shipping layout: install/ + docs/ + menu + license

**Trigger (user request).**  Ship the code: demo data under a menu that also
holds help + documentation; only run files outside, everything else in its
folder; run/install scripts folder named `install`; simple install doc for
Windows + Linux ending in a simple license statement; full license in its
own file called `license`.

### Layout (v0.4.0)

```
install/   run.py, nativesms.sh/.bat, install.sh/.bat   <- run + install scripts
 docs/     README.md, INSTALL.md, IMPLEMENTATION_LOG.md
 license   full license statement (app root)
 nativesms/, tests/, packaging/   (code, tests, build)
 pyproject.toml                   (pip/setuptools require it at root)
```

* `run.py` moved to `install/`; its `ROOT` is now the parent directory.
* `install.sh` / `install.bat`: Python + tkinter/numpy check, then optional
  `--accel / --gui / --raw / --all` extras (RAW = epyraw + runtime DLLs).
* `docs/INSTALL.md`: short Windows/Linux guide, ends with a simple license
  statement pointing at `license`.
* `license`: full statement — MIT-style for this code, the UniDec
  BSD-3-style clause 4 (citation passed on), Thermo RawFileReader terms,
  third-party components.
* `requirements.txt` moved to `packaging/`.

### GUI menu (SEARCH: gui)

New menu bar with a **Help** menu: *Demo data (synthetic run)* (moved off
the toolbar), *Documentation… / Install guide… / Implementation log…* (each
opens the docs/ file in a scrollable in-app window — no external viewer,
graceful fallback if docs/ is absent) and *About*.  `_docs_dir()` resolves
docs/ next to the package.

### Verification

45/45 tests with and without numpy; `install/run.py config show` works from
the new location; `install/install.sh` runs its checks; tk_app imports.

---

## Entry 2026-12-16 (13) — v0.4.1 root clickable launchers

**Trigger (user request).**  "In the app main folder, include a simple script
that pulls run clickable in linux and a separate one for windows. Finally a
install script for windows, and an install script for linux."

### Added (SEARCH: launcher)

* `run_linux.sh` (app root, exec bit set): double-click or run → GUI;
  arguments pass through to the CLI (`batch`, `process`, `config show`…).
* `run_windows.bat` (app root): double-click → GUI; `pause` on error so
  double-click users always see the message; finds `python` or `py`.
* Install scripts (already in `install/` per the v0.4.0 layout rule):
  `install/install.sh` (Linux/macOS) and `install/install.bat` (Windows) —
  Python/tkinter/numpy checks plus `--accel / --gui / --raw / --all` extras.

### Verification

`bash run_linux.sh config show` and `--help` work from the new location;
exec bit set; docs/README.md and docs/INSTALL.md updated; 45/45 tests
unchanged.

---

## Entry 2026-12-16 (14) — v0.5.0 self-contained shipping (own Python, PyMOL-style)

**Trigger (user requirement).**  "You need to ship the code with its own
python, dependencies, like pymol."

### What ships now

* **Frozen single-file bundles** with embedded CPython: `packaging/
  build_linux.sh` → `dist/nativesms` (built and self-verified in this repo,
  ~30 MB one-file ELF); `packaging/build_windows.bat` → `dist/nativesms.exe`
  (run on Windows — PyInstaller cannot cross-compile).  Everything installed
  on the build machine is embedded: numpy (accelerator), PySide6/pyqtgraph
  (Qt GUI), epyraw + RawFileReader runtime DLLs (RAW support).
* **`selftest` command / `--selftest` flag** (`SEARCH: launcher`): prints the
  embedded Python version, frozen status and every optional extra's
  availability, then runs the full analysis chain on a small synthetic frame
  and checks the known masses.  Exit 0 = healthy.  Build scripts call it
  automatically after building.
* Spec fixes found by actually building: script path anchored via
  `SPECPATH` (PyInstaller 6 has no `__file__` in specs); hidden imports and
  collect_all guarded by availability; `nativesms/__main__.py` uses an
  absolute import so the frozen top-level script works (relative imports
  fail without package context).

### Verification

`dist/nativesms --selftest` and `dist/nativesms selftest` run from the
frozen bundle: embedded Python 3.13, **tkinter available** (GUI bundled),
numpy available, analysis recovers 45 000 / 78 000 / 120 000 Da, exit 0.
Bundle size ~34 MB (one-file).  Source-mode suite 45/45.

Two build bugs found and fixed by actually building (both logged in the
spec comments): PyInstaller 6 specs have no `__file__` (anchor via
`SPECPATH`); and non-system Pythons keep `libtcl*/libtk*` next to the
interpreter where the dependency resolver cannot find them -- the spec now
copies them explicitly from the Tcl data dir's parent, after which the
frozen app reports `tkinter available`.

---

## Entry 2026-12-16 (15) — v0.5.1 display-area breathing room

**Trigger (user feedback).**  "Make the content in the display area slightly
smaller, so that the fonts are not pressing against the edge."

### Changes (SEARCH: gui-tk)

* **Smaller content area**: every canvas margin grew (e.g. right 16→30 px,
  top 26–30→32–36 px, bottom 36–40→44–48 px), so the plotted content sits
  further from the borders.
* **Slightly smaller fonts**: peak/charge labels 8→7 pt (bold when
  highlighted), axis ticks made explicit at 8 pt (y-ticks 7 pt), corner
  captions 7–8 pt.
* **New `_fit_label()` helper**: after creating any text item it measures
  the bounding box and nudges the label at least 5 px inside all four canvas
  edges — applied to deconvolution peak labels, MS1 peak labels, envelope
  `z=NN+` / m/z labels and the envelope title.  Labels can no longer press
  against or clip at a border regardless of window size.

### Verification

45/45 tests with and without numpy; tk_app imports head-less.

---

## Entry 2026-12-16 (16) — v0.6.0 fixed axes, Arial, matte UI, resizable panels

**Trigger (user request).**  "Fix the axis as well, allow changing the height
of the left panels. Set the y axis to 1, have 5 equally spaced bins, each
has 5 sub bins. All fonts used in the app needs to be arial. Make the
chromatogram twice as tall. Give the UI some rounded edges, use more matte
colors."

### Changes (SEARCH: gui-tk)

* **Fixed normalised y axis** — `_draw_fixed_y_axis()`: 0..1 with five equal
  bins (labelled ticks + gridlines at 0.0/0.2/0.4/0.6/0.8/1.0) and five
  unlabelled sub-bins per bin (minor ticks at 0.04).  Applied to all four
  canvases (chromatogram, MS1, deconvolution, envelope); data is normalised
  by the visible maximum so the 0-1 axis stays meaningful when zooming.
* **Resizable left panels** — the left column is now a vertical
  `PanedWindow` (chromatogram / MS1 hosts, weights 3:2): drag the sash to
  change their heights.  Chromatogram default height doubled (200 → 400 px).
* **Arial everywhere** — `configure_table_style()` sets every Tk named font
  (TkDefaultFont, TkTextFont, TkHeadingFont, TkMenuFont, …) to family
  *Arial*, and all canvas labels now use the `UI_FONT_FAMILY` constant;
  the optional Qt GUI sets `QFont("Arial")` on the application.
* **Rounded edges** — `_rounded_card()` draws a rounded plot card inside
  every canvas (Tk widgets are rectangular at OS level; Windows 11/macOS add
  native window rounding on top).
* **Matte colours** — new palette constants (`_BG_PANEL`, `_CARD`, `_GRID`,
  `_AXIS`, `_MUTED`, matte sand/blue-grey selection bands, terracotta
  highlight) replace the glossy literals throughout tk_app; the species
  palette in `analysis/labeling.py` is desaturated to match (used by GUI,
  PNGs and HTML reports alike).  ttk styles (frames, buttons, entries,
  spinboxes, treeview) restyled to the matte panel/card colours.

### Verification

45/45 tests with and without numpy; no stale colour literals left in
 tk_app (`grep` clean); tk_app imports head-less.

---

## Entry 2026-12-16 (17) — v0.6.1 cheap selection, explicit deconvolution

**Trigger (user request).**  "Allow click to select single slice in the
chromatogram, instead of retroactively update the deconvolution, stop that,
only update the bottom left MS spectrum. Let user deconvolution with a click
this save unneccessary use of memory and CPU resources."

### Changes (SEARCH: gui-tk)

* **Selection no longer re-analyses.**  `_on_selection_changed` now calls
  `_slice_spec_async`, which only bin-sums the slice (`build_mass_spectrum`)
  in a worker thread and refreshes the MS1 canvas via the refactored
  `_fill_mz_from_spec(spec, res)` (res optional -> neutral grey bins before
  any deconvolution).  The old retroactive `_slice_async` / `_on_slice_done`
  full-chain slice analysis is deleted.
* **Explicit deconvolution click:** new **Deconvolve slice** button in the
  chromatogram control row -> `action_deconvolve()` runs the full chain over
  the selected slice (or the pinned/default range, or the whole run) via the
  existing threaded `_analyse_async`.  *Apply & re-analyse* remains for
  parameter changes; **Pin selection** now only stores the range.
* `_fill_mass_spectrum(res, colors)` folded into `_fill_mz_from_spec(spec,
  res)`; `_display` passes the precomputed `res.mz_spec` when present.

### Verification

45/45 tests with and without numpy; no dangling references to the removed
methods (grep clean).

---

## Entry 2026-12-16 (18) — v0.6.2 slice deconvolution no longer locks zoom

**Trigger (user feedback).**  "After deconvolution of the slice in
chromatogram do not lock the zoom in the slice."

### Cause & fix (SEARCH: gui-tk)

`_analyse_async` stamped the *analysed* frame as `res.frame_full`.  When the
analysis ran on a slice, `_display` then used that slice as the chromatogram
source: the canvas data changed, `set_data(..., keep_view=True)` saw a
different times list and reset the view -- the chromatogram appeared locked
to the slice.

Fix: `_analyse_async` now always keeps the **full run** as `res.frame_full`
(`self.frame_full`), regardless of which frame the analysis consumed.  The
chromatogram source, its zoom and the selection band therefore survive a
slice deconvolution untouched; only the right-hand views update.

### Verification

45/45 tests with and without numpy.

---

## Entry 2026-12-16 (19) — v0.6.3 y axis shows true data values

**Trigger (user feedback).**  "The y-axis is not displaying true TIC is it?
Please make sure the equally spaced axis reflects the true values from the
datasets not a set bound."

### Change (SEARCH: gui-tk)

The v0.6.0 axis normalised intensities to a fixed 0-1 bound, hiding the real
scale.  `_draw_fixed_y_axis(cv, ..., vmax)` now keeps the equally-spaced bin
structure (5 bins, 5 sub-bins each) but labels the ticks with **true data
values**: axis top = the visible maximum (`vmax`), major ticks at k/5·vmax,
minor ticks at k/25·vmax, formatted by the new `_fmt_intensity()` (comma
thousands for >= 10, one decimal for >= 1, 3 significant digits below).

Per-canvas `vmax`: chromatogram = max TIC in the current view (zoom-aware);
MS1 = max bin; deconvolution = max deconvolved intensity; envelope = max
member intensity.  The label headroom factors (0.85 / 0.82) were removed so
the plotted maximum coincides exactly with the top tick; peak labels stay
inside the canvas via `_fit_label`.  Also removed a duplicated axis call in
SpectrumCanvas introduced by an earlier double edit.

### Verification

45/45 tests with and without numpy; grep confirms no stale 4-argument axis
calls or headroom factors remain.

---

## Entry 2026-12-16 (20) — v0.6.4 adaptive sub-bins on both axes

**Trigger (user request).**  "For both the x and y axis show 5-10 subbins,
depending on the height."

### Change (SEARCH: gui-tk)

Sub-bin density is now adaptive instead of a fixed 5 per major bin:

* **Y axis** (`_draw_fixed_y_axis`): sub-bins per major bin =
  `clamp(plot_height_px // 60, 5, 10)` -- 5 on short plots, up to 10 on
  tall ones (e.g. 420 px -> 7, 600+ px -> 10).
* **X axis** (new `_x_subbin_count` + `_draw_x_minor_ticks`): sub-bins per
  major interval = `clamp(plot_width_px // 90, 5, 10)`, drawn as short
  minor ticks between the labelled majors on the chromatogram, MS1 and
  deconvolution canvases (the envelope's x axis is charge state, labelled
  per stem, so it keeps no tick row).
* Major structure unchanged: 5 bins, true-value labels, gridlines.

### Verification

45/45 tests with and without numpy; helper spot-checked across sizes
(width 300->5, 700->7, 1000+->10; height 150->5, 420->7, 600+->10).

---

## Entry 2026-12-16 (21) — v0.6.5 black axes, visible bins

**Trigger (user feedback).**  "Make the axis black, the bins needs to be
visible."

### Change (SEARCH: gui-tk)

* `_AXIS` -> `#000000`: axis lines, major tick marks, tick *text* and peak
  marker outlines are now pure black (y-tick labels moved from the muted
  grey to `_AXIS` as well).
* `_GRID` -> `#8a857b`: gridlines and minor (sub-bin) ticks darkened from
  the near-invisible `#d9d5cd` so the bin structure reads clearly on the
  matte card.

### Verification

45/45 tests with and without numpy.

---

## Entry 2026-12-16 (22) — v0.7.0 adducts as same-species classification

**Trigger (user request).**  "In the deconvolution implement adducts, allow
certain adducts to be classified as the same species. The list can be set
and applied to the peaks with each adduct type toggle on or off, which
retroactively updates the table."

### New feature (SEARCH: adducts)

* `config.Adduct` dataclass (name, ion mass, enabled, n_max) +
  `AppConfig.adduct_list` (default Na⁺/K⁺/NH₄⁺) + `adduct_tol_da`;
  JSON round-trip converts dicts back to `Adduct`.
* `analysis/adducts.py`: `find_adduct_links` (peak M − n·a matching another
  charged peak's mass within tol) and `apply_adduct_correction` (relabel
  `p.mass` to apo mass, record `p.adduct`/`p.adduct_n`; idempotent).
* Pipeline step 2a applies the correction before grouping, so covariance,
  deconvolution and the table all see corrected masses; a warning reports
  the reassignment count and enabled adducts.
* `deconv.deconvolve` projects the (corrected) `p.mass`, folding adduct
  series onto the apo envelope.
* GUI: toolbar **Adducts…** editor (per-row toggle/name/mass/max-n,
  Add row / Remove last / Apply & update); applying rewrites the config and
  calls `_retro_update()` which re-runs the cached analysis
  (`last_frame`/`last_tr`) so the table updates retroactively.  Grouped
  table gained an **Adduct peaks** column.

### Detection/robustness fixes this required (SEARCH: snr, peak-merge)

* **Valley-aware peak detection**: centroids binned to `peak_bin_da` with
  zero valleys inserted across gaps > `peak_valley_da`, so resolved shoulder
  peaks (adduct doublets) are detectable local maxima; detected bins snap
  back to the strongest centroid in the bin.
* **Edge-inclusive `local_maxima`** (strict against the single interior
  neighbour at the edges) so a peak at index 0/n-1 is found.
* **`_dedupe` pass** after the streaming merge: duplicate objects at the
  same m/z (noise overflowing the 40-peak recency window) are merged.
* **RT co-elution window in the charge-ladder greedy**: a hypothesis may
  only keep matches inside one RT window, stopping shadow masses (e.g. 2·M)
  from stealing other species' peaks at doubled charges.

### Verification

50/50 tests with and without numpy, including `tests/test_adducts.py`
(links, disabled adducts, idempotent correction, pipeline fold-in vs
separate series when toggled off, config round-trip).

---

*End of log. Append new entries below the horizontal rule, newest first.*
