"""Started without a terminal (the owner, 23 Dec 2026): nothing may fail unseen."""
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

from lmufuel import windowless

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestWithoutATerminal(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = os.path.join(self.dir.name, "sub", "app.log")
        for patch in (mock.patch.object(windowless, "log_path",
                                        lambda: self.path),
                      mock.patch.object(windowless, "say")):
            started = patch.start()
            self.addCleanup(patch.stop)
        self.say = started

    def run_bare(self, run):
        """`guarded(run)` as pythonw runs it: with nowhere to print."""
        with mock.patch.object(sys, "stdout", None), \
                mock.patch.object(sys, "stderr", None):
            try:
                return windowless.guarded(run)
            finally:
                if sys.stderr is not None and sys.stderr._file:
                    sys.stderr._file.close()

    def text(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_a_crash_is_written_down_and_said(self):
        def crash():
            raise ValueError("no such lap")
        self.assertEqual(self.run_bare(crash), 1)
        self.assertIn("Traceback", self.text())
        self.assertIn("ValueError: no such lap", self.say.call_args[0][0])
        self.assertIn(self.path, self.say.call_args[0][0])

    def test_a_quiet_run_leaves_no_file(self):
        self.assertEqual(self.run_bare(lambda: 0), 0)
        self.assertFalse(os.path.exists(self.path))
        self.say.assert_not_called()

    def test_the_file_stops_growing(self):
        log = windowless.LogFile(self.path)
        with mock.patch.object(windowless, "MOST", 100):
            log = windowless.LogFile(self.path)
        for _ in range(50):
            log.write("ten chars.")
        log._file.close()
        self.assertEqual(len(self.text()), 100)

    def test_with_a_terminal_nothing_changes(self):
        out, err = sys.stdout, sys.stderr
        with self.assertRaises(ValueError):
            windowless.guarded(lambda: int("x"))
        self.assertIs(sys.stdout, out)
        self.assertIs(sys.stderr, err)
        self.say.assert_not_called()


class TestTheIcon(unittest.TestCase):
    def test_it_holds_every_size_windows_asks_for(self):
        with open(os.path.join(ROOT, "lmufuel", "dash.ico"), "rb") as f:
            data = f.read()
        _, kind, count = struct.unpack_from("<HHH", data)
        self.assertEqual(kind, 1)
        sizes, end = [], 0
        for i in range(count):
            w, _, _, _, _, _, length, at = struct.unpack_from(
                "<BBBBHHII", data, 6 + 16 * i)
            sizes.append(w or 256)
            end = max(end, at + length)
        self.assertEqual(sizes, [16, 24, 32, 48, 64, 256])
        self.assertEqual(end, len(data))


if __name__ == "__main__":
    unittest.main()
