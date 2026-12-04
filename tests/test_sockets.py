"""Socket rules: which gear slots take sockets, how many, and what fills them
(run: python -m unittest discover -s tests)."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

import gear_stages  # noqa: E402
import render_build  # noqa: E402
import sockets  # noqa: E402
from backfill_sockets import fill, gem_for  # noqa: E402


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" in d:
            yield p, d


class Rules(unittest.TestCase):
    def test_caps(self):
        m = sockets.max_sockets
        self.assertEqual(m("Helm"), 2)
        self.assertEqual(m("Chest Armor"), 2)
        self.assertEqual(m("Pants"), 2)
        self.assertEqual(m("Gloves"), 0)
        self.assertEqual(m("Boots"), 0)
        self.assertEqual(m("Ring 1"), 1)
        self.assertEqual(m("Amulet"), 1)
        self.assertEqual(m("Weapon 1", "Rogue"), 1)
        self.assertEqual(m("Off-Hand", "Rogue"), 1)
        self.assertEqual(m("Ranged", "Rogue"), 2)
        self.assertEqual(m("Two-Handed Slashing", "Barbarian"), 2)
        self.assertEqual(m("Weapon (2H)"), 2)
        self.assertEqual(m("Focus", "Sorcerer"), 1)
        self.assertIsNone(m("Talisman"))

    def test_parse(self):
        p = sockets.parse("Ruby / Runes: Cir + Xal")
        self.assertEqual([f["name"] for f in p["options"][0]], ["Ruby"])
        self.assertEqual([(f["name"], f["kind"]) for f in p["options"][1]], [("Cir", "rune"), ("Xal", "rune")])
        p = sockets.parse("Zan + Que (midgame)")
        self.assertEqual(len(p["options"][0]), 2)
        self.assertEqual(p["note"], "midgame")
        self.assertEqual(len(sockets.parse("2x Grand Emerald")["options"][0]), 2)
        self.assertEqual(sockets.parse("")["options"], [])

    def test_plan_fills_every_socket(self):
        k = sockets.plan({"slot": "Helm", "socket": "Grand Emerald"})
        self.assertEqual([f["name"] for f in k["fills"]], ["Grand Emerald", "Grand Emerald"])
        k = sockets.plan({"slot": "Helm"})
        self.assertEqual(k["fills"], [{}, {}])  # two open sockets
        k = sockets.plan({"slot": "Chest", "socket": "Runes: Igni + Vex"})
        self.assertEqual([f["kind"] for f in k["fills"]], ["rune", "rune"])
        self.assertEqual(sockets.plan({"slot": "Boots"})["max"], 0)

    def test_problems(self):
        self.assertIn("cannot have sockets", sockets.slot_problem({"slot": "Gloves", "socket": "Grand Ruby"}))
        self.assertIn("at most 1", sockets.slot_problem({"slot": "Ring 1", "socket": "2x Grand Diamond"}))
        self.assertIsNone(sockets.slot_problem({"slot": "Ranged", "socket": "2x Grand Emerald"}, "Rogue"))
        self.assertIsNone(sockets.slot_problem({"slot": "Gloves", "socket": ""}))


class Guides(unittest.TestCase):
    def test_guides_follow_socket_rules(self):
        for p, d in guides():
            self.assertEqual(sockets.problems(d, gear_stages.resolved(d)), [], p.name)

    def test_render_rejects_socketed_gloves(self):
        _, d = next((p, d) for p, d in guides() if p.stem == "poison-flurry-rogue-bossing")
        d = copy.deepcopy(d)
        for st in d["gear"]["stages"]:
            for s in st.get("slots") or []:
                if s["slot"] == "Gloves":
                    s["socket"] = "Grand Emerald"
        errors, _ = render_build.validate(d)
        self.assertTrue(any("Gloves cannot have sockets" in e for e in errors))

    def test_page_shows_sockets(self):
        _, d = next((p, d) for p, d in guides() if p.stem == "dance-of-knives-rogue-overall-meta")
        stages = sockets.annotate(d, gear_stages.resolved(d))
        final = next(st for st in stages if st["key"] == "final")
        helm = next(s for s in final["slots"] if s["slot"] == "Helm")
        self.assertEqual(helm["_sockets"]["max"], 2)
        gloves = next(s for s in final["slots"] if s["slot"] == "Gloves")
        self.assertNotIn("_sockets", gloves)
        html = render_build.render(d)
        self.assertIn('"socket": "data:image/png;base64,', html.replace('"socket":"', '"socket": "'))

    def test_backfill_uses_the_guides_gem_plan(self):
        gems = [{"slot": "Weapons", "gem": "Grand Emerald"}, {"slot": "Armor", "gem": "Grand Ruby"},
                {"slot": "Jewelry", "gem": "Grand Diamond"}]
        self.assertEqual(gem_for({"slot": "Pants"}, gems, "Rogue"), "Grand Ruby")
        self.assertEqual(gem_for({"slot": "Ring 2"}, gems, "Rogue"), "Grand Diamond")
        self.assertEqual(gem_for({"slot": "Off-Hand"}, gems, "Rogue"), "Grand Emerald")
        d = {"meta": {"class": "Rogue", "purpose": "Overall"}, "stats": {"gems": gems},
             "gear": {"slots": [{"slot": "Gloves"}, {"slot": "Helm"}, {"slot": "Helm", "socket": "Runes: Igni + Vex"}]}}
        fill(d)
        self.assertNotIn("socket", d["gear"]["slots"][0])
        self.assertEqual(d["gear"]["slots"][1]["socket"], "Grand Ruby")
        self.assertEqual(d["gear"]["slots"][2]["socket"], "Runes: Igni + Vex")


if __name__ == "__main__":
    unittest.main()
