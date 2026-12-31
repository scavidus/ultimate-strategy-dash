"""Who has the lead when the flag falls, and how long the leader's stop is."""

import unittest

from usd.app import Engine, PitLane, opponent_timing
from usd.config import Config
from usd.estimator import Estimator, lap_fraction_of
from usd.model import CarSnapshot, Snapshot
from usd.strategy import (CarTiming, lap_count_distribution,
                              predict_race_end)

LANE = PitLane(30.0, 30.0, "test", True)


def other(**kw):
    args = dict(fraction=0.5, pace=100.0, laps=20, stops=1, uncertain=False,
                margin=-10.0, per_lap=3.0)
    args.update(kw)
    cfg = args.pop("cfg", Config())
    return opponent_timing(cfg, LANE, 0.4, **args)


class TestTheLeadersStop(unittest.TestCase):
    def test_it_takes_as_long_as_the_energy_they_need(self):
        short, long = other(margin=-5.0), other(margin=-25.0)
        # 20 laps more at 3% each is 60%, at 0.4 s a percent.
        self.assertAlmostEqual(long.pit_loss - short.pit_loss, 24.0)

    def test_it_fits_the_stop_in_the_race_log(self):
        # Road Atlanta, 28 Sep 2026: 32.7 laps short at 2.353% each, filled
        # from 1% to 81%, 84 s lost. No lane length known: the config's 45 s.
        t = opponent_timing(Config(), PitLane(45.0, 45.0, "config", False), 0.4,
                            fraction=0.0, pace=71.5, laps=84, stops=1,
                            uncertain=False, margin=-32.7, per_lap=2.353)
        self.assertAlmostEqual(t.pit_loss, 84.0, delta=6.0)

    def test_two_stops_share_what_is_needed(self):
        t = other(stops=2, margin=-48.0)           # 150% with the spare
        one = other(stops=1, margin=-23.0)         # 75%
        self.assertAlmostEqual(t.pit_loss, one.pit_loss)

    def test_a_stop_nobody_can_size_is_half_a_tank_with_doubt(self):
        t = other(margin=0.0, per_lap=None)
        self.assertAlmostEqual(t.pit_loss, other(margin=-44.0 / 3.0).pit_loss)
        self.assertGreater(t.pit_loss_sigma, 10.0)

    def test_just_short_may_need_no_stop_just_enough_may_need_a_splash(self):
        # 0.3 of a lap short over twenty: saved nearly every time.
        t = other(margin=-0.3, uncertain=True, laps_aboard=19.7)
        self.assertEqual((t.pit_stops_remaining, t.other_stops), (0, 1))
        self.assertLess(t.other_chance, 0.15)
        # Two laps short is a tenth of the burn: the stop, more often than not.
        t = other(margin=-2.0, uncertain=True, laps_aboard=18.0)
        self.assertEqual((t.pit_stops_remaining, t.other_stops), (1, 0))
        self.assertLess(t.other_chance, 0.5)
        # In the pits already: that stop is being made.
        t = other(margin=-0.3, uncertain=True, laps_aboard=19.7, spent=5.0)
        self.assertEqual((t.pit_stops_remaining, t.pit_stops_uncertain), (1, False))
        t = other(stops=0, margin=0.3, uncertain=True)
        self.assertEqual(t.other_stops, 1)
        self.assertLess(t.other_pit_loss, 35.0)

    def test_a_number_in_the_config_still_fixes_it(self):
        cfg = Config(leader_pit_loss=50.0)
        t = opponent_timing(cfg, PitLane(30.0, 35.0, "x", True), 0.4,
                            fraction=0.5, pace=100.0, laps=1, stops=1,
                            uncertain=False, margin=-30.0, per_lap=3.0)
        self.assertEqual((t.pit_loss, t.tyre_time), (35.0, 0.0))

    def test_tyres_nobody_can_see_are_in_the_odds(self):
        leader = CarTiming(0.5, 100.0, 1, 60.0)
        me = CarTiming(0.0, 105.0)
        sure = lap_count_distribution(0, 1000, leader, me, 0, 0, seed=1)
        unsure = lap_count_distribution(
            0, 1000, CarTiming(0.5, 100.0, 1, 60.0, tyre_time=60.0), me, 0, 0,
            seed=1)
        self.assertEqual(len(sure), 1)
        self.assertEqual(len(unsure), 2)


class TestTheLeadAtTheFlag(unittest.TestCase):
    # The leader is 20 s up the road and owes a stop of 60 s.
    LEADER = CarTiming(0.5, 100.0, 1, 60.0, laps_done=20)
    SECOND = CarTiming(0.3, 100.0, laps_done=20)
    ME = CarTiming(0.2, 115.0, laps_done=17)

    def end(self, rivals=(), leader=None, me=None, left=1000.0, **kw):
        return predict_race_end(0.0, left, leader or self.LEADER, me or self.ME,
                                rivals=rivals, contest=True, **kw)

    def test_a_stop_hands_the_flag_to_the_car_behind(self):
        # Second crosses at 70, 170 ... 1070. The leader, stopped, at 1010
        # on the lap BEFORE that one's.
        e = self.end((self.SECOND,))
        self.assertEqual(e.flag_by, 0)
        self.assertAlmostEqual(e.leader_finish_time, 1070.0)

    def test_without_a_stop_to_come_the_leader_keeps_it(self):
        leader = CarTiming(0.5, 100.0, laps_done=20)
        alone = predict_race_end(0.0, 1000.0, leader, self.ME)
        e = self.end((self.SECOND,), leader=leader)
        self.assertEqual(e.flag_by, -1)
        self.assertEqual(e.leader_finish_time, alone.leader_finish_time)
        self.assertEqual(e.my_laps_remaining, alone.my_laps_remaining)

    def test_the_car_behind_stopping_too_changes_nothing(self):
        second = CarTiming(0.3, 100.0, 1, 60.0, laps_done=20)
        self.assertEqual(self.end((second,)).flag_by, -1)

    def test_a_car_a_lap_down_never_takes_it(self):
        lapped = CarTiming(0.9, 100.0, laps_done=18)
        self.assertEqual(self.end((lapped,)).flag_by, -1)

    def test_you_inherit_it_when_they_stop(self):
        me = CarTiming(0.3, 100.0, laps_done=20)
        e = self.end(me=me)
        self.assertTrue(e.i_am_leader)
        self.assertAlmostEqual(e.leader_finish_time, 1070.0)
        # ...but not when you owe the same stop.
        self.assertFalse(self.end(me=me, my_stop_delays={5: 60.0}).i_am_leader)

    def test_you_lose_it_when_you_stop(self):
        me = CarTiming(0.5, 100.0, laps_done=20)
        kw = dict(leader=me, me=me, i_am_leader=True)
        self.assertTrue(self.end((self.SECOND,), **kw).i_am_leader)
        e = self.end((self.SECOND,), my_stop_delays={5: 60.0}, **kw)
        self.assertFalse(e.i_am_leader)
        self.assertEqual(e.flag_by, 0)

    def odds(self, rivals, **kw):
        return lap_count_distribution(0.0, 1000.0, self.LEADER, self.ME, 0.5,
                                      0.5, rivals=rivals, seed=1, runs=400, **kw)

    def test_the_odds_agree_with_the_plan(self):
        for rivals in ((), (self.SECOND,)):
            dist = self.odds(rivals, contest=True)
            self.assertEqual(max(dist, key=dist.get),
                             self.end(rivals).my_laps_remaining)

    def test_a_shadow_behind_does_not_bring_the_flag_forward(self):
        # Cars scattered separately would have the first of them home early
        # every time: two level with the leader must change nothing.
        leader = CarTiming(0.5, 100.0, laps_done=20)
        a = lap_count_distribution(0.0, 1000.0, leader, self.ME, 3.0, 3.0,
                                   seed=1, contest=True)
        b = lap_count_distribution(0.0, 1000.0, leader, self.ME, 3.0, 3.0,
                                   seed=1, contest=True, rivals=(leader, leader))
        self.assertEqual(a, b)

    def test_many_stops_are_not_stepped_over(self):
        thirsty = CarTiming(0.5, 100.0, 8, 90.0, laps_done=20)
        plain = predict_race_end(0.0, 9000.0, thirsty, self.ME)
        field = self.end((thirsty,), left=9000.0,
                         leader=CarTiming(0.0, 100.0, laps_done=2))
        self.assertAlmostEqual(field.leader_finish_time, plain.leader_finish_time)


class TestFromTelemetry(unittest.TestCase):
    def test_the_front_of_the_field_is_measured(self):
        est = Estimator()
        for lap in range(1, 6):
            for part in (0.02, 0.5):
                t = (lap - 1 + part) * 100.0
                cars = [CarSnapshot(
                    slot_id=n, driver=f"D{n}", is_player=n == 9,
                    place_overall=n, laps_completed=lap, last_lap_time=100.0,
                    time_into_lap=part * 100, lap_fraction_direct=part,
                    energy_pct=None if n == 3 else 90.0 - 3.0 * (lap + part))
                    for n in (1, 2, 3, 9)]
                est.update(Snapshot(
                    session_elapsed=t, session_time_remaining=3000.0 - t,
                    virtual_energy=cars[-1].energy_pct, fuel_ratio=1.0,
                    cars=cars))
        e = est.estimate()
        # Third has no reading, and ninth is us.
        self.assertEqual([r.name for r in e.rivals], ["D2"])
        self.assertEqual(e.leader_stops_basis, "energy")
        self.assertEqual(e.rivals[0].stops, e.leader_stops_estimated)
        # Set by hand, how much they need is still known.
        s = est.estimate(leader_stops_override=2)
        self.assertEqual((s.leader_stops_estimated, s.leader_stops_basis), (2, "set"))
        self.assertEqual(s.leader_stop_margin_laps, e.leader_stop_margin_laps)

    def test_a_leader_who_runs_dry_still_owes_the_stop(self):
        # Le Mans, 31 Dec 2026: 0.4%, then 0 to the pits, and no stop was counted.
        est = Estimator()

        def at(lap, part, level):
            t = (lap - 1 + part) * 100.0
            est.update(Snapshot(
                session_elapsed=t, session_time_remaining=3000.0 - t,
                virtual_energy=50.0, fuel_ratio=1.0, cars=[CarSnapshot(
                    slot_id=n, driver=f"D{n}", is_player=n == 9, place_overall=n,
                    laps_completed=lap, last_lap_time=100.0, time_into_lap=part * 100,
                    lap_fraction_direct=part, energy_pct=level if n == 1 else 50.0)
                    for n in (1, 9)]))
            return est.estimate()
        for lap in range(1, 6):
            for part in (0.02, 0.5):
                before = at(lap, part, 17.0 - 3.0 * (lap + part))
        self.assertLess(before.leader_energy, 1.0)
        dry = at(5, 0.9, 0.0)
        self.assertEqual((dry.leader_stops_basis, dry.leader_stops_estimated),
                         ("energy", before.leader_stops_estimated))
        self.assertGreater(dry.leader_stops_estimated, 0)
        self.assertEqual(dry.leader_energy_per_lap, before.leader_energy_per_lap)
        self.assertGreater(at(6, 0.1, 80.0).leader_energy, 79.0)
        # From plenty to nothing is a reading that fails, not a dry tank.
        self.assertEqual(at(6, 0.2, 0.0).leader_stops_basis, "guess")

    def test_time_standing_in_the_box_is_not_distance(self):
        car = CarSnapshot(slot_id=1, time_into_lap=70.0, lap_fraction_direct=0.1)
        self.assertEqual(lap_fraction_of(car, 5000.0, 100.0), 0.7)
        self.assertEqual(lap_fraction_of(car, 5000.0, 100.0, stopped=True), 0.1)


if __name__ == "__main__":
    unittest.main()
