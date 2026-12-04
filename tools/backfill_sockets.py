#!/usr/bin/env python3
"""Fill each gear slot's `socket` from the guide's own gem plan (stats.gems) where it is empty.

stats.gems rows name a slot group ("Weapons", "Armor", "Jewelry", "Helm / weapons / Ring 1") and
a gem. Every socketable slot (skill/scripts/sockets.py) in gear.slots and in the gear stages that
plan sockets gets that gem, unless it already names a socket. Gloves and Boots never get one.
A guide without stats.gems is left alone: its socketable slots show as open sockets.

    python tools/backfill_sockets.py [--write] [guides/<class>/<slug>.json ...]
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import sockets  # noqa: E402
import tempering  # noqa: E402

GROUPS = [
    (r"weapons?|main[- ]?hand|off[- ]?hand|ranged|dual", {"Weapon", "Offhand"}),
    (r"armou?r", {"Helm", "Chest", "Pants"}),
    (r"jewel(le)?ry", {"Ring", "Amulet"}),
]


def _n(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def gem_for(slot, gems, cls):
    """The stats.gems gem for a guide slot: an exact slot name first, then its group."""
    label, t = slot.get("slot"), tempering.slot_type(slot.get("slot"), cls)
    best = None
    for g in gems:
        for tok in re.split(r"\s*[/,&]\s*", str(g.get("slot") or "")):
            if _n(tok) and _n(tok) == _n(label):
                return g.get("gem")
            hit = any(re.fullmatch(p, tok.strip().lower()) and t in grp for p, grp in GROUPS)
            if not hit and tempering.slot_type(tok, cls) == t and not re.search(r"\d", tok) and t != "Weapon":
                hit = True  # "Helm", "Ring", "Amulet", "Chest"
            if hit and best is None:
                best = g.get("gem")
    return best


def fill(d):
    cls = (d.get("meta") or {}).get("class")
    gems = [g for g in (d.get("stats") or {}).get("gems") or [] if g.get("gem")]
    if not gems:
        return 0
    leveling = str((d.get("meta") or {}).get("purpose", "")).lower().startswith("level")
    lists = [(d.get("gear") or {}).get("slots") or []]
    for st in (d.get("gear") or {}).get("stages") or []:
        if st.get("key") in sockets.SKIP_STAGES or (leveling and st.get("key") == "starter"):
            continue
        lists.append(st.get("slots") or [])
    n = 0
    for slots in lists:
        for s in slots:
            if str(s.get("socket") or "").strip() or not sockets.max_sockets(s.get("slot"), cls, s.get("item")):
                continue
            g = gem_for(s, gems, cls)
            if g:
                s["socket"] = g
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    files = [Path(f) for f in a.files] or sorted((ROOT / "guides").glob("*/*.json"))
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" not in d:
            continue
        n = fill(d)
        if n:
            print(f"{p.relative_to(ROOT) if p.is_absolute() else p}: {n} socket(s) filled")
            if a.write:
                p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
