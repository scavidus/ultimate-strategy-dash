"""Tests for the formatting and the margin bar geometry."""
import unittest

from lmufuel.render import clock, laptime, margin_position, ordinal, risk_label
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

    def test_laps_to_flag_is_the_crossing_count_all_the_way_round(self):
        # The one that was read as "a lap short": with two crossings left,
        # the answer to "how many laps to go" is two for the whole of the
        # lap you are on, not 1.5 once you are half way round it.
        from types import SimpleNamespace
        from lmufuel.render import laps_covered_text
        for frac in (0.0, 0.51, 0.99):
            plan = SimpleNamespace(laps_to_flag=2, recommended_laps=2,
                                   laps_of_driving_left=2 - frac)
            self.assertEqual(laps_covered_text(plan), "2")

    def test_it_shows_the_count_the_load_is_for_not_the_bare_estimate(self):
        # Race after race the expected count came in one under what was run,
        # while the recommended count - the one the headline already shows,
        # and the one energy was taken for - was right. A tile disagreeing
        # with the headline beside it is telling the driver two things.
        from types import SimpleNamespace
        from lmufuel.render import (laps_covered_text, laps_likely_text,
                                    to_run_text)
        plan = SimpleNamespace(laps_to_flag=11, recommended_laps=12,
                               laps_of_driving_left=11 - 0.3)
        self.assertEqual(laps_covered_text(plan), "12")
        self.assertEqual(laps_likely_text(plan), "11")
        self.assertEqual(to_run_text(plan), "11.7")      # the covered count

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
        from lmufuel.render import (laps_covered_text, stay_out_text,
                                    to_run_text)
        bare = SimpleNamespace(laps_to_flag=3)
        self.assertEqual(laps_covered_text(bare), "3")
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

    def test_it_reaches_the_small_print_and_the_console(self):
        from lmufuel.app import Readout
        from lmufuel.estimator import Estimate
        from lmufuel.render import detail_lines, format_readout
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(now=0.0, time_remaining=1800.0,
                      leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
                      fuel_now=25.0,
                      settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
                      mc_runs=100, seed=3)
        e = Estimate(ok=True, energy=26.7, energy_per_lap=7.5, my_pace=232.0,
                     leader_pace=208.0, time_remaining=1800.0,
                     leader_stops_estimated=0, leader_stops_basis="guess")
        self.assertIn("stops 0? guess", " ".join(detail_lines(p, e)))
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


class TestMarginBar(unittest.TestCase):
    """The bar must not lie about which risk you are exposed to."""

    def test_no_buffer_sits_at_the_knife_edge(self):
        self.assertAlmostEqual(margin_position(0.0, 230.0), 0.0)

    def test_nearly_a_full_lap_of_buffer_sits_at_the_wasted_end(self):
        self.assertAlmostEqual(margin_position(225.0, 230.0), 225 / 230)

    def test_a_large_buffer_reads_as_safe_not_as_a_knife_edge(self):
        # 180s of margin on a 230s lap is comfortable; it belongs on the right.
        self.assertGreater(margin_position(180.0, 230.0), 0.5)

    def test_clamped_and_safe_with_no_lap_time(self):
        self.assertEqual(margin_position(500.0, 230.0), 1.0)
        self.assertEqual(margin_position(-5.0, 230.0), 0.0)
        self.assertEqual(margin_position(10.0, 0.0), 0.0)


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
        self.assertIn(word, {"SETTLED", "LIKELY"})

    def test_label_tracks_the_chance_of_an_extra_lap(self):
        p = self.plan_with(0.5, 0.5)
        word, _ = risk_label(p)
        px = p.extra_lap_probability
        expected = ("SETTLED" if px <= 0 else
                    "LIKELY" if px < 0.05 else
                    "MARGINAL" if px < 0.35 else "KNIFE EDGE")
        self.assertEqual(word, expected)

    def test_a_chance_of_one_fewer_lap_does_not_unsettle_it(self):
        p = self.plan_with(0.5, 0.5)
        p.lap_probabilities = {p.laps_to_flag - 1: 0.3, p.laps_to_flag: 0.7}
        p.extra_lap_probability = 0.0
        self.assertEqual(risk_label(p)[0], "SETTLED")

    def test_any_extra_lap_chance_is_never_called_settled(self):
        p = self.plan_with(0.5, 0.5)
        p.extra_lap_probability = 0.01
        word, why = risk_label(p)
        self.assertNotEqual(word, "SETTLED")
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
        self.assertEqual(word, "EARLY")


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


class TestDetailLines(unittest.TestCase):
    """The overlay's small print, tested without needing a display.

    These exist because a field renamed in the estimator once reached the
    window untested and crashed the render mid-session.
    """

    def build(self, **kw):
        from lmufuel.estimator import Estimate
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        plan = plan_stop(
            now=0.0, time_remaining=1800.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=25.0,
            settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
            mc_runs=200, seed=3,
        )
        base = dict(ok=True, energy=26.7, energy_per_lap=7.5, fuel_ratio=0.84,
                    ratio_source="telemetry", my_pace=232.0, leader_pace=208.0,
                    leader_class="Hypercar", time_remaining=1800.0,
                    refuel_seconds_per_percent=0.40, refuel_stops_seen=0)
        base.update(kw)
        return plan, Estimate(**base)

    def lines(self, **kw):
        from lmufuel.render import detail_lines
        plan, est = self.build(**kw)
        return detail_lines(plan, est)

    def test_every_field_renders(self):
        for line in self.lines():
            self.assertIsInstance(line, str)
            self.assertTrue(line.strip())

    def test_energy_and_litres_are_both_shown(self):
        text = " ".join(self.lines())
        self.assertIn("26.7 %", text)
        self.assertIn("22.4", text)          # 26.7 * 0.84

    def test_without_a_ratio_it_says_percent_only(self):
        text = " ".join(self.lines(fuel_ratio=None, ratio_source="unset"))
        self.assertIn("ratio unknown", text)
        self.assertIn("%VE only", text)

    def test_a_disagreement_is_shown(self):
        text = " ".join(self.lines(ratio_disagreement=(0.84, 0.92)))
        self.assertIn("0.840", text)
        self.assertIn("!= 0.920", text)

    def test_a_stale_ratio_is_marked(self):
        self.assertIn("(stale)", " ".join(self.lines(ratio_stale=True)))

    def test_the_refuel_rate_shows_whether_it_was_measured(self):
        self.assertIn("base", " ".join(self.lines()))
        self.assertIn("x3", " ".join(self.lines(refuel_measured=True,
                                                refuel_stops_seen=3)))

    def test_it_survives_a_half_learnt_estimate(self):
        for line in self.lines(energy_per_lap=None, my_pace=None,
                               leader_pace=None, leader_class=""):
            self.assertIsInstance(line, str)
