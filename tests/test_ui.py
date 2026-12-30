"""Smoke tests for the overlay window itself.

These need a display and skip without one. They exist because two bugs reached
a live session through the render path: a field renamed in the estimator, and
a label left at `wraplength=1`, which made "waiting for telemetry" come out one
letter per line.
"""
import contextlib
import os
import unittest

from tools.testscreen import corner
from usd.render import wrap_width
from usd import ui as ui_mod
from usd.ui import FG


def has_display():
    if os.name == "nt":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


class TestWrapWidth(unittest.TestCase):
    def test_an_unmapped_window_still_gives_a_usable_width(self):
        # Tk reports 1 before the window is mapped; wrapping at 1 pixel puts
        # one character on each line.
        self.assertGreaterEqual(wrap_width(1), 260)

    def test_it_follows_the_window(self):
        self.assertEqual(wrap_width(515), 475)
        self.assertGreater(wrap_width(800), wrap_width(500))

    def test_it_never_goes_below_the_floor(self):
        for width in (-100, 0, 1, 50, 299):
            self.assertGreaterEqual(wrap_width(width), 260)


class TestOneCase(unittest.TestCase):
    """Everything on screen in capitals; units keep their case."""

    def test_words_are_capitals(self):
        from usd.ui import caps
        self.assertEqual(caps("full tank - 1 more after it"),
                         "FULL TANK - 1 MORE AFTER IT")
        self.assertEqual(caps("lane 36s Spa-Francorchamps"),
                         "LANE 36s SPA-FRANCORCHAMPS")

    def test_units_keep_their_case(self):
        from usd.ui import caps
        self.assertEqual(caps("TYRES 52s remembered x3"),
                         "TYRES 52s REMEMBERED x3")
        self.assertEqual(caps("84 L"), "84 L")
        self.assertEqual(caps("max 6.46 L a lap"), "MAX 6.46 L A LAP")
        self.assertEqual(caps("stop 24s at 0.40 s/% x1"),
                         "STOP 24s AT 0.40 s/% x1")
        self.assertEqual(caps("3.10 %VE"), "3.10 %VE")

    def test_nothing_to_write_stays_nothing(self):
        from usd.ui import caps
        self.assertEqual(caps(""), "")


class TestWindowSizing(unittest.TestCase):
    """The window is sized from the display; the type is sized from the window.

    No display needed: these are the arithmetic, not the widgets.
    """

    def test_a_fraction_is_of_the_area_not_the_edge(self):
        # The one that is easy to get wrong: half the AREA is 1/sqrt(2) on
        # each edge, about 0.707, not a half.
        from usd.ui import window_for_screen
        self.assertEqual(window_for_screen(2560, 1440, 0.25), (1280, 720))
        self.assertEqual(window_for_screen(2560, 1440, 0.125), (905, 509))
        self.assertEqual(window_for_screen(2560, 1440, 1.0), (2560, 1440))

    def test_the_default_is_half_the_area_of_a_quarter_screen(self):
        from usd.ui import DEFAULT_SCREEN_FRACTION, window_for_screen
        quarter = window_for_screen(2560, 1440, 0.25)
        default = window_for_screen(2560, 1440)
        self.assertEqual(DEFAULT_SCREEN_FRACTION, 0.125)
        self.assertAlmostEqual((default[0] * default[1])
                               / (quarter[0] * quarter[1]), 0.5, places=2)

    def test_it_keeps_the_shape_of_the_screen(self):
        from usd.ui import window_for_screen
        w, h = window_for_screen(2560, 1440)
        self.assertAlmostEqual(w / h, 2560 / 1440, places=2)

    def test_a_window_never_goes_below_what_the_layout_needs(self):
        from usd.ui import floor_size, window_for_screen
        self.assertEqual(window_for_screen(800, 600, 0.001), floor_size())

    def test_the_floor_scales_by_exactly_the_minimum(self):
        from usd.ui import MIN_SCALE, fit_scale, floor_size
        self.assertAlmostEqual(fit_scale(*floor_size()), MIN_SCALE, places=3)

    def test_the_drawn_size_scales_by_exactly_one(self):
        # The guard that keeps every existing window and screenshot honest:
        # an overlay at the drawn size must look exactly as it always has.
        from usd.ui import BASE_H, BASE_W, fit_scale
        self.assertEqual(fit_scale(BASE_W, BASE_H), 1.0)

    def test_it_scales_by_the_tighter_of_the_two_axes(self):
        # Twice the width but only one and a half times the height: height is
        # what may be scaled by, because anything more would push the margin
        # bar off the bottom edge.
        from usd.ui import BASE_H, BASE_W, fit_scale
        self.assertAlmostEqual(fit_scale(BASE_W * 2, int(BASE_H * 1.5)), 1.5,
                               places=3)

    def test_it_shrinks_as_well_as_grows(self):
        # Half the area is 1/sqrt(2) on each edge, and the type follows it.
        from usd.ui import fit_scale, window_for_screen
        self.assertAlmostEqual(fit_scale(*window_for_screen(2560, 1440)),
                               0.7071, places=3)

    def test_it_stops_shrinking_at_the_floor(self):
        from usd.ui import MIN_SCALE, fit_scale
        self.assertEqual(fit_scale(200, 200), MIN_SCALE)


@unittest.skipUnless(has_display(), "needs a display")
class TestChooseDisplay(unittest.TestCase):
    """Which display the overlay opens on. Pure: no window needed."""

    RIG = [(2535, -1440, 2560, 1440),      # the monitor above
           (4346, 1440, 1024, 600),        # the dash screen
           (0, 0, 7680, 1440)]             # Surround, one display to Windows

    def test_the_smallest_is_the_dash_screen(self):
        from usd.ui import choose_display
        self.assertEqual(choose_display(self.RIG, "smallest"),
                         (4346, 1440, 1024, 600))

    def test_saved_goes_where_the_window_was_left(self):
        from usd.ui import choose_display
        self.assertIsNone(choose_display(self.RIG, "saved"))

    def test_a_single_display_is_never_taken_over(self):
        from usd.ui import choose_display
        self.assertIsNone(choose_display([(0, 0, 1920, 1080)], "smallest"))
        self.assertIsNone(choose_display([], "smallest"))

    def test_a_new_user_gets_a_window_on_the_main_display(self):
        # The owner, 23 Dec 2026: for whoever downloads it, not only that rig.
        from usd.config import Config
        from usd.ui import choose_display, visible_spot
        two = [(0, 0, 1920, 1080), (1920, 0, 1680, 1050)]
        cfg = Config()
        for screens in (two, two[:1], two[::-1]):
            self.assertIsNone(choose_display(screens, cfg.screen))
            self.assertEqual(visible_spot(None, 900, 500, screens), (510, 290))

    def test_a_window_left_on_a_display_that_is_gone_comes_back(self):
        from usd.ui import visible_spot
        main, left = (0, 0, 1920, 1080), (-1920, 0, 1920, 1080)
        self.assertEqual(visible_spot((-1500, 100), 900, 500, [main, left]),
                         (-1500, 100))
        self.assertEqual(visible_spot((-1500, 100), 900, 500, [main]),
                         (510, 290))
        self.assertEqual(visible_spot((100, -200), 900, 500, [main]), (510, 290))
        # Larger than the display: its corner stays on it.
        self.assertEqual(visible_spot(None, 2000, 1200, [main]), (0, 0))
        self.assertEqual(visible_spot((5, 5), 900, 500, []), (5, 5))

    def test_the_smallest_is_filled_once_it_is_asked_for(self):
        from usd.config import Config
        self.assertEqual(Config().screen, "saved")
        self.assertTrue(Config().fullscreen)

    def test_the_layout_scales_to_fill_the_dash_screen(self):
        from usd.ui import MIN_SCALE, fit_scale
        self.assertAlmostEqual(fit_scale(1024, 600), 0.8)
        self.assertGreater(fit_scale(1024, 600), MIN_SCALE)


class TestOverlayRenders(unittest.TestCase):
    def setUp(self):
        from usd.config import Config
        from usd.ui import Overlay
        # autostart=False: otherwise the engine's first tick can fire during
        # update() and overwrite whatever readout the test just rendered.
        self.app = Overlay(Config(source="sim"), stop_in=1, autostart=False)
        # The size the layout was drawn at, and a quarter of the 1440p screen
        # it runs on. Anything smaller squeezes it; see TestLayoutAtOtherSizes.
        self.app.geometry("1280x720" + corner())
        self.app.update()

    def tearDown(self):
        try:
            self.app.engine.close()
        finally:
            self.app.destroy()

    def readout(self, **kw):
        from usd.app import Readout
        return Readout(**kw)

    def test_the_save_target_on_screen_goes_to_the_sound(self):
        from unittest import mock
        from usd.render import Goal

        def shown(r):
            self.app._set_goal(Goal("save", "12", "laps", step="+3",
                                    step_laps="12.4 laps"))

        with mock.patch.object(self.app, "after", lambda *a, **k: None), \
                mock.patch.object(self.app, "_render", shown), \
                mock.patch.object(self.app, "chime") as chime:
            self.app._tick()
            self.assertEqual(chime.see.call_args[0][0], "+3")
            self.app._render = lambda r: None       # nothing said this time
            self.app._tick()
            self.assertEqual(chime.see.call_args[0][0], "")

    def test_figures_go_when_the_plan_keeps_failing(self):
        """The game answers but no plan can be made: after a few updates in
        a row the old figures are taken away, not left standing as live."""
        from unittest import mock

        def broken():
            raise ValueError("no plan")

        with mock.patch.object(self.app.engine, "poll", lambda: None), \
                mock.patch.object(self.app.engine, "readout", broken), \
                mock.patch.object(self.app, "after", lambda *a, **k: None), \
                mock.patch.object(self.app, "_blank") as blank:
            for _ in range(self.app.FAILS_BEFORE_BLANK - 1):
                self.app._tick()
            blank.assert_not_called()           # one hiccup blanks nothing
            self.app._tick()
            blank.assert_called_once()
            self.assertIn("no plan", blank.call_args[0][0])

    def settle(self, timeout=3.0):
        """Pump events until the window manager has actually mapped us.

        Geometry queries answer 1 until then, so any test that measures a
        widget has to wait; config queries (text, colours, wraplength) do not.
        """
        import time
        deadline = time.monotonic() + timeout
        while self.app.winfo_width() <= 1 and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.02)
        self.app.update_idletasks()
        self.app.update()

    def tile(self, tile):
        """(value, caption) as one line each, however the caption broke."""
        val, cap = tile
        return val.cget("text"), cap.cget("text").replace("\n", " / ")

    def test_the_pit_menu_sets_the_tyres(self):
        from usd.model import Snapshot
        for menu, want in ((4, ("+13s", "4 TYRES")), (2, ("+5s", "2 TYRES")),
                           (1, ("+5s", "1 TYRE")), (0, ("NO", "TYRE CHANGE")),
                           (None, ("--", "TYRES - NOT READ"))):
            self.app.engine._last_snapshot = Snapshot(pit_menu_tyres=menu)
            self.app._render(self.app.engine.readout())
            self.assertEqual(self.tile(self.app.tile_tyres), want)
        # And there is no key for it any more.
        self.assertFalse(self.app.bind("<Key-t>"))

    def test_the_fourth_tile_is_the_damage(self):
        from usd.model import Snapshot
        from usd.ui import DIM, WARN
        for seconds, choice, want, colour in (
                (113.4, "all", ("+113s", "REPAIR ALL"), WARN),
                (30.0, "body", ("+30s", "REPAIR BODY"), WARN),
                (30.0, "none", ("NO", "REPAIR - CAR DAMAGED"), WARN),
                (0.0, "clean", ("NO", "DAMAGE"), DIM),
                (None, None, ("--", "DAMAGE - NOT READ"), DIM)):
            self.app._render(self.readout(
                ok=False, status="waiting for energy per lap",
                snapshot=Snapshot(repair_seconds=seconds, repair_choice=choice)))
            self.assertEqual(self.tile(self.app.tile_repair), want)
            self.assertEqual(self.app.tile_repair[0].cget("fg"), colour)

    def test_the_result_fits_under_the_place(self):
        from usd.estimator import Estimate
        from usd.app import FINISHED
        from usd.model import Snapshot
        result = dict(unit="% tank", left=0.1, from_lap=136, burn=12.34, normal=9.99,
                      stops=[dict(lost=1234.0, expected=1000.0)] * 12,
                      count=dict(right_from=196),
                      note="filled to 100 on lap 168  -  asked 100% of a tank")
        self.app._render(self.readout(
            ok=False, status=FINISHED, result=result, snapshot=Snapshot(session_type="RACE1"),
            estimate=Estimate(my_place=2, field_size=30)))
        self.settle()
        c = self.app.finish
        for i in range(4):
            tile = c.bbox(f"tile{i}")
            for what in ("value", "caption"):
                box = c.bbox(f"{what}{i}")
                self.assertLess(box[2], tile[2], c.itemcget(f"{what}{i}", "text"))
                # By the middle: the box has blanks over and under the capitals.
                self.assertTrue(tile[1] < (box[1] + box[3]) / 2 < tile[3])
        band = c.bbox("chequer")
        self.assertLess(abs((c.bbox("tile0")[0] - band[0])
                            - (band[2] - c.bbox("tile3")[2])), 3)
        self.assertLess(c.bbox("line")[3], c.bbox("note")[1] + 4)
        self.assertGreater(c.bbox("cup")[1], band[1])

    def test_no_tile_is_wider_than_its_quarter(self):
        # The longest things each can say, all at once.
        from usd.model import Snapshot
        r = self.live(0.60)
        r.tyres, r.tyre_count, r.tyres_from, r.tyre_text = True, 4, "menu", "13s config"
        for snap in (Snapshot(repair_seconds=113.4, repair_choice="body"),
                     Snapshot(repair_choice="all"),
                     Snapshot(repair_seconds=30.0, repair_choice="none")):
            r.snapshot = snap
            r.repair_pays = 12.2 if snap.repair_choice == "body" else None
            r.repair_verdict = "yes" if snap.repair_choice == "none" else ""
            r.tyre_advice = "new" if snap.repair_choice != "all" else "keep"
            r.tyres = snap.repair_choice != "none"      # then "SET 4"
            self.app._render(r)
            self.settle()
            for val, cap in (self.app.tile_laps, self.app.tile_stay,
                             self.app.tile_tyres, self.app.tile_repair):
                self.assertLessEqual(cap.master.winfo_reqwidth(),
                                     cap.master.master.winfo_width(),
                                     (val.cget("text"), cap.cget("text")))
        # The other thing the second tile can say: the laps in the tank.
        self.app._render(self.live(fuel=90.0))
        self.settle()
        val, cap = self.app.tile_stay
        self.assertEqual(cap.cget("text"), "OF VE LEFT IN CAR")
        self.assertLessEqual(cap.master.winfo_reqwidth(),
                             cap.master.master.winfo_width())

    def test_the_waiting_state_wraps_as_text_not_as_a_column(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.app.update()
        self.assertGreaterEqual(int(self.app.lbl_wait_for.cget("wraplength")), 260,
                                "a small wraplength stacks the letters")

    def test_the_waiting_state_says_something_useful(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.assertIn("waiting", self.app.lbl_wait.cget("text").lower())
        self.assertEqual(self.app.lbl_add.cget("text"), "--")

    def live(self, my_fraction: float = 0.6, fuel: float = 30.0):
        """A complete readout, built directly so the test is deterministic.

        `my_fraction` moves the car round the lap, which is what decides
        whether an extra lap is on the cards - and so which state the
        display is in. See the scenario positions in CLAUDE.md.
        """
        from usd.estimator import Estimate
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        plan = plan_stop(
            now=0.0, time_remaining=1800.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(my_fraction, 232.0),
            fuel_now=fuel,
            settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
            mc_runs=200, seed=3,
        )
        est = Estimate(ok=True, energy=30.0, energy_per_lap=7.4, fuel=25.2,
                       fuel_reported=True, fuel_ratio=0.84,
                       ratio_source="telemetry", my_pace=232.0,
                       leader_pace=208.0, leader_class="Hypercar",
                       my_fraction=my_fraction,
                       time_remaining=1800.0, refuel_seconds_per_percent=0.40)
        return self.readout(ok=True, status="live", plan=plan, estimate=est,
                            source="test")

    def test_a_live_readout_renders_every_field(self):
        self.app._render(self.live())
        self.app.update()
        self.assertNotEqual(self.app.lbl_add.cget("text"), "--")
        self.assertFalse(self.app.col_risky.winfo_manager())      # no gamble shown
        self.assertTrue(self.app.lbl_goal_num.cget("text"))
        self.assertRegex(self.app.lbl_goal_lap.cget("text"),
                         r"^(PIT|FINISH) LAP \d")
        # The unit and the litres beside the number, neither said twice.
        self.assertEqual(self.app.lbl_unit.cget("text"), "% VE")
        self.assertRegex(self.app.lbl_litres.cget("text"), r"^\d+ L$")
        self.assertEqual(self.app.lbl_fill_note.cget("text"), "")

    def test_the_save_target_has_its_own_box(self):
        """In reach of nothing else in the panel (the owner, 26 Dec 2026)."""
        from usd.render import NOTE_MOST, Goal
        app = self.app
        app._render(self.live())
        app.update()
        self.assertFalse(app.step_box.winfo_manager())      # no such page here
        top = app.lbl_goal_lap.winfo_rooty()
        # The lap stands still and the box keeps its width, whatever they say.
        wide = set()
        for goal in (Goal("pit in", "3.0", "laps", "lap 7", step="NONE",
                          step_laps="30.1 laps"),
                     Goal("pit in", "130.0", "laps", "lap 207", step="+4",
                          step_laps="1.0 lap"),
                     Goal("no stop if you save", "30.4", "laps", "27 or 28",
                          step="+3", step_laps="30.1 laps")):
            app._set_goal(goal)
            app.update()
            wide.add(app.step_box.winfo_width())
            self.assertEqual(app.lbl_goal_lap.winfo_rooty(), top)
        self.assertEqual(len(wide), 1)
        for size in ("1280x720", "1024x600"):
            app.geometry(size + corner())
            app._set_goal(Goal("no stop if you save", "30.4", "laps", "27 or 28",
                               note="stay under 12.88 % VE  -  then 23 more"[:NOTE_MOST], step="+4", step_laps="30.1 laps"))
            app.update()
            box, lap, note = app.step_box, app.lbl_goal_lap, app.lbl_goal_note
            self.assertTrue(box.winfo_ismapped())
            low = (lap.winfo_rooty() + lap.winfo_height()
                   - app.f_goal_lap.metrics("descent"))
            self.assertLess(low, box.winfo_rooty())
            self.assertLess(note.winfo_rootx() + note.winfo_reqwidth(), box.winfo_rootx())
            # The burn, the lap and the box: one column.
            self.assertEqual((lap.winfo_rootx(), lap.winfo_width(), lap["bg"]),
                             (box.winfo_rootx(), box.winfo_width(), box["bg"]))
            self.assertEqual((app.gauge.winfo_reqwidth(), app.gauge["bg"]),
                             (box.winfo_reqwidth(), box["bg"]))
            for text in ("lap 7", "27 or 28", "127 or 128", "lap 888"):
                app._set_goal(Goal("pit in", "3.0", "laps", text, step="+1"))
                x0, _, x1, _ = lap.bbox("all")
                self.assertGreaterEqual(min(x0, lap.winfo_width() - x1), 0, text)
                words = [lap.bbox(i) for i in lap.find_all()]
                for a, b in zip(words, words[1:]):
                    self.assertLess(a[2], b[0], text)
            x0, y0, x1, y1 = box.bbox("all")
            self.assertGreaterEqual(min(x0, box.winfo_width() - x1), 0)
        app.geometry("1280x720" + corner())
        app._set_goal(Goal("pit in", "3.0", "laps", "lap 7"))
        app.update()
        self.assertFalse(app.step_box.winfo_manager())
        self.assertEqual(app.lbl_goal_lap.winfo_rooty(), top)

    def test_a_low_chance_shows_safe_and_risky_side_by_side(self):
        from usd.estimator import Estimate
        from usd.render import fill_percent
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        from usd.ui import RISKY, SAFE
        S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                         refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3)
        p = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                      me=CarTiming(0.70, 210.0), fuel_now=25.0, settings=S,
                      sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        est = Estimate(ok=True, energy=25.0, energy_per_lap=7.4, fuel=21.0,
                       fuel_reported=True, fuel_ratio=0.84, ratio_source="telemetry",
                       my_pace=210.0, leader_pace=210.0, time_remaining=2100.0)
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
        self.app.update()
        self.assertTrue(self.app.col_risky.winfo_manager())       # shown
        # Levels to fill TO at the PLANNED stop, whole numbers rounded up, as
        # the pit menu takes them. What a stop now would take is on the tile.
        last = p.strategy.last_stop
        self.assertEqual(self.app.lbl_add.cget("text"), fill_percent(last.fill_to))
        self.assertEqual(self.app.lbl_add_risky.cget("text"),
                         fill_percent(last.fill_to_exact))
        self.assertEqual(self.app.tile_stay[0].cget("text"),
                         fill_percent(p.fill_to) + "%")
        self.assertEqual(self.app.lbl_tag.cget("text"), "SAFE")
        self.assertEqual(self.app.lbl_tag_risky.cget("text"), "RISKY")
        for lbl in (self.app.lbl_tag, self.app.lbl_add):
            self.assertEqual(lbl.cget("fg"), SAFE)
        for lbl in (self.app.lbl_tag_risky, self.app.lbl_add_risky):
            self.assertEqual(lbl.cget("fg"), RISKY)
        # And it goes away again on a settled readout.
        self.app._render(self.live())
        self.app.update()
        self.assertFalse(self.app.col_risky.winfo_manager())

    def bar_text(self, tag):
        c = self.app.canvas
        items = c.find_withtag(tag)
        return "".join(c.itemcget(i, "text") for i in items) or None

    def test_the_other_lap_count_in_a_tile_is_lit(self):
        # The owner, 23 Dec 2026: 27.4 in TO FLAG, 27.4 IF EXTRA LAP.
        from usd import ui
        from usd.render import to_run_text

        def lit(cap):
            return [cap.itemcget(i, "text") for i in cap.find_all()
                    if cap.itemcget(i, "fill") == ui.LIT]
        r = self.live(0.60)
        self.assertGreater(r.plan.recommended_laps, r.plan.laps_to_flag)
        self.app._render(r)
        self.app.update()
        cap = self.app.tile_laps[1]
        self.assertEqual(lit(cap), [to_run_text(r.plan)])
        self.assertLessEqual(cap.bbox("all")[2], cap.winfo_width() + 1)
        self.assertEqual(lit(self.app.tile_stay[1]), [])
        self.app._blank("x")
        self.assertEqual(lit(cap), [])

    def test_the_seconds_under_the_bar_have_a_colour_of_their_own(self):
        # The owner, 23 Dec 2026: so that they stand out. No other meaning's.
        from usd import ui
        self.assertNotIn(ui.LIT, (ui.FG, ui.DIM, ui.GOOD, ui.WARN, ui.BAD,
                                   ui.STRAT))
        self.app._render(self.live())
        self.app.update()
        c = self.app.canvas
        for tag in ("earlier", "later"):
            items = c.find_withtag(tag)
            lit = [c.itemcget(i, "text") for i in items
                   if c.itemcget(i, "fill") == ui.LIT]
            self.assertEqual(len(lit), 1)
            self.assertRegex(lit[0], r"^\d+s$")
            for a, b in zip(items, items[1:]):      # in line, not over it
                self.assertLessEqual(abs(c.bbox(b)[0] - c.bbox(a)[2]), 3)
        self.assertLessEqual(c.bbox("later")[2], c.winfo_width())

    def test_both_thresholds_are_the_ends_of_the_bar(self):
        self.app._render(self.live())
        self.app.update()
        from usd.render import laps_text
        p = self.live().plan
        end, n = p.race_end, p.laps_to_flag
        # Each end gives the seconds it would take, under its -1 or +1 LAP:
        # the sum is left to you (the owner, 23 Dec 2026).
        self.assertEqual(self.bar_text("later"),
                         f"IF LEADER {end.buffer:.0f}s LATER")
        self.assertEqual(self.bar_text("earlier"),
                         f"IF LEADER "
                         f"{end.save_lap_threshold:.0f}s EARLIER")
        # And the marker carries the expected count, inside its own outline.
        self.assertEqual(self.bar_text("likely"), laps_text(p, n) + " LAPS")
        c = self.app.canvas
        x0, _, x1, _ = c.bbox("you")
        t0, _, t1, _ = c.bbox("likely")
        self.assertTrue(x0 < t0 and t1 < x1)
        # A number line: fewer laps on the left, more on the right.
        c = self.app.canvas
        x = lambda tag: c.bbox(c.find_withtag(tag)[0])[0]
        self.assertLess(x("minus"), x("plus"))
        self.assertLess(x("earlier"), x("later"))
        # And the marker carries the count expected now.
        # And nothing about them survives as a tile or a small-print line.
        self.assertFalse(hasattr(self.app, "tile_later"))
        self.assertFalse(hasattr(self.app, "tile_earlier"))
        self.assertFalse(hasattr(self.app, "lbl_margin"))

    def test_the_names_at_the_bars_ends_mirror_each_other(self):
        """As far from the bar, and from the window's edge, on both sides."""
        self.app._render(self.live())
        self.app.update()
        c = self.app.canvas
        a0, _, a1, _ = c.bbox("minus")
        b0, _, b1, _ = c.bbox("plus")
        w = c.winfo_width()
        self.assertAlmostEqual(a0, w - b1, delta=2)
        self.assertAlmostEqual(a1, w - b0, delta=2)

    def test_no_stop_left_shows_the_laps_in_the_tank(self):
        self.app._render(self.live(fuel=90.0))
        self.app.update()
        val, cap = self.app.tile_stay
        self.assertEqual(cap.cget("text"), "OF VE LEFT IN CAR")
        # Against the laps to the flag, which the goal has.
        self.assertTrue(val.cget("text").endswith(" LAPS"))
        self.assertGreater(float(val.cget("text").split()[0]),
                           float(self.app.lbl_goal_num.cget("text")))

    def test_the_name_of_the_limit_is_held_in_the_pits(self):
        r = self.live(fuel=90.0)
        self.app._render(r)
        r.pit_stop, r.estimate.limit_unit = True, "L"
        self.app._render(r)
        self.assertIn("OF VE", self.app.tile_stay[1].cget("text"))
        r.pit_stop = False
        self.app._render(r)
        self.assertIn("OF FUEL", self.app.tile_stay[1].cget("text"))

    def test_the_tile_row_is_four_across(self):
        self.app._render(self.live())
        self.app.update()
        tiles = self.app.tile_laps[0].master.master.master
        self.assertEqual(len(tiles.grid_slaves()), 4)

    def test_the_status_strip_appears_only_for_warnings(self):
        clean = self.live()
        self.app._render(clean)
        self.app.update()
        self.assertFalse(self.app.foot.winfo_manager())          # hidden
        warned = self.live()
        warned.warnings = ["not trusting the race clock: frozen"]
        self.app._render(warned)
        self.app.update()
        self.assertTrue(self.app.foot.winfo_manager())           # shown
        self.assertIn("RACE CLOCK", self.app.lbl_status.cget("text"))
        self.app._render(clean)
        self.app.update()
        self.assertFalse(self.app.foot.winfo_manager())          # gone again

    def test_the_strip_never_shows_the_chip_explanation(self):
        self.app._render(self.live())
        self.app.update()
        self.assertNotIn("extra lap is possible", self.app.lbl_status.cget("text"))

    def test_while_waiting_the_strip_names_the_source(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap",
                                      source="LMU REST API at http://localhost:6397"))
        self.app.update()
        self.assertTrue(self.app.foot.winfo_manager())
        self.assertIn("REST", self.app.lbl_status.cget("text"))

    def test_the_bar_spans_the_canvas_not_a_fallback_width(self):
        # Regression: with the status strip hidden, the bar was once drawn at
        # its 240px fallback and never redrawn at the real width.
        self.app._render(self.live())
        self.settle()
        canvas = self.app.canvas
        self.assertGreater(canvas.winfo_width(), 400)     # really laid out
        xs = [canvas.bbox(i)[2] for i in canvas.find_withtag("shade")]
        self.assertTrue(xs)
        # The drawing - bar, and the zone name beyond its end - reaches the
        # canvas's right edge, and the bar itself most of the way.
        self.assertGreater(canvas.bbox("all")[2], canvas.winfo_width() - 10)
        self.assertGreater(max(xs), canvas.winfo_width() * 0.85)

    def test_the_bar_shades_from_sure_to_red_without_an_edge(self):
        from usd.ui import ZONE_BAD, ZONE_GOOD, ZONE_OFF
        self.app._render(self.live())
        self.settle()
        shade = self.app._shade
        row = [shade.get(x, 2) for x in range(shade.width())]
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        self.assertEqual((row[0], row[-1]), (rgb(ZONE_OFF), rgb(ZONE_BAD)))
        self.assertLessEqual(max(abs(p - q) for p, q in zip(
            row[len(row) // 2], rgb(ZONE_GOOD))), 3)
        step = max(abs(p - q) for a, b in zip(row, row[1:]) for p, q in zip(a, b))
        self.assertLessEqual(step, 3)
        self.app._render(self.live())
        self.assertIs(self.app._shade, shade)       # made once, not per frame

    def test_the_lap_count_is_said_under_the_bar(self):
        self.app._render(self.live())
        self.settle()
        c, call = self.app.canvas, self.app.lbl_risk
        self.assertNotEqual(call.cget("text"), "")
        left, right = c.bbox("earlier"), c.bbox("later")
        self.assertGreater(call.winfo_x(), left[2])
        self.assertLess(call.winfo_x() + call.winfo_width(), right[0])
        self.assertGreaterEqual(call.winfo_y(), c.bbox("you")[3] - 1)
        self.assertLessEqual(call.winfo_y() + call.winfo_height(),
                             c.winfo_height())

    def test_the_marker_stands_where_the_odds_are(self):
        from usd.render import odds_position
        self.app._render(self.live())
        self.settle()
        c = self.app.canvas
        bar, you = c.bbox("shade"), c.bbox("you")
        self.assertAlmostEqual(
            ((you[0] + you[2]) / 2 - bar[0]) / (bar[2] - bar[0]),
            odds_position(self.live().plan), delta=0.01)

    def test_one_meaning_per_colour(self):
        """Yellow means risk exists, green means safe - in every place at once."""
        from usd.ui import PANEL, RISKY, SAFE
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        from usd.estimator import Estimate
        S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                         refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3)
        est = Estimate(ok=True, energy=25.0, energy_per_lap=7.4, fuel=21.0,
                       fuel_reported=True, fuel_ratio=0.84, ratio_source="telemetry",
                       my_pace=210.0, leader_pace=210.0, time_remaining=2100.0)
        # A split: the pill, the laps and the RISKY column share one yellow,
        # the SAFE column is green, and the goal carries no colour at all.
        p = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                      me=CarTiming(0.70, 210.0), fuel_now=25.0, settings=S,
                      sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_add_risky.cget("fg"), RISKY)
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_risk.cget("bg"), RISKY)          # chip too
        self.assertEqual(self.app.tile_laps[0].cget("fg"), RISKY)      # and the tile
        self.assertEqual(self.app.lbl_goal_num.cget("fg"), FG)       # a plain goal
        # Settled: green, pill and fill alike.
        p0 = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                       me=CarTiming(0.20, 210.0), fuel_now=25.0, settings=S,
                       sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.assertEqual(p0.extra_lap_probability, 0.0)
        self.app._render(self.readout(ok=True, status="live", plan=p0, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_risk.cget("bg"), SAFE)

    def test_a_tank_that_cannot_hold_the_safe_load_reads_red_and_max(self):
        from usd.ui import BAD
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        from usd.estimator import Estimate
        probe_s = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                               refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                               pit_exit_fraction=0.05, pit_lane_fuel=0.3)
        probe = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                          me=CarTiming(0.70, 210.0), fuel_now=25.0, settings=probe_s,
                          sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        cap = probe.fuel_at_stop + (probe.add + probe.add_one_more_lap) / 2.0
        tight = FuelSettings(fuel_per_lap=7.4, tank_capacity=cap, reserve=1.0,
                             refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                             pit_exit_fraction=0.05, pit_lane_fuel=0.3)
        p = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                      me=CarTiming(0.70, 210.0), fuel_now=25.0, settings=tight,
                      sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.assertTrue(p.recommended_limited)
        est = Estimate(ok=True, energy=25.0, energy_per_lap=7.4, fuel_ratio=0.84,
                       my_pace=210.0, leader_pace=210.0, time_remaining=2100.0)
        # Staying out, the planned stop has the room, and that is the fill shown.
        from usd.ui import RISKY
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_context.cget("text"), "THEN FILL TO")
        self.assertNotEqual(self.app.lbl_add.cget("fg"), BAD)
        self.assertEqual(self.app.tile_laps[0].cget("fg"), RISKY)
        # Coming in, it has not.
        self.app._render(self.readout(ok=True, status="live", plan=p.made_now(),
                                      estimate=est))
        self.app.update()
        self.assertTrue(self.app.lbl_tag.cget("text").startswith("MAX"))
        self.assertEqual(self.app.lbl_add.cget("fg"), BAD)
        self.assertFalse(self.app.col_risky.winfo_manager())

    def test_the_tile_is_the_likely_count_with_the_extra_lap_under_it(self):
        # It was the other way round: 9.0 in big type beside EXTRA LAP
        # UNLIKELY read as a contradiction (the owner, 15 Dec 2026).
        # 0.60 is where this fixture straddles a crossing: 9 expected, 10
        # covered. Found by sweep, like the other scenario positions.
        from usd.render import to_run_text, laps_likely_text
        r = self.live(0.60)
        self.assertGreater(r.plan.recommended_laps, r.plan.laps_to_flag)
        self.app._render(r)
        self.app.update()
        caption = self.app.tile_laps[1].cget("text")
        self.assertIn(f"{to_run_text(r.plan)} IF EXTRA LAP", caption)
        self.assertEqual(self.app.tile_laps[0].cget("text"),
                         laps_likely_text(r.plan) + " LAPS")

    def test_l_cycles_the_leader_stop_count_and_never_persists_it(self):
        # auto -> 0 -> 1 -> 2 -> auto: the counts you might actually know.
        self.assertIsNone(self.app.cfg.leader_stops)
        seen = []
        for _ in range(5):
            self.app._cycle_leader_stops()
            seen.append(self.app.cfg.leader_stops)
        self.assertEqual(seen, [0, 1, 2, None, 0])
        # A fact about this race, not a setting: the window must not write
        # it back on quit.
        from usd.config import Config
        self.assertNotIn("leader_stops", Config.UI_OWNED)

@unittest.skipUnless(has_display(), "needs a display")
class TestLayoutAtOtherSizes(unittest.TestCase):
    """The two sizes either side of the one it was drawn at.

    The floor is where the packer starves whichever widget was packed last,
    and a bigger window is where the type has to actually grow rather than
    leaving the layout marooned in the middle.
    """

    @contextlib.contextmanager
    def window(self, w, h, fullscreen=False):
        """One overlay at a time.

        Overlay is a `tk.Tk`, and with two roots alive at once geometry
        queries answer for the wrong one: measuring a second window while
        the first was still up once reported a 1920x1080 layout as needing
        less height than the 1280x720 one.
        """
        import time
        from usd.config import Config
        from usd.ui import Overlay
        cfg = Config(source="sim")
        cfg.window_w, cfg.window_h = w, h
        app = Overlay(cfg, stop_in=1, autostart=False, fullscreen=fullscreen)
        try:
            # The plan's layout is the one with a fit to check; with no
            # plan there is only the waiting card.
            app._show_live(True)
            app.geometry(f"{w}x{h}" + corner())
            app.update()
            deadline = time.monotonic() + 3.0
            while app.winfo_width() <= 1 and time.monotonic() < deadline:
                app.update()
                time.sleep(0.02)
            app.update_idletasks()
            app.update()
            yield app
        finally:
            app.engine.close()
            app.destroy()

    def test_everything_fits_at_the_floor(self):
        from usd.ui import floor_size
        w, h = floor_size()
        with self.window(w, h) as app:
            # What the layout asks for, against the smallest window it is
            # ever drawn in. A shortfall here is the margin bar's caption
            # sliding under the status strip.
            self.assertLessEqual(app.winfo_reqheight(), h)
            self.assertLessEqual(app.winfo_reqwidth(), w)

    def test_the_dash_screen_fits_with_bigger_text(self):
        # Fullscreen on the 1024x600 dash, the text grows by 15% and no
        # caption is under 12 pt - and every live state still fits.
        from usd.app import Readout
        from usd.estimator import Estimate
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        with self.window(1024, 600, fullscreen=True) as app:
            self.assertGreaterEqual(app.f_small.cget("size"), 12)
            for frac, fuel, remaining in ((0.6, 30.0, 1800.0), (0.65, 25.0, 2100.0),
                                          (0.75, 25.0, 2100.0), (0.35, 60.0, 500.0)):
                plan = plan_stop(now=0.0, time_remaining=remaining,
                                 leader=CarTiming(0.4, 208.0),
                                 me=CarTiming(frac, 232.0), fuel_now=fuel,
                                 settings=FuelSettings(fuel_per_lap=7.4,
                                                       tank_capacity=100.0),
                                 mc_runs=200, seed=3)
                est = Estimate(ok=True, energy=fuel, energy_per_lap=7.4,
                               fuel_ratio=0.84, ratio_source="telemetry",
                               my_pace=232.0, leader_pace=208.0,
                               leader_class="Hypercar", my_fraction=frac,
                               time_remaining=remaining)
                app._render(Readout(ok=True, status="live", plan=plan,
                                    estimate=est, source="test",
                                    pit_lane_text="29s Spa-Francorchamps",
                                    pit_lane_known=True,
                                    warnings=["pit lane time for 'Some Very Long "
                                              "Track Name - Grand Prix Circuit' "
                                              "not known - using 45s from config "
                                              "until your first stop here measures "
                                              "it, and then some more words"]))
                app.update_idletasks()
                self.assertLessEqual(app.winfo_reqheight(), 600, frac)
                self.assertLessEqual(app.winfo_reqwidth(), 1024, frac)
                # A long warning is cut to the line, not run off the edge.
                self.assertTrue(app.lbl_status.cget("text").endswith("\u2026"))

    def test_the_lower_half_has_air_on_the_dash_screen(self):
        # The owner, 23 Dec 2026: crowded, under two half-empty panels.
        with self.window(1024, 600, fullscreen=True) as app:
            app._set_status("")
            app._show_live(True)
            app.update()
            foot = lambda w: w.winfo_rooty() + w.winfo_height()
            tiles = app.tile_laps[0].master.master.master
            for upper, lower in ((app.goal_card, app.stops_band),
                                 (app.stops_band, tiles), (tiles, app.canvas)):
                self.assertGreaterEqual(lower.winfo_rooty() - foot(upper), 6)

    def test_the_gaps_round_the_timeline_and_the_tiles_are_alike(self):
        # The owner, 23 Dec 2026: 24 px over the timeline, 47 under it.
        with self.window(1024, 600, fullscreen=True) as app:
            app._show_live(True)
            app.update()
            top = lambda w: w.winfo_rooty()
            foot = lambda w: w.winfo_rooty() + w.winfo_height()
            # What is seen: the pins from 2 px in, the marker likewise.
            gaps = (top(app.timeline) + 2 - foot(app.goal_card),
                    top(app.tiles) - (foot(app.timeline) - 2),
                    top(app.canvas) + 2 - foot(app.tiles))
            self.assertLessEqual(max(gaps) - min(gaps), 5, gaps)

    def test_a_window_that_is_not_fullscreen_keeps_its_text(self):
        from usd.ui import text_boost
        self.assertEqual(text_boost(1024, 600, False), (1.0, 0.0, 1.0))
        self.assertEqual(text_boost(1280, 720, True), (1.0, 0.0, 1.0))
        self.assertEqual(text_boost(1024, 600, True)[0], 1.15)

    def test_nothing_is_starved_at_the_floor(self):
        from usd.ui import floor_size
        w, h = floor_size()
        with self.window(w, h) as app:
            self.assertGreater(app.canvas.winfo_height(), 20)
            app._set_status("something to say")
            app.update()
            self.assertGreater(app.lbl_status.winfo_height(), 8)
            self.assertGreater(app.goal_card.winfo_height(), 150)

    def test_the_gaps_shrink_with_everything_else(self):
        # Unscaled padding is what stopped the layout going below seven
        # tenths: the gaps stayed put while the type around them shrank.
        from usd.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            self.assertEqual(app._pad(16), 16)
            self.assertEqual(app._pad(16, 8), (16, 8))
        with self.window(BASE_W // 2, BASE_H // 2) as app:
            self.assertLess(app._pad(16), 16)
            # A gap that exists must not round away to nothing, and one that
            # does not exist must stay absent.
            self.assertEqual(app._pad(0, 10)[0], 0)
            self.assertGreaterEqual(app._pad(1), 1)

    def test_the_type_grows_with_a_bigger_window(self):
        from usd.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            small = (app.ui_scale, app.f_goal.cget("size"),
                     app.winfo_reqheight())
        with self.window(BASE_W * 3 // 2, BASE_H * 3 // 2) as app:
            big = (app.ui_scale, app.f_goal.cget("size"),
                   app.winfo_reqheight())
        for bigger, smaller in zip(big, small):
            self.assertGreater(bigger, smaller)

    def test_the_goal_gets_three_fifths_of_the_width(self):
        from usd.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            fill = app.fill_card.winfo_width()
            goal = app.goal_card.winfo_width()
            tiles = app.tile_laps[0].master.master.master.winfo_width()
        # Whatever either card has to say.
        self.assertAlmostEqual(goal / (fill + goal), 0.6, delta=0.02)
        self.assertGreater(tiles, fill + goal)

    def test_it_reads_from_the_goal_down_to_the_margin_bar(self):
        from usd.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            tops = [w.winfo_rooty() for w in (
                app.goal_card, app.stops_band,
                app.tile_laps[0], app.canvas)]
            self.assertEqual(tops, sorted(tops))


if __name__ == "__main__":
    unittest.main()


class TestPillColour(unittest.TestCase):
    """The lap-count pill is coloured by its own word, never by the band."""

    def plan(self, p_extra, available=True, limited=False, last=True):
        from types import SimpleNamespace
        return SimpleNamespace(distribution_available=available,
                               extra_lap_probability=p_extra,
                               recommended_limited=limited, is_last_stop=last)

    def test_each_word_has_one_colour(self):
        from usd.render import risk_label
        from usd.ui import BAD, DIM, RISKY, SAFE, pill_colour
        for p, word, colour in (
                (self.plan(0.0, available=False), "LAP COUNT ESTIMATED", DIM),
                (self.plan(0.0), "LAP COUNT SURE", SAFE),
                (self.plan(0.02), "EXTRA LAP UNLIKELY", RISKY),
                (self.plan(0.20), "EXTRA LAP POSSIBLE", RISKY),
                (self.plan(0.60), "EXTRA LAP 50/50", RISKY),
                (self.plan(0.20, limited=True), "EXTRA LAP POSSIBLE", BAD)):
            with self.subTest(word=word):
                self.assertEqual(risk_label(p)[0], word)
                self.assertEqual(pill_colour(p), colour)

    def test_sure_stays_green_before_the_last_stop(self):
        # It went grey whenever the band said NOT THE LAST STOP.
        from usd.ui import SAFE, pill_colour
        self.assertEqual(pill_colour(self.plan(0.0, last=False)), SAFE)


class TestLapsTileColour(unittest.TestCase):
    """LAPS TO FLAG takes the lap-count pill's colour, whatever the band says."""

    def test_the_tile_matches_the_pill_before_the_last_stop(self):
        import sys, os
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_strategy_panel import estimate, plan
        from usd.app import Readout
        from usd.config import Config
        from usd.ui import Overlay, pill_colour
        try:
            app = Overlay(Config(source="sim", log_races=False), stop_in=1,
                          autostart=False)
        except Exception as exc:                       # no display
            self.skipTest(str(exc))
        try:
            for p in (plan(96.0, 7100.0), plan(44.3, 2860.0, frac=0.6),
                      plan(36.7, 6400.0, frac=0.5)):
                app._render(Readout(ok=True, status="live", plan=p,
                                    estimate=estimate(), source="rest",
                                    pit_lane_text="29s", pit_lane_known=True))
                app.update_idletasks()
                with self.subTest(last=p.is_last_stop,
                                  p_extra=p.extra_lap_probability):
                    self.assertEqual(app.tile_laps[0].cget("fg"), pill_colour(p))
                    self.assertEqual(app.lbl_risk.cget("bg"), pill_colour(p))
        finally:
            app.engine.close()
            app.destroy()
