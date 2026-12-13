"""Always-on-top overlay window.

Built to be read in the fraction of a second you can spare on a straight: one
huge number, one coloured line saying what to do, three big tiles, a bar. The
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
                     margin_position, risk_label, stay_out_text, to_run_text,
                     wrap_width)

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


BG = "#0d0f12"
PANEL = "#161a20"
TILE = "#1c2129"
FG = "#e8edf2"
DIM = "#8b97a5"
ACCENT = "#ffd54a"
GOOD = "#4ade80"
WARN = "#fbbf24"
BAD = "#f87171"

# Background, heading and supporting-text colours for each advice level.
# One meaning per colour, wherever it appears:
#   green  = safe        the SAFE load; the chance cell at 0%; the chip when settled
#   yellow = risk exists the RISKY load; the chance cell above 0%; the chip
#   red    = danger      the tank cannot hold the safe load
#   neutral              prose, and states with no lap count to judge
# The band's text panel carries no colour of its own: the chance cell is the
# signal, and a coloured panel beside a green number read as a contradiction.
SAFE = GOOD          # green
RISKY = ACCENT       # yellow

LEVEL_COLOUR = {
    "ok": GOOD,
    "covered": RISKY,
    "risk": BAD,
    "info": FG,
}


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
        fam = "Segoe UI"
        self.f_huge = tkfont.Font(family=fam, size=int(100 * s), weight="bold")
        self.f_huge_split = tkfont.Font(family=fam, size=int(76 * s), weight="bold")
        self.f_unit = tkfont.Font(family=fam, size=int(26 * s), weight="bold")
        self.f_litres = tkfont.Font(family=fam, size=int(30 * s), weight="bold")
        self.f_laps = tkfont.Font(family=fam, size=int(38 * s), weight="bold")
        self.f_tag = tkfont.Font(family=fam, size=int(17 * s), weight="bold")
        self.f_chance = tkfont.Font(family=fam, size=int(80 * s), weight="bold")
        # For a four-character value such as "100%", which would not fit.
        self.f_chance_narrow = tkfont.Font(family=fam, size=int(58 * s), weight="bold")
        self.f_sub = tkfont.Font(family=fam, size=int(14 * s))
        self.f_advice = tkfont.Font(family=fam, size=int(22 * s), weight="bold")
        self.f_advice_sub = tkfont.Font(family=fam, size=int(15 * s))
        self.f_tile_val = tkfont.Font(family=fam, size=int(42 * s), weight="bold")
        self.f_tile_cap = tkfont.Font(family=fam, size=int(12 * s))
        self.f_small = tkfont.Font(family=fam, size=int(12 * s))
        self.f_chip = tkfont.Font(family=fam, size=int(14 * s), weight="bold")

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

    def _build(self) -> None:
        # Status strip: only for things worth warning about. It is packed
        # first so it keeps the bottom edge, and hidden altogether when there
        # is nothing to say - a strip that always shows something teaches you
        # to stop reading it.
        self.foot = tk.Frame(self, bg=PANEL)
        self.foot.pack(fill="x", side="bottom")
        self.lbl_status = tk.Label(self.foot, text="", bg=PANEL, fg=DIM,
                                   font=self.f_small, anchor="w", justify="left")
        self.lbl_status.pack(fill="x", padx=self._pad(12), pady=self._pad(5))
        self._status_shown = True

        bar = tk.Frame(self, bg=PANEL)
        bar.pack(fill="x")
        self.title_bar = bar
        tk.Label(bar, text="LMU FUEL", bg=PANEL, fg=DIM,
                 font=self.f_small).pack(side="left", padx=self._pad(12),
                                         pady=self._pad(5))
        if cfg_source_is_sim(self.cfg):
            tk.Label(bar, text=" PRACTICE - SIMULATED RACE ", bg=BAD, fg="#1a0d0f",
                     font=self.f_small).pack(side="left", padx=self._pad(4),
                                             pady=self._pad(4))
        self.lbl_risk = tk.Label(bar, text="", bg=PANEL, fg=DIM, font=self.f_chip)
        self.lbl_risk.pack(side="left", padx=self._pad(10))
        tk.Label(bar, text="x", bg=PANEL, fg=DIM, font=self.f_small,
                 cursor="hand2").pack(side="right", padx=self._pad(10))
        # The pit lane time actually in force, always on screen: it is worth
        # tens of seconds in the plan and there was no way to see whether the
        # track had been recognised. Yellow when it has not, because then the
        # figure is a generic fallback rather than this circuit's.
        self.lbl_lane = tk.Label(bar, text="", bg=PANEL, fg=DIM,
                                 font=self.f_small)
        self.lbl_lane.pack(side="right", padx=self._pad(10))
        # Tyres at the stops ahead, when planned (key T). Shown only while on,
        # beside the lane time: the two together are what a stop will cost.
        self.lbl_tyres = tk.Label(bar, text="", bg=PANEL, fg=FG,
                                  font=self.f_small)
        self.lbl_tyres.pack(side="right")
        bar.bind("<Button-1>", self._drag_start)
        bar.bind("<B1-Motion>", self._drag_move)

        # Everything between the title bar and the advice band, in two
        # columns: the load you are here to read on the left, the four
        # supporting numbers on the right. Packed last and the only thing
        # that expands, so every spare pixel in the window ends up here
        # rather than pooling as a dead band above the margin bar.
        # `uniform` is what makes this an actual three-to-two split: without
        # it a weight only divides the space left over once both columns have
        # been given what they asked for, and four tiles ask for a lot.
        self.main = tk.Frame(self, bg=BG)
        self.main.columnconfigure(0, weight=3, uniform="main")   # the headline
        self.main.columnconfigure(1, weight=2, uniform="main")   # the tiles
        self.main.rowconfigure(0, weight=1)

        # The number you actually look at. Two columns: the second appears
        # only when the extra-lap odds are low enough that the gamble is a
        # real option, so SAFE and RISKY can be read side by side. SAFE is
        # always green, RISKY always yellow, and each carries its own litres
        # and the lap count it covers - big, because that is the decision.
        head = tk.Frame(self.main, bg=BG)
        head.grid(row=0, column=0, sticky="nsew",
                  padx=self._pad(16, 8), pady=self._pad(6, 8))
        self.head = head
        self.col_safe = tk.Frame(head, bg=BG)
        self.col_safe.pack(side="left", fill="x", expand=True)
        self.lbl_tag = tk.Label(self.col_safe, text="SAFE  -  FILL TO", bg=BG, fg=SAFE,
                                font=self.f_tag, anchor="w")
        self.lbl_tag.pack(anchor="w")
        row = tk.Frame(self.col_safe, bg=BG)
        row.pack(anchor="w")
        self.lbl_add = tk.Label(row, text="--", bg=BG, fg=SAFE, font=self.f_huge)
        self.lbl_add.pack(side="left")
        self.lbl_unit = tk.Label(row, text="% VE", bg=BG, fg=DIM, font=self.f_unit)
        # The top pad sits the unit on the headline's baseline rather than
        # its top, so it scales with the headline like everything else.
        self.lbl_unit.pack(side="left", padx=self._pad(8, 0), pady=self._pad(26, 0))
        self.lbl_litres = tk.Label(self.col_safe, text="", bg=BG, fg=SAFE,
                                   font=self.f_litres, anchor="w")
        self.lbl_litres.pack(anchor="w")
        self.lbl_laps = tk.Label(self.col_safe, text="", bg=BG, fg=SAFE,
                                 font=self.f_laps, anchor="w")
        self.lbl_laps.pack(anchor="w")

        self.col_risky = tk.Frame(head, bg=BG)
        self.lbl_tag_risky = tk.Label(self.col_risky, text="RISKY  -  FILL TO", bg=BG, fg=RISKY,
                                      font=self.f_tag, anchor="w")
        self.lbl_tag_risky.pack(anchor="w")
        row2 = tk.Frame(self.col_risky, bg=BG)
        row2.pack(anchor="w")
        self.lbl_add_risky = tk.Label(row2, text="--", bg=BG, fg=RISKY,
                                      font=self.f_huge)
        self.lbl_add_risky.pack(side="left")
        self.lbl_unit_risky = tk.Label(row2, text="% VE", bg=BG, fg=DIM,
                                       font=self.f_unit)
        self.lbl_unit_risky.pack(side="left", padx=self._pad(8, 0),
                                 pady=self._pad(26, 0))
        self.lbl_litres_risky = tk.Label(self.col_risky, text="", bg=BG, fg=RISKY,
                                         font=self.f_litres, anchor="w")
        self.lbl_litres_risky.pack(anchor="w")
        self.lbl_laps_risky = tk.Label(self.col_risky, text="", bg=BG, fg=RISKY,
                                       font=self.f_laps, anchor="w")
        self.lbl_laps_risky.pack(anchor="w")
        self._split_shown = False

        # The call itself. Colour-coded, because at the last stop the decision
        # matters more than any of the numbers underneath it. It spans both
        # columns, under them: it is prose, and prose wants the full width.
        # Outer frame in the window background: the coloured panels inside
        # it leave a dark gap between them, as the tile row does.
        # Packed further down, once the margin bar has claimed the bottom
        # edge: bottom-packed widgets stack upwards in the order they are
        # packed, so the bar has to go first to stay underneath this.
        self.advice_box = tk.Frame(self, bg=BG)
        # A cell on the right holding the one number the band is about: the
        # chance of an extra lap. Fixed size, as wide as the largest value
        # needs, so the text column wraps around it rather than the reverse.
        self.cell_w = int(260 * self.ui_scale)
        self.cell_h = int(158 * self.ui_scale)   # the 80pt line box, with room
        self.cell_size = self.cell_w          # what the text column yields to
        self.chance_cell = tk.Frame(self.advice_box, bg=PANEL,
                                    width=self.cell_w, height=self.cell_h)
        self.chance_cell.pack_propagate(False)
        self.chance_cell.pack(side="right", padx=self._pad(4, 0))
        # Just the number, as large as the cell allows.
        self.lbl_chance = tk.Label(self.chance_cell, text="--", bg=PANEL, fg=FG,
                                   font=self.f_chance)
        self.lbl_chance.pack(expand=True)

        text_col = tk.Frame(self.advice_box, bg=PANEL)
        text_col.pack(side="left", fill="both", expand=True)
        self.advice_text_col = text_col
        self.lbl_advice = tk.Label(text_col, text="", bg=PANEL, fg=FG,
                                   font=self.f_advice, anchor="w", justify="left",
                                   wraplength=DEFAULT_WRAP)
        self.lbl_advice.pack(fill="x", padx=self._pad(12), pady=self._pad(8, 0))
        self.lbl_advice_why = tk.Label(text_col, text="", bg=PANEL, fg=DIM,
                                       font=self.f_advice_sub, anchor="w",
                                       justify="left", wraplength=DEFAULT_WRAP)
        self.lbl_advice_why.pack(fill="x", padx=self._pad(12), pady=self._pad(2, 8))

        # Four things worth a glance, in a 2x2 block beside the headline
        # rather than a row beneath it: on a 16:9 screen that is the width
        # the headline cannot use, and it buys the headline the height it
        # can. The two time thresholds are a pair, so they share a row: how
        # much later the leader could finish before you owe a lap, and how
        # much earlier before you would have been spared one.
        tiles = tk.Frame(self.main, bg=BG)
        tiles.grid(row=0, column=1, sticky="nsew",
                   padx=self._pad(8, 12), pady=self._pad(6, 8))
        for col in range(2):
            tiles.columnconfigure(col, weight=1, uniform="tile")
        for row in range(2):
            tiles.rowconfigure(row, weight=1, uniform="tilerow")
        self.tile_laps = self._tile(tiles, 0, 0, "LAPS TO FLAG")
        self.tile_stay = self._tile(tiles, 0, 1, "CAN STAY OUT")
        self.tile_later = self._tile(tiles, 1, 0, "LEADER LATER BY\n= one MORE lap")
        self.tile_earlier = self._tile(tiles, 1, 1, "LEADER EARLIER BY\n= one FEWER lap")

        # The small print, off by default. `d` toggles it. Packed from the
        # bottom (above the status strip) so it sits under the bar.
        self.details = tk.Frame(self, bg=BG)
        self.lbl_detail = tk.Label(self.details, text="", bg=BG, fg=DIM,
                                   font=self.f_small, anchor="w", justify="left")
        self.lbl_detail.pack(fill="x", padx=self._pad(16), pady=self._pad(0, 6))

        # Where you sit between a knife edge and a wasted lap. Packed from the
        # bottom too, so a tall header can never push it off the window - the
        # packer would otherwise starve whichever widget was packed last.
        self.canvas = tk.Canvas(self, height=int(62 * self.ui_scale), bg=BG,
                                highlightthickness=0)
        self.canvas.pack(fill="x", side="bottom",
                         padx=self._pad(16), pady=self._pad(4, 10))
        self._last_bar = None
        self.canvas.bind("<Configure>", lambda e: self._redraw_bar())
        # Now the bar has the bottom edge, the call sits directly above it.
        self.advice_box.pack(fill="x", side="bottom",
                             padx=self._pad(12), pady=self._pad(0, 10))
        self._apply_details_visibility()
        # (the thresholds that used to sit here as small print are now tiles)

        # Packed last, so it is handed what the fixed strips did not take
        # rather than being allowed to squeeze them.
        self.main.pack(fill="both", expand=True)

    def _tile(self, parent, row, col, caption):
        box = tk.Frame(parent, bg=TILE)
        box.grid(row=row, column=col, sticky="nsew",
                 padx=self._pad(4), pady=self._pad(4))
        val = tk.Label(box, text="--", bg=TILE, fg=FG, font=self.f_tile_val)
        val.pack(expand=True, pady=self._pad(8, 0))
        # Captions wrap onto a second line rather than being cut off at the
        # tile edge; the width is refreshed on each render from the tile size.
        cap = tk.Label(box, text=caption, bg=TILE, fg=DIM, font=self.f_tile_cap,
                       justify="center", wraplength=int(200 * self.ui_scale))
        cap.pack(expand=True, pady=self._pad(0, 8), padx=self._pad(6))
        return val, cap

    def _show_split(self, on: bool) -> None:
        """Show or hide the RISKY column, and size the numbers to fit."""
        if on == self._split_shown:
            return
        self._split_shown = on
        font = self.f_huge_split if on else self.f_huge
        self.lbl_add.config(font=font)
        self.lbl_add_risky.config(font=font)
        if on:
            self.col_risky.pack(side="left", fill="x", expand=True)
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

    def _set_lane(self, r: Readout) -> None:
        """The lane time in force, in the title bar, whatever the state."""
        self.lbl_tyres.config(text=("tyres " + r.tyre_text) if r.tyres else "")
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

    def _render(self, r: Readout) -> None:
        self._set_lane(r)
        if not r.ok or r.plan is None:
            self._show_split(False)
            self.lbl_add.config(text="--", fg=DIM)
            self.lbl_litres.config(text="")
            self.lbl_risk.config(text="")
            self.lbl_laps.config(text="")
            self._set_advice(None, r.status)
            self._set_tile(self.tile_laps, "--", "LAPS TO FLAG", DIM)
            self.lbl_tag.config(text="SAFE  -  FILL TO", fg=DIM)
            self._set_tile(self.tile_later, "--", "LEADER LATER BY\n= one MORE lap", DIM)
            self._set_tile(self.tile_earlier, "--", "LEADER EARLIER BY\n= one FEWER lap", DIM)
            self._set_tile(self.tile_stay, "--", "CAN STAY OUT", DIM)
            self.lbl_detail.config(text="")
            self._last_bar = None
            self.canvas.delete("all")
            # While waiting, the source is worth knowing; once live it is not.
            self._set_status(r.warnings[0] if r.warnings else r.source)
            return

        p, e, end = r.plan, r.estimate, r.plan.race_end
        word, why = risk_label(p)

        tip = advice(p, e.fuel_ratio, r.split_threshold,
                     "L" if getattr(e, "limit_unit", "") == "L" else "%")
        self._show_split(tip.split)
        risk_colour = LEVEL_COLOUR[tip.level] if tip.level != "info" else DIM

        # The level to fill TO - what the pit menu asks for - not the add.
        # Green because taking it is safe - unless the tank cannot hold what
        # safe would need, in which case it is the maximum, and red.
        # With no stop left the number is a different thing entirely: the
        # energy the rest of the race costs. Say so, or it reads as a level
        # to set in a pit menu you are never going to open.
        headline = tip.take if tip.take is not None else p.fill_to
        if tip.to_finish:
            col, tag = SAFE, "TO FINISH  -  NEED"
        elif tip.level == "risk":
            col, tag = BAD, "MAX  -  FILL TO"
        else:
            col, tag = SAFE, "SAFE  -  FILL TO"
        # Whole numbers, rounded up: what the pit menu takes, never short.
        # The unit is the one that car's menu asks for - percent of virtual
        # energy, or litres for the classes that have none.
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
            risky_l = fill_second_line(p.fill_to_exact, e)
            self.lbl_add_risky.config(text=fill_percent(p.fill_to_exact), fg=RISKY)
            self.lbl_litres_risky.config(text=risky_l or "", fg=RISKY)
            self.lbl_laps_risky.config(text=f"{p.laps_to_flag} laps", fg=RISKY)
        self.lbl_risk.config(text=word, fg=risk_colour)

        self._set_advice(tip)

        # The count the load is for, matching the headline, with the
        # distance under it to a tenth. When the expected count is lower it
        # is named too, rather than shown instead: the odds themselves are
        # already in the band's cell, in large type.
        caption = f"LAPS TO FLAG\n{to_run_text(p)} to run"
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
        # To a tenth and falling round the lap, rather than a whole number of
        # crossings that sits still and then steps.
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
        # Warnings only. The chip's explanation added nothing the band did
        # not already say, so a clean run shows no strip at all.
        self._set_status(r.warnings[0] if r.warnings else "")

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
        h = int(24 * self.ui_scale)
        end = plan.race_end
        lap = est.my_pace or 1.0
        if end.i_am_leader:
            return

        frac = margin_position(end.buffer, lap)
        x = 2 + frac * (w - 4)

        c.create_rectangle(2, 4, w - 2, 4 + h, fill=PANEL, outline="")
        # Danger zone: a flag landing here forces another full lap.
        c.create_rectangle(2, 4, 2 + 0.18 * (w - 4), 4 + h,
                           fill="#3a1f24", outline="")
        c.create_rectangle(w - 2 - 0.18 * (w - 4), 4, w - 2, 4 + h,
                           fill="#2a2416", outline="")
        colour = BAD if frac < 0.18 else (WARN if frac > 0.82 else GOOD)
        c.create_line(x, 2, x, 6 + h, fill=colour, width=4)
        c.create_text(6, 4 + h + 10, text="knife edge", fill=DIM, anchor="w",
                      font=self.f_small)
        c.create_text(w - 6, 4 + h + 10, text="lap wasted", fill=DIM, anchor="e",
                      font=self.f_small)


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
    # Tall enough for the SAFE / RISKY row without pushing the bar's caption
    # under the status strip - asked of the layout rather than derived from a
    # constant, because the answer depends on the scale in force and a
    # constant for it was quietly two pixels short.
    app.update_idletasks()
    app.minsize(app.winfo_reqwidth(), app.winfo_reqheight())
    app.geometry(f"{app.win_w}x{app.win_h}"
                 + (f"+{cfg.window_x}+{cfg.window_y}"
                    if cfg.window_x is not None and cfg.window_y is not None else ""))
    app.mainloop()
    return 0
