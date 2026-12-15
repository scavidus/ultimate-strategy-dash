"""Practice and qualifying: the session ends on the clock, not on a leader."""
import unittest
from dataclasses import replace

from lmufuel.app import Engine
from lmufuel.config import Config
from lmufuel.model import ends_on_the_clock
from lmufuel.racelog import RaceLog
from lmufuel.render import format_readout, risk_label
from lmufuel.sources.rest import LmuRestSource
from lmufuel.sources.sim import SimSource
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop, predict_race_end

from tests.test_ui import has_display


class TestWhichSessions(unittest.TestCase):
    def test_the_names_and_the_numbers(self):
        for s in ("PRACTICE1", "Practice 2", "QUALIFY1", "WARMUP", "TESTDAY",
                  "0", "1", "5", "9"):
            self.assertTrue(ends_on_the_clock(s), s)
        # A race, and anything unknown, waits for the leader as ever.
        for s in ("RACE1", "RACE", "10", "13", "", None, "SOMETHING"):
            self.assertFalse(ends_on_the_clock(s), s)


class TestTheFlag(unittest.TestCase):
    me = CarTiming(0.0, 100.0)

    def end(self, remaining, leader=CarTiming(0.5, 90.0), **kw):
        return predict_race_end(0.0, remaining, leader, self.me,
                                on_the_clock=True, **kw)

    def test_the_lap_you_are_on_at_zero_is_the_last(self):
        e = self.end(450.0)
        self.assertEqual((e.my_laps_remaining, e.my_finish_time), (5, 500.0))
        self.assertEqual((e.buffer, e.save_lap_threshold), (50.0, 50.0))

    def test_the_leader_changes_nothing(self):
        want = self.end(450.0).my_laps_remaining
        for leader in (CarTiming(0.1, 60.0), CarTiming(0.9, 140.0, 3, 60.0)):
            for lead in (False, True):
                e = self.end(450.0, leader, i_am_leader=lead)
                self.assertEqual(e.my_laps_remaining, want)
                self.assertFalse(e.i_am_leader)


class TestThePracticeClock(unittest.TestCase):
    """The game's own answer at Watkins Glen, 15 Dec 2026: a one-hour practice
    before a 90-minute race, and `endEventTime` is the race's."""
    LIVE = {"currentEventTime": 2452.8, "endEventTime": 5400.0, "gamePhase": 5,
            "maxTime": 3600.0, "startEventTime": 5.0, "session": "PRACTICE1",
            "timeRemainingInGamePhase": 1153.19970703125,
            "lapDistance": 5454.87, "trackName": "Watkins Glen International"}

    def snapshot(self, **kw):
        session = {**self.LIVE, **kw}

        class Fake(LmuRestSource):
            def get(self, path):
                return session if "session" in path.lower() else []
        src = Fake()
        src.standings_path, src.session_path = "/standings", "/sessionInfo"
        return src.read()

    def test_practice_uses_its_own_countdown_not_the_race_length(self):
        snap = self.snapshot()
        self.assertAlmostEqual(snap.session_time_remaining, 1153.2, places=1)
        self.assertAlmostEqual(snap.session_end_time, 3606.0, places=1)

    def test_without_a_usable_countdown_it_is_start_plus_length(self):
        for kw in ({"gamePhase": 4}, {"timeRemainingInGamePhase": None},
                   {"timeRemainingInGamePhase": 9999.0}):
            self.assertAlmostEqual(self.snapshot(**kw).session_time_remaining,
                                   1152.2, places=1)

    def test_a_race_is_timed_as_before(self):
        self.assertAlmostEqual(
            self.snapshot(session="RACE1").session_time_remaining, 2947.2, places=1)


class TestTheOdds(unittest.TestCase):
    def plan(self, remaining, timed, fuel=89.8):
        me = CarTiming(0.2017, 108.6)
        return plan_stop(
            now=1824.2, time_remaining=remaining,
            leader=me if timed else CarTiming(0.1256, 94.84, 2, 50.0),
            me=me, fuel_now=fuel, sigma_leader=0.64, sigma_me=0.64,
            settings=FuelSettings(
                fuel_per_lap=3.154, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0,
                pit_loss_sigma=5.0),
            mc_runs=800, seed=3, on_the_clock=timed)

    def test_the_session_it_was_reported_in(self):
        # Lap 16 with 1781.8 s really left: 17 laps, on 28 laps of fuel.
        p = self.plan(1781.8, True)
        self.assertEqual(p.laps_to_flag, 17)
        self.assertTrue(p.distribution_available and p.finishes_on_this_tank)

    def test_a_tank_that_reaches_the_flag_never_reads_short_of_it(self):
        # 16.7 LAPS OF FUEL beside 16.8 LAPS TO FLAG, and NO STOP NEEDED: the
        # fuel left out the lap in progress, the flag did not.
        for fuel in (51.0, 53.0, 54.5, 56.0, 60.0, 89.8):
            p = self.plan(1781.8, True, fuel)
            to_flag = p.laps_of_driving_left + p.recommended_laps - p.laps_to_flag
            if p.finishes_on_this_tank:
                self.assertGreater(p.laps_of_fuel, to_flag, fuel)
            self.assertAlmostEqual(p.laps_of_fuel, (fuel - 0.3) / 3.154, places=6)
        self.assertTrue(p.finishes_on_this_tank)

    def test_a_long_practice_is_called_where_a_race_is_not(self):
        self.assertEqual(risk_label(self.plan(3575.8, False))[0],
                         "TOO EARLY TO TELL")
        p = self.plan(3575.8, True)
        self.assertNotEqual(risk_label(p)[0], "TOO EARLY TO TELL")
        self.assertFalse(any("too far out" in n for n in p.notes))
        self.assertAlmostEqual(sum(p.lap_probabilities.values()), 1.0, places=6)

    def test_the_fuel_is_coloured_by_how_it_reaches_the_flag(self):
        from lmufuel.ui import BAD, FG, GOOD, RISKY, fuel_colour
        # 16.8 laps to run at 3.154 a lap: 54 to the line with the reserve.
        for spare, want in ((5.0, GOOD), (1.1, GOOD), (0.9, RISKY),
                            (0.1, RISKY), (-0.6, BAD), (-0.9, BAD), (-3.0, FG)):
            p = self.plan(1781.8, True, (16.7983 + spare) * 3.154 + 1.0)
            self.assertEqual(p.laps_to_flag, 17)
            self.assertEqual(fuel_colour(p), want, spare)
            if spare >= 0:      # the same point as HOLD THE BURN
                self.assertEqual(want == RISKY, p.strategy.hold_per_lap is not None)
        short = self.plan(1781.8, True, (16.7983 - 0.6) * 3.154 + 1.0)
        self.assertEqual(fuel_colour(short, in_pits=True), FG)


class TestInTheApp(unittest.TestCase):
    def engine(self, session, **cfg):
        src = SimSource(duration=6 * 3600.0, speed=1.0, start_at=5.4 * 3600.0,
                        fuel_ratio=0.84, player_energy=38.0)
        read = src.read

        def as_session():
            snap = read()
            snap.session_type = session
            return snap
        src.read = as_session
        engine = Engine(Config(source="sim", log_races=False,
                               manual_energy_per_lap=7.4, manual_my_pace=232.0,
                               **cfg), source=src)
        engine.poll()
        return engine

    def test_the_session_decides_the_rule(self):
        for session, timed in (("PRACTICE1", True), ("QUALIFY1", True),
                               ("RACE1", False)):
            r = self.engine(session, manual_leader_pace=208.0).readout()
            self.assertTrue(r.ok, r.status)
            self.assertEqual(r.plan.race_end.on_the_clock, timed, session)
            self.assertEqual(RaceLog.row(r)["session"], session)

    def test_the_console_names_no_leader_flag(self):
        r = self.engine("PRACTICE1").readout()
        text = format_readout(r)
        self.assertIn("when the clock runs out is the last", text)
        self.assertNotIn("takes the flag on their", text)

    def test_a_parked_car_gets_a_live_plan_a_stop_does_not(self):
        for session, after, held in (("PRACTICE1", 30.0, True),
                                     ("PRACTICE1", 600.0, False),
                                     ("RACE1", 600.0, True)):
            eng = self.engine(session, manual_leader_pace=208.0)
            first = eng.readout()
            self.assertTrue(first.ok and not first.estimate.in_pits)
            est = replace(first.estimate, in_pits=True, session_elapsed=(
                first.estimate.session_elapsed + after))
            got = eng._hold_in_the_pits(replace(first, estimate=est))
            self.assertEqual(got.pit_stop, held, (session, after))


@unittest.skipUnless(has_display(), "needs a display")
class TestTheBar(unittest.TestCase):
    def test_the_captions_speak_of_you_not_a_leader(self):
        from lmufuel.ui import Overlay
        app = Overlay(Config(source="sim", log_races=False), autostart=False)
        try:
            app._render(TestInTheApp().engine("PRACTICE1").readout())
            app.update()
            for tag, word in (("later", "IF YOU GAIN"), ("earlier", "IF YOU LOSE")):
                text = app.canvas.itemcget(tag, "text")
                self.assertIn(word, text)
                self.assertNotIn("LEADER", text)
        finally:
            app.engine.close()
            app.destroy()


if __name__ == "__main__":
    unittest.main()
