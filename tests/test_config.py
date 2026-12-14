"""Tests for settings, and for what the window is allowed to write back."""
import json
import os
import tempfile
import unittest

from lmufuel.config import Config


class TestRoundTrip(unittest.TestCase):
    def path(self):
        return os.path.join(tempfile.mkdtemp(), "config.json")

    def test_saves_and_loads(self):
        p = self.path()
        Config(pit_lane_loss=52.0, reserve_energy=1.5).save(p)
        self.assertAlmostEqual(Config.load(p).reserve_energy, 1.5)
        self.assertAlmostEqual(Config.load(p).pit_lane_loss, 52.0)

    def test_a_missing_file_gives_defaults(self):
        self.assertEqual(Config.load(self.path()).source, "auto")

    def test_unknown_keys_are_ignored(self):
        p = self.path()
        with open(p, "w") as fh:
            json.dump({"source": "rest", "from_a_future_version": 1}, fh)
        self.assertEqual(Config.load(p).source, "rest")

    def test_a_corrupt_file_does_not_stop_the_app(self):
        p = self.path()
        with open(p, "w") as fh:
            fh.write("{not json")
        self.assertEqual(Config.load(p).source, "auto")


class TestUiStatePersistence(unittest.TestCase):
    """Closing the window must never rewrite settings it does not own.

    The bug this guards: running with `--source sim` for practice, then
    quitting, used to write `"source": "sim"` into the config file - so every
    later run replayed the simulation instead of reading the game.
    """

    def setUp(self):
        self.p = os.path.join(tempfile.mkdtemp(), "config.json")
        Config(source="auto", pit_lane_loss=52.0, reserve_energy=1.5).save(self.p)

    def test_a_command_line_source_is_not_written_back(self):
        cfg = Config.load(self.p)
        cfg.source = "sim"                    # as --source sim does
        cfg.window_x, cfg.window_y = 100, 200
        cfg.persist_ui_state(self.p)
        self.assertEqual(Config.load(self.p).source, "auto")

    def test_window_position_is_written_back(self):
        cfg = Config.load(self.p)
        cfg.window_x, cfg.window_y = 640, 480
        cfg.persist_ui_state(self.p)
        saved = Config.load(self.p)
        self.assertEqual((saved.window_x, saved.window_y), (640, 480))

    def test_confidence_changed_in_the_window_is_kept(self):
        cfg = Config.load(self.p)
        cfg.confidence = 0.95
        cfg.persist_ui_state(self.p)
        self.assertAlmostEqual(Config.load(self.p).confidence, 0.95)

    def test_everything_else_is_left_exactly_as_it_was(self):
        cfg = Config.load(self.p)
        cfg.reserve_energy = 9.9              # a runtime override
        cfg.pit_lane_loss = 1.0
        cfg.persist_ui_state(self.p)
        saved = Config.load(self.p)
        self.assertAlmostEqual(saved.reserve_energy, 1.5)
        self.assertAlmostEqual(saved.pit_lane_loss, 52.0)

    def test_defaults_are_not_frozen_into_the_file(self):
        # Moving the window used to write every setting, so a default the
        # app later improved (tyres 12 s -> 13 s) never reached the user.
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"pit_lane_loss": 52.0, "my_own_note": "keep"}, fh)
        cfg = Config.load(p)
        cfg.window_x, cfg.window_y = 640, 480
        cfg.persist_ui_state(p)
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertNotIn("tyre_change_time", data)
        self.assertEqual(data["pit_lane_loss"], 52.0)
        self.assertEqual(data["my_own_note"], "keep")
        self.assertEqual((data["window_x"], data["window_y"]), (640, 480))

    def test_no_file_yet_gets_only_the_window_settings(self):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        Config(window_x=5, window_y=6).persist_ui_state(p)
        with open(p, encoding="utf-8") as fh:
            self.assertEqual(set(json.load(fh)), set(Config.UI_OWNED))

    def test_an_unreadable_file_is_left_alone(self):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write('{"pit_lane_loss": 52.0,')          # a typo mid-edit
        Config(window_x=5).persist_ui_state(p)
        with open(p, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), '{"pit_lane_loss": 52.0,')

    def test_a_practice_source_left_in_the_file_is_repaired(self):
        with open(self.p, "w", encoding="utf-8") as fh:
            json.dump({"source": "sim"}, fh)
        Config(window_x=5).persist_ui_state(self.p)
        with open(self.p, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["source"], "auto")

    def test_write_config_still_writes_the_whole_thing(self):
        cfg = Config.load(self.p)
        cfg.pit_lane_loss = 61.0
        cfg.save(self.p)
        self.assertAlmostEqual(Config.load(self.p).pit_lane_loss, 61.0)


class TestNoFuelRatioSetting(unittest.TestCase):
    """The ratio belongs to the car, so it must not be storable here."""

    def test_the_field_does_not_exist(self):
        self.assertFalse(hasattr(Config(), "fuel_ratio"))

    def test_an_old_config_carrying_one_is_ignored_not_honoured(self):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(p, "w") as fh:
            json.dump({"fuel_ratio": 0.83, "pit_lane_loss": 47.0}, fh)
        cfg = Config.load(p)
        self.assertFalse(hasattr(cfg, "fuel_ratio"))
        self.assertAlmostEqual(cfg.pit_lane_loss, 47.0)


if __name__ == "__main__":
    unittest.main()


class TestSourceSanitising(unittest.TestCase):
    """Practice mode must never be reachable from a file.

    The bug this guards: an early build's practice run wrote
    `"source": "sim"` into the config, and every later start silently replayed
    a simulation - which looks exactly like a working app reading the wrong
    race. Unzipping a fix did not help, because the config file survives it.
    """

    def write(self, data):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(p, "w") as fh:
            json.dump(data, fh)
        return p

    def test_a_sim_source_in_the_file_is_ignored(self):
        cfg = Config.load(self.write({"source": "sim"}))
        self.assertEqual(cfg.source, "auto")

    def test_and_it_says_why(self):
        cfg = Config.load(self.write({"source": "sim"}))
        self.assertTrue(cfg.load_notes)
        self.assertIn("practice mode", cfg.load_notes[0])

    def test_the_rest_of_a_poisoned_config_still_applies(self):
        cfg = Config.load(self.write({"source": "sim", "pit_lane_loss": 61.0}))
        self.assertAlmostEqual(cfg.pit_lane_loss, 61.0)

    def test_real_sources_are_honoured(self):
        for source in ("auto", "rest", "sharedmem"):
            cfg = Config.load(self.write({"source": source}))
            self.assertEqual(cfg.source, source)
            self.assertFalse(cfg.load_notes)

    def test_an_unknown_source_falls_back_to_auto(self):
        cfg = Config.load(self.write({"source": "banana"}))
        self.assertEqual(cfg.source, "auto")
        self.assertIn("unknown", cfg.load_notes[0])

    def test_the_command_line_can_still_ask_for_practice_mode(self):
        from lmufuel.app import build_source
        cfg = Config.load(self.write({"source": "auto"}))
        cfg.source = "sim"                      # as --source sim does
        self.assertEqual(build_source(cfg).name, "sim")

    def test_notes_are_never_written_back_to_the_file(self):
        p = self.write({"source": "sim"})
        cfg = Config.load(p)
        cfg.save(p)
        with open(p) as fh:
            written = json.load(fh)
        self.assertNotIn("load_notes", written)
        self.assertEqual(written["source"], "auto")
