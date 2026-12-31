"""User settings, stored as JSON next to the app (or in %APPDATA%)."""
from __future__ import annotations

import codecs
import difflib
import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from typing import ClassVar, Optional


# Sources the app can be pointed at.
VALID_SOURCES = {"auto", "rest", "sharedmem", "r3e", "sim"}

# ...and those that may only come from the command line. Practice mode must
# never be reachable from a file: a config that silently replays a simulation
# looks exactly like a working app reading the wrong race.
RUNTIME_ONLY_SOURCES = {"sim"}


# Tank sizes the app can work out from the class, for the sources that serve
# none. Keys are matched longest-first, so the more specific entry wins.
#
#   LMP2        63 L   CONFIRMED - the car itself reported it at Monza
#   LMP2_ELMS   75 L   unconfirmed; believed, not measured
#   LMP3       100 L   unconfirmed; believed, not measured
#
# "The LMP2 tank" is not one number: the two types differ by 12 litres, which
# is a fifth of a tank, and the app was briefly shipped believing both were
# 75 because that is the regulation figure. Only the game's own mFuelCapacity
# settled it. So: never put a class here on a spec sheet or a recollection.
# Take it from telemetry (the race log records `tank`/`tank_from`) or from
# someone reading it off the garage screen of that exact car.
#
# Each entry must also hold for EVERY car in the class - anything varying by
# manufacturer belongs in the user's `tank_capacities`, where a wrong figure
# is at least their own. A class the game reports a tank for never reaches
# this table at all.
TANK_CAPACITY_BY_CLASS = {"LMP2": 75.0, "LMP2_ELMS": 75.0, "LMP3": 100.0}


def _match(car_class: str, table: dict) -> tuple[int, float, str]:
    """Longest key that appears in the class name: (length, litres, name)."""
    key = "".join(ch for ch in (car_class or "").lower() if ch.isalnum())
    best: tuple[int, float, str] = (0, 0.0, "")
    for name, litres in (table or {}).items():
        frag = "".join(ch for ch in str(name).lower() if ch.isalnum())
        try:
            value = float(litres)
        except (TypeError, ValueError):
            continue
        if frag and frag in key and value > 0:
            best = max(best, (len(frag), value, str(name)))
    return best


def capacity_for_class(car_class: str, table: dict,
                       fallback: float = 0.0) -> tuple[float, str]:
    """(litres, where it came from) for one car's class.

    Keys are matched as fragments of the class name the game reports, so
    "LMP2" finds "LMP2_ELMS". Longest match wins, so a "LMP2 Pro" entry beats
    a plain "LMP2" one.

    The user's own table is asked first - it is the only place a car we have
    never heard of can be described, and it must be able to correct us. Then
    the classes whose tank the regulations fix, so an LMP2 needs no config at
    all. The single `tank_capacity` is last, because it cannot know which car
    it is being asked about; it says "config" so the caller can warn rather
    than plan a race on another car's tank.
    """
    best = _match(car_class, table)
    if best[0]:
        return best[1], best[2]
    spec = _match(car_class, TANK_CAPACITY_BY_CLASS)
    if spec[0]:
        return spec[1], f"{spec[2]} spec"
    return fallback, "config"


def default_config_path() -> str:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return os.path.join(appdata, "usd", "config.json")
    return os.path.join(
        os.path.expanduser("~"), ".config", "usd", "config.json"
    )


# What a figure may be: (least, most), both allowed; None is no limit. Outside
# it the plan stops, or a fill comes out short: a reserve of -5 took five off it.
LIMITS = {
    "tank_capacity": (0, 500), "update_hz": (0.1, 20),
    "reserve_energy": (0, 50), "reserve_litres": (0, 50),
    "pit_lane_litres": (0, 20), "pit_lane_energy": (0, 20),
    "refuel_litres_per_second": (0.1, 50),
    "refuel_seconds_per_percent": (0.01, 10), "refuel_overhead": (0, 120),
    "pit_lane_loss": (0, 300), "other_service_time": (0, 600),
    "tyre_change_time": (0, 120), "tyre_change_time_two": (0, 120),
    "fuel_save_max_laps": (0, 20), "fuel_save_cost": (0, 10),
    "save_target_volume": (0, 1), "pit_exit_fraction": (0, 0.95),
    "confidence": (0.5, 0.99), "split_threshold": (0, 1),
    "mc_runs": (100, 20000), "mc_max_laps": (0, 200),
    "pit_loss_uncertainty": (0, 60), "pit_loss_uncertainty_unknown": (0, 60),
    "leader_stops": (0, 50), "leader_pit_loss": (0, 600),
    "manual_energy_per_lap": (0.01, 100), "manual_my_pace": (10, 3600),
    "manual_leader_pace": (10, 3600), "opacity": (0.1, 1), "scale": (0.2, 5),
    "window_w": (100, 20000), "window_h": (100, 20000),
    "window_fraction": (0.01, 1),
}


def _text_of(raw: bytes) -> str:
    """Notepad and PowerShell put a mark in front, or save as UTF-16."""
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def _what_can_be_read(text: str, names: list[str]) -> dict:
    """The settings of a file with a typing mistake in it, one by one."""
    found: dict = {}
    for name in names:
        at = re.search(rf'"{name}"\s*:\s*', text)
        if at is None:
            continue
        try:
            value, end = json.JSONDecoder().raw_decode(text, at.end())
        except ValueError:
            continue
        # "1,5" is not a 1: the figure has to end where the setting does.
        if re.match(r'\s*($|[}\n/#]|,\s*($|["}\n/#]))', text[end:].replace("\r", "")):
            found[name] = value
    return found


def _write(path: str, data: dict) -> None:
    """All of it or nothing: a file cut off half way is every setting lost."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    os.replace(path + ".tmp", path)


@dataclass
class Config:
    # Set by `load`; not a field, so it is never saved back to the file.
    load_notes: ClassVar[list] = []

    # Where telemetry comes from: auto, sharedmem, rest, sim.
    source: str = "auto"
    rest_base: str = "http://127.0.0.1:6397"
    tank_capacity: float = 0.0        # litres; 0 = take it from telemetry
    # One tank size is one car. Race an LMP2 and an LMP3 on the same config
    # and the single figure above is wrong by a quarter for one of them,
    # quietly, which is the kind of error this app exists to avoid - so
    # capacities can be given per class instead, keyed by any fragment of the
    # class name the game reports ("LMP2" matches "LMP2_ELMS").
    #
    # Usually empty: LMP2 and LMP3 are known already (TANK_CAPACITY_BY_CLASS).
    # This is for a class we do not know, or for correcting one we have wrong.
    # It beats both of those and the single figure - but not a tank the game
    # itself reports, which is the one nobody had to type.
    tank_capacities: dict = field(default_factory=dict)
    update_hz: float = 2.0

    # Everything is planned in virtual energy, because that is what limits the
    # stint. Litres are shown alongside, via the fuel ratio.
    #
    # There is deliberately no fuel_ratio setting. Nobody sets the ratio: it
    # is fuel burnt per % of VE and moves with the driving, so a copy kept
    # here would silently scale every litre figure the app shows. It is
    # measured from the game, continuously.
    reserve_energy: float = 1.0       # % of VE still aboard at the flag
    # The same three settings again, in litres, for the classes that have no
    # virtual energy at all - LMP2 and LMP3, where the tank is the limit and
    # the pit menu asks for litres. Nothing else about the plan changes.
    reserve_litres: float = 1.0       # litres still aboard at the flag
    pit_lane_litres: float = 0.3      # litres burned crawling through the lane
    # Litres a second while the hose is in. A full tank in about forty
    # seconds, the same as the %VE baseline implies, and refined by your own
    # stops exactly the same way.
    # null = 2.0, and for an LMP2 in LMU what was measured (energy.tank_seconds).
    refuel_litres_per_second: Optional[float] = None
    # Community baseline: about 0.4 s to take on 1% of VE, so a full 100% fill
    # is roughly 40 s of flow. Your own stops refine this as they are seen.
    refuel_seconds_per_percent: float = 0.40
    # Crew seconds either side of the fill. null = by game: `crew_seconds`.
    refuel_overhead: Optional[float] = None
    pit_lane_energy: float = 0.3      # %VE used crawling through the lane
    # Seconds in the lane, service excluded. Only the FALLBACK: the app knows
    # the lane time of the tracks in usd/tracks.py and uses that when it
    # recognises the track name. This figure is for tracks it does not know:
    # what the tracks it does know come to (28 to 32, Le Mans 41). It was 45,
    # more than any of them, and a lane planned too long hides a lap: at
    # Watkins Glen (19 Dec 2026) the stop cost 17 s less than planned.
    pit_lane_loss: float = 30.0
    # Lane lengths in metres for tracks the table lacks, or to correct one:
    # {"Circuit of the Americas": 500}. Keyed by any fragment of the name the
    # game reports; the time is worked out the same way as the table's.
    pit_lane_lengths: dict = field(default_factory=dict)
    other_service_time: float = 0.0   # other service, after the fuelling
    # How long the tyre change itself takes, until one of yours has been
    # measured. In LMU the crew refuels first and changes tyres after, so it
    # is added to the fuelling, never run alongside it. 13 s for four tyres
    # is what the owner timed in the game (14 Dec 2026; the published figure was
    # 12 s); 5 s for two is the published one. Only charged while tyres are
    # planned (key T). It replaces `tyre_service_time`, which was a whole
    # tyre stop timed as if the two ran in parallel.
    tyre_change_time: float = 13.0
    # Changing one or two tyres, as the pit menu can ask for: about 5 s,
    # the published figure. Three take as long as four.
    tyre_change_time_two: float = 5.0
    # The most fuel saving ever asked for, as the Save Target on the game's
    # fuel page: +3 is a full tank lasting three laps longer than normal.
    fuel_save_max_laps: float = 3.0
    # Lap time saving fuel costs: seconds a lap per 1% less burn. null = 0.1%
    # of your lap time, as measured (strategy.SAVE_COST_SHARE): 0.11 s at Monza,
    # 0.24 at Le Mans in a GT3. Decides which strategy is called fastest.
    fuel_save_cost: Optional[float] = None
    # How loud the sound is when the Save Target on screen changes, 0 to 1.
    # 0 = none.
    save_target_volume: float = 0.6
    pit_exit_fraction: float = 0.05   # where you rejoin, as a fraction of a lap

    # How much margin you want on the lap count.
    confidence: float = 0.90
    # Up to this chance of an extra lap, the overlay shows BOTH loads - the safe
    # one that covers it and the risky exact one - so the gamble is yours to
    # take. Above it, only the safe load is shown.
    split_threshold: float = 0.05
    mc_runs: int = 1500
    mc_max_laps: int = 25       # only put odds on the lap count inside this

    # One sigma on any stop's lane time, in seconds, fed into the odds. The
    # table figures are worked out from lane lengths, not measured, and a
    # stop ten seconds quicker than planned moves your crossing ten seconds -
    # more than lap-time scatter does. 0 trusts the figure exactly.
    pit_loss_uncertainty: float = 5.0
    # The same at a track with no lane figure at all, until your first stop.
    pit_loss_uncertainty_unknown: float = 8.0

    # Leader assumptions. null = estimate from their observed stint length -
    # and until two of their stops have been seen there is nothing to
    # estimate from, so the odds count one more stop as a coin flip. Set a
    # number here, or with the L key during the race, when you know better.
    leader_stops: Optional[int] = None
    # The leader's whole stop, lane and service. null = worked out: the lane,
    # the energy they still need at the refuelling rate, and tyres as an even
    # chance. A number fixes it; on a known track the lane part is then the
    # table's and only the difference with `pit_lane_loss` is kept from here.
    leader_pit_loss: Optional[float] = None

    # Manual overrides, used when telemetry cannot supply them.
    manual_energy_per_lap: Optional[float] = None    # %VE per lap
    manual_my_pace: Optional[float] = None
    manual_leader_pace: Optional[float] = None

    # Window.
    always_on_top: bool = True
    # Opaque: it has a monitor to itself, so there is nothing behind it worth
    # seeing through, and translucency only costs contrast. Lower it if you
    # ever put the window back on top of the game.
    opacity: float = 1.0
    scale: float = 1.0
    window_x: Optional[int] = None
    window_y: Optional[int] = None
    # Window size. Left unset the overlay takes `window_fraction` of the
    # display it opens on. Pin both to size it by hand - worth doing on a
    # multi-monitor rig, where the display it lives on may not be the one
    # Windows calls primary and reports the size of.
    window_w: Optional[int] = None
    window_h: Optional[int] = None
    # How much of that display to take, as a fraction of its AREA - which is
    # how a window reads on a desk. 0.125 is 905x509 on a 1440p screen; 0.25
    # is twice the area, 1280x720. The type scales with it.
    window_fraction: float = 0.125
    # Which display the overlay opens on: "saved", a window where it was left
    # last time and the first time in the middle of the main display - or
    # "smallest", the smallest one by area, for a dash screen like the owner's.
    # That was the default until others were to use this (the owner, 23 Dec 2026):
    # on two ordinary monitors it covered one of them. With a single display
    # it is always "saved".
    screen: str = "saved"
    # With "smallest": fill that display edge to edge, over its taskbar, with
    # no title bar.
    fullscreen: bool = True

    # Look on GitHub for a newer version when the window opens, and offer it on
    # the waiting screen. false = never go online.
    check_updates: bool = True

    # One JSON line every couple of seconds with what each plan was built
    # from, plus a line on entering and leaving the pits. What a surprise at
    # the flag gets diagnosed from. Default folder: %APPDATA%\usd\logs.
    log_races: bool = True
    log_dir: Optional[str] = None
    # Lane times and tyre-stop times measured from your own stops are kept
    # here between races (default: learned.json beside this file). Written
    # only while log_races is on - the one switch for files in your folder.
    learned_file: Optional[str] = None

    rest_field_overrides: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Config":
        path = path or default_config_path()
        if not os.path.exists(path):
            return cls()
        said: list = []
        try:
            with open(path, "rb") as fh:
                text = _text_of(fh.read())
        except (OSError, ValueError) as exc:
            cfg = cls()
            cfg.load_notes = [f"settings file not readable, none of it is "
                              f"used: {exc} ({path})"]
            return cfg
        names = [f.name for f in fields(cls)]
        try:
            data = json.loads(text)
        except ValueError as exc:
            data = _what_can_be_read(text, names)
            lost = [n for n in names if f'"{n}"' in text and n not in data]
            said = [f"mistake in the settings file, line "
                    f"{getattr(exc, 'lineno', '?')}: "
                    + (f"not used: {', '.join(lost)}" if lost else
                       "the settings that can be read are used")
                    + f" ({path})"]
        if not isinstance(data, dict):
            cfg = cls()
            cfg.load_notes = [f"ignoring {path}: it does not hold settings"]
            return cfg
        usable, wrong = cls._of_the_right_kind(data)
        cfg = cls(**usable)
        cfg.load_notes = said + [
            f'ignoring "{name}" in {path}: it should be {kind}'
            for name, kind in wrong] + cfg._sanitise(path)
        # Only what looks like a setting misspelt: a file may hold those of
        # another version, which is nothing to bother anybody with.
        for name in data:
            if name in names or name == "tyre_service_time":
                continue
            meant = difflib.get_close_matches(str(name), names, 1, 0.8)
            if meant:
                cfg.load_notes.append(f'"{name}" is no setting, do you mean '
                                      f'"{meant[0]}"? ({path})')
        if "tyre_service_time" in data:
            cfg.load_notes.append(
                f'ignoring "tyre_service_time" in {path}: it timed a whole tyre '
                f"stop as if tyres and fuel ran together. They run one after "
                f'the other; "tyre_change_time" ({cfg.tyre_change_time:.0f}s) '
                f"is the tyre change alone.")
        return cfg

    @classmethod
    def _of_the_right_kind(cls, data: dict) -> tuple[dict, list]:
        """(the settings that can be used, [(name, what it should be)]).

        A figure typed as text, or a null where a number goes, loaded without
        a word and stopped the app later, somewhere that did not name the
        file. Such a setting keeps its default and is said out loud.
        """
        defaults = cls()
        usable: dict = {}
        wrong: list = []
        for f in fields(cls):
            if f.name not in data:
                continue
            value, default = data[f.name], getattr(defaults, f.name)
            kind = str(f.type)
            number = (isinstance(value, (int, float))
                      and not isinstance(value, bool)
                      and value == value and abs(value) != float("inf"))
            if value is None:
                ok, want = default is None or "Optional" in kind, "a value"
            elif isinstance(default, bool) or "bool" in kind:
                ok, want = isinstance(value, bool), "true or false"
            elif isinstance(default, (int, float)) or "float" in kind \
                    or "int" in kind:
                ok, want = number, "a number"
                low, high = LIMITS.get(f.name, (None, None))
                if ok and low is not None and not low <= value <= high:
                    ok, want = False, f"a number from {low:g} to {high:g}"
                elif ok and "float" not in kind:
                    ok, want = value == int(value), "a whole number"
                    value = int(value)
            elif isinstance(default, dict) or "dict" in kind:
                ok, want = isinstance(value, dict), "a group in braces"
            elif isinstance(default, (list, tuple)) or "list" in kind:
                ok, want = isinstance(value, (list, tuple)), "a list"
            else:
                ok, want = isinstance(value, str), "text in quotes"
            if ok:
                usable[f.name] = value
            else:
                wrong.append((f.name, want))
        return usable, wrong

    def _sanitise(self, path: str) -> list[str]:
        """Reject anything in the file that must not have been there.

        `load_notes` is a plain attribute rather than a field, so it is never
        written back out by `save`.
        """
        notes: list[str] = []
        if self.source in RUNTIME_ONLY_SOURCES:
            notes.append(
                f'ignoring "source": "{self.source}" found in {path} - practice '
                f"mode only runs from the command line (practice.bat). Reading "
                f"the game instead."
            )
            self.source = "auto"
        elif self.source not in VALID_SOURCES:
            notes.append(
                f'ignoring unknown "source": "{self.source}" in {path}; '
                f"using auto"
            )
            self.source = "auto"
        return notes

    def save(self, path: Optional[str] = None) -> str:
        path = path or default_config_path()
        _write(path, asdict(self))
        return path

    # Settings the overlay window itself owns and may write back. Everything
    # else in the file belongs to the user and must be left alone.
    UI_OWNED = ("window_x", "window_y", "confidence")

    def persist_ui_state(self, path: Optional[str] = None) -> str:
        """Save window position and the like, without touching anything else.

        Re-reads the file as it is and changes only the `UI_OWNED` keys in it.
        Writing the whole in-memory config back would persist command-line
        overrides: after a session started with `--source sim`, quitting
        would leave `"source": "sim"` in the file and every later run would
        replay the simulator instead of reading the game.

        Nor are the defaults written in: that froze every setting at the
        value it had the day the window was first moved, so a better default
        never reached the user. The owner's file still said 12 s for tyres after
        the default became 13 (14 Dec 2026). A file that is there but cannot
        be read is left alone rather than replaced: it is the user's.
        """
        path = path or default_config_path()
        data: dict = {}
        if os.path.exists(path):
            try:
                with open(path, "rb") as fh:
                    data = json.loads(_text_of(fh.read()))
            except (OSError, ValueError):
                return path
            if not isinstance(data, dict):
                return path
        for name in self.UI_OWNED:
            if name in data or getattr(self, name) != getattr(type(self)(), name):
                data[name] = getattr(self, name)
        # A practice source found in the file is the old bug's leftover.
        if data.get("source") in RUNTIME_ONLY_SOURCES:
            data["source"] = "auto"
        _write(path, data)
        return path
