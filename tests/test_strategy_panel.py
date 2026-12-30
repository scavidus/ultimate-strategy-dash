"""The strategy the race is decided on: stops left, a stop saved, the last fill.

Also what makes those numbers trustworthy from one race to the next - the
lane time and tyre time measured from your own stops and remembered - and
the plan being held still while you are in the box.
"""
import json
import os
import tempfile
import time
import unittest
import unittest.mock
from dataclasses import replace
from types import SimpleNamespace

from tools.testscreen import corner
from usd.app import Engine, Readout, resolve_pit_lane
from usd.config import Config
from usd.estimator import Estimate, LaneLossLearner
from usd.learned import KEEP, LearnedStore
from usd.render import strategy_view
from usd.strategy import (MAX_SAVE_LAPS_PER_STINT, CarTiming, FuelSettings,
                              _laps_of_fuel_needed, plan_fastest, plan_stop)

SETTINGS = FuelSettings(
    fuel_per_lap=3.1, tank_capacity=100.0, reserve=1.0, refuel_rate=2.45,
    refuel_overhead=3.0, pit_lane_loss=29.0, pit_exit_fraction=0.05,
    pit_lane_fuel=0.3, pit_loss_sigma=5.0, normal_per_lap=3.1)


def plan(fuel, remaining, frac=0.3, laps_before_stop=1, **kw):
    return plan_stop(now=0.0, time_remaining=remaining,
                     leader=CarTiming(0.4, 94.5, 1, 34.0),
                     me=CarTiming(frac, 109.5), fuel_now=fuel,
                     settings=SETTINGS, sigma_leader=0.7, sigma_me=0.6,
                     mc_runs=300, seed=3, laps_before_stop=laps_before_stop,
                     **kw)


def estimate(laps_done=20, unit="%VE", last=None, burn_ratio=None,
             burn_from="api", menu_ratio=None):
    return Estimate(energy_last_lap=last, fuel_last_lap=last,
                    tank_pct_last_lap=last, burn_ratio=burn_ratio,
                    burn_ratio_source=burn_from, menu_ratio=menu_ratio,
                    ok=True, energy=60.0, energy_per_lap=3.1, fuel=59.0,
                    fuel_reported=True, fuel_ratio=0.99,
                    ratio_source="telemetry", my_pace=109.5, leader_pace=94.5,
                    leader_class="Hypercar", my_fraction=0.3,
                    leader_fraction=0.4, time_remaining=3000.0,
                    my_laps_completed=laps_done, limit_unit=unit)


class TestFuelSave(unittest.TestCase):
    # A 96% tank, 3.1 a lap, 109.5 s laps: two stops at full race pace.
    def test_a_little_saving_takes_a_stop_away(self):
        g = plan(96.0, 7100.0).strategy
        self.assertEqual(g.stops_left, 2)
        self.assertIsNotNone(g.save)
        self.assertTrue(g.save.feasible)
        self.assertEqual(g.save.stops, 1)
        self.assertLess(g.save.target_per_lap, g.now_per_lap)
        self.assertLessEqual(g.save.laps_per_stint, MAX_SAVE_LAPS_PER_STINT)
        # What it buys is the stop: the lane and the time standing still.
        self.assertGreater(g.save.gain_seconds, SETTINGS.pit_lane_loss)

    def test_more_than_two_laps_a_stint_is_not_offered(self):
        g = plan(96.0, 7600.0).strategy
        self.assertEqual(g.stops_left, 2)
        self.assertFalse(g.save.feasible)
        self.assertGreater(g.save.laps_per_stint, MAX_SAVE_LAPS_PER_STINT)

    def test_the_limit_is_configurable(self):
        g = plan(96.0, 7600.0, max_save_laps=4.0).strategy
        self.assertTrue(g.save.feasible)
        self.assertEqual(g.max_save_laps, 4.0)

    def test_more_saving_is_needed_the_longer_the_race(self):
        a = plan(96.0, 6900.0).strategy.save.save_fraction
        b = plan(96.0, 7200.0).strategy.save.save_fraction
        self.assertLess(a, b)

    def test_with_no_stop_left_there_is_nothing_to_save(self):
        g = plan(60.0, 1800.0).strategy
        self.assertEqual(g.stops_left, 0)
        self.assertIsNone(g.save)
        self.assertIsNone(g.last_stop)
        # And how hard you can push instead.
        self.assertGreater(g.limit_per_lap, g.now_per_lap)
        self.assertGreater(g.spare_laps, 0.0)


class TestThePitWindow(unittest.TestCase):
    """The laps the next stop can be made on without costing another stop."""

    def test_it_opens_where_the_fill_card_says(self):
        p = plan(60.0, 4000.0)
        self.assertGreater(p.earliest_last_stop, 1)
        self.assertEqual(p.strategy.window,
                         (p.earliest_last_stop, p.latest_possible_stop))

    def test_open_already(self):
        self.assertEqual(plan(44.3, 2860.0, frac=0.6).strategy.window[0], 1)

    def test_with_more_stops_a_lap_too_early_costs_a_stop(self):
        g = plan(60.0, 12000.0).strategy
        first, last = g.window
        self.assertEqual(g.stops_left, 3)
        self.assertEqual(last, g.stop_laps[0])
        self.assertLess(first, last)
        # By hand: 32 crossings on a tank (99.7 / 3.1 + 0.05, whole ones);
        # the last tankful must cover what is left after the third stop.
        def left_after(k):
            third = k + 2 * 32
            return (g.flag_laps - third - 1 + 0.95) * 3.1 + 1.0
        self.assertLessEqual(left_after(first), 100.0)
        self.assertGreater(left_after(first - 1), 100.0)

    def test_none_without_a_stop_or_once_it_is_being_made(self):
        self.assertIsNone(plan(60.0, 1800.0).strategy.window)
        self.assertIsNone(plan(44.3, 2860.0, frac=0.6).made_now().strategy.window)
        self.assertIsNone(plan(60.0, 4000.0).made_now().strategy.window)


class TestLastStop(unittest.TestCase):
    def test_when_this_stop_is_the_last_it_is_this_fill(self):
        p = plan(44.3, 2860.0, frac=0.6).made_now()
        ls = p.strategy.last_stop
        self.assertTrue(p.is_last_stop)
        self.assertTrue(ls.is_next)
        self.assertFalse(ls.projected)
        self.assertAlmostEqual(ls.fill_to, p.fill_to, places=6)

    def test_two_stops_out_the_last_one_is_projected(self):
        p = plan(36.7, 6400.0, frac=0.5)
        g = p.strategy
        self.assertEqual(g.stops_left, 2)
        self.assertFalse(g.last_stop.is_next)
        self.assertTrue(g.last_stop.projected)
        # Later than the first stop could possibly be, and a part fill.
        self.assertGreater(g.last_stop.crossing, p.latest_possible_stop)
        self.assertLess(g.last_stop.fill_to, 100.0)

    def test_a_stop_too_early_to_be_the_last_projects_the_real_one(self):
        # One stop needed, but "stop on the next crossing" is fourteen laps
        # before the window: a full tank there still leaves a stop to make.
        # The last stop shown is the one made when it should be - not the
        # full tank the premature stop would need.
        p = plan(60.0, 4300.0)
        g = p.strategy
        self.assertEqual(g.stops_left, 1)
        self.assertFalse(g.last_stop.is_next)
        self.assertLess(g.last_stop.fill_to, 90.0)


class TestAsManyPinsAsStops(unittest.TestCase):
    def test_the_fill_is_the_one_of_the_stop_to_come(self):
        # Found 23 Dec 2026: the likely flag takes one stop, the safety lap a
        # splash more. One stop was counted, and the fill shown was the splash.
        p = plan_fastest(now=0.0, time_remaining=2933.49,
                         leader=CarTiming(0.96554, 120.557, 2, 40.0),
                         me=CarTiming(0.39536, 150.407), fuel_now=60.7546,
                         settings=FuelSettings(
                             fuel_per_lap=6.19203, tank_capacity=63.0,
                             reserve=1.0, refuel_rate=2.4, refuel_overhead=3.0,
                             pit_lane_loss=30.0, pit_exit_fraction=0.05,
                             pit_lane_fuel=0.3, pit_loss_sigma=5.0,
                             normal_per_lap=6.19203),
                         sigma_leader=0.8, sigma_me=0.8, mc_runs=300, seed=3)
        g = p.strategy
        self.assertEqual(g.stops_left, 1)
        self.assertGreater(p.recommended_laps, p.laps_to_flag)
        self.assertEqual(len(g.stop_laps), 1)
        self.assertEqual(g.last_stop.crossing, g.stop_laps[0])
        self.assertAlmostEqual(g.last_stop.fill_to, 63.0)


class TestStrategyView(unittest.TestCase):
    def test_a_saving_says_what_to_burn_and_what_it_buys(self):
        v = strategy_view(plan(96.0, 7100.0), estimate(laps_done=4))
        self.assertEqual(v.stops, "2")
        self.assertEqual(v.save_state, "save")
        self.assertEqual(v.save_title, "FASTEST: SAVING -50s")
        self.assertIn("%/lap or less", v.save_line)
        self.assertIn("saves about", v.save_note)
        self.assertEqual(v.last_state, "projected")
        self.assertIn("lap", v.last_note)

    def test_an_impossible_saving_says_why(self):
        v = strategy_view(plan(96.0, 7600.0), estimate())
        self.assertEqual(v.save_state, "impossible")
        self.assertIn("Save Target at +3", v.save_note)

    def test_the_last_stop_names_its_lap(self):
        e = estimate(laps_done=20)
        p = plan(36.7, 6400.0, frac=0.5)
        v = strategy_view(p, e)
        self.assertIn(f"lap {20 + p.strategy.last_stop.crossing}", v.last_note)

    def test_the_last_stop_now_is_marked(self):
        v = strategy_view(plan(44.3, 2860.0, frac=0.6).made_now(), estimate())
        self.assertEqual(v.last_state, "next")
        self.assertTrue(v.last_note.startswith("THIS stop"))

    def test_litres_are_planned_in_litres(self):
        v = strategy_view(plan(96.0, 7100.0), estimate(unit="L"))
        self.assertIn("L/lap", v.save_line)

    def test_a_tight_plan_says_hold(self):
        # Fuel for exactly the distance: no spare lap to speak of.
        g = plan(60.0, 1800.0).strategy
        tight = SimpleNamespace(**{**g.__dict__, "spare_laps": 0.3,
                                   "hold_per_lap": g.now_per_lap * 1.01,
                                   "limit_per_lap": g.now_per_lap * 1.01})
        p = SimpleNamespace(strategy=tight, latest_possible_stop=1)
        v = strategy_view(p, estimate())
        self.assertEqual(v.save_state, "hold")
        self.assertIn("at most", v.save_line)

    def test_no_plan_no_panel(self):
        self.assertIsNone(strategy_view(SimpleNamespace(strategy=None),
                                        estimate()))


class TestLaneLossLearner(unittest.TestCase):
    """Frames at 4 Hz, as the app polls; a 100 s lap."""

    PACE = 100.0

    def drive(self, learner, events, seen_the_line=True):
        """events: (t_from, t_to, lap, in_pits, still) spans.

        Starts with the line crossed at 0, as it would be once a lap has
        been driven with the app running.
        """
        if seen_the_line:
            learner.update(-0.25, 0, 0.9975, 0.0, False, self.PACE)
        lap_start = {}
        for t0, t1, lap, pits, still in events:
            # A lap starts where it is first seen. Where on the lap, in the
            # lane too: the entry frame's fraction says how far the in-lap
            # had gone.
            lap_start.setdefault(lap, t0)
            t = t0
            while t < t1 - 1e-9:
                frac = ((t - lap_start[lap]) % self.PACE) / self.PACE
                metres = 1000.0 if still else t * 50.0
                learner.update(t, lap, frac, metres, pits, self.PACE)
                t += 0.25

    def test_line_after_the_lane(self):
        # Lap 1 starts at 0; in the lane from 85 to 140, standing 95-125;
        # the line at 155: 30 s standing, so 25 s of lane.
        lane = LaneLossLearner()
        self.drive(lane, [(0, 85, 1, False, False), (85, 95, 1, True, False),
                          (95, 125, 1, True, True), (125, 140, 1, True, False),
                          (140, 155, 1, False, False)])
        # The crossing frame, back-dated by its fraction of the lap.
        lane.update(155.0, 2, 0.0, 9999.0, False, self.PACE)
        self.assertEqual(len(lane.samples), 1)
        self.assertAlmostEqual(lane.samples[0], 25.0, delta=0.6)

    def test_line_in_the_lane(self):
        # Watkins Glen: the line is crossed in the lane, before the box, so
        # the stop spans two laps. Still 25 s of lane.
        lane = LaneLossLearner()
        self.drive(lane, [(0, 90, 1, False, False), (90, 95, 1, True, False),
                          (95, 100, 2, True, False), (100, 130, 2, True, True),
                          (130, 140, 2, True, False), (140, 255, 2, False, False)])
        lane.update(255.0, 3, 0.0, 99999.0, False, self.PACE)
        self.assertEqual(len(lane.samples), 1)
        self.assertAlmostEqual(lane.samples[0], 25.0, delta=0.6)

    def test_the_garage_is_not_a_lane(self):
        # Le Mans, 30 Dec 2026: from a sixth of the lap to the garage, out
        # again, and 21 s of "lane" where it is 42.
        lane = LaneLossLearner()
        self.drive(lane, [(0, 16, 1, False, False)])
        for i in range(56):             # there at once, at the pits' own place
            lane.update(16.0 + i / 4, 2, 0.007, 95.0, True, self.PACE)
        self.drive(lane, [(30, 48, 2, True, False), (48, 130, 2, False, False)],
                   seen_the_line=False)
        lane.update(130.0, 3, 0.0, 9999.0, False, self.PACE)
        self.assertEqual(lane.samples, [])
        self.assertIn("garage", lane.last_attempt["why"])
        # The stop after it is timed as usual.
        self.drive(lane, [(130, 215, 3, False, False), (215, 225, 3, True, False),
                          (225, 255, 3, True, True), (255, 270, 3, True, False),
                          (270, 285, 3, False, False)], seen_the_line=False)
        lane.update(285.0, 4, 0.0, 9999.0, False, self.PACE)
        self.assertEqual(len(lane.samples), 1)

    def test_a_tank_that_jumps_is_the_garage_too(self):
        # Sent there from the pit entry, the place on the lap says nothing.
        from usd.energy import ServiceLearner
        service = ServiceLearner()
        service.update(10.0, 30.0, False, 1, 900.0, 5.0)
        service.update(10.5, 0.0, True, 1, 950.0, 5.0)
        self.assertFalse(service.in_garage)
        service.update(11.0, 75.0, True, 1, 950.0, 5.0)
        self.assertTrue(service.in_garage)

    def test_started_mid_lap_just_before_a_stop_it_is_not_timed(self):
        # The line crossed in the lane must not be taken for the start of it.
        lane = LaneLossLearner()
        self.drive(lane, [(80, 90, 1, False, False), (90, 95, 1, True, False),
                          (95, 100, 2, True, False), (100, 130, 2, True, True),
                          (130, 140, 2, True, False), (140, 255, 2, False, False)],
                   seen_the_line=False)
        lane.update(255.0, 3, 0.0, 99999.0, False, self.PACE)
        self.assertEqual(lane.samples, [])
        # The stop after it is timed as usual.
        self.drive(lane, [(255, 340, 3, False, False), (340, 350, 3, True, False),
                          (350, 380, 3, True, True), (380, 395, 3, True, False),
                          (395, 410, 3, False, False)], seen_the_line=False)
        lane.update(410.0, 4, 0.0, 9999.0, False, self.PACE)
        self.assertEqual(len(lane.samples), 1)
        self.assertAlmostEqual(lane.samples[0], 25.0, delta=0.6)

    def test_back_in_before_the_line_is_not_timed(self):
        lane = LaneLossLearner()
        self.drive(lane, [(0, 85, 1, False, False), (85, 125, 1, True, True),
                          (125, 140, 1, False, False), (140, 150, 1, True, False),
                          (150, 200, 1, False, False)])
        lane.update(200.0, 2, 0.0, 9999.0, False, self.PACE)
        self.assertEqual(lane.samples, [])
        # Nor is the lap after, timed from the crossing before the first.
        self.drive(lane, [(200, 300, 2, False, False)], seen_the_line=False)
        lane.update(300.0, 3, 0.0, 0.0, False, self.PACE)
        self.assertEqual(lane.samples, [])

    def slow_in_lap(self, lane, stopped_for):
        """Lap 1 from 0; the car sits `stopped_for` s at mid-lap, then
        reaches the pit entry at 0.85 of the lap. In the lane 15 s, standing
        30 s, out 10 s more, then 15 s (0.15 lap) to the line: 25 s of lane."""
        lane.update(-0.25, 0, 0.9975, 0.0, False, self.PACE)
        t = 0.0
        def step(t_to, frac_of, pits, metres_of):
            nonlocal t
            while t < t_to - 1e-9:
                lane.update(t, 1, frac_of(t), metres_of(t), pits, self.PACE)
                t += 0.25
        step(50.0, lambda t: t / self.PACE, False, lambda t: t * 50)
        step(50.0 + stopped_for, lambda t: 0.5, False, lambda t: 2500.0)
        entry = 85.0 + stopped_for
        step(entry, lambda t: (t - stopped_for) / self.PACE, False,
             lambda t: (t - stopped_for) * 50)
        step(entry + 15, lambda t: 0.85, True, lambda t: 4250 + (t - entry))
        step(entry + 45, lambda t: 0.85, True, lambda t: 9000.0)
        step(entry + 55, lambda t: 0.85, True, lambda t: 9100 + (t - entry))
        step(entry + 70, lambda t: 0.85 + (t - entry - 55) / self.PACE, False,
             lambda t: 9200 + (t - entry))
        lane.update(entry + 70, 2, 0.0, 0.0, False, self.PACE)

    def test_a_slow_in_lap_is_timed_from_the_pit_entry(self):
        # Silverstone, 14 Dec 2026: an in-lap a minute and a half slow made
        # the line-to-line time a 116 s "lane", and nothing was learned.
        lane = LaneLossLearner()
        self.slow_in_lap(lane, stopped_for=90.0)
        self.assertEqual(len(lane.samples), 1)
        self.assertAlmostEqual(lane.samples[0], 25.0, delta=0.6)
        self.assertEqual(lane.last_attempt["timed"], "entry")
        self.assertTrue(lane.last_attempt["kept"])

    def test_a_normal_in_lap_is_still_timed_from_the_line(self):
        # A few seconds lost before the entry is the braking for it, and
        # part of the lane.
        lane = LaneLossLearner()
        self.slow_in_lap(lane, stopped_for=4.0)
        self.assertEqual(lane.last_attempt["timed"], "line")
        self.assertAlmostEqual(lane.samples[0], 29.0, delta=0.6)

    def test_a_stop_not_kept_says_why(self):
        lane = LaneLossLearner()
        self.drive(lane, [(0, 85, 1, False, False), (85, 125, 1, True, True),
                          (125, 140, 1, False, False), (140, 150, 1, True, False),
                          (150, 200, 1, False, False)])
        lane.update(200.0, 2, 0.0, 9999.0, False, self.PACE)
        self.assertFalse(lane.last_attempt["kept"])
        self.assertIn("back in the pits", lane.last_attempt["why"])

    def test_a_lap_without_a_stop_is_not_a_sample(self):
        lane = LaneLossLearner()
        self.drive(lane, [(0, 100, 1, False, False), (100, 200, 2, False, False)])
        lane.update(200.0, 3, 0.0, 0.0, False, self.PACE)
        self.assertEqual(lane.samples, [])


class TestLearnedStore(unittest.TestCase):
    def test_in_memory_without_a_path(self):
        s = LearnedStore()
        s.add_lane_loss("Watkins Glen", 29.4)
        s.add_lane_loss("Watkins Glen", 30.2)
        self.assertEqual(s.lane_loss("Watkins Glen"), (29.8, 2))
        self.assertIsNone(s.lane_loss("Spa"))
        self.assertIsNone(s.tyre_change("GT3"))

    def test_kept_between_races(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "learned.json")
            LearnedStore(path).add_tyre_change("GT3", 12.5)
            self.assertEqual(LearnedStore(path).tyre_change("GT3"), (12.5, 1))

    def test_old_whole_stop_tyre_times_are_not_read_as_tyre_changes(self):
        # "tyre_service" held whole stops timed as if tyres and fuel ran
        # together - 52 s is no tyre change. It is not read, and drops out.
        import json
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "learned.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"lane_loss": {"Spa": [36.0]},
                           "tyre_service": {"GT3": [52.0, 49.0]}}, fh)
            s = LearnedStore(path)
            self.assertIsNone(s.tyre_change("GT3"))
            self.assertEqual(s.lane_loss("Spa"), (36.0, 1))
            s.add_lane_loss("Spa", 36.0)
            with open(path, encoding="utf-8") as fh:
                self.assertNotIn("tyre_service", json.load(fh))

    def test_only_the_last_few_are_kept(self):
        s = LearnedStore()
        for x in range(20):
            s.add_lane_loss("Spa", float(x))
        median, n = s.lane_loss("Spa")
        self.assertEqual(n, KEEP)
        self.assertEqual(median, statistics_median(range(20 - KEEP, 20)))

    def test_a_damaged_file_is_a_fresh_start(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "learned.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            s = LearnedStore(path)
            self.assertIsNone(s.lane_loss("Spa"))
            s.add_lane_loss("Spa", 36.0)
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["lane_loss"]["Spa"], [36.0])

    def test_no_track_name_is_not_remembered(self):
        s = LearnedStore()
        s.add_lane_loss("", 30.0)
        self.assertEqual(s.data["lane_loss"], {})


def statistics_median(values):
    import statistics
    return statistics.median(list(values))


class TestWhatSavingCosts(unittest.TestCase):
    """A share of your lap: a second at Monza is not a second at Le Mans."""

    def cost(self, **config):
        from usd.sources.sim import SimSource
        eng = Engine(Config(source="sim", log_races=False, **config), SimSource(
            duration=6 * 3600.0, speed=120.0, start_at=5.4 * 3600.0,
            fuel_ratio=0.84, player_energy=38.0))
        seen, plan = [], eng._steady_plan
        eng._steady_plan = lambda **kw: (
            seen.append((kw["save_cost"], kw["me"].lap_time)), plan(**kw))[1]
        for _ in range(40):
            eng.poll()
            eng.readout()
            if seen:
                return seen[-1]
            time.sleep(0.05)
        self.fail("nothing was planned")

    def test_a_tenth_of_a_percent_of_the_lap(self):
        cost, lap = self.cost()
        self.assertAlmostEqual(cost, 0.001 * lap)

    def test_a_figure_in_the_config_stands_in_seconds(self):
        self.assertEqual(self.cost(fuel_save_cost=0.05)[0], 0.05)


class TestRememberedInTheEngine(unittest.TestCase):
    def test_a_measured_lane_beats_the_table_and_the_config(self):
        cfg = Config(source="rest", log_races=False)
        lane = resolve_pit_lane(cfg, "Watkins Glen", 105.0, 5500.0,
                                measured=(29.6, 2))
        self.assertEqual(lane.seconds, 29.6)
        self.assertTrue(lane.known)
        self.assertEqual(lane.basis, "measured x2")
        self.assertEqual(lane.leader_seconds, lane.seconds)   # the lane alone

    def test_without_a_measurement_nothing_changes(self):
        cfg = Config(source="rest", log_races=False)
        self.assertEqual(resolve_pit_lane(cfg, "Nowhere Ring"),
                         resolve_pit_lane(cfg, "Nowhere Ring", measured=None))

    def test_the_tyre_time_remembered_for_the_class(self):
        eng = Engine(Config(source="sim", log_races=False))
        eng._my_class = lambda: "GT3"
        eng.learned.add_tyre_change("GT3", 13.0)
        self.assertEqual(eng.tyre_time(), (13.0, "13s remembered x1"))
        # This race's own stops come first.
        eng.estimator.service.samples.append(11.0)
        self.assertEqual(eng.tyre_time()[1], "11s measured x1")

    def test_a_bare_engine_never_touches_the_folder(self):
        eng = Engine(Config(source="sim"))
        self.assertIsNone(eng.learned.path)

    def test_the_simulator_is_never_remembered(self):
        eng = Engine(Config(source="sim", log_races=True))
        eng.connect()
        try:
            self.assertIsNone(eng.learned.path)
        finally:
            eng.close()


class TestPlanHeldInThePits(unittest.TestCase):
    """From pit entry to pit exit, the plan made on the way in stands."""

    def frame(self, eng, in_pits, elapsed, fill, level=40.0):
        est = Estimate(in_pits=in_pits, session_elapsed=elapsed,
                       energy=level)
        p = SimpleNamespace(race_end=SimpleNamespace(on_the_clock=False),
                            fill_to=fill)
        return eng._hold_in_the_pits(Readout(ok=True, estimate=est, plan=p))

    def test_held_from_entry_to_exit(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.assertEqual(self.frame(eng, False, 100, 80).plan.fill_to, 80)
        r = self.frame(eng, True, 105, 95, level=55.0)
        self.assertTrue(r.pit_stop)
        self.assertEqual(r.plan.fill_to, 80)
        self.assertEqual(r.pit_level, 55.0)
        # The line crossed in the lane, the fuel nearly in: still 80.
        self.assertEqual(self.frame(eng, True, 130, 70).plan.fill_to, 80)
        out = self.frame(eng, False, 150, 66)
        self.assertFalse(out.pit_stop)
        self.assertEqual(out.plan.fill_to, 66)

    def test_the_next_stop_holds_its_own_plan(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.frame(eng, False, 100, 80)
        self.frame(eng, True, 105, 95)
        self.frame(eng, False, 150, 66)
        self.assertEqual(self.frame(eng, True, 3000, 10).plan.fill_to, 66)

    def test_starting_in_the_pits_shows_the_live_plan(self):
        # Nothing was planned on the way in: the garage, a fresh session.
        eng = Engine(Config(source="sim", log_races=False))
        r = self.frame(eng, True, 5, 90)
        self.assertFalse(r.pit_stop)
        self.assertEqual(r.plan.fill_to, 90)

    def test_a_new_session_is_not_a_stop(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.frame(eng, False, 3000, 80)
        self.frame(eng, True, 3005, 95)
        # The clock went back: qualifying over, the race in the garage.
        r = self.frame(eng, True, 10, 50)
        self.assertFalse(r.pit_stop)
        self.assertEqual(r.plan.fill_to, 50)


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "needs a display")
class TestTheWindowShowsIt(unittest.TestCase):
    def setUp(self):
        from usd.ui import Overlay
        self.app = Overlay(Config(source="sim"), stop_in=1, autostart=False)
        self.app.geometry("1280x720" + corner())
        self.app.update()

    def tearDown(self):
        try:
            self.app.engine.close()
        finally:
            self.app.destroy()

    def show(self, p, e=None, **kw):
        r = Readout(ok=True, status="live", plan=p, estimate=e or estimate(),
                    source="rest", pit_lane_text="29s measured x2",
                    pit_lane_known=True, **kw)
        self.app._render(r)
        self.app.update_idletasks()
        return self.app

    def difference(self, app):
        """The arrow and the figure on the small gauge, and their colour."""
        c = app.gauge
        items = c.find_withtag("difference")
        if not items:
            return "", None
        return c.itemcget(items[0], "text"), c.itemcget(items[0], "fill")

    def gauge_texts(self):
        c = self.app.gauge
        return [c.itemcget(i, "text") for i in c.find_all()
                if c.type(i) == "text"]

    def test_a_save_is_lit_in_blue_and_names_the_lap(self):
        from usd.ui import STRAT
        p = fastest(96.0, 7100.0)
        app = self.show(p, estimate(laps_done=4, burn_ratio=0.97, menu_ratio=0.99))
        k = p.strategy.stop_laps[0]
        self.assertEqual(app.lbl_goal.cget("text"), "SAVE FUEL - PIT IN")
        self.assertEqual(app.lbl_goal_num.cget("text"), f"{k - 0.3:.1f}")
        self.assertEqual(app.lbl_goal_lap.cget("text"), f"PIT LAP {4 + k}")
        for w in (app.lbl_goal, app.lbl_goal_num, app.lbl_goal_lap):
            self.assertEqual(w.cget("fg"), STRAT)
        # The target is in the note, once: the gauge does not repeat it.
        target = p.strategy.target_per_lap[0]
        self.assertIn(f"BURN {target:.2f} OR LESS",
                      app.lbl_goal_note.cget("text"))
        self.assertNotIn(f"{target:.2f}", self.gauge_texts())

    def stints(self):
        """The words for this stint and the next, as drawn."""
        c = self.app.timeline
        return [c.itemcget(i, "text") for tag in ("stint", "next_stint")
                for i in c.find_withtag(tag)]

    def test_a_save_says_what_it_wins(self):
        self.show(fastest(96.0, 7100.0),
                  estimate(laps_done=4, burn_ratio=0.97, menu_ratio=0.99))
        self.app.update()
        self.assertRegex(self.stints()[0], r"^SAVE \d+\.\d$")
        self.assertRegex(self.app.lbl_goal_note.cget("text"),
                         r"OR LESS  -  SAVES A STOP, \d+ S$")

    def test_free_to_push_shows_no_limit_until_near_it(self):
        p = self.early()
        limit = p.strategy.target_per_lap[0]
        p.strategy.calls = ("push", "push")
        self.show(p, replace(estimate(laps_done=2), energy_last_lap=limit * 0.9))
        self.app.update()
        self.assertEqual([w.split()[0] for w in self.stints()], ["PUSH", "PUSH"])
        self.assertNotIn("OR LESS", self.app.lbl_goal_note.cget("text"))
        self.show(p, replace(estimate(laps_done=2), energy_last_lap=limit * 0.99))
        self.assertIn("OR LESS", self.app.lbl_goal_note.cget("text"))
        p.strategy.calls = ("hold", "push")
        self.show(p, replace(estimate(laps_done=2), energy_last_lap=limit * 0.9))
        self.assertIn("OR LESS", self.app.lbl_goal_note.cget("text"))

    def test_a_day_long_race_still_shows_both_stints(self):
        self.show(fastest(90.0, 86000.0), estimate(laps_done=3))
        self.app.update()
        words = self.stints()
        self.assertEqual(len(words), 2)
        self.assertTrue(words[0].startswith("NOW "), words)
        self.assertTrue(words[1].startswith("THEN "), words)

    def early(self, **kw):
        """Watkins Glen, 15 Dec 2026, lap 3 of a 90-minute race: one stop to
        make, but not for another fifteen laps."""
        return plan_fastest(
            now=364.0, time_remaining=5036.0,
            leader=CarTiming(0.58, 97.55, 1, 30.0), me=CarTiming(0.14, 108.6),
            fuel_now=93.5, sigma_leader=1.0, sigma_me=1.0, mc_runs=200, seed=3,
            settings=FuelSettings(
                fuel_per_lap=3.106, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0,
                pit_lane_fuel=0.3), **kw)

    def test_too_early_for_the_last_stop_says_from_when(self):
        p = self.early()
        self.assertEqual(p.strategy.stops_left, 1)
        app = self.show(p, estimate(laps_done=2))
        self.assertEqual(app.lbl_risk.cget("text"), "LAP COUNT ESTIMATED")
        self.assertEqual(app.lbl_goal.cget("text"), "PIT IN")
        self.assertIn(f"WINDOW OPENS LAP {2 + p.earliest_last_stop}",
                      app.lbl_goal_note.cget("text"))
        # The fill is that stop's, and only an estimate yet; now would be full.
        self.assertEqual(app.lbl_tag.cget("text"), "ESTIMATE")
        self.assertNotEqual(app.lbl_add.cget("text"), "100")
        self.assertEqual(app.tile_stay[0].cget("text"), "100%")

    def test_nothing_is_cut_off_on_the_dash(self):
        from tkinter import font as tkfont
        from usd.config import Config
        from usd.render import Fill, Goal
        from usd.ui import Overlay
        self.app.destroy()
        cfg = Config(log_races=False)
        cfg.window_w, cfg.window_h = 1024, 600
        self.app = app = Overlay(cfg, stop_in=1, autostart=False,
                                 fullscreen=True)
        app.geometry("1024x600" + corner())
        self.show(self.early(), estimate(laps_done=2))
        app.update()
        for laps in ("33.0", "88.8", "288.8"):
            app._set_tile(app.tile_laps, f"{laps} LAPS",
                          f"TO FLAG, {laps} IF EXTRA LAP")
            app.update()
            val, cap = app.tile_laps
            line = tkfont.Font(font=cap.cget("font")).metrics("linespace")
            self.assertLess(cap.winfo_reqheight(), line * 1.5, laps)
            box = cap.master.master
            self.assertLessEqual(cap.master.winfo_reqwidth(), box.winfo_width())
        # The longest the two cards can say, 24 hours in.
        for goal in (Goal("save fuel to the flag", "88.8", "laps", "lap 888",
                          note="window opens lap 888  -  burn 12.88 or less"),
                     Goal("no stop if you save", "88.8", "laps", "lap 888",
                          note="stay under 12.88 % VE",
                          step="+4", step_laps="30.1 laps"),
                     Goal("pit in", "888.8", "laps", "lap 888",
                          note="then 23 more stops  -  burn 12.88 or less"),
                     Goal("in the box - time left", "128", "s", note="in tank 63 % TANK"),
                     Goal("", text="pit this lap",
                          note="no lap left in the tank after this one")):
            app._set_goal(goal)
            app.update()
            for w in app.goal_card.winfo_children():
                if not w.winfo_ismapped():
                    continue            # a cell with nothing to say
                self.assertLessEqual(w.winfo_reqwidth(), w.winfo_width(), goal)
                self.assertLessEqual(w.winfo_reqheight(), w.winfo_height(), goal)
        for fill in (Fill("then fill to", "safe", 88.0, "safe", "risky", 88.0, "88 L"),
                     Fill("then fill to", "", 100.0,
                          note="last stop: 100% on lap 888"),
                     Fill("need to finish", "", 100.0, "safe",
                          "if", 100.0, "100 L",
                          laps="28.8 LAPS", risky_laps="29.8 LAPS"),
                     Fill("need to finish", "", 100.0, laps="28.8 LAPS")):
            app._set_fill(fill, estimate())
            app.update()
            body = app.fill_card.winfo_children()[0]
            self.assertLessEqual(body.winfo_reqwidth(), body.winfo_width(), fill)

    def window(self, energy=51.0, frac=0.0, remaining=3502.0, **kw):
        """The same race on lap 17, the window just open: the pin jumped to
        the lap being driven, and the screen went red."""
        return plan_fastest(
            now=5400.0 - remaining, time_remaining=remaining,
            leader=CarTiming(0.3, 97.55, 1, 30.0), me=CarTiming(frac, 107.5),
            fuel_now=energy, sigma_leader=1.0, sigma_me=1.0, mc_runs=400,
            seed=3, settings=FuelSettings(
                fuel_per_lap=3.044, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0,
                pit_lane_fuel=0.3), **kw)

    def test_an_open_window_does_not_move_the_planned_stop(self):
        from usd.render import fill_percent
        from usd.ui import RISKY
        p = self.window()
        self.assertTrue(p.is_last_stop)
        k = p.latest_possible_stop
        self.assertGreater(k, 10)
        self.assertEqual(p.strategy.stop_laps, (k,))
        self.assertEqual(p.strategy.last_stop.crossing, k)
        self.assertLess(p.strategy.last_stop.fill_to, p.fill_to)
        app = self.show(p, estimate(laps_done=16))
        self.assertEqual(app.lbl_goal_lap.cget("text"), f"PIT LAP {16 + k}")
        self.assertIn("WINDOW OPEN", app.lbl_goal_note.cget("text"))
        # The big fill goes with that lap, the tile with stopping right now.
        self.assertEqual(app.lbl_add.cget("text"),
                         fill_percent(p.strategy.last_stop.fill_to))
        self.assertEqual(app.tile_stay[0].cget("text"),
                         fill_percent(p.fill_to) + "%")
        self.assertTrue(p.recommended_limited and p.waiting_covers)
        self.assertEqual(app.lbl_risk.cget("text"), "EXTRA LAP UNLIKELY")
        self.assertEqual(app.tile_laps[0].cget("fg"), RISKY)
        self.assertFalse([n for n in p.notes if "safety lap" in n])

    def test_the_last_lap_of_the_window_is_the_stop(self):
        from usd.render import goal_view
        p = self.window(energy=4.5, frac=0.2, remaining=1900.0)
        self.assertEqual(p.latest_possible_stop, 1)
        self.assertTrue(p.strategy.last_stop.is_next)
        self.assertEqual(goal_view(p, estimate()).text, "pit this lap")

    def test_a_lap_you_set_yourself_is_the_planned_one(self):
        from usd.render import goal_view
        p = self.window(laps_before_stop=4)
        self.assertEqual(p.strategy.stop_laps, (4,))
        self.assertEqual(goal_view(p, estimate(laps_done=16)).lap, "pit lap 20")

    def test_coming_in_makes_it_this_stop(self):
        p = self.window()
        now = p.made_now()
        self.assertEqual(now.strategy.stop_laps, (1,))
        self.assertTrue(now.strategy.last_stop.is_next)
        self.assertEqual(now.strategy.last_stop.fill_to, p.fill_to)
        # And the engine does it on pit entry.
        eng = self.app.engine
        def frame(in_pits, t):
            return Readout(ok=True, status="live", plan=p, estimate=Estimate(
                in_pits=in_pits, session_elapsed=t, energy=40.0))
        eng._hold_in_the_pits(frame(False, 10.0))
        held = eng._hold_in_the_pits(frame(True, 11.0))
        self.assertTrue(held.pit_stop)
        self.assertEqual(held.plan.strategy.stop_laps, (1,))

    def test_the_planned_stop_is_never_on_the_flag(self):
        for energy in (20.0, 24.0, 25.2, 27.0):
            for limit in (0.0, 0.05):
                p = self.window(energy=energy, remaining=857.0,
                                stay_out_chance=limit)
                for k in p.strategy.stop_laps:
                    self.assertLess(k, p.laps_to_flag, (energy, limit))

    def test_from_when_is_the_first_lap_that_works(self):
        k = self.early().earliest_last_stop
        self.assertGreater(k, 1)
        self.assertFalse(self.early(laps_before_stop=k - 1).is_last_stop)
        self.assertTrue(self.early(laps_before_stop=k).is_last_stop)

    def test_a_stop_set_for_later_is_not_called_now(self):
        app = self.show(self.early(laps_before_stop=5), estimate(laps_done=2))
        # Not (SAFE) either: too early to be the last stop.
        self.assertEqual(app.tile_stay[1].cget("text"), "VE IF YOU STOP LAP 7")

    def test_the_last_lap_over_the_target_reads_red_and_up(self):
        from usd.ui import BAD, UP
        p = plan(96.0, 7100.0)
        target = p.strategy.save.target_per_lap
        app = self.show(p, estimate(last=target + 0.08))
        self.assertEqual(self.difference(app), (f"{UP} 0.08", BAD))
        needle = app.gauge.find_withtag("needle")
        self.assertEqual(len(needle), 1)
        figure = app.gauge.find_withtag("last_lap")
        self.assertEqual(app.gauge.itemcget(figure, "fill"), BAD)

    def test_the_last_lap_under_the_target_reads_green_and_down(self):
        from usd.ui import DOWN, GOOD
        p = plan(96.0, 7100.0)
        target = p.strategy.save.target_per_lap
        app = self.show(p, estimate(last=target - 0.05))
        self.assertEqual(self.difference(app), (f"{DOWN} 0.05", GOOD))

    def test_the_title_bar_has_no_ratio_with_nothing_to_do_about_it(self):
        for e in (estimate(burn_ratio=0.99, menu_ratio=0.99),
                  estimate(burn_ratio=0.83, burn_from="menu", menu_ratio=0.83)):
            app = self.show(plan(96.0, 7100.0), e)
            self.assertEqual(app.lbl_ratio.cget("text"), "")

    def test_no_last_lap_no_needle(self):
        app = self.show(plan(96.0, 7100.0), estimate(last=None))
        self.assertEqual(self.gauge_texts(), [])
        self.assertEqual(app.gauge.find_withtag("needle"), ())

    def test_over_the_plan_with_a_stop_to_fill_is_only_a_warning(self):
        # Over the burn the plan assumes costs fuel at the stop, not a stop.
        from usd.ui import RISKY
        p = plan(96.0, 7600.0)
        self.assertEqual(p.strategy.target_per_lap[1], "plan")
        app = self.show(p, estimate(last=3.3))
        self.assertEqual(self.difference(app)[1], RISKY)

    def test_the_timeline_has_a_pin_per_stop_and_the_flag_lap(self):
        p = plan(36.7, 6400.0, frac=0.5)
        app = self.show(p, estimate(laps_done=20))
        app.update()
        c = app.timeline
        texts = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        self.assertEqual(texts.count("PIT"), p.strategy.stops_left)
        for k in p.strategy.stop_laps:
            self.assertIn(str(20 + k), texts)
        self.assertIn(str(20 + p.strategy.flag_laps), texts)

    def test_a_three_digit_flag_lap_stays_on_the_canvas(self):
        # It ran off the right edge on the dash screen.
        p = plan(36.7, 6400.0, frac=0.5)
        app = self.show(p, estimate(laps_done=140))
        app.update()
        c = app.timeline
        flag = str(140 + p.strategy.flag_laps)
        item = next(i for i in c.find_all()
                    if c.type(i) == "text" and c.itemcget(i, "text") == flag)
        self.assertLessEqual(c.bbox(item)[2], c.winfo_width())

    def test_the_stop_being_made_shows_its_own_fill(self):
        from usd.render import fill_percent
        from usd.ui import SAFE
        p = plan(44.3, 2860.0, frac=0.6).made_now()
        app = self.show(p)
        self.assertEqual(app.lbl_context.cget("text"), "FILL TO")
        self.assertEqual(app.lbl_add.cget("text"), fill_percent(p.fill_to))
        self.assertEqual(app.lbl_add.cget("fg"), SAFE)

    def test_with_more_stops_the_last_one_is_in_the_note(self):
        from usd.render import fill_percent
        p = plan(36.7, 6400.0, frac=0.5)
        app = self.show(p)
        last = p.strategy.last_stop
        self.assertEqual(app.lbl_add.cget("text"), "100")
        self.assertIn(f"LAST STOP: {fill_percent(last.fill_to)}% "
                      f"ON LAP {20 + last.crossing}", app.lbl_fill_note.cget("text"))
        self.assertIn("THEN 1 MORE STOP", app.lbl_goal_note.cget("text"))

    def test_in_the_pits_it_counts_down_and_says_what_is_in(self):
        p = plan(44.3, 2860.0, frac=0.6)
        app = self.show(p, pit_stop=True, pit_level=63.4, box_state="left",
                        box_seconds=8.2)
        self.assertEqual(app.lbl_goal.cget("text"), "IN THE BOX - TIME LEFT")
        self.assertEqual(app.lbl_goal_num.cget("text"), "9")
        self.assertIn("63", app.lbl_goal_note.cget("text"))
        self.assertEqual(app.lbl_context.cget("text"), "FILL TO")
        # One number to fill to: the gamble is not offered with the hose in.
        self.assertFalse(app.col_risky.winfo_manager())

    def test_no_stop_left_says_what_there_is_to_spare(self):
        from usd.ui import SAFE
        app = self.show(plan(60.0, 1800.0))
        self.assertEqual(app.lbl_goal.cget("text"), "NO STOP - TO THE FLAG")
        self.assertEqual(app.lbl_goal_num.cget("fg"), SAFE)
        self.assertEqual(app.lbl_context.cget("text"), "NEED TO FINISH")

    def test_waiting_blanks_the_panel(self):
        app = self.show(plan(96.0, 7100.0))
        app._render(Readout(ok=False, status="waiting"))
        self.assertEqual(app.lbl_goal_num.cget("text"), "")
        self.assertEqual(app.lbl_add.cget("text"), "--")
        self.assertEqual(app.gauge.find_all(), ())
        self.assertEqual(app.timeline.find_all(), ())

    def test_the_bar_is_grey_until_the_lap_count_can_be_called(self):
        p = plan(96.0, 7100.0)
        self.assertFalse(p.distribution_available)
        app = self.show(p)
        app._draw_bar(p, estimate())
        c = app.canvas
        self.assertTrue(c.find_withtag("early"))
        self.assertFalse(c.find_withtag("you"))
        self.assertFalse(c.find_withtag("later"))

    def test_the_bar_marker_takes_the_pill_colour(self):
        from usd.ui import pill_colour
        p = plan(44.3, 2860.0, frac=0.6)
        self.assertTrue(p.distribution_available)
        app = self.show(p)
        app._draw_bar(p, estimate())
        you = app.canvas.find_withtag("you")
        self.assertEqual(app.canvas.itemcget(you[0], "fill"), pill_colour(p))

    def test_a_save_that_removes_the_last_stop_is_blue_and_conditional(self):
        from usd.render import fill_percent
        from usd.ui import STRAT
        flat, p = plan(60.0, 2080.0), fastest(60.0, 2080.0)
        app = self.show(p)
        self.assertEqual(app.lbl_goal.cget("text"), "NO STOP IF YOU SAVE")
        self.assertEqual(app.lbl_goal_num.cget("fg"), STRAT)
        # Beside it what a stop would take after all, at the burn you are on.
        self.assertEqual(app.lbl_context.cget("text"), "IF YOU STOP ANYWAY")
        self.assertEqual(app.lbl_add.cget("text"), fill_percent(flat.fill_to))

    def test_the_last_stint_gauge_marks_the_most_the_finish_allows(self):
        # It was grey, around your own average: nothing to drive to. Now
        # the line is the limit, so the zones mean something again.
        from usd.ui import ZONE_BAD, ZONE_GOOD
        p = plan(96.0, 1500.0)
        g = p.strategy
        self.assertEqual(g.stops_left, 0)
        self.assertEqual(g.target_per_lap, (g.finish_per_lap, "free"))
        self.assertGreater(g.limit_per_lap, g.now_per_lap)
        # Before a clean lap there is nothing to put on it: no bare line.
        app = self.show(p)
        self.assertEqual(app.gauge.find_all(), ())
        app = self.show(p, estimate(last=3.1))
        app.update()
        c = app.gauge
        fills = {c.itemcget(i, "fill") for i in c.find_all()
                 if c.type(i) == "rectangle" and "needle" not in c.gettags(i)}
        self.assertEqual(fills, {ZONE_BAD, ZONE_GOOD})
        # Twice your own burn: not a figure anyone drives to, so not given,
        # and no arrow measured from it (the owner, 15 Dec 2026).
        self.assertEqual(self.gauge_texts(), ["3.10"])
        self.assertEqual(app.lbl_goal_note.cget("text"), "FUEL TO SPARE")

    def test_burning_too_much_to_finish_is_called_out_in_red(self):
        from usd.render import burn_too_high
        from usd.ui import BAD
        p = plan(96.0, 1500.0)
        limit = p.strategy.limit_per_lap
        e = estimate(laps_done=20, last=limit * 1.1)
        e.energy_recent = (limit * 1.1, 3)
        self.assertIn("burn too high", burn_too_high(p, e))
        app = self.show(p, e)
        self.assertEqual(app.lbl_goal.cget("text"), "SAVE FUEL TO THE FLAG")
        self.assertEqual(app.lbl_goal_num.cget("fg"), BAD)
        self.assertEqual(self.difference(app)[1], BAD)
        # Back under it, the warning goes.
        e.energy_recent = (limit * 0.9, 3)
        app = self.show(p, e)
        self.assertEqual(app.lbl_goal.cget("text"), "NO STOP - TO THE FLAG")

    def test_the_small_gauge_has_everything_whole_and_apart(self):
        p = plan(44.3, 2860.0)
        t = p.strategy.target_per_lap[0]
        for last in (t, t - 0.01, t + 0.01, 3.04, 3.4, 9.9, 0.5):
            with self.subTest(last=last):
                app = self.show(p, estimate(last=last))
                app.update()
                c = app.gauge
                (figure,), (dot,), (line,), (diff,) = (
                    c.find_withtag(t) for t in ("last_lap", "needle", "target",
                                                "difference"))
                self.assertEqual(c.itemcget(figure, "text"), f"{last:.2f}")
                # White on the coloured line; the verdict is the figure's.
                self.assertEqual(c.itemcget(dot, "fill"), "#ffffff")
                self.assertNotEqual(c.itemcget(figure, "fill"), "#ffffff")
                w, h = c.winfo_width(), c.winfo_height()
                left, right, mark = c.bbox(figure), c.bbox(diff), c.coords(dot)
                self.assertGreaterEqual(left[0], 0)
                self.assertLessEqual(right[2], w)
                self.assertLess(left[2], right[0])
                self.assertGreaterEqual(mark[0], 0)
                self.assertLessEqual(mark[2], w)
                self.assertLessEqual(mark[3], h)
                self.assertLess(left[3] - app.f_burn.metrics("descent"), mark[1])
                # The line keeps the middle, the dot its side of it.
                self.assertAlmostEqual(c.coords(line)[0], w / 2, delta=1)
                self.assertEqual((mark[0] + mark[2]) / 2 > c.coords(line)[0] + 1e-6,
                                 last > t)

    def test_the_small_gauge_is_level_with_the_title(self):
        # The owner, 23 Dec 2026: in the top right, and every title ends before it.
        from usd.render import Goal
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for title in ("save fuel to the flag", "no stop - to the flag",
                      "no stop if you save", "in the pits - stop takes",
                      "in the box - time left", "save fuel - pit in"):
            app._set_goal(Goal(title, "102.4", "laps", "lap 812"))
            app.update()
            t, g = app.lbl_goal, app.gauge
            self.assertLess(t.winfo_rootx() + t.winfo_width() + 10,
                            g.winfo_rootx(), title)
            self.assertLess(abs(t.winfo_rooty() - g.winfo_rooty()), 12)

    def test_the_small_gauge_covers_nothing_in_the_goal(self):
        from usd.render import Goal
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for goal in (Goal("SAVE FUEL TO THE FLAG", number="102.4",
                          unit="LAPS", lap="LAP 812", note="X"),
                     Goal("PIT IN", number="13.4", unit="LAPS", lap="LAP 64"),
                     Goal("NO STOP - TO THE FLAG", number="102.4",
                          unit="LAPS", lap="127 OR 128"),
                     Goal("", text="PIT THIS LAP"),
                     Goal("IN THE PITS", text="ANY MOMENT")):
            app._set_goal(goal)
            app.update()
            box = lambda w: (w.winfo_rootx(), w.winfo_rooty(),
                             w.winfo_rootx() + w.winfo_width(),
                             w.winfo_rooty() + w.winfo_height())
            g = box(app.gauge)
            for w in (app.lbl_goal, app.lbl_goal_num, app.lbl_goal_unit,
                      app.lbl_goal_lap, app.lbl_goal_note):
                if not w.cget("text"):
                    continue
                b = box(w)
                apart = (b[2] <= g[0] or b[0] >= g[2]
                         or b[3] <= g[1] or b[1] >= g[3] - 1)
                self.assertTrue(apart, (goal, w.cget("text"), b, g))
    def test_the_gauge_is_in_what_limits_the_stint(self):
        p = plan(96.0, 7100.0, save_cost=2.0)
        target = p.strategy.target_per_lap[0]
        # Energy runs out first: as it should be, a bare figure.
        app = self.show(p, both(energy=60.0, fuel=62.0, laps_done=4, last=3.2))
        self.assertIn("3.20", self.gauge_texts())
        # Fuel runs out first: the last lap's LITRES against that.
        app = self.show(p, both(energy=60.0, fuel=50.0, laps_done=4, last=3.2))
        ratio = 3.05 / 3.1
        self.assertIn("3.20 L", self.gauge_texts())
        self.assertEqual(self.difference(app)[0],
                         f"\u25b2 {3.2 - target * ratio:.2f}")

    def test_the_ratio_pill_says_what_to_raise_it_to(self):
        from usd.ui import FG, WARN
        p = plan(96.0, 7100.0)
        e = both(menu=0.95, e_lap=3.1, f_lap=3.1 * 0.984, burn_ratio=0.98)
        app = self.show(p, e)
        self.assertEqual(app.lbl_ratio.cget("text"), "SET RATIO 0.99")
        self.assertEqual(app.lbl_ratio.cget("bg"), WARN)
        # Beside the fill, clear of its title, on one line with it.
        app.update()
        pill, title = app.lbl_ratio, app.lbl_context
        self.assertGreater(pill.winfo_rootx(),
                           title.winfo_rootx() + title.winfo_width())
        # Whole: a pixel of its top was cut off once.
        self.assertGreaterEqual(pill.winfo_y(), 0)
        # The box's middle is the middle of the title's capitals.
        f = app.f_title
        capitals = (title.winfo_rooty() + title.winfo_height()
                    - f.metrics("descent") - app._cap_height(f) / 2)
        self.assertAlmostEqual(pill.winfo_rooty() + pill.winfo_height() / 2,
                               capitals, delta=1)
        e = both(menu=1.00, e_lap=3.1, f_lap=3.1 * 0.984, burn_ratio=0.98)
        app = self.show(p, e)
        self.assertEqual(app.lbl_ratio.cget("text"), "")

    def test_waiting_names_no_fill(self):
        self.app._render(Readout(ok=False, status="waiting for your lap time"))
        self.assertEqual(self.app.lbl_tag.cget("text"), "")


    # -- the look (3.2.0): round, fewer boxes, one tile shape ---------------

    def test_a_pit_pin_stays_inside_the_timeline(self):
        # In the mock-up the pin crossed the card's top border (the owner).
        for fuel, rem in ((96.0, 7100.0), (30.0, 2100.0), (60.0, 2080.0)):
            app = self.show(fastest(fuel, rem), estimate(laps_done=4))
            app.update()
            c = app.timeline
            pins = c.find_withtag("pin")
            for pin in pins:
                x0, y0, x1, y1 = c.bbox(pin)
                self.assertGreaterEqual(y0, 0)
                self.assertLessEqual(y1, int(c.cget("height")))
            if fastest(fuel, rem).strategy.stop_laps:
                self.assertTrue(pins)

    def test_left_and_right_mirror_each_other(self):
        # The owner, 23 Dec 2026: the car stood closer to the line than the flag.
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        app.update()
        c = app.timeline
        lines = [c.coords(i) for i in c.find_all() if c.type(i) == "line"
                 and "tick" not in c.gettags(i)]
        car = c.bbox("start")
        flag = [c.coords(i) for i in c.find_withtag("chequer")]
        fx0, fx1 = min(q[0] for q in flag), max(q[2] for q in flag)
        self.assertAlmostEqual(min(q[0] for q in lines) - car[2],
                               fx0 - max(q[2] for q in lines), delta=1)
        self.assertAlmostEqual(car[0], c.winfo_width() - fx1, delta=1)
        self.assertAlmostEqual(car[2] - car[0], fx1 - fx0, delta=1)
        b = app.canvas
        x0, _, x1, _ = b.bbox("shade")
        self.assertAlmostEqual(x0 - b.bbox("minus")[2],
                               b.bbox("plus")[0] - x1, delta=2)

    def test_the_timeline_and_the_bar_are_one_size(self):
        # The owner, 23 Dec 2026: exactly as wide, as thick, one over the other.
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        app.update()
        t, b = app.timeline, app.canvas
        lines = [i for i in t.find_all() if t.type(i) == "line"
                 and "tick" not in t.gettags(i)]
        x0, y0, x1, y1 = b.bbox("shade")
        self.assertEqual(min(t.coords(i)[0] for i in lines) + t.winfo_rootx(),
                         x0 + b.winfo_rootx())
        self.assertEqual(max(t.coords(i)[2] for i in lines) + t.winfo_rootx(),
                         x1 + b.winfo_rootx())
        self.assertEqual({float(t.itemcget(i, "width")) for i in lines},
                         {float(y1 - y0)})

    def test_every_lap_number_on_the_timeline_says_lap(self):
        app = self.show(plan(60.0, 4000.0), estimate(laps_done=4))
        app.update()
        c = app.timeline
        for tag in ("stop_lap", "flag_lap"):
            (word,), (number,) = (c.find_withtag(tag + "_word"),
                                  c.find_withtag(tag))
            self.assertEqual(c.itemcget(word, "text"), "LAP")
            self.assertLess(c.bbox(word)[2], c.bbox(number)[0] + 3)

    def test_the_pins_say_pit_and_keep_clear(self):
        # The owner, 23 Dec 2026. Wider than the P was: not over the chequer, not
        # over each other, and the word inside its box.
        from dataclasses import replace
        p = plan(36.7, 6400.0, frac=0.5)
        flag = p.strategy.flag_laps
        for laps in ((flag - 1,), (flag,), (flag - 2, flag - 1), (2, flag)):
            q = replace(p, strategy=replace(p.strategy, stop_laps=laps))
            app = self.show(q, estimate())
            app.update()
            c = app.timeline
            boxes = sorted(c.coords(i) for i in c.find_withtag("pin"))
            words = sorted(c.bbox(i) for i in c.find_withtag("pin_text"))
            self.assertEqual(len(boxes), len(words))
            self.assertTrue(boxes)
            for box, word in zip(boxes, words):
                self.assertGreater(word[0], box[0])
                self.assertLess(word[2], box[2])
            for a, b in zip(boxes, boxes[1:]):
                self.assertLess(a[2], b[0])
            self.assertLess(boxes[-1][2],
                            min(c.coords(i)[0] for i in c.find_withtag("chequer")))

    def test_two_stops_by_the_flag_keep_their_lap_numbers_apart(self):
        from dataclasses import replace
        p = plan(36.7, 6400.0, frac=0.5)
        flag = p.strategy.flag_laps
        self.assertGreater(flag, 30)
        for gap in range(1, 12):
            for last in (1, 2, 4):
                with self.subTest(gap=gap, last=last):
                    p.strategy = replace(p.strategy, window=None, stop_laps=(
                        flag - last - gap, flag - last))
                    app = self.show(p, estimate(laps_done=480))
                    app.update()
                    c = app.timeline
                    at = sorted(c.bbox(i) for t in ("stop_lap", "flag_lap")
                                for i in c.find_withtag(t))
                    for a, b in zip(at, at[1:]):
                        self.assertLess(a[2], b[0])

    def test_l_is_litres_and_laps_are_written_out(self):
        # The owner, 23 Dec 2026. The unit is part of the number, so as big.
        for fuel, remaining in ((44.3, 2860.0), (60.0, 1920.0)):
            p = plan(fuel, remaining)
            for unit, sign in (("L", " L"), ("%VE", "%"), ("% tank", "%")):
                with self.subTest(fuel=fuel, unit=unit):
                    app = self.show(p, estimate(last=3.0, unit=unit))
                    last = p.strategy.stops_left == 0
                    laps, level = ((app.tile_stay, app.tile_laps) if last
                                   else (app.tile_laps, app.tile_stay))
                    self.assertTrue(laps[0].cget("text").endswith(" LAPS"))
                    self.assertTrue(level[0].cget("text").endswith(sign))
                    c = app.canvas
                    self.assertTrue(c.itemcget(
                        c.find_withtag("likely")[0], "text").endswith(" LAPS"))
                    # The marker holds the whole of it.
                    a, b = c.bbox("likely"), c.bbox("you")
                    self.assertGreater(a[0], b[0])
                    self.assertLess(a[2], b[2])
        from usd.render import with_laps
        self.assertEqual([with_laps(n) for n in ("1.0", "0.9", "11.0")],
                         ["1.0 lap", "0.9 laps", "11.0 laps"])

    def test_now_is_centred_under_the_start_of_the_timeline(self):
        app = self.show(plan(60.0, 4000.0), estimate(laps_done=4))
        app.update()
        c = app.timeline
        (now,) = c.find_withtag("now")
        x0, _, x1, _ = c.bbox(now)
        self.assertGreaterEqual(x0, 0)                      # not cut off
        line = min((i for i in c.find_all() if c.type(i) == "line"),
                   key=lambda i: c.coords(i)[0])
        car = c.bbox("start")
        self.assertAlmostEqual((x0 + x1) / 2, (car[0] + car[2]) / 2, delta=2)
        self.assertGreater(c.coords(line)[0], car[2])
        # The flag's lap likewise, LAP and all: centred under the chequer.
        (lap,) = c.find_withtag("flag_lap")
        fx0 = c.bbox("flag_lap_word")[0]
        _, fy0, fx1, _ = c.bbox(lap)
        self.assertLessEqual(fx1, c.winfo_width())
        squares = [c.coords(i) for i in c.find_withtag("chequer")]
        left = min(q[0] for q in squares)
        right = max(q[2] for q in squares)
        self.assertAlmostEqual((fx0 + fx1) / 2, (left + right) / 2, delta=2)
        # (the text box includes the blank above the digits)
        self.assertGreaterEqual(fy0 + 4, max(q[3] for q in squares))

    def window_on(self, p):
        app = self.show(p, estimate(laps_done=20))
        app.update()
        c = app.timeline
        (green,) = c.find_withtag("window")
        return c, green, [c.itemcget(i, "text") for i in c.find_withtag("window_lap")]

    def test_the_pit_window_is_green_with_its_laps(self):
        from usd.ui import SAFE
        p = plan(60.0, 4000.0)
        first, last = p.strategy.window
        c, green, opens = self.window_on(p)
        self.assertEqual(c.itemcget(green, "fill"), SAFE)
        self.assertEqual(opens, [str(20 + first)])
        (pin,) = c.find_withtag("stop_lap")
        self.assertEqual(c.itemcget(pin, "text"), str(20 + last))
        self.assertEqual(c.itemcget(pin, "fill"), SAFE)
        self.assertTrue(c.find_withtag("now"))

    def test_an_open_window_starts_at_now(self):
        c, green, opens = self.window_on(plan(44.3, 2860.0))
        now = c.bbox(c.find_withtag("now")[0])
        start = min(c.coords(i)[0] for i in c.find_all() if c.type(i) == "line")
        self.assertAlmostEqual(c.coords(green)[0], start, delta=2)
        self.assertEqual(opens, [])

    def test_the_lap_numbers_never_touch(self):
        for fuel in range(8, 100, 6):
            for rem in (2860.0, 4000.0, 7100.0, 12000.0, 86000.0):
                p = plan(float(fuel), rem)
                if p.strategy.window is None:
                    continue
                with self.subTest(fuel=fuel, rem=rem):
                    c, _, _ = self.window_on(p)
                    boxes = sorted(c.bbox(i) for tag in
                                   ("now", "window_lap", "stop_lap", "flag_lap")
                                   for i in c.find_withtag(tag))
                    self.assertGreaterEqual(boxes[0][0], 0)
                    for a, b in zip(boxes, boxes[1:]):
                        self.assertLessEqual(a[2], b[0], boxes)

    def test_the_stops_band_runs_the_full_width_under_the_cards(self):
        app = self.show(plan(96.0, 7100.0), estimate(laps_done=4))
        app.update()
        band = app.stops_band
        self.assertEqual(band.winfo_x(), app.goal_card.winfo_x())
        self.assertEqual(band.winfo_x() + band.winfo_width(),
                         app.fill_card.winfo_x() + app.fill_card.winfo_width())
        self.assertGreater(band.winfo_y(),
                           app.fill_card.winfo_y() + app.fill_card.winfo_height())
        self.assertGreater(app.timeline.winfo_width(), 0.8 * band.winfo_width())

    def test_the_tint_is_on_the_cards_and_tiles_and_nothing_has_an_edge(self):
        """The Quiet look (the owner, 23 Dec 2026): the goal, the fill and the
        four tiles are panels; the bars sit on the window."""
        from usd.ui import BG, PANEL
        app = self.show(plan(96.0, 7100.0), estimate(laps_done=4))
        tiles = [t[0].master.master for t in (app.tile_laps, app.tile_stay,
                                              app.tile_tyres, app.tile_repair)]
        for box, fill in ([(app.goal_card, PANEL), (app.fill_card, PANEL),
                           (app.stops_band, BG)]
                          + [(t, PANEL) for t in tiles]):
            self.assertEqual(box.cget("bg"), fill)
            self.assertEqual(int(box.cget("highlightthickness")), 0)
        app.update()
        # As wide as each other, and level with the panels over them.
        widths = [t.winfo_width() for t in tiles]
        self.assertLessEqual(max(widths) - min(widths), 3, widths)
        self.assertAlmostEqual(tiles[0].winfo_rootx(),
                               app.goal_card.winfo_rootx(), delta=2)
        right = lambda w: w.winfo_rootx() + w.winfo_width()
        self.assertAlmostEqual(right(tiles[3]), right(app.fill_card), delta=2)

    def places(self, app):
        """Where the three bars and the panels stand in the window."""
        app.update()
        x0, y0 = app.winfo_rootx(), app.winfo_rooty()

        def span(c, items):
            at = [c.coords(i) for i in items]
            return (round(min(min(a[::2]) for a in at)) + c.winfo_rootx() - x0,
                    round(min(min(a[1::2]) for a in at)) + c.winfo_rooty() - y0,
                    round(max(max(a[::2]) for a in at)) + c.winfo_rootx() - x0)

        t, g, c = app.timeline, app.gauge, app.canvas
        # The odds bar: a picture, or while it is too early a grey block.
        shade = c.find_withtag("shade") or c.find_withtag("early")
        x, y = c.coords(shade[0])[:2]
        out = {"timeline": span(t, [i for i in t.find_all()
                                    if t.type(i) == "line"
                                    and "tick" not in t.gettags(i)]),
               "burn": span(g, [i for i in g.find_all()
                                if g.type(i) == "rectangle"
                                and "needle" not in g.gettags(i)]),
               "odds": (round(x) + c.winfo_rootx() - x0,
                        round(y) + c.winfo_rooty() - y0)}
        for name, w in (("goal", app.goal_card), ("fill", app.fill_card),
                        ("tiles", app.tiles)):
            out[name] = (w.winfo_rooty() - y0, w.winfo_height(), w.winfo_width())
        return out

    def test_the_bars_never_move_whatever_stands_round_them(self):
        # The owner, 23 Dec 2026. A warning pushed them up by 31 px, a number in
        # smaller type by 3, and the flag's lap moved the timeline's end by 48.
        from usd.render import Goal
        from usd.ui import BAD, GOOD, RISKY, WARN
        first = None
        two = plan(44.3, 2860.0)
        two.or_laps = two.laps_to_flag + 1
        cases = (
            ("one stop", plan(44.3, 2860.0), estimate(last=3.0), {}),
            ("a warning", plan(44.3, 2860.0), estimate(last=3.0),
             {"warnings": ["something to say"]}),
            ("no stop", plan(60.0, 1920.0), estimate(laps_done=2, last=3.0), {}),
            ("two stops", plan(36.7, 6400.0, frac=0.5), estimate(last=4.0), {}),
            ("lap 900", plan(36.7, 6400.0, frac=0.5),
             estimate(laps_done=880, last=3.0), {}),
            ("either count", two, estimate(last=3.4), {}),
            ("four tyres", plan(44.3, 2860.0), estimate(last=2.0),
             {"tyres_from": "menu", "tyres": True}),
            ("tyres unread", plan(44.3, 2860.0), estimate(last=2.0),
             {"tyres_from": "unread"}))
        for name, p, e, kw in cases:
            with self.subTest(name):
                got = self.places(self.show(p, e, **kw))
                first = first or got
                self.assertEqual(got, first)
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for goal in (Goal("SAVE FUEL TO THE FLAG", number="102.4",
                          unit="LAPS", lap="LAP 812", note="X", tone="bad"),
                     Goal("X", text="LEAVE NOW", tone="good"),
                     Goal("X", number="3.4")):
            app._set_goal(goal)
            self.assertEqual(self.places(app), first, goal)
        for colour in (GOOD, RISKY, BAD):
            app._pill(app.lbl_risk, "EXTRA LAP POSSIBLE", colour)
            app._pill(app.lbl_ratio, "SET RATIO 0.99", WARN)
            self.assertEqual(self.places(app), first, colour)

    def test_the_lap_count_is_words_until_it_is_red(self):
        """Only the words, not a solid pill - but red asks for something."""
        from usd.ui import BAD, RISKY
        app = self.show(plan(96.0, 7100.0))
        pill = app.lbl_risk
        for colour, solid in ((RISKY, 0), (BAD, 1)):
            pill.config(text="EXTRA LAP", bg=colour)
            kinds = [pill.type(i) for i in pill.find_all()]
            self.assertEqual(kinds.count("rectangle"), solid)
            self.assertEqual(pill.cget("bg"), colour)

    def test_the_four_tiles_are_one_shape(self):
        app = self.show(plan(96.0, 7100.0), tyres_from="menu")
        vals = [t[0] for t in (app.tile_laps, app.tile_stay, app.tile_tyres,
                               app.tile_repair)]
        self.assertEqual(len({str(v.cget("font")) for v in vals}), 1)
        self.assertEqual(app.tile_tyres[0].cget("text"), "NO")
        self.assertTrue(app.tile_tyres[1].cget("text").startswith("TYRE CHANGE"))

    def test_the_bars_have_square_ends(self):
        # Round ends came out stepped on the dash screen (the owner): the
        # nothing is round, the pins and the markers neither (23 Dec 2026).
        app = self.show(plan(44.3, 2860.0), estimate(laps_done=4, last=3.0))
        app.update()
        for c in (app.gauge, app.timeline, app.canvas):
            self.assertTrue(c.find_all())
            self.assertNotIn("oval", [c.type(i) for i in c.find_all()])
        for c, tag in ((app.gauge, "needle"), (app.timeline, "pin"),
                       (app.canvas, "you")):
            self.assertEqual(c.type(c.find_withtag(tag)[0]), "rectangle", tag)

    def test_now_is_a_car_as_high_as_the_flag(self):
        # The owner, 23 Dec 2026: a bit wider than the chequer, the same height.
        from usd.ui import CAR
        self.assertEqual({len(row) for row in CAR}, {len(CAR[0])})
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        app.update()
        c = app.timeline
        car = c.bbox("start")
        flag = [c.coords(i) for i in c.find_withtag("chequer")]
        top, bottom = min(q[1] for q in flag), max(q[3] for q in flag)
        self.assertEqual((car[1], car[3]), (top, bottom))
        self.assertGreater(car[2] - car[0], bottom - top)
        self.assertGreaterEqual(car[0], 0)
        self.assertGreater(c.bbox("now")[1] + 6, car[3])
        for line in (i for i in app.timeline.find_all()
                     if app.timeline.type(i) == "line"):
            self.assertEqual(app.timeline.itemcget(line, "capstyle"), "butt")

    def test_a_stop_now_says_safe_only_when_it_is(self):
        # The owner, 23 Dec 2026.
        from dataclasses import replace
        p = plan(44.3, 2860.0)
        self.assertTrue(p.is_last_stop and not p.recommended_limited)
        says = lambda q: self.show(q).tile_stay[1].cget("text")
        self.assertEqual(says(p), "VE IF YOU STOP NOW (SAFE)")
        for q in (replace(p, recommended_limited=True),     # the tank is short
                  replace(p, is_last_stop=False),           # another stop after
                  replace(p, distribution_available=False)):    # a guess
            self.assertEqual(says(q), "VE IF YOU STOP NOW")
        saving = replace(p, strategy=replace(p.strategy, flat_stops=1,
                                             flat_fill=(80.0, 77.0)))
        self.assertTrue(says(saving).endswith("(SAFE)"))
        saving.strategy.flat_fill = (100.0, 100.0)
        self.assertFalse(says(saving).endswith("(SAFE)"))

    def test_each_fill_says_how_many_laps_it_gives(self):
        # The owner, 23 Dec 2026: all of them from here, not from the stop on.
        # RISKY is the likely flag, as the tile has it, and SAFE a lap more.
        from usd.render import laps_likely_text, laps_text
        from usd.strategy import laps_on_fill
        p = next(q for q in (plan(44.3, 2860.0, frac=f / 100)
                             for f in range(30, 96, 3))
                 if 0.0 < q.extra_lap_probability <= 0.05)
        app = self.show(p, estimate())
        self.assertTrue(app.col_risky.winfo_manager())
        self.assertEqual(app.lbl_laps_risky.cget("text"),
                         f"{laps_likely_text(p)} LAPS")
        self.assertEqual(app.lbl_fill_laps.cget("text"),
                         f"{laps_text(p, p.laps_to_flag + 1)} LAPS")
        # The figures stand out, the word does not.
        from usd.ui import LIT
        for c, n in ((app.lbl_laps_risky, laps_likely_text(p)),
                     (app.lbl_fill_laps, laps_text(p, p.laps_to_flag + 1))):
            self.assertEqual([c.itemcget(i, "text") for i in c.find_all()
                              if c.itemcget(i, "fill") == LIT], [n])
        # In from the fill to the laps, the way the fill was worked out.
        need = lambda n, at: _laps_of_fuel_needed(at + n, at, SETTINGS)
        for n in (1, 2, 13, 30):
            level = (need(n, 5) * SETTINGS.fuel_per_lap + SETTINGS.reserve)
            self.assertEqual(laps_on_fill(level, 5, SETTINGS), n)
            self.assertEqual(laps_on_fill(level - 0.01, 5, SETTINGS), n - 1)
        self.assertEqual(laps_on_fill(0.0, 5, SETTINGS), 0)
        # No plan, no laps.
        app._blank("waiting")
        self.assertEqual(app.lbl_fill_laps.cget("text"), "")

    def test_the_laps_of_a_fill_stay_inside_its_column(self):
        from usd.render import Fill
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        app._set_fill(Fill("then fill to", "safe", 100.0, "safe", "risky", 97.0,
                           laps="188.4 laps", risky_laps="187.4 laps"),
                      estimate(last=3.0))
        app.update()
        for label, col in ((app.lbl_fill_laps, app.col_safe),
                           (app.lbl_laps_risky, app.col_risky)):
            self.assertGreaterEqual(label.winfo_width(), label.winfo_reqwidth())
            self.assertLessEqual(label.winfo_rootx() + label.winfo_width(),
                                 col.winfo_rootx() + col.winfo_width())

    def test_a_note_too_long_beside_the_laps_is_left_out(self):
        from usd.render import Fill
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for note, there in (("100% of tank", True),
                            ("set tank_capacity for litres", False)):
            app._set_fill(Fill("then fill to", "estimate", 45.0, "plain",
                               note=note, laps="102.4 laps"), estimate(last=3.0))
            app.update()
            self.assertEqual(bool(app.lbl_fill_note.cget("text")), there, note)
            self.assertIn("102.4", app.lbl_fill_laps.cget("text"))

    def test_a_fill_has_its_unit_and_litres_beside_it(self):
        # The owner, 23 Dec 2026: "% VE" stood under a number that said % already.
        from usd.render import Fill
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        e = estimate(last=3.0)
        for value, risky in ((45.0, 42.0), (100.0, 97.0), (100.0, None)):
            app._set_fill(Fill("then fill to", "safe", value, "safe",
                               "risky" if risky else "", risky), e)
            app.update()
            shown = [(app.lbl_add, app.lbl_unit, app.lbl_litres)]
            if risky:
                shown.append((app.lbl_add_risky, app.lbl_unit_risky,
                              app.lbl_litres_risky))
            edge = app.fill_card.winfo_rootx() + app.fill_card.winfo_width()
            for num, unit, litres in shown:
                self.assertEqual(unit.cget("text"), "% VE")
                self.assertRegex(litres.cget("text"), r"^\d+ L$")
                for w in (num, unit, litres):
                    self.assertGreaterEqual(w.winfo_width(), w.winfo_reqwidth())
                    self.assertLess(w.winfo_rootx() + w.winfo_width(), edge)
                # The litres at the number's top, the unit at its foot.
                self.assertLess(litres.winfo_rooty() + litres.winfo_height(),
                                unit.winfo_rooty())
                self.assertLess(abs(litres.winfo_rooty() - num.winfo_rooty()), 12)
            if risky:
                self.assertLess(app.lbl_unit.winfo_rootx()
                                + app.lbl_unit.winfo_width(),
                                app.lbl_add_risky.winfo_rootx())
        # Nothing pushes the note in when there is no name before it.
        app._set_fill(Fill("then fill to", "", 100.0, note="last stop: 62%"), e)
        app.update()
        self.assertLessEqual(abs(app.lbl_fill_note.winfo_rootx()
                                 - app.lbl_add.winfo_rootx()), 2)
        # Alone, it is as big as the goal's number, and on the same line.
        self.assertEqual(app.lbl_add.cget("height"), app.lbl_goal_num.cget("height"))
        self.assertEqual(app.lbl_add.winfo_rooty(), app.lbl_goal_num.winfo_rooty())

    def test_the_big_numbers_are_midway_between_title_and_note(self):
        # The owner, 23 Dec 2026: the same space over them as under them.
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        app.update()
        big, title, note = app.f_goal, app.f_title, app.f_note
        for head, num, foot in (
                (app.lbl_goal, app.lbl_goal_num, app.lbl_goal_note),
                (app.lbl_context, app.lbl_add, app.lbl_tag)):
            base = num.winfo_rooty() + num.winfo_height() - big.metrics("descent")
            over = (base - round(1.025 * app._cap_height(big))
                    - (head.winfo_rooty() + head.winfo_height()
                       - title.metrics("descent")))
            under = (foot.winfo_rooty() + 3 + note.metrics("ascent")
                     - app._cap_height(note) - base)
            self.assertAlmostEqual(over, under, delta=2)

    def test_words_stand_in_the_middle_of_their_box(self):
        # The owner, 23 Dec 2026: EXTRA LAP POSSIBLE looked low in its box.
        from usd.ui import BAD, RISKY
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for pill, text, colour in ((app.lbl_risk, "EXTRA LAP POSSIBLE", BAD),
                                   (app.lbl_ratio, "SET RATIO 0.99", RISKY)):
            pill.config(text=text, bg=colour)
            app.update()
            (word,) = [i for i in pill.find_all() if pill.type(i) == "text"]
            f = pill._font
            base = pill.bbox(word)[1] + f.metrics("ascent")
            over = base - app._cap_height(f)
            under = int(pill.cget("height")) - base
            # To the pixel: SET RATIO 0.99 stood one low and it showed.
            self.assertEqual(over, under, msg=text)

    def test_the_words_on_the_two_bars_stand_in_the_middle_of_their_box(self):
        app = self.show(plan(44.3, 2860.0), estimate(last=3.0))
        for c, tag, box, f in ((app.timeline, "pin_text", "pin", app.f_pin),
                               (app.canvas, "likely", "you", app.f_mark)):
            top, bottom = c.coords(box)[1::2]
            base = c.bbox(tag)[1] + f.metrics("ascent")
            self.assertAlmostEqual(base - app._cap_height(f) - top,
                                   bottom - base, delta=1, msg=tag)

    def test_a_pill_is_drawn_and_still_answers_like_a_label(self):
        from usd.ui import ON_COLOUR, STRAT, Pill
        app = self.show(fastest(96.0, 7100.0), estimate(laps_done=4))
        pill = app.lbl_ratio
        app._pill(pill, "A STATE", STRAT)
        self.assertIsInstance(pill, Pill)
        self.assertEqual(pill.cget("bg"), STRAT)
        self.assertEqual(pill.cget("fg"), ON_COLOUR)
        self.assertTrue(pill.find_all())
        # No text, nothing drawn.
        app._pill(pill, "", STRAT)
        self.assertEqual(pill.find_all(), ())

    def test_waiting_is_one_card_that_says_what_for(self):
        app = self.app
        app._render(Readout(ok=False,
                            status="waiting for energy per lap, your lap time"))
        app.update()
        self.assertEqual(app.wait_card.winfo_manager(), "pack")
        for hidden in (app.main, app.canvas):
            self.assertEqual(hidden.winfo_manager(), "")
        self.assertEqual(app.lbl_wait.cget("text"), "WAITING")
        self.assertEqual(app.lbl_wait_for.cget("text"), "FOR THE GAME TO REPORT")
        self.assertEqual([w.cget("text") for w in app.wait_pills.winfo_children()],
                         ["ENERGY PER LAP", "YOUR LAP TIME"])
        # Anything else is said as it is, with no pills.
        app._render(Readout(ok=False, status="not trusting the race clock: jumped"))
        self.assertEqual(app.lbl_wait_for.cget("text"),
                         "NOT TRUSTING THE RACE CLOCK: JUMPED")
        self.assertEqual(app.wait_pills.winfo_children(), [])
        # A plan brings the cards back, in reading order.
        app = self.show(plan(96.0, 7100.0))
        app.update()
        self.assertEqual(app.wait_card.winfo_manager(), "")
        self.assertEqual(app.main.winfo_manager(), "pack")
        self.assertLess(app.main.winfo_rooty(), app.canvas.winfo_rooty())


class TestActualRatio(unittest.TestCase):
    """The ratio the car runs at, never the pit menu's when there is better."""

    def test_the_api_figures_come_first(self):
        from usd.energy import actual_ratio
        self.assertEqual(actual_ratio(0.98, 3.0, 3.1, 0.83), (0.98, "api"))

    def test_then_what_was_burnt_lap_by_lap(self):
        from usd.energy import actual_ratio
        r, src = actual_ratio(None, 3.0, 3.1, 0.83)
        self.assertEqual(src, "burn")
        self.assertAlmostEqual(r, 3.0 / 3.1)

    def test_the_menu_only_as_a_last_resort(self):
        from usd.energy import actual_ratio
        self.assertEqual(actual_ratio(None, None, None, 0.83), (0.83, "menu"))
        self.assertEqual(actual_ratio(None, None, None, None), (None, "unset"))

    def test_nonsense_is_not_a_ratio(self):
        from usd.energy import actual_ratio
        self.assertEqual(actual_ratio(5.0, 30.0, 3.0, 0.83), (0.83, "menu"))

    def test_it_reaches_the_estimate_from_the_game(self):
        # Litres and VE reported live, the menu saying something else: the
        # car's own figure wins, and the menu's is kept to compare.
        from usd.estimator import Estimator
        from usd.sources.sim import SimSource
        src = SimSource(fuel_ratio=0.83)
        est = Estimator()
        for _ in range(40):
            snap = src.read()
            snap.fuel_ratio = 0.95             # the pit menu, set differently
            est.update(snap)
        e = est.estimate()
        self.assertEqual(e.burn_ratio_source, "api")
        self.assertAlmostEqual(e.burn_ratio, 0.83, places=2)
        self.assertEqual(e.menu_ratio, 0.95)

    def test_the_screen_shows_the_measured_ratio_only(self):
        from usd.render import ratio_view
        self.assertEqual(ratio_view(estimate(burn_ratio=0.97, menu_ratio=0.83)),
                         ("0.97", "API"))
        self.assertEqual(ratio_view(estimate(burn_ratio=0.96, burn_from="burn")),
                         ("0.96", "BURN"))
        self.assertIsNone(ratio_view(estimate(burn_ratio=0.83, burn_from="menu",
                                              menu_ratio=0.83)))
        self.assertIsNone(ratio_view(estimate()))


class TestBurnTarget(unittest.TestCase):
    def test_a_stop_to_save_sets_the_target(self):
        g = plan(96.0, 7100.0).strategy
        self.assertEqual(g.target_per_lap, (g.save.target_per_lap, "save"))

    def test_otherwise_the_plan_burn_with_stops_left(self):
        g = plan(96.0, 7600.0).strategy
        burn, mode = g.target_per_lap
        self.assertEqual(mode, "plan")
        # The most that still makes the lap of the stop: never under today's.
        self.assertGreaterEqual(burn, g.now_per_lap)
        self.assertLess(burn, g.now_per_lap * 1.05)

    def test_no_stop_and_fuel_to_spare_is_free(self):
        g = plan(60.0, 1800.0).strategy
        self.assertEqual(g.target_per_lap[1], "free")

    def test_a_plan_that_only_just_works_holds(self):
        g = plan(60.0, 1800.0).strategy
        tight = type(g)(**{**g.__dict__, "save": None, "hold_per_lap": 3.0})
        self.assertEqual(tight.target_per_lap, (3.0, "hold"))

    def test_the_stop_laps_run_to_the_flag(self):
        g = plan(36.7, 6400.0, frac=0.5).strategy
        self.assertEqual(len(g.stop_laps), g.stops_left)
        self.assertEqual(list(g.stop_laps), sorted(g.stop_laps))
        self.assertLess(g.stop_laps[-1], g.flag_laps)
        self.assertEqual(g.stop_laps[-1], g.last_stop.crossing)


class TestLastLapBurn(unittest.TestCase):
    """The lap just driven, alone - what the gauge's needle shows."""

    def car(self, laps, in_pits=False):
        return SimpleNamespace(laps_completed=laps, in_pits=in_pits)

    def test_it_is_the_lap_just_completed(self):
        from usd.estimator import ConsumptionTracker
        t = ConsumptionTracker()
        t.update(self.car(1), 90.0)       # joined mid-lap: baseline only
        t.update(self.car(2), 87.0)       # first crossing: baseline
        self.assertIsNone(t.last_burn)
        t.update(self.car(3), 84.0)
        self.assertAlmostEqual(t.last_burn, 3.0)
        t.update(self.car(4), 80.5)
        self.assertAlmostEqual(t.last_burn, 3.5)

    def test_a_lap_through_the_pits_has_none(self):
        from usd.estimator import ConsumptionTracker
        t = ConsumptionTracker()
        for lap, level in ((1, 90.0), (2, 87.0), (3, 84.0)):
            t.update(self.car(lap), level)
        t.update(self.car(3, in_pits=True), 83.5)
        t.update(self.car(4), 99.0)       # out-lap crossing after a refuel
        self.assertIsNone(t.last_burn)

    def test_the_estimate_reports_it_in_the_planning_unit(self):
        e = Estimate(ok=True, energy_last_lap=3.1, fuel_last_lap=2.9,
                     tank_pct_last_lap=4.0, limit_unit="L")
        self.assertEqual(e.limit_last_lap, 2.9)
        e.limit_unit = "%VE"
        self.assertEqual(e.limit_last_lap, 3.1)


class TestSaveOptions(unittest.TestCase):
    """Flat out, save 1 lap, save 2 laps a stint: the stops each needs."""

    def test_flat_out_is_the_stops_left(self):
        g = plan(96.0, 7100.0).strategy
        self.assertEqual([o.stops for o in g.options], [2, 1])
        self.assertEqual(g.options[0].stops, g.stops_left)
        self.assertEqual(g.options[0].target_per_lap, g.now_per_lap)

    def test_saving_never_needs_more_stops(self):
        for remaining in (5000.0, 6900.0, 7100.0, 7600.0, 9000.0):
            with self.subTest(remaining=remaining):
                stops = [o.stops for o in plan(96.0, remaining).strategy.options]
                self.assertEqual(stops, sorted(stops, reverse=True))

    def test_it_agrees_with_the_save_a_stop_offer(self):
        # Within the limit: the save drops the stop.
        g = plan(96.0, 7100.0).strategy
        self.assertTrue(g.save.feasible)
        self.assertEqual(g.options[-1].stops, g.save.stops)
        self.assertLess(g.options[-1].target_per_lap, g.now_per_lap)
        # Beyond it: driving as now is all there is.
        g = plan(96.0, 7600.0).strategy
        self.assertFalse(g.save.feasible)
        self.assertEqual(g.options[-1].stops, g.stops_left)

    def test_the_console_names_them(self):
        from usd.render import options_line
        g = plan(96.0, 7100.0).strategy
        self.assertEqual(options_line(g.options[0]), "as now 2 stops")
        self.assertTrue(options_line(g.options[-1]).startswith("saving 1 stop ("))


class TestFastestOption(unittest.TestCase):
    """Which of flat out / save 1 / save 2 gets to the flag first."""

    def test_a_cheap_save_that_drops_a_stop_is_fastest(self):
        g = plan(96.0, 7100.0).strategy
        best = g.options[g.best]
        self.assertGreater(best.save_laps, 0)
        self.assertLess(best.stops, g.stops_left)
        self.assertLess(best.net_seconds, 0.0)
        self.assertTrue(g.saving_is_fastest)
        self.assertEqual(g.target_per_lap, (best.target_per_lap, "save"))

    def test_a_save_dearer_than_the_stop_loses_to_flat_out(self):
        g = plan(96.0, 7100.0, save_cost=2.0).strategy
        self.assertEqual(g.best, 0)
        self.assertGreater(g.options[-1].net_seconds, 0.0)
        self.assertFalse(g.saving_is_fastest)
        self.assertNotEqual(g.target_per_lap[1], "save")
        from usd.render import fastest_title
        self.assertEqual(fastest_title(g), "NOT SAVING IS FASTEST")

    def test_with_nothing_to_gain_flat_out_is_called(self):
        # No option takes a stop away: saving buys nothing.
        g = plan(96.0, 7600.0).strategy
        self.assertEqual(g.best, 0)
        self.assertTrue(all(o.net_seconds == 0.0 for o in g.options))

    def test_on_a_tie_the_least_saving_wins(self):
        for remaining in (5000.0, 6900.0, 7100.0, 9000.0):
            g = plan(96.0, remaining).strategy
            best = g.options[g.best]
            for o in g.options[:g.best]:
                self.assertGreater(o.net_seconds, best.net_seconds - 1e-6)


def fastest(fuel, remaining, frac=0.3, **kw):
    from usd.strategy import plan_fastest
    return plan_fastest(now=0.0, time_remaining=remaining,
                        leader=CarTiming(0.4, 94.5, 1, 34.0),
                        me=CarTiming(frac, 109.5), fuel_now=fuel,
                        settings=SETTINGS, sigma_leader=0.7, sigma_me=0.6,
                        mc_runs=300, seed=3, **kw)


class TestTheDisplayFollowsTheFastestPlan(unittest.TestCase):
    """When saving is fastest, the fills and the timeline are the saving
    plan's - not "full tank + 1 more" beside a one-stop strategy."""

    def test_saving_fastest_plans_the_stops_it_promises(self):
        flat, p = plan(96.0, 7100.0), fastest(96.0, 7100.0)
        g = p.strategy
        self.assertEqual(flat.strategy.stops_left, 2)
        self.assertTrue(g.following_save)
        self.assertEqual(g.stops_left, g.options[g.best].stops)
        self.assertEqual(g.stops_left, 1)
        self.assertEqual(len(g.stop_laps), 1)            # one pin on the timeline
        self.assertEqual(g.flat_stops, 2)

    def test_the_options_and_your_burn_stay_the_flat_out_ones(self):
        flat, p = plan(96.0, 7100.0).strategy, fastest(96.0, 7100.0).strategy
        self.assertEqual(p.options[0], flat.options[0])
        self.assertEqual([o.stops for o in p.options],
                         [o.stops for o in flat.options])
        self.assertEqual(p.best, flat.best)
        self.assertEqual(p.now_per_lap, flat.now_per_lap)
        # This stint: no less than makes the lap of its stop.
        burn, mode = p.target_per_lap
        self.assertEqual(mode, "save")
        self.assertGreaterEqual(burn, p.options[p.best].target_per_lap)
        self.assertLess(burn, p.now_per_lap)

    def test_the_burn_asked_for_does_the_stint_after_the_stop_too(self):
        # 2.96 was the fuel there is over the laps there are. What is aboard
        # at the stop is lost to a fill that only goes to full, so the stint
        # after it needed 2.93: asked for after the stop, or not reachable.
        flat, p = plan(96.0, 7100.0).strategy, fastest(96.0, 7100.0).strategy
        even = flat.options[flat.best].target_per_lap
        burn = p.options[p.best].target_per_lap
        self.assertLess(burn, even)
        self.assertGreaterEqual(p.next_limit, burn)
        # And it is still the faster way, by less than the even figure said.
        self.assertLess(flat.options[flat.best].net_seconds,
                        p.options[p.best].net_seconds)
        self.assertLess(p.options[p.best].net_seconds, 0.0)

    def test_flat_out_fastest_leaves_the_plan_alone(self):
        flat = plan(96.0, 7100.0, save_cost=2.0)
        p = fastest(96.0, 7100.0, save_cost=2.0)
        self.assertFalse(p.strategy.following_save)
        self.assertEqual(p.fill_to, flat.fill_to)
        self.assertEqual(p.strategy.stops_left, flat.strategy.stops_left)

    def test_the_pill_names_the_save_the_plan_follows(self):
        g = fastest(96.0, 7100.0).strategy
        self.assertEqual(g.stops_left, 1)
        from usd.render import fastest_title
        self.assertTrue(fastest_title(g).startswith("FASTEST: SAVING"))


def both(energy=60.0, fuel=59.0, e_lap=3.1, f_lap=3.05, menu=None, **kw):
    """An estimate with energy AND reported fuel measured over full laps."""
    e = estimate(**kw)
    e.energy, e.fuel = energy, fuel
    e.energy_per_lap, e.fuel_per_lap = e_lap, f_lap
    e.energy_samples = e.fuel_samples = 4
    e.menu_ratio = menu
    return e


class TestFuelOrEnergy(unittest.TestCase):
    """Which runs out first this stint, and the ratio that keeps it energy
    (the owner, 14 Dec 2026: running out of fuel ends the race)."""

    def test_energy_limits_when_the_fuel_outlasts_it(self):
        from usd.energy import stint_limit
        by = stint_limit(both(energy=60.0, fuel=62.0))
        self.assertFalse(by.by_fuel)
        self.assertAlmostEqual(by.laps_energy, 60.0 / 3.1)
        self.assertAlmostEqual(by.laps_fuel, 62.0 / 3.05)
        self.assertAlmostEqual(by.usable_energy, 60.0)

    def test_fuel_limits_when_it_is_gone_first(self):
        from usd.energy import stint_limit
        by = stint_limit(both(energy=60.0, fuel=50.0))
        self.assertTrue(by.by_fuel)
        # As energy, what can be burnt is what the fuel lasts for.
        self.assertAlmostEqual(by.usable_energy, 50.0 / 3.05 * 3.1)
        self.assertLess(by.usable_energy, 60.0)

    def test_level_pegging_is_not_called_fuel(self):
        from usd.energy import stint_limit
        # A twentieth of a lap short: the plan takes it, the label does not.
        by = stint_limit(both(energy=60.0, fuel=60.0 / 3.1 * 3.05 - 0.15))
        self.assertLess(by.laps_fuel, by.laps_energy)
        self.assertFalse(by.by_fuel)
        self.assertLess(by.usable_energy, 60.0)

    def test_it_is_not_judged_on_litres_nobody_measured(self):
        from usd.energy import stint_limit
        e = both()
        e.fuel_reported = False                      # derived from a ratio
        self.assertIsNone(stint_limit(e))
        e = both()
        e.fuel_samples = 1                           # not yet over full laps
        self.assertIsNone(stint_limit(e))
        e = both(unit="L")                           # no virtual energy at all
        self.assertIsNone(stint_limit(e))
        self.assertIsNone(stint_limit(estimate()))   # no fuel burn measured

    def test_the_ratio_to_set_sits_just_above_the_burn(self):
        from usd.energy import stint_limit
        # Burning 0.984 L per %VE: 0.99 leaves headroom, 0.98 would not.
        by = stint_limit(both(e_lap=3.1, f_lap=3.1 * 0.984))
        self.assertAlmostEqual(by.ratio_needed, 0.99)
        # Exactly on a hundredth still gets the next one up.
        by = stint_limit(both(e_lap=3.0, f_lap=3.0 * 0.98))
        self.assertAlmostEqual(by.ratio_needed, 0.99)
        self.assertGreater(by.ratio_needed, by.burn_ratio)

    def test_raising_the_ratio_is_advised_only_when_needed(self):
        from usd.render import limit_warnings, ratio_advice
        p = plan(96.0, 7100.0)                       # stops to come
        burn = dict(e_lap=3.1, f_lap=3.1 * 0.984)
        # The menu is below the burn: raise it, and say to what.
        e = both(menu=0.95, **burn)
        self.assertAlmostEqual(ratio_advice(p, e), 0.99)
        self.assertTrue(any("raise the fuel ratio to 0.99" in w and "0.95" in w
                            for w in limit_warnings(p, e)))
        # The menu already covers it: nothing to do.
        self.assertIsNone(ratio_advice(p, both(menu=0.99, **burn)))
        # Under the setting, level with it, or less than 0.5% over it: no
        # call (the owner). 0.984 is 0.41% over 0.98; 0.842 is 0.24% over 0.84.
        self.assertIsNone(ratio_advice(p, both(menu=0.985, **burn)))
        self.assertIsNone(ratio_advice(p, both(menu=0.84, e_lap=3.0, f_lap=2.52)))
        self.assertIsNone(ratio_advice(p, both(menu=0.98, **burn)))
        self.assertIsNone(
            ratio_advice(p, both(menu=0.84, e_lap=3.0, f_lap=3.0 * 0.842)))
        # 0.5% over and beyond, it is: 0.8442 against 0.84, 0.85 against 0.84.
        self.assertAlmostEqual(
            ratio_advice(p, both(menu=0.84, e_lap=3.0, f_lap=3.0 * 0.8442)), 0.85)
        self.assertAlmostEqual(
            ratio_advice(p, both(menu=0.84, e_lap=3.0, f_lap=3.0 * 0.85)), 0.86)
        self.assertIsNone(ratio_advice(p, both(menu=1.05, **burn)))
        self.assertEqual(limit_warnings(p, both(menu=1.05, fuel=70.0, **burn)), [])
        # The menu cannot be read: advised only once fuel is the limit.
        self.assertIsNone(ratio_advice(p, both(menu=None, fuel=62.0, **burn)))
        self.assertAlmostEqual(ratio_advice(p, both(menu=None, fuel=50.0, **burn)), 0.99)
        # No stop to come: no menu to set it in.
        self.assertIsNone(ratio_advice(plan(96.0, 1500.0), both(menu=0.95, **burn)))

    def test_the_tile_names_what_runs_out_first(self):
        from usd.render import limit_name
        self.assertEqual(limit_name(both(energy=60.0, fuel=62.0)), "VE")
        self.assertEqual(limit_name(both(energy=60.0, fuel=50.0)), "FUEL")
        self.assertEqual(limit_name(estimate()), "VE")     # litres not measured
        for unit in ("L", "% tank"):                       # no VE in the car
            e = both()
            e.limit_unit = unit
            self.assertEqual(limit_name(e), "FUEL")

    def test_the_plan_runs_on_whichever_is_shorter(self):
        def readout(fuel):
            est = both(energy=60.0, fuel=fuel)
            est.limit_capacity, est.time_remaining = 100.0, 7100.0
            est.session_elapsed, est.clock_ok = 600.0, True
            est.leader_stops_estimated = 0
            engine = Engine(Config(log_races=False))
            engine.estimator.estimate = lambda **kw: est
            r = engine._readout()
            self.assertTrue(r.ok, r.status)
            return r

        plenty, short = readout(62.0), readout(40.0)
        self.assertLess(short.plan.laps_can_stay_out,
                        plenty.plan.laps_can_stay_out - 5)
        self.assertFalse(any("fuel runs out" in w for w in plenty.warnings))
        self.assertIn("fuel runs out before energy", short.warnings[0])

    def test_a_fuel_limited_burn_is_judged_in_litres(self):
        from usd.render import burn_too_high
        p = plan(96.0, 1500.0)
        limit = p.strategy.limit_per_lap
        e = both(energy=60.0, fuel=40.0)
        ratio = 3.05 / 3.1
        e.energy_recent = (limit * 0.5, 3)           # energy looks fine...
        e.fuel_recent = (limit * ratio * 1.1, 3)     # ...the litres do not
        text = burn_too_high(p, e)
        self.assertIn(" L", text)
        self.assertNotIn("%VE", text)
        e.fuel_recent = (limit * ratio * 0.9, 3)
        self.assertIsNone(burn_too_high(p, e))


class TestBurnTooHighToFinish(unittest.TestCase):
    """The last stint: the average of the last three laps against the most
    a lap may burn and still reach the flag (the owner, 14 Dec 2026)."""

    def est(self, recent, **kw):
        e = estimate(**kw)
        e.energy_recent = recent
        return e

    def test_it_says_how_much_and_over_how_many_laps(self):
        from usd.render import burn_too_high
        p = plan(96.0, 1500.0)
        limit = p.strategy.limit_per_lap
        text = burn_too_high(p, self.est((limit + 0.5, 3)))
        self.assertIn("last 3 laps", text)
        self.assertIn(f"{limit + 0.5:.2f} %VE", text)
        self.assertIn(f"max {p.burn_that_does:.2f} %VE", text)
        self.assertIn("last lap ", burn_too_high(p, self.est((limit + 0.5, 1))))

    def test_not_when_the_burn_reaches_the_flag(self):
        from usd.render import burn_too_high
        p = plan(96.0, 1500.0)
        # Not the reserve: that is red all race for 0.6 L left (26 Dec 2026).
        most = p.burn_that_does
        self.assertGreater(most, p.strategy.finish_per_lap)
        self.assertIsNone(burn_too_high(p, self.est((most * 0.98, 3))))
        self.assertIsNone(burn_too_high(p, self.est((most, 3))))
        self.assertIsNotNone(burn_too_high(p, self.est(
            (most * 1.006, 3))))
        self.assertIsNone(burn_too_high(p, self.est(None)))       # no laps yet

    def test_a_short_tank_is_never_green_for_want_of_a_clean_lap(self):
        # Found 23 Dec 2026: a stop would cost just the time of the last lap,
        # so none is planned, and the tank is most of a lap short without it.
        from usd.render import burn_too_high, goal_view
        s = FuelSettings(
            fuel_per_lap=7.0544, tank_capacity=75.0, reserve=1.0,
            refuel_rate=2.4, refuel_overhead=3.0, pit_lane_loss=30.0,
            pit_exit_fraction=0.05, pit_lane_fuel=0.3, pit_loss_sigma=5.0,
            normal_per_lap=7.0544)
        race = dict(now=0.0, time_remaining=1042.97,
                    leader=CarTiming(0.60227, 99.36, 2, 40.0),
                    me=CarTiming(0.2331, 112.772), fuel_now=69.856,
                    settings=s, sigma_leader=0.8, sigma_me=0.8,
                    mc_runs=300, seed=3)
        # Since 24 Dec 2026 that is a save, or without one the stop.
        p = plan_fastest(**race)
        self.assertTrue(p.strategy.only_if_saving)
        self.assertEqual(plan_fastest(allow_save=False, **race)
                         .strategy.stops_left, 1)
        # In all the same, it is filled as if there had been no save.
        self.assertFalse(p.made_now().strategy.following_save)
        self.assertGreater(p.made_now().fill_laps, p.laps_to_flag - 2)
        # And should it come up all the same: red.
        p = replace(p, left_at_flag=-4.0, strategy=replace(
            p.strategy, following_save=False, flat_stops=0))
        e = self.est(None)
        self.assertIn(": burning 7.05 %VE", burn_too_high(p, e))
        self.assertEqual(goal_view(p, e).tone, "bad")
        e.in_pits = True
        self.assertIsNone(burn_too_high(p, e))

    def test_not_with_a_stop_still_to_come(self):
        # There, burning more costs fuel at the stop, not the race.
        from usd.render import burn_too_high
        p = plan(96.0, 7100.0)
        self.assertGreater(p.strategy.stops_left, 0)
        self.assertIsNone(burn_too_high(p, self.est((99.0, 3))))

    def test_a_followed_save_is_judged_against_the_saving_burn(self):
        # No stop ONLY if you save: burning what you burnt before is too much.
        from usd.render import burn_too_high
        p = fastest(60.0, 2080.0)
        g = p.strategy
        self.assertTrue(g.only_if_saving)
        self.assertIsNotNone(burn_too_high(p, self.est((3.1, 3))))
        self.assertIsNone(burn_too_high(p, self.est((g.limit_per_lap * 0.99, 3))))

    def test_the_three_lap_average_is_this_stints_clean_laps(self):
        from usd.estimator import ConsumptionTracker
        from usd.model import CarSnapshot

        def car(laps, pits=False):
            return CarSnapshot(slot_id=1, is_player=True, laps_completed=laps,
                               in_pits=pits)

        t = ConsumptionTracker()
        self.assertIsNone(t.recent_burn)
        level = 90.0
        t.update(car(0), level)
        for lap, burn in enumerate((3.0, 3.2, 3.4, 3.6), start=1):
            level -= burn
            t.update(car(lap), level)
        average, laps = t.recent_burn
        self.assertEqual(laps, 3)
        self.assertAlmostEqual(average, (3.2 + 3.4 + 3.6) / 3)
        # A pit visit starts the stint, and the average, again.
        t.update(car(4, pits=True), level - 1.0)
        self.assertIsNone(t.recent_burn)


class TestASaveIsNeverStatedAsFact(unittest.TestCase):
    """Second logic sweep (14 Dec 2026): what a followed save promises."""

    # 60% aboard, ~35 minutes: one stop flat out, none if 8% is saved.
    def test_no_stop_is_said_as_a_condition(self):
        from usd.render import advice
        flat, p = plan(60.0, 2080.0), fastest(60.0, 2080.0)
        g = p.strategy
        self.assertEqual(flat.strategy.stops_left, 1)
        self.assertTrue(g.only_if_saving)
        self.assertEqual(advice(p, 0.99, 0.10, "%").headline, "NO STOP IF YOU SAVE")
        # Without a save in it, it is still said plainly.
        self.assertFalse(plan(96.0, 1500.0).strategy.only_if_saving)
        self.assertEqual(advice(plan(96.0, 1500.0), 0.99, 0.10, "%").headline,
                         "NO STOP NEEDED")

    def test_laps_of_fuel_stay_at_the_burn_you_are_on(self):
        for fuel, rem in ((60.0, 2080.0), (96.0, 7100.0)):
            flat, p = plan(fuel, rem), fastest(fuel, rem)
            self.assertTrue(p.strategy.following_save)
            self.assertEqual(p.laps_can_stay_out, flat.laps_can_stay_out)

    def test_the_save_respects_the_limit(self):
        # 32 laps a tank normally; 2.96 a lap is 34: too much at +1.
        g = fastest(96.0, 7100.0, max_save_laps=1.0).strategy
        self.assertEqual(len(g.options), 1)
        self.assertFalse(g.following_save)
        g = fastest(96.0, 7500.0, max_save_laps=4.0).strategy
        self.assertEqual(len(g.options), 2)
        self.assertLess(g.options[1].stops, g.options[0].stops)
        # No saving allowed at all: driving as now is the only option.
        g = fastest(96.0, 7100.0, max_save_laps=0.0).strategy
        self.assertEqual([o.save_laps for o in g.options], [0])

    def test_the_console_says_what_the_screen_says(self):
        from usd.render import strategy_view
        v = strategy_view(fastest(96.0, 7100.0), estimate(laps_done=4))
        self.assertEqual(v.save_state, "save")
        self.assertTrue(v.save_title.startswith("FASTEST: SAVING"))
        v = strategy_view(fastest(60.0, 2080.0), estimate(laps_done=4))
        self.assertIn("ONLY IF YOU SAVE", v.save_note)


class TestHowToDriveTheStint(unittest.TestCase):
    def strategy(self, limit, hard=3.2, stops=1, save=False, **kw):
        return SimpleNamespace(limit_per_lap=limit, hard_per_lap=hard,
                               stops_left=stops, following_save=save,
                               now_per_lap=3.0,
                               **{"next_short": False, "next_limit": None,
                                  "target_per_lap": (limit, "save"), **kw})

    def test_push_only_when_the_plan_holds_driven_hard(self):
        from usd.strategy import stint_calls
        self.assertEqual(stint_calls(self.strategy(3.21)), ("push", "push"))
        self.assertEqual(stint_calls(self.strategy(3.19)), ("hold", "hold"))
        self.assertEqual(stint_calls(self.strategy(3.3, stops=0)), ("push", None))
        self.assertEqual(stint_calls(self.strategy(3.3, stops=2, save=True)),
                         ("save", "save"))

    def test_a_stint_too_long_for_a_full_tank_says_save(self):
        # Flat out, one stop, but what is aboard at the stop is lost to a fill
        # that only goes to full: HOLD stood there for a stint that needs less.
        from usd.strategy import stint_calls
        self.assertEqual(stint_calls(self.strategy(3.3, next_short=True)),
                         ("push", "save"))
        # Saving, but this stint makes its stop lap as you drive now.
        self.assertEqual(stint_calls(self.strategy(
            3.3, save=True, target_per_lap=(3.0, "hold"), next_limit=2.9)),
            ("hold", "save"))

    def test_a_stricter_word_at_once_an_easier_one_after_a_minute(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        push, hold = self.strategy(3.4), self.strategy(3.0)
        self.assertEqual(eng._steady_calls(0.0, push)[0], "push")
        self.assertEqual(eng._steady_calls(1.0, hold)[0], "hold")
        self.assertEqual(eng._steady_calls(2.0, push)[0], "hold")
        self.assertEqual(eng._steady_calls(30.0, hold)[0], "hold")
        self.assertEqual(eng._steady_calls(40.0, push)[0], "hold")
        self.assertEqual(eng._steady_calls(80.0, push)[0], "hold")
        self.assertEqual(eng._steady_calls(101.0, push)[0], "push")


    def test_another_session_starts_the_words_afresh(self):
        """SAVE from the garage, on an empty tank after practice, stood on the
        race's grid: its minute never passed there (30 Dec 2026)."""
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        kw = dict(leader=CarTiming(0.3, 97.55, 1, 30.0), time_remaining=5400.0,
                  fuel_now=100.0, settings=SETTINGS, max_save_laps=3.0)
        me = CarTiming(0.0, 107.5)
        eng._plan_at, eng._calls = 5406.8, ("push", "save")
        p = eng._steady_plan(now=0.2, keep_room=0.0, me=me, **kw)
        self.assertNotIn("save", p.strategy.calls)

    def test_the_laps_beside_the_words(self):
        """This stint to a tenth, as the goal; the next one whole."""
        from usd.render import goal_view, stint_laps
        p = plan(36.7, 6400.0, frac=0.5)
        e = estimate(laps_done=19)
        e = replace(e, my_fraction=0.5)
        g = p.strategy
        self.assertEqual(stint_laps(p, e), (
            goal_view(p, e).number, str(g.stop_laps[1] - g.stop_laps[0])))
        self.assertEqual(stint_laps(p, replace(e, in_pits=True))[0], "")
        # The last stint: to the flag, and nothing after it.
        p = plan(62.5, 900.0)
        self.assertEqual(stint_laps(p, e), (goal_view(p, e).number, ""))

    def test_the_last_stops_fill_has_its_unit(self):
        from usd.render import fill_view
        p = plan(36.7, 6400.0, frac=0.5)
        tip = SimpleNamespace(to_finish=False, take=None, level="ok", split=False)
        for unit, said in (("L", " L on lap"), ("%VE", "% on lap")):
            e = replace(estimate(laps_done=19), limit_unit=unit)
            self.assertIn(said, fill_view(p, e, tip).note)


class TestUsingUpWhatIsLeft(unittest.TestCase):
    """Last stint, lap count certain: aim to cross the line with 1% left."""

    def plan(self, certain=True, **kw):
        from usd.strategy import aim_burn
        p = replace(fastest(35.0, 900.0), lap_certain=certain, **kw)
        self.assertEqual(p.strategy.stops_left, 0)
        p.strategy.aim_per_lap = aim_burn(p, SETTINGS)
        return p

    def test_the_aim_leaves_one_percent(self):
        p = self.plan()
        aim, mode = p.strategy.target_per_lap
        self.assertEqual(mode, "aim")
        self.assertAlmostEqual(35.0 - aim * p.laps_of_driving_left, 1.0, 3)
        self.assertLess(aim, p.strategy.limit_per_lap)

    def test_the_lap_that_could_still_come_stays_covered(self):
        from usd.strategy import aim_burn
        p = self.plan(certain=False)
        p.strategy.now_per_lap = 1.0
        most = max(p.laps_to_flag + 1, p.recommended_laps, *p.lap_probabilities)
        aim = aim_burn(p, SETTINGS)
        self.assertAlmostEqual(35.0 - aim * (
            p.laps_of_driving_left + most - p.laps_to_flag), 1.0, 3)

    def test_nobody_saves_for_a_lap_that_is_not_expected(self):
        p = self.plan(certain=False)
        p.strategy.now_per_lap = p.strategy.limit_per_lap
        from usd.strategy import aim_burn
        self.assertIsNone(aim_burn(p, SETTINGS))

    def test_the_goal_says_what_to_aim_for(self):
        from usd.render import goal_view
        p = self.plan()
        p.strategy.now_per_lap = p.strategy.aim_per_lap * 0.95
        e = estimate(laps_done=40)
        self.assertEqual(goal_view(p, e).note,
                         f"aim for {p.strategy.aim_per_lap:.2f} a lap")
        p.strategy.now_per_lap = p.strategy.aim_per_lap * 0.5
        self.assertEqual(goal_view(p, e).note, "fuel to spare")

    def test_certain_is_more_than_sure(self):
        # The flag a few seconds before your crossing: no extra lap in the
        # odds, but one comes when you quicken.
        from usd import strategy as S
        p = fastest(35.0, 900.0)
        with unittest.mock.patch.object(S, "SURE_PACE", 1.0):
            self.assertFalse(fastest(35.0, 900.0).lap_certain)
        with unittest.mock.patch.object(S, "SURE_PACE", -1.0):
            self.assertEqual(fastest(35.0, 900.0).lap_certain,
                             p.distribution_available
                             and p.extra_lap_probability <= 0.0)

    def test_a_pace_that_is_off_does_not_average_out(self):
        """Lap-by-lap scatter all but vanishes over thirty laps; the pace of a
        stint does not (223 dry races, 25 Dec 2026)."""
        from usd.strategy import Drift, lap_count_distribution, pace_drift
        self.assertLess(pace_drift(-1.0), 1.0)
        self.assertGreater(pace_drift(1.0) - 1.0, 1.0 - pace_drift(-1.0))
        self.assertEqual(pace_drift(9.0), pace_drift(1.64))      # bounded
        # You cross 8 s after the flag, thirty laps on.
        args = dict(now=0.0, time_remaining=2990.0, sigma_leader=0.3,
                    sigma_me=0.3, runs=1500, seed=1,
                    leader=CarTiming(0.0, 100.0), me=CarTiming(0.92, 100.0))
        likely = max(lap_count_distribution(**args).items(), key=lambda x: x[1])
        self.assertGreater(likely[1], 0.98)
        drifting = lap_count_distribution(drift=Drift(), **args)
        self.assertLess(drifting[likely[0]], 0.95)

    def test_a_wet_track_may_still_get_quicker(self):
        """In the rain the pace grows, for you and the leader alike, and the
        more so the longer there is to go (20 races, 25 Dec 2026)."""
        from usd.strategy import (Drift, drift_for, lap_count_distribution,
                                  pace_drift)
        self.assertEqual(drift_for(3000.0, False), Drift())
        soon, late = drift_for(3000.0, True), drift_for(600.0, True)
        for z in (-2.0, -1.0, 0.0):
            self.assertLess(pace_drift(z, soon.table), pace_drift(z, late.table))
            self.assertLess(pace_drift(z, late.table), pace_drift(z))
        self.assertGreater(late.shared, Drift().shared)
        # You cross 60 s after the flag, thirty laps on: certain in the dry.
        args = dict(now=0.0, time_remaining=2990.0, sigma_leader=0.3,
                    sigma_me=0.3, runs=1500, seed=1,
                    leader=CarTiming(0.0, 100.0), me=CarTiming(0.4, 100.0))
        dry = lap_count_distribution(drift=Drift(), **args)
        wet = lap_count_distribution(drift=soon, **args)
        likely = max(dry, key=dry.get)
        more = lambda d: sum(p for n, p in d.items() if n > likely)
        self.assertGreater(more(wet), more(dry) + 0.05)

    def test_odds_asked_for_again_are_the_same_odds(self):
        from usd import strategy as S
        def ask(remaining=900.0):
            slack = {}
            return S.lap_count_distribution(
                0.0, remaining, CarTiming(0.4, 94.5, 1, 34.0),
                CarTiming(0.3, 109.5), 0.7, 0.6, runs=200, seed=3,
                slack=slack), slack
        S._ODDS_KNOWN.clear()
        first = ask()
        ask()[0].clear()                # yours to change, not the kept one
        self.assertEqual(ask(), first)
        self.assertEqual(len(S._ODDS_KNOWN), 1)
        for n in range(20):
            ask(1000.0 + 50 * n)
        self.assertLessEqual(len(S._ODDS_KNOWN), S.ODDS_KEPT)
        self.assertEqual(ask(), first)

    def test_a_stop_the_leader_still_owes_is_never_certain(self):
        """Made at the next crossing it brings the flag down there; made a
        lap later there is a lap more, with the spare fuel used up."""
        def certain(stops):
            return plan_stop(
                now=0.0, time_remaining=20.0,
                leader=CarTiming(0.9 if stops else 0.6, 100.0, stops, 34.0),
                me=CarTiming(0.4, 100.0), fuel_now=20.0, settings=SETTINGS,
                sigma_leader=0.5, sigma_me=0.5, mc_runs=300, seed=3)
        owing, not_owing = certain(1), certain(0)
        for p in (owing, not_owing):
            self.assertEqual(p.laps_to_flag, 1)
            self.assertEqual(p.extra_lap_probability, 0.0)
        self.assertFalse(owing.lap_certain)
        self.assertTrue(not_owing.lap_certain)


if __name__ == "__main__":
    unittest.main()
