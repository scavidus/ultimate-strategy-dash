"""What damage costs you a lap, measured, and whether a repair wins that back.

Your own clean laps before the hit against those since, in one stint. In 2,235
hits of stored Le Mans Ultimate races, judged after three laps, "not worth it"
was right 97 times in 100 and "pays off" two in three: hence LIKELY. Taking the
pace of the rest of the field off made neither better. "Pays off" is only said of
a repair up to `LONG_REPAIR` at a stop made anyway: there it won 31 s on average;
with a stop extra, or for 113 s, it was right 15 times in 34 and mostly lost time.
"""

from __future__ import annotations

import statistics
from collections import deque
from typing import Optional

LEAST_LAPS = 3          # clean laps wanted on either side of the hit
NOT_WORTH, PAYS = 1.5, 2.0      # standard errors clear of the break-even
LEAST_SCATTER = 0.3     # seconds: three laps can be alike by chance
LONG_REPAIR = 60.0      # seconds
SLOW_LAP = 1.15         # x the usual lap: a spin or a yellow, not your pace
SAVING = 0.98           # burning less than this share of before is saving fuel


class DamageWatch:
    def __init__(self) -> None:
        self.start_over()

    def start_over(self) -> None:
        self.before: deque = deque(maxlen=10)       # (lap time, burn or None)
        self.since: deque = deque(maxlen=10)
        self.repair = 0.0
        self.verdict = ""       # "", "no" or "yes"
        self._lap: Optional[int] = None
        self._dirty = True      # the lap under way is no measure

    def update(self, laps: int, lap_time: float, in_pits: bool,
               repair: Optional[float], burn: Optional[float] = None) -> None:
        """One reading: laps done, the last lap's time, the repair in seconds."""
        if self._lap is None or laps < self._lap:
            self._lap = laps
        if in_pits:
            # Other tyres and another load after it: nothing to compare with.
            hurt = self.repair
            self.start_over()
            self._lap, self.repair = laps, hurt
        elif laps > self._lap:
            clean = laps == self._lap + 1 and not self._dirty and laps > 1
            self._lap, self._dirty = laps, False
            if clean and lap_time > 0:
                (self.since if self.repair else self.before).append((lap_time, burn))
        if repair is None:
            return
        if repair > self.repair + 0.5:
            self.since.clear()          # hit, or hit again
            self.verdict, self._dirty = "", True
        elif repair <= 0.0 < self.repair:
            self.start_over()           # repaired
            self._lap = laps
        self.repair = repair

    def _clean(self) -> tuple[list, list]:
        times = [t for t, _ in (*self.before, *self.since)]
        if not times:
            return [], []
        limit = SLOW_LAP * statistics.median(times)
        return tuple([lap for lap in laps if lap[0] <= limit]
                     for laps in (self.before, self.since))

    @property
    def loss(self) -> Optional[float]:
        """Seconds a lap slower than before the hit; None until it is known."""
        before, since = self._clean()
        if not self.repair or min(len(before), len(since)) < LEAST_LAPS:
            return None
        return (statistics.median(t for t, _ in since)
                - statistics.median(t for t, _ in before))

    def judge(self, pays: Optional[float], extra_stop: bool = False) -> str:
        """"no", "yes" or "" (cannot tell) against a break-even of `pays` a lap.

        Once said it stands until the loss itself is on the other side of the
        break-even, or it would come and go with every lap.
        """
        loss = self.loss
        if loss is None or pays is None:
            self.verdict = ""
            return ""
        before, since = self._clean()
        spread = statistics.pstdev([t for t, _ in before] + [t - loss for t, _ in since])
        error = (1.25 * max(LEAST_SCATTER, spread)
                 * (1 / len(before) + 1 / len(since)) ** 0.5)
        if pays - loss > NOT_WORTH * error:
            self.verdict = "no"
        elif extra_stop or self.repair > LONG_REPAIR or self._saving(before, since):
            self.verdict = "no" if self.verdict == "no" and loss <= pays else ""
        elif loss - pays > PAYS * error:
            self.verdict = "yes"
        elif (self.verdict == "no") == (loss > pays):
            self.verdict = ""
        return self.verdict

    @staticmethod
    def _saving(before: list, since: list) -> bool:
        """Slower because you save fuel: that is not the damage."""
        a, b = ([u for _, u in laps if u] for laps in (before, since))
        return bool(a and b) and statistics.median(b) < SAVING * statistics.median(a)
