"""Tests for the REST source and for choosing between sources."""
import unittest
from unittest import mock

from usd.app import Engine, build_source
from usd.config import Config
from usd.model import CarSnapshot, Snapshot
from usd.sources.base import SourceError, TelemetrySource
from usd.sources.rest import LmuRestSource, PercentScale, find_key

STANDINGS = [
    {"slotID": 1, "position": 1, "driverName": "Fast Bloke", "carClass": "Hypercar",
     "lapsCompleted": 120, "timeIntoLap": 104.0, "lastLapTime": 208.0,
     "bestLapTime": 206.0, "inPits": False, "isPlayer": False,
     "virtualEnergy": 0.71},
    {"slotID": 9, "position": 12, "driverName": "Test Driver", "carClass": "LMGT3",
     "lapsCompleted": 109, "timeIntoLap": 116.0, "lastLapTime": 232.0,
     "bestLapTime": 230.0, "inPits": False, "isPlayer": True,
     "virtualEnergy": 0.264},
]
SESSION = {"currentET": 19000.0, "endET": 21600.0, "trackName": "Le Mans",
           "lapDistance": 13626.0, "session": "RACE", "fuelRatio": 0.84}


class FakeRest(LmuRestSource):
    """A REST source wired to canned payloads instead of a socket."""

    def __init__(self, standings=None, session=None, **kw):
        super().__init__(**kw)
        self._standings = STANDINGS if standings is None else standings
        self._session = SESSION if session is None else session

    def get(self, path):
        if path == "/":
            return {}
        if "standings" in path:
            return self._standings
        return self._session

    def open(self):
        self.standings_path = "/rest/watch/standings"
        self.session_path = "/rest/watch/sessionInfo"


class TestRestParsing(unittest.TestCase):
    def setUp(self):
        self.src = FakeRest()
        self.src.open()

    def test_reads_the_field_and_the_session(self):
        snap = self.src.read()
        self.assertEqual(len(snap.cars), 2)
        self.assertEqual(snap.player.driver, "Test Driver")
        self.assertEqual(snap.leader.driver, "Fast Bloke")
        self.assertAlmostEqual(snap.session_time_remaining, 2900.0)   # the latest green

    def test_virtual_energy_is_read_as_a_percentage(self):
        snap = self.src.read()
        self.assertAlmostEqual(snap.virtual_energy, 26.4, places=3)

    def test_litres_follow_from_the_ratio(self):
        snap = self.src.read()
        self.assertAlmostEqual(snap.fuel, 26.4 * 0.84, places=3)

    def test_time_into_the_lap_is_carried_through(self):
        # Not turned into a fraction here: the estimator divides it by the
        # car's median pace, which is the only denominator that does not
        # saturate. See TestLapFraction in tests/test_estimator.py.
        snap = self.src.read()
        self.assertAlmostEqual(snap.player.time_into_lap, 116.0, places=4)
        self.assertAlmostEqual(snap.leader.time_into_lap, 104.0, places=4)

    def test_the_fraction_here_is_distance_round_the_lap(self):
        snap = self.src.read()
        # Geometry, and it cannot saturate the way a time ratio does.
        expected = snap.player.lap_distance / snap.track_length
        self.assertAlmostEqual(snap.player.lap_fraction(snap.track_length),
                               expected, places=4)

    def test_it_still_manages_without_a_track_length(self):
        # Then, and only then, time over the last lap is better than nothing.
        src = FakeRest(session={"currentET": 100.0, "endET": 200.0})
        src.open()
        snap = src.read()
        self.assertEqual(snap.track_length, 0.0)
        self.assertAlmostEqual(snap.player.lap_fraction(0.0), 0.5, places=4)

    def test_works_with_no_track_length_at_all(self):
        src = FakeRest(session={"currentET": 100.0, "endET": 200.0})
        src.open()
        snap = src.read()
        self.assertEqual(snap.track_length, 0.0)
        self.assertTrue(snap.player.has_position(0.0))

    def test_field_names_are_matched_loosely(self):
        self.assertEqual(find_key({"Last Lap Time": 91.2}, ["lastLapTime"]), 91.2)
        self.assertEqual(find_key({"in_pits": True}, ["inPits"]), True)
        self.assertIsNone(find_key({"nope": 1}, ["inPits"]))


class TestRestValidation(unittest.TestCase):
    """Reachable is not the same as usable."""

    def test_a_good_build_validates(self):
        src = FakeRest()
        src.open()
        ok, problems = src.validate()
        self.assertTrue(ok, problems)

    def test_a_build_with_no_energy_or_fuel_is_rejected(self):
        rows = [dict(r) for r in STANDINGS]
        for r in rows:
            r.pop("virtualEnergy")
        src = FakeRest(standings=rows)
        src.open()
        ok, problems = src.validate()
        self.assertFalse(ok)
        self.assertTrue(any("virtual energy" in p for p in problems))

    def test_an_empty_grid_is_not_a_failure(self):
        # Sitting in the menus before a session is not the API's fault.
        src = FakeRest(standings=[])
        src.open()
        ok, problems = src.validate()
        self.assertTrue(ok, problems)

    def test_no_player_is_rejected(self):
        rows = [dict(STANDINGS[0])]
        src = FakeRest(standings=rows)
        src.open()
        ok, problems = src.validate()
        self.assertFalse(ok)


class TestPercentScale(unittest.TestCase):
    def test_a_fraction_build_scales_up(self):
        s = PercentScale()
        self.assertEqual([s(v) for v in (1.0, 0.624)], [100.0, 62.4])

    def test_a_percent_build_is_latched_by_a_value_above_one(self):
        s = PercentScale()
        self.assertEqual(s(100.0), 100.0)
        # 1.0 now means 1%, not a full tank - the difference that strands you.
        self.assertEqual(s(1.0), 1.0)

    def test_nonsense_is_rejected(self):
        s = PercentScale()
        self.assertIsNone(s(-1))
        self.assertIsNone(s(101))
        self.assertIsNone(s("x"))


# -- source selection -------------------------------------------------------

def car(player=False, place=1):
    return CarSnapshot(slot_id=1 if not player else 2, is_player=player,
                       place_overall=place, lap_fraction_direct=0.5,
                       last_lap_time=200.0, laps_completed=10)


class StubSource(TelemetrySource):
    def __init__(self, name, energy=None, fuel=0.0, cars=None):
        self.name = name
        self._energy = energy
        self._fuel = fuel
        self._cars = cars if cars is not None else [car(), car(player=True, place=2)]
        self.closed = False

    def read(self):
        return Snapshot(session_elapsed=100.0, session_time_remaining=1000.0,
                        track_length=13626.0, fuel=self._fuel,
                        virtual_energy=self._energy, cars=self._cars,
                        source=self.name)

    def close(self):
        self.closed = True

    def describe(self):
        return self.name


class TestSourcePreference(unittest.TestCase):
    def test_auto_tries_the_rest_api_first(self):
        from usd.app import AUTO_ORDER
        self.assertEqual(AUTO_ORDER[0], "rest")
        self.assertIn("sharedmem", AUTO_ORDER)

    def test_an_explicit_source_is_built_as_asked(self):
        cfg = Config(source="sim")
        self.assertEqual(build_source(cfg).name, "sim")
        with self.assertRaises(SourceError):
            build_source(cfg, "nonsense")

    def test_a_source_that_never_reports_energy_is_abandoned(self):
        cfg = Config(source="auto")
        eng = Engine(cfg, source=StubSource("rest"))
        eng._tried = ["rest"]
        swapped = StubSource("sharedmem", fuel=40.0)

        def fake_build(_cfg, which):
            return swapped
        import usd.app as app_mod
        original = app_mod.build_source
        app_mod.build_source = fake_build
        try:
            for _ in range(Engine.UNUSABLE_FRAMES_BEFORE_SWITCH + 2):
                eng.poll()
        finally:
            app_mod.build_source = original
        self.assertIs(eng.source, swapped)
        self.assertTrue(any("switched to" in w for w in eng.warnings))

    def test_a_working_source_is_kept(self):
        cfg = Config(source="auto")
        src = StubSource("rest", energy=42.0)
        eng = Engine(cfg, source=src)
        eng._tried = ["rest"]
        for _ in range(Engine.UNUSABLE_FRAMES_BEFORE_SWITCH + 5):
            eng.poll()
        self.assertIs(eng.source, src)

    def test_an_explicitly_chosen_source_is_never_swapped(self):
        cfg = Config(source="rest")
        src = StubSource("rest")
        eng = Engine(cfg, source=src)
        eng._tried = ["rest"]
        for _ in range(Engine.UNUSABLE_FRAMES_BEFORE_SWITCH + 5):
            eng.poll()
        self.assertIs(eng.source, src)

    def test_an_empty_grid_does_not_count_against_a_source(self):
        cfg = Config(source="auto")
        src = StubSource("rest", cars=[])
        eng = Engine(cfg, source=src)
        eng._tried = ["rest"]
        for _ in range(Engine.UNUSABLE_FRAMES_BEFORE_SWITCH + 5):
            eng.poll()
        self.assertIs(eng.source, src)


if __name__ == "__main__":
    unittest.main()


class TestReachability(unittest.TestCase):
    """A 404 means the server answered, not that it is absent."""

    def make(self, behaviour):
        class Probe(LmuRestSource):
            def get(self, path):
                return behaviour(path)
        return Probe()

    def test_a_404_at_the_root_still_counts_as_alive(self):
        import urllib.error

        def behaviour(path):
            raise urllib.error.HTTPError(path, 404, "Not Found", {}, None)
        alive, detail = self.make(behaviour).alive()
        self.assertTrue(alive)
        self.assertIn("404", detail)

    def test_the_404_response_is_released(self):
        """An HTTPError carries the open response; alive() must close it.

        urllib's error object is a file wrapper, so one left to the garbage
        collector holds the socket open and warns on the way out.
        """
        import io
        import urllib.error

        body = io.BytesIO(b"")

        def behaviour(path):
            raise urllib.error.HTTPError(path, 404, "Not Found", {}, body)
        self.make(behaviour).alive()
        self.assertTrue(body.closed)

    def test_a_refused_connection_is_not_alive(self):
        import urllib.error

        def behaviour(path):
            raise urllib.error.URLError("Connection refused")
        alive, _ = self.make(behaviour).alive()
        self.assertFalse(alive)

    def test_a_working_root_is_alive(self):
        alive, _ = self.make(lambda path: {}).alive()
        self.assertTrue(alive)

    def test_open_reports_a_dead_port_clearly(self):
        import urllib.error

        def behaviour(path):
            raise urllib.error.URLError("Connection refused")
        with self.assertRaises(SourceError) as ctx:
            self.make(behaviour).open()
        self.assertIn("is the game running", str(ctx.exception))


class TestFuelRatioFromApi(unittest.TestCase):
    """The ratio is set in the car, so read it from the car."""

    def test_finds_a_plain_key(self):
        from usd.sources.rest import FUEL_RATIO_KEYS, as_fuel_ratio, find_deep
        self.assertAlmostEqual(
            as_fuel_ratio(find_deep({"fuelRatio": 0.83}, FUEL_RATIO_KEYS)), 0.83)

    def test_finds_one_buried_in_a_garage_payload(self):
        from usd.sources.rest import FUEL_RATIO_KEYS, as_fuel_ratio, find_deep
        payload = {"screen": {"groups": [
            {"name": "TYRES", "settings": []},
            {"name": "FUEL", "settings": [
                {"name": "FUEL RATIO", "currentSetting": 3, "value": "0.83"},
            ]},
        ]}}
        self.assertAlmostEqual(
            as_fuel_ratio(find_deep(payload, FUEL_RATIO_KEYS)), 0.83)

    def test_accepts_litres_for_a_full_tank(self):
        from usd.sources.rest import as_fuel_ratio
        self.assertAlmostEqual(as_fuel_ratio(83), 0.83)
        self.assertAlmostEqual(as_fuel_ratio("83.0"), 0.83)

    def test_rejects_values_that_cannot_be_a_ratio(self):
        from usd.sources.rest import as_fuel_ratio
        for bad in (0, -1, "", "abc", 5.0, 1000, None):
            self.assertIsNone(as_fuel_ratio(bad), bad)

    def test_a_detected_ratio_reaches_the_snapshot(self):
        class WithGarage(FakeRest):
            def get(self, path):
                if "RepairAndRefuel" in path:
                    return {"fuelRatio": 0.84}
                return super().get(path)
        src = WithGarage()
        src.open()
        snap = src.read()
        self.assertAlmostEqual(snap.fuel_ratio, 0.84)
        self.assertAlmostEqual(snap.fuel, 26.4 * 0.84, places=3)

    def test_there_is_no_way_to_configure_a_ratio_on_the_source(self):
        import inspect
        params = inspect.signature(LmuRestSource.__init__).parameters
        self.assertNotIn("fuel_ratio", params)

    def test_a_ratio_changed_in_the_car_is_picked_up(self):
        class Changing(FakeRest):
            ratio = 0.84

            def get(self, path):
                if "RepairAndRefuel" in path:
                    return {"fuelRatio": self.ratio}
                if "standings" in path:
                    return self._standings
                return {"currentET": 19000.0, "endET": 21600.0}
        src = Changing()
        src.open()
        self.assertAlmostEqual(src.read().fuel_ratio, 0.84)
        src.ratio = 0.92                 # changed in the pit menu mid-race
        src._ratio_at = 0.0              # let it re-poll
        self.assertAlmostEqual(src.read().fuel_ratio, 0.92)

    def test_another_car_is_asked_for_its_ratio_at_once(self):
        class Garage(FakeRest):
            ratio = None

            def get(self, path):
                if "RepairAndRefuel" in path:
                    return {"fuelRatio": self.ratio} if self.ratio else {}
                return super().get(path)
        # Nothing but the garage page gives a ratio here.
        src = Garage(session={"currentET": 1.0, "endET": 2000.0})
        src.open()
        src.read()
        # A long run in a car without one: asked every two minutes by now.
        src._ratio_car, src._ratio_backoff = ("LMP2_ELMS", "another car"), 120.0
        src.ratio = 0.83
        self.assertAlmostEqual(src.read().fuel_ratio, 0.83)
        # And from one GT3 to the next: never the ratio of the car before.
        src._ratio_car, src.ratio = ("LMGT3", "another car"), None
        self.assertIsNone(src.read().fuel_ratio)

    def test_it_re_reads_far_more_often_while_in_the_pits(self):
        src = FakeRest()
        src.open()
        src._ratio_path = "/rest/garage/UIScreen/RepairAndRefuel"
        src._ratio_at = 1000.0
        # Five seconds later: too soon on track, due in the pits.
        src.refresh_fuel_ratio(1005.0, in_pits=False)
        self.assertEqual(src._ratio_at, 1000.0)
        src.refresh_fuel_ratio(1005.0, in_pits=True)
        self.assertEqual(src._ratio_at, 1005.0)

    def test_it_backs_off_when_no_endpoint_offers_a_ratio(self):
        import time as _t
        # A build that reports no ratio anywhere: stop asking so often.
        src = FakeRest(session={"currentET": 1.0, "endET": 2.0})
        src.open()
        src.read()
        first = src._ratio_backoff
        src._ratio_at = 0.0
        src.refresh_fuel_ratio(_t.monotonic())
        self.assertGreater(src._ratio_backoff, first)
        self.assertIsNone(src.detected_ratio)


class TestRatioWarnings(unittest.TestCase):
    """Anything doubtful about the ratio must be said, and said early."""

    def stub(self, ratio=0.84, capacity_ratio=None):
        class RatioStub(TelemetrySource):
            name = "stub"

            def read(_self):
                return Snapshot(
                    session_elapsed=100.0, session_time_remaining=1000.0,
                    track_length=13626.0, fuel=50.0 * ratio,
                    fuel_capacity=(capacity_ratio or ratio) * 100.0,
                    virtual_energy=50.0, fuel_ratio=ratio,
                    cars=[car(), car(player=True, place=2)], source="stub",
                )
        return RatioStub()

    def test_disagreeing_sources_are_reported_on_the_first_frame(self):
        eng = Engine(Config(source="sim", log_races=False),
                     source=self.stub(ratio=0.84, capacity_ratio=0.92))
        eng.poll()
        r = eng.readout()
        self.assertFalse(r.ok)              # nothing learnt yet
        self.assertTrue(any("two different fuel ratios" in w for w in r.warnings),
                        r.warnings)

    def test_no_warning_when_the_car_is_consistent(self):
        eng = Engine(Config(source="sim", log_races=False),
                     source=self.stub(ratio=0.84))
        eng.poll()
        self.assertFalse(any("fuel ratio" in w for w in eng.readout().warnings),
                         eng.readout().warnings)

    def test_an_unreadable_ratio_is_reported(self):
        class NoRatio(TelemetrySource):
            name = "stub"

            def read(_self):
                return Snapshot(
                    session_elapsed=100.0, session_time_remaining=1000.0,
                    track_length=13626.0, virtual_energy=50.0,
                    cars=[car(), car(player=True, place=2)], source="stub",
                )
        eng = Engine(Config(source="sim", log_races=False), source=NoRatio())
        eng.poll()
        r = eng.readout()
        self.assertTrue(any("not readable from the car" in w for w in r.warnings),
                        r.warnings)




# A pit menu page shaped like the rF2 garage screens: settings as a list of
# {"name": ..., "value": ...} items, one of them a repair choice.
PIT_MENU = {
    "fuelRatio": 0.99,
    "settings": [
        {"name": "FUEL", "value": 85},
        {"name": "DAMAGE", "value": "Repair all", "repairTime": 31.5},
        {"name": "TIRES", "value": "No change"},
    ],
    "car": {"dentSeverity": [0, 1, 0, 0, 2, 0, 0, 0]},
}


class TestDiscoverFindsRepairFields(unittest.TestCase):
    def test_repair_and_damage_fields_are_found_however_deep(self):
        from usd.sources.rest import find_repair_fields
        hits = dict((where, value) for where, value in find_repair_fields(PIT_MENU))
        self.assertIn("settings[1].repairTime", hits)
        self.assertEqual(hits["settings[1].repairTime"], 31.5)
        self.assertIn("car.dentSeverity", hits)
        # A menu item named for damage is listed whole, value and all.
        named = [v for w, v in hits.items() if "name='DAMAGE'" in w]
        self.assertEqual(named[0]["value"], "Repair all")
        # Fuel and tyres are not repairs.
        self.assertFalse(any("FUEL" in w or "TIRES" in w for w in hits))

    def discovered(self):
        class WithMenu(FakeRest):
            def get(self, path):
                if "RepairAndRefuel" in path:
                    return PIT_MENU
                return super().get(path)
        return WithMenu().discover()

    def test_discover_keeps_the_pit_menu_pages_whole(self):
        info = self.discovered()
        self.assertEqual(info["pit_menu"]["/rest/garage/UIScreen/RepairAndRefuel"],
                         PIT_MENU)
        self.assertTrue(any(where.endswith("repairTime")
                            for _, where, _ in info["repair_fields"]))

    def test_the_cli_prints_them_and_saves_a_timestamped_copy(self):
        import contextlib, io, os, tempfile
        from usd import __main__ as cli
        info = self.discovered()

        class Canned:
            def __init__(self, *a, **kw):
                pass

            def discover(self):
                return info

        with tempfile.TemporaryDirectory() as d, \
                mock.patch("usd.sources.rest.LmuRestSource", Canned):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                cli.main(["discover", "--source", "rest", "--dump", d,
                          "--config", os.path.join(d, "none.json")])
            text = out.getvalue()
            saved = [f for f in os.listdir(d) if f.startswith("pitmenu-")]
        self.assertIn("repair / damage fields", text)
        self.assertIn("repairTime = 31.5", text)
        # The pit menu comes before the long raw dump, not after it.
        self.assertLess(text.index("pit menu pages (full)"), text.index("raw payloads"))
        self.assertEqual(len(saved), 1)


def menu_row(name, choices, current):
    return {"name": name, "currentSetting": current,
            "settings": [{"text": t} for t in choices]}


TYRE_CHOICES = ["No Change", "New Medium", "Used Medium", "New Wet"]


class TestTyresInThePitMenu(unittest.TestCase):
    def count(self, rows):
        from usd.sources.rest import tyres_in_pit_menu
        return tyres_in_pit_menu(rows)

    def test_the_all_round_row_is_all_four_or_none(self):
        self.assertEqual(self.count([menu_row("TIRES:", TYRE_CHOICES, 0)]), 0)
        self.assertEqual(self.count([menu_row("TIRES:", TYRE_CHOICES, 1)]), 4)
        self.assertEqual(self.count([menu_row("TIRES:", TYRE_CHOICES, 3)]), 4)

    def test_corner_rows_count_each_tyre(self):
        rows = [menu_row("VIRTUAL ENERGY:", ["50%", "60%"], 1),
                menu_row("TIRES:", TYRE_CHOICES, 0),
                menu_row("FL TIRE:", TYRE_CHOICES, 1),
                menu_row("FR TIRE:", TYRE_CHOICES, 1),
                menu_row("RL TIRE:", TYRE_CHOICES, 0),
                menu_row("RR TIRE:", TYRE_CHOICES, 0)]
        self.assertEqual(self.count(rows), 2)

    def test_names_are_matched_however_written(self):
        self.assertEqual(self.count([menu_row("Tyres", TYRE_CHOICES, 1)]), 4)
        self.assertEqual(self.count([menu_row("fl tyre:", TYRE_CHOICES, 1),
                                     menu_row("rr tyre:", TYRE_CHOICES, 0)]), 1)

    def test_anything_that_is_not_a_readable_menu_is_none(self):
        # None, not 0: the tile says NOT READ, rather than that tyres stay on.
        for bad in (None, {}, "<HTTP 404>", [],
                    [menu_row("DAMAGE:", ["Do Not Repair"], 0)],
                    [{"name": "TIRES:", "currentSetting": 9,
                      "settings": [{"text": "No Change"}]}],
                    [{"name": "TIRES:", "currentSetting": True,
                      "settings": [{"text": "No Change"}, {"text": "New"}]}]):
            self.assertIsNone(self.count(bad), bad)


class TestThePitMenuIsReadNeverWritten(unittest.TestCase):
    def source(self, menu):
        class WithMenu(FakeRest):
            asked: list = []

            def get(self, path):
                self.asked.append(path)
                if "receivePitMenu" in path:
                    return menu
                return super().get(path)
        src = WithMenu()
        src.asked = []
        src.open()
        return src

    def test_the_tyres_reach_the_snapshot(self):
        src = self.source([menu_row("TIRES:", TYRE_CHOICES, 1)])
        self.assertEqual(src.read().pit_menu_tyres, 4)

    def test_the_write_endpoint_is_never_touched(self):
        src = self.source([menu_row("TIRES:", TYRE_CHOICES, 1)])
        src.read()
        src.discover()
        self.assertFalse(any("loadPitMenu" in p for p in src.asked), src.asked)

    def test_one_missed_answer_keeps_the_tyres_and_silence_drops_them(self):
        src = self.source([menu_row("TIRES:", TYRE_CHOICES, 1)])
        self.assertEqual(src.refresh_pit_menu(100.0), 4)
        real, src.get = src.get, lambda path: "<HTTP 500>"
        self.assertEqual(src.refresh_pit_menu(106.0), 4)
        self.assertIsNone(src.refresh_pit_menu(130.0))
        src.get = real
        self.assertEqual(src.refresh_pit_menu(200.0), 4)

    def test_an_unreadable_menu_is_asked_less_often(self):
        src = self.source("<HTTP 404>")
        self.assertIsNone(src.refresh_pit_menu(100.0))
        asked = len(src.asked)
        self.assertIsNone(src.refresh_pit_menu(104.0))   # inside the back-off
        self.assertEqual(len(src.asked), asked)
        self.assertIsNone(src.refresh_pit_menu(200.0))
        self.assertEqual(len(src.asked), asked + 1)
