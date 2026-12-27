"""What the full review of 27 Dec 2026 found: a change of car or track with the
dash left on, a leader who retires, and a lap time that is no lap time."""
import time
import unittest
from types import SimpleNamespace

from tests.test_lmu_race import Pages
from usd.app import Engine
from usd.config import Config
from usd.render import format_readout
from usd.sources.rest import _finished, _retired
from usd.strategy import spread_stop_delays


class Race(Pages):
    """Half a tank gone at the start of each session, and rows to change."""
    change = None
    track = "Watkins Glen International"

    def row(self, slot, ahead):
        r = super().row(slot, ahead)
        at = self.now / 100.0 + ahead
        left = max(0.05, 0.95 - 0.04 * (at % 20))
        r["fuelFraction"] = left
        r["veFraction"] = left if self.car_class != "LMP2" else 0.0
        if self.change:
            r.update(self.change(slot) or {})
        return r


def engine():
    eng = Engine(Config(source="rest", log_races=False))
    eng._return_to_the_main_source = lambda: None
    eng.wall = 0.0
    eng.estimator.clock._clock = lambda: eng.wall
    return eng


def run(eng, src, start, until, step=4.0):
    eng.source = src
    src.now = start
    while src.now <= until:
        eng.poll()
        src.now += step
        eng.wall += step
        if int(src.now) % 60 == 0 or src.now > until:      # each takes a while
            r = eng.readout()
    return r


def figures(r):
    e, p = r.estimate, r.plan
    return (e.limit_unit, round(e.limit_per_lap, 2), round(e.limit_capacity),
            round(p.fill_to, 1), p.laps_to_flag)


class TestAnotherCar(unittest.TestCase):
    def test_as_a_dash_just_started(self):
        for first, then in (("GT3", "LMP2"), ("LMP2", "GT3")):
            fresh = run(engine(), Race(3600.0, then), 0.0, 900.0)
            eng = engine()
            run(eng, Race(3600.0, first), 0.0, 1300.0)
            after = run(eng, Race(3600.0, then), 0.0, 900.0)
            self.assertEqual(figures(after), figures(fresh), (first, then))
            self.assertEqual(after.estimate.limit_unit,
                             "L" if then == "LMP2" else "%VE")

    def test_the_same_car_keeps_what_it_learnt(self):
        eng = engine()
        run(eng, Race(3600.0, "GT3"), 0.0, 1300.0)
        kept = eng.estimator.pace
        run(eng, Race(3600.0, "GT3"), 0.0, 20.0)
        self.assertIs(eng.estimator.pace, kept)

    def test_one_glitched_reading_wipes_nothing(self):
        eng, src = engine(), Race(3600.0, "GT3")
        run(eng, src, 0.0, 1300.0)
        kept = eng.estimator.pace
        src.change = lambda slot: {"carClass": "LMP2"}
        for n in range(2):
            eng.poll()
        src.change = None
        run(eng, src, src.now, src.now + 20.0)
        self.assertIs(eng.estimator.pace, kept)

    def test_the_backup_spelling_the_class_otherwise_is_no_other_car(self):
        eng, src = engine(), Race(3600.0, "GT3")
        run(eng, src, 0.0, 900.0)
        kept = eng.estimator.pace
        backup = Race(3600.0, "LMGT3")
        backup.name = "sharedmem"
        backup.session["trackName"] = "Watkins Glen"
        run(eng, backup, 904.0, 960.0)
        self.assertIs(eng.estimator.pace, kept)


class TestALeaderWhoRetires(unittest.TestCase):
    def test_the_words(self):
        for word, done, out in (("FSTAT_NONE", False, False),
                                ("FSTAT_FINISHED", True, False),
                                ("FSTAT_DNF", False, True),
                                ("FSTAT_DQ", False, True)):
            self.assertEqual((_finished(word), _retired(word)), (done, out))

    def test_is_not_the_flag(self):
        # In the last five minutes it was: the race over, a lap early.
        for word in ("FSTAT_DNF", "FSTAT_DQ"):
            eng, src = engine(), Race(3600.0, "GT3")
            run(eng, src, 2400.0, 3400.0)
            src.change = lambda slot: {"finishStatus": word} if slot == 1 else None
            r = run(eng, src, 3404.0, 3440.0)
            self.assertFalse(r.estimate.flag_fallen)
            self.assertTrue(r.ok, r.status)
            self.assertEqual(r.snapshot.leader.driver, "car 2")

    def test_the_flag_still_falls_for_who_finishes(self):
        eng, src = engine(), Race(3600.0, "GT3")
        run(eng, src, 2400.0, 3600.0)
        src.change = lambda slot: ({"finishStatus": "FSTAT_FINISHED"}
                                   if slot == 1 else None)
        self.assertTrue(run(eng, src, 3604.0, 3612.0).estimate.flag_fallen)


class TestALapTimeThatIsNone(unittest.TestCase):
    def test_the_dash_does_not_hang_on_it(self):
        # The leader's best lap of 0.001 s, before a lap of theirs was timed.
        for field in ("bestLapTime", "lastLapTime", "estimatedLapTime"):
            for value in (0.001, 1.0, float("nan"), None):
                eng, src = engine(), Race(3600.0, "GT3")
                src.change = lambda slot: ({"lastLapTime": -1.0, field: value}
                                           if slot == 1 else None)
                t = time.perf_counter()
                r = run(eng, src, 900.0, 940.0)
                self.assertLess(time.perf_counter() - t, 5.0, (field, value))
                self.assertTrue(r.snapshot is not None)

    def test_stops_without_end_are_not_placed_one_by_one(self):
        self.assertLessEqual(len(spread_stop_delays(10 ** 9, 40.0, 10 ** 9)), 200)


class TestTheConsoleOfACarOnFuel(unittest.TestCase):
    def test_everything_is_in_litres(self):
        r = run(engine(), Race(3600.0, "LMP2"), 0.0, 1500.0)
        text = format_readout(r)
        self.assertNotIn("% VE", text)
        self.assertNotIn("%VE", text)
        self.assertIn(" L ", text)
        self.assertIn("L/lap", text)

    def test_and_in_energy_for_one_that_has_it(self):
        r = run(engine(), Race(3600.0, "GT3"), 0.0, 1500.0)
        self.assertIn("% VE", format_readout(r))


if __name__ == "__main__":
    unittest.main()
