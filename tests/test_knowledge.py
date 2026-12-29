"""Tests for the knowledge base and the own estimates (no PoB, no Ollama; game text is made up).

    python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import coverage, estimates, knowledge  # noqa: E402

TEXT = {
    "class": "Shadow", "pob": "test", "tree": "1_0",
    "constants": {"BaseMaximumDarkness": 30, "BaseMoreDamagePerDarkness": 2, "ImpalePercentage": 0.3, "ImpaleMaximumStacks": 20,
                  "PoisonHitDamagePercentPerMinute": 1200, "BasePoisonDuration": 4, "AssasinNecroticPoisonDurationOverrideMs": 16000,
                  "BleedingHitDamagePercentPerMinute": 1800, "BaseBleedingDuration": 8,
                  "DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies": 1, "MaximumDarknessPerSecondFromImpale": 5000},
    "nodes": [{"name": "Dark Fortune", "type": "Notable", "ascendancy": "Assassin", "lines": ["Regenerate 3 Darkness per second"], "pob": ["part"]},
              {"name": "Far Away", "type": "Notable", "points": 60, "lines": ["Regenerate 9 Darkness per second"], "pob": ["part"]}],
    "gems": [{"name": "Whirling Blades", "support": False, "weapons": ["Dagger"], "text": "Throws knives.", "tier": 7,
              "parts": [{"name": "Dash", "multiplier": 1.0, "lines": ["Fires 20 Projectiles", "Impales on Hit", "200% more Impale Magnitude",
                                                                      "Fires 35% more Projectiles while Dual Wielding"]}]},
             {"name": "Blade Vortex", "support": False, "weapons": ["Dagger"], "attackSpeed": 100, "tier": 11,
              "parts": [{"name": "Blades", "multiplier": 0.2, "lines": ["Non-weapon blades disintegrate after 8 Hits"]}]},
             {"name": "Bow Thing", "support": False, "weapons": ["Bow"], "text": "Gain 5 Darkness", "tier": 1, "parts": []}],
    "uniques": [], "bases": [], "coins": [],
}


def base(anchors=("node:Dark Fortune",), prints=None):
    e = {"id": "darkness", "title": "Darkness", "aliases": ["dunkelheit"], "effect": "A resource.", "formula": "", "conditions": [], "fed_by": [],
         "feeds": [], "conflicts": [], "pob": "no", "pob_note": "", "status": "documented", "open_questions": [], "sources": ["x"], "anchors": list(anchors)}
    return {"entries": [e], "fingerprints": prints if prints is not None else {a: knowledge.fingerprint(TEXT, a) for a in anchors}}


class Lookup(unittest.TestCase):
    def test_finds_entry_by_alias_and_adds_relations(self):
        r = knowledge.lookup(base(), TEXT, "Was macht Dunkelheit? (Darkness)")
        self.assertEqual(r["entries"][0]["title"], "Darkness")
        self.assertIn("does NOT", r["entries"][0]["path_of_building"])
        produces = " ".join(r["relations"]["Darkness"]["produces"])
        self.assertIn("Dark Fortune", produces)
        self.assertNotIn("Far Away", produces)   # too far from the start
        self.assertNotIn("Bow Thing", produces)  # not usable with a dagger

    def test_named_object_shows_text_and_ignored_lines(self):
        r = knowledge.lookup(base(), TEXT, "Far Away")
        self.assertEqual(r["game_texts"][0]["lines_pob_ignores"], ["Regenerate 9 Darkness per second"])

    def test_names_in_a_question(self):
        self.assertEqual(knowledge.names_in(TEXT, "Does Dark Fortune help Whirling Blades?"),
                         ["Dark Fortune = ascendancy (Assassin)", "Whirling Blades = skill (tier 7)"])
        self.assertEqual(knowledge.names_in(TEXT, "What is my life?"), [])

    def test_unknown_topic_says_so(self):
        self.assertFalse(knowledge.lookup(base(), TEXT, "banana split")["found"])

    def test_changed_text_marks_recheck(self):
        self.assertEqual(knowledge.changed_anchors(base(), TEXT), {})
        old = base(prints={"node:Dark Fortune": "000000000000"})
        self.assertIn("RECHECK", knowledge.lookup(old, TEXT, "Darkness")["entries"][0]["status"])
        self.assertIn("darkness", knowledge.changed_anchors(base(("node:Gone",)), TEXT))  # removed by a patch

    def test_shipped_entries_are_complete(self):
        b = knowledge.load()
        ids = [e["id"] for e in b["entries"]]
        self.assertEqual(len(ids), len(set(ids)))
        for e in b["entries"]:
            self.assertTrue(e["effect"] and e["sources"], e["id"])
            self.assertIn(e["status"], b["statuses"], e["id"])
            self.assertIn(e["pob"], ("yes", "part", "no"), e["id"])
            for a in e["anchors"]:
                self.assertIn(a, b["fingerprints"], f"{e['id']}: run 'python -m poe2_assistant.knowledge accept'")


class Estimates(unittest.TestCase):
    def test_ambush(self):
        self.assertEqual(estimates.estimate(TEXT, "ambush", {})["low"], 1.6)
        self.assertEqual(estimates.estimate(TEXT, "ambush", {"dark_torture": True})["low"], 1.42)
        r = estimates.estimate(TEXT, "ambush", {"shades": 3})
        self.assertEqual((r["low"], r["high"]), (1.6, 4.0))  # each Shade adds a copy with 50 % less damage

    def test_impale_is_capped_by_the_limit(self):
        r = estimates.estimate(TEXT, "impale", {"dual_wield": True})
        self.assertEqual(r["high"], 18.0)  # 20 of 27 knives x 0.9

    def test_extra_extraction_multiplies_blades_but_needs_more_impales(self):
        one, three = (estimates.estimate(TEXT, "blade_vortex", {"additional_extractions": x})["high"] for x in (0, 2))
        self.assertTrue(one * 2 < three < one * 3)

    def test_longer_poison_is_worse_with_lethal_venom(self):
        a, b = (estimates.estimate(TEXT, "poison", {"lethal_venom": True, "duration_increased": x})["high"] for x in (0, 40))
        self.assertGreater(a, b)

    def test_crimson_assault_needs_frequent_hits(self):
        def dps(crimson, every):
            return estimates.estimate(TEXT, "bleeding", {"aggravated": True, "crimson_assault": crimson, "seconds_between_hits": every})["high"]
        self.assertGreater(dps(True, 0.5), dps(False, 0.5))
        self.assertLess(dps(True, 5), dps(False, 5))

    def test_unknown_input(self):
        for kind, args in (("nonsense", {}), ("impale", {"applying_skill": "Nothing"})):
            with self.assertRaises(ValueError):
                estimates.estimate(TEXT, kind, args)


class Coverage(unittest.TestCase):
    def test_states(self):
        lines = [{"l": "10% increased Damage", "p": "yes", "n": ["Damage"]}, {"l": "20% increased Damage", "p": "yes", "n": ["Damage"]},
                 {"l": "Half", "p": "part", "n": ["X"]}, {"l": "None", "p": "no"}, {"l": "Unread", "p": "yes", "n": ["Y"]}]
        s = coverage.classify(lines, {"Damage"})
        self.assertEqual(list(s.values()), ["calculated", "in part (ignored)", "not understood", "never read"])


if __name__ == "__main__":
    unittest.main()
