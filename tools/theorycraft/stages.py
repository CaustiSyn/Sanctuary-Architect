"""Gear stages for the engine: build the Starter / Mid Game / Endgame Final (or leveling
Starter / Legendary / Transition) gear of a build, and grade every stage.

How a stage is graded
---------------------
1. Score the build with only that stage's Aspects and Uniques (Rares add nothing in the model)
   and divide by the score with the guide's full gear (its last stage): that is the stage's
   *power* (0..1).
2. Compare it with the power a typical build has at that stage (`stages.typical_power` in
   data/theorycraft/assumptions.json, calibrated on the guides in the repo). A build that is as
   strong as usual at Starter keeps its grade (never more than its full-gear grade); one that is nothing without its Uniques or Mythic
   loses grades there.
3. stage ratio = final ratio x power / typical power, mapped to a grade with the usual table.

The gear-aware Overall tier is then the weighted blend of the stage grades
(skill/scripts/gear_stages.py), which the renderer enforces for every guide.
"""
import sys
from pathlib import Path

from .gamedata import ROOT, assumptions, by_name, load_class
from .model import evaluate_all, grade
from .optimizer import build_from_guide, gear_search

sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import gear_stages  # noqa: E402

GRADES = gear_stages.GRADES


def grade_ratio(g, A=None):
    """A ratio in the middle of grade g's band (S+ uses its threshold + 10%)."""
    A = A or assumptions()
    t = A["grades"]
    i = GRADES.index(g)
    lo = t[g]
    hi = t[GRADES[i - 1]] if i > 0 else lo * 1.2
    return (lo + hi) / 2


def items_of(slots, data):
    """Aspects and Uniques (incl. Mythics) named in stage slots, matched to game data."""
    aspects, uniques, unmatched = [], [], []
    for s in slots:
        r = gear_stages.rarity(s.get("rarity"))
        if r in ("Unique", "Mythic"):
            it = by_name(data["uniques"], s.get("item", ""))
            (uniques.append(it) if it and it not in uniques else unmatched.append(s.get("item")))
        elif r == "Legendary":
            name = s.get("aspect") or s.get("item", "")
            it = by_name(data["aspects"], name.replace("(Horadric)", "").strip())
            (aspects.append(it) if it and it not in aspects else unmatched.append(name))
    return aspects, uniques, [u for u in unmatched if u]


def stage_powers(guide, data=None, A=None):
    """key -> power (stage score / last stage score, overall vector) for a guide with gear.stages."""
    A = A or assumptions()
    data = data or load_class(guide["meta"]["class"])
    base, _ = build_from_guide(guide, data)
    if not base:
        return {}
    stages = gear_stages.resolved(guide)
    scores = {}
    for st in stages:
        asp, uni, _ = items_of(st["slots"], data)
        b = base.copy(aspects=asp, uniques=uni)
        scores[st["key"]] = evaluate_all(b, A)["overall"]["score"]
    top = scores.get(stages[-1]["key"]) or 1
    return {k: min(1.0, v / top) for k, v in scores.items()}


def stage_grades(final_grade, powers, kind, A=None, final_ratio=None):
    """key -> grade from the final grade (or engine ratio) and the stage powers."""
    A = A or assumptions()
    typical = A["stages"]["typical_power"][kind]
    r = final_ratio if final_ratio is not None else grade_ratio(final_grade, A)
    out = {}
    for k, p in powers.items():
        out[k] = grade(r * min(1.0, p / typical[k]), A)  # never above the full-gear grade
    return out


TEMPER_NAME = {"damage": "Offensive: Damage", "vulnerable_damage": "Offensive: Vulnerable Damage",
               "crit_chance": "Offensive: Critical Strike Chance", "crit_damage": "Offensive: Critical Strike Damage",
               "attack_speed": "Offensive: Attack Speed", "lucky_hit": "Utility: Lucky Hit Chance",
               "cooldown": "Utility: Cooldown Reduction", "resource_gen": "Resource: Resource Generation",
               "projectiles": "Weapon: Extra Projectiles", "duration": "Utility: Duration"}


def temper_names(tempers):
    """Engine temper picks -> readable 'Family: stat' names for offensive slots."""
    out = [TEMPER_NAME[t["kind"]] + (f" ({t['scope']})" if t.get("scope") and not t.get("generic") else "")
           for t in tempers if t.get("kind") in TEMPER_NAME]
    return list(dict.fromkeys(out))[:2]


def slot_temper(slot, offensive):
    """Armour gets Life, boots Movement Speed, everything else the build's offensive tempers."""
    s = slot.lower()
    if any(k in s for k in ("helm", "chest", "pants")):
        return ["Defensive: Maximum Life"]
    if "boots" in s:
        return ["Mobility: Movement Speed"]
    return list(offensive)


def _slot(slot, item, rarity, power="", affixes=(), temper=(), aspect=None):
    s = {"slot": slot, "item": item, "rarity": rarity}
    if aspect:
        s["aspect"] = aspect
    if power:
        s["power"] = power[:200]
    if affixes:
        s["affixes"] = list(affixes)
    t = slot_temper(slot, temper)
    if t:
        s["temper"] = t
    return s


def gear_slots(build, A, affixes=(), temper=()):
    """Paper-doll slots for a build: its Uniques, then its Aspects on Legendaries, then Rares."""
    slots = []
    for u in build.uniques:
        slots.append(_slot(u["slot"], u["name"], "Mythic" if u.get("mythic") else "Unique", u.get("text", ""), affixes, temper))
    free = list(A["gear"]["class_slots"].get(build.cls, A["gear"]["slots"]))
    for u in build.uniques:
        s = u.get("slot")
        if s in free:
            free.remove(s)
        elif s == "Weapon (2H)" and "Weapon" in free:
            free.remove("Weapon")
    for s, a in zip(list(free), build.aspects):
        slots.append(_slot(s, a["name"], "Legendary", a.get("text", ""), affixes, temper))
        free.remove(s)
    for s in free:
        slots.append(_slot(s, f"Rare {s}", "Rare", "", affixes, temper))
    return slots


def acquire_order(final, mid, gains):
    """Farm order for the final stage: what Mid Game lacks, biggest gain first, Mythic last."""
    have = {s["item"] for s in mid}
    rows = []
    for s in final:
        if s["item"] in have or s["rarity"] == "Rare":
            continue
        g = gains.get(s["item"], 0)
        rows.append((s["rarity"] == "Mythic", -g, s))
    rows.sort(key=lambda r: (r[0], r[1]))
    out = []
    for myth, _, s in rows:
        how = ("Mythic: Torment drops (higher Torment, Lair and Greater Lair bosses raise the odds), or craft it with "
               "2 Resplendent Sparks at the Blacksmith (Sparks come from Season Rank and high-Torment bosses)."
               if myth else "Target-farm in Torment: Lair bosses for Uniques, Helltide / Tree of Whispers caches for "
               "Legendaries with this Aspect.")
        out.append({"item": s["item"], "how": how})
    out.append({"item": "Greater Affixes and Masterworking", "how": "Re-roll for Greater Affixes on the Stat Priority "
                "stats, then Masterwork the top stat on each piece."})
    return out


def make_endgame(build, data, objective, A, gains, affixes=(), temper=(), final_ratio=None, grade_fn=None):
    """(stages, mid build) for an endgame build found by the search."""
    myth = any(u.get("mythic") for u in build.uniques)
    base = build.copy(aspects=[], uniques=[])
    mid = gear_search(base, data, objective, A, beam=3, mythics=False) if myth else build
    starter = gear_search(base, data, objective, A, beam=3, mythics=False, max_items=A["stages"]["starter_items"])
    final_slots = gear_slots(build, A, affixes, temper)
    mid_slots = gear_slots(mid, A, affixes, temper)
    starter_slots = gear_slots(starter, A, affixes, temper)
    top = evaluate_all(build, A)["overall"]["score"] or 1
    powers = {"starter": evaluate_all(starter, A)["overall"]["score"] / top,
              "mid": evaluate_all(mid, A)["overall"]["score"] / top, "final": 1.0}
    grades = stage_grades(None, powers, "endgame", A, final_ratio=final_ratio)
    stages = [
        {"key": "starter", "name": "Starter", "grade": grades["starter"], "power": round(min(1.0, powers["starter"]), 3),
         "when": "Level 70, Torment I-IV: the minimum that makes the build work.",
         "summary": "The Uniques and Aspects the build cannot run without; every other slot is a Rare with the "
                    "Stat Priority affixes until a Legendary drops.",
         "slots": starter_slots},
        {"key": "mid", "name": "Mid Game", "grade": grades["mid"], "power": round(min(1.0, powers["mid"]), 3),
         "when": "Torment V-VIII, early Pit: every recommended Aspect and Unique, no Mythic.",
         "summary": "The full build without a Mythic." if myth else "The full build; it has no Mythic, so Endgame "
                    "Final only adds Greater Affixes and Masterworking.",
         "slots": mid_slots},
        {"key": "final", "name": "Endgame Final", "grade": grades["final"], "power": 1.0,
         "when": "Torment IX+, high Pit tiers, Uber bosses.",
         "summary": "Final gear with the Mythic, Greater Affixes and Masterworking." if myth else
                    "Final gear: same items, Greater Affixes and Masterworking.",
         "acquire": acquire_order(final_slots, mid_slots, gains)},
    ]
    return stages, mid


def make_leveling(bands, end_mid, A, affixes=(), temper=(), final_ratio=None, data=None):
    """Stages for a leveling plan: Rares, then the last band's Legendaries, then the endgame Mid build."""
    last = bands[-1]["build"]
    slots_l = [s for s in gear_slots(last, A, affixes, temper) if s["rarity"] != "Mythic"]
    slots_t = [s for s in gear_slots(end_mid, A, affixes, temper) if s["rarity"] != "Mythic"] if end_mid else slots_l
    starter = [_slot(s, f"Rare {s}", "Rare", "", affixes, temper)
               for s in A["gear"]["class_slots"].get(last.cls, A["gear"]["slots"])]
    # score every stage on the same (endgame) character so only the gear differs
    ref = (end_mid or last).copy(stage="endgame", level=60)
    top = evaluate_all(ref, A)["overall"]["score"] or 1
    lev = last.copy(stage="endgame", level=60)
    powers = {"starter": evaluate_all(lev.copy(aspects=[], uniques=[]), A)["overall"]["score"] / top,
              "legendary": evaluate_all(lev, A)["overall"]["score"] / top, "transition": 1.0}
    grades = stage_grades(None, {k: min(1.0, v) for k, v in powers.items()}, "leveling", A, final_ratio=final_ratio)
    return [
        {"key": "starter", "name": "Starter", "grade": grades["starter"], "power": round(min(1.0, powers["starter"]), 3),
         "when": f"Level 1-{bands[1]['to'] if len(bands) > 1 else 20}: whatever Rares drop.",
         "summary": "Yellow (Rare) gear only: pick pieces with the affixes below and temper them. No Aspects yet; "
                    "since Lord of Hatred they only come on Legendary drops.",
         "slots": starter},
        {"key": "legendary", "name": "Legendary", "grade": grades["legendary"], "power": round(min(1.0, powers["legendary"]), 3),
         "when": f"Level {bands[2]['from'] if len(bands) > 2 else 30}-60: equip Legendaries as their Aspects drop.",
         "summary": "Legendary items carrying these Aspects, plus the Uniques that drop while leveling. No Mythics.",
         "slots": slots_l},
        {"key": "transition", "name": "Transition", "grade": grades["transition"], "power": 1.0,
         "when": "Level 60-70, Torment I: bridge into the endgame build.",
         "summary": "The endgame build's Mid Game gear (no Mythic): swap pieces in as they drop, then follow the "
                    "endgame guide's Endgame Final tab for the Mythic.",
         "slots": slots_t},
    ]
