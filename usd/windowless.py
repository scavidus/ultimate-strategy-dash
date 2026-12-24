"""Running without a terminal (the owner, 23 Dec 2026): `pythonw` has nowhere to
print, so a crash would be a dash that is simply not there. What would have
been printed goes to a file, and a failure to start says so in a box.
"""
from __future__ import annotations

import os
import sys
import traceback

from .config import default_config_path

MOST = 1_000_000        # characters: an error every tick must not fill the disk


def log_path() -> str:
    return os.path.join(os.path.dirname(default_config_path()), "app.log")


class LogFile:
    """Stands in for stdout and stderr. The file is made at the first word,
    so a run with nothing to say leaves none, and holds the last run only."""

    def __init__(self, path: str) -> None:
        self.path, self._left, self._file = path, MOST, None

    def write(self, text: str) -> int:
        if self._left > 0 and text:
            try:
                if self._file is None:
                    os.makedirs(os.path.dirname(self.path), exist_ok=True)
                    self._file = open(self.path, "w", encoding="utf-8")
                self._file.write(text[:self._left])
                self._file.flush()
            except OSError:
                self._left = 0          # nowhere to write: never a crash
            self._left -= len(text)
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def attach() -> bool:
    """Give the program somewhere to print when it has no terminal."""
    if sys.stderr is not None and sys.stdout is not None:
        return False
    log = LogFile(log_path())
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log
    return True


def say(text: str) -> None:
    """A plain message box."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Ultimate Strategy Dash",
                                         0x10 | 0x40000)    # error, on top
    except (AttributeError, OSError):
        pass


def guarded(run) -> int:
    """`run()`, with a crash written down and said on the screen."""
    if not attach():
        return run()
    try:
        return run()
    except Exception:
        traceback.print_exc()
        say(f"The dash stopped on an error:\n\n"
            f"{traceback.format_exc(limit=0).strip().splitlines()[-1]}\n\n"
            f"Details are in {log_path()}")
        return 1
