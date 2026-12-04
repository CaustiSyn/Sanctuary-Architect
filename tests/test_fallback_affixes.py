"""Fallback affixes (5th and 6th stat per gear slot) come from the game's affix pool and fit the build."""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skill", "scripts"))
import fallback_affixes as F  # noqa: E402
import gear_stages  # noqa: E402


def guide(slots, cls="Rogue", priority=()):
    return {"meta": {"class": cls, "build_name": f"Dance of Knives {cls}", "archetype": ""},
            "skills": {"bar": [{"slot": "RMB", "name": "Dance of Knives", "note": "Main damage"}]},
            "stats": {"priority": [{"stat": p} for p in priority]},
            "gear": {"slots": slots}}


class PoolTest(unittest.TestCase):
    def test_pool_is_per_slot_and_class(self):
        self.assertIn("Critical Strike Chance", F.pool("Rogue", "Gloves"))
        self.assertNotIn("Critical Strike Chance", F.pool("Rogue", "Pants"))
        self.assertIn("Dexterity", F.pool("Rogue", "Helm"))
        self.assertNotIn("Dexterity", F.pool("Sorcerer", "Helm"))
        self.assertIn("Lightning Damage Multiplier", F.pool("Sorcerer", "Ring"))
        self.assertNotIn("Lightning Damage Multiplier", F.pool("Rogue", "Ring"))
        self.assertIn("Ranks to Dance of Knives", F.pool("Rogue", "Gloves"))
        self.assertIn("Movement Speed", F.pool("Rogue", "Boots"))

    def test_slot_mapping(self):
        self.assertEqual(F.pool_slot("Rogue", {"slot": "Off-Hand"}), "Weapon1H")
        self.assertEqual(F.pool_slot("Barbarian", {"slot": "Two-Handed Slashing"}), "Weapon2H")
        self.assertEqual(F.pool_slot("Sorcerer", {"slot": "Offhand"}), "Focus")
        self.assertEqual(F.pool_slot("Necromancer", {"slot": "Offhand", "item": "Rare Shield"}), "Shield")
        self.assertIsNone(F.pool_slot("Rogue", {"slot": "Talisman"}))

    def test_short_names_match(self):
        self.assertTrue(F.same("Critical Strike Damage", "Critical Strike Damage Multiplier"))
        self.assertTrue(F.same("Ranks of Core Skill", "Ranks to Core Skills"))
        self.assertFalse(F.same("Ranks to Core Skills", "Core Skill Damage"))


class PickTest(unittest.TestCase):
    def test_two_new_rollable_picks(self):
        s = {"slot": "Gloves", "rarity": "Legendary",
             "affixes": ["Critical Strike Chance", "Attack Speed", "Ranks to Dance of Knives", "Dexterity"]}
        fb = F.pick(guide([s], priority=["Vulnerable Damage Multiplier"]), s)
        self.assertEqual(len(fb), 2)
        self.assertEqual(fb[0], "Vulnerable Damage Multiplier")  # stat priority first
        for a in fb:
            self.assertIn(a, F.pool("Rogue", "Gloves"))
            self.assertNotIn(a, s["affixes"])

    def test_off_build_stats_skipped(self):
        s = {"slot": "Ring 1", "rarity": "Rare", "affixes": ["Critical Strike Chance"]}
        fb = F.pick(guide([s]), s, n=20)
        self.assertNotIn("Strength", fb)
        self.assertNotIn("Fire Damage Multiplier", fb)

    def test_fixed_items_get_none(self):
        for r in ("Unique", "Mythic"):
            s = {"slot": "Helm", "rarity": r, "affixes": ["Maximum Life"]}
            self.assertEqual(F.pick(guide([s]), s), [])

    def test_problems_flag_bad_fallbacks(self):
        s = {"slot": "Pants", "rarity": "Legendary", "affixes": ["Maximum Life"],
             "fallback_affixes": ["Critical Strike Chance", "Maximum Life", "Armor"]}
        d = guide([s])
        errs, _ = F.problems(d, [{"key": "final", "slots": [s]}])
        self.assertTrue(any("does not roll" in e for e in errs))
        self.assertTrue(any("already one of" in e for e in errs))
        self.assertTrue(any("3 fallback" in e for e in errs))


class GuidesTest(unittest.TestCase):
    def test_every_guide_has_valid_fallbacks(self):
        for p in glob.glob(os.path.join(ROOT, "guides", "*", "*.json")):
            if p.endswith("index.json"):
                continue
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            stages = gear_stages.resolved(d)
            errs, _ = F.problems(d, stages)
            self.assertEqual(errs, [], p)
            for st in stages:
                for s in st["slots"]:
                    if (s.get("rarity") or "").lower() in ("rare", "legendary") and F.pool_slot(d["meta"]["class"], s):
                        self.assertEqual(len(s.get("fallback_affixes") or []), 2, f"{p} {st['key']} {s['slot']}")


if __name__ == "__main__":
    unittest.main()
