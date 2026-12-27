"""Tests for settings, and for what the window is allowed to write back."""
import json
import os
import tempfile
import unittest

from usd.config import Config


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
            self.assertEqual(set(json.load(fh)), {"window_x", "window_y"})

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
        from usd.app import build_source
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


class TestAWrongKindOfSetting(unittest.TestCase):
    """A hand-edited file with text where a number goes must not stop the
    app: that setting keeps its default, and the title row says so."""

    def load(self, body: str) -> Config:
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "config.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body)
            return Config.load(path)

    def test_each_keeps_its_default_and_is_named(self):
        cfg = self.load('{"update_hz": "fast", "tank_capacities": 5, '
                        '"pit_lane_loss": null, "fullscreen": "yes", '
                        '"tyre_change_time": 14}')
        fresh = Config()
        self.assertEqual(cfg.update_hz, fresh.update_hz)
        self.assertEqual(cfg.tank_capacities, fresh.tank_capacities)
        self.assertEqual(cfg.pit_lane_loss, fresh.pit_lane_loss)
        self.assertEqual(cfg.fullscreen, fresh.fullscreen)
        self.assertEqual(cfg.tyre_change_time, 14)      # the good one is kept
        for name in ("update_hz", "tank_capacities", "pit_lane_loss",
                     "fullscreen"):
            self.assertTrue(any(f'"{name}"' in n for n in cfg.load_notes), name)
        self.assertFalse(any("tyre_change_time" in n for n in cfg.load_notes))

    def test_a_setting_that_may_be_empty_may_be_null(self):
        cfg = self.load('{"leader_pit_loss": null, "log_dir": null}')
        self.assertEqual(cfg.load_notes, [])

    def test_a_file_that_is_no_group_of_settings(self):
        for body in ("[1, 2]", '"text"', "3"):
            cfg = self.load(body)
            self.assertEqual(cfg.update_hz, Config().update_hz)
            self.assertEqual(len(cfg.load_notes), 1, body)

    def test_the_defaults_themselves_pass(self):
        import dataclasses
        usable, wrong = Config._of_the_right_kind(dataclasses.asdict(Config()))
        self.assertEqual(wrong, [])


class TestADamagedLearnedFile(unittest.TestCase):
    def test_the_wrong_shape_is_a_fresh_start(self):
        from usd.learned import LearnedStore
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "learned.json")
            for body in ("[1, 2]", '"text"',
                         '{"lane_loss": {"spa": ["a", 31.0, true, NaN]}}'):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(body)
                store = LearnedStore(path)
                self.assertIn(store.data["lane_loss"].get("spa", [31.0]),
                              ([31.0],), body)


class TestOverridesAreTheReadersOwn(unittest.TestCase):
    def test_another_reader_does_not_get_them(self):
        from usd.sources.rest import LmuRestSource
        before = list(LmuRestSource.FIELDS["laps"])
        for _ in range(3):
            mine = LmuRestSource(field_overrides={"laps": ["myLaps"]})
        self.assertEqual(mine.FIELDS["laps"], ["myLaps"] + before)
        self.assertEqual(LmuRestSource.FIELDS["laps"], before)
        self.assertEqual(LmuRestSource().FIELDS["laps"], before)


class TestAFileWithAMistakeInIt(unittest.TestCase):
    """A typing mistake threw every setting away without a word: no fullscreen,
    no tank sizes, and nothing to say why (27 Dec 2026)."""

    GOOD = '{\n  "screen": "smallest",\n  "tank_capacities": {"LMP2": 75}\n}'

    def load(self, text, encoding="utf-8"):
        p = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(p, "w", encoding=encoding) as fh:
            fh.write(text)
        self.path = p
        return Config.load(p)

    def test_what_can_be_read_is_used_and_the_line_named(self):
        cfg = self.load(self.GOOD.replace("75}\n", "75},\n"))
        self.assertEqual((cfg.screen, cfg.tank_capacities),
                         ("smallest", {"LMP2": 75}))
        self.assertRegex(cfg.load_notes[0], "line [34]")      # by Python version

    def test_what_cannot_be_read_is_named(self):
        cfg = self.load('{"screen": "smallest", "reserve_energy": 1,5}')
        self.assertEqual((cfg.screen, cfg.reserve_energy), ("smallest", 1.0))
        self.assertIn("reserve_energy", cfg.load_notes[0])

    def test_as_windows_programs_save_it(self):
        for encoding in ("utf-8-sig", "utf-16"):
            cfg = self.load(self.GOOD, encoding)
            self.assertEqual((cfg.screen, cfg.load_notes), ("smallest", []))
            cfg.window_x = 5
            cfg.persist_ui_state(self.path)
            self.assertEqual(Config.load(self.path).window_x, 5)

    def test_a_misspelt_name_is_pointed_out(self):
        self.assertIn('"screen"', self.load('{"scren": "smallest"}').load_notes[0])
        # ...but not one of another version.
        self.assertEqual(self.load('{"dash_colour": 1}').load_notes, [])

    def test_a_figure_that_cannot_be_right_keeps_the_default(self):
        for name, value in (("reserve_energy", -5), ("reserve_litres", -1),
                            ("manual_my_pace", -3), ("leader_stops", 1.5),
                            ("mc_runs", 0), ("refuel_seconds_per_percent", 0),
                            ("pit_exit_fraction", 2)):
            cfg = self.load(json.dumps({name: value}))
            self.assertEqual(getattr(cfg, name), getattr(Config(), name), name)
            self.assertIn(name, cfg.load_notes[0])

    def test_a_whole_number_may_be_written_as_1500_0(self):
        cfg = self.load('{"mc_runs": 1500.0}')
        self.assertEqual((cfg.mc_runs, cfg.load_notes), (1500, []))
        self.assertIsInstance(cfg.mc_runs, int)

    def test_the_defaults_are_within_their_own_limits(self):
        cfg = self.load(json.dumps({k: v for k, v in vars(Config()).items()}))
        self.assertEqual(cfg.load_notes, [])

    def test_nothing_is_left_beside_it(self):
        self.load(self.GOOD).persist_ui_state(self.path)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config.json"])
