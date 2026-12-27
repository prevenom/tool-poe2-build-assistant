"""A ready link to the trade site from a trade filter. The player clicks it and searches in the browser; this tool never
calls the trade site itself, and shows no offers and no sellers.

The link carries the search as JSON (gzip, then Base64 for URLs), the same way Path of Building's "Buy Similar" does. The
names of the stats and their ids come from Path of Building's copy of the trade site's stat list.
"""
import base64
import gzip
import json
import math
import os
import re
from urllib.parse import quote_plus

SITE = "https://www.pathofexile.com/trade2/search/"
KEEP_SHARE = 0.6   # life and energy shield of the worn item: all of it would leave next to nothing to find
ROLL_SHARE = 0.7   # of the best roll, for the modifiers of which the new item needs some
MIN_GAIN = 2.0     # percent at the best roll; below that a modifier is not worth a place in the search
MOST = 6           # modifiers in that group
RARITY = "#% increased Rarity of Items found"
RARITY_MIN = 10
RESISTANCE_ROLL = 45  # best roll of a single resistance: more needs a second modifier
ENTRY = re.compile(r'\["id"\] = "((?:explicit|pseudo)\.[^"]+)",\s*\["text"\] = "((?:[^"\\]|\\.)*)"')
# Stats that exist twice on the trade site, and where the local version is meant. Used without Exiled Exchange 2's list
LOCAL = ((re.compile(r"armour|evasion|energy shield|block chance", re.I), "ARMOUR"),
         (re.compile(r"damage|attack speed|critical|accuracy|leech|dazes", re.I), "WEAPON"))
_ids: dict[str, dict[str, list[str]]] = {}


def _key(text: str) -> str:
    return text.replace("+", "").strip().lower()


def read_ids(lua: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for stat_id, text in ENTRY.findall(lua):
        out.setdefault(_key(text), []).append(stat_id)
    return out


def stat_ids(pob_path: str) -> dict[str, list[str]]:
    """{stat name: ids} from Path of Building's data; read again when that file has changed."""
    path = os.path.join(pob_path, "src", "Data", "TradeSiteStats.lua")
    key = f"{os.path.abspath(path)}|{os.path.getmtime(path)}"
    if key not in _ids:
        with open(path, encoding="utf-8") as f:
            ids = read_ids(f.read())
        _ids.clear()
        _ids[key] = ids
    return _ids[key]


def find_ids(ids: dict[str, list[str]], stat: str, category: str) -> list[str]:
    """The ids of a stat on this kind of item. A name can stand for more than one id; the item then has one of them."""
    key = _key(stat)
    if key.endswith(" (local)"):
        return ids.get(key) or []
    local = ids.get(key + " (local)")
    kind = "WEAPON" if category.startswith("weapon.") else "ARMOUR" if category.startswith("armour.") else None
    if local and any(rx.search(key) and k == kind for rx, k in LOCAL):
        return local
    found = ids.get(key) or []
    return [x for x in found if x.startswith("pseudo.")] or found


def query(f: dict, ids: dict[str, list[str]], rarity: bool = False) -> tuple[dict, dict]:
    """The search for one slot, and what it sets in words. f: a trade filter (tools.condense_trade_filter)."""
    category = f["trade_category"]
    must, one_of, shown, skipped, equipment = [], [], [], [], {}
    used = {"Prefix": 0, "Suffix": 0}
    seen = set()

    def add(stat: str, value: float, affix: str | None, places: int = 1) -> None:
        found = find_ids(ids, stat, category)
        if not found:
            skipped.append(stat)
            return
        if _key(stat) in seen:
            return
        seen.add(_key(stat))
        filters = [{"id": x, "value": {"min": value}} for x in found]
        if len(filters) == 1:
            must.extend(filters)
        else:
            one_of.append({"type": "count", "value": {"min": 1}, "filters": filters})
        if affix:
            used[affix] += places
        shown.append({"stat": stat, "min": value})

    for x in f["minimum_values"]:
        # What the worn item itself gives. A gap from before would rule out good items, or all of them where the slot
        # cannot have the stat (resistance on a dagger)
        value = x["min"] - x.get("missing_today", 0)
        if value <= 0:
            continue
        places = math.ceil(value / RESISTANCE_ROLL) if "Resistance" in x["stat"] else 1
        add(x["stat"], value, "Prefix" if "Spirit" in x["stat"] else "Suffix", places)
    for x in f["keep_from_worn_item"]:
        if x["stat"].startswith("Physical DPS"):
            equipment["pdps"] = {"min": math.floor(x["min"])}
            shown.append({"stat": x["stat"], "min": math.floor(x["min"])})
        elif "maximum Life" in x["stat"] or "Energy Shield" in x["stat"]:
            add(x["stat"], max(math.floor(x["min"] * KEEP_SHARE / 5) * 5, 1), "Prefix")
        else:
            add(x["stat"], x["min"], "Suffix" if "Leech" in x["stat"] else "Prefix")
    if rarity:  # exists as a prefix and as a suffix
        add(RARITY, RARITY_MIN, "Suffix" if used["Suffix"] < 3 else "Prefix")

    # An item has at most 3 prefixes and 3 suffixes: only modifiers that still fit can be asked for
    free = {k: max(3 - v, 0) for k, v in used.items()}

    def candidates(rows: list[dict]) -> list[dict]:
        out = []
        for x in sorted(rows, key=lambda r: -r["gain"]):
            if x["gain"] < MIN_GAIN or not free.get(x["affix"], 0) or _key(x["stat"]) in seen or len(out) >= MOST:
                continue
            if any(_key(x["stat"]).replace("to maximum", "total maximum") == s for s in seen):
                continue  # life or energy shield, already asked for as the total
            found = find_ids(ids, x["stat"], category)
            if found:
                out.append({"stat": x["stat"], "min": math.ceil(round(x["best"] * ROLL_SHARE, 2)), "affix": x["affix"], "ids": found})
            else:
                skipped.append(x["stat"])
        return out

    some, by, wanted = candidates(f.get("weighted_sum_damage") or []), "damage", 2
    if not some:
        some, by, wanted = candidates(f.get("weighted_sum_defence") or []), "defence", 1
    fits = sum(min(free[a], sum(x["affix"] == a for x in some)) for a in free)
    wanted = min(wanted, fits)
    stats = [{"type": "and", "filters": must}] if must else []
    stats += one_of
    if wanted:
        stats.append({"type": "count", "value": {"min": wanted},
                      "filters": [{"id": i, "value": {"min": x["min"]}} for x in some for i in x["ids"]]})
    r = f["requirements"]
    # A limit on an attribute seems to hide every item that does not require this attribute at all: rings and belts were
    # never found with one. So only the attributes the worn base requires are limited
    limits = {a: r[k] for a, k in (("str", "max_strength"), ("dex", "max_dexterity"), ("int", "max_intelligence"))
              if a in f.get("base_needs", [])}
    filters = {"type_filters": {"filters": {"category": {"option": category}}},
               "req_filters": {"filters": {"lvl": {"max": r["max_level"]}, **{a: {"max": v} for a, v in limits.items()}}}}
    if equipment:
        filters["equipment_filters"] = {"filters": equipment}
    text = {"free": sum(free.values()), "attribute_limits": limits, "minimum": shown, "not_in_link": list(dict.fromkeys(skipped)),
            **({"some_of": {"count": wanted, "by": by, "stats": [{"stat": x["stat"], "min": x["min"]} for x in some]}} if wanted else {})}
    # "available" is the site's "Instant Buyout and In Person"
    return {"status": {"option": "available"}, "stats": stats, "filters": filters}, text


def url(league: str, q: dict) -> str:
    packed = gzip.compress(json.dumps(q, separators=(",", ":")).encode("utf-8"), mtime=0)
    return SITE + quote_plus(league) + "/" + base64.urlsafe_b64encode(packed).decode("ascii")


def links(f: dict, pob_path: str, league: str | None) -> dict | None:
    """The link of a trade filter, and a second one that also asks for item rarity where the slot can have it."""
    if "error" in f or not f.get("trade_category"):
        return None
    # A solo self-found character cannot trade; its league without SSF is the one with the offers
    league = " ".join(w for w in (league or "").split() if w.upper() != "SSF")
    if not league:
        return {"no_league": True}
    ids = stat_ids(pob_path)
    out = {"league": league}
    for name, rarity in (("plain", False), ("rarity", True)):
        if rarity and not f.get("can_have_rarity"):
            continue
        q, text = query(f, ids, rarity)
        if rarity and out["plain"]["full"]:
            continue  # no room for it next to what the item must have
        text["full"] = text.pop("free") <= 0
        out[name] = {"url": url(league, q), **text}
    return out
