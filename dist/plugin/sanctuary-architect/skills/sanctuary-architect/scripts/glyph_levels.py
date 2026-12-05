"""Glyph levels for the Paragon planner: radius by glyph level, level caps and each glyph's
per-level bonus scaling (data/gamedata/paragon_rules.json, from the game files by
tools/paragon_rules_from_d4data.py), plus the attribute each glyph needs in its radius
(data/gamedata/<class>.json glyphs[].requires / boosts_nodes / scales_with).

render_build embeds `_paragon_rules` and `_glyph_rules` (only the glyphs a guide uses) so the
page can swap routes (`allocated_by_radius`, from tools/paragon_autopath.py) and show the radius,
the nodes that count toward each glyph's bonus and whether its threshold is met.
"""
import json
from pathlib import Path

GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"
RADII_ALLOWED = ("3", "4", "5")


def _load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def rules():
    r = _load(GAMEDATA / "paragon_rules.json")
    return {k: r.get(k) for k in ("radius_levels", "max_level", "max_level_by_rarity", "legendary_from",
                                  "paragon_level_cap", "build")} if r else {}


def glyph_rules(data):
    """{glyph name: {requires, boosts_nodes, scales_with, scaling}} for the glyphs on the guide's boards."""
    cls = str((data.get("meta") or {}).get("class", "")).lower()
    names = {str(b.get("glyph") or "").lower() for b in (data.get("paragon") or {}).get("boards") or []}
    scaling = (_load(GAMEDATA / "paragon_rules.json").get("glyphs") or {})
    out = {}
    for g in _load(GAMEDATA / f"{cls}.json").get("glyphs") or []:
        if g.get("name", "").lower() in names:
            out[g["name"]] = {"requires": g.get("requires"), "boosts_nodes": g.get("boosts_nodes"),
                              "scales_with": g.get("scales_with"),
                              "scaling": scaling.get(g.get("id"))}
    return out


def validate(d):
    """`allocated_by_radius` keys are glyph radii with masks the size of `allocated`;
    `glyph_plan_level` is a whole glyph level."""
    errors = []
    cap = (rules().get("max_level") or 150)
    for i, b in enumerate((d.get("paragon") or {}).get("boards") or []):
        where = f"paragon.boards[{i}] ({b.get('board', '?')})"
        lv = b.get("glyph_plan_level")
        if lv is not None and not (isinstance(lv, int) and 1 <= lv <= cap):
            errors.append(f"{where}: glyph_plan_level must be a whole number from 1 to {cap}")
        by = b.get("allocated_by_radius")
        if by is None:
            continue
        alloc = b.get("allocated") or []
        if not isinstance(by, dict) or any(k not in RADII_ALLOWED for k in by):
            errors.append(f"{where}: allocated_by_radius keys must be glyph radii {', '.join(RADII_ALLOWED)}")
            continue
        for k, m in by.items():
            if len(m) != len(alloc) or any(len(r) != len(alloc) for r in m):
                errors.append(f"{where}: allocated_by_radius[{k}] must be the same grid as allocated")
    return errors
