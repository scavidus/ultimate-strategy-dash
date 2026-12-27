"""Damage repair time: read from the game, charged once, never learned as tyres."""

import math
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from usd.app import Engine, Readout
from usd.config import Config
from usd.energy import ServiceLearner
from usd.model import Snapshot
from usd.racelog import RaceLog
from usd.render import format_readout, repair_pays, repair_tile
from usd.sources.rest import (PIT_ESTIMATE_PATH, parse_pit_estimate,
                                  repair_in_pit_menu)
from usd.sources.sim import SimSource
from usd.strategy import (CarTiming, FuelSettings, plan_stop, service_time,
                              stop_chain)
from test_sources import FakeRest

DAMAGED = ["Do Not Repair", "Repair Body", "Repair All"]


def row(choices, current=0):
    return {"name": "DAMAGE:", "currentSetting": current,
            "settings": [{"text": c} for c in choices]}


def answer(damage=0.0, penalties=0.0, **kw):
    """The stop estimate, in the shape the game serves it."""
    return {"brakeDucts": 0.0, "brakes": 0.0, "damage": damage,
            "driverSwap": 0.0, "fuel": 5.2, "penalties": penalties,
            "tires": 4.5, "total": damage + 9.7, "ve": 5.0, **kw}


class TestReadingIt(unittest.TestCase):
    def test_the_menu_row(self):
        self.assertEqual(repair_in_pit_menu([row(["N/A"])]), "clean")
        for i, want in enumerate(("none", "body", "all")):
            self.assertEqual(repair_in_pit_menu([row(DAMAGED, i)]), want)

    def test_an_unknown_menu_is_not_guessed_at(self):
        for bad in ("<HTTP 404>", None, [], [row(["Something new"])],
                    [row(DAMAGED, 9)], [{"name": "TIRES:"}]):
            self.assertIsNone(repair_in_pit_menu(bad), bad)

    def test_the_estimate(self):
        self.assertEqual(parse_pit_estimate(answer(113.4)), (113.4, 0.0))
        self.assertEqual(parse_pit_estimate(answer(0.0, 10.0)), (0.0, 10.0))
        for bad in ("", None, [], {}, {"damage": "30"}, {"damage": -1.0},
                    {"damage": True}, {"damage": float("nan")},
                    {"damage": 99999.0}):
            self.assertIsNone(parse_pit_estimate(bad), bad)

    def source(self):
        class WithEstimate(FakeRest):
            reply = answer()
            asked = 0

            def get(self, path):
                if path == PIT_ESTIMATE_PATH:
                    self.asked += 1
                    if isinstance(self.reply, Exception):
                        raise self.reply
                    return self.reply
                if "receivePitMenu" in path:
                    return [row(DAMAGED, 2)]
                return super().get(path)
        src = WithEstimate()
        src.open()
        return src

    def test_it_reaches_the_snapshot(self):
        src = self.source()
        src.reply = answer(30.0)
        snap = src.read()
        self.assertEqual((snap.repair_seconds, snap.repair_choice), (30.0, "all"))
        self.assertEqual(snap.repair_booked, 30.0)

    def test_a_pending_penalty_does_not_hide_the_damage(self):
        # Recorded: with a penalty pending every service figure reads 0.
        src = self.source()
        src.reply = answer(30.0)
        self.assertEqual(src.refresh_repair(100.0), 30.0)
        src.reply = answer(0.0, penalties=10.0)
        self.assertEqual(src.refresh_repair(110.0), 30.0)
        src.reply = answer(0.0)                      # served, and repaired
        self.assertEqual(src.refresh_repair(120.0), 0.0)

    def test_one_missed_answer_keeps_the_figure_and_silence_drops_it(self):
        src = self.source()
        src.reply = answer(30.0)
        src.refresh_repair(100.0)
        src.reply = OSError("timed out")
        self.assertEqual(src.refresh_repair(103.0), 30.0)
        self.assertIsNone(src.refresh_repair(130.0))
        asked = src.asked
        src.refresh_repair(132.0)                    # backing off
        self.assertEqual(src.asked, asked)

    def test_discover_saves_the_estimate(self):
        src = self.source()
        src.reply = answer(30.0)
        info = src.discover()
        self.assertEqual(info["pit_menu"][PIT_ESTIMATE_PATH]["damage"], 30.0)


class TestWhatIsBooked(unittest.TestCase):
    def test_only_a_repair_the_crew_will_do(self):
        def booked(seconds, choice):
            return Snapshot(repair_seconds=seconds, repair_choice=choice).repair_booked
        self.assertEqual(booked(30.0, "all"), 30.0)
        self.assertEqual(booked(30.0, None), 30.0)       # menu unreadable
        self.assertEqual(booked(30.0, "clean"), 30.0)    # menu read before the hit
        self.assertIsNone(booked(30.0, "none"))
        self.assertIsNone(booked(0.0, "clean"))
        self.assertIsNone(booked(None, None))
        self.assertEqual(booked(None, "all"), 0.0)       # set, length unknown

    def test_the_words(self):
        def tile(seconds, choice):
            return repair_tile(Snapshot(repair_seconds=seconds, repair_choice=choice))
        self.assertEqual(tile(113.4, "all"), ("+113s", "REPAIR ALL", True))
        self.assertEqual(tile(30.0, "body"), ("+30s", "REPAIR BODY", True))
        self.assertEqual(tile(30.0, None), ("+30s", "REPAIR", True))
        self.assertEqual(tile(30.0, "none"), ("NO", "REPAIR  >  CAR DAMAGED", True))
        self.assertEqual(tile(None, "all"), ("?", "REPAIR ALL  >  TIME UNKNOWN", True))
        self.assertEqual(tile(0.0, "clean"), ("NO", "DAMAGE", False))
        self.assertEqual(tile(0.0, None), ("NO", "DAMAGE", False))
        self.assertEqual(repair_tile(None), ("--", "DAMAGE  >  NOT READ", False))

    def test_from_what_loss_it_pays(self):
        def tile(pays, choice="all"):
            return repair_tile(Snapshot(repair_seconds=30.0, repair_choice=choice), pays)
        self.assertEqual(tile(1.2), ("+30s", "REPAIR IF 1.2s A LAP SLOWER", True))
        self.assertEqual(tile(math.inf), ("+30s", "REPAIR NO LONGER PAYS", True))
        self.assertEqual(tile(0.01)[1], "REPAIR IF 0.1s A LAP SLOWER")
        # Set to leave it: no price to win back.
        self.assertEqual(tile(1.2, "none")[1], "REPAIR  >  CAR DAMAGED")


class TestWhenARepairPays(unittest.TestCase):
    def plan(self, stops_left, stop_laps, flag=30, window=None):
        return SimpleNamespace(laps_to_flag=flag, strategy=SimpleNamespace(
            stops_left=stops_left, stop_laps=stop_laps, window=window))

    def test_over_the_laps_after_the_stop(self):
        self.assertAlmostEqual(repair_pays(self.plan(1, (5,)), 30.0, 28.0), 1.2)
        self.assertAlmostEqual(repair_pays(self.plan(2, (5, 20)), 30.0, 28.0), 1.2)

    def test_from_the_first_lap_the_stop_can_be_made_on(self):
        # Planned on lap 29 of 30 it read 30 s a lap.
        self.assertAlmostEqual(
            repair_pays(self.plan(1, (29,), window=(5, 29)), 30.0, 28.0), 1.2)
        # An extra stop now asks less than waiting for a late window.
        self.assertAlmostEqual(
            repair_pays(self.plan(1, (28,), window=(26, 28)), 30.0, 28.0), 2.0)

    def test_with_no_stop_planned_the_lane_counts_too(self):
        self.assertAlmostEqual(repair_pays(self.plan(0, ()), 30.0, 28.0), 58.0 / 29)

    def test_too_late_and_nothing_to_say(self):
        self.assertEqual(repair_pays(self.plan(0, (), 1), 30.0, 28.0), math.inf)
        self.assertIsNone(repair_pays(self.plan(1, (5,)), 0.0, 28.0))
        self.assertIsNone(repair_pays(None, 30.0, 28.0))


def settings(**kw):
    base = dict(fuel_per_lap=4.0, tank_capacity=100.0, reserve=1.0,
                refuel_rate=2.5, refuel_overhead=3.0, pit_lane_loss=40.0,
                pit_exit_fraction=0.0, pit_lane_fuel=0.0)
    return FuelSettings(**{**base, **kw})


def plan(fuel, remaining, repair=0.0, **kw):
    return plan_stop(now=0.0, time_remaining=remaining,
                     leader=CarTiming(0.4, 94.5, 1, 34.0),
                     me=CarTiming(0.3, 109.5), fuel_now=fuel,
                     settings=settings(fuel_per_lap=3.1, repair_time=repair, **kw),
                     sigma_leader=0.7, sigma_me=0.6, mc_runs=300, seed=3)


class TestThePlan(unittest.TestCase):
    def test_it_is_charged_once_at_the_next_stop(self):
        clean = stop_chain(70, 1, 5.0, 95.0, settings())
        hurt = stop_chain(70, 1, 5.0, 95.0, settings(repair_time=30.0))
        self.assertGreater(len(clean), 1)
        self.assertEqual([c.crossing for c in hurt], [c.crossing for c in clean])
        self.assertAlmostEqual(hurt[0].seconds - clean[0].seconds, 30.0)
        for a, b in zip(clean[1:], hurt[1:]):
            self.assertAlmostEqual(a.seconds, b.seconds)

    def test_it_goes_on_top_of_fuel_and_tyres(self):
        # Recorded in game: 129.9 repair + 5.2 fuel + 4.5 tyres = 139.6 total.
        p = plan(30.0, 2400.0, repair=30.0, other_service_time=13.0)
        s = settings(fuel_per_lap=3.1, other_service_time=13.0)
        self.assertAlmostEqual(p.stop_time, service_time(p.add, s)[1] + 30.0)

    def test_a_long_repair_means_fewer_laps(self):
        whole, hurt = plan(30.0, 2400.0), plan(30.0, 2400.0, repair=130.0)
        self.assertLess(hurt.laps_to_flag, whole.laps_to_flag)
        self.assertLess(hurt.fill_to_exact, whole.fill_to_exact)

    def test_safe_still_covers_the_repair_being_called_off(self):
        whole, hurt = plan(30.0, 2400.0), plan(30.0, 2400.0, repair=130.0)
        self.assertGreaterEqual(hurt.recommended_laps, whole.laps_to_flag)

    def test_that_cover_never_cries_for_more_than_a_tank(self):
        # 100% is what there is. A repair that may not happen is no reason to
        # say the tank cannot hold the safe load when it holds the plan's.
        for remaining in range(2400, 5200, 100):
            whole = plan(10.0, float(remaining))
            hurt = plan(10.0, float(remaining), repair=130.0)
            if hurt.recommended_limited:
                self.assertTrue(whole.recommended_limited or whole.tank_limited,
                                remaining)

    def test_skipping_the_repair_is_never_sold_as_time_won(self):
        # One stop left, and saving could take it away.
        whole, hurt = plan(60.0, 2080.0), plan(60.0, 2080.0, repair=130.0)
        self.assertEqual(whole.strategy.stops_left, 1)
        self.assertEqual(hurt.strategy.stops_left, 1)
        self.assertLess(hurt.strategy.save.gain_seconds,
                        whole.strategy.save.gain_seconds + 15.0)

    def test_a_stop_made_for_the_repair_alone_is_still_a_stop(self):
        # The repair takes a lap off the race, so no fuel is needed - but the
        # car is short without it, and a stop that repairs is really made.
        p = plan(60.0, 2080.0, repair=130.0)
        self.assertEqual(p.add, 0.0)
        self.assertEqual(p.strategy.stops_left, 1)
        self.assertGreater(p.pit_loss, 130.0)
        self.assertGreater(p.recommended_add, 0.0)   # SAFE: if it is called off

    def test_no_stop_no_repair_in_the_plan(self):
        p = plan(96.0, 1500.0, repair=130.0)
        self.assertEqual(p.strategy.stops_left, 0)
        self.assertEqual(p.laps_to_flag, plan(96.0, 1500.0).laps_to_flag)


class TestNeverLearnedAsTyres(unittest.TestCase):
    def visit(self, learner, repair_in, stand_after):
        """Fill 20% to 90%, then stand; the repair is done part-way."""
        t, level = 1000.0, 20.0
        learner.update(t, level, False, 10, 4000.0, 10.0, repair=repair_in)
        while level < 90.0:
            t += 1.0
            level = min(90.0, level + 2.5)
            learner.update(t, level, True, 10, 4100.0, 10.0, repair=repair_in)
        for i in range(int(stand_after)):
            t += 1.0
            left = None if repair_in is None or i > stand_after / 2 else repair_in
            learner.update(t, level, True, 10, 4100.0, 10.0, repair=left)
        learner.update(t + 1.0, level, False, 10, 4200.0, 10.0)

    def test_a_thirty_second_repair_is_not_a_tyre_change(self):
        s = ServiceLearner()
        self.visit(s, 30.0, 33.0)
        self.assertIsNone(s.measured)
        self.assertIsNone(s.last_stop)
        self.assertEqual(s.last_visit["repair"], 30.0)
        self.assertIn("repairs", s.last_visit["why"])

    def test_the_next_stop_without_damage_is_learned_again(self):
        s = ServiceLearner()
        self.visit(s, 30.0, 33.0)
        self.visit(s, None, 16.0)
        self.assertAlmostEqual(s.measured, 16.0, delta=1.5)
        self.assertNotIn("repair", s.last_visit)


class TestInTheApp(unittest.TestCase):
    def readout(self, repair):
        src = SimSource(duration=6 * 3600.0, speed=1.0, start_at=5.4 * 3600.0,
                        fuel_ratio=0.84, player_energy=38.0,
                        repair_seconds=repair)
        # Lap times and burn given: nothing has to be driven to learn them.
        engine = Engine(Config(source="sim", log_races=False,
                               manual_energy_per_lap=7.4, manual_my_pace=232.0,
                               manual_leader_pace=208.0), source=src)
        engine.poll()
        r = engine.readout()
        self.assertTrue(r.ok, r.status)
        return r

    def test_the_simulated_damage_reaches_the_plan_and_the_log(self):
        clean, hurt = self.readout(0.0), self.readout(60.0)
        self.assertAlmostEqual(hurt.plan.pit_loss - clean.plan.pit_loss, 60.0,
                               delta=8.0)      # a lap less fuel, at most
        self.assertEqual(repair_tile(hurt.snapshot)[:2], ("+60s", "REPAIR ALL"))
        self.assertEqual(repair_tile(clean.snapshot)[:2], ("NO", "DAMAGE"))
        p = hurt.plan
        self.assertAlmostEqual(hurt.repair_pays, repair_pays(p, 60.0, 41.0), delta=1.0)
        self.assertIsNone(clean.repair_pays)
        self.assertIn("wins its time back only if", format_readout(hurt))
        logged = RaceLog.row(hurt)
        self.assertEqual((logged["repair_s"], logged["repair_set"]), (60.0, "all"))

    def test_damage_is_for_practice_and_never_saved(self):
        from dataclasses import asdict
        self.assertNotIn("sim_repair", asdict(Config()))


if __name__ == "__main__":
    unittest.main()
