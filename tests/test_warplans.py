"""War Plans trees (game data) and the recommended point plans."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import warplans_plan as wp  # noqa: E402

PURPOSES = ["Overall", "Speedfarming", "Bossing", "Endgame Push", "Leveling"]


class Trees(unittest.TestCase):
    def test_nine_trees_from_game_data(self):
        t = wp.load_trees()
        ids = [x["id"] for x in t["trees"]]
        self.assertEqual(sorted(ids), sorted(["tactics", "seasonal", "helltide", "nmd", "pit", "undercity", "lair", "hordes", "whispers"]))
        by = {x["id"]: x for x in t["trees"]}
        self.assertEqual(by["tactics"]["points"], 12)
        self.assertEqual(by["seasonal"]["points"], 132)
        for x in t["trees"]:
            self.assertEqual(sum(n.get("t") == "root" for n in x["nodes"]), 1, x["id"])
            for a, b in x["edges"]:
                self.assertLess(max(a, b), len(x["nodes"]))
            for n in x["nodes"]:
                if n.get("t") == "node":
                    self.assertTrue(n["n"] and n["d"] and n["d"][0], (x["id"], n))
                    self.assertNotIn("SF_", " ".join(n["d"]), (x["id"], n["n"]))

    def test_screenshot_icons_exist(self):
        t = wp.load_trees()
        for x in t["trees"]:
            if x["id"] in ("tactics", "seasonal"):
                for n in x["nodes"]:
                    if n.get("t") == "node":
                        self.assertTrue(n.get("icon"), (x["id"], n["n"]))
                        self.assertTrue((wp.ICONS / f"{n['icon']}.webp").exists(), n["icon"])


class Plans(unittest.TestCase):
    def test_every_focus_plan_is_legal_and_fills_the_trees(self):
        for p in PURPOSES:
            payload, errs = wp.plan({"meta": {"purpose": p}})
            self.assertEqual(errs, [], p)
            for t in payload["trees"]:
                if t["id"] == "seasonal" and p == "Leveling":
                    continue  # leveling stops at the hand-off to the endgame plan
                self.assertEqual(t["spent"], t["points"], (p, t["id"]))

    def test_points_go_straight_to_each_node(self):
        """Syl, 2026-12-04: no spreading 1 point over many nodes and coming back later. Each plan
        takes a node to its final rank in one go before the next node."""
        plans = wp.load_plans()["trees"]
        for tid, table in plans.items():
            for key, steps in table.items():
                names = [s["node"].lower() for s in steps]
                dup = sorted({n for n in names if names.count(n) > 1})
                self.assertEqual(dup, [], f"{tid}/{key} comes back to {dup}: merge into one step with 'to'")

    def test_rules_are_enforced(self):
        bad = {"meta": {"purpose": "Overall"}, "war_plans": {
            "helltide": [{"node": "Bursting Brood"}],                       # not connected
            "pit": [{"node": "Choron's Blessing"}, {"node": "Choron's Blessing", "to": 3}],  # past max
            "nmd": [{"node": "Goblinfall"}, {"node": "Horadric Hunter"}, {"node": "Altar of Avarice"}, {"node": "Cipher Maps"}],  # exclusive
            "tactics": [{"node": "Helltide", "to": 3}, {"node": "The Pit", "to": 3}, {"node": "Lair Bosses", "to": 3},
                        {"node": "Undercity", "to": 3}, {"node": "Gem Rewards"}],  # 13 points
            "whispers": [{"node": "No Such Node"}]}}
        _, errs = wp.plan(bad)
        text = "\n".join(errs)
        for frag in ("not connected", "max is 1", "exclusive", "only grants 12", "no node named"):
            self.assertIn(frag, text)

    def test_guide_override_replaces_one_tree(self):
        payload, errs = wp.plan({"meta": {"purpose": "Bossing"}, "war_plans": {"focus": ["pit"], "pit": [{"node": "Choron's Blessing", "why": "x"}]}})
        self.assertEqual(errs, [])
        pit = [t for t in payload["trees"] if t["id"] == "pit"][0]
        self.assertEqual(pit["spent"], 1)
        self.assertEqual(payload["focus"], ["pit"])

    def test_leveling_stages(self):
        payload, _ = wp.plan({"meta": {"purpose": "Leveling"}})
        self.assertEqual([s[0] for s in payload["stages"]], ["starter", "legendary", "transition"])
        for t in payload["trees"]:
            for r in t["steps"]:
                self.assertIn(r["stage"], ("starter", "legendary", "transition"))

    def test_every_guide_renders_the_page(self):
        import render_build
        for p in sorted((ROOT / "guides").glob("*/*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            self.assertEqual(wp.plan(d)[1], [], p.name)
            html = render_build.render(d)
            self.assertIn('"_war_plans"', html, p.name)


if __name__ == "__main__":
    unittest.main()
