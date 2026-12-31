"""Turns a noisy stream of telemetry snapshots into steady planning numbers.

Raw telemetry is jumpy: one lap in traffic, an out-lap, a refuel, and a naive
average is useless at the exact moment you need it.  Everything here is
median-based and throws away laps that were not representative.
"""
from __future__ import annotations

import math
import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, ClassVar, Optional

from .energy import (DEFAULT_REFUEL_RATE, VE_FULL, EnergyModel, actual_ratio,
                     MAX_SERVICE_SECONDS, STILL_METRES, RefuelRateLearner,
                     ServiceLearner, StopRecord, same_spot, MAX_STOP_GAP,
                     litre_rate, tank_seconds)
from .model import CarSnapshot, Snapshot
from .weather import LEAST_DRY_FACTOR, Sky

# A lap this much slower than the car's own median is traffic, a yellow or an
# in-lap, not pace. Ignore it when estimating how fast the car is running.
OUTLIER_FACTOR = 1.12
MIN_SIGMA = 0.35          # seconds; never claim more certainty than this
MAX_SIGMA = 12.0

# How many of the leading cars to keep an energy history for. The flag is
# shown when whoever is P1 AT THE END comes round, which need not be whoever
# is P1 now, so the front of the field is watched rather than one car.
LEADER_POOL = 5
# A car last read at this much energy or less, in %, and then at nothing has
# run dry; one that read nothing all along cannot be measured.
NEARLY_EMPTY = 2.0
# What your class burns counts from this many cars on; not the very thirstiest.
CLASS_CARS = 3
CLASS_SHARE = 0.9
# Laps of energy in hand over which the leader's burn is judged. Five, as
# asked for: enough to average out traffic and a slow lap, short enough to
# follow a driver who starts saving.
LEADER_BURN_LAPS = 5
# Laps of margin inside which "do they have to stop again?" is genuinely in
# doubt - close enough that a safety car, a lift-and-coast or a tenth of
# pace either way flips it. Outside it the answer is taken as known.
STOP_MARGIN_IN_DOUBT = 0.6
# A leader short of the flag rather saves than stops. How often one stop never
# came, by the share of their burn they had to save for it: (%, chance). The
# front five of the dry races in 700 LMU result files (25 Dec 2026), burn over
# five laps as here; both halves of the races gave the same.
SAVES_IT_HOME = ((0.0, 0.95), (2.0, 0.86), (5.0, 0.80), (7.0, 0.62), (9.0, 0.48),
                 (12.5, 0.24), (16.0, 0.0))


def saves_it_home(stops: int, margin: float, laps_aboard: float) -> float:
    """The chance that a car owing one stop never makes it.

    `margin`: laps of energy in hand at the flag, negative when short.
    Owing more than one, a leader made them all often enough (96%).
    """
    laps = laps_aboard - margin
    if stops != 1 or not -math.inf < margin < 0 or laps <= 0:
        return 0.0
    share = -100.0 * margin / laps
    for (a, p), (b, q) in zip(SAVES_IT_HOME, SAVES_IT_HOME[1:]):
        if share <= b:
            return p + (q - p) * (share - a) / (b - a)
    return 0.0


# The shortest gap between two pit visits that is a stint rather than a
# penalty or a return to the lane straight after a stop.
MIN_STINT_LAPS = 4
# Session time running backwards by more than this is a new session - lap
# numbers have restarted, and anything indexed by them is meaningless.
NEW_SESSION_REWIND = 30.0

# No lap of any track in either game is this short, in seconds.
SHORTEST_LAP = 10.0

# Classes that carry no virtual energy at all: the fuel tank is the limit,
# the pit menu asks for litres, and there is no fuel ratio in the car to read.
FUEL_ONLY_CLASSES = ("lmp2", "lmp3")


def limited_by_fuel(car_class: str, reported_ve: Optional[float],
                    tank_pct: float) -> bool:
    """Is this car's stint limited by the tank rather than by energy?

    The class decides it, because that is the question actually being asked -
    what does the pit menu want, litres or percent - and no reading answers
    that. Virtual energy missing from telemetry does NOT mean a car has none:
    shared memory serves no VE field for anybody, and a GT3 read that way has
    its VE worked out from the fuel ratio.

    The second clause catches a class name this does not recognise: a car
    reporting no energy while its tank is a third full has no energy to
    report, whatever it is called. It is `tank_pct` and not litres, because
    litres are the thing that may be missing - the API serves no tank size,
    so an LMP2 reads 0.0 litres until one is configured.
    """
    key = "".join(ch for ch in (car_class or "").lower() if ch.isalnum())
    if any(name in key for name in FUEL_ONLY_CLASSES):
        return True
    return reported_ve is not None and reported_ve <= 0.5 and tank_pct > 5.0


def lap_fraction_of(car, track_length: float, pace: Optional[float],
                    stopped: bool = False) -> float:
    """How far round the lap a car is, as a fraction of its LAP TIME.

    Time into the lap over the car's REPRESENTATIVE pace, which is what the
    race-end maths wants: `(1 - fraction) * lap_time` is then the seconds
    left before it crosses. Distance round the lap is the fallback - honest,
    but a car is not going the same speed everywhere.

    Where the game gives its own lap estimate, over THAT. Its "time into the
    lap" is no stopwatch: it is the distance round, read off one reference lap
    of that length, and the same for every car. A Hypercar's over its own 96 s
    ran 14% fast against the owner's 109 s GT3 and stood at the line for the last
    twelve seconds of every lap (Watkins Glen, 16 Dec 2026).

    Never over the car's LAST lap time. That ratio pins at 1.0 for the whole
    of any lap slower than the one before it, which reads as "about to cross
    the line" while the car still has a chunk of lap to run. It can only
    ever make a car look further round than it is, so the leader's flag is
    always predicted early and our own lap count always comes out short -
    and because the simulation starts from the same figure, it reports the
    wrong answer as a certainty. That is how a 4% call ran out of energy.

    `stopped`: the car has been in the pits this lap. With the box past the
    line the time standing still is then in its time into the lap, and it
    would look a stop further round than it is: distance, that once.
    """
    if not stopped and pace and pace > 0 and getattr(car, "time_into_lap", -1.0) >= 0:
        whole = getattr(car, "estimated_lap_time", -1.0)
        return min(max(car.time_into_lap / (whole if whole > 0 else pace),
                       0.0), 1.0)
    return car.lap_fraction(track_length)


def stops_from_energy(energy: float, per_lap: float, laps_remaining: float,
                      tank: float = 100.0) -> tuple[int, float]:
    """(refuels still needed, laps of energy in hand) for one car.

    Everything is a percentage of a full tank, so it works on virtual energy
    or on fuel against the car's own capacity without knowing which.

    The margin is what makes this worth more than a guess: positive when the
    car reaches the flag on what it is carrying, negative when it cannot,
    and near zero when the question is genuinely open. A margin is an answer
    with its own error bar attached; a stint length counted from two pit
    visits is neither, and in a sprint race there are never two to count.
    """
    if per_lap <= 0 or laps_remaining <= 0:
        return 0, float("inf")
    needed = laps_remaining * per_lap
    margin = (energy - needed) / per_lap
    if energy >= needed:
        return 0, margin
    per_stop = max(tank, per_lap)
    return int(math.ceil((needed - energy) / per_stop)), margin


# Seconds after zero before a leader's crossing is surely the flag.
FLAG_MARGIN = 3.0
# A leader the game calls finished has the flag, not a blown engine, with
# less than this left: an estimated clock can run minutes late.
NEAR_THE_END = 300.0

# What a clock that was ticking and stopped means.
PAUSED = "game paused"


@dataclass
class ClockMonitor:
    """Proves the race clock is real before it is allowed to decide anything.

    Every lap count in the app is `time remaining / lap time`, so a clock that
    is wrong doubles or halves the fuel figure while looking perfectly
    plausible. Field names differ between builds and units differ between
    endpoints, so rather than trust either, this watches the reported time
    remaining against wall time and insists it counts down at one second per
    second. It also catches the specific failure seen in the field: an elapsed
    time that reads zero while the leader has clearly done laps.
    """

    window: float = 12.0          # seconds of history to judge over
    min_span: float = 3.0         # need at least this much to say anything
    # A clock at or below this has run out. Not a fault: a timed race ends
    # when the leader next crosses the line AFTER the clock reaches zero, so
    # the last minutes of every race are run on a clock reading zero.
    expired_below: float = 1.0
    samples: deque = field(default_factory=deque)
    structural: Optional[str] = None
    # True once the clock has been seen counting down at one second per
    # second. It is what tells a clock that has run out from a clock field
    # that reads zero because it was never found: the first was ticking a
    # moment ago, the second never has.
    verified: bool = False
    _clock: Callable[[], float] = field(default=time.monotonic, repr=False)
    _basis: str = ""

    def update(self, remaining: float, elapsed: float, leader_laps: int,
               clock_scale: float = 1.0, basis: str = "") -> None:
        now = self._clock()
        # Standing still before the green, and a new reading of when that was,
        # are neither of them a fault to measure across.
        if basis == "formation" or basis != self._basis:
            self.samples.clear()
        self._basis = basis
        self.samples.append((now, remaining, clock_scale or 1.0))
        while self.samples and now - self.samples[0][0] > self.window:
            self.samples.popleft()
        if elapsed <= 0 and leader_laps > 1 and remaining > 0:
            self.structural = (
                "elapsed time reads 0 although laps have been completed - the "
                "clock field was not found, so time remaining is the whole race"
            )
        else:
            self.structural = None
        rate = self.rate
        if rate is not None and -1.35 <= rate <= -0.65:
            self.verified = True

    @property
    def expired(self) -> bool:
        """The clock has run out - which is a state, not a problem."""
        return bool(self.samples) and self.samples[-1][1] <= self.expired_below

    @property
    def rate(self) -> Optional[float]:
        """Seconds of race clock per wall second, sign included (-1 is right)."""
        if len(self.samples) < 2:
            return None
        (t0, r0, scale), (t1, r1, _s) = self.samples[0], self.samples[-1]
        if t1 - t0 < self.min_span:
            return None
        return (r1 - r0) / (t1 - t0) / (scale or 1.0)

    def verdict(self) -> tuple[Optional[bool], str]:
        """(ok, why). ok is None while there is not yet enough to judge."""
        if self.structural:
            return False, self.structural
        if self.expired:
            # A clock resting at zero looks exactly like a stopped one, and
            # for two races running it was reported as "not counting down -
            # the game is paused, or the clock field is wrong" through the
            # final laps, which is when the numbers matter most. The race is
            # not over: the leader still has a lap to finish.
            if self.verified:
                return True, ""
            return False, ("race clock reads zero and was never seen counting "
                           "down - the clock field is wrong")
        rate = self.rate
        if rate is None:
            return None, "race clock not yet verified"
        if -1.35 <= rate <= -0.65:
            return True, ""
        # Seen ticking, now flat or (the pause still in the window) slow.
        if self.verified and -0.65 < rate < 0.15:
            return False, PAUSED
        if abs(rate) < 0.15:
            return False, ("race clock is not counting down - the game is paused, "
                           "or the clock field is wrong")
        if rate < -30:
            return False, (f"race clock runs {abs(rate):.0f}x too fast - probably "
                           f"reported in milliseconds")
        if rate > 0:
            return False, "race clock is counting UP - wrong field"
        return False, f"race clock runs at {abs(rate):.2f}x real time"


# A wet line changes by the lap, so only the last few laps on it count.
WET_LAPS = 3


def recent_wet(values, wet: bool) -> list:
    return list(values)[-WET_LAPS:] if wet else list(values)


# What the race's first lap costs over a normal one, in seconds, by the place it
# ends in: (up to this place, seconds). The medians of 8,944 dry opening laps in
# 392 real LMU races (25 Dec 2026); RaceRoom's leaders and the owner's own laps
# there lost the same. The second lap is already within 0.2% of normal.
OPENING_LOSS = ((1, 5.6), (5, 7.1), (15, 9.9))
OPENING_LOSS_BEHIND = 14.8
# Never more than this share of it: on a short lap the seconds are fewer.
OPENING_LOSS_MOST = 0.15


def normal_from_opening(lap_time: float, place: int) -> float:
    """The lap time to expect of a car, from its opening lap alone.

    Planned on as it stood, a race was two or three laps short all through the
    second lap. A place not known loses the least: a pace too quick is a lap
    too many, one too slow a lap too few.
    """
    loss = next((s for to, s in OPENING_LOSS if place <= to),
                OPENING_LOSS_BEHIND)
    return lap_time - min(loss, OPENING_LOSS_MOST * lap_time)


@dataclass
class PaceTracker:
    """Recent representative lap times for one car."""

    window: int = 8
    laps: deque = field(default_factory=lambda: deque(maxlen=8))
    # Lap times measured by us, from the session clock at each crossing. This
    # does not depend on the API's lap-time field at all, so it catches that
    # field being in the wrong unit or the wrong thing entirely.
    measured: deque = field(default_factory=lambda: deque(maxlen=8))
    _last_lap_count: Optional[int] = None
    _lap_was_dirty: bool = False
    _crossing_at: Optional[float] = None
    pit_visits: list[int] = field(default_factory=list)   # lap numbers of stops
    # The reported stop count AT each of those visits, or -1 where the game
    # was not saying. A visit is only worth a stint length if we know which
    # stop it was: seeing a car pit tells us nothing about the ones we were
    # not there for.
    pit_visit_counts: list[int] = field(default_factory=list)
    # What the game says this car has completed, when it says anything
    # (-1 = never reported). Cumulative, so it counts stops made before we
    # were watching - which is the whole reason it is worth having.
    stops_reported: int = -1
    _stops_seen: Optional[int] = None
    opening_only: bool = False      # `laps` holds the race's first lap alone
    # Wet laps and dry laps apart: `laps` holds those of now, `kept` the others.
    wet: bool = False
    kept: Optional[tuple] = None
    carry: Optional[float] = None   # the pace before it turned wet or dry
    stand_in: Optional[float] = None    # that, for now, until there is a lap
    _mixed_lap: bool = False

    def __post_init__(self) -> None:
        self.laps = deque(maxlen=self.window)
        self.measured = deque(maxlen=self.window)

    def turn(self, wet: bool) -> None:
        """The line has turned wet, or dry: other laps count from here. The
        lap it happened on is neither."""
        if wet == self.wet:
            return
        self.carry = self.stand_in = self.pace
        now = self.kept or (deque(maxlen=self.window), deque(maxlen=self.window))
        self.kept = (self.laps, self.measured)
        self.laps, self.measured = now
        self.wet, self._mixed_lap, self.opening_only = wet, True, False

    @property
    def other_pace(self) -> Optional[float]:
        """The lap time in the dry when it is wet now, and the other way."""
        return statistics.median(self.kept[0]) if self.kept and self.kept[0] else None

    def update(self, car: CarSnapshot, session_elapsed: Optional[float] = None) -> None:
        # The game's own count going up is a stop, full stop - more certain
        # than catching the car in the pit lane between two polls.
        if car.stops_completed >= 0:
            self.stops_reported = car.stops_completed
            if self._stops_seen is not None and car.stops_completed > self._stops_seen:
                self._lap_was_dirty = True
                self._note_visit(car.laps_completed, car.stops_completed)
            self._stops_seen = car.stops_completed

        if car.in_pits or car.pit_state > 1:
            self._lap_was_dirty = True
            self._note_visit(car.laps_completed, self.stops_reported)

        if self._last_lap_count is None:
            self._last_lap_count = car.laps_completed
            return
        if car.laps_completed <= self._last_lap_count:
            return

        # A lap just completed.
        crossed = car.laps_completed - self._last_lap_count
        self._last_lap_count = car.laps_completed
        clean = not (self._lap_was_dirty or self._mixed_lap) and crossed == 1
        self._lap_was_dirty, self._mixed_lap = car.in_pits, False
        if clean and car.last_lap_time and car.last_lap_time > 0:
            # The opening lap, from the grid and in the pack, is seconds off
            # the pace: it stands in only until there is another. Kept, it
            # put 7 s of scatter on a car that lapped within one (Imola, 23 Dec
            # 2026).
            if self.opening_only:
                self.laps.clear()
            self.opening_only = car.laps_completed == 1 and not self.laps
            if self.opening_only:
                self.laps.append(normal_from_opening(car.last_lap_time,
                                                     car.place_overall))
            elif car.laps_completed != 1:
                self.laps.append(car.last_lap_time)
        if session_elapsed is not None and session_elapsed > 0:
            if clean and self._crossing_at is not None:
                gap = session_elapsed - self._crossing_at
                if 20.0 < gap < 1200.0:
                    self.measured.append(gap)
            self._crossing_at = session_elapsed

    def new_session(self) -> None:
        """Forget everything indexed by lap number; keep the lap times.

        Lap numbers restart with a session, so a pit visit at lap 7 of the
        attempt before a restart, set against one at lap 0 of the race,
        reads as a seven-lap stint - which is how an LMP2 leader was once
        given six more stops in a one-hour race. A lap time, though, is still
        a lap time: the pace is kept.
        """
        self._last_lap_count = None
        self._lap_was_dirty = False
        self._crossing_at = None
        self.pit_visits = []
        self.pit_visit_counts = []
        self.stops_reported = -1
        self._stops_seen = None

    def _note_visit(self, lap: int, stop_number: int) -> None:
        """Record a stop at `lap`, once, with which stop of theirs it was.

        The highest number offered for the same lap wins. Catching a car in
        the pit lane carries the count from BEFORE this stop, because the
        game has not finished counting it yet; the increment a moment later
        carries the right one. Take the later, or every stop is numbered as
        the one before it and every stint comes out a stint too long.

        Lap 0 is not a stop: it is the car leaving the garage or the grid
        before it has completed a lap, and counting it makes the first real
        stop look like the end of a stint that began in the garage.
        """
        if lap <= 0:
            return
        if self.pit_visits and self.pit_visits[-1] == lap:
            self.pit_visit_counts[-1] = max(self.pit_visit_counts[-1], stop_number)
            return
        self.pit_visits.append(lap)
        self.pit_visit_counts.append(stop_number)

    @property
    def stopped_this_lap(self) -> bool:
        return self._lap_was_dirty

    @property
    def clean_laps(self) -> list[float]:
        if not self.laps:
            return []
        laps = recent_wet(self.laps, self.wet)
        med = statistics.median(laps)
        return [t for t in laps if t <= med * OUTLIER_FACTOR]

    @property
    def reported_pace(self) -> Optional[float]:
        clean = self.clean_laps
        return statistics.median(clean) if clean else None

    @property
    def measured_pace(self) -> Optional[float]:
        if not self.measured:
            return None
        laps = recent_wet(self.measured, self.wet)
        med = statistics.median(laps)
        clean = [t for t in laps if t <= med * OUTLIER_FACTOR]
        return statistics.median(clean) if clean else None

    @property
    def pace_mismatch(self) -> Optional[tuple[float, float]]:
        """(reported, measured) when the API's lap time is not what we timed."""
        r, m = self.reported_pace, self.measured_pace
        if r is None or m is None:
            return None
        return (r, m) if abs(r - m) / m > 0.05 else None

    @property
    def pace(self) -> Optional[float]:
        """The lap time to plan with.

        The game's own lap time is the precise one, so it is preferred - but
        only while it agrees with what we timed ourselves. If the two differ,
        the API field is the suspect (wrong unit, wrong thing) and our own
        measurement wins.
        """
        reported, measured = self.reported_pace, self.measured_pace
        if reported is not None and measured is not None:
            return measured if self.pace_mismatch else reported
        if reported is None and measured is None:
            return self.stand_in
        return reported if reported is not None else measured

    @property
    def sigma(self) -> float:
        """Spread of recent laps, used to gauge how firm the prediction is."""
        clean = self.clean_laps
        if len(clean) < 3:
            return 1.5
        try:
            s = statistics.stdev(clean)
        except statistics.StatisticsError:
            return 1.5
        return min(max(s, MIN_SIGMA), MAX_SIGMA)

    @property
    def stint_laps(self) -> Optional[int]:
        """Typical laps between this car's pit stops.

        Two observed visits give the gap between them directly. One visit is
        enough when the game numbered it: a car taking its Nth stop at lap L
        has averaged L/N per stint, which folds in the stops made before we
        were watching. It has to be the stop's OWN number - a visit seen
        with no count attached says nothing about how many came before it,
        and reading one as the first turns a car joining on lap 100 into a
        hundred-lap stint. Below that there is nothing honest to say.
        """
        # A gap of a lap or three is a penalty or a second visit straight
        # after the stop - seen at Road Atlanta, a 10-15 s stationary visit
        # the lap after each real one. It is not a stint, and as one it
        # would have the car stopping every other lap to the flag. Nor is it
        # where the next stint starts: that runs from the real stop.
        stops: list[int] = []
        for lap in self.pit_visits:
            if not stops or lap - stops[-1] >= MIN_STINT_LAPS:
                stops.append(lap)
        gaps = [b - a for a, b in zip(stops, stops[1:])]
        if gaps:
            return int(statistics.median(gaps))
        if len(self.pit_visits) == 1 and self.pit_visit_counts[0] >= 1:
            average = self.pit_visits[0] / self.pit_visit_counts[0]
            return int(average) if average >= 1 else None
        return None


# LMU sends the fuel aboard as one byte: 255 steps to a full tank.
BYTE = 255


class CoarseLevel:
    """What a tank holds at the line, when the game only gives it in steps.

    An LMP2 has no virtual energy, and its fuel comes in steps of 1/255 tank:
    0.29 L of 75. Laps of a steady 2.53 L read 2.35 or 2.65, and the plan went
    back and forth with them (Watkins Glen, 26 Dec 2026). When the level drops
    a step it IS on the step, so the level at the line follows from the last
    drop and the burn of the lap before it.
    """

    ON_STEP = 0.01          # of a step: this close to one is on it
    SEEN = 4                # different levels, all on a step, before believing it

    def __init__(self) -> None:
        self.step: Optional[float] = None
        self._full: Optional[float] = None
        self._levels: set = set()
        self._drops: deque = deque(maxlen=60)      # (laps done, level)
        self._last: Optional[float] = None

    def new_session(self) -> None:
        self._drops.clear()
        self._last = None

    def see(self, level: float, full: Optional[float],
            at: Optional[float]) -> None:
        if not full or full <= 0:
            self.step = None
            return
        if full != self._full:
            self._full, self.step = full, None
            self._levels.clear()
            self.new_session()
        steps = level / full * BYTE
        if abs(steps - round(steps)) > self.ON_STEP:
            self._levels.clear()
            self.step = None
        elif self.step is None:
            self._levels.add(round(steps))
            if len(self._levels) >= self.SEEN:
                self.step = full / BYTE
        half = full / BYTE / 2
        if self._last is not None and at is not None:
            if level > self._last + half:
                self._drops.clear()                # refuelled
            elif level < self._last - half:
                self._drops.append((at, level))
        self._last = level

    def at_line(self, level: float, line: float) -> float:
        """`level` as read just after crossing the line `line` laps in."""
        if self.step is None or not self._drops:
            return level
        at, low = self._drops[-1]
        lap = [d for d in self._drops if 0.5 <= at - d[0] <= 1.05]
        if not lap or low != level:
            return level
        rate = (lap[0][1] - low) / (at - lap[0][0])
        return low - max(-self.step, min(self.step, rate * (line - at)))

    def between(self, level: float, at: float) -> float:
        """`level` with what went since the last step: it reads up to a step
        too high, which is nearly half of the reserve."""
        if self.step is None or not self._drops or self._drops[-1][1] != level:
            return level
        since, low = self._drops[-1]
        first = next(d for d in self._drops if since - d[0] <= 1.05)
        if since - first[0] < 0.25:
            return level
        rate = (first[1] - low) / (since - first[0])
        return low - max(0.0, min(self.step, rate * (at - since)))


@dataclass
class ConsumptionTracker:
    """Consumption per lap, measured at your own start/finish crossings.

    Unit-agnostic on purpose: one instance tracks % of virtual energy, another
    tracks litres, and neither needs to know which it is holding.
    """

    window: int = 6
    burns: deque = field(default_factory=lambda: deque(maxlen=6))
    _last_lap_count: Optional[int] = None
    _fuel_at_crossing: Optional[float] = None
    _latest_level: Optional[float] = None
    _dirty_lap: bool = False
    last_stint_start: Optional[float] = None
    # The lap just completed, alone - what the burn gauge marks against the
    # target. None after a lap that visited the pits or was not measured:
    # an in-lap is not a lap you can drive better.
    last_burn: Optional[float] = None
    # The last three clean laps of THIS stint (a pit visit empties it): what
    # the "burn too high to finish" warning is judged on. Quicker to react
    # than the six-lap median the plan uses, and steadier than one lap. All six
    # of a level that comes in steps: off three, a steady 2.38 L read 2.30 to
    # 2.43 (Watkins Glen, 26 Dec 2026).
    recent: deque = field(default_factory=lambda: deque(maxlen=6))
    RECENT: ClassVar[int] = 3
    # Wet and dry apart, as `PaceTracker` has them.
    wet: bool = False
    kept: Optional[deque] = None
    stand_in: Optional[float] = None
    _mixed_lap: bool = False
    # The most `HARD_LAPS` laps in a row have cost this session, wet or dry:
    # what you can burn again after a stop. One lap alone is noise.
    HARD_LAPS: ClassVar[int] = 5
    run: deque = field(default_factory=lambda: deque(maxlen=5))
    # Over this many times the usual burn, a lap says nothing of how hard a car
    # can be driven. Two or more LMP2s once read double for a lap that the
    # result file has as normal, and the last fill was 7 L too big for the rest
    # of the race (Watkins Glen, 26 Dec 2026). Pushing adds 13%.
    MISREAD: ClassVar[float] = 1.5
    hardest: Optional[float] = None
    coarse: CoarseLevel = field(default_factory=CoarseLevel)

    # How far into a lap before a part-lap reading is worth anything. Early in
    # a lap the figure swings wildly with a single corner.
    MIN_FRACTION_FOR_PROVISIONAL: ClassVar[float] = 0.35
    # Further than this from the median, on top of a step, is no normal lap.
    ODD_LAP: ClassVar[float] = 0.08

    def __post_init__(self) -> None:
        self.burns = deque(maxlen=self.window)

    def new_session(self) -> None:
        """Forget the last crossing; keep the burns.

        Otherwise the counter restarting at 0 stalls measurement until it
        passes the old session's last lap - and the first "lap" after that
        spans both sessions, practice's final level against a race lap.
        """
        self._last_lap_count = None
        self._fuel_at_crossing = None
        self._dirty_lap = False
        self.last_burn = self.hardest = None
        self.recent.clear()
        self.run.clear()
        self.coarse.new_session()

    def turn(self, wet: bool) -> None:
        if wet == self.wet:
            return
        self.stand_in = self.per_lap
        self.burns, self.kept = self.kept or deque(maxlen=self.window), self.burns
        self.recent.clear()
        self.wet, self._mixed_lap = wet, True

    @property
    def other_burn(self) -> Optional[float]:
        """A lap in the dry when it is wet now, and the other way."""
        return self._typical(list(self.kept)) if self.kept else None

    def _typical(self, burns: list) -> float:
        """A normal lap: the median, which an odd lap does not move.

        Of coarse readings it is one step or the next, up to 9% out over six
        laps, where the average is within 1% as a rule. So then the average,
        without the odd laps the median was there for.
        """
        middle = statistics.median(burns)
        if self.coarse.step is None:
            return middle
        near = self.ODD_LAP * middle + self.coarse.step
        usual = [b for b in burns if abs(b - middle) <= near]
        return statistics.mean(usual) if usual else middle

    @property
    def hard_lap(self) -> Optional[float]:
        """The hardest of the recent laps, without the odd ones: what the
        game's fuel page counts its laps with (`strategy.save_step`)."""
        usual = self.per_lap
        if not usual or not self.burns:
            return usual
        if self.coarse.step is not None:
            # One lap is up to a step out. Measured in an LMP2: 1.02 to 1.05.
            return 1.03 * usual
        return min(max(self.burns), usual * (1.0 + self.ODD_LAP))

    @property
    def recent_burn(self) -> Optional[tuple[float, int]]:
        """(average, laps) over the last clean laps of this stint."""
        if not self.recent:
            return None
        laps = list(self.recent)[-(self.RECENT if self.coarse.step is None
                                   else self.window):]
        return sum(laps) / len(laps), len(laps)

    def update(self, car: CarSnapshot, level: float,
               full: Optional[float] = None,
               fraction: Optional[float] = None) -> None:
        """`full`: what a full tank reads, in the unit of `level`; `fraction`:
        how far round the lap. Both only serve a level that comes in steps."""
        self._latest_level = level
        self.coarse.see(level, full, None if fraction is None
                        else car.laps_completed + fraction)
        if fraction is not None:
            self._latest_level = self.coarse.between(
                level, car.laps_completed + fraction)
        if car.in_pits:
            self._dirty_lap = True
            self.recent.clear()         # a new stint starts from nothing
        if self._last_lap_count is None:
            # We joined partway round a lap; that lap is not a measurement.
            self._last_lap_count = car.laps_completed
            return
        if car.laps_completed <= self._last_lap_count:
            return

        crossed_one = car.laps_completed - self._last_lap_count == 1
        if not car.in_pits:
            level = self.coarse.at_line(level, car.laps_completed)
        self.last_burn = None
        if crossed_one and self._fuel_at_crossing is not None:
            burn = self._fuel_at_crossing - level
            # A rise means a refuel; an absurd drop means bad data.
            if 0.05 < burn < 60.0 and not car.in_pits and not self._mixed_lap:
                # A misread, not a hard lap: see `MISREAD`.
                if (len(self.burns) < 3 or burn <= self.MISREAD * max(
                        statistics.median(self.burns), self.hardest or 0.0)):
                    self.run.append(burn)
                self.burns.append(burn)
                if self.hardest is None and len(self.run) == self.HARD_LAPS:
                    # The first laps had nothing to be judged by. In that class
                    # two were read as one, and 3.18 L stood all race for 2.6.
                    most = self.MISREAD * statistics.median(self.run)
                    if max(self.run) > most:
                        good = [b for b in self.run if b <= most]
                        self.run.clear()
                        self.run.extend(good)
                if len(self.run) == self.HARD_LAPS:
                    self.hardest = max(self.hardest or 0.0,
                                       statistics.mean(self.run))
                if not self._dirty_lap:
                    self.last_burn = burn
                    self.recent.append(burn)
        self._last_lap_count = car.laps_completed
        self._mixed_lap = False
        # The first crossing only establishes the baseline.
        self._fuel_at_crossing = level
        self._dirty_lap = car.in_pits

    @property
    def per_lap(self) -> Optional[float]:
        if not self.burns:
            return self.stand_in
        return self._typical(recent_wet(self.burns, self.wet))

    def provisional(self, lap_fraction: float) -> Optional[float]:
        """A first estimate from the lap currently in progress.

        Waiting for two crossings means two full laps before the app says
        anything - eight minutes at la Sarthe, which is a long time to be
        blind after taking over a stint. Once the baseline is set, the lap
        being driven right now gives a usable figure partway round.

        Only offered until a real full-lap measurement exists, and never
        across a lap that visited the pits.
        """
        if self.burns or self._dirty_lap:
            return None
        if self._fuel_at_crossing is None or self._latest_level is None:
            return None
        if lap_fraction < self.MIN_FRACTION_FOR_PROVISIONAL:
            return None
        used = self._fuel_at_crossing - self._latest_level
        if used <= 0:
            return None
        estimate = used / lap_fraction
        return estimate if 0.05 < estimate < 60.0 else None

    @property
    def level(self) -> Optional[float]:
        """What is aboard now, worked out between the steps of a coarse one."""
        return self._latest_level

    @property
    def samples(self) -> int:
        return len(self.burns)


def estimate_remaining_stops(laps_remaining: int, laps_since_last_stop: int,
                             stint_laps: Optional[int]) -> int:
    """How many more times a car must stop, from its observed stint length."""
    if not stint_laps or stint_laps <= 0 or laps_remaining <= 0:
        return 0
    laps_to_next = max(0, stint_laps - laps_since_last_stop)
    if laps_to_next >= laps_remaining:
        return 0
    return 1 + max(0, (laps_remaining - laps_to_next - 1) // stint_laps)


# The share of a tank the leader's whole run may take and still be called a
# run without a stop: their burn is not yours to the drop.
ONE_TANK = 0.85
# With an obligatory stop: how many cars that made it, and how many that did not,
# are asked who leads at the end.
OBLIGED_POOL = 3


@dataclass(frozen=True)
class Rival:
    """A car behind the leader that may have the lead when the flag falls."""

    name: str
    car_class: str
    laps: int
    fraction: float
    pace: float
    energy: float
    per_lap: float
    stops: int
    margin: float             # laps of energy in hand at the flag
    spent: float = 0.0        # seconds already lost in the stop being made

    @property
    def laps_aboard(self) -> float:
        return self.energy / self.per_lap if self.per_lap else 0.0

    @property
    def uncertain(self) -> bool:
        return (abs(self.margin) < STOP_MARGIN_IN_DOUBT
                or saves_it_home(self.stops, self.margin, self.laps_aboard) > 0)


@dataclass
class Estimate:
    """Steady planning inputs derived from the live stream."""

    ok: bool = False
    reason: str = ""
    session_elapsed: float = 0.0
    time_remaining: float = 0.0
    track_length: float = 0.0
    # Virtual energy is what limits the stint; litres are the readout.
    energy: float = 0.0                   # % remaining
    energy_per_lap: Optional[float] = None
    energy_samples: int = 0
    energy_provisional: bool = False   # a part-lap estimate, not a full lap
    # The burn is from earlier races here, until a lap has been measured.
    burn_from_earlier: bool = False
    # ...or what the game expects it to be, at a track you never raced.
    burn_from_game: bool = False
    # The burn as measured, when `*_per_lap` has an earlier one mixed in.
    burn_measured: Optional[float] = None
    # The lap count rests on lap times nobody has driven yet.
    laps_are_a_guess: bool = False
    opening_lap_only: bool = False
    # Which of the two paces has nothing but the opening lap behind it.
    my_pace_opening: bool = False
    leader_pace_opening: bool = False
    # Lap times from earlier races here stand in for either.
    pace_from_earlier: bool = False
    # The driving line is wet; it is drying; it is a shower in a dry race; and
    # a dry lap over a wet one, None when not known (`weather`).
    wet: bool = False
    drying: bool = False
    shower: bool = False
    dry_factor: Optional[float] = None
    # Laps both your pace and the leader's rest on, the fewer of the two.
    pace_laps: int = 0
    # Your place in your class, how many cars that has, and the field.
    my_class_place: int = 0
    class_size: int = 0
    field_size: int = 0
    classes: int = 1
    # The pit menu wants the litres to ADD (RaceRoom), not the level.
    menu_adds: bool = False
    # Seconds until the pit window opens and closes, while an obligatory stop
    # is still to be made.
    pit_window: Optional[tuple[float, float]] = None
    # What actually limits this car's stint, and in what unit everything is
    # therefore planned. Hypercar and LMGT3 run to virtual energy; LMP2 and
    # LMP3 have none, and the fuel tank is the limit - so for those the whole
    # calculation is in litres and there is no ratio in it anywhere. Decided
    # from the data (does the game report VE for us?) rather than the class
    # name, so a build that stops reporting it still plans correctly.
    # "%VE", "L", or "% tank" - the last for a fuel car whose tank size
    # nobody has told us, where how full it is answers the same question.
    limit_unit: str = "%VE"
    limit_capacity: float = VE_FULL       # a full tank in that unit, 0 unknown
    limit_capacity_from: str = ""         # "car", a class name, or "config"
    # (was, now) if the tank changed size mid-race, which it cannot really do
    capacity_changed: Optional[tuple] = None
    # How full the tank is, 0-100, whatever the car. The one reading every
    # source and every class can give.
    tank_pct: float = 0.0
    tank_pct_per_lap: Optional[float] = None
    tank_pct_samples: int = 0
    # The last lap alone, per unit; None after a pit lap.
    energy_last_lap: Optional[float] = None
    fuel_last_lap: Optional[float] = None
    tank_pct_last_lap: Optional[float] = None
    # (average, laps) over the last three clean laps of this stint, per unit.
    energy_recent: Optional[tuple] = None
    fuel_recent: Optional[tuple] = None
    tank_pct_recent: Optional[tuple] = None
    # Litres the car actually carries and burns per 1% VE ("api": litres
    # over VE aboard, as the game reports them; "burn": measured lap by lap;
    # "menu": the pit menu's setting, the last resort), and the menu's own
    # figure for comparison. See `energy.actual_ratio`.
    burn_ratio: Optional[float] = None
    burn_ratio_source: str = "unset"
    menu_ratio: Optional[float] = None

    @property
    def uses_energy(self) -> bool:
        return self.limit_unit == "%VE"

    @property
    def limit_level(self) -> float:
        """What is aboard now, in the unit the stint is limited by."""
        if self.limit_unit == "%VE":
            return self.energy
        return self.fuel if self.limit_unit == "L" else self.tank_pct

    @property
    def limit_per_lap(self) -> Optional[float]:
        if self.limit_unit == "%VE":
            return self.energy_per_lap
        return self.fuel_per_lap if self.limit_unit == "L" else self.tank_pct_per_lap

    @property
    def limit_last_lap(self) -> Optional[float]:
        if self.limit_unit == "%VE":
            return self.energy_last_lap
        return self.fuel_last_lap if self.limit_unit == "L" else self.tank_pct_last_lap

    @property
    def limit_recent(self) -> Optional[tuple]:
        if self.limit_unit == "%VE":
            return self.energy_recent
        return self.fuel_recent if self.limit_unit == "L" else self.tank_pct_recent

    @property
    def limit_samples(self) -> int:
        if self.limit_unit == "%VE":
            return self.energy_samples
        return self.fuel_samples if self.limit_unit == "L" else self.tank_pct_samples
    fuel: float = 0.0
    fuel_reported: bool = False        # measured by the game, not derived
    fuel_capacity: float = 0.0
    fuel_per_lap: Optional[float] = None
    fuel_samples: int = 0
    fuel_ratio: Optional[float] = None
    class_burn: float = 0.0         # % of a tank a lap, 0.0 unknown (race log)
    ratio_source: str = "unset"
    ratio_disagreement: Optional[tuple] = None
    ratio_stale: bool = False
    refuel_rate: float = 2.5              # %VE per second
    refuel_seconds_per_percent: float = 0.40
    refuel_observed: Optional[float] = None   # what your stops alone showed
    refuel_measured: bool = False
    # Stationary time of your stops held by tyres or other service, measured
    # from the ones you have made; None until one has been seen.
    service_measured: Optional[float] = None
    service_samples: int = 0
    last_stop: Optional[StopRecord] = None
    refuel_stops_seen: int = 0
    clock_ok: Optional[bool] = None      # None = not yet verified
    clock_problem: str = ""
    clock_expired: bool = False          # run out; the flag is on its way
    flag_fallen: bool = False            # the leader has taken it
    finished: bool = False               # and so have you
    clock_from: str = ""                 # `sources.raceclock`: the green's source
    clock_raw: dict = field(default_factory=dict)    # the game's own fields
    my_pace_mismatch: Optional[tuple] = None
    leader_pace_mismatch: Optional[tuple] = None
    my_pace: Optional[float] = None
    # True when a pace is the game's own estimate rather than a lap anyone
    # has actually turned. Shown with a "~", like a provisional energy
    # figure, and replaced the moment a clean lap is timed.
    my_pace_estimated: bool = False
    leader_pace_estimated: bool = False
    my_sigma: float = 1.5
    my_fraction: float = 0.0
    my_laps_completed: int = 0
    leader_pace: Optional[float] = None
    leader_sigma: float = 1.5
    leader_fraction: float = 0.0
    leader_name: str = ""
    leader_class: str = ""
    leader_laps_completed: int = 0
    leader_stint_laps: Optional[int] = None
    leader_stops_done: int = -1        # what the game says they have made
    my_stops_done: int = -1
    leader_stops_estimated: int = 0
    # Where the stop count came from: "set" (config or hotkey), "energy"
    # (their own tank, measured), "stints" (their observed stint length), or
    # "guess" - nothing to go on, in which case the odds treat one more stop
    # as a coin flip.
    leader_stops_basis: str = "guess"
    leader_stop_spent: float = 0.0     # seconds lost in the stop being made
    leader_laps_since_stop: int = 0
    # What the leader is carrying and using, when the game reports it, and
    # how many laps of energy they have in hand at the flag: positive means
    # they get there on this tank, negative means they cannot.
    leader_energy: Optional[float] = None
    leader_energy_per_lap: Optional[float] = None
    leader_energy_laps: int = 0            # laps it was measured over
    leader_stop_margin_laps: float = 0.0
    i_am_leader: bool = False
    # The rest of the front of the field, those whose energy is measured.
    rivals: list[Rival] = field(default_factory=list)

    @property
    def leader_laps_aboard(self) -> float:
        return ((self.leader_energy or 0.0) / self.leader_energy_per_lap
                if self.leader_energy_per_lap else 0.0)

    @property
    def leader_stops_uncertain(self) -> bool:
        """Should the odds carry one more stop for the leader as a coin flip?

        Only when the answer is genuinely open. A measured margin settles it
        unless it is close to the boundary, which is the whole point of
        measuring: a blanket coin flip on every race made RISKY unofferable.
        """
        if self.i_am_leader or self.leader_stops_basis == "set":
            return False
        if self.leader_stops_basis == "energy":
            return (abs(self.leader_stop_margin_laps) < STOP_MARGIN_IN_DOUBT
                    or saves_it_home(self.leader_stops_estimated,
                                     self.leader_stop_margin_laps,
                                     self.leader_laps_aboard) > 0)
        return self.leader_stops_basis == "guess"
    in_pits: bool = False
    my_place: int = 0
    my_class: str = ""


# A lane loss outside this is not a lane: a spin on the in-lap, a car
# parked in the box for repairs, or a crossing missed altogether.
LANE_LOSS_MIN, LANE_LOSS_MAX = 5.0, 90.0
# Seconds the drive from the line to the pit entry may run over the same
# distance at your pace before the in-lap is taken as not representative -
# a pause, a spin, setting up the stop at walking pace. Braking for the
# entry costs a few seconds and is part of the lane; ten is well past that.
SLOW_INLAP_SECONDS = 10.0


def far_apart(a: float, b: float, seconds: float, pace: Optional[float]) -> bool:
    """Whether two places on the lap, as fractions, are further apart than any
    car drives in that time: put in the garage, not driven to the pits. The
    short way round, as the lap count and the fraction do not turn as one."""
    gone = abs(a - b) % 1.0
    return min(gone, 1.0 - gone) > 3.0 * max(0.0, seconds) / (pace or 60.0) + 0.03


@dataclass
class LaneLossLearner:
    """What the pit lane costs at this track, measured from your own stops.

    From the crossing before the stop to the first one after it, against the
    same number of laps at your pace, less the time spent standing still:
    what is left is the lane - the drive in, the speed limit, the drive out.

    The table works it out from the lane's length, and at a track it does
    not know there is only the config's 45 s. Watkins Glen cost 29 and 30 s
    at both stops: every stop was being charged a quarter of a lap too much.

    It is timed crossing to crossing, not pit entry to exit, so the braking
    into the lane and the run back up to speed are counted too - and it
    works the same whether the line is before the box (Watkins Glen, where
    you cross it in the lane) or after the lane exit.

    Unless the in-lap itself was slow: the drive from the line to the pit
    entry more than SLOW_INLAP_SECONDS over its distance at your pace. Then
    the clock starts at the pit entry instead, against the pace for the
    distance left to the line - the braking before the entry is lost, a
    second or two, but not the stop. Silverstone, 14 Dec 2026: an in-lap a
    minute and a half slow made a 116 s "lane", thrown out, and nothing was
    learned.

    `last_attempt` says what the last stop came to and why it was or was
    not kept - for the race log, so a stop not learned can be explained.
    """

    samples: list = field(default_factory=list)
    last_attempt: Optional[dict] = None
    _last_lap: Optional[int] = None
    _cross: Optional[tuple] = None        # (time, lap) of the last crossing
    _visit: Optional[dict] = None
    _seen: Optional[tuple] = None         # (time, fraction) of the last frame

    def new_session(self) -> None:
        self._last_lap = self._cross = self._visit = self._seen = None

    def garage(self) -> None:
        """Not a stop but a trip to the garage. At Le Mans one in practice was
        timed as a lane of 21 s, for 42, and the race planned with it (30 Dec
        2026): the game puts you there from anywhere on the lap."""
        if self._visit is not None and not self._visit["void"]:
            self._visit["void"] = "the garage, not a stop"

    def held(self) -> None:
        """Waiting out a minimum stop on the way out says nothing of the lane."""
        if self._visit is not None and not self._visit["void"]:
            self._visit["void"] = "the race sets a minimum stop"

    def update(self, t: float, lap: int, fraction: float, metres: float,
               in_pits: bool, pace: Optional[float]) -> None:
        if self._last_lap is not None and lap < self._last_lap:
            self.new_session()
        if self._last_lap is not None and lap > self._last_lap:
            # Back-dated to the line by how far past it this frame is - not
            # in the lane, where the car is crawling and the fraction says
            # nothing about seconds.
            at = t - (fraction * pace if pace and not in_pits else 0.0)
            v = self._visit
            if v is not None and v["out"]:
                self._finish(v, lap, at, pace)
                self._visit = None
            self._cross = (at, lap)
        self._last_lap = lap
        seen, self._seen = self._seen, (t, fraction)

        if in_pits:
            if self._visit is None:
                # No line crossed yet - the app started mid-lap - leaves
                # nothing to time from. The visit is still followed to its
                # end, void, or a line crossed in the lane would be taken
                # for the start of it.
                t0, lap0 = self._cross if self._cross else (t, lap)
                self._visit = {"t0": t0, "lap0": lap0, "still": 0.0,
                               "from": None, "at": 0.0, "prev": None, "out": False,
                               "gap": 0.0,
                               "void": ("no line crossed before the stop"
                                        if self._cross is None else None),
                               "entry": (t, lap, fraction)}
                if seen is not None and far_apart(seen[1], fraction,
                                                  t - seen[0], pace):
                    self.garage()
            v = self._visit
            if v["out"]:
                # In again before the line: a penalty on the way out, or the
                # garage. Neither leaves a stop worth timing - and neither is
                # a fresh stop to time from the crossing before the first.
                v["out"] = False
                v["void"] = "back in the pits before the line"
            if v["void"]:
                return
            prev = v["prev"]
            if prev is not None:
                if v["from"] is not None and same_spot(metres, v["at"]):
                    v["still"] = max(v["still"], t - v["from"])
                elif lap == prev[1] and abs(metres - prev[2]) < STILL_METRES:
                    v["from"], v["at"] = prev[0], metres
                    v["still"] = max(v["still"], t - prev[0])
                else:
                    if v["from"] is not None:
                        v["gap"] = t - prev[0]      # it left in between
                    v["from"] = None
            v["prev"] = (t, lap, metres)
        elif self._visit is not None:
            self._visit["out"] = True

    def _finish(self, v: dict, lap: int, at: float,
                pace: Optional[float]) -> None:
        """Time the stop just completed at the line, keep it if it is a lane."""
        n = lap - v["lap0"]
        note: dict = {"still": round(v["still"], 1)}
        self.last_attempt = note
        if v["void"]:
            note.update(kept=False, why=v["void"])
            return
        if not pace:
            note.update(kept=False, why="no lap time yet")
            return
        if not 1 <= n <= 2:
            note.update(kept=False, why=f"{n} laps from line to line")
            return
        if v["still"] > MAX_SERVICE_SECONDS:
            note.update(kept=False, why="stood too long - a repair")
            return
        if v["gap"] > MAX_STOP_GAP:
            note.update(kept=False, why=f"{v['gap']:.1f}s without a reading")
            return
        loss = (at - v["t0"]) - n * pace - v["still"]
        note.update(lane=round(loss, 1), timed="line")
        # How far the in-lap went before the entry, in laps, and how long
        # that took against the same distance at your pace.
        t_in, lap_in, frac_in = v["entry"]
        gone = (lap_in - v["lap0"]) + frac_in
        late = (t_in - v["t0"]) - gone * pace
        if 0.0 < gone < n and late > SLOW_INLAP_SECONDS:
            loss = (at - t_in) - (n - gone) * pace - v["still"]
            note.update(lane=round(loss, 1), timed="entry",
                        inlap_slow=round(late, 1))
        if LANE_LOSS_MIN <= loss <= LANE_LOSS_MAX:
            self.samples.append(loss)
            note.update(kept=True, why="")
        else:
            note.update(kept=False, why=f"outside {LANE_LOSS_MIN:.0f}-"
                                        f"{LANE_LOSS_MAX:.0f}s")


class Estimator:
    """Feed it snapshots; ask it for an `Estimate`."""

    def __init__(self, default_refuel_rate: float = DEFAULT_REFUEL_RATE,
                 default_litre_rate: Optional[float] = None) -> None:
        self._rates = (default_refuel_rate, default_litre_rate)
        self.pace: dict[int, PaceTracker] = {}
        # One per car at the front of the field, so the leader's burn is
        # known before they have ever pitted in front of us.
        self.car_energy: dict[int, ConsumptionTracker] = {}
        # The others in your class, for what the last fill allows a lap.
        self.class_energy: dict[int, ConsumptionTracker] = {}
        self.energy = ConsumptionTracker()
        # How full our own tank is, as a percentage. Every source and every
        # class can give this, which is what makes it the fallback when a
        # car has no virtual energy and nobody has said how big its tank is.
        self.tank = ConsumptionTracker()
        self.fuel = ConsumptionTracker()
        self.model = EnergyModel()
        self.refuel = RefuelRateLearner(default_rate=default_refuel_rate)
        self.service = ServiceLearner()
        self.lane = LaneLossLearner()
        self._stop_served = False           # the obligatory stop, once made
        self._stop_watched = False          # ...or seen not to be made yet
        self._axles: set[str] = set()       # tyres changed at the stop under way
        self.clock = ClockMonitor()
        self.sky = Sky()
        # Your dry lap here from an earlier race, set by the engine: what a
        # drying line goes back to when this race has had no dry lap.
        self.dry_pace_known: Optional[float] = None
        self._laps_at_zero: dict[int, int] = {}
        self._zero_at: Optional[float] = None
        self.flag_fallen = False
        self.finished = False
        self._my_laps_at_flag: Optional[int] = None
        # Per car, as it was before it turned into the pits: (time, laps
        # round, what it owed).
        self._before_pits: dict[int, tuple] = {}
        self._last_energy: dict[int, float] = {}      # slot -> last % above nought
        self.last: Optional[Snapshot] = None
        self._ve: Optional[float] = None
        # None until the first frame says which it is; then it stays put, so
        # one dropped VE reading cannot flip the whole plan into litres.
        self._litres_only: Optional[bool] = None
        self._litre_rate = default_litre_rate
        # The last tank size the car reported, to notice it changing, and the
        # first change seen once the race is under way, which is kept.
        self._capacity_seen: Optional[float] = None
        self._capacity_changed: Optional[tuple] = None

    def start_over(self) -> None:
        """Another class of car, or another track: nothing measured holds.

        What a car's stint is limited in is settled once, and stayed that of
        the car before: an LMP2 driven after a GT3 was planned in %VE, on the
        GT3's burn, with a fill of 5 where 41 L was needed (27 Dec 2026).
        """
        clock = self.clock._clock
        self.__init__(*self._rates)
        self.clock._clock = clock

    def _tracker(self, slot: int) -> PaceTracker:
        if slot not in self.pace:
            self.pace[slot] = PaceTracker(wet=self.sky.wet)
        return self.pace[slot]

    @staticmethod
    def _per_car_estimates(cars) -> bool:
        """Is the game's lap estimate per car, or one figure for everybody?

        Checked rather than assumed. On the grid this was written against
        every car reported the same 141.4s - which happened to be the
        PLAYER'S pace, not the Hypercar leader's 124s. Handing the leader a
        GT3 lap time would move their flag by a minute over a stint, so a
        single shared value is only ever used for our own car.
        """
        seen = {round(c.estimated_lap_time, 2) for c in cars
                if c.estimated_lap_time and c.estimated_lap_time > 0}
        return len(seen) > 1

    def _burn(self, slot: int) -> ConsumptionTracker:
        if slot not in self.car_energy:
            self.car_energy[slot] = ConsumptionTracker(
                window=LEADER_BURN_LAPS, wet=self.sky.wet)
        return self.car_energy[slot]

    def class_burn(self) -> float:
        """The hardest five laps of the thirstiest tenth of your class, in % of
        a tank (or of virtual energy) a lap; 0.0 with fewer than three known."""
        known = sorted(t.hardest for t in self.class_energy.values() if t.hardest)
        if len(known) < CLASS_CARS:
            return 0.0
        return known[min(len(known) - 1, int(CLASS_SHARE * len(known)))]

    def _new_session(self) -> None:
        """Lap numbers have restarted: drop what was indexed by them.

        Deliberately not a fresh Estimator. Lap times, burn per lap and the
        refuel rate measured in practice are still true of this car in the
        race, and they are what lets the first race lap already show a plan.
        """
        for tracker in self.pace.values():
            tracker.new_session()
        self.car_energy.clear()
        self.class_energy.clear()
        self._before_pits.clear()
        self._last_energy.clear()
        for tracker in (self.energy, self.tank, self.fuel):
            tracker.new_session()
        self.sky.new_session()
        self.refuel.new_session()
        self.service.new_session()
        self.lane.new_session()
        self._stop_served = self._stop_watched = False
        self._axles.clear()

    @property
    def obligatory_tyres(self) -> Optional[int]:
        snap = self.last
        if snap is None or snap.pit_window is None or self._stop_served:
            return None
        return snap.stop_tyres or 2

    def _note_obligatory_stop(self, snap: Snapshot) -> None:
        """Has the stop been made that the race obliges you to?

        The game's word, or a stop seen inside the window with the tyres it
        asks for: fuel alone did not count at Zandvoort (23 Dec 2026), where
        the car went from P23 to last once the flag had fallen. Two tyres
        when the number is not said. Started after a stop, with the game
        silent, that stop is taken to have counted.
        """
        me = snap.player
        if me is None or snap.pit_window is None:
            return
        if not me.in_pits:
            self._axles.clear()
        elif snap.pit_window[0] <= 0 <= snap.pit_window[1]:
            self._axles.update(snap.axles_in_hand)
        if (snap.stop_served or 2 * len(self._axles) >= (snap.stop_tyres or 2)
                or (snap.stop_served is None and not self._stop_watched
                    and me.stops_completed > 0)):
            self._stop_served = True
        self._stop_watched = True

    def update(self, snap: Snapshot) -> None:
        # The session clock running backwards, and nothing less: a lap count
        # that dips for one glitched frame must not wipe a race's history.
        previous = self.last
        if (previous is not None and
                snap.session_elapsed + NEW_SESSION_REWIND < previous.session_elapsed):
            self._new_session()
        self.last = snap
        if self.sky.update(snap.session_elapsed, snap.wetness, snap.raining):
            for tracker in (*self.pace.values(), *self.car_energy.values(),
                            *self.class_energy.values(),
                            self.energy, self.tank, self.fuel):
                tracker.turn(self.sky.wet)
        self._note_obligatory_stop(snap)
        me = snap.player
        for car in snap.cars:
            # A reading of exactly nothing is no reading. The REST API gives
            # an LMP2 a veFraction of 0.0 and, for other cars, often no fuel
            # fraction to fall back on - and a leader "on 0.0%" for a whole
            # race is a car nobody can measure, not one about to run dry.
            # Unless it had next to nothing just before: that car IS dry. The
            # leader at Le Mans read 0 for the last tenth of a lap to its stop
            # and was taken for one that need not stop (31 Dec 2026).
            dry = False
            if car.energy_pct is not None and car.energy_pct <= 0.0:
                before = self._last_energy.get(car.slot_id, 100.0)
                dry = before <= NEARLY_EMPTY
                car.energy_pct = before if dry else None
            elif car.energy_pct is not None:
                self._last_energy[car.slot_id] = car.energy_pct
            # Nor is a lap of a second a lap: planned with, it is thousands
            # of stops for that car and a dash that hangs (27 Dec 2026).
            for name in ("last_lap_time", "best_lap_time", "estimated_lap_time"):
                if not (getattr(car, name) or 0.0) >= SHORTEST_LAP:
                    setattr(car, name, -1.0)
            self._tracker(car.slot_id).update(car, snap.session_elapsed)
            # Only the front of the field: one of them will be shown the
            # flag, and tracking a whole grid buys nothing.
            # A level that is held, not read, measures no burn.
            if (car.energy_pct is not None and not dry
                    and 0 < car.place_overall <= LEADER_POOL):
                self._burn(car.slot_id).update(car, car.energy_pct, 100.0)
            if (car.energy_pct is not None and not dry
                    and not car.is_player and me is not None
                    and car.car_class and car.car_class == me.car_class):
                self.class_energy.setdefault(
                    car.slot_id, ConsumptionTracker(wet=self.sky.wet)
                ).update(car, car.energy_pct, 100.0)
        self._stand_ins(snap)
        leader = snap.leader
        self.clock.update(
            snap.session_time_remaining, snap.session_elapsed,
            leader.laps_completed if leader else 0, snap.clock_scale,
            basis=snap.clock_from,
        )
        self._watch_the_flag(snap)
        me = snap.player
        if me is None:
            return
        self._watch_my_finish(snap, me)

        # Re-read the ratio every frame: it belongs to the car and can change
        # between stints, so it is tracked rather than settled.
        self.model.set_from_telemetry(snap.fuel_ratio)
        if snap.fuel_capacity:
            self.model.infer_from_capacity(snap.fuel_capacity)

        # Which unit this car's stint is limited in, settled on the first
        # frame that can answer and then left alone: one dropped reading must
        # not flip a whole race from percent into litres half way through.
        if self._litres_only is None:
            self._litres_only = (not snap.has_energy if snap.has_energy is not None
                                 else limited_by_fuel(me.car_class, snap.virtual_energy,
                                                      me.energy_pct or 0.0))
            if self._litres_only:
                # Litres a second only if the plan will be in litres. With no
                # tank size it runs in percent of the tank instead, where the
                # baseline is the same "a full tank in about forty seconds"
                # that the energy one already assumes.
                per = None if snap.others_fuel_unseen else tank_seconds(me.car_class)
                if snap.fuel_capacity > 0:
                    self.refuel.default_rate = self._litre_rate or litre_rate(
                        snap.fuel_capacity, per)
                else:
                    self.refuel.default_rate = 1.0 / per if per else DEFAULT_REFUEL_RATE

        ve = None if self._litres_only else snap.virtual_energy
        if self._litres_only:
            # No energy to derive, and nothing to derive it from: an LMP2 has
            # no fuel ratio, and inventing one out of the tank size would give
            # a headline in units the pit menu has never heard of.
            pass
        elif ve is None:
            # No VE reading: derive it from litres, which needs the ratio.
            ve = self.model.ve(snap.fuel)
        elif snap.fuel and snap.fuel_is_reported:
            # Both independently measured - that pins the ratio exactly.
            # Only when the litres were REPORTED: litres we computed ourselves
            # from VE and the ratio would just hand the same ratio back and
            # make a wrong assumption look like confirmed evidence.
            self.model.observe(snap.fuel, ve)
        self._ve = ve

        round_it = self._fraction(me, self._tracker(me.slot_id).pace)
        self.fuel.update(me, snap.fuel, snap.fuel_capacity, round_it)
        if me.energy_pct is not None:
            self.tank.update(me, me.energy_pct, 100.0, round_it)
        if ve is not None:
            self.energy.update(me, ve)
        # The refuel learner measures whatever limits the stint, because that
        # is what the stop has to put back: %VE a second for a car with
        # virtual energy, litres a second for one planned in litres, percent
        # of the tank a second for one whose tank size nobody has given us.
        if not self._litres_only:
            level = ve
        elif snap.fuel_capacity > 0:
            level = snap.fuel
        else:
            level = me.energy_pct
        self.refuel.update(snap.session_elapsed, level, me.in_pits)
        self.service.update(snap.session_elapsed, level, me.in_pits,
                            me.laps_completed, me.lap_distance,
                            self.refuel.max_plausible,
                            repair=snap.repair_booked)
        self.lane.update(snap.session_elapsed, me.laps_completed,
                         me.lap_fraction(snap.track_length), me.lap_distance,
                         me.in_pits, self._tracker(me.slot_id).pace)
        if self.service.in_garage:
            self.lane.garage()
        if snap.min_stop_left is not None:
            self.lane.held()

    def _watch_the_flag(self, snap: Snapshot) -> None:
        """Has the leader taken the flag? Then your next crossing is your last.

        Their lap count goes on rising on the way back to the pits, which
        read as another lap to race for them, and so for you.

        Saying so too early leaves you a lap short, so a crossing only counts
        FLAG_MARGIN after zero, and never on an estimated clock: there, only
        the game calling the leader finished will do.
        """
        first = min((c for c in snap.cars if c.place_overall > 0 and not c.retired),
                    key=lambda c: c.place_overall, default=None)
        if first is not None and first.finished \
                and snap.session_time_remaining < NEAR_THE_END:
            self.flag_fallen = True
            return
        if not self.clock.expired or not self.clock.verified \
                or snap.clock_from == "estimated":
            self._zero_at, self._laps_at_zero, self.flag_fallen = None, {}, False
            return
        if self._zero_at is None:
            self._zero_at = snap.session_elapsed
        if snap.session_elapsed - self._zero_at < FLAG_MARGIN:
            self._laps_at_zero = {c.slot_id: c.laps_completed for c in snap.cars}
        elif first is not None and first.laps_completed > self._laps_at_zero.get(
                first.slot_id, first.laps_completed) + snap.laps_after_clock:
            self.flag_fallen = True

    def _watch_my_finish(self, snap: Snapshot, me: CarSnapshot) -> None:
        """Have you taken the flag? Then there is nothing left to plan.

        The lap count goes on past it, and the dash called a stop and a lap
        37 to a car that had finished on 36 (the owner, 16 Dec 2026)."""
        over = me.finished or me.retired
        if not self.flag_fallen:
            self._my_laps_at_flag = None
            self.finished = (over
                             and snap.session_time_remaining < NEAR_THE_END)
            return
        if self._my_laps_at_flag is None:
            # Leading, the crossing that brought the flag down was yours.
            self._my_laps_at_flag = (me.laps_completed
                                     - (1 if me.place_overall == 1 else 0))
        self.finished = over or me.laps_completed > self._my_laps_at_flag

    @staticmethod
    def _place_in_class(est: Estimate, snap: Snapshot, me: CarSnapshot) -> None:
        """Not every source gives it, so it is counted off the field."""
        mine = [c for c in snap.cars if c.car_class == me.car_class]
        est.field_size, est.class_size = len(snap.cars), len(mine)
        est.classes = len({c.car_class for c in snap.cars})
        est.my_class_place = me.place_in_class or (
            1 + sum(0 < c.place_overall < me.place_overall for c in mine)
            if me.place_overall > 0 else 0)

    def _one_tank_does(self, snap: Snapshot, me: CarSnapshot,
                       leader: CarSnapshot, since: int, laps_left: int,
                       burn: Optional[float] = None) -> bool:
        """Does a tank take the leader from their last stop to the flag?

        Only where their fuel cannot be read, and only when your own car
        answers it: the same class, a tank the game gave and a burn you have
        driven. A stop was a coin flip there the whole race, and LAP COUNT
        SURE came on the last lap of a race run on under half a tank (the
        owner, 23 Dec 2026).
        """
        burn = burn or self.fuel.per_lap
        if (not snap.others_fuel_unseen or not burn
                or snap.fuel_capacity_from != "car"
                or not me.car_class or leader.car_class != me.car_class):
            return False
        return (since + laps_left + 1) * burn <= ONE_TANK * snap.fuel_capacity

    def _fraction(self, car: CarSnapshot, pace: Optional[float]) -> float:
        return lap_fraction_of(car, self.last.track_length, pace,
                               stopped=self._tracker(car.slot_id).stopped_this_lap)

    def _stops_owed(self, car: CarSnapshot,
                    pace: Optional[float]) -> Optional[tuple[int, float]]:
        """(stops to the flag, laps of energy in hand there), or None.

        Measured: what they are carrying against what the run to the flag
        costs them. Their laps left are taken from the clock and their own
        pace - counting the stop they might make would be circular, and
        leaving it out overstates their lap count slightly, which errs
        towards predicting a stop.

        Deliberately NOT gated on the clock still running. A timed race ends
        on the leader's first crossing at or after zero, so once it has
        expired they are on their final lap - which this works out
        correctly, where `ceil(remaining / pace)` would give zero laps and
        fall back to a guess with the answer in plain sight.
        """
        burn = self.car_energy.get(car.slot_id)
        if car.energy_pct is None or burn is None or not burn.per_lap or not pace:
            return None
        fraction = self._fraction(car, pace)
        to_line = (1.0 - fraction) * pace
        after = math.ceil(
            max(0.0, self.last.session_time_remaining - to_line) / pace)
        return stops_from_energy(
            car.energy_pct, burn.per_lap, (1.0 - fraction) + after)

    def _stop_under_way(self, car: CarSnapshot, pace: Optional[float],
                        ) -> Optional[tuple[int, float, float]]:
        """`_stops_owed`, and the seconds already lost if it is in the pits.

        While the hose is in, the tank says a stop is still owed and then,
        from one frame to the next, that none is - with the tyres and the way
        out still to come. The flag jumped a lap and back, and "pit lap 35"
        with it (the owner, 16 Dec 2026). So a stop stays what it was at the pit
        entry, less what has gone by.
        """
        now = self.last.session_elapsed
        round_ = car.laps_completed + car.lap_fraction(self.last.track_length)
        owed = self._stops_owed(car, pace)
        if not car.in_pits:
            self._before_pits[car.slot_id] = (now, round_, owed)
        else:
            t0, round0, before = self._before_pits.get(
                car.slot_id, (now, round_, None))
            if before is not None and before[0] > 0 and pace:
                return (*before, max(0.0, now - t0 - (round_ - round0) * pace))
        return None if owed is None else (*owed, 0.0)

    def obliged_from_the_grid(self, est: "Estimate") -> None:
        """The leader's obligatory stop, before you have driven a burn: by the
        one `est` was given from an earlier race."""
        snap = self.last
        me, leader = snap.player, snap.leader
        if (me is None or leader is None or not snap.must_stop
                or leader.stops_completed > 0 or not est.leader_pace
                or est.leader_stops_basis != "guess" or not est.fuel_per_lap):
            return
        laps = math.ceil(snap.session_time_remaining / est.leader_pace)
        if self._one_tank_does(snap, me, leader, est.leader_laps_since_stop, laps,
                               est.fuel_per_lap):
            est.leader_stops_estimated, est.leader_stops_basis = 1, "obliged"

    def _lost_in_pits(self, car: CarSnapshot, pace: Optional[float]) -> float:
        """Seconds the stop being made has cost so far."""
        if not car.in_pits or not pace or car.slot_id not in self._before_pits:
            return 0.0
        t0, round0, _ = self._before_pits[car.slot_id]
        round_ = car.laps_completed + car.lap_fraction(self.last.track_length)
        return max(0.0, self.last.session_elapsed - t0 - (round_ - round0) * pace)

    def _obliged_rivals(self, snap: Snapshot, me: CarSnapshot,
                        leader: CarSnapshot, pace_for) -> list[Rival]:
        """The cars that may lead once everyone has made the obligatory stop.

        Whoever has not stopped yet leads the ones who have by half a minute,
        and is not who ends the race: at Zandvoort (23 Dec 2026) the margin
        went from 17 s to nothing on the pace of such a car, a second a lap
        off the front. The first few on the road of either kind, the furthest
        round first: ranked on pace, one lucky lap would win the race.
        """
        def round_(car: CarSnapshot) -> float:
            return car.laps_completed + car.lap_fraction(snap.track_length)

        found: list[Rival] = []
        # At the line a car's lap can count up a frame before its place on the
        # lap goes back to nothing: a lap ahead of the leader is not a rival.
        ahead = round_(leader) + 0.02
        for made in (True, False):
            cars = sorted(
                (c for c in snap.cars
                 if c.slot_id not in (leader.slot_id, me.slot_id)
                 and not c.finished and not c.retired
                 and c.car_class == me.car_class
                 and (c.stops_completed > 0) == made
                 and c.has_position(snap.track_length)
                 and round_(c) <= ahead),
                key=round_, reverse=True)
            for car in cars[:OBLIGED_POOL]:
                tracker = self._tracker(car.slot_id)
                pace, guess = pace_for(car, tracker, False)
                if not pace or guess or tracker.opening_only:
                    continue
                found.append(Rival(
                    name=car.driver or car.vehicle, car_class=car.car_class,
                    laps=car.laps_completed, fraction=self._fraction(car, pace),
                    pace=pace, energy=0.0, per_lap=0.0, stops=0 if made else 1,
                    margin=math.inf, spent=self._lost_in_pits(car, pace)))
        return found

    def _dry_over_wet(self, snap: Snapshot) -> Optional[float]:
        """A dry lap over a wet one: from the cars that have driven both, else
        from your own dry lap here in an earlier race. None if not known."""
        both = [(t.other_pace / t.pace if t.wet else t.pace / t.other_pace)
                for t in self.pace.values() if t.laps and t.other_pace and t.pace]
        if both:
            return max(LEAST_DRY_FACTOR, min(1.0, statistics.median(both)))
        me = snap.player
        mine = self.pace.get(me.slot_id) if me is not None else None
        if mine is None:
            return None
        wet = mine.pace if mine.wet else mine.carry
        for dry in (self.dry_pace_known, me.estimated_lap_time):
            if wet and dry and 0.7 * wet < dry < wet:
                return max(LEAST_DRY_FACTOR, dry / wet)
        return None

    def _stand_ins(self, snap: Snapshot) -> None:
        """No lap since it turned: the pace of before, made dry or wet."""
        waiting = [t for t in self.pace.values() if t.carry and not t.laps]
        if not waiting:
            return
        by = self._dry_over_wet(snap) or 1.0
        for t in waiting:
            # Turned wet with nobody round yet, `by` is 1 or an earlier
            # shower's: too many laps rather than too few.
            t.stand_in = t.carry / by if t.wet else t.carry * by

    def estimate(self, leader_stops_override: Optional[int] = None) -> Estimate:
        snap = self.last
        if snap is None:
            return Estimate(ok=False, reason="no telemetry yet")
        me = snap.player
        if me is None:
            return Estimate(ok=False, reason="player car not found in telemetry")
        leader = snap.leader
        if leader is None:
            return Estimate(ok=False, reason="no leader found in telemetry")
        if not (me.has_position(snap.track_length)
                and leader.has_position(snap.track_length)):
            return Estimate(
                ok=False,
                reason="no track position: need either a track length or a "
                       "lap fraction from telemetry",
            )

        my_tr = self._tracker(me.slot_id)
        ld_tr = self._tracker(leader.slot_id)
        i_am_leader = leader.slot_id == me.slot_id

        # The game's own lap estimate is the last resort, so that the app has
        # something to show from the first frame instead of sitting on
        # "waiting for your lap time" for the opening laps - which in the
        # last race was a minute and a half after everything else was ready.
        per_car_estimate = self._per_car_estimates(snap.cars)

        def pace_for(car, tracker, is_me: bool) -> tuple[Optional[float], bool]:
            measured = tracker.pace or (car.best_lap_time
                                        if car.best_lap_time > 0 else None)
            if measured:
                return measured, False
            estimate = car.estimated_lap_time
            if estimate and estimate > 0 and (per_car_estimate or is_me):
                return estimate, True
            return None, False

        my_pace, my_pace_est = pace_for(me, my_tr, True)
        ld_pace, ld_pace_est = pace_for(leader, ld_tr, False)

        clock_ok, clock_problem = self.clock.verdict()
        est = Estimate(
            ok=True,
            clock_ok=clock_ok,
            clock_problem=clock_problem,
            clock_expired=self.clock.expired,
            flag_fallen=self.flag_fallen,
            finished=self.finished,
            clock_from=snap.clock_from,
            clock_raw=snap.clock_raw,
            my_pace_mismatch=my_tr.pace_mismatch,
            leader_pace_mismatch=ld_tr.pace_mismatch,
            session_elapsed=snap.session_elapsed,
            time_remaining=snap.session_time_remaining,
            track_length=snap.track_length,
            energy=self._ve if self._ve is not None else 0.0,
            energy_per_lap=self.energy.per_lap,
            energy_samples=self.energy.samples,
            fuel=snap.fuel,
            fuel_reported=snap.fuel_is_reported,
            fuel_capacity=snap.fuel_capacity,
            fuel_per_lap=self.fuel.per_lap,
            fuel_samples=self.fuel.samples,
            fuel_ratio=self.model.fuel_ratio,
            ratio_source=self.model.source,
            ratio_disagreement=self.model.disagreement,
            ratio_stale=self.model.stale,
            refuel_rate=self.refuel.rate,
            refuel_seconds_per_percent=self.refuel.seconds_per_percent,
            refuel_observed=self.refuel.observed,
            refuel_measured=self.refuel.measured,
            refuel_stops_seen=len(self.refuel.rates),
            service_measured=self.service.measured,
            service_samples=len(self.service.samples),
            last_stop=self.service.last_stop,
            my_pace=my_pace,
            my_pace_estimated=my_pace_est,
            leader_pace_estimated=ld_pace_est,
            my_stops_done=my_tr.stops_reported,
            leader_stops_done=ld_tr.stops_reported,
            my_sigma=my_tr.sigma,
            my_fraction=self._fraction(me, my_pace),
            my_laps_completed=me.laps_completed,
            leader_pace=ld_pace,
            leader_sigma=ld_tr.sigma,
            leader_fraction=self._fraction(leader, ld_pace),
            leader_name=leader.driver or leader.vehicle,
            leader_class=leader.car_class,
            leader_laps_completed=leader.laps_completed,
            leader_stint_laps=ld_tr.stint_laps,
            i_am_leader=i_am_leader,
            in_pits=me.in_pits,
            my_place=me.place_overall,
            my_class=me.car_class,
            pace_laps=min(len(t.clean_laps) for t in (my_tr, ld_tr)),
            menu_adds=snap.menu_adds and self._litres_only,
            pit_window=None if self._stop_served else snap.pit_window,
        )
        # Off the opening lap alone the count is a guess: at Imola it said
        # lap 16 of a race that went 18 (23 Dec 2026).
        est.my_pace_opening = my_tr.opening_only
        est.leader_pace_opening = ld_tr.opening_only
        est.wet, est.drying = self.sky.wet, self.sky.drying
        est.shower = self.sky.shower
        if est.wet:
            est.dry_factor = self._dry_over_wet(snap)
        est.opening_lap_only = my_tr.opening_only or ld_tr.opening_only
        est.laps_are_a_guess = est.opening_lap_only
        self._place_in_class(est, snap, me)

        est.tank_pct = me.energy_pct or 0.0
        est.tank_pct_per_lap = self.tank.per_lap
        est.tank_pct_samples = self.tank.samples
        est.energy_last_lap = self.energy.last_burn
        est.fuel_last_lap = self.fuel.last_burn
        est.class_burn = self.class_burn()
        est.tank_pct_last_lap = self.tank.last_burn
        est.energy_recent = self.energy.recent_burn
        est.fuel_recent = self.fuel.recent_burn
        est.tank_pct_recent = self.tank.recent_burn
        menu = self.model.values.get("telemetry")
        tank = self.model.values.get("observed")
        est.menu_ratio = menu[0] if menu else None
        # Only litres the game itself reports: litres worked out FROM a
        # ratio cannot tell you what the ratio is.
        if est.fuel_reported:
            est.burn_ratio, est.burn_ratio_source = actual_ratio(
                tank[0] if tank else None, self.fuel.per_lap,
                self.energy.per_lap, est.menu_ratio)
        else:
            est.burn_ratio, est.burn_ratio_source = actual_ratio(
                None, None, None, est.menu_ratio)
        if self._litres_only:
            # Litres when the tank size is known, because that is what the
            # pit menu asks for. When it is not - and the REST API serves no
            # tank size at all - how full the tank is answers the same
            # question, and is never mistakable for a number of litres.
            if snap.fuel_capacity > 0 and snap.fuel > 0:
                est.limit_unit, est.limit_capacity = "L", snap.fuel_capacity
                est.limit_capacity_from = snap.fuel_capacity_from
                # A tank does not change size. Shared memory serves a stale
                # frame or two before a session is properly under way - a real
                # one read 100 L on a 63 L car for the first 1.2 seconds - so
                # a change before the first lap is that, and is left alone.
                # A change AFTER the car has been round is something else
                # entirely, and every litre on screen depends on it.
                if (self._capacity_seen is not None
                        and est.my_laps_completed > 0
                        and self._capacity_changed is None
                        and abs(self._capacity_seen - snap.fuel_capacity) > 0.5):
                    # Latched: it is one frame's event but a whole race's
                    # doubt, and a warning that flashes past at 4 Hz is no
                    # warning at all.
                    self._capacity_changed = (self._capacity_seen,
                                              snap.fuel_capacity)
                self._capacity_seen = snap.fuel_capacity
                est.capacity_changed = self._capacity_changed
            else:
                est.limit_unit, est.limit_capacity = "% tank", VE_FULL

        # No full lap measured yet? Offer what the lap in progress implies,
        # from whichever tracker holds the unit the stint is limited in.
        if est.limit_per_lap is None:
            tracker = self.fuel if self._litres_only else self.energy
            provisional = tracker.provisional(est.my_fraction)
            if provisional is not None:
                if self._litres_only:
                    est.fuel_per_lap = provisional
                else:
                    est.energy_per_lap = provisional
                est.energy_provisional = True

        since = leader.laps_completed - (ld_tr.pit_visits[-1] if ld_tr.pit_visits else 0)
        est.leader_laps_since_stop = max(0, since)

        ld_burn = self.car_energy.get(leader.slot_id)
        est.leader_energy = leader.energy_pct
        est.leader_energy_per_lap = ld_burn.per_lap if ld_burn else None
        est.leader_energy_laps = ld_burn.samples if ld_burn else 0

        if snap.must_stop:
            # Every car's way in is noted, whoever turns out to matter.
            for car in snap.cars:
                if not car.in_pits:
                    self._stop_under_way(car, None)
        measured = self._stop_under_way(leader, ld_pace)
        if measured is not None:
            # With the stops set by hand too: how much they still need is how
            # long those stops take.
            (est.leader_stops_estimated, est.leader_stop_margin_laps,
             est.leader_stop_spent) = measured
            est.leader_stops_basis = "energy"
        for car in snap.cars:
            if (car.slot_id in (leader.slot_id, me.slot_id)
                    or car.finished or car.retired
                    or not 0 < car.place_overall <= LEADER_POOL
                    or not car.has_position(snap.track_length)):
                continue
            tracker = self._tracker(car.slot_id)
            pace, _ = pace_for(car, tracker, False)
            owed = self._stop_under_way(car, pace)
            if owed is not None:
                est.rivals.append(Rival(
                    name=car.driver or car.vehicle, car_class=car.car_class,
                    laps=car.laps_completed, fraction=self._fraction(car, pace),
                    pace=pace, energy=car.energy_pct,
                    per_lap=self.car_energy[car.slot_id].per_lap,
                    stops=owed[0], margin=owed[1], spent=owed[2]))

        if leader_stops_override is not None:
            est.leader_stops_estimated = max(0, leader_stops_override)
            est.leader_stops_basis = "set"
        elif measured is not None:
            pass
        elif ld_pace and self._one_tank_does(
                snap, me, leader, since,
                math.ceil(snap.session_time_remaining / ld_pace)):
            est.leader_stops_estimated = 0
            est.leader_stops_basis = "tank"
            if snap.must_stop and leader.stops_completed <= 0:
                # As sure as a stop gets: at Zandvoort it was a coin flip until the
                # leader made it, which had SAFE carry a lap too many (the
                # owner, 23 Dec 2026).
                est.leader_stops_estimated = 1
                est.leader_stops_basis = "obliged"
                est.leader_stop_spent = self._lost_in_pits(leader, ld_pace)
                est.rivals = self._obliged_rivals(snap, me, leader, pace_for)
        elif ld_pace and snap.session_time_remaining > 0:
            laps_left = math.ceil(snap.session_time_remaining / ld_pace)
            est.leader_stops_estimated = estimate_remaining_stops(
                laps_left, since, ld_tr.stint_laps
            )
            # A stint length needs two visits to measure. Before that, the
            # zero above is not an estimate, it is an absence of one - and
            # the plan has to be told the difference.
            est.leader_stops_basis = "stints" if ld_tr.stint_laps else "guess"

        missing = []
        if est.limit_per_lap is None:
            missing.append("fuel/lap" if self._litres_only else "energy/lap")
        if self._litres_only:
            if est.limit_level <= 0:
                missing.append("a fuel reading")
        elif self._ve is None:
            missing.append("virtual energy (set fuel_ratio in the config)")
        if est.my_pace is None:
            missing.append("your pace")
        if est.leader_pace is None:
            missing.append("leader pace")
        if missing:
            est.ok = False
            est.reason = "learning: " + ", ".join(missing)
        self._laps_after_clock(snap, est, leader)
        return est

    def _laps_after_clock(self, snap: Snapshot, est: Estimate, leader) -> None:
        """A race of "time + 1 lap" (RaceRoom): the clock the maths gets is
        stretched to just short of the leader's crossing that ends it.

        The maths ends the race on the leader's first crossing at or after
        zero. Before zero that crossing is one lap of theirs further on; after
        it, the crossings still owed are counted from the laps at zero."""
        extra = snap.laps_after_clock
        pace = est.leader_pace
        if extra <= 0 or not pace or self.flag_fallen:
            return
        if snap.session_time_remaining > 0:
            est.time_remaining = snap.session_time_remaining + extra * pace
            return
        if leader is None:
            return
        done = leader.laps_completed - self._laps_at_zero.get(
            leader.slot_id, leader.laps_completed)
        owed = extra + 1 - done             # crossings, this lap's included
        if owed >= 1:
            # Just before the owed-th crossing from here: that one is first.
            est.time_remaining = max(
                0.0, (owed - est.leader_fraction) * pace - 1.0)
