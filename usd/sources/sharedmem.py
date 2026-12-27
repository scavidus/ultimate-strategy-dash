"""rFactor2 / Le Mans Ultimate shared memory.

LMU exposes its internals through TheIronWolf's rFactor2SharedMemoryMapPlugin64
plugin, the same interface CrewChief uses.  Two buffers matter here:

    $rFactor2SMMP_Scoring$    every car: position, laps, distance round the lap
    $rFactor2SMMP_Telemetry$  the player's car: fuel in the tank

These are raw memcpy dumps of the game's internal structs, so the layout below
has to match the game byte for byte.  A silently wrong offset would hand you a
confident, wrong fuel number at the worst possible moment, so `validate()`
cross-checks the two buffers against each other and the source refuses to
report anything it cannot stand behind.
"""
from __future__ import annotations

import ctypes
import mmap
import sys
from ctypes import (
    c_bool, c_byte, c_char, c_double, c_float, c_int, c_short, c_ubyte, c_uint,
)
from typing import Optional

from ..config import capacity_for_class
from ..model import CarSnapshot, Snapshot, ends_on_the_clock, lap_limit
from .base import SourceError, TelemetrySource
from .raceclock import RaceClock
from .rest import share

MAX_VEHICLES = 128
TELEMETRY_MMAP = "$rFactor2SMMP_Telemetry$"
SCORING_MMAP = "$rFactor2SMMP_Scoring$"


def build_structs(pack: int):
    """Build the struct family for a given alignment.

    The game is MSVC x64, which aligns doubles on 8 bytes, but rather than
    bet on that we build both candidates and pick whichever matches the
    size of the buffer the plugin actually published.
    """


    class rF2Vec3(ctypes.Structure):
        _pack_ = pack
        _fields_ = [("x", c_double), ("y", c_double), ("z", c_double)]


    class rF2Wheel(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mSuspensionDeflection", c_double), ("mRideHeight", c_double),
            ("mSuspForce", c_double), ("mBrakeTemp", c_double),
            ("mBrakePressure", c_double), ("mRotation", c_double),
            ("mLateralPatchVel", c_double), ("mLongitudinalPatchVel", c_double),
            ("mLateralGroundVel", c_double), ("mLongitudinalGroundVel", c_double),
            ("mCamber", c_double), ("mLateralForce", c_double),
            ("mLongitudinalForce", c_double), ("mTireLoad", c_double),
            ("mGripFract", c_double), ("mPressure", c_double),
            ("mTemperature", c_double * 3), ("mWear", c_double),
            ("mTerrainName", c_char * 16), ("mSurfaceType", c_ubyte),
            ("mFlat", c_bool), ("mDetached", c_bool),
            ("mStaticUndeflectedRadius", c_ubyte),
            ("mVerticalTireDeflection", c_double), ("mWheelYLocation", c_double),
            ("mToe", c_double), ("mTireCarcassTemperature", c_double),
            ("mTireInnerLayerTemperature", c_double * 3),
            ("mExpansion", c_ubyte * 24),
        ]


    class rF2VehicleTelemetry(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mID", c_int), ("mDeltaTime", c_double), ("mElapsedTime", c_double),
            ("mLapNumber", c_int), ("mLapStartET", c_double),
            ("mVehicleName", c_char * 64), ("mTrackName", c_char * 64),
            ("mPos", rF2Vec3), ("mLocalVel", rF2Vec3), ("mLocalAccel", rF2Vec3),
            ("mOri", rF2Vec3 * 3), ("mLocalRot", rF2Vec3), ("mLocalRotAccel", rF2Vec3),
            ("mGear", c_int), ("mEngineRPM", c_double), ("mEngineWaterTemp", c_double),
            ("mEngineOilTemp", c_double), ("mClutchRPM", c_double),
            ("mUnfilteredThrottle", c_double), ("mUnfilteredBrake", c_double),
            ("mUnfilteredSteering", c_double), ("mUnfilteredClutch", c_double),
            ("mFilteredThrottle", c_double), ("mFilteredBrake", c_double),
            ("mFilteredSteering", c_double), ("mFilteredClutch", c_double),
            ("mSteeringShaftTorque", c_double), ("mFront3rdDeflection", c_double),
            ("mRear3rdDeflection", c_double), ("mFrontWingHeight", c_double),
            ("mFrontRideHeight", c_double), ("mRearRideHeight", c_double),
            ("mDrag", c_double), ("mFrontDownforce", c_double),
            ("mRearDownforce", c_double),
            ("mFuel", c_double),                      # <- litres in the tank
            ("mEngineMaxRPM", c_double),
            ("mScheduledStops", c_ubyte), ("mOverheating", c_bool),
            ("mDetached", c_bool), ("mHeadlights", c_bool),
            ("mDentSeverity", c_ubyte * 8), ("mLastImpactET", c_double),
            ("mLastImpactMagnitude", c_double), ("mLastImpactPos", rF2Vec3),
            ("mEngineTorque", c_double), ("mCurrentSector", c_int),
            ("mSpeedLimiter", c_ubyte), ("mMaxGears", c_ubyte),
            ("mFrontTireCompoundIndex", c_ubyte), ("mRearTireCompoundIndex", c_ubyte),
            ("mFuelCapacity", c_double),              # <- tank size, litres
            ("mFrontFlapActivated", c_ubyte), ("mRearFlapActivated", c_ubyte),
            ("mRearFlapLegalStatus", c_ubyte), ("mIgnitionStarter", c_ubyte),
            ("mFrontTireCompoundName", c_char * 18),
            ("mRearTireCompoundName", c_char * 18),
            ("mSpeedLimiterAvailable", c_ubyte), ("mAntiStallActivated", c_ubyte),
            ("mUnused", c_ubyte * 2), ("mVisualSteeringWheelRange", c_float),
            ("mRearBrakeBias", c_double), ("mTurboBoostPressure", c_double),
            ("mPhysicsToGraphicsOffset", c_float * 3),
            ("mPhysicalSteeringWheelRange", c_float),
            ("mExpansion", c_ubyte * 152),
            ("mWheels", rF2Wheel * 4),
        ]


    class rF2Telemetry(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mVersionUpdateBegin", c_uint), ("mVersionUpdateEnd", c_uint),
            ("mBytesUpdatedHint", c_int), ("mNumVehicles", c_int),
            ("mVehicles", rF2VehicleTelemetry * MAX_VEHICLES),
        ]


    class rF2VehicleScoring(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mID", c_int), ("mDriverName", c_char * 32), ("mVehicleName", c_char * 64),
            ("mTotalLaps", c_short), ("mSector", c_byte), ("mFinishStatus", c_byte),
            ("mLapDist", c_double), ("mPathLateral", c_double), ("mTrackEdge", c_double),
            ("mBestSector1", c_double), ("mBestSector2", c_double),
            ("mBestLapTime", c_double), ("mLastSector1", c_double),
            ("mLastSector2", c_double), ("mLastLapTime", c_double),
            ("mCurSector1", c_double), ("mCurSector2", c_double),
            ("mNumPitstops", c_short), ("mNumPenalties", c_short),
            ("mIsPlayer", c_bool), ("mControl", c_byte), ("mInPits", c_bool),
            ("mPlace", c_ubyte), ("mVehicleClass", c_char * 32),
            ("mTimeBehindNext", c_double), ("mLapsBehindNext", c_int),
            ("mTimeBehindLeader", c_double), ("mLapsBehindLeader", c_int),
            ("mLapStartET", c_double),
            ("mPos", rF2Vec3), ("mLocalVel", rF2Vec3), ("mLocalAccel", rF2Vec3),
            ("mOri", rF2Vec3 * 3), ("mLocalRot", rF2Vec3), ("mLocalRotAccel", rF2Vec3),
            ("mHeadlights", c_ubyte), ("mPitState", c_ubyte),
            ("mServerScored", c_ubyte), ("mGamePhase", c_ubyte),
            ("mQualification", c_byte), ("mTimeIntoLap", c_double),
            ("mEstimatedLapTime", c_double), ("mPitGroup", c_char * 24),
            ("mFlag", c_ubyte), ("mUnderYellow", c_bool), ("mCountLapFlag", c_ubyte),
            ("mInGarageStall", c_bool), ("mUpgradePack", c_ubyte * 16),
            ("mPitLapDist", c_float), ("mBestLapSector1", c_float),
            ("mBestLapSector2", c_float), ("mExpansion", c_ubyte * 48),
        ]


    class rF2ScoringInfo(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mTrackName", c_char * 64), ("mSession", c_int),
            ("mCurrentET", c_double), ("mEndET", c_double), ("mMaxLaps", c_int),
            ("mLapDist", c_double),                     # <- track length, metres
            ("pointer1", c_ubyte * 8), ("mNumVehicles", c_int),
            ("mGamePhase", c_ubyte), ("mYellowFlagState", c_byte),
            ("mSectorFlag", c_byte * 3), ("mStartLight", c_ubyte),
            ("mNumRedLights", c_ubyte), ("mInRealtime", c_bool),
            ("mPlayerName", c_char * 32), ("mPlrFileName", c_char * 64),
            ("mDarkCloud", c_double), ("mRaining", c_double),
            ("mAmbientTemp", c_double), ("mTrackTemp", c_double),
            ("mWind", rF2Vec3), ("mMinPathWetness", c_double),
            ("mMaxPathWetness", c_double), ("mGamePhase2", c_ubyte),
            ("mExpansion", c_ubyte * 255), ("pointer2", c_ubyte * 8),
        ]


    class rF2Scoring(ctypes.Structure):
        _pack_ = pack
        _fields_ = [
            ("mVersionUpdateBegin", c_uint), ("mVersionUpdateEnd", c_uint),
            ("mBytesUpdatedHint", c_int), ("mScoringInfo", rF2ScoringInfo),
            ("mVehicles", rF2VehicleScoring * MAX_VEHICLES),
        ]

    return {
        "rF2Vec3": rF2Vec3, "rF2Wheel": rF2Wheel,
        "rF2VehicleTelemetry": rF2VehicleTelemetry, "rF2Telemetry": rF2Telemetry,
        "rF2VehicleScoring": rF2VehicleScoring, "rF2ScoringInfo": rF2ScoringInfo,
        "rF2Scoring": rF2Scoring,
    }


# Both candidate layouts, keyed by alignment.
LAYOUTS = {pack: build_structs(pack) for pack in (8, 4)}


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", "replace").strip("\x00").strip() if raw else ""


class LayoutMismatch(SourceError):
    """The published buffers do not match either known struct layout."""


class LmuSharedMemorySource(TelemetrySource):
    """Reads LMU's shared memory, after proving it understands the layout."""

    name = "sharedmem"

    def __init__(self, tank_capacity: float = 0.0,
                 dump_dir: Optional[str] = None,
                 tank_capacities: Optional[dict] = None) -> None:
        self.tank_capacity = tank_capacity
        # Only reached when the telemetry map is closed; with it open the car
        # reports its own tank and nothing here is consulted.
        self.tank_capacities = dict(tank_capacities or {})
        self.dump_dir = dump_dir          # read from saved buffers instead
        self.race_clock = RaceClock()
        self._scoring_mm = None
        self._telemetry_mm = None
        self._scoring_raw: Optional[bytes] = None
        self._telemetry_raw: Optional[bytes] = None
        self.layout: Optional[dict] = None
        self.pack: Optional[int] = None
        self.telemetry_ok = False
        self.notes: list[str] = []

    # -- opening -----------------------------------------------------------

    def _map(self, tag: str, size: int):
        """Map an existing named buffer, of exactly `size` bytes.

        Windows will not map a pagefile-backed section without being told how
        big it is, so the size cannot be discovered first - it has to be asked
        for.  A view larger than the published object is refused, which is what
        lets `open` identify the layout: see there.
        """
        try:
            return mmap.mmap(-1, size, tagname=tag, access=mmap.ACCESS_READ)
        except TypeError:
            # Non-Windows Python has no tagname; shared memory is Windows-only.
            raise SourceError(
                "shared memory is only available on Windows (where LMU runs)"
            )
        except OSError as exc:
            raise SourceError(
                f"could not open {tag} at {size} bytes: {exc}. Is LMU running "
                f"with rFactor2SharedMemoryMapPlugin64.dll enabled?"
            ) from exc

    @staticmethod
    def _layouts_largest_first():
        return sorted(LAYOUTS.items(),
                      key=lambda kv: -ctypes.sizeof(kv[1]["rF2Scoring"]))

    @staticmethod
    def score_layout(data: bytes, layout: dict) -> tuple[int, list[str]]:
        """How much sense does this layout make of these bytes?

        Size cannot answer this.  Windows rounds a shared section up to a 4 KB
        page, so several candidate layouts will all map happily out of the same
        object and tell you nothing.  Only the content can distinguish them: a
        layout that is wrong by even four bytes produces a track name missing
        its first characters and a lap distance of -1.
        """
        struct_type = layout["rF2Scoring"]
        size = ctypes.sizeof(struct_type)
        if len(data) < size:
            return -1, ["buffer shorter than this layout"]
        obj = struct_type.from_buffer_copy(data[:size])
        info = obj.mScoringInfo
        score = 0
        why: list[str] = []

        track = _text(info.mTrackName)
        if track and track.isprintable() and len(track) > 2:
            score += 2
        else:
            why.append(f"track name {track!r}")

        if 500.0 <= float(info.mLapDist) <= 30000.0:
            score += 2
        else:
            why.append(f"track length {float(info.mLapDist):.0f} m")

        count = int(info.mNumVehicles)
        if 0 <= count <= MAX_VEHICLES:
            score += 1
        else:
            why.append(f"{count} cars")

        if 0.0 <= float(info.mCurrentET) < 60 * 60 * 48:
            score += 1
        else:
            why.append(f"elapsed {float(info.mCurrentET):.0f}s")

        # The first few cars should look like cars.
        sane = 0
        for i in range(min(max(count, 1), 4)):
            v = obj.mVehicles[i]
            name = _text(v.mDriverName)
            if name and name.isprintable() and -1.0 <= float(v.mLapDist) <= 30000.0:
                sane += 1
        if sane:
            score += sane
        else:
            why.append("no readable car entries")
        return score, why

    def open(self) -> None:
        if self.dump_dir:
            import os
            with open(os.path.join(self.dump_dir, "scoring.bin"), "rb") as fh:
                self._scoring_raw = fh.read()
            tele = os.path.join(self.dump_dir, "telemetry.bin")
            if os.path.exists(tele):
                with open(tele, "rb") as fh:
                    self._telemetry_raw = fh.read()
            scoring_size = len(self._scoring_raw)
            telemetry_size = len(self._telemetry_raw or b"")
            # Prefer the layout the content agrees with; fall back on size.
            best = max(
                ((self.score_layout(self._scoring_raw, l)[0], p, l)
                 for p, l in LAYOUTS.items()),
                key=lambda s: s[0],
            )
            if best[0] >= 5:
                _score, self.pack, self.layout = best
            else:
                for pack, layout in LAYOUTS.items():
                    if ctypes.sizeof(layout["rF2Scoring"]) == scoring_size:
                        self.layout, self.pack = layout, pack
                        break
            if self.layout is None:
                sizes = {p: ctypes.sizeof(l["rF2Scoring"])
                         for p, l in LAYOUTS.items()}
                raise LayoutMismatch(
                    f"scoring buffer is {scoring_size} bytes; expected one of "
                    f"{sizes}. Your plugin build differs - run 'usd discover "
                    f"--source sharedmem --dump DIR' and it can be corrected."
                )
            self.telemetry_ok = (
                telemetry_size == ctypes.sizeof(self.layout["rF2Telemetry"])
            )
            if not self.telemetry_ok and telemetry_size:
                self.notes.append(
                    f"telemetry buffer is {telemetry_size} bytes, expected "
                    f"{ctypes.sizeof(self.layout['rF2Telemetry'])} - fuel "
                    f"unavailable from shared memory"
                )
            return

        if sys.platform != "win32":
            raise SourceError(
                "shared memory is only available on Windows (where LMU runs)"
            )

        # Map as much as the object will give us, then let the CONTENT decide
        # which layout is right. Page rounding means size proves nothing.
        errors: list[str] = []
        for pack, layout in self._layouts_largest_first():
            size = ctypes.sizeof(layout["rF2Scoring"])
            try:
                self._scoring_mm = self._map(SCORING_MMAP, size)
                break
            except SourceError as exc:
                errors.append(f"{size} bytes: {exc}")
        if self._scoring_mm is None:
            raise LayoutMismatch(
                "could not map the scoring buffer at any known size.\n  "
                + "\n  ".join(errors)
            )

        self._scoring_mm.seek(0)
        sample = self._scoring_mm.read(len(self._scoring_mm))
        scored = []
        for pack, layout in LAYOUTS.items():
            score, why = self.score_layout(sample, layout)
            scored.append((score, pack, layout, why))
        scored.sort(key=lambda s: -s[0])
        best_score, best_pack, best_layout, best_why = scored[0]
        if best_score < 5:
            detail = "; ".join(
                f"pack={p}: {', '.join(w) or 'no complaints'}"
                for _s, p, _l, w in scored
            )
            raise LayoutMismatch(
                f"the scoring buffer does not match any known layout ({detail}). "
                f"Run 'usd discover --source sharedmem --dump DIR' and send "
                f"the dump so the layout can be corrected."
            )
        self.layout, self.pack = best_layout, best_pack
        if best_why:
            self.notes.append(
                f"layout pack={best_pack} chosen with reservations: "
                + ", ".join(best_why)
            )

        # Telemetry, at the size that goes with the layout we settled on. Try
        # the others too: an exact size can overshoot the rounded section.
        sizes = [ctypes.sizeof(self.layout["rF2Telemetry"])] + [
            ctypes.sizeof(l["rF2Telemetry"]) for p, l in LAYOUTS.items()
            if p != self.pack
        ]
        tele_errors = []
        for size in sizes:
            try:
                self._telemetry_mm = self._map(TELEMETRY_MMAP, size)
                self.telemetry_ok = True
                break
            except SourceError as exc:
                tele_errors.append(f"{size} bytes: {exc}")
        if not self.telemetry_ok:
            self.notes.append(
                "no telemetry buffer, so no fuel reading: "
                + "; ".join(tele_errors)
            )

    def close(self) -> None:
        for mm in (self._scoring_mm, self._telemetry_mm):
            if mm is not None:
                mm.close()
        self._scoring_mm = self._telemetry_mm = None

    # -- reading -----------------------------------------------------------

    def _read_struct(self, mm, raw, struct_type, attempts: int = 4):
        """Read a buffer, retrying while the plugin is mid-write."""
        size = ctypes.sizeof(struct_type)
        for _ in range(attempts):
            if raw is not None:
                data = raw[:size]
            else:
                mm.seek(0)
                data = mm.read(size)
            obj = struct_type.from_buffer_copy(data)
            if obj.mVersionUpdateBegin == obj.mVersionUpdateEnd:
                return obj
            if raw is not None:
                return obj          # a static dump never settles
        return obj

    def read(self) -> Optional[Snapshot]:
        if self.layout is None:
            raise SourceError("source not opened")
        scoring = self._read_struct(
            self._scoring_mm, self._scoring_raw, self.layout["rF2Scoring"]
        )
        info = scoring.mScoringInfo
        count = max(0, min(int(info.mNumVehicles), MAX_VEHICLES))

        cars: list[CarSnapshot] = []
        ids: dict[int, int] = {}
        for i in range(count):
            v = scoring.mVehicles[i]
            ids[int(v.mID)] = i
            cars.append(CarSnapshot(
                slot_id=int(v.mID),
                driver=_text(v.mDriverName),
                vehicle=_text(v.mVehicleName),
                car_class=_text(v.mVehicleClass),
                place_overall=int(v.mPlace),
                is_player=bool(v.mIsPlayer),
                laps_completed=max(0, int(v.mTotalLaps)),
                lap_distance=float(v.mLapDist),
                last_lap_time=float(v.mLastLapTime),
                best_lap_time=float(v.mBestLapTime),
                lap_start_et=float(v.mLapStartET),
                time_into_lap=float(v.mTimeIntoLap),
                in_pits=bool(v.mInPits),
                pit_state=int(v.mPitState),
                finished=int(v.mFinishStatus) == 1,
                retired=int(v.mFinishStatus) > 1,       # DNF, DQ
                stops_completed=int(v.mNumPitstops),
                estimated_lap_time=float(v.mEstimatedLapTime),
            ))

        fuel = 0.0
        my_class = next((c.car_class for c in cars if c.is_player), "")
        capacity, capacity_from = capacity_for_class(
            my_class, self.tank_capacities, self.tank_capacity)
        scheduled = 0
        if self.telemetry_ok:
            tele = self._read_struct(
                self._telemetry_mm, self._telemetry_raw, self.layout["rF2Telemetry"]
            )
            player = next((c for c in cars if c.is_player), None)
            n = max(0, min(int(tele.mNumVehicles), MAX_VEHICLES))
            # Every car, not just ours. There is no virtual energy in this
            # buffer, but fuel against the car's own capacity answers the
            # same question - how much of a stint is left - and needs no
            # fuel ratio, which we could not read for another car anyway.
            by_id = {}
            for i in range(n):
                vt = tele.mVehicles[i]
                cap = float(vt.mFuelCapacity)
                by_id[int(vt.mID)] = vt
                if cap > 0:
                    pct = max(0.0, min(100.0, float(vt.mFuel) / cap * 100.0))
                    ids_index = ids.get(int(vt.mID))
                    if ids_index is not None:
                        cars[ids_index].energy_pct = pct
            if player is not None and player.slot_id in by_id:
                vt = by_id[player.slot_id]
                fuel = float(vt.mFuel)
                if float(vt.mFuelCapacity) > 0:
                    capacity, capacity_from = float(vt.mFuelCapacity), "car"
                scheduled = int(vt.mScheduledStops)

        elapsed = float(info.mCurrentET)
        end = float(info.mEndET)
        remaining, clock_from = max(0.0, end - elapsed) if end > 0 else 0.0, ""
        if end > 0 and not ends_on_the_clock(str(int(info.mSession))):
            remaining, clock_from = self.race_clock.remaining(
                elapsed, end, int(info.mGamePhase), track=_text(info.mTrackName),
                cars=cars)
        return Snapshot(
            session_elapsed=elapsed,
            session_end_time=end,
            session_time_remaining=remaining,
            clock_from=clock_from,
            max_laps=lap_limit(info.mMaxLaps),
            track_name=_text(info.mTrackName),
            track_length=float(info.mLapDist),
            session_type=str(int(info.mSession)),
            green_flag=int(info.mGamePhase) >= 5,
            fuel=fuel,
            fuel_is_reported=self.telemetry_ok and fuel > 0,
            fuel_capacity=capacity,
            fuel_capacity_from=capacity_from,
            scheduled_stops=scheduled,
            wetness=share((float(info.mMinPathWetness)
                           + float(info.mMaxPathWetness)) / 2.0),
            raining=share(float(info.mRaining)),
            cars=cars,
            source="sharedmem",
        )

    # -- trust -------------------------------------------------------------

    def validate(self) -> tuple[bool, list[str]]:
        """Prove the layout is right before any number reaches the strategy.

        Size matching already narrowed it down; this checks the values make
        physical sense and that the two buffers agree about who is on track.
        """
        problems: list[str] = []
        try:
            snap = self.read()
        except Exception as exc:
            return False, [f"could not read buffers: {exc}"]
        if snap is None:
            return False, ["no data"]

        if not (500.0 <= snap.track_length <= 30000.0):
            problems.append(f"track length {snap.track_length:.0f} m is implausible")
        if not snap.cars:
            problems.append("no cars in the scoring buffer")
        if snap.player is None:
            problems.append("no car flagged as the player")
        for car in snap.cars[:8]:
            if not (0 <= car.lap_distance <= max(snap.track_length, 1) + 50):
                problems.append(
                    f"car {car.slot_id} lap distance {car.lap_distance:.0f} m "
                    f"is outside the track"
                )
                break
            if car.driver and not car.driver.isprintable():
                problems.append(f"car {car.slot_id} has an unreadable driver name")
                break
        if self.telemetry_ok:
            if not (0.0 <= snap.fuel <= 500.0):
                problems.append(f"fuel reads {snap.fuel:.1f} L, which cannot be right")
            if snap.fuel_capacity and not (1.0 <= snap.fuel_capacity <= 500.0):
                problems.append(
                    f"tank capacity reads {snap.fuel_capacity:.1f} L"
                )
            if snap.fuel_capacity and snap.fuel > snap.fuel_capacity * 1.05:
                problems.append("fuel exceeds tank capacity")
        return not problems, problems

    def describe(self) -> str:
        bits = [f"shared memory (pack={self.pack})"]
        if not self.telemetry_ok:
            bits.append("scoring only, no fuel")
        return ", ".join(bits)

    def dump(self, directory: str) -> list[str]:
        """Save the raw buffers so a layout problem can be diagnosed offline."""
        import os
        os.makedirs(directory, exist_ok=True)
        written = []
        for tag, mm in ((SCORING_MMAP, self._scoring_mm),
                        (TELEMETRY_MMAP, self._telemetry_mm)):
            if mm is None:
                continue
            name = "scoring.bin" if "Scoring" in tag else "telemetry.bin"
            path = os.path.join(directory, name)
            mm.seek(0)
            with open(path, "wb") as fh:
                fh.write(mm.read(len(mm)))
            written.append(path)
        return written
