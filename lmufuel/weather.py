"""Wet or dry: which laps say something about the laps still to come.

Added 24 Dec 2026, from whole simulated races. The dash took the last laps
for all of the race: after rain it needed five laps to move the flag, a tyre
stop on a drying track was filled for wet laps (a second stop), and a shower at
Le Mans took 25 laps off a race that had them back an hour later.

LMU serves the wetness of the driving line and the rain; both are taken to run
from 0 to 1. RaceRoom serves neither: always dry, and nothing here does
anything. The limits below are chosen, not measured: the race log keeps the
figures to set them by.
"""
from __future__ import annotations

from typing import Optional

# The line is wet from this average wetness, and dry again under the other.
WET_FROM = 0.15
DRY_UNDER = 0.10
# Rain under this is none, and the line has to be this much drier than it was
# to be drying.
NO_RAIN = 0.02
DRIER = 0.02

# A shower in a dry race is taken to last this long from now. After that the
# lap times are the dry ones again.
SHOWER = 30 * 60.0

# A dry lap over a wet one is never less than this. In LMU's result files the
# wet laps of 14 races were 4 to 14% slower (24 Dec 2026); the first lap of a
# shower, on slicks, is far slower than that and says nothing of the rest.
LEAST_DRY_FACTOR = 0.85


class Sky:
    """Is the line wet, and is it drying?"""

    def __init__(self) -> None:
        self.wet = False
        self.known = False
        self._peak = 0.0
        self.drying = False
        self._at: Optional[float] = None
        self.seconds = {True: 0.0, False: 0.0}      # driven wet, driven dry

    def new_session(self) -> None:
        self._at = None
        self.seconds = {True: 0.0, False: 0.0}

    def update(self, elapsed: float, wetness: Optional[float],
               raining: Optional[float]) -> bool:
        """True when it has just turned from the one to the other."""
        if wetness is None:
            return False            # not served, or one reading dropped
        self.known = True
        if self._at is not None and elapsed > self._at:
            self.seconds[self.wet] += min(60.0, elapsed - self._at)
        self._at = elapsed
        was = self.wet
        self.wet = wetness >= (DRY_UNDER if was else WET_FROM)
        if not self.wet or (raining or 0.0) > NO_RAIN or raining is None:
            self._peak = wetness
            self.drying = False
        else:
            self._peak = max(self._peak, wetness)
            self.drying = self.drying or wetness <= self._peak - DRIER
        return self.wet != was

    @property
    def shower(self) -> bool:
        """Wet, in a race that has been dry for the most part."""
        return self.wet and self.seconds[False] > self.seconds[True]


def pace_ahead(remaining: float, pace: float, dry_factor: Optional[float],
               drying: bool, shower: bool) -> float:
    """What to multiply today's wet lap time by for the rest of the race.

    `dry_factor` is a dry lap over a wet one. On a drying line the rest is
    planned dry: more laps, and more burn a lap, so a fill that is a second
    or two longer at worst. A shower is planned to last `SHOWER`.
    """
    if not dry_factor or dry_factor >= 1.0 or pace <= 0:
        return 1.0
    if drying:
        return dry_factor
    if not shower or remaining <= SHOWER:
        return 1.0
    laps = SHOWER / pace + (remaining - SHOWER) / (pace * dry_factor)
    return remaining / laps / pace
