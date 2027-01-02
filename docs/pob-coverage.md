# What Path of Building calculates

Path of Building dev-fcd1c1804, passive tree 1_0. Distinct modifier lines of the passive tree, item modifiers, runes and uniques; numbers do not count as a difference.

| Topic | Lines | calculated | in part (ignored) | not understood | no effect | never read | Not counted |
|---|---:|---:|---:|---:|---:|---:|---:|
| All | 6751 | 4713 | 553 | 1347 | 80 | 58 | 30 % |
| Impale | 29 | 3 | 7 | 19 | 0 | 0 | 90 % |
| Stealth, Darkness, Shades, Ambush | 61 | 16 | 15 | 30 | 0 | 0 | 74 % |
| Bleeding | 95 | 45 | 15 | 33 | 0 | 2 | 53 % |
| Poison | 88 | 50 | 9 | 29 | 0 | 0 | 43 % |
| Traps and Hazards | 58 | 33 | 2 | 22 | 0 | 1 | 43 % |
| Critical hits | 260 | 202 | 21 | 35 | 1 | 1 | 22 % |
| Evasion and Deflect | 135 | 108 | 9 | 18 | 0 | 0 | 20 % |
| Armour and Break | 189 | 133 | 15 | 34 | 2 | 5 | 30 % |
| Energy Shield | 175 | 122 | 22 | 28 | 0 | 3 | 30 % |
| Mana | 278 | 184 | 27 | 62 | 1 | 4 | 34 % |
| Leech and Recoup | 96 | 67 | 16 | 13 | 0 | 0 | 30 % |
| Charms and flasks | 181 | 100 | 19 | 52 | 0 | 10 | 45 % |
| Cooldowns | 30 | 18 | 3 | 9 | 0 | 0 | 40 % |
| Marks and Curses | 127 | 88 | 12 | 24 | 2 | 1 | 31 % |
| Minions and Companions | 210 | 136 | 26 | 47 | 1 | 0 | 35 % |

"In part": PoB recognises the start of a line but not the rest, and then ignores the whole line. That hits lines such as
"increased Damage against High Alert Enemies". A calculated line can still depend on a checkbox in the Configuration tab: "with Ambushing Skills" counts
only while "Are you in Stealth?" is on, and then for every attack. The table counts lines, not their weight in a build.

Impale deserves a note: the few lines counted as calculated change nothing either, because PoB's calculation sets the Impale chance to 0.

Made with `python -m poe2_assistant.coverage pob <builds>`; the builds were seven synthetic ones of different classes.
