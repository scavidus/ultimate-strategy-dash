"""Tests for showing SAFE and RISKY loads side by side at low odds."""
import unittest

from lmufuel.render import advice, fill_percent
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop

S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                 refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                 pit_exit_fraction=0.05, pit_lane_fuel=0.3)


def plan(my_fraction):
    return plan_stop(now=0.0, time_remaining=2100.0,
                     leader=CarTiming(0.5, 210.0), me=CarTiming(my_fraction, 210.0),
                     fuel_now=25.0, settings=S, sigma_leader=2.5, sigma_me=2.5,
                     mc_runs=1500, seed=7)


class TestSplitAdvice(unittest.TestCase):
    def test_a_one_percent_chance_offers_both_loads(self):
        p = plan(0.70)                       # ~1% chance
        tip = advice(p, ratio=0.84)
        self.assertTrue(tip.split)
        self.assertAlmostEqual(tip.safe, p.fill_to)
        self.assertAlmostEqual(tip.risky, p.fill_to_exact)
        self.assertGreater(tip.safe, tip.risky)
        self.assertIn("CHANCE OF ONE MORE LAP", tip.headline)
        self.assertIn("SAFE covers it", tip.detail)
        self.assertIn("RISKY runs dry", tip.detail)
        # Each load's meaning on its own line.
        self.assertTrue(tip.detail.split("\n")[1].startswith("RISKY"))
        # Both loads are on screen already: the band must not repeat them.
        for value in (tip.safe, tip.risky):
            self.assertNotIn(f"{fill_percent(value)}%", tip.headline + tip.detail)

    def test_the_safe_load_remains_the_one_recommended(self):
        tip = advice(plan(0.70))
        self.assertAlmostEqual(tip.take, tip.safe)

    def test_above_the_threshold_only_the_safe_load_is_offered(self):
        p = plan(0.84)                       # a coin flip
        self.assertGreater(p.extra_lap_probability, 0.10)
        tip = advice(p)
        self.assertFalse(tip.split)
        self.assertIn("CHANCE OF ONE MORE LAP", tip.headline)
        self.assertIn("gamble", tip.detail)

    def test_the_threshold_is_inclusive_and_configurable(self):
        p = plan(0.70)
        p.extra_lap_probability = 0.10
        self.assertTrue(advice(p, split_threshold=0.10).split)
        p.extra_lap_probability = 0.101
        self.assertFalse(advice(p, split_threshold=0.10).split)
        self.assertTrue(advice(p, split_threshold=0.25).split)

    def test_no_chance_means_no_split(self):
        p = plan(0.20)
        self.assertEqual(p.extra_lap_probability, 0.0)
        self.assertFalse(advice(p).split)

    def test_a_tank_that_cannot_hold_the_safe_load_does_not_split(self):
        p = plan(0.70)
        p.recommended_limited = True
        self.assertFalse(advice(p).split)


class TestSplitConsole(unittest.TestCase):
    def test_both_loads_appear_in_the_headline(self):
        from lmufuel.app import Readout
        from lmufuel.estimator import Estimate
        from lmufuel.render import format_readout
        p = plan(0.70)
        est = Estimate(ok=True, energy=25.0, energy_per_lap=7.4, fuel_ratio=0.84,
                       my_pace=210.0, leader_pace=210.0, time_remaining=2100.0)
        text = format_readout(Readout(ok=True, plan=p, estimate=est))
        self.assertIn("SAFE", text)
        self.assertIn("RISKY", text)
        # As the pit menu takes them: whole numbers, rounded up.
        self.assertIn(f"{fill_percent(p.fill_to_exact)} % VE", text)
        self.assertIn(f"{fill_percent(p.fill_to)} % VE", text)
        self.assertNotIn(f"{p.fill_to:.1f} % VE", text)
        self.assertIn("FILL TO", text)


if __name__ == "__main__":
    unittest.main()
