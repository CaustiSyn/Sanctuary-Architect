#!/usr/bin/env python3
"""Build lineage: find near-duplicate guides and fold older versions into the current one.

A guide that is an older version of another (same class and purpose, mostly the same skills,
items and paragon, older season/patch) should not sit in the app as a second card. Merging it
keeps it: the old guide stays on disk (still renders, still opens), gets `meta.superseded_by`,
and the current guide gains a `changelog` entry with what changed between the two. The app
then lists only the current guide, with its older versions and change log inside.

Usage (run from the repo root, or pass --repo):
    python skill/scripts/lineage.py candidates            # near-duplicates worth merging
    python skill/scripts/lineage.py diff OLD_ID NEW_ID    # what changed, without writing
    python skill/scripts/lineage.py merge OLD_ID NEW_ID [--note "text"]... [--force]
    python skill/scripts/lineage.py unmerge OLD_ID        # undo a merge

IDs are index ids such as rogue/dance-of-knives-rogue-overall.

Submitters: two near-identical guides from different submitters are versions of one build,
and the merged card shows who submitted the latest one. But when either submitter wrote down
nuances (meta.nuances: preferences they asked for while building it), the guides stay as
separate builds: `candidates` skips the pair and `merge` refuses it unless --force.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import submitters  # noqa: E402

# Weighted feature overlap. Features missing on both sides drop out of the average, so a
# thin guide is not punished for what neither side lists.
WEIGHTS = {"skills": 0.40, "uniques": 0.20, "aspects": 0.15, "name": 0.15, "paragon": 0.10}
MERGE_THRESHOLD = 0.70   # at or above: suggested as a merge candidate
RELATED_THRESHOLD = 0.50  # reported by `candidates --all` only
NAME_STOP = {"build", "guide", "leveling", "overall", "push", "pit", "speedfarming", "speedfarm",
             "bossing", "endgame", "ai", "theorycraft", "the", "of", "and", "a", "season", "s"}
TOKEN_RE = re.compile(r"\{([a-z]):([^{}]+)\}")


def _clean(s):
    return TOKEN_RE.sub(lambda m: m.group(2), str(s or "")).strip()


def _key(s):
    s = _clean(s).lower().replace("’", "'")
    s = re.sub(r"\baspect of( the)?\b|\baspect\b", "", s)
    return re.sub(r"[^a-z0-9']+", " ", s).strip()


def _names(items, field="name"):
    out = []
    for it in items or []:
        n = it.get(field) if isinstance(it, dict) else it
        if n and _key(n) and _key(n) not in ("—", "-", "none"):
            out.append(_clean(n))
    return out


def _tokens(*texts, drop=()):
    words = set()
    for t in texts:
        words |= set(re.findall(r"[a-z0-9']+", _clean(t).lower()))
    return words - NAME_STOP - {w.lower() for w in drop}


def purpose_of(meta):
    p = str(meta.get("purpose") or "").lower()
    for k, v in (("level", "Leveling"), ("push", "Endgame Push"), ("pit", "Endgame Push"),
                 ("farm", "Speedfarming"), ("speed", "Speedfarming"), ("boss", "Bossing")):
        if k in p:
            return v
    return "Overall"


def fingerprint(data):
    meta = data.get("meta") or {}
    gear = data.get("gear") or {}
    boards = (data.get("paragon") or {}).get("boards") or []
    return {
        "class": str(meta.get("class", "")).lower(),
        "purpose": purpose_of(meta),
        "ai": bool(meta.get("ai_crafted")),
        "demo": bool(meta.get("demo")),
        "skills": {_key(n) for n in _names((data.get("skills") or {}).get("bar"))},
        "uniques": {_key(n) for n in _names(gear.get("uniques"))},
        "aspects": {_key(n) for n in _names(gear.get("aspects"))},
        "paragon": {_key(n) for n in _names(boards, "legendary_node") + _names(boards, "glyph")},
        "name": _tokens(meta.get("build_name"), meta.get("archetype"), drop=[meta.get("class", "")]),
    }


def jaccard(a, b):
    if not a and not b:
        return None
    return len(a & b) / len(a | b)


def similarity(a, b):
    """Score 0..1 and the per-feature overlaps. Hard gates return 0 with a reason."""
    fa, fb = fingerprint(a), fingerprint(b)
    for gate, label in (("class", "different class"), ("purpose", "different purpose"),
                        ("ai", "one is AI-crafted, the other a meta guide")):
        if fa[gate] != fb[gate]:
            return 0.0, {"gate": label}
    if fa["demo"] or fb["demo"]:
        return 0.0, {"gate": "demo guide"}
    parts, total, weight = {}, 0.0, 0.0
    for k, w in WEIGHTS.items():
        j = jaccard(fa[k], fb[k])
        if j is None:
            continue
        parts[k] = round(j, 2)
        total += w * j
        weight += w
    return (round(total / weight, 3) if weight else 0.0), parts


def _patch_tuple(p):
    p = str(p or "")
    nums = tuple(int(x) for x in re.findall(r"\d+", p.split("(")[0])[:4])
    # a pre-launch read of a patch is older than the same patch after launch
    return nums + ((0,) if "pre" in p.lower() else (1,))


def version_key(meta):
    return (int(meta.get("season_number") or 0), _patch_tuple(meta.get("patch")), str(meta.get("updated") or ""))


def version_label(meta):
    s = meta.get("season_number")
    bits = [f"Season {s}" if s else _clean(meta.get("season")) or "Unknown season"]
    if meta.get("patch"):
        bits.append(str(meta["patch"]))
    if meta.get("updated"):
        bits.append(str(meta["updated"]))
    return " · ".join(bits)


# ---------------------------------------------------------------- diff
def _added_removed(old, new):
    ok, nk = {_key(x): x for x in old}, {_key(x): x for x in new}
    return [nk[k] for k in nk if k not in ok], [ok[k] for k in ok if k not in nk]


def diff(old, new):
    """What changed going from `old` to `new`, as structured data the guide page renders."""
    om, nm = old.get("meta") or {}, new.get("meta") or {}
    ch = {}
    for key, get in (
        ("skills", lambda d: _names((d.get("skills") or {}).get("bar"))),
        ("uniques", lambda d: _names((d.get("gear") or {}).get("uniques"))),
        ("aspects", lambda d: _names((d.get("gear") or {}).get("aspects"))),
    ):
        add, rem = _added_removed(get(old), get(new))
        if add or rem:
            ch[key] = {"added": add, "removed": rem}
    ob = {_key(b.get("board")): b for b in (old.get("paragon") or {}).get("boards") or [] if b.get("board")}
    nb = {_key(b.get("board")): b for b in (new.get("paragon") or {}).get("boards") or [] if b.get("board")}
    par = {"added": [nb[k]["board"] for k in nb if k not in ob],
           "removed": [ob[k]["board"] for k in ob if k not in nb],
           "glyphs": [{"board": nb[k]["board"], "from": ob[k].get("glyph"), "to": nb[k].get("glyph")}
                      for k in nb if k in ob and _key(ob[k].get("glyph")) != _key(nb[k].get("glyph"))]}
    if any(par.values()):
        ch["paragon"] = {k: v for k, v in par.items() if v}
    ot, nt = old.get("tiers") or {}, new.get("tiers") or {}
    g = lambda v: str(v.get("grade", "") if isinstance(v, dict) else v or "").strip()
    grades = {k: [g(ot.get(k)), g(nt.get(k))] for k in ("speedfarming", "bossing", "pushing", "overall")
              if g(ot.get(k)) != g(nt.get(k)) and (g(ot.get(k)) or g(nt.get(k)))}
    if grades:
        ch["grades"] = grades
    sp = lambda d: _names((d.get("stats") or {}).get("priority"), "stat")[:5]
    if [_key(x) for x in sp(old)] != [_key(x) for x in sp(new)]:
        ch["stats"] = {"from": sp(old), "to": sp(new)}
    meta = {k: [_clean(om.get(k)), _clean(nm.get(k))] for k in ("archetype", "budget", "difficulty", "build_name")
            if _clean(om.get(k)) != _clean(nm.get(k)) and (om.get(k) or nm.get(k))}
    if meta:
        ch["meta"] = meta
    return ch


GRADE_ORDER = ["S+", "S", "A+", "A", "B+", "B", "C", "D"]


def summarise(old, new, ch):
    om, nm = old.get("meta") or {}, new.get("meta") or {}
    bits = []
    if om.get("season_number") and nm.get("season_number") and om["season_number"] != nm["season_number"]:
        bits.append(f"Season {om['season_number']} → {nm['season_number']}")
    elif om.get("patch") != nm.get("patch") and (om.get("patch") or nm.get("patch")):
        bits.append(f"Patch {om.get('patch') or '?'} → {nm.get('patch') or '?'}")
    for k, label in (("skills", "skill"), ("uniques", "unique"), ("aspects", "aspect")):
        c = ch.get(k)
        if c:
            n = len(c["added"]) + len(c["removed"])
            bits.append(f"{n} {label} change{'s' if n != 1 else ''}")
    if "paragon" in ch:
        bits.append("paragon reworked" if ch["paragon"].get("added") or ch["paragon"].get("removed") else "glyph swaps")
    ov = (ch.get("grades") or {}).get("overall")
    if ov:
        up = GRADE_ORDER.index(ov[1]) < GRADE_ORDER.index(ov[0]) if all(x in GRADE_ORDER for x in ov) else None
        bits.append(f"Overall {ov[0] or '–'} → {ov[1] or '–'}" + (" ▲" if up else " ▼" if up is False else ""))
    return "; ".join(bits) or "Minor revisions (text and notes only)"


# ---------------------------------------------------------------- repo helpers
def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def all_guides(repo):
    out = {}
    for src in sorted((Path(repo) / "guides").glob("*/*.json")):
        try:
            out[f"{src.parent.name}/{src.stem}"] = (src, load(src))
        except Exception:
            pass
    return out


def resolve_root(gid, guides, seen=None):
    """Follow superseded_by to the current guide (guards against cycles and missing targets)."""
    seen = seen or set()
    while gid in guides and gid not in seen:
        seen.add(gid)
        nxt = (guides[gid][1].get("meta") or {}).get("superseded_by")
        if not nxt or nxt not in guides:
            return gid
        gid = nxt
    return gid


def nuance_conflict(a, b):
    """Different submitters and at least one wrote down nuances: keep them as separate builds."""
    ma, mb = a.get("meta") or {}, b.get("meta") or {}
    sa, sb = submitters.key(ma.get("submitted_by")), submitters.key(mb.get("submitted_by"))
    return bool(sa and sb and sa != sb and (ma.get("nuances") or mb.get("nuances")))


def find_candidates(guides, threshold=MERGE_THRESHOLD):
    """Pairs (older, newer) of current guides that look like versions of one build."""
    live = {k: v for k, v in guides.items() if not (v[1].get("meta") or {}).get("superseded_by")}
    ids, out = sorted(live), []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            da, db = live[a][1], live[b][1]
            # a leveling guide and the endgame build it hands off to are a pair, not duplicates
            links = {((da.get("transition") or {}).get("to") or {}).get("guide"),
                     ((db.get("transition") or {}).get("to") or {}).get("guide")}
            if a in links or b in links:
                continue
            if nuance_conflict(da, db):
                continue
            score, parts = similarity(da, db)
            if score < threshold:
                continue
            ka, kb = version_key(da["meta"]), version_key(db["meta"])
            older, newer = (a, b) if ka <= kb else (b, a)
            out.append({"older": older, "newer": newer, "score": score, "overlap": parts,
                        "same_version": ka == kb})
    return sorted(out, key=lambda c: (-c["score"], c["older"]))


def _rerender(repo, ids, guides):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import render_build as rb
    for gid in ids:
        src, data = guides[gid]
        errors, _ = rb.validate(data)
        if errors:
            print(f"ERROR: {src}: " + "; ".join(errors))
            continue
        src.with_suffix(".html").write_text(rb.render(data), encoding="utf-8")
        print(f"OK   : {src.with_suffix('.html')}")
    rb.rebuild_index(repo)


def merge(repo, old_id, new_id, notes=(), write=True, force=False):
    guides = all_guides(repo)
    for g in (old_id, new_id):
        if g not in guides:
            raise SystemExit(f"ERROR: no guide {g} (expected guides/{g}.json)")
    if old_id == new_id:
        raise SystemExit("ERROR: a guide cannot be merged into itself")
    if resolve_root(new_id, guides) == old_id:
        raise SystemExit(f"ERROR: {new_id} is already a version of {old_id}; merge the other way round")
    (osrc, old), (nsrc, new) = guides[old_id], guides[new_id]
    if nuance_conflict(old, new) and not force:
        raise SystemExit(f"ERROR: {old_id} and {new_id} come from different submitters and carry their own "
                         "nuances (meta.nuances), so they stay separate builds. Pass --force to merge anyway.")
    if version_key(old["meta"]) > version_key(new["meta"]):
        print(f"WARN : {old_id} ({version_label(old['meta'])}) is newer than {new_id} "
              f"({version_label(new['meta'])}); merging anyway as you asked")
    score, parts = similarity(old, new)
    if score < RELATED_THRESHOLD:
        print(f"WARN : similarity is only {score:.2f} {parts}; are these really the same build?")
    ch = diff(old, new)
    entry = {
        "guide": old_id,
        "from": version_label(old["meta"]),
        "to": version_label(new["meta"]),
        "season_number": old["meta"].get("season_number"),
        "patch": old["meta"].get("patch", ""),
        "updated": old["meta"].get("updated", ""),
        "build_name": old["meta"].get("build_name", ""),
        "summary": summarise(old, new, ch),
        "changes": ch,
        "similarity": score,
    }
    by = submitters.key((old.get("meta") or {}).get("updated_by") or (old.get("meta") or {}).get("submitted_by"))
    if by:
        entry["by"] = by
    if notes:
        entry["notes"] = list(notes)
    log = [e for e in new.get("changelog") or [] if e.get("guide") != old_id]
    # carry the old guide's own history over, so the current guide shows the whole lineage
    carried = [e for e in old.get("changelog") or [] if e.get("guide") not in {x.get("guide") for x in log}]
    new["changelog"] = sorted([entry] + log + carried, key=lambda e: (
        int(e.get("season_number") or 0), _patch_tuple(e.get("patch")), str(e.get("updated") or "")), reverse=True)
    old["meta"]["superseded_by"] = new_id
    old.pop("changelog", None)
    touched = [old_id, new_id]
    for gid, (src, d) in guides.items():
        if gid not in touched and (d.get("meta") or {}).get("superseded_by") == old_id:
            d["meta"]["superseded_by"] = new_id
            touched.append(gid)
    if write:
        for gid in touched:
            save(guides[gid][0], guides[gid][1])
        _rerender(repo, touched, guides)
        print(f"OK   : merged {old_id} into {new_id} ({entry['summary']})")
    return entry


def unmerge(repo, old_id):
    guides = all_guides(repo)
    if old_id not in guides:
        raise SystemExit(f"ERROR: no guide {old_id}")
    src, old = guides[old_id]
    parent = (old.get("meta") or {}).pop("superseded_by", None)
    if not parent:
        raise SystemExit(f"ERROR: {old_id} is not merged into anything")
    touched = [old_id]
    for gid, (s, d) in guides.items():
        log = d.get("changelog") or []
        keep = [e for e in log if e.get("guide") != old_id]
        if len(keep) != len(log):
            if keep:
                d["changelog"] = keep
            else:
                d.pop("changelog", None)
            touched.append(gid)
    for gid in touched:
        save(guides[gid][0], guides[gid][1])
    _rerender(repo, touched, guides)
    print(f"OK   : {old_id} is a separate guide again (was merged into {parent})")


def main(argv):
    repo = Path(".")
    if "--repo" in argv:
        i = argv.index("--repo")
        repo = Path(argv[i + 1])
        del argv[i:i + 2]
    notes = []
    while "--note" in argv:
        i = argv.index("--note")
        notes.append(argv[i + 1])
        del argv[i:i + 2]
    show_all = "--all" in argv
    force = "--force" in argv
    argv = [a for a in argv if a not in ("--all", "--force")]
    if not argv:
        print(__doc__)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "candidates":
        guides = all_guides(repo)
        found = find_candidates(guides, RELATED_THRESHOLD if show_all else MERGE_THRESHOLD)
        if not found:
            print("No near-duplicate guides." + ("" if show_all else f" (threshold {MERGE_THRESHOLD}; --all lowers it to {RELATED_THRESHOLD})"))
        for c in found:
            tag = "MERGE" if c["score"] >= MERGE_THRESHOLD else "close"
            print(f"{tag}: {c['older']}  ->  {c['newer']}  score {c['score']:.2f} {c['overlap']}"
                  + ("  (same version: pick the keeper yourself)" if c["same_version"] else ""))
            if tag == "MERGE":
                print(f"       python skill/scripts/lineage.py merge {c['older']} {c['newer']}")
        return 0
    if cmd == "diff" and len(args) == 2:
        guides = all_guides(repo)
        old, new = guides[args[0]][1], guides[args[1]][1]
        ch = diff(old, new)
        print(json.dumps({"summary": summarise(old, new, ch), "similarity": similarity(old, new), "changes": ch},
                         indent=2, ensure_ascii=False))
        return 0
    if cmd == "merge" and len(args) == 2:
        merge(repo, args[0], args[1], notes, force=force)
        return 0
    if cmd == "unmerge" and len(args) == 1:
        unmerge(repo, args[0])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
