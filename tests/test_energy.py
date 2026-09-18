"""Tests for virtual energy, the fuel ratio, and the measured refuel rate."""
import unittest

from lmufuel.energy import (DEFAULT_REFUEL_RATE, DEFAULT_SECONDS_PER_PERCENT,
                            VE_FULL, EnergyModel, RefuelRateLearner)


class TestConversion(unittest.TestCase):
    def test_a_full_tank_is_the_ratio_times_a_hundred(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.assertAlmostEqual(m.litres(VE_FULL), 84.0)
        self.assertAlmostEqual(m.litres(62.4), 52.416)

    def test_round_trips(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.assertAlmostEqual(m.ve(m.litres(37.5)), 37.5)

    def test_nothing_is_converted_without_a_ratio(self):
        m = EnergyModel()
        self.assertFalse(m.known)
        self.assertIsNone(m.litres(50.0))
        self.assertIsNone(m.ve(41.5))
        self.assertIn("unknown", m.describe())

    def test_an_absurd_ratio_is_refused(self):
        m = EnergyModel()
        self.assertFalse(m.set_from_telemetry(12.0))
        self.assertFalse(m.set_from_telemetry(0.0))
        self.assertFalse(m.known)


class TestRatioComesFromTheCar(unittest.TestCase):
    """The ratio lives in the car. It is never configured, and it can change."""

    def test_there_is_no_way_to_configure_one(self):
        from lmufuel.config import Config
        self.assertFalse(hasattr(Config(), "fuel_ratio"))
        self.assertFalse(hasattr(EnergyModel(), "set_from_config"))

    def test_what_the_car_reports_beats_what_we_deduce(self):
        m = EnergyModel()
        m.infer_from_capacity(83.0)
        for _ in range(3):
            m.observe(litres=41.5, ve_percent=50.0)     # implies 0.83
        m.set_from_telemetry(0.84)
        self.assertAlmostEqual(m.fuel_ratio, 0.84)
        self.assertEqual(m.source, "telemetry")

    def test_observation_beats_inference(self):
        m = EnergyModel()
        m.infer_from_capacity(90.0)
        self.assertEqual(m.source, "inferred")
        for _ in range(3):
            m.observe(litres=42.0, ve_percent=50.0)
        self.assertEqual(m.source, "observed")
        self.assertAlmostEqual(m.fuel_ratio, 0.84, places=4)

    def test_a_ratio_changed_mid_race_is_followed(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.assertAlmostEqual(m.fuel_ratio, 0.84)
        m.set_from_telemetry(0.92)          # driver changes it in the pit menu
        self.assertAlmostEqual(m.fuel_ratio, 0.92)

    def test_a_change_is_followed_through_observation_too(self):
        m = EnergyModel()
        for _ in range(5):
            m.observe(litres=42.0, ve_percent=50.0)     # 0.84
        self.assertAlmostEqual(m.fuel_ratio, 0.84, places=4)
        for _ in range(5):
            m.observe(litres=46.0, ve_percent=50.0)     # now 0.92
        self.assertAlmostEqual(m.fuel_ratio, 0.92, places=4)

    def test_observation_needs_several_agreeing_samples(self):
        m = EnergyModel()
        m.observe(litres=42.0, ve_percent=50.0)
        self.assertFalse(m.known)

    def test_a_near_empty_tank_is_too_noisy_to_learn_from(self):
        m = EnergyModel()
        for _ in range(5):
            m.observe(litres=0.4, ve_percent=0.5)
        self.assertFalse(m.known)

    def test_inference_ignores_a_tank_size_that_is_not_one(self):
        m = EnergyModel()
        m.infer_from_capacity(5.0)      # would imply a ratio of 0.05
        self.assertFalse(m.known)


class TestRatioFreshness(unittest.TestCase):
    """A ratio nobody has confirmed lately should be treated with suspicion."""

    def age(self, model, source, seconds):
        ratio, at = model.values[source]
        model.values[source] = (ratio, at - seconds)

    def test_fresh_readings_are_not_stale(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.assertFalse(m.stale)

    def test_an_old_reading_is_flagged_but_still_used(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.age(m, "telemetry", 600.0)
        self.assertTrue(m.stale)
        self.assertAlmostEqual(m.fuel_ratio, 0.84)      # better than nothing
        self.assertIn("not confirmed recently", m.describe())

    def test_a_fresh_weaker_source_beats_a_stale_stronger_one(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.age(m, "telemetry", 600.0)
        m.infer_from_capacity(92.0)
        self.assertAlmostEqual(m.fuel_ratio, 0.92)
        self.assertEqual(m.source, "inferred")

    def test_sources_that_disagree_are_reported(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        m.infer_from_capacity(92.0)
        self.assertAlmostEqual(m.fuel_ratio, 0.84)      # telemetry still wins
        self.assertEqual(m.disagreement, (0.84, 0.92))

    def test_agreement_is_not_a_disagreement(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        m.infer_from_capacity(84.0)
        self.assertIsNone(m.disagreement)

    def test_one_source_alone_cannot_disagree(self):
        m = EnergyModel()
        m.set_from_telemetry(0.84)
        self.assertIsNone(m.disagreement)


class TestRefuelRate(unittest.TestCase):
    """No published figure exists, so the app measures your actual rate."""

    def test_uses_the_baseline_until_a_stop_is_seen(self):
        r = RefuelRateLearner()
        self.assertFalse(r.measured)
        self.assertIsNone(r.observed)
        self.assertAlmostEqual(r.rate, DEFAULT_REFUEL_RATE)
        self.assertAlmostEqual(r.seconds_per_percent, 0.40, places=3)
        self.assertIn("baseline", r.describe())

    def test_measures_the_rate_across_a_stop(self):
        r = RefuelRateLearner()
        r.update(100.0, 20.0, in_pits=False)
        for i in range(11):                     # 20% -> 42% over 10 seconds
            r.update(101.0 + i, 20.0 + i * 2.2, in_pits=True)
        r.update(115.0, 42.0, in_pits=False)    # rolling again: fill is over
        self.assertTrue(r.measured)
        self.assertAlmostEqual(r.observed, 2.2, places=2)
        # One stop is one noisy sample, so it is averaged with the baseline.
        self.assertTrue(2.2 < r.rate < DEFAULT_REFUEL_RATE)
        self.assertIn("refined", r.describe())

    def test_a_splash_too_small_to_time_is_ignored(self):
        r = RefuelRateLearner()
        r.update(100.0, 60.0, in_pits=False)
        r.update(101.0, 60.0, in_pits=True)
        r.update(101.5, 61.0, in_pits=True)     # 1% over half a second
        r.update(103.0, 61.0, in_pits=False)
        self.assertFalse(r.measured)

    def test_energy_falling_while_stopped_does_not_count(self):
        r = RefuelRateLearner()
        r.update(100.0, 40.0, in_pits=False)
        for i in range(6):
            r.update(101.0 + i, 40.0 - i, in_pits=True)
        r.update(110.0, 34.0, in_pits=False)
        self.assertFalse(r.measured)

    def test_repeated_stops_are_averaged(self):
        r = RefuelRateLearner()
        for stop, rate in enumerate((2.0, 3.0, 2.5)):
            base = 1000.0 * (stop + 1)
            r.update(base, 10.0, in_pits=False)
            for i in range(11):
                r.update(base + 1 + i, 10.0 + i * rate, in_pits=True)
            r.update(base + 20, 10.0 + 10 * rate, in_pits=False)
        self.assertAlmostEqual(r.observed, 2.5, places=2)


class TestBaselineRefinement(unittest.TestCase):
    """The published 0.4 s/% is the starting point, not the final answer."""

    def feed(self, r, stops, rate):
        for stop in range(stops):
            base = 1000.0 * (stop + 1)
            r.update(base, 10.0, in_pits=False)
            for i in range(11):
                r.update(base + 1 + i, 10.0 + i * rate, in_pits=True)
            r.update(base + 30, 10.0 + 10 * rate, in_pits=False)

    def test_the_baseline_is_the_published_figure(self):
        self.assertAlmostEqual(DEFAULT_SECONDS_PER_PERCENT, 0.40)
        self.assertAlmostEqual(DEFAULT_REFUEL_RATE, 2.5)
        # A full 100% fill is about 40 seconds of flow.
        self.assertAlmostEqual(VE_FULL / DEFAULT_REFUEL_RATE, 40.0)

    def test_measurements_pull_the_rate_away_from_the_baseline(self):
        r = RefuelRateLearner()
        self.feed(r, 1, 2.0)
        after_one = r.rate
        self.feed(r, 3, 2.0)
        after_four = r.rate
        # Each stop moves it further from 2.5 and closer to the observed 2.0.
        self.assertLess(after_one, DEFAULT_REFUEL_RATE)
        self.assertLess(after_four, after_one)
        self.assertGreater(after_four, 2.0)

    def test_it_converges_on_what_the_stops_show(self):
        r = RefuelRateLearner(window=40)
        self.feed(r, 30, 2.0)
        self.assertAlmostEqual(r.rate, 2.0, places=1)

    def test_a_measurement_matching_the_baseline_changes_nothing(self):
        r = RefuelRateLearner()
        self.feed(r, 3, DEFAULT_REFUEL_RATE)
        self.assertAlmostEqual(r.rate, DEFAULT_REFUEL_RATE, places=6)

    def test_prior_weight_controls_how_fast_it_trusts_the_evidence(self):
        stubborn = RefuelRateLearner(prior_weight=10.0)
        eager = RefuelRateLearner(prior_weight=0.0)
        self.feed(stubborn, 1, 2.0)
        self.feed(eager, 1, 2.0)
        self.assertAlmostEqual(eager.rate, 2.0, places=6)
        self.assertGreater(stubborn.rate, eager.rate)


if __name__ == "__main__":
    unittest.main()


class TestRefuelRateEdgeCases(unittest.TestCase):
    """Real stops are messier than a clean rise."""

    def test_idling_before_the_hose_goes_in_does_not_dilute_the_rate(self):
        r = RefuelRateLearner()
        r.update(100.0, 30.0, in_pits=False)
        # Five seconds sitting still, burning a little, then a 2.0 %/s fill.
        for i in range(5):
            r.update(101.0 + i, 30.0 - i * 0.2, in_pits=True)
        for i in range(11):
            r.update(106.0 + i, 29.2 + i * 2.0, in_pits=True)
        r.update(120.0, 49.2, in_pits=False)
        self.assertTrue(r.measured)
        self.assertAlmostEqual(r.observed, 2.0, places=2)

    def test_waiting_on_tyres_after_the_fill_does_not_slow_the_rate(self):
        r = RefuelRateLearner()
        r.update(100.0, 20.0, in_pits=False)
        for i in range(11):
            r.update(101.0 + i, 20.0 + i * 2.5, in_pits=True)
        for i in range(10):                       # ten more seconds stationary
            r.update(112.0 + i, 45.0, in_pits=True)
        r.update(125.0, 45.0, in_pits=False)
        self.assertAlmostEqual(r.observed, 2.5, places=2)

    def test_a_stop_still_in_progress_is_not_counted_yet(self):
        r = RefuelRateLearner()
        r.update(100.0, 20.0, in_pits=False)
        for i in range(11):
            r.update(101.0 + i, 20.0 + i * 2.5, in_pits=True)
        self.assertFalse(r.measured)              # still in the box


