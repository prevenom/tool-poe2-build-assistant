"""Finds the builds saved in Path of Building and links one to a new character folder.

PoB keeps builds in its user folder: next to the program in a development or standalone copy
(<PoB>/src/Builds), otherwise in Documents/Path of Building (PoE2)/Builds. A custom location from
PoB's options is stored as buildPath in its Settings.xml. [pob] builds_dir in config.toml adds another.
"""
import datetime
import os
import shutil
import re

NAME = re.compile(r"^[\w\- ]{1,64}$")
BUILD_TAG = re.compile(r"<Build\b([^>]*)>")
ATTR = re.compile(r'(\w+)="([^"]*)"')


def _documents() -> list[str]:
    home = os.path.expanduser("~")
    return [os.path.join(home, "Documents"), os.path.join(home, "OneDrive", "Documents")]


def build_dirs(cfg) -> list[str]:
    candidates = []
    if getattr(cfg, "builds_dir", None):
        candidates.append(cfg.builds_dir)
    user_dirs = [os.path.join(cfg.pob_path, "src")] + [os.path.join(d, "Path of Building (PoE2)") for d in _documents()]
    for user in user_dirs:
        settings = os.path.join(user, "Settings.xml")
        if os.path.isfile(settings):
            with open(settings, encoding="utf-8", errors="replace") as f:
                m = re.search(r'buildPath="([^"]+)"', f.read())
            if m:
                candidates.append(m.group(1))
        candidates.append(os.path.join(user, "Builds"))
    seen, res = set(), []
    for d in candidates:
        d = os.path.normpath(d)
        if os.path.isdir(d) and d.lower() not in seen:
            seen.add(d.lower())
            res.append(d)
    return res


def _info(path: str) -> dict:
    """Class, ascendancy and level from the <Build> tag at the top of the file."""
    with open(path, encoding="utf-8", errors="replace") as f:
        head = f.read(4000)
    m = BUILD_TAG.search(head)
    a = dict(ATTR.findall(m.group(1))) if m else {}
    return {"class": a.get("className"), "ascendancy": a.get("ascendClassName") or None,
            "level": int(a["level"]) if a.get("level", "").isdigit() else None}


def list_builds(cfg) -> list[dict]:
    res = []
    for d in build_dirs(cfg):
        for root, _dirs, files in os.walk(d):
            for fn in files:
                if not fn.lower().endswith(".xml"):
                    continue
                p = os.path.join(root, fn)
                try:
                    info = _info(p)
                except OSError:
                    continue
                if info["class"] is None:  # not a PoB build
                    continue
                res.append({"name": fn[:-4], "path": p.replace("\\", "/"),
                            "folder": os.path.relpath(root, d).replace("\\", "/") if root != d else "",
                            "dir": d.replace("\\", "/"),
                            "modified": datetime.datetime.fromtimestamp(os.path.getmtime(p)).isoformat(timespec="minutes"),
                            **info})
    res.sort(key=lambda b: b["modified"], reverse=True)
    return res


def add_character_from_game(cfg, name: str, poe_character: str) -> str:
    """Creates characters/<name>/ with its own build file, imported from the PoE API (no PoB build needed)."""
    from . import importer
    name = (name or "").strip()
    poe_character = (poe_character or "").strip()
    if not NAME.match(name):
        raise ValueError("The name may contain letters, digits, spaces, - and _ (up to 64 characters).")
    if not poe_character or len(poe_character) > 64:
        raise ValueError("Enter the character's name exactly as in game.")
    folder = os.path.join(cfg.characters_dir, name)
    if os.path.exists(folder):
        raise ValueError(f"A character named '{name}' already exists.")
    os.makedirs(folder)
    try:
        r = importer.run_import(cfg.pob_path, poe_character, "poe2", os.path.join(folder, "build.xml"))
        importer.remember_league(folder, r.get("league"))
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    with open(os.path.join(folder, "character.toml"), "w", encoding="utf-8") as f:
        f.write("# Build file of this character; Reload imports it again from the PoE API\n")
        f.write('build = "build.xml"\n')
        f.write('poe_character = "' + poe_character.replace("\\", "").replace('"', "") + '"\n')
    return name


def add_character(cfg, name: str, build_path: str) -> str:
    """Creates characters/<name>/character.toml pointing at a build found by list_builds."""
    name = (name or "").strip()
    if not NAME.match(name):
        raise ValueError("The name may contain letters, digits, spaces, - and _ (up to 64 characters).")
    known = {b["path"].lower(): b["path"] for b in list_builds(cfg)}
    build = known.get((build_path or "").replace("\\", "/").lower())
    if not build:
        raise ValueError("Pick one of the builds saved in Path of Building.")
    folder = os.path.join(cfg.characters_dir, name)
    if os.path.exists(folder):
        raise ValueError(f"A character named '{name}' already exists.")
    os.makedirs(folder)
    with open(os.path.join(folder, "character.toml"), "w", encoding="utf-8") as f:
        f.write("# Build saved in Path of Building; the assistant always reads its current state\n")
        f.write('build = "' + build.replace("\\", "/").replace('"', '\\"') + '"\n')
    return name
