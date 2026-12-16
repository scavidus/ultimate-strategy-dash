"""Getting back to the main source, and asking it at the right address
(the owner, 16 Dec 2026)."""
import time
import unittest
from types import SimpleNamespace as N
from unittest import mock

from lmufuel import app
from lmufuel.app import Engine
from lmufuel.config import Config
from lmufuel.sources.base import SourceError
from lmufuel.sources.rest import LmuRestSource


class Source:
    def __init__(self, name, playing=True):
        self.name, self.playing, self.closed = name, playing, False

    def open(self): ...

    def close(self):
        self.closed = True

    def describe(self):
        return self.name

    def read(self):
        return N(player=object() if self.playing else None)


class TestTheAddress(unittest.TestCase):
    def test_never_by_the_name_windows_waits_on(self):
        # "localhost" cost 1.5 s on every request: one refresh in six seconds.
        for base in ("http://localhost:6397", Config().rest_base, None):
            s = LmuRestSource(base) if base else LmuRestSource()
            self.assertEqual(s.base, "http://127.0.0.1:6397")

    def test_another_address_is_left_alone(self):
        self.assertEqual(LmuRestSource("http://10.0.0.5:6397/").base,
                         "http://10.0.0.5:6397")


class TestBackToTheMainSource(unittest.TestCase):
    def engine(self, main):
        """On the backup, the game still loading; `main` answers later."""
        backup = Source("sharedmem")

        def build(cfg, which):
            if which == "sharedmem":
                return backup
            if not self.loaded:
                raise SourceError("no session yet")
            return main
        self.loaded = False
        patcher = mock.patch.object(app, "build_source", build)
        patcher.start()
        self.addCleanup(patcher.stop)
        e = Engine(Config(log_races=False))
        e.connect()
        self.assertIs(e.source, backup)
        self.assertTrue(any("no session yet" in w for w in e.warnings))
        return e

    def look(self, e):
        e._retry_at = 0.0
        e._return_to_the_main_source()
        if e._retry:
            e._retry.join(2)
        e._return_to_the_main_source()

    def test_it_goes_back_and_the_message_goes(self):
        e = self.engine(Source("rest"))
        backup = e.source
        self.look(e)
        self.assertEqual(e.source.name, "sharedmem")
        self.loaded = True
        self.look(e)
        self.assertEqual(e.source.name, "rest")
        self.assertEqual(e.warnings, [])
        self.assertTrue(backup.closed)

    def test_not_before_it_has_your_car(self):
        main = Source("rest", playing=False)
        e = self.engine(main)
        self.loaded = True
        self.look(e)
        self.assertEqual(e.source.name, "sharedmem")
        self.assertTrue(main.closed)

    def test_not_to_one_given_up_on(self):
        e = self.engine(Source("rest"))
        self.loaded = True
        e._tried = ["rest", "sharedmem"]
        self.look(e)
        self.assertEqual(e.source.name, "sharedmem")

    def test_looking_does_not_hold_up_the_screen(self):
        main = Source("rest")
        main.open = lambda: time.sleep(0.3)
        e = self.engine(main)
        self.loaded = True
        t = time.monotonic()
        e._return_to_the_main_source()
        self.assertLess(time.monotonic() - t, 0.2)
        e._retry.join(2)


if __name__ == "__main__":
    unittest.main()
