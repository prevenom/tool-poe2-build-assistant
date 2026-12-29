"""The link to the trade site: which stats it asks for, and that the site can read it back."""
import base64
import gzip
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from poe2_assistant import trade_link  # noqa: E402

STATS = [("pseudo.fire", "+#% total to Fire Resistance"), ("pseudo.life", "+# total maximum Life"), ("explicit.life", "# to maximum Life"),
         ("explicit.speed", "#% increased Attack Speed"), ("explicit.speed_local", "#% increased Attack Speed (Local)"),
         ("explicit.phys", "Adds # to # Physical Damage to Attacks"), ("explicit.level", "# to Level of all Melee Skills"),
         ("explicit.rarity", "#% increased Rarity of Items found"), ("explicit.spirit1", "# to Spirit"), ("explicit.spirit2", "# to Spirit"),
         ("rune.life", "# to maximum Life")]
IDS = trade_link.read_ids("".join(f'{{\n["id"] = "{i}",\n["text"] = "{t}",\n["type"] = "x",\n}},' for i, t in STATS))


def row(stat, best, gain, affix):
    return {"stat": stat, "best": best, "gain": gain, "affix": affix}


def gloves(**more):
    return {"trade_category": "armour.gloves", "can_have_rarity": True, "base_needs": ["dex", "int"],
            "requirements": {"max_level": 85, "max_strength": 65, "max_dexterity": 103, "max_intelligence": 108},
            "minimum_values": [{"stat": "+#% total to Fire Resistance", "min": 35, "missing_today": 3}],
            "keep_from_worn_item": [{"stat": "+# total maximum Life", "min": 141}],
            "weighted_sum_damage": [row("#% increased Attack Speed", 16, 10.7, "Suffix"), row("+# to Level of all Melee Skills", 2, 11.3, "Suffix"),
                                    row("Adds # to # Physical Damage to Attacks", 25.5, 14.4, "Prefix"), row("Something new #", 5, 9, "Prefix")], **more}


class Query(unittest.TestCase):
    def test_gloves(self):
        q, text = trade_link.query(gloves(), IDS)
        must, some = q["stats"]
        self.assertEqual(must, {"type": "and", "filters": [{"id": "pseudo.fire", "value": {"min": 32}}, {"id": "pseudo.life", "value": {"min": 80}}]})
        self.assertEqual((some["type"], some["value"]), ("count", {"min": 2}))
        self.assertEqual([(x["id"], x["value"]["min"]) for x in some["filters"]],
                         [("explicit.phys", 18), ("explicit.level", 2), ("explicit.speed", 12)])
        self.assertEqual(q["status"], {"option": "available"})
        self.assertEqual(text["not_in_link"], ["Something new #"])
        self.assertEqual(q["filters"]["type_filters"]["filters"]["category"]["option"], "armour.gloves")
        # Strength is not limited: the worn base does not need it, and the site may hide items without that requirement
        self.assertEqual(q["filters"]["req_filters"]["filters"], {"lvl": {"max": 85}, "dex": {"max": 103}, "int": {"max": 108}})

    def test_no_attribute_limits_on_a_ring(self):
        q = trade_link.query(gloves(trade_category="accessory.ring", base_needs=[]), IDS)[0]
        self.assertEqual(q["filters"]["req_filters"]["filters"], {"lvl": {"max": 85}})

    def test_a_gap_from_before_is_no_condition(self):
        f = gloves(minimum_values=[{"stat": "+#% total to Fire Resistance", "min": 3, "missing_today": 3}], keep_from_worn_item=[])
        self.assertEqual([s["type"] for s in trade_link.query(f, IDS)[0]["stats"]], ["count"])

    def test_weapon(self):
        f = gloves(trade_category="weapon.dagger", keep_from_worn_item=[{"stat": "Physical DPS (weapon filter)", "min": 316.8}])
        q = trade_link.query(f, IDS)[0]
        self.assertEqual(q["filters"]["equipment_filters"], {"filters": {"pdps": {"min": 316}}})
        self.assertIn("explicit.speed_local", [x["id"] for x in q["stats"][-1]["filters"]])

    def test_only_what_fits_on_an_item(self):
        # Three suffixes are taken: only prefixes are left to ask for, and there is one
        f = gloves(minimum_values=[{"stat": "+#% total to Fire Resistance", "min": 100}])
        some = trade_link.query(f, IDS)[0]["stats"][-1]
        self.assertEqual((some["value"]["min"], [x["id"] for x in some["filters"]]), (1, ["explicit.phys"]))

    def test_one_name_with_two_ids(self):
        f = gloves(minimum_values=[{"stat": "+# to Spirit", "min": 10}], keep_from_worn_item=[])
        spirit = trade_link.query(f, IDS)[0]["stats"][0]
        self.assertEqual((spirit["type"], spirit["value"], len(spirit["filters"])), ("count", {"min": 1}, 2))


class Links(unittest.TestCase):
    def links(self, f, league):
        with mock.patch.object(trade_link, "stat_ids", return_value=IDS):
            return trade_link.links(f, "pob", league)

    def test_read_back(self):
        r = self.links(gloves(), "SSF Some League")
        self.assertTrue(r["plain"]["url"].startswith("https://www.pathofexile.com/trade2/search/Some+League/"))
        packed = r["plain"]["url"].rsplit("/", 1)[1]
        self.assertEqual(json.loads(gzip.decompress(base64.urlsafe_b64decode(packed))), trade_link.query(gloves(), IDS)[0])
        self.assertIn(trade_link.RARITY, [x["stat"] for x in r["rarity"]["minimum"]])

    def test_without(self):
        self.assertEqual(self.links(gloves(), None), {"no_league": True})
        self.assertIsNone(self.links({"error": "Nothing is equipped."}, "Some League"))
        self.assertNotIn("rarity", self.links(gloves(can_have_rarity=False), "Some League"))


if __name__ == "__main__":
    unittest.main()
