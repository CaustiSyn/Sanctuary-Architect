"""Skill tree layouts and the level-by-level point planner."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import skilltree_plan as stp  # noqa: E402

CLASSES = ["barbarian", "druid", "necromancer", "paladin", "rogue", "sorcerer", "spiritborn", "warlock"]


class TreeFiles(unittest.TestCase):
    def test_every_class_has_a_tree(self):
        for c in CLASSES:
            t = stp.load_tree(c)
            self.assertIsNotNone(t, c)
            kinds = {n["t"] for n in t["nodes"]}
            self.assertEqual(kinds, {"hub", "skill", "gate", "mod"}, c)
            self.assertEqual(sum(n["t"] == "hub" for n in t["nodes"]), 6, c)
            self.assertGreaterEqual(sum(n["t"] == "skill" for n in t["nodes"]), 20, c)
            self.assertEqual(len(t["rank_cap"]), t["max_level"], c)

    def test_links_and_gates_are_consistent(self):
        for c in CLASSES:
            t = stp.load_tree(c)
            N = t["nodes"]
            for a, b in t["edges"] + t["hub_edges"]:
                self.assertLess(max(a, b), len(N))
            for n in N:
                if n["t"] != "hub":
                    self.assertIn("p", n, f"{c}: {n.get('n')} has no parent")
                    self.assertGreaterEqual(n["req"], N[n["p"]]["req"], f"{c}: {n.get('n')} opens before its parent")
                if n["t"] == "mod":
                    self.assertTrue(n.get("skill"), f"{c}: modifier {n.get('n')} has no skill")


def guide(cls, allocation, bar=None):
    return {"meta": {"class": cls}, "skills": {"allocation": allocation, "bar": bar or []}}


class Planner(unittest.TestCase):
    def setUp(self):
        self.tree = stp.load_tree("Sorcerer")
        self.N = self.tree["nodes"]

    def test_plan_respects_levels_points_and_choices(self):
        g = guide("Sorcerer", [
            {"skill": "Fire Bolt", "modifiers": ""},
            {"skill": "Fireball", "modifiers": "Variant: Meteoric / Cooldown"},
            {"skill": "Flame Shield", "modifiers": "Healing / Cooldown Reduction"},  # one pair: second is skipped
        ])
        plan, notes = stp.plan(g, self.tree)
        self.assertTrue(plan)
        levels = [p["level"] for p in plan]
        self.assertEqual(levels, sorted(levels))
        self.assertEqual(len(levels), len(set(levels)), "one point per level")
        taken, groups = set(), set()
        for p in plan:
            n = self.N[p["node"]]
            self.assertGreaterEqual(p["level"], n["req"], p)
            if n["t"] == "mod":
                self.assertIn(stp.Tree(self.tree).skill(n["skill"]), taken, "modifier before its skill")
            if n.get("g") is not None:
                self.assertNotIn(n["g"], groups, "two picks from one choice")
                groups.add(n["g"])
            taken.add(p["node"])
        self.assertTrue(any("Cooldown Reduction" in x for x in notes), notes)

    def test_mod_name_cleanup(self):
        self.assertEqual(stp.mod_names("Fortify (6) / Fury Cost Reduction (10) / Variant: Flurry (15), swapped at 32"),
                         ["Fortify", "Fury Cost Reduction", "Flurry"])

    def test_explicit_tree_plan_is_used_as_written(self):
        g = {"meta": {"class": "Sorcerer"}, "skills": {"tree_plan": [
            {"level": 2, "skill": "Spark", "pick": "Unlock"},
            {"level": 5, "skill": "Spark", "pick": "Modifier: Additional Hits"}]}}
        plan, notes = stp.plan(g, self.tree)
        self.assertEqual([p["level"] for p in plan], [2, 5])
        self.assertEqual(notes, [])


class Guides(unittest.TestCase):
    def test_every_real_guide_gets_a_plan(self):
        for f in sorted((ROOT / "guides").glob("*/*.json")):
            g = json.loads(f.read_text(encoding="utf-8"))
            if not (g.get("skills") or {}).get("allocation"):
                continue
            plan, _ = stp.plan(g, stp.load_tree(g["meta"]["class"]))
            self.assertGreaterEqual(len(plan), 4, f.name)


if __name__ == "__main__":
    unittest.main()
