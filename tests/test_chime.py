"""The sound when the Save Target changes: once, for a change that stands."""
import io
import os
import sys
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from usd.chime import StepChime, tones
from usd.config import Config


class TestTheChime(unittest.TestCase):
    def setUp(self):
        self.played = []
        self.chime = StepChime(0.6, self.played.append)
        self.up, self.down = tones(True, 0.6), tones(False, 0.6)

    def run_steps(self, *steps, lap=3, start=0.0):
        """Each step on screen for 5 s, seen twice a second."""
        for n, step in enumerate(steps):
            for i in range(10):
                self.chime.see(step, lap, start + 5 * n + i / 2)

    def test_up_and_down_each_once(self):
        self.run_steps("+2", "+3", "NONE")
        self.assertEqual(self.played, [self.up, self.down])

    def test_the_first_is_no_change(self):
        self.run_steps("", "+3")
        self.assertEqual(self.played, [])

    def test_a_blink_is_no_change(self):
        for i, step in enumerate(("+2", "+3", "+3", "+2", "+3", "+2", "+2") * 4):
            self.chime.see(step, 3, i / 2)
        self.assertEqual(self.played, [])

    def test_a_change_over_the_pits_is_heard_afterwards(self):
        self.run_steps("+2", "", "+2")
        self.assertEqual(self.played, [])
        self.run_steps("", "NONE", start=20.0)
        self.assertEqual(self.played, [self.down])

    def test_another_race_starts_afresh(self):
        self.run_steps("+3", lap=30)
        self.run_steps("NONE", lap=0, start=10.0)
        self.assertEqual(self.played, [])

    def test_volume(self):
        quiet = StepChime(0.0, self.played.append)
        for i in range(20):
            quiet.see("+2" if i < 8 else "+3", 3, i / 2)
        self.assertEqual(self.played, [])
        self.assertGreater(Config().save_target_volume, 0.0)
        for volume in (0.6, 1.0, 9.0):
            with wave.open(io.BytesIO(tones(True, volume))) as fh:
                self.assertLess(fh.getnframes() / fh.getframerate(), 1.5)


if __name__ == "__main__":
    unittest.main()
