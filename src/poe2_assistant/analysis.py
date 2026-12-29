"""Build analysis for the Shadow: what does a build live on, what contradicts itself, what holds it back, what is wasted?

The input is what analyse.lua reads from the build (every line, and what changes in PoB without it) and the game text
from knowledge.lua. Every rule names the entry of the knowledge base it rests on ("basis"); nothing here comes from a
language model. Numbers are PoB's, except the ones under "estimate", which are own estimates (estimates.py).
"""
import re

from . import estimates

CLASSES = ("Shadow",)

# What a line is about: (pattern, name). A line PoB ignores is only worth something if the build uses that mechanic
MECHANICS = (("ambush", r"ambush"), ("darkness", r"darkness"), ("shades", r"\bshades?\b"), ("impale", r"impale"), ("poison", r"poison|necrotic"),
             ("bleeding", r"bleed"), ("traps", r"\btraps?\b|hazard|detonator"), ("stealth", r"stealth"), ("blind", r"\bblind"),
             ("immobilise", r"immobilis"), ("empowered", r"\bempowered (attack|slam|skill)"), ("marks", r"\bmarks?\b"))
CONDITION = re.compile(r"\b(while|when|if|against|recently|on kill|killed|per )\b", re.I)
ALWAYS_ON = re.compile(r"on Full Life|haven't|High Alert|not been Hit", re.I)  # states a player often is not in
OFFENCE = re.compile(r"damage|cast speed|attack speed|critical|accuracy|penetrat|spell|projectile|magnitude|minion|level of all", re.I)
NOT_WASTE = re.compile(r"^bonded:|taken|threshold|requirements|recoup|leech|grants skill|deflect|rarity|slowing", re.I)

# Texts worth adding to an engine: (anchor kind, name)
BOOSTERS = {
    "blades": (("gem", "Excision"), ("base", "Cinquedea"), ("node", "Lasting Anguish"), ("node", "Shuriken "), ("node", "Vivisection"), ("node", "Torturer's Thrill")),
    "darkness": (("node", "Dark Fortune"), ("base", "Spectral Kris"), ("node", "From the Shadows"), ("node", "Distracted Target"), ("node", "A Debt to Darkness"),
                 ("node", "Silent Steps"), ("gem", "Conceal"), ("gem", "Grim Bargain")),
    "shades": (("node", "Deceptive Coin"), ("node", "Dissimulation")),
    "poison": (("node", "Lethal Venom"), ("node", "Low Tolerance"), ("node", "Crippling Toxins"), ("node", "Leeching Toxins")),
    "traps": (("node", "Expert Planning"), ("node", "Engineering Enigma"), ("node", "Devastating Devices")),
}
TITLES = {"blades": "Impale and blades", "darkness": "Darkness and Ambush", "shades": "Shade copies", "poison": "Necrotic Poison", "traps": "Traps"}
ASCENDANCY = {"blades": "Infiltrator", "traps": "Infiltrator", "darkness": "Assassin", "poison": "Assassin"}


def _sum(lines: list[dict], pattern: str) -> float:
    return sum(float(m.group(1)) for x in lines for m in re.finditer(pattern, x["text"], re.I))


class Facts:
    """The build in the terms the rules use."""

    def __init__(self, build: dict, text: dict):
        self.build, self.text = build, text
        gems: dict = {}
        for g in text["gems"]:
            gems.setdefault((g["name"], bool(g["support"])), g)
        self.skills = []
        for group in build["skills"]:
            on = [g for g in group["gems"] if g.get("enabled", True)]
            supports = [g["name"] for g in on if g["support"]]
            for g in on:
                if not g["support"]:
                    self.skills.append(self._skill(g["name"], supports, gems.get((g["name"], False)) or {}))
        # Every line with where it is from. Flasks and charms only count while they are used, so they are left out
        self.lines = []
        for item in build["items"]:
            if item["type"] not in ("Flask", "Charm"):
                self.lines += [{**x, "source": f"{item['name']} ({item['slot']})", "from": "item"} for x in item["lines"]]
        for n in build["passives"]:
            self.lines += [{**x, "source": n["name"].strip(), "from": "passive"} for x in n["lines"]]
        self.nodes = {n["name"].strip() for n in build["passives"]}
        self.items = {i["slot"]: i for i in build["items"]}
        self.uniques = {i["name"].split(",")[0].strip() for i in build["items"] if i["rarity"] in ("UNIQUE", "RELIC")}
        self.weapons = build["weapons"]
        self.dual = len(self.weapons) == 2
        self.names = {s["name"] for s in self.skills}
        c = text["constants"]
        self.max_darkness = c["BaseMaximumDarkness"] + _sum(self.lines, r"^\+(\d+) to Maximum Darkness")
        self.darkness_regen = _sum(self.lines, r"Regenerate (\d+) Darkness per second") + (3 if "Grim Bargain" in self.names else 0)
        self.darkness_effect = _sum(self.lines, r"consuming (\d+)% increased amount of Darkness") + (22 if "Grim Bargain" in self.names else 0)
        self.shade_limit = c.get("BaseMaximumNumberOfShadesLimit", 0) + _sum(self.lines, r"\+(\d+) to Shade Limit")
        self.used = self._mechanics()

    def _skill(self, name: str, supports: list[str], gem: dict) -> dict:
        lines = [x for p in gem.get("parts") or [] for x in p.get("lines") or []]
        tags, desc = gem.get("tags") or "", gem.get("text") or ""
        attack = "Dagger" in (gem.get("weapons") or []) or name == "Dagger Stab"
        damage = any(p.get("multiplier") for p in gem.get("parts") or [])
        own = any(re.search(r"^Impales? (\d+ times )?on Hit|but Impales targets", x) for x in lines)
        return {"name": name, "supports": supports, "gem": gem, "melee": "Melee" in tags, "projectile": "Projectile" in tags, "trap": "Trap" in tags,
                "attack": attack and damage, "cooldown": gem.get("cooldown"), "impales": own or ("Impale" in supports and attack), "impales_itself": own,
                "stealth": bool(re.search(r"enter(ing)? stealth|grants you stealth|in stealth, leaving", desc, re.I)),
                "shade": bool(re.search(r"creat\w+ a(n additional)? (short-lived )?shade|leav\w+ a shade|manifesting a shade", desc, re.I)),
                "engulfs": bool(re.search(r"triggering grasp of darkness|engulf them", desc, re.I))}

    @property
    def appliers(self) -> list[dict]:
        return [s for s in self.skills if s["impales"]]

    @property
    def extractors(self) -> list[dict]:
        """Skills used all the time whose Hits can pull Impales out. The weapon's basic Dagger Stab is not counted."""
        return [s for s in self.skills if s["attack"] and not s["impales"] and not s["cooldown"] and not s["trap"] and not s["stealth"] and s["name"] != "Dagger Stab"
                and "Persistent" not in (s["gem"].get("tags") or "")]

    @property
    def stealth(self) -> list[str]:
        return [s["name"] for s in self.skills if s["stealth"]] + (["Into the Shadows"] if "Into the Shadows" in self.nodes else [])

    @property
    def ambushers(self) -> list[dict]:
        return [s for s in self.skills if s["attack"] and not s["trap"] and s["name"] not in ("Dagger Stab", "Blade Vortex") and not s["stealth"]]

    @property
    def always_ambush(self) -> list[str]:
        return [s["name"] for s in self.skills if "Dark Torture" in s["supports"]] + (["Eclipse"] if "Eclipse" in self.names else [])

    @property
    def poisoners(self) -> list[str]:
        out = [s["name"] for s in self.skills if any("Hits inflict Poison" in x for p in s["gem"].get("parts") or [] for x in p.get("lines") or [])
               or any(re.match(r"Poison I+$", x) for x in s["supports"])]
        return out + [x["source"] for x in self.lines if re.search(r"(chance to Poison|Hits inflict Poison|always Poison)", x["text"]) and "Companion" not in x["text"]]

    @property
    def empowerers(self) -> list[str]:
        """What Empowers attacks here (entry "empowered"). Skills that Empower only Spells do not count."""
        found = [s["name"] for s in self.skills if re.search(r"\bempower(s|ing)\b[^.]*\b(attacks?|slams?|projectile skill)\b", s["gem"].get("text") or "", re.I)]
        found += [g for s in self.skills for g in s["supports"] if re.search(r"\bboosted\b", next(
            (x.get("text") or "" for x in self.text["gems"] if x["support"] and x["name"] == g), ""), re.I)]
        return found + [x["source"] for x in self.lines if "count as Empowered" in x["text"]]

    @property
    def bleeders(self) -> list[dict]:
        return [x for x in self.lines if re.search(r"inflict Bleeding|cause Bleeding", x["text"])]

    def extra_extractions(self, skill: dict | None = None) -> float:
        """Additional Impales per extracting Hit; two daggers alternate, so a base line counts for its own share."""
        flat = sum(1 for w in self.weapons for x in self.items[w["slot"]]["lines"] if "Extracts an additional Impale" in x["text"])
        chance = _sum(self.lines, r"(\d+)% (?:Surpassing )?chance to extract an additional Impale") / 100
        return flat / max(len(self.weapons), 1) + chance + (1 if skill and "Excision" in skill["supports"] else 0)

    def attribute(self, name: str) -> float:
        return (self.build["stats"] or {}).get(name) or 0

    def _mechanics(self) -> set:
        used = set()
        if self.stealth:
            used.add("stealth")
        if (self.stealth or self.always_ambush) and self.ambushers or (self.stealth and "Detonate" in self.names):
            used |= {"ambush", "darkness"}
        if any(s["shade"] for s in self.skills) or "Into the Shadows" in self.nodes or "Perfect Crime" in self.nodes:
            used.add("shades")
        if self.appliers:
            used.add("impale")
        if self.poisoners:
            used.add("poison")
        if self.bleeders:
            used.add("bleeding")
        if any(s["trap"] for s in self.skills):
            used.add("traps")
        if any(re.search(r"\bblind", s["gem"].get("text") or "", re.I) for s in self.skills) or any(s["engulfs"] for s in self.skills):
            used.add("blind")
        if any(re.search("immobilis|freez|electrocut|pin", s["gem"].get("text") or "", re.I) for s in self.skills):
            used.add("immobilise")
        if any("Mark" in (s["gem"].get("tags") or "") for s in self.skills):
            used.add("marks")
        if self.empowerers:
            used.add("empowered")
        return used


def _join(names) -> str:
    return ", ".join(dict.fromkeys(names))


def engines(f: Facts) -> list[dict]:
    """The five ways a Shadow deals damage (entry "engines"): what of each the build has and lacks."""
    vortex = next((s for s in f.skills if s["name"] == "Blade Vortex"), None)
    extractor = vortex or next(iter(f.extractors), None)
    supply = f.darkness_regen > 0 or any("Conceal" in s["supports"] for s in f.skills) or (any(s["engulfs"] for s in f.skills) and f.appliers)
    necrotic = [n for n in ("Lethal Venom",) if n in f.nodes] + [n for n in ("Viper's Bite",) if n in f.names]
    melee = [s["name"] for s in f.ambushers if s["melee"]]
    need = {
        "blades": [("a skill that applies Impales", _join(s["name"] for s in f.appliers)),
                   ("a second skill that extracts them", extractor["name"] if extractor and f.appliers else ""),
                   ("Blade Vortex, which turns the extracted Impales into blades", "Blade Vortex" if vortex else ""),
                   ("extra Impale extraction", f"+{f.extra_extractions(extractor):.2g} per Hit" if extractor and f.extra_extractions(extractor) else "")],
        "darkness": [("a way into Stealth, or attacks that count as from Stealth", _join(f.always_ambush + f.stealth)),
                     ("an attack that Ambushes", _join([s["name"] for s in f.ambushers] + (["Detonate (Traps)"] if "Detonate" in f.names else []))),
                     ("a steady source of Darkness", (f"{f.darkness_regen:g} per second" if f.darkness_regen else "Impales on Engulfed targets or Conceal") if supply else ""),
                     ("a fast refill: Impales on an Engulfed target", _join([s["name"] for s in f.skills if s["engulfs"]] + [s["name"] for s in f.appliers])
                      if any(s["engulfs"] for s in f.skills) and f.appliers else "")],
        "shades": [("a skill that makes Shades", _join(s["name"] for s in f.skills if s["shade"])),
                   ("an Ambushing melee attack to copy", _join(melee) if f.stealth or f.always_ambush else ""),
                   ("a higher Shade limit", f"{f.shade_limit:g}" if f.shade_limit > f.text["constants"].get("BaseMaximumNumberOfShadesLimit", 0) else "")],
        "poison": [("a skill that Poisons", _join(f.poisoners)), ("something that makes it Necrotic", _join(necrotic) if f.poisoners else ""),
                   ("Poison magnitude", f"{_poison_magnitude(f):g} % increased" if _poison_magnitude(f) else "")],
        "traps": [("a Trap skill", _join(s["name"] for s in f.skills if s["trap"])), ("Stealth, so the Traps Ambush together", _join(f.stealth)),
                  ("Detonate", "Detonate" if "Detonate" in f.names else ""),
                  ("more Trap uses", _join(n for n in ("Expert Planning", "Engineering Enigma") if n in f.nodes))],
    }
    out = []
    for key, parts in need.items():
        have = [f"{what}: {found}" for what, found in parts if found]
        if not parts[0][1]:
            continue  # without its first part the engine is not there at all
        words = {"blades": "impale", "darkness": "ambush|darkness|stealth", "shades": r"\bshades?\b", "poison": "poison|necrotic", "traps": r"\btraps?\b"}[key]
        invested = list(dict.fromkeys(x["source"] for x in f.lines if re.search(words, x["text"], re.I)))
        out.append({"engine": key, "title": TITLES[key], "has": have, "lacks": [w for w, found in parts if not found],
                    "invested_in": invested, "score": round(6 * len(have) / len(parts) + min(len(invested), 8) / 2, 1)})
    out.sort(key=lambda e: -e["score"])
    return out


def _poison_magnitude(f: Facts) -> float:
    return _sum([x for x in f.lines if not CONDITION.search(x["text"]) or "you inflict" in x["text"].lower() and " on targets" not in x["text"]],
                r"(\d+)% increased (?:Magnitude of Poison|Poison Magnitude)")


def _estimate(key: str, f: Facts) -> list[dict]:
    """Own estimates with the values of this build."""
    t, out = f.text, []
    rate = sum(w["attackRate"] for w in f.weapons) / len(f.weapons) if f.weapons else 1.75
    try:
        if key == "blades" and f.appliers:
            name = next((s["name"] for s in f.appliers if s["impales_itself"] and not s["trap"]), None)
            args = {"applying_skill": name, "dual_wield": f.dual, "impale_magnitude_increased": _sum(
                        [x for x in f.lines if not CONDITION.search(x["text"])], r"(\d+)% increased Impale (?:Magnitude|Effect)"),
                    "additional_maximum_impales": _sum(f.lines, r"\+(\d+) Maximum Impales")}
            vortex = next((s for s in f.skills if s["name"] == "Blade Vortex"), None)
            if name and vortex:
                speed = next((d["speed"] for d in f.build["damage"] if d["skill"] == "Blade Vortex"), 0)
                aps = speed / (2 * (1.3 if f.dual else 1)) if speed else rate
                out.append(estimates.estimate(t, "blade_vortex", {**args, "attacks_per_second": aps, "additional_extractions": f.extra_extractions(vortex)}))
            elif name and f.extractors:
                out.append(estimates.estimate(t, "impale", {**args, "additional_extractions": f.extra_extractions(f.extractors[0])}))
        if key == "darkness":
            args = {"darkness": f.max_darkness, "darkness_effect_increased": f.darkness_effect}
            out.append(estimates.estimate(t, "ambush", args))
            out[-1]["for"] = "a full Ambush, without Shades"
            if f.shade_limit and "shades" in f.used and any(s["melee"] for s in f.ambushers):
                out.append({**estimates.estimate(t, "ambush", {**args, "shades": f.shade_limit}), "for": f"a full Ambushing melee attack with all {f.shade_limit:g} Shades in reach"})
            if any("Dark Torture" in s["supports"] for s in f.skills):
                out.append({**estimates.estimate(t, "ambush", {**args, "darkness": 30, "dark_torture": True}), "for": "one attack with Dark Torture"})
        if key == "poison" and "Viper Strike" in f.names:
            hit = next(p["multiplier"] for p in next(s for s in f.skills if s["name"] == "Viper Strike")["gem"]["parts"] if p.get("multiplier"))
            out.append(estimates.estimate(t, "poison", {
                "hit": hit * (0.7 if f.dual else 1), "magnitude_more": 120, "magnitude_increased": _poison_magnitude(f), "lethal_venom": "Lethal Venom" in f.nodes,
                "duration_increased": _sum(f.lines, r"(\d+)% increased Poison Duration") - _sum(f.lines, r"(\d+)% reduced Poison Duration")}))
    except (ValueError, KeyError, StopIteration):
        pass  # no estimate for this combination
    return out


def contradictions(f: Facts) -> list[dict]:
    """Parts of the build that cancel or ignore each other."""
    out = []

    def add(basis: str, what: str, why: str, fix: str, key: str = ""):
        # key: the word an answer must contain if it mentions this one (see missing_from); by default the name it starts with
        key = key or re.match(r"[\w']+( [A-Z][\w']*)*", what).group(0)
        out.append({"what": what, "why": why, "fix": fix, "basis": basis, "key": key})

    supports = {s["name"]: s["supports"] for s in f.skills}
    vortex = "Blade Vortex" in f.names
    if f.appliers and not f.extractors and not all(s["trap"] for s in f.appliers):
        add("impale", f"{_join(s['name'] for s in f.appliers)} put Impales on the target, but no other skill extracts them",
            "Hits that can Impale cannot extract, so the stored damage is never dealt",
            "add a skill without Impale that you use all the time, best Blade Vortex", "extract")
    if vortex and not [s for s in f.appliers if s["name"] != "Blade Vortex"]:
        add("blade_vortex", "Blade Vortex has nothing to extract", "it makes blades out of Impales, and no skill in the build applies any",
            "add Whirling Blades or Ethereal Knives")
    for s in f.skills:
        if "Impale" in s["supports"] and s["impales_itself"]:
            add("impale", f"Impale support on {s['name']}", "the skill Impales by itself", "use the socket for another support", "Impale support")
        elif "Impale" in s["supports"] and s["name"] == "Blade Vortex":
            add("blade_vortex", "Impale support on Blade Vortex", "with it the skill can no longer extract, so it makes no blades", "remove the support", "Impale support")
        if "Excision" in s["supports"] and s["impales"]:
            add("extraction", f"Excision on {s['name']}", "the skill Impales, so it cannot extract, and Excision only adds to extraction",
                "move Excision to the skill that extracts")
        if "Dark Torture" in s["supports"]:
            if not s["melee"]:
                add("dark_torture", f"Dark Torture on {s['name']}", "it only works with melee attacks", "put it on a melee attack")
            speed = next((d["speed"] for d in f.build["damage"] if d["skill"] == s["name"]), 0)
            fast = any(x["engulfs"] for x in f.skills) and f.appliers
            if not fast and speed and f.darkness_regen < speed * 30:
                add("dark_torture", f"Dark Torture on {s['name']} without a fast source of Darkness",
                    f"every attack costs 30 Darkness, {speed:g} attacks per second; the build regenerates {f.darkness_regen:g} per second",
                    "Engulf the target (Blade of Night) and Impale it with many knives (Whirling Blades), or remove the support")
            if "Eclipse" in f.names:
                add("eclipse", "Dark Torture and Eclipse", "during Eclipse every attack already counts as from Stealth", "choose one of the two")
        if "Chain Reaction" in s["supports"]:
            add("traps", f"Chain Reaction on {s['name']}", "25 % less damage, and the bonus per earlier Trap only makes up for it at about 7 Traps, the default limit",
                "replace it, unless you always place more than 7 Traps")
    if "Lethal Venom" in f.nodes:
        extra = [x["source"] for x in f.lines if re.search(r"\+\d+ of your Poisons", x["text"]) and "Building Toxins" not in x["source"]]
        if extra:
            add("lethal_venom", f"{_join(extra)} with Lethal Venom", "Lethal Venom forbids a second normal Poison, so '+1 Poison' does nothing and only the drawback stays",
                "take the points out")
        longer = [x["source"] for x in f.lines if re.search(r"increased (Poison Duration|Duration of Poisons|Duration of Damaging Ailments)", x["text"], re.I)]
        if longer:
            add("lethal_venom", f"Longer Poison ({_join(longer)}) with Lethal Venom", "the chance for a Necrotic Poison comes when the normal one runs out: longer means fewer",
                "prefer Poison magnitude, or shorter duration", longer[0])
        turn = [n for n in ("Viper's Bite",) if n in f.names]
        if turn:
            add("lethal_venom", f"{_join(turn)} with Lethal Venom", "it turns the normal Poison into a Necrotic one before it runs out, so Lethal Venom does not roll",
                "choose one of the two ways")
        if not f.poisoners:
            add("lethal_venom", "Lethal Venom without Poison", "nothing in the build Poisons", "add Viper Strike, or choose another ascendancy passive")
    if "Crimson Assault" in f.nodes and f.bleeders and all("Ambushing" in x["text"] for x in f.bleeders):
        add("crimson_assault", "Crimson Assault with Bleeding only from Ambushes", "the Bleeding lasts 1 second instead of 8, but an Ambush comes only every few seconds",
            "take the point out, or get Bleeding on every Hit")
    if "Sorrowshroud" in f.uniques and "Helmet" in f.items:
        add("uniques", "Sorrowshroud with a helmet", "Shades are only immune with an empty helmet slot", "leave the slot empty, or treat the Shades as mortal")
    bane = f.uniques & {"Belmund's Bane", "Dreadfist"}
    if bane and vortex:
        add("uniques", f"{_join(bane)} with Blade Vortex", "Hits that can Impale cannot extract", "use it only for the skill that applies Impales")
    main = {e["engine"] for e in engines(f) if len(e["has"]) >= 2}
    elemental = []
    for w in f.weapons:
        total = sum(w["average"].values()) or 1
        other = total - w["average"].get("Physical", 0) - (w["average"].get("Chaos", 0) if main == {"poison"} else 0)
        if other / total > 0.25 and (main & {"blades", "poison"} or f.bleeders):
            elemental.append(f"{w['base']} in {w['slot']} ({100 * other / total:.0f} %)")
    if elemental:
        add("dagger_mods", f"Much of the weapon damage is not physical: {_join(elemental)}",
            "Impale, Poison and Bleeding only take physical damage from the Hit (Poison also chaos)", "look for physical damage on the weapon", "physical")
    if "Jagged Edge" in f.names:
        fighters = [s for s in f.ambushers if s["melee"] and not s["cooldown"]]
        if not f.appliers or not f.extractors:
            add("jagged_edge", "Jagged Edge without extracted Impales", "its shards come from extracting Impales; it reserves 30 Spirit for nothing", "remove it, or add Impale and a second skill")
        elif not fighters:
            add("jagged_edge", "Jagged Edge without a melee attack", "the shards only add damage to melee Hits", "remove it, or attack in melee")
    if f.attribute("SpiritUnreserved") < 0:
        add("grim_bargain", f"{-f.attribute('SpiritUnreserved'):g} Spirit too little", "not all persistent skills can be active at the same time", "drop one of them or get more Spirit", "Spirit")
    if "shades" in f.used and f.stealth and f.ambushers and not any(s["melee"] for s in f.ambushers):
        add("shades", "Shades without a melee attack", "Shades only copy Ambushing melee attacks, and yours are projectiles", "Ambush with a melee skill")
    if "Mind Over Matter" in f.nodes and _mana(f)["short_per_second"] > 0:
        add("mana_before_life", "Mind Over Matter with a mana shortage", "the extra pool is only as large as the mana left when you are Hit, and your attacks empty it",
            "solve the mana cost first")
    if "Iron Reflexes" in f.nodes and any("Deflection" in x["text"] for x in f.lines):
        add("deflect", "Iron Reflexes with Deflection from Evasion", "it turns Evasion into Armour, so there is no Evasion to gain Deflection from", "choose one of the two")
    return out


def missing_from(answer: str, result: dict) -> list[dict]:
    """The contradictions an answer leaves out although it lists others. Small models shorten long lists."""
    low = answer.lower()
    clashes = result.get("contradictions") or []
    missing = [x for x in clashes if x["key"].lower() not in low]
    named = len(clashes) - len(missing)
    return missing if named >= 2 and named >= 0.4 * len(clashes) else []  # only a few of them: the answer is about something else


def _mana(f: Facts) -> dict:
    cost, regen, leech = f.attribute("ManaPerSecondCost"), f.attribute("ManaRegenRecovery"), f.attribute("ManaLeechGainRate")
    short = cost - regen - leech
    return {"cost": cost, "regen": regen, "leech": leech, "short_per_second": round(short, 1),
            "seconds": round(f.attribute("Mana") / short, 1) if short > 0 else None}


def bottlenecks(f: Facts, main: str | None) -> list[dict]:
    out = []
    m = _mana(f)
    if m["seconds"] and m["seconds"] < 30:
        out.append({"what": "Mana", "why": f"the main skill costs {m['cost']:g} per second; regeneration {m['regen']:g} and leech {m['leech']:g} leave {m['short_per_second']:g} missing: "
                    f"empty after {m['seconds']:g} s of attacking", "basis": "mana_before_life"})
    if main in ("darkness", "shades") or (main == "blades" and "darkness" in f.used):
        recovery = 1 + _sum([x for x in f.lines if not CONDITION.search(x["text"])], r"(\d+)% increased Cooldown Recovery Rate") / 100
        ways = {s["name"]: s["cooldown"] / recovery for s in f.skills if s["stealth"] and s["cooldown"]}
        if ways and not any("Dark Torture" in s["supports"] for s in f.skills):
            name, seconds = min(ways.items(), key=lambda x: x[1])
            out.append({"what": "Ambushes are rare", "why": f"the fastest way into Stealth is {name}, about every {seconds:.0f} s with the passives' and items' cooldown recovery (supports "
                        "not counted): Ambush bonuses work on one attack in that time" + (", except during Eclipse" if "Eclipse" in f.names else ""), "basis": "cooldowns"})
        fast = any(s["engulfs"] for s in f.skills) and f.appliers
        if f.darkness_regen and not fast:
            out.append({"what": "Darkness refills slowly", "why": f"{f.max_darkness:g} Darkness at {f.darkness_regen:g} per second take {f.max_darkness / f.darkness_regen:.0f} s; "
                        "nothing in the build Impales Engulfed targets", "basis": "darkness"})
    if main == "blades":
        extractor = next((s for s in f.skills if s["name"] == "Blade Vortex"), None) or next(iter(f.extractors), None)
        if extractor and f.extra_extractions(extractor) < 1:
            out.append({"what": "Impale extraction", "why": f"only +{f.extra_extractions(extractor):.2g} additional Impales per Hit; each further one adds 100 % of the blade damage",
                        "basis": "extraction"})
    s = f.build["stats"]
    low = [f"{k} {s.get(k + 'Resist'):g} % ({s['Missing' + k + 'Resist']:g} missing)" for k in ("Fire", "Cold", "Lightning", "Chaos") if (s.get(f"Missing{k}Resist") or 0) > 0]
    if low:
        out.append({"what": "Resistances below the maximum", "why": ", ".join(low), "basis": "defence"})
    hits = {k: s[k + "MaximumHitTaken"] for k in ("Physical", "Fire", "Cold", "Lightning", "Chaos") if s.get(k + "MaximumHitTaken")}
    if hits:
        weakest = min(hits, key=hits.get)
        others = sorted(hits.values())[len(hits) // 2]
        if hits[weakest] < 0.6 * others:
            out.append({"what": f"{weakest} hits", "why": f"the largest survivable {weakest.lower()} hit is {hits[weakest]:g}, against {others:g} for the middle of the damage types"
                        + ("; evading and Deflecting do not change what a single full Hit does" if weakest == "Physical" else ""),
                        "basis": "defence"})
    return out


def wasted(f: Facts) -> dict:
    """Lines and passives that do nothing, cost something, or feed a mechanic the build does not use."""
    nothing, situational, unused, ignored, harmful, assumed = [], [], [], [], [], []

    def topics(text: str) -> list[str]:
        return [m for m, p in MECHANICS if re.search(p, text, re.I)]

    def effect(w: dict | None) -> bool:
        return bool(w) and bool(w.get("dps") or w.get("otherDps") or w.get("ehp") or w.get("stats") or w.get("anything"))

    def judge(where: str, text: str, pob: str, w: dict | None):
        about = topics(text)
        if w and w.get("dps", 0) > 0 and ALWAYS_ON.search(text):
            assumed.append(f"{where}: {w['dps']:g} % of the damage hangs on '{' '.join(text.split())}'")
        entry = f"{' '.join(text.split())} [{where}]"
        if "empowered" in about and "empowered" not in f.used:
            about = ["empowered"]  # whatever else the line gives, it only works on an Empowered attack
        if about and not set(about) & f.used:
            unused.append(f"{entry}: needs {_join(about)}")
        elif pob != "yes":
            if about:
                ignored.append(entry)
        elif w and not effect(w) and OFFENCE.search(text) and not NOT_WASTE.search(text) and not about:
            (situational if CONDITION.search(text) else nothing).append(entry)
    for x in f.lines:
        if x["from"] == "item" and x["kind"] != "rune":
            judge(x["source"], x["text"], x["pob"], x.get("without"))
    for n in f.build["passives"]:
        w = n.get("without")
        name = n["name"].strip()
        if w and (w.get("dps") or 0) < -0.5 and (w.get("ehp") or 0) <= 0:
            harmful.append(f"{name}: {-w['dps']:g} % MORE damage without it ({'; '.join(x['text'] for x in n['lines'])})")
        for x in n["lines"]:
            # Whether the node as a whole does nothing decides; a single line of a node cannot be measured
            judge(name, x["text"], x["pob"], w if len(n["lines"]) == 1 or not effect(w) or ALWAYS_ON.search(x["text"]) else None)

    def count(entries: list[str]) -> list[str]:
        return [e if entries.count(e) == 1 else f"{entries.count(e)}x {e}" for e in dict.fromkeys(entries)]

    # Lines of one kind on several items: each alone does nothing, all together may still be needed
    kinds: dict = {}
    for e in nothing:
        kinds.setdefault(re.sub(r"[\d.]+", "#", e.rsplit(" [", 1)[0]), []).append(e)
    alone = [f"'{k}' on {', '.join(e.rsplit(' [', 1)[1][:-1] for e in v)}: NOT useless. Together they keep the hit chance up; losing a single one costs nothing"
             for k, v in kinds.items() if len(v) > 1 and "ccuracy" in k]
    nothing = [e for k, v in kinds.items() if not (len(v) > 1 and "ccuracy" in k) for e in v]
    return {"does_nothing": count(nothing), "needed_together_replace_at_most_one": alone, "costs_damage": count(harmful), "feeds_nothing_in_this_build": count(unused),
            "only_under_a_condition_that_is_off_in_pob": count(situational), "works_but_pob_ignores_it": count(ignored),
            "pob_counts_it_as_always_on": count(assumed)}


def boosters(f: Facts, main: str | None) -> list[str]:
    out = []
    have = f.nodes | {s for x in f.skills for s in x["supports"]} | f.names | {w["base"] for w in f.weapons}
    for kind, name in BOOSTERS.get(main or "", ()):
        if name.strip() in have:
            continue
        if kind == "node":
            n = next((n for n in f.text["nodes"] if n["name"] == name and n["type"] != "Normal"), None)
            if n and n.get("ascendancy") in (None, f.build["ascendancy"]):
                where = f"{n['ascendancy']} passive" if n.get("ascendancy") else f"passive, {n['points']} points from the class start"
                out.append(f"{name.strip()} ({where}): {'; '.join(n['lines'])}")
        elif kind == "gem":
            g = next((g for g in f.text["gems"] if g["name"] == name), None)
            if g:
                out.append(f"{name} ({'support' if g['support'] else 'skill'}): {'; '.join(' '.join(x.split()) for p in g['parts'] for x in p['lines'])}")
        else:
            b = next((b for b in f.text["bases"] if b["name"] == name), None)
            if b:
                out.append(f"{name} (dagger base, level {b['level']}): {'; '.join(b['lines'])}")
    return out


def analyse(build: dict, text: dict) -> dict:
    if build["class"] not in CLASSES:
        return {"error": f"The build analysis only covers the {', '.join(CLASSES)} so far; this character is a {build['class']}."}
    f = Facts(build, text)
    clashes = contradictions(f)
    found = engines(f)
    main = found[0] if found and len(found[0]["has"]) >= 2 else None
    key = main["engine"] if main else None
    top = build["damage"][0] if build["damage"] else {}
    wanted = ASCENDANCY.get(key)
    out = {
        "class": f"{build['ascendancy']} (level {build['level']})",
        "lives_on": {"engine": main["title"] if main else "plain Hits: no engine has its two basic parts",
                     "has": main["has"] if main else [], "still_lacks": main["lacks"] if main else [], "sources": main["invested_in"][:12] if main else [],
                     "own_estimate": _estimate(key, f) if key else [],
                     "path_of_building": f"{top.get('skill')}: {top.get('dps')} DPS; Ambush, Darkness, Shade copies and Impale are not in this number"},
        "other_engines": [{"engine": e["title"], "has": e["has"], "lacks": e["lacks"]} for e in found if e is not main],
        "contradictions_summary": f"{len(clashes)} contradictions, name all of them: " + "; ".join(x["what"] for x in clashes) if clashes else "no contradictions found",
        "contradictions": clashes,
        "unused_potential": [f"The Impales of {_join(s['name'] for s in f.appliers)} are never extracted; a dagger attack or Blade Vortex would add their damage"]
        if f.appliers and all(s["trap"] for s in f.appliers) and not f.extractors else [],
        "bottlenecks": bottlenecks(f, key),
        "wasted": wasted(f),
        "would_strengthen_it": boosters(f, key),
        "notes": ["Which engine is the main one is judged by its parts and by how much of the build feeds it, not by measured damage.",
                  "Gains and losses without a part are PoB's, for one part at a time.",
                  "Real cost and gain of a passive: evaluate_passive."],
    }
    if wanted and build["ascendancy"] in ("Assassin", "Infiltrator") and wanted != build["ascendancy"]:
        out["ascendancy_note"] = f"{main['title']} fits the {wanted} better (entry 'ascendancies'); this is an assessment, not a measurement."
    return out
