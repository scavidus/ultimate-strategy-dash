"""Practice and qualifying: the session ends on the clock, not on a leader."""
import unittest
from dataclasses import replace
from types import SimpleNamespace

from usd.app import Engine, Readout
from usd.config import Config
from usd.estimator import Estimate
from usd.model import ends_on_the_clock
from usd.racelog import RaceLog
from usd.render import advice, burn_too_high, format_readout, risk_label
from usd.sources.rest import LmuRestSource
from usd.sources.sim import SimSource
from usd.strategy import CarTiming, FuelSettings, plan_fastest, plan_stop, predict_race_end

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

    def test_a_race_is_timed_from_the_green(self):
        # The countdown here is the practice's, no use to a race: estimated.
        snap = self.snapshot(session="RACE1")
        self.assertEqual(snap.clock_from, "estimated")
        self.assertAlmostEqual(snap.session_time_remaining, 2947.2 + 300, places=1)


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
                         "LAP COUNT ESTIMATED")
        p = self.plan(3575.8, True)
        self.assertNotEqual(risk_label(p)[0], "LAP COUNT ESTIMATED")
        self.assertFalse(any("too far out" in n for n in p.notes))
        self.assertAlmostEqual(sum(p.lap_probabilities.values()), 1.0, places=6)

    def test_the_fuel_is_coloured_by_how_it_reaches_the_flag(self):
        from usd.ui import BAD, FG, GOOD, RISKY, fuel_colour
        # 16.8 laps to run at 3.154 a lap: 53.3 to the line.
        for spare, want in ((5.0, GOOD), (1.1, GOOD), (0.9, RISKY),
                            (0.1, RISKY), (-0.6, BAD), (-0.9, BAD), (-3.0, FG)):
            p = self.plan(1781.8, True, (16.7983 + spare) * 3.154 + 0.3)
            self.assertEqual(p.laps_to_flag, 17)
            self.assertEqual(fuel_colour(p), want, spare)
            if spare >= 0:      # the same point as HOLD THE BURN
                self.assertEqual(want == RISKY, p.strategy.hold_per_lap is not None)
        short = self.plan(1781.8, True, (16.7983 - 0.6) * 3.154 + 0.3)
        self.assertEqual(fuel_colour(short, in_pits=True), FG)


class TestTheReserveIsNotAnAlarm(unittest.TestCase):
    """Watkins Glen, 15 Dec 2026, 11.8 laps aboard and 11.6 to run at the burn
    being driven: the screen said BURN TOO HIGH and SAVE FUEL TO REACH THE
    FLAG, because the flag would be reached on 0.75% and not on 1%."""

    def plan(self, energy, timed):
        me = CarTiming(0.39, 108.54)
        remaining = 1240.0
        # A leader who crosses the line six seconds after the clock, so that
        # the race and the practice are the same number of laps.
        leader = me if timed else CarTiming(0.0, 124.6)
        return plan_fastest(
            now=2360.0, time_remaining=remaining, leader=leader, me=me,
            fuel_now=energy, sigma_leader=0.1, sigma_me=0.1,
            settings=FuelSettings(
                fuel_per_lap=3.059, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0),
            mc_runs=300, seed=3, on_the_clock=timed)

    def test_on_target_is_no_stop_and_no_save(self):
        for timed in (True, False):
            p = self.plan(11.85 * 3.059 + 0.3, timed)
            g = p.strategy
            self.assertAlmostEqual(p.laps_of_driving_left, 11.61, delta=0.01)
            self.assertEqual((g.stops_left, g.following_save), (0, False), timed)
            self.assertEqual(g.target_per_lap[1], "hold")
            self.assertGreater(g.limit_per_lap, 3.059)
            est = SimpleNamespace(limit_recent=(3.059, 3), in_pits=False)
            self.assertIsNone(burn_too_high(p, est))

    def test_really_short_still_says_so(self):
        for timed in (True, False):
            g = self.plan(11.3 * 3.059 + 0.3, timed).strategy
            self.assertTrue(g.stops_left or g.only_if_saving, timed)

    def test_the_tile_and_the_call_turn_together(self):
        for laps in (11.4, 11.55, 11.6, 11.62, 11.7, 12.0):
            p = self.plan(laps * 3.059 + 0.3, True)
            self.assertEqual(p.laps_of_fuel >= p.laps_of_driving_left - 1e-9,
                             p.strategy.options[0].stops == 0, laps)


class TestTheCardsAgree(unittest.TestCase):
    """15 Dec 2026, 8.3 laps aboard, 8 likely, a 1% chance of 9: one card said
    LAST STOP - FILL TO 28, the other 0 STOPS."""

    def plan(self, energy, remaining=857.0, **kw):
        me = CarTiming(0.0, 108.5)
        return plan_fastest(
            now=2743.0, time_remaining=remaining, leader=me, me=me,
            fuel_now=energy, sigma_leader=1.0, sigma_me=1.5,
            settings=FuelSettings(
                fuel_per_lap=2.99, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0,
                pit_loss_sigma=5.0),
            mc_runs=1500, seed=3, on_the_clock=True, **kw)

    def test_no_stop_for_an_unlikely_lap(self):
        p = self.plan(25.2, 860.0)          # 3.5%: under 1% it is not shown
        self.assertEqual(p.recommended_laps, p.laps_to_flag + 1)
        self.assertLessEqual(p.extra_lap_probability, 0.10)
        if not has_display():
            self.skipTest('no display')
        from usd.ui import RISKY, fuel_colour
        tip = advice(p)
        self.assertTrue(tip.to_finish and tip.split)
        self.assertEqual(p.strategy.stops_left, 0)
        self.assertAlmostEqual(tip.take, p.laps_to_flag * 2.99 + 0.3)
        self.assertAlmostEqual(tip.risky, (p.laps_to_flag + 1) * 2.99 + 0.3)
        self.assertTrue(p.short_if_extra_lap)
        self.assertEqual(fuel_colour(p), RISKY)
        self.assertEqual(p.strategy.target_per_lap[1], "hold")

    def test_above_the_limit_the_lap_has_to_be_covered(self):
        p = self.plan(25.2, stay_out_chance=0.0)
        self.assertFalse(p.finishes_on_this_tank
                         and not p.strategy.only_if_saving)
        self.assertTrue(p.strategy.options[0].stops)

    def test_the_limit_is_five_percent(self):
        # The owner, 15 Dec 2026: lowered from 10%. One figure for both uses.
        self.assertEqual(Config().split_threshold, 0.05)
        self.assertEqual(Readout(ok=False, status="").split_threshold, 0.05)
        p = self.plan(25.2, 862.0)          # 8.3 laps aboard, 8 likely
        self.assertTrue(0.05 < p.extra_lap_probability <= 0.10)
        self.assertFalse(p.short_if_extra_lap)
        self.assertTrue(p.strategy.options[0].stops)

    def test_the_two_cards_never_disagree(self):
        for remaining in (857.0, 862.0, 866.0):
            for energy in (5.0, 12.0, 20.0, 24.0, 25.2, 27.0, 28.0, 40.0):
                for limit in (0.0, 0.05, 0.10):
                    p = self.plan(energy, remaining, stay_out_chance=limit)
                    self.assertEqual(advice(p).to_finish,
                                     p.strategy.stops_left == 0,
                                     (remaining, energy, limit))

    def test_the_console_says_it_too(self):
        text = format_readout(Readout(
            ok=True, status="live", plan=self.plan(25.2, 860.0), estimate=Estimate(
                ok=True, energy=25.2, energy_per_lap=2.99)))
        self.assertIn("NEED TO FINISH", text)
        self.assertIn("IF EXTRA LAP", text)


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
        from usd.ui import Overlay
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
