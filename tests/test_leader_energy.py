"""Reading the leader's remaining stops off their own energy.

Before this, the stop count came from their observed stint length, which
needs to have seen them pit TWICE - never, in a sprint race. So it was a
guess, and the odds carried one more stop as a coin flip on every race,
which made RISKY unofferable. Their tank says the answer directly.
"""
import math
import unittest

from usd.estimator import (LEADER_POOL, STOP_MARGIN_IN_DOUBT, Estimator,
                           saves_it_home,
                               stops_from_energy)
from usd.model import CarSnapshot, Snapshot

TRACK = 7000.0


class TestTheSum(unittest.TestCase):
    def test_enough_in_the_tank_is_no_stop(self):
        # 60% left, 5%/lap, 10 laps to run: 50 needed, 10 laps spare energy.
        stops, margin = stops_from_energy(60.0, 5.0, 10.0)
        self.assertEqual(stops, 0)
        self.assertAlmostEqual(margin, 2.0)

    def test_short_of_it_is_one_stop(self):
        stops, margin = stops_from_energy(20.0, 5.0, 10.0)
        self.assertEqual(stops, 1)
        self.assertAlmostEqual(margin, -6.0)

    def test_a_long_way_short_is_more_than_one(self):
        # 30 laps at 5% is 150%: one full tank is not enough on top of 20.
        self.assertEqual(stops_from_energy(20.0, 5.0, 30.0)[0], 2)

    def test_exactly_enough_is_no_stop_and_no_margin(self):
        stops, margin = stops_from_energy(50.0, 5.0, 10.0)
        self.assertEqual(stops, 0)
        self.assertAlmostEqual(margin, 0.0)

    def test_it_says_nothing_without_a_burn_rate(self):
        self.assertEqual(stops_from_energy(50.0, 0.0, 10.0), (0, float("inf")))
        self.assertEqual(stops_from_energy(50.0, 5.0, 0.0), (0, float("inf")))


def car(slot, place, laps, energy, frac=0.0, pits=False, player=False):
    return CarSnapshot(
        slot_id=slot, place_overall=place, laps_completed=laps,
        lap_fraction_direct=frac, last_lap_time=100.0 if laps else -1.0,
        in_pits=pits, is_player=player, energy_pct=energy,
        driver=f"driver{slot}", car_class="Hypercar" if place == 1 else "LMGT3")


class TestFromTheStream(unittest.TestCase):
    """Fed frames, the estimator should work it out without a single pit stop."""

    def race(self, laps=8, leader_burn=6.0, leader_start=100.0,
             remaining=600.0, energy=True, leader_places=(1,)):
        e = Estimator()
        for lap in range(laps):
            leader_ve = max(0.0, leader_start - leader_burn * lap)
            cars = [
                car(1, 1, lap, leader_ve if energy else None),
                car(9, 6, lap, 50.0 - 4.0 * lap, player=True),
            ]
            # Pad the field so LEADER_POOL has something to exclude.
            for slot in range(2, 6):
                cars.insert(1, car(slot, slot, lap, 80.0 - 3.0 * lap))
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=remaining,
                track_length=TRACK, virtual_energy=50.0 - 4.0 * lap,
                fuel_ratio=0.83, fuel=(50.0 - 4.0 * lap) * 0.83,
                cars=cars))
        return e.estimate()

    def test_the_burn_is_measured_without_them_ever_pitting(self):
        est = self.race()
        self.assertEqual(est.leader_stops_basis, "energy")
        self.assertAlmostEqual(est.leader_energy_per_lap, 6.0, places=3)
        self.assertGreaterEqual(est.leader_energy_laps, 2)

    def test_a_leader_with_plenty_is_called_as_no_stop(self):
        # 600s left at 100s laps is 6 laps; 52% in hand at 6%/lap covers it.
        est = self.race(leader_start=100.0, leader_burn=6.0, remaining=600.0)
        self.assertEqual(est.leader_stops_estimated, 0)
        self.assertGreater(est.leader_stop_margin_laps, STOP_MARGIN_IN_DOUBT)
        self.assertFalse(est.leader_stops_uncertain)

    def test_a_leader_who_cannot_reach_the_flag_is_called_as_stopping(self):
        est = self.race(leader_start=60.0, leader_burn=6.0, remaining=3000.0)
        self.assertGreaterEqual(est.leader_stops_estimated, 1)
        self.assertLess(est.leader_stop_margin_laps, 0.0)
        self.assertFalse(est.leader_stops_uncertain)

    def test_a_close_call_stays_in_doubt(self):
        # Tuned so the leader lands within a fraction of a lap of the flag:
        # 80% at the start, seven laps at 6% leaves 38, and the six laps to
        # the flag cost 36 - a third of a lap in hand. That is exactly when
        # a coin flip IS the honest answer, and it must survive.
        est = self.race(leader_start=80.0, leader_burn=6.0, remaining=600.0)
        self.assertLess(abs(est.leader_stop_margin_laps), STOP_MARGIN_IN_DOUBT)
        self.assertTrue(est.leader_stops_uncertain)

    def test_a_little_short_is_saved_and_far_short_is_not(self):
        """The front five of 700 result files (25 Dec 2026)."""
        self.assertGreater(saves_it_home(1, -0.2, 20.0), 0.9)
        self.assertAlmostEqual(saves_it_home(1, -2.0, 20.2), 0.48, delta=0.02)
        self.assertEqual(saves_it_home(1, -5.0, 20.0), 0.0)
        self.assertEqual(saves_it_home(2, -0.2, 20.0), 0.0)     # two stops short
        self.assertEqual(saves_it_home(0, 0.4, 20.0), 0.0)      # not short at all
        self.assertEqual(saves_it_home(1, -math.inf, 0.0), 0.0)
        chances = [saves_it_home(1, -m / 10, 20.0) for m in range(1, 50)]
        self.assertEqual(chances, sorted(chances, reverse=True))

    def test_it_still_reads_the_tank_once_the_clock_has_run_out(self):
        # Found by running the simulator to the flag: gating this on the
        # clock still running sent it back to a guess for the closing laps,
        # with the answer sitting in the leader's tank the whole time. A
        # timed race ends on their first crossing at or after zero, so an
        # expired clock means they are on their last lap - not that there
        # are no laps left to cost.
        est = self.race(leader_start=100.0, leader_burn=6.0, remaining=0.0)
        self.assertEqual(est.leader_stops_basis, "energy")
        self.assertEqual(est.leader_stops_estimated, 0)

    def test_a_leader_out_of_energy_on_the_final_lap_still_reads_as_stopping(self):
        est = self.race(leader_start=44.0, leader_burn=6.0, remaining=0.0)
        self.assertEqual(est.leader_stops_basis, "energy")
        self.assertAlmostEqual(est.leader_energy, 2.0, places=3)
        self.assertEqual(est.leader_stops_estimated, 1)

    def test_without_per_car_energy_it_falls_back_to_the_old_guess(self):
        est = self.race(energy=False)
        self.assertEqual(est.leader_stops_basis, "guess")
        self.assertIsNone(est.leader_energy)
        self.assertTrue(est.leader_stops_uncertain)

    def test_setting_it_by_hand_still_wins(self):
        e = Estimator()
        for lap in range(8):
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=600.0,
                track_length=TRACK, virtual_energy=50.0, fuel_ratio=0.83,
                cars=[car(1, 1, lap, 100.0 - 6.0 * lap),
                      car(9, 6, lap, 50.0, player=True)]))
        est = e.estimate(leader_stops_override=1)
        self.assertEqual(est.leader_stops_basis, "set")
        self.assertEqual(est.leader_stops_estimated, 1)
        self.assertFalse(est.leader_stops_uncertain)

    def test_only_the_front_of_the_field_is_tracked(self):
        self.race()
        # Slots 1..5 are the top five; the player sits sixth and is not.
        e = Estimator()
        for lap in range(6):
            cars = [car(slot, slot, lap, 90.0 - 5.0 * lap) for slot in range(1, 8)]
            cars[6] = car(7, 7, lap, 90.0 - 5.0 * lap, player=True)
            e.update(Snapshot(session_elapsed=lap * 100.0,
                              session_time_remaining=600.0, track_length=TRACK,
                              virtual_energy=50.0, cars=cars))
        tracked = sorted(e.car_energy)
        self.assertEqual(tracked, list(range(1, LEADER_POOL + 1)))

    def test_a_new_leader_is_already_being_watched(self):
        # The flag goes to whoever is P1 at the END, so the car that inherits
        # the lead must not arrive with no history.
        e = Estimator()
        for lap in range(6):
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=600.0,
                track_length=TRACK, virtual_energy=50.0,
                cars=[car(1, 1, lap, 90.0 - 6.0 * lap),
                      car(2, 2, lap, 95.0 - 5.0 * lap),
                      car(9, 6, lap, 50.0, player=True)]))
        # Car 1 retires; car 2 leads from here.
        est = e.estimate()
        self.assertEqual(est.leader_stops_basis, "energy")
        for lap in range(6, 8):
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=600.0,
                track_length=TRACK, virtual_energy=50.0,
                cars=[car(2, 1, lap, 95.0 - 5.0 * lap),
                      car(9, 6, lap, 50.0, player=True)]))
        est = e.estimate()
        self.assertEqual(est.leader_stops_basis, "energy")
        self.assertAlmostEqual(est.leader_energy_per_lap, 5.0, places=3)


class TestItReachesThePlan(unittest.TestCase):
    def test_a_measured_leader_stops_the_coin_flip(self):
        from usd.app import Engine
        from usd.config import Config
        from usd.sources.base import TelemetrySource

        class Feed(TelemetrySource):
            name = "rest"

            def __init__(self):
                self.lap = 0

            def read(self):
                self.lap += 1
                return Snapshot(
                    session_elapsed=self.lap * 100.0,
                    session_time_remaining=600.0, track_length=TRACK,
                    virtual_energy=60.0, fuel=50.0, fuel_ratio=0.83,
                    fuel_is_reported=True,
                    cars=[car(1, 1, self.lap, 100.0 - 6.0 * self.lap),
                          car(9, 6, self.lap, 60.0, player=True)])

        eng = Engine(Config(source="rest", log_races=False,
                            manual_energy_per_lap=5.0, manual_my_pace=100.0,
                            manual_leader_pace=100.0),
                     source=Feed())
        eng.connect()
        for _ in range(8):
            eng.poll()
            r = eng.readout()
        self.assertEqual(r.estimate.leader_stops_basis, "energy")
        self.assertFalse(r.estimate.leader_stops_uncertain)
        self.assertFalse(any("unsure" in n for n in r.plan.notes), r.plan.notes)


if __name__ == "__main__":
    unittest.main()
