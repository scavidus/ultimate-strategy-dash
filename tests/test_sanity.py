"""Faults found going over the whole screen as a solo endurance driver
(the owner, 15 Dec 2026)."""

import time
import unittest
from types import SimpleNamespace as N

from lmufuel.app import Engine, Readout
from lmufuel.config import Config
from lmufuel.estimator import PAUSED, ClockMonitor
from lmufuel.energy import StopClock
from lmufuel.render import advice, box_call, burn_to_spare, goal_view
from lmufuel.strategy import CarTiming, FuelSettings, plan_fastest

try:
    import tkinter as tk
    from lmufuel.ui import Overlay
    tk.Tk().destroy()
    DISPLAY = True
except Exception:
    DISPLAY = False


def plan(remaining, ve, leading=False, fraction=0.3, seed=1, service=0.0):
    me = CarTiming(fraction, 107.5)
    return plan_fastest(
        now=1.0, time_remaining=remaining,
        leader=me if leading else CarTiming(0.4, 97.5), me=me,
        i_am_leader=leading, fuel_now=ve, sigma_leader=1.0, sigma_me=1.0,
        seed=seed, settings=FuelSettings(
            fuel_per_lap=3.05, tank_capacity=100.0, reserve=1.0,
            refuel_rate=2.45, refuel_overhead=3.0, pit_lane_loss=28.0,
            pit_loss_sigma=5.0, pit_lane_fuel=0.3, other_service_time=service))


AT = N(my_laps_completed=40, my_fraction=0.3, limit_unit="%VE", limit_recent=None)


class TestLeading(unittest.TestCase):
    def test_a_line_crossed_just_before_zero_is_not_the_last(self):
        # The tenth crossing is a second or two short of the clock, or past it.
        p = plan(1041.0, 60.0, leading=True)
        self.assertTrue(p.distribution_available)
        self.assertGreater(p.extra_lap_probability, 0.05)
        self.assertEqual(p.recommended_laps, p.laps_to_flag + 1)
        self.assertGreater(p.energy_to_finish, p.energy_to_finish_likely)

    def test_no_stop_left_is_not_shown_as_a_fill(self):
        self.assertTrue(advice(plan(1000.0, 60.0, leading=True)).to_finish)

    def test_your_own_stop_moves_your_own_flag(self):
        # No stop: eleven crossings. Half a minute in the lane: ten.
        self.assertEqual(plan(1066.0, 60.0, leading=True).laps_to_flag, 11)
        self.assertEqual(plan(1066.0, 20.0, leading=True).laps_to_flag, 10)


class TestTheCall(unittest.TestCase):
    def test_the_last_lap_in_the_tank_is_called_at_any_stop(self):
        p = plan(6400.0, 4.0)
        self.assertGreater(p.strategy.stops_left, 1)
        self.assertEqual(goal_view(p, AT).text, "pit this lap")

    def test_with_more_stops_to_come_it_says_when(self):
        p = plan(6400.0, 40.0)
        self.assertGreater(p.strategy.stops_left, 1)
        self.assertEqual(goal_view(p, AT).lap,
                         f"lap {40 + p.strategy.stop_laps[0]}")
        self.assertIn("more stop", goal_view(p, AT).note)

    def test_before_the_window_opens_too(self):
        p = plan(5000.0, 95.0)
        self.assertEqual(p.strategy.stops_left, 1)
        self.assertFalse(p.is_last_stop)
        self.assertIn("window opens lap", goal_view(p, AT).note)

    def test_none_without_a_stop(self):
        self.assertEqual(goal_view(plan(700.0, 60.0), AT).title,
                         "no stop - to the flag")


class TestTheStrip(unittest.TestCase):
    def test_only_what_asks_something_of_the_driver(self):
        r = Readout(warnings=["baseline", "burn too high"],
                    background=["baseline"])
        self.assertEqual(r.alert, "burn too high")
        r.warnings.pop()
        self.assertEqual(r.alert, "")

    def test_a_stop_still_to_come_is_not_an_alert(self):
        p = plan(6400.0, 40.0)
        self.assertTrue(p.notes)
        self.assertEqual(p.alerts, [])


class TestThePausedClock(unittest.TestCase):
    def monitor(self, readings):
        now = [0.0]
        m = ClockMonitor()
        m._clock = lambda: now[0]
        for t, left in readings:
            now[0] = t
            m.update(left, 100.0, 5)
        return m.verdict()

    def test_ticking_then_flat_is_a_pause(self):
        run = [(t, 1000.0 - t) for t in range(10)]
        self.assertEqual(self.monitor(run + [(t, 991.0) for t in range(10, 30)]),
                         (False, PAUSED))

    def test_flat_from_the_start_is_still_not_trusted(self):
        ok, why = self.monitor([(t, 1000.0) for t in range(10)])
        self.assertFalse(ok)
        self.assertNotEqual(why, PAUSED)


class TestTheGameGoesQuiet(unittest.TestCase):
    def test_the_engine_knows_how_long(self):
        eng = Engine(Config(source="rest", log_races=False))
        self.assertEqual(eng.silent_for, 0.0)        # never had an answer
        eng._last_read = time.monotonic() - 60.0
        self.assertGreater(eng.silent_for, eng.SILENT_AFTER)


class TestTheStopCountdown(unittest.TestCase):
    """The owner's stop of 15 Dec 2026, from the race log: in with 78.3 %VE, the
    hose from about 1421.7 to 1430.5, a 30 s repair and four tyres, and away
    at about 1473."""

    def frames(self, menu=100.0, repair=30.0, tyres=13.0, target=100.0):
        clock, out = StopClock(), {}
        for i in range(0, 320):
            t = 1400.0 + i * 0.25
            level = min(menu, 78.33 + max(0.0, t - 1421.7) * 2.46)
            out[t] = clock.update(t, level, target, 2.5, 3.0,
                                  None if repair == 0.0 else tyres + repair,
                                  116.0 if t < 1473.0 else 116.0 + (t - 1473) * 16)
        return out

    def test_it_ends_when_the_car_left(self):
        f = self.frames()
        state, whole = f[1410.0]
        self.assertEqual(state, "before")
        self.assertAlmostEqual(whole, 21.67 / 2.5 + 3.0 + 43.0, delta=0.1)
        for t in (1425.0, 1430.0, 1440.0, 1460.0, 1472.0):
            state, left = f[t]
            self.assertEqual(state, "left", t)
            self.assertAlmostEqual(left, 1473.5 - t, delta=1.5, msg=t)
        self.assertEqual(f[1475.0], ("done", 0.0))

    def test_less_in_the_menu_than_planned(self):
        # 90 asked for, 100 planned: the hose is out at 1426.4.
        state, left = self.frames(menu=90.0)[1430.0]
        self.assertAlmostEqual(left, 43.0 - 3.6, delta=0.6)

    def test_a_repair_of_unknown_length_is_not_timed(self):
        self.assertEqual({s for s, _ in self.frames(repair=0.0).values()}, {""})

    def test_the_words(self):
        for state, seconds, text in (
                ("before", 54.2, "STOP TAKES 55s"),
                ("left", 31.4, "32s LEFT IN THE BOX"),
                ("left", 0.0, "ANY MOMENT NOW"),
                ("done", 0.0, "STOP DONE"), ("", 0.0, None)):
            self.assertEqual(
                box_call(Readout(box_state=state, box_seconds=seconds)), text)

    def test_through_the_engine(self):
        from lmufuel.estimator import Estimate
        from lmufuel.model import CarSnapshot, Snapshot
        eng = Engine(Config(source="rest", log_races=False))
        me = CarSnapshot(slot_id=1, is_player=True, in_pits=True,
                         lap_distance=116.0)
        snap = Snapshot(cars=[me], repair_seconds=0.0, repair_choice="clean")
        r = Readout(ok=True, plan=plan(2000.0, 12.0), snapshot=snap,
                    pit_stop=True, pit_level=12.0,
                    estimate=Estimate(ok=True, session_elapsed=100.0,
                                      refuel_rate=2.5))
        state, seconds = eng._time_the_stop(r, 4)
        self.assertEqual(state, "before")
        self.assertAlmostEqual(
            seconds, (r.plan.fill_to - 12.0) / 2.5 + eng.cfg.refuel_overhead
            + eng.cfg.tyre_change_time, places=3)
        r.pit_stop = False
        self.assertEqual(eng._time_the_stop(r, 4), ("", 0.0))


class TestFuelToSpare(unittest.TestCase):
    def test_no_ideal_burn_nobody_could_reach(self):
        e = N(limit_recent=(3.02, 3), limit_unit="%VE", in_pits=False)
        self.assertTrue(burn_to_spare(plan(700.0, 60.0), e))
        # A stop to come, or a tank that only just reaches: it is a target.
        self.assertFalse(burn_to_spare(plan(2000.0, 60.0), e))
        self.assertFalse(burn_to_spare(plan(700.0, 25.0), e))


@unittest.skipUnless(DISPLAY, "needs a display")
class TestOnScreen(unittest.TestCase):
    def setUp(self):
        cfg = Config(source="rest", log_races=False)
        cfg.window_w, cfg.window_h = 1024, 600
        self.app = Overlay(cfg, autostart=False, fullscreen=True)
        from tools.testscreen import corner
        self.app.geometry("1024x600" + corner())

    def tearDown(self):
        for job in self.app.tk.call("after", "info"):
            self.app.after_cancel(job)          # the ticks started here
        self.app.engine.close()
        self.app.destroy()

    def show(self, p):
        from lmufuel.estimator import Estimate
        from lmufuel.model import Snapshot
        e = Estimate(ok=True, energy=60.0, energy_per_lap=3.05, fuel=58.0,
                     fuel_reported=True, fuel_ratio=0.98, my_pace=107.5,
                     leader_pace=97.5, my_class="GT3", my_fraction=0.3,
                     my_laps_completed=40, energy_last_lap=3.02)
        self.app._render(Readout(ok=True, status="live", plan=p, estimate=e,
                                 snapshot=Snapshot()))
        for _ in range(5):
            self.app.update()

    def test_old_numbers_are_taken_away(self):
        self.show(plan(2000.0, 60.0))
        self.assertNotEqual(self.app.lbl_add.cget("text"), "--")

        def dead():
            raise OSError("refused")
        self.app.engine.poll = dead
        self.app.engine._last_read = time.monotonic() - 1.0
        self.app._tick()
        self.assertNotEqual(self.app.lbl_add.cget("text"), "--")   # a hiccup
        self.app.engine._last_read = time.monotonic() - 60.0
        self.app._tick()
        self.assertEqual(self.app.lbl_add.cget("text"), "--")

    def test_a_day_of_stops_is_still_readable(self):
        self.show(plan(86300.0, 100.0))
        c = self.app.timeline
        boxes = sorted(c.bbox(i) for i in c.find_all() if c.type(i) == "text"
                       and c.itemcget(i, "text").isdigit())
        for a, b in zip(boxes, boxes[1:]):
            self.assertLessEqual(a[2], b[0] + 2, boxes)
        self.assertEqual(len(c.find_withtag("pin")), 2)
        self.assertTrue(c.find_withtag("tick"))

    def test_a_few_stops_keep_their_pins(self):
        p = plan(6400.0, 40.0)
        self.show(p)
        self.assertEqual(len(self.app.timeline.find_withtag("pin")),
                         p.strategy.stops_left)


if __name__ == "__main__":
    unittest.main()
