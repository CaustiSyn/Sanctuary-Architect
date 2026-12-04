"""Turn a searched build (and optionally a leveling plan) into a guide JSON skeleton in the
format of skill/references/build-schema.md, marked `meta.ai_crafted`.

Everything numeric is filled from the engine; prose fields get a factual first draft built
from the score breakdown. The sanctuary-architect skill (AI theorycraft mode) then has Claude
rewrite the prose, check the picks, and keep every caveat in `confidence_notes`.
"""
import datetime as dt
import json

from .gamedata import ROOT, assumptions, load_class
from .model import CONTENT, evaluate_all, grade
from .optimizer import OBJECTIVES, explain, stat_priority
from . import stages as gstages

# Engine stat buckets -> the affix name as it rolls on items (for Rare targets and loot filters).
ITEM_AFFIX = {"Critical Strike Chance": "Critical Strike Chance", "Critical Strike Damage": "Critical Strike Damage",
              "Vulnerable Damage": "Vulnerable Damage", "Attack Speed": "Attack Speed",
              "Cooldown Reduction": "Cooldown Reduction", "Resource Cost Reduction": "Resource Cost Reduction",
              "Maximum Life": "Maximum Life", "Damage Reduction": "Damage Reduction", "Movement Speed": "Movement Speed"}

ENGINE_VERSION = "1.0"
PURPOSE = {"speedfarming": "Speedfarming", "bossing": "Bossing", "pushing": "Endgame Push", "overall": "Overall"}
VECTOR_LABEL = {"speedfarming": "Speedfarming", "bossing": "Bossing", "pushing": "Pit push", "overall": "Overall"}
BAR_SLOTS = ["LMB", "RMB", "1", "2", "3", "4"]


def _season():
    p = ROOT / "data" / "season.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _pct(x):
    return f"{x * 100:+.0f}%"


def _tip(kind, text):
    return {"kind": kind, "text": (text or "").replace("\n", " ")[:400]}


def _bar(build):
    gens = [s for s in build.bar if s.get("basic") and s is not build.main]
    order = gens[:1] + [build.main] + [s for s in build.bar if s is not build.main and s not in gens[:1]]
    out = []
    for slot, s in zip(BAR_SLOTS, order):
        role = "Main damage" if s is build.main else ("Generator" if s.get("basic") else s.get("category") or "")
        out.append({"slot": slot, "name": s["name"], "note": role})
    return out


def _focus_from(card, objective):
    return objective if objective in OBJECTIVES else max(CONTENT, key=lambda k: card[k]["ratio"] or 0)


def build_guide(result, leveling=None, variants=(), objective=None, A=None):
    A = A or assumptions()
    b = result["build"]
    card = result["card"]
    objective = objective or result.get("objective") or "overall"
    season = _season()
    gains = explain(b, objective, A)
    gain_of = {(r["kind"], r["name"]): r["gain"] for r in gains}
    detail = card["detail"]
    cls = b.cls
    main = b.main["name"]
    stage_leveling = leveling is not None
    purpose = "Leveling" if stage_leveling else PURPOSE[objective]
    name = f"{main} {cls}" + (" Leveling" if stage_leveling else "")

    tiers = {}
    for k in OBJECTIVES:
        c = card[k]
        g = c["grade"] or grade(c["ratio"] or 0, A)
        vs = c.get("vs_meta")
        note = f"{c['ratio']:.0%} of the best build found" if c["ratio"] is not None else ""
        meta_skill = (result.get("meta_skill") or {}).get(k)
        reason = (f"Model score {c['ratio']:.2f}x the reference ({result['reference'].get(k, 'n/a')})."
                  + (f" Against the meta skill ({meta_skill}) optimised the same way: {vs:.2f}x." if vs else ""))
        if k in CONTENT:
            d = detail[k]
            reason += (f" Hits ~{d['targets']:.0f} enemies per cast, {d['casts_per_second']:.2f} casts/s, "
                       f"toughness index {d['ehp'] / 1000:.0f}k, mobility {d['mobility']:.2f}.")
        tiers[k] = {"grade": g, "note": note, "reason": reason}

    top = [r for r in gains if r["gain"].get(objective, 0) > 0][:6]
    key_items = []
    tok = {"aspect": "l", "unique": "u", "board": "g", "glyph": "g", "temper": "y", "mod": "s"}
    for r in top:
        t = tok.get(r["kind"], "y")
        if r["kind"] == "unique" and any(u.get("mythic") and u["name"] == r["name"] for u in b.uniques):
            t = "m"
        key_items.append(f"{{{t}:{r['name']}}}: {_pct(r['gain'][objective])} {VECTOR_LABEL[objective]} score")
    strengths = [f"{VECTOR_LABEL[k]}: {tiers[k]['grade']}" for k in OBJECTIVES if (card[k]["ratio"] or 0) >= 0.85]
    weak = min(CONTENT, key=lambda k: card[k]["ratio"] or 0)
    weaknesses = [f"Weakest at {VECTOR_LABEL[weak]} ({tiers[weak]['grade']}) in the model."]
    if (card["pushing"]["ratio"] or 1) < 0.7:
        weaknesses.append("Toughness is low for high Pit tiers; consider the defensive swaps in Variants.")
    bk = (detail[objective if objective in CONTENT else "pushing"].get("buckets") or {})

    summary = (
        f"**AI-crafted, off-meta.** This build was derived by the Sanctuary Architect theorycraft engine from "
        f"Diablo IV game data (patch {b.cls and result.get('patch') or season.get('patch', '')}), not copied from a meta guide. "
        f"The engine tried every damaging {cls} skill as the main skill and searched modifiers, aspects, uniques, "
        f"Paragon legendary nodes, glyphs and tempers for the best {VECTOR_LABEL[objective]} score.\n\n"
        f"{{s:{main}}} came out on top: its multiplier stack reaches about x{bk.get('multipliers', 1):.1f} "
        f"on top of {bk.get('additive', 0) * 100:.0f}% additive damage, with {bk.get('crit_chance', 0) * 100:.0f}% "
        f"Critical Strike Chance in the model.\n\n"
        "Numbers are model estimates on a typical endgame character (see Sources & Notes). Verify in game before "
        "investing in Masterworking."
    )

    aspects = []
    slot_of = {s["item"]: s["slot"] for s in gstages.gear_slots(b, A)}  # where each aspect may sit (game slot rules)
    for i, a in enumerate(b.aspects):
        g = gain_of.get(("aspect", a["name"]), {})
        aspects.append({"name": a["name"], "slot": slot_of.get(a["name"], "Any"),
                        "why": f"{a['text']} Model gain: {_pct(g.get(objective, 0))} {VECTOR_LABEL[objective]}."})
    uniques = []
    for u in b.uniques:
        g = gain_of.get(("unique", u["name"]), {})
        uniques.append({"name": u["name"], "slot": u["slot"], "priority": "Mythic" if u.get("mythic") else "BiS",
                        "why": f"{u['text']} Model gain: {_pct(g.get(objective, 0))} {VECTOR_LABEL[objective]}."})
    sp = stat_priority(b, A)
    sp.sort(key=lambda r: -r[1].get(objective, 0))
    stats = {
        "priority": [{"stat": n, "why": f"{_pct(g[objective])} {VECTOR_LABEL[objective]} score per typical roll in the model."}
                     for n, g in sp if g.get(objective, 0) > 0][:8],
    }
    data = load_class(cls)
    item_affixes = [ITEM_AFFIX[n] for n, g in sp if n in ITEM_AFFIX and g.get(objective, 0) > 0][:4] + ["Maximum Life"]
    item_affixes = list(dict.fromkeys(item_affixes))[:4]
    temper = gstages.temper_names(b.tempers, cls)
    gains_obj = {r["name"]: r["gain"].get(objective, 0) for r in gains}
    gear_stage_list, mid_build = gstages.make_endgame(b, data, objective, A, gains_obj, item_affixes, temper,
                                                      final_ratio=card["overall"]["ratio"])
    slots = gstages.gear_slots(b, A, item_affixes, temper)
    # Tempering and Masterworking come from the slots: the game's manual + affix per slot, Capstone target per slot.
    stats["tempering"] = gstages.tempering.stats_rows(slots, cls)
    stats["masterworking"] = gstages.tempering.masterworking_text(slots)
    boards = [{"order": 1, "board": "Starting Board", "glyph": b.glyphs[0]["name"] if b.glyphs else "", "glyph_level": str(A["paragon"]["glyph_level"]),
               "legendary_node": "—", "rotation": 0}]
    for i, n in enumerate(b.boards, start=2):
        boards.append({"order": i, "board": n["board"], "glyph": b.glyphs[i - 1]["name"] if len(b.glyphs) >= i else "",
                       "glyph_level": str(A["paragon"]["glyph_level"]), "legendary_node": n["name"],
                       "attach": {"to": i - 1, "dir": "N"}, "rotation": 0,
                       "note": n["text"][:160]})
    tooltips = {}
    for s in b.bar:
        tooltips[s["name"]] = _tip(f"Skill · {s.get('category') or ''}", s.get("text"))
    for m in b.mods:
        tooltips[m["name"]] = _tip(f"Modifier · {main}", m.get("text"))
    for a in b.aspects:
        tooltips[a["name"]] = _tip(f"Aspect · {a.get('type', '')}", a.get("text"))
    for u in b.uniques:
        tooltips[u["name"]] = _tip(("Mythic" if u.get("mythic") else "Unique") + f" · {u['slot']}", u.get("text"))
    for n in b.boards:
        tooltips[n["name"]] = _tip("Paragon legendary node", n.get("text"))
    for g in b.glyphs:
        tooltips[g["name"]] = _tip("Glyph", g.get("text"))

    rotation = []
    gens = [s for s in b.bar if s.get("basic") and s is not b.main]
    if gens:
        rotation.append({"action": f"Weave {{s:{gens[0]['name']}}} when low on resource",
                         "detail": "Keeps the main skill's cost covered; the model assumes ~70% uptime without resource help."})
    for s in b.bar:
        if s is b.main or s in gens[:1]:
            continue
        if "Mobility" in (s.get("tags") or []):
            rotation.append({"action": f"Use {{s:{s['name']}}} to reposition between packs", "detail": "Mobility skills raise the Speedfarming score."})
        elif s.get("category") == "Defensive":
            rotation.append({"action": f"Keep {{s:{s['name']}}} on cooldown", "detail": "Defensive uptime; several aspects key off Defensive Skills."})
    rotation.append({"action": f"Spam {{s:{main}}}", "detail": f"Main damage: {detail['pushing']['targets']:.0f} targets per cast in Pit packs."})

    vs_meta = [card[k].get("vs_meta") for k in OBJECTIVES if card[k].get("vs_meta")]
    notes = [
        "AI-crafted: picks and grades come from the Sanctuary Architect theorycraft engine "
        f"(engine {ENGINE_VERSION}, assumptions {A.get('version')}), not from a published guide.",
        "Grades compare this build with the best of every build the engine searched for this class and the class's meta guides in the app; they are relative, not in-game DPS.",
        "Conditional bonuses (while Healthy, against Elites, after casting...) use the uptimes in data/theorycraft/assumptions.json; real uptime depends on play.",
        "Values the game computes server-side (shown as # in tooltips, e.g. glyph powers and temper rolls) use typical defaults.",
        "The skill tree modifiers, seasonal powers and class mechanic choices beyond the main skill are not fully modelled; check them in game.",
        "Paragon routes are computed by tools/paragon_autopath.py, not a creator's exact path.",
    ]
    if vs_meta:
        notes.append(f"Against the meta main skill optimised by the same engine, this build scores "
                     f"{min(vs_meta):.2f}x to {max(vs_meta):.2f}x across the four vectors. "
                     + ("Large gaps usually mean the model over-credits stacked conditional multipliers or misses "
                        "what the meta skill gets from mechanics it cannot see. Treat it as a lead to test, not a "
                        "proven upgrade." if max(vs_meta) > 1.5 else "That is within the model's margin of error."))
    if result.get("novelty") is not None:
        notes.append(f"Novelty: {result['novelty']:.0%} of the main skill, aspects and uniques are not used by any meta guide for this class in the app.")

    guide = {
        "meta": {
            "class": cls,
            "build_name": name,
            "archetype": f"AI-crafted · {main}",
            "purpose": purpose,
            "season": f"Season {season.get('season_number', '')}: {season.get('season_name', '')}".strip(),
            "season_number": season.get("season_number"),
            "patch": season.get("patch", ""),
            "updated": dt.date.today().isoformat(),
            "difficulty": "Theorycraft",
            "budget": "Mythic: " + ", ".join(u["name"] for u in b.uniques if u.get("mythic")) if any(u.get("mythic") for u in b.uniques) else "No Mythics",
            "tagline": f"Engine-derived off-meta {main} {cls}: {tiers['overall']['grade']} overall, best at {VECTOR_LABEL[max(CONTENT, key=lambda k: card[k]['ratio'] or 0)]}.",
            "also_good_for": [PURPOSE[k] for k in CONTENT if (card[k]["ratio"] or 0) >= 0.85 and PURPOSE[k] != purpose],
            "ai_crafted": True,
            "theorycraft": {
                "engine": ENGINE_VERSION,
                "assumptions": A.get("version"),
                "gamedata_patch": result.get("patch"),
                "objective": objective,
                "scores": {k: {"ratio": round(card[k]["ratio"], 4) if card[k]["ratio"] is not None else None,
                               "vs_meta": round(card[k]["vs_meta"], 4) if card[k].get("vs_meta") else None,
                               "vs_meta_guide": round(card[k]["vs_meta_guide"], 4) if card[k].get("vs_meta_guide") else None,
                               "grade": tiers[k]["grade"]} for k in OBJECTIVES},
                "reference": result.get("reference"),
                "meta_reference": result.get("meta_reference"),
                "meta_skill": result.get("meta_skill"),
                "novelty": round(result["novelty"], 3) if result.get("novelty") is not None else None,
                "picks": b.summary(),
            },
        },
        "tiers": tiers,
        "overview": {
            "summary": summary,
            "core_mechanic": f"{{s:{main}}} with " + ", ".join(f"{{l:{a['name']}}}" for a in b.aspects[:2]) if b.aspects else f"{{s:{main}}}",
            "playstyle": "Draft from the engine: see Skills & Rotation.",
            "key_items": key_items,
            "strengths": strengths or ["Balanced across content in the model."],
            "weaknesses": weaknesses,
        },
        "skills": {
            "bar": _bar(b),
            "allocation": [{"order": 1, "skill": main, "points": "max", "modifiers": " / ".join(m["name"] for m in b.mods),
                            "note": "Modifiers chosen by the engine for this objective."}],
            "rotation": rotation,
        },
        "paragon": {
            "summary": "Legendary nodes and glyphs ranked by marginal score for this build.",
            "boards": boards,
            "glyph_priority": [f"{{g:{g['name']}}}" for g in b.glyphs],
        },
        "gear": {"slots": slots, "aspects": aspects, "uniques": uniques, "stages": gear_stage_list},
        "stats": stats,
        "seasonal": {
            "system_name": (season.get("mechanics") or ["Seasonal mechanic"])[0],
            "summary": "The engine does not score seasonal powers yet. Pick the ones that add a multiplier to "
                       f"{{s:{main}}} or its damage type, then re-check the grades in game.",
            "sections": [],
        },
        "variants": list(variants),
        "tooltips": tooltips,
        "sources": [
            {"title": "DiabloTools/d4data (Diablo IV game data)", "url": "https://github.com/DiabloTools/d4data",
             "accessed": dt.date.today().isoformat(), "note": "Skills, aspects, uniques, tempers, glyphs, Paragon nodes"},
            {"title": "Sanctuary Architect theorycraft engine", "url": "https://github.com/CaustiSyn/Sanctuary-Architect/tree/Sanctuary-Architect/tools/theorycraft",
             "accessed": dt.date.today().isoformat(), "note": "Damage model and build search"},
        ] + [{"title": s, "url": s, "accessed": season.get("verified", "")} for s in season.get("sources", [])[:2]],
        "confidence_notes": notes,
    }
    if stage_leveling:
        guide["progression"] = [{"stage": f"Level {band['from']}-{band['to']}", "level_range": f"{band['from']}-{band['to']}",
                                 "focus": f"{{s:{band['build'].main['name']}}}", "changes": band["changes"]}
                                for band in leveling["bands"]]
        guide["skills"]["level_plan"] = leveling["points"]
        last = leveling["bands"][-1]["build"]
        lev_stages = gstages.make_leveling(leveling["bands"], mid_build, A, item_affixes, temper,
                                           final_ratio=card["overall"]["ratio"])
        guide["gear"] = {
            "slots": lev_stages[1]["slots"],
            "aspects": [{"name": a["name"], "slot": {s["item"]: s["slot"] for s in lev_stages[1]["slots"]}.get(a["name"], "Any"),
                         "why": a["text"]} for a in last.aspects],
            "uniques": [{"name": u["name"], "slot": u["slot"], "priority": "Leveling", "why": u["text"]}
                        for u in last.uniques if not u.get("mythic")],
            "stages": [dict(st, slots=st["slots"]) if st["key"] != "legendary" else {k: v for k, v in st.items() if k != "slots"}
                       for st in lev_stages],
        }
        for it in last.aspects + last.uniques:
            guide["tooltips"].setdefault(it["name"], _tip("Aspect" if it in last.aspects else "Unique", it.get("text")))
        guide["meta"]["budget"] = "Leveling: no Mythics"
        guide["overview"]["key_items"] = [k for k in guide["overview"]["key_items"] if not k.startswith("{m:")]
        end = leveling.get("endgame")
        if end:
            eb = end["build"]
            guide["transition"] = {
                "to": {"build_name": f"{eb.main['name']} {cls}", "purpose": PURPOSE[end.get("objective", "overall")],
                       "guide": end.get("guide")},
                "when": "Level 60, once the endgame uniques in the hand-off build drop.",
                "summary": "The engine's best endgame build for this class; it shares as much of the leveling bar as it can.",
                "steps": [{"action": f"Respec to {{s:{eb.main['name']}}}", "detail": "Main skill of the endgame build."}],
                "keep": [a["name"] for a in eb.aspects if a["name"] in {x["name"] for x in leveling["bands"][-1]["build"].aspects}],
            }
            for a in eb.aspects:
                guide["tooltips"].setdefault(a["name"], _tip("Aspect", a.get("text")))
            guide["tooltips"].setdefault(eb.main["name"], _tip("Skill", eb.main.get("text")))
    # Gear-aware Overall tier: the weighted blend of the stage grades (skill/scripts/gear_stages.py).
    blended = gstages.gear_stages.blend(guide)
    if blended:
        guide["tiers"]["overall"]["reason"] += (f" Gear-aware Overall: {blended} from the stage grades "
                                                + ", ".join(f"{st['name']} {st['grade']}" for st in guide["gear"]["stages"]) + ".")
        guide["tiers"]["overall"]["grade"] = blended
        guide["meta"]["theorycraft"]["stage_grades"] = {st["key"]: st["grade"] for st in guide["gear"]["stages"]}
    # 5th/6th "if the roll is off" affixes per Rare/Legendary slot, from the game's affix pool.
    gstages.fallback_affixes.fill(guide)
    # Ranked stand-ins for every recommended rune (a no-op until the guide names runewords).
    gstages.runes.fill(guide)
    return guide
