"""Build search: pick the main skill, its modifiers, the bar, aspects, uniques, Paragon
legendary nodes, glyphs and tempers that maximise a content score.

Search strategy (fast enough for every class in a few seconds):
  1. every damaging skill is tried as the main skill;
  2. its modifiers are chosen group by group (variant A/B/C, upgrade 1|2, upgrade 3|4);
  3. gear is a beam search over aspects and uniques with slot limits (one unique per slot,
     at most one Mythic, aspects fill whatever is left);
  4. Paragon legendary nodes, glyphs and tempers are added greedily;
  5. gear and Paragon are re-optimised once more against each other (coordinate ascent).
Skills that an effect needs on the bar (e.g. "casting Teleport grants...") are slotted when
the bar has room.
"""
import json
import math
from pathlib import Path

from .gamedata import ROOT, assumptions, by_name, load_class, norm
import sys as _sys

_sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import aspect_slots  # noqa: E402  (which gear slots each aspect can be imprinted on)

from .model import CONTENT, Build, effect_applies, evaluate, evaluate_all, grade, skill_tags, temper_applies

OBJECTIVES = CONTENT + ("overall",)
BAR_SIZE = 6


def objective_score(build, objective, A):
    if objective == "overall":
        return evaluate_all(build, A)["overall"]["score"]
    return evaluate(build, objective, A)["score"]


def main_candidates(data, level=60):
    out = []
    for s in data["skills"]:
        if not s.get("coeff") or s["coeff"] <= 0 or s["coeff"] > 20:
            continue
        if s.get("category") in ("Imbuement", "Aura", "Ultimate") or s.get("unlock_level", 1) > level:
            continue
        out.append(s)
    return out


def choose_mods(build, objective, A):
    mods = [m for m in build.main.get("mods", []) if m.get("level", 1) <= build.level]
    chosen = []
    for group in ("variant", "upgrade_1_2", "upgrade_3_4", "other"):
        opts = [m for m in mods if m.get("group", "other") == group]
        if not opts:
            continue
        if group == "other":
            chosen += opts
            continue
        best = max(opts, key=lambda m: objective_score(build.copy(mods=chosen + [m]), objective, A))
        chosen.append(best)
    return chosen


def choose_bar(build, data, required=()):
    """Main skill, a generator for spenders, a mobility skill, any skill the gear needs,
    then defensive skills."""
    bar = [build.main]
    names = {build.main["name"]}
    skills = [s for s in data["skills"] if s.get("unlock_level", 1) <= build.level]

    def add(s):
        if s and s["name"] not in names and len(bar) < BAR_SIZE:
            if s.get("exclusive_group", -1) != -1 and any(b.get("exclusive_group") == s["exclusive_group"] for b in bar):
                return
            bar.append(s)
            names.add(s["name"])

    for r in required:
        add(next((s for s in skills if s["name"] == r), None))
    if (build.main.get("cost") or 0) > 0 and not build.main.get("basic"):
        gens = [s for s in skills if s.get("basic") and s.get("coeff")]
        same = [g for g in gens if set(g.get("tags") or []) & set(build.main.get("tags") or [])]
        add(max(same or gens, key=lambda s: s["coeff"], default=None))
    mob = [s for s in skills if "Mobility" in (s.get("tags") or [])]
    add(mob[0] if mob else None)
    for s in skills:
        if s.get("category") == "Defensive":
            add(s)
    for s in skills:
        if s.get("category") == "Ultimate":
            add(s)
    return bar


def relevant(items, build):
    """Items with at least one effect that can apply to this main skill (or needs a skill we could slot)."""
    tags = skill_tags(build.main)
    out = []
    for it in items:
        need = set()
        good = False
        for e in it.get("effects", []):
            ok, missing = effect_applies(e, build, tags)
            if ok:
                good = True
            elif missing:
                need |= missing
                good = True
        if good:
            out.append((it, need))
    return out


def gear_search(build, data, objective, A, beam=5, exclude=(), max_items=None, uniques=True, mythics=True):
    slots = list(A["gear"]["class_slots"].get(build.cls, A["gear"]["slots"]))
    ex = {norm(x) for x in exclude}
    cands = [(it, need, "aspect") for it, need in relevant(data["aspects"], build) if norm(it["name"]) not in ex]
    if uniques:
        cands += [(it, need, "unique") for it, need in relevant(data["uniques"], build)
                  if norm(it["name"]) not in ex and (mythics or not it.get("mythic"))]

    def slots_left(b):
        """Free gear slots after the uniques, or None if the uniques do not fit or the aspects
        cannot all sit on slots they may be imprinted on (game data `slots`)."""
        free = free_after_uniques(b)
        if free is None:
            return None
        if len(b.aspects) > len(free) or aspect_slots.assign(b.aspects, free, b.cls) is None:
            return None
        return len(free) - len(b.aspects)

    def free_after_uniques(b):
        free = list(slots)
        for u in b.uniques:
            s = u.get("slot")
            if s == "Weapon (2H)":
                if "Weapon (2H)" in free:
                    free.remove("Weapon (2H)")
                elif "Weapon" in free and "Offhand" in free:
                    free.remove("Weapon")
                    free.remove("Offhand")
                else:
                    return None
            elif s in free:
                free.remove(s)
            else:
                return None
        return free

    def with_item(b, it, need, kind):
        bar_names = b.bar_names()
        req = [n for n in need if n not in bar_names]
        if req and len(b.bar) + len(req) > BAR_SIZE:
            return None
        if kind == "aspect":
            if any(a["name"] == it["name"] for a in b.aspects):
                return None
            nb = b.copy(aspects=b.aspects + [it])
        else:
            if any(u["name"] == it["name"] for u in b.uniques):
                return None
            if it.get("mythic") and sum(1 for u in b.uniques if u.get("mythic")) >= A["gear"]["max_mythics"]:
                return None
            nb = b.copy(uniques=b.uniques + [it])
        if req:
            nb.bar = choose_bar(nb, data, required=sorted(set(req) | (bar_names - {b.main["name"]})))
        if slots_left(nb) is None or slots_left(nb) < 0:
            return None
        return nb

    frontier = [(objective_score(build, objective, A), build)]
    best = frontier[0]
    max_items = len(slots) if max_items is None else min(max_items, len(slots))
    for _ in range(max_items):
        nxt = []
        for sc, b in frontier:
            for it, need, kind in cands:
                nb = with_item(b, it, need, kind)
                if nb is None:
                    continue
                s = objective_score(nb, objective, A)
                if s > sc * 1.0005:
                    nxt.append((s, nb))
        if not nxt:
            break
        nxt.sort(key=lambda x: -x[0])
        seen, frontier = set(), []
        for s, b in nxt:
            key = tuple(sorted([a["name"] for a in b.aspects] + [u["name"] for u in b.uniques]))
            if key in seen:
                continue
            seen.add(key)
            frontier.append((s, b))
            if len(frontier) >= beam:
                break
        if frontier[0][0] > best[0]:
            best = frontier[0]
    return best[1]


def greedy(build, field_name, pool, limit, objective, A):
    if field_name == "tempers":
        pool = [t for t in pool if temper_applies(t, build.main) and t["kind"] != "other"]
    elif field_name in ("boards", "glyphs"):
        pool = [it for it, _ in relevant(pool, build)]
    chosen = list(getattr(build, field_name))  # keep what is already there (e.g. a guide's own picks)
    for _ in range(max(0, limit - len(chosen))):
        base = objective_score(build.copy(**{field_name: chosen}), objective, A)
        best, best_s = None, base
        for it in pool:
            if it in chosen:
                continue
            s = objective_score(build.copy(**{field_name: chosen + [it]}), objective, A)
            if s > best_s * 1.0005:
                best, best_s = it, s
        if best is None:
            break
        chosen.append(best)
    return build.copy(**{field_name: chosen})


def optimise_main(data, main, objective, A, stage="endgame", level=60, beam=5, exclude=()):
    b = Build(cls=data["class"], main=main, stage=stage, level=level)
    b.mods = choose_mods(b, objective, A)
    b.bar = choose_bar(b, data)
    if stage == "endgame":
        b = greedy(b, "tempers", data["tempers"], A["temper"]["picks"], objective, A)
        b = greedy(b, "boards", data["legendary_nodes"], A["paragon"]["boards"] - 1, objective, A)
        b = greedy(b, "glyphs", data["glyphs"], A["paragon"]["glyphs"], objective, A)
    b = gear_search(b, data, objective, A, beam=beam, exclude=exclude)
    if stage == "endgame":  # second pass now that gear is known
        b = greedy(b.copy(boards=[]), "boards", data["legendary_nodes"], A["paragon"]["boards"] - 1, objective, A)
        b = greedy(b.copy(glyphs=[]), "glyphs", data["glyphs"], A["paragon"]["glyphs"], objective, A)
        b = greedy(b.copy(tempers=[]), "tempers", data["tempers"], A["temper"]["picks"], objective, A)
    b.mods = choose_mods(b, objective, A)
    return b


def score_card(build, reference=None, A=None):
    """Scores for all four vectors, plus grades against a reference score card."""
    A = A or assumptions()
    res = evaluate_all(build, A, detail=True)
    card = {}
    for k in OBJECTIVES:
        s = res[k]["score"]
        ratio = (s / reference[k]) if reference and reference.get(k) else None
        card[k] = {"score": s, "ratio": ratio, "grade": grade(ratio, A) if ratio is not None else None}
    card["detail"] = {c: {kk: v for kk, v in res[c].items() if kk != "score"} for c in CONTENT}
    return card


# ---------------------------------------------------------------------------
# Meta reference: the class's existing (non-AI) guides in the repo
# ---------------------------------------------------------------------------
def build_from_guide(guide, data):
    """Map a guide's skill bar, aspects and uniques onto game data. Returns (Build, unmatched names)."""
    sk = guide.get("skills") or {}
    gear = guide.get("gear") or {}
    bar = [by_name(data["skills"], b.get("name", "")) for b in sk.get("bar", [])]
    unmatched = [b.get("name") for b, s in zip(sk.get("bar", []), bar) if not s]
    bar = [s for s in bar if s]
    dmg = [s for s in bar if s.get("coeff") and not s.get("basic")] or [s for s in bar if s.get("coeff")]
    if not dmg:
        return None, unmatched
    title = norm((guide.get("meta") or {}).get("build_name", ""))
    named = [s for s in dmg if norm(s["name"]) in title]
    main = max(named or dmg, key=lambda s: (len(s["name"]), s["coeff"] * (0.5 if s.get("cooldown") else 1.0)) if named
               else s["coeff"] * (0.5 if s.get("cooldown") else 1.0))
    aspects, uniques = [], []
    for a in gear.get("aspects", []):
        it = by_name(data["aspects"], a.get("name", ""))
        (aspects.append(it) if it else unmatched.append(a.get("name")))
    for u in gear.get("uniques", []):
        it = by_name(data["uniques"], u.get("name", ""))
        (uniques.append(it) if it else unmatched.append(u.get("name")))
    boards = []
    for p in (guide.get("paragon") or {}).get("boards", []):
        n = by_name(data["legendary_nodes"], p.get("board", "")) or by_name(data["legendary_nodes"], p.get("legendary_node", ""))
        if n:
            boards.append(n)
    glyphs = []
    for p in (guide.get("paragon") or {}).get("boards", []):
        g = by_name(data["glyphs"], p.get("glyph", "") or "")
        if g:
            glyphs.append(g)
    b = Build(cls=data["class"], main=main, bar=bar, aspects=aspects, uniques=uniques, boards=boards[:4], glyphs=glyphs[:5])
    A = assumptions()
    # Guides rarely list every modifier, temper or slot: complete them the same way the search
    # would, keeping every pick the guide does name, so the comparison is like for like.
    b.mods = choose_mods(b, "overall", A)
    b = greedy(b, "tempers", data["tempers"], A["temper"]["picks"], "overall", A)
    b = greedy(b, "boards", data["legendary_nodes"], A["paragon"]["boards"] - 1, "overall", A)
    b = greedy(b, "glyphs", data["glyphs"], A["paragon"]["glyphs"], "overall", A)
    b = gear_search(b, data, "overall", A)
    return b, unmatched


def meta_guides(cls, repo=ROOT):
    out = []
    for p in sorted((Path(repo) / "guides").glob("*/*.json")):
        try:
            g = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        m = g.get("meta") or {}
        if norm(m.get("class", "")) != norm(cls) or m.get("ai_crafted") or m.get("demo"):
            continue
        if (m.get("purpose") or "").lower().startswith("level"):
            continue
        out.append((f"{p.parent.name}/{p.stem}", g))
    return out


def reference_scores(cls, data=None, A=None, repo=ROOT):
    """Best score per vector among the class's meta guides, with where it came from."""
    A = A or assumptions()
    data = data or load_class(cls)
    ref, src = {}, {}
    for gid, g in meta_guides(cls, repo):
        b, _ = build_from_guide(g, data)
        if not b:
            continue
        res = evaluate_all(b, A)
        for k in OBJECTIVES:
            if res[k]["score"] > ref.get(k, 0):
                ref[k], src[k] = res[k]["score"], gid
    return ref, src


# ---------------------------------------------------------------------------
# Top-level search
# ---------------------------------------------------------------------------
def search(cls, objective="overall", top=5, stage="endgame", level=60, exclude_mains=(), only_mains=(),
           exclude_items=(), beam=5, A=None, repo=ROOT):
    A = A or assumptions()
    data = load_class(cls)
    ex = {norm(x) for x in exclude_mains}
    only = {norm(x) for x in only_mains}
    results = []
    for main in main_candidates(data, level):
        if norm(main["name"]) in ex or (only and norm(main["name"]) not in only):
            continue
        b = optimise_main(data, main, objective, A, stage, level, beam, exclude_items)
        results.append((objective_score(b, objective, A), b))
    results.sort(key=lambda x: -x[0])
    # Grades: against the best of (the class's meta guides in the repo, every searched build),
    # per vector. The top build for a vector therefore earns S or S+ only by matching or beating
    # everything else.
    meta_ref, meta_src = reference_scores(cls, data, A, repo) if stage == "endgame" else ({}, {})
    ref, ref_src = dict(meta_ref), dict(meta_src)
    for _, b in results:
        r = evaluate_all(b, A)
        for k in OBJECTIVES:
            if r[k]["score"] > ref.get(k, 0) * 1.0:
                ref[k], ref_src[k] = r[k]["score"], f"searched: {b.main['name']}"
    # "vs_meta": like for like inside the model. The meta guides' main skills are optimised by
    # the same search, and each build is compared with the best of those. (A guide scored as
    # written is kept as "vs_meta_guide", but guides list fewer bonuses than the search finds,
    # so that ratio overstates the gap.)
    meta_opt = {}
    if stage == "endgame":
        mains = set()
        for _, g in meta_guides(cls, repo):
            mb, _ = build_from_guide(g, data)
            if mb:
                mains.add(mb.main["name"])
        searched = {b.main["name"]: b for _, b in results}
        for name in mains:
            mb = searched.get(name)
            if mb is None:
                main = next((x for x in data["skills"] if x["name"] == name), None)
                mb = optimise_main(data, main, objective, A, stage, level, beam, exclude_items) if main else None
            if mb is None:
                continue
            r = evaluate_all(mb, A)
            for k in OBJECTIVES:
                if r[k]["score"] > meta_opt.get(k, (0, ""))[0]:
                    meta_opt[k] = (r[k]["score"], name)
    for k, (sc, name) in meta_opt.items():  # grades also count the optimised meta skill
        if sc > ref.get(k, 0):
            ref[k], ref_src[k] = sc, f"meta skill optimised: {name}"
    meta_items = set()
    for _, g in meta_guides(cls, repo):
        for s in (g.get("skills") or {}).get("bar", []):
            meta_items.add(norm(s.get("name", "")))
        for it in (g.get("gear") or {}).get("aspects", []) + (g.get("gear") or {}).get("uniques", []):
            meta_items.add(norm(it.get("name", "")))
    out = []
    for s, b in results[:top]:
        picks = {norm(x) for x in [b.main["name"]] + [a["name"] for a in b.aspects] + [u["name"] for u in b.uniques]}
        novelty = (len(picks - meta_items) / len(picks)) if picks and meta_items else None
        card = score_card(b, ref, A)
        for k in OBJECTIVES:
            card[k]["vs_meta"] = (card[k]["score"] / meta_opt[k][0]) if meta_opt.get(k) else None
            card[k]["vs_meta_guide"] = (card[k]["score"] / meta_ref[k]) if meta_ref.get(k) else None
        out.append({"objective": objective, "build": b, "summary": b.summary(), "card": card,
                    "reference": ref_src, "meta_reference": meta_src,
                    "meta_skill": {k: v[1] for k, v in meta_opt.items()}, "novelty": novelty})
    return out


def explain(build, objective="overall", A=None):
    """Marginal value of every piece: score with it divided by score without it, per vector."""
    A = A or assumptions()
    base = evaluate_all(build, A)
    rows = []

    def drop(field_name, item):
        return build.copy(**{field_name: [x for x in getattr(build, field_name) if x is not item]})

    for field_name in ("aspects", "uniques", "boards", "glyphs", "tempers", "mods"):
        for it in getattr(build, field_name):
            alt = evaluate_all(drop(field_name, it), A)
            gains = {k: (base[k]["score"] / alt[k]["score"] - 1) if alt[k]["score"] else 0 for k in OBJECTIVES}
            rows.append({"kind": field_name[:-1], "name": it.get("name") or it.get("label"),
                         "gain": {k: round(v, 4) for k, v in gains.items()}})
    rows.sort(key=lambda r: -r["gain"].get(objective, 0))
    return rows


def stat_priority(build, A=None):
    """Which generic stat helps most: try a small bump of each bucket and rank the gain."""
    A = A or assumptions()
    bumps = {
        "Damage (additive)": {"kind": "damage", "value": 0.3, "mult": False},
        "Critical Strike Chance": {"kind": "crit_chance", "value": 0.05, "mult": False},
        "Critical Strike Damage": {"kind": "crit_damage", "value": 0.3, "mult": False},
        "Vulnerable Damage": {"kind": "vulnerable_damage", "value": 0.3, "mult": False},
        "Attack Speed": {"kind": "attack_speed", "value": 0.08, "mult": False},
        "Cooldown Reduction": {"kind": "cooldown", "value": 0.08, "mult": False},
        "Resource Cost Reduction": {"kind": "resource_cost", "value": 0.1, "mult": False},
        "Maximum Life": {"kind": "max_life", "value": 0.15, "mult": False},
        "Damage Reduction": {"kind": "damage_reduction", "value": 0.08, "mult": False},
        "Movement Speed": {"kind": "movement_speed", "value": 0.1, "mult": False},
    }
    base = evaluate_all(build, A)
    rows = []
    for name, e in bumps.items():
        e = dict(e, conditional=False, text=name)
        b = build.copy(glyphs=build.glyphs + [{"name": "_probe", "effects": [e]}])
        r = evaluate_all(b, A)
        rows.append((name, {k: round(r[k]["score"] / base[k]["score"] - 1, 4) for k in OBJECTIVES}))
    return rows
