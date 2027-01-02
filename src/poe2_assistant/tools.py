"""Tools the language model can call. The numbers always come from PoB.

Results are condensed (changes only, facts precomputed) so the model reads them reliably.
"""
import datetime
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

from . import analysis, combat, estimates, exchange, history, knowledge, pob, trade_link
from .plan import Plan, PlanError, checks as plan_checks, progress

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "analyse_build",
            "description": "Analysis of a Shadow build with reasons: which engine its damage lives on, what is missing for it, parts that contradict "
                           "each other, bottlenecks, item lines and passives that do nothing or even cost damage, and what would strengthen it. Use it for "
                           "'what does my build live on', 'what is wrong with my build', 'which mods are useless', 'where is the bottleneck'.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "simulate_fight",
            "description": "Plays a 60 second boss fight with this Shadow build including what Path of Building leaves out: Stealth, Ambush, Darkness, "
                           "Shade copies, Eclipse, Heavy Stun with the explosions of Engulfed, mana. Returns a damage range, the best order of skills found, what each mechanic adds and which "
                           "open question matters most. Use it for 'how much damage do I really do', 'in which order should I use my skills', "
                           "'what do my Shades or Eclipse add'. With item_nr it compares the fight with and without a pasted item instead, "
                           "with remove_passives and add_passives a change of the passive tree, always with the same order of skills on both "
                           "sides. Use it for passives Path of Building shows with 0 % (Ambush, Darkness, Shades, High Alert).",
            "parameters": {"type": "object", "properties": {
                "item_nr": {"type": "integer", "description": "Only to compare a pasted item: its number, e.g. 1 for [Item 1]"},
                "slot": {"type": "string", "description": "Only if the user names the slot ('Weapon 2', 'Ring 1'); otherwise all matching slots are compared"},
                "remove_passives": {"type": "array", "items": {"type": "string"}, "description": "Only to compare a tree change: exact names of allocated "
                                                                                                "passives to take out; what hangs on them goes too"},
                "add_passives": {"type": "array", "items": {"type": "string"}, "description": "Exact names of passives to add; the path is included"},
            }},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "look_up_mechanic",
            "description": "Knowledge base for the Shadow (Assassin, Infiltrator): how mechanics, skills, supports, passives, uniques and "
                           "dagger bases work and how they fit together (Darkness, Stealth, Ambush, Shades, Impale, Necrotic Poison, Bleeding, "
                           "Traps ...). Returns checked entries with formula, conditions, conflicts and status, and the exact game text. Use it "
                           "for every question on how something works, what combines, which dagger base or unique fits a mechanic, or what makes the class strong.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "English names of the mechanics, gems, passives or items in question, e.g. "
                                                               "'Lethal Venom Stacking Toxins' or 'Impale Blade Vortex'"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "estimate_mechanic",
            "description": "Own estimate, as a range, for Shadow mechanics Path of Building does not calculate. Results are in 'weapon hits' "
                           "(1 = one average hit of the weapon), not DPS. kinds: ambush (Darkness, Shades), darkness_income, impale, "
                           "blade_vortex, poison (also Lethal Venom), bleeding (also Crimson Assault). Leave out values you do not know.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["ambush", "darkness_income", "impale", "blade_vortex", "poison", "bleeding"]},
                    "darkness": {"type": "number", "description": "Darkness spent or maximum Darkness (default 30)"},
                    "darkness_effect_increased": {"type": "number", "description": "% increased amount of Darkness consumed"},
                    "shades": {"type": "number", "description": "ambush: Shades in reach, only if the user mentions Shades"},
                    "dark_torture": {"type": "boolean"},
                    "darkness_per_second": {"type": "number"},
                    "impales_per_second": {"type": "number"},
                    "applying_skill": {"type": "string", "description": "impale, blade_vortex: skill that Impales (default Whirling Blades)"},
                    "dual_wield": {"type": "boolean"},
                    "impale_magnitude_increased": {"type": "number"},
                    "additional_maximum_impales": {"type": "number"},
                    "additional_extractions": {"type": "number", "description": "additional Impales per extraction; 100 % chance = 1"},
                    "attacks_per_second": {"type": "number", "description": "of the weapon"},
                    "hit": {"type": "number", "description": "poison, bleeding: size of the hit in weapon hits (skill multiplier, e.g. 2.17)"},
                    "magnitude_increased": {"type": "number"},
                    "magnitude_more": {"type": "number"},
                    "duration_increased": {"type": "number", "description": "% increased duration, negative for reduced"},
                    "lethal_venom": {"type": "boolean"},
                    "crimson_assault": {"type": "boolean"},
                    "aggravated": {"type": "boolean"},
                    "seconds_between_hits": {"type": "number"},
                },
                "required": ["kind"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "build_overview",
            "description": "Returns class, level, stats (life, EHP, resistances, attributes), damage per skill, "
                           "equipped items and skill gems of the current character, calculated by Path of Building.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "craft_mods",
            "description": "Item crafting: which modifiers on a base type gain the most for this build (damage and defence), "
                           "with tier and required item level. Use for questions about crafting, essences or which mods "
                           "to aim for. Give a slot to use the base of the worn item there, or a base type. "
                           "Jewels: give the base (Ruby, Emerald, Sapphire, Diamond); the best jewel socket is used. "
                           "Flasks and charms are magic (one prefix, one suffix) and calculated while in use.",
            "parameters": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string", "description": "Gear slot, e.g. 'Helmet', 'Ring 1', 'Weapon 2'"},
                    "base": {"type": "string", "description": "Base type in English, e.g. 'Cinquedea' (optional)"},
                    "item_level": {"type": "integer", "description": "Item level of the base (default 82)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_item",
            "description": "Equips an item the user pasted in Path of Building as a trial and returns how damage, life, "
                           "EHP, resistances and attributes change compared to the current item. "
                           "For rings and one-handed weapons both slots are checked. "
                           "A jewel is tried in the jewel sockets of the passive tree instead (allocated ones and those "
                           "within a few points, path included).",
            "parameters": {
                "type": "object",
                "properties": {
                    "item_nr": {"type": "integer", "description": "Number of the pasted item, e.g. 1 for [Item 1]"},
                    "jewel_mods": {"type": "array", "items": {"type": "string"},
                                   "description": "Only when the user describes a jewel by its modifiers instead of pasting it: "
                                                  "the modifier lines in English game wording, e.g. "
                                                  "['14% increased Critical Damage Bonus']. A test jewel with these lines is compared."},
                    "slot": {"type": "string",
                             "description": "Only set this if the user explicitly names a slot "
                                            "('Weapon 1', 'Ring 2', 'Helmet' ...) or, for a jewel, a socket node id. "
                                            "Otherwise leave it out: then all matching slots are compared."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "suggest_passives",
            "description": "Calculates in Path of Building which unallocated passive nodes within reach give the most "
                           "damage per point and the most effective HP (EHP) per point, including the points needed for "
                           "the path to them. Use it for questions like 'where should I put my next points?'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "max_points": {"type": "integer",
                                   "description": "Maximum number of points per suggestion including the path "
                                                  "(default 4; the user's available points if they mention them)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "anoint_options",
            "description": "Which notable to anoint on the amulet (Allocates ...): rates every notable that can be anointed by damage and EHP, "
                           "with the distilled emotions it needs. Use for questions about anointing and when find_weak_spots reports an amulet without one.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "evaluate_passive",
            "description": "Calculates in Path of Building what one passive node does for this character. For an "
                           "unallocated node: the gain when allocating it including its path. For an allocated node: "
                           "the loss when removing it (respec), including nodes that are only connected through it. For Ambush, "
                           "Darkness, Shades and High Alert it adds the simulated fight.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Exact node name as in the passive tree, e.g. 'Moment of Truth'"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gem_level",
            "description": "Damage of a skill at higher levels of its skill gem (e.g. level 16 instead of 15), with the "
                           "character level each gem level needs. Use for questions about gem levels or level upgrades.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "description": "Skill name, e.g. 'Blade of Night'. Empty = main damage skill."},
                    "up_to_level": {"type": "integer", "description": "Highest gem level to try (default: current + 5, max 20)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "passive_respec",
            "description": "What every allocated passive is worth (loss when removed), which nodes PoB does not calculate "
                           "(Ambush, Darkness, Stealth, Shades ...), the best reachable targets per point, and a respec "
                           "suggestion that keeps the tree connected. Use for respec questions and full build reviews.",
            "parameters": {"type": "object", "properties": {
                "max_points": {"type": "integer", "description": "Longest path to a target in points (default 7)"},
                "enemy": {"type": "string", "enum": ["map", "boss"], "description": "map (default): normal enemies; boss: bossing"},
                "dps_weight": {"type": "number", "description": "Weight of damage (default 1)"},
                "ehp_weight": {"type": "number", "description": "Weight of EHP (default 1)"},
                "allow_ehp_loss": {"type": "boolean", "description": "Allow a lower EHP than now (default false)"}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stat_value",
            "description": "What a modifier would add to this build (damage, EHP, mana balance), e.g. '+50 to maximum Life' "
                           "or '10% increased Attack Speed'. Without lines a standard set of common stats is rated. "
                           "Use to decide which stats to look for on items.",
            "parameters": {"type": "object", "properties": {
                "lines": {"type": "array", "items": {"type": "string"},
                          "description": "Modifier lines in English game wording (optional)"}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "compare_bases",
            "description": "The same modifiers on every base type of a weapon or armour class, to pick the best base. "
                           "Without lines the modifiers of the item worn in the slot are used.",
            "parameters": {"type": "object", "properties": {
                "slot": {"type": "string", "description": "Gear slot, e.g. 'Weapon 2'"},
                "lines": {"type": "array", "items": {"type": "string"}, "description": "Modifier lines (optional)"},
                "quality": {"type": "integer", "description": "Item quality (default 20)"}},
                "required": ["slot"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "slot_minimums",
            "description": "What each equipped item carries: resistances and attributes the build would miss with that slot "
                           "empty, so a replacement must bring at least that much (minimum values for a trade search), "
                           "plus the life, EHP and damage the item gives. Use before suggesting an upgrade or trade "
                           "filters for a slot.",
            "parameters": {"type": "object", "properties": {
                "slot": {"type": "string", "description": "Gear slot, e.g. 'Belt' or 'Ring 2' (optional; all slots without)"}}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "trade_filter",
            "description": "Filter values for the player's own search on the trade site for one gear slot: item class, "
                           "maximum level and attribute requirements, minimum resistances and attributes so no gap "
                           "opens, what the worn item has that should be kept (life, movement speed, ...), and weights "
                           "for a weighted sum of the most valuable modifiers. The tool never searches the trade site.",
            "parameters": {"type": "object", "properties": {
                "slot": {"type": "string", "description": "Gear slot, e.g. 'Boots', 'Ring 2', 'Weapon 1'"}},
                "required": ["slot"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "gem_options",
            "description": "Calculates in Path of Building how much each current support gem of a skill is worth, which "
                           "other support gems would add the most damage, and the best swap for the weakest support. "
                           "Takes about half a minute.",
            "parameters": {
                "type": "object",
                "properties": {
                    "total_support_sockets": {"type": "integer", "description": "Only when the skill gets more support sockets (3rd from a Lesser, 4th from a Greater, 5th from a Perfect Jeweller's Orb; at most 5): the best combination of supports for that many sockets is calculated together."},
                    "max_tier": {"type": "integer", "description": "Only consider supports up to this gem tier (e.g. 5 for uncut supports of tier 1-5). Optional."},
                    "skill": {"type": "string",
                              "description": "Skill gem name, e.g. 'Blade of Night'. Leave out for the main damage skill."},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_weak_spots",
            "description": "Lists facts from the build that point to upgrades: resistances below maximum, missing "
                           "attributes, empty equipment slots, the items with the oldest (lowest level) base types, and "
                           "the level and attribute limits for trade searches. Use it when making or reviewing an upgrade plan.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "show_plan",
            "description": "Shows the character's saved upgrade plan in order, with progress for entries that have a "
                           "measurable target (checked against the current build).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_plan_entry",
            "description": "Adds an upgrade to the character's saved plan. Only add what the user asked for or agreed to. "
                           "Put numbers in 'gain' only if they come from a tool result.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Short title, e.g. 'Better off-hand dagger'"},
                    "slot": {"type": "string", "description": "Equipment slot if it is an item upgrade, e.g. 'Weapon 2'"},
                    "reason": {"type": "string", "description": "Why, in one sentence"},
                    "gain": {"type": "string", "description": "Measured gain from a tool result, e.g. '+14.1 % DPS (Hit and Run)'"},
                    "stat": {"type": "string", "description": "Optional measurable target: a stat name from build_overview "
                                                             "(e.g. 'ColdResist', 'Life', 'TotalEHP') or 'MainSkillDPS'"},
                    "target": {"type": "number", "description": "Absolute target value for 'stat', above the current value "
                                                               "(reached when the stat is at least this). Not a percentage gain."},
                    "search_hints": {"type": "array", "items": {"type": "string"},
                                     "description": "What to look for when searching, e.g. filters for the trade site"},
                    "test_item": {"type": "string", "description": "Optional: the example item text (as copied in game) the gain "
                                                                     "was calculated with; then the entry can be recalculated later"},
                    "position": {"type": "integer", "description": "Place in the order (1 = first). Default: last"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_plan_entry",
            "description": "Changes a plan entry: mark it done or open again, move it, or change its text or target.",
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "description": "Entry id, as shown by show_plan (#id)"},
                    "status": {"type": "string", "enum": ["open", "done"]},
                    "position": {"type": "integer", "description": "New place in the order (1 = first)"},
                    "title": {"type": "string"},
                    "slot": {"type": "string"},
                    "reason": {"type": "string"},
                    "gain": {"type": "string"},
                    "stat": {"type": "string"},
                    "target": {"type": "number"},
                    "search_hints": {"type": "array", "items": {"type": "string"}},
                    "test_item": {"type": "string", "description": "Example item text for recalculate_plan_entry"},
                },
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recalculate_plan_entry",
            "description": "Compares a plan entry's test item with the CURRENT build and stores the new damage, EHP and "
                           "resistance numbers on the entry. Use it when show_plan says the build has changed. Needs an "
                           "entry with a slot and a test_item.",
            "parameters": {"type": "object", "properties": {"id": {"type": "integer", "description": "Entry id"}},
                           "required": ["id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remove_plan_entry",
            "description": "Deletes an entry from the plan. Only when the user asks for it; to finish an entry use update_plan_entry with status 'done'.",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "integer", "description": "Entry id (#id)"}},
                "required": ["id"],
            },
        },
    },
]

# Smaller changes are rounding noise
MIN_DELTA = 0.05
RES = ("FireResist", "ColdResist", "LightningResist", "ChaosResist")


def _stat_changes(before: dict, after: dict) -> dict:
    res = {}
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(b - a) >= MIN_DELTA:
            res[k] = {"before": a, "after": b, "diff": round(b - a, 1)}
    return res


def mana_balance(m: dict | None, now: dict | None = None) -> dict | None:
    """Mana per second while attacking with the main skill, and how long the pool lasts.
    m and now: {"cost", "regen", "leech", "pool"} after and before a change."""
    if not m or not m.get("cost"):
        return None

    def of(x: dict) -> tuple[float, float | None]:
        balance = round(x["regen"] + x["leech"] - x["cost"], 1)
        return balance, round(x["pool"] / -balance, 1) if balance < 0 else None

    def text(balance: float, seconds: float | None) -> str:
        return f"{balance:+g} per second, " + (f"empty after {seconds:g} s" if seconds is not None else "never runs out")
    balance, seconds = of(m)
    out = {"per_second": balance, "empty_after_seconds": seconds,
           "summary": f"Mana while attacking: regeneration {m['regen']:g} + leech {m['leech']:g} - cost {m['cost']:g} = {text(balance, seconds)}"}
    if now and now.get("cost"):
        out["before"] = dict(zip(("per_second", "empty_after_seconds"), of(now)))
        out["summary"] += f" (now: {text(*of(now))})"
    return out


def _mana_of(stats: dict) -> dict:
    return {k: stats.get(s) or 0 for k, s in (("cost", "ManaPerSecondCost"), ("regen", "ManaRegenRecovery"), ("leech", "ManaLeechGainRate"), ("pool", "Mana"))}


def _mana_change(n: dict, now: dict | None) -> str | None:
    """The mana line of a suggestion, only if it changes the balance."""
    m = mana_balance(n.get("mana"), now)
    return m["summary"] if m and m.get("before") and abs(m["per_second"] - m["before"]["per_second"]) >= 0.5 else None


ATTRIBUTE_NAMES = {"Str": "Strength", "Dex": "Dexterity", "Int": "Intelligence"}


def attribute_swap(s: dict | None) -> dict | None:
    """Missing attributes that "+5" attribute passives can cover when switched to another attribute."""
    if not s or not s.get("points"):
        return None
    moves = [{"from": ATTRIBUTE_NAMES[x["from"]], "to": ATTRIBUTE_NAMES[x["to"]], "points": x["points"]} for x in s["moves"]]
    n = s["points"]
    text = f"switch {n} attribute passive{'s' if n != 1 else ''} (" + ", ".join(f"{x['points']} from {x['from']} to {x['to']}" for x in moves) + ")"
    left = {k: round(v, 1) for k, v in (s.get("stillMissing") or {}).items() if v > 0}
    return {"points": n, "moves": moves, "enough": s["enough"],
            "summary": f"Usable: {text}" if s["enough"] else f"Not enough even if you {text}: still missing "
                       + ", ".join(f"{v:g} {ATTRIBUTE_NAMES[k]}" for k, v in left.items())}


def _dps_changes(before: dict, after: dict) -> dict:
    res = {}
    for skill in sorted(set(before) | set(after)):
        a = before.get(skill, {}).get("dps", 0)
        b = after.get(skill, {}).get("dps", 0)
        res[skill] = {"before": a, "after": b, "percent": round((b / a - 1) * 100, 1) if a else None}
    return res


def main_damage_skill(selected: str | None, dps: dict) -> str | None:
    """The skill whose damage counts. If the skill selected in PoB deals no damage (e.g. a buff),
    the strongest damage skill is used instead."""
    if selected in dps or not dps:
        return selected
    return max(dps, key=lambda s: dps[s]["dps"])


def condense_overview(r: dict) -> dict:
    if "error" in r:
        return r
    out = dict(r)
    main = main_damage_skill(r.get("mainSkill"), r.get("dps") or {})
    out.pop("mainSkill", None)
    out["main_damage_skill"] = main
    out["main_damage_skill_dps"] = (r.get("dps") or {}).get(main, {}).get("dps")
    if main != r.get("mainSkill"):
        out["skill_selected_in_pob_deals_no_damage"] = r.get("mainSkill")
    mech = out.get("mechanicsNotCalculated") or []
    if mech:
        out["mechanics_not_calculated"] = [
            f"{m['mechanic']} (used by {', '.join(m['usedBy'])})"
            + (f"; PoB's setting '{m['pobSetting']}' is on" if m.get("settingOn") else
               f"; PoB's setting '{m['pobSetting']}' changes main skill damage by {m['dpsPercentWithSetting']:+.1f} %"
               if m.get("pobSetting") else "; PoB has no setting for it")
            for m in mech]
        out["mechanics_note"] = ("PoB does not calculate these mechanics, or only partly, so the build's real damage is "
                                 "higher than PoB's number. Nodes, gems and items that feed them show too little value. "
                                 "The tool has no estimate of how much: name the mechanic, do not guess a number.")
        stealth = next((m for m in mech if m["mechanic"] in ("Ambush", "Stealth") and m.get("pobSetting")), None)
        if stealth and (stealth.get("settingOn") or stealth.get("dpsPercentWithSetting")):
            out["stealth_setting_note"] = (
                f"With '{stealth['pobSetting']}' on, PoB gives the Ambush and Stealth bonuses to every hit, although in game only attacks out of "
                "Stealth get them: " + ("it is on in this build, so PoB's damage is too high for steady attacks."
                                        if stealth.get("settingOn") else "that number is not steady damage. Ambush and Stealth share the setting: do not add them up."))
    crit = next((c for c in out.get("config") or [] if c.get("setByAssistant")), None)
    if crit:
        out["assistant_assumption"] = (
            f"'Have you Crit Recently?' is switched on: {crit['setByAssistant']['critChance']} % crit chance at "
            f"{crit['setByAssistant']['hitsPerSecond']} hits per second leaves a 4-second gap without a crit only "
            f"{crit['setByAssistant']['noCritIn4sPercent']} % of the time, so bonuses for 'no Critical Hit recently' are not counted. "
            "All damage numbers of the tool use this; PoB's own window shows more.")
    return out


# Modifiers that players look for at any tier (own judgement, not from the game's data)
SOUGHT = re.compile(r"to Spirit|to Level of all|increased Movement Speed", re.I)


def _top(m: dict) -> bool:
    """A modifier is "top" if it has the best tier this item level allows, or tier 1-2."""
    return bool(m.get("tier")) and (m["tier"] <= 2 or m["tier"] == m.get("bestTier"))


def price_mods(a: dict) -> dict:
    """The modifiers that probably make the price of an item, and the tiers of all. Exiled Exchange 2 itself
    ticks only life and resistances of a rare item; web/ee2-embed.js ticks tier 1-2 as well, the player has to tick the rest."""
    if not a or "error" in a:
        return {"modifiers": [], "tiers": []}
    return {"tiers": [{"lines": m["lines"], "tier": m.get("tier")} for m in a.get("modifiers") or []],
            "modifiers": [{"text": " / ".join(m["lines"]), "tier": m.get("tier"), "tiers": m.get("tiers")}
                          for m in a.get("modifiers") or [] if _top(m) or SOUGHT.search(" ".join(m["lines"]))]}


def appraisal_summary(a: dict, comparison: dict) -> dict:
    """Is the item worth using, crafting on or selling? Facts from PoB; no prices (no trade searches)."""
    if not a or "error" in a:
        return {"error": (a or {}).get("error", "no appraisal")}
    opts = [o for o in comparison.get("options") or [] if "error" not in o]
    best = opts[0] if opts else {}
    dps, ehp = best.get("main_skill_damage_percent") or 0, best.get("ehp_percent") or 0
    mods = a.get("modifiers") or []
    top = [m for m in mods if _top(m)]
    weak = sorted((m for m in mods if m.get("tier") and m.get("bestTier")),
                  key=lambda m: -(m["tier"] - m["bestTier"]))
    weakest = weak[0] if weak and weak[0]["tier"] > weak[0]["bestTier"] else None
    open_slots = (a.get("openPrefixes") or 0) + (a.get("openSuffixes") or 0)
    crafts = [o for o in a.get("craftOptions") or [] if o["dpsPercent"] > 0 or o["ehpPercent"] > 0]
    use = dps >= 1 or ehp >= 1
    craft = bool(a.get("craftable")) and (open_slots > 0 and bool(crafts) or weakest is not None)
    sell = len(top) >= 2 and not use
    # Ready-made sentences: the model otherwise tends to skip crafting and selling
    if not a.get("craftable"):
        craft_text = "Crafting: not possible (" + ("corrupted" if a.get("corrupted") else "sanctified" if a.get("sanctified") else "not rare or magic") + ")."
    elif open_slots and crafts:
        c0 = crafts[0]
        craft_text = (f"Crafting: {a.get('openPrefixes')} free prefix, {a.get('openSuffixes')} free suffix; best addition "
                      f"'{' / '.join(c0['lines'])}' ({c0['type']}) would add {c0['dpsPercent']:+.1f} % damage, {c0['ehpPercent']:+.1f} % EHP.")
    elif weakest:
        craft_text = (f"Crafting: no free slot; weakest modifier '{' / '.join(weakest['lines'])}' is tier {weakest['tier']} "
                      f"(tier {weakest['bestTier']} possible) and could be replaced.")
    else:
        craft_text = "Crafting: little to gain (no free slot, modifiers already at their best tier)."
    sell_text = (f"Selling: {len(top)} top-tier modifiers; " + ("worth checking the price on the trade site." if sell else
                 "better used than sold." if use else "probably worth little (estimate)."))
    return {
        "summary": f"Use: {'yes' if use else 'no gain for this build'}. {craft_text} {sell_text}",
        "rarity": a.get("rarity"), "item_level": a.get("ilvl"), "slot": a.get("slot"),
        "corrupted": a.get("corrupted"), "sanctified": a.get("sanctified"), "craftable": a.get("craftable"),
        "modifiers": [{"text": " / ".join(m["lines"]), "type": m["type"], "tier": m.get("tier"), "tiers": m.get("tiers"),
                       "best_tier_at_item_level": m.get("bestTier"), "source": m.get("source")} for m in mods],
        "implicit_lines": a.get("implicitLines") or [], "unknown_lines": a.get("unknownLines") or [],
        "prefixes": a.get("prefixes"), "suffixes": a.get("suffixes"), "limit": a.get("limit"),
        "open_prefixes": a.get("openPrefixes"), "open_suffixes": a.get("openSuffixes"),
        "top_tier_modifiers": len(top),
        "weakest_modifier": ({"text": " / ".join(weakest["lines"]), "type": weakest["type"], "tier": weakest["tier"],
                              "best_tier_at_item_level": weakest["bestTier"]} if weakest else None),
        "best_crafts": [{"modifier": " / ".join(o["lines"]), "type": o["type"], "tier": o["tier"],
                         "main_skill_damage_percent": o["dpsPercent"], "ehp_percent": o["ehpPercent"],
                         **({"essences": o["essences"]} if o.get("essences") else {})} for o in crafts[:5]],
        "verdict": {"use": use, "craft": craft, "sell_check": sell},
        "note": "Use: the item gains at least 1 % damage or EHP for you. Craft: free modifier slots with a gain, or a "
                "modifier below the best tier its item level allows. Sell check: at least two top-tier modifiers but no "
                "gain for you; prices are not known to the tool, the player checks them on the trade site. "
                "Crafting gains assume a middle roll; chances are unknown (PoB has no roll weights).",
    }


def condense_slot_needs(r: dict, endgame: bool) -> dict:
    """Per slot: minimum resistances and attributes a replacement needs, and what the worn item gives."""
    if "error" in r:
        return r
    now = r["now"]

    def pct(a, b):
        return round((a / b - 1) * 100, 1) if b else 0.0

    slots = []
    for s in r.get("slots") or []:
        item = s.get("item") or {}
        entry = {"slot": s["slot"], "item": f"{item.get('name')}, {item.get('base')}".strip(", ")}
        w = s.get("without")
        if not w:
            entry["error"] = s.get("error")
            slots.append(entry)
            continue
        res = w["resistances"]
        needs = [f"{k} resistance +{res[k]['missing']:g} %" for k in ("Fire", "Cold", "Lightning") if res[k]["missing"] > 0]
        extra = res["Chaos"]["missing"] - now["resistances"]["Chaos"]["missing"]
        if endgame and res["Chaos"]["missing"] > 0:
            needs.append(f"Chaos resistance +{res['Chaos']['missing']:g} % to reach the maximum"
                         + (f" (+{extra:g} % only to keep today's value)" if extra > 0 else ""))
        elif extra > 0:
            needs.append(f"Chaos resistance +{extra:g} % to keep today's value")
        entry["replacement_needs"] = needs or ["no resistances: the others stay at their maximum"]
        attrs = {k: v["missing"] for k, v in w["attributes"].items() if v["missing"] > 0}
        if attrs:
            entry["attributes_missing_without_it"] = attrs
            swap = attribute_swap(s.get("attributeSwap"))
            if swap:
                entry["attributes_instead"] = swap["summary"]
        entry["overcap_left_without_it"] = {k: res[k]["overcap"] for k in ("Fire", "Cold", "Lightning")}
        entry["without_it"] = (f"life {round(w['life'] - now['life'], 1):+g}, EHP {pct(w['ehp'], now['ehp']):+.1f} %, "
                               f"main skill damage {pct(w['dps'], now['dps']):+.1f} %")
        slots.append(entry)
    return {
        "main_skill": r.get("mainSkill"),
        "slots": slots,
        "note": ("replacement_needs are minimums with the slot empty: a replacement must bring at least these "
                 "resistances, or another item must make up the gap. Its own attribute requirements come on top of "
                 "attributes_missing_without_it. without_it is what the build loses with the slot empty (life, EHP, damage)."),
    }


def trade_stat(text: str) -> str:
    """A modifier line as the trade site names it: every number and roll range becomes '#'."""
    t = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", "#", text)
    return re.sub(r"\d+(?:\.\d+)?", "#", t)


def _upper_value(text: str) -> float | None:
    """The best roll of a modifier line: the mean of the upper bounds of its ranges (or of its numbers)."""
    ranges = re.findall(r"\((-?[\d.]+)-(-?[\d.]+)\)", text)
    vals = [float(b) for _, b in ranges] or [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    return sum(vals) / len(vals) if vals else None


# What the worn item has and a replacement should keep (pseudo stats of the trade site count every source)
KEEP = (
    (re.compile(r"^\+(\d+) to maximum Life$"), "+# total maximum Life"),
    (re.compile(r"^\+(\d+) to maximum Energy Shield$"), "+# total maximum Energy Shield"),
    (re.compile(r"^(\d+)% increased Movement Speed$"), "#% increased Movement Speed"),
    (re.compile(r"^\+(\d+) to Spirit$"), "+# to Spirit"),
)


ELEMENTAL = re.compile(r"Fire|Cold|Lightning|Elemental", re.I)


def trade_weights(craft: tuple[dict, dict] | None, chaos_missing: float, mana_short: bool, top: int = 8) -> dict:
    """Weights for the trade site's weighted sum, from PoB's value of every modifier that can roll on the base
    (best tier at the item level): one sum for damage, one for defence (EHP). Gain per point of the best roll;
    weight 1 = the most valuable modifier per point.
    Left out: elemental resistances (they only count up to the maximum, which the minimum values cover),
    chaos resistance at its maximum, and damage taken from mana while the main skill already lacks mana
    (PoB counts the mana pool as a buffer that is rarely full in a fight)."""
    if not craft:
        return {}
    mods, r = craft
    if "error" in mods or "error" in r:
        return {}
    groups = {g["key"]: g for g in mods.get("groups") or []}
    left_out = []
    cands = {"damage": {}, "defence": {}}
    for x in r.get("ranking") or []:
        g = groups.get(x["key"])
        tier = g and next((t for t in g["tiers"] if t["id"] == x["id"]), None)
        if not tier:
            continue
        text = tier["lines"][0]
        stat, best = trade_stat(text), _upper_value(text)
        if not best:
            continue
        joined = " ".join(tier["lines"])
        if "Resistance" in joined and ELEMENTAL.search(joined):
            continue  # also hybrids such as "Cold and Chaos": their elemental part would dominate the weight
        if "Chaos Resistance" in joined and chaos_missing <= 0:
            continue
        if "taken from Mana before Life" in joined and mana_short:
            left_out.append(stat)
            continue
        for kind, gain in (("damage", x["dpsPercent"]), ("defence", x["ehpPercent"])):
            if gain > 0:
                per = gain / best
                old = cands[kind].get(stat)
                if not old or per > old["per"]:
                    cands[kind][stat] = {"stat": stat, "per": per, "best": best, "gain": gain, "affix": g.get("type"), "best_roll": " / ".join(tier["lines"]),
                                         "gain_at_best_roll": f"{'damage' if kind == 'damage' else 'EHP'} {gain:+.1f} %"}
    out = {}
    for kind, c in cands.items():
        rows = sorted(c.values(), key=lambda v: -v["per"])[:top]
        if rows:
            best = rows[0]["per"]
            out[f"weighted_sum_{kind}"] = [{"stat": v["stat"], "weight": round(v["per"] / best, 2), "best_roll": v["best_roll"],
                                            "gain_at_best_roll": v["gain_at_best_roll"],
                                            "best": v["best"], "gain": v["gain"], "affix": v["affix"]} for v in rows]
    if left_out:
        out["left_out_of_weights"] = [f"{st}: the main skill already lacks mana, so damage taken from mana is not "
                                      "reliable (PoB counts the full mana pool)" for st in dict.fromkeys(left_out)]
    return out


def condense_trade_filter(needs: dict, craft: tuple[dict, dict] | None, level: int, endgame: bool) -> dict:
    """Filter values for a trade search in one slot. Only numbers from PoB; the player searches by hand."""
    if "error" in needs:
        return needs
    if not needs.get("slots"):
        return {"error": "Nothing is equipped in this slot. Use slot_minimums for the whole build, or compare_item."}
    s, now = needs["slots"][0], needs["now"]
    w = s["without"]
    required, pseudo = [], []
    for k in ("Fire", "Cold", "Lightning"):
        miss = w["resistances"][k]["missing"]
        if miss > 0:
            gap = now["resistances"][k]["missing"]  # missing already today, with the worn item
            pseudo.append({"stat": f"+#% total to {k} Resistance", "min": miss, "why": "missing with the slot empty",
                           **({"missing_today": gap} if gap > 0 else {})})
    chaos_share = w["resistances"]["Chaos"]["missing"] - now["resistances"]["Chaos"]["missing"]
    if chaos_share > 0:
        pseudo.append({"stat": "+#% total to Chaos Resistance", "min": chaos_share,
                       "why": "keeps today's chaos resistance" + ("; more is welcome in the endgame" if endgame else "")})
    names = {"Str": "Strength", "Dex": "Dexterity", "Int": "Intelligence"}
    for a, v in w["attributes"].items():
        if v["missing"] > 0:
            pseudo.append({"stat": f"+# total to {names[a]}", "min": v["missing"], "why": "other items need it"})
    if (w.get("spiritUnreserved") or 0) < 0:
        required.append({"stat": "+# to Spirit", "min": -w["spiritUnreserved"], "why": "reserved skills need it"})
    keep, runes = [], []
    for line in s.get("lines") or []:
        if line["kind"] == "rune":
            runes.append(line["text"])
            continue
        for rx, stat in KEEP:
            m = rx.match(line["text"])
            if m:
                keep.append({"stat": stat, "min": int(m.group(1)), "why": f"the worn item has {line['text']}"})
    # Keep: one entry per stat (an item can have the same stat twice, e.g. implicit and explicit)
    merged = {}
    for k in keep:
        if k["stat"] in merged:
            merged[k["stat"]]["min"] += k["min"]
        else:
            merged[k["stat"]] = dict(k)
    only_leech = []
    for kind, rate in sorted((s.get("leechOnlyHere") or {}).items()):
        lines = [x for x in s.get("lines") or [] if re.search(rf"leech.* as {kind}\b", x["text"], re.I)]
        on_item = [x["text"] for x in lines if x["kind"] != "rune"]
        only_leech.append({"kind": kind, "per_second": rate, "lines": [x["text"] for x in lines], "in_rune": not on_item})
        for text in on_item:
            value = re.search(r"\d+(?:\.\d+)?", text)
            merged[trade_stat(text)] = {"stat": trade_stat(text), "min": int(float(value.group())) if value else 1,
                                        "why": f"the worn item is your only source of {kind} leech"}
    weighted = trade_weights(craft, chaos_missing=now["resistances"]["Chaos"]["missing"],
                             mana_short=(now.get("manaShortPerSecond") or 0) > 0)
    item = s.get("item") or {}
    if item.get("physicalDps"):
        # Weapons: the trade site has a weapon filter for physical damage per second
        merged["pDPS"] = {"stat": "Physical DPS (weapon filter)", "min": item["physicalDps"], "why": "the worn weapon's"}
    return {
        "slot": s["slot"],
        "item_class": s.get("itemClass"),
        "trade_category": s.get("tradeCategory"),
        "base_needs": s.get("baseNeeds") or [],  # attributes the worn base requires
        "can_have_rarity": any(trade_stat(line) == trade_link.RARITY for g in ((craft or [{}])[0].get("groups") or [])
                               for tier in g["tiers"] for line in tier["lines"]),
        "worn_item": item.get("name") or item.get("base"),
        "requirements": {"max_level": level,
                         **{f"max_{names[a].lower()}": int(v["value"]) for a, v in w["attributes"].items()}},
        "minimum_values": required + pseudo,
        **({"attribute_swap": swap} if (swap := attribute_swap(s.get("attributeSwap"))) else {}),
        "keep_from_worn_item": list(merged.values()),
        **({"runes_on_worn_item": runes} if runes else {}),
        **({"only_source_of_leech": only_leech,
            "leech_warning": " ".join(f"The worn item is the only source of {x['kind']} leech ({x['per_second']:g} per second while hitting, "
                                      f"{'from a rune that can be socketed again' if x['in_rune'] else 'lost without the same line on the new item'})."
                                      for x in only_leech)} if only_leech else {}),
        **weighted,
        "note": ("For the player's own search on the trade site; the tool never searches there. Pseudo stats ('total') "
                 "count every source on the item. Minimum values close the gap the swap would open; requirements are the "
                 "attributes with the slot empty. Runes come off with the worn item and can be socketed again. "
                 "Weighted sums (one for damage, one for defence): weight 1 is the most valuable modifier per point; set "
                 "the sum's minimum yourself."),
    }


def is_endgame(ov: dict) -> bool:
    """Endgame: PoB's resistance penalty is at its endgame value. PoB lists only settings that differ from
    the default, and the default is Endgame, so a build without that entry is in the endgame. Without any
    settings (an unusual build), character level 65 counts as endgame."""
    for c in ov.get("config") or []:
        if c.get("label", "").startswith("Elemental Resistance penalty"):
            return "Endgame" in str(c.get("value"))
    return bool(ov.get("config")) or (ov.get("level") or 0) >= 65


def chaos_status(ov: dict) -> dict | None:
    """Chaos resistance against its maximum, and whether the chaos max hit is the lowest of all types."""
    s = ov.get("stats") or {}
    cur, miss = s.get("ChaosResist"), s.get("MissingChaosResist")
    if cur is None:
        return None
    hits = {k.removesuffix("MaximumHitTaken"): s.get(k) for k in
            ("PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken")
            if s.get(k) is not None}
    lowest = min(hits, key=hits.get) if hits else None
    return {"current": cur, "max": cur + (miss or 0), "missing": miss or 0,
            "chaos_max_hit": hits.get("Chaos"), "chaos_max_hit_is_lowest": lowest == "Chaos"}


def condense_respec(r: dict) -> dict:
    if "error" in r:
        return r
    unmodeled = sorted({v["name"] for v in r.get("notCalculatedByPoB") or []})
    return {
        "main_skill": r.get("mainSkill"),
        "least_valuable_allocated": [f"{v['name']}: DPS {v['dpsPercentIfRemoved']:+.1f} %, EHP {v['ehpPercentIfRemoved']:+.1f} %"
                                     + (f", mana balance {-v['manaGapChangeIfRemoved']:+.1f}/s"
                                        if abs(v.get("manaGapChangeIfRemoved") or 0) >= 0.05 else "")
                                     + (f", chaos resistance {v['chaosResistIfRemoved']:+g} %" if v.get("chaosResistIfRemoved") else "")
                                     + " if removed"
                                     + (f" ({v['points']} points with what hangs on it)" if v["points"] > 1 else "")
                                     for v in r.get("leastValuable") or []],
        "not_calculated_by_pob": unmodeled,
        "rated_against": "normal enemies" if r.get("enemy") == "map" else "the build's own enemy settings (boss)",
        "best_targets_per_point": [f"{t['name']}: {t['points']} points, DPS {t['dpsPercent']:+.1f} %, EHP {t['ehpPercent']:+.1f} %"
                                   + (f", chaos resistance {t['change']['ChaosResist']:+g} %" if (t.get("change") or {}).get("ChaosResist") else "")
                                   + (f" (against a boss: DPS {t['bossDpsPercent']:+.1f} %)" if t.get("bossDpsPercent") is not None
                                      and abs(t["bossDpsPercent"] - t["dpsPercent"]) >= 0.5 else "")
                                   + "".join(f" ({condition_text(c)})" for c in t.get("conditions") or []
                                             if not (t.get("unreliableWithManaShortage") and c.get("kind") == "manaShort"))
                                   + (" (takes damage from mana first; with the mana balance below zero the EHP gain is "
                                      "not reliable, so it is left out of the respec)" if t.get("unreliableWithManaShortage") else "")
                                   for t in r.get("bestTargets") or []],
        "respec_suggestion": {k: ([{"name": a["name"], "points": a["points"],
                                    **({"conditions": _conditions(a)} if a.get("conditions") else {})} for a in v]
                                  if k == "add" else v)
                              for k, v in (r.get("respec") or {}).items() if k != "tried"}
        if (r.get("respec") or {}).get("add") else
        "None: no point can be moved for a gain without costing noticeable damage, EHP or mana. Say so; do not make up a respec.",
        "mana_balance_per_second": r.get("manaBalance"),
        "note": "Nodes in not_calculated_by_pob show 0 % because PoB does not model their mechanic (Ambush, Darkness, "
                "Stealth, Shades, Jagged Edge shards, High Alert, Impale). They are often the core of a build: never recommend "
                "removing them for being worthless. Values already assume 'Crit Recently' where the build crits often "
                "(see assistant_assumption in build_overview), so 'no Critical Hit recently' bonuses count as 0. The respec keeps the tree connected; quest reward nodes are not counted as points. "
                "The mana balance counts regeneration and leech against the cost of the main skill, so it only holds while hitting. The respec never "
                "pushes it below zero, or, if it already is, makes it worse by more than 1 per second.",
    }


def condense_craft(mods: dict, r: dict) -> dict:
    """The modifiers worth crafting on a base: best tier at the item level, by damage and by defence."""
    if "error" in r:
        return r
    groups = {g["key"]: g for g in mods["groups"]}

    def line(x):
        g = groups[x["key"]]
        t = next(t for t in g["tiers"] if t["id"] == x["id"])
        d = x["delta"]
        res = {k.removesuffix("Resist"): v for k, v in d.items() if k in ("FireResist", "ColdResist", "LightningResist", "ChaosResist")}
        return {"modifier": " / ".join(t["lines"]), "type": g["type"], "source": g["source"] + (f" (essence: {', '.join(t['essences'])})" if t.get("essences") else ""),
                "tier": t["tier"], "needs_item_level": t["level"],
                "main_skill_damage_percent": x["dpsPercent"], "ehp_percent": x["ehpPercent"],
                **({"life": d["Life"]} if "Life" in d else {}), **({"resistances": res} if res else {})}
    rk = r.get("ranking") or []
    dmg = sorted((x for x in rk if x["dpsPercent"] > 0), key=lambda x: -x["dpsPercent"])[:8]
    dfn = sorted((x for x in rk if x["ehpPercent"] > 0 or "Life" in x["delta"]), key=lambda x: -x["ehpPercent"])[:6]
    runes = r.get("runeRanking") or []
    rune_text = {o["name"]: " / ".join(o["lines"]) for o in r.get("runeOptions") or []}

    def rune(x):
        return {"name": x["name"], "effect": rune_text.get(x["name"], ""),
                "main_skill_damage_percent": x["dpsPercent"], "ehp_percent": x["ehpPercent"]}
    return {
        "base": r["base"], "item_level": r["ilvl"], "slot": r["slot"], "main_skill": r.get("mainSkill"),
        "best_for_damage": [line(x) for x in dmg],
        "best_for_defence": [line(x) for x in dfn],
        **({"max_sockets": r.get("sockets"),
            "best_runes_for_damage": [rune(x) for x in sorted((x for x in runes if x["dpsPercent"] > 0), key=lambda x: -x["dpsPercent"])[:5]],
            "best_runes_for_defence": [rune(x) for x in sorted((x for x in runes if x["ehpPercent"] > 0), key=lambda x: -x["ehpPercent"])[:3]]}
           if runes else {}),
        "note": "Each modifier's gain is measured alone on an otherwise empty item of this base, with the highest roll. "
                "Max. 3 prefixes and 3 suffixes. PoB has no roll chances: say what to aim for, not how likely it is.",
    }


def best_only(out: dict) -> dict:
    """Keeps all details only for the best slot; the others become one line each.

    The model otherwise often quotes a worse slot (e.g. Weapon 1 because it sounds like the main weapon).
    """
    opts = out.get("options") or []
    if len(opts) > 1:
        out["options"] = opts[:1]
        out["other_slots_worse"] = [f"{o['slot']}: {o.get('main_skill_damage_summary')}" for o in opts[1:]]
    return out


def condense_jewel(r: dict) -> dict:
    if "error" in r:
        return r
    opts = []
    for o in r.get("options") or []:
        if "error" in o:
            opts.append(f"Socket near {o.get('near')} (node {o['nodeId']}): {o['error']}")
            continue
        where = (f"Socket near {o.get('near')} (node {o['nodeId']}, "
                 + ("already allocated" if o["allocated"] else f"{o['points']} point{'s' if o['points'] != 1 else ''} for the path")
                 + (f", replaces {o['replaces']['name']}" if o.get("replaces") else ", empty" if o["allocated"] else "") + ")")
        line = f"{where}: DPS {o['dpsPercent']:+.1f} %, EHP {o['ehpPercent']:+.1f} %"
        if not o["allocated"]:
            line += f" (jewel alone: DPS {o['jewelDpsPercent']:+.1f} %, EHP {o['jewelEhpPercent']:+.1f} %)"
        opts.append(line)
    return {
        "kind": "jewel",
        "item": r.get("item"),
        "main_skill": r.get("mainSkill"),
        "lines_not_calculated": r.get("unsupportedLines") or [],
        "sockets_best_first": opts,
        "note": f"PoB's exact values for jewel sockets in the passive tree (no upper bound, no estimate). Unallocated sockets up "
                f"to {r.get('maxPoints')} points away are included; their numbers include the passives on the path. A socket that "
                "costs points competes with normal passives: compare with suggest_passives (gain per point) before recommending it.",
    }


def condense_comparison(r: dict) -> dict:
    if r.get("kind") == "jewel":
        return condense_jewel(r)
    if "error" in r:
        return r
    before = r["before"]
    main = main_damage_skill(r.get("mainSkill"), before["dps"])
    out = {
        "item": r["item"],
        "main_skill": main,
        "requirements": r.get("requirements"),
        "attributes_now": {k: before["stats"].get(k) for k in ("Str", "Dex", "Int")},
        "lines_not_calculated": r.get("unsupportedLines") or [],
        "options": [],
    }
    for o in r["options"]:
        if "error" in o:
            out["options"].append(o)
            continue
        after = o["stats"]
        stats = _stat_changes(before["stats"], after)
        for k in RES:  # resistances are listed separately, always with before/after
            stats.pop(k, None)
            stats.pop("Missing" + k, None)
        below_max = [f"{k.removesuffix('Resist')} {after.get(k)} % (missing {after.get('Missing' + k)})"
                     for k in RES if (after.get("Missing" + k) or 0) > 0]
        missing_attr = {a: after.get("Req" + a, 0) - after.get(a, 0) for a in ("Str", "Dex", "Int")
                        if (after.get("Req" + a) or 0) > (after.get(a) or 0)}
        damage = _dps_changes(before["dps"], o["dps"])
        m = damage.get(main)
        out["options"].append({
            "slot": o["slot"],
            "replaces": o["replaces"],
            "all_attribute_requirements_met": not missing_attr,
            "missing_attributes": missing_attr,
            **({"attribute_swap": swap} if (swap := attribute_swap(o.get("attributeSwap"))) else {}),
            **({"mana_balance": mana} if (mana := mana_balance(_mana_of(after), _mana_of(before["stats"]))) else {}),
            "main_skill_damage_percent": m["percent"] if m else None,
            "ehp_percent": (round((after["TotalEHP"] / before["stats"]["TotalEHP"] - 1) * 100, 1)
                            if after.get("TotalEHP") and before["stats"].get("TotalEHP") else None),
            # Ready-made text, because models tend to swap before and after
            "main_skill_damage_summary": (f"{main}: {m['before']} -> {m['after']} DPS ({m['percent']:+.1f} %)"
                                          if m and m["percent"] is not None else None),
            "damage": damage,
            "other_stats_changed": stats,
            "resistances": {k.removesuffix("Resist"): {"before": before["stats"].get(k), "after": after.get(k)}
                            for k in RES},
            "resistances_below_max_after": below_max,
            "resistances_missing_after": {k.removesuffix("Resist"): after.get("Missing" + k) for k in RES
                                          if (after.get("Missing" + k) or 0) > 0},
        })
        if o.get("lostSkills"):
            # PoB would keep calculating them; after the swap the player no longer has these skills
            out["options"][-1]["skills_lost"] = [f"{n} (granted by {o['replaces'].get('name') if isinstance(o['replaces'], dict) else o['replaces']})"
                                                 for n in o["lostSkills"]]
        if o.get("newSkills"):
            out["options"][-1]["skills_gained"] = [f"{n} (granted by the new item; not calculated in this comparison)"
                                                   for n in o["newSkills"]]
        mq = o.get("atMaxQuality")
        base_dps = ((before["dps"].get(main) or {}).get("dps")) if main else None
        if mq and base_dps:
            # The numbers above use the item's real quality; this is what raising it would add
            out["options"][-1]["at_max_quality_values"] = {"quality": mq["quality"],
                                                           "main_skill_damage_percent": round((mq["dps"] / base_dps - 1) * 100, 1)}
            out["options"][-1]["at_max_quality"] = (
                f"At {mq['quality']} % quality (raised with quality currency): main skill damage "
                f"{(mq['dps'] / base_dps - 1) * 100:+.1f} % instead of {m['percent']:+.1f} %"
                if m and m.get("percent") is not None else None)
    # Best option first (by main skill damage)
    out["options"].sort(key=lambda o: -(o.get("main_skill_damage_percent") or 0))
    if len(out["options"]) > 1:
        best = out["options"][0]
        out["best_slot"] = (f"{best['slot']}: {best.get('main_skill_damage_summary')}. Recommend this slot; "
                            "the other options are worse.")
    return out


def missing_arguments(name: str, args: dict) -> list[str]:
    """Required arguments of a tool that the model left out or sent empty."""
    tool = next((t["function"] for t in TOOLS if t["function"]["name"] == name), {})
    return [a for a in tool.get("parameters", {}).get("required", []) if args.get(a) is None or not str(args[a]).strip()]


def condition_text(c: dict) -> str:
    """English text for a condition from passives.lua (the UI translates the same kinds itself)."""
    k = c.get("kind")
    if k == "critPart":
        return (f"counted as active {c['activePercent']} % of the time ({c['critChance']} % crit chance at "
                f"{c['hitsPerSecond']} hits per second against a single target); in packs you crit much sooner, "
                f"so it is almost {c['inPacks']} active there")
    return {
        "critNever": "counted as never active: you crit too often for it",
        "critAlways": "counted as always active: you crit regularly",
        "fullLife": "only on Full Life; counted because the configuration says you always are",
        "manaShort": (f"takes damage from mana, but the main skill already lacks {c.get('manaMissingPerSecond')} "
                      "mana per second, so the mana pool is rarely full in a fight"),
        "rareUnique": "only against rare and unique enemies",
        "notHit": "only while you have not been Hit in the last 4 seconds; Path of Building counts it as always active",
    }.get(k, str(k))


# Mechanics the simulated fight covers and PoB does not
SIMULATED = re.compile(r"\b(ambush\w*|darkness|high alert|shades?|stealth|eclipse|glory)\b", re.I)


def with_passive_hint(out: dict, texts: dict, query: str) -> dict:
    """Looking a passive up says what it does, not what it is worth to this build: name the tool that does."""
    name = query.strip().lower()
    if not any((n.get("name") or "").strip().lower() == name for n in texts.get("nodes") or []):
        return out
    return {"next_step": f"'{query.strip()}' is a passive. This text does not say what taking or removing it changes for this build: "
                                "call evaluate_passive with this name before you answer such a question.", **out}


def with_simulation(out: dict, fight: dict) -> dict:
    """The result for one passive PoB cannot rate, with the simulated fight in front: models quote the first number they see."""
    c = fight["simulated"]["change_percent"]
    what = "Removing it" if out["allocated"] else "Taking it"
    return {"summary": f"{what} changes the damage in the simulated boss fight by {c['lowest']:+g} to {c['highest']:+g} % (own simulation, not PoB). "
                       "Path of Building does not calculate this mechanic, so its 0 % means 'unknown', not 'no effect'.",
            "changed": fight["passives"], "path_of_building_only": out["summary"],
            **{k: v for k, v in out.items() if k != "summary"}, "simulated": fight["simulated"], "simulation_note": fight["note"]}


def passive_change(old: tuple, new: tuple) -> dict:
    """What was changed in the tree and what PoB says about it. old and new: (combat.lua, analyse.lua)."""
    before, after = old[1], new[1]
    main = before["damage"][0]["skill"]
    dps = [next((x["dps"] for x in b["damage"] if x["skill"] == main), 0) for b in (before, after)]
    ehp = [b["stats"].get("TotalEHP") or 0 for b in (before, after)]

    def pct(pair) -> str:
        return f"{pair[0]:g} -> {pair[1]:g} ({(pair[1] / pair[0] - 1) * 100:+.1f} %)" if pair[0] else f"{pair[0]:g} -> {pair[1]:g}"
    mana = mana_balance(_mana_of(after["stats"]), _mana_of(before["stats"]))
    done = new[0].get("changedPassives") or []
    return {"passives": [f"{'removed' if x.get('removed') else 'added'} {x['name']} ({x['points']} point{'s' if x['points'] != 1 else ''}"
                         + (f", with {', '.join(x['with'])}" if x.get("with") else "") + ")"
                         + (f": {'; '.join(x['lines'])}" if x.get("lines") else "") for x in done],
            "points": sum(x["points"] * (-1 if x.get("removed") else 1) for x in done),
            "path_of_building": f"{main}: DPS {pct(dps)}, EHP {pct(ehp)}",
            **({"mana_balance": mana} if mana else {})}


def _conditions(n: dict) -> list[str]:
    return [condition_text(c) for c in n.get("conditions") or []]


def _passive_entry(n: dict, mana_now: dict | None = None) -> dict:
    pts = n["points"]
    out = {
        # Ready-made text, so the model does not mix up totals and per-point values
        "summary": f"{n['name']} ({n['type']}, {pts} point{'s' if pts != 1 else ''}): "
                   f"DPS {n['dpsPercent']:+.1f} %, EHP {n['ehpPercent']:+.1f} %",
        "stats": n.get("stats") or [],
        "dps_percent_per_point": n["dpsPercentPerPoint"],
        "ehp_percent_per_point": n["ehpPercentPerPoint"],
        "changes": n.get("change") or {},
        **({"mana_balance": mana} if (mana := _mana_change(n, mana_now)) else {}),
    }
    if n.get("via"):
        out["path_through"] = n["via"]
    if n.get("attributeNodesOnPath"):
        out["attribute_nodes_on_path"] = n["attributeNodesOnPath"]
    if n.get("conditions"):
        # Say these with the value: PoB counts the bonus as configured, the game does not always
        out["conditions"] = _conditions(n)
    return out


def ambush_choices(r: dict, distance: bool) -> dict:
    """Passives for Ambush, Darkness, Stealth and Shades, in their own list: another scale than PoB's DPS."""
    a = r.get("ambush") or {}
    if not a.get("rated") and not a.get("textOnly"):
        return {}

    def where(n: dict) -> str:
        return f" ({n['points']} point{'s' if n['points'] != 1 else ''})" if distance else ""

    def more(n: dict) -> dict:
        return {"stats": n.get("stats") or [], **({"path_through": n["via"]} if n.get("via") else {}),
                **({"distilled_emotions": n["emotions"]} if n.get("emotions") else {})}
    return {"for_ambush_and_darkness": {
        "rated": [{"summary": f"{n['name']}{where(n)}: {n['ambushPercent']:+.1f} % for one Ambush Hit of {r.get('mainSkill')} with full Darkness"
                              + (", only against an enemy on High Alert" if n.get("onlyHighAlert") else ""), **more(n),
                   **({"not_in_the_number": n["notRated"]} if n.get("notRated") else {})} for n in a.get("rated") or []],
        "without_a_number": [{"name": n["name"] + where(n), **more(n)} for n in a.get("textOnly") or []],
        "note": "own estimate, NOT Path of Building, which counts 0 for these lines. The percentage holds for an Ambush Hit only, so never rank it "
                "against a DPS value; how much the whole fight gains is answered by simulate_fight with add_passives."}}


def condense_anoints(r: dict) -> dict:
    """The notables worth anointing on the amulet, with what they cost in distilled emotions."""
    if "error" in r:
        return r

    def entry(n: dict) -> dict:
        return {"summary": f"{n['name']}: DPS {n['dpsPercent']:+.1f} %, EHP {n['ehpPercent']:+.1f} %", "stats": n.get("stats") or [],
                "distilled_emotions": n.get("emotions") or [],
                **({"or_in_the_tree": f"{n['points']} points away"} if n.get("points") else {}),
                **({"conditions": _conditions(n)} if n.get("conditions") else {})}
    return {
        "main_skill": r.get("mainSkill"),
        "worn_anoint": entry(r["worn"]) if r.get("worn") else r.get("wornName") or "none",
        "best_for_damage": [entry(n) for n in (r.get("bestForDamage") or [])[:5]],
        "best_for_defence": [entry(n) for n in (r.get("bestForDefence") or [])[:5]],
        "best_for_both": [entry(n) for n in (r.get("bestForBoth") or [])[:3]],
        **ambush_choices(r, distance=False),
        "note": "Compared with the amulet without an anoint; a new anoint replaces the old one. Notables that only help Ambush, Darkness, "
                "Shades or Stealth are missing in the best_for lists because PoB does not calculate them, or only with 'Are you in Stealth?' on; for a build that uses these mechanics "
                "for_ambush_and_darkness has them. The tool knows no prices of the emotions.",
    }


def condense_sockets(r: dict) -> dict:
    """Free jewel sockets as a choice next to normal passives."""
    if "error" in r or not r.get("sockets"):
        return {}

    def entry(s: dict) -> str:
        where = "allocated and empty" if s["allocated"] else f"{s['points']} point{'s' if s['points'] != 1 else ''}"
        gains = [f"{label} jewel DPS {s[k]['dpsPercent']:+.1f} %, EHP {s[k]['ehpPercent']:+.1f} %" for k, label in (("damage", "damage"), ("defence", "defence")) if s.get(k)]
        return f"Jewel socket near {s.get('near')} ({where}): " + "; ".join(gains)
    return {"free_jewel_sockets": {
        "sockets": [entry(s) for s in r["sockets"]],
        **{f"{k}_jewel": f"{j['base']}: " + ", ".join(j["lines"]) for k in ("damage", "defence") if (j := r.get(k + "Jewel"))},
        "note": "The gain comes from the jewel, not from the socket. Calculated with a rare jewel with the three best of its possible modifiers at average "
                "rolls; a jewel you own can be compared with compare_item."}}


def condense_passives(r: dict) -> dict:
    if "error" in r:
        return r
    return {
        "main_skill": r.get("mainSkill"),
        "max_points_per_suggestion": r.get("maxPoints"),
        "best_for_damage": [_passive_entry(n, r.get("manaNow")) for n in r.get("bestForDamage") or []],
        "best_for_defence": [_passive_entry(n, r.get("manaNow")) for n in r.get("bestForDefence") or []],
        **ambush_choices(r, distance=True),
        "note": r.get("note"),
    }


def condense_passive_node(r: dict) -> dict:
    if "error" in r:
        return r
    n = r["node"]
    if not n.get("allocated"):
        return {"main_skill": r.get("mainSkill"), "allocated": False, **_passive_entry(n, r.get("manaNow")), "note": r.get("note")}
    pts = n["pointsFreedIfRemoved"]
    return {
        "main_skill": r.get("mainSkill"),
        "allocated": True,
        "summary": f"Removing {n['name']} frees {pts} point{'s' if pts != 1 else ''}: "
                   f"DPS {n['dpsPercentIfRemoved']:+.1f} %, EHP {n['ehpPercentIfRemoved']:+.1f} %",
        "stats": n.get("stats") or [],
        "changes_if_removed": n.get("changeIfRemoved") or {},
        **({"mana_balance": mana} if (mana := _mana_change(n, r.get("manaNow"))) else {}),
        **({"conditions": _conditions(n)} if n.get("conditions") else {}),
    }


def _usage_warning(c: dict) -> str:
    """Supports with a usage condition: PoB counts the bonus as if the condition were always met."""
    if not c.get("usageCondition"):
        return ""
    return (f" [UPPER BOUND: this support has a usage condition that PoB does not model; it counts the bonus "
            f"as if always active. Gem text: {c['usageCondition']}]")


def _setting_off(c: dict) -> str:
    """A support whose bonus hangs on a setting in PoB's Configuration that is off: its 0 % means 'not counted'."""
    return (f" [NOT COUNTED: PoB only applies its bonus with {' and '.join(repr(x) for x in c['settingOff'])} ticked in the Configuration, "
            "and that is off. Say so instead of calling the support useless]" if c.get("settingOff") else "")


def condense_utility_supports(r: dict) -> dict:
    """A skill without damage: the supports PoB allows, by the part of the skill they apply to."""
    by_part: dict[str, list[str]] = {}
    for a in r.get("allowedSupports") or []:
        for part in a.get("appliesTo") or []:
            by_part.setdefault(part, []).append(f"{a['name']} (tier {a['tier']})")
    return {
        "skill": r.get("skill"),
        "deals_no_damage": True,
        "current_supports": [f"{c['name']}: applies to {', '.join(c['appliesTo']) or 'NOTHING (PoB does not apply it here)'}"
                             + (f"; PoB does not calculate: {_not_calculated(c['notCalculated'])}" if c.get("notCalculated") else "")
                             for c in r.get("currentSupports") or []],
        "allowed_supports_by_part": by_part,
        "note": "PoB cannot rate these supports by damage. Describe what they do only from their gem text (call gem_options "
                "for a damaging skill, or ask the player to read the gem in game); do not rank them by guesswork. A part such "
                "as a triggered attack can be supported even if the skill itself deals no damage.",
    }


def _not_calculated(nc: dict | None) -> str:
    """Gem text PoB does not calculate (from common.lua unmappedStats)."""
    if not nc:
        return ""
    return "; ".join(l for l in nc.get("lines") or [] if l.strip()) or ", ".join(nc.get("ids") or [])


def condense_gems(r: dict, mana_regen: float | None = None, supports_per_skill: dict | None = None) -> dict:
    if r.get("noDamage"):
        return condense_utility_supports(r)
    if "error" in r:
        return r
    base_mana = r.get("manaPerSecond")
    # With a negative mana balance, a support that raises the cost per second matters
    short = bool(base_mana and mana_regen is not None and base_mana > mana_regen)

    def mana(c: dict) -> str:
        m = c.get("manaPerSecond")
        if base_mana is None or m is None or abs(m - base_mana) < 0.5:
            return ""
        b = mana_balance(c.get("mana"), r.get("manaNow"))
        return f"; mana cost {base_mana} -> {m}/s" + (f", balance {b['per_second']:+g}/s" + (f", empty after {b['empty_after_seconds']:g} s" if b["empty_after_seconds"] else "")
                                                      if b else " (mana balance is already negative)" if short and m > base_mana else "")

    def add_line(c: dict) -> str:
        line = f"{c['name']} (tier {c['tier']}): DPS {c['dpsPercentIfAdded']:+.1f} % if added (needs a free support socket){mana(c)}"
        if c.get("notCalculated"):
            line += f"; PoB does not calculate part of it: {_not_calculated(c['notCalculated'])}"
        if c.get("replacesSameFamily"):
            line += f"; same gem family as {c['replacesSameFamily']}, so it would replace it"
        if c.get("usedInOtherSkills"):
            line += f"; lineage support already used in: {', '.join(c['usedInOtherSkills'])} (only one copy allowed)"
        return line + _usage_warning(c)

    return {
        "skill": r.get("skill"),
        "dps": r.get("dps"),
        "current_supports": [f"{s['name']}: worth {-s['dpsPercentIfRemoved']:.1f} % DPS (lost if removed)"
                             + (" - adds no damage in PoB" if abs(s['dpsPercentIfRemoved']) < 0.05 else "")
                             + (f" - PoB does NOT calculate part of it ({_not_calculated(s['notCalculated'])}), so this value "
                                "is incomplete; never suggest removing it for damage alone" if s.get("notCalculated") else "")
                             + _setting_off(s)
                             for s in r.get("currentSupports") or []],
        "best_swaps": [f"Replace {s['remove']} with {s['add']} (tier {s['tier']}): DPS {s['dpsPercent']:+.1f} %{mana(s)}"
                       + (f" - but {s['remove']} also does what PoB does not calculate ({_not_calculated(s['removedNotCalculated'])}): "
                          "that would be lost" if s.get("removedNotCalculated") else "")
                       + _usage_warning(s)
                       for s in r.get("bestSwaps") or [] if s["dpsPercent"] > 0],  # swaps that lose damage are no option
        **({"best_combination": {
            "extra_sockets": r["bestCombination"]["extraSockets"],
            "replaced_supports_without_damage": r["bestCombination"]["removed"],
            "add_in_this_order": [f"{st['add']} (tier {st['tier']}): DPS {st['dpsPercentTotal']:+.1f} % in total so far"
                                  + _usage_warning(st) for st in r["bestCombination"]["steps"]],
            "dps_percent_total": r["bestCombination"]["dpsPercentTotal"],
            "note": "Calculated together by PoB: each support is added on top of the ones before it. Supports that "
                    "add no damage were replaced first, so they free a socket too.",
        }} if r.get("bestCombination") else {}),
        **({"mana_balance_now": now["summary"]} if (now := mana_balance(r.get("manaNow"))) else {}),
        "mana_per_second_now": base_mana, "mana_regeneration_per_second": mana_regen,
        **({"max_tier": r["maxTier"]} if r.get("maxTier") else {}),
        **({"supports_in_use_per_skill": supports_per_skill,
            "support_sockets_note": "PoB does not know how many support sockets a skill gem has; the number of "
                                    "supports in use is only a lower bound."} if supports_per_skill else {}),
        "best_to_add": [add_line(c) for c in r.get("bestToAdd") or []],
        **({"not_rated_setting_is_off": [f"{c['name']} (tier {c['tier']}){_setting_off(c)}" for c in r["behindSetting"]]}
           if r.get("behindSetting") else {}),
        "unverified_availability": [f"{c['name']}: DPS {c['dpsPercentIfAdded']:+.1f} % if added"
                                    for c in r.get("unverifiedAvailability") or []],
        "note": "Gems in unverified_availability have no gem tier in PoB's data. Some no longer exist in the live game "
                "(e.g. 'Bleed I-IV'), others are lineage supports that only drop. Never recommend them as a plain option: "
                "the player must first check that the gem appears in the in-game Gemcutting window or on the trade site.",
    }


# Slots where the base type sets damage or defences. For jewellery and belts the base level says little
# (their implicit matters), so they are left out of the base level check.
BASE_LEVEL_SLOTS = ("Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots")


def weak_spots(overview: dict) -> dict:
    """Facts from the build that point to upgrades. No judgement, only what can be read off the build."""
    s = overview.get("stats") or {}
    level = overview.get("level")
    res_below_max = [f"{k} {s.get(k + 'Resist')} % (missing {s.get('Missing' + k + 'Resist')})"
                     for k in ("Fire", "Cold", "Lightning") if (s.get(f"Missing{k}Resist") or 0) > 0]
    missing_attr = {a: s["Req" + a] - s[a] for a in ("Str", "Dex", "Int")
                    if (s.get("Req" + a) or 0) > (s.get(a) or 0)}
    bases = [(e["slot"], e["item"]) for e in overview.get("equipment") or []
             if e["slot"] in BASE_LEVEL_SLOTS and e["item"].get("baseLevel") is not None]
    bases.sort(key=lambda x: x[1]["baseLevel"])
    # Mana: cost of the main damage skill per second against regeneration (leech comes on top while hitting)
    cost, regen = s.get("ManaPerSecondCost"), s.get("ManaRegenRecovery")
    mana = None
    if cost:
        mana = {"main_skill_cost_per_second": cost, "regeneration_per_second": regen,
                "leech_per_second_while_hitting": s.get("ManaLeechGainRate"),
                "cost_per_use": s.get("ManaCost"),
                "balance_without_leech": round((regen or 0) - cost, 1)}
    hits = {k.removesuffix("MaximumHitTaken"): s.get(k) for k in
            ("PhysicalMaximumHitTaken", "FireMaximumHitTaken", "ColdMaximumHitTaken", "LightningMaximumHitTaken", "ChaosMaximumHitTaken")
            if s.get(k) is not None}
    lowest_hits = sorted(hits.items(), key=lambda kv: kv[1])[:2]
    # Endgame: chaos resistance is a target like the elemental ones (PoB's endgame penalty only lowers
    # fire, cold and lightning; chaos starts low anyway, so it has to come from items and passives)
    ch = chaos_status(overview) if is_endgame(overview) else None
    chaos_endgame = None
    if ch and ch["missing"] > 0:
        chaos_endgame = {
            "missing": ch["missing"], "current": ch["current"], "max": ch["max"],
            "chaos_max_hit_is_the_lowest_of_all_types": ch["chaos_max_hit_is_lowest"],
            "note": "Endgame: treat chaos resistance as a target next to the elemental ones (items, passives such as "
                    "nodes with chaos resistance). Trade search: '+#% to Chaos Resistance' or the pseudo stat "
                    "'+#% total to Chaos Resistance'." + (" The chaos max hit is the lowest of all damage types, so chaos "
                                                          "damage is the biggest danger right now." if ch["chaos_max_hit_is_lowest"] else ""),
        }
    gems_below = []
    for g in overview.get("skills") or []:
        for gem in g.get("gems") or []:
            m = gem.get("maxLevelForCharacter")
            if m and not gem.get("support") and (gem.get("level") or 0) < m:
                gems_below.append(f"{gem['name']}: level {gem['level']}, level {m} possible at character level {level}")
    return {
        "character_level": level,
        "elemental_resistances_below_max": res_below_max,
        # Listed apart: chaos resistance starts much lower, so "below max" means something else here
        "chaos_resistance": f"{s.get('ChaosResist')} % (max {(s.get('ChaosResist') or 0) + (s.get('MissingChaosResist') or 0)} %)",
        **({"chaos_resistance_endgame": chaos_endgame} if chaos_endgame else {}),
        "missing_attributes": missing_attr,
        "empty_slots": overview.get("emptySlots") or [],
        **({"amulet_without_anoint": "The amulet allocates no notable yet; anoint_options rates every one."}
           if overview.get("amuletWithoutAnoint") else {}),
        **({"free_jewel_sockets": [f"{n} point{'s' if n != 1 else ''} away" if n else "allocated and empty" for n in sockets]}
           if (sockets := overview.get("freeJewelSockets")) else {}),
        "mana": mana,
        "lowest_maximum_hits_taken": [f"{k} {v}" for k, v in lowest_hits],
        # Every defence the build has, not only evasion: armour, energy shield and block builds read the same
        "defences": {k: s.get(k) for k in ("Armour", "Evasion", "EvadeChance", "EnergyShield", "BlockChance") if s.get(k)},
        "skill_gems_below_possible_level": gems_below,
        "weapons_and_armour_with_lowest_base_level": [
            f"{slot}: {it['name']} (base level {it['baseLevel']}, {level - it['baseLevel']} below character level)"
            for slot, it in bases[:4]],
        "trade_search_limits": {
            "max_level_requirement": level,
            "max_attribute_requirements": {a: s.get(a) for a in ("Str", "Dex", "Int")},
            "note": "Attribute limits are the current totals. If the replaced item gives attributes, the limit is lower by that amount."
                    + (" Endgame with chaos resistance below its maximum: add '+#% to Chaos Resistance' (or the pseudo "
                       "'+#% total to Chaos Resistance') to the stat filters." if chaos_endgame else ""),
        },
    }


# Jeweller's Orbs SET a skill gem's support sockets (in-game text, confirmed by the user): Lesser to 3,
# Greater to 4, Perfect to 5, each only on gems with fewer. One Greater is enough for 4 sockets.
# Perfect is from game data and has not been seen in game yet. 5 is the maximum.
MAX_SUPPORT_SOCKETS = 5
JEWELLER = {3: "Lesser Jeweller's Orb", 4: "Greater Jeweller's Orb", 5: "Perfect Jeweller's Orb"}


def socket_need(n: int) -> str:
    """What support socket number n takes."""
    if n > MAX_SUPPORT_SOCKETS:
        return f"a skill gem has at most {MAX_SUPPORT_SOCKETS} support sockets, so only as a swap"
    if n in JEWELLER:
        return f"support socket {n}: free already, or a {JEWELLER[n]} (sets the gem to {n} sockets)"
    return f"support socket {n}"


def mana_fixes(r: dict) -> dict:
    """Supports that improve the mana balance, from gems.lua mode "mana"."""
    if "error" in r:
        return r
    lines = []
    for o in r.get("options") or []:
        parts = []
        if o["regenerationChange"]:
            parts.append(f"regeneration {o['regenerationChange']:+.1f}/s")
        if o["costChange"]:
            parts.append(f"mana cost {o['costChange']:+.1f}/s")
        if o["leechWhileHittingChange"]:
            parts.append(f"mana leech {o['leechWhileHittingChange']:+.1f}/s, only while hitting")
        if o.get("lifeCostPerSecondChange"):
            parts.append(f"costs {o['lifeCostPerSecondChange']:+.1f} life per second instead")
        if o.get("drainsLife"):
            parts.append(f"MORE than the life regeneration of {r.get('lifeRegeneration')}/s, so life drains: not a real fix")
        sw = o.get("orSwap")
        lines.append(f"{o['support']} (tier {o['tier']}) in {o['inSkill']}: " + ", ".join(parts)
                     + f"; damage {o['dpsPercent']:+.1f} %; spirit left {o['spiritLeft']:g}"
                     + f"; {o['usedSupports']} supports in use there, so it needs {socket_need(o['usedSupports'] + 1)}"
                     + (f"; without a free socket it replaces {sw['replaces']}: damage {sw['dpsPercent']:+.1f} %"
                        + (f", leech {sw['leechWhileHittingChange']:+.1f}/s while hitting" if sw.get("leechWhileHittingChange") else "")
                        + (f", regeneration {sw['regenerationChange']:+.1f}/s" if sw.get("regenerationChange") else "")
                        + (f", mana cost {sw['costChange']:+.1f}/s" if sw.get("costChange") else "")
                        if sw else ""))
    return {
        "main_skill": r.get("mainSkill"), "spirit_free": r.get("spiritFree"),
        "balance_now": r.get("balance"), "leech_while_hitting_now": r.get("leechWhileHitting"),
        "supports_that_help": lines,
        "note": "Each support is tried alone in each skill it fits, added and as a swap for the current support whose "
                "loss hurts the least. Regeneration counts all the time; leech only while the skill hits. PoB does not know "
                "how many support sockets a skill gem has, so ask the player whether a socket is free (a Lesser, Greater or Perfect "
                "Jeweller's Orb sets a gem to 3, 4 or 5 sockets). A swap with 0 % "
                "damage can still lose an effect PoB does not rate by damage (e.g. duration or cooldown of a buff).",
    }


class Toolbox:
    def __init__(self, pob_path: str, build_xml: str, character_dir: str | None = None):
        self.pob_path = pob_path
        self.build_xml = build_xml
        self.character_dir = character_dir or os.path.dirname(os.path.abspath(build_xml))
        self.items: list[str] = []  # item texts as the user pasted them
        self._overview = None
        self.only_leech: list = []  # from the last trade_filter: leech only the worn item gives, for the same check
        self.analysis: dict | None = None  # the last analyse_build, so the agent can check its answer against it

    @property
    def config(self) -> str:
        """The character's quests.json: quest progress and act penalty laid over the build's settings."""
        return os.path.join(self.character_dir, "quests.json")

    def add_item(self, text: str) -> int:
        self.items.append(text)
        return len(self.items)

    def trade_filter(self, slot: str) -> dict:
        if not slot or slot == "auto":
            return {"error": "Name a gear slot, e.g. 'Boots' or 'Ring 2'."}
        needs = pob.slot_needs(self.pob_path, self.build_xml, slot, config=self.config)
        if "error" in needs or not needs.get("slots"):
            return condense_trade_filter(needs, None, 0, False)
        craft = None
        a = {"base": "", "slot": slot, "ilvl": 82, "mods": [], "rank": True}
        mods = pob.craft(self.pob_path, self.build_xml, "mods", a, config=self.config)
        if "error" not in mods:
            a["base"] = mods["base"]
            craft = (mods, pob.craft(self.pob_path, self.build_xml, "evaluate", a, config=self.config))
        ov = self.overview()
        out = condense_trade_filter(needs, craft, ov.get("level") or 0, is_endgame(ov))
        for k in ("keep_from_worn_item", "weighted_sum_damage", "weighted_sum_defence"):
            for x in out.get(k) or []:  # needs the stat list of Exiled Exchange 2; unchanged without it
                x["stat"] = exchange.mark_local(x["stat"], slot, out.get("item_class"))
        return out

    def compare_fight(self, args: dict) -> dict:
        """The simulated fight with a pasted item against the one without it, with the same orders of skills."""
        nr = int(args["item_nr"])
        if not 1 <= nr <= len(self.items):
            return {"error": "No item with this number was pasted. Ask the player to copy it in game (Ctrl+C) and paste it into this chat."}
        item = self.items[nr - 1]
        r = pob.compare_item(self.pob_path, self.build_xml, item, self.named_slot(args), config=self.config)
        if r.get("kind") == "jewel":
            return {"error": "Jewels cannot be compared in the simulated fight yet; use compare_item."}
        if "error" in r:
            return r
        options = [o for o in condense_comparison(r)["options"] if "error" not in o]
        text = knowledge.game_text(self.pob_path)
        with ThreadPoolExecutor(2) as pool:
            def both(**kw):
                return [pool.submit(f, self.pob_path, self.build_xml, config=self.config, **kw) for f in (pob.combat, pob.analyse)]
            before, jobs = both(), [both(item_text=item, slot=o["slot"]) for o in options]
            old = tuple(x.result() for x in before)
            out = []
            for o, job in zip(options, jobs):
                out.append({"slot": o["slot"], "replaces": o["replaces"], "path_of_building": o["main_skill_damage_summary"],
                            "missing_attributes": o["missing_attributes"],
                            **{k: o[k] for k in ("attribute_swap", "mana_balance") if k in o},
                            "simulated": combat.compare_report(old, tuple(x.result() for x in job), text)})
        return {"item": r["item"], "options": out,
                "note": "own simulation, NOT Path of Building. Each row keeps ONE order of skills on both sides ([without, with the item]). Give the change as "
                        "a range over the rows; differences below about 5 percent are no clear winner."}

    def compare_fight_passives(self, args: dict) -> dict:
        """The simulated fight with passives taken out or added against the tree as it is."""
        if args.get("item_nr"):
            return {"error": "Compare an item and a change of passives one after the other, not in one call."}

        def names(key: str) -> str:
            v = args.get(key) or []
            return "|".join(str(x).strip() for x in ([v] if isinstance(v, str) else v) if str(x).strip())
        change = {"removed": names("remove_passives"), "added": names("add_passives")}
        with ThreadPoolExecutor(2) as pool:
            before, after = [[pool.submit(f, self.pob_path, self.build_xml, config=self.config, **kw) for f in (pob.combat, pob.analyse)]
                             for kw in ({}, change)]
            old, new = [tuple(x.result() for x in jobs) for jobs in (before, after)]
        r = combat.compare_report(old, new, knowledge.game_text(self.pob_path))
        if "error" in r:
            return r
        return {**passive_change(old, new), "simulated": r,
                "note": "own simulation, NOT Path of Building. Each row keeps ONE order of skills on both sides ([before, after]). Give the change as a range "
                        "over the rows; differences below about 5 percent are no clear winner. Added attribute passives count as Strength."}

    def overview(self) -> dict:
        if self._overview is None:
            self._overview = condense_overview(pob.build_info(self.pob_path, self.build_xml, config=self.config))
        return self._overview

    def _current_stats(self) -> dict:
        ov = self.overview()
        stats = dict(ov.get("stats") or {})
        stats["MainSkillDPS"] = ov.get("main_damage_skill_dps")
        return stats

    def _equipment(self) -> dict:
        return {e["slot"]: e["item"]["name"] for e in self.overview().get("equipment") or []}

    def _plan_view(self) -> dict:
        p = Plan(self.character_dir)
        stats = self._current_stats()
        equipment = self._equipment()
        hist = history.load(self.character_dir)
        entries = []
        for e in p.entries:
            v = dict(e)
            prog = progress(e, stats)
            if prog:
                v["progress"] = prog
            c = plan_checks(e, equipment, stats, hist)
            if c:
                v["please_check"] = [x["text"] for x in c]
                v["checks"] = c  # structured, for the UI
            entries.append(v)
        return {"open": [e for e in entries if e["status"] == "open"],
                "done": [e for e in entries if e["status"] == "done"]}

    def _with_chaos(self, out: dict) -> dict:
        """Endgame: a ready-made line on chaos resistance per option, so it is never left out."""
        ov = self.overview()
        if "error" in out or not is_endgame(ov):
            return out
        ch = chaos_status(ov) or {}
        for o in out.get("options") or []:
            r = (o.get("resistances") or {}).get("Chaos") or {}
            if r.get("before") is not None and r.get("after") is not None:
                o["chaos_resistance_summary"] = (f"Chaos resistance {r['before']} -> {r['after']} % (max {ch.get('max', 75)} %)"
                                                 + (": the chaos max hit is the lowest of all types" if ch.get("chaos_max_hit_is_lowest") else ""))
        return out

    def recalculate_plan_entry(self, entry_id: int) -> dict:
        """Compares the entry's test item with the current build; stores the result on the entry."""
        p = Plan(self.character_dir)
        e = p._find(entry_id)
        if not e.get("slot") or not e.get("test_item"):
            raise PlanError(f"Entry #{entry_id} has no slot or no test item, so it cannot be recalculated.")
        r = condense_comparison(pob.compare_item(self.pob_path, self.build_xml, e["test_item"], e["slot"], config=self.config))
        if "error" in r or not r.get("options"):
            raise PlanError(f"The test item of entry #{entry_id} could not be compared: {r.get('error', 'no result')}")
        o = r["options"][0]
        res = {k: v.get("after") for k, v in (o.get("resistances") or {}).items()}
        calc = {"at": datetime.datetime.now().isoformat(timespec="minutes"), "slot": o["slot"],
                "test_item": r.get("item", {}).get("name"), "replaces": (o.get("replaces") or {}).get("name"),
                "dpsPercent": o.get("main_skill_damage_percent") or 0, "ehpPercent": o.get("ehp_percent") or 0,
                "mainSkill": r.get("main_skill"), "resistancesAfter": res,
                "attributesMet": o.get("all_attribute_requirements_met"),
                "missingAttributes": o.get("missing_attributes") or {},
                "linesNotCalculated": r.get("lines_not_calculated") or []}
        return p.set_calculation(entry_id, calc, self._equipment().get(e["slot"]))

    def _plan_run(self, name: str, args: dict) -> str:
        p = Plan(self.character_dir)
        if name == "recalculate_plan_entry":
            e = self.recalculate_plan_entry(int(args.get("id", 0)))
            return json.dumps({"recalculated": e, "plan": self._plan_view()}, ensure_ascii=False)
        fields = {k: args.get(k) for k in ("slot", "reason", "gain", "stat", "target", "search_hints", "test_item")}
        if fields.get("stat") or fields.get("target") is not None:
            stats = self._current_stats()
            stat = fields.get("stat")
            if stat is None and name == "update_plan_entry":
                stat = next((e.get("stat") for e in p.entries if e["id"] == int(args.get("id", 0))), None)
            if stat not in stats:
                raise PlanError(f"Unknown stat '{stat}'. Valid: {', '.join(sorted(stats))}")
            target = fields.get("target")
            if target is None and name == "update_plan_entry":
                target = next((e.get("target") for e in p.entries if e["id"] == int(args.get("id", 0))), None)
            if target is None:
                raise PlanError("A stat needs a target value.")
            # A new target that is already reached is almost always a percentage passed as an absolute value
            if stats[stat] is not None and stats[stat] >= target:
                raise PlanError(f"Target already reached: {stat} is {stats[stat]} now, target {target}. "
                                f"The target must be an absolute value above the current one. "
                                f"For a percentage gain, put it in 'gain' and leave out stat and target.")
        if name == "add_plan_entry":
            slot = fields.get("slot")
            e = p.add(str(args.get("title") or ""), args.get("position"),
                      item_in_slot=self._equipment().get(slot) if slot else None, **fields)
            return json.dumps({"added": e, "plan": self._plan_view()}, ensure_ascii=False)
        if name == "update_plan_entry":
            e = p.update(int(args.get("id", 0)), args.get("position"), args.get("status"),
                         title=args.get("title"), **fields)
            return json.dumps({"updated": e, "plan": self._plan_view()}, ensure_ascii=False)
        e = p.remove(int(args.get("id", 0)))
        return json.dumps({"removed": e, "plan": self._plan_view()}, ensure_ascii=False)

    # The user's current question, set by the assistant. Models sometimes pick a slot on their own;
    # a slot only counts when the user named it, otherwise every fitting slot is compared.
    question = ""

    def named_slot(self, args: dict) -> str:
        slot = str(args.get("slot") or "").strip()
        q = self.question.lower()
        if slot and (slot.lower() in q or slot.lower().replace("weapon ", "waffe ") in q
                     or (slot.isdigit() and slot in q)):
            return slot
        return "auto"

    def names_in(self, question: str) -> list[str]:
        """What the names in a question are, so the model does not have to guess. Empty if PoB cannot say."""
        try:
            return knowledge.names_in(knowledge.game_text(self.pob_path), question)
        except (pob.PobError, ValueError, OSError):
            return []

    def run(self, name: str, args: dict) -> str:
        if absent := missing_arguments(name, args):
            return json.dumps({"error": f"{name} needs {', '.join(absent)}: call it again with it."})
        try:
            if name == "build_overview":
                return json.dumps(self.overview(), ensure_ascii=False)
            if name == "analyse_build":
                self.analysis = r = analysis.analyse(pob.analyse(self.pob_path, self.build_xml, config=self.config), knowledge.game_text(self.pob_path))
                return json.dumps(r, ensure_ascii=False)
            if name == "simulate_fight" and (args.get("remove_passives") or args.get("add_passives")):
                return json.dumps(self.compare_fight_passives(args), ensure_ascii=False)
            if name == "simulate_fight" and args.get("item_nr"):
                return json.dumps(self.compare_fight(args), ensure_ascii=False)
            if name == "simulate_fight":
                with ThreadPoolExecutor(2) as pool:
                    parts = [pool.submit(f, self.pob_path, self.build_xml, config=self.config) for f in (pob.combat, pob.analyse)]
                    r = combat.report(parts[0].result(), parts[1].result(), knowledge.game_text(self.pob_path))
                return json.dumps(r, ensure_ascii=False)
            if name == "look_up_mechanic":
                texts, query = knowledge.game_text(self.pob_path), str(args.get("query") or "")
                r = with_passive_hint(knowledge.lookup(knowledge.load(), texts, query), texts, query)
                if re.search(r"empower|malice", query, re.I):  # worth nothing without a source: say whether this build has one
                    sources = analysis.Facts(pob.analyse(self.pob_path, self.build_xml, config=self.config), texts).empowerers
                    r = {"in_this_build": "Empowers attacks: " + ", ".join(dict.fromkeys(sources)) if sources else
                         "Nothing in this build Empowers attacks, so lines about Empowered Attacks do nothing here.", **r}
                return json.dumps(r, ensure_ascii=False)
            if name == "estimate_mechanic":
                r = estimates.estimate(knowledge.game_text(self.pob_path), str(args.get("kind") or ""), args)
                return json.dumps(r, ensure_ascii=False)
            if name == "find_weak_spots":
                w = weak_spots(self.overview())
                z = pob.supports_without_damage(self.pob_path, self.build_xml, config=self.config)
                w["supports_without_damage_effect"] = [f"{x['support']} in {x['skill']}"
                                                     + (f" (does what PoB does not calculate: {_not_calculated(x['notCalculated'])})"
                                                        if x.get("notCalculated") else "") + _setting_off(x)
                                                     for x in z.get("supportsWithoutDamage") or []]
                w["supports_note"] = ("These supports add no damage in PoB. They may still do something PoB does not "
                                      "count; check with gem_options for that skill before replacing them.")
                if z.get("supportsNotApplying"):
                    w["supports_that_do_nothing"] = [f"{x['support']} in {x['skill']}: PoB applies it to no part of that skill"
                                                     for x in z["supportsNotApplying"]]
                if (w.get("mana") or {}).get("balance_without_leech", 0) < 0:
                    w["mana_fixes"] = mana_fixes(pob.mana_supports(self.pob_path, self.build_xml, config=self.config))
                return json.dumps(w, ensure_ascii=False)
            if name == "show_plan":
                return json.dumps(self._plan_view(), ensure_ascii=False)
            if name in ("add_plan_entry", "update_plan_entry", "remove_plan_entry", "recalculate_plan_entry"):
                return self._plan_run(name, args)
            if name == "compare_item":
                mods = [str(m).strip() for m in (args.get("jewel_mods") or []) if str(m).strip()]
                if mods:
                    # A jewel described by its modifiers: compare a test jewel with exactly these lines
                    text = "Item Class: Jewels\nRarity: Rare\nTest Jewel\nEmerald\n--------\nItem Level: 80\n--------\n" + "\n".join(mods)
                    r = pob.compare_item(self.pob_path, self.build_xml, text, self.named_slot(args), config=self.config)
                    return json.dumps({**condense_comparison(r), "test_jewel_from_mods": mods}, ensure_ascii=False)
                nr = int(args.get("item_nr") or 0)
                if not 1 <= nr <= len(self.items):
                    return json.dumps({"error": "No item was pasted. Ask the player to hover the item in game, press Ctrl+C and "
                                                "paste it into this chat. A jewel can also be described by its modifiers (jewel_mods)."})
                r = pob.compare_item(self.pob_path, self.build_xml, self.items[nr - 1], self.named_slot(args), config=self.config)
                out = self._with_chaos(condense_comparison(r))
                if out.get("kind") != "jewel" and "error" not in out and out.get("options"):
                    app = pob.appraise(self.pob_path, self.build_xml, self.items[nr - 1], out["options"][0]["slot"], config=self.config)
                    out["appraisal"] = appraisal_summary(app, out)
                return json.dumps(best_only(out), ensure_ascii=False)
            if name == "craft_mods":
                a = {"base": str(args.get("base") or ""), "slot": str(args.get("slot") or "auto"),
                     "ilvl": int(args.get("item_level") or 82), "mods": [], "rank": True}
                if not a["base"] and a["slot"] == "auto":
                    return json.dumps({"error": "Name a base type or a slot (e.g. 'Ring 1', 'Weapon 2', 'Helmet')."})
                mods = pob.craft(self.pob_path, self.build_xml, "mods", a, config=self.config)
                if "error" in mods:
                    return json.dumps(mods)
                a["base"] = mods["base"]
                a["sockets"] = mods.get("socketLimit") or 0  # also rate runes for the base's maximum sockets
                r = pob.craft(self.pob_path, self.build_xml, "evaluate", a, config=self.config)
                return json.dumps(condense_craft(mods, r), ensure_ascii=False)
            if name == "suggest_passives":
                max_points = min(max(int(args.get("max_points") or 4), 1), 8)  # larger values get slow
                with ThreadPoolExecutor(2) as pool:
                    r, s = [pool.submit(f, self.pob_path, self.build_xml, max_points, config=self.config) for f in (pob.suggest_passives, pob.free_sockets)]
                    return json.dumps({**condense_passives(r.result()), **condense_sockets(s.result())}, ensure_ascii=False)
            if name == "anoint_options":
                return json.dumps(condense_anoints(pob.anoints(self.pob_path, self.build_xml, config=self.config)), ensure_ascii=False)
            if name == "evaluate_passive":
                r = pob.passive_node(self.pob_path, self.build_xml, str(args.get("name") or ""), config=self.config)
                out = condense_passive_node(r)
                if "error" not in out and SIMULATED.search(" ".join([*out["stats"], *(out.get("path_through") or [])])):
                    # PoB shows 0 % for these: play the fight right away instead of hoping the model asks for it
                    fight = self.compare_fight_passives({"remove_passives" if out["allocated"] else "add_passives": [f"#{r['node']['id']}"]})
                    if "error" not in fight and "error" not in fight["simulated"]:
                        out = with_simulation(out, fight)
                return json.dumps(out, ensure_ascii=False)
            if name == "passive_respec":
                with ThreadPoolExecutor(2) as pool:
                    s = pool.submit(pob.free_sockets, self.pob_path, self.build_xml, config=self.config)
                    r = pob.passive_respec(self.pob_path, self.build_xml, int(args.get("max_points") or 7),
                                           enemy="boss" if args.get("enemy") == "boss" else "map",
                                           dps_weight=float(args.get("dps_weight") or 1), ehp_weight=float(args.get("ehp_weight") or 1),
                                           allow_ehp_loss=bool(args.get("allow_ehp_loss")), config=self.config)
                    return json.dumps({**condense_respec(r), **condense_sockets(s.result())}, ensure_ascii=False)
            if name == "stat_value":
                r = pob.stat_value(self.pob_path, self.build_xml, [str(x) for x in args.get("lines") or []], config=self.config)
                return json.dumps(r, ensure_ascii=False)
            if name == "trade_filter":
                out = self.trade_filter(str(args.get("slot") or ""))
                self.only_leech = out.get("only_source_of_leech") or []
                for k in ("weighted_sum_damage", "weighted_sum_defence"):  # what only the link needs
                    for x in out.get(k) or []:
                        for y in ("best", "gain", "affix"):
                            x.pop(y, None)
                return json.dumps({k: v for k, v in out.items() if k not in ("trade_category", "base_needs", "can_have_rarity")}, ensure_ascii=False)
            if name == "slot_minimums":
                r = pob.slot_needs(self.pob_path, self.build_xml, str(args.get("slot") or ""), config=self.config)
                return json.dumps(condense_slot_needs(r, is_endgame(self.overview())), ensure_ascii=False)
            if name == "compare_bases":
                r = pob.craft(self.pob_path, self.build_xml, "bases_compare",
                              {"slot": str(args.get("slot") or ""), "lines": [str(x) for x in args.get("lines") or []],
                               "quality": int(args.get("quality") or 20)}, config=self.config)
                return json.dumps(r, ensure_ascii=False)
            if name == "gem_level":
                r = pob.gem_level(self.pob_path, self.build_xml, str(args.get("skill") or ""),
                                  int(args.get("up_to_level") or 0), config=self.config)
                if "error" not in r:
                    for row in r["levels"]:
                        row["available_now"] = (row.get("characterLevel") or 0) <= (r.get("characterLevel") or 0)
                    r["note"] = ("DPS per gem level, calculated by PoB. 'characterLevel' is the character level the gem level "
                                 "needs; levels marked available_now=false cannot be used yet.")
                return json.dumps(r, ensure_ascii=False)
            if name == "gem_options":
                ov = self.overview()
                per_skill = {g["name"]: sum(1 for x in g.get("gems") or [] if x.get("support") and x.get("enabled"))
                             for g in ov.get("skills") or []}
                skill = str(args.get("skill") or "")
                total = int(args.get("total_support_sockets") or 0)
                in_use = per_skill.get(skill) if skill else per_skill.get(ov.get("main_damage_skill"))
                extra = max(0, total - (in_use or 0)) if total else 0
                r = pob.gem_options(self.pob_path, self.build_xml, skill, max_tier=int(args.get("max_tier") or 0),
                                    extra_sockets=extra, config=self.config)
                out = condense_gems(r, (ov.get("stats") or {}).get("ManaRegenRecovery"), per_skill)
                if total and "error" not in out:
                    out["sockets_needed"] = (
                        f"{total} support sockets: one {JEWELLER[total]} sets the gem to {total}, unless it has them already"
                        if total in JEWELLER else f"{total} support sockets: no orb needed"
                        if total <= MAX_SUPPORT_SOCKETS else f"not possible: at most {MAX_SUPPORT_SOCKETS} support sockets")
                return json.dumps(out, ensure_ascii=False)
            return json.dumps({"error": f"Unknown tool: {name}"})
        except (pob.PobError, PlanError, ValueError) as e:
            return json.dumps({"error": str(e)}, ensure_ascii=False)
