"""Own estimates for Shadow mechanics that Path of Building does not calculate.

Everything is expressed as a share of one average Hit of the weapon ("weapon hit" = 1), so an estimate can never be
mistaken for PoB's DPS. Constants and gem numbers come from the game data (knowledge.lua), not from this file.
Where the game text leaves something open, the result is a range and the assumption is named.
"""
import re


def _num(args: dict, key: str, default: float = 0.0, low: float = 0.0, high: float = 1e6) -> float:
    try:
        return min(max(float(args.get(key, default)), low), high)
    except (TypeError, ValueError):
        return default


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def _line_number(part: dict, pattern: str, default: float = 0.0) -> float:
    for line in part.get("lines") or []:
        m = re.search(pattern, line)
        if m:
            return float(m.group(1))
    return default


def _result(what: str, low: float, high: float, unit: str, steps: list[str], assumptions: list[str]) -> dict:
    return {"estimate_of": what, "low": round(low, 2), "high": round(high, 2), "unit": unit, "steps": steps,
            "assumptions": assumptions, "source": "own estimate from game data, NOT Path of Building"}


def ambush(text: dict, a: dict) -> dict:
    c = text["constants"]
    darkness = _num(a, "darkness", c["BaseMaximumDarkness"], 0, 300)
    effect = 1 + _num(a, "darkness_effect_increased") / 100
    shades = _num(a, "shades", 0, 0, 20)
    dark = darkness * c["BaseMoreDamagePerDarkness"] / 100 * effect
    if a.get("dark_torture"):
        darkness = min(darkness, 30)
        dark = darkness * c["BaseMoreDamagePerDarkness"] / 100 * effect * 0.7
    low, high = 1 + dark, (1 + dark) * (1 + shades)
    steps = [f"{darkness:g} Darkness x {c['BaseMoreDamagePerDarkness']:g} % x {effect:.2f}"
             + (" x 0.7 (Dark Torture)" if a.get("dark_torture") else "") + f" = {_pct(dark)} more damage"]
    notes = ["increases to the amount of Darkness consumed add up"]
    if shades:
        steps.append(f"without Shades: {low:.2f}; up to {shades:g} Shades copy the attack")
        notes.append("low: the Shades copy nothing; high: each copies the full damage (the game does not state the share); melee only")
    return _result("damage of one Ambushing attack compared with the same attack without Stealth", low, high,
                   "times the normal attack", steps, notes)


def darkness_income(text: dict, a: dict) -> dict:
    c = text["constants"]
    maximum = _num(a, "darkness", c["BaseMaximumDarkness"], 1, 300)
    regen = _num(a, "darkness_per_second", 0, 0, 100)
    impales = _num(a, "impales_per_second", 0, 0, 1000)
    from_impales = min(impales * c["DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies"], c["MaximumDarknessPerSecondFromImpale"] / 100)
    low, high = regen, regen + from_impales
    steps = [f"regeneration {regen:g} per second", f"Impales on an Engulfed target: {from_impales:g} per second"]
    if low:
        steps.append(f"{maximum:g} Darkness from regeneration alone: {maximum / low:.1f} s")
    if high:
        steps.append(f"{maximum:g} Darkness with both: {maximum / high:.1f} s")
    return _result("Darkness gained", low, high, "Darkness per second", steps,
                   ["high: the target is Engulfed all the time and every Impale counts, also above the Impale limit"])


def _gem_part(text: dict, name: str, wanted=None) -> tuple[dict, dict]:
    gem = next((g for g in text["gems"] if g["name"].lower() == name.lower() and not g["support"]), None)
    if not gem:
        raise ValueError(f"Unknown skill: {name}")
    parts = [p for p in gem["parts"] if p.get("multiplier") and (not wanted or wanted(p))]
    if not parts:
        raise ValueError(f"{name} has no part that fits this estimate.")
    return gem, parts[0]


def _impales(text: dict, a: dict) -> dict:
    c = text["constants"]
    name = str(a.get("applying_skill") or "Whirling Blades")
    _, part = _gem_part(text, name, lambda p: any("mpales" in x and "Cannot" not in x for x in p.get("lines") or []))
    more = 1 + _line_number(part, r"(\d+)% more Impale Magnitude") / 100
    stored = part["multiplier"] * c["ImpalePercentage"] * more * (1 + _num(a, "impale_magnitude_increased") / 100)
    count = _line_number(part, r"Fires (\d+) Projectiles", 1)
    if a.get("dual_wield"):
        count *= 1 + _line_number(part, r"Fires (\d+)% more Projectiles while Dual Wielding") / 100
    if name.lower() == "whirling blades":
        count += _num(a, "darkness", 0, 0, 300)
    limit = c["ImpaleMaximumStacks"] + _num(a, "additional_maximum_impales", 0, 0, 100)
    return {"name": name, "stored": stored, "count": count, "limit": limit, "part": part, "more": more,
            "step": f"{name}: {part['multiplier']:.2f} weapon hits x {_pct(c['ImpalePercentage'])} x {more:g} x "
                    f"{1 + _num(a, 'impale_magnitude_increased') / 100:.2f} = {stored:.2f} weapon hits stored per Impale"}


def impale(text: dict, a: dict) -> dict:
    i = _impales(text, a)
    per_hit = 1 + _num(a, "additional_extractions", 0, 0, 20)
    full = min(i["count"], i["limit"])
    some = min(max(i["count"] * 0.3, 1), i["limit"])
    return _result("damage stored on one target by one use, to be added by the extracting skill", some * i["stored"], full * i["stored"],
                   "weapon hits", [i["step"], f"{i['count']:.0f} Impaling Hits per use, limit {i['limit']:.0f} per target",
                                   f"every extracting Hit adds {per_hit * i['stored']:.2f} weapon hits ({per_hit:g} Impales); "
                                   f"a full target lasts {i['limit'] / per_hit:.0f} Hits"],
                   ["low: 30 % of the projectiles reach the target; high: all of them", "crit of the applying Hit is part of 'one weapon hit'"])


def blade_vortex(text: dict, a: dict) -> dict:
    gem, part = _gem_part(text, "Blade Vortex", lambda p: p["name"] == "Blades")
    i = _impales(text, a)
    aps = _num(a, "attacks_per_second", 1.75, 0.5, 20)
    per_blade = 1 + _num(a, "additional_extractions", 0, 0, 20)
    rate = aps * (1 + (gem.get("attackSpeed") or 0) / 100) * (1.3 if a.get("dual_wield") else 1)
    hits = _line_number(part, r"disintegrate after (\d+) Hits", 8)
    turns = 540 / 360  # blade_vortex_blade_rotation_degrees_per_second
    # Alternating: one use of the applying skill, then channelling until the Impales are used up
    supply = min(i["count"], i["limit"])

    def dps(share: float) -> tuple[float, float, float]:
        impales = max(min(i["count"] * share, i["limit"]), 1)
        channel = impales / (rate * per_blade)
        busy = channel / (channel + 1 / aps)
        blades = min(rate * busy * hits / turns, 50)
        return blades * turns * part["multiplier"] * per_blade, blades, busy
    lo, hi = dps(0.3), dps(1.0)
    extraction = rate * per_blade * i["stored"] * hi[2]
    return _result("Blade Vortex blades on one boss, kept up by " + i["name"], lo[0], hi[0], "weapon hits per second",
                   [i["step"], f"{rate:.1f} blades per second while channelling, {per_blade:g} Impales each",
                    f"blades in the air: {lo[1]:.0f} to {hi[1]:.0f}; each {part['multiplier'] * per_blade:.2f} weapon hits, {turns:g} Hits per second, {hits:g} Hits",
                    f"channelling {_pct(lo[2])} to {_pct(hi[2])} of the time, {supply:.0f} Impales per refill at best",
                    f"if creating a blade also adds the stored damage: up to {extraction:.1f} weapon hits per second more"],
                   ["low: 30 % of the knives reach the target; high: all", "one Hit per blade and turn", "average weapon hits, no resistances or armour"])


def poison(text: dict, a: dict) -> dict:
    c = text["constants"]
    base = c["PoisonHitDamagePercentPerMinute"] / 60 / 100
    hit = _num(a, "hit", 1, 0.01, 100)
    magnitude = (1 + _num(a, "magnitude_increased") / 100) * (1 + _num(a, "magnitude_more") / 100)
    duration = c["BasePoisonDuration"] * (1 + _num(a, "duration_increased", 0, -80, 500) / 100)
    per_second = hit * base * magnitude
    steps = [f"{hit:g} weapon hits x {_pct(base)} x {magnitude:.2f} = {per_second:.2f} weapon hits per second for {duration:.1f} s"]
    if not a.get("lethal_venom"):
        return _result("one Poison that is always kept up", per_second, per_second, "weapon hits per second", steps,
                       ["one normal Poison at a time (default limit)"])
    faster, long = 1.3, c["AssasinNecroticPoisonDurationOverrideMs"] / 1000
    ends = duration / faster
    stacks = 0.5 * long / ends
    steps += [f"30 % faster: runs out after {ends:.1f} s, then 50 % chance of a Necrotic Poison for {long:g} s",
              f"on average {stacks:.1f} Necrotic Poisons besides the normal one"]
    return _result("Poison with Lethal Venom, fully built up on a boss", per_second * (faster + stacks), per_second * faster * (1 + stacks),
                   "weapon hits per second", steps, ["a new Poison is applied the moment the old one runs out", "all Hits equally strong",
                                                     "low: the Necrotic Poison is not 30 % faster; high: it is", f"needs about {long:g} s to build up"])


def bleeding(text: dict, a: dict) -> dict:
    c = text["constants"]
    base = c["BleedingHitDamagePercentPerMinute"] / 60 / 100
    hit = _num(a, "hit", 1, 0.01, 100)
    magnitude = (1 + _num(a, "magnitude_increased") / 100) * (1 + _num(a, "magnitude_more") / 100)
    every = _num(a, "seconds_between_hits", 1, 0.05, 60)
    crimson = bool(a.get("crimson_assault"))
    duration = (1 if crimson else c["BaseBleedingDuration"]) * (1 + _num(a, "duration_increased", 0, -80, 500) / 100)
    rate = hit * base * magnitude * (1.5 if crimson else 1)
    uptime = min(duration / every, 1)
    low, high = rate * uptime * (2 if crimson or a.get("aggravated") else 1), rate * uptime * 2
    return _result("Bleeding on one target", low, high, "weapon hits per second",
                   [f"{hit:g} weapon hits x {_pct(base)} x {magnitude * (1.5 if crimson else 1):.2f} for {duration:.1f} s, doubled if moving or Aggravated",
                    f"a new Bleeding every {every:g} s: active {_pct(uptime)} of the time"],
                   ["low: target stands still and is not Aggravated" if low != high else "always Aggravated", "every such Hit causes Bleeding"])


KINDS = {"ambush": ambush, "darkness_income": darkness_income, "impale": impale, "blade_vortex": blade_vortex,
         "poison": poison, "bleeding": bleeding}


def estimate(text: dict, kind: str, args: dict) -> dict:
    if kind not in KINDS:
        raise ValueError(f"No estimate for '{kind}'. Possible: {', '.join(KINDS)}")
    return KINDS[kind](text, args)
