"""Runs Path of Building headless and returns the results as Python data.

Every call takes an optional `config`: the path of a character's quests.json, whose Configuration
settings (quest rewards, act penalty) are laid over the build's own settings for that calculation.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "lua_runner.py")
LUA_DIR = os.path.join(HERE, "lua")
MARKER = "###JSON###"


class PobError(RuntimeError):
    pass


# Calls in progress, and a pause while the PoB folder is replaced by an update (updater.py)
_gate = threading.Condition()
_running = 0
_paused = False


@contextmanager
def paused():
    """Waits until no PoB call runs and holds new ones back until the block ends."""
    global _paused
    with _gate:
        while _paused:
            _gate.wait()
        _paused = True
        while _running:
            _gate.wait()
    try:
        yield
    finally:
        with _gate:
            _paused = False
            _gate.notify_all()


def run(pob_path: str, script: str, *args: str, timeout: int = 180, config: str | None = None) -> dict:
    global _running
    cmd = [sys.executable, "-I", "-X", "utf8", RUNNER, pob_path, os.path.join(LUA_DIR, script), *args]
    env = dict(os.environ)
    env.pop("POBTOOL_CONFIG", None)
    if config:  # also when the file does not exist yet: the Lua side then applies its defaults
        env["POBTOOL_CONFIG"] = os.path.abspath(config)
    with _gate:
        while _paused:
            _gate.wait()
        _running += 1
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
    finally:
        with _gate:
            _running -= 1
            _gate.notify_all()
    for line in p.stdout.splitlines():
        if line.startswith(MARKER):
            return json.loads(line[len(MARKER):])
    err = (p.stderr or p.stdout).strip()[-2000:]
    raise PobError(f"PoB call {script} returned no result (exit code {p.returncode}): {err}")


def _with_text_file(text: str, prefix: str, fn):
    fd, path = tempfile.mkstemp(suffix=".txt", prefix=prefix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        return fn(path)
    finally:
        os.remove(path)


# Paths are made absolute because the Lua scripts run in PoB's src/ folder.

def analyse(pob_path: str, build_xml: str, config: str | None = None, item_text: str = "", slot: str = "", removed: str = "", added: str = "") -> dict:
    """item_text and slot: with this item put on. removed and added: with these passives changed (names separated by "|")."""
    if not item_text:
        return run(pob_path, "analyse.lua", os.path.abspath(build_xml), "", "", removed, added, config=config)
    return _with_text_file(item_text, "poe2-item-", lambda p: run(
        pob_path, "analyse.lua", os.path.abspath(build_xml), p, slot, removed, added, config=config))


def combat(pob_path: str, build_xml: str, config: str | None = None, item_text: str = "", slot: str = "", removed: str = "", added: str = "") -> dict:
    """item_text and slot: with this item put on. removed and added: with these passives changed (names separated by "|")."""
    if not item_text:
        return run(pob_path, "combat.lua", os.path.abspath(build_xml), "", "", removed, added, config=config)
    return _with_text_file(item_text, "poe2-item-", lambda p: run(
        pob_path, "combat.lua", os.path.abspath(build_xml), p, slot, removed, added, config=config))


def build_info(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    return run(pob_path, "build_info.lua", os.path.abspath(build_xml), config=config)


def compare_item(pob_path: str, build_xml: str, item_text: str, slot: str = "auto", config: str | None = None) -> dict:
    r = _with_text_file(item_text, "poe2-item-", lambda p: run(
        pob_path, "compare_item.lua", os.path.abspath(build_xml), p, slot, config=config))
    if r.get("isJewel"):
        # A jewel goes into a passive tree socket: compare it there instead
        socket = slot if slot.lower().startswith(("jewel", "#")) or slot.isdigit() else "auto"
        j = compare_jewel(pob_path, build_xml, item_text, socket, config=config)
        # A socket named by the notable next to it ("near Conservative Casting"): keep only those
        name = slot.lower().removeprefix("near ").strip()
        if socket == "auto" and name not in ("", "auto") and "options" in j:
            near = [o for o in j["options"] if (o.get("near") or "").lower() == name]
            if near:
                j["options"] = near
        return {"kind": "jewel", **j}
    return {"kind": "item", **r}


def suggest_passives(pob_path: str, build_xml: str, max_points: int = 4, top: int = 6, config: str | None = None) -> dict:
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "suggest", str(max_points), str(top), config=config)


def anoints(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    """What each notable an amulet can allocate would add, compared with the worn amulet without its anoint."""
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "anoint", config=config)


def free_sockets(pob_path: str, build_xml: str, max_points: int = 4, config: str | None = None) -> dict:
    """Free jewel sockets within reach, each with a good (not perfect) jewel in it."""
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "sockets", str(max_points), config=config)


def passive_power(pob_path: str, build_xml: str, max_points: int = 4, config: str | None = None) -> dict:
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "power", str(max_points), config=config)


def passive_respec(pob_path: str, build_xml: str, max_points: int = 7, enemy: str = "map", dps_weight: float = 1,
                   ehp_weight: float = 1, allow_ehp_loss: bool = False, config: str | None = None) -> dict:
    """Value of every allocated passive, best targets per point and a connected respec.
    enemy "map" rates against normal enemies, "boss" against the build's own enemy settings."""
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "respec", str(max_points), enemy,
               str(dps_weight), str(ehp_weight), "1" if allow_ehp_loss else "0", timeout=600, config=config)


def passive_node(pob_path: str, build_xml: str, name: str, config: str | None = None) -> dict:
    return run(pob_path, "passives.lua", os.path.abspath(build_xml), "node", name, config=config)


def gem_options(pob_path: str, build_xml: str, skill: str = "", top: int = 6, max_tier: int = 0,
                extra_sockets: int = 0, config: str | None = None) -> dict:
    return run(pob_path, "gems.lua", os.path.abspath(build_xml), skill, str(top), str(max_tier or ""), "",
               str(extra_sockets or ""), timeout=600, config=config)


def supports_without_damage(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    """Supports of every damage skill that add no damage in PoB."""
    return run(pob_path, "gems.lua", os.path.abspath(build_xml), "", "0", "", "zero", timeout=600, config=config)


def mana_supports(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    """Supports that improve the main skill's mana balance when added to any skill (Spirit, leech, regeneration)."""
    return run(pob_path, "gems.lua", os.path.abspath(build_xml), "", "0", "", "mana", timeout=600, config=config)


def slot_needs(pob_path: str, build_xml: str, slot: str = "", config: str | None = None) -> dict:
    """Resistances, attributes, life and damage with each equipped slot (or one slot) left empty."""
    return run(pob_path, "slot_needs.lua", os.path.abspath(build_xml), slot, config=config)


def tree(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    return run(pob_path, "tree.lua", os.path.abspath(build_xml), config=config)


def compare_jewel(pob_path: str, build_xml: str, jewel_text: str, socket: str = "auto", max_points: int = 4,
                  config: str | None = None) -> dict:
    return _with_text_file(jewel_text, "poe2-jewel-", lambda p: run(
        pob_path, "jewels.lua", os.path.abspath(build_xml), p, socket, str(max_points), config=config))


def craft(pob_path: str, build_xml: str, mode: str, args: dict | None = None, config: str | None = None) -> dict:
    """Item crafting: mode "bases", "mods" (args: base, ilvl) or "evaluate" (args: base, ilvl, slot, mods, roll, rank)."""
    return _with_text_file(json.dumps(args or {}), "poe2-craft-", lambda p: run(
        pob_path, "craft.lua", os.path.abspath(build_xml), mode, p, config=config))


def appraise(pob_path: str, build_xml: str, item_text: str, slot: str = "auto", config: str | None = None) -> dict:
    """What a pasted item has (tiers, prefixes, suffixes, free slots) and what crafting could add."""
    return craft(pob_path, build_xml, "appraise", {"text": item_text, "slot": slot}, config=config)


def gem_level(pob_path: str, build_xml: str, skill: str = "", up_to: int = 0, config: str | None = None) -> dict:
    """Damage of a skill at other levels of its skill gem, with the character level each needs."""
    return run(pob_path, "gem_level.lua", os.path.abspath(build_xml), skill, str(up_to or ""), config=config)


def import_character(pob_path: str, build_xml: str, character_json: str, out_xml: str) -> dict:
    """PoB's own character import into a copy of the build (no quest overlay)."""
    return run(pob_path, "import.lua", os.path.abspath(build_xml), os.path.abspath(character_json),
               os.path.abspath(out_xml), timeout=300)


def stat_value(pob_path: str, build_xml: str, lines: list[str] | None = None, config: str | None = None) -> dict:
    """What each modifier line would add to the build (empty: a standard set of common stats)."""
    text = "\n".join(x.strip() for x in lines or [] if x.strip())
    return _with_text_file(text, "poe2-stats-", lambda p: run(
        pob_path, "stat_value.lua", os.path.abspath(build_xml), p, timeout=600, config=config))


def quests(pob_path: str, build_xml: str, config: str | None = None) -> dict:
    return run(pob_path, "quests.lua", os.path.abspath(build_xml), config=config)
