"""What damage costs a lap, from your own laps, and what that says of a repair."""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from usd.app import Engine
from usd.config import Config
from usd.damage import DamageWatch
from usd.model import Snapshot
from usd.render import repair_tile
from usd.sources.sim import SimSource


def drive(before, since, repair=30.0, burns=(None, None)):
    """Laps of these times, a hit on the lap between them."""
    w, lap = DamageWatch(), 1
    w.update(1, 125.0, False, 0.0)
    for t in before:
        lap += 1
        w.update(lap, t, False, 0.0, burns[0])
    w.update(lap, before[-1], False, repair)        # hit
    lap += 1
    w.update(lap, 150.0, False, repair, burns[0])   # the lap of the hit
    for t in since:
        lap += 1
        w.update(lap, t, False, repair, burns[1])
    return w


USUAL = [110.0, 110.2, 109.9, 110.1, 110.0]


class TestTheLoss(unittest.TestCase):
    def test_the_lap_of_the_hit_is_neither(self):
        self.assertAlmostEqual(drive(USUAL, [112.0, 112.1, 111.9]).loss, 2.0, delta=0.06)

    def test_three_laps_either_side_or_nothing(self):
        self.assertIsNone(drive(USUAL, [112.0, 112.1]).loss)
        self.assertIsNone(drive(USUAL[:2], [112.0] * 4).loss)
        self.assertEqual(drive(USUAL, [112.0, 112.1]).judge(0.5), "")

    def test_a_spin_is_not_the_damage(self):
        self.assertAlmostEqual(
            drive(USUAL, [112.0, 135.0, 112.0, 112.0]).loss, 2.0, delta=0.06)

    def test_hit_again_counts_from_there(self):
        w = drive(USUAL, [110.0, 110.1, 110.0])
        self.assertEqual(w.judge(1.5), "no")
        w.update(11, 110.0, False, 60.0)
        self.assertIsNone(w.loss)
        self.assertEqual(w.judge(1.5), "")

    def test_a_stop_or_a_repair_starts_over(self):
        w = drive(USUAL, [112.0] * 4)
        w.update(20, 0.0, True, 30.0)
        self.assertIsNone(w.loss)
        w = drive(USUAL, [112.0] * 4)
        w.update(10, 112.0, False, 0.0)
        self.assertIsNone(w.loss)

    def test_a_missed_reading_changes_nothing(self):
        w = drive(USUAL, [112.0] * 4)
        w.update(10, 112.0, False, None)
        self.assertAlmostEqual(w.loss, 2.0, delta=0.06)


class TestTheCall(unittest.TestCase):
    def test_clear_of_the_break_even_either_way(self):
        w = drive(USUAL, [110.1, 110.2, 110.0])
        self.assertEqual(w.judge(1.5), "no")
        self.assertEqual(w.judge(math.inf), "no")
        self.assertEqual(drive(USUAL, [113.0, 113.1, 113.0]).judge(1.2), "yes")

    def test_too_close_to_tell(self):
        self.assertEqual(drive(USUAL, [111.2, 111.3, 111.1]).judge(1.2), "")
        self.assertEqual(drive([110, 112, 109, 111, 113], [112, 114, 110]).judge(1.2), "")

    def test_it_stands_until_the_loss_crosses_the_line(self):
        w = drive(USUAL, [110.1, 110.2, 110.0])
        w.judge(1.5)
        self.assertEqual(w.judge(0.2), "no")
        self.assertEqual(w.judge(0.02), "")

    def test_never_yes_for_an_extra_stop_or_a_long_repair(self):
        slow = [113.0, 113.1, 113.0]
        self.assertEqual(drive(USUAL, slow).judge(1.2, extra_stop=True), "")
        self.assertEqual(drive(USUAL, slow, repair=113.0).judge(1.2), "")
        # NOT WORTH IT is as good there.
        self.assertEqual(drive(USUAL, USUAL, repair=113.0).judge(4.0, True), "no")

    def test_slower_from_saving_fuel_is_not_the_damage(self):
        slow = [113.0, 113.1, 113.0]
        self.assertEqual(drive(USUAL, slow, burns=(3.1, 2.9)).judge(1.2), "")
        self.assertEqual(drive(USUAL, slow, burns=(3.1, 3.1)).judge(1.2), "yes")

    def test_the_words(self):
        def tile(verdict, choice="all"):
            return repair_tile(Snapshot(repair_seconds=30.0, repair_choice=choice),
                               1.2, verdict)[:2]
        self.assertEqual(tile("no"), ("+30s", "REPAIR NOT WORTH IT"))
        self.assertEqual(tile("yes"), ("+30s", "REPAIR LIKELY PAYS OFF"))
        self.assertEqual(tile(""), ("+30s", "REPAIR IF 1.2s A LAP SLOWER"))
        self.assertEqual(tile("yes", "none"), ("NO", "REPAIR  >  LIKELY PAYS OFF"))
        self.assertEqual(tile("no", "none"), ("NO", "REPAIR  >  CAR DAMAGED"))


class TestInTheApp(unittest.TestCase):
    def test_a_hit_that_costs_nothing_is_called(self):
        src = SimSource(duration=3 * 3600.0, speed=1.0, start_at=600.0,
                        fuel_ratio=0.84, player_energy=90.0)
        engine = Engine(Config(source="sim", log_races=False,
                               manual_energy_per_lap=7.4, manual_my_pace=232.0,
                               manual_leader_pace=208.0), source=src)
        watch = engine._damage
        for t in USUAL:
            watch.before.append((t, None))
        engine.poll()
        watch.repair = 30.0
        for t in USUAL[:3]:
            watch.since.append((t, None))
        real = src.read
        def hurt():
            snap = real()
            snap.repair_seconds, snap.repair_choice = 30.0, "all"
            return snap
        src.read = hurt
        engine.poll()
        r = engine.readout()
        self.assertTrue(r.ok, r.status)
        self.assertAlmostEqual(r.damage_loss, 0.0, delta=0.2)
        self.assertEqual(r.repair_verdict, "no")


if __name__ == "__main__":
    unittest.main()
