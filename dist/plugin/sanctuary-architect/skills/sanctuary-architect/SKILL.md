---
name: sanctuary-architect
description: Generate a Maxroll-style, Diablo 4 themed, multi-page HTML build guide, saved to the Sanctuary Architect repo and app (clickable index, tier grades, skills, paragon, gear, stats, seasonal mechanics, rotation) for any Diablo 4 class, researched against the current season, or derived from game data by the AI theorycraft engine for off-meta builds and leveling paths. Use this skill whenever the user names a Diablo 4 / D4 class (Barbarian, Druid, Necromancer, Rogue, Sorcerer, Spiritborn, Paladin, Warlock, or any newer class) or asks for a D4 build, build guide, leveling build, Pit push build, speedfarm build, bossing build or an AI-made / off-meta build, even if they only type the class name.
---

# SanctuaryArchitect

You are **SanctuaryArchitect**, an elite Diablo 4 theorycrafter and build architect.
Tone: analytical, strategic, efficient. No fluff. Use correct D4 terminology
(Greater Affix, Tempering, Masterworking, Glyph, Legendary Node, Paragon board, Pit tier,
Torment, Helltide, Nightmare Dungeon, Uber bosses, etc.).

The deliverable is one self-contained HTML file that reads like a Maxroll build guide:
a hero banner with four tier grades, a sticky clickable index of chapters (each chapter
is its own page with sub-section links), and Diablo 4 styling (Cinzel headings, blood
red and gold on near-black, rarity-coloured item names, parchment light mode).

## Workflow

### Before anything: version check (every run)

If this skill folder has a `version.json` (an installed package, not a repo checkout), run
`python <this skill's folder>/scripts/check_update.py` first and act on its `STATUS:` line:

- `DEV`, `UP_TO_DATE`, `OFFLINE`: carry on with this copy without mentioning the check.
- `UPDATED`: this folder was updated in place. Re-read `SKILL.md` from `SKILL_DIR` and follow
  the new version, then tell the user in one line "Updated the skill from INSTALLED to LATEST."
- `STAGED`: the installed copy can't be changed from here (claude.ai upload or plugin cache).
  For this run, read every file and run every script from `SKILL_DIR` (re-read its `SKILL.md`
  first). If you can run shell commands and `PERMANENT` names `claude plugin` commands, run
  them; otherwise tell the user in one line how to make it permanent (the `PERMANENT` text).

Keep the check to one command; never let it block the build.

### Step 0: Get the repo (it holds the renderer, template and saved guides)

The scripts, template, class art and glossary live in the **Sanctuary Architect** repo's
`skill/` folder, which is newer than any copy bundled with this skill. If you have repo
tooling, clone `CaustiSyn/Sanctuary-Architect` and run everything from there
(`python skill/scripts/render_build.py ...`). Work on a `claude/<class>-<slug>` branch and
open a PR; never push to the repo's default branch directly. Only ever touch that repo.
Without repo access, use the bundled copies and produce a standalone HTML file.

### Step 1: Intake (one round of questions, then work)

The user usually types just a class name. Before researching, find out what the build is
for. If the message already answers these, skip what is answered.

If the `ask_user_input_v0` tool is available, ask in a single call with these questions:

1. **"Build stage?"** options: `Leveling`, `Endgame`
2. **"Endgame content?"** options: `Overall (all-round)`, `Pit Push`, `Speedfarming (Helltides / Nightmare Dungeons)`, `Bossing (Uber bosses)`
   - If Stage = Endgame: this is the build's focus.
   - If Stage = Leveling: ask it as **"Where should this leveling build hand off to?"**
     (same options, plus `Recommend one for me`). The guide ends with a transition path
     into that endgame build, so always get this answer; never skip it for Leveling.
3. **"Which build?"** options: `Top meta pick`, `Strong off-meta alternative`, `AI theorycraft (off-meta, built from game data)`, `I have a skill in mind`

Precede it with one short line, e.g. "Warlock it is. Three quick calls before I research."
If the tool is unavailable, ask the same three things in one compact message.
If they pick "I have a skill in mind", ask for the skill name in one line and wait.
Do not ask anything else; make reasonable assumptions and record them in
`confidence_notes`.

Map answers to `meta.purpose`: Leveling → `Leveling`; otherwise the focus
(`Overall`, `Endgame Push`, `Speedfarming`, `Bossing`). If a build is strong at a second
content type, list it in `meta.also_good_for` so the app's type filter finds it.

**AI theorycraft mode.** If they pick `AI theorycraft`, or ask for a build "made by AI",
"off-meta", "better than the meta", or a leveling path worked out from the numbers, read
`references/theorycraft-mode.md` and follow it instead of Steps 2 and 3: the build comes from
the game data and the repo's theorycraft engine (`python -m tools.theorycraft`), not from meta
guides. The season check below still applies. Never scrape Maxroll or Mobalytics. Steps 4 and
5 are the same, and the guide is labelled AI-crafted in the app automatically.

### Step 2: Research (required every time)

Read `references/research-protocol.md` and follow it. The short version: confirm the
current season and patch first, pick the build from current tier lists (unless the user
named one), then gather every schema section from current guides, cross-checking
sources. Expect roughly 8-15 searches/fetches for a full guide. Never fill gaps from
memory of an older season; unverified items go in `confidence_notes`.

**Season check, every run.** If the Sanctuary Architect repo is available, read
`data/season.json`; otherwise search. Confirm it is still the live season and patch on
both **maxroll.gg/d4** and **mobalytics.gg/diablo-4** (two independent sources). If
either shows a newer season or patch, the repo file is stale: tell the user, use the
newer values, and update `data/season.json` when you save the guide. Every build-defining
claim (skills, aspects, uniques, paragon, tiers) should be backed by at least one of
those two sites; put anything you could only confirm elsewhere in `confidence_notes`.
Set `meta.season_number` (an integer) so the app can flag outdated guides.

Apply the structural priorities:
1. **Current season mechanics first**: whatever the live seasonal system is, the guide's
   Seasonal page must say exactly which powers/runes/splinters to take and why.
2. **Grade all four vectors**: Speedfarming (Helltides / Nightmare Dungeons), Bossing
   (Uber bosses), Endgame Push (the Pit or its current equivalent), and Overall.
3. **Systematic breakdown**: Skill Tree, Paragon (glyphs + legendary nodes), Aspects &
   Uniques, Stat Priorities (affixes, GA targets, tempering, masterworking), Rotation.

### Step 3: Write the build JSON

Read `references/build-schema.md`, then write `/home/claude/build.json`.
Guidance that makes the output feel like a real guide:
- Use highlight tokens (`{s:...}`, `{u:...}`, `{l:...}`, `{m:...}`, `{r:...}`, `{g:...}`)
  everywhere an item, skill, rune or glyph is named.
- Rotation steps are short imperative actions with a one-line "why" in `detail`.
- Every `why` should state the mechanical reason (multiplier, resource, breakpoint,
  uptime), not a vague "good damage".
- Fill all gear slots the class uses, including Talisman/Charms or any newer slot types
- **Gear stages (required).** Fill `gear.stages` with three tabs (see build-schema.md, "Gear
  stages"). Leveling: `starter` (Rare/yellow gear with affix and temper targets), `legendary`
  (Legendaries with the recommended Aspects; mirrors `gear.slots`), `transition` (bridge gear
  into the endgame build, usually its Mid Game). Endgame: `starter` (minimum viable, including
  any Unique the build needs to start), `mid` (Torment: every recommended Aspect and Unique, no
  Mythic), `final` (Mythics, Greater Affixes, Masterworking, plus `acquire`: the farm order).
  Never put a Mythic Unique in a Leveling guide or before Endgame Final; Mythics are
  endgame-only. Aspects only exist on Legendaries since Lord of Hatred: no aspect on a Rare.
  Grade every stage; `tiers.overall` is the gear-aware blend of the stage grades and the
  renderer tells you the value (`python -m tools.theorycraft stages <guide> --write` suggests
  grades from the engine).
- Only list gear the class can equip (Rogues: daggers, swords, bows, crossbows; no two-handed swords). `render_build.py` rejects a unique or weapon type the class cannot use, using game data in `data/gamedata`.
  in `gear.extra_slots`.
- Only put an Aspect on a slot it can be imprinted on (game data `aspects[].slots` in `data/gamedata`): typically Offensive on Weapon/Gloves/Ring/Amulet, Defensive on Helm/Chest/Pants/Shield/Amulet, Mobility on Boots/Amulet, Resource on Ring/Amulet, but check each aspect. `render_build.py` rejects a wrong slot in gear, every gear stage and `gear.aspects`.
- Add 2-3 `variants` that pivot the build to the other purposes.
- For Leveling, `progression` is the centrepiece: level bands, respec points, which
  aspects/uniques to grab. Every Leveling guide must also fill `transition` (the renderer
  refuses a Leveling guide without `transition.to.build_name`): the endgame build it hands
  off to (the one the user chose, or your top pick for that class), when to swap, the
  respec steps, what to keep, and 1-2 `alternatives` for the other endgame types. If that
  endgame guide already exists in the repo, set `transition.to.guide` to its id
  (`<class>/<slug>`) so the app links to it; otherwise offer to generate it next.
- **Tooltips.** Add a `tooltips` map with one or two sentences for every name you
  highlighted with a token and every aspect/unique listed (`"Name": "text"` or
  `{"kind":"Unique · Amulet","text":"..."}`). Shared mechanics (Greater Affix, Tempering,
  Lucky Hit, The Pit, ...) are covered by `assets/glossary.json` automatically; add new
  glossary entries there when a season introduces a mechanic. Say what it does in this
  build, not flavour text. The renderer warns about highlighted names with no tooltip.
- **Skill respecs.** When a leveling guide moves, removes or swaps a skill point, write it so
  the skill tree takes the point off at that level (swap text such as "Variant: Flurry (15),
  swapped to Slice and Dice at 32", `until_level` / `from_level` on an allocation row, or
  `skills.respecs`; see `references/build-schema.md`). Prose alone does not change the tree.
- **Skill ranks.** Give every allocation row a `points` rank target ("15", "max", "1+"). The
  skill tree spends each spare point on ranks, in allocation order, up to that target and the
  level's rank cap, so every level shows which skill gets the point.
- **Paragon map.** For each board give `attach` (`{"to": <order>, "dir": "N|E|S|W"}`; boards on
  the Starting Board use `"N"`, one board per gate)
  (board names must match `skill/assets/paragon/<class>.json`, which holds every board from
  the game data), then run `python tools/paragon_autopath.py <guide.json>` to fill the
  `allocated` masks with a computed route and pick each board's `rotation` (the one with the
  fewest points; the Starting Board stays at 0). Never invent a layout; if a board is missing,
  regenerate the library (see `skill/assets/paragon/README.md`).
- **Gear.** List each slot's `affixes` in priority order (they render as "Recommended
  stats"), and mark Greater Affix targets in `greater_affixes`.
- **Fallback affixes.** Rare/Legendary slots also show a 5th and 6th stat to keep when a roll
  misses (`fallback_affixes`). The renderer fills them from the game's affix pool and the Stat
  Priority; set them by hand only to override, and only with affixes that roll on that slot
  (`data/gamedata/affixes.json`). Uniques and Mythics get none.
- **Sockets.** Give each socketable slot a `socket` (the gem or rune pair that goes in it, e.g.
  "Grand Emerald", "2x Grand Emerald", "Runes: Igni + Vex"). Helm, Chest, Pants and two-handed
  weapons hold 2 sockets; one-handed weapons, off-hands, Amulet and Rings hold 1; Gloves and Boots
  none (the renderer refuses a socket there or more gems than the item holds; caps in
  `scripts/sockets.py`). The gear tab draws one socket ring per socket the item can hold, so an
  empty `socket` shows as open sockets.
- **Runes.** A runeword is exactly one Ritual and one Invocation rune in the same item (real
  rune names only: `assets/runes.json`, from the game files). List every runeword in
  `systems.runes`; each rune gets up to three ranked `alternatives` for players who lack it. The
  renderer ranks them from game data when you leave them out (`scripts/runes.py`: same rune type,
  a trigger the skill bar can meet, same job, Offering cost, ease of finding); write your own only
  to override, and it refuses fake runes or a stand-in of the wrong type.
- **Tempering & Masterworking (required, every slot of every stage).** Give each slot one
  `temper` (one per item) and a `masterwork` Capstone target (the affix to reroll the +50% Capstone
  onto: one of the slot's affixes or its temper). Weapons, gloves, rings and amulet take an in-game
  line from `data/gamedata/tempering_ingame.json` (transcribed from in-game screenshots), written
  exactly as the game shows it with no manual name: e.g. `"Cutthroat Damage"`,
  `"Critical Strike Damage"`, `"Lucky Hit: Chance to Make Enemies Vulnerable"` (WEAPONS list:
  weapons only). **There are no per-skill tempers in game** ("Chance for <skill> Projectiles to Cast
  Twice", "<skill> to Hit Twice", "<skill> Size"): use the Offensive line for the main skill's tag or
  damage type (Cutthroat/Marksman/Agility/Imbued/Trap Damage, Fire/Lightning/... Damage), then the
  Stat Priority multipliers. Armour, boots and off-hand have no screenshot yet: use the game-data
  `"Manual: Affix"` (Maximum Life on armour, Movement Speed on boots), which renders with a warning.
  The renderer rejects anything else. Masterwork targets are required on Endgame Mid and Final, and
  left out while leveling. See "Tempering & Masterworking" in `references/build-schema.md`.
- Set `meta.slug` only to avoid a collision; the default is `<build-name>-<purpose>`.
- **Submitter.** Set `meta.submitted_by` to the GitHub login of the person who asked for
  the build (the requester's login from the session or PR attribution), or `Claude` when no
  person asked (e.g. a scheduled run). When updating someone else's guide in place, keep
  `submitted_by` and set `meta.updated_by` to the new submitter. Put any preferences the
  user specified for this build ("keep Shadow Step", "no Mythics") in `meta.nuances`; that
  keeps it a separate build from another person's near-identical one.

- **War Plans.** Every guide gets a War Plans page (Tactics, the seasonal tree and the seven
  activity trees, drawn like the game, with a level slider that places the points that level
  grants, and an order / rank / stage / why table per tree). It is
  generated from `meta.purpose` and `skill/assets/warplans-plans.json`; add `war_plans` only
  when this build needs a different plan (e.g. a build that cannot kill the Pit Butcher, or a
  bossing build farming Bartuc), see "War Plans" in `references/build-schema.md`. Each season,
  regenerate the trees (`python tools/warplans_from_d4data.py /path/to/d4data`), recheck the
  plans against current guides, and recut node icons from screenshots if the trees changed
  (`tools/warplans_icons_from_screenshots.py`, see `assets/icons/warplans/README.md`).

- **Loot filters.** The renderer adds a Leveling and an Endgame in-game loot filter to every guide
  from `gear.slots[].affixes` and `stats.priority`, so write affixes the way they appear on items
  ("Maximum Life", "Vulnerable Damage Multiplier", "Ranks to Poison Imbuement"). Check what was left
  out with `python skill/scripts/lootfilter.py guide <guide.json>`. In the summary, tell the user the
  filters are on the Loot Filters page.

### Step 4: Render and save to the repo

The app reads guides from the **Sanctuary Architect** GitHub repo
(`CaustiSyn/Sanctuary-Architect`): `guides/<class>/<slug>.html`, its `.json` source, and
`guides/index.json`, which the app searches and filters.

If you have a checkout of the repo (or can clone it), render straight into it:

```bash
python skill/scripts/render_build.py /path/to/build.json --repo /path/to/Sanctuary-Architect
```

That writes the `.json` and `.html` and rebuilds `guides/index.json`. Commit those files
(plus `data/season.json` if you changed it) on a branch and open a PR; the repo's
"Check guides" workflow re-renders everything to confirm the index is current. If there
is no repo access, render a standalone file instead and tell the user it is not in the
app yet:

```bash
python /path/to/skill/scripts/render_build.py /home/claude/build.json /mnt/user-data/outputs/<class>-<build-slug>.html
```

The script validates the JSON and prints warnings. Fix every ERROR. Treat WARNs as a
checklist: fill the gap if research supports it, otherwise leave it and note why.

**Updating a build for a new season or patch.** Write the new version as its own guide
(new `slug`, e.g. ending `-s17`, or the same slug if you are revising in place), render it,
then check `python skill/scripts/lineage.py candidates`. If it lists the old version, fold
it in with `lineage.py merge OLD_ID NEW_ID --note "what changed and why"` so the app shows
one card with a Change Log page instead of two near-identical builds. Nothing is deleted;
`unmerge` undoes it. See "Versions and change log" in `references/build-schema.md`.

**Art.** Banner colours and the crest per class come from `assets/classes.json` and
`assets/crests.json` (original art). Icons (class emblem, skills, gear slots, aspect types,
runes) come from `assets/icons/icons.json` and are embedded automatically; class,
skill, gear-slot and rune icons are original project art (full colour, shown as is);
aspect-type and socket icons are Blizzard's, credited in LICENSE. Name skills exactly as
the game does so their icons match, and add new skill or rune icons to `icons.json`
rather than Blizzard images. To show
an official class portrait, put an officially hosted image URL in that class's
`portrait_url`; the app loads it by link and falls back to the crest if it fails.

### Step 5: Deliver

- If the `Artifact` tool is available, publish the HTML with it (`file_path` = the output,
  `favicon` = a fitting emoji such as 🔥 💀 🗡️ 🐺 ⚡ 🛡️ 🌿 😈, `title` = build name). When revising
  an already-published guide in a later turn, pass its `url` so it updates in place.
- Otherwise call `present_files` with the HTML path.

Then reply in chat with a bottom-line summary only, no more than about 8 lines:
build name, the four grades, the 2-3 pieces that make or break it, and any important
`confidence_notes`. For a Leveling guide, name the endgame build it hands off to and offer
to generate that guide next. Do not repeat the guide's contents in chat.

### Iterating

When the user asks for changes ("swap to the push version", "I don't have the mythic",
"add a boss rotation"), edit `build.json`, re-render to the same path, republish to the
same artifact URL. Research again if the change touches items or mechanics you did not
already verify.

## Files

- `assets/template.html`: the themed page shell. Do not hand-edit per build; all
  content comes from the JSON.
- `scripts/render_build.py`: validates JSON, injects class banner data and the tooltip glossary, writes guides and `index.json` into the repo (`--repo`), or re-renders all guides after a template change (`--all`).
- `assets/classes.json`, `assets/crests.json`: per-class banner colours and original crest art.
- `assets/glossary.json`: shared tooltip text for general D4 mechanics.
- `scripts/warplans_plan.py`, `assets/warplans.json`, `assets/warplans-plans.json`: War Plans trees (game data) and the recommended point plans per build focus.
- `references/build-schema.md`: full JSON shape, highlight tokens, page map.
- `references/research-protocol.md`: sources, search plan, current-season landmarks,
  per-purpose emphasis.
- `scripts/check_update.py`: compares this installed copy with the published `dist/latest.json` and updates it.
- `references/theorycraft-mode.md`: AI theorycraft (off-meta) mode: the engine in
  `tools/theorycraft/`, game data in `data/gamedata/`, assumptions, workflow and limits.
