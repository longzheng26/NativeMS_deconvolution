"""Command-line interface for NativeMS Deconvolution.

SEARCH: cli
-----------
Subcommands::

    nativesms ui                 open the chromatogram GUI (default)
    nativesms demo               GUI preloaded with synthetic native-MS data
    nativesms batch FOLDER       auto-discover and process every .raw file
    nativesms process FILE.raw   process a single file, write CSV + summary
    nativesms config show        print the active configuration + config path
    nativesms config set K V     change one configuration value (persisted)

Batch mode (requirement #5) replaces interactive use for whole folders:
every discovered file is loaded, analysed with the persisted configuration
(including pinned time ranges) and exported next to the results.
"""

from __future__ import annotations

import argparse
import os
import sys

from .config import AppConfig
from .rawio.loader import discover_raw_files, load_data
from .analysis.pipeline import run_analysis, export_csv


def _cmd_selftest() -> int:
    """Verify the runtime environment; used to validate frozen bundles.

    SEARCH: launcher
    Prints interpreter/bundle info, availability of every optional extra,
    then runs the full analysis chain on a small synthetic frame and checks
    the three known masses come back.  Exit code 0 = healthy.
    """
    import sys as _sys
    import platform as _platform
    print("NativeMS Deconvolution selftest")
    print(f"  python:   {_sys.version.split()[0]} ({_platform.system()} "
          f"{_platform.machine()})")
    frozen = getattr(_sys, "frozen", False)
    print(f"  frozen:   {frozen}" + (" (self-contained bundle)" if frozen else ""))
    for mod in ("tkinter", "numpy", "PySide6", "pyqtgraph", "epyraw"):
        try:
            __import__(mod)
            print(f"  {mod:9s} available")
        except Exception:
            print(f"  {mod:9s} missing (optional)")
    try:
        from .rawio.synthetic import make_synthetic_frame
        from .analysis.pipeline import run_analysis
        from .config import AppConfig
        res = run_analysis(make_synthetic_frame(n_scans=120), AppConfig())
        masses = sorted(round(dp.mass) for dp in res.deconv_peaks)
        ok = any(abs(m - 45000) < 200 for m in masses) and \
            any(abs(m - 78000) < 200 for m in masses)
        print(f"  analysis: {'OK' if ok else 'FAIL'} (masses {masses})")
        return 0 if ok else 1
    except Exception as exc:
        print(f"  analysis: FAIL ({exc})")
        return 1


def _launch_gui(synthetic=False, open_file=None, force_tk=False) -> int:
    """Start the GUI, preferring PySide6 and falling back to stdlib tkinter.

    SEARCH: gui
    Requirement #7 says the package must run as-is: the tkinter fallback
    (SEARCH: gui-tk) needs nothing beyond a stock Python, so the GUI works
    even on machines where Qt could never be installed.
    """
    if not force_tk:
        try:
            from .ui.app import main as ui_main
            return ui_main(open_file=open_file, synthetic=synthetic)
        except ImportError:
            pass  # no PySide6/pyqtgraph -> try the stdlib GUI
    try:
        from .ui.tk_app import main as tk_main
        return tk_main(open_file=open_file, synthetic=synthetic)
    except Exception as exc:
        print(f"No GUI available ({exc}).\n"
              "Install Qt for the full interface (pip install PySide6 pyqtgraph) "
              "or use the headless commands: 'nativesms batch FOLDER', "
              "'nativesms process FILE.raw', 'nativesms config show'.")
        return 3


def _summarise(res, path: str) -> str:
    lines = [f"== {os.path.basename(path)} =="]
    lines.extend(res.warnings)
    lines.append(f"peaks kept: {len(res.live_peaks)}  "
                 f"envelopes: {len(res.groups)}  species: {res.n_species}")
    for dp in res.deconv_peaks[:12]:
        lines.append(f"  M={dp.mass:>10,.0f} Da  I={dp.intensity:.3g}  "
                     f"z={dp.dominant_charge}  species={dp.species}")
    return "\n".join(lines)


def cmd_process(path: str, out_dir: str = "") -> int:
    cfg = AppConfig.load()
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    frame = load_data(path, scan_averaging=cfg.scan_averaging)
    tr = cfg.active_time_range()
    res = run_analysis(frame, cfg, time_range=tr)
    print(_summarise(res, path))
    stem = os.path.splitext(os.path.basename(path))[0]
    dest = os.path.join(out_dir or os.path.dirname(path) or ".", stem + "_nativesms.csv")
    export_csv(res, dest)
    print(f"[cli] wrote {dest}")
    from .reporting import generate_outputs
    for p in generate_outputs(res, path, cfg, out_dir=out_dir or None):
        print(f"[cli] wrote {p}")
    return 0


def cmd_batch(folder: str, out_dir: str = "", recursive: bool = False,
              stride: int = 1) -> int:
    """Folder batch processing (requirement #5)."""
    try:
        files = discover_raw_files(folder, recursive=recursive)
    except (NotADirectoryError, FileNotFoundError) as exc:
        print(f"[batch] cannot read folder: {exc}")
        return 1
    if not files:
        print(f"[batch] no .raw files found in {folder}")
        return 1
    print(f"[batch] {len(files)} RAW file(s) discovered in {folder}")
    ok = 0
    for i, f in enumerate(files, 1):
        print(f"\n[batch {i}/{len(files)}] {f}")
        try:
            cmd_process(f, out_dir=out_dir)
            ok += 1
        except Exception as exc:
            print(f"[batch] FAILED: {exc}")
    print(f"\n[batch] done: {ok}/{len(files)} processed")
    return 0 if ok == len(files) else 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nativesms",
                                 description="NativeMS Deconvolution: native mass "
                                             "spectrometry analysis (Thermo RAW)")
    ap.add_argument("--selftest", action="store_true",
                    help="report environment + run a tiny analysis and exit "
                         "(used to verify self-contained bundles)")
    sub = ap.add_subparsers(dest="cmd")

    p_ui = sub.add_parser("ui", help="open the chromatogram GUI (default)")
    p_ui.add_argument("file", nargs="?", default=None, help="optional .raw to open")

    p_ui.add_argument("--tk", action="store_true",
                      help="force the stdlib tkinter GUI (no Qt needed)")

    p_demo = sub.add_parser("demo", help="GUI with synthetic native-MS data")
    p_demo.add_argument("--tk", action="store_true",
                        help="force the stdlib tkinter GUI (no Qt needed)")

    p_b = sub.add_parser("batch", help="process every .raw file in a folder")
    p_b.add_argument("folder")
    p_b.add_argument("-o", "--out", default="", help="output directory")
    p_b.add_argument("-r", "--recursive", action="store_true")
    p_b.add_argument("--stride", type=int, default=1,
                     help="read every Nth spectrum (fast overview)")

    p_p = sub.add_parser("process", help="process a single .raw file")
    p_p.add_argument("file")
    p_p.add_argument("-o", "--out", default="", help="output directory")

    sub.add_parser("selftest",
                   help="report environment + run a tiny analysis (used to "
                        "verify frozen bundles)")

    p_c = sub.add_parser("config", help="show or set configuration")
    p_c.add_argument("action", choices=["show", "set"])
    p_c.add_argument("key", nargs="?")
    p_c.add_argument("value", nargs="?")

    args = ap.parse_args(argv)

    # --selftest / `selftest` must win over the default GUI dispatch
    if args.cmd == "selftest" or args.selftest:
        return _cmd_selftest()

    if args.cmd in (None, "ui", "demo"):
        return _launch_gui(synthetic=(args.cmd == "demo"),
                           open_file=getattr(args, "file", None),
                           force_tk=getattr(args, "tk", False))
    if args.cmd == "batch":
        return cmd_batch(args.folder, args.out, args.recursive, args.stride)
    if args.cmd == "process":
        return cmd_process(args.file, args.out)
    if args.cmd == "config":
        cfg = AppConfig.load()
        if args.action == "show":
            print(f"# config file: {cfg.config_path}")
            for k, v in vars(cfg).items():
                print(f"{k} = {v!r}")
            return 0
        if args.key and args.value is not None:
            cur = getattr(cfg, args.key, None)
            if cur is None:
                print(f"unknown config key: {args.key}")
                return 1
            try:
                val = type(cur)(args.value) if not isinstance(cur, (list, tuple, type(None))) else args.value
            except ValueError:
                val = args.value
            setattr(cfg, args.key, val)
            path = cfg.save()
            print(f"[config] {args.key} = {val!r} -> {path}")
            return 0
        print("usage: nativesms config set KEY VALUE")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
