"""The REST field names, locked to what a real session actually serves.

Captured from a live Spa race (discover.txt, 18 Sep 2026): one standings row
verbatim, trimmed of the parts nothing reads. Before this the names were a
list of guesses and nothing proved which one a real build matches - so a
rename in a game patch would have gone unnoticed until a race went wrong.
"""
import unittest

from lmufuel.sources.rest import LmuRestSource, find_key

# One car, exactly as the game serves it.
ROW = {
    "bestLapTime": -1.0,
    "carClass": "Hyper",
    "carId": "0fa04988e064d1b66e502cf016542a97ea6de0fb",
    "carNumber": "007",
    "countLapFlag": "COUNT_NEITHER",
    "driverName": "Some Driver",
    "estimatedLapTime": 141.37078857421875,
    "finishStatus": "FSTAT_NONE",
    "flag": "GREEN",
    "focus": False,
    "fuelFraction": 0.8509804606437683,
    "fullTeamName": "Aston Martin THOR Team",
    "gamePhase": "FORMATION",
    "hasFocus": False,
    "inGarageStall": False,
    "lapDistance": -126.0791015625,
    "lapStartET": -1.0,
    "lapsCompleted": 0,
    "lastLapTime": 0.0,
    "pitState": "NONE",
    "pitstops": 0,
    "pitting": False,
    "player": False,
    "position": 17,
    "slotID": 1,
    "timeIntoLap": -2.4943480491638184,
    "underYellow": False,
    "veFraction": 0.8999999761581421,
    "vehicleName": "Aston Martin THOR Team 2026 #007:WEC",
}

# The session block's keys, as `discover` reported them.
SESSION_KEYS = [
    "ambientTemp", "currentEventTime", "endEventTime", "gameMode", "gamePhase",
    "inRealtime", "lapDistance", "maxTime", "maximumLaps", "numberOfVehicles",
    "session", "startEventTime", "timeRemainingInGamePhase", "trackName",
]


class TestEveryFieldResolves(unittest.TestCase):
    def test_each_one_matches_the_name_the_game_serves(self):
        expected = {
            "position": "position", "driver": "driverName",
            "vehicle": "vehicleName", "car_class": "carClass",
            "laps": "lapsCompleted", "lap_dist": "lapDistance",
            "time_lap": "timeIntoLap", "last_lap": "lastLapTime",
            "best_lap": "bestLapTime", "in_pits": "pitting",
            "is_player": "player", "slot": "slotID",
            "fuel_frac": "fuelFraction", "energy": "veFraction",
            "finished": "finishStatus",
        }
        src = LmuRestSource()
        for field, key in expected.items():
            with self.subTest(field=field):
                self.assertEqual(find_key(ROW, src.FIELDS[field]), ROW[key])

    def test_nothing_is_left_unmatched(self):
        src = LmuRestSource()
        for field, candidates in src.FIELDS.items():
            with self.subTest(field=field):
                self.assertIsNotNone(find_key(ROW, candidates),
                                     f"{field} matches no key this build serves")

    def test_the_confirmed_name_leads_each_list(self):
        # find_key takes the first candidate that matches, so a build serving
        # two of them must still resolve to the one seen on real data.
        src = LmuRestSource()
        for field in ("energy", "in_pits", "is_player"):
            with self.subTest(field=field):
                first = src.FIELDS[field][0]
                self.assertIn(first, ROW, f"{field} does not lead with a real name")


class TestVirtualEnergyIsNotFuel(unittest.TestCase):
    """The whole leader-stop prediction rests on this being its own field."""

    def test_they_are_different_numbers(self):
        self.assertNotAlmostEqual(ROW["veFraction"], ROW["fuelFraction"],
                                  places=3)

    def test_the_parser_reads_energy_not_fuel_into_every_car(self):
        src = LmuRestSource()
        car = src._car(ROW, 0, 6981.6)
        # Scaled to percent by the same latch the player's reading uses.
        self.assertAlmostEqual(car.energy_pct, 90.0, places=3)
        self.assertEqual(car.driver, "Some Driver")
        self.assertEqual(car.place_overall, 17)


class TestTheClockHasNoRemainingField(unittest.TestCase):
    """This build serves elapsed and end, and no remaining - so it is derived."""

    def test_remaining_is_absent(self):
        src = LmuRestSource()
        session = dict.fromkeys(SESSION_KEYS, 0)
        self.assertIsNone(find_key(session, src.SESSION_FIELDS["remaining"]))

    def test_but_elapsed_and_end_are_both_there(self):
        src = LmuRestSource()
        session = {"currentEventTime": 27.4, "endEventTime": 1800.0}
        self.assertEqual(find_key(session, src.SESSION_FIELDS["elapsed"]), 27.4)
        self.assertEqual(find_key(session, src.SESSION_FIELDS["end"]), 1800.0)

    def test_the_other_session_fields_resolve(self):
        src = LmuRestSource()
        session = dict.fromkeys(SESSION_KEYS, 1)
        for field in ("elapsed", "end", "track_len", "track_name",
                      "max_laps", "session"):
            with self.subTest(field=field):
                self.assertIsNotNone(
                    find_key(session, src.SESSION_FIELDS[field]))


if __name__ == "__main__":
    unittest.main()
