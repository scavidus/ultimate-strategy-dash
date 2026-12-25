"""Tests for turning a live telemetry stream into planning numbers."""
import unittest

from usd.estimator import (ConsumptionTracker, Estimator, PaceTracker,
                           estimate_remaining_stops, normal_from_opening)
from usd.model import CarSnapshot, Snapshot

TRACK = 5000.0


def car(slot=0, laps=0, dist=0.0, last=-1.0, pits=False, player=False, place=1, best=-1.0):
    return CarSnapshot(
        slot_id=slot, laps_completed=laps, lap_distance=dist, last_lap_time=last,
        in_pits=pits, is_player=player, place_overall=place, best_lap_time=best,
        driver=f"driver{slot}",
    )


class TestPaceTracker(unittest.TestCase):
    def test_median_of_recent_laps(self):
        t = PaceTracker()
        t.update(car(laps=1))
        for i, lap in enumerate([90.0, 91.0, 92.0], start=2):
            t.update(car(laps=i, last=lap))
        self.assertAlmostEqual(t.pace, 91.0)

    def test_the_opening_lap_only_stands_in(self):
        t = PaceTracker()
        t.update(car(laps=0))
        t.update(car(laps=1, last=99.0))
        self.assertLess(t.pace, 99.0)           # less what a start costs
        t.update(car(laps=2, last=90.0))
        self.assertAlmostEqual(t.pace, 90.0)

    def test_an_opening_lap_costs_more_further_back(self):
        """Taken as the pace, it left the lap count two or three short."""
        paces = [normal_from_opening(120.0, place) for place in (1, 4, 10, 30)]
        self.assertEqual(paces, sorted(paces, reverse=True))
        self.assertTrue(all(100.0 < p < 116.0 for p in paces), paces)
        # No place known: the least, and a short lap loses no more than a share.
        self.assertEqual(normal_from_opening(120.0, 0), paces[0])
        self.assertGreaterEqual(normal_from_opening(60.0, 30), 51.0)

    def test_pit_lap_is_excluded(self):
        t = PaceTracker()
        t.update(car(laps=0))
        t.update(car(laps=0, pits=True))          # dives into the pits
        t.update(car(laps=1, last=150.0))         # slow in-lap: must be ignored
        t.update(car(laps=2, last=90.0))
        t.update(car(laps=3, last=91.0))
        self.assertNotIn(150.0, list(t.laps))
        self.assertLess(t.pace, 100.0)

    def test_traffic_lap_is_treated_as_an_outlier(self):
        t = PaceTracker()
        t.update(car(laps=0))
        for i, lap in enumerate([90.0, 90.5, 91.0, 130.0, 90.2], start=1):
            t.update(car(laps=i, last=lap))
        self.assertNotIn(130.0, t.clean_laps)
        self.assertLess(t.pace, 95.0)

    def test_sigma_reflects_consistency(self):
        steady, ragged = PaceTracker(), PaceTracker()
        steady.update(car(laps=0))
        ragged.update(car(laps=0))
        for i, lap in enumerate([90.0, 90.1, 90.0, 90.1, 90.0], start=1):
            steady.update(car(laps=i, last=lap))
        for i, lap in enumerate([90.0, 94.0, 88.0, 93.0, 89.0], start=1):
            ragged.update(car(laps=i, last=lap))
        self.assertLess(steady.sigma, ragged.sigma)

    def test_stint_length_from_observed_stops(self):
        t = PaceTracker()
        t.update(car(laps=0))
        for lap in range(1, 40):
            t.update(car(laps=lap, last=90.0, pits=lap in (12, 24, 36)))
        self.assertEqual(t.stint_laps, 12)

    def test_no_stint_estimate_from_a_single_stop(self):
        t = PaceTracker()
        t.update(car(laps=0))
        t.update(car(laps=10, pits=True))
        self.assertIsNone(t.stint_laps)


class TestConsumptionTracker(unittest.TestCase):
    def test_burn_per_lap_is_the_median_drop(self):
        f = ConsumptionTracker()
        fuel = 100.0
        f.update(car(laps=0), fuel)
        for lap in range(1, 5):
            fuel -= 4.0
            f.update(car(laps=lap), fuel)
        self.assertAlmostEqual(f.per_lap, 4.0)

    def test_refuelling_does_not_poison_the_average(self):
        f = ConsumptionTracker()
        f.update(car(laps=0), 20.0)
        f.update(car(laps=1), 16.0)
        f.update(car(laps=2, pits=True), 90.0)    # refuelled
        f.update(car(laps=3), 86.0)
        f.update(car(laps=4), 82.0)
        self.assertAlmostEqual(f.per_lap, 4.0)

    def test_no_estimate_before_a_lap_is_complete(self):
        f = ConsumptionTracker()
        f.update(car(laps=0), 50.0)
        self.assertIsNone(f.per_lap)


class TestRemainingStops(unittest.TestCase):
    def test_none_when_the_stint_reaches_the_flag(self):
        self.assertEqual(estimate_remaining_stops(8, 2, 20), 0)

    def test_one_stop_mid_stint(self):
        self.assertEqual(estimate_remaining_stops(15, 10, 20), 1)

    def test_several_stops_in_a_long_run(self):
        self.assertEqual(estimate_remaining_stops(60, 0, 20), 2)

    def test_unknown_stint_means_no_guess(self):
        self.assertEqual(estimate_remaining_stops(60, 0, None), 0)


class TestLapFraction(unittest.TestCase):
    """The bug that cost a race: a lap fraction that saturates at 1.0.

    The leader was reported as being at the line for fifteen seconds before
    they reached it, because the fraction was time-into-lap over their LAST
    lap time and the lap they were on was slower. Their flag was therefore
    predicted early, our lap count came out one short, and the simulation -
    starting from the same figure - called it a certainty.
    """

    def car(self, into, last=-1.0, dist=0.0):
        return CarSnapshot(slot_id=1, time_into_lap=into, last_lap_time=last,
                           lap_distance=dist)

    def test_it_is_time_into_the_lap_over_the_cars_pace(self):
        from usd.estimator import lap_fraction_of
        self.assertAlmostEqual(lap_fraction_of(self.car(103.2), 7000.0, 123.78),
                               103.2 / 123.78, places=6)

    def test_a_slow_lap_does_not_pin_the_car_at_the_line(self):
        # The real numbers: 103.2s into a lap on a 123.78s pace is five
        # sixths round, not finished. Over the previous lap's 121.2s the old
        # way gave 0.85 and kept climbing to 1.0 with 20s still to run.
        from usd.estimator import lap_fraction_of
        frac = lap_fraction_of(self.car(103.2, last=121.2), 7000.0, 123.78)
        self.assertLess(frac, 0.85)
        remaining = (1 - frac) * 123.78
        self.assertGreater(remaining, 15.0)      # the 16s that cost the race

    def test_a_car_genuinely_overdue_still_reads_as_imminent(self):
        from usd.estimator import lap_fraction_of
        self.assertEqual(lap_fraction_of(self.car(200.0), 7000.0, 123.78), 1.0)

    def test_without_a_pace_it_falls_back_to_distance(self):
        from usd.estimator import lap_fraction_of
        self.assertAlmostEqual(
            lap_fraction_of(self.car(-1.0, dist=3500.0), 7000.0, None),
            0.5, places=6)

    def test_without_either_it_is_zero_rather_than_a_guess(self):
        from usd.estimator import lap_fraction_of
        self.assertEqual(lap_fraction_of(self.car(-1.0), 0.0, None), 0.0)


class TestTheRaceThatRanDry(unittest.TestCase):
    """The exact frame from the log, end to end.

    elapsed 1799.2, 0.8s of clock left. The app said one crossing to the
    flag at 0% risk; the leader crossed at 1822s, after my 1815s crossing,
    so a second was owed. These are the real figures from that race.
    """

    def plan_from(self, leader_into_lap):
        from usd.estimator import lap_fraction_of
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        me = CarSnapshot(slot_id=9, time_into_lap=126.2)
        leader = CarSnapshot(slot_id=1, time_into_lap=leader_into_lap)
        return plan_stop(
            now=1799.2, time_remaining=0.8,
            leader=CarTiming(lap_fraction_of(leader, 6981.6, 123.78), 123.78),
            me=CarTiming(lap_fraction_of(me, 6981.6, 141.20), 141.20),
            fuel_now=1.77,
            settings=FuelSettings(fuel_per_lap=4.63, tank_capacity=100.0,
                                  reserve=1.0, refuel_rate=2.5),
            sigma_leader=2.0, sigma_me=2.0, mc_runs=800, seed=5)

    def test_the_real_figures_now_call_for_two_crossings(self):
        p = self.plan_from(103.2)
        self.assertEqual(p.laps_to_flag, 2)

    def test_the_old_saturated_fraction_is_what_said_one(self):
        # 0.9481 was what the app had: time into lap over a 108.9s "last
        # lap". Feeding that same number straight in reproduces the miss.
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(
            now=1799.2, time_remaining=0.8,
            leader=CarTiming(0.9481, 123.78), me=CarTiming(0.9119, 141.20),
            fuel_now=1.77,
            settings=FuelSettings(fuel_per_lap=4.63, tank_capacity=100.0,
                                  reserve=1.0, refuel_rate=2.5),
            sigma_leader=2.0, sigma_me=2.0, mc_runs=800, seed=5)
        self.assertEqual(p.laps_to_flag, 1)        # the race-losing answer


class TestLeaderStopsBasis(unittest.TestCase):
    """The plan has to be told whether the leader's stop count is a guess."""

    def race(self, leader_pit_laps=(), override=None, laps=30):
        e = Estimator()
        for lap in range(laps):
            e.update(Snapshot(
                session_elapsed=lap * 90.0, session_time_remaining=3600.0,
                track_length=TRACK, virtual_energy=100.0 - lap * 2.0,
                fuel_ratio=0.83, fuel=(100.0 - lap * 2.0) * 0.83,
                cars=[car(slot=1, laps=lap, last=90.0 if lap else -1, place=1,
                          pits=lap in leader_pit_laps),
                      car(slot=2, laps=lap, last=90.0 if lap else -1, place=5,
                          player=True)],
            ))
        return e.estimate(leader_stops_override=override)

    def test_nothing_seen_is_a_guess_not_a_zero(self):
        est = self.race()
        self.assertEqual(est.leader_stops_estimated, 0)
        self.assertEqual(est.leader_stops_basis, "guess")
        self.assertTrue(est.leader_stops_uncertain)

    def test_one_stop_seen_is_still_a_guess(self):
        # A stint length takes two visits to measure.
        est = self.race(leader_pit_laps=(12,))
        self.assertEqual(est.leader_stops_basis, "guess")
        self.assertEqual(est.leader_laps_since_stop, 29 - 12)

    def test_two_stops_seen_make_it_an_estimate(self):
        est = self.race(leader_pit_laps=(10, 20))
        self.assertEqual(est.leader_stops_basis, "stints")
        self.assertFalse(est.leader_stops_uncertain)

    def test_a_setting_overrides_everything(self):
        est = self.race(override=1)
        self.assertEqual(est.leader_stops_estimated, 1)
        self.assertEqual(est.leader_stops_basis, "set")
        self.assertFalse(est.leader_stops_uncertain)

    def test_leading_yourself_is_never_uncertain(self):
        e = Estimator()
        for lap in range(6):
            e.update(Snapshot(
                session_elapsed=lap * 90.0, session_time_remaining=3600.0,
                track_length=TRACK, virtual_energy=100.0 - lap * 2.0,
                cars=[car(slot=2, laps=lap, last=90.0 if lap else -1, place=1,
                          player=True)],
            ))
        est = e.estimate()
        self.assertTrue(est.i_am_leader)
        self.assertFalse(est.leader_stops_uncertain)


class TestEstimator(unittest.TestCase):
    RATIO = 0.83

    def snap(self, lap, energy, my_dist=0.0, ld_dist=0.0, remaining=3600.0,
             ve=True, ratio=True):
        """A frame of a race where the player is running on virtual energy."""
        return Snapshot(
            session_elapsed=lap * 90.0, session_time_remaining=remaining,
            track_length=TRACK,
            fuel=energy * self.RATIO,
            fuel_capacity=100.0 * self.RATIO,
            virtual_energy=energy if ve else None,
            fuel_ratio=self.RATIO if ratio else None,
            cars=[
                car(slot=1, laps=lap, dist=ld_dist, last=90.0 if lap else -1, place=1),
                car(slot=2, laps=lap, dist=my_dist, last=90.0 if lap else -1,
                    place=5, player=True),
            ],
        )

    def test_learns_pace_and_energy_then_reports_ready(self):
        e = Estimator()
        ve = 100.0
        for lap in range(0, 6):
            e.update(self.snap(lap, ve))
            ve -= 7.4
        est = e.estimate()
        self.assertTrue(est.ok, est.reason)
        self.assertAlmostEqual(est.energy_per_lap, 7.4, places=3)
        self.assertAlmostEqual(est.my_pace, 90.0)
        self.assertAlmostEqual(est.leader_pace, 90.0)

    def test_litres_are_tracked_alongside_energy(self):
        e = Estimator()
        ve = 100.0
        for lap in range(0, 6):
            e.update(self.snap(lap, ve))
            ve -= 7.4
        est = e.estimate()
        self.assertAlmostEqual(est.fuel_per_lap, 7.4 * self.RATIO, places=3)
        self.assertAlmostEqual(est.energy, ve + 7.4, places=3)

    def test_energy_is_derived_from_litres_when_the_game_reports_no_ve(self):
        # Shared memory gives litres only; the tank size bridges the gap.
        e = Estimator()
        ve = 100.0
        for lap in range(0, 6):
            e.update(self.snap(lap, ve, ve=False, ratio=False))
            ve -= 7.4
        est = e.estimate()
        self.assertTrue(est.ok, est.reason)
        self.assertAlmostEqual(est.energy_per_lap, 7.4, places=3)
        self.assertEqual(est.ratio_source, "inferred")

    def test_without_ve_or_a_ratio_it_says_so_rather_than_guessing(self):
        e = Estimator()
        s = self.snap(1, 50.0, ve=False, ratio=False)
        s.fuel_capacity = 0.0          # nothing left to infer a ratio from
        e.update(s)
        est = e.estimate()
        self.assertFalse(est.ok)
        self.assertIn("virtual energy", est.reason)

    def test_ratio_is_inferred_from_the_tank_size(self):
        e = Estimator()
        e.update(self.snap(1, 90.0, ve=False, ratio=False))
        est = e.estimate()
        self.assertAlmostEqual(est.fuel_ratio, self.RATIO, places=3)
        self.assertEqual(est.ratio_source, "inferred")

    def test_seeing_ve_and_litres_together_pins_the_ratio(self):
        e = Estimator()
        for lap in range(0, 5):
            e.update(self.snap(lap, 80.0 - lap * 7.4))
        est = e.estimate()
        self.assertAlmostEqual(est.fuel_ratio, self.RATIO, places=3)
        self.assertIn(est.ratio_source, ("observed", "telemetry"))

    def test_reports_what_it_is_still_missing(self):
        e = Estimator()
        e.update(self.snap(0, 100.0))
        est = e.estimate()
        self.assertFalse(est.ok)
        self.assertIn("energy/lap", est.reason)

    def test_lap_fraction_comes_from_track_length(self):
        e = Estimator()
        e.update(self.snap(1, 100.0, my_dist=2500.0, ld_dist=1000.0))
        est = e.estimate()
        self.assertAlmostEqual(est.my_fraction, 0.5)
        self.assertAlmostEqual(est.leader_fraction, 0.2)

    def test_detects_when_i_am_the_leader(self):
        e = Estimator()
        s = self.snap(1, 100.0)
        s.cars = [car(slot=2, laps=1, last=90.0, place=1, player=True)]
        e.update(s)
        self.assertTrue(e.estimate().i_am_leader)

    def test_leader_is_class_agnostic(self):
        # A faster class leads overall; my GT3 car is P5 but the flag is theirs.
        e = Estimator()
        s = self.snap(1, 100.0)
        s.cars[0].car_class = "Hypercar"
        s.cars[1].car_class = "LMGT3"
        e.update(s)
        est = e.estimate()
        self.assertEqual(est.leader_class, "Hypercar")
        self.assertEqual(est.my_class, "LMGT3")

    def test_refuel_rate_is_learned_from_a_stop(self):
        e = Estimator(default_refuel_rate=3.0)
        # Rolling, then stationary with the hose in: 12% of energy over 4s.
        e.update(self.snap(10, 20.0))
        for i, (t, ve) in enumerate(
            [(0.0, 20.0), (1.0, 23.0), (2.0, 26.0), (3.0, 29.0), (4.0, 32.0)]
        ):
            s = self.snap(11, ve)
            s.session_elapsed = 1000.0 + t
            s.cars[1].in_pits = True
            e.update(s)
        rolling = self.snap(12, 32.0)
        rolling.session_elapsed = 1010.0
        e.update(rolling)
        est = e.estimate()
        self.assertTrue(est.refuel_measured)
        self.assertAlmostEqual(est.refuel_rate, 3.0, places=1)

    def test_refuel_rate_falls_back_to_the_configured_estimate(self):
        e = Estimator(default_refuel_rate=2.6)
        e.update(self.snap(1, 100.0))
        est = e.estimate()
        self.assertFalse(est.refuel_measured)
        self.assertAlmostEqual(est.refuel_rate, 2.6)


if __name__ == "__main__":
    unittest.main()


class TestPartialLapOnJoin(unittest.TestCase):
    """Joining mid-lap must not be measured as a full lap of fuel."""

    def test_first_partial_lap_is_discarded(self):
        f = ConsumptionTracker()
        f.update(car(laps=40), 50.0)      # halfway round when we start watching
        f.update(car(laps=41), 48.0)      # only half a lap of burn: not a sample
        f.update(car(laps=42), 44.0)
        f.update(car(laps=43), 40.0)
        self.assertNotIn(2.0, list(f.burns))
        self.assertAlmostEqual(f.per_lap, 4.0)

    def test_still_needs_two_crossings_before_reporting(self):
        f = ConsumptionTracker()
        f.update(car(laps=40), 50.0)
        f.update(car(laps=41), 48.0)
        self.assertIsNone(f.per_lap)


class TestProvisionalEstimate(unittest.TestCase):
    """A first figure from the lap in progress, so you are not blind for two."""

    def tracker(self):
        t = ConsumptionTracker()
        t.update(car(laps=40), 50.0)      # joined mid-lap
        t.update(car(laps=41), 46.0)      # first crossing: baseline only
        return t

    def test_nothing_before_the_baseline_crossing(self):
        t = ConsumptionTracker()
        t.update(car(laps=40), 50.0)
        self.assertIsNone(t.provisional(0.8))

    def test_too_early_in_the_lap_to_say(self):
        t = self.tracker()
        t.update(car(laps=41), 45.3)
        self.assertIsNone(t.provisional(0.10))

    def test_a_part_lap_reading_is_extrapolated(self):
        t = self.tracker()
        t.update(car(laps=41), 42.3)       # 3.7 used, half a lap done
        self.assertAlmostEqual(t.provisional(0.5), 7.4, places=6)

    def test_a_real_measurement_supersedes_it(self):
        t = self.tracker()
        t.update(car(laps=42), 38.6)       # a full lap measured: 7.4
        t.update(car(laps=42), 36.0)
        self.assertAlmostEqual(t.per_lap, 7.4, places=6)
        self.assertIsNone(t.provisional(0.8))

    def test_a_lap_through_the_pits_is_not_extrapolated(self):
        t = self.tracker()
        t.update(car(laps=41, pits=True), 46.0)
        t.update(car(laps=41), 42.3)
        self.assertIsNone(t.provisional(0.5))

    def test_refuelling_mid_lap_does_not_produce_a_negative(self):
        t = self.tracker()
        t.update(car(laps=41), 90.0)       # topped up
        self.assertIsNone(t.provisional(0.5))

    def test_the_estimator_offers_it_and_flags_it(self):
        e = Estimator()
        TRACK = 5000.0
        def snap(lap, ve, dist):
            return Snapshot(
                session_elapsed=lap * 200.0, session_time_remaining=3600.0,
                track_length=TRACK, fuel=ve * 0.84, virtual_energy=ve,
                fuel_is_reported=True, fuel_ratio=0.84,
                cars=[car(slot=1, laps=lap, dist=dist, last=200.0, place=1),
                      car(slot=2, laps=lap, dist=dist, last=210.0, place=2,
                          player=True)],
            )
        e.update(snap(40, 50.0, 2000.0))
        e.update(snap(41, 46.0, 0.0))          # crossing: baseline
        e.update(snap(41, 42.3, 2500.0))       # half a lap later
        est = e.estimate()
        self.assertTrue(est.energy_provisional)
        self.assertAlmostEqual(est.energy_per_lap, 7.4, places=5)

    def test_the_flag_clears_once_a_full_lap_is_measured(self):
        e = Estimator()
        TRACK = 5000.0
        def snap(lap, ve, dist):
            return Snapshot(
                session_elapsed=lap * 200.0, session_time_remaining=3600.0,
                track_length=TRACK, fuel=ve * 0.84, virtual_energy=ve,
                fuel_is_reported=True, fuel_ratio=0.84,
                cars=[car(slot=1, laps=lap, dist=dist, last=200.0, place=1),
                      car(slot=2, laps=lap, dist=dist, last=210.0, place=2,
                          player=True)],
            )
        for lap, ve, dist in [(40, 50.0, 2000.0), (41, 46.0, 0.0),
                              (41, 42.3, 2500.0), (42, 38.6, 0.0)]:
            e.update(snap(lap, ve, dist))
        est = e.estimate()
        self.assertFalse(est.energy_provisional)
        self.assertAlmostEqual(est.energy_per_lap, 7.4, places=5)
