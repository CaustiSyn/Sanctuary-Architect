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


class Respecs(unittest.TestCase):
    """A point that is moved, removed or swapped while leveling comes off the tree at that level."""

    def setUp(self):
        self.tree = stp.load_tree("Barbarian")
        self.N = self.tree["nodes"]

    def held(self, plan, level):
        on = set()
        for p in plan:
            if p["level"] > level:
                break
            (on.discard if p.get("action") == "remove" else on.add)(p["node"])
        return {self.N[i]["n"] for i in on}

    def test_swap_text_in_allocation(self):
        self.assertEqual(stp.mod_specs("Fortify (6) / Variant: Flurry (15), swapped to Slice and Dice at 32"),
                         [("Fortify", []), ("Flurry", [("Slice and Dice", 32)])])
        self.assertEqual(stp.mod_specs("Bawl (16), swapped to Raging (34)"), [("Bawl", [("Raging", 34)])])
        self.assertEqual(stp.mod_specs("Variant: Echo (16), Primer (34)"), [("Echo", [("Primer", 34)])])
        g = guide("Barbarian", [{"skill": "Lunging Strike"},
                                {"skill": "Double Swing", "modifiers": "Variant: Flurry (15), swapped to Slice and Dice at 32"}])
        plan, notes = stp.plan(g, self.tree)
        self.assertIn("Flurry", self.held(plan, 31))
        self.assertNotIn("Slice and Dice", self.held(plan, 31))
        self.assertNotIn("Flurry", self.held(plan, 32))
        self.assertIn("Slice and Dice", self.held(plan, 32))
        rm = [p for p in plan if p.get("action") == "remove"]
        self.assertEqual([(p["level"], self.N[p["node"]]["n"]) for p in rm], [(32, "Flurry")])

    def test_until_level_removes_skill_and_its_modifiers(self):
        g = guide("Barbarian", [{"skill": "Lunging Strike", "modifiers": "Berserking"},
                                {"skill": "Double Swing", "modifiers": "Fortify", "until_level": 20},
                                {"skill": "Whirlwind", "modifiers": "Movement Speed", "from_level": 20}])
        plan, _ = stp.plan(g, self.tree)
        self.assertTrue({"Double Swing", "Fortify"} <= self.held(plan, 19))
        self.assertFalse({"Double Swing", "Fortify"} & self.held(plan, 20))
        self.assertNotIn("Whirlwind", self.held(plan, 19))
        self.assertIn("Whirlwind", self.held(plan, 20))
        # refunded points pay for the new skill at once, and the budget is never exceeded
        held = 0
        for p in plan:
            held += -1 if p.get("action") == "remove" else 1
            self.assertLessEqual(held, p["level"] - 1)

    def test_respecs_field_and_level_plan_removals(self):
        g = {"meta": {"class": "Barbarian", "purpose": "Leveling"}, "skills": {
            "level_plan": [{"level": 2, "skill": "Lunging Strike", "pick": "Unlock"},
                           {"level": 3, "skill": "Double Swing", "pick": "Unlock"},
                           {"level": 25, "skill": "Double Swing", "pick": "Remove: Skill", "action": "remove"}],
            "respecs": [{"level": 30, "skill": "Lunging Strike", "remove": "Skill"}]}}
        plan, _ = stp.plan(g, self.tree)
        self.assertIn("Double Swing", self.held(plan, 24))
        self.assertNotIn("Double Swing", self.held(plan, 25))
        self.assertIn("Lunging Strike", self.held(plan, 29))
        self.assertNotIn("Lunging Strike", self.held(plan, 30))

    def test_explicit_tree_plan_removal(self):
        g = {"meta": {"class": "Barbarian"}, "skills": {"tree_plan": [
            {"level": 2, "skill": "Double Swing", "pick": "Unlock"},
            {"level": 6, "skill": "Double Swing", "pick": "Modifier: Fortify"},
            {"level": 10, "skill": "Double Swing", "pick": "Remove", "action": "remove"}]}}
        plan, notes = stp.plan(g, self.tree)
        self.assertEqual(notes, [])
        self.assertEqual(self.held(plan, 9), {"Double Swing", "Fortify"})
        self.assertEqual(self.held(plan, 10), set())

    def test_double_swing_leveling_guide_swaps(self):
        g = json.loads((ROOT / "guides" / "barbarian" / "double-swing-barbarian-leveling.json").read_text(encoding="utf-8"))
        plan, _ = stp.plan(g, self.tree)
        for before, after, lv in (("Flurry", "Slice and Dice", 32), ("Bawl", "Raging", 34), ("Deep Impact", "Full Throttle", 40)):
            self.assertIn(before, self.held(plan, lv - 1))
            self.assertNotIn(before, self.held(plan, lv))
            self.assertIn(after, self.held(plan, lv))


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
