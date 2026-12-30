"""The Save Target on LMU's fuel page, and the reserve the burns shown keep."""

import os
import tempfile
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

from tests.test_strategy_panel import SETTINGS, estimate, plan
from usd.app import Engine
from usd.config import Config
from usd.estimator import ConsumptionTracker
from usd.model import CarSnapshot
from usd.render import Goal, goal_view
from usd.strategy import plan_fastest, save_base, save_step
from usd.strategy import CarTiming


class TestTheGamesRule(unittest.TestCase):
    """Read off the fuel page of an LMP2 at Watkins Glen, 26 Dec 2026."""

    SEEN = (  # litres, laps round from the line, step, the page's usage
        (31.88, -0.1, 0, 2.64), (31.88, -0.1, 1, 2.44),
        (26.35, 0.02, 0, 2.64), (26.35, 0.02, 1, 2.40),
        (74.91, -0.1, 0, 2.67), (74.57, 0.05, 1, 2.58), (74.23, 0.15, 2, 2.49),
        (74.10, 0.2, 3, 2.41), (73.98, 0.25, 4, 2.34))

    def test_the_usage_on_the_page(self):
        for fuel, at, step, usage in self.SEEN:
            base = save_base(fuel, max(at, 0.0), 2.62)
            self.assertAlmostEqual(fuel / (base + step - at), usage, delta=0.015)

    def test_only_steps_the_game_has(self):
        def highest(base):
            return max(k for k in range(9)
                       if save_step(base, base + k, base * 2.6, 0.0, 9.0, was) == k)
        def highest_on(fuel):
            nonlocal was
            was = fuel / 2.58
            return highest(int(was))
        was = 0.0
        self.assertEqual(highest_on(75.0), 3)       # 29 laps, 32 the most
        self.assertEqual(highest_on(74.71), 4)      # 28 laps, and 32 as well
        self.assertEqual(highest_on(31.9), 1)
        self.assertEqual(highest_on(26.4), 1)

    def test_the_lowest_that_gets_there(self):
        # That race: 32 L, 13 laps to go, and the dash asked for 2.39.
        base = save_base(32.06, 0.04, 2.62)
        self.assertEqual(save_step(base, 13, 32.06, 0.04, 2.397), 1)

    def test_none_when_the_tank_does_it_or_no_step_can(self):
        self.assertEqual(save_step(12, 12, 32.0, 0.0, 2.58), 0)
        self.assertEqual(save_step(12, 11, 32.0, 0.0, 2.8), 0)
        self.assertEqual(save_step(12, 14, 32.0, 0.0, 2.2), 0)

    def test_a_step_set_earlier_stays_near_the_end(self):
        self.assertEqual(save_step(6, 7, 26.0, 0.0, 3.6), 0)
        self.assertEqual(save_step(6, 7, 26.0, 0.0, 3.6, was=23), 1)

    def test_a_step_more_when_that_hardly_asks_more(self):
        self.assertEqual(save_step(28, 29, 75.0, 0.0, 74.0 / 29), 1)
        self.assertEqual(save_step(28, 29, 75.0, 0.0, 75.0 / 30.2), 2)


class TestTheHardLap(unittest.TestCase):
    def tracker(self, burns):
        t, level = ConsumptionTracker(), 100.0
        for lap, burn in enumerate([0.0] + burns):
            level -= burn
            t.update(CarSnapshot(slot_id=0, laps_completed=lap), level, 100.0)
        return t

    def test_the_hardest_lap_but_no_odd_one(self):
        self.assertAlmostEqual(self.tracker([3.0, 3.1, 3.0]).hard_lap, 3.1)
        self.assertAlmostEqual(self.tracker([3.0, 3.0, 6.0, 3.0]).hard_lap, 3.24)
        self.assertIsNone(self.tracker([]).hard_lap)


class TestOnTheDash(unittest.TestCase):
    def saving(self, fuel=62.5):
        """Twenty-one laps to go and a tank that lasts them only when saving."""
        for tenth in range(500, 700, 5):
            p = plan_fastest(
                now=0.0, time_remaining=2100.0,
                leader=CarTiming(0.4, 94.5, 1, 34.0),
                me=CarTiming(0.3, 109.5), fuel_now=tenth / 10,
                settings=SETTINGS, sigma_leader=0.7, sigma_me=0.6,
                mc_runs=300, seed=3)
            if p.strategy.only_if_saving:
                return p, tenth / 10
        self.fail("no save found")

    def engine(self, burn=3.1):
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        eng.estimator.energy.burns.extend([burn] * 4)
        return eng

    def test_the_step_and_the_dashs_own_burn(self):
        p, _ = self.saving()
        e = estimate()
        p.strategy.save_step = 1
        target = p.strategy.target_per_lap[0]
        goal = goal_view(p, e)
        self.assertEqual(goal.step, "+1")
        self.assertTrue(goal.note.startswith(f"stay under {target:.2f} %"), goal.note)
        p.strategy.save_step = 0        # always there where the game has it
        self.assertEqual(goal_view(p, e).step, "NONE")
        p.strategy.save_step = None
        self.assertEqual(goal_view(p, e).step, "")
        # Too long for the line: anything goes before our own burn.
        p.strategy.save_step = 1
        with mock.patch("usd.render._goal", return_value=Goal(
                "pit in", "8.0", "laps", "lap 9",
                note="window opens lap 28  -  stay under 2.39 L")):
            self.assertEqual(goal_view(p, e).note, "stay under 2.39 L")
        # In the pits the panel is about the stop.
        p.strategy.save_step = 1
        self.assertEqual(goal_view(p, e, "left", 5.0).step, "")

    def test_it_stays_on_the_screen(self):
        """It came and went with the call to save (the owner, 26 Dec 2026): the
        opening lap's count took it away, and lap one's burn made it +1."""
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        p, _ = self.saving()
        p.laps_to_reach = 32
        s = replace(SETTINGS, normal_per_lap=2.535)
        e = replace(estimate(), limit_unit="L", my_laps_completed=0,
                    my_fraction=0.0, session_elapsed=100.0)
        eng._last_snapshot = SimpleNamespace(expected_fuel=2.51)
        self.assertEqual(eng._save_step(p, e, 74.41, s, True), 3)
        eng._last_snapshot = SimpleNamespace(expected_fuel=2.386)
        one = replace(e, my_laps_completed=1, session_elapsed=230.0,
                      opening_lap_only=True)
        flat = replace(p, strategy=replace(
            p.strategy, stops_left=1, following_save=False, calls=("push", None)))
        self.assertEqual(eng._save_step(flat, one, 71.76, s, True), 3)
        two = replace(e, my_laps_completed=2, session_elapsed=335.0)
        q = replace(p, laps_to_reach=29)
        self.assertEqual(eng._save_step(q, two, 69.41, s, True), 2)
        # Nothing to save for: +0, and a moment of that restarts no count.
        easy = replace(two, session_elapsed=350.0)
        self.assertEqual(eng._save_step(flat, easy, 69.3, s, True), 0)
        back = replace(two, session_elapsed=360.0)
        self.assertEqual(eng._save_step(q, back, 69.2, s, True), 2)
        # A race started again counts from its own grid.
        # The game keeps your average then, and counts with 2.58: 29 laps on
        # 75.0 L and 28 on 74.7, so +3 or +4 for the same 32.
        eng._last_snapshot = SimpleNamespace(expected_fuel=2.328)
        for fuel, step in ((75.0, 3), (74.71, 4)):
            eng._step_from = None
            self.assertEqual(eng._save_step(p, e, fuel, s, True), step)
            self.assertEqual(p.strategy.save_step_laps, 32)
            p.strategy.save_step = step
            goal = goal_view(p, e)
            self.assertEqual((goal.step, goal.step_laps), (f"+{step}", "32.0 laps"))
            # Beside 31.1 on the page, most of a lap round.
            self.assertEqual(
                goal_view(p, replace(e, my_fraction=0.9)).step_laps, "31.1 laps")

    def test_the_engine_finds_it_and_only_where_the_game_has_it(self):
        p, fuel = self.saving()
        eng, e = self.engine(), estimate()
        step = eng._save_step(p, e, fuel, SETTINGS, True)
        self.assertGreaterEqual(step, 1)
        base = int(fuel / 3.1 + 0.3)
        self.assertGreaterEqual(base + step, p.laps_to_reach)
        self.assertEqual(eng._save_step(p, e, fuel, SETTINGS, False), None)
        self.assertEqual(eng._save_step(p, replace(e, in_pits=True), fuel, SETTINGS, True), None)

    def test_it_shows_while_you_are_saving_already(self):
        """Nothing asks for a save then, and a whole race went by without a
        step on the screen (the owner, 26 Dec 2026)."""
        p, fuel = self.saving()
        p.strategy = replace(p.strategy, following_save=False, calls=None,
                             now_per_lap=p.strategy.finish_per_lap * 0.99)
        eng, e = self.engine(), replace(estimate(), energy_recent=None)
        self.assertGreaterEqual(eng._save_step(p, e, fuel, SETTINGS, True), 1)
        self.assertEqual(self.engine()._save_step(
            p, e, fuel, replace(SETTINGS, normal_per_lap=0.0), False), None)

    def test_before_the_first_lap_it_counts_with_the_games_own_burn(self):
        """75 L at 2.51 expected: 29 laps on the fuel page, 28 by a hard lap.
        +4 there was a lap too many (the owner, 26 Dec 2026)."""
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        eng._grid_burn = 2.51
        p, _ = self.saving()
        p.laps_to_reach = 32
        s = replace(SETTINGS, normal_per_lap=2.535)
        e = replace(estimate(), limit_unit="L", my_laps_completed=0,
                    my_fraction=0.0)
        p.strategy.aim_per_lap = None
        self.assertEqual(eng._save_step(p, e, 74.41, s, True), 3)

    def test_what_is_saved_already_takes_no_step_off(self):
        p, fuel = self.saving()
        eng, e = self.engine(), estimate()
        step = eng._save_step(p, e, fuel, SETTINGS, True)
        # A lap on, with a whole lap more aboard than it was counted with.
        p.laps_to_reach -= 1
        later = replace(e, my_laps_completed=e.my_laps_completed + 1)
        self.assertEqual(eng._save_step(p, later, fuel - 1.6, SETTINGS, True), step)


class TestTheTankDoesItNow(unittest.TestCase):
    def test_no_zero_where_the_page_ends_short(self):
        """26.2 L did the 11 laps left, so no save was called and it said +0:
        on the page that still ended on lap 29 of 31 (the owner, 26 Dec 2026)."""
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        p = plan(62.5, 900.0)
        self.assertEqual(p.strategy.stops_left, 0)
        p.strategy = replace(p.strategy, following_save=False, calls=("push", None))
        s = replace(SETTINGS, normal_per_lap=2.535)
        e = replace(estimate(), limit_unit="L", my_laps_completed=20,
                    my_fraction=0.9076, session_elapsed=2248.6, energy_recent=None)
        eng._step_from, eng._step_lap = (26.18, 29, 29.07), 20
        p.laps_to_reach = p.laps_to_flag = 11
        self.assertEqual(eng._save_step(p, e, 26.18, s, True), 2)
        self.assertEqual(p.strategy.save_step_laps, 11)
        p.laps_to_reach = p.laps_to_flag = 9       # there +0 gets there
        self.assertEqual(eng._save_step(p, e, 26.18, s, True), 0)


class TestStartedAgainInMidRace(unittest.TestCase):
    """The dash alone, with the race going on (26 Dec 2026)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.snap = SimpleNamespace(track_name="Watkins Glen", session_type="RACE1")
        self.est = replace(estimate(), my_laps_completed=5, session_elapsed=700.0)

    def engine(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        eng._race_path = os.path.join(self.dir.name, "race.json")
        return eng

    def again(self, wall, est=None, snap=None):
        first = self.engine()
        first._step_from, first._save_called = (62.0, 29, 29.07), True
        first._burns_known = {"a": [2.5]}
        with mock.patch("usd.app.time.time", return_value=1000.0):
            first._remember_race(self.est, self.snap)
        eng = self.engine()
        with mock.patch("usd.app.time.time", return_value=wall):
            eng._recall_race(est or replace(self.est, session_elapsed=730.0),
                             snap or self.snap)
        return eng

    def test_it_goes_on_where_it_was(self):
        eng = self.again(1030.0)
        self.assertEqual(eng._step_from, (62.0, 29, 29.07))
        self.assertTrue(eng._save_called)
        self.assertEqual(eng._burns_known, {"a": [2.5]})
        # A pause in between is still that race.
        self.assertIsNotNone(self.again(1400.0)._step_from)

    def test_another_race_starts_afresh(self):
        # Begun just after the last write, and as far in as that one was.
        self.assertIsNone(self.again(1000.0 + 731.0)._step_from)
        self.assertIsNone(self.again(1030.0, replace(
            self.est, session_elapsed=600.0))._step_from)
        self.assertIsNone(self.again(1030.0, replace(
            self.est, session_elapsed=730.0, my_laps_completed=4))._step_from)
        self.assertIsNone(self.again(1030.0, snap=SimpleNamespace(
            track_name="Spa", session_type="RACE1"))._step_from)

    def test_a_broken_file_or_none_is_a_fresh_start(self):
        eng = self.engine()
        eng._recall_race(self.est, self.snap)
        with open(eng._race_path, "w", encoding="utf-8") as fh:
            fh.write('{"race": 3')
        eng._recall_race(self.est, self.snap)
        self.assertIsNone(eng._step_from)

    def test_a_test_or_a_simulation_writes_nothing(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        self.assertIsNone(eng._race_path)


class TestTheReserve(unittest.TestCase):
    """1 L or 1 %VE left at the flag (the owner, 26 Dec 2026)."""

    def left(self, fuel, remaining):
        p = plan(fuel, remaining)
        g = p.strategy
        self.assertEqual(g.stops_left, 0)
        laps = p.laps_to_reach - 0.3
        return fuel - g.target_per_lap[0] * laps, g

    def test_the_burn_shown_on_the_last_stint_keeps_it(self):
        for fuel in (30.0, 35.0, 45.0):
            self.assertAlmostEqual(
                self.left(fuel, 700.0)[0], SETTINGS.reserve, 6)

    def test_it_calls_no_stop_and_no_alarm(self):
        _, g = self.left(35.0, 700.0)
        self.assertGreater(g.limit_per_lap, g.target_per_lap[0])

    def test_a_litre_or_a_percent(self):
        cfg = Config()
        self.assertEqual((cfg.reserve_litres, cfg.reserve_energy), (1.0, 1.0))


class TestTheExtraLapIsLetGoLate(unittest.TestCase):
    def test_a_few_per_cent_do_not_take_a_step_off(self):
        """From 44 to 34% on the way to the green flag SET +3 became +2 (the
        owner, 26 Dec 2026). Your pace slips here, and the odds with it."""
        from usd.strategy import FuelSettings, drift_for
        eng = Engine(Config(source="sim", log_races=False))
        self.addCleanup(eng.close)
        s = FuelSettings(fuel_per_lap=2.535, normal_per_lap=2.535,
                         tank_capacity=75.0, reserve=1.0, pit_lane_loss=30.0,
                         safe_per_lap=2.65, pace_drift=drift_for(3060.0, False))
        seen = []
        for i in range(24):
            p = eng._steady_plan(
                now=93.0 + 4 * i, time_remaining=3060.0,
                leader=CarTiming(0.0, 96.19), me=CarTiming(0.0, 99.7 + i * 0.04),
                fuel_now=74.41, settings=s, sigma_leader=1.7, sigma_me=1.6,
                mc_runs=600, seed=1, stay_out_chance=0.05, max_save_laps=3,
                save_cost=0.1)
            self.assertEqual(p.strategy.stops_left, 0)
            if p.laps_to_flag == 31:
                seen.append((p.extra_lap_probability, p.laps_to_reach))
        odds = [o for o, _ in seen]
        self.assertGreater(max(odds), 0.35)
        self.assertLess(min(odds), 0.25)
        self.assertTrue(any(0.25 <= o < 0.33 for o in odds))
        for o, reach in seen:
            self.assertEqual(reach, 32 if o >= 0.25 else 31, o)


class TestInWithNoStopPlanned(unittest.TestCase):
    def test_the_fill_is_safe_when_driven_hard(self):
        """Two laps from the end with just enough: shown as it was, 0.14 L
        short of what they took (a stored LMP3 race, 26 Dec 2026)."""
        from usd.render import advice, fill_view
        s = replace(SETTINGS, safe_per_lap=3.1 * 1.15)
        kw = dict(now=0.0, time_remaining=170.0, leader=CarTiming(0.4, 94.5),
                  me=CarTiming(0.3, 109.5), settings=s, sigma_leader=0.7,
                  sigma_me=0.6, mc_runs=200, seed=1)
        p = plan_fastest(fuel_now=9.0, **kw)
        self.assertEqual(p.strategy.stops_left, 0)
        q = p.made_now()
        need = 3.1 * 1.15 * (p.laps_to_flag - 1)
        self.assertGreater(q.fill_to, need)
        self.assertGreater(q.fill_to, p.fuel_at_stop)
        shown = fill_view(q, estimate(), advice(q), in_pits=True)
        self.assertAlmostEqual(shown.value, q.fill_to, places=6)
        # Plenty aboard: nothing changes.
        p = plan_fastest(fuel_now=60.0, **kw)
        self.assertIsNone(p.if_in_anyway)


class TestTheLapsOfNeedToFinish(unittest.TestCase):
    def test_it_says_for_how_many_laps(self):
        from usd.render import advice, fill_view
        p = plan(45.0, 700.0)
        e = estimate()
        fill = fill_view(p, e, advice(p))
        self.assertEqual(fill.title, "need to finish")
        self.assertIn("lap", fill.laps.lower())

    def test_an_extra_lap_shows_from_one_percent(self):
        """It had a big number of its own at 0.07% (26 Dec 2026)."""
        from usd.render import advice, fill_view
        p, e = plan(45.0, 700.0), estimate()
        n = p.laps_to_flag
        for chance, shown in ((0.0007, False), (0.009, False), (0.02, True)):
            p.recommended_laps, p.extra_lap_probability = n + 1, chance
            p.energy_to_finish = p.energy_to_finish_likely + 3.0
            fill = fill_view(p, e, advice(p))
            self.assertEqual(fill.risky is not None, shown, chance)
            # The big one is for the likely lap, and says so, either way.
            self.assertEqual(fill.value, p.energy_to_finish_likely)
            self.assertTrue(fill.laps.startswith(
                f"{n - e.my_fraction:.1f}"), fill.laps)


if __name__ == "__main__":
    unittest.main()
