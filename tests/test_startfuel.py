"""START WITH: the fuel for a RaceRoom race, on its setup screen."""
import tkinter as tk
import unittest
from types import SimpleNamespace

from usd.app import Engine
from usd.config import Config
from usd.model import RaceSetup
from usd.render import start_lines
from usd.sources import r3elayout as L
from usd.sources.r3e import setup_from
from usd.ui import DIM, RISKY, SAFE, Overlay
from tests.test_raceroom_race import drive, frame

TRACK, CLASS = "Circuit Zandvoort - Modern - Grand Prix", "DTM 2026"


def setup(**kw):
    """The screen as read on 23 Dec 2026."""
    given = dict(track_name=TRACK, car_class=CLASS, duration=1200.0,
                 capacity=105.0, fuel=33.32, expected_fuel=2.166,
                 pit_window=(300.0, 900.0))
    return RaceSetup(**{**given, **kw})


def engine(s=None, pace=True, burn=True):
    eng = Engine(Config(source="r3e", log_races=False))
    if burn:
        for b in (2.273, 2.262, 2.285):
            eng.learned.note_normal_burn(f"{TRACK}|{CLASS}|L", b, new=True)
    if pace:
        eng.learned.note_race_pace(f"{TRACK}|{CLASS}", 95.5, new=True)
        eng.learned.note_race_pace(f"{TRACK}|{CLASS}|leader", 94.7, new=True)
    eng.source = SimpleNamespace(setup=s or setup(), name="r3e", close=lambda: None)
    return eng


class TestTheFigure(unittest.TestCase):
    def test_the_race_it_was_built_after(self):
        f = engine().start_fuel()
        # 13 laps in both races there, and one more might have come.
        self.assertEqual((f.litres, f.laps, f.covered), (33, 13, 14))
        self.assertTrue(f.tank_is_enough)       # 33.3 L
        self.assertFalse(engine(setup(fuel=20.0)).start_fuel().tank_is_enough)

    def test_never_a_made_up_figure(self):
        self.assertIsNone(engine(pace=False).start_fuel())
        self.assertIsNone(engine(burn=False, s=setup(expected_fuel=0.0)).start_fuel())
        self.assertEqual(engine(burn=False).start_fuel().burn_from, "game")

    def test_the_whole_race_however_long(self):
        """Starting heavier always beats refuelling (the owner)."""
        f = engine(setup(duration=3600.0)).start_fuel()
        self.assertFalse(f.full)
        self.assertGreater(f.litres, f.laps * 2.28)
        f = engine(setup(duration=7200.0)).start_fuel()
        self.assertEqual((f.litres, f.full), (105, True))

    def test_a_full_tank_promises_no_lap_it_may_not_do(self):
        from usd.startfuel import start_fuel
        from usd.strategy import CarTiming, FuelSettings
        f = start_fuel(duration=7200.0, burn=2.5, pace=100.0, capacity=75.0,
                       leader=CarTiming(0.0, 100.0), opening=0.5, harder=1.15,
                       settings=FuelSettings(fuel_per_lap=2.5,
                                             tank_capacity=75.0), mc_runs=100)
        self.assertTrue(f.full)
        # 30 at the game's burn; the litres are for 15% more and the start.
        self.assertEqual(f.covered, 25)
        self.assertLessEqual((f.covered + 0.5) * 2.5 * 1.15, 75.0)

    def test_without_an_obligatory_stop(self):
        f = engine(setup(pit_window=None)).start_fuel()
        self.assertIsNone(f.window)
        self.assertGreaterEqual(f.litres, 13 * 2.27)
        self.assertFalse(any("tyres" in words for words, _ in start_lines(f)))

    def test_a_minimum_stop_is_said(self):
        f = engine(setup(min_stop=40.0)).start_fuel()
        self.assertEqual(f.litres, 33)
        self.assertIn(("then change tyres only - window 5 to 15 min, minimum 40 s",
                       "dim"), start_lines(f))
        self.assertIsNotNone(engine(setup(min_stop=40.0, pit_window=None)).start_fuel())

    def test_time_and_a_lap(self):
        self.assertEqual(engine(setup(laps_after_clock=1)).start_fuel().laps, 14)

    def test_it_is_worked_out_once(self):
        eng = engine()
        self.assertIs(eng.start_fuel(), eng.start_fuel())
        eng.source.setup = None
        self.assertIsNone(eng.start_fuel())
        self.assertFalse(eng.setting_up)


class TestOnTheGrid(unittest.TestCase):
    """A plan before a lap is driven, by the lap times of earlier races."""

    def grid(self, at=0.0, pace=True, unseen=True, **kw):
        eng = Engine(Config(source="r3e", log_races=False))
        eng.learned.note_normal_burn("X|DTM 2026|L", 2.6, new=True)
        if pace:
            eng.learned.note_race_pace("X|DTM 2026", 103.0, new=True)
            eng.learned.note_race_pace("X|DTM 2026|leader", 102.0, new=True)
        for n in range(int(at * 10) + 1):
            snap = frame(n / 10, window=(300.0, 900.0), length=1200.0,
                         fuel=60.0, unseen=unseen, **kw)
            snap.track_name = "X"
            eng.estimator.update(snap)
            eng._last_snapshot = snap
        return eng

    def test_there_is_a_plan(self):
        r = self.grid().readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual((r.estimate.my_pace, r.estimate.leader_pace), (103.0, 102.0))
        self.assertEqual(r.estimate.leader_stops_basis, "obliged")
        self.assertTrue(r.plan.tank_does)
        self.assertEqual(r.plan.laps_to_flag, 12)

    def test_the_opening_lap_does_not_replace_it(self):
        est = self.grid(1.5).readout().estimate
        self.assertEqual((est.my_pace, est.leader_pace), (103.0, 102.0))
        est = self.grid(3.5).readout().estimate
        self.assertFalse(est.pace_from_earlier)

    def test_never_a_made_up_one(self):
        self.assertIn("your lap time", self.grid(pace=False).readout().status)
        self.assertFalse(self.grid(unseen=False).readout().ok)      # LMU
        self.assertFalse(self.grid(leader_class="GTR 1").readout().ok)


class TestFromPractice(unittest.TestCase):
    def practice(self, s=None, pace=95.5, **kw):
        eng = engine(s, pace=False, **kw)
        eng.learned.note_race_pace(f"{TRACK}|{CLASS}|practice", pace, new=True)
        return eng

    def test_it_never_asks_for_less_than_a_race_did(self):
        for pace in (93.0, 94.0, 95.0, 95.5, 96.0, 97.0):
            for minutes in (15, 20, 25, 30, 40):
                s = setup(duration=60.0 * minutes)
                got = self.practice(s, pace).start_fuel()
                self.assertTrue(got.from_practice)
                self.assertLessEqual(got.laps, got.covered)
                for quicker in (0.90, 0.93, 0.95, 0.98, 1.0):
                    eng = engine(s, pace=False)
                    eng.learned.note_race_pace(f"{TRACK}|{CLASS}", pace, new=True)
                    eng.learned.note_race_pace(f"{TRACK}|{CLASS}|leader",
                                               pace * quicker, new=True)
                    self.assertGreaterEqual(got.litres, eng.start_fuel().litres)

    def test_a_race_takes_over(self):
        eng = self.practice()
        self.assertIn("from practice", start_lines(eng.start_fuel())[-1][0])
        for who, pace in (("", 95.5), ("|leader", 94.7)):
            eng.learned.note_race_pace(f"{TRACK}|{CLASS}{who}", pace, new=True)
        eng.source.setup = setup(fuel=34.0)
        self.assertFalse(eng.start_fuel().from_practice)

    def test_a_first_visit_goes_by_the_games_burn(self):
        f = self.practice(burn=False).start_fuel()
        self.assertEqual(f.burn_from, "game")
        self.assertIn("lap time from practice", start_lines(f)[-1][0])

    def test_practice_laps_are_kept_apart(self):
        eng = drive(5.3, fuel=60.0)
        eng._last_snapshot.track_name = "X"
        eng._last_snapshot.session_type = "PRACTICE1"
        eng.readout()
        self.assertEqual(set(eng.learned.data["race_pace"]), {"X|DTM 2026|practice"})


class TestThePaceIsKept(unittest.TestCase):
    def test_once_a_race_by_its_last_laps(self):
        eng = drive(3.3, fuel=60.0)
        kept = eng.learned.data["race_pace"]
        eng.readout()
        self.assertEqual(kept, {})              # too few laps
        for at in (5.3, 6.3):
            snap = frame(at, fuel=60.0)
            snap.track_name = "X"
            eng = drive(at, fuel=60.0) if at == 5.3 else eng
            eng._last_snapshot = snap
            eng.estimator.update(snap)
            eng.readout()
        kept = eng.learned.data["race_pace"]
        self.assertEqual({k: len(v) for k, v in kept.items()},
                         {"X|DTM 2026": 1, "X|DTM 2026|leader": 1})
        self.assertAlmostEqual(kept["X|DTM 2026"][0], 103.0, delta=1.0)


class TestReadingTheScreen(unittest.TestCase):
    def memory(self, **kw):
        s = L.Shared()
        given = dict(game_in_menus=1, session_type=2, session_phase=3,
                     session_length_format=0, session_time_duration=1200.0,
                     session_time_remaining=1200.0, pit_window_status=1,
                     pit_window_start=5, pit_window_end=15, num_cars=0,
                     pit_min_duration_total=40.0, pit_min_duration_left=-1.0,
                     fuel_left=33.32, fuel_capacity=105.0, fuel_per_lap=2.166,
                     fuel_use_active=1, virtual_energy_capacity=-1.0)
        for k, v in {**given, **kw}.items():
            setattr(s, k, v)
        for name, text in (("track_name", b"Circuit Zandvoort - Modern"),
                           ("layout_name", b"Grand Prix")):
            getattr(s, name)[:len(text)] = text
        s.vehicle_info.class_id = 13571
        return s

    def test_as_it_was(self):
        got = setup_from(self.memory(), {13571: CLASS})
        self.assertEqual((got.track_name, got.car_class, got.duration, got.pit_window),
                         (TRACK, CLASS, 1200.0, (300.0, 900.0)))
        self.assertEqual(got.min_stop, 40.0)
        self.assertEqual(setup_from(
            self.memory(pit_min_duration_total=-1.0), {}).min_stop, 0.0)
        self.assertIsNone(setup_from(self.memory(pit_window_end=-1), {}).pit_window)

    def test_anything_else_is_not_it(self):
        for kw in (dict(game_in_menus=0), dict(session_type=0), dict(session_type=1),
                   dict(session_phase=5), dict(session_phase=6),
                   dict(session_length_format=1), dict(session_time_duration=-1.0),
                   dict(fuel_use_active=0), dict(virtual_energy_capacity=1.0),
                   dict(game_in_replay=1)):
            with self.subTest(kw):
                self.assertIsNone(setup_from(self.memory(**kw), {}))


class TestTheScreen(unittest.TestCase):
    def setUp(self):
        try:
            self.app = Overlay(Config(source="r3e", log_races=False), autostart=False)
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.app.destroy)

    def show(self, eng):
        self.app._render_setup(eng.start_fuel())
        self.app.update()
        return self.app.finish

    def test_in_the_middle_and_it_fits(self):
        for s in (setup(), setup(fuel=20.0), setup(duration=7200.0),
                  setup(pit_window=None), setup(min_stop=120.0), None):
            eng = engine(s)
            if s is None:                       # the longest words there are
                eng = TestFromPractice().practice(burn=False)
            c = self.show(eng)
            w, h = c.winfo_width(), c.winfo_height()
            for tag in ("title", "litres", "line0", "line1", "line2"):
                box = c.bbox(tag)
                self.assertLessEqual(abs(box[0] + box[2] - w), 3, tag)
                self.assertGreater(box[0], 0, tag)
            # By the letters: a line of type has blanks round them.
            self.assertGreater(c.bbox("title")[1], 0)
            self.assertLess(c.bbox(c.find_all()[-1])[3], h)

    def test_the_words(self):
        c = self.show(engine())
        self.assertEqual(c.itemcget("litres", "text"), "33")
        self.assertEqual(c.itemcget("line1", "text"), "33.3 L IN THE TANK - ENOUGH")
        self.assertEqual(c.itemcget("line1", "fill"), SAFE)
        self.assertEqual(c.itemcget("line2", "fill"), DIM)
        c = self.show(engine(setup(fuel=20.0)))
        self.assertEqual(c.itemcget("line1", "fill"), RISKY)

    def test_not_known_is_said(self):
        self.show(engine(pace=False))
        self.assertFalse(self.app.finish.winfo_ismapped())
        self.assertIn("4 LAPS IN PRACTICE", self.app.lbl_wait_for.cget("text"))


if __name__ == "__main__":
    unittest.main()
