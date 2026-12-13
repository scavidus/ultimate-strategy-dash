"""Tests for the race-end and fuel maths.

The scenarios here are the ones that actually cost races: the leader arriving
a few seconds either side of your own crossing of the line.
"""
import unittest

from lmufuel.strategy import (
    CarTiming,
    FuelSettings,
    crossing_times,
    lap_count_distribution,
    laps_at_confidence,
    latest_stop_crossing,
    plan_stop,
    predict_race_end,
    spread_stop_delays,
)


class TestCrossings(unittest.TestCase):
    def test_partial_lap_then_full_laps(self):
        t = CarTiming(lap_fraction=0.5, lap_time=60.0)
        self.assertEqual(crossing_times(0.0, t, 3), [30.0, 90.0, 150.0])

    def test_delay_lands_on_the_lap_that_ends_at_that_crossing(self):
        t = CarTiming(lap_fraction=0.0, lap_time=60.0)
        self.assertEqual(crossing_times(0.0, t, 3, {2: 45.0}), [60.0, 165.0, 225.0])

    def test_rejects_nonsense_lap_time(self):
        with self.assertRaises(ValueError):
            crossing_times(0.0, CarTiming(0.5, 0.0), 3)


class TestRaceEnd(unittest.TestCase):
    def test_leader_runs_one_lap_past_the_clock(self):
        # Clock expires at 100s. Leader crosses at 30, 90, 150 -> flag at 150.
        end = predict_race_end(
            now=0.0, time_remaining=100.0,
            leader=CarTiming(0.5, 60.0), me=CarTiming(0.5, 60.0),
        )
        self.assertAlmostEqual(end.leader_finish_time, 150.0)
        self.assertEqual(end.leader_laps_remaining, 3)

    def test_just_behind_the_leader_on_track_saves_a_lap(self):
        # I am marginally behind the leader, so I reach the line just after
        # they take the flag: three laps and I am done.
        end = predict_race_end(
            now=0.0, time_remaining=100.0,
            leader=CarTiming(0.50, 60.0), me=CarTiming(0.49, 60.0),
        )
        self.assertEqual(end.my_laps_remaining, 3)
        self.assertAlmostEqual(end.buffer, 0.6, places=6)

    def test_just_ahead_of_the_leader_costs_a_whole_lap(self):
        # I cross the line moments BEFORE the leader takes the flag, so I am
        # sent out for a full extra lap. This is the case that strands you.
        end = predict_race_end(
            now=0.0, time_remaining=100.0,
            leader=CarTiming(0.50, 60.0), me=CarTiming(0.51, 60.0),
        )
        self.assertEqual(end.my_laps_remaining, 4)
        self.assertAlmostEqual(end.buffer, 59.4, places=6)

    def test_buffer_is_the_margin_before_an_extra_lap(self):
        me = CarTiming(0.49, 60.0)
        end = predict_race_end(0.0, 100.0, CarTiming(0.50, 60.0), me)
        self.assertAlmostEqual(end.buffer, 0.6, places=6)

        def leader_delayed_by(seconds):
            # Drop the leader back on track so every crossing lands later.
            return predict_race_end(
                0.0, 100.0, CarTiming(0.50 - seconds / 60.0, 60.0), me
            )

        # Inside the buffer nothing changes; past it I am sent out again.
        self.assertEqual(leader_delayed_by(0.5).my_laps_remaining,
                         end.my_laps_remaining)
        self.assertEqual(leader_delayed_by(0.7).my_laps_remaining,
                         end.my_laps_remaining + 1)

    def test_going_slower_can_save_you_a_lap(self):
        # Counter-intuitive but real: dropping a second a lap moves your
        # crossing to the far side of the leader's flag.
        fast = predict_race_end(0.0, 100.0, CarTiming(0.5, 60.0), CarTiming(0.51, 60.0))
        slow = predict_race_end(0.0, 100.0, CarTiming(0.5, 60.0), CarTiming(0.51, 61.0))
        self.assertEqual(fast.my_laps_remaining, 4)
        self.assertEqual(slow.my_laps_remaining, 3)

    def test_my_own_pit_stop_delays_my_crossings(self):
        # A 50s stop on lap 1 pushes my remaining crossings back, which here
        # drops me onto the far side of the leader's flag.
        end = predict_race_end(
            0.0, 100.0, CarTiming(0.5, 60.0), CarTiming(0.51, 60.0),
            my_stop_delays={1: 50.0},
        )
        self.assertEqual(end.my_laps_remaining, 3)

    def test_leader_stop_pushes_the_finish_back(self):
        no_stop = predict_race_end(0.0, 600.0, CarTiming(0.0, 60.0), CarTiming(0.0, 60.0))
        one_stop = predict_race_end(
            0.0, 600.0,
            CarTiming(0.0, 60.0, pit_stops_remaining=1, pit_loss=45.0),
            CarTiming(0.0, 60.0),
        )
        self.assertGreater(one_stop.leader_finish_time, no_stop.leader_finish_time)

    def test_leader_flag_ends_race_even_if_i_am_a_lap_down(self):
        # Class-agnostic: a much faster leader still sets the flag, and my slow
        # car simply finishes its current lap.
        end = predict_race_end(0.0, 100.0, CarTiming(0.5, 45.0), CarTiming(0.5, 90.0))
        self.assertGreaterEqual(end.my_laps_remaining, 1)
        self.assertGreaterEqual(end.my_finish_time, end.leader_finish_time)

    def test_i_am_the_leader(self):
        end = predict_race_end(0.0, 100.0, CarTiming(0.5, 60.0), CarTiming(0.5, 60.0),
                               i_am_leader=True)
        self.assertEqual(end.my_laps_remaining, end.leader_laps_remaining)
        self.assertEqual(end.buffer, 0.0)


class TestStopSpreading(unittest.TestCase):
    def test_stops_are_spread_and_total_is_preserved(self):
        d = spread_stop_delays(2, 45.0, 30)
        self.assertAlmostEqual(sum(d.values()), 90.0)
        self.assertEqual(len(d), 2)

    def test_no_stops_no_delays(self):
        self.assertEqual(spread_stop_delays(0, 45.0, 30), {})


class TestDistribution(unittest.TestCase):
    def test_probabilities_sum_to_one(self):
        d = lap_count_distribution(0.0, 600.0, CarTiming(0.5, 60.0), CarTiming(0.5, 62.0),
                                   sigma_leader=1.0, sigma_me=1.0, runs=400, seed=1)
        self.assertAlmostEqual(sum(d.values()), 1.0, places=6)

    def test_knife_edge_splits_the_outcomes(self):
        # Sitting right on the boundary, both lap counts should be live.
        d = lap_count_distribution(0.0, 1200.0, CarTiming(0.5, 60.0), CarTiming(0.5, 60.0),
                                   sigma_leader=2.0, sigma_me=2.0, runs=1500, seed=7)
        self.assertGreaterEqual(len(d), 2)
        self.assertLess(max(d.values()), 0.98)

    def test_confidence_picks_the_covering_lap_count(self):
        self.assertEqual(laps_at_confidence({10: 0.5, 11: 0.45, 12: 0.05}, 0.90), 11)
        self.assertEqual(laps_at_confidence({10: 0.5, 11: 0.45, 12: 0.05}, 0.99), 12)
        self.assertEqual(laps_at_confidence({10: 1.0}, 0.90), 10)


class TestFuel(unittest.TestCase):
    def setUp(self):
        self.s = FuelSettings(
            fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0, refuel_rate=2.5,
            pit_lane_loss=40.0, pit_exit_fraction=0.0, pit_lane_fuel=0.0,
        )

    def plan(self, **kw):
        base = dict(
            now=0.0, time_remaining=600.0,
            leader=CarTiming(0.5, 60.0), me=CarTiming(0.5, 60.0),
            fuel_now=20.0, settings=self.s, laps_before_stop=1,
            sigma_leader=0.0, sigma_me=0.0, mc_runs=50, seed=3,
        )
        base.update(kw)
        return plan_stop(**base)

    def test_fuel_covers_the_laps_left_after_the_stop_plus_reserve(self):
        p = self.plan()
        self.assertEqual(p.laps_after_stop, p.laps_to_flag - 1)
        self.assertAlmostEqual(p.fuel_needed, p.laps_after_stop * 4.0 + 1.0)

    def test_add_accounts_for_fuel_already_aboard(self):
        p = self.plan(fuel_now=20.0)
        # Half a lap to the pits burns 2.0 L, so 18 L is still in the tank.
        self.assertAlmostEqual(p.fuel_at_stop, 18.0)
        self.assertAlmostEqual(p.add, max(0.0, p.fuel_needed - 18.0))

    def test_one_extra_lap_costs_exactly_one_lap_of_fuel(self):
        p = self.plan()
        self.assertAlmostEqual(p.extra_lap_litres, 4.0, places=6)
        self.assertAlmostEqual(p.extra_lap_seconds, 4.0 / 2.5, places=6)

    def test_tank_capacity_is_respected_and_flagged(self):
        small = FuelSettings(fuel_per_lap=4.0, tank_capacity=10.0, reserve=1.0,
                             pit_exit_fraction=0.0, pit_lane_fuel=0.0)
        p = self.plan(settings=small, fuel_now=5.0, time_remaining=3600.0)
        self.assertTrue(p.tank_limited)
        self.assertLessEqual(p.fuel_at_stop + p.add, 10.0 + 1e-9)

    def test_no_fuel_needed_when_the_flag_falls_before_the_stop(self):
        p = self.plan(time_remaining=10.0, laps_before_stop=3)
        self.assertTrue(p.finishes_before_stop)
        self.assertEqual(p.add, 0.0)

    def test_recommended_load_is_never_below_the_expected_load(self):
        p = self.plan(sigma_leader=2.0, sigma_me=2.0, mc_runs=800)
        self.assertGreaterEqual(p.recommended_laps, p.laps_to_flag)
        self.assertGreaterEqual(p.recommended_add, p.add - 1e-9)

    def test_refuel_time_follows_the_litres(self):
        p = self.plan(fuel_now=5.0)
        self.assertAlmostEqual(p.refuel_time, p.add / 2.5, places=6)

    def test_longer_stop_is_reflected_in_pit_loss(self):
        p = self.plan(fuel_now=5.0)
        self.assertAlmostEqual(p.pit_loss, 40.0 + p.stop_time, places=1)

    def test_a_tyre_change_adds_to_the_refuel_time(self):
        s = FuelSettings(fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0,
                         refuel_rate=2.5, pit_lane_loss=40.0, other_service_time=12.0,
                         pit_exit_fraction=0.0, pit_lane_fuel=0.0)
        p = self.plan(settings=s)
        self.assertAlmostEqual(p.stop_time, p.refuel_time + 12.0)

    def test_pit_exit_fraction_shortens_the_out_lap(self):
        s = FuelSettings(fuel_per_lap=4.0, reserve=0.0, pit_exit_fraction=0.25,
                         pit_lane_fuel=0.0)
        p = self.plan(settings=s)
        self.assertAlmostEqual(p.fuel_needed, (p.laps_after_stop - 0.25) * 4.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestSaveLapMargin(unittest.TestCase):
    """The other side of the knife edge: fuel you nearly did not need."""

    def test_reports_how_much_earlier_would_have_saved_a_lap(self):
        # I cross at 29.4 / 89.4 / 149.4 / 209.4; the leader's flag is at 150,
        # so I am sent out again having crossed just 0.6s too early.
        end = predict_race_end(0.0, 100.0, CarTiming(0.50, 60.0), CarTiming(0.51, 60.0))
        self.assertEqual(end.my_laps_remaining, 4)
        self.assertAlmostEqual(end.save_lap_threshold, 0.6, places=6)

    def test_the_two_margins_add_up_to_a_lap(self):
        end = predict_race_end(0.0, 100.0, CarTiming(0.50, 60.0), CarTiming(0.51, 60.0))
        self.assertAlmostEqual(end.buffer + end.save_lap_threshold, 60.0, places=6)

    def test_no_saving_available_on_your_final_lap(self):
        end = predict_race_end(0.0, 10.0, CarTiming(0.5, 60.0), CarTiming(0.5, 60.0))
        self.assertEqual(end.my_laps_remaining, 1)
        self.assertEqual(end.save_lap_threshold, float("inf"))


class TestLatestStop(unittest.TestCase):
    """How much longer you can stay out decides if this really is the last stop."""

    def setUp(self):
        self.s = FuelSettings(fuel_per_lap=4.0, tank_capacity=100.0,
                              pit_lane_fuel=0.0, pit_exit_fraction=0.0)

    def test_counts_whole_laps_the_tank_can_still_do(self):
        # On the line with 14 L at 4 L/lap: cross with 10, 6, 2 left, then dry.
        # So the third crossing is the last one you can pit on.
        self.assertEqual(latest_stop_crossing(14.0, 0.0, self.s), 3)

    def test_position_on_the_lap_is_taken_into_account(self):
        # Half a lap already done means only 2 L to reach the first crossing.
        self.assertEqual(latest_stop_crossing(14.0, 0.5, self.s), 4)
        self.assertEqual(latest_stop_crossing(12.0, 0.5, self.s), 3)

    def test_an_exact_fit_still_counts(self):
        # 14 L from half distance is exactly enough to reach the 4th crossing.
        self.assertEqual(latest_stop_crossing(14.0, 0.5, self.s), 4)

    def test_nearly_dry_means_pit_now(self):
        self.assertEqual(latest_stop_crossing(0.5, 0.9, self.s), 1)
        self.assertEqual(latest_stop_crossing(0.0, 0.5, self.s), 1)

    def test_pit_lane_fuel_is_reserved(self):
        s = FuelSettings(fuel_per_lap=4.0, pit_lane_fuel=2.5,
                         pit_exit_fraction=0.0)
        self.assertEqual(latest_stop_crossing(14.0, 0.0, s), 2)

    def test_plan_reports_it_and_flags_a_genuine_last_stop(self):
        p = plan_stop(
            now=0.0, time_remaining=600.0,
            leader=CarTiming(0.5, 60.0), me=CarTiming(0.0, 60.0),
            fuel_now=14.0, settings=self.s, sigma_leader=0.0, sigma_me=0.0,
            mc_runs=50, seed=2,
        )
        self.assertEqual(p.latest_possible_stop, 3)
        self.assertTrue(p.is_last_stop)

    def test_not_the_last_stop_when_the_tank_cannot_cover_the_rest(self):
        small = FuelSettings(fuel_per_lap=4.0, tank_capacity=8.0,
                             pit_lane_fuel=0.0, pit_exit_fraction=0.0)
        p = plan_stop(
            now=0.0, time_remaining=3600.0,
            leader=CarTiming(0.5, 60.0), me=CarTiming(0.0, 60.0),
            fuel_now=8.0, settings=small, sigma_leader=0.0, sigma_me=0.0,
            mc_runs=50, seed=2,
        )
        self.assertFalse(p.is_last_stop)




class TestExtraLapRule(unittest.TestCase):
    """Any chance of an extra lap, and the recommended load covers it."""

    S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                     refuel_rate=2.5, pit_exit_fraction=0.05, pit_lane_fuel=0.3)

    def plan(self, my_fraction, **kw):
        base = dict(now=0.0, time_remaining=2100.0,
                    leader=CarTiming(0.5, 210.0), me=CarTiming(my_fraction, 210.0),
                    fuel_now=25.0, settings=self.S, sigma_leader=2.5, sigma_me=2.5,
                    mc_runs=1500, seed=7)
        base.update(kw)
        return plan_stop(**base)

    def test_no_chance_means_the_exact_amount(self):
        p = self.plan(0.20)
        self.assertEqual(p.extra_lap_probability, 0.0)
        self.assertEqual(p.recommended_laps, p.laps_to_flag)
        self.assertFalse(p.extra_lap_covered)

    def test_a_small_chance_still_adds_the_lap(self):
        p = self.plan(0.70)
        self.assertTrue(0.0 < p.extra_lap_probability < 0.05)
        self.assertEqual(p.recommended_laps, p.laps_to_flag + 1)
        self.assertTrue(p.extra_lap_covered)
        self.assertAlmostEqual(p.recommended_add, p.add_one_more_lap)

    def test_whatever_the_confidence_level_says(self):
        for conf in (0.50, 0.75, 0.90, 0.99):
            p = self.plan(0.70, confidence=conf)
            self.assertEqual(p.recommended_laps, p.laps_to_flag + 1, conf)

    def test_confidence_can_only_push_higher_never_lower(self):
        base = self.plan(0.77, confidence=0.90)
        cautious = self.plan(0.77, confidence=0.999)
        self.assertGreater(base.extra_lap_probability, 0.0)
        self.assertGreaterEqual(base.recommended_laps, base.laps_to_flag + 1)
        self.assertGreaterEqual(cautious.recommended_laps, base.recommended_laps)

    def test_the_stop_is_timed_for_the_load_actually_taken(self):
        from lmufuel.strategy import service_time
        p = self.plan(0.77)
        self.assertGreater(p.recommended_add, p.add)
        _, stop_for_rec = service_time(p.recommended_add, self.S)
        self.assertAlmostEqual(p.pit_loss, self.S.pit_lane_loss + stop_for_rec, places=1)

    def test_a_tight_tank_is_still_the_last_stop_but_uncovered(self):
        probe = self.plan(0.70)
        cap = probe.fuel_at_stop + (probe.add + probe.add_one_more_lap) / 2.0
        tight = FuelSettings(fuel_per_lap=7.4, tank_capacity=cap, reserve=1.0,
                             refuel_rate=2.5, pit_exit_fraction=0.05,
                             pit_lane_fuel=0.3)
        p = self.plan(0.70, settings=tight)
        self.assertTrue(p.is_last_stop)
        self.assertTrue(p.recommended_limited)
        self.assertFalse(p.extra_lap_covered)


class TestDistributionGating(unittest.TestCase):
    """Odds are only offered when they mean something - and stay affordable."""

    S = FuelSettings(fuel_per_lap=4.3, tank_capacity=110.0)

    def plan(self, hours, **kw):
        return plan_stop(
            now=0.0, time_remaining=hours * 3600.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=60.0, settings=self.S,
            sigma_leader=1.6, sigma_me=2.2, mc_runs=800, seed=5, **kw
        )

    def test_odds_are_given_near_the_flag(self):
        p = self.plan(0.5)
        self.assertTrue(p.distribution_available)
        self.assertTrue(p.lap_probabilities)
        self.assertAlmostEqual(sum(p.lap_probabilities.values()), 1.0, places=6)

    def test_no_odds_claimed_hours_from_the_end(self):
        p = self.plan(24.0)
        self.assertFalse(p.distribution_available)
        self.assertEqual(p.lap_probabilities, {})
        self.assertTrue(any("too far out" in n for n in p.notes))

    def test_fuel_is_still_calculated_when_odds_are_skipped(self):
        p = self.plan(24.0)
        self.assertGreater(p.laps_to_flag, 25)
        self.assertEqual(p.recommended_laps, p.laps_to_flag)
        self.assertGreater(p.recommended_add, 0.0)

    def test_a_long_race_update_stays_cheap(self):
        import time
        t0 = time.perf_counter()
        self.plan(24.0)
        self.assertLess(time.perf_counter() - t0, 0.05)

    def test_the_threshold_is_configurable(self):
        self.assertTrue(self.plan(2.0, mc_max_laps=200).distribution_available)
        # Two hours on a 25-lap tank: not the last stop, so the cut-off holds.
        self.assertFalse(self.plan(2.0, mc_max_laps=2).distribution_available)

    def test_the_last_stop_gets_odds_past_the_threshold(self):
        # Half an hour on 60 of 110: this tank, or one stop, is the last.
        p = self.plan(0.5, mc_max_laps=2)
        self.assertTrue(p.distribution_available)
        self.assertTrue(p.lap_probabilities)


class TestRefuelOverhead(unittest.TestCase):
    """Crew time either side of the fill is a fixed cost, not a per-litre one."""

    S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                     refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                     pit_exit_fraction=0.0, pit_lane_fuel=0.0)

    def test_flow_time_matches_the_baseline_rate(self):
        from lmufuel.strategy import service_time
        # 0.4 s per 1%, so 40% takes 16s of flow plus 3s of crew work.
        fuelling, stop = service_time(40.0, self.S)
        self.assertAlmostEqual(fuelling, 40.0 / 2.5 + 3.0)
        self.assertAlmostEqual(stop, 19.0)

    def test_a_full_fill_is_about_forty_seconds_of_flow(self):
        from lmufuel.strategy import service_time
        fuelling, _ = service_time(100.0, self.S)
        self.assertAlmostEqual(fuelling - self.S.refuel_overhead, 40.0)

    def test_no_overhead_when_no_energy_is_taken(self):
        from lmufuel.strategy import service_time
        fuelling, stop = service_time(0.0, self.S)
        self.assertEqual(fuelling, 0.0)
        self.assertEqual(stop, 0.0)

    def test_tyres_follow_the_fill_and_absorb_none_of_it(self):
        from lmufuel.strategy import service_time
        s = FuelSettings(fuel_per_lap=7.4, refuel_rate=2.5, refuel_overhead=3.0,
                         other_service_time=12.0)
        fuelling, stop = service_time(20.0, s)
        self.assertAlmostEqual(fuelling, 11.0)
        self.assertAlmostEqual(stop, 23.0)

    def test_the_marginal_cost_of_one_more_lap_excludes_the_overhead(self):
        # The extra lap costs only the flow time for its energy: the crew
        # overhead is paid either way, so it must not inflate the comparison.
        p = plan_stop(
            now=0.0, time_remaining=2400.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=30.0, settings=self.S,
            sigma_leader=0.0, sigma_me=0.0, mc_runs=50, seed=3,
        )
        self.assertAlmostEqual(p.extra_lap_litres, 7.4, places=6)
        self.assertAlmostEqual(p.extra_lap_seconds, 7.4 / 2.5, places=6)

    def test_overhead_lengthens_the_stop_and_so_the_pit_loss(self):
        def loss(overhead):
            s = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                             refuel_rate=2.5, refuel_overhead=overhead,
                             pit_lane_loss=45.0, pit_exit_fraction=0.0,
                             pit_lane_fuel=0.0)
            return plan_stop(
                now=0.0, time_remaining=2400.0,
                leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
                fuel_now=30.0, settings=s, sigma_leader=0.0, sigma_me=0.0,
                mc_runs=50, seed=3,
            ).pit_loss
        self.assertAlmostEqual(loss(6.0) - loss(0.0), 6.0, places=1)


class TestAStopYouDoNotMakeCostsNothing(unittest.TestCase):
    """A stop that takes no fuel on is a stop you do not make.

    The timeline charged the pit lane anyway. On the last lap of a race -
    exactly where `add` falls to zero - that pushed the crossing from before
    the leader's flag to after it, and hid a lap that was still owed.
    """

    S = FuelSettings(fuel_per_lap=4.63, tank_capacity=100.0, reserve=1.0,
                     refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=36.4,
                     pit_exit_fraction=0.05, pit_lane_fuel=0.3)

    def plan(self, fuel_now):
        return plan_stop(
            now=1799.2, time_remaining=0.8,
            leader=CarTiming(0.8337, 123.78), me=CarTiming(0.8938, 141.20),
            fuel_now=fuel_now, settings=self.S,
            sigma_leader=2.0, sigma_me=2.0, mc_runs=600, seed=5)

    def test_no_fuel_needed_means_no_lane_time_in_the_timeline(self):
        p = self.plan(fuel_now=40.0)          # plenty to reach the flag
        self.assertEqual(p.add, 0.0)
        self.assertEqual(p.pit_loss, 0.0)

    def test_and_that_is_what_reveals_the_second_crossing(self):
        # The real frame: 0.8s of clock left, leader five sixths round. With
        # a phantom 36s stop my crossing lands after their flag and the app
        # calls it done on this one; without it the flag comes first and a
        # second crossing is owed.
        self.assertEqual(self.plan(fuel_now=40.0).laps_to_flag, 2)

    def test_being_short_says_so_instead_of_calling_it_done(self):
        # 1.77% with two crossings to make. The app used to report one
        # crossing, no fuel needed and a 0% risk; it now asks for the 4.4%
        # that two crossings actually cost.
        p = self.plan(fuel_now=1.77)
        self.assertEqual(p.laps_to_flag, 2)
        self.assertGreater(p.add, 4.0)

    def test_a_real_mid_race_stop_still_costs_the_lane(self):
        # Nothing about the ordinary case changes: a stop you are going to
        # make, half an hour from the flag, is charged for in full.
        p = plan_stop(
            now=0.0, time_remaining=1800.0,
            leader=CarTiming(0.4, 123.78), me=CarTiming(0.6, 141.20),
            fuel_now=20.0, settings=self.S,
            sigma_leader=2.0, sigma_me=2.0, mc_runs=400, seed=5)
        self.assertGreater(p.add, 0.0)
        self.assertGreaterEqual(p.pit_loss, 36.4)

    def test_the_decision_settles_rather_than_oscillating(self):
        # The two questions answer each other, so this must not depend on
        # how many times the loop happens to run.
        for fuel in (0.5, 1.77, 5.0, 12.0, 40.0, 90.0):
            with self.subTest(fuel=fuel):
                first = self.plan(fuel_now=fuel)
                again = self.plan(fuel_now=fuel)
                self.assertEqual(first.laps_to_flag, again.laps_to_flag)
                self.assertAlmostEqual(first.add, again.add, places=9)


class TestAfterYourLastStop(unittest.TestCase):
    """The app always plans the NEXT stop. Once there is not going to be one,
    the lane time it charges takes a lap off the count for the rest of the race.

    Real frame, four laps into the final stint: 22.97% aboard, 479s left,
    4.769%/lap. It reported four crossings to the flag; five were run. The
    29.3s of pit lane it was charging for a stop that never came is the
    whole of the difference.
    """

    S = FuelSettings(fuel_per_lap=4.769, tank_capacity=100.0, reserve=1.0,
                     refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=29.3,
                     pit_exit_fraction=0.05, pit_lane_fuel=0.3)

    def plan(self, fuel_now=22.97, **kw):
        base = dict(
            now=1320.6, time_remaining=479.4,
            leader=CarTiming(0.9425, 123.93), me=CarTiming(0.5924, 142.14),
            fuel_now=fuel_now, settings=self.S,
            sigma_leader=2.16, sigma_me=2.0, mc_runs=600, seed=5)
        base.update(kw)
        return plan_stop(**base)

    def test_a_tank_that_reaches_the_flag_means_no_stop_in_the_timeline(self):
        p = self.plan()
        self.assertEqual(p.pit_loss, 0.0)
        self.assertEqual(p.laps_to_flag, 5)       # it reported four

    def test_a_tank_that_does_not_still_plans_the_stop(self):
        # Half the energy: a stop is coming, and it costs the lane in full.
        p = self.plan(fuel_now=11.0)
        self.assertGreaterEqual(p.pit_loss, 29.3)
        self.assertGreater(p.add, 0.0)

    def test_the_answer_does_not_flicker_across_the_boundary(self):
        # Energy either side of "just enough" must not bounce the count.
        counts = [self.plan(fuel_now=f).laps_to_flag
                  for f in (30.0, 26.0, 24.0, 23.0, 22.97)]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertLessEqual(max(counts) - min(counts), 1)

    # Frames down that final stint, from the log, with the laps that were
    # actually run from each. 1504 is a knife edge: the model puts my
    # crossing 0.4s after the leader's flag where it fell 8s before, which
    # is a third of a percent over five minutes and about as close as a
    # median lap time can be held. So what is required of every frame is
    # not the point estimate but the LOAD - `recommended_laps` has to cover
    # what was run, which is the promise the driver actually relies on.
    STINT = [
        #   now,  remaining, my frac, ld frac, energy, laps run
        (1320.6, 479.4, 0.5924, 0.9425, 22.97, 5),
        (1401.0, 399.0, 0.0338, 0.5952, 20.23, 4),
        (1504.2, 295.8, 0.7598, 0.4353, 16.81, 4),
        (1602.6, 197.4, 0.4527, 0.2128, 13.39, 3),
        (1702.4,  97.6, 0.1638, 0.0274,  9.86, 2),
    ]

    def stint_plans(self):
        for now, left, mf, lf, fuel, truth in self.STINT:
            yield now, truth, self.plan(
                fuel_now=fuel, now=now, time_remaining=left,
                me=CarTiming(mf, 142.14), leader=CarTiming(lf, 123.93))

    def test_the_load_covers_the_laps_that_were_run(self):
        for now, truth, p in self.stint_plans():
            with self.subTest(now=now):
                self.assertGreaterEqual(p.recommended_laps, truth)

    def test_and_no_stop_is_charged_anywhere_down_it(self):
        for now, _truth, p in self.stint_plans():
            with self.subTest(now=now):
                self.assertEqual(p.pit_loss, 0.0)

    def test_the_count_is_right_or_the_odds_say_it_is_close(self):
        for now, truth, p in self.stint_plans():
            with self.subTest(now=now):
                if p.laps_to_flag != truth:
                    self.assertEqual(p.laps_to_flag, truth - 1)
                    self.assertGreater(p.extra_lap_probability, 0.10)


class TestTheOddsIncludeTheStops(unittest.TestCase):
    """From the first real race: "<1%" on a race that went one lap longer.

    Lap-time scatter is a few seconds either way. A stop is forty, and the
    leader's stop count was a guess. Odds built from the scatter alone are
    odds on the wrong thing, and these pin the two inputs that were missing.
    """

    S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                     refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                     pit_exit_fraction=0.05, pit_lane_fuel=0.3)

    def plan(self, leader=None, settings=None, **kw):
        base = dict(
            now=0.0, time_remaining=2100.0,
            leader=leader or CarTiming(0.5, 210.0), me=CarTiming(0.70, 210.0),
            fuel_now=25.0, settings=settings or self.S,
            sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7,
        )
        base.update(kw)
        return plan_stop(**base)

    def test_scatter_on_the_lane_time_widens_the_odds(self):
        from dataclasses import replace
        exact = self.plan()
        loose = self.plan(settings=replace(self.S, pit_loss_sigma=8.0))
        # Same expected count; more of the probability is off it.
        self.assertEqual(exact.laps_to_flag, loose.laps_to_flag)
        self.assertGreater(loose.extra_lap_probability, exact.extra_lap_probability)

    def test_no_scatter_means_the_same_odds_as_before(self):
        # The pure maths trusts the figure unless told otherwise, so every
        # scenario the older tests were tuned on is unchanged.
        common = dict(now=0.0, time_remaining=2100.0,
                      leader=CarTiming(0.5, 210.0), me=CarTiming(0.70, 210.0),
                      sigma_leader=2.5, sigma_me=2.5,
                      my_stop_delays={1: 75.0}, runs=600, seed=3)
        self.assertEqual(lap_count_distribution(**common),
                         lap_count_distribution(sigma_pit_loss=0.0, **common))

    def test_an_unknown_leader_stop_is_treated_as_a_coin_flip(self):
        # Here the leader's flag lands 30-odd seconds after my crossing, so
        # one more stop for them - fifty seconds - sends me round again.
        # If the odds do not carry that, they read as near-certain: the
        # exact failure this test exists for.
        known = CarTiming(0.5, 210.0, pit_stops_remaining=0, pit_loss=50.0)
        unknown = CarTiming(0.5, 210.0, pit_stops_remaining=0, pit_loss=50.0,
                            pit_stops_uncertain=True)
        sure = self.plan(leader=known)
        unsure = self.plan(leader=unknown)
        self.assertEqual(sure.laps_to_flag, unsure.laps_to_flag)
        self.assertLess(sure.extra_lap_probability, 0.10)
        self.assertGreater(unsure.extra_lap_probability, 0.30)
        # ...and the safe load covers it, as any chance above zero must.
        self.assertEqual(unsure.recommended_laps, unsure.laps_to_flag + 1)

    def test_the_guess_is_named_in_the_notes(self):
        unknown = CarTiming(0.5, 210.0, pit_stops_remaining=0, pit_loss=50.0,
                            pit_stops_uncertain=True)
        notes = " ".join(self.plan(leader=unknown).notes)
        self.assertIn("leader's remaining stops in doubt", notes)
        self.assertIn("coin flip", notes)
        self.assertNotIn("in doubt", " ".join(self.plan().notes))

    def test_the_guess_does_not_apply_when_i_lead(self):
        me_leading = CarTiming(0.70, 210.0, pit_stops_uncertain=True)
        p = self.plan(leader=me_leading, me=me_leading, i_am_leader=True)
        self.assertEqual(p.extra_lap_probability, 0.0)
        self.assertNotIn("unknown", " ".join(p.notes))

    def test_a_stop_that_cannot_flip_the_count_costs_nothing(self):
        # The leader's extra stop lands inside a buffer that can absorb it:
        # I am at 0.30, so my crossing is well over a minute clear of their
        # flag. The coin flip then changes nothing, and RISKY stays honest.
        far = CarTiming(0.5, 210.0, pit_stops_remaining=0, pit_loss=50.0,
                        pit_stops_uncertain=True)
        p = self.plan(leader=far, me=CarTiming(0.30, 210.0))
        self.assertLess(p.extra_lap_probability, 0.05)
