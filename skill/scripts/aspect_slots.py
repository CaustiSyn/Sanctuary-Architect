"""Aspect slot rules from game data: which gear slots each Legendary Aspect can be imprinted on.

data/gamedata/<class>.json gives every aspect `slots`, read from the game's Affix definition
(arAllowedItemLabels) by tools/gamedata_from_d4data.py. The categories are

    Weapon  (any weapon, incl. off-hand Focus / Totem / Dagger)   Shield
    Helm  Chest  Gloves  Pants  Boots  Ring  Amulet

e.g. Offensive aspects usually go on Weapon/Gloves/Ring/Amulet, Defensive on Helm/Chest/Pants/
Shield/Amulet, Mobility on Boots/Amulet, Resource on Ring/Amulet, but each aspect has its own list.
render_build.py rejects a guide that puts an aspect on a slot it cannot go on (e.g. Aspect of
Disobedience on Boots) and the theorycraft engine only places aspects on allowed slots.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"

CATEGORIES = ["Weapon", "Shield", "Helm", "Chest", "Gloves", "Pants", "Boots", "Ring", "Amulet"]
ARMOR = {"Helm", "Chest", "Gloves", "Pants", "Boots"}
# What a plain "Offhand" slot can hold, per class (game weapon_types: Focus, Totem, Dagger, Shield).
OFFHAND = {"Necromancer": {"Weapon", "Shield"}, "Paladin": {"Weapon", "Shield"}}

# label word -> categories it may mean (first match wins, so specific words come first)
WORDS = [
    (r"\bshield\b", {"Shield"}),
    (r"\b(focus|totem|wand|dagger|sword|axe|mace|bow|crossbow|staff|quarterstaff|polearm|glaive|scythe|flail)s?\b",
     {"Weapon"}),
    (r"\boff[- ]?hand\b", None),  # class dependent, see OFFHAND
    (r"\b(weapons?|main[- ]?hand|dual[- ]?wield|ranged|melee|two[- ]?handed|one[- ]?handed|2h|1h|slashing|bludgeoning)\b",
     {"Weapon"}),
    (r"\brings?\b", {"Ring"}),
    (r"\bamulet\b", {"Amulet"}),
    (r"\bhelm(et)?\b", {"Helm"}),
    (r"\bchest\b", {"Chest"}),
    (r"\bgloves?\b", {"Gloves"}),
    (r"\b(pants|legs)\b", {"Pants"}),
    (r"\bboots?\b", {"Boots"}),
    (r"\bjewel(le)?ry\b", {"Ring", "Amulet"}),
    (r"\barmou?r\b", set(ARMOR)),
]


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _key(name):
    """Aspect name without 'Aspect' / 'of' / 'the' (guides write both 'Aspect of X' and 'X Aspect')."""
    return re.sub(r"aspect|of|the", "", _norm(name))


@lru_cache(maxsize=1)
def table():
    """normalised aspect name -> {name, type, slots, owner}."""
    out = {}
    if not GAMEDATA.exists():
        return out
    for p in sorted(GAMEDATA.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        for a in d.get("aspects", []):
            if a.get("slots"):
                out.setdefault(_key(a["name"]), {"name": a["name"], "type": a.get("type"), "slots": a["slots"],
                                                  "owner": d.get("class")})
    return out


def aspect(name):
    """Game-data aspect for a guide item name, or None (uniques, rares, unknown names)."""
    if not name or "aspect" not in name.lower():
        return None
    return table().get(_key(re.sub(r"\(.*?\)", "", name)))


def label_groups(label, cls=None):
    """A slot label as a list of category sets, one per slot it names ('Helm / Chest' -> [{Helm}, {Chest}]).
    An aspect must fit every set (any category inside a set). [] = not a gear slot or 'Any' (nothing to check)."""
    if not label:
        return []
    low = label.lower().replace("(or ", "/ ").replace(")", " ")
    groups = []
    for part in re.split(r"/|,|\bor\b|\+|&", low):
        part = part.strip()
        if not part:
            continue
        for pat, cats in WORDS:
            if re.search(pat, part):
                groups.append(set(cats) if cats is not None else set(OFFHAND.get(cls, {"Weapon"})))
                break
    return groups


def allowed_text(slots):
    s = list(slots)
    return s[0] if len(s) == 1 else ", ".join(s[:-1]) + " or " + s[-1]


def fits(a, label, cls=None):
    """True if aspect `a` (game-data entry) can go on every slot `label` names."""
    allowed = set(a["slots"])
    return all(g & allowed for g in label_groups(label, cls))


def slot_problem(cls, name, label):
    """Why the aspect `name` cannot go on slot `label`, or None."""
    a = aspect(name)
    if not a:
        return None
    allowed = set(a["slots"])
    bad = [g for g in label_groups(label, cls) if not g & allowed]
    if not bad:
        return None
    return (f"{a['name']} ({a['type']}) cannot go on '{label}': it can only be imprinted on "
            f"{allowed_text(a['slots'])}")


def _named(obj, path=""):
    """Yield (path, aspect-ish name, slot label) for every dict in a guide that has both."""
    if isinstance(obj, dict):
        label = obj.get("slot")
        if isinstance(label, str):
            for k in ("item", "name", "aspect"):
                v = obj.get(k)
                if isinstance(v, str):
                    yield path, v, label
        for k, v in obj.items():
            yield from _named(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _named(v, f"{path}[{i}]")


def guide_problems(d):
    """Errors for every aspect a guide puts on a slot the game does not allow (gear, stages, leveling)."""
    cls = (d.get("meta") or {}).get("class")
    errors = []
    for root in ("gear", "progression", "transition"):
        obj = d.get(root)
        if not obj:
            continue
        for path, name, label in _named(obj, root):
            why = slot_problem(cls, name, label)
            if why:
                errors.append(f"{path}: {why}")
    return errors


def assign(aspects, free, cls=None, first=None):
    """Place aspects on free slot labels so every aspect sits on a slot it can go on.
    Returns a list of labels (one per aspect, same order) or None if no valid placement exists.
    `first` (an aspect) is put on the Amulet when it can be (the engine's amulet bonus)."""
    free = list(free)
    n = len(aspects)
    ok = [[i for i, lab in enumerate(free) if _fits_entry(a, lab, cls)] for a in aspects]
    owner = {}  # slot index -> aspect index

    def place(ai, seen):
        for si in ok[ai]:
            if si in seen:
                continue
            seen.add(si)
            if si not in owner or place(owner[si], seen):
                owner[si] = ai
                return True
        return False

    order = list(range(n))
    if first is not None:
        for ai, a in enumerate(aspects):
            if a is first:
                amu = [si for si in ok[ai] if label_groups(free[si], cls) == [{"Amulet"}]]
                if amu:
                    ok[ai] = amu + [si for si in ok[ai] if si not in amu]
                order.remove(ai)
                order.insert(0, ai)
                break
    # most constrained aspects first so they get their slots
    rest = sorted(order[1:] if first is not None else order, key=lambda i: len(ok[i]))
    order = (order[:1] if first is not None else []) + rest
    for ai in order:
        if not place(ai, set()):
            return None
    out = [None] * n
    for si, ai in owner.items():
        out[ai] = free[si]
    if first is not None:  # keep `first` on the Amulet: swap with whoever got it, if that one fits first's slot
        fi = next((i for i, a in enumerate(aspects) if a is first), None)
        amu = next((i for i, lab in enumerate(out) if label_groups(lab, cls) == [{"Amulet"}]), None)
        if fi is not None and amu is not None and amu != fi and _fits_entry(aspects[amu], out[fi], cls):
            out[fi], out[amu] = out[amu], out[fi]
    return out


def _fits_entry(a, label, cls):
    """fits() for an engine/game-data aspect dict; aspects without `slots` (old data) fit anywhere."""
    if not a.get("slots"):
        return True
    return fits(a, label, cls)
