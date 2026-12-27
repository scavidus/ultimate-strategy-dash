"""Whether four new tyres win back what changing them costs, at the next stop.

Measured in 181 stored Le Mans Ultimate races, dry, 27 Dec 2026, two ways that do
not agree: lap time against wear within a drive (`LOW`, `STEEP`: slow at first),
and the laps after stops with new tyres against stops without (`HIGH`). So KEEP is
only said when none of the curves pays, NEW when all do; between them nothing. At
2,113 last stops where it says KEEP, those who changed lost 12 to 15 s by it in
every class; where it is silent it came out about even. NEW could not be checked
so (at those last stops everybody changed): hence LIKELY.
Nothing either where it was not measured: RaceRoom, rain, a tyre much more worn
than the rest, a set worn past `WORN_OUT`.
"""

from __future__ import annotations

import statistics
from collections import deque
from typing import Optional, Sequence

# (share of the tread gone, % of a lap lost). Straight between, and on past the last.
LOW = ((0.0, 0.0), (0.10, 0.0), (0.175, 0.12), (0.25, 0.22), (0.35, 0.34),
       (0.45, 0.51), (0.55, 0.69))
LOW_HYPER = ((0.0, 0.0), (0.25, 0.0), (0.35, 0.10), (0.45, 0.22), (0.55, 0.37))
HIGH = ((0.0, 0.0), (0.15, 0.35), (0.25, 0.45), (0.35, 0.55), (0.45, 0.65),
        (0.55, 0.77))
# Lap time against wear in a GT3, the steepest: more than `HIGH` once well worn.
STEEP = ((0.0, 0.0), (0.10, 0.0), (0.175, 0.13), (0.25, 0.25), (0.35, 0.41),
         (0.45, 0.56), (0.55, 0.73))
CLASSES = ("gt3", "hyper", "lmp2")      # those it was measured in
CLEAR = 3.0         # seconds it has to be clear of even before it is said
WORN_OUT = 0.75     # of the worst tyre: hardly anybody drove one further
UNEVEN = 0.15       # one tyre this much more worn than the average: your call
LEAST_LAPS = 3      # laps of wear wanted before it is a rate
MOST_STOPS = 6      # further ahead than that changes nothing now


def lost(curve, worn: float) -> float:
    """% of a lap lost on tyres with this share of their tread gone."""
    for (a, x), (b, y) in zip(curve, curve[1:]):
        if worn <= b or b == curve[-1][0]:
            return x + (y - x) * (worn - a) / (b - a)
    return 0.0


def _cheapest(curve, worn: float, rate: float, stints: Sequence[int], lap: float,
              cost: float, fresh: Optional[bool]) -> float:
    """Seconds the tyres cost to the flag, choosing at every stop but the first."""
    best = float("inf")
    for new in ((True, False) if fresh is None else (fresh,)):
        at = 0.0 if new else worn
        total = (cost if new else 0.0) + sum(
            lost(curve, at + rate * k) for k in range(stints[0])) * lap / 100.0
        if len(stints) > 1:
            total += _cheapest(curve, at + rate * stints[0], rate, stints[1:],
                               lap, cost, None)
        best = min(best, total)
    return best


def gain(curve, worn: float, rate: float, stints: Sequence[int], lap: float,
         cost: float) -> float:
    """Seconds won by new tyres at the next stop, against keeping them there."""
    return (_cheapest(curve, worn, rate, stints, lap, cost, False)
            - _cheapest(curve, worn, rate, stints, lap, cost, True))


def judge(worn: float, worst: float, rate: float, stints: Sequence[int],
          lap: float, cost: float, hyper: bool = False, said: str = "") -> str:
    """"keep", "new" or "" (too close, or not known).

    `worn` and `worst` as they will be at the stop; `stints` the laps from each
    stop to the next, the flag last. `said` stands until it is no longer true.
    """
    stints = [n for n in stints if n > 0][:MOST_STOPS]
    if not stints or lap <= 0 or rate <= 0 or worst - worn > UNEVEN:
        return ""
    won = [gain(c, worn, rate, stints, lap, cost)
           for c in (LOW_HYPER if hyper else LOW, HIGH, STEEP)]
    if min(won) > (0.0 if said == "new" else CLEAR):
        return "new"
    if (max(won) < (0.0 if said == "keep" else -CLEAR)
            and worst + rate * stints[0] <= WORN_OUT):
        return "keep"
    return ""


class TyreWatch:
    """Your own tyres: how worn, and how fast they go."""

    def __init__(self) -> None:
        self.start_over()

    def start_over(self) -> None:
        self.worn: Optional[tuple] = None       # share gone, per tyre
        self.verdict = ""
        self._rates: deque = deque(maxlen=8)    # of the average tyre, a lap
        self._mark: Optional[tuple] = None      # (lap, average) at the line
        self._lap: Optional[int] = None
        self._judged: Optional[tuple] = None
        self._rained = False    # wet since these tyres went on: they may be wets

    def update(self, laps: int, left: Optional[Sequence[float]],
               in_pits: bool, wet: bool = False) -> None:
        """One reading: laps done, the tread left per tyre (1.0 is new)."""
        if left is None:
            self.worn = self._mark = None
            return
        was, self.worn = self.worn, tuple(1.0 - x for x in left)
        now = statistics.mean(self.worn)
        if wet:
            self._rained = True
        elif was is not None and now < statistics.mean(was) - 0.02:
            self.verdict, self._judged = "", None       # a new set
            if self._rained:
                self._rates.clear()     # the other kind of tyre
            self._rained = False
        if self._lap is not None and laps < self._lap:
            self._rates.clear()
            self._mark = None
        if in_pits:
            self._mark = None                   # a change is no wear
        elif self._mark is None:
            if laps != self._lap:
                self._mark = (laps, now)
        elif laps > self._mark[0]:
            rate = (now - self._mark[1]) / (laps - self._mark[0])
            if 0.0 < rate < 0.2:
                self._rates.append(rate)
            self._mark = (laps, now)
        self._lap = laps

    @property
    def rate(self) -> Optional[float]:
        """The share of a tyre a lap takes; None until it is known."""
        if len(self._rates) < LEAST_LAPS:
            return None
        return statistics.median(self._rates)

    def call(self, stops: Sequence[int], flag: int, lap: float, cost: float,
             hyper: bool = False, into: float = 0.0) -> str:
        """`stops`: crossings from now to each stop still planned; `flag`: to the
        end; `into`: the share of this lap done. Judged once a lap, or when the
        number of stops changes: within a lap it only went back and forth."""
        rate = self.rate
        if self.worn is None or rate is None or not stops or self._rained:
            self.verdict, self._judged = "", None
            return ""
        if self._judged == (self._lap, len(stops)):
            return self.verdict
        self._judged = (self._lap, len(stops))
        more = rate * max(0.0, stops[0] - into)
        self.verdict = judge(
            statistics.mean(self.worn) + more, max(self.worn) + more, rate,
            [b - a for a, b in zip(stops, (*stops[1:], flag))], lap, cost,
            hyper, self.verdict)
        return self.verdict
