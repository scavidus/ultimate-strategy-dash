"""An LMP2's fuel comes in steps of 1/255 tank (Watkins Glen, 26 Dec 2026)."""
import math
import unittest

from usd.estimator import CoarseLevel, ConsumptionTracker
from usd.model import CarSnapshot

TANK = 75.0
STEP = TANK / 255


def drive(burns, start=70.0, tank=TANK, coarse=True, told=True, pits=(), polls=40):
    """A tracker after `burns`, one lap each, read `polls` times a lap."""
    t, level, seen = ConsumptionTracker(), start, []
    for lap, burn in enumerate(burns):
        for i in range(polls):
            at = i / polls
            real = level - burn * at
            read = math.ceil(real / STEP) * STEP if coarse else real
            t.update(CarSnapshot(slot_id=0, laps_completed=lap,
                                 in_pits=lap in pits),
                     read, *((tank, at) if told else ()))
            if i == 0:
                seen.append(t.per_lap)
        level -= burn
    return t, [s for s in seen if s]


class TestCoarseFuel(unittest.TestCase):
    def test_a_steady_burn_reads_steady(self):
        for burn in (2.40, 2.53, 2.61, 2.79):
            t, seen = drive([burn] * 16)
            self.assertIsNotNone(t.coarse.step)
            for value in seen[2:]:
                self.assertAlmostEqual(value, burn, delta=0.02 * burn)

    def test_as_it_was_the_steps_showed(self):
        """What it is for: without knowing of the steps it jumped by one."""
        _, before = drive([2.53] * 16, told=False)
        _, now = drive([2.53] * 16)
        self.assertGreater(max(before) - min(before), 0.1)
        self.assertLess(max(now[2:]) - min(now[2:]), 0.05)

    def test_one_lap_alone_is_better_than_a_step(self):
        t, _ = drive([2.53] * 12)
        self.assertLess(abs(t.last_burn - 2.53), STEP / 3)

    def test_the_hardest_laps_are_not_made_harder_by_the_steps(self):
        t, _ = drive([2.53] * 16)
        self.assertAlmostEqual(t.hardest, 2.53, delta=0.03)

    def test_saving_is_followed(self):
        t, _ = drive([2.53] * 8 + [2.38] * 7)
        self.assertAlmostEqual(t.per_lap, 2.38, delta=0.04)

    def test_a_slow_lap_behind_a_yellow_does_not_count(self):
        t, _ = drive([2.53] * 4 + [1.3] + [2.53] * 3)
        self.assertAlmostEqual(t.per_lap, 2.53, delta=0.04)

    def test_two_laps_far_apart_still_give_a_figure(self):
        t, _ = drive([2.53, 1.0, 4.0, 2.53])
        self.assertAlmostEqual(t.per_lap, 2.5, delta=STEP)

    def test_a_smooth_reading_is_left_alone(self):
        burns = [2.5, 2.7, 2.4, 2.6, 2.55, 2.45, 2.5]
        told, _ = drive(burns, coarse=False)
        plain, _ = drive(burns, coarse=False, told=False)
        self.assertIsNone(told.coarse.step)
        self.assertEqual(list(told.burns), list(plain.burns))
        self.assertEqual(told.per_lap, plain.per_lap)

    def test_an_unknown_tank_changes_nothing(self):
        t, _ = drive([2.53] * 8, tank=0.0)
        self.assertIsNone(t.coarse.step)

    def test_a_refuel_starts_the_steps_again(self):
        t = ConsumptionTracker()
        level = 30.0
        for lap in range(20):
            if lap == 9:
                level += 30.0
            for i in range(40):
                read = math.ceil((level - 2.53 * i / 40) / STEP) * STEP
                t.update(CarSnapshot(slot_id=0, laps_completed=lap,
                                     in_pits=lap == 9 and i < 8), read, TANK, i / 40)
            level -= 2.53
            for burn in t.burns:
                self.assertAlmostEqual(burn, 2.53, delta=STEP)
        self.assertAlmostEqual(t.per_lap, 2.53, delta=0.04)


class TestMisreadLap(unittest.TestCase):
    """One bad reading at the line must not stay the hardest laps of a race."""

    def hardest(self, readings):
        t = ConsumptionTracker()
        for lap, level in enumerate(readings):
            t.update(CarSnapshot(slot_id=0, laps_completed=lap), level, 100.0)
        return t.hardest

    def test_a_level_read_too_low_once(self):
        fuel = [96.0 - 3.5 * i for i in range(14)]
        fuel[7] -= 4.0
        self.assertAlmostEqual(self.hardest(fuel), 3.5, delta=0.05)

    def test_pushing_still_counts(self):
        fuel = [96.0 - 3.5 * i for i in range(7)]
        fuel += [fuel[-1] - 4.0 * i for i in range(1, 7)]
        self.assertAlmostEqual(self.hardest(fuel), 4.0, delta=0.01)

    def test_after_slow_laps_behind_a_yellow_too(self):
        fuel, level = [], 96.0
        for burn in [3.5] + [1.5] * 5 + [3.5] * 12:
            fuel.append(level)
            level -= burn
        self.assertAlmostEqual(self.hardest(fuel), 3.5, delta=0.01)


class TestBetweenTheSteps(unittest.TestCase):
    def test_the_level_goes_on_down_between_two_readings(self):
        """A reading is up to a step too high, near half of the reserve."""
        c = CoarseLevel()
        worst = 0.0
        for i in range(0, 1200):
            at = i / 100.0
            true = 70.0 - 2.53 * at
            read = math.ceil(true / STEP) * STEP
            c.see(read, 75.0, at)
            if at > 3:
                worst = max(worst, abs(c.between(read, at) - true))
        self.assertLess(worst, 0.1)

    def test_two_laps_read_as_the_first_one_do_not_stay(self):
        """3.18 L a lap stood for a class that burned 2.6 (26 Dec 2026)."""
        t = ConsumptionTracker()
        level = 100.0
        for n, burn in enumerate([0.0, 7.5] + [3.4] * 8):
            level -= burn
            t.update(CarSnapshot(slot_id=0, laps_completed=n), level)
        self.assertAlmostEqual(t.hardest, 3.4, delta=0.01)


if __name__ == "__main__":
    unittest.main()
