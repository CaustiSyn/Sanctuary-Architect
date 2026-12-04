#!/usr/bin/env python3
"""Build skill/assets/warplans.json (the War Plans point trees) from d4data.

War Plans (Lord of Hatred) have nine point trees, each a GenericSkillTree in the game files:
War Plan Tactics (Warplans_General), the seasonal tree (Warplans_Seasonal_General, Tyrael's
Boons in Season 16) and one tree per activity (Helltide, Nightmare Dungeons, The Pit,
Undercity, Lair Bosses, Infernal Hordes, Tree of Whispers).

Inputs (a sparse checkout of https://github.com/DiabloTools/d4data is enough):
    json/base/meta/SkillKit/Warplans_*.skl.json          node positions, links, exclusive groups
    json/base/meta/GameBalance/{Warplans_,}SkillTreeRewards.gam.json   node -> power, max rank
    json/base/meta/Reputation/Warplans_*.rep.json        levels and points per level
    json/base/meta/Power/<power>.pow.json                 per-rank formulas (sLevel = rank)
    json/enUS_Text/meta/StringList/Power_<power>.stl.json and Reputation_Warplans_*.stl.json

    git sparse-checkout set --no-cone '/json/base/meta/SkillKit/Warplans_*' \
      '/json/base/meta/GameBalance/*SkillTreeRewards.gam.json' '/json/base/meta/Reputation/Warplans_*' \
      '/json/base/meta/Power/Warplans_*' '/json/enUS_Text/meta/StringList/Power_Warplans_*' \
      '/json/enUS_Text/meta/StringList/Reputation_Warplans_*'

Usage:
    python tools/warplans_from_d4data.py /path/to/d4data [--out skill/assets/warplans.json]

Node icons are not in the game JSON. skill/assets/icons/warplans/ holds icons cut from
in-game screenshots of every War Plans tab (tools/warplans_icons_from_screenshots.py;
Blizzard art, see LICENSE). Run that first, then this, which links the icons that exist.
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from theorycraft.formula import Evaluator  # noqa: E402

# Tab order follows the in-game War Plans screen: Tactics first, the seasonal tree last.
TREES = [
    ("General", "tactics", "War Plan Tactics"),
    ("Helltide", "helltide", "Helltide"),
    ("NightmareDungeons", "nmd", "Nightmare Dungeons"),
    ("Pit", "pit", "The Pit"),
    ("Undercity", "undercity", "Undercity"),
    ("BossLair", "lair", "Lair Bosses"),
    ("InfernalHordes", "hordes", "Infernal Hordes"),
    ("Whispers", "whispers", "Tree of Whispers"),
    ("Seasonal_General", "seasonal", "Tyrael's Boons"),
]
# Tactics node that stands for each activity tree (its icon doubles as the tab icon).
TAB_ICON = {"helltide": "general_activity_helltide", "nmd": "general_activity_nmd", "pit": "general_activity_pit",
            "undercity": "general_activity_undercity", "lair": "general_activity_lairboss",
            "hordes": "general_activity_ih", "whispers": "whispers_root", "tactics": "general_root",
            "seasonal": "seasonal_general_root"}
# The in-game screens are wider than tall: x and y scale differently (fitted on screenshots).
SX, SY = 0.1257, 0.2365
ICONS = Path(__file__).resolve().parent.parent / "skill" / "assets" / "icons" / "warplans"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def strings(root, name):
    p = root / "json" / "enUS_Text" / "meta" / "StringList" / f"{name}.stl.json"
    if not p.exists():
        return {}
    return {s["szLabel"]: s["szText"] for s in load(p)["arStrings"]}


def tooltip(template, sfs, rank):
    """Fill a node tooltip at one rank. sLevel is the node's rank in these powers."""
    ev = Evaluator(dict(sfs), resolver=lambda n: rank if n == "sLevel" else 0, strict=False)

    def val(name):
        v = ev.evaluate(name)
        return v if v is not None else 0

    s = template or ""
    for _ in range(4):  # nested {if:SF_n}...{/if}
        s2 = re.sub(r"\{if:(SF_\d+)\}((?:(?!\{if:).)*?)\{/if\}", lambda m: m.group(2) if val(m.group(1)) else "", s, flags=re.S)
        if s2 == s:
            break
        s = s2

    def num(m):
        v = val(m.group(1))
        return str(int(v)) if float(v).is_integer() else f"{v:.1f}".rstrip("0").rstrip(".")
    s = re.sub(r"\{(SF_\d+)\}", num, s)
    # [SF_1|1%|] = value with a format spec: a digit is decimals, the rest a suffix
    s = re.sub(r"\[(SF_\d+)\|(\d?)([^|\]]*)\|[^\]]*\]", lambda m: (lambda v: (f"{v:.{int(m.group(2))}f}".rstrip("0").rstrip(".") if m.group(2) else (str(int(v)) if float(v).is_integer() else f"{v:.1f}")) + m.group(3))(val(m.group(1))), s)
    s = re.sub(r"\{icon:[^}]*\}", "", s)
    s = re.sub(r"\{/?c(?:_[A-Za-z]+)?\}", "", s)
    s = re.sub(r"\{[^{}]*\}", "", s)
    s = re.sub(r"[ \t]*\n[ \t]*", " ", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("d4data")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "skill" / "assets" / "warplans.json"))
    a = ap.parse_args()
    root = Path(a.d4data)
    meta = root / "json" / "base" / "meta"
    rewards = {}
    for f in ("SkillTreeRewards", "Warplans_SkillTreeRewards"):
        for e in load(meta / "GameBalance" / f"{f}.gam.json")["ptData"][0]["tEntries"]:
            rewards[e["tHeader"]["szName"]] = e
    trees = []
    for code, tid, fallback in TREES:
        kit = load(meta / "SkillKit" / f"Warplans_{code}.skl.json")
        rep = load(meta / "Reputation" / f"Warplans_{code}.rep.json")
        rep_s = strings(root, f"Reputation_Warplans_{code}")
        levels = []
        for lv in rep["arReputationLevelList"]:
            pts = sum(r.get("dwAmount", 0) for r in lv["arRewards"] if r.get("eRewardType") == 5)
            levels.append([lv["dwReputationRequired"], pts])
        nodes, edges = [], set()
        for i, n in enumerate(kit["arNodes"]):
            g = n.get("gbidReward")
            x, y = round(n["vPosition"]["x"] * SX, 1), round(n["vPosition"]["y"] * SY, 1)
            node = {"x": x, "y": y}
            for c in n.get("arConnections") or []:
                edges.add(tuple(sorted((i, c["nIndexNode"]))))
            if not g:
                node["t"] = "root" if n.get("eRootNodeType") == 1 else "hub"
                if node["t"] == "root" and (ICONS / f"{code.lower()}_root.webp").exists():
                    node["icon"] = f"{code.lower()}_root"
                nodes.append(node)
                continue
            key = g["name"]
            e = rewards.get(key)
            power = (e or {}).get("snoPower") or {}
            pname = power.get("name")
            s = strings(root, f"Power_{pname}") if pname else {}
            pw_path = meta / "Power" / f"{pname}.pow.json"
            pw = load(pw_path) if pname and pw_path.exists() else {}
            sfs = {f"SF_{k}": f["tFormula"]["value"] for k, f in enumerate(pw.get("ptScriptFormulas") or [])}
            mx = int((e or {}).get("dwMaxTalentRanks") or 1)
            node.update({"t": "node", "key": key.replace("Warplans_", ""), "n": (s.get("name") or key).strip(), "max": mx})
            ranks = list(range(1, mx + 1)) if mx <= 3 else [1, mx]
            descs = [tooltip(s.get("desc", ""), sfs, r) for r in ranks]
            node["d"] = descs if len(set(descs)) > 1 else descs[:1]
            if mx > 3 and len(set(descs)) > 1:
                node["dr"] = ranks  # which ranks the tooltips in d are for
            if n.get("nExclusiveGroupId", -1) >= 0:
                node["g"] = n["nExclusiveGroupId"]
            short = key.replace("Warplans_", "").lower()
            if (ICONS / f"{short}.webp").exists():
                node["icon"] = short
            # In game, nodes of an exclusive pick-one pair are diamonds, the rest circles
            node["shape"] = "diamond" if node.get("g") is not None else "circle"
            nodes.append(node)
        xs, ys = [n["x"] for n in nodes], [n["y"] for n in nodes]
        name = fallback
        trees.append({
            "id": tid, "code": code, "name": name,
            "currency": rep_s.get("ReputationNameText", ""),
            "how": tooltip(rep_s.get("HowToEarnText", ""), {}, 1),
            "levels": levels,
            "points": sum(p for _, p in levels),
            "icon": TAB_ICON.get(tid),
            "nodes": nodes,
            "edges": sorted([list(e) for e in edges]),
            "bounds": [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)],
        })
    bv = root / "buildVersion.txt"
    out = {
        "_note": "War Plans point trees from Diablo IV game data (DiabloTools/d4data). Generated by "
                 "tools/warplans_from_d4data.py; do not hand-edit. Node names, tooltips and layout are "
                 "Blizzard game data, excluded from this repo's licence.",
        "patch": bv.read_text().strip().split()[0] if bv.exists() else "",
        "generated": dt.date.today().isoformat(),
        "source": "DiabloTools/d4data (Diablo IV game files)",
        "trees": trees,
    }
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {a.out}: " + ", ".join(f"{t['name']} {sum(1 for n in t['nodes'] if n['t']=='node')} nodes / {t['points']} pts" for t in trees))


if __name__ == "__main__":
    main()
