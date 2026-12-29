"""Smoke tests for the web server without PoB and without Ollama.

    python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from http.server import ThreadingHTTPServer  # noqa: E402

from poe2_assistant.config import Config  # noqa: E402
from poe2_assistant.server import App, make_handler  # noqa: E402


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(cls.tmp.name, "chars", "ranger"))
        os.makedirs(os.path.join(cls.tmp.name, "chars", "witch"))
        with open(os.path.join(cls.tmp.name, "chars", "witch", "character.toml"), "w") as f:
            f.write('build = "missing.xml"\n')
        os.makedirs(os.path.join(cls.tmp.name, "chars", "remote"))
        with open(os.path.join(cls.tmp.name, "chars", "remote", "build.xml"), "w") as f:
            f.write("<PathOfBuilding2/>")
        with open(os.path.join(cls.tmp.name, "chars", "remote", "character.toml"), "w") as f:
            f.write('build = "build.xml"\nrefresh_url = "http://example.com/import"\n')
        with open(os.path.join(cls.tmp.name, "secret.txt"), "w") as f:
            f.write("do not serve")
        cfg = Config(pob_path=cls.tmp.name, ollama_url="http://127.0.0.1:1", model="m",
                     characters_dir=os.path.join(cls.tmp.name, "chars"), language="English")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(App(cfg)))
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_index_is_served(self):
        code, body = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn(b"PoE2 Build Assistant", body)

    def test_characters(self):
        code, body = self.get("/api/characters")
        self.assertEqual(json.loads(body)["characters"], ["ranger", "remote", "witch"])

    def test_refresh_url_must_be_on_this_pc(self):
        req = urllib.request.Request(self.base + "/api/c/remote/refresh", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req)
        with cm.exception as e:
            self.assertEqual(e.code, 400)
            self.assertIn("on this PC", json.loads(e.read())["error"])

    def test_character_toml_with_missing_build(self):
        code, body = self.get("/api/c/witch/overview")
        self.assertEqual(code, 400)
        self.assertIn("does not exist", json.loads(body)["error"])

    def test_no_files_outside_the_web_folder(self):
        for p in ("/../secret.txt", "/..%2f..%2fsecret.txt", "/%2e%2e/%2e%2e/config.py", "/treeimg/x/../../secret.txt",
                  "/private/../config.toml", "/private/..%2f..%2fconfig.toml", "/private/%2e%2e/src/poe2_assistant/config.py",
                  "/private"):
            self.assertEqual(self.get(p)[0], 404, p)

    def test_unknown_character(self):
        code, body = self.get("/api/c/nobody/overview")
        self.assertEqual(code, 404)
        self.assertIn("not found", json.loads(body)["error"])

    def test_character_without_build_reports_error(self):
        code, body = self.get("/api/c/ranger/overview")
        self.assertEqual(code, 400)
        self.assertIn("exactly one build XML", json.loads(body)["error"])


if __name__ == "__main__":
    unittest.main()
