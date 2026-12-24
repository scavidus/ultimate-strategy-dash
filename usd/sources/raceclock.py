"""The race clock: the race's length counted from the GREEN FLAG.

Both sources give a session time that starts with the formation lap and a
race length. `length - session time` was taken for the time left, so the app
reached zero a formation lap early and the owner ran out a lap short (Watkins
Glen, 15 Dec 2026). In the game's own result files the winner's finish is
never short of the length counted from the green, and twice within two
seconds of it.

Which green: each class gets its own, some seconds apart. The race starts on
the FIRST - the game's log has the race phase turn green with it - so it is
read off the class of the overall leader, not off yours.

There is no typical formation lap to fall back on: the same files have it
anywhere from 50 to 277 seconds. What is used instead, best first:

- "lap start": on lap one a car's `lapStartET` IS its green, and on lap two
  it is the green plus one lap time;
- "green seen": the phase went from formation to green while we watched;
- "remembered": seen by this app earlier in this race, before a restart;
- "lap history": the start of a car's lap less all its laps before it;
- "game": the game's own countdown;
- "estimated": no car has lapped faster than the best of its class, so the
  green was no later than lap start less laps x that best. The latest it can have been:
  a race that may be a little too long, never one too short.
"""

from __future__ import annotations

import json
import os
import statistics
import time
from typing import Any, Callable, Optional

from ..model import CarSnapshot

GREEN = 5                     # gamePhase: below it the race has not started
PAUSED = 9                    # gamePhase, also before you press Drive
LONGEST_FORMATION = 1800.0    # beyond this it is a misreading
LATEST_GREEN = 300.0          # the estimate's limit; the longest seen is 277
EARLIEST_GREEN = 10.0         # under this it is the session's start again
AGREE = 0.5                   # seconds two cars' greens may differ, one class
HISTORY_EVERY = 10.0          # seconds between tries at the lap history
HISTORY_TRIES = 12


class RaceClock:
    def __init__(self, wall: Callable[[], float] = time.time) -> None:
        self.path: Optional[str] = None     # None: remembers nothing on disk
        self._wall = wall
        self._reset()

    def _reset(self) -> None:
        self.green: Optional[float] = None
        self.basis = ""
        self._last: Optional[float] = None
        self._forming_at: Optional[float] = None
        self._looked = False
        self._latest: Optional[float] = None
        self._tried_at: Optional[float] = None
        self._tries = 0

    def remaining(self, elapsed: float, length: float, phase: Optional[int],
                  left: Optional[float] = None, track: str = "",
                  cars: Optional[list[CarSnapshot]] = None,
                  history: Optional[Callable[[], Any]] = None,
                  ) -> tuple[float, str]:
        """(seconds left on the race clock, where the green flag came from)."""
        if self._last is not None and elapsed < self._last - 5.0:
            self._reset()                   # a new session
        self._last = elapsed
        # Not started, or paused before the green: a clock standing at the
        # race's length for minutes is no broken one (24 Dec 2026).
        waiting = phase == PAUSED and self.green is None and (
            elapsed <= 0.0 or self._forming_at is not None)
        if phase is not None and (0 <= phase < GREEN or waiting):
            self._forming_at, self.green = elapsed, None
            self.basis = "formation"
            return length, self.basis       # it has not started running

        cars = cars or []
        if self.green is None or self.basis == "green seen":
            at = self._from_lap_one(cars, elapsed)
            if at is not None:
                self._found(at, "lap start", length, track)
        if (self.green is None and self._forming_at is not None
                and elapsed - self._forming_at < 20.0):
            self._found(elapsed, "green seen", length, track)
        if self.green is None and self.path and not self._looked:
            self._looked = True
            self._recall(elapsed, length, track)
        if self.green is None and history is not None:
            at = self._from_history(cars, elapsed, history)
            if at is not None:
                self._found(at, "lap history", length, track)
        if self.green is None:
            latest = self._latest_green(cars, elapsed)
            if phase == GREEN and left is not None and left > 0.0:
                told = elapsed + left - length
                if self._sane(told, elapsed) and told <= latest + 1.0:
                    self._found(told, "game", length, track)
            if self.green is None:
                self.basis = "estimated"
                return max(0.0, latest + length - elapsed), self.basis
        return max(0.0, self.green + length - elapsed), self.basis

    # -- where the green was -------------------------------------------------

    def _sane(self, green: float, elapsed: float) -> bool:
        return (EARLIEST_GREEN <= green <= min(elapsed + 1.0, LONGEST_FORMATION)
                and (self._forming_at is None or green >= self._forming_at - 5.0))

    @staticmethod
    def _first_class(cars: list[CarSnapshot]) -> list[CarSnapshot]:
        """The cars that had the first green: the overall leader's class."""
        first = min((c for c in cars if c.place_overall > 0),
                    key=lambda c: c.place_overall, default=None)
        return [c for c in cars if first is not None
                and c.car_class == first.car_class]

    def _from_lap_one(self, cars: list[CarSnapshot],
                      elapsed: float) -> Optional[float]:
        seen = []
        for c in self._first_class(cars):
            if c.lap_start_et <= 0.0:
                continue
            if c.laps_completed == 0:
                seen.append(c.lap_start_et)
            elif c.laps_completed == 1 and c.last_lap_time > 0.0:
                seen.append(c.lap_start_et - c.last_lap_time)
        return self._agreed([g for g in seen if self._sane(g, elapsed)],
                            need=1)

    @staticmethod
    def _agreed(greens: list[float], need: int) -> Optional[float]:
        """The middle one, if enough cars and half of them all say the same."""
        if not greens:
            return None
        mid = statistics.median_low(greens)
        same = sum(1 for g in greens if abs(g - mid) <= AGREE)
        return mid if same >= need and 2 * same >= len(greens) else None

    def _from_history(self, cars: list[CarSnapshot], elapsed: float,
                      history: Callable[[], Any]) -> Optional[float]:
        if self._tries >= HISTORY_TRIES or (
                self._tried_at is not None
                and elapsed - self._tried_at < HISTORY_EVERY):
            return None
        self._tried_at, self._tries = elapsed, self._tries + 1
        try:
            laps = lap_times(history())
        except Exception:
            return None                  # not served: the rest still works
        greens = []
        for c in self._first_class(cars):
            times = laps.get(c.slot_id, [])
            if (c.lap_start_et > 0.0 and len(times) == c.laps_completed > 0
                    and all(t > 0.0 for t in times)):
                greens.append(c.lap_start_et - sum(times))
        # The layout of the history is not documented: two cars giving the
        # same green to half a second cannot be a misreading.
        return self._agreed([g for g in greens if self._sane(g, elapsed)],
                            need=2)

    def _latest_green(self, cars: list[CarSnapshot], elapsed: float) -> float:
        found = [min(elapsed, LATEST_GREEN) if self._latest is None
                 else self._latest]
        # The best of the class, not the car's own: a cut lap does not count
        # as a best, and a car with three of those was faster than its own.
        best: dict[str, float] = {}
        for c in cars:
            if c.best_lap_time > 0.0:
                best[c.car_class] = min(c.best_lap_time,
                                        best.get(c.car_class, c.best_lap_time))
        for c in cars:
            if c.laps_completed > 0 and c.lap_start_et > 0.0 \
                    and c.car_class in best:
                at = c.lap_start_et - c.laps_completed * best[c.car_class]
                if at >= EARLIEST_GREEN:
                    found.append(at)
        self._latest = min(found)
        return self._latest

    # -- across a restart ----------------------------------------------------

    def _found(self, green: float, basis: str, length: float,
               track: str) -> None:
        self.green, self.basis = green, basis
        if not self.path or self._last is None:
            return
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump({"track": track, "length": length,
                           "green": round(green, 2), "elapsed": self._last,
                           "wall": self._wall()}, fh)
        except OSError:
            pass

    def _recall(self, elapsed: float, length: float, track: str) -> None:
        """The green this app saw before it was restarted, if it is the same
        race: the session has run on by as much as the wall clock has."""
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            ran = elapsed - float(d["elapsed"])
            passed = self._wall() - float(d["wall"])
            # Never faster than the wall; slower by a pause.
            if (d["track"] == track and abs(float(d["length"]) - length) < 1.0
                    and ran >= 0.0 and -600.0 <= ran - passed <= 10.0):
                self.green, self.basis = float(d["green"]), "remembered"
        except (OSError, ValueError, KeyError, TypeError):
            pass


def lap_times(data: Any) -> dict[int, list[float]]:
    """Lap times per slot, from `/rest/watch/standings/history`.

    Rows with a `lapTime`, either in one list or in a list per car; the car
    is the row's `slotID`, or failing that the name its list goes under.
    """
    out: dict[int, list[float]] = {}

    def walk(node: Any, slot: Any) -> None:
        if isinstance(node, dict):
            if "lapTime" in node:
                try:
                    key = int(node.get("slotID", slot))
                    out.setdefault(key, []).append(float(node["lapTime"]))
                except (TypeError, ValueError):
                    pass
                return
            for name, value in node.items():
                walk(value, name)
        elif isinstance(node, list):
            for value in node:
                walk(value, slot)

    walk(data, None)
    return out
