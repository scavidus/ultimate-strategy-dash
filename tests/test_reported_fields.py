"""Using what the game already knows: pit stop counts and its lap estimate.

Both were being served and ignored. `pitstops` counts stops made before the
app was watching, which pit-lane spotting cannot; `estimatedLapTime` gives
something to plan with before anyone has turned a lap - in the logged race
the app sat on "waiting for your lap time" alone for the last 97 seconds of
its six-minute wait.
"""
import unittest

from lmufuel.estimator import Estimator, PaceTracker
from lmufuel.model import CarSnapshot, Snapshot

TRACK = 7000.0


def car(slot=1, laps=0, place=1, last=-1.0, best=-1.0, pits=False,
        player=False, stops=-1, est=-1.0, energy=None, frac=0.0):
    return CarSnapshot(
        slot_id=slot, laps_completed=laps, place_overall=place,
        last_lap_time=last, best_lap_time=best, in_pits=pits, is_player=player,
        stops_completed=stops, estimated_lap_time=est, energy_pct=energy,
        lap_fraction_direct=frac, driver=f"driver{slot}")


class TestStopCounts(unittest.TestCase):
    def test_the_count_going_up_records_a_stop(self):
        t = PaceTracker()
        for lap in range(1, 13):
            t.update(car(laps=lap, last=100.0, stops=1 if lap >= 8 else 0))
        self.assertEqual(t.stops_reported, 1)
        self.assertEqual(t.pit_visits, [8])

    def test_a_stop_is_not_double_counted_with_the_pit_lane_watch(self):
        t = PaceTracker()
        for lap in range(1, 10):
            # The count rises AND the car is seen in the lane, same lap.
            in_lane = lap == 6
            t.update(car(laps=lap, last=100.0, pits=in_lane,
                         stops=1 if lap >= 6 else 0))
        self.assertEqual(t.pit_visits, [6])

    def test_a_count_that_starts_above_zero_is_not_read_as_a_stop(self):
        # Joining a race already in progress: the car has stopped twice, but
        # neither happened in front of us, so neither has a lap number.
        t = PaceTracker()
        for lap in range(10, 16):
            t.update(car(laps=lap, last=100.0, stops=2))
        self.assertEqual(t.stops_reported, 2)
        self.assertEqual(t.pit_visits, [])

    def test_one_seen_stop_plus_the_count_gives_a_stint_length(self):
        # Their second stop, at lap 24: an average of 12 laps a stint, which
        # includes the first stop we never saw.
        t = PaceTracker()
        for lap in range(20, 30):
            t.update(car(laps=lap, last=100.0, stops=1 if lap < 24 else 2))
        self.assertEqual(t.pit_visits, [24])
        self.assertEqual(t.stint_laps, 12)

    def test_two_seen_stops_still_use_the_gap_between_them(self):
        t = PaceTracker()
        for lap in range(1, 40):
            stops = 0 if lap < 12 else (1 if lap < 25 else 2)
            t.update(car(laps=lap, last=100.0, stops=stops))
        self.assertEqual(t.pit_visits, [12, 25])
        self.assertEqual(t.stint_laps, 13)          # the gap, not 25/2

    def test_nothing_reported_behaves_exactly_as_before(self):
        t = PaceTracker()
        for lap in range(1, 40):
            t.update(car(laps=lap, last=100.0, pits=lap in (12, 24, 36)))
        self.assertEqual(t.stops_reported, -1)
        self.assertEqual(t.stint_laps, 12)

    def test_one_stop_and_no_count_still_says_nothing(self):
        t = PaceTracker()
        for lap in range(1, 20):
            t.update(car(laps=lap, last=100.0, pits=lap == 10))
        self.assertIsNone(t.stint_laps)

    def test_a_visit_we_cannot_number_is_not_read_as_their_first(self):
        # Found on the simulator: a car joining on lap 100 and pitting once
        # in front of us came back as a hundred-lap stint. Seeing a stop
        # says nothing about how many came before it - only the game's
        # number for THAT stop does.
        t = PaceTracker()
        for lap in range(100, 110):
            t.update(car(laps=lap, last=100.0, pits=lap == 104))
        self.assertEqual(t.pit_visits, [104])
        self.assertEqual(t.pit_visit_counts, [-1])
        self.assertIsNone(t.stint_laps)

    def test_the_same_visit_numbered_later_becomes_usable(self):
        # Seen in the lane first, and the count catches up a frame later.
        t = PaceTracker()
        t.update(car(laps=48, last=100.0, stops=3))
        t.update(car(laps=48, last=100.0, pits=True, stops=3))
        t.update(car(laps=48, last=100.0, pits=True, stops=4))
        self.assertEqual(t.pit_visits, [48])
        self.assertEqual(t.pit_visit_counts, [4])
        self.assertEqual(t.stint_laps, 12)          # 48 laps over 4 stints


class TestTheLapEstimate(unittest.TestCase):
    def frames(self, **kw):
        e = Estimator()
        for lap in range(2):
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=1800.0,
                track_length=TRACK, virtual_energy=60.0 - lap, fuel_ratio=0.83,
                cars=[car(slot=1, place=1, laps=lap, **kw.get("leader", {})),
                      car(slot=9, place=8, laps=lap, player=True,
                          **kw.get("me", {}))]))
        return e.estimate()

    def test_it_stands_in_before_anyone_has_turned_a_lap(self):
        est = self.frames(leader={"est": 124.0}, me={"est": 141.0})
        self.assertEqual(est.my_pace, 141.0)
        self.assertEqual(est.leader_pace, 124.0)
        self.assertTrue(est.my_pace_estimated)
        self.assertTrue(est.leader_pace_estimated)

    def test_a_real_lap_supersedes_it(self):
        # The session clock has to advance by the lap time being reported,
        # or the independent timing in PaceTracker rightly calls the two out
        # as disagreeing and uses its own - which is a different test.
        e = Estimator()
        for lap in range(4):
            e.update(Snapshot(
                session_elapsed=lap * 137.0, session_time_remaining=1800.0,
                track_length=TRACK, virtual_energy=60.0 - lap, fuel_ratio=0.83,
                cars=[car(slot=1, place=1, laps=lap, est=124.0,
                          last=137.0 if lap else -1.0),
                      car(slot=9, place=8, laps=lap, player=True, est=141.0,
                          last=137.0 if lap else -1.0)]))
        est = e.estimate()
        self.assertEqual(est.my_pace, 137.0)
        self.assertEqual(est.leader_pace, 137.0)
        self.assertFalse(est.my_pace_estimated)
        self.assertFalse(est.leader_pace_estimated)

    def test_one_shared_figure_is_used_for_us_and_nobody_else(self):
        # The case seen on real data: every car reported 141.4s, which was
        # the player's pace, not the Hypercar leader's 124s. Handing that to
        # the leader would move their flag by a minute over a stint.
        est = self.frames(leader={"est": 141.4}, me={"est": 141.4})
        self.assertEqual(est.my_pace, 141.4)
        self.assertTrue(est.my_pace_estimated)
        self.assertIsNone(est.leader_pace)
        self.assertFalse(est.leader_pace_estimated)

    def test_no_estimate_at_all_leaves_it_waiting_as_before(self):
        est = self.frames()
        self.assertIsNone(est.my_pace)
        self.assertIsNone(est.leader_pace)
        self.assertFalse(est.ok)
        self.assertIn("pace", est.reason)


class TestItReachesTheReadout(unittest.TestCase):
    def test_the_app_plans_from_the_first_frames_and_says_it_is_an_estimate(self):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        from lmufuel.sources.base import TelemetrySource

        class Opening(TelemetrySource):
            """The first laps of a race: no clean lap timed by anyone yet."""
            name = "rest"

            def __init__(self):
                self.t = 0.0

            def read(self):
                self.t += 30.0
                lap = int(self.t // 120)
                return Snapshot(
                    session_elapsed=self.t,
                    session_time_remaining=max(0.0, 1800.0 - self.t),
                    track_length=TRACK, virtual_energy=90.0 - self.t * 0.03,
                    fuel=60.0, fuel_ratio=0.83, fuel_is_reported=True,
                    cars=[car(slot=1, place=1, laps=lap, est=124.0, stops=0,
                              energy=90.0, frac=0.3),
                          car(slot=9, place=8, laps=lap, player=True, est=141.0,
                              stops=0, energy=60.0, frac=0.5)])

        eng = Engine(Config(source="rest", log_races=False,
                            manual_energy_per_lap=4.5),
                     source=Opening())
        eng.connect()
        eng.poll()
        r = eng.readout()
        self.assertTrue(r.ok, r.status)
        self.assertTrue(any("game's own estimate" in w for w in r.warnings),
                        r.warnings)
        self.assertTrue(r.estimate.my_pace_estimated)

    def test_the_small_print_marks_an_estimated_pace(self):
        from lmufuel.estimator import Estimate
        from lmufuel.render import detail_lines
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        p = plan_stop(now=0.0, time_remaining=1800.0,
                      leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
                      fuel_now=25.0,
                      settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
                      mc_runs=100, seed=3)
        base = dict(ok=True, energy=26.7, energy_per_lap=7.5, my_pace=232.0,
                    leader_pace=208.0, time_remaining=1800.0)
        plain = " ".join(detail_lines(p, Estimate(**base)))
        marked = " ".join(detail_lines(p, Estimate(my_pace_estimated=True, **base)))
        self.assertNotIn("~3:52", plain)
        self.assertIn("~3:52", marked)

    def test_the_leaders_completed_stops_are_shown(self):
        from lmufuel.estimator import Estimate
        from lmufuel.render import leader_stops_text
        self.assertIn("after 2", leader_stops_text(
            Estimate(leader_stops_basis="energy", leader_stops_estimated=0,
                     leader_stops_done=2)))
        self.assertNotIn("after", leader_stops_text(
            Estimate(leader_stops_basis="energy", leader_stops_estimated=0)))


if __name__ == "__main__":
    unittest.main()
