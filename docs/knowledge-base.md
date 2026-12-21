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

The model reaches it through the tools `look_up_mechanic` and `estimate_mechanic`.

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
