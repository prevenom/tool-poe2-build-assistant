"""Imports a character from the PoE API into a build file with Path of Building's own import."""
import json
import os
import shutil
import tempfile

from . import pob, poe_api


def run_import(pob_path: str, poe_character: str, realm: str, build_path: str) -> dict:
    """Fetches the character and writes the build file. An existing build keeps its Configuration block
    (quests, act, enemy settings) and is saved as .bak first; a missing build file is created."""
    try:
        body = poe_api.fetch_character(pob_path, poe_character, realm or "poe2")
    except poe_api.ImportFailed as e:
        raise ValueError(str(e)) from None
    tmp = tempfile.mkdtemp(prefix="poe2-import-")
    jpath, opath = os.path.join(tmp, "character.json"), os.path.join(tmp, "import.xml")
    try:
        with open(jpath, "w", encoding="utf-8") as f:
            f.write(body)
        r = pob.import_character(pob_path, build_path, jpath, opath)
        if r.get("error") or not os.path.isfile(opath):
            raise ValueError("PoB's import failed: " + str(r.get("error") or "no result"))
        with open(opath, encoding="utf-8") as f:
            result = f.read()
        if os.path.isfile(build_path):
            with open(build_path, encoding="utf-8") as f:
                current = f.read()
            try:
                result = poe_api.keep_config(result, current)
            except poe_api.ImportFailed as e:
                raise ValueError(str(e)) from None
            shutil.copyfile(build_path, build_path + ".bak")
        with open(build_path + ".tmp", "w", encoding="utf-8", newline="\n") as f:
            f.write(result)
        os.replace(build_path + ".tmp", build_path)
    finally:
        for p in (jpath, opath):
            if os.path.exists(p):
                os.unlink(p)
        os.rmdir(tmp)
    return {"character": r.get("name"), "level": r.get("level"), "class": r.get("class"),
            "skipped": [f"{x['name']} ({x.get('place') or '?'})" for x in r.get("skipped") or []],  # items PoB left out
            "league": json.loads(body)["character"].get("league")}


def remember_league(folder: str, league: str | None) -> None:
    """Keeps the character's league (from the PoE API) for the price check."""
    if league:
        with open(os.path.join(folder, "league.txt"), "w", encoding="utf-8") as f:
            f.write(league + "\n")


def league_of(folder: str) -> str | None:
    """The league at the last import; None for a build that was never imported from the game."""
    try:
        with open(os.path.join(folder, "league.txt"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None
