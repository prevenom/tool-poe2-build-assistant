"""A simulated fight against one boss for Shadow builds that live on Darkness, Ambush and Shades.

PoB supplies damage, speed, cost and cooldown of every attack (combat.lua). This file adds what PoB leaves out: Stealth,
Ambush, Darkness, Shade copies, Eclipse, Dark Torture, Heavy Stun with the explosions of Engulfed in Darkness, and running out of mana. The rules are the game's own texts; where
they leave something open, a "careful" and a "best" run bracket it (ASSUMPTIONS). Damage is an average (no random crits)
against the enemy set in PoB, attacking all the time.

The order of skills is not guessed: many simple orders are played through and the best one is reported.
"""
import itertools
import json
import os
import re
from dataclasses import dataclass, field

from . import analysis

SHADE_COPY = 0.5  # game text "Echoing Skills": the Echo deals 50 % less damage, otherwise identical
SECONDS = 60
CLOSE = 0.9  # orders within 10 % of the best one count as equally good
STEP_LIMIT = 5000
AWAY = 7            # seconds a boss was out of reach in a recorded fight ...
AWAY_FIGHT = 30     # ... of about this length
AWAY_STARTS = range(5, 21)
HOLDS = (0, 2, 4, 6, 8)
MAP_BOSS_POISE = 6 * 3.13  # PoB's Stun threshold of a map boss against a normal monster; stun_speed was measured against it

# What the texts leave open: (key, careful value, best value, the best case as the end of "If ..."). A measurement in game replaces both (measured.json)
MEASURED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge_data", "measured.json")
ASSUMPTIONS = (
    ("dash_copies", 0.0, 1.0, "every further Shade's dash with Shadow Assault deals {hi:.0%} of the first one's damage and not {lo:.0%}"),
    ("dash_daggers", 1, 2, "the dash of Shadow Assault hits with {hi} daggers and not {lo}"),
    ("shades_live", 0.5, 1.0, "your Shades survive the boss for {hi:.0%} of their time and not {lo:.0%}"),
    ("reach", 0.5, 1.0, "{hi:.0%} of your Shades stand close enough to the boss to copy your attacks and not {lo:.0%}"),
    ("impales", 0.3, 1.0, "{hi:.0%} of your knives reach the boss and not {lo:.0%}"),
    ("glory_when_full", False, True, "Darkness gained at the maximum still counts as Glory for Eclipse"),
    ("third_strike", False, True, "the third strike of Shadow Assault hits as well as its Shades"),
    ("high_alert", False, True, "a boss goes on High Alert after your Stealth like other enemies, so your bonuses against High Alert Enemies count"),
    # Six recorded boss fights: the bar filled 2.2 (twice), about 2.2 (twice), 2.8 and 5 times as fast as PoB's numbers for a level 82 map boss
    ("stun_speed", 2.2, 5, "a boss's Stun bar fills {hi} times as fast as Path of Building says and not {lo} times"),
    # One Heavy Stun ended after 3 s; two bosses died in theirs after 3.2 s and 4.3 s, with a bar that would have lasted about 6 s; a fifth one held for about 5 s
    ("stun_time", 3, 6, "a Heavy Stun holds the boss for {hi} s and not {lo} s"),
    ("bursts", False, True, "every Hit of an Engulfing attack explodes on a Heavy Stunned boss, those of the second dagger and of your Shades included, and not only one per attack"),
    ("burst_darkness", False, True, "these explosions gain the Darkness bonus of the attack"),
    ("pause", 0.15, 0.0, "you lose {hi:g} s at every change between skills and not {lo:g} s"),
)


def assumptions(best: bool) -> dict:
    return {key: hi if best else lo for key, lo, hi, _ in _assumptions()}


def _assumptions() -> list[tuple]:
    """ASSUMPTIONS with what has been measured: {"dash_copies": {"low": 0.9, "high": 1.1}}"""
    with open(MEASURED, encoding="utf-8") as fh:
        known = json.load(fh)
    return [(k, known[k]["low"], known[k]["high"], text) if k in known else (k, lo, hi, text) for k, lo, hi, text in ASSUMPTIONS]


def open_question(text: str, lo, hi, percent: int) -> str:
    """One open question as a sentence that cannot be read as a fact."""
    change = f"{abs(percent)} % {'higher' if percent > 0 else 'lower'} than the careful number"
    return f"Not known: if {text.format(lo=lo, hi=hi)}, your damage is {change}" + ("" if percent > 0 else " (only a side effect of the timing)") + "."


def copies_from(readings: list[tuple[int, float]]) -> dict:
    """What share of the damage each further Shade adds, from (Shades that hit, part of the boss's life lost) readings.

    Least squares for loss = own x (1 + share x (Shades - 1)); the range is two standard errors.
    """
    points = [(n - 1, y) for n, y in readings]
    if len(points) < 3 or len({x for x, _ in points}) < 2:
        raise ValueError("At least 3 readings with at least 2 different numbers of Shades are needed.")
    k = len(points)
    mx, my = sum(x for x, _ in points) / k, sum(y for _, y in points) / k
    sxx = sum((x - mx) ** 2 for x, _ in points)
    slope = sum((x - mx) * (y - my) for x, y in points) / sxx
    own = my - slope * mx
    if own <= 0:
        raise ValueError("The readings do not fit: a hit with one Shade would do no damage.")
    var = sum((y - own - slope * x) ** 2 for x, y in points) / (k - 2)
    share = slope / own
    # Error of slope / own; both come from the same line, so they are not independent
    error = 2 * (var * (1 / sxx + share ** 2 * (1 / k + mx ** 2 / sxx) + 2 * share * mx / sxx)) ** 0.5 / own
    return {"share": round(share, 2), "low": round(max(share - error, 0), 2), "high": round(share + error, 2), "readings": k}


@dataclass
class Attack:
    name: str
    normal: float            # damage of one use
    ambush: float            # damage of one Ambushing use, before Darkness and Shades
    time: float
    ambush_time: float
    cost: float = 0
    melee: bool = True
    leech: float = 0         # mana per second while attacking with it
    dash: bool = False       # its Final Strike is a dash all Shades repeat at full damage (Shadow Assault)
    dash_damage: float = 0   # with one dagger
    dash_ambush: float = 0
    dash_time: float = 0
    dual_dash: bool = False  # the text says both daggers hit
    finals: int = 1
    impales: float = 0       # Impales of one use on an Engulfed target: 1 Darkness each
    engulfs: float = 0       # seconds of Engulfed in Darkness
    torture: bool = False
    hits: int = 1            # 2: both daggers hit
    stun: float = 0          # % of the Stun bar per point of damage, as PoB has it for a map boss
    burst: float = 0         # damage of one explosion of Engulfed in Darkness
    alert: dict = field(default_factory=dict)  # factors against a High Alert enemy: normal, ambush, dash, dash_ambush


@dataclass
class Vanish:
    """A skill that puts you into Stealth."""
    name: str
    time: float
    cooldown: float
    uses: int
    cost: float
    darkness: float          # gained on entering (Conceal)
    shade: float             # lifetime of the Shade it leaves


@dataclass
class Fighter:
    attacks: list
    vanish: list
    max_darkness: float
    darkness_regen: float
    more_per_darkness: float  # 0.02 x (1 + increased amount consumed)
    shade_limit: int
    shade_time: float
    mana: float
    mana_regen: float
    eclipse: dict | None = None   # time, cost, delay (s before the drain), drain (per second), glory
    notes: list = field(default_factory=list)
    alert_time: float = 8         # seconds an enemy stays on High Alert after Stealth
    stun_again: float = 6         # after a Heavy Stun the next one needs this many times the damage ...
    stun_again_time: float = 16.5  # ... for this many seconds
    remnant: float = 3            # Darkness from one Remnant


def _uses(skill: dict, part: dict) -> int:
    return round((part["normal"].get("uses") or 1) * (2 if any(s.startswith("Second Wind") for s in skill["supports"]) else 1))


def fighter(data: dict, build: dict, text: dict) -> Fighter:
    """The build in the terms of the simulation. data: combat.lua, build: analyse.lua, text: knowledge.lua."""
    f = analysis.Facts(build, text)
    info = {s["name"]: s for s in f.skills}
    dual = data["dualWield"]
    c = text["constants"]
    plain = next((p["normal"]["speed"] for s in data["skills"] if s["name"] == "Dagger Stab" for p in s["parts"]), 0) / (1.3 if dual else 1) or 1.75
    longer = 1 + analysis._sum([x for x in f.lines if not analysis.CONDITION.search(x["text"])], r"(\d+)% increased Shade duration") / 100
    base_life = c["BaseShadeLifetimeMs"] / 1000
    crit, effect, regen, eclipse = 0, 0, analysis._sum(f.lines, r"Regenerate (\d+) Darkness per second"), None
    effect_lines = analysis._sum(f.lines, r"consuming (\d+)% increased amount of Darkness")
    attacks, vanish = [], []
    for s in data["skills"]:
        fact, own = info.get(s["name"]) or {}, [p for p in s["parts"] if p["own"]]
        if not own:
            continue
        first, stats = own[0], own[0]["stats"]
        shade_time = base_life * longer * (1.35 if "Prolonged Duration II" in s["supports"] else 1)
        if s["name"] == "Grim Bargain":
            effect = stats.get("skill_buff_grants_skills_count_as_consuming_darkness_amount_+%", 0)
            grim = stats.get("skill_buff_grants_base_darkness_regeneration_per_minute_if_have_crit_recently", 180) / 60
            crit = max((p["normal"]["crit"] for x in data["skills"] for p in x["parts"]), default=0) / 100
            regen += grim * (1 - (1 - crit) ** (4 * plain))  # needs a critical Hit in the last 4 seconds
            continue
        if s["name"] == "Eclipse":
            rate = first["normal"].get("castRate") or 1.33
            eclipse = {"time": 1 / rate, "cost": first["normal"]["cost"], "glory": stats.get("active_skill_requires_X_glory", 100),
                       # Read as: Eclipse's Glory from Darkness is Glory generation too (not recorded in game)
                       "gain": 1 + analysis._sum(f.lines, r"^(\d+)% increased Glory generation$") / 100,
                       "delay": stats.get("eclipse_duration_until_darkness_drain_starts_ms", 3000) / 1000,
                       "drain": stats.get("eclipse_base_darkness_drain_per_minute", 438) / 60}
            continue
        if fact.get("stealth"):
            if not first["normal"].get("cooldown"):
                continue  # Duplicity waits for an enemy Hit: not part of the simulation
            rate = first["normal"].get("castRate") or plain * (1 + (fact["gem"].get("attackSpeed") or 0) / 100)
            conceal = 10 if "Conceal" in s["supports"] else 0
            vanish.append(Vanish(s["name"], 1 / rate, first["normal"]["cooldown"], _uses(s, first), first["normal"]["cost"], conceal, shade_time if fact.get("shade") else 0))
            continue
        if not fact.get("attack") or fact.get("trap") or s["name"] == "Blade Vortex" or first["normal"].get("cooldown") or not first["normal"]["speed"]:
            continue

        def damage(part: dict, how: str, dash: bool = False) -> float:
            both = dual and "display_skill_hits_with_both_weapons_when_dual_wielding" in part["stats"]
            return part[how]["perUse"] * (2 if both and not dash else 1)
        ambushing = next((p for p in own if p["label"] == "Ambushing"), first)
        if s["name"] == "Dagger Stab" and dual:  # "When Ambushing, both weapons Hit separately with 30 % less damage"
            amb = first["ambush"]["perUse"] * 2 * 0.7
        else:
            amb = damage(ambushing, "ambush")
        a = Attack(s["name"], damage(first, "normal"), amb, 1 / first["normal"]["speed"], 1 / ambushing["ambush"]["speed"], first["normal"]["cost"],
                   fact.get("melee", False), first["normal"]["leech"], torture="Dark Torture" in s["supports"])
        if first["normal"]["perUse"]:
            a.stun = first["normal"].get("stun", 0) / first["normal"]["perUse"] * data["stats"].get("poise", MAP_BOSS_POISE) / MAP_BOSS_POISE
        a.hits = 2 if dual and "display_skill_hits_with_both_weapons_when_dual_wielding" in ambushing["stats"] else 1
        if fact.get("impales"):
            count = next((float(m.group(1)) for p in fact["gem"]["parts"] for x in p["lines"] if (m := re.search(r"Fires (\d+) Projectiles", x))), 1)
            a.impales = count * (1.35 if dual and s["name"] == "Ethereal Knives" else 1)
        if fact.get("engulfs"):
            grasp = next((p["normal"] for p in s["parts"] if p["label"] == "Grasp of Darkness"), {})
            a.engulfs, a.burst = grasp.get("duration") or 6, grasp.get("perUse") or 0
        dash = next((p for p in s["parts"] if "skill_duplicants_ignore_inherent_damage_penalty" in p["stats"]), None)
        if dash:
            a.dash, a.dash_damage, a.dash_ambush, a.dash_time = True, damage(dash, "normal", True), damage(dash, "ambush", True), 1 / dash["normal"]["speed"]
            a.finals = 2 if any(x.startswith("Crescendo") for x in s["supports"]) else 1
            a.dual_dash = dual and "display_skill_hits_with_both_weapons_when_dual_wielding" in dash["stats"]
        for key, part, how, plain_how in (("normal", first, "alert", "normal"), ("ambush", ambushing, "ambushAlert", "ambush"),
                                          ("dash", dash, "alert", "normal"), ("dash_ambush", dash, "ambushAlert", "ambush")):
            if part and part.get(how) and part[plain_how]["perUse"]:
                a.alert[key] = part[how]["perUse"] / part[plain_how]["perUse"]
        attacks.append(a)
    best_level = analysis._sum(f.lines, r"^\+(\d+) to Maximum Darkness")
    notes = [f"not counted: {x}" for x in data.get("ambushLinesNotCounted") or []]
    if "Duplicity" in f.names:
        notes.append("not counted: Duplicity (needs an enemy Hit)")
    if "Into the Shadows" in f.nodes:
        notes.append("not counted: Into the Shadows (needs an enemy Hit)")
    if eclipse and eclipse["gain"] > 1:
        notes.append(f"assumed: {100 * (eclipse['gain'] - 1):.0f} % increased Glory generation also speeds up the Glory Eclipse gets from Darkness")
    return Fighter(attacks, vanish, c["BaseMaximumDarkness"] + best_level, regen, c["BaseMoreDamagePerDarkness"] / 100 * (1 + (effect + effect_lines) / 100),
                   int(f.shade_limit), base_life * longer, data["stats"]["mana"], data["stats"]["manaRegen"], eclipse, notes,
                   c.get("HighAlertOnStealthBrokenDuration") or 8, 1 + c.get("HeavyStunThresholdModifier", 500) / 100,
                   c.get("HeavyStunModifierDuration") or 16.5, c.get("BaseDarknessFromRemnants") or 3)


def report(data: dict, build: dict, text: dict) -> dict:
    """What the tool shows: the result of fight() with the limits of the simulation."""
    if build["class"] not in analysis.CLASSES:
        return {"error": f"The simulated fight only covers the {', '.join(analysis.CLASSES)} so far; this character is a {build['class']}."}
    f = fighter(data, build, text)
    if not f.attacks or not (f.vanish or f.eclipse or any(x.dash or x.torture for x in f.attacks)):
        return {"error": "The simulated fight only covers Darkness, Ambush and Shades, and this build uses none of them. Blade Vortex, Poison and Traps are not simulated."}
    r = fight(f)
    o = r["order"]
    return {
        "simulated_dps": {"careful": r["low"], "best_case": r["high"]},
        "meaning": f"own simulation of {SECONDS} s against one boss, attacking all the time; NOT Path of Building. Good for comparing, not as a promise",
        "path_of_building": f"{r['plain']['skill']} alone: {r['plain']['dps']} DPS without Ambush, Darkness and Shades",
        "best_order_found": f"{o['filler']} all the time; enter Stealth at {100 * o['threshold']:.0f} % Darkness and Ambush with {o['ambush']}"
                            + (f"; {o['refill']} on the Engulfed boss to refill Darkness" if o["refill"] else "")
                            + ("; Eclipse as soon as Glory is full" + (f" and at least {o['eclipse_shades']} Shades are out" if o["eclipse_shades"] else "")
                               + (" and Darkness is almost full" if o["eclipse_darkness"] else "") if f.eclipse else "")
                            + (f"; only {o['stunned']} while the boss is Heavy Stunned" if o["stunned"] else ""),
        **({"while_heavy_stunned": {"dps_careful_and_best": r["stunned_dps"], "first_stun_after_seconds": r["first_stun"],
                                    "heavy_stuns_in_60_seconds": r["per_minute"]["heavy_stuns"],
                                    "meaning": "map boss; from six recorded fights and the game's texts, not from Path of Building"}}
           if r["first_stun"] else {}),
        **({"nearly_as_good": f"{r['close']} other combinations of skills come within {100 - 100 * CLOSE:.0f} % of the best (see other_orders): the order found "
                              "is no clear winner, and a small change of gear can swap it. Compare items or passives only with one call of simulate_fight"}
           if r["close"] else {}),
        "if_the_boss_leaves": _leaves_text(r["boss_leaves"]),
        "dps_by_source_careful_and_best": r["from"], "in_60_seconds": r["per_minute"],
        "percent_change_without": r["without"],
        "open_questions": r["open_questions"], "other_orders": r["alternatives"],
        "first_seconds": [f"{x['t']} s {x['what']}: {x['damage']} damage, {x['darkness']} Darkness, {x['shades']} Shades" for x in r["log"][:16]],
        **({"assumed": a} if (a := [x.removeprefix("assumed: ") for x in f.notes if x.startswith("assumed: ")]) else {}),
        "not_counted": [x.removeprefix("not counted: ") for x in f.notes if not x.startswith("assumed: ")] + ["Bleeding, Poison, Impale damage, Volatile Shades, '% increased damage with Shades'", "movement and dodging",
            "enemy armour holds back small Hits more than large ones: with weak weapons Ambushes are worth more, and Shade copies less, than shown"],
    }


def _leaves_text(x: dict) -> dict:
    out = {"dps_careful_and_best": x["leaves"], "dps_if_it_stays": x["stays"],
           "meaning": f"a fight of {AWAY_FIGHT} s in which the boss cannot be Hit for {AWAY} s once; you leave Shades meanwhile. Assumes that Glory and the Stun bar stay"}
    if x["hold"] and min(x["change"][x["hold"]]) < 5:  # differs that much between orders that are about equally good
        out["eclipse"] = ("hardly matters: keeping Eclipse for the boss's return if it leaves within about {} s changes the damage by {:+d} % (careful) "
                          "to {:+d} % (best case), and keeping it for longer can cost much more".format(x["hold"], *x["change"][x["hold"]]))
    elif x["hold"]:
        out["eclipse"] = (f"keep Eclipse for the boss's return if it leaves within about {x['hold']} s, otherwise start it: "
                          "{:+d} % (careful) to {:+d} % (best case) damage against always starting it".format(*x["change"][x["hold"]]))
    elif x["change"]:
        out["eclipse"] = "start Eclipse as soon as it is ready, even if the boss is about to leave: keeping it brings nothing"
    return out


def _order_text(o: dict) -> str:
    return f"{o['filler']} all the time, Ambush with {o['ambush']}" + (f", {o['refill']} to refill Darkness" if o["refill"] else "")


def compare(before: Fighter, after: Fighter) -> dict:
    """What a change of gear is worth, order by order. Taking the best order of each side instead would mix the gain
    of the item with a jump between two orders that are about equally good.
    The same skills are played with several timings (when Darkness is refilled, when Eclipse starts). One timing can
    just fit another Eclipse into the fight on one side only, so the timing with the middle change counts and the
    others are given as a range."""
    careful, best = assumptions(False), assumptions(True)
    known = [tuple(o.items()) for o in orders(before)]

    def change(pair) -> float:
        return round(100 * (pair[1] / pair[0] - 1), 1) if pair[0] else 0.0
    skills: dict = {}
    for o in orders(after):
        if tuple(o.items()) not in known:
            continue  # needs a skill only one side has
        low = [round(simulate(f, o, careful)["dps"]) for f in (before, after)]
        high = [round(simulate(f, o, best)["dps"]) for f in (before, after)]
        skills.setdefault((o["filler"], o["ambush"], o["refill"]), []).append(
            {"low": low, "high": high, "middle": [(a * b) ** 0.5 for a, b in zip(low, high)], "order": o})
    groups: dict = {}
    for (filler, ambush, _), timings in skills.items():
        timings.sort(key=lambda x: change(x["middle"]))
        row = {**timings[(len(timings) - 1) // 2], "timings": timings}
        old = groups.get((filler, ambush))
        if not old or row["middle"][0] * row["middle"][1] > old["middle"][0] * old["middle"][1]:
            groups[filler, ambush] = row
    if not groups:
        return {"error": "The two builds share no order of skills that could be compared."}
    top = [max(x["middle"][i] for x in groups.values()) for i in (0, 1)]
    good = sorted((x for x in groups.values() if any(x["middle"][i] >= CLOSE * top[i] for i in (0, 1))),
                  key=lambda x: -x["middle"][0] * x["middle"][1])
    rows = []
    for x in good:
        row = {"order": _order_text(x["order"]), "careful": x["low"], "best_case": x["high"],
               "change_percent": {"careful": change(x["low"]), "best_case": change(x["high"])}}
        every = [change(t[k]) for t in x["timings"] for k in ("low", "high")]
        if max(every) - max(row["change_percent"].values()) > 10 or min(row["change_percent"].values()) - min(every) > 10:
            row["with_other_timing"] = (f"{min(every):+g} to {max(every):+g} %: with some timings one side fits in another Eclipse or runs "
                                        "out of mana, so the change depends on the timing")
        rows.append(row)
    changes = [c for x in rows for c in x["change_percent"].values()]
    return {"change_percent": {"lowest": min(changes), "highest": max(changes)}, "orders": rows}


MANA_LEECH_LOST = ("The swap ends your mana leech, so the fight after it runs short of mana: much of the loss can come from that alone. If the "
                   "leech is in a rune on the worn item, compare again with that rune's line added to the pasted item.")


def compare_report(before: tuple, after: tuple, text: dict) -> dict:
    """before and after: (combat.lua, analyse.lua) of the build without and with the item."""
    for data in (*before, *after):
        if "error" in data:
            return {"error": data["error"]}
    first = report(*before, text)
    if "error" in first:
        return first
    old, new = fighter(*before, text), fighter(*after, text)
    if not new.attacks:
        return {"error": "With this change the build has no attack the simulation can use."}
    r = compare(old, new)
    if any(x.leech for x in old.attacks) and not any(x.leech for x in new.attacks):
        r["mana_leech_lost"] = MANA_LEECH_LOST
    return r


def simulate(f: Fighter, order: dict, a: dict, seconds: float = SECONDS, log: list | None = None, switches: frozenset = frozenset(),
             away: tuple | None = None) -> dict:
    """Plays one order. switches: mechanics to leave out ("stealth", "darkness", "shades", "eclipse", "heavy_stun"), to see what each adds.
    away: (second, length) in which the boss cannot be Hit, once; a Heavy Stunned boss leaves after the Stun. order["hold"]:
    start no Eclipse in this many seconds before that."""
    by = {x.name: x for x in f.attacks}
    filler, striker = by[order["filler"]], by[order["ambush"]]
    refill = by.get(order.get("refill") or "")
    free = max((x for x in f.attacks if x.cost == 0), key=lambda x: x.normal / x.time, default=None)
    t, darkness, glory, mana, engulfed, combo = 0.0, 0.0, 0.0, f.mana, 0.0, 0
    shades: list = []                                       # times at which they expire
    waiting = {v.name: [] for v in f.vanish}                # remaining cooldowns; only the first one runs
    ec_end, ec_since, last, alert_until = False, 0.0, None, 0.0
    bar, stun_end, hard_until, first_stun = 0.0, 0.0, 0.0, None
    left = None                                             # when the boss has left
    on_stunned = by.get(order.get("stunned") or "")
    total = {"attacks": 0.0, "ambush": 0.0, "shades": 0.0, "eclipse": 0.0, "explosions": 0.0}
    count = {"ambushes_from_stealth": 0, "attacks_during_eclipse": 0, "eclipses": 0, "eclipse_seconds": 0.0, "no_mana": 0, "darkness_spent": 0.0, "dark_torture": 0,
             "heavy_stuns": 0, "stunned_damage": 0.0, "stunned_seconds": 0.0}
    shade_on, dark_on = "shades" not in switches, "darkness" not in switches

    def gone() -> bool:
        nonlocal left
        if away and left is None and t >= max(away[0], stun_end):
            left = t
        return left is not None and t < left + away[1]

    def gain(x: float, regen: bool = False):
        nonlocal darkness, glory
        if ec_end:  # "80 % less Darkness gained"; in two recordings the regeneration went on in full
            darkness = min(darkness + (1 if regen else 0.2) * x, f.max_darkness)
            return  # no Glory while Eclipse is active
        room = f.max_darkness - darkness
        if f.eclipse:
            glory = min(glory + (x if a["glory_when_full"] else min(x, room)) * f.eclipse.get("gain", 1), f.eclipse["glory"])
        darkness += min(x, room)

    def drain(since: float) -> float:
        """Darkness Eclipse has drained after this many seconds: the rate grows by its base every second."""
        x, out, step = since - f.eclipse["delay"], 0.0, 1
        while x > 0:
            out += f.eclipse["drain"] * step * min(x, 1)
            x, step = x - 1, step + 1
        return out

    def wait(dt: float, leech: float = 0, stealth: bool = False):
        nonlocal t, mana, darkness, ec_end, ec_since, shades
        count["stunned_seconds"] += max(min(t + dt, stun_end) - t, 0)
        t += dt
        gain(f.darkness_regen * dt, regen=True)
        mana = min(mana + (f.mana_regen + leech) * dt, f.mana)
        if not stealth:                                     # cooldowns stand still in Stealth
            for v in f.vanish:
                left, q = dt, waiting[v.name]
                while q and left > 0:
                    run = min(left, q[0])
                    q[0] -= run
                    left -= run
                    if q[0] <= 1e-9:
                        q.pop(0)
        if ec_end:
            before = drain(ec_since)
            ec_since += dt
            darkness -= drain(ec_since) - before
            count["eclipse_seconds"] += dt
            shades = [x + dt for x in shades]               # Shades do not expire
            if darkness <= 0:
                darkness, ec_end = 0.0, False
        shades = [x for x in shades if x > t]

    def add_shade(life: float):
        if life and shade_on:
            shades.append(t + life * a["shades_live"])
            shades.sort()
            del shades[:-f.shade_limit]

    def say(what: str, dmg: float = 0):
        if log is not None:
            log.append({"t": round(t, 1), "what": what, "damage": round(dmg), "darkness": round(darkness), "shades": len(shades), "glory": round(glory), "mana": round(mana)})

    def hit(x: Attack, ambushing: bool, spent: float, where: str) -> float:
        """Damage of one use at this moment, split into your own part and the Shades'."""
        nonlocal combo, engulfed, bar, stun_end, hard_until, first_stun
        if gone():
            return 0.0
        more = 1 + spent * f.more_per_darkness if dark_on else 1
        own = copies = 0.0

        def alert(kind: str) -> float:
            return x.alert.get(kind, 1) if a["high_alert"] and t < alert_until else 1
        if x.dash:
            final = ambushing or combo % (2 + x.finals) >= 2
            if final:
                add_shade(f.shade_time)
                each = (x.dash_ambush if ambushing else x.dash_damage) * (a["dash_daggers"] if x.dual_dash else 1) * more * alert("dash_ambush" if ambushing else "dash")
                own, copies = each, each * max(len(shades) - 1, 0) * a["dash_copies"]
                if a["third_strike"] and not ambushing and combo % (2 + x.finals) == 2:
                    own += x.normal * 2 * alert("normal")
            else:
                own = x.normal * (2 if combo % (2 + x.finals) == 0 else 1) * alert("normal")
            combo = combo if ambushing else combo + 1
        else:
            own = (x.ambush if ambushing else x.normal) * more * alert("ambush" if ambushing else "normal")
            if ambushing and x.melee:
                copies = own * SHADE_COPY * len(shades) * a["reach"]
        if x.engulfs:
            engulfed = t + x.engulfs
        if x.impales and engulfed > t:
            gain(x.impales * a["impales"])
        total["eclipse" if where == "eclipse" else ("ambush" if ambushing else "attacks")] += own + (copies if where == "eclipse" else 0)
        if where != "eclipse":
            total["shades"] += copies
        # Heavy Stun: an Engulfed target explodes when it is Immobilised, and leaves a Remnant
        bursts, stunned = 0.0, t < stun_end
        if stunned:
            if x.engulfs:
                bursts = x.hits * (1 + (len(shades) * a["reach"] if ambushing and x.melee else 0)) if a["bursts"] else 1
        elif "heavy_stun" not in switches:
            bar += (own + copies) * x.stun * a["stun_speed"] / (f.stun_again if t < hard_until else 1)
            if bar >= 100:
                bar, stun_end, hard_until = 0.0, t + a["stun_time"], t + f.stun_again_time
                count["heavy_stuns"] += 1
                first_stun = t if first_stun is None else first_stun
                bursts = 1 if engulfed > t else 0
        blast = bursts * (x.burst or max(y.burst for y in f.attacks)) * (more if ambushing and a["burst_darkness"] else 1)
        if bursts:
            gain(bursts * f.remnant)
            total["explosions"] += blast
        if stunned:
            count["stunned_damage"] += own + copies + blast
        return own + copies + blast

    def use_time(x: Attack, ambushing: bool) -> float:
        if x.dash and (ambushing or combo % (2 + x.finals) >= 2):
            return x.dash_time
        return x.ambush_time if ambushing else x.time

    for _ in range(STEP_LIMIT):
        if t >= seconds:
            break
        can_vanish = [v for v in f.vanish if "stealth" not in switches and len(waiting[v.name]) < v.uses and mana >= v.cost]
        if gone():                                          # leave Shades for the boss's return, otherwise wait
            last = None
            if can_vanish:
                v = max(can_vanish, key=lambda v: v.darkness)
                mana -= v.cost
                wait(v.time)
                waiting[v.name].append(v.cooldown)
                add_shade(v.shade)
                gain(v.darkness)
            else:
                wait(min(0.1, left + away[1] - t))
            continue
        use = on_stunned if on_stunned and t < stun_end else None
        if ec_end:
            x = use or striker
            x = x if mana >= x.cost else free or striker
            if last != x.name:
                wait(a["pause"])
            mana -= x.cost
            wait(use_time(x, True), x.leech)
            say(f"{x.name} (Eclipse)", hit(x, True, f.max_darkness, "eclipse"))
            count["attacks_during_eclipse"] += 1
            last = x.name
            continue
        hold = away and left is None and t > max(away[0], stun_end) - order.get("hold", 0)
        if f.eclipse and "eclipse" not in switches and not hold and glory >= f.eclipse["glory"] and darkness >= order.get("eclipse_darkness", 0) * f.max_darkness and mana >= f.eclipse["cost"] \
                and len(shades) >= min(order["eclipse_shades"], f.shade_limit if shade_on else 0):
            mana -= f.eclipse["cost"]
            wait(f.eclipse["time"] + a["pause"])
            glory, ec_end, ec_since = 0.0, True, 0.0
            count["eclipses"] += 1
            say("Eclipse")
            last = "Eclipse"
            continue
        # Glory is ready: do not spend the Darkness Eclipse needs
        saving = f.eclipse and "eclipse" not in switches and glory >= f.eclipse["glory"]
        if can_vanish and not saving and darkness >= order["threshold"] * f.max_darkness - max(v.darkness for v in can_vanish):
            v = max(can_vanish, key=lambda v: v.darkness)
            mana -= v.cost
            wait(v.time + a["pause"])
            waiting[v.name].append(v.cooldown)
            add_shade(v.shade)
            gain(v.darkness)
            x = striker if mana >= striker.cost else free or striker
            mana -= x.cost
            wait(use_time(x, True) + a["pause"], x.leech, stealth=True)
            spent, darkness = darkness, 0.0
            count["ambushes_from_stealth"] += 1
            count["darkness_spent"] += spent
            say(f"{v.name} > {x.name}", hit(x, True, spent, "ambush"))
            alert_until = t + f.alert_time                  # the Hit has ended Stealth
            last = x.name
            continue
        if use:
            x = use
        elif refill and engulfed > t + refill.time and darkness <= f.max_darkness - refill.impales * a["impales"] and mana >= refill.cost:
            x = refill
        else:
            x = filler
        if mana < x.cost:
            count["no_mana"] += 1
            if free:
                x = free
            else:
                wait(0.1)
                continue
        if last != x.name:
            wait(a["pause"])
        mana -= x.cost
        torture = x.torture and darkness >= 30 and dark_on
        wait(use_time(x, torture), x.leech)
        spent = 0.0
        if torture:
            darkness, spent = darkness - 30, 30 * 0.7
            count["dark_torture"] += 1
        say(x.name, hit(x, torture, spent, "ambush" if torture else "attacks"))
        last = x.name
    dps = {k: v / t for k, v in total.items()}
    return {"dps": sum(dps.values()), "from": dps, **count, "seconds": t, "first_stun": first_stun}


def orders(f: Fighter) -> list[dict]:
    """The simple orders to try. filler: used between Ambushes; refill: Impales an Engulfed boss for Darkness; stunned: used
    alone while the boss is Heavy Stunned. (Holding Eclipse back until the Stun bar is half full was tried on one build: no gain.)"""
    melee = [x for x in f.attacks if x.melee] or f.attacks
    refills = [None] + [x.name for x in f.attacks if x.impales and any(y.engulfs for y in f.attacks)]
    stuns = any(x.stun for x in f.attacks)
    engulfers = [None] + [x.name for x in f.attacks if stuns and x.burst]
    return [{"filler": a.name, "ambush": b.name, "refill": r, "threshold": h, "eclipse_shades": e, "eclipse_darkness": k, "stunned": n} for a, b, r, h, e, k, n in itertools.product(
        f.attacks, melee, refills, (0.0, 0.4, 0.7, 1.0) if f.vanish else (1.0,), (0, f.shade_limit) if f.eclipse else (0,), (0, 0.9) if f.eclipse else (0,),
        engulfers) if r != a.name and not (n == a.name == b.name)]


def boss_leaves(f: Fighter, order: dict) -> dict:
    """A shorter fight in which the boss is out of reach once: what that costs, and in how many seconds before it Eclipse is better
    kept. The mean over many moments of leaving, because one moment can just fit an Eclipse in."""
    runs = assumptions(False), assumptions(True)

    def mean(a: dict, hold: int) -> float:
        return sum(simulate(f, {**order, "hold": hold}, a, AWAY_FIGHT, away=(s, AWAY))["dps"] for s in AWAY_STARTS) / len(AWAY_STARTS)
    by_hold = {h: [mean(a, h) for a in runs] for h in (HOLDS if f.eclipse else (0,))}
    best = max(by_hold, key=lambda h: (by_hold[h][0] * by_hold[h][1], -h))
    return {"stays": [round(simulate(f, order, a, AWAY_FIGHT)["dps"]) for a in runs], "leaves": [round(x) for x in by_hold[0]], "hold": best,
            "change": {h: [round(100 * (x / y - 1)) if y else 0 for x, y in zip(v, by_hold[0])] for h, v in by_hold.items() if h}}


def fight(f: Fighter) -> dict:
    """The best order, its damage in both runs, and what each mechanic and each open question is worth."""
    if not f.attacks:
        raise ValueError("The build has no dagger attack this simulation can use.")
    careful, best = assumptions(False), assumptions(True)
    # Equal results: the first one, which is the simpler order
    scored = [(round(simulate(f, o, careful)["dps"] * simulate(f, o, best)["dps"]), -i, o) for i, o in enumerate(orders(f))]
    order = max(scored, key=lambda x: x[:2])[2]
    log: list = []
    low, high = simulate(f, order, careful, log=log), simulate(f, order, best)
    middle = (low["dps"] + high["dps"]) / 2
    without = {}
    for name in ("stealth", "eclipse", "darkness", "shades", "heavy_stun"):
        if (name == "eclipse" and not f.eclipse) or (name == "stealth" and not f.vanish) or (name == "heavy_stun" and not low["heavy_stuns"] + high["heavy_stuns"]):
            continue
        s = frozenset([name])
        # Without the mechanic you would play differently: take the best order again
        mid = max((simulate(f, o, careful, switches=s)["dps"] + simulate(f, o, best, switches=s)["dps"]) / 2 for o in orders(f))
        without[name] = round(100 * (mid / middle - 1))
    plain = max(f.attacks, key=lambda x: x.normal / x.time)
    spread = []
    for key, lo, hi, text in _assumptions():
        if key == "high_alert" and not any(x.alert for x in f.attacks):
            continue  # nothing in the build depends on it
        other = simulate(f, order, {**careful, key: hi})["dps"]
        percent = round(100 * (other / low["dps"] - 1))
        if percent:
            spread.append((percent, open_question(text, lo, hi, percent)))
    ranking = {}
    for score, _, o in sorted(scored, reverse=True, key=lambda x: x[0]):
        ranking.setdefault((o["filler"], o["ambush"]), round(score ** 0.5))
    return {
        "low": round(low["dps"]), "high": round(high["dps"]), "order": order, "log": log,
        "plain": {"skill": plain.name, "dps": round(plain.normal / plain.time)},
        "from": {k: [round(low["from"][k]), round(high["from"][k])] for k in low["from"]},
        "per_minute": {k: [round(low[k], 1), round(high[k], 1)] for k in ("ambushes_from_stealth", "eclipses", "attacks_during_eclipse", "eclipse_seconds",
                                                                         "dark_torture", "no_mana", "darkness_spent", "heavy_stuns")},
        "stunned_dps": [round(x["stunned_damage"] / x["stunned_seconds"]) if x["stunned_seconds"] else 0 for x in (low, high)],
        "first_stun": [round(x["first_stun"], 1) if x["first_stun"] else None for x in (low, high)] if low["first_stun"] or high["first_stun"] else None,
        "boss_leaves": boss_leaves(f, order), "without": without, "close": sum(v >= CLOSE * max(ranking.values()) for v in ranking.values()) - 1, "open_questions": [text for _, text in sorted(spread, key=lambda x: (x[0] < 0, -abs(x[0])))],
        "alternatives": [{"between": k[0], "ambush": k[1], "dps_about": v} for k, v in list(ranking.items())[:4]], "notes": f.notes,
    }


if __name__ == "__main__":  # python -m poe2_assistant.combat 1:2.1 2:4.3 3:6.0   (Shades that dashed : % of the boss's life lost)
    import sys
    try:
        print(json.dumps(copies_from([(int(n), float(y)) for n, y in (x.replace(",", ".").split(":") for x in sys.argv[1:])])))
    except ValueError as e:
        sys.exit(str(e))
