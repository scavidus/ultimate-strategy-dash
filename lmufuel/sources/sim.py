"""A simulated endurance race.

Exists so the maths and the display can be exercised end to end without the
game running - and so you can rehearse a last-stop call before you have to make
one for real.  Time can be compressed, so a six hour race plays out in a minute.

The cars run on virtual energy, like the real thing: the tank is 100% whatever
the car, and litres follow from the fuel ratio.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Optional

from ..energy import DEFAULT_REFUEL_RATE, VE_FULL
from ..model import CarSnapshot, Snapshot
from .base import TelemetrySource


@dataclass
class SimCar:
    slot_id: int
    driver: str
    car_class: str
    base_lap: float
    sigma: float
    ve_per_lap: float          # % of the energy tank used per lap
    is_player: bool = False

    laps_completed: int = 0
    lap_elapsed: float = 0.0
    lap_target: float = 0.0
    last_lap_time: float = -1.0
    best_lap_time: float = -1.0
    energy: float = VE_FULL    # % remaining
    stops_completed: int = 0
    in_pits: bool = False
    pit_timer: float = 0.0
    refuelling: bool = False
    refuel_target: float = VE_FULL
    pit_lane_time: float = 45.0
    repair: float = 0.0        # seconds of damage, fixed at the next stop
    refuel_rate: float = DEFAULT_REFUEL_RATE   # %VE per second
    rng: random.Random = field(default_factory=random.Random)

    def __post_init__(self) -> None:
        self.lap_target = self.base_lap

    def step(self, dt: float) -> None:
        if self.in_pits:
            self.pit_timer -= dt
            if self.refuelling:
                self.energy = min(self.refuel_target,
                                  self.energy + self.refuel_rate * dt)
                if self.energy >= self.refuel_target - 1e-9:
                    self.refuelling = False
            if self.pit_timer <= 0 and not self.refuelling:
                self.in_pits = False
                self.repair = 0.0
            return

        self.lap_elapsed += dt
        self.energy = max(0.0, self.energy - self.ve_per_lap * dt / self.lap_target)

        while self.lap_elapsed >= self.lap_target:
            self.lap_elapsed -= self.lap_target
            self.laps_completed += 1
            self.last_lap_time = self.lap_target
            if self.best_lap_time < 0 or self.last_lap_time < self.best_lap_time:
                self.best_lap_time = self.last_lap_time
            self.lap_target = max(
                self.base_lap * 0.97, self.rng.gauss(self.base_lap, self.sigma)
            )
            # Come in when there is not enough energy for another lap and a bit.
            if self.energy < self.ve_per_lap * 1.6:
                self.in_pits = True
                self.stops_completed += 1
                self.refuelling = True
                self.refuel_target = VE_FULL
                self.pit_timer = self.pit_lane_time + self.repair
                self.last_lap_time = self.lap_target * 1.4   # in-lap looks slow
                break

    def snapshot(self, track_length: float, place: int) -> CarSnapshot:
        frac = 0.0 if self.lap_target <= 0 else self.lap_elapsed / self.lap_target
        return CarSnapshot(
            slot_id=self.slot_id,
            driver=self.driver,
            vehicle=self.driver,
            car_class=self.car_class,
            place_overall=place,
            is_player=self.is_player,
            laps_completed=self.laps_completed,
            lap_distance=min(max(frac, 0.0), 1.0) * track_length,
            time_into_lap=self.lap_elapsed,
            last_lap_time=self.last_lap_time,
            best_lap_time=self.best_lap_time,
            in_pits=self.in_pits,
            pit_state=3 if self.in_pits else 0,
            energy_pct=self.energy,
            stops_completed=self.stops_completed,
            # Per car here, so the estimator's per-car check passes: the
            # real game may serve one figure for the whole session instead.
            estimated_lap_time=self.base_lap,
        )


class SimSource(TelemetrySource):
    """Runs a plausible multi-class race in memory."""

    name = "sim"

    def __init__(self, duration: float = 6 * 3600.0, speed: float = 60.0,
                 start_at: float = 0.0, seed: int = 4, track_length: float = 13626.0,
                 track_name: str = "Circuit de la Sarthe (simulated)",
                 fuel_ratio: float = 0.83,
                 player_energy: Optional[float] = None,
                 repair_seconds: float = 0.0) -> None:
        self.duration = duration
        self.speed = speed
        self.track_length = track_length
        self.track_name = track_name
        self.fuel_ratio = fuel_ratio
        self.elapsed = start_at
        self._wall = time.monotonic()
        rng = random.Random(seed)

        def mk(slot, name, klass, lap, sigma, ve, player=False):
            c = SimCar(slot, name, klass, lap, sigma, ve, player)
            c.rng = random.Random(rng.randrange(1 << 30))
            return c

        # Roughly 13 laps of la Sarthe per tank of energy, as a GT3 manages.
        self.cars = [
            mk(1, "Hypercar #7", "Hypercar", 208.0, 1.6, 7.9),
            mk(2, "Hypercar #8", "Hypercar", 208.8, 1.7, 7.9),
            mk(3, "Hypercar #50", "Hypercar", 209.5, 1.8, 8.0),
            mk(4, "LMP2 #22", "LMP2", 216.0, 1.9, 7.2),
            mk(5, "You (GT3 #46)", "LMGT3", 232.0, 2.2, 7.4, player=True),
            mk(6, "LMGT3 #77", "LMGT3", 232.6, 2.3, 7.4),
            mk(7, "LMGT3 #92", "LMGT3", 233.1, 2.4, 7.5),
        ]
        # Spread the field around the lap so it does not start nose to tail,
        # and if we join mid-race, give everyone a plausible history.
        for i, c in enumerate(self.cars):
            c.lap_elapsed = (i * 0.13 % 1.0) * c.base_lap
            if start_at > 0:
                c.laps_completed = max(0, int((start_at - c.lap_elapsed) / c.base_lap))
                c.last_lap_time = c.base_lap
                c.best_lap_time = c.base_lap * 0.99
                # Somewhere in the middle of a stint, not on a fresh tank.
                stint = max(1.0, VE_FULL / c.ve_per_lap)
                used = (c.laps_completed % stint) / stint
                c.energy = max(c.ve_per_lap * 2.0, VE_FULL * (1.0 - used))
                # ...and the stops that history implies. Without these a car
                # joins on lap 100 claiming never to have pitted, which reads
                # back as a hundred-lap stint.
                c.stops_completed = int(c.laps_completed // stint)
            if c.is_player and player_energy is not None:
                c.energy = player_energy
            if c.is_player:
                c.repair = repair_seconds

    def read(self) -> Optional[Snapshot]:
        now = time.monotonic()
        dt = (now - self._wall) * self.speed
        self._wall = now
        # Step in slices so fast-forwarding stays physically sensible.
        remaining = dt
        while remaining > 0:
            slice_dt = min(remaining, 1.0)
            for c in self.cars:
                c.step(slice_dt)
            self.elapsed += slice_dt
            remaining -= slice_dt

        order = sorted(
            self.cars,
            key=lambda c: (-c.laps_completed, -(c.lap_elapsed / max(c.lap_target, 1e-6))),
        )
        cars = [c.snapshot(self.track_length, i) for i, c in enumerate(order, start=1)]
        me = next(c for c in self.cars if c.is_player)
        return Snapshot(
            session_elapsed=self.elapsed,
            session_end_time=self.duration,
            session_time_remaining=max(0.0, self.duration - self.elapsed),
            track_name=self.track_name,
            track_length=self.track_length,
            session_type="RACE",
            fuel=me.energy * self.fuel_ratio,
            fuel_is_reported=True,
            fuel_capacity=VE_FULL * self.fuel_ratio,
            virtual_energy=me.energy,
            fuel_ratio=self.fuel_ratio,
            pit_menu_tyres=0,
            repair_seconds=me.repair,
            repair_choice="all" if me.repair > 0 else "clean",
            cars=cars,
            source="sim",
            clock_scale=self.speed,
        )

    def describe(self) -> str:
        return (f"simulated race ({self.speed:.0f}x, {self.duration / 3600:.1f} h, "
                f"fuel ratio {self.fuel_ratio:.2f})")
