"""Aspect slot rules: an aspect may only sit on a gear slot the game lets it be imprinted on
(run: python -m unittest discover -s tests)."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

import aspect_slots  # noqa: E402
import render_build  # noqa: E402
from backfill_aspect_slots import fix_list  # noqa: E402
from theorycraft.gamedata import assumptions, load_class  # noqa: E402
from theorycraft.guide import build_guide  # noqa: E402
from theorycraft.optimizer import search  # noqa: E402
from theorycraft.stages import gear_slots  # noqa: E402


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" in d:
            yield p, d


class GameData(unittest.TestCase):
    def test_every_aspect_has_slots(self):
        for p in sorted((ROOT / "data" / "gamedata").glob("*.json")):
            for a in json.loads(p.read_text(encoding="utf-8")).get("aspects", []):
                self.assertTrue(a.get("slots"), f"{p.name}: {a['name']} has no slots")
                self.assertTrue(set(a["slots"]) <= set(aspect_slots.CATEGORIES), a["name"])

    def test_known_aspects(self):
        dis = aspect_slots.aspect("Aspect of Disobedience")
        self.assertEqual(dis["type"], "Defensive")
        self.assertNotIn("Boots", dis["slots"])
        self.assertIn("Chest", dis["slots"])
        self.assertEqual(aspect_slots.aspect("Ravenous Aspect")["slots"], ["Ring", "Amulet"])
        for a in aspect_slots.table().values():
            self.assertIn("Amulet", a["slots"], a["name"])  # every aspect fits the Amulet
        # written as "X Aspect", "Aspect of X" or with a note in brackets
        self.assertIsNotNone(aspect_slots.aspect("Aspect of Malice (Horadric)"))
        self.assertIsNone(aspect_slots.aspect("Fist of the Iron Rose"))


class Labels(unittest.TestCase):
    def test_label_groups(self):
        g = aspect_slots.label_groups
        self.assertEqual(g("Boots"), [{"Boots"}])
        self.assertEqual(g("Ring 2"), [{"Ring"}])
        self.assertEqual(g("Weapon (2H)"), [{"Weapon"}])
        self.assertEqual(g("Ranged Weapon"), [{"Weapon"}])
        self.assertEqual(g("Chest Armor"), [{"Chest"}])
        self.assertEqual(g("Helm / Chest / Pants"), [{"Helm"}, {"Chest"}, {"Pants"}])
        self.assertEqual(g("Ring 1 (or Gloves)"), [{"Ring"}, {"Gloves"}])
        self.assertEqual(g("Offhand", "Sorcerer"), [{"Weapon"}])  # Focus
        self.assertEqual(g("Offhand", "Necromancer"), [{"Weapon", "Shield"}])
        self.assertEqual(g("Shield", "Paladin"), [{"Shield"}])
        self.assertEqual(g("Any"), [])
        self.assertEqual(g("Talisman (Seal)"), [])

    def test_slot_problem(self):
        self.assertIn("cannot go on 'Boots'", aspect_slots.slot_problem("Rogue", "Aspect of Disobedience", "Boots"))
        self.assertIsNone(aspect_slots.slot_problem("Rogue", "Aspect of Disobedience", "Chest"))
        self.assertIsNotNone(aspect_slots.slot_problem("Rogue", "Aspect of Encircling Blades", "Helm / Chest"))
        self.assertIsNone(aspect_slots.slot_problem("Rogue", "Rustbitten Dirk", "Boots"))  # uniques are not checked


class Guides(unittest.TestCase):
    def test_no_guide_puts_an_aspect_on_a_wrong_slot(self):
        for p, d in guides():
            self.assertEqual(aspect_slots.guide_problems(d), [], p.name)

    def test_render_rejects_wrong_slot(self):
        p, d = next((p, d) for p, d in guides() if p.name == "dance-of-knives-rogue-overall-meta.json")
        bad = copy.deepcopy(d)
        boots = next(s for s in bad["gear"]["slots"] if s["slot"] == "Boots")
        boots["item"] = "Aspect of Disobedience"
        errors, _ = render_build.validate(bad)
        self.assertTrue(any("Aspect of Disobedience" in e and "Boots" in e for e in errors), errors)

    def test_backfill_moves_instead_of_dropping(self):
        slots = [{"slot": "Chest", "item": "Aspect of Encircling Blades", "rarity": "Legendary"},
                 {"slot": "Ring", "item": "Aspect of Disobedience", "rarity": "Legendary"},
                 {"slot": "Boots", "item": "Rare Boots", "rarity": "Rare", "temper": "kept"}]
        moves, unplaced = fix_list(slots, "Rogue")
        self.assertEqual(unplaced, [])
        self.assertEqual([s["item"] for s in slots], ["Aspect of Disobedience", "Aspect of Encircling Blades", "Rare Boots"])
        self.assertEqual(slots[2]["temper"], "kept")


class Engine(unittest.TestCase):
    def test_assign_respects_slots(self):
        data = load_class("Rogue")
        by = {a["name"]: a for a in data["aspects"]}
        asp = [by["Aspect of Disobedience"], by["Aspect of Encircling Blades"]]
        self.assertIsNone(aspect_slots.assign(asp, ["Boots", "Helm"], "Rogue"))
        self.assertEqual(aspect_slots.assign(asp, ["Gloves", "Helm"], "Rogue"), ["Helm", "Gloves"])

    def test_search_places_aspects_on_allowed_slots(self):
        A = assumptions()
        res = search("Rogue", "overall", top=1, only_mains=["Dance of Knives"])
        self.assertTrue(res)
        for r in res:
            for s in gear_slots(r["build"], A):
                self.assertIsNone(aspect_slots.slot_problem("Rogue", s["item"], s["slot"]), s)
            g = build_guide(r, objective="overall")
            self.assertEqual(aspect_slots.guide_problems(g), [])


if __name__ == "__main__":
    unittest.main()
