#!/usr/bin/env python3
"""Fill a guide's Paragon `allocated` masks with the cheapest route, and lay out the boards.

What a route must reach on each board (its "key nodes"):
  * the glyph socket and every Legendary node;
  * every Rare node within the glyph radius of the socket (Manhattan distance on the grid). The radius
    follows the glyph's level (data/gamedata/paragon_rules.json, from the game's arGlyphRadiusLevels:
    3 from level 1, 4 from level 25, 5 from level 50). Each board is routed at its glyph's planned level
    (plan_level: the board's numeric `glyph_level`, else `paragon.glyph_level`, else 15 for leveling
    guides and 50 for the rest), then re-routed at every other radius with the same rotation and gates
    (`allocated_by_radius`), so the guide page can swap routes when the reader sets a glyph's level;
  * enough of the glyph's attribute on allocated nodes inside that radius to switch the glyph's
    bonus on (game data, data/gamedata/<class>.json glyphs[].requires: 40 for "Main" glyphs, 25 for
    "Side" glyphs; normal nodes give 5, Magic attribute nodes 7, Rare nodes with "+10 <Attr>" 10);
  * the way in (the start node on the Starting Board, else the gate facing the parent board) and
    the gates that lead on to the boards attached to it.

How it is solved:
  1. Per board, an exact minimum Steiner tree (Dreyfus-Wagner over the board's 4-neighbour node
     graph, every node costs 1 point) for the key nodes plus every gate combination, then the
     cheapest extra nodes in radius until the glyph's attribute requirement is met.
  2. Rotation. Every board but the Starting Board can be turned in 90 degree steps when it is
     attached, so each board takes the rotation whose entry/exit gates give the cheapest tree.
  3. Layout. Which earlier board each board hangs off and through which of that board's gates
     (`attach.to` / `attach.dir`) is searched too (boards keep their guide order, may not overlap,
     one board per gate, the Starting Board only has its top gate).
  4. Glyph placement. AI guides (`meta.ai_crafted`) try their glyphs on every socket that holds
     one; the cheapest placement wins, then the one that boosts the most nodes in radius. Meta
     guides keep their creator's placement (`--swap-glyphs` lets them move too).
  Ties keep the guide's current layout, then 0 degrees.

`paragon.follows: "<slug>"` (a leveling guide whose boards are the first boards of an endgame
guide): the boards copy that guide's layout, rotation and glyphs, and each route is the endgame
route cut back to what the leveling guide needs, so no point has to be refunded at the hand-off.

Each board gets `pathing: {"points": n, "points_unrotated": m}` (points on that board, not
counting the start node and the glyph socket, at the chosen rotation and at 0 degrees).
The total also counts both gates of every connection (the parent's exit and the child's entry):
the game may merge them into one point, see the confidence note.

Usage: python tools/paragon_autopath.py guides/<class>/<slug>.json [--keep-layout] [--keep-glyphs]
       python tools/paragon_autopath.py --all [--class rogue]     (demo guides are skipped)
Then re-render: python skill/scripts/render_build.py --all .
"""
import argparse
import heapq
import itertools
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIDES = ["N", "E", "S", "W"]
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}
STEP = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
EMPTY = ". "
ROTATIONS = (0, 90, 180, 270)
RULES_PATH = ROOT / "data" / "gamedata" / "paragon_rules.json"
PARAGON_RULES = json.loads(RULES_PATH.read_text(encoding="utf-8")) if RULES_PATH.exists() else {}
# glyph radius by glyph level, game data (globals arGlyphRadiusLevels): 3 from level 1, 4 from 25, 5 from 50
RADIUS_LEVELS = [(x["level"], x["radius"]) for x in PARAGON_RULES.get("radius_levels") or []] or [(1, 3), (25, 4), (50, 5)]
RADII = sorted({r for _, r in RADIUS_LEVELS})
MAX_GLYPH_LEVEL = PARAGON_RULES.get("max_level", 150)
LEVELING_GLYPH_LEVEL, ENDGAME_GLYPH_LEVEL = 15, 50  # defaults when a guide names no glyph level
RADIUS = 4  # fallback radius for single-board helpers and tests


def radius_for(level):
    """Glyph radius at a glyph level (game data)."""
    r = RADIUS_LEVELS[0][1]
    for lv, rad in RADIUS_LEVELS:
        if int(level) >= lv:
            r = rad
    return r


def plan_level(g, b):
    """The glyph level a board is routed for: the board's numeric `glyph_level`, else the guide's
    `paragon.glyph_level`, else 15 for leveling guides (radius 3) and 50 for the rest (radius 5)."""
    for v in (b.get("glyph_level"), (g.get("paragon") or {}).get("glyph_level")):
        if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()):
            return max(1, min(MAX_GLYPH_LEVEL, int(v)))
    leveling = str((g.get("meta") or {}).get("purpose", "")).lower().startswith("level")
    return LEVELING_GLYPH_LEVEL if leveling else ENDGAME_GLYPH_LEVEL
ATTRS = ("Strength", "Dexterity", "Intelligence", "Willpower")
NORMAL_ATTR = {"S": "Strength", "D": "Dexterity", "I": "Intelligence", "W": "Willpower"}
ATTR_RE = re.compile(r"^\+(\d+) (Strength|Dexterity|Intelligence|Willpower)\b")


def gate_cell(side, n):
    m = n // 2
    return {"N": (0, m), "S": (n - 1, m), "W": (m, 0), "E": (m, n - 1)}[side]


def unrotated_side(side, rot):
    """The side of the unrotated layout that ends up facing `side` after a clockwise `rot`."""
    return SIDES[(SIDES.index(side) - (rot // 90)) % 4]


# ---------------------------------------------------------------------------
# One board
# ---------------------------------------------------------------------------
class Board:
    """A board layout as a node graph, with its key nodes and an exact Steiner solver."""

    def __init__(self, cells, legend=None, radius=RADIUS):
        self.cells, self.legend, self.n, self.radius = cells, legend or {}, len(cells), radius
        n = self.n
        self.nodes = [(r, c) for r in range(n) for c in range(n) if cells[r][c] not in EMPTY]
        self.idx = {p: i for i, p in enumerate(self.nodes)}
        self.adj = [[self.idx[(r + dr, c + dc)] for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
                     if (r + dr, c + dc) in self.idx] for (r, c) in self.nodes]
        kind = lambda p: self.kind(*p)
        self.sockets = [p for p in self.nodes if kind(p) == "glyph"]
        self.start = next((p for p in self.nodes if kind(p) == "start"), None)
        self.legendary = [p for p in self.nodes if kind(p) == "legendary"]
        self.gates = {s: gate_cell(s, n) for s in SIDES if gate_cell(s, n) in self.idx}
        self.rares = [p for p in self.nodes if kind(p) == "rare" and self.in_radius(p)]
        self._dp = None

    def kind(self, r, c):
        ch = self.cells[r][c]
        if ch == "G": return "glyph"
        if ch == "O": return "start"
        if ch == "E": return "gate"
        if ch == "L": return "legendary"
        if ch in NORMAL_ATTR: return "normal"
        return (self.legend.get(ch) or {}).get("t", "normal")

    def attrs(self, p):
        """Attribute points a node gives: {"Dexterity": 5} and the like."""
        ch = self.cells[p[0]][p[1]]
        if ch in NORMAL_ATTR:
            return {NORMAL_ATTR[ch]: 5}
        m = ATTR_RE.match(str((self.legend.get(ch) or {}).get("x") or (self.legend.get(ch) or {}).get("n") or ""))
        return {m.group(2): int(m.group(1))} if m else {}

    def in_radius(self, p):
        return any(abs(p[0] - s[0]) + abs(p[1] - s[1]) <= self.radius for s in self.sockets)

    # exact Steiner trees: the key nodes are fixed, the gates (and start) are optional terminals
    def _terminals(self):
        core = list(dict.fromkeys(self.legendary + self.rares))
        opt = [self.gates[s] for s in SIDES if s in self.gates] + ([self.start] if self.start else [])
        root = self.sockets[0] if self.sockets else (core[0] if core else (opt[0] if opt else None))
        core = [p for p in core if p != root]
        opt = [p for p in opt if p != root]
        return root, core, opt

    def _solve(self):
        root, core, opt = self._terminals()
        terms = core + opt
        k, m = len(terms), len(self.nodes)
        INF = 10 ** 9
        dp = [[INF] * m for _ in range(1 << k)]
        bp = [[None] * m for _ in range(1 << k)]
        for i, t in enumerate(terms):
            dp[1 << i][self.idx[t]] = 1
        for S in range(1, 1 << k):
            row, brow = dp[S], bp[S]
            if S & (S - 1):
                low = S & -S
                sub = (S - 1) & S
                while sub:
                    if sub & low:  # each split once
                        a, b = dp[sub], dp[S ^ sub]
                        for v in range(m):
                            val = a[v] + b[v] - 1
                            if val < row[v]:
                                row[v] = val; brow[v] = ("m", sub)
                    sub = (sub - 1) & S
            heap = [(row[v], v) for v in range(m) if row[v] < INF]
            heapq.heapify(heap)
            while heap:
                d, v = heapq.heappop(heap)
                if d > row[v]:
                    continue
                for u in self.adj[v]:
                    if d + 1 < row[u]:
                        row[u] = d + 1; brow[u] = ("e", v); heapq.heappush(heap, (d + 1, u))
        self._dp = (root, core, opt, terms, dp, bp)

    def _tree(self, S, v):
        _, _, _, _, dp, bp = self._dp
        out, stack = set(), [(S, v)]
        while stack:
            S, v = stack.pop()
            out.add(v)
            b = bp[S][v]
            if b is None:
                continue
            if b[0] == "e":
                stack.append((S, b[1]))
            else:
                stack.append((b[1], v)); stack.append((S ^ b[1], v))
        return out

    def steiner(self, extra):
        """Cheapest tree through the socket, the key nodes and the cells in `extra` (gates/start)."""
        if self._dp is None:
            self._solve()
        root, core, opt, terms, dp, bp = self._dp
        if root is None:
            return set(), list(extra)
        S, missed = (1 << len(core)) - 1, []
        for p in extra:
            if p == root:
                continue
            if p in opt:
                S |= 1 << terms.index(p)
            else:
                missed.append(p)
        ri = self.idx[root]
        if dp[S][ri] >= 10 ** 9:
            return {root}, [t for i, t in enumerate(terms) if S >> i & 1]
        return {self.nodes[i] for i in self._tree(S, ri)}, missed

    def augment(self, tree, need):
        """Add the cheapest nodes inside the glyph radius until `need` = {"attribute", "amount"}
        is met by allocated nodes in radius. Returns (tree, met)."""
        if not need or not self.sockets:
            return tree, True
        attr, amount = need["attribute"], need["amount"]
        have = lambda t: sum(self.attrs(p).get(attr, 0) for p in t if self.in_radius(p))
        tree = set(tree)
        while have(tree) < amount:
            # BFS from the tree; pick the attribute node with the best gain per point
            prev = {p: None for p in tree}
            q, best = list(tree), None
            for p in q:
                for u in self.adj[self.idx[p]]:
                    u = self.nodes[u]
                    if u not in prev:
                        prev[u] = p; q.append(u)
            for p in q:
                if p in tree or not self.in_radius(p) or not self.attrs(p).get(attr):
                    continue
                path, x = [], p
                while x not in tree:
                    path.append(x); x = prev[x]
                gain = sum(self.attrs(x).get(attr, 0) for x in path if self.in_radius(x))
                key = (len(path) / gain, -gain, len(path))
                if best is None or key < best[0]:
                    best = (key, path)
            if best is None:
                return tree, False
            tree |= set(best[1])
        return tree, True

    def points(self, tree):
        return sum(1 for p in tree if self.kind(*p) not in ("start", "glyph"))

    def boost(self, rule):
        """How much a glyph gets out of this socket (tie-break only): the nodes of the rarity it
        boosts inside the radius, else the attribute its main bonus scales with ("For every 5 ...
        purchased within range", game data scales_with; Fulminate scales with another attribute
        than its threshold)."""
        if not self.sockets or not rule:
            return 0
        inr = [p for p in self.nodes if self.in_radius(p)]
        if rule.get("boosts_nodes"):
            return sum(1 for p in inr if self.kind(*p) == rule["boosts_nodes"])
        sc = rule.get("scales_with") or rule.get("requires") or {}
        return sum(self.attrs(p).get(sc.get("attribute"), 0) for p in inr) / (sc.get("per") or 5)

    def route(self, entry_side, exit_sides, need=None, first=False):
        """Tree for one orientation: `entry_side`/`exit_sides` are sides of the unrotated layout."""
        extra = [self.start] if first and self.start else []
        if not first and entry_side:
            extra.append(self.gates.get(entry_side) or gate_cell(entry_side, self.n))
        extra += [self.gates.get(s) or gate_cell(s, self.n) for s in exit_sides]
        tree, missed = self.steiner(extra)
        tree, met = self.augment(tree, need)
        if not met:
            missed = missed + ["glyph requirement"]
        return tree, missed


# ---------------------------------------------------------------------------
# Back-compatible single-board helpers
# ---------------------------------------------------------------------------
def route(cells, legend, rot, entry_dir, child_dirs, radius=RADIUS, first=False, need=None):
    """Route one board at clockwise rotation `rot`. `entry_dir` is the board's own attach.dir
    (the side of its parent it sits on), `child_dirs` the attach.dir of every board hanging off
    it. Returns (tree, missed, points); points leave out the start node and glyph sockets."""
    b = Board(cells, legend, radius)
    entry = None if first else unrotated_side(OPP[entry_dir], rot)
    tree, missed = b.route(entry, [unrotated_side(d, rot) for d in child_dirs], need, first)
    return tree, missed, b.points(tree)


def best_rotation(cells, legend, entry_dir, child_dirs, radius=RADIUS, first=False, current=0, need=None):
    """Try every rotation; fewest missed targets, then fewest points, then 0, then `current`."""
    if first:
        return 0, route(cells, legend, 0, entry_dir, child_dirs, radius, True, need)
    res = {rot: route(cells, legend, rot, entry_dir, child_dirs, radius, need=need) for rot in ROTATIONS}
    rot = min(ROTATIONS, key=lambda k: (len(res[k][1]), res[k][2], k != 0, k != current, k))
    return rot, res[rot]


# ---------------------------------------------------------------------------
# Whole guide
# ---------------------------------------------------------------------------
def glyph_rules(cls):
    p = ROOT / "data" / "gamedata" / f"{cls}.json"
    if not p.exists():
        return {}
    return {g["name"].lower(): g for g in json.loads(p.read_text(encoding="utf-8")).get("glyphs", [])}


def board_library(cls):
    p = ROOT / "skill" / "assets" / "paragon" / f"{cls}.json"
    return json.loads(p.read_text(encoding="utf-8"))["boards"] if p.exists() else {}


class Planner:
    def __init__(self, g, radius=None):
        """`radius` forces one glyph radius on every board; by default each board uses the radius
        of its glyph's planned level (plan_level)."""
        self.g = g
        cls = g["meta"]["class"].lower()
        lib, self.rules = board_library(cls), glyph_rules(cls)
        self.boards = g["paragon"]["boards"]
        self.models, self.cache, self.layouts_ = [], {}, []
        self.levels = [plan_level(g, b) for b in self.boards]
        self.radii = [radius or radius_for(lv) for lv in self.levels]
        for b, r in zip(self.boards, self.radii):
            lay = b.get("layout") or lib.get(b["board"])
            self.layouts_.append(lay)
            self.models.append(Board(lay["cells"], lay.get("legend") or {}, r) if lay else None)
        self.orders = [b.get("order", i + 1) for i, b in enumerate(self.boards)]

    def model_at(self, i, radius):
        """Board i's model at another glyph radius (same cells)."""
        lay = self.layouts_[i]
        return Board(lay["cells"], lay.get("legend") or {}, radius) if lay else None

    def by_radius(self, i, glyph, entry, exits, rot):
        """Board i's route at every glyph radius, for the same rotation and gates: the guide page
        swaps routes when the reader sets the glyph's level. {radius: (tree, missed, model)}."""
        out, first = {}, i == 0
        for r in RADII:
            m = self.model_at(i, r)
            tree, missed = m.route(None if first else unrotated_side(entry, rot),
                                   [unrotated_side(s, rot) for s in exits], self.need(glyph), first)
            out[r] = (tree, missed, m)
        return out

    def need(self, glyph):
        return ((self.rules.get(str(glyph or "").lower()) or {}).get("requires")) or None

    def board_cost(self, i, glyph, entry, exits):
        """Best rotation for board i with global entry side `entry` and global exit sides `exits`.
        Returns (missed, points, rot, tree, points_at_0)."""
        key = (i, glyph, entry, frozenset(exits))
        if key in self.cache:
            return self.cache[key]
        m, need, first = self.models[i], self.need(glyph), i == 0
        res = {}
        for rot in ((0,) if first else ROTATIONS):
            tree, missed = m.route(None if first else unrotated_side(entry, rot),
                                   [unrotated_side(s, rot) for s in exits], need, first)
            res[rot] = (len(missed), m.points(tree), rot, tree)
        cur = self.boards[i].get("rotation") or 0
        best = min(res.values(), key=lambda r: (r[0], r[1], r[2] != cur, r[2] != 0, r[2]))
        out = best + (res[0][1],)
        self.cache[key] = out
        return out

    def layouts(self):
        """Every legal (parent index, dir) assignment, boards in guide order."""
        n = len(self.boards)
        start_fixed = self.boards[0].get("board") == "Starting Board"

        def rec(i, pos, used, entry, acc):
            if i == n:
                yield list(acc); return
            for j in range(i):
                for d in SIDES:
                    if j == 0 and start_fixed and d != "N":
                        continue
                    if d in used[j] or (entry[j] and d == entry[j]):
                        continue
                    xy = (pos[j][0] + STEP[d][0], pos[j][1] + STEP[d][1])
                    if xy in pos.values():
                        continue
                    pos[i] = xy; used[j].add(d); used[i] = set(); entry[i] = OPP[d]; acc.append((j, d))
                    yield from rec(i + 1, pos, used, entry, acc)
                    acc.pop(); del pos[i]; used[j].discard(d); del used[i]; entry[i] = None

        yield from rec(1, {0: (0, 0)}, {0: set()}, [None] * n, [])

    def evaluate(self, lay, glyphs):
        n = len(self.boards)
        entry = [None] + [OPP[d] for (_, d) in lay]
        exits = [[] for _ in range(n)]
        for i, (j, d) in enumerate(lay, start=1):
            exits[j].append(d)
        per = [self.board_cost(i, glyphs[i], entry[i], exits[i]) for i in range(n)]
        return per, sum(p[0] for p in per), sum(p[1] for p in per)

    def current_layout(self):
        lay = []
        for i, b in enumerate(self.boards[1:], start=1):
            at = b.get("attach") or {}
            to = at.get("to")
            j = self.orders.index(to) if to in self.orders[:i] else i - 1
            lay.append((j, str(at.get("dir") or "N").upper()[:1]))
        return lay

    def plan(self, keep_layout=False, keep_glyphs=None):
        if any(m is None for m in self.models):
            return None
        cur_lay = self.current_layout()
        cur_gl = [b.get("glyph") or "" for b in self.boards]
        ai = bool((self.g.get("meta") or {}).get("ai_crafted"))
        lays = [cur_lay] if keep_layout else list(self.layouts())
        if cur_lay not in lays:
            lays.append(cur_lay)
        socketed = [i for i, m in enumerate(self.models) if m.sockets and cur_gl[i]]
        named = [cur_gl[i] for i in socketed]
        if keep_glyphs is None:  # meta guides keep the creator's placement unless asked
            keep_glyphs = not ai
        if keep_glyphs or len(socketed) > 7:
            perms = [tuple(named)]
        else:
            perms = list(dict.fromkeys(itertools.permutations(named)))
        best = None
        for perm in perms:
            glyphs = list(cur_gl)
            for i, gname in zip(socketed, perm):
                glyphs[i] = gname
            moves = sum(1 for a, b in zip(glyphs, cur_gl) if a != b)
            boost = sum(self.models[i].boost(self.rules.get(str(glyphs[i]).lower())) for i in socketed if glyphs[i])
            for lay in lays:
                per, missed, pts = self.evaluate(lay, glyphs)
                changes = sum(1 for a, b in zip(lay, cur_lay) if a != b)
                turned = sum(1 for p in per[1:] if p[2])
                key = (missed, pts, 0 if ai else moves, -boost, changes, turned)
                if best is None or key < best[0]:
                    best = (key, lay, glyphs, per)
        return best

    def apply(self, best):
        _, lay, glyphs, per = best
        entry = [None] + [OPP[d] for (_, d) in lay]
        exits = [[] for _ in self.boards]
        for i, (j, d) in enumerate(lay, start=1):
            exits[j].append(d)
        for i, b in enumerate(self.boards):
            m = self.models[i]
            missed, pts, rot, tree, base = per[i]
            if i:
                j, d = lay[i - 1]
                b["attach"] = {"to": self.orders[j], "dir": d}
            if glyphs[i] != (b.get("glyph") or ""):
                b["glyph"] = glyphs[i]
            b["rotation"] = rot
            b["allocated"] = mask(m, tree, self.need(glyphs[i]))
            b["pathing"] = {"points": pts, "points_unrotated": base}
            self.write_radii(i, b, entry[i], exits[i], rot, main=tree)

    def write_radii(self, i, b, entry, exits, rot, trees=None, main=None):
        """Store the route at every glyph radius (`allocated_by_radius`, `pathing.points_by_radius`)
        and the glyph level the main `allocated` mask is planned for (`glyph_plan_level`)."""
        m = self.models[i]
        if not (m and m.sockets and str(b.get("glyph") or "").strip(" -\u2014")):
            for k in ("allocated_by_radius", "glyph_plan_level"):
                b.pop(k, None)
            (b.get("pathing") or {}).pop("points_by_radius", None)
            return
        need = self.need(b.get("glyph"))
        if trees is None:
            trees = {r: (t, mm) for r, (t, _, mm) in self.by_radius(i, b.get("glyph"), entry, exits, rot).items()}
        if main is not None:
            trees[self.radii[i]] = (main, m)
        b["glyph_plan_level"] = self.levels[i]
        b["allocated_by_radius"] = {str(r): mask(mm, t, need) for r, (t, mm) in sorted(trees.items())}
        b["pathing"]["points_by_radius"] = {str(r): mm.points(t) for r, (t, mm) in sorted(trees.items())}


def mask(m, tree, need=None):
    """`#` = taken, `a` = taken for the glyph's attribute requirement (an attribute node in radius
    that is not a key node), so the guide's point-order slider takes it right after the Rares."""
    attr = (need or {}).get("attribute")
    keys = set(m.sockets + m.legendary + m.rares)

    def ch(p):
        if p not in tree:
            return "."
        return "a" if attr and p not in keys and m.in_radius(p) and m.attrs(p).get(attr) else "#"
    return ["".join(ch((r, c)) for c in range(m.n)) for r in range(m.n)]


def unmask(alloc):
    return {(r, c) for r, row in enumerate(alloc) for c, ch in enumerate(row) if ch not in ". -"}


def prune(m, tree, keep, need):
    """Drop leaves that are not in `keep` while the glyph requirement stays met."""
    tree = set(tree)
    attr = (need or {}).get("attribute")
    amount = (need or {}).get("amount", 0)
    have = lambda t: sum(m.attrs(p).get(attr, 0) for p in t if m.in_radius(p)) if attr else 0
    changed = True
    while changed:
        changed = False
        for p in sorted(tree):
            if p in keep:
                continue
            deg = sum(1 for u in m.adj[m.idx[p]] if m.nodes[u] in tree)
            if deg <= 1 and (not attr or have(tree - {p}) >= amount):
                tree.discard(p); changed = True
    return tree


def follow(g, src, log=print):
    """Copy `src`'s layout, rotations and glyphs for the boards both guides share, and cut each
    of `src`'s routes back to what `g` needs. Boards of `g` that `src` lacks are routed afresh."""
    by_name = {b["board"]: b for b in src["paragon"]["boards"]}
    boards = g["paragon"]["boards"]
    names = [b["board"] for b in boards]
    if any(n not in by_name for n in names):
        return False
    p = Planner(g)
    sorder = {b.get("order", k + 1): b["board"] for k, b in enumerate(src["paragon"]["boards"])}
    gorder = {b["board"]: b.get("order", k + 1) for k, b in enumerate(boards)}
    summary = []
    for i, b in enumerate(boards):
        s = by_name[b["board"]]
        m = p.models[i]
        if i:
            at = dict(s.get("attach") or {})
            parent = sorder.get(at.get("to"))
            if parent not in gorder:
                return False
            b["attach"] = {"to": gorder[parent], "dir": at.get("dir", "N")}
        b["rotation"] = s.get("rotation") or 0
        if s.get("glyph"):
            b["glyph"] = s["glyph"]
    lay = p.current_layout()
    exits = [[] for _ in boards]
    for i, (j, d) in enumerate(lay, start=1):
        exits[j].append(d)
    for i, b in enumerate(boards):
        m, s, rot = p.models[i], by_name[b["board"]], b["rotation"]
        need = p.need(b.get("glyph"))
        def keep_for(mm):
            keep = set(mm.sockets + mm.legendary + mm.rares + ([mm.start] if mm.start else []))
            if i:
                keep.add(mm.gates.get(unrotated_side(OPP[lay[i - 1][1]], rot)))
            return keep | {mm.gates.get(unrotated_side(d, rot)) for d in exits[i]}
        keep = keep_for(m)
        src_by_r = s.get("allocated_by_radius") or {}
        trees = {}
        for r in RADII:
            mr = p.model_at(i, r)
            src_mask = src_by_r.get(str(r)) or s.get("allocated") or []
            trees[r] = (prune(mr, unmask(src_mask), keep_for(mr), need), mr)
        tree = trees[p.radii[i]][0] if m.sockets and str(b.get("glyph") or "").strip(" -\u2014") else prune(m, unmask(s.get("allocated") or []), keep, need)
        b["allocated"] = mask(m, tree, need)
        base = p.board_cost(i, b.get("glyph"), None if not i else OPP[lay[i - 1][1]], exits[i])
        pts = m.points(tree)
        # a cut-back route is not the cheapest one for this guide alone, so no saving is claimed
        b["pathing"] = {"points": pts, "points_unrotated": max(base[4], pts)}
        p.write_radii(i, b, None, [], rot, trees=trees, main=tree)
        summary.append((b["board"], rot, pts))
        log(f"OK   : {b['board']}: {rot}° {pts} pts (cut back from {src['meta'].get('slug')})")
    return summary


NOTE = ("Paragon routes are computed, not copied from a creator's planner: the fewest points that reach every "
        "Legendary node, glyph socket, the Rare nodes in glyph radius and the glyph's attribute requirement, "
        "with each board's rotation, attach gate and glyph socket chosen for the cheapest total. Glyph radius follows "
        "glyph level (game data: 3, 4 from level 25, 5 from level 50); each board is routed at its glyph's planned "
        "level and also at every other radius, and the page swaps routes when you set your glyph levels. Board layouts "
        "are Blizzard game data via d4data. Points count both gates of every board connection.")


def autopath(g, radius=None, keep_rotation=False, log=print, keep_layout=None, keep_glyphs=None, src=None):
    """Plan the guide in place. `keep_rotation` keeps rotations, layout and glyphs as written."""
    boards = g["paragon"]["boards"]
    if src is not None and follow(g, src, log):
        summary = None
    else:
        p = Planner(g, radius)
        if keep_rotation:
            for i, b in enumerate(boards):
                m = p.models[i]
                if m is None:
                    log(f"SKIP : {b['board']} has no layout"); continue
                lay = p.current_layout()
                entry = None if not i else OPP[lay[i - 1][1]]
                exits = [d for (j, d) in lay if j == i]
                rot = 0 if not i else (b.get("rotation") or 0)
                tree, missed = m.route(None if not i else unrotated_side(entry, rot),
                                       [unrotated_side(d, rot) for d in exits], p.need(b.get("glyph")), not i)
                base = p.board_cost(i, b.get("glyph"), entry, exits)[4]
                b["rotation"], b["allocated"] = rot, mask(m, tree, p.need(b.get("glyph")))
                b["pathing"] = {"points": m.points(tree), "points_unrotated": base}
                p.write_radii(i, b, entry, exits, rot, main=tree)
                log(f"OK   : {b['board']}: {rot}° {m.points(tree)} pts")
        else:
            best = p.plan(keep_layout=bool(keep_layout), keep_glyphs=keep_glyphs)
            if best is None:
                log("SKIP : a board has no layout"); return None
            p.apply(best)
            for b, per in zip(boards, best[3]):
                at = b.get("attach") or {}
                log(f"OK   : {b['board']}: glyph {b.get('glyph') or '-'}, "
                    + (f"on board {at.get('to')} {at.get('dir')}, " if at else "") + f"{per[2]}° {per[1]} pts (0°: {per[4]})"
                    + (f", {per[0]} target(s) unreachable" if per[0] else ""))
        summary = None
    g.setdefault("confidence_notes", [])
    g["confidence_notes"] = [c for c in g["confidence_notes"] if not ("paragon" in c.lower() and "routes are computed" in c.lower())] + [NOTE]
    return summary


def total(g):
    return sum((b.get("pathing") or {}).get("points", 0) for b in g["paragon"]["boards"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("guide", nargs="*")
    ap.add_argument("--all", action="store_true", help="every guide under guides/ (demo guides are skipped)")
    ap.add_argument("--class", dest="cls", help="with --all: only this class folder")
    ap.add_argument("--radius", type=int, default=None,
                    help="force one glyph radius on every board (default: the radius of each glyph's planned level)")
    ap.add_argument("--keep-rotation", action="store_true", help="keep the guide's rotations, layout and glyphs")
    ap.add_argument("--keep-layout", action="store_true", help="keep attach.to/dir, still pick rotations")
    ap.add_argument("--keep-glyphs", action="store_true", default=None,
                    help="keep each glyph on its board (default for meta guides; AI guides get the cheapest placement)")
    ap.add_argument("--swap-glyphs", dest="keep_glyphs", action="store_false",
                    help="let meta guides move glyphs between sockets too")
    a = ap.parse_args()
    paths = [Path(p) for p in a.guide]
    if a.all:
        paths += sorted(p for p in (ROOT / "guides").glob(f"{a.cls or '*'}/*.json"))
    # guides that others follow go first
    docs = {gp: json.loads(gp.read_text(encoding="utf-8")) for gp in paths}
    by_slug = {}
    for gp, g in docs.items():
        by_slug[gp.stem] = gp
    order = sorted(paths, key=lambda gp: bool((docs[gp].get("paragon") or {}).get("follows")))
    for gp in order:
        g = docs[gp]
        if not (g.get("paragon") or {}).get("boards"):
            continue
        if (g.get("meta") or {}).get("demo"):
            print(f"SKIP : {gp.name} (demo guide)"); continue
        print(f"== {gp}")
        before = total(g)
        fol = g["paragon"].get("follows")
        src = None
        if fol:
            sp = by_slug.get(fol) or (gp.parent / f"{fol}.json")
            src = docs.get(sp) or (json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else None)
            if src is not None:
                src.setdefault("meta", {}).setdefault("slug", fol)
        autopath(g, a.radius, a.keep_rotation, keep_layout=a.keep_layout, keep_glyphs=a.keep_glyphs, src=src)
        print(f"TOTAL: {before} -> {total(g)} points")
        gp.write_text(json.dumps(g, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
