"""The Save Target on LMU's fuel page, and the reserve the burns shown keep."""

import unittest
from dataclasses import replace

from tests.test_strategy_panel import SETTINGS, estimate, plan
from usd.app import Engine
from usd.config import Config
from usd.estimator import ConsumptionTracker
from usd.model import CarSnapshot
from usd.render import goal_view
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
                       if save_step(base, base + k, base * 2.6, 0.0, 9.0) == k)
        self.assertEqual(highest(28), 4)
        self.assertEqual(highest(12), 1)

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
        note = goal_view(p, e).note
        self.assertTrue(note.startswith(f"set +1  -  stay under {target:.2f} %"), note)
        p.strategy.save_step = 0
        self.assertNotIn("set +", goal_view(p, e).note)

    def test_the_engine_finds_it_and_only_where_the_game_has_it(self):
        p, fuel = self.saving()
        eng, e = self.engine(), estimate()
        step = eng._save_step(p, e, fuel, SETTINGS, True)
        self.assertGreaterEqual(step, 1)
        base = int(fuel / 3.1 + 0.3)
        self.assertGreaterEqual(base + step, p.laps_to_reach)
        self.assertEqual(eng._save_step(p, e, fuel, SETTINGS, False), 0)
        self.assertEqual(eng._save_step(p, replace(e, in_pits=True), fuel, SETTINGS, True), 0)

    def test_it_shows_while_you_are_saving_already(self):
        """Nothing asks for a save then, and a whole race went by without a
        step on the screen (the owner, 26 Dec 2026)."""
        p, fuel = self.saving()
        p.strategy = replace(p.strategy, following_save=False, calls=None,
                             now_per_lap=p.strategy.finish_per_lap * 0.99)
        eng, e = self.engine(), replace(estimate(), energy_recent=None)
        self.assertGreaterEqual(eng._save_step(p, e, fuel, SETTINGS, True), 1)
        self.assertEqual(self.engine()._save_step(
            p, e, fuel, replace(SETTINGS, normal_per_lap=0.0), False), 0)

    def test_what_is_saved_already_takes_no_step_off(self):
        p, fuel = self.saving()
        eng, e = self.engine(), estimate()
        step = eng._save_step(p, e, fuel, SETTINGS, True)
        # A lap on, with a whole lap more aboard than it was counted with.
        p.laps_to_reach -= 1
        later = replace(e, my_laps_completed=e.my_laps_completed + 1)
        self.assertEqual(eng._save_step(p, later, fuel - 1.6, SETTINGS, True), step)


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


if __name__ == "__main__":
    unittest.main()
