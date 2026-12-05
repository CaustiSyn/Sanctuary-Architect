"""Paragon optimiser (tools/paragon_autopath.py): exact cheapest trees, glyph attribute
requirements from game data, attach-gate search, leveling routes cut back from the endgame one,
and the Rogue guides it produced."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("paragon_autopath", ROOT / "tools" / "paragon_autopath.py")
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)


class Steiner(unittest.TestCase):
    def test_tree_shares_a_trunk(self):
        # The Legendary node and a Rare sit at the ends of two arms off one trunk to the socket.
        cells = [
            "L.....R",
            "S.....S",
            "SSSSSSS",
            "...S...",
            "...G...",
            ".......",
            ".......",
        ]
        legend = {"R": {"t": "rare", "n": "Rare"}}
        b = ap.Board(cells, legend, radius=10)
        tree, missed = b.steiner([])
        self.assertEqual(missed, [])
        # L, R, two S under them, the 7-wide row, the trunk S: socket is free
        self.assertEqual(b.points(tree), 2 + 2 + 7 + 1)

    def test_gates_are_optional_terminals(self):
        cells = ["..E..", "..S..", "ESGSE", "..S..", "..E.."]
        b = ap.Board(cells, {})
        self.assertEqual(b.points(b.route("S", [])[0]), 2)
        self.assertEqual(b.points(b.route("S", ["N", "E"])[0]), 6)


class GlyphRequirement(unittest.TestCase):
    CELLS = [
        "D D D D".replace(" ", "."),
        "SSSSSSS",
        "SSSGSSS",
        "...E...",
        ".......",
        ".......",
        ".......",
    ]

    def test_augment_meets_the_attribute_and_marks_it(self):
        b = ap.Board(self.CELLS, {}, radius=4)
        need = {"attribute": "Dexterity", "amount": 10}
        tree, missed = b.route("S", [], need)
        self.assertEqual(missed, [])
        dex = sum(b.attrs(p).get("Dexterity", 0) for p in tree if b.in_radius(p))
        self.assertGreaterEqual(dex, 10)
        m = ap.mask(b, tree, need)
        self.assertEqual(sum(r.count("a") for r in m), 2)  # the two +5 Dexterity nodes in radius 4

    def test_unmeetable_requirement_is_reported(self):
        b = ap.Board(self.CELLS, {}, radius=4)
        _, missed = b.route("S", [], {"attribute": "Willpower", "amount": 25})
        self.assertIn("glyph requirement", missed)

    def test_rogue_glyph_rules_come_from_game_data(self):
        rules = ap.glyph_rules("rogue")
        self.assertEqual(rules["versatility"]["requires"], {"attribute": "Dexterity", "amount": 40})
        self.assertEqual(rules["tracker"]["requires"], {"attribute": "Intelligence", "amount": 25})
        self.assertEqual(rules["efficacy"]["boosts_nodes"], "rare")
        # "For every 5 <attribute> purchased within range" glyphs keep scaling past the threshold;
        # node-boost glyphs do not
        self.assertEqual(rules["tracker"]["scales_with"], {"attribute": "Intelligence", "per": 5})
        self.assertIsNone(rules["efficacy"]["scales_with"])

    def test_scaling_attribute_can_differ_from_threshold(self):
        f = ap.glyph_rules("spiritborn")["fulminate"]
        self.assertEqual(f["requires"]["attribute"], "Dexterity")
        self.assertEqual(f["scales_with"]["attribute"], "Intelligence")
        legend = {"i": {"t": "magic", "x": "+10 Intelligence"}, "d": {"t": "magic", "x": "+10 Dexterity"}}
        b = ap.Board(["...", "iGd", "..."], legend, radius=3)
        self.assertEqual(b.boost(f), 2)  # 10 Intelligence / 5; the Dexterity node adds nothing

    def test_magic_and_rare_attribute_values(self):
        legend = {"a": {"t": "magic", "x": "+7 Strength"}, "b": {"t": "rare", "x": "+10 Dexterity; bonus"}}
        b = ap.Board(["aGb"], legend)
        self.assertEqual(b.attrs((0, 0)), {"Strength": 7})
        self.assertEqual(b.attrs((0, 2)), {"Dexterity": 10})


class Layout(unittest.TestCase):
    START = ["..E..", "..S..", "..G..", "..S..", "..O.."]
    # Socket right next to the W gate, Legendary next to the E gate: whichever gate is the way in,
    # the other end has to be walked to. A third board fits better on one side than the other.
    TOY = ["..E..", "..S..", "EGSLE", "..S..", "..E.."]

    def guide(self, n_extra=2):
        boards = [{"order": 1, "board": "Starting Board", "layout": {"cells": self.START}}]
        for k in range(n_extra):
            boards.append({"order": k + 2, "board": f"Toy{k}", "attach": {"to": k + 1, "dir": "N"},
                           "layout": {"cells": self.TOY}})
        return {"meta": {"class": "Nobody", "ai_crafted": True}, "paragon": {"boards": boards}}

    def test_layouts_follow_the_gate_rules(self):
        p = ap.Planner(self.guide(3))
        lays = list(p.layouts())
        self.assertTrue(lays)
        for lay in lays:
            self.assertEqual(lay[0], (0, "N"))  # only the Starting Board's top gate
            used = {}
            for i, (j, d) in enumerate(lay, start=1):
                self.assertNotIn(d, used.setdefault(j, set()))
                used[j].add(d)

    def test_plan_is_never_worse_than_the_written_layout(self):
        g = self.guide(3)
        p = ap.Planner(g)
        cur = p.evaluate(p.current_layout(), [b.get("glyph", "") for b in g["paragon"]["boards"]])[2]
        ap.autopath(g, log=lambda *_: None)
        self.assertLessEqual(ap.total(g), cur)


class Follow(unittest.TestCase):
    def test_leveling_route_is_a_subset_of_the_endgame_route(self):
        lev = json.loads((ROOT / "guides" / "rogue" / "dance-of-knives-rogue-leveling-meta.json").read_text(encoding="utf-8"))
        end = json.loads((ROOT / "guides" / "rogue" / "dance-of-knives-rogue-overall-meta.json").read_text(encoding="utf-8"))
        self.assertEqual(lev["paragon"].get("follows"), "dance-of-knives-rogue-overall-meta")
        eb = {b["board"]: b for b in end["paragon"]["boards"]}
        for b in lev["paragon"]["boards"]:
            e = eb[b["board"]]
            self.assertEqual(b.get("rotation", 0), e.get("rotation", 0), b["board"])
            self.assertEqual(b.get("glyph"), e.get("glyph"), b["board"])
            # at every glyph radius the leveling route is the endgame route cut back
            lb, ebr = b.get("allocated_by_radius") or {}, e.get("allocated_by_radius") or {}
            for r in lb:
                self.assertLessEqual(ap.unmask(lb[r]), ap.unmask(ebr[r]), f"{b['board']} radius {r}")
            r = str(ap.radius_for(b.get("glyph_plan_level") or 15))
            self.assertLessEqual(ap.unmask(b["allocated"]), ap.unmask(ebr.get(r) or e["allocated"]), b["board"])


class RogueGuides(unittest.TestCase):
    """Every Rogue guide reaches each board's key nodes and switches each glyph on."""

    def test_key_nodes_and_glyph_requirements(self):
        for f in sorted((ROOT / "guides" / "rogue").glob("*.json")):
            g = json.loads(f.read_text(encoding="utf-8"))
            p = ap.Planner(g)
            for i, b in enumerate(g["paragon"]["boards"]):
                m, t = p.models[i], ap.unmask(b["allocated"])
                for node in m.sockets + m.legendary + m.rares:
                    self.assertIn(node, t, f"{f.name}: {b['board']} misses {m.kind(*node)} at {node}")
                need = p.need(b.get("glyph"))
                if need:
                    have = sum(m.attrs(x).get(need["attribute"], 0) for x in t if m.in_radius(x))
                    self.assertGreaterEqual(have, need["amount"], f"{f.name}: {b['board']} glyph {b.get('glyph')}")
                self.assertEqual(b["pathing"]["points"], m.points(t), f"{f.name}: {b['board']}")

    def test_every_socket_holds_a_glyph(self):
        for f in sorted((ROOT / "guides" / "rogue").glob("*.json")):
            g = json.loads(f.read_text(encoding="utf-8"))
            for b in g["paragon"]["boards"]:
                self.assertTrue(b.get("glyph"), f"{f.name}: {b['board']} has an empty glyph socket")


if __name__ == "__main__":
    unittest.main()
