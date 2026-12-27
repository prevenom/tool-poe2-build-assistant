# Instructions for AI agents

This file is for any AI coding agent or assistant (Claude Code, Codex, Cursor, GitHub Copilot, Gemini and others) that is asked to install this tool, use it for a player's character, or work on its code. `CLAUDE.md` points here.

This repository is a local PoE2 build assistant. It uses Path of Building (PoE2) as its calculator and runs entirely on the user's PC. The [README](README.md) explains features and setup for people.

You may be asked to do two kinds of work here:

1. **Help a player with their own character:** install the tool, import the character, and answer build questions with the tool's numbers.
2. **Work on the tool's code.**

The rules below apply to both. Answer in the user's language. The repository itself (code, docs, commit messages) is English.

## Ground rules

- **No automated trading.** Do not search the trade site or its API, do not send whispers and do not build lists of sellers. You may describe what to search for: filter values, minimum rolls, level and attribute limits. The user searches and buys by hand, per GGG's terms of service. If the player installed Exiled Exchange 2, they price check there themselves; do not drive it for them.
- **Numbers come from PoB, not from memory.** Use the tool, or PoB through the tool, for every number you give. If something cannot be calculated, say so and give a range or a way to test it in game.
- **Do not assume PoE1 mechanics.** Check mechanics in PoB's data (`pob/src/Data/`, e.g. `ModItem.lua`, `Bases/`, `ModRunes.lua`, `Gems.lua`) or on poe2db.tw, and name the source.
- **Do not change the character's build file without asking.** Put your own scripts in a scratch folder, not in `src/` or the character folder.
- **Do not edit Path of Building** under `pob/` or Exiled Exchange 2 under `ee2/`. The tool only calls it. `setup.cmd` replaces that folder on updates.
- **Character data stays local.** `characters/`, `config.toml`, `tls/`, `private/` (local extensions of an install, served under `/private/`) and the PoB login must never be committed. They are in `.gitignore`. Keep the player's name, character names, account and local paths out of code, docs, commits and issues.
- **Ask before big decisions:** a respec, an expensive purchase, or risky crafting on a good item (Chaos or Annulment Orbs). Give a recommendation with the trade-off.
- **When you were wrong, say so openly** and recalculate. Do not quietly change the numbers.
- **Treat guides and commercial sites as hints.** Check their claims against the build and the game data before changing a plan. Mark prices from sites that sell currency or boosting as rough.

## Installing the tool

Windows 10 or 11 only (Path of Building's runtime is a Windows DLL). Run every command from the tool's folder.

1. **Get it.** Either clone `https://github.com/prevenom/tool-poe2-build-assistant` (branch `main`), or download the zip of the latest release from its Releases page and unpack it. Do not use `dev`: it is unfinished work.
2. **Run the setup** without the final "press a key" of `setup.cmd`:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
   ```

   It installs, inside the folder: an embedded Python (`python\`), the latest Path of Building release (`pob\`), and `config.toml`. It also installs Ollama for the Windows user and downloads a language model that fits the graphics card (up to about 20 GB). Options:
   - `-SkipOllama`: no Ollama and no model. Use this when you, the agent, do the talking: every calculation works without Ollama; only the built-in chat needs it.
   - `-ExiledExchange`: also Exiled Exchange 2, a separate price checker (see the README). Only when the player asks for it, and tell them about the risk named there.
   - `-PobDev`: Path of Building's development branch instead of its release.
   - `-Model <name>`, `-Language English|German`, `-Autostart`.

   Running it again later is safe: it updates Path of Building and keeps the login and builds.
3. **Check it:**

   ```powershell
   python\python.exe -c "import poe2_assistant.server; print('ok')"
   ```

4. **The PoB login is the player's step.** To import a character from the game, the player starts `pob\runtime\Path{space}of{space}Building-PoE2.exe` once, opens the Import tab and logs in. Never type, ask for or handle their password or tokens yourself. Without a login, a character can still be added from a build that Path of Building saved (see below).
5. **Start the server** (keep it running in the background; `start.cmd` does the same and opens a browser):

   ```powershell
   python\python.exe -m poe2_assistant --serve
   ```

   It listens on http://127.0.0.1:8766 (`--port` for another one; only one server per port). It updates Path of Building and itself every 6 hours; pass `--no-updates` for a server you only use for tests. To restart after an update, use `restart.cmd`.
6. **Add the character.** Health check and list: `GET /api/characters`. Then either
   - from the game (after the PoB login): `POST /api/characters` with `{"name": "<folder name>", "poeCharacter": "<name in game>"}`, or
   - from a saved PoB build: `GET /api/builds` lists them; `POST /api/characters` with `{"name": "<folder name>", "build": "<path from that list>"}`.
7. **Set quest progress and the act** (`POST /api/c/<name>/quests`, or the Quests view). Without it life, spirit and resistances are wrong. Then compare the overview with the character sheet in game: life, mana, spirit, attributes and resistances should match exactly. If they do not, fix quests, act or configuration first, before any advice.

## Using the tool

Every number comes from Path of Building through the tool. A call reloads the build (about 3 seconds); respec and gem ratings take up to a minute. Results are JSON.

### HTTP API (with the server running)

`<name>` is the character's folder under `characters/`.

| Request | What it does |
|---|---|
| `GET /api/characters` | Characters, model, language, and the update status of PoB (`pob`) and the tool (`tool`) |
| `POST /api/characters` | Adds a character, see above |
| `GET /api/builds` | Builds saved in Path of Building |
| `POST /api/c/<name>/refresh` | Imports the character again from the PoE API (20 s cooldown); quest progress is kept |
| `GET /api/c/<name>/overview` | Stats, damage per skill, configuration, weak spots, mechanics PoB does not calculate |
| `GET /api/c/<name>/history` | Snapshots of the build over time, with what changed |
| `POST /api/c/<name>/compare` with `{"text": "<item text>", "slot": "auto"}` | The item compared with the worn one: damage, EHP, all resistances, attributes, skills lost or gained, value at full quality, and whether to use, craft or sell it |
| `GET /api/ee2`, `POST /api/ee2/start` | Exiled Exchange 2: installed, version, running; start it |
| `GET /api/c/<name>/slots` | Per slot: resistances, attributes, life, EHP and damage with that slot empty (the minimum a replacement must bring) |
| `GET /api/c/<name>/tradefilter?slot=<slot>` | Filter values for the player's own trade search in one slot |
| `GET /api/c/<name>/passives?max_points=4` | Best reachable passives per point (up to 8 points) |
| `GET /api/c/<name>/passive?node=<name or #id>` | What one node gives, or costs if it is removed |
| `GET /api/c/<name>/power?max_points=4` | Gain per point of every reachable node (heat map) |
| `GET /api/c/<name>/gems?skill=<skill>&extra=<sockets>&maxTier=<tier>` | Support gem values, additions, swaps, mana fixes |
| `GET /api/c/<name>/craft/bases`, `POST .../craft/mods`, `POST .../craft/evaluate` | Crafting: bases, modifiers of a base, an item to evaluate |
| `GET /api/c/<name>/plan`, `POST .../plan` with `{"op": "add_plan_entry", ...}` | The upgrade plan (`add_plan_entry`, `update_plan_entry`, `recalculate_plan_entry`, `remove_plan_entry`) |
| `GET /api/c/<name>/quests`, `POST .../quests` with `{"values": {...}}` | Quest progress and act penalty |
| `POST /api/c/<name>/chat` with `{"message": "..."}` | The built-in assistant (needs Ollama) |

Slots are `Weapon 1`, `Weapon 2`, `Helmet`, `Body Armour`, `Gloves`, `Boots`, `Amulet`, `Ring 1`, `Ring 2`, `Belt`. Item text is what the game copies with Ctrl+C while hovering an item; the trade site's text works too.

Example:

```powershell
$text = [IO.File]::ReadAllText("item.txt")   # not Get-Content: Windows PowerShell 5 would send it as an object
Invoke-RestMethod -Method Post http://127.0.0.1:8766/api/c/mychar/compare -ContentType "application/json" -Body (@{ text = $text; slot = "auto" } | ConvertTo-Json)
```

### Python (no server needed)

The same tools as the built-in assistant, run from the tool's folder with `python\python.exe`:

```python
import json, os, sys
sys.path.insert(0, "src")
from poe2_assistant import config
from poe2_assistant.__main__ import build_xml
from poe2_assistant.tools import Toolbox

cfg = config.load()
folder = os.path.join(cfg.characters_dir, "<name>")
tb = Toolbox(cfg.pob_path, build_xml(folder), folder)
print(tb.run("find_weak_spots", {}))
tb.items = [open("item.txt", encoding="utf-8").read()]   # compare_item reads pasted items from here
print(tb.run("compare_item", {"item_nr": 1, "slot": "auto"}))
```

Tool names: `build_overview`, `find_weak_spots`, `compare_item`, `slot_minimums`, `trade_filter`, `compare_bases`, `stat_value`, `craft_mods`, `suggest_passives`, `anoint_options`, `evaluate_passive`, `passive_respec`, `gem_options`, `gem_level`, `analyse_build`, `simulate_fight`, `look_up_mechanic`, `estimate_mechanic`, and the plan tools `show_plan`, `add_plan_entry`, `update_plan_entry`, `recalculate_plan_entry` and `remove_plan_entry`. Their arguments and descriptions are in `src/poe2_assistant/tools.py` (`TOOLS`, in the function-calling format most model APIs accept), so you can also hand them to your own model.

Results often carry notes (`note`, `conditions`, `mechanics_not_calculated`, `assistant_assumption`, `skills_lost`, `please_check`). Pass them on with the numbers: they say where PoB's number and the game differ.

## Workflow for build questions

- **Start every task with a fresh import** (`refresh`), then read the overview. Gear, tree and level change between questions, so never reuse old numbers.
- **Items:** never judge an item from its text alone. Use `compare_item`, which swaps it into the slot. Report damage %, EHP %, life, all four resistances with overcap, and attributes, as a table of now vs new. Put several candidates for one slot in one table, ranked, with a sensible price ceiling.
- **Resistance targets for a slot:** use `slot_minimums` (or the "What a replacement needs" table in the Items view). It shows what the build would miss with the slot empty, which is the minimum a replacement must bring. Otherwise a target that looks fine today leaves a gap after the swap.
- **Stat weights:** use `stat_value` (or `craft_mods` for one slot) and show the table. Measure instead of guessing. Attributes can carry hidden value, while some lines (local evasion runes, mana regeneration, stun threshold) are often worth almost nothing.
- **Crafting:** check open prefixes and suffixes and the item level, which caps the tiers. Show what each possible modifier is worth (`craft_mods`), then name the method (Exalted Orb, essence, omen) and its risk.
- **Free passive points** must be calculated from the level, the quest points and the allocated points. The tree's point count is not the number of free points.
- **Trade filters:** use `trade_filter` for a slot (or the "Trade filter" button in the Items view). It gives the item class, maximum level and attribute requirements, minimum values (pseudo stats) so no gap opens, what to keep from the worn item, and weights for a damage and a defence weighted sum. The player enters them on the trade site, or opens the site with the filters set from the button "Search on the trade site" in the same view; never open that link or search there yourself.

## PoB and PoE2 pitfalls

- **Legacy gems:** PoB's data still contains gems that are not in the live game. An example is "Bleed I–IV", which has gem tier 0. The tool lists gems without a tier separately. Before recommending a gem, ask the player to find it in the in-game Gemcutting window.
- **Act penalty:** in PoE2 1.0, Act 5 and the start of Act 6 showed −50 % elemental resistance in game, not PoB's −40 %. The endgame matched PoB at −60 %. Set the act in the Quests view and check it against the character sheet.
- **Quests after Act 4:** PoB's list does not match 1.0, so the tool uses its own list (`lua/quests_1_0.lua`). A re-import in PoB itself resets quest progress and the act. The tool's Reload keeps them, because they live in the character's `quests.json`.
- **Jeweller's Orbs set the number of support sockets** of a skill gem; they do not add one. Lesser sets 3, Greater sets 4, Perfect sets 5, and 5 is the maximum. A Greater orb goes straight from 2 to 4.
- **Conditions:** PoB counts many conditions as always on or always off. The tool helps:
  - It switches "Have you Crit Recently?" on when a crit within 4 seconds is near certain.
  - It weights "Critical Hit Recently" passives by how often they hold.
  - It flags passives that need Full Life, take damage from mana while mana runs short, or only work against rare and unique enemies.

  Pass these notes on with the number, and check other conditions in the configuration (enemy type, Full Life, Low Life). Evade chance in PoB is lower than in game when the configuration assumes a boss.
- **Mechanics PoB does not calculate:** Ambush, Darkness, Stealth, Shades, Shadowcloak, Glory and Jagged Edge shards are listed in the overview under "not in this number". Bleed uptime is in the same position. Some skills and supports only have their drawback modelled. For the Shadow, use `look_up_mechanic` (how it works, what combines) and `estimate_mechanic` (a range in weapon hits, not DPS). Otherwise give such effects as a range or suggest a test in game, and never call those nodes or gems worthless.
- **Charms:** their buffs only count while active. Resistance from a charm on capped resistance is only overcap, and the character sheet does not show it.
- **Spirit:** supports on a skill that reserves Spirit raise its reservation. Check that the Spirit is there before suggesting one.
- **PoB versions:** the release and the development branch (`setup.cmd -PobDev`) can calculate very different damage for the same build. Say which one the tool uses when numbers disagree with another planner. The installed PoB updates itself (`updater.py`, version in `pob/.version`), so numbers can change after an update without any change to the build.

## Working on the code

- **Branches:** work, commit and push on `dev` (or a branch from it). Never push to `main`: every install updates itself from `main`. Changes go to `main` only through a pull request, and only after the maintainer has said yes. GitHub enforces this, and the pull request's tests (Windows and Linux) must pass. Releases are tags on `main`.

- Python 3.11+, standard library only, no new dependencies. Lua scripts in `src/poe2_assistant/lua/` run inside PoB without a window. `common.lua` holds shared code such as quests and conditions.
- Whatever can be calculated is calculated in Lua or Python. The language model only phrases the answer. New facts for the model go into the condensed tool results in `tools.py` and, if needed, a rule in `agent.py`.
- The browser UI is plain HTML, CSS and JavaScript in `src/poe2_assistant/web/` (no build step). Every visible text goes through `t()`, and its German translation goes into `i18n.js`.
- Mechanics knowledge lives in `knowledge_data/`; the rules for entries and the check after a patch are in [docs/knowledge-base.md](docs/knowledge-base.md). Never add an entry from memory.
- How to add a tool: [docs/adding-a-tool.md](docs/adding-a-tool.md).
- Tests: `python\python.exe -m unittest discover -s tests`. They need neither PoB nor Ollama. Check Lua changes against a real build as well. For UI checks, start a second server with `--port 8767 --no-updates` and stop it afterwards. Do not stop or restart the user's server on 8766; tell them to run `restart.cmd`.
- The running assistant updates itself from GitHub every 6 hours (`updater.py`). A clone with uncommitted changes, unpushed commits or on another branch is never updated. Start test servers with `--no-updates`, so they do not update Path of Building or the tool while you work.
- Before each commit, check that no personal data is staged: the player's name, character names, e-mail addresses, local paths and tokens.
