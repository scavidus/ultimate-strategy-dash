"""Virtual energy, and the fuel that follows from it.

LMGT3 cars in LMU are limited by virtual energy, not by litres.  The tank is
100% of VE whatever the car, and the *Fuel Ratio* you set in the garage decides
how much physical fuel that 100% corresponds to: a ratio of 0.83 means a full
tank of energy is 83 litres.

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

# Seconds of crew overhead on any stop where energy is taken on.
DEFAULT_REFUEL_OVERHEAD = 3.0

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
# a ratio changed mid-race is picked up within a second or so.
OBSERVATION_WINDOW = 5


@dataclass
class EnergyModel:
    """Tracks the car's Fuel Ratio, live.

    The ratio is read from the car and only from the car. It is not a setting,
    because it is not ours to set: it belongs to the garage, it can be changed
    between stints or in the pit menu mid-race, and a stale copy would silently
    scale every litre figure the app shows.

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

        Exact when both readings are good, and it follows a mid-race change on
        its own: the window is short, so a new ratio takes over in about a
        second rather than being dragged back by old samples.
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
        text = f"ratio {self.fuel_ratio:.3f} ({self.source})"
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

    def __post_init__(self) -> None:
        self.rates = deque(maxlen=self.window)

    def update(self, session_time: float, ve: Optional[float], in_pits: bool) -> None:
        if ve is None or session_time <= 0:
            return
        if not in_pits:
            self._flush()
            self._low = self._high = None
            return
        if self._low is None or ve <= self._low[1] + 1e-9:
            # A new low, or still sitting at the bottom: the fill has not
            # started yet, so keep moving the start forward. Without this the
            # seconds spent stationary before fuelling drag the rate down.
            self._low = self._high = (session_time, ve)
        elif ve > self._high[1]:
            self._high = (session_time, ve)

    def _flush(self) -> None:
        if self._low is None or self._high is None:
            return
        dt = self._high[0] - self._low[0]
        dve = self._high[1] - self._low[1]
        # A splash too small or too brief to time tells us nothing.
        if dt >= 1.5 and dve >= 5.0:
            rate = dve / dt
            if 0.3 <= rate <= 25.0:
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
