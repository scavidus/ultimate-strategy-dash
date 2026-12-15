"""The race clock runs from the green flag, not from the formation lap."""
import json
import os
import tempfile
import unittest

from lmufuel.energy import ServiceLearner
from lmufuel.estimator import ClockMonitor, Estimator, LaneLossLearner
from lmufuel.model import CarSnapshot, Snapshot
from lmufuel.sources.raceclock import RaceClock
from lmufuel.sources.rest import _finished


class TestTheGreen(unittest.TestCase):
    def test_seen_going_green(self):
        c = RaceClock()
        self.assertEqual(c.remaining(60.0, 5400.0, 3), (5400.0, "formation"))
        c.remaining(111.0, 5400.0, 3)
        left, basis = c.remaining(112.0, 5400.0, 5)
        self.assertEqual((left, basis), (5400.0, "green seen"))
        # A yellow does not move it, and it ends a formation lap past 5400.
        self.assertEqual(c.remaining(3000.0, 5400.0, 6)[0], 2512.0)
        self.assertEqual(c.remaining(5435.0, 5400.0, 5)[0], 77.0)
        self.assertEqual(c.remaining(5537.0, 5400.0, 5)[0], 0.0)

    def test_the_games_countdown_when_joining_late(self):
        left, basis = RaceClock().remaining(2000.0, 5400.0, 5, 3512.0)
        self.assertEqual((left, basis), (3512.0, "game"))

    def test_a_countdown_of_the_session_is_not_believed(self):
        for left in (3400.0, 9999.0, 0.0, -1.0):
            got = RaceClock().remaining(2000.0, 5400.0, 5, left)
            self.assertEqual(got, (3700.0, "estimated"))

    def test_a_new_session_forgets_it(self):
        c = RaceClock()
        c.remaining(111.0, 5400.0, 3)
        c.remaining(112.0, 5400.0, 5)
        self.assertEqual(c.remaining(5.0, 5400.0, 3), (5400.0, "formation"))

    def test_six_races_end_where_they_ended(self):
        # (green worked out from the first lap, length, the leader's crossings
        # near the end, the one the race really ended on)
        for green, length, crossings, flag in (
                (77.0, 1800.0, (1696, 1822, 1948), 1948),
                (77.0, 1800.0, (1699, 1825, 1951), 1951),
                (83.0, 1800.0, (1706, 1832, 1958), 1958),
                (167.0, 3600.0, (3612, 3684, 3756, 3826), 3826),
                (200.0, 8640.0, (8669, 8762, 8858), 8858),
                (112.0, 5400.0, (5339, 5435, 5537), 5537)):
            c = RaceClock()
            c.remaining(green - 1.0, length, 3)
            c.remaining(green, length, 5)
            over = [t for t in crossings if c.remaining(t, length, 5)[0] <= 0]
            self.assertEqual(over[0], flag)


def car(slot, cls, place, laps, start, last=-1.0, best=-1.0):
    return CarSnapshot(slot_id=slot, car_class=cls, place_overall=place,
                       laps_completed=laps, lap_start_et=start,
                       last_lap_time=last, best_lap_time=best)


class TestTheGreenFromTheCars(unittest.TestCase):
    """Watkins Glen, 16 Dec 2026: Hypercars green at 108.38, GT3 at 116.76."""

    def test_the_first_class_starts_the_race_not_yours(self):
        field = [car(1, "Hyper", 1, 0, 108.38), car(2, "Hyper", 2, 0, 108.38),
                 car(9, "GT3", 19, 0, 116.76)]
        left, basis = RaceClock().remaining(150.0, 5400.0, 5, cars=field)
        self.assertEqual(basis, "lap start")
        self.assertAlmostEqual(left, 5358.38)

    def test_on_lap_two_it_is_a_lap_back(self):
        field = [car(1, "Hyper", 1, 1, 209.43, 101.05),
                 car(9, "GT3", 19, 0, 116.76)]
        left, basis = RaceClock().remaining(212.0, 5400.0, 5, cars=field)
        self.assertEqual(basis, "lap start")
        self.assertAlmostEqual(left, 5296.38)

    def test_a_class_still_waiting_for_its_green_changes_nothing(self):
        field = [car(1, "Hyper", 1, 0, 108.38), car(9, "GT3", 19, 0, 40.0)]
        self.assertAlmostEqual(
            RaceClock().remaining(112.0, 5400.0, 5, cars=field)[0], 5396.38)

    def late(self, times, **kw):
        rows = {str(s): [{"slotID": s, "lapTime": t} for t in ts]
                for s, ts in times.items()}
        field = [car(1, "Hyper", 1, 3, 400.0, 97.0, 96.0),
                 car(2, "Hyper", 2, 3, 404.0, 98.0, 97.0)]
        c = RaceClock()
        return c.remaining(450.0, 5400.0, 5, cars=field, history=lambda: rows)

    def test_joining_late_the_lap_history_gives_it_back(self):
        left, basis = self.late({1: [100.0, 96.0, 97.0], 2: [101.0, 97.0, 99.0]})
        self.assertEqual(basis, "lap history")
        self.assertAlmostEqual(left, 5400.0 + 107.0 - 450.0)

    def test_a_history_that_does_not_add_up_is_not_believed(self):
        for bad in ({1: [100.0, -1.0, 97.0], 2: [101.0, 97.0, 99.0]},
                    {1: [100.0, 96.0], 2: [101.0, 97.0, 99.0]},
                    {1: [90.0, 96.0, 97.0], 2: [101.0, 97.0, 99.0]}, {}):
            left, basis = self.late(bad)
            self.assertEqual(basis, "estimated")
            self.assertGreaterEqual(left, 5400.0 + 107.0 - 450.0)

    def test_cut_laps_never_make_the_race_too_short(self):
        # A backmarker's two cut laps were 20 s quicker than its "best".
        field = [car(1, "LMP3", 1, 10, 1205.0, 106.0, 103.0),
                 car(7, "LMP3", 28, 2, 387.2, -1.0, 125.3)]
        left, basis = RaceClock().remaining(1250.0, 7200.0, 5, cars=field)
        self.assertEqual(basis, "estimated")
        self.assertGreaterEqual(left, 7200.0 + 157.4 - 1250.0)

    def test_a_history_not_served_is_no_crash(self):
        def gone():
            raise OSError("404")
        c = RaceClock()
        self.assertEqual(c.remaining(2000.0, 5400.0, 5, history=gone)[1],
                         "estimated")


class TestAfterARestart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "green.json")
        c = RaceClock(wall=lambda: 1000.0)
        c.path = self.path
        c.remaining(111.0, 5400.0, 3, track="WG")
        c.remaining(112.0, 5400.0, 5, track="WG")

    def again(self, wall, elapsed, track="WG"):
        c = RaceClock(wall=lambda: wall)
        c.remaining(elapsed, 5400.0, 5, track=track)   # before it has a path
        c.path = self.path
        return c.remaining(elapsed, 5400.0, 5, track=track)

    def test_the_same_race_is_remembered(self):
        self.assertEqual(self.again(3000.0, 2112.0), (3400.0, "remembered"))

    def test_another_race_is_not(self):
        for wall, elapsed, track in ((90000.0, 2112.0, "WG"),
                                     (3000.0, 2112.0, "Spa"),
                                     (1500.0, 2112.0, "WG")):
            self.assertEqual(self.again(wall, elapsed, track)[1], "estimated")

    def test_a_damaged_file_is_no_crash(self):
        for text in ("{", "[]", json.dumps({"track": "WG"})):
            with open(self.path, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.assertEqual(self.again(3000.0, 2112.0)[1], "estimated")


class TestTheFlag(unittest.TestCase):
    def run_out(self, basis="green seen", crosses=1810.0, finished_at=None):
        wall = [0.0]
        est = Estimator()
        est.clock = ClockMonitor(_clock=lambda: wall[0])
        out = {}
        for i in range(90):
            t = 1750.0 + i
            wall[0] = float(i)
            est.update(Snapshot(
                session_elapsed=t, session_time_remaining=max(0.0, 1800.0 - t),
                track_length=7004.0, clock_from=basis, virtual_energy=20.0,
                cars=[CarSnapshot(slot_id=1, place_overall=1,
                                  laps_completed=13 + (t >= crosses),
                                  finished=bool(finished_at and t >= finished_at)),
                      CarSnapshot(slot_id=9, place_overall=8, is_player=True,
                                  laps_completed=11)]))
            out[t] = est.flag_fallen
        return out

    def test_it_falls_on_the_leaders_crossing(self):
        out = self.run_out()
        self.assertFalse(out[1809.0])
        self.assertTrue(out[1810.0])
        self.assertTrue(out[1839.0])

    def test_a_crossing_before_or_right_at_zero_is_not_it(self):
        for crosses in (1790.0, 1801.0):
            self.assertFalse(self.run_out(crosses=crosses)[1839.0])

    def test_never_on_an_estimated_clock(self):
        self.assertFalse(self.run_out("estimated")[1839.0])

    def test_unless_the_game_says_the_leader_finished(self):
        out = self.run_out("estimated", finished_at=1820.0)
        self.assertFalse(out[1819.0])
        self.assertTrue(out[1820.0])

    def test_the_games_word_for_finished(self):
        self.assertFalse(_finished("FSTAT_NONE"))
        self.assertTrue(_finished("FSTAT_FINISHED"))
        self.assertFalse(_finished(0))
        self.assertTrue(_finished(1))


class TestTheJacks(unittest.TestCase):
    """Watkins Glen, 15 Dec 2026: the position jumps while the hose is in."""

    def frames(self):
        t = 3088.0
        while t < 3123.0:
            ve = min(68.0, 18.2 + max(0.0, t - 3090.0) * 2.55)
            yield t, ve, 111.0 - (2.2 if t > 3099.0 else 0.0)
            t += 0.25

    def test_the_tyres_are_learned(self):
        s = ServiceLearner()
        s.update(3080.0, 18.2, True, 27, 60.0, 7.5)
        for t, ve, m in self.frames():
            s.update(t, ve, True, 27, m, 7.5)
        s.update(3124.0, 68.0, True, 27, 140.0, 7.5)
        s.update(3128.0, 68.0, False, 27, 180.0, 7.5)
        self.assertTrue(s.last_visit["kept"], s.last_visit)
        self.assertAlmostEqual(s.last_visit["still"], 35.0, delta=0.6)
        self.assertAlmostEqual(s.measured, 13.4, delta=0.6)

    def test_and_not_charged_to_the_lane(self):
        lane = LaneLossLearner()
        lane.update(3060.0, 27, 0.9, 5000.0, True, 110.0)
        lane._visit["void"] = None
        for t, _, m in self.frames():
            lane.update(t, 27, 0.02, m, True, 110.0)
        self.assertAlmostEqual(lane._visit["still"], 35.0, delta=0.6)


if __name__ == "__main__":
    unittest.main()
