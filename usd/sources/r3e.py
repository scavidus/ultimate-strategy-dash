"""RaceRoom Racing Experience, through its shared memory ("$R3E").

The game publishes it by itself: nothing to install. Every car is there,
with its place, laps, how far round the lap it is and whether it is in the
pit lane; only our own car has fuel. Some cars carry virtual energy too.
Class names are not in the memory, only class numbers: they are looked up in
the game's own `r3e-data.json`, and fall back to "class <id>".

What RaceRoom does differently, and what that means here:
- Time-based races may end with one more lap after the leader's first
  crossing past zero (`session_length_format` 2): `Snapshot.laps_after_clock`.
- Lap-based races (format 1) are not planned: `Snapshot.max_laps` says so.
- There is no fuel ratio and no expected burn; the pit menu says which tyres
  are marked for the stop, not for how long a repair takes.
"""
from __future__ import annotations

import ctypes
import json
import mmap
import os
import sys
from typing import Optional

from ..config import capacity_for_class
from ..model import CarSnapshot, RaceSetup, Snapshot
from . import r3elayout as L
from .base import SourceError, TelemetrySource

SESSIONS = {0: "PRACTICE1", 1: "QUALIFY", 2: "RACE1", 3: "WARMUP"}
GREEN, CHECKERED = 5, 6       # session_phase
TIME_BASED, LAP_BASED, TIME_AND_LAP = 0, 1, 2
FRONT_TYRES, REAR_TYRES = 4, 5    # pit_menu_state indices
FINISHED = 1                  # finish_status
WINDOW_CLOSED, WINDOW_COMPLETED = 1, 4    # pit_window_status: 0 is no window
# pitstop_status: two or four tyres still to be changed, served; -1 no such stop
TYRES_OWED, STOP_SERVED = {0: 2, 1: 4}, 2
FRONTS_ON, REARS_ON = 16, 32  # pit_action bits
IN_THE_BOX = 3                # pit_state

STEAM_DATA = os.path.join(
    os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    "Steam", "steamapps", "common", "raceroom racing experience", "Game",
    "GameData", "General", "r3e-data.json")


def load_class_names(path: Optional[str] = None) -> dict[int, str]:
    """{class id: name} from the game's data file; {} when it is not found."""
    try:
        with open(path or STEAM_DATA, encoding="utf-8") as fh:
            classes = json.load(fh).get("classes", {})
        return {int(v["Id"]): str(v["Name"]) for v in classes.values()
                if isinstance(v, dict) and "Id" in v and "Name" in v}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def tyres_marked(menu) -> Optional[int]:
    """Tyres marked for the next stop, 0-4; None when the menu says nothing."""
    front, rear = int(menu[FRONT_TYRES]), int(menu[REAR_TYRES])
    if front < 0 and rear < 0:
        return None
    return 2 * (front == 1) + 2 * (rear == 1)


def snapshot_from(s, class_names: dict[int, str], tank_capacity: float = 0.0,
                  tank_capacities: Optional[dict] = None) -> Optional[Snapshot]:
    """A `Snapshot` from one copy of the shared memory, or None when there is
    no session to plan (menus, replays, no car)."""
    if s.game_in_menus == 1 or s.game_in_replay == 1 or s.num_cars <= 0:
        return None

    def name_of(class_id: int) -> str:
        return class_names.get(class_id, f"class {class_id}" if class_id > 0 else "")

    mine = s.vehicle_info.slot_id
    track_length = float(s.layout_length)
    cars = []
    for d in s.drivers[:min(int(s.num_cars), L.NUM_DRIVERS)]:
        me = d.info.slot_id == mine
        last = float(s.lap_time_previous_self) if me else float(
            d.sector_time_previous_self[2])
        best = float(s.lap_time_best_self) if me else float(
            d.sector_time_best_self[2])
        fraction = float(d.lap_distance_fraction)
        cars.append(CarSnapshot(
            slot_id=int(d.info.slot_id),
            driver=L.text(d.info.name),
            car_class=name_of(int(d.info.class_id)),
            place_overall=max(0, int(d.place)),
            place_in_class=max(0, int(d.place_class)),
            is_player=me,
            laps_completed=max(0, int(d.completed_laps)),
            lap_distance=max(0.0, float(d.lap_distance)),
            last_lap_time=last if last > 0 else -1.0,
            best_lap_time=best if best > 0 else -1.0,
            in_pits=int(d.in_pitlane) == 1,
            pit_state=max(0, int(s.pit_state)) if me else 0,
            finished=int(d.finish_status) == FINISHED,
            retired=int(d.finish_status) > FINISHED,
            stops_completed=int(d.num_pitstops),
            energy_pct=(float(d.virtual_energy) * 100.0
                        if float(d.virtual_energy) >= 0 else None),
            lap_fraction_direct=fraction if 0.0 <= fraction <= 1.0 else None,
        ))
    if not any(c.is_player for c in cars):
        return None

    my_class = name_of(int(s.vehicle_info.class_id))
    capacity, capacity_from = capacity_for_class(
        my_class, tank_capacities or {}, tank_capacity)
    if s.fuel_capacity > 0:
        capacity, capacity_from = float(s.fuel_capacity), "car"
    energy = None
    if s.virtual_energy_capacity > 0 and s.virtual_energy_left >= 0:
        energy = 100.0 * float(s.virtual_energy_left) / float(s.virtual_energy_capacity)

    fmt = int(s.session_length_format)
    remaining = float(s.session_time_remaining)
    if int(s.session_phase) >= CHECKERED:
        # The clock then counts down the time until the session closes:
        # 59.6 s once the leader was home (Spa, 21 Dec 2026).
        remaining = 0.0
    duration = float(s.session_time_duration)
    status, end = int(s.pit_window_status), int(s.pit_window_end)
    must_stop = WINDOW_CLOSED <= status <= WINDOW_COMPLETED and end > 0
    window = None
    if must_stop and fmt != LAP_BASED and duration > 0:
        # In minutes of the race clock. The simulation time runs from before
        # the start: 18 s ahead of it at Zandvoort.
        gone = duration - remaining
        window = (60.0 * max(0, int(s.pit_window_start)) - gone, 60.0 * end - gone)
    served = next(int(d.pitstop_status) for d in s.drivers
                  if d.info.slot_id == mine)
    return Snapshot(
        session_elapsed=float(s.player.game_simulation_time),
        session_end_time=duration if duration > 0 else 0.0,
        session_time_remaining=max(0.0, remaining),
        clock_raw={"phase": int(s.session_phase), "format": fmt,
                   "remaining": round(remaining, 2), "duration": duration,
                   "laps": int(s.number_of_laps),
                   "fuel_use": int(s.fuel_use_active),
                   # `served` has not been seen in a race yet: here to check.
                   "window": [status, int(s.pit_window_start), end],
                   "served": served, "action": int(s.pit_action),
                   "min_stop": [round(float(s.pit_min_duration_total), 1),
                                round(float(s.pit_min_duration_left), 1)]},
        max_laps=(int(s.number_of_laps) if fmt == LAP_BASED
                  and s.number_of_laps > 0 else 0),
        laps_after_clock=1 if fmt == TIME_AND_LAP else 0,
        track_name=track_name(s),
        track_length=track_length if track_length > 0 else 0.0,
        session_type=SESSIONS.get(int(s.session_type), ""),
        green_flag=int(s.session_phase) >= GREEN,
        fuel=max(0.0, float(s.fuel_left)),
        fuel_is_reported=s.fuel_left >= 0,
        fuel_capacity=capacity,
        fuel_capacity_from=capacity_from,
        virtual_energy=energy,
        has_energy=energy is not None,
        pit_menu_tyres=tyres_marked(s.pit_menu_state),
        must_stop=must_stop,
        pit_window=window,
        # Status 3 is only "stopped": it showed for a stop without tyres.
        stop_served=(True if served == STOP_SERVED or status == WINDOW_COMPLETED
                     else False if served >= 0 else None),
        stop_tyres=TYRES_OWED.get(served) if must_stop else None,
        box_left=(max(0.0, float(s.pit_total_duration - s.pit_elapsed_time))
                  if s.pit_state == IN_THE_BOX and s.pit_total_duration > 0
                  and s.pit_elapsed_time >= 0 else None),
        # Counts down from the pit lane entry, through the box, to 0.0 (seen at
        # Zandvoort, 24 Dec 2026). The crew lets go before it is over.
        min_stop=max(0.0, float(s.pit_min_duration_total)),
        min_stop_left=(float(s.pit_min_duration_left)
                       if s.pit_min_duration_total > 0 and s.in_pitlane == 1
                       and s.pit_min_duration_left >= 0 else None),
        axles_in_hand=tuple(name for name, bit in (("front", FRONTS_ON),
                                                   ("rear", REARS_ON))
                            if s.pit_action > 0 and s.pit_action & bit),
        others_fuel_unseen=True,
        menu_adds=True,
        cars=cars,
        source="r3e",
    )


def setup_from(s, class_names: dict[int, str]) -> Optional[RaceSetup]:
    """The race about to start, or None when this is not its setup screen.

    Seen at Zandvoort (23 Dec 2026): in the menus, no cars yet, and all of the
    race's own figures there already. In litres, against the clock.
    """
    if (s.game_in_menus != 1 or s.game_in_replay == 1
            or SESSIONS.get(int(s.session_type)) != "RACE1"
            or not 0 < s.session_phase < GREEN
            or int(s.session_length_format) == LAP_BASED
            or s.session_time_duration <= 0 or s.fuel_capacity <= 0
            or s.virtual_energy_capacity > 0 or s.fuel_use_active == 0):
        return None
    class_id = int(s.vehicle_info.class_id)
    status, end = int(s.pit_window_status), int(s.pit_window_end)
    return RaceSetup(
        track_name=track_name(s),
        car_class=class_names.get(class_id, f"class {class_id}" if class_id > 0 else ""),
        duration=float(s.session_time_duration),
        capacity=float(s.fuel_capacity), fuel=max(0.0, float(s.fuel_left)),
        expected_fuel=max(0.0, float(s.fuel_per_lap)),
        min_stop=max(0.0, float(s.pit_min_duration_total)),
        laps_after_clock=1 if int(s.session_length_format) == TIME_AND_LAP else 0,
        pit_window=((60.0 * max(0, int(s.pit_window_start)), 60.0 * end)
                    if WINDOW_CLOSED <= status <= WINDOW_COMPLETED and end > 0
                    else None))


def track_name(s) -> str:
    return " - ".join(x for x in (L.text(s.track_name), L.text(s.layout_name)) if x)


class R3eSource(TelemetrySource):
    """Reads RaceRoom's shared memory, after checking its layout."""

    name = "r3e"

    def __init__(self, tank_capacity: float = 0.0,
                 tank_capacities: Optional[dict] = None,
                 data_file: Optional[str] = None) -> None:
        self.tank_capacity = tank_capacity
        self.tank_capacities = dict(tank_capacities or {})
        self.data_file = data_file
        self.class_names: dict[int, str] = {}
        self._mm = None
        self.notes: list[str] = []
        self.setup: Optional[RaceSetup] = None      # by the last `read`

    def open(self) -> None:
        if sys.platform != "win32":
            raise SourceError("RaceRoom's shared memory is only on Windows")
        size = ctypes.sizeof(L.Shared)
        try:
            self._mm = mmap.mmap(-1, size, tagname=L.NAME, access=mmap.ACCESS_READ)
        except OSError as exc:
            raise SourceError(f"RaceRoom is not running ({exc})") from exc
        head = self._head()
        if not (head.version_major or head.version_minor):
            # Windows hands out an empty map when nobody made one.
            self.close()
            raise SourceError("RaceRoom is not running")
        problems = L.layout_problems(head)
        if problems:
            self.close()
            raise SourceError("RaceRoom's shared memory is not the layout this "
                              "was built for: " + "; ".join(problems))
        self.class_names = load_class_names(self.data_file)
        if not self.class_names:
            self.notes.append("RaceRoom's r3e-data.json not found: classes "
                              "are shown by number")

    def _head(self):
        self._mm.seek(0)
        return L.Head.from_buffer_copy(self._mm.read(ctypes.sizeof(L.Head)))

    def _shared(self):
        self._mm.seek(0)
        return L.Shared.from_buffer_copy(self._mm.read(ctypes.sizeof(L.Shared)))

    def read(self) -> Optional[Snapshot]:
        if self._mm is None:
            raise SourceError("source not opened")
        s = self._shared()
        self.setup = None
        if s.version_major != L.VERSION_MAJOR:
            return None             # the game is between states
        self.setup = setup_from(s, self.class_names)
        return snapshot_from(s, self.class_names, self.tank_capacity,
                             self.tank_capacities)

    def validate(self) -> tuple[bool, list[str]]:
        try:
            snap = self.read()
        except Exception as exc:
            return False, [f"could not read RaceRoom's memory: {exc}"]
        if snap is None:
            return True, []         # in the menus: nothing wrong yet
        problems = []
        if not 500.0 <= snap.track_length <= 30000.0:
            problems.append(f"track length {snap.track_length:.0f} m")
        if not 0.0 <= snap.fuel <= 500.0:
            problems.append(f"fuel {snap.fuel:.1f} L")
        return not problems, problems

    def close(self) -> None:
        if self._mm is not None:
            self._mm.close()
        self._mm = None

    def describe(self) -> str:
        return "RaceRoom shared memory"
