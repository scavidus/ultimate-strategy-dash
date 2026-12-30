"""Capture the overlay in each of the states the manual has to explain.

Windows only: the window is grabbed through GDI, which is also the only way
to photograph a composited Tk window without a screenshot key. The PNG is
written by hand for the same reason everything else here is - no libraries.

    python tools/shots.py            writes docs/manual-*.png
"""
from __future__ import annotations

import ctypes
import os
import struct
import sys
import time
import zlib
from ctypes import wintypes
from types import SimpleNamespace
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from usd import ui                                            # noqa: E402
from tools.testscreen import corner, open_there                  # noqa: E402
from usd.app import FINISHED, Engine, Readout                            # noqa: E402
from usd.config import Config                                 # noqa: E402
from usd.model import RaceSetup, Snapshot                     # noqa: E402
from usd.startfuel import StartFuel                           # noqa: E402
from usd.estimator import Estimate                            # noqa: E402
from usd.render import repair_pays                            # noqa: E402
from usd.strategy import (CarTiming, FuelSettings, plan_fastest,   # noqa: E402
                          save_base, save_step)

DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "docs")
SETTINGS = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                        refuel_rate=2.5, refuel_overhead=3.0,
                        pit_lane_loss=29.3, pit_exit_fraction=0.05,
                        pit_lane_fuel=0.3)


def write_png(path: str, w: int, h: int, rgb: bytes) -> None:
    raw = bytearray()
    for y in range(h):
        raw.append(0)                              # filter: none
        raw += rgb[y * w * 3:(y + 1) * w * 3]

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n"
                 + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                 + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                 + chunk(b"IEND", b""))


def grab(hwnd: int, w: int, h: int) -> bytes:
    """The window's pixels, as RGB."""
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    src = user32.GetWindowDC(hwnd)
    dst = gdi32.CreateCompatibleDC(src)
    bmp = gdi32.CreateCompatibleBitmap(src, w, h)
    gdi32.SelectObject(dst, bmp)
    # PW_RENDERFULLCONTENT: without it a composited window comes back black.
    if not user32.PrintWindow(hwnd, dst, 2):
        gdi32.BitBlt(dst, 0, 0, w, h, src, 0, 0, 0x00CC0020)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long),
                    ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    info = BITMAPINFOHEADER()
    info.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.biWidth, info.biHeight = w, -h          # negative: rows top-down
    info.biPlanes, info.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(dst, bmp, 0, h, buf, ctypes.byref(info), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(dst)
    user32.ReleaseDC(hwnd, src)
    # BGRA to RGB by strided slice, not a loop over half a million pixels -
    # and `buf.raw` once, because every reference to it copies the buffer.
    raw = buf.raw
    out = bytearray(w * h * 3)
    out[0::3], out[1::3], out[2::3] = raw[2::4], raw[1::4], raw[0::4]
    return bytes(out)


def readout(my_fraction: float, fuel: float, remaining: float = 2100.0
            ) -> Readout:
    plan = plan_fastest(now=0.0, time_remaining=remaining,
                     leader=CarTiming(0.5, 210.0),
                     me=CarTiming(my_fraction, 210.0),
                     fuel_now=fuel, settings=SETTINGS,
                     sigma_leader=2.5, sigma_me=2.5, mc_runs=600, seed=3)
    est = Estimate(ok=True, energy=fuel, energy_per_lap=7.4, fuel=fuel * 0.84,
                   fuel_reported=True, fuel_ratio=0.84, ratio_source="telemetry",
                   my_pace=210.0, leader_pace=210.0, leader_class="Hypercar",
                   my_fraction=my_fraction, leader_fraction=0.5,
                   time_remaining=remaining, refuel_seconds_per_percent=0.40,
                   leader_energy=61.0, leader_energy_per_lap=4.3,
                   leader_energy_laps=5, leader_stops_basis="energy",
                   leader_stops_estimated=0, leader_stop_margin_laps=2.4,
                   leader_stops_done=2, refuel_measured=True,
                   refuel_stops_seen=1)
    return Readout(ok=True, status="live", plan=plan, estimate=est,
                   source="rest", pit_lane_text="29s Spa-Francorchamps",
                   pit_lane_known=True, split_threshold=0.05)


def litres_readout() -> Readout:
    """An Oreca: no virtual energy, a 75 litre tank, about 3.1 L a lap."""
    settings = FuelSettings(fuel_per_lap=3.1, tank_capacity=75.0, reserve=1.0,
                            refuel_rate=2.0, refuel_overhead=3.0,
                            pit_lane_loss=29.3, pit_exit_fraction=0.05,
                            pit_lane_fuel=0.3)
    plan = plan_fastest(now=0.0, time_remaining=2100.0,
                     leader=CarTiming(0.5, 210.0), me=CarTiming(0.65, 210.0),
                     fuel_now=12.0, settings=settings,
                     sigma_leader=2.5, sigma_me=2.5, mc_runs=600, seed=3)
    est = Estimate(ok=True, fuel=12.0, fuel_reported=True, fuel_per_lap=3.1,
                   fuel_samples=5, limit_unit="L", limit_capacity=75.0,
                   my_pace=210.0, leader_pace=210.0, leader_class="Hypercar",
                   my_class="LMP2", my_fraction=0.65, time_remaining=2100.0,
                   refuel_seconds_per_percent=0.50, leader_energy=61.0,
                   leader_energy_per_lap=4.3, leader_energy_laps=5,
                   leader_stops_basis="energy", leader_stops_estimated=0,
                   leader_stop_margin_laps=2.4, leader_stops_done=2,
                   refuel_measured=True, refuel_stops_seen=1)
    return Readout(ok=True, status="live", plan=plan, estimate=est,
                   source="rest", pit_lane_text="29s Spa-Francorchamps",
                   pit_lane_known=True, split_threshold=0.05)


def strategy_readout(fuel: float, remaining: float, my_fraction: float,
                     laps_done: int, last_lap: Optional[float] = None,
                     repair: float = 0.0, **kw) -> Readout:
    """A GT3 race long enough for the strategy to matter: 3.1% a lap on a
    full 100% tank, 109.5 s laps, a 29 s lane."""
    settings = FuelSettings(fuel_per_lap=3.1, tank_capacity=100.0, reserve=1.0,
                            refuel_rate=2.45, refuel_overhead=3.0,
                            pit_lane_loss=29.0, pit_exit_fraction=0.05,
                            pit_lane_fuel=0.3, pit_loss_sigma=5.0,
                            normal_per_lap=3.1,
                            repair_time=repair)
    plan = plan_fastest(now=0.0, time_remaining=remaining,
                     leader=CarTiming(0.4, 94.5, 1, 34.0),
                     me=CarTiming(my_fraction, 109.5), fuel_now=fuel,
                     settings=settings, sigma_leader=0.7, sigma_me=0.6,
                     mc_runs=800, seed=3)
    est = Estimate(ok=True, energy=fuel, energy_per_lap=3.1, fuel=fuel * 0.99,
                   fuel_reported=True, fuel_ratio=0.99, ratio_source="telemetry",
                   my_pace=109.5, leader_pace=94.5, leader_class="Hypercar",
                   my_class="GT3", my_fraction=my_fraction, leader_fraction=0.4,
                   time_remaining=remaining, refuel_seconds_per_percent=0.41,
                   leader_energy=61.0, leader_energy_per_lap=3.1,
                   leader_energy_laps=5, leader_stops_basis="energy",
                   leader_stops_estimated=1, leader_stop_margin_laps=-2.4,
                   leader_stops_done=1, refuel_measured=True,
                   refuel_stops_seen=1, my_laps_completed=laps_done,
                   energy_last_lap=last_lap,
                   fuel_last_lap=last_lap and last_lap * 0.99,
                   burn_ratio=0.99, burn_ratio_source="api", menu_ratio=0.99)
    return Readout(ok=True, status="live", plan=plan, estimate=est,
                   source="rest", pit_lane_text="29s measured x2",
                   pit_lane_known=True, split_threshold=0.05,
                   repair_pays=repair_pays(plan, repair, 29.0),
                   snapshot=Snapshot(repair_seconds=repair, repair_choice=(
                       "all" if repair else "clean")), **kw)


def grid_readout() -> Readout:
    """Spa before the green, by the engine itself: nothing driven yet."""
    eng = Engine(Config(source="rest", log_races=False))
    est = Estimate(ok=True, clock_ok=True, time_remaining=3900.0,
                   clock_from="formation", energy=100.0, fuel=83.0,
                   fuel_ratio=0.83, my_pace=142.2, my_pace_estimated=True,
                   my_sigma=1.5, leader_sigma=1.5, my_class="GT3",
                   leader_class="Hyper")
    eng.estimator.estimate = lambda leader_stops_override=None: est
    eng._last_snapshot = Snapshot(
        track_name="Circuit de Spa-Francorchamps", session_type="RACE1",
        session_end_time=3900.0, track_length=7004.0, pit_menu_tyres=0,
        repair_seconds=0.0, repair_choice="clean")
    return eng._readout()


ZANDVOORT, DTM = "Circuit Zandvoort - Modern - Grand Prix", "DTM 2026"


def raceroom_readout(laps: float, menu: Optional[int] = 0, **kw) -> Readout:
    """A RaceRoom race `laps` in, driven through the engine: litres to add."""
    from tests.test_raceroom_race import drive
    eng = drive(laps, menu=menu, **kw)
    eng._last_snapshot.track_name = ZANDVOORT
    eng.learned.add_lane_loss(ZANDVOORT, 17.6)
    return eng.readout()


def start_view():
    """RaceRoom's setup screen, before a race of 30 minutes."""
    eng = Engine(Config(source="r3e", log_races=False))
    for burn in (2.26, 2.27, 2.28):
        eng.learned.note_normal_burn(f"{ZANDVOORT}|{DTM}|L", burn, new=True)
    eng.learned.note_race_pace(f"{ZANDVOORT}|{DTM}", 95.5, new=True)
    eng.learned.note_race_pace(f"{ZANDVOORT}|{DTM}|leader", 94.7, new=True)
    eng.source = SimpleNamespace(name="r3e", close=lambda: None, setup=RaceSetup(
        track_name=ZANDVOORT, car_class=DTM, duration=1800.0, capacity=105.0,
        fuel=50.0, pit_window=(480.0, 1380.0)))
    return eng.start_fuel()


def shoot(name: str, r) -> str:
    # As it is seen: fullscreen on the 1024x600 dash screen, type grown.
    cfg = Config(source="rest", log_races=False)
    cfg.window_w, cfg.window_h = 1024, 600
    # The game's pit menu as read: no tyres, and no damage unless given.
    start = isinstance(r, StartFuel)
    if not start:
        if r.pit_stop and r.plan is not None:
            r.plan = r.plan.made_now()      # as the engine does on pit entry
            r.estimate.in_pits = True
        r.tyres_from = "menu"
        if r.snapshot is None:
            r.snapshot = Snapshot(repair_seconds=0.0, repair_choice="clean")
    app = ui.Overlay(cfg, stop_in=1, autostart=False, fullscreen=True)
    try:
        app.geometry(f"{cfg.window_w}x{cfg.window_h}" + corner(120))
        app.update()
        app._render_setup(r) if start else app._render(r)
        deadline = time.monotonic() + 3
        while app.winfo_width() <= 1 and time.monotonic() < deadline:
            app.update()
            time.sleep(0.02)
        for _ in range(14):
            app.update_idletasks()
            app.update()
            time.sleep(0.04)
        w, h = app.winfo_width(), app.winfo_height()
        path = os.path.join(DOCS, name)
        write_png(path, w, h, grab(app.winfo_id(), w, h))
        print(f"  {name:28s} {w}x{h}  "
              f"headline {app.lbl_add.cget('text')!r} "
              f"tag {app.lbl_tag.cget('text')!r}")
        return path
    finally:
        app.engine.close()
        app.destroy()


def main() -> int:
    if sys.platform != "win32":
        print("shots.py grabs windows through GDI; Windows only.", file=sys.stderr)
        return 2
    ui.make_process_dpi_aware()
    open_there()
    os.makedirs(DOCS, exist_ok=True)
    print("writing screenshots to docs/")
    # Lap fractions chosen by sweep, because the odds are what decide which
    # state the display is in - see `Testing conventions` in CLAUDE.md.
    # 0.65 leaves a 2% chance: low enough that both loads are offered.
    shoot("manual-split.png", readout(0.65, 25.0))
    # 0.75 is about a coin flip, well above the 5% threshold: SAFE only.
    shoot("manual-safe.png", readout(0.75, 25.0))
    # Enough in the tank to reach the line: no stop left to plan.
    shoot("manual-finish.png", readout(0.35, 60.0, remaining=500.0))
    # The flag taken, on the podium of the class.
    shoot("manual-flag.png", Readout(
        ok=False, status=FINISHED, estimate=Estimate(
            my_place=14, my_class_place=2, classes=3, my_class="LMGT3"),
        snapshot=Snapshot(session_type="RACE1"), result=dict(
            unit="%VE", left=1.4, from_lap=0, burn=3.21, normal=3.32,
            stops=[dict(lost=56.0, expected=58.0)], count=dict(right_from=6),
            note="plan changed and changed back on lap 9")))
    # A class with no virtual energy: the whole plan is in litres.
    shoot("manual-litres.png", litres_readout())
    # The strategy panel's three states, in a two-hour GT3 race.
    # Two stops at race pace, one if each stint runs 1.5 laps longer.
    saving = strategy_readout(96.0, 7100.0, 0.3, 4, 3.02)
    g = saving.plan.strategy
    g.save_step = save_step(save_base(96.0, 0.3, 3.1), g.stop_laps[0], 96.0, 0.3,
                            g.target_per_lap[0])
    shoot("manual-save.png", saving)
    # Two stops, neither avoidable: the last one projected with its fill.
    shoot("manual-projected.png", strategy_readout(36.7, 6400.0, 0.5, 20, 3.21,
                                                   repair=30.0))
    # The last stop, with the hose in: held from pit entry.
    shoot("manual-pits.png", strategy_readout(44.3, 2860.0, 0.6, 50,
                                              pit_stop=True, pit_level=63.0,
                                              box_state="left", box_seconds=9.0))
    # The README's picture: the last stop, both loads offered.
    shoot("overlay.png", strategy_readout(44.3, 2860.0, 0.57, 50, 3.04))
    shoot("manual-grid.png", grid_readout())
    # RaceRoom: the only stop, the obligatory one, and the setup screen.
    shoot("raceroom.png", raceroom_readout(33.4, fuel=105.0, length=6250.0))
    shoot("manual-window.png", raceroom_readout(
        5.6, fuel=40.0, length=1765.0, window=(480.0, 1380.0), menu=None))
    shoot("manual-start.png", start_view())
    # Before it has learnt enough to say anything.
    shoot("manual-waiting.png",
          Readout(ok=False, status="waiting for energy per lap, your lap time",
                  source="rest: 127.0.0.1:6397",
                  pit_lane_text="29s Spa-Francorchamps", pit_lane_known=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
