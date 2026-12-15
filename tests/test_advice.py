"""Tests for the advice band - the call the overlay actually makes.

The requirement these encode: any chance above zero that an extra lap of
energy will be needed must be stated outright, with what covering it costs.
"""
import unittest

from lmufuel.render import advice, fill_percent
from lmufuel.strategy import CarTiming, FuelSettings, StopPlan, plan_stop

S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                 refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                 pit_exit_fraction=0.05, pit_lane_fuel=0.3)


def make_plan(**kw):
    base = dict(
        now=0.0, time_remaining=1800.0,
        leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
        fuel_now=25.0, settings=S, sigma_leader=1.6, sigma_me=2.2,
        confidence=0.90, mc_runs=1200, seed=7,
    )
    base.update(kw)
    return plan_stop(**base)


class TestNoRiskAtAll(unittest.TestCase):
    def test_a_certain_lap_count_is_stated_as_certain(self):
        p = make_plan(sigma_leader=0.0, sigma_me=0.0)
        self.assertEqual(p.extra_lap_probability, 0.0)
        tip = advice(p)
        self.assertEqual(tip.level, "ok")
        self.assertIn("LAP COUNT SETTLED", tip.headline)
        self.assertIn("SETTLED", tip.headline)
        self.assertIn("certain", tip.detail)
        self.assertAlmostEqual(tip.take, p.fill_to)
        # The level is on screen in large type; the band must not repeat it.
        self.assertNotIn(f"{fill_percent(p.fill_to)}%", tip.headline)


class TestExtraLapIsAlwaysStated(unittest.TestCase):
    """Any probability above zero has to be visible."""

    # Positions on track that put the leader's flag near my own crossing.
    # Verified by sweep: 0.84 lands on the boundary, 0.70 leaves a small
    # uncovered risk at 90% confidence.
    def edge(self, my_fraction, **kw):
        return make_plan(leader=CarTiming(0.5, 210.0),
                         me=CarTiming(my_fraction, 210.0),
                         sigma_leader=2.5, sigma_me=2.5,
                         time_remaining=2100.0, **kw)

    def test_the_chance_is_named_in_the_advice(self):
        p = self.edge(0.84)
        self.assertGreater(p.extra_lap_probability, 0.0)
        tip = advice(p)
        self.assertIn(tip.level, ("covered", "risk"))
        self.assertIn("%", tip.headline + tip.detail)
        self.assertIn("lap", (tip.headline + tip.detail).lower())

    def test_a_coin_flip_is_reported_as_such(self):
        p = self.edge(0.84)
        self.assertGreater(p.extra_lap_probability, 0.5)
        # The chance has a cell of its own - whatever this run's sample
        # rounds to - and the headline no longer repeats it.
        tip = advice(p)
        self.assertAlmostEqual(tip.chance, p.extra_lap_probability)
        self.assertEqual(tip.chance_text, f"{p.extra_lap_probability * 100:.0f}%")
        self.assertNotIn("%", tip.headline)

    def test_a_covered_risk_says_it_is_covered_and_what_it_cost(self):
        p = self.edge(0.77)
        self.assertGreater(p.recommended_laps, p.laps_to_flag)
        tip = advice(p)
        self.assertEqual(tip.level, "covered")
        self.assertIn("MAYBE ONE MORE LAP", tip.headline)
        self.assertIn("covers", tip.detail)
        self.assertIn("s in the pits", tip.detail)
        self.assertAlmostEqual(tip.take, p.fill_to)

    def test_even_a_one_percent_chance_puts_the_extra_lap_in_the_headline(self):
        # The rule as asked for: any chance above zero, the load covers it -
        # whatever the confidence level would have said on its own.
        p = self.edge(0.70)
        self.assertGreater(p.extra_lap_probability, 0.0)
        self.assertLess(p.extra_lap_probability, 0.05)
        self.assertEqual(p.recommended_laps, p.laps_to_flag + 1)
        self.assertAlmostEqual(p.recommended_add, p.add_one_more_lap)
        tip = advice(p)
        self.assertEqual(tip.level, "covered")
        # At these odds both loads are offered; the SAFE one is the call.
        self.assertTrue(tip.split)
        # In the pill's words: MAYBE ONE MORE LAP beside EXTRA LAP UNLIKELY
        # was two answers to one question (the owner, 15 Dec 2026).
        self.assertEqual(tip.headline, "EXTRA LAP UNLIKELY")
        self.assertIn("SAFE covers it", tip.detail)
        self.assertAlmostEqual(tip.take, p.fill_to)
        self.assertAlmostEqual(p.fill_to, p.fill_to_one_more)

    def test_the_gamble_is_named_only_when_it_is_not_already_on_screen(self):
        p = self.edge(0.70)                    # split: RISKY is on screen
        tip = advice(p)
        self.assertTrue(tip.split)
        self.assertNotIn(f"{fill_percent(p.fill_to_exact)}%", tip.headline + tip.detail)
        p.extra_lap_probability = 0.3          # not split: name the gamble
        tip = advice(p)
        self.assertFalse(tip.split)
        # Named the way the headline shows a level: whole, rounded up.
        self.assertIn(f"{fill_percent(p.fill_to_exact)}%", tip.detail)
        self.assertNotIn(f"{p.fill_to_exact:.1f}%", tip.detail)
        self.assertIn("gamble", tip.detail)

    def test_confidence_cannot_argue_the_extra_lap_away(self):
        low = self.edge(0.70, confidence=0.50)
        self.assertEqual(low.recommended_laps, low.laps_to_flag + 1)

    def test_a_tank_that_cannot_hold_it_is_the_only_red_case(self):
        # Size the tank so the exact amount fits but the extra lap does not.
        probe = self.edge(0.70)
        cap = probe.fuel_at_stop + (probe.add + probe.add_one_more_lap) / 2.0
        tight = FuelSettings(fuel_per_lap=7.4, tank_capacity=cap, reserve=1.0,
                             refuel_rate=2.5, refuel_overhead=3.0,
                             pit_lane_loss=45.0, pit_exit_fraction=0.05,
                             pit_lane_fuel=0.3)
        p = self.edge(0.70, settings=tight)
        self.assertTrue(p.is_last_stop)            # the exact load fits...
        self.assertTrue(p.recommended_limited)     # ...the safety lap does not
        self.assertFalse(p.extra_lap_covered)
        # A lap later it does fit, so it is only red once you come in.
        self.assertTrue(p.waiting_covers)
        self.assertEqual(advice(p).level, "covered")
        tip = advice(p.made_now())
        self.assertEqual(tip.level, "risk")
        self.assertIn("cannot hold", tip.detail)
        self.assertIn("full tank", tip.detail)
        self.assertAlmostEqual(tip.take, p.fill_to)      # a level, capped at 100

    def test_a_tiny_chance_is_still_shown_rather_than_rounded_to_nothing(self):
        p = make_plan()
        p.extra_lap_probability = 0.002
        p.recommended_laps = p.laps_to_flag + 1
        p.extra_lap_covered = True
        p.distribution_available = True
        p.is_last_stop = True
        tip = advice(p)
        self.assertEqual(tip.level, "covered")
        self.assertEqual(tip.chance_text, "<1%")


class TestOtherSituations(unittest.TestCase):
    def test_no_stop_needed(self):
        p = make_plan(time_remaining=60.0, laps_before_stop=3)
        self.assertTrue(p.finishes_before_stop)
        tip = advice(p)
        self.assertEqual(tip.level, "info")
        self.assertIn("NO STOP NEEDED", tip.headline)

    def test_not_the_last_stop_is_said_plainly(self):
        small = FuelSettings(fuel_per_lap=7.4, tank_capacity=20.0, reserve=1.0,
                             refuel_rate=2.5, pit_exit_fraction=0.0,
                             pit_lane_fuel=0.0)
        p = make_plan(settings=small, fuel_now=10.0, time_remaining=7200.0)
        tip = advice(p)
        self.assertEqual(tip.level, "info")
        self.assertIn("NOT THE LAST STOP", tip.headline)

    def test_the_final_stint_gets_odds_however_far_out(self):
        # A frugal car 40 laps out on what is already its last tank. The
        # fill or the finish is decided on this stint, so "too early to
        # call" would be no answer: Watkins Glen's last stop came 26 laps
        # out and the band called it a planning estimate.
        thrifty = FuelSettings(fuel_per_lap=1.5, tank_capacity=100.0,
                               reserve=1.0, refuel_rate=2.5,
                               pit_exit_fraction=0.0, pit_lane_fuel=0.0)
        p = make_plan(settings=thrifty, fuel_now=90.0, time_remaining=9000.0)
        self.assertGreater(p.laps_to_flag, 25)
        self.assertTrue(p.distribution_available)
        self.assertTrue(p.lap_probabilities)
        self.assertNotIn("TOO EARLY", advice(p).headline)

    def test_a_stop_that_is_not_the_last_still_says_so_far_out(self):
        small = FuelSettings(fuel_per_lap=7.4, tank_capacity=20.0, reserve=1.0,
                             refuel_rate=2.5, pit_exit_fraction=0.0,
                             pit_lane_fuel=0.0)
        p = make_plan(settings=small, fuel_now=10.0, time_remaining=9000.0)
        self.assertFalse(p.distribution_available)
        self.assertIn("NOT THE LAST STOP", advice(p).headline)

    def test_litres_accompany_the_gamble_when_the_ratio_is_known(self):
        p = make_plan(sigma_leader=0.0, sigma_me=0.0)
        p.extra_lap_probability = 0.3          # not split: the gamble is named
        p.recommended_laps = p.laps_to_flag + 1
        self.assertIn("/", advice(p, ratio=0.84).detail)
        self.assertNotIn("/", advice(p, ratio=None).detail)


class TestNoStopLeft(unittest.TestCase):
    """With the tank able to reach the line, the question changes.

    "What do I fill to" stops being the question and "does what I have get
    me there" becomes it, so the headline is the energy the rest of the race
    costs - not a level to set in a pit menu that will not be opened.
    """

    def plenty(self, **kw):
        # Close to the flag, and holding far more than the run-in needs.
        base = dict(leader=CarTiming(0.5, 210.0), me=CarTiming(0.5, 210.0),
                    time_remaining=600.0, fuel_now=90.0,
                    sigma_leader=1.0, sigma_me=1.0)
        base.update(kw)
        return make_plan(**base)

    def test_the_plan_knows_it_can_finish(self):
        p = self.plenty()
        self.assertTrue(p.finishes_on_this_tank)
        self.assertLess(p.energy_to_finish, 90.0)

    def test_the_headline_becomes_the_energy_to_reach_the_line(self):
        p = self.plenty()
        tip = advice(p)
        self.assertTrue(tip.to_finish)
        self.assertIn("NO STOP NEEDED", tip.headline)
        self.assertAlmostEqual(tip.take, p.energy_to_finish_likely)
        # Not a fill-to level, which is what it would otherwise have been.
        self.assertNotAlmostEqual(tip.take, p.fill_to)
        # The extra lap, when there may be one, has a figure of its own.
        self.assertGreater(p.recommended_laps, p.laps_to_flag)
        self.assertTrue(tip.split)
        self.assertAlmostEqual(tip.risky, p.energy_to_finish)

    def test_it_covers_the_extra_lap_like_everything_else(self):
        # Rule: any chance above zero is carried. The last claim in the app
        # must not be the one that quietly drops it, so the figure is costed
        # on the RECOMMENDED count, not the expected one.
        p = self.plenty()
        covered = ((p.recommended_laps - 0.5) * 7.4) + 0.3
        self.assertAlmostEqual(p.energy_to_finish, covered, places=6)
        # The invariant, on any plan: never less than the bare expected
        # count would cost, because recommended_laps is never less than it.
        for frac in (0.1, 0.5, 0.9):
            p = self.plenty(me=CarTiming(frac, 210.0))
            bare = ((p.laps_to_flag - frac) * 7.4) + 0.3
            self.assertGreaterEqual(p.energy_to_finish, bare - 1e-9)
            self.assertAlmostEqual(
                p.energy_to_finish,
                ((p.recommended_laps - frac) * 7.4) + 0.3, places=6)

    def test_a_tank_that_cannot_reach_the_line_still_plans_a_stop(self):
        p = self.plenty(fuel_now=12.0)
        self.assertFalse(p.finishes_on_this_tank)
        self.assertFalse(advice(p).to_finish)

    def test_far_out_on_the_last_tank_the_finish_is_judged_with_odds(self):
        # A frugal car 40 laps from the flag that can get there: the claim
        # is made, but on the count that covers any extra lap the odds see.
        thrifty = FuelSettings(fuel_per_lap=1.5, tank_capacity=100.0,
                               reserve=1.0, refuel_rate=2.5,
                               pit_exit_fraction=0.0, pit_lane_fuel=0.0)
        p = make_plan(settings=thrifty, fuel_now=90.0, time_remaining=9000.0)
        self.assertTrue(p.distribution_available)
        self.assertTrue(p.finishes_on_this_tank)
        tip = advice(p)
        self.assertIn("NO STOP NEEDED", tip.headline)
        self.assertTrue(tip.to_finish)
        self.assertGreaterEqual(p.recommended_laps, p.laps_to_flag)


class TestStayOut(unittest.TestCase):
    def test_it_is_the_continuous_form_of_the_crossing_count(self):
        # latest_possible_stop is a whole crossing; this is the same figure
        # before it was floored, so the tile can fall all the way round.
        import math
        p = make_plan(me=CarTiming(0.4, 232.0), fuel_now=30.0)
        self.assertEqual(math.floor(p.laps_can_stay_out + 1e-9),
                         p.latest_possible_stop - 1)

    def test_it_falls_as_the_lap_runs_on(self):
        early = make_plan(me=CarTiming(0.1, 232.0), fuel_now=30.0)
        late = make_plan(me=CarTiming(0.9, 232.0), fuel_now=30.0)
        self.assertGreater(late.laps_can_stay_out, early.laps_can_stay_out)

    def test_it_never_goes_below_zero(self):
        self.assertEqual(make_plan(fuel_now=0.0).laps_can_stay_out, 0.0)


class TestProbabilityField(unittest.TestCase):
    def test_it_is_the_mass_above_the_expected_lap_count(self):
        p = make_plan(leader=CarTiming(0.5, 210.0), me=CarTiming(0.5, 210.0),
                      sigma_leader=2.5, sigma_me=2.5, time_remaining=2100.0)
        expected = sum(prob for laps, prob in p.lap_probabilities.items()
                       if laps > p.laps_to_flag)
        self.assertAlmostEqual(p.extra_lap_probability, expected)

    def test_it_is_zero_when_there_is_no_scatter(self):
        self.assertEqual(make_plan(sigma_leader=0.0, sigma_me=0.0)
                         .extra_lap_probability, 0.0)


class TestChanceCell(unittest.TestCase):
    """The band's cell shows the chance in every state, never a stale value."""

    def test_settled_reads_zero(self):
        tip = advice(make_plan(sigma_leader=0.0, sigma_me=0.0))
        self.assertEqual((tip.chance, tip.chance_text), (0.0, "0%"))

    def test_no_lap_count_reads_dashes(self):
        p = make_plan(time_remaining=60.0, laps_before_stop=3)   # no stop needed
        self.assertEqual(advice(p).chance_text, "--")
        small = FuelSettings(fuel_per_lap=7.4, tank_capacity=20.0, reserve=1.0,
                             refuel_rate=2.5, pit_exit_fraction=0.0,
                             pit_lane_fuel=0.0)
        early = make_plan(settings=small, fuel_now=10.0, time_remaining=9000.0)
        self.assertEqual(advice(early).chance_text, "--")

    def test_labels_round_sensibly(self):
        from lmufuel.render import chance_label
        self.assertEqual(chance_label(None), "--")
        self.assertEqual(chance_label(0.0), "0%")
        self.assertEqual(chance_label(0.004), "<1%")
        self.assertEqual(chance_label(0.009), "1%")
        self.assertEqual(chance_label(0.617), "62%")


class TestFillToLevels(unittest.TestCase):
    """The headline is the level you LEAVE with, as the pit menu asks."""

    def test_fill_to_is_arrival_plus_add(self):
        p = make_plan(sigma_leader=0.0, sigma_me=0.0)
        self.assertAlmostEqual(p.fill_to, p.fuel_at_stop + p.recommended_add, places=6)
        self.assertAlmostEqual(p.fill_to_exact, p.fuel_at_stop + p.add, places=6)
        self.assertAlmostEqual(p.fill_to_one_more,
                               p.fuel_at_stop + p.add_one_more_lap, places=6)

    def test_never_above_a_full_tank(self):
        p = make_plan(time_remaining=6 * 3600.0)     # far more than a tank
        self.assertTrue(p.tank_limited)
        self.assertAlmostEqual(p.fill_to, 100.0)

    def test_advice_hands_over_levels_not_deltas(self):
        p = make_plan(leader=CarTiming(0.5, 210.0), me=CarTiming(0.70, 210.0),
                      sigma_leader=2.5, sigma_me=2.5, time_remaining=2100.0)
        tip = advice(p)
        self.assertTrue(tip.split)
        self.assertAlmostEqual(tip.safe, p.fill_to)
        self.assertAlmostEqual(tip.risky, p.fill_to_exact)
        self.assertGreater(tip.safe, p.recommended_add)     # level > delta

    def test_running_dry_before_the_pits_does_not_inflate_the_level(self):
        # Arriving "below empty" cannot mean adding the deficit on top.
        p = make_plan(fuel_now=2.0, leader=CarTiming(0.5, 210.0),
                      me=CarTiming(0.10, 210.0), sigma_leader=0.0, sigma_me=0.0)
        self.assertLess(p.fuel_at_stop, 0.0)
        self.assertAlmostEqual(p.fill_to_exact, p.fuel_needed, places=6)


if __name__ == "__main__":
    unittest.main()


class TestFewerLapWording(unittest.TestCase):
    """'Certain' must not be claimed when one fewer lap is still on the cards."""

    def test_a_fewer_lap_chance_is_mentioned_but_stays_green(self):
        p = make_plan(sigma_leader=0.0, sigma_me=0.0)
        p.lap_probabilities = {p.laps_to_flag - 1: 0.2, p.laps_to_flag: 0.8}
        p.extra_lap_probability = 0.0
        tip = advice(p)
        self.assertEqual(tip.level, "ok")
        self.assertNotIn("certain", tip.detail)
        self.assertIn("one fewer", tip.detail)
        self.assertIn("20%", tip.detail)

    def test_a_single_outcome_is_still_called_certain(self):
        p = make_plan(sigma_leader=0.0, sigma_me=0.0)
        self.assertIn("certain", advice(p).detail)
