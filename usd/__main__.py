"""Command line entry point.

    python -m usd                  open the overlay window
    python -m usd --console        print the same numbers to a terminal
    python -m usd --source sim     rehearse against a simulated race
    python -m usd discover         report what each game exposes on this PC
    python -m usd report           how the last race went, as a page in the browser
    python -m usd selftest         run the maths against known scenarios
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
import sys
import time

from .app import Engine, connect
from .config import Config, default_config_path
from . import __version__
from .render import format_readout


def cmd_console(cfg: Config, args) -> int:
    engine = Engine(cfg)
    try:
        desc = engine.connect()
    except Exception as exc:
        print(f"Could not connect:\n{exc}", file=sys.stderr)
        return 2
    engine.laps_before_stop = args.stop_in
    for note in getattr(cfg, "load_notes", []):
        print(f"  note: {note}")
    print(f"Ultimate Strategy Dash {__version__}\nSource: {desc}\nCtrl-C to stop.\n")
    interval = 1.0 / max(cfg.update_hz, 0.5)
    try:
        while True:
            engine.poll()
            r = engine.readout()
            sys.stdout.write("\x1b[2J\x1b[H")
            print(f"Ultimate Strategy Dash {__version__}")
            print(format_readout(r))
            time.sleep(max(interval, 0.25))
    except KeyboardInterrupt:
        print()
        return 0
    finally:
        engine.close()


def cmd_discover(cfg: Config, args) -> int:
    """Report exactly what this machine exposes, for diagnosing a bad setup."""
    which = args.source if args.source != "auto" else None
    print(f"config: {default_config_path()}\n")

    if which in (None, "rest"):
        from .sources.rest import LmuRestSource
        print("== LMU REST API ==")
        info = LmuRestSource(cfg.rest_base).discover()

        # Lead with the conclusions, so nothing that matters gets truncated.
        print(f"  reachable : {info.get('reachable')}  "
              f"({info.get('reachable_detail', '')})")
        if "hint" in info:
            print(f"  hint      : {info['hint']}")
        print(f"  fuel ratio: {info.get('fuel_ratio_found')}")
        parsed = info.get("parsed")
        if isinstance(parsed, dict):
            print("  parsed    :")
            for key, value in parsed.items():
                print(f"      {key:16s} {value}")
        elif parsed:
            print(f"  parsed    : {parsed}")
        print(f"  validation: {info.get('validation', 'not attempted')}")
        if "session_fields_seen" in info:
            print(f"  clock     : found {info.get('clock_fields_found')}")
            print(f"  session fields seen: {', '.join(info['session_fields_seen'])}")

        paths = info.get("swagger_paths")
        if paths:
            print(f"\n  -- endpoints this build serves "
                  f"({len(paths)}, from {info.get('swagger_source')}) --")
            for path in paths:
                print(f"      {path}")
        elif "swagger_html" in info:
            print(f"\n  swagger UI at {cfg.rest_base}{info['swagger_html']} "
                  f"(no machine-readable spec found)")
        else:
            print("\n  no swagger spec served by this build")

        # Repairs first, then the pit menu pages in full: they were once cut
        # off the end of a truncated dump by 38 cars' worth of standings.
        repairs = info.get("repair_fields")
        if repairs is not None:
            print("\n  -- repair / damage fields in the pit menu pages --")
            if not repairs:
                print("      none found (run again with damage on the car to compare)")
            for path, where, value in repairs:
                print(f"      {path}  {where} = {value}")
        pit_menu = info.get("pit_menu")
        if pit_menu:
            print("\n  -- pit menu pages (full) --")
            print(json.dumps(pit_menu, indent=2, default=str))
            if args.dump:
                os.makedirs(args.dump, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                saved = os.path.join(args.dump, f"pitmenu-{stamp}.json")
                with open(saved, "w", encoding="utf-8") as fh:
                    json.dump(pit_menu, fh, indent=2, default=str)
                print(f"\n  pit menu pages also saved to: {saved}")

        print("\n  -- raw payloads --")
        print(json.dumps(info.get("endpoints", {}), indent=2, default=str)[:60000])
        print()

    if which in (None, "sharedmem"):
        from .sources.sharedmem import LAYOUTS, LmuSharedMemorySource
        import ctypes
        print("== LMU shared memory ==")
        for pack, layout in LAYOUTS.items():
            print(f"  layout pack={pack}: scoring="
                  f"{ctypes.sizeof(layout['rF2Scoring'])} bytes, telemetry="
                  f"{ctypes.sizeof(layout['rF2Telemetry'])} bytes")
        src = LmuSharedMemorySource(tank_capacity=cfg.tank_capacity,
                                    tank_capacities=cfg.tank_capacities)
        try:
            src.open()
        except Exception as exc:
            print(f"  not available: {exc}")
        else:
            print(f"  opened: {src.describe()}")
            ok, problems = src.validate()
            print(f"  validation: {'PASS' if ok else 'FAIL'}")
            for p in problems:
                print(f"    - {p}")
            snap = src.read()
            if snap:
                print(f"  track   : {snap.track_name} ({snap.track_length:.0f} m)")
                print(f"  clock   : {snap.session_time_remaining:.0f}s remaining")
                print(f"  fuel    : {snap.fuel:.2f} / {snap.fuel_capacity:.1f} L")
                print(f"  cars    : {len(snap.cars)}")
                for c in snap.cars[:6]:
                    print(f"    P{c.place_overall:<3d} {c.driver[:20]:20s} "
                          f"{c.car_class[:10]:10s} lap {c.laps_completed:3d} "
                          f"{c.lap_distance:8.1f} m last {c.last_lap_time:7.2f}"
                          f"{'  <- you' if c.is_player else ''}")
            if args.dump:
                written = src.dump(args.dump)
                print(f"  raw buffers written to: {', '.join(written)}")
            src.close()
        print()

    if which in (None, "r3e"):
        from .sources.r3e import R3eSource
        print("== RaceRoom shared memory ==")
        src = R3eSource(cfg.tank_capacity, cfg.tank_capacities)
        try:
            src.open()
        except Exception as exc:
            print(f"  not available: {exc}")
        else:
            ok, problems = src.validate()
            print(f"  validation: {'PASS' if ok else 'FAIL'}")
            for p in problems + src.notes:
                print(f"    - {p}")
            snap = src.read()
            if snap is None:
                print("  no session: get on track and run this again")
            else:
                me = snap.player
                print(f"  track   : {snap.track_name} ({snap.track_length:.0f} m)")
                print(f"  clock   : {snap.session_time_remaining:.0f}s remaining")
                if snap.max_laps:
                    print(f"  race over {snap.max_laps} laps: not planned")
                print(f"  fuel    : {snap.fuel:.2f} / {snap.fuel_capacity:.1f} L")
                if snap.has_energy:
                    print(f"  energy  : {snap.virtual_energy:.1f} %VE")
                print(f"  window  : {snap.pit_window or 'no obligatory stop'}")
                print(f"  cars    : {len(snap.cars)}, you in "
                      f"{me.car_class if me else 'none of them'}")
            src.close()
    return 0


def cmd_selftest(cfg: Config, args) -> int:
    import unittest
    loader = unittest.TestLoader()
    suite = loader.discover("tests")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


def cmd_report(cfg: Config, args) -> int:
    import webbrowser
    from pathlib import Path
    from .report import write
    try:
        made = write(args.log, directory=cfg.log_dir)
    except OSError as exc:
        print(f"Could not make the report: {exc}", file=sys.stderr)
        return 2
    if made is None:
        print("No race of two laps or more in "
              + (args.log or "the race logs") + ".", file=sys.stderr)
        return 1
    print(f"wrote {made}")
    if not args.no_open:
        webbrowser.open(Path(made).resolve().as_uri())
    return 0


def cmd_gui(cfg: Config, args) -> int:
    from .ui import run_window
    return run_window(cfg, stop_in=args.stop_in, config_path=args.config)


def main(argv=None) -> int:
    """`_main`, whether or not there is a terminal to print to."""
    from .windowless import guarded
    return guarded(lambda: _main(argv))


def _main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="usd",
        description="Ultimate Strategy Dash: live fuel and pit strategy for timed races in "
                    "Le Mans Ultimate and RaceRoom.",
    )
    ap.add_argument("--version", action="version",
                    version=f"Ultimate Strategy Dash {__version__}")
    ap.add_argument("command", nargs="?", default="run",
                    choices=["run", "discover", "selftest", "config", "report"])
    ap.add_argument("--log", default=None, metavar="FILE",
                    help="report: this race log instead of the last race")
    ap.add_argument("--no-open", action="store_true",
                    help="report: write the page without opening it")
    ap.add_argument("--console", action="store_true",
                    help="print to the terminal instead of opening a window")
    ap.add_argument("--source", default=None,
                    choices=["auto", "sharedmem", "rest", "r3e", "sim"],
                    help="override the telemetry source")
    ap.add_argument("--stop-in", type=int, default=1, metavar="N",
                    help="pit on your Nth crossing of the line (default 1)")
    ap.add_argument("--damage", type=float, default=0.0, metavar="SECONDS",
                    help="practice (--source sim) only: start with damage that "
                         "takes this long to repair")
    ap.add_argument("--config", default=None, help="path to config.json")
    ap.add_argument("--dump", default=None, metavar="DIR",
                    help="discover: save raw shared memory buffers and the pit menu pages here")
    ap.add_argument("--write-config", action="store_true",
                    help="write a config file with the current defaults and exit")
    args = ap.parse_args(argv)

    cfg = Config.load(args.config)
    if args.source:
        cfg.source = args.source
    # Not a config field, so it is never written to the file.
    cfg.sim_repair = max(0.0, args.damage)
    if args.write_config:
        print(f"wrote {cfg.save(args.config)}")
        return 0

    if args.command == "config":
        path = args.config or default_config_path()
        print(f"config file : {path}")
        print(f"exists      : {os.path.exists(path)}")
        for note in getattr(cfg, "load_notes", []):
            print(f"note        : {note}")
        print(f"\neffective source: {cfg.source}")
        print("\nsettings in force:")
        for key, value in sorted(asdict(cfg).items()):
            print(f"    {key:28s} {value}")
        return 0

    if args.command == "discover":
        if args.source is None:
            args.source = "auto"
        return cmd_discover(cfg, args)
    if args.command == "report":
        return cmd_report(cfg, args)
    if args.command == "selftest":
        return cmd_selftest(cfg, args)
    return cmd_console(cfg, args) if args.console else cmd_gui(cfg, args)


if __name__ == "__main__":
    sys.exit(main())
