"""What the app has measured about your stops, kept from one race to the next.

Two things are worth remembering, because both are properties of something
that does not change between races, and both start every race on a guess:

- the pit lane loss at each track - the table works it out from the lane's
  length, and a track it does not know falls back on one figure for all;
- how long a tyre stop stands still, for each class you race.

Stored as JSON next to the config (`learned.json`), the last few samples of
each, so one odd stop is outvoted rather than remembered forever. A store
built without a path lives in memory only: that is what an engine with no
telemetry attached gets, so tests never touch the user's folder.
"""
from __future__ import annotations

import json
import os
import statistics
from typing import Optional

KEEP = 8          # samples kept per track or class


class LearnedStore:
    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path
        # "tyre_change" replaced "tyre_service", which held whole stop times
        # measured as if tyres and fuel ran together. Those are not tyre
        # change times, so the old key is not read and drops out on next save.
        self.data: dict = {"lane_loss": {}, "tyre_change": {}}
        if path and os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                for key in self.data:
                    if isinstance(loaded.get(key), dict):
                        self.data[key] = {
                            str(k): [float(x) for x in v if isinstance(x, (int, float))]
                            for k, v in loaded[key].items() if isinstance(v, list)}
            except (OSError, ValueError):
                pass            # a damaged file is a fresh start, not a crash

    def _add(self, kind: str, key: str, value: float) -> None:
        if not key:
            return
        values = self.data[kind].setdefault(key, [])
        values.append(round(float(value), 1))
        del values[:-KEEP]
        self._save()

    def _get(self, kind: str, key: str) -> Optional[tuple[float, int]]:
        values = self.data[kind].get(key) if key else None
        if not values:
            return None
        return round(statistics.median(values), 1), len(values)

    def _save(self) -> None:
        if not self.path:
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass                # remembering is a nicety; racing is not

    def lane_loss(self, track: str) -> Optional[tuple[float, int]]:
        """(median seconds, samples) for this track, if ever measured."""
        return self._get("lane_loss", track)

    def add_lane_loss(self, track: str, seconds: float) -> None:
        self._add("lane_loss", track, seconds)

    def tyre_change(self, car_class: str) -> Optional[tuple[float, int]]:
        """(median seconds, samples) the tyre change itself takes, per class."""
        return self._get("tyre_change", car_class)

    def add_tyre_change(self, car_class: str, seconds: float) -> None:
        self._add("tyre_change", car_class, seconds)


def default_learned_path(config_path: str) -> str:
    return os.path.join(os.path.dirname(config_path), "learned.json")
