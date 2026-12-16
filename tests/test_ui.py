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
from lmufuel.render import wrap_width
from lmufuel import ui as ui_mod
from lmufuel.ui import FG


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
        from lmufuel.ui import caps
        self.assertEqual(caps("full tank - 1 more after it"),
                         "FULL TANK - 1 MORE AFTER IT")
        self.assertEqual(caps("lane 36s Spa-Francorchamps"),
                         "LANE 36s SPA-FRANCORCHAMPS")

    def test_units_keep_their_case(self):
        from lmufuel.ui import caps
        self.assertEqual(caps("TYRES 52s remembered x3"),
                         "TYRES 52s REMEMBERED x3")
        self.assertEqual(caps("84 L"), "84 L")
        self.assertEqual(caps("stop 24s at 0.40 s/% x1"),
                         "STOP 24s AT 0.40 s/% x1")
        self.assertEqual(caps("3.10 %VE"), "3.10 %VE")

    def test_nothing_to_write_stays_nothing(self):
        from lmufuel.ui import caps
        self.assertEqual(caps(""), "")


class TestWindowSizing(unittest.TestCase):
    """The window is sized from the display; the type is sized from the window.

    No display needed: these are the arithmetic, not the widgets.
    """

    def test_a_fraction_is_of_the_area_not_the_edge(self):
        # The one that is easy to get wrong: half the AREA is 1/sqrt(2) on
        # each edge, about 0.707, not a half.
        from lmufuel.ui import window_for_screen
        self.assertEqual(window_for_screen(2560, 1440, 0.25), (1280, 720))
        self.assertEqual(window_for_screen(2560, 1440, 0.125), (905, 509))
        self.assertEqual(window_for_screen(2560, 1440, 1.0), (2560, 1440))

    def test_the_default_is_half_the_area_of_a_quarter_screen(self):
        from lmufuel.ui import DEFAULT_SCREEN_FRACTION, window_for_screen
        quarter = window_for_screen(2560, 1440, 0.25)
        default = window_for_screen(2560, 1440)
        self.assertEqual(DEFAULT_SCREEN_FRACTION, 0.125)
        self.assertAlmostEqual((default[0] * default[1])
                               / (quarter[0] * quarter[1]), 0.5, places=2)

    def test_it_keeps_the_shape_of_the_screen(self):
        from lmufuel.ui import window_for_screen
        w, h = window_for_screen(2560, 1440)
        self.assertAlmostEqual(w / h, 2560 / 1440, places=2)

    def test_a_window_never_goes_below_what_the_layout_needs(self):
        from lmufuel.ui import floor_size, window_for_screen
        self.assertEqual(window_for_screen(800, 600, 0.001), floor_size())

    def test_the_floor_scales_by_exactly_the_minimum(self):
        from lmufuel.ui import MIN_SCALE, fit_scale, floor_size
        self.assertAlmostEqual(fit_scale(*floor_size()), MIN_SCALE, places=3)

    def test_the_drawn_size_scales_by_exactly_one(self):
        # The guard that keeps every existing window and screenshot honest:
        # an overlay at the drawn size must look exactly as it always has.
        from lmufuel.ui import BASE_H, BASE_W, fit_scale
        self.assertEqual(fit_scale(BASE_W, BASE_H), 1.0)

    def test_it_scales_by_the_tighter_of_the_two_axes(self):
        # Twice the width but only one and a half times the height: height is
        # what may be scaled by, because anything more would push the margin
        # bar off the bottom edge.
        from lmufuel.ui import BASE_H, BASE_W, fit_scale
        self.assertAlmostEqual(fit_scale(BASE_W * 2, int(BASE_H * 1.5)), 1.5,
                               places=3)

    def test_it_shrinks_as_well_as_grows(self):
        # Half the area is 1/sqrt(2) on each edge, and the type follows it.
        from lmufuel.ui import fit_scale, window_for_screen
        self.assertAlmostEqual(fit_scale(*window_for_screen(2560, 1440)),
                               0.7071, places=3)

    def test_it_stops_shrinking_at_the_floor(self):
        from lmufuel.ui import MIN_SCALE, fit_scale
        self.assertEqual(fit_scale(200, 200), MIN_SCALE)


@unittest.skipUnless(has_display(), "needs a display")
class TestChooseDisplay(unittest.TestCase):
    """Which display the overlay opens on. Pure: no window needed."""

    RIG = [(2535, -1440, 2560, 1440),      # the monitor above
           (4346, 1440, 1024, 600),        # the dash screen
           (0, 0, 7680, 1440)]             # Surround, one display to Windows

    def test_the_smallest_is_the_dash_screen(self):
        from lmufuel.ui import choose_display
        self.assertEqual(choose_display(self.RIG, "smallest"),
                         (4346, 1440, 1024, 600))

    def test_saved_goes_where_the_window_was_left(self):
        from lmufuel.ui import choose_display
        self.assertIsNone(choose_display(self.RIG, "saved"))

    def test_a_single_display_is_never_taken_over(self):
        from lmufuel.ui import choose_display
        self.assertIsNone(choose_display([(0, 0, 1920, 1080)], "smallest"))
        self.assertIsNone(choose_display([], "smallest"))

    def test_the_defaults_open_fullscreen_on_the_smallest(self):
        from lmufuel.config import Config
        self.assertEqual(Config().screen, "smallest")
        self.assertTrue(Config().fullscreen)

    def test_the_layout_scales_to_fill_the_dash_screen(self):
        from lmufuel.ui import MIN_SCALE, fit_scale
        self.assertAlmostEqual(fit_scale(1024, 600), 0.8)
        self.assertGreater(fit_scale(1024, 600), MIN_SCALE)


class TestOverlayRenders(unittest.TestCase):
    def setUp(self):
        from lmufuel.config import Config
        from lmufuel.ui import Overlay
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
        from lmufuel.app import Readout
        return Readout(**kw)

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
        return val.cget("text"), cap.cget("text").replace("\n", "  >  ")

    def test_the_pit_menu_sets_the_tyres(self):
        from lmufuel.model import Snapshot
        for menu, want in ((4, ("+13s", "4 TYRES")), (2, ("+5s", "2 TYRES")),
                           (1, ("+5s", "1 TYRE")), (0, ("NO", "TYRE CHANGE")),
                           (None, ("--", "TYRES  >  NOT READ"))):
            self.app.engine._last_snapshot = Snapshot(pit_menu_tyres=menu)
            self.app._render(self.app.engine.readout())
            self.assertEqual(self.tile(self.app.tile_tyres), want)
        # And there is no key for it any more.
        self.assertFalse(self.app.bind("<Key-t>"))

    def test_the_fourth_tile_is_the_damage(self):
        from lmufuel.model import Snapshot
        from lmufuel.ui import DIM, WARN
        for seconds, choice, want, colour in (
                (113.4, "all", ("+113s", "REPAIR ALL"), WARN),
                (30.0, "body", ("+30s", "REPAIR BODY"), WARN),
                (30.0, "none", ("NO", "REPAIR  >  CAR DAMAGED"), WARN),
                (0.0, "clean", ("NO", "DAMAGE"), DIM),
                (None, None, ("--", "DAMAGE  >  NOT READ"), DIM)):
            self.app._render(self.readout(
                ok=False, status="waiting for energy per lap",
                snapshot=Snapshot(repair_seconds=seconds, repair_choice=choice)))
            self.assertEqual(self.tile(self.app.tile_repair), want)
            self.assertEqual(self.app.tile_repair[0].cget("fg"), colour)

    def test_no_tile_is_wider_than_its_quarter(self):
        # The longest things each can say, all at once.
        from lmufuel.model import Snapshot
        r = self.live(0.60)
        r.tyres, r.tyre_count, r.tyres_from, r.tyre_text = True, 4, "menu", "13s config"
        for snap in (Snapshot(repair_seconds=113.4, repair_choice="body"),
                     Snapshot(repair_choice="all"),
                     Snapshot(repair_seconds=30.0, repair_choice="none")):
            r.snapshot = snap
            self.app._render(r)
            self.settle()
            for val, cap in (self.app.tile_laps, self.app.tile_stay,
                             self.app.tile_tyres, self.app.tile_repair):
                self.assertLessEqual(cap.master.winfo_reqwidth(),
                                     cap.master.master.winfo_width(),
                                     (val.cget("text"), cap.cget("text")))
        r.plan.laps_can_stay_out = 0.0
        r.plan.finishes_on_this_tank = False
        self.app._render(r)
        self.settle()
        val, cap = self.app.tile_stay
        self.assertEqual((val.cget("text"), cap.cget("text")), ("PIT NOW", ""))
        self.assertLessEqual(cap.master.winfo_reqwidth(),
                             cap.master.master.winfo_width())

    def test_the_waiting_state_wraps_as_text_not_as_a_column(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.app.update()
        self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 260,
                                "a small wraplength stacks the letters")

    def test_the_waiting_state_says_something_useful(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.assertIn("waiting", self.app.lbl_advice.cget("text").lower())
        self.assertEqual(self.app.lbl_add.cget("text"), "--")

    def live(self, my_fraction: float = 0.6, fuel: float = 30.0):
        """A complete readout, built directly so the test is deterministic.

        `my_fraction` moves the car round the lap, which is what decides
        whether an extra lap is on the cards - and so which state the
        display is in. See the scenario positions in CLAUDE.md.
        """
        from lmufuel.estimator import Estimate
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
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
        from lmufuel.ui import SAFE
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)      # green, always
        self.assertIn("LAPS", self.app.lbl_laps.cget("text"))
        self.assertFalse(self.app.col_risky.winfo_manager())      # no gamble shown
        self.assertTrue(self.app.lbl_advice.cget("text"))
        self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 260)
        self.assertIn("L", self.app.lbl_litres.cget("text"))

    def test_switching_between_states_keeps_the_wrapping_sane(self):
        self.app._render(self.live())
        self.app._render(self.readout(ok=False, status="lost telemetry"))
        self.app.update()
        self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 260)
        self.app._render(self.live())
        self.app.update()
        self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 260)

    def test_a_low_chance_shows_safe_and_risky_side_by_side(self):
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        from lmufuel.estimator import Estimate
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
        # Levels to fill TO, not amounts to add - whole numbers, rounded up,
        # because that is what the pit menu takes.
        from lmufuel.render import fill_percent
        self.assertEqual(self.app.lbl_add.cget("text"), fill_percent(p.fill_to))
        self.assertEqual(self.app.lbl_add_risky.cget("text"), fill_percent(p.fill_to_exact))
        self.assertNotEqual(self.app.lbl_add.cget("text"), fill_percent(p.recommended_add))
        self.assertNotIn(".", self.app.lbl_add.cget("text"))
        # SAFE and RISKY head their columns; the litres line is just litres.
        self.assertTrue(self.app.lbl_tag.cget("text").startswith("SAFE"))
        self.assertIn("FILL TO", self.app.lbl_tag.cget("text"))
        self.assertTrue(self.app.lbl_tag_risky.cget("text").startswith("RISKY"))
        # Litres stand alone under the number: "50.0 L", no "=" in front.
        for lbl in (self.app.lbl_litres, self.app.lbl_litres_risky):
            text = lbl.cget("text")
            self.assertTrue(text.endswith(" L"), text)
            self.assertFalse(text.startswith("="), text)
        # The tag is the first thing packed in each column.
        self.assertIs(self.app.col_safe.pack_slaves()[0], self.app.lbl_tag)
        self.assertIs(self.app.col_risky.pack_slaves()[0], self.app.lbl_tag_risky)
        # SAFE is green, RISKY is yellow - tag, number, litres and laps alike.
        from lmufuel.ui import RISKY, SAFE
        for lbl in (self.app.lbl_tag, self.app.lbl_add, self.app.lbl_litres,
                    self.app.lbl_laps):
            self.assertEqual(lbl.cget("fg"), SAFE)
        for lbl in (self.app.lbl_tag_risky, self.app.lbl_add_risky,
                    self.app.lbl_litres_risky, self.app.lbl_laps_risky):
            self.assertEqual(lbl.cget("fg"), RISKY)
        # And each column says how many laps its load covers.
        from lmufuel.render import laps_likely_text, to_run_text
        self.assertEqual(self.app.lbl_laps.cget("text"), f"{to_run_text(p)} LAPS")
        self.assertEqual(self.app.lbl_laps_risky.cget("text"),
                         f"{laps_likely_text(p)} LAPS")
        self.assertGreater(p.recommended_laps, p.laps_to_flag)
        # And it goes away again on a settled readout.
        self.app._render(self.live())
        self.app.update()
        self.assertFalse(self.app.col_risky.winfo_manager())

    def bar_text(self, tag):
        c = self.app.canvas
        items = c.find_withtag(tag)
        return c.itemcget(items[0], "text") if items else None

    def test_both_thresholds_are_the_ends_of_the_bar(self):
        self.app._render(self.live())
        self.app.update()
        from lmufuel.render import laps_text
        p = self.live().plan
        end, n = p.race_end, p.laps_to_flag
        # Each end gives the lap count you would then run - not "one more",
        # which leaves the sum to you - and the seconds it would take.
        self.assertEqual(self.bar_text("later"),
                         f"{laps_text(p, n + 1)} LAPS IF LEADER {end.buffer:.0f}s LATER  \u25b6")
        self.assertEqual(self.bar_text("earlier"),
                         f"\u25c0  {laps_text(p, n - 1)} LAPS IF LEADER "
                         f"{end.save_lap_threshold:.0f}s EARLIER")
        # And the marker carries the expected count, inside its own outline.
        self.assertEqual(self.bar_text("likely"), laps_text(p, n))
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

    def test_no_stop_left_says_the_laps_once(self):
        r = self.live(fuel=90.0)
        self.app._render(r)
        self.app.update()
        self.assertEqual(self.app.lbl_laps.cget("text"), "")
        val, cap = self.app.tile_stay
        self.assertEqual(cap.cget("text"), "LAPS OF VE\nLEFT IN CAR")
        self.assertGreater(float(val.cget("text")),
                           float(self.app.tile_laps[0].cget("text")))

    def test_the_name_of_the_limit_is_held_in_the_pits(self):
        r = self.live()
        self.app._render(r)
        r.pit_stop, r.estimate.limit_unit = True, "L"
        self.app._render(r)
        self.assertIn("LAPS OF VE", self.app.tile_stay[1].cget("text"))
        r.pit_stop = False
        self.app._render(r)
        self.assertIn("LAPS OF FUEL", self.app.tile_stay[1].cget("text"))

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

    def test_the_bar_shades_from_green_to_red_without_an_edge(self):
        from lmufuel.ui import ZONE_BAD, ZONE_GOOD, ZONE_MID
        self.app._render(self.live())
        self.settle()
        shade = self.app._shade
        row = [shade.get(x, 2) for x in range(shade.width())]
        rgb = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        self.assertEqual((row[0], row[-1]), (rgb(ZONE_GOOD), rgb(ZONE_BAD)))
        self.assertLessEqual(max(abs(p - q) for p, q in zip(
            row[len(row) // 2], rgb(ZONE_MID))), 3)
        step = max(abs(p - q) for a, b in zip(row, row[1:]) for p, q in zip(a, b))
        self.assertLessEqual(step, 3)
        self.app._render(self.live())
        self.assertIs(self.app._shade, shade)       # made once, not per frame

    def test_every_advice_level_renders(self):
        from lmufuel.render import Advice
        for level in ("ok", "covered", "risk", "info"):
            self.app._set_advice(Advice(level, "HEADLINE " * 6, "detail " * 20,
                                        chance_text="7%"))
            self.app.update()
            self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 200)
            self.assertEqual(self.app.lbl_chance.cget("text"), "7%")

    def test_every_chance_label_fits_the_cell(self):
        from lmufuel.render import Advice
        cell_w = int(self.app.chance_cell.cget("width"))
        cell_h = int(self.app.chance_cell.cget("height"))
        for text in ("1%", "62%", "<1%", "100%", "--"):
            self.app._set_advice(Advice("covered", "H", "d", chance_text=text))
            self.app.update_idletasks()
            self.assertLessEqual(self.app.lbl_chance.winfo_reqwidth(), cell_w - 6, text)
            self.assertLessEqual(self.app.lbl_chance.winfo_reqheight(), cell_h - 4, text)

    def test_one_meaning_per_colour(self):
        """Yellow means risk exists, green means safe - in every place at once."""
        from lmufuel.ui import PANEL, RISKY, SAFE
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        from lmufuel.estimator import Estimate
        S = FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0, reserve=1.0,
                         refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=45.0,
                         pit_exit_fraction=0.05, pit_lane_fuel=0.3)
        est = Estimate(ok=True, energy=25.0, energy_per_lap=7.4, fuel=21.0,
                       fuel_reported=True, fuel_ratio=0.84, ratio_source="telemetry",
                       my_pace=210.0, leader_pace=210.0, time_remaining=2100.0)
        # A split: the chance cell and the RISKY column share one yellow, the
        # SAFE column is green, and the prose panel carries no colour at all.
        p = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                      me=CarTiming(0.70, 210.0), fuel_now=25.0, settings=S,
                      sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_chance.cget("fg"), RISKY)
        self.assertEqual(self.app.lbl_add_risky.cget("fg"), RISKY)
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_risk.cget("bg"), RISKY)          # chip too
        self.assertEqual(self.app.tile_laps[0].cget("fg"), RISKY)      # and the tile
        self.assertEqual(self.app.advice_text_col.fill, ui_mod.TILE)         # no colour
        self.assertEqual(self.app.lbl_advice.cget("fg"), FG)          # neutral prose
        # Settled: the cell goes green to match the one green number.
        p0 = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                       me=CarTiming(0.20, 210.0), fuel_now=25.0, settings=S,
                       sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.assertEqual(p0.extra_lap_probability, 0.0)
        self.app._render(self.readout(ok=True, status="live", plan=p0, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_chance.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_risk.cget("bg"), SAFE)

    def test_a_tank_that_cannot_hold_the_safe_load_reads_red_and_max(self):
        from lmufuel.ui import BAD
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        from lmufuel.estimator import Estimate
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
        # Staying out, the planned stop has the room: a risk, not red.
        from lmufuel.ui import RISKY
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
        self.app.update()
        self.assertTrue(self.app.lbl_tag.cget("text").startswith("RISKY"))
        for w in (self.app.lbl_add, self.app.lbl_chance, self.app.tile_laps[0]):
            self.assertEqual(w.cget("fg"), RISKY)
        # Coming in, it has not.
        self.app._render(self.readout(ok=True, status="live", plan=p.made_now(),
                                      estimate=est))
        self.app.update()
        self.assertTrue(self.app.lbl_tag.cget("text").startswith("MAX"))
        self.assertEqual(self.app.lbl_add.cget("fg"), BAD)
        self.assertEqual(self.app.lbl_chance.cget("fg"), BAD)
        self.assertFalse(self.app.col_risky.winfo_manager())

    def test_the_band_has_a_dark_gap_before_the_cell(self):
        from lmufuel.ui import BG
        self.app._render(self.live())
        self.app.update()
        # The outer frame keeps the window background whatever the level...
        self.assertEqual(self.app.advice_box.cget("bg"), BG)
        # ...and the cell is packed with a gap on its text-facing side.
        self.assertGreater(int(self.app.chance_cell.pack_info()["padx"][0]), 0)

    def test_the_tile_and_the_headline_agree_on_the_lap_count(self):
        # They did not, and the tile was the one that was short: the
        # headline has always shown the count energy was taken for, the
        # tile showed the bare expected one, and the difference is the
        # extra lap that kept happening.
        from lmufuel.render import to_run_text
        for my_frac in (0.30, 0.65, 0.75, 0.84):
            with self.subTest(frac=my_frac):
                r = self.live(my_frac)
                self.app._render(r)
                self.app.update()
                headline = self.app.lbl_laps.cget("text")
                tile = self.app.tile_laps[0].cget("text")
                self.assertEqual(headline, f"{tile} LAPS")
                self.assertEqual(tile, to_run_text(r.plan))

    def test_the_tile_is_the_likely_count_with_the_extra_lap_under_it(self):
        # It was the other way round: 9.0 in big type beside EXTRA LAP
        # UNLIKELY read as a contradiction (the owner, 15 Dec 2026).
        # 0.60 is where this fixture straddles a crossing: 9 expected, 10
        # covered. Found by sweep, like the other scenario positions.
        from lmufuel.render import to_run_text, laps_likely_text
        r = self.live(0.60)
        self.assertGreater(r.plan.recommended_laps, r.plan.laps_to_flag)
        self.app._render(r)
        self.app.update()
        caption = self.app.tile_laps[1].cget("text")
        self.assertIn(f"{to_run_text(r.plan)} IF EXTRA LAP", caption)
        self.assertEqual(self.app.tile_laps[0].cget("text"),
                         laps_likely_text(r.plan))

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
        from lmufuel.config import Config
        self.assertNotIn("leader_stops", Config.UI_OWNED)

    def test_the_chance_cell_shows_the_odds(self):
        self.app._render(self.live())
        self.app.update()
        # Whatever this fixture's odds are, the cell shows exactly that.
        from lmufuel.render import chance_label
        expected = chance_label(self.live().plan.extra_lap_probability)
        self.assertEqual(self.app.lbl_chance.cget("text"), expected)
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.app.update()
        self.assertEqual(self.app.lbl_chance.cget("text"), "--")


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
        from lmufuel.config import Config
        from lmufuel.ui import Overlay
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
        from lmufuel.ui import floor_size
        w, h = floor_size()
        with self.window(w, h) as app:
            # What the layout asks for, against the smallest window it is
            # ever drawn in. A shortfall here is the margin bar's caption
            # sliding under the status strip.
            self.assertLessEqual(app.winfo_reqheight(), h)
            self.assertLessEqual(app.winfo_reqwidth(), w)

    def test_the_extra_lap_number_stays_inside_its_cell(self):
        # On the dash it ran over the cell's bottom border.
        for w, h, full in ((1024, 600, True), (1280, 720, False), (832, 468, False)):
            with self.subTest(size=(w, h)), self.window(w, h, fullscreen=full) as app:
                app.lbl_chance.config(text="100%")
                app.update_idletasks()
                self.assertLessEqual(app.chance_group.winfo_reqheight() + 2,
                                     int(app.chance_cell.cget("height")))

    def test_the_dash_screen_fits_with_bigger_text(self):
        # Fullscreen on the 1024x600 dash, the text grows by 15% and no
        # caption is under 12 pt - and every live state still fits.
        from lmufuel.app import Readout
        from lmufuel.estimator import Estimate
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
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

    def test_a_window_that_is_not_fullscreen_keeps_its_text(self):
        from lmufuel.ui import text_boost
        self.assertEqual(text_boost(1024, 600, False), (1.0, 0.0, 1.0))
        self.assertEqual(text_boost(1280, 720, True), (1.0, 0.0, 1.0))
        self.assertEqual(text_boost(1024, 600, True)[0], 1.15)

    def test_the_chance_cell_still_holds_its_number_at_the_floor(self):
        # What actually sets MIN_SCALE: a font rounded down to whole points
        # stops shrinking as fast as the box drawn around it, so the cell is
        # the first thing to run out of room on the way down.
        from lmufuel.ui import floor_size
        with self.window(*floor_size()) as app:
            for font in (app.f_chance, app.f_chance_narrow):
                app.lbl_chance.config(text="100%", font=font)
                app.update_idletasks()
                self.assertLessEqual(app.lbl_chance.winfo_reqheight(),
                                     app.cell_h - 4)

    def test_nothing_is_starved_at_the_floor(self):
        from lmufuel.ui import floor_size
        w, h = floor_size()
        with self.window(w, h) as app:
            self.assertGreater(app.canvas.winfo_height(), 20)
            self.assertTrue(app.foot.winfo_manager())
            self.assertGreater(app.head.winfo_height(), 150)

    def test_the_gaps_shrink_with_everything_else(self):
        # Unscaled padding is what stopped the layout going below seven
        # tenths: the gaps stayed put while the type around them shrank.
        from lmufuel.ui import BASE_H, BASE_W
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
        from lmufuel.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            small = (app.ui_scale, app.f_huge.cget("size"),
                     app.winfo_reqheight())
        with self.window(BASE_W * 3 // 2, BASE_H * 3 // 2) as app:
            big = (app.ui_scale, app.f_huge.cget("size"),
                   app.winfo_reqheight())
        for bigger, smaller in zip(big, small):
            self.assertGreater(bigger, smaller)

    def test_the_two_cards_split_the_width_evenly(self):
        from lmufuel.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            fill = app.fill_card.winfo_width()
            strat = app.strat.winfo_width()
            tiles = app.tile_laps[0].master.master.master.winfo_width()
        # Weights alone would only divide the surplus; `uniform` is what
        # holds the ratio, whatever the strategy text asks for.
        self.assertAlmostEqual(fill / (fill + strat), 0.5, delta=0.02)
        # And the tile row runs under both.
        self.assertGreater(tiles, fill + strat)

    def test_the_call_sits_above_the_margin_bar(self):
        from lmufuel.ui import BASE_H, BASE_W
        with self.window(BASE_W, BASE_H) as app:
            # Reading order: the numbers, then the call, then the bar along
            # the bottom. Bottom-packed widgets stack upwards in packing
            # order, so this inverts if the bar is ever packed after the
            # advice band.
            self.assertLess(app.advice_box.winfo_rooty(), app.canvas.winfo_rooty())
            self.assertLess(app.head.winfo_rooty(), app.advice_box.winfo_rooty())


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
        from lmufuel.render import risk_label
        from lmufuel.ui import BAD, DIM, RISKY, SAFE, pill_colour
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
        from lmufuel.ui import SAFE, pill_colour
        self.assertEqual(pill_colour(self.plan(0.0, last=False)), SAFE)


class TestLapsTileColour(unittest.TestCase):
    """LAPS TO FLAG takes the lap-count pill's colour, whatever the band says."""

    def test_the_tile_matches_the_pill_before_the_last_stop(self):
        import sys, os
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from test_strategy_panel import estimate, plan
        from lmufuel.app import Readout
        from lmufuel.config import Config
        from lmufuel.ui import Overlay, pill_colour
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
