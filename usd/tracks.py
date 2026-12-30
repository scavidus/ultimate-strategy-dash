"""Per-track pit lane time, matched from the track name the game reports.

The time lost to a stop has two parts: the stationary service, which the
stop plan computes from the load, and the lane itself - slowing to the limit,
crawling its length, and getting back up to speed - which is a property of
the circuit. This is the second part.

The figures are built the way the owner's sheet builds them, from the lane
length at a 60 km/h limit plus a fixed deceleration and acceleration, so a
track only needs its lane length to be added. A caveat worth knowing: that
is the time SPENT in the lane, and a real loss against staying out is a few
seconds less, because the lane replaces a stretch of track that also takes
time to drive. Until a stop has been measured, this is the best available.

Track names are matched loosely: LMU's session field, the shared-memory
plugin and the sim all spell them differently, so an alias only has to
appear somewhere in the reported name.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

# Seconds to come down to the limit and to get back up to speed, either side
# of the crawl. The same at every track, in the sheet and here.
DECELERATION_S = 6.6
ACCELERATION_S = 8.8
PIT_LIMIT_KMH = 60.0

# Pit lane lengths in metres, keyed by a display name.
PIT_LANE_LENGTH_M: dict[str, float] = {
    "Sebring": 400,
    "Spa-Francorchamps": 350,
    "Le Mans": 600,
    "Imola": 350,
    "Sao Paulo": 400,
    "Fuji": 400,
    "Bahrain": 450,
    "Portimao": 350,
}

# What a stop costs in Le Mans Ultimate beside the fuelling, tyres and repair, in
# seconds: the lane and the crew together. Measured (25 Dec 2026): the median
# of human GT3 drivers' stops without tyres in 699 of the game's result files,
# line to line against their own laps, less 0.398 s per 1% taken on. By the name
# the game gives each layout: Spa and Spa Endurance are 28 s apart. Other
# classes lose more: `CLASS_LANE`. Not for RaceRoom: its lane at Imola cost 21 s.
# Fuji is left out: one race, 35 to 49 s.
LMU_STOP_LOSS: dict[str, float] = {
    "Circuit de la Sarthe": 30.1,                       # 683 stops
    # The same pits, without the chicanes. One stop there: 25.9 (30 Dec 2026).
    "Circuit de la Sarthe Mulsanne": 30.1,
    "Bahrain International Circuit": 28.6,              # 216
    "Autodromo Enzo e Dino Ferrari": 33.5,              # 205
    "Autodromo Nazionale Monza": 29.0,                  # 180
    "Circuit of the Americas": 24.4,                    # 137
    "Circuit de Spa-Francorchamps": 20.7,               # 108
    "Sebring International Raceway": 31.3,              # 87
    "Paul Ricard - ELMS": 25.5,                         # 86
    "Algarve International Circuit": 30.6,              # 66
    "Aut\u00f3dromo Jos\u00e9 Carlos Pace": 25.8,          # 65
    "Circuit de Spa-Francorchamps Endurance": 48.8,     # 57
    "Lusail International Circuit": 32.2,               # 39
    "Silverstone Grand Prix Circuit - ELMS": 23.2,      # 28
    "Daytona International Speedway Road Course": 40.2, # 20
    "Watkins Glen International": 27.2,                 # 17
    "Circuit de Barcelona": 27.1,                       # 10
    "Grand Prix of Long Beach": 39.4,                   # 9, one race
    "Bahrain Outer Circuit": 28.0,                      # 7, one race
    "Bahrain Endurance Circuit": 29.0,                  # 7, one race
    "WeatherTech Raceway Laguna Seca": 20.6,            # 6, one race
}

# Seconds a class loses on top of a GT3 at the same track: 1,004 stops of
# Hypercars, 918 of LMP2s.
CLASS_LANE: dict[str, float] = {"hyper": 2.0, "lmp2": 4.5}
# What new tyres lose on the road, beside changing them: against stops without,
# over the out-lap and the two laps after it (2,005 stops with four new, 2,907
# without; 25 Dec 2026). Two or one: about half (line to line, 396 stops).
COLD_TYRES, COLD_TYRES_HYPER = 5.0, 3.3
# The share of that on the out-lap, which a lane timed line to line has in it.
COLD_OUT_LAP = 2 / 3


def class_lane(car_class: str) -> float:
    name = (car_class or "").lower()
    return next((v for k, v in CLASS_LANE.items() if k in name), 0.0)


def cold_tyres(car_class: str, count: int = 4) -> float:
    """Seconds lost warming up `count` new tyres, in Le Mans Ultimate."""
    if count <= 0:
        return 0.0
    full = COLD_TYRES_HYPER if "hyper" in (car_class or "").lower() else COLD_TYRES
    return full if count > 2 else full / 2


# Fragments that identify each track, however the name is reported. Matched
# against a normalised (lower-case, letters and digits only) track name.
ALIASES: dict[str, tuple[str, ...]] = {
    "Sebring": ("sebring",),
    "Spa-Francorchamps": ("spa", "francorchamps"),
    "Le Mans": ("lemans", "sarthe"),
    "Imola": ("imola", "enzoedino", "dinoferrari"),
    "Sao Paulo": ("saopaulo", "interlagos", "carlospace"),
    "Fuji": ("fuji",),
    "Bahrain": ("bahrain", "sakhir"),
    "Portimao": ("portimao", "algarve"),
}


def normalise(name: str) -> str:
    """Lower-case letters and digits only, accents stripped: 'São Paulo' -> 'saopaulo'."""
    folded = unicodedata.normalize("NFKD", name or "")
    ascii_only = folded.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", ascii_only.lower())


def lane_seconds(length_m: float) -> float:
    """Time in the lane for a given length, the way the sheet works it out."""
    crawl = length_m / (PIT_LIMIT_KMH / 3.6)
    return DECELERATION_S + crawl + ACCELERATION_S


def net_lane_loss(length_m: float, lap_time: float,
                  track_length_m: float) -> float:
    """Time LOST against staying out - which is less than time in the lane.

    The lane replaces a stretch of circuit you would otherwise have driven,
    and driving it at racing speed is not free either, so only the
    difference is lost. At Spa that is about seven seconds of the 36.

    It matters in the direction that hurts: charging the full lane time puts
    every crossing after the stop later than it really falls, which makes
    the flag arrive before one of them, and hides a lap. Falls back to the
    full figure when the lap time or track length is not known - being over
    is safer than being under only for FUEL, so this is deliberately the
    conservative way round for the CLOCK.
    """
    spent = lane_seconds(length_m)
    if lap_time <= 0 or track_length_m <= 0:
        return spent
    on_track = length_m * lap_time / track_length_m
    return max(0.0, spent - on_track)


def lmu_stop_loss(track_name: str) -> Optional[float]:
    """The measured figure for this very layout in Le Mans Ultimate, or None."""
    key = normalise(track_name)
    return next((v for k, v in LMU_STOP_LOSS.items() if normalise(k) == key),
                None) if key else None


def match_track(track_name: str,
                extra: Optional[dict[str, float]] = None) -> Optional[str]:
    """The table entry this reported track name refers to, if any.

    `extra` is the user's own lengths from the config, keyed by any fragment
    of the name; it is searched first, so it can override the table too.
    Longest alias wins, so 'lemans' cannot be shadowed by a shorter one that
    happens to be inside a longer name.
    """
    key = normalise(track_name)
    if not key:
        return None
    candidates: list[tuple[int, str]] = []
    for name in (extra or {}):
        alias = normalise(name)
        if alias and alias in key:
            candidates.append((len(alias), name))
    if candidates:
        return max(candidates)[1]
    for name, aliases in ALIASES.items():
        for alias in aliases:
            alias = normalise(alias)
            if alias and alias in key:
                candidates.append((len(alias), name))
    return max(candidates)[1] if candidates else None


def pit_lane_loss(track_name: str,
                  extra: Optional[dict[str, float]] = None
                  ) -> Optional[tuple[float, str]]:
    """(seconds in the lane, matched name) for a reported track, or None.

    None means the track is not known and the caller should fall back to its
    configured figure - and say so, because a stop planned with the wrong
    lane time is exactly the kind of quiet error this app exists to avoid.
    """
    name = match_track(track_name, extra)
    if name is None:
        return None
    length = (extra or {}).get(name, PIT_LANE_LENGTH_M.get(name))
    if length is None or length <= 0:
        return None
    return lane_seconds(float(length)), name
