"""Formatting helpers shared by the console and the window."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional

from .app import Readout


def fill_percent(ve: float) -> str:
    """A level to FILL TO, as the whole number the pit menu takes.

    Always rounded UP: the level is what keeps you out of trouble, and the
    menu cannot take 81.8, so 82 it is. Rounding to nearest would hand back
    81 on 81.4 - a fill that is short by design. Readings of what is in the
    tank right now are a different thing and keep their decimals.
    """
    return f"{math.ceil(round(ve, 6)):.0f}"


def fill_litres(ve: Optional[float], ratio: Optional[float]) -> str:
    """The litres a fill-to level corresponds to, rounded up like the level."""
    if ve is None or not ratio:
        return ""
    return f"{math.ceil(round(ve * ratio, 6)):.0f} L"


def fill_unit(est) -> str:
    """What the headline number is in - and what the pit menu will ask for.

    "% TANK" is the awkward one: a car with no virtual energy whose tank size
    nobody has reported. It is deliberately not litres, because a percentage
    typed into a menu asking for litres is a race thrown away.

    L is litres and nothing else: laps are written out (the owner, 23 Dec 2026).
    """
    unit = getattr(est, "limit_unit", "%VE")
    return {"%VE": "% VE", "L": "L"}.get(unit, "% TANK")


def fill_second_line(level: Optional[float], est) -> str:
    """The supporting line under the headline, in the other unit.

    A car on virtual energy gets the litres that level works out to, as a
    check against the garage. A car on fuel has no second unit to give - the
    litres ARE the headline - so it gets how full that leaves the tank,
    which is the same sanity check from the other side.
    """
    if getattr(est, "uses_energy", True):
        return fill_litres(level, getattr(est, "fuel_ratio", None))
    if getattr(est, "limit_unit", "") != "L":
        # Already a percentage of the tank; there is no second unit to give.
        return "set tank_capacity for litres"
    capacity = getattr(est, "limit_capacity", 0.0)
    if level is None or capacity <= 0:
        return ""
    return f"{min(level / capacity * 100.0, 100.0):.0f}% of the tank"


def laps_text(plan, crossings: int) -> str:
    """A lap count as the distance it is from here, to a tenth.

    Every count on the screen goes through this (the owner, 15 Dec 2026: "show
    all lap counts in 1 decimal"), so they all fall together round the lap
    and can never differ by the part-lap in progress. Lap NUMBERS - "stop on
    lap 43" - name a lap and stay whole.
    """
    left = getattr(plan, "laps_of_driving_left", 0.0)
    return f"{max(left + crossings - plan.laps_to_flag, 0.0):.1f}"


def laps_likely_text(plan) -> str:
    """The expected count - one fewer than covered, when they differ."""
    return laps_text(plan, plan.laps_to_flag)


def to_run_text(plan) -> str:
    """Laps left on the RECOMMENDED count: the one the load is for.

    Not the bare expected one: the headline shows this, and a screen that
    says 12 beside a tile reading 11 tells the driver two different things -
    the tile being the one that was short, race after race, because the
    extra lap kept happening. Reaches 0.0 as you take the flag.
    """
    return laps_text(plan, max(getattr(plan, "recommended_laps", 0),
                               plan.laps_to_flag))


def limit_name(est) -> str:
    """What runs out first in this car: "VE" or "FUEL".

    The laps in the tank are already counted on it (`app` plans on the lesser
    of the two); this names it, by the rule the burn gauge uses.
    """
    from .energy import stint_limit
    if getattr(est, "limit_unit", "%VE") != "%VE":
        return "FUEL"                   # LMP2, LMP3: no virtual energy
    by = stint_limit(est)
    return "FUEL" if by is not None and by.by_fuel else "VE"


def laps_word(count: str) -> str:
    """The word after a lap count: "lap" for exactly one, else "laps"."""
    return "lap" if count in ("1", "1.0") else "laps"


def with_laps(count: str) -> str:
    """"26.4 laps", "1.0 lap"."""
    return f"{count} {laps_word(count)}"


def fuel_laps_text(plan) -> str:
    """Laps in the tank from here, counted as LAPS TO FLAG is.

    It used to leave out the lap in progress, and 16.7 LAPS OF FUEL stood
    beside 16.8 LAPS TO FLAG with no stop needed (the owner, 15 Dec 2026).
    """
    return f"{max(getattr(plan, 'laps_of_fuel', 0.0), 0.0):.1f}"


def stay_out_text(plan) -> str:
    """Laps of driving the energy still allows beyond the one in progress.

    To a tenth and falling all the way round the lap, rather than a whole
    number of crossings that sits still and then steps.
    """
    return f"{max(getattr(plan, 'laps_can_stay_out', 0.0), 0.0):.1f}"


def burn_unit(est) -> str:
    """Per-lap use in the unit the stint is planned in."""
    unit = getattr(est, "limit_unit", "%VE")
    return {"%VE": "%/lap", "L": "L/lap"}.get(unit, "%/lap")


def options_line(o) -> str:
    """"as now 2 stops", "saving 1 stop (2.95/lap, -30s)"."""
    stops = f"{o.stops} stop" + ("" if o.stops == 1 else "s")
    return f"{option_name(o).lower()} {stops}" + (
        "" if o.save_laps == 0
        else f" ({o.target_per_lap:.2f}/lap, {o.net_seconds:+.0f}s)")


def option_name(o) -> str:
    """Never how many laps to save (the owner, 16 Dec 2026): counted from today's
    burn it was not the number on the game's fuel page."""
    return "SAVING" if o.save_laps else "AS NOW"


def fastest_title(g) -> str:
    """For the console: which way of driving is fastest, and by how much."""
    if not getattr(g, "options", ()):
        return save_title(g)
    o = g.options[g.best]
    # Against the flat-out count, options[0]: when the plan already follows
    # the save, stops_left is the saving plan's own.
    if o.save_laps == 0 or o.stops >= g.options[0].stops:
        return "NOT SAVING IS FASTEST"
    return f"FASTEST: {option_name(o)} {o.net_seconds:+.0f}s"


@dataclass
class Goal:
    """The one thing to drive to: how far, and which lap that is.

    Laps to go and the lap number were both on screen, in two places, and
    neither was the headline (the owner, 16 Dec 2026).
    """

    title: str
    number: str = ""        # "13.4", with `unit` and `lap` beside it
    unit: str = ""
    lap: str = ""
    text: str = ""          # in place of those: PIT THIS LAP
    note: str = ""
    tone: str = "plain"     # "plain", "save", "good", "wait" or "bad"
    step: str = ""          # "+3", the Save Target to set, in a box of its own
    step_laps: str = ""     # "30.1 laps", what the fuel page then shows


def burn_target(plan, est) -> Optional[str]:
    """The burn that gets you there, as the gauge shows it; None when there
    is so much to spare that nobody drives to it."""
    g = plan.strategy
    target = g.target_per_lap[0]
    if not target or burn_to_spare(plan, est):
        return None
    from .energy import stint_limit
    by = stint_limit(est)
    return f"{target * by.burn_ratio if by and by.by_fuel else target:.2f}"


def burn_letter(est) -> str:
    """What `burn_target` is in: "L" or "%"."""
    from .energy import stint_limit
    by = stint_limit(est)
    return "L" if est.limit_unit == "L" or by is not None and by.by_fuel else "%"


def stint_words(plan, est) -> tuple:
    """PUSH, HOLD or SAVE for this stint and the next, for the timeline; None
    where there is nothing to say: no such stint, or no race."""
    g = plan.strategy
    if g is None or plan.race_end.on_the_clock:
        return None, None
    from .strategy import stint_calls
    now, then = g.calls or stint_calls(g)
    return "save" if burn_too_high(plan, est) else now, then


def stint_laps(plan, est) -> tuple:
    """The laps beside those words (the owner, 30 Dec 2026): what is left of
    this stint, to a tenth and as the goal has it, and all of the next, whole."""
    g = plan.strategy
    if g is None:
        return "", ""
    ends = list(g.stop_laps) + [g.flag_laps]
    if not g.stop_laps:
        now = laps_likely_text(plan)
    else:
        now = f"{max(0.0, ends[0] - est.my_fraction):.1f}"
    if getattr(est, "in_pits", False):
        now = ""                        # this one is over
    then = ends[1] - ends[0] if len(ends) > 1 else 0
    return now, str(then) if then > 0 else ""


def save_gain(g) -> str:
    """What the save being followed wins: "saves a stop, 30 s"."""
    if not g.following_save or not g.options:
        return ""
    o = g.options[g.best]
    fewer = g.options[0].stops - o.stops
    if fewer < 1:
        return ""
    # To five seconds: it is an estimate, and it moves every lap.
    won = 5 * round(-o.net_seconds / 5)
    return (f"saves {'a stop' if fewer == 1 else f'{fewer} stops'}"
            + (f", {won} s" if won > 0 else ""))


# What fits on the line under the goal, in characters, beside the Save Target.
NOTE_MOST = 25


def goal_view(plan, est, box: Optional[str] = None, seconds: float = 0.0,
              level: str = "") -> Goal:
    """What the big panel says. `box` is None on track, else `box_state`.

    The Save Target to set has a box of its own, always in the same place
    (the owner, 26 Dec 2026)."""
    goal = _goal(plan, est, box, seconds, level)
    step = getattr(plan.strategy, "save_step", None)
    if box is None and step is not None and goal.number:
        laps = getattr(plan.strategy, "save_step_laps", 0)
        # The laps go with it, to check against the page: its own count hopped
        # a lap on 0.3 L, and with it which step was right (26 Dec 2026). To a
        # tenth and from here, as the page has them.
        left = f"{max(0.0, laps - est.my_fraction):.1f}"
        parts = goal.note.split("  -  ")
        while len(parts) > 1 and len("  -  ".join(parts)) > NOTE_MOST:
            # Whatever goes, never our own burn: the game's step keeps nothing.
            parts.pop(next(i for i in range(len(parts) - 1, -1, -1) if i == 0
                           or not parts[i].startswith(("stay under", "burn ", "aim for"))))
        goal = replace(goal, note="  -  ".join(parts),
                       # NONE, as the game has it (the owner, 30 Dec 2026).
                       step=f"+{step}" if step else "NONE",
                       step_laps=f"{left} {laps_word(left)}" if step and laps else "")
    return goal


def _goal(plan, est, box: Optional[str], seconds: float, level: str) -> Goal:
    g = plan.strategy
    if box is not None:
        note = f"in tank {level}" if level else ""
        wait = math.ceil(seconds - 1e-6)
        if box == "before":
            return Goal("in the pits - stop takes", str(wait), "s", note=note)
        if box == "left" and wait > 0:
            return Goal("in the box - time left", str(wait), "s", note=note)
        if box == "wait":
            return Goal("pit exit opens in", str(wait), "s", note=note, tone="wait")
        if box == "go":
            return Goal("in the pits", note=note, text="leave now", tone="good")
        return Goal("in the pits", note=note, text={
            "left": "any moment", "done": "stop done"}.get(box, "fill up"))
    if g is None:
        return Goal("")
    target = burn_target(plan, est)
    most = f"burn {target} or less" if target else ""
    step = target and getattr(g, "save_step", None)
    if step:
        # The game's step leaves nothing at the line: never without our burn.
        most = f"stay under {target} {burn_letter(est)}"
    # Free to push, a limit reads as being asked to save. Only near it.
    last = getattr(est, "limit_last_lap", None) or 0.0
    drive = stint_words(plan, est)[0]
    if drive == "push" and last < 0.98 * g.target_per_lap[0]:
        most = ""
    if g.aim_per_lap is not None and not step:
        # What is left at the line was carried, and put in, for nothing. Further off than anyone can burn, just push.
        most = (f"aim for {target} a lap" if target else "fuel to spare")
    gain = "" if step else save_gain(g)     # no room for both
    if g.stops_left == 0:
        at = dict(number=laps_likely_text(plan),
                  unit=laps_word(laps_likely_text(plan)),
                  # LAP 31 alone read as the lap to pit on (26 Dec 2026).
                  lap=f"finish lap {flag_laps_text(plan, est)}")
        if (plan.extra_lap_probability > 0.05 and plan.laps_to_flag > 1
                # Not when the burn asked for does that lap too.
                and plan.laps_to_reach <= plan.laps_to_flag
                and plan.laps_of_fuel < plan.laps_to_flag + 1 - est.my_fraction):
            # No stop for a lap that may never come, but where it would be: the
            # end of the likely last lap, if the tank holds it. The plan waits
            # until then too (`LATER_LAPS`), and the note must not say sooner.
            last = min(plan.latest_possible_stop, plan.laps_to_flag)
            most = "  -  ".join(filter(None, (
                most, f"extra lap: pit lap {lap_number(est, last)}")))
        if burn_too_high(plan, est):
            return Goal("save fuel to the flag", note=most, tone="bad", **at)
        if g.only_if_saving or drive == "save":
            return Goal("no stop if you save", tone="save", note=most
                        if "extra lap" in most else
                        "  -  ".join(filter(None, (most, gain))), **at)
        return Goal("no stop - to the flag", note=most or "fuel to spare",
                    tone="good", **at)
    if not g.stop_laps:
        return Goal("")
    if plan.laps_can_stay_out < 1.0:
        return Goal("", text="pit this lap", tone="bad",
                    note="no lap left in the tank after this one")
    crossing = g.stop_laps[0]
    owed = getattr(g, "owed", None)
    if crossing <= 1:
        return Goal("", text="pit this lap", tone="bad",
                    note="last lap of the pit window"
                    if owed is not None and owed[1] <= 1 else "")
    notes = []
    if getattr(est, "burn_from_earlier", False):
        # Nothing to drive to yet: the target would be last time's burn.
        notes, most = ["burn from earlier races"], ""
    elif getattr(est, "burn_from_game", False):
        notes, most = ["game's estimate"], ""
    if g.stops_left > 1:
        more = g.stops_left - 1
        notes.append(f"then {more} more stop{'' if more == 1 else 's'}")
    elif g.window is not None:
        opens = g.window[0]
        if opens <= 1:
            # The game's own closes, fuel or no fuel.
            notes.append("window open" if owed is None else
                         f"window open to lap {lap_number(est, owed[1])}")
        elif opens < crossing:          # else it is the lap already up there
            notes.append(f"window opens lap {lap_number(est, opens)}")
    if gain and most:
        notes, most = [], f"{most}  -  {gain}"      # the pins show the stops
    away = f"{max(0.0, crossing - est.my_fraction):.1f}"
    return Goal("save fuel - pit in" if g.following_save
                and g.target_per_lap[1] == "save" else
                "obligatory stop in" if owed is not None else "pit in",
                away, laps_word(away),
                f"pit lap {lap_number(est, crossing)}",
                note="  -  ".join(notes + ([most] if most else [])),
                tone="save" if g.following_save else "plain")


@dataclass
class Fill:
    """The fill that goes with the goal: at that stop, not at one made now."""

    title: str
    tag: str
    value: Optional[float]
    tone: str = "safe"      # "safe", "risky", "bad" or "plain"
    risky_tag: str = ""
    risky: Optional[float] = None
    note: str = ""
    # How far each fill gets you, beside its name: the laps from here, those
    # up to the stop included (the owner, 23 Dec 2026), so that it compares
    # with the laps to the flag.
    laps: str = ""
    risky_laps: str = ""
    risky_tone: str = "risky"       # "safe": the tank has it already
    unit: str = ""          # not fuel but this: "tyres"


def _fill_laps(plan, crossing: int, after: int) -> str:
    """The laps from here on a fill that gives `after` of them after a stop at
    `crossing`."""
    return with_laps(laps_text(plan, crossing + after)) if after > 0 else ""


def fill_beside(level: Optional[float], est) -> str:
    """The litres a VE fill comes to, small beside the number (the owner,
    23 Dec 2026); nothing when the number is litres or no VE."""
    if level is None or not getattr(est, "uses_energy", True):
        return ""
    return fill_litres(level, getattr(est, "fuel_ratio", None)) or ""


def stop_now_is_safe(plan, est) -> bool:
    """Whether the fill for a stop made now covers the extra lap, so that it
    may be called SAFE (the owner, 23 Dec 2026). Not a full tank with another stop
    after it, not a tank too small for it, not while the count is a guess."""
    if not plan.distribution_available:
        return False
    g = getattr(plan, "strategy", None)
    if g is not None and g.flat_fill:
        # Following a save, this is the fill of the plan without it.
        return (g.flat_stops == 1
                and g.flat_fill[0] < getattr(est, "limit_capacity", 100.0) - 0.01)
    return plan.is_last_stop and not plan.recommended_limited


def to_add(plan, est, level: Optional[float], crossing: int) -> Optional[float]:
    """A level to fill to as the pit menu takes it: RaceRoom asks for the
    litres to ADD, every other for the level. `crossing` is the stop's."""
    if level is None or not getattr(est, "menu_adds", False):
        return level
    if getattr(plan, "tank_does", False):
        return 0.0
    burn = getattr(est, "limit_per_lap", None) or 0.0
    aboard = plan.fuel_at_stop - max(0, crossing - plan.laps_before_stop) * burn
    return max(0.0, level - max(0.0, aboard))


def _fill_note(level: Optional[float], est) -> str:
    """What a car on fuel has to say about its fill. On VE the litres stand
    beside the number and there is nothing left to say."""
    if getattr(est, "uses_energy", True):
        return ""
    # Short: the laps stand on the same line.
    return (fill_second_line(level, est) or "").replace("of the tank", "of tank")


def fill_view(plan, est, tip, in_pits: bool = False,
              split_threshold: float = 0.05, tyres: int = 0) -> Fill:
    """The fill card. Where the pit menu wants the litres to add, those, but
    not in the pits: there the tank is what fills up."""
    fill, crossing = _fill_to_view(plan, est, tip, in_pits, split_threshold)
    if crossing is not None and getattr(plan, "tank_does", False):
        # What there is to set, not a big 0 L (the owner, 23 Dec 2026).
        return Fill("change" if in_pits else
                    fill.title.replace("fill to", "change"),
                    "", float(tyres or 2), note="no fuel to add", unit="tyres")
    if crossing is None or in_pits or not getattr(est, "menu_adds", False):
        return fill
    return replace(
        fill, title=fill.title.replace("fill to", "add"),
        # How full it leaves the tank is no check on litres to add.
        note="" if fill.note.endswith("of tank") else fill.note,
        value=to_add(plan, est, fill.value, crossing),
        risky=to_add(plan, est, fill.risky, crossing))


def _fill_to_view(plan, est, tip, in_pits, split_threshold):
    """(the card, the crossing its stop is made on or None), as levels."""
    g = plan.strategy
    if tip.to_finish and not in_pits:
        if g is not None and g.only_if_saving and g.flat_fill:
            return Fill("if you stop anyway", "safe", g.flat_fill[0],
                        note=_fill_note(g.flat_fill[0], est),
                        laps=_fill_laps(plan, plan.laps_before_stop,
                                        sum(g.flat_fill[2:]))), plan.laps_before_stop
        # "27.4 LAPS", and "IF 28.4 LAPS" beside it: LIKELY and IF EXTRA LAP
        # with the laps to them do not fit the dash.
        return Fill("need to finish", "",
                    tip.take, "safe", "if" if tip.split else "",
                    tip.risky if tip.split else None,
                    _fill_note(tip.take, est),
                    # The laps those litres are for (the owner, 26 Dec 2026).
                    _fill_laps(plan, 0, plan.laps_to_flag),
                    _fill_laps(plan, 0, plan.recommended_laps)
                    if tip.split else "",
                    risky_tone="safe" if tip.split and tip.risky is not None
                    and plan.fuel_now >= tip.risky else "risky"), None
    last = g.last_stop if g is not None else None
    if in_pits or last is None or last.is_next:
        value = tip.take if tip.take is not None else plan.fill_to
        if tip.level == "risk":
            tag, tone = "max", "bad"
        elif plan.recommended_limited and plan.is_last_stop:
            tag, tone = "risky", "risky"
        else:
            tag, tone = ("safe" if plan.is_last_stop else ""), "safe"
        split = tip.split and not in_pits
        return Fill("fill to", tag, value, tone, "risky" if split else "",
                    tip.risky if split else None,
                    _fill_note(value, est),
                    _fill_laps(plan, plan.laps_before_stop, plan.fill_laps),
                    _fill_laps(plan, plan.laps_before_stop,
                               plan.fill_laps_exact) if split else ""
                    ), plan.laps_before_stop
    if g.stops_left > 1:
        # The next stop is a full tank; the one that decides is the last.
        # What to add there depends on what is left by then: no figure.
        return Fill("then fill to", "", plan.fill_to, "safe",
                    note="last stop: " + (
                        "" if getattr(est, "menu_adds", False) else
                        f"{fill_percent(last.fill_to)}"
                        f"{' L' if est.limit_unit == 'L' else '%'} on ")
                    + f"lap {lap_number(est, last.crossing)}"
                    ), (g.stop_laps or (plan.laps_before_stop,))[0]
    note = _fill_note(last.fill_to, est)
    laps = _fill_laps(plan, last.crossing, last.laps)
    if not plan.distribution_available:
        return Fill("then fill to", "estimate", last.fill_to, "plain", note=note,
                    laps=laps), last.crossing
    if plan.recommended_limited and not plan.waiting_covers:
        return Fill("then fill to", "max", last.fill_to, "bad", note=note,
                    laps=laps), last.crossing
    split = (0.0 < plan.extra_lap_probability <= split_threshold + 1e-9
             and fill_percent(last.fill_to) != fill_percent(last.fill_to_exact))
    return Fill("then fill to", "safe", last.fill_to, "safe",
                "risky" if split else "",
                last.fill_to_exact if split else None, note, laps,
                _fill_laps(plan, last.crossing, last.laps_exact)
                if split else ""), last.crossing


def save_title(g) -> str:
    """"SAVE FUEL TO SKIP 1 STOP": what saving buys, said as what it buys.

    `Save.stops` is the stops LEFT if you save. Shown bare ("SAVE FUEL: 1
    STOP") it read as an instruction with a number nobody could place, so
    the title names the stops taken away instead.
    """
    skip = max(1, g.stops_left - g.save.stops)
    return f"SAVE FUEL TO SKIP {skip} STOP{'' if skip == 1 else 'S'}"


def ratio_view(est) -> Optional[tuple[str, str]]:
    """The measured fuel ratio for the screen: (value, basis), or None.

    "API" - litres over VE aboard, as the game reports them; "BURN" -
    litres over VE burnt, lap by lap. Measured only: the pit menu's figure
    is never shown. Nobody sets the ratio - it follows the driving - so a
    menu figure beside the measured one only invited the question which to
    believe. Until a measured ratio exists the screen shows none.
    """
    if not getattr(est, "uses_energy", True):
        return None
    ratio = getattr(est, "burn_ratio", None)
    basis = {"api": "API", "burn": "BURN"}.get(
        getattr(est, "burn_ratio_source", ""))
    if ratio is None or basis is None:
        return None
    return f"{ratio:.2f}", basis


def start_lines(start) -> tuple:
    """The start screen under its number: (words, tone) a line."""
    laps = f"{start.laps} laps likely"
    if start.full:
        laps = "a full tank - the race takes more"
    elif start.covered > start.laps:
        laps += f", {start.covered} covered"
    lines = [(laps, "plain")]
    if start.aboard is not None:
        have = (f"{start.aboard:.1f} L" if start.unit == "L"
                else f"{start.aboard:.0f}% VE") + " in the tank"
        lines.append((f"{have} - enough", "safe") if start.tank_is_enough else
                     (f"{have} - too little", "risky"))
    if start.window is not None:
        first, last = start.window
        rest = "obligatory stop" if start.full else "then change tyres only"
        lines.append((f"{rest} - window {first} to {last} min"
                      + (f", minimum {start.min_stop:.0f} s" if start.min_stop else ""),
                      "dim"))
    source = ("the game's estimate" if start.burn_from != "earlier" else
              "from practice" if start.from_practice else "your earlier races")
    lines.append((f"{start.minutes} min race - burn {start.burn:.2f}, {source}"
                  + (", lap time from practice" if start.from_practice
                     and start.burn_from != "earlier" else ""), "dim"))
    return tuple(lines)


@dataclass(frozen=True)
class Finish:
    """The finish screen: your place, what it is a place in, and a trophy
    (1, 2 or 3; 0 is none)."""

    place: str = ""
    line: str = ""
    trophy: int = 0
    # (figure, caption, whether it came close) four times, and the one thing
    # most worth knowing: `result_tiles`. Empty until the log has been read.
    tiles: tuple = ()
    note: str = ""


def result_tiles(f: dict) -> tuple:
    """What matters most of `report.facts`, one figure a tile."""
    unit = f["unit"]
    what, u = ("fuel", " L") if unit == "L" else ("fuel", "%") if unit != "%VE" else ("VE", "%")
    left = f["left"]
    out = [("--" if left is None else f"{max(0.0, left):.1f}{u}",
            f"{what} left at flag", left is not None and left < 0.3)]
    stops, lost = f["stops"], [s["lost"] for s in f["stops"]]
    # A dash started in mid-race has not seen the stops before it.
    since = f"  >  since lap {f['from_lap'] + 1}" if f["from_lap"] else ""
    count = f"{len(stops)} stop{'' if len(stops) == 1 else 's'}"
    if not stops:
        out.append(("no", "stop" + since, False))
    elif None in lost:
        out.append((str(len(stops)), ("stop" if len(stops) == 1 else "stops") + since, False))
    else:
        plan = [s["expected"] for s in stops]
        out.append((f"{sum(lost):.0f}s", f"{count}" + (since or (
            f"  >  {sum(plan):.0f}s planned" if all(plan) else "")), False))
    burn, normal = f["burn"], f["normal"]
    told = ""
    if burn and normal:
        saved = round(100 * (1 - burn / normal))
        told = ("  >  as usual" if saved == 0 else
                f"  >  {abs(saved)}% {'saved' if saved > 0 else 'over normal'}")
    out.append(("--" if burn is None else f"{burn:.2f}{u}", "a lap" + told, False))
    c = f["count"] or {}
    if c.get("right_from"):
        out.append((f"lap {c['right_from']}", "lap count right since", False))
    else:
        out.append(("--", "lap count", False))
    return tuple(out)


def finish_view(est, race: bool = True, result: Optional[dict] = None) -> Finish:
    """`_place`, and how the race went once that is known."""
    view = _place(est, race)
    if not race or not result:
        return view
    return replace(view, tiles=result_tiles(result), note=result["note"])


def _place(est, race: bool) -> Finish:
    """Where you came home. In your class when there are more than one: that
    is the race you were in, and its podium has the trophies. Practice and
    qualifying have a place too, but nobody gets a cup for it."""
    overall = getattr(est, "my_place", 0) or 0
    mine = getattr(est, "my_class_place", 0) or 0
    if getattr(est, "classes", 1) > 1 and mine > 0:
        place = mine
        words = [f"in {est.my_class}" if est.my_class else "in class"]
        if overall > 0:
            words.append(f"P{overall} overall")
        line = "  -  ".join(words)
    elif overall > 0:
        place, field = overall, getattr(est, "field_size", 0)
        # Cars leave when they are done: never "P5 of 3".
        line = f"of {field}" if field >= max(place, 2) else ""
    else:
        return Finish()
    return Finish(f"P{place}", line, place if race and place <= 3 else 0)


def lap_number(est, crossing: int) -> int:
    """The lap you finish on at the k-th crossing from now."""
    return int(getattr(est, "my_laps_completed", 0) or 0) + max(int(crossing), 1)


def flag_laps_text(plan, est) -> str:
    """The lap the flag falls on: "28", or "27 OR 28" when it is a coin flip
    (the owner, 17 Dec 2026). One number in white over a 45% chance of the other
    was taken for certain."""
    other = getattr(plan, "or_laps", 0)
    laps = sorted({lap_number(est, k) for k in (plan.laps_to_flag, other) if k})
    return " OR ".join(map(str, laps))


def ratio_advice(plan, est) -> Optional[float]:
    """The fuel ratio to set in the pit menu for the next stop, if it needs
    raising - else None.

    The menu's ratio is the litres put in per 1% of virtual energy, so the
    next stint has fuel for all its energy only if that is at least what
    the car burns per 1% (`StintLimit.burn_ratio`). Advised when the menu's
    figure can be read and the car burns at least `RATIO_TOLERANCE` (0.5%)
    more than it - less over than that is not worth a call (the owner,
    14 Dec 2026) - or - when it cannot be read -
    when fuel is already the limit this stint, which is the same mistake
    seen from the other side. Never without a stop still to come.
    """
    from .energy import RATIO_TOLERANCE, stint_limit
    g = getattr(plan, "strategy", None)
    limit = stint_limit(est)
    if g is None or limit is None or g.stops_left < 1:
        return None
    menu = getattr(est, "menu_ratio", None)
    needed = limit.ratio_needed
    if menu is not None:
        over = limit.burn_ratio >= menu * (1 + RATIO_TOLERANCE) - 1e-9
        return needed if over else None
    return needed if limit.by_fuel else None


def repair_pays(plan, repair: float, lane: float) -> Optional[float]:
    """Seconds a lap the damage has to cost for the repair to win its time back;
    infinite when there is no lap left to win it on.

    A sum, not advice: how much the car has lost is for the driver to feel. A few
    laps cannot tell it (scatter 1 s a lap, more than most damage costs). With a
    stop planned the repair adds its own seconds; without one, the lane too.
    Counted from the first lap that stop can be made on, or an extra stop now if
    that asks less: from the planned one, the last possible, it read 30 s a lap.
    """
    g = getattr(plan, "strategy", None)
    if g is None or not repair:
        return None
    ways = [(repair + lane, 1)]
    if g.stops_left:
        first = g.window[0] if g.window else g.stop_laps[0] if g.stop_laps else 1
        ways.append((repair, max(1, first)))
    return min((cost / (plan.laps_to_flag - stop) for cost, stop in ways
                if plan.laps_to_flag > stop), default=math.inf)


def repair_tile(snap, pays: Optional[float] = None,
                verdict: str = "") -> tuple[str, str, bool]:
    """The damage tile: (value, caption, whether the car is damaged).

    "+113s" is in the plan; NO "REPAIR > CAR DAMAGED" is not. Under it from what
    loss a lap the repair pays (`repair_pays`), or without that which repair it is:
    plain REPAIR when the pit menu has not said. `verdict` is what your own laps
    say of it (`damage.DamageWatch`): sure enough of NOT WORTH IT, not of the other.
    """
    choice = getattr(snap, "repair_choice", None)
    if choice == "none":
        return "NO", ("REPAIR  >  LIKELY PAYS OFF" if verdict == "yes"
                      else "REPAIR  >  CAR DAMAGED"), True
    booked = getattr(snap, "repair_booked", None)
    if booked is not None:
        what = {"all": "REPAIR ALL", "body": "REPAIR BODY"}.get(choice, "REPAIR")
        if booked > 0:
            if pays is not None:
                what = ("REPAIR NO LONGER PAYS" if pays == math.inf else
                        "REPAIR NOT WORTH IT" if verdict == "no" else
                        "REPAIR LIKELY PAYS OFF" if verdict == "yes" else
                        f"REPAIR IF {max(0.1, pays):.1f}s A LAP SLOWER")
            return f"+{booked:.0f}s", what, True
        return "?", f"{what}  >  TIME UNKNOWN", True
    if choice is None and getattr(snap, "repair_seconds", None) is None:
        return "--", "DAMAGE  >  NOT READ", False
    return "NO", "DAMAGE", False


def tyre_tile(r) -> tuple[str, str, str]:
    """The tyre tile without a stop that is obliged: (value, caption, tone).

    What the pit menu does, and whether that pays (`tyres.judge`): nothing said
    when it is close, not known, or only some tyres are on. tone "do" is for you
    to change the menu, "on" adds time to the stop, "" neither.
    """
    if getattr(r, "tyres_from", "unread") != "menu":
        return "--", "TYRES  >  NOT READ", ""
    advice = "" if r.pit_stop else getattr(r, "tyre_advice", "")
    if not r.tyres:
        if advice == "new":
            return "SET 4", "NEW TYRES LIKELY PAY OFF", "do"
        return "NO", "NEW TYRES NEEDED" if advice == "keep" else "TYRE CHANGE", ""
    count = getattr(r, "tyre_count", 4)
    n = count if 0 < count < 4 else 4
    what = f"{n} TYRE" if n == 1 else f"{n} TYRES"
    # The seconds only ("+13s"); measured or config is in the console.
    value = f"+{r.tyre_text.split(' ')[0]}" if r.tyre_text else str(n)
    if n == 4 and advice == "keep":
        return value, "4 TYRES NOT WORTH IT", "do"
    if n == 4 and advice == "new":
        return value, "4 TYRES LIKELY PAY OFF", "on"
    return value, what if r.tyre_text else what.split(" ")[1], "on"


def limit_warnings(plan, est) -> list[str]:
    """The warnings about fuel against energy."""
    from .energy import stint_limit
    out = []
    limit = stint_limit(est)
    if limit is not None and limit.by_fuel:
        out.append(f"fuel runs out before energy this stint: "
                   f"{with_laps(f'{limit.laps_fuel:.1f}')} of fuel, "
                   f"{limit.laps_energy:.1f} of energy")
    ratio = ratio_advice(plan, est)
    if ratio is not None:
        menu = getattr(est, "menu_ratio", None)
        was = f" (it is {menu:.2f})" if menu is not None else ""
        out.append(f"raise the fuel ratio to {ratio:.2f} at the next stop{was}: "
                   f"you burn {limit.burn_ratio:.2f} L per %VE")
    return out


def burn_too_high(plan, est) -> Optional[str]:
    """The warning when the last laps burnt more than the finish allows.

    Only on the last stint (no stop left in the plan): with a stop to come,
    burning more costs fuel at the stop, not the race. Judged on the average
    of the last clean laps of this stint (`ConsumptionTracker.recent_burn`)
    against the most a lap may burn and still reach the flag. Before
    the first of them it is the burn the plan is made on, and only when the
    tank is short at that: the goal stood there in green, a lap short, until
    a clean lap was in (found 23 Dec 2026). None when there is nothing to
    warn about.
    """
    g = getattr(plan, "strategy", None)
    recent = getattr(est, "limit_recent", None)
    if (g is None or g.stops_left != 0 or getattr(est, "in_pits", False)
            or getattr(plan, "saves_it_home", False)):
        return None
    if not recent:
        # A save being followed says so itself, in blue.
        if g.only_if_saving or getattr(plan, "left_at_flag", 0.0) >= 0:
            return None
        recent = (g.now_per_lap, 0)
    average, laps = recent
    # Against what makes the flag, not the reserve the target keeps: with 0.6 L
    # left at the end it was red for 68% of a race (the owner, 26 Dec 2026).
    most = plan.burn_that_does
    unit = getattr(est, "limit_unit", "%VE")
    per = "L" if unit == "L" else "%VE" if unit == "%VE" else "%"
    from .energy import stint_limit
    by = stint_limit(est)
    fuel_recent = getattr(est, "fuel_recent", None)
    if laps and by is not None and by.by_fuel and fuel_recent:
        # Fuel is the limit: judge the litres, which are what run out.
        (average, laps), per = fuel_recent, "L"
        most *= by.burn_ratio
    if most <= 0 or average <= most * 1.005:
        return None
    over = ("burning" if not laps else
            "last lap" if laps == 1 else f"last {laps} laps")
    return (f"burn too high to reach the flag: {over} {average:.2f} {per}, "
            f"max {most:.2f} {per} a lap")


@dataclass
class StrategyView:
    """The strategy panel as words and numbers - three questions, answered.

    How many stops are left. Can saving fuel take one away, and what burn
    does that take. What to fill to at the last one.
    """

    stops: str                 # "2"
    stops_note: str            # "next by the end of lap 31"
    save_state: str            # "save", "hold", "none", "impossible", "done"
    save_title: str
    save_line: str
    save_note: str
    last_state: str            # "next", "projected", "done"
    last_value: str            # "79", or "--"
    last_note: str


def strategy_view(plan, est) -> Optional[StrategyView]:
    g = getattr(plan, "strategy", None)
    if g is None:
        return None
    per = burn_unit(est)
    now = f"{g.now_per_lap:.2f}"

    if g.stops_left == 0:
        stops_note = f"the tank reaches the flag, {with_laps(f'{g.spare_laps:.1f}')} spare"
    else:
        lap = lap_number(est, plan.latest_possible_stop)
        stops_note = f"next by the end of lap {lap} at the latest"

    sv = g.save
    if getattr(g, "saving_is_fastest", False) and getattr(g, "options", ()):
        # First, as on screen: a followed save is not a "hold".
        o = g.options[g.best]
        state, title = "save", fastest_title(g)
        line = (f"burn {o.target_per_lap:.2f} {per} or less  "
                f"(now {now}, -{max(0.0, 1 - o.target_per_lap / g.now_per_lap) * 100:.0f}%)")
        note = (f"{o.stops} stop(s) instead of {g.options[0].stops}  -  "
                f"saves about {-o.net_seconds:.0f}s"
                + ("  -  NO STOP ONLY IF YOU SAVE" if g.only_if_saving else ""))
    elif g.hold_per_lap is not None and g.hold_per_lap < g.now_per_lap * 1.06:
        # The plan you are on only just works: the number to drive to.
        state, title = "hold", "HOLD YOUR BURN"
        line = f"at most {g.hold_per_lap:.2f} {per}  (now {now})"
        note = ("or you will need another stop" if g.stops_left == 0
                else f"or you will need a stop more than {g.stops_left}")
    elif sv is not None and sv.feasible and not g.saving_is_fastest:
        state, title = "flat", "NOT SAVING IS FASTEST"
        line = (f"saving to {sv.target_per_lap:.2f} {per} would take a stop "
                f"away but costs more lap time than the stop")
        note = "fuel_save_cost sets what saving costs"
    elif sv is not None and sv.feasible:
        state = "save"
        title = fastest_title(g)
        line = (f"burn {sv.target_per_lap:.2f} {per} or less  "
                f"(now {now}, -{sv.save_fraction * 100:.0f}%)")
        note = (f"{with_laps(f'{sv.laps_per_stint:.1f}')} a stint  -  "
                f"saves about {sv.gain_seconds:.0f}s")
    elif sv is not None:
        state, title = "impossible", "NO FUEL SAVE"
        line = (f"a stop fewer needs {with_laps(f'{sv.laps_per_stint:.1f}')} a stint "
                f"of saving")
        note = (f"more than the game's Save Target at +{g.max_save_laps:.0f}, "
                f"the most you allow")
    else:
        # No stop to save: what is left is how hard you can push.
        state, title = "done", "FUEL TO SPARE"
        line = f"{with_laps(f'{g.spare_laps:.1f}')} of fuel spare at the flag"
        note = f"you can burn up to {g.limit_per_lap:.2f} {per}"

    ls = g.last_stop
    if ls is None:
        last_state, last_value = "done", "--"
        last_note = "no stop left to make"
    elif ls.is_next:
        last_state, last_value = "next", fill_percent(ls.fill_to)
        last_note = "THIS stop"
        if fill_percent(ls.fill_to_exact) != last_value:
            last_note += f"  -  {fill_percent(ls.fill_to_exact)} if you gamble"
    else:
        last_state, last_value = "projected", fill_percent(ls.fill_to)
        last_note = (f"about the end of lap {lap_number(est, ls.crossing)}  -  "
                     f"projected, firms up")
    return StrategyView(str(g.stops_left), stops_note, state, title, line,
                        note, last_state, last_value, last_note)


def box_call(r) -> Optional[str]:
    """The band in the pits: how long the stop still takes.

    It only said the pill over again. Rounded up, and never a "go": the crew
    can take up to 5 s longer over a repair, unannounced.
    """
    state = getattr(r, "box_state", "")
    seconds = math.ceil(getattr(r, "box_seconds", 0.0) - 1e-6)
    if state == "before":
        return f"STOP TAKES {seconds}s"
    if state == "left":
        return f"{seconds}s LEFT IN THE BOX" if seconds > 0 else "ANY MOMENT NOW"
    if state == "wait":
        return f"PIT EXIT OPENS IN {seconds}s"
    if state == "go":
        return "LEAVE NOW"
    return "STOP DONE" if state == "done" else None


# Over this many times your own burn, the most the finish allows is not a
# figure anyone drives to.
PLENTY = 1.15


def burn_to_spare(plan, est) -> bool:
    """So much fuel over that an ideal burn means nothing (IDEAL 6.15 beside
    a lap of 3.02): the gauge then gives the last lap only."""
    g = getattr(plan, "strategy", None)
    if g is None:
        return False
    limit, mode = g.target_per_lap
    return (mode in ("free", "plan", "aim") and limit > PLENTY * g.now_per_lap
            and not burn_too_high(plan, est))


def clock(seconds: float) -> str:
    """Race clock: h:mm:ss, or m:ss when under an hour."""
    if seconds is None:
        return "--:--"
    seconds = max(0.0, float(seconds))
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def laptime(seconds: float) -> str:
    """Lap time: m:ss.t"""
    if not seconds or seconds <= 0:
        return "--:--.-"
    m, s = divmod(float(seconds), 60.0)
    return f"{int(m)}:{s:04.1f}"


def odds_position(plan) -> float:
    """Where the bar's marker stands: how LIKELY another lap count is, 0..1.

        0.5  the count is sure
        1.0  an extra lap is certain; 0.0  one lap less is

    It was the seconds to the extra lap, which put the marker in the red at a
    4% chance, beside EXTRA LAP UNLIKELY (the owner, 23 Dec 2026). It follows
    `risk_label`: an extra lap that can happen at all is what counts, then a
    lap less from 5%, so the bar and the call never disagree. The square root
    makes a small chance visible: 4% is a fifth of the way, 50% seven tenths.
    """
    n = plan.laps_to_flag
    dist = getattr(plan, "lap_probabilities", None) or {}
    fewer = min(sum(p for laps, p in dist.items() if laps < n), 1.0)
    extra = min(max(plan.extra_lap_probability, 0.0), 1.0)
    other = getattr(plan, "or_laps", 0)
    if extra > 0.0 and not (other and other < n):
        return 0.5 + 0.5 * math.sqrt(extra)
    if other or one_less_likely(plan):
        return 0.5 - 0.5 * math.sqrt(fewer)
    return 0.5


@dataclass
class Advice:
    """What to actually do at this stop, in one line.

    The overlay is read in the fraction of a second available on a straight,
    so the decision is made here rather than left to be inferred from the
    numbers. Anything above a zero chance of an extra lap is stated outright,
    with what covering it costs, so the call can be made at a glance.
    """

    level: str        # "ok", "covered", "risk", "info"
    headline: str
    detail: str
    # The level to fill TO - what the pit menu asks for and what you leave the
    # stall with - not the amount added. When the extra-lap chance is small
    # both are offered: `safe` is always `take`; `risky` fills for the exact
    # lap count. `split` says whether to show them side by side.
    take: Optional[float] = None
    split: bool = False
    safe: Optional[float] = None
    risky: Optional[float] = None
    # True when there is no stop left to make and `take` is therefore the
    # energy needed to REACH THE LINE, not a level to fill to. A different
    # number answering a different question, so the overlay relabels it.
    to_finish: bool = False
    # The chance of an extra lap, for a cell of its own: 0.0 when settled,
    # None when there is no lap count to put odds on.
    chance: Optional[float] = None
    chance_text: str = "--"


def chance_label(p_extra: Optional[float]) -> str:
    if p_extra is None:
        return "--"
    if p_extra <= 0.0:
        return "0%"
    if p_extra < 0.005:
        return "<1%"
    return f"{p_extra * 100:.0f}%"


# With no stop left nothing is chosen on the extra lap any more. Under this its
# fuel is not shown: 1 run in 1500 had a big number of its own beside NEED TO
# FINISH (the owner, 26 Dec 2026). The pill still names the chance.
EXTRA_SHOWN = 0.01


def extra_lap_shown(plan) -> bool:
    """Whether the run to the flag is given for one lap more as well."""
    return (plan.recommended_laps > plan.laps_to_flag
            and plan.extra_lap_probability >= EXTRA_SHOWN)


def advice(plan, ratio: Optional[float] = None,
           split_threshold: float = 0.05, unit: str = "%") -> Advice:
    """The call, as reasoning rather than numbers.

    The loads themselves are on screen in large type already, so the band
    never repeats them. It says what the situation is, what the odds are,
    and what covering them costs - the things the numbers alone cannot.
    """
    def amount(ve):
        # A level to fill to, so it is shown the way the headline shows it -
        # and in the unit that car's pit menu asks for.
        if unit == "L":
            return f"{fill_percent(ve)} L"
        litres = fill_litres(ve, ratio)
        return f"{fill_percent(ve)}%" + (f" / {litres}" if litres else "")

    # With no stop left, what the run to the line costs: for the expected
    # count, and beside it for the extra lap when one is possible.
    extra = extra_lap_shown(plan)
    finish = dict(
        take=(plan.energy_to_finish_likely
              if plan.recommended_laps > plan.laps_to_flag
              else plan.energy_to_finish),
        risky=plan.energy_to_finish if extra else None,
        split=extra, to_finish=True)

    if plan.finishes_before_stop:
        # The flag comes before the stop being planned, so there is no load
        # to choose and the odds on the lap count are moot.
        return Advice("info", "NO STOP NEEDED",
                      f"{with_laps(laps_likely_text(plan))} to run - you take the flag "
                      f"before this stop comes round", **finish)

    if not plan.is_last_stop:
        return Advice("info", "NOT THE LAST STOP",
                      "the tank cannot cover the rest - you will stop again",
                      plan.fill_to)

    if not plan.distribution_available:
        # Checked before "no stop needed": out here the lap count is a
        # planning estimate, so the energy it implies is one too, and
        # "you can reach the line on this" would be a firmer claim than
        # anything known at this distance.
        g = getattr(plan, "strategy", None)
        # No stop in the plan, no level to fill to: 73 L stood there on a
        # grid with 75 aboard.
        return Advice("info", "TOO EARLY TO CALL",
                      f"{with_laps(laps_likely_text(plan))} to go - the level shown is a "
                      f"planning estimate", **(
                          finish if g is not None and g.stops_left == 0
                          and plan.finishes_on_this_tank
                          else dict(take=plan.fill_to)))

    if plan.finishes_on_this_tank:
        # The question stops being "what do I fill to" and becomes "does
        # what I have reach the line". The number shown is the energy the
        # rest of the race costs - not a level to set in a pit menu you will
        # not open.
        # Only because the plan follows a fuel save: at today's burn there
        # is still a stop. Said as a condition, never as a fact.
        g = getattr(plan, "strategy", None)
        saving = g is not None and g.only_if_saving
        return Advice("ok", "NO STOP IF YOU SAVE" if saving else "NO STOP NEEDED",
                      f"{with_laps(laps_likely_text(plan))} to run needs "
                      f"{amount(finish['take'])} - the tank has it"
                      + (" ONLY at the saving burn." if saving else ".")
                      + (f" An extra lap would need "
                         f"{amount(plan.energy_to_finish)}." if extra else ""),
                      **finish,
                      chance=plan.extra_lap_probability,
                      chance_text=chance_label(plan.extra_lap_probability))

    p_extra = plan.extra_lap_probability
    cost = (f"+{plan.extra_lap_litres:.1f}{' L' if unit == 'L' else '%'}, "
            f"+{plan.extra_lap_seconds:.1f}s in the pits")

    if p_extra <= 0.0:
        # No extra lap possible - but "certain" would be wrong if there is
        # still a chance of one FEWER. That way lies spare energy, not a
        # stranded car, so it is worth a mention, not a colour change.
        p_fewer = sum(prob for laps, prob in plan.lap_probabilities.items()
                      if laps < plan.laps_to_flag)
        if p_fewer >= 0.005:
            detail = (f"{with_laps(laps_likely_text(plan))}. No extra lap possible; "
                      f"{p_fewer * 100:.0f}% chance of one fewer (spare energy, "
                      f"no harm).")
        else:
            detail = f"{with_laps(laps_likely_text(plan))}, certain. No extra lap possible."
        if not getattr(plan, "pace_proven", True):
            # As the pill: never certain off a lap or two.
            return Advice("info", risk_label(plan)[0],
                          f"{with_laps(laps_likely_text(plan))} to go - "
                          f"{risk_label(plan)[1]}", plan.fill_to)
        return Advice("ok", "LAP COUNT SETTLED", detail,
                      plan.fill_to, chance=0.0, chance_text="0%")

    nth = f"{plan.laps_to_flag + 1}th"
    # The percentage itself has a cell of its own; the headline just names
    # what it is the chance OF.
    # The pill's own words for a small chance: never two answers.
    headline = (risk_label(plan)[0] if p_extra < 0.05
                else "MAYBE ONE MORE LAP")
    odds = dict(chance=p_extra, chance_text=chance_label(p_extra))

    if plan.recommended_limited and getattr(plan, "waiting_covers", False):
        # Only at THIS stop: the planned one is later, and has the room.
        return Advice(
            "covered", headline,
            f"stopping now, the tank cannot hold a {nth} lap - the planned "
            f"stop can.", plan.fill_to, **odds)

    if plan.recommended_limited:
        # The only way to be uncovered now: the tank physically cannot take
        # enough. Say so in red; the amount shown is already the maximum.
        return Advice(
            "risk", headline,
            f"the tank cannot hold enough for a {nth} lap - a full tank is "
            f"the most you can take. Save energy on track if you can.",
            plan.fill_to, **odds,
        )

    if p_extra <= split_threshold:
        # Low enough odds that the gamble is a real option: both loads are
        # on screen, so the band only says what each one means.
        return Advice(
            "covered", headline,
            f"SAFE covers it ({cost}).\nRISKY runs dry if it happens.",
            plan.fill_to,
            split=True, safe=plan.fill_to, risky=plan.fill_to_exact, **odds,
        )
    # Only the safe load is shown, so the gamble is named here - it is the
    # one number not already on screen.
    return Advice(
        "covered", headline,
        f"the level shown covers it ({cost}). "
        f"Filling to {amount(plan.fill_to_exact)} would be the gamble.",
        plan.fill_to,
        safe=plan.fill_to, risky=plan.fill_to_exact, **odds,
    )


def one_less_likely(plan) -> bool:
    """A real chance, 5% or over, of a lap fewer than the count shown."""
    dist = getattr(plan, "lap_probabilities", None) or {}
    return sum(p for laps, p in dist.items() if laps < plan.laps_to_flag) >= 0.05


def extra_lap_aboard(plan) -> bool:
    """No stop left, and the tank does the extra lap too if it comes.

    A yellow EXTRA LAP UNLIKELY right after the last stop reads as "you took
    too little", when nothing is short (the owner, 19 Dec 2026). The same
    before an obligatory stop with nothing to add."""
    if getattr(plan, "tank_does", False):
        return 0.0 < plan.extra_lap_probability < 0.35
    g = getattr(plan, "strategy", None)
    return bool(g is not None and g.stops_left == 0 and not g.only_if_saving
                and 0.0 < plan.extra_lap_probability < 0.35
                and plan.finishes_on_this_tank and not plan.short_if_extra_lap
                and plan.recommended_laps == plan.laps_to_flag + 1)


def risk_label(plan) -> tuple[str, str]:
    """How exposed the lap count is, as (word, why)."""
    # Keyed to the chance of an EXTRA lap - the only outcome that strands you.
    # A chance of one fewer costs spare energy, nothing worse, so it is no
    # alarm - but it is not SURE either: that stood over a 30% chance of one
    # lap less, with the plan to skip the stop resting on it (16 Dec 2026). The words say what they are about
    # (the owner, 14 Dec 2026): "SETTLED" or "LIKELY" alone read as riddles. This keeps the chip consistent with the advice
    # band: it cannot read "not in doubt" while the band names a 1% risk.
    if not plan.distribution_available:
        # There is a count on screen, so the pill says what it is. "TOO EARLY
        # TO TELL" beside it read as a contradiction (the owner, 15 Dec 2026).
        return "LAP COUNT ESTIMATED", "too far from the flag to call the lap count"
    p_extra = plan.extra_lap_probability
    if p_extra <= 0.0:
        if one_less_likely(plan):
            return "MAYBE ONE LAP LESS", "no extra lap possible, one less is"
        if not getattr(plan, "pace_proven", True):
            return "LAP COUNT ESTIMATED", "too few laps driven to be sure of the pace"
        return "LAP COUNT SURE", "no extra lap possible"
    if extra_lap_aboard(plan):
        return "ENOUGH FOR EXTRA LAP", "the tank holds one more lap, should it come"
    if p_extra < 0.05:
        return "EXTRA LAP UNLIKELY", "an extra lap is possible but unlikely"
    if p_extra < 0.35:
        return "EXTRA LAP POSSIBLE", "a real chance of one more lap"
    return "EXTRA LAP 50/50", "the extra lap is as likely as not"


def as_litres(ve: Optional[float], ratio: Optional[float]) -> str:
    """The litres a given slice of virtual energy corresponds to."""
    if ve is None or not ratio:
        return ""
    return f"{ve * ratio:.1f} L"


def wrap_width(window_width: int, margin: int = 40, minimum: int = 260) -> int:
    """Pixel width for wrapping text inside the window.

    Tk's `wraplength` is in pixels, and a small value wraps after every
    character rather than not wrapping at all. Before the window has been
    mapped `winfo_width()` returns 1, so a floor is essential.
    """
    return max(int(window_width) - margin, minimum)


def tank_reading(est) -> tuple[str, str]:
    """(text, separator) for how much is in the tank right now.

    Prefers what the game reports. The fuel ratio is only needed to turn an
    amount of ENERGY into litres - it should never be needed to know the
    current level, which the game measures directly. "~" marks the fallback
    where no litres were reported and the figure had to be derived from VE.
    """
    if getattr(est, "fuel_reported", False) and est.fuel > 0:
        return f"{est.fuel:.1f} L", "="
    derived = as_litres(est.energy, est.fuel_ratio)
    return (derived or ""), "~"


def leader_stops_text(est) -> str:
    """The leader's remaining stops and where the number came from.

    'guess' is the one to notice - it means the odds are counting one more
    stop as a coin flip, and the L key can settle it. 'energy' is the good
    case: their own tank, measured, with the laps of margin that decided it.
    """
    if getattr(est, "i_am_leader", False):
        return "stops n/a (you lead)"
    n = getattr(est, "leader_stops_estimated", 0)
    basis = getattr(est, "leader_stops_basis", "guess")
    done = getattr(est, "leader_stops_done", -1)
    made = f" after {done}" if done >= 0 else ""
    if basis == "guess":
        return f"stops {n}?{made} guess (L to set)"
    if basis == "energy":
        margin = getattr(est, "leader_stop_margin_laps", 0.0)
        doubt = "?" if getattr(est, "leader_stops_uncertain", False) else ""
        return f"stops {n}{doubt}{made} energy ({margin:+.1f} laps)"
    return f"stops {n}{made} {basis}"


def flag_by(end, est) -> str:
    """Who the plan expects to take the flag: a name, or "you"."""
    if getattr(end, "on_the_clock", False):
        return ""
    if end.i_am_leader:
        return "you"
    n, rivals = getattr(end, "flag_by", -1), getattr(est, "rivals", None) or []
    if 0 <= n < len(rivals):
        return rivals[n].name
    return getattr(est, "leader_name", "") or "the leader"


def leader_energy_text(est) -> str:
    """What the leader is carrying and using, when the game reports it."""
    energy = getattr(est, "leader_energy", None)
    if energy is None:
        return "leader energy not reported"
    per_lap = getattr(est, "leader_energy_per_lap", None)
    if not per_lap:
        return f"leader {energy:.0f}% (burn not measured yet)"
    return (f"leader {energy:.0f}% at {per_lap:.2f} %/lap"
            f" x{getattr(est, 'leader_energy_laps', 0)}")


def later_stops_text(plan) -> str:
    """The stops the tank forces after this one, and what the count charges."""
    n = getattr(plan, "stops_after", 0) or 1
    later = getattr(plan, "later_stops_time", 0.0)
    text = "another stop needed" if n == 1 else f"{n} more stops needed"
    return text + (f" ({later:.0f}s counted)" if later > 0 else "")


def format_readout(r: Readout, width: int = 66) -> str:
    """The whole picture as text - what console mode prints each second."""
    line = "-" * width
    out: list[str] = []
    est = r.estimate

    if not r.ok or r.plan is None:
        out.append(f"  {r.status}")
        if est and est.reason:
            out.append(f"  {est.reason}")
        for w in r.warnings[:4]:
            out.append(f"  ! {w}")
        return "\n".join(out)

    p, e = r.plan, r.estimate
    word, why = risk_label(p)
    # In what the plan is in. A car on fuel has its levels in litres already:
    # as "% VE" and through the ratio, 67 L read as 50 (27 Dec 2026).
    unit = fill_unit(e)
    on_ve = unit == "% VE"
    ratio = e.fuel_ratio if on_ve else None
    short = "L" if unit == "L" else "%"

    def litres(ve):
        text = as_litres(ve, ratio)
        return f"  ({text})" if text else ""

    def fill(ve):
        text = fill_litres(ve, ratio)
        return f"{fill_percent(ve):>3s} {unit}" + (f"  ({text})" if text else "")

    def some(amount):
        return f"{amount:.1f}" + (" L" if short == "L" else "%")

    tip = advice(p, ratio, r.split_threshold, unit=short)
    marker = {"risk": "!!", "covered": " *", "ok": "  ", "info": "  "}[tip.level]
    out.append(line)
    # Levels to fill TO, as the pit menu asks; the add is shown as a delta.
    if tip.to_finish:
        out.append(f"  NEED TO FINISH {fill(tip.take)}"
                   + (f"    IF EXTRA LAP {fill(tip.risky)}" if tip.split else "")
                   + f"      [{word}]")
    elif tip.split:
        out.append(f"  FILL TO  SAFE {fill(tip.safe)}"
                   f"    RISKY {fill(tip.risky)}"
                   f"      [{word}]")
        out.append(f"           (adds {some(p.recommended_add)} / {some(p.add)}; "
                   f"arriving on {some(p.fuel_at_stop)})")
    else:
        out.append(f"  FILL TO {fill(p.fill_to)}"
                   f"   (adds {some(p.recommended_add)}, arriving on "
                   f"{some(p.fuel_at_stop)})      [{word}]")
    out.append(line)
    out.append(f"{marker} {tip.headline}   [extra lap: {tip.chance_text}]")
    out.append("   " + tip.detail.replace("\n", "\n   "))
    out.append(line)
    basis = f"{int(p.confidence * 100)}% confidence" if p.distribution_available \
        else "planning estimate"
    out.append(f"  Covers {to_run_text(p)} more laps ({basis}). {why}.")
    view = strategy_view(p, e)
    if view is not None:
        out.append(f"  STRATEGY  {view.stops} stop(s) left - {view.stops_note}")
        out.append(f"            {view.save_title}: {view.save_line}"
                   + (f" ({view.save_note})" if view.save_note else ""))
        opts = getattr(p.strategy, "options", ())
        if opts:
            out.append("            " + "   ".join(
                options_line(o) + (" <- FASTEST" if i == p.strategy.best else "")
                for i, o in enumerate(opts)))
        if view.last_value != "--":
            out.append(f"            LAST STOP fill to {view.last_value} {unit} - "
                       f"{view.last_note}")
    if getattr(r, "pit_stop", False):
        out.append(f"  IN THE PITS - plan held from pit entry; in the tank "
                   f"now {some(r.pit_level)}"
                   + (f" - {box_call(r)}" if box_call(r) else ""))
    out.append("")

    if p.tank_limited:
        out.append(f"  Laps to the flag, covered : {to_run_text(p)}"
                   f"   (a full tank - not enough to finish)")
    else:
        out.append(f"  Laps to the flag, covered : {to_run_text(p)}"
                   f"   (expected {laps_likely_text(p)}, "
                   f"fill to {fill(p.fill_to_exact)})")
        out.append(f"  If it goes one lap longer : {laps_text(p, p.laps_to_flag + 1)}"
                   f"   (fill to {fill(p.fill_to_one_more)}, "
                   f"+{p.extra_lap_seconds:.1f}s in the pits)")

    dist = sorted(p.lap_probabilities.items())
    if len(dist) > 1:
        bars = "   ".join(
            f"{with_laps(laps_text(p, laps))} {prob * 100:4.1f}%" for laps, prob in dist if prob >= 0.005
        )
        out.append(f"  Lap count odds            : {bars}")
    out.append("")

    end = p.race_end
    if end.on_the_clock:
        out.append("  Practice or qualifying: the lap you are on when the "
                   "clock runs out is the last")
        out.append(f"  Clock left {clock(e.time_remaining)}")
        save = end.save_lap_threshold
        save_txt = "n/a" if save == float("inf") else f"{save:.0f}s slower"
        out.append(f"  One MORE lap if you are {end.buffer:.0f}s faster"
                   f"   |   one FEWER if {save_txt}")
    else:
        if (not (end.i_am_leader and e.i_am_leader)
                and flag_by(end, e) != (e.leader_name or "the leader")):
            out.append(f"  Lead at the flag: {flag_by(end, e)}, after the "
                       f"stops still to come")
        out.append(f"  Leader ({e.leader_class or '?'}) takes the flag on their "
                   f"lap {e.leader_laps_completed + end.leader_laps_remaining}")
        out.append(f"  Clock left {clock(e.time_remaining)}"
                   f"   leader finishes in {clock(end.leader_finish_time - e.session_elapsed)}")
    if not end.i_am_leader and not end.on_the_clock:
        out.append(f"  You take the flag {end.buffer:.0f}s after them")
        save = end.save_lap_threshold
        save_txt = "n/a" if save == float("inf") else f"{save:.0f}s earlier"
        out.append(f"  One MORE lap if they finish {end.buffer:.0f}s later"
                   f"   |   one FEWER if {save_txt}")
    out.append("")

    sure = "~" if e.energy_provisional else ""
    if on_ve:
        tank_l, tank_sep = tank_reading(e)
        # Per-lap litres at the ratio the car actually burns at, not the menu's.
        burn = getattr(e, "burn_ratio", None) or ratio
        per_lap = f"{e.energy_per_lap:.2f}" if e.energy_per_lap else "--"
        per_lap_l = as_litres(e.energy_per_lap, burn) if e.energy_per_lap else ""
        out.append(f"  Energy {e.energy:5.1f} % VE"
                   f"{'  ' + tank_sep + ' ' + tank_l if tank_l else ''}"
                   f"   use {sure}{per_lap} %/lap"
                   f"{'  = ' + per_lap_l + '/lap' if per_lap_l else ''}")
    else:
        per_lap = f"{e.limit_per_lap:.2f}" if e.limit_per_lap else "--"
        out.append(f"  Fuel {e.limit_level:5.1f} {unit}"
                   f"   use {sure}{per_lap} {burn_unit(e)}")
    per_unit = "%VE" if on_ve else unit
    if e.refuel_measured:
        rate_note = (f"{e.refuel_seconds_per_percent:.2f} s/{per_unit}, baseline "
                     f"refined by {e.refuel_stops_seen} stop(s)")
    else:
        rate_note = f"{e.refuel_seconds_per_percent:.2f} s/{per_unit} baseline"
    out.append(f"  At the stop {some(p.fuel_at_stop)}"
               f"{litres(p.fuel_at_stop)}"
               f"   stop {p.stop_time:.0f}s ({rate_note})")
    value, caption, damaged = repair_tile(getattr(r, "snapshot", None))
    if damaged:
        out.append(f"  Damage: {value} {caption}")
        pays = getattr(r, "repair_pays", None)
        if pays is not None:
            out.append("          too late to win the repair's time back"
                       if pays == math.inf else
                       f"          the repair wins its time back only if the damage "
                       f"costs you more than {pays:.1f}s a lap")
            loss = getattr(r, "damage_loss", None)
            if loss is not None:
                out.append(f"          since the hit you are {loss:+.1f}s a lap: "
                           + {"no": "not worth it", "yes": "likely pays off"}.get(
                               r.repair_verdict, "too close to tell"))
    said = getattr(r, "tyre_advice", "")
    if said:
        out.append("  Tyres: " + ("four new ones likely win their time back" if
                                  said == "new" else
                                  "new ones do not win their time back"))
    if r.pit_lane_text:
        out.append(f"  Pit lane {r.pit_lane_text}   (lost per stop: "
                   f"{p.pit_loss:.0f}s with the service)")
    out.append(f"  Your pace {laptime(e.my_pace)} (+/-{e.my_sigma:.1f}s)"
               f"   leader {laptime(e.leader_pace)} (+/-{e.leader_sigma:.1f}s)")
    out.append(f"  Stop on your {ordinal(p.laps_before_stop)} crossing"
               f"   can stay out {stay_out_text(p)} more laps"
               f"   ({'no stop ONLY if you save' if getattr(p.strategy, 'only_if_saving', False) else
                     'no stop needed' if p.finishes_on_this_tank else
                     'last stop' if p.is_last_stop else later_stops_text(p)})")
    ratio_txt = f"{ratio:.3f} ({e.ratio_source})" if ratio else "unknown"
    rv = ratio_view(e)
    if rv is not None:
        ratio_txt = f"{rv[0]} measured ({rv[1].lower()})"
    if on_ve:
        out.append(f"  Fuel ratio {ratio_txt}"
                   + (f"   full tank {as_litres(100.0, ratio)}" if ratio else ""))
    if not getattr(e, "uses_energy", True):
        # No virtual energy: the tank IS the plan, so say whose size it is.
        if getattr(e, "limit_unit", "") == "L":
            whose = getattr(e, "limit_capacity_from", "") or "config"
            out.append(f"  Tank {e.limit_capacity:.0f} L ({whose})")
        else:
            out.append("  Tank size unknown - set tank_capacity for litres")
    out.append(f"  Leader {leader_stops_text(e)}   {leader_energy_text(e)}")
    if e.leader_stops_uncertain and not end.on_the_clock:
        out.append("    ...too close to call - the odds count "
                   + ("one more stop as a coin flip"
                      if e.leader_stops_basis == "guess" else
                      "how often a leader this short saves or stops")
                   + " (L to set it)")
    for w in r.warnings[:4]:
        out.append(f"  ! {w}")
    return "\n".join(out)


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
