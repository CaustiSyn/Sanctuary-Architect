"""Tempering and Masterworking per gear slot: tempers are real manuals for the class and fit the
slot, one temper per item, a Masterwork Capstone target on endgame gear, the engine fills both,
and every guide in the repo passes (run: python -m unittest discover -s tests)."""
import json
import re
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
    """Temper names are the in-game lines from Syl's screenshots (data/gamedata/tempering_ingame.json).
    The game has no per-skill tempers: 'Chance for Dance of Knives Projectiles to Cast Twice' (PR 55,
    derived from text templates) does not exist and must fail."""

    def test_screenshot_lists(self):
        lists = {l["key"]: l for l in tempering.ingame()["lists"]}
        self.assertEqual(len(lists["weapons"]["affixes"]), 15)  # header reads WEAPONS (15)
        self.assertTrue(lists["weapons"]["complete"])
        names = {a["name"] for l in lists.values() for a in l["affixes"]}
        for n in ("Cutthroat Damage", "Agility Damage", "Critical Strike Damage", "Damage",
                  "Lucky Hit: Chance to Make Enemies Vulnerable", "Attack Speed", "Imbuement Potency"):
            self.assertIn(n, names)
        self.assertFalse([n for n in names if re.search(r"Twice|Size|Double", n)])

    def test_per_skill_tempers_fail_everywhere(self):
        for cls, slot, t in [("Rogue", "Weapon", "Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice"),
                             ("Rogue", "Weapon", "Chance for Dance of Knives Projectiles to Cast Twice"),
                             ("Rogue", "Gloves", "Agile Augments: Chance for Flurry to Hit Twice"),
                             ("Sorcerer", "Weapon", "Chance for Ball Lightning Projectiles to Cast Twice"),
                             ("Sorcerer", "Offhand", "Sorcerer Innovation - Fiery: Incinerate Size"),
                             ("Barbarian", "Weapon", "Core Augments — Barbarian: Chance for Whirlwind to Deal Double Damage"),
                             ("Rogue", "Gloves", "Cutthroat Finesse: Cutthroat Critical Strike Chance"),
                             ("Rogue", "Amulet", "Worldly Stability: Cooldown Reduction")]:
            e, _, _ = tempering.verdict(cls, slot, t)
            self.assertTrue(e, (cls, slot, t))

    def test_in_game_lines_pass_without_manual(self):
        for slot, t in [("Weapon", "Cutthroat Damage"), ("Weapon", "Lucky Hit: Chance to Make Enemies Vulnerable"),
                        ("Gloves", "Critical Strike Damage"), ("Ring", "Vulnerable Damage"), ("Amulet", "Imbuement Potency")]:
            e, w, r = tempering.verdict("Rogue", slot, t)
            self.assertEqual((e, w), ([], []), (slot, t))
            self.assertTrue(r["verified"])
        self.assertEqual(tempering.resolve("Rogue", "Weapon", "Lucky Hit: Chance to Deal Poison Damage")["affix"],
                         "Lucky Hit: Chance to Deal Poisoning Damage")  # alias

    def test_weapons_list_is_weapons_only(self):
        e, _, _ = tempering.verdict("Rogue", "Gloves", "Lucky Hit: Chance to Make Enemies Vulnerable")
        self.assertTrue(any("cannot be applied to Gloves" in x for x in e))

    def test_old_manual_prefix_warns(self):
        e, w, r = tempering.verdict("Rogue", "Gloves", "Worldly Finesse: Vulnerable Damage")
        self.assertEqual(e, [])
        self.assertTrue(any("no manual names" in x for x in w))
        self.assertEqual(tempering.canonical(r), "Vulnerable Damage")

    def test_unverified_slots_warn(self):
        e, _, r = tempering.verdict("Rogue", "Helm", "Worldly Endurance: Maximum Life")
        self.assertEqual(e, [])
        self.assertFalse(r["verified"])
        slots = [{"slot": "Helm", "item": "x", "rarity": "Legendary", "affixes": ["Maximum Life"],
                  "temper": "Worldly Endurance: Maximum Life", "masterwork": "Maximum Life"}]
        w = tempering.problems(guide(slots), gear_stages.resolved(guide(slots)))[1]
        self.assertTrue(any("not yet checked in game" in x for x in w))

    def test_engine_picks_the_skill_tag_line(self):
        weapon, offense = tempering.skill_wants("Rogue", "Dance of Knives", ["Cutthroat", "Imbueable", "Physical"])
        self.assertEqual(weapon[0], "Cutthroat Damage")
        self.assertIn("Physical Damage", offense)
        self.assertEqual(tempering.skill_wants("Barbarian", "Rally", ["Cutthroat"]), ([], []))  # Rogue-only line


class Resolve(unittest.TestCase):
    def test_manual_affix_and_legacy_category_forms(self):
        r = tempering.resolve("Rogue", "Helm", "Worldly Endurance: Maximum Life")
        self.assertEqual((r["manual"], r["affix"], r["fits"]), ("Worldly Endurance", "Maximum Life", True))
        r = tempering.resolve("Rogue", "Chest", "Defensive: Maximum Life")
        self.assertEqual(r["manual"], "Worldly Endurance")
        r = tempering.resolve("Rogue", "Weapon 1", "Elemental Surge — Night: Lucky Hit: Chance to Deal Poison Damage")
        self.assertTrue(r["fits"] and r["verified"])

    def test_off_hand_is_a_weapon_for_dual_wielders(self):
        self.assertEqual(tempering.slot_type("Off-Hand", "Rogue"), "Weapon")
        self.assertEqual(tempering.slot_type("Off-Hand", "Necromancer"), "Offhand")
        self.assertEqual(tempering.slot_type("Main Hand", "Rogue"), "Weapon")
        self.assertIsNone(tempering.slot_type("Talisman", "Rogue"))


class Rules(unittest.TestCase):
    def ok_slots(self):
        return [{"slot": "Gloves", "item": "x", "rarity": "Legendary", "affixes": ["Critical Strike Chance"],
                 "temper": "Cutthroat Damage", "masterwork": "Critical Strike Chance"},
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
        s[0]["temper"] = ["Vulnerable Damage", "Critical Strike Damage"]
        self.assertTrue(any("one tempered affix" in e for e in errors(guide(s))))

    def test_unknown_or_other_class_temper(self):
        s = self.ok_slots()
        s[0]["temper"] = "Core Augments — Barbarian: Chance for Whirlwind to Deal Double Damage"
        self.assertTrue(any("not on the in-game temper lists for Gloves" in e for e in errors(guide(s))))
        s[1]["temper"] = "Barbarian Motion: Leap Cooldown Reduction"  # another class's manual, unverified slot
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
        self.assertEqual((st[0]["slots"][0]["_temper"]["affix"], st[0]["slots"][0]["_temper"]["category"]),
                         ("Cutthroat Damage", "Offensive"))
        self.assertTrue(st[0]["slots"][0]["_temper"]["verified"])
        self.assertFalse(st[0]["slots"][1]["_temper"]["verified"])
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
        self.assertEqual(names, ["Vulnerable Damage"])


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
