"""Where a window opened by the tests or by `shots.py` goes.

the owner, 15 Dec 2026: on the monitor above the racing screens (the AOC
Q27G2WG4), not over the game. Found rather than fixed: not the primary
display, which is the three racing screens, and not the smallest, which is
the dash itself. With no such monitor it opens where it always did.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def corner(inset: int = 0) -> str:
    """The "+x+y" of that monitor's corner, for Tk's `geometry`."""
    from lmufuel.ui import displays
    screens = displays()
    if len(screens) > 1:
        smallest = min(screens, key=lambda s: s[2] * s[3])
        # Windows puts the primary display at 0,0.
        spare = [s for s in screens if s != smallest and s[:2] != (0, 0)]
        if spare:
            x, y, _, _ = max(spare, key=lambda s: s[2] * s[3])
            return f"+{x + inset}+{y + inset}"
    return f"+{inset}+{inset}"


def open_there() -> None:
    """Make every Tk window made from now on start on that monitor - before
    it is first shown, so it never flashes up over the game."""
    import tkinter as tk
    if getattr(tk.Tk, "_opens_there", False):
        return
    plain, at = tk.Tk.__init__, corner(120)

    def init(self, *args, **kw):
        plain(self, *args, **kw)
        self.geometry(at)

    tk.Tk.__init__, tk.Tk._opens_there = init, True
