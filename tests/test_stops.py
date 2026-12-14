"""What a pit stop really costs, and every one of them counted.

Written against five race logs from September, where the lap count ran long
by up to three laps: stops planned at 11-18 s stood for 34-58, the refuel
rate had been "measured" off a garage refill, only the next stop was ever
charged, and an LMP2 leader nobody could measure was given six more stops.
"""
import unittest

from lmufuel.app import Engine
from lmufuel.config import Config
from lmufuel.energy import (DEFAULT_REFUEL_RATE, RefuelRateLearner,
                            ServiceLearner)
from lmufuel.estimator import Estimator, PaceTracker
from lmufuel.model import CarSnapshot, Snapshot
from lmufuel.render import later_stops_text
from lmufuel.strategy import (CarTiming, FuelSettings, latest_stop_crossing,
                              plan_stop, service_time, stop_delays)

TRACK = 5000.0


def car(slot=0, laps=0, dist=0.0, last=-1.0, pits=False, player=False,
        place=1, energy=None):
    return CarSnapshot(
        slot_id=slot, laps_completed=laps, lap_distance=dist,
        last_lap_time=last, in_pits=pits, is_player=player,
        place_overall=place, driver=f"driver{slot}", energy_pct=energy,
    )


class TestTheGarageIsNotAPitStop(unittest.TestCase):
    """12% to 100% between two frames five seconds apart is a refill."""

    def test_a_garage_refill_is_not_a_refuel_rate(self):
        r = RefuelRateLearner()
        r.update(370.0, 23.0, in_pits=True)
        r.update(371.0, 12.0, in_pits=True)
        r.update(376.0, 12.0, in_pits=True)
        r.update(381.0, 100.0, in_pits=True)   # 17.6 %/s: no hose does that
        r.update(390.0, 100.0, in_pits=False)
        self.assertFalse(r.measured)
        self.assertAlmostEqual(r.rate, DEFAULT_REFUEL_RATE)

    def test_a_real_stop_is_still_measured(self):
        r = RefuelRateLearner()
        r.update(3480.0, 2.13, in_pits=False)
        t, ve = 3490.0, 2.13
        while ve < 100.0:                      # 2.27 %/s, as at Road Atlanta
            r.update(t, ve, in_pits=True)
            t, ve = t + 2.0, min(100.0, ve + 4.54)
        r.update(t, 100.0, in_pits=True)
        r.update(t + 15.0, 100.0, in_pits=False)
        self.assertTrue(r.measured)
        self.assertAlmostEqual(r.observed, 2.27, delta=0.1)

    def test_the_ceiling_follows_the_baseline_so_litres_work_too(self):
        litres = RefuelRateLearner(default_rate=2.0)
        self.assertAlmostEqual(litres.max_plausible, 6.0)
        # 7 L/s across a whole stop, in frames small enough to pass the jump
        # test: still far beyond any crew, so not believed.
        litres.update(10.0, 10.0, in_pits=True)
        for i in range(1, 9):
            litres.update(10.0 + i, 10.0 + 7.0 * i, in_pits=True)
        litres.update(30.0, 66.0, in_pits=False)
        self.assertFalse(litres.measured)

    def test_the_clock_going_backwards_abandons_the_visit(self):
        r = RefuelRateLearner()
        r.update(500.0, 20.0, in_pits=True)
        r.update(20.0, 25.0, in_pits=True)     # a new session started
        r.update(24.0, 35.0, in_pits=True)
        r.update(30.0, 35.0, in_pits=False)
        # Only what was timed on the new clock: 10% in 4 s.
        self.assertAlmostEqual(r.observed, 2.5, places=3)


def stop(learner, *, arrive, add, rate=2.45, stand_after=0.0, lap=40,
         t0=1000.0, metres=120.0):
    """Feed a stop through: roll in, fill at `rate`, stand, roll out."""
    learner.update(t0 - 10, arrive, False, lap, 0.0, 7.5)
    learner.update(t0 - 5, arrive, True, lap, 60.0, 7.5)       # in the lane
    t, level = t0, arrive
    learner.update(t, level, True, lap, metres, 7.5)
    while level < arrive + add - 1e-9:
        t += 1.0
        level = min(arrive + add, level + rate)
        learner.update(t, level, True, lap, metres, 7.5)
    end = t + stand_after
    while t < end:
        t += 1.0
        learner.update(t, level, True, lap, metres, 7.5)
    learner.update(t + 1.0, level, True, lap, metres + 30.0, 7.5)  # rolling
    learner.update(t + 20.0, level, False, lap + 1, 10.0, 7.5)
    return t - t0


class TestServiceTime(unittest.TestCase):
    def test_a_tyre_stop_is_measured_as_one(self):
        s = ServiceLearner()
        stood = stop(s, arrive=2.0, add=98.0, stand_after=15.0)
        self.assertIsNotNone(s.measured)
        self.assertTrue(s.last_stop.service_bound)
        # What is kept is the tyre change: the time standing still after the
        # fuelling and its overhead, not the whole stop. Tyres go on after
        # the fuel, so that is what the next stop adds to its own fuelling.
        self.assertAlmostEqual(s.measured, 15.0 - 3.0, delta=1.5)
        self.assertLess(s.measured, stood - 30.0)

    def test_a_stop_held_only_by_its_fuel_is_not_a_service_sample(self):
        s = ServiceLearner()
        stop(s, arrive=40.0, add=40.0, stand_after=1.0)
        self.assertIsNone(s.measured)
        self.assertFalse(s.last_stop.service_bound)

    def test_a_penalty_or_a_repair_says_nothing_about_a_stop(self):
        s = ServiceLearner()
        stop(s, arrive=50.0, add=0.0, stand_after=12.0)       # stop-go
        stop(s, arrive=20.0, add=30.0, stand_after=200.0)     # repairs
        self.assertIsNone(s.measured)

    def test_every_visit_says_what_it_measured_and_why_not_kept(self):
        # For the race log: a tyre change not learned must be explicable.
        s = ServiceLearner()
        stop(s, arrive=2.0, add=98.0, stand_after=15.0)
        self.assertTrue(s.last_visit["kept"])
        self.assertAlmostEqual(s.last_visit["service"], 12.0, delta=1.5)
        stop(s, arrive=50.0, add=0.0, stand_after=12.0)
        self.assertFalse(s.last_visit["kept"])
        self.assertIn("too little", s.last_visit["why"])
        stop(s, arrive=40.0, add=40.0, stand_after=1.0)
        self.assertIn("only by the fuel", s.last_visit["why"])
        stop(s, arrive=20.0, add=30.0, stand_after=200.0)
        self.assertIn("repair", s.last_visit["why"])


class TestEveryStopIsCharged(unittest.TestCase):
    def setUp(self):
        self.s = FuelSettings(
            fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0,
            refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=40.0,
            pit_exit_fraction=0.0, pit_lane_fuel=0.0,
        )

    def test_later_stops_go_on_the_latest_crossing_the_fuel_allows(self):
        # 70 laps to go at 4 per lap on a 100 tank: a stop now, then two more.
        delays = stop_delays(70, 1, 10.0, 90.0, self.s)
        laps = sorted(delays)
        self.assertEqual(len(laps), 3)
        self.assertEqual(laps[0], 1)
        # Filled to 100, the next stop is as late as 100 will reach.
        self.assertEqual(laps[1] - laps[0],
                         latest_stop_crossing(100.0, 0.0, self.s))
        for k in laps:
            self.assertGreater(delays[k], self.s.pit_lane_loss)

    def test_no_later_stops_when_this_one_reaches_the_flag(self):
        delays = stop_delays(10, 1, 10.0, 31.0, self.s)
        self.assertEqual(list(delays), [1])

    def test_the_lap_count_pays_for_the_stops_after_this_one(self):
        base = dict(
            now=0.0, leader=CarTiming(0.0, 100.0), me=CarTiming(0.0, 100.0),
            fuel_now=12.0, laps_before_stop=1, sigma_leader=0.0,
            sigma_me=0.0, mc_runs=50, seed=1,
        )
        long_race = plan_stop(time_remaining=7200.0, settings=self.s, **base)
        self.assertTrue(long_race.tank_limited)
        self.assertGreaterEqual(long_race.stops_after, 2)
        self.assertGreater(long_race.later_stops_time, 2 * self.s.pit_lane_loss)
        # Every stop costs laps: with three 40 s+ stops in 72 laps of
        # 100 s, the count must be below what one stop alone would give.
        one_stop = int((7200.0 - 40.0 - 3.0 - 88.0 / 2.5) // 100.0) + 1
        self.assertLess(long_race.laps_to_flag, one_stop)
        self.assertIn("more stops", " ".join(long_race.notes))


class TestTyres(unittest.TestCase):
    def setUp(self):
        self.s = FuelSettings(
            fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0,
            refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=40.0,
            pit_exit_fraction=0.0, pit_lane_fuel=0.0, other_service_time=12.0,
        )
        self.base = dict(
            now=0.0, time_remaining=2400.0, leader=CarTiming(0.5, 100.0),
            me=CarTiming(0.5, 100.0), fuel_now=20.0, laps_before_stop=1,
            sigma_leader=0.0, sigma_me=0.0, mc_runs=50, seed=1,
        )

    def test_a_tyre_stop_is_the_fuelling_then_the_tyres(self):
        # 30 units at 2.5 a second is 12 s, plus 3 s overhead, then 12 s of
        # tyres after it: one after the other, never alongside.
        fuelling, stationary = service_time(30.0, self.s)
        self.assertAlmostEqual(fuelling, 15.0)
        self.assertAlmostEqual(stationary, 27.0)

    def test_extra_fuel_costs_its_flow_time_even_with_tyres(self):
        # The tyres come after the fuel, so they hide none of it: a lap more
        # of fuel costs exactly what it costs without tyres.
        from dataclasses import replace
        p = plan_stop(settings=self.s, **self.base)
        bare = plan_stop(settings=replace(self.s, other_service_time=0.0),
                         **self.base)
        self.assertGreater(p.extra_lap_seconds, 0.0)
        self.assertAlmostEqual(p.extra_lap_seconds, bare.extra_lap_seconds,
                               places=3)

    def test_the_fuel_also_covers_a_stop_without_tyres(self):
        with_tyres = plan_stop(settings=self.s, **self.base)
        from dataclasses import replace
        without = plan_stop(settings=replace(self.s, other_service_time=0.0),
                            **self.base)
        # Planned with tyres the stop is longer, so fewer laps are expected -
        # but the load never drops below what a quick stop would need.
        self.assertLessEqual(with_tyres.laps_to_flag, without.laps_to_flag)
        self.assertGreaterEqual(with_tyres.recommended_laps,
                                without.laps_to_flag)


class TestSessions(unittest.TestCase):
    def snap(self, elapsed, my_lap, ld_lap, ld_pits=False, ld_energy=None):
        return Snapshot(
            session_elapsed=elapsed, session_time_remaining=3600.0 - elapsed,
            track_length=TRACK, virtual_energy=80.0, fuel=60.0,
            cars=[car(1, ld_lap, 100.0, last=90.0, pits=ld_pits, place=1,
                      energy=ld_energy),
                  car(2, my_lap, 50.0, last=91.0, player=True, place=5)],
        )

    def test_a_restart_forgets_the_old_sessions_stops(self):
        e = Estimator()
        for lap in range(1, 7):
            e.update(self.snap(lap * 90.0, lap, lap))
        e.update(self.snap(600.0, 7, 7, ld_pits=True))
        self.assertEqual(e.pace[1].pit_visits, [7])
        e.update(self.snap(5.0, 0, 0))              # the race starts
        self.assertEqual(e.pace[1].pit_visits, [])
        # The pace measured before the restart is still this car's pace.
        self.assertTrue(e.pace[1].laps or e.pace[1].measured)

    def test_a_zero_energy_reading_is_no_reading(self):
        e = Estimator()
        frame = self.snap(100.0, 1, 1, ld_energy=0.0)
        e.update(frame)
        self.assertIsNone(frame.cars[0].energy_pct)
        self.assertNotIn(1, e.car_energy)

    def test_leaving_the_garage_is_not_a_stop(self):
        t = PaceTracker()
        t.update(car(laps=0, pits=True))
        t.update(car(laps=0))
        self.assertEqual(t.pit_visits, [])

    def test_a_penalty_the_lap_after_a_stop_is_not_a_stint(self):
        t = PaceTracker()
        t.update(car(laps=0))
        for lap in range(1, 70):
            t.update(car(laps=lap, last=90.0, pits=lap in (20, 21, 40, 41)))
        self.assertEqual(t.stint_laps, 20)


class TestTheTyreKey(unittest.TestCase):
    def test_tyres_are_off_until_asked_for(self):
        eng = Engine(Config(source="sim", log_races=False))
        self.assertEqual(eng.tyres, 0)
        self.assertEqual(eng.tyre_time(), (13.0, "13s config"))

    def test_t_cycles_none_four_two_none(self):
        eng = Engine(Config(source="sim", log_races=False))
        seen = [eng.cycle_key_tyres() for _ in range(4)]
        self.assertEqual(seen, [4, 2, 0, 4])
        eng.tyres = 2
        self.assertEqual(eng.tyre_plan(), (2, "key"))
        self.assertEqual(eng.tyre_time_for(2), (5.0, "5s config"))

    def test_a_measured_tyre_stop_replaces_the_config_figure(self):
        eng = Engine(Config(source="sim", log_races=False))
        eng.estimator.service.samples.append(52.0)
        seconds, text = eng.tyre_time()
        self.assertAlmostEqual(seconds, 52.0)
        self.assertIn("measured", text)

    def test_the_console_says_how_many_stops_are_counted(self):
        class P:
            stops_after = 2
            later_stops_time = 130.0
        self.assertEqual(later_stops_text(P()),
                         "2 more stops needed (130s counted)")


if __name__ == "__main__":
    unittest.main()


class TestThePitMenuDecidesTyres(unittest.TestCase):
    def engine(self, menu):
        eng = Engine(Config(source="sim", log_races=False))
        eng._last_snapshot = Snapshot(pit_menu_tyres=menu)
        return eng

    def test_the_menu_beats_the_key(self):
        eng = self.engine(4)
        self.assertEqual(eng.tyre_plan(), (4, "menu"))
        eng.tyres = 4
        self.assertEqual(self.engine(0).tyre_plan(), (0, "menu"))

    def test_the_key_only_stands_in_when_the_menu_cannot_be_read(self):
        eng = self.engine(None)
        self.assertEqual(eng.tyre_plan(), (0, "key"))
        eng.tyres = 4
        self.assertEqual(eng.tyre_plan(), (4, "key"))
        eng.tyres = 2
        self.assertEqual(eng.tyre_plan(), (2, "key"))

    def test_two_tyres_take_the_two_tyre_time(self):
        eng = self.engine(2)
        self.assertEqual(eng.tyre_time_for(2), (5.0, "5s config"))
        self.assertEqual(eng.tyre_time_for(3), (13.0, "13s config"))
        self.assertEqual(eng.tyre_time_for(0), (0.0, ""))

    def test_a_partial_change_is_not_remembered_as_a_full_one(self):
        from lmufuel.energy import StopRecord
        eng = self.engine(2)
        eng._my_class = lambda: "GT3"
        eng._tyres_at_stop = 2
        eng.estimator.service.last_stop = StopRecord(30.0, 20.0, 50.0, True,
                                                     service=6.0)
        eng._harvest()
        self.assertIsNone(eng.learned.tyre_change("GT3"))
        eng._tyres_at_stop = 4
        eng.estimator.service.last_stop = StopRecord(38.0, 20.0, 50.0, True,
                                                     service=13.0)
        eng._harvest()
        self.assertEqual(eng.learned.tyre_change("GT3"), (13.0, 1))
