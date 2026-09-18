"""Formatting helpers shared by the console and the window."""
from __future__ import annotations

import math
from dataclasses import dataclass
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


def laps_to_flag_text(plan, est) -> str:
    """Laps of driving still to do, to a tenth, counting down as you go.

    `laps_to_flag` counts CROSSINGS, the lap in progress included, so it sits
    at 11 for the whole lap and drops to 10 on the line. What you want on a
    tile is the distance: at seven tenths of the way round, 11 crossings is
    10.3 laps of driving. The estimate is re-read every frame, so this ticks
    down continuously.
    """
    fraction = min(max(getattr(est, "my_fraction", 0.0) or 0.0, 0.0), 1.0)
    return f"{max(plan.laps_to_flag - fraction, 0.0):.1f}"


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


def signed(seconds: float) -> str:
    return f"{seconds:+.1f}s"


def margin_position(buffer_s: float, lap_time: float) -> float:
    """Where you sit on the axis between a knife edge and a wasted lap, 0..1.

    The axis is your margin before an extra lap, which is exactly `buffer`:
    the gap between the leader taking the flag and you reaching the line.

        0.0  you cross the line the instant they finish - no margin at all,
             and the smallest slip sends you out for another full lap
        1.0  you crossed just before their flag, so you run a near-complete
             lap after the race is decided: safe, but carrying dead fuel
    """
    if not lap_time or lap_time <= 0:
        return 0.0
    return min(max(buffer_s / lap_time, 0.0), 1.0)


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


def advice(plan, ratio: Optional[float] = None,
           split_threshold: float = 0.10) -> Advice:
    """The call, as reasoning rather than numbers.

    The loads themselves are on screen in large type already, so the band
    never repeats them. It says what the situation is, what the odds are,
    and what covering them costs - the things the numbers alone cannot.
    """
    def amount(ve):
        # A level to fill to, so it is shown the way the headline shows it.
        litres = fill_litres(ve, ratio)
        return f"{fill_percent(ve)}%" + (f" / {litres}" if litres else "")

    if plan.finishes_before_stop:
        return Advice("info", "NO STOP NEEDED",
                      "you take the flag before this stop comes round")

    if not plan.is_last_stop:
        return Advice("info", "NOT THE LAST STOP",
                      "the tank cannot cover the rest - you will stop again",
                      plan.fill_to)

    if not plan.distribution_available:
        return Advice("info", "TOO EARLY TO CALL THE LAP COUNT",
                      f"{plan.laps_to_flag} laps to go - the level shown is a "
                      f"planning estimate", plan.fill_to)

    p_extra = plan.extra_lap_probability
    cost = f"+{plan.extra_lap_litres:.1f}%, +{plan.extra_lap_seconds:.1f}s in the pits"

    if p_extra <= 0.0:
        # No extra lap possible - but "certain" would be wrong if there is
        # still a chance of one FEWER. That way lies spare energy, not a
        # stranded car, so it is worth a mention, not a colour change.
        p_fewer = sum(prob for laps, prob in plan.lap_probabilities.items()
                      if laps < plan.laps_to_flag)
        if p_fewer >= 0.005:
            detail = (f"{plan.laps_to_flag} laps. No extra lap possible; "
                      f"{p_fewer * 100:.0f}% chance of one fewer (spare energy, "
                      f"no harm).")
        else:
            detail = f"{plan.laps_to_flag} laps, certain. No extra lap possible."
        return Advice("ok", "LAST STOP - LAP COUNT SETTLED", detail,
                      plan.fill_to, chance=0.0, chance_text="0%")

    nth = f"{plan.laps_to_flag + 1}th"
    # The percentage itself has a cell of its own; the headline just names
    # what it is the chance OF.
    headline = "LAST STOP - CHANCE OF ONE MORE LAP"
    odds = dict(chance=p_extra, chance_text=chance_label(p_extra))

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


def risk_label(plan) -> tuple[str, str]:
    """How exposed the lap count is, as (word, why)."""
    # Keyed to the chance of an EXTRA lap - the only outcome that strands you.
    # A chance of one fewer costs spare energy, nothing worse, so it never
    # moves this off SETTLED. This keeps the chip consistent with the advice
    # band: it cannot read "not in doubt" while the band names a 1% risk.
    if not plan.distribution_available:
        return "EARLY", "too far from the flag to call the lap count"
    p_extra = plan.extra_lap_probability
    if p_extra <= 0.0:
        return "SETTLED", "no extra lap possible"
    if p_extra < 0.05:
        return "LIKELY", "an extra lap is possible but unlikely"
    if p_extra < 0.35:
        return "MARGINAL", "a real chance of one more lap"
    return "KNIFE EDGE", "the extra lap is as likely as not"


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
    """The leader's remaining stops and how sure we are: 'stops 1 set'.

    'guess' is the one to notice - it means the odds are counting one more
    stop as a coin flip, and the L key can settle it.
    """
    if getattr(est, "i_am_leader", False):
        return "stops n/a (you lead)"
    n = getattr(est, "leader_stops_estimated", 0)
    basis = getattr(est, "leader_stops_basis", "guess")
    if basis == "guess":
        return f"stops {n}? guess (L to set)"
    return f"stops {n} {basis}"


def detail_lines(plan, est, pit_lane: str = "") -> list[str]:
    """The small print under the headline, as plain strings.

    Lives here rather than in the window so it can be tested without a display:
    the overlay is a thin shell over these, and a typo in one used to be
    invisible until it crashed mid-race.

    `pit_lane` is the lane time in force and where it came from, as the
    engine words it ("36s Spa-Francorchamps", "45s config").
    """
    ratio = est.fuel_ratio
    tank_l, tank_sep = tank_reading(est)
    per_lap = f"{est.energy_per_lap:.2f}" if est.energy_per_lap else "--"
    if est.energy_provisional:
        per_lap = "~" + per_lap
    rate = f"{est.refuel_seconds_per_percent:.2f} s/%" + (
        f" x{est.refuel_stops_seen}" if est.refuel_measured else " base")
    if ratio:
        ratio_txt = f"ratio {ratio:.3f} {est.ratio_source}"
        if est.ratio_disagreement:
            ratio_txt += f" != {est.ratio_disagreement[1]:.3f}"
        elif est.ratio_stale:
            ratio_txt += " (stale)"
    else:
        ratio_txt = "ratio unknown - %VE only"
    return [
        f"energy {est.energy:.1f} %"
        + (f"  {tank_sep} {tank_l}" if tank_l else "")
        + f"   use {per_lap} %/lap   at stop {plan.fuel_at_stop:.1f} %",
        f"clock {clock(est.time_remaining)}   you {laptime(est.my_pace)}   "
        f"leader {laptime(est.leader_pace)} ({est.leader_class or '?'})"
        f"   {leader_stops_text(est)}",
        f"stop on {ordinal(plan.laps_before_stop)} crossing   "
        f"energy lasts to {ordinal(plan.latest_possible_stop)}   "
        + ("last stop" if plan.is_last_stop else "another stop needed"),
        f"stop {plan.stop_time:.0f}s at {rate}"
        + (f"   lane {pit_lane}" if pit_lane else "")
        + f"   {ratio_txt}",
    ]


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
    ratio = e.fuel_ratio

    def litres(ve):
        text = as_litres(ve, ratio)
        return f"  ({text})" if text else ""

    def fill(ve):
        text = fill_litres(ve, ratio)
        return f"{fill_percent(ve):>3s} % VE" + (f"  ({text})" if text else "")

    tip = advice(p, ratio, r.split_threshold)
    marker = {"risk": "!!", "covered": " *", "ok": "  ", "info": "  "}[tip.level]
    out.append(line)
    # Levels to fill TO, as the pit menu asks; the add is shown as a delta.
    if tip.split:
        out.append(f"  FILL TO  SAFE {fill(tip.safe)}"
                   f"    RISKY {fill(tip.risky)}"
                   f"      [{word}]")
        out.append(f"           (adds {p.recommended_add:.1f}% / {p.add:.1f}%; "
                   f"arriving on {p.fuel_at_stop:.1f}%)")
    else:
        out.append(f"  FILL TO {fill(p.fill_to)}"
                   f"   (adds {p.recommended_add:.1f}%, arriving on "
                   f"{p.fuel_at_stop:.1f}%)      [{word}]")
    out.append(line)
    out.append(f"{marker} {tip.headline}   [extra lap: {tip.chance_text}]")
    out.append("   " + tip.detail.replace("\n", "\n   "))
    out.append(line)
    plural = "lap" if p.recommended_laps == 1 else "laps"
    basis = f"{int(p.confidence * 100)}% confidence" if p.distribution_available \
        else "planning estimate"
    out.append(f"  Covers {p.recommended_laps} more {plural} ({basis}). {why}.")
    out.append("")

    to_go = laps_to_flag_text(p, e)
    if p.tank_limited:
        out.append(f"  Expected laps to the flag : {p.laps_to_flag} ({to_go} to go)"
                   f"   (fills the tank at 100% - not enough to finish)")
    else:
        out.append(f"  Expected laps to the flag : {p.laps_to_flag} ({to_go} to go)"
                   f"   (fill to {fill(p.fill_to_exact)})")
        out.append(f"  If it goes one lap longer : {p.laps_to_flag + 1}"
                   f"   (fill to {fill(p.fill_to_one_more)}, "
                   f"+{p.extra_lap_seconds:.1f}s in the pits)")

    dist = sorted(p.lap_probabilities.items())
    if len(dist) > 1:
        bars = "   ".join(
            f"{laps} laps {prob * 100:4.1f}%" for laps, prob in dist if prob >= 0.005
        )
        out.append(f"  Lap count odds            : {bars}")
    out.append("")

    end = p.race_end
    out.append(f"  Leader ({e.leader_class or '?'}) takes the flag on their "
               f"lap {e.leader_laps_completed + end.leader_laps_remaining}")
    out.append(f"  Clock left {clock(e.time_remaining)}"
               f"   leader finishes in {clock(end.leader_finish_time - e.session_elapsed)}")
    if not end.i_am_leader:
        out.append(f"  You take the flag {end.buffer:.0f}s after them")
        save = end.save_lap_threshold
        save_txt = "n/a" if save == float("inf") else f"{save:.0f}s earlier"
        out.append(f"  One MORE lap if they finish {end.buffer:.0f}s later"
                   f"   |   one FEWER if {save_txt}")
    out.append("")

    tank = f"{e.energy:5.1f} % VE"
    tank_l, tank_sep = tank_reading(e)
    per_lap = ("~" if e.energy_provisional else "") + (
        f"{e.energy_per_lap:.2f}" if e.energy_per_lap else "--")
    per_lap_l = as_litres(e.energy_per_lap, ratio) if e.energy_per_lap else ""
    out.append(f"  Energy {tank}{'  ' + tank_sep + ' ' + tank_l if tank_l else ''}"
               f"   use {per_lap} %/lap"
               f"{'  = ' + per_lap_l + '/lap' if per_lap_l else ''}")
    if e.refuel_measured:
        rate_note = (f"{e.refuel_seconds_per_percent:.2f} s/%VE, baseline refined "
                     f"by {e.refuel_stops_seen} stop(s)")
    else:
        rate_note = f"{e.refuel_seconds_per_percent:.2f} s/%VE baseline"
    out.append(f"  At the stop {p.fuel_at_stop:.1f} %"
               f"{litres(p.fuel_at_stop)}"
               f"   stop {p.stop_time:.0f}s ({rate_note})")
    if r.pit_lane_text:
        out.append(f"  Pit lane {r.pit_lane_text}   (lost per stop: "
                   f"{p.pit_loss:.0f}s with the service)")
    out.append(f"  Your pace {laptime(e.my_pace)} (+/-{e.my_sigma:.1f}s)"
               f"   leader {laptime(e.leader_pace)} (+/-{e.leader_sigma:.1f}s)")
    out.append(f"  Stop on your {ordinal(p.laps_before_stop)} crossing"
               f"   energy lasts to your {ordinal(p.latest_possible_stop)}"
               f"   ({'last stop' if p.is_last_stop else 'another stop needed'})")
    ratio_txt = f"{ratio:.3f} ({e.ratio_source})" if ratio else "unknown"
    out.append(f"  Fuel ratio {ratio_txt}"
               + (f"   full tank {as_litres(100.0, ratio)}" if ratio else ""))
    out.append(f"  Leader {leader_stops_text(e)}"
               + ("   - the odds count one more as a coin flip"
                  if e.leader_stops_uncertain else ""))
    for w in r.warnings[:4]:
        out.append(f"  ! {w}")
    return "\n".join(out)


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"
