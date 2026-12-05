# Game data for the theorycraft engine

One file per class (`sorcerer.json`, ...) plus `generic.json` (aspects and uniques every class
can use). Each holds skills (damage coefficient, cooldown, cost, tags, skill-tree modifiers
with their group and level), aspects, uniques, temper families and glyphs, with tooltips
rendered at max legendary rank / top unique roll and parsed into `effects`. Each glyph also
carries `requires` (the attribute its bonus needs on allocated Paragon nodes in its radius, from
ParagonThreshold `Glyph_<Attr>_<Main|Side>`: 40 or 25) and `boosts_nodes` (normal / magic / rare,
the node rarity it magnifies in radius, or null), used by `tools/paragon_autopath.py`.
`paragon_rules.json` holds glyph radius by glyph level (`arGlyphRadiusLevels` in
`Global/globals.glo.json`: radius 3 from level 1, 4 from 25, 5 from 50), the glyph level caps
(Rare 50, Legendary 150) and each glyph's per-level bonus scaling (`ParagonGlyphAffix`
`flStartingBonusScalar` / `flAddedBonusScalarPerLevel`); refresh it with
`python tools/paragon_rules_from_d4data.py /path/to/d4data` after adding
`'/json/base/meta/Global/globals.glo.json'` to the sparse checkout.

**Source.** Generated from the Diablo IV game files as parsed by the community project
[DiabloTools/d4data](https://github.com/DiabloTools/d4data):

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/DiabloTools/d4data
cd d4data && git sparse-checkout set --no-cone /buildVersion.txt \
  '/json/base/meta/SkillKit/*' '/json/base/meta/Affix/*egendary_*' '/json/base/meta/Affix/*_Unique_*' \
  '/json/base/meta/Affix/Tempered_*' '/json/base/meta/Item/*_Unique_*' '/json/base/meta/ItemType/*' \
  '/json/base/meta/ParagonGlyph/*' '/json/base/meta/ParagonGlyphAffix/*' '/json/base/meta/ParagonThreshold/*' \
  '/json/base/meta/Power/Barbarian_*' '/json/base/meta/Power/Druid_*' '/json/base/meta/Power/Necro*' \
  '/json/base/meta/Power/Rogue_*' '/json/base/meta/Power/Sorcerer_*' '/json/base/meta/Power/Spiritborn_*' \
  '/json/base/meta/Power/Paladin_*' '/json/base/meta/Power/Warlock_*' '/json/base/meta/Power/ParagonGlyph_*' \
  '/json/enUS_Text/meta/StringList/Power_*' '/json/enUS_Text/meta/StringList/Affix_*' \
  '/json/enUS_Text/meta/StringList/Item_*' '/json/enUS_Text/meta/StringList/ParagonGlyph*' \
  '/json/base/meta/Recipe/Tempering_*' '/json/enUS_Text/meta/StringList/Recipe_Tempering_*' \
  '/json/enUS_Text/meta/StringList/AttributeDescriptions.stl.json'
python tools/gamedata_from_d4data.py /path/to/d4data --season <N>
python -m unittest discover -s tests
```

**Tempering.** `tempering.json` lists every temper manual per class (in-game name, category,
the slots its description allows, its affixes), read from `Recipe/Tempering_*` and the affixes they
grant. Refresh it alone with `python tools/gamedata_from_d4data.py /path/to/d4data --tempering-only`
after adding `'/json/base/meta/Recipe/Tempering_*' '/json/enUS_Text/meta/StringList/Recipe_Tempering_*'
'/json/enUS_Text/meta/StringList/Item_Tempering_*' '/json/enUS_Text/meta/StringList/AttributeDescriptions.stl.json'`
to the sparse checkout. `skill/scripts/tempering.py` uses it to check every guide's per-slot tempers.

**Equip rules.** Every unique carries `classes`, the classes that can equip it (the item's
`fUsableByClass`, falling back to its ItemType's), and `generic.json` carries `weapon_types`
(weapon ItemType -> classes). The engine only offers a class the uniques it can equip, and
`skill/scripts/equip_rules.py` makes `render_build.py` reject a guide that gives a class an
item it cannot use (e.g. The Grandfather, a two-handed sword, on a Rogue).

**Aspect slots.** Every aspect carries `slots`, the gear slots it can be imprinted on (its Affix
file's `arAllowedItemLabels`, mapped through the ItemType label ids: Weapon incl. Focus / Totem /
off-hand Dagger, Shield, Helm, Chest, Gloves, Pants, Boots, Ring, Amulet). Refresh them alone with
`python tools/gamedata_from_d4data.py /path/to/d4data --aspect-slots-only`.
`skill/scripts/aspect_slots.py` makes `render_build.py` reject an aspect on a slot it cannot go on
(e.g. Aspect of Disobedience, Defensive, on Boots), the engine only places aspects on allowed slots,
and `tools/backfill_aspect_slots.py --write` re-places the aspects of existing guides.

Re-run it when d4data publishes a new patch (each season), then re-run the tests.
`#` in a tooltip is a value the game computes server-side; the engine uses the defaults in
`data/theorycraft/assumptions.json` for those.

**Copyright.** Names, numbers and descriptions are Blizzard Entertainment's game data. They are
credited, and they are excluded from the Sanctuary Architect licence.

## tempering_ingame.json (hand-transcribed, ground truth for temper names)

Transcribed from in-game screenshots of the tempering lists (Season 16, 2026-12-05): the complete
WEAPONS list (15 lines) and the Offensive list. `skill/scripts/tempering.py` only accepts these lines
on the slots they cover; `tempering.json` (d4data) is used only for slots with no screenshot yet, with
a warning. The d4data per-skill tempers ("Chance for <skill> Projectiles to Cast Twice", "<skill> Size")
do not exist in game. Add a list here when new screenshots arrive (armour, boots, off-hand, jewellery).
