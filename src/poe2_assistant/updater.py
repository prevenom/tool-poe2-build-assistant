"""Keeps the Path of Building that setup.cmd installed (.\\pob) up to date.

All game data (items, modifiers, gems, passive tree) comes from Path of Building, so a game patch reaches the
tool through a PoB update. The check runs when the assistant starts and every few hours while it runs.

- Only a PoB folder that setup.cmd installed is updated (it has a .version file). A PoB clone of your own
  (config.toml [pob] path) is left alone.
- The channel follows the installed version: "dev-<commit>" follows PoB's development branch, anything else
  its latest release.
- Your PoB login (src/Settings.xml) and saved builds (src/Builds) are carried over.
- Nothing is updated while Path of Building itself is open from that folder; the next check tries again.

The tool updates itself from GitHub too (main branch):
- A git clone is fast-forwarded (git pull --ff-only), but only on main and without local changes.
- A zip download is replaced file by file with the newest archive; config.toml, characters/, tls/, python/
  and pob/ stay. The installed commit is kept in .tool-version.
- Then the assistant restarts itself with restart.cmd (only on its standard port 8766).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from . import exchange
from . import pob as pob_calls
from .config import REPO as TOOL_ROOT

POB_REPO = "PathOfBuildingCommunity/PathOfBuilding-PoE2"
USER_AGENT = "poe2-build-assistant-updater"
KEEP = (os.path.join("src", "Settings.xml"), os.path.join("src", "Builds"))
CHECK_EVERY = 6 * 3600

status = {"state": "idle", "current": None, "latest": None, "checked": None, "updated": None, "message": None}
_lock = threading.Lock()


def _version_file(pob: str) -> str:
    return os.path.join(pob, ".version")


def managed(pob: str) -> bool:
    """True for a PoB that setup.cmd installed (and this module may replace)."""
    return os.path.isfile(_version_file(pob))


def current_version(pob: str) -> str:
    with open(_version_file(pob), encoding="utf-8-sig") as f:
        return f.read().strip()


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def latest_version(current: str) -> tuple[str, str]:
    """(version, zip url) of the newest PoB on the channel of the installed one."""
    if current.startswith("dev-"):
        sha = _get_json(f"https://api.github.com/repos/{POB_REPO}/commits/dev")["sha"]
        return "dev-" + sha[:9], f"https://codeload.github.com/{POB_REPO}/zip/{sha}"
    tag = _get_json(f"https://api.github.com/repos/{POB_REPO}/releases/latest")["tag_name"]
    return tag, f"https://codeload.github.com/{POB_REPO}/zip/refs/tags/{tag}"


def pob_window_open(pob: str) -> bool:
    """Is Path of Building running from this folder? Its files are in use then, and it would write its
    login back into the old folder when it closes."""
    runtime = os.path.normcase(os.path.abspath(os.path.join(pob, "runtime")))
    cmd = ["powershell", "-NoProfile", "-Command",
           "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath } | ForEach-Object { $_.ExecutablePath }"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(os.path.normcase(p.strip()).startswith(runtime + os.sep) for p in out.splitlines())


def _download(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def _unpack(zip_path: str, dest: str) -> str:
    """Unpacks the archive into dest and returns the folder inside it. tar is much faster than zipfile.
    On Windows Windows' own tar by its full path: the one found first may be GNU tar (Git Bash), which reads
    "C:" as a remote host."""
    tar = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe") if os.name == "nt" else "tar"
    try:
        r = subprocess.run([tar, "-xf", zip_path, "-C", dest], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ok = r.returncode == 0
    except OSError:
        ok = False
    if not ok:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(dest)
    dirs = [d for d in os.listdir(dest) if os.path.isdir(os.path.join(dest, d))]
    if len(dirs) != 1:
        raise RuntimeError("Unexpected archive layout.")
    return os.path.join(dest, dirs[0])


def probe(pob: str, build: tuple[str, str] | None = None) -> dict:
    """Test calculation with a PoB folder: a new build, and a character of this install if there is one
    (build = (build XML, quests.json)). Raises if the tool cannot load or calculate with it."""
    r = pob_calls.run(pob, "smoke.lua", timeout=180)
    if not r.get("ok"):
        raise RuntimeError(f"test calculation failed: {r}")
    if build:
        r = pob_calls.run(pob, "smoke.lua", os.path.abspath(build[0]), config=build[1], timeout=180)
        if not r.get("ok"):
            raise RuntimeError(f"test calculation with a character failed: {r}")
    return r


def install(pob: str, version: str, url: str, log=print, build: tuple[str, str] | None = None) -> None:
    pob = os.path.abspath(pob)
    parent = os.path.dirname(pob)
    # Work next to .\pob, on the same drive, so the final swap is two quick renames
    work = tempfile.mkdtemp(prefix=".pob-update-", dir=parent)
    try:
        zip_path = os.path.join(work, "pob.zip")
        log(f"Downloading Path of Building {version} ...")
        _download(url, zip_path)
        log("Unpacking ...")
        new = _unpack(zip_path, work)
        if not os.path.isfile(os.path.join(new, "runtime", "lua51.dll")) or not os.path.isdir(os.path.join(new, "src")):
            raise RuntimeError("The download is not a Path of Building folder.")
        for keep in KEEP:
            old = os.path.join(pob, keep)
            if os.path.isdir(old):
                shutil.copytree(old, os.path.join(new, keep), dirs_exist_ok=True)
            elif os.path.isfile(old):
                shutil.copy2(old, os.path.join(new, keep))
        with open(os.path.join(new, ".version"), "w", encoding="ascii") as f:
            f.write(version + "\n")
        # Only a version that passes a test calculation is swapped in; a character's damage must not drop to 0
        log("Testing the new version ...")
        after = probe(new, build)
        if build:
            try:
                before = pob_calls.run(pob, "smoke.lua", os.path.abspath(build[0]), config=build[1], timeout=180)
            except Exception:  # the old version is broken itself: nothing to compare with
                before = {}
            if (before.get("dps") or 0) > 0 and not (after.get("dps") or 0) > 0:
                raise RuntimeError("the new version calculates no damage for a character that has damage now")
        retired = pob + ".old"
        if os.path.exists(retired):
            shutil.rmtree(retired, ignore_errors=True)
        # No PoB calculation may run during the swap
        with pob_calls.paused():
            os.rename(pob, retired)
            try:
                os.rename(new, pob)
            except OSError:
                os.rename(retired, pob)  # put the old one back
                raise
        shutil.rmtree(retired, ignore_errors=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def check_and_update(pob: str, log=print, build=None) -> dict:
    """Checks for a newer PoB and installs it. Never raises: the result is in status."""
    if not _lock.acquire(blocking=False):
        return status
    try:
        if not managed(pob):
            status.update(state="unmanaged", message="Path of Building is your own folder; it is not updated automatically.")
            return status
        cur = current_version(pob)
        status.update(state="checking", current=cur, message=None)
        try:
            latest, url = latest_version(cur)
        except Exception as e:  # offline, GitHub not reachable, rate limit
            status.update(state="idle", checked=time.time(), message=f"Update check failed: {e}")
            return status
        status.update(latest=latest, checked=time.time())
        if latest == cur:
            status.update(state="idle")
            return status
        if pob_window_open(pob):
            status.update(state="waiting", message="Path of Building is open; the update waits until it is closed.")
            return status
        status.update(state="updating")
        try:
            install(pob, latest, url, log, build() if callable(build) else build)
        except Exception as e:
            status.update(state="idle", message=f"Update failed, {cur} stays in use: {e}")
            return status
        status.update(state="idle", current=latest, updated=time.time(),
                      message=f"Path of Building updated from {cur} to {latest}.")
        log(status["message"])
        return status
    finally:
        _lock.release()


# ---------- The tool itself ----------
TOOL_REPO = "prevenom/tool-poe2-build-assistant"
TOOL_BRANCH = "main"
# Never replaced by an update: settings, personal data and what setup installed
TOOL_KEEP = {".git", ".tool-version", "config.toml", "characters", "tls", "python", "pob", "pob.old", "private", "ee2"}
tool_status = {"state": "idle", "current": None, "latest": None, "checked": None, "updated": None, "message": None,
               "restarting": False}
_tool_lock = threading.Lock()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _git(root: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=180, creationflags=_NO_WINDOW)


def tool_version(root: str = TOOL_ROOT) -> str | None:
    if os.path.isdir(os.path.join(root, ".git")):
        try:
            r = _git(root, "rev-parse", "HEAD")
            return r.stdout.strip() if r.returncode == 0 else None
        except OSError:
            return None
    f = os.path.join(root, ".tool-version")
    if os.path.isfile(f):
        with open(f, encoding="utf-8") as fh:
            return fh.read().strip() or None
    return None


def _update_git(root: str, verify=None) -> tuple[bool, str]:
    """(updated, message) for a git clone."""
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if branch != TOOL_BRANCH:
        return False, f"Not updated: the clone is on branch '{branch}', not '{TOOL_BRANCH}'."
    f = _git(root, "fetch", "--quiet", "origin", TOOL_BRANCH)
    if f.returncode != 0:
        raise RuntimeError(f.stderr.strip() or "git fetch failed")
    tool_status["latest"] = _git(root, "rev-parse", f"origin/{TOOL_BRANCH}").stdout.strip()
    behind = int(_git(root, "rev-list", "--count", f"HEAD..origin/{TOOL_BRANCH}").stdout.strip() or 0)
    if not behind:
        return False, ""
    if _git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip():
        return False, "Not updated: the clone has local changes. Commit or discard them, or update by hand."
    old = _git(root, "rev-parse", "HEAD").stdout.strip()
    with pob_calls.paused():  # no PoB call may read the Lua scripts while they change
        m = _git(root, "merge", "--ff-only", "--quiet", f"origin/{TOOL_BRANCH}")
    if m.returncode != 0:
        return False, "Not updated: local commits differ from GitHub (no fast-forward). Update by hand."
    if verify:
        try:
            verify(root)
        except Exception as e:
            with pob_calls.paused():
                _git(root, "reset", "--hard", "--quiet", old)  # the tree was clean before the merge
            return False, f"The new version failed its test and was undone: {e}"
    return True, f"{behind} new change{'s' if behind != 1 else ''} from GitHub."


def _update_zip(root: str, log, verify=None) -> tuple[bool, str]:
    """(updated, message) for a folder from a zip download."""
    sha = _get_json(f"https://api.github.com/repos/{TOOL_REPO}/commits/{TOOL_BRANCH}")["sha"]
    tool_status["latest"] = sha
    if tool_version(root) == sha:
        return False, ""
    work = tempfile.mkdtemp(prefix=".tool-update-", dir=root)
    try:
        zip_path = os.path.join(work, "tool.zip")
        log("Downloading the newest version of the assistant ...")
        _download(f"https://codeload.github.com/{TOOL_REPO}/zip/{sha}", zip_path)
        new = _unpack(zip_path, work)
        if not os.path.isfile(os.path.join(new, "src", "poe2_assistant", "server.py")):
            raise RuntimeError("The download is not this tool.")
        # Replaced files go to a backup inside the work folder, so a failed test can put them back
        backup = os.path.join(work, "previous")
        os.makedirs(backup)
        moved, added = [], []
        with pob_calls.paused():
            for name in os.listdir(new):
                if name in TOOL_KEEP:
                    continue
                target = os.path.join(root, name)
                if os.path.lexists(target):
                    shutil.move(target, os.path.join(backup, name))
                    moved.append(name)
                shutil.move(os.path.join(new, name), target)
                added.append(name)
        if verify:
            try:
                verify(root)
            except Exception as e:
                with pob_calls.paused():
                    for name in added:
                        target = os.path.join(root, name)
                        shutil.rmtree(target) if os.path.isdir(target) else os.remove(target)
                    for name in moved:
                        shutil.move(os.path.join(backup, name), os.path.join(root, name))
                return False, f"The new version failed its test and was undone: {e}"
        with open(os.path.join(root, ".tool-version"), "w", encoding="ascii") as f:
            f.write(sha + "\n")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return True, "Updated to the newest version from GitHub."


def verify_tool(root: str, pob: str, build: tuple[str, str] | None = None) -> None:
    """Test of a freshly updated tool before it restarts: its Python code loads, and its Lua scripts calculate
    with the installed Path of Building. Raises on failure."""
    src = os.path.join(root, "src")
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {src!r}); import poe2_assistant.server"],
                       capture_output=True, text=True, timeout=120, creationflags=_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("the code does not load: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    if os.path.isfile(os.path.join(src, "poe2_assistant", "lua", "smoke.lua")):
        probe(pob, build)
    elif build:  # a version from before smoke.lua: its build overview must still work
        out = pob_calls.run(pob, "build_info.lua", os.path.abspath(build[0]), config=build[1], timeout=180)
        if "error" in out:
            raise RuntimeError(f"build overview failed: {out['error']}")


def check_tool(root: str = TOOL_ROOT, log=print, verify=None) -> dict:
    """Checks GitHub for a newer version of the tool and installs it. Never raises. verify(root) tests the
    new version before it counts; if it raises, the update is undone."""
    if not _tool_lock.acquire(blocking=False):
        return tool_status
    try:
        before = tool_version(root)
        tool_status.update(state="checking", current=before, message=None)
        try:
            if os.path.isdir(os.path.join(root, ".git")):
                updated, msg = _update_git(root, verify)
            else:
                updated, msg = _update_zip(root, log, verify)
        except Exception as e:  # offline, no git, GitHub not reachable
            tool_status.update(state="idle", checked=time.time(), message=f"Update check failed: {e}")
            return tool_status
        tool_status.update(state="idle", checked=time.time(), message=msg or None)
        if updated:
            tool_status.update(current=tool_version(root), updated=time.time())
            log(f"Assistant updated: {msg}")
        return tool_status
    finally:
        _tool_lock.release()


def restart(root: str = TOOL_ROOT) -> bool:
    """Restarts the assistant with restart.cmd in its own window (it stops this process)."""
    script = os.path.join(root, "restart.cmd")
    if os.name != "nt" or not os.path.isfile(script):
        return False
    tool_status["restarting"] = True
    subprocess.Popen(["cmd", "/c", script], cwd=root, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    return True


def run_in_background(pob: str, on_update=None, log=print, update_pob=True, update_tool=True,
                      can_restart=True, build=None, update_exchange=True) -> threading.Thread:
    """Checks now and then every CHECK_EVERY seconds. After a tool update the assistant restarts (if it runs on
    its standard port; otherwise it says that a restart is needed); after a PoB update on_update is called.
    build() returns (build XML, quests.json) of a character for the test calculations, or None."""
    def loop():
        while True:
            if update_tool:
                b = build() if callable(build) else build
                check_tool(log=log, verify=lambda root: verify_tool(root, pob, b))
                if tool_status.get("updated") and not tool_status.get("restarting"):
                    if can_restart and restart():
                        return
                    tool_status["restart_needed"] = True
            if update_pob:
                before = status.get("current")
                check_and_update(pob, log, build)
                if on_update and status.get("updated") and status.get("current") != before:
                    on_update()
            if update_exchange:
                try:
                    exchange.update(log=log)
                except Exception as e:  # offline, GitHub not reachable: the installed version stays
                    log(f"Exiled Exchange 2 was not updated: {e}")
            time.sleep(CHECK_EVERY)
    t = threading.Thread(target=loop, name="updater", daemon=True)
    t.start()
    return t
