"""The overlay window.

Built to be read in the fraction of a second you can spare on a straight.
Three questions get the big type, because they are what a race is decided
on: what to fill to at THIS stop (left), and - on the right - how many stops
are left, whether saving fuel takes one away, and what the LAST stop will
need. Everything else is a row of tiles, one line of advice, and a bar.
There is no small print: the details view (`d`) was removed on 14 Dec 2026,
when the window moved to the 1024x600 dash screen and the room it needed
went to bigger type. `run.bat --console` prints the same diagnostics.
"""
from __future__ import annotations

import colorsys
import math
import os
import re
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from typing import Optional

from . import __version__, update
from .app import FINISHED, Engine, Readout
from .chime import StepChime
from .config import Config
from .energy import stint_limit
from .model import ends_on_the_clock
from .startfuel import StartFuel
from .render import (Goal, advice, burn_to_spare,
                     extra_lap_aboard, extra_lap_shown, fill_percent,
                     fill_beside, fill_unit, fill_view, fuel_laps_text,
                     finish_view, start_lines, to_add,
                     goal_view, stint_laps, stop_now_is_safe,
                     lap_number, laps_likely_text, laps_text, limit_name,
                     flag_laps_text, odds_position, one_less_likely, ratio_advice,
                     repair_tile, risk_label, stint_words, to_run_text, tyre_tile,
                     with_laps, wrap_width)

# The size the layout was drawn at. Every font, gap and fixed dimension in
# here is a multiple of it, so any other window size is a scale factor rather
# than a second layout.
#
# 1280x720 is a quarter of a 2560x1440 monitor, which is where this runs. The
# layout was drawn portrait once, for an overlay sitting on top of the game,
# and reflowed into two columns when it got a screen of its own: a stack tall
# enough to read is the wrong shape for a 16:9 box, and stretching one to fit
# only buys white space.
BASE_W, BASE_H = 1280, 720

# How much of the screen the window takes, as a fraction of its AREA. Area,
# not edge length, because that is how a window reads on a desk: "half the
# size" means half the area, which is 1/sqrt(2) - not a half - on each edge.
# An eighth of a 2560x1440 monitor is 905x509.
DEFAULT_SCREEN_FRACTION = 0.125

# How far the layout shrinks. Measured, not chosen: below about 0.62 the
# chance cell is no longer tall enough for the number in it, because a font
# rounded down to whole points stops shrinking as fast as the box around it.
# 0.65 keeps clear of that. (The paddings scale, so nothing else runs out.)
MIN_SCALE = 0.65


def floor_size() -> tuple[int, int]:
    """The smallest window the layout is drawn in: BASE at MIN_SCALE."""
    return round(BASE_W * MIN_SCALE), round(BASE_H * MIN_SCALE)


def window_for_screen(screen_w: int, screen_h: int,
                      fraction: float = DEFAULT_SCREEN_FRACTION
                      ) -> tuple[int, int]:
    """A window covering `fraction` of the screen's area, in the screen's shape.

    The overlay has a monitor to itself, so it is sized from the display
    rather than pinned to a resolution. Never smaller than `floor_size`,
    however small the display claims to be.
    """
    edge = math.sqrt(max(fraction, 0.0))
    floor_w, floor_h = floor_size()
    return (max(floor_w, round(screen_w * edge)),
            max(floor_h, round(screen_h * edge)))


def fit_scale(w: int, h: int) -> float:
    """What to scale the layout by to fill a w x h window.

    The smaller of the two ratios against the size the layout was drawn at,
    so that BASE_W x BASE_H is exactly 1.0 and nothing about the original
    window changes. Scaling by the larger ratio would push the bottom of the
    layout past the bottom of the window; the spare room on the other axis is
    taken up by the frames that already stretch.

    It shrinks as well as grows - one design at one set of proportions, at
    whatever size it is given - but stops at MIN_SCALE, and `minsize` is then
    what keeps the window from going below what the layout needs.
    """
    return max(MIN_SCALE, min(w / BASE_W, h / BASE_H))


# On a display smaller than the layout was drawn for - the 1024x600 dash
# screen, at 0.8 - shrinking everything left captions at 9 pt, too small to
# read at a glance from the seat. Filling such a display, the text grows by
# 15%, no caption goes below 12 pt, and the gaps between cards give up the
# room for it. Measured at 1024x600: 521 of 600 px high, within the width. A
# fifth was tried and left 2 px. Labels were shortened to make the room
# (14 Dec 2026). Windows of any other size are drawn exactly as before.
SMALL_TEXT_BOOST = 1.15
SMALL_TEXT_FLOOR_PT = 12.0
SMALL_GAPS = 0.6


def text_boost(w: int, h: int, fullscreen: bool) -> tuple[float, float, float]:
    """(text factor, smallest point size, gap factor) for this window."""
    if fullscreen and fit_scale(w, h) < 1.0:
        return SMALL_TEXT_BOOST, SMALL_TEXT_FLOOR_PT, SMALL_GAPS
    return 1.0, 0.0, 1.0


def make_process_dpi_aware() -> bool:
    """Tell Windows this process draws in real pixels. True if it took.

    Without it a scaled display lays the window out in virtual pixels and
    then bitmap-stretches the result, which softens every glyph - the window
    is the right size and blurry. Must be called before the first Tk window
    exists, because the mode is fixed for the process at that point.

    Windows only, and a no-op everywhere else: this is developed on Linux.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = getattr(ctypes, "windll", None) and ctypes.windll.user32
    if user32 is not None:
        try:
            # Windows 10 1703+. Per-monitor v2 is the only mode that stays
            # crisp when the window sits on a display whose scaling differs
            # from the primary one - the usual case on a multi-monitor rig.
            per_monitor_v2 = ctypes.c_void_p(-4)
            if user32.SetProcessDpiAwarenessContext(per_monitor_v2):
                return True
        except (AttributeError, OSError):
            pass
    try:                                    # Windows 8.1+
        return ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0
    except (AttributeError, OSError):
        pass
    try:                                    # Vista+, system DPI only
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except (AttributeError, OSError):
        return False


def screen_size(at: Optional[tuple[int, int]] = None) -> tuple[int, int]:
    """One display's size in real pixels: the one holding `at`, else primary.

    Deliberately not Tk's `winfo_screenwidth`, which reports the whole
    virtual desktop - 7680x1440 across three 2560x1440 panels on the machine
    this runs on - so a quarter of it would span two monitors. Windows is
    asked about a single monitor instead, the one under the window's last
    saved position if there is one.

    Call after `make_process_dpi_aware`, or the answer is in virtual pixels.
    Falls back to the base size anywhere the question cannot be asked.
    """
    if sys.platform != "win32":
        return BASE_W, BASE_H
    import ctypes

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                    ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.argtypes = [POINT, ctypes.c_ulong]
        user32.MonitorFromPoint.restype = ctypes.c_void_p
        # DEFAULTTOPRIMARY (1) with no point, DEFAULTTONEAREST (2) with one:
        # a saved position can sit just off a monitor that has since moved.
        point = POINT(*at) if at else POINT(0, 0)
        monitor = user32.MonitorFromPoint(point, 2 if at else 1)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info)):
            return BASE_W, BASE_H
        box = info.rcMonitor
        return box.right - box.left, box.bottom - box.top
    except (AttributeError, OSError, ValueError):
        return BASE_W, BASE_H


def displays() -> list[tuple[int, int, int, int]]:
    """Every display as (x, y, w, h) in real pixels; [] where not Windows.

    NVIDIA Surround's three panels are one display here, as Windows sees
    them. Call after `make_process_dpi_aware`.
    """
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    found: list[tuple[int, int, int, int]] = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                  ctypes.POINTER(wintypes.RECT), ctypes.c_void_p)

    def each(_monitor, _hdc, rect, _data):
        r = rect.contents
        found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
        return 1

    try:
        ctypes.windll.user32.EnumDisplayMonitors(None, None, callback(each), None)
    except (AttributeError, OSError):
        return []
    return found


def fill_display(window, x: int, y: int, w: int, h: int,
                 topmost: bool = True) -> bool:
    """Make a shown Tk window borderless and exactly cover x,y,w,h. True if so.

    Not Tk's -fullscreen: on Windows that always fills the PRIMARY display,
    which on the owner's rig is the three racing screens - the first try covered
    them. Instead the title bar and frame come off the window's style and it
    is placed over the display, still a normal window: it keeps keyboard
    focus and its taskbar button, where an overrideredirect one would not.
    Windows only; False anywhere else and on any failure.
    """
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    try:
        user32 = ctypes.windll.user32
        user32.GetParent.restype = ctypes.c_void_p
        user32.GetWindowLongW.restype = ctypes.c_long
        hwnd = ctypes.c_void_p(user32.GetParent(ctypes.c_void_p(window.winfo_id())))
        gwl_style, ws_caption, ws_thickframe = -16, 0x00C00000, 0x00040000
        style = user32.GetWindowLongW(hwnd, gwl_style)
        user32.SetWindowLongW(hwnd, gwl_style, style & ~(ws_caption | ws_thickframe))
        # HWND_TOPMOST (-1), or just the top of the ordinary windows (0).
        after = ctypes.c_void_p(-1 if topmost else 0)
        frame_changed, show = 0x0020, 0x0040
        user32.SetWindowPos(hwnd, after, x, y, w, h, frame_changed | show)
        window.update()
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return (rect.left, rect.top, rect.right - rect.left,
                rect.bottom - rect.top) == (x, y, w, h)
    except (AttributeError, OSError, ValueError):
        return False


def choose_display(screens: list[tuple[int, int, int, int]], how: str
                   ) -> Optional[tuple[int, int, int, int]]:
    """The display to open on, or None to go where the window was left.

    "smallest" picks the smallest by area - the dash screen on the owner's rig,
    the one the overlay has to itself. Never with a single display: that
    is the only screen there is, and the overlay is not to take it over.
    """
    if how != "smallest" or len(screens) < 2:
        return None
    return min(screens, key=lambda s: (s[2] * s[3], s[0], s[1]))


def visible_spot(at: Optional[tuple[int, int]], w: int, h: int,
                 screens: list[tuple[int, int, int, int]]
                 ) -> Optional[tuple[int, int]]:
    """Where to open a w x h window so that it can be seen: where it was left
    if its title bar is still on a display, else the middle of the main one.
    Monitors get unplugged and moved, and a dash off every screen looks like
    one that did not start. None (anywhere) when the displays are unknown."""
    if not screens:
        return at
    if at is not None:
        # The middle of the title bar: what you would take it by.
        x, y = at[0] + w // 2, at[1] + 10
        if any(sx <= x < sx + sw and sy <= y < sy + sh
               for sx, sy, sw, sh in screens):
            return at
    # Windows puts the main display at 0,0.
    sx, sy, sw, sh = next((s for s in screens if s[:2] == (0, 0)), screens[0])
    return sx + max(0, (sw - w) // 2), sy + max(0, (sh - h) // 2)


# The Quiet look (the owner, 23 Dec 2026, chosen from three previews): no outlines,
# thin bars, softer colours. The goal, the fill and the four tiles are panels;
# the bars sit on the window itself.
BG = "#0b0f16"          # the window
PANEL = "#364a6d"       # the goal, the fill and the tiles
CELL = "#212d42"        # the burn, the lap and the Save Target, in the goal
# Still bright (the owner, 14 Dec 2026): on the cheap 1024x600 dash panel a muted
# grey or a dark tint simply disappears. Nothing may depend on PANEL showing.
FG = "#ffffff"          # numbers and prose
DIM = "#c9d5e3"         # captions
FAINT = DIM             # nothing is drawn too faint to read any more
ACCENT = "#ffd166"
GOOD = "#5ee6a0"
WARN = ACCENT
BAD = "#ff7070"
STRAT = "#6cc4ff"       # strategy: a stop that saving fuel can take away
LIT = "#d9a6ff"        # a figure in a line of words, and nothing else
ON_COLOUR = "#05080c"   # text on a solid coloured pill

# One meaning per colour, wherever it appears:
#   green  = safe         the SAFE load; the chance cell at 0%; a settled chip
#   yellow = risk exists  the RISKY load; the chance cell above 0%; HOLD
#   red    = danger       the tank cannot hold the safe load
#   blue   = strategy     a stop you can save by saving fuel
#   violet = a figure     in a line of words, about a lap count: the
#                         seconds under the bar, 27.4 IF EXTRA LAP (the owner,
#                         23 Dec 2026)
#   neutral               prose, and states with no lap count to judge
# Prose panels carry no colour of their own: the number is the signal, and a
# coloured panel beside a green number read as a contradiction.
SAFE = GOOD
RISKY = ACCENT
UP, DOWN = "\u25b2", "\u25bc"     # over and under the target burn

# The bars are thin lines in the same colours as the words, with the marker
# in white on top: nothing is written inside them.
ZONE_GOOD = GOOD
ZONE_BAD = BAD
ZONE_MID = ACCENT       # on the lap-count bar, between sure and an extra lap
ZONE_OFF = "#55667f"    # a line with nothing to say; the dividers

# The unit stands with the number, as big (the owner, 23 Dec 2026): 26.4 LAPS to
# flag, 9.9 LAPS of fuel left in car. L is litres, always; laps are in words.
FLAG_CAPTION = "TO FLAG"
STOP_NOW = "VE IF YOU STOP NOW"
FUEL_CAPTION = "OF FUEL LEFT IN CAR"           # or VE: whichever runs out first

_UNIT = re.compile(r"(?<=\d)[A-Za-z]+|\bx(?=\d)|\bs(?=/)")


# You on the timeline, on the way to the flag: a BMW M4 GT3 from the side
# (the owner, 23 Dec 2026). A row a pixel at the chequer's height on the dash
# screen. W body, G wheels and trim, a blank is the window behind it.
CAR = (
    "W                                                              ",
    "WWWWWWWWWWW             WWWWWWWWW                              ",
    "WWWWWWWWWWW          WWWWWWWWWWWWWWW                           ",
    "WWW    G            WWWWWWWWWWWWWWWWWW                         ",
    "WWW    G          WWWWWW   WW    WWWWWW                        ",
    "WWW    G         WWWW      WW      WWWWW                       ",
    "WWW    G        WWWW       WW        WWWW                      ",
    "       G      WWWW         WW         WWWW                     ",
    "       G     WWWW          WW          WWWW                    ",
    "       G   WWWWW           WW           WWWWWWWWW              ",
    "       GWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW      ",
    "   WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW    ",
    "   WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW  ",
    "   WWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWWW  ",
    "   WWWWWWW     WWWWWWWWWWWWWWWWWWWWWWWGGGWWWWWW     WWW    WWW ",
    "   WWWWW         WWWWWWWWWWWWWWWWWWWWWGGGWWWW         WWWWWW   ",
    "   WWWW           WWWWWWWWWWWWWWWWWWWWGGWWWW           WWWWW   ",
    "   WWW    GGGGG    WWWWWWWWWWWWWWWWWWGGGWWW    GGGGG    WWWW   ",
    "   WWW   GGGGGGG   WWWWWWWWWWWWWWWWWWGGGWWW   GGGGGGG   WWWW   ",
    "   WWW  GGG   GGG  WWWWWWWWWWWWWWWWWWGGGWWW  GGG   GGG  WWWW   ",
    "   WW  GGG     GGG  WWWWWWWWWWWWWWWWWWWWWW  GGG     GGG  WWW   ",
    "   WW  GG  GGG  GG  WWWWWWWWWWWWWWWWWWWWWW  GG  GGG  GG  WWW   ",
    "    WW GG  GGG  GG WWWWWWWWWWWWWWWWWWWWWWWW GG  GGG  GG WWWWWW ",
    "    WW GG  GGG  GG WWWWWWWWWWWWWWWWWWWWWWWW GG  GGG  GG WWWWWW ",
    "    WW GGG     GGG GGGGGGGGGGGGGGGGGGGGGGGG GGG     GGG GGGGGGG",
    "        GGG   GGG                            GGG   GGG         ",
    "         GGGGGGG                              GGGGGGG          ",
    "          GGGGG                                GGGGG           ",
)


# The cup on the finish screen, its left half: the right one is its mirror
# image. L the light on it, M the metal, D its dark side.
CUP = (
    "   DDDDDDDDDD",
    "   LLLLLLLLLL",
    "MMMMMMMMMMMMM",
    "MMMMMLLMMMMMM",
    "MM  MLLMMMMMM",
    "MM  MLLMMMMMM",
    "MM  MLLMMMMMM",
    "MM  MLLMMMMMM",
    " MM MMLLMMMMM",
    " MMMMMLLMMMMM",
    "  MMMMMLMMMMM",
    "     MMLLMMMM",
    "      MMLMMMM",
    "       MMMMMM",
    "        MMMMM",
    "         MMMM",
    "          DDD",
    "          MMM",
    "          MMM",
    "          MMM",
    "         MMMM",
    "        MMMMM",
    "      LLLLLLL",
    "      MMMMMMM",
    "     DDDDDDDD",
    "     DDDDDDDD",
)
# Gold, silver, bronze: the light, the metal, the dark side.
METALS = {1: ("#fff0b0", "#f4c430", "#b98a12"),
          2: ("#ffffff", "#c3ccd6", "#8792a0"),
          3: ("#f6c59b", "#cd8245", "#8f5423")}


# Drawn by tools/icon.py.
ICON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dash.ico")

# PUSH, HOLD and SAVE on the timeline: this stint, and the next.
STINT_COLOURS = {"push": (FG, DIM), "hold": (RISKY, RISKY), "save": (STRAT, STRAT)}
# What stands at the ends of the bar at the bottom.
# An en dash: the font has no minus sign (U+2212), and the one Windows puts in
# its place is wider than the plus, so the two ends were not alike.
BAR_NAMES = ("\u20131 LAP", "+1 LAP")


def caps(text: str) -> str:
    """One case for everything on screen: capitals.

    Captions, chips and calls were capitals and the rest was not, which
    read as two styles. Capitals win because they are what a glance at a
    fourth monitor picks out. Units are the exception - 29s is seconds and
    29S is not - so a unit written straight after a number keeps its case,
    as do the x of "x2" and the s of "s/%".
    """
    if not text:
        return text
    keep = {m.start(): m.group(0) for m in _UNIT.finditer(text)}
    out, i = [], 0
    while i < len(text):
        if i in keep:
            out.append(keep[i])
            i += len(keep[i])
        else:
            out.append(text[i].upper())
            i += 1
    return "".join(out)


class Label(tk.Label):
    """A tk.Label that writes in `caps`, however its text is set."""

    def __init__(self, master=None, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = caps(kw["text"])
        super().__init__(master, cnf or {}, **kw)

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            kw["text"] = caps(kw["text"])
        return super().configure(cnf, **kw)

    config = configure


class Canvas(tk.Canvas):
    """A tk.Canvas whose text items are written in `caps` too."""

    def create_text(self, *args, **kw):
        if "text" in kw:
            kw["text"] = caps(str(kw["text"]))
        return super().create_text(*args, **kw)


def blend(stops, f: float) -> str:
    """The colour at `f` (0..1) along `stops`, [(position, colour), ...].

    Round the colour wheel, not straight across it: green mixed with red is
    brown, and on the dash screen mud.
    """
    f = min(max(f, stops[0][0]), stops[-1][0])
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if f <= b:
            break
    t = (f - a) / (b - a)
    p, q = (colorsys.rgb_to_hsv(*(int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)))
            for col in (ca, cb))
    turn = (q[0] - p[0] + 0.5) % 1.0 - 0.5          # the short way: by yellow
    rgb = colorsys.hsv_to_rgb((p[0] + t * turn) % 1.0, p[1] + t * (q[1] - p[1]),
                              p[2] + t * (q[2] - p[2]))
    return "#" + "".join(f"{round(255 * v):02x}" for v in rgb)


def zone_bar(c, x0, y0, x1, y1, parts, **kw) -> None:
    """A bar in coloured zones. `parts` is [(x_end, colour), ...] left to
    right. Square ends: round ones were tried and came out stepped on the
    dash screen, like the corners (the owner, 14 Dec 2026)."""
    a = x0
    for i, (end, colour) in enumerate(parts):
        b = x1 if i == len(parts) - 1 else min(max(end, x0), x1)
        if b > a:
            c.create_rectangle(a, y0, b, y1, fill=colour, outline="", **kw)
        a = max(a, b)


# Setting the tyres an obligatory stop needs: how it stands, by colour.
TYRE_CALL = {"todo": WARN, "now": BAD, "set": SAFE}


class Box(tk.Frame):
    """A square-cornered panel. Round corners were tried (3.2.0 mock-ups) and
    taken out again: tkinter cannot smooth them, and on the dash screen they
    came out stepped (the owner, 14 Dec 2026). No edge either, since 7.0.0.
    """

    def __init__(self, master, fill=PANEL, **kw):
        super().__init__(master, bg=fill, highlightthickness=0, **kw)


def caps_top(f, mid: float) -> int:
    """Where a line of type starts (anchor "n") for its capitals and digits to
    have their middle on `mid`. A whole pixel, worked out here: left to Tk, the
    halves were rounded down and words stood a pixel low in their box."""
    return round(mid + Overlay._cap_height(f) / 2) - f.metrics("ascent")


class Pill(tk.Canvas):
    """A solid pill with dark text. Answers config/cget for text, bg and fg
    as the Label it replaces did; with no text it draws nothing.

    `quiet`: only the words, in the colour, for something that is always
    there. Red is solid all the same: it asks for something."""

    def __init__(self, master, text="", colour=DIM, font=None, under=PANEL,
                 quiet=False, **kw):
        super().__init__(master, bg=under, highlightthickness=0, bd=0,
                         width=1, height=1, **kw)
        self._quiet = quiet
        pad = 0 if quiet else max(2, round(font.metrics("linespace") * 0.1))
        # Padded from its own type, so the text never touches the ends
        # however the layout's gaps are scaled.
        line = font.metrics("linespace")
        self._font, self._padx, self._pady = font, round(line * 0.4), pad
        self._text, self._bg, self._fg = caps(text), colour, ON_COLOUR
        self._draw()

    def configure(self, cnf=None, **kw):
        changed = False
        for key in ("text", "bg", "fg", "font"):
            if key in kw:
                value = kw.pop(key)
                if key == "text":
                    value = caps(value)
                if getattr(self, "_" + key) != value:
                    setattr(self, "_" + key, value)
                    changed = True
        if changed:
            self._draw()
        if cnf or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key in ("text", "bg", "fg"):
            return getattr(self, "_" + key)
        return super().cget(key)

    def _draw(self) -> None:
        self.delete("all")
        h = self._font.metrics("linespace") + 2 * self._pady
        # As much over the capitals as under them, to the pixel.
        h += (h - Overlay._cap_height(self._font)) % 2
        if not self._text:
            super().configure(width=1, height=h)
            return
        w = self._font.measure(self._text) + 2 * self._padx
        y = caps_top(self._font, h / 2)
        if self._quiet and self._bg != BAD:
            super().configure(width=w, height=h)
            self.create_text(w / 2, y, text=self._text, font=self._font,
                             fill=self._bg, anchor="n")
            return
        super().configure(width=w, height=h)
        self.create_rectangle(0, 0, w, h, fill=self._bg, outline="")
        self.create_text(w / 2, y, text=self._text, font=self._font,
                         fill=self._fg, anchor="n")


class StepBox(Canvas):
    """The Save Target to set, in a box of its own (the owner, 26 Dec 2026),
    as wide as the column it stands in."""

    def __init__(self, master, name, number, small, width, pad):
        gap = pad           # as much round the words as between them
        self._fonts, self._said = (name, number, small), None
        self._between = round(0.6 * small.measure("0"))
        cap = Overlay._cap_height
        self._lines = pad + cap(name), pad + cap(name) + gap + cap(number)
        super().__init__(master, bg=CELL, highlightthickness=0, bd=0, width=width,
                         height=self._lines[1] + pad)

    def say(self, step: str, laps: str) -> None:
        if (step, laps) == self._said:
            return
        self._said = step, laps
        name, number, small = self._fonts
        self.delete("all")
        width = int(self["width"])

        def write(x, foot, text, font, colour):     # `foot`: its baseline
            self.create_text(x, foot + font.metrics("descent"), text=text,
                             font=font, fill=colour, anchor="sw")

        # A pixel back: a letter's own blank stands on its left.
        write((width - name.measure("SAVE TARGET")) // 2 - 1, self._lines[0],
              "SAVE TARGET", name, DIM)
        laps = caps(laps)
        x = (width - number.measure(step) - (self._between + small.measure(laps)
                                             if laps else 0)) / 2
        write(x, self._lines[1], step, number, FG if step == "NONE" else STRAT)
        write(x + number.measure(step) + self._between, self._lines[1], laps,
              small, FG)


class LapLine(Canvas):
    """"PIT LAP 12" or "FINISH LAP 27 OR 28", from one edge of its column to the
    other whatever the number: which lap it is small, as SAVE TARGET is, the
    number big (the owner, 26 Dec 2026). Answers config and cget as a Label."""

    def __init__(self, master, font, name, width, pad):
        super().__init__(master, bg=CELL, highlightthickness=0, bd=0,
                         width=width, height=2 * pad + Overlay._cap_height(font))
        self._font, self._text, self._fg, self._pad = font, "", FG, pad
        self._caption = name

    def configure(self, cnf=None, **kw):
        text, fg = caps(kw.pop("text", self._text)), kw.pop("fg", self._fg)
        if (text, fg) != (self._text, self._fg):
            self._text, self._fg = text, fg
            self._draw()
        if cnf or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        return {"text": self._text, "fg": self._fg}.get(key) or (
            "" if key == "text" else super().cget(key))

    def _draw(self) -> None:
        self.delete("all")
        f, small = self._font, self._caption
        at = next((i for i, c in enumerate(self._text) if c.isdigit()), 0)
        name, number = self._text[:at].strip(), self._text[at:]
        w, h = int(self["width"]), int(self["height"])
        room = w - 2 * self._pad - small.measure(name) - small.measure("0")
        wide = f.measure(number)
        if wide > room:                 # "27 OR 28": smaller, not wider
            f = self._small = f.copy()
            f.config(size=max(6, int(f.cget("size") * room / wide)))
        foot = round((h + Overlay._cap_height(f)) / 2)      # one baseline
        # A letter's own blank goes over the edge, so that the ink lines up.
        edge = self._pad - round(0.03 * Overlay._cap_height(f))
        self.create_text(self._pad - 1, foot + small.metrics("descent"), text=name,
                         font=small, fill=DIM, anchor="sw")
        self.create_text(w - edge - f.measure(number), foot + f.metrics("descent"),
                         text=number, font=f, fill=self._fg, anchor="sw")


class Caption(Canvas):
    """The words under a number, on one line. A Label but for one
    thing: `lit`, the figure in them that is drawn in LIT to stand out."""

    EDGE = 3        # what a Label keeps round its text, as the number has

    def __init__(self, master, text="", font=None, bg=PANEL, fg=DIM):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0, width=1,
                         height=font.metrics("linespace") + 2 * self.EDGE)
        self._font, self._fg, self._said = font, fg, None
        self.say(text)

    def say(self, text: str, lit: str = "") -> None:
        text = caps(text)
        if (text, lit) == self._said:
            return
        self._said = (text, lit)
        self.delete("all")
        x = self.EDGE
        before, figure, after = text.partition(lit) if lit else (text, "", "")
        for part, colour in ((before, self._fg), (figure, LIT), (after, self._fg)):
            if part:
                self.create_text(x, self.EDGE, text=part, anchor="nw", fill=colour,
                                 font=self._font)
                x += self._font.measure(part)
        super().configure(width=x + self.EDGE)

    def paint(self, bg: str, fg: str) -> None:
        if (bg, fg) == (self["bg"], self._fg):
            return
        super().configure(bg=bg)
        self._fg = fg
        said, self._said = self._said, None
        self.say(*said)

    def cget(self, key):
        if key in ("text", "font"):
            return self._said[0] if key == "text" else self._font
        return super().cget(key)


def pick_family(preferred: tuple[str, ...], fallback: str = "Segoe UI") -> str:
    """The first of these fonts Tk can find: Bahnschrift is Windows 10+."""
    try:
        have = set(tkfont.families())
    except tk.TclError:
        return fallback
    return next((f for f in preferred if f in have), fallback)


class Overlay(tk.Tk):
    def __init__(self, cfg: Config, stop_in: int = 1,
                 config_path: Optional[str] = None, autostart: bool = True,
                 fullscreen: bool = False) -> None:
        super().__init__()
        self.cfg = cfg
        # Filling a display of its own: set before anything is sized, since
        # the text grows for a small one (`text_boost`).
        self.fullscreen = fullscreen
        self.config_path = config_path
        self.engine = Engine(cfg)
        self.engine.laps_before_stop = stop_in
        self.chime = StepChime(cfg.save_target_volume)
        self._step_said = ""        # the Save Target on screen, as "+2"
        self.connected = False
        self._drag = (0, 0)

        self.title(f"Ultimate Strategy Dash {__version__}")
        try:
            self.iconbitmap(default=ICON)
        except tk.TclError:
            pass                    # not Windows: Tk's own icon will do
        self.configure(bg=BG)
        self.attributes("-topmost", cfg.always_on_top)
        try:
            self.attributes("-alpha", cfg.opacity)
        except tk.TclError:
            pass
        if cfg.window_x is not None and cfg.window_y is not None:
            self.geometry(f"+{cfg.window_x}+{cfg.window_y}")

        # The window size drives the type size: the layout is one design at
        # one set of proportions, grown to fit. `scale` stays a taste knob on
        # top of that. Unset size means the size it was drawn at, so tests and
        # a bare Overlay() behave exactly as they always did.
        self.win_w = cfg.window_w or BASE_W
        self.win_h = cfg.window_h or BASE_H
        self.ui_scale = cfg.scale * fit_scale(self.win_w, self.win_h)

        s = self.ui_scale
        # Numbers and labels in a DIN face, made for reading at a glance;
        # prose in the system face, made for reading sentences.
        num = pick_family(("Bahnschrift SemiBold", "Bahnschrift"))
        # Words in the regular cut, so the numbers stand out by weight and
        # not by a box round them.
        word = pick_family(("Bahnschrift",), fallback=num)
        txt = pick_family(("Segoe UI",))

        boost, floor_pt, self.gaps = text_boost(self.win_w, self.win_h,
                                                self.fullscreen)

        def font(family, size, bold=False):
            # The floor lifts the smallest captions, but never past 1.6x.
            pts = max(size * s * boost, min(floor_pt, size * s * 1.6))
            return tkfont.Font(family=family, size=max(6, int(pts)),
                               weight="bold" if bold and family == txt else "normal")

        # Six sizes, by role: the goal's number, its lap and its words, a
        # fill, a tile, a label, a caption. The biggest in the condensed cut,
        # so that "102.4 LAPS  LAP 812" still fits its panel.
        tall = pick_family(("Bahnschrift SemiBold Condensed",
                            "Bahnschrift Condensed"), fallback=num)
        self.f_goal = font(tall, 116)
        self.f_goal_narrow = font(tall, 92)   # 100 laps or more
        self.f_goal_text = font(tall, 84)     # PIT THIS LAP
        self.f_goal_lap = font(tall, 56)
        self.f_fill = font(tall, 116)         # as the goal's number
        self.f_step = font(tall, 46)          # the Save Target
        self.f_fill_narrow = font(tall, 88)   # two fills, one of them 100
        self.f_big = font(tall, 50)
        self.f_mid = font(num, 26)
        self.f_burn = font(num, 23)           # the gauge's two figures
        self.f_title = font(word, 24)
        self.f_note = font(word, 18)
        self.f_cap = font(word, 14)
        # The words under the bar: read at a glance, so as big as three of
        # them side by side allow (the owner, 23 Dec 2026).
        self.f_foot = font(num, 20)
        self.f_call = font(num, 26)
        self.f_mark = font(num, 21)           # "26.4 LAPS" on the bar's marker
        self.f_pill = font(num, 16)
        self.f_pin = font(num, 18)            # PIT in a pit pin
        if self._cap_height(self.f_pin) % 2:
            # Its box is an even number of pixels high: so is the word, or it
            # could not stand in the middle.
            self.f_pin.config(size=self.f_pin.cget("size") + 1)
        self.f_small = font(txt, 12)          # a warning: a sentence

        self._build()
        self._bind_keys()
        if autostart:
            self.after(50, self._start)

    # -- layout ------------------------------------------------------------

    def _pad(self, *values: int):
        """A padding, scaled like everything else in here.

        Fixed pixels would break the one rule this layout has: one design at
        one set of proportions. They also cost more the smaller the window
        gets - unscaled padding is what stopped the layout shrinking below
        about seven tenths, because the gaps stayed the size they were while
        the type around them did not. A non-zero gap never rounds to nothing.
        """
        gaps = getattr(self, "gaps", 1.0)
        out = tuple(max(1, round(v * self.ui_scale * gaps)) if v else 0 for v in values)
        return out[0] if len(out) == 1 else out

    def _card(self, parent, bg=PANEL) -> Box:
        """A panel: the goal, the fill, or the one that says WAITING."""
        return Box(parent, fill=bg)

    @staticmethod
    def _cap_height(f) -> int:
        """The height of a digit itself, without the line's blank."""
        return round(0.7 * f.metrics("linespace") / 1.2)

    @staticmethod
    def _digit_height(f) -> int:
        """A line of digits without most of the blank a line has above them."""
        line = f.metrics("linespace")
        return round(line - 0.75 * (f.metrics("ascent") - 0.7 * line / 1.2))

    @staticmethod
    def _base(big, small) -> int:
        """The bottom pad that sits `small` text on `big` text's baseline,
        packed beside it with anchor="s"."""
        return max(0, big.metrics("descent") - small.metrics("descent"))

    @classmethod
    def _top(cls, big, small) -> int:
        """The top pad that sits `small` text level with the top of `big`
        digits, packed beside them (a `_tight` label) with side="top"."""
        def blank(f, height):
            return height - f.metrics("descent") - cls._cap_height(f)
        return max(0, blank(big, cls._digit_height(big))
                   - blank(small, small.metrics("linespace")))

    def _row_pads(self) -> tuple[int, int]:
        """What the big numbers' row needs round it to look centred between a
        panel's title and its bottom line (the owner, 23 Dec 2026; the small gauge
        does not count): seen from the type itself, as every line has blanks of
        its own, and not equal ones."""
        big, title, note = self.f_goal, self.f_title, self.f_note
        over = (title.metrics("descent") + self._digit_height(big)
                - big.metrics("descent")
                - round(1.025 * self._cap_height(big)))     # as measured
        under = (big.metrics("descent") + note.metrics("ascent")
                 - self._cap_height(note) + 3)      # a Label's own edge
        return max(0, under - over), max(0, over - under)

    def _strut(self, row) -> None:
        """Keeps a row as high as the biggest numbers, whatever is in it, so
        smaller ones stand on the same line."""
        tk.Frame(row, bg=PANEL, width=1,
                 height=self._digit_height(self.f_goal)).pack(side="right")

    def _label(self, parent, text="", font=None, fg=FG, bg=PANEL, **kw):
        return Label(parent, text=text, font=font or self.f_small, fg=fg,
                        bg=bg, **kw)

    def _build(self) -> None:
        # With an image, however empty, Tk takes a label's height in pixels.
        self._no_image = tk.PhotoImage(master=self, width=1, height=1)
        self._build_header()
        # Only for things worth warning about, and empty when there is nothing
        # to say - a line that always shows something teaches you to stop
        # reading it. On the title row, which is always there: as a strip of
        # its own along the bottom it pushed every bar up whenever it came
        # (the owner, 23 Dec 2026).
        self.foot = tk.Frame(self.title_bar, bg=BG)
        self.lbl_status = Label(self.foot, text="", bg=BG, fg=WARN, pady=0,
                                font=self.f_small, anchor="w", justify="left")
        self.lbl_status.pack(fill="x")
        self._status_shown = False

        # Where you sit between a knife edge and a wasted lap, along the
        # bottom. Packed from the bottom so a tall header can never push it
        # off the window - the packer starves whichever widget comes last.
        self.canvas = Canvas(self, height=1, bg=BG,
                                highlightthickness=0)
        # What the bar says in words, in the middle under it: how sure the lap
        # count is. It was in the title bar, the whole screen away from the
        # bar that shows the same thing (the owner, 23 Dec 2026).
        self.lbl_risk = Pill(self.canvas, "", DIM, self.f_call, under=BG,
                             quiet=True)
        self.lbl_risk.place(relx=0.5, y=self._bar_foot(), anchor="center")
        self.canvas.config(height=self._bar_foot() + 1
                           + self.lbl_risk.winfo_reqheight() // 2)
        self._last_bar = None
        self.canvas.bind("<Configure>", lambda e: self._redraw_bar())

        # The race line, the two cards, the burn and the tile row. Packed last,
        # so it is handed what the fixed strips did not take rather than being
        # allowed to squeeze them. `uniform` makes the columns an actual three
        # to two: weights alone only divide what is left over.
        self.main = tk.Frame(self, bg=BG)
        self.main.columnconfigure(0, weight=3, uniform="main")
        self.main.columnconfigure(1, weight=2, uniform="main")
        # Spare height goes round the burn and the tiles, not into the two
        # panels: the lower half was crowded under half-empty panels (the owner,
        # 23 Dec 2026).
        # The timeline stands in the middle of its share and the tiles at the
        # top of theirs, so the gaps over, between and under them are alike.
        for row, share in ((1, 1), (2, 4), (3, 2)):
            self.main.rowconfigure(row, weight=share)
        self._strategy_args = None
        self._limit_name = "FUEL"
        self._build_goal_card()
        self._build_fill_card()
        self._build_stops_band()
        self._build_tiles()
        self._hold_rows()
        self._build_waiting()
        self._live = None
        self._show_live(False)

    def _hold_rows(self) -> None:
        """Give the panels and the tiles the height of the most they can hold,
        always. The spare height is shared out over what the rows ask for, so
        a smaller number or a one-line caption moved the bars under it (the owner,
        23 Dec 2026: the bars must not move with what stands round them)."""
        self.update_idletasks()
        gap = sum(self._pad(4, 4))
        self.main.rowconfigure(1, minsize=gap + max(
            self.goal_card.winfo_reqheight(), self.fill_card.winfo_reqheight()))
        self.main.rowconfigure(3, minsize=sum(self._pad(2, 2))
                               + self.tiles.winfo_reqheight())
        # They go on asking for the size they were built with. With the width
        # the tiles ask for following their captions, the edge between the
        # two panels came and went by a pixel.
        for box, hold in ((self.goal_card, self.goal_card.pack_propagate),
                          (self.fill_card, self.fill_card.pack_propagate),
                          (self.tiles, self.tiles.grid_propagate)):
            box.config(width=box.winfo_reqwidth(), height=box.winfo_reqheight())
            hold(False)

    def _show_live(self, live: bool) -> None:
        """The plan, or - while there is none - one card that says so.

        Nine "--" placeholders looked broken rather than waiting. The
        widgets behind are still set either way; they are only not shown.
        """
        if live == self._live:
            return
        self._live = live
        if live:
            self.wait_card.pack_forget()
            self.canvas.pack(fill="x", side="bottom",
                             padx=self._pad(16), pady=self._pad(1, 8))
            self.main.pack(fill="both", expand=True, padx=self._pad(8))
        else:
            for w in (self.main, self.canvas):
                w.pack_forget()
            self.wait_card.pack(fill="both", expand=True,
                                padx=self._pad(12), pady=self._pad(8))

    def _build_waiting(self) -> None:
        card = self._card(self)
        self.wait_card = card
        box = tk.Frame(card, bg=PANEL)
        box.pack(expand=True, padx=self._pad(16), pady=self._pad(12))
        self.lbl_wait = Label(box, text="WAITING", bg=PANEL, fg=FG,
                              font=self.f_goal_text)
        self.lbl_wait.pack()
        self.lbl_wait_for = Label(box, text="", bg=PANEL, fg=DIM,
                                  font=self.f_mid, justify="center",
                                  wraplength=wrap_width(self.win_w))
        self.lbl_wait_for.pack()
        self.wait_pills = tk.Frame(box, bg=PANEL)
        self.wait_pills.pack(pady=self._pad(10, 0))
        self._wait_missing = None
        # A newer version, along the bottom. Made before the finish screen, so
        # that and START WITH lie over it; placed, so it moves nothing.
        self.offer = tk.Frame(card, bg=PANEL)
        self.lbl_offer = Label(self.offer, text="", bg=PANEL, fg=FG,
                               font=self.f_note, justify="center",
                               wraplength=wrap_width(self.win_w))
        self.lbl_offer.pack()
        self.offer_pills = tk.Frame(self.offer, bg=PANEL)
        self.offer_pills.pack(pady=self._pad(6, 0))
        self.offer_yes = Pill(self.offer_pills, "download", SAFE, self.f_pill,
                              under=PANEL, cursor="hand2")
        self.offer_no = Pill(self.offer_pills, "not now", DIM, self.f_pill,
                             under=PANEL, cursor="hand2")
        for pill, act in ((self.offer_yes, self._take_offer),
                          (self.offer_no, self.offer.place_forget)):
            pill.pack(side="left", padx=self._pad(9))
            pill.bind("<Button-1>", lambda e, act=act: act())
        self._offered = ""
        # The finish screen, over all of it, once the flag has been taken.
        self.finish = tk.Canvas(card, bg=PANEL, highlightthickness=0, bd=0)
        self._finish_view = None
        self.finish.bind("<Configure>", lambda e: self._draw_finish())

    def watch_for_update(self, check) -> None:
        """Offer what `check` (update.Check) finds, once it has its answer."""
        if not check.done:
            self.after(500, lambda: self.watch_for_update(check))
        elif check.found:
            self._offer(check.found)

    def _offer(self, version: str) -> None:
        self._offered = version
        self.lbl_offer.config(text=f"version {version} is out, "
                                   f"you have {__version__}")
        self.offer.place(relx=0.5, rely=1.0, y=-self._pad(16), anchor="s")

    def _take_offer(self) -> None:
        """The browser downloads it; what is left to do is said here."""
        try:
            opened = webbrowser.open(update.download_url(self._offered))
        except (webbrowser.Error, OSError):
            opened = False
        self.lbl_offer.config(
            text="your browser is downloading it\nclose the dash, then copy "
                 "what is in the zip over its folder" if opened else
                 f"no browser opened. get it at github.com/{update.REPO}")
        self.offer_pills.pack_forget()

    def _set_finish(self, view) -> None:
        """Show the finish screen for `view`, or take it away (None)."""
        if view == self._finish_view:
            return
        self._finish_view = view
        # It is only laid over the waiting words, and a window that sizes
        # itself had just the height of those.
        self.wait_card.pack_propagate(view is None)
        if view is None:
            self.finish.place_forget()
            return
        self.wait_card.config(width=self.win_w - 2 * self._pad(12),
                              height=round(420 * self.ui_scale))
        self.finish.place(x=0, y=0, relwidth=1, relheight=1)
        self._draw_finish()

    def _cup(self, metal: int, unit: int) -> tk.PhotoImage:
        """The cup, `unit` pixels a square."""
        colour = dict(zip("LMD", METALS[metal]), **{" ": PANEL})
        cup = tk.PhotoImage(master=self, width=2 * len(CUP[0]) * unit,
                            height=len(CUP) * unit)
        cup.put(" ".join("{" + " ".join(
            colour[ch] for ch in row + row[::-1] for _ in range(unit)) + "}"
            for row in CUP for _ in range(unit)))
        return cup

    def _draw_finish(self) -> None:
        """A chequered band above and below; between them the cup for a place
        on the podium, your place, and what it is a place in. Drawn once, and
        again only when the place or the window changes."""
        view, c = self._finish_view, self.finish
        w, h = c.winfo_width(), c.winfo_height()
        if view is None or w <= 1 or h <= 1:
            return
        c.delete("all")
        if isinstance(view, StartFuel):
            self._draw_start(view, c, w, h)
            return
        # Whole squares, an odd number of them, so both ends look the same.
        sq = max(4, round(24 * self.ui_scale))
        n = w // sq
        n -= 1 - n % 2
        x0 = (w - n * sq) // 2
        for top in (x0, h - x0 - 2 * sq):
            for i in range(n):
                for j in range(2):
                    # The lower band is the upper one's mirror image.
                    if (i + (j if top == x0 else 1 - j)) % 2 == 0:
                        c.create_rectangle(
                            x0 + i * sq, top + j * sq, x0 + (i + 1) * sq,
                            top + (j + 1) * sq, fill=FG, outline="",
                            tags="chequer")
        big, small = self.f_goal, self.f_title
        room = h - 2 * (x0 + 2 * sq)
        top = 0
        if view.tiles:
            room = self._draw_result(view, c, x0, w - x0, x0 + 2 * sq, h - x0 - 2 * sq)
            top = x0 + 2 * sq
        parts = []                      # (height, draw at this y)
        if view.trophy:
            unit = max(1, int(0.44 * room / len(CUP)))
            self._cup_image = self._cup(view.trophy, unit)
            parts.append((self._cup_image.height(), lambda y: c.create_image(
                w // 2, y, image=self._cup_image, anchor="n", tags="cup")))

        def words(text, f, colour, tag):
            cap = self._cap_height(f)
            parts.append((cap, lambda y: c.create_text(
                w // 2, caps_top(f, y + cap / 2), text=caps(text), font=f,
                fill=colour, anchor="n", tags=tag)))

        colour = METALS[view.trophy][1] if view.trophy else FG
        words(view.place or "finished", big, colour, "place")
        words(view.line or "chequered flag", small, DIM, "line")
        gap = round(0.055 * room)
        tall = sum(p[0] for p in parts) + gap * (len(parts) - 1)
        y = top + ((room if top else h) - tall) // 2
        for height, draw in parts:
            draw(y)
            y += height + gap

    def _draw_result(self, view, c, left: int, right: int, top: int, bottom: int) -> int:
        """How the race went, over the lower band: four tiles as wide as it, and
        over them the one thing most worth knowing. Returns the height left."""
        # Not `_pad`: fullscreen on the small screen it is cut to 0.6 for a
        # layout that is full, and here there is room.
        gap, inset, edge, line = (round(n * self.ui_scale) for n in (14, 16, 17, 15))
        num, cap = self._cap_height(self.f_big), self._cap_height(self.f_cap)
        tall = 2 * edge + num + line + cap
        y1 = bottom - gap
        y0 = y1 - tall
        wide = (right - left - 3 * gap) / 4
        for i, (value, caption, close) in enumerate(view.tiles):
            x = round(left + i * (wide + gap))
            c.create_rectangle(x, y0, round(x + wide), y1, fill=BG, outline="",
                               tags=("tile", f"tile{i}"))
            y = y0 + edge
            c.create_text(x + inset, caps_top(self.f_big, y + num / 2),
                          text=caps(value), font=self.f_big, anchor="nw",
                          fill=WARN if close else FG, tags=("result", f"value{i}"))
            y += num + line
            c.create_text(x + inset, caps_top(self.f_cap, y + cap / 2),
                          text=caps(caption), font=self.f_cap, anchor="nw",
                          fill=DIM, tags=("result", f"caption{i}"))
        if view.note:
            high = self._cap_height(self.f_note)
            y0 -= round(1.3 * gap) + high
            c.create_text((left + right) // 2, caps_top(self.f_note, y0 + high / 2),
                          text=caps(view.note), font=self.f_note, anchor="n",
                          fill=WARN, tags=("result", "note"))
        return y0 - top

    def _draw_start(self, view, c, w: int, h: int) -> None:
        """What to start the race with, on the screen where you set it."""
        tones = {"plain": FG, "safe": SAFE, "risky": RISKY, "dim": DIM}
        rows = [("start with", self.f_title, FG, "title"),
                (str(view.litres), self.f_goal,
                 SAFE, "litres")]
        rows += [(text, self.f_title if tone != "dim" else self.f_note,
                  tones[tone], f"line{i}")
                 for i, (text, tone) in enumerate(start_lines(view))]
        gap = round(0.05 * h)
        caps_of = [self._cap_height(f) for _, f, _, _ in rows]
        y = (h - sum(caps_of) - gap * (len(rows) - 1)) // 2
        for (text, f, colour, tag), cap in zip(rows, caps_of):
            top = caps_top(f, y + cap / 2)
            c.create_text(w // 2, top, text=caps(text), font=f, fill=colour,
                          anchor="n", tags=tag)
            if tag == "litres":     # the number in the middle, its unit after it
                x = c.bbox(tag)[2] + self._pad(6)
                small = self.f_title
                c.create_text(x, caps_top(small, y + cap - self._cap_height(small) / 2),
                              text="L" if view.unit == "L" else "% VE", font=small,
                              fill=colour, anchor="nw", tags="unit")
            y += cap + gap

    def _set_waiting(self, status: str, finish=None) -> None:
        """WAITING, and for what: each thing still missing as a pill."""
        text = (status or "").strip()
        missing = ()
        self._set_finish(finish)
        self.lbl_wait.config(text="FINISHED" if text == FINISHED else "WAITING")
        if text == FINISHED:
            text = "chequered flag"
        if text.lower().startswith("waiting for "):
            missing = tuple(m.strip() for m in text[12:].split(",") if m.strip())
            text = "for the game to report"
        self.lbl_wait_for.config(text=text)
        if missing != self._wait_missing:
            self._wait_missing = missing
            for w in self.wait_pills.winfo_children():
                w.destroy()
            for m in missing:
                Pill(self.wait_pills, m, DIM, self.f_pill, under=PANEL).pack(
                    side="left", padx=self._pad(5))

    def _build_header(self) -> None:
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.title_bar = bar
        # No name of the app (the owner, 14 Dec 2026): on the dash screen it is
        # known what this is, and the pills get the corner. The window title
        # still carries the name and version.
        sim = cfg_source_is_sim(self.cfg)
        if sim:
            Pill(bar, "PRACTICE", BAD, self.f_pill, under=BG).pack(
                side="left", padx=self._pad(12, 4), pady=self._pad(6))
        close = self._label(bar, "✕", self.f_cap, DIM, bg=BG, cursor="hand2")
        close.pack(side="right", padx=self._pad(12))
        close.bind("<Button-1>", lambda e: self._quit())
        # The pit lane time actually in force, always on screen: it is worth
        # tens of seconds in the plan. Yellow when the track was not
        # recognised, because then the figure is a generic fallback.
        self.lbl_lane = self._label(bar, "", self.f_cap, DIM, bg=BG)
        self.lbl_lane.pack(side="right", padx=self._pad(10))
        bar.bind("<Button-1>", self._drag_start)
        bar.bind("<B1-Motion>", self._drag_move)

    def _build_stops_band(self) -> None:
        """The race from here to the flag, across the whole window, between
        the two panels and the tiles (the owner, 23 Dec 2026; the burn bar was
        there, and this was over the panels)."""
        card = self._card(self.main, bg=BG)
        card.grid(row=2, column=0, columnspan=2, sticky="ew",
                  padx=self._pad(4), pady=self._pad(4, 4))
        self.stops_band = card
        row = tk.Frame(card, bg=BG)
        # Its canvas exactly over the bar's at the bottom: they share their ends.
        row.pack(fill="x", padx=self._pad(16) - self._pad(8) - self._pad(4))
        # The pins sit ON the line, their lap numbers under it. The number's
        # height is measured, as the dash screen's type is bigger than its
        # scale.
        s = self.ui_scale
        self.pin_r = max(8, int(18 * s))
        self.line_y = self.pin_r + 2
        self.line_w = self._bar_sizes()[1]      # as thick as the bar below
        # To the foot of the digits: the blank a line has under them read as
        # more room under the timeline than over it (the owner, 23 Dec 2026).
        height = (self.line_y + self.pin_r + int(1 * s)
                  + self.f_mid.metrics("ascent") + 2)
        self.timeline = Canvas(row, height=height, width=1, bg=BG,
                               highlightthickness=0)
        self.timeline.pack(side="left", fill="x", expand=True)
        self.timeline.bind("<Configure>", lambda e: self._redraw_strategy())

    def _tight(self, parent, font, colour=FG):
        """A label without most of the blank a line has above its digits."""
        return self._label(parent, "", font, colour, anchor="s", pady=0, bd=0,
                           image=self._no_image, compound="center",
                           height=self._digit_height(font))

    def _build_goal_card(self) -> None:
        """How many laps to the stop and which lap that is, the biggest thing
        on the dash (the owner, 16 Dec 2026). With no stop left, to the flag."""
        card = self._card(self.main)
        card.grid(row=1, column=0, sticky="nsew",
                  padx=self._pad(4, 8), pady=self._pad(4, 4))
        card.grid_propagate(False)
        self.goal_card = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="both", expand=True, padx=self._pad(20, 20),
                  pady=self._pad(14, 8))
        self.lbl_goal = self._tight(body, self.f_title)
        self.lbl_goal.pack(side="top", anchor="w")
        self.lbl_goal_note = self._label(body, "", self.f_note, DIM, anchor="w")
        self.lbl_goal_note.pack(side="bottom", anchor="w")
        row = tk.Frame(body, bg=PANEL)
        row.pack(side="bottom", fill="x", expand=True, pady=self._row_pads())
        self._strut(row)
        self.lbl_goal_num = self._tight(row, self.f_goal)
        self.lbl_goal_num.pack(side="left", anchor="s")
        self.lbl_goal_unit = self._label(row, "", self.f_title, DIM, bd=0, pady=0)
        self.lbl_goal_unit.pack(
            side="left", anchor="s", padx=self._pad(8, 0),
            pady=(0, self._base(self.f_goal, self.f_title)))
        # The burn, the lap and the Save Target: one column on the right, one
        # width and colour (the owner, 26 Dec 2026). Placed, so that nothing moves
        # them and they move nothing: a title has to end before them. With no
        # Save Target the other two stand where they always do.
        wide, high = self._gauge_size()
        inside = self._cell_pad()
        self.gauge = Canvas(card, width=wide, height=high, bg=CELL,
                            highlightthickness=0)
        self.lbl_goal_lap = LapLine(card, self.f_goal_lap, self.f_note, wide,
                                    inside)
        self.step_box = StepBox(card, self.f_note, self.f_step, self.f_note,
                                wide, inside)
        edge, low = self._pad(20), self.step_box.winfo_reqheight()
        self._cells = {
            self.gauge: dict(relx=1.0, x=-edge, y=edge, anchor="ne"),
            # In the middle of what the other two leave.
            self.lbl_goal_lap: dict(relx=1.0, x=-edge, rely=0.5,
                                    y=(high - low) // 2, anchor="e"),
            self.step_box: dict(relx=1.0, x=-edge, rely=1.0, y=-edge, anchor="se")}

    def _show_cell(self, cell, on: bool) -> None:
        """A cell with nothing in it is not there."""
        if on != bool(cell.winfo_manager()):
            if on:
                cell.place(**self._cells[cell])
            else:
                cell.place_forget()

    def _set_goal(self, goal) -> None:
        colour = {"save": STRAT, "good": SAFE, "bad": BAD,
                  "wait": WARN}.get(goal.tone, FG)
        self.lbl_goal.config(text=goal.title, fg=colour)
        big = (self.f_goal_text if goal.text else self.f_goal_narrow
               if len(goal.number) > 4 else self.f_goal)
        self.lbl_goal_num.config(text=goal.text or goal.number, fg=colour,
                                 font=big, height=self._digit_height(big))
        # Smaller type keeps to the same line, which is the fill's too.
        self.lbl_goal_num.pack_configure(pady=(0, self._base(self.f_goal, big)))
        self.lbl_goal_unit.config(text=goal.unit)
        self.lbl_goal_lap.config(text=goal.lap, fg=colour)
        self.lbl_goal_note.config(text=goal.note)
        self._show_cell(self.lbl_goal_lap, bool(goal.lap))
        self._show_cell(self.step_box, bool(goal.step))
        self._step_said = goal.step
        if goal.step:
            self.step_box.say(goal.step, goal.step_laps)

    def _build_fill_card(self) -> None:
        """What to fill to at that stop, SAFE and RISKY side by side."""
        card = self._card(self.main)
        card.grid(row=1, column=1, sticky="nsew",
                  padx=self._pad(8, 4), pady=self._pad(4, 4))
        self.fill_card = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="both", expand=True, padx=self._pad(20, 8),
                  pady=self._pad(14, 8))
        self.lbl_context = self._tight(body, self.f_title)
        self.lbl_context.pack(side="top", anchor="w")
        # The ratio to set, beside the fill: both are set in the pit menu for
        # that stop (the owner, 23 Dec 2026; it was in the title bar).
        # On the panel, not in `body`, which would cut off its top.
        self.lbl_ratio = Pill(self.fill_card, "", FG, self.f_pill, under=PANEL)
        # Its middle on the middle of the title's capitals.
        f = self.f_title
        middle = (self._pad(14) + self.lbl_context.winfo_reqheight()
                  - f.metrics("descent") - self._cap_height(f) / 2)
        self.lbl_ratio.place(relx=1.0, x=-self._pad(20),
                             y=math.floor(middle - self.lbl_ratio.winfo_reqheight() / 2),
                             anchor="ne")
        cols = tk.Frame(body, bg=PANEL)
        cols.pack(side="bottom", fill="both", expand=True)

        def column(colour):
            """The number, its unit at its foot, the litres at its top (the owner,
            23 Dec 2026), both small beside it, and its name under it: on the lines of the goal's number and note."""
            col = tk.Frame(cols, bg=PANEL)
            names = tk.Frame(col, bg=PANEL)
            names.pack(side="bottom", anchor="w")
            tag = self._label(names, "", self.f_note, colour, anchor="w")
            tag.pack(side="left")
            laps = Caption(names, "", self.f_note)      # its figure is lit
            laps.pack(side="left")
            row = tk.Frame(col, bg=PANEL)
            row.pack(side="bottom", anchor="w", expand=True,
                     pady=self._row_pads())
            self._strut(row)
            num = self._tight(row, self.f_fill, colour)
            num.pack(side="left", anchor="s")
            units = tk.Frame(row, bg=PANEL)
            units.pack(side="left", fill="y", padx=self._pad(4, 0),
                       pady=(0, self._base(self.f_fill, self.f_note)))
            litres = self._label(units, "", self.f_note, DIM, anchor="w",
                                 bd=0, pady=0)
            litres.pack(side="top", anchor="w")
            unit = self._label(units, "%", self.f_note, colour, anchor="w",
                               bd=0, pady=0)
            unit.pack(side="bottom", anchor="w")
            return col, tag, laps, num, unit, litres

        (self.col_safe, self.lbl_tag, self.lbl_fill_laps, self.lbl_add,
         self.lbl_unit, self.lbl_litres) = column(SAFE)
        # What there is to add to one fill, beside its name. Two have no room.
        self.lbl_fill_note = self._label(self.lbl_tag.master, "", self.f_note,
                                         DIM, anchor="w")
        self.lbl_fill_note.pack(side="left")
        self.col_safe.pack(side="left", fill="both", expand=True)
        # Only when the odds of an extra lap are low enough to gamble on.
        (self.col_risky, self.lbl_tag_risky, self.lbl_laps_risky,
         self.lbl_add_risky, self.lbl_unit_risky, self.lbl_litres_risky) = column(RISKY)
        self._split_shown = False

    def _set_fill(self, fill, e, tyres: str = SAFE) -> None:
        unit = caps(fill.unit) or fill_unit(e)
        self.lbl_context.config(text=fill.title)
        ratio = self.lbl_ratio.cget("text")
        is_ratio = ratio.startswith("SET RATIO")
        if ratio and (self.lbl_context.winfo_reqwidth()
                      + self.lbl_ratio.winfo_reqwidth()
                      > 0.4 * self._window_width()
                      - self._pad(60 if is_ratio else 80)):
            if is_ratio:
                self.lbl_ratio.config(text=ratio.replace("SET ", ""))
            else:                               # "2 TYRES" says too little
                self.lbl_context.config(text=fill.title.replace("then ", ""))
        colour = tyres if fill.unit else {
            "risky": RISKY, "bad": BAD, "plain": FG}.get(fill.tone, SAFE)
        self.lbl_tag.config(text=fill.tag, fg=colour)
        for label, words, after in (
                (self.lbl_fill_laps, fill.laps, self.lbl_fill_note),
                (self.lbl_tag, fill.tag, self.lbl_fill_laps if fill.laps
                 else self.lbl_fill_note)):
            if words:
                label.pack(side="left", before=after)
            else:
                label.pack_forget()         # empty, it still pushed the note
        self.lbl_fill_laps.say(fill.laps, fill.laps.partition(" ")[0])
        self.lbl_add.config(text=fill_percent(fill.value), fg=colour)
        self.lbl_unit.config(fg=colour)
        split = fill.risky is not None
        texts = [fill_percent(x) for x in (fill.value, fill.risky)
                 if x is not None]
        big = (self.f_fill_narrow if split and max(map(len, texts)) > 2
               else self.f_fill)
        for num, u, litres, level in (
                (self.lbl_add, self.lbl_unit, self.lbl_litres, fill.value),
                (self.lbl_add_risky, self.lbl_unit_risky,
                 self.lbl_litres_risky, fill.risky)):
            num.config(font=big, height=self._digit_height(big))
            # On one line whatever the size: that of the goal's number.
            num.pack_configure(pady=(0, self._base(self.f_fill, big)))
            u.config(text=unit)
            litres.config(text="" if fill.unit else fill_beside(level, e))
            shorter = (self._digit_height(self.f_fill) - self._digit_height(big)
                       - self._base(self.f_fill, big))
            litres.pack_configure(
                pady=(shorter + self._top(big, self.f_note), 0))
        self._show_split(split)
        if split:
            # After the last stop it is what an extra lap needs: no risk with
            # that much aboard (the owner, 23 Dec 2026).
            tint = SAFE if fill.risky_tone == "safe" else RISKY
            for label in (self.lbl_tag_risky, self.lbl_add_risky,
                          self.lbl_unit_risky):
                label.config(fg=tint)
            self.lbl_tag_risky.config(text=fill.risky_tag)
            self.lbl_laps_risky.say(fill.risky_laps,
                                    fill.risky_laps.partition(" ")[0])
            self.lbl_add_risky.config(text=fill_percent(fill.risky))
        note = "" if split else fill.note
        self.lbl_fill_note.config(
            text=f" -  {note}" if (fill.tag or fill.laps) and note else note)
        # Left out rather than cut off: the console and the title row have it.
        beside = sum(l.winfo_reqwidth() for l, words in (
            (self.lbl_tag, fill.tag), (self.lbl_fill_laps, fill.laps),
            (self.lbl_fill_note, note)) if words)
        if fill.laps and note and beside > 0.4 * self._window_width() - self._pad(28):
            self.lbl_fill_note.config(text="")

    def _build_tiles(self) -> None:
        """Four things worth a glance, in a row under the timeline: the laps to
        the flag, the fill if you stopped now, and the tyres and the repair at
        the stop. All the same shape - a number with its caption beside it."""
        tiles = self.tiles = tk.Frame(self.main, bg=BG)
        tiles.grid(row=3, column=0, columnspan=2, sticky="new",
                   pady=self._pad(2, 2))
        for col in range(4):
            tiles.columnconfigure(col, weight=1, uniform="tile")
        # Always the full height: a third line of caption made them grow.
        tiles.rowconfigure(0, weight=1)
        self.tile_laps = self._tile(tiles, 0, FLAG_CAPTION)
        self.tile_stay = self._tile(tiles, 1, FUEL_CAPTION)
        self.tile_tyres = self._tile(tiles, 2, "TYRE CHANGE")
        self.tile_repair = self._tile(tiles, 3, "DAMAGE")

    def _tile(self, parent, col, caption):
        """The number with its unit, the caption on one line under it. It was
        beside it until the unit was a word as big as the number (the owner,
        23 Dec 2026): "826.4 LAPS" leaves nothing beside it."""
        # The panels' tint (the owner, 23 Dec 2026), and level with their edges:
        # the gaps shared out so that all four stay as wide.
        box = Box(parent, fill=PANEL)
        box.grid(row=0, column=col, sticky="nsew",
                 padx=self._pad(4 + 3 * col, 13 - 3 * col))
        inner = tk.Frame(box, bg=PANEL)
        # The blank a line of type has under its digits, above them too.
        inner.pack(side="left", padx=self._pad(10, 0),
                   pady=(int(16 * self.ui_scale), int(8 * self.ui_scale)))
        val = Label(inner, text="--", bg=PANEL, fg=FG, font=self.f_big,
                    anchor="s", image=self._no_image, compound="center",
                    height=self._digit_height(self.f_big))
        val.pack(side="top", anchor="w")
        cap = Caption(inner, caption, self.f_cap)
        cap.pack(side="top", anchor="w")
        return val, cap

    def _show_split(self, on: bool) -> None:
        """Show or hide the RISKY column."""
        if on == self._split_shown:
            return
        self._split_shown = on
        if on:
            self.col_risky.pack(side="left", fill="both", expand=True)
        else:
            self.col_risky.pack_forget()

    def _bind_keys(self) -> None:
        self.bind("<Key-plus>", lambda e: self._bump_stop(1))
        self.bind("<Key-equal>", lambda e: self._bump_stop(1))
        self.bind("<Key-minus>", lambda e: self._bump_stop(-1))
        self.bind("<Key-bracketright>", lambda e: self._bump_conf(0.02))
        self.bind("<Key-bracketleft>", lambda e: self._bump_conf(-0.02))
        self.bind("<Key-l>", lambda e: self._cycle_leader_stops())
        self.bind("<Key-q>", lambda e: self._quit())
        self.bind("<Escape>", lambda e: self._quit())
        self.protocol("WM_DELETE_WINDOW", self._quit)
        for widget in (self, self.lbl_add, self.lbl_goal_num):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

    def _drag_start(self, event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event) -> None:
        if getattr(self, "fullscreen", False):
            return          # it fills its display; there is nowhere to drag
        self.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _bump_stop(self, delta: int) -> None:
        self.engine.laps_before_stop = max(1, self.engine.laps_before_stop + delta)

    def _bump_conf(self, delta: float) -> None:
        self.cfg.confidence = min(0.99, max(0.50, self.cfg.confidence + delta))

    # What L steps through: auto (estimate, coin flip while unknown), then
    # the counts you might actually know, then back to auto.
    LEADER_STOP_CYCLE = (None, 0, 1, 2)

    def _cycle_leader_stops(self) -> None:
        """Pin the leader's remaining stops when you know better than the app.

        Not persisted: it is a fact about this race, and `leader_stops` in
        the file is deliberately left as the user wrote it.
        """
        cycle = self.LEADER_STOP_CYCLE
        current = self.cfg.leader_stops
        index = cycle.index(current) if current in cycle else 0
        self.cfg.leader_stops = cycle[(index + 1) % len(cycle)]

    def _quit(self) -> None:
        # Fullscreen, the position is the display's corner, not a place the
        # window was left: the windowed one is kept for "saved".
        if not getattr(self, "fullscreen", False):
            self.cfg.window_x, self.cfg.window_y = self.winfo_x(), self.winfo_y()
        try:
            # Only the window's own settings: never the source, which may be a
            # one-off command-line override such as --source sim.
            self.cfg.persist_ui_state(self.config_path)
        except OSError:
            pass
        self.engine.close()
        self.destroy()

    # -- loop --------------------------------------------------------------

    def _start(self) -> None:
        try:
            self.engine.connect()
            self.connected = True
        except Exception as exc:
            self._blank("no telemetry - is the game in a session?")
            self._set_status(str(exc))
            self.after(3000, self._start)      # keep trying; the game may start
            return
        self._tick()

    # Updates that may go wrong in a row before the figures are taken away.
    FAILS_BEFORE_BLANK = 4

    def _tick(self) -> None:
        interval = int(1000 / max(self.cfg.update_hz, 0.5))
        try:
            self.engine.poll()
            self._step_said = ""
            if self.engine.setting_up:
                self._render_setup(self.engine.start_fuel())
            else:
                r = self.engine.readout()
                self._render(r)
                if r.estimate is not None:
                    self.chime.see(self._step_said, r.estimate.my_laps_completed,
                                   time.monotonic())
            self._failed = 0
        except Exception as exc:
            # The game still answering, the figures of before it went wrong
            # would stand there as today's: after a few in a row they go.
            self._failed = getattr(self, "_failed", 0) + 1
            if self._failed >= self.FAILS_BEFORE_BLANK:
                self._blank(f"read error: {exc}")
            else:
                self._set_status(f"read error: {exc}")
        # Numbers from before the game went quiet must not pass for live.
        if (self.engine.silent_for > self.engine.SILENT_AFTER
                and not self.engine.setting_up):
            self._blank("no answer from the game")
        self.after(interval, self._tick)

    # -- painting ----------------------------------------------------------

    def _set_status(self, text: str) -> None:
        """Show `text` on the title row, or nothing when there is none."""
        text = (text or "").strip()
        if text and not self._status_shown:
            # Last on the title row: it gets what the rest of it leaves.
            self.foot.pack(side="left", fill="x", expand=True,
                           padx=self._pad(12, 0))
            self._status_shown = True
        elif not text and self._status_shown:
            self.foot.pack_forget()
            self._status_shown = False
        self.lbl_status.config(text=self._fit_line(text, self.lbl_status))

    def _fit_line(self, text: str, label) -> str:
        """`text` cut with an ellipsis to fit one line of `label`'s width.

        It is one line; on the dash screen a long warning ran off the
        right edge instead. Measured in the label's own (capitalised) font.
        """
        text = caps(text[:200])
        width = max(self.winfo_width(), self.win_w) - self._pad(90) - sum(
            w.winfo_reqwidth() for w in self.title_bar.winfo_children()
            if w is not self.foot)
        font = tkfont.Font(font=label.cget("font"))
        if font.measure(text) <= width:
            return text
        while text and font.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip(" -;,") + "…"

    def _set_tyres(self, r: Readout) -> None:
        """Whether the pit menu changes tyres at the stop, and what it adds.

        The same shape as the damage tile beside it: the seconds big, how
        many tyres as the caption (the owner, 15 Dec 2026). Bright when tyres are on, since that is the
        choice that makes the stop longer; dim when not. Stated either way -
        a choice only shown when it is on reads the same as one that was
        never made. Set in every state, waiting included.
        """
        call = getattr(r, "tyres_call", "")
        # Solid red when you are about to stop without them: the stop does not
        # count then, which is 90 s, or last (the owner, 23 Dec 2026).
        self._paint_tile(self.tile_tyres, BAD if call == "now" else "")
        if call == "now":
            self._set_tile(self.tile_tyres, str(r.tyres_owed),
                           "TYRES OR IT WON'T COUNT", ON_COLOUR)
        elif call:
            self._set_tile(self.tile_tyres, str(r.tyres_owed),
                           "TYRES SET" if call == "set" else "TYRES OBLIGATORY",
                           TYRE_CALL[call])
        else:
            value, caption, tone = tyre_tile(r)
            self._set_tile(self.tile_tyres, value, caption,
                           {"do": WARN, "on": FG}.get(tone, DIM))

    def _pill(self, label, text: str, colour: str) -> None:
        label.config(text=text, fg=ON_COLOUR if text else colour,
                     bg=colour if text else PANEL)

    def _set_ratio(self, e, plan=None, tyres: int = 0, call: str = "") -> None:
        """Only when there is something to do about it: the ratio to set at
        the next stop when the menu's is too low for fuel to outlast energy.
        The measured one is in the console."""
        raise_to = ratio_advice(plan, e) if e is not None and plan is not None else None
        if call:
            self._pill(self.lbl_ratio, f"{tyres} TYRES SET" if call == "set"
                       else f"SET {tyres} TYRES", TYRE_CALL[call])
            return
        self._pill(self.lbl_ratio, "" if raise_to is None else
                   f"SET RATIO {raise_to:.2f}", WARN)

    def _set_lane(self, r: Readout) -> None:
        """The lane time in force, in the title bar, whatever the state."""
        self._set_ratio(r.estimate, r.plan if r.ok else None,
                        getattr(r, "tyres_owed", 0), getattr(r, "tyres_call", ""))
        self._set_tyres(r)
        value, caption, damaged = repair_tile(
            r.snapshot, None if r.pit_stop else r.repair_pays,
            "" if r.pit_stop else r.repair_verdict)
        self._set_tile(self.tile_repair, value, caption, WARN if damaged else DIM)
        if not r.pit_lane_text:
            self.lbl_lane.config(text="")
            return
        self.lbl_lane.config(
            # The seconds only; where they came from is in the console.
            text=("pitlane " + r.pit_lane_text.split(" ")[0]) if r.pit_lane_known
            else ("pitlane " + r.pit_lane_text.split(" ")[0] + " - unknown track"),
            fg=DIM if r.pit_lane_known else WARN,
        )

    def _set_tile(self, tile, value: str, caption: str, colour: str = FG,
                  lit: str = "") -> None:
        val, cap = tile
        val.config(text=value, fg=colour)
        cap.say(caption.replace("  >  ", " - "), lit)

    @staticmethod
    def _paint_tile(tile, colour: str) -> None:
        """The whole tile in `colour`, or as the others are."""
        val, cap = tile
        cap.paint(colour or PANEL, ON_COLOUR if colour else DIM)
        for w in (val, val.master, val.master.master):
            if w["bg"] != (colour or PANEL):
                w.config(bg=colour or PANEL)

    @staticmethod
    def _with_unit(value: str, e) -> tuple[str, str]:
        """A level with its unit, as a tile shows it, and what is left of the
        unit to say beside it: 85% and VE, 63 L and nothing."""
        unit = fill_unit(e)
        if unit == "L":
            return f"{value} L", ""
        return f"{value}%", "OF TANK " if "TANK" in unit else "VE "

    def _blank(self, status: str, finish=None) -> None:
        """Nothing worth showing yet: dashes everywhere, and why."""
        self._show_split(False)
        self.lbl_context.config(text="")
        self.lbl_tag.config(text="")               # no plan, no fill to name
        self.lbl_add.config(text="--", fg=DIM)
        self.lbl_fill_note.config(text="")
        self.lbl_fill_laps.say("")
        self.lbl_litres.config(text="")
        self._pill(self.lbl_risk, "", DIM)
        self._set_waiting(status, finish)
        self._show_live(False)
        self._set_tile(self.tile_laps, "--", FLAG_CAPTION, DIM)
        self._set_tile(self.tile_stay, "--", STOP_NOW, DIM)
        self._set_strategy(None, None)
        self._last_bar = None
        self.canvas.delete("all")

    def _render_setup(self, start) -> None:
        """The race's setup screen: the fuel to start with, if it is known."""
        self._pill(self.lbl_ratio, "", DIM)
        self.lbl_lane.config(text="")
        self._blank("drive 4 laps in practice for a start fuel", start)
        self._set_status("")

    def _render(self, r: Readout) -> None:
        self._set_lane(r)
        if not r.ok or r.plan is None:
            self._blank(r.status, finish_view(
                r.estimate, r.snapshot is None
                or not ends_on_the_clock(r.snapshot.session_type), r.result)
                if r.status == FINISHED else None)
            # While waiting, the source is worth knowing; once live it is not.
            self._set_status(r.alert or (
                "" if r.status == FINISHED else r.source))
            return

        p, e = r.plan, r.estimate
        self._show_live(True)
        word, why = risk_label(p)

        tip = advice(p, e.fuel_ratio, r.split_threshold,
                     "L" if getattr(e, "limit_unit", "") == "L" else "%")
        # The pill and the LAPS TO FLAG tile both say how sure the lap count
        # is, so both take its colour - never the advice level's.
        count_colour = pill_colour(p)

        if p.or_laps:
            word = f"LAP {flag_laps_text(p, e)}"
        self._pill(self.lbl_risk, word, count_colour)
        unit = fill_unit(e)
        level = f"{r.pit_level:.0f} {unit}" if r.pit_stop else ""
        self._set_goal(goal_view(p, e, r.box_state if r.pit_stop else None,
                                 r.box_seconds, level))
        self._set_fill(fill_view(p, e, tip, r.pit_stop, r.split_threshold,
                                 r.tyres_owed or r.tyre_count), e,
                       TYRE_CALL.get(r.tyres_call, SAFE))
        self._set_strategy(p, e)

        # The count to expect, as on the bar's marker, with the other one
        # under it. It was the other way round, and 9.0 in big type beside
        # EXTRA LAP UNLIKELY read as a contradiction (the owner, 15 Dec 2026).
        caption, other = FLAG_CAPTION, ""
        if p.recommended_laps > p.laps_to_flag and p.distribution_available:
            # Covered without odds of one: it is the tyres or the repair not
            # being done, which brings you back out a lap sooner.
            why = "EXTRA LAP" if p.extra_lap_probability > 0 else "SHORT STOP"
            other = to_run_text(p)
            caption = f"{FLAG_CAPTION}, {other} IF {why}"
        if p.or_laps:
            other = laps_text(p, p.or_laps)
            caption = f"{FLAG_CAPTION} OR {other}"
        self._set_tile(self.tile_laps, with_laps(laps_likely_text(p)), caption,
                       count_colour, lit=other)
        self._set_stop_now(r, p, e)
        g = getattr(p, "strategy", None)
        if (g is not None and g.stops_left == 0 and not g.only_if_saving
                and not r.pit_stop):
            self._set_last_stint(p, e)

        self._draw_bar(p, e)
        # Warnings only: a clean run shows no strip at all.
        self._set_status(r.alert)

    def _set_last_stint(self, p, e) -> None:
        """No stop left: what is aboard, and what is left of it at the flag,
        for the laps (the goal has them) and the tyres (nobody fits any)."""
        show = "{:.1f}".format
        aboard, of = self._with_unit(show(p.fuel_now), e)
        self._set_tile(self.tile_laps, aboard,
                       of + ("NOW" if "TANK" in of else "IN THE TANK"), FG)
        extra = extra_lap_shown(p)
        # "VE" is said beside the first of them already.
        left, over = (self._with_unit(show(x), e)[0]
                      for x in (p.left_at_flag, p.left_if_extra))
        self._set_tile(
            self.tile_tyres, left,
            f"AT FLAG, {over} IF EXTRA LAP" if extra else
            "LEFT AT THE FLAG",
            BAD if p.left_at_flag < 0 else
            RISKY if extra and p.left_if_extra < 0 else SAFE,
            lit=over if extra else "")

    def _set_stop_now(self, r: Readout, p, e) -> None:
        """What a stop made right now would take, for when something happens.
        With no stop left to make, what is in the tank instead."""
        g = getattr(p, "strategy", None)
        # In the pits the number is held from the way in, so its name is too:
        # the hose can change which of the two is short.
        if not r.pit_stop:
            self._limit_name = limit_name(e)
        if g is not None and g.stops_left == 0 and not g.only_if_saving:
            self._set_tile(self.tile_stay, with_laps(fuel_laps_text(p)),
                           FUEL_CAPTION.replace("FUEL", self._limit_name),
                           fuel_colour(p, r.pit_stop))
            return
        value = g.flat_fill[0] if g is not None and g.flat_fill else p.fill_to
        when = ("if you stop now" if p.laps_before_stop <= 1 else
                f"if you stop lap {lap_number(e, p.laps_before_stop)}")
        level, of = self._with_unit(fill_percent(
            to_add(p, e, value, p.laps_before_stop)), e)
        if getattr(e, "menu_adds", False):
            level = f"+{level}"                 # to add, not to fill to
        if stop_now_is_safe(p, e) and "TANK" not in of:     # that has no room
            when += " (safe)"
        if g is not None and g.owed is not None and g.owed[0] > 1:
            when = "stop now is too early"      # it would not count
        self._set_tile(self.tile_stay, level, of + when, FG)

    # -- the timeline and the burn ---------------------------------------

    def _set_strategy(self, p, e) -> None:
        g = getattr(p, "strategy", None) if p is not None else None
        self._strategy_args = (p, e) if g is not None else None
        if g is None:
            self._set_goal(Goal(""))
            self.timeline.delete("all")
            self.gauge.delete("all")
            self._show_cell(self.gauge, False)
            return
        self._redraw_strategy()

    def _redraw_strategy(self) -> None:
        if self._strategy_args is None:
            return
        p, e = self._strategy_args
        self._draw_timeline(p, e)
        self._draw_gauge(p.strategy, e)

    @staticmethod
    def _burn_colour(mode: str, delta: float, target: float) -> str:
        """Under the target is good news; over it is as bad as the target
        is binding: a stop lost (save), a stop added (hold), the flag not
        reached (free: the last stint's limit), fuel at the stop (plan)."""
        if delta <= 0.005 * target:
            return GOOD
        return {"save": BAD, "hold": BAD, "free": BAD, "plan": RISKY, "aim": RISKY}.get(mode, FG)

    def _car(self, h: int) -> tk.PhotoImage:
        """The car, `h` pixels high, made once per size."""
        car = getattr(self, "_car_image", None)
        if car is None or car.height() != h:
            rows, cols = len(CAR), len(CAR[0])
            w = round(h * cols / rows)
            colour = {"W": FG, "G": DIM, " ": BG}
            car = tk.PhotoImage(master=self, width=w, height=h)
            car.put(" ".join("{" + " ".join(
                colour[CAR[y * rows // h][x * cols // w]] for x in range(w)) + "}"
                for y in range(h)))
            self._car_image = car
        return car

    def _draw_timeline(self, p, e) -> None:
        """Now on the left, the flag on the right, a pin for every stop."""
        g = p.strategy
        c = self.timeline
        c.delete("all")
        w = c.winfo_width()
        if w <= 1:
            w = int(self.stops_band.winfo_width() * 0.95) or 600
        s = self.ui_scale
        frac = float(getattr(e, "my_fraction", 0.0) or 0.0)
        flag = max(g.flag_laps - frac, 0.5)

        # The car on the left and the chequer on the right are each other's
        # mirror image: as far from the line, and as far from the window's edge
        # (the owner, 23 Dec 2026).
        flag_text = (flag_laps_text(p, e) if getattr(p, "or_laps", 0)
                     else str(lap_number(e, g.flag_laps)))
        # The same ends as the bar at the bottom (the owner, 23 Dec 2026); the car
        # and the chequer fill what is left, 9 squares by 4 each.
        x0 = self._bar_end()
        x1 = w - x0
        gap = int(10 * s)
        sq = max(3, min(int(9 * s), (x0 - gap - 2) // 9))
        car = self._car(4 * sq)
        car_x, flag_mid = x0 - gap - 4.5 * sq, x1 + gap + 4.5 * sq

        def x_at(dist: float) -> float:
            return x0 + (x1 - x0) * min(max(dist / flag, 0.0), 1.0)

        # A whole pin fits above and below the line, inside the canvas.
        mid, bar, r = self.line_y, self.line_w, self.pin_r
        under = mid + r + int(1 * s)
        c.create_line(x0, mid, x1, mid, fill=ZONE_OFF, width=bar)
        # How far the fuel aboard goes: to the flag (green), or to a stop.
        reach = (1.0 - frac) + max(getattr(p, "laps_can_stay_out", 0.0), 0.0)
        window = g.window
        if window is not None:
            # The bit of a lap left over after the last lap to stop on is no
            # use to anyone, and grey past the green read as more window.
            reach = min(reach, window[1] - frac)
        c.create_line(x0, mid, x_at(reach), mid, width=bar,
                      fill=GOOD if reach >= flag else DIM)
        if window is not None:
            # The next pit window, green: stop on any of these laps and it
            # costs no stop more. From the START of its first lap, so NOW
            # runs into the green as the window opens.
            opens = x_at(window[0] - 1 - frac)
            c.create_line(opens, mid, x_at(window[1] - frac), mid, width=bar,
                          fill=SAFE, tags="window")
        c.create_image(x0 - gap, mid, image=car, anchor="e", tags="start")
        stops = list(g.stop_laps)
        fx, fy = x1 + gap, mid - 2 * sq
        # In a long race the pins run into each other (23 stops in 24 hours):
        # then only the next and the last keep their head and lap number, and
        # the stops between are ticks on the line.
        # Half a pin's width: PIT and as much round it as over it.
        rx = self.f_pin.measure("PIT") // 2 + max(3, int(8 * s))
        # A stop at either end keeps its pin clear of the car or the chequer.
        clear = rx + int(4 * s)
        at = [min(max(x_at(k - frac), x0 - gap + clear), fx - clear)
              for k in stops]

        numbers = [self.f_mid.measure(str(lap_number(e, k))) for k in stops]
        need = max([2 * rx] + numbers) + int(8 * s)
        crowded = any(b - a < need for a, b in zip(at, at[1:]))
        ticks = {i for i in range(len(stops) - 1)
                 if crowded and (i > 0 or at[-1] - at[i] < need)}

        def names(word: int):
            """Where each lap number goes: under its pin, or left of it to
            keep clear of the one to its right - the flag's first of all.
            `word` is the width of LAP before each."""
            half = (word + self.f_mid.measure(flag_text)) / 2
            flag_x = min(flag_mid, w - half - 1)
            name_at, room = {}, flag_x - half - int(10 * s)
            for i in reversed([i for i in range(len(stops)) if i not in ticks]):
                wide = word + numbers[i]
                name_at[i] = min(at[i], room - wide / 2)
                room = name_at[i] - wide / 2 - int(8 * s)
            return name_at, flag_x

        # LAP before every number (the owner, 23 Dec 2026), in the captions' type.
        # Where that would push one out from under its pin: numbers alone.
        word = self.f_cap.measure("LAP") + max(3, int(6 * s))
        name_at, flag_x = names(word)
        if any(at[i] - x > rx / 2 for i, x in name_at.items()):
            word = 0
            name_at, flag_x = names(word)
        texts = [word + n for n in numbers]

        def write_lap(x: float, text: str, colour: str, tag: str) -> None:
            """LAP and the number, centred on x as one, on one baseline."""
            left = x - (word + self.f_mid.measure(text)) / 2
            if word:
                c.create_text(left, under + self.f_mid.metrics("ascent")
                              - self.f_cap.metrics("ascent"), text="LAP",
                              fill=colour, font=self.f_cap, anchor="nw",
                              tags=("lap_word", tag + "_word"))
            c.create_text(left + word, under, text=text, fill=colour,
                          font=self.f_mid, anchor="nw", tags=tag)

        # The lap the window opens on, unless it is open (NOW says that) or is
        # one lap only (the pin says that). It keeps left of the pin's number,
        # and goes without when that leaves it no room.
        opens_at = None
        if window is not None and 1 < window[0] < window[1]:
            opens_text = str(lap_number(e, window[0]))
            half = (word + self.f_mid.measure(opens_text)) / 2
            opens_at = opens
            if name_at:
                first = min(name_at)
                opens_at = min(opens_at, name_at[first] - half - int(10 * s)
                               - texts[first] / 2)
            if opens_at - half < 0:
                opens_at = None
            else:
                write_lap(opens_at, opens_text, SAFE, "window_lap")
        # NOW gives way to a pin on top of it, or to the window's lap: those
        # are the news.
        news = [name_at[i] - texts[i] / 2 for i in name_at]
        if opens_at is not None:
            news.append(opens_at - half)
        if not any(x < car_x + self.f_mid.measure("NOW") / 2 + gap for x in news):
            c.create_text(car_x, under, text="NOW", fill=FAINT,
                          font=self.f_mid, anchor="n", tags="now")
        # The flag: a chequer.
        for i in range(9):
            for j in range(4):
                c.create_rectangle(fx + i * sq, fy + j * sq,
                                   fx + (i + 1) * sq, fy + (j + 1) * sq, tags="chequer",
                                   fill=FG if (i + j) % 2 == 0 else BG,
                                   outline="")
        write_lap(flag_x, flag_text, DIM, "flag_lap")
        last_is_next = g.last_stop is not None and g.last_stop.is_next
        for i, k in enumerate(stops):
            x = at[i]
            is_last = i == len(stops) - 1
            if i in ticks:
                c.create_line(x, mid - r, x, mid + r, fill=DIM,
                              width=max(1, int(2 * s)), tags="tick")
                continue
            colour = (SAFE if last_is_next else FG) if is_last else DIM
            c.create_rectangle(x - rx, mid - r, x + rx, mid + r, fill=colour,
                               outline=BG, width=max(2, int(3 * s)),
                               tags="pin")
            # A P has a blank before it and a T has none after it.
            c.create_text(x - 0.1 * self._cap_height(self.f_pin),
                          caps_top(self.f_pin, mid), text="PIT", fill=ON_COLOUR,
                          font=self.f_pin, anchor="n", tags="pin_text")
            write_lap(name_at[i], str(lap_number(e, k)),
                      # The window's last lap, in the window's colour.
                      SAFE if window is not None and k == window[1]
                      else colour if is_last else DIM, "stop_lap")
        words, laps = stint_words(p, e), stint_laps(p, e)
        self._write_stints(words, laps, x0, x1, at, rx, ticks, mid)
        # A stint too short on the line for its word and laps: beside the
        # stop's lap.
        missing = [(call, i) for i, (call, tag) in enumerate(
            zip(words, ("stint", "next_stint")))
            if call and not c.find_withtag(tag)]
        if missing and 0 in name_at:
            left = name_at[0] + texts[0] / 2 + int(12 * s)
            rest = [name_at[i] - texts[i] / 2 for i in name_at if i > 0]
            room = min(rest + [flag_x - (word + self.f_mid.measure(flag_text)) / 2])
            parts = [(f"{('NOW', 'THEN')[i]} {call.upper()} {laps[i]}".strip(), call, i)
                     for call, i in missing]
            gap = int(12 * s)
            wide = sum(self.f_cap.measure(t) + gap for t, _, _ in parts)
            if left + wide < room:
                top = under + self.f_mid.metrics("ascent") - self.f_cap.metrics("ascent")
                for text, call, i in parts:
                    c.create_text(left, top, text=text, anchor="nw",
                                  fill=STINT_COLOURS[call][i], font=self.f_cap,
                                  tags="next_stint" if i else "stint")
                    left += self.f_cap.measure(text) + gap
                missing = []
        if missing:
            # No room there either: the word alone, if that fits on the line.
            alone = [None, None]
            for call, i in missing:
                alone[i] = call
            self._write_stints(alone, ("", ""), x0, x1, at, rx, ticks, mid)

    def _write_stints(self, words, laps, x0, x1, at, rx, ticks, mid) -> None:
        """PUSH, HOLD or SAVE and the stint's laps in a gap in the line,
        in the middle of this stint and of the next, which is a forecast and so less bright (the owner,
        24 Dec 2026). Left out where the stint is too short on the line."""
        c, s = self.timeline, self.ui_scale
        ends = [x0] + at + [x1]
        for i, call in enumerate(words):
            if call is None or i + 1 >= len(ends):
                continue
            left = ends[i] + (rx if i else 0)
            right = ends[i + 1] - (0 if i + 1 == len(ends) - 1 or i in ticks
                                   else rx)
            text = f"{call.upper()} {laps[i]}".strip()
            half = self.f_pin.measure(text) / 2 + int(8 * s)
            if right - left < 2 * half + int(24 * s):
                continue
            x = (left + right) / 2
            c.create_rectangle(x - half, mid - self.line_w, x + half,
                               mid + self.line_w, fill=BG, outline="",
                               tags="stint_gap")
            c.create_text(x, caps_top(self.f_pin, mid), text=text, anchor="n",
                          font=self.f_pin, fill=STINT_COLOURS[call][i],
                          tags="next_stint" if i else "stint")

    def _goal_column(self) -> int:
        """The width of all that stands on the right in the goal: the most any
        of the three can say (the owner, 26 Dec 2026)."""
        space = round(0.4 * self.f_goal_lap.measure("0"))
        inside = 2 * self._cell_pad()
        note, step = self.f_note, self.f_step
        return inside + max(
                   int(195 * self.ui_scale), 2 * self.f_burn.measure("00.00 L"),
                   sum(map(self.f_goal_lap.measure, ("28", "OR", "28"))) + 2 * space,
                   self.f_goal_lap.measure("LAP") + space
                   + self.f_goal_lap.measure("888"),
                   note.measure("SAVE TARGET"),
                   max(step.measure("+3"), step.measure("NONE"))
                   + round(0.6 * note.measure("0")) + note.measure("30.1 LAPS"))

    def _cell_pad(self) -> int:
        """What the three cells in the goal keep round what they say."""
        return round(0.6 * self._cap_height(self.f_note))

    def _gauge_size(self) -> tuple[int, int]:
        """The small burn gauge: two figures side by side, the bar under."""
        s = self.ui_scale
        return (self._goal_column(),
                2 * self._cell_pad() + self._cap_height(self.f_burn)
                + int(8 * s) + 2 * max(4, int(9 * s)))

    def _draw_gauge(self, g, e) -> None:
        """The burn per lap: the target as a line, the last lap as a square.

        Left of the line is under (green), right is over (red). The last lap
        stands over the left end and how far off the target it is over the
        right end, always there, not over the dot: at this size they would
        run into each other. The target's figure is in the goal's note. When
        fuel limits a car that has energy all of it is litres, and says so.
        """
        c = self.gauge
        c.delete("all")
        self._show_cell(c, False)
        target, mode = g.target_per_lap
        w, h = self._gauge_size()
        s = self.ui_scale
        last = getattr(e, "limit_last_lap", None)
        by = stint_limit(e)
        fuel_limits = by is not None and by.by_fuel
        if fuel_limits:
            last = getattr(e, "fuel_last_lap", None)
            target = target * by.burn_ratio
        if not target or last is None:
            return                      # a line with nothing on it says nothing
        dot, bar = max(4, int(9 * s)), max(4, int(8 * s))
        self._show_cell(c, True)
        pad = self._cell_pad()
        x0, x1, mid = pad, w - pad, h - pad - dot
        # A lap far off stretches the scale.
        span = max(target * 0.08, abs(last - target) / 0.9)
        xt = (x0 + x1) / 2
        zone_bar(c, x0, mid - bar / 2, x1, mid + bar / 2,
                 [(xt, ZONE_GOOD), (x1, ZONE_BAD)])
        c.create_line(xt, mid - dot, xt, mid + dot, fill=FG,
                      width=max(2, int(4 * s)), tags="target")
        delta = last - target
        colour = self._burn_colour(mode, delta, target)
        x = xt + ((x1 - x0) / 2 - dot) * min(max(delta / span, -1.0), 1.0)
        c.create_rectangle(x - dot, mid - dot, x + dot, mid + dot, fill=FG,
                           outline=CELL, width=max(2, int(3 * s)),
                           tags="needle")
        foot = pad + self._cap_height(self.f_burn) + self.f_burn.metrics("descent")
        c.create_text(x0 + 1, foot, anchor="sw", font=self.f_burn, fill=colour,
                      text=f"{last:.2f}" + (" L" if fuel_limits else ""),
                      tags="last_lap")
        if not burn_to_spare(self._strategy_args[0], e):
            c.create_text(x1 - 1, foot, anchor="se", font=self.f_burn, fill=colour,
                          text=f"{UP if delta > 0 else DOWN} {abs(delta):.2f}",
                          tags="difference")

    def _window_width(self) -> int:
        """The window's width, or the width it is about to be drawn at.

        Tk answers 1 until the window is mapped; wrapping a 24-point
        headline at what is left of that once the chance cell is taken away
        puts one word on each line and asks for a band a metre tall.
        """
        w = self.winfo_width()
        return w if w > 1 else self.win_w

    def _bar_end(self) -> int:
        """How far from their canvas's edge the bar and the timeline end: past
        the wider of -1 LAP and +1 LAP, at both ends (the owner, 23 Dec 2026: the
        two exactly as wide, one over the other)."""
        return (2 + max(self.f_note.measure(name) for name in BAR_NAMES)
                + int(12 * self.ui_scale))

    def _bar_sizes(self) -> tuple[int, int, int]:
        """The bar's top and height, and half its marker's height."""
        sc = self.ui_scale
        h, r = max(6, int(21 * sc)), max(8, int(27 * sc))
        return r + 2 - h // 2, h, r

    def _bar_foot(self) -> int:
        """The middle of the line of words under the bar."""
        sc = self.ui_scale
        # Clear of the marker, which hangs below the bar, by its own height.
        top, h, r = self._bar_sizes()
        return round(top + h / 2 + r + int(14 * sc)
                     + self.lbl_risk.winfo_reqheight() / 2)

    def _redraw_bar(self) -> None:
        if self._last_bar is not None:
            self._draw_bar(*self._last_bar)

    def _bar_shade(self, w: int, h: int) -> tk.PhotoImage:
        """The bar's colours, made once per size: green in the middle, where
        the count is sure, by yellow to red on the right, where the extra lap
        is as likely as not and more. To the left it goes grey: a lap less
        costs nothing but spare fuel, so it is no alarm."""
        shade = getattr(self, "_shade", None)
        if shade is None or (shade.width(), shade.height()) != (w, h):
            stops = ((0.0, ZONE_OFF), (0.5, ZONE_GOOD), (0.7, ZONE_MID),
                     (0.85, ZONE_BAD), (1.0, ZONE_BAD))
            row = " ".join(blend(stops, x / max(w - 1, 1)) for x in range(w))
            shade = tk.PhotoImage(master=self, width=w, height=h)
            shade.put(" ".join(["{" + row + "}"] * h))
            self._shade = shade
        return shade

    def _draw_bar(self, plan, est) -> None:
        """How likely one lap more or one lap fewer is.

        Laid out as a number line (the owner, 14 Dec 2026): fewer laps on the
        left, more on the right, and the count shown is sure in the middle.
        The marker moves with the ODDS (`render.odds_position`), as the words
        under it do; how far off each is, in seconds, is under its end.
        """
        self._last_bar = (plan, est)
        c = self.canvas
        c.delete("all")
        w = c.winfo_width()
        if w <= 1:
            # Not laid out yet: assume the window width less the padding.
            # <Configure> will redraw at the true width in a moment anyway.
            w = self.winfo_width() - 32
        w = max(w, 240)
        sc = self.ui_scale
        top, h, r = self._bar_sizes()
        end = plan.race_end
        if end.i_am_leader:
            # The leader-later/earlier tiles used to say "you lead"; the bar
            # says it now that they are gone.
            c.create_text(w / 2, top + h / 2,
                          text=("YOU LEAD - THE RACE ENDS ON YOUR FLAG"
                                if est.i_am_leader else
                                "YOU LEAD AT THE END - THE FLAG IS YOURS"),
                          fill=DIM, font=self.f_cap, tags="lead")
            return

        # Too far out to call the lap count: the pill says LAP COUNT ESTIMATED
        # and EXTRA LAP shows "--", so the bar shows no position or lap
        # counts either - a grey bar, saying the same.
        callable_ = plan.distribution_available
        # The zone names sit outside the bar's ends, where the marker can
        # never cover them.
        mid = top + h / 2
        by = self._bar_end() - int(12 * sc)     # against the bar, each side
        c.create_text(by, mid, text=BAR_NAMES[0], fill=DIM, anchor="e",
                      font=self.f_note, tags="minus")
        c.create_text(w - by, mid, text=BAR_NAMES[1], anchor="w",
                      fill=BAD if callable_ else DIM,
                      font=self.f_note, tags="plus")
        x0 = self._bar_end()
        x1 = w - x0
        if not callable_:
            zone_bar(c, x0, top, x1, top + h, [(x1, ZONE_OFF)], tags="early")
            return                  # LAP COUNT ESTIMATED is under it
        here = caps(with_laps(laps_likely_text(plan)))
        rx = max(r, self.f_mark.measure(here) // 2 + int(10 * sc))
        # The marker stays whole inside the bar, even hard against an end.
        x = min(max(x0 + odds_position(plan) * (x1 - x0), x0 + rx), x1 - rx)
        # It shades from one end to the other: there were three zones once,
        # and nothing happens at an edge (the owner, 16 Dec 2026).
        c.create_image(x0, top, anchor="nw", tags="shade",
                       image=self._bar_shade(int(x1 - x0), int(h)))
        # Sure is here: a notch to see the marker leave.
        c.create_line((x0 + x1) / 2, top - int(5 * sc), (x0 + x1) / 2,
                      top + h + int(5 * sc), fill=FG,
                      width=max(2, int(3 * sc)), tags="sure")
        # You: a marker through the bar in the colour of the lap-count call.
        colour = pill_colour(plan)
        c.create_rectangle(x - rx, mid - r, x + rx, mid + r, fill=colour,
                           outline=BG, width=max(2, int(3 * sc)), tags="you")
        # The laps you are expected to run, on the marker itself. The
        # words under the bar's ends give the seconds only: -1 LAP and +1 LAP
        # stand over them (the owner, 23 Dec 2026).
        c.create_text(x, caps_top(self.f_mark, mid), text=here, fill=BG,
                      font=self.f_mark, anchor="n",
                      tags="likely")
        y = self._bar_foot()
        # Practice and qualifying have no leader: it is your own pace, over
        # what is left, that moves you across the line in time or not.
        timed = end.on_the_clock
        later = (f"IF YOU GAIN {end.buffer:.0f}s"
                 if timed else
                 f"IF LEADER "
                 f"{end.buffer:.0f}s LATER")
        save = end.save_lap_threshold
        earlier = ("NO FEWER LAPS POSSIBLE" if save == float("inf")
                   else f"IF YOU LOSE "
                        f"{save:.0f}s" if timed
                   else f"IF LEADER "
                        f"{save:.0f}s EARLIER")
        self._foot_text(2, y, earlier, "earlier")
        self._foot_text(w - 2 - self.f_foot.measure(later), y, later, "later")

    def _foot_text(self, x: float, y: float, text: str, tag: str) -> None:
        """Words under the bar from `x` on, the seconds in their own colour.
        A canvas text has one colour, so it is drawn in pieces."""
        for part in re.split(r"(\b\d+s\b)", text):
            if part:
                seconds = re.fullmatch(r"\d+s", part) is not None
                self.canvas.create_text(
                    x, y, text=part, anchor="w", font=self.f_foot,
                    fill=LIT if seconds else FG,
                    tags=(tag, "seconds") if seconds else tag)
                x += self.f_foot.measure(part)


def fuel_colour(plan, in_pits: bool = False) -> str:
    """LAPS OF FUEL against the flag (the owner, 15 Dec 2026).

    Green: at least a lap to spare. Yellow: it reaches, with less than that -
    the point where there is no burn to spare. Red: up to a lap short,
    so save or stop. Further off a stop is planned anyway: white, or yellow
    when you cannot do another lap after this one.
    """
    g = getattr(plan, "strategy", None)
    if plan.finishes_on_this_tank and not (g is not None and g.only_if_saving):
        # ...or not enough for the extra lap, should it come.
        return RISKY if plan.short_if_extra_lap or (
            g is not None and g.spare_laps < 1.0) else GOOD
    over = plan.laps_of_fuel - (plan.laps_of_driving_left + max(
        0, plan.laps_to_reach - plan.laps_to_flag))
    if over >= 0.0:
        return RISKY            # there, but into the reserve
    # Not while the hose is in: the plan is held, and the shortage being fixed.
    if over > -1.0 and not in_pits:
        return BAD
    return RISKY if plan.laps_can_stay_out < 1.0 else FG


def pill_colour(plan) -> str:
    """The lap-count pill's colour, from its own word and nothing else.

    It used to borrow the advice level, so LAP COUNT SURE went grey
    whenever the band said NOT THE LAST STOP - the same certainty in two
    colours (the owner, 14 Dec 2026). The LAPS TO FLAG tile uses it too."""
    if not plan.distribution_available:
        return DIM                                   # LAP COUNT ESTIMATED
    if plan.extra_lap_probability <= 0.0:
        if getattr(plan, "or_laps", 0):
            return RISKY                             # LAP 27 OR 28
        # MAYBE ONE LAP LESS is no risk, but not sure either.
        return SAFE if (getattr(plan, "pace_proven", True)
                        and not one_less_likely(plan)) else DIM
    if extra_lap_aboard(plan) and not getattr(plan, "or_laps", 0):
        return SAFE                                  # ENOUGH FOR EXTRA LAP
    # An extra lap is on the cards: red only if the tank cannot carry it.
    # at the planned stop either - not just if you came in right now.
    return BAD if (plan.recommended_limited
                   and not getattr(plan, "waiting_covers", False)) else RISKY


def cfg_source_is_sim(cfg: Config) -> bool:
    return cfg.source == "sim"


def own_taskbar_button() -> None:
    """Tell Windows this is an application of its own. Without it the taskbar
    files the dash under Python, with Python's icon."""
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "UltimateStrategyDash")
    except (AttributeError, OSError):
        pass


def run_window(cfg: Config, stop_in: int = 1,
               config_path: Optional[str] = None) -> int:
    # Before any window exists, and before anything asks how big the screen
    # is: both answers are wrong once Tk has started.
    make_process_dpi_aware()
    own_taskbar_button()
    screens = displays()
    target = choose_display(screens, cfg.screen)
    saved_xy = (cfg.window_x, cfg.window_y)
    if target is not None:
        x, y, w, h = target
        cfg.window_x, cfg.window_y = x, y
        if cfg.fullscreen:
            # The layout scales to the display: 1024x600 is 0.8 of the size
            # it was drawn at. Not saved - window_w/h are not the window's.
            cfg.window_w, cfg.window_h = w, h
    if cfg.window_w is None or cfg.window_h is None:
        at = ((cfg.window_x, cfg.window_y)
              if cfg.window_x is not None and cfg.window_y is not None else None)
        cfg.window_w, cfg.window_h = window_for_screen(
            *screen_size(at), fraction=cfg.window_fraction)

    app = Overlay(cfg, stop_in=stop_in, config_path=config_path,
                  fullscreen=target is not None and cfg.fullscreen)
    if cfg.check_updates and not cfg_source_is_sim(cfg):
        app.watch_for_update(update.Check())
    # What quitting saves is where the window was left windowed, not the
    # corner of the display it was put on.
    cfg.window_x, cfg.window_y = saved_xy if target is not None else (
        cfg.window_x, cfg.window_y)
    if app.fullscreen:
        x, y, w, h = target
        # Shown on that display first, then made to cover it exactly.
        app.geometry(f"{w}x{h}+{x}+{y}")
        app.update()
        if not fill_display(app, x, y, w, h, topmost=cfg.always_on_top):
            # Not where it was sent: a plain window on that display instead,
            # never one covering the wrong screen.
            app.fullscreen = False
            app.geometry(f"{w}x{h}+{x}+{y}")
        app.mainloop()
        return 0
    # Tall enough for everything without pushing the bar under the status
    # strip - asked of the layout rather than derived from a constant.
    app.update_idletasks()
    app.minsize(app.winfo_reqwidth(), app.winfo_reqheight())
    w = max(app.win_w, app.winfo_reqwidth())
    h = max(app.win_h, app.winfo_reqheight())
    spot = target[:2] if target is not None else visible_spot(
        saved_xy if None not in saved_xy else None, w, h, screens)
    app.geometry(f"{app.win_w}x{app.win_h}"
                 + (f"+{spot[0]}+{spot[1]}" if spot is not None else ""))
    app.mainloop()
    return 0
