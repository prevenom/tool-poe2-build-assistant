"""Exiled Exchange 2 as an optional companion, without network and without starting it.

    python -m unittest discover -s tests
"""
import hashlib
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from poe2_assistant import exchange, importer  # noqa: E402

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


class League(unittest.TestCase):
    def test_warns_only_if_both_are_known_and_differ(self):
        wrong = lambda *a: exchange.league_check(*a)["wrong"]  # noqa: E731
        self.assertTrue(wrong("Some League", "Standard"))
        self.assertTrue(wrong("HC Some League", "Some League"))
        self.assertFalse(wrong("Some League", "Some League"))
        self.assertFalse(wrong("HC SSF Some League", "HC Some League"))
        self.assertFalse(wrong(None, "Standard"))
        self.assertFalse(wrong("Some League", None))

    def test_league_is_kept_per_character(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(importer.league_of(d))
            importer.remember_league(d, "Some League")
            importer.remember_league(d, None)  # an answer without a league keeps the known one
            self.assertEqual(importer.league_of(d), "Some League")


class RelayPage(unittest.TestCase):
    """A small server stands in for Exiled Exchange 2."""

    @classmethod
    def setUpClass(cls):
        class Program(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                code, body = (200, b"<html><head><title>x</title></head></html>") if self.path == "/" else (429, self.path.encode())
                self.send_response(code)
                self.send_header("X-Rate-Limit-Rules", "Ip")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.rfile.read(int(self.headers["Content-Length"])))
        cls.program = ThreadingHTTPServer(("127.0.0.1", 0), Program)
        handler = type("R", (exchange.Relay,), {"upstream": f"http://127.0.0.1:{cls.program.server_address[1]}"})
        cls.relay = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        for s in (cls.program, cls.relay):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.relay.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        for s in (cls.program, cls.relay):
            s.shutdown()
            s.server_close()

    def get(self, path, data=None, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url + path, data=data, headers=headers), timeout=10) as r:
                return r.status, r.read().decode(), r.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode(), e.headers

    def test_page_gets_the_look_and_the_rest_passes_unchanged(self):
        code, body, _ = self.get("/")
        self.assertEqual(code, 200)
        self.assertLess(body.index("/ee2-embed.js"), body.index("<title>"))
        self.assertIn("/ee2-embed.css", body)
        self.assertIn("price-window", self.get("/ee2-embed.css")[1])
        code, body, headers = self.get("/proxy/www.example.com/a,b?query=1")  # an error answer keeps code and headers
        self.assertEqual((code, body, headers["X-Rate-Limit-Rules"]), (429, "/proxy/www.example.com/a,b?query=1", "Ip"))
        self.assertEqual(self.get("/proxy/x", data=b'{"q": 1}', Origin=self.url)[1], '{"q": 1}')

    def test_foreign_websites_are_refused(self):
        self.assertEqual(self.get("/", Origin="https://evil.example")[0], 403)
        self.assertEqual(self.get("/", Host="evil.example")[0], 403)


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
