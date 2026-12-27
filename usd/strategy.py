"""Race-end prediction and fuel maths for timed multi-class races.

The rule that drives everything
------------------------------
A timed race ends when the OVERALL leader crosses the start/finish line at or
after the clock reaches zero.  Every other car is shown the flag at its own
next crossing of the line after that moment.  So the only quantity that
decides your fuel load is:

    how many more times will I cross the start/finish line?

That is an integer, and it flips on a knife edge.  If the leader takes the
flag two seconds before you reach the line, you are done.  If the leader takes
it two seconds after you crossed, you have a whole extra lap to cover.  This
module computes that integer, how much slack there is either side of it, and
how likely the answer is to change.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace
from typing import Optional

# Hard cap on lap iteration so bad telemetry can never hang the UI thread.
_MAX_LAPS = 2000


@dataclass(frozen=True)
class CarTiming:
    """A car's position in time: where it is, how fast it laps, what it owes."""

    lap_fraction: float          # 0.0 - 1.0 around the current lap
    lap_time: float              # representative green-flag lap, seconds
    pit_stops_remaining: int = 0
    pit_loss: float = 0.0        # seconds lost per remaining stop vs a racing lap
    # True when `pit_stops_remaining` is a guess rather than an observation
    # or a setting. The odds then treat one stop MORE than that as a coin
    # flip. A stop is a quarter of a lap; assuming it away because it has
    # not been seen is how "<1%" once turned into an extra lap.
    pit_stops_uncertain: bool = False
    # What that coin flip is against: None is one stop more, at the same
    # cost. A car measured just short of the flag may instead need one FEWER,
    # and one measured just past it only a splash.
    other_stops: Optional[int] = None
    other_pit_loss: Optional[float] = None
    # How likely that other side is: even, unless their fuel says better.
    other_chance: float = 0.5
    # The chance of one stop more than they need, when their tank is known to
    # reach the flag. Not zero: a car can always start short or be hit.
    needless_stop: float = 0.0
    # What cannot be seen of another car's stop. `pit_loss` holds half of
    # `tyre_time`; the odds give it all or none of it. `pit_loss_sigma` is
    # for a fill nobody could work out.
    tyre_time: float = 0.0
    pit_loss_sigma: float = 0.0
    # Laps completed. Only who is ahead at the flag depends on it.
    laps_done: int = 0

    def validate(self) -> None:
        if not math.isfinite(self.lap_time) or self.lap_time <= 0:
            raise ValueError(f"lap_time must be positive, got {self.lap_time!r}")
        if not (0.0 <= self.lap_fraction <= 1.0):
            raise ValueError(f"lap_fraction out of range: {self.lap_fraction!r}")


def crossing_times(
    now: float,
    timing: CarTiming,
    count: int,
    delays: Optional[dict[int, float]] = None,
) -> list[float]:
    """Session times at which this car next crosses the line, `count` of them.

    `delays[i]` adds seconds to the lap that ENDS at the i-th crossing
    (1-based), which is how a pit stop is represented.
    """
    timing.validate()
    delays = delays or {}
    out: list[float] = []
    t = now + (1.0 - timing.lap_fraction) * timing.lap_time
    for i in range(1, count + 1):
        t += delays.get(i, 0.0)
        out.append(t)
        t += timing.lap_time
    return out


# More than any race has. A figure gone wrong is thousands, placed one by one.
MOST_STOPS = 200


def spread_stop_delays(stops: int, pit_loss: float, over_laps: int) -> dict[int, float]:
    """Place `stops` remaining stops across the laps still to run.

    Used for the leader, whose stop laps we cannot know.  Spacing them evenly
    is a better guess than assuming they all happen at once, and the finishing
    time is delayed by the full amount either way.
    """
    if stops <= 0 or pit_loss <= 0 or over_laps <= 0:
        return {}
    stops = min(stops, MOST_STOPS)
    delays: dict[int, float] = {}
    for k in range(1, stops + 1):
        lap = max(1, min(over_laps, round(k * over_laps / (stops + 1))))
        delays[lap] = delays.get(lap, 0.0) + pit_loss
    return delays


@dataclass
class RaceEnd:
    """When the leader takes the flag, and what that costs you."""

    leader_finish_time: float     # session time of the leader's final crossing
    leader_laps_remaining: int    # crossings the leader still has to make
    my_laps_remaining: int        # crossings YOU still have to make (incl. this lap)
    my_finish_time: float         # session time you take the flag
    buffer: float                 # seconds between the leader's flag and yours
    extra_lap_threshold: float    # how much later the leader could finish before
                                  # you are forced into one more lap (== buffer)
    save_lap_threshold: float = 0.0
    # How much EARLIER the leader would have had to finish for you to have been
    # spared this last lap. A small number here means you are carrying a whole
    # lap of fuel you nearly did not need.
    i_am_leader: bool = False
    # Practice and qualifying: the flag is the clock at zero, whatever the
    # leader does, and `leader_finish_time` is that moment.
    on_the_clock: bool = False
    # Who takes the flag when it is not you: -1 the leader now, else the index
    # in `rivals` of the car that will have the lead by then. `i_am_leader`
    # is likewise about the flag, not about who leads now.
    flag_by: int = -1


def predict_race_end(
    now: float,
    time_remaining: float,
    leader: CarTiming,
    me: CarTiming,
    my_stop_delays: Optional[dict[int, float]] = None,
    i_am_leader: bool = False,
    on_the_clock: bool = False,
    rivals: tuple[CarTiming, ...] = (),
    contest: bool = False,
) -> RaceEnd:
    """Work out when the leader finishes and how many laps that leaves you.

    The flag is for whoever leads AT THE END. With `contest` every car that
    could be is run to zero with the stops it still owes: the leader now, the
    `rivals` behind them, and you. Without it the leader now keeps the lead.

    `on_the_clock` is practice or qualifying: no leader to wait for, and the
    lap you are on when the clock reaches zero is your last.

    `now` is session elapsed time; `time_remaining` is what the race clock
    shows.  The clock hitting zero does not end the race - the leader's next
    crossing after that does.
    """
    leader.validate()
    me.validate()

    zero_hour = now + max(time_remaining, 0.0)

    # Leader: first crossing at or after the clock expires.
    est_laps = int(max(time_remaining, 0.0) / leader.lap_time) + 2
    leader_delays = spread_stop_delays(
        leader.pit_stops_remaining, leader.pit_loss, est_laps
    )
    leader_times = crossing_times(now, leader, min(est_laps + 2, _MAX_LAPS), leader_delays)
    leader_finish = leader_times[-1]
    leader_laps = len(leader_times)
    for i, t in enumerate(leader_times, start=1):
        if t >= zero_hour:
            leader_finish, leader_laps = t, i
            break
    if on_the_clock:
        leader_finish, leader_laps, i_am_leader = zero_hour, 0, False

    flag_by = -1
    if contest and not on_the_clock:
        # `leader` is you when you lead, and knows nothing of your stops.
        best = None if i_am_leader else (leader.laps_done + leader_laps,
                                         leader_finish)
        for n, car in enumerate(rivals):
            theirs = _first_after(now, car, zero_hour, spread_stop_delays(
                car.pit_stops_remaining, car.pit_loss,
                _laps_for(car, time_remaining)))
            if _ahead(theirs, best):
                best, flag_by = theirs, n
        i_am_leader = _ahead(_first_after(
            now, me, zero_hour, my_stop_delays or {}), best)
        if not i_am_leader:
            leader_laps, leader_finish = best[0] - leader.laps_done, best[1]

    # Me: first crossing at or after the leader took the flag. Leading, that
    # is my own first crossing after zero - with my own stops in it, which
    # the leader's timeline above knows nothing of.
    if i_am_leader:
        mine = crossing_times(
            now, me, min(int(max(time_remaining, 0.0) / me.lap_time) + 3,
                         _MAX_LAPS), my_stop_delays)
        leader_laps, leader_finish = next(
            ((i, t) for i, t in enumerate(mine, start=1) if t >= zero_hour),
            (len(mine), mine[-1]))
        return RaceEnd(
            leader_finish_time=leader_finish,
            leader_laps_remaining=leader_laps,
            my_laps_remaining=leader_laps,
            my_finish_time=leader_finish,
            buffer=0.0,
            extra_lap_threshold=0.0,
            i_am_leader=True,
        )

    my_est = int((leader_finish - now) / me.lap_time) + 3
    my_times = crossing_times(now, me, min(my_est, _MAX_LAPS), my_stop_delays)
    my_finish = my_times[-1]
    my_laps = len(my_times)
    for i, t in enumerate(my_times, start=1):
        if t >= leader_finish:
            my_finish, my_laps = t, i
            break

    # The crossing before the one that ends your race: had the leader taken
    # the flag before then, you would have finished a whole lap earlier.
    prev_crossing = my_times[my_laps - 2] if my_laps >= 2 else None
    save_threshold = (leader_finish - prev_crossing) if prev_crossing is not None \
        else float("inf")

    buffer = my_finish - leader_finish
    return RaceEnd(
        leader_finish_time=leader_finish,
        leader_laps_remaining=leader_laps,
        my_laps_remaining=my_laps,
        my_finish_time=my_finish,
        buffer=buffer,
        extra_lap_threshold=buffer,
        save_lap_threshold=save_threshold,
        i_am_leader=False,
        on_the_clock=on_the_clock,
        flag_by=flag_by,
    )


# ---------------------------------------------------------------------------
# Fuel
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FuelSettings:
    """Everything about your car and the pit lane that the sums need."""

    fuel_per_lap: float
    tank_capacity: float = 0.0        # 0 = unknown, no cap applied
    reserve: float = 0.8              # litres you want still sloshing at the flag
    refuel_rate: float = 2.5          # units per second while the hose is in
    refuel_overhead: float = 0.0      # seconds of crew work either side of the fill
    pit_lane_loss: float = 40.0       # seconds lost in the lane, service excluded
    other_service_time: float = 0.0   # tyres / other service, after the fuel
    # Damage repair, at the NEXT stop only: the car is whole after it. On top
    # of the fuel and the tyres, as the game's own stop estimate adds it up.
    repair_time: float = 0.0
    # The least the NEXT stop may take, lane and all, when the race sets one: 0
    # is none. What the lane costs is a second or three less than the time
    # spent in it, which is within what the odds allow for.
    min_stop: float = 0.0
    pit_exit_fraction: float = 0.05   # where you rejoin, as a fraction of a lap
    pit_lane_fuel: float = 0.3        # litres burned crawling through the lane
    # What a lap costs you driving normally, 0 when not known yet. What a
    # save is measured from: see `lowest_burn`.
    normal_per_lap: float = 0.0
    # What a lap may cost AFTER the last stop, 0 = as now: the fills are for
    # this, so that pushing home never runs it dry. `safe_more_laps`: laps on
    # top of the count that SAFE holds, for a wet track that may yet quicken.
    safe_per_lap: float = 0.0
    push_per_lap: float = 0.0       # driven as hard as YOU have: PUSH or HOLD
    safe_more_laps: int = 0
    # Saving to skip a stop: the burn asked for keeps the whole `reserve`.
    skipping: bool = False
    # How far the lane time may be off, one sigma, in seconds. It goes into
    # the odds: a stop that turns out ten seconds quicker than planned moves
    # your crossing ten seconds, and that is more than lap-time scatter ever
    # does. Zero means "trust the figure exactly", which the pure maths
    # defaults to and the app never does.
    pit_loss_sigma: float = 0.0
    # Let the odds carry a pace that is off all the way (`Drift`). Off in
    # the pure maths, on in the app.
    pace_drift: Optional[Drift] = None

    @property
    def finish_reserve(self) -> float:
        """What must be left at the flag for a tank ALREADY aboard to do.

        `reserve` is for choosing a fill: spare to cover what goes wrong.
        Using some of it up is what it is for, so it must not call a stop or
        a fuel save: at Watkins Glen (15 Dec 2026) the screen said SAVE FUEL
        TO REACH THE FLAG with 11.6 laps aboard and 11.4 to run. Only the
        sliver the laps-left tile leaves out is kept, so that the tile, the
        call and the burn limit all turn at the same point.
        """
        return min(self.reserve, self.pit_lane_fuel)

    def validate(self) -> None:
        if not math.isfinite(self.fuel_per_lap) or self.fuel_per_lap <= 0:
            raise ValueError(f"fuel_per_lap must be positive, got {self.fuel_per_lap!r}")


@dataclass
class StopPlan:
    """The answer: how much fuel to put in, and how sure we are."""

    race_end: RaceEnd
    laps_to_flag: int              # crossings left from now, including this lap
    laps_before_stop: int          # the stop is your k-th crossing from now
    laps_after_stop: int           # racing laps from pit exit to the flag
    fuel_at_stop: float            # litres left when you reach the pumps
    fuel_needed: float             # litres required at the pumps to reach the flag
    add: float                     # units to put in (a delta)
    # What the pit menu actually asks for: the level to fill TO, i.e. what you
    # leave the stall with. Arrival level plus the add, capped at the tank.
    # These are the headline numbers.
    fill_to: float                 # for the recommended load
    fill_to_exact: float           # for the exact lap count
    fill_to_one_more: float        # for one lap more than expected
    add_one_more_lap: float        # litres if the leader forces one extra lap
    add_one_less_lap: float        # litres if you get away with one fewer
    extra_lap_litres: float        # cost of the safety lap, in litres
    extra_lap_seconds: float       # cost of the safety lap, in pit time
    refuel_time: float
    stop_time: float               # total stationary time
    pit_loss: float                # total time lost vs staying out
    tank_limited: bool = False     # true if the tank cannot hold what you need
    # Stops the tank forces AFTER this one, and the seconds they cost - all
    # in the lap count, not just this stop.
    stops_after: int = 0
    later_stops_time: float = 0.0
    # The recommended load also reaches the flag if this stop turns out to be
    # fuel only, though tyres or other service were planned.
    covers_without_service: bool = False
    finishes_before_stop: bool = False
    latest_possible_stop: int = 1  # last crossing you can pit on and still get there
    # The first crossing a stop could be the last one at: a full tank from
    # there reaches the flag. None when the fuel aboard does not get that far.
    earliest_last_stop: Optional[int] = None
    # The tank cannot take the extra lap at THIS stop, but can at the planned
    # one further on. Nothing is wrong then, so nothing on screen is red.
    waiting_covers: bool = False
    # Following a save that takes the only stop away: the plan with that stop.
    if_stopping: Optional["StopPlan"] = None

    def made_now(self) -> "StopPlan":
        """This plan once you come in: the stop is this one, whatever lap it
        was planned for, and what does not fit now does not fit. With more
        stops to come it is the last of them that has to hold it. In after
        all while saving to skip the stop - for tyres, say - it is filled to
        drive on without saving: a second or two, against the rest of the
        race on a tank kept short."""
        if self.if_stopping is not None:
            return self.if_stopping.made_now()
        if self.if_in_anyway is not None:
            # No stop in the plan, but here you are. What is aboard was only
            # enough at the burn of the last laps: two laps from the end that
            # left a stored LMP3 race 0.14 L short (26 Dec 2026).
            safe, laps, exact, laps_exact = self.if_in_anyway
            return replace(
                self, if_in_anyway=None, fill_to=safe, fill_laps=laps,
                fill_to_exact=exact, fill_laps_exact=laps_exact,
                finishes_on_this_tank=False, finishes_before_stop=False,
                is_last_stop=True, waiting_covers=False,
                strategy=self.strategy and self.strategy.made_now())
        return replace(self, waiting_covers=(
            self.waiting_covers and not self.is_last_stop), strategy=(
            self.strategy.made_now() if self.strategy is not None else None))
    # Laps of DRIVING still to do, the part-lap in progress included: at 0.7
    # round with 11 crossings left, 10.3. `laps_to_flag` is the count of
    # crossings; this is the distance, and it is what the energy has to cover.
    laps_of_driving_left: float = 0.0
    # %VE needed from right now to reach the line without stopping again,
    # reserve included. Below `fuel_now` there is no stop left to make.
    energy_to_finish: float = 0.0
    # The same for the expected count, without the possible extra lap.
    energy_to_finish_likely: float = 0.0
    finishes_on_this_tank: bool = False
    # Crossings the tank aboard has to reach for no stop to be needed: the
    # expected count while an extra lap is unlikely, else the covered one.
    laps_to_reach: int = 0
    # What is aboard now, and what is left of it at the flag if no stop is
    # made: on the expected lap, and on one more.
    fuel_now: float = 0.0
    # With no stop planned, and too little aboard for one driven hard: what to
    # fill to if you come in all the same, (SAFE, its laps, RISKY, its laps).
    if_in_anyway: Optional[tuple] = None
    left_at_flag: float = 0.0
    left_if_extra: float = 0.0
    # The burn a lap that makes the likely flag, `finish_reserve` left: over it
    # is the alarm (`render.burn_too_high`). `finish_per_lap` is the target.
    burn_that_does: float = 0.0
    # A save instead of a stop in the last laps (`Engine._save_it_home`). Your
    # burn is over it by definition: the call says so, and is no alarm.
    saves_it_home: bool = False
    # The other lap the flag may well fall on, as a count like `laps_to_flag`;
    # 0 when one of them is clearly the likelier. Set by the engine.
    or_laps: int = 0
    # No stop, but not enough for the extra lap if it comes after all.
    short_if_extra_lap: bool = False
    # How much longer the tank allows you to stay out, in laps of driving
    # beyond the one in progress. The continuous form of
    # `latest_possible_stop - 1`, which is a whole number of crossings.
    laps_can_stay_out: float = 0.0
    # Laps of driving in the tank from where you are now, this lap included:
    # the same measure as `laps_of_driving_left`, so the two can be compared.
    laps_of_fuel: float = 0.0
    is_last_stop: bool = False     # this stop can take you to the flag
    extra_lap_probability: float = 0.0
    extra_lap_covered: bool = False     # the recommended load includes it
    recommended_limited: bool = False   # ...or the tank could not hold it
    # The chance the leader forces you past the expected lap count. Anything
    # above zero is worth acting on at the last stop.
    distribution_available: bool = True
    # False when the flag is still too far off for lap-time scatter to say
    # anything useful - and simulating it would cost more than it is worth.
    lap_probabilities: dict[int, float] = field(default_factory=dict)
    # False while the pace rests on too few laps to call any count sure,
    # whatever the odds make of them. Set by the engine.
    pace_proven: bool = True
    # No extra lap even if you quicken by `SURE_PACE` from here.
    lap_certain: bool = False
    recommended_laps: int = 0      # laps covered at the configured confidence
    # An obligatory stop with nothing to take on: the tank does the race, and
    # an unlikely extra lap. Set by the engine.
    tank_does: bool = False
    recommended_add: float = 0.0
    confidence: float = 0.0
    notes: list[str] = field(default_factory=list)
    # The notes to act on. The rest only say again what the cards show.
    alerts: list[str] = field(default_factory=list)
    strategy: Optional[Strategy] = None
    # The laps `fill_to` and `fill_to_exact` give, from the stop on.
    fill_laps: int = 0
    fill_laps_exact: int = 0


@dataclass
class FuelSave:
    """Saving fuel on track to make one stop fewer.

    Everything here is per lap of the WHOLE run to the flag, spread evenly:
    a burn target you can hold, not a heroic last stint.
    """

    stops: int                 # the stops left if you save
    laps: int                  # laps to the flag on that plan, covered
    target_per_lap: float      # burn no more than this, every lap
    now_per_lap: float         # what you are burning now
    save_fraction: float       # 1 - target / now
    laps_per_stint: float      # how far a stint has to stretch
    feasible: bool             # within the most you are willing to save
    gain_seconds: float        # the stop it saves, lane and service


@dataclass
class LastStop:
    """The stop that takes you to the flag, and what to fill to there."""

    crossing: int              # the k-th crossing from now
    fill_to: float             # SAFE: covers any chance of an extra lap
    fill_to_exact: float       # RISKY: the expected lap count
    is_next: bool              # it is the stop being planned now
    projected: bool            # worked out from further away: will move
    laps: int = 0              # what each fill gives, from the stop on
    laps_exact: int = 0


@dataclass(frozen=True)
class SaveOption:
    """One way to run the rest of the race: as you drive now, or saving
    enough fuel to make fewer stops."""

    save_laps: float           # 0 = as now; else laps each stint stretches
    stops: int                 # the stops left driving that way
    target_per_lap: float      # the burn that gets there (flat out: today's)
    # Race time against flat out: the lap time the saving costs, less the
    # stops it takes away. Negative is faster.
    net_seconds: float = 0.0


@dataclass
class Strategy:
    """The race from here: how many stops, can one be saved, the last fill."""

    stops_left: int
    spare_laps: float          # laps of fuel to spare on this stop count
    # The most you can burn a lap and still make it on this stop count...
    limit_per_lap: float
    # ...and the same figure again when the spare is under a lap: the number
    # to drive to when a save is already under way.
    hold_per_lap: Optional[float]
    now_per_lap: float
    save: Optional[FuelSave]
    last_stop: Optional[LastStop]
    max_save_laps: float
    # Crossings from now at which each stop left is expected - the next one
    # as late as the fuel allows, the rest as the chain forces them - and
    # the crossings to the flag, for the timeline.
    stop_laps: tuple = ()
    flag_laps: int = 0
    # The next stop's pit window: the first and last crossing it can be made
    # on without needing a stop more than `stops_left`. None with no stop to
    # come, or once it is being made.
    window: Optional[tuple[int, int]] = None
    # The same for an obligatory stop still to be made, by the game's pit
    # window alone: what the tank allows is in `window` as well.
    owed: Optional[tuple[int, int]] = None
    # The last stop if you come in at the stop being planned, when that is
    # sooner than the planned one. Takes over on pit entry: `made_now`.
    if_now: Optional[LastStop] = None
    # What a lap costs you pushing, and the most the stint after the next
    # stop may burn a lap: what `stint_calls` goes by.
    hard_per_lap: float = 0.0
    next_limit: Optional[float] = None
    # That stint does not make the likely flag at the burn you are on.
    next_short: bool = False
    # Last stint: the burn that leaves the reserve at the line (`aim_burn`).
    aim_per_lap: Optional[float] = None
    # No stop left: the burn that keeps the whole reserve, as much of it as can
    # be kept (`saving_target`). What is shown; `limit_per_lap` is the alarm.
    kept_per_lap: Optional[float] = None
    # The Save Target to set on LMU's fuel page (`save_step`): 0
    # when no saving is needed, None where there is none to set.
    save_step: Optional[int] = None
    # ...and the laps the fuel page then shows, from this one on. 0: not known.
    save_step_laps: int = 0
    calls: Optional[tuple] = None       # as called, held steady by the app
    # As you drive now and, if one can be held, the save that drops a stop.
    options: tuple = ()
    best: int = 0              # the fastest of them, by index
    # True when this plan was built at the fastest option's saving burn
    # (plan_fastest): the stops, fills and timeline are the saving plan's.
    following_save: bool = False
    flat_stops: int = 0        # the stops flat out, when following_save
    # What to fill to if you stop after all: (safe, risky) without the save.
    flat_fill: Optional[tuple] = None
    # The most you can burn a lap and still make the lap of the next stop.
    pit_per_lap: Optional[float] = None
    stop_seconds: float = 0.0  # what the stops left cost, the repair not counted

    def made_now(self) -> "Strategy":
        """The same race with the stop being made now, not when planned."""
        if self.if_now is None:
            return replace(self, window=None)
        return replace(self, last_stop=self.if_now, if_now=None, window=None,
                       stop_laps=(self.if_now.crossing,))

    @property
    def only_if_saving(self) -> bool:
        """No stop is left ONLY because the plan follows a fuel save: at the
        burn you are on now there still is one. Never to be shown as a plain
        "no stop needed"."""
        return (self.following_save and self.stops_left == 0
                and self.flat_stops > 0)

    @property
    def saving_is_fastest(self) -> bool:
        """The fastest way to the flag saves fuel to take a stop away."""
        if self.following_save:
            return True
        if not self.options:
            return self.save is not None and self.save.feasible
        o = self.options[self.best]
        return o.save_laps > 0 and o.stops < self.stops_left

    @property
    def target_per_lap(self) -> tuple[float, str]:
        """The burn the gauge marks laps against, and what kind it is.

        "aim": the last stint, and more aboard than it needs - use it up.
        "save": a stop that saving takes away - drive to this.
        "hold": the plan only just works - do not go over this.
        "plan": the most that still makes the lap of the next stop. Over it
        you come in a lap sooner; it costs no stop.
        "free": no stop left and laps of fuel to spare. The line is the
        most you can burn a lap and reach the flag with the reserve left,
        as it is for "hold" - on the last stint the gauge always shows the
        burn the finish needs (the owner, 14 Dec 2026), not your own average.
        """
        if self.aim_per_lap is not None:
            return self.aim_per_lap, "aim"
        if self.saving_is_fastest:
            if self.only_if_saving:
                # The plan's own figure: the option's was worked out with the
                # stop still in the race, where the flag can be a lap off.
                return self.finish_per_lap, "save"
            o = self.options[self.best] if self.options else self.save
            if self.following_save and self.stops_left == 1 and self.pit_per_lap:
                # No less than makes the lap of the stop: what is saved past
                # that stays in the tank, under a fill that only goes to full.
                most = max(o.target_per_lap, self.pit_per_lap)
                if most >= self.now_per_lap * (1.0 - 1e-3):
                    return self.now_per_lap, "hold"
                return most, "save"
            return o.target_per_lap, "save"
        if self.hold_per_lap is not None and not self.stops_left:
            return min(self.hold_per_lap, self.finish_per_lap), "hold"
        if self.hold_per_lap is not None:
            return min(self.hold_per_lap, self.pit_per_lap
                       or self.hold_per_lap), "hold"
        if self.stops_left:
            return self.pit_per_lap or self.now_per_lap, "plan"
        return self.finish_per_lap, "free"

    @property
    def finish_per_lap(self) -> float:
        """The burn to stay under on the last stint: the reserve is still
        there at the flag (the owner, 26 Dec 2026: 1 L or 1 %VE)."""
        return self.limit_per_lap if self.kept_per_lap is None else self.kept_per_lap


# Certain is more than SURE: in two real races the count was sure at the last
# stop and a lap short, the driver being 1% and 4% quicker after it.
SURE_PACE = 0.04


def aim_burn(plan: "StopPlan", s: FuelSettings,
             certain: bool = True) -> Optional[float]:
    """The burn a lap that leaves the reserve; None unless it can be aimed for.

    More left at the line is pit time wasted (the owner, 24 Dec 2026), less is
    a risk: 1 L or 1 %VE (26 Dec 2026).

    Until the lap count is certain it leaves that after every lap that could
    still come, one more at the least: what is over that can go already. Not
    when it is less than you burn, as that would be asking to save for a lap
    that is not expected.
    """
    g = plan.strategy
    if (g is None or g.stops_left or g.following_save
            or not plan.distribution_available or s.tank_capacity <= 0):
        return None
    left = plan.laps_of_driving_left
    certain = certain and plan.lap_certain
    if not certain:
        left += max(1, plan.recommended_laps - plan.laps_to_flag,
                    max(plan.lap_probabilities, default=0) - plan.laps_to_flag)
    if left <= 0:
        return None
    aim = (plan.fuel_now - s.reserve) / left
    if aim <= 0 or aim > g.limit_per_lap or (not certain and aim < g.now_per_lap):
        return None
    return aim


# A HOLD stands until there is this much more room than a push takes.
HOLD_ROOM = 1.01


def stint_calls(g: Strategy, held: tuple = (False, False)) -> tuple:
    """How to drive (this stint, the next): "push", "hold" or "save"; None for
    a stint there is not. Fuel only.

    "hold": the plan works at the burn you are on, but not pushing: that would
    cost a stop, or run you short. `held`: which of the two said so before.
    """
    def call(limit: float, was: bool) -> str:
        return ("hold" if limit < g.hard_per_lap * (HOLD_ROOM if was else 1.0)
                else "push")

    now = "save" if g.following_save else call(g.limit_per_lap, held[0])
    if g.following_save and g.target_per_lap[1] == "hold":
        now = "hold"                    # the saving is all after the stop
    if not g.stops_left:
        return now, None
    limit = g.next_limit if g.next_limit is not None else g.limit_per_lap
    # The last fill holds the race driven hard if the tank does: saving up to
    # that stop is then no reason to save after it.
    if g.following_save and (g.stops_left > 1 or limit < g.now_per_lap):
        return now, "save"
    # What is left in the tank at the stop is lost: the fill only goes to full.
    # So a stint after it can ask for less than you burn with no save called.
    if g.next_short:
        return now, "save"
    return now, call(limit, held[1])


# What saving fuel costs in lap time, as a share of the lap for each 1% less
# burn. Measured (25 Dec 2026): stints of the same human driver in the same race
# against each other, 4,936 pairs in LMU's result files. 0.107% a lap, 0.085 to
# 0.123 with other races drawn, the same for GT3 and Hypercar, and within the
# margin at nearly every track - where a fixed number of seconds is not: 0.08 at
# Monza, 0.28 at Le Mans. Some of it may be a driver easing off, so it errs dear.
# Not learnt from the driver's own laps: one pair of stints knows it to +-0.5.
SAVE_COST_SHARE = 0.001

# The same in seconds, for the pure maths without a lap time. Older:
# what saving fuel costs in lap time, seconds a lap for each 1% less burn.
# From published guidance, not measured on the owner's car (researched 14 Dec 2026):
#  - lift-and-coast costs 0.1-0.3 s per lifted corner (iRacing guidance);
#    lifting into the 3 or so big stops of a lap for 5-10% less burn gives
#    0.03-0.18 s a lap per 1%;
#  - one LMU test (Coach Dave, Spa): 3.45 -> 2.0 L a lap for 0.7 s, about
#    0.02 s per 1% - a single pair of laps;
#  - heavy saving costs more than linearly (F1: up to 0.3 s a lap).
# 0.08 is the middle of the per-corner range: 5% less burn = 0.4 s a lap.
# Saves asked for here are small (the game's +3 at most, some 8 percent),
# which is where the linear figure holds best. Replace it with a timed
# lift-and-coast lap (config fuel_save_cost). It only decides whether saving
# a stop away is faster than making it.
SAVE_COST_PER_PERCENT = 0.08

# The most saving ever asked for, as the game's own fuel page counts it: its
# Save Target +3 is a full tank made to last three laps longer than normal.
# The owner's limit (16 Dec 2026).
MAX_SAVE_LAPS_PER_STINT = 3.0


def saving_target(fuel_now: float, distance: float, s: FuelSettings,
                  floor: float) -> float:
    """The burn that takes this tank `distance` laps to the flag, for a driver
    asked to save. It aims to have the whole reserve left, since nobody hits a
    figure to the hundredth and there is no stop left to put it right; near
    the floor, as much of it as can be kept."""
    keep = min(s.reserve, max(s.finish_reserve, fuel_now - floor * distance))
    return (fuel_now - keep) / distance


def lowest_burn(s: FuelSettings, max_save_laps: float) -> float:
    """The least a lap a save may ask for: the game's Save Target at +N.

    Counted from your NORMAL burn, never today's. Counted from today's, every
    lap you saved moved the target down again: at Watkins Glen the owner was two
    laps of saving in and was asked for two more, which the game's +3 could
    not reach (16 Dec 2026). The game said 2.86 %VE at +2 there: 35 laps a
    tank, so 33 normally, on a normal burn of 3.02 to 3.08. Whole laps, as
    there. With no normal burn known there is nothing to count from, so no
    saving is asked for at all.
    """
    normal = s.normal_per_lap
    if s.tank_capacity <= 0 or normal <= 0 or max_save_laps <= 0:
        return s.fuel_per_lap
    return s.tank_capacity / (round(s.tank_capacity / normal) + max_save_laps)

# The steps LMU offered, in an LMP2 (26 Dec 2026): +4 on 74.7 L of 28 laps but not
# +5, no more than +3 on 75.0 L of 29, +1 on 12 laps but not +2. So by the burn it
# asks for, against its own: 90.5% was on offer, 88.3% was not.
MAX_SAVE_STEP = 4
LEAST_OF_PUSH = 0.895
# That own burn, against your normal one of 2.535: 75.0 L read 29 laps and 74.7 L
# read 28, so 2.576 to 2.586. At a hard lap's 2.61 the first was a lap out.
GAME_COUNTS = 1.018
# A step up is worth it when it asks for hardly less than the dash does: then
# the car's own lights keep the reserve.
STEP_UP = 0.01


def save_base(fuel: float, fraction: float, hard_lap: float) -> int:
    """The lap LMU's fuel page has the tank end on without a Save Target,
    counted from the start of this one: whole laps, at a hard lap's burn."""
    return math.floor(fuel / hard_lap + fraction + 1e-9)


def save_step(base: int, laps: int, fuel: float, fraction: float,
              target: float, was: float = 0.0) -> int:
    """The Save Target that reaches the end of lap `laps`; 0 for none.

    The game's +N is N whole laps more than `base`, on a tank that is empty at
    the line: it keeps no reserve. So the dash's own burn always goes with it.
    `was`: the laps the tank did when it could first be set, not rounded. What the game has on offer goes by
    that: a step set then is still on with few laps to go.
    """
    was = max(was, base)

    def offered(step: int) -> bool:
        return (1 <= step <= MAX_SAVE_STEP and was > 0
                and was / (int(was + 1e-9) + step) >= LEAST_OF_PUSH)

    step = laps - base
    if step < 0 or step and not offered(step):
        return 0
    nxt = base + step + 1 - fraction
    if offered(step + 1) and fuel / nxt >= target * (1.0 - STEP_UP):
        return step + 1
    return step

# Odds on the last stop are worth having however far out it is, but not at
# any cost: beyond this many laps the simulation is thinned to keep a frame
# under a tenth of a second.
MC_LAST_STOP_MAX_LAPS = 80


def _laps_of_fuel_needed(laps_to_flag: int, laps_before_stop: int, s: FuelSettings) -> float:
    """Racing distance from pit exit to the flag, expressed in laps."""
    after = laps_to_flag - laps_before_stop
    if after <= 0:
        return 0.0
    # The first lap out of the pits is short: you rejoin partway round.
    return (after - 1) + (1.0 - s.pit_exit_fraction)


def service_time(add: float, s: FuelSettings) -> tuple[float, float]:
    """(time on the fuel, total stationary time) for a stop taking `add`.

    The crew overhead - placing the car, nozzle in and out - is charged once
    on any stop that takes fuel at all, and not at all on one that does not.
    It is a fixed cost, so it never changes what one more lap of fuel costs.
    Tyres and other service come AFTER the fuelling in LMU, not alongside
    it, so they add to it: more fuel costs its flow time with tyres too.
    """
    if add <= 0:
        return 0.0, s.other_service_time
    flow = add / s.refuel_rate if s.refuel_rate > 0 else 0.0
    fuelling = flow + s.refuel_overhead
    return fuelling, fuelling + s.other_service_time


def stop_stationary(add: float, s: FuelSettings) -> tuple[float, float]:
    """`service_time` for the next stop, held to the race's minimum: where the
    crew is done sooner, the rest of it is waited out."""
    fuelling, still = service_time(add, s)
    return fuelling, max(still, s.min_stop - s.pit_lane_loss - s.repair_time)


def _fuel_at_stop(fuel_now: float, lap_fraction: float, laps_before_stop: int,
                  s: FuelSettings) -> float:
    """Litres left when you arrive at the pumps."""
    laps_to_pumps = (1.0 - lap_fraction) + (laps_before_stop - 1)
    return fuel_now - laps_to_pumps * s.fuel_per_lap - s.pit_lane_fuel


def latest_stop_crossing(fuel_now: float, lap_fraction: float,
                         s: FuelSettings) -> int:
    """The last crossing you can still pit on before the tank runs dry.

    Answers "how much longer can I stay out?", which decides whether the
    stop in front of you is genuinely the last one.
    """
    s.validate()
    usable = fuel_now - s.pit_lane_fuel
    if usable <= 0:
        return 1
    laps = usable / s.fuel_per_lap - (1.0 - lap_fraction) + 1.0
    return max(1, int(math.floor(laps + 1e-9)))


def next_stop_window(laps_to_flag: int, stops_left: int, latest: int,
                     s: FuelSettings) -> Optional[tuple[int, int]]:
    """First and last crossing the next stop can be made on.

    Too early and the tankfuls after it no longer reach the flag, which costs
    a stop more; too late and the tank is dry. Every stop after it is made as
    late as a full tank allows. With one stop left the opening is the lap
    `StopPlan.earliest_last_stop` names.
    """
    if stops_left < 1 or s.tank_capacity <= 0:
        return None
    latest = max(1, min(latest, laps_to_flag - 1))
    stint = latest_stop_crossing(s.tank_capacity, s.pit_exit_fraction, s)
    later = (stops_left - 1) * stint
    first = next((k for k in range(1, latest)
                  if not _add_for(laps_to_flag, k + later, 0.0, s)[2]), latest)
    return first, latest


def _add_for(laps_to_flag: int, laps_before_stop: int, fuel_at_stop: float,
             s: FuelSettings) -> tuple[float, float, bool]:
    """Returns (litres to add, litres needed, tank-limited?)."""
    needed = _laps_of_fuel_needed(laps_to_flag, laps_before_stop, s) * s.fuel_per_lap
    if needed > 0:
        needed += s.reserve
    # A negative arrival level means you never reach the pumps (flagged
    # elsewhere); the tank cannot be below empty, so do not "add" the deficit.
    add = max(0.0, needed - max(fuel_at_stop, 0.0))
    limited = False
    if s.tank_capacity > 0:
        room = max(0.0, s.tank_capacity - max(fuel_at_stop, 0.0))
        if add > room + 1e-9:
            add, limited = room, True
    return add, needed, limited


def laps_on_fill(level: float, crossing: int, s: FuelSettings) -> int:
    """How many laps a fill to `level` gives, from the line after the stop at
    `crossing`: whole laps, with the reserve in hand. 14 for a stop on lap 63
    that reaches a flag on lap 77."""
    if s.fuel_per_lap <= 0:
        return 0
    # What the stop costs before its first lap: out of the lane to the line.
    first = _laps_of_fuel_needed(crossing + 1, crossing, s)
    return max(0, math.floor((level - s.reserve) / s.fuel_per_lap - first
                             + 1 + 1e-6))


# Enough stops for a 24-hour race; a loop guard, not a strategy.
_MAX_LATER_STOPS = 60


@dataclass(frozen=True)
class ChainStop:
    """One stop between now and the flag, as it is expected to be made."""

    crossing: int        # the k-th crossing from now
    arrival: float       # in the tank on reaching the pumps
    add: float           # put in
    seconds: float       # lost to it: lane plus standing still

    @property
    def fill_to(self) -> float:
        return self.arrival + self.add


def stop_chain(laps_to_flag: int, first_at: int, fuel_at_first: float,
               first_add: float, s: FuelSettings) -> list[ChainStop]:
    """Every stop between now and the flag, the one being planned first.

    The stop being planned first, then each one the tank forces after it,
    placed on the latest crossing the fuel allows - which is how they are
    actually made: at Road Atlanta the car came in on 2.1% and 1.4%. The
    last one takes only what the rest of the race needs.

    Charging only the next stop is what made the lap count run long: with
    two stops left in a 2h24 race it was three laps over the real flag for
    the first forty laps, and lost a lap of that error at every stop made.
    """
    arrival = max(fuel_at_first, 0.0)
    _, stationary = stop_stationary(first_add, s)
    chain = [ChainStop(first_at, arrival, first_add,
                       s.pit_lane_loss + stationary + s.repair_time)]
    if s.tank_capacity <= 0:
        return chain            # no tank size: nothing to say when it runs out
    level = min(s.tank_capacity, arrival + first_add)
    at = first_at
    # Never more stops than the race needs. Stopping early - "next crossing"
    # is the default long before the window opens - can force one extra
    # behind it, but nobody makes that stop: at Long Beach the car was told
    # to expect two and made one, at lap 29, and the stop that never came
    # cost the count a lap. One too few stops costs a lap of spare fuel; one
    # too many costs a lap of fuel you needed.
    # Counted from what is aboard now, a stop at a time each adding at most a
    # tankful: the fewest stops that reach the flag, whenever they are made.
    total = (_laps_of_fuel_needed(laps_to_flag, first_at, s)
             * s.fuel_per_lap + s.reserve)
    shortfall = total - arrival
    later_allowed = max(0, math.ceil(shortfall / s.tank_capacity - 1e-9) - 1)
    for _ in range(min(later_allowed, _MAX_LATER_STOPS)):
        need = _laps_of_fuel_needed(laps_to_flag, at, s) * s.fuel_per_lap
        if need <= 0 or level >= need + s.reserve - 1e-9:
            break
        # From the pit exit after crossing `at`, as far as this level goes.
        k = latest_stop_crossing(level, s.pit_exit_fraction, s)
        nxt = at + k
        if nxt >= laps_to_flag:
            break               # reaches the line, just not with the reserve
        arrival = max(0.0, _fuel_at_stop(level, s.pit_exit_fraction, k, s))
        rest = _laps_of_fuel_needed(laps_to_flag, nxt, s) * s.fuel_per_lap + s.reserve
        add_here = min(s.tank_capacity - arrival, max(0.0, rest - arrival))
        _, stationary = service_time(add_here, s)
        chain.append(ChainStop(nxt, arrival, add_here, s.pit_lane_loss + stationary))
        level, at = arrival + add_here, nxt
    return chain


def stop_delays(laps_to_flag: int, laps_before_stop: int, fuel_at_stop: float,
                add: float, s: FuelSettings) -> dict[int, float]:
    """Every stop between now and the flag: crossing -> seconds lost there."""
    return {c.crossing: c.seconds for c in
            stop_chain(laps_to_flag, laps_before_stop, fuel_at_stop, add, s)}


def _same_delays(a: dict[int, float], b: dict[int, float]) -> bool:
    return a.keys() == b.keys() and all(abs(a[k] - b[k]) < 0.25 for k in a)


def _first_after(now: float, car: CarTiming, zero_hour: float,
                 delays: dict[int, float], noise=(),
                 jitter: float = 0.0) -> tuple[int, float]:
    """(lap number, time) of a car's first crossing at or after zero.

    `noise[k-1]` is how late the scatter has made the car by its k-th
    crossing; beyond the list the last one stands.
    """
    # Run some hundred thousand times a second by the odds, so written out.
    lap_time = car.lap_time
    t = now + (1.0 - car.lap_fraction) * lap_time
    stops = []
    owed = 0.0
    for lap, d in delays.items():
        if d:
            d += jitter
            if d < 0.0:
                d = 0.0
            stops.append((lap, d))
            owed += d
    known = len(noise)
    k = 1
    while True:
        spent = 0.0
        for lap, d in stops:
            if lap <= k:
                spent += d
        at = (t + (k - 1) * lap_time + spent
              + (noise[(k if k < known else known) - 1] if known else 0.0))
        if at >= zero_hour or k >= _MAX_LAPS:
            return car.laps_done + k, at
        # In strides while that cannot step over it, then lap by lap.
        stride = int((zero_hour - at - owed) / lap_time) - 2
        k += stride if stride > 1 else 1


def _ahead(a: tuple[int, float], b: Optional[tuple[int, float]]) -> bool:
    """Does crossing `a` take the flag rather than `b`? (lap number, time).

    The flag falls when the overall leader crosses after zero: the car on the
    highest lap, and of those on the same lap the first to finish it.
    """
    return b is None or a[0] > b[0] or (a[0] == b[0] and a[1] < b[1])


def _laps_for(car: CarTiming, time_remaining: float) -> int:
    return int(max(time_remaining, 0.0) / car.lap_time) + 2


def _other_delays(car: CarTiming, laps: int) -> Optional[dict[int, float]]:
    """The stops of the coin flip's other side; None when there is none."""
    if not car.pit_stops_uncertain and car.needless_stop <= 0:
        return None
    stops = (car.pit_stops_remaining + 1 if car.other_stops is None
             else car.other_stops)
    loss = car.pit_loss if car.other_pit_loss is None else car.other_pit_loss
    return spread_stop_delays(stops, loss, laps)


def _other_chance(car: CarTiming) -> float:
    """How often the odds take that other side."""
    return car.other_chance if car.pit_stops_uncertain else car.needless_stop


def _sample_lap(rng: random.Random, mean: float, sigma: float) -> float:
    """A plausible lap time: normal, clipped so one bad draw cannot run away."""
    if sigma <= 0:
        return mean
    lap = rng.gauss(mean, sigma)
    low, high = mean * 0.90, mean * 1.35
    return low if lap < low else high if lap > high else lap


# How far the laps still to come stray, on average, from the pace planned with
# (the median of the last eight), in %: (sigmas out, %). It does not shrink with
# the laps left, as scatter drawn lap by lap does: 85,000 runs of 3 to 48 laps
# in 223 dry LMU races (25 Dec 2026) all gave about this. A stint has its own
# pace, and a slow lap costs more than a quick one gains. Without it "0.5 to 5%"
# came true one time in nine.
PACE_DRIFT = ((-2.33, -1.7), (-1.64, -0.85), (-1.0, -0.35), (0.0, 0.25),
              (1.0, 1.05), (1.64, 2.3))
# You and the leader drift together only a little (measured: 0.19 to 0.31).
DRIFT_SHARED = 0.25


# The same in the wet, where it does grow with the time left: the line gets
# quicker. From 20 drives in real rain races (25 Dec 2026), against the pace planned
# with. On the dry figures "under 2%" came true 18% of the time in the rain.
WET_DRIFT_SOON = ((-2.33, -3.3), (-1.64, -2.5), (-1.0, -1.7), (0.0, -0.5),
                  (1.0, 0.4), (1.64, 1.5))
WET_DRIFT_LONG = ((-2.33, -8.5), (-1.64, -6.0), (-1.0, -4.7), (0.0, -2.0),
                  (1.0, 0.6), (1.64, 2.7))
WET_SOON, WET_LONG = 20 * 60.0, 40 * 60.0       # seconds left for each
# One track for everybody: you and the leader quicken together (0.57 to 0.90).
WET_DRIFT_SHARED = 0.8


@dataclass(frozen=True)
class Drift:
    """How far the pace may be off, all the way to the flag."""
    table: tuple = PACE_DRIFT
    shared: float = DRIFT_SHARED


def drift_for(remaining: float, wet: bool) -> Drift:
    if not wet:
        return Drift()
    part = min(1.0, max(0.0, (remaining - WET_SOON) / (WET_LONG - WET_SOON)))
    # In steps, so the odds do not change with every second on the clock.
    part = round(part * 10) / 10
    return Drift(tuple((z, a + (b - a) * part) for (z, a), (_, b)
                       in zip(WET_DRIFT_SOON, WET_DRIFT_LONG)), WET_DRIFT_SHARED)


def pace_drift(z: float, table: tuple = PACE_DRIFT) -> float:
    """The factor on a lap time for a race `z` sigmas from the usual one."""
    if z <= table[0][0]:
        return 1.0 + table[0][1] / 100.0
    for (z0, a), (z1, b) in zip(table, table[1:]):
        if z <= z1:
            return 1.0 + (a + (b - a) * (z - z0) / (z1 - z0)) / 100.0
    return 1.0 + table[-1][1] / 100.0


# The odds worked out last, by everything they were asked with.
ODDS_KEPT = 8
_ODDS_KNOWN: dict = {}


def lap_count_distribution(
    now: float,
    time_remaining: float,
    leader: CarTiming,
    me: CarTiming,
    sigma_leader: float,
    sigma_me: float,
    my_stop_delays: Optional[dict[int, float]] = None,
    runs: int = 1500,
    seed: Optional[int] = None,
    sigma_pit_loss: float = 0.0,
    on_the_clock: bool = False,
    rivals: tuple[CarTiming, ...] = (),
    contest: bool = False,
    i_am_leader: bool = False,
    slack: Optional[dict[int, float]] = None,
    drift: Optional[Drift] = None,
) -> dict[int, float]:
    """P(you have to complete N more laps), over everything that is uncertain.

    Both timelines are sums of noisy laps, and the answer is whichever side of
    your crossing the leader's flag happens to fall on.  Sampling is the
    honest way to see how close to that boundary you are.

    Lap-time scatter is the small part. Two things move the flag by more
    than it ever does, and both are sampled here too, because a number built
    without them once read "<1%" on a race that went one lap longer:

    - every stop's time, yours and the leader's, is drawn around its figure
      with `sigma_pit_loss` - a lane time is a table entry, not a measurement;
    - when the leader's stop count is a guess (`pit_stops_uncertain`), half
      the runs give them one more. A stop is a quarter of a lap, so the flag
      lands on the other side of your crossing in a good share of those;
    - their tyres, which cannot be seen: changed in half the runs;
    - with `drift`, the pace itself, yours and that of the front: it is off by
      the same share on every lap to come (`Drift`).

    With `contest` the flag goes to whoever leads at the end of each run
    (`predict_race_end`). The lap-time scatter is then shared by the cars at
    the front - traffic and yellows hold them all up, and the first home of
    several scattered separately would be early every time, which is the
    direction that runs you dry. Their stops are drawn one by one.

    `slack`, when given, is filled in: per lap count, the fewest seconds by
    which your last crossing came after the flag in any run. That much sooner
    and it would have been a lap more.
    """
    leader.validate()
    me.validate()
    # One plan asks the same question more than once: with the stop and
    # without, flat out and saving. With a fixed seed the answer is the same.
    asked = None if seed is None else (
        now, time_remaining, leader, me, sigma_leader, sigma_me,
        tuple((my_stop_delays or {}).items()), runs, seed, sigma_pit_loss,
        on_the_clock, tuple(rivals), contest, i_am_leader, drift)
    if asked in _ODDS_KNOWN:
        dist, least = _ODDS_KNOWN[asked]
        if slack is not None:
            slack.update(least)
        return dict(dist)
    if slack is None:
        slack = {}
    rng = random.Random(seed)
    zero_hour = now + max(time_remaining, 0.0)
    my_stop_delays = my_stop_delays or {}

    est_laps = int(max(time_remaining, 0.0) / leader.lap_time) + 2
    leader_delays = spread_stop_delays(
        leader.pit_stops_remaining, leader.pit_loss, est_laps
    )
    one_more = _other_delays(leader, est_laps)
    field = [(car, spread_stop_delays(car.pit_stops_remaining, car.pit_loss,
                                      _laps_for(car, time_remaining)),
              _other_delays(car, _laps_for(car, time_remaining)))
             for car in rivals] if contest else []

    def unseen(car: CarTiming, other: bool) -> float:
        """What this run's stop costs a car beyond its figure."""
        extra = 0.0
        if car.tyre_time > 0 and not (other and car.other_pit_loss is not None):
            extra += car.tyre_time * (0.5 if rng.random() < 0.5 else -0.5)
        if car.pit_loss_sigma > 0:
            extra += rng.gauss(0.0, car.pit_loss_sigma)
        return extra

    def stop(delays: dict[int, float], lap: int, jitter: float) -> float:
        planned = delays.get(lap) if delays else None
        return max(0.0, planned + jitter) if planned else 0.0

    counts: dict[int, int] = {}
    for _ in range(runs):
        delays = one_more if one_more is not None and rng.random() < _other_chance(leader) \
            else leader_delays
        # One draw per car per run: the same lane is the same lane at every
        # stop, and it is the figure that is uncertain, not each visit.
        jitter_leader = rng.gauss(0.0, sigma_pit_loss) if sigma_pit_loss > 0 else 0.0
        jitter_me = rng.gauss(0.0, sigma_pit_loss) if sigma_pit_loss > 0 else 0.0
        jitter_leader += unseen(leader, delays is one_more)

        # Leader runs until the first crossing on or after the hour.
        pace, my_pace = leader.lap_time, me.lap_time
        if drift:
            z = rng.gauss(0.0, 1.0)
            pace *= pace_drift(z, drift.table)
            my_pace *= pace_drift(drift.shared * z + math.sqrt(
                1.0 - drift.shared ** 2) * rng.gauss(0.0, 1.0), drift.table)
        part = 1.0 - leader.lap_fraction
        driven = part * _sample_lap(rng, pace, sigma_leader)
        late = driven - part * leader.lap_time
        noise = [late]
        t = now + driven
        lap = 1
        t += stop(delays, lap, jitter_leader)
        while t < zero_hour and lap < _MAX_LAPS:
            lap += 1
            driven = _sample_lap(rng, pace, sigma_leader)
            late += driven - leader.lap_time
            noise.append(late)
            t += driven + stop(delays, lap, jitter_leader)
        leader_finish = zero_hour if on_the_clock else t
        best = None if i_am_leader else (leader.laps_done + lap, t)
        for car, planned, other in field:
            flip = other is not None and rng.random() < _other_chance(car)
            jitter = unseen(car, flip) + (
                rng.gauss(0.0, sigma_pit_loss) if sigma_pit_loss > 0 else 0.0)
            theirs = _first_after(now, car, zero_hour,
                                  other if flip else planned, noise, jitter)
            if _ahead(theirs, best):
                best = theirs
        if contest:
            leader_finish = best[1] if best is not None else math.inf

        # You run until your first crossing on or after that.
        t = now + (1.0 - me.lap_fraction) * _sample_lap(rng, my_pace, sigma_me)
        lap = 1
        t += stop(my_stop_delays, lap, jitter_me)
        flag = leader_finish
        while t < leader_finish and lap < _MAX_LAPS:
            if contest and t >= zero_hour and _ahead((me.laps_done + lap, t), best):
                flag = zero_hour            # the flag is yours
                break
            lap += 1
            t += _sample_lap(rng, my_pace, sigma_me) + stop(my_stop_delays, lap, jitter_me)
        counts[lap] = counts.get(lap, 0) + 1
        slack[lap] = min(slack.get(lap, math.inf), t - flag)

    dist = {laps: n / runs for laps, n in sorted(counts.items())}
    if asked is not None:
        while len(_ODDS_KNOWN) >= ODDS_KEPT:
            _ODDS_KNOWN.pop(next(iter(_ODDS_KNOWN)))
        _ODDS_KNOWN[asked] = (dict(dist), dict(slack))
    return dist


def laps_at_confidence(dist: dict[int, float], confidence: float) -> int:
    """Smallest lap count that covers at least `confidence` of the outcomes."""
    if not dist:
        return 0
    cumulative = 0.0
    laps = 0
    for laps in sorted(dist):
        cumulative += dist[laps]
        if cumulative >= confidence - 1e-9:
            return laps
    return laps


def _shifted(end: RaceEnd, laps: int, lap_time: float) -> RaceEnd:
    """The same race with your flag `laps` further on (or sooner)."""
    if not laps or end.my_laps_remaining + laps < 1:
        return end
    over = lap_time if laps > 0 else 0.0
    return replace(end, my_laps_remaining=end.my_laps_remaining + laps,
                   my_finish_time=end.my_finish_time + laps * lap_time,
                   buffer=over, extra_lap_threshold=over,
                   save_lap_threshold=lap_time - over)


# An obligatory stop is planned with this many seconds to spare in its window.
# The line is not where the stop is: at Zandvoort the lane began 1.5 s before
# it and the box was 15 s after. Whether the game counts from the lane or the
# box has not been seen, so both have to be inside.
WINDOW_EARLY = 10.0
WINDOW_LATE = 30.0
# More of it before the pit lap moves back to a later one.
WINDOW_ROOM = 10.0


def window_crossings(opens: float, closes: float, me: CarTiming,
                     room: float = 0.0) -> tuple[int, int]:
    """First and last crossing a stop inside the pit window can be made on.

    Seconds from now. Past saving, or a window shorter than a lap, it is the
    nearest lap there is: late is all that is left then.
    """
    def laps(seconds: float) -> float:
        return seconds / me.lap_time + me.lap_fraction

    last = max(1, math.floor(laps(closes - WINDOW_LATE - room) + 1e-9))
    return min(last, max(1, math.ceil(laps(opens + WINDOW_EARLY) - 1e-9))), last


# The last fill also covers an extra lap this many seconds short of possible.
# The odds are 1500 draws: a lap they never saw turned up at 0.1% once the stop
# was made, with the hose out and nothing to be done about it (Watkins Glen,
# 19 Dec 2026). A lap of energy is a second or two at the pump.
FILL_CUSHION = 10.0


def plan_stop(
    now: float,
    time_remaining: float,
    leader: CarTiming,
    me: CarTiming,
    fuel_now: float,
    settings: FuelSettings,
    laps_before_stop: int = 1,
    i_am_leader: bool = False,
    sigma_leader: float = 1.5,
    sigma_me: float = 1.5,
    confidence: float = 0.90,
    mc_runs: int = 1500,
    mc_max_laps: int = 25,
    seed: Optional[int] = None,
    max_save_laps: float = MAX_SAVE_LAPS_PER_STINT,
    save_cost: float = SAVE_COST_PER_PERCENT,
    on_the_clock: bool = False,
    stay_out_chance: float = 0.05,
    by_the_odds: bool = False,
    rivals: tuple[CarTiming, ...] = (),
    contest: bool = False,
    count_shift: int = 0,
    keep_stop: int = 0,
    keep_room: float = 0.0,
    pit_window: Optional[tuple[float, float]] = None,
    cover_to: int = 0,
) -> StopPlan:
    """The whole calculation: predict the flag, then fuel for it.

    `count_shift` plans for the flag that many laps from where the timeline
    puts it (the odds say so: `Engine._likely_count`). `keep_stop` is the
    crossing the stop was planned on: a later one only counts as in reach
    with `keep_room` laps to spare. `pit_window` is there while an obligatory
    stop is still to be made: (seconds until it opens, until it closes). That
    stop is made, fuel or no fuel, and inside the window. `cover_to`: the
    crossing the tank has to reach, whatever its odds.

    There is a loop here because the answers feed each other - more fuel means
    a longer stop, a longer stop means you cross the line later, and crossing
    later can move you onto the other side of the leader's flag and change the
    lap count.  Three passes is plenty for it to settle.
    """
    settings.validate()
    me.validate()
    leader.validate()
    laps_before_stop = max(1, int(laps_before_stop))
    i_am_leader = i_am_leader and not on_the_clock
    contest = contest and not on_the_clock

    notes: list[str] = []
    alerts: list[str] = []
    pit_loss = max(settings.min_stop, settings.pit_lane_loss
                   + settings.other_service_time + settings.repair_time)
    race_end = None
    add = needed = 0.0
    tank_limited = False
    fuel_at_stop = _fuel_at_stop(fuel_now, me.lap_fraction, laps_before_stop, settings)

    def timeline(delays: dict[int, float]) -> RaceEnd:
        return _shifted(predict_race_end(
            now, time_remaining, leader, me,
            my_stop_delays=delays, i_am_leader=i_am_leader,
            on_the_clock=on_the_clock,
            rivals=rivals, contest=contest), count_shift, me.lap_time)

    delays = {laps_before_stop: pit_loss}
    for _ in range(6):
        race_end = timeline(delays)
        laps_to_flag = race_end.my_laps_remaining
        add, needed, tank_limited = _add_for(
            laps_to_flag, laps_before_stop, fuel_at_stop, settings
        )
        new_delays = stop_delays(laps_to_flag, laps_before_stop, fuel_at_stop,
                                 add, settings)
        if _same_delays(new_delays, delays):
            break
        delays = new_delays
    else:
        # Never settled - a stop count on the edge of a crossing. Take the
        # last timeline as it stands, consistently, rather than mix two.
        race_end = timeline(delays)
        laps_to_flag = race_end.my_laps_remaining
        add, needed, tank_limited = _add_for(
            laps_to_flag, laps_before_stop, fuel_at_stop, settings)
    pit_loss = delays[laps_before_stop]

    assert race_end is not None
    laps_to_flag = race_end.my_laps_remaining

    # Will there be a stop at all? Asked of the TANK, not of the hypothetical
    # stop's fuel sum. The app always plans the next stop, so once the last
    # one has been made it goes on charging a pit lane that will never be
    # entered again - and those thirty-odd seconds push a crossing past the
    # flag and take a lap off the count for the whole run to the end. A car
    # that can reach the line on what it is carrying is not going to stop,
    # so its timeline must not contain one.
    #
    # Decided once, here, rather than inside the loop above: the two
    # questions answer each other ("no fuel needed, so no stop" / "no stop,
    # so fuel needed") and iterating them oscillates instead of settling.
    no_stop = timeline({})
    need_without_stopping = (
        max(0.0, no_stop.my_laps_remaining - me.lap_fraction)
        * settings.fuel_per_lap + settings.finish_reserve)
    owed = (window_crossings(*pit_window, me)
            if pit_window is not None and no_stop.my_laps_remaining > 1 else None)
    stopping = owed is not None or fuel_now < need_without_stopping - 1e-9
    # When seconds decide whether a lap is added, the timeline says one thing
    # in one frame and another in the next, and a stop came and went with it.
    # With the tank good for the lap before, the odds of not stopping decide.
    # With a repair booked too: it does not force a stop. Left out, a race of 31
    # laps was planned as 30 (26 Dec 2026, 25 s of damage from the first lap).
    count = no_stop.my_laps_remaining
    if (by_the_odds and owed is None and 1 < count <= MC_LAST_STOP_MAX_LAPS
            and fuel_now >= need_without_stopping - settings.fuel_per_lap):
        odds = lap_count_distribution(
            now, time_remaining, leader, me, sigma_leader, sigma_me,
            my_stop_delays={}, runs=max(300, min(
                mc_runs, int(mc_runs * mc_max_laps / count))), seed=seed,
            sigma_pit_loss=settings.pit_loss_sigma,
            on_the_clock=on_the_clock or (i_am_leader and not contest),
            rivals=rivals, contest=contest, i_am_leader=i_am_leader,
            drift=settings.pace_drift)
        if not stopping and sum(
                p for laps, p in odds.items() if laps > count) > 0.5:
            # The likely lap is the next one: show and plan that.
            no_stop = _shifted(no_stop, 1, me.lap_time)
            stopping = fuel_now < (need_without_stopping
                                   + settings.fuel_per_lap - 1e-9)
        elif stopping and sum(
                p for laps, p in odds.items() if laps >= count) <= stay_out_chance:
            stopping = False
            no_stop = _shifted(no_stop, -1, me.lap_time)
        elif not stopping and sum(
                p for laps, p in odds.items() if laps >= count) < 0.5:
            # A lap that may come is not the likely one, saved for or not. Left
            # to the timeline, 32 laps were shown at 27%, and SET went from +3
            # to +2 and back with the seconds in it (26 Dec 2026).
            no_stop = _shifted(no_stop, -1, me.lap_time)
    # ...or the stop in the timeline asks for nothing, which says the same in
    # a different way: a stop that takes no fuel on is not a stop you make.
    # That is the other end of the race - nearly dry, a lap still owed, where
    # "you must stop" and "the stop needs no fuel" are both true at once and
    # the timeline has to pick the reading that does not call it done.
    # Not with a repair booked: a stop for that alone may well be made, and a
    # long repair can itself take away the lap the fuel was for.
    phantom = (add <= 0 and settings.repair_time <= 0 and owed is None
               and no_stop.my_laps_remaining > laps_to_flag)
    if not stopping or phantom:
        race_end, stopping, pit_loss = no_stop, False, 0.0
        delays = {}
        laps_to_flag = no_stop.my_laps_remaining
        add, needed, tank_limited = _add_for(
            laps_to_flag, laps_before_stop, fuel_at_stop, settings)

    # Tyres or other service planned: the timeline charges it, because a
    # longer stop is what moves the crossings. The FUEL also covers the stop
    # being only as long as its fuelling, in case the tyres stay on after all.
    cover_laps = laps_to_flag
    if stopping and settings.other_service_time > 0:
        bare = replace(settings, other_service_time=0.0)
        bare_end = timeline(stop_delays(laps_to_flag, laps_before_stop,
                                        fuel_at_stop, add, bare))
        cover_laps = max(laps_to_flag, bare_end.my_laps_remaining)
    # The same for a repair called off on the way in, or over sooner than the
    # game said: that can be a lap or more. Only where the tank has room - a
    # full tank is not short of anything because a repair might not happen.
    if stopping and settings.repair_time > 0:
        bare = replace(settings, other_service_time=0.0, repair_time=0.0)
        bare_end = timeline(stop_delays(laps_to_flag, laps_before_stop,
                                        fuel_at_stop, add, bare))
        laps = bare_end.my_laps_remaining
        if not _add_for(laps, laps_before_stop, fuel_at_stop, settings)[2]:
            cover_laps = max(cover_laps, laps)

    add_more, _, _ = _add_for(laps_to_flag + 1, laps_before_stop, fuel_at_stop, settings)
    add_less, _, _ = _add_for(max(laps_to_flag - 1, laps_before_stop),
                              laps_before_stop, fuel_at_stop, settings)

    # Simulating the scatter is only worth it once the flag is in sight. Far
    # from the end the lap count is dominated by traffic, stops and yellows
    # that no lap-time distribution captures - and the cost grows with every
    # lap simulated, which at 24 hours would stall the display.
    #
    # Except at the LAST stop, wherever it falls: the fill is decided there
    # and then, and "too early to call" is no answer. At Watkins Glen the
    # last stop came 26 laps out, one past the old cut-off, and the band
    # called the decision a planning estimate while it was being made.
    #
    # And except in practice or qualifying: no leader, no traffic to the flag,
    # only your own pace against the clock, so there is nothing to wait for
    # (the owner, 15 Dec 2026: "too early to tell" for a whole practice session).
    final_stint = not tank_limited
    slack: dict[int, float] = {}
    #
    # Leading is no certainty either: the flag is your own first crossing
    # after zero, and one just before it is a whole lap more. It was taken as
    # sure: with no stop left, NEED TO FINISH covered no extra lap at a 40%
    # chance of one. The sum is
    # the practice one - your crossings against the clock, nobody else's.
    distribution_available = (
        laps_to_flag <= mc_max_laps
        or ((final_stint or on_the_clock)
            and laps_to_flag <= MC_LAST_STOP_MAX_LAPS))
    if distribution_available:
        # Fewer runs the further out, so a frame costs about the same.
        runs = (mc_runs if laps_to_flag <= mc_max_laps else
                max(300, int(mc_runs * mc_max_laps / laps_to_flag)))
        dist = lap_count_distribution(
            now, time_remaining, leader, me, sigma_leader, sigma_me,
            my_stop_delays=delays,
            runs=runs, seed=seed,
            sigma_pit_loss=settings.pit_loss_sigma,
            on_the_clock=on_the_clock or (i_am_leader and not contest),
            rivals=rivals, contest=contest, i_am_leader=i_am_leader,
            slack=slack, drift=settings.pace_drift,
        )
    else:
        dist = {}

    def extra_chance() -> float:
        p = sum(prob for laps, prob in dist.items() if laps > laps_to_flag)
        # A stop the leader has no need for is put in at a guessed chance: a
        # run or three in 1500 of it is no finding, and the pill flipped
        # between SURE and UNLIKELY on them. Every other chance counts.
        return 0.0 if leader.needless_stop > 0 and p <= 0.002 else p

    p_extra = extra_chance()
    # The rule: ANY chance of an extra lap, and the recommended load covers
    # it. Running dry on the last lap is the one outcome this app exists to
    # prevent, and it is never worth the few seconds of pit time the extra
    # energy costs. The confidence level can only push the count higher
    # still (a real chance of two extra laps); it can never argue it down.
    rec_laps = laps_to_flag
    if dist:
        rec_laps = max(rec_laps, laps_at_confidence(dist, confidence))
    if p_extra > 0.0:
        rec_laps = max(rec_laps, laps_to_flag + 1)
    cover_laps = max(cover_laps, cover_to)
    rec_laps = max(rec_laps, cover_laps)
    rec_add, _, rec_limited = _add_for(rec_laps, laps_before_stop, fuel_at_stop, settings)

    # The stop will take as long as the RECOMMENDED load needs, not the exact
    # one the timeline was built with. Re-run it once with the real stop
    # length: crossing later can only move the leader's flag ahead of one of
    # your crossings, so the lap count can drop but never rise, and the loads
    # already computed remain sufficient.
    #
    # Later stops cannot move here: there are only any when this one fills
    # the tank, and then the recommended load fills it too.
    rec_delays = stop_delays(laps_to_flag, laps_before_stop, fuel_at_stop,
                             rec_add, settings) if stopping else {}
    if stopping and not _same_delays(rec_delays, delays):
        delays = rec_delays
        pit_loss = delays[laps_before_stop]
        race_end = timeline(delays)
        if race_end.my_laps_remaining < laps_to_flag:
            laps_to_flag = race_end.my_laps_remaining
            add, needed, tank_limited = _add_for(
                laps_to_flag, laps_before_stop, fuel_at_stop, settings)
            add_more, _, _ = _add_for(laps_to_flag + 1, laps_before_stop,
                                      fuel_at_stop, settings)
            add_less, _, _ = _add_for(max(laps_to_flag - 1, laps_before_stop),
                                      laps_before_stop, fuel_at_stop, settings)
            p_extra = extra_chance()
            rec_laps = max(laps_to_flag + (1 if p_extra > 0.0 else 0),
                           laps_at_confidence(dist, confidence) if dist else 0,
                           cover_laps)
            rec_add, _, rec_limited = _add_for(
                rec_laps, laps_before_stop, fuel_at_stop, settings)
    refuel_time, stop_time = stop_stationary(add, settings)
    stop_time += settings.repair_time

    # A FILL covers any chance of an extra lap, since the stop is made anyway.
    # A stop only for the extra lap is another matter: thirty seconds, for a
    # 1% chance (the owner, 15 Dec 2026: LAST STOP on one card, 0 STOPS on the
    # other). Up to `stay_out_chance` the tank has to reach the expected flag
    # only; above it, the extra lap too - by saving, or with a stop.
    def to_line(laps: int) -> float:
        return (max(0.0, laps - me.lap_fraction) * settings.fuel_per_lap
                + settings.finish_reserve)

    laps_to_reach = (max(laps_to_flag, cover_to)
                     if p_extra <= stay_out_chance else rec_laps)
    reaches = owed is None and fuel_now >= to_line(laps_to_reach) - 1e-9
    short_if_extra = reaches and fuel_now < to_line(rec_laps) - 1e-9
    plan_delays = delays if stopping else {}
    # A tank that does not reach the flag at all is a stop too, though that
    # stop may itself take away the lap it is for: the car in front comes round
    # first. Left out, the plan said no stop and the car ran dry on that lap
    # (a simulated 4 h at Spa, 24 Dec 2026).
    if (not stopping and not reaches and (distribution_available or phantom)
            and (phantom or fuel_now >= to_line(laps_to_flag) - 1e-9)):
        plan_delays = stop_delays(rec_laps, laps_before_stop, fuel_at_stop,
                                  rec_add, settings)
        pit_loss = plan_delays[laps_before_stop]

    def fill_level(extra: float) -> float:
        level = max(fuel_at_stop, 0.0) + extra
        return min(level, settings.tank_capacity) if settings.tank_capacity > 0 else level

    latest = latest_stop_crossing(fuel_now, me.lap_fraction, settings)
    sure = latest_stop_crossing(fuel_now - keep_room * settings.fuel_per_lap,
                                me.lap_fraction, settings)
    dry_first = owed is not None and latest < owed[0]
    if owed is not None:
        latest = min(latest, owed[1])
        sure = min(sure, window_crossings(*pit_window, me, WINDOW_ROOM)[1])
    if (1 <= keep_stop < latest and keep_stop >= sure
            and (owed is None or keep_stop >= owed[0])):
        latest = keep_stop
    earliest_last = next(
        (k for k in range(max(laps_before_stop, owed[0] if owed else 1), latest + 1)
         if not _add_for(laps_to_flag, k, _fuel_at_stop(
             fuel_now, me.lap_fraction, k, settings), settings)[2]), None)

    # The distance still to run, and what it costs. `laps_to_flag` counts
    # crossings, so the lap in progress counts as a whole one; what the
    # energy has to cover is the part of it that is left.
    laps_of_driving_left = max(0.0, laps_to_flag - me.lap_fraction)

    def planned(laps: int) -> list[ChainStop]:
        k = max(latest, laps_before_stop)
        level = _fuel_at_stop(fuel_now, me.lap_fraction, k, settings)
        return stop_chain(laps, k, level,
                          _add_for(laps, k, level, settings)[0], settings)

    # The safety lap fits when, stopping as late as the tank allows, the last
    # fill holds it and it takes no stop more. Asked of the stop made right now it did not, for as long
    # as the window was shut: a red MAX 34% on a fill that was fine (Spa, 16
    # Dec 2026).
    waiting_covers = False
    if rec_limited:
        chain = planned(rec_laps)
        waiting_covers = (
            len(chain) <= len(planned(laps_to_flag))
            and chain[-1].fill_to >= settings.reserve - 1e-6 + settings.fuel_per_lap
            * _laps_of_fuel_needed(rec_laps, chain[-1].crossing, settings))
    # Costed on the RECOMMENDED count, not the expected one: any chance of an
    # extra lap above zero is covered everywhere else in here, and "you can
    # get to the line on this" is the last claim that should quietly drop it.
    energy_to_finish = to_line(rec_laps)
    finishes_on_this_tank = reaches
    laps_can_stay_out = max(
        0.0,
        (fuel_now - settings.pit_lane_fuel) / settings.fuel_per_lap
        - (1.0 - me.lap_fraction),
    )

    finishes_before_stop = laps_to_flag <= laps_before_stop
    if finishes_before_stop:
        notes.append("You take the flag before this stop - no need to come in.")
    stops_after = max(0, len(delays) - 1)
    if tank_limited:
        notes.append("Tank cannot hold enough: another stop is needed."
                     if stops_after <= 1 else
                     f"Tank cannot hold enough: {stops_after} more stops after this one.")
    elif rec_limited and not waiting_covers:
        alerts.append("Tank cannot hold the safety lap - save energy on track.")
    if fuel_at_stop < 0:
        alerts.append("You run dry before reaching the pits at this stop lap.")
    if dry_first:
        alerts.append("Fuel runs out before the pit window opens - "
                      "that stop will not count.")
    notes += alerts
    if not distribution_available:
        notes.append(
            f"Still {laps_to_flag} laps from the flag - too far out to put odds "
            f"on the lap count."
        )
    elif leader.pit_stops_uncertain and not i_am_leader:
        # "in doubt" rather than "unknown": it may be a measured call that
        # happens to sit on the boundary, which is not the same as no
        # information at all - but costs the same lap either way.
        notes.append(
            f"leader's stops unsure (assuming "
            f"{leader.pit_stops_remaining}) - press L to set"
        )

    def later_stop_adds_a_lap() -> bool:
        """Is the count only this low because of a stop a car in front owes?

        When they make it is a guess. One planned before the clock ran out came
        a lap later: the count stood at 100%, the burn asked for used the spare
        up, and there was a lap more to do (a simulated 45 minutes at Monza,
        25 Dec 2026). So each of them without it, and all of them.
        """
        if on_the_clock or (i_am_leader and not contest):
            return False
        front = (leader, *rivals) if contest else (leader,)
        owing = [n for n, car in enumerate(front) if car.pit_stops_remaining > 0]
        for free in ([owing] if len(owing) == 1 else
                     [owing, *([n] for n in owing)] if owing else []):
            cars = [replace(car, pit_stops_remaining=0) if n in free else car
                    for n, car in enumerate(front)]
            end = _shifted(predict_race_end(
                now, time_remaining, cars[0], me, my_stop_delays=plan_delays,
                i_am_leader=i_am_leader, rivals=tuple(cars[1:]),
                contest=contest), count_shift, me.lap_time)
            if end.my_laps_remaining > laps_to_flag:
                return True
        return False

    strategy = _strategy(
        timeline=timeline, delays=plan_delays,
        fuel_now=fuel_now, me=me, s=settings, laps_to_flag=laps_to_flag,
        rec_laps=rec_laps if plan_delays else laps_to_reach, laps_before_stop=laps_before_stop, latest=latest,
        fill_safe=fill_level(rec_add), fill_exact=fill_level(add),
        this_is_last=bool(plan_delays) and not tank_limited,
        max_save_laps=max_save_laps, save_cost=save_cost, owed=owed)
    if short_if_extra:
        # Enough, but only just: the burn is one to hold, never "to spare".
        strategy.hold_per_lap = strategy.limit_per_lap

    # Only the level to fill to, never the count, the stops or a warning: the
    # extra lap is not expected, there is just no reason to leave it out.
    fill_safe = fill_level(rec_add)
    fill_laps = laps_to_flag + 1
    if (stopping and rec_laps < fill_laps
            and slack.get(laps_to_flag, math.inf) < FILL_CUSHION):
        def covering(crossing: int, level: float) -> float:
            need = (_laps_of_fuel_needed(fill_laps, crossing, settings)
                    * settings.fuel_per_lap + settings.reserve)
            if settings.tank_capacity > 0:
                need = min(need, settings.tank_capacity)
            return max(level, need)

        fill_safe = covering(laps_before_stop, fill_safe)
        rec_add = max(rec_add, fill_safe - max(fuel_at_stop, 0.0))
        for name in ("last_stop", "if_now"):
            it = getattr(strategy, name)
            if it is not None:
                setattr(strategy, name, replace(
                    it, fill_to=covering(it.crossing, it.fill_to)))

    # Running short must never happen (the owner, 24 Dec 2026). A fill for the
    # burn of the last few laps did, in 15 of 124 real last stints: saving up to
    # the stop and pushing after it is 13% more. So both fills are for the
    # hardest you have driven; RISKY gambles on the lap count, never the burn.
    # Nor does a fill count on saving where the tank has the room.
    hard = replace(settings, fuel_per_lap=max(settings.fuel_per_lap,
                                              settings.safe_per_lap))
    safe_laps = rec_laps
    if rec_laps < fill_laps and slack.get(laps_to_flag, math.inf) < FILL_CUSHION:
        safe_laps = fill_laps

    def enough(level: float, laps: int, crossing: int,
               stop: bool = bool(plan_delays)) -> tuple[float, int]:
        """(the level that is enough driven hard, the laps it gives)"""
        gives = laps_on_fill(level, crossing, settings)
        # Any stop in the plan, also the one for a tank that is all but dry
        # with a lap to go: that splash was for the burn of the moment.
        if not stop or level <= 0 or laps <= crossing:
            return level, gives
        need = (_laps_of_fuel_needed(laps, crossing, hard) * hard.fuel_per_lap
                + hard.reserve)
        if settings.tank_capacity > 0:
            need = min(need, settings.tank_capacity)
        level = max(level, need)
        return level, max(gives, laps_on_fill(level, crossing, hard))

    more = safe_laps + settings.safe_more_laps
    fill_exact, fill_laps_exact = enough(fill_level(add), laps_to_flag,
                                         laps_before_stop)
    fill_safe, fill_laps_safe = enough(fill_safe, more, laps_before_stop)
    anyway = None
    if plan_delays:
        rec_add = max(rec_add, fill_safe - max(fuel_at_stop, 0.0))
    else:
        anyway = (enough(fill_safe, more, laps_before_stop, True)
                  + enough(fill_exact, laps_to_flag, laps_before_stop, True))
        if anyway[0] <= fill_safe + 1e-6:
            anyway = None               # the tank does it, hard driven too
    for name in ("last_stop", "if_now"):
        it = getattr(strategy, name)
        if it is not None:
            safe, laps = enough(it.fill_to, more, it.crossing)
            exact, laps_exact = enough(it.fill_to_exact, laps_to_flag, it.crossing)
            setattr(strategy, name, replace(
                it, fill_to=safe, laps=laps, fill_to_exact=exact,
                laps_exact=laps_exact))
    strategy.hard_per_lap = max(settings.fuel_per_lap,
                                settings.push_per_lap or settings.safe_per_lap)
    last = strategy.last_stop
    if last is not None and strategy.stops_left == 1:
        strategy.next_limit = ((last.fill_to - settings.finish_reserve)
                               / max(1e-6, _laps_of_fuel_needed(
                                   rec_laps, last.crossing, settings)))
        likely = _laps_of_fuel_needed(laps_to_flag, last.crossing, settings)
        strategy.next_short = (last.fill_to - settings.finish_reserve
                               < likely * settings.fuel_per_lap * (1.0 - 1e-3))

    return StopPlan(
        strategy=strategy,
        if_in_anyway=anyway,
        fill_laps=fill_laps_safe,
        fill_laps_exact=fill_laps_exact,
        race_end=race_end,
        laps_to_flag=laps_to_flag,
        laps_before_stop=laps_before_stop,
        laps_after_stop=max(0, laps_to_flag - laps_before_stop),
        fuel_at_stop=fuel_at_stop,
        fuel_needed=needed,
        add=add,
        fill_to=fill_safe,
        fill_to_exact=fill_exact,
        fill_to_one_more=enough(fill_level(add_more), laps_to_flag + 1,
                                laps_before_stop)[0],
        add_one_more_lap=add_more,
        add_one_less_lap=add_less,
        extra_lap_litres=add_more - add,
        # What one more lap of fuel adds to the time standing still: its flow
        # time, tyres or not, since they are changed after the fuelling.
        extra_lap_seconds=max(0.0, stop_stationary(add_more, settings)[1]
                              - stop_stationary(add, settings)[1]),
        refuel_time=refuel_time,
        stop_time=stop_time,
        pit_loss=pit_loss,
        stops_after=stops_after,
        later_stops_time=sum(t for k, t in delays.items() if k != laps_before_stop),
        covers_without_service=rec_laps >= cover_laps > laps_to_flag,
        tank_limited=tank_limited or rec_limited,
        finishes_before_stop=finishes_before_stop,
        laps_of_driving_left=laps_of_driving_left,
        energy_to_finish=energy_to_finish,
        energy_to_finish_likely=to_line(laps_to_flag),
        finishes_on_this_tank=finishes_on_this_tank,
        laps_to_reach=laps_to_reach,
        fuel_now=fuel_now,
        left_at_flag=fuel_now - to_line(laps_to_flag) + settings.finish_reserve,
        left_if_extra=fuel_now - to_line(laps_to_flag + 1) + settings.finish_reserve,
        burn_that_does=max(0.0, fuel_now - settings.finish_reserve)
        / max(1e-6, laps_to_flag - me.lap_fraction),
        short_if_extra_lap=short_if_extra,
        laps_can_stay_out=laps_can_stay_out,
        laps_of_fuel=max(0.0, (fuel_now - settings.pit_lane_fuel)
                         / settings.fuel_per_lap),
        extra_lap_probability=p_extra,
        extra_lap_covered=rec_laps > laps_to_flag and not rec_limited,
        lap_certain=(distribution_available and p_extra <= 0.0
                     and not later_stop_adds_a_lap()
                     and slack.get(laps_to_flag, 0.0)
                     > 5.0 + SURE_PACE * max(0.0, time_remaining)),
        recommended_limited=rec_limited,
        distribution_available=distribution_available,
        latest_possible_stop=latest,
        earliest_last_stop=earliest_last,
        waiting_covers=waiting_covers,
        is_last_stop=not tank_limited,
        lap_probabilities=dist,
        recommended_laps=rec_laps,
        recommended_add=rec_add,
        confidence=confidence,
        notes=notes,
        alerts=alerts,
    )


def _strategy(*, timeline, delays: dict[int, float], fuel_now: float,
              me: CarTiming, s: FuelSettings, laps_to_flag: int, rec_laps: int,
              laps_before_stop: int, latest: int, fill_safe: float,
              fill_exact: float, this_is_last: bool,
              max_save_laps: float,
              save_cost: float = 0.0,
              owed: Optional[tuple[int, int]] = None) -> Strategy:
    """How many stops are left, whether saving fuel drops one, the last fill.

    One sum answers both questions. With k stops still to make, the fuel
    you can burn before the flag is what is aboard plus k tankfuls, less the
    reserve and the lane crawl at each stop. Spread over the distance left
    it gives the most you can burn a lap and still get there: above your
    burn, k stops are enough; below it, they are not - and how far below is
    how hard you would have to save.
    """
    b = s.fuel_per_lap
    margin = max(0, rec_laps - laps_to_flag)       # the plan's safety lap
    stops_left = len(delays)
    ordered = sorted(delays)

    def budget(k: int) -> float:
        if k == 0:
            return fuel_now - s.finish_reserve      # no fill left to choose
        return fuel_now + k * s.tank_capacity - s.reserve - k * s.pit_lane_fuel

    def distance(laps: int) -> float:
        return max(1e-6, laps - me.lap_fraction)

    floor = lowest_burn(s, max_save_laps) - 1e-9

    def most_per_lap(k: int, laps: int) -> float:
        if k == 0:
            return saving_target(fuel_now, distance(laps), s, floor)
        return budget(k) / distance(laps)

    spare = max(0.0, budget(stops_left) / b - distance(rec_laps))
    limit = (most_per_lap if s.skipping else
             lambda k, laps: budget(k) / distance(laps))(stops_left, rec_laps)
    hold = limit if spare < 1.0 else None
    at_flag = None if stops_left else most_per_lap(0, rec_laps)

    def stretch_for(k: int) -> tuple[float, float]:
        """(laps each stint must stretch, burn per lap) to make it on k
        stops. The same sum the "save a stop" offer is built on."""
        if k >= stops_left:
            return 0.0, b
        kept = {c: delays[c] for c in ordered[:k]}
        laps_k = timeline(kept).my_laps_remaining + margin
        target = most_per_lap(k, laps_k)
        if target >= b:
            return 0.0, target
        if target <= 0:
            return float("inf"), 0.0
        if k == 0:
            return distance(laps_k) - budget(0) / b, target
        return s.tank_capacity / target - s.tank_capacity / b, target

    fewest = 0 if owed is None else 1       # no saving that one away

    # Saving the last stop away also leaves the damage unrepaired. That is
    # not time won: what the damage costs a lap is not known here, so the
    # repair must never be what makes skipping the stop look fastest.
    unrepaired = s.repair_time if stops_left else 0.0

    options: tuple = ()
    best = 0
    if s.tank_capacity > 0 and b > 0:
        need = [stretch_for(k) for k in range(stops_left + 1)]

        def net(k: int, target: float) -> float:
            # Lap time lost saving, over every lap left, against the time
            # the stops not made would have cost. Flat out is the zero.
            if k >= stops_left:
                return 0.0
            saved_pct = max(0.0, 1.0 - target / b) * 100.0
            laps = distance(rec_laps)
            gain = sum(delays.values()) - sum(delays[c] for c in ordered[:k])
            if k == 0:
                gain -= unrepaired
            return saved_pct * save_cost * laps - gain

        # As now, and the fewest stops a burn you can hold gets you. It was
        # flat out / save 1 lap / save 2 laps, side by side: three ways to
        # choose between at speed, two of them usually no use.
        opts = [SaveOption(0.0, stops_left, b, 0.0)]
        k = next((k for k in range(fewest, stops_left) if need[k][1] >= floor), None)
        if k is not None:
            stretch, target = need[k]
            target = min(target, b)
            opts.append(SaveOption(stretch, k, target, net(k, target)))
        options = tuple(opts)
        # The fastest; on a tie the one with the least saving in it.
        best = min(range(len(opts)), key=lambda i: (round(opts[i].net_seconds, 3), i))

    save = None
    if stops_left > fewest and s.tank_capacity > 0:
        k = stops_left - 1
        kept = {c: delays[c] for c in ordered[:k]}
        laps_k = timeline(kept).my_laps_remaining + margin
        target = most_per_lap(k, laps_k)
        if target >= b:
            stretch = 0.0
        elif k == 0:
            # Only this tank: it has to stretch by the laps it is short.
            stretch = distance(laps_k) - budget(0) / b
        else:
            # A full stint at the target, against one at today's burn.
            stretch = (s.tank_capacity / target - s.tank_capacity / b
                       if target > 0 else float("inf"))
        save = FuelSave(
            stops=k, laps=laps_k, target_per_lap=max(0.0, target),
            now_per_lap=b, save_fraction=max(0.0, 1.0 - target / b),
            laps_per_stint=max(0.0, stretch),
            feasible=target > 0 and target >= floor,
            gain_seconds=(sum(delays.values()) - sum(kept.values())
                          - (unrepaired if k == 0 else 0.0)),
        )

    last = if_now = None
    stop_laps: tuple = ()
    if stops_left == 1 and this_is_last:
        if_now = LastStop(laps_before_stop, fill_safe, fill_exact,
                          is_next=True, projected=False)
        # A stop on the flag itself is none: it has to be a crossing sooner.
        latest = max(laps_before_stop, min(latest, laps_to_flag - 1))
    if if_now is not None and (laps_before_stop > 1 or latest <= 1):
        # This lap is the last the fuel allows, or you set the lap yourself.
        last, if_now = if_now, None
        stop_laps = (laps_before_stop,)
    elif stops_left >= 1:
        # Projected from the next stop made as late as the fuel allows,
        # which is how the stops are actually made. The pit window being open
        # changes nothing about that: the pin used to jump to the lap you were
        # on the moment it opened (the owner, 15 Dec 2026). Also when there is only
        # one stop left but the one being planned comes too early to be it:
        # "stop on the next crossing" fourteen laps before the window would
        # otherwise show the full tank a premature stop needs, not the
        # two-thirds the real last stop will.
        arrival = _fuel_at_stop(fuel_now, me.lap_fraction, latest, s)

        def stops_for(laps: int) -> list[ChainStop]:
            # Never more of them than are planned. The safety lap can be the
            # one a full tank does not hold: then it asked for a splash just
            # before the flag, and THAT was shown as the fill of the stop to
            # come - 10 where it wanted a full tank (found 23 Dec 2026).
            first_add, _, _ = _add_for(laps, latest, arrival, s)
            return stop_chain(laps, latest, arrival, first_add, s)[:stops_left]

        chain = stops_for(rec_laps)
        safe, exact = chain[-1], stops_for(laps_to_flag)[-1]
        last = LastStop(safe.crossing, safe.fill_to, exact.fill_to,
                        is_next=False, projected=True)
        stop_laps = tuple(c.crossing for c in chain)

    pit_per_lap = None
    if stop_laps and stop_laps[0] > me.lap_fraction:
        pit_per_lap = max(b, (fuel_now - s.pit_lane_fuel)
                          / (stop_laps[0] - me.lap_fraction))
    window = next_stop_window(laps_to_flag, stops_left, latest, s)
    if window is not None and owed is not None:
        window = min(window[1], max(window[0], owed[0])), window[1]
    return Strategy(stops_left=stops_left, spare_laps=spare, owed=owed,
                    pit_per_lap=pit_per_lap,
                    stop_seconds=sum(delays.values()) - unrepaired,
                    limit_per_lap=limit, hold_per_lap=hold, kept_per_lap=at_flag,
                    now_per_lap=b, save=save, last_stop=last,
                    max_save_laps=max_save_laps, stop_laps=stop_laps,
                    flag_laps=laps_to_flag, options=options, best=best,
                    if_now=if_now,
                    window=window)


# While a stop can still be made later, an extra lap up to this likely is no
# reason to plan one. The odds settle as the flag comes near; a stop called
# early cannot be taken back. On the last lap it can be made on, and only then,
# `stay_out_chance` decides. That began a lap sooner (3) until 25 Dec 2026: 90
# minutes at Monza ended in a splash, 50 s, for a lap that did not come, with
# the tank good for one lap more and the leader a second from settling it.
LATER_CHANCE = 0.35
LATER_LAPS = 2


def _without_stopping(g: Strategy, kwargs: dict, floor: float,
                      save_cost: float) -> Optional[SaveOption]:
    """The save that makes no stop at all, or None when it is out of reach.

    Planned at the lowest burn allowed, and the plan's own answer taken. Not
    making the stop puts you half a minute further round, so the flag can be
    a lap later than with it: only a plan without the stop knows its odds.
    """
    s = kwargs["settings"]
    b = s.fuel_per_lap
    if not 0.0 < floor < b:
        return None
    trial = plan_stop(**{**kwargs, "settings": replace(s, fuel_per_lap=floor)})
    t = trial.strategy
    if t is None or t.stops_left != 0:
        return None
    # A hair under: what is kept for the finish is a share of the burn, so the
    # plan built at exactly this comes out short and the stop is back.
    target = min(b, t.limit_per_lap * (1.0 - 1e-4))
    distance = max(0.0, trial.laps_to_reach - kwargs["me"].lap_fraction)
    lost = max(0.0, 1.0 - target / b) * 100.0 * save_cost * distance
    # How much further the same tank has to go: from the two burns, so that a
    # save of a few hundredths of a lap is still a save and not a plain stop.
    further = kwargs["fuel_now"] * (1.0 / target - 1.0 / b)
    return SaveOption(further, 0, target, lost - g.stop_seconds)


# A save is only called when it wins clearly: by this many seconds, with saving
# costing this much more than `save_cost` says - the top of what was measured
# (0.123 against 0.107). It was 15 s and 1.25 while nobody had measured it. Of
# 8 to 12 s and 1.0 to 1.25 this did best over the 53 simulated races: no doubt
# at all asked for a save all through 24 h at Le Mans and lost 25 s by it, and
# 1.25 made a stop in 47 minutes at Monza that saving wins 14 s without.
SAVE_WINS_BY = 8.0
SAVE_COST_DOUBT = 1.15


def _clear_win(o: SaveOption, now: float, distance: float, save_cost: float,
               by: float) -> bool:
    lost = max(0.0, 1.0 - o.target_per_lap / now) * 100.0 * save_cost * distance
    return o.net_seconds + (SAVE_COST_DOUBT - 1.0) * lost <= -by


def cover_price(laps: int, fuel_now: float, me: CarTiming, s: FuelSettings,
                floor: float, save_cost: float,
                held: bool = False) -> Optional[tuple[float, float]]:
    """(seconds of saving that carry this tank `laps` crossings on, seconds a
    stop for them would take); None when it reaches that far already, or no
    saving gets it there. `held`: that lap is being saved for, so reaching it
    is the saving at work, and has its price still."""
    distance = max(1e-6, laps - me.lap_fraction)
    target = saving_target(fuel_now, distance, s, floor)
    if target < floor or target >= s.fuel_per_lap and not held:
        return None
    # Against what the lap before it lets you burn. Whoever is under that
    # already has seconds in hand to spend later: counted from there, a lap of
    # one chance in four looked free, and +4 was asked for in a race that +3
    # won (the owner, 26 Dec 2026).
    free = max(s.fuel_per_lap, min(s.normal_per_lap, saving_target(
        fuel_now, max(1e-6, distance - 1.0), s, floor)))
    saving = max(0.0, 1.0 - target / free) * 100.0 * save_cost * distance
    return saving, s.pit_lane_loss + service_time(s.fuel_per_lap, s)[0]


def plan_fastest(allow_save: bool = True, wins_by: float = 0.0,
                 max_save_stops: Optional[int] = None,
                 later_chance: float = LATER_CHANCE, **kwargs) -> StopPlan:
    """plan_stop, then - when saving fuel is the fastest way to the flag -
    the same plan again at the burn that saving asks for.

    Without this the strategy card said "save, one stop" while the fill
    card, the timeline and the last-stop fill were all worked out flat out:
    "full tank + 1 more" beside a plan with no stop after this one. Now
    everything on screen follows the strategy that is recommended. The
    options and which is fastest stay the flat-out plan's, since that
    is what they are measured against, and so does the burn you are on now.

    If the plan at the saving burn does not come out at the option's stop
    count - it is built at exactly the limit, so rounding can tip it - the
    flat-out plan stands and the card says flat out.

    Without `allow_save` the plan is the one for how you drive now. With
    `wins_by` a save has to win by that many seconds, doubt about its cost
    included, and with `max_save_stops` it has to leave no more stops: over
    more than that a yellow, rain or a repair undoes it.
    """
    if (not kwargs.get("cover_to")
            and latest_stop_crossing(kwargs["fuel_now"], kwargs["me"].lap_fraction,
                                     kwargs["settings"]) >= LATER_LAPS
            and 0.0 < kwargs.get("stay_out_chance", 0.0) < later_chance):
        kwargs.update(stay_out_chance=later_chance, by_the_odds=True)
    plan = plan_stop(**kwargs)
    g = plan.strategy
    if (g is not None and allow_save and g.stops_left and g.options
            and g.owed is None):
        none = _without_stopping(
            g, kwargs, lowest_burn(kwargs["settings"], kwargs.get(
                "max_save_laps", MAX_SAVE_LAPS_PER_STINT)),
            kwargs.get("save_cost", 0.0))
        opts = tuple(o for o in g.options if o.stops) + ((none,) if none else ())
        plan.strategy = g = replace(g, options=opts, best=min(
            range(len(opts)), key=lambda i: (round(opts[i].net_seconds, 3), i)))
    if g is not None and not allow_save:
        plan.strategy = replace(g, options=g.options[:1], best=0, save=None)
        return plan
    if g is None or not g.options or not g.saving_is_fastest:
        return plan
    o = g.options[g.best]
    settings = kwargs["settings"]
    if ((max_save_stops is not None and o.stops > max_save_stops)
            or (wins_by > 0 and not _clear_win(
                o, settings.fuel_per_lap,
                max(0.0, plan.recommended_laps - kwargs["me"].lap_fraction),
                kwargs.get("save_cost", 0.0), wins_by))):
        plan.strategy = replace(g, options=g.options[:1], best=0)
        return plan
    def at(burn: float) -> StopPlan:
        return plan_stop(**{**kwargs, "keep_stop": 0, "settings": replace(
            settings, fuel_per_lap=burn, skipping=o.stops == 0)})

    saving = at(o.target_per_lap)
    sg = saving.strategy
    after = None
    if (sg is not None and sg.stops_left == o.stops == 1 and sg.last_stop
            and sg.next_limit is not None):
        # The stint after the stop, with the whole reserve left of its fill:
        # nobody hits a figure to the hundredth (`saving_target`).
        fill = sg.last_stop.fill_to
        after = sg.next_limit * (fill - settings.reserve) / max(
            1e-6, fill - settings.finish_reserve)
    if after is not None and after < o.target_per_lap * (1.0 - 1e-3):
        # The option's burn is the fuel there is over the laps there are. But
        # laps are whole: what is aboard at the stop is lost to a fill that
        # only goes to full, and the stint after it has to save more. Asked
        # for the even figure, that showed after the stop, and beyond the
        # limit it ended in a splash, saved for nothing. So the burn both
        # stints can do: that of the stint after this stop lap, or the one
        # that makes the stop a lap later if that is more.
        me = kwargs["me"]
        later = ((kwargs["fuel_now"] - settings.pit_lane_fuel)
                 / max(1e-6, sg.last_stop.crossing + 1 - me.lap_fraction))
        burn = min(o.target_per_lap,
                   max(after, later) * (1.0 - 1e-4))
        distance = max(0.0, plan.recommended_laps - me.lap_fraction)
        cost = kwargs.get("save_cost", SAVE_COST_PER_PERCENT)
        lost = ((o.target_per_lap - burn) / settings.fuel_per_lap * 100.0
                * cost * distance)
        o2 = SaveOption(settings.tank_capacity * (
            1.0 / burn - 1.0 / settings.fuel_per_lap), 1, burn,
            o.net_seconds + lost)
        saving = at(burn) if burn > 0 else saving
        sg = saving.strategy
        if (sg is None or sg.stops_left != 1 or sg.next_limit is None
                or sg.next_limit < burn * (1.0 - 1e-3) or o2.net_seconds >= 0
                or (wins_by > 0 and not _clear_win(
                    o2, settings.fuel_per_lap, distance, cost, wins_by))):
            plan.strategy = replace(g, options=g.options[:1], best=0)
            return plan
        opts = tuple(o2 if x is o else x for x in g.options)
        g, o = replace(g, options=opts), o2
        plan.strategy = g
    if (sg is None or sg.stops_left != o.stops
            # The flag can be a lap further without the stop, and the burn
            # for it lower than the option's: never below the limit either.
            or min(sg.limit_per_lap, o.target_per_lap) < lowest_burn(
                settings, kwargs.get("max_save_laps", MAX_SAVE_LAPS_PER_STINT))
            - 1e-6):
        plan.strategy = replace(g, options=g.options[:1], best=0)
        return plan
    # What the tank does is what it does at the burn you are on, not at the
    # one you are asked for: LAPS OF FUEL must not flatter a save not yet made.
    saving.laps_can_stay_out = plan.laps_can_stay_out
    saving.laps_of_fuel = plan.laps_of_fuel
    saving.strategy = replace(sg, options=g.options, best=g.best,
                              now_per_lap=g.now_per_lap, save=g.save,
                              following_save=True, flat_stops=g.stops_left,
                              flat_fill=(plan.fill_to, plan.fill_to_exact,
                                         plan.fill_laps))
    if saving.strategy.only_if_saving:
        saving.if_stopping = replace(plan, strategy=replace(
            g, options=g.options[:1], best=0, save=None))
    return saving
