"""Whole races, lights to flag: what the dash's advice costs, scenario by scenario.

The unit tests ask one question of one moment. This drives the real `Engine`
through a race with a driver who does what the screen says - in on the lap it
names, SAFE set as the fill, the burn it asks for - and adds up what that
cost: pit lane, tyres, fuel flow and the lap time lost saving. It is set
against the same laps driven flat out with the fewest stops ("flat"), so a
minus is time won.

    python tools/scenarios.py                    every scenario, one race each
    python tools/scenarios.py -s 2 W0 N05        two races each, of these
    python tools/scenarios.py --save before.json     keep the outcome...
    python tools/scenarios.py --against before.json  ...and set another against it

Run it before and after every change to the strategy. It opens no window and
writes nothing but the file you name.

Rain is 13% on the lap time and 5.5% off the burn, as measured at Spa in LMU's
result files (24 Dec 2026; 14 races from Le Mans to Barcelona gave 4-14% and
1-7%). Saving costs `COST` of the lap per 1%, as measured
between stints of one driver (`strategy.SAVE_COST_SHARE`).
Not measured: the line soaks in five minutes and dries in fifteen, a yellow is
1.8 times the lap. No tyre wear, fuel weight or traffic after a stop.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import traceback
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from usd.app import Engine, resolve_pit_lane                    # noqa: E402
from usd.burns import BURNS                                     # noqa: E402
from usd.config import Config                                   # noqa: E402
from usd.model import CarSnapshot, Snapshot                     # noqa: E402
from usd.render import burn_target                              # noqa: E402
from usd.sources.base import TelemetrySource                    # noqa: E402
from usd.energy import tank_seconds                             # noqa: E402
from usd.tracks import class_lane, cold_tyres, lmu_stop_loss    # noqa: E402

RATE, TYRES = 2.5, 13.0
COST = 0.001            # of the lap, per 1% saved
LANE_OFF = 2.0          # the lane takes this much longer than the dash thinks
M, H = 60, 3600
# Seconds the opening lap costs, up to this place: 392 real LMU races.
START = ((1, 5.6), (5, 7.1), (15, 9.9), (99, 14.8))
# How often a car short of the flag saves its way there instead of stopping, by
# the share of its burn that takes, in %: the front five of 700 result files.
SAVERS = ((2, .90), (6, .78), (8, .62), (10, .48), (15, .24))
ALWAYS = 9e9
IN_AT, OUT_AT = 0.97, 0.03      # where on the lap the pit lane begins and ends


# The most a driver told to use fuel up burns over the usual.
HARDEST = 1.10

class Car:
    def __init__(self, slot, cls, lap, burn, sigma, me=False, start=100.0):
        self.slot, self.cls, self.base, self.burn = slot, cls, lap, burn
        self.sigma, self.me, self.energy = sigma, me, start
        self.at, self.laps, self.last, self.best = 0.0, 0, -1.0, -1.0
        self.began, self.stops, self.phase, self.timer = 0.0, 0, "", 0.0
        self.coming_in = self.finished = self.out = False
        self.fill, self.tyres, self.repair, self.target = 0.0, False, 0.0, None
        self.aim = False        # the target is to be used up, not kept under
        self.delay, self.noise = 0.0, 0.0
        self.thrift, self.nerve = 1.0, 1.0      # share of the burn; to save or not
        # What it cost: standing and lane, fuel put in, lap time lost saving.
        self.lost = self.added = self.saving = 0.0
        self.normal, self.lap_normal = [], 0.0      # a lap's burn, not saving
        self.dry = None
        self.stopped_for = None

    def new_lap(self, rng):
        self.noise = max(-1.5 * self.sigma, rng.gauss(0, self.sigma))


class World(TelemetrySource):
    """The race itself, and the telemetry of it."""

    name = "world"

    def __init__(self, race: dict, seed: int = 0) -> None:
        self.race, self.t, self.length = race, 0.0, race["dur"]
        sigma = race.get("sigma", 0.8)
        self.cars = []
        for cls, lap, burn, count, gap in race["field"]:
            for j in range(count):
                self.cars.append(Car(len(self.cars) + 1, cls, lap * (1 + gap * j),
                                     burn * (1 + 0.01 * (j % 3)), sigma))
        mine = race["me"]
        self.me = Car(99, mine["cls"], mine["lap"], mine["burn"], sigma, True,
                      mine.get("start", 100.0))
        self.cars.insert(race.get("grid", len(self.cars)), self.me)
        self.rng = {c.slot: random.Random(seed * 977 + c.slot) for c in self.cars}
        for n, c in enumerate(self.cars):
            c.nerve = random.Random(seed * 31 + c.slot).random()
            c.new_lap(self.rng[c.slot])
            c.delay = n * 0.6 + (1 if n else 0)
            lost = next((s for to, s in START if n < to), START[-1][1])
            c.noise += max(0.0, lost - c.delay)     # the gap is part of it
        # What a stop really costs, whatever the dash makes of it.
        stop = None if race.get("raceroom") else lmu_stop_loss(race["track"])
        self.crew = 0.5 if not race.get("raceroom") else 3.0
        self.lane = (stop - self.crew if stop is not None else
                     resolve_pit_lane(Config(), race["track"], mine["lap"],
                                      0.0).seconds) + LANE_OFF
        lmu_race = not race.get("raceroom")
        for c in self.cars:
            c.lane = self.lane + (class_lane(c.cls) if lmu_race else 0.0)
            c.cold = cold_tyres(c.cls) if lmu_race else 0.0
            c.rate = 1 / tank_seconds(c.cls) if lmu_race and tank_seconds(c.cls) else RATE
        rows = [r for r in BURNS.get((race["track"], "GT3"), ()) if r[0] == 1]
        self.ratio = rows[0][1] / rows[0][2] if rows else 0.85
        self.flag = self.pitted = False

    # -- the weather and the yellows ------------------------------------
    def factors(self, car: Car, t: float) -> tuple[float, float]:
        pace = burn = 1.0
        for a, b, p, u in (*self.race.get("phases", ()),
                           *(self.race.get("mine", ()) if car.me else ())):
            if a <= t < b:
                pace, burn = pace * p, burn * u
        return pace, burn

    def sky(self, t: float) -> tuple[float, float]:
        """(wetness of the line, rain): a slow lap by 3-50% is the weather."""
        phases = [p for p in self.race.get("phases", ()) if 1.02 < p[2] < 1.5]
        for a, b, pace, _ in phases:
            if not a <= t < b:
                continue
            full = min(1.0, (pace - 1) * 4)
            after = max([1.0] + [p[2] for p in phases if p[0] == b])
            low = max(0.12, (after - 1) * 4)
            wet = full
            if a > 0 and not any(p[1] == a for p in phases):
                wet *= min(1.0, 0.3 + (t - a) / 300 * 0.7)
            drying = b - t < 900
            if drying:
                wet = min(wet, low + (full - low) * (b - t) / 900)
            return max(0.0, min(1.0, wet)), 0.0 if drying else 0.4
        return 0.0, 0.0

    # -- the race ---------------------------------------------------------
    def order(self) -> list[Car]:
        return sorted((c for c in self.cars if not c.out),
                      key=lambda c: (-c.laps - c.at, c.delay))

    def step(self, dt: float) -> None:
        self.t += dt
        for c in self.cars:
            if c.finished or c.out or self.t < c.delay:
                continue
            if self.t > self.race.get("retire", {}).get(c.slot, ALWAYS):
                c.out = True
                continue
            pace, use = self.factors(c, self.t)
            normal = burn = c.burn * use
            saved = (1 - c.thrift) * 100
            burn *= c.thrift
            if c.target and c.aim and c.target > normal:
                burn = min(c.target * self.miss, normal * HARDEST)
            if c.target and c.target < normal:
                burn = max(c.target * self.miss, normal * 0.88)
                saved = (1 - burn / normal) * 100
            self._move(c, dt, (c.base + c.noise) * pace + saved * COST * c.base,
                       burn, normal, saved)

    def _move(self, c, dt, lap, burn, normal, saved) -> None:
        way_in = (1 - IN_AT) * lap + c.lane / 2
        way_out = (OUT_AT - 0.005) * lap + c.lane / 2 + (c.cold if c.tyres else 0)
        if not c.phase:
            part = dt / lap
            if c.coming_in and c.at < IN_AT <= c.at + part:
                c.phase, c.at, c.timer = "in", IN_AT, way_in
                self._pits(c)
                return
            c.at += part
            c.energy -= burn * part
            c.lap_normal += normal * part
            c.saving += saved * COST * c.base * part
            if c.energy <= 0 and c.dry is None:
                c.dry = [round(self.t), round(c.laps + c.at, 2)]
                if not c.me:
                    c.energy = 30.0
            if c.at >= 1:
                self._line(c, self.t - (c.at - 1) * lap)
        elif c.phase == "in":
            c.timer -= dt
            c.at = min(0.9999, 1 - (1 - IN_AT) * max(0.0, c.timer) / way_in)
            c.energy -= burn * (1 - IN_AT) * dt / way_in
            c.lap_normal += normal * (1 - IN_AT) * dt / way_in
            if c.timer <= 0:
                c.phase, c.at = "box", 1.0
                c.before = self.crew / 2
                c.after = self.crew / 2 + (TYRES if c.tyres else 0) + c.repair
                self._line(c, self.t)
                c.at = 0.005
        elif c.phase == "box":
            if c.before > 0:
                c.before -= dt
            elif c.energy < c.fill - 1e-6:
                put = min(c.rate * dt, c.fill - c.energy)
                c.energy, c.added = c.energy + put, c.added + put
            elif c.after > 0:
                c.after -= dt
            else:
                c.phase, c.timer = "out", way_out
                c.stops, c.repair = c.stops + 1, 0.0
                c.lost += c.lane + self.crew + (TYRES + c.cold if c.tyres else 0)
        else:
            c.timer -= dt
            c.at = OUT_AT - (OUT_AT - 0.005) * max(0.0, c.timer) / way_out
            if c.timer <= 0:
                c.phase, c.coming_in = "", False

    def _line(self, c: Car, at: float) -> None:
        c.laps, c.at = c.laps + 1, max(0.0, c.at - 1)
        c.last, c.began = at - c.began, at
        c.best = c.last if c.best < 0 else min(c.best, c.last)
        c.new_lap(self.rng[c.slot])
        if c.me:
            c.normal.append(c.lap_normal)
            c.lap_normal = 0.0
        if at >= self.length:
            self.flag = self.flag or c is self.order()[0]
            c.finished = self.flag
        if not c.me and not c.phase:
            pace, use = self.factors(c, at)
            left = max(0.0, (self.length - at) / c.base / pace) + 1
            laps = max(1, math.ceil((self.length - at) / c.base / pace))
            short = 100 * (1 - c.energy * 0.995 / (laps * c.burn * use))
            c.thrift = 1 - short / 100 if short > 0 and c.nerve < next(
                (p for to, p in SAVERS if short <= to), 0.0) else 1.0
            c.coming_in = (c.energy < min(1.15, left) * c.burn * use
                           and not (c.thrift < 1 and laps * c.burn * use * c.thrift
                                    <= c.energy))
            for t in self.race.get("all_stop", ()):
                if t <= at < t + c.base * 1.6 and c.stopped_for != t:
                    c.stopped_for, c.coming_in = t, True

    def _pits(self, c: Car) -> None:
        if c.me:
            c.tyres, c.fill, self.pitted = self.race.get("tyres", True), c.energy, True
            return
        c.tyres = (self.rng[c.slot].random() < 0.5 or "all_stop" in self.race)
        left = (self.length - self.t) / (c.base * self.factors(c, self.t)[0]) + 3
        c.fill = max(c.energy, min(100.0, left * c.burn))

    # -- the telemetry ----------------------------------------------------
    def read(self) -> Snapshot:
        me, race = self.me, self.race
        litres = race["me"].get("tank")
        per = litres / 100 if litres else self.ratio
        r3e = race.get("raceroom", False)
        cars = [CarSnapshot(
            slot_id=c.slot, driver=f"{c.cls} {c.slot}", vehicle="car",
            car_class=c.cls, place_overall=n, is_player=c.me,
            laps_completed=c.laps, lap_distance=c.at * 5000,
            time_into_lap=-1.0 if r3e else c.at * me.base,
            last_lap_time=c.last, best_lap_time=c.best, in_pits=bool(c.phase),
            pit_state=3 if c.phase else 0,
            energy_pct=None if r3e and not c.me else max(0.01, c.energy),
            stops_completed=c.stops, finished=c.finished,
            estimated_lap_time=-1.0 if r3e else me.base)
            for n, c in enumerate(self.order(), 1)]
        snap = Snapshot(
            session_elapsed=self.t, session_end_time=self.length,
            session_time_remaining=max(0.0, self.length - self.t),
            track_name=race["track"], track_length=5000, session_type="RACE1",
            fuel=me.energy * per, fuel_is_reported=True, fuel_capacity=100 * per,
            fuel_capacity_from="car", virtual_energy=None if litres else me.energy,
            has_energy=not litres, fuel_ratio=None if litres else per,
            expected_energy=0.0 if litres or r3e else me.burn,
            expected_fuel=me.burn * per,
            pit_menu_tyres=4 if race.get("tyres", True) else 0,
            repair_seconds=me.repair, repair_choice="all" if me.repair else "clean",
            cars=cars, source="r3e" if r3e else "world")
        if r3e:
            snap.others_fuel_unseen = snap.menu_adds = True
            if "window" in race:
                opens, closes = race["window"]
                snap.must_stop, snap.stop_tyres = True, 2
                snap.pit_window = (opens - self.t, closes - self.t)
                snap.stop_served = me.stops > 0
        else:
            snap.wetness, snap.raining = self.sky(self.t)
        return snap

    def describe(self) -> str:
        return "world"


def drive(race: dict, seed: int = 0, every: float = 0.0, miss: float = 0.997,
          **cfg) -> dict:
    """One race, driven by the screen. `every`: seconds between looks at it,
    besides the one before each pit entry. `miss`: what the driver burns of a
    target; over 1 is too much, every lap."""
    world = World(race, seed)
    world.miss = miss
    engine = Engine(Config(source="sim", log_races=False, **cfg), world)
    engine.estimator.clock._clock = lambda: world.t
    me, per = world.me, race["me"].get("tank", 100) / 100
    every = every or (30 if world.length < 3 * H else 100)
    look, asked, forced = 0.0, set(), list(race.get("my_stops", ()))
    damage, stops, forced_on = list(race.get("damage", ())), [], set()
    while not me.finished and me.dry is None and world.t < world.length + 1500:
        world.step(1.0)
        engine.poll()
        if damage and world.t > damage[0][0]:
            me.repair = damage.pop(0)[1]
        entry = (0.88 < me.at < IN_AT and not me.phase
                 and (me.laps not in asked or me.at > 0.95))
        if not (world.t >= look or entry or world.pitted):
            continue
        look = world.t + every
        r = engine.readout()
        if entry:
            asked.add(me.laps)
        plan = r.plan if r.ok else None
        if world.pitted:
            world.pitted = False
            fill = math.ceil(plan.fill_to - 1e-6) / per if plan else 100.0
            me.fill = max(me.energy, min(100.0, fill))
            if forced and world.t > forced[0]:
                forced.pop(0)
                forced_on.add(me.laps)
            stops.append([me.laps + 1, round(me.energy, 1), round(me.fill, 1)])
        elif not me.phase and plan is not None and plan.strategy is not None:
            g = plan.strategy
            me.target = (g.target_per_lap[0] / per
                         if burn_target(plan, r.estimate) else None)
            me.aim = g.target_per_lap[1] == "aim"
            if me.at > 0.88:
                me.coming_in = (bool(g.stop_laps and g.stop_laps[0] <= 1)
                                or bool(forced and world.t > forced[0]))
    tyres = TYRES + me.cold if race.get("tyres", True) else 0.0
    # Flat out over the same laps: the fewest stops the tank allows, with the
    # ones nobody chose (a repair, wet tyres) where they fell.
    level = start = race["me"].get("start", 100.0)
    fewest = 0
    for lap, burn in enumerate(me.normal):
        if lap in forced_on or level < burn:
            fewest, level = fewest + 1, 100.0
        level -= burn
    if race.get("window"):
        fewest = max(1, fewest)
    flat = (fewest * (me.lane + world.crew + tyres)
            + max(0.0, sum(me.normal) - start) / me.rate)
    cost = me.lost + me.added / me.rate + me.saving
    return dict(name=race["name"], seed=seed, laps=me.laps, stops=me.stops,
                flat_stops=fewest, vs_flat=round(cost - flat, 1),
                saving=round(me.saving, 1), spare_laps=round(me.energy / me.burn, 1),
                dry=me.dry, fills=stops)


# (track, GT3 lap and burn, Hypercar lap and burn, LMP2 lap)
MONZA = ("Autodromo Nazionale Monza", 108, 3.96, 95, 3.4, 99)
SPA = ("Circuit de Spa-Francorchamps", 138, 4.75, 122, 4.2, 126)
GLEN = ("Watkins Glen International", 109, 3.05, 96, 3.0, 99)
FUJI = ("Fuji Speedway", 100, 3.05, 90, 3.0, 93)
SEBRING = ("Sebring International Raceway", 119, 4.45, 107, 4.0, 110)
LE_MANS = ("Circuit de la Sarthe", 236, 9.0, 208, 8.0, 216)
BAHRAIN = ("Bahrain International Circuit", 120, 4.3, 107, 3.9, 111)
NOWHERE = ("Nowhere Ring", 105, 3.7, 93, 3.4, 97)


def lmu(name, track, dur, field="wec", cls="GT3", **more) -> dict:
    where, lap, burn, top, top_burn, p2 = track
    cars = {"wec": [("Hyper", top, top_burn, 5, .002), ("LMP2", p2, 5.2, 3, .003)],
            "elms": [("LMP2_ELMS", p2, 4.7, 5, .003)], "gt3": []}[field]
    me = {"GT3": dict(lap=lap, burn=burn), "Hyper": dict(lap=top * 1.002, burn=top_burn),
          "LMP2_ELMS": dict(lap=p2 * 1.004, burn=4.7, tank=75)}[cls]
    return dict(name=name, track=where, dur=dur, me=dict(cls=cls, **me),
                field=cars + [("GT3", lap * .995, burn, 7, .002)], **more)


def raceroom(name, dur, start=100.0, field="one", **more) -> dict:
    fast = ("DTM 2026", 95.0, 2.5, 12 if field == "one" else 10, .002)
    slow = ("GT4", 106.0, 2.2, 6, .003)
    me = (dict(cls="DTM 2026", lap=96.0, burn=2.55) if field == "one" else
          dict(cls="GT4", lap=106.5, burn=2.2))
    return dict(name=name, track="Circuit Zandvoort - Modern - Grand Prix", dur=dur,
                me=dict(me, tank=90, start=start), raceroom=True,
                field=[fast] if field == "one" else [fast, slow], **more)


def wet(a, b, pace=1.13, burn=0.945) -> tuple:
    return a, b, pace, burn


def tyres_at(*times) -> dict:
    """Everybody in for the other tyres, you too."""
    return dict(all_stop=times, my_stops=times)


def yellow(a, minutes) -> tuple:
    return a, a + minutes * M, 1.8, 0.45


RACES = [
    # The races as they mostly are.
    lmu("N01 20 min GT3 Monza", MONZA, 20 * M, "gt3", tyres=False),
    lmu("N02 30 min multiclass Fuji", FUJI, 30 * M, tyres=False),
    lmu("N03 45 min GT3 Monza, about a tank", MONZA, 45 * M, "gt3", tyres=False),
    lmu("N04 60 min GT3 Spa", SPA, H, "gt3"),
    lmu("N05 60 min multiclass Watkins Glen", GLEN, H),
    lmu("N06 60 min multiclass Spa, no tyres", SPA, H, tyres=False),
    lmu("N07 90 min ELMS Monza", MONZA, 90 * M, "elms"),
    lmu("N08 90 min ELMS Spa, you in LMP2", SPA, 90 * M, "elms", "LMP2_ELMS", grid=2),
    lmu("N09 2h24 multiclass Fuji", FUJI, 144 * M),
    lmu("N10 2h40 GT3 Watkins Glen", GLEN, 160 * M, "gt3"),
    lmu("N11 4 h ELMS Spa", SPA, 4 * H, "elms"),
    lmu("N12 4 h ELMS Monza, you in LMP2", MONZA, 4 * H, "elms", "LMP2_ELMS", grid=2),
    lmu("N13 6 h WEC Spa", SPA, 6 * H),
    lmu("N14 6 h WEC Fuji", FUJI, 6 * H),
    lmu("N15 6 h WEC Spa, you in Hypercar", SPA, 6 * H, cls="Hyper", grid=1),
    lmu("N16 8 h WEC Bahrain", BAHRAIN, 8 * H),
    lmu("N17 12 h Sebring", SEBRING, 12 * H),
    lmu("N18 24 h Le Mans", LE_MANS, 24 * H),
    # About one tank, give or take a lap: a stop or a little saving.
    lmu("C44 44 min GT3 Monza", MONZA, 44 * M, "gt3", tyres=False),
    lmu("C46 46 min GT3 Monza", MONZA, 46 * M, "gt3", tyres=False),
    lmu("C47 47 min GT3 Monza", MONZA, 47 * M, "gt3", tyres=False),
    lmu("C48 48 min multiclass Spa", SPA, 48 * M, tyres=False),
    lmu("C54 54 min GT3 Fuji", FUJI, 54 * M, "gt3", tyres=False),
    lmu("C62 62 min multiclass Watkins Glen", GLEN, 62 * M, tyres=False),
    # The weather.
    lmu("W01 60 min Spa, rain at 20", SPA, H, phases=[wet(20 * M, ALWAYS)],
        **tyres_at(20 * M)),
    lmu("W02 60 min Spa, rain at 40", SPA, H, phases=[wet(40 * M, ALWAYS)],
        **tyres_at(40 * M)),
    lmu("W03 60 min Spa, wet, dry from 20", SPA, H, phases=[wet(0, 20 * M)],
        **tyres_at(20 * M)),
    lmu("W04 60 min Spa, wet, dry from 40", SPA, H, phases=[wet(0, 40 * M)],
        **tyres_at(40 * M)),
    lmu("W05 90 min Monza, drizzle 30-60", MONZA, 90 * M,
        phases=[wet(30 * M, H, 1.05, .96)]),
    lmu("W06 2h24 Fuji, wet all race", FUJI, 144 * M, phases=[wet(0, ALWAYS)]),
    lmu("W07 2h24 Fuji, dries slowly", FUJI, 144 * M, phases=[
        wet(0, 50 * M, 1.14, .94), wet(50 * M, H, 1.10, .95),
        wet(H, 70 * M, 1.06, .97), wet(70 * M, 80 * M, 1.03, .99)], **tyres_at(H)),
    lmu("W08 4 h Spa, shower 1h30-2h15", SPA, 4 * H, phases=[wet(90 * M, 135 * M)],
        **tyres_at(90 * M, 135 * M)),
    lmu("W09 6 h Spa, rain for the last 40", SPA, 6 * H,
        phases=[wet(320 * M, ALWAYS)], **tyres_at(320 * M)),
    lmu("W10 6 h Spa, wet from 4h, dry for the last 40", SPA, 6 * H,
        phases=[wet(4 * H, 320 * M)], **tyres_at(4 * H, 320 * M)),
    lmu("W11 6 h Fuji, damp 4h40-5h35", FUJI, 6 * H,
        phases=[wet(280 * M, 335 * M, 1.10, .95)]),
    lmu("W12 24 h Le Mans, two showers", LE_MANS, 24 * H, phases=[
        (7 * H, 15 * H, 1.01, 1.0), wet(9 * H, 10.5 * H), wet(20 * H, 21 * H)],
        **tyres_at(9 * H, 10.5 * H, 20 * H, 21 * H)),
    # What else happens in a race.
    lmu("E01 60 min Watkins Glen, yellow at 25", GLEN, H, phases=[yellow(25 * M, 5)]),
    lmu("E02 6 h Spa, late yellow", SPA, 6 * H, phases=[yellow(315 * M, 10)]),
    lmu("E03 6 h Fuji, four yellows", FUJI, 6 * H,
        phases=[yellow(t * M, 7) for t in (40, 130, 250, 335)]),
    lmu("E04 60 min Spa, contact on lap 3", SPA, H, damage=[(6 * M, 45)],
        my_stops=(7 * M,)),
    lmu("E05 6 h Fuji, a repair at 3h", FUJI, 6 * H, damage=[(3 * H, 120)],
        my_stops=(3 * H + 60,)),
    lmu("E06 2h24 Watkins Glen, the leaders retire", GLEN, 144 * M,
        retire={1: 100 * M, 2: 130 * M}),
    lmu("E07 6 h Spa, pushing the last hour", SPA, 6 * H,
        mine=[(5 * H, ALWAYS, .99, 1.04)]),
    lmu("E08 4 h Fuji, traffic", FUJI, 4 * H, sigma=2.5),
    lmu("E09 60 min, a track nobody knows", NOWHERE, H),
    lmu("E10 4 h Sebring, a stop nobody planned", SEBRING, 4 * H, my_stops=(H,)),
    # RaceRoom: litres to add, nobody else's fuel, an obligatory stop.
    raceroom("R01 20 min, obligatory stop", 20 * M, start=38.0,
             window=(5 * M, 15 * M)),
    raceroom("R02 40 min, no stop", 40 * M, tyres=False),
    raceroom("R03 60 min, about a tank", H, tyres=False),
    raceroom("R04 90 min, one stop", 90 * M),
    raceroom("R05 60 min, obligatory stop 20-40", H, window=(20 * M, 40 * M)),
    raceroom("R06 2 h multiclass, you slower", 2 * H, field="two"),
    raceroom("R07 45 min multiclass, you slower", 45 * M, field="two", tyres=False),
]


def _one(job: tuple) -> dict:
    n, seed = job
    try:
        return drive(RACES[n], seed)
    except Exception:
        return dict(name=RACES[n]["name"], seed=seed, error=traceback.format_exc())


def line(r: dict, before: dict | None) -> str:
    if "error" in r:
        return f"{r['name'][:46]:46} FAILED\n{r['error']}"
    out = (f"{r['name'][:46]:46} {r['laps']:4} laps {r['stops']:3} stops "
           f"(flat {r['flat_stops']:2}) {r['vs_flat']:+7.1f} s, saving {r['saving']:5.1f}"
           f", {r['spare_laps']:4.1f} laps over{'  RAN DRY' if r['dry'] else ''}")
    if before and "error" not in before:
        out += (f"  | was {before['stops']:3} stops {before['vs_flat']:+7.1f} s"
                f"{' RAN DRY' if before['dry'] else ''}"
                f"  {r['vs_flat'] - before['vs_flat']:+7.1f}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("only", nargs="*", help="parts of names, e.g. W0 N05")
    ap.add_argument("-s", "--seeds", type=int, default=1, help="races per scenario")
    ap.add_argument("--save", help="write the outcome to this file")
    ap.add_argument("--against", help="compare with a file written by --save")
    args = ap.parse_args()
    jobs = [(n, s) for n, r in enumerate(RACES) for s in range(args.seeds)
            if not args.only or any(p in r["name"] for p in args.only)]
    jobs.sort(key=lambda j: -RACES[j[0]]["dur"])
    with Pool(max(1, min(len(jobs), (os.cpu_count() or 2) - 2))) as pool:
        done = pool.map(_one, jobs, chunksize=1)
    order = [r["name"] for r in RACES]
    done.sort(key=lambda r: (order.index(r["name"]), r["seed"]))
    before = {}
    if args.against:
        with open(args.against, encoding="utf-8") as fh:
            before = {(r["name"], r["seed"]): r for r in json.load(fh)}
    for r in done:
        print(line(r, before.get((r["name"], r["seed"]))))
    if args.save:
        with open(args.save, "w", encoding="utf-8") as fh:
            json.dump(done, fh, indent=1)
    return 1 if any("error" in r or r["dry"] for r in done) else 0


if __name__ == "__main__":
    sys.exit(main())
