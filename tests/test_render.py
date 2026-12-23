"""Tests for the formatting and the margin bar geometry."""
import unittest
from types import SimpleNamespace

from lmufuel.render import clock, laptime, odds_position, ordinal, risk_label
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop


class TestFillLevels(unittest.TestCase):
    """A level to fill to is a whole number, and never rounded down.

    The pit menu takes whole percents, and a level rounded to nearest would
    hand back 81 on 81.4 - a fill that is short by design. Readings of the
    tank keep their decimals; only the level you are told to set rounds up.
    """

    def test_rounds_up_never_to_nearest(self):
        from lmufuel.render import fill_percent
        self.assertEqual(fill_percent(81.4), "82")
        self.assertEqual(fill_percent(81.8), "82")
        self.assertEqual(fill_percent(81.01), "82")

    def test_a_whole_number_stays_put(self):
        from lmufuel.render import fill_percent
        self.assertEqual(fill_percent(82.0), "82")
        self.assertEqual(fill_percent(100.0), "100")
        # 82 arrived at through arithmetic, a hair over: still 82, not 83.
        self.assertEqual(fill_percent(81.99999999), "82")
        self.assertEqual(fill_percent(82.00000001), "82")

    def test_litres_round_up_like_the_level(self):
        from lmufuel.render import fill_litres
        self.assertEqual(fill_litres(81.8, 0.84), "69 L")      # 68.7
        self.assertEqual(fill_litres(81.8, None), "")
        self.assertEqual(fill_litres(None, 0.84), "")

    def test_every_lap_count_falls_together_to_a_tenth(self):
        # the owner, 15 Dec 2026: all lap counts in one decimal. The covered
        # count, the likely one and those either side differ by whole laps.
        from types import SimpleNamespace
        from lmufuel.render import laps_likely_text, laps_text, to_run_text
        plan = SimpleNamespace(laps_to_flag=11, recommended_laps=12,
                               laps_of_driving_left=11 - 0.3)
        self.assertEqual(to_run_text(plan), "11.7")      # what the load is for
        self.assertEqual(laps_likely_text(plan), "10.7")
        self.assertEqual([laps_text(plan, n) for n in (10, 12)], ["9.7", "11.7"])

    def test_the_distance_is_the_one_that_counts_down(self):
        from types import SimpleNamespace
        from lmufuel.render import to_run_text
        # 11 crossings: at the line 11.0 laps of driving, seven tenths
        # round, 10.3 - and it reaches 0.0 as the flag falls.
        for frac, expected in ((0.0, "11.0"), (0.7, "10.3"), (1.0, "10.0")):
            self.assertEqual(
                to_run_text(SimpleNamespace(laps_to_flag=11, recommended_laps=11,
                                            laps_of_driving_left=11 - frac)),
                expected)

    def test_both_survive_a_plan_that_has_not_filled_them_in(self):
        from types import SimpleNamespace
        from lmufuel.render import stay_out_text, to_run_text
        bare = SimpleNamespace(laps_to_flag=3)
        self.assertEqual(to_run_text(bare), "0.0")
        self.assertEqual(stay_out_text(SimpleNamespace()), "0.0")

    def test_stay_out_is_a_decimal_that_falls_round_the_lap(self):
        from types import SimpleNamespace
        from lmufuel.render import stay_out_text
        self.assertEqual(stay_out_text(SimpleNamespace(laps_can_stay_out=3.46)), "3.5")
        self.assertEqual(stay_out_text(SimpleNamespace(laps_can_stay_out=-2.0)), "0.0")


class TestLeaderStopsText(unittest.TestCase):
    """'guess' is the word to notice: it means the odds carry a coin flip."""

    def test_the_three_bases(self):
        from types import SimpleNamespace
        from lmufuel.render import leader_stops_text
        self.assertEqual(
            leader_stops_text(SimpleNamespace(leader_stops_estimated=0,
                                              leader_stops_basis="guess")),
            "stops 0? guess (L to set)")
        self.assertEqual(
            leader_stops_text(SimpleNamespace(leader_stops_estimated=1,
                                              leader_stops_basis="set")),
            "stops 1 set")
        self.assertEqual(
            leader_stops_text(SimpleNamespace(leader_stops_estimated=2,
                                              leader_stops_basis="stints")),
            "stops 2 stints")

    def test_leading_yourself(self):
        from types import SimpleNamespace
        from lmufuel.render import leader_stops_text
        self.assertIn("you lead", leader_stops_text(SimpleNamespace(i_am_leader=True)))

    def test_it_reaches_the_console(self):
        from lmufuel.app import Readout
        from lmufuel.estimator import Estimate
        from lmufuel.render import format_readout
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(now=0.0, time_remaining=1800.0,
                      leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
                      fuel_now=25.0,
                      settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
                      mc_runs=100, seed=3)
        e = Estimate(ok=True, energy=26.7, energy_per_lap=7.5, my_pace=232.0,
                     leader_pace=208.0, time_remaining=1800.0,
                     leader_stops_estimated=0, leader_stops_basis="guess")
        text = format_readout(Readout(ok=True, plan=p, estimate=e))
        self.assertIn("stops 0? guess", text)
        self.assertIn("coin flip", text)


class TestFormatting(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(clock(0), "0:00")
        self.assertEqual(clock(95), "1:35")
        self.assertEqual(clock(3725), "1:02:05")
        self.assertEqual(clock(-10), "0:00")

    def test_laptime(self):
        self.assertEqual(laptime(212.4), "3:32.4")
        self.assertEqual(laptime(0), "--:--.-")

    def test_ordinal(self):
        self.assertEqual(
            [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21)],
            ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st"],
        )


class TestOddsBar(unittest.TestCase):
    """The bar and the words under it say the same thing (the owner, 23 Dec 2026):
    a 4% chance stood in the red beside EXTRA LAP UNLIKELY."""

    def plan(self, extra=0.0, fewer=0.0, or_laps=0):
        return SimpleNamespace(
            laps_to_flag=20, extra_lap_probability=extra, or_laps=or_laps,
            distribution_available=True, strategy=None,
            lap_probabilities={19: fewer, 20: 1 - extra - fewer, 21: extra})

    def test_sure_is_the_middle(self):
        self.assertEqual(odds_position(self.plan()), 0.5)
        # Under 5% of a lap less the call still says SURE, so the bar does.
        self.assertEqual(odds_position(self.plan(fewer=0.03)), 0.5)

    def test_an_unlikely_extra_lap_is_near_the_middle(self):
        at = odds_position(self.plan(extra=0.036))
        self.assertTrue(0.55 < at < 0.65, at)

    def test_a_coin_flip_is_in_the_red(self):
        self.assertGreater(odds_position(self.plan(extra=0.5)), 0.85)

    def test_the_side_is_the_one_the_call_names(self):
        for extra in (0.0, 0.001, 0.04, 0.2, 0.5):
            for fewer in (0.0, 0.03, 0.05, 0.3):
                p = self.plan(extra, fewer)
                at, word = odds_position(p), risk_label(p)[0]
                with self.subTest(extra=extra, fewer=fewer, word=word):
                    self.assertEqual(at > 0.5, word.startswith("EXTRA LAP"))
                    self.assertEqual(at < 0.5, word == "MAYBE ONE LAP LESS")

    def test_more_likely_is_further_out(self):
        ats = [odds_position(self.plan(extra=x)) for x in (0, .01, .1, .4, 1)]
        self.assertEqual(ats, sorted(set(ats)))
        self.assertEqual(ats[-1], 1.0)

    def test_two_likely_counts_point_at_the_other_one(self):
        self.assertLess(odds_position(self.plan(.01, .4, or_laps=19)), 0.5)
        self.assertGreater(odds_position(self.plan(.4, .01, or_laps=21)), 0.5)


class TestRiskLabel(unittest.TestCase):
    def plan_with(self, leader_frac, my_frac):
        return plan_stop(
            now=0.0, time_remaining=1200.0,
            leader=CarTiming(leader_frac, 210.0), me=CarTiming(my_frac, 230.0),
            fuel_now=40.0,
            settings=FuelSettings(fuel_per_lap=4.3, tank_capacity=110.0),
            sigma_leader=2.0, sigma_me=2.0, mc_runs=800, seed=11,
        )

    def test_a_clear_cut_case_reads_as_settled(self):
        word, _ = risk_label(self.plan_with(0.5, 0.5))
        self.assertIn(word, {"LAP COUNT SURE", "EXTRA LAP UNLIKELY"})

    def test_label_tracks_the_chance_of_an_extra_lap(self):
        p = self.plan_with(0.5, 0.5)
        word, _ = risk_label(p)
        px = p.extra_lap_probability
        expected = ("LAP COUNT SURE" if px <= 0 else
                    "EXTRA LAP UNLIKELY" if px < 0.05 else
                    "EXTRA LAP POSSIBLE" if px < 0.35 else "EXTRA LAP 50/50")
        self.assertEqual(word, expected)

    def test_a_real_chance_of_one_fewer_lap_is_not_sure(self):
        p = self.plan_with(0.5, 0.5)
        p.lap_probabilities = {p.laps_to_flag - 1: 0.3, p.laps_to_flag: 0.7}
        p.extra_lap_probability = 0.0
        # It said SURE, and the race was dropped over it (16 Dec 2026).
        self.assertEqual(risk_label(p)[0], "MAYBE ONE LAP LESS")
        p.lap_probabilities = {p.laps_to_flag - 1: 0.03, p.laps_to_flag: 0.97}
        self.assertEqual(risk_label(p)[0], "LAP COUNT SURE")

    def test_any_extra_lap_chance_is_never_called_settled(self):
        p = self.plan_with(0.5, 0.5)
        p.extra_lap_probability = 0.01
        word, why = risk_label(p)
        self.assertNotEqual(word, "LAP COUNT SURE")
        self.assertNotIn("not in doubt", why)


if __name__ == "__main__":
    unittest.main()


class TestEarlyLabel(unittest.TestCase):
    def test_early_race_is_labelled_rather_than_called_settled(self):
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(
            now=0.0, time_remaining=24 * 3600.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=60.0,
            settings=FuelSettings(fuel_per_lap=4.3, tank_capacity=110.0),
            mc_runs=200, seed=5,
        )
        word, _ = risk_label(p)
        self.assertEqual(word, "LAP COUNT ESTIMATED")


class TestTankLimitedHonesty(unittest.TestCase):
    """A tank-limited load must never be described as 'exactly enough'."""

    def test_says_the_tank_is_the_limit(self):
        from lmufuel.app import Readout
        from lmufuel.estimator import Estimate
        from lmufuel.render import format_readout
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(
            now=0.0, time_remaining=6 * 3600.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=60.0,
            settings=FuelSettings(fuel_per_lap=4.3, tank_capacity=110.0),
            mc_runs=200, seed=5,
        )
        self.assertTrue(p.tank_limited)
        text = format_readout(Readout(ok=True, plan=p, estimate=Estimate(
            ok=True, energy=60.0, energy_per_lap=7.4, fuel_ratio=0.83,
            my_pace=232.0, leader_pace=208.0, time_remaining=6 * 3600.0)))
        self.assertNotIn("exactly enough", text)
        self.assertIn("not enough to finish", text)
