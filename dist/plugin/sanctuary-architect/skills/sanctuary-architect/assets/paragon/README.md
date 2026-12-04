# Paragon board layouts

One file per class (`sorcerer.json`, `barbarian.json`, ...) holding every board's 21 x 21
node grid. Guides reference boards by name and only store which nodes are taken.
Format and cell codes: `skill/references/build-schema.md` → "Paragon map data".

**Source.** Generated from the Diablo IV game files as parsed by the community project
[DiabloTools/d4data](https://github.com/DiabloTools/d4data):

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/DiabloTools/d4data
cd d4data && git sparse-checkout set --no-cone /buildVersion.txt '/json/base/meta/ParagonBoard/*' \
  '/json/base/meta/ParagonNode/*' '/json/base/meta/ParagonThreshold/*' '/json/base/meta/Power/Paragon_*' \
  /json/base/meta/GameBalance/AttributeFormulas.gam.json '/json/enUS_Text/meta/StringList/Paragon*' \
  '/json/enUS_Text/meta/StringList/Power_Paragon_*' /json/enUS_Text/meta/StringList/AttributeDescriptions.stl.json
python tools/paragon_from_d4data.py /path/to/d4data --season <N>
```

Re-run it when d4data publishes a new patch (each season). `#` in a stat means the game
computes that value from a server-side power budget that is not in the game files; check the
number in-game.

**Copyright.** The layouts, node names and descriptions are Blizzard Entertainment's game
data. They are credited, and they are excluded from the Sanctuary Architect licence.

**Routes.** `tools/paragon_autopath.py guides/<class>/<slug>.json` fills a guide's
`allocated` masks with a computed route (legendary node, glyph socket, rare nodes in glyph
range, gates to child boards) and sets each attached board's `rotation` to the one of 0/90/180/270
that needs the fewest points (`--all` does every guide, `--keep-rotation` keeps the guide's
rotations). Hand-edit the masks when a creator's exact path is known.
