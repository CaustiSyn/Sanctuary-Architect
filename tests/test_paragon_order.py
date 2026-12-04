"""Paragon slider order (template.html parOrder): key nodes first, on every board, before filler."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (ROOT / "skill" / "assets" / "template.html").read_text(encoding="utf-8")


def par_order_js():
    a = TEMPLATE.index("var PAR_TIERS")
    b = TEMPLATE.index("function parSvg(model)")
    return TEMPLATE[a:b]


def board(i, ord_, cells, attach=None):
    """Build a parModel()-shaped board from rows of letters (S start, G glyph, L legendary,
    R rare, M magic, N normal, E gate, . empty); every letter is allocated."""
    T = {"S": "start", "G": "glyph", "L": "legendary", "R": "rare", "M": "magic", "N": "normal", "E": "gate"}
    n = len(cells)
    nodes, grid = [], {}
    for r, row in enumerate(cells):
        for c, ch in enumerate(row):
            if ch == ".":
                continue
            nd = {"r": r, "c": c, "t": T[ch], "n": f"{ch}{r},{c}", "on": True}
            nodes.append(nd)
            grid[f"{r},{c}"] = nd
    b = {"order": ord_}
    if attach:
        b["attach"] = attach
    return {"i": i, "ord": ord_, "b": b, "n": n, "x": 0, "y": -i * (n + 3) * 10, "nodes": nodes, "grid": grid}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ParagonOrder(unittest.TestCase):
    def run_order(self, model):
        js = par_order_js() + "\nvar model = " + json.dumps(model) + ";\n" + \
            "model.forEach(function(m){ m.nodes.forEach(function(n){ m.grid[n.r+','+n.c] = n; }); });\n" + \
            "parOrder(model); console.log(JSON.stringify(model.map(function(m){ return m.nodes.map(function(n){ return [n.n, n.s]; }); })));"
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return [dict(b) for b in json.loads(r.stdout)]

    def test_next_board_key_nodes_before_filler(self):
        # Board 1: start at the bottom, glyph up the middle, a long filler arm to the right,
        # gate at the top. Board 2 sits north: gate at the bottom, legendary up its middle.
        b1 = board(0, 1, [
            "..E..",
            "..N..",
            "..G..",
            "..NNN",
            "..SMN",
        ])
        b2 = board(1, 2, [
            "..L..",
            "..N..",
            "..R..",
            "..N..",
            "..E..",
        ], {"to": 1, "dir": "N"})
        s1, s2 = self.run_order([b1, b2])
        filler = [s1["N3,3"], s1["N3,4"], s1["M4,3"], s1["N4,4"]]
        self.assertLess(s2["L0,2"], min(filler), "board 2's Legendary waits behind board 1 filler")
        self.assertLess(s2["R2,2"], min(filler))
        self.assertLess(s1["G2,2"], s2["E4,2"], "glyph before leaving the board")
        # filler: the Magic node before plain stat nodes
        self.assertLess(s1["M4,3"], max(s1["N3,4"], s1["N4,4"]))
        # every point is numbered once, 1..total
        steps = sorted(v for b in (s1, s2) for k, v in b.items() if not k.startswith(("S", "G")))
        self.assertEqual(steps, list(range(1, len(steps) + 1)))

    def test_glyph_requirement_nodes_before_filler(self):
        # Two arms off the start: a short filler arm and a longer arm to a node the glyph needs
        # for its attribute requirement ("a" in `allocated`). The requirement comes first.
        b1 = board(0, 1, [
            ".....",
            "N.G..",
            "N.N..",
            "NNSNN",
            ".....",
        ])
        b1["nodes"] = [dict(n, req=(n["n"] == "N1,0")) for n in b1["nodes"]]
        b1["grid"] = {f"{n['r']},{n['c']}": n for n in b1["nodes"]}
        (s1,) = self.run_order([b1])
        self.assertLess(s1["N1,0"], s1["N3,4"], "attribute node for the glyph waits behind filler")
        self.assertLess(s1["N1,0"], s1["N3,3"])


if __name__ == "__main__":
    unittest.main()
