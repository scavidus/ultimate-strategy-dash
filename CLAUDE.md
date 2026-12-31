# Ultimate Strategy Dash — project context for Claude Code

Live fuel and pit strategy on a dash screen, for timed races in **Le Mans
Ultimate and RaceRoom**. The two are equals (the owner, 24 Dec 2026): say in every
text what holds for which, never "LMU, and RaceRoom too". Python 3.10+, **stdlib only** (tkinter for the
window). Developed and run on the Windows PC that runs the game. The
owner races both and will drive this from here.

Read `README.md` for what the app does and `QUICKSTART.txt` for how it is used.
This file is about how to work on it without undoing decisions already made.

## Where it lives

- **The name** is Ultimate Strategy Dash, everywhere; `usd` where it has to be
  short: the package and command, `%APPDATA%\usd`, the `usd-*.jsonl` logs (the
  owner, 24 Dec 2026). No other name in code, texts or paths. The data went along.
- GitHub: https://github.com/scavidus/ultimate-strategy-dash, remote
  `origin`, branch `main`. MIT licence (`LICENSE`).
- **No personal details in the repo**: no real names (drivers' neither), email
  addresses or home folders, in files or commits. Whoever asked for something
  is "the owner". Commits are signed Scavidus with GitHub's no-reply address. `gh` is signed in; git uses https via its credential helper.
- Commit only when the owner asks, and push only when the owner asks - committing
  does not imply pushing. Commit messages end with the Co-Authored-By line.

## Versions and the changelog (the owner, 14 Dec 2026)

- `usd.__version__` is MAJOR.MINOR.PATCH: major = what the owner sees or how
  they use it changes (redesign, a key or view removed); minor = something
  added; patch = a fix. Docs-only or CLAUDE.md-only commits: no bump.
- EVERY commit that changes the app bumps `__version__` AND adds its entry at
  the top of `docs/CHANGELOG.md` (`## X.Y.Z — YYYY-MM-DD`, bullets in the user's
  terms: what they see and why), in the same commit. Then rebuild the PDF
  (`python tools/changelog.py`) and the manual (its cover shows the version).
  `test_manual.TestTheChangelog` fails if the two disagree.
- Tag the commit `vX.Y.Z` (annotated). Pushing: `git push origin main --tags`,
  only when the owner asks.
- 1.0.0-2.6.1 were numbered afterwards from the history (tags on the old
  commits); the app reported 1.0.0 throughout that time.
- The version shows in `--version`, the window title, the console header,
  the race log (`"app"` on every line) and the manual cover.

## Run things

```bat
make-shortcut.bat         desktop and Start menu shortcuts (pythonw, no terminal)
run.bat                   the overlay (reads the game); no terminal unless given arguments
practice.bat              the overlay against a simulated race (--source sim)
discover.bat              what each game exposes, written to discover.txt
report.bat                a page about the last race, from its log (usd/report.py)
config.bat                show the settings in force and where they came from
build-manual.bat          rebuild docs/Ultimate-Strategy-Dash-Manual.pdf (screenshots, then the PDF)
run.bat selftest          the test suite  (python -m unittest discover -s tests)
run.bat --console         same numbers as text, in a terminal
```

`python -m usd --help` lists everything. `launcher.py` + `build-exe.bat`
make a PyInstaller exe; optional.

## Layout

```
usd/strategy.py          race-end prediction + fuel maths. Pure, unit-agnostic, heavily tested.
usd/estimator.py         turns telemetry snapshots into steady inputs (pace, burn, ratio, clock check)
usd/energy.py            virtual energy <-> litres; fuel-ratio tracking; refuel-rate learner
usd/render.py            the "advice" (what to do) + all text formatting. Testable without a display.
usd/tracks.py            per-track pit lane time, matched loosely from the reported track name
usd/racelog.py           one JSON line per couple of seconds of what each plan was built from
usd/report.py            the report after a race: facts from a log, then a page. Never another driver's name in it
usd/burns.py             normal burn per track and class: base figures, until the owner's own take over
usd/weather.py           is the line wet, is it drying, and the lap times of the rest of the race
usd/startfuel.py         START WITH: the fuel (or %VE) for the race, before it starts
usd/learned.py           normal burns, race pace, lane loss per track + tyre-stop time per class, kept between races (learned.json)
tools/                   build-time only, never imported by the app:
tools/minipdf.py           a small PDF writer + PNG reader (stdlib, no libraries)
tools/shots.py             captures docs/manual-*.png from the real overlay (Windows)
tools/testscreen.py        puts test and screenshot windows on the AOC above the racing screens
tools/icon.py              draws usd/dash.ico from ui.CAR; rebuild it when the car changes
tools/shortcut.py          what make-shortcut.bat runs
tools/scenarios.py         whole races driven by the screen's advice: run before and after a strategy change
tools/burns.py             made usd/burns.py from TinyPedal's files; the app never reads TinyPedal
tools/manual.py            the manual's text; builds docs/Ultimate-Strategy-Dash-Manual.pdf
usd/tyres.py             do four new tyres win their time back at the next stop
usd/damage.py            what damage costs a lap, from your own laps; is the repair worth it
usd/chime.py             the sound when the Save Target changes (winsound); played from `_tick` only
usd/ui.py                the tkinter overlay. Thin shell over render.py.
usd/app.py               Engine: source selection/fallback, readout assembly
usd/update.py            is there a newer version on GitHub: reads `__version__` on main, once, from `run_window` only.
                         It offers the zip of tag vX.Y.Z on the waiting screen, so push main and tags TOGETHER.
                         Never replaces files itself, never over a race, silent when offline
usd/windowless.py        no terminal under pythonw: prints go to app.log, a crash gets a box
usd/sources/             rest.py (LMU REST API, primary), sharedmem.py (rF2 plugin, fallback), sim.py,
                         r3e.py + r3elayout.py (RaceRoom's "$R3E" shared memory, after LMU's)
usd/config.py            settings (%APPDATA%\usd\config.json)
tests/                   1251 tests. UI tests need a display and skip without one.
```

## Rules that must survive future changes

These were each arrived at the hard way. Do not relax them without asking.

1. **Plan in whatever limits the stint, and only ever in one unit at a time.**
   For Hypercar and LMGT3 that is virtual energy: `plan_stop` is fed %VE/lap,
   a 100% tank, %VE/s, and litres are display only. LMP2 and LMP3 carry no
   VE, so the tank is the limit and the same maths runs in litres — it never
   knew which unit it was in, only that every quantity fed to it matched.
   `Estimate.uses_energy` / `limit_level` / `limit_per_lap` / `limit_capacity`
   are the seam; `app.readout` builds `FuelSettings` from them.
   - `estimator.limited_by_fuel` decides, from the CAR CLASS. Not from
     whether telemetry reports VE: shared memory serves no VE field for
     anybody, and a GT3 read that way has its VE derived from the ratio.
     Confirmed strings from a real Monza grid: `LMP2_ELMS` and `GT3` — the
     match is a substring, because neither is the name anyone expects.
   - **There is a third unit, `"% tank"`.** The REST API serves no tank size
     at all, so a car whose class nobody can size reads 0.0 litres —
     `interpret_fuel` cannot turn a 0-1 fraction into litres without one.
     Rather than show nothing, the plan runs in percent of the tank, which
     every source and class can give. It is labelled `% TANK`, never `L`: a
     percentage typed into a menu asking for litres is a race thrown away.
   - **One tank size is one car.** `tank_capacity` is a single figure, so a
     driver who races both an LMP2 and an LMP3 has it wrong for one of them.
     `config.capacity_for_class` resolves it from the class, in this order:
     the user's `tank_capacities`, then `TANK_CAPACITY_BY_CLASS`, then the
     single figure. Keys match as fragments of the reported class, longest
     first. A capacity the game reports (`mFuelCapacity`) beats all of it —
     the one number nobody had to type.
   - **"The LMP2 tank" is not one number.** The car reported 63 L at Monza (Sep
     2026) and 75 L at Watkins Glen (24 Dec 2026, class `LMP2`, an Oreca). Planned
     as 63, every fill in litres was a sixth short, so it is READ:
     `rest.tank_of`, `fuelInfo.maxFuel` of `RepairAndRefuel`, once a car and
     never after the first lap. The table is the fallback and errs large: a tank
     taken for too small gives too few litres. Only for cars without VE: what a
     known tank would switch on for a GT3 (litres "reported", so FUEL LIMITS and
     SET RATIO off them) has not been tried live.
   - Only add a class to `TANK_CAPACITY_BY_CLASS` when **every** car in it
     carries the same tank, and only on a figure from telemetry or from
     someone reading that exact car's garage screen. Never from a spec sheet
     or a recollection — including the user's, as above. It scales every
     litre on screen.
   - The match is on the class string, alnum-stripped both sides, so `LMP2`
     catches `LMP2_WEC`, `LMP2 Pro-Am` and even `LMP 2`. Confirmed strings
     from real grids: `LMP2_ELMS`, `LMP2`, `GT3`. A miss is not silent:
     `limited_by_fuel`'s fallback still catches it (the REST API serves
     `veFraction: 0.0` with a real `fuelFraction`, confirmed in the Monza
     capture), so the plan stays in litres and the tank falls to `(config)`
     with a warning.
   - **Shared memory opens a session with stale frames.** A real Monza log
     reads `mFuel` 100.0 and `mFuelCapacity` 100.0 for the first 1.2 s on a
     63 L car, then settles. Harmless there — no plan is made at lap 0 — so
     the estimator ignores a capacity change before the first lap and latches
     a warning for one after it. The `Estimator` is **not** rebuilt between
     sessions of the same car at the same track. **Another class or track starts
     it afresh** (`Engine._watch_the_car`, 27 Dec 2026: an LMP2 after a GT3 was
     planned in %VE), with all of `Engine._new_car`: put new per-race state in there.
     At once in a new session, else after `CAR_SETTLED` (3) readings, as one
     glitched frame must not wipe a race. It does notice a new session — session time
     running back by more than `NEW_SESSION_REWIND` (30 s) — and then drops
     only what is indexed by lap number: per-car pit visits and stop counts,
     crossing baselines, the leader-pool burn trackers, and any refuel or
     service visit in progress. Pace, our burn samples and measured refuel and
     service figures are kept on purpose. Lap count going down alone is NOT a
     trigger: one glitched frame must not wipe a race's pit history.
   - The resolved name rides along as `Snapshot.fuel_capacity_from` ->
     `Estimate.limit_capacity_from` so the console reads `tank 75 L (LMP2 spec)`
     / `(LMP2)` / `(car)` / `(config)`. Landing on `(config)` means nobody
     could size this car, and `app.readout` warns rather than planning on it.
   - Never let `infer_from_capacity` fabricate a ratio for a fuel-only car.
     Dividing its litres by one gives a plausible-looking percentage that its
     pit menu has never heard of. `_litres_only` short-circuits that.
   - The unit is settled on the first frame that can answer and then left
     alone, so one dropped reading cannot flip a race mid-stint.
25. **Burn per lap in litres uses the ACTUAL ratio, never the pit menu's.**
    `Estimate.burn_ratio` (`energy.actual_ratio`): litres over %VE aboard as
    the API reports them ("api"), then litres over %VE burnt per lap
    ("burn"), the menu (`fuel_ratio` from RepairAndRefuel) only as a last
    resort - and only from litres the game reports, never ones derived from
    a ratio. No API field for the actual ratio is known; if `discover` ever
    finds one, it goes first. The overlay shows no ratio since 6.0.0,
    only SET RATIO x.xx when there is something to do. The menu
    figure is never shown as the car's: nobody sets the ratio. It stays only
    as the litre-conversion last resort.
2. **The fuel ratio is measured, never configured.** There is no
   `fuel_ratio` setting and there must not be one: nobody sets the ratio. It
   is fuel burnt per %VE, a result of throttle use and driving style, so it
   moves as the driver drives. Do not describe it anywhere as a garage or
   pit-menu setting.
   Precedence: telemetry > observed (VE and litres seen together) > inferred
   (tank size). Litres the app *derived* itself are never fed back as
   evidence (`Snapshot.fuel_is_reported`) - that would confirm any wrong ratio.
3. **The current tank level is read from the game, not computed.** The ratio
   only converts an *amount of energy* to litres.
4. **Headline numbers are levels to FILL TO** (arrival + add, capped at 100%),
   because that is what LMU's pit menu asks for. `plan.fill_to*`, not `plan.add`.
5. **Any chance of an extra lap above 0% -> the recommended load covers it.**
   Decided in `strategy.plan_stop`, not in the display. `confidence` can only
   push the count higher. Up to `split_threshold` (5%; was 10% until the owner lowered it, 15 Dec 2026) both SAFE and RISKY
   levels are shown; above it, SAFE only. **The last
   fill also takes an extra lap `FILL_CUSHION` (10 s) short of possible**
   (`slack` from the odds; 19 Dec 2026): the odds said 0, the stop was made
   and 0.1% turned up with the tank a lap short. Only the fill LEVELS move,
   never the count, the stops or a warning. With no stop left and the lap
   aboard the pill is ENOUGH FOR EXTRA LAP, green (`render.extra_lap_aboard`).
   **That is for a FILL. No stop is
   planned only for an extra lap at or under `split_threshold`**
   (`plan_stop(stay_out_chance)`, `laps_to_reach`, `short_if_extra_lap`;
   the owner, 15 Dec 2026): a tank that reaches the likely flag stays out, shown
   as NEED TO FINISH 22.7 LAPS / IF 23.7 LAPS (from `EXTRA_SHOWN`, 1%). **While a stop can still be made
   `LATER_LAPS` (2) crossings on, the limit is `LATER_CHANCE` (35%)** (16 Dec
   2026; 3 until 25 Dec 2026, which called a splash with a lap in hand): at Watkins Glen the 5% rule asked for a stop thirty laps early over
   a 20% chance, on a race +3 made without one. The goal then names the
   fallback lap. Skipping the stop gains its time, which can itself add a
   lap: `_without_stopping` takes the odds from a plan WITHOUT the stop, and
   `by_the_odds` lets them, not the timeline's seconds, say the likely lap. Above it the lap must be covered, by a
   save if fastest, else a stop. Decided once, so both cards always agree. Red = only when the tank cannot hold
   the safe load (`recommended_limited`) at the planned stop either
   (`waiting_covers`: short only if you came in now, window open or not -> yellow).
6. **Never trust the inputs blindly.** The race clock is verified against wall
   time (`ClockMonitor`) and the app refuses to plan if it is wrong - a missing
   elapsed-time field once doubled every lap count. Lap times are also timed
   independently from crossings and override the API's value on disagreement.
7. **`source: "sim"` is never honoured from the config file** (practice mode is
   command-line only) and the window persists only `Config.UI_OWNED` on quit.
   Both were bugs that replayed a simulation instead of the real race.
   `persist_ui_state` edits the raw JSON - it never writes defaults into the
   file (that froze the owner's tyre time at 12 s after the default became 13),
   and leaves an unreadable file alone. Only `--write-config` writes the lot.
   **What is wrong in the file is said on the dash** (`Config.load_notes`, 27 Dec
   2026), after all there is to say about the race; a new number setting gets its
   bounds in `config.LIMITS`.
7b. **By default a window, on a display that exists** (`screen: "saved"`,
   `ui.visible_spot`; the owner, 23 Dec 2026, for others who download it). The owner's
   own config.json says `"screen": "smallest"`: **fullscreen on the SMALLEST
   display** (with `fullscreen`; asked 14 Dec 2026 - the 1024x600 dash screen,
   which Windows calls DISPLAY5; Surround counts as one display). Never Tk's
   `-fullscreen`: on Windows it fills the PRIMARY display - the three racing
   screens - and did, on the first try. `ui.fill_display` strips the caption
   and frame and SetWindowPos-es the window over the display, then checks
   the rect; if it is not exact it falls back to a plain window there.
   Fullscreen, quitting does not save the position (`window_x/y` keep the
   windowed one) and dragging is off. Single display: never fullscreen.
   At 1024x600 the layout needs 539 px.
8. **Refuel rate:** community baseline 0.4 s per 1% VE, refined by measured
   stops (`RefuelRateLearner`), never replaced outright by one sample. A
   visit with any jump faster than `MAX_RATE_FACTOR` (3x) the baseline is a
   garage refill and is discarded whole - one at 17.6 %VE/s once planned a
   50 s stop at 13 s. The cap is relative so it holds in litres too.
   **Stop time = lane + fuelling + overhead + other service.** In LMU the
   crew refuels first and changes tyres after - never alongside - so tyres
   add to the fuelling and hide none of it (the owner confirmed, 13 Dec 2026;
   four tyres timed in game at 13 s by the owner, 14 Dec 2026 - published
   said ~12; ~5 s for two). **Tyres come from the
   game's pit menu** (`GET /rest/garage/PitMenu/receivePitMenu`,
   `rest.tyres_in_pit_menu` -> `Snapshot.pit_menu_tyres`, 0-4, None if
   unreadable; row names "TIRES:"/"FL TIRE:" with "No Change" are from
   simdex-org/pit-wall and NOT yet verified on a live game). NEVER call or
   GET `loadPitMenu` - it writes the menu. The menu alone
   decides (`Engine.tyre_plan` -> (count, "menu"/"unread")); unread plans no
   tyres. There is NO `t` key: removed 15 Dec 2026 (the owner). The third tile
   states it - `+13s` `4 TYRES`, `NO` `TYRE CHANGE`, `--` `TYRES > NOT READ`.
   One or two tyres cost `tyre_change_time_two` (5 s)
   and are not learned, nor is any stop (or lane) with over `MAX_STOP_GAP` (2 s)
   between the readings at the hose-out or the car leaving; three or four are charged at `ServiceLearner.measured` or
   `tyre_change_time` (13 s). `ServiceLearner` keeps the time standing still
   AFTER fuelling and overhead - the tyre change itself - not the whole
   stop. `tyre_service_time` and learned `tyre_service` were whole stops
   timed under the old parallel model; both are deliberately not read. With tyres planned, SAFE must still cover the lap
   count of a stop WITHOUT them (`cover_laps` in `plan_stop`): a stop
   planned too long under-counts laps. **Every stop to the flag is charged**
   (`strategy.stop_delays`), capped at the fewest stops the fuel aboard now
   needs - counting a stop that never comes under-fuels by a lap. Replayed
   against the September logs, SAFE reached the true flag in every frame.
   **Damage repair (15 Dec 2026).** `GET /rest/strategy/pitstop-estimate`
   `damage` = seconds for the damage on the car (others recorded 30 for a
   body knock, 113-130 with bent suspension; adds to fuel and tyres; up to
   5 s random delay on top, unannounced) -> `Snapshot.repair_seconds`. The
   menu's `DAMAGE:` row ("N/A" / Do Not Repair / Repair Body / Repair All)
   -> `repair_choice`. `Snapshot.repair_booked` is what the stop will do.
   `FuelSettings.repair_time` is charged ONCE, at the next stop - never put
   it in `other_service_time`, which is every stop. A pending penalty zeroes
   the estimate: the last figure is kept. A repair-only stop is not
   `phantom`. SAFE covers the repair being called off only where the tank
   has room. Skipping the last stop never counts the repair as time gained.
   A booked repair does NOT force the stop: LMU books one by itself on any
   damage and the driver can still change it, so it is never a final
   decision. So neither `_cover_the_lap` nor the lap count by the odds
   (`plan_stop`, `by_the_odds`) looks at it; one without the other hops. Saving to skip the last stop stays on offer (the owner, 15 Dec 2026).
   `ServiceLearner` drops any visit with a repair. Shown in the FOURTH
   tile, beside the tyres (the owner, 15 Dec 2026; it was a title-bar pill for
   one version): `render.repair_tile`. **It names the break-even**
   (`repair_pays`, 27 Dec 2026): repair seconds, plus the lane with no stop planned, over
   the laps after the first lap the stop can be made on (from the planned one it read 30 s).
   **New tyres or not** (`usd/tyres.py`, 27 Dec 2026, asked for by the owner): in the tyre
   tile, `render.tyre_tile`. Wear is `wearables.tires` (tread LEFT, 1.0 new, FL FR RL RR)
   on the `TireManagement` page, from two published programs; seen live 30 Dec 2026 (an
   LMP2 at Le Mans: 0.957 to 0.913 over five laps front left). It advises only: the plan goes by the pit menu.
   KEEP needs every curve against a change, NEW every curve for one; silence is meant.
   KEEP was tested on 2,113 last stops, NEW could not be: do not drop the LIKELY.
   **Then which side of it you are on** (`usd/damage.py`, asked for the same day): own
   clean laps before and since the hit. NOT WORTH IT was right 97%, PAYS OFF 66% (45 calls, +31 s
   each), so that says LIKELY and is held to stops made anyway and repairs up to 60 s: beyond
   that 15 of 34 were right. Do not widen it without such a test. A pit lap
   picked by traffic was worked out too: 0.3 s a stop over 7,765 stops, not built.
   From other projects' recordings, NOT yet seen on the owner's game.
9. **One meaning per colour** in the overlay: green = safe, yellow = a risk
   exists, red = the tank cannot hold it, blue = strategy (a goal that
   depends on saving fuel), neutral = a plain goal or prose. Blue is never used for anything else.
   Violet (`LIT`) is a figure in a line of words about a lap count: the
   seconds under the bar, 27.4 IF EXTRA LAP in a tile, the laps SAFE and RISKY get you (`Caption`; the owner, 23 Dec 2026).
   The lap-count pill is coloured by its own word (`ui.pill_colour`), never
   by the advice level: SURE green, MAYBE ONE LAP LESS yellow (5% or more of
   one lap fewer; SURE was said over 30% on 16 Dec 2026),
   EXTRA LAP yellow (red if the tank
   cannot hold it), LAP COUNT ESTIMATED grey (was TOO EARLY TO TELL). It stands under the middle of the margin
   bar, never in the title bar (the owner, 23 Dec 2026). The LAPS TO FLAG tile number likewise.
   **Bright only** (the owner, 14 Dec 2026): the dash screen is a cheap panel
   on which grey text and dark tints vanish. Text is white or near-white
   (`DIM` is a light grey, `FAINT` = `DIM`), pills are solid colour with
   dark text (`ON_COLOUR`), nothing is written inside a bar. No coloured stripes on card edges - the owner found them
   confusing; colour goes on the number, never on a border.
   **The look: "Quiet" (7.0.0, 23 Dec 2026; the owner chose it from three
   previews over solid colour blocks and a list layout).** The goal, the
   fill and the four tiles are panels (`_card`, `_tile`, `PANEL`), and spare height goes mostly to
   the gaps below them (`main.rowconfigure`; the lower half was crowded); timeline and bar sit
   on the window (`BG`). **The bars never move** with what stands round them
   (the owner, 23 Dec 2026): rows have the height of the most they can hold
   (`_hold_rows`; panels and tiles keep the size they ask for), the timeline keeps room for three digits, a warning goes on
   the title row (`foot`), never in a strip of its own. A test holds it. **The timeline and
   the bar at the bottom are one size**, one over the other: `_bar_end`,
   `_bar_sizes` (same day). **Left and right mirror each
   other** (the owner, 23 Dec 2026: "keep an eye on that kind of symmetry
   everywhere"): the same gap from a bar to what stands at either end, the same
   margin outside, one inset in all panels. Measure the pixels of a screenshot,
   not the paddings: type and marks bring blanks of their own. The same up and down: words in a box
   are centred by their capitals (`caps_top`), not by their line. The burn is a
   small gauge in the goal's top right corner, the top one of three cells (burn, lap,
   Save Target; `CELL`, one width and colour, 26 Dec 2026), so titles
   stay short enough to end before it (`_draw_gauge`, 8.0.0): last lap, difference
   and a short line; its target is the goal's note. Its state pills are gone
   (the owner). No outlines anywhere, bars are thin (`line_w`, `_gauge_size`), and their marker is
   white or solid on top. `PANEL` (`#364a6d`) was picked by the owner on the
   dash screen itself, out of five (8.0.0): `#202c40` was hardly visible there.
   Do not darken it from a screenshot; lighter, and red on it drops under 3:1. Numbers are SemiBold, words the regular
   cut (`f_title`, `f_note`, `f_cap`; `f_pill` for calls). `Pill(quiet=True)`,
   the lap count, is words only until it is red: solid = asks for
   something. Everything is square, the pins and the markers too, and NOW on the timeline is
   a pixel-art BMW M4 GT3 as high as the chequer (`CAR`, `_car`; the owner,
   23 Dec 2026): round corners
   were built and taken out, tkinter draws them stepped. A unit sits on its
   number's baseline via `_base`. With no plan `_show_live` swaps everything
   for `wait_card`. No shadows or animation, one gradient: the margin bar
   (`_bar_shade`). **Keep it light** (the owner): a steady update, draw and paint,
   is about 6 ms of processor time; a forced re-layout every frame is ~70, so
   never let a widget change size with a changing number.
   **One case, too: everything on screen is in capitals** (`ui.caps`),
   units excepted (`29s`, `84 L`, `x2`, `s/%`). **L = litres, always;
   laps are written out, LAP for exactly one** (`render.with_laps`; the owner,
   23 Dec 2026, after a try with l and L). In the tiles and on the bar's marker the unit is as big as the number, and a tile's
   caption is one line under it. It is enforced by the
   `Label`/`Canvas` subclasses in `ui.py` - create widgets with those, never
   `tk.Label`/`tk.Canvas`, or lower case creeps back in.
10. **The app refuses to show a number it cannot stand behind** rather than
    guessing. "waiting for ..." is a feature. A burn from an earlier race there
    (`learned.json`, `burns.BURNS`) is a number it can: since 6.1.0 the plan is
    up on the grid (`Engine._before_the_first_lap`, races only), marked FROM
    EARLIER RACES, and stands until a full lap is measured - the part-lap
    figure only tells a double-fuel race (`burns.expected_burn`). The leader's
    lap is then `CLASS_PACE` against yours, a rough figure, so the count is an
    ESTIMATE without odds (`laps_are_a_guess`) until both have done a lap.
    Then it fades out over five measured laps (`burns.mixed_burn`, weights
    `EARLIER_LAPS`), only within 3-5% of what is measured: mixed regardless it
    was up to 2 laps wrong in both races spent saving. Energy and fuel are
    scaled together, or the ratio would move; what is remembered is
    `Estimate.burn_measured`, against `_burn_known` from before the session.
    Replayed on Spa from the built-in burn: lap 20, 39-40%, flag 28, as raced.
11. **One layout, scaled to fit — never a second layout.** Every font *and
    every gap* in `ui.py` is a multiple of `BASE_W x BASE_H` (1280x720), and
    a window of any other size is a scale factor (`fit_scale`) applied to
    that. `fit_scale(BASE_W, BASE_H)` must stay exactly 1.0, or every
    existing window and the screenshot in `docs/` silently change. It takes
    the *smaller* of the two axis ratios: scaling by the larger pushes the
    margin bar off the bottom. If a size ever needs its own arrangement,
    change this one — do not add a branch.
    - Paddings go through `Overlay._pad`, never raw pixels. Unscaled gaps
      cost proportionally more the smaller the window gets, and are what
      stopped the layout going below about 0.7 before they were fixed.
    - `MIN_SCALE` (0.65) is measured, not chosen: a font
      rounded to whole points stops shrinking as fast as its box. Re-measure
      it if the layout changes; `tests/test_ui.py` pins it.
    - `minsize` is asked of the built layout (`winfo_reqwidth/reqheight`),
      not derived from a constant — a constant for it was two pixels short
      at 0.707 and nobody would have noticed until the window was dragged.
15. **A race clock at zero is a state, not a fault.** A timed race ends on the
    leader's next crossing AFTER the clock expires, so the final lap or two
    are always run on a clock reading zero. `ClockMonitor` read that flat
    clock as "not counting down - the game is paused, or the clock field is
    wrong" and blanked the overlay through the closing laps of two races.
    `expired` + `verified` is the distinction: a clock that has run out was
    ticking a moment ago, one whose field was never found never has been.
    The app keeps planning through it — with nothing on the clock the
    leader's very next crossing is the flag, which `predict_race_end`
    already handles.
16. **`laps_to_flag` counts CROSSINGS; the distance is a separate number.**
    Plan on crossings; SHOW the distance, to a tenth, for every lap count
    (the owner, 15 Dec 2026), all through `render.laps_text` so they never differ
    by the part-lap. It was whole on the tile before, because the distance
    once read as a lap short - do not go back without asking. Lap NUMBERS
    (`LAP 43`, the timeline) stay whole. LAPS OF VE/FUEL
    (`render.limit_name`: the limiting one, as the gauge; held in the pits)
    is `laps_of_fuel`, from here and this lap included, so it compares with
    the goal's laps. With no stop left the first tile is IN THE TANK and the
    third LEFT AT THE FLAG (`ui._set_last_stint`; 1.5 at Spa's lap 22, 1.42 in
    the end); shown only with no stop left, the tile is IF YOU STOP NOW
    before that (6.0.0). `laps_can_stay_out` (beyond this lap,
    the continuous `latest_possible_stop - 1`) only drives PIT THIS LAP, the
    timeline and the console. **The reserve only counts when choosing a
    fill**, never to call a stop, a save or a burn too high on a tank that
    reaches the flag (`FuelSettings.finish_reserve`, the owner 15 Dec 2026; the
    alarm is `StopPlan.burn_that_does`, never the target's `finish_per_lap`; 26 Dec
    2026: red for 68% of a race ending with 0.6 L). `Engine._stay_out`: short of that
    sliver only, a stop has to stand for a minute, or till 70% of the lap before
    the last; on the last lap none at all; short of the flag itself, at once. `_save_it_home`: in the last
    3 laps a save of up to 5% goes before a stop, without its minute; never more,
    as nothing puts it right after the last pit entry. So
    tile, call and burn limit turn together. The tile's colour is `ui.fuel_colour`: green = a lap
    or more to spare at the flag, yellow = less, red = up
    to a lap short (not while in the pits), white = further off.
    **"27 OR 28"** (`StopPlan.or_laps`, `Engine._other_lap`): named from a 35%
    chance of the other lap until under 25%, yellow, in pill, timeline and goal.
20. **The laps tile is the LIKELY count, the covered one under it** ("8.0
    LAPS TO FLAG / 9.0 IF EXTRA LAP"; the owner, 15 Dec 2026). It was the other
    way round, since on a September race the bare count was right on 18% of
    frames and the covered one on 84% - but that was before rules 17 and 18.
    Replayed with today's maths, the three finished races since then never
    had the likely count short at odds of 10% or less. The SAFE fill still
    names the covered count (`to_run_text`); the timeline's flag is the
    likely one.
17. **Never divide time-into-lap by the LAST lap time.** That ratio pins at
    1.0 for the whole of any lap slower than the one before it, so a car
    reads as being at the line with fifteen seconds still to run. It can
    only ever make a car look further round than it is, so the leader's flag
    is always predicted early and our own lap count always comes out short —
    and because `lap_count_distribution` starts from the same figure, it
    reports the wrong answer as a certainty. It cost a race: 4% chance, ran
    dry. Use `estimator.lap_fraction_of` — time into the lap over the
    game's OWN reference lap (`estimated_lap_time`), else the car's MEDIAN
    pace, distance round the lap as the fallback. `timeIntoLap` is no
    stopwatch: it is the distance round read off one reference lap, shared by
    all cars (cars level on a grid read the same). Over its own 96 s a
    Hypercar ran 14% fast and stood at 1.0 for 12 s a lap (16 Dec 2026).
18. **Three things bias the lap count the same way, and they compound.** All
    of them make it read one lap short, which is the direction that empties
    the tank. Rule 17 is the first. The others: a pit stop charged to the
    timeline for a stop that will not be made, and a lane time charged as
    time SPENT rather than time LOST (`tracks.net_lane_loss` takes off the
    driving it replaces, ~7s at Spa). Anything new that shifts a crossing:
    check which way it errs.
19. **"Will there be a stop?" is asked of the TANK, not of the stop's own
    fuel sum.** `plan_stop` always plans the next stop, so after the last
    one it went on charging a pit lane that would never be entered again,
    and those thirty seconds took a lap off the count for the whole final
    stint. The test is `fuel_now < need_without_stopping`, on the timeline
    where no stop happens. It is decided ONCE, after the loop: the two
    questions answer each other ("no fuel needed, so no stop" / "no stop,
    so fuel needed") and iterating them oscillates rather than settling.
    The `phantom` clause catches the other end - nearly dry with a lap still
    owed, where both are true at once - and takes the reading that does not
    call the race done.
13. **The odds must carry the stops, not just the lap-time scatter.** The
    first real race ended one lap longer than a "<1%" allowed for. Scatter
    is a few seconds; a stop is forty, and the leader's count was a guess.
    `lap_count_distribution` now draws every stop's lane time around its
    figure (`pit_loss_sigma`, from `pit_loss_uncertainty`) and, when the
    leader's stop count is still in doubt (`CarTiming.pit_stops_uncertain`,
    from `Estimate.leader_stops_uncertain`), gives them one more stop in
    half the runs. That doubt is now usually resolved by measurement — see
    *The leader's stops* — and the coin flip is the fallback, not the norm. The pure maths defaults both to off so the tuned test
    scenarios stand; the app always turns them on. Never let an estimate of
    zero stops that is really an absence of evidence reach the plan as a
    certainty again.
14. **Fill-to levels round UP to whole numbers** (`fill_percent`,
    `fill_litres`); readings keep their decimals. The pit menu takes whole
    percents and a level rounded to nearest is a fill short by design.
12. **Reading order (8.0.0, the owner, 23 Dec 2026): goal + fill, timeline,
    tiles, margin bar.** The goal card (3/5 of the
    width) is the point of the screen: how many laps to the stop AND which
    lap that is, together. A first version named the lap three times and was
    sent back: say a thing once. The fill card (2/5) is the PLANNED stop's
    fill, as big as the goal's number and on its lines, unit and litres small
    beside each number (the owner, 23 Dec 2026: never a unit twice), and beside SAFE and RISKY the laps each
    gets you FROM NOW, not from the stop (`_fill_laps`; worked out from the level by
    `laps_on_fill`, so it can never promise more than the fill); a stop now is the second tile. No stop count, no extra-lap %, no
    options. At 1024x600 it needs 539 px. The bar
    holds the bottom edge and is packed before `main`, the only
    thing that expands.
    The bar is a number line (the owner, 14 Dec 2026): -1 LAP and EARLIER on
    the left, +1 LAP and LATER on the right. **The marker is the ODDS, not the
    seconds** (`render.odds_position`; the owner, 23 Dec 2026): 17 s of a 109 s lap
    stood in the red at a 4% chance, beside EXTRA LAP UNLIKELY. Sure is the
    middle, with a notch; it takes the side `risk_label` names, so the two
    can never disagree - keep them on one rule. Square root of the chance, or
    a few per cent would not show. It shades grey (a lap less: no alarm),
    green, yellow, red, never in zones (the owner, 16 Dec 2026).
    The marker carries the likely count; the captions give the seconds only,
    `IF LEADER Xs LATER` and `IF LEADER Ys EARLIER`. The counts n+1 and n-1
    stood before them until the owner dropped them (23 Dec 2026): -1 LAP and
    +1 LAP are right above. That row is big on purpose (`f_foot`,
    `f_call`; the owner, 23 Dec 2026: "crucial that it's readable at a glance"),
    which is why the captions do without LAPS and arrows - do not lengthen them. Those seconds live on the bar only;
    the leader-later/earlier tiles were dropped so a figure is shown once.
    There is NO details view: `d`, `_fit_details` and `render.detail_lines`
    were removed 14 Dec 2026 (the owner: "forget the details view") when the
    overlay went fullscreen on the 1024x600 dash. The diagnostics live in
    `--console` (`format_readout`, which gained the no-VE `Tank` line).
    Labels are kept SHORT so the type can be big. Fullscreen
    on a display below BASE size, `text_boost` grows type 15%, floors
    captions at 12 pt, gaps 0.6 (539/600 px). The status
    strip is one line, cut with an ellipsis (`_fit_line`).

21. **A target lap, never "save N laps"** (the owner, 16 Dec 2026, after giving up
    a race over a target that could not be made). `render.goal_view` and
    `fill_view` say everything on the two cards, testable without a window;
    the timeline is `Strategy.stop_laps`, the next stop's window
    (`Strategy.window`) green on it.
    **The target must be reachable: never past the game's Save Target at +3**
    (`MAX_SAVE_LAPS_PER_STINT`, `fuel_save_max_laps`). The game counts from a
    FIXED normal stint, so `strategy.lowest_burn` does too: capacity /
    (round(capacity / normal) + 3). Counted from the burn of the moment,
    every lap saved moved the target one on, to a lap +3 could not make. The
    limit held is half a lap over that (`Engine.SAVE_SLACK`): the game's
    target is a lap to REACH, and two photos of its fuel page (25.8 laps at
    2.86 with 73.74%, 30.1 at 2.85 with 85.73%, both +2, Watkins Glen) both
    end on lap 35.1, so +3 ends on 36.1. Held to a bare 36 it refused a flag
    on lap 36 that +3 reached.
    `Strategy.options` = as now, + the one save that drops a stop within that
    limit. Fastest = lap time lost saving (`fuel_save_cost` s/lap per 1% less
    burn x laps left) less the stops dropped. **`fuel_save_cost` is 0.1% of
    the lap time per 1% (`SAVE_COST_SHARE`, 25 Dec 2026), measured between stints of
    the same driver; a number in the config is seconds. Lap to lap gives half as
    much: noise. It cannot be learnt from one driver's races. It was 0.08 s
    everywhere, from published guidance.** With it `SAVE_WINS_BY` went to 8 s and
    `SAVE_COST_DOUBT` to 1.15, the top of what was measured.
    **One stop left, the save is for BOTH stints** (8.13.1, `plan_fastest`): the
    option's burn is fuel over laps, but what is aboard at the stop is lost to a
    fill that only goes to full. So the burn is the stint after the stop's (whole
    reserve kept), or the one that makes the stop a lap later if that is more;
    under the limit, no save. This stint's target is never under `pit_per_lap`
    (mode "hold" when that is your burn), and `Strategy.next_short` says SAVE on
    the next stint of a plan without a save.
    **The call is steady** (`Engine._steady_plan`): a save is followed only
    after standing 60 s (`SAVE_STEADY`) a tenth of a lap (`SAVE_ROOM`) inside the
    limit, and dropped at once beyond it. The advice changed 24 times in that
    race; replayed, 4.
    **So are the flag's lap and the pit lap** (Spa, 16 Dec 2026). While a stop
    is left the count is the likeliest by the odds, not the timeline's seconds,
    and the one shown stays while it has `COUNT_HOLDS` (25%) or more
    (`_likely_count` -> `plan_stop(count_shift=)`; never allowed to change the
    number of stops). A later pit lap needs `STOP_ROOM` (0.2 lap) to spare
    (`keep_stop`, `keep_room`), and waits for a whole lap while the burn is
    provisional. Earlier is immediate. Replayed: 12+ changes became 3.
    The gauge: `Strategy.target_per_lap` as a line, the last lap -
    `Estimate.limit_last_lap`, None after a pit lap - as a marker, the delta
    above. With a stop to come the line is `pit_per_lap`, the most that still
    makes the goal's lap.
    `app` plans with `strategy.plan_fastest`: when saving is fastest it
    re-plans at the saving burn so stops, timeline and fills follow the
    recommended strategy (`Strategy.following_save`; options/best/now_per_lap
    kept from the flat-out plan - compare options against `options[0].stops`,
    never `stops_left`). One colour for how sure the lap count is
    (`ui.pill_colour`): pill, LAPS TO FLAG and the bar's marker.
    The bar is grey until `distribution_available`.
    **Last stint (stops_left == 0): the gauge line is `limit_per_lap`**,
    the most a lap may burn and still reach the flag (modes "hold" and
    "free"), never the average. The gauge (the owner, 16 Dec 2026):
    small since 8.0.0, figures fixed at its ends, `L` when fuel limits. `render.burn_too_high`
    compares it with `Estimate.limit_recent` - the mean of the last three
    CLEAN laps of this stint (`ConsumptionTracker.recent`, emptied by a pit
    visit) - and when over: the goal reads SAVE FUEL
    TO THE FLAG, and the text leads `Readout.warnings` (the owner, 14 Dec
    2026). Not with a stop to come: there it costs fuel, not the race.
    Before the stint's first clean lap the plan's own burn is judged, and
    only on a tank that is short (`left_at_flag` < 0): it stood there green.
    **Fuel or energy (`energy.stint_limit`).** A VE car stops when its
    energy OR its fuel is gone; fuel gone ends the race, so energy must be
    the limit (the owner, 14 Dec 2026). Compared only on litres the GAME
    reports and burns over full laps. The plan runs on the lesser
    (`StintLimit.usable_energy`, at any margin); the LABEL says FUEL
    LIMITS only past `FUEL_LIMIT_DEADBAND` laps, and then gauge, arrow and
    `burn_too_high` are in litres. `render.ratio_advice`: with a stop to
    come and the car burning at least `RATIO_TOLERANCE` (0.5%) more per
    %VE than the menu ratio (less over gets no call - the owner, 14 Dec 2026), the pill
    reads SET RATIO x.xx (in the fill panel, 7.0.0), x.xx = burn + `RATIO_HEADROOM` rounded up
    to 0.01; menu unreadable ->
    only once fuel limits. The menu ratio is advice input only - it is
    still never shown as the car's ratio.
    A followed save is NEVER stated as fact: `Strategy.only_if_saving` ->
    "NO STOP IF YOU SAVE" (blue), and `laps_can_stay_out` stays the flat-out
    plan's (the burn you are on). The race log has
    opts/best/follow_save and burn_normal/burn_normal_from.
    The owner reads it on a fourth monitor at a glance: prefer a mark against a
    line to a sentence, and keep explanations in the console. The last stop is `is_next` only on
    the last lap the fuel allows, on a lap set with +/-, or once in the pits
    (`StopPlan.made_now`, applied at pit entry). The pins are never more than
    `stops_left`: a safety lap the tank cannot hold put a splash before the
    flag, and its fill (10) stood there for the full tank of the stop to come.
    Until then it is *projected*
    from `stop_chain` at the latest lap, window open or not (the owner, 15 Dec
    2026: the pin jumped to the current lap).
26. **The normal burn is learnt; built-in figures are only the base**
    (`burns.normal_burn`; the owner, 16 Dec 2026). The owner's own earlier sessions
    first (`learned.json` `normal_burn`, one figure a session), the built-in
    one weighed as one more until there are `OWN_SESSIONS` (3), so one race
    spent saving does not become the norm. Today's burn lifts it, never
    lowers it. Own sessions over 4% under the base (`SAVING`) were spent
    saving and do not count. Nothing known = no saving asked; never guess one.
    `burns.BURNS` came from the owner's TinyPedal files (`tools/burns.py`); the
    app must not need TinyPedal. Online events multiply fuel use (1x/2x/3x):
    a session counts only if it `fits` today's burn. LITRES are compared
    first: %VE per litre changes by event and game version (Long Beach 2.13
    and 3.25 %VE for the same 2.1 L) - but only to tell events apart: where they agree
    within `SAME_EVENT` the %VE figure is used, since 0.01 of ratio is a lap. `tests/test_burns.py` holds every
    figure to 0.45-0.72 litres a km per 1x. `/rest/sessions` has
    `SESSSET_Fuel_Usage`; whether it is right online is unknown, so not used.
22. **The last stop always gets odds.** `distribution_available` is true
    on the final stint at up to `MC_LAST_STOP_MAX_LAPS` (80), not just
    `mc_max_laps` (25). At Watkins Glen the last stop came 26 laps out and
    the band read TOO EARLY right up to pit entry.
    **Practice and qualifying end on the clock** (`model.ends_on_the_clock`,
    `on_the_clock` through `strategy`): flag = clock at zero, the leader is
    ignored, odds up to 80 laps out (the owner, 15 Dec 2026). REST `session` reads
    "PRACTICE1" (live). **`endEventTime` is the RACE length in every
    session**: practice uses `rest.practice_remaining`
    (timeRemainingInGamePhase, else startEventTime + maxTime). The shared
    memory fallback still uses mEndET, unchecked in practice. Unknown session = race. That you may finish the lap
    you are on at zero is ASSUMED, not yet seen in a log. There the plan held
    in the pits is released `pit_loss` + 60 s after entry (car parked).
23. **From pit entry to pit exit the plan is held** (`Engine._hold_in_the_pits`,
    `Readout.pit_stop`). The line can be crossed in the lane (Watkins Glen),
    which moves "the next crossing" to the stop after this one; and a stop
    already fuelled stops being charged. Either moves the number with the
    hose in. Never compute a fresh plan for display while `in_pits`.
24. **Measured beats tabled beats config** for the lane (`LaneLossLearner` ->
    `LearnedStore.lane_loss` -> `resolve_pit_lane(measured=)`) and for the
    tyre time (this race -> remembered for the class -> `tyre_change_time`).
    The store is persistent only after `connect()` with `log_races` on and
    a non-sim source; a bare `Engine` keeps it in memory, so tests never
    touch `%APPDATA%`. Never let the simulator write to it.
    A track with no figure at all gets `pit_lane_loss`: 30 s since 6.2.1, like
    the lanes known (28-32), with `pit_loss_uncertainty_unknown`
    (8 s) in the odds. It was 45: the 19 Dec 2026 team race at Watkins Glen
    came out of its last stop 17 s early and a lap of energy short of SAFE.
    The lane is timed line to line, EXCEPT when the in-lap reached the pit
    entry more than `SLOW_INLAP_SECONDS` (10) late against your pace - then
    from the pit entry (`_finish`, timed="entry"), losing only the braking
    before it. The owner chose this 14 Dec 2026 after Silverstone: an in-lap
    96 s slow made a 116 s "lane", rejected, nothing learned. Each visit
    leaves `ServiceLearner.last_visit` and `LaneLossLearner.last_attempt`
    (kept + why), written once to the race log as `stop_note`/`lane_note`
    - never as `lane`, which is the lane in force. **The garage is no stop**
    (`LaneLossLearner.garage`, 30 Dec 2026): a place on the lap or a tank that jumps.
    One in practice at Le Mans was learnt as a lane of 21 s. A stop driven in
    practice is learnt as in a race.

27. **Wet and dry laps are kept apart** (24 Dec 2026): pace, burn and the normal
    burn (key suffix `|wet`). `turn()` swaps them, the lap it turns on is
    neither, and `stand_in` serves until there is a lap. The first lap of a
    shower, on slicks, can be half as slow again: `LEAST_DRY_FACTOR` bounds it
    (14 real races: 4-14%). Without the bound the count was 12 laps out.
    `WET_FROM`/`DRY_UNDER` are chosen, not measured; the race log has `wetness`.
31. **Running short must NEVER happen** (the owner, 24 Dec 2026). It outranks
    any time won. A fill is for `FuelSettings.safe_per_lap` (`Engine._hard_burn`:
    the hardest five laps in a row this session, + 4%, the owner's choice over
    1%) or the class's (`Engine._fill_burn`, `Estimator.class_burn`: 20 of 3,066
    real last stints short without, 2 with), RISKY too: that gambles
    on the lap count only. In 124 real last stints the burn of the last laps was
    short 15 times, by up to 8.6 %VE. A short fill in a replay is a bug.
    In the pits with no stop planned the fill is a safe one too (`StopPlan.if_in_anyway`).
    A save that skips the last stop aims for the whole reserve (`saving_target`,
    `FuelSettings.skipping`); a plain no-stop is still called on `finish_reserve`.
32. **PUSH, HOLD or SAVE on the timeline, this stint and the next** (the owner,
    24 Dec 2026: PUSH, and the next stint always shown). `stint_calls`; held
    steady by `Engine._steady_calls`: stricter at once, easier after a minute.
    PUSH only when the plan holds at `_hard_burn` (rule 31). Beside the stop's
    lap when a stint is too short on the line. On PUSH the burn limit is left
    out until within 2% of it: it read as being asked to save. HOLD was added to the
    two words asked for, and kept by the owner. The stint's laps stand beside the word
    (the owner, 30 Dec 2026; `stint_laps`): this one's to go, to a tenth, the next one's
    whole. The words start afresh in another session: the minute is of the session
    clock, which stands still on the grid, and a SAVE from the garage stood there.
33. **Last stint: the burn shown leaves the reserve (1 L or 1 %VE), once the lap count is certain;
    until then after every lap that could still come, one more at the least** (the owner,
    24 Dec 2026: at most 1% at the line; 26 Dec: 1 L or 1 %VE). `aim_burn`, mode "aim".
    Without an aim it is `Strategy.finish_per_lap`; `limit_per_lap` (0.3 left)
    is only for the calls. The alarm goes by the reserve too (`burn_too_high`, 26 Dec 2026),
    but by the likely flag's while saving for a lap that may come.
    `StopPlan.lap_certain` is stricter than LAP COUNT SURE (`SURE_PACE`: no extra
    lap even 4% quicker): two real races were SURE at the last stop and wrong.
34. **The opening lap is never a pace as it stands** (25 Dec 2026):
    `normal_from_opening` takes off what a start costs by place (392 real races:
    5.6 s for P1, 14.8 behind P15). Raw, the count was 2+ laps short a quarter of
    the time all through lap two. **A no-stop save IS asked for from the grid** (the
    owner, 26 Dec 2026: a race won without a stop was planned with one), but one made
    before there is a full lap is judged afresh when there is (`Engine._opening_call`):
    off one lap it is a coin flip. It must win, but not by the 8 s that starting one takes:
    that dropped a save worth 9 s under way, for a stop (26 Dec 2026). It stands for the minute it is
    judged in (`_save_trial`), and in LMU your lap time of the grid stands until a full lap
    is in (`_pace_from_the_grid`): twice a stop came and went (26 Dec 2026). Never "not called yet".
    `lap_certain` also needs the count to hold when a stop a front car still owes
    comes later (`later_stop_adds_a_lap`): "certain" releases the spare fuel.
    `_ODDS_KNOWN` keeps the last odds by ALL their inputs: a new argument of
    `lap_count_distribution` must go into that key.
35. **The odds carry a pace that is off all the way** (25 Dec 2026):
    `PACE_DRIFT`, `FuelSettings.pace_drift`, off in the pure maths, on in the app.
    Scatter drawn lap by lap averages out over a stint; real pace does not: 3 or 48
    laps on, it strays by the same share. Without it "0.5 to 2%" came true 15% of
    the time in the replays, with it 2.0% in the dry (361 drives). Check odds against what
    happened (`replay.py`, `pred`), not only fills, and only where
    `distribution_available`: counting the rest too gave a false "6-8%".
    **The wet has its own table** (8.18.1, `drift_for`): a wet track quickens, 2% at the
    median and up to 9% with over 20 minutes to go, you and the leader together. On the
    dry one "under 2%" came true 18% of the time there; now 1%, also with the table
    from one half of the races on the other. Not on a drying line: planned dry already.
    **A leader who is short saves rather than stops** (`saves_it_home`): by the
    share of the burn to be saved, 0-2% 90%, 9% half, over 15% none. It was a coin
    flip within 0.6 laps and a certain stop beyond. Owing one stop only, and not
    once in the pits. The cars in `tools/scenarios.py` do the same.
37. **LMU gives fuel as one byte** (26 Dec 2026): `fuelFraction` in 1/255 tank, 0.29 L
    of 75, for every car; `fuelInfo.currentFuel` is the garage's and stands still. %VE
    is smooth. `CoarseLevel` spots the steps by itself and places the level at the
    line from the last drop; `ConsumptionTracker._typical` then averages instead of
    taking the median, which was 3.4% out over six laps (now 0.65%, on the owner's
    %VE logs made coarse). Own car only; other cars get the average alone.
    `replay.py` with `BYTE=1` sends fuel that way: use it for cars without VE.
    `CoarseLevel.between`: a reading is up to a step too high, so level and reserve are
    worked out between the drops. `burns.off_a_step` skips normal burns kept as
    whole steps.
    `MISREAD`: a lap over 1.5 x the usual burn is no hard lap. What the dash read of
    those cars was not logged; that it was one lap of about double follows from the fill
    (cap reached within a lap) against the result file. `class_burn` is in the race log now.
38. **The Save Target to set, never without our own burn** (the owner, 26 Dec
    2026, for the car's lights): `save_step`, `Engine._save_step`, LMU only, on
    SAVE, and whenever your normal burn would not get there: saving already, no save is
    called, and it stayed away a whole race.
    Before you have a lap the game counts with its own expected burn (75 L at 2.51 = 29
    laps on its page, `_grid_burn`, from lap 0 only: later it is your average, also on the
    grid of a race restarted, where 75.0 L read 29 laps and 74.7 L 28: 2.58 L, `GAME_COUNTS` x
    the normal burn. `FRESH_BURN` tells them apart. +4 of 29 laps was not on offer. The laps
    stand beside the step (`save_step_laps`), as 0.3 L can shift the count by one; litres only, not checked on %VE). Read off the fuel page of an LMP2: +N = N whole laps more than the
    tank lasts at a hard lap's burn, counted from the fuel ABOARD to an EMPTY tank
    at the line. All nine readings fit within 0.015 L. Which lap's burn the game
    uses is not proven (2.585 to 2.64 fits; the hardest was 2.62, the average 2.52
    does not): `ConsumptionTracker.hard_lap`. +4 of 28 laps was offered, not +5; +1
    of 12, not +2 (`LEAST_OF_PUSH`). The lap it counts from is kept until the save
    ends, or each lap saved would take a step off.
    **It is always up, as SAVE TARGET in a box of its own** (the owner, 26 Dec 2026: `StepBox`,
    bottom right in the goal panel, the lap number over it in the middle cell, and the box of one width:
    neither may move; the burn gauge, the lap and the box are one column, `_goal_column`): +0, shown
    as NONE like the game's page (the owner, 30 Dec 2026), only where the page's own count reaches the lap needed. "Nothing to save for" is not
    enough: laps saved already are not on the page, and +0 there aimed two laps short. None (not shown) where the game has none to set. It stands
    through the opening lap's count, and a break under `STEP_KEPT` restarts no count.
    **A dash restarted in mid-race goes on where it was** (`RACE_STATE`, `race.json`, by
    `_remember_race`/`_recall_race`): without it, it called a stop in a race being saved
    home. New state a call or the step rests on goes into `RACE_STATE`. Only in the same
    race: a later one has run for less than the wall clock by all the old one had run.
36. **LMU's stops are measured** (25 Dec 2026, `tracks.LMU_STOP_LOSS`): human GT3
    drivers in 699 result files, per LAYOUT by its exact name (Spa 20.7 s, Spa
    Endurance 48.8), lane and crew in one. Under the owner's own stops, over the
    table of lengths. Never for RaceRoom. The crew is 0.5 s in LMU, 3 in RaceRoom
    (`crew_seconds`); 3 in both made every LMU stop too dear, which hides a lap.
    **By class** (`CLASS_LANE`, `energy.tank_seconds`): Hypercar +2 s, LMP2 +4.5 s and
    0.47 s per 1% of the tank, own car and others. A learnt lane is stored as a
    GT3's (`_not_the_lane`). Real AI cars lose nothing extra: "AI +10 s" (8.15.0) was
    a column misread. **Cold tyres** (`cold_tyres`): 5 s for four, on top of the 13 s, in the
    plan only, never in the tile or the countdown; the 13 s is the owner's figure.
28. **A save must win clearly** (`SAVE_WINS_BY`, `SAVE_COST_DOUBT`, `SAVE_STOPS`)
    to be called; once called it stands while it is still the fastest.
29. **A lap saved for stays covered** (`Engine._cover_the_lap`): called when the
    stop times its averaged odds costs more than the saving, let go only when
    next to nothing is left of them. The count hops; the advice must not. The saving
    is priced from the burn the likely flag allows, never from yours (`cover_price`):
    who saves already made that lap look free, and +4 was asked where +3 won. Reaching that
    lap while saving for it is no end to it (`held`). **The flag shown is the likely one
    by the odds, with no stop too** (`plan_stop`, 8.21.1): the timeline alone hopped a lap
    on a second, and SET +3/+2 with it. The extra lap belongs to the save, not to the count.
    A save for a lap over `LATER_CHANCE` (35%) stands down to `COUNT_HOLDS` (25%)
    (`Engine._keep_saving_for`, 8.20.1): SET +3 became +2 at 34%. Saves only, never a stop.
30. **Run `tools/scenarios.py` before and after any strategy change.** A race
    that runs dry is a bug whatever the total says. LMU's result files
    (`UserData/Log/Results`) hold real races to replay; in them `et` is when a
    lap STARTS, and `isPlayer` is any human. Never copy names out of them.

## The leader's stops

Whether the leader must pit again decides a whole lap of the owner's, so it is
measured, not guessed. `Estimator.car_energy` keeps a `ConsumptionTracker`
per car for the front `LEADER_POOL` (5) of the field — the flag goes to
whoever is P1 *at the end*, so a car that inherits the lead must not arrive
with no history — over `LEADER_BURN_LAPS` (5). `stops_from_energy` turns
tank against distance into (stops, margin in laps), and a leader who is a
little short stops or saves by the shares of `saves_it_home` (rule 35). The coin
flip is left for a leader whose fuel is not known.

- **Their stop at full length** (`app.opponent_timing`, 16 Dec 2026): lane +
  (energy short + `SPARE_LAPS`) at the refuel rate + half a tyre change, the
  odds drawing the tyres all or nothing. It was lane + 5 s. In doubt with
  the margin NEGATIVE the other answer is one stop FEWER, never one more.
  `leader_pit_loss` is null by default; a number fixes the stop.
- **`finished` is who took the flag, `retired` who is out** (DNF, DQ; 27 Dec 2026):
  LMU leaves a retired leader at P1 until passed, which was taken for the flag. A
  retired car leads nothing; your own retirement in the last minutes still ends your race.
- **The flag is for who leads at the END** (`contest`, `rivals` through
  `strategy`): highest lap at zero, then first across. Only cars with a
  measured burn take part - one without a reading looks like a car that never
  stops - and only when the leader's is measured or set. You take part too,
  so `RaceEnd.i_am_leader` is about the flag, `Estimate.i_am_leader` about
  now. Lap scatter is SHARED by the front cars in the odds: drawn apart, the
  first of several is early every time, the direction that runs you dry.
- **0% is "not readable", unless the car was at 2% or less just before** (`NEARLY_EMPTY`,
  31 Dec 2026): then it is dry, keeps its last level and still owes its stop.
- **A stop under way is frozen at the pit entry** (`_stop_under_way`): stops
  and margin as they were, less the seconds lost since (`spent`). Read live,
  the tank says "a stop owed" and then none with the hose still in.
- A car that stopped this lap is placed by DISTANCE (`lap_fraction_of(
  stopped=True)`): its time into the lap holds the time in the box.
- The race log has `rivals`, `ld_name` and `flag_by`. Logs before 5.2.0 hold
  only the leader, so a change of lead cannot be checked in them.
- **A race runs `endEventTime` from the FIRST class's green flag**, not from
  session time 0, the formation lap (`sources/raceclock.py`). Never a fixed
  formation time: 136 of the owner's result files
  (`UserData/Log/Results/*R1.xml`) have 50 to 277 s. The winner is never
  under length + green, once only 0.22 s over. `lapStartET` on lap one is the green (exact
  in all 136); later it comes from `/rest/watch/standings/history`, whose
  layout is NOT yet seen live, so two cars must agree. With nothing else the
  estimate is the LATEST the green can have been, and it must never announce
  the flag. The race log's `clock_from` and `clock_raw` say what was used.
  The game's `trace_*.txt` logs each "Class green ... at ET".
- `CarSnapshot.energy_pct` is **percent of a full tank**, not litres and not
  necessarily VE: REST fills it from virtual energy, shared memory from
  `mFuel / mFuelCapacity`. Both answer "how much of a stint is left" without
  needing another car's fuel ratio, which cannot be read.
- Never gate this on the race clock still running. Doing so sent it back to
  a guess for the closing laps with the answer sitting in the leader's tank;
  the leader's remaining distance is worked from their lap fraction, so an
  expired clock simply means they are on their last lap.
- **`pitstops` numbers each stop, and that number is the point.** A visit is
  only worth a stint length if we know *which* stop it was: `L / N` for a
  car taking its Nth stop at lap L folds in the ones made before we were
  watching. A visit with no number attached (`pit_visit_counts` of -1) says
  nothing — reading one as a first stop turned a car joining on lap 100 into
  a hundred-lap stint. And the number is the one from AFTER the increment:
  catching a car in the lane carries the count from before this stop.
- **`estimatedLapTime` is a last resort only, and may not be per car.** On
  the confirmed grid every car reported the same 141.4s, which was the
  *player's* pace and not the Hypercar leader's 124s, so `_per_car_estimates`
  checks whether the values vary before letting anyone but us use one.
  Marked `my_pace_estimated` / `leader_pace_estimated`, shown with a `~`,
  warned about, and dropped the moment a clean lap is timed.
- **`veFraction` is the field**, confirmed on a live Spa grid: 36 of 36 cars
  served it, and it is genuinely separate from `fuelFraction` (the two differ
  by a factor of 1.06 to 1.27 across one grid, per car). `tests/test_rest_fields.py`
  locks it against a verbatim row. `discover` reports `cars_reporting_energy`,
  and the console says `leader energy not reported` if a build ever stops
  serving it.

## The display it runs on

the owner runs it on a monitor of its own, not over the game, so it sizes itself
to a quarter of that monitor. Two things about this machine bite:

- **Tk's `winfo_screenwidth` is the whole virtual desktop**, not a monitor:
  7680x1440 here, because three 2560x1440 panels are fused into one Surround
  display. A quarter of that spans two panels. `screen_size()` asks Windows
  about a single monitor instead - the one under the last saved window
  position (`window_x/y`), which is how it finds the fourth screen at all.
- **DPI awareness must be set before the first Tk window exists**
  (`make_process_dpi_aware`, called from `run_window` and deliberately not
  from `Overlay.__init__`, so tests are unaffected). Both displays are at
  100% today, so this buys nothing visible yet - it is what stops the window
  going blurry the day one of them is not.

## From the sanity check (15 Dec 2026)

- **Leading is not a certain lap count.** The flag is the player's own first
  crossing after zero, own stops included, with the same odds as practice
  (`on_the_clock or i_am_leader` in the Monte Carlo).
- **The title row shows `Readout.alert`**: the first warning not in
  `Readout.background`. A new warning that asks nothing of the driver goes
  in `background` (plan: in `notes`, not `alerts`). The console has all.
- **The app's Monte Carlo has a fixed seed**, so odds near a limit do not
  flip the pill, the fills or the stop between frames.
- `Engine.silent_for` > 10 s without a reading blanks the numbers.
- **In the pits the goal card counts the stop down** (`energy.StopClock`,
  `render.box_call`; the owner, 15 Dec 2026): timed by the level rising, not by
  standing still, with the overhead before the hose and nothing after it.
  Fits the one real stop logged to about a second. Never says "go".
- **No ideal burn with fuel to spare**: mode "free" and the limit over
  `render.PLENTY` (1.15) x your own burn -> LAST LAP only, no arrow.

## Testing conventions

- **Windows opened by tests and tools go on the AOC above the racing
  screens** (the owner, 15 Dec 2026): `tools/testscreen.py`, `corner()` instead
  of `+0+0`. Never over the game or on the dash screen.

- Never pin a Monte Carlo percentage in a test; derive it from the plan
  (`plan.extra_lap_probability`, `chance_label(...)`). Bitten twice.
- UI tests: construct `Overlay(..., autostart=False)` so the engine's own tick
  cannot overwrite a rendered readout; use `settle()` before measuring
  geometry; the test window must be a size the app really opens at, or Tk's
  packer starves the last-packed widget. Three are covered: `BASE` (1280x720),
  `floor_size()` (`BASE` at `MIN_SCALE`) and one larger, to prove the type
  actually grows. Never let a UI test size itself from the real screen - it
  would pass or fail according to the machine it ran on.
- Any test that calls `Engine.readout()` with a source attached passes
  `Config(..., log_races=False)`, or it writes a race log into the user's
  real `%APPDATA%\usd\logs`. A bare `Engine` (no source) never logs.
- **One `Overlay` alive at a time.** It is a `tk.Tk`, and with two roots up
  the geometry calls answer for the wrong one: a 1920x1080 layout measured
  while a 1280x720 one was still open reported as needing *less* height. Use
  the `window()` context manager in `TestLayoutAtOtherSizes`, not `addCleanup`.
- Anything that reaches the window must be tested in `render.py` first
  (`detail_lines`, `advice`, `tank_reading`) - a renamed field once crashed
  the overlay mid-session because the tkinter path had no coverage.
- Scenario positions used across tests: `me` at lap fraction 0.70 vs leader at
  0.5 (210s laps, 2100s left) gives ~1% extra-lap chance; 0.77 gives ~13%;
  0.84 a coin flip; 0.20 none. Found by sweep; see tests/test_advice.py.

## Verification status

Verified on the owner's PC (Spa, LMGT3, 36 cars, 18 Sep 2026 — `discover.txt`):

- **Every REST field name resolves**, and the confirmed name now leads each
  list in `rest.py: FIELDS`. `tests/test_rest_fields.py` locks them against a
  verbatim standings row, so a rename in a game patch fails a test rather
  than a race. The ones worth knowing: `veFraction` (per-car virtual energy,
  served for all 36), `fuelFraction`, `pitting`, `player`, `slotID`.
- **The fuel ratio is found** at `/rest/garage/UIScreen/RepairAndRefuel`
  (0.83), so the garage-endpoint route works.
- **There is no `timeRemaining` field** (but see rule 22 for practice)**.** `clock_fields` came back
  `{elapsed: True, end: True, remaining: False}`, so the race clock is
  derived as `end - elapsed` in `read`. That path is load-bearing — do not
  "simplify" it away, and note the deliberate refusal to treat a missing
  elapsed time as zero, which would report the whole race as remaining.
- Shared memory readable with the pack=4 layout, telemetry + fuel present.
- **LMP2 at Monza (18 Sep 2026, second `discover.txt`)**: classes come back
  as `LMP2_ELMS` and `GT3`; all 14 LMP2s report `veFraction` exactly `0.0`
  with a healthy `fuelFraction`, which is what the fuel-fraction fallback in
  `rest.py` is for. No tank-size key exists anywhere in the payload, and no
  fuel ratio is served for that class either. Monza is **not** in the pit
  lane table.

## Talking to the game

- **`maximumLaps` is 4294967295 in a race against the clock** (live, 24 Dec
  2026), not 0: read as a race over laps, no LMU race was planned from 6.3.0 to
  8.12.1 (`model.lap_limit`). The replays start after the reader and never saw it:
  `tests/test_lmu_race.py` drives a race through the game's own pages. Anything
  new that can refuse to plan belongs in there.
- **Before you press Drive** `gamePhase` is 9 (paused), `currentEventTime` 0,
  `inRealtime` false (24 Dec 2026). `RaceClock` counts that as formation, or the
  plan went after 5 s; `rest._setup` makes START WITH of it (`_start_in_lmu`: any
  leader up to 10% quicker than the grid's fastest class, 15% on the game's burn,
  half a lap for the start: 99% of 5,000 stored opening laps). The formation lap
  took 0.9 L and the race 11.8 L for 4 laps, against 2.51 a lap by the game.
  Raced on it the same day: 17 L asked for, 11.5 L used, 5.6 L left after 4 laps.
- **Other LMP2s' `fuelFraction` is live** (Watkins Glen, 24 Dec 2026): 19 of 19 cars,
  24% on the grid of a 5-minute race, 3.6% a lap.
- **127.0.0.1, never "localhost"** (16 Dec 2026). The game listens on IPv4
  only and Windows tries IPv6 first: 1.5 s on EVERY request, so all races
  logged up to then were sampled once in 6-8 s, not at 4 Hz. Lane, fuelling
  and tyre times learnt or logged before 6.0.1 are that coarse: do not build
  on them. A read now takes ~0.07 s (85 kB of standings), a plan ~0.06 s;
  `update_hz` is 2, to spare the game.
- **A reading without a clock is no reading** (`read` returns None once a clock
  was seen and cars are there). As zeros it was a new session with no time left.
- **Only the standings and the session are waited for.** Ratio, pit menu and
  repair are read on a thread (`_refresh_side_pages`, waits 0.15 s). At Spa a
  third of the log lines came ~1.5 s late, one request's time-out. Which page
  was NOT established: the log now has `slowest` [s, page] on every line. If
  that names the standings or the session, the thread does not help.
- **Back to REST from the backup** (`Engine._return_to_the_main_source`), on
  a thread every 5 s, unless REST was given up on for reporting no energy.
- **Past your own flag nothing is planned** (`Estimate.finished`,
  `app.FINISHED`), and the pit hold is dropped. The finish screen
  (`render.finish_view`, `Overlay._draw_finish`) is drawn once per change. How the race
  went stands under the place (27 Dec 2026): `Engine._race_result` reads the race's own
  log on a thread, `render.result_tiles` picks four figures, `facts["note"]` the one line.
- `RepairAndRefuel` has `fuelInfo.maxFuel` (120 for the owner's GT3 at Watkins
  Glen) and `pitStopTimes`, neither used yet.
- **The game's own normal burn IS served** (17 Dec 2026; this said it was not):
  `/rest/garage/UIScreen/TireManagement`, `expectedUsage`: litres and VE
  fraction a lap, before a metre is driven (`rest.parse_expected_usage` ->
  `Snapshot.expected_energy/_fuel`). Used where the owner never raced
  (`Estimate.burn_from_game`) and to pick the fuel rate of their own laps.
  It becomes the average of the laps driven in the session (Silverstone: 3.706
  before, 3.750 after lap 2, 3.784 after lap 3, against 3.751 and 3.815 by the
  levels), so the dash keeps the one from before (`Engine._game_burn`). Not
  known: whether the first figure is the car's or from earlier laps there, and
  whether it counts the fuel multiplier.
- **The Save Target is NOT served anywhere.** The owner stepped it 0/+1/+2/+3/0
  while 22 REST pages, `LMU_Data` and every rF2 map were sampled 293 times:
  nothing followed it. Do not look again without a new game version.

## RaceRoom (6.3.0, 21 Dec 2026)

- `sources/r3elayout.py` is `r3e.h` 3.6 (github.com/kwstudios-sweden/r3e-api,
  sample-c/src), packed 1. Checked on the live game: version 3.6, a car is
  328 bytes, `all_drivers_offset` 2008 (= `num_cars`, as its comment says).
  `layout_problems` refuses any other. Tried after LMU's sources on `auto`
  (`app.OTHER_GAMES`); LMU's failures are then not shown as warnings.
- No VE on most cars: `Snapshot.has_energy` False decides litres, not the
  class (`DTM 2026` would not). Class names from the game's `r3e-data.json`.
- Clock: elapsed = `game_simulation_time`, end = `session_time_duration`.
  After CHECKERED (phase 6) `session_time_remaining` counts the session's
  close (59.6 s at Spa), so it is read as 0.
- `session_length_format` 2, "time + 1 lap": `Snapshot.laps_after_clock`;
  the flag waits that many leader crossings (`_watch_the_flag`) and
  `Estimator._laps_after_clock` stretches the clock the maths gets to just
  short of the crossing that ends it. Lap-based races (format 1, `max_laps`)
  are refused in `_readout`. Sector times are cumulative: `[2]` is the lap.
- Tyres: `pit_menu_state` [4] front, [5] rear (1 = marked). No repair time.
- **First race with a stop** (Imola, 23 Dec 2026, log 202857; 18 laps, 105 L tank):
  - Nobody else's fuel is served, so the leader's stops were a coin flip all
    race and SURE came on lap 17. `Estimator._one_tank_does` -> basis "tank":
    0 stops, `CarTiming.needless_stop` 5% (`NEEDLESS_STOP`, judgement). Up to 3
    runs in 1500 of an extra lap are then no chance; LMU's odds are untouched.
  - `PaceTracker.opening_only`: the first lap (117 s against 103) said lap 16
    of 18 and gave 7 s of scatter. It stands in, uncalled, until there is
    another. `PROVEN_LAPS` 3 before SURE (`StopPlan.pace_proven`). Both games.
  - Its menu takes litres to ADD (`menu_adds`, `render.to_add`), or Safe,
    Normal, Risky. Those are not in the shared memory, nor is what they come to:
    the wiki has "big", "small" and "no" margin. Normal added 23.2 L to 1.1,
    2.4 laps over what the race took.
  - Fuelling ~4.4 L/s. `clock_raw["window"]` logs the pit window: `must_stop`
    was seen at Zandvoort.
- **An obligatory stop** (Zandvoort, 23 Dec 2026, log 212158; 30 min, window 8-23):
  `pit_window_status` 1 before, 2 open, 3 in the box, 2 again after the stop
  (never 4), and 1 with start and end -1 once the window is over. Everyone
  stops once: basis "obliged", 1 stop, certain; once made, "tank" with no
  needless stop. `pit_window` (8.6.0) is seconds
  from now on the RACE clock (simulation time was 18 s ahead); `plan_stop` turns
  it into `Strategy.owed` and never saves that stop away. Served is sticky
  (`Estimator._note_obligatory_stop`): the game's word (`pitstop_status` 2 or window
  4), or enough axles in `pit_action` inside the window. Window 3 is only
  "stopped": that stop was fuel alone, and P23 became P26 after the flag, as a 90 s
  penalty would do. Seen
  working in the next race (log 221332): `pitstop_status` 0 on the grid, 2 with
  window 4 as the car was let go after 13.0 L and the fronts. Fuel first, 2 s, then
  13 s of tyres. `pit_total_duration` is the whole stop, known in the box only. No source says whether the lane or the box
  has to be inside the window, so both are.
  `Engine._tyres_call` (todo/now/set) keeps the menu's last word while the crew
  works. `startfuel.py` + `R3eSource.setup` (8.8.0): on the setup screen
  `game_in_menus` is 1, `num_cars` 0, phase 3, and duration, window, tank and
  fuel are all there. Always the whole race's fuel (the owner). Paces are kept
  in `learned.json` as `race_pace`. `_tank_does`: nothing to add. Another car's obligatory stop cost 34 to
  38.5 s in 74 of 75 cases, lane included; used only under 45 minutes (the owner).
  Since the race of log 232955: `_obliged_rivals` puts the first three stopped and
  first three unstopped cars in the contest, by place on the road and never by pace
  (P1 before the stops was a second a lap slow, and the margin went from 17 s to 0).
  Their time in the lane so far is `_lost_in_pits`. A car's lap can count up one
  frame before its fraction resets: a car ahead of the leader is dropped.
  **Minimum stop** (24 Dec 2026, one stop recorded at 10 Hz, 40 s set):
  `pit_min_duration_total` is there from the setup screen on, -1 for none;
  `_left` runs from lane entry (39.97) to 0.0 and is -1 on track.
  `pit_total_duration` is then the minimum and `pit_elapsed_time` counts from the
  lane entry. The crew let go at 27.8 s and `pitstop_status` was 2 there and then, with 12 s
  to go; the car left the lane after 45.9 s, no penalty. Leaving EARLY has not been
  seen, nor has a crew that needs longer than the minimum. `FuelSettings.min_stop` is a floor
  under the next stop's whole loss, obligatory stops only.
  `_earlier_paces`: `race_pace` on the grid and over the opening lap, RaceRoom only.
  START WITH has no pit lane fuel: the in and out lap together burnt two normal laps.
  - SET NORMAL (8.5.0) went after that race: Normal added 21.2 L, 3.5 laps too
    many. Do not bring a game setting back; the menu takes litres.

## Open items

- **Never put a guessed figure in `tracks.py`.** Layouts without a measured stop
  (Road Atlanta, Silverstone WEC, Fuji) wait for the owner's first one there.
- `LaneLossLearner` replayed over the 5-s race log reads 34-39 s at Watkins
  Glen, because sampling that coarse under-counts the stationary time. Live,
  at 4 Hz, it should land on ~30 s: confirm against `learned.json` after the
  next race there.
- **Repairs and tyres add up, seen once live** (practice, 15 Dec 2026, log
  193652): hose out ~1430.5, 30 s body repair + 4 tyres (13 s), away ~1473.
  But `stop_note` for it reads fuelling 23.4 / service 12.6 where the log
  shows ~9 s of fuelling: `ServiceLearner` times the creep to a full tank and
  a position that moved with the hose in. Check it on the next tyre stop
  without a repair before trusting a learned tyre time.
- **More repairs to check.** After a race with damage, compare
  `repair_s`/`repair_set` with `stop_note` (`service` less tyres against
  `repair`) in the race log. Unknown: whether `damage` follows Repair Body /
  Do Not Repair, or is always the full repair.
- The refuel-rate learner has only been validated against the simulator.
- Sim: `SimSource` cars refuel to 100%; fine for rehearsal, not a fuel model.
- `cmd_discover` truncates the raw dump at 60 000 characters, which on a
  36-car grid cuts the standings off part way. Fine for reading field names,
  not for a full capture.

## The manual

`docs/Ultimate-Strategy-Dash-Manual.pdf` is committed, and is the place the *reasoning*
is written down for the owner rather than for whoever edits the code — what the
app assumes, and what each assumption costs when it is wrong. Rebuild it
with `build-manual.bat` after changing anything it describes.

- There is no PDF library, and there must not be one: `tools/minipdf.py`
  writes the file directly. Only the base-14 fonts are used, so nothing is
  embedded, but their widths have to be right or every paragraph wraps in
  the wrong place — the tables in there are Adobe's.
- `tools/shots.py` drives the real `Overlay` with synthetic readouts and
  grabs the window through GDI, so the screenshots cannot drift from what
  the app actually draws. Windows only; `tools/manual.py` is not, and
  rebuilds the PDF from the PNGs already in `docs/`.
- The lap fractions in `shots.py` were found by sweep, because the odds
  decide which state the display is in. Re-sweep them if the maths moves:
  a "both loads offered" screenshot showing only one is the failure mode.
- `tests/test_manual.py` checks the xref offsets, that nothing is written
  off the page, and that the built PDF still contains the install steps and
  the assumptions — a silently truncated manual would otherwise pass.

## Style

Match the existing code: comments explain *why*, rarely *what*; docstrings on
anything with a non-obvious rule; keep modules stdlib-only; batch launchers use
`if errorlevel` (never `%errorlevel%` inside parentheses).
