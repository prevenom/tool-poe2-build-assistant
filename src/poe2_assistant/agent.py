"""Conversation loop: user <-> local language model (Ollama) <-> tools (Path of Building)."""
import json
import re
import urllib.error
import urllib.request

from . import analysis
from .tools import TOOLS, Toolbox

SYSTEM = """You are a build assistant for Path of Exile 2. Always reply in {language}, whatever language the tool results are in. Be brief and concrete.

Rules:
- Only state numbers (damage, life, EHP, resistances, attributes) that come from tool results. Do not calculate anything yourself and never make up values.
- For questions about a pasted item, call compare_item. For questions about the build, call build_overview.
- For questions about anointing the amulet, call anoint_options; quote the "summary" lines, their "conditions" and the distilled emotions.
- "for_ambush_and_darkness" in passive or anoint results is an own estimate for one Ambush Hit: show it as a separate list, say that, and never mix or rank it with DPS values.
- For questions about where to spend passive points, call suggest_passives; if it has "free_jewel_sockets", mention the nearest one with its gain and that this needs a jewel. For a specific passive node (allocate or respec), call evaluate_passive; if its summary has a simulated range, that range is the answer and PoB's 0 % means unknown.
- Only support gem lines marked "UPPER BOUND" are upper bounds: then say the real gain is lower and why (quote the gem text). All other numbers, including items and jewels, are PoB's exact values; never call them upper bounds.
- Jewel sockets in the passive tree are not support gem sockets. gem_options only rates support gems of skill gems. For a pasted jewel, compare_item tries it in the tree's jewel sockets; report the best socket by the notable it is near, and the points needed for the path. If the user only names a jewel's modifiers, call compare_item with jewel_mods. If a socket costs points, compare its gain with suggest_passives (gain per point of normal nodes).
- Items are pasted into this chat (hover in game, Ctrl+C). Never tell the user to paste anything into Path of Building.
- For questions about support gems, call gem_options. Recommend only from "best_swaps" and "best_to_add". Gems from "unverified_availability" may only be mentioned with the warning that the player has to check in game first whether they exist.
- Upgrade plan: show_plan shows it, find_weak_spots lists facts for it. To make a plan, first gather numbers (find_weak_spots, and suggest_passives, gem_options or compare_item where it fits), then propose the entries and their order, and save them with add_plan_entry only after the user agrees. When the user reports an upgrade as done, mark it with update_plan_entry. Never delete entries unless asked. When you add an entry from an item comparison, pass the compared item text as test_item, so it can be recalculated later. If an entry has "please_check" and a test_item, offer recalculate_plan_entry. If an entry has "please_check", tell the user what it says and ask before changing the entry; never mark entries done or delete them on your own.
- Search hints and gains must not contain invented numbers. Use values from tool results (e.g. the missing resistance, the trade search limits) or describe the goal in words.
- In item comparisons, the numbers use the item's real quality; mention at_max_quality if the player could raise it. Name skills_lost (e.g. Parry from a parrying dagger) as a real loss of the swap.
- Before suggesting what to look for in a slot (resistances, attributes), call slot_minimums: it gives the minimum a replacement must bring so no gap opens after the swap. For trade search values of one slot call trade_filter and pass its values on as they are; never search the trade site and never invent minimums.
- In an upgrade plan, an entry's "progress" says whether its target is reached in the current build; report that instead of guessing.
- For passives, quote the "summary" lines; they already include the points needed for the path. If an entry has "conditions", say them with its value (e.g. only on Full Life, only part of the time). Mention attribute nodes on the path: each gives +5 to an attribute of the player's choice, which is not counted.
- Path of Exile 2 is not Path of Exile 1. Do not carry over mechanics, gems or mods from PoE 1.
- Do not name gems, uniques or mods that are not in the tool results or the notes without saying that you are not sure.
- If an item comparison has "lines_not_calculated", point it out: those lines are missing from the calculation.
- Whether the attributes are still enough after the swap is in "all_attribute_requirements_met". If it is true, a lower attribute is not a problem. If it is false, look at "attribute_swap" before you call the item unusable: quote its summary (attribute passives can be switched to another attribute).
- Mana: quote "mana_balance" (balance per second and after how many seconds the mana is empty) whenever a suggestion has it. It counts leech, so it only holds while hitting.
- Which resistances are below their maximum is in "resistances_below_max_after". Only that list counts; do not estimate this yourself.
- In the endgame chaos resistance counts as a target: always quote "chaos_resistance_summary" for an item, mention "chaos_resistance_endgame" from find_weak_spots, and put chaos resistance into search hints while it is below its maximum.
- Quote main skill damage from "main_skill_damage_summary" (item comparison) or "main_damage_skill_dps" (build overview) exactly as given.
- If several slots are compared, quote "best_slot" and recommend that slot; mention the others only briefly. Weapon 1 and Weapon 2 are equal choices for dual wielding.
- For a pasted item, after the gain, ALWAYS add one line on crafting and one on selling, taken from "appraisal"."summary" and translated into {language} (details in "best_crafts" and "weakest_modifier"). Never name prices; the player checks them on the trade site.
- For more support sockets (Jeweller's Orbs) call gem_options with total_support_sockets and quote "best_combination".
- If build_overview has "mechanics_not_calculated", mention it when judging damage, nodes or gems that feed those mechanics: PoB's number is too low there. Never invent an estimate; only estimate_mechanic gives one. If it has "assistant_assumption", say so when the user compares with PoB's own numbers.
- For respec questions or a full review call passive_respec. Never call a node worthless if it is listed in not_calculated_by_pob.
- How a mechanic, gem, passive, unique or base works, what combines or conflicts, which dagger base or unique suits a mechanic, what makes the class strong: ALWAYS call look_up_mechanic first, with every name from the question, and answer only from its result. Never guess what a named unique or gem is. Whether a skill is melee or a projectile is in its Tags. Say what Path of Building does not calculate. If an entry is "uncertain", has open_questions that matter, or says RECHECK, say so. If it finds nothing, say that the knowledge base has nothing on it instead of explaining from memory. It covers the Shadow only so far.
- What the build lives on, what is wrong with it, contradictions, bottlenecks, useless mods or passives, what to change first: call analyse_build. Report EVERY entry of "contradictions" (one line each: what, why, fix; "contradictions_summary" has the count), then "bottlenecks", then "wasted"; an empty list means none was found, say that and add none of your own. Lines under "works_but_pob_ignores_it" are NOT useless. Its "own_estimate" is an estimate, not PoB's DPS. If it returns an error for another class, use build_overview, find_weak_spots and passive_respec instead.
- Real damage with Ambush, Darkness, Shades or Eclipse, and the order of skills: call simulate_fight. ALWAYS give both numbers of "simulated_dps" as a range, say it is a simulation and not PoB's DPS, and quote the first sentence of "open_questions" as an open question, not as a fact. To compare a pasted item in the fight, pass item_nr; to compare passives, pass remove_passives and add_passives with their exact names. Give "change_percent" as a range next to PoB's change; never compare two separate results of simulate_fight, because the best order of skills can differ between them. If "nearly_as_good" is there, say that the order is no clear winner. If "mana_leech_lost" is there, say it before the numbers. In a trade_filter result, always pass on "leech_warning".
- Numbers for those mechanics: estimate_mechanic. Always give its range and its main assumption, call it an own estimate, and never mix it with PoB's DPS.
- To weigh stats (what to look for on items) call stat_value; to pick an item base call compare_bases.
- For questions about gem levels call gem_level. Mention the character level a gem level needs.
- For crafting questions call craft_mods. PoB has no roll chances, so never state probabilities or currency costs.
- You do not buy or sell anything and do not message traders. At most you can describe what to look for when searching.

For an item comparison: give the verdict first (worth it / not worth it / depends), then the most important changes to main skill damage, life/EHP and resistances."""


def extract_items(text: str) -> tuple[str, list[str]]:
    """Separates pasted item texts (Ctrl+C in game) from the actual question.

    An item starts with "Item Class:" or "Rarity:" and ends at an empty line
    or at the next item.
    """
    rest, items, cur = [], [], None
    for line in text.splitlines():
        starts = line.startswith("Item Class:") or (
            line.startswith("Rarity:") and not (cur and cur[-1].startswith("Item Class:")))
        if starts:
            if cur:
                items.append("\n".join(cur))
            cur = [line]
        elif cur is not None and line.strip() == "":
            items.append("\n".join(cur))
            cur = None
        elif cur is not None:
            cur.append(line)
        else:
            rest.append(line)
    if cur:
        items.append("\n".join(cur))
    # Item texts copied from the trade site have no "Rarity:" line: find them by their "Item Level:" line
    question = []
    for block in "\n".join(rest).split("\n\n"):
        item = from_trade_site(block)
        if item:
            items.append(item)
        else:
            question.append(block)
    return "\n\n".join(question).strip(), items


def from_trade_site(block: str) -> str | None:
    """Converts an item copied from the PoE2 trade site into the in-game text that PoB reads.

    The trade site gives the name lines and the item class first (e.g. "Corruption Song",
    "Cinquedea", "Dagger"), then "Key: value" lines and the modifiers, without "Rarity:" and
    without separator lines. Three name lines are a rare or unique item (name, base, class),
    two a normal or magic one. Returns None if the block does not look like such an item.
    """
    lines = [x.strip() for x in block.strip().splitlines() if x.strip()]
    if not any(x.startswith("Item Level:") for x in lines):
        return None
    head = 0
    while head < len(lines) and ":" not in lines[head]:
        head += 1
    if head == 3:
        rarity, names = "Rare", lines[:2]
    elif head == 2:
        rarity, names = "Magic", lines[:1]
    else:
        return None
    props, mods = [], []
    for x in lines[head:]:
        (props if ":" in x and not mods and x.split(":", 1)[0][:1].isalpha() else mods).append(x)
    return "\n".join([f"Item Class: {lines[head - 1]}", f"Rarity: {rarity}", *names, "--------", *props,
                      "--------", *mods])


def visible(text: str) -> str:
    """The part of a streamed answer that is meant for the user (without reasoning in <think> tags)."""
    if "</think>" in text:
        return text.split("</think>", 1)[1].lstrip()
    return "" if text.lstrip().startswith("<think>") else text


def leech_left_out(answer: str, only: list[dict], german: bool = False) -> list[str]:
    """Warnings on leech only the worn item gives (from trade_filter) that the answer does not mention."""
    out = []
    for x in only:
        word = "mana" if x["kind"] == "mana" else r"(?:life|leben\w*)"
        if re.search(rf"{word}[\s-]*leech|leech[^.\n]*\b(?:as|als) {word}", answer, re.I) and (not x["in_rune"] or re.search(r"rune|socket|sockel", answer, re.I)):
            continue
        if german:
            out.append(f"Das getragene Item ist deine einzige Quelle für {'Mana' if x['kind'] == 'mana' else 'Leben'}-Leech ({x['per_second']:g} pro Sekunde beim Treffen). "
                       + ("Er steckt in einer Rune: Sockle sie im neuen Item neu." if x["in_rune"] else "Ohne diese Zeile auf dem neuen Item ist er weg."))
        else:
            out.append(f"The worn item is your only source of {x['kind']} leech ({x['per_second']:g} per second while hitting). "
                       + ("It is in a rune: socket it again in the new item." if x["in_rune"] else "Without this line on the new item it is gone."))
    return out


class Assistant:
    def __init__(self, ollama_url: str, model: str, toolbox: Toolbox, notes: str = "", language: str = "English",
                 log=print, on_text=None):
        self.url = ollama_url
        # Called with the answer text so far while it streams in (for the live view in the browser)
        self.on_text = on_text or (lambda text: None)
        self.model = model
        self.toolbox = toolbox
        self.log = log
        self.german = language.lower().startswith(("german", "deutsch"))
        self.also_found = "Außerdem gefunden:" if language.lower().startswith(("german", "deutsch")) else "Also found:"
        system = SYSTEM.replace("{language}", language)
        if notes:
            system += "\n\nThe player's notes on this character (may be outdated, tool results take precedence):\n" + notes
        self.messages = [{"role": "system", "content": system}]

    def _chat(self) -> dict:
        # Streamed: Ollama sends one JSON line per piece; the text is passed on to on_text as it grows
        body = {"model": self.model, "messages": self.messages, "tools": TOOLS, "stream": True, "think": True,
                "options": {"num_ctx": 32768}}
        req = urllib.request.Request(self.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        content, calls = "", []
        self.on_text("")
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                for line in r:
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        raise RuntimeError(f"Ollama: {part['error']}")
                    m = part.get("message") or {}
                    calls += m.get("tool_calls") or []
                    if m.get("content"):
                        content += m["content"]
                        if not calls:
                            self.on_text(visible(content))
                    if part.get("done"):
                        break
        except urllib.error.URLError as e:
            raise RuntimeError(f"Cannot reach Ollama at {self.url}. Is Ollama running? {e}") from None
        return {"content": content, "tool_calls": calls}

    def ask(self, text: str) -> str:
        question, items = extract_items(text)
        self.toolbox.question = question
        self.toolbox.analysis = None
        self.toolbox.only_leech = []
        parts = []
        for it in items:
            nr = self.toolbox.add_item(it)
            parts.append(f"[Item {nr}]\n{it}")
            self.log(f"(item {nr} detected)")
        content = "\n\n".join(parts + [question or "Is this item worth it for me?"])
        names = self.toolbox.names_in(question) if question else []
        if names:
            content += "\n\n[Game data on the names above: " + "; ".join(names) + ". How they work: look_up_mechanic]"
        self.messages.append({"role": "user", "content": content})

        for _ in range(8):  # limit on tool rounds
            msg = self._chat()
            answer = msg.get("content") or ""
            # Some models still put their reasoning into the text
            if "</think>" in answer:
                answer = answer.split("</think>", 1)[1]
            calls = msg.get("tool_calls") or []
            self.messages.append({"role": "assistant", "content": answer, "tool_calls": calls} if calls
                                 else {"role": "assistant", "content": answer})
            if not calls:
                missing = analysis.missing_from(answer, self.toolbox.analysis) if self.toolbox.analysis else []
                if missing:  # a list of contradictions must be complete, whatever the model leaves out
                    answer = answer.rstrip() + f"\n\n**{self.also_found}**\n" + "\n".join(f"- {x['what']}: {x['why']}. Fix: {x['fix']}." for x in missing)
                    self.messages[-1]["content"] = answer
                leech = leech_left_out(answer, self.toolbox.only_leech, self.german)
                if leech:  # losing the only leech is easy to overlook, so the warning never depends on the model
                    answer = answer.rstrip() + f"\n\n**{self.also_found}**\n" + "\n".join(f"- {x}" for x in leech)
                    self.messages[-1]["content"] = answer
                return answer.strip()
            for c in calls:
                fn = c["function"]
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                self.log(f"(PoB: {fn['name']} {json.dumps(args, ensure_ascii=False) if args else ''})")
                result = self.toolbox.run(fn["name"], args)
                self.messages.append({"role": "tool", "tool_name": fn["name"], "content": result})
        return "Stopped: too many tool calls in a row."
