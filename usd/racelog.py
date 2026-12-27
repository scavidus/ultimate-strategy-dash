"""A record of every plan the app made, so a surprise can be diagnosed.

The first real race ended one lap longer than the odds allowed for, and the
only evidence was memory. This writes one JSON line every couple of seconds
with what the plan was built from - positions, paces, the stop count assumed
for the leader, the lane time in force - and an extra line the moment you
enter or leave the pits, which is what a measured pit loss needs.

Plain text, one file per session, small enough to keep forever:
%APPDATA%\\usd\\logs\\usd-<source>-<date>.jsonl
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Optional

from . import __version__


def default_log_dir() -> str:
    appdata = os.environ.get("APPDATA")
    base = os.path.join(appdata, "usd") if appdata else \
        os.path.join(os.path.expanduser("~"), ".config", "usd")
    return os.path.join(base, "logs")


class RaceLog:
    """Feed it readouts; it decides which are worth a line."""

    def __init__(self, directory: Optional[str] = None, every: float = 2.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.directory = directory or default_log_dir()
        self.every = every
        self._clock = clock
        self._last_write = float("-inf")
        self._last_in_pits: Optional[bool] = None
        # The stop and lane notes already written - the objects themselves,
        # not their ids, which a new note may reuse: each visit's goes in
        # once, on the first line after it is made.
        self._notes_written: dict[str, Any] = {}
        self._fh = None
        self.path: Optional[str] = None
        self.failed: Optional[str] = None    # why writing stopped, if it did

    def _open(self, source: str) -> bool:
        if self._fh is not None:
            return True
        if self.failed:
            return False
        try:
            os.makedirs(self.directory, exist_ok=True)
            tag = "".join(ch for ch in (source or "unknown") if ch.isalnum()) or "unknown"
            stamp = time.strftime("%Y%m%d-%H%M%S")
            self.path = os.path.join(self.directory, f"usd-{tag}-{stamp}.jsonl")
            self._fh = open(self.path, "a", encoding="utf-8")
            return True
        except OSError as exc:
            # A log that cannot be written must never take the overlay down.
            self.failed = str(exc)
            return False

    def record(self, r) -> bool:
        """Write a line for this readout if it is due. True if one was written."""
        now = self._clock()
        est = r.estimate
        in_pits = bool(getattr(est, "in_pits", False)) if est else None
        # An edge needs a previous state to be an edge against: the first
        # readout sets the baseline, it is not a "pit out".
        pit_edge = (in_pits is not None and self._last_in_pits is not None
                    and in_pits != self._last_in_pits)
        if not pit_edge and now - self._last_write < self.every:
            return False
        source = (r.source or "").split(" ")[0].split(":")[0]
        if not self._open(source):
            return False
        line = self.row(r)
        if pit_edge:
            line["event"] = "pit in" if in_pits else "pit out"
        for key in ("stop_note", "lane_note"):
            note = getattr(r, key, None)
            if note is not None and self._notes_written.get(key) is not note:
                line[key] = note           # not "lane": that is the lane in force
                self._notes_written[key] = note
        try:
            self._fh.write(json.dumps(line, separators=(",", ":")) + "\n")
            self._fh.flush()
        except OSError as exc:
            self.failed = str(exc)
            self.close()
            return False
        self._last_write = now
        self._last_in_pits = in_pits
        return True

    @staticmethod
    def row(r) -> dict[str, Any]:
        """Everything a post-mortem needs, flat, one line's worth."""
        out: dict[str, Any] = {
            "t": round(time.time(), 1),
            # Which version made the plan: a log read months later must say
            # which rules it was made under.
            "app": __version__,
            "ok": bool(r.ok),
            "slowest": [round(r.slowest[0], 2), r.slowest[1]]
            if getattr(r, "slowest", (0.0, ""))[1] else None,
            "status": r.status,
            "lane": getattr(r, "pit_lane_text", ""),
            # Tyres planned (key T) and the time charged for them: whether a
            # stop was planned long or short is unanswerable without it.
            "tyres": getattr(r, "tyre_text", "") if getattr(r, "tyres", False) else "",
        }
        est = r.estimate
        if est is not None:
            out.update({
                "elapsed": round(est.session_elapsed, 1),
                "remaining": round(est.time_remaining, 1),
                "clock_from": est.clock_from,
                "clock_raw": est.clock_raw,
                "flag": est.flag_fallen,
                "finished": est.finished,
                "my_frac": round(est.my_fraction, 4),
                "my_laps": est.my_laps_completed,
                "my_pace": _r(est.my_pace),
                "my_sigma": round(est.my_sigma, 2),
                "ld_frac": round(est.leader_fraction, 4),
                "ld_laps": est.leader_laps_completed,
                "ld_pace": _r(est.leader_pace),
                "ld_sigma": round(est.leader_sigma, 2),
                "ld_class": est.leader_class,
                "ld_stops": est.leader_stops_estimated,
                "ld_stops_basis": est.leader_stops_basis,
                "pit_window": est.pit_window,
                "ld_since_stop": est.leader_laps_since_stop,
                # What the game says has actually happened, so a prediction
                # can be checked against the event after the race.
                "ld_stops_done": est.leader_stops_done,
                "my_stops_done": est.my_stops_done,
                "ld_margin": _r(est.leader_stop_margin_laps, 2),
                "ld_stop_spent": _r(est.leader_stop_spent, 1),
                "ld_energy": _r(est.leader_energy, 2),
                "ld_burn": _r(est.leader_energy_per_lap, 3),
                "ld_name": est.leader_name,
                # The cars behind them: whether a change of lead at the last
                # stops was seen coming can only be checked against these.
                "rivals": [[c.name, c.laps, round(c.fraction, 3), _r(c.pace),
                            _r(c.energy, 1), _r(c.per_lap, 2), c.stops,
                            _r(c.margin, 1), _r(c.spent, 1)] for c in est.rivals],
                "burn_measured": _r(est.burn_measured, 3),
                # In % of a tank: what the last fill is for, if over your own.
                "class_burn": _r(getattr(est, "class_burn", None), 3),
                "burn_earlier": est.burn_from_earlier,
                "burn_game": est.burn_from_game,
                "laps_guess": est.laps_are_a_guess,
                "pace_est": bool(est.my_pace_estimated or est.leader_pace_estimated),
                "energy": round(est.energy, 2),
                "energy_per_lap": _r(est.energy_per_lap, 3),
                "fuel": round(est.fuel, 2),
                "ratio": _r(est.fuel_ratio, 4),
                # The ratio the car actually runs at, where it came from, and the
                # pit menu's: whether the API's live figure and the menu ever differ.
                "ratio_actual": _r(getattr(est, "burn_ratio", None), 3),
                "ratio_from": getattr(est, "burn_ratio_source", ""),
                "ratio_menu": _r(getattr(est, "menu_ratio", None), 3),
                # Which car the app thought it was planning for, and whose
                # tank it used. Six race logs could not answer "did it
                # recognise my LMP2?" because none of this was written down.
                "my_class": est.my_class,
                "unit": est.limit_unit,
                "tank": _r(est.limit_capacity, 1),
                "tank_from": est.limit_capacity_from,
                "in_pits": bool(est.in_pits),
                "i_lead": bool(est.i_am_leader),
            })
        snap = r.snapshot
        if snap is not None:
            out["track"] = snap.track_name
            out["session"] = snap.session_type
            # Damage: what the game says it takes, and what the menu is set to.
            # The limits in `weather` are chosen: this is to set them by.
            if snap.wetness is not None:
                out["wetness"] = round(snap.wetness, 3)
                out["raining"] = _r(snap.raining, 3)
                out["wet"] = ("drying" if est is not None and est.drying else
                              bool(est is not None and est.wet))
            out["repair_s"] = snap.repair_seconds
            out["repair_set"] = snap.repair_choice
            out["repair_pays"] = [_r(x, 2) if x is not None and x < 1e6 else None
                                  for x in (r.repair_pays, r.damage_loss)]
            out["repair_verdict"] = r.repair_verdict
            # New tyres: the tread left, and what was said of changing them.
            out["tyres_left"] = ([round(x, 3) for x in snap.tyres_left]
                                 if snap.tyres_left else None)
            out["tyre_advice"] = r.tyre_advice
            # What the game expects a lap to use: how good is that, per track?
            out["expected"] = [_r(snap.expected_energy, 3), _r(snap.expected_fuel, 3)]
        p = r.plan
        if p is not None:
            from .render import flag_by
            end = p.race_end
            out.update({
                "laps_to_flag": p.laps_to_flag,
                "rec_laps": p.recommended_laps,
                "p_extra": round(p.extra_lap_probability, 4),
                "tank_does": p.tank_does,
                "buffer": round(end.buffer, 1),
                "ld_finish_in": round(end.leader_finish_time - (est.session_elapsed if est else 0.0), 1),
                "flag_by": flag_by(end, est),
                "fill_to": round(p.fill_to, 2),
                "fill_exact": round(p.fill_to_exact, 2),
                "stop_s": round(p.stop_time, 1),
                "pit_loss": round(p.pit_loss, 1),
                "stops_after": p.stops_after,
                "stop_on": p.laps_before_stop,
                "dist": {str(k): round(v, 3) for k, v in p.lap_probabilities.items()},
            })
            if getattr(r, "pit_stop", False):
                # The plan above is the one held from pit entry, not this
                # frame's: an analysis must not read it as a fresh answer.
                out["held"] = True
            from .energy import stint_limit
            by = stint_limit(est) if est is not None else None
            if by is not None:
                # Fuel against energy: which runs out first, and on what burn.
                out["laps_ve"] = round(by.laps_energy, 2)
                out["laps_fuel"] = round(by.laps_fuel, 2)
                out["burn_ratio"] = round(by.burn_ratio, 3)
                out["menu_ratio"] = est.menu_ratio
            g = getattr(p, "strategy", None)
            if g is not None:
                out["stops_left"] = g.stops_left
                if g.save_step is not None:
                    out["save_step"] = g.save_step
                    out["save_step_laps"] = g.save_step_laps
                if g.save is not None:
                    out["save"] = [round(g.save.target_per_lap, 3),
                                   round(g.save.laps_per_stint, 2),
                                   g.save.feasible]
                if g.options:
                    # The ways to run it, which was called fastest, and
                    # whether THIS plan was built at that saving burn - a
                    # followed save must not read as a flat-out plan.
                    out["opts"] = [[o.save_laps, o.stops,
                                    round(o.target_per_lap, 3),
                                    round(o.net_seconds, 1)] for o in g.options]
                    out["best"] = g.best
                    out["follow_save"] = g.following_save
                    out["burn_now"] = round(g.now_per_lap, 3)
                    out["burn_normal"] = _r(getattr(r, "normal_burn", 0.0), 3)
                    out["burn_normal_from"] = getattr(r, "normal_from", "")
                if g.last_stop is not None:
                    out["last_fill"] = [g.last_stop.crossing,
                                        round(g.last_stop.fill_to, 1)]
        if r.alert:
            out["warn"] = r.alert[:120]      # what the strip showed
        return out

    def close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            finally:
                self._fh = None


def _r(value: Optional[float], places: int = 2) -> Optional[float]:
    return None if value is None else round(value, places)
