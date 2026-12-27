"""Tests for the simulated fight (no PoB; the fighter is made up, so every result can be worked out by hand).

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import combat  # noqa: E402
from poe2_assistant.combat import Attack, Fighter, Vanish  # noqa: E402

BEST = {"dash_copies": 1.0, "dash_daggers": 2, "shades_live": 1.0, "reach": 1.0, "impales": 1.0, "glory_when_full": True, "third_strike": False, "high_alert": True, "pause": 0.0,
        "stun_speed": 1, "stun_time": 3, "bursts": True, "burst_darkness": True}


def fighter(attacks, vanish=(), eclipse=None, **kw):
    values = {"max_darkness": 30, "darkness_regen": 0, "more_per_darkness": 0.02, "shade_limit": 3, "shade_time": 6, "mana": 1000, "mana_regen": 0}
    return Fighter(list(attacks), list(vanish), **{**values, **kw}, eclipse=eclipse)


def order(filler, ambush=None, **kw):
    return {"filler": filler, "ambush": ambush or filler, "refill": None, "threshold": 1.0, "eclipse_shades": 0, **kw}


def play(f, o, seconds=10, **kw):
    log = []
    return combat.simulate(f, o, {**BEST, **kw}, seconds, log), log


STAB = Attack("Stab", 100, 120, 0.5, 0.5)


class Rules(unittest.TestCase):
    def test_plain_attack_is_pobs_dps(self):
        r, _ = play(fighter([STAB]), order("Stab"))
        self.assertAlmostEqual(r["dps"], 200)

    def test_ambush_spends_darkness_and_shades_copy_half(self):
        f = fighter([STAB], [Vanish("Shroud", 0.5, 100, 1, 0, 30, 6)])
        _, log = play(f, order("Stab"))
        # 120 x (1 + 30 x 2 %) = 192, and one Shade adds half of it
        self.assertEqual((log[0]["damage"], log[0]["darkness"]), (288, 0))
        self.assertEqual(log[1]["damage"], 100)

    def test_projectile_attacks_are_not_copied(self):
        f = fighter([Attack("Knives", 100, 120, 0.5, 0.5, melee=False)], [Vanish("Shroud", 0.5, 100, 1, 0, 30, 6)])
        self.assertEqual(play(f, order("Knives"))[1][0]["damage"], 192)

    def test_cooldown_stands_still_in_stealth(self):
        slow = Attack("Slow", 100, 100, 1.0, 1.0)
        r, _ = play(fighter([slow], [Vanish("Shroud", 1, 4, 1, 0, 30, 0)]), order("Slow"), seconds=12)
        # vanish 1 s + ambush 1 s, then 4 s of attacks until it is ready again: one Ambush in 6 s
        self.assertEqual(r["ambushes_from_stealth"], 2)

    def test_shadow_assault_dashes(self):
        a = Attack("Assault", 10, 10, 0.5, 0.5, dash=True, dash_damage=100, dash_ambush=100, dash_time=0.5)
        f = fighter([a], shade_time=60)
        # strike with both weapons, strike, dash; the dashes grow with the Shades up to the limit of 3
        self.assertEqual([x["damage"] for x in play(f, order("Assault"), 6)[1]], [20, 10, 100, 20, 10, 200, 20, 10, 300, 20, 10, 300])
        self.assertEqual([x["damage"] for x in play(f, order("Assault"), 4.5, dash_copies=0.0)[1]][2::3], [100, 100, 100])

    def test_dash_with_one_or_both_daggers(self):
        a = Attack("Assault", 10, 10, 0.5, 0.5, dash=True, dash_damage=100, dash_ambush=100, dash_time=0.5, dual_dash=True)
        for daggers in (1, 2):
            self.assertEqual(play(fighter([a]), order("Assault"), 1.5, dash_daggers=daggers)[1][2]["damage"], 100 * daggers)

    def test_eclipse(self):
        f = fighter([STAB], eclipse={"time": 1, "cost": 0, "glory": 30, "delay": 3, "drain": 10}, darkness_regen=30)
        r, log = play(f, order("Stab"), 7)
        first = next(i for i, x in enumerate(log) if x["what"] == "Eclipse")
        self.assertEqual(log[first + 1]["damage"], 192)  # full Darkness bonus without spending any
        self.assertGreater(log[first + 2]["darkness"], 0)
        # Regeneration keeps it full, then the drain outgrows it: 3 s free, then 10, 20, ... per second
        self.assertTrue(4.9 < r["eclipse_seconds"] < 6, r["eclipse_seconds"])
        self.assertEqual(max(x["glory"] for x in log[first:]), 0)

    def test_eclipse_needs_glory_only_and_does_not_slow_regeneration(self):
        f = fighter([STAB], eclipse={"time": 1, "cost": 0, "glory": 30, "delay": 3, "drain": 10}, darkness_regen=10, max_darkness=300)
        log = play(f, order("Stab"), 6)[1]
        first = next(i for i, x in enumerate(log) if x["what"] == "Eclipse")
        self.assertLess(log[first]["darkness"], 60)
        later = log[first + 4]
        self.assertAlmostEqual(later["darkness"] - log[first]["darkness"], 10 * (later["t"] - log[first]["t"]), delta=2)
        self.assertEqual(play(f, order("Stab", eclipse_darkness=0.9), 6)[0]["eclipses"], 0)

    def test_glory_only_for_darkness_gained(self):
        f = fighter([STAB], eclipse={"time": 1, "cost": 0, "glory": 100, "delay": 3, "drain": 10}, darkness_regen=30)
        self.assertEqual(play(f, order("Stab"), glory_when_full=False)[0]["eclipses"], 0)
        self.assertGreater(play(f, order("Stab"))[0]["eclipses"], 0)

    def test_more_glory_generation_starts_eclipse_sooner(self):
        start = []
        for gain in (1, 1.5):
            f = fighter([STAB], eclipse={"time": 1, "cost": 0, "glory": 60, "gain": gain, "delay": 3, "drain": 10}, darkness_regen=10, max_darkness=300)
            start.append(next(x["t"] for x in play(f, order("Stab"), 12)[1] if x["what"] == "Eclipse"))
        self.assertAlmostEqual(start[1] / start[0], 1 / 1.5, delta=0.15)

    def test_without_mana_the_free_attack_is_used(self):
        r, log = play(fighter([Attack("Big", 500, 500, 0.5, 0.5, cost=100), STAB], mana=250), order("Big"), 5)
        self.assertEqual([x["what"] for x in log[:4]], ["Big", "Big", "Stab", "Stab"])
        self.assertEqual(r["no_mana"], 8)

    def test_impales_refill_darkness(self):
        f = fighter([Attack("Night", 100, 100, 0.5, 0.5, engulfs=6), Attack("Knives", 50, 50, 0.5, 0.5, melee=False, impales=10)])
        _, log = play(f, order("Night", refill="Knives"), 3)
        self.assertEqual([x["darkness"] for x in log[:5]], [0, 10, 20, 30, 30])


class HeavyStun(unittest.TestCase):
    # 100 damage fill 20 % of the bar: the fifth Hit stuns
    NIGHT = Attack("Night", 100, 100, 0.5, 0.5, engulfs=6, hits=2, stun=0.2, burst=40)

    def test_explodes_when_stunned_and_at_every_hit_after_it(self):
        r, log = play(fighter([self.NIGHT]), order("Night"), 8.5)
        self.assertEqual([x["damage"] for x in log], [100] * 4 + [140] + [180] * 5 + [100] * 7)
        # One Remnant, then two per attack, 3 Darkness each
        self.assertEqual([x["darkness"] for x in log[3:7]], [0, 3, 9, 15])
        self.assertEqual((r["heavy_stuns"], r["first_stun"], round(r["from"]["explosions"] * r["seconds"])), (1, 2.5, 440))

    def test_careful_run_has_one_explosion_per_attack(self):
        self.assertEqual(play(fighter([self.NIGHT]), order("Night"), 4, bursts=False)[1][5]["damage"], 140)

    def test_the_next_stun_needs_six_times_the_damage(self):
        # Stunned from 2.5 to 5.5 s, then 30 Hits (15 s) instead of 5
        r = [play(fighter([self.NIGHT]), order("Night"), s)[0]["heavy_stuns"] for s in (18, 21)]
        self.assertEqual(r, [1, 2])

    def test_no_explosion_without_engulfed(self):
        r, log = play(fighter([Attack("Stab", 100, 100, 0.5, 0.5, stun=0.2)]), order("Stab"), 5)
        self.assertEqual({x["damage"] for x in log}, {100})
        self.assertEqual(r["heavy_stuns"], 1)

    def test_switches_to_the_engulfing_attack(self):
        f = fighter([Attack("Stab", 100, 100, 0.5, 0.5, stun=0.2), self.NIGHT])
        _, log = play(f, order("Stab", stunned="Night"), 7)
        self.assertEqual([x["what"] for x in log[4:12]], ["Stab"] + ["Night"] * 6 + ["Stab"])

    def test_shade_copies_explode_too(self):
        f = fighter([self.NIGHT], eclipse={"time": 1, "cost": 0, "glory": 30, "delay": 30, "drain": 10}, darkness_regen=30, shade_time=60)
        f.vanish = [Vanish("Shroud", 0.5, 100, 1, 0, 30, 60)]
        _, log = play(f, order("Night"), 8, stun_time=60)
        hit = next(x for x in reversed(log) if "(Eclipse)" in x["what"])
        # 160 with full Darkness, one Shade copies half of it; 2 x 2 explosions of 40 x 1.6
        self.assertEqual((hit["shades"], hit["damage"]), (1, 240 + 256))


class BossLeaves(unittest.TestCase):
    ECLIPSE = {"time": 0.5, "cost": 0, "glory": 100, "delay": 3, "drain": 7.6}

    def test_no_damage_while_it_is_away(self):
        f, log = fighter([STAB]), []
        full, less = (combat.simulate(f, order("Stab"), BEST, 20, x, away=y)["dps"] for x, y in ((None, None), (log, (5, 5))))
        self.assertAlmostEqual(less / full, 0.75, delta=0.05)
        self.assertFalse([x for x in log if x["damage"] and 5.1 < x["t"] < 9.9])

    def test_a_stunned_boss_leaves_after_the_stun(self):
        f, log = fighter([Attack("Stab", 100, 100, 0.5, 0.5, stun=1)]), []
        combat.simulate(f, order("Stab"), {**BEST, "stun_speed": 1, "stun_time": 6}, 20, log, away=(1, 5))
        times = [x["t"] for x in log if x["damage"]]
        self.assertTrue([x for x in times if 1 < x < 6])
        self.assertFalse([x for x in times if 7 < x < 11])

    def test_hold_keeps_eclipse_for_the_return(self):
        f = fighter([STAB], eclipse=self.ECLIPSE, darkness_regen=25)
        starts = []
        for hold in (0, 8):
            log: list = []
            combat.simulate(f, {**order("Stab"), "hold": hold}, BEST, 30, log, away=(8, 5))
            starts.append(next(x["t"] for x in log if x["what"] == "Eclipse"))
        self.assertLess(starts[0], 8)
        self.assertGreaterEqual(starts[1], 13)


class Fight(unittest.TestCase):
    def test_range_and_best_order(self):
        weak = Attack("Weak", 50, 60, 0.5, 0.5)
        r = combat.fight(fighter([weak, STAB], [Vanish("Shroud", 0.5, 6, 1, 0, 10, 6)], darkness_regen=5))
        self.assertEqual((r["order"]["filler"], r["order"]["ambush"]), ("Stab", "Stab"))
        self.assertLessEqual(r["low"], r["high"])
        self.assertLessEqual(r["without"]["shades"], 0)

    def test_vanishes_for_the_shades_even_without_darkness(self):
        r = combat.fight(fighter([STAB], [Vanish("Shroud", 0.1, 3, 1, 0, 0, 6)]))
        self.assertGreater(r["per_minute"]["ambushes_from_stealth"][1], 0)

    def test_unused_refill_is_not_recommended(self):
        r = combat.fight(fighter([STAB, Attack("Night", 1, 1, 0.5, 0.5, engulfs=6), Attack("Knives", 1, 1, 0.5, 0.5, melee=False, impales=10)]))
        self.assertIsNone(r["order"]["refill"])


class Measuring(unittest.TestCase):
    def test_copies_from(self):
        self.assertEqual(combat.copies_from([(1, 2), (2, 4), (3, 6), (5, 10)])["share"], 1)
        self.assertEqual(combat.copies_from([(1, 2), (2, 3), (3, 4), (5, 6)])["share"], 0.5)
        r = combat.copies_from([(1, 2.2), (1, 1.9), (2, 4.1), (3, 5.8), (4, 8.3), (5, 9.7)])
        self.assertTrue(r["low"] < 1 < r["high"] and r["low"] > 0.5, r)

    def test_too_few_readings(self):
        for readings in ([(1, 2), (2, 4)], [(2, 4), (2, 4), (2, 4)]):
            with self.assertRaises(ValueError):
                combat.copies_from(readings)

    def test_every_assumption_is_a_range(self):
        self.assertEqual(set(combat.assumptions(False)), set(BEST))


    def test_high_alert_after_stealth(self):
        x = Attack("Stab", 100, 120, 0.5, 0.5, alert={"normal": 1.3, "ambush": 1.2})
        f = fighter([x], [Vanish("Shroud", 0.5, 100, 1, 0, 0, 6)], darkness_regen=0, max_darkness=0)
        _, log = play(f, order("Stab"), 12)
        # The Hit that ends Stealth comes before High Alert; the 8 seconds after it count
        self.assertEqual((log[0]["damage"], log[1]["damage"], log[-1]["damage"]), (180, 130, 100))
        self.assertEqual({x["damage"] for x in log if 1 < x["t"] < 9}, {130})
        _, log = play(f, order("Stab"), 12, high_alert=False)
        self.assertEqual(log[1]["damage"], 100)

    def test_open_questions_are_sentences(self):
        for key, lo, hi, text in combat._assumptions():
            s = combat.open_question(text, lo, hi, 40)
            self.assertTrue(s.startswith("Not known: if ") and "40 % higher than the careful number" in s and "{" not in s, s)
        self.assertIn("side effect", combat.open_question("x", 0, 1, -17))


class Compare(unittest.TestCase):
    def test_same_orders_on_both_sides(self):
        # The best order changes from Stab to Slash; each order alone gains what its own damage gains
        def side(stab, slash):
            return fighter([Attack("Stab", stab, stab, 0.5, 0.5), Attack("Slash", slash, slash, 0.5, 0.5)])
        r = combat.compare(side(100, 98), side(104, 107.8))
        by_filler = {x["order"].split(" all")[0]: x["change_percent"] for x in r["orders"]}
        self.assertAlmostEqual(by_filler["Stab"]["careful"], 4.0, delta=0.6)
        self.assertAlmostEqual(by_filler["Slash"]["careful"], 10.0, delta=0.6)

    def test_equal_builds_do_not_differ(self):
        f = fighter([STAB], [Vanish("Shroud", 0.5, 100, 1, 0, 30, 6)])
        self.assertEqual(combat.compare(f, f)["change_percent"], {"lowest": 0.0, "highest": 0.0})

    def test_no_common_order(self):
        other = fighter([Attack("Slash", 100, 120, 0.5, 0.5)])
        self.assertIn("error", combat.compare(fighter([STAB]), other))


if __name__ == "__main__":
    unittest.main()
