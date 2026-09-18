"""Smoke tests for the overlay window itself.

These need a display and skip without one. They exist because two bugs reached
a live session through the render path: a field renamed in the estimator, and
a label left at `wraplength=1`, which made "waiting for telemetry" come out one
letter per line.
"""
import os
import unittest

from lmufuel.render import wrap_width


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


class TestWindowSizing(unittest.TestCase):
    """The window is sized from the display; the type is sized from the window.

    No display needed: these are the arithmetic, not the widgets.
    """

    def test_a_quarter_is_half_by_half(self):
        from lmufuel.ui import quarter_of
        self.assertEqual(quarter_of(2560, 1440), (1280, 720))
        self.assertEqual(quarter_of(3840, 2160), (1920, 1080))

    def test_a_quarter_never_goes_below_the_drawn_size(self):
        from lmufuel.ui import BASE_H, BASE_W, quarter_of
        self.assertEqual(quarter_of(800, 600), (BASE_W, BASE_H))

    def test_the_drawn_size_scales_by_exactly_one(self):
        # The guard that keeps every existing window and screenshot honest:
        # an unconfigured overlay must look exactly as it always has.
        from lmufuel.ui import BASE_H, BASE_W, fit_scale
        self.assertEqual(fit_scale(BASE_W, BASE_H), 1.0)

    def test_it_grows_by_the_tighter_of_the_two_axes(self):
        # A quarter of 2560x1440 is far wider than the layout but barely
        # taller, so height is what may be grown by - anything more would
        # push the margin bar off the bottom.
        from lmufuel.ui import BASE_H, fit_scale
        self.assertAlmostEqual(fit_scale(1280, 720), 720 / BASE_H, places=6)

    def test_it_never_shrinks(self):
        from lmufuel.ui import fit_scale
        self.assertEqual(fit_scale(200, 200), 1.0)


@unittest.skipUnless(has_display(), "needs a display")
class TestOverlayRenders(unittest.TestCase):
    def setUp(self):
        from lmufuel.config import Config
        from lmufuel.ui import Overlay
        # autostart=False: otherwise the engine's first tick can fire during
        # update() and overwrite whatever readout the test just rendered.
        self.app = Overlay(Config(source="sim"), stop_in=1, autostart=False)
        # The size the layout was drawn at, which is also the floor: an
        # unconfigured overlay opens here, and anything smaller squeezes it.
        self.app.geometry("620x675+0+0")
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

    def test_the_waiting_state_wraps_as_text_not_as_a_column(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.app.update()
        for label in (self.app.lbl_advice, self.app.lbl_advice_why):
            self.assertGreaterEqual(int(label.cget("wraplength")), 260,
                                    "a small wraplength stacks the letters")

    def test_the_waiting_state_says_something_useful(self):
        self.app._render(self.readout(ok=False, status="waiting for energy per lap"))
        self.assertIn("waiting", self.app.lbl_advice.cget("text").lower())
        self.assertEqual(self.app.lbl_add.cget("text"), "--")

    def live(self):
        """A complete readout, built directly so the test is deterministic."""
        from lmufuel.estimator import Estimate
        from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
        plan = plan_stop(
            now=0.0, time_remaining=1800.0,
            leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
            fuel_now=30.0,
            settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
            mc_runs=200, seed=3,
        )
        est = Estimate(ok=True, energy=30.0, energy_per_lap=7.4, fuel=25.2,
                       fuel_reported=True, fuel_ratio=0.84,
                       ratio_source="telemetry", my_pace=232.0,
                       leader_pace=208.0, leader_class="Hypercar",
                       time_remaining=1800.0, refuel_seconds_per_percent=0.40)
        return self.readout(ok=True, status="live", plan=plan, estimate=est,
                            source="test")

    def test_a_live_readout_renders_every_field(self):
        self.app._render(self.live())
        self.app.update()
        self.assertNotEqual(self.app.lbl_add.cget("text"), "--")
        from lmufuel.ui import SAFE
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)      # green, always
        self.assertIn("laps", self.app.lbl_laps.cget("text"))
        self.assertFalse(self.app.col_risky.winfo_manager())      # no gamble shown
        self.assertTrue(self.app.lbl_advice.cget("text"))
        self.assertTrue(self.app.lbl_advice_why.cget("text"))
        self.assertGreaterEqual(int(self.app.lbl_advice.cget("wraplength")), 260)
        self.assertTrue(self.app.lbl_detail.cget("text"))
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
        # Levels to fill TO, not amounts to add.
        self.assertEqual(self.app.lbl_add.cget("text"), f"{p.fill_to:.1f}")
        self.assertEqual(self.app.lbl_add_risky.cget("text"), f"{p.fill_to_exact:.1f}")
        self.assertNotEqual(self.app.lbl_add.cget("text"), f"{p.recommended_add:.1f}")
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
        self.assertEqual(self.app.lbl_laps.cget("text"), f"{p.recommended_laps} laps")
        self.assertEqual(self.app.lbl_laps_risky.cget("text"), f"{p.laps_to_flag} laps")
        self.assertGreater(p.recommended_laps, p.laps_to_flag)
        # And it goes away again on a settled readout.
        self.app._render(self.live())
        self.app.update()
        self.assertFalse(self.app.col_risky.winfo_manager())

    def test_both_thresholds_are_tiles_not_small_print(self):
        self.app._render(self.live())
        self.app.update()
        end = self.live().plan.race_end
        later_val, later_cap = self.app.tile_later
        earlier_val, earlier_cap = self.app.tile_earlier
        self.assertEqual(later_val.cget("text"), f"{end.buffer:.0f}s")
        self.assertEqual(earlier_val.cget("text"), f"{end.save_lap_threshold:.0f}s")
        # Captions say which way each one cuts, in plain words.
        self.assertIn("LATER", later_cap.cget("text"))
        self.assertIn("MORE", later_cap.cget("text"))
        self.assertIn("EARLIER", earlier_cap.cget("text"))
        self.assertIn("FEWER", earlier_cap.cget("text"))
        self.assertNotIn("MARGIN", later_cap.cget("text"))
        # And nothing about them survives as a small-print line.
        self.assertFalse(hasattr(self.app, "lbl_margin"))

    def test_the_tile_row_is_four_across(self):
        self.app._render(self.live())
        self.app.update()
        tiles = self.app.tile_laps[0].master.master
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
        self.assertIn("race clock", self.app.lbl_status.cget("text"))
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
        xs = [canvas.coords(i)[2] for i in canvas.find_all()
              if canvas.type(i) == "rectangle"]
        self.assertTrue(xs)
        # The full-width background rectangle reaches the canvas's right edge.
        self.assertGreater(max(xs), canvas.winfo_width() - 10)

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
        self.assertEqual(self.app.lbl_risk.cget("fg"), RISKY)          # chip too
        self.assertEqual(self.app.tile_laps[0].cget("fg"), RISKY)      # and the tile
        self.assertEqual(self.app.advice_text_col.cget("bg"), PANEL)
        self.assertEqual(self.app.lbl_advice.cget("fg"), "#e8edf2")    # neutral prose
        # Settled: the cell goes green to match the one green number.
        p0 = plan_stop(now=0.0, time_remaining=2100.0, leader=CarTiming(0.5, 210.0),
                       me=CarTiming(0.20, 210.0), fuel_now=25.0, settings=S,
                       sigma_leader=2.5, sigma_me=2.5, mc_runs=1500, seed=7)
        self.assertEqual(p0.extra_lap_probability, 0.0)
        self.app._render(self.readout(ok=True, status="live", plan=p0, estimate=est))
        self.app.update()
        self.assertEqual(self.app.lbl_chance.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_add.cget("fg"), SAFE)
        self.assertEqual(self.app.lbl_risk.cget("fg"), SAFE)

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
        self.app._render(self.readout(ok=True, status="live", plan=p, estimate=est))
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
class TestQuarterScreenWindow(unittest.TestCase):
    """The layout at a quarter of a 2560x1440 monitor: 1280x720.

    A different shape from the one it was drawn at - half again as wide, and
    only slightly taller - which is exactly the case where the packer starves
    whichever widget was packed last.
    """

    def setUp(self):
        from lmufuel.config import Config
        from lmufuel.ui import Overlay
        cfg = Config(source="sim")
        cfg.window_w, cfg.window_h = 1280, 720
        self.app = Overlay(cfg, stop_in=1, autostart=False)
        self.app.geometry("1280x720+0+0")
        self.app.update()

    def tearDown(self):
        try:
            self.app.engine.close()
        finally:
            self.app.destroy()

    def settle(self, timeout=3.0):
        import time
        deadline = time.monotonic() + timeout
        while self.app.winfo_width() <= 1 and time.monotonic() < deadline:
            self.app.update()
            time.sleep(0.02)
        self.app.update_idletasks()
        self.app.update()

    def test_the_type_grew_with_the_window(self):
        self.assertGreater(self.app.ui_scale, 1.0)
        self.assertGreater(self.app.f_huge.cget("size"), 60)

    def test_the_whole_layout_still_fits(self):
        self.settle()
        # Everything the window needs, against what it has. A negative margin
        # here is the bar's caption disappearing under the status strip.
        self.assertLessEqual(self.app.winfo_reqheight(), 720)
        self.assertLessEqual(self.app.winfo_reqwidth(), 1280)

    def test_the_bottom_widgets_are_not_starved(self):
        self.settle()
        # The canvas is packed last from the bottom, so it is the first thing
        # to lose its height when the header grows.
        self.assertGreater(self.app.canvas.winfo_height(), 40)
        self.assertTrue(self.app.foot.winfo_manager())

    def test_the_bar_spans_the_wider_window(self):
        self.settle()
        # The margin bar is drawn to the canvas width, not to a fallback.
        self.assertGreater(self.app.canvas.winfo_width(), 1000)


if __name__ == "__main__":
    unittest.main()
