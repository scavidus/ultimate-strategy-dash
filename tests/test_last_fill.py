"""Nothing new after the last stop (the owner, 19 Dec 2026, Watkins Glen).

The fill left out an extra lap the odds had at zero; with the hose out it
turned up, and nothing could be done about it any more.
"""
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

from usd import strategy
from usd.app import resolve_pit_lane
from usd.config import Config
from usd.render import extra_lap_aboard, risk_label
from usd.strategy import (CarTiming, FuelSettings, lap_count_distribution,
                              plan_stop)
from usd.tracks import PIT_LANE_LENGTH_M, net_lane_loss
from usd.ui import RISKY, SAFE, pill_colour

GLEN = FuelSettings(
    fuel_per_lap=3.033, tank_capacity=100.0, reserve=1.0, refuel_rate=2.45,
    refuel_overhead=3.0, pit_lane_loss=28.2, pit_lane_fuel=0.3,
    pit_loss_sigma=5.0)


def plan(remaining, fuel=3.0, at=0.95, settings=GLEN, leader_at=0.5, **kw):
    return plan_stop(
        now=0.0, time_remaining=remaining, leader=CarTiming(leader_at, 95.0),
        me=CarTiming(at, 108.0), fuel_now=fuel, settings=settings,
        sigma_leader=0.5, sigma_me=0.5, mc_runs=400, seed=3, **kw)


class TestSlack(unittest.TestCase):
    def test_how_near_the_next_lap_is(self):
        # No scatter: crossings at 100, 200, 300; the flag at 250.
        slack = {}
        dist = lap_count_distribution(
            0.0, 250.0, CarTiming(0.0, 50.0), CarTiming(0.0, 100.0), 0.0, 0.0,
            runs=5, seed=1, slack=slack)
        self.assertEqual(dist, {3: 1.0})
        self.assertAlmostEqual(slack[3], 50.0)

    def test_against_the_clock(self):
        slack = {}
        lap_count_distribution(
            0.0, 250.0, CarTiming(0.0, 50.0), CarTiming(0.0, 100.0), 0.0, 0.0,
            runs=5, seed=1, on_the_clock=True, slack=slack)
        self.assertAlmostEqual(slack[3], 50.0)


class TestTheLastFill(unittest.TestCase):
    def cushioned(self):
        """Races where only the cushion adds the lap, with and without it."""
        for k in range(50):             # where the flag falls in your lap
            with mock.patch.object(strategy, "FILL_CUSHION", 0.0):
                bare = plan(2000.0, leader_at=k / 50)
            full = plan(2000.0, leader_at=k / 50)
            if full.fill_to > bare.fill_to + 0.5:
                yield bare, full

    def test_a_lap_only_seconds_away_is_in_the_fill(self):
        found = list(self.cushioned())
        self.assertTrue(found)
        for bare, full in found:
            self.assertEqual(bare.extra_lap_probability, 0.0)
            self.assertAlmostEqual(full.fill_to - bare.fill_to, 3.033, places=3)
            self.assertAlmostEqual(full.fill_to, full.fill_to_one_more, places=3)
            self.assertAlmostEqual(full.strategy.last_stop.fill_to,
                                   full.fill_to, places=3)

    def test_and_only_in_the_fill(self):
        for bare, full in self.cushioned():
            for name in ("laps_to_flag", "recommended_laps", "recommended_limited",
                         "tank_limited", "waiting_covers", "fill_to_exact"):
                self.assertEqual(getattr(full, name), getattr(bare, name), name)
            self.assertEqual(full.strategy.stops_left, bare.strategy.stops_left)
            self.assertEqual(full.strategy.stop_laps, bare.strategy.stop_laps)

    def test_never_over_the_tank(self):
        with mock.patch.object(strategy, "FILL_CUSHION", 1e9):
            p = plan(2100.0, settings=replace(GLEN, tank_capacity=62.0))
        self.assertLessEqual(p.fill_to, 62.0 + 1e-9)
        self.assertFalse(p.recommended_limited)

    def test_not_without_a_stop(self):
        with mock.patch.object(strategy, "FILL_CUSHION", 1e9):
            p = plan(1000.0, fuel=90.0)
        with mock.patch.object(strategy, "FILL_CUSHION", 0.0):
            bare = plan(1000.0, fuel=90.0)
        self.assertEqual(p.strategy.stops_left, 0)
        self.assertEqual(p.fill_to, bare.fill_to)


class TestAnUnknownLane(unittest.TestCase):
    def test_the_default_is_like_the_lanes_we_know(self):
        # About 45 m/s round: what a GT3 does at all of these.
        known = [net_lane_loss(m, 120.0, 5400.0) for m in PIT_LANE_LENGTH_M.values()]
        lane = resolve_pit_lane(Config(), "Nowhere Raceway")
        self.assertFalse(lane.known)
        self.assertLess(lane.seconds, max(known))
        self.assertGreater(lane.seconds, min(known) - 2.0)

    def test_and_more_in_doubt(self):
        cfg = Config()
        self.assertGreater(cfg.pit_loss_uncertainty_unknown, cfg.pit_loss_uncertainty)


class TestCovered(unittest.TestCase):
    def plan(self, **kw):
        return SimpleNamespace(**{**dict(
            distribution_available=True, extra_lap_probability=0.002,
            lap_probabilities={28: 0.998, 29: 0.002}, laps_to_flag=28,
            recommended_laps=29, recommended_limited=False, waiting_covers=False,
            finishes_on_this_tank=True, short_if_extra_lap=False, or_laps=0,
            strategy=SimpleNamespace(stops_left=0, only_if_saving=False)), **kw})

    def test_aboard_is_green(self):
        p = self.plan()
        self.assertTrue(extra_lap_aboard(p))
        self.assertEqual(risk_label(p)[0], "ENOUGH FOR EXTRA LAP")
        self.assertEqual(pill_colour(p), SAFE)

    def test_short_of_it_is_not(self):
        p = self.plan(short_if_extra_lap=True)
        self.assertEqual(risk_label(p)[0], "EXTRA LAP UNLIKELY")
        self.assertEqual(pill_colour(p), RISKY)

    def test_nor_with_a_stop_to_come(self):
        p = self.plan(strategy=SimpleNamespace(stops_left=1, only_if_saving=False))
        self.assertEqual(risk_label(p)[0], "EXTRA LAP UNLIKELY")


class TestASplashIsForHardLapsToo(unittest.TestCase):
    """Running short must never happen: found by the review of 24 Dec 2026."""

    def test_nearly_dry_with_a_lap_to_go(self):
        # The stop is there because the tank does not reach the flag at all,
        # not by the timeline: its fill was for the burn of the moment, 4.58.
        from usd.strategy import _laps_of_fuel_needed
        s = FuelSettings(fuel_per_lap=3.98, tank_capacity=100.0, reserve=0.8,
                         refuel_rate=4.4, refuel_overhead=3.0,
                         pit_lane_loss=41.7, safe_per_lap=4.38,
                         pit_loss_sigma=4.0)
        p = plan_stop(
            now=1000.0, time_remaining=109.7, fuel_now=8.81, settings=s,
            leader=CarTiming(0.917, 91.24, pit_stops_uncertain=True,
                             laps_done=2),
            me=CarTiming(0.539, 102.46), seed=1, mc_runs=300,
            sigma_leader=2.07, sigma_me=1.96, stay_out_chance=0.05)
        last = p.strategy.last_stop
        self.assertEqual(p.strategy.stops_left, 1)
        hard = (_laps_of_fuel_needed(p.recommended_laps, last.crossing, s)
                * s.safe_per_lap + s.reserve)
        for fill in (last.fill_to, last.fill_to_exact):
            self.assertGreaterEqual(fill, hard - 1e-6)


if __name__ == "__main__":
    unittest.main()
