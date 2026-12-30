"""Wiring: pick a telemetry source, keep it fed, produce a readout."""
from __future__ import annotations

import json
import math
import os
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Optional

from .burns import (built_in, expected_burn, game_normal, mixed_burn,
                    normal_burn, off_a_step)
from .config import Config, default_config_path
from .damage import DamageWatch
from .energy import (DEFAULT_LITRE_RATE, DEFAULT_REFUEL_RATE, VE_FULL,
                     litre_rate, tank_seconds)
from .estimator import (BYTE, NEW_SESSION_REWIND, PAUSED, Estimate, Estimator,
                        saves_it_home)
from .energy import StopClock, stint_limit
from .learned import LearnedStore, default_learned_path
from .model import RaceSetup, Snapshot, ends_on_the_clock
from .racelog import RaceLog
from .startfuel import StartFuel, start_fuel
from .sources.base import SourceError, TelemetrySource
from .strategy import (SAVE_COST_SHARE, SAVE_WINS_BY, CarTiming, FuelSettings, StopPlan,
                       cover_price, drift_for, lowest_burn, plan_fastest, stint_calls,
                       GAME_COUNTS, aim_burn, save_base, save_step)
from .tracks import (COLD_OUT_LAP, PIT_LANE_LENGTH_M, class_lane, cold_tyres,
                     lmu_stop_loss, match_track, net_lane_loss)
from .tyres import CLASSES, TyreWatch
from .weather import SHOWER, pace_ahead

# How to drive a stint, from free to strict: `_steady_calls`.
CALLS = {"push": 0, "hold": 1, "save": 2}


@dataclass
class Readout:
    """Everything the display needs for one frame."""

    ok: bool = False
    status: str = "starting"
    source: str = ""
    estimate: Optional[Estimate] = None
    plan: Optional[StopPlan] = None
    snapshot: Optional[Snapshot] = None
    warnings: list[str] = field(default_factory=list)
    # Those of `warnings` that ask nothing of the driver. The console prints
    # them; the strip does not, or a yellow line that is always there hides
    # the one that matters (it was lit for most of a clean race).
    background: list[str] = field(default_factory=list)

    @property
    def alert(self) -> str:
        """The one line for the strip: the first warning to act on."""
        return next((w for w in self.warnings if w not in self.background), "")

    split_threshold: float = 0.05
    # The lane time the plan was built with and where it came from, e.g.
    # "36s Spa-Francorchamps" or "45s config", and whether the track was
    # recognised at all - the overlay colours it on that.
    pit_lane_text: str = ""
    pit_lane_known: bool = False
    # Tyres planned at the stops ahead, and the time the change adds with
    # where that came from: "13s measured x2", "12s config". How many, and
    # whether the pit menu said so ("menu") or could not be read ("unread").
    tyres: bool = False
    tyre_text: str = ""
    tyre_count: int = 0
    tyres_from: str = "unread"
    # Whether four new ones win their time back: "keep", "new", "" (`tyres.py`).
    tyre_advice: str = ""
    # The tyres an obligatory stop has to change, when the menu has fewer on.
    tyres_short: int = 0
    # Those an obligatory stop still has to change, and how it stands: "todo",
    # "now" (you are about to stop without them), "set", or "" with none.
    tyres_owed: int = 0
    tyres_call: str = ""
    # True from pit entry to pit exit, when the plan shown is the one made on
    # the way in - held, so the number you are filling to cannot move under
    # you - and `pit_level` is what is in the tank right now.
    pit_stop: bool = False
    pit_level: float = 0.0
    # What the damage has to cost you, in seconds a lap, for the repair to win
    # its time back (`render.repair_pays`); None when there is nothing to say.
    repair_pays: Optional[float] = None
    # Seconds a lap you have lost since the hit, None until measured, and what
    # that says of the repair: "yes", "no" or "" (`damage.DamageWatch`).
    damage_loss: Optional[float] = None
    repair_verdict: str = ""
    # Past the flag: how the race went (`report.facts`), once worked out.
    result: Optional[dict] = None
    # How long the stop being made still takes: `energy.StopClock`.
    box_state: str = ""
    box_seconds: float = 0.0
    # What the last pit visit measured, and why it was or was not learned:
    # the stop (standing still, fuelling, the tyre part) and the lane. The
    # same dict until the next visit, so the race log writes each once.
    stop_note: Optional[dict] = None
    # What a save is measured from, and where that came from (`burns`).
    normal_burn: float = 0.0
    normal_from: str = ""
    lane_note: Optional[dict] = None
    # Seconds the slowest page of the game took since the last line of the
    # race log, and which one: what holds the dash up, if anything does.
    slowest: tuple = (0.0, "")


@dataclass(frozen=True)
class PitLane:
    """The lane time in force for this session, and its provenance."""

    seconds: float
    leader_seconds: float
    basis: str            # the matched track name, or "config"
    known: bool           # False when the track was not recognised
    crew: float = 0.0     # seconds either side of the fill, in this game
    # Le Mans Ultimate, where classes lose more or less at a stop (`class_lane`)
    # and new tyres are known to cost time (`cold_tyres`); and your class.
    lmu: bool = False
    car_class: str = ""

    @property
    def text(self) -> str:
        return f"{self.seconds:.0f}s {self.basis}"


# Seconds the crew takes beside the fuel, tyres and repair. LMU: the owner's two
# stops timed at 2 Hz stood 0.2 and 0.6 s longer than those (19 Dec 2026).
# RaceRoom: about 4 at Zandvoort (23 Dec 2026), planned at 3. It was 3 in both.
LMU_CREW, R3E_CREW = 0.5, 3.0


def crew_seconds(cfg: Config, lmu: bool = True) -> float:
    if cfg.refuel_overhead is not None:
        return cfg.refuel_overhead
    return LMU_CREW if lmu else R3E_CREW


def resolve_pit_lane(cfg: Config, track_name: str, lap_time: float = 0.0,
                     track_length: float = 0.0,
                     measured: Optional[tuple[float, int]] = None,
                     lmu: bool = True, car_class: str = "") -> PitLane:
    """Time LOST to the lane at this track, or the configured fallback.

    Lost, not spent: `net_lane_loss` takes off the seconds you would have
    spent driving that stretch of circuit anyway. With no lap time or track
    length to work that out, the full lane time stands.

    The leader's stop is lane plus service. `leader_seconds` is the lane
    alone, for `opponent_timing` to add the service to, unless the config
    fixes their stop with `leader_pit_loss`: then its difference with
    `pit_lane_loss` goes on top of the same lane time we use.
    """
    fixed = cfg.leader_pit_loss
    leader_service = 0.0 if fixed is None else max(0.0, fixed - cfg.pit_lane_loss)
    unknown = cfg.pit_lane_loss if fixed is None else fixed
    game = dict(crew=crew_seconds(cfg, lmu), lmu=lmu, car_class=car_class)
    # Your own stops beat any table: they are this lane, driven by you.
    if measured is not None:
        # Kept as a GT3's: one track, whatever you drove there.
        seconds, n = measured
        seconds += class_lane(car_class) if lmu else 0.0
        return PitLane(seconds, seconds + leader_service, f"measured x{n}", True,
                       **game)
    # Then other drivers' stops here, unless the config has a length for it.
    stop = lmu_stop_loss(track_name) if lmu else None
    if stop is not None and match_track(track_name, cfg.pit_lane_lengths) \
            not in cfg.pit_lane_lengths:
        seconds = max(0.0, stop - game["crew"]) + class_lane(car_class)
        return PitLane(seconds, seconds + leader_service, track_name, True, **game)
    name = match_track(track_name, cfg.pit_lane_lengths)
    if name is None:
        return PitLane(cfg.pit_lane_loss, unknown, "config", False, **game)
    length = cfg.pit_lane_lengths.get(name, PIT_LANE_LENGTH_M.get(name))
    if not length or length <= 0:
        return PitLane(cfg.pit_lane_loss, unknown, "config", False, **game)
    seconds = net_lane_loss(float(length), lap_time, track_length)
    return PitLane(seconds, seconds + leader_service, name, True, **game)


# A fill nobody can work out, in % of a tank: half of one, give or take.
UNKNOWN_FILL, UNKNOWN_FILL_SIGMA = 50.0, 29.0
# Laps of energy leaders take beyond the flag at their last stop. The owner's
# figure (16 Dec 2026): 2 at most. Their logs read 2.5 to 4.3 in three races:
# a second or three of refuelling apart.
SPARE_LAPS = 2.0


# A lap against a Hypercar's, roughly: only until the leader has done one.
CLASS_PACE = (("hyper", 1.0), ("lmp2", 1.04), ("lmp3", 1.1), ("gte", 1.11),
              ("gt3", 1.12))


def class_pace(car_class: str) -> Optional[float]:
    name = (car_class or "").lower()
    return next((v for k, v in CLASS_PACE if k in name), None)


# Past the flag: nothing left to plan.
FINISHED = "chequered flag - you have finished"


# Laps your pace and the leader's have to rest on before a count is SURE.
PROVEN_LAPS = 3
# How often a leader whose tank reaches the flag stops all the same. Judgement,
# not measured: small enough that a clear margin reads as sure, large enough
# that one which such a stop would turn into an extra lap does not.
NEEDLESS_STOP = 0.05
# What two tyres add to a RaceRoom stop, seconds. By the game's own totals at
# Zandvoort (23 Dec 2026): 22.8 s with 13.0 L and the fronts, 9.8 s with 21.2 L
# alone. The change itself is 13 s, and 2 s go by between the hose and the gun.
R3E_TWO_TYRES = 15.0
# How far another car's obligatory stop may be off, seconds. In three races
# (Imola and Zandvoort, 23 Dec 2026) 74 of 75 cost 34 to 38.5 s, lane
# included. They were planned at 44.5, give or take 12 and the tyres: a lap
# that was never coming stood at 20%, and fuel was saved for it. Wider than
# seen. Only in a race under 45 minutes (the owner): in a longer one fuel
# almost always goes in too, and how much of it is anybody's guess.
OBLIGED_SIGMA = 3.0
SHORT_RACE = 45 * 60.0
# How much quicker than you a leader nobody has seen yet may be (the owner).
UNKNOWN_LEADER = 0.10
# The fuel a lap that is easily saved over the laps after a stop, should the
# extra lap come: to call that the tank does it, and to go on saying so.
TANK_DOES_CALLED, TANK_DOES_HELD = 0.03, 0.05


def opponent_timing(cfg: Config, lane: PitLane, seconds_per_percent: float, *,
                    fraction: float, pace: float, laps: int, stops: int,
                    uncertain: bool, margin: Optional[float],
                    per_lap: Optional[float], spent: float = 0.0,
                    service: Optional[tuple[float, float]] = None,
                    at_least: float = 0.0,
                    laps_aboard: float = 0.0,
                    car_class: str = "") -> CarTiming:
    """Another car as the race-end maths wants it, its stops at full length.

    Their stop was the lane and five seconds. In the owner's race logs a leader
    fills at 0.4 s a percent like everybody, and the one stop that can be
    followed on the same car (Road Atlanta, 28 Sep 2026, 1% to 81%) cost it
    84 s. What they still need is known - `margin`, laps of energy in hand at
    the flag, negative when short - and they take SPARE_LAPS more. Their tyres are not: half the time
    here, all or nothing in the odds. `spent`: seconds of it already gone,
    for a car in the pits now. `service`: what the race obliges them to do at
    that stop, as (seconds, sigma), when that is known, and `at_least` the race's
    minimum for it, lane and all. `laps_aboard`: laps of energy in the car. One
    a little short rather saves than stops (`saves_it_home`).
    """
    base = dict(lap_fraction=fraction, lap_time=pace, laps_done=laps,
                pit_stops_remaining=stops, pit_stops_uncertain=uncertain)
    if cfg.leader_pit_loss is not None:
        return CarTiming(pit_loss=lane.leader_seconds, **base)
    if service is not None:
        loss = max(at_least, lane.seconds + lane.crew + service[0])
        return CarTiming(pit_loss=loss - min(spent, loss) / max(stops, 1),
                         pit_loss_sigma=service[1], **base)
    measured = margin is not None and bool(per_lap)
    short = max(0.0, -margin * per_lap) if measured else 0.0
    if short > 0:
        fill = min(100.0, (short + SPARE_LAPS * per_lap) / max(stops, 1))
        sigma = 0.0
    else:
        fill, sigma = UNKNOWN_FILL, UNKNOWN_FILL_SIGMA * seconds_per_percent
    still = lane.seconds + lane.crew
    tyres = max(0.0, cfg.tyre_change_time)
    if lane.lmu:
        still += class_lane(car_class) - class_lane(lane.car_class)
        seconds_per_percent = tank_seconds(car_class) or seconds_per_percent
        tyres += cold_tyres(car_class)
    other = {}
    if measured and uncertain:
        # One stop fewer, by the saving it takes - unless they are in for it
        # now - or, seldom, a splash on top.
        saves = saves_it_home(stops, margin, laps_aboard)
        if margin >= 0:
            other = dict(other_stops=stops + 1, other_chance=NEEDLESS_STOP,
                         other_pit_loss=still + per_lap * seconds_per_percent)
        elif spent > 0 or not saves:
            base["pit_stops_uncertain"] = False
        elif saves > 0.5:
            base["pit_stops_remaining"] = stops - 1
            other = dict(other_stops=stops, other_chance=1.0 - saves)
        else:
            other = dict(other_stops=stops - 1, other_chance=saves)
    loss = still + fill * seconds_per_percent + tyres / 2
    return CarTiming(
        # One figure for every stop they owe, so the part done is spread.
        pit_loss=loss - min(spent, loss) / max(stops, 1),
        pit_loss_sigma=sigma, tyre_time=tyres, **other, **base)


# LMU's own REST API first: it is on by default, needs no plugin installed,
# and can report virtual energy directly. Shared memory backs it up.
AUTO_ORDER = ("rest", "sharedmem")
# Other games, tried after LMU's sources when the source is "auto".
OTHER_GAMES = ("r3e",)


def build_source(cfg: Config, which: Optional[str] = None) -> TelemetrySource:
    """The telemetry source asked for; `cfg.sim_repair` damages the
    simulated car (`--damage`, practice only, never saved)."""
    which = which or cfg.source
    if which == "sim":
        from .sources.sim import SimSource
        # Joins with ~35 minutes left holding about five laps of energy with
        # nine to run: the final stop is a live decision from the first frame.
        return SimSource(duration=6 * 3600.0, speed=120.0, start_at=5.4 * 3600.0,
                         fuel_ratio=0.84, player_energy=38.0,
                         repair_seconds=getattr(cfg, "sim_repair", 0.0))
    if which == "rest":
        from .sources.rest import LmuRestSource
        return LmuRestSource(cfg.rest_base, tank_capacity=cfg.tank_capacity,
                             tank_capacities=cfg.tank_capacities,
                             field_overrides=cfg.rest_field_overrides)
    if which == "r3e":
        from .sources.r3e import R3eSource
        return R3eSource(tank_capacity=cfg.tank_capacity,
                         tank_capacities=cfg.tank_capacities)
    if which == "sharedmem":
        from .sources.sharedmem import LmuSharedMemorySource
        return LmuSharedMemorySource(tank_capacity=cfg.tank_capacity,
                                     tank_capacities=cfg.tank_capacities)
    raise SourceError(f"unknown source {which!r}")


def _let_go(src: Optional[TelemetrySource]) -> None:
    """Close a source that was no good, whatever state it is in."""
    try:
        if src is not None:
            src.close()
    except Exception:
        pass


def connect(cfg: Config) -> tuple[TelemetrySource, list[str]]:
    """Open the configured source, or try each in turn when set to auto."""
    notes: list[str] = []
    order = ([cfg.source] if cfg.source != "auto"
             else list(AUTO_ORDER + OTHER_GAMES))
    for which in order:
        src = None
        try:
            src = build_source(cfg, which)
            src.open()
            # Every source is checked before we trust a single number from it.
            validate = getattr(src, "validate", None)
            ok, problems = validate() if validate is not None else (True, [])
        except SourceError as exc:
            notes.append(f"{which}: {exc}")
            _let_go(src)
            continue
        except Exception as exc:                      # a broken source must not
            notes.append(f"{which}: unexpected error: {exc}")   # kill the app
            _let_go(src)
            continue
        if not ok:
            notes.append(f"{which}: failed validation: {'; '.join(problems)}")
            _let_go(src)
            continue
        if which in OTHER_GAMES:
            # LMU not running is no news when another game is.
            notes = [n for n in notes
                     if not n.startswith(tuple(f"{w}:" for w in AUTO_ORDER))]
        notes.extend(getattr(src, "notes", []))
        return src, notes
    raise SourceError(
        "no telemetry source available.\n  " + "\n  ".join(notes)
        if notes else "no telemetry source available"
    )


class Engine:
    """Polls a source, keeps estimates warm, and computes the stop plan."""

    # Frames with a player car but no energy reading before we give up on a
    # source and try the other one. At 4 Hz this is about ten seconds.
    UNUSABLE_FRAMES_BEFORE_SWITCH = 40

    def __init__(self, cfg: Config, source: Optional[TelemetrySource] = None) -> None:
        self.cfg = cfg
        self.source = source
        spp = cfg.refuel_seconds_per_percent
        self.estimator = Estimator(
            default_refuel_rate=(1.0 / spp) if spp > 0 else DEFAULT_REFUEL_RATE,
            default_litre_rate=(None if cfg.refuel_litres_per_second is None
                                else max(0.1, cfg.refuel_litres_per_second)),
        )
        self.warnings: list[str] = []
        # In memory until a source is connected with logging on: an engine
        # built bare, as the tests do, must never read or write your folder.
        self.learned = LearnedStore()
        self._race_path: Optional[str] = None   # None: remembers nothing on disk
        self._last_read = 0.0
        self._driving: tuple = ()       # (source, track, class) of these figures
        self._driving_new = 0           # readings in a row that say otherwise
        self._new_car()
        self._last_snapshot: Optional[Snapshot] = None
        self._unusable_frames = 0
        self._tried: list[str] = []
        self._retry_at = 0.0
        self._retry: Optional[threading.Thread] = None
        self._found: Optional[TelemetrySource] = None
        self._fallback_notes: list[str] = []
        self.log: Optional[RaceLog] = RaceLog(cfg.log_dir) if cfg.log_races else None

    def _new_car(self) -> None:
        """All that belongs to one car at one track, as at the start."""
        self.laps_before_stop = 1
        # The tyres planned while the car was in the pits, so a stop
        # changing only two is not remembered as a full change.
        self._tyres_at_stop: Optional[int] = None
        self._lane_seen = 0
        self._stop_seen = None
        self._pit_frozen: Optional[Readout] = None
        self._prev_live: Optional[Readout] = None
        self._prev_in_pits = False
        # A save is measured from your normal burn, and called once steady.
        self._burn_session: tuple = ()
        self._burn_known: list = []
        self._save_trial = None         # since when that one is being judged
        self._grid_pace = 0.0           # your lap time as known on the grid
        self._opening_call = False      # the save was judged off no full lap
        self._game_burn = 0.0          # what the game expected at the start
        self.normal_from = ""          # "own", "built in" or not known
        self._burn_tops: dict = {}      # the most burnt this session, by key
        self._burns_known: dict = {}
        self._burn_at = 0.0
        self._save_since: Optional[float] = None
        self._save_called = False
        self._skipping = False      # saving to skip the last stop
        self._free = False          # the last plan had no stop left
        self._short_since: Optional[float] = None
        self._grid_burn = 0.0       # what the game expected before your first lap
        self._step_shown = None     # the last `save_step`
        self._step_idle = None      # since when there was nothing to save for
        self._step_lap = 0
        self._step_from = None      # `_save_step`: (level, lap it ends on, laps then)
        self._race_kept = float("-inf")
        self._race_looked = self._race_recalled = False
        self._calls: tuple = (None, None)   # as shown: this stint, the next
        self._easier_since: list = [None, None]
        # The lap after the flag a save is asked for, its odds, and if it is.
        self._cover_lap, self._cover_odds, self._cover_at = 0, 0.0, 0.0
        self._saved_for = 0             # the lap the no-stop save reaches
        self._covering = False
        self._first_lap_pace = False    # nothing but opening laps to go by
        self._damage = DamageWatch()
        self._tyres = TyreWatch()
        self._damage_sky = False
        self._result: Optional[list] = None     # `_race_result`: None until asked for
        # The flag's lap and the pit lap on screen, as race laps; 0 for none.
        self._flag_lap = self._pit_lap = self._plan_laps = 0
        self._plan_at = float("-inf")
        self._either: frozenset = frozenset()    # "27 OR 28", when it is
        self._stop_clock = StopClock()
        self._tyres_set: Optional[bool] = None      # by the pit menu
        self._tyres_at = 0.0
        # The race pace is kept under, and the laps it was last kept at.
        self._pace_key, self._pace_laps = "", 0
        self._start: tuple = (None, None)       # a setup screen and its fuel
        self._tank_did = False         # the last answer of `_tank_does`

    # Readings in a row that have to agree on another car or track: one glitched
    # reading must not wipe a race. A session that starts anew needs only one.
    CAR_SETTLED = 3

    def _watch_the_car(self, snap: Snapshot) -> None:
        """Start afresh when you are in another class of car or at another track."""
        me = snap.player
        if me is None or not me.car_class or not snap.track_name:
            return
        now = (getattr(self.source, "name", ""), snap.track_name, me.car_class)
        was = self._driving
        same = not was or was[1:] == now[1:]
        if not same and was[0] != now[0] and {was[0], now[0]} <= set(AUTO_ORDER):
            # LMU's backup taking over in mid-race need not spell them the same.
            a, b = ("".join(filter(str.isalnum, c)).upper()
                    for c in (was[2], now[2]))
            same = a in b or b in a
        if not same:
            self._driving_new += 1
            before = self._last_snapshot
            if (self._driving_new < self.CAR_SETTLED and before is not None
                    and snap.session_elapsed + NEW_SESSION_REWIND
                    >= before.session_elapsed):
                return
            self.estimator.start_over()
            self._new_car()
        self._driving, self._driving_new = now, 0

    def connect(self) -> str:
        if self.source is None:
            self.source, notes = connect(self.cfg)
            # Anything odd found in the config file is worth saying out loud.
            self.warnings = list(getattr(self.cfg, "load_notes", [])) + notes
            if self._on_the_backup():
                self._fallback_notes = [n for n in notes
                                        if n.startswith(AUTO_ORDER[0] + ":")]
        self._tried = [self.source.name]
        # Never from the simulator: its lane and its stops are made up, and
        # a made-up lane time remembered for a real track is a stop planned
        # wrong in every race there.
        if self.cfg.log_races and self.source.name != "sim":
            self.learned = LearnedStore(
                self.cfg.learned_file
                or default_learned_path(default_config_path()))
            self._remember_green()
        return self.source.describe()

    def _remember_green(self) -> None:
        """Where the race clock keeps the green flag, for an app restarted
        in mid-race. Next to learned.json, and like it never for a test."""
        clock = getattr(self.source, "race_clock", None)
        if clock is not None and self.learned.path:
            clock.path = os.path.join(os.path.dirname(self.learned.path),
                                      "green.json")
        if self.learned.path:
            self._race_path = os.path.join(os.path.dirname(self.learned.path),
                                           "race.json")

    # What a dash started again in mid-race cannot find out: where the fuel page
    # counts from, that a save is under way, your burn before this race. Without
    # it SET was laps out, and it could call a stop (the owner, 26 Dec 2026).
    RACE_STATE = ("_step_from", "_step_shown", "_grid_burn", "_grid_pace",
                  "_save_called", "_save_since", "_save_trial", "_opening_call",
                  "_saved_for", "_skipping", "_cover_lap", "_cover_odds",
                  "_cover_at", "_covering", "_flag_lap", "_pit_lap",
                  "_burn_session", "_burn_tops", "_burns_known", "_burn_at",
                  "_game_burn", "_pace_key", "_pace_laps")
    RACE_EVERY = 5.0        # s between two writes

    @staticmethod
    def _race_name(est: Estimate, snap: Snapshot) -> list:
        return [snap.track_name, snap.session_type, est.my_class, est.limit_unit]

    def _remember_race(self, est: Estimate, snap: Optional[Snapshot]) -> None:
        now = est.session_elapsed
        if (not self._race_path or snap is None or now <= 0.0
                or ends_on_the_clock(snap.session_type)
                or 0.0 <= now - self._race_kept < self.RACE_EVERY):
            return
        self._race_kept, self._race_looked = now, True
        try:
            tmp = self._race_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"race": self._race_name(est, snap), "elapsed": now,
                           "laps": est.my_laps_completed, "wall": time.time(),
                           "state": {k: getattr(self, k)
                                     for k in self.RACE_STATE}}, fh)
            os.replace(tmp, self._race_path)
        except (OSError, TypeError, ValueError):
            pass                # remembering is a nicety; racing is not

    def _recall_race(self, est: Estimate, snap: Optional[Snapshot]) -> None:
        """Until the first plan stands: what the dash knew before it was
        started again, if this is that race. One begun since has run for less
        than the wall clock has, by all the time the old one had been going."""
        now = est.session_elapsed
        if self._race_looked or not self._race_path or snap is None or now <= 0.0:
            return
        if ends_on_the_clock(snap.session_type):
            return
        try:
            with open(self._race_path, encoding="utf-8") as fh:
                d = json.load(fh)
            before = float(d["elapsed"])
            ran, passed = now - before, time.time() - float(d["wall"])
            if (d["race"] != self._race_name(est, snap) or ran < 0.0
                    or not 5.0 - before < ran - passed <= 10.0
                    or est.my_laps_completed < d["laps"]):
                return
            state = {k: d["state"][k] for k in self.RACE_STATE}
        except (OSError, ValueError, KeyError, TypeError):
            return
        for k, v in state.items():
            setattr(self, k, tuple(v) if isinstance(v, list) else v)
        self._race_looked = self._race_recalled = True

    # Seconds between looks for the main source while on the backup.
    RETRY_MAIN_SOURCE = 5.0

    def _on_the_backup(self) -> bool:
        return (self.cfg.source == "auto" and self.source is not None
                and self.source.name == AUTO_ORDER[1])

    def _forget_the_fallback(self) -> None:
        """The main source answers: why it did not is no longer news. The
        message stayed on the dash for a whole race (the owner, 16 Dec 2026)."""
        self.warnings = [w for w in self.warnings
                         if w not in self._fallback_notes]
        self._fallback_notes = []

    def _return_to_the_main_source(self) -> None:
        """Back to the REST API as soon as it has a session to show.

        Started while the game is loading, the app finds no standings and
        takes the backup, which knows no pit menu and no damage. Looked for on a
        thread: a game that is loading can take seconds to answer. Never back
        to a source given up on for reporting no energy.
        """
        if not self._on_the_backup() or AUTO_ORDER[0] in self._tried:
            return
        found, self._found = self._found, None
        if found is not None:
            old, self.source = self.source, found
            self._tried = [found.name]
            self._unusable_frames = 0
            self._remember_green()
            self._forget_the_fallback()
            old.close()
            return
        now = time.monotonic()
        if (now < self._retry_at
                or self._retry is not None and self._retry.is_alive()):
            return
        self._retry_at = now + self.RETRY_MAIN_SOURCE

        def look() -> None:
            try:
                candidate = build_source(self.cfg, AUTO_ORDER[0])
                candidate.open()
                snap = candidate.read()
            except Exception:
                return                          # not there yet; asked again
            if snap is not None and snap.player is not None:
                self._found = candidate
            else:
                candidate.close()

        self._retry = threading.Thread(target=look, daemon=True)
        self._retry.start()

    def _try_other_source(self) -> None:
        """Swap to the other source when this one will not give us energy.

        Only on `auto`: an explicitly chosen source is the user's decision and
        gets left alone, however unhelpful it is being.
        """
        if self.cfg.source != "auto":
            return
        for which in AUTO_ORDER:
            if which in self._tried:
                continue
            self._tried.append(which)
            candidate = None
            try:
                candidate = build_source(self.cfg, which)
                candidate.open()
                validate = getattr(candidate, "validate", None)
                if validate is not None:
                    ok, problems = validate()
                    if not ok:
                        self.warnings.append(
                            f"{which}: {'; '.join(problems)}")
                        _let_go(candidate)
                        continue
            except Exception as exc:
                self.warnings.append(f"{which}: {exc}")
                _let_go(candidate)
                continue
            old = self.source
            self.source = candidate
            self._remember_green()
            if which == AUTO_ORDER[0]:
                self._forget_the_fallback()
            else:
                self.warnings.append(f"switched to {which}: the previous "
                                     "source never reported energy")
            if old is not None:
                old.close()
            self._unusable_frames = 0
            return
        # Nothing better to move to; stop asking.
        self._unusable_frames = -10 ** 9

    def poll(self) -> Optional[Snapshot]:
        if self.source is None:
            return None
        self._return_to_the_main_source()
        snap = self.source.read()
        if snap is not None:
            self._watch_the_car(snap)
            self.estimator.update(snap)
            self._watch_the_damage(snap)
            self._watch_the_tyres(snap)
            self._last_snapshot = snap
            self._last_read = time.monotonic()
            me = snap.player
            if me is not None and me.in_pits:
                self._tyres_at_stop = self.tyre_plan()[0]
            self._note_usability(snap)
        return snap

    def _watch_the_damage(self, snap: Snapshot) -> None:
        me, was = snap.player, self._last_snapshot
        if me is None:
            return
        wet = self.estimator.sky.wet
        if wet != self._damage_sky or (
                was is not None and snap.session_elapsed + NEW_SESSION_REWIND
                < was.session_elapsed):
            self._damage.start_over()       # other laps count from here
            self._damage_sky = wet
        used = self.estimator.energy if snap.has_energy else self.estimator.tank
        self._damage.update(me.laps_completed, me.last_lap_time or 0.0, me.in_pits,
                            snap.repair_seconds, used.last_burn)

    def _watch_the_tyres(self, snap: Snapshot) -> None:
        me, was = snap.player, self._last_snapshot
        if was is not None and (snap.session_elapsed + NEW_SESSION_REWIND
                                < was.session_elapsed):
            self._tyres.start_over()
        if me is not None:
            self._tyres.update(me.laps_completed, snap.tyres_left, me.in_pits,
                               self.estimator.sky.wet or (snap.raining or 0.0) > 0.0)

    def _tyre_advice(self, plan, est: Estimate) -> str:
        """New tyres at the next stop or not, by what they win to the flag."""
        g, name = getattr(plan, "strategy", None), self._my_class()
        if g is None or not g.stops_left or not any(
                c in name.lower() for c in CLASSES):
            return ""
        return self._tyres.call(
            g.stop_laps, plan.laps_to_flag, est.my_pace or 0.0,
            self.tyre_time_for(4)[0] + cold_tyres(name), "hyper" in name.lower(),
            est.my_fraction)

    # Seconds without a reading after which the numbers on screen are taken
    # away: a fill worked out before the game went quiet still looks live.
    SILENT_AFTER = 10.0

    @property
    def silent_for(self) -> float:
        """Seconds since the game last answered, 0.0 if it never has."""
        return time.monotonic() - self._last_read if self._last_read else 0.0

    def _note_usability(self, snap: Snapshot) -> None:
        """A source that shows cars but never energy is the wrong source."""
        if snap.player is None:
            return          # not in a session; says nothing about the source
        usable = snap.virtual_energy is not None or snap.fuel > 0
        if usable:
            self._unusable_frames = 0
        else:
            self._unusable_frames += 1
            if self._unusable_frames > self.UNUSABLE_FRAMES_BEFORE_SWITCH:
                self._try_other_source()

    def _my_class(self) -> str:
        me = self._last_snapshot.player if self._last_snapshot else None
        return (me.car_class if me else "") or ""

    def tyre_time(self) -> tuple[float, str]:
        """Seconds a stop with tyres stands still, and where that came from.

        This race's tyre stops first, then the ones remembered for this
        class from earlier races, then the config.
        """
        service = self.estimator.service
        if service.measured is not None:
            return service.measured, (f"{service.measured:.0f}s measured "
                                      f"x{len(service.samples)}")
        kept = self.learned.tyre_change(self._my_class())
        if kept is not None:
            return kept[0], f"{kept[0]:.0f}s remembered x{kept[1]}"
        return self.cfg.tyre_change_time, f"{self.cfg.tyre_change_time:.0f}s config"

    def tyre_plan(self) -> tuple[int, str]:
        """(tyres to change at the next stop, "menu" or "unread").

        The pit menu is what the crew will actually do, so it alone decides.
        When it cannot be read no tyres are planned and the tile says so:
        that is the safe side for fuel - a stop planned short can only
        overstate the laps, never leave you a lap light.
        """
        snap = self._last_snapshot
        menu = snap.pit_menu_tyres if snap is not None else None
        if menu is None:
            # RaceRoom's menu is only there once you ask for the pits. Before
            # that an obligatory stop is planned with the tyres it needs.
            owed = self.tyres_owed()
            return (owed, "owed") if owed else (0, "unread")
        return max(0, min(4, int(menu))), "menu"

    def tyres_owed(self) -> int:
        """Tyres an obligatory stop still to be made has to change, or 0."""
        return self.estimator.obligatory_tyres or 0

    def _tyres_call(self, live: Readout, owed: int, count: int,
                    basis: str) -> str:
        """How setting the tyres of an obligatory stop stands.

        The menu can be read from asking for the pits until the crew starts.
        What it said last counts after that, or it would turn red with the
        tyres coming off.
        """
        est = live.estimate
        now = est.session_elapsed if est is not None else 0.0
        if not owed or now < self._tyres_at - 30.0:         # or a new race
            self._tyres_set = None
        self._tyres_at = now
        if not owed:
            return ""
        if basis == "menu":
            self._tyres_set = count >= owed
        if self._tyres_set is not None:
            return "set" if self._tyres_set else "now"
        g = live.plan.strategy if live.ok and live.plan is not None else None
        here = g is not None and bool(g.stop_laps) and g.stop_laps[0] <= 1
        return "now" if here or (est is not None and est.in_pits) else "todo"

    def tyre_time_for(self, count: int) -> tuple[float, str]:
        """Seconds changing `count` tyres adds to a stop, and the source."""
        if count <= 0:
            return 0.0, ""
        if count <= 2:
            snap = self._last_snapshot
            if snap is not None and snap.source == "r3e":
                return R3E_TWO_TYRES, f"{R3E_TWO_TYRES:.0f}s measured"
            t = self.cfg.tyre_change_time_two
            return t, f"{t:.0f}s config"
        return self.tyre_time()

    def _obliged_service(self, est: Estimate, snap: Optional[Snapshot]
                         ) -> Optional[tuple[float, float]]:
        """(seconds, sigma) of the work at the leader's obligatory stop."""
        if snap is None or est.leader_stops_basis != "obliged":
            return None
        return self._stop_service(snap.stop_tyres or 2, snap.session_end_time)

    def _stop_service(self, tyres: int, duration: float) -> tuple[float, float]:
        # Four have not been timed in RaceRoom: longer than two, at least.
        seconds = max(self.tyre_time_for(n)[0] for n in (2, tyres))
        short = 0.0 < duration < SHORT_RACE
        if short and tyres <= 2:
            return seconds, OBLIGED_SIGMA
        return (seconds + (0.0 if short else UNKNOWN_FILL / DEFAULT_REFUEL_RATE),
                UNKNOWN_FILL_SIGMA / DEFAULT_REFUEL_RATE)

    def _note_pace(self, est: Estimate, snap: Optional[Snapshot]) -> None:
        """Keep the lap times this race went at, for the next one's start."""
        if (snap is None or est.finished or est.flag_fallen or not est.my_class
                or not snap.track_name or not snap.session_type
                or est.my_pace_estimated or not est.my_pace
                or est.my_laps_completed < self.NORMAL_BURN_LAPS):
            return
        race = snap.session_type.startswith("RACE")
        if est.wet:
            return                      # no lap time to start a dry race on
        if race and (est.leader_pace_estimated or est.laps_are_a_guess
                     or not est.leader_pace):
            return
        key = f"{snap.track_name}|{est.my_class}" + ("" if race else "|practice")
        if est.my_laps_completed < self._pace_laps or key != self._pace_key:
            self._pace_key, self._pace_laps = key, 0        # another race
        if est.my_laps_completed > self._pace_laps:         # once a lap
            new, self._pace_laps = not self._pace_laps, est.my_laps_completed
            self.learned.note_race_pace(key, est.my_pace, new)
            if race:
                self.learned.note_race_pace(f"{key}|leader", est.leader_pace, new)

    @property
    def setting_up(self) -> bool:
        """On a race's setup screen, where the fuel can still be changed.
        LMU has a grid by then: without a start fuel the plan is shown."""
        s = getattr(self.source, "setup", None)
        return s is not None and (not s.classes or self.start_fuel() is not None)

    def start_fuel(self) -> Optional[StartFuel]:
        """What to start the race with, on its setup screen; else None."""
        s = getattr(self.source, "setup", None)
        if s is None:
            self._start = (None, None)
            return None
        if s != self._start[0]:
            self._start = (s, self._start_fuel(s))
        return self._start[1]

    # LMU's own burn is for a normal driver: 2.51 L where an LMP2 race took 2.9
    # a lap, opening lap and all (Watkins Glen, 24 Dec 2026). Its lap time may
    # be beaten too. Half a lap of fuel for the start: see `startfuel`.
    GAME_BURN_SHORT, GAME_PACE_SLOW, OPENING_LAP = 1.15, 0.02, 0.5
    EARLIER_BURN_SHORT = 1.10

    def _start_in_lmu(self, s: RaceSetup) -> Optional[StartFuel]:
        """Against any leader this grid may have, so never a lap too few."""
        cfg, key = self.cfg, f"{s.track_name}|{s.car_class}"
        burn, source = expected_burn(
            self.learned.normal_burn(f"{key}|{s.unit}"), s.track_name,
            s.car_class, s.unit, 0.0, s.expected_fuel)
        known = (self.learned.race_pace(key)
                 or self.learned.race_pace(f"{key}|practice"))
        pace = known[0] if known else s.game_pace * (1.0 - self.GAME_PACE_SLOW)
        if burn <= 0 or pace <= 0:
            return None
        lane = resolve_pit_lane(cfg, s.track_name, pace, 0.0,
                                measured=self.learned.lane_loss(s.track_name),
                                car_class=s.car_class)
        mine = class_pace(s.car_class) or 1.0
        quickest = min([class_pace(c) or mine for c in s.classes] + [mine]) / mine
        litres = s.unit == "L"
        found = [start_fuel(
            duration=s.duration, burn=burn, pace=pace, burn_from=source,
            leader=CarTiming(0.0, pace * quickest * (1.0 - UNKNOWN_LEADER * n / 10)),
            capacity=s.capacity, aboard=s.fuel, mc_runs=cfg.mc_runs, unit=s.unit,
            opening=self.OPENING_LAP,
            harder=(self.EARLIER_BURN_SHORT if source == "earlier"
                    else self.GAME_BURN_SHORT),
            settings=FuelSettings(
                fuel_per_lap=burn, tank_capacity=s.capacity,
                reserve=cfg.reserve_litres if litres else cfg.reserve_energy,
                refuel_rate=(cfg.refuel_litres_per_second or litre_rate(
                    s.capacity, tank_seconds(s.car_class)) if litres
                    else DEFAULT_REFUEL_RATE),
                refuel_overhead=lane.crew, pit_lane_loss=lane.seconds,
                pit_exit_fraction=cfg.pit_exit_fraction,
                pit_loss_sigma=max(0.0, cfg.pit_loss_uncertainty)))
            for n in range(11)]
        if None in found:
            return None
        most = max(found, key=lambda f: (f.full, f.covered))
        return replace(most, laps=min(f.laps for f in found))

    def _start_fuel(self, s: RaceSetup) -> Optional[StartFuel]:
        if s.classes:
            return self._start_in_lmu(s)
        cfg, key = self.cfg, f"{s.track_name}|{s.car_class}"
        burn, source = expected_burn(
            self.learned.normal_burn(f"{key}|L"), s.track_name, s.car_class, "L",
            0.0, s.expected_fuel)
        mine = self.learned.race_pace(key)
        theirs = self.learned.race_pace(f"{key}|leader")
        practice = mine is None or theirs is None
        if practice:
            mine = self.learned.race_pace(f"{key}|practice")
        if not burn or mine is None:
            return None
        lane = resolve_pit_lane(cfg, s.track_name, mine[0], 0.0, lmu=False,
                                measured=self.learned.lane_loss(s.track_name))
        # The number is not known here; two is what has been seen.
        service = self._stop_service(2, s.duration)
        stops = 1 if s.pit_window else 0
        # Where the leader is when time is up decides on the extra lap.
        paces = ([mine[0] * (1.0 - UNKNOWN_LEADER * n / 10) for n in range(11)]
                 if practice else [theirs[0]])
        found = [start_fuel(
            duration=s.duration, burn=burn, pace=mine[0], burn_from=source,
            leader=opponent_timing(
                cfg, lane, 1.0 / DEFAULT_REFUEL_RATE, fraction=0.0, pace=pace,
                laps=0, stops=stops, uncertain=False, margin=None, per_lap=None,
                service=service, at_least=s.min_stop if stops else 0.0),
            capacity=s.capacity, window=s.pit_window, aboard=s.fuel,
            laps_after_clock=s.laps_after_clock,
            mc_runs=cfg.mc_runs,
            settings=FuelSettings(
                fuel_per_lap=burn, tank_capacity=s.capacity,
                reserve=cfg.reserve_litres, refuel_rate=(
                    cfg.refuel_litres_per_second or DEFAULT_LITRE_RATE),
                refuel_overhead=lane.crew, pit_lane_loss=lane.seconds,
                other_service_time=R3E_TWO_TYRES if stops else 0.0,
                min_stop=s.min_stop if stops else 0.0,
                pit_exit_fraction=cfg.pit_exit_fraction,
                pit_lane_fuel=cfg.pit_lane_litres,
                pit_loss_sigma=max(0.0, cfg.pit_loss_uncertainty)))
            for pace in paces]
        if None in found:
            return None
        most = max(found, key=lambda f: (f.full, f.covered))
        return replace(most, laps=min(f.laps for f in found),
                       from_practice=practice)

    def _tank_does(self, plan: StopPlan, est: Estimate,
                   settings: FuelSettings) -> bool:
        """Is there nothing to take on at a tyre stop you have to make?

        RaceRoom's crew fuels first and changes tyres after, so any fuel is
        time standing still. The reserve is not worth that, nor is a drop for
        an extra lap that is unlikely: 1 L was asked for at Zandvoort (the
        owner, 23 Dec 2026) with that lap aboard to a tenth of a litre. The
        likely lap count has to be aboard in full.
        """
        g = plan.strategy
        last = g.last_stop if g is not None else None
        burn = est.limit_per_lap
        if (last is None or g.stops_left != 1 or not est.menu_adds or not burn
                or not plan.distribution_available
                or not self.tyres_owed() or plan.extra_lap_probability >= 0.35):
            return False
        aboard = (plan.fuel_at_stop
                  - max(0, last.crossing - plan.laps_before_stop) * burn)
        if last.fill_to_exact - settings.reserve + settings.finish_reserve > aboard:
            return False
        # Waiting out a minimum stop anyway, the crew has time to put in the
        # litres for an unlikely extra lap: then they cost nothing.
        spare = (settings.min_stop - settings.pit_lane_loss
                 - settings.other_service_time - settings.refuel_overhead)
        short = last.fill_to - settings.reserve + settings.finish_reserve - aboard
        if short > 0 and settings.refuel_rate > 0 and short + settings.reserve \
                <= spare * settings.refuel_rate:
            return False
        easy = TANK_DOES_HELD if self._tank_did else TANK_DOES_CALLED
        return (last.fill_to - settings.reserve - aboard
                <= easy * burn * last.laps)

    def _not_the_lane(self) -> float:
        """What a lane timed line to line holds besides the lane of a GT3, in
        LMU: your class's extra, and the out-lap on new tyres if you got them."""
        snap, visit = self._last_snapshot, self.estimator.service.last_visit or {}
        if snap is None or snap.others_fuel_unseen:
            return 0.0
        mine = self._my_class()
        changed = visit.get("kept") or "repair" in visit
        return class_lane(mine) + (
            COLD_OUT_LAP * cold_tyres(mine, self._tyres_at_stop or 0)
            if changed else 0.0)

    def _harvest(self) -> None:
        """Keep what this race measured about the stops, for the next one."""
        snap = self._last_snapshot
        track = snap.track_name if snap else ""
        lane = self.estimator.lane.samples
        for seconds in lane[self._lane_seen:]:
            self.learned.add_lane_loss(track, seconds - self._not_the_lane())
        self._lane_seen = len(lane)
        stop = self.estimator.service.last_stop
        if stop is not None and stop is not self._stop_seen:
            self._stop_seen = stop
            # A one- or two-tyre stop is not a full change; not remembered.
            partial = self._tyres_at_stop in (1, 2)
            if stop.service_bound and not partial:
                self.learned.add_tyre_change(self._my_class(), stop.service)

    def readout(self) -> Readout:
        self._harvest()
        live = self._readout()
        # What is wrong with the settings file comes after all there is to say
        # about the race: the title row shows the first warning only.
        notes = [w for w in live.warnings if w in self.cfg.load_notes]
        if notes:
            calls = [w for w in live.warnings if w not in notes]
            n = next((i for i, w in enumerate(calls) if w in live.background),
                     len(calls))
            live.warnings = calls[:n] + notes + calls[n:]
        if live.estimate is not None:
            self._note_pace(live.estimate, live.snapshot)
        r = self._hold_in_the_pits(live)
        count, basis = self.tyre_plan()
        r.tyres, r.tyre_count, r.tyres_from = count > 0, count, basis
        owed = self.tyres_owed()
        r.tyres_short = owed if basis == "menu" and count < owed else 0
        r.tyres_owed, r.tyres_call = owed, self._tyres_call(live, owed, count, basis)
        r.tyre_text = (self.tyre_time_for(count)[1] if count
                       else self.tyre_time()[1])
        r.box_state, r.box_seconds = self._time_the_stop(r, count)
        r.stop_note = self.estimator.service.last_visit
        r.lane_note = self.estimator.lane.last_attempt
        # Nothing to log until a source is attached: an engine built bare,
        # as the tests do, must not leave files in the user's log folder.
        if self.log is not None and self.source is not None:
            # With where the car really is, not where the plan was held.
            r.slowest = getattr(self.source, "slowest", (0.0, ""))
            wrote = self.log.record(replace(r, estimate=live.estimate))
            if wrote and hasattr(self.source, "slowest"):
                self.source.slowest = (0.0, "")
            r.result = self._race_result(live.estimate, wrote)
        return r

    def _race_result(self, est: Optional[Estimate], wrote: bool) -> Optional[dict]:
        """How the race went, off its own log, once the flag is in there. On a
        thread: a long race is tens of megabytes to read."""
        if est is None or not est.finished:
            self._result = None
            return None
        if self._result is None and wrote and self.log.path:
            box, path = [], self.log.path
            self._result = box

            def work() -> None:
                from .report import finished
                try:
                    box.append(finished(path))
                except Exception:
                    pass            # the place alone, as without a log
            threading.Thread(target=work, daemon=True).start()
        return self._result[0] if self._result else None

    def _time_the_stop(self, r: Readout, tyres: int) -> tuple[str, float]:
        """Where the stop being made is, and the seconds it still takes."""
        snap, est = r.snapshot, r.estimate
        me = snap.player if snap is not None else None
        if not r.pit_stop or r.plan is None or me is None:
            self._stop_clock.reset()
            return "", 0.0
        held = snap.min_stop_left
        if held is not None and not (snap.box_left is not None
                                     and snap.box_left > held + 0.5):
            # With a minimum the crew lets go before it is over, and it is the
            # end of the pit lane that has to wait for it.
            if held <= 0.0 and snap.box_left is None:
                return "go", 0.0
            return ("wait", held) if held > 0.0 else ("left", 0.0)
        if snap.box_left is not None:           # the game's own count
            return "left", snap.box_left
        repair = snap.repair_booked
        work = max(self.cfg.other_service_time, self.tyre_time_for(tyres)[0])
        return self._stop_clock.update(
            est.session_elapsed, r.pit_level, r.plan.fill_to, est.refuel_rate,
            crew_seconds(self.cfg, not snap.others_fuel_unseen),
            # 0.0 is a repair the game has put no time on.
            None if repair == 0.0 else work + (repair or 0.0), me.lap_distance)

    def _hold_in_the_pits(self, r: Readout) -> Readout:
        """From pit entry to pit exit, show the plan made on the way in.

        At Watkins Glen the band changed its answer four times with the car
        standing in the box: the line is crossed in the lane, which moved
        "the next crossing" to the stop after this one, and once enough was
        in, the stop still being made stopped costing anything. Nothing
        learnt while stationary changes what to fill to, so nothing shown
        is allowed to.

        In practice and qualifying a car also just parks, and the clock runs
        on while the lap count stays up, frozen. Once a minute over the stop that was planned, it is parked and the plan is live.
        """
        est = r.estimate
        in_pits = bool(est is not None and est.in_pits)
        if getattr(est, "finished", False):
            # Back in the garage after the flag is not a stop.
            self._pit_frozen, self._prev_live = None, None
        elif not in_pits:
            self._pit_frozen = None
        else:
            if (self._pit_frozen is None and not self._prev_in_pits
                    and self._prev_live is not None):
                # Coming in IS the stop, whatever lap it was planned for.
                p = self._prev_live.plan
                if isinstance(p, StopPlan):
                    p = p.made_now()
                self._pit_frozen = replace(self._prev_live, plan=p)
            held = self._pit_frozen
            if (held is not None and held.estimate is not None
                    and est.session_elapsed + 30.0 < held.estimate.session_elapsed):
                self._pit_frozen = held = None      # a new session, not a stop
            if (held is not None and held.plan is not None
                    and held.plan.race_end.on_the_clock
                    and est.session_elapsed - held.estimate.session_elapsed
                    > held.plan.pit_loss + 60.0):
                self._pit_frozen = held = None      # parked, not a stop
            if held is not None:
                # The plan counts laps from where you came in. The line crossed
                # in the lane made 20 and 28 read 21 and 29 in the box (Spa,
                # 16 Dec 2026).
                r = replace(held, snapshot=r.snapshot, estimate=replace(
                    est, my_laps_completed=held.estimate.my_laps_completed,
                    my_fraction=held.estimate.my_fraction),
                            pit_stop=True, pit_level=est.limit_level)
        if r.ok and not in_pits:
            self._prev_live = r
            self._remember_race(r.estimate, self._last_snapshot)
        self._prev_in_pits = in_pits
        return r

    # A burn counts as how you drive from this many laps on.
    NORMAL_BURN_LAPS = 4

    def _burns_before(self, est: Estimate, snap: Snapshot) -> str:
        """The key this car's burn here is kept under, with `_burn_known` as
        it was when the session began: not this session's own laps."""
        key = f"{snap.track_name}|{est.my_class}|{est.limit_unit}"
        session = (key, snap.session_type)
        if (session != self._burn_session
                or est.session_elapsed < self._burn_at - 30.0):
            self._burn_session, self._burn_tops = session, {}
            self._game_burn = 0.0
            self._burns_known = {}
        self._burn_at = est.session_elapsed
        # A lap in the wet costs less: kept apart, or it is taken for saving.
        key += "|wet" if est.wet else ""
        if key not in self._burns_known:
            self._burns_known[key] = off_a_step(
                self.learned.normal_burn(key),
                (getattr(est, "limit_capacity", None) or 0.0) / BYTE
                if est.limit_unit == "L" else 0.0)
        self._burn_known = self._burns_known[key]
        return key

    def _normal_burn(self, est: Estimate, snap: Optional[Snapshot]) -> float:
        """What a lap costs you when you are not saving; 0.0 if unknown.

        From EARLIER sessions: who starts saving on lap three has no normal
        lap in this race to measure a save from. What this app measured there,
        or the built-in figure to start with (`burns`). With neither, no
        saving is asked for.
        """
        burn = getattr(est, "burn_measured", None) or est.limit_per_lap
        if not burn or snap is None or not snap.track_name:
            return 0.0
        track, unit = snap.track_name, est.limit_unit
        key = self._burns_before(est, snap)
        if (not est.energy_provisional
                and est.limit_samples >= self.NORMAL_BURN_LAPS
                and burn > self._burn_tops.get(key, 0.0) + 5e-4):
            self.learned.note_normal_burn(key, burn,
                                          new=key not in self._burn_tops)
            self._burn_tops[key] = burn
        # The table and the game's figure are for the dry. In the wet, with no
        # earlier race in it, the most you burnt in it today.
        base = None if est.wet else built_in(track, est.my_class, unit, burn,
                                             est.burn_ratio)
        known = self._burn_known
        if est.wet and not known and key in self._burn_tops:
            known = [self._burn_tops[key]]
        normal, self.normal_from = normal_burn(known, base, burn)
        if not normal and not est.wet:
            normal = game_normal(self._game_burn, burn)
            self.normal_from = "game" if normal else ""
        return normal

    def _weather_ahead(self, est: Estimate, pace: float,
                       burn: float) -> tuple[float, float]:
        """(factor on every lap time, burn a lap) for the rest of a wet race."""
        ahead = pace_ahead(est.time_remaining, pace, est.dry_factor,
                           est.drying, est.shower)
        dry = self._dry_burn(est)
        if dry <= burn:
            return ahead, burn
        if est.drying:
            return ahead, dry
        laps = est.time_remaining / (pace * ahead)
        if ahead >= 1.0 or laps * burn > est.limit_capacity:
            return ahead, burn          # more stops to come: the next is wet
        # The last fill has to do for both parts of what is left.
        wet_laps = SHOWER / pace
        return ahead, (wet_laps * burn + (laps - wet_laps) * dry) / laps

    # On top of the hardest you have driven: in 117 real last stints four went
    # over it by more than 2%, one by more than 4% (24 Dec 2026).
    HARDER = 1.04
    # A wet line that starts to dry quickens this much before anyone changes
    # tyres (Interlagos, 60 cars): SAFE holds those laps too.
    WET_MAY_QUICKEN = 0.05

    FRESH_BURN = 0.97       # of your normal burn: under it, laps spent saving
    STEP_KEPT = 120.0       # s without a save before the count starts afresh

    def _save_step(self, plan: StopPlan, est: Estimate, level: float,
                   settings: FuelSettings, served: bool) -> Optional[int]:
        """The Save Target to set on LMU's fuel page: 0 when there is nothing to
        save for, None where the game has none to set.

        Always up (the owner, 26 Dec 2026): it came and went with the call to save.

        Also when nothing asks for a save because you are saving already: a
        whole race without a stop showed none (the owner, 26 Dec 2026).

        The lap it counts from is kept until the save is over or the tank is
        filled: the game keeps the lap a step ends on, and counted again every
        lap, what you have saved already would take a step off.
        """
        from .render import stint_words     # render imports us
        g = plan.strategy
        normal = settings.normal_per_lap
        # What the game counts with is a hard lap, not one of those saved.
        hard = max(self._tracker(est).hard_lap or 0.0,
                   normal * (GAME_COUNTS if est.limit_unit == "L" else 1.0))
        saving = stint_words(plan, est)[0] == "save" or (
            g.stops_left == 0 and normal > 0 and level < settings.finish_reserve
            + normal * (plan.laps_to_reach - est.my_fraction
                        # Half a lap for it to begin, or it blinks at the end.
                        - (0.5 if self._step_from is None else 0.0)))
        done, now = est.my_laps_completed, est.session_elapsed
        laps = g.stop_laps[0] if g.stops_left and g.stop_laps else plan.laps_to_reach
        if not served or est.in_pits or not hard or done < self._step_lap:
            self._step_from = self._step_shown = self._step_idle = None
        self._step_lap = done
        if not served or est.in_pits or not hard:
            return None
        snap = self._last_snapshot
        if done == 0 and snap is not None and est.limit_unit == "L":
            # From lap one on it is the average of your own laps: with that
            # the dash asked for +1 where the page needed +3 (26 Dec 2026).
            # And so it is on the grid of a race started again: 2.33 there, with
            # 28 laps on the page. Only a fresh one counts.
            self._grid_burn = (snap.expected_fuel if snap.expected_fuel
                               >= self.FRESH_BURN * normal else 0.0)
        if done and est.opening_lap_only and self._step_shown is not None:
            # A count off the opening lap was two laps out, and took it away.
            if self._step_shown and self._step_from is not None:
                g.save_step_laps = self._step_from[1] - done + self._step_shown
            return self._step_shown
        # What you saved already is not on the page: its +0 still ends where the
        # tank would have at first. With 11 laps to go and fuel for them, +0 was
        # shown where the page then aimed at 9 (the owner, 26 Dec 2026).
        if not saving and (g.stops_left and not g.stop_laps
                           or self._step_from is None and g.stops_left
                           or self._step_from is not None
                           and laps <= self._step_from[1] - done):
            # Gone for a moment, the game still counts from where it did.
            if self._step_idle is None or now < self._step_idle:
                self._step_idle = now
            if now - self._step_idle > self.STEP_KEPT:
                self._step_from = None
            self._step_shown = 0
            return 0
        self._step_idle = None
        if self._step_from is None or level > self._step_from[0] + 0.5 * hard:
            # Before you have driven a lap the game has only its own expected burn:
            # 74.4 L at 2.51 was 29 laps on its page.
            counts = hard
            if est.limit_unit == "L" and self._grid_burn > 0 and (
                    not self._tracker(est).hard_lap):
                counts = self._grid_burn
            base = save_base(level, est.my_fraction, counts)
            self._step_from = (level, done + base,
                               level / counts + est.my_fraction)
        self._step_from = (level,) + self._step_from[1:]
        target = g.target_per_lap[0] if g.stops_left else g.finish_per_lap
        step = save_step(self._step_from[1] - done, laps, level,
                         est.my_fraction, target, self._step_from[2])
        if step:
            # One burn beside it, the step's own: the aim keeps a lap in hand
            # that may never come, and turned +3 into +4 and back.
            if saving:
                g.aim_per_lap = None
            g.save_step_laps = self._step_from[1] - done + step
        elif laps > self._step_from[1] - done:
            step = None                     # none on offer gets there: not +0
        self._step_shown = step
        return step

    def _tracker(self, est: Estimate):
        """The burns in the unit the stint is planned in."""
        e = self.estimator
        return {"%VE": e.energy, "L": e.fuel}.get(est.limit_unit, e.tank)

    def _hard_burn(self, est: Estimate, burn: float, normal: float) -> float:
        """What a lap may cost once you push: what the last fill is for."""
        tracker = self._tracker(est)
        if self.cfg.manual_energy_per_lap:
            known = burn                    # you said what a lap costs
        else:
            # Too few laps yet to know: what you normally burn here.
            known = tracker.hardest or normal
        return self.HARDER * max(burn, known,
                                 self._dry_burn(est) if est.wet else 0.0)

    # A figure further over your own than this is no burn but a bad reading.
    CLASS_AT_MOST = 1.2

    def _fill_burn(self, est: Estimate, own: float) -> float:
        """The burn the last fill is for: your own hardest (`_hard_burn`), or
        what the class burns if that is more. In 3,066 real last stints your own
        ran short 20 times, with the class in it twice (24 Dec 2026)."""
        if self.cfg.manual_energy_per_lap:
            return own
        others = self.estimator.class_burn() * est.limit_capacity / 100.0
        return max(own, min(others, own / self.HARDER * self.CLASS_AT_MOST))

    def _dry_burn(self, est: Estimate) -> float:
        """What a lap costs in the dry, while it is wet; 0.0 if not known."""
        tracker = self._tracker(est)
        if tracker.other_burn:
            return tracker.other_burn
        snap = self._last_snapshot
        if snap is None:
            return 0.0
        return expected_burn(
            self.learned.normal_burn(
                f"{snap.track_name}|{est.my_class}|{est.limit_unit}"),
            snap.track_name, est.my_class, est.limit_unit,
            0.0, self._game_burn)[0]

    def _earlier_paces(self, est: Estimate, snap: Snapshot) -> None:
        """RaceRoom gives no lap times on the grid: those of earlier races here
        do, until a lap past the opening one is in. Both, or neither."""
        mine = not est.my_pace or est.my_pace_opening
        theirs = not est.leader_pace or est.leader_pace_opening
        if (not (mine or theirs) or not snap.others_fuel_unseen
                or est.leader_class != est.my_class):
            return
        key = f"{snap.track_name}|{est.my_class}"
        me, them = (self.learned.race_pace(k) for k in (key, f"{key}|leader"))
        if me is None or them is None:
            return
        if mine:
            est.my_pace, est.my_pace_estimated = me[0], False
        if theirs:
            est.leader_pace, est.leader_pace_estimated = them[0], False
        est.pace_from_earlier = True
        self.estimator.obliged_from_the_grid(est)
        est.opening_lap_only = est.laps_are_a_guess = False

    def _pace_from_the_grid(self, est: Estimate, snap: Optional[Snapshot]) -> None:
        """In LMU your own lap time is known before you have driven one. Until a
        lap past the opening one is in, it is not to be bettered by a guess from
        that: 95 s for a driver of 101 made a lap too many, and so a stop
        (the owner, 26 Dec 2026, twice in one evening)."""
        if snap is None or snap.others_fuel_unseen or not est.my_pace:
            return
        if est.my_laps_completed == 0:
            self._grid_pace = est.my_pace
        elif (est.my_pace_opening and not est.wet
              and est.my_pace < self._grid_pace <= self.GRID_PACE_MOST * est.my_pace):
            est.my_pace = self._grid_pace

    GRID_PACE_MOST = 1.08       # further off, it is not this car's or this track's

    def _before_the_first_lap(self, est: Estimate, snap: Optional[Snapshot]) -> None:
        """Fill in what is not measured yet, so there is a plan on the grid.

        At Spa (16 Dec 2026) the first plan came 4:45 into the race, and its
        burn swung from 4.5 to 4.9 for another lap. The race length, the tank
        and your burn there were known all along. Only for a race, and only
        with a burn from an earlier one, or the game's own expectation of it:
        never a made-up figure.
        """
        if (snap is None or est.finished or est.flag_fallen
                or ends_on_the_clock(snap.session_type) or not est.my_class):
            return
        self._burns_before(est, snap)
        measured = est.limit_per_lap
        # From the first measured lap on the game's figure is the average of
        # your own laps: the one from before that is the one to keep.
        if (not measured or est.energy_provisional) and not (
                self._race_recalled and self._game_burn > 0.0):
            self._game_burn = (snap.expected_fuel if est.limit_unit == "L"
                               else snap.expected_energy)
        burn, source = expected_burn(
            self._burn_known, snap.track_name, est.my_class, est.limit_unit,
            measured or 0.0, self._game_burn)
        # No lap yet since it dried: what it holds is the wet laps' burn.
        dried = bool(measured) and burn > 0 and not (
            est.limit_samples or est.energy_provisional)
        if est.wet and measured:
            est.burn_measured = measured        # the earlier burns are dry ones
        elif measured and not est.energy_provisional and not dried:
            est.burn_measured = measured
            by = mixed_burn(measured, est.limit_samples, burn) / measured
            # Both, or the litres per %VE would change with it.
            if est.energy_per_lap and est.limit_unit == "%VE":
                est.energy_per_lap *= by
            if est.fuel_per_lap:
                est.fuel_per_lap *= by
        else:
            if burn:
                if est.limit_unit == "L":
                    est.fuel_per_lap = burn
                else:
                    est.energy_per_lap = burn
                est.energy_provisional = True
                est.burn_from_earlier = source == "earlier"
                est.burn_from_game = source == "game"
        self._earlier_paces(est, snap)
        if not est.limit_per_lap or not est.my_pace:
            return
        if not est.leader_pace:
            mine, theirs = class_pace(est.my_class), class_pace(est.leader_class)
            if mine is None or theirs is None:
                return
            est.leader_pace = est.my_pace * theirs / mine
            est.laps_are_a_guess = True
        if est.my_laps_completed == 0:
            est.laps_are_a_guess |= est.my_pace_estimated
            # Up to the line for the first time the lap has not begun: 0.95
            # round on the way to the green is not 0.05 from finishing one.
            # Stretched for "time + 1 lap": the clock itself says how long.
            gone = snap.session_end_time - (snap.session_time_remaining
                                            if snap.laps_after_clock
                                            else est.time_remaining)
            for who in ("my", "leader"):
                at = getattr(est, f"{who}_fraction")
                if est.clock_from == "formation" or (
                        at > 0.5 and gone < 0.25 * getattr(est, f"{who}_pace")):
                    setattr(est, f"{who}_fraction", 0.0)

    # The most stops a save may leave to be called: further out, just drive.
    SAVE_STOPS = 3
    # Seconds a save has to be the way to go before it is called.
    SAVE_STEADY = 60.0
    # The game's target is a lap to REACH, and its stint is a little over the
    # whole laps counted here: 33.1 at Watkins Glen, so +3 ends on lap 36.1,
    # by two photos of its fuel page. Held to a bare 36, a flag on lap 36 was
    # out of reach for a tenth of a lap burnt at the start (the owner, 16 Dec
    # 2026). Half a lap over still never reaches the lap after.
    SAVE_SLACK = 0.5
    # And this much inside that to be called at all: the need wanders.
    SAVE_ROOM = 0.1

    # What the flag count on screen keeps its place with, against a likelier
    # one, and the laps of fuel a later pit lap needs to take over.
    COUNT_HOLDS = 0.25
    # Both laps are named from this chance of the less likely one, and until
    # it is under COUNT_HOLDS.
    EITHER_LAP = 0.35
    STOP_ROOM = 0.2

    def _steady_plan(self, *, now: float, keep_room: float = STOP_ROOM,
                     **kw) -> StopPlan:
        """`_called_plan`, with the flag's lap and the pit lap held steady.

        Spa, 16 Dec 2026. The flag went 28, 27, 28, 27, 28 in five laps as
        the timeline's seconds fell either side of the line, and once showed
        28 with its own odds at 66% for 27: so the odds say which lap it is,
        and the one on screen stays until it is clearly the less likely. The
        pit lap went from 20 to 21 and back a dozen times while the tank
        only just reached 21: a later lap has to be in reach with room. The
        fill covers the extra lap in every case.
        """
        done = kw["me"].laps_done
        if now < self._plan_at or done < self._plan_laps:
            self._flag_lap = self._pit_lap = 0
            # Another session. In the garage after practice the tank read empty:
            # that SAVE stood on the race's grid, where the clock stands still
            # and no minute ever passes (30 Dec 2026).
            self._calls, self._easier_since = (None, None), [None, None]
        self._plan_at, self._plan_laps = now, done
        kw.update(now=now, keep_room=keep_room,
                  keep_stop=max(0, self._pit_lap - done))
        plan = self._called_plan(**kw)
        shift = self._likely_count(plan, done, kw.get("on_the_clock", False))
        if shift:
            kept = (self._save_since, self._save_called, self._skipping,
                    self._save_trial)
            other = self._called_plan(count_shift=shift, **kw)
            a, b = plan.strategy, other.strategy
            # Only the count may change with it, never the call.
            if (b is not None and a.stops_left == b.stops_left
                    and a.following_save == b.following_save):
                plan = other
            else:
                (self._save_since, self._save_called, self._skipping,
                 self._save_trial) = kept
        plan = self._stay_out(plan, kw)
        g = plan.strategy
        self._flag_lap = done + plan.laps_to_flag
        plan.or_laps = self._other_lap(plan, done, kw.get("on_the_clock", False))
        self._pit_lap = (done + g.stop_laps[0] if g is not None and g.stop_laps
                         and not g.following_save else 0)
        if g is not None:
            g.calls = self._steady_calls(now, g)
        return plan

    # On the lap before the last a stop has to be called by here, to be made.
    LAST_CALL = 0.7
    # In the last laps there is no minute for a save to stand. One of up to
    # this share of the burn is asked for at once: it costs under a second
    # and a stop thirty (the owner, 27 Dec 2026). No more than that, since after the
    # last pit entry nothing can put it right.
    FINAL_LAPS = 3
    FINAL_SAVE = 0.05

    def _save_it_home(self, plan: StopPlan, kw: dict) -> Optional[StopPlan]:
        """The plan without the stop, where a little saving now spares it."""
        me, s = kw["me"], kw["settings"]
        if not 1 < plan.laps_to_flag <= self.FINAL_LAPS or plan.strategy.stops_left != 1:
            return None
        out = plan_fastest(**kw)
        if out.strategy is None or out.strategy.stops_left:
            return None
        rest = max(out.laps_to_reach, out.laps_to_flag) - me.lap_fraction
        does = (kw["fuel_now"] - s.finish_reserve) / max(1e-6, rest)
        if does < s.fuel_per_lap * (1.0 - self.FINAL_SAVE):
            return None
        return replace(out, saves_it_home=True)

    def _stay_out(self, plan: StopPlan, kw: dict) -> StopPlan:
        """No stop where one is no use, or for a shortage that may be none.

        On the last lap a stop comes at the flag: there is only saving left.
        Before it, a tank that still makes the flag, but with less than
        `finish_reserve`, was short by one step of the game's fuel reading: PIT
        THIS LAP for 27 seconds, two laps from the end of a race finished with
        0.6 L (the owner, 26 Dec 2026). So that has to stand for a minute, as a
        save has, while the stop can still be made. A tank that does not make
        the flag at all is a stop at once.
        """
        now, g, me, s = kw["now"], plan.strategy, kw["me"], kw["settings"]
        free, self._free = self._free, g is not None and not g.stops_left
        if (g is None or not g.stops_left or g.owed is not None
                or kw.get("on_the_clock") or not plan.distribution_available):
            self._short_since = None
            return plan
        saved = self._save_it_home(plan, kw)
        if saved is not None:
            self._short_since, self._free = None, True
            return saved
        rest = plan.laps_to_flag - me.lap_fraction
        short = rest * s.fuel_per_lap + s.finish_reserve - kw["fuel_now"]
        last = plan.laps_to_flag == 1 and plan.extra_lap_probability <= 0.0
        if self._short_since is None or now < self._short_since:
            self._short_since = now
        if not last and not (
                free and g.stops_left == 1 and 0.0 < short < s.finish_reserve
                and now - self._short_since < self.SAVE_STEADY
                and (plan.laps_to_flag > 2
                     or me.lap_fraction < self.LAST_CALL)):
            return plan
        kept = (self._save_since, self._save_called, self._skipping,
                self._save_trial, self._opening_call)
        out = self._called_plan(**{
            **kw, "fuel_now": kw["fuel_now"] + max(0.0, short) + 1e-6})
        (self._save_since, self._save_called, self._skipping,
         self._save_trial, self._opening_call) = kept
        # Without the stop there may be a lap more to do: then it is needed.
        if (out.strategy is None or out.strategy.stops_left
                or out.laps_to_flag != plan.laps_to_flag):
            return plan
        self._free = True
        short = max(0.0, short)
        return replace(out, fuel_now=kw["fuel_now"],
                       left_at_flag=out.left_at_flag - short,
                       left_if_extra=out.left_if_extra - short,
                       burn_that_does=max(
                           0.0, out.burn_that_does - short / max(1e-6, rest)))

    def _steady_calls(self, now: float, g) -> tuple:
        """PUSH, HOLD or SAVE for this stint and the next, as shown.

        The flag hops a lap and saving brings your burn down, and with them the
        word went back and forth every lap. A stricter one is shown at once, an
        easier one only when it has stood for a minute; a new stint starts afresh.
        """
        snap = self._last_snapshot
        me = snap.player if snap is not None else None
        if me is not None and me.in_pits:
            self._calls, self._easier_since = (None, None), [None, None]
        found = list(stint_calls(g, tuple(c == "hold" for c in self._calls)))
        if self._skipping and found[0] == "hold":
            found[0] = "save"           # it holds because you are saving
        for i, call in enumerate(found):
            was = self._calls[i]
            if call is None or was is None or CALLS[call] >= CALLS[was]:
                self._easier_since[i] = None
                continue
            since = self._easier_since[i]
            if since is None or now < since:
                since = self._easier_since[i] = now
            if now - since < self.SAVE_STEADY:
                found[i] = was
            else:
                self._easier_since[i] = None
        self._calls = tuple(found)
        return self._calls

    def _likely_count(self, plan: StopPlan, done: int, on_the_clock: bool) -> int:
        """Laps to move the flag by to have it where the odds put it."""
        g, dist = plan.strategy, plan.lap_probabilities
        # With no stop left `plan_stop` goes by the odds itself.
        if on_the_clock or g is None or not g.stops_left or not dist:
            return 0
        likely = max(dist, key=dist.get)
        shown = self._flag_lap - done
        if abs(shown - likely) == 1 and dist.get(shown, 0.0) >= self.COUNT_HOLDS:
            likely = shown
        shift = likely - plan.laps_to_flag
        return shift if abs(shift) == 1 else 0

    def _other_lap(self, plan: StopPlan, done: int, on_the_clock: bool) -> int:
        """The lap beside `laps_to_flag` the flag is about as likely on, or 0."""
        n, dist = plan.laps_to_flag, plan.lap_probabilities
        other = max((n - 1, n + 1), key=lambda k: dist.get(k, 0.0))
        pair = frozenset((done + n, done + other))
        limit = self.COUNT_HOLDS if pair == self._either else self.EITHER_LAP
        if (on_the_clock or not plan.distribution_available
                or dist.get(other, 0.0) < limit):
            self._either = frozenset()
            return 0
        self._either = pair
        return other

    # The chance of the lap this tank does not reach is averaged over this many
    # seconds. A save for it is dropped once the stop, times those odds, is
    # under this share of what is left to save: near the end that is next to
    # nothing, and so is the reason to let go.
    COVER_OVER = 180.0
    COVER_DROP = 0.1

    def _cover_the_lap(self, plan: StopPlan, now: float, limit: float,
                       kw: dict) -> Optional[StopPlan]:
        """No stop, unless there is one lap more: the plan that saves for it.

        In 45 minutes at Monza the odds of that lap stood at 10 to 50% for most
        of the race. The call came and went with them, and it ended in a stop
        a few seconds of saving would have spared. So a little saving early,
        when the stop times its odds costs more than the saving does, and then
        until those odds are as good as gone.
        """
        done, g = kw["me"].laps_done, plan.strategy
        # A frame with a stop in it, the tank a hair short, is no reason to drop
        # what has been saved for all along.
        if (g is None or g.stops_left > (1 if self._covering else 0)
                or kw.get("on_the_clock") or kw.get("pit_window") is not None
                or not plan.distribution_available
                or limit <= 0):
            self._cover_lap, self._covering = 0, False
            return None
        s, flag = kw["settings"], done + plan.laps_to_flag
        reach = self._cover_lap
        if not reach or flag > reach or flag < reach - 1:
            reach, self._cover_odds, self._covering = flag + 1, 0.0, False
            self._cover_at = now
        odds = 1.0 if flag >= reach else plan.extra_lap_probability
        by = 1.0 - math.exp(-max(0.0, now - self._cover_at) / self.COVER_OVER)
        self._cover_odds += (odds - self._cover_odds) * by
        self._cover_lap, self._cover_at = reach, now
        price = cover_price(reach - done, kw["fuel_now"], kw["me"], s,
                            lowest_burn(s, limit), kw.get("save_cost", 0.0),
                            # Or +3 was +2 each time the tank just reached that
                            # lap as driven, five times in half a minute.
                            held=self._covering)
        if price is None:
            return None
        risk = self._cover_odds * price[1]
        self._covering = risk > price[0] * (self.COVER_DROP if self._covering
                                            else 1.0)
        if not self._covering:
            return None
        saving = plan_fastest(now=now, max_save_laps=limit,
                              cover_to=reach - done, by_the_odds=True, **kw)
        g = saving.strategy
        return saving if g is not None and not g.stops_left else None

    def _keep_saving_for(self, done: int, kw: dict) -> StopPlan:
        """The plan, still saving for an extra lap it was saving for already.

        That is asked over a 35% chance. The odds went from 44 to 34% as the
        cars came to the green flag, and SET +3 became +2 within half a minute
        (the owner, 26 Dec 2026). So let go under COUNT_HOLDS. Never keeps a stop
        in the plan, only a save.
        """
        plan = plan_fastest(**kw)
        flag, held = done + plan.laps_to_flag, self._saved_for
        if (held == flag + 1 and plan.laps_to_reach == plan.laps_to_flag
                and plan.distribution_available
                and plan.extra_lap_probability >= self.COUNT_HOLDS):
            kept = plan_fastest(later_chance=self.COUNT_HOLDS, **kw)
            g = kept.strategy
            if (g is not None and not g.stops_left
                    and done + kept.laps_to_reach == held):
                plan = kept
        g = plan.strategy
        if g is not None and g.stops_left:
            self._saved_for = 0
        elif plan.laps_to_reach > plan.laps_to_flag:
            self._saved_for = done + plan.laps_to_reach
        elif held != done + plan.laps_to_flag:
            self._saved_for = 0
        return plan

    def _called_plan(self, *, now: float, max_save_laps: float, **kw) -> StopPlan:
        """The plan, with a save called only once it has stood for a minute.

        With the leader due at the line seconds from zero the flag moves a
        lap back and forth, and the call went from "save" to "one stop" and
        back dozens of times in 18 minutes (the owner, 16 Dec 2026). It is
        dropped at once when it would take more than the limit.
        """
        plan = self._call_plan(now=now, max_save_laps=max_save_laps, **{
            **kw, "settings": replace(kw["settings"], skipping=self._skipping)})
        g = plan.strategy
        # Until there is a stop in the plan again. Saving brings your burn down,
        # and then the tank reads as enough: the target must not rise with it.
        self._skipping = g is not None and not g.stops_left and (
            self._skipping or g.only_if_saving)
        return plan

    def _call_plan(self, *, now: float, max_save_laps: float, **kw) -> StopPlan:
        # A call stands once made, and off one lap it was a coin flip: a whole
        # race saved for a lap that the next one ruled out. So one made before
        # there is a full lap is judged afresh when there is: it has to win,
        # doubt about its cost included, but not by the 8 s that starting one
        # takes. Those threw away a save worth 9 s that was under way, for a
        # stop, a minute after lap two began (the owner, 26 Dec 2026). It stands while it is judged: dropped at once and called again a
        # minute later, the screen said "pit in" and SET +4 became +2 for a
        # stop that was never needed. Not made at all, the laps to save on were gone: a race won
        # from P16 without a stop was planned with one (26 Dec 2026).
        opening = self._first_lap_pace or kw["me"].laps_done == 0
        if opening:
            self._cover_lap, self._covering = 0, False
            self._save_trial = None
        elif self._opening_call and self._save_called:
            self._save_trial = now
        if self._save_trial is not None and not (
                0.0 <= now - self._save_trial < self.SAVE_STEADY):
            strict = plan_fastest(
                now=now, wins_by=0.1, max_save_stops=self.SAVE_STOPS,
                max_save_laps=(max_save_laps + self.SAVE_SLACK
                               if max_save_laps > 0 else max_save_laps),
                **kw).strategy
            self._save_trial = None
            self._save_called = strict is not None and (
                strict.following_save or strict.stops_left == 0)
        self._opening_call = opening
        called = self._save_called
        limit = max_save_laps
        if limit > 0:
            limit += self.SAVE_SLACK - (0.0 if called else self.SAVE_ROOM)
        # Once called it stands, unless it is no longer the fastest at all.
        plan = self._keep_saving_for(kw["me"].laps_done, dict(
                            now=now, max_save_laps=limit,
                            # At the start saving is free to try: dropped, it
                            # cost seconds, not begun it is gone.
                            wins_by=0.0 if called or opening else SAVE_WINS_BY,
                            max_save_stops=None if called else
                            0 if opening else self.SAVE_STOPS, **kw))
        covered = (None if opening
                   else self._cover_the_lap(plan, now, limit, kw))
        if covered is not None:
            self._save_since, self._save_called = now, True
            return covered
        g = plan.strategy
        # Reaching the flag as you drive now counts as well. At the limit your
        # burn is a hair over it one lap and under it the next, and the call
        # went from "no stop" to "pit in" and back with it.
        if g is None or not (g.following_save or g.stops_left == 0):
            self._save_since, self._save_called = None, False
            self._save_trial = None
            return plan
        if self._save_since is None or now < self._save_since:
            self._save_since = now
        # Every lap counts there, and nothing jumps about yet.
        self._save_called = (called or opening
                             or now - self._save_since >= self.SAVE_STEADY)
        if self._save_called or not g.following_save:
            return plan
        return plan_fastest(allow_save=False, now=now,
                            max_save_laps=max_save_laps, **kw)

    def _readout(self) -> Readout:
        cfg = self.cfg
        snap = self._last_snapshot
        if snap is not None and self.estimator.sky.wet:
            me = snap.player
            known = self.learned.race_pace(
                f"{snap.track_name}|{me.car_class}") if me is not None else None
            self.estimator.dry_pace_known = known[0] if known else None
        est = self.estimator.estimate(leader_stops_override=cfg.leader_stops)

        self._recall_race(est, snap)
        self._before_the_first_lap(est, self._last_snapshot)
        self._pace_from_the_grid(est, snap)
        self._first_lap_pace = est.opening_lap_only

        # Manual overrides stand in for anything telemetry has not learnt yet.
        # The per-lap override is in whatever unit the car is limited by.
        energy_per_lap = cfg.manual_energy_per_lap or est.limit_per_lap
        my_pace = cfg.manual_my_pace or est.my_pace
        leader_pace = cfg.manual_leader_pace or est.leader_pace

        # Built before anything can return early: a fuel ratio that disagrees
        # with the car is worth saying while the app is still learning pace,
        # not only once it has a number to show.
        base_warnings = list(self.warnings)
        background: list[str] = []
        # ...and only for a car that has one. LMP2 and LMP3 carry no virtual
        # energy, so there is no ratio to read and nothing to convert: the
        # plan is already in the litres the pit menu wants.
        if est.capacity_changed:
            was, now_cap = est.capacity_changed
            base_warnings.insert(0, (
                f"the car's tank changed size mid-race, {was:.0f} L to "
                f"{now_cap:.0f} L - every litre shown rests on this"
            ))
        if not est.uses_energy:
            if est.limit_unit == "L" and est.limit_capacity_from == "config":
                # LMP2 and LMP3 are known by class, and the game reports the
                # tank when the plugin is in. Landing on the single figure
                # means nobody could say what THIS car holds - and a quarter
                # of a tank wrong is a race thrown away.
                base_warnings.insert(0, (
                    f"tank size for class '{est.my_class}' not known - using "
                    f"the generic tank_capacity of {est.limit_capacity:.0f} L; "
                    f"add the class to tank_capacities to be sure"
                ))
            if est.limit_unit == "% tank":
                base_warnings.insert(0, (
                    "tank size not reported, so levels are shown as % OF THE "
                    "TANK, not litres - set tank_capacity in the config to "
                    "get the litres the pit menu asks for"
                ))
        elif est.ratio_disagreement:
            used, other = est.ratio_disagreement
            base_warnings.insert(0, (
                f"the car reports two different fuel ratios ({used:.2f} and "
                f"{other:.2f}) - litres may be off, %VE is unaffected"
            ))
        elif est.fuel_ratio is None:
            base_warnings.insert(0, (
                "fuel ratio not readable from the car - showing %VE only"
            ))
        elif est.ratio_stale:
            base_warnings.insert(0, (
                f"fuel ratio {est.fuel_ratio:.2f} not reconfirmed recently"
            ))

        # The lane time is a property of the circuit. A stop planned with
        # the wrong one moves your crossing by the difference, which is more
        # than the lap-time scatter the odds are built from - so an
        # unrecognised track is said out loud, not quietly defaulted.
        snap = self._last_snapshot
        track_name = snap.track_name if snap else ""
        lane = resolve_pit_lane(cfg, track_name, my_pace or 0.0,
                                snap.track_length if snap else 0.0,
                                measured=self.learned.lane_loss(track_name),
                                lmu=snap is None or not snap.others_fuel_unseen,
                                car_class=self._my_class())
        if not lane.known and track_name:
            # In the title bar too, as PITLANE 45s - UNKNOWN TRACK.
            background.append(
                f"pit lane time for '{track_name}' not known - using "
                f"{lane.seconds:.0f}s from config until your first stop here "
                f"measures it")

        base_warnings += background

        # Practice and qualifying end on the clock, not on a leader: nothing
        # about another car may hold the plan up or warn about itself.
        timed = snap is not None and ends_on_the_clock(snap.session_type)
        # The leader has the flag: your next crossing is your last, as when
        # the clock runs out in practice.
        timed = timed or est.flag_fallen

        if est.finished:
            return Readout(
                ok=False, status=FINISHED,
                source=self.source.describe() if self.source else "",
                estimate=est, snapshot=self._last_snapshot,
                background=background,
                pit_lane_text=lane.text, pit_lane_known=lane.known,
            )

        if snap is not None and snap.max_laps > 0:
            return Readout(
                ok=False, status=("a race over a number of laps - only races "
                                  "against the clock are planned"),
                source=self.source.describe() if self.source else "",
                estimate=est, snapshot=snap, warnings=base_warnings,
                background=background,
                pit_lane_text=lane.text, pit_lane_known=lane.known,
            )

        missing = [name for name, value in (
            ("fuel per lap" if not est.uses_energy else "energy per lap",
             energy_per_lap),
            ("your lap time", my_pace),
            ("leader lap time", leader_pace or timed),
        ) if not value]
        if missing:
            return Readout(
                ok=False,
                status="waiting for " + ", ".join(missing),
                source=self.source.describe() if self.source else "",
                estimate=est, snapshot=self._last_snapshot,
                warnings=base_warnings, background=background,
                pit_lane_text=lane.text, pit_lane_known=lane.known,
            )

        if est.clock_ok is False:
            # Every lap count derives from this clock. Better nothing than 2x.
            return Readout(
                ok=False, status=(
                    PAUSED if est.clock_problem == PAUSED else
                    f"not trusting the race clock: {est.clock_problem}"),
                source=self.source.describe() if self.source else "",
                estimate=est, snapshot=self._last_snapshot,
                warnings=base_warnings, background=background,
                pit_lane_text=lane.text, pit_lane_known=lane.known,
            )

        # A clock at zero is NOT a reason to stop planning. The race ends on
        # the leader's next crossing after it, so the last lap or two are
        # always run on an expired clock - and that is exactly when you need
        # to know whether what is in the tank reaches the line. The maths
        # handles it: with nothing left on the clock the leader's very next
        # crossing is the flag.
        # Planned in whatever limits the stint. For a car with virtual energy
        # that is %VE against a 100% tank, whatever the car; for LMP2 and LMP3
        # it is litres against the real tank. The maths does not care which -
        # every quantity fed in is in the same unit - but the pit menu does,
        # and it is the unit that comes back out in `fill_to`.
        tyre_count, _ = self.tyre_plan()
        tyre_seconds, _ = self.tyre_time_for(tyre_count)
        snap = self._last_snapshot
        repair = snap.repair_booked if snap is not None else None
        # From here on `energy_per_lap` and the lap times are those of the race
        # still to come, which on a drying line are not today's.
        ahead = 1.0
        if est.wet and not timed:
            ahead, energy_per_lap = self._weather_ahead(
                est, my_pace, energy_per_lap)
            if ahead < 1.0:
                background.append(
                    "the track is drying - planned on dry laps" if est.drying else
                    "wet now - planned dry again half an hour from now")
        normal = self._normal_burn(est, self._last_snapshot)
        own = self._hard_burn(est, energy_per_lap, normal)
        may_come = 0
        if est.wet and not est.drying and not timed:
            may_come = math.ceil(est.time_remaining / (my_pace * ahead)
                                 * self.WET_MAY_QUICKEN - 0.25)
        # A car with virtual energy stops when its energy OR its fuel is
        # gone. Planned on the lesser, as energy: with the fuel short, the
        # laps, the stops and the burn to the flag are the fuel's.
        level = est.limit_level
        if est.limit_unit == "L" and self.estimator.fuel.level:
            level = min(level, self.estimator.fuel.level)
        reserve = cfg.reserve_energy if est.uses_energy else cfg.reserve_litres
        by = stint_limit(est)
        if by is not None:
            level = min(level, by.usable_energy)
            if by.by_fuel and by.burn_ratio > 0:
                # And the litres to keep are litres.
                reserve = max(reserve, cfg.reserve_litres / by.burn_ratio)
        settings = FuelSettings(
            fuel_per_lap=energy_per_lap,
            safe_per_lap=self._fill_burn(est, own),
            push_per_lap=own,
            safe_more_laps=max(0, may_come),
            tank_capacity=VE_FULL if est.uses_energy else est.limit_capacity,
            reserve=reserve,
            refuel_rate=est.refuel_rate,
            refuel_overhead=lane.crew,
            pit_lane_loss=lane.seconds,
            other_service_time=(
                max(cfg.other_service_time, tyre_seconds)
                + (cold_tyres(self._my_class(), tyre_count) if lane.lmu else 0.0)),
            repair_time=repair or 0.0,
            min_stop=(snap.min_stop if snap is not None and est.pit_window is not None
                      else 0.0),
            pit_exit_fraction=cfg.pit_exit_fraction,
            pit_lane_fuel=(cfg.pit_lane_energy if est.uses_energy
                           else cfg.pit_lane_litres),
            pit_loss_sigma=max(0.0, cfg.pit_loss_uncertainty if lane.known
                               or cfg.pit_loss_uncertainty <= 0 else
                               max(cfg.pit_loss_uncertainty,
                                   cfg.pit_loss_uncertainty_unknown)),
            normal_per_lap=normal,
            # On a drying line the rest is planned dry already.
            pace_drift=drift_for(est.time_remaining, est.wet and not est.drying),
        )
        me = CarTiming(lap_fraction=est.my_fraction, lap_time=my_pace * ahead,
                       laps_done=est.my_laps_completed)
        # Everybody's energy goes in at the same rate; ours is measured.
        per_percent = (est.refuel_seconds_per_percent if est.uses_energy
                       else 1.0 / DEFAULT_REFUEL_RATE)
        leader = me if timed or est.i_am_leader else opponent_timing(
            cfg, lane, per_percent, fraction=est.leader_fraction,
            pace=leader_pace * ahead if leader_pace else leader_pace,
            laps=est.leader_laps_completed,
            stops=est.leader_stops_estimated,
            uncertain=est.leader_stops_uncertain,
            margin=est.leader_stop_margin_laps, per_lap=est.leader_energy_per_lap,
            spent=est.leader_stop_spent,
            service=self._obliged_service(est, snap),
            at_least=snap.min_stop if snap is not None else 0.0,
            laps_aboard=est.leader_laps_aboard, car_class=est.leader_class)
        if (est.leader_stops_basis == "tank" and leader is not me
                and est.leader_stops_done <= 0):    # one made is one behind them
            leader = replace(leader, needless_stop=NEEDLESS_STOP)
        # Who leads at the end is only worth asking of cars whose stops are
        # known: one with no reading looks like a car that never stops.
        contest = not timed and (est.i_am_leader
                                 or est.leader_stops_basis in ("energy", "set", "obliged"))
        rivals = tuple(opponent_timing(
            cfg, lane, per_percent, fraction=c.fraction,
            pace=c.pace * ahead if c.pace else c.pace, laps=c.laps, stops=c.stops, uncertain=c.uncertain,
            margin=c.margin, per_lap=c.per_lap, spent=c.spent,
            service=self._obliged_service(est, snap),
            at_least=snap.min_stop if snap is not None else 0.0,
            laps_aboard=c.laps_aboard, car_class=c.car_class)
            for c in est.rivals) if contest else ()

        try:
            plan = self._steady_plan(
                now=est.session_elapsed,
                time_remaining=est.time_remaining,
                leader=leader, me=me, rivals=rivals, contest=contest,
                fuel_now=level, settings=settings,
                laps_before_stop=self.laps_before_stop,
                i_am_leader=est.i_am_leader, on_the_clock=timed,
                sigma_leader=est.leader_sigma, sigma_me=est.my_sigma,
                confidence=cfg.confidence, mc_runs=cfg.mc_runs,
                mc_max_laps=cfg.mc_max_laps,
                stay_out_chance=cfg.split_threshold,
                # The same draws every frame: with new ones the odds wander a
                # few points four times a second, and near the 5% limit the
                # pill, the two fills and even the stop went with them.
                seed=1,
                # A burn off part of a lap wanders by two laps of reach: a
                # later pit lap waits for a whole one.
                keep_room=math.inf if est.energy_provisional else self.STOP_ROOM,
                pit_window=None if timed else est.pit_window,
                max_save_laps=cfg.fuel_save_max_laps,
                save_cost=(cfg.fuel_save_cost if cfg.fuel_save_cost is not None
                           else SAVE_COST_SHARE * me.lap_time),
            )
            if est.pace_laps < PROVEN_LAPS < plan.laps_to_flag:
                plan = replace(plan, pace_proven=False)
            if est.laps_are_a_guess:
                # Odds off lap times nobody has driven are no odds.
                plan = replace(plan, distribution_available=False, or_laps=0)
            self._tank_did = self._tank_does(plan, est, settings)
            if self._tank_did:
                plan = replace(plan, tank_does=True)
            if (plan.pace_proven and plan.distribution_available and not timed
                    and not est.wet and not est.drying and not est.energy_provisional
                    and plan.strategy is not None):
                plan.strategy.aim_per_lap = aim_burn(
                    plan, settings, not est.leader_stops_uncertain)
            if plan.strategy is not None:
                plan.strategy.save_step = self._save_step(
                    plan, est, level, settings, lane.lmu and not timed
                    and not (by is not None and by.by_fuel))
        except ValueError as exc:
            return Readout(ok=False, status=f"cannot compute: {exc}",
                           estimate=est, snapshot=self._last_snapshot,
                           source=self.source.describe() if self.source else "",
                           warnings=base_warnings, background=background, pit_lane_text=lane.text,
                           pit_lane_known=lane.known)

        warnings = base_warnings + list(plan.notes)
        background += [n for n in plan.notes if n not in plan.alerts]
        from .render import burn_too_high, limit_warnings   # render imports us
        hot = burn_too_high(plan, est)
        warnings = limit_warnings(plan, est) + warnings
        if est.clock_expired:
            warnings.insert(0, "time is up - the lap you are on is the last"
                            if timed else
                            "race clock has run out - the flag falls on the "
                            "leader's next crossing")
        if est.clock_from == "estimated" and not est.flag_fallen:
            warnings.insert(0, "race start not seen - the plan may hold a lap "
                               "too many")
        if est.clock_ok is None:
            background.append("race clock not yet verified against wall time")
        for who, mm in (("your", est.my_pace_mismatch),
                        ("the leader's", est.leader_pace_mismatch)):
            if mm and not (timed and who != "your"):
                # Dealt with already, by using the timed one.
                background.append((
                    f"{who} reported lap time ({mm[0]:.1f}s) disagrees with "
                    f"the timed one ({mm[1]:.1f}s) - using the timed one"
                ))
        estimated = [who for who, flag in (("your", est.my_pace_estimated),
                                           ("the leader's", est.leader_pace_estimated
                                            and not timed))
                     if flag]
        if est.opening_lap_only and not (est.burn_from_earlier or est.burn_from_game):
            background.append("the lap count rests on the opening lap alone - "
                              "it firms up on the next one")
        elif (est.laps_are_a_guess or est.pace_from_earlier
              or est.burn_from_earlier or est.burn_from_game):
            background.append(
                "planned on the burn and lap times "
                + ("the game expects" if est.burn_from_game else
                   "from earlier races") + " until a lap has been driven")
        elif estimated:
            warnings.append(
                f"{' and '.join(estimated)} lap time is the game's own estimate, "
                f"not a lap anyone has turned - it firms up on the first clean one")
        what = "energy" if est.uses_energy else "fuel"
        if est.burn_from_earlier or est.burn_from_game:
            pass                            # said already
        elif est.energy_provisional:
            warnings.append(f"{what} use is a part-lap estimate - it firms up "
                            f"when you next cross the line")
        elif est.limit_samples < 2 and not cfg.manual_energy_per_lap:
            warnings.append(f"{what} use still settling - only "
                            f"{est.limit_samples} "
                            f"{'lap' if est.limit_samples == 1 else 'laps'} measured")
        if not est.refuel_measured:
            background.append(
                f"refuel rate is the {est.refuel_seconds_per_percent:.2f} "
                f"s/{'%VE' if est.uses_energy else 'L'} baseline - it refines "
                f"once a stop is seen")
        if est.uses_energy and est.ratio_source == "inferred":
            warnings.append("fuel ratio guessed from the tank size - litres are "
                            "approximate until the car reports it")
        warnings += [w for w in background if w not in warnings]
        g = getattr(plan, "strategy", None)
        if repair and g is not None and g.stops_left == 0 and not est.in_pits:
            # The plan has no stop, so the repair is not in it: say its price.
            warnings.insert(0, f"no stop needed for {what} - coming in for the "
                               f"repair costs about {lane.seconds + repair:.0f}s")
        pays = None
        # Also when the menu is set to leave the damage: it may be worth it.
        hurt = repair or (snap.repair_seconds if snap is not None else None)
        verdict, loss = "", None
        if hurt and not timed and not est.in_pits:
            from .render import repair_pays
            pays = repair_pays(plan, hurt, lane.seconds)
            verdict = self._damage.judge(pays, extra_stop=not (g and g.stops_left))
            loss = self._damage.loss
        advice = "" if timed or est.in_pits else self._tyre_advice(plan, est)
        if hot:
            # First: the one warning there is still time to do something about.
            warnings.insert(0, hot)
        return Readout(
            ok=True, status="live", estimate=est, plan=plan,
            snapshot=self._last_snapshot, split_threshold=cfg.split_threshold,
            source=self.source.describe() if self.source else "",
            warnings=warnings, background=background,
            pit_lane_text=lane.text, pit_lane_known=lane.known,
            normal_burn=settings.normal_per_lap, normal_from=self.normal_from,
            repair_pays=pays, repair_verdict=verdict, damage_loss=loss,
            tyre_advice=advice,
        )

    def close(self) -> None:
        if self.log is not None:
            self.log.close()
        if self.source is not None:
            self.source.close()
