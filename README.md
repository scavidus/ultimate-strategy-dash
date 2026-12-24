# Ultimate Strategy Dash — live fuel and pit strategy for Le Mans Ultimate & RaceRoom

Tells you, live, **how much virtual energy to put in at your next stop**, for
a timed Le Mans Ultimate or RaceRoom race where the flag is thrown by a car
in a faster class. Litres are shown alongside, and a car without virtual
energy - an LMP2, most RaceRoom cars - is planned in litres altogether. Beside it, the race strategy: **how many
stops are left, whether saving fuel takes one away, and what to fill to at
the last one.**

![The overlay](docs/overlay.png)

**Version 8.11.0.** What changed in each version:
[docs/CHANGELOG.md](docs/CHANGELOG.md) (also as
[a PDF](docs/Ultimate-Strategy-Dash-Changelog.pdf) beside the manual). `run.bat --version`
says which one you are running.

Until version 3.2.0 this was called **LMU Fuel**. The command
(`python -m lmufuel`) and the settings folder (`%APPDATA%\lmufuel`) keep
that name, so your settings, learned pit times and race logs carry over.

| | Le Mans Ultimate | RaceRoom |
|---|---|---|
| to install | nothing (REST API) | nothing (shared memory) |
| planned in | %VE; litres for LMP2 and LMP3 | litres; %VE for a car that has it |
| races against the clock | yes | yes, "time + 1 lap" too |
| races over a number of laps | no | no: the dash says so |
| tried in a race with a stop | yes | **not yet** |

It finds whichever game is running by itself. The details for RaceRoom are
under [RaceRoom](#raceroom).

## The problem it solves

A timed race does not end when the clock hits zero. It ends when the **overall
leader** next crosses the start/finish line — and every other car takes the
flag at *its* next crossing after that. Your class is irrelevant: a Hypercar
decides when your GT3 race is over.

So the only thing that sets your fuel load is an integer:

> how many more times will I cross the line?

And that integer flips on a knife edge. If the leader takes the flag a few
seconds before you reach the line, you are done. If they take it a few seconds
*after* you crossed, you have a whole extra lap to cover — and if you fuelled
exactly, you do not finish.

This app predicts the leader's final crossing from their pace and their
position on track, works out which side of it you land on, and converts that
into energy. It also tells you what the safety lap costs, so *you* decide
whether to carry it.

## LMP2 and LMP3

Those classes carry no virtual energy — the fuel tank is what limits the
stint, and their pit menu asks for litres. The app recognises them from the
car class and plans the whole race in litres instead: the headline becomes a
level in **litres**, the line under it says how full that leaves the tank,
and no fuel ratio appears anywhere because there is nothing to convert.

Everything else is identical — the lap count, the odds, the leader's stops,
the margins. The maths never knew which unit it was in.

Most RaceRoom cars are planned the same way, whatever their class. There the
game reports the car's own tank, so the table below is not needed.

**There is usually nothing to configure.** The app knows these tanks from the
class name:

| class the game reports | tank | |
|---|---|---|
| `LMP2` | **63 L** | confirmed — the car itself reported it |
| `LMP2_ELMS` | **75 L** | believed, not measured |
| `LMP3` | **100 L** | believed, not measured |

**"The LMP2 tank" is not one number.** The two types differ by 12 litres — a
fifth of a tank — and this app briefly shipped believing both were 75, which
is the regulation figure and wrong for one of them. The game's own
`mFuelCapacity` settled it. If you race a car in the bottom two rows, check
the console (`run.bat --console`) says the right number before trusting a stint.

The console's `Tank` line says which tank the plan was built on:

| | |
|---|---|
| `tank 63 L (LMP2 spec)` | the figure for that class above |
| `tank 75 L (LMP2)` | your own `tank_capacities` entry matched |
| `tank 75 L (car)` | the shared-memory plugin reported it — the only figure nobody had to type |
| `tank 75 L (config)` | nothing could say what *this* car holds, so the class-agnostic `tank_capacity` stood in. The app warns you |

**A class the app does not know** has no tank size anywhere: it then falls
back to planning in **percent of the tank**, labelled `% TANK` and never `L`,
which still tells you everything except the number to type into the pit menu.
Give it the litres and it plans in litres. Either one figure:

```json
"tank_capacity": 75.0
```

...or, better, one per class — keyed by any fragment of the class name the
game reports (`LMP2` matches `LMP2_ELMS`), longest match wins:

```json
"tank_capacities": {"LMP2 Pro": 70.0}
```

`tank_capacities` beats everything except a tank the game itself reports, so
it is also how you correct the app if it ever has a class wrong. Read the real
figure off the car's garage/setup screen.

## Virtual energy, not litres

LMGT3 cars are limited by virtual energy, so that is what the app plans in.
The tank is **100% of VE** whatever the car, and the **fuel ratio** says how
much physical fuel that is: a fuel ratio of `0.83` means a full tank of energy is
83 litres.

    litres = VE% x fuel_ratio

So VE is the headline number and litres follow from it.

**The fuel ratio is measured, and there is deliberately no setting for it.**
Nobody sets the fuel ratio: it is the result of how much fuel the car burns per %
of VE, which depends on throttle use and driving style, so it moves as you
drive. A fixed copy in a config file would be wrong as soon as you drove
differently, and would silently scale every litre figure the app shows. It is
measured continuously, and the app says which source it came from:

| shown as | meaning |
| --- | --- |
| `telemetry` | the car reported it. Trust this |
| `observed` | derived exactly from VE and litres seen together |
| `inferred` | guessed from the tank size. Litres are approximate |
| `unknown` | no fuel ratio available — %VE still works, litres are not shown |

If two sources disagree, or nothing has confirmed the fuel ratio for a while, it
says so.

The ratio itself is not on the overlay, only the one thing you can do about
it: `SET RATIO 0.99`, when the next stint would run out of fuel
before energy (below). Every litre figure, the burn target included, uses the
measured ratio; the pit menu's figure is used only to convert litres before
anything has been measured.

### What the fuel ratio is and is not used for

| quantity | where it comes from |
| --- | --- |
| how much energy is in the tank | read from the game |
| **how much fuel is in the tank** | **read from the game** |
| laps to the flag, %VE to add | pure energy arithmetic — the fuel ratio plays no part |
| litres to put in at the stop | %VE to add x fuel ratio |

So the fuel ratio only ever converts an *amount to add* into litres. The current
level is measured, not calculated: the app takes the litres the game reports
and shows them as `= 31.9 L`. Only if no fuel reading is available at all does
it fall back on `VE x fuel ratio`, and it marks that with a tilde: `~ 31.9 L`.

That distinction matters for more than display. Litres the app derived itself
are never used as evidence about the fuel ratio — feeding `VE x fuel ratio` back in would
"confirm" whatever fuel ratio was already assumed and make a wrong one look settled.
Only independently reported litres are allowed to pin it.

**%VE is never affected by any of this.** The number you type into the pit menu
is right even when the fuel ratio is unknown and no litres can be shown at all.

## Reading it at speed

The window is laid out for a glance on a straight, top to bottom:

1. **The goal** (big card) — **how many laps until you pit, and which lap that
   is**: `PIT IN` `14.3 LAPS` `LAP 35`. Blue, `SAVE FUEL - PIT IN`, when that
   lap takes some saving. Below it the burn that gets you there (`BURN 2.86
   OR LESS`) and what comes next (`THEN 1 MORE STOP`, `WINDOW OPENS LAP 18`).
   On the lap itself it reads `PIT THIS LAP`; in the pits it counts the stop
   down; with no stop left it is the distance to the flag.
   **Before the start** it is planned on your burn from earlier races there, or
   the built-in one, and says `BURN FROM EARLIER RACES` until a lap is measured. At
   a track you never raced it takes the burn the game itself expects, and says
   `GAME'S ESTIMATE`.
   Over the next five laps that burn fades out, at once if you are saving.
   In its corner **the burn**: your last lap against the target (below).
2. **The fill** (beside it) — the %VE to fill *to* **at that stop**, exactly
   as the pit menu asks for it: the level you leave the stall with, not the
   amount added. Litres beneath it are what will be in the tank.
3. **The timeline** — across the full width: where your stops fall between
   now and the flag (below).
4. **Four tiles** — laps to the flag (coloured by how sure that is, and to a
   tenth like every lap count here: it falls all the way round the lap); what
   to fill to `IF YOU STOP NOW`, or with no stop left the laps of VE or fuel
   in the car (green with a lap to spare at the flag, yellow with less, red
   up to a lap short); the tyres at the stop (**`+13s` `4 TYRES`** or **`NO`
   `TYRE CHANGE`**); and the damage repair (**`+113s` `REPAIR ALL`** or **`NO`
   `DAMAGE`**). The last two are read from the game's pit menu. With no stop
   left the first is what is **in the tank** and the third what will be left
   **at the flag** (green; yellow if an extra lap would not be reached; red if
   the flag is not).
5. **The bar** — how likely one lap more or one lap fewer is, with the
   seconds the leader's flag would have to move for it.

All text on the overlay is in capitals, units excepted (`29s`, `84 L`, `x2`).
`L` is always litres; laps are written out: `26.4 LAPS`.

Labels are kept short so the type can be big. Everything else — pace, fuel
ratio, refuel rate, where the lane and tyre times came from, which crossing
you are stopping on — is in the console (`run.bat --console`). The details
view (`d`) was removed when the overlay moved to the dash screen.

**After the flag** the dash shows where you finished, with a gold, silver or
bronze cup for the podium. With more than one class it is your place in
your class, the overall one under it. No cup for practice or qualifying.

## The goal, and saving fuel to reach it

- **The timeline** — a line from your car (`NOW`) to the chequered flag with a **PIT** box
  at the latest lap each stop can come. **Green is your next pit window**: stop
  on any of those laps and it costs no extra stop. The green numbers are the
  lap it opens and the last lap to come in; once it is open the green starts
  at `NOW`. With no stop left, the whole line is green when your fuel reaches
  the flag.
- **How to drive each stint** is on that line, for this stint and the next one:
  - **`PUSH`**: no need to save. The plan holds even if you drive as hard as
    your hardest five laps, plus 4%.
  - **`HOLD`** (yellow): the plan holds at the burn you are on, but pushing harder
    could cost a stop.
  - **`SAVE`** (blue): save fuel, to the burn under the goal.

  It is about fuel only, not tyres or traffic. The next stint's word is a
  forecast. A stricter word shows at once, an easier one after a minute.
- **The lap to pit on already holds the saving.** The dash never asks for a
  number of laps to save: it names the lap, and the burn that gets you there.
  A save is planned only when it takes a stop away **and** is the faster way
  to the flag: the lap time it costs over the rest of the race against the
  stop it saves. When saving is fastest the whole display follows it: goal,
  timeline and fills. If it takes away your last stop the goal reads
  **`NO STOP IF YOU SAVE`** in blue, never a plain "no stop".
- **It never asks for more than the game's own Save Target at +3**
  (`fuel_save_max_laps`): three laps on what a tank *normally* lasts, not on
  what you burn at the moment. Counted from the burn of the moment, as it was
  before 6.0.0, every lap you saved moved the target further away, until it
  was out of reach. A save has to stand for a minute before it is called,
  and is dropped at once when it goes out of reach.
- **It asks only when it clearly pays**: 15 seconds won, even if saving costs a
  quarter more than `fuel_save_cost` says, and no more than three stops left
  after it. Further from the flag a yellow, rain or a repair undoes it: just drive.
- **Your normal burn** is what that is counted from, and the dash works it
  out itself: from your earlier sessions at the track in that class (the
  highest steady burn of each, kept in `learned.json`). Until it has three,
  the figure built in for the track and class counts as one more; there is
  one for 27 combinations, from your own TinyPedal laps (TinyPedal itself is
  not needed). Burn more today and it rises at once; burn less and it stays.
  Events at double or triple fuel use are told apart by what you are burning.
  On a track neither knows, LMU's own expected burn is used. Without that
  either, **no saving is asked for** until you have driven a session there; a
  practice run is enough. Wet laps are kept apart: they cost less.

  What saving costs is a setting, `fuel_save_cost`: seconds a lap for each 1%
  less burn. The default, **0.08** (5% less burn = 0.4 s a lap), comes from
  published lift-and-coast guidance — about 0.1–0.3 s per lifted corner —
  not from your car: one LMU test at Spa found less (0.7 s for 42% less
  fuel), and heavy saving costs more. Time a lap of lift-and-coast against a
  normal one at the burn the gauge asks for, and set your own.
- **The burn gauge** — small, in the goal's top right corner.
  The figure on the left is your **last clean lap**, the one on the right how
  far that is off the target (`▲ 0.06` is too much). On the line under them the
  white square is that lap and the white mark the target: left of it, in the
  green, is good; right, in the red, is too much. The target's own figure is in
  the same panel: `BURN 2.96 OR LESS`, and while you save, what that wins:
  `SAVES A STOP, 50 S`. On `PUSH` the figure is left out until you come within
  2% of it. With a stop to come it is the most you
  can burn and still make the lap in the goal. With far more fuel than you need
  the target and the arrow are left out: nobody drives to a figure twice their
  own.

  **Burning too much to finish** turns the goal red. On the last stint, when
  the average of your last three laps is more than the tank can keep up to the
  flag, it reads `SAVE FUEL TO THE FLAG`, and the line at the top gives
  the figures (`LAST 3 LAPS 3.28 %VE, MAX 3.20 %VE A LAP`). It goes as soon as
  the three-lap average is back under the line.

  **The unit is that of whatever runs out first this stint.**
  A bare `3.10`, in %VE, is how it should be. `3.05 L` means the litres are
  gone before the energy: the gauge, the arrow and the burn warning switch
  to litres, the plan is worked out on the fuel, and
  the line at the top gives the laps of each aboard. Running out of energy is
  a pit stop; running out of fuel is the end of the race.

  **`SET RATIO 0.99`** (yellow, in the fill panel): raise the fuel ratio to that. With a
  stop still to come, the car burns more fuel per 1% of energy than the
  pit menu's fuel ratio, so the next stint would run out of fuel first.
  Less than 0.5% over the setting gets no call. The figure is the lowest setting that keeps energy the limit. Set
  it in the pit menu before you stop.

  **On the last stint the line is the limit.** With no stop left, the
  gauge's centre line - the ideal - is the most you can burn a lap and
  still reach the flag: green to its left, red to its right. Earlier in the
  race it is the burn the plan is built on.
- **The fill** — `THEN FILL TO` is for the stop in the goal, made on that lap,
  so it does not change because the window has opened. With more than one stop
  to go the next is a full tank, and the line under it gives the last one:
  `LAST STOP: 62 ON LAP 70`. Too far out to call the lap count it is tagged
  `ESTIMATE`. What to take if you came in right now is the second tile:
  `(SAFE)` means it covers an extra lap too.

The projection is made with the same lap-count rules as the headline, so it
covers an extra lap whenever there is any chance of one. It assumes your
present burn; save fuel, and it falls.

## Colours, and the extra lap

Every colour means one thing, wherever it appears:

| colour | means | where |
| --- | --- | --- |
| green | safe | the SAFE level; the lap-count call and the laps tile when the count is settled |
| yellow | a risk exists | the RISKY level; the lap-count call and the laps tile while an extra lap is possible |
| red | danger | `PIT THIS LAP`, `SAVE FUEL TO THE FLAG`, and the level (tagged MAX) when the tank cannot hold the safe load |
| blue | strategy | a goal that depends on saving fuel |
| neutral | a plain fact | a goal you reach as you are driving now |

The words under the bar at the bottom say how sure the lap count is: `LAP COUNT SURE`, `EXTRA LAP
UNLIKELY` (under 5%), `EXTRA LAP POSSIBLE`, `EXTRA LAP 50/50`, `MAYBE ONE LAP
LESS` (5% or more that the race ends a lap sooner), or `LAP COUNT ESTIMATED`
while the flag is too far off to say. With no stop left and a tank that does the
extra lap too it is `EXTRA LAP COVERED`, in green.

**The rule is simple: any chance of an extra lap above zero, and the number
on screen includes it.** A 1% chance is still a chance of running dry on the
last lap, and the extra energy costs a few seconds of pit time; the app never
trades one for the other on your behalf.

At low odds the gamble is a legitimate call, though, so **up to a 5% chance
the overlay shows both levels side by side**: `SAFE` 79 (covers
the extra lap) and `RISKY` 72 (exact - runs dry if it happens).
Beside each stands how many laps from now it gets you, the laps up to that
stop included.
The safe one is the recommendation; the risky one is there so you can take it
with your eyes open. Above 5% only the safe level is shown. `split_threshold`
in the config moves the cut-off.

**The last fill also takes an extra lap that is only seconds away.** When the
odds have it at zero but within 10 seconds of possible, it is in the fill
anyway: after the stop nothing can be done about it any more.

**A stop is never planned only for an unlikely extra lap.** When the tank
already reaches the likely flag and the chance is 5% or less (the same
`split_threshold`), the goal is `NO STOP - TO THE FLAG`: a stop costs half a minute.
If the lap comes after all you have to save fuel, so the card shows what it
would take (`IF EXTRA LAP`) and the laps left turn yellow. Above 5% the lap
has to be covered, by saving a little or with a stop — **but only once the
last chance to stop is near** (two laps of fuel left). Until then, up to 35%,
the goal stays `NO STOP`, with the fallback under it: `EXTRA LAP: PIT LAP 35`.
The odds settle as the flag comes near, and a stop can still be made then.
The exception is a lap that a little saving would reach: when that costs less
than the stop times its odds, the dash asks for it early, `NO STOP IF YOU SAVE`,
and keeps to it until the odds are as good as gone.

## Rain (LMU)

LMU says how wet the racing line is, and the dash keeps wet and dry laps apart.
When it turns, the plan goes over to the other lap times and burn: yours if you
have driven them, else worked out from the cars that have. On a drying track the
rest of the race is planned dry, so a fill made then is enough for dry laps. In
a race that has been dry for the most part, rain is planned to last half an
hour. When to change tyres is up to you. RaceRoom does not say how wet it is.

Both are **levels to fill to**, because that is what LMU's pit menu asks for.

The confidence setting can only push the count *higher* (a real chance of two
extra laps); it can never argue the extra lap away.

It also says plainly when there is nothing to decide: `NO STOP - TO THE FLAG`.

**Leading overall, the flag is your own**: your first crossing after the
clock reaches zero. A crossing just before zero means a whole lap more, so
the lap count gets the same odds and colours as when someone else leads.

**The last stop always gets its odds, however far out.** A stop that is not
the last waits until about 25 laps from the flag (`mc_max_laps`) before
judging the lap count, because nothing earlier can change it. The last one
cannot wait: at Watkins Glen the final stop came 26 laps from the end and the
band read `TOO EARLY TO CALL` right up to the pit entry - the
one moment the call mattered.

**Practice and qualifying end on the clock.** There is no leader to wait for:
the lap you are on when the clock reaches zero is your last. So the odds are
shown from up to 80 laps out, and the captions under the bar say what *your*
time does: `IF YOU GAIN 40s`. The count assumes you keep driving, with
the stops the fuel needs; every minute in the garage comes off it. The session
is read from the game; one it does not recognise is planned as a race.

## What it shows

```
  ADD  41.4 % VE  (34.4 L)      [LAP COUNT SURE]

  Covers 8.6 more laps (90% confidence). the lap count is not in doubt.

  Expected laps to the flag : 8.6  (exactly enough: 41.4%  (34.4 L))
  If it goes one lap longer : 9.6  (49.0%  (40.7 L), +3.0s in the pits)
  Lap count odds            : 8.6 laps 97.8%   9.6 laps 2.2%

  Leader (Hypercar) takes the flag on their lap 104
  Clock left 30:08   leader finishes in 32:17
  You take the flag 184s after them
  One MORE lap if they finish 184s later   |   one FEWER if 46s earlier

  Energy  26.7 % VE  = 22.1 L   use 7.51 %/lap  = 6.2 L/lap
  At the stop 19.2 %  (15.9 L)   stop 20s (0.40 s/%VE baseline)
  Your pace 3:50.4 (+/-1.5s)   leader 3:28.0 (+/-1.3s)
  Stop on your 1st crossing   energy lasts to your 3rd   (last stop)
  Fuel ratio 0.830 (config)   full tank 83.0 L
```

The two margins are the heart of it:

- **"one MORE lap if they finish 180s later"** — your cushion. Big number,
  safe.
- **"one FEWER if 50s earlier"** — how close you came to not needing this lap
  at all. Small number, and you are carrying nearly a lap of dead fuel.

The bar along the bottom of the window says how **likely** each is, and the
captions underneath give the seconds: `IF LEADER 185s EARLIER` and
`IF LEADER 25s LATER`. The marker is you, carrying the lap count
you are expected to run. In the middle, in the green, that count is sure. The
further right, by yellow to red, the likelier an extra lap (`+1 LAP`): a 4%
chance is a fifth of the way out, 50/50 is in the red. The further left, the
likelier the race ends a lap sooner (`-1 LAP`), which is grey because it only
costs spare fuel. There are no zones: nothing changes at any one point.

The bar and the words under its middle come from the same odds, so they always
agree, and the marker has the words' colour, as has LAPS TO FLAG. Until
the lap count can be called the bar is grey, with `LAP COUNT ESTIMATED` under
it. When two laps are about as likely
the words and the timeline name both: `LAP 27 OR 28`.

## The manual

**[docs/Ultimate-Strategy-Dash-Manual.pdf](docs/Ultimate-Strategy-Dash-Manual.pdf)** — 18 pages: installing
it, reading the display, and a section each on the choices behind the numbers
and the assumptions they rest on, with what each one costs when it is wrong.
Rebuild it with `build-manual.bat`.

## Install

Needs **Python 3.10+** on the machine you race on
([python.org](https://www.python.org/downloads/windows/), tick "Add python.exe
to PATH"). There are no other dependencies.

1. Copy this folder anywhere.
2. Double-click `make-shortcut.bat`, once. It puts **Ultimate Strategy Dash** on
   the desktop and in the Start menu.
3. Start it from there. It opens no terminal. `run.bat` does the same, with a
   terminal that closes again at once.

Run `make-shortcut.bat` again after moving the folder or installing a newer
Python. If the dash stops on an error it says so in a box, and the details are in
`%APPDATA%\lmufuel\app.log`.

Optionally `build-exe.bat` produces a standalone `dist\UltimateStrategyDash.exe` via
PyInstaller, so Python is not needed to run it afterwards.

### Telemetry

For Le Mans Ultimate the app tries the REST API first and falls back to
shared memory. If neither answers it looks for [RaceRoom](#raceroom).

**1. LMU's own REST API** on `http://127.0.0.1:6397` — on by default, needs no
plugin installed, and can report virtual energy directly. This is the default
source. Builds differ on whether VE comes back as a fraction (`0.62`) or a
percentage (`62.0`); the app works out which from the first reading above 1.0
and then sticks with it, rather than guessing per reading — a raw `1.0` is a
full tank on one build and nearly empty on another, and that is not a mistake
worth risking at the last stop.

Where it can, the app takes each car's position on track from the game's
*time into the lap*, over the game's own reference lap,
rather than distance travelled, which is both more accurate for this purpose
(what matters is the time still to run, and you are not going the same speed
everywhere) and works even if the build never reports a track length.

**2. Shared memory**, as a fallback. It reports litres rather than VE, so the
app converts using your fuel ratio.

The struct layout is decided by reading the buffer and seeing which
interpretation makes sense — the track name is legible, the lap distances are
on the track, the car names are printable. It deliberately does *not* go by
buffer size: Windows rounds a shared section up to a 4 KB page, so several
candidate layouts all map happily out of the same object and the size tells
you nothing. A layout wrong by four bytes yields a track called
"uit de Spa-Francorchamps" and lap distances of -1, which is exactly what the
content check catches.

LMU supports
TheIronWolf's rFactor 2 plugin, the same one CrewChief uses.

- Put `rFactor2SharedMemoryMapPlugin64.dll` in
  `…\steamapps\common\Le Mans Ultimate\Plugins\` (create the folder if needed).
  A known-good copy ships with CrewChief under
  `CrewChiefV4\plugins\rFactor 2\Bin64\Plugins\`, or take it from
  [the plugin's releases](https://github.com/TheIronWolfModding/rF2SharedMemoryMapPlugin).
- Enable it in `…\Le Mans Ultimate\UserData\player\CustomPluginVariables.JSON`:

  ```json
  "rFactor2SharedMemoryMapPlugin64.dll": { " Enabled": 1, "EnableDirectMemoryAccess": 1 }
  ```

Being *reachable* is not the same as being *usable*, so a source is checked
before anything it says reaches the strategy. If the REST API answers cleanly
but never reports energy or fuel for your car, the app says so and switches to
shared memory on its own, about ten seconds in. An empty grid does not count
against it — that just means no session is running yet.

Set `source` in the config to `rest` or `sharedmem` to pin one; a source you
choose explicitly is never swapped out from under you.

Note that LMU serves nothing at `/` and answers 404 there. That is a live
server, not a missing one, so the reachability check treats any HTTP response
as proof of life and only a refused connection as absence.

### RaceRoom

RaceRoom Racing Experience works too, with nothing to install: the game
publishes its own shared memory. When LMU is not running the app tries
RaceRoom by itself (`source` `auto`), or set `source` to `r3e` to pin it.

- RaceRoom has no virtual energy for most cars, so the plan is in **litres**,
  as for an LMP2. The tank size comes from the car. A car with virtual energy
  is planned in it.
- Class names come from the game's `r3e-data.json` (in the Steam folder);
  without it a class shows as a number.
- **Races against the clock only.** A race of "time + 1 lap" is planned with
  the lap after the leader's first crossing past zero. A race over a number of
  laps is not planned: the dash says so.
- **The fill is in litres to ADD**, as RaceRoom's pit menu asks: `THEN ADD 21 L`.
  In the pits it is the level, as that is what you see rising.
- **Enter those litres, not the game's Safe, Normal or Risky.** They are other
  things than `SAFE` and `RISKY` here, and the game does not say what they come
  to. Normal left 2.4 laps of fuel at the flag in one race and 3.5 in another.
- **On the race's setup screen it says `START WITH 33 L`**: the whole race and
  any likely extra lap, or a full tank when the race takes more. Starting heavier
  beats refuelling. It uses your burn, your lap time and the leader's from
  earlier races at that track in that class. Before your first race there, four
  laps of practice give it, against a leader from your pace to 10% faster. Only in
  races against the clock. Under it: whether what is in the tank
  now is enough.
- **There is a plan on the grid** once you have raced there in that class: RaceRoom
  gives no lap times before the first lap, so yours and the leader's from
  earlier races stand in until the second lap is done.
- **An obligatory stop** is planned inside the game's pit window, also when the
  tank would do the whole race: `OBLIGATORY STOP IN`. The pit lap is the last one
  that both the tank and the window allow, with 30 s to spare before it closes.
  Green on the timeline is where the stop counts and the fuel allows it. Before
  that the litres say `STOP NOW IS TOO EARLY`. When the fuel runs out before the
  window opens you are warned, but the extra stop that takes is not planned.
  It has to change two tyres, or four when the game asks for four. A yellow
  `SET 2 TYRES` stands beside the fill until they are marked in the pit menu, then
  a green `2 TYRES SET`. It is red, and so is the whole tyre tile, on the lap to
  pit and when you have asked for the pits without them. That menu can only
  be read once you have asked for the pits. When the tank already does the race,
  an unlikely extra lap included, the card says `CHANGE 2 TYRES`, `NO FUEL TO ADD`:
  fuel goes in first and the tyres after, so a litre of reserve costs time. The stop is done when the game says
  so, or when enough tyres were changed inside the window.
- **A minimum stop time** (`Min. Pit Stop Duration`) is read from the game and in
  the plan, for you and for the others. It counts from entering the pit lane to
  leaving it, and the crew lets you go before it is over: waiting is up to you. In the
  pits the dash counts down: `PIT EXIT OPENS IN 12 s`, then a green `LEAVE NOW`. Be at
  the end of the pit lane when it gets there. Litres the crew has time for while you wait anyway
  are free, so then an unlikely extra lap is fuelled for as well.
- **The leader's stops:** other cars' fuel is not served. When a tank does
  the whole race for a car like yours (same class, 85% of a tank at most),
  the leader is taken not to stop, with a 5% chance that they do. An
  obligatory stop they have yet to make is counted as certain, and the flag goes
  to whoever leads once everyone has made theirs: the first three on the road
  that have stopped and the first three that have not are compared. Otherwise the
  odds count one more stop as a coin flip.
- Your burn, the lane times and the tyre time are learned per track and
  class, kept apart from LMU's.

### Check your setup before you need it

```bat
discover.bat
```

This checks Le Mans Ultimate only; RaceRoom needs no setup.

Run that with the game in a race session. It writes `discover.txt` describing
exactly what your install exposes — which buffers exist, whether the layout
validates, what the REST API serves. **If anything is wrong, that file says
so.** The app refuses to show a fuel number it cannot stand behind rather than
guessing, so a failed check means "fix this", not "it silently lied".

It also prints the pit menu pages in full, after a list of every field in them
that mentions repairs or damage, and saves a timestamped copy of those pages
(`dump\pitmenu-<date>-<time>.json`). Run it once with damage on the car and
once without: the stop estimate in it holds the repair time the app uses
(see *Damage repairs*), and the two copies show whether it reads right.

## Using it during a race

Leave it running from the green flag. It needs to see you cross the line once
to set a baseline, and it will show a provisional figure (marked `~`) partway
round the next lap, firming up to a measured one when you complete it. So:
roughly one and a half laps from a standing start, or from whenever you open
it mid-race.

Nothing is shown before that, deliberately - a fuel number invented from an
incomplete lap is worse than no number.

Lap times are the one exception: until someone has turned a clean lap the app
falls back to the game's own estimate for the circuit. It is replaced by the real
thing on the first clean lap. Where the game reports one figure for the whole
session rather than one per car, it is used for your car only — on the grid
this was checked against, that shared figure was your pace, and handing it to
a Hypercar leader would move their flag by a minute over a stint.

| Key | Does |
| --- | --- |
| `+` / `-` | Pit on a later / earlier crossing of the line |
| `[` / `]` | Lower / raise the confidence level (only ever adds laps beyond the extra one) |
| `l` | Pin the leader's remaining stops: auto → 0 → 1 → 2 → auto. Not saved; it is a fact about this race |
| drag | Move the window |
| `q` / `Esc` | Quit (position is saved) |

`+`/`-` is the one you will use. By default it plans for a stop at the end of
your current lap; press `+` to ask "what if I stay out one more lap first?".

Run it windowed or borderless — an always-on-top window cannot draw over
exclusive fullscreen.

## Configuration

Written to `%APPDATA%\lmufuel\config.json`. Create it with defaults:

```bat
run.bat --write-config
```

| Setting | Meaning |
| --- | --- |
| `source` | `auto`, `rest` or `sharedmem` (LMU), `r3e` (RaceRoom) or `sim` |
| `reserve_energy` | %VE a fill at a stop leaves aboard at the flag. Default 1.0. It does not count once the tank aboard reaches the flag: using it up is no alarm |
| `reserve_litres` | The same, in litres, for LMP2/LMP3. Default 1.0 |
| `pit_lane_litres` | Litres burned crawling the lane, for LMP2/LMP3. Default 0.3 |
| `refuel_litres_per_second` | Litres a second while fuelling, for LMP2/LMP3. Default 2.0; your stops refine it |
| `refuel_seconds_per_percent` | Seconds to take on 1% VE. Default 0.40; your stops refine it |
| `refuel_overhead` | Fixed crew seconds on any stop that takes energy. Default 3.0 |
| `pit_lane_energy` | %VE used crawling through the lane |
| `pit_lane_loss` | Seconds in the lane, service excluded — the **fallback** for tracks the app does not know (see below) |
| `pit_lane_lengths` | Lane lengths in metres for tracks the table lacks, keyed by any fragment of the name: `{"Circuit of the Americas": 500}` |
| `other_service_time` | Driver change or any other service on every stop; added after the fuelling. Default 0 |
| `tyre_change_time` | How long the tyre change itself takes, added after the fuelling when the pit menu has them, until one of your own tyre changes has been measured, this race or an earlier one. Default 13 (four tyres, as timed in the game). Replaces `tyre_service_time`, which is ignored |
| `tyre_change_time_two` | How long changing one or two tyres takes, when the pit menu asks for that. Default 5 |
| `fuel_save_max_laps` | The most saving ever asked for, as the game's own Save Target: laps on what a tank normally lasts. Default 3.0 |
| `fuel_save_cost` | Lap time saving fuel costs: seconds a lap per 1% less burn. Decides which strategy is called fastest. Default 0.08 - from published guidance, time your own |
| `pit_exit_fraction` | Where you rejoin, as a fraction of a lap |
| `pit_loss_uncertainty` | One sigma on any stop's lane time, seconds, fed into the odds. Default 5.0; 0 trusts the figure exactly |
| `leader_stops` | The leader's remaining stops. `null` estimates from their stint length once two of their stops have been seen — until then the odds count one more stop as a coin flip. `l` sets it live |
| `leader_pit_loss` | The leader's whole stop, seconds. `null` (default) works it out from the energy they still need |
| `log_races` / `log_dir` | Write a per-session log of what every plan was built from (default on, `%APPDATA%\lmufuel\logs`) |
| `learned_file` | Where measured lane and tyre times are kept between races. Default `learned.json` beside the config; written only while `log_races` is on |
| `confidence` | Extra caution beyond the extra lap, e.g. covering a chance of two. Cannot reduce the count |
| `split_threshold` | Up to this extra-lap chance, SAFE and RISKY loads are shown together, and no stop is planned only for that lap. Default 0.05 |
| `leader_stops` | `null` estimates from their stint length; set a number to force it |
| `tank_capacity` | Litres, for any car. A last resort: it cannot know which class it is being asked about, and the app says so on screen when it uses it |
| `tank_capacities` | Litres per car class, e.g. `{"LMP2 Pro": 70.0}`. Keys match any fragment of the reported class name, longest first. Usually empty — see the table above for what is known already; this is for a class the app has never heard of, or for correcting one it has wrong. Beats both of those and `tank_capacity`; a tank the game itself reports beats all of them |
| `manual_energy_per_lap` | %VE per lap, when telemetry cannot supply it |
| `screen` | Which display to open on: `"saved"` (default) — a window where you last left it, the first time in the middle of your main display — or `"smallest"`, the smallest by area, for a separate dash screen. With a single display it is always `"saved"` |
| `fullscreen` | With `"screen": "smallest"`: fill that display edge to edge, over its taskbar, with no title bar. Default `true` |
| `window_w` / `window_h` | Window size in pixels. Unset: `window_fraction` of the display it opens on |
| `window_fraction` | How much of that display to take, as a fraction of its **area**. Default 0.125 (905x509 on a 1440p screen); 0.25 is twice the area |
| `scale` | Type size on top of whatever the window size implies. Default 1.0 |

### The window and the display

**By default the dash opens in a window**, the first time in the middle of your
main display. Drag it where you want it; it opens there again. If that display
is gone the next time, it comes back to the main one.

**With a separate dash screen**, put `"screen": "smallest"` in
`%APPDATA%\lmufuel\config.json` (no file there yet? `{"screen": "smallest"}` is
all it needs). The dash then fills your smallest display — a 1024x600 one on
the rig it was made for — edge to edge, over its taskbar, with no title bar. The
layout scales to it (0.8 of the size it was drawn at), and the text is
grown back by 15%, no caption under 12 pt, with tighter gaps to make room. It is still an ordinary window underneath: it takes the keys when
clicked, and `q` or `Esc` closes it. Anything else on that screen, such as
TinyPedal widgets, is covered while it is open. Set `"fullscreen": false` for a
normal window on that display instead.

In a window the dash takes **an eighth of the monitor it opens on** —
905x509 on a 2560x1440 screen — and scales the type to match. It picks that
monitor from the position it was last quit at, so drag it where you want it
once and it will size itself correctly from then on. Before it has ever been
placed it uses the primary display, which on a triple-screen rig is the whole
Surround array; pin `window_w` and `window_h` if that is not what you want.

`window_fraction` is how much of that display to take, **as a fraction of its
area** — which is how a window reads on a desk, and the reason halving it is
0.125 rather than 0.25. Doubling the area is `0.25` (1280x720); halving it
again is `0.0625`.

The layout is drawn for that shape: the load you are reading on the left, the
four supporting numbers in a block beside it, the call across the bottom above
the margin bar. It is one layout at one set of proportions — type, gaps and
all — scaled to whatever window it is given, between 0.65x and as large as you
like. The floor is set by the chance-of-an-extra-lap cell: a font rounded down
to whole points stops shrinking as fast as the box drawn around it, so that is
the first thing to run out of room.

The process declares itself DPI-aware at startup. Without that, Windows lays
the window out in virtual pixels and stretches the result on any display not
at 100% scaling, which leaves it the right size and blurry.

### The pit lane

The time a stop costs is the service plus the lane — slowing to the limit,
crawling its length, getting back up to speed — and the lane is a property of
the circuit. `lmufuel/tracks.py` knows it for Sebring, Spa, Le Mans, Imola,
Sao Paulo, Fuji, Bahrain and Portimao, worked out from the lane length at a
60 km/h limit plus 6.6 s to slow and 8.8 s to accelerate: 36 s at Spa, 51 s at
Le Mans. The track is recognised from the name the game reports, however it
is spelled; the title bar shows the figure in force (`PITLANE 36s`) and the
console where it came from (`Pit lane 36s Spa-Francorchamps`).

**Your own stops beat the table.** Each stop is timed from the line before
it to the line after it, against the same laps at your pace, less the time
standing still: what is left is the lane, as you drive it. The figure is
remembered per track between races (`learned.json`, next to the config), and
from your first stop at a track it is the one in force — `PITLANE 29s` on
screen, `29s measured x2` in the console. At Watkins Glen, which the table does not know, every stop was being
charged 45 s for a lane that cost 29-30. It works whichever side of the box
the line is on. If the lap into the pits was slow before you reached the pit
entry — a pause, a spin, crawling while you set up the stop — the clock starts
at the pit entry instead, so the stop is still measured; only the braking
into the lane, a second or two, is left out.

**The figure in force is always on screen**, top right of the title bar:
`PITLANE 36s`. A track it does not recognise falls back to `pit_lane_loss` and
says so there in yellow — `PITLANE 30s - UNKNOWN TRACK` — until your first stop there
measures it. The odds then allow for more doubt about the lane
(`pit_loss_uncertainty_unknown`). Adding the lane length under `pit_lane_lengths`, keyed by any
fragment of the reported name, fixes it from the start.

The table holds the time *spent* in the lane; what goes into the plan is the
time **lost**, which is a few seconds less because the lane replaces a stretch
of circuit you would have driven anyway — about 7s of the 36 at Spa. The
difference matters in the direction that hurts: charging the full figure puts
every crossing after a stop later than it really falls, so the flag arrives
before one of them and a lap you still owe goes missing.

### The refuel rate

The community figure is **about 0.4 seconds per 1% of VE** — so a full 100%
fill is roughly 40 seconds of flow, and every 10% you leave out of the pit menu
saves about 4 seconds. That is the app's baseline.

It is a baseline, not the last word: the rate moves with class and BoP. So the
app watches energy rise while you are stationary — ignoring the seconds spent
idling before the hose goes in and waiting on tyres afterwards — and folds each
stop it sees into the figure. One stop is a single noisy sample, so it is
averaged against the baseline rather than replacing it; the measurements take
over as they accumulate. The display tells you which you are looking at
(`0.40 s/% base` against `0.40 s/% x3`).

Only a real stop counts. The garage handing the car back full reads as
energy rising too — 12% to 100% between two frames once, which as a "rate"
was seven times a real crew's and had the next race's stops planned at 13 s
when they took 50. A visit with a jump no hose can make (more than three
times the baseline rate) is thrown out whole, and so is one timed across a
session restart.

`refuel_overhead` is separate: the fixed crew seconds for placing the car and
the nozzle, charged once on any stop that takes energy.

### Tyres

In LMU the crew refuels first and changes the tyres after, so a tyre stop
lasts the fuelling **plus** the tyre change, one after the other. A change of
all four takes about 13 s (two take about 5 s).

**Whether tyres are changed is read from the game's pit menu** — the MFD
settings, as the crew will carry them out — every few seconds, and every two
while you are in the pits. Set tyres in the pit menu as you normally would and
the third tile follows: **`+13s` `4 TYRES`** (`+5s` `2 TYRES` when
only two) or **`NO` `TYRE CHANGE`**. The menu is only ever
read, never changed. When it cannot be read — the shared memory source alone,
or a game build that names its rows differently — the tile says
`TYRES > NOT READ` and no tyres are planned: a stop planned too short only
ever makes the app ask for more fuel, never less.

- The stop is then charged the fuelling plus the tyre change:
  `tyre_change_time_two` (5 s) for one or two tyres, and for three or four
  `tyre_change_time` (13 s) until one of your own tyre changes has been
  measured, then the median of those. A tyre change is measured as the time
  the car stands still after its fuelling and overhead; a stop counts as one
  when that is at least 3 s. Stops taking under 5 units (penalties) or
  standing over 120 s are ignored, and so is any stop with a repair in it.
- The **fuel** still covers the stop turning out short — if you change your
  mind and skip the tyres, you rejoin earlier and may owe a lap more, and
  SAFE already has it.
- One more lap of fuel costs its flow time with tyres as well as without:
  the tyres come after the fuel, so they hide none of it.

**Damage repairs.** The fourth tile says what the next stop will do about
damage, in yellow when there is any:

| Tile | Means |
| --- | --- |
| `+113s` `REPAIR ALL` | The pit menu is set to repair everything; this much is in the plan |
| `+30s` `REPAIR BODY` | Set to repair the body only |
| `NO` `REPAIR > CAR DAMAGED` | The car is damaged and the menu says do not repair; nothing is charged |
| `+30s` `REPAIR` | The pit menu cannot be read; the game's repair time is in the plan |
| `?` `REPAIR ALL > TIME UNKNOWN` | A repair is set but the game has not said how long it takes; nothing is charged |
| `NO` `DAMAGE` | Nothing to repair |
| `--` `DAMAGE > NOT READ` | The game does not say |

The seconds are the game's own estimate for the damage on the car, read
every two seconds. They are charged once, at the next stop, on top of fuel
and tyres. The crew can take up to about 5 s longer: the game adds a random
delay it does not announce. A long repair can take a lap off your race, so
EXACT drops; SAFE still covers the lap you would owe if you call the repair
off, when the tank has room for it. With no stop left to make, the bottom
strip says what coming in for the repair would cost. Whether a repair is
worth it is your call: the app does not know what the damage costs you a lap.
`practice.bat --damage 30` rehearses it with 30 s of damage.

The time a tyre change **takes** is remembered per class, in
`learned.json`: the next race starts from your own crew's figure (`+13s
REMEMBERED x3`) instead of the config's. Tyre times remembered before this
change were whole stops, timed as if tyres and fuel ran together; they are
not read.

### Held in the pits

From pit entry to pit exit the plan made on the way in stays on screen:
**IN THE PITS**, with what is in the tank right now beneath
it. The big line counts the stop down: `STOP TAKES 55s` on the way in, then
`32s LEFT IN THE BOX` from what is really going in plus the tyres and the
repair, and `ANY MOMENT NOW` at the end, because the crew can take up to 5 s
longer over a repair. Nothing learnt while stationary changes what to fill to, but at Watkins
Glen the call changed four times with the car in the box — the line is
crossed in the lane there, and once enough was in, the stop still being
made stopped counting against the lap count. A number that moves while the
hose is in is worse than no number.

In practice and qualifying you may simply be parked, so there the plan goes
live again a minute after the planned stop would have been over.

### Every stop is counted

The lap count charges **every** stop between now and the flag, not just the
next one. In a race the tank cannot cover in one more stint, the stops after
this one go on the latest crossing the fuel allows, each costing its lane and
its service. The console says how many: `2 more stops needed (130s
counted)`. Charging only the next one is what had a 2h24 race at Road
Atlanta three laps long for its first forty laps.

It never counts more stops than the race needs from the fuel aboard now. Early
in a stint "stop on the next crossing" can force an extra stop behind it, but
nobody makes that one, and a stop counted that never comes costs a lap of fuel
you needed.

`pit_lane_loss` is the one worth measuring, since it sets what the safety lap
costs you in time. There is no fuel ratio setting by design — see above.

## Rehearse it

```bat
run.bat --source sim
```

The window is marked **PRACTICE** in red while it runs, and nothing
about a practice session is written back to your config - `run.bat` afterwards
reads the game as usual. Quitting saves only the window position and the
settings you change in the window; anything you have not set yourself stays
out of the file, so an improved default reaches you on the next update.

Runs a simulated six-hour Le Mans at 120x, joining with about half an hour left
and roughly five laps of energy in the car, so you can see the last-stop call
play out without waiting for a real race. The simulated cars run on virtual
energy like the real ones. `run.bat --console --source sim` prints the same
thing as text.

## How the numbers are worked out

1. **Leader's flag.** Their crossings are projected from their position on
   track and their recent median pace, and the first one at or after the clock
   expires is the flag. Their remaining stops, estimated from how often they
   have been pitting, push it later.
2. **Your lap count.** The same projection for you, including the time your
   own upcoming stop costs. Your first crossing at or after their flag is where
   your race ends. (Being *slower* can genuinely save you a lap — the model
   accounts for it.)
3. **Energy.** Laps from pit exit to the flag, times your measured %VE per
   lap, plus reserve, minus what is still aboard when you reach the pumps.
   The fill itself is worked out from the hardest five laps in a row you have
   driven in this race, plus 4%: you may push after the stop. On a wet track
   SAFE also holds the laps it takes if the line starts to dry.
   Litres are that figure times the fuel ratio.
4. **Confidence.** Lap times are not constant, so a few thousand runs are
   simulated using the spread of your own and the leader's recent laps. That
   gives the odds on each lap count, and `confidence` picks which one to fuel
   for.

Steps 1–3 feed each other — more fuel means a longer stop, a longer stop means
you cross the line later, and crossing later can move you to the other side of
the leader's flag — so it iterates until it settles.

Pace and burn are medians over recent laps with in-laps, out-laps and traffic
laps discarded, so one lap stuck behind a slower car does not move the number.

### Not trusting the inputs

Every lap count is `time remaining / lap time`, so a wrong clock or a wrong
lap time silently doubles or halves the fuel figure while looking perfectly
plausible. A build that named its elapsed time differently once did exactly
that: elapsed read as zero, "time remaining" became the whole race, and the
app said 14 laps where the game said 7. So neither input is taken on trust:

- **The race clock starts at the green flag**, the first class's, not at the
  start of the formation lap. The app reads the green from the cars' lap
  times. Start it before the formation lap if you can; `race start not seen`
  means it had to estimate, and the plan may hold a lap too many.
- **The race clock is verified against wall time.** The reported time
  remaining has to count down at one second per second. If it is frozen, in
  the wrong units, counting up, or reads as the full race with laps already
  completed, the app refuses to plan and says why, rather than show a number
  that is confidently wrong. A clock that was running and stopped is a
  pause, and reads `GAME PAUSED`.
- **Old numbers are not left standing.** If the game does not answer for 10
  seconds the overlay goes back to `WAITING`.
- **Lap times are timed independently.** As well as reading the API's lap
  time, the app times each lap itself from the session clock at your crossings.
  The API's figure is used while the two agree (it is the more precise); if
  they disagree by more than 5%, the API field is the suspect and the timed
  value wins, with a warning.

## What the odds are odds on

The extra-lap chance is a Monte Carlo over everything that can move the
leader's flag relative to your crossing. Lap-time scatter is the small part —
a few seconds either way over the laps left. Two things move it by far more,
and after the first real race ended a lap longer than a "<1%" allowed for,
both are sampled too:

- **Every stop's lane time**, yours and the leader's, is drawn around its
  figure with `pit_loss_uncertainty` (5 s). A table entry is not a
  measurement, and a stop ten seconds quicker than planned moves your
  crossing ten seconds.
- **The leader's stop count**, when it is still in doubt — see below.

## Does the leader have to stop again?

This decides a whole lap of yours, so it is measured rather than guessed
wherever the game allows it.

The app keeps an energy history for **the five cars at the front** — the flag
is shown when whoever is P1 *at the end* comes round, which need not be
whoever leads now — and works the leader's burn out over their **last five
laps**. Their tank against the cost of the run to the flag gives the answer
directly, with a margin in laps attached:

```
stops 0 after 8 energy (+2.4 laps)   they get there on this tank, comfortably
stops 1 after 2 energy (-2.8 laps)   they cannot; one more stop
stops 0? after 1 energy (+0.3 laps)  too close to call
```

"after N" is how many stops the game says they have already made — a count,
not something the app had to witness, so it is right even if you started the
overlay mid-race.

Only the third case is a coin flip, and only while it stays close: inside
±0.6 of a lap a safety car or a bit of lifting flips it, so half the odds
carry the other answer: a splash more, or no stop after all. Outside that the answer is taken as known and RISKY becomes
offerable again.

This is confirmed working on your install: the REST API serves `veFraction`
for every car on the grid (36 of 36 at Spa), and it is a genuinely separate
number from `fuelFraction` — across one grid the two differ by a factor of
1.06 to 1.27, car by car, so reading energy really does mean energy.

**If a future build stops serving it**, the console says `leader energy
not reported` and it falls back to the old route — their observed stint
length, which needs to have seen them pit twice, and a coin flip until then.
`discover.bat` reports `cars_reporting_energy` if you ever need to check.
Shared memory has no virtual energy, so there it uses each car's fuel against
its own capacity, which answers the same question.

`l` still overrides everything if you can see the answer with your own eyes.

**How long their stop takes** is worked out too: the pit lane, the energy they
still need plus two laps spare at the refuelling rate, and tyres as an even chance, since nobody can see those.
`leader_pit_loss` in the config fixes the whole stop instead.

**Who leads when the flag falls** may not be who leads now. Each of the five
cars at the front with a measured burn is run to the end of the clock with the
stops it still owes, and so are you; the flag is for whoever is ahead by then.
The console says `Lead at the flag: ...` when that is somebody else. If the
leader's own energy is not known the app assumes they keep the lead.

## The race log

Every session writes `%APPDATA%\lmufuel\logs\lmufuel-<source>-<date>.jsonl`:
one JSON line every two seconds with what the plan was built from (positions,
paces, the stop count assumed for the leader, the lane time, the odds) and a
line the moment you enter or leave the pits. After each stop it also writes
what the stop measured — `stop_note`: time standing still, fuelling, the tyre
part — and what the lane came to, `lane_note`, each with whether it was kept
and, if not, why. If a race ends a lap longer or shorter than the app said,
or a stop was not learned, this is where the reason is found. Set
`log_races` to `false` to switch it off.

## When no stop is left

The app plans your *next* stop, so once you have made your last one there is
no stop left to plan — and it works that out from the tank rather than
assuming. If what you are carrying reaches the flag, no pit lane goes into
the timeline; if it does not, the stop is planned in full as before. Getting
this wrong cost a lap off LAPS TO FLAG for a whole closing stint, because a
pit lane that is never entered still pushed a crossing past the flag.


Once what is in the tank reaches the line, the question stops being "what do
I fill to" and becomes "does what I have get me there". The headline changes
with it: **NEED TO FINISH** and the %VE the rest of the race costs, with the
litres beside it. The figure is for the likely lap count; while an extra lap
is possible, **IF EXTRA LAP** beside it says what that one would need.

The last laps are run on an expired clock — a timed race ends on the leader's
next crossing *after* the clock reaches zero — and the overlay keeps planning
right through it. It says `race clock has run out - the flag falls on the
leader's next crossing` on the top line while it does.

## Limits worth knowing

- RaceRoom has been through three races with a stop, one of them with tyres.
  Two tyres are timed, four are not: that time and the lane it starts from are LMU's. See [RaceRoom](#raceroom).
- The lane loss is still worked out from the lane's length, not measured.
  On the one stop there is data for, the model charged ~47s where the in-lap
  and out-lap together actually cost ~27s. Measuring it from your own stops
  — in-lap plus out-lap against your pace — is the real cure; the race log
  records what that needs.
- The leader's remaining stops are a guess until two of their stops have
  been seen. Set `leader_stops` in the config or press `l` if you know.
  A visit at lap 0 (leaving the garage) is not a stop, and one within three
  laps of the last (a penalty) is not the end of a stint. When a new session
  starts — a restart, practice into the race — the stops seen in the old one
  are forgotten; the pace and burn measured there are kept.
- An LMP2 leader can report `0.0` energy for a whole race through the REST
  API. That is read as "not reported", not as a car about to run dry.
- Tyres come from the pit menu as the game's REST API serves it. Its row
  names ("TIRES:", "FL TIRE:" ...) are taken from another open-source LMU
  tool and have not been checked against a live game here yet; if the tile
  says `TYRES > NOT READ` with the game running, they differ — run
  `discover.bat` and the pit menu pages it saves will show how.
- The repair time (`damage` in the game's stop estimate) and the pit menu's
  `DAMAGE` row are as other open-source LMU tools recorded them, and have not
  been checked against a live game here yet. Not known: whether the seconds
  change when the menu goes from repair all to repair body.
- If the leader retires or is passed, the app follows whoever is P1 now.
- It does not touch the game: it reads telemetry and does arithmetic. Setting
  the energy in the pit menu is still yours to do.
- Litres are only as right as the fuel ratio, which moves with your driving.
  The app tells you where its fuel ratio came from, and the %VE figures do not
  depend on it at all.

## Tests

```bat
run.bat selftest
```

## Seeing what is actually in force

```bat
config.bat
```

Prints the config file's location, the settings in force, and anything it had
to ignore. `"source": "sim"` in a config file is always ignored: practice mode
runs only from the command line, so a stale entry cannot quietly replay a
simulation when you meant to read the game.

Nearly 800 tests covering the race-end maths (including both knife-edge cases),
the strategy (stops left, fuel save, the last stop's fill), the lane and tyre
times learnt from your stops, the plan held in the pits, the advice the
overlay gives, the energy model and live fuel-ratio tracking, the
refuel-rate baseline and its refinement, source selection and fallback, REST
parsing and reachability, config persistence, the estimators, the energy
arithmetic and the shared-memory layout detection.

## Licence

[MIT](LICENSE): use it, change it and share it, as long as the notice stays with it.
