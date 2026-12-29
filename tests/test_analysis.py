"""Tests for the build analysis (no PoB, no Ollama; builds and game text are made up).

    python -m unittest discover -s tests
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import analysis, knowledge  # noqa: E402


def gem(name, tags="", support=False, lines=(), multiplier=1.0, text="", cooldown=None):
    return {"name": name, "support": support, "tags": tags, "weapons": [] if support else ["Dagger"], "text": text, "cooldown": cooldown,
            "parts": [{"name": name, "multiplier": None if support else multiplier, "lines": list(lines)}]}


TEXT = {
    "constants": {"BaseMaximumDarkness": 30, "BaseMoreDamagePerDarkness": 2, "BaseMaximumNumberOfShadesLimit": 3, "ImpalePercentage": 0.3,
                  "ImpaleMaximumStacks": 20, "PoisonHitDamagePercentPerMinute": 1200, "BasePoisonDuration": 4,
                  "AssasinNecroticPoisonDurationOverrideMs": 16000},
    "gems": [gem("Whirling Blades", "Projectile, Physical", lines=["Fires 20 Projectiles", "Impales on Hit", "200% more Impale Magnitude"]),
             {**gem("Blade Vortex", "AoE, Physical", lines=["Cannot Impale"]), "attackSpeed": 100,
              "parts": [{"name": "Extraction", "multiplier": 0.2, "lines": ["Cannot Impale"]},
                        {"name": "Blades", "multiplier": 0.2, "lines": ["Non-weapon blades disintegrate after 8 Hits"]}]},
             gem("Blade of Night", "Melee, Strike", text="Cleave, Triggering Grasp of Darkness on enemies Hit."),
             gem("Viper Strike", "Melee, Strike", lines=["Hits inflict Poison"]),
             gem("Cluster Trap", "Trap", lines=["Impales 3 times on Hit"], cooldown=8),
             gem("Shroud", "Melee, Travel", text="Dash and enter Stealth, creating a Shade at your previous location.", cooldown=9),
             gem("Jagged Edge", "Persistent", multiplier=None),
             gem("Impale", support=True, lines=["Supported Skills Impale on Hit"]), gem("Excision", support=True), gem("Dark Torture", support=True),
             gem("Chain Reaction", support=True)],
    "nodes": [], "uniques": [], "bases": [],
}


def line(text, pob="yes", kind="explicit", **without):
    return {"text": text, "kind": kind, "pob": pob, "without": {"dps": 0, "ehp": 0, "stats": [], **without} if pob == "yes" else None}


def build(skills, passives=(), items=(), weapon=None, stats=None):
    """skills: "Skill|Support|Support"; passives: (name, line)"""
    dagger = {"slot": "Weapon 1", "name": "Test", "base": "Dagger", "type": "Dagger", "rarity": "RARE", "lines": []}
    return {
        "class": "Shadow", "ascendancy": "Assassin", "level": 90, "stats": stats or {},
        "skills": [{"name": s.split("|")[0], "gems": [{"name": n, "support": i > 0, "enabled": True} for i, n in enumerate(s.split("|"))]} for s in skills],
        "damage": [{"skill": skills[0].split("|")[0], "dps": 100, "speed": 2}], "items": [dagger, *items],
        "passives": [{"id": i, "name": n, "type": "Notable", "lines": [x], "without": x["without"]} for i, (n, x) in enumerate(passives)],
        "weapons": [{"slot": "Weapon 1", "base": "Dagger", "type": "Dagger", "attackRate": 1.75, "average": weapon or {"Physical": 100}}],
    }


def analyse(*args, **kwargs):
    return analysis.analyse(build(*args, **kwargs), TEXT)


def found(result):
    return " | ".join(x["what"] for x in result["contradictions"])


class Engines(unittest.TestCase):
    def test_blades(self):
        r = analyse(["Whirling Blades", "Blade Vortex|Excision"])
        self.assertEqual(r["lives_on"]["engine"], "Impale and blades")
        self.assertEqual(r["lives_on"]["still_lacks"], [])
        self.assertGreater(r["lives_on"]["own_estimate"][0]["high"], 0)
        self.assertEqual(r["contradictions"], [])

    def test_poison(self):
        r = analyse(["Viper Strike"], [("Lethal Venom", line("50% chance to be re-inflicted as Necrotic Poison", "part"))])
        self.assertEqual(r["lives_on"]["engine"], "Necrotic Poison")

    def test_plain_hits(self):
        self.assertIn("plain Hits", analyse(["Blade of Night"])["lives_on"]["engine"])

    def test_other_class(self):
        self.assertIn("error", analysis.analyse({**build(["Viper Strike"]), "class": "Monk"}, TEXT))


class Contradictions(unittest.TestCase):
    def test_nothing_extracts(self):
        self.assertIn("no other skill extracts", found(analyse(["Whirling Blades"])))
        self.assertNotIn("no other skill extracts", found(analyse(["Whirling Blades", "Blade of Night"])))
        self.assertIn("no other skill extracts", found(analyse(["Whirling Blades", "Blade of Night|Impale"])))

    def test_traps_alone_are_only_unused_potential(self):
        r = analyse(["Cluster Trap"])
        self.assertEqual(r["contradictions"], [])
        self.assertTrue(r["unused_potential"])

    def test_vortex_without_impales(self):
        self.assertIn("nothing to extract", found(analyse(["Blade Vortex"])))

    def test_misplaced_supports(self):
        r = found(analyse(["Whirling Blades|Excision|Impale|Dark Torture", "Blade Vortex", "Cluster Trap|Chain Reaction"]))
        for x in ("Excision on Whirling Blades", "Impale support on Whirling Blades", "Dark Torture on Whirling Blades", "Chain Reaction on Cluster Trap"):
            self.assertIn(x, r)

    def test_dark_torture_needs_income(self):
        self.assertIn("without a fast source", found(analyse(["Blade of Night|Dark Torture"])))
        self.assertNotIn("without a fast source", found(analyse(["Blade of Night|Dark Torture", "Whirling Blades"])))

    def test_lethal_venom(self):
        venom = ("Lethal Venom", line("Necrotic Poison", "part"))
        r = found(analyse(["Viper Strike"], [venom, ("Stacking Toxins", line("Targets can be affected by +1 of your Poisons at the same time")),
                                            ("Lasting Toxins", line("40% increased Poison Duration"))]))
        self.assertIn("Stacking Toxins with Lethal Venom", r)
        self.assertIn("Longer Poison", r)
        self.assertEqual(found(analyse(["Viper Strike"], [venom, ("Building Toxins", line("Targets can be affected by +1 of your Poisons at the same time"))])), "")

    def test_sorrowshroud_and_helmet(self):
        def gear(*slots):
            return [{"slot": s, "name": n, "base": "x", "type": s, "rarity": r, "lines": []} for s, n, r in slots]
        shroud = ("Body Armour", "Sorrowshroud", "UNIQUE")
        self.assertIn("Sorrowshroud", found(analyse(["Viper Strike"], items=gear(shroud, ("Helmet", "Test", "RARE")))))
        self.assertNotIn("Sorrowshroud", found(analyse(["Viper Strike"], items=gear(shroud))))

    def test_weapon_damage_type(self):
        skills = ["Whirling Blades", "Blade Vortex"]
        self.assertIn("not physical", found(analyse(skills, weapon={"Physical": 40, "Fire": 60})))
        self.assertNotIn("not physical", found(analyse(skills, weapon={"Physical": 90, "Fire": 10})))

    def test_every_basis_is_an_entry(self):
        with open(analysis.__file__, encoding="utf-8") as f:
            source = f.read()
        ids = {e["id"] for e in knowledge.load()["entries"]}
        used = set(re.findall(r'"basis": "(\w+)"', source)) | set(re.findall(r'(?<!\.)add\("(\w+)"', source))
        self.assertTrue(used and used <= ids, used - ids)


class CompleteAnswers(unittest.TestCase):
    def setUp(self):
        self.r = analyse(["Whirling Blades|Excision", "Cluster Trap|Chain Reaction"], weapon={"Physical": 40, "Fire": 60})
        self.assertEqual(len(self.r["contradictions"]), 3)

    def test_left_out(self):
        missing = analysis.missing_from("Nothing extracts the Impales, and Excision is misplaced.", self.r)
        self.assertEqual([x["key"] for x in missing], ["Chain Reaction"])

    def test_answer_to_another_question(self):
        self.assertEqual(analysis.missing_from("Your mana runs out.", self.r), [])
        many = {"contradictions": [{"key": k} for k in ("extract", "physical", "Excision", "Spirit", "Chain Reaction", "Jagged Edge", "Sorrowshroud")]}
        self.assertEqual(analysis.missing_from("Useless: Spell Damage (you need physical) and the lines of Sorrowshroud.", many), [])
        self.assertEqual(len(analysis.missing_from("Nothing extracts; not physical; too little Spirit.", many)), 4)


class Waste(unittest.TestCase):
    def test_empowered_lines_need_a_source(self):
        coin = [("Coin", line("Hits with Empowered Attacks Impale", pob="no"))]
        self.assertIn("needs empowered", str(analyse(["Blade of Night", "Whirling Blades"], coin)["wasted"]["feeds_nothing_in_this_build"]))
        text = {**TEXT, "gems": [*TEXT["gems"], gem("Cry", "Warcry", text="Perform a Warcry, Empowering subsequent Melee Attacks."),
                                 gem("Haste of Spells", text="Empowering the next Repeatable Spell you cast to Repeat. Not for attacks.")]}
        for skill, sources in (("Cry", ["Cry"]), ("Haste of Spells", [])):
            f = analysis.Facts(build(["Blade of Night", skill], coin), text)
            self.assertEqual((f.empowerers, "empowered" in f.used), (sources, bool(sources)))

    def setUp(self):
        self.r = analyse(["Blade of Night", "Shroud"], [
            ("Harmful", line("20% reduced Critical Hit Chance", dps=-2.1)), ("Fine", line("20% increased Attack Damage", dps=4)),
            ("Ambush", line("15% increased Damage with Ambushing Skills", "part")), ("Venom", line("20% increased Magnitude of Poison you inflict")),
            ("Healthy", line("40% increased Attack Damage while on Full Life", dps=8))],
            [{"slot": "Ring 1", "name": "Ring", "base": "x", "type": "Ring", "rarity": "RARE", "lines": [
                line("7% increased Cast Speed"), line("+20 to maximum Life", ehp=2), line("30% increased Spell Damage while on Low Life"),
                line("20% increased Slowing Potency")]}])["wasted"]

    def test_lists(self):
        self.assertEqual(self.r["does_nothing"], ["7% increased Cast Speed [Ring (Ring 1)]"])
        self.assertEqual(len(self.r["costs_damage"]), 1)
        self.assertIn("Harmful: 2.1 % MORE", self.r["costs_damage"][0])
        self.assertIn("needs poison", self.r["feeds_nothing_in_this_build"][0])
        self.assertIn("Low Life", self.r["only_under_a_condition_that_is_off_in_pob"][0])
        self.assertIn("Healthy", self.r["pob_counts_it_as_always_on"][0])

    def test_accuracy_on_several_items(self):
        r = analyse(["Blade of Night"], items=[{"slot": s, "name": s, "base": "x", "type": "Ring", "rarity": "RARE", "lines": [
            line("+100 to Accuracy Rating")]} for s in ("Ring 1", "Ring 2")])["wasted"]
        self.assertEqual(r["does_nothing"], [])
        self.assertIn("NOT useless", r["needed_together_replace_at_most_one"][0])

    def test_ignored_by_pob_is_not_waste(self):
        self.assertEqual(self.r["works_but_pob_ignores_it"], ["15% increased Damage with Ambushing Skills [Ambush]"])


class Bottlenecks(unittest.TestCase):
    def test_mana(self):
        stats = {"ManaPerSecondCost": 100, "ManaRegenRecovery": 40, "ManaLeechGainRate": 10, "Mana": 500}
        r = analyse(["Blade of Night"], stats=stats)["bottlenecks"]
        self.assertIn("empty after 10 s", r[0]["why"])
        self.assertEqual(analyse(["Blade of Night"], stats={**stats, "ManaLeechGainRate": 70})["bottlenecks"], [])


if __name__ == "__main__":
    unittest.main()
