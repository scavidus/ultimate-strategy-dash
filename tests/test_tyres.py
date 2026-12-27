"""New tyres at the next stop or not (27 Dec 2026)."""

import types
import unittest

from usd.app import Engine
from usd.config import Config
from usd.render import tyre_tile
from usd.sources.rest import parse_tyres_left
from usd.sources.sim import SimSource
from usd.tyres import HIGH, LOW, STEEP, TyreWatch, gain, judge, lost

GT3 = dict(lap=122.0, cost=18.0)


def call(worn, stints, rate=0.008, said="", worst=None, **kw):
    return judge(worn, worn + 0.03 if worst is None else worst, rate, stints,
                 **{**GT3, **kw}, said=said)


class TestTheCall(unittest.TestCase):
    def test_a_short_race_keeps_them(self):
        self.assertEqual(call(0.12, [14]), "keep")
        self.assertEqual(call(0.10, [14], 0.007, lap=101.0), "keep")

    def test_worn_with_an_hour_and_a_half_to_go_changes_them(self):
        self.assertEqual(call(0.40, [48]), "new")

    def test_nothing_when_it_is_close(self):
        self.assertEqual(call(0.40, [32]), "")

    def test_more_laps_or_more_wear_never_turns_it_back_to_keep(self):
        order = {"keep": 0, "": 1, "new": 2}
        for worn in (0.1, 0.2, 0.3, 0.4, 0.5):
            calls = [order[call(worn, [n])] for n in range(1, 50)
                     if worn + 0.03 + 0.008 * n < 0.75]
            self.assertEqual(calls, sorted(calls), worn)

    def test_a_later_stop_can_do_it_instead(self):
        # Fresh enough now, and another stop to come: change them there.
        self.assertEqual(call(0.22, [28] * 5), "keep")
        self.assertEqual(call(0.55, [28] * 5), "new")

    def test_never_keep_on_a_set_that_would_be_worn_out(self):
        self.assertEqual(call(0.60, [5]), "keep")
        self.assertEqual(call(0.60, [5], worst=0.74), "")

    def test_one_tyre_far_worse_is_for_you_to_judge(self):
        self.assertEqual(call(0.12, [14], worst=0.40), "")

    def test_once_said_it_stands_until_it_is_not_true(self):
        flips = [n for n in range(5, 60) if call(0.40, [n]) != "new"
                 and call(0.40, [n], said="new") == "new"]
        self.assertTrue(flips)
        self.assertNotEqual(call(0.40, [20], said="new"), "new")

    def test_nothing_to_go_by(self):
        self.assertEqual(call(0.2, []), "")
        self.assertEqual(call(0.2, [10], 0.0), "")
        self.assertEqual(call(0.2, [10], lap=0.0), "")

    def test_the_curves_only_rise(self):
        for c in (LOW, HIGH, STEEP):
            y = [lost(c, w / 100) for w in range(100)]
            self.assertEqual(y, sorted(y))
        self.assertGreater(gain(LOW, 0.5, 0.008, [40], 122.0, 18.0),
                           gain(LOW, 0.5, 0.008, [20], 122.0, 18.0))


class TestTheWatch(unittest.TestCase):
    def drive(self, w, laps, worn=0.0, rate=0.01, start=0, wet=False):
        for n in range(start, start + laps):
            for part in (0.0, 0.5):
                w.update(n, [1 - worn - rate * (n - start + part)] * 4, False, wet)
        return worn + rate * (laps - 0.5)

    def test_the_rate_is_measured_line_to_line(self):
        w = TyreWatch()
        self.drive(w, 3)
        self.assertIsNone(w.rate)
        self.drive(w, 8)
        self.assertAlmostEqual(w.rate, 0.01)

    def test_a_change_is_no_wear(self):
        w = TyreWatch()
        self.drive(w, 10)
        w.update(9, [0.9] * 4, True)
        w.update(10, [1.0] * 4, True)
        self.drive(w, 5, start=10)
        self.assertAlmostEqual(w.rate, 0.01)
        self.assertLess(max(w.worn), 0.06)

    def test_after_rain_silent_until_other_tyres_are_on(self):
        w = TyreWatch()
        self.drive(w, 10)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "keep")
        self.drive(w, 2, 0.1, start=10, wet=True)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "")
        self.drive(w, 6, 0.12, start=12)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "")
        self.drive(w, 6, 0.0, start=18)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "keep")

    def test_judged_once_a_lap(self):
        w = TyreWatch()
        self.drive(w, 10)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "keep")
        self.assertEqual(w.call([5], 90, 122.0, 18.0), "keep")
        self.drive(w, 1, 0.1, start=10)
        self.assertNotEqual(w.call([5], 90, 122.0, 18.0), "keep")

    def test_not_served_says_nothing(self):
        w = TyreWatch()
        self.drive(w, 10)
        w.update(10, None, False)
        self.assertEqual(w.call([5], 15, 122.0, 18.0), "")

    def test_no_stop_to_come_says_nothing(self):
        w = TyreWatch()
        self.drive(w, 10)
        self.assertEqual(w.call([], 15, 122.0, 18.0), "")


class TestThePage(unittest.TestCase):
    def test_the_tread_left(self):
        def page(v):
            return parse_tyres_left({"wearables": {"tires": v}})
        self.assertEqual(page([0.9, 0.91, 1, 0.93]), (0.9, 0.91, 1.0, 0.93))
        for bad in (None, [], [0.9] * 3, [90, 90, 90, 90], [0, 0, 0, 0],
                    ["a"] * 4, [True] * 4, [float("nan")] * 4):
            self.assertIsNone(page(bad), bad)
        for bad in (None, [], {}, {"wearables": None}):
            self.assertIsNone(parse_tyres_left(bad))


class TestTheTile(unittest.TestCase):
    def tile(self, count, advice, **kw):
        return tyre_tile(types.SimpleNamespace(**{**dict(
            tyres_from="menu", tyres=count > 0, tyre_count=count, pit_stop=False,
            tyre_text="13s config" if count else "", tyre_advice=advice), **kw}))

    def test_what_it_says(self):
        self.assertEqual(self.tile(0, ""), ("NO", "TYRE CHANGE", ""))
        self.assertEqual(self.tile(0, "keep"), ("NO", "NEW TYRES NEEDED", ""))
        self.assertEqual(self.tile(0, "new"), ("SET 4", "NEW TYRES LIKELY PAY OFF", "do"))
        self.assertEqual(self.tile(4, ""), ("+13s", "4 TYRES", "on"))
        self.assertEqual(self.tile(4, "keep"), ("+13s", "4 TYRES NOT WORTH IT", "do"))
        self.assertEqual(self.tile(4, "new"), ("+13s", "4 TYRES LIKELY PAY OFF", "on"))

    def test_two_tyres_unread_or_in_the_pits_is_plain(self):
        self.assertEqual(self.tile(2, "keep")[1], "2 TYRES")
        self.assertEqual(self.tile(0, "new", tyres_from="unread")[0], "--")
        self.assertEqual(self.tile(0, "new", pit_stop=True)[0], "NO")


class TestInTheApp(unittest.TestCase):
    def readout(self, worn, cls="LMGT3", hours=3, wear=True):
        src = SimSource(duration=hours * 3600.0, speed=1.0, start_at=600.0,
                        fuel_ratio=0.84, player_energy=90.0)
        engine = Engine(Config(source="sim", log_races=False,
                               manual_energy_per_lap=7.4, manual_my_pace=232.0,
                               manual_leader_pace=208.0), source=src)
        engine._tyres._rates.extend([0.012] * 4)
        real = src.read

        def read():
            snap = real()
            snap.tyres_left = (1.0 - worn,) * 4 if wear else None
            snap.player.car_class = cls
            return snap
        src.read = read
        engine.poll()
        r = engine.readout()
        self.assertTrue(r.ok, r.status)
        self.assertTrue(r.plan.strategy.stops_left)
        return r

    def test_from_the_game_to_the_readout(self):
        self.assertEqual(self.readout(0.02, hours=1.5).tyre_advice, "keep")
        self.assertEqual(self.readout(0.45).tyre_advice, "new")

    def test_not_where_it_was_not_measured(self):
        self.assertEqual(self.readout(0.02, cls="LMP3").tyre_advice, "")
        self.assertEqual(self.readout(0.02, wear=False).tyre_advice, "")


if __name__ == "__main__":
    unittest.main()
