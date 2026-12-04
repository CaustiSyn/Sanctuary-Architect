#!/usr/bin/env python3
"""Build data/gamedata/paragon_rules.json: glyph radius by glyph level, glyph level caps and how
each glyph's bonuses scale per level, from the Diablo IV game files (DiabloTools/d4data).

Sources in d4data (sparse checkout):
  /json/base/meta/Global/globals.glo.json        arGlyphRadiusLevels (glyph level each radius needs)
                                                  unk_8f2bc8b (max glyph level per glyph rarity)
  /json/base/meta/ParagonGlyph/*                  each glyph's affixes
  /json/base/meta/ParagonGlyphAffix/*             flStartingBonusScalar, flAddedBonusScalarPerLevel

Usage: python tools/paragon_rules_from_d4data.py /path/to/d4data
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "gamedata" / "paragon_rules.json"
RARITY = {0: "magic", 1: "rare", 2: "legendary"}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def find_globals(meta):
    g = load(meta / "Global" / "globals.glo.json")
    stack = [g]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if "arGlyphRadiusLevels" in x:
                return x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    raise SystemExit("arGlyphRadiusLevels not found in globals.glo.json")


def main(d4):
    d4 = Path(d4)
    meta = d4 / "json" / "base" / "meta"
    g = find_globals(meta)
    levels = g["arGlyphRadiusLevels"]  # index i = radius i+1, value = glyph level it needs
    radius = []
    for i, lv in enumerate(levels):
        r = i + 1
        if radius and radius[-1]["level"] == max(1, lv):
            radius[-1]["radius"] = r
        else:
            radius.append({"level": max(1, lv), "radius": r})
    caps = g.get("unk_8f2bc8b") or []
    max_by = {RARITY[i]: v for i, v in enumerate(caps) if i in RARITY}
    glyphs = {}
    for f in sorted((meta / "ParagonGlyph").glob("*.gph.json")):
        gd = load(f)
        gid = f.name.split(".")[0]
        out = {}
        for a in gd.get("arAffixes") or []:
            af = meta / "ParagonGlyphAffix" / f"{a['name']}.gaf.json"
            if not af.exists():
                continue
            x = load(af)
            kind = "threshold" if x.get("arThresholdSelector") else ("legendary" if x.get("eRequiredRarity") == 2 else "main")
            out[kind] = {"affix": a["name"], "start": round(x.get("flStartingBonusScalar") or 0, 6),
                         "per_level": round(x.get("flAddedBonusScalarPerLevel") or 0, 6)}
        if out:
            glyphs[gid] = out
    build = (d4 / "buildVersion.txt").read_text().strip() if (d4 / "buildVersion.txt").exists() else ""
    doc = {
        "_note": ("Glyph radius by glyph level, glyph level caps and per-level bonus scaling. Game data (c) Blizzard "
                  "Entertainment via DiabloTools/d4data, excluded from this project's licence. Regenerate with "
                  "tools/paragon_rules_from_d4data.py."),
        "build": build,
        "radius_levels": radius,
        "radius_source": "globals.glo.json arGlyphRadiusLevels " + json.dumps(levels) + " (index i = radius i+1, value = glyph level needed)",
        "max_level": max(max_by.values()) if max_by else 150,
        "max_level_by_rarity": max_by,
        "legendary_from": (max_by.get("rare") or 50) + 1,
        "paragon_level_cap": 300,
        "paragon_level_cap_source": ("Not in the game files we read: Blizzard patch 2.0 notes (Vessel of Hatred, Oct 2024) set "
                                     "the Paragon level cap to 300, 1 point per level (globals nParagonPointsEarnedPerLevel = "
                                     + str(g.get("nParagonPointsEarnedPerLevel")) + "); no later patch notes change it."),
        "scaling_note": ("Each glyph affix's value is its power budget x (start + per_level x (glyph level - 1)); the guide "
                         "pages show it relative to level 1 (legendary bonus: relative to its first level)."),
        "glyphs": glyphs,
    }
    OUT.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: radius {radius}, caps {max_by}, {len(glyphs)} glyphs")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
