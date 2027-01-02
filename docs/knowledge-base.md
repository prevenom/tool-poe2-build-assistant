# Knowledge base

Path of Building leaves out much of what makes some builds work ([what it calculates](pob-coverage.md)). The knowledge base closes that gap
for the assistant: it explains how mechanics work and connect, and gives own estimates where PoB has no number. So far it covers the **Shadow**
(Assassin and Infiltrator). It describes the class, not a particular build.

## Parts

| File | Contents |
|---|---|
| `knowledge_data/shadow.json` | Entries in our own words: effect, formula, conditions, what feeds it, what it feeds, conflicts, what PoB does with it, status, open questions, sources |
| `lua/knowledge.lua` | Reads the live game text (passives, gems, uniques, dagger and claw bases, coins, game constants) from the installed PoB |
| `knowledge.py` | Looks up entries and game text, works out what produces and uses a resource, notices changed texts |
| `estimates.py` | Own estimates as ranges, in "weapon hits" instead of DPS, with every step and assumption |
| `coverage.py`, `lua/coverage.lua` | Inventory of what PoB understands and calculates |
| `tests/questions_shadow.json`, `tests/ask_questions.py` | Question catalogue for the local model, with and without the knowledge base |

The model reaches it through the tools `look_up_mechanic`, `estimate_mechanic` and `analyse_build`.

## Build analysis

`analyse_build` (`analysis.py`, `lua/analyse.lua`) says what a Shadow build lives on, with reasons. `analyse.lua` takes every item line and every
allocated passive away once and recalculates the build in PoB, which takes about 5 seconds. `analysis.py` then applies fixed rules; no language
model is involved.

- **Engine:** Impale and blades, Darkness and Ambush, Shade copies, Necrotic Poison, or Traps: which parts are there, which are missing, and an own
  estimate. The main one is judged by its parts and by how much of the build feeds it, not by measured damage.
- **Contradictions:** parts that cancel each other. Every rule names the entry it rests on, and a test checks that the entry exists. If the model
  lists contradictions but leaves some out, the agent adds them to the answer.
- **Bottlenecks:** mana, Darkness, rare Ambushes, resistances, the weakest damage type.
- **Wasted:** lines that do nothing, passives that cost damage, lines for a mechanic the build does not use. Lines PoB ignores although they work are
  listed separately, and so are bonuses PoB counts as always on (Full Life).

`python tests/make_shadow_builds.py <folder>` writes five synthetic builds, one per engine except Shade copies and one full of contradictions; ask the
local model about them with `python tests/ask_questions.py <folder> --catalogue questions_builds.json`.

## Simulated fight

`simulate_fight` (`combat.py`, `lua/combat.lua`) plays 60 seconds against one boss. PoB supplies damage, speed, cost and cooldown of every part of every
attack, once more with the "with Ambushing Skills" bonuses it otherwise leaves out. PoB's setting "Are you in Stealth?" is switched off for this. The simulation adds Stealth, Ambush, Darkness, Shade copies, Eclipse, Dark
Torture, Heavy Stun and mana, by the rules in the game's texts. It tries many simple orders of skills and reports the best one.

- **The result is a range.** `ASSUMPTIONS` lists what the texts leave open; a careful and a best run bracket it, and the result says how much each
  open question matters.
- **Comparing an item:** `simulate_fight` with `item_nr` puts the pasted item on and plays both builds with the same orders of skills. Two separate results
  must not be compared: several orders are often about equally good, and a small change of gear swaps the best one. Every order that comes within 10 % of
  the best is listed with its own change. Runes stay on the worn item, so a pasted item without them can lose the build's only mana leech; the result says so.
- **Comparing passives:** `remove_passives` and `add_passives` (exact names) do the same for the tree, for passives PoB shows with 0 %. What hangs on a
  removed passive goes too; added ones bring their path. `evaluate_passive` plays this fight by itself when a passive is
  about Ambush, Darkness, Shades, Stealth, High Alert, Eclipse or Glory.
- **List "For Ambush and Darkness"** (`suggest_passives`, `anoint_options`, Tree view): the gain of ONE Ambush hit of the main skill with full Darkness.
  Lines about Ambushing Skills and High Alert go into PoB as plain attack modifiers on top of those the build already has; more maximum Darkness
  counts 2 % more damage per point times the increased amount consumed. Passives without a number are listed as text. It is no DPS value.
- **"Are you in Stealth?" in PoB:** newer versions count the "with Ambushing Skills" bonuses while it is on, but for every attack. Leave it off for steady
  damage. If it is on, the lists do not add those bonuses a second time.
- **Settings that are off:** a support such as Retreat III shows 0 % while its condition is not ticked in PoB's Configuration. The gem tools name that setting.
- **Anoints and Glory:** notables an amulet allocates count like allocated ones. "Increased Glory generation" speeds up the Glory that Eclipse gets from
  Darkness; that is read from the wording, not recorded in game yet, and the result says so under `assumed`.
- **High Alert:** the game puts nearby enemies on High Alert for 8 s when Stealth is broken. Bonuses against High Alert Enemies count in that time in the
  best run only, because nobody has measured yet whether bosses take it.
- **Heavy Stun:** damage fills the boss's Stun bar; at 100 % it is Heavy Stunned. An Engulfed target explodes then (game text), and the simulation lets
  every further attack that Engulfs explode again as long as the Stun lasts, each time with a Remnant. After a Heavy Stun the next one needs six
  times the damage for 16.5 s (game constants, and it fits the second recording). `while_heavy_stunned` gives the damage in that time.
  Every Hit explodes, those of the second dagger and of Shades included (counted, see below). Speed of the bar and length of the Stun are ranges from
  the recordings below, always for a map boss.
- **A boss that leaves:** `if_the_boss_leaves` plays 30 seconds in which the boss cannot be Hit for 7 s once (as in the fifth recording), averaged over
  many moments of leaving. It says what that costs and whether Eclipse should be kept for the return when the boss is about to leave; that answer changes with the order of skills, so
  gains below 5 % are called what they are. Assumed, not measured:
  Glory and the Stun bar stay as they are meanwhile, and a Heavy Stunned boss leaves only after the Stun.
- **Differences below about 5 %** say nothing: the timing of Eclipse and Stealth moves the result by that much.
- **Not covered:** Blade Vortex, Poison, Bleeding, Impale damage, Traps, skills that wait for an enemy Hit, movement, and that enemy
  armour holds back small Hits more than large ones. It is not PoB's DPS and no promise.
- **Sources of the two most important numbers:** a Shade's copy deals 50 % less damage (keyword text on echoing Skills); the dash of Shadow Assault is
  repeated by all Shades without that penalty (gem text and the stat `skill_duplicants_ignore_inherent_damage_penalty`). Measured, the dash does far less:
  see below.

### Measuring in game

**Shadow Assault without Ambush is measured** (three recordings, one boss with 196 readable Hits and one rare monster): a Final Strike deals about as much as
one dash with one dagger, and each further Shade adds 0 to 20 % of a dash, not 100 %. How much damage the copy of an Ambush deals is still open.

**Six ordinary boss fights** (all skills; 1.55, 1.78, 3.18, 2.50, 3.58 and 2.02 million life), damage per second during Eclipse:

| Phase | Fight 1 | Fight 2 | Fight 3 | Fight 4 | Fight 5 | Fight 6 |
|---|---|---|---|---|---|---|
| 1 to 4 Shades, boss not stunned | - | 52,000 | - | - | - | - |
| about 5 to 7 Shades, boss not stunned | 272,000 | - | 166,000 | 164,000 (2 to 7 Shades) | 300,000 and 146,000 | 219,000 |
| boss Heavy Stunned, hardly any Darkness Remnants | - | 222,000 | - | - | - | - |
| boss Heavy Stunned, many Darkness Remnants | 347,000 | - | 570,000 | 362,000 | 288,000 (fewer Remnants) | 604,000 (fewer Remnants) |

An Engulfed target explodes when it is Immobilised (game text), and Blade of Night on a Heavy Stunned boss sets off explosion after explosion.
Fight 4 proves it: with Dark Fortune every Remnant grants 5 Shadowcloak, and that counter stood still at 90 until the Stun and then rose to 755 in 4.3 s, which
is 133 Remnants. Once the fight had settled, one Blade of Night with 5 Shades left 10 to 12: 2 daggers x (you + 5 Shades) = 12. So every Hit explodes, and
all Shades repeat the attack. The damage of a single copy or explosion cannot be told apart in the clips.

In fight 5 the same counter showed only 38 Remnants in 4 s with 5 Shades, although the number of Hits and the damage were similar. Either fewer Shades were close
enough to a boss that moves, or the counter only shows Remnants that were picked up. So it does not settle how many Shades reach the boss. Fight 6 had the highest
damage of all with half as many Remnants per second as fight 4, so the counter is no measure of damage. That boss was also
out of reach for 7 s, and it took another 5 s until the next Eclipse: 12 of 29 s with hardly any damage.

**Darkness during Eclipse** (Darkness bar of fights 5 and 6): Eclipse started at 25 to 30 % Darkness, so it needs only full Glory. In its first 3 seconds the bar rose
evenly by 11 and 22 % per second, although the text says 80 % less Darkness gained. So the simulation lets regeneration go on in full and shortens only Darkness from
Remnants and Impales. During the Heavy Stun the bar filled up again, and Eclipse went on until the boss died.

What the same clips say about the Stun bar:

| | Fight 1 | Fight 2 | Fight 3 | Fight 4 | Fight 5 | Fight 6 |
|---|---|---|---|---|---|---|
| damage until the bar was full | 830,000 | 457,000 | 1,050,000 | 922,000 to 1,046,000 | 983,000 to 1,065,000 | 949,000 to 1,118,000 |
| speed against PoB's number for a level 82 map boss | 2.8 times | 5.0 times | 2.2 times | 2.2 to 2.5 times | about 2.2 times | 2.0 to 2.4 times |
| length of the Heavy Stun | over 1.5 s (boss died) | 3 s | over 3.2 s (bar still at 78 %, boss died) | over 4.3 s (bar about half full, boss died) | about 5 s | over 1.8 s (boss died) |

The levels of the six bosses are unknown, so part of the difference in speed can be their lower Stun threshold. For this build the simulation gives up to
411,000 damage per second on the stunned boss in the best run (recorded: 222,000 to 570,000), and 115,000 in the careful one, where the Stun comes later
and only half of the Shades are close enough to copy. It also says: Blade of Night is the better attack during a Heavy Stun, and holding Eclipse back until the bar is half full does not pay.

How to measure: record a boss fight with one skill only. Bosses show a running damage number above the right end of the life bar (yellow after a critical
Hit): its steps are the single Hits, which is far more precise than the bar. Without the number, read how much of the bar each Final Strike takes:

`python -m poe2_assistant.combat 1:2.1 2:4.0 3:6.3` (Shades that dashed : % of the bar lost; run it with `src` on the Python path)

It fits the share with its error. A confirmed value goes into `knowledge_data/measured.json`, as with `dash_copies` there,
and replaces the assumption everywhere.

## Rules for entries

- **Sources, in this order:** game data and the game's own text, official GGG texts, wikis. Guides only give hints, never a source.
- **No Path of Exile 1 knowledge** without a check against PoE2 data.
- **Own words.** Do not copy long texts; the game text is read live from PoB.
- **Status:** `documented` (follows from game data or text), `tested` (measured in game), `uncertain`. What the text leaves open goes into
  `open_questions`, not into the effect.
- **Anchors** name the game texts an entry relies on: `const:`, `node:`, `gem:`, `unique:` or `base:` plus the exact name.

## After a game patch

The fingerprint of every anchor is stored. When a text changes, the assistant marks the entry with RECHECK by itself.

```
python -m poe2_assistant.knowledge check pob             lists the entries to read again
python -m poe2_assistant.knowledge accept pob darkness   after checking (or correcting) that entry
```

Keyword definitions that are not in PoB's data (named in `sources`) have no fingerprint: read them again after a major patch.
