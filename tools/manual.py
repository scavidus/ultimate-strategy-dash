"""Build docs/Ultimate-Strategy-Dash-Manual.pdf.

    python tools/manual.py

Screenshots come from `tools/shots.py`, which has to run on Windows. This
does not: it reads the PNGs that are already in docs/, so the manual can be
rebuilt anywhere after a text change.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from minipdf import Pdf                                           # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from usd import __version__                                   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOCS = os.path.join(ROOT, "docs")
OUT = os.path.join(DOCS, "Ultimate-Strategy-Dash-Manual.pdf")

INK = (0.05, 0.09, 0.16)
QUIET = (0.35, 0.37, 0.40)


# Screenshots are set a little narrower than the text column: at full width
# one is a third of a page, which leaves an image stranded on a page of its
# own whenever it does not quite fit under the paragraph that introduces it.
SHOT_WIDTH = 415.0


def shot(pdf: Pdf, name: str, caption: str, width: float = SHOT_WIDTH) -> None:
    path = os.path.join(DOCS, name)
    if os.path.exists(path):
        pdf.image(path, caption, max_width=width)
    else:
        pdf.para(f"[{name} missing - run tools/shots.py on Windows]",
                 "F3", 9, QUIET)


def cover(pdf: Pdf) -> None:
    pdf.space(10)
    pdf.line("ULTIMATE STRATEGY DASH", "F2", 28, INK)
    pdf.space(6)
    pdf.line("When to pit, and how much fuel to take", "F1", 14, QUIET)
    pdf.space(4)
    pdf.line("A manual, and the reasoning behind the numbers", "F1", 14, QUIET)
    pdf.space(24)
    shot(pdf, "overlay.png", "Le Mans Ultimate: a level to fill to.", width=400)
    shot(pdf, "raceroom.png", "RaceRoom: litres to add.", width=400)
    pdf.space(4)
    pdf.rule()
    pdf.para("For timed races in Le Mans Ultimate and RaceRoom. Reads the "
             "game, does the arithmetic, and tells you the lap to pit on and "
             "the number the pit menu asks for.", "F1", 11)
    pdf.para(f"Version {__version__}, built {time.strftime('%d %B %Y')}. "
             "What changed in each version: Ultimate-Strategy-Dash-Changelog.pdf, beside "
             "this manual.", "F3", 9, QUIET)


def what_it_does(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("What it does", 18, top=0)
    pdf.para(
        "A timed race does not end when the clock reaches zero. It ends when "
        "the OVERALL leader next crosses the start/finish line after that "
        "moment, and every other car is shown the flag at its own next "
        "crossing. In a RaceRoom race of \"time + 1 lap\" the leader has one more "
        "lap to go after that. So the only quantity that decides your fuel load is:")
    pdf.space(2)
    pdf.line("how many more times will I cross the line?", "F2", 12,
             (0.12, 0.22, 0.34), indent=14)
    pdf.space(8)
    pdf.para(
        "That is an integer, and it flips on a knife edge. If the leader takes "
        "the flag two seconds before you reach the line, you are done. If they "
        "take it two seconds after you crossed, you have a whole extra lap to "
        "cover - and if you did not fuel for it, you will not finish it.")
    pdf.para(
        "This app works that integer out from live telemetry, twice a "
        "second, and turns it into the fuel to take at the stop. It also tells you how "
        "close to the knife edge you are, because at the last stop that "
        "matters more than the number itself.")

    pdf.subheading("The two games")
    pdf.para("The dash finds whichever game is running by itself. The strategy "
             "is the same for both; what differs is what each game tells, and "
             "what its pit menu asks for.")
    games(pdf)

    pdf.subheading("What it does not do")
    pdf.bullet("It does not touch the game. Setting the fuel in the pit "
               "menu is still yours to do.")
    pdf.bullet("It does not drive. Lift-and-coast, saving, and when to come "
               "in are your calls; it tells you what they cost.")
    pdf.bullet("It will not guess. When it has not got the data it says what "
               "it is waiting for, and shows nothing else.")


GAMES = [
    ("", "Le Mans Ultimate", "RaceRoom"),
    ("Read through", "its REST API", "its shared memory"),
    ("To install", "nothing", "nothing"),
    ("Planned in", "%VE; litres for LMP2 and LMP3", "litres; %VE for a car that has it"),
    ("The fill is", "the level to fill TO", "the litres to ADD"),
    ("\"Time + 1 lap\"", "-", "yes"),
    ("Obligatory stop", "not read", "pit window, tyres, minimum time"),
    ("Fuel at the start", "START WITH, before you press Drive", "START WITH, on the setup screen"),
    ("The leader's stops", "from their own energy", "reasoned from your tank"),
    ("Tyres to change", "from the pit menu", "from the pit menu, once you ask for the pits"),
    ("Repair time", "yes", "not given by the game"),
    ("Rain", "yes", "not given by the game"),
]


def games(pdf: Pdf) -> None:
    """The two games side by side."""
    from minipdf import wrap
    for n, row in enumerate(GAMES):
        cells = [wrap(text, "F2" if not n or not i else "F1", 9.5, 175)
                 for i, text in enumerate(row)]
        pdf.need(12.5 * max(map(len, cells)) + 4)
        top, low = pdf.y, pdf.y
        for i, lines in enumerate(cells):
            pdf.y = top
            for text in lines:
                pdf.line(text, "F2" if not n or not i else "F1", 9.5,
                         INK if not n or not i else (0, 0, 0),
                         indent=(0, 110, 295)[i])
            low = min(low, pdf.y)
        pdf.y = low
        pdf.space(2)


def installing(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("Installing it", 18, top=0)
    pdf.para(
        "Everything runs on the PC you play on: it cannot watch the game from "
        "another machine. There is nothing to install in either game.")

    pdf.subheading("1. Install Python (once)")
    pdf.para("https://www.python.org/downloads/windows/", "F2", 10)
    pdf.para("On the FIRST screen of the installer, tick \"Add python.exe to "
             "PATH\". Nothing else to install - the app has no other "
             "dependencies.")

    pdf.subheading("2. Check it can see the game (once)")
    pdf.para("Start your game and get into a RACE session - on track, engine "
             "running. Alt-tab out, then double-click:")
    pdf.para("discover.bat", "F2", 10, indent=14)
    pdf.para("It writes discover.txt. Open it and look for the part of your "
             "game:")
    pdf.bullet("Le Mans Ultimate: == LMU REST API ==, with \"reachable : True\" "
               "and a list of endpoints. Under == LMU shared memory == it says "
               "\"validation: PASS\" only if you installed the plugin, which is "
               "optional.")
    pdf.bullet("RaceRoom: == RaceRoom shared memory ==, with \"validation: "
               "PASS\" and your track, fuel and the number of cars.")
    pdf.para("The game you are not running reads as not available. That is "
             "fine.")

    pdf.subheading("3. Rehearse (before you need it)")
    pdf.para("practice.bat", "F2", 10)
    pdf.para(
        "Runs a simulated 6-hour race at Le Mans at 120x, joining about 30 minutes "
        "from the end with roughly five laps of energy left, so the last stop "
        "is a live decision from the first frame. No game required. The window "
        "is marked PRACTICE in red while it runs, so it "
        "cannot be mistaken for a live session, and practice settings are "
        "never written to your config. It is in %VE, as a Hypercar or LMGT3 is; "
        "in RaceRoom the same calls are in litres.")

    pdf.subheading("4. Race with it")
    pdf.para("Ultimate Strategy Dash", "F2", 10)
    pdf.para(
        "That is the shortcut make-shortcut.bat puts on the desktop and in the "
        "Start menu; run it once, and again after moving the folder. It opens "
        "no terminal. If the dash stops on an error it says so in a box, and "
        "the details are in app.log, beside the config file.")
    pdf.para(
        "When it opens, the dash looks on GitHub for a newer version. If there "
        "is one the waiting screen offers it: DOWNLOAD fetches the zip with "
        "your browser. Close the dash and copy what is in the zip over its "
        "folder; your settings are kept. \"check_updates\": false in the "
        "config file switches it off.")
    pdf.para(
        "Start it any time; on the grid is fine. At a track where you raced "
        "before in that class the plan is there at once; in Le Mans Ultimate "
        "many tracks also have a built-in burn. It says BURN FROM EARLIER RACES "
        "until your own first full lap has been measured. Your own laps then "
        "take over step by step, completely by the sixth, or at once when you "
        "are saving:")
    shot(pdf, "manual-grid.png",
         "On the grid at Spa in Le Mans Ultimate, 65 minutes to go, nothing "
         "driven yet.")
    pdf.para(
        "At any other track Le Mans Ultimate says what it expects your car to "
        "burn, and the dash takes that: GAME'S ESTIMATE. Without any of these, "
        "as at a new track in RaceRoom, "
        "the dash has to see about a lap and a half, and says what it is "
        "waiting for:")
    shot(pdf, "manual-waiting.png",
         "Before it has learnt enough. It names what is missing rather than "
         "inventing a number.")
    pdf.para(
        "The dash opens in a window, at an eighth of the monitor's area: the "
        "first time in the middle of your main display, after that where you "
        "last left it. If you have a separate dash screen, put \"screen\": "
        "\"smallest\" in the config file. The dash then fills your smallest "
        "display, covering its taskbar, with the layout scaled to fit; with "
        "\"fullscreen\": false as well it is a normal window there. If you would rather run it over "
        "the game, use windowed or borderless mode - an always-on-top window "
        "cannot draw over exclusive fullscreen.")


def lemans(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("In Le Mans Ultimate", 18, top=0)
    pdf.space(6)
    shot(pdf, "overlay.png",
         "The last stop of a race in an LMGT3: fill to a level, in %VE.")
    pdf.bullet("The fill is the level to fill TO, as the pit menu asks: in %VE "
               "for Hypercar and LMGT3, in litres for LMP2 and LMP3.")
    pdf.bullet("The leader's stops are worked out from their own energy, which "
               "the game gives for every car.")
    pdf.bullet("The last fill also allows for what the thirstiest tenth of your "
               "class burns, if that is more than your own.")
    pdf.bullet("Tyres and repairs are read from the pit menu at any time, and "
               "the repair takes the time the game says.")
    pdf.bullet("Rain is in the plan: wet and dry laps are kept apart, lap time "
               "and burn both. On a drying track the rest is planned dry, so "
               "the fill is enough for dry laps. In a race that has been mostly "
               "dry, rain is planned to last half an hour. A wet track usually "
               "gets quicker, so an extra lap is more often possible there "
               "than in the dry. When to change to wet tyres or back is up to you.")
    pdf.bullet("An obligatory stop, its window or a minimum stop time is not "
               "read. Watch those yourself.")

    pdf.bullet("Until you press Drive the dash says START WITH: the whole race "
               "and any likely extra lap, or a full tank. In litres, or in %VE. "
               "From your own earlier races there, else from the burn and lap "
               "time the game gives for your car, with 15% more burn.")

    pdf.subheading("The fuel ratio")
    pdf.para(
        "It is not something you set the plan with. It is the fuel the car "
        "burns for each % of virtual energy, and it follows your throttle use "
        "and driving style. The app measures it all the time, and every litre "
        "figure uses that. The dash only tells you when to act: SET RATIO "
        "0.99, when the next stint would run out of fuel before energy. The "
        "console (run.bat --console) says where the figure came from: "
        "telemetry and observed are good, inferred is a guess from the tank "
        "size. The %VE you type into the pit menu never depends on it.")

    pdf.need(320)
    pdf.subheading("LMP2 and LMP3")
    pdf.para(
        "They have no virtual energy, so the whole race is planned in litres: "
        "same maths, same rules, different unit.")
    shot(pdf, "manual-litres.png",
         "Fill to 26 litres, which is 34% of a 75 litre tank.")
    pdf.para("The tank size is read from the game. When it gives none, the "
             "class name decides:")
    pdf.para("LMP2  75 L    LMP2_ELMS  75 L    LMP3  100 L",
             "F2", 9.5, indent=14)
    pdf.para(
        "The Tank line of the console says (car) when the game gave it. If it "
        "does not and the size is wrong, or the app does not know your class, read the figure off the car's garage screen "
        "and put it in the config, keyed by any part of the class name:")
    pdf.para('"tank_capacities": {"LMP2 Pro": 70.0}', "F2", 9, indent=14)
    pdf.para("Without a size it plans in PERCENT OF THE TANK, labelled % TANK "
             "and never L.")

    pdf.subheading("Optional: the shared memory plugin")
    pdf.para(
        "Only needed if the REST API does not report your energy; discover.bat "
        "will have told you. Copy rFactor2SharedMemoryMapPlugin64.dll into:")
    pdf.para("...\\steamapps\\common\\Le Mans Ultimate\\Plugins\\", "F2", 9.5,
             indent=14)
    pdf.para("A known-good copy ships with CrewChief under CrewChiefV4\\"
             "plugins\\rFactor 2\\Bin64\\Plugins\\, or from "
             "github.com/TheIronWolfModding/rF2SharedMemoryMapPlugin")
    pdf.para("Then in ...\\Le Mans Ultimate\\UserData\\player\\"
             "CustomPluginVariables.JSON:")
    pdf.para("\"rFactor2SharedMemoryMapPlugin64.dll\": { \" Enabled\": 1, "
             "\"EnableDirectMemoryAccess\": 1 }", "F2", 9, indent=14)
    pdf.para("Restart the game. (Yes, the space before \"Enabled\" is real.)")


def raceroom(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("In RaceRoom", 18, top=0)
    pdf.space(6)
    shot(pdf, "raceroom.png",
         "The only stop of a race: litres to ADD, as RaceRoom's pit menu asks.")
    pdf.bullet("The fill is the litres to ADD. Enter those, not the game's own "
               "Safe, Normal or Risky: they are other things than SAFE and "
               "RISKY here, and Normal left 2.4 laps of fuel at the flag in one "
               "race and 3.5 in another. In the pits the dash shows the level, "
               "as that is what you see rising.")
    pdf.bullet("Most cars are planned in litres, with the tank size the car "
               "itself reports. A car with virtual energy is planned in %VE.")
    pdf.bullet("Races against the clock, \"time + 1 lap\" included. A race over a "
               "number of laps is not planned, and the dash says so.")
    pdf.bullet("The game does not give the others' fuel. When a tank does the "
               "whole race for a car like yours, the leader is taken not to "
               "stop, with a 5% chance that they do. Otherwise one more stop "
               "is a coin flip in the odds.")
    pdf.bullet("Rain and the time a repair takes are not given either, so they "
               "are not in the plan.")

    pdf.need(300)
    pdf.subheading("Before the start")
    pdf.space(4)
    shot(pdf, "manual-start.png",
         "START WITH, on the race's setup screen.")
    pdf.para(
        "The fuel for the whole race and an extra lap that may come, or a full "
        "tank when the race takes more: starting heavier beats refuelling. It "
        "uses your burn and lap times from earlier races at that track in that "
        "class. Before your first race there, four laps of practice do. On "
        "the grid the plan is there too, from those same races.")

    pdf.need(300)
    pdf.subheading("An obligatory stop")
    pdf.space(4)
    shot(pdf, "manual-window.png",
         "The pit window in green on the timeline, and the tyres still to be "
         "marked.")
    pdf.para(
        "The pit lap stays inside the game's pit window, with 30 seconds to "
        "spare, also when the tank would do the whole race. The stop only "
        "counts with two tyres changed, or four when the game asks for four: "
        "SET 2 TYRES stays on the fill card until they are marked in the pit "
        "menu, and turns red on the lap to pit. That menu can only be read once "
        "you have asked for the pits. When the tank already does the race it "
        "says CHANGE 2 TYRES, NO FUEL TO ADD.")
    pdf.para(
        "When the race sets a minimum pit stop time, PIT EXIT OPENS IN counts it "
        "down. The crew lets you go before it is over: be at the end of the "
        "pit lane when it says LEAVE NOW.")
    pdf.para(
        "Everybody has to make that stop, so the ones still to come are "
        "counted as certain. The flag goes to whoever leads once all have "
        "stopped.")


def reading_it(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("Reading the display", 18, top=0)
    pdf.space(6)
    shot(pdf, "manual-split.png", "")
    pdf.para(
        "The number to read is the big one: how many laps until you pit, with "
        "the lap that is beside it. Under it, the burn that gets you there "
        "and what comes after. White is a lap you reach as you are driving "
        "now; blue, SAVE FUEL - PIT IN, one that takes some saving. On the "
        "lap itself it reads PIT THIS LAP.")
    pdf.para(
        "Beside it is what to take at that stop, exactly as your pit menu asks "
        "for it. In Le Mans Ultimate THEN FILL TO: the level you leave the "
        "pit stall with, in %VE or litres, and NOT the amount to add. In "
        "RaceRoom THEN ADD: the litres to put in.")
    pdf.para(
        "Whole numbers, always rounded UP. The menu takes whole numbers, and "
        "a level rounded to nearest would hand back 81 on 81.4 - a fill that "
        "is short by design.")

    pdf.para(
        "It is worked out for the stop on the lap in the goal, so an open pit "
        "window does not move it. With more than one stop to go the next is a "
        "full tank, and the line under it gives the last: LAST STOP: 62% ON LAP "
        "70. While the flag is too far off to call it is tagged ESTIMATE. "
        "What to take if you came in this lap is the second tile. In the pits, "
        "the plan made on the way in is held until you leave.")

    pdf.subheading("SAFE and RISKY")
    pdf.para(
        "Beside each stands how many laps from now it gets you. "
        "SAFE covers one more lap than expected. RISKY covers exactly the "
        "expected count and nothing more. Both are shown only while the chance "
        "of that extra lap is 5% or less, which is when the gamble is a real "
        "option. Above that you get SAFE alone - the app is not going to offer "
        "you a bet it thinks you lose one time in five. Both are for the "
        "hardest five laps in a row you have driven in the race, plus 4%, so "
        "that pushing after the stop does not run you dry.")
    shot(pdf, "manual-safe.png",
         "A coin flip on the lap count: RISKY is withheld and only the safe "
         "level is offered.")

    pdf.subheading("The goal, and saving fuel to reach it")
    shot(pdf, "manual-save.png",
         "One stop, on a lap that takes some saving: blue, with the burn to "
         "stay under. The last lap was over it, so the marker sits in the red.")
    pdf.bullet("The timeline - "
               "a line from NOW to the chequered flag with a PIT box at the "
               "latest lap each stop can come. Green is your next pit window: "
               "stop on any of those laps and it costs no extra stop. The "
               "green numbers are the lap it opens and the last lap to come "
               "in. With no stop left, the whole line is green when your fuel "
               "reaches the flag.")
    pdf.bullet("How to drive is on that line, for this stint and the next: "
               "PUSH - no need to save, even at your hardest five laps plus "
               "4%. HOLD - the plan holds at the burn you are on, but pushing "
               "harder could cost a stop. SAVE - save fuel, to the burn under "
               "the goal. The number beside it is the laps left in this stint, "
               "to a tenth, and all the laps of the next. It is about fuel only, not tyres or traffic, and "
               "the next stint's word is a forecast.")
    pdf.bullet("The lap already holds the saving. The dash never asks for a "
               "number of laps to save. It plans a save only when that takes "
               "a stop away and is faster: the lap time it costs against the "
               "stop. Saving costs 0.1% of your lap time for each 1% less "
               "burn: in a GT3 0.11 s a lap at Monza, 0.24 at Le Mans. Measured "
               "in Le Mans Ultimate between stints of the same driver, and "
               "used in RaceRoom too. fuel_save_cost sets your own, in "
               "seconds. A save that "
               "removes your last stop reads NO STOP IF YOU SAVE, in blue. "
               "It has to win 8 seconds even if saving costs 15% "
               "more, and leave no more than three stops: further from the "
               "flag, just drive.")
    pdf.bullet("In Le Mans Ultimate it also says what to set as Save Target on "
               "the car's fuel page: SAVE TARGET +1 in a box in the big panel, with the laps that page then shows (NONE: it gets you there without one), for the "
               "fuel-saving lights. The game's step gets you there with an "
               "empty tank, the dash's figure keeps 1 L or 1% VE: stay a "
               "little on the saving side of the lights. Is the usage on the "
               "fuel page clearly higher than the dash's, go one step up. No "
               "step is shown when none gets you there. A sound tells you when "
               "it changes: two rising tones for a higher step, two falling ones "
               "for a lower (save_target_volume, 0 is off).")
    pdf.bullet("Never more than three laps extra out of a tank "
               "(fuel_save_max_laps), as LMU's own Save Target does at +3: laps on what a tank normally "
               "lasts. Counted from the burn of the moment, as it once was, "
               "every lap you saved moved the target further away.")
    pdf.bullet("What you normally burn is worked out by the dash: the "
               "highest steady burn of each earlier session at that track in "
               "that class. Until it has three, the figure built in for the "
               "track counts as one more: in Le Mans Ultimate there is one for "
               "27 combinations of track and class. Events at double or triple "
               "fuel use are told apart by what you are burning. On a track "
               "neither knows, LMU's own expected burn is used; without "
               "that no saving is asked for until you have driven a session "
               "there.")
    pdf.bullet("The burn gauge - small, in the goal's top right corner. "
               "On the left your last clean lap, on the right "
               "how far that is off the target. On the line under them the "
               "white square is that lap and the white mark the target: left of "
               "it, in the green, is good; right, in the red, is too much. "
               "The target's figure is in the same panel: BURN 2.96 OR LESS, "
               "with what a save wins: SAVES A STOP, 50 S. On PUSH the figure "
               "is left out until you come within 2% of it.")
    pdf.bullet("On the last stint, with more aboard than you need, the figure is "
               "what to aim for: AIM FOR 3.40 A LAP. While an extra lap could "
               "still come, that lap stays covered. Once the lap count is certain "
               "- no extra lap even if you get 4% quicker - it takes you to the "
               "line with 1 L or 1% VE left. Not in the wet. With more left than you can burn it says FUEL TO SPARE.")
    pdf.bullet("With a stop to come, the target is the most you can burn and "
               "still make the lap in the goal. "
               "On the last stint the line is the most you can burn a lap "
               "and still reach the flag. If the average of "
               "your last three laps (six where the game gives fuel in steps) "
               "would leave less than 0.3 L or 0.3% VE, the goal turns red and "
               "reads SAVE FUEL TO THE FLAG, and "
               "the line at the top gives both figures. "
               "The gauge is in the unit of what runs out first this stint: "
               "a bare 3.10 is %VE, 3.05 L is fuel. A car planned in litres always "
               "has the L. In a car with virtual energy an L means the fuel "
               "goes first. When the pit "
               "menu's fuel ratio is below what the car burns per 1% of "
               "energy by 0.5% or more, a yellow pill in "
               "the fill panel reads SET RATIO, with the lowest "
               "setting that keeps energy the limit.")
    shot(pdf, "manual-projected.png",
         "Two stops, neither avoidable. The first is a full tank; what the "
         "last needs is under it, and firms up as the race goes on.")
    pdf.para(
        "In the pits the plan made on the way in stays put - fill to that, "
        "with what is in the tank now underneath it. The big number counts the "
        "stop down. At Watkins Glen the "
        "call changed four times with the car in the box; it no longer can.")
    shot(pdf, "manual-pits.png",
         "IN THE PITS: held from pit entry to pit exit.")

    pdf.subheading("The four tiles")
    pdf.bullet("26.4 LAPS TO FLAG - the distance left, the rest of the lap "
               "you are on included. It is the likely count. When an "
               "extra lap is possible, that count is named under it, as in "
               "\"9.0 IF EXTRA LAP\". "
               "Every lap count is the distance left, to a tenth; lap "
               "numbers, as in LAP 43, are whole.")
    pdf.bullet("IF YOU STOP NOW (SAFE) - what to take if you came "
               "in this lap instead of on the lap in the goal. SAFE: it "
               "covers an extra lap too. Without that word it does not.")
    pdf.bullet("9.9 LAPS OF VE (or FUEL) LEFT IN CAR - in its place once there is "
               "no stop left: whichever runs out first, and how "
               "far it takes you from here, counted the same "
               "way as LAPS TO FLAG, the lap you are on included. More fuel "
               "than flag means you make it. Green: a lap or more to spare. "
               "Yellow: you make it with less than that. Red: up to a lap "
               "short, so save or stop.")
    pdf.bullet("IN THE TANK and LEFT AT THE FLAG - with no stop left, in "
               "place of the laps (the goal has them) and the tyres. Left at "
               "the flag is green when you make it, yellow when an extra lap "
               "is possible and you would not make that, red when you do not "
               "make the flag. The figure for the extra lap is under it, from a "
               "chance of 1%.")
    pdf.bullet("+13s 4 TYRES (or +5s 2 TYRES) or NO TYRE CHANGE - whether the stop is planned "
               "with a tyre change, and what that adds to it: two tyres take 5 s "
               "in Le Mans Ultimate and 15 s in RaceRoom. Read "
               "from the game's pit menu, so set tyres there as usual. TYRES "
               "> NOT READ means the menu could not be read, and no tyres "
               "are planned.")
    pdf.bullet("+30s REPAIR IF 1.2s A LAP SLOWER, or NO DAMAGE - what the "
               "repair adds to the next stop, in yellow, and from what loss of "
               "pace it wins that back. NO REPAIR > CAR "
               "DAMAGED means the pit menu is set to leave the damage. "
               "RaceRoom does not give repair times: DAMAGE > NOT READ.")

    pdf.subheading("The bar along the bottom")
    pdf.para(
        "How likely one lap more or one lap fewer is. The "
        "marker is you, with the laps you are expected to run on it. The "
        "captions underneath give the seconds it takes: "
        "\"IF LEADER 185s EARLIER\" on the left, \"IF "
        "LEADER 25s LATER\" on the right. It reads as a number "
        "line: fewer laps to the left, more to the right.")
    pdf.bullet("The middle, green - the lap count is sure.")
    pdf.bullet("Towards the right (+1 LAP), by yellow to red - the likelier an "
               "extra lap. A 4% chance is a fifth of the way out, 50/50 is in "
               "the red.")
    pdf.bullet("Towards the left (-1 LAP), grey - the likelier the race ends "
               "a lap sooner. That costs you spare fuel, nothing worse.")
    pdf.bullet("The colour shades from one to the other: nothing changes at "
               "any one point.")
    pdf.para("The bar and the words under its middle come from the same odds, "
             "so they always agree, and the marker has the words' colour, as "
             "has LAPS TO FLAG. Until the lap count can be "
             "called the bar is grey, with LAP COUNT ESTIMATED under it. When you "
             "lead, the race ends on your own flag and the bar says so; a "
             "line crossed just before the clock runs out is still a lap "
             "more, so the odds stay on.")
    pdf.para("Practice and qualifying end on the clock, not on a leader: the "
             "lap you are on when it runs out is your last. The lap count is "
             "called from up to 80 laps out there, and the captions speak of "
             "you: IF YOU GAIN 40s. It assumes you keep driving; "
             "time in the garage comes off it.")

    pdf.subheading("One meaning per colour")
    pdf.bullet("GREEN - safe. The SAFE level, and a settled lap count.")
    pdf.bullet("YELLOW - a risk exists. The RISKY level, and the lap count "
               "while an extra lap is possible.")
    pdf.bullet("RED - danger. The tank cannot hold enough for the extra lap. "
               "The level is then tagged MAX: take it and save energy on "
               "track.")
    pdf.bullet("BLUE - strategy. A goal that depends on saving fuel.")
    pdf.para("White is a plain goal: you reach it as you are driving now.")

    pdf.subheading("The title bar")
    pdf.para(
        "Top right is the pit lane time in force, e.g. \"PITLANE 29s\"; "
        "the console says where it came from. If "
        "it turns yellow and says \"UNKNOWN TRACK\", the app fell back to the generic figure from your "
        "config and the stop is costed with a number that is not this "
        "circuit's - until your first stop there measures it.")
    pdf.subheading("How sure the lap count is")
    pdf.para(
        "In words, under the middle of the bar: LAP COUNT SURE, EXTRA LAP "
        "UNLIKELY (under 5%), EXTRA LAP POSSIBLE (under 35%) or EXTRA LAP "
        "50/50 - MAYBE ONE LAP LESS when there is 5% or more that the race "
        "ends a lap sooner, and LAP COUNT ESTIMATED while the flag is still "
        "far off. ENOUGH FOR EXTRA LAP, in green: no stop left, and the tank "
        "does the extra lap too.")

    pdf.subheading("When there is no stop left")
    pdf.para(
        "Once what is in the tank reaches the line, the question stops being "
        "\"what do I fill to\" and becomes \"does what I have get me there\". "
        "The headline changes with it, to what the rest of the race costs, "
        "for the likely lap count. While an extra lap has a chance of 1% or more, "
        "a second figure, as in IF 23.7 LAPS, says what that one would need.")
    pdf.para(
        "The last fill also takes an extra lap that the odds put at zero but "
        "within 10 seconds of possible: once the stop is made, nothing can "
        "be done about it any more.")
    pdf.para(
        "No stop is planned only for an extra lap with a chance of 5% or "
        "less: a stop costs half a minute. If that lap comes after all you "
        "have to save fuel, and the laps left are yellow to say so. Above "
        "5% it has to be covered, by saving a little or with a stop - but "
        "only on the last lap you can still stop on. Until then, up to 35%, the "
        "goal stays NO STOP, with the fallback under it: EXTRA LAP: PIT LAP "
        "35. The odds settle as the flag comes near. When a little saving "
        "reaches that lap for less than the likely stop costs, it is asked for "
        "early and kept up.")
    shot(pdf, "manual-finish.png",
         "NEED TO FINISH: what the run to the line costs and for how "
         "many laps that is, not a level "
         "to set in a pit menu you are not going to open.")
    pdf.para(
        "The last lap or two are run on a clock reading zero, which is normal "
        "- the race ends on the leader's next crossing AFTER the clock "
        "expires. The app keeps planning right through it.")

    pdf.subheading("After the flag")
    shot(pdf, "manual-flag.png",
         "Your place, with a gold, silver or bronze cup for the podium. With "
         "more than one class it is the place in yours. Under it how the race "
         "went: what was left, what the stops cost, your use a lap, and since "
         "when the lap count was right. The yellow line is what is most worth "
         "knowing; the rest is in the report (report.bat).")

    pdf.subheading("Everything behind the numbers")
    pdf.para("The overlay keeps its labels short so the type can be big. "
             "What the numbers were worked out from - pace, fuel ratio, refuel "
             "rate, where the lane and tyre times came from, the leader's "
             "stops - is printed by run.bat --console.")


def keys(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("Keys", 18, top=0)
    rows = [
        ("+  /  -", "Plan for a stop one lap later / earlier. The one you "
                    "will actually use."),
        ("[  /  ]", "Lower / raise the confidence level. It can only ever ADD "
                    "laps beyond the extra one, never argue one away."),
        ("l", "Pin the leader's remaining stops: auto, 0, 1, 2, auto. Not "
              "saved - it is a fact about this race."),
        ("drag", "Move the window."),
        ("q  or Esc", "Quit."),
    ]
    for key, what in rows:
        pdf.need(30)
        y = pdf.y
        pdf.line(key, "F2", 10, (0.12, 0.22, 0.34))
        pdf.y = y
        for i, ln in enumerate(
                __import__("minipdf").wrap(what, "F1", 10, pdf.text_width - 92)):
            pdf.line(ln, "F1", 10, indent=92)
        pdf.space(5)


def choices(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("The choices behind the numbers", 18, top=0)
    pdf.para("Each of these was arrived at the hard way, most of them by "
             "losing something in a race.")

    pdf.subheading("It plans in whatever limits the stint")
    pdf.para(
        "For most RaceRoom cars, and for LMP2 and LMP3 in Le Mans Ultimate, "
        "the tank is the limit and the whole plan is in litres. For a car with "
        "virtual energy - Hypercar and LMGT3 - every calculation is in %VE against a 100% tank, whatever the car. Litres are display "
        "only, worked out afterwards from the fuel ratio. This is why the headline "
        "number is never wrong when the fuel ratio is unknown - the fuel ratio does not "
        "enter into it.")
    pdf.para(
        "The maths is identical: it never knew which unit it was in, only that "
        "everything fed to it was in the same one. What comes out is in "
        "whatever that car's pit menu asks for.")

    pdf.subheading("The fuel ratio is measured, never configured")
    pdf.para(
        "Nobody sets it: it is the fuel the car burns per % of virtual "
        "energy, and it follows your throttle use and driving style. A fixed "
        "copy kept in a config file would be wrong as soon as you drove "
        "differently, and would silently scale every litre figure the app "
        "shows. So it is measured continuously from what the car reports.")

    pdf.subheading("The tank level is read from the game, not computed")
    pdf.para(
        "The fuel ratio only ever converts an AMOUNT of energy into litres. In "
        "both games what is in the tank right now is measured. In the console, \"=\" means "
        "the game reported the litres and \"~\" means they had to be derived.")

    pdf.subheading("The fill is worked out as a level, whatever the menu asks")
    pdf.para(
        "LMU's pit menu takes that level. RaceRoom's takes the litres to add, so "
        "there the dash takes off what you will arrive with. A level corrects "
        "itself: stay out a lap longer and arrive lower, and it still leaves "
        "you with what you need. In RaceRoom the litres to add go up with that "
        "lap, so look again before you enter them.")

    pdf.subheading("A fill covers any chance of an extra lap above 0%")
    pdf.para(
        "Not 5%, not 1% - any. Running dry on the last lap is the one outcome "
        "this app exists to prevent, and it is never worth the few seconds of "
        "pit time the extra energy costs. The confidence level can push the "
        "count higher still, if there is a real chance of TWO extra laps. It "
        "can never argue one away.")
    pdf.para(
        "That is for a stop you make anyway. A tank that already reaches the "
        "likely flag does not stop for a chance of 5% or less. In the three "
        "finished races logged from 23 September to 13 December 2026 the "
        "likely count was never a lap short at odds of 10% or less; in two earlier "
        "ones, logged with lap-count faults since fixed, it was. Three races "
        "is not many, so the chance and the extra lap's figure stay on "
        "screen.")

    pdf.subheading("It refuses to show a number it cannot stand behind")
    pdf.para(
        "\"Waiting for ...\" is a feature. So is refusing to plan "
        "on a race clock that is not counting down at one second per second - "
        "a wrong clock doubles the lap count while looking perfectly "
        "plausible, and that has happened.")


def assumptions(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("The assumptions, and where they can be wrong", 18, top=0)
    pdf.para(
        "Everything below is an estimate standing in for something the game "
        "does not tell us directly. They are listed with what they would cost "
        "if they are wrong, because that is the part worth knowing at the "
        "moment you set the fuel.")

    pdf.subheading("Your pace, and the leader's")
    pdf.para(
        "The median of recent clean laps, with in-laps, out-laps and anything "
        "more than 12% off the median thrown away. Lap times are also timed "
        "independently from the crossings, and if the game's own figure "
        "disagrees by more than 5% the timed one wins - a lap time in the "
        "wrong unit would otherwise halve or double every prediction.")
    pdf.para(
        "Before anyone has turned a clean lap it falls back to the game's own "
        "estimate for the circuit, marked with a \"~\". Where the game reports "
        "one figure for the whole session rather than one per car, it is used "
        "for your car only: on the grid this was checked against, that shared "
        "figure was a GT3 pace, and handing it to a Hypercar leader would move "
        "their flag by a minute over a stint.")

    pdf.subheading("How far round the lap each car is")
    pdf.para(
        "Time into the lap over that car's median pace. It used to be time "
        "into the lap over their LAST lap time, which pins at 1.0 for the "
        "whole of any lap slower than the one before it - the leader read as "
        "being AT the line with fifteen seconds still to run. That error only "
        "ever runs one way, so the flag came early and the lap count came out "
        "short. It cost a race.")

    pdf.subheading("The pit lane")
    pdf.para(
        "In Le Mans Ultimate it is measured for 20 layouts, from the stops of "
        "human GT3 drivers in 699 result files: 30s at Le Mans, 21 at Spa, 49 "
        "on Spa's endurance layout. A Hypercar loses about 2s more and "
        "an LMP2 about 4.5, which counts for your own car and for the others.")
    pdf.para(
        "Elsewhere, and in RaceRoom, it is worked out from the lane's length at the 60 km/h limit, plus 6.6s to "
        "slow down and 8.8s to get back up to speed. The app knows the lengths "
        "for Sebring, Spa, Le Mans, Imola, Sao Paulo, Fuji, Bahrain and "
        "Portimao and matches the track by name, however the game spells it.")
    pdf.para(
        "What goes into the plan is the time LOST, not the time spent: the "
        "lane replaces a stretch of circuit you would have driven anyway, "
        "about 7s of the 36 at Spa.")
    pdf.para(
        "Your own stops beat the table. Each one is timed from the line "
        "before it to the line after it, against the same laps at your pace, "
        "less the time standing still; what is left is the lane, as you drive "
        "it. It is remembered per track between races, in learned.json next "
        "to the config, and from your first stop at a track it is the figure "
        "in force.")
    pdf.para(
        "A track it does not recognise and has never measured falls back to "
        "pit_lane_loss from your config and says so in yellow. Adding the "
        "lane length under pit_lane_lengths fixes it from the start.")

    pdf.subheading("Whether the leader has to stop again")
    pdf.para(
        "This decides a whole lap of yours, so it is measured wherever the "
        "game allows. Le Mans Ultimate gives every car's energy. The app keeps an energy history for the five cars at the "
        "front - the flag goes to whoever is P1 at the END, which need not be "
        "whoever leads now - and works their burn out over their last five "
        "laps. Their tank against the run to the flag gives the answer with a "
        "margin in laps attached:")
    pdf.bullet("stops 0 energy (+2.4 laps) - they reach the flag on this tank.")
    pdf.bullet("stops 1 energy (-2.8 laps) - they cannot; one more stop.")
    pdf.bullet("stops 1? energy (-1.4 laps) - a little short: they may save "
               "their way there.")
    pdf.bullet("stops 0? guess - nothing to go by.")
    pdf.para(
        "RaceRoom does not give the others' fuel, so there it is reasoned:")
    pdf.bullet("stops 0 tank - a tank does the whole race for a car like yours, "
               "so the leader is taken not to stop, with a 5% chance of one.")
    pdf.bullet("stops 1 obliged - an obligatory stop they have yet to make. "
               "Certain.")
    pdf.para(
        "A leader who is a little short usually saves fuel instead of "
        "stopping. In 700 LMU race files nearly nine in ten did with 2% of "
        "their burn to save, half with 9%, and practically none over 15%. The "
        "odds use those figures. A guess is a coin flip on one more stop, and "
        "RISKY is then rarely offered. Press l if you can see the answer "
        "yourself.")

    pdf.page_break()
    pdf.subheading("The odds on the lap count")
    pdf.para(
        "The odds behind that call are a Monte Carlo - 1500 simulated races by "
        "default - over everything that can move the leader's flag relative to "
        "your crossing. Lap-time scatter is the small part. Other things move "
        "it by more, and they are sampled too:")
    pdf.bullet("Every stop's lane time, drawn around its figure with a 5s "
               "spread. A table entry is not a measurement.")
    pdf.bullet("The pace itself, yours and the leader's: a whole stint can be "
               "a bit slower or quicker than the laps before it. In 223 dry LMU "
               "races that was mostly -0.4 to +1.1%, however many laps were "
               "left. In RaceRoom the same figures are used, not measured.")
    pdf.bullet("The leader's stop count, when it is in doubt: by how much they "
               "would have to save, or half and half when it is a guess.")
    pdf.bullet("The leader's tyres, which nobody can see: changed in half "
               "the simulated races, but always at an obligatory stop. The rest of their stop is worked out "
               "from the fuel they still need.")
    pdf.bullet("Who leads at the end: the front five, and you, are run to the "
               "flag with the stops each still has to make.")
    pdf.para(
        "What it does NOT model: safety cars, traffic, rain that has not come "
        "yet, or anyone crashing. For a stop that is not the "
        "last, it waits until about 25 laps from the flag before putting odds "
        "on the lap count, because nothing earlier changes that stop. The "
        "last stop gets its odds however far out it is: at Watkins Glen it "
        "came 26 laps from the end, and the call that mattered most read TOO "
        "EARLY TO CALL right up to the pit entry.")

    pdf.subheading("The refuel rate")
    pdf.para(
        "It starts from 0.4 seconds per 1% of VE, or 2 litres a second for a car "
        "planned in litres. An LMP2 in Le Mans Ultimate fills slower, about 47 "
        "seconds for a full tank. Each is refined by your own "
        "measured stops and never replaced outright by a single sample. It "
        "only affects how long the stop takes, which in turn nudges where you "
        "rejoin - it does not change how much fuel you need. The garage "
        "handing the car back full is not a stop: a jump faster than three "
        "times the baseline throws the whole visit out.")

    pdf.subheading("Tyres")
    pdf.para(
        "In both games the crew refuels first and changes the tyres after, so a "
        "tyre stop lasts the fuelling plus the tyre change. In Le Mans Ultimate "
        "that is about 13 s for all four and 5 s for two; in RaceRoom about "
        "15 s for two, and four have not been timed yet. Whether tyres are changed is read from the "
        "game's pit menu, so set them there as you normally would: the third "
        "tile follows - +13s 4 TYRES, or +5s 2 TYRES - "
        "and the stop is charged the tyre change on top of its fuelling. The "
        "menu is only read, never changed. If it cannot be read, the tile "
        "says TYRES > NOT READ and none are planned. The fuel still covers a "
        "stop without them, in case you leave them on. How long your tyre "
        "changes take is remembered per class between races, so the next "
        "race starts from your own crew's figure rather than the config's "
        "13 s.")
    pdf.para(
        "In Le Mans Ultimate the tile also says whether four new tyres win their "
        "time back. NO NEW TYRES NEEDED: leave them on. 4 TYRES NOT WORTH IT, in "
        "yellow: the pit menu changes them, take them off it. SET 4, NEW TYRES "
        "LIKELY PAY OFF, in yellow: put them on it. It goes by how worn yours are, "
        "how fast they go and the laps still to come, after three laps. In a race of "
        "45 minutes a change never pays; with about an hour and a half to go it can. "
        "When it is too close, wet, or one tyre is much worse than the rest, "
        "it says nothing. It looks at time only, and was measured for Hypercar, "
        "LMP2 and GT3.")
    pdf.para(
        "New tyres are cold, and in Le Mans Ultimate that is counted too: 5 s "
        "for four, 3.3 s in a Hypercar, half for one or two, most of it on the "
        "out-lap. The tile and the countdown in the box show the crew's time "
        "only. In RaceRoom it is not measured, so not counted.")

    pdf.subheading("Damage repairs")
    pdf.para(
        "In Le Mans Ultimate the fourth tile says what the next stop does about "
        "damage: +30s REPAIR IF 1.2s A LAP SLOWER, or NO REPAIR > CAR "
        "DAMAGED when the pit menu says to leave it. The "
        "seconds are the game's own estimate. They are charged once, at the "
        "next stop, on top of the fuel and the tyres; the crew can take up "
        "to about 5 s longer. A long repair can take a lap off your race, "
        "but SAFE still covers the lap you would owe if you call it off, "
        "when the tank has room. With no stop planned, the laps and the "
        "saving are worked out as without the damage. Stops "
        "with repairs are never learned as tyre changes. RaceRoom does not say "
        "how long a repair takes, so there none is planned.")
    pdf.para(
        "REPAIR IF 1.2s A LAP SLOWER: the repair wins its time back only if "
        "the damage makes you more than 1.2 s a lap slower. It is the seconds "
        "of the repair over the laps left after the first lap your stop can "
        "be made on, and with no stop planned the time in the lane as well. "
        "It goes up as you wait. After three clean laps your lap times are compared with those from "
        "before the hit. REPAIR NOT WORTH IT: you lose less than that, so "
        "leave the damage (right 97 times in 100 in stored races). REPAIR "
        "LIKELY PAYS OFF: you lose more (right two times in three), only said "
        "of a repair of up to a minute at a stop you make anyway. When it is "
        "too close to tell, the figure stays. REPAIR NO LONGER PAYS means no whole lap is left "
        "after the stop. The game books a repair by itself after any damage; "
        "turn it off in the pit menu if you do not want it.")

    pdf.subheading("Every stop is counted")
    pdf.para(
        "In a race one more stint cannot cover, the stops after this one are "
        "charged too, each on the latest crossing the fuel allows. The small "
        "print says how many. It never counts more stops than the race needs "
        "from the fuel aboard now.")

    pdf.subheading("What a stop costs you, in laps")
    pdf.para(
        "The first lap out of the pits is short: you rejoin partway round, and "
        "the plan assumes 5% of a lap by default (pit_exit_fraction). Getting "
        "this wrong is worth a few percent of one lap's fuel.")


def limits(pdf: Pdf) -> None:
    pdf.heading("Limits worth knowing", 18)
    pdf.bullet("The pit lane time comes from your own stops once you have made "
               "one at a track. Before that it is what other drivers lost there "
               "(Le Mans Ultimate, 20 layouts), worked out from the lane's "
               "length, or a general figure on a track the app does not know.")
    pdf.bullet("If the leader retires or is passed, the app follows whoever "
               "is P1 now - and it has already been watching the top five, so "
               "the new leader arrives with an energy history in Le Mans "
               "Ultimate.")
    pdf.bullet("Litres are only as right as the fuel ratio. The %VE is not "
               "affected either way.")
    pdf.bullet("It reads telemetry and does arithmetic. It does not know "
               "what damage costs you a lap, or about penalties, or a driver "
               "change you have not told it about (other_service_time). NOT "
               "READ on a tile means the game does not say, and none are "
               "planned.")
    pdf.bullet("RaceRoom has been through five races with a stop, all in one "
               "class.")
    pdf.bullet("Races over a number of laps are not planned, in either game: "
               "everything here assumes a race against the clock.")

    pdf.heading("If something looks wrong")
    pdf.subheading("It says \"waiting for ...\"")
    pdf.para("It genuinely has not got that data yet - it is not stuck. Give "
             "it a lap and a half from a standing start. It happens only at a "
             "track neither you nor the game has a burn for, or before the "
             "first lap in RaceRoom.")
    pdf.subheading("It says \"not trusting the race clock\"")
    pdf.para(
        "The app checks the game's time remaining against wall time before it "
        "will plan anything. A paused game reads GAME PAUSED instead. During "
        "green running, run discover.bat and send discover.txt - it lists the "
        "session fields the game is serving.")
    pdf.subheading("run.bat shows a simulated race")
    pdf.para(
        "Your config has a stale \"source\": \"sim\" in it from an early "
        "version of practice.bat. Recent versions ignore it and say so on "
        "startup; config.bat will find the file.")
    pdf.subheading("The numbers look implausible")
    pdf.para("config.bat shows which settings are in force and where they came "
             "from. discover.bat shows what the game is actually serving.")

    pdf.subheading("The report after a race")
    pdf.para(
        "Double-click report.bat after a race for one page in your browser: "
        "what each stop cost beside what was planned, what was left at the "
        "flag, from which lap on the lap count was right, what the dash asked "
        "for, and on top what is worth a look. It is made from the race log, "
        "kept beside it on your PC, and names no other driver.")

    pdf.subheading("The race log")
    pdf.para(
        "Every session writes one JSON line every two seconds to "
        "%APPDATA%\\usd\\logs, with what each plan was built from - "
        "positions, paces, the stop count assumed for the leader, the lane "
        "time, the odds - and an extra line the moment you enter or leave the "
        "pits. After each stop it also notes what the stop and the lane "
        "measured, and why a figure was not kept if it was not. If a race "
        "ends a lap longer or shorter than the app said, or a stop was not "
        "learned, that is where the reason is found. Set log_races to false "
        "to switch it off.")
    pdf.space(10)
    pdf.rule()
    pdf.para("run.bat --help lists every command. README.md has the "
             "configuration reference in full.", "F3", 9.5, QUIET)


def main() -> int:
    pdf = Pdf()
    cover(pdf)
    what_it_does(pdf)
    installing(pdf)
    reading_it(pdf)
    lemans(pdf)
    raceroom(pdf)
    keys(pdf)
    choices(pdf)
    assumptions(pdf)
    limits(pdf)
    pdf.number_pages()
    pdf.save(OUT)
    print(f"wrote {OUT}  ({os.path.getsize(OUT):,} bytes, "
          f"{len(pdf.pages)} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
