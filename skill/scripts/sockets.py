"""Socket rules per gear slot: how many sockets an item can hold and what goes in them.

Socket counts (the Jeweler's "add socket" cap, unchanged since Loot Reborn and still current in
Season 16): Helm 2, Chest 2, Pants 2, two-handed weapon 2 (incl. Bow / Crossbow / Staff),
one-handed weapon 1, off-hand (Focus / Totem / Shield / off-hand Dagger) 1, Amulet 1, Ring 1.
Gloves and Boots cannot be socketed. The game data we parse (ItemType) does not carry the cap,
so it lives here; refresh it if a season changes it.

A guide slot's `socket` field is free text, e.g. "Grand Emerald", "2x Grand Emerald",
"Runes: Igni + Vex", "Zan + Que (midgame)", "Ruby / Runes: Cir + Xal" (alternatives split on " / ").
`parse()` turns it into one fill per socket; a single gem fills every socket of the item.
render_build.py rejects a guide that sockets Gloves/Boots or asks for more sockets than the item
has, and `annotate()` hands the template `_sockets` ({max, fills, alt, note}) for every slot.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

import equip_rules
import tempering

ICONS = Path(__file__).resolve().parents[1] / "assets" / "icons"
MAX = {"Helm": 2, "Chest": 2, "Pants": 2, "Gloves": 0, "Boots": 0, "Amulet": 1, "Ring": 1, "Offhand": 1}
TWO_HANDED_WORDS = re.compile(r"two[- ]?hand|\b2h\b|\bbow\b|crossbow|\bstaff\b|quarterstaff|polearm|glaive|\branged\b", re.I)
TWO_HANDED_TYPES = re.compile(r"2H|Staff|Bow|Polearm|Glaive|Quarterstaff")
# stages whose gear is too early to plan sockets for (Leveling guides' first rares, the empty legendary stage)
SKIP_STAGES = {"legendary"}


@lru_cache(maxsize=1)
def rune_names():
    try:
        return set(json.loads((ICONS / "icons.json").read_text(encoding="utf-8")).get("runes", {}))
    except (OSError, ValueError):
        return set()


def _plain(text):
    return re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(text or "")).strip()


def max_sockets(label, cls=None, item=None):
    """How many sockets the item in this guide slot can have (None = not a gear slot, e.g. talisman)."""
    t = tempering.slot_type(label, cls)
    if t is None:
        return None
    if t != "Weapon":
        return MAX[t]
    if TWO_HANDED_WORDS.search(label or ""):
        return 2
    u = equip_rules.tables()[0].get(re.sub(r"[^a-z0-9]", "", (item or "").lower()))
    if u and u.get("item_type") and TWO_HANDED_TYPES.search(u["item_type"]):
        return 2
    return 1


GEM_WORDS = re.compile(r"emerald|ruby|sapphire|topaz|amethyst|diamond|skull|splinter|gem|stone", re.I)


def is_rune(name):
    """Runes are one short word (Igni, Vex, Ohm); gems and splinters are not."""
    return name in rune_names() or bool(re.fullmatch(r"[A-Z][a-z]{1,4}", name) and not GEM_WORDS.search(name))


def _fills(alt):
    """One option ('2x Grand Emerald', 'Runes: Igni + Vex', 'Zan + Que') -> list of {name, kind}."""
    runes = bool(re.match(r"^\s*runes?\s*:|.*\brunes?$", alt, re.I))
    alt = re.sub(r"^\s*runes?\s*:\s*", "", alt, flags=re.I).strip()
    alt = re.sub(r"\s+runes?$", "", alt, flags=re.I).strip()
    out = []
    for part in re.split(r"\s*\+\s*|\s*,\s*|\s+and\s+", alt):
        if not part:
            continue
        m = re.match(r"^(\d+)\s*[x×]\s*(.+)$", part, re.I) or re.match(r"^(.+?)\s*[x×]\s*(\d+)$", part, re.I)
        n, name = (1, part) if not m else ((int(m.group(1)), m.group(2)) if m.group(1).isdigit() else (int(m.group(2)), m.group(1)))
        kind = "rune" if runes or is_rune(name.strip()) else "gem"
        out += [{"name": name.strip(), "kind": kind}] * n
    return out


def parse(text):
    """Socket text -> {"options": [[fills]...], "note": str}; options are the " / " alternatives."""
    t = _plain(text)
    if not t:
        return {"options": [], "note": ""}
    notes = re.findall(r"\(([^()]*)\)", t)
    t = re.sub(r"\s*\([^()]*\)", "", t).strip()
    opts = [f for f in (_fills(a) for a in re.split(r"\s+/\s+", t)) if f]
    return {"options": opts, "note": "; ".join(n.strip() for n in notes if n.strip())}


def plan(slot, cls=None):
    """{max, fills, alt, note} for a guide slot: fills has one entry per socket ({} = open socket)."""
    n = max_sockets(slot.get("slot"), cls, slot.get("item"))
    if not n:
        return {"max": n or 0, "fills": [], "alt": [], "note": ""}
    p = parse(slot.get("socket"))
    opts = p["options"]
    first = list(opts[0]) if opts else []
    if len(first) == 1 and first[0]["kind"] == "gem":
        first = first * n  # one gem named: it goes in every socket
    fills = (first + [{}] * n)[:n]
    alt = [" + ".join(f["name"] for f in o) for o in opts[1:]]
    return {"max": n, "fills": fills, "alt": alt, "note": p["note"]}


def slot_problem(slot, cls=None):
    text = _plain(slot.get("socket"))
    if not text:
        return None
    n = max_sockets(slot.get("slot"), cls, slot.get("item"))
    if n is None:
        return None
    if n == 0:
        return f"{slot.get('slot')} cannot have sockets (only Helm, Chest, Pants, weapons, off-hands and jewelry can), but socket is '{text}'"
    for o in parse(text)["options"]:
        if len(o) > n:
            return f"{slot.get('slot')} ({slot.get('item') or 'item'}) holds at most {n} socket(s), but '{text}' needs {len(o)}"
    return None


def problems(d, stages):
    """Errors for every slot list (gear.slots and each resolved stage)."""
    cls = (d.get("meta") or {}).get("class")
    errors, seen = [], set()
    lists = [("gear.slots", (d.get("gear") or {}).get("slots") or [])] + \
            [(f"gear.stages[{st.get('key')}]", st.get("slots") or []) for st in stages]
    for where, slots in lists:
        for s in slots:
            e = slot_problem(s, cls)
            if e and e not in seen:
                seen.add(e)
                errors.append(f"{where}: {e}")
    return errors


def annotate(d, stages):
    """Add `_sockets` to each slot of each stage (empty for stages too early to plan sockets)."""
    cls = (d.get("meta") or {}).get("class")
    leveling = str((d.get("meta") or {}).get("purpose", "")).lower().startswith("level")
    for st in stages:
        skip = st.get("key") in SKIP_STAGES or (leveling and st.get("key") == "starter")
        out = []
        for s in st.get("slots") or []:
            s = dict(s)
            p = plan(s, cls)
            if p["max"] and (not skip or _plain(s.get("socket"))):
                s["_sockets"] = p
            out.append(s)
        st["slots"] = out
    return stages
