# AI theorycraft mode (off-meta builds)

Use this mode when the user picks **"AI theorycraft (off-meta)"** at intake, or asks for a build
"made by AI", "off-meta", "better than the meta", "crunch the numbers", or a leveling path
worked out from the data. The build comes from the game data and the theorycraft engine, not
from Maxroll or Mobalytics guides. **Never scrape Maxroll or Mobalytics**: their terms ban bots
and using their content to build software.

## What the engine is

`tools/theorycraft/` in the Sanctuary Architect repo:

| File | Role |
|---|---|
| `data/gamedata/<class>.json` | Skills (coefficient, cooldown, cost, tags, tree modifiers and their levels), aspects, uniques (Mythic flag, charm flag), temper families, glyphs; values at max legendary rank / top roll. Built by `tools/gamedata_from_d4data.py` from DiabloTools/d4data. |
| `data/gamedata/tempering.json` | The game's temper manuals per class (name, category, slots they fit, affixes), from the Recipe files. The engine turns its temper picks and the main skill into a `"Manual: Affix"` temper and a Masterwork Capstone target on every gear slot (`skill/scripts/tempering.py`). |
| `skill/assets/paragon/<class>.json` | Paragon boards; the legendary nodes are scored too. |
| `data/theorycraft/assumptions.json` | Typical endgame and leveling character, the three content profiles (pack size, uptime of each condition, weights of damage / toughness / mobility), default values for numbers the game computes server-side, slot limits, grade cut-offs. |
| `formula.py`, `text.py` | Evaluate the game's formula language; turn tooltips into effects (`kind`, `value`, `mult` for [x] multipliers, `conditions`, skill and tag scope, chance-weighted). |
| `model.py` | Damage = coefficient x rank x main stat x (1 + additive) x every [x] multiplier x expected crit x Vulnerable, x casts/s x enemies hit; toughness (EHP); mobility. Conditional effects weighted by the content's uptime. |
| `optimizer.py` | Tries every damaging skill as the main skill; picks modifiers per group, the bar, then a beam search over aspects and uniques with slot and Mythic limits, then Paragon legendary nodes, glyphs and tempers; repeats once. Grades every vector against the best of (all searched builds, the class's meta guides in the repo). |
| `leveling.py` | Best build per level band with the leveling profile, a growing aspect budget and no uniques before level 50; point-by-point plan; hand-off to an endgame build. |
| `stages.py` | Gear stages: derives Starter (the few items the build needs most, Rares elsewhere), Mid Game (the build re-searched without Mythics) and Endgame Final (with the farm order) for endgame builds, and Starter (Rares) / Legendary (last leveling band) / Transition (endgame Mid Game) for leveling; grades each stage from its share of the full-gear score against `stages.typical_power`. Mythics are never used while leveling. |
| `guide.py` | Writes a guide JSON skeleton (schema in `build-schema.md`) with `meta.ai_crafted: true` and `meta.theorycraft` (engine, assumptions, scores, references, novelty). |

## Workflow

Run everything from a checkout of the repo.

1. **Season check** as usual (`data/season.json`). If `data/gamedata/*.json` has an older
   `patch` than the live one and d4data has the new patch, refresh it (see
   `data/gamedata/README.md`) before searching.
2. **Search.** Pick the objective from intake (`overall`, `speedfarming`, `bossing`, `pushing`):
   ```bash
   python -m tools.theorycraft search --class <Class> --for <objective> --off-meta --top 5
   ```
   `--off-meta` drops the main skills the class's meta guides in the app already use. Without
   it the search may land on the meta skill, which is useful for checking "can we beat the
   meta build at its own game?". `--main <Skill>` pins a skill the user asked for.
3. **Read the result critically** before writing anything:
   ```bash
   python -m tools.theorycraft explain --class <Class> --main "<Skill>" --for <objective>
   ```
   It prints the marginal value of every pick. Check the top contributors' tooltips against
   the build: a multiplier that needs a condition the build cannot hold, a skill the bar does
   not have, or a parse that misread the tooltip. If something is wrong, fix the cause (an
   effect parse in `text.py`, an uptime in `assumptions.json`) or exclude the item with
   `--exclude`, and say what you changed in `confidence_notes`.
4. **Write the guide JSON:**
   ```bash
   python -m tools.theorycraft guide --class <Class> --for <objective> --off-meta --out /tmp/build.json
   # leveling guide: add --leveling (bands, level_plan, and the endgame hand-off are filled)
   ```
   The skeleton includes `gear.stages` (three tabs with grades) and sets `tiers.overall` to the
   gear-aware blend of the stage grades. Keep those; rewrite each stage's `summary` if you
   like, and never add a Mythic to a leveling guide or to Starter / Mid Game.
   Then rewrite the prose fields in your own words: `meta.build_name` (end with "(AI
   theorycraft)"), `tagline`, `overview.summary` / `core_mechanic` / `playstyle` /
   `weaknesses`, `skills.rotation` and `rotation_boss`, and the Seasonal page (the engine
   does not score seasonal powers; recommend them from the season's data, and say so).
   Keep every engine number, grade and `confidence_notes` entry. Add a note for anything
   you judged by hand.
5. **Render** exactly as in the main workflow (`render_build.py --repo`, then
   `tools/paragon_autopath.py`, then `render_build.py --all .`). The renderer requires
   `confidence_notes` on AI-crafted guides and skips the Maxroll/Mobalytics source check.
6. **Summarise honestly.** In the chat summary give the four grades, the novelty, and the
   "vs meta" ratio with its caveat: a large ratio means the model likes the build, not that it
   is proven. Suggest a low Pit tier test.

## How it shows in the app

`meta.ai_crafted` puts an **AI-crafted · Off-meta** pill on the guide banner and a tag on the
build card, and the app's **Source** filter (Meta guides / AI-crafted) splits the list.

## Limits to keep in mind (and to say when relevant)

- Grades are relative to what the engine searched, not in-game DPS.
- Effects are parsed from tooltips by rules; unusual wording can be misread. `explain` is the
  check.
- Not modelled: seasonal powers, class mechanics beyond what skills and items say, resource
  economy beyond a simple sustain factor, breakpoints, Overpower and Fortify details, pet AI.
- Server-side numbers (glyph powers, temper rolls) use defaults from `assumptions.json`.
