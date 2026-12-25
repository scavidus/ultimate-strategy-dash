"""Wet and dry laps apart, and what a race still to come is planned on.

From the whole simulated races of 24 Dec 2026 (`tools/scenarios.py`).
"""

import os
import sys
import unittest

from usd.app import Engine
from usd.config import Config
from usd.estimator import ConsumptionTracker, Estimator, PaceTracker
from usd.model import CarSnapshot, Snapshot
from usd.sources.rest import share
from usd.strategy import (CarTiming, FuelSettings, cover_price, plan_fastest,
                              plan_stop)
from usd.weather import SHOWER, Sky, pace_ahead

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "tools"))
import scenarios                                                    # noqa: E402


class TestTheSky(unittest.TestCase):
    def test_a_game_that_says_nothing_is_dry(self):
        sky = Sky()
        for t in range(0, 600, 10):
            self.assertFalse(sky.update(t, None, None))
        self.assertFalse(sky.wet or sky.drying or sky.shower or sky.known)

    def test_it_turns_once_and_not_back_on_a_wobble(self):
        sky, turns = Sky(), 0
        for t, wetness in enumerate((0.0, 0.1, 0.16, 0.14, 0.16, 0.12, 0.3)):
            turns += sky.update(t, wetness, 0.3)
        self.assertEqual((turns, sky.wet), (1, True))
        self.assertTrue(sky.update(10, 0.05, 0.0))
        self.assertFalse(sky.wet)

    def test_drying_is_no_rain_and_a_line_that_gets_drier(self):
        sky = Sky()
        sky.update(0, 0.5, 0.4)
        sky.update(10, 0.4, 0.4)
        self.assertFalse(sky.drying)            # it still rains
        sky.update(20, 0.4, 0.0)
        self.assertFalse(sky.drying)            # stopped, no drier yet
        sky.update(30, 0.37, 0.0)
        self.assertTrue(sky.drying)
        sky.update(40, 0.37, 0.2)
        self.assertFalse(sky.drying)            # and it is back

    def test_a_shower_is_wet_in_a_dry_race(self):
        sky = Sky()
        for t in range(0, 1200, 10):
            sky.update(t, 0.0, 0.0)
        sky.update(1200, 0.4, 0.4)
        self.assertTrue(sky.shower)
        started_wet = Sky()
        for t in range(0, 1200, 10):
            started_wet.update(t, 0.4, 0.4)
        self.assertFalse(started_wet.shower)

    def test_a_share_is_from_nought_to_one(self):
        self.assertEqual([share(x) for x in (0, 0.4, 1, 7, -1, None, "x")],
                         [0.0, 0.4, 1.0, None, None, None, None])


class TestThePaceAhead(unittest.TestCase):
    def test_a_drying_line_is_planned_dry(self):
        self.assertEqual(pace_ahead(3600, 150, 0.9, True, False), 0.9)

    def test_a_shower_lasts_half_an_hour(self):
        self.assertEqual(pace_ahead(SHOWER - 1, 150, 0.9, False, True), 1.0)
        far = pace_ahead(20 * 3600, 150, 0.9, False, True)
        self.assertTrue(0.9 < far < 0.91)

    def test_rain_all_race_stays_rain(self):
        self.assertEqual(pace_ahead(7200, 150, 0.9, False, False), 1.0)

    def test_nothing_known_changes_nothing(self):
        self.assertEqual(pace_ahead(7200, 150, None, True, True), 1.0)


class TestTheLaps(unittest.TestCase):
    def car(self, laps, last):
        return CarSnapshot(slot_id=1, laps_completed=laps, last_lap_time=last,
                           best_lap_time=90.0)

    def test_wet_and_dry_laps_are_apart(self):
        t = PaceTracker()
        for n in range(6):
            t.update(self.car(n, 100.0))
        t.turn(True)
        self.assertEqual(t.pace, 100.0)         # until there is a wet lap
        t.update(self.car(6, 108.0))            # half of it dry
        self.assertFalse(t.laps)
        t.update(self.car(7, 113.0))
        self.assertEqual((t.pace, t.other_pace), (113.0, 100.0))
        t.turn(False)
        self.assertEqual(t.pace, 100.0)         # at once

    def test_so_is_the_burn(self):
        t, level = ConsumptionTracker(), 100.0
        for n in range(5):
            t.update(self.car(n, 100.0), level)
            level -= 4.0
        t.turn(True)
        self.assertEqual(t.per_lap, 4.0)
        for n in range(5, 9):
            t.update(self.car(n, 113.0), level)
            level -= 3.6
        self.assertAlmostEqual(t.per_lap, 3.6)
        t.turn(False)
        self.assertEqual(t.per_lap, 4.0)

    def test_who_has_no_dry_lap_gets_the_others_ratio(self):
        est = Estimator()

        def frame(t, lap, mine, theirs, wetness):
            est.update(Snapshot(
                session_elapsed=t, session_time_remaining=9000 - t,
                track_length=5000.0, virtual_energy=80.0, fuel_ratio=1.0,
                wetness=wetness, raining=0.0, cars=[
                    CarSnapshot(slot_id=1, place_overall=1, laps_completed=lap,
                                last_lap_time=theirs),
                    CarSnapshot(slot_id=9, is_player=True, place_overall=2,
                                laps_completed=min(lap, 4), last_lap_time=mine,
                                in_pits=lap > 4)]))
        for n in range(5):
            frame(n * 107, n, 110.0, 105.0, 0.5)
        # The leader laps in the dry; you are in the pits meanwhile.
        for n in range(5, 9):
            frame(428 + (n - 4) * 94.5, n, 0.0, 94.5, 0.0)
        self.assertAlmostEqual(est.pace[1].pace, 94.5)
        self.assertAlmostEqual(est.pace[9].pace, 110.0 * 0.9)


class TestTheNormalBurnInTheWet(unittest.TestCase):
    def test_a_wet_lap_is_not_a_saving_lap(self):
        from tests.test_burns import NS
        engine = Engine(Config(source="rest", log_races=False))

        def normal(burn, wet):
            est = NS(limit_per_lap=burn, limit_unit="%VE", my_class="GT3",
                     session_elapsed=1000.0, energy_provisional=False,
                     limit_samples=5, burn_ratio=None, wet=wet)
            return engine._normal_burn(est, NS(track_name="New Track",
                                               session_type="RACE1"))
        normal(4.0, False)
        self.assertEqual(normal(3.6, True), 3.6)
        self.assertEqual(normal(3.5, True), 3.6)     # that one is saving
        kept = engine.learned.data["normal_burn"]
        self.assertEqual(kept["New Track|GT3|%VE"], [4.0])
        self.assertEqual(kept["New Track|GT3|%VE|wet"], [3.6])

    def test_the_games_figure_does_where_there_is_no_other(self):
        from tests.test_burns import NS
        engine = Engine(Config(source="rest", log_races=False))
        est = NS(limit_per_lap=3.5, limit_unit="L", my_class="LMP2_ELMS",
                 session_elapsed=1000.0, energy_provisional=False,
                 limit_samples=1, burn_ratio=None, wet=False)
        snap = NS(track_name="New Track", session_type="RACE1")
        engine._burns_before(est, snap)
        engine._game_burn = 3.6
        self.assertEqual((engine._normal_burn(est, snap), engine.normal_from),
                         (3.6, "game"))
        engine._game_burn = 7.2                 # another kind of event
        self.assertEqual(engine._normal_burn(est, snap), 0.0)


class TestASaveHasToBeWorthIt(unittest.TestCase):
    def plan(self, **kw):
        me = CarTiming(lap_fraction=0.5, lap_time=100.0, laps_done=3)
        return plan_fastest(
            now=300.0, time_remaining=7000.0, me=me,
            leader=CarTiming(lap_fraction=0.5, lap_time=100.0),
            fuel_now=96.0, i_am_leader=True, seed=1, settings=FuelSettings(
                fuel_per_lap=2.9, tank_capacity=100.0, reserve=0.5,
                refuel_rate=2.5, pit_lane_loss=30.0, normal_per_lap=2.9),
            **kw).strategy

    def test_a_clear_win_is_called_and_a_narrow_one_is_not(self):
        g = self.plan()
        self.assertTrue(g.following_save)
        won = -g.options[g.best].net_seconds
        self.assertTrue(self.plan(wins_by=won / 4).following_save)
        self.assertFalse(self.plan(wins_by=won + 1.0).following_save)

    def test_nor_one_that_leaves_too_many_stops(self):
        left = self.plan().stops_left
        self.assertTrue(self.plan(max_save_stops=left).following_save)
        if left:
            self.assertFalse(self.plan(max_save_stops=left - 1).following_save)

    def test_the_price_of_one_lap_more(self):
        me = CarTiming(lap_fraction=0.0, lap_time=100.0)
        s = FuelSettings(fuel_per_lap=4.0, tank_capacity=100.0, refuel_rate=2.5,
                         pit_lane_loss=30.0)
        saving, stop = cover_price(26, 100.0, me, s, 3.5, 0.08)
        self.assertAlmostEqual(saving, 9.6, delta=0.1)      # 4.6% of 26 laps
        self.assertGreater(stop, 30.0)
        self.assertIsNone(cover_price(24, 100.0, me, s, 3.5, 0.08))  # reaches
        self.assertIsNone(cover_price(30, 100.0, me, s, 3.5, 0.08))  # never


class TestNeverShort(unittest.TestCase):
    """The owner, 24 Dec 2026: running short must never happen."""

    def plan(self, **settings):
        s = FuelSettings(**{**dict(fuel_per_lap=3.0, tank_capacity=100.0,
                                   reserve=1.0, pit_lane_loss=30.0), **settings})
        return plan_stop(now=0.0, time_remaining=2000.0,
                         leader=CarTiming(0.5, 100.0), me=CarTiming(0.5, 100.0),
                         fuel_now=10.0, settings=s, sigma_leader=0.0,
                         sigma_me=0.0, mc_runs=50, seed=3)

    def test_both_fills_hold_the_race_driven_hard(self):
        now, hard = self.plan(), self.plan(safe_per_lap=3.4)
        for fill, laps in ((hard.fill_to, hard.recommended_laps),
                           (hard.fill_to_exact, hard.laps_to_flag)):
            run = laps - hard.laps_before_stop - 0.05
            self.assertGreaterEqual(fill, run * 3.4 + 0.9)
        self.assertGreater(hard.fill_to, now.fill_to)
        self.assertEqual(hard.laps_to_flag, now.laps_to_flag)
        self.assertEqual(hard.strategy.stops_left, now.strategy.stops_left)
        last = hard.strategy.last_stop
        self.assertGreater(last.fill_to, now.strategy.last_stop.fill_to)

    def test_the_laps_beside_it_are_not_flattered(self):
        now, hard = self.plan(), self.plan(safe_per_lap=3.4)
        self.assertEqual(hard.fill_laps, now.fill_laps)

    def test_never_over_the_tank(self):
        self.assertLessEqual(self.plan(safe_per_lap=9.0).fill_to, 100.0)

    def test_a_wet_track_that_may_quicken(self):
        self.assertAlmostEqual(self.plan(safe_more_laps=1).fill_to
                               - self.plan().fill_to, 3.0, delta=0.01)

    def test_saving_to_skip_a_stop_aims_to_keep_the_reserve(self):
        from usd.strategy import saving_target
        s = FuelSettings(fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0,
                         pit_lane_fuel=0.3)
        self.assertAlmostEqual(saving_target(77.0, 20.0, s, 3.5), 3.8)
        # Near the least it may ask for: what can be kept of it, ...
        self.assertAlmostEqual(saving_target(76.5, 20.0, s, 3.8), 3.8)
        # ...and never less than what the laps-left tile leaves out.
        self.assertAlmostEqual(saving_target(76.0, 20.0, s, 3.8), 3.785)

    def test_the_hardest_five_laps_are_remembered(self):
        from usd.estimator import ConsumptionTracker
        from usd.model import CarSnapshot
        t, level = ConsumptionTracker(), 100.0
        for lap, burn in enumerate([0.0, 3.0] + [3.4] * 5 + [2.9] * 9):
            level -= burn
            t.update(CarSnapshot(slot_id=1, driver="", vehicle="", car_class="GT3",
                                 laps_completed=lap), level)
        self.assertAlmostEqual(t.per_lap, 2.9)
        self.assertAlmostEqual(t.hardest, 3.4)
        t.new_session()
        self.assertIsNone(t.hardest)

    def class_of(self, burns, cls="GT3", rivals_class="GT3"):
        """An estimator that has seen eight laps of you and of others."""
        e = Estimator()
        for lap in range(9):
            cars = [CarSnapshot(slot_id=i, driver="", vehicle="", is_player=i == 0,
                                car_class=cls if i == 0 else rivals_class,
                                place_overall=i + 1, laps_completed=lap,
                                energy_pct=100.0 - lap * b)
                    for i, b in enumerate([3.0] + burns)]
            e.update(Snapshot(session_elapsed=100.0 * lap, track_length=5000.0,
                              session_time_remaining=3000.0, cars=cars))
        return e

    def test_the_class_says_what_a_lap_can_cost(self):
        self.assertAlmostEqual(self.class_of([3.1, 3.2, 3.3]).class_burn(), 3.3)
        # Two are too few to go by, and another class says nothing of yours.
        self.assertEqual(self.class_of([3.1, 3.2]).class_burn(), 0.0)
        self.assertEqual(self.class_of([9.0] * 4, rivals_class="Hyper")
                         .class_burn(), 0.0)
        # One in ten may be a wild one.
        self.assertAlmostEqual(
            self.class_of([3.1] * 10 + [3.2, 9.0]).class_burn(), 3.2)

    def test_the_last_fill_allows_for_what_the_class_burns(self):
        from types import SimpleNamespace
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        est = SimpleNamespace(limit_capacity=100.0)
        for others, fill in ((0.0, 3.12), (3.0, 3.12), (3.3, 3.3), (9.0, 3.6)):
            eng.estimator.class_burn = lambda: others
            self.assertAlmostEqual(eng._fill_burn(est, 3.12), fill)
        # In litres: a class burn is a share of the tank.
        eng.estimator.class_burn = lambda: 4.0
        self.assertAlmostEqual(
            eng._fill_burn(SimpleNamespace(limit_capacity=75.0), 2.6), 3.0)


class TestWholeRaces(unittest.TestCase):
    """The short ones, looked at less often. All of them: tools/scenarios.py."""

    def drive(self, name):
        race = next(r for r in scenarios.RACES if r["name"].startswith(name))
        out = scenarios.drive(race, 0, every=120, mc_runs=300)
        self.assertIsNone(out["dry"], out)
        return out

    def test_a_drying_track_takes_one_stop(self):
        out = self.drive("W03")
        self.assertEqual(out["stops"], 1, out)
        self.assertLess(out["vs_flat"], 10.0)

    def test_the_odds_go_over_to_the_wet_figures_with_the_rain(self):
        from unittest import mock
        from usd import app
        asked = []

        def note(remaining, wet, real=app.drift_for):
            asked.append((remaining, wet))
            return real(remaining, wet)
        with mock.patch.object(app, "drift_for", note):
            self.drive("W01")                       # an hour, rain from 20'
        self.assertFalse(any(wet for left, wet in asked if left > 41 * 60))
        self.assertTrue(all(wet for left, wet in asked if 0 < left < 35 * 60))

    def test_a_race_that_fits_the_tank_is_not_saved_in(self):
        out = self.drive("N01")
        self.assertEqual((out["stops"], out["saving"]), (0, 0.0))

    def test_an_obligatory_stop_is_made_once(self):
        self.assertEqual(self.drive("R01")["stops"], 1)


if __name__ == "__main__":
    unittest.main()
