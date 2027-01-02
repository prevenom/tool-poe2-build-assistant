"""Tests without PoB and without Ollama: item detection and condensing PoB results.

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant.agent import extract_items  # noqa: E402
from poe2_assistant.tools import (  # noqa: E402
    condense_anoints, condense_comparison, condense_gems, condense_overview, condense_passive_node, condense_passives, condense_sockets, mana_fixes, socket_need, weak_spots)

DAGGER = """Item Class: Daggers
Rarity: Rare
Grim Fang
Expert Dagger
--------
Item Level: 65
--------
+120 to Accuracy Rating"""

RING = """Rarity: Magic
Sapphire Ring of the Penguin
--------
+20% to Cold Resistance"""


class ExtractItems(unittest.TestCase):
    def test_question_before_item(self):
        question, items = extract_items("Is this one worth it?\n" + DAGGER)
        self.assertEqual(question, "Is this one worth it?")
        self.assertEqual(items, [DAGGER])

    def test_two_items_without_item_class(self):
        _, items = extract_items(DAGGER + "\n" + RING)
        self.assertEqual(items, [DAGGER, RING])

    def test_empty_line_ends_item(self):
        question, items = extract_items(DAGGER + "\n\nAnd for slot 2?")
        self.assertEqual(items, [DAGGER])
        self.assertEqual(question, "And for slot 2?")

    def test_no_item(self):
        self.assertEqual(extract_items("How is my build?"), ("How is my build?", []))

    def test_condense_craft(self):
        from poe2_assistant.tools import condense_craft
        mods = {"groups": [
            {"key": "natural|Prefix|Phys", "type": "Prefix", "source": "natural",
             "tiers": [{"id": "Phys8", "tier": 1, "level": 82, "lines": ["(170-179)% increased Physical Damage"]}]},
            {"key": "natural|Suffix|Res", "type": "Suffix", "source": "natural",
             "tiers": [{"id": "Res5", "tier": 1, "level": 75, "lines": ["+(41-45)% to Cold Resistance"]}]},
        ]}
        r = {"base": "Cinquedea", "ilvl": 82, "slot": "Weapon 1", "mainSkill": "Blade of Night", "ranking": [
            {"key": "natural|Prefix|Phys", "id": "Phys8", "dpsPercent": 49.2, "ehpPercent": 0, "delta": {"DPS": 1400}},
            {"key": "natural|Suffix|Res", "id": "Res5", "dpsPercent": 0, "ehpPercent": 8.1, "delta": {"ColdResist": 18}},
        ]}
        out = condense_craft(mods, r)
        self.assertEqual([x["modifier"] for x in out["best_for_damage"]], ["(170-179)% increased Physical Damage"])
        self.assertEqual(out["best_for_defence"][0]["resistances"], {"Cold": 18})

    def test_appraisal_summary(self):
        from poe2_assistant.tools import appraisal_summary
        cmp = {"options": [{"slot": "Weapon 2", "main_skill_damage_percent": -3.0, "ehp_percent": 0}]}
        app = {"rarity": "RARE", "ilvl": 82, "slot": "Weapon 2", "craftable": True, "limit": 3,
               "prefixes": 2, "suffixes": 3, "openPrefixes": 1, "openSuffixes": 0,
               "modifiers": [
                   {"lines": ["(a)"], "type": "Prefix", "tier": 1, "tiers": 9, "bestTier": 1, "source": "natural"},
                   {"lines": ["(b)"], "type": "Suffix", "tier": 2, "tiers": 6, "bestTier": 1, "source": "natural"},
                   {"lines": ["(c)"], "type": "Prefix", "tier": 6, "tiers": 8, "bestTier": 2, "source": "natural"}],
               "craftOptions": [{"lines": ["(d)"], "type": "Prefix", "tier": 1, "dpsPercent": 12.0, "ehpPercent": 0}]}
        out = appraisal_summary(app, cmp)
        self.assertFalse(out["verdict"]["use"])
        self.assertTrue(out["verdict"]["craft"])
        self.assertTrue(out["verdict"]["sell_check"])  # two top-tier modifiers, no gain for this build
        self.assertEqual(out["weakest_modifier"]["text"], "(c)")
        self.assertEqual(out["best_crafts"][0]["modifier"], "(d)")

    def test_price_mods(self):
        from poe2_assistant.tools import price_mods
        mod = lambda line, tier, best=1: {"lines": [line], "tier": tier, "tiers": 8, "bestTier": best}  # noqa: E731
        out = price_mods({"modifiers": [mod("+50 to Spirit", 4), mod("+95 to maximum Life", 8), mod("+45% to Fire Resistance", 1),
                                        mod("+30% to Cold Resistance", 3, 3)]})
        self.assertEqual([m["text"] for m in out["modifiers"]], ["+50 to Spirit", "+45% to Fire Resistance", "+30% to Cold Resistance"])
        self.assertEqual([m["tier"] for m in out["tiers"]], [4, 8, 1, 3])
        self.assertEqual(price_mods({"error": "x"}), {"modifiers": [], "tiers": []})

    def test_condense_respec_marks_unmodeled_nodes(self):
        from poe2_assistant.tools import condense_respec
        r = {"mainSkill": "Blade of Night",
             "leastValuable": [{"name": "Accuracy", "dpsPercentIfRemoved": 0, "ehpPercentIfRemoved": 0, "points": 1}],
             "notCalculatedByPoB": [{"name": "From the Shadows"}, {"name": "From the Shadows"}, {"name": "Shadewalk"}],
             "bestTargets": [{"name": "Chakra of Thought", "points": 6, "dpsPercent": 14.9, "ehpPercent": 8.5}],
             "respec": {"add": [{"name": "Chakra of Thought", "points": 6}]}}
        out = condense_respec(r)
        self.assertEqual(out["not_calculated_by_pob"], ["From the Shadows", "Shadewalk"])
        self.assertIn("never recommend removing", out["note"])
        self.assertTrue(out["best_targets_per_point"][0].startswith("Chakra of Thought: 6 points"))

    def test_trade_site_text(self):
        trade = ("Corruption Song\nCinquedea\nDagger\nPhysical Damage: 60-137\nCritical Hit Chance: 15.00%\n"
                 "Item Level: 64\nRequires: Level 61, 69 Dex, 49 Int\n76% increased Physical Damage\n"
                 "Leeches 5.08% of Physical Damage as Mana")
        question, items = extract_items("Worth it?\n\n" + trade)
        self.assertEqual(question, "Worth it?")
        self.assertEqual(len(items), 1)
        lines = items[0].splitlines()
        self.assertEqual(lines[:4], ["Item Class: Dagger", "Rarity: Rare", "Corruption Song", "Cinquedea"])
        self.assertIn("Leeches 5.08% of Physical Damage as Mana", lines)
        self.assertEqual(lines[lines.index("Requires: Level 61, 69 Dex, 49 Int") + 1], "--------")


def _stats(**kw):
    s = {"Life": 1000, "Str": 50, "Dex": 80, "Int": 40, "ReqStr": 0, "ReqDex": 60, "ReqInt": 0,
         "FireResist": 75, "ColdResist": 60, "LightningResist": 75, "ChaosResist": 0,
         "MissingFireResist": 0, "MissingColdResist": 15, "MissingLightningResist": 0, "MissingChaosResist": 75}
    s.update(kw)
    return s


class CondenseComparison(unittest.TestCase):
    def setUp(self):
        self.r = {
            "item": {"name": "Test"}, "mainSkill": "Buff", "requirements": {"dex": 60},
            "unsupportedLines": [],
            "before": {"stats": _stats(), "dps": {"Stab": {"dps": 100}, "Throw": {"dps": 50}}},
            "options": [
                {"slot": "Weapon 1", "replaces": {"name": "A"}, "stats": _stats(),
                 "dps": {"Stab": {"dps": 105}, "Throw": {"dps": 52}}},
                {"slot": "Weapon 2", "replaces": {"name": "B"}, "stats": _stats(Dex=55),
                 "dps": {"Stab": {"dps": 120}, "Throw": {"dps": 60}}},
            ],
        }

    def test_main_skill_without_damage_is_replaced(self):
        # "Buff" deals no damage, so the strongest damage skill counts
        self.assertEqual(condense_comparison(self.r)["main_skill"], "Stab")

    def test_best_option_first(self):
        out = condense_comparison(self.r)
        self.assertEqual([o["slot"] for o in out["options"]], ["Weapon 2", "Weapon 1"])
        self.assertEqual(out["options"][0]["main_skill_damage_percent"], 20.0)

    def test_missing_attributes(self):
        best = condense_comparison(self.r)["options"][0]
        self.assertFalse(best["all_attribute_requirements_met"])
        self.assertEqual(best["missing_attributes"], {"Dex": 5})

    def test_resistances_always_with_before_after(self):
        res = condense_comparison(self.r)["options"][1]["resistances"]
        self.assertEqual(res["Cold"], {"before": 60, "after": 60})

    def test_resistances_below_max(self):
        opt = condense_comparison(self.r)["options"][0]
        self.assertEqual(opt["resistances_below_max_after"], ["Cold 60 % (missing 15)", "Chaos 0 % (missing 75)"])
        self.assertNotIn("MissingColdResist", opt["other_stats_changed"])

    def test_damage_summary_keeps_before_and_after_in_order(self):
        best = condense_comparison(self.r)["options"][0]
        self.assertEqual(best["main_skill_damage_summary"], "Stab: 100 -> 120 DPS (+20.0 %)")

    def test_overview_names_damage_skill_not_buff(self):
        out = condense_overview({"mainSkill": "Buff", "dps": {"Stab": {"dps": 100}, "Throw": {"dps": 50}}})
        self.assertEqual(out["main_damage_skill"], "Stab")
        self.assertEqual(out["main_damage_skill_dps"], 100)
        self.assertEqual(out["skill_selected_in_pob_deals_no_damage"], "Buff")

    def test_lost_skills_and_max_quality(self):
        self.r["options"][1].update(lostSkills=["Parry"], newSkills=[], atMaxQuality={"quality": 20, "dps": 125})
        best = condense_comparison(self.r)["options"][0]
        self.assertEqual(best["slot"], "Weapon 2")
        self.assertEqual(best["skills_lost"], ["Parry (granted by B)"])
        self.assertNotIn("skills_gained", best)
        self.assertEqual(best["at_max_quality_values"], {"quality": 20, "main_skill_damage_percent": 25.0})
        self.assertIn("instead of +20.0 %", best["at_max_quality"])

    def test_error_is_passed_through(self):
        self.assertEqual(condense_comparison({"error": "broken"}), {"error": "broken"})


def _node(**kw):
    n = {"name": "Moment of Truth", "type": "Notable", "points": 4, "stats": ["40% increased Critical Damage Bonus"],
         "via": ["Critical Damage", "Critical Damage"], "attributeNodesOnPath": 1, "change": {"dps": 340.6},
         "dpsPercent": 11.2, "ehpPercent": 0, "dpsPercentPerPoint": 2.8, "ehpPercentPerPoint": 0}
    n.update(kw)
    return n


class CondensePassives(unittest.TestCase):
    def test_summary_shows_total_for_all_points(self):
        out = condense_passives({"mainSkill": "Stab", "maxPoints": 4, "bestForDamage": [_node()], "bestForDefence": []})
        e = out["best_for_damage"][0]
        self.assertEqual(e["summary"], "Moment of Truth (Notable, 4 points): DPS +11.2 %, EHP +0.0 %")
        self.assertEqual(e["dps_percent_per_point"], 2.8)
        self.assertEqual(e["attribute_nodes_on_path"], 1)

    def test_one_point_is_singular(self):
        out = condense_passives({"bestForDamage": [_node(points=1, via=[], attributeNodesOnPath=0)], "bestForDefence": []})
        e = out["best_for_damage"][0]
        self.assertIn("(Notable, 1 point)", e["summary"])
        self.assertNotIn("path_through", e)
        self.assertNotIn("attribute_nodes_on_path", e)

    def test_removing_an_allocated_node(self):
        r = {"mainSkill": "Stab", "node": {"name": "Moment of Truth", "allocated": True, "pointsFreedIfRemoved": 3,
                                           "dpsPercentIfRemoved": -10.1, "ehpPercentIfRemoved": 0,
                                           "changeIfRemoved": {"dps": -300}, "stats": []}}
        out = condense_passive_node(r)
        self.assertEqual(out["summary"], "Removing Moment of Truth frees 3 points: DPS -10.1 %, EHP +0.0 %")

    def test_conditions_are_said_with_the_value(self):
        crit = {"kind": "critPart", "activePercent": 31, "critChance": 12, "hitsPerSecond": 2.32, "inPacks": "never"}
        out = condense_passives({"bestForDamage": [_node(conditions=[crit])],
                                 "bestForDefence": [_node(name="High Alert", conditions=[{"kind": "fullLife"}])]})
        self.assertTrue(out["best_for_damage"][0]["conditions"][0].startswith("counted as active 31 % of the time"))
        self.assertIn("almost never active", out["best_for_damage"][0]["conditions"][0])
        self.assertIn("Full Life", out["best_for_defence"][0]["conditions"][0])
        self.assertNotIn("conditions", condense_passives({"bestForDamage": [_node()], "bestForDefence": []})["best_for_damage"][0])

    def test_slot_minimums(self):
        from poe2_assistant.tools import condense_slot_needs

        def view(cold, chaos, int_missing=0, life=2300, ehp=7000.0, dps=8000.0):
            res = {k: {"value": 75, "overcap": 10, "missing": 0} for k in ("Fire", "Cold", "Lightning")}
            res["Cold"] = {"value": 75 - cold, "overcap": 0, "missing": cold}
            res["Chaos"] = {"value": 75 - chaos, "overcap": 0, "missing": chaos}
            attrs = {a: {"value": 50, "required": 50, "missing": 0} for a in ("Str", "Dex")}
            attrs["Int"] = {"value": 50, "required": 50 + int_missing, "missing": int_missing}
            return {"life": life, "ehp": ehp, "dps": dps, "resistances": res, "attributes": attrs}

        r = {"mainSkill": "Stab", "now": view(0, 49),
             "slots": [{"slot": "Belt", "item": {"name": "Grip", "base": "Heavy Belt"},
                        "without": view(17, 70, int_missing=21, life=2200, ehp=6300.0)}]}
        s = condense_slot_needs(r, endgame=False)["slots"][0]
        self.assertEqual(s["replacement_needs"], ["Cold resistance +17 %", "Chaos resistance +21 % to keep today's value"])
        self.assertEqual(s["attributes_missing_without_it"], {"Int": 21})
        self.assertEqual(s["without_it"], "life -100, EHP -10.0 %, main skill damage +0.0 %")
        end = condense_slot_needs(r, endgame=True)["slots"][0]["replacement_needs"]
        self.assertEqual(end[1], "Chaos resistance +70 % to reach the maximum (+21 % only to keep today's value)")

    def test_trade_filter(self):
        from poe2_assistant.tools import condense_trade_filter, trade_stat
        self.assertEqual(trade_stat("+(26-30)% to Lightning Resistance"), "+#% to Lightning Resistance")
        self.assertEqual(trade_stat("Adds (12-19) to (22-32) Physical Damage"), "Adds # to # Physical Damage")

        def view(light, int_missing=0, int_value=60):
            res = {k: {"value": 75, "overcap": 0, "missing": 0} for k in ("Fire", "Cold", "Lightning", "Chaos")}
            res["Lightning"]["missing"] = light
            attrs = {a: {"value": 50, "required": 50, "missing": 0} for a in ("Str", "Dex")}
            attrs["Int"] = {"value": int_value, "required": 61, "missing": int_missing}
            return {"life": 2000, "ehp": 7000, "dps": 100, "spiritUnreserved": 0, "resistances": res, "attributes": attrs}

        needs = {"now": view(0), "slots": [{"slot": "Boots", "itemClass": "Boots", "item": {"name": "Dire Hoof, Cavalry Boots"},
                                            "lines": [{"kind": "rune", "text": "+18% to Lightning Resistance"},
                                                      {"kind": "explicit", "text": "30% increased Movement Speed"},
                                                      {"kind": "explicit", "text": "+155 to maximum Life"}],
                                            "without": view(37, int_missing=1, int_value=69)}]}
        groups = [{"key": k, "tiers": [{"id": k, "lines": [line]}]} for k, line in (
            ("light", "+(41-45)% to Lightning Resistance"), ("lc", "+(13-17)% to Lightning and Chaos Resistances"),
            ("chaos", "+(24-27)% to Chaos Resistance"), ("life", "+(140-159) to maximum Life"),
            ("str", "+(29-33) to Strength"), ("mom", "(6-8)% of Damage is taken from Mana before Life"),
            ("phys", "Adds (12-19) to (22-32) Physical Damage to Attacks"))]
        ranking = [{"key": "light", "id": "light", "dpsPercent": 0, "ehpPercent": 17.3},
                   {"key": "lc", "id": "lc", "dpsPercent": 0, "ehpPercent": 10.5},
                   {"key": "chaos", "id": "chaos", "dpsPercent": 0, "ehpPercent": 5.4},
                   {"key": "life", "id": "life", "dpsPercent": 0, "ehpPercent": 7.5},
                   {"key": "str", "id": "str", "dpsPercent": 0, "ehpPercent": 3.3},
                   {"key": "mom", "id": "mom", "dpsPercent": 0, "ehpPercent": 17.3},
                   {"key": "phys", "id": "phys", "dpsPercent": 21.0, "ehpPercent": 0}]
        craft = ({"groups": groups}, {"ranking": ranking})
        needs["now"]["resistances"]["Chaos"]["missing"] = 49
        needs["now"]["manaShortPerSecond"] = 28.6
        f = condense_trade_filter(needs, craft, 78, endgame=True)
        self.assertEqual(f["requirements"]["max_intelligence"], 69)
        self.assertEqual([(x["stat"], x["min"]) for x in f["minimum_values"]][:2],
                         [("+#% total to Lightning Resistance", 37), ("+# total to Intelligence", 1)])
        self.assertEqual({x["stat"]: x["min"] for x in f["keep_from_worn_item"]},
                         {"#% increased Movement Speed": 30, "+# total maximum Life": 155})
        self.assertEqual(f["runes_on_worn_item"], ["+18% to Lightning Resistance"])
        # Elemental resistances (also hybrids) stay out; chaos counts while below its maximum; damage taken from
        # mana is left out with a mana shortfall; Strength is worth about twice Life per point here
        self.assertEqual([x["stat"] for x in f["weighted_sum_defence"]],
                         ["+#% to Chaos Resistance", "+# to Strength", "+# to maximum Life"])
        self.assertEqual(f["weighted_sum_defence"][0]["weight"], 1.0)
        self.assertEqual([x["stat"] for x in f["weighted_sum_damage"]], ["Adds # to # Physical Damage to Attacks"])
        self.assertIn("lacks mana", f["left_out_of_weights"][0])
        self.assertNotIn("leech_warning", f)
        # The only source of leech: a line of the item must be kept, a rune can be socketed again
        needs["slots"][0]["lines"] += [{"kind": "explicit", "text": "Leeches 7.4% of Physical Damage as Life"},
                                       {"kind": "rune", "text": "Leeches 7% of Physical Damage as Mana"}]
        needs["slots"][0]["leechOnlyHere"] = {"life": 29.9, "mana": 12}
        f = condense_trade_filter(needs, craft, 78, endgame=True)
        self.assertEqual({x["stat"]: x["min"] for x in f["keep_from_worn_item"]}.get("Leeches #% of Physical Damage as Life"), 7)
        self.assertEqual([(x["kind"], x["in_rune"]) for x in f["only_source_of_leech"]], [("life", False), ("mana", True)])
        self.assertIn("29.9 per second", f["leech_warning"])

    def test_leech_left_out_of_an_answer(self):
        from poe2_assistant.agent import leech_left_out
        only = [{"kind": "life", "per_second": 54.4, "in_rune": False}, {"kind": "mana", "per_second": 58.9, "in_rune": True}]
        self.assertEqual(len(leech_left_out("Look for 300 DPS.", only)), 2)
        left = leech_left_out("Lebensleech von 9,37 % (einzige Quelle)", only, german=True)
        self.assertEqual(len(left), 1)
        self.assertIn("Mana-Leech (58.9", left[0])
        self.assertEqual(leech_left_out("Keep life leech; the mana leech is in a rune, socket it again.", only), [])
        self.assertEqual(leech_left_out("Leeches 9% of Physical Damage as Life", only[:1]), [])
        self.assertEqual(leech_left_out("Anything", []), [])

    def test_looked_up_passive_points_to_the_rating(self):
        from poe2_assistant.tools import with_passive_hint
        texts = {"nodes": [{"name": "A Debt to Darkness"}]}
        self.assertIn("evaluate_passive", with_passive_hint({"entries": []}, texts, " a debt to darkness ")["next_step"])
        self.assertEqual(with_passive_hint({"entries": []}, texts, "Darkness"), {"entries": []})

    def test_simulation_comes_before_pobs_zero(self):
        from poe2_assistant.tools import SIMULATED, with_simulation
        self.assertTrue(SIMULATED.search("+5 to Maximum Darkness"))
        self.assertFalse(SIMULATED.search("10% increased Attack Damage"))
        fight = {"passives": ["removed X (1 point)"], "note": "n", "simulated": {"change_percent": {"lowest": -23.6, "highest": -7.0}, "orders": []}}
        out = with_simulation({"allocated": True, "summary": "DPS +0.0 %", "stats": ["+5 to Maximum Darkness"]}, fight)
        self.assertEqual(next(iter(out)), "summary")
        self.assertIn("-23.6 to -7 %", out["summary"])
        self.assertEqual(out["path_of_building_only"], "DPS +0.0 %")

    def test_missing_arguments(self):
        from poe2_assistant.tools import missing_arguments
        self.assertEqual(missing_arguments("evaluate_passive", {}), ["name"])
        self.assertEqual(missing_arguments("evaluate_passive", {"name": " "}), ["name"])
        self.assertEqual(missing_arguments("evaluate_passive", {"name": "Siphon"}), [])
        self.assertEqual(missing_arguments("passive_respec", {}), [])

    def test_no_respec_found(self):
        from poe2_assistant.tools import condense_respec
        self.assertTrue(condense_respec({"respec": {"add": [], "remove": []}})["respec_suggestion"].startswith("None"))
        plan = {"add": [{"name": "Siphon", "points": 1}], "remove": ["Mana Leech"], "tried": []}
        self.assertEqual(condense_respec({"respec": plan})["respec_suggestion"], {"add": plan["add"], "remove": ["Mana Leech"]})

    def test_mana_balance(self):
        from poe2_assistant.tools import mana_balance
        now = {"cost": 116, "regen": 59, "leech": 39, "pool": 720}
        m = mana_balance({**now, "leech": 0}, now)
        self.assertEqual((m["per_second"], m["empty_after_seconds"]), (-57, 12.6))
        self.assertEqual(m["before"], {"per_second": -18, "empty_after_seconds": 40.0})
        self.assertIn("never runs out", mana_balance({**now, "cost": 90})["summary"])
        self.assertIsNone(mana_balance({**now, "cost": 0}))

    def test_attribute_swap(self):
        from poe2_assistant.tools import attribute_swap
        s = {"points": 2, "moves": [{"from": "Dex", "to": "Int", "points": 2}], "enough": True, "stillMissing": {"Str": 0, "Dex": 0, "Int": 0}}
        self.assertEqual(attribute_swap(s)["summary"], "Usable: switch 2 attribute passives (2 from Dexterity to Intelligence)")
        self.assertIn("still missing 3 Intelligence", attribute_swap({**s, "enough": False, "stillMissing": {"Int": 3}})["summary"])
        self.assertIsNone(attribute_swap({**s, "points": 0}))
        self.assertIsNone(attribute_swap(None))

    def test_respec_conditions_and_mana_note_once(self):
        from poe2_assistant.tools import condense_respec
        mana = {"kind": "manaShort", "manaMissingPerSecond": 28.6}
        r = {"leastValuable": [], "notCalculatedByPoB": [],
             "bestTargets": [{"name": "Lucidity", "points": 5, "dpsPercent": 0, "ehpPercent": 18.9,
                              "conditions": [mana], "unreliableWithManaShortage": True}],
             "respec": {"add": [{"name": "High Alert", "points": 5, "conditions": [{"kind": "fullLife"}]}]}}
        out = condense_respec(r)
        line = out["best_targets_per_point"][0]
        self.assertEqual(line.count("mana"), 2)  # "takes damage from mana first ... mana balance", not the condition again
        self.assertIn("Full Life", out["respec_suggestion"]["add"][0]["conditions"][0])


class CondenseJewel(unittest.TestCase):
    def test_socket_lines(self):
        r = {"kind": "jewel", "item": {"name": "Ruby of Potency"}, "mainSkill": "Stab", "unsupportedLines": [], "maxPoints": 4,
             "options": [
                 {"nodeId": 32671, "near": "Conservative Casting", "allocated": False, "points": 1,
                  "dpsPercent": 2.2, "ehpPercent": 0, "jewelDpsPercent": 2.2, "jewelEhpPercent": 0},
                 {"nodeId": 100, "near": "Shadewalk", "allocated": True, "points": 0, "replaces": {"name": "Old Gem"},
                  "dpsPercent": 1.0, "ehpPercent": -0.5, "jewelDpsPercent": 1.0, "jewelEhpPercent": -0.5},
             ]}
        out = condense_comparison(r)
        self.assertEqual(out["kind"], "jewel")
        self.assertEqual(out["sockets_best_first"][0],
                         "Socket near Conservative Casting (node 32671, 1 point for the path): DPS +2.2 %, EHP +0.0 % "
                         "(jewel alone: DPS +2.2 %, EHP +0.0 %)")
        self.assertEqual(out["sockets_best_first"][1],
                         "Socket near Shadewalk (node 100, already allocated, replaces Old Gem): DPS +1.0 %, EHP -0.5 %")


class CondenseGems(unittest.TestCase):
    def setUp(self):
        self.r = {
            "skill": "Stab", "dps": 1000,
            "currentSupports": [{"name": "Weak II", "dpsPercentIfRemoved": -18.6}],
            "bestSwaps": [{"remove": "Weak II", "add": "Fast", "dpsPercent": 14.1, "tier": 4},
                          {"remove": "Weak II", "add": "Slow", "dpsPercent": -5.7, "tier": 4}],
            "bestToAdd": [{"name": "Fast", "tier": 4, "dpsPercentIfAdded": 40.3,
                           "replacesSameFamily": "Weak II", "usedInOtherSkills": ["Throw"]}],
            "unverifiedAvailability": [{"name": "Bleed III", "tier": 0, "dpsPercentIfAdded": 69}],
        }

    def test_lines(self):
        out = condense_gems(self.r)
        self.assertEqual(out["current_supports"], ["Weak II: worth 18.6 % DPS (lost if removed)"])
        self.assertEqual(out["best_swaps"], ["Replace Weak II with Fast (tier 4): DPS +14.1 %"])
        self.assertIn("same gem family as Weak II", out["best_to_add"][0])
        self.assertIn("already used in: Throw", out["best_to_add"][0])

    def test_tier_zero_gems_stay_separate(self):
        out = condense_gems(self.r)
        self.assertEqual(out["unverified_availability"], ["Bleed III: DPS +69.0 % if added"])
        self.assertFalse(any("Bleed" in line for line in out["best_to_add"] + out["best_swaps"]))


class Assumptions(unittest.TestCase):
    def test_overview_names_uncalculated_mechanics_and_crit_assumption(self):
        out = condense_overview({
            "mainSkill": "Blade of Night", "dps": {"Blade of Night": {"dps": 6292.4}},
            "config": [{"label": "Have you Crit Recently?", "value": "yes",
                        "setByAssistant": {"critChance": 15, "hitsPerSecond": 2.26, "noCritIn4sPercent": 23}}],
            "mechanicsNotCalculated": [
                {"mechanic": "Stealth", "usedBy": ["Shroud"], "pobSetting": "Are you in Stealth?", "dpsPercentWithSetting": 0},
                {"mechanic": "Ambush", "usedBy": ["Blade of Night"]}]})
        self.assertIn("23 %", out["assistant_assumption"])
        self.assertIn("+0.0 %", out["mechanics_not_calculated"][0])
        self.assertIn("no setting", out["mechanics_not_calculated"][1])
        self.assertNotIn("stealth_setting_note", out)

    def test_overview_warns_about_the_stealth_setting(self):
        def note(**m):
            return condense_overview({"mainSkill": "Blade of Night", "dps": {"Blade of Night": {"dps": 1}}, "mechanicsNotCalculated": [
                {"mechanic": "Ambush", "usedBy": ["Blade of Night"], "pobSetting": "Are you in Stealth?", **m}]})
        self.assertIn("not steady damage", note(dpsPercentWithSetting=15.2)["stealth_setting_note"])
        on = note(settingOn=True)
        self.assertIn("too high", on["stealth_setting_note"])
        self.assertIn("is on", on["mechanics_not_calculated"][0])

    def test_mana_fixes_mark_leech_and_life_cost(self):
        out = mana_fixes({"mainSkill": "Blade of Night", "spiritFree": 10, "balance": -34.1, "options": [
            {"support": "Lifetap", "tier": 2, "inSkill": "Blade of Night", "spiritLeft": 10, "regenerationChange": 0,
             "costChange": -74.6, "leechWhileHittingChange": 0, "lifeCostPerSecondChange": 97.2, "dpsPercent": 0, "usedSupports": 4,
             "drainsLife": True},
            {"support": "Mana Leech", "tier": 2, "inSkill": "Blade of Night", "spiritLeft": 10, "regenerationChange": 0,
             "costChange": 0, "leechWhileHittingChange": 16.3, "lifeCostPerSecondChange": 0, "dpsPercent": 0, "usedSupports": 4,
             "orSwap": {"replaces": "Close Combat II", "dpsPercent": -17.5, "leechWhileHittingChange": 13.5}}]})
        self.assertIn("life per second instead", out["supports_that_help"][0])
        self.assertIn("life drains", out["supports_that_help"][0])
        self.assertIn("only while hitting", out["supports_that_help"][1])
        self.assertIn("replaces Close Combat II: damage -17.5 %", out["supports_that_help"][1])
        self.assertIn("Perfect Jeweller's Orb", out["supports_that_help"][1])

    def test_skill_without_damage_lists_allowed_supports(self):
        out = condense_gems({"error": "no damage", "noDamage": True, "skill": "Bloodstalker",
                             "currentSupports": [{"name": "Retreat I", "appliesTo": ["Death's Dagger"]},
                                                 {"name": "Odd One", "appliesTo": []}],
                             "allowedSupports": [{"name": "Reprieve", "tier": 2, "appliesTo": ["Bloodstalker"]}]})
        self.assertTrue(out["deals_no_damage"])
        self.assertIn("Death's Dagger", out["current_supports"][0])
        self.assertIn("NOTHING", out["current_supports"][1])
        self.assertEqual(out["allowed_supports_by_part"], {"Bloodstalker": ["Reprieve (tier 2)"]})

    def test_socket_need(self):
        self.assertIn("Lesser", socket_need(3))
        self.assertIn("Greater", socket_need(4))
        self.assertIn("only as a swap", socket_need(6))


class AnointsAndSockets(unittest.TestCase):
    def test_anoints(self):
        r = condense_anoints({"mainSkill": "Stab", "bestForDamage": [
            {"name": "Sharp", "dpsPercent": 9.6, "ehpPercent": 6.1, "stats": ["x"], "emotions": ["Liquid Disgust"], "points": 6, "conditions": [{"kind": "notHit"}]}]})
        self.assertEqual(r["worn_anoint"], "none")
        best = r["best_for_damage"][0]
        self.assertEqual(best["summary"], "Sharp: DPS +9.6 %, EHP +6.1 %")
        self.assertIn("not been Hit", str(best["conditions"]))
        self.assertEqual(condense_anoints({"error": "No amulet is equipped."}), {"error": "No amulet is equipped."})

    def test_sockets(self):
        s = {"near": "Sharp", "points": 1, "allocated": False, "damage": {"dpsPercent": 6.8, "ehpPercent": 0}}
        r = condense_sockets({"sockets": [s], "damageJewel": {"base": "Ruby", "lines": ["10% increased Attack Damage"]}})["free_jewel_sockets"]
        self.assertEqual(r["sockets"], ["Jewel socket near Sharp (1 point): damage jewel DPS +6.8 %, EHP +0.0 %"])
        self.assertEqual(r["damage_jewel"], "Ruby: 10% increased Attack Damage")
        self.assertEqual(condense_sockets({"sockets": []}), {})

    def test_ambush_list_is_kept_apart_from_dps(self):
        ambush = {"rated": [{"name": "Maximum Darkness", "points": 1, "ambushPercent": 3.7, "stats": ["+3 to Maximum Darkness"]}],
                  "textOnly": [{"name": "Shade Life", "points": 1, "stats": ["Shades have 15% increased maximum Life"]}]}
        r = condense_passives({"mainSkill": "Stab", "ambush": ambush})
        self.assertEqual(r["best_for_damage"], [])
        own = r["for_ambush_and_darkness"]
        self.assertEqual(own["rated"][0]["summary"], "Maximum Darkness (1 point): +3.7 % for one Ambush Hit of Stab with full Darkness")
        self.assertEqual(own["without_a_number"][0]["name"], "Shade Life (1 point)")
        self.assertNotIn("for_ambush_and_darkness", condense_passives({"mainSkill": "Stab"}))

    def test_support_behind_a_setting_is_not_called_useless(self):
        off = {"name": "Retreat III", "tier": 3, "settingOff": ["Have you Melee Hit Recently?"]}
        r = condense_gems({"skill": "Knives", "dps": 100, "behindSetting": [off], "currentSupports": [{**off, "dpsPercentIfRemoved": 0}]})
        for x in (r["current_supports"][0], r["not_rated_setting_is_off"][0]):
            self.assertIn("NOT COUNTED", x)
            self.assertIn("Have you Melee Hit Recently?", x)

    def test_weak_spots(self):
        r = weak_spots({"level": 80, "amuletWithoutAnoint": True, "freeJewelSockets": [0, 1, 3]})
        self.assertIn("anoint_options", r["amulet_without_anoint"])
        self.assertEqual(r["free_jewel_sockets"], ["allocated and empty", "1 point away", "3 points away"])
        self.assertNotIn("amulet_without_anoint", weak_spots({"level": 80}))


if __name__ == "__main__":
    unittest.main()
