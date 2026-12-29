"""Local web server for the browser UI.

    poe2-assistant --serve [--port 8766] [--host 127.0.0.1]

Serves the UI from web/ and a small JSON API. Every character folder under characters/ is
available; results are cached until the character's build XML changes.

The server has no login. It listens on 127.0.0.1 unless --host says otherwise; only open it
to your local network (--host 0.0.0.0) if you trust that network.
"""
import json
import shutil
import mimetypes
import os
import re
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import builds, config, exchange, history, pob
from .__main__ import build_xml, character_settings, read_notes
from . import importer, poe_api, trade_link, updater
from .agent import Assistant, from_trade_site
from .tools import (Toolbox, condense_comparison, condense_overview, condense_passive_node, condense_passives, appraisal_summary, price_mods,
                    is_endgame, weak_spots)

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
# Local extensions of this install (e.g. stream overlays): files in <tool>/private/ are served under /private/.
# The folder is in .gitignore and never part of the repository or an update.
PRIVATE = os.path.join(config.REPO, "private")
NAME = re.compile(r"^[\w\- ]{1,64}$")


class Character:
    """Cached state for one character folder. Rebuilt when the build XML changes."""

    def __init__(self, cfg, name: str):
        self.cfg = cfg
        self.name = name
        self.folder = os.path.join(cfg.characters_dir, name)
        self.lock = threading.Lock()       # one PoB-heavy request per character at a time
        self.chat_lock = threading.Lock()
        self.mtime = None
        self._reset()

    def _reset(self):
        self.xml = build_xml(self.folder)
        self.mtime = os.path.getmtime(self.xml)
        self.toolbox = Toolbox(self.cfg.pob_path, self.xml, self.folder)
        self.assistant = Assistant(self.cfg.ollama_url, self.cfg.model, self.toolbox, read_notes(self.folder),
                                   language=self.cfg.language, log=self._log, on_text=self._partial)
        self.chat_partial = ""
        self.cache = {}
        self.chat_log: list[str] = []

    def fresh(self) -> "Character":
        xml = build_xml(self.folder)
        if xml != self.xml or os.path.getmtime(xml) != self.mtime:
            self._reset()
        return self

    def _partial(self, text: str) -> None:
        self.chat_partial = text

    def _log(self, line: str) -> None:
        self.chat_log.append(line)

    def cached(self, key: str, fn):
        if key not in self.cache:
            with self.lock:
                if key not in self.cache:
                    self.cache[key] = fn()
        return self.cache[key]


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.chars: dict[str, Character] = {}
        self.lock = threading.Lock()

    def names(self) -> list[str]:
        d = self.cfg.characters_dir
        if not os.path.isdir(d):
            return []
        return sorted(n for n in os.listdir(d) if os.path.isdir(os.path.join(d, n)) and NAME.match(n))

    def probe_build(self) -> tuple[str, str] | None:
        """A character's build for the updater's test calculations (the first one), or None."""
        for name in self.names():
            folder = os.path.join(self.cfg.characters_dir, name)
            try:
                return build_xml(folder), os.path.join(folder, "quests.json")
            except ValueError:
                continue
        return None

    def forget_all(self) -> None:
        """After a Path of Building update every cached result is outdated."""
        with self.lock:
            self.chars = {}

    def char(self, name: str) -> Character:
        if name not in self.names():
            raise LookupError(f"Character '{name}' not found.")
        with self.lock:
            if name not in self.chars:
                self.chars[name] = Character(self.cfg, name)
            return self.chars[name].fresh()


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "poe2-assistant"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store"):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", cache)
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:
                # The browser closed the connection (reload, restart.cmd, tab closed): nobody to answer
                self.close_connection = True

        def _json(self, data, code: int = 200):
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ValueError("Request too large.")
            return json.loads(self.rfile.read(n) or b"{}")

        def _route(self, method: str):
            url = urlparse(self.path)
            path, q = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if method == "GET" and path.startswith("/treeimg/"):
                    return self._tree_image(path)
                if method == "GET" and not path.startswith("/api/"):
                    return self._static(path)
                if path == "/api/characters" and method == "GET":
                    return self._json({"characters": app.names(), "model": app.cfg.model, "language": app.cfg.language,
                                       "pob": updater.status, "tool": updater.tool_status})
                if path == "/api/characters" and method == "POST":
                    body = self._body()
                    if body.get("poeCharacter"):
                        # A character from the game: imported from the PoE API into its own build file
                        name = builds.add_character_from_game(app.cfg, str(body.get("name") or ""),
                                                              str(body.get("poeCharacter") or ""))
                    else:
                        name = builds.add_character(app.cfg, str(body.get("name") or ""), str(body.get("build") or ""))
                    return self._json({"created": name, "characters": app.names()})
                if path == "/api/ee2" and method == "GET":
                    return self._json(exchange.info())
                if path == "/api/ee2/start" and method == "POST":
                    self._body()
                    return self._json(exchange.start())
                if path == "/api/builds":
                    linked = {}
                    for n in app.names():
                        try:
                            linked[build_xml(os.path.join(app.cfg.characters_dir, n)).replace("\\", "/").lower()] = n
                        except ValueError:
                            pass
                    found = builds.list_builds(app.cfg)
                    for b in found:
                        b["character"] = linked.get(b["path"].lower())
                    return self._json({"dirs": builds.build_dirs(app.cfg), "builds": found})
                m = re.fullmatch(r"/api/c/([^/]+)/([\w/]+)", path)
                if not m:
                    return self._json({"error": "Not found."}, 404)
                c = app.char(m.group(1))
                self._json(self._api(c, method, m.group(2), q))
            except LookupError as e:
                self._json({"error": str(e)}, 404)
            except (ValueError, pob.PobError) as e:
                self._json({"error": str(e)}, 400)
            except Exception as e:  # keep the server alive, but report the error
                traceback.print_exc()
                self._json({"error": f"{type(e).__name__}: {e}"}, 500)

        def _api(self, c: Character, method: str, what: str, q: dict):
            tb = c.toolbox
            if method == "GET":
                if what == "version":
                    # Changes when the build file or the quest progress changes (reload, an import from elsewhere,
                    # PoB saving the file): open pages poll it and refresh their data
                    q_file = os.path.join(c.folder, "quests.json")
                    return {"build": c.mtime, "quests": os.path.getmtime(q_file) if os.path.isfile(q_file) else 0}
                if what == "overview":
                    ov = c.cached("overview", tb.overview)
                    history.record(c.folder, ov, c.mtime)  # snapshot when the build file has changed
                    return {**ov, "weak_spots": weak_spots(ov)} if "error" not in ov else ov
                if what == "craft/bases":
                    return c.cached("craft/bases", lambda: pob.craft(c.cfg.pob_path, c.xml, "bases", config=tb.config))  # cached() locks
                if what == "league":  # does the price check look at the league this character plays in?
                    return exchange.league_check(importer.league_of(c.folder), exchange.info().get("league"))
                if what == "tradefilter":
                    slot = q.get("slot") or ""
                    r = c.cached(f"tradefilter:{slot}", lambda: tb.trade_filter(slot))
                    league = importer.league_of(c.folder) or exchange.info().get("league")
                    return {**r, "link": trade_link.links(r, c.cfg.pob_path, league)}
                if what == "slots":
                    r = c.cached("slots", lambda: pob.slot_needs(c.cfg.pob_path, c.xml, config=tb.config))
                    return {**r, "endgame": is_endgame(c.cached("overview", tb.overview))} if "error" not in r else r
                if what == "tree":
                    return c.cached("tree", lambda: pob.tree(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "passives":
                    pts = min(max(int(q.get("max_points") or 4), 1), 8)
                    return c.cached(f"passives{pts}", lambda: pob.suggest_passives(c.cfg.pob_path, c.xml, pts, 8, config=tb.config))
                if what == "anoints":
                    return c.cached("anoints", lambda: pob.anoints(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "sockets":
                    return c.cached("sockets", lambda: pob.free_sockets(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "passive":
                    node = q.get("node") or ""
                    r = c.cached(f"passive:{node}", lambda: pob.passive_node(c.cfg.pob_path, c.xml, node, config=tb.config))
                    return {**r, "condensed": condense_passive_node(r)} if "error" not in r else r
                if what == "gems":
                    skill = q.get("skill") or ""
                    max_tier = int(q.get("maxTier") or 0)
                    extra = int(q.get("extra") or 0)
                    r = c.cached(f"gems:{skill}:{max_tier}:{extra}", lambda: pob.gem_options(
                        c.cfg.pob_path, c.xml, skill, 8, max_tier=max_tier, extra_sockets=extra, config=tb.config))
                    if r.get("noDamage"):  # not a failure: the UI lists the allowed supports instead
                        r = {k: v for k, v in r.items() if k != "error"}
                    mana = (weak_spots(c.cached("overview", tb.overview)).get("mana") or {})
                    if mana.get("balance_without_leech", 0) < 0:  # also for skills without damage (e.g. Clarity on a buff)
                        # Negative mana balance: also show supports that help it (Spirit, leech, regeneration)
                        r = {**r, "manaFixes": c.cached("mana", lambda: pob.mana_supports(c.cfg.pob_path, c.xml, config=tb.config))}
                    return r
                if what == "plan":
                    return json.loads(tb.run("show_plan", {}))
                if what == "history":
                    return {"entries": list(reversed(history.load(c.folder)))}
                if what == "power":
                    pts = min(max(int(q.get("max_points") or 4), 1), 8)
                    return c.cached(f"power{pts}", lambda: pob.passive_power(c.cfg.pob_path, c.xml, pts, config=tb.config))
                if what == "quests":
                    return c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=tb.config))
                if what == "chat":
                    return {"messages": [m for m in c.assistant.messages if m["role"] in ("user", "assistant") and m.get("content")]}
                if what == "chat/status":  # progress while an answer is being worked out
                    return {"busy": c.chat_lock.locked(), "steps": list(c.chat_log), "partial": c.chat_partial}
            if method == "POST":
                body = self._body()
                if what == "compare":
                    text = body.get("text") or ""
                    if isinstance(text, dict):  # Windows PowerShell 5 sends Get-Content output as {"value": ...}
                        text = text.get("value") or ""
                    text = str(text).strip()
                    if not text:
                        raise ValueError("Paste an item text first.")
                    text = from_trade_site(text) or text  # text copied from the trade site has no "Rarity:" line
                    with c.lock:
                        r = pob.compare_item(c.cfg.pob_path, c.xml, text, str(body.get("slot") or "auto"), config=tb.config)
                    # Jewels: the UI shows the sockets itself, so it gets the structured result
                    if r.get("kind") == "jewel":
                        return r
                    out = condense_comparison(r)
                    if "error" not in out and out.get("options"):
                        with c.lock:
                            app = pob.appraise(c.cfg.pob_path, c.xml, text, out["options"][0]["slot"], config=tb.config)
                        out["appraisal"] = appraisal_summary(app, out)
                    return out
                if what == "pricemods":  # what to tick in the price check (Exiled Exchange 2)
                    text = str(body.get("text") or "").strip()
                    if not text:
                        raise ValueError("Paste an item text first.")
                    with c.lock:
                        return price_mods(pob.appraise(c.cfg.pob_path, c.xml, from_trade_site(text) or text, config=tb.config))
                if what in ("craft/mods", "craft/evaluate"):
                    args = {k: body.get(k) for k in ("base", "ilvl", "slot", "mods", "roll", "rank", "sockets", "runes")}
                    if what == "craft/mods":
                        key = f"craft/mods|{args['base']}|{args['ilvl']}"
                        return c.cached(key, lambda: pob.craft(c.cfg.pob_path, c.xml, "mods", args, config=tb.config))  # cached() locks
                    with c.lock:
                        return pob.craft(c.cfg.pob_path, c.xml, "evaluate", args, config=tb.config)
                if what == "plan":
                    op = body.pop("op", "")
                    if op not in ("add_plan_entry", "update_plan_entry", "remove_plan_entry", "recalculate_plan_entry"):
                        raise ValueError(f"Unknown plan operation: {op}")
                    return json.loads(tb.run(op, body))
                if what == "chat":
                    msg = str(body.get("message") or "").strip()
                    if not msg:
                        raise ValueError("Empty message.")
                    # One answer at a time per character: a second message waits instead of failing
                    if not c.chat_lock.acquire(timeout=600):
                        raise ValueError("The assistant is still busy with an earlier message. Try again in a moment.")
                    try:
                        c.chat_log = []
                        c.chat_partial = ""
                        t = time.time()
                        answer = c.assistant.ask(msg)
                        return {"answer": answer, "steps": c.chat_log, "seconds": round(time.time() - t, 1)}
                    except RuntimeError as e:  # Ollama not reachable
                        raise ValueError(str(e)) from None
                    finally:
                        c.chat_lock.release()
                if what == "refresh":
                    return refresh(c)
                if what == "quests":
                    return save_quests(c, body.get("values") or {})
                if what == "chat/reset":
                    c._reset()
                    return {"ok": True}
            raise LookupError("Not found.")

        def _static(self, path: str):
            root = WEB
            if path == "/private" or path.startswith("/private/"):
                root, path = PRIVATE, path[len("/private"):]
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            f = os.path.normpath(os.path.join(root, rel))
            if not f.startswith(root + os.sep) or not os.path.isfile(f):
                return self._send(404, b"not found", "text/plain")
            with open(f, "rb") as fh:
                body = fh.read()
            ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, body, ctype)

        def _tree_image(self, path: str):
            # Tree graphics from PoB's TreeData (only .webp/.png, only file names)
            m = re.fullmatch(r"/treeimg/(\w+)/([\w\-]+\.(webp|png))", path)
            f = m and os.path.join(app.cfg.pob_path, "src", "TreeData", m.group(1), m.group(2))
            if not f or not os.path.isfile(f):
                return self._send(404, b"not found", "text/plain")
            with open(f, "rb") as fh:
                self._send(200, fh.read(), f"image/{m.group(3)}", "max-age=86400")

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

    return Handler


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def save_quests(c: "Character", values: dict) -> dict:
    """Stores quest progress and the act penalty in the character's quests.json.
    Only settings that PoB offers for quests (and the resistance penalty) are accepted."""
    known = c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=c.toolbox.config))
    allowed = {"resistancePenalty": [o["value"] for o in known["penalty"]["options"]]}
    for q in known["quests"]:
        allowed[q["var"]] = [True, False] if q["type"] == "check" else q["options"]
    overlay = {}
    if os.path.isfile(c.toolbox.config):
        with open(c.toolbox.config, encoding="utf-8") as f:
            overlay = json.load(f)
    for k, v in values.items():
        if k not in allowed or v not in allowed[k]:
            raise ValueError(f"Unknown quest setting or value: {k} = {v!r}")
        overlay[k] = v
    with open(c.toolbox.config, "w", encoding="utf-8") as f:
        json.dump(overlay, f, ensure_ascii=False, indent=1)
    # Every number depends on these settings: drop all cached results
    c.cache = {}
    c.toolbox._overview = None
    return c.cached("quests", lambda: pob.quests(c.cfg.pob_path, c.xml, config=c.toolbox.config))


_import_times: dict[str, float] = {}
_import_lock = threading.Lock()


def import_from_api(c: "Character", settings: dict) -> dict:
    """Imports the character from the PoE API (poe_character in character.toml) into its build file.
    The build's own Configuration (quests, act, enemy settings) is kept; the old file is saved as .bak.
    With pob_gui_build set, the result is also copied into that PoB build while the PoB window is closed."""
    name = str(settings.get("poe_character") or "").strip()
    with _import_lock:
        last = _import_times.get(c.name, 0)
        if time.time() - last < 20:
            raise ValueError("Imported just now. Try again in a few seconds.")
        _import_times[c.name] = time.time()
    with c.lock:
        r = importer.run_import(c.cfg.pob_path, name, str(settings.get("realm") or "poe2"), c.xml)
    importer.remember_league(c.folder, r.get("league"))
    gui = settings.get("pob_gui_build")
    copied = None
    if gui:
        if poe_api.pob_window_open():
            copied = False  # PoB would overwrite it when saving
        else:
            shutil.copyfile(c.xml, gui)
            copied = True
    return {"character": r.get("character"), "level": r.get("level"), "copiedToPob": copied, "skipped": r.get("skipped") or []}


def refresh(c: "Character") -> dict:
    """Re-imports the character, then reads the build again: from the PoE API if character.toml names the
    character (poe_character), otherwise with its refresh_url (a local tool that rewrites the build file)."""
    settings = character_settings(c.folder)
    url = settings.get("refresh_url")
    before = os.path.getmtime(c.xml)
    result = {"imported": False, "changes": []}
    if settings.get("poe_character"):
        result.update(imported=True, importInfo=import_from_api(c, settings))
    elif url:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or u.hostname not in LOOPBACK:
            raise ValueError("refresh_url in character.toml must be an http(s) address on this PC (127.0.0.1 or localhost).")
        req = urllib.request.Request(url, data=b"{}", method="POST", headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                body = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("error")
            except ValueError:
                msg = None
            raise ValueError(f"Import failed: {msg or e.reason}") from None
        except (urllib.error.URLError, OSError) as e:
            raise ValueError(f"The import at {url} is not reachable: {getattr(e, 'reason', e)}") from None
        if isinstance(body, dict) and body.get("error"):
            raise ValueError(f"Import failed: {body['error']}")
        changes = (body.get("importInfo") or {}).get("changes") if isinstance(body, dict) else None
        result.update(imported=True, changes=[str(x) for x in changes] if isinstance(changes, list) else [])
    c.fresh()
    result["buildChanged"] = os.path.getmtime(c.xml) != before
    return result


class DualServer(ThreadingHTTPServer):
    """Answers http and, if a certificate is configured, https on the same port.
    Some embedded browsers (e.g. display widgets) only open https addresses.
    The first byte of a connection tells whether the browser starts a TLS handshake."""
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server bind the same port, and requests then reach either one
    # (an old version keeps answering). Bind exclusively instead: a second start fails with a clear error.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, addr, handler, cert: str | None = None, key: str | None = None):
        super().__init__(addr, handler)
        self.tls = None
        if cert and key:
            self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls.load_cert_chain(cert, key)

    def finish_request(self, request, client_address):
        if self.tls:
            try:
                request.settimeout(5)
                if request.recv(1, socket.MSG_PEEK) == b"\x16":  # TLS handshake
                    request = self.tls.wrap_socket(request, server_side=True)
                request.settimeout(None)
            except (OSError, ssl.SSLError):
                return  # e.g. the browser rejected the certificate
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address):
        # A connection the browser dropped is normal (reload, restart.cmd); print only real errors
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


def serve(cfg, host: str = "127.0.0.1", port: int = 8766) -> None:
    app = App(cfg)
    try:
        httpd = DualServer((host, port), make_handler(app), cfg.tls_cert, cfg.tls_key)
    except OSError:
        sys.exit(f"Port {port} is already in use, probably by an assistant that is still running. "
                 "Use restart.cmd, or stop the other program first.")
    updater.tool_status["current"] = updater.tool_version()  # the page reloads when this changes after an update
    if os.path.isfile(os.path.join(cfg.pob_path, ".version")):
        updater.status["current"] = updater.current_version(cfg.pob_path)
    if cfg.update_pob or cfg.update_tool or cfg.update_exchange:
        # Game data comes from Path of Building, and the tool itself from GitHub: keep both current
        # (checks now and every few hours). restart.cmd only knows the standard port.
        updater.run_in_background(cfg.pob_path, on_update=app.forget_all, update_pob=cfg.update_pob,
                                  update_tool=cfg.update_tool, can_restart=port == 8766, build=app.probe_build,
                                  update_exchange=cfg.update_exchange)
    shown = "127.0.0.1" if host in ("0.0.0.0", "") else host
    print(f"PoE2 build assistant: http://{shown}:{port}" + (f"  and  https://{shown}:{port}" if httpd.tls else "")
          + "  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
