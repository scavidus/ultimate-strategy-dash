"""A race from LMU's own pages to the advice (24 Dec 2026).

The replays hand the engine finished snapshots, so none of them saw that the
page's "no lap limit" was read as a race over 4,294,967,295 laps - and no LMU
race was planned from 6.3.0 to 8.12.1. The session below is that race's, as
the game served it.
"""
import unittest
from types import SimpleNamespace

from usd.app import Engine
from usd.config import Config
from usd.model import lap_limit
from usd.render import advice
from usd.render import start_lines
from usd.sources.raceclock import RaceClock
from usd.sources.rest import TANK_PATH, LmuRestSource, parse_tank

SESSION = {
    "endEventTime": 300.0, "gamePhase": 5, "maxTime": 300.0,
    "maximumLaps": 4294967295, "session": "RACE1", "startEventTime": 8.0,
    "timeRemainingInGamePhase": -1.0, "lapDistance": 5454.87451171875,
    "trackName": "Watkins Glen International", "numberOfVehicles": 3}
LAP = 100.0


class Pages(LmuRestSource):
    """The game's answers `now` seconds after the green."""

    def __init__(self, length, car_class="LMP2", **session):
        super().__init__()
        self.now, self.car_class = 0.0, car_class
        self.session = {**SESSION, "endEventTime": length, "maxTime": length,
                        **session}
        self.standings_path, self.session_path = "/standings", "/sessionInfo"

    def _refresh_side_pages(self, *a, **kw):
        pass                                    # no socket in a test

    def row(self, slot, ahead):
        at = self.now / LAP + ahead
        laps = int(at)
        ve = self.car_class != "LMP2"
        left = 0.95 - 0.04 * at
        return {"slotID": slot, "position": slot, "player": slot == 3,
                "driverName": f"car {slot}", "vehicleName": "", "pitting": False,
                "carClass": self.car_class, "lapsCompleted": laps,
                "lapDistance": (at - laps) * SESSION["lapDistance"],
                "timeIntoLap": (at - laps) * LAP, "estimatedLapTime": LAP,
                "lastLapTime": LAP if laps else 0.0, "bestLapTime": LAP,
                "lapStartET": laps * LAP, "pitstops": 0,
                "finishStatus": "FSTAT_NONE", "fuelFraction": left,
                "veFraction": left if ve else 0.0}

    tank = 75.0

    def get(self, path):
        if path == TANK_PATH:
            if self.tank is None:
                raise OSError("no answer")
            return {"fuelInfo": {"currentFuel": 75.0, "maxFuel": self.tank}}
        if "session" in path:
            return {**self.session, "currentEventTime": self.now}
        return [self.row(1, 0.2), self.row(2, 0.1), self.row(3, 0.0)]


def drive(src, until):
    eng = Engine(Config(source="rest", log_races=False))
    eng.source = src
    eng._return_to_the_main_source = lambda: None
    clock = SimpleNamespace(now=0.0)
    eng.estimator.clock._clock = lambda: clock.now
    for n in range(int(until / 2) + 1):
        src.now = clock.now = 2.0 * n
        eng.poll()
    return eng.readout()


class TestARaceAgainstTheClock(unittest.TestCase):
    def test_it_is_planned_in_every_class(self):
        for car_class, unit in (("LMP2", "L"), ("GT3", "%VE")):
            with self.subTest(car_class=car_class):
                r = drive(Pages(3600.0, car_class), 530.0)
                self.assertTrue(r.ok, r.status)
                self.assertEqual(r.estimate.limit_unit, unit)
                # 3070 s left at 100 s a lap, from 5.3 laps in.
                self.assertIn(r.plan.laps_to_flag, (31, 32))
                self.assertTrue(advice(r.plan).headline)

    def test_the_short_race_it_was_found_in(self):
        r = drive(Pages(300.0), 230.0)
        self.assertTrue(r.ok, r.status)

    def test_a_race_over_laps_is_still_refused(self):
        r = drive(Pages(3600.0, maximumLaps=20), 530.0)
        self.assertFalse(r.ok)
        self.assertIn("number of laps", r.status)


def waiting(car_class="LMP2", length=300.0, usage=(0.0, 2.51), **session):
    """Before you press Drive: paused, the clock at nought."""
    src = Pages(length, car_class, gamePhase=9, inRealtime=False, **session)
    src.expected_usage = usage
    return src


class TestTheTank(unittest.TestCase):
    """The game's own size: an LMP2 taken for 63 L held 75 (24 Dec 2026)."""

    def test_it_is_read_from_the_game(self):
        snap = Pages(3600.0).read()
        self.assertEqual((snap.fuel_capacity, snap.fuel_capacity_from), (75.0, "car"))
        self.assertAlmostEqual(snap.fuel, 0.95 * 75.0)
        src = Pages(3600.0)
        src.tank = 63.0
        self.assertEqual(src.read().fuel_capacity, 63.0)

    def test_without_an_answer_the_larger_one_known_stands_in(self):
        src = Pages(3600.0)
        src.tank = None
        self.assertEqual(src.read().fuel_capacity, 75.0)

    def test_it_does_not_change_once_driving(self):
        src = Pages(3600.0)
        src.read()
        src.now, src.tank, src._tank_at = 250.0, 63.0, -1e9
        self.assertEqual(src.read().fuel_capacity, 75.0)

    def test_a_car_with_energy_is_left_alone(self):
        self.assertEqual(Pages(3600.0, "GT3").read().fuel_capacity, 0.0)

    def test_nonsense_is_no_size(self):
        for bad in (None, [], {}, {"fuelInfo": None}, {"fuelInfo": {"maxFuel": 0}},
                    {"fuelInfo": {"maxFuel": "x"}}, {"fuelInfo": {"maxFuel": 9999}}):
            self.assertEqual(parse_tank(bad), 0.0)


class TestWaitingForTheStart(unittest.TestCase):
    def test_the_plan_stays_with_the_clock_standing_still(self):
        """It was gone after five seconds, "race clock is not counting down"."""
        src = waiting()
        eng = Engine(Config(source="rest", log_races=False))
        eng.source = src
        eng._return_to_the_main_source = lambda: None
        clock = SimpleNamespace(now=0.0)
        eng.estimator.clock._clock = lambda: clock.now
        for _ in range(60):
            clock.now += 2.0
            eng.poll()
            r = eng.readout()
            self.assertTrue(r.ok, r.status)

    def test_a_pause_on_the_formation_lap_is_not_the_green(self):
        c = RaceClock()
        c.remaining(20.0, 300.0, 3)
        self.assertEqual(c.remaining(30.0, 300.0, 9), (300.0, "formation"))
        c.remaining(108.0, 300.0, 3)
        self.assertEqual(c.remaining(109.5, 300.0, 5), (300.0, "green seen"))

    def test_a_pause_in_the_race_is_none_of_this(self):
        c = RaceClock()
        c.remaining(100.0, 300.0, 3)
        c.remaining(109.5, 300.0, 5)
        self.assertAlmostEqual(c.remaining(150.0, 300.0, 9)[0], 259.5)
        self.assertNotEqual(RaceClock().remaining(150.0, 300.0, 9)[1], "formation")


class TestStartWith(unittest.TestCase):
    def start(self, src):
        eng = Engine(Config(source="rest", log_races=False))
        eng.source = src
        src.read()
        return eng, eng.start_fuel()

    def test_the_race_it_was_asked_for(self):
        """Four laps took 11.8 L of a 75 L tank, the formation lap included,
        2.9 a lap: a fifth would have had to come out of this too."""
        eng, f = self.start(waiting())
        self.assertTrue(eng.setting_up)
        self.assertEqual((f.unit, f.laps, f.covered), ("L", 4, 5))
        self.assertGreater(f.litres, 5 * 2.95)
        self.assertLess(f.litres, 20)

    def test_in_virtual_energy(self):
        _, f = self.start(waiting("GT3", 1200.0, (3.1, 3.0)))
        self.assertEqual(f.unit, "%VE")
        self.assertGreater(f.litres, f.covered * 3.1)
        self.assertLess(f.litres, 100)
        self.assertIn("95% VE in the tank", start_lines(f)[1][0])

    def test_more_than_a_tank_is_a_full_one(self):
        self.assertTrue(self.start(waiting(length=7200.0))[1].full)

    def test_your_own_burn_there_comes_first(self):
        src = waiting()
        eng = Engine(Config(source="rest", log_races=False))
        eng.source = src
        eng.learned.note_normal_burn("Watkins Glen International|LMP2|L", 2.8, new=True)
        src.read()
        self.assertEqual(eng.start_fuel().burn_from, "earlier")

    def test_not_once_you_drive_nor_without_a_burn(self):
        for src in (waiting(usage=(0.0, 0.0)), Pages(300.0),
                    Pages(300.0, inRealtime=True),
                    waiting(session="PRACTICE1"), waiting(maximumLaps=20)):
            self.assertFalse(self.start(src)[0].setting_up)


class TestTheLapLimit(unittest.TestCase):
    def test_a_real_one_or_none(self):
        for served in (4294967295, 2147483647, 100000, 0, -1, None, "", "x",
                       float("nan")):
            self.assertEqual(lap_limit(served), 0, served)
        for served in (1, 20, 20.0, "20"):
            self.assertEqual(lap_limit(served), int(float(served)))


if __name__ == "__main__":
    unittest.main()
