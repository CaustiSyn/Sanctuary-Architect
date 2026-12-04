"""Tempering and Masterworking per gear slot: tempers are real manuals for the class and fit the
slot, one temper per item, a Masterwork Capstone target on endgame gear, the engine fills both,
and every guide in the repo passes (run: python -m unittest discover -s tests)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

import gear_stages  # noqa: E402
import render_build  # noqa: E402
import tempering  # noqa: E402
from theorycraft import stages as gstages  # noqa: E402
from theorycraft.gamedata import assumptions  # noqa: E402
from theorycraft.guide import build_guide  # noqa: E402
from theorycraft.optimizer import search  # noqa: E402


def guide(slots, purpose="Overall", cls="Rogue"):
    return {"meta": {"class": cls, "purpose": purpose},
            "gear": {"slots": slots, "stages": [{"key": "starter", "slots": slots}, {"key": "mid", "slots": slots},
                                                 {"key": "final"}]}}


def errors(d):
    return tempering.problems(d, gear_stages.resolved(d))[0]


class GameData(unittest.TestCase):
    def test_every_class_has_manuals_with_slots(self):
        for cls in ["Barbarian", "Druid", "Necromancer", "Paladin", "Rogue", "Sorcerer", "Spiritborn", "Warlock"]:
            ms = tempering.manuals(cls)
            self.assertTrue(ms, cls)
            for m in ms:
                self.assertIn(m["category"], tempering.CATEGORIES, (cls, m["manual"]))
                self.assertTrue(m["slots"], (cls, m["manual"]))
                self.assertTrue(all(a["text"] for a in m["affixes"]), (cls, m["manual"]))

    def test_manual_slots_follow_category(self):
        ms = {m["manual"]: m for m in tempering.manuals("Rogue")}
        self.assertEqual(ms["Worldly Endurance"]["category"], "Defensive")
        self.assertNotIn("Gloves", ms["Worldly Endurance"]["slots"])
        self.assertEqual(ms["Natural Motion"]["slots"], ["Boots", "Amulet"])
        self.assertEqual(ms["Agile Augments"]["slots"], ["Weapon"])

    def test_class_manuals_stay_with_their_class(self):
        self.assertNotIn("Agile Augments", {m["manual"] for m in tempering.manuals("Barbarian")})
        self.assertNotIn("Barbarian Innovation", {m["manual"] for m in tempering.manuals("Sorcerer")})


class InGameNames(unittest.TestCase):
    """Temper lines must be the game's wording. Placeholder affixes ("+100 All Stats") are named
    from the game's AttributeDescriptions templates, never invented from the affix id."""

    def affixes(self, cls):
        return {a["text"]: a for m in tempering.manuals(cls) for a in m["affixes"]}

    def test_projectile_tempers_use_the_cast_twice_line(self):
        rogue = self.affixes("Rogue")
        self.assertIn("Chance for Dance of Knives Projectiles to Cast Twice", rogue)
        self.assertEqual(rogue["Chance for Dance of Knives Projectiles to Cast Twice"]["source"], "template")
        self.assertIn("Chance for Penetrating Shot Projectiles to Cast Twice", rogue)
        self.assertIn("Chance for Rain of Arrows Waves to Cast Twice", rogue)  # per-skill override
        self.assertIn("Shadow Step Cleaves for Damage", rogue)
        self.assertIn("Chance for Ball Lightning Projectiles to Cast Twice", self.affixes("Sorcerer"))

    def test_no_invented_projectile_lines(self):
        for cls, ms in tempering.table()["manuals"].items():
            for m in ms:
                for a in m["affixes"]:
                    self.assertNotIn("Fires Additional Projectiles", a["text"], (cls, m["manual"]))
                    self.assertIn(a.get("source"), {"game", "template", "derived"}, (cls, a))

    def test_near_miss_names_fail(self):
        r = tempering.resolve("Rogue", "Weapon", "Agile Augments: Dance of Knives Fires Additional Projectiles")
        self.assertIn("error", r)
        r = tempering.resolve("Rogue", "Weapon", "Agile Augments: Dance of Knives Projectiles")  # partial
        self.assertIn("error", r)
        r = tempering.resolve("Rogue", "Weapon", "Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice")
        self.assertEqual((r["manual"], r["fits"]), ("Agile Augments", True))
        bad = [{"slot": "Weapon", "item": "x", "rarity": "Legendary", "affixes": ["Attack Speed"],
                "temper": "Agile Augments: Dance of Knives Fires Additional Projectiles", "masterwork": "Attack Speed"}]
        self.assertTrue(any("not a Rogue temper" in e for e in errors(guide(bad))))

    def test_engine_picks_the_real_dok_temper(self):
        weapon, _ = tempering.skill_wants("Rogue", "Dance of Knives")
        self.assertEqual(weapon[0], "Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice")


class Resolve(unittest.TestCase):
    def test_manual_affix_and_legacy_category_forms(self):
        r = tempering.resolve("Rogue", "Helm", "Worldly Endurance: Maximum Life")
        self.assertEqual((r["manual"], r["affix"], r["fits"]), ("Worldly Endurance", "Maximum Life", True))
        r = tempering.resolve("Rogue", "Chest", "Defensive: Maximum Life")
        self.assertEqual(r["manual"], "Worldly Endurance")
        r = tempering.resolve("Rogue", "Weapon 1", "Elemental Surge — Night: Lucky Hit: Chance to Deal Poison Damage")
        self.assertTrue(r["fits"])

    def test_off_hand_is_a_weapon_for_dual_wielders(self):
        self.assertEqual(tempering.slot_type("Off-Hand", "Rogue"), "Weapon")
        self.assertEqual(tempering.slot_type("Off-Hand", "Necromancer"), "Offhand")
        self.assertEqual(tempering.slot_type("Main Hand", "Rogue"), "Weapon")
        self.assertIsNone(tempering.slot_type("Talisman", "Rogue"))


class Rules(unittest.TestCase):
    def ok_slots(self):
        return [{"slot": "Gloves", "item": "x", "rarity": "Legendary", "affixes": ["Critical Strike Chance"],
                 "temper": "Cutthroat Finesse: Cutthroat Critical Strike Chance", "masterwork": "Critical Strike Chance"},
                {"slot": "Boots", "item": "y", "rarity": "Legendary", "affixes": ["Movement Speed"],
                 "temper": "Natural Motion: Movement Speed", "masterwork": "Movement Speed"}]

    def test_valid_guide_passes(self):
        self.assertEqual(errors(guide(self.ok_slots())), [])

    def test_temper_must_fit_the_slot(self):
        s = self.ok_slots()
        s[0]["temper"] = "Worldly Endurance: Maximum Life"  # Defensive manual on gloves
        self.assertTrue(any("cannot be applied to Gloves" in e for e in errors(guide(s))))

    def test_one_temper_per_item(self):
        s = self.ok_slots()
        s[0]["temper"] = ["Worldly Finesse: Vulnerable Damage", "Worldly Finesse: Critical Strike Damage"]
        self.assertTrue(any("one tempered affix" in e for e in errors(guide(s))))

    def test_unknown_or_other_class_temper(self):
        s = self.ok_slots()
        s[0]["temper"] = "Core Augments — Barbarian: Chance for Whirlwind to Deal Double Damage"
        self.assertTrue(any("not a Rogue temper" in e for e in errors(guide(s))))
        s[0]["temper"] = "Worldly Finesse: Chance for Whirlwind to Deal Double Damage"
        self.assertTrue(any("not a Rogue temper" in e for e in errors(guide(s))))

    def test_every_slot_needs_a_temper_and_endgame_a_masterwork(self):
        s = self.ok_slots()
        del s[0]["temper"]
        del s[1]["masterwork"]
        e = errors(guide(s))
        self.assertTrue(any("Gloves: no temper" in x for x in e))
        self.assertTrue(any("Boots: no masterwork" in x for x in e))
        self.assertFalse(any("masterwork" in x for x in errors(guide(s, purpose="Leveling")) if "starter" in x))

    def test_annotate_resolves_for_the_template(self):
        d = guide(self.ok_slots())
        st = tempering.annotate(d, gear_stages.resolved(d))
        self.assertEqual(st[0]["slots"][0]["_temper"]["manual"], "Cutthroat Finesse")
        self.assertIn("Capstone", st[-1]["masterwork_plan"])


class Engine(unittest.TestCase):
    def test_engine_guides_have_valid_tempers(self):
        A = assumptions()
        res = search("Rogue", "overall", A=A, top=1)[0]
        g = build_guide(res, A=A, objective="overall")
        self.assertEqual(errors(g), [])
        final = gear_stages.stage_slots(g, g["gear"]["stages"][-1])
        self.assertTrue(all(s.get("masterwork") for s in final if tempering.slot_type(s["slot"], "Rogue")))
        self.assertTrue(all(":" in r["manual"] or r["manual"] for r in g["stats"]["tempering"]))

    def test_engine_temper_names_are_game_names(self):
        names = gstages.temper_names([{"family": "Damage_Generic_to_Vulnerable"}], "Rogue")
        self.assertEqual(names, ["Worldly Finesse: Vulnerable Damage"])


class Repo(unittest.TestCase):
    def test_every_guide_tempers_every_slot(self):
        for p in sorted((ROOT / "guides").glob("*/*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            e, _ = tempering.problems(d, gear_stages.resolved(d))
            self.assertEqual(e, [], p.name)

    def test_template_renders_forge_box_and_column(self):
        tpl = (ROOT / "skill" / "assets" / "template.html").read_text(encoding="utf-8")
        for needle in ("function forgeBox", "Temper &amp; Masterwork", 'class="tm"', "masterwork_plan"):
            self.assertIn(needle, tpl)
        self.assertEqual(render_build.validate(json.loads((ROOT / "guides" / "rogue" / "poison-flurry-rogue-bossing.json")
                                                          .read_text(encoding="utf-8")))[0], [])


if __name__ == "__main__":
    unittest.main()
