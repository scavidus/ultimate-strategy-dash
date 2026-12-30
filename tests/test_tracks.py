"""Tests for the per-track pit lane table and the name matching."""
import unittest

from usd.tracks import (PIT_LANE_LENGTH_M, lane_seconds, match_track,
                            normalise, pit_lane_loss)


class TestTheSheet(unittest.TestCase):
    """The figures reproduce the owner's sheet exactly, from the lane length."""

    SHEET = {
        "Sebring": 39.4, "Spa-Francorchamps": 36.4, "Le Mans": 51.4,
        "Imola": 36.4, "Sao Paulo": 39.4, "Fuji": 39.4, "Bahrain": 42.4,
        "Portimao": 36.4,
    }

    def test_every_row(self):
        for name, total in self.SHEET.items():
            with self.subTest(track=name):
                self.assertAlmostEqual(lane_seconds(PIT_LANE_LENGTH_M[name]),
                                       total, places=6)

    def test_nothing_in_the_table_is_missing_from_the_sheet(self):
        self.assertEqual(set(PIT_LANE_LENGTH_M), set(self.SHEET))


class TestTimeLostNotTimeSpent(unittest.TestCase):
    """The lane replaces a stretch of circuit you would have driven anyway.

    Charging the full lane time puts every crossing after a stop later than
    it really falls, so the flag arrives before one of them and a lap you
    still owe goes missing. That is the direction that empties the tank.
    """

    def test_it_takes_off_the_driving_it_replaces(self):
        from usd.tracks import net_lane_loss
        # Spa: 350m of lane, 141.2s round 6981.6m. Driving 350m at racing
        # speed is about 7s, so the loss is 36.4 - 7.1, not 36.4.
        loss = net_lane_loss(350.0, 141.2, 6981.6)
        self.assertAlmostEqual(loss, lane_seconds(350.0) - 350.0 * 141.2 / 6981.6,
                               places=6)
        self.assertLess(loss, lane_seconds(350.0))
        self.assertGreater(loss, 28.0)

    def test_without_a_lap_time_the_full_figure_stands(self):
        from usd.tracks import net_lane_loss
        self.assertEqual(net_lane_loss(350.0, 0.0, 6981.6), lane_seconds(350.0))
        self.assertEqual(net_lane_loss(350.0, 141.2, 0.0), lane_seconds(350.0))

    def test_it_never_goes_negative(self):
        from usd.tracks import net_lane_loss
        # A absurd lap time must not turn the lane into a time gain.
        self.assertEqual(net_lane_loss(350.0, 100000.0, 6981.6), 0.0)

    def test_the_engine_uses_the_net_figure(self):
        from usd.app import resolve_pit_lane
        from usd.config import Config
        cfg = Config()
        gross = resolve_pit_lane(cfg, "Spa")
        net = resolve_pit_lane(cfg, "Spa", lap_time=141.2, track_length=6981.6)
        self.assertAlmostEqual(gross.seconds, 36.4)          # nothing to go on
        self.assertLess(net.seconds, gross.seconds)
        self.assertTrue(net.known)
        self.assertEqual(net.basis, "Spa-Francorchamps")


class TestMatching(unittest.TestCase):
    """Names come from three sources and none of them agree on spelling."""

    def test_the_ways_the_game_spells_them(self):
        cases = {
            "Circuit de Spa-Francorchamps": "Spa-Francorchamps",
            "Spa Francorchamps 2024": "Spa-Francorchamps",
            "SPA": "Spa-Francorchamps",
            "Circuit de la Sarthe": "Le Mans",
            "Circuit de la Sarthe (simulated)": "Le Mans",
            "Le Mans 24h": "Le Mans",
            "LeMans": "Le Mans",
            "Autodromo Internazionale Enzo e Dino Ferrari": "Imola",
            "Imola": "Imola",
            "Autódromo José Carlos Pace": "Sao Paulo",
            "Interlagos": "Sao Paulo",
            "São Paulo": "Sao Paulo",
            "Fuji Speedway": "Fuji",
            "Bahrain International Circuit": "Bahrain",
            "Sakhir": "Bahrain",
            "Algarve International Circuit": "Portimao",
            "Portimão": "Portimao",
            "Sebring International Raceway": "Sebring",
        }
        for reported, expected in cases.items():
            with self.subTest(reported=reported):
                self.assertEqual(match_track(reported), expected)

    def test_an_unknown_track_is_none_not_a_guess(self):
        for name in ("Circuit of the Americas", "Monza", "", "   ", "Lusail"):
            with self.subTest(name=name):
                self.assertIsNone(match_track(name))
                self.assertIsNone(pit_lane_loss(name))

    def test_normalise(self):
        self.assertEqual(normalise("São Paulo"), "saopaulo")
        self.assertEqual(normalise("Spa-Francorchamps 2024"), "spafrancorchamps2024")
        self.assertEqual(normalise(None), "")


class TestUserOverrides(unittest.TestCase):
    """Lengths from the config add tracks and can correct the table."""

    def test_a_track_the_table_does_not_know(self):
        extra = {"Circuit of the Americas": 500.0}
        loss = pit_lane_loss("Circuit of the Americas", extra)
        self.assertIsNotNone(loss)
        seconds, name = loss
        self.assertEqual(name, "Circuit of the Americas")
        self.assertAlmostEqual(seconds, lane_seconds(500.0))

    def test_a_fragment_is_enough_as_a_key(self):
        loss = pit_lane_loss("Circuit of the Americas", {"americas": 500.0})
        self.assertIsNotNone(loss)
        self.assertAlmostEqual(loss[0], lane_seconds(500.0))

    def test_the_user_figure_beats_the_table(self):
        loss = pit_lane_loss("Circuit de Spa-Francorchamps", {"spa": 300.0})
        self.assertAlmostEqual(loss[0], lane_seconds(300.0))
        self.assertEqual(loss[1], "spa")

    def test_a_nonsense_length_falls_through_to_nothing(self):
        self.assertIsNone(pit_lane_loss("Circuit of the Americas", {"americas": 0}))


class TestInTheEngine(unittest.TestCase):
    """What the stop plan is actually built with."""

    def test_a_known_track_replaces_the_configured_fallback(self):
        from usd.app import resolve_pit_lane
        from usd.config import Config
        cfg = Config(pit_lane_loss=45.0, leader_pit_loss=50.0)
        # A lane only the table of lengths knows.
        lane = resolve_pit_lane(cfg, "Spa-Francorchamps")
        self.assertTrue(lane.known)
        self.assertEqual(lane.basis, "Spa-Francorchamps")
        self.assertAlmostEqual(lane.seconds, 36.4)
        # The leader keeps the 5s of service the config implied, on the
        # same lane time we use.
        self.assertAlmostEqual(lane.leader_seconds, 41.4)
        self.assertEqual(lane.text, "36s Spa-Francorchamps")

    def test_an_unknown_track_uses_the_config_and_says_so(self):
        from usd.app import resolve_pit_lane
        from usd.config import Config
        cfg = Config(pit_lane_loss=45.0, leader_pit_loss=50.0)
        lane = resolve_pit_lane(cfg, "Nowhere Raceway")
        self.assertFalse(lane.known)
        self.assertEqual(lane.basis, "config")
        self.assertAlmostEqual(lane.seconds, 45.0)
        self.assertAlmostEqual(lane.leader_seconds, 50.0)

    def test_the_readout_warns_about_an_unknown_track(self):
        from usd.app import Engine
        from usd.config import Config
        from usd.model import Snapshot
        eng = Engine(Config(source="rest", log_races=False))
        eng._last_snapshot = Snapshot(track_name="Nowhere Raceway")
        r = eng.readout()
        self.assertTrue(any("pit lane time for 'Nowhere Raceway'" in w
                            for w in r.warnings), r.warnings)
        self.assertEqual(r.pit_lane_text, "30s config")

    def test_measured_stops_in_le_mans_ultimate(self):
        from usd.app import resolve_pit_lane
        from usd.config import Config
        cfg = Config()
        spa = resolve_pit_lane(cfg, "Circuit de Spa-Francorchamps", 138.0, 6982.0)
        endurance = resolve_pit_lane(cfg, "Circuit de Spa-Francorchamps Endurance")
        # Lane and crew together are what was measured; each layout its own.
        self.assertAlmostEqual(spa.seconds + spa.crew, 20.7)
        self.assertAlmostEqual(endurance.seconds + endurance.crew, 48.8)
        self.assertTrue(spa.known)
        # Le Mans without the chicanes has the same pits. By the lane's length it was 41.
        self.assertEqual(
            resolve_pit_lane(cfg, "Circuit de la Sarthe Mulsanne", 226.7, 13561.0).seconds,
            resolve_pit_lane(cfg, "Circuit de la Sarthe").seconds)
        # An LMP2 loses more at the same track.
        self.assertAlmostEqual(resolve_pit_lane(
            cfg, "Circuit de Spa-Francorchamps", car_class="LMP2_ELMS").seconds,
            spa.seconds + 4.5)
        # Your own stops and your own config come first.
        self.assertEqual(resolve_pit_lane(cfg, "Circuit de Spa-Francorchamps",
                                          measured=(22.0, 1)).seconds, 22.0)
        cfg.pit_lane_lengths = {"spa": 500}
        self.assertEqual(resolve_pit_lane(
            cfg, "Circuit de Spa-Francorchamps").basis, "spa")

    def test_raceroom_does_not_get_those(self):
        from usd.app import R3E_CREW, resolve_pit_lane
        from usd.config import Config
        name = "Autodromo Enzo e Dino Ferrari"
        lane = resolve_pit_lane(Config(), name, 103.0, 4909.0, lmu=False)
        self.assertLess(lane.seconds, 30.0)
        self.assertEqual((lane.crew, lane.lmu), (R3E_CREW, False))
        # A figure typed into the config holds in both games.
        fixed = Config(refuel_overhead=2.0)
        for lmu in (True, False):
            self.assertEqual(resolve_pit_lane(fixed, name, lmu=lmu).crew, 2.0)

    def test_another_car_stops_as_its_class_does(self):
        from usd.app import opponent_timing, resolve_pit_lane
        from usd.config import Config
        cfg = Config()

        def loss(theirs, mine="GT3", **where):
            lane = resolve_pit_lane(cfg, "Circuit de Spa-Francorchamps",
                                    car_class=mine, measured=(20.0, 1), **where)
            return opponent_timing(
                cfg, lane, 0.4, fraction=0.1, pace=130.0, laps=3, stops=1,
                uncertain=False, margin=-10.0, per_lap=5.0, car_class=theirs)
        gt3, hyper, lmp2 = loss("GT3"), loss("Hyper"), loss("LMP2")
        # 60% goes in: the short ten laps and two to spare. Tyres half the time.
        self.assertAlmostEqual(gt3.pit_loss, 20.5 + 24.0 + 9.0)
        self.assertAlmostEqual(hyper.pit_loss, gt3.pit_loss + 2.0 - 1.7 / 2)
        self.assertAlmostEqual(lmp2.pit_loss, gt3.pit_loss + 4.5 + 60 * 0.07)
        # A lane you timed is kept as a GT3's: whose it is makes no difference.
        self.assertAlmostEqual(loss("GT3", mine="LMP2").pit_loss, gt3.pit_loss)
        # Nothing of this is known for RaceRoom.
        self.assertEqual(loss("Hyper", lmu=False), loss("GT3", lmu=False))

    def test_new_tyres_are_cold(self):
        from usd.tracks import cold_tyres
        self.assertEqual([cold_tyres("GT3", n) for n in (0, 2, 4)], [0.0, 2.5, 5.0])
        self.assertEqual(cold_tyres("Hyper"), 3.3)

    def test_the_lane_is_learnt_without_the_cold_tyres(self):
        from usd.app import Engine
        from usd.config import Config
        from usd.model import CarSnapshot, Snapshot
        for car, unseen, tyres, kept, lane in (
                ("GT3", False, 4, True, 25.0 - 10 / 3), ("GT3", False, 0, False, 25.0),
                ("LMP2", False, 0, False, 20.5), ("GT3", True, 4, True, 25.0)):
            eng = Engine(Config(source="rest", log_races=False))
            eng._last_snapshot = Snapshot(track_name="Here", cars=[CarSnapshot(
                slot_id=1, is_player=True, car_class=car)],
                others_fuel_unseen=unseen)
            eng._tyres_at_stop = tyres
            eng.estimator.service.last_visit = {"kept": kept}
            eng.estimator.lane.samples.append(25.0)
            eng._harvest()
            self.assertAlmostEqual(eng.learned.lane_loss("Here")[0], lane, places=1)

    def test_an_lmp2_is_filled_slower(self):
        from usd.energy import DEFAULT_LITRE_RATE, litre_rate, tank_seconds
        self.assertAlmostEqual(75 / litre_rate(75.0, tank_seconds("LMP2_ELMS")), 47.0)
        self.assertEqual(litre_rate(100.0, tank_seconds("LMP3")), DEFAULT_LITRE_RATE)

    def test_no_warning_while_the_track_is_not_yet_known(self):
        # Before the first snapshot there is no name to complain about.
        from usd.app import Engine
        from usd.config import Config
        r = Engine(Config(source="rest", log_races=False)).readout()
        self.assertFalse(any("pit lane" in w for w in r.warnings))

    def test_the_console_shows_the_lane_in_force(self):
        from usd.app import Readout
        from usd.estimator import Estimate
        from usd.render import format_readout
        from usd.strategy import CarTiming, FuelSettings, plan_stop
        plan = plan_stop(now=0.0, time_remaining=1800.0,
                         leader=CarTiming(0.4, 208.0), me=CarTiming(0.6, 232.0),
                         fuel_now=25.0,
                         settings=FuelSettings(fuel_per_lap=7.4, tank_capacity=100.0),
                         mc_runs=100, seed=3)
        est = Estimate(ok=True, energy=26.7, energy_per_lap=7.5, my_pace=232.0,
                       leader_pace=208.0, time_remaining=1800.0)
        text = format_readout(Readout(ok=True, plan=plan, estimate=est,
                                      pit_lane_text="36s Spa-Francorchamps"))
        self.assertIn("Pit lane 36s Spa-Francorchamps", text)
        self.assertNotIn("Pit lane", format_readout(
            Readout(ok=True, plan=plan, estimate=est)))


if __name__ == "__main__":
    unittest.main()
