"""Where the other cars are, what their stop still costs, and your own flag.

From the owner's race at Watkins Glen, 16 Dec 2026: 36 laps, no stop.
"""

import unittest
from types import SimpleNamespace

from lmufuel.app import FINISHED, Engine, PitLane, opponent_timing
from lmufuel.config import Config
from lmufuel.estimator import ClockMonitor, Estimator, lap_fraction_of
from lmufuel.model import CarSnapshot, Snapshot

LANE = PitLane(30.0, 30.0, "", True)


class TestTheGamesReferenceLap(unittest.TestCase):
    def test_every_car_is_placed_on_the_games_own_lap(self):
        # Half way round, for a 96 s Hypercar and a 109 s GT3 alike.
        car = CarSnapshot(slot_id=1, time_into_lap=54.5, estimated_lap_time=109.0)
        for pace in (96.0, 109.0):
            self.assertAlmostEqual(lap_fraction_of(car, 5455.0, pace), 0.5)

    def test_a_fast_car_is_not_at_the_line_early(self):
        car = CarSnapshot(slot_id=1, time_into_lap=98.1, estimated_lap_time=109.0)
        self.assertAlmostEqual(lap_fraction_of(car, 5455.0, 96.0), 0.9, places=3)


class TestAStopUnderWay(unittest.TestCase):
    """The leader stops on lap 11: lane, hose, tyres, lane."""

    def setUp(self):
        est = Estimator()
        self.seen = []
        for i in range(0, 1200, 2):
            t = float(i)
            stop = max(0.0, min(80.0, t - 1080.0))       # at 0.8 of lap 11
            run = (t - stop) / 100.0
            energy = 60.0 - 5.0 * run
            if t >= 1100.0:
                energy = min(95.0, energy + (t - 1100.0) * 2.5)
            est.update(Snapshot(
                session_elapsed=t, session_time_remaining=2000.0 - t,
                track_length=5000.0, virtual_energy=80.0, fuel_ratio=1.0, cars=[
                    CarSnapshot(slot_id=1, place_overall=1, laps_completed=int(run),
                                lap_distance=run % 1 * 5000, best_lap_time=100.0,
                                last_lap_time=100.0, in_pits=0 < stop < 80,
                                energy_pct=energy),
                    CarSnapshot(slot_id=9, is_player=True, place_overall=8,
                                laps_completed=int(t / 110), best_lap_time=110.0,
                                lap_distance=t / 110 % 1 * 5000, energy_pct=80.0)]))
            e = est.estimate()
            if t >= 1070:
                self.seen.append((t, 0 < stop < 80, e))

    def test_it_stays_the_stop_it_was(self):
        during = [e for _, pits, e in self.seen if pits]
        self.assertEqual({e.leader_stops_estimated for e in during}, {1})
        self.assertEqual(len({e.leader_stop_margin_laps for e in during}), 1)
        self.assertLess(during[0].leader_stop_spent, 3.0)
        self.assertAlmostEqual(during[-1].leader_stop_spent, 78.0, delta=3.0)

    def test_and_is_gone_on_the_way_out(self):
        out = [e for t, pits, e in self.seen if not pits and t > 1170][-1]
        self.assertEqual((out.leader_stops_estimated, out.leader_stop_spent), (0, 0.0))

    def test_what_is_left_of_it_only_goes_down(self):
        def loss(spent, stops=1):
            return opponent_timing(
                Config(), LANE, 0.4, fraction=0.9, pace=96.0, laps=30,
                stops=stops, uncertain=False, margin=-9.5, per_lap=2.8,
                spent=spent).pit_loss
        self.assertAlmostEqual(loss(0.0) - loss(20.0), 20.0)
        self.assertEqual(loss(500.0), 0.0)
        # With another stop still to come after it, that one is whole.
        self.assertAlmostEqual(2 * (loss(0.0, 2) - loss(20.0, 2)), 20.0)


class TestYourOwnFlag(unittest.TestCase):
    def run_it(self, my_lap_ends=1830.0, place=8, leader_at=1810.0):
        wall = [0.0]
        est = Estimator()
        est.clock = ClockMonitor(_clock=lambda: wall[0])
        out = {}
        for i in range(100):
            t = 1750.0 + i
            wall[0] = float(i)
            cars = [CarSnapshot(slot_id=9, place_overall=place, is_player=True,
                                laps_completed=11 + (t >= my_lap_ends))]
            if place != 1:
                cars.append(CarSnapshot(slot_id=1, place_overall=1,
                                        laps_completed=13 + (t >= leader_at)))
            est.update(Snapshot(
                session_elapsed=t, session_time_remaining=max(0.0, 1800.0 - t),
                track_length=5000.0, clock_from="green seen",
                virtual_energy=20.0, cars=cars))
            out[t] = est.finished
        return out, est

    def test_your_crossing_after_the_leaders_is_the_end(self):
        out, _ = self.run_it()
        self.assertFalse(out[1829.0])
        self.assertTrue(out[1830.0])
        self.assertTrue(out[1849.0])

    def test_a_crossing_before_the_leaders_is_not(self):
        out, _ = self.run_it(my_lap_ends=1806.0)
        self.assertFalse(out[1849.0])

    def test_leading_your_own_crossing_is_both(self):
        out, _ = self.run_it(place=1)
        self.assertFalse(out[1829.0])
        self.assertTrue(out[1830.0])

    def test_nothing_is_planned_after_it_in_the_pits_neither(self):
        engine = Engine(Config(source="rest", log_races=False))
        _, engine.estimator = self.run_it()
        engine._last_snapshot = engine.estimator.last
        engine._prev_live = SimpleNamespace(plan=None)
        engine._last_snapshot.player.in_pits = True
        r = engine.readout()
        self.assertEqual((r.ok, r.status, r.plan), (False, FINISHED, None))


if __name__ == "__main__":
    unittest.main()
