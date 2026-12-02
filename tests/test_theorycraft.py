"""Tests for the theorycraft engine (run: python -m unittest discover -s tests)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from theorycraft.formula import Evaluator, evaluate  # noqa: E402
from theorycraft.gamedata import CLASSES, assumptions, load_class, parse_plain  # noqa: E402
from theorycraft.guide import build_guide  # noqa: E402
from theorycraft.leveling import plan  # noqa: E402
from theorycraft.model import Build, effect_applies, evaluate as model_eval, evaluate_all, grade, uptime  # noqa: E402
from theorycraft.optimizer import search  # noqa: E402
from theorycraft.text import parse_effects, render  # noqa: E402


class Formula(unittest.TestCase):
    def test_arithmetic_and_precedence(self):
        self.assertAlmostEqual(evaluate("1 + 2 * 3"), 7)
        self.assertAlmostEqual(evaluate("(1 + 2) * 3"), 9)
        self.assertAlmostEqual(evaluate("-2 + 5"), 3)

    def test_legendary_rank(self):
        ev = Evaluator(legendary_rank=21)
        self.assertAlmostEqual(ev.evaluate("0.5+(CurrentLegendaryRank()-1)*0.0125"), 0.75)

    def test_unique_roll_takes_max(self):
        self.assertAlmostEqual(evaluate("FloatRandomRangeWithIntervalUniqueAffixPityBonus(10, 70, 90)"), 90)
        self.assertAlmostEqual(Evaluator(roll="min").evaluate("FloatRandomRangeWithInterval(10, 70, 90)"), 70)

    def test_ternary_binds_to_previous_operand(self):
        # the game means 1 + (Mod ? a : b); with no mods taken that is 1 + 0
        ev = Evaluator({"SF_6": 1.7, "SF_20": 0.75, "SF_0": "SF_6 * Table(34,sLevel) * (1 + Mod.UpgradeA ? SF_20 : 0)"})
        self.assertAlmostEqual(ev.evaluate("SF_0"), 1.7)

    def test_static_values_and_unknowns(self):
        ev = Evaluator({'Affix."Static Value 0"': 0.3})
        self.assertAlmostEqual(ev.evaluate('Affix."Static Value 0" * 100'), 30)
        self.assertIsNone(ev.evaluate("SomeServerBudget() * 2"))       # strict: unknown -> '#'
        self.assertAlmostEqual(ev.evaluate("1 + Percent_Bonus_Projectiles_All"), 1)  # character bonus -> 0
        self.assertIsNone(ev.evaluate("1 +"))  # malformed

    def test_recursion_guard(self):
        self.assertIsNone(Evaluator({"SF_1": "SF_2", "SF_2": "SF_1"}).evaluate("SF_1"))


class Text(unittest.TestCase):
    def test_render_and_multiplicative_marker(self):
        ev = Evaluator({"SF_16": 0.4})
        txt, vals = render("{c_important}Fireball{/c} deals {c_number}[{SF_16}*100|%x|]{/c} increased damage.", ev, True)
        self.assertEqual(txt, "Fireball deals ×40% increased damage.")
        eff = parse_effects(txt, vals, ["Fireball"], ["Fire"])
        self.assertEqual(len(eff), 1)
        self.assertEqual(eff[0]["kind"], "damage")
        self.assertTrue(eff[0]["mult"])
        self.assertAlmostEqual(eff[0]["value"], 0.4)
        self.assertEqual(eff[0]["skills"], ["Fireball"])

    def test_mythic_branch_dropped(self):
        ev = Evaluator({"Affix_Value_1": 90})
        txt, _ = render("{if:SF.IsMythic}{c_mythic}{/if}X deals {if:SF.IsMythic}[Affix_Value_1|%x|]{else}[Affix_Value_1|%x|]{/if} more.{if:SF.IsMythic}{/c}{/if}", ev)
        self.assertEqual(txt, "X deals ×90% more.")

    def test_chance_scales_the_effect(self):
        eff = parse_plain("Thorns has a 30% chance to deal ×250% increased damage.", [], ["Thorns"])
        self.assertEqual(len(eff), 1)
        self.assertAlmostEqual(eff[0]["value"], 0.75)
        self.assertEqual(eff[0]["tags"], ["Thorns"])

    def test_condition_and_kinds(self):
        eff = parse_plain("While Healthy, your Pyromancy Skills deal ×70% increased damage.", [], ["Pyromancy"])
        self.assertEqual(eff[0]["conditions"], ["healthy"])
        self.assertTrue(eff[0]["conditional"])
        eff = parse_plain("Your Mastery Skills grant 35% Damage Reduction while their effects are active.", [], ["Mastery"])
        self.assertEqual(eff[0]["kind"], "damage_reduction")
        eff = parse_plain("Fireball travels 200% faster and deals ×75% increased damage.", ["Fireball"], [])
        self.assertEqual([(e["kind"], e["value"]) for e in eff], [("damage", 0.75)])

    def test_damage_range_uses_average_roll(self):
        eff = parse_plain("Your attacks randomly deal 1% to 300% of their normal damage.")
        self.assertEqual(len(eff), 1)
        self.assertAlmostEqual(eff[0]["value"], 0.505)
        self.assertTrue(eff[0]["mult"])

    def test_reduction_of_a_good_stat_is_negative(self):
        eff = parse_plain("Your Primary Resource is doubled but Maximum Life is reduced by 75%.")
        self.assertEqual((eff[0]["kind"], eff[0]["value"]), ("max_life", -0.75))

    def test_cost_increase_is_a_penalty(self):
        eff = parse_plain("Frost Nova gains an additional Charge but the Cooldown per Charge is increased by 35%.", ["Frost Nova"], [])
        self.assertEqual(eff[0]["kind"], "cooldown")
        self.assertLess(eff[0]["value"], 0)


def _skill(name, coeff=1.0, tags=("Fire",), **kw):
    s = {"name": name, "coeff": coeff, "tags": list(tags), "category": kw.pop("category", "Core"),
         "damage_type": kw.pop("damage_type", "Fire"), "cooldown": 0, "cost": 0, "charges": 0,
         "channelled": False, "basic": False, "text": "", "mods": [], "unlock_level": 1, "exclusive_group": -1}
    s.update(kw)
    return s


def _item(name, *effects, **kw):
    d = {"name": name, "text": name, "effects": list(effects)}
    d.update(kw)
    return d


def _eff(kind="damage", value=0.5, mult=True, skills=(), tags=(), conditions=(), text="you deal more"):
    return {"kind": kind, "value": value, "mult": mult, "conditional": bool(conditions), "conditions": list(conditions),
            "skills": list(skills), "tags": list(tags), "text": text}


class Model(unittest.TestCase):
    def setUp(self):
        self.A = assumptions()
        self.main = _skill("Fireball")
        self.base = Build(cls="Sorcerer", main=self.main, bar=[self.main])

    def score(self, b, c="bossing"):
        return model_eval(b, c, self.A)

    def test_multiplier_is_multiplicative(self):
        one = self.base.copy(uniques=[_item("A", _eff(value=0.5))])
        two = self.base.copy(uniques=[_item("A", _eff(value=0.5)), _item("B", _eff(value=0.5))])
        b0, b1, b2 = (self.score(x)["dps"] for x in (self.base, one, two))
        self.assertAlmostEqual(b1 / b0, 1.5, places=3)
        self.assertAlmostEqual(b2 / b0, 2.25, places=3)

    def test_additive_bucket_has_diminishing_value(self):
        add = self.base.copy(uniques=[_item("A", _eff(value=0.5, mult=False))])
        ratio = self.score(add)["dps"] / self.score(self.base)["dps"]
        base_add = self.A["character"]["endgame"]["additive_damage"]
        self.assertAlmostEqual(ratio, (1 + base_add + 0.5) / (1 + base_add), places=3)

    def test_scope_by_skill_and_tag(self):
        other = _item("Other", _eff(value=1.0, skills=["Ice Shards"], text="Ice Shards deals more"))
        cold = _item("Cold", _eff(value=1.0, tags=["Cold"], text="Cold skills deal more"))
        fire = _item("Fire", _eff(value=1.0, tags=["Pyromancy"], text="Pyromancy skills deal more"))
        d0 = self.score(self.base)["dps"]
        self.assertAlmostEqual(self.score(self.base.copy(uniques=[other]))["dps"], d0)
        self.assertAlmostEqual(self.score(self.base.copy(uniques=[cold]))["dps"], d0)
        self.assertAlmostEqual(self.score(self.base.copy(uniques=[fire]))["dps"] / d0, 2.0, places=3)

    def test_global_buff_needs_named_skill_on_bar(self):
        e = _eff(value=0.5, skills=["Teleport"], text="After casting Teleport, you deal more damage")
        ok, missing = effect_applies(e, self.base)
        self.assertFalse(ok)
        self.assertEqual(missing, {"Teleport"})
        withtp = self.base.copy(bar=[self.main, _skill("Teleport", tags=("Lightning", "Mobility"))])
        self.assertTrue(effect_applies(e, withtp)[0])

    def test_uptime_depends_on_content(self):
        e = _eff(conditions=["elite_or_boss"])
        self.assertEqual(uptime(e, self.A["content"]["bossing"]), 1.0)
        self.assertLess(uptime(e, self.A["content"]["speedfarming"]), 0.5)
        ch = _eff(conditions=["channelling"])
        self.assertEqual(uptime(ch, self.A["content"]["bossing"], self.main), 0.0)

    def test_toughness_and_targets(self):
        dr = self.base.copy(uniques=[_item("DR", _eff(kind="damage_reduction", value=0.2, mult=False))])
        self.assertAlmostEqual(self.score(dr)["ehp"] / self.score(self.base)["ehp"], 1 / 0.8, places=3)
        self.assertEqual(self.score(self.base, "bossing")["targets"], 1)

    def test_grades(self):
        self.assertEqual(grade(1.2), "S+")
        self.assertEqual(grade(1.0), "S")
        self.assertEqual(grade(0.1), "D")


class GameData(unittest.TestCase):
    def test_every_class_loads_with_damaging_skills(self):
        for cls in CLASSES:
            d = load_class(cls)
            dmg = [s for s in d["skills"] if s.get("coeff")]
            self.assertGreater(len(dmg), 8, cls)
            self.assertGreater(len(d["aspects"]), 20, cls)
            self.assertGreater(len(d["uniques"]), 15, cls)
            self.assertTrue(d["legendary_nodes"], cls)

    def test_known_values(self):
        d = load_class("Sorcerer")
        fb = next(s for s in d["skills"] if s["name"] == "Fireball")
        self.assertAlmostEqual(fb["coeff"], 1.7)
        self.assertEqual({m["group"] for m in fb["mods"]}, {"variant", "upgrade_1_2", "upgrade_3_4"})
        staff = next(u for u in d["uniques"] if u["name"] == "Staff of Endless Rage")
        e = staff["effects"][0]
        self.assertEqual((e["kind"], e["value"], e["mult"], e["skills"]), ("damage", 0.9, True, ["Fireball"]))
        self.assertTrue(any(u["mythic"] for u in d["uniques"]))


class Search(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = search("Sorcerer", "bossing", top=3, only_mains=["Fireball", "Frost Bolt", "Ice Shards"])

    def test_ranked_and_graded(self):
        scores = [r["card"]["bossing"]["score"] for r in self.res]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertIn(self.res[0]["card"]["bossing"]["grade"], ("S", "S+"))

    def test_build_respects_limits(self):
        A = assumptions()
        for r in self.res:
            b = r["build"]
            self.assertLessEqual(sum(1 for u in b.uniques if u.get("mythic")), A["gear"]["max_mythics"])
            self.assertLessEqual(len(b.aspects) + len(b.uniques), len(A["gear"]["slots"]))
            self.assertLessEqual(len(b.bar), 6)
            self.assertEqual(len({m["group"] for m in b.mods}), len(b.mods))
            single = [u["slot"] for u in b.uniques if u["slot"] not in ("Ring",)]
            self.assertEqual(len(set(single)), len(single), single)
            self.assertLessEqual(sum(1 for u in b.uniques if u["slot"] == "Ring"), 2)
            two_h = sum(1 for u in b.uniques if u["slot"] == "Weapon (2H)")
            self.assertFalse(two_h and any(u["slot"] in ("Weapon", "Offhand") for u in b.uniques))

    def test_gear_helps(self):
        b = self.res[0]["build"]
        bare = b.copy(aspects=[], uniques=[])
        self.assertGreater(evaluate_all(b)["bossing"]["score"], evaluate_all(bare)["bossing"]["score"])

    def test_guide_renders(self):
        r = self.res[0]
        r["patch"] = "test"
        g = build_guide(r, objective="bossing")
        self.assertTrue(g["meta"]["ai_crafted"])
        self.assertEqual(set(g["tiers"]), {"speedfarming", "bossing", "pushing", "overall"})
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "g.json"
            src.write_text(json.dumps(g))
            out = subprocess.run([sys.executable, str(ROOT / "skill" / "scripts" / "render_build.py"), str(src),
                                  str(Path(tmp) / "g.html")], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertIn("ai_crafted", (Path(tmp) / "g.html").read_text())


class Leveling(unittest.TestCase):
    def test_plan_bands_and_points(self):
        p = plan("Barbarian")
        A = assumptions()
        self.assertEqual(len(p["bands"]), len(A["leveling"]["bands"]))
        lv = [x["level"] for x in p["points"]]
        self.assertEqual(lv, sorted(lv))
        held = 0
        for x in p["points"]:  # never more points in use than the level gives (1 per level from 2)
            held += -1 if x.get("action") == "remove" else 1
            self.assertLessEqual(held, x["level"] - 1, x)
        for band in p["bands"]:
            b = band["build"]
            self.assertFalse(any(u.get("mythic") for u in b.uniques))
            if band["to"] < A["leveling"]["uniques_from_level"]:
                self.assertFalse(b.uniques)

    def test_main_skill_change_refunds_the_old_skill(self):
        p = plan("Rogue")
        mains = [b["build"].main["name"] for b in p["bands"]]
        if len(set(mains)) < 2:
            self.skipTest("the engine keeps one main skill for every Rogue band")
        old = mains[0]
        removed = [x for x in p["points"] if x.get("action") == "remove" and x["skill"] == old]
        self.assertTrue(removed, "respec must refund the old main skill's points")
        self.assertTrue(all(x["pick"].startswith("Remove") for x in removed))


if __name__ == "__main__":
    unittest.main()
