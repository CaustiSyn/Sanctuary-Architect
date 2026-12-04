#!/usr/bin/env python3
"""Build skill/assets/skilltree/<class>.json (the in-game skill tree layout) from d4data.

d4data (https://github.com/DiabloTools/d4data) is the community's parse of the Diablo IV game
files. The tree layout, names and tooltips are Blizzard Entertainment's game data; this script
reads them and writes our own compact format, credited and excluded from the Sanctuary
Architect licence (see skill/assets/skilltree/README.md).

What it reads, per class:
    json/base/meta/SkillKit/<Class>.skl.json          nodes, positions, links, level gates
    json/base/meta/GameBalance/SkillTreeRewards.gam.json   what each node grants (skill or modifier)
    json/base/meta/GameBalance/ExperienceTable.gam.json    level cap and skill rank cap per level
    json/base/meta/Power/<power>.pow.json             modifier ids, tooltip formulas
    json/enUS_Text/meta/StringList/Power_<power>.stl.json  names and tooltips

Usage:
    python tools/skilltree_from_d4data.py /path/to/d4data [--out skill/assets/skilltree]

Sparse checkout it needs:
    git sparse-checkout set --no-cone /buildVersion.txt '/json/base/meta/SkillKit/*' \
      /json/base/meta/GameBalance/SkillTreeRewards.gam.json /json/base/meta/GameBalance/ExperienceTable.gam.json \
      '/json/base/meta/Power/Barbarian_*' '/json/base/meta/Power/Druid_*' '/json/base/meta/Power/Necro*' \
      '/json/base/meta/Power/Rogue_*' '/json/base/meta/Power/Sorcerer_*' '/json/base/meta/Power/Spiritborn_*' \
      '/json/base/meta/Power/Paladin_*' '/json/base/meta/Power/Warlock_*' '/json/base/meta/Power/X1_*' \
      '/json/enUS_Text/meta/StringList/Power_*'
"""
import argparse
import datetime as dt
import json
import re
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gamedata_from_d4data import CAT_TAGS, CLASSES, D4, load, power_formulas  # noqa: E402
from theorycraft.formula import Evaluator  # noqa: E402
from theorycraft.text import render  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCALE = 0.1  # game units -> our map units
# Rules we could not read from the game files. Kept in the output so the page can say so.
POINTS_RULE = {
    "per_level": 1,
    "first_level": 2,
    "season_rank_bonus": 12,
    "skill_cost": 1,
    "modifier_cost": 1,
    "note": ("One skill point per level from 2 to 70, plus up to 12 bonus points from Season Rank. "
             "Unlocking a skill costs 1 point (rank 1), each further rank costs 1 point up to the "
             "skill rank cap for your level, and each modifier node costs 1 point. Point income confirmed by Syl 2026-12-01; the "
             "level gates, layout and rank caps come from the game data."),
}


def slot_of(reward_name):
    """'Sorc_Mod_Spark_UpgradeA' -> 'A', '..._Upgrade3' -> '3', 'Side2' -> 'Side2'."""
    m = re.search(r"_(?:Upgrade|Variant)([A-Z0-9])$", reward_name)
    if m:
        return m.group(1)
    return reward_name.rsplit("_", 1)[-1]


EXTRA_CATS = {"Archfiend": "Archfiend", "Sigil": "Sigil"}  # Warlock clusters newer than CAT_TAGS
SHAPES = {"Default": "Human", "Bear": "Werebear", "Wolf": "Werewolf"}


def pretty(power_name):
    """'Druid_landslide' -> 'Landslide' (for powers with no name string)."""
    s = power_name.split("_", 1)[-1]
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s.replace("_", " "))
    return s[:1].upper() + s[1:]


def category_of(pw):
    prim = ((pw.get("tPrimaryTag") or {}).get("gbidSkillTag") or {}).get("name") or ""
    for key, cat in {**CAT_TAGS, **EXTRA_CATS}.items():
        if key.lower() in prim.lower():
            return cat
    return None


def clean(txt):
    txt = re.sub(r"\{c_[a-z]+\}|\{/c\}|\{icon:[^}]*\}|\{u\}|\{/u\}", "", txt or "")
    txt = re.sub(r"\s*\n\s*", " ", txt)
    return re.sub(r"\s{2,}", " ", txt).strip()


def class_tree(d4, cls, rewards, rank_cap):
    kit = CLASSES[cls][0]
    sk = d4.json("SkillKit", kit, "skl")
    if not sk:
        return None
    raw = sk["arNodes"]
    powers, strings = {}, {}

    def power(name):
        if name not in powers:
            powers[name] = d4.json("Power", name, "pow") or {}
            strings[name] = d4.stl("Power_" + name)
        return powers[name], strings[name]

    nodes = []
    for i, n in enumerate(raw):
        rname = (n.get("gbidReward") or {}).get("name")
        kind = {1: "hub", 2: "gate"}.get(n.get("eRootNodeType"), "node")
        e = {"i": i, "x": round(n["vPosition"]["x"] * SCALE, 1), "y": round(n["vPosition"]["y"] * SCALE, 1),
             "lv": n.get("dwNodeRequiredPlayerLevel", 0) or 0}
        if n.get("nExclusiveGroupId", -1) != -1:
            e["g"] = n["nExclusiveGroupId"]
        if kind != "node" or not rname:
            e["t"] = kind if kind != "node" else "gate"
            nodes.append(e)
            continue
        rw = rewards.get(rname) or {}
        pname = (rw.get("snoPower") or {}).get("name")
        pw, st = power(pname) if pname else ({}, {})
        if rw.get("eType") == 0 or (pname and not rw.get("szPowerMod")):
            e.update({"t": "skill", "n": st.get("name") or (pretty(pname) if pname else rname), "cat": category_of(pw),
                      "max": rw.get("dwMaxTalentRanks")})
            ev = Evaluator(power_formulas(pw)) if pw else None
            desc = st.get("desc", "")
            if ev and desc:
                desc, _ = render(re.sub(r"^.*?(?:\{/if\}|\n)(?=[A-Z])", "", desc, count=1, flags=re.S), ev)
            e["d"] = clean(desc)[:400]
        else:
            mod = next((m for m in pw.get("arMods") or [] if m.get("szName") == rw.get("szPowerMod")), None)
            ev = Evaluator(power_formulas(pw)) if pw else None
            name = txt = ""
            if mod:
                mid = mod.get("dwModId")
                name = st.get(f"Mod{mid}_Name", "")
                t = st.get(f"Mod{mid}_Description", "")
                if t and ev:
                    t, _ = render(t, ev)
                txt = clean(t)
            slot = slot_of(rname)
            e.update({"t": "mod", "n": name or SHAPES.get(slot) or slot, "slot": slot,
                      "skill": st.get("name") or (pretty(pname) if pname else None), "d": txt[:400]})
            if e["slot"] in ("A", "B", "C", "D"):
                e["var"] = 1
        nodes.append(e)

    edges = sorted({tuple(sorted((c["nIndexNodeA"], c["nIndexNodeB"]))) for c in sk.get("arConnections") or []})
    adj = {i: set() for i in range(len(raw))}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    for i, n in enumerate(raw):
        for c in n.get("arConnections") or []:
            adj[i].add(c["nIndexNode"])
            adj[c["nIndexNode"]].add(i)

    # Parent links: breadth first out of the hubs, so each node knows the path that opens it.
    hubs = [n["i"] for n in nodes if n["t"] == "hub"]
    parent, q = {h: None for h in hubs}, deque(hubs)
    while q:
        a = q.popleft()
        for b in sorted(adj[a]):
            if b not in parent and nodes[b]["t"] != "hub":
                parent[b] = a
                q.append(b)
    for n in nodes:
        p = parent.get(n["i"])
        if p is not None:
            n["p"] = p
    # Effective level: the highest gate on the path from the hub.
    def req(i, seen=()):
        n = nodes[i]
        p = n.get("p")
        return max(n["lv"], req(p, seen + (i,)) if p is not None and p not in seen else 0)
    for n in nodes:
        n["req"] = req(n["i"])
    # Name skills on mods and hub categories from their skills.
    for n in nodes:
        if n["t"] == "hub":
            cats = [nodes[b].get("cat") for b in adj[n["i"]] if nodes[b]["t"] == "skill" and nodes[b].get("cat")]
            n["n"] = max(set(cats), key=cats.count) if cats else "Skills"
        if n["t"] == "gate":
            kids = [nodes[b] for b in adj[n["i"]] if nodes[b]["t"] == "mod"]
            if kids:
                n["skill"] = kids[0].get("skill")
                n["choice"] = "variant" if any(k.get("var") for k in kids) else "upgrade"
    for n in nodes:
        if n["t"] == "mod" and "skill" not in n:
            g = nodes[n["p"]] if "p" in n else {}
            n["skill"] = g.get("skill")
    xs = [n["x"] for n in nodes]
    ys = [n["y"] for n in nodes]
    return {
        "class": cls,
        "bounds": [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)],
        "nodes": [{k: v for k, v in n.items() if k not in ("i",) and v not in (None, "")} for n in nodes],
        "edges": [list(e) for e in edges if nodes[e[0]]["t"] != "hub" or nodes[e[1]]["t"] != "hub"],
        "hub_edges": [list(e) for e in edges if nodes[e[0]]["t"] == "hub" and nodes[e[1]]["t"] == "hub"],
        "rank_cap": rank_cap,
        "points": POINTS_RULE,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("d4data")
    ap.add_argument("--out", default=str(ROOT / "skill" / "assets" / "skilltree"))
    ap.add_argument("--class", dest="only", action="append")
    a = ap.parse_args()
    d4 = D4(a.d4data)
    gb = d4.meta / "GameBalance"
    rewards = {e["tHeader"]["szName"]: e for e in load(gb / "SkillTreeRewards.gam.json")["ptData"][0]["tEntries"]}
    xp = load(gb / "ExperienceTable.gam.json")["ptData"][0]["tEntries"]
    # The XP table repeats its last step past the level cap.
    max_level = next((i for i in range(1, len(xp)) if xp[i]["nDeltaXP"] == xp[i - 1]["nDeltaXP"]), len(xp))
    rank_cap = [xp[i]["nMaxSkillLevel"] for i in range(max_level)]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for cls in CLASSES:
        if a.only and cls not in a.only:
            continue
        t = class_tree(d4, cls, rewards, rank_cap)
        if not t:
            print(f"{cls}: no SkillKit, skipped")
            continue
        t = {"patch": d4.build, "generated": dt.date.today().isoformat(), "max_level": max_level,
             "source": "DiabloTools/d4data (Diablo IV game files)",
             "copyright": "Skill tree layout, names and tooltips are Diablo IV game data (c) Blizzard Entertainment. "
                          "Credited; not covered by the Sanctuary Architect licence.", **t}
        p = out / f"{cls.lower()}.json"
        p.write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        kinds = {}
        for n in t["nodes"]:
            kinds[n["t"]] = kinds.get(n["t"], 0) + 1
        unnamed = sum(1 for n in t["nodes"] if n["t"] == "mod" and n["n"] == n.get("slot"))
        print(f"{cls}: {kinds} unnamed mods={unnamed} -> {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")


if __name__ == "__main__":
    main()
