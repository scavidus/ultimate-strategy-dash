"""Plain data structures shared between telemetry sources, maths and UI.

Nothing in here knows about rFactor2 shared memory, HTTP or tkinter: sources
produce a `Snapshot`, everything downstream consumes one.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CarSnapshot:
    """One car as seen at a single instant."""

    slot_id: int
    driver: str = ""
    vehicle: str = ""
    car_class: str = ""
    place_overall: int = 0
    place_in_class: int = 0
    is_player: bool = False
    laps_completed: int = 0
    # Distance travelled along the current lap, in metres.
    lap_distance: float = 0.0
    last_lap_time: float = -1.0
    best_lap_time: float = -1.0
    # Session time at which the current lap started (-1 if unknown).
    lap_start_et: float = -1.0
    in_pits: bool = False
    pit_state: int = 0
    finished: bool = False           # took the flag
    retired: bool = False            # out of the race, or disqualified
    # Stops this car has completed, as the game counts them (-1 = not
    # reported). Cumulative, so it covers stops made before the app was
    # started or while it was looking elsewhere, which watching the pit lane
    # go by cannot.
    stops_completed: int = -1
    # The game's own estimate of a lap here, in seconds (-1 = not reported).
    # Something to plan with before anyone has actually turned one. Whether
    # it is per car or one figure for the session is not guaranteed, so the
    # estimator checks rather than assuming - see `Estimator._per_car_estimates`.
    estimated_lap_time: float = -1.0
    # How full this car's energy tank is, 0-100, or None when the source
    # does not say. Virtual energy where it is reported, fuel as a fraction
    # of the car's own capacity where it is not: both answer the question
    # this is here for - how much of a stint has this car got left - without
    # needing to know its fuel ratio, which we can only read for our own car.
    energy_pct: Optional[float] = None
    # Time into the lap (-1 = not reported). From the game this is a place on
    # ITS reference lap, `estimated_lap_time` long and the same for all cars,
    # not seconds since the line. The maths wants the fraction of a LAP TIME
    # still to run, which this over that gives - see
    # `estimator.lap_fraction_of`, and the warning attached to the next field.
    time_into_lap: float = -1.0
    # Some sources report how far through the lap a car is directly, without
    # ever telling us how long the track is.
    #
    # Never compute this as `time into lap / LAST lap time`. That ratio hits
    # 1.0 the moment the current lap runs longer than the previous one and
    # stays there, so a car on a slow lap reads as being at the line when it
    # still has fifteen seconds to run. It cost a race: see rule 17.
    lap_fraction_direct: Optional[float] = None

    def lap_fraction(self, track_length: float) -> float:
        """How far around the current lap this car is, as 0.0 - 1.0."""
        if self.lap_fraction_direct is not None:
            return min(max(self.lap_fraction_direct, 0.0), 1.0)
        if track_length <= 0:
            return 0.0
        return min(max(self.lap_distance / track_length, 0.0), 1.0)

    def has_position(self, track_length: float) -> bool:
        return self.lap_fraction_direct is not None or track_length > 0


def lap_limit(served: object) -> int:
    """The laps a race is over, 0 for a race against the clock.

    LMU serves "no limit" as the largest number that fits (4294967295 from its
    web pages, 2147483647 in shared memory), not as nothing.
    """
    try:
        laps = float(served)                    # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return int(laps) if 0 < laps < 100000 else 0


def ends_on_the_clock(session_type: str) -> bool:
    """Practice, qualifying, warm-up, test day: no leader to wait for.

    The REST field reads "PRACTICE1" (seen live, 15 Dec 2026); the shared
    memory gives a number, 0 test day, 1-4 practice, 5-8 qualifying, 9 warm-up
    and 10 up a race. Anything not recognised is treated as a race.
    """
    text = str(session_type or "").strip().upper()
    if text.isdigit():
        return int(text) < 10
    return text.startswith(("PRACTICE", "QUAL", "WARM", "TEST"))


@dataclass
class RaceSetup:
    """The race about to start, from the screen where you set the fuel."""

    track_name: str
    car_class: str
    duration: float                 # seconds
    capacity: float                 # litres
    fuel: float
    expected_fuel: float = 0.0      # the game's own burn a lap
    laps_after_clock: int = 0
    # Of an obligatory stop, seconds from the start; None without one.
    pit_window: Optional[tuple[float, float]] = None
    # Seconds that stop has to last from pit lane entry to exit; 0.0 for none.
    min_stop: float = 0.0
    unit: str = "L"                 # what `capacity`, `fuel` and the burn are in
    # Set by LMU only, which has a grid to look at: the game's own lap time
    # for your car, and every class in the race.
    game_pace: float = 0.0
    classes: tuple = ()


@dataclass
class Snapshot:
    """Everything the strategy maths needs, at one instant."""

    # Session clock.
    session_elapsed: float = 0.0      # since the session began, formation lap included
    session_end_time: float = 0.0     # scheduled race duration in seconds
    session_time_remaining: float = 0.0
    # Where the race clock's start came from (`sources.raceclock`): "" when
    # the source's own clock is used as it is.
    clock_from: str = ""
    # The game's clock fields as they came, for the race log.
    clock_raw: dict = field(default_factory=dict)
    max_laps: int = 0                 # >0 only for lap-limited races
    # Laps the leader runs after the first crossing past zero before the
    # flag: 0 in LMU, 1 in a RaceRoom race "time + 1 lap".
    laps_after_clock: int = 0
    track_name: str = ""
    track_length: float = 0.0         # metres
    session_type: str = ""
    green_flag: bool = True

    # Player car physics.
    fuel: float = 0.0                 # litres in the tank right now
    fuel_capacity: float = 0.0        # litres, 0 if unknown
    # Where that capacity came from: "car" when telemetry reported it, the
    # matched class name when it came from `tank_capacities`, or "config".
    # On screen, so that a tank size meant for another car is visible rather
    # than quietly halving every number.
    fuel_capacity_from: str = ""
    # Virtual energy, 0-100%. This is what actually limits an LMGT3 stint;
    # litres follow from it via the garage's fuel ratio. None when the source
    # cannot supply it and no ratio is known to derive it.
    virtual_energy: Optional[float] = None
    # True when `fuel` is what the game reported, False when we worked it out
    # from VE and the ratio. Derived litres must never be fed back in as
    # evidence about the ratio: that would confirm whatever we already assumed.
    fuel_is_reported: bool = False
    # Does this car have virtual energy at all? None: the class decides
    # (`estimator.limited_by_fuel`). RaceRoom says so per car.
    has_energy: Optional[bool] = None
    fuel_ratio: Optional[float] = None   # litres per 1% VE, when the source knows
    # Tyres the pit menu is set to change at the next stop, 0-4. None when the
    # menu could not be read; no tyres are planned then.
    pit_menu_tyres: Optional[int] = None
    # The tread left on your tyres, front left to rear right, 1.0 is new. None
    # when the game does not say (RaceRoom: not read, what it costs is not known).
    tyres_left: Optional[tuple[float, float, float, float]] = None
    # The race obliges everybody to stop once (RaceRoom's pit window).
    must_stop: bool = False
    # Seconds from now until that window opens and closes; None without one.
    pit_window: Optional[tuple[float, float]] = None
    # Has the player made that stop? None when the source does not say.
    stop_served: Optional[bool] = None
    # The tyres that stop has to change, 2 or 4; None when not said.
    stop_tyres: Optional[int] = None
    # Whose tyres are being changed right now: "front", "rear".
    axles_in_hand: tuple[str, ...] = ()
    # Seconds the game says the stop under way still takes, None when it is
    # not in the box or does not say.
    box_left: Optional[float] = None
    # Seconds the obligatory stop has to last, pit lane entry to exit (0.0: no
    # such rule), and what is left of them while you are in the lane.
    min_stop: float = 0.0
    min_stop_left: Optional[float] = None
    # Nobody else's fuel is served, though every car's stops are (RaceRoom).
    others_fuel_unseen: bool = False
    # The pit menu asks for the litres to ADD, not the level to fill to.
    menu_adds: bool = False
    # Seconds the game says repairing the car's damage takes, 0 when there is
    # none, None when it does not say. Fixed time, random crew delay excluded.
    repair_seconds: Optional[float] = None
    # What the pit menu's DAMAGE row is set to: "clean" (nothing to repair),
    # "none" (damaged, Do Not Repair), "body", "all"; None when unreadable.
    repair_choice: Optional[str] = None
    # What the game expects a lap to use, in %VE and in litres, before you
    # have driven one; 0.0 when it does not say.
    expected_energy: float = 0.0
    expected_fuel: float = 0.0
    scheduled_stops: int = 0
    # How wet the driving line is on average and how hard it rains, 0-1; None
    # when the game does not say (RaceRoom).
    wetness: Optional[float] = None
    raining: Optional[float] = None

    cars: list[CarSnapshot] = field(default_factory=list)

    source: str = ""
    stale: bool = False
    # How fast the session clock runs relative to wall time. 1.0 for the real
    # game; the simulator sets its compression factor so the clock check can
    # still tell a healthy clock from a broken one.
    clock_scale: float = 1.0

    @property
    def repair_booked(self) -> Optional[float]:
        """Seconds of repair the next stop will do; None when it does none.

        0.0 means a repair is set but the game has not said how long it is.
        """
        if self.repair_choice == "none":
            return None
        if self.repair_seconds:
            return self.repair_seconds
        return 0.0 if self.repair_choice in ("body", "all") else None

    @property
    def player(self) -> Optional[CarSnapshot]:
        for car in self.cars:
            if car.is_player:
                return car
        return None

    @property
    def leader(self) -> Optional[CarSnapshot]:
        """The overall race leader: the car whose flag ends the race.

        Deliberately class-agnostic - in a multi-class endurance race the
        chequered flag is shown when the fastest car overall comes round,
        whatever class it is in.
        """
        running = [c for c in self.cars if not c.finished and not c.retired]
        pool = running or self.cars
        if not pool:
            return None
        placed = [c for c in pool if c.place_overall > 0]
        if placed:
            return min(placed, key=lambda c: c.place_overall)
        # No positions reported - fall back to furthest along the race.
        return max(pool, key=lambda c: (c.laps_completed, c.lap_distance))
