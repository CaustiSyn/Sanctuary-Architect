"""Staged gear (Starter / Mid / Final, or Starter / Legendary / Transition) and item availability
by stage: no Mythic while leveling or before Endgame Final, no Aspect on a Rare, and a
gear-aware Overall tier (run: python -m unittest discover -s tests)."""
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
from theorycraft import stages as gstages  # noqa: E402
from theorycraft.gamedata import assumptions, load_class  # noqa: E402
from theorycraft.guide import build_guide  # noqa: E402
from theorycraft.leveling import plan  # noqa: E402
from theorycraft.optimizer import search  # noqa: E402


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        yield p, json.loads(p.read_text(encoding="utf-8"))


def endgame():
    slot = lambda s, i, r: {"slot": s, "item": i, "rarity": r}  # noqa: E731
    return {
        "meta": {"class": "Rogue", "build_name": "T", "purpose": "Overall"},
        "tiers": {"overall": {"grade": "A+"}},
        "gear": {"slots": [slot("Helm", "Heir of Perdition", "Mythic"), slot("Chest", "Aspect of Channeling", "Legendary")],
                 "stages": [
                     {"key": "starter", "grade": "B+", "when": "T1", "slots": [slot("Helm", "Rare Helm", "Rare")]},
                     {"key": "mid", "grade": "A", "when": "T5", "slots": [slot("Chest", "Aspect of Channeling", "Legendary")]},
                     {"key": "final", "grade": "S", "when": "T9", "acquire": [{"item": "Heir of Perdition", "how": "x"}]}]},
    }


def leveling():
    d = endgame()
    d["meta"]["purpose"] = "Leveling"
    d["gear"]["slots"] = [{"slot": "Chest", "item": "Aspect of Channeling", "rarity": "Legendary"}]
    st = d["gear"]["stages"]
    st[0]["key"], st[1]["key"], st[2]["key"] = "starter", "legendary", "transition"
    del st[1]["slots"]
    st[2]["slots"] = [{"slot": "Gloves", "item": "Fist of the Iron Rose", "rarity": "Unique"}]
    st[2].pop("acquire")
    d["tiers"]["overall"]["grade"] = gear_stages.blend(d)
    return d


class Rules(unittest.TestCase):
    def test_fixtures_pass(self):
        self.assertEqual(gear_stages.problems(endgame())[0], [])
        self.assertEqual(gear_stages.problems(leveling())[0], [])

    def test_mythic_only_in_endgame_final(self):
        d = endgame()
        d["gear"]["stages"][1]["slots"].append({"slot": "Ring", "item": "Ring of Starless Skies", "rarity": "Mythic"})
        self.assertTrue(any("mid" in e and "Mythic" in e for e in gear_stages.problems(d)[0]))
        d = endgame()  # mislabelled as Unique is still caught from game data
        d["gear"]["stages"][0]["slots"].append({"slot": "Helm", "item": "Harlequin Crest", "rarity": "Unique"})
        self.assertTrue(any("Mythic" in e for e in gear_stages.problems(d)[0]))

    def test_leveling_never_mythic(self):
        d = leveling()
        d["gear"]["slots"].append({"slot": "Helm", "item": "Heir of Perdition", "rarity": "Mythic"})
        self.assertTrue(gear_stages.problems(d)[0])
        d = leveling()
        d["progression"] = [{"stage": "Late", "changes": ["Equip {u:The Grandfather} at 55"]}]
        self.assertTrue(any("Grandfather" in e for e in gear_stages.problems(d)[0]))
        d = leveling()
        d["gear"]["uniques"] = [{"name": "Fist of the Iron Rose", "priority": "Mythic"}]
        self.assertTrue(gear_stages.problems(d)[0])

    def test_leveling_starter_is_rares(self):
        d = leveling()
        d["gear"]["stages"][0]["slots"].append({"slot": "Ring", "item": "Aspect of Malice", "rarity": "Legendary"})
        self.assertTrue(any("not available" in e for e in gear_stages.problems(d)[0]))

    def test_no_aspect_on_a_rare(self):
        d = endgame()
        d["gear"]["stages"][0]["slots"].append({"slot": "Ring", "item": "Rare Ring", "rarity": "Rare", "aspect": "Aspect of Malice"})
        self.assertTrue(any("Legendary items" in e for e in gear_stages.problems(d)[0]))

    def test_final_needs_acquire_order_and_stages_need_grades(self):
        d = endgame()
        d["gear"]["stages"][2].pop("acquire")
        d["gear"]["stages"][0]["grade"] = "Z"
        errs = gear_stages.problems(d)[0]
        self.assertTrue(any("acquire" in e for e in errs))
        self.assertTrue(any("grade must be" in e for e in errs))

    def test_missing_or_misordered_stages(self):
        d = endgame()
        del d["gear"]["stages"]
        self.assertTrue(any("gear.stages missing" in e for e in gear_stages.problems(d)[0]))
        d = endgame()
        d["gear"]["stages"].reverse()
        self.assertTrue(any("in that order" in e for e in gear_stages.problems(d)[0]))

    def test_gear_aware_overall(self):
        d = endgame()  # B+ 4, A 3, S 1: 0.2*4 + 0.3*3 + 0.5*1 = 2.2 -> A+
        self.assertEqual(gear_stages.blend(d), "A+")
        d["tiers"]["overall"]["grade"] = "S"
        self.assertTrue(any("gear-aware blend" in e for e in gear_stages.problems(d)[0]))

    def test_index_fields(self):
        f = gear_stages.index_fields(endgame())
        self.assertEqual(f["stage_grades"], {"starter": "B+", "mid": "A", "final": "S"})
        self.assertEqual(f["gear_gate"], 3)
        self.assertTrue(f["mythic_final"])


class Guides(unittest.TestCase):
    def test_every_guide_has_valid_stages(self):
        for p, d in guides():
            errs = gear_stages.problems(d)[0]
            self.assertEqual(errs, [], f"{p.name}: {errs}")
            want = [k for k, _ in gear_stages.expected(d)]
            self.assertEqual([s["key"] for s in d["gear"]["stages"]], want, p.name)

    def test_no_leveling_guide_lists_a_mythic(self):
        for p, d in guides():
            if gear_stages.kind(d) != "leveling":
                continue
            for st in gear_stages.resolved(d):
                for s in st["slots"]:
                    self.assertNotEqual(gear_stages.rarity(s.get("rarity")), "Mythic", f"{p.name}: {s}")
                    self.assertFalse(gear_stages.is_mythic_name(s.get("item")), f"{p.name}: {s}")

    def test_render_validate_includes_stage_check(self):
        d = json.loads((ROOT / "guides" / "rogue" / "dance-of-knives-rogue-leveling.json").read_text(encoding="utf-8"))
        d = copy.deepcopy(d)
        d["gear"]["slots"].append({"slot": "Helm", "item": "Heir of Perdition", "rarity": "Mythic"})
        errors, _ = render_build.validate(d)
        self.assertTrue(any("Mythic" in e for e in errors))


class Engine(unittest.TestCase):
    def test_leveling_plan_never_uses_mythics(self):
        self.assertIsNone(assumptions()["leveling"]["mythics_from_level"])
        for band in plan("Rogue")["bands"]:
            self.assertFalse(any(u.get("mythic") for u in band["build"].uniques), band["to"])

    def test_engine_guides_have_valid_stages(self):
        r = search("Barbarian", "overall", top=1, only_mains=["Whirlwind"])[0]
        r["patch"] = "test"
        for lev in (None, plan("Barbarian", endgame={"build": r["build"], "objective": "overall"})):
            g = build_guide(r, leveling=lev, objective="overall")
            errs = gear_stages.problems(g)[0]
            self.assertEqual(errs, [], errs)
            stages = g["gear"]["stages"]
            self.assertEqual(g["tiers"]["overall"]["grade"], gear_stages.blend(g))
            if lev is None:
                mid = stages[1]["slots"]
                self.assertFalse(any(s["rarity"] == "Mythic" for s in mid))
                self.assertTrue(stages[2]["acquire"])
            else:
                for st in gear_stages.resolved(g):
                    self.assertFalse(any(s["rarity"] == "Mythic" for s in st["slots"]))

    def test_stage_grade_never_above_full_gear(self):
        g = gstages.stage_grades("A", {"starter": 1.0, "mid": 1.0, "final": 1.0}, "endgame")
        self.assertTrue(all(v == "A" for v in g.values()), g)
        low = gstages.stage_grades("A", {"starter": 0.05, "mid": 0.9, "final": 1.0}, "endgame")
        self.assertGreater(gear_stages.GRADES.index(low["starter"]), gear_stages.GRADES.index("A"))

    def test_powers_from_a_guide(self):
        d = json.loads((ROOT / "guides" / "rogue" / "penetrating-shot-rogue-ai-overall.json").read_text(encoding="utf-8"))
        p = gstages.stage_powers(d, load_class("Rogue"))
        self.assertEqual(p["final"], 1.0)
        self.assertLess(p["starter"], p["final"])


if __name__ == "__main__":
    unittest.main()
