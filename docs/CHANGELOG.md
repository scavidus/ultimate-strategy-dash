# Ultimate Strategy Dash — changelog

Versions follow `MAJOR.MINOR.PATCH`: a **major** version changes what you see
or how you use it (a redesign, a removed key or view), a **minor** one adds
something, and a **patch** fixes something. The version in use is shown by
`run.bat --version`, in the window title, at the top of the console and on
every line of the race log.

Versions before 3.0.0 were numbered afterwards, from the commit history
(each is tagged in git, e.g. `v2.4.0`). The app itself reported `1.0.0`
throughout that time.

## 8.27.0 — 2026-12-31

- New: when the dash opens it looks on GitHub for a newer version. If there is one, the
  waiting screen says so, with DOWNLOAD and NOT NOW. DOWNLOAD lets your browser fetch the
  zip; nothing is replaced by itself. It never shows over a race, START WITH or the finish
  screen, and without internet you notice nothing. `"check_updates": false` in the settings
  switches it off.

## 8.26.3 — 2026-12-31

- Fixed: a leader who ran down to 0% on the way to the pits was taken for one that need not
  stop again, until the refuelling began. The odds on the number of laps swung by it (at
  Le Mans for half a minute), and in a close race a lap could have gone missing from the plan.

## 8.26.2 — 2026-12-30

- Fixed: after changing from an LMP2 to a GT3 with the dash running, the fuel could read 0 L
  for up to two minutes. The new car's fuel is now read at once.
- Fixed: Le Mans without the chicanes (Mulsanne) was planned with a pit lane of 41 s, worked
  out from its length. It now has the time measured for Le Mans: 30 s for a GT3, 34 s for an
  LMP2, until you have made a stop there yourself.

## 8.26.1 — 2026-12-30

- Fixed: a trip to the garage in practice could be timed as a pit stop. At Le Mans that made
  the pit lane 21 s instead of 42, and the race was planned with it. A stop you drive to
  yourself in practice is still measured, as in a race.

## 8.26.0 — 2026-12-30

- **The laps of each stint are on the timeline**, beside PUSH, HOLD or SAVE: what is left of
  this stint, to a tenth (PUSH 7.6), and all of the next one (PUSH 11).
- **SAVE TARGET says NONE** instead of +0, as the car's own fuel page does.
- The fill for the last stop has its unit: LAST STOP: 34 L ON LAP 22, or 62% for a car on
  virtual energy.
- Fixed: SAVE could stand at the second stint on the grid while the plan asked for no
  saving. It came from the garage, where the tank had read empty after practice, and it
  stayed until the race had run for a minute.

## 8.25.0 — 2026-12-27

- **The tyre tile says whether new tyres pay off** (Le Mans Ultimate). NO NEW TYRES
  NEEDED: leave them on. 4 TYRES NOT WORTH IT, in yellow: take them off the pit menu.
  SET 4, NEW TYRES LIKELY PAY OFF, in yellow: put them on it. When it is too close to
  say, the tile is as it was.
- It goes by how worn your tyres are, how fast they go, and the laps and stops still to
  come. What worn tyres cost a lap was measured in 181 stored races. In a race of 45
  minutes a change does not pay; with about an hour and a half to go it can.
- It says nothing in the wet, when one tyre is much more worn than the rest, in
  RaceRoom, or in classes other than Hypercar, LMP2 and GT3.
- The race log now also has how worn your tyres are.

## 8.24.0 — 2026-12-27

- **A report after the race.** Double-click `report.bat` for one page about your last race: what
  each stop cost beside what the dash planned, what was left at the flag, from which lap on
  the lap count was right, what was asked of you, and what damage cost you a lap. On top is what is worth a
  look, such as a call taken back or less filled than asked for. It is made from the race
  log, so earlier races can be looked at too (`--log`). Lap times in it were within 0.22 s of
  the game's own result file in the race checked.
- **The screen after the flag shows how the race went**, under your place: fuel or VE left, what
  your stops cost and what was planned, your use a lap against your normal, and since which lap
  the lap count was right. One yellow line over it names what is most worth knowing.

## 8.23.0 — 2026-12-27

- **The damage tile says when a repair is worth it**: `+30s` `REPAIR IF 1.2s A LAP SLOWER`.
  The repair takes 30 s, and wins that back only if the damage makes you more than 1.2 s a
  lap slower. With no stop planned the time in the lane counts too. Le Mans Ultimate books a repair
  by itself after any damage, and in 853 stored race files most hits cost less than a repair.
  **After three clean laps it says which side you are on**, from your own lap times before and
  since the hit: `REPAIR NOT WORTH IT` or `REPAIR LIKELY PAYS OFF`. When it is too close to
  tell, the figure stays. Tried on 2,235 hits in stored races: the first was right 97 times in 100,
  the second two in three, so that one is only said of a repair of up to a minute at a
  stop you make anyway.
  Near the end it reads `REPAIR NO LONGER PAYS`. Which repair is set (all or body) is no
  longer in the tile while this is. The plan itself is unchanged.

## 8.22.1 — 2026-12-27

From a full review of everything:

- **Change car or track with the dash left on, and it starts afresh.** After a GT3 it
  planned an LMP2 in %VE on the GT3's burn, and asked for a fill of 5 where 41 L was
  needed. The same car at the same track keeps what it learnt, and one wrong reading
  changes nothing.
- **A leader who retires or is disqualified is not the chequered flag.** In the last five
  minutes of a race it was taken for one, so the dash counted your next crossing as the
  finish. It now follows whoever leads after that.
- **A mistake in the settings file no longer throws all settings away without a word.** The
  dash names the line and uses what it can still read. It also names a misspelt setting,
  and refuses a figure that cannot be right: a reserve of -5 made every fill too small.
  Files saved by Notepad or PowerShell are read, whatever way they are encoded.
- **The console of an LMP2 or another car planned in litres is in litres.** It said
  67 % VE (50 L) where 67 L was meant. The dash itself was right.
- **A lap time that cannot be one, such as 0.001 s, is ignored.** The dash could hang on it.
- `run.bat` finds a Python that works: not the Windows Store's stand-in, nor one older
  than 3.10, and says so when there is none.

## 8.22.0 — 2026-12-27

- **A sound when the Save Target changes**: two rising tones when it goes up (save more),
  two falling ones when it goes down. The new step has to stand for 2 seconds, so one that
  blinks is not heard. In replays of three races it played once in each.
  `save_target_volume` sets how loud (0 to 1, default 0.6; 0 is off).

## 8.21.4 — 2026-12-27

- **Damage waiting to be repaired no longer changes a plan without a stop.** With a repair
  booked the dash did not go by the odds for the lap count, and did not save early for a
  lap that may come. In a race of 31 laps with 25 s of damage from the first lap it
  counted 30 on lap 2. Both work as without damage now. In 168 simulated races on about
  one tank, with 25 s of damage, 57 had a stop where it was 61; none ran dry before or after.

## 8.21.3 — 2026-12-27

- **A little saving instead of a stop in the last three laps.** The dash asks for a save
  only when it has been best for a minute, and near the flag there is no minute: it said
  `PIT THIS LAP` where 1 to 5% less burn would do. It says `NO STOP IF YOU SAVE` at once
  now, with the burn to stay under. If you do not save enough it is `PIT THIS LAP`, up to the last
  time you can come in. In 455 made-up finishes on a nearly empty tank the stops that were not needed, with
  over 0.35 L left, went from 18 to 2; all 189 that were needed are still called.

## 8.21.2 — 2026-12-26

- **The lap in the big panel says which lap it is**: `PIT LAP 15` with a stop to come,
  `FINISH LAP 31` without one. It was `LAP 31` for both, and with no stop planned that
  read as a lap to pit on.
- **No figure for an extra lap under 1%.** With no stop left the box top right gave the
  fuel for one lap more at a chance of 0.07%. It shows from 1% now, as does the fuel
  left after that lap (`IF EXTRA LAP`). The words at the bottom still name any chance.
- **The burn warning is for a tank that does not make it.** On the last stint it kept
  1 L in hand, and was red for 68% of a race finished with 0.6 L left. It comes on now
  when less than 0.3 L or 0.3% VE would be left. Where the game gives fuel in steps it
  looks at your last six laps, as three swing with the steps. The burn to aim for and the
  fills keep the full 1 L or 1% VE.
- **No stop for one step of the fuel reading.** Two laps from the end `PIT THIS LAP`
  stood there for 27 seconds. A tank that still makes the flag, but with under 0.3 L left,
  has to stay that short for a minute, or until 70% of the lap before the last. A tank
  that does not make the flag is a stop at once, as it was.
- **No stop is called on the last lap.** It cannot help any more.

## 8.21.1 — 2026-12-26

- **The finish lap goes by the odds, also with no stop to come.** The dash could show a
  lap more than its own odds: 32 where 31 was 72% likely. It went by the timing alone, and
  a second either way moved it a lap. In a replay SAVE TARGET went from +3 to +2 and back
  five times in half a minute with it. The extra lap is still saved for as before.
- **A lap saved for is not dropped once the tank just reaches it.** That is the saving
  at work, and no reason to stop.

## 8.21.0 — 2026-12-26

- **Le Mans Ultimate: the Save Target to set is always on the screen**, as SAVE TARGET in
  a box of its own in the big panel, in one column with the burn and the lap number. +0 means that the page gets there without one. It came and went with the call
  to save, and was gone for most of a race. The laps the fuel page should show with it
  stand beside it, +3 31.1 LAPS, counting down as there.
  If the page shows fewer, go by the laps.
- **It no longer asks for the wrong step after lap one.** SET +1 showed where +3 was
  right: from then on the game's own burn figure is the average of your laps, and the
  dash counted with that. On the grid of a race started again it is that average too,
  and the fuel page does not count with it. The dash now counts as the page does: 29 laps
  on 75.0 L, 28 on 74.7 L.
- **No stop that comes and goes in the first two laps.** A race planned without a stop
  said PIT IN during lap two, off the opening lap alone, and once more for a minute after
  the first full lap, with another Save Target each time. Your lap time from the grid
  now stands until you have driven a full lap, and the plan stands while it is judged.
  A save under way is then kept while it wins at all, not only by 8 seconds.
- **No SET +0 where the fuel page would leave you short.** With 11 laps to go and enough
  saved for them, the dash dropped from +2 to +0. On the page +0 still ended two laps
  before the flag. The step now stays for as long as the page needs it.
- **The dash can be restarted in mid-race.** It then said PIT IN and SET +0 in a race
  that was being saved home without a stop. It now goes on where it was: the save, the
  Save Target and your normal burn. That is kept in `race.json`, next to `learned.json`,
  and used only for the same race.

## 8.20.1 — 2026-12-26

- **The Save Target is counted as the game does before your first lap.** On the grid
  of an LMP2 race the dash said SET +4 where the fuel page needed +3. The game then
  counts with its own expected burn, and the dash did with a hard lap's.
- **A step once shown is not taken back over a few per cent.** SET +3 became +2 half a
  minute later, as the chance of an extra lap went from 44 to 34%. Saving for that lap
  now stands until the chance is under 25%.

## 8.20.0 — 2026-12-26

- **A race that saving can finish without a stop is planned that way from the grid.** A
  51-minute LMP2 race was won from 16th without a stop, while the dash had planned
  one at the start. It waited for a full lap before it asked for any saving, and it
  measured the saving from a normal burn that was too high: 2.65 L, which came from the
  coarse fuel reading of before 8.18.3. Now it asks from the start, and judges it again
  once there is a full lap. Replayed, that race never plans a stop, and says SET +3 from
  lap 2 to the flag.
- **SET +1 to +4 now also shows while you are saving already.** It only showed when the
  dash had called for the save itself, so it was hardly ever there.
- **The dash saves for a possible extra lap only when that is worth it.** It counted from
  what you burn, so who had saved a little more than needed was asked for yet another
  lap. It counts from what the likely finish lets you burn. While it does save for that
  lap, the screen turns red only when the likely finish itself is in danger.
- **The 1 L left at the flag is a real litre in an LMP2.** Its fuel comes in steps of
  0.29 L and reads up to a step too high; the dash now works out the level between the
  steps.
- **Coming in when no stop is planned, you get a safe fill too.** The dash then showed no
  more than what was aboard. In one of the replayed races that was 0.14 L less than the
  last two laps took. Now it is a fill for driving on without saving.
- **The warning that your burn is too high comes when you would finish with less than
  1 L or 1% VE**, no longer when you would hardly finish at all.
- **NEED TO FINISH says for how many laps**: 22.7 LAPS under the litres, and IF 23.7
  LAPS under those for an extra lap.
- EXTRA LAP COVERED is now **ENOUGH FOR EXTRA LAP**.
- On lap two the advice no longer switches back and forth between your burn of
  earlier races and the game's estimate.
- What your class burns, which the last fill allows for, is no longer spoiled by a
  misread first lap: 3.18 L a lap stood there all race for cars that burned 2.6.

## 8.19.0 — 2026-12-26

- **Le Mans Ultimate: when you have to save, the dash says what to set as Save Target
  on the fuel page.** Under the goal: SET +1 - STAY UNDER 2.39 L. It is the lowest step
  that reaches the lap you need, so that you can use the car's own fuel-saving lights.
  The game's step takes you to that lap with an empty tank; the dash's figure keeps 1 L
  or 1% in hand. So stay a little on the saving side of the lights, and check the usage
  on the fuel page against the dash. When the next step asks for hardly any more, that
  one is shown: then the lights keep the reserve for you. No step is shown when none
  gets you there, or when a car with virtual energy runs out of fuel first.
- **1 L or 1% VE left at the flag, everywhere.** The fills and the saves did that
  already. Now also the burn shown on a last stint without a save, which went down to
  0.3, and the burn to aim for in an LMP2, which left 0.75 L. A car with virtual energy
  that runs out of fuel first keeps a full litre too. A tank that reaches the flag with
  less still calls no stop and no alarm.
- The race log has the step shown.

## 8.18.3 — 2026-12-26

- **LMP2 in Le Mans Ultimate: the fuel per lap is steady now.** The game gives an
  LMP2's fuel in steps of 0.29 L. A steady 2.53 L a lap was read as 2.35, 2.50 or
  2.65, and the advice went back and forth with it: after a short fill at Watkins
  Glen between "one more stop" and "save, no stop". The dash now works out the level
  between the steps and takes the average of your laps. With the fuel of that race
  the advice after the stop changes once, where it changed 7 times.
- **One bad reading of another car no longer makes your last fill too big.** The fill
  allows for what your class burns. In that same race two or more LMP2s once read
  about double for one lap, and the dash kept that for the rest of the race: 42 L
  where about 35 was right. A lap at over 1.5 times a car's usual burn no longer counts.
- The race log now also has what your class burns.

## 8.18.2 — 2026-12-25

- **-1 LAP and +1 LAP at the ends of the bar are now even.** The minus sign was wider
  than the plus, which left more room beside +1 LAP. The bar and the timeline over it
  are a few pixels longer at both ends.

## 8.18.1 — 2026-12-25

- **Le Mans Ultimate: the chance of an extra lap is right in the rain.** On a wet track
  everybody usually gets quicker towards the end, which can add a lap. The dash used
  its figures for the dry: in 75 drives in real rain races "under 2%" came true 18% of
  the time. With figures measured in the rain it is 1%. In the wet you will see EXTRA
  LAP POSSIBLE and "27 OR 28" more often, LAP COUNT SURE later, and now and then a last
  fill 3 to 5% higher.
- Nothing changes in the dry, where the odds were checked and are right, or in
  RaceRoom, which does not say how wet it is.

## 8.18.0 — 2026-12-25

- **Fewer splash & dash stops in the last laps.** A stop only for a possible extra
  lap is now called on the last lap you can still make it on. It was called a
  lap sooner, while the leader could still settle it: in a simulated 90 minutes at
  Monza that cost 50 s for a lap that never came. Until that last lap the dash
  shows NO STOP and names the lap to pit on if the extra lap comes.
- **EXTRA LAP: PIT LAP names the right lap.** It was never later than the lap
  before the flag, also when the tank holds one more.
- An extra lap with a chance over 5% is still always covered. No simulated race
  ran dry, also when the extra lap was forced after the dash had waited.

## 8.17.0 — 2026-12-25

- **Correction: AI cars do not lose 10 s more at a stop**, as 8.15.0 said. Human
  drivers were taken for AI by mistake. The 5 s added to other cars' stops in Le
  Mans Ultimate is gone. The 20 measured lane times were right and stay.
- **Stops in Le Mans Ultimate now differ by class**, for your car and the others: a
  Hypercar loses 2 s more than a GT3, an LMP2 4.5 s more.
- **An LMP2 is planned at its real fuelling speed**: 47 s for a full tank instead of
  37.5, until your own stops are measured.
- **Cold tyres count.** Four new tyres lose about 5 s on the road after the stop (3.3
  in a Hypercar), on top of the 13 s it takes to change them. Le Mans Ultimate only.
  The tyre tile and the countdown in the box have not changed.

## 8.16.0 — 2026-12-25

- **What saving fuel costs is measured: 0.1% of your lap time for each 1% less
  burn.** It was 0.08 s at every track, from published guidance. In a GT3 it is
  0.11 s at Monza, 0.14 at Spa and 0.24 at Le Mans, from 4,936 pairs of stints of
  the same driver in Le Mans Ultimate races. RaceRoom uses the same share, which
  is not measured there. Expect SAVE less often where laps are long. A figure for
  `fuel_save_cost` in your config still counts, in seconds.
- **A save is advised from 8 s won, not 12**, with 15% doubt about its cost
  instead of 25%, now that the cost is measured.
- In 53 simulated races this is 0.8 s faster on average, 28 s in 24 hours at Le
  Mans, and 9 s slower in one of 48 minutes at Spa. No race ran short, and none
  of 455 real last fills changed.

## 8.15.0 — 2026-12-25

- **Measured pit stop times for 20 Le Mans Ultimate layouts**, from other
  drivers' real stops. Before the fuel and tyres, a stop at Le Mans costs 30 s
  where the dash planned 44, Spa 21 instead of 32, and Spa's endurance layout 49
  instead of 32. Your own stops still come first. RaceRoom keeps its figures.
- **Every LMU stop was planned with 3 s of crew time that is not there.** It is
  half a second. A stop planned too long can hide a lap.
- Other cars' stops in LMU are taken 5 s longer, with more doubt: AI cars lose
  about 10 s more than human drivers, and the game does not say who is one.
- Saving fuel to skip a stop is advised from 12 s won, not 15: stops counted as
  cheaper would otherwise have added one that is not needed.
- The race log notes the game mode, to find out whether it tells AI races apart.

## 8.14.0 — 2026-12-25

- **The odds of an extra lap are closer to what happens.** They took it that
  quick and slow laps average out over a stint. In 223 real races a whole stint
  was often a bit slower or quicker than planned, however many laps were left, and
  the odds now hold that. Replayed, "0.5 to 2%" came true 15% of the time, and
  now 6%. EXTRA LAP shows more often than before, and LAP COUNT SURE comes later.
- **A leader who is a little short on fuel may save instead of stopping (LMU).**
  It was a coin flip under 0.6 laps short and a certain stop beyond that. In 700
  race files it goes by how much they have to save: at 2% nearly nine in ten never
  stopped, at 9% half, over 15% practically none. The odds use those figures.
- The last fill is about 1% higher now and then, where an extra lap has become
  possible. None was too small in 458 real last stints.
- The simulated races have rivals who save fuel the same way.

## 8.13.3 — 2026-12-25

- **The lap count is right sooner.** After one lap the opening lap was taken as
  your pace and the leader's, and a standing start in the pack is 6 to 13% slower
  than a normal lap. The count then stood two or three laps short until the next
  one. What a start costs is now taken off, by place, as measured in 392 real
  races. In races up to 45 minutes the count was two or more laps short in 26% of
  that stretch and is now in 2%; when it is wrong it is mostly a lap too many.
- **No fuel save is called off the opening lap.** A call stands once made, and one
  lap is too little to make it on. It waits for the second.
- **The spare fuel is not released too early.** On the last stint AIM FOR lets
  you use up what is left once the lap count is certain. It was called certain
  while a car in front still had a stop to make, and that stop coming later than
  expected can add a lap. Now the count has to hold either way.
- **Lighter.** The same odds are no longer worked out twice for one plan, which
  takes half to two thirds off the work. The figures are the same.

## 8.13.2 — 2026-12-24

From a review of the code itself. Nothing changes in the advice.

- **A wrong value in the settings file no longer stops the dash.** Text where
  a number goes, or a null, loaded without a word and stopped the app later.
  That setting now keeps its default and the title row names it. The same for
  a settings or learned file that holds something else entirely.
- **Old figures do not stay up when no plan can be made.** If the game
  answered but the plan failed, the last figures stood there as live with only
  READ ERROR beside them. After four updates in a row they are taken away.
- **Under the bonnet:** field names you add for the game's pages are no longer
  added again with every reconnect.

## 8.13.1 — 2026-12-24

From a review of the whole app: its calculations, its logic and its screens.

- **A save that takes a stop away asks what each stint really needs.** The burn
  shown was the fuel there is over the laps there are. But what is still in the
  tank when you come in is lost: the fill only goes to full. So the stint after
  the stop needed more saving than was shown, and sometimes more than the game's
  +3 allows: that ended in a splash, saved for nothing. Now the burn is one both
  stints can do, and a save the second stint cannot make is not called.
- **This stint is never asked to save past its pit lap.** Reaching it as you
  drive now, the timeline says HOLD now and SAVE after the stop, and the goal
  reads plain PIT IN.
- **SAVE instead of HOLD on the next stint** when a full tank does not do it at
  the burn you are on, also with no save called.
- **A splash in the last laps is for hard driving too.** Nearly dry with a lap
  or two to go, the fill was for the burn of the moment, not for your hardest
  laps and 4% like every other fill: up to half a lap's worth less.
- **START WITH on a full tank** counts its laps at the burn the litres are for.

## 8.13.0 — 2026-12-24

- **`START WITH` in Le Mans Ultimate too**, until you press Drive: litres, or
  %VE for a car that has it. It covers the race, any likely extra lap, the
  formation lap and the start. It works in a first race at a track, on the burn
  and lap time the game gives for your car.
- **The tank size of an LMP2 or LMP3 is read from the game.** The dash took an
  LMP2 for 63 L where it held 75, so every fill in litres was a sixth too low:
  enough to run dry.
- **The plan stays up before the start.** It went after five seconds, because
  the race clock stands still until you drive.

## 8.12.2 — 2026-12-24

- **Races in Le Mans Ultimate are planned again.** From 6.3.0 on the dash said
  "a race over a number of laps" in every race against the clock and showed no
  plan: the game gives a huge number for "no lap limit", and the dash took it
  for a real one. RaceRoom was not affected.

## 8.12.1 — 2026-12-24

- **discover.bat says "RaceRoom is not running"** when it is not. It said the
  game's memory had an unknown layout.

## 8.12.0 — 2026-12-24

- **On the last stint the burn says what to aim for**, so that you do not carry
  fuel over the line that you could have used: AIM FOR 3.21 A LAP. While an extra
  lap could still come, there is enough left for it. Once the lap count is
  certain (no extra lap even if you get 4% quicker) it takes you to the line with
  1% left. Not in the wet, and with far more than you can burn it still says
  FUEL TO SPARE. In simulated races 3.9 %VE was left at the line instead of 5.5.
- **The last fill looks at your class too.** It is for your hardest five laps
  plus 4%, or for what the thirstiest tenth of your class burns if that is more.
  On burn alone, your own laps were not enough in 20 of 3,066 real last stints;
  with the class it is 2, both stints of three laps or fewer. It costs about
  0.1 s a race. RaceRoom does not give the others' fuel, so there it stays
  with your own laps.
- Checked against more real races, now with cars without virtual energy (LMP2,
  LMP3, GTE) as well.
- **One name everywhere.** The command is `python -m usd`, the settings folder
  `%APPDATA%\usd` and the race logs `usd-*.jsonl`. Run `make-shortcut.bat` once
  more for the new shortcuts, and copy settings from an earlier version over.
- **Le Mans Ultimate and RaceRoom are equals in the README, the quick start and
  the manual**, side by side with what each game does and does not give.
- **discover.bat checks RaceRoom too.** It only looked for Le Mans Ultimate.

## 8.11.0 — 2026-12-24

How to drive each stint, on the timeline:

- **PUSH, HOLD or SAVE, for this stint and the next.** PUSH: no need to save,
  even at your hardest five laps plus 4%. HOLD: the plan holds at the burn you
  are on, but pushing harder could cost a stop. SAVE: save fuel, to the burn
  under the goal. It is about fuel only, not tyres or traffic, and the next
  stint's word is a forecast. In a race too long for the words to fit on the
  line they stand beside the lap of the next stop.
- **The words keep still.** A stricter one shows at once, an easier one only
  after it has held for a minute.
- **What a save wins** is under the goal: BURN 2.96 OR LESS - SAVES A STOP, 50 S.
- **No burn limit while you can push**, until your last lap is within 2% of it.
  It read as being asked to save.
- The strategy itself is the same: stops, fills and times did not change in any
  of the 53 simulated races.

## 8.10.0 — 2026-12-24

Rain, long races and close calls, from a review of forty races of 20 minutes
to 24 hours, and checked against real LMU races:

- **The last fill never counts on you saving.** SAFE and RISKY are both for the
  hardest five laps you have driven in the race, plus 4%, not for the burn of
  the last few laps. In real races drivers who saved up to the stop and pushed
  after it came out up to 9 %VE short. It costs a second or two at the pumps.
  RISKY still gambles, but only on the lap count.
- **Saving to skip a stop aims to keep the reserve** (1 %VE) at the flag, and the
  target no longer eases off once your burn has come down.
- **Rain is in the plan** (LMU). The dash reads how wet the track is and keeps
  wet and dry laps apart, lap time and burn both. Before, a dry lap time was
  carried into the rain and wet laps were taken for fuel saving.
- **On a drying track the fill is for dry laps**: more of them, and each costs
  more. A shower in a dry race is planned to last half an hour.
- **Long races: saving only when it clearly pays.** A save has to win 15
  seconds even if it costs a quarter more than thought, and is not asked for
  with more than three stops left after it. Until then: just drive.
- **Close calls: a little saving early.** When a lap your tank does not reach
  is a real chance, and saving for it costs less than the likely stop, the
  dash asks for it early and then keeps to it.
- **In for tyres while saving to skip the stop**: the fill is now for driving
  on without saving.
- With no races of yours at a track, the game's own figure is your normal burn.
- Fixed: a tank that did not quite reach the flag could read as no stop.

## 8.9.0 — 2026-12-24

RaceRoom's minimum pit stop time, and what a fourth race at Zandvoort showed:

- **The minimum pit stop time is in the plan**, for you and for the other cars:
  no obligatory stop counts as shorter. It is on the START WITH screen too.
- **PIT EXIT OPENS IN 12 s** counts it down in the pit lane, then a green
  **LEAVE NOW**. The game counts from entering the lane to leaving it, and the crew
  lets you go sooner. It never says to leave with the crew still at work.
- Litres the crew has time for while you wait anyway are free, so then an
  unlikely extra lap is fuelled for too.
- **The lap count holds still around the stops.** It goes by who leads once
  everyone has stopped, not by who leads now, and the time a car has already
  spent in the pits is not counted twice. The margin went from 17 seconds to
  nothing on the pace of a slower car that had yet to stop.
- **A plan on the grid** in RaceRoom at a track you have raced in that class,
  from the lap times of those races, until the second lap is done.
- START WITH asks for no extra litres for the pit lane: 33 L where it was 34.

## 8.8.0 — 2026-12-23

The fuel to start a RaceRoom race with, on the screen where you set it:

- **START WITH 34 L**: the whole race and an extra lap that may come, or a full
  tank when the race takes more. Starting heavier beats refuelling. Under it:
  the laps, and whether what is in the tank now is enough.
- It uses your burn, your lap time and the leader's from earlier races at that
  track in that class. The dash now remembers those lap times.
- **Four laps of practice** do before your first race there, with a leader up
  to 10% faster than you. With no laps at all it asks for those four.
- In a small window that was never resized, the finish screen is no longer cut
  off.

## 8.7.0 — 2026-12-23

Setting the tyres for an obligatory stop in RaceRoom can no longer be missed:

- **SET 2 TYRES** (or 4) stands on the fill card until they are marked in the
  pit menu: yellow at first, red on the lap to pit or once you have asked for
  the pits without them. The whole tyre tile is then red too.
- **2 TYRES SET**, in green, once they are marked.
- **CHANGE 2 TYRES, NO FUEL TO ADD** is the big figure when the tank already
  does the race. It was a big 0 L.

## 8.6.2 — 2026-12-23

After a RaceRoom race in which fuel was saved for an extra lap that was never
likely:

- **The leader's obligatory stop is planned as it is**: the pit lane and the
  tyres. It was put about nine seconds too long and very uncertain, which made
  an extra lap look far likelier than it was. Only in a race under 45 minutes:
  in a longer one they may refuel too.
- **ADD 0 L, TYRES ONLY** at an obligatory stop when the tank already does the
  race. It no longer asks for a litre of reserve, which would have the crew
  fuel first and change the tyres after.
- **EXTRA LAP COVERED** shows before that stop too, when an unlikely extra lap
  is in the tank.

## 8.6.1 — 2026-12-23

After the first RaceRoom race with a stop that counted:

- **Two tyres take 15 seconds in RaceRoom**, not LMU's 5. Measured there.
- **The time left in the box is the game's own count** in RaceRoom.
- **BURN FROM EARLIER RACES** says what is from earlier races. It stood next to
  the window's opening lap and read as if that was.

## 8.6.0 — 2026-12-23

RaceRoom's obligatory pit window is in the plan:

- **OBLIGATORY STOP IN** while the stop is still to be made, also when the tank
  would do the whole race. It said NO STOP then.
- **The pit lap stays inside the window.** It is the last lap that both the tank
  and the window allow, with 30 seconds to spare before it closes.
- **Green on the timeline is where the stop counts** and the fuel allows it. The
  text says WINDOW OPENS LAP 5, then WINDOW OPEN TO LAP 13.
- **STOP NOW IS TOO EARLY** under the litres until the window opens, and LAST LAP
  OF THE PIT WINDOW when it is about to close.
- **A red CHANGE 2 TYRES** (or 4) when the pit menu has too few marked. Fuel
  alone does not count as the obligatory stop. RaceRoom adds 90 seconds after
  the finish for that.
- **The stop only counts once it is valid:** when the game says so, or with
  enough tyres changed inside the window. Until then the dash keeps asking for it.
- Saving fuel is never offered as a way out of the obligatory stop.

## 8.5.1 — 2026-12-23

After a RaceRoom race with an obligatory stop:

- **SET NORMAL is gone.** The game's Normal put in far too much both times: 8 L
  were left at the flag, three and a half laps. Enter the litres under THEN ADD.
- **The leader's obligatory stop is counted as certain**, not as a coin flip.
  Replayed on that race, LAP COUNT SURE comes right after your stop instead of
  on the last lap.
- **IF EXTRA LAP is green when the tank has it.** After the last stop it was
  always yellow, with 5 L to spare.

## 8.5.0 — 2026-12-23

After the first RaceRoom race with a stop:

- **LAP COUNT SURE comes much sooner in RaceRoom.** The game does not show the
  other cars' fuel, so the odds gave the leader a 50% chance of an extra stop
  all race long. When a tank clearly does the whole race for a car like yours
  that is now 5%. Replayed on that race of 18 laps: from lap 4, where it was
  lap 17.
- **The opening lap no longer counts as pace**, in either game: from the grid
  and in the pack it is seconds slower. Until there is another lap the count
  is an estimate, and it takes three laps before it is called sure.
- **RaceRoom: litres to ADD**, as its pit menu asks for: THEN ADD 21 L, and +21 L
  IF YOU STOP NOW. It was the level to fill to.
- **RaceRoom: SET NORMAL** beside the fill, the game's own setting that goes with
  SAFE. SET SAFE while the lap count is an estimate. RISKY is RISKY in both.
- **A finish screen**: your place in big figures under a gold, silver or
  bronze cup for the podium. With more than one class it is the place in
  yours, with the overall one under it.

## 8.4.0 — 2026-12-23

- **SAFE and RISKY say how many laps they get you**: SAFE 27.4 LAPS, RISKY 26.4
  LAPS. The figures are violet. Counted from now, like the laps to the flag in the tile under it: RISKY is
  just enough and SAFE has the extra lap in it.

## 8.3.2 — 2026-12-23

- **SET RATIO stands in the middle of its box**, and the box level with THEN FILL TO:
  the words were a pixel low and the box two. The same for PIT on the timeline.

## 8.3.1 — 2026-12-23

- **MIT licence**: anyone may use, change and share the dash.
- Names taken out of the code and the texts. Nothing on the dash changes.

## 8.3.0 — 2026-12-23

- **For someone new the dash opens in a window**, in the middle of their main
  display, and after that where they left it. It used to fill the smallest display,
  which on two ordinary monitors covered one of them.
- **A separate dash screen is now a setting**: `"screen": "smallest"` in
  `%APPDATA%\usd\config.json`. That was the default before.
- **A window left on a monitor that is gone** comes back to the main one.

## 8.2.0 — 2026-12-23

- **It starts as an application**: no terminal window any more, and its own icon.
  `make-shortcut.bat` puts Ultimate Strategy Dash on the desktop and in the Start
  menu. `run.bat` works too; its terminal closes again at once.
- **An error is no longer lost with the terminal**: the dash says so in a box, and
  the details are in `%APPDATA%\usd\app.log`.
- **The second tile says VE IF YOU STOP NOW (SAFE)**: that number covers an extra
  lap, as SAFE in the fill panel does. Without (SAFE) it does not: another stop
  follows, the tank is too small, or the lap count is still an estimate.

## 8.1.0 — 2026-12-23

- **The fill is as big as the lap count beside it.** The line `% VE - 44 L` under
  it is gone: % VE stands small at the foot of the number, the litres at its top.
- **RISKY has its litres too.**
- **The big numbers stand midway** between the title and the line under them.
- SAFE and RISKY are on the same line as the burn to stay under, and the small
  units stand level with the foot of the big numbers.

## 8.0.1 — 2026-12-23

- **The words stand in the middle of their coloured box**: EXTRA LAP POSSIBLE and
  SET RATIO sat low in it.

## 8.0.0 — 2026-12-23

- **The burn bar is now a small gauge in the big panel**, in the top right
  corner: your last lap, how far off the target it is, and a marker on a short
  line. The target itself is in the same panel: BURN 3.28 OR LESS.
- **HOLD THE BURN, BURN TOO HIGH and FUEL TO SPARE are gone** as labels. Burning
  too much to finish still turns the goal red, SAVE FUEL TO THE FLAG,
  with the figures on the top line.
- **The timeline is where the burn bar was**, between the panels and the tiles.
- **The tiles, the bar at the bottom and its words have more room**, and the
  numbers in the tiles and on the bar are bigger.
- **The two panels are a lighter blue.** On the dash screen they hardly stood
  out from the background. The shade was picked there, out of five.
- **The four tiles have the same background.**
- **The bars stay where they are.** A warning pushed them up by 31 pixels, a
  longer number by a few, and the timeline ended earlier with a longer lap
  number at the flag. Now nothing round a bar moves it.
- **The unit stands with the number**: 26.4 LAPS on the bar's marker and in the
  first tile, 85% or 63 L in the second. L is always litres. In the tiles the
  words are now under the number instead of beside it.
- **Under the bar it only says how many seconds**: IF LEADER 17s LATER, without the
  lap count, since +1 LAP is right above it. The seconds are violet, and
  so is the other lap count in the first tile: TO FLAG, 27.4 IF EXTRA LAP.
- **The pit stops and markers are square**, like the marker on the bar at the bottom,
  and a stop on the timeline says PIT instead of P.
- **You are a small BMW M4 GT3 on the timeline**, on its way to the chequered flag.
- **The timeline and the bar at the bottom are exactly as wide and as thick**,
  one above the other, with a bigger car and flag and LAP before the lap numbers.
- **Left and right match**: the same gap from the timeline to the car and to the
  flag, and from the bar at the bottom to -1 LAP and +1 LAP.
- **Warnings are on the top line**, left of the pit lane time, not in a strip of
  their own at the bottom.
- **THEN FILL TO showed the wrong stop's fill, now and then.** With the race just
  too long for one more full tank, the dash counted one stop but planned two,
  and gave the fill of the tiny second one: 10 where you needed a full tank.
- **NO STOP - TO THE FLAG could be green with the tank almost a lap short**, until
  your first clean lap of the stint. It is red now, with the burn to stay under.
- **Two stops close to the flag no longer print their lap numbers over each
  other** on the timeline.
- **The small burn gauge waits for your first clean lap**; it was a bare line
  until then.

## 7.0.0 — 2026-12-23

- **A quieter look.** No outlines, no boxes round the four tiles, and thin
  bars instead of thick ones. Only the goal and the fill have a panel. The
  green, yellow and red are softer; what they mean has not changed.
- **More space in the lower half.** The room that came free went round the burn,
  the tiles and the bar. SAFE and RISKY are now under their number.
- **How sure the lap count is stands under the bar at the bottom**, not in the
  top left corner: the bar shows it and the words say it. Only in red is it a
  solid block.
- **RAISE FUEL RATIO TO 0.99 is now SET RATIO 0.99, beside THEN FILL TO**: you
  set both in the pit menu for the same stop.
- The burn bar has no title any more and is centred, right above the bar at the
  bottom. The target is a plain number over its middle. BURN TOO HIGH
  stands under its right, red side, HOLD THE BURN under the target and FUEL TO
  SPARE under the green side.
- Your last lap is a white dot on the burn line, with its figure over it in
  green, yellow or red. The pit stops sit on the timeline.
- **The bar at the bottom shows how likely another lap count is.** It showed
  how many seconds away the extra lap was, so the marker could stand in the
  red beside EXTRA LAP UNLIKELY. Now the middle is a sure lap count, right an
  extra lap and left a lap less, and it always agrees with the words under it.
  The seconds are still under it.
- **That bar is bigger**: thicker, a larger marker, and the words under it about
  half as big again, to read at a glance. The room came from the burn bar.
  `27.4 IF LEADER 17s LATER` means 27.4 laps.
- Everything is where it was, and the dash is as light on the PC as before.

## 6.3.0 — 2026-12-21

- **RaceRoom works too.** When LMU is not running the dash reads RaceRoom by
  itself: nothing to install. Its cars mostly have no virtual energy, so the
  plan is in litres, as for an LMP2.
- Races of "time + 1 lap" are planned with the lap after the clock.
- Races over a number of laps are not planned yet: the dash says so.
- Not checked yet in a race with a stop: whether RaceRoom's pit menu wants the
  fuel to add or the level to fill to. The dash gives the level.

## 6.2.1 — 2026-12-19

- **The last fill now takes an extra lap that is only seconds away.** At Watkins
  Glen the dash said 86%, and once you were back on track an extra lap was
  possible after all that the tank did not hold. An extra lap the odds put at
  zero, but within 10 seconds of possible, is now in the fill. It costs a second
  or two at the pump.
- **A pit lane it does not know is planned at 30 s, not 45.** None of the tracks
  it knows takes that long, and at Watkins Glen your stop cost 28. Coming out 17
  seconds sooner than planned is what brought the extra lap into play. Until
  your first stop there the odds also allow for more doubt about the lane.
- **EXTRA LAP COVERED**, in green, when no stop is left and the tank does the
  extra lap too. It said EXTRA LAP UNLIKELY in yellow, with nothing short.

## 6.2.0 — 2026-12-17

- **A plan on the grid at tracks you never raced, too.** The game knows what
  your car should use a lap before you have driven one, and the dash now reads
  it. The plan says GAME'S ESTIMATE until a lap has been measured. Your own burn
  from earlier races still goes first.
- **Races at double fuel use** are planned as such from the grid, if the game
  counts it in that figure. Until now it took part of a lap to notice.
- The race log keeps the game's figure, to see how good it is per track.

## 6.1.1 — 2026-12-17

- **The first measured laps no longer throw the plan about.** After one lap the
  dash dropped the burn from earlier races for yours of that single lap. The
  two are now mixed, and the earlier one is gone by your sixth measured lap.
  In nine of your logged races driven normally, the error in how far the tank
  goes fell from 0.4 to 0.2 laps after three laps.
- Saving fuel is still believed from your second measured lap: when you burn
  clearly less (or more) than before, the earlier burn does not count.

## 6.1.0 — 2026-12-17

- **There is a plan before the start.** At a track you have raced before, or
  that is built in, the dash shows the stop, the fill and the flag's lap on the
  grid: the normal burn there, your lap time as the game estimates it. It is
  marked FROM EARLIER RACES, and the fill ESTIMATE. At Spa the first plan came
  almost five minutes after the car rolled off. At a track it has no burn for
  it still says what it is waiting for.
- **The first laps are calmer.** That plan stands until a whole lap has been
  measured. The burn worked out from part of a lap swung too much to plan on.
- **27 OR 28.** When the flag is about as likely to fall on either of two laps,
  the dash names both: in the pill, on the timeline and, with no stop left, in
  the goal. The fill covers the longer one.
- **A more useful bottom row after the last stop.** What is in the tank, how
  many laps that is, and what will be left AT THE FLAG, with the figure for an
  extra lap when one is possible. The laps to run were already in the goal,
  and the tyres no longer mattered.
- No more HOLD THE BURN on the last lap when the tank reaches the flag.
- After the flag the dash says FINISHED. It said WAITING, with a web address
  in warning yellow under it.

## 6.0.2 — 2026-12-16

From the live watch-along at Spa.

- **A freeze of the game no longer gives a wrong plan.** When the game missed
  one answer, the dash took it for a race with no time left: NO STOP, flag on
  lap 15 of 28, and what it knew of the leaders was gone. It now keeps the last
  good reading, and after ten seconds says the game does not answer.
- **No more false red MAX.** Before the pit window opened, a fill of 34% was
  shown in red as MAX although there was plenty of room for it.
- **The pit lap stays put.** It went from 20 to 21 and back a dozen times when
  the energy only just reached lap 21. A later lap now has to be in reach with
  a fifth of a lap to spare, and in the first laps waits for a whole lap to
  be measured.
- **The flag's lap follows the odds.** It went 28, 27, 28, 27, 28 in five laps
  and once showed 28 while 27 was twice as likely. The fill covers a possible
  extra lap as before.
- **The lap numbers stay right in the box.** Crossing the line in the pit lane
  made them one too high: 21 and 29 for 20 and 28.
- **Tyre and pit lane times are only learned when they were really seen.** Your
  tyre change was remembered as 9 seconds instead of about 13, because the car
  left its box between two readings. The tyre time remembered so far is
  dropped.
- **A slow pit menu no longer holds up the dash.** It is now read in the
  background, so the levels and the clock do not wait for it.

## 6.0.1 — 2026-12-16

- **The dash refreshes twice a second. It was once every six to eight
  seconds.** Every question to the game first waited 1.5 seconds on an address
  the game does not use. The pit stop countdown and the pit lane and tyre
  times it learns were measured that coarsely too.
- **Save Target +3 now reaches the same lap as in the game.** The limit fell a
  lap short: at Watkins Glen it told you to pit on lap 35 with the flag on lap
  36, which +3 could reach without a stop.
- **No stop is planned early for an extra lap that may not come.** While you
  can still stop later, a chance of up to 35% no longer forces a stop. The
  goal reads NO STOP with the fallback under it: EXTRA LAP: PIT LAP 35. When
  the last chance to stop is near, the old 5% rule decides.
- The lap of the flag no longer jumps back and forth when it is a matter of
  seconds: the most likely lap is shown.
- Your normal burn at a known track is no longer thrown off by the fuel ratio
  (3.08 instead of 3.05 %VE at Watkins Glen), and sessions you spent saving no
  longer lower it.
- **The other cars are placed where they really are.** The game scales their
  position to your lap time, and the dash took it for theirs: a Hypercar
  seemed to finish each lap some twelve seconds early. That moved the flag
  about and called for stops that came and went.
- **A leader in the pits no longer upsets the call.** Their stop counts as it
  was when they came in, less the time gone by.
- After your own flag the dash says you have finished. It planned another stop
  and one more lap.
- Started while the game is still loading, the dash goes back to its main
  source as soon as it can, and the yellow message about it disappears.

## 6.0.0 — 2026-12-16

- **A new screen, built around one thing: how many laps until you pit, and
  which lap that is.** What to fill to at that stop is beside it, the burn
  gauge under it across the full width, then the tiles.
- **No more "save N laps".** The dash names a lap to pit on and the burn that
  gets you there. It is blue when that takes saving. The three strategy
  options are gone.
- **The lap it names is one you can reach.** It never asks for more than the
  game's own Save Target at +3. It used to count its laps of saving from what
  you were burning at that moment: every lap you saved moved the target one
  further, at Watkins Glen to a lap that +3 could not make.
- **It stops changing its mind.** A save is called only after it has been the
  fastest way for a minute, with half a lap in hand. In that race the advice
  changed 24 times; replayed with this version, 4 times.
- **It knows what you normally burn.** From your own earlier sessions at the
  track; until there are three, with help from a built-in figure for 27
  combinations of track and class, taken from your TinyPedal laps. TinyPedal
  itself is not needed. Events at double or triple fuel use are told apart. On
  a track it does not know, no saving is asked for until you have driven a
  session there.
- **LAP COUNT SURE is no longer said when the race may end a lap sooner.**
  With a chance of 5% or more it reads MAYBE ONE LAP LESS. At Watkins Glen it
  said SURE with a 30% chance of one lap fewer.
- The fill is now always for the planned stop. What to take if you come in
  right away is a tile: IF YOU STOP NOW.
- Gone from the screen: the number of stops (the timeline shows them), the
  extra-lap percentage (the pill says it), the laps of VE left until your last
  stint, and the fuel ratio, except when you have to raise it.

## 5.2.0 — 2026-12-16

- **The leader's last stop is counted at its full length.** It was the pit lane
  plus 5 seconds. It is now the lane, the energy they still need plus 2 laps
  spare, and tyres as an even chance.
- **The flag is predicted for the car that leads at the end**, not the one that
  leads now. The front five cars, and you, are run to the flag with the stops
  each still has to make. Cars with no energy reading are left out.
- A leader just short of the finish may need no stop after all. The odds gave
  them a second stop instead.
- On the lap after a stop, time standing in the box no longer makes a car, or
  yours, look further round the lap than it is.
- The race log records the other cars at the front and who the dash expects to
  take the flag.

## 5.1.2 — 2026-12-16

- The bar at the bottom shades from green through a bright yellow to red. The
  middle was a dull olive.

## 5.1.1 — 2026-12-16

- **The bar at the bottom is one smooth gradient**, green on the left to red on
  the right: the further right, the less it takes to be sent round again. It
  had three zones, which looked as if something changed at their edges.
- The captions under the bar no longer light up at those edges, and `-1 LAP` is
  green, since that side only saves you a lap.
- `PIT WINDOW OPEN TO LAP 32` now reads `PIT WINDOW OPEN UNTIL LAP 32`.
- The quick start guide had left and right of this bar swapped.

## 5.1.0 — 2026-12-16

- **The burn gauge reads at a glance.** Your last lap is a big number above
  the bar with its own marker on it, and `TARGET 3.10 %VE` stands small under
  the white line. The `VE IDEAL ... LAST LAP ...` text is gone, and so is the
  dashed line for your average.
- The arrow with the difference to the target sits right above the end of the bar,
  level with the last lap. After a lap far off the target the scale widens, so
  the two never touch.
- The bar keeps the same size and place always; it used to shift with a
  warning, or with no stop left.
- The `BURN / LAP` pill is gone: it only named the gauge. No pill means
  burning as you do now is fine. The real status pills are centred.
- More room around the gauge. The last-stop number is a little smaller, and
  the four tiles and the bottom row are a little lower.

## 5.0.0 — 2026-12-16

- **The pit stop timeline has its own band**, the full width of the dash,
  above both cards: a longer and thicker line, bigger pins and lap numbers you
  can read at a glance.
- **Your next pit window is green on it**, with the lap it opens and the last
  lap to come in. Stop on any of those laps and it costs no extra stop. It
  works with more than one stop to go too; before, only the last lap for that
  stop was shown.
- To make room, the big fill number is a little smaller, the right card starts
  with FLAT OUT / SAVE 1 LAP / SAVE 2 LAPS, and the EXTRA LAP caption sits
  beside its number.
- In a very long race the last stop's lap number no longer runs into the
  flag's.
- Fixed: for a moment at startup the big text line could squash the cards.

## 4.5.1 — 2026-12-16

- The race clock starts at the green flag, not at the start of the formation
  lap. It used to reach 0:00 a formation lap early, which left you a lap
  short on VE and fuel at Watkins Glen. The green is read from the game for
  every race; there is no fixed formation time.
- The green used is the first class's, since that is when the race starts.
- Started mid-race, the app works the green out from the lap times. If it
  cannot, it says `race start not seen` and plans a lap too many rather than
  one too few.
- Once the overall leader has taken the flag, the lap you are on is the last.
  Their lap back to the pits no longer adds one for you.
- A tyre change is learned again, and its time no longer counts as pit lane
  time. The car's position shifts in the box, which read as driving off.
- With an LMP2 or LMP3 car, its fuel level no longer passes for its position
  on track.
- The race log says where the race clock's start came from.

## 4.5.0 — 2026-12-15

- When the pit window opens, the planned stop stays where it was: on the lap
  that empties the tank. The pin used to jump to the lap you were on. It
  turns into `THIS STOP` on the last lap you can stop, or when you come in.
- The left card says `IF YOU STOP NOW` while the planned stop is later.
- The big line says what to do: `PIT WINDOW OPEN TO LAP 32`, then `PIT THIS
  LAP`. It used to say `MAYBE ONE MORE LAP` beside `EXTRA LAP UNLIKELY`. How
  sure the lap count is, is for the pill and the `EXTRA LAP` box.
- No more red when a full tank is a lap short only if you stop right now.
  It is yellow (`RISKY - FILL TO`), and red once no stop can cover it or
  you come in anyway.
- `34.0 IF EXTRA LAP` on the laps tile no longer runs onto a third line.

From going over the whole screen as a solo endurance driver:

- With more than one stop to go, or before the pit window opens, the big
  line says when: `NEXT STOP BY LAP 34`. On the last lap in the tank it says
  `PIT THIS LAP`. It read `NOT THE LAST STOP` even then.
- When you lead overall the lap count is no longer taken as certain. Cross
  the line just before the clock runs out and there is a whole lap more;
  with no stop left the app did not warn of it. You now get the same odds
  and colours as when you are not leading, and your own stop is counted.
- Leading with no stop left, the left card says `NEED TO FINISH` instead of
  `LAST STOP`, `FILL TO`.
- The yellow strip is only for what you have to act on. It was lit for most
  of a clean race with things the cards already show (`TANK CANNOT HOLD
  ENOUGH: ANOTHER STOP IS NEEDED`, the refuel rate baseline). Those are
  still in the console.
- The odds no longer wander between one frame and the next, which near 5%
  made the pill and the two fills flip back and forth.
- If the game stops answering for 10 seconds the numbers are taken away. The
  old ones stayed up as if they were live.
- `GAME PAUSED` when you pause, instead of a warning about the race clock.
- In very long races the pins and lap numbers no longer run into each other:
  the stops between the next and the last are ticks on the line.
- In the pits the big line counts the stop down: `STOP TAKES 55s` on the way
  in, `32s LEFT IN THE BOX`, then `ANY MOMENT NOW`. It follows what is
  really going in, plus the tyres and the repair. It only repeated the pill
  before.
- With plenty of fuel to spare the gauge no longer gives an ideal burn such
  as `IDEAL 6.15` beside a lap of 3.02, nor an arrow measured from it.
- `IF SHORT STOP` on the laps tile when the lap more comes from leaving the
  tyres or the repair, not from the leader.

## 4.4.3 — 2026-12-15

- `PIT WINDOW FROM LAP 18` now reads `PIT WINDOW OPENS LAP 18`.

## 4.4.2 — 2026-12-15

- Early in a race the left card no longer looks like your planned stop. With
  one stop to make, but not yet, it says `IF YOU STOP NOW`, `FILL TO` 100 and
  `PIT WINDOW FROM LAP 18`: stop before that lap and you need a second stop.
  The planned stop and its fill are on the right card, as before.
- The pill says `LAP COUNT ESTIMATED` instead of `TOO EARLY TO TELL`, since
  there is a lap count on screen.
- `SAFE` is only on a fill that reaches the flag.

## 4.4.1 — 2026-12-15

- The limit for an unlikely extra lap is 5%, down from 10%. Above it the
  extra lap has to be covered, by a small fuel save or a stop, and only the
  SAFE fill is shown. `split_threshold` in the config still moves it.

## 4.4.0 — 2026-12-15

- The laps tile shows the likely count, with the other one under it:
  `8.0` `LAPS TO RUN / 9.0 IF EXTRA LAP`. It was the other way round, which
  read as a contradiction beside `EXTRA LAP UNLIKELY`.
- No more `LAST STOP - FILL TO` on one card beside `0 STOPS` on the other. If
  the tank reaches the likely flag and an extra lap has a chance of 10% or
  less, no stop is planned for that lap. The card shows `NEED TO FINISH`
  with `IF EXTRA LAP` beside it, and the laps left are yellow when they do
  not cover the extra lap. If it comes after all, you have to save fuel.
- Above 10% the extra lap has to be covered: by a small fuel save when that
  is fastest (`NO STOP IF YOU SAVE`), otherwise with a stop. Both cards say
  the same.
- A stop you make anyway still covers any chance of an extra lap.

## 4.3.1 — 2026-12-15

- No more `SAVE FUEL TO REACH THE FLAG`, `BURN TOO HIGH` or `NO STOP IF YOU
  SAVE` when the car reaches the flag as it is being driven. They came up as
  soon as it would arrive with less than the 1% VE reserve. The reserve now
  only counts when choosing a fill at a stop. With less than a lap to spare
  it says `HOLD THE BURN`, in yellow. The same in races and practice.
- NEED TO FINISH and the IDEAL burn on the last stint leave the reserve out
  too, so every figure turns at the same point as the laps-left tile.

## 4.3.0 — 2026-12-15

- The second tile names what runs out first: `LAPS OF VE LEFT IN CAR` or
  `LAPS OF FUEL LEFT IN CAR`, the same one the burn gauge shows. The number
  was already counted on it. LMP2 and LMP3 always say FUEL.

## 4.2.1 — 2026-12-15

- LAPS OF FUEL now includes the lap you are on, as LAPS TO FLAG does. It
  left it out, so 16.7 laps of fuel stood beside 16.8 to the flag with no
  stop needed. The two can now be compared: more fuel than flag, you make it.
- The two tiles say it in full: `LAPS TO RUN TO FLAG` and `LAPS OF FUEL
  LEFT IN CAR`. When an
  extra lap is possible the first still reads `LAPS TO FLAG`, `26.4 LIKELY`.
- The fuel number is coloured against the flag: green with a lap or more to
  spare, yellow when it reaches with less, red when it is up to a lap short.
  Further short it is white: a stop is planned anyway.
- With no stop left, the big card no longer repeats the laps to the flag.

## 4.2.0 — 2026-12-15

- Every lap count is the distance left, to one decimal: LAPS TO FLAG, the
  likely count beside it, the laps each fill covers, the marker on the bar
  and the captions under it. They fall together all the way round the lap.
  Lap numbers (`~ LAP 43`) and `SAVE 1 LAP` stay whole.
- The marker on the bar is as wide as its number needs.

## 4.1.0 — 2026-12-15

- The practice and qualifying clock was wrong. The game's `endEventTime` is
  the length of the race in every session, so a one-hour practice before a
  90-minute race counted 34 laps where 17 were left. Practice and qualifying
  now use the game's own countdown for the session. Races were, and are,
  timed correctly.
- Practice and qualifying are no longer planned as a race. They end on the
  clock: the lap you are on when it runs out is your last, whatever the
  leader does. The lap count and its odds are shown from up to 80 laps out
  instead of `TOO EARLY TO TELL`.
- There the captions under the bar read `18 LAPS IF YOU GAIN 40s` and
  `16 LAPS IF YOU LOSE 68s`, not `IF LEADER`.
- Parked in the garage in practice or qualifying, the plan goes live again a
  minute after the planned stop would have been over. It used to stay frozen
  while the clock ran on.
- The race log names the session (`session`).

## 4.0.1 — 2026-12-15

- The time a tyre change adds is now the big number in its tile: `+13s`
  `4 TYRES`, the same shape as the damage tile beside it.

## 4.0.0 — 2026-12-15

- A fourth tile for damage, beside the tyres: `+113s` `REPAIR ALL`, `+30s`
  `REPAIR BODY`, `NO` `REPAIR > CAR DAMAGED` when the pit menu is set to
  leave it, or `NO` `DAMAGE`. It replaces the yellow pill in the title bar.
- The `t` key is gone: the game's pit menu alone says whether tyres are
  changed. If the menu cannot be read the tile says `TYRES > NOT READ` and
  no tyres are planned.
- One missed answer from the game no longer drops the tyres from the plan:
  the last reading stands for 15 seconds.
- A tile caption too long for one line breaks at the `>`, and `PIT NOW`
  stands alone.

## 3.4.0 — 2026-12-15

- Damage repair time. When the car is damaged, a yellow pill in the title
  bar says what the repair adds to the next stop (`REPAIR ALL +113s`). The
  seconds are the game's own. `REPAIR BODY` follows the pit menu, and
  `DAMAGE - NO REPAIR SET` means the menu is set to leave the damage.
- The repair is in the plan: once, at the next stop, on top of the fuel and
  the tyres. A long one can take a lap off your race. SAFE still covers the
  lap you would owe if the repair is called off, when the tank has room.
- With no stop left to make, the bottom strip says what coming in for the
  repair would cost.
- Saving fuel to skip the last stop no longer counts the repair you would
  also skip as time won.
- A stop with repairs is never learned as your tyre change time.
- The race log records the repair time, the menu's choice and how long the
  stop really took. `discover` also saves the game's stop estimate.
- Practice: `practice.bat --damage 30` starts with 30 s of damage.

## 3.3.0 — 2026-12-14

- On the last stint the burn gauge's centre line is the most you can burn
  a lap and still reach the flag, with green and red either side. With fuel to spare it used to be your own average on a grey bar.
- New warning: if the average of your last three laps on the last stint is
  more than that, the pill turns red (`BURN TOO HIGH`), the call reads
  `SAVE FUEL TO REACH THE FLAG` and the bottom strip gives both figures.
  The three laps are clean laps of the current stint; fewer are used until
  there are three.
- The text above the burn gauge is always the ideal burn against your
  last lap, in the unit of whatever runs out first this stint:
  `VE  IDEAL 3.10  ·  LAST LAP 3.22 %VE`, or in yellow
  `FUEL  IDEAL 3.05  ·  LAST LAP 3.20 L`. When it is fuel, the gauge, the arrow above it and
  the burn warning are all in litres, and the plan (laps you can stay out,
  stops, burn to the flag) is worked out on the fuel. The strip says how
  many laps of each are aboard.
- Ratio advice: with a stop to come, when the car burns more fuel per 1%
  of energy than the pit menu's fuel ratio (less than 0.5% over the
  setting gets no call), the ratio pill turns yellow
  and reads `RAISE FUEL RATIO TO 0.99`: the lowest setting that makes
  energy, not fuel, the limit of the next stint. If the menu cannot be
  read, it appears once fuel is already the limit.
- "Ratio" is called "fuel ratio" everywhere: on the screen (`FUEL RATIO
  0.99`), in the console, in practice mode and in the docs.

## 3.2.1 — 2026-12-14

- More room under the timeline: `NOW`, the pit lap and the race's lap count
  no longer touch the line or the white dot above them.

## 3.2.0 — 2026-12-14

A new name and a tidier look. Nothing shown has changed meaning, and the
big numbers are the size they were.

- The project is now **Ultimate Strategy Dash**: window title, manual,
  changelog and their PDF file names.

- Fewer boxes: only the two big cards keep a border. The tiles, the advice
  band and EXTRA LAP are a lighter fill - light enough to show on the dash
  panel - and the strategy card's divider lines are gone.
- A slimmer needle on the burn gauge. Corners and bar ends stay square:
  round ones came out stepped on the dash screen.
- The three tiles are one shape: the tyre tile reads `NO` `TYRE CHANGE >
  T TO SWITCH`, or `4` `TYRES +13s > PIT MENU`.
- The strategy cells have no boxes and a slash: `FLAT OUT / 2 STOPS`. The
  fastest is a solid blue cell.
- Four text sizes where there were about ten, and each unit (`% VE`) sits
  on its number's baseline.
- Waiting is one card - `WAITING FOR THE GAME TO REPORT`, with what is
  missing as pills - instead of nine `--` placeholders.
- The bottom bar is a number line: `-1 LAP` on the left, `+1 LAP` on the
  right. It was the other way round.
- On the timeline, `STOPS` sits level with the top of its number, `NOW`
  is centred under the start of the line, and the race's lap count is
  centred under the chequered flag.
- A bigger chequered flag on the timeline; a pit pin is drawn wholly inside
  the card.

## 3.1.1 — 2026-12-14

From a second logic sweep: a followed fuel save is never stated as fact.

- When saving removes your last stop the screen says `NO STOP IF YOU SAVE`
  in blue, not `NO STOP NEEDED`: at the burn you are on, there still is one.
- LAPS OF FUEL is always the tank at the burn you are on now. With a save
  followed it read up to a lap and a half more than the tank would do.
- The strategy cells respect `fuel_save_max_laps`: the last cell is your
  limit (`SAVE 4 LAPS` if you allow four; two cells if you allow one), and
  no save beyond it is offered or followed.
- The console says what the screen says (`FASTEST: SAVE 2 LAPS`, not `HOLD
  YOUR BURN`), and the race log records the three options, which was
  fastest and whether the plan follows a save.
- With fuel to spare and no stop left the burn gauge is grey: there is
  nothing to drive to. The waiting screen no longer says `SAFE - FILL TO`.

## 3.1.0 — 2026-12-14

From a logic sweep of the display: every part of it now tells the same story.

- **When saving fuel is the fastest strategy, the whole display follows it.**
  The stop count, the timeline, SAFE - FILL TO and the last-stop fill are
  planned at the saving burn. A one-stop save used to sit beside "FULL TANK
  + 1 MORE", two pins on the timeline and a second fill.
- `HOLD THE BURN` is no longer hidden behind `FLAT OUT IS FASTEST`.
- The bottom bar is grey and reads `TOO EARLY TO TELL` until the lap count
  can be called; it showed a position and lap counts the rest of the screen
  said were not known yet.
- The bar's marker takes the lap-count colour (green sure, yellow possible),
  so a marker in the red zone at a 2% chance is yellow, not alarming.
- EXTRA LAP shows the odds whenever they are known, in the same colour as
  the pill, LAPS TO FLAG and the bar's marker.
- With no stop left the three strategy cells are hidden; a save that takes
  no stop away is greyed, so the real choice stands out.
- The title bar no longer says the app's name: the lap-count pill takes the
  corner. The window title still names the app and version.
- The burn gauge no longer prints UNDER and OVER: green left of the line is
  under, red right of it is over.
- The LAPS TO FLAG number takes the lap-count pill's colour: green when the
  count is sure, yellow when an extra lap is possible (red if the tank
  cannot hold it), grey while it is too early to tell. Like the pill, it
  used to turn grey before your last stop.

## 3.0.1 — 2026-12-14

- The lap-count pill keeps one colour per word: `LAP COUNT SURE` is always
  green, the `EXTRA LAP …` pills always yellow (red only when the tank
  cannot hold the extra lap), `TOO EARLY TO TELL` grey. It used to take the
  advice band's colour, so a sure lap count turned grey before your last
  stop.

## 3.0.0 — 2026-12-14

**The overlay fills the dash screen.**

- Opens fullscreen on the smallest display — the 1024x600 dash screen —
  edge to edge, over its taskbar, with no title bar. `"screen": "saved"`
  opens where you last left it instead, and `"fullscreen": false` gives a
  normal window. With a single display it never goes fullscreen.
- Bigger text there: 15% larger, no caption under 12 pt (it was 9), with
  tighter gaps to make the room.
- Shorter labels, so the type can be big: `NEXT STOP` and `FULL TANK + 1
  MORE`, `IN THE PITS` and `IN TANK 63%`, `NEED TO FINISH`, `MAYBE ONE MORE
  LAP`, `LAP COUNT SETTLED`, `TOO EARLY TO CALL`, `TYRE CHANGE` / `NO TYRE
  CHANGE` with `+13s` and `T TO SWITCH` or `PIT MENU`, `PRACTICE`, and
  `LANE 29s` (where it came from is in the console).
- Bright colours only, for the dash screen's cheap panel: white and
  light-grey text instead of muted grey, pills in solid colour with dark
  text, and stronger red / green / yellow in the gauges.
- The coloured bars along the left edge of the fill card, the last-stop
  fill and the title bar are gone.
- The strategy card shows the stops for three ways of driving -
  `FLAT OUT 2 STOPS`, `SAVE 1 LAP 2 STOPS`, `SAVE 2 LAPS 1 STOP` (a stint), lit blue where saving takes a
  stop away. The console adds the burn per lap for each.
- The fastest of the three is the solid blue cell, and the pill above the
  burn gauge names it: `FASTEST: SAVE 2 LAPS -30s` or `FLAT OUT IS FASTEST`.
  It weighs the lap time saving costs against the stops it takes away; the
  burn gauge only asks you to save when saving is fastest. What saving
  costs is the new setting `fuel_save_cost`: 0.08 s a lap per 1% less
  burn (5% = 0.4 s a lap), from published lift-and-coast guidance until
  you time your own.
- The finishing lap number at the end of the timeline no longer runs off
  the screen, and the EXTRA LAP percentage no longer runs over the bottom
  of its cell.
- The title bar says `PITLANE 29s` (was `LANE 29s`).
- The lap-count pill in the title bar says what it is about:
  `LAP COUNT SURE`, `EXTRA LAP UNLIKELY`, `EXTRA LAP POSSIBLE`,
  `EXTRA LAP 50/50` and `TOO EARLY TO TELL` (were `SETTLED`, `LIKELY`,
  `MARGINAL`, `COIN FLIP` and `EARLY`).
- A warning too long for the status strip is cut with "…" instead of
  running off the edge. The leader warning reads "leader's stops unsure
  (assuming 0) - press L to set".
- **Removed: the details view (`d`).** What it showed — pace, fuel ratio,
  refuel rate, where the lane and tyre times came from, the leader's stops —
  is in `run.bat --console`, which now also names the tank a car without
  virtual energy is planned on (`Tank 63 L (car)`).
- The version is shown (`--version`, window title, console, race log, manual).
- This changelog.

## 2.6.1 — 2026-12-14

- Quitting saves only the window position and confidence level to your
  settings file. It used to write every setting, freezing the defaults of
  the day into it — the tyre time stayed at 12 s after the default became 13.
- A settings file that cannot be read (a typo mid-edit) is left alone rather
  than replaced.

## 2.6.0 — 2026-12-14

- A tyre change of four tyres is charged 13 s, as timed in the game (was the
  published 12 s).
- The pit lane is timed from the pit entry when the lap into the pits was
  more than 10 s slow — a pause, a spin, crawling while setting up the stop.
  At Silverstone such an in-lap made a 116 s "lane" that was thrown away.
- The race log notes what each stop measured (standing still, fuelling, the
  tyre part) and what the lane came to, with why a figure was not kept.

## 2.5.0 — 2026-12-14

- The title bar shows only a measured fuel ratio (`RATIO 0.99`, or `RATIO
  0.99 BURN`). The pit menu's figure is no longer shown beside it in yellow:
  nobody sets the ratio, it follows the driving.

## 2.4.0 — 2026-12-13

- When the pit menu cannot be read, `t` steps none → 4 tyres → 2 tyres →
  none. Two tyres are charged 5 s and are not learned as a full change.

## 2.3.0 — 2026-12-13

- Tyres at the next stop are read from the game's pit menu; the tile says
  where the call came from and `t` only stands in when the menu cannot be
  read. One or two tyres cost 5 s. The menu is only ever read, never changed.
- `discover` prints the pit menu pages in full, with any repair or damage
  fields, and saves a copy under `dump/`.

## 2.2.0 — 2026-12-13

- Tyre stops are planned as the fuelling first, then the tyre change
  (12 s for four), not the longer of the two. The learner keeps the tyre
  change itself, not the whole stop; old whole-stop figures are ignored.
- A third tile always states the tyre plan, with how to change it.
- The fuel-save pill reads `SAVE FUEL TO SKIP 1 STOP`.
- The docs no longer call the fuel ratio a setting.

## 2.1.0 — 2026-12-13

**Glanceable redesign.**

- The strategy card is drawn: a now-to-flag timeline with a pin per stop,
  and a burn gauge — target per lap, last lap as a needle, UNDER / OVER.
- The title bar shows the fuel ratio the car actually runs at.
- The bottom bar is a taller three-zone gauge with absolute lap counts:
  `n LAPS IF LEADER Xs LATER / EARLIER`. The leader-later/earlier tiles are
  gone; `COIN FLIP` replaces `KNIFE EDGE`.
- All overlay text in capitals, units excepted. Bigger type throughout.

## 2.0.0 — 2026-12-13

**Strategy card and redesign, from the Watkins Glen race.**

- The strategy card: pit stops left, whether a fuel save of at most two laps
  a stint takes a stop away (lit blue, with the burn to drive to), and what
  to fill to at the last stop.
- The last stop always gets its odds, however far out.
- From pit entry to pit exit the plan made on the way in is held.
- Lane and tyre times are learned from your own stops and remembered per
  track and class in `learned.json`: measured beats the table beats config.
- New look: a fill card naming the stop, the strategy card, tiles, the
  advice band and the bar; Bahnschrift for numbers.

## 1.14.0 — 2026-12-13

- Every stop to the flag is charged, not just the next one.
- `t` plans tyres at the stops ahead, learned from your own tyre stops.
- A garage refill is no longer learned as a refuel rate.
- Leader stops: a zero energy reading is no reading; a new session clears
  the old one's stops; leaving the garage and penalties are not stints.

## 1.13.2 — 2026-09-18

- LMP2 (non-ELMS) tank corrected to 63 L, as the car itself reports.
- A tank that changes size once the car has been round raises a warning.

## 1.13.1 — 2026-09-18

- The race log records the car class and which tank each plan used.

## 1.13.0 — 2026-09-18

- LMP2 and LMP3 tank sizes are known from the class; nothing to configure.

## 1.12.0 — 2026-09-18

- Tank sizes per class (`tank_capacities`), and the tank used is named.

## 1.11.1 — 2026-09-18

- LMP2 checked against a real Monza session. Without a known tank size the
  plan is in percent of the tank (`% TANK`), never mislabelled as litres.

## 1.11.0 — 2026-09-18

- LMP2 and LMP3 run too, planned in litres instead of virtual energy.

## 1.10.1 — 2026-09-18

- LAPS TO FLAG shows the lap count the fuel is taken for, matching the
  headline, with the likely count named beside it.

## 1.10.0 — 2026-09-18

- A PDF manual, built from the real overlay's screenshots.

## 1.9.2 — 2026-09-18

- After the last stop, no pit lane is charged any more: LAPS TO FLAG read
  one short for the whole final stint.

## 1.9.1 — 2026-09-18

- Three biases that predicted the flag early are fixed: the lap fraction
  over the median pace, no lane charged when no stop is made, and the lane
  as time lost rather than time spent.

## 1.9.0 — 2026-09-18

- The game's own pit stop counts and lap estimate are used.

## 1.8.1 — 2026-09-18

- REST field names pinned to what a real 36-car session serves.

## 1.8.0 — 2026-09-18

- The leader's remaining stops are read from their own energy, so the
  odds no longer carry a blanket coin flip.

## 1.7.0 — 2026-09-18

- Keeps planning once the race clock has run out.
- The laps tiles count crossings; `TO FINISH - NEED` once the tank reaches
  the flag; the lane time is always on screen.

## 1.6.0 — 2026-09-18

- The window takes an eighth of its monitor (905x509 on 1440p), and the
  gaps scale with the text.

## 1.5.0 — 2026-09-18

- Pit lane times and the leader's unknown stops are in the odds.
- The race log: one line every two seconds of what each plan was built from.
- `L` pins the leader's remaining stops.

## 1.4.0 — 2026-09-18

- The pit lane time comes from the track's lane length, not one config
  figure.

## 1.3.0 — 2026-09-18

- Fill levels are whole numbers, rounded up; laps to the flag to a tenth.

## 1.2.0 — 2026-09-18

- Two-column layout for a monitor of its own; no translucency.

## 1.1.0 — 2026-09-18

- The window is sized from its display and drawn in real pixels.

## 1.0.1 — 2026-09-18

- Two resource leaks fixed (a test's config file, the REST probe's HTTP errors).

## 1.0.0 — 2026-09-18

- First version: the level to fill to at the next stop in a timed,
  multi-class Le Mans Ultimate race, covering any chance of an extra lap.
