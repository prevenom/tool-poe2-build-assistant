# What Path of Building calculates

Path of Building dev-4ca8cb203, passive tree 1_0. Distinct modifier lines of the passive tree, item modifiers, runes and uniques; numbers do not count as a difference.

| Topic | Lines | calculated | in part (ignored) | not understood | no effect | never read | Not counted |
|---|---:|---:|---:|---:|---:|---:|---:|
| All | 6709 | 4664 | 567 | 1346 | 78 | 54 | 30 % |
| Impale | 28 | 3 | 7 | 18 | 0 | 0 | 89 % |
| Stealth, Darkness, Shades, Ambush | 61 | 9 | 19 | 33 | 0 | 0 | 85 % |
| Bleeding | 95 | 44 | 15 | 34 | 0 | 2 | 54 % |
| Poison | 87 | 49 | 9 | 28 | 0 | 1 | 44 % |
| Traps and Hazards | 56 | 31 | 2 | 22 | 0 | 1 | 45 % |
| Critical hits | 258 | 197 | 23 | 36 | 1 | 1 | 24 % |
| Evasion and Deflect | 135 | 108 | 9 | 18 | 0 | 0 | 20 % |
| Armour and Break | 189 | 133 | 15 | 34 | 2 | 5 | 30 % |
| Energy Shield | 175 | 121 | 22 | 29 | 0 | 3 | 31 % |
| Mana | 276 | 180 | 27 | 65 | 1 | 3 | 35 % |
| Leech and Recoup | 95 | 66 | 15 | 14 | 0 | 0 | 31 % |
| Charms and flasks | 181 | 98 | 20 | 54 | 0 | 9 | 46 % |
| Cooldowns | 30 | 18 | 3 | 9 | 0 | 0 | 40 % |
| Marks and Curses | 127 | 89 | 12 | 24 | 2 | 0 | 30 % |
| Minions and Companions | 209 | 135 | 25 | 48 | 1 | 0 | 35 % |

"In part": PoB recognises the start of a line but not the rest, and then ignores the whole line. That hits lines such as
"increased Damage with Ambushing Skills". A calculated line can still depend on a checkbox in the Configuration tab. The table counts lines, not
their weight in a build.

Impale deserves a note: the few lines counted as calculated change nothing either, because PoB's calculation sets the Impale chance to 0.

Made with `python -m poe2_assistant.coverage pob <builds>`; the builds were ten synthetic ones of different classes.
