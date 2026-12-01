"""Add gear stages to AI-crafted guides made before staged gear existed (one-off backfill).

    python tools/backfill_gear_stages.py guides/rogue/dance-of-knives-rogue-overall.json [...]

Rebuilds the guide's own build (its skill bar, Aspects and Uniques) in the theorycraft engine,
derives Starter / Mid Game / Endgame Final (or Starter / Legendary / Transition for leveling)
the same way `python -m tools.theorycraft guide` now does, grades every stage and sets the
gear-aware Overall tier. Leveling guides also lose any Mythic from their gear (endgame-only).
Prose outside `gear` is left alone. Meta guides are staged by hand, then graded with
`python -m tools.theorycraft stages <guide> --write`.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from theorycraft import stages as gstages  # noqa: E402
from theorycraft.gamedata import assumptions, by_name, load_class  # noqa: E402
from theorycraft.guide import ITEM_AFFIX, _tip  # noqa: E402
from theorycraft.leveling import plan  # noqa: E402
from theorycraft.optimizer import build_from_guide, explain, stat_priority  # noqa: E402


def own_build(g, data):
    b, _ = build_from_guide(g, data)
    gear = g.get("gear") or {}
    asp = [by_name(data["aspects"], a["name"]) for a in gear.get("aspects", [])]
    uni = [by_name(data["uniques"], u["name"]) for u in gear.get("uniques", []) if u.get("priority") != "Alt"]
    return b.copy(aspects=[a for a in asp if a], uniques=[u for u in uni if u])


def backfill(path):
    p = Path(path)
    g = json.loads(p.read_text(encoding="utf-8"))
    A = assumptions()
    tc = g["meta"]["theorycraft"]
    objective = tc.get("objective", "overall")
    ratio = tc["scores"]["overall"]["ratio"]
    data = load_class(g["meta"]["class"])
    b = own_build(g, data)
    sp = sorted(stat_priority(b, A), key=lambda r: -r[1].get(objective, 0))
    affixes = list(dict.fromkeys([ITEM_AFFIX[n] for n, x in sp if n in ITEM_AFFIX and x.get(objective, 0) > 0][:4]
                                 + ["Maximum Life"]))[:4]
    temper = gstages.temper_names(b.tempers)
    gains = {r["name"]: r["gain"].get(objective, 0) for r in explain(b, objective, A)}
    stage_list, mid = gstages.make_endgame(b, data, objective, A, gains, affixes, temper, final_ratio=ratio)
    full = gstages.gear_slots(b, A, affixes, temper)
    if str(g["meta"]["purpose"]).lower().startswith("level"):
        bands = plan(g["meta"]["class"], A)["bands"]
        stage_list = gstages.make_leveling(bands, mid, A, affixes, temper, final_ratio=ratio)
        last = bands[-1]["build"]
        g["gear"]["slots"] = stage_list[1].pop("slots")
        g["gear"]["aspects"] = [{"name": a["name"], "slot": "Any", "why": a["text"]} for a in last.aspects]
        g["gear"]["uniques"] = [{"name": u["name"], "slot": u["slot"], "priority": "Leveling", "why": u["text"]}
                                for u in last.uniques if not u.get("mythic")]
        for it in last.aspects + last.uniques + mid.aspects + mid.uniques:
            g.setdefault("tooltips", {}).setdefault(it["name"], _tip("Aspect" if it in last.aspects + mid.aspects else "Unique", it.get("text")))
        g["meta"]["budget"] = "Leveling: no Mythics"
        g["overview"]["key_items"] = [k for k in g["overview"].get("key_items", []) if not k.startswith("{m:")]
    else:
        # keep the guide's own slot list (and its hand edits) as the final stage; give it affixes
        for s in g["gear"]["slots"]:
            s.setdefault("affixes", affixes)
        # farm order against the guide's own final slots, not the engine's re-derivation
        stage_list[2]["acquire"] = gstages.acquire_order(g["gear"]["slots"], stage_list[1]["slots"], gains)
        del full
    g["gear"]["stages"] = stage_list
    for st in stage_list:
        for s in st.get("slots", []):
            for name in (s["item"],):
                for pool, kind in ((data["aspects"], "Aspect"), (data["uniques"], "Unique")):
                    it = by_name(pool, name)
                    if it:
                        g.setdefault("tooltips", {}).setdefault(it["name"], _tip(kind, it.get("text")))
    blended = gstages.gear_stages.blend(g)
    old = g["tiers"]["overall"]["grade"]
    g["tiers"]["overall"]["grade"] = blended
    g["tiers"]["overall"]["reason"] = g["tiers"]["overall"].get("reason", "").split(" Gear-aware Overall:")[0] + (
        f" Gear-aware Overall: {blended} from the stage grades "
        + ", ".join(f"{st['name']} {st['grade']}" for st in stage_list) + f" (full gear: {old}).")
    tc["stage_grades"] = {st["key"]: st["grade"] for st in stage_list}
    p.write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{p}: " + ", ".join(f"{st['key']} {st['grade']} ({st['power']})" for st in stage_list) + f"; Overall {old} -> {blended}")


if __name__ == "__main__":
    for a in sys.argv[1:]:
        backfill(a)
