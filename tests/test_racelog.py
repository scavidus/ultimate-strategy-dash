"""Tests for the per-session race log."""
import json
import os
import tempfile
import unittest

from lmufuel.app import Readout
from lmufuel.estimator import Estimate
from lmufuel.racelog import RaceLog
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop


def live(in_pits=False, my_class="Hypercar", unit="%VE", tank=100.0,
         tank_from=""):
    plan = plan_stop(
        now=100.0, time_remaining=1800.0,
        leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
        fuel_now=30.0,
        settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
        mc_runs=100, seed=3,
    )
    est = Estimate(ok=True, session_elapsed=100.0, time_remaining=1800.0,
                   energy=30.0, energy_per_lap=7.4, fuel=25.2, fuel_ratio=0.84,
                   my_pace=232.0, leader_pace=208.0, leader_class="Hypercar",
                   my_fraction=0.6, leader_fraction=0.4, in_pits=in_pits,
                   my_class=my_class, limit_unit=unit, limit_capacity=tank,
                   limit_capacity_from=tank_from,
                   leader_stops_basis="guess")
    return Readout(ok=True, status="live", plan=plan, estimate=est,
                   source="rest: localhost:6397", pit_lane_text="36s Spa-Francorchamps",
                   warnings=["refuel rate is the baseline"])


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class TestRaceLog(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.clock = FakeClock()
        self.log = RaceLog(self.dir, every=2.0, clock=self.clock)

    def tearDown(self):
        self.log.close()

    def lines(self):
        with open(self.log.path, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def test_a_line_holds_what_the_plan_was_built_from(self):
        self.assertTrue(self.log.record(live()))
        self.assertTrue(self.log.path.endswith(".jsonl"))
        self.assertIn("lmufuel-rest-", os.path.basename(self.log.path))
        (row,) = self.lines()
        for key in ("elapsed", "remaining", "my_frac", "my_pace", "ld_frac",
                    "ld_pace", "ld_stops", "ld_stops_basis", "energy",
                    "laps_to_flag", "p_extra", "buffer", "fill_to", "pit_loss",
                    "lane", "dist", "warn"):
            self.assertIn(key, row, key)
        self.assertEqual(row["ld_stops_basis"], "guess")
        from lmufuel import __version__
        self.assertEqual(row["app"], __version__)
        self.assertEqual(row["lane"], "36s Spa-Francorchamps")

    def test_it_records_the_strategy_choice(self):
        # A followed save must not read as a flat-out plan with odd figures.
        self.assertTrue(self.log.record(live()))
        (row,) = self.lines()
        self.assertEqual([o[0] for o in row["opts"]], [0])
        self.assertEqual(row["best"], 0)
        self.assertIs(row["follow_save"], False)
        self.assertEqual(row["burn_now"], 7.4)
        # What a save was measured from, and where that came from.
        self.assertIn("burn_normal", row)
        self.assertIn("burn_normal_from", row)

    def test_it_records_which_car_and_whose_tank_it_planned_on(self):
        # Without these, a log cannot answer "did it recognise my car?" -
        # which is the question six of them could not answer.
        self.log.record(live(my_class="LMP2_ELMS", unit="L", tank=75.0,
                             tank_from="LMP2 spec"))
        (row,) = self.lines()
        self.assertEqual(row["my_class"], "LMP2_ELMS")
        self.assertEqual(row["unit"], "L")
        self.assertEqual(row["tank"], 75.0)
        self.assertEqual(row["tank_from"], "LMP2 spec")

    def test_it_is_throttled(self):
        self.assertTrue(self.log.record(live()))
        self.assertFalse(self.log.record(live()))       # too soon
        self.clock.t += 2.5
        self.assertTrue(self.log.record(live()))
        self.assertEqual(len(self.lines()), 2)

    def test_entering_and_leaving_the_pits_is_never_throttled(self):
        self.assertTrue(self.log.record(live()))
        self.assertTrue(self.log.record(live(in_pits=True)))      # pit in
        self.assertFalse(self.log.record(live(in_pits=True)))     # still in
        self.assertTrue(self.log.record(live(in_pits=False)))     # pit out
        rows = self.lines()
        self.assertEqual([r.get("event") for r in rows],
                         [None, "pit in", "pit out"])

    def test_each_stop_and_lane_note_is_written_once(self):
        # Silverstone, 14 Dec 2026: neither the tyre change nor the lane was
        # learned, and the log could not say why.
        stop = {"still": 19.2, "fuelling": 5.8, "service": 10.4, "kept": True,
                "why": ""}
        lane = {"lane": 116.0, "timed": "line", "kept": False,
                "why": "outside 5-90s"}
        r = live()
        r.stop_note, r.lane_note = stop, lane
        self.log.record(r)
        self.clock.t += 2.5
        self.log.record(r)
        rows = self.lines()
        self.assertEqual(rows[0]["stop_note"], stop)
        self.assertEqual(rows[0]["lane_note"], lane)
        # The lane in force is still there, untouched by the note.
        self.assertEqual(rows[0]["lane"], "36s Spa-Francorchamps")
        self.assertNotIn("stop_note", rows[1])
        self.assertNotIn("lane_note", rows[1])
        # The next visit's note is a new one, and is written.
        r.stop_note = dict(stop, still=20.0)
        self.clock.t += 2.5
        self.log.record(r)
        self.assertEqual(self.lines()[2]["stop_note"]["still"], 20.0)

    def test_a_waiting_readout_is_logged_too(self):
        r = Readout(ok=False, status="waiting for energy per lap", source="rest")
        self.assertTrue(self.log.record(r))
        (row,) = self.lines()
        self.assertFalse(row["ok"])
        self.assertIn("waiting", row["status"])
        self.assertNotIn("laps_to_flag", row)

    def test_an_unwritable_folder_never_raises(self):
        # A file where the folder should be: makedirs fails.
        blocker = os.path.join(self.dir, "blocked")
        with open(blocker, "w") as fh:
            fh.write("x")
        log = RaceLog(blocker, every=0.0, clock=self.clock)
        self.assertFalse(log.record(live()))
        self.assertIsNotNone(log.failed)
        self.assertFalse(log.record(live()))          # and does not retry forever


class TestEngineWiring(unittest.TestCase):
    def test_off_by_config(self):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        self.assertIsNone(Engine(Config(log_races=False)).log)

    def test_on_by_default_but_silent_without_a_source(self):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        d = tempfile.mkdtemp()
        eng = Engine(Config(log_dir=d))
        self.assertIsNotNone(eng.log)
        eng.readout()
        self.assertEqual(os.listdir(d), [])            # nothing to log yet


if __name__ == "__main__":
    unittest.main()
