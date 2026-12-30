"""Exiled Exchange 2 as an optional companion, used the way Path of Building is: a separate program that keeps
its own code, is downloaded from its official releases (setup.cmd -ExiledExchange) and is only called here.

https://github.com/Kvan7/Exiled-Exchange-2 (MIT). It price checks items on the trade site, in the game (overlay,
hotkeys) and in its own page. This tool sends no trade request of its own: it starts the program when the player
asks for it, shows its page, and reads the stat list it serves locally (which stats exist in a local and a global
version on the trade site).
"""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .config import REPO

FOLDER = os.path.join(REPO, "ee2")
EXE = "Exiled-Exchange-2.exe"
PORT = 8770
URL = f"http://127.0.0.1:{PORT}"
RELEASES = "https://api.github.com/repos/Kvan7/Exiled-Exchange-2/releases/latest"
USER_AGENT = "poe2-build-assistant-updater"
_lock = threading.Lock()
_stats: dict[str, list] | None = None


def _get(url: str, timeout: float = 30) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=timeout) as r:
        return r.read()


def installed(folder: str = FOLDER) -> bool:
    return os.path.isfile(os.path.join(folder, EXE))


def version(folder: str = FOLDER) -> str | None:
    f = os.path.join(folder, ".version")
    if not os.path.isfile(f):
        return None
    with open(f, encoding="utf-8-sig") as fh:
        return fh.read().strip() or None


def running() -> bool:
    try:
        return "version" in json.loads(_get(URL + "/config", timeout=1.5))
    except (OSError, ValueError):
        return False


def info() -> dict:
    out = {"supported": os.name == "nt", "installed": installed(), "version": version(), "running": False}
    try:
        state = json.loads(_get(URL + "/config", timeout=1.5))
        out["running"] = "version" in state
        out["league"] = json.loads(state.get("contents") or "{}").get("leagueId")
        # The page reads its settings once: a new value tells the tool to load it again
        out["settings"] = hashlib.sha256((state.get("contents") or "").encode()).hexdigest()[:12]
    except (OSError, ValueError):
        pass
    if out["running"]:
        out["url"] = relay_url()
    return out


def league_check(character: str | None, program: str | None) -> dict:
    """Whether the program searches the character's league; "wrong" only if both are known and differ."""
    def trade(name):  # solo self-found characters cannot trade: the league they belong to counts
        return " ".join(w for w in (name or "").split() if w.upper() != "SSF").lower()
    return {"character": character, "program": program, "settings_url": URL + "/",
            "wrong": bool(character and program) and trade(character) != trade(program)}


# ---------- Its page inside this tool ----------
WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
RELAY_PORT = 8771
_relay = None


class Relay(BaseHTTPRequestHandler):
    """Passes Exiled Exchange 2's own local server on, and adds a style sheet and a small script to its page
    (web/ee2-embed.*): only the price window, in this tool's look, and an item can be handed over. The program
    itself is not changed, and what it asks the trade site is its own request. Only reachable from this PC."""
    upstream = URL
    protocol_version = "HTTP/1.1"
    SKIP = {"connection", "keep-alive", "transfer-encoding", "content-length", "content-encoding", "host",
            "accept-encoding", "access-control-allow-origin"}

    def log_message(self, fmt, *args):
        pass

    def _answer(self, code: int, headers, body: bytes):
        self.send_response(code)
        for k, v in headers:
            if k.lower() not in self.SKIP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _own_page(self) -> bool:
        """Only this relay's own page may use it: no other host name, no request from a foreign website."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts)

    def _pass(self):
        try:
            if not self._own_page():
                return self._answer(403, [], b"")
            if self.path in ("/ee2-embed.css", "/ee2-embed.js"):
                with open(os.path.join(WEB, self.path[1:]), "rb") as f:
                    kind = "text/css" if self.path.endswith("css") else "text/javascript"
                    return self._answer(200, [("Content-Type", kind + "; charset=utf-8"), ("Cache-Control", "no-store")], f.read())
            n = int(self.headers.get("Content-Length") or 0)
            data = self.rfile.read(n) if n else None
            req = urllib.request.Request(self.upstream + self.path, data=data, method=self.command,
                                         headers={k: v for k, v in self.headers.items() if k.lower() not in self.SKIP | {"origin", "referer"}})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    code, headers, body = r.status, r.headers.items(), r.read()
            except urllib.error.HTTPError as e:  # e.g. rate limited by the trade site: the page shows it
                code, headers, body = e.code, e.headers.items(), e.read()
            if self.path.split("?")[0] == "/" and b"<head>" in body:
                body = body.replace(b"<head>", b'<head><script src="/ee2-embed.js"></script>', 1)
                body = body.replace(b"</head>", b'<link rel="stylesheet" href="/ee2-embed.css"></head>', 1)
            self._answer(code, headers, body)
        except ConnectionError:
            self.close_connection = True
        except OSError:
            self._answer(502, [], b"Exiled Exchange 2 does not answer.")

    do_GET = do_POST = _pass


def relay_url(handler=Relay, port: int = RELAY_PORT) -> str:
    """Starts the relay once and returns its address (another free port if the usual one is taken)."""
    global _relay
    with _lock:
        if _relay is None:
            class Server(ThreadingHTTPServer):
                daemon_threads = True
                allow_reuse_address = os.name != "nt"  # see DualServer in server.py
            try:
                _relay = Server(("127.0.0.1", port), handler)
            except OSError:
                _relay = Server(("127.0.0.1", 0), handler)
            threading.Thread(target=_relay.serve_forever, name="ee2-relay", daemon=True).start()
        return f"http://127.0.0.1:{_relay.server_address[1]}"


def start() -> dict:
    """Starts the program with a fixed local port. It unpacks itself first, which takes up to half a minute."""
    if not installed():
        raise ValueError("Exiled Exchange 2 is not installed. Run setup.cmd -ExiledExchange once.")
    with _lock:
        if not running():
            # --no-updates: the portable version cannot replace itself; update() below does it
            subprocess.Popen([os.path.join(FOLDER, EXE), f"--listen=127.0.0.1:{PORT}", "--no-updates"], cwd=FOLDER,
                             creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            for _ in range(90):
                if running():
                    break
                time.sleep(0.5)
            else:
                raise ValueError("Exiled Exchange 2 did not answer. Is it already running without this tool? "
                                 "Close it in the system tray and try again.")
    stats()  # fetch its stat list while it runs
    return info()


def update(folder: str = FOLDER, force: bool = False, log=print) -> str | None:
    """Installs the newest official release (portable exe), checked against the checksum GitHub publishes.
    Without force only an existing install is updated. Returns the new version, or None if nothing changed."""
    if not force and not installed(folder):
        return None
    release = json.loads(_get(RELEASES))
    tag = release["tag_name"]
    if installed(folder) and version(folder) == tag:
        return None
    if running():  # its file is in use; the next check tries again
        return None
    name = f"Exiled-Exchange-2-{tag.lstrip('v')}.exe"
    asset = next((a for a in release["assets"] if a["name"] == name), None)
    digest = (asset or {}).get("digest") or ""
    if not digest.startswith("sha256:"):
        raise RuntimeError(f"The release {tag} has no {name} with a checksum.")
    os.makedirs(folder, exist_ok=True)
    part = os.path.join(folder, EXE + ".part")
    log(f"Downloading Exiled Exchange 2 {tag} ({asset['size'] // 1048576} MB) ...")
    h = hashlib.sha256()
    done = shown = 0
    try:
        req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                h.update(chunk)
                f.write(chunk)
                done += len(chunk)
                quarter = done * 4 // asset["size"]
                if shown < quarter < 4:  # 25, 50 and 75 %; the end has its own message
                    shown = quarter
                    log(f"  {quarter * 25} %")
        if h.hexdigest() != digest.removeprefix("sha256:"):
            raise RuntimeError("The download does not match its checksum; nothing was installed.")
        os.replace(part, os.path.join(folder, EXE))
    finally:
        if os.path.exists(part):
            os.remove(part)
    with open(os.path.join(folder, ".version"), "w", encoding="ascii") as f:
        f.write(tag + "\n")
    log(f"Exiled Exchange 2 {tag} is installed.")
    return tag


def _index(ndjson: str) -> dict[str, list]:
    """Stats that the trade site lists twice, as {name: item kinds on which the local version counts}."""
    out = {}
    for line in ndjson.splitlines():
        entry = json.loads(line) if line.strip() else {}
        resolve = entry.get("resolve") or {}
        if resolve.get("strat") != "select":
            continue
        for kind, s in zip(resolve.get("test") or [], entry.get("stats") or []):
            if kind in ("WEAPON", "ARMOUR") and s and str(s.get("id") or "").startswith("local_"):
                out.setdefault(_key(s["ref"]), []).append(kind)
    return out


def _key(name: str) -> str:
    return name.replace("+", "").strip().lower()


def stats(folder: str = FOLDER) -> dict[str, list]:
    """The local/global list, from the running program or the copy of the last run; empty if never available."""
    global _stats
    if _stats:
        return _stats
    cache = os.path.join(folder, "local-stats.json")
    if installed(folder) and running():
        try:
            _stats = _index(_get(URL + "/data/en/stats.ndjson").decode("utf-8"))
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(_stats, f)
            return _stats
        except (OSError, ValueError, KeyError):
            pass
    try:
        with open(cache, encoding="utf-8") as f:
            _stats = json.load(f)
    except (OSError, ValueError):
        return {}
    return _stats


ARMOUR_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots")
ARMOUR_CLASSES = ("Shield", "Buckler", "Focus")
OTHER_CLASSES = ("Quiver", "Ring", "Amulet", "Belt")


def mark_local(stat: str, slot: str, item_class: str | None, index: dict[str, list] | None = None) -> str:
    """Adds "(Local)" where the trade site has two versions of a stat and the one on this item is the local one."""
    kinds = (stats() if index is None else index).get(_key(stat))
    if not kinds or item_class in OTHER_CLASSES:
        return stat
    kind = "ARMOUR" if slot in ARMOUR_SLOTS or item_class in ARMOUR_CLASSES else "WEAPON" if slot.startswith("Weapon") else None
    return stat + " (Local)" if kind in kinds else stat


def main() -> int:
    """Used by setup.ps1: installs or updates Exiled Exchange 2."""
    if not update(force=True, log=lambda line: print("   " + line, flush=True)):
        print(f"   Exiled Exchange 2 {version()} is up to date.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
