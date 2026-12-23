"""6.1.0: a plan on the grid, "27 OR 28", and the last stint's tiles."""
import unittest
from types import SimpleNamespace

from lmufuel.app import FINISHED, Engine, Readout
from lmufuel.burns import expected_burn, mixed_burn
from lmufuel.config import Config
from lmufuel.estimator import Estimate
from lmufuel.model import Snapshot
from lmufuel.render import flag_laps_text, goal_view, risk_label
from lmufuel.strategy import CarTiming, FuelSettings, plan_stop
from lmufuel.ui import RISKY, SAFE, Overlay, pill_colour

SPA = "Circuit de Spa-Francorchamps"


def on_the_grid(track=SPA, session="RACE1", **kw):
    """Spa, 65 minutes: nothing driven, the leader's lap time not known."""
    eng = Engine(Config(source="rest", log_races=False))
    given = dict(ok=True, clock_ok=True, time_remaining=3900.0,
                 clock_from="formation", energy=100.0, fuel=83.0,
                 fuel_ratio=0.83, my_pace=142.2, my_pace_estimated=True,
                 my_sigma=1.5, leader_sigma=1.5, my_class="GT3",
                 leader_class="Hyper", my_fraction=0.6, leader_fraction=0.7)
    given.update(kw)
    est = Estimate(**given)
    eng.estimator.estimate = lambda leader_stops_override=None: est
    eng._last_snapshot = Snapshot(
        track_name=track, session_type=session, session_end_time=3900.0,
        track_length=7004.0, pit_menu_tyres=4, repair_seconds=0.0)
    return eng, est


class TestAPlanOnTheGrid(unittest.TestCase):
    def test_spa_before_the_green(self):
        eng, est = on_the_grid()
        r = eng._readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(goal_view(r.plan, est).lap, "lap 20")
        self.assertIn("earlier races", goal_view(r.plan, est).note)
        self.assertEqual(r.plan.laps_to_flag, 28)
        self.assertEqual(risk_label(r.plan)[0], "LAP COUNT ESTIMATED")
        self.assertEqual(r.alert, "")

    def test_a_short_race_is_not_sure_either(self):
        eng, est = on_the_grid(time_remaining=1200.0)
        eng._last_snapshot.session_end_time = 1200.0
        self.assertEqual(risk_label(eng._readout().plan)[0], "LAP COUNT ESTIMATED")

    def test_never_a_made_up_burn(self):
        eng, _ = on_the_grid(track="Nowhere Ring")
        self.assertIn("waiting for energy per lap", eng._readout().status)

    def test_an_unknown_track_goes_by_its_own_first_lap(self):
        eng, est = on_the_grid(track="Nowhere Ring", energy_per_lap=4.9,
                               energy_provisional=True, my_laps_completed=1,
                               my_fraction=0.4, leader_pace=128.0,
                               clock_from="lap start", time_remaining=3680.0)
        r = eng._readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(est.energy_per_lap, 4.9)
        self.assertNotIn("earlier", goal_view(r.plan, est).note)
        self.assertFalse(r.pit_lane_known)

    def test_the_second_race_there_starts_with_the_first(self):
        eng, est = on_the_grid(track="Nowhere Ring")
        eng.learned.note_normal_burn("Nowhere Ring|GT3|%VE", 4.9, new=True)
        r = eng._readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(est.energy_per_lap, 4.9)
        self.assertIn("earlier races", goal_view(r.plan, est).note)

    def test_a_new_track_goes_by_the_games_figure(self):
        eng, est = on_the_grid(track="Nowhere Ring")
        eng._last_snapshot.expected_energy = 4.7
        eng._last_snapshot.expected_fuel = 3.9
        r = eng._readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(est.energy_per_lap, 4.7)
        self.assertIn("game's estimate", goal_view(r.plan, est).note)
        self.assertNotIn("earlier", goal_view(r.plan, est).note)
        # An LMP2 has no virtual energy: the litres.
        eng, est = on_the_grid(track="Nowhere Ring", my_class="LMP2",
                               limit_unit="L", limit_capacity=75.0, fuel=75.0,
                               fuel_reported=True)
        eng._last_snapshot.expected_fuel = 3.9
        self.assertTrue(eng._readout().ok)
        self.assertEqual(est.fuel_per_lap, 3.9)

    def test_the_games_figure_is_kept_from_before_your_own_laps(self):
        eng, est = on_the_grid(track="Nowhere Ring")
        eng._last_snapshot.expected_energy = 4.7
        eng._readout()
        # One lap measured: the game now gives that lap back.
        est.energy_per_lap, est.energy_samples = 4.8, 1
        est.energy_provisional = est.burn_from_game = False
        est.my_laps_completed, est.leader_pace = 2, 128.0
        est.clock_from, est.time_remaining = "lap start", 3600.0
        eng._last_snapshot.expected_energy = 4.8
        eng._readout()
        self.assertAlmostEqual(est.energy_per_lap, (4.8 + 3 * 4.7) / 4)

    def test_not_in_practice(self):
        eng, _ = on_the_grid(session="PRACTICE1")
        self.assertFalse(eng._readout().ok)

    def test_past_the_line_the_lap_counts(self):
        eng, est = on_the_grid(clock_from="lap start", time_remaining=3899.0,
                               my_fraction=0.95)
        eng._readout()
        self.assertEqual(est.my_fraction, 0.0)
        # Half round lap one, a little quicker than the game expected.
        eng, est = on_the_grid(clock_from="lap start", time_remaining=3831.0,
                               my_fraction=0.51)
        eng._readout()
        self.assertEqual(est.my_fraction, 0.51)

    def after(self, laps, burn, **kw):
        eng, est = on_the_grid(energy_per_lap=burn, energy_samples=laps,
                               fuel_per_lap=burn * 0.83, fuel_samples=laps,
                               fuel_reported=True, leader_pace=128.0,
                               clock_from="lap start", time_remaining=3000.0,
                               my_laps_completed=laps + 1, my_fraction=0.1, **kw)
        r = eng._readout()
        self.assertTrue(r.ok, r.status)
        return eng, est

    def test_the_first_laps_are_steadied_with_the_earlier_burn(self):
        _, est = self.after(1, 4.64)
        self.assertAlmostEqual(est.energy_per_lap, (4.64 + 3 * 4.78) / 4)
        self.assertAlmostEqual(est.fuel_per_lap / est.energy_per_lap, 0.83)
        self.assertEqual(est.burn_measured, 4.64)
        self.assertFalse(est.burn_from_earlier)
        _, est = self.after(6, 4.64)
        self.assertEqual(est.energy_per_lap, 4.64)

    def test_a_save_is_believed_from_the_second_lap(self):
        _, est = self.after(2, 4.4)
        self.assertEqual(est.energy_per_lap, 4.4)

    def test_what_is_remembered_is_what_was_measured(self):
        eng, est = self.after(4, 4.70)
        self.assertNotEqual(est.energy_per_lap, 4.70)
        self.assertEqual(eng.learned.normal_burn(f"{SPA}|GT3|%VE"), [4.70])
        # And it does not come back as an earlier race while this one lasts.
        before = est.energy_per_lap
        est.energy_per_lap, est.energy_samples = 4.70, 4
        est.fuel_per_lap = 4.70 * 0.83
        eng._readout()
        self.assertAlmostEqual(est.energy_per_lap, before)

    def test_a_part_lap_does_not(self):
        eng, est = on_the_grid(energy_per_lap=4.52, energy_provisional=True,
                               my_laps_completed=1, my_fraction=0.4)
        eng._readout()
        self.assertEqual(est.energy_per_lap, 4.78)


class TestTheBurnExpected(unittest.TestCase):
    def test_built_in_then_your_own(self):
        for own, want in (([], 4.78), ([4.6, 4.7, 4.65], 4.7), ([4.876], 4.876)):
            self.assertEqual(expected_burn(own, SPA, "GT3", "%VE"), (want, "earlier"))

    def test_a_race_at_double_fuel_use_shows_on_the_first_lap(self):
        self.assertAlmostEqual(expected_burn([4.8], SPA, "GT3", "%VE", 9.3)[0], 9.56)
        self.assertEqual(expected_burn([9.5], SPA, "GT3", "%VE")[0], 4.78)

    def test_the_games_figure_is_for_where_you_never_raced(self):
        new = ([], "Nowhere", "GT3", "%VE")
        self.assertEqual(expected_burn(*new, game=3.71), (3.71, "game"))
        self.assertEqual(expected_burn([], SPA, "GT3", "%VE", game=4.6),
                         (4.78, "earlier"))
        # A part lap that does not look like it at all is believed instead.
        self.assertEqual(expected_burn(*new, live=3.9, game=3.71), (3.71, "game"))
        self.assertEqual(expected_burn(*new, live=7.5, game=3.71), (0.0, ""))

    def test_the_games_figure_gives_the_fuel_rate_away(self):
        # Built in at the normal rate only: twice that. Your own likewise.
        self.assertAlmostEqual(
            expected_burn([4.8], SPA, "GT3", "%VE", game=9.4)[0], 9.56)
        self.assertEqual(expected_burn([4.8], "Nowhere", "GT3", "%VE", game=9.4),
                         (9.4, "game"))
        # Off, but no other rate: your own laps know better.
        self.assertEqual(expected_burn([4.8], "Nowhere", "GT3", "%VE", game=6.5),
                         (4.8, "earlier"))

    def test_mixed_fades_by_lap_and_by_distance(self):
        self.assertEqual(mixed_burn(4.7, 2, 0.0), 4.7)
        self.assertAlmostEqual(mixed_burn(4.7, 2, 4.8), (2 * 4.7 + 3 * 4.8) / 5)
        self.assertEqual(mixed_burn(4.5, 2, 4.8), 4.5)      # 6% under: saving
        self.assertEqual(mixed_burn(4.7, 6, 4.8), 4.7)
        # No step at the edges.
        for edge in (0.97, 0.95):
            a, b = (mixed_burn(4.8 * (edge + d), 3, 4.8) for d in (-1e-4, 1e-4))
            self.assertLess(abs(a - b), 0.01)

    def test_unknown_is_none(self):
        self.assertEqual(expected_burn([], "Nowhere", "GT3", "%VE"), (0.0, ""))
        self.assertEqual(expected_burn([3.0], "Nowhere", "GT3", "%VE", 6.0), (0.0, ""))
        self.assertEqual(expected_burn([3.0], "Nowhere", "GT3", "% tank"), (0.0, ""))


class TestEitherLap(unittest.TestCase):
    def other(self, eng, dist, n=22, available=True):
        return eng._other_lap(SimpleNamespace(
            laps_to_flag=n, lap_probabilities=dist,
            distribution_available=available), 5, False)

    def test_named_from_35_until_25(self):
        eng = Engine(Config(source="rest", log_races=False))
        self.assertEqual(self.other(eng, {22: 0.70, 23: 0.30}), 0)
        self.assertEqual(self.other(eng, {22: 0.64, 23: 0.36}), 23)
        self.assertEqual(self.other(eng, {22: 0.70, 23: 0.30}), 23)
        # The same pair, seen from the other lap.
        self.assertEqual(self.other(eng, {22: 0.30, 23: 0.70}, n=23), 22)
        self.assertEqual(self.other(eng, {22: 0.80, 23: 0.20}), 0)
        self.assertEqual(self.other(eng, {22: 0.5, 23: 0.5}, available=False), 0)

    def test_the_words(self):
        est = SimpleNamespace(my_laps_completed=5)
        p = SimpleNamespace(laps_to_flag=23, or_laps=22)
        self.assertEqual(flag_laps_text(p, est), "27 OR 28")
        p.or_laps = 0
        self.assertEqual(flag_laps_text(p, est), "28")


class TestTheScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tkinter as tk
        try:
            cls.app = Overlay(Config(source="rest", log_races=False), stop_in=1,
                              autostart=False)
        except tk.TclError as exc:
            raise unittest.SkipTest(f"no display: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def last_stint(self, energy=30.6, **changes):
        p = plan_stop(
            now=3000.0, time_remaining=700.0,
            leader=CarTiming(0.3, 128.0, 0, 60.0, laps_done=23),
            me=CarTiming(0.0, 137.0, laps_done=22), fuel_now=energy,
            settings=FuelSettings(fuel_per_lap=4.86, tank_capacity=100.0,
                                  reserve=1.0, refuel_rate=2.5,
                                  pit_lane_loss=29.0, pit_lane_fuel=0.3),
            mc_runs=200, seed=1)
        for k, v in changes.items():
            setattr(p, k, v)
        est = Estimate(ok=True, energy=energy, energy_per_lap=4.86,
                       my_laps_completed=22, fuel_ratio=0.83)
        self.app._render(Readout(
            ok=True, status="live", plan=p, estimate=est, tyres=True,
            tyre_count=4, tyres_from="menu", tyre_text="13s config",
            snapshot=Snapshot(repair_seconds=0.0)))
        return p

    def test_no_stop_left_shows_the_tank_and_the_flag(self):
        p = self.last_stint()
        self.assertEqual(p.strategy.stops_left, 0)
        self.assertEqual(self.app.tile_laps[0].cget("text"), "30.6%")
        left = 30.6 - p.laps_to_flag * 4.86
        self.assertAlmostEqual(p.left_at_flag, left, places=6)
        self.assertEqual(self.app.tile_tyres[0].cget("text"), f"{left:.1f}%")
        self.assertEqual(self.app.tile_tyres[0].cget("fg"), SAFE)

    def test_an_extra_lap_it_does_not_reach_is_yellow(self):
        p = self.last_stint()
        p = self.last_stint(recommended_laps=p.laps_to_flag + 1,
                            extra_lap_probability=0.04)
        self.assertEqual(self.app.tile_tyres[0].cget("fg"), RISKY)
        self.assertIn("IF EXTRA LAP", self.app.tile_tyres[1].cget("text"))

    def test_either_lap_is_in_the_pill_the_goal_and_the_timeline(self):
        p = self.last_stint()
        self.last_stint(or_laps=p.laps_to_flag - 1)
        n = 22 + p.laps_to_flag
        both = f"{n - 1} OR {n}"
        self.assertEqual(self.app.lbl_risk.cget("text"), f"LAP {both}")
        self.assertEqual(self.app.lbl_goal_lap.cget("text"), both)
        c = self.app.timeline
        self.assertEqual(c.itemcget(c.find_withtag("flag_lap"), "text"), both)
        self.assertEqual(pill_colour(self.app._strategy_args[0]), RISKY)

    def test_finished_is_not_waiting(self):
        self.app._render(Readout(ok=False, status=FINISHED, source="rest: x"))
        self.assertEqual(self.app.lbl_wait.cget("text"), "FINISHED")
        self.assertFalse(self.app._status_shown)
        self.app._render(Readout(ok=False, status="waiting for your lap time"))
        self.assertEqual(self.app.lbl_wait.cget("text"), "WAITING")


if __name__ == "__main__":
    unittest.main()
