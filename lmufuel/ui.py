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
import re
import sys
import tkinter as tk
from tkinter import font as tkfont
from typing import Optional

from . import __version__
from .app import Engine, Readout
from .config import Config
from .energy import stint_limit
from .render import (advice, box_call, burn_to_spare, burn_too_high, fill_percent, ratio_advice,
                     repair_tile, fill_second_line,
                     fill_unit, laps_likely_text, laps_text, pit_call,
                     lap_number, margin_position, ratio_view, risk_label,
                     chance_label, fastest_title, option_name, save_title,
                     fuel_laps_text, limit_name,
                     to_run_text, wrap_width)

# Fallback wrap width, in pixels, before the window has been measured.
DEFAULT_WRAP = 460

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
# room for it. Measured at 1024x600: 582 of 600 px high with a warning in the
# status strip, within the width. A fifth was tried and left 2 px. Labels were shortened to make the
# room (14 Dec 2026). Windows of any other size are drawn exactly as before.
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


BG = "#0a0d12"          # the window
PANEL = "#121721"       # cards: the fill, the strategy, the advice band
# Tiles, advice band, extra-lap cell: no edge, so the fill has to show on
# its own. #1a2230 washed out to the window's black on the dash panel
# (the owner, 14 Dec 2026); this is a clear step up and still dark enough that
# white text on it has about 8:1 contrast.
TILE = "#3a4c6b"
# Bright throughout (the owner, 14 Dec 2026): on the cheap 1024x600 dash panel a
# muted grey or a dark tint simply disappears. Only the backgrounds are dark.
EDGE = "#5a6b82"        # a card's hairline border
FG = "#ffffff"          # numbers and prose
DIM = "#d2dbe6"         # captions: lighter than the numbers' white only just
FAINT = DIM             # nothing is drawn too faint to read any more
ACCENT = "#ffd23f"
GOOD = "#33ff88"
WARN = "#ffd23f"
BAD = "#ff4d4d"
STRAT = "#4db8ff"       # strategy: a stop that saving fuel can take away
ON_COLOUR = "#05080c"   # text on a solid coloured pill

# One meaning per colour, wherever it appears:
#   green  = safe         the SAFE load; the chance cell at 0%; a settled chip
#   yellow = risk exists  the RISKY load; the chance cell above 0%; HOLD
#   red    = danger       the tank cannot hold the safe load
#   blue   = strategy     a stop you can save by saving fuel
#   neutral               prose, and states with no lap count to judge
# Prose panels carry no colour of their own: the number is the signal, and a
# coloured panel beside a green number read as a contradiction.
SAFE = GOOD
RISKY = ACCENT
UP, DOWN = "\u25b2", "\u25bc"     # over and under the target burn

LEVEL_COLOUR = {
    "ok": GOOD,
    "covered": RISKY,
    "risk": BAD,
    "info": FG,
}

# The pills are solid colour with dark text: a dark tint with coloured text
# was unreadable on the dash screen.
# Zones of the burn gauge and the lap-count bar: dark enough for white text
# and the marker to stand out, bright enough to be seen as colour at all.
ZONE_GOOD = "#1c8a4a"
ZONE_BAD = "#b0232f"
ZONE_MID = "#dcb414"    # half-way along the lap-count bar
ZONE_OFF = "#3d4757"    # the bar before the lap count can be called

# Said in full, on two lines (the owner, 15 Dec 2026): "laps to run to the flag",
# "laps of fuel left in car".
FLAG_CAPTION = "LAPS TO RUN\nTO FLAG"
FUEL_CAPTION = "LAPS OF FUEL\nLEFT IN CAR"     # or VE: whichever runs out first
OPTION_CAPTIONS = ("FLAT OUT", "SAVE 1 LAP", "SAVE 2 LAPS")

SAVE_COLOUR = {"save": STRAT, "flat": FG, "hold": RISKY, "impossible": DIM,
               "none": DIM, "done": DIM}


_UNIT = re.compile(r"(?<=\d)[A-Za-z]+|\bx(?=\d)|\bs(?=/)")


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


class Box(tk.Frame):
    """A square-cornered panel: a fill, and a hairline edge if it has one.

    Round corners were tried (3.2.0 mock-ups) and taken out again: tkinter
    cannot smooth them, and on the dash screen they came out stepped
    (the owner, 14 Dec 2026). Straight is what the toolkit draws cleanly.
    """

    def __init__(self, master, fill=PANEL, outline="", **kw):
        super().__init__(master, bg=fill,
                         highlightthickness=1 if outline else 0,
                         highlightbackground=outline or fill,
                         highlightcolor=outline or fill, **kw)
        self.fill, self.outline = fill, outline

    def paint(self, fill) -> None:
        if fill != self.fill:
            self.fill = fill
            self.config(bg=fill)


class Pill(tk.Canvas):
    """A solid pill with dark text. Answers config/cget for text, bg and fg
    as the Label it replaces did; with no text it draws nothing."""

    def __init__(self, master, text="", colour=DIM, font=None, under=PANEL,
                 **kw):
        super().__init__(master, bg=under, highlightthickness=0, bd=0,
                         width=1, height=1, **kw)
        # Padded from its own type, so the text never touches the ends
        # however the layout's gaps are scaled.
        line = font.metrics("linespace")
        self._font, self._padx, self._pady = font, round(line * 0.4), max(2, round(line * 0.1))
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
        if not self._text:
            super().configure(width=1, height=h)
            return
        w = self._font.measure(self._text) + 2 * self._padx
        super().configure(width=w, height=h)
        self.create_rectangle(0, 0, w, h, fill=self._bg, outline="")
        self.create_text(w / 2, h / 2, text=self._text, font=self._font,
                         fill=self._fg)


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
        self.connected = False
        self._drag = (0, 0)

        self.title(f"Ultimate Strategy Dash {__version__}")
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
        txt = pick_family(("Segoe UI",))

        boost, floor_pt, self.gaps = text_boost(self.win_w, self.win_h,
                                                self.fullscreen)

        def font(family, size, bold=False):
            # The floor lifts the smallest captions, but never past 1.6x.
            pts = max(size * s * boost, min(floor_pt, size * s * 1.6))
            return tkfont.Font(family=family, size=max(6, int(pts)),
                               weight="bold" if bold and family == txt else "normal")

        # Four sizes (the owner approved the mock-up, 14 Dec 2026): the number,
        # the second number, the label, the caption. There were about ten,
        # most a point or two apart, which read as untidy rather than as
        # different. The split number, the advice line and the four-character
        # chance are the same roles at the size their room allows.
        self.f_huge = font(num, 84)
        self.f_huge_split = font(num, 76)
        self.f_big = font(num, 42)
        self.f_mid = font(num, 26)
        self.f_burn = font(num, 23)           # the gauge's two figures
        self.f_last = font(num, 36)           # the last stop's fill
        self.f_cap = font(num, 14)
        self.f_advice = font(num, 30)
        self.f_chance = self.f_big
        # For a four-character value such as "100%", which would not fit.
        self.f_chance_narrow = font(num, 34)
        self.f_pin = font(num, 18)            # the P in a pit pin
        self.f_small = font(txt, 12)          # the status strip: a sentence
        # The strategy cells: the caption size in Bahnschrift's
        # semi-condensed cut, so "SAVE 2 LAPS / 1 STOP" fits a third of the card.
        narrow = pick_family(("Bahnschrift SemiBold SemiConden",
                              "Bahnschrift SemiCondensed"), fallback=num)
        self.f_option = font(narrow, 14)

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
        """One of the two big panels: a hairline edge. Only these keep an
        edge - the tiles and bands are a lighter fill."""
        return Box(parent, fill=bg, outline=EDGE)

    def _soft(self, parent, **kw) -> Box:
        """A tile or band: a lighter fill and no edge, so fewer lines
        compete with the numbers."""
        return Box(parent, fill=TILE, **kw)

    @staticmethod
    def _top(big, small) -> int:
        """The top pad that puts the top of `small` capitals level with the
        top of `big` digits, packed beside it with anchor="n". Tk reports
        no cap height: Bahnschrift's is 0.7 em, and a line is 1.2 em."""
        def blank_above(f):
            return f.metrics("ascent") - 0.7 * f.metrics("linespace") / 1.2
        return max(0, round(blank_above(big) - blank_above(small)))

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

    def _label(self, parent, text="", font=None, fg=FG, bg=PANEL, **kw):
        return Label(parent, text=text, font=font or self.f_small, fg=fg,
                        bg=bg, **kw)

    def _build(self) -> None:
        # With an image, however empty, Tk takes a label's height in pixels.
        self._no_image = tk.PhotoImage(master=self, width=1, height=1)
        # Status strip: only for things worth warning about. It is packed
        # first so it keeps the bottom edge, and hidden altogether when there
        # is nothing to say - a strip that always shows something teaches you
        # to stop reading it.
        self.foot = tk.Frame(self, bg=BG)
        self.foot.pack(fill="x", side="bottom")
        self.lbl_status = Label(self.foot, text="", bg=BG, fg=WARN,
                                   font=self.f_small, anchor="w", justify="left")
        self.lbl_status.pack(fill="x", padx=self._pad(14), pady=self._pad(4))
        self._status_shown = True

        self._build_header()

        # Where you sit between a knife edge and a wasted lap, along the
        # bottom. Packed from the bottom so a tall header can never push it
        # off the window - the packer starves whichever widget comes last.
        self.canvas = Canvas(self, height=int(68 * self.ui_scale), bg=BG,
                                highlightthickness=0)
        self._last_bar = None
        self.canvas.bind("<Configure>", lambda e: self._redraw_bar())

        self._build_advice()

        # The two cards and the tile row. Packed last, so it is handed what
        # the fixed strips did not take rather than being allowed to squeeze
        # them. `uniform` is what makes the columns an actual half-and-half
        # split: weights alone only divide what is left over.
        self.main = tk.Frame(self, bg=BG)
        self.main.columnconfigure(0, weight=1, uniform="main")
        self.main.columnconfigure(1, weight=1, uniform="main")
        self.main.rowconfigure(1, weight=1)
        self._build_stops_band()
        self._build_fill_card()
        self._build_strategy_card()
        self._build_tiles()
        self._build_waiting()
        self._live = None
        self._show_live(False)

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
                             padx=self._pad(16), pady=self._pad(2, 8))
            self.advice_box.pack(fill="x", side="bottom",
                                 padx=self._pad(12), pady=self._pad(0, 8))
            self.main.pack(fill="both", expand=True, padx=self._pad(8))
        else:
            for w in (self.main, self.advice_box, self.canvas):
                w.pack_forget()
            self.wait_card.pack(fill="both", expand=True,
                                padx=self._pad(12), pady=self._pad(8))

    def _build_waiting(self) -> None:
        card = self._card(self)
        self.wait_card = card
        box = tk.Frame(card, bg=PANEL)
        box.pack(expand=True, padx=self._pad(16), pady=self._pad(12))
        self.lbl_wait = Label(box, text="WAITING", bg=PANEL, fg=FG,
                              font=self.f_huge_split)
        self.lbl_wait.pack()
        self.lbl_wait_for = Label(box, text="", bg=PANEL, fg=DIM,
                                  font=self.f_mid, justify="center",
                                  wraplength=wrap_width(self.win_w))
        self.lbl_wait_for.pack()
        self.wait_pills = tk.Frame(box, bg=PANEL)
        self.wait_pills.pack(pady=self._pad(10, 0))
        self._wait_missing = None

    def _set_waiting(self, status: str) -> None:
        """WAITING, and for what: each thing still missing as a pill."""
        text = (status or "").strip()
        missing = ()
        if text.lower().startswith("waiting for "):
            missing = tuple(m.strip() for m in text[12:].split(",") if m.strip())
            text = "for the game to report"
        self.lbl_wait_for.config(text=text)
        if missing != self._wait_missing:
            self._wait_missing = missing
            for w in self.wait_pills.winfo_children():
                w.destroy()
            for m in missing:
                Pill(self.wait_pills, m, DIM, self.f_cap, under=PANEL).pack(
                    side="left", padx=self._pad(5))

    def _build_header(self) -> None:
        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x")
        self.title_bar = bar
        # No "LMU FUEL" name (the owner, 14 Dec 2026): on the dash screen it is
        # known what this is, and the pills get the corner. The window title
        # still carries the name and version.
        sim = cfg_source_is_sim(self.cfg)
        if sim:
            Pill(bar, "PRACTICE", BAD, self.f_cap, under=BG).pack(
                side="left", padx=self._pad(12, 4), pady=self._pad(6))
        # How settled the lap count is, as a pill in its own colour.
        self.lbl_risk = Pill(bar, "", DIM, self.f_cap, under=BG)
        self.lbl_risk.pack(side="left", padx=self._pad(6) if sim
                           else self._pad(12, 6), pady=self._pad(6))
        close = self._label(bar, "✕", self.f_cap, DIM, bg=BG, cursor="hand2")
        close.pack(side="right", padx=self._pad(12))
        close.bind("<Button-1>", lambda e: self._quit())
        # The pit lane time actually in force, always on screen: it is worth
        # tens of seconds in the plan. Yellow when the track was not
        # recognised, because then the figure is a generic fallback.
        self.lbl_lane = self._label(bar, "", self.f_cap, DIM, bg=BG)
        self.lbl_lane.pack(side="right", padx=self._pad(10))
        # The fuel ratio the car is actually running at - measured only.
        self.lbl_ratio = Pill(bar, "", FG, self.f_cap, under=BG)
        self.lbl_ratio.pack(side="right", padx=self._pad(4))
        bar.bind("<Button-1>", self._drag_start)
        bar.bind("<B1-Motion>", self._drag_move)

    def _build_stops_band(self) -> None:
        """The race from here to the flag, across the whole window, first
        under the title row (the owner, 16 Dec 2026; it was a third this long in
        the corner of the strategy card)."""
        card = self._card(self.main)
        card.grid(row=0, column=0, columnspan=2, sticky="nsew",
                  padx=self._pad(4), pady=self._pad(8, 4))
        self.stops_band = card
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", padx=self._pad(18, 14), pady=self._pad(2))
        left = tk.Frame(row, bg=PANEL)
        left.pack(side="left")
        self.lbl_stops = self._label(left, "--", self.f_big, FG)
        self.lbl_stops.pack(side="left")
        self.lbl_stops_cap = self._label(left, "STOPS", self.f_cap, DIM)
        # Level with the TOP of the number (the owner, 14 Dec 2026).
        self.lbl_stops_cap.pack(side="left", anchor="n", padx=self._pad(4, 0),
                                pady=(self._top(self.f_big, self.f_cap), 0))
        # A whole pin above the line and a lap number under it, both drawn
        # inside: never across the card's edge. The number's height is
        # measured, as the dash screen's type is bigger than its scale.
        s = self.ui_scale
        self.line_y = int(42 * s)
        self.line_w = max(6, int(14 * s))
        height = (self.line_y + self.line_w + int(1 * s)
                  + self.f_mid.metrics("linespace"))
        self.timeline = Canvas(row, height=height, width=1, bg=PANEL,
                               highlightthickness=0)
        self.timeline.pack(side="left", fill="x", expand=True,
                           padx=self._pad(16, 0))
        self.timeline.bind("<Configure>", lambda e: self._redraw_strategy())

    def _build_fill_card(self) -> None:
        """What to fill to at the stop in front of you - the number."""
        card = self._card(self.main)
        card.grid(row=1, column=0, sticky="nsew",
                  padx=self._pad(4), pady=self._pad(4, 4))
        self.fill_card = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(side="left", fill="both", expand=True,
                  padx=self._pad(18, 12), pady=self._pad(8, 6))
        self.head = body
        # Which stop this is, in words big enough to need no second look:
        # LAST STOP is the one the race is decided on.
        self.lbl_context = self._label(body, "WAITING", self.f_mid, DIM,
                                       anchor="w")
        self.lbl_context.pack(anchor="w", fill="x")
        cols = tk.Frame(body, bg=PANEL)
        cols.pack(fill="both", expand=True, pady=self._pad(2, 0))

        def column(tag_text, colour):
            col = tk.Frame(cols, bg=PANEL)
            tag = self._label(col, tag_text, self.f_cap, colour, anchor="w")
            tag.pack(anchor="w")
            # Height to spare goes evenly above and under the number.
            row = tk.Frame(col, bg=PANEL)
            row.pack(anchor="w", expand=True)
            # Text at the label's bottom: short of height, the label loses the
            # blank above the digits and the baseline stays where the unit is.
            # It is made short on purpose (`_digit_height`); the empty image
            # is what makes Tk take a label's height in pixels.
            num = self._label(row, "--", self.f_huge, colour, anchor="s",
                              image=self._no_image, compound="center",
                              height=self._digit_height(self.f_huge))
            num.pack(side="left")
            unit = self._label(row, "% VE", self.f_mid, DIM)
            # On the number's baseline, whichever size the number is.
            unit.pack(side="left", anchor="s", padx=self._pad(8, 0),
                      pady=(0, self._base(self.f_huge, self.f_mid)))
            # Litres and laps on one line: a second line cost the big
            # number its size.
            sub = tk.Frame(col, bg=PANEL)
            sub.pack(anchor="w")
            litres = self._label(sub, "", self.f_mid, colour, anchor="w")
            litres.pack(side="left")
            laps = self._label(sub, "", self.f_mid, colour, anchor="w")
            laps.pack(side="left", padx=self._pad(18, 0))
            return col, tag, num, unit, litres, laps

        (self.col_safe, self.lbl_tag, self.lbl_add, self.lbl_unit,
         self.lbl_litres, self.lbl_laps) = column("SAFE - FILL TO", SAFE)
        self.col_safe.pack(side="left", fill="both", expand=True)
        # The second column appears only when the extra-lap odds are low
        # enough that the gamble is a real option: SAFE and RISKY side by
        # side, each with its litres and the laps it covers.
        (self.col_risky, self.lbl_tag_risky, self.lbl_add_risky,
         self.lbl_unit_risky, self.lbl_litres_risky,
         self.lbl_laps_risky) = column("RISKY - FILL TO", RISKY)
        self._split_shown = False

    def _build_strategy_card(self) -> None:
        """The race from here, drawn rather than written.

        The ways to run it, a gauge of the burn against the burn the race
        wants, and the last stop's fill in big type. Pictures,
        because a glance at a fourth monitor reads a needle against a line
        far faster than a sentence with two decimals in it.
        """
        card = self._card(self.main)
        card.grid(row=1, column=1, sticky="nsew",
                  padx=self._pad(4), pady=self._pad(4, 4))
        self.strat = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="both", expand=True, padx=self._pad(14, 14),
                  pady=self._pad(6, 6))

        # 1. The ways to run it: flat out, or saving a lap or two a stint,
        # and the stops each needs - "FLAT OUT / 1 STOP". No boxes: the
        # fastest is a solid blue cell.
        # In a slot that keeps its height with no stop left to choose for, so
        # the gauge under it never moves (the owner, 16 Dec 2026).
        slot = tk.Frame(body, bg=PANEL)
        slot.pack(fill="x", pady=self._pad(2, 11))
        Label(slot, text="", bg=PANEL, font=self.f_option, padx=0,
              pady=0).grid(row=0, column=0, pady=self._pad(2))
        slot.columnconfigure(0, weight=1)
        opts = tk.Frame(slot, bg=PANEL)
        opts.grid(row=0, column=0, sticky="nsew")
        self.options_row = opts
        self.option_cells = []
        for i, caption in enumerate(OPTION_CAPTIONS):
            opts.columnconfigure(i, weight=1, uniform="opt")
            cell = Box(opts, fill=PANEL)
            cell.grid(row=0, column=i, sticky="nsew",
                      padx=(0 if i == 0 else self._pad(2),
                            0 if i == 2 else self._pad(2)))
            # One line - caption, a slash, the stop count (the owner, 14 Dec
            # 2026) - to keep the card's height.
            inner = tk.Frame(cell, bg=PANEL)
            inner.pack(pady=self._pad(2), padx=self._pad(6))
            cap = Label(inner, text=caption, bg=PANEL, fg=DIM,
                        font=self.f_option, pady=0)
            cap.pack(side="left")
            sep = Label(inner, text="/", bg=PANEL, fg=DIM,
                        font=self.f_option, pady=0)
            sep.pack(side="left", padx=self._pad(3))
            val = Label(inner, text="--", bg=PANEL, fg=DIM,
                        font=self.f_option, pady=0)
            val.pack(side="left")
            cell.inner, cell.sep = inner, sep
            self.option_cells.append((cell, cap, val))

        # 2. The burn: target line, last lap against it.
        # The head is the pill's row only, and as high with no pill in it.
        head = tk.Frame(body, bg=PANEL, height=self._digit_height(self.f_burn))
        self.burn_head = head
        head.pack(fill="x")
        self.lbl_burn_mode = Pill(head, "", DIM, self.f_cap)
        # Centred on the gauge, over its target line (the owner, 16 Dec 2026), and
        # placed, so the row keeps its height without it.
        self.lbl_burn_mode.place(relx=0.5, rely=0.5, anchor="center")
        self.gauge = Canvas(body, height=sum(self._gauge_sizes()[1:]), width=1,
                            bg=PANEL, highlightthickness=0)
        # Takes whatever height the card has spare; the gauge stays on top.
        self.gauge.pack(fill="both", expand=True, pady=self._pad(2, 0))
        self.gauge.bind("<Configure>", lambda e: self._redraw_strategy())
        # How far off the target: over the right end of the bar, on one line
        # with the last lap's figure (the owner, 16 Dec 2026). Without the blank
        # above its digits, which would cover the pill's row.
        self.lbl_burn_delta = self._label(
            self.gauge, "", self.f_burn, DIM, anchor="s", image=self._no_image,
            compound="center", height=self._digit_height(self.f_burn),
            pady=0, bd=0, highlightthickness=0)
        self.lbl_burn_delta.place(relx=1.0, x=-int(6 * self.ui_scale),
                                  y=self._figure_foot(), anchor="se")

        # 3. The last stop's fill: the number the race is decided on.
        last = tk.Frame(body, bg=PANEL)
        last.pack(fill="x", pady=self._pad(10, 0))
        self.lbl_last_tag = self._label(last, "LAST STOP - FILL TO",
                                        self.f_cap, DIM, anchor="w")
        self.lbl_last_tag.pack(anchor="w", fill="x")
        lrow = tk.Frame(last, bg=PANEL)
        lrow.pack(fill="x")
        self.lbl_last_value = self._label(
            lrow, "--", self.f_last, FG, anchor="s", image=self._no_image,
            compound="center", height=self._digit_height(self.f_last))
        self.lbl_last_value.pack(side="left")
        self.lbl_last_unit = self._label(lrow, "", self.f_burn, DIM)
        self.lbl_last_unit.pack(side="left", anchor="s", padx=self._pad(6, 0),
                                pady=(0, self._base(self.f_last, self.f_burn)))
        # When: THIS STOP, or the lap it is expected on.
        self.lbl_last_note = Pill(lrow, "", DIM, self.f_cap)
        self.lbl_last_note.pack(side="right")
        self._strategy_args = None
        self._limit_name = "FUEL"

    def _build_tiles(self) -> None:
        """Four things worth a glance, in a row under the cards: the laps to
        the flag, the laps in the tank, and the tyres and the repair at the
        stop. All the same shape - a number with its caption beside it."""
        tiles = tk.Frame(self.main, bg=BG)
        tiles.grid(row=2, column=0, columnspan=2, sticky="nsew",
                   pady=self._pad(4, 4))
        for col in range(4):
            tiles.columnconfigure(col, weight=1, uniform="tile")
        self.tile_laps = self._tile(tiles, 0, FLAG_CAPTION)
        self.tile_stay = self._tile(tiles, 1, FUEL_CAPTION)
        self.tile_tyres = self._tile(tiles, 2, "TYRE CHANGE")
        self.tile_repair = self._tile(tiles, 3, "DAMAGE")

    def _tile(self, parent, col, caption):
        """Number left, caption beside it on the number's baseline: wide
        tiles, so no line spent on the caption."""
        box = self._soft(parent)
        box.grid(row=0, column=col, sticky="nsew", padx=self._pad(4))
        inner = tk.Frame(box, bg=TILE)
        # The blank a line of type has under its digits, above them too.
        inner.pack(expand=True, padx=self._pad(3),
                   pady=(int(9 * self.ui_scale), self._pad(1)))
        val = Label(inner, text="--", bg=TILE, fg=FG, font=self.f_big,
                    anchor="s", image=self._no_image, compound="center",
                    height=self._digit_height(self.f_big))
        val.pack(side="left")
        cap = Label(inner, text=caption, bg=TILE, fg=DIM, font=self.f_cap,
                    justify="left", anchor="w",
                    wraplength=int(260 * self.ui_scale))
        cap.pack(side="left", anchor="s", padx=self._pad(12, 0),
                 pady=(0, self._base(self.f_big, self.f_cap)))
        return val, cap

    def _build_advice(self) -> None:
        """The call, in words, with the extra-lap odds in a cell of their own."""
        self.advice_box = tk.Frame(self, bg=BG)
        # Fixed size, as wide as the largest value needs, so the text column
        # wraps around it rather than the reverse.
        self.cell_w = int(220 * self.ui_scale)
        self.cell_h = int(70 * self.ui_scale)
        self.cell_size = self.cell_w          # what the text column yields to
        self.chance_cell = self._soft(self.advice_box, width=self.cell_w,
                                      height=self.cell_h)
        self.chance_cell.pack_propagate(False)
        self.chance_cell.pack(side="right", padx=self._pad(8, 0))
        # Caption and number as one group, centred in the cell - not the
        # number centred in what the caption leaves, which sits it low.
        group = tk.Frame(self.chance_cell, bg=TILE)
        group.place(relx=0.5, rely=0.5, y=int(3 * self.ui_scale),
                    anchor="center")
        self.chance_group = group
        self.lbl_chance = Label(group, text="--", bg=TILE, fg=FG,
                                   font=self.f_chance, pady=0, anchor="s",
                                   image=self._no_image, compound="center",
                                   height=self._digit_height(self.f_chance))
        self.lbl_chance.pack(side="left")
        # Beside the number, as on the tiles: above it, it cost the band the
        # height that the stops band above the cards now has.
        self._label(group, "EXTRA\nLAP", self.f_cap, FAINT, bg=TILE,
                    justify="left").pack(side="left", padx=self._pad(10, 0))
        # Tall enough for what is in it: at the dash screen's bigger type a
        # fixed 112 left the number over the cell's bottom edge. Measured
        # with the widest-tallest text the cell ever shows.
        self.lbl_chance.config(text="100%")
        group.update_idletasks()
        need = group.winfo_reqheight() + 2 + int(6 * self.ui_scale)
        self.lbl_chance.config(text="--")
        if need > self.cell_h:
            self.cell_h = need
            self.chance_cell.config(height=need)

        text_col = self._soft(self.advice_box)
        text_col.pack(side="left", fill="both", expand=True)
        self.advice_text_col = text_col
        self.lbl_advice = Label(text_col, text="", bg=TILE, fg=FG,
                                   font=self.f_advice, anchor="w", justify="left",
                                   wraplength=DEFAULT_WRAP)
        self.lbl_advice.pack(fill="x", expand=True, padx=self._pad(16),
                             pady=self._pad(8))
        # The first frame is drawn before the window has its size: wrapped to
        # that, the call ran down the window and squeezed the cards flat.
        text_col.bind("<Configure>", lambda e: self.lbl_advice.config(
            wraplength=max(e.width - 2 * self._pad(16), 200)))

    def _show_split(self, on: bool) -> None:
        """Show or hide the RISKY column, and size the numbers to fit."""
        if on == self._split_shown:
            return
        self._split_shown = on
        font = self.f_huge_split if on else self.f_huge
        for num in (self.lbl_add, self.lbl_add_risky):
            num.config(font=font, height=self._digit_height(font))
        for unit in (self.lbl_unit, self.lbl_unit_risky):
            unit.pack_configure(pady=(0, self._base(font, self.f_mid)))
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
        for widget in (self, self.lbl_add, self.lbl_laps):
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

    def _tick(self) -> None:
        interval = int(1000 / max(self.cfg.update_hz, 0.5))
        try:
            self.engine.poll()
            self._render(self.engine.readout())
        except Exception as exc:
            self._set_status(f"read error: {exc}")
        # Numbers from before the game went quiet must not pass for live.
        if self.engine.silent_for > self.engine.SILENT_AFTER:
            self._blank("no answer from the game")
        self.after(interval, self._tick)

    # -- painting ----------------------------------------------------------

    def _set_status(self, text: str) -> None:
        """Show the strip with `text`, or hide it when there is none."""
        text = (text or "").strip()
        if text and not self._status_shown:
            # Re-pack ahead of the title bar so it is allocated space first
            # and cannot be squeezed out when the window is tight.
            self.foot.pack(fill="x", side="bottom", before=self.title_bar)
            self._status_shown = True
        elif not text and self._status_shown:
            self.foot.pack_forget()
            self._status_shown = False
        self.lbl_status.config(text=self._fit_line(text, self.lbl_status))

    def _fit_line(self, text: str, label) -> str:
        """`text` cut with an ellipsis to fit one line of `label`'s width.

        The strip is one line; on the dash screen a long warning ran off the
        right edge instead. Measured in the label's own (capitalised) font.
        """
        text = caps(text[:200])
        width = max(self.winfo_width(), self.win_w) - 2 * self._pad(14) - 4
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
        if getattr(r, "tyres_from", "unread") != "menu":
            self._set_tile(self.tile_tyres, "--", "TYRES  >  NOT READ", DIM)
        elif r.tyres:
            count = getattr(r, "tyre_count", 4)
            n = count if 0 < count < 4 else 4
            # The seconds only ("+13s"); measured or config is in the console.
            what = "TYRE" if n == 1 else "TYRES"
            if r.tyre_text:
                self._set_tile(self.tile_tyres, f"+{r.tyre_text.split(' ')[0]}",
                               f"{n} {what}", FG)
            else:
                self._set_tile(self.tile_tyres, str(n), what, FG)
        else:
            self._set_tile(self.tile_tyres, "NO", "TYRE CHANGE", DIM)

    def _pill(self, label, text: str, colour: str) -> None:
        label.config(text=text, fg=ON_COLOUR if text else colour,
                     bg=colour if text else PANEL)

    def _set_ratio(self, e, plan=None) -> None:
        """FUEL RATIO 0.99, measured; nothing until there is a measurement. In
        yellow, the ratio to set at the next stop when the menu's is too
        low for fuel to outlast energy."""
        raise_to = ratio_advice(plan, e) if e is not None and plan is not None else None
        if raise_to is not None:
            self._pill(self.lbl_ratio, f"RAISE FUEL RATIO TO {raise_to:.2f}", WARN)
            return
        rv = ratio_view(e) if e is not None else None
        if rv is None:
            self._pill(self.lbl_ratio, "", DIM)
            return
        value, basis = rv
        self._pill(self.lbl_ratio,
                   f"FUEL RATIO {value}" + ("" if basis == "API" else f" {basis}"), FG)

    def _set_lane(self, r: Readout) -> None:
        """The lane time in force, in the title bar, whatever the state."""
        self._set_ratio(r.estimate, r.plan if r.ok else None)
        self._set_tyres(r)
        value, caption, damaged = repair_tile(r.snapshot)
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

    def _set_tile(self, tile, value: str, caption: str, colour: str = FG) -> None:
        val, cap = tile
        val.config(text=value, fg=colour)
        # What the tile has left beside the number.
        box = cap.master.master.winfo_width()
        if box <= 1:                # not laid out yet: a quarter of the window
            box = self._window_width() // 4 - 2 * self._pad(8)
        # `_tile`'s own gaps: 3 either side, 12 between. More than that kept
        # back put the LAP of 34.0 IF EXTRA LAP on a third line.
        room = box - val.winfo_reqwidth() - self._pad(20)
        # Too long for one line: broken where the ">" is, not mid-phrase.
        if tkfont.Font(font=cap.cget("font")).measure(caps(caption)) > room:
            caption = caption.replace("  >  ", "\n")
        cap.config(text=caption, wraplength=max(room, int(90 * self.ui_scale)))

    def _blank(self, status: str) -> None:
        """Nothing worth showing yet: dashes everywhere, and why."""
        self._show_split(False)
        self.lbl_context.config(text="WAITING", fg=DIM)
        self.lbl_add.config(text="--", fg=DIM)
        self.lbl_litres.config(text="")
        self.lbl_laps.config(text="")
        self.lbl_tag.config(text="", fg=DIM)       # no plan, no fill to name
        self._pill(self.lbl_risk, "", DIM)
        self._set_waiting(status)
        self._show_live(False)
        self._set_advice(None, status)
        self._set_tile(self.tile_laps, "--", FLAG_CAPTION, DIM)
        self._set_tile(self.tile_stay, "--", FUEL_CAPTION, DIM)
        self._set_strategy(None, None)
        self._last_bar = None
        self.canvas.delete("all")

    def _render(self, r: Readout) -> None:
        self._set_lane(r)
        if not r.ok or r.plan is None:
            self._blank(r.status)
            # While waiting, the source is worth knowing; once live it is not.
            self._set_status(r.alert or r.source)
            return

        p, e = r.plan, r.estimate
        self._show_live(True)
        word, why = risk_label(p)

        tip = advice(p, e.fuel_ratio, r.split_threshold,
                     "L" if getattr(e, "limit_unit", "") == "L" else "%")
        self._show_split(tip.split and not r.pit_stop)
        # The pill and the LAPS TO FLAG tile both say how sure the lap count
        # is, so both take its colour - never the advice band's.
        count_colour = pill_colour(p)

        # The level to fill TO - what the pit menu asks for - not the add.
        # Green because taking it is safe - unless the tank cannot hold what
        # safe would need, in which case it is the maximum, and red. With no
        # stop left it is a different thing: the energy the rest of the race
        # costs, labelled so it is not read as a level to set in a menu.
        headline = tip.take if tip.take is not None else p.fill_to
        if tip.to_finish:
            col, tag = SAFE, "NEED TO FINISH"
        elif tip.level == "risk":
            col, tag = BAD, "MAX - FILL TO"
        elif p.recommended_limited and p.is_last_stop:
            # Full, and one lap short of safe if you come in now.
            col, tag = RISKY, "RISKY - FILL TO"
        else:
            # SAFE is a promise about the flag; a tank that does not reach it
            # makes none.
            col = SAFE
            tag = "SAFE - FILL TO" if p.is_last_stop else "FILL TO"
        unit = fill_unit(e)
        self.lbl_unit.config(text=unit)
        self.lbl_unit_risky.config(text=unit)
        self.lbl_tag.config(text=tag, fg=col)
        self.lbl_add.config(text=fill_percent(headline), fg=col)
        self.lbl_litres.config(text=fill_second_line(headline, e) or "", fg=col)
        self.lbl_laps.config(
            # With no stop left it would only repeat the LAPS TO FLAG tile.
            # A full tank that cannot hold the extra lap does not claim it.
            text="" if tip.to_finish else
            f"{laps_likely_text(p) if p.recommended_limited else to_run_text(p)}"
            f" laps", fg=col)
        if tip.split:
            # With a stop: the gamble. Without: what the extra lap would cost.
            other = tip.risky
            self.lbl_tag_risky.config(text="IF EXTRA LAP" if tip.to_finish
                                      else "RISKY - FILL TO")
            self.lbl_add_risky.config(text=fill_percent(other), fg=RISKY)
            self.lbl_litres_risky.config(
                text=fill_second_line(other, e) or "", fg=RISKY)
            self.lbl_laps_risky.config(
                text="" if tip.to_finish else f"{laps_likely_text(p)} laps",
                fg=RISKY)
        self._set_context(r, p, tip)
        self._pill(self.lbl_risk, word, count_colour)

        self._set_advice(tip, plan=p)
        call = box_call(r) if r.pit_stop else pit_call(p, e)
        if call:
            self.lbl_advice.config(text=call)
        if burn_too_high(p, e):
            # The band is the call: "NO STOP NEEDED" beside a red BURN TOO
            # HIGH would be two answers to one question.
            self.lbl_advice.config(text="SAVE FUEL TO REACH THE FLAG")
        self._set_strategy(p, e)

        # The count to expect, as on the bar's marker, with the other one
        # under it. It was the other way round, and 9.0 in big type beside
        # EXTRA LAP UNLIKELY read as a contradiction (the owner, 15 Dec 2026).
        caption = FLAG_CAPTION
        if p.recommended_laps > p.laps_to_flag and p.distribution_available:
            # Covered without odds of one: it is the tyres or the repair not
            # being done, which brings you back out a lap sooner.
            why = "EXTRA LAP" if p.extra_lap_probability > 0 else "SHORT STOP"
            caption = f"LAPS TO RUN\n{to_run_text(p)} IF {why}"
        self._set_tile(self.tile_laps, laps_likely_text(p), caption, count_colour)
        stay = p.laps_can_stay_out
        # In the pits the number is held from the way in, so its name is too:
        # the hose can change which of the two is short.
        if not r.pit_stop:
            self._limit_name = limit_name(e)
        g_ = getattr(p, "strategy", None)
        only_saving = g_ is not None and g_.only_if_saving
        if stay < 0.05 and (only_saving or not p.finishes_on_this_tank):
            # No caption: it says it all, and fills a quarter of the row.
            self._set_tile(self.tile_stay, "PIT NOW", "", BAD)
        else:
            self._set_tile(self.tile_stay, fuel_laps_text(p),
                           FUEL_CAPTION.replace("FUEL", self._limit_name),
                           fuel_colour(p, r.pit_stop))

        self._draw_bar(p, e)
        # Warnings only: a clean run shows no strip at all.
        self._set_status(r.alert)

    def _set_context(self, r: Readout, p, tip) -> None:
        """Which stop the number is for, in the card's own headline."""
        g = getattr(p, "strategy", None)
        if r.pit_stop:
            # Held from pit entry: fill to this, whatever else moves.
            self.lbl_context.config(text="IN THE PITS", fg=FG)
            unit = fill_unit(r.estimate).replace(" VE", "").replace(" TANK", "%")
            self.lbl_laps.config(
                text=f"in tank {r.pit_level:.0f}{'' if unit == '%' else ' '}{unit}",
                fg=FG)
        elif tip.to_finish and g is not None and g.only_if_saving:
            # True only at the saving burn: a condition, in strategy blue.
            self.lbl_context.config(text="NO STOP IF YOU SAVE", fg=STRAT)
        elif tip.to_finish:
            self.lbl_context.config(text="NO STOP LEFT", fg=SAFE)
        elif not p.is_last_stop:
            left = g.stops_left if g else 2
            if left > 1:
                title, text = "NEXT STOP", f"full tank + {left - 1} more"
            else:
                # One stop left, but not this early: the number is for coming
                # in now, the planned stop is on the other card. NEXT STOP
                # with 100% read as that plan (the owner, 15 Dec 2026).
                e, k = r.estimate, p.laps_before_stop
                title = ("IF YOU STOP NOW" if k <= 1 else
                         f"IF YOU STOP LAP {lap_number(e, k)}")
                text = ("pit window not open yet"
                        if p.earliest_last_stop is None else
                        f"pit window opens lap {lap_number(e, p.earliest_last_stop)}")
            self.lbl_context.config(text=title, fg=FG)
            self.lbl_laps.config(text=text, fg=DIM)
        elif g is not None and g.if_now is not None:
            # The window is open, but the planned stop is later.
            self.lbl_context.config(text="IF YOU STOP NOW", fg=FG)
        else:
            self.lbl_context.config(text="LAST STOP", fg=SAFE
                                    if tip.level != "risk" else BAD)

    # -- the strategy card ---------------------------------------------------

    def _set_strategy(self, p, e) -> None:
        g = getattr(p, "strategy", None) if p is not None else None
        self._strategy_args = (p, e) if g is not None else None
        if g is None:
            self.lbl_stops.config(text="--", fg=DIM)
            self._pill(self.lbl_burn_mode, "", DIM)
            self.lbl_burn_delta.config(text="", fg=DIM)
            self.lbl_last_value.config(text="--", fg=DIM)
            self.lbl_last_unit.config(text="")
            self._pill(self.lbl_last_note, "", DIM)
            self.lbl_last_tag.config(fg=DIM)
            self._set_options(None)
            self.timeline.delete("all")
            self.gauge.delete("all")
            return
        self.lbl_stops.config(text=str(g.stops_left),
                              fg=STRAT if g.only_if_saving else
                              GOOD if g.stops_left == 0 else FG)
        self.lbl_stops_cap.config(text="STOP" if g.stops_left == 1 else "STOPS")
        self._set_burn(g, e)
        self._set_options(g)
        self._set_last_stop(g, e)
        self._redraw_strategy()

    def _redraw_strategy(self) -> None:
        if self._strategy_args is None:
            return
        p, e = self._strategy_args
        self._draw_timeline(p, e)
        self._draw_gauge(p.strategy, e)

    def _set_options(self, g) -> None:
        """Stops flat out, saving a lap a stint, saving two: blue where
        saving takes a stop away."""
        opts = getattr(g, "options", ()) if g is not None else ()
        # No stop left: there is nothing for the options to choose between,
        # and three cells of "0 STOPS" are only noise. Their room stays empty.
        if g is not None and g.stops_left == 0 and not g.following_save:
            if self.options_row.winfo_manager():
                self.options_row.grid_remove()
            return
        if not self.options_row.winfo_manager():
            self.options_row.grid()
        if not opts:
            for cell, cap, val in self.option_cells:
                cell.paint(fill=PANEL)
                for w in (cell.inner, cell.sep, cap, val):
                    w.config(bg=PANEL)
                cap.config(fg=DIM)
                cell.sep.config(fg=DIM)
                val.config(text="--", fg=DIM)
            return
        # The fastest is the one solid pill. Another that also takes a stop
        # away, but slower, keeps blue text. A save that takes no stop away
        # is no choice at all: grey text.
        flat = opts[0].stops
        for i, (cell, _, _) in enumerate(self.option_cells):
            # Fewer than three when the save limit allows fewer.
            if i < len(opts):
                cell.grid()
            else:
                cell.grid_remove()
        for i, ((cell, cap, val), o) in enumerate(zip(self.option_cells, opts)):
            cap.config(text=option_name(o))
            if i == g.best:
                bg, fg, cfg = STRAT, ON_COLOUR, ON_COLOUR
            elif o.save_laps and o.stops < flat:
                bg, fg, cfg = PANEL, STRAT, STRAT
            elif o.save_laps:
                bg, fg, cfg = PANEL, DIM, DIM
            else:
                bg, fg, cfg = PANEL, FG, FG
            cell.paint(fill=bg)
            for w in (cell.inner, cell.sep, cap, val):
                w.config(bg=bg)
            cap.config(fg=cfg)
            cell.sep.config(fg=cfg)
            # Two digits leave no room for the word: 24 hours ran off the card.
            val.config(text=f"{o.stops}" if flat >= 10 else
                       f"{o.stops} STOP" if o.stops == 1 else f"{o.stops} STOPS",
                       fg=fg)

    def _set_last_stop(self, g, e) -> None:
        ls = g.last_stop
        if ls is None:
            self.lbl_last_value.config(text="--", fg=DIM)
            self.lbl_last_unit.config(text="")
            self._pill(self.lbl_last_note, "NONE LEFT", DIM)
            self.lbl_last_tag.config(fg=DIM)
            return
        colour = SAFE if ls.is_next else FG
        self.lbl_last_value.config(text=fill_percent(ls.fill_to), fg=colour)
        self.lbl_last_unit.config(text=fill_unit(e))
        self.lbl_last_tag.config(fg=SAFE if ls.is_next else DIM)
        if ls.is_next:
            self._pill(self.lbl_last_note, "THIS STOP", SAFE)
        else:
            self._pill(self.lbl_last_note,
                       f"~ LAP {lap_number(e, ls.crossing)}", DIM)

    def _set_burn(self, g, e) -> None:
        target, mode = g.target_per_lap
        if burn_too_high(self._strategy_args[0], e):
            # Red: at this burn the tank does not reach the flag.
            self._pill(self.lbl_burn_mode, "BURN TOO HIGH", BAD)
        elif mode == "save":
            self._pill(self.lbl_burn_mode, fastest_title(g), STRAT)
        elif mode == "hold":
            # Before "flat out is fastest": one stop more is close, and that
            # warning must not be hidden behind a strategy call.
            self._pill(self.lbl_burn_mode, "HOLD THE BURN", RISKY)
        elif g.options and g.options[-1].stops < g.options[0].stops:
            # Saving could take a stop away, but costs more than it gains.
            self._pill(self.lbl_burn_mode, fastest_title(g), FG)
        elif mode == "plan":
            # Nothing to say, so no pill. It read BURN / LAP, the one pill
            # that named its gauge instead of a state (the owner, 16 Dec 2026).
            self._pill(self.lbl_burn_mode, "", DIM)
        else:
            self._pill(self.lbl_burn_mode, "FUEL TO SPARE", GOOD)
        last = getattr(e, "limit_last_lap", None)
        by = stint_limit(e)
        if by is not None and by.by_fuel:
            # Fuel limits this stint: the lap and the target in litres.
            last = getattr(e, "fuel_last_lap", None)
            target = target * by.burn_ratio
        if last is None or not target or burn_to_spare(
                self._strategy_args[0], e):
            self.lbl_burn_delta.config(text="", fg=DIM)
            return
        delta = last - target
        arrow = UP if delta > 0 else DOWN
        self.lbl_burn_delta.config(
            text=f"{arrow} {abs(delta):.2f}",
            fg=self._burn_colour(mode, delta, target))

    @staticmethod
    def _burn_colour(mode: str, delta: float, target: float) -> str:
        """Under the target is good news; over it is as bad as the target
        is binding: a stop lost (save), a stop added (hold), the flag not
        reached (free: the last stint's limit), fuel at the stop (plan)."""
        if delta <= 0.005 * target:
            return GOOD
        return {"save": BAD, "hold": BAD, "free": BAD, "plan": RISKY}.get(mode, FG)

    def _draw_timeline(self, p, e) -> None:
        """Now on the left, the flag on the right, a pin for every stop."""
        g = p.strategy
        c = self.timeline
        c.delete("all")
        w = c.winfo_width()
        if w <= 1:
            w = int(self.stops_band.winfo_width() * 0.85) or 600
        s = self.ui_scale
        # Wide enough on the left for NOW, centred under the start.
        pad = max(int(10 * s), self.f_mid.measure("NOW") // 2 + 2)
        frac = float(getattr(e, "my_fraction", 0.0) or 0.0)
        flag = max(g.flag_laps - frac, 0.5)

        # Room on the right for the chequer and the flag's lap number.
        # Measured, not guessed: a fixed 46 px let a three-digit lap, in the
        # dash screen's bigger type, run off the edge.
        flag_text = str(lap_number(e, g.flag_laps))
        sq = max(4, int(7 * s))             # a 4 x 4 chequer, seen at a glance
        # The number sits centred UNDER the chequer (the owner, 14 Dec 2026), as
        # NOW does under the start, so the room is for whichever is wider.
        right = (int(6 * s) + 2 * sq
                 + max(2 * sq, self.f_mid.measure(flag_text) // 2 + 1) + 2)

        def x_at(dist: float) -> float:
            return pad + (w - pad - right) * min(max(dist / flag, 0.0), 1.0)

        # The line sits low enough for a whole pin above it: head and stem
        # stay inside the canvas, so never across the card's top edge
        # (the owner saw exactly that in the mock-up).
        mid, bar = self.line_y, self.line_w
        r = max(8, int(18 * s))
        head = r + 1
        # Clear of the NOW dot, which hangs a bar-width below the line.
        under = mid + bar + int(1 * s)
        x0, x1 = x_at(0.0), x_at(flag)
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
        c.create_oval(x0 - bar, mid - bar, x0 + bar, mid + bar, fill=FG,
                      outline="")
        stops = list(g.stop_laps)
        # The lap the window opens on, unless it is open (NOW says that) or is
        # one lap only (the pin says that). It keeps left of the pin's number,
        # and goes without when that leaves it no room.
        opens_at = None
        if window is not None and 1 < window[0] < window[1]:
            opens_text = str(lap_number(e, window[0]))
            half = self.f_mid.measure(opens_text) / 2
            opens_at = opens
            if stops:
                opens_at = min(opens_at, x_at(stops[0] - frac) - half - int(10 * s)
                               - self.f_mid.measure(str(lap_number(e, stops[0]))) / 2)
            if opens_at - half < 0:
                opens_at = None
            else:
                c.create_text(opens_at, under, text=opens_text, fill=SAFE,
                              font=self.f_mid, anchor="n", tags="window_lap")
        # NOW gives way to a pin on top of it, or to the window's lap: those
        # are the news.
        if not (any(x_at(k - frac) - x0 < 2 * pad for k in stops)
                or (opens_at is not None
                    and opens_at - half < x0 + pad + int(8 * s))):
            c.create_text(x0, under, text="NOW", fill=FAINT,
                          font=self.f_mid, anchor="n", tags="now")
        # The flag: a chequer.
        fx, fy = x1 + int(6 * s), mid - 2 * sq
        for i in range(4):
            for j in range(4):
                c.create_rectangle(fx + i * sq, fy + j * sq,
                                   fx + (i + 1) * sq, fy + (j + 1) * sq,
                                   fill=FG if (i + j) % 2 == 0 else ZONE_OFF,
                                   outline="")
        c.create_text(fx + 2 * sq, under, text=flag_text, fill=DIM,
                      font=self.f_mid, anchor="n", tags="flag_lap")
        last_is_next = g.last_stop is not None and g.last_stop.is_next
        # In a long race the pins run into each other (23 stops in 24 hours):
        # then only the next and the last keep their head and lap number, and
        # the stops between are ticks on the line.
        texts = [self.f_mid.measure(str(lap_number(e, k))) for k in stops]
        need = max([2 * r] + texts) + int(8 * s)
        at = [x_at(k - frac) for k in stops]
        room = (fx + 2 * sq - self.f_mid.measure(flag_text) / 2 - int(12 * s))
        crowded = any(b - a < need for a, b in zip(at, at[1:]))
        for i, k in enumerate(stops):
            x = at[i]
            is_last = i == len(stops) - 1
            if crowded and not is_last and (i > 0 or at[-1] - x < need):
                c.create_line(x, mid - bar, x, mid + bar, fill=DIM,
                              width=max(1, int(2 * s)), tags="tick")
                continue
            colour = (SAFE if last_is_next else FG) if is_last else DIM
            c.create_line(x, head, x, mid + bar / 2, fill=colour,
                          width=max(3, int(5 * s)))
            c.create_oval(x - r, head - r, x + r, head + r, fill=colour,
                          outline="", tags="pin")
            c.create_text(x, head, text="P", fill=ON_COLOUR,
                          font=self.f_pin)
            # A stop close to the flag: its lap number keeps clear of the
            # flag's, a little left of its pin.
            c.create_text(min(x, room - texts[i] / 2), under,
                          text=str(lap_number(e, k)),
                          # The window's last lap, in the window's colour.
                          fill=SAFE if window is not None and k == window[1]
                          else colour if is_last else DIM,
                          font=self.f_mid, anchor="n", tags="stop_lap")

    def _gauge_sizes(self) -> tuple[int, int, int, int]:
        """Pointer, the room over the bar, the bar, the room under it. By the
        digits themselves: a line of type is half blank. With air round each
        of them: packed tight it could not be read (the owner, 16 Dec 2026)."""
        s = self.ui_scale
        tri = int(9 * s)
        # On the dash the other gaps shrink to make room; here it is spent.
        air = int(13 * s / self.gaps)
        return (tri, self._cap_height(self.f_burn) + int(6 * s) + air + tri,
                int(24 * s), self._cap_height(self.f_cap) + int(12 * s))

    def _figure_foot(self) -> int:
        """The foot of the figures over the bar, in the gauge's own pixels."""
        tri, over, _, _ = self._gauge_sizes()
        return (over - tri - int(6 * self.ui_scale)
                + self.f_burn.metrics("descent"))

    def _draw_gauge(self, g, e) -> None:
        """The burn per lap: the target as a line, the last lap as a marker.

        Left of the line is under (green), right is over (red). Each number
        stands at its own mark: the last lap big above the bar, over its
        marker, the target small under its line (the owner, 16 Dec 2026). It was
        one line of text with both in it, which had to be read. The unit is
        that of whatever limits the stint: `TARGET 3.10 %VE`, or in yellow
        `TARGET 3.05 L FUEL`.
        """
        c = self.gauge
        c.delete("all")
        target, mode = g.target_per_lap
        if not target:
            return
        w = c.winfo_width()
        if w <= 1:
            w = int(self.strat.winfo_width() * 0.9) or 400
        h = c.winfo_height()
        if h <= 1:
            h = int(c.cget("height"))
        s = self.ui_scale
        pad = int(6 * s)
        last = getattr(e, "limit_last_lap", None)
        # Which of the two runs out first, and so which the gauge is in:
        # with fuel the limit, target, average and needle are all litres.
        by = stint_limit(e)
        fuel_limits = by is not None and by.by_fuel
        if fuel_limits:
            last = getattr(e, "fuel_last_lap", None)
            target = target * by.burn_ratio
        span = target * 0.08
        if last is not None:
            # A lap far off the target stretches the scale, so that its
            # figure stays clear of the difference at the end of the bar.
            # The same both ways: the target line keeps the middle.
            half_bar = w / 2 - pad
            taken = (self.f_burn.measure(f"{UP} {abs(last - target):.2f}")
                     + self.f_burn.measure(f"{last:.2f}") / 2 + int(14 * s))
            reach = min(max(1 - taken / half_bar, 0.3), 0.8)
            span = max(span, abs(last - target) / reach)
        lo, hi = target - span, target + span

        def x_at(v: float) -> float:
            return pad + (w - 2 * pad) * (min(max(v, lo), hi) - lo) / (hi - lo)

        # Last lap, marker, bar, target - from the top down, never centred in
        # or grown into spare height: the bar is the same size in the same
        # place always (the owner, 16 Dec 2026), and used to shift with every
        # warning.
        tri, over, bar, below = self._gauge_sizes()
        top = over
        xt = x_at(target)
        # Coloured in every mode: on the last stint the line is the most the
        # finish allows, so right of it really is red. (It was grey with fuel
        # to spare while the line was only your own average.)
        # No UNDER / OVER words (the owner, 14 Dec 2026): green and red say it.
        zone_bar(c, pad, top, w - pad, top + bar,
                 [(xt, ZONE_GOOD), (w - pad, ZONE_BAD)])
        c.create_line(xt, top, xt, top + bar + int(4 * s), fill=FG,
                      width=max(2, int(4 * s)))
        unit = getattr(e, "limit_unit", "%VE")
        if fuel_limits:
            per = "L FUEL"                  # yellow: fuel is not meant to run out
        else:
            per = {"%VE": "%VE", "L": "L"}.get(unit, "% TANK")
        if not burn_to_spare(self._strategy_args[0], e):
            c.create_text(xt, top + bar + below + self.f_cap.metrics("descent"),
                          text=f"TARGET {target:.2f} {per}", anchor="s",
                          fill=WARN if fuel_limits else FG, font=self.f_cap,
                          tags="target")
        # The last lap, in the colour of the verdict: a needle through the
        # bar, a pointer on top of it and the figure over that.
        if last is not None:
            xl = x_at(last)
            colour = self._burn_colour(mode, last - target, target)
            c.create_line(xl, top, xl, top + bar, fill=colour,
                          width=max(2, int(4 * s)))
            c.create_polygon(xl, top + int(2 * s), xl - tri, top - tri,
                             xl + tri, top - tri, fill=colour, outline="",
                             tags="needle")
            text = f"{last:.2f}"
            # Whole, even for a lap at the very end of the bar.
            half = self.f_burn.measure(text) / 2
            c.create_text(min(max(xl, pad + half), w - pad - half),
                          self._figure_foot(), text=text, fill=colour, font=self.f_burn, anchor="s",
                          tags="last_lap")

    def _window_width(self) -> int:
        """The window's width, or the width it is about to be drawn at.

        Tk answers 1 until the window is mapped; wrapping a 24-point
        headline at what is left of that once the chance cell is taken away
        puts one word on each line and asks for a band a metre tall.
        """
        w = self.winfo_width()
        return w if w > 1 else self.win_w

    def _set_advice(self, tip, waiting_text: str = "waiting for telemetry",
                    plan=None) -> None:
        # wraplength must be set on EVERY path. Tk measures it in pixels, so a
        # label left at a small value renders one character per line - which is
        # how "waiting for telemetry" once came out stacked vertically.
        # The text column wraps around the cell, not across it.
        width = wrap_width(self._window_width()) - self.cell_size - 16
        if tip is None:
            self._paint_advice(DIM, waiting_text, "--", width)
            return
        # The why is not shown: the headline and the number say what to do,
        # and a paragraph is not read at a glance.
        # The chance of an extra lap is shown whenever it is known, in the
        # lap-count pill's colour - so pill, LAPS TO FLAG, this number and
        # the bar's marker always agree. It used to read "--" whenever the
        # band said NOT THE LAST STOP, while the pill showed the odds.
        if plan is None:
            chance, colour = tip.chance_text, LEVEL_COLOUR[tip.level]
        elif plan.distribution_available:
            chance = chance_label(plan.extra_lap_probability)
            colour = pill_colour(plan)
        else:
            chance, colour = "--", FG
        self._paint_advice(colour, tip.headline, chance, width)

    def _paint_advice(self, level_colour, headline, chance,
                      width: Optional[int] = None) -> None:
        if width is None:
            width = wrap_width(self._window_width()) - self.cell_size - 16
        # Prose stays neutral; the number carries the colour.
        self.lbl_advice.config(text=headline, fg=FG, wraplength=width)
        font = self.f_chance if len(chance) <= 3 else self.f_chance_narrow
        self.lbl_chance.config(text=chance, fg=level_colour, font=font)

    def _redraw_bar(self) -> None:
        if self._last_bar is not None:
            self._draw_bar(*self._last_bar)

    def _bar_shade(self, w: int, h: int) -> tk.PhotoImage:
        """The bar's colours, made once per size: green on the left, yellow, and
        red on the right, where the extra lap is (the owner, 16 Dec 2026)."""
        shade = getattr(self, "_shade", None)
        if shade is None or (shade.width(), shade.height()) != (w, h):
            stops = ((0.0, ZONE_GOOD), (0.5, ZONE_MID), (1.0, ZONE_BAD))
            row = " ".join(blend(stops, x / max(w - 1, 1)) for x in range(w))
            shade = tk.PhotoImage(master=self, width=w, height=h)
            shade.put(" ".join(["{" + row + "}"] * h))
            self._shade = shade
        return shade

    def _draw_bar(self, plan, est) -> None:
        """Where your finish sits between one lap more and one lap fewer.

        The dot is you. Laid out as a number line (the owner, 14 Dec 2026):
        fewer laps on the left, more on the right. The RIGHT end is the
        leader's flag coming late enough to send you round again; the LEFT
        end is it coming early enough to save you a lap - the lap your fuel is then carried for and never
        driven. Each end says so in words, with the seconds it would take:
        "knife edge" and "lap wasted" said the same thing and nobody could
        tell what.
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
        top, h = int(4 * sc), max(10, int(30 * sc))
        end = plan.race_end
        lap = est.my_pace or 1.0
        if end.i_am_leader:
            # The leader-later/earlier tiles used to say "you lead"; the bar
            # says it now that they are gone.
            c.create_text(w / 2, top + h / 2,
                          text=("YOU LEAD - THE RACE ENDS ON YOUR FLAG"
                                if est.i_am_leader else
                                "YOU LEAD AT THE END - THE FLAG IS YOURS"),
                          fill=DIM, font=self.f_cap, tags="lead")
            return

        frac = margin_position(end.buffer, lap)
        # Too far out to call the lap count: the pill says LAP COUNT ESTIMATED
        # and EXTRA LAP shows "--", so the bar shows no position or lap
        # counts either - a grey bar, saying the same.
        callable_ = plan.distribution_available
        # The zone names sit outside the bar's ends, where the marker can
        # never cover them.
        mid = top + h / 2
        c.create_text(2, mid, text="\u22121 LAP",
                      fill=GOOD if callable_ else DIM, anchor="w",
                      font=self.f_cap, tags="minus")
        c.create_text(w - 2, mid, text="+1 LAP", fill=BAD if callable_ else DIM,
                      anchor="e", font=self.f_cap, tags="plus")
        label = self.f_cap.measure("\u22121 LAP") + int(10 * sc)
        x0, x1 = label, w - label
        if not callable_:
            zone_bar(c, x0, top, x1, top + h, [(x1, ZONE_OFF)])
            c.create_text((x0 + x1) / 2, mid, text="TOO EARLY TO TELL",
                          fill=FG, font=self.f_cap, tags="early")
            return
        r = max(8, int(17 * sc))
        # As wide as the count on it needs: "16.8" does not fit a circle.
        here = laps_likely_text(plan)
        rx = max(r, self.f_cap.measure(here) // 2 + int(9 * sc))
        # The marker stays whole inside the bar, even hard against an end.
        # `frac` runs from the +1 end (0) to the -1 end (1): mirrored here.
        x = min(max(x1 - frac * (x1 - x0), x0 + rx), x1 - rx)
        # The further right, the nearer to being sent round again; the far
        # left is a lap saved. It shades from one to the other: there were
        # three zones with an edge at 18%, and nothing happens at an edge
        # (the owner, 16 Dec 2026).
        c.create_image(x0, top, anchor="nw", tags="shade",
                       image=self._bar_shade(int(x1 - x0), int(h)))
        # You: a marker through the bar in the colour of the lap-count pill -
        # how likely the extra lap is, not merely where you sit. A marker in
        # the red zone at a 2% chance read as danger the rest of the screen
        # did not see.
        colour = pill_colour(plan)
        c.create_oval(x - rx, mid - r, x + rx, mid + r, fill=colour, outline=BG,
                      width=max(2, int(3 * sc)), tags="you")
        # The laps you are expected to run, on the marker itself: with the
        # counts either side underneath, no sum to do in your head.
        c.create_text(x, mid, text=here, fill=BG, font=self.f_cap,
                      tags="likely")
        y = top + h + int(18 * sc)
        more = f"{laps_text(plan, plan.laps_to_flag + 1)} LAPS"
        fewer = f"{laps_text(plan, plan.laps_to_flag - 1)} LAPS"
        # Practice and qualifying have no leader: it is your own pace, over
        # what is left, that moves you across the line in time or not.
        timed = end.on_the_clock
        later = (f"{more} IF YOU GAIN {end.buffer:.0f}s  \u25b6"
                 if timed else
                 f"{more} IF LEADER "
                 f"{end.buffer:.0f}s LATER  \u25b6")
        save = end.save_lap_threshold
        earlier = ("\u25c0  NO FEWER LAPS POSSIBLE" if save == float("inf")
                   else f"\u25c0  {fewer} IF YOU LOSE "
                        f"{save:.0f}s" if timed
                   else f"\u25c0  {fewer} IF LEADER "
                        f"{save:.0f}s EARLIER")
        c.create_text(2, y, text=earlier, anchor="w", font=self.f_cap,
                      fill=DIM, tags="earlier")
        c.create_text(w - 2, y, text=later, anchor="e", font=self.f_cap,
                      fill=DIM, tags="later")


def fuel_colour(plan, in_pits: bool = False) -> str:
    """LAPS OF FUEL against the flag (the owner, 15 Dec 2026).

    Green: at least a lap to spare. Yellow: it reaches, with less than that -
    the point where the burn pill says HOLD THE BURN. Red: up to a lap short,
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

    It used to borrow the advice band's level, so LAP COUNT SURE went grey
    whenever the band said NOT THE LAST STOP - the same certainty in two
    colours (the owner, 14 Dec 2026). The LAPS TO FLAG tile uses it too."""
    if not plan.distribution_available:
        return DIM                                   # LAP COUNT ESTIMATED
    if plan.extra_lap_probability <= 0.0:
        return SAFE                                  # LAP COUNT SURE
    # An extra lap is on the cards: red only if the tank cannot carry it.
    # at the planned stop either - not just if you came in right now.
    return BAD if (plan.recommended_limited
                   and not getattr(plan, "waiting_covers", False)) else RISKY


def cfg_source_is_sim(cfg: Config) -> bool:
    return cfg.source == "sim"


def run_window(cfg: Config, stop_in: int = 1,
               config_path: Optional[str] = None) -> int:
    # Before any window exists, and before anything asks how big the screen
    # is: both answers are wrong once Tk has started.
    make_process_dpi_aware()
    target = choose_display(displays(), cfg.screen)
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
    x, y = (target[0], target[1]) if target is not None else saved_xy
    app.geometry(f"{app.win_w}x{app.win_h}"
                 + (f"+{x}+{y}" if x is not None and y is not None else ""))
    app.mainloop()
    return 0
