"""What the first RaceRoom race showed (Imola, 23 Dec 2026): the leader's stop,
the opening lap, litres to add, and the finish screen."""
import math
import tkinter as tk
import unittest
from types import SimpleNamespace

from usd.app import FINISHED, Engine, Readout
from usd.config import Config
from usd.estimator import Estimate, Estimator
from usd.model import CarSnapshot, Snapshot
from usd.render import (Finish, advice, fill_view,
                            finish_view, goal_view, risk_label, to_add)
from usd.ui import BAD, PANEL, SAFE, WARN, Overlay
from usd.strategy import (CarTiming, lap_count_distribution,
                              window_crossings)

LAP = 103.0


def frame(laps_driven: float, fuel: float = 60.0, leader_class="DTM 2026",
          unseen=True, must_stop=False, tank=105.0, leader_stops=0,
          opening=117.0, length=1765.0, window=None, served=None, stops=0,
          in_pits=False, axles=(), tyres_rule=None, menu=None, min_stop=0.0):
    """The field `laps_driven` laps in, the leader a tenth of a lap ahead."""
    cars = []
    for slot, place, ahead, cls in ((3, 1, 0.1, leader_class),
                                    (7, 2, 0.0, "DTM 2026")):
        at = laps_driven + ahead
        laps = int(at)
        cars.append(CarSnapshot(
            slot_id=slot, driver=str(slot), car_class=cls, place_overall=place,
            is_player=slot == 7, laps_completed=laps, lap_distance=(at - laps) * 4909,
            lap_fraction_direct=at - laps, stops_completed=leader_stops
            if slot == 3 else stops, in_pits=in_pits and slot == 7,
            last_lap_time=-1.0 if not laps else opening if laps == 1 else LAP))
    t = laps_driven * LAP
    return Snapshot(
        session_elapsed=t, session_end_time=length,
        session_time_remaining=max(0.0, length - t), track_length=4909,
        session_type="RACE1", green_flag=True, fuel=fuel - 2.6 * laps_driven,
        fuel_is_reported=True, fuel_capacity=tank, fuel_capacity_from="car",
        has_energy=False, cars=cars, source="r3e", others_fuel_unseen=unseen,
        must_stop=must_stop or window is not None, menu_adds=True,
        pit_window=window and (window[0] - t, window[1] - t),
        stop_served=served, stop_tyres=tyres_rule, axles_in_hand=axles,
        pit_menu_tyres=menu, min_stop=min_stop)


def drive(until: float, **kw) -> Engine:
    eng = Engine(Config(source="r3e", log_races=False))
    clock = SimpleNamespace(now=0.0)
    eng.estimator.clock._clock = lambda: clock.now
    for n in range(int(until * 10) + 1):
        snap = frame(n / 10, **kw)
        clock.now = snap.session_elapsed
        eng.estimator.update(snap)
        eng._last_snapshot = snap
    return eng


class TestTheLeadersStop(unittest.TestCase):
    def basis(self, **kw):
        return drive(5.3, **kw).estimator.estimate().leader_stops_basis

    def test_a_race_on_half_a_tank_needs_none(self):
        self.assertEqual(self.basis(), "tank")

    def test_it_stays_a_guess_when_it_cannot_be_known(self):
        self.assertEqual(self.basis(tank=40.0), "guess")       # too small
        self.assertEqual(self.basis(leader_class="GTR 1"), "guess")
        self.assertEqual(self.basis(unseen=False), "guess")    # LMU

    def test_an_obligatory_stop_that_is_made_is_behind_them(self):
        self.assertEqual(self.basis(must_stop=True, leader_stops=1), "tank")

    def test_one_still_to_be_made_is_certain(self):
        est = drive(5.3, must_stop=True).estimator.estimate()
        self.assertEqual((est.leader_stops_estimated, est.leader_stops_basis,
                          est.leader_stops_uncertain), (1, "obliged", False))

    def test_the_count_is_sure_early(self):
        r = drive(5.3, fuel=30.0).readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(r.plan.extra_lap_probability, 0.0)
        # Thirteen laps out the pace may still drift by one lap less.
        r = drive(8.3, fuel=30.0).readout()
        self.assertEqual(risk_label(r.plan)[0], "LAP COUNT SURE")

    def test_a_needless_stop_still_counts_for_something(self):
        me = CarTiming(lap_fraction=0.8, lap_time=100.0)
        # The leader crosses 5 s after zero; a stop of theirs is 40 s more.
        args = dict(now=0.0, time_remaining=995.0, me=me, sigma_leader=0.1,
                    sigma_me=0.1, seed=1)
        leader = dict(lap_fraction=0.0, lap_time=100.0, pit_loss=40.0)
        sure = lap_count_distribution(leader=CarTiming(**leader), **args)
        some = lap_count_distribution(
            leader=CarTiming(needless_stop=0.05, **leader), **args)
        guess = lap_count_distribution(
            leader=CarTiming(pit_stops_uncertain=True, **leader), **args)
        self.assertNotEqual(sure, some)
        self.assertLess(max(sure.values()) - max(some.values()), 0.1)
        self.assertGreater(max(some.values()), max(guess.values()))


class TestWhoLeadsAfterTheStops(unittest.TestCase):
    """Zandvoort, 23 Dec 2026: a slow car that had not stopped yet led, and
    the lap count went by its pace."""

    def field(self, until, slow=106.0, pits=False, glitch=False):
        """Car 3 leads, a stop to make; car 5 has made it, 20 s back."""
        eng = Engine(Config(source="r3e", log_races=False))
        clock = SimpleNamespace(now=0.0)
        eng.estimator.clock._clock = lambda: clock.now
        for n in range(int(until * 20) + 1):
            snap = frame(n / 20, window=(300.0, 900.0), fuel=60.0)
            at = n / 20 - 0.1
            laps = max(0, int(at))
            if glitch and n == int(until * 20):
                laps += 1
            snap.cars[0].last_lap_time = slow if n / 20 > 2 else -1.0
            snap.cars.append(CarSnapshot(
                slot_id=5, driver="5", car_class="DTM 2026", place_overall=3,
                laps_completed=laps, lap_fraction_direct=max(0.0, at) % 1.0,
                stops_completed=1, last_lap_time=LAP - 1 if laps > 1 else 117.0))
            if pits and n / 20 > until - 0.2:
                snap.cars[0].in_pits = True
                snap.cars[0].laps_completed = int(until - 0.2 + 0.1)
                snap.cars[0].lap_fraction_direct = (until - 0.2 + 0.1) % 1.0
            clock.now = snap.session_elapsed
            eng.estimator.update(snap)
            eng.estimator.estimate()
            eng._last_snapshot = snap
        return eng

    def test_the_one_that_made_it_is_asked(self):
        est = self.field(6.5).estimator.estimate()
        self.assertEqual(est.leader_stops_basis, "obliged")
        self.assertEqual([(r.name, r.stops) for r in est.rivals], [("5", 0)])

    def test_the_slow_leader_does_not_end_the_race(self):
        a, b = (self.field(6.5, slow=s).readout().plan for s in (104.0, 108.0))
        self.assertEqual(a.laps_to_flag, b.laps_to_flag)
        self.assertAlmostEqual(a.race_end.leader_finish_time,
                               b.race_end.leader_finish_time, delta=0.01)

    def test_time_in_the_pits_is_not_counted_twice(self):
        est = self.field(6.5, pits=True).estimator.estimate()
        self.assertGreater(est.leader_stop_spent, 10.0)

    def test_a_lap_counted_a_frame_early_is_no_leader(self):
        self.assertEqual(self.field(6.5, glitch=True).estimator.estimate().rivals, [])


class TestAMinimumStop(unittest.TestCase):
    """Zandvoort, 24 Dec 2026: 40 s, counted from the pit lane entry. The crew
    let go 27.8 s after it, and the way out was the driver's to wait."""

    WINDOW = dict(window=(300.0, 900.0), length=1200.0, fuel=60.0)

    def test_nobody_is_quicker_than_that(self):
        free = drive(3.3, **self.WINDOW).readout().plan
        held = drive(3.3, min_stop=60.0, **self.WINDOW).readout().plan
        self.assertLess(free.pit_loss, 55.0)
        self.assertAlmostEqual(held.pit_loss, 60.0)
        # The leader has to wait as well.
        self.assertGreater(held.race_end.leader_finish_time,
                           free.race_end.leader_finish_time + 5.0)

    def test_a_stop_that_takes_longer_anyway_is_no_different(self):
        a, b = (drive(3.3, min_stop=m, **self.WINDOW).readout().plan
                for m in (0.0, 20.0))
        self.assertEqual(a.pit_loss, b.pit_loss)
        self.assertEqual(a.race_end, b.race_end)

    def test_litres_are_free_while_waiting(self):
        kw = {**self.WINDOW, "fuel": 34.5}
        self.assertTrue(drive(3.3, **kw).readout().plan.tank_does)
        self.assertFalse(drive(3.3, min_stop=60.0, **kw).readout().plan.tank_does)
        # No time for them in a stop that is hardly held.
        self.assertTrue(drive(3.3, min_stop=20.0, **kw).readout().plan.tank_does)

    def test_made_it_no_longer_counts(self):
        kw = {**self.WINDOW, "fuel": 30.0}
        a, b = (drive(5.3, min_stop=m, served=True, stops=1, **kw).readout().plan
                for m in (0.0, 60.0))
        self.assertEqual(a.pit_loss, b.pit_loss)

    def in_the_lane(self, left, box=None):
        eng = drive(4.9, menu=2, min_stop=40.0, **self.WINDOW)
        eng.readout()
        snap = frame(5.0, menu=2, min_stop=40.0, in_pits=True, **self.WINDOW)
        snap.min_stop_left, snap.box_left = left, box
        eng.estimator.update(snap)
        eng._last_snapshot = snap
        r = eng.readout()
        return r, goal_view(r.plan, r.estimate, r.box_state, r.box_seconds)

    def test_the_countdown_to_leaving(self):
        # As recorded: on the way in, with the crew, let go, and over.
        for left, box in ((39.97, None), (27.98, 27.98), (12.17, None), (0.07, None)):
            r, goal = self.in_the_lane(left, box)
            self.assertEqual((r.box_state, goal.tone), ("wait", "wait"))
            self.assertEqual(goal.number, str(math.ceil(left)))
        r, goal = self.in_the_lane(0.0)
        self.assertEqual((r.box_state, goal.text, goal.tone), ("go", "leave now", "good"))

    def test_never_go_with_the_crew_at_work(self):
        self.assertEqual(self.in_the_lane(5.0, 20.0)[0].box_state, "left")
        self.assertEqual(self.in_the_lane(0.0, 0.3)[1].text, "any moment")
        self.assertEqual(self.in_the_lane(None, 9.0)[0].box_state, "left")

    def test_waiting_is_not_learned_as_the_lane(self):
        eng = drive(4.9, min_stop=40.0, **self.WINDOW)
        snap = frame(5.0, min_stop=40.0, in_pits=True, **self.WINDOW)
        snap.min_stop_left = 30.0
        eng.estimator.update(snap)
        self.assertTrue(eng.estimator.lane._visit["void"])


class TestTheOpeningLap(unittest.TestCase):
    def test_alone_it_calls_nothing(self):
        r = drive(1.6, fuel=30.0).readout()
        self.assertTrue(r.ok, r.status)
        self.assertEqual(risk_label(r.plan)[0], "LAP COUNT ESTIMATED")

    def test_two_laps_are_not_enough_to_be_sure(self):
        self.assertNotEqual(risk_label(drive(2.5, fuel=30.0).readout().plan)[0],
                            "LAP COUNT SURE")

    def test_it_is_dropped_once_there_is_another(self):
        est = drive(4.3).estimator.estimate()
        self.assertAlmostEqual(est.my_pace, LAP)
        self.assertLess(est.my_sigma, 1.0)
        self.assertEqual(est.pace_laps, 3)


class TestLitresToAdd(unittest.TestCase):
    def setUp(self):
        self.r = drive(5.3, fuel=30.0).readout()
        self.p, self.e = self.r.plan, self.r.estimate

    def card(self, in_pits=False):
        return fill_view(self.p, self.e, advice(self.p, None, 0.05, "L"), in_pits)

    def test_the_card_says_add(self):
        last = self.p.strategy.last_stop
        card = self.card()
        self.assertIn("add", card.title)
        aboard = self.e.fuel - (last.crossing - self.e.my_fraction) * 2.6
        self.assertAlmostEqual(card.value, last.fill_to - aboard, delta=0.6)
        self.assertLess(card.value, last.fill_to)
        self.assertEqual(card.note, "")         # "18% of tank" is a level's

    def test_in_the_pits_it_is_the_level(self):
        self.assertIn("fill to", self.card(in_pits=True).title)

    def test_lmu_keeps_the_level(self):
        self.e.menu_adds = False
        self.assertIn("fill to", self.card().title)
        self.assertEqual(to_add(self.p, self.e, 50.0, 1), 50.0)

    def test_an_extra_lap_the_tank_has_is_no_warning(self):
        def tone(aboard):
            self.p.fuel_now = aboard
            tip = SimpleNamespace(to_finish=True, split=True, take=15.0, risky=17.0)
            self.p.strategy.stops_left = 0
            return fill_view(self.p, self.e, tip).risky_tone
        self.assertEqual(tone(22.0), "safe")
        self.assertEqual(tone(16.0), "risky")


class TestThePitWindow(unittest.TestCase):
    """An obligatory stop, minutes 8 to 23 (Zandvoort, 23 Dec 2026)."""

    WINDOW = (480.0, 1380.0)        # laps of 103 s: 5 to 13

    def plan(self, until=2.3, **kw):
        return drive(until, **{"window": self.WINDOW, "length": 1800.0,
                               **kw}).readout()

    def test_a_tank_that_does_the_race_still_stops(self):
        p = self.plan(fuel=60.0).plan
        self.assertEqual(p.strategy.stops_left, 1)
        self.assertFalse(p.finishes_on_this_tank)
        self.assertEqual(2 + p.strategy.stop_laps[0], 13)
        self.assertEqual(p.add, 0.0)
        # The same car without the rule makes none.
        self.assertEqual(self.plan(fuel=60.0, window=None).plan.strategy.stops_left, 0)

    def test_the_fuel_decides_when_it_is_gone_first(self):
        p = self.plan(fuel=30.0).plan
        self.assertEqual(2 + p.strategy.stop_laps[0], 11)

    def test_it_opens_on_the_first_lap_that_counts(self):
        g = self.plan(fuel=60.0).plan.strategy
        self.assertEqual([2 + k for k in g.window], [5, 13])
        self.assertEqual([2 + k for k in g.owed], [5, 13])

    def test_no_saving_it_away(self):
        g = self.plan(fuel=45.0).plan.strategy
        self.assertTrue(all(o.stops for o in g.options))
        self.assertIsNone(g.save)

    def test_the_words(self):
        r = self.plan(fuel=60.0)
        goal = goal_view(r.plan, r.estimate)
        self.assertEqual((goal.title, goal.lap), ("obligatory stop in", "pit lap 13"))
        self.assertIn("window opens lap 5", goal.note)
        r = self.plan(6.3, fuel=60.0)
        self.assertIn("window open to lap 13", goal_view(r.plan, r.estimate).note)
        r = self.plan(12.3, fuel=60.0)
        goal = goal_view(r.plan, r.estimate)
        self.assertEqual((goal.text, goal.note),
                         ("pit this lap", "last lap of the pit window"))

    def test_a_short_race_has_the_leader_change_tyres_only(self):
        """Planned at 44.5 s, give or take 12: a lap that never came stood
        at 20%, and fuel was saved for it (the owner, 23 Dec 2026)."""
        def service(**kw):
            eng = drive(5.3, **{"window": self.WINDOW, "length": 1800.0, **kw})
            return eng._obliged_service(eng.estimator.estimate(), eng._last_snapshot)
        self.assertEqual(service(), (15.0, 3.0))
        self.assertEqual(service(length=2640.0), (15.0, 3.0))
        # From 45 minutes on they may well fuel too.
        seconds, sigma = service(length=2700.0)
        self.assertGreater(seconds, 30.0)
        self.assertGreater(sigma, 10.0)
        self.assertGreater(service(tyres_rule=4)[1], 10.0)      # never timed
        self.assertIsNone(service(leader_stops=1))              # made
        self.assertIsNone(service(window=None))

    def card(self, r):
        return fill_view(r.plan, r.estimate, advice(
            r.plan, None, r.split_threshold, "L"))

    def test_nothing_to_add_when_the_tank_does_it(self):
        """A stop for tyres does not take fuel on for the reserve alone."""
        r = self.plan(6.3, fuel=60.0)
        self.assertTrue(r.plan.tank_does)
        card = self.card(r)
        self.assertEqual((card.value, card.unit, card.risky, card.note),
                         (2.0, "tyres", None, "no fuel to add"))
        # The extra lap too, but not the whole reserve on top.
        need = 2.6 * (7 + r.plan.laps_to_flag)
        r = self.plan(6.3, fuel=need + 0.7)
        self.assertGreater(r.plan.strategy.last_stop.fill_to
                           - r.plan.fuel_at_stop
                           + 2.6 * (r.plan.strategy.last_stop.crossing - 1), 0.0)
        self.assertEqual(self.card(r).unit, "tyres")

    def test_what_the_likely_laps_need_is_added(self):
        need = 2.6 * (6 + self.plan(6.3).plan.laps_to_flag)
        for fuel in (need - 1.0, 35.0):
            with self.subTest(fuel):
                r = self.plan(6.3, fuel=fuel)
                self.assertFalse(r.plan.tank_does)
                self.assertEqual(self.card(r).unit, "")
                self.assertGreater(self.card(r).value, 1.0)

    def test_a_race_longer_than_the_tank_takes_its_fuel(self):
        for length in (4500.0, 7200.0):
            with self.subTest(length):
                r = self.plan(6.3, fuel=100.0, length=length)
                self.assertTrue(r.ok, r.status)
                self.assertFalse(r.plan.tank_does)

    def test_an_unlikely_extra_lap_aboard_is_covered(self):
        p = self.plan(6.3, fuel=60.0).plan
        p.extra_lap_probability = 0.12
        self.assertEqual(risk_label(p)[0], "ENOUGH FOR EXTRA LAP")
        p.tank_does = False
        self.assertNotEqual(risk_label(p)[0], "ENOUGH FOR EXTRA LAP")

    def test_setting_the_tyres_is_called_until_it_is_done(self):
        def call(until, **kw):
            r = self.plan(until, fuel=60.0, **kw)
            return r.tyres_owed, r.tyres_call
        self.assertEqual(call(6.3), (2, "todo"))
        self.assertEqual(call(12.3), (2, "now"))            # the lap to pit
        self.assertEqual(call(6.3, menu=0), (2, "now"))     # asked for the pits
        self.assertEqual(call(6.3, menu=2), (2, "set"))
        self.assertEqual(call(6.3, menu=2, tyres_rule=4), (4, "now"))
        self.assertEqual(call(6.3, served=True), (0, ""))
        self.assertEqual(call(6.3, window=None), (0, ""))

    def test_set_stays_set_while_the_crew_works(self):
        K = dict(fuel=60.0, window=self.WINDOW, length=1800.0)
        eng = drive(12.3, menu=2, **K)
        self.assertEqual(eng.readout().tyres_call, "set")
        for at, call in ((12.4, "set"), (1.2, "todo")):     # then a new race
            eng._last_snapshot = frame(at, in_pits=at > 12, **K)
            eng.estimator.update(eng._last_snapshot)
            with self.subTest(at):
                self.assertEqual(eng.readout().tyres_call, call)

    def test_no_tyres_owed_no_such_stop(self):
        self.assertFalse(self.plan(6.3, fuel=60.0, window=None).plan.tank_does)

    def test_made_it_is_gone(self):
        for kw in (dict(served=True), dict(stops=1)):
            with self.subTest(kw):
                g = self.plan(6.3, fuel=60.0, **kw).plan.strategy
                self.assertEqual((g.stops_left, g.owed), (0, None))

    def test_one_before_the_window_does_not_count(self):
        g = self.plan(6.3, fuel=60.0, stops=1, served=False).plan.strategy
        self.assertEqual(g.stops_left, 1)

    def test_out_of_the_box_it_stays_made(self):
        """RaceRoom goes back to "open" when you leave the box."""
        eng = drive(6.3, fuel=60.0, window=self.WINDOW, length=1800.0)
        self.boxed(eng, ("front",))
        eng.estimator.update(frame(6.4, fuel=60.0, window=self.WINDOW,
                                   length=1800.0, served=False))
        self.assertIsNone(eng.estimator.estimate().pit_window)

    def boxed(self, eng, *steps, **kw):
        """A stop at 6.35 laps, the crew at `steps` in turn, and out again."""
        kw = {"fuel": 60.0, "window": self.WINDOW, "length": 1800.0, **kw}
        for axles in steps:
            eng.estimator.update(frame(6.35, in_pits=True, axles=axles, **kw))
        eng._last_snapshot = frame(6.4, stops=1, **kw)
        eng.estimator.update(eng._last_snapshot)
        return eng.estimator.obligatory_tyres

    def owed_after(self, *steps, **kw):
        eng = drive(6.3, **{"fuel": 60.0, "window": self.WINDOW,
                            "length": 1800.0, **kw})
        return self.boxed(eng, *steps, **kw)

    def test_fuel_alone_does_not_count(self):
        self.assertEqual(self.owed_after(()), 2)
        self.assertIsNone(self.owed_after((), ("rear",)))

    def test_four_when_four_are_asked(self):
        self.assertEqual(self.owed_after(("front",), tyres_rule=4), 4)
        self.assertIsNone(self.owed_after(("front",), ("rear",), tyres_rule=4))

    def test_tyres_outside_the_window_do_not_count(self):
        self.assertEqual(self.owed_after(("front", "rear"),
                                         window=(900.0, 1380.0)), 2)

    def test_too_few_tyres_on_the_menu_are_said(self):
        for menu, rule, short in ((0, None, 2), (2, None, 0), (2, 4, 4), (4, 4, 0)):
            with self.subTest(menu=menu, rule=rule):
                r = self.plan(6.3, fuel=60.0, menu=menu, tyres_rule=rule)
                self.assertEqual(r.tyres_short, short)

    def test_before_the_menu_shows_the_tyres_are_planned(self):
        r = self.plan(6.3, fuel=60.0)
        self.assertEqual((r.tyre_count, r.tyres_from, r.tyres_short), (2, "owed", 0))
        r = self.plan(6.3, fuel=60.0, window=None)
        self.assertEqual((r.tyre_count, r.tyres_from), (0, "unread"))

    def test_two_tyres_take_what_raceroom_takes(self):
        eng = drive(6.3, fuel=60.0, window=self.WINDOW, length=1800.0)
        self.assertEqual(eng.tyre_time_for(2)[0], 15.0)
        eng._last_snapshot.source = "rest"
        self.assertEqual(eng.tyre_time_for(2)[0], eng.cfg.tyre_change_time_two)

    def test_the_box_time_is_the_games(self):
        eng = drive(6.3, fuel=60.0, window=self.WINDOW, length=1800.0)
        eng.readout()
        snap = frame(6.35, fuel=60.0, window=self.WINDOW, length=1800.0, in_pits=True)
        snap.box_left = 11.5
        eng.estimator.update(snap)
        eng._last_snapshot = snap
        r = eng.readout()
        self.assertEqual((r.box_state, r.box_seconds), ("left", 11.5))

    def test_the_words_say_it_is_the_burn(self):
        r = self.plan(fuel=60.0)
        r.estimate.burn_from_earlier = True
        self.assertIn("burn from earlier races", goal_view(r.plan, r.estimate).note)

    def test_dry_before_it_opens_is_said(self):
        p = self.plan(fuel=11.0).plan
        self.assertTrue(any("before the pit window opens" in a for a in p.alerts))

    def test_the_laps(self):
        me = CarTiming(lap_fraction=0.5, lap_time=100.0)
        self.assertEqual(window_crossings(100.0, 500.0, me), (2, 5))
        # Too short for a lap, and over: the nearest there is.
        self.assertEqual(window_crossings(60.0, 100.0, me), (1, 1))
        self.assertEqual(window_crossings(-900.0, -10.0, me), (1, 1))


class TestFinishView(unittest.TestCase):
    def test_one_class(self):
        self.assertEqual(finish_view(Estimate(my_place=3, field_size=24)),
                         Finish("P3", "of 24", 3))
        self.assertEqual(finish_view(Estimate(my_place=4, field_size=24)).trophy, 0)
        # They left: never "P5 of 3".
        self.assertEqual(finish_view(Estimate(my_place=5, field_size=3)).line, "")

    def test_your_class_is_the_race_you_were_in(self):
        self.assertEqual(
            finish_view(Estimate(my_place=14, my_class_place=2, classes=3,
                                 my_class="LMGT3")),
            Finish("P2", "in LMGT3  -  P14 overall", 2))

    def test_no_cup_for_qualifying(self):
        self.assertEqual(finish_view(Estimate(my_place=1, field_size=9), False),
                         Finish("P1", "of 9", 0))

    def test_no_place_no_claim(self):
        self.assertEqual(finish_view(Estimate()), Finish())

    def test_the_place_in_class_is_counted_when_not_given(self):
        est = Estimate(my_class="B")
        cars = [CarSnapshot(slot_id=i, driver="", car_class=c, place_overall=i)
                for i, c in enumerate("ABAB", 1)]
        Estimator._place_in_class(est, Snapshot(cars=cars), cars[3])
        self.assertEqual((est.my_class_place, est.class_size, est.field_size,
                          est.classes), (2, 2, 4, 2))


class TestTheTyreCall(unittest.TestCase):
    """In the way until the tyres are set (the owner, 23 Dec 2026)."""

    def test_on_the_screen(self):
        try:
            app = Overlay(Config(source="r3e", log_races=False), autostart=False)
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(app.destroy)
        K = dict(fuel=60.0, window=TestThePitWindow.WINDOW, length=1800.0)
        val = app.tile_tyres[0]
        for until, menu, words, colour, tile in (
                (6.3, None, "SET 2 TYRES", WARN, PANEL),
                (12.3, None, "SET 2 TYRES", BAD, BAD),
                (12.3, 2, "2 TYRES SET", SAFE, PANEL),
                (6.3, 0, "SET 2 TYRES", BAD, BAD)):
            with self.subTest(until=until, menu=menu):
                app._render(drive(until, menu=menu, **K).readout())
                self.assertEqual((app.lbl_ratio.cget("text"), app.lbl_ratio.cget("bg")),
                                 (words, colour))
                self.assertEqual((app.lbl_add.cget("text"), app.lbl_unit.cget("text"),
                                  app.lbl_add.cget("fg")), ("2", "TYRES", colour))
                for w in (val, val.master, val.master.master, app.tile_tyres[1]):
                    self.assertEqual(w["bg"], tile)
        app._render(drive(6.3, fuel=60.0, length=1800.0).readout())
        self.assertEqual((app.lbl_ratio.cget("text"), val["bg"]), ("", PANEL))


class TestFinishScreen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from usd import ui
        try:
            cfg = Config(source="rest", log_races=False)
            cfg.window_w, cfg.window_h = 1024, 600
            cls.app = ui.Overlay(cfg, stop_in=1, autostart=False, fullscreen=True)
        except tk.TclError as exc:
            raise unittest.SkipTest(f"no display: {exc}")
        cls.app.geometry("1024x600")
        cls.app.update()

    @classmethod
    def tearDownClass(cls):
        cls.app.engine.close()
        cls.app.destroy()

    def show(self, **kw):
        self.app._render(Readout(ok=False, status=FINISHED, estimate=Estimate(**kw),
                                 snapshot=Snapshot(session_type="RACE1")))
        self.app.update()
        return self.app.finish

    def test_a_cup_for_the_podium_only(self):
        self.assertEqual(len(self.show(my_place=2, field_size=9).find_withtag("cup")), 1)
        c = self.show(my_place=4, field_size=9)
        self.assertEqual(len(c.find_withtag("cup")), 0)
        self.assertEqual(c.itemcget("place", "text"), "P4")

    def test_it_is_symmetrical_and_fits(self):
        for kw in (dict(my_place=1, field_size=24), dict(my_place=12, field_size=24),
                   dict(my_place=31, my_class_place=3, classes=3, my_class="LMGT3")):
            c = self.show(**kw)
            w, h = c.winfo_width(), c.winfo_height()
            x0, y0, x1, y1 = c.bbox("chequer")
            self.assertLessEqual(abs(x0 - (w - x1)), 2)
            self.assertLessEqual(abs(y0 - (h - y1)), 2)
            for tag in ("cup", "place", "line"):
                box = c.bbox(tag)
                if box:
                    self.assertLessEqual(abs(box[0] + box[2] - w), 3, tag)
                    self.assertGreater(box[0], 0)

    def test_the_cup_is_a_whole_picture(self):
        from usd.ui import CUP
        self.assertEqual({len(row) for row in CUP}, {13})

    def test_it_goes_when_the_next_race_comes(self):
        self.show(my_place=1)
        self.app._render(Readout(ok=False, status="waiting for fuel per lap"))
        self.app.update()
        self.assertFalse(self.app.finish.winfo_ismapped())


if __name__ == "__main__":
    unittest.main()
