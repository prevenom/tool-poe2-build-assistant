"""Exiled Exchange 2 as an optional companion, without network and without starting it.

    python -m unittest discover -s tests
"""
import hashlib
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from poe2_assistant import exchange  # noqa: E402

NDJSON = "\n".join(json.dumps(x) for x in (
    {"resolve": {"strat": "select", "test": ["WEAPON", None]},
     "stats": [{"ref": "#% increased Attack Speed", "id": "local_attack_speed_+%"}, {"ref": "#% increased Attack Speed", "id": "attack_speed_+%"}]},
    {"resolve": {"strat": "select", "test": ["ARMOUR", None]},
     "stats": [{"ref": "# to Armour", "id": "local_base_physical_damage_reduction_rating"}, {"ref": "# to Armour", "id": "x"}]},
    {"ref": "# to maximum Life", "id": "base_maximum_life"}))


class LocalStats(unittest.TestCase):
    def test_local_only_where_the_item_has_the_local_version(self):
        i = exchange._index(NDJSON)
        self.assertEqual(i, {"#% increased attack speed": ["WEAPON"], "# to armour": ["ARMOUR"]})
        m = lambda *a: exchange.mark_local(*a, index=i)  # noqa: E731
        self.assertEqual(m("+# to Armour", "Boots", "Boots"), "+# to Armour (Local)")
        self.assertEqual(m("+# to Armour", "Weapon 2", "Shield"), "+# to Armour (Local)")
        self.assertEqual(m("+# to Armour", "Belt", "Belt"), "+# to Armour")
        self.assertEqual(m("#% increased Attack Speed", "Weapon 1", "Dagger"), "#% increased Attack Speed (Local)")
        self.assertEqual(m("#% increased Attack Speed", "Weapon 2", "Quiver"), "#% increased Attack Speed")
        self.assertEqual(m("#% increased Attack Speed", "Gloves", "Gloves"), "#% increased Attack Speed")
        self.assertEqual(m("+# to maximum Life", "Boots", "Boots"), "+# to maximum Life")


class Install(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = os.path.join(self.tmp.name, "ee2")
        self.src = pathlib.Path(self.tmp.name, "download.exe")
        self.src.write_bytes(b"program")

    def tearDown(self):
        self.tmp.cleanup()

    def run_update(self, digest, **kw):
        release = {"tag_name": "v1.2.3", "assets": [{"name": "Exiled-Exchange-2-1.2.3.exe", "size": 7, "digest": digest,
                                                       "browser_download_url": self.src.as_uri()}]}
        with mock.patch.object(exchange, "_get", return_value=json.dumps(release).encode()), \
                mock.patch.object(exchange, "running", return_value=False):
            return exchange.update(self.folder, log=lambda s: None, **kw)

    def test_only_with_the_right_checksum(self):
        with self.assertRaises(RuntimeError):
            self.run_update("sha256:" + "0" * 64, force=True)
        self.assertFalse(exchange.installed(self.folder))
        self.assertEqual(os.listdir(self.folder), [])
        good = "sha256:" + hashlib.sha256(b"program").hexdigest()
        self.assertEqual(self.run_update(good, force=True), "v1.2.3")
        self.assertEqual(exchange.version(self.folder), "v1.2.3")
        self.assertIsNone(self.run_update(good))  # up to date

    def test_never_installed_unasked(self):
        self.assertIsNone(self.run_update("sha256:" + hashlib.sha256(b"program").hexdigest()))
        self.assertFalse(os.path.exists(self.folder))


if __name__ == "__main__":
    unittest.main()
