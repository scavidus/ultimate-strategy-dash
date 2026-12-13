"""The overlay window.

Built to be read in the fraction of a second you can spare on a straight.
Three questions get the big type, because they are what a race is decided
on: what to fill to at THIS stop (left), and - on the right - how many stops
are left, whether saving fuel takes one away, and what the LAST stop will
need. Everything else is a row of tiles, one line of advice, and a bar. The
small print exists but is hidden until you ask for it with `d`.
"""
from __future__ import annotations

import math
import sys
import tkinter as tk
from tkinter import font as tkfont
from typing import Optional

from .app import Engine, Readout
from .config import Config
from .render import (advice, detail_lines, fill_percent, fill_second_line,
                     fill_unit, laps_covered_text, laps_likely_text,
                     margin_position, risk_label, stay_out_text,
                     strategy_view, to_run_text, wrap_width)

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


BG = "#0a0d12"          # the window
PANEL = "#121721"       # cards: the fill, the strategy, the advice band
TILE = "#151b26"        # the stat tiles
EDGE = "#232c3a"        # a card's hairline border
FG = "#e9eef4"          # numbers and prose
DIM = "#8592a3"         # captions
FAINT = "#566275"       # what is there but not to be read at speed
ACCENT = "#ffc53d"
GOOD = "#3ddc84"
WARN = "#fbbf24"
BAD = "#ff5c5c"
STRAT = "#5aa9ff"       # strategy: a stop that saving fuel can take away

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

LEVEL_COLOUR = {
    "ok": GOOD,
    "covered": RISKY,
    "risk": BAD,
    "info": FG,
}

# Tinted backgrounds for the pills and the highlighted strategy section: the
# colour at about an eighth of its strength over the card.
TINT = {GOOD: "#132a20", RISKY: "#2e2614", BAD: "#2f1618", STRAT: "#11233a",
        DIM: "#1a202b", FG: "#1a202b"}

SAVE_COLOUR = {"save": STRAT, "hold": RISKY, "impossible": DIM,
               "none": DIM, "done": DIM}


def pick_family(preferred: tuple[str, ...], fallback: str = "Segoe UI") -> str:
    """The first of these fonts Tk can find: Bahnschrift is Windows 10+."""
    try:
        have = set(tkfont.families())
    except tk.TclError:
        return fallback
    return next((f for f in preferred if f in have), fallback)


class Overlay(tk.Tk):
    def __init__(self, cfg: Config, stop_in: int = 1,
                 config_path: Optional[str] = None, autostart: bool = True) -> None:
        super().__init__()
        self.cfg = cfg
        self.config_path = config_path
        self.engine = Engine(cfg)
        self.engine.laps_before_stop = stop_in
        self.connected = False
        self._drag = (0, 0)

        self.title("LMU Fuel")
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

        def font(family, size, bold=False):
            return tkfont.Font(family=family, size=max(6, int(size * s)),
                               weight="bold" if bold and family == txt else "normal")

        self.f_huge = font(num, 90)
        self.f_huge_split = font(num, 70)
        self.f_unit = font(num, 22)
        self.f_litres = font(num, 22)
        self.f_laps = font(num, 22)
        self.f_tag = font(num, 14)
        self.f_context = font(num, 22)
        self.f_chance = font(num, 56)
        # For a four-character value such as "100%", which would not fit.
        self.f_chance_narrow = font(num, 44)
        self.f_sub = font(txt, 13)
        self.f_advice = font(num, 19)
        self.f_advice_sub = font(txt, 13)
        self.f_tile_val = font(num, 28)
        self.f_tile_cap = font(txt, 10)
        self.f_small = font(txt, 11)
        self.f_chip = font(num, 12)
        self.f_brand = font(num, 13)
        self.f_section = font(num, 11)
        self.f_strat_big = font(num, 34)
        self.f_strat_title = font(num, 16)
        self.f_strat_line = font(txt, 12)
        self.f_strat_note = font(txt, 10)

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
        out = tuple(max(1, round(v * self.ui_scale)) if v else 0 for v in values)
        return out[0] if len(out) == 1 else out

    def _card(self, parent, bg=PANEL) -> tk.Frame:
        """A panel with a hairline edge: depth without a drop shadow."""
        return tk.Frame(parent, bg=bg, highlightthickness=1,
                        highlightbackground=EDGE, highlightcolor=EDGE)

    def _label(self, parent, text="", font=None, fg=FG, bg=PANEL, **kw):
        return tk.Label(parent, text=text, font=font or self.f_small, fg=fg,
                        bg=bg, **kw)

    def _build(self) -> None:
        # Status strip: only for things worth warning about. It is packed
        # first so it keeps the bottom edge, and hidden altogether when there
        # is nothing to say - a strip that always shows something teaches you
        # to stop reading it.
        self.foot = tk.Frame(self, bg=PANEL)
        self.foot.pack(fill="x", side="bottom")
        self.lbl_status = tk.Label(self.foot, text="", bg=PANEL, fg=WARN,
                                   font=self.f_small, anchor="w", justify="left")
        self.lbl_status.pack(fill="x", padx=self._pad(14), pady=self._pad(4))
        self._status_shown = True

        self._build_header()

        # Where you sit between a knife edge and a wasted lap, along the
        # bottom. Packed from the bottom so a tall header can never push it
        # off the window - the packer starves whichever widget comes last.
        self.canvas = tk.Canvas(self, height=int(40 * self.ui_scale), bg=BG,
                                highlightthickness=0)
        self.canvas.pack(fill="x", side="bottom",
                         padx=self._pad(16), pady=self._pad(2, 8))
        self._last_bar = None
        self.canvas.bind("<Configure>", lambda e: self._redraw_bar())

        # The small print, off by default. `d` toggles it.
        self.details = tk.Frame(self, bg=BG)
        self.lbl_detail = tk.Label(self.details, text="", bg=BG, fg=DIM,
                                   font=self.f_small, anchor="w", justify="left")
        self.lbl_detail.pack(fill="x", padx=self._pad(16), pady=self._pad(0, 4))

        self._build_advice()
        self.advice_box.pack(fill="x", side="bottom",
                             padx=self._pad(12), pady=self._pad(0, 8))
        self._apply_details_visibility()

        # The two cards and the tile row. Packed last, so it is handed what
        # the fixed strips did not take rather than being allowed to squeeze
        # them. `uniform` is what makes the columns an actual three-to-two
        # split: weights alone only divide what is left over.
        self.main = tk.Frame(self, bg=BG)
        self.main.columnconfigure(0, weight=3, uniform="main")
        self.main.columnconfigure(1, weight=2, uniform="main")
        self.main.rowconfigure(0, weight=1)
        self._build_fill_card()
        self._build_strategy_card()
        self._build_tiles()
        self.main.pack(fill="both", expand=True, padx=self._pad(8))

    def _build_header(self) -> None:
        bar = tk.Frame(self, bg=PANEL)
        bar.pack(fill="x")
        self.title_bar = bar
        tk.Frame(bar, bg=STRAT, width=self._pad(4)).pack(side="left", fill="y")
        self._label(bar, "LMU FUEL", self.f_brand, FG).pack(
            side="left", padx=self._pad(12, 8), pady=self._pad(7))
        if cfg_source_is_sim(self.cfg):
            tk.Label(bar, text="  PRACTICE - SIMULATED RACE  ", bg=BAD,
                     fg="#1a0d0f", font=self.f_chip).pack(
                side="left", padx=self._pad(4), pady=self._pad(6))
        # How settled the lap count is, as a pill: tinted to its colour.
        self.lbl_risk = tk.Label(bar, text="", bg=PANEL, fg=DIM, font=self.f_chip,
                                 padx=self._pad(10), pady=self._pad(2))
        self.lbl_risk.pack(side="left", padx=self._pad(6))
        close = self._label(bar, "✕", self.f_small, DIM, cursor="hand2")
        close.pack(side="right", padx=self._pad(12))
        close.bind("<Button-1>", lambda e: self._quit())
        # The pit lane time actually in force, always on screen: it is worth
        # tens of seconds in the plan. Yellow when the track was not
        # recognised, because then the figure is a generic fallback.
        self.lbl_lane = self._label(bar, "", self.f_small, DIM)
        self.lbl_lane.pack(side="right", padx=self._pad(10))
        # Tyres at the stops ahead, when planned (key T).
        self.lbl_tyres = tk.Label(bar, text="", bg=PANEL, fg=FG,
                                  font=self.f_chip, padx=self._pad(8))
        self.lbl_tyres.pack(side="right", padx=self._pad(4))
        bar.bind("<Button-1>", self._drag_start)
        bar.bind("<B1-Motion>", self._drag_move)

    def _build_fill_card(self) -> None:
        """What to fill to at the stop in front of you - the number."""
        card = self._card(self.main)
        card.grid(row=0, column=0, sticky="nsew",
                  padx=self._pad(4), pady=self._pad(8, 4))
        self.fill_card = card
        # A stripe down the left edge in the colour of the call.
        self.fill_stripe = tk.Frame(card, bg=DIM, width=self._pad(5))
        self.fill_stripe.pack(side="left", fill="y")
        body = tk.Frame(card, bg=PANEL)
        body.pack(side="left", fill="both", expand=True,
                  padx=self._pad(18, 12), pady=self._pad(8, 6))
        self.head = body
        # Which stop this is, in words big enough to need no second look:
        # LAST STOP is the one the race is decided on.
        self.lbl_context = self._label(body, "WAITING", self.f_context, DIM,
                                       anchor="w")
        self.lbl_context.pack(anchor="w", fill="x")
        cols = tk.Frame(body, bg=PANEL)
        cols.pack(fill="both", expand=True, pady=self._pad(2, 0))

        def column(tag_text, colour):
            col = tk.Frame(cols, bg=PANEL)
            tag = self._label(col, tag_text, self.f_tag, colour, anchor="w")
            tag.pack(anchor="w")
            row = tk.Frame(col, bg=PANEL)
            row.pack(anchor="w")
            num = self._label(row, "--", self.f_huge, colour)
            num.pack(side="left")
            unit = self._label(row, "% VE", self.f_unit, DIM)
            # The top pad sits the unit on the number's baseline.
            unit.pack(side="left", padx=self._pad(8, 0), pady=self._pad(26, 0))
            litres = self._label(col, "", self.f_litres, colour, anchor="w")
            litres.pack(anchor="w")
            laps = self._label(col, "", self.f_laps, colour, anchor="w")
            laps.pack(anchor="w", pady=self._pad(2, 0))
            return col, tag, num, unit, litres, laps

        (self.col_safe, self.lbl_tag, self.lbl_add, self.lbl_unit,
         self.lbl_litres, self.lbl_laps) = column("SAFE  -  FILL TO", SAFE)
        self.col_safe.pack(side="left", fill="x", expand=True, anchor="n")
        # The second column appears only when the extra-lap odds are low
        # enough that the gamble is a real option: SAFE and RISKY side by
        # side, each with its litres and the laps it covers.
        (self.col_risky, self.lbl_tag_risky, self.lbl_add_risky,
         self.lbl_unit_risky, self.lbl_litres_risky,
         self.lbl_laps_risky) = column("RISKY  -  FILL TO", RISKY)
        self._split_shown = False

    def _build_strategy_card(self) -> None:
        """Stops left, a stop saved by saving fuel, the last stop's fill."""
        card = self._card(self.main)
        card.grid(row=0, column=1, sticky="nsew",
                  padx=self._pad(4), pady=self._pad(8, 4))
        self.strat = card
        body = tk.Frame(card, bg=PANEL)
        body.pack(fill="both", expand=True, padx=self._pad(16, 14),
                  pady=self._pad(8, 6))
        self._label(body, "STRATEGY", self.f_section, FAINT, anchor="w").pack(
            anchor="w")

        # 1. Pit stops left: a number and when the next one must come.
        row = tk.Frame(body, bg=PANEL)
        row.pack(fill="x", pady=self._pad(0, 4))
        self.lbl_stops = self._label(row, "--", self.f_strat_big, FG)
        self.lbl_stops.pack(side="left")
        txt = tk.Frame(row, bg=PANEL)
        txt.pack(side="left", fill="x", expand=True, padx=self._pad(12, 0))
        self._label(txt, "PIT STOPS LEFT", self.f_section, DIM, anchor="w").pack(
            anchor="w", fill="x")
        self.lbl_stops_note = self._label(txt, "", self.f_strat_note, DIM,
                                          anchor="w", justify="left")
        self.lbl_stops_note.pack(anchor="w", fill="x")

        # 2. Fuel save: tinted and striped in blue when it buys a stop.
        self.save_box = tk.Frame(body, bg=PANEL)
        self.save_box.pack(fill="x", pady=self._pad(0, 6))
        self.save_stripe = tk.Frame(self.save_box, bg=FAINT, width=self._pad(4))
        self.save_stripe.pack(side="left", fill="y")
        self.save_body = tk.Frame(self.save_box, bg=PANEL)
        self.save_body.pack(side="left", fill="x", expand=True,
                            padx=self._pad(10, 6), pady=self._pad(4))
        self.lbl_save_title = self._label(self.save_body, "FUEL SAVE",
                                          self.f_strat_title, DIM, anchor="w")
        self.lbl_save_title.pack(anchor="w", fill="x")
        self.lbl_save_line = self._label(self.save_body, "", self.f_strat_line,
                                         FG, anchor="w", justify="left")
        self.lbl_save_line.pack(anchor="w", fill="x")
        self.lbl_save_note = self._label(self.save_body, "", self.f_strat_note,
                                         DIM, anchor="w", justify="left")
        self.lbl_save_note.pack(anchor="w", fill="x")

        # 3. The last stop: what to fill to there, always on screen.
        last = tk.Frame(body, bg=PANEL)
        last.pack(fill="x", pady=self._pad(2, 0))
        self.last_stripe = tk.Frame(last, bg=FAINT, width=self._pad(4))
        self.last_stripe.pack(side="left", fill="y")
        lbody = tk.Frame(last, bg=PANEL)
        lbody.pack(side="left", fill="x", expand=True, padx=self._pad(10, 6))
        self.lbl_last_tag = self._label(lbody, "LAST STOP  -  FILL TO",
                                        self.f_section, DIM, anchor="w")
        self.lbl_last_tag.pack(anchor="w", fill="x")
        lrow = tk.Frame(lbody, bg=PANEL)
        lrow.pack(anchor="w")
        self.lbl_last_value = self._label(lrow, "--", self.f_strat_big, FG)
        self.lbl_last_value.pack(side="left")
        self.lbl_last_unit = self._label(lrow, "% VE", self.f_unit, DIM)
        self.lbl_last_unit.pack(side="left", padx=self._pad(6, 0),
                                pady=self._pad(12, 0))
        self.lbl_last_note = self._label(lbody, "", self.f_strat_note, DIM,
                                         anchor="w", justify="left")
        self.lbl_last_note.pack(anchor="w", fill="x")

    def _build_tiles(self) -> None:
        """Four things worth a glance, in a row under the cards."""
        tiles = tk.Frame(self.main, bg=BG)
        tiles.grid(row=1, column=0, columnspan=2, sticky="nsew",
                   pady=self._pad(4, 4))
        for col in range(4):
            tiles.columnconfigure(col, weight=1, uniform="tile")
        self.tile_laps = self._tile(tiles, 0, "LAPS TO FLAG")
        self.tile_stay = self._tile(tiles, 1, "CAN STAY OUT")
        self.tile_later = self._tile(tiles, 2, "LEADER LATER BY\n= one MORE lap")
        self.tile_earlier = self._tile(tiles, 3, "LEADER EARLIER BY\n= one FEWER lap")

    def _tile(self, parent, col, caption):
        box = tk.Frame(parent, bg=TILE, highlightthickness=1,
                       highlightbackground=EDGE, highlightcolor=EDGE)
        box.grid(row=0, column=col, sticky="nsew", padx=self._pad(4))
        val = tk.Label(box, text="--", bg=TILE, fg=FG, font=self.f_tile_val)
        val.pack(pady=self._pad(4, 0))
        # Captions wrap onto a second line rather than being cut off at the
        # tile edge; the width is refreshed on each render from the tile size.
        cap = tk.Label(box, text=caption, bg=TILE, fg=DIM, font=self.f_tile_cap,
                       justify="center", wraplength=int(200 * self.ui_scale))
        cap.pack(pady=self._pad(0, 5), padx=self._pad(6))
        return val, cap

    def _build_advice(self) -> None:
        """The call, in words, with the extra-lap odds in a cell of their own."""
        self.advice_box = tk.Frame(self, bg=BG)
        # Fixed size, as wide as the largest value needs, so the text column
        # wraps around it rather than the reverse.
        self.cell_w = int(220 * self.ui_scale)
        self.cell_h = int(112 * self.ui_scale)
        self.cell_size = self.cell_w          # what the text column yields to
        self.chance_cell = tk.Frame(self.advice_box, bg=PANEL,
                                    width=self.cell_w, height=self.cell_h,
                                    highlightthickness=1,
                                    highlightbackground=EDGE)
        self.chance_cell.pack_propagate(False)
        self.chance_cell.pack(side="right", padx=self._pad(8, 0))
        self._label(self.chance_cell, "EXTRA LAP", self.f_section, FAINT).pack(
            side="top", pady=self._pad(6, 0))
        self.lbl_chance = tk.Label(self.chance_cell, text="--", bg=PANEL, fg=FG,
                                   font=self.f_chance)
        self.lbl_chance.pack(expand=True)

        text_col = tk.Frame(self.advice_box, bg=PANEL, highlightthickness=1,
                            highlightbackground=EDGE)
        text_col.pack(side="left", fill="both", expand=True)
        self.advice_text_col = text_col
        self.lbl_advice = tk.Label(text_col, text="", bg=PANEL, fg=FG,
                                   font=self.f_advice, anchor="w", justify="left",
                                   wraplength=DEFAULT_WRAP)
        self.lbl_advice.pack(fill="x", padx=self._pad(14), pady=self._pad(10, 0))
        self.lbl_advice_why = tk.Label(text_col, text="", bg=PANEL, fg=DIM,
                                       font=self.f_advice_sub, anchor="w",
                                       justify="left", wraplength=DEFAULT_WRAP)
        self.lbl_advice_why.pack(fill="x", padx=self._pad(14), pady=self._pad(2, 10))

    def _show_split(self, on: bool) -> None:
        """Show or hide the RISKY column, and size the numbers to fit."""
        if on == self._split_shown:
            return
        self._split_shown = on
        font = self.f_huge_split if on else self.f_huge
        self.lbl_add.config(font=font)
        self.lbl_add_risky.config(font=font)
        if on:
            self.col_risky.pack(side="left", fill="x", expand=True, anchor="n")
        else:
            self.col_risky.pack_forget()

    def _apply_details_visibility(self) -> None:
        if self.cfg.show_details:
            # Bottom-packed, listed before the canvas: that puts it below the
            # bar and above the status strip.
            self.details.pack(fill="x", side="bottom", before=self.canvas)
        else:
            self.details.pack_forget()

    def _bind_keys(self) -> None:
        self.bind("<Key-plus>", lambda e: self._bump_stop(1))
        self.bind("<Key-equal>", lambda e: self._bump_stop(1))
        self.bind("<Key-minus>", lambda e: self._bump_stop(-1))
        self.bind("<Key-bracketright>", lambda e: self._bump_conf(0.02))
        self.bind("<Key-bracketleft>", lambda e: self._bump_conf(-0.02))
        self.bind("<Key-d>", lambda e: self._toggle_details())
        self.bind("<Key-l>", lambda e: self._cycle_leader_stops())
        self.bind("<Key-t>", lambda e: self._toggle_tyres())
        self.bind("<Key-q>", lambda e: self._quit())
        self.bind("<Escape>", lambda e: self._quit())
        self.protocol("WM_DELETE_WINDOW", self._quit)
        for widget in (self, self.lbl_add, self.lbl_laps):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)

    def _drag_start(self, event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event) -> None:
        self.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _bump_stop(self, delta: int) -> None:
        self.engine.laps_before_stop = max(1, self.engine.laps_before_stop + delta)

    def _bump_conf(self, delta: float) -> None:
        self.cfg.confidence = min(0.99, max(0.50, self.cfg.confidence + delta))

    def _toggle_details(self) -> None:
        self.cfg.show_details = not self.cfg.show_details
        self._apply_details_visibility()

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

    def _toggle_tyres(self) -> None:
        """Tyres at the stops ahead, or not. Your call, not the app's guess.

        Not persisted, for the same reason as L: it is a decision about this
        race, and a habit carried silently into the next one is how a stop
        gets planned fifty seconds long when it will be twenty.
        """
        self.engine.tyres = not self.engine.tyres

    def _quit(self) -> None:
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
            self.lbl_add.config(text="--", fg=BAD)
            self.lbl_laps.config(text="")
            self._set_advice(None, "no telemetry - is the game in a session?")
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
        self.lbl_status.config(text=text[:200])

    def _pill(self, label, text: str, colour: str) -> None:
        label.config(text=text, fg=colour,
                     bg=TINT.get(colour, PANEL) if text else PANEL)

    def _set_lane(self, r: Readout) -> None:
        """The lane time in force, in the title bar, whatever the state."""
        self._pill(self.lbl_tyres, ("TYRES " + r.tyre_text) if r.tyres else "", FG)
        if not r.pit_lane_text:
            self.lbl_lane.config(text="")
            return
        self.lbl_lane.config(
            text=("lane " + r.pit_lane_text) if r.pit_lane_known
            else ("lane " + r.pit_lane_text + " - track not recognised"),
            fg=DIM if r.pit_lane_known else WARN,
        )

    def _set_tile(self, tile, value: str, caption: str, colour: str = FG) -> None:
        val, cap = tile
        val.config(text=value, fg=colour)
        tile_w = cap.master.winfo_width()
        cap.config(text=caption, wraplength=max(tile_w - 12, int(160 * self.ui_scale)))

    def _blank(self, status: str) -> None:
        """Nothing worth showing yet: dashes everywhere, and why."""
        self._show_split(False)
        self.fill_stripe.config(bg=FAINT)
        self.lbl_context.config(text="WAITING", fg=DIM)
        self.lbl_add.config(text="--", fg=DIM)
        self.lbl_litres.config(text="")
        self.lbl_laps.config(text="")
        self.lbl_tag.config(text="SAFE  -  FILL TO", fg=DIM)
        self._pill(self.lbl_risk, "", DIM)
        self._set_advice(None, status)
        self._set_tile(self.tile_laps, "--", "LAPS TO FLAG", DIM)
        self._set_tile(self.tile_later, "--", "LEADER LATER BY\n= one MORE lap", DIM)
        self._set_tile(self.tile_earlier, "--", "LEADER EARLIER BY\n= one FEWER lap", DIM)
        self._set_tile(self.tile_stay, "--", "CAN STAY OUT", DIM)
        self._set_strategy(None, None)
        self.lbl_detail.config(text="")
        self._last_bar = None
        self.canvas.delete("all")

    def _render(self, r: Readout) -> None:
        self._set_lane(r)
        if not r.ok or r.plan is None:
            self._blank(r.status)
            # While waiting, the source is worth knowing; once live it is not.
            self._set_status(r.warnings[0] if r.warnings else r.source)
            return

        p, e, end = r.plan, r.estimate, r.plan.race_end
        word, why = risk_label(p)

        tip = advice(p, e.fuel_ratio, r.split_threshold,
                     "L" if getattr(e, "limit_unit", "") == "L" else "%")
        self._show_split(tip.split and not r.pit_stop)
        risk_colour = LEVEL_COLOUR[tip.level] if tip.level != "info" else DIM

        # The level to fill TO - what the pit menu asks for - not the add.
        # Green because taking it is safe - unless the tank cannot hold what
        # safe would need, in which case it is the maximum, and red. With no
        # stop left it is a different thing: the energy the rest of the race
        # costs, labelled so it is not read as a level to set in a menu.
        headline = tip.take if tip.take is not None else p.fill_to
        if tip.to_finish:
            col, tag = SAFE, "TO FINISH  -  NEED"
        elif tip.level == "risk":
            col, tag = BAD, "MAX  -  FILL TO"
        else:
            col, tag = SAFE, "SAFE  -  FILL TO"
        unit = fill_unit(e)
        self.lbl_unit.config(text=unit)
        self.lbl_unit_risky.config(text=unit)
        self.lbl_tag.config(text=tag, fg=col)
        self.lbl_add.config(text=fill_percent(headline), fg=col)
        self.lbl_litres.config(text=fill_second_line(headline, e) or "", fg=col)
        self.lbl_laps.config(
            text=(f"{to_run_text(p)} laps to run" if tip.to_finish
                  else f"{p.recommended_laps} laps"), fg=col)
        if tip.split:
            self.lbl_add_risky.config(text=fill_percent(p.fill_to_exact), fg=RISKY)
            self.lbl_litres_risky.config(
                text=fill_second_line(p.fill_to_exact, e) or "", fg=RISKY)
            self.lbl_laps_risky.config(text=f"{p.laps_to_flag} laps", fg=RISKY)
        self.fill_stripe.config(bg=col)
        self._set_context(r, p, tip)
        self._pill(self.lbl_risk, word, risk_colour)

        self._set_advice(tip)
        self._set_strategy(p, e)

        # The count the load is for, matching the headline, with the
        # distance under it to a tenth. When the expected count is lower it
        # is named too, rather than shown instead.
        caption = f"LAPS TO FLAG  -  {to_run_text(p)} to run"
        if p.recommended_laps > p.laps_to_flag:
            caption += (f"\n{laps_likely_text(p)} likely, "
                        f"{laps_covered_text(p)} covered")
        self._set_tile(self.tile_laps, laps_covered_text(p), caption, risk_colour)
        if end.i_am_leader:
            self._set_tile(self.tile_later, "--", "LEADER LATER BY\nyou lead")
            self._set_tile(self.tile_earlier, "--", "LEADER EARLIER BY\nyou lead")
        else:
            # Later: the closer to zero, the nearer you are to owing a lap.
            m_col = BAD if end.buffer < 15 else (RISKY if end.buffer < 40 else FG)
            self._set_tile(self.tile_later, f"{end.buffer:.0f}s",
                           "LEADER LATER BY\n= one MORE lap", m_col)
            # Earlier: how close you came to not needing this lap at all.
            save = end.save_lap_threshold
            if save == float("inf"):
                self._set_tile(self.tile_earlier, "--",
                               "LEADER EARLIER BY\nfinal lap - n/a", DIM)
            else:
                self._set_tile(self.tile_earlier, f"{save:.0f}s",
                               "LEADER EARLIER BY\n= one FEWER lap", FG)
        stay = p.laps_can_stay_out
        if p.finishes_on_this_tank:
            self._set_tile(self.tile_stay, stay_out_text(p),
                           "CAN STAY OUT\nenough to the flag", GOOD)
        elif stay < 0.05:
            self._set_tile(self.tile_stay, "PIT NOW", "CAN STAY OUT\nenergy is out", BAD)
        else:
            self._set_tile(self.tile_stay, stay_out_text(p),
                           "CAN STAY OUT\nlaps before you must pit",
                           RISKY if stay < 1.0 else FG)

        self._draw_bar(p, e)
        self.lbl_detail.config(text="\n".join(detail_lines(p, e, r.pit_lane_text)))
        # Warnings only: a clean run shows no strip at all.
        self._set_status(r.warnings[0] if r.warnings else "")

    def _set_context(self, r: Readout, p, tip) -> None:
        """Which stop the number is for, in the card's own headline."""
        g = getattr(p, "strategy", None)
        if r.pit_stop:
            # Held from pit entry: fill to this, whatever else moves.
            self.lbl_context.config(text="IN THE PITS  -  FILL TO THIS", fg=FG)
            unit = fill_unit(r.estimate).replace(" VE", "").replace(" TANK", "%")
            self.lbl_laps.config(
                text=f"in the tank now {r.pit_level:.0f}{'' if unit == '%' else ' '}{unit}",
                fg=FG)
        elif tip.to_finish:
            self.lbl_context.config(text="NO STOP LEFT", fg=SAFE)
        elif not p.is_last_stop:
            self.lbl_context.config(text="NEXT STOP  -  NOT THE LAST", fg=FG)
            left = g.stops_left if g else 2
            self.lbl_laps.config(
                text=("too early - stop later and it is the last"
                      if left <= 1 else f"full tank - {left - 1} more after it"),
                fg=DIM)
        else:
            self.lbl_context.config(text="LAST STOP", fg=SAFE
                                    if tip.level != "risk" else BAD)

    def _set_strategy(self, p, e) -> None:
        view = strategy_view(p, e) if p is not None else None
        if view is None:
            self.lbl_stops.config(text="--", fg=DIM)
            self.lbl_stops_note.config(text="")
            self._paint_save("none", "FUEL SAVE", "", "")
            self.lbl_last_value.config(text="--", fg=DIM)
            self.lbl_last_unit.config(text="")
            self.lbl_last_note.config(text="")
            self.last_stripe.config(bg=FAINT)
            self.lbl_last_tag.config(fg=DIM)
            return
        width = max(200, self.strat.winfo_width() - self._pad(60))
        self.lbl_stops.config(text=view.stops, fg=FG)
        self.lbl_stops_note.config(text=view.stops_note, wraplength=width)
        self._paint_save(view.save_state, view.save_title, view.save_line,
                         view.save_note, width)
        unit = fill_unit(e)
        self.lbl_last_unit.config(text=unit if view.last_value != "--" else "")
        if view.last_state == "next":
            colour = SAFE
        elif view.last_state == "projected":
            colour = FG
        else:
            colour = DIM
        self.lbl_last_value.config(text=view.last_value, fg=colour)
        self.lbl_last_tag.config(fg=colour if colour != FG else DIM)
        self.last_stripe.config(bg=SAFE if view.last_state == "next" else FAINT)
        self.lbl_last_note.config(text=view.last_note, wraplength=width,
                                  fg=FG if view.last_state == "next" else DIM)

    def _paint_save(self, state: str, title: str, line: str, note: str,
                    width: Optional[int] = None) -> None:
        colour = SAVE_COLOUR.get(state, DIM)
        lit = state in ("save", "hold")
        bg = TINT[colour] if lit else PANEL
        for w in (self.save_box, self.save_body, self.lbl_save_title,
                  self.lbl_save_line, self.lbl_save_note):
            w.config(bg=bg)
        self.save_stripe.config(bg=colour if lit else FAINT)
        self.lbl_save_title.config(text=title, fg=colour if lit else DIM)
        kw = {"wraplength": width} if width else {}
        self.lbl_save_line.config(text=line, fg=FG if lit else DIM, **kw)
        self.lbl_save_note.config(text=note, **kw)

    def _set_advice(self, tip, waiting_text: str = "waiting for telemetry") -> None:
        # wraplength must be set on EVERY path. Tk measures it in pixels, so a
        # label left at a small value renders one character per line - which is
        # how "waiting for telemetry" once came out stacked vertically.
        # The text column wraps around the cell, not across it.
        width = wrap_width(self.winfo_width()) - self.cell_size - 16
        if tip is None:
            self._paint_advice(DIM, waiting_text, "", "--", width)
            return
        self._paint_advice(LEVEL_COLOUR[tip.level], tip.headline, tip.detail,
                           tip.chance_text, width)

    def _paint_advice(self, level_colour, headline, detail, chance,
                      width: Optional[int] = None) -> None:
        if width is None:
            width = wrap_width(self.winfo_width()) - self.cell_size - 16
        # Prose stays neutral; the number carries the colour.
        self.advice_text_col.config(bg=PANEL)
        self.chance_cell.config(bg=PANEL)
        self.lbl_advice.config(text=headline, bg=PANEL, fg=FG, wraplength=width)
        self.lbl_advice_why.config(text=detail, bg=PANEL, fg=DIM, wraplength=width)
        font = self.f_chance if len(chance) <= 3 else self.f_chance_narrow
        self.lbl_chance.config(text=chance, bg=PANEL, fg=level_colour, font=font)

    def _redraw_bar(self) -> None:
        if self._last_bar is not None:
            self._draw_bar(*self._last_bar)

    def _draw_bar(self, plan, est) -> None:
        """Your margin before an extra lap, drawn across one lap of yours.

        Hard left means the leader's flag lands almost exactly on your line:
        efficient, but the smallest slip sends you out again.  Hard right
        means you crossed just before their flag and are running a near
        complete lap afterwards - safe, but carrying fuel you barely needed.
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
        h = max(4, int(10 * self.ui_scale))
        top = int(4 * self.ui_scale)
        end = plan.race_end
        lap = est.my_pace or 1.0
        if end.i_am_leader:
            return

        frac = margin_position(end.buffer, lap)
        x = 2 + frac * (w - 4)
        edge = 0.18 * (w - 4)
        c.create_rectangle(2, top, w - 2, top + h, fill=TILE, outline="")
        # Danger zones: a flag landing here forces, or wastes, a full lap.
        c.create_rectangle(2, top, 2 + edge, top + h, fill="#3a1d22", outline="")
        c.create_rectangle(w - 2 - edge, top, w - 2, top + h, fill="#2e2614",
                           outline="")
        colour = BAD if frac < 0.18 else (WARN if frac > 0.82 else GOOD)
        r = max(4, int(8 * self.ui_scale))
        mid = top + h / 2
        c.create_oval(x - r, mid - r, x + r, mid + r, fill=colour, outline=BG,
                      width=2)
        y = top + h + int(12 * self.ui_scale)
        c.create_text(4, y, text="KNIFE EDGE", fill=FAINT, anchor="w",
                      font=self.f_section)
        c.create_text(w / 2, y, text="MARGIN TO THE FLAG", fill=FAINT,
                      anchor="center", font=self.f_section)
        c.create_text(w - 4, y, text="LAP WASTED", fill=FAINT, anchor="e",
                      font=self.f_section)


def cfg_source_is_sim(cfg: Config) -> bool:
    return cfg.source == "sim"


def run_window(cfg: Config, stop_in: int = 1,
               config_path: Optional[str] = None) -> int:
    # Before any window exists, and before anything asks how big the screen
    # is: both answers are wrong once Tk has started.
    make_process_dpi_aware()
    if cfg.window_w is None or cfg.window_h is None:
        at = ((cfg.window_x, cfg.window_y)
              if cfg.window_x is not None and cfg.window_y is not None else None)
        cfg.window_w, cfg.window_h = window_for_screen(
            *screen_size(at), fraction=cfg.window_fraction)

    app = Overlay(cfg, stop_in=stop_in, config_path=config_path)
    # Tall enough for everything without pushing the bar under the status
    # strip - asked of the layout rather than derived from a constant.
    app.update_idletasks()
    app.minsize(app.winfo_reqwidth(), app.winfo_reqheight())
    app.geometry(f"{app.win_w}x{app.win_h}"
                 + (f"+{cfg.window_x}+{cfg.window_y}"
                    if cfg.window_x is not None and cfg.window_y is not None else ""))
    app.mainloop()
    return 0
