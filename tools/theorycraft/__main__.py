"""Theorycraft CLI.

    python -m tools.theorycraft search  --class Sorcerer [--for overall|speedfarming|bossing|pushing]
                                        [--top 5] [--off-meta] [--exclude "Ball Lightning"] [--json out.json]
    python -m tools.theorycraft explain --class Sorcerer --main Incinerate [--for bossing]
    python -m tools.theorycraft level   --class Barbarian
    python -m tools.theorycraft guide   --class Sorcerer [--for pushing] [--main X] [--leveling] [--rank 1]
                                        --out build.json
    python -m tools.theorycraft meta    --class Sorcerer      # how the engine scores the app's meta guides
    python -m tools.theorycraft stages  guides/<class>/<slug>.json [--write]
                                        # grade a guide's gear stages; --write saves the stage grades and
                                        # the gear-aware Overall tier into the guide

`--off-meta` drops the main skills that the class's meta guides in the app already use,
so the search has to find something else.
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "theorycraft"

from .gamedata import assumptions, by_name, load_class, norm  # noqa: E402
from .guide import build_guide  # noqa: E402
from .leveling import plan  # noqa: E402
from .model import evaluate_all  # noqa: E402
from .optimizer import OBJECTIVES, build_from_guide, explain, meta_guides, search  # noqa: E402


def meta_mains(cls, data):
    out = set()
    for _, g in meta_guides(cls):
        b, _ = build_from_guide(g, data)
        if b:
            out.add(b.main["name"])
    return out


def fmt_card(r):
    c = r["card"]
    cells = []
    for k in OBJECTIVES:
        vs = c[k].get("vs_meta")
        cells.append(f"{k[:5]} {c[k]['grade'] or '-':>2} {c[k]['ratio'] or 0:5.2f}" + (f" (meta x{vs:.1f})" if vs else ""))
    nov = f"  novelty {r['novelty']:.0%}" if r.get("novelty") is not None else ""
    return " | ".join(cells) + nov


def cmd_search(a):
    data = load_class(a.cls)
    exclude = set(a.exclude or [])
    if a.off_meta:
        exclude |= meta_mains(a.cls, data)
    res = search(a.cls, a.objective, top=a.top, exclude_mains=exclude, only_mains=a.main or (),
                 exclude_items=a.exclude_item or ())
    for i, r in enumerate(res, 1):
        s = r["summary"]
        print(f"#{i} {s['main_skill']:<22} {fmt_card(r)}")
        print(f"    aspects: {', '.join(s['aspects'])}")
        print(f"    uniques: {', '.join(s['uniques'])}")
        print(f"    paragon: {', '.join(s['paragon_boards'])} | glyphs: {', '.join(s['glyphs'])}")
    if exclude:
        print(f"(excluded main skills: {', '.join(sorted(exclude))})")
    if a.json:
        Path(a.json).write_text(json.dumps([{k: v for k, v in r.items() if k != "build"} for r in res], indent=1, default=str))


def cmd_explain(a):
    res = search(a.cls, a.objective, top=1, only_mains=[a.main], exclude_items=a.exclude_item or ())
    if not res:
        sys.exit(f"no build found for main skill {a.main}")
    r = res[0]
    print(f"{r['summary']['main_skill']}: {fmt_card(r)}")
    for row in explain(r["build"], a.objective):
        g = row["gain"]
        print(f"  {row['kind']:<7} {row['name'][:40]:<40} " + "  ".join(f"{k[:5]} {g[k] * 100:+6.1f}%" for k in OBJECTIVES))
    d = r["card"]["detail"]
    for k in ("speedfarming", "bossing", "pushing"):
        print(f"  {k}: buckets {d[k].get('buckets')}")


def cmd_level(a):
    p = plan(a.cls)
    for band in p["bands"]:
        print(f"Lv {band['from']:>2}-{band['to']:<2} {band['build'].main['name']:<22} " + "; ".join(band["changes"]))
    print(f"{len(p['points'])} skill points planned")


def cmd_guide(a):
    data = load_class(a.cls)
    exclude = set(a.exclude or [])
    if a.off_meta:
        exclude |= meta_mains(a.cls, data)
    res = search(a.cls, a.objective, top=max(a.rank, 3), exclude_mains=exclude, only_mains=a.main or (),
                 exclude_items=a.exclude_item or ())
    if len(res) < a.rank:
        sys.exit("not enough builds found")
    r = res[a.rank - 1]
    r["patch"] = data.get("patch")
    variants, extra_tips = [], {}
    for k in OBJECTIVES:
        if k == a.objective:
            continue
        alt = search(a.cls, k, top=1, exclude_mains=exclude, only_mains=a.main or (),
                     exclude_items=a.exclude_item or ())
        if not alt:
            continue
        s, base = alt[0]["summary"], r["summary"]
        swaps = []
        if s["main_skill"] != base["main_skill"]:
            swaps.append(f"Main skill: {{s:{s['main_skill']}}} instead of {{s:{base['main_skill']}}}")
        for field, tok in (("aspects", "l"), ("uniques", "u"), ("paragon_boards", "g")):
            out_ = [x for x in base[field] if x not in s[field]]
            in_ = [x for x in s[field] if x not in base[field]]
            for o, i in zip(out_, in_):
                swaps.append(f"Swap {{{tok}:{o}}} for {{{tok}:{i}}}")
            for i in in_[len(out_):]:
                swaps.append(f"Add {{{tok}:{i}}}")
            for o in out_[len(in_):]:
                swaps.append(f"Drop {{{tok}:{o}}}")
        if swaps:
            variants.append({"name": f"{k.title()} pivot", "purpose": k.title(), "swaps": swaps})
            for it in alt[0]["build"].aspects + alt[0]["build"].uniques + alt[0]["build"].boards:
                extra_tips[it["name"]] = it.get("text", "")
    leveling = None
    if a.leveling:
        leveling = plan(a.cls, endgame={"build": r["build"], "objective": a.objective},
                        main=(a.main or [None])[0] if getattr(a, "lock_main", False) else None)
    g = build_guide(r, leveling=leveling, variants=variants, objective=a.objective)
    for n, t in extra_tips.items():
        g["tooltips"].setdefault(n, {"kind": "Variant pick", "text": t[:400]})
    Path(a.out).write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : {a.out} ({g['meta']['build_name']}; {fmt_card(r)})")


def cmd_meta(a):
    data = load_class(a.cls)
    A = assumptions()
    for gid, g in meta_guides(a.cls):
        b, unmatched = build_from_guide(g, data)
        if not b:
            print(f"{gid}: no damaging skill matched")
            continue
        r = evaluate_all(b, A)
        print(f"{gid}: main {b.main['name']}; " + ", ".join(f"{k} {r[k]['score']:.3g}" for k in OBJECTIVES))
        if unmatched:
            print(f"   not in game data: {', '.join(x for x in unmatched if x)}")


def cmd_stages(a):
    """Stage grades for any guide with gear.stages: power from the engine, final grade from the guide."""
    from .stages import gear_stages, stage_grades, stage_powers
    p = Path(a.guide)
    g = json.loads(p.read_text(encoding="utf-8"))
    stages = (g.get("gear") or {}).get("stages") or []
    if not stages:
        sys.exit(f"{p}: no gear.stages")
    kind = gear_stages.kind(g)
    powers = stage_powers(g)
    if not powers:
        sys.exit(f"{p}: no damaging skill matched the game data")
    last = stages[-1]
    final = last.get("grade") or gear_stages.grade_of(g)  # full-gear grade: the last stage's, else tiers.overall
    ratio = ((g["meta"].get("theorycraft") or {}).get("scores") or {}).get("overall", {}).get("ratio")
    grades = stage_grades(final, powers, kind, final_ratio=ratio if g["meta"].get("ai_crafted") else None)
    grades[last["key"]] = final
    for st in stages:
        if a.keep and st.get("grade"):
            continue
        st["grade"] = grades[st["key"]]
        st["power"] = round(powers[st["key"]], 3)
    blended = gear_stages.blend(g)
    print(f"{p}: " + ", ".join(f"{st['key']} {st['grade']} (power {powers[st['key']]:.2f})" for st in stages)
          + f" -> gear-aware Overall {blended}")
    if a.write:
        tiers = g.setdefault("tiers", {})
        ov = tiers.get("overall")
        if isinstance(ov, dict):
            ov["grade"] = blended
        else:
            tiers["overall"] = {"grade": blended}
        p.write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="theorycraft", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("stages")
    sp.add_argument("guide")
    sp.add_argument("--write", action="store_true")
    sp.add_argument("--keep", action="store_true", help="keep stage grades the guide already has")
    for name in ("search", "explain", "level", "guide", "meta"):
        p = sub.add_parser(name)
        p.add_argument("--class", dest="cls", required=True)
        if name in ("search", "explain", "guide"):
            p.add_argument("--exclude-item", action="append",
                           help="drop an aspect, unique, board or glyph from the gear search (repeatable)")
        p.add_argument("--for", dest="objective", default="overall", choices=OBJECTIVES)
        if name in ("search", "guide"):
            p.add_argument("--top", type=int, default=5)
            p.add_argument("--off-meta", action="store_true")
            p.add_argument("--exclude", action="append")
            p.add_argument("--main", action="append")
        if name == "search":
            p.add_argument("--json")
        if name == "explain":
            p.add_argument("--main", required=True)
        if name == "guide":
            p.add_argument("--rank", type=int, default=1)
            p.add_argument("--leveling", action="store_true")
            p.add_argument("--lock-main", action="store_true", help="level with --main from the start, no respecs")
            p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    {"search": cmd_search, "explain": cmd_explain, "level": cmd_level, "guide": cmd_guide, "meta": cmd_meta,
     "stages": cmd_stages}[a.cmd](a)


if __name__ == "__main__":
    main()
