"""Tests for not trusting the race clock, and for timing laps ourselves.

Both exist because of one field: a build that named its elapsed time
`currentEventTime` was read as elapsed = 0, so time remaining became the whole
race and every lap count doubled. The app said 14 laps; the game said 7.
"""
import unittest

from lmufuel.estimator import ClockMonitor, Estimator, PaceTracker
from lmufuel.model import CarSnapshot, Snapshot


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def monitor():
    clk = FakeClock()
    m = ClockMonitor(_clock=clk)
    return m, clk


class TestClockMonitor(unittest.TestCase):
    def feed(self, m, clk, remaining_fn, seconds=6, elapsed_fn=None, laps=10):
        for i in range(seconds + 1):
            clk.t = 1000.0 + i
            m.update(remaining_fn(i), (elapsed_fn or (lambda i: 100.0 + i))(i), laps)

    def test_undecided_until_it_has_watched_for_a_few_seconds(self):
        m, clk = monitor()
        m.update(1800.0, 100.0, 10)
        ok, why = m.verdict()
        self.assertIsNone(ok)
        self.assertIn("not yet", why)

    def test_a_healthy_clock_passes(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 1800.0 - i)
        self.assertEqual(m.verdict(), (True, ""))

    def test_jitter_from_polling_is_tolerated(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 1800.0 - i * 1.2)
        self.assertTrue(m.verdict()[0])

    def test_a_clock_stuck_at_the_full_race_length_is_caught_immediately(self):
        # The exact failure: elapsed never found, remaining = whole race.
        m, clk = monitor()
        m.update(3600.0, 0.0, leader_laps=12)
        ok, why = m.verdict()
        self.assertFalse(ok)
        self.assertIn("elapsed time reads 0", why)

    def test_a_frozen_clock_is_caught_by_the_rate(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 3600.0)
        ok, why = m.verdict()
        self.assertFalse(ok)
        self.assertIn("not counting down", why)

    def test_milliseconds_are_caught(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 1800000.0 - i * 1000.0)
        ok, why = m.verdict()
        self.assertFalse(ok)
        self.assertIn("milliseconds", why)

    def test_counting_up_is_caught(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 100.0 + i)
        ok, why = m.verdict()
        self.assertFalse(ok)
        self.assertIn("counting UP", why)

    def test_a_compressed_simulator_clock_is_judged_at_its_own_scale(self):
        m, clk = monitor()
        for i in range(7):
            clk.t = 1000.0 + i
            m.update(1800.0 - i * 120.0, 100.0 + i * 120.0, 10, clock_scale=120.0)
        self.assertTrue(m.verdict()[0])

    def test_zero_elapsed_on_the_first_lap_is_not_suspicious(self):
        m, clk = monitor()
        m.update(3600.0, 0.0, leader_laps=0)
        self.assertNotEqual(m.verdict()[0], False)

    def test_recovers_once_the_clock_moves_again(self):
        m, clk = monitor()
        self.feed(m, clk, lambda i: 3600.0)                  # paused
        self.assertFalse(m.verdict()[0])
        for i in range(7, 20):                                 # resumed
            clk.t = 1000.0 + i
            m.update(3600.0 - (i - 6), 100.0 + i, 10)
        self.assertTrue(m.verdict()[0])


class TestPaceCrossCheck(unittest.TestCase):
    """The API's lap time is only trusted while it matches what we timed."""

    def car(self, laps, last):
        return CarSnapshot(slot_id=1, laps_completed=laps, last_lap_time=last)

    def run_laps(self, reported, real, n=5):
        t = PaceTracker()
        t.update(self.car(0, -1.0), 0.0)
        for lap in range(1, n + 1):
            t.update(self.car(lap, reported), lap * real)
        return t

    def test_agreeing_values_use_the_precise_reported_one(self):
        t = self.run_laps(reported=232.4, real=232.5)
        self.assertIsNone(t.pace_mismatch)
        self.assertAlmostEqual(t.pace, 232.4)

    def test_a_reported_time_in_the_wrong_unit_is_overridden(self):
        # Reported in some half-unit; the clock says laps take 232s.
        t = self.run_laps(reported=116.0, real=232.0)
        self.assertEqual(t.pace_mismatch, (116.0, 232.0))
        self.assertAlmostEqual(t.pace, 232.0)

    def test_only_one_source_is_still_usable(self):
        t = PaceTracker()
        t.update(self.car(0, -1.0))
        for lap in range(1, 4):
            t.update(self.car(lap, 200.0))      # no session clock at all
        self.assertAlmostEqual(t.pace, 200.0)

        t2 = PaceTracker()
        t2.update(self.car(0, -1.0), 0.0)
        for lap in range(1, 4):
            t2.update(self.car(lap, -1.0), lap * 200.0)    # no reported time
        self.assertAlmostEqual(t2.pace, 200.0)

    def test_a_pit_lap_is_not_timed(self):
        t = PaceTracker()
        t.update(self.car(0, -1.0), 0.0)
        t.update(self.car(1, 200.0), 200.0)
        t.update(CarSnapshot(slot_id=1, laps_completed=1, in_pits=True), 250.0)
        t.update(self.car(2, 260.0), 460.0)      # slow in-lap
        t.update(self.car(3, 200.0), 660.0)
        self.assertNotIn(260.0, list(t.measured))


class TestEngineRefusesABadClock(unittest.TestCase):
    def test_no_plan_while_the_clock_is_untrustworthy(self):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        from lmufuel.sources.base import TelemetrySource

        class Stuck(TelemetrySource):
            name = "stub"

            def read(_self):
                # Elapsed never found: remaining is the whole race.
                return Snapshot(
                    session_elapsed=0.0, session_time_remaining=3600.0,
                    track_length=13626.0, virtual_energy=50.0, fuel_ratio=0.84,
                    cars=[CarSnapshot(slot_id=1, place_overall=1, laps_completed=12,
                                      lap_fraction_direct=0.5, last_lap_time=208.0),
                          CarSnapshot(slot_id=2, place_overall=2, is_player=True,
                                      laps_completed=11, lap_fraction_direct=0.5,
                                      last_lap_time=232.0)],
                )
        eng = Engine(Config(source="rest", manual_energy_per_lap=7.4,
                            manual_my_pace=232.0, manual_leader_pace=208.0,
                            log_races=False),
                     source=Stuck())
        eng.poll()
        r = eng.readout()
        self.assertFalse(r.ok)
        self.assertIn("race clock", r.status)
        self.assertIsNone(r.plan)


class TestTheClockRunningOut(unittest.TestCase):
    """A clock at zero is the end of a timed race, not a broken clock.

    Two races running, the overlay went blank through the final laps with
    "race clock is not counting down - the game is paused, or the clock field
    is wrong". The race is not over when the clock reaches zero: the leader
    still has a lap to finish, and that is when the numbers matter most.
    """

    def monitor(self, countdown_from=None):
        from lmufuel.estimator import ClockMonitor
        now = [0.0]
        mon = ClockMonitor(_clock=lambda: now[0])
        return mon, now

    def run_down(self, mon, now, start, step=1.0, floor=0.0):
        """Feed a clock counting down at one second per second."""
        remaining = start
        while remaining > floor:
            mon.update(remaining, 3600.0 - remaining, 5, 1.0)
            now[0] += step
            remaining = max(floor, remaining - step)
        return remaining

    def test_a_clock_that_has_run_out_is_trusted_not_flagged(self):
        mon, now = self.monitor()
        self.run_down(mon, now, 20.0)
        self.assertTrue(mon.verified)
        # Now sit at zero for well past the sampling window.
        for _ in range(40):
            mon.update(0.0, 1900.0, 14, 1.0)
            now[0] += 1.0
        self.assertTrue(mon.expired)
        ok, why = mon.verdict()
        self.assertTrue(ok, why)
        self.assertEqual(why, "")

    def test_a_clock_that_reads_zero_from_the_start_is_still_refused(self):
        # Never seen counting down: that is a missing field, not a race
        # that has run its time, and planning on it would be nonsense.
        mon, now = self.monitor()
        for _ in range(40):
            mon.update(0.0, 0.0, 0, 1.0)
            now[0] += 1.0
        self.assertFalse(mon.verified)
        ok, why = mon.verdict()
        self.assertFalse(ok)
        self.assertIn("never seen counting down", why)

    def test_a_paused_clock_mid_race_is_still_caught(self):
        # The check this must not throw away: a flat clock with time left.
        mon, now = self.monitor()
        self.run_down(mon, now, 20.0, floor=600.0)
        for _ in range(40):
            mon.update(600.0, 3000.0, 8, 1.0)
            now[0] += 1.0
        self.assertFalse(mon.expired)
        ok, why = mon.verdict()
        self.assertFalse(ok)
        self.assertIn("not counting down", why)

    def test_the_overlay_keeps_planning_once_the_clock_runs_out(self):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        from lmufuel.model import CarSnapshot, Snapshot
        from lmufuel.sources.base import TelemetrySource

        class Expiring(TelemetrySource):
            """A 30-minute race that has just run out of clock."""
            name = "rest"

            def __init__(self):
                self.t = 1780.0
                self.lap = 11

            def read(self):
                self.t += 1.0
                if self.t > 1800.0:
                    self.lap = 12
                return Snapshot(
                    session_elapsed=self.t,
                    session_time_remaining=max(0.0, 1800.0 - self.t),
                    track_name="Spa", track_length=7004.0,
                    virtual_energy=8.0, fuel=6.6, fuel_ratio=0.83,
                    fuel_is_reported=True,
                    cars=[CarSnapshot(slot_id=1, place_overall=1,
                                      laps_completed=13,   # not round yet
                                      lap_fraction_direct=0.36,
                                      last_lap_time=124.0, car_class="Hyper"),
                          CarSnapshot(slot_id=9, place_overall=8, is_player=True,
                                      laps_completed=self.lap,
                                      lap_fraction_direct=0.5,
                                      last_lap_time=141.0, car_class="LMGT3")],
                    source="rest")

        from lmufuel.estimator import ClockMonitor
        eng = Engine(Config(source="rest", log_races=False,
                            manual_energy_per_lap=4.7, manual_my_pace=141.0,
                            manual_leader_pace=124.0),
                     source=Expiring())
        eng.connect()
        # The monitor judges the race clock against WALL time, and sixty
        # polls in a test take no time at all. Give it a wall clock that
        # moves with the session, as it does in the car.
        wall = [0.0]
        eng.estimator.clock = ClockMonitor(_clock=lambda: wall[0])
        for _ in range(60):
            eng.poll()
            r = eng.readout()
            wall[0] += 1.0
        self.assertTrue(r.estimate.clock_expired)
        # The point of the whole test: numbers, not a blank window.
        self.assertTrue(r.ok, r.status)
        self.assertIsNotNone(r.plan)
        self.assertNotIn("not trusting", r.status)
        self.assertTrue(any("clock has run out" in w for w in r.warnings),
                        r.warnings)


if __name__ == "__main__":
    unittest.main()
