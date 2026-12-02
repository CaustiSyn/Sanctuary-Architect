"""Leveling path: the best build at each level band, with what changes between bands and a
point-by-point skill plan, ending in a hand-off to an endgame build.

Each band is searched with the leveling character profile (low stats, few aspects, no
Paragon), with only the skills and modifiers unlocked by that level, an aspect budget that
grows as Legendaries drop, uniques only from the level set in assumptions.json, and never a
Mythic Unique (those are endgame-only).
Leveling is scored for speedfarming (clear speed with mobility) because that is what
levels a character fastest.
"""
from .gamedata import assumptions, load_class
from .model import Build
from .optimizer import choose_bar, choose_mods, gear_search, main_candidates, objective_score

OBJECTIVE = "speedfarming"


def aspect_budget(level, A):
    table = sorted((int(k), v) for k, v in A["leveling"]["aspects_by_level"].items())
    n = 0
    for lv, v in table:
        if level >= lv:
            n = v
    return n


def best_at(data, level, A, prefer=None, stickiness=1.1, only=None):
    """Best leveling build at `level`. `prefer` (the previous band's main skill) wins ties
    within `stickiness`, because a respec every band costs time and gold."""
    best = None
    for main in main_candidates(data, level):
        if only and main["name"] != only:
            continue
        b = Build(cls=data["class"], main=main, stage="leveling", level=level)
        b.mods = choose_mods(b, OBJECTIVE, A)
        b.bar = choose_bar(b, data)
        b = gear_search(b, data, OBJECTIVE, A, beam=3, max_items=aspect_budget(level, A),
                        uniques=level >= A["leveling"]["uniques_from_level"],
                        mythics=False)  # Mythic Uniques are endgame-only
        s = objective_score(b, OBJECTIVE, A)
        if prefer and main["name"] == prefer:
            s *= stickiness
        if best is None or s > best[0]:
            best = (s, b)
    return best[1]


def skill_points(level):
    return max(0, level - 1)


def point_plan(bands, data):
    """One entry per skill point: unlock generator and main first, then the main skill's
    modifiers as their level allows, then the rest of the bar."""
    plan, owned = [], set()
    for band in bands:
        b = band["build"]
        queue = []
        for s in b.bar[:2] + b.bar[2:]:
            queue.append(("unlock", s, None))
        for m in b.mods:
            queue.append(("mod", b.main, m))
        for kind, s, m in queue:
            key = (s["name"], m["name"] if m else None)
            if key in owned:
                continue
            need = (m or {}).get("level", s.get("unlock_level", 1)) if m else s.get("unlock_level", 1)
            lvl = max(need, (plan[-1]["level"] + 1) if plan else 2)
            if lvl > band["to"]:
                break
            owned.add(key)
            plan.append({"level": lvl, "skill": s["name"], "points": 1,
                         "pick": f"Modifier: {m['name']}" if m else "Unlock",
                         "note": "main skill" if s is b.main else ""})
    return plan


def plan(cls, A=None, endgame=None, main=None):
    """`main` locks every band to one main skill (no respecs) when it is unlocked."""
    A = A or assumptions()
    data = load_class(cls)
    bands, prev = [], None
    for lo, hi in A["leveling"]["bands"]:
        unlocked = main and any(m["name"] == main for m in main_candidates(data, hi))
        b = best_at(data, hi, A, prefer=prev.main["name"] if prev else None, only=main if unlocked else None)
        changes = []
        if prev is None or prev.main["name"] != b.main["name"]:
            changes.append(f"Main skill: {b.main['name']}" + (f" (respec from {prev.main['name']})" if prev else ""))
        if prev:
            for a in b.aspects:
                if a["name"] not in {x["name"] for x in prev.aspects}:
                    changes.append(f"Add {a['name']}")
            for u in b.uniques:
                if u["name"] not in {x["name"] for x in prev.uniques}:
                    changes.append(f"Equip {u['name']}")
            new_bar = [s["name"] for s in b.bar if s["name"] not in {x["name"] for x in prev.bar}]
            if new_bar:
                changes.append("Bar: add " + ", ".join(new_bar))
        else:
            changes.append("Bar: " + ", ".join(s["name"] for s in b.bar))
        bands.append({"from": lo, "to": hi, "build": b, "changes": changes})
        prev = b
    return {"class": data["class"], "bands": bands, "points": point_plan(bands, data), "endgame": endgame}
