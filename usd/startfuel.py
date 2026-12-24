"""How much fuel to start a race with, or %VE for a car that has it.

In RaceRoom the crew fuels first and changes tyres after, one behind the other. With an
obligatory stop for tyres every litre taken on there is time standing still:
at Zandvoort (23 Dec 2026) 20 L at the start and 13 L in the stop cost seven
seconds in the lane more than 32 L and none. So always the whole race, or a
full tank: starting heavier beats refuelling (the owner).

Worked out before anything is driven, so only from what earlier races there
measured: your burn, your lap time and the leader's. Before the first one there
your own from practice does, against leaders from your pace to 10% faster. With
no laps at all there is no figure, never a made-up one.

LMU gives its own lap time and burn for your car before you drive, so there is a
figure for a first race too, with more to spare (`Engine._start_in_lmu`). Its
opening lap and formation lap are in it: half a lap's fuel covers what 99 in 100
of 5,000 stored starts took more than a normal lap.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from .strategy import CarTiming, FuelSettings, plan_stop


@dataclass(frozen=True)
class StartFuel:
    """What the start screen says, in litres or %VE (`unit`)."""

    litres: int                     # covers the extra lap, when there may be one
    laps: int                       # the likely count
    covered: int                    # what the litres do
    enough: float = 0.0             # the same laps with less of the reserve
    aboard: Optional[float] = None  # in the tank now
    full: bool = False              # the race takes more than a tank
    window: Optional[tuple[int, int]] = None    # of an obligatory stop, minutes
    min_stop: float = 0.0           # of that stop, seconds in the pit lane
    burn: float = 0.0
    burn_from: str = ""             # "earlier" or "game"
    from_practice: bool = False     # the lap times: no race there yet
    minutes: int = 0
    unit: str = "L"

    @property
    def tank_is_enough(self) -> bool:
        return self.aboard is not None and self.aboard >= self.enough


def start_fuel(*, duration: float, burn: float, pace: float, leader: CarTiming,
               capacity: float, settings: FuelSettings,
               window: Optional[tuple[float, float]] = None,
               laps_after_clock: int = 0, aboard: Optional[float] = None,
               burn_from: str = "", unit: str = "L",
               opening: float = 0.0, harder: float = 1.0,
               mc_runs: int = 1500) -> Optional[StartFuel]:
    """`window` is there with an obligatory stop: seconds from the start.
    `opening`: laps of fuel on top for the start. `harder`: how much more than
    `burn` a lap may take."""
    if min(duration, burn, pace, capacity) <= 0:
        return None
    plan = plan_stop(
        now=0.0, time_remaining=duration, leader=leader,
        me=CarTiming(0.0, pace), fuel_now=capacity, settings=settings,
        pit_window=window, mc_runs=mc_runs, seed=1)
    # Nothing extra for the pit lane: the lap in and the lap out took what two
    # others do, in both races at Zandvoort where it could be measured.
    likely = plan.laps_to_flag + laps_after_clock
    safe = max(likely, plan.recommended_laps + laps_after_clock)

    def need(laps: int) -> float:
        return (laps + opening) * burn * harder

    kw = dict(unit=unit, laps=likely, aboard=aboard, burn=burn, burn_from=burn_from,
              minutes=round(duration / 60.0), min_stop=settings.min_stop,
              window=window and (round(window[0] / 60), round(window[1] / 60)))
    if need(likely) + settings.finish_reserve > capacity:
        # At the burn the litres are for, as below: not laps it may not do.
        does = (capacity - settings.finish_reserve) / (burn * harder) - opening
        return StartFuel(math.floor(capacity), covered=max(0, int(does)),
                         enough=math.floor(capacity), full=True, **kw)
    # An extra lap the tank cannot hold is not covered: say what it does.
    while safe > likely and need(safe) + settings.finish_reserve > capacity:
        safe -= 1
    return StartFuel(
        min(math.ceil(need(safe) + settings.reserve), math.floor(capacity)),
        covered=safe, enough=need(safe) + settings.finish_reserve, **kw)
