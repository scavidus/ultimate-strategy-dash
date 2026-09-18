"""LMP2 and LMP3: no virtual energy, so the tank is the limit.

Everything is then planned in litres instead of %VE. The strategy maths does
not change - it never knew which unit it was in - but what comes out of it is
what the pit menu asks for, and for these classes that is litres.
"""
import unittest

from lmufuel.estimator import Estimator, limited_by_fuel
from lmufuel.model import CarSnapshot, Snapshot

TRACK = 7000.0


def car(slot=1, place=1, laps=0, pct=None, player=False,
        klass="Hyper", frac=0.0, last=-1.0):
    """`pct` is energy_pct: how full this car's tank is, 0-100.

    For a Hypercar or GT3 the source fills it from veFraction; for an LMP2,
    which reads 0 there, from its fuel fraction instead. Either way it is the
    same quantity - what fraction of a stint is left.
    """
    return CarSnapshot(slot_id=slot, place_overall=place, laps_completed=laps,
                       is_player=player, car_class=klass, lap_fraction_direct=frac,
                       last_lap_time=last, energy_pct=pct, driver=f"d{slot}")


class TestWhichLimitsTheStint(unittest.TestCase):
    def test_the_class_decides_it(self):
        for name in ("LMP2", "lmp2", "LMP3", "Oreca 07 LMP2", "LMP2 Pro-Am"):
            with self.subTest(klass=name):
                self.assertTrue(limited_by_fuel(name, None, 40.0))

    def test_the_energy_classes_are_left_alone(self):
        for name in ("Hyper", "LMGT3", "Hypercar", "GTE"):
            with self.subTest(klass=name):
                self.assertFalse(limited_by_fuel(name, 87.0, 60.0))

    def test_missing_virtual_energy_alone_does_not_mean_fuel_limited(self):
        # Shared memory serves no VE field for anybody, and a GT3 read that
        # way has its VE worked out from the fuel ratio. Treating that as a
        # fuel car would put litres in a pit menu asking for percent.
        self.assertFalse(limited_by_fuel("LMGT3", None, 60.0))

    def test_a_car_reporting_no_energy_on_a_full_tank_has_none(self):
        # The safety net for a class name nobody has taught it.
        self.assertTrue(limited_by_fuel("Weird New Class", 0.0, 40.0))
        # ...but a car genuinely down to its last drop is not reclassified.
        self.assertFalse(limited_by_fuel("Hyper", 0.0, 0.4))


class TestTheEstimator(unittest.TestCase):
    def race(self, klass="LMP2", ve=None, fuel_start=75.0, burn=3.1,
             capacity=75.0, laps=6):
        e = Estimator()
        for lap in range(laps):
            fuel = max(0.0, fuel_start - burn * lap)
            pct = fuel / capacity * 100.0 if capacity else fuel
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=1200.0,
                track_length=TRACK, fuel=fuel, fuel_is_reported=True,
                fuel_capacity=capacity,
                virtual_energy=ve if ve is None else ve - lap,
                cars=[car(1, 1, lap, pct=90.0, last=100.0 if lap else -1.0),
                      car(9, 5, lap, pct=pct, player=True, klass=klass,
                          last=100.0 if lap else -1.0)]))
        return e.estimate()

    def test_an_lmp2_is_planned_in_litres(self):
        est = self.race()
        self.assertFalse(est.uses_energy)
        self.assertEqual(est.limit_unit, "L")
        self.assertAlmostEqual(est.limit_capacity, 75.0)
        self.assertAlmostEqual(est.limit_level, 75.0 - 3.1 * 5, places=3)
        self.assertAlmostEqual(est.limit_per_lap, 3.1, places=3)
        self.assertTrue(est.ok, est.reason)

    def test_it_does_not_invent_virtual_energy_from_the_tank_size(self):
        # The trap: infer_from_capacity would give a ratio for ANY car, and
        # dividing litres by it produces a plausible-looking percentage that
        # the pit menu has never heard of.
        est = self.race()
        self.assertEqual(est.energy, 0.0)
        self.assertEqual(est.limit_unit, "L")

    def test_a_gt3_is_still_planned_in_energy(self):
        est = self.race(klass="LMGT3", ve=90.0, fuel_start=60.0, burn=4.0)
        self.assertTrue(est.uses_energy)
        self.assertEqual(est.limit_unit, "%VE")
        self.assertAlmostEqual(est.limit_capacity, 100.0)

    def test_it_does_not_change_its_mind_mid_race(self):
        # One dropped reading must not flip a whole race into the other unit.
        e = Estimator()
        for lap in range(6):
            ve = None if lap == 3 else 90.0 - lap      # one frame with no VE
            e.update(Snapshot(
                session_elapsed=lap * 100.0, session_time_remaining=1200.0,
                track_length=TRACK, fuel=60.0 - lap, fuel_is_reported=True,
                fuel_capacity=83.0, fuel_ratio=0.83, virtual_energy=ve,
                cars=[car(1, 1, lap, pct=90.0, last=100.0 if lap else -1.0),
                      car(9, 5, lap, pct=90.0 - lap, player=True, klass="LMGT3",
                          last=100.0 if lap else -1.0)]))
        self.assertTrue(e.estimate().uses_energy)

    def test_it_says_what_it_is_waiting_for_in_the_right_words(self):
        est = self.race(laps=1)
        self.assertFalse(est.ok)
        self.assertIn("fuel/lap", est.reason)
        self.assertNotIn("virtual energy", est.reason)


class TestTheWholePlan(unittest.TestCase):
    """What comes out of the engine is litres, and says so."""

    def readout(self, klass="LMP2", capacity=75.0, capacity_from="",
                capacities=None, capacity_later=None):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        from lmufuel.sources.base import TelemetrySource

        class Feed(TelemetrySource):
            name = "rest"

            def __init__(self):
                self.lap = 0
                self.fuel = 75.0

            def read(self):
                self.lap += 1
                self.fuel = max(0.0, self.fuel - 3.1)
                cap = capacity
                if capacity_later is not None and self.lap > 4:
                    cap = capacity_later
                # How full the tank is always reaches us; the litres only do
                # when a tank size is known, which the REST API never serves.
                pct = self.fuel / 75.0 * 100.0
                return Snapshot(
                    session_elapsed=self.lap * 100.0,
                    session_time_remaining=1200.0, track_length=TRACK,
                    track_name="Spa",
                    fuel=self.fuel if cap else 0.0,
                    fuel_is_reported=bool(cap),
                    fuel_capacity=cap,
                    fuel_capacity_from=capacity_from,
                    cars=[car(1, 1, self.lap, pct=90.0, last=100.0, frac=0.3),
                          car(9, 5, self.lap, pct=pct, player=True,
                              klass=klass, last=100.0, frac=0.5)],
                    source="rest")

        eng = Engine(Config(source="rest", log_races=False,
                            tank_capacities=dict(capacities or {}),
                            manual_my_pace=100.0, manual_leader_pace=100.0),
                     source=Feed())
        eng.connect()
        for _ in range(8):
            eng.poll()
            r = eng.readout()
        return r

    def test_the_refuel_baseline_matches_the_unit_in_use(self):
        # Litres a second when the plan is in litres; percent a second when
        # it is in percent of the tank. Mixing them would make every stop
        # length wrong until a real one had been measured.
        litres = self.readout(capacity=75.0).estimate
        percent = self.readout(capacity=0.0).estimate
        self.assertEqual(litres.limit_unit, "L")
        self.assertEqual(percent.limit_unit, "% tank")
        self.assertAlmostEqual(litres.refuel_rate, 2.0, places=3)
        self.assertAlmostEqual(percent.refuel_rate, 2.5, places=3)

    def test_the_headline_is_a_level_in_litres(self):
        r = self.readout()
        self.assertTrue(r.ok, r.status)
        self.assertFalse(r.estimate.uses_energy)
        # A level to fill to, inside a 75 litre tank - not a percentage.
        self.assertGreater(r.plan.fill_to, 0.0)
        self.assertLessEqual(r.plan.fill_to, 75.0)

    def test_the_tank_is_the_real_one_not_a_hundred(self):
        r = self.readout()
        self.assertAlmostEqual(r.estimate.limit_capacity, 75.0)

    def test_it_does_not_complain_about_a_fuel_ratio_it_cannot_have(self):
        r = self.readout()
        self.assertFalse(any("ratio" in w for w in r.warnings), r.warnings)

    def test_an_unknown_tank_size_falls_back_to_percent_of_tank(self):
        # The real case: the REST API serves no tank size at all, so an LMP2
        # reads 0.0 litres. How full the tank is answers the same question
        # and cannot be mistaken for a number of litres - but it is not what
        # the pit menu wants, so it is said out loud.
        r = self.readout(capacity=0.0)
        self.assertTrue(r.ok, r.status)
        self.assertEqual(r.estimate.limit_unit, "% tank")
        self.assertGreater(r.plan.fill_to, 0.0)
        self.assertLessEqual(r.plan.fill_to, 100.0)
        self.assertTrue(any("% OF THE TANK" in w for w in r.warnings),
                        r.warnings)

    def test_the_display_lines_come_out_in_litres(self):
        from lmufuel.render import (advice, detail_lines, fill_second_line,
                                    fill_unit)
        r = self.readout()
        self.assertEqual(fill_unit(r.estimate), "L")
        text = " ".join(detail_lines(r.plan, r.estimate))
        self.assertIn("fuel ", text)
        self.assertIn("L/lap", text)
        self.assertIn("tank 75 L", text)
        self.assertNotIn("%VE", text)
        # The second line says how full that leaves the tank, since litres
        # are already the headline.
        self.assertIn("% of the tank", fill_second_line(r.plan.fill_to, r.estimate))
        # The cost of the extra lap is litres too, not a stray percentage.
        tip = advice(r.plan, None, 0.10, unit="L")
        self.assertNotIn("%", tip.detail)
        if r.plan.extra_lap_probability > 0:
            self.assertIn(" L,", tip.detail)

    def test_a_gt3_through_the_same_engine_is_unchanged(self):
        from lmufuel.render import fill_unit
        r = self.readout(klass="LMGT3")
        self.assertTrue(r.estimate.uses_energy)
        self.assertEqual(fill_unit(r.estimate), "% VE")

    def test_the_screen_says_whose_tank_it_planned_on(self):
        from lmufuel.render import detail_lines
        r = self.readout(capacity=75.0, capacity_from="LMP2")
        self.assertIn("tank 75 L (LMP2)", " ".join(detail_lines(r.plan, r.estimate)))

    def test_a_class_nobody_could_size_is_warned_about_not_planned_around(self):
        # Landing on the class-agnostic figure means neither the game, the
        # config nor the built-in table could say what this car holds.
        r = self.readout(klass="LMP3", capacity=75.0, capacity_from="config")
        self.assertTrue(any("not known" in w and "LMP3" in w
                            for w in r.warnings), r.warnings)

    def test_a_tank_that_changes_size_mid_race_is_called_out(self):
        # A real Monza log opens with two frames reading 100 L on a 63 L car
        # before shared memory settles. That is at lap 0 and is left alone;
        # the same change after the car has been round is not.
        r = self.readout(capacity=75.0, capacity_later=63.0)
        self.assertTrue(any("changed size mid-race" in w for w in r.warnings),
                        r.warnings)

    def test_the_stale_frames_a_session_opens_with_are_not(self):
        r = self.readout(capacity=75.0)
        self.assertFalse(any("changed size" in w for w in r.warnings))

    def test_a_class_we_can_size_is_not_warned_about(self):
        for whose in ("LMP2", "LMP2 spec", "car"):
            with self.subTest(source=whose):
                r = self.readout(klass="LMP2", capacity=75.0,
                                 capacity_from=whose)
                self.assertFalse(any("not known" in w for w in r.warnings))


class TestWhichTankGoesWithWhichCar(unittest.TestCase):
    """`tank_capacities` maps a class name fragment to litres."""

    def cap(self, klass, table, fallback=0.0):
        from lmufuel.config import capacity_for_class
        return capacity_for_class(klass, table, fallback)

    def test_a_fragment_of_the_reported_class_matches(self):
        self.assertEqual(self.cap("LMP2_ELMS", {"LMP2": 75.0}), (75.0, "LMP2"))
        # ...whatever case the key is written in.
        self.assertEqual(self.cap("Ligier JS P320 LMP3", {"lmp3": 96.0}),
                         (96.0, "lmp3"))

    def test_the_longest_match_wins(self):
        # So a second LMP2 spec can be given without unsetting the first.
        table = {"LMP2": 75.0, "LMP2 Pro": 70.0}
        self.assertEqual(self.cap("Oreca LMP2 Pro-Am", table), (70.0, "LMP2 Pro"))

    def test_the_known_classes_need_no_config_at_all(self):
        self.assertEqual(self.cap("LMP3", {}), (100.0, "LMP3 spec"))

    def test_the_two_lmp2_types_get_their_own_tanks(self):
        # Both class strings are confirmed from real grids, and they differ
        # by 12 litres - a fifth of a tank. "LMP2" is a fragment of
        # "LMP2_ELMS", so this only works because the longer key wins.
        self.assertEqual(self.cap("LMP2", {}), (63.0, "LMP2 spec"))
        self.assertEqual(self.cap("LMP2_ELMS", {}), (75.0, "LMP2_ELMS spec"))

    def test_the_users_own_figure_can_correct_ours(self):
        # If LMU ever ships a car we have wrong, the config must win.
        self.assertEqual(self.cap("LMP3", {"LMP3": 95.0}), (95.0, "LMP3"))

    def test_the_single_figure_is_the_last_resort_and_says_so(self):
        self.assertEqual(self.cap("GTE", {"LMP2": 75.0}, 80.0), (80.0, "config"))
        self.assertEqual(self.cap("Hypercar", {}, 80.0), (80.0, "config"))
        self.assertEqual(self.cap("", {"LMP2": 75.0}, 0.0), (0.0, "config"))

    def test_junk_in_the_table_is_skipped_not_planned_on(self):
        for bad in ("seventy five", None, 0.0, -75.0):
            with self.subTest(litres=bad):
                # ...and it falls through to what we know, not to the junk.
                self.assertEqual(self.cap("LMP2", {"LMP2": bad}, 80.0),
                                 (63.0, "LMP2 spec"))
                self.assertEqual(self.cap("GTE", {"GTE": bad}, 80.0),
                                 (80.0, "config"))

    def test_the_rest_source_resolves_it_per_class(self):
        from lmufuel.sources.rest import LmuRestSource
        src = LmuRestSource("http://x", tank_capacity=110.0,
                            tank_capacities={"LMP2 Pro": 70.0})
        self.assertEqual(src.capacity_for("Oreca LMP2 Pro"), (70.0, "LMP2 Pro"))
        self.assertEqual(src.capacity_for("LMP2_ELMS"), (75.0, "LMP2_ELMS spec"))
        self.assertEqual(src.capacity_for("Duqueine M30 LMP3"), (100.0, "LMP3 spec"))
        self.assertEqual(src.capacity_for("Hypercar"), (110.0, "config"))

    def test_an_lmp2_on_the_rest_api_gets_litres_with_an_empty_config(self):
        # The API serves a 0-1 fraction and no tank size. Knowing the class
        # is what turns that into the litres the pit menu asks for, instead
        # of falling back to percent of the tank.
        from lmufuel.sources.rest import LmuRestSource
        src = LmuRestSource("http://x")
        self.assertEqual(src.capacity_for("LMP2_ELMS"), (75.0, "LMP2_ELMS spec"))


if __name__ == "__main__":
    unittest.main()
