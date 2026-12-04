#!/usr/bin/env python3
"""Move every guide's aspects onto gear slots the game lets them be imprinted on.

For each gear list (gear.slots and every gear.stages[].slots) the aspects are re-matched to the
list's Legendary and Rare positions (skill/scripts/aspect_slots.py, game data `slots`): an aspect
that already sits on an allowed slot stays, the others swap with another aspect or take a Rare
slot (which then holds the displaced Rare). Only the aspect travels (item, rarity, power); the
slot keeps its base-item fields (affixes, temper, masterwork, fallback, sockets, greater affixes).
gear.aspects[].slot is then set to where gear.slots puts the aspect.

Aspects that fit no free slot are reported, not dropped: substitute them by hand.

    python tools/backfill_aspect_slots.py [--write] [guides/<class>/<slug>.json ...]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import aspect_slots  # noqa: E402

CARRIED = ("item", "rarity", "power")


def fix_list(slots, cls):
    """Re-place aspects in one slot list. Returns (moves, unplaced aspect names)."""
    asp = [i for i, s in enumerate(slots) if aspect_slots.aspect(s.get("item"))]
    rare = [i for i, s in enumerate(slots) if s.get("rarity") == "Rare"]
    if not asp:
        return [], []
    bad = [i for i in asp if aspect_slots.slot_problem(cls, slots[i]["item"], slots[i]["slot"])]
    if not bad:
        return [], []
    positions = asp + rare
    # Fewest moves: a min-cost assignment (cost 0 = stays, 1 = takes another aspect's slot, 1.5 = takes a
    # Rare's slot), solved exactly over subsets of positions (a gear list has at most ~12 slots).
    cost = []
    for i in asp:
        a = aspect_slots.aspect(slots[i]["item"])
        cost.append({p: (0 if p == i else 1.5 if p in rare else 1) for p in positions
                     if aspect_slots.fits(a, slots[p]["slot"], cls)})
    idx = {p: k for k, p in enumerate(positions)}
    best = {0: (0, ())}  # used-positions mask -> (cost, chosen positions)
    for c in cost:
        nxt = {}
        for mask, (tot, chosen) in best.items():
            for p, w in c.items():
                bit = 1 << idx[p]
                if mask & bit:
                    continue
                cand = (tot + w, chosen + (p,))
                if mask | bit not in nxt or cand[0] < nxt[mask | bit][0]:
                    nxt[mask | bit] = cand
        best = nxt
    if not best:
        # report the aspects that cannot be placed alongside the rest
        return [], [slots[i]["item"] for i, c in zip(asp, cost) if not c] or [slots[i]["item"] for i in bad]
    chosen = min(best.values())[1]
    owner = {p: i for i, p in zip(asp, chosen)}
    old = {p: {k: slots[p].get(k) for k in CARRIED} for p in positions}
    new_of = owner
    moves = []
    vacated = [p for p in positions if p not in new_of and p in asp]
    for p in positions:
        if p in new_of:
            src = old[new_of[p]]
            if slots[new_of[p]]["slot"] != slots[p]["slot"]:
                moves.append(f"{src['item']}: {slots[new_of[p]]['slot']} -> {slots[p]['slot']}")
        elif p in vacated:
            src = {"item": f"Rare {slots[p]['slot']}", "rarity": "Rare", "power": None}
        else:
            continue
        for k in CARRIED:
            if src.get(k) is None:
                slots[p].pop(k, None)
            else:
                slots[p][k] = src[k]
    return moves, []


def fix_guide(d):
    cls = (d.get("meta") or {}).get("class")
    g = d.get("gear") or {}
    report, unplaced = [], []
    lists = [("gear.slots", g.get("slots"))] + [(f"stage {st.get('key')}", st.get("slots")) for st in g.get("stages") or []]
    for where, slots in lists:
        if not slots:
            continue
        moves, un = fix_list(slots, cls)
        report += [f"{where}: {m}" for m in moves]
        unplaced += [f"{where}: {u}" for u in un]
    slot_of = {s["item"]: s["slot"] for s in g.get("slots") or [] if s.get("item")}
    for a in g.get("aspects") or []:
        if aspect_slots.slot_problem(cls, a.get("name"), a.get("slot")):
            new = slot_of.get(a["name"])
            if not new or aspect_slots.slot_problem(cls, a["name"], new):
                new = " / ".join(aspect_slots.aspect(a["name"])["slots"])
            report.append(f"gear.aspects: {a['name']}: {a['slot']} -> {new}")
            a["slot"] = new
    return report, unplaced


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("guides", nargs="*")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    paths = [Path(p) for p in a.guides] or sorted(p for p in (ROOT / "guides").glob("*/*.json"))
    for p in paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" not in d:
            continue
        report, unplaced = fix_guide(d)
        for r in report:
            print(f"{p.name}: {r}")
        for u in unplaced:
            print(f"{p.name}: NO VALID SLOT {u}")
        if report and a.write:
            p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
