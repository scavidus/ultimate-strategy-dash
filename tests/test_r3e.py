"""RaceRoom's shared memory, on a buffer built here (no game needed)."""
import ctypes
import unittest
from types import SimpleNamespace
from unittest import mock

from usd.config import Config
from usd.estimator import Estimator
from usd.model import CarSnapshot, Snapshot
from usd.sources import r3elayout as L
from usd.sources.r3e import load_class_names, snapshot_from, tyres_marked


def shared(**kw):
    s = L.Shared()
    s.version_major, s.version_minor = 3, 6
    s.all_drivers_offset = L.NUM_CARS_OFFSET
    s.driver_data_size = ctypes.sizeof(L.DriverData)
    s.layout_length = 6979.7
    s.track_name[:6] = b"Spa GP"
    s.session_type, s.session_phase = 2, 5
    s.session_length_format = 0
    s.session_time_duration, s.session_time_remaining = 600.0, 108.5
    s.player.game_simulation_time = 512.3
    s.fuel_left, s.fuel_capacity = 60.5, 105.0
    s.virtual_energy_left = s.virtual_energy_capacity = -1.0
    s.lap_time_previous_self = 141.2
    s.vehicle_info.slot_id, s.vehicle_info.class_id = 7, 13571
    for i in range(12):
        s.pit_menu_state[i] = -1
    s.num_cars = 2
    for n, (slot, place, laps, frac) in enumerate(((3, 1, 4, 0.5), (7, 2, 3, 0.9))):
        d = s.drivers[n]
        d.info.slot_id, d.info.class_id, d.place = slot, 13571, place
        d.completed_laps, d.lap_distance_fraction = laps, frac
        d.lap_distance = frac * 6979.7
        d.virtual_energy = -1.0
        d.sector_time_previous_self[2] = 140.3
    for k, v in kw.items():
        setattr(s, k, v)
    return s


NAMES = {13571: "DTM 2026"}


class TestLayout(unittest.TestCase):
    def test_sizes_as_the_game_reports_them(self):
        # Read off the running game, version 3.6 (21 Dec 2026).
        self.assertEqual(ctypes.sizeof(L.DriverData), 328)
        self.assertEqual(L.NUM_CARS_OFFSET, 2008)
        self.assertEqual(L.layout_problems(shared()), [])

    def test_another_version_is_refused(self):
        s = shared()
        s.version_major = 4
        self.assertTrue(L.layout_problems(s))
        s = shared()
        s.driver_data_size = 300
        self.assertTrue(L.layout_problems(s))


class TestThePitWindow(unittest.TestCase):
    def snap(self, status=2, start=8, end=23, served=0, **kw):
        s = shared(session_time_duration=1800.0, session_time_remaining=1200.0,
                   pit_window_status=status, pit_window_start=start,
                   pit_window_end=end, **kw)
        for d in s.drivers[:2]:
            d.pitstop_status = served
        return snapshot_from(s, NAMES)

    def test_minutes_of_the_race_clock(self):
        # Ten minutes gone, whatever the simulation time says.
        snap = self.snap()
        self.assertTrue(snap.must_stop)
        self.assertEqual(snap.pit_window, (-120.0, 780.0))
        self.assertFalse(snap.stop_served)

    def test_none(self):
        for kw in (dict(status=0), dict(status=1, start=-1, end=-1)):
            with self.subTest(kw):
                snap = self.snap(**kw)
                self.assertFalse(snap.must_stop)
                self.assertIsNone(snap.pit_window)

    def test_served(self):
        # 3 is only "stopped": it showed for a stop without tyres.
        self.assertFalse(self.snap(status=3).stop_served)
        self.assertTrue(self.snap(status=4).stop_served)
        self.assertTrue(self.snap(served=2).stop_served)
        self.assertIsNone(self.snap(served=-1).stop_served)

    def test_the_tyres_it_asks_for(self):
        self.assertEqual(self.snap(served=0).stop_tyres, 2)
        self.assertEqual(self.snap(served=1).stop_tyres, 4)
        self.assertIsNone(self.snap(served=-1).stop_tyres)

    def test_the_games_count_in_the_box(self):
        self.assertAlmostEqual(self.snap(
            pit_state=3, pit_total_duration=22.8, pit_elapsed_time=4.0).box_left, 18.8, 4)
        self.assertIsNone(self.snap(
            pit_state=2, pit_total_duration=-1.0, pit_elapsed_time=-1.0).box_left)

    def test_the_tyres_being_changed(self):
        for action, axles in ((-1, ()), (0, ()), (8, ()), (16, ("front",)),
                              (8 + 16 + 32, ("front", "rear"))):
            with self.subTest(action):
                self.assertEqual(self.snap(pit_action=action).axles_in_hand, axles)


class TestSnapshot(unittest.TestCase):
    def test_a_race(self):
        snap = snapshot_from(shared(), NAMES)
        self.assertEqual(snap.session_type, "RACE1")
        self.assertEqual(snap.session_end_time, 600.0)
        self.assertAlmostEqual(snap.session_time_remaining, 108.5)
        self.assertAlmostEqual(snap.session_elapsed, 512.3, places=3)
        self.assertAlmostEqual(snap.fuel, 60.5)
        self.assertEqual((snap.fuel_capacity, snap.fuel_capacity_from), (105.0, "car"))
        self.assertFalse(snap.has_energy)
        self.assertIsNone(snap.virtual_energy)
        self.assertEqual(snap.player.slot_id, 7)
        self.assertEqual(snap.player.car_class, "DTM 2026")
        self.assertAlmostEqual(snap.player.last_lap_time, 141.2, places=3)
        self.assertEqual(snap.leader.slot_id, 3)
        self.assertAlmostEqual(snap.leader.last_lap_time, 140.3, places=3)
        self.assertAlmostEqual(snap.leader.lap_fraction(0.0), 0.5)
        self.assertIsNone(snap.pit_menu_tyres)
        self.assertEqual((snap.max_laps, snap.laps_after_clock), (0, 0))

    def test_virtual_energy(self):
        snap = snapshot_from(shared(virtual_energy_left=30.0,
                                    virtual_energy_capacity=120.0), NAMES)
        self.assertTrue(snap.has_energy)
        self.assertAlmostEqual(snap.virtual_energy, 25.0)

    def test_formats(self):
        self.assertEqual(snapshot_from(shared(session_length_format=2), NAMES)
                         .laps_after_clock, 1)
        laps = snapshot_from(shared(session_length_format=1, number_of_laps=20), NAMES)
        self.assertEqual(laps.max_laps, 20)

    def test_after_the_flag_the_clock_is_not_the_race(self):
        snap = snapshot_from(shared(session_phase=6, session_time_remaining=59.6), NAMES)
        self.assertEqual(snap.session_time_remaining, 0.0)

    def test_nothing_in_the_menus(self):
        self.assertIsNone(snapshot_from(shared(game_in_menus=1), NAMES))
        self.assertIsNone(snapshot_from(shared(num_cars=0), NAMES))

    def test_an_unknown_class_is_a_number(self):
        self.assertEqual(snapshot_from(shared(), {}).player.car_class, "class 13571")

    def test_tyres_marked(self):
        menu = [-1] * 12
        self.assertIsNone(tyres_marked(menu))
        menu[4], menu[5] = 1, 0
        self.assertEqual(tyres_marked(menu), 2)
        menu[5] = 1
        self.assertEqual(tyres_marked(menu), 4)
        menu[4] = menu[5] = 0
        self.assertEqual(tyres_marked(menu), 0)

    def test_no_data_file_is_no_names(self):
        self.assertEqual(load_class_names("no such file.json"), {})


class TestTheSetupCheck(unittest.TestCase):
    """discover.bat, for this game as for the other."""

    def check(self, **kw):
        import contextlib
        import io
        from usd.__main__ import cmd_discover
        from usd.sources import r3e

        def opened(source):
            source._mm = mock.Mock()
            source._shared = lambda: shared(**kw)
        out = io.StringIO()
        with mock.patch.object(r3e.R3eSource, "open", opened), \
                contextlib.redirect_stdout(out):
            cmd_discover(Config(), SimpleNamespace(source="r3e", dump=None))
        return out.getvalue()

    def test_it_says_what_it_reads(self):
        text = self.check()
        for word in ("RaceRoom shared memory", "PASS", "Spa GP", "60.50 / 105.0 L",
                     "cars    : 2"):
            self.assertIn(word, text)

    def test_without_the_game_it_says_so(self):
        from usd.sources.base import SourceError
        from usd.sources.r3e import R3eSource
        empty = mock.Mock(read=lambda size: bytes(size))
        with mock.patch("usd.sources.r3e.mmap.mmap", return_value=empty), \
                self.assertRaisesRegex(SourceError, "is not running$"):
            R3eSource().open()

    def test_in_the_menus_it_asks_for_a_session(self):
        self.assertIn("no session", self.check(num_cars=0))


class TestLitres(unittest.TestCase):
    def test_a_car_without_energy_plans_in_litres(self):
        # "DTM 2026" names no class the app knows to be fuel-only.
        est = Estimator()
        est.update(snapshot_from(shared(), NAMES))
        self.assertTrue(est._litres_only)


class TestTimePlusOneLap(unittest.TestCase):
    def car(self, slot, place, laps, player=False):
        return CarSnapshot(slot_id=slot, place_overall=place, laps_completed=laps,
                           is_player=player, lap_fraction_direct=0.5)

    def test_the_flag_waits_a_lap(self):
        est = Estimator()
        est.clock.verified = True
        patch = mock.patch.object(type(est.clock), "expired",
                                  new=property(lambda self: True))
        patch.start()
        self.addCleanup(patch.stop)

        def at(t, laps, extra):
            snap = Snapshot(session_elapsed=t, session_time_remaining=0.0,
                            laps_after_clock=extra, track_length=5000.0,
                            cars=[self.car(1, 1, laps), self.car(2, 2, 3, True)])
            est._watch_the_flag(snap)
            return est.flag_fallen

        self.assertFalse(at(100.0, 10, 1))
        self.assertFalse(at(110.0, 10, 1))
        self.assertFalse(at(200.0, 11, 1))      # the first crossing past zero
        self.assertTrue(at(300.0, 12, 1))       # and the lap after it

    def stretch(self, remaining, laps, extra=1, at_zero=None):
        e = Estimator()
        e._laps_at_zero = at_zero or {}
        est = SimpleNamespace(leader_pace=100.0, leader_fraction=0.25,
                              time_remaining=remaining)
        snap = Snapshot(session_time_remaining=remaining, laps_after_clock=extra)
        e._laps_after_clock(snap, est, self.car(1, 1, laps))
        return est.time_remaining

    def test_the_clock_the_maths_gets(self):
        self.assertEqual(self.stretch(300.0, 10, extra=0), 300.0)
        self.assertEqual(self.stretch(300.0, 10), 400.0)
        # At zero, not yet across: two crossings owed, the first 75 s away.
        self.assertAlmostEqual(self.stretch(0.0, 10, at_zero={1: 10}), 174.0)
        # Across once: the next one ends it.
        self.assertAlmostEqual(self.stretch(0.0, 11, at_zero={1: 10}), 74.0)


if __name__ == "__main__":
    unittest.main()
