"""Load the extracted game data (data/gamedata/) and the engine's assumptions."""
import json
import re
from functools import lru_cache
from pathlib import Path

from .text import parse_effects

ROOT = Path(__file__).resolve().parents[2]
GAMEDATA = ROOT / "data" / "gamedata"
ASSUMPTIONS = ROOT / "data" / "theorycraft" / "assumptions.json"
PARAGON = ROOT / "skill" / "assets" / "paragon"
CLASSES = ["Barbarian", "Druid", "Necromancer", "Paladin", "Rogue", "Sorcerer", "Spiritborn", "Warlock"]


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def assumptions(path=None):
    return _load(path or ASSUMPTIONS)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def find_class(name):
    for c in CLASSES:
        if norm(c) == norm(name):
            return c
    raise KeyError(f"unknown class {name!r}; one of {', '.join(CLASSES)}")


_NUM = re.compile(r"(×)?([+-])?(\d+(?:\.\d+)?|#)(%)")


def parse_plain(text, skill_names=(), tags=()):
    """Effects from already-rendered text such as Paragon legendary nodes ('deal ×60% increased damage')."""
    vals = []
    for m in _NUM.finditer(text or ""):
        num = None if m.group(3) == "#" else float(m.group(3)) * (-1 if m.group(2) == "-" else 1)
        spec = ("x" if m.group(1) else "") + ("+" if m.group(2) == "+" else "") + "%"
        vals.append((num, spec, m.start(), m.end()))
    return parse_effects(text or "", vals, skill_names, tags)


def legendary_nodes(cls, skill_names, tags):
    p = PARAGON / f"{cls.lower()}.json"
    if not p.exists():
        return []
    out = []
    for board, b in _load(p).get("boards", {}).items():
        for ent in b.get("legend", {}).values():
            if ent.get("t") == "legendary":
                out.append({"id": board, "name": ent.get("n") or board, "board": board, "text": ent.get("x", ""),
                            "effects": parse_plain(ent.get("x", ""), skill_names, tags)})
                break
    return out


def can_equip(cls, item):
    """True if `cls` can equip this unique. Items without `classes` (old game data) pass."""
    classes = item.get("classes")
    return classes is None or cls in classes


@lru_cache(maxsize=16)
def load_class(cls):
    """Everything the engine needs for one class, with generic aspects/uniques merged in."""
    cls = find_class(cls)
    d = _load(GAMEDATA / f"{cls.lower()}.json")
    g = _load(GAMEDATA / "generic.json") if (GAMEDATA / "generic.json").exists() else {"aspects": [], "uniques": []}
    names = [s["name"] for s in d["skills"]]
    vocab = d.get("tag_vocabulary") or []
    aspects = [dict(a, source=cls) for a in d["aspects"]] + [dict(a, source="Generic") for a in g.get("aspects", [])]
    uniques = [dict(u, source=cls) for u in d["uniques"]] + [dict(u, source="Generic") for u in g.get("uniques", [])]
    # only uniques this class can equip (game data's fUsableByClass): no 2H swords on a Rogue
    uniques = [u for u in uniques if can_equip(cls, u)]
    # generic items were parsed against every class's skill names; keep only this class's
    for item in aspects + uniques:
        for e in item["effects"]:
            e["skills"] = [s for s in e["skills"] if s in names]
    return {
        "class": cls,
        "patch": d.get("patch"),
        "season_number": d.get("season_number"),
        "skills": d["skills"],
        "skill_names": names,
        "tags": vocab,
        "aspects": aspects,
        "uniques": uniques,
        "tempers": d.get("tempers", []),
        "glyphs": d.get("glyphs", []),
        "legendary_nodes": legendary_nodes(cls, names, vocab),
    }


def by_name(items, name):
    n = norm(name)
    for it in items:
        if norm(it["name"]) == n:
            return it
    # aspects are often written without "Aspect" / "of"
    n2 = re.sub(r"aspect|of|the", "", n)
    for it in items:
        if re.sub(r"aspect|of|the", "", norm(it["name"])) == n2:
            return it
    return None
