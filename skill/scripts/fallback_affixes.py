"""Fallback affixes: a 5th and 6th stat per gear slot, for when a drop misses the main picks.

Every Rare/Legendary slot lists its four recommended affixes in priority order. When an item
rolls one or two of them badly (or not at all), `fallback_affixes` says what else is worth
keeping on that slot for this build:

    {"slot": "Gloves", "affixes": ["Critical Strike Chance", "Attack Speed", ...],
     "fallback_affixes": ["Lucky Hit Chance", "Resource Cost Reduction"]}

The candidates come from the game's own affix pool (data/gamedata/affixes.json, built from
d4data's Affix files by tools/gamedata_from_d4data.py --affixes-only), so a fallback always
rolls on that slot for that class. They are ranked for the build: the guide's stat priority
first, then the main skill (its damage type, category, ranks), then a general value table with
defensive stats weighted up on armour. Affixes already listed and the inherent Weapon Damage line
are skipped (a tempered affix is a separate line, so it does not block the regular one).

Uniques and Mythics roll a fixed set of affixes, so they get no fallbacks.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

try:
    import tempering
except ImportError:  # imported as skill.scripts.fallback_affixes
    from . import tempering  # type: ignore

GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"

COUNT = 2
FIXED = {"unique", "mythic"}  # fixed affix sets: no fallback roll to look for
TWO_HAND = re.compile(r"two.?hand|2h|bow|crossbow|staff|polearm|glaive|quarterstaff|scythe", re.I)
OFFHAND_DEFAULT = {"Sorcerer": "Focus", "Necromancer": "Focus", "Druid": "Totem", "Paladin": "Shield",
                   "Warlock": "Focus", "Spiritborn": "Focus"}
MAIN_STAT = {"Barbarian": "Strength", "Paladin": "Strength", "Rogue": "Dexterity", "Spiritborn": "Dexterity",
             "Sorcerer": "Intelligence", "Necromancer": "Intelligence", "Druid": "Willpower", "Warlock": "Willpower"}
SKIP = {"Weapon Damage"}

# General value of each affix for a damage build (0-100); build context adds to it.
BASE = {
    "All Damage Multiplier": 88, "Critical Strike Damage Multiplier": 84, "Vulnerable Damage Multiplier": 84,
    "Ranks to All Skills": 82, "Critical Strike Chance": 80, "Attack Speed": 74, "Maximum Life": 72,
    "Movement Speed": 66, "Cooldown Reduction": 56, "Resistance to All Elements": 56, "Damage Reduction": 60,
    "Lucky Hit Chance": 50, "Resource Cost Reduction": 50, "Maximum Evade Charges": 52, "Resource Generation": 44,
    "Attacks Reduce Evade's Cooldown": 44, "Dodge Chance": 40, "Maximum Resource": 38, "Healing Received": 34,
    "Movement Speed after Evading": 34, "Lucky Hit: Chance to Restore Primary Resource": 34, "Life On Hit": 30,
    "Impairment Reduction": 30, "Life On Kill": 26, "Life Regeneration": 20, "Potion Capacity": 16, "Thorns": 8,
    "Armor": 54, "Barrier Generation": 28, "Fortify Generation": 28,
}
DEFENSIVE = re.compile(r"Life|Armor|Barrier|Fortify|Resistance|Damage Reduction|Dodge|Healing|Impairment|Thorns|Potion|Evade|Movement", re.I)
ARMOUR = {"Helm", "Chest", "Pants", "Boots", "Shield"}
DOT_WORDS = re.compile(r"\b(poison|bleed|burn|damage over time|dot|shadow damage over time|blight|rot)\w*", re.I)


def _norm(s):
    s = re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(s or "")).lower()
    s = re.sub(r"\bmultiplier\b|\bmult\b", "", s).replace("ranks of", "ranks to").replace("total ", "")
    s = re.sub(r"[^a-z0-9]", "", s)
    return s[:-1] if s.endswith("s") else s


def same(a, b):
    """Same affix, allowing the guides' short names ('Critical Strike Damage' = '... Multiplier')."""
    x, y = _norm(a), _norm(b)
    return bool(x) and (x == y or (min(len(x), len(y)) >= 8 and (x in y or y in x)
                                   and not (x.startswith("rank") ^ y.startswith("rank"))))


@lru_cache(maxsize=1)
def table():
    p = GAMEDATA / "affixes.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"affixes": []}


@lru_cache(maxsize=1)
def _skills():
    out = {}
    for p in GAMEDATA.glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("skills"):
            out[d.get("class")] = d["skills"]
    return out


def pool_slot(cls, s):
    """Guide slot -> the affix-pool slot (Weapon1H, Weapon2H, Helm, ..., Shield, Focus, Totem) or None."""
    label = s.get("slot") or ""
    st = tempering.slot_type(label, cls)
    if st is None:
        return None
    text = f"{label} {s.get('item') or ''}"
    if st == "Weapon":
        if cls in tempering.DUAL_WIELD and re.search(r"off.?hand|dual", label, re.I):
            return "Weapon1H"
        return "Weapon2H" if TWO_HAND.search(text) else "Weapon1H"
    if st == "Offhand":
        for k in ("Shield", "Focus", "Totem"):
            if k.lower() in text.lower():
                return k
        return OFFHAND_DEFAULT.get(cls, "Focus")
    return st


def pool(cls, slot):
    return [a["text"] for a in table().get("affixes", []) if slot in a["slots"] and cls in a["classes"]]


def rolls_on(cls, slot_label, affix, item=""):
    ps = pool_slot(cls, {"slot": slot_label, "item": item})
    return bool(ps) and any(same(affix, t) for t in pool(cls, ps))


def context(d):
    """What the build cares about, read from the guide: main skill, bar, damage types, priorities."""
    meta = d.get("meta") or {}
    cls = meta.get("class")
    skills = {s["name"].lower(): s for s in _skills().get(cls, [])}
    bar = [b.get("name", "") for b in (d.get("skills") or {}).get("bar") or [] if isinstance(b, dict)]
    main = None
    for b in (d.get("skills") or {}).get("bar") or []:
        if isinstance(b, dict) and re.search(r"main|primary damage|core damage", b.get("note", ""), re.I):
            main = b.get("name")
            break
    if not main:
        m = re.match(r"^(.+?) (?:" + re.escape(cls or "") + r")\b", meta.get("build_name", ""))
        main = m.group(1) if m else (bar[1] if len(bar) > 1 else (bar[0] if bar else None))
    ms = skills.get((main or "").lower()) or {}
    prio = [p.get("stat", "") if isinstance(p, dict) else str(p) for p in (d.get("stats") or {}).get("priority") or []]
    blob = " ".join([meta.get("build_name", ""), meta.get("archetype", ""), meta.get("tagline", ""),
                     " ".join(prio), " ".join(str(p.get("why", "")) for p in (d.get("stats") or {}).get("priority") or []
                                              if isinstance(p, dict))])
    types = {ms.get("damage_type")} if ms.get("damage_type") else set()
    types |= {t for t in ("Physical", "Fire", "Cold", "Lightning", "Poison", "Shadow", "Holy")
              if re.search(rf"\b{t}\b", meta.get("archetype", "") + " " + " ".join(prio), re.I)}
    cats = {c for c in [ms.get("category")] + list(ms.get("tags") or []) if c}
    for b in bar:
        bs = skills.get(b.lower()) or {}
        if bs.get("category") == "Imbuement":
            cats.add("Imbuement")
    return {"class": cls, "main": main, "bar": [b.lower() for b in bar], "types": types, "cats": cats,
            "prio": prio, "blob": blob, "dot": bool(DOT_WORDS.search(blob))}


def score(affix, slot, ctx):
    """Value of a candidate affix on this slot for this build, or None if it does nothing for it."""
    v = BASE.get(affix)
    m = re.match(r"^Ranks to (.+?)( Skills)?$", affix)
    if m:
        name, is_tag = m.group(1).lower(), bool(m.group(2))
        if name == "all":
            v = BASE["Ranks to All Skills"]
        elif (ctx["main"] or "").lower() == name:
            v = 86
        elif is_tag and any(_norm(c) == _norm(name) for c in ctx["cats"]):
            v = 80
        elif name in ctx["bar"]:
            v = 46
        else:
            return None
    elif affix == MAIN_STAT.get(ctx["class"]):
        v = 70
    elif affix in {"Strength", "Dexterity", "Intelligence", "Willpower"}:
        return None
    elif re.match(r"^(\w+) Damage Multiplier$", affix) and affix.split()[0] not in ("All", "Vulnerable", "Critical"):
        if affix.split()[0] not in ctx["types"]:
            return None
        v = 86
    elif re.match(r"^(\w+) Resistance$", affix):
        v = 24
    elif re.match(r"^(\w+) (On Kill|Regeneration)$", affix) and affix.split()[0] != "Life":
        v = 36
    elif affix == "Damage over Time Multiplier":
        if not ctx["dot"]:
            return None
        v = 84
    if v is None:
        return None
    if affix == "Thorns" and re.search(r"thorns", ctx["blob"], re.I):
        v = 80
    if affix in ("Barrier Generation", "Fortify Generation") and re.search(affix.split()[0][:7], ctx["blob"], re.I):
        v += 30
    if affix.startswith("Lucky Hit") and re.search(r"lucky hit", ctx["blob"], re.I):
        v += 18
    if affix == "Movement Speed" and slot != "Boots":
        v -= 20
    for i, p in enumerate(ctx["prio"]):
        parts = re.split(r"\s*/\s*|\s*,\s*| and ", p)
        if any(same(affix, x) or same(affix, x + " Multiplier") for x in parts + [p]):
            v += 30 - 3 * i
            break
    if slot in ARMOUR and DEFENSIVE.search(affix):
        v += 10
    return v


def pick(d, s, ctx=None, n=COUNT):
    """The n best fallback affixes for slot dict s in guide d (best first), [] for fixed-affix items."""
    if (s.get("rarity") or "").lower() in FIXED:
        return []
    ctx = ctx or context(d)
    cls = ctx["class"]
    ps = pool_slot(cls, s)
    if not ps:
        return []
    taken = list(s.get("affixes") or [])
    ranked = []
    for a in pool(cls, ps):
        if a in SKIP or any(same(a, x) for x in taken):
            continue
        v = score(a, ps, ctx)
        if v is not None:
            ranked.append((-v, a))
    return [a for _, a in sorted(ranked)[:n]]


def _all_slots(d):
    g = d.get("gear") or {}
    yield from g.get("slots") or []
    for st in g.get("stages") or []:
        yield from st.get("slots") or []


def fill(d, overwrite=False):
    """Write `fallback_affixes` on every slot of gear.slots and gear.stages[*].slots. Returns the count."""
    ctx = context(d)
    n = 0
    for s in _all_slots(d):
        if s.get("fallback_affixes") and not overwrite:
            continue
        fb = pick(d, s, ctx)
        if fb:
            s["fallback_affixes"] = fb
            n += 1
        else:
            s.pop("fallback_affixes", None)
    return n


def annotate(d, stages):
    """For the template: fill fallbacks on resolved stage slots that do not have them yet."""
    ctx = context(d)
    for st in stages:
        for s in st.get("slots") or []:
            if "fallback_affixes" not in s:
                fb = pick(d, s, ctx)
                if fb:
                    s["fallback_affixes"] = fb
    return stages


def problems(d, stages):
    """(errors, warnings) for explicit fallback_affixes on resolved stage slots."""
    errors, warnings = [], []
    cls = (d.get("meta") or {}).get("class")
    if not table().get("affixes"):
        return errors, ["fallback_affixes: no affix pool; run tools/gamedata_from_d4data.py --affixes-only"]
    for st in stages:
        for s in st.get("slots") or []:
            fb = s.get("fallback_affixes")
            if not fb:
                continue
            where = f"gear.stages[{st.get('key')}] {s.get('slot')}"
            if (s.get("rarity") or "").lower() in FIXED:
                warnings.append(f"{where}: {s.get('rarity')} items roll fixed affixes; fallback_affixes are ignored")
                continue
            if len(fb) > COUNT:
                errors.append(f"{where}: {len(fb)} fallback_affixes (give the 5th and 6th stat only, {COUNT})")
            ps = pool_slot(cls, s)
            for a in fb:
                if ps and not any(same(a, t) for t in pool(cls, ps)):
                    errors.append(f"{where}: fallback '{a}' does not roll on a {cls} {ps} (data/gamedata/affixes.json)")
                if any(same(a, x) for x in s.get("affixes") or []):
                    errors.append(f"{where}: fallback '{a}' is already one of the slot's main affixes")
    return errors, warnings
