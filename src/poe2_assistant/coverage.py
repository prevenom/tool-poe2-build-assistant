"""Inventory: what does the installed Path of Building understand and calculate, and what not?

    python -m poe2_assistant.coverage <pob folder> <build.xml> [more builds ...]  > report.md

A line can fail in four ways: not understood at all, understood only in part (PoB then ignores the whole line),
understood without an effect, or stored under a name no calculation ever reads. The builds are only used to find
out which names the calculation reads; the more different they are, the better.
"""
import collections
import concurrent.futures
import glob
import os
import re
import sys

from . import pob

STATES = ("calculated", "in part (ignored)", "not understood", "no effect", "never read")
TOPICS = {"Impale": r"impal", "Stealth, Darkness, Shades, Ambush": r"stealth|darkness|\bshade|ambush", "Bleeding": r"bleed",
          "Poison": r"poison", "Traps and Hazards": r"\btraps?\b|hazard", "Critical hits": r"critical",
          "Evasion and Deflect": r"evasion|evade|deflect", "Armour and Break": r"armour", "Energy Shield": r"energy shield",
          "Mana": r"\bmana\b", "Leech and Recoup": r"leech|recoup", "Charms and flasks": r"charm|flask",
          "Cooldowns": r"cooldown", "Marks and Curses": r"\bmark|curse", "Minions and Companions": r"minion|companion"}


def _pattern(line: str) -> str:
    """The line without its numbers, so tiers of the same modifier count once."""
    return re.sub(r"\(?-?\d[\d.]*(?:-\d[\d.]*\))?", "#", line)


def classify(lines: list[dict], read: set) -> dict:
    """Distinct line -> state. "read" are the modifier names a calculation asks for."""
    out = {}
    for x in lines:
        names = [n.split(">")[-1] for n in x.get("n") or []]
        state = {"no": STATES[2], "part": STATES[1]}.get(x["p"]) or (
            STATES[3] if not names else STATES[0] if any(n in read for n in names) else STATES[4])
        out.setdefault(_pattern(x["l"]), state)
    return out


def collect(pob_path: str, builds: list[str]) -> dict:
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        lines = ex.submit(pob.run, pob_path, "coverage.lua", "lines")
        reads = [ex.submit(pob.run, pob_path, "coverage.lua", "reads", os.path.abspath(b)) for b in builds]
        read = set().union(*(r.result()["names"] for r in reads))
        data = lines.result()
    # Names written out in the calculation code count too: the builds cannot take every path through it
    for pattern in ("Modules/Calc*.lua", "Classes/Item.lua", "Classes/PassiveSpec.lua", "Classes/ModStore.lua"):
        for path in glob.glob(os.path.join(pob_path, "src", pattern)):
            with open(path, encoding="utf-8") as f:
                read |= set(re.findall(r'"([^"\n]+)"', f.read()))
    return {"states": classify(data["lines"], read), "pob": data.get("pob"), "tree": data.get("tree")}


def report(data: dict) -> str:
    out = ["# What Path of Building calculates", "", f"Path of Building {data['pob']}, passive tree {data['tree']}. Distinct modifier lines of "
           "the passive tree, item modifiers, runes and uniques; numbers do not count as a difference.", "",
           "| Topic | Lines | " + " | ".join(STATES) + " | Not counted |", "|---|" + "---:|" * (len(STATES) + 2)]
    for topic, pattern in {"All": "", **TOPICS}.items():
        c = collections.Counter(s for line, s in data["states"].items() if re.search(pattern, line, re.I))
        n = sum(c.values())
        if n:
            out.append(f"| {topic} | {n} | " + " | ".join(str(c[s]) for s in STATES) + f" | {100 * (n - c[STATES[0]]) / n:.0f} % |")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    print(report(collect(sys.argv[1], sys.argv[2:])))
