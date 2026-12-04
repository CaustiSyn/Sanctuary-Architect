#!/usr/bin/env python3
"""Fill a guide's Paragon `allocated` masks with a computed route, and pick each board's rotation.

For each board in the guide (order and attach as written) it grows a route from the entry
(start node on board 1, else the gate facing the parent board) over 4-neighbour links, in the
order points are spent: the glyph socket first, then the legendary node, then every rare node
within RADIUS of the socket, then the gates leading to child boards. Inside each group the
closest target is taken next, along a shortest path from the route so far.

Rotation. In game, every board but the Starting Board can be turned in 90 degree steps when it
is attached (before points go into it). Turning a board changes which of its four edge gates is
the way in and which gates lead on to the next boards, so the same key nodes can cost fewer
points. The board's own glyph radius is unchanged (rotation turns the socket with the board).
By default every attached board is tried at 0, 90, 180 and 270 degrees clockwise and the
rotation with the fewest points that still reaches every target wins (ties keep 0, then the
guide's current value). A board's cost only depends on its own rotation (its entry side is set
by `attach.dir`, its exits by its children's `attach.dir`), so boards are optimised one by one.
`--keep-rotation` uses the rotations written in the guide instead.

Each board gets `pathing: {"points": n, "points_unrotated": m}` (points spent on that board,
not counting the start node and the glyph socket, at the chosen rotation and at 0).

This is a computed route, not a creator's exact path: the guide's confidence notes say so.
Board layouts come from skill/assets/paragon/<class>.json.

Usage: python tools/paragon_autopath.py guides/<class>/<slug>.json [--radius 3] [--keep-rotation]
       python tools/paragon_autopath.py --all          (every guide except demo guides)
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
ROTATIONS = (0, 90, 180, 270)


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


def board_targets(cells, legend, radius):
    """Glyph sockets, Legendary nodes and the Rare nodes within `radius` steps of a socket.
    These do not depend on rotation."""
    n = len(cells)
    find = lambda pred: [(r, c) for r in range(n) for c in range(n) if pred(cells[r][c])]
    legendary = find(lambda ch: ch == "L" or (legend.get(ch, {}).get("t") == "legendary"))
    sockets = find(lambda ch: ch == "G")
    rares = []
    for s in sockets:
        far = bfs(cells, [s], n)
        for (r, c) in far:
            d, p = 0, (r, c)
            while far[p] is not None:
                p = far[p]; d += 1
            if d <= radius and legend.get(cells[r][c], {}).get("t") == "rare" and (r, c) not in rares:
                rares.append((r, c))
    return sockets, legendary, rares


def route(cells, legend, rot, entry_dir, child_dirs, radius=3, first=False):
    """Route one board at clockwise rotation `rot`. `entry_dir` is the board's own attach.dir
    (the side of its parent it sits on), `child_dirs` the attach.dir of every board hanging off
    it. Returns (tree, missed, points) where points leaves out the start node and glyph sockets."""
    n = len(cells)
    if first:
        start = [(r, c) for r in range(n) for c in range(n) if cells[r][c] == "O"][0]
    else:
        start = gate_cell(unrotated_side(OPP[entry_dir], rot), n)
    sockets, legendary, rares = board_targets(cells, legend, radius)
    gates = [gate_cell(unrotated_side(d, rot), n) for d in child_dirs]
    tree, missed = connect(cells, start, [sockets, legendary, rares, gates])
    points = sum(1 for (r, c) in tree if cells[r][c] not in ("O", "G"))
    return tree, missed, points


def best_rotation(cells, legend, entry_dir, child_dirs, radius=3, first=False, current=0):
    """Try every rotation; fewest missed targets, then fewest points, then 0, then `current`."""
    if first:
        return 0, route(cells, legend, 0, entry_dir, child_dirs, radius, first=True)
    res = {rot: route(cells, legend, rot, entry_dir, child_dirs, radius) for rot in ROTATIONS}
    rot = min(ROTATIONS, key=lambda k: (len(res[k][1]), res[k][2], k != 0, k != current, k))
    return rot, res[rot]


def autopath(g, radius=3, keep_rotation=False, log=print):
    cls = g["meta"]["class"].lower()
    lib_path = ROOT / "skill" / "assets" / "paragon" / f"{cls}.json"
    lib = json.loads(lib_path.read_text(encoding="utf-8"))["boards"] if lib_path.exists() else {}
    boards = g["paragon"]["boards"]
    summary = []
    for i, b in enumerate(boards):
        lay = b.get("layout") or lib.get(b["board"])
        if not lay:
            log(f"SKIP : {b['board']} has no layout"); continue
        cells = lay["cells"]; legend = lay.get("legend") or {}; n = len(cells)
        ord_ = b.get("order", i + 1)
        first = i == 0
        entry = None if first else (b.get("attach") or {}).get("dir", "N")
        kids = [(c.get("attach") or {}).get("dir", "N") for c in boards
                if isinstance(c.get("attach"), dict) and c["attach"].get("to") == ord_ and c is not b]
        old = b.get("rotation") or 0
        if first or keep_rotation:
            rot = 0 if first else old
            tree, missed, pts = route(cells, legend, rot, entry, kids, radius, first)
        else:
            rot, (tree, missed, pts) = best_rotation(cells, legend, entry, kids, radius, first, old)
        base = route(cells, legend, 0, entry, kids, radius, first)[2]
        b["rotation"] = rot
        b["allocated"] = ["".join("#" if (r, c) in tree else "." for c in range(n)) for r in range(n)]
        b["pathing"] = {"points": pts, "points_unrotated": base}
        summary.append((b["board"], old, rot, base, pts))
        log(f"OK   : {b['board']}: {rot}° {pts} pts (0°: {base})" + (f", {len(missed)} target(s) unreachable" if missed else ""))
    g.setdefault("confidence_notes", [])
    note = ("Paragon routes are computed (shortest connection to each legendary node, glyph socket and the rare "
            "nodes in glyph range, with each board turned to the rotation that needs the fewest points), not copied "
            "from a creator's planner. Board layouts are Blizzard game data via d4data.")
    g["confidence_notes"] = [c for c in g["confidence_notes"] if not ("paragon" in c.lower() and "routes are computed" in c.lower())] + [note]
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("guide", nargs="*")
    ap.add_argument("--all", action="store_true", help="every guide under guides/ (demo guides are skipped)")
    ap.add_argument("--radius", type=int, default=3, help="take rare nodes within this many steps of the glyph socket")
    ap.add_argument("--keep-rotation", action="store_true", help="use the rotations written in the guide")
    a = ap.parse_args()
    paths = [Path(p) for p in a.guide]
    if a.all:
        paths += sorted(p for p in (ROOT / "guides").glob("*/*.json"))
    for gp in paths:
        g = json.loads(gp.read_text(encoding="utf-8"))
        if not (g.get("paragon") or {}).get("boards"):
            continue
        if a.all and (g.get("meta") or {}).get("demo"):
            print(f"SKIP : {gp.name} (demo guide)"); continue
        print(f"== {gp}")
        autopath(g, a.radius, a.keep_rotation)
        gp.write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
