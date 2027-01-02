# PoE2 Build Assistant

A local AI assistant for Path of Exile 2 that works with **any character**.
It runs entirely on your own machine: a local language model (via [Ollama](https://ollama.com))
does not calculate anything itself, it calls [Path of Building (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
as a tool. So the numbers always come from PoB, never from the model's memory.

> Status: version 0.7.1, with newer features on `main`. Build overview, character import, item comparison and crafting, passive points and respec, support gems, the upgrade plan and a browser UI with the passive tree work.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Purpose

For players who want to make build decisions with real numbers without operating PoB by hand every time:

- Paste an item from the game → comparison with the equipped item (damage per skill, life, EHP, resistances, attributes) → recommendation
- Use, craft or sell: a pasted item's modifiers are recognised with tier (and the best tier its item level allows), prefix or suffix, and free slots. The tool shows what the best modifier for each free slot would add, the weakest modifier to replace, and how many top-tier modifiers it has. It knows no prices: for selling it points to the trade site, where you search yourself.
- What a replacement needs: for every equipped slot, the resistances and attributes the build would miss with that slot empty (the minimum a replacement must bring, e.g. for a trade search), and the life, EHP and damage the item carries
- Trade filter per slot: item class, maximum level and attribute requirements, minimum resistances and attributes (as the trade site's pseudo stats), what to keep from the worn item (life, movement speed, …) and weights for two weighted sums (damage and defence) of the most valuable modifiers, to copy as text. **Search on the trade site** opens the site in your browser with these filters already set (optionally with item rarity). The tool never searches the trade site itself: you click the link, search and buy yourself
- Price check (optional): [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2), a separate program, shown next to the item comparison; see [Exiled Exchange 2](#exiled-exchange-2-optional)
- Paste a jewel → tried in every jewel socket of the passive tree that is allocated or a few points away (path included)
- Summarise the build and point out weaknesses. The overview lists mechanics of the build that PoB does not calculate, or only with a setting that is off (Ambush, Darkness, Stealth, Jagged Edge shards and others), so they are not missing from the number unnoticed
- Realistic conditions: if the main skill crits so often that 4 seconds without a crit are rare (25 % or less), the tool switches PoB's "Have you Crit Recently?" on and says so, because bonuses for "no Critical Hit recently" would otherwise be counted as always active
- Passive points: which reachable nodes give the most damage or EHP per point (path included), and what a single node gives or costs when respeccing it. Nodes that only work under a condition say so next to their value: a "Critical Hit Recently" condition is weighted by how often it holds against a single target, and nodes that need Full Life (when the configuration says always), take damage from mana while the mana balance is negative, or only work against rare and unique enemies are flagged
- Quest progress: tick the quest rewards you have and set the current act; every calculation uses them. They are stored per character in `quests.json` and laid over the build's Configuration settings, so a re-import in PoB does not reset them. PoB's quest list after Act 4 does not match PoE2 1.0 yet, so those entries are replaced by the tool's own 1.0 list (`lua/quests_1_0.lua`: Act 5 and endgame boons), applied as a Custom Modifier group. Path of Building removed its quest options in December 2026 (dev branch); with such a version the tool applies acts 1 to 4 from its own list as well (`lua/quests_act1_4.lua`, taken from PoB's earlier data), and takes over the choices an older PoB saved in the build. Newer PoB versions import quest rewards as free passive nodes, exactly as the character has them in game; when the build has such nodes, the tool adds no quest rewards and the Quests view only shows them (the act penalty stays adjustable).
- Item crafting: choose a base type and item level, add up to 3 prefixes and 3 suffixes (jewels: 2 and 2, tried in a passive tree socket of your choice, path included; flasks and charms: 1 and 1, calculated while in use, with their own values such as life recovered, duration and charges) (normal, essence and desecrated modifiers from PoB's data, with tiers) and compare the result with the worn item. Weapons and armour get sockets up to their base's limit, with any rune or soul core PoB allows there; each one's gain is shown in the list. Each modifier names the essences that guarantee it (and which tier they give). An omen panel lists the crafting omens that fit the item as it stands (for example the one that makes the next Exalted Orb add only a suffix when the prefixes are full), with all crafting omens to look up; omen effects come from poe2db.tw, because PoB has no omen data. The modifier list shows what each modifier would add, sortable by damage, EHP, life, resistances and more. The assistant can name the best modifiers for a slot.
- More support sockets: the best combination of supports for that many sockets, calculated together; supports that add no damage are replaced first. The tool names the Jeweller's Orb needed (Lesser for the 3rd socket, Greater for the 4th, Perfect for the 5th; at most 5)
- Anoint: rates every notable an amulet can allocate by damage and EHP, with the distilled emotions it needs (no prices), and points out an amulet without one
- For Ambush and Darkness: passives and anoints PoB counts as 0, in a list of their own with an own estimate for one Ambush hit, never mixed with DPS
- Free jewel sockets: the empty ones within 4 points and what a good rare jewel (three best modifiers, average rolls) would add there
- Respec: what every allocated passive is worth, the best reachable targets per point (up to 7 points away) and a respec suggestion that keeps the tree connected. Nodes whose mechanic PoB does not calculate (Ambush, Darkness, Stealth, Shades, Shadowcloak, Glory, Jagged Edge shards, High Alert, Impale) are marked and never suggested for removal.
- Stat weights: what a modifier (e.g. +50 life, 10 % attack speed) would add to damage, EHP and the mana balance; without input a standard set
- Item bases: the same modifiers on every base of a weapon or armour class, to pick the best base
- Gem levels: what a skill gains at higher levels of its skill gem, with the character level each level needs
- Support gems: what each current support of a skill is worth, which supports would add the most, and the best swap for the weakest one. Supports that do nothing for the skill (or only for another part of it) are marked. With a negative mana balance, the Gems view lists supports that fix it (Spirit, leech, regeneration, lower cost) with what each costs in damage
- Upgrade plan per character: an ordered list of planned upgrades that the assistant keeps for you. Entries can have a measurable target (e.g. cold resistance 75), which is checked against the current build. A weak spot check lists facts for the plan: resistances below maximum, missing attributes, empty slots, the main skill's mana cost against regeneration, the lowest maximum hits, evade chance, skill gems below the level the character could use, weapons and armour with old base types, chaos resistance in the endgame, and the level and attribute limits for trade searches. An entry made from an item comparison keeps the item, so it can be recalculated later. The plan checks itself against the current build: it flags entries whose target is reached, entries marked done that are not, items that were replaced in the meantime, and calculations made before the build changed.
- Character import: a character is imported by its name in game through the Path of Exile API, with the login saved in Path of Building. Reload imports it again.

Maintainer: [prevenom](https://github.com/prevenom). Please report questions and bugs as issues.

The assistant replies in the language set in `config.toml` (`[assistant] language`, default English).

### Principles

- **No fine-tuning:** a trained model would invent mods and gems and be outdated after every patch.
  PoB provides the data and the calculations instead.
- **Whatever can be calculated is calculated by the tool, not the model:** which slot gains the most, whether attributes
  are still sufficient, how resistances change. The model only phrases the answer.
- **Character data stays local** in one folder per character and does not belong in the repository.
- **No automated trading:** the tool does not search or buy on the trade site and does not message sellers.
  At most it describes what to look for; you do the trading yourself.

## Architecture

- **Python 3.11+**, standard library only
- **Ollama** with a model that supports tool calling (tested: `qwen3:30b` on a GPU with 32 GB)
- **Path of Building (PoE2)** as the calculation engine, started without a window through PoB's own LuaJIT runtime

```
User ── question / item text ──▶ agent.py ──▶ Ollama (language model)
                                    ▲               │ tool call
                                    │               ▼
                                tools.py ◀── pob.py ── lua_runner.py ── PoB (lua/*.lua)
                           (condenses results
                            to the changes)
```

| Path | Contents |
|---|---|
| `src/poe2_assistant/__main__.py` | Terminal entry point, character selection, reading notes |
| `src/poe2_assistant/config.py` | Reads `config.toml` |
| `src/poe2_assistant/builds.py` | Character folders and build files |
| `src/poe2_assistant/poe_api.py`, `importer.py` | Character import from the Path of Exile API with PoB's login |
| `src/poe2_assistant/updater.py` | Updates the installed Path of Building and the tool itself |
| `src/poe2_assistant/exchange.py` | Exiled Exchange 2 as an optional companion: install, start, its stat list |
| `src/poe2_assistant/trade_link.py` | The link that opens the trade site with a slot's filters set (no request to the site) |
| `src/poe2_assistant/history.py` | Build history (a snapshot whenever the build file changed) |
| `src/poe2_assistant/agent.py` | Conversation loop with Ollama, system prompt, item detection |
| `src/poe2_assistant/tools.py` | Tools for the model; condenses PoB's results |
| `src/poe2_assistant/knowledge.py`, `estimates.py`, `knowledge_data/` | [Knowledge base](docs/knowledge-base.md) for mechanics PoB does not calculate, with own estimates (Shadow only so far) |
| `src/poe2_assistant/analysis.py` | [Build analysis](docs/knowledge-base.md#build-analysis): what a build lives on, contradictions, bottlenecks, wasted modifiers (Shadow only so far) |
| `src/poe2_assistant/combat.py` | [Simulated boss fight](docs/knowledge-base.md#simulated-fight) with Stealth, Ambush, Darkness, Shades and Eclipse (Shadow only so far) |
| `src/poe2_assistant/plan.py` | Upgrade plan per character (`plan.json`, readable copy `plan.md`) |
| `src/poe2_assistant/pob.py` | Calls the Lua scripts and reads the JSON result |
| `src/poe2_assistant/lua_runner.py` | Starts PoB without a window (one process per call) |
| `src/poe2_assistant/server.py` | Local web server for the browser UI and its JSON API |
| `src/poe2_assistant/web/` | Browser UI (plain HTML, CSS and JavaScript, no build step) |
| `src/poe2_assistant/lua/` | Lua scripts that run inside PoB, e.g. `build_info.lua`, `compare_item.lua`, `craft.lua`, `passives.lua`, `gems.lua`, `tree.lua`, `jewels.lua`, `import.lua`; `common.lua` holds shared code (quest rewards, conditions) |
| `docs/` | Technical documentation, e.g. [how to add a tool](docs/adding-a-tool.md) |
| `AGENTS.md` | Instructions for AI agents (Claude Code, Codex, Cursor, Copilot and others): installing the tool, using its HTTP and Python API for a character, which tool answers which question, and working on the code. `CLAUDE.md` points to it |
| `tests/` | Tests that need neither PoB nor Ollama |
| `config.example.toml` | Example configuration (contains no credentials) |

## Interfaces

- **Ollama:** HTTP API `POST /api/chat` with tool definitions (address in `config.toml`, default `http://127.0.0.1:11434`).
- **Path of Building:** a local clone of PathOfBuilding-PoE2. The tool uses `src/HeadlessWrapper.lua`, the build calculation
  (`calcsTab:GetMiscCalculator`) and the item class. PoB itself is not modified.
- **Build files:** PoB builds as XML, as PoB saves them.
- **Browser UI:** `http://127.0.0.1:8766` by default (`--host`, `--port`). Tree graphics are read from your PoB clone (`src/TreeData`), not bundled.
- **Path of Exile API:** only for the character import (`api.pathofexile.com`), with the login you made in Path of Building; the tool asks for no password. Apart from that, the tool only contacts GitHub (`api.github.com`, `codeload.github.com`) for updates, and setup and Ollama for downloads. The trade site is only linked, never searched.

## Setup

Asking an AI agent to set it up or use it for you? Point it to [AGENTS.md](AGENTS.md): it has the installation without prompts, the HTTP and Python API, which tool answers which question, and the rules the agent must follow.

Windows 10 or 11. Everything is set up automatically; nothing else needs to be installed first.

1. **Get the tool:** download the zip of the latest release and unpack it, or clone the repository.
2. **Run `setup.cmd`.** It installs, inside the tool's folder unless noted:
   - an embedded Python 3.12 (`python\`, no system-wide install),
   - the latest Path of Building for PoE2 (`pob\`; running setup again updates it and keeps your login and builds),
   - Ollama for your Windows user and a language model that fits your graphics card
     (`qwen3:30b` from 22 GB graphics memory, `qwen3:14b` from 11 GB, otherwise `qwen3:8b`),
   - `config.toml` with these settings and the answer language of your Windows (German or English).
3. **Log in once in Path of Building:** start `pob\runtime\Path{space}of{space}Building-PoE2.exe`, open the
   Import tab and log in to your Path of Exile account. The assistant uses this login to import characters.
4. **Run `start.cmd`.** The assistant opens at http://127.0.0.1:8766. Press **+** next to the character list
   and import your character by its name in game.
5. **After an update, run `restart.cmd`.** It stops the running assistant on port 8766 (only this tool's
   Python, nothing else on that port), closes its `start.cmd` window and starts it again in a new window, so it
   also works when started from a script without a console. It opens no new browser tab: open pages reconnect by themselves.

Options: `setup.cmd -Model qwen3:14b` (another model), `-PobDev` (Path of Building's development branch with
fixes that are not released yet; numbers can differ from the release), `-SkipOllama` (use an Ollama you set up yourself),
`-Autostart` (start the assistant when you log in to Windows), `-Language English`.

Manual setup: copy `config.example.toml` to `config.toml`, point `[pob] path` to a Path of Building (PoE2)
folder that contains `runtime\` and `src\`, and start with `PYTHONPATH=src python -m poe2_assistant --serve`
(Python 3.11 or newer, no extra packages).

### Exiled Exchange 2 (optional)

`setup.cmd -ExiledExchange` adds [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) (MIT), the price checker many players know. It is used like Path of Building: its own program from its official releases (checked against the published checksum), in `ee2\`, nothing of it copied or rebuilt here.

- **Items → Price check** hands the pasted item to it and shows its price window next to the comparison, in the look of this tool; it starts the program if needed (local port 8770). Its page passes through a small relay on this PC (port 8771) that only adds a style sheet and the hand-over. While it runs, its hotkeys and overlay work in the game too.
- League and other settings are its own: Shift + Space in the game. If it searches another league than the one your character plays in (known since the last Reload from the game), the tool warns and links to the page where you change it.
- Above the price window the tool names the modifiers that probably decide the price. Exiled Exchange 2 itself ticks only life and resistances of a rare item; the tool also ticks modifiers of tier 1 and 2 (tiers from Path of Building). Tick or untick what you like, then press Search.
- It serves a list of the trade site's stats. With it, the trade filter marks stats that exist twice as **(Local)** where the item has the local version (for example `+# to Armour (Local)` on boots). The list is kept after the first start.
- It updates with the other updates, while it is not running; `[updates] exiled_exchange = false` turns that off.

It queries the trade site through endpoints that Grinding Gear Games does not document. Such tools have been tolerated for years, but GGG does not approve any; you use it at your own risk. This tool itself sends no request to the trade site.

### Branches

Every install updates itself from `main`, so `main` only gets finished, tested work. Development happens on `dev`; changes reach `main` through a pull request that the maintainer approves (`main` is protected and accepts nothing else). `.github/workflows/tests.yml` runs the tests on Windows and Linux for every push and pull request, and `main` only accepts a pull request whose tests passed.

Updates are checked before they count: a new Path of Building must pass a test calculation (a new build and a character of the install) before it replaces the old one, and a new version of the tool must load and calculate with the installed PoB before it restarts; otherwise it is undone.

### Releases

Tag a commit on `main` (e.g. `v0.7.0`) and push the tag: `.github/workflows/release.yml` runs the tests and attaches a zip of the
repository at that tag to a new GitHub release, with the notes from `docs/releases/<tag>.md` if that file exists. The zip contains `.tool-version` with the commit, so the self-update knows the installed version.

## Usage

### Browser UI

```
poe2-assistant --serve
```

Then open http://127.0.0.1:8766. One window for everything: overview, the passive tree (drawn with PoB's own graphics, with the best reachable nodes highlighted), item comparison, crafting, support gems, the upgrade plan, and the assistant chat. It adapts to any screen, from a phone to an ultra-wide display such as 2560 × 720.
The look follows Apple's 2026 design language: navigation, toolbar, chat and panels float as glass surfaces over the passive tree, which runs edge to edge underneath. With "reduce transparency" turned on in the system settings, the surfaces become solid.
The interface uses the answer language from `config.toml` (`[assistant] language`); English and German are available. Translations live in `src/poe2_assistant/web/i18n.js`.

Also in the UI: **Ctrl+K** searches views, actions, characters, passive nodes and stats, or sends the text to the assistant; on wide screens a stats rail shows the key numbers at all times; the tree has a node search and a **heat map** that colours every reachable node by its gain per point; the overview keeps a **history** of the build (a snapshot whenever the build file changed, with what changed).

Some embedded browsers, for example display widgets, only open `https://` addresses. For those, set a certificate and key under `[server]` in `config.toml`; the server then answers http and https on the same port. The certificate must be trusted on the device and cover the address you open.

To use it from a phone or tablet on your home network, start it with `--host 0.0.0.0` and open `http://<your PC's address>:8766` there. The server has no login: only do this on a network you trust.

### Terminal

```
poe2-assistant --character my-ranger
```

Type a question or paste an item text (hover the item in game and press Ctrl+C),
then send it with an empty line. If there is only one character folder, `--character` can be omitted.

A single question without a conversation:

```
poe2-assistant --ask "Summarise my build briefly."
```

## Operation, maintenance and development

- **Updates of Path of Building and the game:** all game data comes from PoB, so a game patch reaches the tool through a PoB update. The PoB that `setup.cmd` installed updates itself: the running assistant checks when it starts and every 6 hours, downloads a newer version (the latest release, or the newest development commit if you set up with `-PobDev`), keeps your PoB login and builds, and recalculates. While Path of Building itself is open, the update waits. A PoB folder of your own is never touched: update it with `git pull`.
- **Updates of the tool itself:** at the same times the assistant checks GitHub for a newer version of itself. A git clone is fast-forwarded (only on `main` and without local changes); a folder from a zip download gets the newest files, while `config.toml`, `characters\`, `tls\`, `python\` and `pob\` stay. Then it restarts with `restart.cmd` and the browser page reloads by itself.
- **Turning updates off:** `[updates] pob = false` or `tool = false` in `config.toml`.
- **Reload in the browser UI:** imports the character again from the Path of Exile API when its `character.toml` has `poe_character`; otherwise it reads the build file again. If another local tool can re-import the character and rewrite that file, put its address in the character's `character.toml` as `refresh_url = "http://127.0.0.1:<port>/<path>"`; Reload then calls it with POST first. Only addresses on this PC are accepted.
- **After re-importing the character:** save it in PoB. With `character.toml` pointing at that file, nothing else is needed; otherwise copy the new XML into the character folder.
- **Different model:** set `[ollama] model` in `config.toml`. The model must support tool calling.
- **Answer language:** set `[assistant] language` in `config.toml`, e.g. `"German"`.
- **New tool:** see [docs/adding-a-tool.md](docs/adding-a-tool.md).
- **Tests:** `python -m unittest discover -s tests`
- **Question catalogue:** `python tests/ask_questions.py <build.xml>` asks the local model and checks the answers (needs PoB and Ollama)
- **Run time:** every PoB call reloads the build (about 3 seconds); an answer takes 15–35 seconds in total.

## Known limitations

- **Minion builds:** for a minion skill, "damage" is the minions' DPS as PoB calculates it (the player's own is 0 there).
- The list of **mechanics PoB does not calculate** (Ambush, Darkness, Stealth and others) names the ones known so far; most come from the Shadow's tree. For other classes, such effects are caught when PoB has no calculation for a gem's stat, and otherwise not: compare the numbers with the game. [What PoB calculates](docs/pob-coverage.md) has the full count.
- The **knowledge base**, the build analysis and the simulated fight cover the Shadow only. Everything PoB calculates works for every class; [AGENTS.md](AGENTS.md#playing-another-class-than-the-shadow) says how an AI agent should work with another class. Its estimates are ranges in "weapon hits", not DPS, and most have not been measured in game.
- **Passive suggestions** rate each node on its own (with its path); the gains of several suggestions are not simply additive.
- Small **attribute nodes** on a path are counted without a stat, because in game you choose +5 Str, Dex or Int for each.
- **Ascendancy points** are not part of the suggestions.
- **Support gems** are rated by damage of the chosen skill only. Supports whose effect depends on a condition use PoB's configuration of the build.
- Support gems **without a gem tier** in PoB's data are listed separately and never recommended directly: some no longer exist in the live game (e.g. Bleed I-IV), others are lineage supports that only drop.
- Supports with a **usage condition** (e.g. Hit and Run: only after moving a distance) are shown as "up to": PoB counts their bonus as if always active.
- All numbers use the conditions set in the build's **Configuration tab** in PoB, plus the quest progress and the crit assumption described above; the Gems view lists them, and marks the ones the assistant set.
- **Jewels:** unallocated sockets up to 4 points away are tried; their numbers include the passives on the path.
- "If added" assumes a free support socket in the skill gem. For more sockets, the tool names the Jeweller's Orb, but it does not read how many sockets the gem has in game.
- The chance of a crit within 4 seconds uses the main skill's hits per second against **one target**. In packs crits come much sooner, so "no Critical Hit recently" bonuses are worth even less there. A respec that changes the crit chance does not recalculate that chance.
- The gem rating takes about half a minute, because every candidate needs a full recalculation.
- **Making a plan** relies on the language model's judgement. With `qwen3:30b` the tool's numbers are reliable, but the model's own priorities are not always sensible (in a test it put chaos resistance first and made up a search value). Best results: ask for specific comparisons first, then tell it which entries to save.
- Plan targets are "at least" values; a new target that is already reached is rejected, because that is usually a percentage passed as an absolute value.
- The browser UI has **no login**. It only listens on this PC unless you start it with `--host`.
- Removing an allocated passive also removes every node that is only connected through it, as in PoB.
- **Crafting** uses PoB's modifier data, which has no roll weights: the tool shows which modifiers can roll and what they are worth, not how likely they are or what they cost. A modifier's gain is measured on top of the modifiers already chosen, with the roll set under "Rolls" (highest by default). Time-Lost jewels show their radius modifiers, but PoB rates those only by what lies in the radius of the chosen socket.
- Item lines that PoB does not understand are listed in the answer and are missing from the calculation.

## License

MIT, see [LICENSE](LICENSE). Path of Building is a separate project of the PoB community; it is only called, not bundled.
