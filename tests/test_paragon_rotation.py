"""Paragon board rotation: autopath picks the rotation with the shortest route; the renderer
enforces the in-game attach rules (Starting Board fixed, top gate only, one board per gate)."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import render_build  # noqa: E402

_spec = importlib.util.spec_from_file_location("paragon_autopath", ROOT / "tools" / "paragon_autopath.py")
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)

# 7x7 board, gates on every edge midpoint. The glyph socket sits next to the left (W) gate and a
# long corridor runs to the others, so the cheapest way in is through the W gate.
BOARD = [
    "...E...",
    "...S...",
    "...S...",
    "EGSSSSE",
    "...S...",
    "...S...",
    "...E...",
]


class Rotation(unittest.TestCase):
    def test_unrotated_side_matches_clockwise_turn(self):
        # A clockwise quarter turn moves the layout's top edge to the right.
        self.assertEqual(ap.unrotated_side("E", 90), "N")
        self.assertEqual(ap.unrotated_side("S", 180), "N")
        self.assertEqual(ap.unrotated_side("W", 270), "N")
        self.assertEqual(ap.unrotated_side("N", 0), "N")

    def test_best_rotation_brings_socket_to_the_entry_gate(self):
        # Board attached on its parent's N side: the way in is the board's S edge after rotation.
        rot, (tree, missed, pts) = ap.best_rotation(BOARD, {}, "N", [], radius=3)
        self.assertEqual(missed, [])
        # The W gate of the layout must face S: a 270° clockwise turn moves W to S.
        self.assertEqual(rot, 270)
        self.assertEqual(pts, 1)  # just the entry gate; the socket is free
        base = ap.route(BOARD, {}, 0, "N", [])[2]
        self.assertGreater(base, pts)

    def test_ties_keep_zero(self):
        sym = ["..E..", "..S..", "ESGSE", "..S..", "..E.."]
        rot, _ = ap.best_rotation(sym, {}, "N", [], current=90)
        self.assertEqual(rot, 0)

    def test_starting_board_is_never_rotated(self):
        start = ["..E..", "..S..", "..G..", "..S..", "..O.."]
        rot, (_, _, pts) = ap.best_rotation(start, {}, None, ["N"], first=True, current=180)
        self.assertEqual(rot, 0)
        self.assertEqual(pts, 3)  # S, S and the top gate

    def test_autopath_writes_rotation_and_pathing(self):
        start = ["..E..", "..S..", "..G..", "..S..", "..O.."]
        g = {"meta": {"class": "Nobody"}, "paragon": {"boards": [
            {"order": 1, "board": "Starting Board", "layout": {"cells": start}},
            {"order": 2, "board": "Toy", "attach": {"to": 1, "dir": "N"}, "rotation": 0, "layout": {"cells": BOARD}},
        ]}}
        ap.autopath(g, log=lambda *_: None)
        b = g["paragon"]["boards"][1]
        self.assertEqual(b["rotation"], 270)
        self.assertEqual(b["pathing"]["points"], 1)
        self.assertGreater(b["pathing"]["points_unrotated"], 1)
        self.assertEqual(g["paragon"]["boards"][0]["rotation"], 0)


class GateRules(unittest.TestCase):
    def check(self, boards):
        return render_build.validate_paragon_gates(boards)

    def test_starting_board_rotation_is_an_error(self):
        e, _ = self.check([{"order": 1, "board": "Starting Board", "rotation": 90}])
        self.assertTrue(any("cannot be rotated" in x for x in e))

    def test_starting_board_only_top_gate(self):
        e, _ = self.check([{"order": 1, "board": "Starting Board"},
                           {"order": 2, "board": "A", "attach": {"to": 1, "dir": "E"}}])
        self.assertTrue(any("only has a top gate" in x for x in e))

    def test_one_board_per_gate_and_entry_gate_taken(self):
        e, _ = self.check([{"order": 1, "board": "Starting Board"},
                           {"order": 2, "board": "A", "attach": {"to": 1, "dir": "N"}},
                           {"order": 3, "board": "B", "attach": {"to": 2, "dir": "E"}},
                           {"order": 4, "board": "C", "attach": {"to": 2, "dir": "E"}}])
        self.assertTrue(any("E gate already holds" in x for x in e))
        e, _ = self.check([{"order": 1, "board": "Starting Board"},
                           {"order": 2, "board": "A", "attach": {"to": 1, "dir": "N"}},
                           {"order": 3, "board": "B", "attach": {"to": 2, "dir": "S"}}])
        self.assertTrue(any("S gate already holds" in x for x in e))

    def test_bad_pathing_shape(self):
        e, _ = self.check([{"order": 1, "board": "Starting Board", "pathing": {"points": "x"}}])
        self.assertTrue(any("pathing must be" in x for x in e))

    def test_every_guide_follows_the_rules(self):
        for f in sorted((ROOT / "guides").glob("*/*.json")):
            g = json.loads(f.read_text(encoding="utf-8"))
            boards = (g.get("paragon") or {}).get("boards") or []
            e, w = self.check(boards)
            self.assertEqual(e, [], f.name)
            self.assertEqual([x for x in w if "overlaps" in x], [], f.name)
            if (g.get("meta") or {}).get("demo"):
                continue
            for b in boards:
                self.assertIn("pathing", b, f"{f.name}: {b['board']}")
                self.assertLessEqual(b["pathing"]["points"], b["pathing"]["points_unrotated"], f"{f.name}: {b['board']}")


if __name__ == "__main__":
    unittest.main()
