#!/usr/bin/env python3
"""War Plans point plan for a guide: which node to take, in what order, to what rank.

The trees (nodes, links, exclusive groups, ranks, points per level) come from game data in
skill/assets/warplans.json (tools/warplans_from_d4data.py). The recommended plans live in
skill/assets/warplans-plans.json, keyed by tree and build focus (meta.purpose); a guide can
replace any tree's plan with its own list under `war_plans.<tree id>` (see build-schema.md).

    python skill/scripts/warplans_plan.py guide.json     # print the plan and any problems

Rules checked for every plan (the in-game ones):
  * a node is taken only if it touches the tree's root or a node taken before it;
  * one node per exclusive group (`g`);
  * no node above its max rank, and no more points than the tree ever grants.

Tree level -> points: `levels` is one [xp, points] row per tree level from the game's
Reputation data, so level L grants the sum of the first L rows' points (Tyrael's Boons:
1 per level, levels 25 and 26 grant 4 each, 132 at level 126). The page has a level slider per
tree and spends that many points down the plan, point by point. Points the guide's own plan
leaves unspent (a leveling plan stops at the hand-off) carry on with the tree's default plan
as "extra" steps, so every level up to the cap has a recommended point.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREES = ROOT / "assets" / "warplans.json"
PLANS = ROOT / "assets" / "warplans-plans.json"
ICONS = ROOT / "assets" / "icons" / "warplans"

STAGES = {"leveling": [("starter", "Starter"), ("legendary", "Legendary"), ("transition", "Transition")],
          "endgame": [("starter", "Starter"), ("mid", "Mid Game"), ("final", "Endgame Final")]}
# Plans use either vocabulary; map to the guide's own.
STAGE_MAP = {"leveling": {"mid": "legendary", "final": "transition"},
             "endgame": {"legendary": "mid", "transition": "final"}}
PURPOSES = ["Overall", "Speedfarming", "Bossing", "Endgame Push", "Leveling"]


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else None


def load_trees():
    return _load(TREES)


def load_plans():
    return _load(PLANS) or {"trees": {}, "focus": {}}


def purpose_key(data):
    p = str((data.get("meta") or {}).get("purpose", "")).strip().lower()
    if p.startswith("level"):
        return "Leveling"
    for k in PURPOSES:
        if p == k.lower() or k.lower().split()[-1] in p:
            return k
    if "push" in p or "pit" in p:
        return "Endgame Push"
    if "farm" in p:
        return "Speedfarming"
    if "boss" in p:
        return "Bossing"
    return "Overall"


def guide_kind(data):
    return "leveling" if purpose_key(data) == "Leveling" else "endgame"


def _pick(table, key, kind):
    """The plan for this focus, else the leveling/endgame default."""
    if not table:
        return None
    if key in table:
        return table[key]
    if kind == "leveling" and "Leveling" in table:
        return table["Leveling"]
    return table.get("default") or table.get("Overall")


def resolve_tree(tree, steps, kind):
    """Turn plan steps into ordered rank-ups on `tree`. Returns (rows, errors)."""
    nodes = tree["nodes"]
    by_name = {}
    for i, n in enumerate(nodes):
        if n.get("t") == "node":
            by_name.setdefault(n["n"].strip().lower(), i)
    adj = {i: set() for i in range(len(nodes))}
    for a, b in tree["edges"]:
        adj[a].add(b)
        adj[b].add(a)
    roots = {i for i, n in enumerate(nodes) if n.get("t") == "root"}
    # Hubs are free waypoints: they count as taken once the root reaches them.
    lit = set(roots)
    grow = True
    while grow:
        grow = False
        for i, n in enumerate(nodes):
            if n.get("t") == "hub" and i not in lit and adj[i] & lit:
                lit.add(i)
                grow = True
    rank, groups, rows, errors, spent = {}, {}, [], [], 0
    valid = {k for k, _ in STAGES[kind]}
    first = STAGES[kind][0][0]
    for s in steps or []:
        name = str(s.get("node", "")).strip()
        i = by_name.get(name.lower())
        if i is None:
            errors.append(f"{tree['name']}: no node named '{name}'")
            continue
        n = nodes[i]
        to = int(s.get("to", rank.get(i, 0) + 1))
        frm = rank.get(i, 0)
        if to <= frm:
            errors.append(f"{tree['name']}: '{n['n']}' is already rank {frm} (step asks for {to})")
            continue
        if to > n.get("max", 1):
            errors.append(f"{tree['name']}: '{n['n']}' goes to rank {to} but its max is {n.get('max', 1)}")
            to = n.get("max", 1)
        if frm == 0 and not (adj[i] & lit):
            errors.append(f"{tree['name']}: '{n['n']}' is not connected to anything taken before it")
        g = n.get("g")
        if g is not None and frm == 0:
            if g in groups and groups[g] != i:
                errors.append(f"{tree['name']}: '{n['n']}' and '{nodes[groups[g]]['n']}' are exclusive (pick one)")
            groups[g] = i
        stage = str(s.get("stage") or first)
        stage = STAGE_MAP[kind].get(stage, stage)
        if stage not in valid:
            errors.append(f"{tree['name']}: '{n['n']}' has unknown stage '{s.get('stage')}'")
            stage = first
        rank[i] = to
        lit.add(i)
        spent += to - frm
        rows.append({"node": i, "name": n["n"], "from": frm, "to": to, "max": n.get("max", 1),
                     "stage": stage, "why": s.get("why", ""), "spent": spent, "level": tree_level(tree, spent)})
    if spent > tree.get("points", 0):
        errors.append(f"{tree['name']}: plan spends {spent} points but the tree only grants {tree.get('points')}")
    # stages must not go backwards (a later step in an earlier stage reads wrong on the page)
    order = [k for k, _ in STAGES[kind]]
    hi = 0
    for r in rows:
        k = order.index(r["stage"])
        if k < hi:
            errors.append(f"{tree['name']}: '{r['name']}' (stage {r['stage']}) comes after a later-stage step")
        hi = max(hi, k)
    return rows, errors


def points_at(tree, level):
    """Points a tree has granted by tree `level` (0 = none)."""
    return sum(p for _, p in (tree.get("levels") or [])[:max(0, int(level))])


def fill_rest(tree, rows, steps):
    """Extra rows past the guide's plan: replay `steps` (the tree's default plan), skipping
    picks the guide already made or can't make (other half of an exclusive pair, not
    connected yet), each node straight to its target rank, until the tree's points run out."""
    nodes, budget = tree["nodes"], tree.get("points", 0)
    spent = rows[-1]["spent"] if rows else 0
    if spent >= budget:
        return []
    by_name = {n["n"].strip().lower(): i for i, n in enumerate(nodes) if n.get("t") == "node"}
    adj = {i: set() for i in range(len(nodes))}
    for a, b in tree["edges"]:
        adj[a].add(b)
        adj[b].add(a)
    lit = {i for i, n in enumerate(nodes) if n.get("t") == "root"}
    grow = True
    while grow:
        grow = False
        for i, n in enumerate(nodes):
            if n.get("t") == "hub" and i not in lit and adj[i] & lit:
                lit.add(i)
                grow = True
    rank, groups = {}, {}
    for r in rows:
        rank[r["node"]] = r["to"]
        lit.add(r["node"])
        g = nodes[r["node"]].get("g")
        if g is not None:
            groups[g] = r["node"]
    stage = rows[-1]["stage"] if rows else None
    todo = [s for s in steps or [] if str(s.get("node", "")).strip().lower() in by_name]
    out, progress = [], True
    while todo and progress and spent < budget:
        progress = False
        for s in list(todo):
            i = by_name[s["node"].strip().lower()]
            n, frm = nodes[i], rank.get(i, 0)
            to = min(int(s.get("to", 1)), n.get("max", 1))
            g = n.get("g")
            if to <= frm or (g is not None and groups.get(g, i) != i):
                todo.remove(s)
                continue
            if frm == 0 and not (adj[i] & lit):
                continue  # may connect once a later default step is taken
            todo.remove(s)
            to = min(to, frm + budget - spent)
            spent += to - frm
            rank[i] = to
            lit.add(i)
            if g is not None:
                groups[g] = i
            out.append({"node": i, "name": n["n"], "from": frm, "to": to, "max": n.get("max", 1),
                        "stage": stage or str(s.get("stage") or "starter"), "why": s.get("why", ""),
                        "spent": spent, "level": tree_level(tree, spent), "extra": True})
            progress = True
            if spent >= budget:
                break
    return out


def tree_level(tree, spent):
    """Tree level that grants the `spent`-th point (levels = [[xp needed, points], ...])."""
    total = 0
    for k, (_, pts) in enumerate(tree.get("levels") or [], start=1):
        total += pts
        if total >= spent:
            return k
    return len(tree.get("levels") or [])


def plan(data, trees=None, plans=None):
    """Return (payload, errors). payload is None when the tree data is missing."""
    trees = trees or load_trees()
    if not trees:
        return None, []
    plans = plans or load_plans()
    key, kind = purpose_key(data), guide_kind(data)
    own = data.get("war_plans") or {}
    focus = own.get("focus") or (plans.get("focus") or {}).get(key) or []
    out, errors = [], []
    for t in trees["trees"]:
        steps = own.get(t["id"])
        if steps is None:
            steps = _pick((plans.get("trees") or {}).get(t["id"]), key, kind)
        rows, errs = resolve_tree(t, steps or [], kind)
        errors += errs
        planned = rows[-1]["spent"] if rows else 0
        if not errs:
            table = (plans.get("trees") or {}).get(t["id"]) or {}
            rows = rows + fill_rest(t, rows, table.get("default") or table.get("Overall"))
        out.append({**{k: t[k] for k in ("id", "name", "currency", "how", "levels", "points", "nodes", "edges", "bounds")},
                    "icon": t.get("icon"), "steps": rows, "spent": planned,
                    "own": t["id"] in own})
    rank = {tid: k for k, tid in enumerate(focus)}
    fixed = [t for t in out if t["id"] == "tactics"] + [t for t in out if t["id"] == "seasonal"]
    acts = sorted([t for t in out if t["id"] not in ("tactics", "seasonal")], key=lambda t: rank.get(t["id"], 99))
    return {"patch": trees.get("patch", ""), "kind": kind, "purpose": key, "stages": STAGES[kind],
            "focus": focus[:3], "trees": fixed + acts, "notes": own.get("notes") or []}, errors


def icons(payload, uri):
    """name -> data URI for every node icon the payload uses (uri(Path) -> str)."""
    names = set()
    for t in payload["trees"]:
        if t.get("icon"):
            names.add(t["icon"])
        for n in t["nodes"]:
            if n.get("icon"):
                names.add(n["icon"])
    return {k: uri(ICONS / f"{k}.webp") for k in sorted(names) if (ICONS / f"{k}.webp").exists()}


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    p, errs = plan(data)
    for t in p["trees"]:
        print(f"== {t['name']} ({t['spent']}/{t['points']} points)")
        for r in t["steps"]:
            print(f"  {r['spent']:>3}  lv {r['level']:>3}  {r['name']:<28} {r['from']}->{r['to']}/{r['max']}  {r['stage']}"
                  + ("  (extra, past the plan)" if r.get("extra") else ""))
    for e in errs:
        print("ERROR:", e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
