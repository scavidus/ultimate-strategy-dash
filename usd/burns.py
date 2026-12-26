"""What a lap costs you when you are not saving, per track and class.

A fuel save is measured from this (`strategy.lowest_burn`). `BURNS` is only
where it starts: The owner's own laps as TinyPedal had them, built in on 16 Dec
2026 by `tools/burns.py` so that TinyPedal is not needed. What this app
measures takes over: see `normal_burn`.

Every session is (rate, litres a lap, %VE a lap). Rate 2 is an online event at
double fuel use. The litres are the steadier of the two: at Long Beach the
same car burned 2.08 l a lap twice, at 3.25 %VE and at 2.13.
"""
from __future__ import annotations

import statistics
from typing import Iterable, Optional

# Fuel use an event may be set to, the likeliest first.
RATES = (1, 2, 3)

# Your own sessions there needed before the built-in figure is dropped. One
# may have been a race spent saving, which reads as a low normal burn.
OWN_SESSIONS = 3


# The energy and litre figures this close are the same kind of event.
SAME_EVENT = 0.06

# Your own laps this far under the built-in figure may have been spent saving
# (one lap a stint is 3%): they do not show that you normally burn less.
SAVING = 0.96


def off_a_step(own: Iterable[float], step: float) -> list[float]:
    """Without the burns that are a whole number of steps of a coarse reading.

    Until 8.18.3 an LMP2's lap was kept as 9 steps of 0.294 L, 2.647, for one
    of 2.58. At the start of a race that made a save look too dear (26 Dec
    2026). When there is nothing else they stay."""
    own = list(own)
    fine = [v for v in own if step <= 0
            or abs(v / step - round(v / step)) > 0.004]
    return fine or own


def fits(normal: float, live: float) -> bool:
    """Could someone who normally burns `normal` be burning `live` today?

    From a little over it, down to 23% less: the most the game's Save Target
    asks is 21%, at Le Mans, where a tank is eleven laps. Anything outside
    that is another kind of event, not another way of driving.
    """
    return live > 0 and live * 0.95 <= normal <= live * 1.3


def highest_usual(values: Iterable[float]) -> Optional[float]:
    """The highest of these sessions: in the others you may have been saving,
    and a save must not become what the next one is measured from. Not one
    that stands out on its own - rain, or a car in trouble."""
    values = list(values)
    if not values:
        return None
    usual = statistics.median(values)
    return max(v for v in values if v <= usual * 1.08)


def built_in(track: str, car_class: str, unit: str, live: float,
             litres_per_unit: Optional[float] = None) -> Optional[float]:
    """The built-in normal burn that goes with what you burn today.

    `litres_per_unit` is the measured fuel ratio of a car on virtual energy,
    which turns the table's litres into today's %VE.
    """
    rows = BURNS.get((track, car_class), ())

    def best(column: int, scale: float) -> Optional[float]:
        for rate in RATES:
            measured = [r[column] for r in rows if r[0] == rate and r[column]]
            # Never driven there at this rate: worked out from the normal one.
            values = measured or [r[column] * rate for r in rows
                                  if r[0] == 1 and r[column]]
            found = highest_usual(v * scale for v in values if fits(
                v * scale, live))
            if found:
                return found
        return None

    if unit == "L":
        return best(1, 1.0)
    if unit != "%VE":
        return None
    energy = best(2, 1.0)
    litres = best(1, 1.0 / litres_per_unit) if litres_per_unit else None
    # The litres only to tell one kind of event from another. Where the two
    # agree the energy is exact, and a ratio off by 0.01 is a whole lap of
    # saving: 3.05 became 3.08 at Watkins Glen, and +3 the game's +2.
    if energy and litres and abs(litres / energy - 1.0) < SAME_EVENT:
        return energy
    return litres or energy


def normal_burn(own: Iterable[float], base: Optional[float],
                live: float) -> tuple[float, str]:
    """(normal burn, "own" / "built in" / ""), 0.0 when nothing is known.

    `own` is what this app measured there in earlier sessions. The built-in
    figure stands in while there are none, and is weighed as one more session
    until there are enough. A session well under it was spent saving, and
    counts for neither: three of those would make the save the new norm. Today's burn lifts it at once, but cannot lower
    it: burning less may well be the saving itself.
    """
    mine = [v for v in own if fits(v, live)
            and not (base and v < base * SAVING)]
    values = mine + ([base] if base and len(mine) < OWN_SESSIONS else [])
    normal = highest_usual(values)
    if not normal:
        return 0.0, ""
    return max(normal, live), "own" if normal in mine else "built in"


def game_normal(game: float, live: float) -> float:
    """The game's expected burn as your normal one, where you have none of
    your own; 0.0 when it does not go with what you burn. It was 5% under a
    normal burn at Watkins Glen: near enough to count a save from."""
    return max(game, live) if game and fits(game, live) else 0.0


def expected_burn(own: Iterable[float], track: str, car_class: str, unit: str,
                  live: float = 0.0, game: float = 0.0) -> tuple[float, str]:
    """(what a lap here is likely to cost, "earlier" or "game"), before one
    has been measured; (0.0, "") when nobody knows.

    What you burnt yourself first, then the game's own expectation (`game`):
    that is for a normal driver, and you are known to be one. Except when it
    says the race is at another fuel rate than those laps were.

    `live` is the figure off part of a lap, if there is one: too rough to plan
    on (4.5 to 4.9 within a lap at Spa), good enough to tell a race at double
    fuel use. Without it the normal rate is taken.
    """
    column = {"L": 1, "%VE": 2}.get(unit)
    if column is None:
        return 0.0, ""

    def near(value: float, other: float) -> bool:
        # Wide: a part of a lap can read a quarter low, and another rate is at
        # least 1.5 times this one.
        return 0.7 * other <= value <= 1.45 * other

    rows = BURNS.get((track, car_class), ())

    def yours(like: float) -> float:
        base = None
        for rate in RATES if like else RATES[:1]:
            found = highest_usual(
                [r[column] for r in rows if r[0] == rate and r[column]]
                or [r[column] * rate for r in rows if r[0] == 1 and r[column]])
            if found and (not like or near(found, like)):
                base = found
                break
        against = like or base
        mine = [v for v in own if not against or near(v, against)]
        values = mine + ([base] if base and len(mine) < OWN_SESSIONS else [])
        return highest_usual(values) or 0.0

    if live:
        found = yours(live)
        if found:
            return found, "earlier"
        return (game, "game") if game and near(game, live) else (0.0, "")
    # The game's figure picks out the laps at today's fuel rate. With none of
    # those, it stands itself - if it is another rate, not just a bit off.
    found = yours(game) or yours(0.0)
    if found and not 1.6 * found <= game:
        return found, "earlier"
    return (game, "game") if game else (found, "earlier" if found else "")


# What the earlier burn counts for beside the laps measured so far, in laps:
# after one lap, two, and so on. Nothing from the sixth.
EARLIER_LAPS = (3.0, 3.0, 3.0, 2.0, 1.0)


def mixed_burn(measured: float, laps: int, earlier: float) -> float:
    """The first laps' burn, steadied with the one from earlier races.

    Tried on eleven logged races (17 Dec 2026): in the nine driven normally it
    halves the error in how far the tank goes over the first laps. In the two
    spent saving, the earlier burn was laps wrong. So it counts in full up to
    3% from what you burn now, and not at all from 5%. Only one lap is no
    evidence of anything: lap one has been 7% low and 4% high.
    """
    if not measured or not earlier or not 1 <= laps <= len(EARLIER_LAPS):
        return measured
    weight = EARLIER_LAPS[laps - 1]
    if laps > 1:
        off = abs(measured / earlier - 1.0)
        weight *= min(1.0, max(0.0, (0.05 - off) / 0.02))
    return (laps * measured + weight * earlier) / (laps + weight)


BURNS: dict = {
    ('Algarve International Circuit', 'GT3'): [
        (1, 3.22, 3.63),
        (1, 2.94, 3.47),
        (1, 2.96, 3.49),
        (1, 2.94, 3.46),
    ],
    ('Autodromo Enzo e Dino Ferrari', 'GT3'): [
        (1, 2.96, 3.57),
        (1, 3.3, 3.79),
    ],
    ('Autodromo Nazionale Monza', 'GT3'): [
        (2, 6.87, 8.23),
        (2, 6.98, 8.36),
        (2, 6.98, 8.35),
        (1, 3.64, 3.98),
    ],
    ('Autódromo José Carlos Pace', 'GT3'): [
        (1, 2.75, 3.06),
        (1, 2.78, 3.1),
        (1, 2.78, 3.1),
    ],
    ('Bahrain Endurance Circuit', 'GT3'): [
        (1, 3.89, 4.66),
    ],
    ('Bahrain International Circuit', 'GT3'): [
        (1, 3.26, 3.91),
        (1, 3.21, 3.85),
        (1, 3.42, 4.09),
        (1, 3.36, 4.06),
        (2, 7.18, 8.07),
        (2, 7.27, 8.16),
        (2, 7.34, 8.25),
        (1, 3.67, 4.02),
        (1, 3.38, 4.0),
    ],
    ('Bahrain Outer Circuit', 'GT3'): [
        (1, 1.84, 2.47),
        (1, 1.87, 2.53),
    ],
    ('COTA National Circuit', 'GT3'): [
        (1, 1.99, 2.83),
        (1, 1.95, 2.78),
    ],
    ('Circuit de Barcelona', 'GT3'): [
        (1, 2.82, 3.14),
        (1, 2.88, 3.2),
        (1, 2.87, 3.19),
    ],
    ('Circuit de Spa-Francorchamps', 'GT3'): [
        (1, 3.97, 4.77),
        (1, 3.94, 4.73),
        (1, 3.96, 4.75),
        (1, 3.89, 4.68),
        (1, 3.95, 4.74),
        (1, 3.97, 4.78),
        (1, 3.94, 4.67),
    ],
    ('Circuit de Spa-Francorchamps Endurance', 'GT3'): [
        (1, 3.8, 4.49),
        (1, 3.87, 4.56),
        (1, 3.92, 4.68),
    ],
    ('Circuit de Spa-Francorchamps Endurance', 'LMP2'): [
        (1, 3.48, 0.0),
        (1, 3.49, 0.0),
        (1, 3.47, 0.0),
        (1, 3.53, 0.0),
    ],
    ('Circuit de la Sarthe', 'GT3'): [
        (1, 8.09, 9.03),
        (1, 8.11, 8.93),
    ],
    ('Circuit of the Americas', 'GT3'): [
        (1, 3.14, 3.96),
    ],
    ('Daytona International Speedway Road Course', 'GT3'): [
        (1, 3.39, 3.44),
        (1, 3.43, 3.47),
        (1, 3.43, 3.47),
        (1, 3.35, 3.38),
    ],
    ('Fuji Speedway', 'GT3'): [
        (2, 5.16, 5.96),
        (2, 5.33, 6.2),
        (2, 5.36, 6.25),
        (1, 2.64, 3.09),
        (1, 2.49, 2.9),
        (1, 2.64, 3.08),
        (2, 5.14, 5.96),
    ],
    ('Fuji Speedway Classic', 'GT3'): [
        (1, 2.77, 3.29),
        (1, 2.84, 3.37),
        (1, 2.8, 3.33),
        (1, 2.78, 3.29),
    ],
    ('Grand Prix of Long Beach', 'GT3'): [
        (1, 2.09, 2.13),
        (1, 2.08, 3.25),
    ],
    ('Lusail International Circuit', 'GT3'): [
        (1, 3.15, 3.72),
        (1, 3.33, 3.9),
        (1, 3.35, 3.91),
        (1, 3.47, 4.04),
    ],
    ('Michelin Raceway Road Atlanta', 'GT3'): [
        (1, 2.37, 2.41),
    ],
    ('Monza Curva Grande Circuit', 'GT3'): [
        (1, 2.84, 3.99),
        (1, 2.81, 3.94),
        (1, 2.83, 3.98),
        (1, 2.83, 3.98),
        (1, 2.85, 3.96),
        (1, 2.83, 3.95),
    ],
    ('Paul Ricard - ELMS', 'GT3'): [
        (1, 3.3, 3.54),
        (1, 3.12, 3.3),
    ],
    ('Sebring International Raceway', 'GT3'): [
        (1, 3.72, 4.4),
        (1, 3.82, 4.52),
        (1, 3.8, 4.51),
    ],
    ('Silverstone Grand Prix Circuit - ELMS', 'GT3'): [
        (2, 7.84, 8.11),
        (1, 3.46, 3.68),
    ],
    ('Silverstone Grand Prix Circuit - ELMS', 'LMP3'): [
        (1, 2.78, 0.0),
    ],
    ('Silverstone International Circuit', 'GT3'): [
        (1, 1.87, 2.05),
        (1, 1.9, 2.09),
    ],
    ('Watkins Glen International', 'GT3'): [
        (1, 3.02, 3.05),
    ],
}
