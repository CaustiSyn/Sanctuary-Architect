#!/usr/bin/env python3
"""Level-by-level skill tree plan for a guide, on the real in-game tree.

The tree layout lives in assets/skilltree/<class>.json (generated from game data by
tools/skilltree_from_d4data.py). A guide says which skills and modifiers it takes in
skills.allocation (and, for leveling guides, optionally in skills.level_plan). This module
turns that into one entry per skill point, with the level it is spent at and the tree node it
goes into, so the guide page can light the tree up for any character level.

Rules (see `points` in the tree file): one point per level from level 2; unlocking a skill and
each modifier node cost one point; a node can only be taken once the character level reaches
its gate (the cluster, the branch and the node's own level, whichever is highest); one pick per
exclusive group (one of each modifier pair, one variant, one Ultimate).

Order: the guide's skills in allocation order. The first two skills are unlocked first (the
generator and the main skill on a leveling guide; the two most important skills otherwise),
then each skill's modifiers as soon as their gates open, then the remaining skills.

A guide can override all of this with skills.tree_plan ([{level, skill, pick}]), which is used
as written (only resolved to tree nodes).

Usage:
    python skilltree_plan.py guide.json        # print the plan and any names that did not match
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE_DIR = ROOT / "assets" / "skilltree"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower().replace("’", "'"))


def strip_tokens(s):
    return re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(s or ""))


def load_tree(cls):
    f = TREE_DIR / f"{re.sub(r'[^a-z0-9]+', '-', str(cls).lower()).strip('-')}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def mod_names(text):
    """'Fortify (6) / Fury Cost Reduction (10) / Variant: Flurry (15), swapped ...' -> names."""
    out = []
    for part in re.split(r"\s*/\s*|\s*;\s*|\s+\+\s+", strip_tokens(text)):
        part = re.split(r",| then | swapped | or ", part)[0]
        part = re.sub(r"\(.*?\)", "", part)
        part = re.sub(r"^\s*(variant|modifier|upgrade|mod)\s*:\s*", "", part, flags=re.I)
        part = part.strip(" .-")
        if part:
            out.append(part)
    return out


class Tree:
    def __init__(self, data):
        self.d = data
        self.nodes = data["nodes"]
        self.skills = {norm(n["n"]): i for i, n in enumerate(self.nodes) if n["t"] == "skill"}

    def skill(self, name):
        k = norm(strip_tokens(name))
        if k in self.skills:
            return self.skills[k]
        for key, i in self.skills.items():  # "Rallying Cry" vs "Rallying Cry (Booming)"
            if key and (k.startswith(key) or key.startswith(k)) and min(len(k), len(key)) >= 4:
                return i
        return None

    def mods_of(self, si):
        name = self.nodes[si]["n"]
        return [i for i, n in enumerate(self.nodes) if n["t"] == "mod" and n.get("skill") == name]

    def mod(self, si, name):
        k = norm(name)
        cands = self.mods_of(si)
        for i in cands:
            if norm(self.nodes[i]["n"]) == k:
                return i
        sk = norm(self.nodes[si]["n"])
        for i in cands:  # "Enhanced Ground Stomp" -> "Ground Stomp" mod names drop the skill
            nn = norm(self.nodes[i]["n"])
            if nn and (nn in k or k in nn) and min(len(nn), len(k)) >= 4:
                return i
            if k.replace(sk, "") and norm(self.nodes[i]["n"]).replace(sk, "") == k.replace(sk, ""):
                return i
        return None


def _targets(guide, T):
    """[(skill node, [mod nodes])] in priority order, plus names that did not match."""
    s = guide.get("skills") or {}
    seen, out, missing = set(), [], []
    rows = [(a.get("skill"), a.get("modifiers") or a.get("upgrades") or "") for a in s.get("allocation") or []]
    for b in s.get("bar") or []:
        rows.append((b.get("name"), ""))
    for p in s.get("level_plan") or []:  # leveling guides: picks named per point
        pick = strip_tokens(p.get("pick") or "")
        rows.append((p.get("skill"), "" if re.match(r"(?i)unlock|rank", pick) else pick))
    by_skill = {}
    for sk, mods in rows:
        si = T.skill(sk) if sk else None
        if si is None:
            if sk:
                missing.append(f"skill '{strip_tokens(sk)}'")
            continue
        if si not in seen:
            seen.add(si)
            by_skill[si] = []
            out.append(si)
        for m in mod_names(mods):
            mi = T.mod(si, m)
            if mi is None:
                missing.append(f"'{m}' ({T.nodes[si]['n']}) is not on the current tree")
            elif mi not in by_skill[si]:
                by_skill[si].append(mi)
    return [(si, by_skill[si]) for si in out], missing


def plan(guide, tree_data):
    """Returns (entries, missing). Each entry: {level, node, skill, pick}."""
    T = Tree(tree_data)
    rule = tree_data.get("points") or {}
    first = int(rule.get("first_level", 2))
    per = int(rule.get("per_level", 1))
    max_level = int(tree_data.get("max_level", 70))
    explicit = (guide.get("skills") or {}).get("tree_plan")
    if explicit:
        return _resolve_explicit(explicit, T)
    targets, missing = _targets(guide, T)
    steps = []
    for k, (si, mods) in enumerate(targets):
        steps.append(("unlock", si, k if k < 2 else 2 * k))
        for mi in mods:
            steps.append(("mod", mi, 2 * k + 1))
    steps.sort(key=lambda s: s[2])
    taken, groups, entries, bank = set(), set(), [], 0
    for level in range(first, max_level + 1):
        bank += per
        while bank > 0:
            pick = None
            for kind, ni, _ in steps:
                n = T.nodes[ni]
                if ni in taken or n.get("req", 0) > level:
                    continue
                if n.get("g") is not None and n["g"] in groups:
                    continue
                if kind == "mod":
                    si = T.skill(n.get("skill"))
                    if si not in taken:
                        continue
                pick = (kind, ni)
                break
            if not pick:
                break
            kind, ni = pick
            n = T.nodes[ni]
            taken.add(ni)
            if n.get("g") is not None:
                groups.add(n["g"])
            bank -= 1
            entries.append({"level": level, "node": ni, "skill": n["n"] if kind == "unlock" else n.get("skill"),
                            "pick": "Unlock" if kind == "unlock" else
                                    ("Variant: " if n.get("var") else "Modifier: ") + n["n"]})
        if len(taken) == len(steps):
            break
    skipped = [T.nodes[ni] for _, ni, _ in steps if ni not in taken]
    for n in skipped:
        missing.append(f"'{n['n']}' ({n.get('skill') or n['n']}) skipped: it shares a pick-one choice with an earlier pick")
    return entries, missing


def _resolve_explicit(rows, T):
    out, missing = [], []
    for r in rows:
        si = T.skill(r.get("skill"))
        if si is None:
            missing.append(f"skill '{r.get('skill')}'")
            continue
        pick = strip_tokens(r.get("pick") or "Unlock")
        if re.match(r"(?i)unlock", pick):
            ni = si
        else:
            names = mod_names(pick)
            ni = T.mod(si, names[0]) if names else None
            if ni is None:
                missing.append(f"'{pick}' ({T.nodes[si]['n']}) is not on the current tree")
                continue
        out.append({"level": int(r.get("level") or 1), "node": ni, "skill": T.nodes[si]["n"], "pick": pick,
                    **({"note": r["note"]} if r.get("note") else {})})
    out.sort(key=lambda e: e["level"])
    return out, missing


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    g = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    t = load_tree(g["meta"]["class"])
    if not t:
        print(f"no tree for {g['meta']['class']}")
        sys.exit(1)
    entries, missing = plan(g, t)
    for e in entries:
        print(f"L{e['level']:>2}  {e['skill']:<24} {e['pick']}")
    for m in missing:
        print("WARN :", m)


if __name__ == "__main__":
    main()
