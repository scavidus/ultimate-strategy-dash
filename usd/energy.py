"""Virtual energy, and the fuel that follows from it.

LMGT3 cars in LMU are limited by virtual energy, not by litres.  The tank is
100% of VE whatever the car, and the *fuel ratio* says how much physical fuel
that 100% corresponds to: a ratio of 0.83 means a full tank of energy is 83
litres. Nobody sets the ratio: it is fuel burnt per % of VE, a result of
throttle use and driving style, so it moves as the driver drives.

So VE is the quantity that actually constrains the race, and litres are a
derived readout.  Everything in the strategy maths is therefore planned in VE,
and converted here for display.

    litres = ve_percent * fuel_ratio
    ve_percent = litres / fuel_ratio
"""
from __future__ import annotations

import statistics
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

# A full energy tank is always 100%, by definition.
VE_FULL = 100.0

# Community measurement: about 0.4 seconds to put in 1% of virtual energy, so
# a full 100% fill is roughly 40 seconds of stationary time. That is the pure
# flow rate - nozzle in, nozzle out and getting the car placed are separate,
# and covered by `refuel_overhead`.
DEFAULT_SECONDS_PER_PERCENT = 0.40
DEFAULT_REFUEL_RATE = 1.0 / DEFAULT_SECONDS_PER_PERCENT   # 2.5 %VE per second
DEFAULT_LITRE_RATE = 2.0                                  # litres a second

# An LMP2 takes longer: 0.47 s for each 1% of its tank, 63 or 75 L, by 918 stops
# in LMU's result files (25 Dec 2026). It was planned at 2 L a second.
LMP2_SECONDS_PER_PERCENT = 0.47


def tank_seconds(car_class: str) -> Optional[float]:
    """Seconds per 1% of the tank for a class known to differ, in LMU."""
    return LMP2_SECONDS_PER_PERCENT if "lmp2" in (car_class or "").lower() else None


def litre_rate(capacity: float, seconds_per_percent: Optional[float]) -> float:
    """Litres a second until a stop has been measured."""
    return (capacity / 100.0 / seconds_per_percent
            if capacity > 0 and seconds_per_percent else DEFAULT_LITRE_RATE)


# Seconds of crew overhead on any stop where energy is taken on.
DEFAULT_REFUEL_OVERHEAD = 3.0

# Six real GT3 stops across four races all filled at 2.40-2.50 %VE/s - the
# baseline above to within a few percent. A rate three times that is not a
# faster crew, it is the garage handing the car back full: 12% to 100%
# between two frames five seconds apart, which read as 17.6 %VE/s, carried
# into the race and had the app plan 13 s for a stop that took 50.
MAX_RATE_FACTOR = 3.0
# A stop that took on less than this is a penalty or a splash; one that sat
# longer than this is a repair. Neither says anything about a planned stop.
MIN_STOP_ADD = 5.0
MAX_SERVICE_SECONDS = 120.0
# How much longer than its fuelling a stop must sit before something other
# than fuel is taken to have held it there - tyres, mostly.
SERVICE_MARGIN = 3.0
# Metres a car may "move" between two frames and still be standing still.
STILL_METRES = 0.5
# ...and once it has stopped, it is still in the box within this much: the
# position jumps some 2 m when the car goes up on the jacks, hose in. That
# read as a fresh stop, ten seconds short, and the ten went to the pit lane
# (Watkins Glen, 15 Dec 2026: 42 s for a lane of about 31).
BOX_METRES = 4.0
# A level still rising by less than this since the last rise has settled.
CREEP = 0.05
# The hose out and the car away are each known to one reading. With the
# readings further apart than this, the time between is not a measurement:
# 13 s of tyres came out as 9.4 (Spa, 16 Dec 2026, 3.8 s without a reading).
MAX_STOP_GAP = 2.0


def same_spot(metres: float, at: float) -> bool:
    return abs(metres - at) < BOX_METRES

# Fuel ratios outside this are not something the garage will accept; a value
# beyond it means we inferred it from something that was not a ratio.
RATIO_MIN, RATIO_MAX = 0.20, 2.00


# Where a ratio came from, worst to best. A better source always wins.
# There is deliberately no "config" entry: the Fuel Ratio lives in the car and
# can be changed during a race, so a value written down anywhere else is a
# value that will eventually be wrong.
RATIO_PRIORITY = {"inferred": 1, "observed": 2, "telemetry": 3}

# A ratio nobody has confirmed for this long is treated as stale, and a weaker
# but fresher source is used instead.
RATIO_STALE_AFTER = 90.0

# How many agreeing samples before a derived ratio is believed. Small, so that
# a ratio that drifts with the driving is followed within a second or so.
OBSERVATION_WINDOW = 5


# Fuel has to be this many laps short of the energy before the screen calls
# it the limit: the two are meant to run level, and a label that flickers on
# a hundredth of a lap is noise. (The PLAN takes the lesser at any margin.)
FUEL_LIMIT_DEADBAND = 0.1
# Headroom on the advised pit-menu ratio, in litres per %VE: at least half
# a hundredth above the burn, so energy - not fuel - is what runs out.
RATIO_HEADROOM = 0.005
# No call to raise the menu's ratio while the car's burn ratio is less than
# this much above it, as a fraction: 0.5% (the owner, 14 Dec 2026).
RATIO_TOLERANCE = 0.005


class StintLimit:
    """Which runs out first this stint: virtual energy or fuel.

    A car with virtual energy also carries fuel, and the stint ends when
    EITHER is gone. Running out of energy is a stop; running out of fuel
    is the end of the race - so energy must always be the one that limits
    (the owner, 14 Dec 2026). `burn_ratio` is litres burnt per %VE burnt.
    """

    def __init__(self, laps_energy: float, laps_fuel: float,
                 burn_ratio: float, energy_per_lap: float) -> None:
        self.laps_energy = laps_energy
        self.laps_fuel = laps_fuel
        self.burn_ratio = burn_ratio
        self.energy_per_lap = energy_per_lap

    @property
    def by_fuel(self) -> bool:
        return self.laps_fuel < self.laps_energy - FUEL_LIMIT_DEADBAND

    @property
    def usable_energy(self) -> float:
        """What is aboard, as the %VE the car can actually burn: the fuel
        is gone when this much energy has been used, if that comes first."""
        return min(self.laps_energy, self.laps_fuel) * self.energy_per_lap

    @property
    def ratio_needed(self) -> float:
        """The pit-menu ratio that makes energy JUST the limit: the burn
        ratio plus a little headroom, rounded up to the menu's hundredths."""
        import math
        return math.ceil((self.burn_ratio + RATIO_HEADROOM) * 100 - 1e-9) / 100


def stint_limit(est) -> Optional[StintLimit]:
    """The comparison, or None when it cannot be made honestly.

    Needs litres the GAME reports (litres worked out from a ratio would
    agree with the energy by construction) and both burns measured over
    full laps.
    """
    if not getattr(est, "uses_energy", False) or not getattr(est, "fuel_reported", False):
        return None
    e, f = getattr(est, "energy_per_lap", None), getattr(est, "fuel_per_lap", None)
    if not e or not f or est.energy <= 0 or est.fuel <= 0:
        return None
    if min(getattr(est, "energy_samples", 0), getattr(est, "fuel_samples", 0)) < 2:
        return None
    if getattr(est, "energy_provisional", False):
        return None
    ratio = f / e
    if not RATIO_MIN <= ratio <= RATIO_MAX:
        return None
    return StintLimit(est.energy / e, est.fuel / f, ratio, e)


def actual_ratio(tank_ratio: Optional[float], fuel_per_lap: Optional[float],
                 energy_per_lap: Optional[float], menu_ratio: Optional[float]
                 ) -> tuple[Optional[float], str]:
    """The litres the car actually carries and burns per 1% VE, and whence.

    Not the pit menu's setting: that meters the NEXT refuel, and can be
    changed at any time without the car being any different.

    "api"  - litres over %VE aboard, both as the game reports them live.
             The car's own figure, and the first choice. (`EnergyModel`
             keeps it as "observed": a median of the last few frames, and
             only above 10% VE, where rounding stops mattering.)
    "burn" - litres over %VE burnt per lap, measured at the same crossings.
             The same thing from the other side, for a near-empty tank.
    "menu" - the pit menu's setting, when there is nothing else.

    At Watkins Glen (13 Dec) the first two agreed to the hundredth all race:
    0.98, then 0.99 after the stop on lap 18.
    """
    if tank_ratio is not None and RATIO_MIN <= tank_ratio <= RATIO_MAX:
        return tank_ratio, "api"
    if fuel_per_lap and energy_per_lap:
        burn = fuel_per_lap / energy_per_lap
        if RATIO_MIN <= burn <= RATIO_MAX:
            return burn, "burn"
    if menu_ratio is not None and RATIO_MIN <= menu_ratio <= RATIO_MAX:
        return menu_ratio, "menu"
    return None, "unset"


@dataclass
class EnergyModel:
    """Tracks the car's Fuel Ratio, live.

    The ratio is measured from the car and only from the car. It is not a
    setting, because nobody sets it: it is fuel burnt per % of VE, a result of
    throttle use and driving style, so it moves as the driver drives, and a
    stale copy would silently scale every litre figure the app shows.

    Sources are ranked, and each keeps its own most recent reading with a
    timestamp, so that a change is followed rather than averaged away and a
    source that goes quiet is eventually distrusted.
    """

    values: dict = field(default_factory=dict)   # source -> (ratio, seen_at)
    _observations: deque = field(default_factory=lambda: deque(maxlen=OBSERVATION_WINDOW))

    @staticmethod
    def plausible(ratio: Optional[float]) -> bool:
        return ratio is not None and RATIO_MIN <= ratio <= RATIO_MAX

    def _now(self) -> float:
        return time.monotonic()

    def _set(self, ratio: Optional[float], source: str) -> bool:
        if not self.plausible(ratio):
            return False
        self.values[source] = (float(ratio), self._now())
        return True

    def set_from_telemetry(self, ratio: Optional[float]) -> bool:
        """What the car itself reports. The authority."""
        return self._set(ratio, "telemetry")

    def infer_from_capacity(self, litres_capacity: float) -> bool:
        """Fall back on the reported tank size: 100% of VE fills the tank."""
        ratio = litres_capacity / VE_FULL if litres_capacity else None
        return self._set(ratio, "inferred")

    def observe(self, litres: float, ve_percent: float) -> bool:
        """Derive the ratio from VE and litres seen together.

        Exact when both readings are good, and it follows the ratio as it
        moves with the driving: the window is short, so a new value takes over
        in about a second rather than being dragged back by old samples.
        """
        if ve_percent < 10.0 or litres <= 0.5:
            return False
        ratio = litres / ve_percent
        if not self.plausible(ratio):
            return False
        self._observations.append(ratio)
        if len(self._observations) >= 3:
            return self._set(statistics.median(self._observations), "observed")
        return False

    # -- what we actually believe ------------------------------------------

    def _best(self) -> Optional[tuple[str, float]]:
        """The freshest reading from the most trustworthy source available."""
        now = self._now()
        fresh = [(src, val) for src, (val, at) in self.values.items()
                 if now - at <= RATIO_STALE_AFTER]
        pool = fresh or [(src, val) for src, (val, _at) in self.values.items()]
        if not pool:
            return None
        return max(pool, key=lambda sv: RATIO_PRIORITY.get(sv[0], 0))

    @property
    def fuel_ratio(self) -> Optional[float]:
        best = self._best()
        return best[1] if best else None

    @property
    def source(self) -> str:
        best = self._best()
        return best[0] if best else "unset"

    @property
    def known(self) -> bool:
        return self.plausible(self.fuel_ratio)

    @property
    def stale(self) -> bool:
        """True when nothing has confirmed the ratio recently."""
        if not self.values:
            return False
        now = self._now()
        return all(now - at > RATIO_STALE_AFTER for _val, at in self.values.values())

    @property
    def disagreement(self) -> Optional[tuple[float, float]]:
        """(used, other) when two live sources do not agree about the ratio."""
        now = self._now()
        fresh = {src: val for src, (val, at) in self.values.items()
                 if now - at <= RATIO_STALE_AFTER}
        if len(fresh) < 2:
            return None
        used = self.fuel_ratio
        for src, val in fresh.items():
            if used is not None and abs(val - used) >= 0.02:
                return (used, val)
        return None

    def describe(self) -> str:
        if not self.known:
            return "fuel ratio unknown - litres cannot be shown"
        text = f"fuel ratio {self.fuel_ratio:.3f} ({self.source})"
        if self.stale:
            text += ", not confirmed recently"
        return text

    # -- conversion --------------------------------------------------------

    def litres(self, ve_percent: Optional[float]) -> Optional[float]:
        if ve_percent is None or not self.known:
            return None
        return ve_percent * self.fuel_ratio

    def ve(self, litres: Optional[float]) -> Optional[float]:
        if litres is None or not self.known:
            return None
        return litres / self.fuel_ratio


@dataclass
class RefuelRateLearner:
    """Refines the known refuel rate with what your own stops actually show.

    The community baseline is about 0.4 s per 1% of VE.  That is the starting
    point, not the last word: it moves with class and BoP, so every stop the
    app sees is folded in.  One stop is a single noisy sample, so it is
    averaged against the baseline rather than replacing it outright, and the
    measurements take over as they accumulate.

    A stop is read as: the lowest energy seen in the box is where the fill
    began, the highest after that is where it ended.  That copes with the car
    idling - and losing a little energy - before the hose goes in, and with it
    sitting there afterwards waiting on tyres.
    """

    default_rate: float = DEFAULT_REFUEL_RATE
    window: int = 6
    # How many measured stops it takes for the evidence to outweigh the
    # baseline. 1.0 means the first stop counts for half the answer.
    prior_weight: float = 1.0
    rates: deque = field(default_factory=lambda: deque(maxlen=6))
    _low: Optional[tuple[float, float]] = None    # (session time, ve) fill start
    _high: Optional[tuple[float, float]] = None   # (session time, ve) fill end
    _prev: Optional[tuple[float, float]] = None   # the frame before this one
    _teleported: bool = False                     # a jump no hose can make

    def __post_init__(self) -> None:
        self.rates = deque(maxlen=self.window)

    @property
    def max_plausible(self) -> float:
        return MAX_RATE_FACTOR * self.default_rate

    def new_session(self) -> None:
        """Abandon a visit in progress: its times belong to the old clock."""
        self._low = self._high = self._prev = None
        self._teleported = False

    def update(self, session_time: float, ve: Optional[float], in_pits: bool) -> None:
        if ve is None or session_time <= 0:
            return
        if not in_pits:
            self._flush()
            self.new_session()
            return
        if self._prev is not None:
            dt = session_time - self._prev[0]
            if dt < 0:
                # The clock went backwards mid-visit: nothing timed across
                # that is a measurement.
                self.new_session()
            elif ve - self._prev[1] > self.max_plausible * max(dt, 1.0) + 1.0:
                self._teleported = True
        self._prev = (session_time, ve)
        if self._low is None or ve <= self._low[1] + 1e-9:
            # A new low, or still sitting at the bottom: the fill has not
            # started yet, so keep moving the start forward. Without this the
            # seconds spent stationary before fuelling drag the rate down.
            self._low = self._high = (session_time, ve)
        elif ve > self._high[1]:
            self._high = (session_time, ve)

    def _flush(self) -> None:
        if self._low is None or self._high is None or self._teleported:
            return
        dt = self._high[0] - self._low[0]
        dve = self._high[1] - self._low[1]
        # A splash too small or too brief to time tells us nothing.
        if dt >= 1.5 and dve >= MIN_STOP_ADD:
            rate = dve / dt
            if 0.3 <= rate <= self.max_plausible:
                self.rates.append(rate)

    @property
    def observed(self) -> Optional[float]:
        """The rate your stops alone imply, before the baseline is folded in."""
        rates = list(self.rates)
        return statistics.median(rates) if rates else None

    @property
    def rate(self) -> float:
        """The baseline, refined by however many stops have been measured."""
        observed = self.observed
        if observed is None:
            return self.default_rate
        n = len(self.rates)
        return ((self.prior_weight * self.default_rate + n * observed)
                / (self.prior_weight + n))

    @property
    def seconds_per_percent(self) -> float:
        return 1.0 / self.rate if self.rate > 0 else 0.0

    @property
    def measured(self) -> bool:
        return bool(self.rates)

    def describe(self) -> str:
        if not self.measured:
            return (f"{self.seconds_per_percent:.2f} s per 1% VE "
                    f"(baseline - no stop seen yet)")
        return (f"{self.seconds_per_percent:.2f} s per 1% VE "
                f"(baseline refined by {len(self.rates)} stop(s), "
                f"which alone showed {1.0 / self.observed:.2f})")


@dataclass
class StopClock:
    """Seconds left in the stop being made, for the band (the owner, 15 Dec 2026).

    The crew fuels, then repairs and changes tyres, one after the other. On
    the owner's stop of 15 Dec 2026 the hose stopped at about 1430.5 and the car
    left at about 1473: 30 s of repair and 13 s of tyres, nothing on top. So
    the overhead is counted before the hose starts and not after it ends.

    Times the fuelling by the level, not by the car standing still: on that
    stop the position moved a metre or two with the hose already in.
    """

    _prev: Optional[tuple[float, float]] = None      # (time, level)
    _rose_at: Optional[float] = None                 # last seen rising
    _work: float = 0.0                               # tyres and repair
    _box: Optional[float] = None                     # metres, hose in

    def reset(self) -> None:
        self._prev = self._rose_at = self._box = None
        self._work = 0.0

    def update(self, now: float, level: float, target: float, rate: float,
               overhead: float, work: Optional[float],
               metres: float) -> tuple[str, float]:
        """("before", whole stop), ("left", seconds), ("done", 0) or ("", 0).

        `work` is tyres plus repair, None when the repair time is unknown.
        It is read until the hose goes in: the game takes the repair off the
        car as soon as it is made.
        """
        if rate <= 0:
            return "", 0.0
        prev, self._prev = self._prev, (now, level)
        if prev is not None and now > prev[0]:
            # A hose, not the last hundredths creeping up to a full tank.
            if (level - prev[1]) / (now - prev[0]) > 0.2 * rate:
                self._rose_at, self._box = now, metres
        to_add = max(0.0, target - level) / rate
        if self._rose_at is None:
            if work is None:
                self._work = -1.0
                return "", 0.0
            self._work = work
            return "before", to_add + (overhead if to_add else 0.0) + work
        if self._work < 0:
            return "", 0.0
        since = now - self._rose_at
        if since < 1.0 and to_add > 0.1:
            return "left", to_add + self._work
        if abs(metres - self._box) > 5.0:
            return "done", 0.0
        # Less than planned in the tank and the hose out: the menu asked for
        # less, so the fuelling is over all the same.
        return "left", max(0.0, self._work - since)


@dataclass
class StopRecord:
    """What one of your real stops looked like."""

    stationary: float     # seconds the car stood still
    fuelling: float       # seconds the level was rising
    added: float          # units put in
    service_bound: bool   # held there by something other than the fuel
    service: float = 0.0  # the rest of the stop: stationary less fuelling


@dataclass
class ServiceLearner:
    """How long your stops stand still when it is not the fuel holding them.

    In LMU the crew refuels first and changes tyres after, so a stop lasts
    the fuelling plus the tyre change. What is kept is that second part -
    the time from the hose stopping to the car leaving (the overhead comes
    before the hose) - so a measured tyre change goes on top of however much fuel the
    next stop takes.

    Only the stops held by something else are kept as samples. Whether the
    next stop will be one of those is the driver's decision - tyres or not -
    so this measures how long it takes, and the driver says whether it
    happens.
    """

    window: int = 6
    samples: deque = field(default_factory=lambda: deque(maxlen=6))
    last_stop: Optional[StopRecord] = None
    # Every pit visit that took on anything, measured or not, and why not:
    # for the race log. A tyre change at Silverstone was never learned and
    # the log could not say why.
    last_visit: Optional[dict] = None
    _prev: Optional[tuple] = None    # (time, lap, metres, level) last frame
    _still_from: Optional[float] = None
    _longest_still: float = 0.0
    _still_until: float = 0.0        # last seen standing
    _at: float = 0.0                 # metres, where it stands
    _low: Optional[tuple[float, float]] = None
    _high: Optional[tuple[float, float]] = None
    _teleported: bool = False
    _hose_gap: float = 0.0           # seconds the hose-out may be off by
    _away_gap: float = 0.0           # and the car leaving
    # Repair seconds booked for this visit; None when no repair was.
    _repair: Optional[float] = None

    def __post_init__(self) -> None:
        self.samples = deque(maxlen=self.window)

    def new_session(self) -> None:
        self._prev = self._still_from = self._low = self._high = None
        self._longest_still = self._hose_gap = self._away_gap = 0.0
        self._teleported = False

    def update(self, session_time: float, level: Optional[float], in_pits: bool,
               lap: int, metres: float, max_rate: float,
               overhead: float = DEFAULT_REFUEL_OVERHEAD,
               repair: Optional[float] = None) -> None:
        if level is None or session_time <= 0:
            return
        if not in_pits:
            self._left(session_time)
            self._flush(overhead)
            self.new_session()
            self._repair = repair
            return
        # The most seen this visit: it falls to nothing once the work is done.
        if repair is not None:
            self._repair = max(self._repair or 0.0, repair)
        dt = 0.0
        if self._prev is not None:
            dt = session_time - self._prev[0]
            if dt < 0:
                self.new_session()
            else:
                if self._still_from is None or not same_spot(metres, self._at):
                    self._left(session_time)
                    self._still_from = None
                    if (lap == self._prev[1]
                            and abs(metres - self._prev[2]) < STILL_METRES):
                        self._still_from, self._at = self._prev[0], metres
                if self._still_from is not None:
                    stood = session_time - self._still_from
                    if stood >= self._longest_still:
                        # Not a wait at the pit exit's red light after it.
                        self._longest_still = stood
                        self._still_until = session_time
                if level - self._prev[3] > max_rate * max(dt, 1.0) + 1.0:
                    self._teleported = True
        self._prev = (session_time, lap, metres, level)
        if self._low is None or level <= self._low[1] + 1e-9:
            self._low = self._high = (session_time, level)
        elif level > self._high[1] + CREEP:
            # The last hundredths take seconds to settle; that is not fuelling.
            self._high = (session_time, level)
            self._hose_gap = dt

    @property
    def in_garage(self) -> bool:
        """The tank jumped this visit, as no crew fills it."""
        return self._teleported

    def _left(self, now: float) -> None:
        """Moving again: how long since it was last seen standing."""
        if (self._still_from is not None and self._prev is not None
                and self._still_until == self._prev[0]):
            self._away_gap = now - self._still_until

    def _flush(self, overhead: float) -> None:
        if self._low is None:
            return
        added = self._high[1] - self._low[1]
        stationary = self._longest_still
        fuelling = self._high[0] - self._low[0]
        # From the hose stopping to the car leaving: what stands before the
        # hose starts is the overhead, not the tyres.
        service = (self._still_until - self._high[0] if fuelling > 0
                   else stationary - overhead)
        note = {"still": round(stationary, 1), "fuelling": round(fuelling, 1),
                "added": round(added, 2), "service": round(service, 1)}
        self.last_visit = note
        if self._repair is not None:
            # What the game said beside what it took, for the race log.
            note["repair"] = round(self._repair, 1)
        if self._teleported:
            note.update(kept=False, why="level jumped - the garage, not a stop")
            return
        if self._repair is not None:
            note.update(kept=False, why="repairs made - not a plain tyre change")
            return
        if added < MIN_STOP_ADD:
            note.update(kept=False, why="took on too little - a penalty or splash")
            return
        if not 0 < stationary <= MAX_SERVICE_SECONDS:
            note.update(kept=False, why="never still" if stationary <= 0
                        else "stood too long - a repair")
            return
        gap = max(self._hose_gap, self._away_gap)
        if gap > MAX_STOP_GAP:
            note.update(kept=False, why=f"{gap:.1f}s without a reading")
            return
        bound = service > SERVICE_MARGIN
        note.update(kept=bound, why="" if bound else
                    f"held only by the fuel (service under {SERVICE_MARGIN:.0f}s)")
        self.last_stop = StopRecord(stationary, fuelling, added, bound,
                                    service=max(0.0, service))
        if bound:
            self.samples.append(service)

    @property
    def measured(self) -> Optional[float]:
        """Typical time a stop's service adds after the fuelling, if seen."""
        return statistics.median(self.samples) if self.samples else None
