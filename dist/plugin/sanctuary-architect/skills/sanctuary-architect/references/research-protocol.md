# Research Protocol

Diablo 4 changes every season (roughly every three months) and gets balance patches
mid-season. Skills, aspects, uniques, paragon boards and the seasonal system that were
correct at training time are very often wrong now. The guide is only as good as the
research behind it, so research every time, even for a class you "know".

## 1. Establish the current state (always, 1-3 searches)

Search for the current season and patch before anything else:
- `diablo 4 current season` / `diablo 4 season patch notes`
- Record: season number + name, launch date, current patch number, the seasonal
  system(s), and anything newly added to itemization (e.g. Talismans, Charms, Runes and
  Runewords, Horadric Cube recipes, set items, splinters).

Known landmarks as of the skill's creation (verify, do not assume they are still current):
- Lord of Hatred expansion (April 2026) added **Paladin** and **Warlock**, removed skill-tree
  passives (many became aspects/uniques), and gave active skills modifier choices plus a
  skill variant. Talismans, Horadric Cube and class sets returned.
  **Aspects are drop-only since Lord of Hatred:** dungeons no longer unlock aspects, so never
  tell a reader to run a dungeon for one. Aspects come from Legendary items (monsters,
  caches, War Plans).
  **No Elixirs or Incense on Seasonal realms since Lord of Hatred** (Eternal keeps only one of
  each), and **Healing Potions are no longer upgraded** (since 2.5.0 / Season 11: potions scale
  with Life). Never recommend elixirs, incense or potion upgrades; older guides still list them.
- Season 15 "Hell's Legacy" (Sept 15, 2026) brought back Diablo II runes and runewords,
  Leoric's Crown and Abyssal Splinters.
- Classes: Barbarian, Druid, Necromancer, Rogue, Sorcerer, Spiritborn, Paladin, Warlock.
  An Amazon class pack was announced for H1 2027.

- Season 16 "Season of Tyrael's Gambit" (patch 3.3.0, starts Dec 1, 2026, 9:30 AM PT per
  d4guides.gg and duskforge.gg): Tyrael's Boons (seasonal War Plans tree), Horadric Items
  tied to Talisman sets, War Plans Tactics; Runewords reported inactive. Pre-launch
  details; verify against Maxroll and Mobalytics once live. `data/season.json` in the repo
  tracks the live values.

If a newer season or expansion has launched, it supersedes everything above.

Cross-check the season and patch on **maxroll.gg/d4** and **mobalytics.gg/diablo-4**.
If the repo's `data/season.json` disagrees with them, they win; update that file.

## 2. Pick the build (if the user did not name one)

Search tier lists for the class and purpose:
- `maxroll d4 tier list <purpose>` (Maxroll keeps separate Endgame, Pit Push,
  Speedfarm and Leveling tier lists)
- `icy veins diablo 4 <class> build tier`
- Pick the highest-rated build for the requested purpose. Mention the runner-up in
  `variants` or `confidence_notes` so the user can steer.

## 3. Gather the build (5-12 searches/fetches)

Preferred sources, in order:
1. **maxroll.gg/d4/build-guides/...** (the reference layout). Maxroll blocks automated
   fetching, so rely on its search-result snippets.
2. **icy-veins.com/d4/guides/...** (usually fetchable, detailed skill + paragon text)
3. **d4builds.gg**, **mobalytics.gg/diablo-4**, **d4guides.gg** (item lists, paragon order)
4. Creator guides (YouTube titles/descriptions, e.g. MacroBioBoi, Mekuna, Rob2628,
   Raxx, Wudijo) for push-level variants and recent tech.
5. Official Blizzard patch notes for anything numeric or recently changed.

For each section of the schema, get specifics:
- **Skills**: the 6 bar skills, points, chosen modifiers and variant per skill, class
  mechanic choice.
- **Paragon**: board order, glyph per board, legendary nodes, glyph leveling order.
  Board layouts for every class are already in `skill/assets/paragon/<class>.json`
  (Blizzard game data via d4data; regenerate each season with
  `tools/paragon_from_d4data.py`). Per board, set rotation and which gate it attaches to,
  then run `tools/paragon_autopath.py` on the guide JSON to compute the `allocated` route.
  Do not scrape Maxroll or Mobalytics: their terms forbid automated extraction.
- **Gear**: per slot item + aspect/unique power, affix priorities, which affixes want to
  be Greater Affixes, temper manuals (the exact manual + affix per slot, checked against `data/gamedata/tempering.json`), the Masterwork Capstone target per slot, sockets.
- **Seasonal**: which seasonal powers/runes/splinters the build takes and why.
- **Systems**: runewords + recipes, mercenary picks, Talisman/Charms, Cube recipes.
- **Rotation**: opener, sustained loop, boss adjustments.

## 4. Cross-check and grade

- When two sources disagree, prefer the one updated most recently for the current
  patch. Note the disagreement in `confidence_notes`.
- Anything you could not confirm from a current source goes in `confidence_notes`
  rather than being stated as fact. Do not fill gaps from memory of older seasons.
- Grade all four vectors (Speedfarming, Bossing, Endgame Push, Overall). Anchor grades
  to source tier lists when they exist; otherwise reason from the build's mechanics
  (AoE vs single target, scaling, survivability, gear dependence) and say so in `reason`.

## 5. Purpose-specific emphasis

| Purpose | Emphasise | Pages that must be rich |
|---|---|---|
| Leveling | Skill order by level, when to respec, early aspects (world drops, no dungeon unlocks), which uniques to watch for, level-by-level swaps | Progression, Skills, Gear (leveling-friendly items) |
| Overall | Balanced setup that clears every activity; clear "upgrade to push/farm" swaps | All pages, Variants |
| Endgame Push | Max scaling, breakpoints, GA targets, Mythics, Pit/endgame tech, survivability layering | Stats, Gear, Paragon, Rotation (boss + pack) |
| Speedfarming | Movement speed, AoE, resource, zero-downtime rotation, routing tips | Skills, Rotation, Variants |
| Bossing | Single-target multipliers, burst window, boss rotation, uptime | Rotation (boss), Stats, Gear |

## 6. Citation

List every source actually used in `sources` with URL and access date. Paraphrase; do
not copy guide text verbatim.
