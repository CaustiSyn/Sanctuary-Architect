# Build JSON Schema

The renderer (`scripts/render_build.py`) turns one JSON object into the multi-page guide.
Every page except Overview is hidden automatically when its section is empty, so omit
what does not apply rather than padding it. Fill what does apply fully.

## Text formatting inside any string

- `**bold**` for emphasis
- Blank line = new paragraph, single newline = line break
- Highlight tokens (rendered in D4 rarity colours, like Maxroll's inline item links):
  - `{s:Blazing Scream}` skill
  - `{l:Sadistic Aspect}` legendary aspect / legendary item
  - `{u:Temerity}` unique
  - `{m:Ring of Starless Skies}` mythic unique
  - `{r:Jah}` rune / runeword
  - `{g:Control}` paragon glyph
  - `{y:Rare Amulet}` rare item

Use tokens liberally in summaries, rotation steps and "why" text; it is what makes the
page read like a real guide.

## Top-level shape

```json
{
  "meta": {
    "class": "Warlock",                      // required
    "build_name": "Blazing Scream Warlock",  // required
    "archetype": "Hellfire / Demonology",
    "purpose": "Endgame Push",               // required: Leveling | Overall | Endgame Push | Speedfarming | Bossing
    "season": "Season 15: Hell's Legacy",    // required
    "patch": "3.x.x",
    "updated": "2026-09-22",                 // required: date the research was done
    "difficulty": "Medium",
    "budget": "Mid (no Mythics required)",
    "tagline": "One or two sentences selling the build.",
    "season_number": 16,                     // integer; the app flags guides older than the live season
    "also_good_for": ["Bossing"],            // optional extra content types for the app's type filter
    "slug": "optional-url-slug",
    "submitted_by": "syncrosys",             // GitHub login of who asked for / submitted the build; "Claude" if no person did
    "updated_by": "real-caustic",            // optional: who submitted the latest in-place update, when someone else
    "nuances": ["Keep Shadow Step for mobility"]  // optional: preferences the submitter asked for while building it
  },

  "tiers": {                                 // grade all four vectors, S+ to D
    "speedfarming": {"grade": "S", "note": "Short card note", "reason": "Longer why for ratings table"},
    "bossing":      {"grade": "A", "note": "...", "reason": "..."},
    "pushing":      {"grade": "A", "note": "...", "reason": "..."},
    "overall":      {"grade": "S", "note": "...", "reason": "..."}
  },

  "overview": {
    "summary": "What the build does and why it works. 2-4 short paragraphs.",
    "core_mechanic": "One-line damage/sustain loop.",
    "playstyle": "How it feels, positioning, what to watch for.",
    "key_items": ["{u:Temerity} for ...", "{l:Sadistic Aspect} for ..."],
    "strengths": ["..."],
    "weaknesses": ["..."]
  },

  "skills": {
    "bar": [ {"slot": "LMB", "name": "Command Fallen", "note": "Generator"} ],   // 6 entries: LMB, RMB, 1-4 (or Q W E R)
    "allocation": [
      {"order": 1, "skill": "Blazing Scream", "points": "5", "modifiers": "Modifier A / Modifier B / Variant: Orbital Scream", "note": "..."}
    ],
    "class_mechanic": {
      "name": "Class mechanic name (e.g. Book of the Dead, Spirit Hall, Specialization)",
      "summary": "...",
      "choices": [ {"name": "...", "why": "..."} ]
    },
    "rotation":      [ {"action": "Cast {s:Dark Prison} on the pack", "detail": "Why / timing"} ],
    "rotation_boss": [ {"action": "...", "detail": "..."} ],
    "notes": "Optional extra skill discussion.",
    "tree": [ {"category": "Core", "skills": [{"name": "Blazing Scream", "max": 5}]} ],      // optional: every class skill, so untaken ones show
    "level_plan": [ {"level": 2, "skill": "Blazing Scream", "points": 1, "pick": "Modifier: ...", "note": "..."},   // Leveling: one entry per point
                    {"level": 32, "skill": "Blazing Scream", "points": -1, "pick": "Remove: Skill", "action": "remove", "note": "respec to ..."} ],
    "respecs": [ {"level": 32, "skill": "Double Swing", "remove": "Variant: Flurry", "add": "Variant: Slice and Dice", "note": "..."} ], // optional
    "tree_plan": [ {"level": 2, "skill": "Blazing Scream", "pick": "Unlock"}, {"level": 7, "skill": "Blazing Scream", "pick": "Modifier: ..."},
                   {"level": 30, "skill": "Blazing Scream", "pick": "Remove", "action": "remove"} ] // optional override
  },
  // Skill Tree card: every guide gets the class's real in-game tree (skill/assets/skilltree/<class>.json)
  // with a level slider. The renderer places each point from `allocation` (skill order, then the
  // modifier and variant names exactly as the game spells them, separated by " / "), plus
  // `level_plan` picks. Names that are not on the tree, or two picks from the same pick-one
  // choice, show as "Planner notes" under the map; fix them in `allocation`. Use `tree_plan`
  // only when the point order matters more than the automatic one (it is used as written).
  // Skill ranks: `allocation[].points` is the rank each skill is taken to ("15", "max", "1-3";
  // "1+" or "rest" = spare points only). Every point the unlocks and modifiers do not need goes
  // into the first skill in allocation order that is below that rank and below the level's rank
  // cap, so the page shows a green point at every level until the build is topped up. Put the
  // skill to max first early in `allocation`. In `tree_plan`, a "Rank" pick on a taken skill adds a rank.
  // Respecs while leveling (a point MOVED, REMOVED or SWAPPED) must be written so the planner
  // takes the point off at that level; the page then shows it in red and the new pick in green:
  //   - swap text in `allocation.modifiers`: "Variant: Flurry (15), swapped to Slice and Dice at 32"
  //     or "Bawl (16), swapped to Raging (34)" or "Echo (16), Primer (34)" (a later name with a level);
  //   - `allocation[].until_level: 32` drops that skill and its modifiers at 32;
  //     `allocation[].from_level: 25` keeps a skill (and its modifiers) until 25;
  //   - `skills.respecs` for anything else ("remove"/"add" take one pick or a list; "Skill" or
  //     "Unlock" means the skill itself, which takes its modifiers with it);
  //   - `level_plan` rows with "action": "remove" (pick "Remove: Skill" / "Remove: Modifier: X").
  //     On a Leveling guide, level_plan rows come first and their levels are the earliest level
  //     each pick is taken. Refunded points pay for the new picks at once.

  "paragon": {
    "summary": "Board philosophy, which stats the nodes chase.",
    "boards": [
      {"order": 1, "board": "Starting Board", "glyph": "Control", "glyph_level": "51",   // a plain number is the level this board is routed for; text ("early") is display only
       "legendary_node": "—",
       "attach": {"to": 1, "dir": "N", "note": "optional text"},   // board 1 omits attach; dir = side of the parent it sits on (N/E/S/W)
       "rotation": 0,                                              // 0 | 90 | 180 | 270, clockwise; picked by tools/paragon_autopath.py (Starting Board: always 0)
       "pathing": {"points": 33, "points_unrotated": 37},          // written by autopath: points on this board at `rotation` and at 0
       "allocated": ["...21 strings of 21 chars..."],              // '#' (any non-space, non '.') = node taken; 'a' = taken for the glyph's attribute requirement; same grid as the layout
       "glyph_plan_level": 51,                                     // written by autopath: the glyph level `allocated` is routed for
       "allocated_by_radius": {"3": ["..."], "4": ["..."], "5": ["..."]}, // written by autopath: the route at each glyph radius, same rotation and gates
       // pathing also gets "points_by_radius": {"3": n, "4": n, "5": n}
       "layout": {"cells": ["..."], "legend": {}},                 // optional: only if the board is not in assets/paragon/<class>.json
       "note": "..."}
    ],
    "glyph_level": 50,                                            // optional: glyph level for boards whose glyph_level is not a number (default 15 Leveling, 50 others)
    "follows": "slug-of-endgame-guide",                           // optional, Leveling guides: copy that guide's layout, rotations and glyphs; routes are its routes cut back
    "glyph_priority": ["{g:Control} to 25 first for radius 4, then 50 for radius 5", "..."],
    "node_notes": "Pathing tips, which rares to grab, stat thresholds."
  },

  "gear": {
    "slots": [
      {"slot": "Helm", "item": "Leoric's Crown", "rarity": "Unique",   // Legendary | Unique | Mythic | Rare
       "power": "Unique power or aspect effect in one line",
       "affixes": ["Maximum Life", "Cooldown Reduction", "Armor"],
       "greater_affixes": ["Maximum Life"],                               // subset of affixes to badge as GA
       "temper": "Worldly Endurance: Maximum Life",                     // REQUIRED per slot: "Manual: Affix", ONE per item
       "masterwork": "Maximum Life",                                      // Capstone target: one of affixes or the tempered affix
       "fallback_affixes": ["Resistance to All Elements", "Armor"],       // optional: 5th + 6th stat if the roll misses (auto-filled)
       "socket": "2x Grand Emerald"}                                     // gem / rune per socket: "Grand Emerald" (fills every socket),
                                                                          // "2x Grand Emerald", "Runes: Igni + Vex", alternatives split by " / ".
                                                                          // Caps (scripts/sockets.py): Helm/Chest/Pants 2, 2H weapon 2,
                                                                          // 1H weapon / off-hand / Amulet / Ring 1, Gloves + Boots 0 (render refuses).
    ],
    "aspects":  [ {"name": "Sadistic Aspect", "slot": "Amulet", "why": "..."} ],
    "uniques":  [ {"name": "Temerity", "slot": "Pants", "priority": "BiS", "why": "..."} ],  // priority: BiS | Alt | Mythic | Leveling
    "extra_slots": [ {"slot": "Talisman", "item": "...", "note": "..."}, {"slot": "Charm 1", "item": "...", "note": "..."} ],
    "stages": [                              // REQUIRED: the three gear tabs (see "Gear stages" below)
      {"key": "starter", "name": "Starter", "grade": "B+", "when": "Level 70, Torment I-IV",
       "summary": "Minimum viable gear, incl. any Unique the build cannot start without.",
       "slots": [ /* same shape as gear.slots */ ]},
      {"key": "mid", "name": "Mid Game", "grade": "A", "when": "Torment V-VIII", "summary": "...", "slots": [ ]},
      {"key": "final", "name": "Endgame Final", "grade": "S", "when": "Torment IX-XII, Pit 100+",
       "summary": "...",                     // slots optional: defaults to gear.slots
       "acquire": [ {"item": "Ring of Starless Skies", "how": "Where / how to get it"} ]}   // farm order, REQUIRED
    ]
  },

  "stats": {
    "priority":     [ {"stat": "Maximum Life", "why": "..."} ],       // ordered, most important first
    "breakpoints":  [ {"stat": "Cooldown Reduction", "target": "~50%", "note": "..."} ],
    "tempering":    [ {"slot": "Weapon", "manual": "Manual name", "affix": "..."} ],   // kept as data; not rendered (tempers show per item on the Gear page)
    "masterworking":"Masterwork order and the Capstone target per slot, and why.",
    "gems":         [ {"slot": "Weapon", "gem": "Royal Emerald", "why": "..."} ]   // optional data; not rendered (sockets show per item on the Gear page)
  },

  "seasonal": {
    "system_name": "Season mechanic name",
    "summary": "What the system is and how this build uses it.",
    "sections": [
      {"title": "Recommended Powers", "intro": "optional", "items": [ {"name": "...", "detail": "..."} ]}
    ]
  },

  "systems": {
    "runes":       [ {"name": "Igni + Vex", "recipe": "Ritual: Igni / Invocation: Vex", "note": "Where it goes and why",
                      "alternatives": {"Igni": [ {"name": "Poc", "why": "Same trigger style ..."} ], "Vex": [ ... ]}} ],
    // A runeword is one Ritual + one Invocation rune (skill/assets/runes.json, from the game files).
    // alternatives: up to 3 ranked stand-ins per rune, each the same type as the rune it replaces.
    // The renderer ranks them itself when missing (skill/scripts/runes.py) and rejects fake runes,
    // wrong-type stand-ins and invalid pairs; every socketed runeword should have a row here.
    "mercenary":   {"hired": "Name + key skill picks", "reinforcement": "Name + trigger", "notes": "..."},
    "consumables": ["Optional: current consumables only. Elixirs, Incense and potion upgrades are gone (renderer refuses them)"],
    "other":       [ {"title": "Horadric Cube Recipes", "detail": "...", "items": ["..."]} ]
  },

  "progression": [
    {"stage": "Campaign / Early", "level_range": "1-15", "focus": "What to do", "changes": ["Swap X for Y at level 15"]}
  ],

  "variants": [
    {"name": "Speedfarm Variant", "purpose": "Helltides, Nightmare Dungeons", "swaps": ["Replace ... with ...", "..."]}
  ],

  "transition": {                            // REQUIRED for Leveling guides
    "from": "Build name (defaults to this guide)",
    "to": {"build_name": "Endgame build", "purpose": "Overall", "guide": "warlock/some-endgame-slug"},   // guide = repo id if it exists
    "when": "Level 60, Torment I unlocked, ...",
    "summary": "Why this endgame build and what changes.",
    "steps": [ {"action": "Respec ...", "detail": "..."} ],
    "keep": ["Gear/aspects that carry over"],
    "alternatives": [ {"build_name": "...", "purpose": "Speedfarming", "guide": "optional id", "why": "..."} ]
  },

  "tooltips": {                              // hover/tap text for highlighted names; glossary covers shared mechanics
    "Temerity": {"kind": "Unique · Pants", "text": "One or two sentences on what it does in this build."},
    "Blazing Scream": "A plain string also works."
  },

  "sources": [ {"title": "Maxroll: Blazing Scream Warlock Guide", "url": "https://...", "accessed": "2026-09-22", "note": "optional"} ],
  "confidence_notes": ["Paragon order is inferred from two sources that disagree; verify in-game."]
}
```

## Page map (what the reader sees)

| # | Page | Driven by |
|---|------|-----------|
| I | Overview | `overview`, `tiers`, `skills.bar` |
| II | Skills & Rotation | `skills` |
| III | Paragon Board | `paragon` |
| IV | Gear, Aspects & Uniques | `gear` (stage tabs from `gear.stages`) |
| V | Stats & Masterworking | `stats` (priority, breakpoints, masterworking; tempers and gems show per item on the Gear page) |
| VI | Seasonal Mechanics | `seasonal` |
| VI½ | War Plans | generated for every guide from `meta.purpose` (see "War Plans"); `war_plans` overrides |
| VII | Runes, Mercenaries & Systems | `systems` |
| VIII | Leveling & Progression | `progression` |
| IX | Endgame Transition | `transition` |
| X | Variants & Swaps | `variants` |
| XI | Change Log | `changelog` (written by `scripts/lineage.py merge`) |
| XII | Loot Filters | generated from `gear.slots` and `stats.priority` (see below); `loot_filters` |
| XIII | Sources & Notes | `sources`, `confidence_notes` |

Each card title becomes a clickable sub-entry in the sidebar index for its page.

## Versions and change log

One build should be one card in the app. When a guide is an older version of another
(same class, same purpose, same origin: meta or AI-crafted; mostly the same skills, items
and paragon; older season, patch or research date), fold it in instead of keeping two
cards or deleting the old one:

```bash
python skill/scripts/lineage.py candidates                 # pairs scoring >= 0.70 (--all: >= 0.50)
python skill/scripts/lineage.py diff OLD_ID NEW_ID         # preview what changed
python skill/scripts/lineage.py merge OLD_ID NEW_ID --note "Why it changed"   # --note may repeat
python skill/scripts/lineage.py unmerge OLD_ID             # undo
```

`merge` never deletes anything. It sets `meta.superseded_by` on the old guide (it still
renders, shows an "Older version" banner and opens from the change log) and adds an entry
to the current guide's `changelog`, newest first. The old guide's own change log is carried
over, and anything that pointed at the old guide now points at the current one.

```json
"changelog": [{
  "guide": "rogue/dance-of-knives-rogue-overall-s15",
  "from": "Season 15 · 2.5.0 · 2026-09-20",
  "to": "Season 16 · 3.3.0 · 2026-11-30",
  "season_number": 15, "patch": "2.5.0", "updated": "2026-09-20",
  "build_name": "Dance of Knives Rogue",
  "summary": "Season 15 → 16; 2 skill changes; glyph swaps; Overall A → S ▲",
  "changes": {
    "skills":  {"added": ["Shadow Clone"], "removed": ["Shadow Step"]},
    "uniques": {"added": [], "removed": []},
    "aspects": {"added": [], "removed": []},
    "paragon": {"added": [], "removed": [], "glyphs": [{"board": "Exploit Weakness", "from": "Exploit", "to": "Tracker"}]},
    "grades":  {"overall": ["A", "S"]},
    "stats":   {"from": ["..."], "to": ["..."]},
    "meta":    {"budget": ["old", "new"]}
  },
  "notes": ["Hand-written: why it changed."],
  "similarity": 0.82
}]
```

Similarity is a weighted overlap (Jaccard) of the skill bar (40%), uniques (20%), aspects
(15%), name and archetype words (15%) and paragon legendary nodes and glyphs (10%); a
feature neither guide lists is left out of the average. Class, purpose and meta/AI origin
must match, demo guides never match, and a Leveling guide is never a duplicate of the
endgame build it hands off to. `render_build.py` prints a NOTE for every candidate and
lists them in `index.json` as `merge_candidates`; the app tags the older card with a link
to the newer one until it is merged. Merged guides move from `guides` to `history` in
`index.json`, and their current guide gets `versions`, `changelog_count` and `last_change`.


### Submitters

`meta.submitted_by` is the submitter's GitHub login, or `Claude` when no person asked for the
build. The app and guide show a display name from `skill/assets/submitters.json` (a login not
listed there is capitalised per hyphen part: `real-caustic` → `Real-Caustic`). When someone
else updates a guide in place, set `meta.updated_by`. `index.json` carries `submitter` and
`submitted_by` per guide, `updated_by`/`updater` when set, and a top-level `submitters` list
for the app's **By** filter.

Near-identical guides from different submitters are versions of one build: merge them and
the card shows who submitted the latest version (`first_submitted_by` and `contributors`
keep the rest; each changelog entry has `by`). When either submitter wrote down `nuances`,
the guides stay separate builds: `lineage.py candidates` skips the pair and `merge` refuses
it without `--force`. `tools/backfill_submitters.py` fills `submitted_by` for older guides
from git history and their pull requests.

## Paragon map data

The Paragon page draws every board as a zoomable, pannable map: every node is shown and
identified on hover/tap, and the nodes in `allocated` are lit. Two pieces of data drive it:

**1. Board layouts** (shared by every guide of a class, entered once per season):
`skill/assets/paragon/<class>.json`

```json
{
  "season_number": 16, "patch": "3.3.0", "verified": "2026-12-02",
  "sources": ["https://maxroll.gg/d4/planner/..."],
  "boards": {
    "Starting Board": {
      "cells": ["..........E..........", "... 21 rows of 21 chars ..."],
      "legend": {
        "a": {"t": "magic", "n": "Damage", "x": "+7.5% Damage"},
        "b": {"t": "rare",  "n": "Brute",  "x": "+10% Damage, +5% Armor; bonus +10% Damage with 280 Strength"}
      }
    }
  }
}
```

Cell codes, in the board's **unrotated** orientation (as the planner shows it at 0°):

| Code | Node |
|---|---|
| `.` | no node |
| `S` `D` `I` `W` | normal node: +5 Strength / Dexterity / Intelligence / Willpower |
| `G` | glyph socket (name filled from the board's `glyph`) |
| `L` | legendary node (name filled from the board's `legendary_node`) |
| `E` | gate · `O` the start node on the Starting Board |
| any other character | defined in `legend`: `t` = normal / magic / rare / legendary, `n` = name, `x` = exact stat text |

A guide can carry a board inline as `layout` instead (used by the demo guide).

**2. Allocation per guide:** `allocated` is the same 21 x 21 grid; mark taken nodes with
`#` and everything else with `.`. The renderer checks sizes, unknown codes and marks on
empty cells. Board placement: board 1 at the origin, each next board on the `dir` side of
board `attach.to`; `rotation` turns the layout clockwise.

**Rotation and gates (in-game rules the renderer enforces).** Every board but the Starting
Board can be turned in 90° steps when it is attached, before points go into it. Boards connect
through the gates at the middle of each edge: a board on its parent's `dir` side comes in
through its own opposite edge. The Starting Board is never rotated and only has a top gate, so
boards attached to it use `"dir": "N"`. Each gate holds one board, and the gate a board came in
through is taken. `tools/paragon_autopath.py` finds the fewest points that reach every key node:
the glyph socket, the Legendary node, the Rares within the glyph's radius of the socket (Manhattan
distance), and enough of the glyph's attribute on taken nodes inside that radius to switch the
glyph on (game data `glyphs[].requires`: 40 for "Main" glyphs, 25 for "Side" glyphs; normal
nodes give 5, Magic attribute nodes 7, "+10 <Attr>" Rares 10). It solves each board exactly
(minimum Steiner tree), tries all four rotations, every legal attach gate (`attach.to`/`dir`,
boards keep their order) and, on AI guides, every placement of the guide's glyphs (meta guides
keep the creator's placement unless `--swap-glyphs`). Ties keep the written layout, then 0°.
`--keep-rotation` keeps the guide's values. A Leveling guide with `paragon.follows` copies its
endgame guide's layout and cuts the endgame routes back, so nothing is refunded at the hand-off.
The slider spends glyph, Legendary, Rares and then the `a` (attribute requirement) nodes of a
board before moving on.

**Glyph levels and radius (game data, `data/gamedata/paragon_rules.json`).** The radius grows
with the glyph's level: 3 from level 1, 4 from level 25, 5 from level 50 (globals
`arGlyphRadiusLevels`); a glyph tops out at 50 as a Rare, turns Legendary at 51 and caps at 150.
Each board is routed at its glyph's planned level (`glyph_level` when it is a number, else
`paragon.glyph_level`, else 15 on Leveling guides and 50 on the rest) and re-routed at every
other radius with the same rotation and gates (`allocated_by_radius`). The page has a level box
per glyph (saved per guide); it swaps in that radius's route, shades the radius on the map,
rings the nodes that feed the glyph's bonus and shows whether its attribute threshold is met.
The page has one "Paragon points" box (plus a slider): the user types their total, points spent
plus points still available, up to 400 (the 300 level cap plus up to 100 points from seasonal
activities), saved per guide (`sb-ppts:<guide>`; older level + bonus saves are summed into it). Points past
the planned route go to the best-value nodes, nodes that feed a glyph in its radius first, then
Rares, then Magic nodes, then the rest, nearest first.
The guide shows the rotation as a ↻ badge on the map, the board chips and the Board Order list.

Layouts for every class come from the game data (`tools/paragon_from_d4data.py`, see
`skill/assets/paragon/README.md`); never draw a board from memory. Fill `allocated` with
`tools/paragon_autopath.py` (a computed route) and hand-edit it when the build's exact path
is known. If a layout is missing the map shows an empty frame and the renderer warns.

## Gear stages

Every guide shows its gear as three tabs the reader flips between. Each stage has its own
`slots` (same shape as `gear.slots`), a `grade`, a `when` and a `summary`; the renderer
refuses a guide without them, in the wrong order, or recommending an item that is not
available yet at that stage (`skill/scripts/gear_stages.py`).

| Guide | Stage keys (in order) | What goes in it | Allowed rarities |
|---|---|---|---|
| Leveling | `starter` | Yellow (Rare) gear with affix and temper targets | Rare (Magic) |
| | `legendary` | Legendaries carrying the recommended Aspects, leveling Uniques. Defaults to `gear.slots` | Rare, Legendary, Unique |
| | `transition` | Bridge into the endgame build (usually its Mid Game gear) | Rare, Legendary, Unique |
| Endgame | `starter` | Where the build CAN start: the Uniques it cannot work without plus the core Aspects, Rares elsewhere | Rare, Legendary, Unique |
| | `mid` | Torment level: every recommended Aspect and Unique, no Mythic | Legendary, Unique (Rare warns) |
| | `final` | Final iteration with Mythics, plus `acquire`: the order to farm it. Defaults to `gear.slots` | Legendary, Unique, Mythic |

Availability rules (Season 16, Lord of Hatred):
- **Mythic Uniques are endgame-only** (Torment drops, Lair bosses, 2 Resplendent Sparks at the
  Blacksmith). They may only appear in an endgame guide's `final` stage. A Leveling guide may
  not name a Mythic anywhere (gear, stages, progression, transition, overview, variants,
  skills, stats, systems); point to the endgame guide's Endgame Final tab instead. Mythics are
  detected from game data (`mythic` in `data/gamedata`), so a Mythic mislabelled "Unique" is
  still caught.
- **Aspects only roll on Legendary items** since Lord of Hatred (no Codex of Power, no
  imprinting onto Rares), so a Rare slot must not carry an aspect.

**Gear-aware Overall tier.** Each stage's `grade` is the build's overall strength with that
stage's gear (S+ to D). `tiers.overall` must equal the weighted blend of the stage grades,
rounded to the nearest grade step: Leveling = Starter 30% + Legendary 40% + Transition 30%;
Endgame = Starter 20% + Mid Game 30% + Endgame Final 50%. The renderer errors when they
differ and prints the grade to use. Speedfarming, Bossing and Pushing stay graded on final
gear. The last stage's grade is the build's full-gear grade (what `tiers.overall` used to be).

Grading stages: research what the build does with each stage's gear. For a second opinion,
`python -m tools.theorycraft stages guides/<class>/<slug>.json` scores each stage's Aspects and
Uniques in the theorycraft engine (power = share of the full-gear score) and suggests grades;
`--write` saves them and the blended Overall, `--keep` keeps grades already written. The engine
only sees items in the game data, so check its suggestions on meta guides.

`index.json` carries `stage_grades`, `stage_names`, `gear_gate` (grade steps between the first
and last stage) and `mythic_final`. The app shows them as a "Gear B+ → A → S · Mythic" tag,
can rank by "Tier with Starter gear", and its Recommended sort puts the build that is stronger
on Starter gear first when two builds share a tier.

## Gear page

`gear.slots` drives a paper-doll view (armour left, jewellery and weapons right) with
item cards on hover/tap, plus a "Name + stats only" switch for a compact list. List
`affixes` **in priority order**: the card numbers them as the recommended stats, and any
affix also in `greater_affixes` gets a ★.

## Tempering & Masterworking (per gear slot)

Every gear slot in every gear stage carries its own temper and Masterwork target; the gear tab
shows them in a red "Temper & Masterwork" box on each item card and in the last column of the
"Name + stats only" list, and each stage shows a Masterwork plan line.

- `temper`: one per item (an item holds one tempered affix). Rares, Legendaries, Uniques and
  Mythics can all be tempered. Talismans, charms and seals take none.
- **Ground truth is `data/gamedata/tempering_ingame.json`**, transcribed by hand from in-game
  screenshots of the tempering lists (Season 16). The game shows no manual names, so write the
  line as the game names it: `"Cutthroat Damage"`, `"Critical Strike Damage"`,
  `"Lucky Hit: Chance to Make Enemies Vulnerable"`. Two lists are verified:
  - WEAPONS (complete, 15 lines, weapons only): Attack Speed, Critical Strike Chance, and Lucky Hit
    chances to Daze / Freeze / Immobilize / Slow / Stun / Weaken / Make Enemies Vulnerable / Deal
    Physical, Fire, Lightning, Cold, Poisoning or Shadow Damage.
  - Offensive (weapons, gloves, amulet, rings; slot list assumed from the old Offensive category):
    Damage, Critical Strike Damage, Vulnerable Damage, Damage Over Time, element damage, Damage to
    Close / Distant / Crowd Controlled Enemies, Cutthroat / Marksman / Agility / Imbued / Trap /
    Grenade / Shade Damage, Imbuement Potency, Damage per Combo Point Spent, and more.
  There are **no per-skill tempers** ("Chance for <skill> Projectiles to Cast Twice", "<skill> to
  Hit Twice", "<skill> Size"): they were derived from text templates and do not exist in game.
- Slots with no screenshot yet (helm, chest, pants, boots, a caster's off-hand, and non-offensive
  amulet/ring tempers) take a game-data `"Manual: Affix"` from `data/gamedata/tempering.json`
  (`"Worldly Endurance: Maximum Life"`, `"Natural Motion: Movement Speed"`); the renderer accepts
  those with a "not yet checked in game" warning, except template/derived lines and any
  Weapon/Offensive manual line, which are errors. A Rogue's or Barbarian's off-hand is a weapon.
- `masterwork`: the affix the Masterwork Capstone should land on. Masterworking raises Quality
  0-25, then the Capstone adds +50% to one random affix (regular, tempered or Greater) and can be
  rerolled without losing Quality, so name the affix to reroll it onto: one of the slot's `affixes`
  or its tempered affix. Required on Endgame Mid Game and Endgame Final; leave it out on Leveling
  Starter and Legendary (masterworking is an endgame sink).
- Per stage, `masterwork_plan` (optional) overrides the default one-line plan for that stage.
- `render_build.py` errors on a temper that is not the class's, does not fit the slot, or is
  missing, on two tempers on one item, and on a missing Masterwork target where it is required
  (`skill/scripts/tempering.py`). The theorycraft engine fills both from its temper picks and the
  main skill (the Offensive line for its tag or damage type, e.g. Dance of Knives -> Cutthroat Damage).
- An in-game line written with an old manual prefix ("Worldly Finesse: Vulnerable Damage") resolves
  with a warning to drop the prefix.

## Fallback affixes (5th and 6th stat per gear slot)

Each Rare and Legendary slot can list `fallback_affixes`: two more stats worth keeping when a drop
misses one of the main `affixes` (what else to look for). The gear tab shows them as a dashed
"Fallback" box numbered 5 and 6 under the main stats on each item card, and as dashed chips in
the "Name + stats only" list.

- They must roll on that slot for that class: the pool is the game's own affix list in
  `data/gamedata/affixes.json` (built from d4data's Affix files by
  `tools/gamedata_from_d4data.py --affixes-only`; slots Weapon1H, Weapon2H, Helm, Chest, Gloves,
  Pants, Boots, Amulet, Ring, Shield, Focus, Totem). `render_build.py` errors on one that does not
  roll there, on one that repeats a main affix, and on more than two.
- Leave the field out and `skill/scripts/fallback_affixes.py` picks them when rendering: the
  guide's Stat Priority first, then the main skill (its damage-type multiplier, ranks to it or its
  category), then a general value table with defensive stats weighted up on armour. The engine
  and `tools/backfill_fallback_affixes.py` write them into the JSON.
- Uniques and Mythics roll a fixed affix set, so they get none.

## Loot filters

Every guide gets two in-game loot filter import codes, generated at render time by
`skill/scripts/lootfilter.py`; nothing extra goes in the JSON:

- **Leveling (1-70):** Mythic, Unique, Codex upgrade and Greater Affix highlights, a gold
  "Build stats" rule (Rare or Legendary with at least 2 of the first `stats.priority` stats),
  shows Charms/Seals, Legendaries and Rares, hides Common and Magic.
- **Endgame (Torment):** one gold rule per gear slot type (Legendary of that type with at
  least 3 of the slot's `affixes`; Ring 1/Ring 2 and weapon slots merge by item type; Unique
  and Mythic slots are skipped), 2+ Greater Affixes, Codex upgrade, Uniques, Charms/Seals,
  an optional Ancestral rule (off by default), then **hide everything else**. A Leveling
  guide's endgame filter comes from the guide its `transition.to.guide` points at.

Affix names are matched to the game's live drop affixes in `skill/assets/lootfilter/ids.json`
(aliases cover "Vulnerable Damage Multiplier", "+ to Dance of Knives", "Energy Cost
Reduction", "Maximum Life / Armor", "Armor and Resistance to All Elements" and similar).
Stats that are not drop affixes (tempers such as Imbuement Potency, "+ Weapon Damage", stats
removed in Lord of Hatred) are listed under the filter as not included. Write affixes as they
appear on items so they match. To turn the filters off for a guide: `"loot_filters": {"enabled": false}`.

Check a code: `python skill/scripts/lootfilter.py decode CODE` prints its rules;
`python skill/scripts/lootfilter.py guide guides/<class>/<slug>.json` prints a guide's filters.
Regenerate the IDs each season with `tools/lootfilter_from_d4data.py` (see its docstring).

## War Plans

Every guide gets a **War Plans** page: the nine War Plans point trees drawn like the in-game
screen (War Plan Tactics, the seasonal tree, which is Tyrael's Boons in Season 16, and the
seven activity trees), each with a point-by-point table: order, node, rank (from → to / max),
stage and why. Each tree has a level slider (its in-game level; War Plans level for Tactics):
level L grants the points of the tree's first L `levels` rows from game data (Tyrael's Boons:
1 per level, 4 at levels 25 and 26, 132 at level 126; activity trees 1 per level to 7;
Tactics 1 per War Plans level, 3 at level 10). The page spends exactly those points down the
plan, point by point, marks the points just added (violet), the next point (gold) and the level
it arrives at. The stage buttons (Starter / Mid Game / Endgame Final, or Starter / Legendary /
Transition) jump to the level where that stage's steps are all placed. Points a guide's own plan
leaves unspent (e.g. a leveling plan) continue with the tree's default plan as "past the plan"
steps. Level and zoom are saved per guide and tree.

Nothing is required in the guide JSON. The trees come from game data
(`skill/assets/warplans.json`, made by `tools/warplans_from_d4data.py`) and the plan from
`skill/assets/warplans-plans.json`, picked by `meta.purpose` (Overall, Speedfarming,
Bossing, Endgame Push, Leveling; a tree without a plan for that focus uses its `default`).
To change a plan for one build, add `war_plans`:

```json
"war_plans": {
  "focus": ["pit", "undercity", "helltide"],
  "notes": ["Skip Pit Butcher: the build cannot kill him before he kills you."],
  "pit": [
    {"node": "Choron's Blessing", "stage": "starter", "why": "+1 Glyph Upgrade Chance per Pit."},
    {"node": "The Pit", "to": 3, "stage": "starter"}
  ]
}
```

- Tree ids: `tactics`, `seasonal`, `helltide`, `nmd`, `pit`, `undercity`, `lair`, `hordes`,
  `whispers`. A list replaces that tree's whole plan; `focus` lists the activities to run most
  (the first three get a Focus badge).
- Each step raises one node (exact in-game name) to rank `to` (default: one more rank).
  Steps run in order and their stages must not go backwards.
- Put points straight into the nodes that matter: take each node to its final rank in one step
  (`"to": 3`), then move on. Do not spread 1 point over many nodes and come back for ranks later
  (tests/test_warplans.py checks the recommended plans).
- The renderer fails the guide if a step names an unknown node, is not connected to the root
  or an earlier pick, takes both nodes of an exclusive pair, goes past a node's max rank or
  spends more points than the tree grants. Check with
  `python skill/scripts/warplans_plan.py guide.json`.

## Icons

The renderer embeds icons from `skill/assets/icons/icons.json` for whatever the guide
names, so nothing extra goes in the JSON:
- **Skills**: any `{s:Name}` or skill-bar entry whose name matches `icons.json` →
  `skills.<class>` gets that icon (full-colour art, shown as is; spares are listed under
  `alternates`).
- **Aspects**: the type (Offensive, Defensive, Utility, Resource, Mobility) comes from
  `skill/assets/aspect-types.json` (game data). Matching aspects get the type icon and a
  Type column.
- **Gear**: each slot's icon is picked from its `slot` name, and the item card shows a
  mini inventory with that slot highlighted.
- **Runes**: `{r:Name}` gets an icon once `icons.json` → `runes` maps the name to an icon
  in `icons/rune/` (`.webp`).
