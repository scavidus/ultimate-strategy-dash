"""Saving fuel, measured from how you normally drive (16 Dec 2026).

At Watkins Glen the dash asked for two laps of saving on top of the burn of
the moment. The owner was already saving, so every lap saved moved the target down
again, past what the game's own Save Target at +3 could reach.
"""
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS

from usd.app import Engine
from usd.burns import BURNS, built_in, fits, normal_burn
from usd.config import Config
from usd.learned import LearnedStore
from usd.strategy import CarTiming, FuelSettings, lowest_burn, plan_fastest

GLEN = "Watkins Glen International"
SETTINGS = FuelSettings(
    fuel_per_lap=3.05, tank_capacity=100.0, reserve=1.0, refuel_rate=2.5,
    pit_lane_loss=45.0, pit_lane_fuel=0.3, normal_per_lap=3.05)

# Track lengths in km, for the litres a km below.
KM = {"Algarve International Circuit": 4.653,
      "Autodromo Enzo e Dino Ferrari": 4.909,
      "Autodromo Nazionale Monza": 5.793, "Autódromo José Carlos Pace": 4.309,
      "Bahrain Endurance Circuit": 6.299, "Bahrain International Circuit": 5.412,
      "Bahrain Outer Circuit": 3.543, "COTA National Circuit": 3.702,
      "Circuit de Barcelona": 4.657, "Circuit de Spa-Francorchamps": 7.004,
      "Circuit de Spa-Francorchamps Endurance": 7.004,
      "Circuit de la Sarthe": 13.626, "Circuit of the Americas": 5.513,
      "Daytona International Speedway Road Course": 5.729,
      "Fuji Speedway": 4.563, "Fuji Speedway Classic": 4.526,
      "Grand Prix of Long Beach": 3.167, "Lusail International Circuit": 5.419,
      "Michelin Raceway Road Atlanta": 4.088, "Monza Curva Grande Circuit": 5.8,
      "Paul Ricard - ELMS": 5.842, "Sebring International Raceway": 6.019,
      "Silverstone Grand Prix Circuit - ELMS": 5.891,
      "Silverstone International Circuit": 2.979, GLEN: 5.472}


class TestTheLimit(unittest.TestCase):
    def test_it_is_the_games_save_target(self):
        # The game's own page: 2.86 at +2, so 33 laps normally, 36 at +3.
        self.assertAlmostEqual(lowest_burn(SETTINGS, 2), 2.86, places=2)
        self.assertAlmostEqual(lowest_burn(SETTINGS, 3), 100 / 36)

    def test_saving_does_not_move_it(self):
        for now in (3.05, 2.9, 2.74):
            s = replace(SETTINGS, fuel_per_lap=now)
            self.assertAlmostEqual(lowest_burn(s, 3), 100 / 36)

    def test_no_normal_burn_no_saving(self):
        s = replace(SETTINGS, normal_per_lap=0.0)
        self.assertEqual(lowest_burn(s, 3), s.fuel_per_lap)

    def test_no_plan_ever_asks_for_less(self):
        from usd.strategy import plan_fastest
        followed = 0
        for fuel in (30.0, 55.0, 80.0, 99.0):
            for remaining in range(1500, 9000, 250):
                for now in (3.05, 2.85):
                    s = replace(SETTINGS, fuel_per_lap=now)
                    g = plan_fastest(
                        now=0.0, time_remaining=float(remaining),
                        leader=CarTiming(0.4, 94.5), me=CarTiming(0.3, 109.5),
                        fuel_now=fuel, settings=s, sigma_leader=0.7,
                        sigma_me=0.6, mc_runs=60, seed=1).strategy
                    if g.following_save:
                        followed += 1
                        self.assertGreaterEqual(
                            g.target_per_lap[0], lowest_burn(s, 3) - 1e-5,
                            (fuel, remaining, now))
        self.assertGreater(followed, 5)


class TestTheBuiltInFigures(unittest.TestCase):
    def test_litres_a_km_put_every_session_at_the_right_rate(self):
        # A double-rate event taken for a normal one stands out here.
        for (track, car), rows in BURNS.items():
            for rate, litres, _ in rows:
                per_km = litres / KM[track] / rate
                with self.subTest(track=track, car=car, rate=rate):
                    self.assertGreater(per_km, 0.45)
                    self.assertLess(per_km, 0.72)

    def test_the_rate_is_told_from_what_you_burn(self):
        monza = "Autodromo Nazionale Monza"
        self.assertAlmostEqual(built_in(monza, "GT3", "%VE", 3.9), 3.98)
        self.assertGreater(built_in(monza, "GT3", "%VE", 7.8), 8.0)

    def test_a_rate_never_driven_there_is_worked_out(self):
        sarthe = built_in("Circuit de la Sarthe", "GT3", "L", 15.5)
        self.assertAlmostEqual(sarthe, 2 * 8.11)

    def test_litres_follow_the_energy_figure_of_today(self):
        # The same litres were 2.13 %VE at one event and 3.25 at another.
        beach = "Grand Prix of Long Beach"
        self.assertAlmostEqual(
            built_in(beach, "GT3", "%VE", 2.6, 0.8), 2.09 / 0.8)

    def test_a_car_without_energy_is_in_litres(self):
        self.assertAlmostEqual(built_in(
            "Circuit de Spa-Francorchamps Endurance", "LMP2", "L", 3.4), 3.53)

    def test_an_unknown_track_has_none(self):
        self.assertIsNone(built_in("Nowhere", "GT3", "%VE", 3.0, 1.0))
        self.assertIsNone(built_in(GLEN, "GT3", "% tank", 3.0, 1.0))

    def test_the_hardest_saving_asked_for_still_fits(self):
        # From a 33-lap tank at Watkins to an 11-lap one at Le Mans.
        for normal in (3.05, 9.0):
            s = replace(SETTINGS, normal_per_lap=normal, fuel_per_lap=normal)
            self.assertTrue(fits(normal, lowest_burn(s, 3)), normal)
        self.assertFalse(fits(8.2, 4.1))
        self.assertFalse(fits(3.05, 0.0))


class TestYourOwnTakesOver(unittest.TestCase):
    def test_the_built_in_figure_is_only_the_start(self):
        self.assertEqual(normal_burn([], 3.05, 2.8), (3.05, "built in"))
        own = [3.00, 3.01, 2.99]
        self.assertEqual(normal_burn(own, 3.05, 2.8), (3.01, "own"))

    def test_one_race_spent_saving_does_not_become_the_norm(self):
        self.assertEqual(normal_burn([2.76], 3.05, 2.8), (3.05, "built in"))
        self.assertEqual(normal_burn([2.76, 3.02, 2.8], None, 2.8), (3.02, "own"))

    def test_today_lifts_it_but_never_lowers_it(self):
        self.assertEqual(normal_burn([], 3.05, 3.12)[0], 3.12)
        self.assertEqual(normal_burn([], 3.05, 2.75)[0], 3.05)

    def test_nothing_known(self):
        self.assertEqual(normal_burn([], None, 3.0), (0.0, ""))
        # Another kind of event: not a norm for this one.
        self.assertEqual(normal_burn([8.2, 8.3], None, 4.1), (0.0, ""))


class TestTheEngine(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(Config(source="rest", log_races=False))

    def burn(self, per_lap, track="New Track", elapsed=1000.0, samples=5,
             session="RACE1", wet=False):
        est = NS(limit_per_lap=per_lap, limit_unit="%VE", my_class="GT3",
                 session_elapsed=elapsed, energy_provisional=False,
                 limit_samples=samples, burn_ratio=None, wet=wet)
        return self.engine._normal_burn(
            est, NS(track_name=track, session_type=session))

    def test_a_new_track_asks_for_nothing_until_the_next_session(self):
        self.assertEqual(self.burn(3.0), 0.0)
        self.assertEqual(self.burn(2.8, elapsed=1500.0), 0.0)
        # Practice was enough: in the race it is known, and the highest.
        self.assertEqual(self.burn(2.8, elapsed=100.0, session="RACE2"), 3.0)
        self.assertEqual(self.engine.normal_from, "own")

    def test_the_first_laps_do_not_count(self):
        self.burn(3.4, samples=2)
        self.assertEqual(self.engine.learned.normal_burn("New Track|GT3|%VE"), [])

    def test_a_known_track_starts_from_the_built_in_figure(self):
        self.assertEqual(self.burn(2.8, track=GLEN), 3.05)
        self.assertEqual(self.engine.normal_from, "built in")

    def test_one_figure_a_session_is_kept(self):
        store = LearnedStore()
        for new, v in ((True, 3.0), (False, 3.05), (True, 2.9)):
            store.note_normal_burn("k", v, new=new)
        self.assertEqual(store.normal_burn("k"), [3.05, 2.9])


class TestOffAStep(unittest.TestCase):
    def test_a_burn_of_whole_steps_is_left_out(self):
        """2.647 was 9 steps of an LMP2's fuel reading, for a lap of 2.58."""
        from usd.burns import off_a_step
        step = 75.0 / 255
        self.assertEqual(off_a_step([2.647, 2.535], step), [2.535])
        self.assertEqual(off_a_step([2.647], step), [2.647])    # all there is
        self.assertEqual(off_a_step([2.78, 3.096], 0.0), [2.78, 3.096])


class TestTheCallIsSteady(unittest.TestCase):
    """It went from "save" to "one stop" and back 24 times in 18 minutes."""

    repair = 0.0        # seconds of damage booked at the next stop

    def setUp(self):
        self.engine = Engine(Config(source="rest", log_races=False))

    def plan(self, now, remaining, laps_done=5):
        return self.engine._steady_plan(
            now=now, time_remaining=remaining, leader=CarTiming(0.4, 94.5, 1, 34.0),
            me=CarTiming(0.3, 109.5, laps_done=laps_done), fuel_now=96.0,
            settings=FuelSettings(
                fuel_per_lap=3.1, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=29.0,
                pit_exit_fraction=0.05, pit_lane_fuel=0.3, normal_per_lap=3.1),
            sigma_leader=0.7, sigma_me=0.6, mc_runs=60, seed=1,
            max_save_laps=3.0).strategy

    def test_a_save_is_called_once_it_has_stood_for_a_minute(self):
        self.assertFalse(self.plan(0.0, 7100.0).following_save)
        self.assertFalse(self.plan(59.0, 7100.0).following_save)
        self.assertTrue(self.plan(61.0, 7100.0).following_save)

    def test_a_save_is_asked_for_from_the_grid(self):
        """A race won from P16 without a stop was planned with one, until the
        laps to save on were half gone (26 Dec 2026)."""
        self.assertTrue(self.plan(0.0, 3400.0, laps_done=0).following_save)

    def test_one_called_off_the_opening_lap_is_judged_again(self):
        """A race was saved for a lap that the next lap's pace ruled out (a
        simulated 44 minutes at Monza, 25 Dec 2026)."""
        self.engine._first_lap_pace = True
        self.assertTrue(self.plan(0.0, 3400.0, laps_done=1).following_save)
        self.assertFalse(self.engine._covering)
        self.engine._first_lap_pace = False
        self.assertFalse(self.plan(20.0, 4200.0).following_save)
        self.assertFalse(self.plan(30.0, 3400.0).following_save)
        self.assertTrue(self.plan(91.0, 3400.0).following_save)

    def test_it_stands_while_it_is_judged(self):
        """Dropped at the end of the first full lap and called again a minute
        on: "pit in", and SET +4 to +2, for no stop (26 Dec 2026)."""
        self.engine._first_lap_pace = True
        self.assertTrue(self.plan(0.0, 3400.0, laps_done=1).following_save)
        self.engine._first_lap_pace = False
        for now in (1.0, 20.0, 59.0, 62.0, 90.0, 200.0):
            self.assertTrue(self.plan(now, 3400.0).following_save, now)

    def test_the_lap_time_of_the_grid_stands_through_the_opening_lap(self):
        from types import SimpleNamespace as NS
        lmu = NS(others_fuel_unseen=False)
        def after(pace, snap=lmu, wet=False, opening=True):
            est = NS(my_laps_completed=1, my_pace=pace, wet=wet,
                     my_pace_opening=opening)
            self.engine._pace_from_the_grid(
                NS(my_laps_completed=0, my_pace=100.0), lmu)
            self.engine._pace_from_the_grid(est, snap)
            return est.my_pace
        self.assertEqual(after(95.2), 100.0)
        self.assertEqual(after(103.0), 103.0)   # never quicker than it looks
        self.assertEqual(after(80.0), 80.0)     # not this car's
        self.assertEqual(after(95.2, opening=False), 95.2)
        self.assertEqual(after(95.2, wet=True), 95.2)
        self.assertEqual(after(95.2, NS(others_fuel_unseen=True)), 95.2)

    def test_a_lap_saved_for_stays_when_the_tank_just_reaches_it(self):
        """Half a step of fuel either way and SET went from +3 to +2 and back,
        five times in half a minute (a replay of 26 Dec 2026)."""
        eng = self.engine
        s = FuelSettings(fuel_per_lap=2.3, tank_capacity=75.0, reserve=1.0,
                         refuel_rate=1.0, refuel_overhead=3.0, pit_lane_loss=29.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3,
                         normal_per_lap=2.535, repair_time=self.repair)
        def reach(now, burn, odds):
            kw = dict(time_remaining=1950.0, leader=CarTiming(0.4, 96.0, 12),
                      me=CarTiming(0.3, 100.0, laps_done=11), fuel_now=51.0,
                      settings=replace(s, fuel_per_lap=burn), sigma_leader=0.2,
                      sigma_me=0.2, mc_runs=60, seed=1, save_cost=0.08)
            plan = replace(plan_fastest(now=now, max_save_laps=3.0, **kw),
                           extra_lap_probability=odds)
            eng._cover_lap = 11 + plan.laps_to_flag + 1
            eng._cover_odds, eng._cover_at = odds, now
            got = eng._cover_the_lap(plan, now, 3.0, kw)
            return got and got.laps_to_reach - plan.laps_to_flag
        eng._covering = True
        flag = plan_fastest(now=0.0, max_save_laps=3.0, time_remaining=1950.0,
                            leader=CarTiming(0.4, 96.0, 12),
                            me=CarTiming(0.3, 100.0), fuel_now=51.0,
                            settings=s, mc_runs=60, seed=1).laps_to_flag
        edge = (51.0 - s.reserve) / (flag + 1 - 0.3)
        for i, off in enumerate((0.03, -0.03, 0.03, -0.03)):
            self.assertEqual(reach(float(i), edge + off, 0.19), 1, off)
        # Its odds as good as gone, it goes, whether or not the tank does it.
        for off in (0.03, -0.03):
            eng._covering = True
            self.assertIsNone(reach(10.0, edge + off, 0.0))
        # Never begun for a tank that does it by itself.
        eng._covering = False
        self.assertIsNone(reach(20.0, edge - 0.03, 0.19))

    def test_a_waiting_repair_changes_no_plan_without_a_stop(self):
        """25 s of damage from the first lap: a race of 31 laps was planned as
        30, and nothing was saved for a lap more (26 Dec 2026)."""
        self.repair = 25.0
        self.test_a_lap_saved_for_stays_when_the_tank_just_reaches_it()
        self.test_the_flag_is_the_likely_one_with_no_stop_to_come()

    def test_the_flag_is_the_likely_one_with_no_stop_to_come(self):
        """21 laps were shown at 27%, 20 at 72%, as the leader may not stop:
        the seconds in it moved the lap, and SET +3 (26 Dec 2026)."""
        s = FuelSettings(fuel_per_lap=2.298, tank_capacity=75.0, reserve=1.0,
                         refuel_rate=1.0, refuel_overhead=3.0, pit_lane_loss=29.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3,
                         normal_per_lap=2.535, repair_time=self.repair)
        for remaining in range(1900, 2000, 10):
            p = plan_fastest(
                now=0.0, max_save_laps=3.0, settings=s,
                time_remaining=float(remaining),
                leader=CarTiming(0.4, 95.0, 1, 30.0, True, 0, 0.0, 0.7),
                me=CarTiming(0.3, 100.0, laps_done=11), fuel_now=54.0,
                sigma_leader=0.8, sigma_me=0.8, mc_runs=300, seed=1,
                save_cost=0.08, stay_out_chance=0.05)
            self.assertEqual(p.strategy.stops_left, 0)
            odds = p.lap_probabilities
            likely = max(odds, key=odds.get)
            if odds[likely] > 0.55:
                self.assertEqual(p.laps_to_flag, likely, remaining)

    def near_the_end(self, fuel, now=0.0, fraction=0.3, laps=2):
        """`laps` crossings to the flag at 2.4 L a lap."""
        s = FuelSettings(fuel_per_lap=2.4, tank_capacity=75.0, reserve=1.0,
                         refuel_rate=2.4, refuel_overhead=3.0, pit_lane_loss=29.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3,
                         normal_per_lap=2.4)
        return self.engine._steady_plan(
            now=now, time_remaining=(laps - fraction) * 100.0 - 40.0,
            leader=CarTiming(fraction + 0.02, 100.0, laps_done=29),
            me=CarTiming(fraction, 100.0, laps_done=29), fuel_now=fuel,
            settings=s, sigma_leader=0.2, sigma_me=0.2, mc_runs=200, seed=1,
            max_save_laps=3.0, save_cost=0.08, stay_out_chance=0.05)

    def test_one_step_of_the_reading_is_no_stop(self):
        """PIT THIS LAP for 27 s, two laps from a flag reached with 0.6 L
        (Watkins Glen, 26 Dec 2026)."""
        need = 1.7 * 2.4
        p = self.near_the_end(need + 0.5)
        self.assertEqual((p.laps_to_flag, p.strategy.stops_left), (2, 0))
        for now in (1.0, 30.0):
            p = self.near_the_end(need + 0.05, now)
            self.assertEqual(p.strategy.stops_left, 0)
            self.assertAlmostEqual(p.fuel_now, need + 0.05)
            self.assertAlmostEqual(p.left_at_flag, 0.05, delta=1e-3)
            self.assertLess(p.burn_that_does, 2.4)          # so it is red
        # For real: it stands for a minute, and there is a save, or a stop.
        g = self.near_the_end(need + 0.05, 62.0).strategy
        self.assertTrue(g.stops_left == 1 or g.only_if_saving)

    def test_a_little_saving_spares_the_last_stop_at_once(self):
        """There is no minute for a save to stand in the last laps: 1 to 6%
        would have spared every needless stop there (27 Dec 2026)."""
        from usd.render import goal_view
        for fraction, laps in ((0.3, 3), (0.3, 2), (0.9, 2)):
            rest = laps - fraction
            for save, stops in ((0.02, 0), (0.045, 0), (0.06, 1), (0.15, 1)):
                self.setUp()
                fuel = rest * 2.4 * (1.0 - save) + 0.3
                p = self.near_the_end(fuel, fraction=fraction, laps=laps)
                g = p.strategy
                if not stops:
                    est = NS(my_laps_completed=29, my_fraction=fraction,
                             limit_unit="L", limit_recent=(2.4, 6), in_pits=False)
                    goal = goal_view(p, est)
                    self.assertEqual((goal.title, goal.tone),
                                     ("no stop if you save", "save"))
                self.assertEqual((g.stops_left, g.only_if_saving),
                                 (stops, not stops), (fraction, laps, save))

    def test_a_real_shortage_is_a_stop_at_once(self):
        self.near_the_end(1.7 * 2.4 + 0.5)
        p = self.near_the_end(1.7 * 2.4 - 0.01, 1.0)
        self.assertEqual(p.strategy.stops_left, 1)

    def test_it_is_called_while_it_can_still_be_made(self):
        self.near_the_end(1.7 * 2.4 + 0.5)
        p = self.near_the_end(1.25 * 2.4 + 0.05, 1.0, fraction=0.75)
        self.assertEqual(p.strategy.stops_left, 1)

    def test_no_stop_on_the_last_lap(self):
        for fuel in (1.9, 1.2):         # 1.68 to the flag: enough, and not
            p = self.near_the_end(fuel, laps=1)
            self.assertEqual((p.laps_to_flag, p.strategy.stops_left), (1, 0), fuel)
            self.assertLess(p.burn_that_does, 2.4)

    def test_a_flicker_starts_the_minute_again(self):
        self.plan(0.0, 7100.0)
        self.plan(40.0, 9000.0)                 # out of reach: no save
        self.assertFalse(self.plan(61.0, 7100.0).following_save)

    def test_it_goes_at_once_when_it_is_out_of_reach(self):
        self.plan(0.0, 7100.0)
        self.assertTrue(self.plan(61.0, 7100.0).following_save)
        self.assertFalse(self.plan(62.0, 9000.0).following_save)


class TestTheGamesOwnPlusThree(unittest.TestCase):
    """Watkins Glen, 16 Dec 2026: 85.58% aboard, flag on lap 36. The game's
    +3 made it without a stop; the dash said to pit on lap 35."""

    def follow(self, remaining, fuel=85.58, my_frac=0.096, now_burn=2.80,
               sigma=0.5):
        engine = Engine(Config(source="rest", log_races=False))
        s = replace(SETTINGS, fuel_per_lap=now_burn, normal_per_lap=3.05)
        for now in (0.0, 61.0):
            p = engine._steady_plan(
                now=now, time_remaining=remaining, fuel_now=fuel, settings=s,
                leader=CarTiming(0.04, 95.4), me=CarTiming(my_frac, 110.2, laps_done=5),
                sigma_leader=sigma, sigma_me=sigma, mc_runs=400, seed=1,
                stay_out_chance=0.05, max_save_laps=3.0)
        return p

    def test_a_flag_plus_three_reaches_takes_no_stop(self):
        p = self.follow(3305.0)
        self.assertEqual(p.laps_to_flag, 31)            # lap 36, from lap 5
        self.assertEqual(p.strategy.stops_left, 0)
        self.assertAlmostEqual(p.strategy.limit_per_lap, 85.58 / 30.9, places=1)

    def test_the_lap_after_it_is_still_out_of_reach(self):
        self.assertEqual(self.follow(3440.0).strategy.stops_left, 1)

    def odds(self, low, high, **kw):
        """A race whose extra lap, without a stop, is this likely."""
        from usd.strategy import lap_count_distribution
        for remaining in range(3300, 3345):
            dist = lap_count_distribution(
                0.0, float(remaining), CarTiming(0.04, 95.4),
                CarTiming(0.096, 110.2), 1.5, 1.5, my_stop_delays={},
                runs=400, seed=1)
            extra = sum(v for k, v in dist.items() if k > 31)
            if low < extra < high:
                return float(remaining)
        self.fail("no such race")

    def test_an_extra_lap_that_may_not_come_is_decided_later(self):
        # A stop can still be made thirty laps from now, so one chance in
        # five of a lap more is no reason to plan it yet.
        p = self.follow(self.odds(0.12, 0.28), sigma=1.5)
        self.assertEqual((p.strategy.stops_left, p.laps_to_flag), (0, 31))
        self.assertGreater(p.extra_lap_probability, 0.05)
        # And the screen says what happens if it does come.
        from usd.render import goal_view
        from tests.test_strategy_panel import estimate
        goal = goal_view(p, estimate(laps_done=5))
        self.assertEqual(goal.lap, "finish lap 36")
        # At the end of the likely last lap, not a lap sooner: the tank holds it.
        self.assertEqual(p.latest_possible_stop, 31)
        self.assertIn("extra lap: pit lap 36", goal.note)

    def no_stops(self, fuel):
        """The odds of a lap more, in every race here planned without a stop."""
        from usd.strategy import plan_fastest
        odds = []
        for tenths in range(600, 2200, 10):
            p = plan_fastest(
                now=0.0, time_remaining=tenths / 10.0, fuel_now=fuel,
                leader=CarTiming(0.04, 95.4), me=CarTiming(0.1, 110.2),
                settings=replace(SETTINGS, fuel_per_lap=2.80), seed=1,
                sigma_leader=1.5, sigma_me=1.5, mc_runs=200,
                stay_out_chance=0.05, max_save_laps=3.0)
            if p.strategy.stops_left == 0 and p.laps_to_reach == p.laps_to_flag:
                odds.append(p.extra_lap_probability)
        self.assertTrue(odds)
        return odds

    def test_on_the_last_lap_you_can_stop_on_it_is_covered(self):
        self.assertLessEqual(max(self.no_stops(4.2)), 0.05)

    def test_with_a_lap_more_in_the_tank_it_waits(self):
        # Two crossings on: the stop can be made a lap from now as well.
        odds = self.no_stops(5.9)
        self.assertGreater(max(odds), 0.05)
        self.assertLessEqual(max(odds), 0.35)

    def test_the_ratio_does_not_bend_a_known_burn(self):
        for ratio in (0.97, 0.98, 0.99):
            self.assertEqual(built_in(GLEN, "GT3", "%VE", 2.77, ratio), 3.05)

    def test_three_races_spent_saving_do_not_become_the_norm(self):
        self.assertEqual(normal_burn([2.77, 2.76, 2.78], 3.05, 2.77),
                         (3.05, "built in"))


class TestNoLapsToSaveOnScreen(unittest.TestCase):
    def test_the_goal_is_a_lap_never_a_number_of_laps_to_save(self):
        import re
        from usd.render import goal_view
        from tests.test_strategy_panel import estimate, fastest, plan
        for p in (fastest(96.0, 7100.0), fastest(60.0, 2080.0),
                  plan(44.3, 2860.0), plan(36.7, 6400.0), plan(96.0, 1500.0)):
            goal = goal_view(p, estimate())
            words = f"{goal.title} {goal.text} {goal.note}".lower()
            self.assertIsNone(re.search(r"save \d", words), words)
            self.assertRegex(goal.lap, r"^(pit|finish) lap \d", goal)

    def test_pit_this_lap_when_the_tank_has_no_more(self):
        from usd.render import goal_view
        from tests.test_strategy_panel import estimate, plan
        goal = goal_view(plan(4.3, 1860.0), estimate())
        self.assertEqual((goal.text, goal.tone), ("pit this lap", "bad"))


if __name__ == "__main__":
    unittest.main()
