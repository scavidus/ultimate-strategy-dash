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
from usd.sources.rest import LmuRestSource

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

    def get(self, path):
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
                self.assertTrue(advice(r.plan, r.estimate).headline)

    def test_the_short_race_it_was_found_in(self):
        r = drive(Pages(300.0), 230.0)
        self.assertTrue(r.ok, r.status)

    def test_a_race_over_laps_is_still_refused(self):
        r = drive(Pages(3600.0, maximumLaps=20), 530.0)
        self.assertFalse(r.ok)
        self.assertIn("number of laps", r.status)


class TestTheLapLimit(unittest.TestCase):
    def test_a_real_one_or_none(self):
        for served in (4294967295, 2147483647, 100000, 0, -1, None, "", "x",
                       float("nan")):
            self.assertEqual(lap_limit(served), 0, served)
        for served in (1, 20, 20.0, "20"):
            self.assertEqual(lap_limit(served), int(float(served)))


if __name__ == "__main__":
    unittest.main()
