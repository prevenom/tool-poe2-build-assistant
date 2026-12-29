"""Knowledge base for game mechanics: checked entries, the game text itself, and what feeds what.

Entries (knowledge_data/<class>.json) are written in our own words, with formula, conditions, source and status.
The game text is read live from the installed Path of Building, so names and numbers are never from memory.
Every entry lists the texts it relies on ("anchors"). Their fingerprints are stored; if a text changes with a
patch, the entry is marked "recheck" until someone has read it again and accepted it:

    python -m poe2_assistant.knowledge check  <pob folder>      which entries need a second look
    python -m poe2_assistant.knowledge accept <pob folder> [id ...]   after checking them
"""
import hashlib
import json
import os
import re
import sys
import threading

from . import pob

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge_data")
CLASSES = {"Shadow": "shadow.json"}
MAX_POINTS = 25  # passives further from the class start are left out of the relations
_texts: dict = {}
_lock = threading.Lock()


def load(cls: str = "Shadow") -> dict:
    with open(os.path.join(DATA, CLASSES[cls]), encoding="utf-8") as f:
        return json.load(f)


def game_text(pob_path: str, cls: str = "Shadow") -> dict:
    """The class's game text from PoB's data (about 3 s, then kept until PoB is updated)."""
    try:
        with open(os.path.join(pob_path, ".version"), encoding="utf-8") as f:
            version = f.read().strip()
    except OSError:
        version = ""
    key = (os.path.abspath(pob_path), version, cls)
    with _lock:
        if key not in _texts:
            r = pob.run(pob_path, "knowledge.lua", cls)
            if "error" in r:
                raise ValueError(r["error"])
            _texts.clear()
            _texts[key] = r
        return _texts[key]


def _find(text: dict, anchor: str):
    kind, name = anchor.split(":", 1)
    if kind == "const":
        return text["constants"].get(name)
    if kind == "gem":
        # Same name twice (e.g. granted by an item and as a gem): all of them, in a fixed order
        hits = [[g.get("text"), g.get("cooldown"), g.get("spirit"), g.get("attackSpeed"),
                 [[p["name"], p.get("multiplier"), p.get("lines")] for p in g["parts"]]] for g in text["gems"] if g["name"] == name]
    else:
        hits = [x["lines"] for x in text[{"node": "nodes", "unique": "uniques", "base": "bases"}[kind]] if x["name"] == name]
    return sorted({json.dumps(h, sort_keys=True) for h in hits}) or None


def fingerprint(text: dict, anchor: str) -> str | None:
    found = _find(text, anchor)
    return None if found is None else hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest()[:12]


def changed_anchors(base: dict, text: dict) -> dict:
    """Entry id -> anchors whose game text is gone or differs from the one the entry was checked against."""
    out = {}
    for e in base["entries"]:
        bad = [a for a in e["anchors"] if fingerprint(text, a) != base["fingerprints"].get(a) or fingerprint(text, a) is None]
        if bad:
            out[e["id"]] = bad
    return out


# What a game text does with a resource. Read from the wording, so new gems and nodes are found by themselves.
RESOURCES = {
    "Darkness": (r"darkness", r"(regenerate \d+ darkness|gain \d+ darkness|grants \d+ darkness|grasp of darkness|to maximum darkness|engulf)",
                 r"(darkness (expended|consumed|spent)|spend \d+ darkness|consum\w+ darkness|gain damage from your darkness)"),
    "Stealth": (r"stealth", r"(entering stealth|grants you stealth|in stealth, leaving|(?<!when you )enter stealth)",
                r"(when ambushing|ambushing|from stealth|breaking stealth|leaving stealth|while in stealth|when you enter stealth)"),
    "Shades": (r"\bshades?\b", r"(creat\w+ a(n additional)? (short-lived )?shade|leav\w+ a shade|manifesting a shade|shade limit)",
               r"(shades you|per shade|nearest shade|sacrific|your shades|damage with shades|shades will)"),
    "Impale": (r"impal", r"((?<!additional )(?<!additional spectral )impales? on hit|impaling|impale \d+ times|inflict\w* .*impales|critical hits impale)",
               r"((?<!unable to )(?<!cannot )extract|per impale|impale on (them|target))"),
    "Poison": (r"poison", r"(inflict poison|poisons? enemies|always poison|necrotic poison|poison on hit|inflict poison)",
               r"(poisoned (target|enem)|per necrotic poison|poisons? (affecting|on the target)|lodged in a poisoned)"),
    "Bleeding": (r"bleed", r"(inflict(s|ing)? bleeding|chance to inflict bleeding)", r"(bleeding (target|enem)|consum\w+ bleeding)"),
    "Blind": (r"blind", r"(^blinds|chance to blind|are blinded|\bblinds? (enemies|targets|monsters|them)|are blinded|blinding enemies)", r"(blinded (enem|target)|while a blinded)"),
    "Immobilise": (r"immobilis|freez|electrocut|\bpin", r"(freeze|electrocute|\bpin\b|immobilisation buildup)", r"(immobilised|when you immobilise|immobilising|pinned|frozen)"),
    "Traps": (r"\btraps?\b|hazard", r"(throws? a trap|creates? hazards|hazardous)", r"(traps? triggered|per hazard|for each hazard|placed traps)"),
}


def _objects(text: dict):
    """(kind, name, lines, points or level, understood by PoB) of everything a Shadow can use."""
    for n in text["nodes"]:
        far = n.get("points")
        if n.get("ascendancy") or far is not None:
            where = n["ascendancy"] if n.get("ascendancy") else f"{far} points from the start"
            yield ("ascendancy" if n.get("ascendancy") else "passive"), n["name"], n["lines"], where, n.get("pob")
    for g in text["gems"]:
        w = g.get("weapons") or []
        if not g["support"] and w and "Dagger" not in w and "Claw" not in w:
            continue
        lines = [f"Tags: {g['tags']}" if g.get("tags") else "", g.get("text") or ""] + [x for p in g["parts"] for x in p["lines"]]
        yield ("support gem" if g["support"] else "skill"), g["name"], [x for x in lines if x], f"tier {g.get('tier') or 0}", None
    for u in text["uniques"]:
        yield "unique", u["name"], u["lines"], f"{u.get('type') or ''}, {u.get('base') or ''}", u.get("pob")
    for b in text["bases"]:
        yield "weapon base", b["name"], b["lines"], f"level {b.get('level') or 1}", None


def relations(text: dict, resource: str, limit: int = 14) -> dict:
    """What produces and what uses a resource, found in the game text."""
    about, gives, uses = (re.compile(x, re.I) for x in RESOURCES[resource])
    out = {"produces": [], "uses": []}
    for kind, name, lines, where, _ in _objects(text):
        if kind == "passive" and int(where.split()[0]) > MAX_POINTS:
            continue
        for key, rx in (("produces", gives), ("uses", uses)):
            hit = next((x for x in lines if about.search(x) and rx.search(x)), None)
            if hit:
                hit = " ".join(hit.split())
                m = rx.search(hit)  # long descriptions: the part around the match
                at = max(0, m.start() - 70) if m and len(hit) > 160 else 0
                entry = f"{name} ({kind}, {where}): {'...' if at else ''}{hit[at:at + 160]}"
                if entry not in out[key]:
                    out[key].append(entry)
    rank = {"ascendancy": 0, "skill": 1, "support gem": 2, "unique": 3, "weapon base": 4, "passive": 5}
    for key in out:
        out[key].sort(key=lambda x: min((v for k, v in rank.items() if f"({k}," in x), default=9))
        if len(out[key]) > limit:
            out[key] = out[key][:limit] + [f"... and {len(out[key]) - limit} more"]
    return out


def _words(s: str) -> set:
    return {w for w in re.findall(r"[\w'äöüß]+", s.lower()) if len(w) > 2}


def _named(needle: str, query: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(needle.lower().strip()) + r"(?!\w)", query) is not None


def names_in(text: dict, question: str, limit: int = 6) -> list[str]:
    """What the gems, passives, uniques and bases named in a question are, e.g. "Sorrowshroud = unique (Body Armour, Ascetic Garb)"."""
    q = " ".join(question.lower().replace("’", "'").split())
    small = {n["name"] for n in text["nodes"] if n.get("type") == "Normal"}  # "Damage", "Poison Duration": just words
    out = {}
    for kind, name, lines, where, _ in _objects(text):
        if len(name) > 3 and lines and _named(name, q) and not (kind == "passive" and name in small):
            out.setdefault(name.lower(), f"{name} = {kind} ({where})")
    # "Trap" inside "Cluster Trap" names nothing of its own
    return [v for n, v in out.items() if not any(n != m and _named(n, m) for m in out)][:limit]


def lookup(base: dict, text: dict, query: str, limit: int = 3) -> dict:
    """The entries that answer a question, plus the game text of everything named in it."""
    q = " ".join(query.lower().replace("’", "'").split())
    words = _words(q)
    changed = changed_anchors(base, text)
    scored = []
    for e in base["entries"]:
        score = 12 if _named(e["title"], q) else 0
        score += sum(6 for a in e["aliases"] if _named(a, q))
        # A gem, passive or item the entry relies on or writes about
        score += sum(5 for x in e["anchors"] if not x.startswith("const:") and _named(x.split(":", 1)[1], q))
        score += 2 * len(words & _words(e["title"] + " " + " ".join(e["aliases"])))
        score += 0.3 * len(words & _words(" ".join([e["effect"], e["formula"], *e["fed_by"], *e["feeds"], *e["conflicts"]])))
        scored.append((score, e))
    scored.sort(key=lambda x: -x[0])
    best = [e for s, e in scored[:limit] if s >= 2]
    entries = []
    for e in best:
        x = {k: v for k, v in e.items() if k not in ("id", "aliases", "anchors", "pob", "pob_note") and v}
        x["path_of_building"] = {"yes": "calculates it", "part": "calculates only part of it", "no": "does NOT calculate it"}[e["pob"]] \
            + (". " + e["pob_note"] if e["pob_note"] else "")
        if e["id"] in changed:
            x["status"] = "RECHECK: the game text behind this entry has changed: " + ", ".join(changed[e["id"]])
        entries.append(x)
    texts, seen = [], set()
    for kind, name, lines, where, understood in _objects(text):
        if len(name) > 3 and _named(name, q) and lines and (kind, name, tuple(lines)) not in seen:
            seen.add((kind, name, tuple(lines)))
            t = {"name": name, "kind": kind, "where": where, "game_text": [" ".join(x.split()) for x in lines][:12]}
            if understood and any(p != "yes" for p in understood):
                t["lines_pob_ignores"] = [" ".join(x.split()) for x, p in zip(lines, understood) if p != "yes"]
            texts.append(t)
    out = {"entries": entries, "game_texts": texts[:6], "class": text["class"], "game_data": f"Path of Building {text.get('pob')}, tree {text.get('tree')}"}
    linked = [r for r in RESOURCES if _named(r, q) or _named(r.rstrip("s"), q)
              or any(e["title"].split()[0].rstrip("s") == r.rstrip("s") for e in best[:1])]
    if linked:
        out["relations"] = {r: relations(text, r) for r in linked[:2]}
    if not entries and not texts:
        out = {"found": False, "note": "The knowledge base has nothing on this. Say so; do not answer from memory.",
               "topics": [e["title"] for e in base["entries"]]}
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("check", "accept"):
        print(__doc__)
        return 2
    bad = 0
    for cls in CLASSES:
        base, text = load(cls), game_text(argv[1], cls)
        changed = changed_anchors(base, text)
        if argv[0] == "check":
            for i, anchors in changed.items():
                print(f"{cls}/{i}: {', '.join(anchors)}")
            print(f"{cls}: {len(changed)} of {len(base['entries'])} entries need a recheck")
            bad += len(changed)
            continue
        for e in base["entries"]:
            if len(argv) == 2 or e["id"] in argv[2:]:
                for a in e["anchors"]:
                    f = fingerprint(text, a)
                    if f is None:
                        print(f"{cls}/{e['id']}: '{a}' is not in the game data; correct the entry")
                        bad += 1
                    else:
                        base["fingerprints"][a] = f
        base["fingerprints"] = dict(sorted(base["fingerprints"].items()))
        with open(os.path.join(DATA, CLASSES[cls]), "w", encoding="utf-8", newline="\n") as f:
            json.dump(base, f, ensure_ascii=False, indent=1)
            f.write("\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
