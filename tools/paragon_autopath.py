#!/usr/bin/env python3
"""Fill a guide's Paragon `allocated` masks with a computed route.

For each board in the guide (order, attach and rotation as written) it grows a route from the
entry (start node on board 1, else the gate facing the parent board) over 4-neighbour links,
in the order points are spent: the glyph socket first, then the legendary node, then every
rare node within RADIUS of the socket, then the gates leading to child boards. Inside each
group the closest target is taken next, along a shortest path from the route so far.

This is a computed route, not a creator's exact path: the guide's confidence notes say so.
Board layouts come from skill/assets/paragon/<class>.json.

Usage: python tools/paragon_autopath.py guides/<class>/<slug>.json [--radius 3] [--extra-rares 0]
Then re-render: python skill/scripts/render_build.py --all .
"""
import argparse
import json
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDES = ["N", "E", "S", "W"]
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
EMPTY = ". "


def gate_cell(side, n):
    m = n // 2
    return {"N": (0, m), "S": (n - 1, m), "W": (m, 0), "E": (m, n - 1)}[side]


def unrotated_side(side, rot):
    """The side of the unrotated layout that ends up facing `side` after a clockwise `rot`."""
    return SIDES[(SIDES.index(side) - (rot // 90)) % 4]


def bfs(cells, sources, n):
    prev = {s: None for s in sources}
    q = deque(sources)
    while q:
        r, c = q.popleft()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < n and 0 <= nc < n and (nr, nc) not in prev and cells[nr][nc] not in EMPTY:
                prev[(nr, nc)] = (r, c)
                q.append((nr, nc))
    return prev


def connect(cells, start, tiers):
    """Grow the route from `start` the way points are spent: every target of the first tier
    (glyph sockets), then the next (Legendary nodes, then Rare nodes, then gates), always the
    closest remaining target of the current tier next, along a shortest path from what is
    already taken. A flat list of targets counts as one tier."""
    if tiers and not isinstance(tiers[0], list):
        tiers = [tiers]
    n = len(cells)
    tree = {start}
    missed = []
    for targets in tiers:
        todo = [t for t in targets if t not in tree]
        while todo:
            prev = bfs(cells, list(tree), n)
            reach = [t for t in todo if t in prev]
            if not reach:
                break

            def dist(t):
                d = 0
                while prev[t] is not None:
                    t = prev[t]; d += 1
                return d
            t = min(reach, key=dist)
            todo.remove(t)
            while t is not None and t not in tree:
                tree.add(t); t = prev[t]
            todo = [x for x in todo if x not in tree]
        missed += todo
    return tree, missed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("guide")
    ap.add_argument("--radius", type=int, default=3, help="take rare nodes within this many steps of the glyph socket")
    a = ap.parse_args()
    gp = Path(a.guide)
    g = json.loads(gp.read_text(encoding="utf-8"))
    cls = g["meta"]["class"].lower()
    lib = json.loads((ROOT / "skill" / "assets" / "paragon" / f"{cls}.json").read_text(encoding="utf-8"))["boards"]
    boards = g["paragon"]["boards"]
    by_order = {b.get("order", i + 1): b for i, b in enumerate(boards)}
    for i, b in enumerate(boards):
        lay = b.get("layout") or lib.get(b["board"])
        if not lay:
            print(f"SKIP : {b['board']} has no layout"); continue
        cells = lay["cells"]; legend = lay.get("legend") or {}; n = len(cells)
        rot = b.get("rotation") or 0
        find = lambda pred: [(r, c) for r in range(n) for c in range(n) if pred(cells[r][c])]
        if i == 0:
            start = find(lambda ch: ch == "O")[0]
        else:
            side = OPP[b["attach"]["dir"]]
            start = gate_cell(unrotated_side(side, rot), n)
        legendary = find(lambda ch: ch == "L" or (legend.get(ch, {}).get("t") == "legendary"))
        sockets = find(lambda ch: ch == "G")
        rares, gates = [], []
        for s in sockets:
            far = bfs(cells, [s], n)
            for (r, c) in far:
                d, p = 0, (r, c)
                while far[p] is not None:
                    p = far[p]; d += 1
                if d <= a.radius and legend.get(cells[r][c], {}).get("t") == "rare" and (r, c) not in rares:
                    rares.append((r, c))
        for child in boards:
            at = child.get("attach") or {}
            if at.get("to") == b.get("order", i + 1):
                gates.append(gate_cell(unrotated_side(at["dir"], rot), n))
        tree, missed = connect(cells, start, [sockets, legendary, rares, gates])
        b["allocated"] = ["".join("#" if (r, c) in tree else "." for c in range(n)) for r in range(n)]
        print(f"OK   : {b['board']}: {len(tree)} nodes" + (f", {len(missed)} target(s) unreachable" if missed else ""))
    g.setdefault("confidence_notes", [])
    note = ("Paragon routes are computed (shortest connection to each legendary node, glyph socket and the rare "
            "nodes in glyph range), not copied from a creator's planner. Board layouts are Blizzard game data via d4data.")
    if note not in g["confidence_notes"]:
        g["confidence_notes"] = [c for c in g["confidence_notes"] if "paragon" not in c.lower() or "path" not in c.lower()] + [note]
    gp.write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
