"""Le Mans Ultimate's own REST API, served on localhost:6397.

LMU's in-game UI talks to this, and it is on by default.  The exact JSON key
names have moved between builds, so nothing here hardcodes a schema: fields
are looked up by a list of candidate names, and `usd discover` prints
whatever the game is actually serving so the mapping can be corrected.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Iterable, Optional

from ..config import capacity_for_class
from ..energy import RATIO_MAX, RATIO_MIN, VE_FULL
from ..estimator import limited_by_fuel
from ..model import (CarSnapshot, RaceSetup, Snapshot, ends_on_the_clock,
                     lap_limit)
from .base import SourceError, TelemetrySource
from .raceclock import RaceClock

DEFAULT_BASE = "http://127.0.0.1:6397"

# Endpoints seen across LMU builds, tried in order until one answers.
STANDINGS_PATHS = [
    "/rest/watch/standings",
    "/rest/watch/standings/live",
    "/rest/sessions/getStandings",
]
SESSION_PATHS = [
    "/rest/watch/sessionInfo",
    "/rest/sessions/getSessionInfo",
    "/rest/watch/trackInfo",
    "/rest/sessions/GetSessionState",
]
SWAGGER_PATHS = [
    "/swagger/v1/swagger.json",
    "/swagger/v1/swagger.yaml",
    "/swagger/index.html",
]
# Where the garage keeps the fuel ratio. Probed in order; the first that
# yields a plausible ratio wins.
GARAGE_PATHS = [
    "/rest/garage/UIScreen/RepairAndRefuel",
    "/rest/garage/UIScreen/FuelAndStrategy",
    "/rest/garage/getPlayerGarageData",
    "/rest/garage/UIScreen/Garage",
    "/rest/strategy/pitstop",
    "/rest/garage/PitMenu/receivePitMenu",
]
# The pit menu (MFD) as the game holds it: a list of rows, each
# {"name": "TIRES:", "currentSetting": 1, "settings": [{"text": "No Change"},
# {"text": "New Medium"}, ...]}. Only ever READ. Its write twin,
# /rest/garage/PitMenu/loadPitMenu, changes the menu, and this app never
# calls it - nor GETs it, as it once did while hunting for the fuel ratio.
PIT_MENU_PATH = "/rest/garage/PitMenu/receivePitMenu"
# How long the next stop's jobs take, in seconds, as the game works it out:
# {"damage": 113.4, "fuel": 5.2, "tires": 4.5, "ve": 5.0, "penalties": 0.0,
# "total": 120.0, ...}. Read-only. "damage" is 30 for a knock to the body and
# grows past 100 with bent suspension. With a penalty pending every service
# figure reads 0, because that stop is only the penalty.
PIT_ESTIMATE_PATH = "/rest/strategy/pitstop-estimate"
MAX_REPAIR_SECONDS = 3600.0
# What the game expects your car to use here, known before a metre is driven:
# {"expectedUsage": {"fuelConsumption": 3.4515, "virtualEnergyFractionPerLap":
# 0.03706, ...}, ...}. Found 17 Dec 2026 in the pits at Silverstone, beside
# 3.46 L and 3.68 %VE by the owner's own laps. Read-only.
USAGE_PATH = "/rest/garage/UIScreen/TireManagement"
# How long the last reading stands when the game stops answering.
KEEP_SECONDS = 15.0
TYRE_CORNERS = ("FL", "FR", "RL", "RR")
NO_CHANGE_TEXTS = {"nochange", "na", "none", ""}


def _row_choice(row: Any) -> Optional[str]:
    """The text of the choice a pit menu row is set to, or None."""
    if not isinstance(row, dict):
        return None
    settings = row.get("settings")
    current = row.get("currentSetting")
    if (not isinstance(settings, list) or isinstance(current, bool)
            or not isinstance(current, int) or not 0 <= current < len(settings)):
        return None
    choice = settings[current]
    text = choice.get("text") if isinstance(choice, dict) else choice
    return str(text) if text is not None else ""


def tyres_in_pit_menu(rows: Any) -> Optional[int]:
    """How many tyres the pit menu will change at the next stop, 0-4.

    Reads the per-corner rows ("FL TIRE:" ...) when there are any, and the
    all-round "TIRES:" row otherwise - all four or none. "No Change" is no
    change; any other choice is a new tyre. None when the payload is not a
    pit menu or has no tyre row, so the screen can say it was not read
    rather than that tyres stay on.
    """
    if not isinstance(rows, list):
        return None
    corners: dict = {}
    all_round: Optional[str] = None
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        name = _norm(row["name"].upper().replace("TYRE", "TIRE"))
        choice = _row_choice(row)
        if choice is None:
            continue
        for corner in TYRE_CORNERS:
            if name in (f"{corner.lower()}tire", f"{corner.lower()}tires"):
                corners[corner] = choice
        if name in ("tires", "tire"):
            all_round = choice
    if corners:
        return sum(_norm(c) not in NO_CHANGE_TEXTS for c in corners.values())
    if all_round is not None:
        return 0 if _norm(all_round) in NO_CHANGE_TEXTS else 4
    return None


def repair_in_pit_menu(rows: Any) -> Optional[str]:
    """What the pit menu's DAMAGE row is set to, or None if unreadable.

    The row holds only "N/A" on an undamaged car and "Do Not Repair" /
    "Repair Body" / "Repair All" on a damaged one. An unknown wording is
    None, never a guess.
    """
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            continue
        if _norm(row["name"]) != "damage":
            continue
        choice = _row_choice(row)
        if choice is None:
            return None
        text = _norm(choice)
        if text == "na":
            return "clean"
        if "not" in text:
            return "none"
        if "all" in text:
            return "all"
        return "body" if "body" in text else None
    return None


def parse_pit_estimate(data: Any) -> Optional[tuple[float, float]]:
    """(repair seconds, penalty seconds) from the stop estimate, or None."""
    if not isinstance(data, dict):
        return None
    out = []
    for key in ("damage", "penalties"):
        v = data.get(key, 0.0 if key == "penalties" else None)
        if (isinstance(v, bool) or not isinstance(v, (int, float))
                or not 0.0 <= v <= MAX_REPAIR_SECONDS):
            return None
        out.append(float(v))
    return out[0], out[1]


TANK_PATH = "/rest/garage/UIScreen/RepairAndRefuel"


def parse_tank(data: Any) -> float:
    """Litres the car's tank holds, by the game's refuelling page; 0.0 unknown."""
    info = data.get("fuelInfo") if isinstance(data, dict) else None
    litres = _num(info.get("maxFuel"), 0.0) if isinstance(info, dict) else 0.0
    return litres if 20.0 <= litres <= 250.0 else 0.0


def parse_expected_usage(data: Any) -> tuple[float, float]:
    """(%VE, litres) a lap as the game expects it; 0.0 for what it does not say."""
    usage = data.get("expectedUsage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return 0.0, 0.0

    def read(key: str, scale: float) -> float:
        v = usage.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return 0.0
        v = float(v) * scale
        return v if 0.3 <= v <= 60.0 else 0.0

    return read("virtualEnergyFractionPerLap", 100.0), read("fuelConsumption", 1.0)


def parse_tyres_left(data: Any) -> Optional[tuple]:
    """The tread left per tyre, FL FR RL RR, 1.0 is new; None if not served.

    `wearables.tires` on the page the expected use comes from.
    """
    worn = data.get("wearables") if isinstance(data, dict) else None
    row = worn.get("tires") if isinstance(worn, dict) else None
    if not isinstance(row, list) or len(row) != 4 or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool)
            and 0.0 <= v <= 1.0 for v in row) or not any(row):
        return None
    return tuple(float(v) for v in row)


# Key names the ratio has appeared under.
FUEL_RATIO_KEYS = [
    "fuelRatio", "fuel_ratio", "FUEL RATIO", "fuelratio",
    "fuelRatioValue", "VM_FUEL_RATIO", "virtualEnergyFuelRatio",
]


def _norm(key: str) -> str:
    return "".join(ch for ch in key.lower() if ch.isalnum())


# Words in a key or a menu item's name that mark it as about damage or its
# repair - what `discover` lists so a repair-time field can be found.
REPAIR_WORDS = ("repair", "damage", "dent", "detach", "broken", "bodywork",
                "aero", "suspension", "fix")


def find_repair_fields(obj: Any, path: str = "", _depth: int = 0) -> list:
    """Every (where, value) in a JSON tree whose key or name is about repairs.

    The app itself reads two: "damage" in the stop estimate and the pit
    menu's DAMAGE row. The rest are listed for a person to compare a damaged
    car against a clean one.
    """
    hits: list = []
    if _depth > 10:
        return hits
    if isinstance(obj, dict):
        name = obj.get("name") or obj.get("Name")
        if isinstance(name, str) and any(w in name.lower() for w in REPAIR_WORDS):
            hits.append((f"{path} (name={name!r})",
                         {k: v for k, v in obj.items()
                          if not isinstance(v, (dict, list))}))
        for key, value in obj.items():
            where = f"{path}.{key}" if path else str(key)
            if any(w in str(key).lower() for w in REPAIR_WORDS):
                hits.append((where, value if not isinstance(value, (dict, list))
                             else json.dumps(value, default=str)[:400]))
            hits.extend(find_repair_fields(value, where, _depth + 1))
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            hits.extend(find_repair_fields(value, f"{path}[{i}]", _depth + 1))
    return hits


def find_deep(obj: Any, candidates: Iterable[str], _depth: int = 0) -> Any:
    """Search a whole JSON tree for a key, however deeply it is buried.

    Garage payloads nest settings several levels down and the shape differs
    between builds, so a flat lookup is not enough.
    """
    if _depth > 8:
        return None
    if isinstance(obj, dict):
        hit = find_key(obj, candidates)
        if hit is not None:
            return hit
        # The rF2 pattern: {"name": "FUEL RATIO", "value"/"setting": ...}
        name = obj.get("name") or obj.get("Name")
        if isinstance(name, str) and _norm(name) in {_norm(c) for c in candidates}:
            for value_key in ("value", "stringValue", "setting", "currentSetting",
                              "selected", "text"):
                if value_key in obj:
                    return obj[value_key]
        for value in obj.values():
            hit = find_deep(value, candidates, _depth + 1)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for item in obj:
            hit = find_deep(item, candidates, _depth + 1)
            if hit is not None:
                return hit
    return None


def as_fuel_ratio(value: Any) -> Optional[float]:
    """Normalise whatever the garage reports into litres per 1% of VE.

    Seen as 0.83, as "0.83", and as 83 meaning the same thing.
    """
    if isinstance(value, str):
        cleaned = value.strip().replace(",", ".")
        cleaned = "".join(c for c in cleaned if c.isdigit() or c in ".-")
        if not cleaned:
            return None
        value = cleaned
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num <= 0:
        return None
    if 0.2 <= num <= 2.0:
        return num
    if 20.0 <= num <= 200.0:        # reported as litres for a full tank
        return num / 100.0
    return None


def find_key(obj: dict, candidates: Iterable[str], default: Any = None) -> Any:
    """First value whose key matches any candidate, ignoring case and spacing."""
    if not isinstance(obj, dict):
        return default
    normed = {_norm(k): v for k, v in obj.items()}
    for cand in candidates:
        if _norm(cand) in normed:
            return normed[_norm(cand)]
    return default


# Every car's lap times so far. Only read, and only until the green is known.
LAP_HISTORY_PATH = "/rest/watch/standings/history"


def practice_remaining(session: dict) -> Optional[float]:
    """Seconds left in a practice or qualifying session, or None.

    `endEventTime` is the length of the RACE in every session of the event.
    Read live at Watkins Glen (15 Dec 2026), 2452.8 s into a one-hour
    practice: endEventTime 5400, maxTime 3600, timeRemainingInGamePhase
    1153.2. The dash said 34 laps where 17 were left. A race is timed on
    endEventTime too, but from the green flag: see `raceclock`.
    """
    length = _num(find_key(session, ("maxTime",)))
    left = find_key(session, ("timeRemainingInGamePhase",))
    phase = find_key(session, ("gamePhase",))
    # Phase 5 is green. In any other the countdown is for something else.
    if left is not None and _num(phase, -1.0) == 5.0:
        left = _num(left, -1.0)
        if left >= 0.0 and (length <= 0.0 or left <= length + 60.0):
            return left
    now = find_key(session, LmuRestSource.SESSION_FIELDS["elapsed"])
    if length > 0.0 and now is not None:
        return max(0.0, _num(find_key(session, ("startEventTime",)))
                   + length - _num(now))
    return None


def _num(value: Any, default: float = 0.0) -> float:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return default
    return f if f == f else default   # reject NaN


def share(value: Any) -> Optional[float]:
    """A figure from 0 to 1, or None for anything else."""
    val = _num(value, -1.0)
    return val if 0.0 <= val <= 1.0 else None


class PercentScale:
    """Works out once whether a field is a 0-1 fraction or a 0-100 percentage.

    Deciding per reading is not safe: a raw 1.0 is a full tank on one build and
    1% of energy - nearly empty - on another, and guessing wrong at the last
    stop is exactly the mistake this app exists to prevent.  So the scale is
    latched the first time a value above 1.0 proves it is a percentage, and
    everything before that is read as a fraction (which a full tank is).
    """

    def __init__(self) -> None:
        self.is_percent = False

    def __call__(self, value: Any) -> Optional[float]:
        val = _num(value, -1.0)
        if val < 0 or val > 100.0:
            return None
        if val > 1.0:
            self.is_percent = True
        return val if self.is_percent else val * 100.0


def interpret_fuel(raw: Any, ve: Optional[float] = None,
                   tank_capacity: float = 0.0) -> tuple[Optional[float], str]:
    """Turn whatever the API calls "fuel" into litres.

    Builds report this as litres, as a 0-1 fraction of the tank, or as a
    percentage, under key names that do not reliably say which. Virtual energy
    settles it: if the value really is litres, dividing by VE gives a sane fuel
    ratio, and if it is a fraction it gives something absurd.

    Returns (litres, how) where `how` is one of "litres", "fraction",
    "percent" or "unknown".
    """
    val = _num(raw, -1.0)
    if raw is None or val < 0:
        return None, "unknown"

    if ve is not None and ve > 5.0:
        # Best evidence: the tank size says what litres SHOULD be at this VE.
        if tank_capacity > 0:
            expected = ve * tank_capacity / VE_FULL
            if expected > 0 and abs(val - expected) / expected <= 0.25:
                return val, "litres"
        # A fraction of the tank cannot exceed 1.
        if val <= 1.0 and tank_capacity > 0:
            return val * tank_capacity, "fraction"
        # Otherwise: does reading it as litres imply a believable ratio?
        if RATIO_MIN <= val / ve <= RATIO_MAX:
            return val, "litres"
        # Last resort. Rare, and where a percentage and litres would give
        # nearly the same answer anyway, litres above has already won.
        if val <= 100.0 and tank_capacity > 0:
            return val / VE_FULL * tank_capacity, "percent"
        return None, "unknown"

    # No VE to check against: a value above 1 cannot be a fraction.
    if val > 1.0:
        if val <= 250.0:
            return val, "litres"
        return None, "unknown"
    if tank_capacity > 0:
        return val * tank_capacity, "fraction"
    return None, "unknown"


RETIRED = ("FSTAT_DNF", "FSTAT_DQ")


def _finished(value: Any) -> bool:
    """"FSTAT_FINISHED", against "FSTAT_NONE" while running.

    `_truthy` knew none of these words, so no car ever finished. Nor is a car
    that is out of the race one that finished: a leader who retired in the last
    minutes was taken for the flag (27 Dec 2026)."""
    if isinstance(value, str) and value.strip().upper().startswith("FSTAT"):
        return value.strip().upper() == "FSTAT_FINISHED"
    return _truthy(value)


def _retired(value: Any) -> bool:
    """"FSTAT_DNF" and "FSTAT_DQ"."""
    return isinstance(value, str) and value.strip().upper() in RETIRED


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value > 0
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "in", "pit", "pitting"}
    return False


class LmuRestSource(TelemetrySource):
    name = "rest"

    # Candidate key names per field, CONFIRMED NAME FIRST. Every one of these
    # was matched against a real Spa session (see `Verification status` in
    # CLAUDE.md), so the leading name is what this build actually serves and
    # the rest are fallbacks for builds that differ. Order matters: find_key
    # takes the first that matches, so a confirmed name must lead.
    FIELDS = {
        "position":   ["position", "place", "rank", "overallPosition", "pos"],
        "driver":     ["driverName", "driver", "name", "fullName"],
        "vehicle":    ["vehicleName", "carName", "vehicle", "carNumber"],
        "car_class":  ["carClass", "vehicleClass", "class", "carType"],
        "laps":       ["lapsCompleted", "totalLaps", "laps", "lapCount", "lap"],
        "lap_dist":   ["lapDistance", "distanceIntoLap", "lapDist", "trackDistance"],
        "time_lap":   ["timeIntoLap", "currentLapTime", "lapTime"],
        "last_lap":   ["lastLapTime", "last", "lastLap"],
        "best_lap":   ["bestLapTime", "best", "bestLap"],
        "in_pits":    ["pitting", "inPits", "inPitLane", "isInPit", "pitState"],
        "is_player":  ["player", "isPlayer", "isLocalPlayer", "focus"],
        "slot":       ["slotID", "slotId", "id", "carId", "vehicleId"],
        "fuel_frac":  ["fuelFraction", "fuel", "fuelLevel", "fuelPercent"],
        # Virtual energy is the number that matters for an LMGT3 stint, and
        # it is served for EVERY car - which is how the leader's remaining
        # stops are measured rather than guessed. `veFraction` is a genuinely
        # separate field from `fuelFraction`: across one grid the two differ
        # by a factor of 1.06 to 1.27, per car.
        "energy":     ["veFraction", "virtualEnergy", "virtualEnergyFraction",
                       "energyLevel", "nrg", "ve"],
        "finished":   ["finishStatus", "hasFinished", "finished"],
        # Stops the game says this car has completed, and its own guess at a
        # lap time. Both confirmed served; both only used where they beat
        # what we can measure ourselves.
        "stops":      ["pitstops", "pitStops", "numPitstops", "pitStopCount"],
        "est_lap":    ["estimatedLapTime", "estLapTime", "estimatedLap"],
    }
    SESSION_FIELDS = {
        "elapsed":    ["currentEventTime", "currentET", "eventTime",
                       "sessionElapsed", "sessionTime", "elapsedTime",
                       "currentTime", "raceTime"],
        "end":        ["endEventTime", "endET", "sessionEndTime", "eventEndTime",
                       "sessionLength", "maximumTime", "sessionDuration",
                       "raceLength"],
        # NOT served by this build - none of these match, and the clock is
        # derived from `end - elapsed` instead (see `read`). Left in place for
        # builds that do serve one, but do not assume it exists.
        "remaining":  ["timeRemaining", "sessionTimeRemaining", "remainingTime",
                       "timeLeft", "sessionTimeLeft", "eventTimeRemaining"],
        "track_len":  ["lapDistance", "trackLength", "lapDist"],
        "track_name": ["trackName", "track", "circuitName"],
        "max_laps":   ["maximumLaps", "maxLaps", "raceLaps"],
        "session":    ["session", "sessionType", "sessionName"],
    }

    def __init__(self, base: str = DEFAULT_BASE, timeout: float = 1.5,
                 tank_capacity: float = 0.0,
                 tank_capacities: Optional[dict] = None,
                 field_overrides: Optional[dict] = None) -> None:
        # The game listens on 127.0.0.1 only. Windows tries "localhost" on IPv6
        # first and waits for it: 1.5 s on EVERY request, so the dash moved
        # once in six seconds and not four times in one (the owner, 16 Dec 2026).
        self.base = base.rstrip("/").replace("://localhost", "://127.0.0.1", 1)
        self.timeout = timeout
        self.tank_capacity = tank_capacity
        self.tank_capacities = dict(tank_capacities or {})
        self.capacity_from = "config"
        # The ratio is always read from the car - never configured.
        self.detected_ratio: Optional[float] = None
        self._ratio_path: Optional[str] = None
        self._ratio_at = 0.0
        self._ratio_backoff = 5.0
        self._ratio_car: Optional[tuple] = None     # (class, car) it is of
        self.pit_menu_tyres: Optional[int] = None
        self.tyres_left: Optional[tuple] = None
        self._tyres_left_at = -1e9
        self._menu_at = -1e9
        self._menu_ok_at = -1e9
        self._menu_backoff = 3.0
        self.repair_choice: Optional[str] = None
        self.repair_seconds: Optional[float] = None
        self._repair_at = -1e9          # last asked
        self._repair_ok_at = -1e9       # last answered
        self._repair_backoff = 2.0
        self.expected_usage = (0.0, 0.0)
        self._usage_at = -1e9
        self._tank: tuple[Any, float] = (None, 0.0)     # (car, litres)
        self._tank_at = -1e9
        self.setup: Optional[RaceSetup] = None      # by the last `read`
        self._had_clock = False
        self._side: Optional[threading.Thread] = None
        # Which page answered slowest since the race log last asked, and how
        # slow: for finding what holds the dash up.
        self.slowest: tuple[float, str] = (0.0, "")
        self._ve_scale = PercentScale()
        self._fuel_reading = "unknown"   # how the fuel field was interpreted
        self.session_keys: list = []
        self.clock_fields: dict = {}
        self.standings_path: Optional[str] = None
        self.session_path: Optional[str] = None
        self.race_clock = RaceClock()
        if field_overrides:
            # This reader's own: added to the class's, the names came once
            # more with every reader made, one every 5 s on the backup source.
            self.FIELDS = {k: list(v) for k, v in self.FIELDS.items()}
            self.SESSION_FIELDS = {k: list(v)
                                   for k, v in self.SESSION_FIELDS.items()}
            for key, names in field_overrides.items():
                if key in self.FIELDS:
                    self.FIELDS[key] = list(names) + self.FIELDS[key]
                elif key in self.SESSION_FIELDS:
                    self.SESSION_FIELDS[key] = list(names) + self.SESSION_FIELDS[key]

    # -- plumbing ----------------------------------------------------------

    def get(self, path: str) -> Any:
        url = self.base + path
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        asked = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
        finally:
            took = time.monotonic() - asked
            if took > self.slowest[0]:
                self.slowest = (took, path)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw

    def _first_working(self, paths: list[str]) -> Optional[str]:
        for path in paths:
            try:
                data = self.get(path)
            except (urllib.error.URLError, OSError, TimeoutError):
                continue
            if data not in (None, "", [], {}):
                return path
        return None

    def alive(self) -> tuple[bool, str]:
        """Is something answering on this port?

        An HTTP error is still an answer: LMU serves nothing at "/" and returns
        404 there, which says the server is up, not that it is missing. Only a
        refused connection or a timeout means nothing is listening.
        """
        for path in ["/"] + SWAGGER_PATHS + STANDINGS_PATHS:
            try:
                self.get(path)
                return True, f"responded at {path}"
            except urllib.error.HTTPError as exc:
                # The error *is* the response: it holds the body, and the
                # socket behind it, until something closes it. We only want
                # the status, so let go of it here rather than at the next
                # collection.
                exc.close()
                return True, f"HTTP {exc.code} at {path} - the server is up"
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                last = str(exc)
        return False, last

    def open(self) -> None:
        ok, detail = self.alive()
        if not ok:
            raise SourceError(
                f"no LMU REST API at {self.base} - is the game running? ({detail})"
            )
        self.standings_path = self._first_working(STANDINGS_PATHS)
        self.session_path = self._first_working(SESSION_PATHS)
        if not self.standings_path:
            raise SourceError(
                "the game is up but shows no session yet - on the backup "
                "source, still looking"
            )

    # -- parsing -----------------------------------------------------------

    def _rows(self, data: Any) -> list[dict]:
        """Standings come back either as a bare list or wrapped in an object."""
        if isinstance(data, list):
            return [r for r in data if isinstance(r, dict)]
        if isinstance(data, dict):
            for value in data.values():
                if isinstance(value, list) and value and isinstance(value[0], dict):
                    return value
        return []

    def _car(self, row: dict, index: int, track_length: float) -> CarSnapshot:
        f = self.FIELDS
        laps = int(_num(find_key(row, f["laps"]), 0))
        dist = _num(find_key(row, f["lap_dist"]), 0.0)

        # Distance round the lap first: it is geometry, it cannot saturate,
        # and it is the same answer whether the lap is quick or slow. Time
        # into the lap over the LAST lap time - which this used to prefer -
        # reads 1.0 for the whole of any lap slower than the one before it,
        # and reported the race leader as being at the line with fifteen
        # seconds still to run. The estimator does better again, dividing
        # `time_into_lap` by the car's median pace rather than one lap.
        fraction = None
        t_lap = _num(find_key(row, f["time_lap"]), -1.0)
        last = _num(find_key(row, f["last_lap"]), -1.0)
        if track_length > 0 and dist >= 0:
            fraction = min(max(dist / track_length, 0.0), 1.0)
        elif t_lap >= 0 and last > 0:
            fraction = min(max(t_lap / last, 0.0), 1.0)
        pit_raw = find_key(row, f["in_pits"])
        # Every car's energy, not just ours: what the leader has in the tank
        # is what says whether they have to stop again. Scaled by the same
        # latch as our own, so a build reporting fractions and one reporting
        # percentages both come out as percent.
        #
        # An LMP2 or LMP3 has no virtual energy, and reads 0 where a Hypercar
        # reads 0.87. Its fuel against its own tank answers the same question
        # - how much of a stint is left - so that stands in, and a leader in
        # one of those classes is not read as running on empty.
        raw_energy = find_key(row, f["energy"])
        energy_pct = self._ve_scale(raw_energy) if raw_energy is not None else None
        if energy_pct is None or energy_pct <= 0.5:
            tank = _num(find_key(row, f["fuel_frac"]), -1.0)
            if 0.0 < tank <= 1.0:
                energy_pct = tank * 100.0
            elif 1.0 < tank <= 100.0:
                energy_pct = tank
        return CarSnapshot(
            slot_id=int(_num(find_key(row, f["slot"], index), index)),
            driver=str(find_key(row, f["driver"], "") or ""),
            vehicle=str(find_key(row, f["vehicle"], "") or ""),
            car_class=str(find_key(row, f["car_class"], "") or ""),
            place_overall=int(_num(find_key(row, f["position"]), index + 1)),
            is_player=_truthy(find_key(row, f["is_player"])),
            laps_completed=laps,
            lap_distance=_num(dist),
            last_lap_time=_num(find_key(row, f["last_lap"]), -1.0),
            best_lap_time=_num(find_key(row, f["best_lap"]), -1.0),
            in_pits=_truthy(pit_raw),
            pit_state=int(_num(pit_raw, 0)) if isinstance(pit_raw, (int, float)) else 0,
            finished=_finished(find_key(row, f["finished"])),
            retired=_retired(find_key(row, f["finished"])),
            lap_fraction_direct=fraction,
            time_into_lap=t_lap,
            lap_start_et=_num(find_key(row, ("lapStartET",)), -1.0),
            energy_pct=energy_pct,
            stops_completed=int(_num(find_key(row, f["stops"], -1), -1)),
            estimated_lap_time=_num(find_key(row, f["est_lap"]), -1.0),
        )

    def capacity_for(self, car_class: str) -> tuple[float, str]:
        """(litres, where it came from) when the game does not say it itself:
        one figure is one car, so a class that matches wins over the single
        fallback."""
        return capacity_for_class(car_class, self.tank_capacities,
                                  self.tank_capacity)

    def tank_of(self, me: CarSnapshot) -> float:
        """Litres in this car's full tank as the game gives them, or 0.0.

        Two cars called LMP2 do not hold the same: 63 L was read at Monza in
        September 2026 and 75 L at Watkins Glen in December. Taken for 63 every
        fill in litres was a sixth short. Waited for once a car, because the
        litres of a whole race rest on it; after that asked every 10 s until
        it answers, and until the first lap is done, never later: a tank does
        not change size.
        """
        car = (me.slot_id, me.car_class, me.vehicle)
        now = time.monotonic()
        if car != self._tank[0]:
            self._tank, self._tank_at = (car, 0.0), -1e9
        known = self._tank[1]
        if now - self._tank_at < 10.0 or (known and me.laps_completed > 0):
            return known
        self._tank_at = now
        try:
            self._tank = (car, parse_tank(self.get(TANK_PATH)) or known)
        except urllib.error.HTTPError as exc:
            exc.close()
        except Exception:
            pass
        return self._tank[1]

    def _setup(self, snap: Snapshot, session: dict) -> Optional[RaceSetup]:
        """The race about to start, while you have not pressed Drive: the
        clock stands at nought and the fuel can still be changed."""
        me = snap.player
        if (me is None or not snap.session_type.upper().startswith("RACE")
                or snap.max_laps or snap.session_elapsed > 0
                or snap.session_end_time <= 0 or me.laps_completed
                or session.get("inRealtime") is not False):
            return None
        litres = limited_by_fuel(me.car_class, snap.virtual_energy,
                                 me.energy_pct or 0.0)
        capacity = snap.fuel_capacity if litres else VE_FULL
        if capacity <= 0:
            return None
        return RaceSetup(
            track_name=snap.track_name, car_class=me.car_class,
            duration=snap.session_end_time, capacity=capacity,
            fuel=snap.fuel if litres else snap.virtual_energy or 0.0,
            expected_fuel=snap.expected_fuel if litres else snap.expected_energy,
            unit="L" if litres else "%VE",
            game_pace=max(0.0, me.estimated_lap_time),
            classes=tuple(sorted({c.car_class for c in snap.cars})))

    # Seconds a reading waits for the garage pages. They answer in hundredths,
    # or they hold up the clock and the levels: those must not wait for them.
    SIDE_WAIT = 0.15

    def _refresh_side_pages(self, in_pits: bool) -> None:
        """The fuel ratio, the pit menu and the repair, off to the side.

        At Spa (16 Dec 2026) every third reading came a second and a half
        late, the time-out of one request, and the car left its box in such
        a gap. A page that is slow now only makes its own figure late.
        """
        if self._side is not None and self._side.is_alive():
            return

        def look() -> None:
            self.refresh_fuel_ratio(time.monotonic(), in_pits=in_pits)
            self.refresh_pit_menu(time.monotonic(), in_pits=in_pits)
            self.refresh_repair(time.monotonic(), in_pits=in_pits)
            self.refresh_usage(time.monotonic())

        self._side = threading.Thread(target=look, daemon=True)
        self._side.start()
        self._side.join(self.SIDE_WAIT)

    def refresh_usage(self, now: float) -> tuple[float, float]:
        """What the game expects a lap to use, and the tread left, asked every
        10 s. A page that does not answer leaves the last figure (the tread for
        a minute only: it goes on); one without it clears it."""
        if now - self._usage_at < 10.0:
            return self.expected_usage
        self._usage_at = now
        try:
            page = self.get(USAGE_PATH)
            self.expected_usage = parse_expected_usage(page)
            self.tyres_left, self._tyres_left_at = parse_tyres_left(page), now
        except urllib.error.HTTPError as exc:
            exc.close()
        except Exception:
            pass
        if now - self._tyres_left_at > 60.0:
            self.tyres_left = None
        return self.expected_usage

    def refresh_pit_menu(self, now: float, in_pits: bool = False) -> Optional[int]:
        """The tyres the pit menu will change, re-read every few seconds.

        Every 2 s in the pits, where it is changed, and 5 s elsewhere. A
        menu that cannot be read is asked less and less often, up to once a
        minute, and reads as None. One missed answer does not drop the tyres
        from the plan: the last reading stands for a quarter of a minute.
        """
        interval = 2.0 if in_pits else 5.0
        if self.pit_menu_tyres is None:
            interval = max(interval, self._menu_backoff)
        if now - self._menu_at < interval:
            return self.pit_menu_tyres
        self._menu_at = now
        rows = None
        try:
            rows = self.get(PIT_MENU_PATH)
        except urllib.error.HTTPError as exc:
            exc.close()
        except Exception:
            pass
        found = tyres_in_pit_menu(rows)
        if found is None:
            if now - self._menu_ok_at <= KEEP_SECONDS:
                return self.pit_menu_tyres
            self._menu_backoff = min(self._menu_backoff * 2, 60.0)
        else:
            self._menu_ok_at = now
            self._menu_backoff = 3.0
        self.repair_choice = repair_in_pit_menu(rows)
        self.pit_menu_tyres = found
        return found

    def refresh_repair(self, now: float, in_pits: bool = False) -> Optional[float]:
        """Seconds the game says the damage takes to repair; None if unknown.

        Asked every 2 s, every second in the pits, and less and less often
        while it does not answer. One missed answer does not drop a repair
        from the plan: the last figure stands for a quarter of a minute. Nor
        does a pending penalty, which zeroes every service figure although
        the damage is still there.
        """
        interval = 1.0 if in_pits else 2.0
        if self.repair_seconds is None:
            interval = max(interval, self._repair_backoff)
        if now - self._repair_at < interval:
            return self.repair_seconds
        self._repair_at = now
        found = None
        try:
            found = parse_pit_estimate(self.get(PIT_ESTIMATE_PATH))
        except urllib.error.HTTPError as exc:
            exc.close()
        except Exception:
            pass
        if found is None:
            if now - self._repair_ok_at > KEEP_SECONDS:
                self.repair_seconds = None
                self._repair_backoff = min(self._repair_backoff * 2, 60.0)
            return self.repair_seconds
        self._repair_ok_at = now
        self._repair_backoff = 2.0
        damage, penalties = found
        if damage > 0 or penalties <= 0:
            self.repair_seconds = damage
        return self.repair_seconds

    def _ratio_of(self, me: Optional[CarSnapshot]) -> None:
        """Another car: its ratio is asked for at once.

        An LMP2 has none, so the asking slows to once in two minutes. In a GT3
        straight after one the tank read 0 L for that long (30 Dec 2026).
        """
        car = (me.car_class, me.vehicle) if me is not None else None
        if car is None or car == self._ratio_car:
            return
        if self._ratio_car is not None:
            self.detected_ratio, self._ratio_path = None, None
            self._ratio_at, self._ratio_backoff = -1e9, 5.0
        self._ratio_car = car

    def refresh_fuel_ratio(self, now: float,
                           in_pits: bool = False) -> Optional[float]:
        """Ask the car what Fuel Ratio it is set to.

        Polled rather than cached forever, because it can be changed during a
        race - and checked much more often while the car is in the pits, which
        is where it would be changed. The endpoint that worked is remembered;
        if none answer, it backs off rather than hammering the game.
        """
        if self._ratio_path is not None:
            interval = 2.0 if in_pits else 10.0
            if now - self._ratio_at < interval:
                return self.detected_ratio
            self._ratio_at = now
            try:
                found = as_fuel_ratio(
                    find_deep(self.get(self._ratio_path), FUEL_RATIO_KEYS))
            except Exception:
                found = None
            if found:
                self.detected_ratio = found
            return self.detected_ratio

        if now - self._ratio_at < self._ratio_backoff:
            return self.detected_ratio
        self._ratio_at = now
        for path in GARAGE_PATHS:
            try:
                found = as_fuel_ratio(find_deep(self.get(path), FUEL_RATIO_KEYS))
            except Exception:
                continue
            if found:
                self._ratio_path = path
                self.detected_ratio = found
                self._ratio_backoff = 5.0
                return found
        # Nothing offered one; try again later, less often each time.
        self._ratio_backoff = min(self._ratio_backoff * 2.0, 120.0)
        return self.detected_ratio

    def read(self) -> Optional[Snapshot]:
        if not self.standings_path:
            raise SourceError("source not opened")
        self.setup = None
        standings = self.get(self.standings_path)
        session: dict = {}
        if self.session_path:
            try:
                got = self.get(self.session_path)
                if isinstance(got, dict):
                    session = got
            except (urllib.error.URLError, OSError, TimeoutError):
                session = {}

        sf = self.SESSION_FIELDS
        if (self.session_path and find_key(session, sf["elapsed"]) is None
                and self._had_clock and self._rows(standings)):
            # Cars but no clock: an answer missed. Planned on, it was a race
            # with no time left in a new session - NO STOP, flag on lap 15 of
            # 28 (Spa, 16 Dec 2026). The last reading stands instead.
            return None
        track_length = _num(find_key(session, sf["track_len"]), 0.0)
        raw_elapsed = find_key(session, sf["elapsed"])
        raw_end = find_key(session, sf["end"])
        raw_remaining = find_key(session, sf["remaining"])
        elapsed = _num(raw_elapsed, 0.0)
        self._had_clock = raw_elapsed is not None
        end = _num(raw_end, 0.0)
        if raw_remaining is not None:
            remaining = _num(raw_remaining, 0.0)
        elif raw_elapsed is not None and raw_end is not None:
            remaining = max(0.0, end - elapsed)
        else:
            # Do NOT treat a missing elapsed time as zero: that reports the
            # full race length as remaining and doubles every lap count.
            remaining = 0.0
        clock_from = ""
        if ends_on_the_clock(find_key(session, sf["session"], "")):
            own = practice_remaining(session)
            if own is not None:
                remaining, end = own, elapsed + own
        self.session_keys = sorted(session.keys()) if isinstance(session, dict) else []
        self.clock_fields = {
            "elapsed": raw_elapsed is not None,
            "end": raw_end is not None,
            "remaining": raw_remaining is not None,
        }

        rows = self._rows(standings)
        cars = [self._car(r, i, track_length) for i, r in enumerate(rows)]
        if (raw_remaining is None and raw_elapsed is not None and end > 0
                and not ends_on_the_clock(find_key(session, sf["session"], ""))):
            phase = find_key(session, ("gamePhase",))
            left = find_key(session, ("timeRemainingInGamePhase",))
            remaining, clock_from = self.race_clock.remaining(
                elapsed, end, None if phase is None else int(_num(phase, -1.0)),
                None if left is None else _num(left, -1.0),
                str(find_key(session, sf["track_name"], "") or ""),
                cars, lambda: self.get(LAP_HISTORY_PATH))

        # The ratio may be sitting in what we already fetched; that is free.
        # Otherwise ask the car - more eagerly while it is in the pits, since
        # that is when the ratio would be changed.
        mine = next((i for i, c in enumerate(cars) if c.is_player), None)
        me = cars[mine] if mine is not None else None
        my_row = rows[mine] if mine is not None else {}
        in_pits = bool(me and me.in_pits)
        self._ratio_of(me)
        for payload in (session, standings):
            found = as_fuel_ratio(find_deep(payload, FUEL_RATIO_KEYS))
            if found:
                self.detected_ratio = found
                break
        self._refresh_side_pages(in_pits)
        ratio = self.detected_ratio
        menu_tyres = self.pit_menu_tyres
        repair = self.repair_seconds

        # Fuel and energy. Builds differ on whether these come back as a
        # fraction (0-1) or a percentage (0-100), so both are normalised.
        fuel = 0.0
        fuel_reported = False
        energy: Optional[float] = None
        capacity, self.capacity_from = self.capacity_for(
            me.car_class if me is not None else "")
        if me is not None and limited_by_fuel(
                me.car_class, None if find_key(my_row,
                                               self.FIELDS["energy"]) is None
                else 0.0, 0.0):
            served = self.tank_of(me)
            if served:
                capacity, self.capacity_from = served, "car"
        if me is not None:
            row = my_row

            raw_ve = find_key(row, self.FIELDS["energy"])
            if raw_ve is not None:
                energy = self._ve_scale(raw_ve)

            raw = find_key(row, self.FIELDS["fuel_frac"])
            litres, how = interpret_fuel(raw, energy, capacity)
            if litres is not None:
                fuel, fuel_reported = litres, True
                self._fuel_reading = how
            elif energy is not None and ratio:
                # Nothing usable reported: fall back on VE and the ratio, and
                # remember that this figure is derived, not measured.
                fuel, fuel_reported = energy * ratio, False

        snap = Snapshot(
            session_elapsed=elapsed,
            session_end_time=end,
            session_time_remaining=max(0.0, remaining),
            clock_from=clock_from,
            clock_raw={k: session[k] for k in (
                "gamePhase", "timeRemainingInGamePhase", "startEventTime",
                "maxTime") if k in session},
            max_laps=lap_limit(find_key(session, sf["max_laps"])),
            track_name=str(find_key(session, sf["track_name"], "") or ""),
            track_length=track_length,
            session_type=str(find_key(session, sf["session"], "") or ""),
            fuel=fuel,
            fuel_capacity=capacity,
            fuel_capacity_from=self.capacity_from,
            virtual_energy=energy,
            fuel_is_reported=fuel_reported,
            fuel_ratio=ratio,
            pit_menu_tyres=menu_tyres,
            tyres_left=self.tyres_left,
            repair_seconds=repair,
            repair_choice=self.repair_choice,
            expected_energy=self.expected_usage[0],
            expected_fuel=self.expected_usage[1],
            wetness=share(session.get("averagePathWetness")),
            raining=share(session.get("raining")),
            cars=cars,
            source="rest",
        )
        self.setup = self._setup(snap, session)
        return snap

    def validate(self) -> tuple[bool, list[str]]:
        """Check this build actually serves what the strategy needs.

        Being reachable is not the same as being useful: a build that never
        reports energy or fuel is no good to us however cleanly it answers.
        An empty field, though, just means no session is running yet - that is
        not a reason to reject the source.
        """
        problems: list[str] = []
        try:
            snap = self.read()
        except Exception as exc:
            return False, [f"could not read standings: {exc}"]
        if snap is None:
            return False, ["no data"]
        if not snap.cars:
            return True, []          # not in a session yet; nothing to judge
        if snap.player is None:
            problems.append("no car flagged as the player")
        if snap.virtual_energy is None and snap.fuel <= 0:
            problems.append(
                "reports neither virtual energy nor fuel for your car"
            )
        me = snap.player
        if me is not None and not me.has_position(snap.track_length):
            problems.append("no lap position: neither track length nor lap time")
        if not (self.clock_fields.get("remaining")
                or (self.clock_fields.get("elapsed") and self.clock_fields.get("end"))):
            problems.append(
                "could not read the race clock - session fields seen: "
                + ", ".join(self.session_keys[:20])
            )
        return not problems, problems

    def describe(self) -> str:
        return f"LMU REST API at {self.base} ({self.standings_path})"

    # -- discovery ---------------------------------------------------------

    def discover(self) -> dict:
        """Everything we can learn about this build's API, for diagnosis."""
        out: dict = {"base": self.base, "endpoints": {}}
        alive, detail = self.alive()
        out["reachable"] = alive
        out["reachable_detail"] = detail
        if not alive:
            out["hint"] = ("Nothing is listening. Start LMU and get into a "
                           "session, then run this again.")
            return out

        # The endpoint list is the single most useful thing here: it says
        # exactly what this build serves, including where the fuel ratio lives.
        for path in SWAGGER_PATHS:
            try:
                spec = self.get(path)
            except Exception:
                continue
            if isinstance(spec, dict) and "paths" in spec:
                out["swagger_source"] = path
                out["swagger_paths"] = sorted(spec["paths"].keys())
                break
            if isinstance(spec, str) and spec.strip():
                out["swagger_html"] = path

        pit_pages = GARAGE_PATHS + [PIT_ESTIMATE_PATH]
        for path in STANDINGS_PATHS + SESSION_PATHS + pit_pages:
            try:
                out["endpoints"][path] = self.get(path)
            except urllib.error.HTTPError as exc:
                exc.close()                     # as in alive(): release the response
                out["endpoints"][path] = f"<HTTP {exc.code}>"
            except Exception as exc:
                out["endpoints"][path] = f"<error: {exc}>"

        # The pit menu pages, kept whole and apart from the standings, which
        # are long enough to push them out of a truncated print.
        out["pit_menu"] = {p: out["endpoints"][p] for p in pit_pages}
        out["repair_fields"] = [
            (path, where, value)
            for path in pit_pages
            if not isinstance(out["pit_menu"][path], str)
            for where, value in find_repair_fields(out["pit_menu"][path])]

        # What we would actually end up using.
        found_ratio = None
        for path, payload in out["endpoints"].items():
            if isinstance(payload, str):
                continue
            hit = as_fuel_ratio(find_deep(payload, FUEL_RATIO_KEYS))
            if hit:
                found_ratio = {"path": path, "fuel_ratio": hit}
                break
        out["fuel_ratio_found"] = found_ratio or (
            "not found in any probed endpoint - set fuel_ratio in the config, "
            "and send the swagger_paths list so the right endpoint can be added"
        )
        try:
            self.open()
            snap = self.read()
            out["session_fields_seen"] = self.session_keys
            out["clock_fields_found"] = self.clock_fields
            # Per-car energy decides whether the leader's remaining stops are
            # measured or guessed, so it is worth reporting plainly.
            with_energy = [c for c in snap.cars if c.energy_pct is not None]
            out["parsed"] = {
                "cars": len(snap.cars),
                "cars_reporting_energy": f"{len(with_energy)} of {len(snap.cars)}",
                "leader_energy": (snap.leader.energy_pct
                                  if snap.leader is not None else None),
                "elapsed": snap.session_elapsed,
                "player": snap.player.driver if snap.player else None,
                "leader": snap.leader.driver if snap.leader else None,
                "virtual_energy": snap.virtual_energy,
                "fuel": snap.fuel,
                "fuel_ratio": snap.fuel_ratio,
                "track": snap.track_name,
                "track_length": snap.track_length,
                "time_remaining": snap.session_time_remaining,
            }
            ok, problems = self.validate()
            out["validation"] = "PASS" if ok else problems
        except Exception as exc:
            out["parsed"] = f"<error: {exc}>"
        return out
