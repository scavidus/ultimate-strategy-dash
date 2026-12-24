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
from lmufuel import __version__                                   # noqa: E402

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
    pdf.space(60)
    pdf.line("ULTIMATE STRATEGY DASH", "F2", 28, INK)
    pdf.space(6)
    pdf.line("How much energy to take at the next stop", "F1", 14, QUIET)
    pdf.space(4)
    pdf.line("A manual, and the reasoning behind the numbers", "F1", 14, QUIET)
    pdf.space(24)
    shot(pdf, "manual-split.png", "", width=pdf.text_width)
    pdf.space(10)
    pdf.rule()
    pdf.para("For timed, multi-class endurance racing in Le Mans Ultimate. "
             "Reads the game, does the arithmetic, and tells you the one "
             "number the pit menu asks for.", "F1", 11)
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
        "crossing. So the only quantity that decides your fuel load is:")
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
        "This app works that integer out from live telemetry, every quarter "
        "second, and turns it into the level to fill to. It also tells you how "
        "close to the knife edge you are, because at the last stop that "
        "matters more than the number itself.")

    pdf.subheading("What it does not do")
    pdf.bullet("It does not touch the game. Setting the energy in the pit "
               "menu is still yours to do.")
    pdf.bullet("It does not drive. Lift-and-coast, saving, and when to come "
               "in are your calls; it tells you what they cost.")
    pdf.bullet("It will not guess. When it has not got the data it says what "
               "it is waiting for, and shows nothing else.")


def installing(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("Installing it", 18, top=0)
    pdf.para(
        "Everything runs on the PC you play on. Shared memory is local and the "
        "REST API is on localhost, so it cannot watch the game from another "
        "machine.")

    pdf.subheading("1. Install Python (once)")
    pdf.para("https://www.python.org/downloads/windows/", "F2", 10)
    pdf.para("On the FIRST screen of the installer, tick \"Add python.exe to "
             "PATH\". Nothing else to install - the app has no other "
             "dependencies.")

    pdf.subheading("2. Check it can see the game (once)")
    pdf.para("Start LMU and get into a RACE session - on track, engine "
             "running. Alt-tab out, then double-click:")
    pdf.para("discover.bat", "F2", 10, indent=14)
    pdf.para("It writes discover.txt. Open it and look for:")
    pdf.bullet("== LMU REST API ==  \"reachable\": true, and a list of "
               "endpoints.")
    pdf.bullet("== Shared memory ==  \"validation: PASS\" - only if you "
               "installed the plugin, which is optional (step 5).")
    pdf.para("At least ONE of those must work. If neither does, the app has "
             "nothing to read and will say so.")
    pdf.para("Worth checking while you are there: cars_reporting_energy. If "
             "that reads \"36 of 36\", the app can measure whether the leader "
             "has to stop again rather than guessing - which is worth a whole "
             "lap of yours. See \"Whether the leader has to stop again\".",
             "F1", 10, QUIET)

    pdf.para("RaceRoom: nothing to install. With LMU not running the app "
             "finds RaceRoom by itself. It plans in litres, as for an LMP2, "
             "for races against the clock, \"time + 1 lap\" included. The "
             "fill is then in litres to ADD, as RaceRoom's pit menu asks, and "
             "those are what to enter: the game's own Safe, Normal and Risky "
             "are other things, and Normal takes laps too much. "
             "With an obligatory stop the pit lap stays inside the game's pit "
             "window, also when the tank would do the whole race. SET 2 TYRES "
             "stays on the fill card until they are marked in the pit menu: "
             "without them the stop does not count. On the race's setup "
             "screen it says START WITH and the litres, once you have raced "
             "there or driven four laps of practice. When the race sets a "
             "minimum pit stop time, PIT EXIT OPENS IN counts it down: be at "
             "the end of the pit lane when it says LEAVE NOW.")

    pdf.subheading("3. Fuel ratio (nothing to do)")
    pdf.para(
        "The fuel ratio is not something you set. It is the result of how "
        "much fuel the car burns for each % of virtual energy, and that "
        "depends on your throttle use and driving style, so it moves as you "
        "drive. The app measures it continuously, and there is no setting "
        "for it. Every litre figure on the overlay uses the measured one. The "
        "overlay itself only tells you when to act on it: SET RATIO "
        "0.99, when the next stint would run out of fuel before energy. The "
        "console (run.bat --console) says where the energy model's fuel ratio "
        "came from:")
    pdf.bullet("fuel ratio 0.840 telemetry - the car told us. Good.")
    pdf.bullet("fuel ratio 0.840 observed - worked out exactly from VE and litres "
               "seen together. Good.")
    pdf.bullet("fuel ratio 0.840 inferred - guessed from the tank size. Litres "
               "approximate.")
    pdf.bullet("fuel ratio unknown - no fuel ratio. %VE still correct, litres not "
               "shown.")
    pdf.para("The %VE number, the one you type into the pit menu, is never "
             "affected by the fuel ratio at all, even when it is unknown.")

    pdf.subheading("4. Rehearse (before you need it)")
    pdf.para("practice.bat", "F2", 10)
    pdf.para(
        "Runs a simulated 6-hour Le Mans at 120x, joining about 30 minutes "
        "from the end with roughly five laps of energy left, so the last stop "
        "is a live decision from the first frame. No game required. The window "
        "is marked PRACTICE in red while it runs, so it "
        "cannot be mistaken for a live session, and practice settings are "
        "never written to your config.")

    pdf.subheading("5. Optional: the shared memory plugin")
    pdf.para(
        "Only needed if the REST API does not report your energy - step 2 will "
        "have told you. Copy rFactor2SharedMemoryMapPlugin64.dll into:")
    pdf.para("...\\steamapps\\common\\Le Mans Ultimate\\Plugins\\", "F2", 9.5,
             indent=14)
    pdf.para("A known-good copy ships with CrewChief under CrewChiefV4\\"
             "plugins\\rFactor 2\\Bin64\\Plugins\\, or from "
             "github.com/TheIronWolfModding/rF2SharedMemoryMapPlugin")
    pdf.para("Then in ...\\Le Mans Ultimate\\UserData\\player\\"
             "CustomPluginVariables.JSON:")
    pdf.para("\"rFactor2SharedMemoryMapPlugin64.dll\": { \" Enabled\": 1, "
             "\"EnableDirectMemoryAccess\": 1 }", "F2", 9, indent=14)
    pdf.para("Restart LMU. (Yes, the space before \"Enabled\" is real.)")

    pdf.subheading("6. Race with it")
    pdf.para("Ultimate Strategy Dash", "F2", 10)
    pdf.para(
        "That is the shortcut make-shortcut.bat puts on the desktop and in the "
        "Start menu; run it once, and again after moving the folder. It opens "
        "no terminal. If the dash stops on an error it says so in a box, and "
        "the details are in app.log, beside the config file.")
    pdf.para(
        "Start it any time; on the grid is fine. At a track it knows the burn "
        "for, yours from an earlier race or a built-in one, the plan is there "
        "at once. It says BURN FROM EARLIER RACES until your own first full lap "
        "has been measured. Your own laps then take over step by step, "
        "completely by the sixth, or at once when you are saving:")
    shot(pdf, "manual-grid.png",
         "On the grid at Spa, 65 minutes to go, nothing driven yet.")
    pdf.para(
        "At any other track it takes the burn the game itself expects of your "
        "car, and says GAME'S ESTIMATE. If the game does not give one either, "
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


def reading_it(pdf: Pdf) -> None:
    pdf.page_break()
    pdf.heading("Reading the display", 18, top=0)
    shot(pdf, "manual-split.png", "")
    pdf.para(
        "The number to read is the big one: how many laps until you pit, with "
        "the lap that is beside it. Under it, the burn that gets you there "
        "and what comes after. White is a lap you reach as you are driving "
        "now; blue, SAVE FUEL - PIT IN, one that takes some saving. On the "
        "lap itself it reads PIT THIS LAP.")
    pdf.para(
        "Beside it is the % VE to FILL TO at that stop: the level you "
        "leave the pit stall with, which is exactly what the pit "
        "menu asks for. It is NOT the amount to add. Litres beside it are "
        "what will be in the tank, as a sanity check against the garage.")
    pdf.para(
        "Whole numbers, always rounded UP. The menu takes whole percents, and "
        "a level rounded to nearest would hand back 81 on 81.4 - a fill that "
        "is short by design.")

    pdf.para(
        "It is worked out for the stop on the lap in the goal, so an open pit "
        "window does not move it. With more than one stop to go the next is a "
        "full tank, and the line under it gives the last: LAST STOP: 62 ON LAP "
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
               "the goal. It is about fuel only, not tyres or traffic, and "
               "the next stint's word is a forecast.")
    pdf.bullet("The lap already holds the saving. The dash never asks for a "
               "number of laps to save. It plans a save only when that takes "
               "a stop away and is faster: the lap time it costs against the "
               "stop. What saving costs is fuel_save_cost, "
               "seconds a lap per 1% less burn - 0.08 by default (5% less burn "
               "costs 0.4 s a lap), from published lift-and-coast guidance "
               "rather than your car, until you time your own. A save that "
               "removes your last stop reads NO STOP IF YOU SAVE, in blue. "
               "It has to win 15 seconds even if saving costs a quarter "
               "more, and leave no more than three stops: further from the "
               "flag, just drive.")
    pdf.bullet("Never more than the game's own Save Target at +3 "
               "(fuel_save_max_laps): three laps on what a tank normally "
               "lasts. Counted from the burn of the moment, as it once was, "
               "every lap you saved moved the target further away.")
    pdf.bullet("What you normally burn is worked out by the dash: the "
               "highest steady burn of each earlier session at that track in "
               "that class. Until it has three, the figure built in for the "
               "track counts as one more - there is one for 27 combinations of "
               "track and class, from your own laps. Events at double or triple "
               "fuel use are told apart by what you are burning. On a track "
               "neither knows, LMU's own expected burn is used; without that "
               "no saving is asked for until you have driven a session there.")
    pdf.bullet("Rain (LMU): wet and dry laps are kept apart, lap time and burn "
               "both. On a drying track the rest is planned dry, so the fill "
               "is enough for dry laps. In a race that has been mostly dry, "
               "rain is planned to last half an hour. When to change tyres is "
               "up to you.")
    pdf.bullet("The burn gauge - small, in the goal's top right corner. "
               "On the left your last clean lap, on the right "
               "how far that is off the target. On the line under them the "
               "white square is that lap and the white mark the target: left of "
               "it, in the green, is good; right, in the red, is too much. "
               "The target's figure is in the same panel: BURN 2.96 OR LESS, "
               "with what a save wins: SAVES A STOP, 50 S. On PUSH the figure "
               "is left out until you come within 2% of it.")
    pdf.bullet("With a stop to come, the target is the most you can burn and "
               "still make the lap in the goal. "
               "On the last stint the line is the most you can burn a lap "
               "and still reach the flag. If the average of "
               "your last three laps is over it, the goal turns red and "
               "reads SAVE FUEL TO THE FLAG, and "
               "the line at the top gives both figures. "
               "The gauge is in the unit of what runs out first this stint: "
               "a bare 3.10 is %VE, 3.05 L is fuel. With fuel the "
               "limit, the gauge and its warning are in litres and the plan "
               "is worked out on the fuel. Running out of energy is a pit "
               "stop; running out of fuel ends the race. When the pit "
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
    pdf.bullet("85% VE IF YOU STOP NOW (SAFE) - what to fill to if you came "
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
               "make the flag. The figure for the extra lap is under it.")
    pdf.bullet("+13s 4 TYRES (or +5s 2 TYRES) or NO TYRE CHANGE - whether the stop is planned "
               "with a tyre change, and what that adds to it. Read "
               "from the game's pit menu, so set tyres there as usual. TYRES "
               "> NOT READ means the menu could not be read, and no tyres "
               "are planned.")
    pdf.bullet("+113s REPAIR ALL, +30s REPAIR BODY or NO DAMAGE - what the "
               "repair adds to the next stop, in yellow. NO REPAIR > CAR "
               "DAMAGED means the pit menu is set to leave the damage.")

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
        "far off. EXTRA LAP COVERED, in green: no stop left, and the tank "
        "does the extra lap too.")

    pdf.subheading("When there is no stop left")
    pdf.para(
        "Once what is in the tank reaches the line, the question stops being "
        "\"what do I fill to\" and becomes \"does what I have get me there\". "
        "The headline changes with it, to the %VE the rest of the race costs, "
        "for the likely lap count. While an extra lap is possible, IF EXTRA "
        "LAP beside it says what that one would need.")
    pdf.para(
        "The last fill also takes an extra lap that the odds put at zero but "
        "within 10 seconds of possible: once the stop is made, nothing can "
        "be done about it any more.")
    pdf.para(
        "No stop is planned only for an extra lap with a chance of 5% or "
        "less: a stop costs half a minute. If that lap comes after all you "
        "have to save fuel, and the laps left are yellow to say so. Above "
        "5% it has to be covered, by saving a little or with a stop - but "
        "only once the last chance to stop is near. Until then, up to 35%, the "
        "goal stays NO STOP, with the fallback under it: EXTRA LAP: PIT LAP "
        "35. The odds settle as the flag comes near. When a little saving "
        "reaches that lap for less than the likely stop costs, it is asked for "
        "early and kept up.")
    shot(pdf, "manual-finish.png",
         "NEED TO FINISH: the energy the run to the line costs, not a level "
         "to set in a pit menu you are not going to open.")
    pdf.para(
        "The last lap or two are run on a clock reading zero, which is normal "
        "- the race ends on the leader's next crossing AFTER the clock "
        "expires. The app keeps planning right through it.")

    pdf.subheading("After the flag")
    shot(pdf, "manual-flag.png",
         "Your place, with a gold, silver or bronze cup for the podium. With "
         "more than one class it is the place in yours.")

    pdf.subheading("Cars with no virtual energy")
    pdf.para(
        "LMP2 and LMP3 have none: the fuel tank is what limits the stint, and "
        "their pit menu asks for litres. The app works that out from the car "
        "class and plans the whole race in litres instead - same maths, same "
        "rules, different unit. The headline is then a level in LITRES, the "
        "line under it says how full that leaves the tank, and there is no "
        "fuel ratio anywhere because there is nothing to convert.")
    shot(pdf, "manual-litres.png",
         "Fill to 35 litres, which is 47% of a 75 litre tank.")
    pdf.para(
        "There is usually nothing to configure - the app knows these tanks "
        "from the class name the game reports:")
    pdf.para("LMP2  63 L (confirmed)    LMP2_ELMS  75 L    LMP3  100 L",
             "F2", 9.5, indent=14)
    pdf.para(
        "\"The LMP2 tank\" is not one number: the two types differ by 12 "
        "litres, a fifth of a tank, and only the 63 has been confirmed by the "
        "game itself. The other two are believed rather than measured, so "
        "check the console (run.bat --console) before trusting a stint.")
    pdf.para(
        "The console's Tank line says which tank the plan was built on: \"(LMP2 spec)\" "
        "is the figure for that class, \"(car)\" came from the game itself "
        "and is the one to trust, \"(LMP2)\" matched an entry of your own, and "
        "\"(config)\" means nothing could size this car - the app warns you "
        "rather than quietly planning on whatever the single tank_capacity "
        "happens to be. It also warns if the tank appears to change size "
        "once you are racing, which it cannot really do.")
    pdf.para(
        "Only a class the app has never heard of needs a figure from you. One "
        "per class, keyed by any part of the class name the game reports, and "
        "it beats anything the app thinks it knows:")
    pdf.para('"tank_capacities": {"LMP2 Pro": 70.0}', "F2", 9, indent=14)
    pdf.para(
        "Read the real figure off the car's garage screen. Without one the "
        "app plans in PERCENT OF THE TANK instead, labelled % TANK and never "
        "L, which tells you everything except the number to type into the pit "
        "menu.")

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
        "For Hypercar and LMGT3 that is virtual energy, so every calculation "
        "is in %VE against a 100% tank, whatever the car. Litres are display "
        "only, worked out afterwards from the fuel ratio. This is why the headline "
        "number is never wrong when the fuel ratio is unknown - the fuel ratio does not "
        "enter into it.")
    pdf.para(
        "For LMP2 and LMP3, which carry no virtual energy, the tank is the "
        "limit and the whole plan is in litres. The maths is identical: it "
        "never knew which unit it was in, only that everything fed to it was "
        "in the same one. What changes is what comes out, and it comes out in "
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
        "The fuel ratio only ever converts an AMOUNT of energy into litres. What is "
        "in the tank right now is measured. In the console, \"=\" means "
        "the game reported the litres and \"~\" means they had to be derived.")

    pdf.subheading("The headline is a level to fill TO, not an amount to add")
    pdf.para(
        "Because that is what LMU's pit menu asks for. Arrival level plus the "
        "add, capped at 100%. It also means the number self-corrects: if you "
        "stay out an extra lap and arrive lower, filling to the same level "
        "still leaves you with what you need.")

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
        "\"Waiting for energy per lap\" is a feature. So is refusing to plan "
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
        "Worked out from the lane's length at the 60 km/h limit, plus 6.6s to "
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
        "in force. At Watkins Glen, which the table does not know, every stop "
        "had been charged 45s for a lane that cost 29-30.")
    pdf.para(
        "A track it does not recognise and has never measured falls back to "
        "pit_lane_loss from your config and says so in yellow. Adding the "
        "lane length under pit_lane_lengths fixes it from the start.")

    pdf.subheading("Whether the leader has to stop again")
    pdf.para(
        "This decides a whole lap of yours, so it is measured wherever the "
        "game allows. The app keeps an energy history for the five cars at the "
        "front - the flag goes to whoever is P1 at the END, which need not be "
        "whoever leads now - and works their burn out over their last five "
        "laps. Their tank against the run to the flag gives the answer with a "
        "margin in laps attached:")
    pdf.bullet("stops 0 energy (+2.4 laps) - they reach the flag on this tank.")
    pdf.bullet("stops 1 energy (-2.8 laps) - they cannot; one more stop.")
    pdf.bullet("stops 0? energy (+0.3 laps) - too close to call.")
    pdf.bullet("stops 0? guess - the game is not reporting their energy.")
    pdf.para(
        "Only the last two cost you anything: the odds then carry one more "
        "stop for the leader as a coin flip, which is a quarter of a lap, and "
        "RISKY is rarely offered. Press l if you can see the answer yourself.")

    pdf.page_break()
    pdf.subheading("The odds on the lap count")
    pdf.para(
        "The odds behind that call are a Monte Carlo - 1500 simulated races by "
        "default - over everything that can move the leader's flag relative to "
        "your crossing. Lap-time scatter is the small part. Other things move "
        "it by more, and they are sampled too:")
    pdf.bullet("Every stop's lane time, drawn around its figure with a 5s "
               "spread. A table entry is not a measurement.")
    pdf.bullet("The leader's stop count, when it is in doubt: half the "
               "simulated races take the other answer.")
    pdf.bullet("The leader's tyres, which nobody can see: changed in half "
               "the simulated races. The rest of their stop is worked out "
               "from the energy they still need.")
    pdf.bullet("Who leads at the end: the front five, and you, are run to the "
               "flag with the stops each still has to make.")
    pdf.para(
        "What it does NOT model: safety cars, traffic, weather, a driver "
        "starting to save, or anyone crashing. For a stop that is not the "
        "last, it waits until about 25 laps from the flag before putting odds "
        "on the lap count, because nothing earlier changes that stop. The "
        "last stop gets its odds however far out it is: at Watkins Glen it "
        "came 26 laps from the end, and the call that mattered most read TOO "
        "EARLY TO CALL right up to the pit entry.")

    pdf.subheading("The refuel rate")
    pdf.para(
        "A community baseline of 0.4 seconds per 1% of VE, refined by your own "
        "measured stops and never replaced outright by a single sample. It "
        "only affects how long the stop takes, which in turn nudges where you "
        "rejoin - it does not change how much energy you need. The garage "
        "handing the car back full is not a stop: a jump faster than three "
        "times the baseline throws the whole visit out.")

    pdf.subheading("Tyres")
    pdf.para(
        "In LMU the crew refuels first and changes the tyres after, so a "
        "tyre stop lasts the fuelling plus the tyre change: about 13 s for "
        "all four, 5 s for two. Whether tyres are changed is read from the "
        "game's pit menu, so set them there as you normally would: the third "
        "tile follows - +13s 4 TYRES, or +5s 2 TYRES - "
        "and the stop is charged the tyre change on top of its fuelling. The "
        "menu is only read, never changed. If it cannot be read, the tile "
        "says TYRES > NOT READ and none are planned. The fuel still covers a "
        "stop without them, in case you leave them on. How long your tyre "
        "changes take is remembered per class between races, so the next "
        "race starts from your own crew's figure rather than the config's "
        "13 s.")

    pdf.subheading("Damage repairs")
    pdf.para(
        "The fourth tile says what the next stop does about damage: +113s "
        "REPAIR ALL, +30s REPAIR BODY, or NO REPAIR > CAR DAMAGED when the "
        "pit menu says to leave it. The "
        "seconds are the game's own estimate. They are charged once, at the "
        "next stop, on top of the fuel and the tyres; the crew can take up "
        "to about 5 s longer. A long repair can take a lap off your race, "
        "but SAFE still covers the lap you would owe if you call it off, "
        "when the tank has room. Whether it is worth repairing is your "
        "call: the app does not know what the damage costs you a lap. Stops "
        "with repairs are never learned as tyre changes.")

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
        "this wrong is worth a few percent of one lap's energy.")


def limits(pdf: Pdf) -> None:
    pdf.heading("Limits worth knowing", 18)
    pdf.bullet("The pit lane loss is calculated from the lane's length, not "
               "measured from your stops. It is the largest known error, and "
               "it errs towards predicting fewer laps.")
    pdf.bullet("If the leader retires or is passed, the app follows whoever "
               "is P1 now - and it has already been watching the top five, so "
               "the new leader arrives with an energy history.")
    pdf.bullet("Litres are only as right as the fuel ratio. The %VE is not "
               "affected either way.")
    pdf.bullet("It reads telemetry and does arithmetic. It does not know "
               "what damage costs you a lap, or about penalties, or a driver "
               "change you have not told it about (other_service_time). Tyres "
               "and repairs come from the pit menu; NOT READ on a tile means "
               "it cannot read them, and none are planned.")
    pdf.bullet("Lap-limited races are not the target: everything here assumes "
               "a timed race ending on the leader's crossing.")

    pdf.heading("If something looks wrong")
    pdf.subheading("It says \"waiting for ...\"")
    pdf.para("It genuinely has not got that data yet - it is not stuck. Give "
             "it a lap and a half from a standing start. It happens only at a "
             "track neither you nor the game has a burn for.")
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

    pdf.subheading("The race log")
    pdf.para(
        "Every session writes one JSON line every two seconds to "
        "%APPDATA%\\lmufuel\\logs, with what each plan was built from - "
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
