# Ultimate Strategy Dash — live fuel and pit strategy for Le Mans Ultimate and RaceRoom

Tells you, live, **which lap to pit on and how much fuel to take there**, in a
timed race in Le Mans Ultimate or RaceRoom. Beside it the race strategy: **how
many stops are left, whether saving fuel takes one away, and whether to push,
hold or save** on this stint and the next.

| Le Mans Ultimate | RaceRoom |
|---|---|
| ![Le Mans Ultimate: a level to fill to, in virtual energy](docs/overlay.png) | ![RaceRoom: litres to add](docs/raceroom.png) |

**Version 8.27.0.** What changed in each version:
[docs/CHANGELOG.md](docs/CHANGELOG.md) (also as
[a PDF](docs/Ultimate-Strategy-Dash-Changelog.pdf) beside the manual). `run.bat --version`
says which one you are running.

## The two games

The dash finds whichever game is running by itself, and there is nothing to
install in either. The strategy is the same for both. What differs is what the
game tells, and what its pit menu asks for:

| | Le Mans Ultimate | RaceRoom |
|---|---|---|
| read through | its REST API | its shared memory |
| planned in | virtual energy (%VE); litres for LMP2 and LMP3 | litres; %VE for a car that has it |
| the fill is | the level to fill **to** | the litres to **add** |
| races against the clock | yes | yes, "time + 1 lap" too |
| races over a number of laps | no | no: the dash says so |
| obligatory stop, pit window, minimum stop time | not read | yes |
| fuel to start the race with | `START WITH`, before you press Drive | `START WITH`, on the setup screen |
| plan on the grid | from the burn of earlier races, a built-in one or the game's estimate | from the burn and lap times of earlier races there |
| the other cars' fuel | read: the leader's stops are worked out | not given: worked out from your own tank |
| tyres in the pit menu | read all the time | read once you have asked for the pits |
| repair time after damage | yes | not given by the game |
| rain | yes | not given by the game |

More on each: [Le Mans Ultimate](#le-mans-ultimate) and [RaceRoom](#raceroom).

## The problem it solves

A timed race does not end when the clock hits zero. It ends when the **overall
leader** next crosses the start/finish line — and every other car takes the
flag at *its* next crossing after that. In a multi-class race your class is
irrelevant: a Hypercar decides when your GT3 race is over. In a RaceRoom race
of "time + 1 lap" the leader has one more lap to go after that crossing.

So the only thing that sets your fuel load is an integer:

> how many more times will I cross the line?

And that integer flips on a knife edge. If the leader takes the flag a few
seconds before you reach the line, you are done. If they take it a few seconds
*after* you crossed, you have a whole extra lap to cover — and if you fuelled
exactly, you do not finish.

This app predicts the leader's final crossing from their pace and their
position on track, works out which side of it you land on, and converts that
into fuel. It also tells you what the safety lap costs, so *you* decide
whether to carry it.

## Litres or virtual energy

The plan is in **whatever runs out first**, and in that unit only:

- **Litres** for most RaceRoom cars, and for an LMP2 or LMP3 in Le Mans
  Ultimate. The tank is the limit and the pit menu asks for litres.
- **%VE** for a Hypercar or LMGT3 in Le Mans Ultimate, and for a RaceRoom car
  that has virtual energy. A full load is 100% whatever the car, and litres are
  shown alongside.

Everything else is identical: the lap count, the odds, the leader's stops, the
margins. The maths never knew which unit it was in.

### How big the tank is

RaceRoom reports the car's own tank, so there is nothing to look up. Le Mans
Ultimate gives it on its refuelling page. When that page does not answer, the
app goes by the class:

| class the game reports | tank | |
|---|---|---|
| `LMP2` | **75 L** | read from the game in December 2026; 63 L in September |
| `LMP2_ELMS` | **75 L** | believed, not measured |
| `LMP3` | **100 L** | believed, not measured |

The size changes with the car and the game version, so look at the `Tank` line
of the console (`run.bat --console`) if litres look wrong. It says which tank
the plan was built on:

| | |
|---|---|
| `tank 105 L (car)` | the game reported it: normal in both games |
| `tank 75 L (LMP2 spec)` | the figure for that class above |
| `tank 75 L (LMP2)` | your own `tank_capacities` entry matched |
| `tank 75 L (config)` | nothing could say what *this* car holds, so the class-agnostic `tank_capacity` stood in. The app warns you |

**A class the app cannot size** is planned in **percent of the tank**,
labelled `% TANK` and never `L`, which still tells you everything except the
number to type into the pit menu. Give it the litres and it plans in litres.
Either one figure, or, better, one per class — keyed by any fragment of the
class name the game reports (`LMP2` matches `LMP2_ELMS`), longest match wins:

```json
"tank_capacities": {"LMP2 Pro": 70.0}
```

It beats everything except a tank the game itself reports, so it is also how
you correct the app if it ever has a class wrong. Read the real figure off the
car's garage or setup screen.

### The fuel ratio (cars with virtual energy)

The **fuel ratio** says how much physical fuel goes with the energy: at `0.83`
a full tank of energy is 83 litres.

    litres = VE% x fuel_ratio

**It is measured, and there is deliberately no setting for it.** It is the
result of how much fuel the car burns per % of VE, which depends on throttle
use and driving style, so it moves as you drive. A fixed copy in a config file
would be wrong as soon as you drove differently. The console says which source
it came from:

| shown as | meaning |
| --- | --- |
| `telemetry` | the car reported it. Trust this |
| `observed` | derived exactly from VE and litres seen together |
| `inferred` | guessed from the tank size. Litres are approximate |
| `unknown` | no fuel ratio available — %VE still works, litres are not shown |

If two sources disagree, or nothing has confirmed the ratio for a while, it
says so.

It is used for one thing only: turning an *amount to add* into litres. How much
is in the tank is read from the game (`= 31.9 L`); only without any reading is
it worked out, and then marked with a tilde (`~ 31.9 L`). The laps to the flag
and the %VE to take do not depend on it at all, so **the number you type into
the pit menu is right even when the ratio is unknown**.

The overlay shows the ratio only when there is something to do about it:
`SET RATIO 0.99`, when the next stint would run out of fuel before energy
(below).

## Reading it at speed

The window is laid out for a glance on a straight, top to bottom:

1. **The goal** (big card) — **how many laps until you pit, and which lap that
   is**: `PIT IN` `14.3 LAPS` `PIT LAP 35`. Blue, `SAVE FUEL - PIT IN`, when that
   lap takes some saving. Below it the burn that gets you there (`BURN 2.86
   OR LESS`) and what comes next (`THEN 1 MORE STOP`, `WINDOW OPENS LAP 18`).
   On the lap itself it reads `PIT THIS LAP`; in the pits it counts the stop
   down; with no stop left it is the distance to the flag, and `FINISH LAP 31`.
   **Before the start** it is planned on your burn from earlier races there, or
   the built-in one, and says `BURN FROM EARLIER RACES` until a lap is measured. At
   a track you never raced it takes the burn LMU itself expects, and says
   `GAME'S ESTIMATE`.
   Over the next five laps that burn fades out, at once if you are saving.
   In its corner **the burn**: your last lap against the target (below).
2. **The fill** (beside it) — what to take **at that stop**, exactly as your
   game's pit menu asks for it. In Le Mans Ultimate `THEN FILL TO` and a level,
   in %VE or litres: what you leave the stall with. In RaceRoom `THEN ADD` and
   the litres to put in.
3. **The timeline** — across the full width: where your stops fall between
   now and the flag (below).
4. **Four tiles** — laps to the flag (coloured by how sure that is, and to a
   tenth like every lap count here: it falls all the way round the lap); what
   to fill to `IF YOU STOP NOW`, or with no stop left the laps of VE or fuel
   in the car (green with a lap to spare at the flag, yellow with less, red
   up to a lap short); the tyres at the stop (**`+13s` `4 TYRES`** or **`NO`
   `TYRE CHANGE`**, and whether new ones pay, see [Tyres](#tyres)); and the damage repair (**`+30s` `REPAIR IF 1.2s A LAP
   SLOWER`** or **`NO` `DAMAGE`**). Tyres are read from the game's pit menu; the repair only in Le
   Mans Ultimate, as RaceRoom does not give its time. With no stop
   left the first is what is **in the tank** and the third what will be left
   **at the flag** (green; yellow if an extra lap of 1% or more would not be reached; red if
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
Within a few seconds of the flag of a race it also shows how it went:

| Tile | Meaning |
|---|---|
| `0.9 L` `FUEL LEFT AT FLAG` | Fuel, or VE, left in the car. Yellow under 0.3 |
| `51s` `1 STOP > 55s PLANNED` | What your stops cost against your usual lap, and what the dash had planned |
| `2.47 L` `A LAP > 3% SAVED` | Your use on clean laps, against your normal |
| `LAP 26` `LAP COUNT RIGHT SINCE` | From that lap on, the dash had the right number of laps |

The yellow line over them is the one thing most worth knowing, if there is any: a close
finish, less filled than asked for, a stop dearer than planned, a plan that wavered. The rest is in
[the report](#the-report-after-a-race). It comes from the race log, so with `log_races` off there is only
your place.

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

  Beside the word stand the laps: what is left of this stint, to a tenth
  (`PUSH 7.6`), and all of the next (`PUSH 11`).

  It is about fuel only, not tyres or traffic. The next stint's word is a
  forecast. A stricter word shows at once, an easier one after a minute.
- **The lap to pit on already holds the saving.** The dash never asks for a
  number of laps to save: it names the lap, and the burn that gets you there.
  A save is planned only when it takes a stop away **and** is the faster way
  to the flag: the lap time it costs over the rest of the race against the
  stop it saves. When saving is fastest the whole display follows it: goal,
  timeline and fills. If it takes away your last stop the goal reads
  **`NO STOP IF YOU SAVE`** in blue, never a plain "no stop". In the last three laps it
  says so at once when up to 5% less burn spares the stop.
- **In Le Mans Ultimate it also says what to set as Save Target** on the
  car's fuel page: **`SAVE TARGET +1`** in a box in the big panel, with the laps that
  page then shows (`12.9 LAPS`), for the fuel-saving lights. It is always there; `NONE`, as on the
  car's own page, means the fuel page gets you there without one.
  **A sound tells you when it changes**: two rising tones for a higher step, two falling
  ones for a lower. The new step has to stand for 2 seconds first. `save_target_volume`
  sets how loud, 0 is off; it plays on the Windows default sound device.
  The step is the lowest that reaches the lap you need. The game's step ends
  there with an empty tank; the dash's figure keeps 1 L or 1 %VE. So stay a
  little on the saving side of the lights. If the usage on the fuel page is
  clearly higher than the dash's, go one step up: which of your laps the game
  counts with is not known for certain. No step is shown when none gets you
  there, or when a car with virtual energy runs out of fuel first.
- **It never asks for more than three laps extra out of a tank**
  (`fuel_save_max_laps`), as LMU's own Save Target does at +3: three laps on what a tank *normally* lasts, not on
  what you burn at the moment. Counted from the burn of the moment, as it was
  before 6.0.0, every lap you saved moved the target further away, until it
  was out of reach. A save has to stand for a minute before it is called,
  and is dropped at once when it goes out of reach.
- **It asks only when it clearly pays**: 8 seconds won, even if saving costs
  15% more than measured, and no more than three stops left
  after it. Further from the flag a yellow, rain or a repair undoes it: just drive.
- **Your normal burn** is what that is counted from, and the dash works it
  out itself: from your earlier sessions at the track in that class (the
  highest steady burn of each, kept in `learned.json`). Until it has three,
  the figure built in for the track and class counts as one more; there is
  one for 27 combinations in Le Mans Ultimate and none for RaceRoom.
  Burn more today and it rises at once; burn less and it stays.
  Events at double or triple fuel use are told apart by what you are burning.
  On a track neither knows, LMU's own expected burn is used. Without
  that either, **no saving is asked for** until you have driven a session there;
  a practice run is enough. Wet laps are kept apart: they cost less.

  Saving costs **0.1% of your lap time for each 1% less burn**: in a GT3 0.11 s
  a lap at Monza, 0.14 at Spa, 0.24 at Le Mans. That is measured in Le Mans
  Ultimate, between 4,936 pairs of stints of the same driver in the same race; in
  RaceRoom the same share is used, not measured. It may be a little high, as a
  driver who eases off burns less too. Your own races cannot tell it: one pair of
  stints is off by some five times the cost. To set your own, put seconds a lap
  per 1% in `fuel_save_cost`.
- **The burn gauge** — small, in the goal's top right corner.
  The figure on the left is your **last clean lap**, the one on the right how
  far that is off the target (`▲ 0.06` is too much). On the line under them the
  white square is that lap and the white mark the target: left of it, in the
  green, is good; right, in the red, is too much. The target's own figure is in
  the same panel: `BURN 2.96 OR LESS`, and while you save, what that wins:
  `SAVES A STOP, 50 S`. On `PUSH` the figure is left out until you come within
  2% of it. **On the last stint it is what to aim for** when there is
  more aboard than you need: `AIM FOR 3.40 A LAP`. While an extra lap could still
  come, that lap stays covered. Once the lap count is certain (no extra lap even
  if you get 4% quicker) it takes you to the line with 1% left. Not in the wet. With a stop to come it is the most you
  can burn and still make the lap in the goal. With far more fuel than you need
  the target and the arrow are left out: nobody drives to a figure twice their
  own.

  **Burning too much to finish** turns the goal red. On the last stint, when
  the average of your last three laps would leave less than 0.3 L or 0.3% VE at the
  flag (six laps where the game gives fuel in steps, as in an LMP2), it reads `SAVE FUEL TO THE FLAG`, and the line at the top gives
  the figures (`LAST 3 LAPS 3.28 %VE, MAX 3.20 %VE A LAP`). It goes as soon as
  the average is back under it.

  **The unit is that of whatever runs out first this stint.** In a car planned
  in litres that is always `L`. With virtual energy
  a bare `3.10`, in %VE, is how it should be. `3.05 L` means the litres are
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
- **The fill** — `THEN FILL TO` (RaceRoom: `THEN ADD`) is for the stop in the goal, made on that lap,
  so it does not change because the window has opened. With more than one stop
  to go the next is a full tank, and the line under it gives the last one:
  `LAST STOP: 62% ON LAP 70`. Too far out to call the lap count it is tagged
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
extra lap too it is `ENOUGH FOR EXTRA LAP`, in green.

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
has to be covered, by saving a little or with a stop — **but only on the last
lap you can still stop on**. Until then, up to 35%,
the goal stays `NO STOP`, with the fallback under it: `EXTRA LAP: PIT LAP 35`.
The odds settle as the flag comes near, and a stop can still be made then.
The exception is a lap that a little saving would reach: when that costs less
than the stop times its odds, the dash asks for it early, `NO STOP IF YOU SAVE`,
and keeps to it until the odds are as good as gone.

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

## Rain

**Le Mans Ultimate** says how wet the racing line is, and the dash keeps wet and
dry laps apart. When it turns, the plan goes over to the other lap times and
burn: yours if you have driven them, else worked out from the cars that have. On
a drying track the rest of the race is planned dry, so a fill made then is enough
for dry laps. In a race that has been dry for the most part, rain is planned to
last half an hour. A wet track usually gets quicker, so an extra lap is more often
possible there than in the dry. When to change to wet tyres or back is up to you.

**RaceRoom** does not say how wet it is, so nothing changes by itself there.

## The console

`run.bat --console` prints what the plan was worked out from. This is a Le Mans
Ultimate race; for a car planned in litres the same lines are in litres.

```
  FILL TO  71 % VE  (59 L)   (adds 50.9%, arriving on 19.1%)      [EXTRA LAP POSSIBLE]

  Laps to the flag, covered : 9.9   (expected 8.9, fill to  63 % VE  (52 L))
  If it goes one lap longer : 9.9   (fill to  71 % VE  (59 L), +3.0s in the pits)
  Lap count odds            : 8.9 laps 87.9%   9.9 laps 12.1%

  Leader (Hypercar) takes the flag on their lap 35
  Clock left 32:24   leader finishes in 35:05
  You take the flag 30s after them
  One MORE lap if they finish 30s later   |   one FEWER if 202s earlier

  Energy  26.3 % VE  = 21.9 L   use 7.42 %/lap  = 6.2 L/lap
  At the stop 19.1%  (15.9 L)   stop 17s (0.40 s/%VE baseline)
  Your pace 3:52.3 (+/-2.0s)   leader 3:28.0 (+/-0.9s)
  Stop on your 1st crossing   can stay out 2.6 more laps   (last stop)
  Fuel ratio 0.83 measured (api)   full tank 83.0 L
```

The two margins are the heart of it:

- **"one MORE lap if they finish 30s later"** — your cushion. Big number,
  safe.
- **"one FEWER if 202s earlier"** — how close you came to not needing this lap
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

**[docs/Ultimate-Strategy-Dash-Manual.pdf](docs/Ultimate-Strategy-Dash-Manual.pdf)** — 23 pages: installing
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
`%APPDATA%\usd\app.log`.

**A newer version** is offered on the waiting screen when the dash opens:
`DOWNLOAD` lets your browser fetch the zip, `NOT NOW` leaves it until the next
time. Close the dash and copy what is in the zip over the dash's folder; your
settings and what it has learnt are kept elsewhere (`%APPDATA%\usd`). For this
the dash asks GitHub for one small file, once each time it opens, and sends
nothing about you or your races. It is the only time it goes online;
`"check_updates": false` in the settings stops it.

Optionally `build-exe.bat` produces a standalone `dist\UltimateStrategyDash.exe` via
PyInstaller, so Python is not needed to run it afterwards.

### Le Mans Ultimate

Nothing to install: the app reads the game's own REST API on
`http://127.0.0.1:6397`, which is on by default. If that does not report your
energy or fuel, it goes over to shared memory about ten seconds in, by itself.

- **The fill is a level to fill TO**, as the pit menu asks: `THEN FILL TO 85`.
- **%VE for Hypercar and LMGT3, litres for LMP2 and LMP3.** The game gives the fuel
  of those two in steps, 0.29 L on a 75 L tank. The dash works out what is between
  them, so a lap's burn is not a step off.
- **A plan on the grid** from your burn in earlier races at that track in that
  class. Without one there is a built-in burn for 27 combinations of track and
  class, and after that the game's own estimate.
- **The leader's stops** are worked out from their own energy, which the game
  gives for every car. See
  [Does the leader have to stop again?](#does-the-leader-have-to-stop-again)
- **The last fill allows for what your class burns**, for the same reason: the
  others' fuel can be seen.
- **Tyres and repairs** are read from the pit menu at any time.
- **Rain** is in the plan. See [Rain](#rain).
- An obligatory stop, its pit window or a minimum stop time is not read: watch
  those yourself.

**The REST API in detail.** Builds differ on whether VE comes back as a
fraction (`0.62`) or a percentage (`62.0`); the app works out which from the
first reading above 1.0 and then sticks with it, because a raw `1.0` is a full
tank on one build and nearly empty on another. Each car's position on track is
taken from the game's *time into the lap* where it can: what matters is the
time still to run, and that works even if the build reports no track length.
LMU answers 404 at `/`. That is a live server, not a missing one.

**Shared memory, optional.** It needs TheIronWolf's rFactor 2 plugin, the same
one CrewChief uses. It reports litres rather than VE, so the app converts with
your fuel ratio.

- Put `rFactor2SharedMemoryMapPlugin64.dll` in
  `…\steamapps\common\Le Mans Ultimate\Plugins\` (create the folder if needed).
  A known-good copy ships with CrewChief under
  `CrewChiefV4\plugins\rFactor 2\Bin64\Plugins\`, or take it from
  [the plugin's releases](https://github.com/TheIronWolfModding/rF2SharedMemoryMapPlugin).
- Enable it in `…\Le Mans Ultimate\UserData\player\CustomPluginVariables.JSON`:

  ```json
  "rFactor2SharedMemoryMapPlugin64.dll": { " Enabled": 1, "EnableDirectMemoryAccess": 1 }
  ```

Its layout is decided by reading the buffer and seeing which interpretation
makes sense, not by its size: a layout wrong by four bytes yields a track
called "uit de Spa-Francorchamps", which is exactly what that check catches.

### RaceRoom

Nothing to install: the app reads the game's own shared memory, which is always
on. Class names come from the game's `r3e-data.json` in the Steam folder;
without it a class shows as a number.

- **The fill is in litres to ADD**, as the pit menu asks: `THEN ADD 21 L`.
  In the pits it is the level, as that is what you see rising.
- **Enter those litres, not the game's Safe, Normal or Risky.** They are other
  things than `SAFE` and `RISKY` here, and the game does not say what they come
  to. Normal left 2.4 laps of fuel at the flag in one race and 3.5 in another.
- **Litres for most cars.** The tank size comes from the car. A car with
  virtual energy is planned in that.
- **On the race's setup screen it says `START WITH 33 L`**: the whole race and
  any likely extra lap, or a full tank when the race takes more. Starting heavier
  beats refuelling. It uses your burn, your lap time and the leader's from
  earlier races at that track in that class. Before your first race there, four
  laps of practice give it, against a leader from your pace to 10% faster. Under
  it: whether what is in the tank now is enough.
- **A plan on the grid** once you have raced there in that class. RaceRoom
  gives no lap times before the first lap, so yours and the leader's from
  earlier races stand in until the second lap is done.
- **An obligatory stop** is planned inside the game's pit window, also when the
  tank would do the whole race: `OBLIGATORY STOP IN`. The pit lap is the last one
  that both the tank and the window allow, with 30 s to spare before it closes.
  Green on the timeline is where the stop counts and the fuel allows it. Before
  that the litres say `STOP NOW IS TOO EARLY`. When the fuel runs out before the
  window opens you are warned, but the extra stop that takes is not planned.
- **That stop has to change two tyres**, or four when the game asks for four. A
  yellow `SET 2 TYRES` stands beside the fill until they are marked in the pit
  menu, then a green `2 TYRES SET`. It is red, and so is the whole tyre tile, on
  the lap to pit and when you have asked for the pits without them. The menu can
  only be read once you have asked for the pits. The stop is done when the game
  says so, or when enough tyres were changed inside the window.
- **`CHANGE 2 TYRES`, `NO FUEL TO ADD`** when the tank already does the race, an
  unlikely extra lap included. Fuel goes in first and the tyres after, so a
  litre of reserve costs time.
- **A minimum stop time** (`Min. Pit Stop Duration`) is read from the game and in
  the plan, for you and for the others. It counts from entering the pit lane to
  leaving it, and the crew lets you go before it is over: waiting is up to you. In the
  pits the dash counts down: `PIT EXIT OPENS IN 12 s`, then a green `LEAVE NOW`. Be at
  the end of the pit lane when it gets there. Litres the crew has time for while you wait anyway
  are free, so then an unlikely extra lap is fuelled for as well.
- **The leader's stops** are worked out from your own tank, as the game does not
  give other cars' fuel. See
  [Does the leader have to stop again?](#does-the-leader-have-to-stop-again)
- **Races against the clock only**, "time + 1 lap" included. A race over a number
  of laps is not planned: the dash says so.
- Rain and the time a repair takes are not given by the game. When to come in
  for either is up to you.

Your burn, the lane times and the tyre times are learned per track and class,
for each game apart.

### Check your setup before you need it

```bat
discover.bat
```

Run that with your game in a race session, on track. It writes `discover.txt`,
with a part for each game: whether the game can be read, whether the layout is
the one the app was built for, and what it says about the track, the clock, your
fuel and the cars. **If anything is wrong, that file says so.** The app refuses
to show a fuel number it cannot stand behind rather than guessing, so a failed
check means "fix this", not "it silently lied". The game you are not running
reads as not available; that is as it should be.

For Le Mans Ultimate it also prints the pit menu pages in full, after a list of
every field in them that mentions repairs or damage, and saves a timestamped
copy (`dump\pitmenu-<date>-<time>.json`).

`source` in the config pins one source: `rest` or `sharedmem` (Le Mans
Ultimate) or `r3e` (RaceRoom). A source you choose yourself is never swapped
out from under you.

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

Written to `%APPDATA%\usd\config.json`. Create it with defaults:

```bat
run.bat --write-config
```

| Setting | Meaning |
| --- | --- |
| `source` | `auto` (whichever game runs), `rest` or `sharedmem` (Le Mans Ultimate), `r3e` (RaceRoom) or `sim` |
| `reserve_energy` | %VE a fill at a stop leaves aboard at the flag. Default 1.0. It does not count for calling a stop once the tank aboard reaches the flag: using it up is no alarm |
| `reserve_litres` | The same, in litres, for a car planned in litres. Default 1.0 |
| `refuel_litres_per_second` | Litres a second while fuelling, for a car planned in litres. Default `null`: 2.0, and what was measured for an LMP2 in Le Mans Ultimate; your stops refine it (RaceRoom's crew does about 4.4) |
| `refuel_seconds_per_percent` | Seconds to take on 1% VE. Default 0.40; your stops refine it |
| `refuel_overhead` | Fixed crew seconds on any stop that takes energy. `null` (default): 0.5 in Le Mans Ultimate, 3 in RaceRoom |
| `pit_lane_energy` | %VE used crawling through the lane |
| `pit_lane_litres` | The same, in litres, for a car planned in litres. Default 0.3 |
| `pit_lane_loss` | Seconds in the lane, service excluded — the **fallback** for tracks the app does not know (see below) |
| `pit_lane_lengths` | Lane lengths in metres for tracks the table lacks, keyed by any fragment of the name: `{"Circuit of the Americas": 500}` |
| `other_service_time` | Driver change or any other service on every stop; added after the fuelling. Default 0 |
| `tyre_change_time` | How long the tyre change itself takes, added after the fuelling when the pit menu has them, until one of your own tyre changes has been measured, this race or an earlier one. Default 13 (four tyres, as timed in the game). Replaces `tyre_service_time`, which is ignored |
| `tyre_change_time_two` | How long changing one or two tyres takes, when the pit menu asks for that. Default 5. In RaceRoom it is 15, measured there |
| `fuel_save_max_laps` | The most saving ever asked for, as LMU's own Save Target: laps on what a tank normally lasts. Default 3.0 |
| `save_target_volume` | How loud the sound is when the Save Target changes, 0 to 1. Default 0.6; 0 is off |
| `fuel_save_cost` | Lap time saving fuel costs: seconds a lap per 1% less burn. Decides which strategy is called fastest. `null` (default): 0.1% of your lap time, as measured in Le Mans Ultimate |
| `pit_exit_fraction` | Where you rejoin, as a fraction of a lap |
| `pit_loss_uncertainty` | One sigma on any stop's lane time, seconds, fed into the odds. Default 5.0; 0 trusts the figure exactly |
| `leader_stops` | The leader's remaining stops. `null` (default) works it out, see [Does the leader have to stop again?](#does-the-leader-have-to-stop-again); a number forces it. `l` sets it live |
| `leader_pit_loss` | The leader's whole stop, seconds. `null` (default) works it out from the fuel they still need |
| `check_updates` | Look on GitHub for a newer version when the dash opens, and offer it on the waiting screen. Default `true` |
| `log_races` / `log_dir` | Write a per-session log of what every plan was built from (default on, `%APPDATA%\usd\logs`) |
| `learned_file` | Where measured lane and tyre times are kept between races. Default `learned.json` beside the config; written only while `log_races` is on. `race.json` beside it lets a dash restarted in mid-race go on where it was |
| `confidence` | Extra caution beyond the extra lap, e.g. covering a chance of two. Cannot reduce the count |
| `split_threshold` | Up to this extra-lap chance, SAFE and RISKY loads are shown together, and no stop is planned only for that lap. Default 0.05 |
| `tank_capacity` | Litres, for any car. A last resort: it cannot know which class it is being asked about, and the app says so on screen when it uses it |
| `tank_capacities` | Litres per car class, e.g. `{"LMP2 Pro": 70.0}`. Keys match any fragment of the reported class name, longest first. Usually empty: see [How big the tank is](#how-big-the-tank-is). A tank the game itself reports beats it |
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
`%APPDATA%\usd\config.json` (no file there yet? `{"screen": "smallest"}` is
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

The layout is drawn for that shape: the goal and the fill side by side, the
timeline and the four tiles under them, the margin bar along the bottom. It is one layout at one set of proportions — type, gaps and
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
the circuit.

**In Le Mans Ultimate it is measured** for 20 layouts, from the stops of human
GT3 drivers in 699 of the game's result files: 30 s at Le Mans, 21 at Spa, 49 on
Spa's endurance layout. A Hypercar loses about 2 s more and an LMP2 about 4.5,
which counts for your own car and for the others. Four of the layouts rest on a single race.

Elsewhere, and in RaceRoom, `usd/tracks.py` has the lane's length for Sebring,
Spa, Le Mans, Imola, Sao Paulo, Fuji, Bahrain and Portimao, at a 60 km/h limit
plus 6.6 s to slow and 8.8 s to accelerate. The title bar shows the figure in
force (`PITLANE 20s`) and the console where it came from.

**Your own stops beat the table.** Each stop is timed from the line before
it to the line after it, against the same laps at your pace, less the time
standing still: what is left is the lane, as you drive it. The figure is
remembered per track between races (`learned.json`, next to the config), and
from your first stop at a track it is the one in force — `PITLANE 29s` on
screen, `29s measured x2` in the console. It works whichever side of the box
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

The table of lengths gives the time *spent* in the lane; what goes into the plan is the
time **lost**, which is a few seconds less because the lane replaces a stretch
of circuit you would have driven anyway — about 7s of the 36 at Spa. The
difference matters in the direction that hurts: charging the full figure puts
every crossing after a stop later than it really falls, so the flag arrives
before one of them and a lap you still owe goes missing.

### The refuel rate

In virtual energy the community figure is **about 0.4 seconds per 1% of VE**: a
full fill is roughly 40 seconds, and every 10% you leave out saves about 4.
In litres the app starts from 2 litres a second, but an LMP2 in Le Mans Ultimate
fills slower: 0.47 seconds per 1% of its tank, from 918 stops in the game's result
files, so about 47 seconds for a full one. These are only a start.

The rate moves with the game, the class and BoP. So the
app watches the level rise while you are stationary — ignoring the seconds spent
idling before the hose goes in and waiting on tyres afterwards — and folds each
stop it sees into the figure. One stop is a single noisy sample, so it is
averaged against the baseline rather than replacing it; the measurements take
over as they accumulate. The display tells you which you are looking at
(`0.40 s/% base` against `0.40 s/% x3`).

Only a real stop counts. The garage handing the car back full reads as
fuelling too — 12% to 100% between two frames once, which as a "rate"
was seven times a real crew's and had the next race's stops planned at 13 s
when they took 50. A visit with a jump no hose can make (more than three
times the baseline rate) is thrown out whole, and so is one timed across a
session restart.

`refuel_overhead` is separate: the fixed crew seconds for placing the car and
the nozzle, charged once on any stop that takes energy.

### Tyres

In both games the crew refuels first and changes the tyres after, so a tyre stop
lasts the fuelling **plus** the tyre change, one after the other:

| | Le Mans Ultimate | RaceRoom |
|---|---|---|
| four tyres | about 13 s | not timed yet: 13 s is assumed, or what your own stops gave, but never less than for two |
| two tyres | about 5 s | about 15 s |

**New tyres are cold**, and in Le Mans Ultimate that is counted too: 5 s for four,
3.3 s in a Hypercar, half for one or two. Two thirds of it goes on the out-lap,
the rest on the two laps after it (2,005 stops with new tyres against 2,907
without). The tile and the countdown in the box show the crew's time only. In
RaceRoom it is not measured, so not counted.

**Whether tyres are changed is read from the game's pit menu** — the MFD
settings, as the crew will carry them out — every few seconds, and every two
while you are in the pits. RaceRoom's menu can only be read once you have asked for
the pits. Set tyres in the pit menu as you normally would and
the third tile follows: **`+13s` `4 TYRES`** (`+5s` `2 TYRES` when
only two) or **`NO` `TYRE CHANGE`**. The menu is only ever
read, never changed. When it cannot be read — the shared memory source alone,
or a game build that names its rows differently — the tile says
`TYRES > NOT READ` and no tyres are planned: a stop planned too short only
ever makes the app ask for more fuel, never less.

**Whether four new tyres pay off** at the next stop is in the same tile, in Le Mans
Ultimate, once you have driven three laps:

| The tile | What it means |
|---|---|
| `NO` `NEW TYRES NEEDED` | Leave them on: a change would not win its time back |
| `+13s` `4 TYRES NOT WORTH IT` (yellow) | The pit menu changes them, but that costs more than it wins. Take them off the menu |
| `SET 4` `NEW TYRES LIKELY PAY OFF` (yellow) | The pit menu leaves them on. Four new ones probably win back more than they cost |
| `+13s` `4 TYRES LIKELY PAY OFF` | The pit menu changes them, and that is probably right |
| `NO` `TYRE CHANGE` or `+13s` `4 TYRES` | Too close to say, or not known |

It goes by how worn your tyres are, how fast they go, the laps and stops still to
come and what a change costs: the 13 s, and 5 s for cold tyres. What worn tyres cost a lap
was measured in 181 stored races: about 0.3 to 0.5 s once a fifth to a half of the
tread is gone. So in a race of 45 minutes the answer is always to leave them on;
with about an hour and a half to go it can be worth it. At 2,113 last stops where the
dash would have said leave them on, the drivers who changed lost 12 to 15 s by it.

It only looks at time. It says nothing for a set that would be worn out (75% gone)
before the stop after, when one tyre is much more worn than the rest, in the wet and
after it until other tyres are on, with one or two tyres in the menu, in RaceRoom, and
in classes other than Hypercar, LMP2 and GT3, where it was not measured.

- The stop is then charged the fuelling plus the tyre change: for one or two
  tyres `tyre_change_time_two` (5 s; 15 s in RaceRoom), and for three or four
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

**Damage repairs (Le Mans Ultimate).** RaceRoom does not say how long a repair
takes, so there the tile reads `DAMAGE > NOT READ` and no time is planned for
it. In Le Mans Ultimate the fourth tile says what the next stop will do about
damage, in yellow when there is any:

| Tile | Means |
| --- | --- |
| `+30s` `REPAIR IF 1.2s A LAP SLOWER` | The repair adds 30 s to the stop, which is in the plan. It wins that back only if the damage makes you more than 1.2 s a lap slower. Lose less and leaving the damage is faster |
| `+30s` `REPAIR NOT WORTH IT` | Measured on your own laps: the damage costs you less than that, so leaving it is faster. Set the damage to Do Not Repair in the pit menu |
| `+30s` `REPAIR LIKELY PAYS OFF` | Measured the same way: the damage costs you more than that |
| `NO` `REPAIR > LIKELY PAYS OFF` | The same, with the pit menu set to leave the damage |
| `+30s` `REPAIR NO LONGER PAYS` | No whole lap is left after the stop to win the time back on |
| `+113s` `REPAIR ALL`, `+30s` `REPAIR BODY` | The same without that figure: in the pits, in practice, and while there is no plan |
| `NO` `REPAIR > CAR DAMAGED` | The car is damaged and the menu says do not repair; nothing is charged |
| `+30s` `REPAIR` | The pit menu cannot be read; the game's repair time is in the plan |
| `?` `REPAIR ALL > TIME UNKNOWN` | A repair is set but the game has not said how long it takes; nothing is charged |
| `NO` `DAMAGE` | Nothing to repair |
| `--` `DAMAGE > NOT READ` | The game does not say |

The seconds are the game's own estimate for the damage on the car, read
every two seconds. They are charged once, at the next stop, on top of fuel
and tyres. The crew can take up to about 5 s longer: the game adds a random
delay it does not announce. A long repair can take a lap off your race, so
the likely count drops; SAFE still covers the lap you would owe if you call the repair
off, when the tank has room for it. A repair does not make a stop: with none
planned, the laps and the saving are worked out as without the damage, and the line
at the top says what coming in for the repair would cost. **Is a repair worth it?** First the tile says how much slower the damage has to make you.
That is the repair's seconds over the laps left after the
first lap you can make your stop on (30 s over 25 laps is 1.2 s a lap), so it goes up as you wait; with no stop planned the time in the
lane counts too. It looks at lap time only: a car that is hard to
keep on the road is another reason to repair.

After three clean laps the app compares your lap times with those from before the hit and says
which side you are on, if that is clear; otherwise the figure stays. In 2,235 hits in stored
races `NOT WORTH IT` was right 97 times in 100. `LIKELY PAYS OFF` was right two times
in three and won about 30 s on average. It is only said of a repair of up to a minute at a stop you
make anyway. Neither is said with fewer than three clean laps before the hit, after a pit stop, when
the track turns wet or dry, and the second not while you are saving fuel.

In stored Le Mans Ultimate races a contact of medium force cost about 0.2 s a lap, a hard one 0.5 and
a very hard one 1.2, for those who drove on. The game books a repair by itself after any
damage, so turn it off in the pit menu if you do not want it.
`practice.bat --damage 30` rehearses it with 30 s of damage.

The time a tyre change **takes** is remembered per class, in
`learned.json`: the next race starts from your own crew's figure
instead of the config's.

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

## Rehearse it

```bat
run.bat --source sim
```

The window is marked **PRACTICE** in red while it runs, and nothing
about a practice session is written back to your config - `run.bat` afterwards
reads the game as usual. Quitting saves only the window position and the
settings you change in the window; anything you have not set yourself stays
out of the file, so an improved default reaches you on the next update.

Runs a simulated six-hour multi-class race at Le Mans at 120x, joining with about half an hour left
and roughly five laps of energy in the car, so you can see the last-stop call
play out without waiting for a real race. The simulated cars run on virtual
energy, as in Le Mans Ultimate; there is no RaceRoom race to rehearse, but the
calls on the screen are the same. `run.bat --console --source sim` prints the same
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
3. **Fuel.** Laps from pit exit to the flag, times your measured burn per
   lap, in %VE or litres, plus reserve, minus what is still aboard when you reach the pumps.
   The fill itself is worked out from the hardest five laps in a row you have
   driven in this race, plus 4%: you may push after the stop. In Le Mans
   Ultimate, where the others' fuel can be seen, it is what the thirstiest
   tenth of your class burns if that is more. On a wet track
   SAFE also holds the laps it takes if the line starts to dry.
   For a car with virtual energy, litres are that figure times the fuel ratio.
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
  means it had to estimate, and the plan may hold a lap too many. RaceRoom gives
  the race clock itself.
- **The race clock is verified against wall time.** The reported time
  remaining has to count down at one second per second. If it is frozen, in
  the wrong units, counting up, or reads as the full race with laps already
  completed, the app refuses to plan and says why, rather than show a number
  that is confidently wrong. A clock that was running and stopped is a
  pause, and reads `GAME PAUSED`.
- **Old numbers are not left standing.** If the game does not answer for 10
  seconds the overlay goes back to `WAITING`.
- **Lap times are timed independently.** As well as reading the game's lap
  time, the app times each lap itself from the session clock at your crossings.
  The game's figure is used while the two agree (it is the more precise); if
  they disagree by more than 5%, the game's is the suspect and the timed
  value wins, with a warning.

## What the odds are odds on

The extra-lap chance is a Monte Carlo over everything that can move the
leader's flag relative to your crossing. Lap-time scatter is the small part —
a few seconds either way over the laps left. Three things move it by far more,
and they are sampled too:

- **Every stop's lane time**, yours and the leader's, is drawn around its
  figure with `pit_loss_uncertainty` (5 s). A table entry is not a
  measurement, and a stop ten seconds quicker than planned moves your
  crossing ten seconds.
- **The pace itself**, yours and the leader's. A whole stint can be a bit slower
  or quicker than the laps before it, and that does not average out: in 223 dry
  LMU races the laps still to come strayed by the same share, mostly -0.4 to
  +1.1%, whether there were 3 or 48 of them.
- **The leader's stop count**, when it is still in doubt — see below.

## Does the leader have to stop again?

This decides a whole lap of yours, so it is worked out from the best each game
offers.

**Le Mans Ultimate** gives the energy of every car. The app keeps a history for
**the five cars at the front** — the flag is shown when whoever is P1 *at the
end* comes round, which need not be whoever leads now — and works the leader's
burn out over their **last five laps**. Their tank against the cost of the run to
the flag gives the answer, with a margin in laps attached:

```
stops 0 after 8 energy (+2.4 laps)   they get there on this tank, comfortably
stops 1 after 2 energy (-9.5 laps)   they cannot; one more stop
stops 1? after 1 energy (-1.4 laps)  a little short: they may save their way there
```

"after N" is how many stops the game says they have already made, so it is right
even if you started the overlay mid-race. A leader who is a little short usually
saves fuel instead of stopping, so the third case goes by what the front five did in
700 race files: with 2% of their burn to save nearly nine in ten never stopped, with
9% half of them, over 15% practically none. Read through shared memory it uses each car's fuel against its own tank
instead. If a build stops giving either, the console says `leader energy not
reported` and it goes by their stint length, which needs two of their stops, and
a coin flip until then.

**RaceRoom** does not give other cars' fuel, so it is reasoned from yours:

- When a tank does the whole race for a car like yours (same class, 85% of a tank
  at most), the leader is taken not to stop, with a 5% chance that they do.
- **An obligatory stop they have yet to make** is counted as certain. The flag
  goes to whoever leads once everyone has made theirs: the first three on the
  road that have stopped and the first three that have not are compared.
- Otherwise the odds count one more stop as a coin flip.

`l` still overrides everything if you can see the answer with your own eyes.

**How long their stop takes** is worked out too: the pit lane, the fuel they
still need plus two laps spare at the refuelling rate, and tyres as an even
chance, since nobody can see those. For an obligatory stop it is the pit lane, the
tyres it asks for and the minimum stop time.
`leader_pit_loss` in the config fixes the whole stop instead.

**Who leads when the flag falls** may not be who leads now. In Le Mans Ultimate each of the five
cars at the front with a measured burn is run to the end of the clock with the
stops it still owes, and so are you; the flag is for whoever is ahead by then.
The console says `Lead at the flag: ...` when that is somebody else. If the
leader's own energy is not known the app assumes they keep the lead.

## The report after a race

Double-click **`report.bat`** (or `python -m usd report`) after a race. It makes one page from
the race log and opens it in your browser:

- **Worth a look**: what went wrong or came close. A call taken back, a stop dearer than planned, less
  filled than asked for, a warning that was up for minutes in a race that came out fine.
- **Stops**: what each cost against your usual lap, beside what the dash had planned.
- **Fuel or VE**: use per lap against your normal, and what was left at the flag.
- **The lap count**: from which lap on it was right for good.
- **What the dash asked for**, what **damage** cost you a lap, every **lap**, and the **warnings** shown.

It takes the last race in the newest log; `python -m usd report --log FILE` takes another. The
page (`report-....html`) is kept beside the log, on your PC only, and names no other driver.
Practice is left out, as is a race of fewer than two laps. What the log does not hold is not
guessed: without the flag in it, there is no fuel left at the flag.

## The race log

Every session writes `%APPDATA%\usd\logs\usd-<source>-<date>.jsonl`:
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
with it: **NEED TO FINISH** and what the rest of the race costs, in litres or in
%VE with the litres beside it, and under it for how many laps that is. The figure is for
the likely lap count; while an extra lap has a chance of 1% or more, a second one beside
it says what that would need: `IF 23.7 LAPS`.

The last laps are run on an expired clock — a timed race ends on the leader's
next crossing *after* the clock reaches zero — and the overlay keeps planning
right through it. It says `race clock has run out - the flag falls on the
leader's next crossing` on the top line while it does.

## Limits worth knowing

In both games:

- A race over a number of laps is not planned.
- If the leader retires or is passed, the app follows whoever is P1 now.
- It does not touch the game: it reads and does arithmetic. Setting the fuel in
  the pit menu is still yours to do.
- It does not know what damage costs you a lap, or about penalties and safety
  cars.
- The pit lane time comes from your own stops once you have made one at a track.
  Before that it is what other drivers lost there (Le Mans Ultimate, 20 layouts),
  worked out from the lane's length, or a general figure on a track the app does
  not know.

In Le Mans Ultimate:

- An obligatory stop is not read, nor its window or minimum time.
- An LMP2 leader can report `0.0` energy for a whole race. That is read as "not
  reported", not as a car about to run dry.
- Litres are only as right as the fuel ratio, which moves with your driving. The
  %VE figures do not depend on it at all.
- The repair time is the game's own estimate. Not known: whether it changes when
  the menu goes from repair all to repair body.
- Two of the three tank sizes in [the table](#how-big-the-tank-is) are believed,
  not measured.

In RaceRoom:

- The others' fuel is not given, so the leader's stops are reasoned and the last
  fill goes by your own burn only.
- It has been through five races with a stop, all in one class. Two tyres are
  timed, four are not.
- An extra stop needed before the pit window opens is warned about, not planned.
- Rain and repairs are not in the plan.

## Tests

```bat
run.bat selftest
```

Over 1,000 tests: the race-end maths with both knife-edge cases, the strategy,
what is learnt from your stops, the advice on the screen, and how each game is
read.

## Seeing what is actually in force

```bat
config.bat
```

Prints the config file's location, the settings in force, and anything it had
to ignore. The dash says that too, on the line at the top when nothing about the
race needs that line: a typing mistake in the file (with its line number; the
settings that can still be read are used), a misspelt setting, or a figure that
cannot be right, such as a negative reserve. Such a setting keeps its default. `"source": "sim"` in a config file is always ignored: practice mode
runs only from the command line, so a stale entry cannot quietly replay a
simulation when you meant to read the game.

## Licence

[MIT](LICENSE): use it, change it and share it, as long as the notice stays with it.
