"""The report after a race: what the stops cost, how the fuel came out, and
whether what the dash said was right. Made from the race log (`racelog.py`).

`races` cuts a log into races, `facts` works one out, `page` writes it as HTML.
Nothing is guessed: what a log does not hold is left out, or said to be missing.
No other driver's name goes into it, though the log has them.
"""
from __future__ import annotations

import glob
import html
import json
import os
import statistics
import time
from typing import Any, Optional

from .damage import SLOW_LAP, DamageWatch
from .model import ends_on_the_clock
from .racelog import default_log_dir

REWIND = 30.0       # the session clock going back by this is another session
GAP = 10.0          # seconds without a line in the log worth telling
HOP = 90.0          # a call taken back within this was no call
SHORT = 0.3         # litres or %VE left at the flag: a close call
UNDER = 2.0         # litres or %VE less than asked for at a stop
LONG_WARNING = 300.0
SPARE = 3.0         # seconds of fuelling never used that are worth telling


def read(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue            # the line being written as the PC went down
            if isinstance(row, dict):
                rows.append(row)
    return rows


def races(rows: list[dict]) -> list[list[dict]]:
    """The races in a log with at least two laps driven, in order."""
    found: list[list[dict]] = []
    was: Optional[tuple] = None
    for r in rows:
        if not r.get("track") or r.get("elapsed") is None:
            continue
        if ends_on_the_clock(r.get("session") or ""):
            was = None
            continue
        now = (r["track"], r.get("my_class"))
        if was is None or now != was or r["elapsed"] + REWIND < found[-1][-1]["elapsed"]:
            found.append([])
        found[-1].append(r)
        was = now
    return [f for f in found if f[-1].get("my_laps", 0) - f[0].get("my_laps", 0) >= 2]


def _unit(rows: list[dict]) -> str:
    units = [r["unit"] for r in rows if r.get("unit")]
    return statistics.mode(units) if units else ""


def _crossings(rows: list[dict], key: str) -> dict[int, tuple[float, float]]:
    """Per lap completed: when the line was crossed, and the level then."""
    out = {}
    for a, b in zip(rows, rows[1:]):
        if b["my_laps"] != a["my_laps"] + 1 or b["elapsed"] - a["elapsed"] > GAP:
            continue
        gone = b["elapsed"] - a["elapsed"]
        left, into = 1.0 - a.get("my_frac", 0.0), b.get("my_frac", 0.0)
        if b.get("finished"):           # the place on track is not kept up then
            share = min(1.0, left * (a.get("my_pace") or 0.0) / gone) if gone else 1.0
            level = a[key]
        else:
            share = left / (left + into) if left + into > 0 else 1.0
            level = a[key] + (b[key] - a[key]) * share if b[key] <= a[key] else a[key]
        out[b["my_laps"]] = (a["elapsed"] + gone * share, level)
    return out


def _visits(rows: list[dict]) -> list[tuple[int, int]]:
    """(first row in the pits, first row out again) of every stop."""
    out, start = [], None
    for i, r in enumerate(rows):
        if r.get("finished"):
            break
        if r.get("in_pits") and start is None and i:
            start = i
        elif not r.get("in_pits") and start is not None:
            if rows[start - 1]["my_laps"]:      # else it is leaving the garage
                out.append((start, i))
            start = None
    return out


def _runs(rows: list[dict], what) -> list[list]:
    """[value, first row, last row] for as long as `what` stays the same."""
    out: list[list] = []
    for r in rows:
        v = what(r)
        if v is None:
            continue
        if out and out[-1][0] == v:
            out[-1][2] = r
        else:
            out.append([v, r, r])
    return out


def _hops(runs: list[list]) -> list[tuple]:
    """Calls taken back: (value, what it was before and after, row, seconds)."""
    return [(v, a[0], first, c[1]["elapsed"] - first["elapsed"])
            for a, (v, first, _), c in zip(runs, runs[1:], runs[2:])
            if a[0] == c[0] and c[1]["elapsed"] - first["elapsed"] <= HOP]


def facts(rows: list[dict]) -> dict[str, Any]:
    """One race, worked out."""
    unit = _unit(rows)
    key = "fuel" if unit == "L" else "energy"
    rows = [r for r in rows if r.get("my_laps") is not None and key in r]
    done = next((i for i, r in enumerate(rows) if r.get("finished")), None)
    live = rows[:done]
    first, last = live[0], live[-1]
    f: dict[str, Any] = dict(
        track=first["track"], cls=first.get("my_class", ""), unit=unit,
        app=first.get("app", ""), when=first.get("t"), from_lap=first["my_laps"],
        finished=done is not None,
        laps=rows[done]["my_laps"] if done is not None else last["my_laps"])

    cross = _crossings(rows[:done + 1] if done is not None else rows, key)
    visits = _visits(live)
    pit_laps = {r["my_laps"] + 1 for a, b in visits for r in live[a:b + 1]}
    laps = []
    for n in range(first["my_laps"] + 1, f["laps"] + 1):
        if n not in cross or n - 1 not in cross:
            laps.append(dict(lap=n, time=None, used=None, pit=n in pit_laps))
            continue
        used = cross[n - 1][1] - cross[n][1]
        laps.append(dict(lap=n, time=cross[n][0] - cross[n - 1][0], pit=n in pit_laps,
                         used=None if n in pit_laps or used <= 0 else used))
    f["lap_list"] = laps
    clean = [x for x in laps if x["time"] and not x["pit"] and x["lap"] > 1]
    usual = statistics.median(x["time"] for x in clean) if clean else None
    clean = [x for x in clean if x["time"] <= SLOW_LAP * usual]
    f["pace"] = statistics.median(x["time"] for x in clean) if clean else None
    f["best"] = min((x["time"] for x in clean), default=None)
    burns = [x["used"] for x in clean if x["used"]]
    f["burn"] = statistics.mean(burns) if burns else None
    normal = [r["burn_normal"] for r in live if r.get("burn_normal")]
    f["normal"] = normal[-1] if normal else None

    # What was left at the flag: the last reading, less what the rest of that lap took.
    f["left"] = None
    if f["finished"] and f["burn"] and not last.get("in_pits"):
        f["left"] = last[key] - f["burn"] * (1.0 - last.get("my_frac", 0.0))

    f["stops"] = [_stop(live, a, b, key, laps, f["pace"]) for a, b in visits]
    fuelled = [s for s in f["stops"] if s["rate"]]
    f["spare_s"] = None         # fuelling time spent on what was never used
    if f["left"] is not None and fuelled:
        f["spare_s"] = max(0.0, f["left"] - 1.0) / fuelled[-1]["rate"]

    # In LMU a car without VE reads its fuel in steps of 1/255 tank.
    tank = next((r["tank"] for r in live if r.get("tank")), None)
    f["step"] = None
    if unit == "L" and tank:
        steps = [r["fuel"] / tank * 255 for r in live if r["fuel"] > 0]
        if steps and all(abs(s - round(s)) < 0.03 for s in steps):
            f["step"] = tank / 255

    f["count"] = _lap_count(live, f["laps"]) if f["finished"] else None

    made = {id(r): sum(b <= i for _, b in visits) for i, r in enumerate(live)}
    plan = [r for r in live if r.get("ok") and not r.get("held")
            and not r.get("in_pits") and r.get("stops_left") is not None]
    f["stop_runs"] = _runs(plan, lambda r: made[id(r)] + r["stops_left"])
    f["stop_hops"] = _hops(f["stop_runs"])
    f["step_runs"] = _runs(plan, lambda r: r.get("save_step"))
    f["step_hops"] = _hops(f["step_runs"])

    f["damage"] = _damage(live, laps, pit_laps)
    warned: dict[str, float] = {}
    for a, b in zip(live, live[1:]):
        if a.get("warn"):
            # The figures in a warning move; it is the same warning.
            text = a["warn"].split(":")[0].split(" - ")[0]
            warned[text] = warned.get(text, 0.0) + min(GAP, b["elapsed"] - a["elapsed"])
    f["warned"] = sorted(((t, s) for t, s in warned.items() if s >= 10.0),
                         key=lambda x: -x[1])
    # By the PC's clock and the game's: a paused game is no gap.
    f["gaps"] = [(a["my_laps"] + 1, b["elapsed"] - a["elapsed"])
                 for a, b in zip(live, live[1:])
                 if min(b["elapsed"] - a["elapsed"], b["t"] - a["t"]) > GAP]
    f["wet"] = any(r.get("wet") for r in live)
    look = _worth_a_look(f)
    f["look"], f["note"] = [x for x, _ in look], look[0][1] if look else ""
    return f


def _stop(live, a, b, key, laps, pace) -> dict[str, Any]:
    before, out = live[a - 1], live[b]
    note = next((r["stop_note"] for r in live[a:b + 3] if r.get("stop_note")), {})
    held = next((r for r in live[a:b + 1] if r.get("fill_to") is not None), {})
    touched = [x for x in laps if x["pit"]
               and before["my_laps"] + 1 <= x["lap"] <= out["my_laps"] + 1]
    lost = None
    if pace and touched and all(x["time"] for x in touched):
        lost = sum(x["time"] - pace for x in touched)
    added = out[key] - min(r[key] for r in live[a:b + 1])
    hose = note.get("fuelling") or 0.0
    return dict(lap=before["my_laps"] + 1, lost=lost, expected=before.get("pit_loss"),
                still=note.get("still"), fuelling=hose, service=note.get("service"),
                asked=held.get("fill_to"), level=out[key], arrived=before[key],
                added=added, rate=added / hose if hose > 3.0 and added > 3.0 else None,
                repair=before.get("repair_s") or 0.0, tyres=before.get("tyres", ""))


def _lap_count(live, laps) -> dict[str, Any]:
    """From which lap on the count shown was the one it became."""
    said = [(r["my_laps"] + 1, r["my_laps"] + r["laps_to_flag"], r) for r in live
            if r.get("ok") and r.get("laps_to_flag") and not r.get("held")
            and not r.get("in_pits")]
    if not said:
        return {}
    wrong = [i for i, (_, n, _) in enumerate(said) if n != laps]
    right = said[wrong[-1] + 1] if wrong and wrong[-1] + 1 < len(said) else \
        said[0] if not wrong else None
    return dict(first=said[0][1], low=min(n for _, n, _ in said),
                high=max(n for _, n, _ in said), right_from=right[0] if right else None,
                share=1 - len(wrong) / len(said))


def _damage(live, laps, pit_laps) -> Optional[dict]:
    hit = next((r for r in live if (r.get("repair_s") or 0.0) > 0.0), None)
    if hit is None:
        return None
    watch, at = DamageWatch(), {}
    for r in live:
        at[r["my_laps"]] = max(at.get(r["my_laps"], 0.0), r.get("repair_s") or 0.0)
    d = dict(lap=hit["my_laps"] + 1, seconds=max(r.get("repair_s") or 0.0 for r in live),
             said=next((r["repair_verdict"] for r in reversed(live)
                        if r.get("repair_verdict")), ""), loss=None, after=0)
    # The laps before the hit against those after the last one, in one stint.
    for x in laps:
        if x["lap"] in pit_laps or x["time"] is None:
            if watch.repair:
                break
            watch.before.clear()
            continue
        now = at.get(x["lap"] - 1, 0.0)
        if now > watch.repair + 0.5:
            watch.repair = now
            watch.since.clear()
        elif x["lap"] > 1:
            (watch.since if watch.repair else watch.before).append((x["time"], None))
    d["loss"], d["after"] = watch.loss, len(watch.since)
    return d


def _worth_a_look(f) -> list[tuple[str, str]]:
    """What went wrong or came close, in the driver's terms, the gravest first:
    (for the page, for the finish screen's one line)."""
    out, u = [], _u(f["unit"])
    if f["left"] is not None and f["left"] < SHORT:
        left = f"{max(0.0, f['left']):.1f}{u}"
        out.append((f"Only {left} left at the flag.", f"only {left} left at the flag"))
    for s in f["stops"]:
        if s["asked"] is not None and s["asked"] - s["level"] > UNDER:
            out.append((f"You left the stop on lap {s['lap']} with {s['level']:.0f}{u}; "
                        f"the dash asked for {s['asked']:.0f}.",
                        f"filled to {s['level']:.0f} on lap {s['lap']}  -  asked "
                        f"{s['asked']:.0f}{u}"))
    for s in f["stops"]:
        if s["lost"] is not None and s["expected"] and abs(s["lost"] - s["expected"]) > 5:
            word = "more" if s["lost"] > s["expected"] else "less"
            by = f"{abs(s['lost'] - s['expected']):.0f}"
            out.append((f"The stop on lap {s['lap']} cost {by} s {word} than the dash "
                        "planned with.",
                        f"stop on lap {s['lap']} took {by}s {word} than planned"))
    hops = f["stop_hops"]
    on = sorted({r["my_laps"] + 1 for _, _, r, _ in hops})
    if len(hops) == 1:
        v, was, r, s = hops[0]
        out.append((f"On lap {on[0]} the plan went from {_stops(was)} to "
                    f"{_stops(v)} for {s:.0f} s, and back.",
                    f"plan changed and changed back on lap {on[0]}"))
    elif hops:
        seen = sorted({n for v, was, _, _ in hops for n in (v, was)})
        laps = f"lap{'s' if len(on) > 1 else ''}"
        out.append((f"The plan went back and forth between {_stops(seen[0])} and "
                    f"{_stops(seen[-1])}, {len(hops)} times, on {laps} {_and(on)}.",
                    f"plan went back and forth on {laps} "
                    + (_and(on) if len(on) < 4 else f"{on[0]} to {on[-1]}")))
    burn = dict(f["warned"]).get("burn too high to reach the flag", 0.0)
    if burn >= LONG_WARNING and f["left"] is not None and f["left"] >= SHORT:
        out.append((f"The burn warning was up for {burn / 60:.0f} minutes, and you made the "
                    f"flag with {f['left']:.1f}{u} left.",
                    f"burn warning up for {burn / 60:.0f} min  -  not needed"))
    c = f["count"]
    if c and c.get("right_from") is None:
        out.append(("The lap count never settled on what it became.",
                    "lap count was never right for good"))
    elif c and c.get("right_from", 0) > f["from_lap"] + (f["laps"] - f["from_lap"]) / 2:
        out.append((f"The lap count was not right for good until lap {c['right_from']}.",
                    f"lap count only right from lap {c['right_from']}"))
    if f["spare_s"] and f["spare_s"] >= SPARE:
        out.append((f"{f['left']:.1f}{u} was left at the flag: about {f['spare_s']:.0f} s "
                    "of fuelling for nothing.",
                    f"about {f['spare_s']:.0f}s of fuelling for nothing"))
    if f["gaps"]:
        lap, gone = max(f["gaps"], key=lambda g: g[1])
        out.append((f"The dash got nothing from the game for {gone:.0f} s on lap {lap}.",
                    f"nothing from the game for {gone:.0f}s on lap {lap}"))
    return out


# --- the page -----------------------------------------------------------------

def _u(unit: str) -> str:
    return " L" if unit == "L" else "% of a tank" if unit == "% tank" else " %VE"


def _stops(n: int) -> str:
    return "no stop" if n == 0 else "1 stop" if n == 1 else f"{n} stops"


def _and(items: list) -> str:
    words = [str(x) for x in items]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _time(s: Optional[float]) -> str:
    return "-" if s is None else f"{int(s // 60)}:{s % 60:04.1f}"


def _n(v: Optional[float], unit: str = "", places: int = 1) -> str:
    return "-" if v is None else f"{v:.{places}f}{unit}"


def _table(head: list[str], body: list[list[str]], cls: str = "") -> str:
    e = html.escape
    return (f'<div class="wide"><table class="{cls}"><thead><tr>'
            + "".join(f"<th>{e(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in row) + "</tr>"
                      for row in body) + "</tbody></table></div>")


STYLE = """
:root{color-scheme:light dark;--bg:#f5f7fa;--fg:#17202e;--soft:#55617a;--line:#d3dae6;--panel:#fff;--call:#8a5a00}
@media(prefers-color-scheme:dark){:root{--bg:#0b1017;--fg:#eef2f8;--soft:#a9b6cc;--line:#2c3a52;--panel:#18233a;--call:#ffd166}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:52rem;margin:0 auto;padding:2rem 1.25rem 4rem}h1{font-size:1.75rem;line-height:1.2;margin:0}
h2{font-size:1.15rem;margin:2.25rem 0 .5rem}p{margin:.4rem 0;max-width:42rem}.soft{color:var(--soft)}
.sum{display:grid;grid-template-columns:repeat(auto-fit,minmax(8.5rem,1fr));gap:.75rem;margin:1.5rem 0}
.sum div{background:var(--panel);padding:.8rem 1rem}.sum b{display:block;font-size:1.6rem;line-height:1.2;font-variant-numeric:tabular-nums}
.sum span{color:var(--soft);font-size:.9rem}ul{padding-left:1.2rem;margin:.4rem 0}.look li{color:var(--call)}
.wide{overflow-x:auto}table{border-collapse:collapse;font-variant-numeric:tabular-nums;width:100%}
th,td{text-align:right;padding:.3rem .7rem;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--soft);font-weight:600}th:first-child,td:first-child{text-align:left;padding-left:0}th:last-child,td:last-child{padding-right:0}
"""


def page(f: dict[str, Any]) -> str:
    e, u = html.escape, _u(f["unit"])
    out: list[str] = []
    say = lambda text, cls="": out.append(f'<p{f" class={cls}" if cls else ""}>{e(text)}</p>')
    head = lambda text: out.append(f"<h2>{e(text)}</h2>")
    when = time.strftime("%d %B %Y, %H:%M", time.localtime(f["when"])) if f["when"] else ""
    out.append(f"<h1>{e(f['track'])}</h1>")
    say(" / ".join(x for x in (f["cls"], when, f"dash {f['app']}") if x), "soft")
    if f["from_lap"]:
        say(f"The dash joined on lap {f['from_lap'] + 1}: everything here is from there.", "soft")
    if not f["finished"]:
        say("The log ends before the flag, so nothing can be said about the finish.", "soft")

    lost = [s["lost"] for s in f["stops"] if s["lost"] is not None]
    cells = [(str(f["laps"]), "laps")]
    cells.append((str(len(f["stops"])), "stop" if len(f["stops"]) == 1 else "stops"))
    if lost:
        cells.append((f"{sum(lost):.0f} s", "lost in the pits"))
    if f["left"] is not None:
        cells.append((f"{f['left']:.1f}{'%' if f['unit'] != 'L' else ' L'}",
                      ("fuel" if f["unit"] != "%VE" else "VE") + " left at the flag"))
    if f["count"] and f["count"].get("right_from"):
        cells.append((f"Lap {f['count']['right_from']}", "lap count right from"))
    out.append('<div class="sum">' + "".join(
        f"<div><b>{e(a)}</b><span>{e(b)}</span></div>" for a, b in cells) + "</div>")

    head("Worth a look")
    if f["look"]:
        out.append('<ul class="look">' + "".join(f"<li>{e(x)}</li>" for x in f["look"]) + "</ul>")
    else:
        say("Nothing: no call was taken back, and nothing came close.")

    head("Stops")
    if not f["stops"]:
        say("None made.")
    else:
        out.append(_table(
            ["Lap", "Lost", "Dash expected", "Standing", "Fuelling", "After it",
             "Asked to fill to", "Left with"],
            [[s["lap"], _n(s["lost"], " s", 0), _n(s["expected"], " s", 0),
              _n(s["still"], " s", 0), _n(s["fuelling"] or None, " s", 0),
              _n(s["service"], " s", 0), _n(s["asked"], u), _n(s["level"], u)]
             for s in f["stops"]]))
        say("Lost: the laps in and out against your usual lap, so the pit lane and the cold "
            "tyres are in it. After it: tyres and repairs, once the hose was out.", "soft")
        s = f["stops"][-1]
        if f["left"] is not None and s["asked"] is not None and s["asked"] - s["level"] > UNDER:
            say(f"Filled as asked on lap {s['lap']}, about {f['left'] + s['asked'] - s['level']:.0f}"
                f"{u} would have been left at the flag at the burn you drove.")
        elif f["spare_s"] is not None and f["spare_s"] >= 1.0:
            say(f"At the flag {f['left']:.1f}{u} was left. The dash aims for 1; the rest took "
                f"about {f['spare_s']:.0f} s to fuel.")

    head("Fuel" if f["unit"] != "%VE" else "Virtual energy")
    if f["burn"]:
        text = f"You used {f['burn']:.2f}{u} a lap on clean laps."
        if f["normal"]:
            saved = 100 * (1 - f["burn"] / f["normal"])
            text += (f" Your normal is {f['normal']:.2f}, so you "
                     + (f"saved {saved:.0f}%." if saved >= 1 else
                        f"used {-saved:.0f}% more." if saved <= -1 else "drove as usual."))
        say(text)
    if f["left"] is not None and f["burn"]:
        say(f"What was left at the flag was good for {f['left'] / f['burn']:.1f} of a lap.")

    head("The lap count")
    c = f["count"]
    if c:
        say(f"It became {f['laps']}. The dash began with {c['first']}"
            + (f" and said {c['low']} to {c['high']} along the way" if c["low"] != c["high"] else "")
            + (f". From lap {c['right_from']} on it was right for good."
               if c["right_from"] else ". It was not right at the end.")
            + f" It was right {c['share']:.0%} of the time.")
    else:
        say("Not known: there is no finish in the log, or no plan was made.")

    head("What the dash asked for")
    items = _calls(f)
    if items:
        out.append(_table(["Lap", "Call", "Stood for"], items, "calls"))
    else:
        say("No plan was made in this race.")

    d = f["damage"]
    if d:
        head("Damage")
        say(f"From lap {d['lap']}, up to {d['seconds']:.0f} s of repair.")
        if d["loss"] is not None:
            say(f"Your {d['after']} clean laps after the last hit were {abs(d['loss']):.1f} s "
                + ("slower" if d["loss"] > 0 else "quicker") + " than those before the first.")
        else:
            say("Not enough clean laps before and after it to say what it cost you a lap.")
        if d["said"]:
            say("The dash said: " + {"no": "repair not worth it.",
                                     "yes": "repair likely pays off."}[d["said"]])

    head("Laps")
    if f["pace"]:
        say(f"Usual lap {_time(f['pace'])}, best {_time(f['best'])}. Read from the log, so good to "
            "a few tenths of a second."
            + (f" The game gives fuel in steps of {f['step']:.1f} L, so one lap's use can be "
               "that far out; the average is not." if f["step"] else ""))
    out.append(_table(["Lap", "Time", "Used", ""],
                      [[x["lap"], _time(x["time"]), _n(x["used"], u, 2),
                        "pit" if x["pit"] else ""] for x in f["lap_list"]]))

    if f["warned"]:
        head("Warnings shown")
        out.append(_table(["Warning", "Time on screen"],
                          [[t[:1].upper() + t[1:], f"{s:.0f} s"] for t, s in f["warned"]]))
    title = e(f"Race report: {f['track']}")
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{title}</title><style>{STYLE}</style></head><body><main>"
            + "".join(out) + "</main></body></html>")


def _calls(f) -> list[list[str]]:
    rows = []
    for v, a, b in f["stop_runs"]:
        rows.append((a["elapsed"], a["my_laps"] + 1, f"{_stops(v)} in the race".capitalize(),
                     b["elapsed"] - a["elapsed"]))
    for v, a, b in f["step_runs"]:
        rows.append((a["elapsed"], a["my_laps"] + 1, f"Save Target +{v}",
                     b["elapsed"] - a["elapsed"]))
    # The short ones are told above, together.
    return [[lap, text, _time(s)] for _, lap, text, s in sorted(rows, key=lambda r: r[0])
            if s >= HOP or len(rows) == 1]


# --- the command --------------------------------------------------------------

def newest(directory: Optional[str] = None) -> Optional[tuple[str, list[dict]]]:
    """The last race in the newest log that has one."""
    logs = sorted(glob.glob(os.path.join(directory or default_log_dir(), "usd-*.jsonl")),
                  key=os.path.getmtime, reverse=True)
    for path in logs:
        found = races(read(path))
        if found:
            return path, found[-1]
    return None


def finished(path: str) -> Optional[dict[str, Any]]:
    """The facts of the race just finished, for the screen after the flag."""
    found = races(read(path))
    if not found or not found[-1][-1].get("finished"):
        return None
    return facts(found[-1])


def write(path: Optional[str] = None, to: Optional[str] = None,
          directory: Optional[str] = None) -> Optional[str]:
    """Report on the last race in this log, or in the newest; where it went."""
    if path:
        found = races(read(path))
        if not found:
            return None
        race = found[-1]
    else:
        got = newest(directory)
        if got is None:
            return None
        path, race = got
    to = to or os.path.splitext(path)[0].replace("usd-", "report-", 1) + ".html"
    with open(to, "w", encoding="utf-8") as fh:
        fh.write(page(facts(race)))
    return to
