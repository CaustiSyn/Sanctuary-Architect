"""Class equip rules from game data: which uniques and weapon types each class can use.

Reads data/gamedata/*.json (generated from the game files by tools/gamedata_from_d4data.py),
where every unique carries `classes` (the item's fUsableByClass) and generic.json carries
`weapon_types` (weapon ItemType -> classes). Used by render_build.py to reject a guide that
puts an item on a class that cannot equip it, e.g. The Grandfather (two-handed sword) on a
Rogue, or another class's unique.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

# the repo's game data; falls back to ./data/gamedata when the skill runs from an installed copy
GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"

# Words a guide uses for a weapon type in a slot label -> game ItemTypes it may mean.
WEAPON_WORDS = [
    (r"two[- ]?handed sword|2h sword|greatsword", ["Sword2H"]),
    (r"two[- ]?handed axe|2h axe|greataxe", ["Axe2H"]),
    (r"two[- ]?handed mace|2h mace|maul", ["Mace2H"]),
    (r"two[- ]?handed scythe|2h scythe", ["Scythe2H"]),
    (r"\bpolearm\b", ["Polearm"]),
    (r"\bglaive\b", ["Glaive"]),
    (r"\bquarterstaff\b", ["Quarterstaff"]),
    (r"(?<!quarter)\bstaff\b", ["Staff", "StaffSorcerer", "StaffDruid"]),
    (r"\bcrossbow\b", ["Crossbow2H", "Crossbow"]),
    (r"\bbow\b", ["Bow"]),
    (r"\bwand\b", ["Wand"]),
    (r"\btotem\b", ["OffHandTotem"]),
    (r"\bfocus\b", ["Focus", "FocusBookOffHand"]),
    (r"\bshield\b", ["Shield", "ShieldHTH"]),
    (r"\bscythe\b", ["Scythe"]),
    (r"\bdagger\b", ["Dagger"]),
    (r"\bflail\b", ["Flail"]),
]


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@lru_cache(maxsize=1)
def tables():
    """(uniques by normalised name -> {name, item_type, classes, owner}, weapon_types)."""
    uniques, weapon_types = {}, {}
    if not GAMEDATA.exists():
        return uniques, weapon_types
    for p in sorted(GAMEDATA.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        owner = d.get("class")
        weapon_types.update(d.get("weapon_types") or {})
        for u in d.get("uniques", []):
            if "classes" not in u:
                continue
            uniques[_norm(u["name"])] = {"name": u["name"], "item_type": u.get("item_type"), "slot": u.get("slot"),
                                         "classes": u["classes"], "owner": owner}
    return uniques, weapon_types


def unique_problem(cls, name):
    """Why `cls` cannot equip the unique `name`, or None (also None for names that are not uniques)."""
    uniques, _ = tables()
    u = uniques.get(_norm(name))
    if not u or not cls:
        return None
    if cls in u["classes"]:
        return None
    if u["owner"] not in ("Generic", cls) and u["owner"] in u["classes"]:
        return f"{u['name']} is a {u['owner']} unique"
    return f"{u['name']} ({u['item_type']}) can only be equipped by {', '.join(u['classes'])}"


def weapon_word_problem(cls, label):
    """Why a slot label like 'Two-Handed Sword' names a weapon type `cls` cannot use, or None."""
    _, weapon_types = tables()
    if not weapon_types or not cls:
        return None
    low = (label or "").lower()
    for pat, types in WEAPON_WORDS:
        if re.search(pat, low):
            known = [t for t in types if t in weapon_types]
            if known and not any(cls in weapon_types[t] for t in known):
                users = sorted({c for t in known for c in weapon_types[t]})
                return f"'{label}': {cls} cannot use this weapon type (only {', '.join(users)})"
            return None
    return None


def _gear_items(obj, path=""):
    """Yield (path, field, value) for every item/name/slot string in gear-like places of a guide."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if isinstance(v, str) and k in ("item", "name", "unique", "slot"):
                yield p, k, v
            else:
                yield from _gear_items(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _gear_items(v, f"{path}[{i}]")


def guide_problems(d):
    """Errors for gear this guide's class cannot equip, anywhere in gear or leveling stages."""
    cls = (d.get("meta") or {}).get("class")
    errors = []
    places = {"gear": d.get("gear"), "progression": d.get("progression"), "transition": d.get("transition")}
    for root, obj in places.items():
        if not obj:
            continue
        for path, field, value in _gear_items(obj, root):
            why = weapon_word_problem(cls, value) if field == "slot" else unique_problem(cls, value)
            if why:
                errors.append(f"{path}: {why}")
    return errors
