"""Staged gear: every guide shows its gear in three tabs the reader can flip between, and the
renderer checks that each stage only recommends items you can actually have at that point.

Leveling guides                      Endgame guides
  starter     Starter (Rares)          starter  Starter (minimum viable, incl. required Uniques)
  legendary   Legendary (Aspects)      mid      Mid Game (Torment, every Aspect and Unique)
  transition  Transition (to endgame)  final    Endgame Final (Mythics + acquisition order)

Availability rules (Season 16, Lord of Hatred item system):
  * Mythic Uniques are endgame-only (Torment drops, Resplendent Spark crafting, Season Rank
    Sparks). They may only appear in an endgame guide's `final` stage: never in a leveling
    guide (gear, stages, progression, transition) and never in Starter or Mid Game.
  * Aspects only exist on Legendary items (Lord of Hatred removed the Codex of Power, so an
    Aspect cannot be imprinted on a Rare). A Rare/Magic slot must not carry an aspect.
  * Leveling Starter is Rare (yellow) gear with affix and temper targets: no Legendaries or
    Uniques yet.

Gear-aware Overall tier: each stage carries a grade (the build's overall strength with that
stage's gear). `tiers.overall` must equal the weighted blend below, so a build that only works
once its Mythic drops ranks below one that is strong from its Starter gear.
"""
import json
import math
import re
from functools import lru_cache
from pathlib import Path

GRADES = ["S+", "S", "A+", "A", "B+", "B", "C", "D"]

LEVELING_STAGES = [("starter", "Starter"), ("legendary", "Legendary"), ("transition", "Transition")]
ENDGAME_STAGES = [("starter", "Starter"), ("mid", "Mid Game"), ("final", "Endgame Final")]

# Which stage `gear.slots` (the paper doll, loot filters, engine) mirrors.
MAIN_STAGE = {"leveling": "legendary", "endgame": "final"}

# Weights of each stage grade in the gear-aware Overall tier.
WEIGHTS = {
    "leveling": {"starter": 0.3, "legendary": 0.4, "transition": 0.3},
    "endgame": {"starter": 0.2, "mid": 0.3, "final": 0.5},
}

# Rarities each stage may recommend. "warn" ones are allowed but flagged.
ALLOWED = {
    ("leveling", "starter"): ({"Rare", "Magic", "Common"}, set()),
    ("leveling", "legendary"): ({"Rare", "Legendary", "Unique"}, set()),
    ("leveling", "transition"): ({"Rare", "Legendary", "Unique"}, set()),
    ("endgame", "starter"): ({"Rare", "Legendary", "Unique"}, set()),
    ("endgame", "mid"): ({"Legendary", "Unique"}, {"Rare"}),
    ("endgame", "final"): ({"Legendary", "Unique", "Mythic"}, {"Rare"}),
}

GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"
MYTHIC_TOKEN = re.compile(r"\{m:([^{}]+)\}")
ANY_TOKEN = re.compile(r"\{[a-z]:([^{}]+)\}")


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@lru_cache(maxsize=1)
def mythics():
    """Normalised name -> display name of every Mythic Unique in the game data."""
    out = {}
    if GAMEDATA.exists():
        for p in sorted(GAMEDATA.glob("*.json")):
            for u in json.loads(p.read_text(encoding="utf-8")).get("uniques", []):
                if u.get("mythic"):
                    out[_norm(u["name"])] = u["name"]
    return out


def is_mythic_name(name):
    n = _norm(name)
    return bool(n) and any(n == k or n.startswith(k) for k in mythics())


def kind(d):
    p = str((d.get("meta") or {}).get("purpose", "")).lower()
    return "leveling" if p.startswith("level") else "endgame"


def expected(d):
    return LEVELING_STAGES if kind(d) == "leveling" else ENDGAME_STAGES


def rarity(r):
    r = str(r or "").lower()
    for name in ("Mythic", "Unique", "Legendary", "Rare", "Magic", "Common"):
        if name.lower() in r:
            return name
    return ""


def looks_like_aspect(item):
    return bool(re.search(r"\baspect\b", str(item or ""), re.I))


def stage_slots(d, st):
    """A stage's slots; the main stage falls back to gear.slots."""
    if st.get("slots"):
        return st["slots"]
    if st.get("key") == MAIN_STAGE[kind(d)]:
        return (d.get("gear") or {}).get("slots") or []
    return []


def resolved(d):
    """gear.stages with every stage's slots filled in (for the template)."""
    out = []
    for st in (d.get("gear") or {}).get("stages") or []:
        s = dict(st)
        s["slots"] = stage_slots(d, st)
        out.append(s)
    return out


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _items(obj, path):
    """(path, name) for every item-like value: item / name / unique / aspect fields."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, str) and k in ("item", "name", "unique"):
                yield p, v
            else:
                yield from _items(v, p)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _items(v, f"{path}[{i}]")


def _mythic_mentions(obj, path):
    errs = []
    for p, v in _items(obj, path):
        if is_mythic_name(v):
            errs.append(f"{p}: {v} is a Mythic Unique")
    for s in _strings(obj):
        for m in ANY_TOKEN.finditer(s):
            if m.group(0).startswith("{m:") or is_mythic_name(m.group(1)):
                errs.append(f"{path}: mentions Mythic {m.group(1)}")
    return errs


def _slot_problems(where, s, allowed, warn_only):
    errors, warnings = [], []
    r = rarity(s.get("rarity"))
    item = s.get("item") or ""
    if not r:
        errors.append(f"{where} ({s.get('slot')}): rarity missing")
        return errors, warnings
    if r != "Mythic" and is_mythic_name(item):
        errors.append(f"{where} ({s.get('slot')}): {item} is a Mythic Unique but rarity says {r}")
        r = "Mythic"
    if r not in allowed and r not in warn_only:
        errors.append(f"{where} ({s.get('slot')}): {r} item '{item}' is not available at this stage "
                      f"(allowed: {', '.join(sorted(allowed))})")
    elif r in warn_only:
        warnings.append(f"{where} ({s.get('slot')}): {r} item at this stage; is there no Legendary/Unique upgrade?")
    if r in ("Rare", "Magic", "Common") and (s.get("aspect") or looks_like_aspect(item)):
        errors.append(f"{where} ({s.get('slot')}): aspects only roll on Legendary items since Lord of Hatred "
                      f"(no Codex imprinting); '{s.get('aspect') or item}' cannot be on a {r}")
    return errors, warnings


def grade_index(g):
    g = str(g or "").strip()
    return GRADES.index(g) if g in GRADES else None


def blend(d):
    """Gear-aware Overall grade from the stage grades, or None when a stage grade is missing."""
    w = WEIGHTS[kind(d)]
    got = {st.get("key"): grade_index(st.get("grade")) for st in (d.get("gear") or {}).get("stages") or []}
    if any(got.get(k) is None for k in w):
        return None
    x = sum(w[k] * got[k] for k in w)
    return GRADES[min(len(GRADES) - 1, int(math.floor(x + 0.5)))]


def problems(d):
    """(errors, warnings) for staged gear and item availability by stage."""
    errors, warnings = [], []
    k = kind(d)
    gear = d.get("gear") or {}
    if (d.get("meta") or {}).get("superseded_by") and not gear.get("stages"):
        return errors, warnings
    # Leveling guides: no Mythic anywhere.
    if k == "leveling":
        for root in ("gear", "progression", "transition", "overview", "variants", "skills", "stats", "systems"):
            obj = d.get(root)
            if root == "gear" and obj:
                obj = {kk: vv for kk, vv in obj.items() if kk != "stages"}  # stages checked below
            if obj:
                errors += [f"{e} (leveling guides cannot recommend Mythic Uniques: they are endgame-only)"
                           for e in _mythic_mentions(obj, root)]
        for i, u in enumerate(gear.get("uniques") or []):
            if re.search("myth", str(u.get("priority", "")), re.I):
                errors.append(f"gear.uniques[{i}]: priority Mythic in a leveling guide")
    stages = gear.get("stages")
    want = expected(d)
    if not stages:
        errors.append("gear.stages missing: every guide needs the three gear tabs "
                      + " / ".join(n for _, n in want) + " (see build-schema.md, Gear stages)")
        return errors, warnings
    keys = [s.get("key") for s in stages]
    if keys != [key for key, _ in want]:
        errors.append(f"gear.stages keys must be {[key for key, _ in want]} in that order, got {keys}")
        return errors, warnings
    for i, st in enumerate(stages):
        where = f"gear.stages[{i}] ({st['key']})"
        allowed, warn_only = ALLOWED[(k, st["key"])]
        slots = stage_slots(d, st)
        if not slots:
            errors.append(f"{where}: slots empty")
        for j, s in enumerate(slots):
            e, w = _slot_problems(f"{where}.slots[{j}]", s, allowed, warn_only)
            errors += e
            warnings += w
        if grade_index(st.get("grade")) is None:
            errors.append(f"{where}: grade must be one of {GRADES}")
        if not st.get("when"):
            warnings.append(f"{where}: `when` missing (level / Torment / Pit tier this stage is for)")
        if "Mythic" not in allowed:
            rest = {kk: vv for kk, vv in st.items() if kk != "slots"}
            errors += [f"{e} (Mythics only belong in Endgame Final)" for e in _mythic_mentions(rest, where)]
        if k == "endgame" and st["key"] == "final" and not st.get("acquire"):
            errors.append(f"{where}: `acquire` (the order to farm the final items, Mythics included) is required")
    g = blend(d)
    have = str(((d.get("tiers") or {}).get("overall") or {}).get("grade", "")).strip() \
        if isinstance((d.get("tiers") or {}).get("overall"), dict) else str((d.get("tiers") or {}).get("overall", "")).strip()
    if g and have and have != g:
        errors.append(f"tiers.overall is {have} but the gear-aware blend of the stage grades is {g} "
                      f"({', '.join(str(st['key']) + ' ' + str(st.get('grade')) for st in stages)}); set tiers.overall to {g}")
    return errors, warnings


def index_fields(d):
    """Stage summary for guides/index.json."""
    stages = (d.get("gear") or {}).get("stages") or []
    if not stages:
        return {}
    grades = {st["key"]: st.get("grade") for st in stages if st.get("key")}
    first, last = grade_index(stages[0].get("grade")), grade_index(stages[-1].get("grade"))
    out = {"stage_grades": grades, "stage_names": [st.get("name") or dict(expected(d)).get(st.get("key"), "") for st in stages]}
    if first is not None and last is not None:
        out["gear_gate"] = max(0, first - last)  # grade steps between Starter and the last stage
    if kind(d) == "endgame":
        out["mythic_final"] = any(rarity(s.get("rarity")) == "Mythic" for s in stage_slots(d, stages[-1]))
    return out


def grade_of(d):
    """The guide's authored tiers.overall grade."""
    ov = (d.get("tiers") or {}).get("overall")
    return str(ov.get("grade", "") if isinstance(ov, dict) else ov or "").strip()
