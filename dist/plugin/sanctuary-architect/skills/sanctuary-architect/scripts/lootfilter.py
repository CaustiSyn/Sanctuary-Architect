#!/usr/bin/env python3
"""Diablo IV loot filters for a guide: build, encode and decode in-game import codes.

The in-game Loot Filter (Lord of Hatred) exports a filter as an import code: base64 of a
protobuf message. Layout, worked out from published codes (SlashingCreeps, d4guides/Chrix,
GameRant) and cross-checked against their rule descriptions:

    Filter      1: Rule (repeated)   2: name   3: 3   4: 2      (3/4: constants seen in exports)
    Rule        1: name   2: action (0 show, 2 recolor, 3 hide)   3: colour (fixed32 ARGB)
                4: Condition (repeated, all must match)   5: enabled (0/1)
    Condition   1: type, then per type:
                0 item power      4: min  5: max          (Ancestral = 900..900)
                1 rarity          4: bitmask (1 Common, 2 Magic, 4 Rare, 8 Legendary,
                                              16 Unique, 32 Mythic, 64 Set)
                3 codex upgrade   6: 1
                4 greater affix   2: affix IDs that must be Greater (fixed32, repeated; optional)
                                  4: at least N   6: 1
                7 optional affixes (same layout as 6)
                5 item type       2: item type IDs (fixed32, repeated; any of)
                6 affixes         2: affix IDs (fixed32, repeated)   4: at least N of them

A rule with no conditions matches everything (a final "hide everything else"). Rules are
checked top to bottom; the first match decides. Affix and item type IDs are game-data
snoIDs from skill/assets/lootfilter/ids.json (tools/lootfilter_from_d4data.py).

Usage:
    python lootfilter.py decode CODE           # print a code's rules
    python lootfilter.py guide guide.json      # print the Leveling and Endgame filters
"""
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IDS_PATH = ROOT / "assets" / "lootfilter" / "ids.json"

ACTIONS = {"show": 0, "recolor": 2, "hide": 3}
ACTION_NAMES = {v: k for k, v in ACTIONS.items()}
RARITY = {"Common": 1, "Magic": 2, "Rare": 4, "Legendary": 8, "Unique": 16, "Mythic": 32, "Set": 64}
DEFAULT_COLOR = 0xFFFF0000  # what the game writes for show/hide rules
ANCESTRAL_POWER = 900
ANCESTRAL_PROPERTY = 4  # Item Properties value for Ancestral (d4guides' Season 16 filters)
MAX_RULES = 24
COLORS = {"pink": "#ff00c8", "gold": "#ffc800", "cyan": "#00ffe6", "red": "#ff2828",
          "green": "#5ce822", "purple": "#b57bff", "orange": "#ff7a1a"}


# ---------- protobuf (just what the filter format uses) ----------
def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _key(field, wire):
    return _varint(field << 3 | wire)


def _v(field, n):
    return _key(field, 0) + _varint(n)


def _f32(field, n):
    return _key(field, 5) + int(n).to_bytes(4, "little")


def _bytes(field, b):
    return _key(field, 2) + _varint(len(b)) + b


def _read_varint(b, i):
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        s += 7
        if x < 0x80:
            return r, i


def _fields(b):
    i, out = 0, []
    while i < len(b):
        k, i = _read_varint(b, i)
        f, w = k >> 3, k & 7
        if w == 0:
            v, i = _read_varint(b, i)
        elif w == 5:
            v, i = int.from_bytes(b[i:i + 4], "little"), i + 4
        elif w == 2:
            n, i = _read_varint(b, i)
            v, i = b[i:i + n], i + n
        else:
            raise ValueError(f"unsupported wire type {w}")
        out.append((f, v))
    return out


# ---------- encode / decode ----------
def _argb(color):
    if isinstance(color, int):
        return color
    c = COLORS.get(color, color)
    return 0xFF000000 | int(c.lstrip("#"), 16)


def encode_condition(c):
    t = c["type"]
    if t == "item_power":  # the game omits a bound left at 0
        return _v(1, 0) + (_v(4, c["min"]) if c.get("min") else b"") + (_v(5, c["max"]) if c.get("max") else b"")
    if t == "rarity":
        mask = sum(RARITY[r] for r in c["rarities"])
        return _v(1, 1) + _v(4, mask)
    if t == "item_properties":
        return _v(1, 2) + _v(4, c["value"])
    if t == "codex_upgrade":
        return _v(1, 3) + _v(6, 1)
    if t == "greater_affixes":  # optional list: the Greater roll must be on one of these
        return _v(1, 4) + b"".join(_f32(2, i) for i in c.get("ids", [])) + _v(4, c["count"]) + _v(6, 1)
    if t == "item_types":
        return _v(1, 5) + b"".join(_f32(2, i) for i in c["ids"])
    if t == "affixes":
        return _v(1, 6) + b"".join(_f32(2, i) for i in c["ids"]) + _v(4, c["min"])
    raise ValueError(f"unknown condition type {t}")


def encode_rule(r):
    out = _bytes(1, r["name"].encode("utf-8")) if r.get("name") else b""
    out += _v(2, ACTIONS[r["action"]])
    out += _f32(3, _argb(r["color"]) if r["action"] == "recolor" else DEFAULT_COLOR)
    out += b"".join(_bytes(4, encode_condition(c)) for c in r.get("conditions", []))
    out += _v(5, 1 if r.get("enabled", True) else 0)
    return out


def encode(f):
    out = b"".join(_bytes(1, encode_rule(r)) for r in f["rules"])
    out += _bytes(2, f["name"].encode("utf-8")) + _v(3, f.get("_icon", 3)) + _v(4, f.get("_style", 2))
    return base64.b64encode(out).decode("ascii")


def decode(code):
    code = code.strip()
    raw = base64.b64decode(code + "=" * (-len(code) % 4))
    f = {"name": "", "rules": []}
    for fld, v in _fields(raw):
        if fld == 1:
            r = {"name": "", "action": "show", "color": DEFAULT_COLOR, "conditions": [], "enabled": False}
            for rf, rv in _fields(v):
                if rf == 1:
                    r["name"] = rv.decode("utf-8")
                elif rf == 2:
                    r["action"] = ACTION_NAMES.get(rv, rv)
                elif rf == 3:
                    r["color"] = rv
                elif rf == 4:
                    r["conditions"].append(_decode_condition(rv))
                elif rf == 5:
                    r["enabled"] = bool(rv)
            f["rules"].append(r)
        elif fld == 2:
            f["name"] = v.decode("utf-8")
        elif fld == 3:
            f["_icon"] = v
        elif fld == 4:
            f["_style"] = v
    return f


def _decode_condition(b):
    d = {}
    ids = []
    for f, v in _fields(b):
        if f == 2:
            ids.append(v)
        else:
            d[f] = v
    t = d.get(1, 0)
    if t == 0:
        return {"type": "item_power", "min": d.get(4, 0), "max": d.get(5, 0)}
    if t == 2:  # Item Properties (None / Ancestral / Horadric ...): value seen, meaning not mapped
        return {"type": "item_properties", "value": d.get(4, 0)}
    if t == 1:
        return {"type": "rarity", "rarities": [k for k, bit in RARITY.items() if d.get(4, 0) & bit]}
    if t == 3:
        return {"type": "codex_upgrade"}
    if t == 4:
        out = {"type": "greater_affixes", "count": d.get(4, 0)}
        if ids:
            out["ids"] = ids
        return out
    if t == 7:
        return {"type": "optional_affixes", "ids": ids, "min": d.get(4, 0)}
    if t == 5:
        return {"type": "item_types", "ids": ids}
    if t == 6:
        return {"type": "affixes", "ids": ids, "min": d.get(4, 0)}
    return {"type": f"unknown_{t}", "fields": d, "ids": ids}


# ---------- names ----------
_IDS = None


def ids():
    global _IDS
    if _IDS is None:
        _IDS = json.loads(IDS_PATH.read_text(encoding="utf-8"))
        idx = {}
        for name, e in _IDS["affixes"].items():
            idx[norm(name)] = name
        for name, alts in _IDS.get("aliases", {}).items():
            for a in alts:
                idx.setdefault(norm(a), name)
        _IDS["_index"] = idx
        _IDS["_affix_by_id"] = {i: n for n, e in _IDS["affixes"].items() for i in e["ids"]}
        _IDS["_type_by_id"] = {v: k for k, v in _IDS["item_types"].items()}
    return _IDS


def norm(s):
    s = re.sub(r"\{[a-z]:([^}]*)\}", r"\1", str(s)).lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = s.replace("&", "and").replace("+", " ").replace("%", " ")
    s = re.sub(r"\b(x|increased|bonus|maximum)\b", lambda m: "maximum" if m.group(1) == "maximum" else " ", s)
    s = re.sub(r"\branks? to\b|\bto\b(?= )", " ranks to ", s) if re.search(r"\branks?\b|^\s*to\b", s) else s
    s = re.sub(r"\bmultiplier\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def affix_name(text):
    """Readable affix text from a guide -> canonical name in ids.json, or None."""
    i = ids()["_index"]
    n = norm(text)
    if n in i:
        return i[n]
    n2 = re.sub(r"^ranks to ", "", n)
    for cand in (f"ranks to {n2}", n2, n.replace(" damage", "") + " damage"):
        if cand in i:
            return i[cand]
    return None


# ---------- slots ----------
CLASS_WEAPONS = {
    "Rogue": {"melee": ["Dagger", "Sword"], "ranged": ["Bow", "Crossbow"]},
    "Barbarian": {"melee": ["Axe", "Mace", "Sword", "Two-Handed Axe", "Two-Handed Mace", "Two-Handed Sword", "Polearm"]},
    "Druid": {"melee": ["Axe", "Mace", "Two-Handed Axe", "Two-Handed Mace", "Dagger", "Sword"], "offhand": ["Totem"]},
    "Necromancer": {"melee": ["Sword", "Dagger", "Axe", "Mace", "Wand", "Scythe", "Two-Handed Sword", "Two-Handed Axe", "Two-Handed Mace", "Two-Handed Scythe"], "offhand": ["Focus", "Shield"]},
    "Sorcerer": {"melee": ["Wand", "Dagger", "Sword", "Mace"], "offhand": ["Focus"]},
    "Spiritborn": {"melee": ["Quarterstaff", "Glaive", "Polearm"]},
    "Paladin": {"melee": ["Sword", "Mace", "Axe", "Flail", "Two-Handed Sword", "Two-Handed Mace", "Two-Handed Axe"], "offhand": ["Shield"]},
    "Warlock": {"melee": ["Sword", "Dagger", "Wand", "Mace", "Scythe"], "offhand": ["Focus"]},
}
ARMOR = [("helm", "Helm"), ("head", "Helm"), ("chest", "Chest Armor"), ("glove", "Gloves"),
         ("pant", "Pants"), ("leg", "Pants"), ("boot", "Boots"), ("amulet", "Amulet"), ("ring", "Ring")]
WEAPON_WORDS = ["two-handed sword", "two-handed axe", "two-handed mace", "two-handed scythe", "quarterstaff",
                "crossbow", "dagger", "sword", "axe", "mace", "wand", "focus", "shield", "totem", "scythe",
                "polearm", "glaive", "flail", "bow"]


def slot_types(slot, item, cls):
    s = f"{slot} {item}".lower()
    for word, t in ARMOR:
        if word in slot.lower():
            return [t]
    found = [w for w in WEAPON_WORDS if re.search(r"\b" + re.escape(w) + r"\b", s)]
    if found:
        t = found[0]
        return ["Two-Handed " + t.split()[-1].title() if t.startswith("two-handed") else t.title()]
    w = CLASS_WEAPONS.get(cls, {})
    sl = slot.lower()
    if "ranged" in sl or "bow" in sl:
        return w.get("ranged", [])
    if "off" in sl and w.get("offhand") and cls != "Rogue":
        return w["offhand"]
    if any(k in sl for k in ("weapon", "hand", "melee", "dual", "main", "off")):
        return w.get("melee", [])
    return []


# ---------- building filters from a guide ----------
def _split(names):
    """Guides sometimes list several stats on one line: "Maximum Life / Armor"."""
    for n in names:
        for part in re.split(r"\s*/\s*|\s*,\s*", re.sub(r"\{[a-z]:([^}]*)\}", r"\1", str(n))):
            if part.strip():
                yield part.strip()


def _and_split(n):
    """'Armor and Resistance to All Elements' -> both, but only when every part is an affix."""
    if affix_name(n) or " and " not in n:
        return [n]
    parts = [p.strip() for p in n.split(" and ")]
    return parts if all(affix_name(p) for p in parts) else [n]


def _resolve(names, unresolved):
    out, seen = [], set()
    for n in (p for whole in _split(names) for p in _and_split(whole)):
        a = affix_name(n)
        if not a:
            unresolved.add(re.sub(r"\{[a-z]:([^}]*)\}", r"\1", str(n)))
        elif a not in seen:
            seen.add(a)
            out.append(a)
    return out


def _affix_cond(names, minimum):
    I = ids()["affixes"]
    return {"type": "affixes", "ids": [i for n in names for i in I[n]["ids"]], "min": minimum, "_names": names}


def _ga_cond(names):
    I = ids()["affixes"]
    return {"type": "greater_affixes", "count": 1, "ids": [i for n in names for i in I[n]["ids"]], "_names": names}


def _type_cond(types):
    T = ids()["item_types"]
    return {"type": "item_types", "ids": [T[t] for t in types if t in T], "_names": [t for t in types if t in T]}


def _short(s, n=24):
    """Trim at a word boundary; no ellipsis character in names that go into the game."""
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0] if " " in s[:n] else s[:n]
    return cut.rstrip(" /-(")


def _stat_names(d):
    return [p.get("stat", "") for p in (d.get("stats") or {}).get("priority", [])]


# Stats nearly every drop rolls: on their own they say little about the build.
GENERIC_STATS = {"Maximum Life", "Armor", "Resistance to All Elements", "Movement Speed",
                 "Strength", "Dexterity", "Intelligence", "Willpower"} | {
                 f"{e} Resistance" for e in ("Cold", "Fire", "Lightning", "Physical", "Poison", "Shadow")}


def build_stat_cond(names, strict=False):
    """Affix condition for a build's stat priorities that does not light up every drop.

    Leans on the build-defining stats (damage multipliers, skill ranks, resource) and falls
    back to requiring more matches when the list is mostly generic defence or main stat.
    strict (endgame) asks for one more match than leveling. None if nothing usable."""
    specific = [n for n in names if n not in GENERIC_STATS]
    if len(specific) >= 2:
        pool, need = specific[:6], 2
    elif len(names) >= 3:
        pool, need = names[:6], 3
    else:
        return None
    if strict:
        need = min(need + 1, len(pool))
    return _affix_cond(pool, need) if need >= 2 else None


def endgame_filter(d, label):
    cls = d["meta"]["class"]
    unresolved = set()
    by_type, ga_by_type = {}, {}
    for s in (d.get("gear") or {}).get("slots", []):
        types = slot_types(s.get("slot", ""), s.get("item", ""), cls)
        ga = _resolve(s.get("greater_affixes", []), unresolved)
        if types and ga and s.get("rarity") in ("Legendary", "Unique", "Mythic", None, ""):
            g = ga_by_type.setdefault(tuple(types), {"slots": [], "affixes": [], "rarities": []})
            g["slots"].append(s.get("slot", ""))
            g["affixes"] += [a for a in ga if a not in g["affixes"]]
            r = s.get("rarity") or "Legendary"
            if r not in g["rarities"]:
                g["rarities"].append(r)
        aff = _resolve(s.get("affixes", []), unresolved)
        if not types or not aff or s.get("rarity") in ("Unique", "Mythic"):
            continue
        key = tuple(types)
        e = by_type.setdefault(key, {"slots": [], "affixes": []})
        e["slots"].append(s.get("slot", ""))
        e["affixes"] += [a for a in aff if a not in e["affixes"]]
    rules = [{"name": "Mythic", "action": "recolor", "color": "pink", "conditions": [{"type": "rarity", "rarities": ["Mythic"]}]}]
    # Greater Affix targets from the guide, highest priority: "has a Greater Affix" plus "rolls a
    # target stat". The Greater check also takes its own affix list (exact match), but no tool or
    # published filter uses it and the game has not been seen to accept it, so it is not used.
    for types, g in ga_by_type.items():
        slots = list(dict.fromkeys(g["slots"]))
        slot_label = "Rings" if len(slots) > 1 and all(s.lower().startswith("ring") for s in slots) else " / ".join(slots)
        rules.append({"name": _short(slot_label + " GA target"), "action": "recolor", "color": "orange",
                      "conditions": [_type_cond(list(types)), {"type": "rarity", "rarities": sorted(g["rarities"], key=RARITY.get)},
                                     {"type": "greater_affixes", "count": 1}, _affix_cond(g["affixes"][:6], 1)],
                      "_ga": True})
    ga_rules = len(rules) - 1
    for types, e in by_type.items():
        need = min(3, len(e["affixes"]))
        if need < 2:
            continue
        rules.append({"name": _short(" / ".join(dict.fromkeys(e["slots"])) + " stats"), "action": "recolor", "color": "gold",
                      "conditions": [_type_cond(list(types)), {"type": "rarity", "rarities": ["Legendary"]},
                                     _affix_cond(e["affixes"][:6], need)]})
    gear_rules = len(rules) - 1 - ga_rules
    if not gear_rules:
        # No per-slot affixes in the guide (AI-theorycraft guides list items only): fall back
        # to one rule from the stat priorities so the filter never hides every Legendary.
        cond = build_stat_cond(_resolve(_stat_names(d), unresolved), strict=True)
        if cond:
            rules.append({"name": "Build stats", "action": "recolor", "color": "gold",
                          "conditions": [{"type": "rarity", "rarities": ["Legendary"]}, cond]})
            gear_rules = 1
    rules += [
        {"name": "2+ Greater Affixes", "action": "recolor", "color": "cyan", "conditions": [{"type": "greater_affixes", "count": 2}]},
        {"name": "Codex upgrade", "action": "recolor", "color": "red", "conditions": [{"type": "codex_upgrade"}]},
        {"name": "Uniques", "action": "show", "conditions": [{"type": "rarity", "rarities": ["Unique"]}]},
        {"name": "Charms and Seals", "action": "show", "conditions": [
            _type_cond(["Charm", "Horadric Seal"]), {"type": "rarity", "rarities": ["Legendary", "Unique", "Mythic", "Set"]}]},
        {"name": "Ancestral (optional)", "action": "show", "enabled": False,
         "conditions": [{"type": "item_properties", "value": ANCESTRAL_PROPERTY}]},
    ]
    if gear_rules:
        # Only hide the rest when something above picks out the build's gear.
        rules.append({"name": "Hide everything else", "action": "hide", "conditions": []})
    while len(rules) > MAX_RULES and any(r.get("_ga") for r in rules):
        # Over the limit: drop the lowest GA-target rules first, never the show/hide rules.
        rules.remove([r for r in rules if r.get("_ga")][-1])
    return _finish(d['meta']['build_name'], label, rules[:MAX_RULES], unresolved)


def leveling_filter(d, label):
    unresolved = set()
    cond = build_stat_cond(_resolve(_stat_names(d), unresolved))
    rules = [
        {"name": "Mythic", "action": "recolor", "color": "pink", "conditions": [{"type": "rarity", "rarities": ["Mythic"]}]},
        {"name": "Uniques", "action": "recolor", "color": "purple", "conditions": [{"type": "rarity", "rarities": ["Unique"]}]},
        {"name": "Codex upgrade", "action": "recolor", "color": "red", "conditions": [{"type": "codex_upgrade"}]},
    ]
    if cond:
        rules.append({"name": "Build stats", "action": "recolor", "color": "gold",
                      "conditions": [{"type": "rarity", "rarities": ["Rare", "Legendary"]}, cond]})
    rules += [
        {"name": "Greater Affix", "action": "recolor", "color": "cyan", "conditions": [{"type": "greater_affixes", "count": 1}]},
        {"name": "Charms and Seals", "action": "show", "conditions": [_type_cond(["Charm", "Horadric Seal"])]},
        {"name": "Legendary", "action": "show", "conditions": [{"type": "rarity", "rarities": ["Legendary"]}]},
        {"name": "Rare", "action": "show", "conditions": [{"type": "rarity", "rarities": ["Rare"]}]},
        {"name": "Hide Common and Magic", "action": "hide", "conditions": [{"type": "rarity", "rarities": ["Common", "Magic"]}]},
    ]
    name = re.sub(r"\s*\bLeveling\b.*$", "", d['meta']['build_name']) or d['meta']['build_name']
    return _finish(_short(name, 26) + " Leveling", label, rules, unresolved)


def _finish(name, label, rules, unresolved):
    f = {"name": _short(name, 34), "rules": rules}
    return {"label": label, "name": f["name"], "code": encode(f), "rules": [describe(r) for r in rules],
            "unmatched": sorted(unresolved)}


def describe(r):
    """A rule as readable text for the guide page."""
    I = ids()
    bits = []
    for c in r.get("conditions", []):
        t = c["type"]
        if t == "rarity":
            bits.append("Rarity: " + " or ".join(c["rarities"]))
        elif t == "item_types":
            bits.append("Item type: " + ", ".join(c.get("_names") or [I["_type_by_id"].get(i, str(i)) for i in c["ids"]]))
        elif t == "affixes":
            names = c.get("_names") or list(dict.fromkeys(I["_affix_by_id"].get(i, str(i)) for i in c["ids"]))
            bits.append(f"At least {c['min']} of: " + ", ".join(names))
        elif t == "greater_affixes" and c.get("ids"):
            names = c.get("_names") or list(dict.fromkeys(I["_affix_by_id"].get(i, str(i)) for i in c["ids"]))
            bits.append(f"Greater Affix on at least {c['count']} of: " + ", ".join(names))
        elif t == "greater_affixes":
            bits.append(f"At least {c['count']} Greater Affix" + ("es" if c["count"] > 1 else ""))
        elif t == "optional_affixes":
            names = list(dict.fromkeys(I["_affix_by_id"].get(i, str(i)) for i in c["ids"]))
            bits.append(f"Optional, at least {c['min']} of: " + ", ".join(names))
        elif t == "codex_upgrade":
            bits.append("Codex upgrade")
        elif t == "item_power":
            if c["min"] == c["max"] == ANCESTRAL_POWER:
                bits.append("Ancestral")
            elif not c["min"]:
                bits.append(f"Item power up to {c['max']}")
            elif not c["max"]:
                bits.append(f"Item power {c['min']}+")
            else:
                bits.append(f"Item power {c['min']}-{c['max']}")
        elif t == "item_properties":
            bits.append("Ancestral" if c["value"] == ANCESTRAL_PROPERTY else f"Item properties (code {c['value']})")
    color = r.get("color")
    if isinstance(color, int):
        color = "#%06x" % (color & 0xFFFFFF)
    return {"name": r.get("name", ""), "action": r["action"], "enabled": r.get("enabled", True),
            "color": (COLORS.get(color, color) if r["action"] == "recolor" else None),
            "when": " · ".join(bits) or "Everything"}


def for_guide(d, guides=None):
    """[Leveling filter, Endgame filter] for a guide. `guides` maps id -> data so a Leveling
    guide's endgame filter can come from the build it hands off to."""
    lf = d.get("loot_filters") or {}
    if lf.get("enabled") is False:
        return []
    target = d
    to = ((d.get("transition") or {}).get("to") or {}).get("guide")
    if str(d["meta"].get("purpose", "")).lower().startswith("level") and guides and to in guides:
        target = guides[to]
    out = [leveling_filter(d, "Leveling (1-70)")]
    eg = endgame_filter(target, "Endgame (Torment)")
    if target is not d:
        eg["from_guide"] = to
        eg["from_build"] = target["meta"]["build_name"]
    out.append(eg)
    return out


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("decode", "guide"):
        print(__doc__)
        return 2
    if sys.argv[1] == "decode":
        f = decode(sys.argv[2])
        print(f"Filter: {f['name']}")
        for i, r in enumerate(f["rules"], 1):
            dsc = describe(r)
            print(f"{i:2}. [{'on ' if dsc['enabled'] else 'off'}] {dsc['action']:<7} {dsc['name'] or '(unnamed)'}: {dsc['when']}")
        return 0
    d = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    guides = {f"{p.parent.name}/{p.stem}": json.loads(p.read_text(encoding="utf-8"))
              for p in (ROOT.parent / "guides").glob("*/*.json")}
    for f in for_guide(d, guides):
        print(f"== {f['label']}: {f['name']}\n{f['code']}")
        for r in f["rules"]:
            print(f"   [{'on ' if r['enabled'] else 'off'}] {r['action']:<7} {r['name']}: {r['when']}")
        if f["unmatched"]:
            print("   not in the filter (no matching drop affix):", "; ".join(f["unmatched"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
