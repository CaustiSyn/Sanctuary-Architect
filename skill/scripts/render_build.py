#!/usr/bin/env python3
"""Render a SanctuaryArchitect build guide.

Usage:
    python render_build.py build.json output.html          # one standalone HTML file
    python render_build.py --all PATH                       # re-render every guide in a repo + index
    python render_build.py build.json --repo PATH           # write into a Sanctuary-Builder repo:
                                                            #   guides/<class>/<slug>.json  (source)
                                                            #   guides/<class>/<slug>.html  (rendered)
                                                            #   guides/index.json           (rebuilt)

Validates the build JSON (see references/build-schema.md), prints warnings for thin or
missing sections, injects class banner data and the shared tooltip glossary, and writes a
self-contained HTML file built from assets/template.html.
"""
import html
import base64
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lineage  # noqa: E402  (near-duplicate detection and version history)
import lootfilter  # noqa: E402  (in-game loot filter import codes)
import submitters  # noqa: E402  (who submitted each build)
import equip_rules  # noqa: E402  (which uniques and weapon types each class can equip)
import aspect_slots  # noqa: E402  (which gear slots each aspect can be imprinted on)
import gear_stages  # noqa: E402  (Starter / Mid / Final gear tabs and item availability by stage)
import tempering  # noqa: E402  (temper + masterwork per gear slot, checked against the game's manuals)
import fallback_affixes  # noqa: E402  (5th/6th "if the roll is off" affixes per slot, from the game's affix pool)
import sockets  # noqa: E402  (how many sockets each gear slot can hold and the gem / rune for each)
import runes  # noqa: E402  (runewords: Ritual + Invocation pairs and ranked alternatives, from the game's rune data)

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "assets" / "template.html"
CLASSES = ROOT / "assets" / "classes.json"
LOGO = ROOT / "assets" / "d4-logo.png"  # Diablo IV logo (Blizzard trademark), shown top-left
GLOSSARY = ROOT / "assets" / "glossary.json"
CRESTS = ROOT / "assets" / "crests.json"
ICONS = ROOT / "assets" / "icons"  # project icon art (see icons.json _note); aspect/, misc/ and warplans/ are (c) Blizzard
ASPECT_TYPES = ROOT / "assets" / "aspect-types.json"  # from Blizzard game data via d4data
PARAGON_DIR = ROOT / "assets" / "paragon"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import skilltree_plan  # noqa: E402  (level-by-level skill points on the in-game tree)
import glyph_levels  # noqa: E402  (glyph radius by level and per-level bonus scaling, from the game files)
import warplans_plan  # noqa: E402  (War Plans Tactics, activity trees and seasonal tree points)
EMPTY_CELLS = set(" .-")

REQUIRED_META = ["class", "build_name", "purpose", "season", "updated"]
PURPOSES = ["Leveling", "Overall", "Speedfarming", "Bossing", "Endgame Push"]
TIER_KEYS = ["speedfarming", "bossing", "pushing", "overall"]
FOCUS = {"Speedfarming": "speedfarming", "Bossing": "bossing", "Endgame Push": "pushing",
         "Overall": "overall", "Leveling": "overall"}
GRADES = ["S+", "S", "A+", "A", "B+", "B", "C", "D"]
TOKEN_RE = re.compile(r"\{([a-z]):([^{}]+)\}")
VALID_TOKENS = set("ulmrsgy")


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def walk_strings(obj, path=""):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if not str(k).startswith("_"):
                yield from walk_strings(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_strings(v, f"{path}[{i}]")


def normalise_purpose(p):
    p = str(p or "").strip().lower()
    if p.startswith("level"):
        return "Leveling"
    if "push" in p or "pit" in p:
        return "Endgame Push"
    if "farm" in p or "speed" in p:
        return "Speedfarming"
    if "boss" in p:
        return "Bossing"
    if "overall" in p or "all" in p:
        return "Overall"
    return None


def grade_of(v):
    if isinstance(v, dict):
        return str(v.get("grade", "")).strip()
    return str(v or "").strip()


REMOVED_CONSUMABLES = re.compile(r"\b(elixirs?|incense)\b|\bupgrad\w*\s+(?:your\s+|the\s+)?(?:healing\s+)?potions?\b|\bpotion\s+upgrades?\b", re.I)


def removed_consumables(d):
    """Elixirs and Incense are gone on Seasonal realms (Lord of Hatred) and potion upgrades since 2.5.0."""
    bad = []
    for i, c in enumerate((d.get("systems") or {}).get("consumables") or []):
        if isinstance(c, str) and REMOVED_CONSUMABLES.search(c):
            bad.append(f"systems.consumables[{i}] recommends a removed consumable (Elixirs/Incense/potion upgrades no longer exist): {c!r}")
    for vi, v in enumerate(d.get("variants") or []):
        for si, s in enumerate(v.get("swaps") or []):
            if isinstance(s, str) and REMOVED_CONSUMABLES.search(s):
                bad.append(f"variants[{vi}].swaps[{si}] recommends a removed consumable: {s!r}")
    for pi, band in enumerate(d.get("progression") or []):
        for k, val in (band.items() if isinstance(band, dict) else []):
            for t in (val if isinstance(val, list) else [val]):
                if isinstance(t, str) and REMOVED_CONSUMABLES.search(t):
                    bad.append(f"progression[{pi}].{k} recommends a removed consumable: {t!r}")
    return bad


def validate(d):
    errors, warnings = [], []
    meta = d.get("meta") or {}
    for k in REQUIRED_META:
        if not meta.get(k):
            errors.append(f"meta.{k} is required")
    purpose = normalise_purpose(meta.get("purpose"))
    if meta.get("purpose") and not purpose:
        errors.append(f"meta.purpose '{meta.get('purpose')}' must be one of {PURPOSES}")
    tiers = d.get("tiers") or {}
    for k in TIER_KEYS:
        if k not in tiers:
            warnings.append(f"tiers.{k} missing (all four vectors should be graded)")
        elif grade_of(tiers[k]) and grade_of(tiers[k]) not in GRADES:
            warnings.append(f"tiers.{k}.grade '{grade_of(tiers[k])}' is not one of {GRADES}")
    if not (d.get("overview") or {}).get("summary"):
        errors.append("overview.summary is required")
    sk = d.get("skills") or {}
    if not sk.get("bar"):
        warnings.append("skills.bar is empty")
    if not sk.get("rotation"):
        warnings.append("skills.rotation is empty")
    if not (d.get("paragon") or {}).get("boards"):
        warnings.append("paragon.boards is empty")
    errors_p, warnings_p = validate_paragon(d)
    errors += errors_p + glyph_levels.validate(d)
    warnings += warnings_p
    if not (d.get("gear") or {}).get("slots"):
        warnings.append("gear.slots is empty")
    errors += removed_consumables(d)
    errors += [f"war_plans: {e}" for e in warplans_plan.plan(d)[1]]
    errors += equip_rules.guide_problems(d)
    errors += aspect_slots.guide_problems(d)
    errors_s, warnings_s = gear_stages.problems(d)
    errors += errors_s
    warnings += warnings_s
    errors_t, warnings_t = tempering.problems(d, gear_stages.resolved(d))
    errors += errors_t
    warnings += warnings_t
    errors_f, warnings_f = fallback_affixes.problems(d, gear_stages.resolved(d))
    errors += errors_f
    warnings += warnings_f
    errors += sockets.problems(d, gear_stages.resolved(d))
    errors_r, warnings_r = runes.problems(d)
    errors += errors_r
    warnings += warnings_r
    if not (d.get("stats") or {}).get("priority"):
        warnings.append("stats.priority is empty")
    if not d.get("seasonal"):
        warnings.append("seasonal section missing (current season mechanics should be covered)")
    if not d.get("sources"):
        warnings.append("sources missing: every guide should cite what it was built from")
    if purpose == "Leveling":
        if not d.get("progression"):
            errors.append("purpose is Leveling but progression is empty")
        t = d.get("transition") or {}
        if not (t.get("to") or {}).get("build_name"):
            errors.append("purpose is Leveling but transition.to.build_name is missing "
                          "(leveling guides must end with an endgame hand-off)")
    srcs = " ".join(str(s.get("url", "")) for s in d.get("sources") or [])
    if meta.get("ai_crafted"):
        # AI-crafted guides come from game data and the theorycraft engine, not meta guides:
        # they must say how they were made and what the model could not check.
        if not d.get("confidence_notes"):
            errors.append("meta.ai_crafted guides need confidence_notes (the engine's assumptions and blind spots)")
        if not meta.get("theorycraft"):
            warnings.append("meta.theorycraft missing: record the engine version, assumptions and scores")
        if "d4data" not in srcs:
            warnings.append("ai_crafted guide does not cite the game data source (DiabloTools/d4data)")
    elif not any(site in srcs for site in ("maxroll.gg", "mobalytics.gg", "d4builds.gg")):
        warnings.append("sources cite none of maxroll.gg, mobalytics.gg or d4builds.gg; cross-check against at least one")

    if not meta.get("submitted_by"):
        warnings.append("meta.submitted_by missing: set it to the requester's GitHub login (or \"Claude\" when no person asked)")
    for k in ("submitted_by", "updated_by"):
        if meta.get(k) and not submitters.valid(meta[k]):
            errors.append(f"meta.{k} '{meta[k]}' is not a GitHub login or \"Claude\"")
    nu = meta.get("nuances")
    if nu is not None and not (isinstance(nu, list) and all(isinstance(x, str) and x.strip() for x in nu)):
        errors.append("meta.nuances must be a list of non-empty strings")

    sup = meta.get("superseded_by")
    if sup and not re.fullmatch(r"[a-z0-9-]+/[a-z0-9-]+", str(sup)):
        errors.append(f"meta.superseded_by '{sup}' must be a guide id like rogue/some-build-overall")
    for i, e in enumerate(d.get("changelog") or []):
        if not isinstance(e, dict) or not (e.get("from") or e.get("summary")):
            errors.append(f"changelog[{i}] needs at least `from` and `summary`")

    glossary = {k.lower() for k in load_json(GLOSSARY) if not k.startswith("_")}
    tips = {k.lower() for k in (d.get("tooltips") or {})}
    missing = set()
    for path, s in walk_strings(d):
        for m in TOKEN_RE.finditer(s):
            if m.group(1) not in VALID_TOKENS:
                warnings.append(f"{path}: unknown highlight token '{{{m.group(1)}:'")
            elif m.group(2).lower() not in tips and m.group(2).lower() not in glossary:
                missing.add(m.group(2))
    for name in ((d.get("gear") or {}).get("uniques") or []) + ((d.get("gear") or {}).get("aspects") or []):
        n = name.get("name") if isinstance(name, dict) else None
        if n and n.lower() not in tips:
            missing.add(n)
    if missing:
        warnings.append(f"{len(missing)} highlighted name(s) have no tooltip entry: "
                        + ", ".join(sorted(missing)[:12]) + (" ..." if len(missing) > 12 else ""))
    return errors, warnings


def paragon_library(cls):
    """Board layouts shared by every guide of a class: assets/paragon/<class>.json."""
    f = PARAGON_DIR / f"{slugify(cls)}.json"
    if not f.exists():
        return {}
    return (load_json(f).get("boards") or {})


def validate_paragon(d):
    errors, warnings = [], []
    boards = (d.get("paragon") or {}).get("boards") or []
    lib = paragon_library((d.get("meta") or {}).get("class", ""))
    orders = set()
    for i, b in enumerate(boards):
        where = f"paragon.boards[{i}] ({b.get('board', '?')})"
        orders.add(b.get("order", i + 1))
        layout = b.get("layout") or lib.get(b.get("board"))
        if not layout:
            warnings.append(f"{where}: no layout (inline `layout` or assets/paragon/<class>.json); the map shows an empty frame")
            continue
        cells = layout.get("cells") or []
        n = len(cells)
        if not n or any(len(r) != n for r in cells):
            errors.append(f"{where}: layout.cells must be a square grid of equal-length strings")
            continue
        legend = layout.get("legend") or {}
        unknown = {ch for r in cells for ch in r if ch not in EMPTY_CELLS and ch not in "SDIWOEGL" and ch not in legend}
        if unknown:
            warnings.append(f"{where}: cell codes with no legend entry: {''.join(sorted(unknown))}")
        alloc = b.get("allocated") or []
        if not alloc:
            warnings.append(f"{where}: no `allocated` mask, so no nodes are highlighted")
        elif len(alloc) != n or any(len(r) != n for r in alloc):
            errors.append(f"{where}: allocated must be {n} strings of {n} characters (same grid as the layout)")
        else:
            stray = sum(1 for r in range(n) for c in range(n)
                        if alloc[r][c] not in EMPTY_CELLS and cells[r][c] in EMPTY_CELLS)
            if stray:
                warnings.append(f"{where}: {stray} allocated mark(s) on empty cells")
        if b.get("rotation") not in (None, 0, 90, 180, 270):
            errors.append(f"{where}: rotation must be 0, 90, 180 or 270")
        at = b.get("attach")
        if isinstance(at, dict) and i and at.get("to") not in orders:
            warnings.append(f"{where}: attach.to {at.get('to')} is not an earlier board's order")
    errors_g, warnings_g = validate_paragon_gates(boards)
    return errors + errors_g, warnings + warnings_g


def validate_paragon_gates(boards):
    """In-game attach rules: the Starting Board is never rotated and only has its top gate; a
    board's gate can take one board only, and the gate a board came in through is used. Boards
    may not overlap. `pathing` (from tools/paragon_autopath.py) must be whole numbers."""
    errors, warnings = [], []
    OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
    used, pos = {}, {}
    for i, b in enumerate(boards):
        where = f"paragon.boards[{i}] ({b.get('board', '?')})"
        ord_ = b.get("order", i + 1)
        if i == 0:
            pos[ord_] = (0, 0)
            if b.get("rotation") not in (None, 0):
                errors.append(f"{where}: the Starting Board cannot be rotated (rotation must be 0)")
        at = b.get("attach")
        if i and isinstance(at, dict):
            d = str(at.get("dir") or "N").upper()[:1]
            parent = at.get("to")
            if d not in OPP:
                errors.append(f"{where}: attach.dir must be N, E, S or W")
                continue
            if parent == boards[0].get("order", 1) and boards[0].get("board") == "Starting Board" and d != "N":
                errors.append(f"{where}: the Starting Board only has a top gate (attach.dir must be N)")
            sides = used.setdefault(parent, set())
            if d in sides:
                errors.append(f"{where}: board {parent}'s {d} gate already holds another board")
            sides.add(d)
            used.setdefault(ord_, set()).add(OPP[d])  # the gate this board came in through
            if parent in pos:
                px, py = pos[parent]
                xy = (px + {"E": 1, "W": -1}.get(d, 0), py + {"N": -1, "S": 1}.get(d, 0))
                clash = [o for o, v in pos.items() if v == xy]
                if clash:
                    warnings.append(f"{where}: overlaps board {clash[0]} on the map")
                pos[ord_] = xy
        p = b.get("pathing")
        if p is not None and not (isinstance(p, dict) and all(isinstance(p.get(k), int) for k in ("points", "points_unrotated"))):
            errors.append(f"{where}: pathing must be {{\"points\": int, \"points_unrotated\": int}} (tools/paragon_autopath.py writes it)")
    return errors, warnings


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _uri(rel):
    p = ICONS / rel
    mime = "image/webp" if p.suffix == ".webp" else "image/png"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode() if p.exists() else None


def _norm_aspect(name):
    n = re.sub(r"[^a-z0-9 ]", "", str(name).lower().replace("\u2019", "'"))
    n = re.sub(r"\baspect\b", "", n)
    return re.sub(r"\s+", " ", n).strip()


def icon_payload(data):
    """Embed only the icons this guide uses, as data URIs, so the page stays self-contained."""
    if not (ICONS / "icons.json").exists():
        return {}
    m = load_json(ICONS / "icons.json")
    cls = str(data["meta"].get("class", "")).lower()
    blob = json.dumps(data, ensure_ascii=False)
    out = {"elements": m.get("elements", {}), "class": _uri(m.get("classes", {}).get(cls, "")) if cls else None,
           "skills": {}, "slots": {}, "aspects": {}, "aspect_types": {}, "runes": {}}
    for name, v in (m.get("skills", {}).get(cls) or {}).items():
        if name in blob:
            out["skills"][name] = {"u": _uri(v["icon"]), "c": m["elements"].get(v.get("element"), "")}
    if (data.get("gear") or {}).get("slots"):
        out["slots"] = {k: _uri(v) for k, v in m.get("slots", {}).items()}
    if (data.get("gear") or {}).get("slots") or (data.get("gear") or {}).get("stages"):
        out["socket"] = _uri(m.get("socket", ""))  # in-game socket ring, cut from Syl's screenshot
    rune_names = set(re.findall(r"\{r:([^{}]+)\}", blob))
    for st in sockets.annotate(data, gear_stages.resolved(data)):
        for s in st.get("slots") or []:
            rune_names |= {f["name"] for f in (s.get("_sockets") or {}).get("fills", []) if f.get("kind") == "rune"}
    rune_names |= runes.plan_runes(data) | runes.all_alt_names(runes.annotate(dict(data)))
    for name, rel in (m.get("runes") or {}).items():
        if name in rune_names:
            out["runes"][name] = _uri(rel)
    types = load_json(ASPECT_TYPES).get("types", {}) if ASPECT_TYPES.exists() else {}
    names = set(re.findall(r"\{l:([^{}]+)\}", blob)) | {a.get("name") for a in (data.get("gear") or {}).get("aspects") or [] if a.get("name")}
    for n in sorted(names):
        t = types.get(_norm_aspect(n))
        if t:
            out["aspects"][n] = t
    for t in sorted(set(out["aspects"].values())):
        out["aspect_types"][t] = _uri(m.get("aspect_types", {}).get(t, ""))
    return out


def repo_guides(repo):
    """id -> guide data for every guide in a repo checkout (loot filters follow transitions)."""
    return {f"{p.parent.name}/{p.stem}": load_json(p) for p in sorted((Path(repo) / "guides").glob("*/*.json"))}


def render(data, guides=None):
    classes = load_json(CLASSES)
    cls = classes.get(data["meta"]["class"]) or classes.get("_default")
    payload_obj = dict(data)
    payload_obj["_class"] = cls
    payload_obj["_crests"] = {k: v for k, v in load_json(CRESTS).items() if not k.startswith("_")}
    lib = paragon_library(data["meta"]["class"])
    used = {b.get("board") for b in (data.get("paragon") or {}).get("boards") or [] if not b.get("layout")}
    payload_obj["_paragon_layouts"] = {k: v for k, v in lib.items() if k in used}
    payload_obj["_paragon_rules"] = glyph_levels.rules()
    payload_obj["_glyph_rules"] = glyph_levels.glyph_rules(data)
    payload_obj["_icons"] = icon_payload(data)
    runes.annotate(payload_obj)  # ranked alternatives for every rune, rune tooltips, `_rune_alts` for sockets
    tree = skilltree_plan.load_tree(data["meta"]["class"])
    if tree and (data.get("skills") or {}):
        plan, notes = skilltree_plan.plan(data, tree)
        if plan:
            payload_obj["_skill_tree"] = tree
            payload_obj["_skill_plan"] = plan
            # Unmatched rows like "Other single points" are commentary, not tree picks.
            payload_obj["_skill_plan_notes"] = [n for n in notes if not n.startswith("skill '")]
    wp, _ = warplans_plan.plan(data)
    if wp:
        payload_obj["_war_plans"] = wp
        payload_obj["_wp_icons"] = warplans_plan.icons(wp, lambda p: "data:image/webp;base64," + base64.b64encode(p.read_bytes()).decode())
    logins = [data["meta"].get("submitted_by"), data["meta"].get("updated_by")] + [e.get("by") for e in data.get("changelog") or []]
    payload_obj["_names"] = {submitters.key(x): submitters.display(x) for x in logins if submitters.key(x)}
    payload_obj["_glossary"] = {k: v for k, v in load_json(GLOSSARY).items() if not k.startswith("_")}
    payload_obj["_loot_filters"] = lootfilter.for_guide(data, guides)
    payload_obj["_gear_stages"] = sockets.annotate(data, fallback_affixes.annotate(data, tempering.annotate(data, gear_stages.resolved(data))))
    payload_obj["_gear_main_stage"] = gear_stages.MAIN_STAGE[gear_stages.kind(data)]
    payload = json.dumps(payload_obj, ensure_ascii=False).replace("</", "<\\/")
    meta = data["meta"]
    title = f"{meta['build_name']} · {meta['class']} · {meta['season']}"
    tpl = TEMPLATE.read_text(encoding="utf-8")
    logo = "data:image/png;base64," + base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
    return (tpl.replace("__TITLE__", html.escape(title)).replace("__D4_LOGO__", logo)
               .replace("__BUILD_DATA__", payload))


def guide_id(data):
    meta = data["meta"]
    slug = meta.get("slug") or slugify(f"{meta['build_name']}-{normalise_purpose(meta['purpose'])}")
    return f"{slugify(meta['class'])}/{slug}"


def index_entry(data, gid):
    meta, tiers = data["meta"], data.get("tiers") or {}
    purpose = normalise_purpose(meta["purpose"])
    grades = {k: grade_of(tiers.get(k)) for k in TIER_KEYS}
    types = [purpose] + [normalise_purpose(t) for t in meta.get("also_good_for", []) if normalise_purpose(t)]
    skills = [b.get("name") for b in (data.get("skills") or {}).get("bar", []) if b.get("name")]
    uniques = [u.get("name") for u in (data.get("gear") or {}).get("uniques", []) if u.get("name")]
    t = data.get("transition") or {}
    return {
        "id": gid,
        "path": f"guides/{gid}.html",
        "class": meta["class"],
        "build_name": meta["build_name"],
        "archetype": meta.get("archetype", ""),
        "purpose": purpose,
        "types": list(dict.fromkeys(types)),
        "tier": grades.get(FOCUS[purpose]) or "",
        "grades": grades,
        "season": meta["season"],
        "season_number": meta.get("season_number"),
        "patch": meta.get("patch", ""),
        "updated": meta["updated"],
        "difficulty": meta.get("difficulty", ""),
        "budget": meta.get("budget", ""),
        "tagline": TOKEN_RE.sub(lambda m: m.group(2), meta.get("tagline", "")),
        "keywords": skills + uniques,
        "transition_to": (t.get("to") or {}).get("guide"),
        "demo": bool(meta.get("demo")),
        "ai_crafted": bool(meta.get("ai_crafted")),
        "version": lineage.version_label(meta),
        **gear_stages.index_fields(data),
        **submitter_fields(meta),
    }


def submitter_fields(meta):
    sub, upd = submitters.of(meta)
    out = {}
    if sub:
        out["submitter"] = sub
        out["submitted_by"] = submitters.display(sub)
    if upd and upd != sub:
        out["updated_by"] = submitters.display(upd)
        out["updater"] = upd
    if meta.get("nuances"):
        out["nuances"] = [TOKEN_RE.sub(lambda m: m.group(2), n) for n in meta["nuances"]]
    return out


def rebuild_index(repo):
    """guides: the current builds (one card each). history: older versions merged into a
    current build (meta.superseded_by), kept so the app can still open them from the change
    log. merge_candidates: current builds that look like older versions of another one."""
    repo = Path(repo)
    guides = lineage.all_guides(repo)
    entries, history = [], []
    for gid, (src, data) in guides.items():
        try:
            e = index_entry(data, gid)
        except Exception as ex:  # keep the index buildable when one file is broken
            print(f"WARN : skipped {src}: {ex}")
            continue
        if (data.get("meta") or {}).get("superseded_by"):
            e["superseded_by"] = lineage.resolve_root(gid, guides)
            history.append(e)
        else:
            entries.append(e)
    by_root = {}
    for h in history:
        by_root.setdefault(h["superseded_by"], []).append(h)
    for e in entries:
        olds = sorted(by_root.get(e["id"], []), key=lambda h: lineage.version_key(guides[h["id"]][1]["meta"]), reverse=True)
        log = guides[e["id"]][1].get("changelog") or []
        if olds:
            e["versions"] = [{k: h.get(k) for k in ("id", "build_name", "version", "season_number", "updated", "submitted_by") if h.get(k) is not None} for h in olds]
        # who started this build and who submitted its latest version
        firsts = [h for h in olds if h.get("submitter")]
        if firsts and firsts[-1]["submitter"] != e.get("submitter"):
            e["first_submitted_by"] = firsts[-1]["submitted_by"]
        if olds:
            e["contributors"] = list(dict.fromkeys(
                [x for x in [e.get("updated_by"), e.get("submitted_by")] + [h.get("submitted_by") for h in olds] if x]))
        if log:
            e["changelog_count"] = len(log)
            e["last_change"] = log[0].get("summary", "")
    cands = lineage.find_candidates(guides)
    for c in cands:
        print(f"NOTE : {c['older']} looks like an older version of {c['newer']} (similarity {c['score']:.2f}). "
              f"Merge: python skill/scripts/lineage.py merge {c['older']} {c['newer']}")
    season_file = repo / "data" / "season.json"
    season = load_json(season_file) if season_file.exists() else {}
    out = {"current_season": season, "count": len(entries), "guides": entries}
    subs = {}
    for e in entries:
        if e.get("submitter"):
            subs.setdefault(e["submitter"], {"login": e["submitter"], "name": e["submitted_by"], "builds": 0})["builds"] += 1
    if subs:
        out["submitters"] = sorted(subs.values(), key=lambda x: (-x["builds"], x["name"].lower()))
    if history:
        out["history"] = history
    if cands:
        out["merge_candidates"] = [{k: c[k] for k in ("older", "newer", "score", "same_version")} for c in cands]
    (repo / "guides" / "index.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : index.json rebuilt ({len(entries)} guide(s)" + (f", {len(history)} older version(s)" if history else "") + ")")


def main():
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == "--index":
        rebuild_index(args[1])
        return
    if len(args) == 2 and args[0] == "--all":
        # Re-render every guide from its JSON source (after a template change).
        repo, failed = Path(args[1]), 0
        guides = repo_guides(repo)
        for src in sorted((repo / "guides").glob("*/*.json")):
            data = load_json(src)
            errors, _ = validate(data)
            if errors:
                failed += 1
                print(f"ERROR: {src}: " + "; ".join(errors))
                continue
            src.with_suffix(".html").write_text(render(data, guides), encoding="utf-8")
            print(f"OK   : {src.with_suffix('.html')}")
        rebuild_index(repo)
        sys.exit(1 if failed else 0)
    if len(args) == 3 and args[1] == "--repo":
        src, repo, out = Path(args[0]), Path(args[2]), None
    elif len(args) == 2:
        src, repo, out = Path(args[0]), None, Path(args[1])
    else:
        print(__doc__)
        sys.exit(2)
    data = load_json(src)
    errors, warnings = validate(data)
    for w in warnings:
        print("WARN :", w)
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(1)
    page = render(data, repo_guides(repo) if repo else None)
    if repo:
        gid = guide_id(data)
        out = repo / "guides" / f"{gid}.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        (repo / "guides" / f"{gid}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    kb = len(page.encode("utf-8")) / 1024
    print(f"OK   : wrote {out} ({kb:.0f} KB, {len(warnings)} warning(s))")
    if repo:
        rebuild_index(repo)


if __name__ == "__main__":
    main()
