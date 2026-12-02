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


def best_at(data, level, A, prefer=None, stickiness=1.1):
    """Best leveling build at `level`. `prefer` (the previous band's main skill) wins ties
    within `stickiness`, because a respec every band costs time and gold."""
    best = None
    for main in main_candidates(data, level):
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


def point_plan(bands, data, endgame=None, handoff_level=None):
    """One entry per skill point, with respecs. Each band wants its bar unlocked (generator and
    main first) and its main skill's modifiers. When a band starts, every point the new band
    does not want (the old main skill's modifiers, skills that left the bar) is refunded with a
    "Remove" entry at that level, and the refunded points pay for the new picks. With an
    endgame build, the hand-off at `handoff_level` is one more respec into that build."""
    stages = [(max(2, b["from"]), b["to"], b["build"]) for b in bands]
    if endgame is not None:
        lv = handoff_level or (bands[-1]["to"] if bands else 60)
        stages.append((lv, max(lv, int((data.get("max_level") or 70))), endgame))
    plan, owned, spent = [], {}, 0  # owned: (skill, mod) -> True, in pick order

    def want(b):
        keys = [(s["name"], None, s) for s in b.bar[:2]]
        keys += [(b.main["name"], m["name"], m) for m in b.mods]
        keys += [(s["name"], None, s) for s in b.bar[2:]]
        return keys

    for start, stop, b in stages:
        wanted = want(b)
        keep = {(k[0], k[1]) for k in wanted}
        if plan:
            drop = [k for k in owned if k not in keep]
            drop.sort(key=lambda k: k[1] is None)  # modifiers come off before their skill
            for sk, md in drop:
                if md is None and any(o[0] == sk and o[1] is not None and o in keep for o in owned):
                    continue
                del owned[(sk, md)]
                spent -= 1
                plan.append({"level": start, "skill": sk, "points": -1, "action": "remove",
                             "pick": f"Remove: Modifier: {md}" if md else "Remove: Skill",
                             "note": f"respec to {b.main['name']}"})
        level = start
        for sk, md, obj in wanted:
            if (sk, md) in owned:
                continue
            need = obj.get("level", 1) if md else obj.get("unlock_level", 1)
            level = max(level, need, spent + 2)  # one point per level from level 2
            if level > stop:
                break
            owned[(sk, md)] = True
            spent += 1
            plan.append({"level": level, "skill": sk, "points": 1,
                         "pick": f"Modifier: {md}" if md else "Unlock",
                         "note": "main skill" if sk == b.main["name"] else ""})
    plan.sort(key=lambda e: (e["level"], e.get("action") != "remove"))
    return plan


def plan(cls, A=None, endgame=None):
    A = A or assumptions()
    data = load_class(cls)
    bands, prev = [], None
    for lo, hi in A["leveling"]["bands"]:
        b = best_at(data, hi, A, prefer=prev.main["name"] if prev else None)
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
    return {"class": data["class"], "bands": bands, "endgame": endgame,
            "points": point_plan(bands, data, (endgame or {}).get("build"), A["leveling"].get("handoff_level"))}
