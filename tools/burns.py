"""Builds lmufuel/burns.py: the normal burn per track, from TinyPedal.

    python tools/burns.py [folder with the .consumption files]

Run once for the owner (16 Dec 2026), who may uninstall TinyPedal: the app itself
never looks for it. TinyPedal keeps the last laps driven per track and class,
newest first, in `deltabest/<track> - <class>.consumption`, named with the
same strings the game gives this app.

Some online races run at a multiple of the normal fuel use, and the files do
not say which. A track's sessions are therefore sorted by rate: well over the
lowest one is a double-rate event.
"""
from __future__ import annotations

import csv
import glob
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "lmufuel", "burns.py")
MIN_LAPS = 4          # a session needs this many clean laps
SLOWER = 1.03         # over the usual lap: a pit lap, a spin
DOUBLE = 1.8          # times the lowest session's litres: run at double rate

# Not in TinyPedal's files: from this app's own race logs, 13-15 Dec 2026.
EXTRA = {("Watkins Glen International", "GT3"): [(1, 3.02, 3.05)]}


def sessions(path: str) -> list[tuple[float, float]]:
    """(litres, %VE) a clean lap cost in each session, newest first."""
    groups: list[list[tuple[float, float, float]]] = []
    previous = None
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            number = int(row["lapNumber"])
            # Newest first: a number that does not go down is an older session.
            if previous is None or number >= previous:
                groups.append([])
            previous = number
            lap, litres, energy = (float(row[k]) for k in (
                "lapTimeLast", "lastLapUsedFuel", "lastLapUsedEnergy"))
            if row["isValidLap"] == "1" and lap > 0 and litres > 0:
                groups[-1].append((lap, litres, energy))
    out = []
    for laps in groups:
        if len(laps) < MIN_LAPS:
            continue
        pace = statistics.median(t for t, _, _ in laps)
        usual = statistics.median(f for _, f, _ in laps)
        clean = [(f, e) for t, f, e in laps
                 if t <= pace * SLOWER and abs(f - usual) <= usual * 0.25]
        if len(clean) < MIN_LAPS:
            continue
        # Means: online the game reports energy in coarse steps (1.96 / 2.35
        # / 2.75), and their median is only ever one of the steps.
        out.append((round(statistics.fmean(f for f, _ in clean), 2),
                    round(statistics.fmean(e for _, e in clean), 2)))
    return out


def build(folder: str) -> dict:
    table: dict = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.consumption"))):
        track, _, car = os.path.basename(path)[:-12].rpartition(" - ")
        found = sessions(path)
        if not found or not car:
            continue
        low = min(f for f, _ in found)
        # Neither rate: a session with both in it, or part of another track.
        # Found by litres a km: 0.47-0.69 normally, 1.1-1.4 at double rate.
        found = [x for x in found if not 1.3 < x[0] / low < 1.8]
        table[(track, car)] = [(2 if f > low * DOUBLE else 1, f,
                                e if "LMP" not in car else 0.0)
                               for f, e in found]
    for key, rows in EXTRA.items():
        table.setdefault(key, rows)
    return table


def write(table: dict, path: str = OUT) -> None:
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    head, start, _ = text.partition("BURNS: dict = {")
    lines = [f"    {key!r}: [\n" + "".join(f"        {row!r},\n" for row in rows)
             + "    ],\n" for key, rows in sorted(table.items())]
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(head + start + "\n" + "".join(lines) + "}\n")


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else r"C:\TinyPedal\deltabest"
    table = build(folder)
    if len(table) < 2:
        sys.exit(f"no TinyPedal history in {folder}")
    write(table)
    print(f"{len(table)} tracks and classes, "
          f"{sum(map(len, table.values()))} sessions")
