"""A sound when the Save Target changes, so you need not look for it.

Two rising tones: save more. Two falling: you may save less. Windows only, as
the standard library plays nothing elsewhere; there it stays quiet.
"""
from __future__ import annotations

import io
import math
import struct
import threading
import wave
from typing import Callable, Optional

RATE = 44100
LOW, HIGH = 784.0, 1175.0       # Hz: above the engine, where a small speaker is loud
TONE, GAP = 0.16, 0.05          # seconds


def tones(up: bool, volume: float = 1.0) -> bytes:
    """The sound as a WAV file: the pair of tones, twice."""
    pair = (LOW, HIGH) if up else (HIGH, LOW)
    samples: list[int] = []
    for hz in pair + (0.0,) + pair:
        for i in range(int(RATE * (TONE if hz else 2 * GAP))):
            t = i / RATE
            # Faded in and out, or it clicks; an overtone cuts through noise.
            edge = min(1.0, t / 0.008, (TONE - t) / 0.03) if hz else 0.0
            wave_ = (0.75 * math.sin(2 * math.pi * hz * t)
                     + 0.25 * math.sin(6 * math.pi * hz * t))
            samples.append(int(32000 * max(0.0, min(1.0, volume))
                               * max(0.0, edge) * wave_))
        samples.extend([0] * int(RATE * GAP))
    out = io.BytesIO()
    with wave.open(out, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(RATE)
        fh.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return out.getvalue()


def play(sound: bytes) -> None:
    """Play it without holding up the screen. No sound card is no error."""
    try:
        import winsound
    except ImportError:
        return

    def run() -> None:
        try:
            winsound.PlaySound(sound, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except (RuntimeError, OSError):
            pass
    threading.Thread(target=run, daemon=True).start()


class StepChime:
    """Says when the Save Target on screen has become another one."""

    # It has to stand this long: one that blinks is no change.
    HOLD = 2.0

    def __init__(self, volume: float, player: Callable[[bytes], None] = play) -> None:
        self.player = player
        self.sounds = ({up: tones(up, volume) for up in (True, False)}
                       if volume > 0 else {})
        self.known: Optional[int] = None
        self._new: Optional[int] = None
        self._since = 0.0
        self._laps = 0

    def see(self, step: str, laps: int, now: float) -> None:
        """`step` as shown ("+3", "NONE", "" where there is none to set), `laps` driven, `now` in s."""
        if laps < self._laps:
            self.known = self._new = None       # another race
        self._laps = laps
        if not step:
            self._new = None                    # in the pits: the last one stands
            return
        value = 0 if step == "NONE" else int(step)
        if self.known is None:
            self.known = value                  # the first is no change
        if value == self.known:
            self._new = None
            return
        if value != self._new:
            self._new, self._since = value, now
        if now - self._since >= self.HOLD:
            if self.sounds:
                self.player(self.sounds[value > self.known])
            self.known, self._new = value, None
