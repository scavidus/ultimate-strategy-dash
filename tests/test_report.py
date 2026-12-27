"""The report after a race, from logs made here with known answers."""

import json
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from usd import report
from usd.app import Engine
from usd.config import Config
from usd.estimator import Estimate
from usd.render import finish_view, result_tiles

LAP, BURN = 100.0, 2.5


def race(laps=12, stop=None, fill=30.0, asked=30.0, start=0.0, fuel=32.0, **over):
    """A log line every 2 s of a race of `laps`; `stop` = the lap pitted on, 40 s."""
    rows, t, done, frac, box, had = [], start, 0, 0.0, 0.0, False
    while done < laps:
        in_pits = box > 0
        rows.append(dict(
            t=1.8e9 + t, app="9.9.9", ok=True, track="Spa", session="RACE1",
            my_class="LMP2", unit="L", tank=75.0, elapsed=t, my_laps=done,
            my_frac=round(frac, 4), my_pace=LAP, energy=0.0, fuel=round(fuel, 3),
            in_pits=in_pits, laps_to_flag=laps - done, stops_left=int(bool(stop) and not had),
            fill_to=asked, pit_loss=40.0, ld_name="Somebody Else", rivals=[["Another One"]],
            **over))
        t += 2.0
        if in_pits:
            box -= 2.0
            fuel = min(fill, fuel + 2.0) if box < 36.0 else fuel
            if box <= 0:
                rows[-1]["stop_note"] = dict(still=40.0, fuelling=12.0, service=0.0)
            continue
        frac += 2.0 / LAP
        fuel -= BURN * 2.0 / LAP
        if stop == done + 1 and frac >= 0.9 and not had:
            box, had = 40.0, True
        if frac >= 1.0 - 1e-9:
            done, frac = done + 1, frac - 1.0
    rows.append(dict(rows[-1], elapsed=t, my_laps=done, my_frac=0.0, finished=True,
                     fuel=75.0, laps_to_flag=0, ok=False))
    return rows


class TestTheFacts(unittest.TestCase):
    def test_a_race_without_a_stop(self):
        f = report.facts(race())
        self.assertEqual((f["laps"], f["finished"], f["stops"]), (12, True, []))
        self.assertAlmostEqual(f["pace"], LAP, delta=0.1)
        self.assertAlmostEqual(f["burn"], BURN, delta=0.02)
        self.assertAlmostEqual(f["left"], 32.0 - 12 * BURN, delta=0.1)
        self.assertEqual(f["count"]["right_from"], 1)
        self.assertEqual(f["look"], [])

    def test_what_the_stop_cost(self):
        f = report.facts(race(stop=6))
        [s] = f["stops"]
        self.assertEqual(s["lap"], 6)
        self.assertAlmostEqual(s["lost"], 40.0, delta=1.0)
        self.assertEqual(s["expected"], 40.0)
        self.assertAlmostEqual(s["level"], 30.0, delta=0.1)
        self.assertTrue(f["lap_list"][5]["pit"])
        self.assertIsNone(f["lap_list"][5]["used"])

    def test_leaving_with_less_than_asked(self):
        f = report.facts(race(stop=6, fill=20.0, asked=30.0))
        self.assertIn("You left the stop on lap 6 with 20 L; the dash asked for 30.",
                      f["look"])

    def test_a_close_finish_is_said(self):
        f = report.facts(race(fuel=30.1))
        self.assertIn("Only 0.1 L left at the flag.", f["look"])

    def test_calls_taken_back_are_told_once(self):
        rows = race()
        for r in rows[200:210] + rows[240:250]:
            r["stops_left"] = 1
        f = report.facts(rows)
        [line] = [x for x in f["look"] if "went" in x]
        self.assertIn("between no stop and 1 stop, 3 times", line)

    def test_the_lap_count_from_when_it_was_right(self):
        rows = race()
        for r in rows[:-1]:
            if r["my_laps"] < 8:
                r["laps_to_flag"] += 1
        c = report.facts(rows)["count"]
        self.assertEqual((c["first"], c["right_from"]), (13, 9))

    def test_what_the_damage_cost(self):
        rows = race()
        for r in rows:
            if r["my_laps"] >= 6 or r["my_laps"] == 5 and r["my_frac"] > 0.5:
                r["repair_s"] = 30.0
        d = report.facts(rows)["damage"]
        self.assertEqual((d["lap"], d["seconds"], d["after"]), (6, 30.0, 6))
        self.assertAlmostEqual(d["loss"], 0.0, delta=0.1)

    def test_a_paused_game_is_no_gap_and_silence_is(self):
        rows = race()
        for r in rows[100:]:
            r["t"] += 600.0
        self.assertEqual(report.facts(rows)["gaps"], [])
        self.assertEqual(len(report.facts(race()[:100] + race()[120:])["gaps"]), 1)

    def test_no_finish_in_the_log(self):
        f = report.facts(race()[:-1])
        self.assertFalse(f["finished"])
        self.assertIsNone(f["left"])
        self.assertIn("ends before the flag", report.page(f))


class TestTheLogs(unittest.TestCase):
    def test_races_are_cut_apart_and_practice_left_out(self):
        practice = [dict(r, session="PRACTICE1") for r in race(4)]
        rows = practice + race(5) + race(6) + [{"status": "waiting"}] + race(1)
        self.assertEqual([r[-1]["my_laps"] for r in report.races(rows)], [5, 6])

    def test_the_page_names_nobody_else(self):
        page = report.page(report.facts(race(stop=6)))
        self.assertNotIn("Somebody", page)
        self.assertNotIn("Another One", page)
        self.assertIn("Spa", page)

    def test_the_last_race_of_the_newest_log_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(report.write(directory=d))
            for name, laps in (("usd-LMU-1.jsonl", 5), ("usd-LMU-2.jsonl", 7)):
                with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
                    fh.write("\n".join(json.dumps(r) for r in race(laps)) + '\n{"cut of')
                os.utime(os.path.join(d, name), (laps, laps))
            made = report.write(directory=d)
            self.assertEqual(os.path.basename(made), "report-LMU-2.html")
            with open(made, encoding="utf-8") as fh:
                self.assertIn("<b>7</b><span>laps", fh.read())


class TestTheFinishScreen(unittest.TestCase):
    def tiles(self, **kw):
        return [t[:2] for t in result_tiles(report.facts(race(**kw)))]

    def test_four_figures(self):
        self.assertEqual(self.tiles(), [
            ("2.0 L", "fuel left at flag"), ("no", "stop"),
            ("2.50 L", "a lap"), ("lap 1", "lap count right since")])
        self.assertEqual(self.tiles(stop=6)[1], ("40s", "1 stop  >  40s planned"))
        self.assertEqual(self.tiles(burn_normal=2.63)[2], ("2.50 L", "a lap  >  5% saved"))
        self.assertEqual(self.tiles(burn_normal=2.5)[2], ("2.50 L", "a lap  >  as usual"))

    def test_a_dash_started_in_mid_race_says_from_where(self):
        rows = [r for r in race() if r["my_laps"] >= 4]
        self.assertEqual(result_tiles(report.facts(rows))[1][:2],
                         ("no", "stop  >  since lap 5"))

    def test_the_gravest_thing_is_the_one_line(self):
        f = report.facts(race(stop=6, fill=20.0, asked=30.0, fuel=32.0))
        self.assertEqual(f["note"], "filled to 20 on lap 6  -  asked 30 L")
        f = report.facts(race(fuel=30.1))
        self.assertEqual(f["note"], "only 0.1 L left at the flag")
        self.assertTrue(result_tiles(f)[0][2])      # and its tile is yellow

    def test_the_place_stands_until_the_figures_are_there(self):
        est, f = Estimate(my_place=3, field_size=20), report.facts(race())
        self.assertEqual(finish_view(est).tiles, ())
        view = finish_view(est, True, f)
        self.assertEqual((view.place, view.trophy, len(view.tiles)), ("P3", 3, 4))
        self.assertEqual(finish_view(est, False, f).tiles, ())      # practice

    def test_worked_out_once_after_the_flag_and_forgotten_in_the_next_race(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "usd-LMU-1.jsonl")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(json.dumps(r) for r in race(5)))
            engine = Engine(Config(source="sim", log_races=False))
            engine.log = SimpleNamespace(path=path, close=lambda: None)
            home, racing = Estimate(finished=True), Estimate()
            self.assertIsNone(engine._race_result(racing, True))
            self.assertIsNone(engine._race_result(home, False))     # not in the log yet
            self.assertIsNone(engine._result)
            engine._race_result(home, True)
            until = time.monotonic() + 5.0
            while not engine._race_result(home, True) and time.monotonic() < until:
                time.sleep(0.01)
            got = engine._race_result(home, True)
            self.assertEqual(got["laps"], 5)
            self.assertIs(engine._race_result(home, True), got)
            self.assertIsNone(engine._race_result(racing, True))

    def test_a_log_that_cannot_be_read_leaves_the_place(self):
        engine = Engine(Config(source="sim", log_races=False))
        engine.log = SimpleNamespace(path="no such file", close=lambda: None)
        engine._race_result(Estimate(finished=True), True)
        time.sleep(0.05)
        self.assertIsNone(engine._race_result(Estimate(finished=True), True))


if __name__ == "__main__":
    unittest.main()
