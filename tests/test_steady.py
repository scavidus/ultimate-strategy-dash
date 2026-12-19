"""What the watch-along at Spa (16 Dec 2026) showed: the dash must not jump."""
import math
import time
import unittest
from dataclasses import replace
from types import SimpleNamespace

from lmufuel.app import Engine, Readout
from lmufuel.config import Config
from lmufuel.energy import ServiceLearner
from lmufuel.estimator import Estimate, LaneLossLearner
from lmufuel.learned import LearnedStore
from lmufuel.render import advice, fill_view, lap_number
from lmufuel.sources.rest import USAGE_PATH, parse_expected_usage
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
from lmufuel.ui import BAD, pill_colour
from tests.test_sources import SESSION, FakeRest

SPA = dict(tank_capacity=100.0, reserve=1.0, refuel_rate=2.5,
           pit_lane_loss=29.0, pit_lane_fuel=0.3, pit_loss_sigma=5.0,
           other_service_time=13.0)


def plan(laps=5, energy=76.4, burn=4.7, remaining=2950.0, **kw):
    """Spa, lap 5 of 27 or 28: one stop, its window not open yet."""
    return plan_stop(
        now=1000.0, time_remaining=remaining,
        leader=CarTiming(0.5, 128.0, 1, 60.0, laps_done=laps),
        me=CarTiming(0.0, 137.0, laps_done=laps), fuel_now=energy,
        settings=FuelSettings(fuel_per_lap=burn, **SPA),
        mc_runs=300, seed=1, **kw)


class TestAMissedAnswer(unittest.TestCase):
    def test_no_clock_is_no_reading(self):
        src = FakeRest()
        src.open()
        self.assertIsNotNone(src.read())
        good = src._session
        for bad in ({}, "<HTTP 500>"):
            src._session = bad
            self.assertIsNone(src.read())
        src._session = good
        self.assertIsNotNone(src.read())

    def test_a_timeout_neither(self):
        src = FakeRest()
        src.open()
        src.read()
        get = src.get

        def late(path):
            if path == src.session_path:
                raise TimeoutError("timed out")
            return get(path)
        src.get = late
        self.assertIsNone(src.read())

    def test_the_race_so_far_is_kept(self):
        src = FakeRest()
        src.open()
        eng = Engine(Config(source="rest", log_races=False), source=src)
        eng.poll()
        wiped = []
        eng.estimator._new_session = lambda: wiped.append(1)
        src._session = {}
        eng.poll()
        src._session = dict(SESSION, currentET=19010.0)
        eng.poll()
        self.assertEqual(wiped, [])
        self.assertEqual(eng._last_snapshot.session_elapsed, 19010.0)

    def test_an_empty_session_before_any_clock_still_reads(self):
        src = FakeRest(session={})
        src.open()
        self.assertIsNotNone(src.read())


class TestASlowPageHoldsNothingUp(unittest.TestCase):
    def test_the_levels_do_not_wait_for_the_garage(self):
        src = FakeRest()
        src.open()
        get = src.get

        def slow(path):
            if "standings" not in path and path != src.session_path:
                time.sleep(0.6)
            return get(path)
        src.get = slow
        at = time.monotonic()
        self.assertIsNotNone(src.read())
        self.assertIsNotNone(src.read())
        self.assertLess(time.monotonic() - at, 0.5)
        src._side.join()


class TestWhatTheGameExpects(unittest.TestCase):
    """As it read in the pits at Silverstone, 17 Dec 2026."""

    PAGE = {"expectedUsage": {
        "fuelConsumption": 3.451531171798706, "fuelFractionPerLap": 0.0287,
        "virtualEnergyConsumption": 26869704.0,
        "virtualEnergyFractionPerLap": 0.0370616614818573}}

    def test_it_is_read(self):
        ve, litres = parse_expected_usage(self.PAGE)
        self.assertAlmostEqual(ve, 3.706, places=3)
        self.assertAlmostEqual(litres, 3.452, places=3)

    def test_nothing_is_made_of_nonsense(self):
        for bad in (None, "<HTTP 500>", [], {}, {"expectedUsage": None},
                    {"expectedUsage": {"fuelConsumption": 0.0,
                                       "virtualEnergyFractionPerLap": "x"}}):
            self.assertEqual(parse_expected_usage(bad), (0.0, 0.0))

    def test_it_reaches_the_snapshot_and_outlives_a_missed_answer(self):
        src = FakeRest()
        src.open()
        get, page = src.get, [self.PAGE]

        def answer(path):
            if path == USAGE_PATH:
                if isinstance(page[0], Exception):
                    raise page[0]
                return page[0]
            return get(path)
        src.get = answer
        self.assertAlmostEqual(src.read().expected_energy, 3.706, places=3)
        page[0], src._usage_at = TimeoutError(), -1e9
        self.assertAlmostEqual(src.read().expected_energy, 3.706, places=3)
        page[0], src._usage_at = {}, -1e9
        self.assertEqual(src.read().expected_energy, 0.0)


class TestTheFillBeforeTheWindow(unittest.TestCase):
    def test_a_fill_that_fits_later_is_not_red(self):
        p = plan(energy=86.0, laps=3, remaining=3220.0)
        self.assertFalse(p.is_last_stop)           # stopping now would not do
        self.assertTrue(p.recommended_limited)
        self.assertEqual(p.strategy.stops_left, 1)
        self.assertTrue(p.waiting_covers)
        est = SimpleNamespace(my_laps_completed=3, my_fraction=0.0,
                              fuel_ratio=None, burn_ratio=None, uses_energy=True)
        self.assertNotEqual(fill_view(p, est, advice(p)).tone, "bad")
        self.assertNotEqual(pill_colour(p), BAD)

    def test_a_fill_that_never_fits_is(self):
        # The last lap in the tank, and a full one does not cover the extra lap.
        p = next(q for q in (plan(energy=8.0, remaining=float(s))
                             for s in range(2600, 3200, 10))
                 if q.recommended_limited and q.strategy.stops_left == 1)
        self.assertEqual(p.latest_possible_stop, 1)
        self.assertFalse(p.waiting_covers)
        self.assertEqual(pill_colour(p), BAD)


class TestThePitLapStays(unittest.TestCase):
    def lap(self, energy, **kw):
        return plan(energy=energy, **kw).latest_possible_stop

    def test_a_later_lap_needs_room(self):
        edge = next(e / 100 for e in range(6000, 8000)
                    if self.lap(e / 100) > self.lap(60.0))
        k = self.lap(edge)
        self.assertEqual(self.lap(edge, keep_stop=k - 1, keep_room=0.2), k - 1)
        self.assertEqual(self.lap(edge + 0.25 * 4.7, keep_stop=k - 1,
                                  keep_room=0.2), k)
        # Out of reach it goes at once; and nothing keeps it without end.
        self.assertEqual(self.lap(edge - 0.01, keep_stop=k, keep_room=0.2), k - 1)
        self.assertEqual(self.lap(edge + 4.7, keep_stop=k - 1,
                                  keep_room=math.inf), k - 1)


class TestTheFlagGoesByTheOdds(unittest.TestCase):
    def engine(self, shown):
        eng = Engine(Config(source="rest", log_races=False))
        eng._flag_lap = shown
        return eng

    def shift(self, shown, count, dist, stops=1):
        p = SimpleNamespace(strategy=SimpleNamespace(stops_left=stops),
                            lap_probabilities=dist, laps_to_flag=count)
        return self.engine(shown)._likely_count(p, 5, False)

    def test_the_likelier_lap_is_shown(self):
        # Lap 5.96: 28 on screen, 66% for 27.
        self.assertEqual(self.shift(0, 23, {22: 0.66, 23: 0.34}), -1)
        self.assertEqual(self.shift(0, 22, {22: 0.34, 23: 0.66}), 1)

    def test_the_one_shown_stays_until_clearly_less_likely(self):
        self.assertEqual(self.shift(27, 23, {22: 0.45, 23: 0.55}), -1)
        self.assertEqual(self.shift(27, 23, {22: 0.10, 23: 0.90}), 0)

    def test_not_with_the_last_stop_made(self):
        self.assertEqual(self.shift(0, 23, {22: 0.66, 23: 0.34}, stops=0), 0)

    def test_the_fill_covers_the_extra_lap_all_the_same(self):
        a, b = plan(), plan(count_shift=-1)
        self.assertEqual(b.laps_to_flag, a.laps_to_flag - 1)
        self.assertGreaterEqual(b.recommended_laps, max(
            k for k, p in b.lap_probabilities.items() if p > 0.1))


class TestLapsInTheBox(unittest.TestCase):
    def test_the_line_in_the_lane_moves_no_lap_number(self):
        eng = Engine(Config(source="rest", log_races=False))
        p = plan(laps=19, energy=5.0, remaining=1150.0)

        def frame(pits, t, laps, frac):
            est = replace(Estimate(), in_pits=pits, session_elapsed=t,
                          my_laps_completed=laps, my_fraction=frac)
            return eng._hold_in_the_pits(Readout(ok=True, status="live",
                                                 plan=p, estimate=est))
        before = frame(False, 10.0, 19, 0.97).estimate
        frame(True, 12.0, 19, 0.99)
        box = frame(True, 20.0, 20, 0.01).estimate
        self.assertEqual(lap_number(box, p.laps_to_flag),
                         lap_number(before, p.laps_to_flag))
        self.assertEqual(frame(False, 60.0, 20, 0.05).estimate.my_laps_completed, 20)


class TestAStopTimedAcrossAGap(unittest.TestCase):
    def stop(self, away):
        """Spa's stop: 16 s of fuel, 13 s of tyres, readings every half second."""
        s, t = ServiceLearner(), 100.0
        s.update(t, 3.5, True, 1, 10.0, 5.0)
        for i in range(60):
            t = 103.0 + i * 0.5
            s.update(t, 3.5 + min(29.7, max(0.0, i * 0.5 - 1) * 2.3), True, 1,
                     50.0, 5.0)
        s.update(t + away, 33.2, True, 1, 80.0, 5.0)
        s.update(t + away + 4, 33.2, False, 1, 200.0, 5.0)
        return s

    def test_not_kept_when_the_car_left_unseen(self):
        s = self.stop(3.8)
        self.assertIsNone(s.measured)
        self.assertIn("without a reading", s.last_visit["why"])

    def test_kept_when_it_was_seen(self):
        self.assertIsNotNone(self.stop(0.5).measured)

    def test_nor_is_the_lane(self):
        for away, kept in ((0.5, True), (3.8, False)):
            lane = LaneLossLearner()
            lane.update(0.0, 1, 0.0, 0.0, False, 137.0)
            lane.update(1.0, 2, 0.0, 0.0, False, 137.0)
            lane.update(120.0, 2, 0.9, 6000.0, True, 137.0)
            for i in range(50):
                t = 125.0 + i * 0.5
                lane.update(t, 2, 0.95, 6300.0, True, 137.0)
            lane.update(t + away, 2, 0.97, 6400.0, True, 137.0)
            lane.update(t + away + 5, 2, 0.98, 6500.0, False, 137.0)
            lane.update(190.0, 3, 0.0, 5.0, False, 137.0)
            self.assertEqual(lane.last_attempt["kept"], kept, lane.last_attempt)

    def test_the_old_figures_are_dropped(self):
        import json
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "learned.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"lane_loss": {"Spa": [30.8]},
                           "tyre_change": {"GT3": [9.4]}}, fh)
            store = LearnedStore(path)
            self.assertIsNone(store.tyre_change("GT3"))
            self.assertEqual(store.lane_loss("Spa"), (30.8, 1))


if __name__ == "__main__":
    unittest.main()
