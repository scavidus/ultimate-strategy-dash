"""Tests for where the current fuel level comes from.

The rule: the tank level is MEASURED by the game and read as-is. The fuel
ratio exists only to turn an amount of virtual energy into litres, so it must
never be needed to know how much is aboard - and a figure we derived ourselves
must never be fed back as evidence about the ratio.
"""
import unittest

from lmufuel.energy import EnergyModel
from lmufuel.estimator import Estimator
from lmufuel.model import CarSnapshot, Snapshot
from lmufuel.render import tank_reading
from lmufuel.sources.rest import interpret_fuel


class TestInterpretFuel(unittest.TestCase):
    """The API's "fuel" field is litres on some builds, a fraction on others."""

    def test_litres_confirmed_by_virtual_energy(self):
        # 42 L at 50% VE implies a ratio of 0.84: credible, so it is litres.
        self.assertEqual(interpret_fuel(42.0, ve=50.0), (42.0, "litres"))

    def test_a_fraction_is_recognised_because_the_ratio_would_be_absurd(self):
        # 0.5 at 50% VE would imply a ratio of 0.01, which is nonsense.
        litres, how = interpret_fuel(0.5, ve=50.0, tank_capacity=84.0)
        self.assertEqual(how, "fraction")
        self.assertAlmostEqual(litres, 42.0)

    def test_the_tank_size_confirms_litres_when_it_is_known(self):
        # An 84 L tank at 50% VE should hold ~42 L, and it does.
        self.assertEqual(interpret_fuel(42.0, ve=50.0, tank_capacity=84.0),
                         (42.0, "litres"))

    def test_a_percentage_is_the_last_resort(self):
        # Reading 10 as litres at 95% VE would imply a ratio of 0.105, which
        # is not a ratio any car has - so it is read as 10% of the tank.
        litres, how = interpret_fuel(10.0, ve=95.0, tank_capacity=84.0)
        self.assertEqual(how, "percent")
        self.assertAlmostEqual(litres, 8.4)

    def test_a_plausible_ratio_is_read_as_litres(self):
        # 50 L at 99% VE implies 0.505 - low, but a real ratio. Litres wins.
        self.assertEqual(interpret_fuel(50.0, ve=99.0), (50.0, "litres"))

    def test_without_virtual_energy_a_value_above_one_is_litres(self):
        self.assertEqual(interpret_fuel(42.0), (42.0, "litres"))

    def test_without_virtual_energy_a_small_value_needs_a_tank_size(self):
        self.assertEqual(interpret_fuel(0.5), (None, "unknown"))
        self.assertEqual(interpret_fuel(0.5, tank_capacity=84.0)[1], "fraction")

    def test_nothing_reported_is_not_invented(self):
        self.assertEqual(interpret_fuel(None), (None, "unknown"))
        self.assertEqual(interpret_fuel(-1), (None, "unknown"))
        self.assertEqual(interpret_fuel("abc"), (None, "unknown"))

    def test_an_impossible_reading_is_refused(self):
        self.assertEqual(interpret_fuel(5000.0), (None, "unknown"))


class TestNoCircularRatioConfirmation(unittest.TestCase):
    """Derived litres must not be mistaken for evidence."""

    def snap(self, ve, fuel, reported):
        return Snapshot(
            session_elapsed=10.0, session_time_remaining=1000.0,
            track_length=13626.0, fuel=fuel, virtual_energy=ve,
            fuel_is_reported=reported,
            cars=[CarSnapshot(slot_id=1, place_overall=1, lap_fraction_direct=0.5,
                              last_lap_time=200.0, laps_completed=5),
                  CarSnapshot(slot_id=2, place_overall=2, is_player=True,
                              lap_fraction_direct=0.5, last_lap_time=210.0,
                              laps_completed=5)],
        )

    def test_reported_litres_do_pin_the_ratio(self):
        e = Estimator()
        for _ in range(4):
            e.update(self.snap(ve=50.0, fuel=42.0, reported=True))
        self.assertEqual(e.model.source, "observed")
        self.assertAlmostEqual(e.model.fuel_ratio, 0.84, places=4)

    def test_derived_litres_teach_it_nothing(self):
        # Litres computed as VE * 0.99 would "confirm" 0.99 forever.
        e = Estimator()
        for _ in range(6):
            e.update(self.snap(ve=50.0, fuel=50.0 * 0.99, reported=False))
        self.assertNotEqual(e.model.source, "observed")
        self.assertFalse(e.model.known)


class TestTankReading(unittest.TestCase):
    class Est:
        def __init__(self, fuel, reported, energy, ratio):
            self.fuel, self.fuel_reported = fuel, reported
            self.energy, self.fuel_ratio = energy, ratio

    def test_the_measured_level_is_used_when_available(self):
        text, sep = tank_reading(self.Est(41.9, True, 50.0, 0.84))
        self.assertEqual((text, sep), ("41.9 L", "="))

    def test_the_ratio_does_not_override_the_measurement(self):
        # Even with a ratio that would give 42.0, the reported 41.9 stands.
        text, _ = tank_reading(self.Est(41.9, True, 50.0, 0.84))
        self.assertEqual(text, "41.9 L")

    def test_it_falls_back_to_a_derived_figure_and_marks_it(self):
        text, sep = tank_reading(self.Est(0.0, False, 50.0, 0.84))
        self.assertEqual((text, sep), ("42.0 L", "~"))

    def test_no_litres_at_all_without_a_ratio(self):
        text, _ = tank_reading(self.Est(0.0, False, 50.0, None))
        self.assertEqual(text, "")


class TestPlanningIsRatioFree(unittest.TestCase):
    """The ratio must not touch the maths - only the litres shown."""

    def plan_with_ratio(self, ratio):
        from lmufuel.app import Engine
        from lmufuel.config import Config
        from lmufuel.sources.sim import SimSource
        src = SimSource(duration=6 * 3600.0, speed=0.0, start_at=5.4 * 3600.0,
                        fuel_ratio=ratio, player_energy=38.0)
        eng = Engine(Config(source="sim", manual_energy_per_lap=7.4,
                            manual_my_pace=232.0, manual_leader_pace=208.0,
                            log_races=False),
                     source=src)
        eng.poll()
        return eng.readout()

    def test_the_same_energy_is_advised_whatever_the_ratio(self):
        a = self.plan_with_ratio(0.70)
        b = self.plan_with_ratio(0.95)
        self.assertTrue(a.ok and b.ok, (a.status, b.status))
        self.assertAlmostEqual(a.plan.recommended_add, b.plan.recommended_add,
                               places=6)
        self.assertEqual(a.plan.laps_to_flag, b.plan.laps_to_flag)

    def test_only_the_litres_shown_change(self):
        a = self.plan_with_ratio(0.70)
        b = self.plan_with_ratio(0.95)
        from lmufuel.render import as_litres
        self.assertLess(as_litres(a.plan.recommended_add, a.estimate.fuel_ratio),
                        as_litres(b.plan.recommended_add, b.estimate.fuel_ratio))


if __name__ == "__main__":
    unittest.main()
