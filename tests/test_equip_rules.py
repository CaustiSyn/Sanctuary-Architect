"""Class equip rules: no guide or engine build may give a class gear it cannot equip
(run: python -m unittest discover -s tests)."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

import equip_rules  # noqa: E402
import render_build  # noqa: E402
from theorycraft.gamedata import CLASSES, load_class  # noqa: E402


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        yield p, json.loads(p.read_text(encoding="utf-8"))


class GameData(unittest.TestCase):
    def test_every_unique_lists_its_classes(self):
        for p in sorted((ROOT / "data" / "gamedata").glob("*.json")):
            for u in json.loads(p.read_text(encoding="utf-8")).get("uniques", []):
                self.assertTrue(u.get("classes"), f"{p.name}: {u['name']} has no classes")

    def test_weapon_types_from_game_data(self):
        _, wt = equip_rules.tables()
        self.assertEqual(wt["Bow"], ["Rogue"])
        self.assertNotIn("Rogue", wt["Sword2H"])
        self.assertIn("Barbarian", wt["Sword2H"])
        self.assertEqual(wt["OffHandTotem"], ["Druid"])

    def test_class_uniques_are_usable_by_their_class(self):
        for cls in CLASSES:
            d = json.loads((ROOT / "data" / "gamedata" / f"{cls.lower()}.json").read_text(encoding="utf-8"))
            for u in d["uniques"]:
                self.assertIn(cls, u["classes"], f"{cls}: {u['name']}")


class Engine(unittest.TestCase):
    def test_engine_only_offers_equippable_uniques(self):
        for cls in CLASSES:
            for u in load_class(cls)["uniques"]:
                self.assertIn(cls, u["classes"], f"{cls} offered {u['name']} ({u['item_type']})")

    def test_grandfather_is_barbarian_not_rogue(self):
        self.assertNotIn("The Grandfather", {u["name"] for u in load_class("Rogue")["uniques"]})
        self.assertIn("The Grandfather", {u["name"] for u in load_class("Barbarian")["uniques"]})


class Guides(unittest.TestCase):
    def test_rules(self):
        self.assertIsNone(equip_rules.unique_problem("Barbarian", "The Grandfather"))
        self.assertIn("Sword2H", equip_rules.unique_problem("Rogue", "The Grandfather"))
        self.assertIn("Sorcerer unique", equip_rules.unique_problem("Rogue", "Fang of the Vipermagi"))
        self.assertIsNone(equip_rules.unique_problem("Rogue", "Not An Item"))
        self.assertIsNotNone(equip_rules.weapon_word_problem("Rogue", "Two-Handed Sword"))
        self.assertIsNone(equip_rules.weapon_word_problem("Rogue", "Bow"))
        self.assertIsNotNone(equip_rules.weapon_word_problem("Sorcerer", "Crossbow"))
        self.assertIsNotNone(equip_rules.weapon_word_problem("Sorcerer", "Quarterstaff"))

    def test_no_guide_has_gear_its_class_cannot_equip(self):
        for p, g in guides():
            if p.name == "index.json":
                continue
            self.assertEqual(equip_rules.guide_problems(g), [], p.name)

    def test_render_rejects_a_two_handed_sword_on_a_rogue(self):
        g = json.loads((ROOT / "guides" / "rogue" / "dance-of-knives-rogue-overall.json").read_text(encoding="utf-8"))
        bad = copy.deepcopy(g)
        bad["gear"]["slots"].append({"slot": "Weapon (2H)", "item": "The Grandfather", "rarity": "Mythic"})
        errors, _ = render_build.validate(bad)
        self.assertTrue(any("The Grandfather" in e for e in errors), errors)
        self.assertFalse([e for e in render_build.validate(g)[0] if "equipped" in e or "cannot use" in e])


if __name__ == "__main__":
    unittest.main()
