"""Runes: game data, runeword pairing, and ranked alternatives for every recommended rune
(run: python -m unittest discover -s tests)."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))

import render_build  # noqa: E402
import runes  # noqa: E402


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" in d:
            yield p, d


def bl():
    return json.loads((ROOT / "guides/sorcerer/ball-lightning-sorcerer-overall.json").read_text(encoding="utf-8"))


class Data(unittest.TestCase):
    def test_table_from_game_files(self):
        t = runes.table()
        self.assertEqual(sum(r["type"] == "Ritual" for r in t.values()), 19)
        self.assertEqual(sum(r["type"] == "Invocation" for r in t.values()), 33)
        self.assertEqual(t["Igni"]["type"], "Ritual")
        self.assertEqual(t["Vex"]["type"], "Invocation")
        self.assertEqual(t["Vex"]["offering"], 300)
        self.assertEqual(t["Que"]["invokes"], "Druid")
        for n, r in t.items():
            self.assertIn(r["rarity"], {"Magic", "Rare", "Legendary"}, n)
            self.assertNotIn("{", r["text"], n)

    def test_icons_are_real_runes(self):
        icons = json.loads((ROOT / "skill/assets/icons/icons.json").read_text(encoding="utf-8"))["runes"]
        self.assertFalse(set(icons) - set(runes.table()))


class Pairing(unittest.TestCase):
    def test_word_names(self):
        self.assertEqual(runes.word_names("Ritual: Igni / Invocation: Vex"), ["Igni", "Vex"])
        self.assertEqual(runes.word_names("Runes: Bac + Que (midgame)"), ["Bac", "Que"])
        self.assertEqual(runes.word_names("Igni + Jah runes"), ["Igni", "Jah"])

    def test_pair_rules(self):
        self.assertIsNone(runes.pair_problem(["Igni", "Vex"]))
        self.assertIn("one Ritual and one Invocation", runes.pair_problem(["Igni", "Tam"]))
        self.assertIn("one Ritual and one Invocation", runes.pair_problem(["Vex", "Que"]))
        self.assertIn("unknown rune", runes.pair_problem(["Igni", "Ber"]))


class Alternatives(unittest.TestCase):
    def test_every_guide_rune_has_valid_alternatives(self):
        for p, d in guides():
            errors, warnings = runes.problems(d)
            self.assertEqual(errors, [], p.name)
            self.assertFalse([w for w in warnings if "alternatives" in w or "no systems.runes row" in w], p.name)
            for r in (d.get("systems") or {}).get("runes") or []:
                names = runes.word_names(r["name"])
                if runes.pair_problem(names):
                    continue
                for rn in names:
                    alts = r["alternatives"][rn]
                    self.assertTrue(1 <= len(alts) <= runes.MAX_ALTS, (p.name, rn))
                    for a in alts:
                        self.assertEqual(runes.get(a["name"])["type"], runes.get(rn)["type"], (p.name, rn, a))
                        self.assertNotIn(a["name"], runes.plan_runes(d), (p.name, rn, a))
                        self.assertTrue(a["why"])

    def test_bar_gates_rituals(self):
        d = bl()
        d["skills"]["bar"] = [b for b in d["skills"]["bar"] if b["name"] != "Unstable Currents"]
        alts = runes.suggest(d, ["Igni", "Jah"])["Igni"]
        self.assertNotIn("Zan", [a["name"] for a in alts])  # no Ultimate on the bar -> no Zan
        d2 = bl()
        self.assertIn("Zan", [a["name"] for a in runes.suggest(d2, ["Igni", "Jah"])["Igni"]])

    def test_channelled_core_does_not_feed_tam(self):
        d = json.loads((ROOT / "guides/rogue/dance-of-knives-rogue-overall-meta.json").read_text(encoding="utf-8"))
        self.assertFalse(runes.build_profile(d)["core"])  # Dance of Knives is Channeled
        self.assertNotIn("Tam", [a["name"] for a in runes.suggest(d, ["Igni", "Vex"])["Igni"]])

    def test_validator_rejects_bad_alternatives(self):
        d = bl()
        row = d["systems"]["runes"][0]
        row["alternatives"]["Igni"][0] = {"name": "Vex", "why": "x"}   # Invocation for a Ritual
        row["alternatives"]["Jah"][0] = {"name": "Ber", "why": "x"}    # not a D4 rune
        row["alternatives"]["Jah"][1] = {"name": "Mot", "why": ""}     # no reason
        errors, _ = runes.problems(d)
        self.assertTrue(any("Invocation rune; Igni is a Ritual" in e for e in errors), errors)
        self.assertTrue(any("'Ber' is not a real rune" in e for e in errors), errors)
        self.assertTrue(any("needs a short 'why'" in e for e in errors), errors)
        e, _ = render_build.validate(d)
        self.assertTrue(any("Ber" in x for x in e))

    def test_validator_rejects_bad_socket_runeword(self):
        d = bl()
        d["gear"]["slots"][0]["socket"] = "Runes: Igni + Tam"
        errors, _ = runes.problems(d)
        self.assertTrue(any("not a runeword" in e for e in errors), errors)

    def test_render_fills_missing_alternatives(self):
        d = bl()
        for r in d["systems"]["runes"]:
            r.pop("alternatives")
        payload = runes.annotate(copy.deepcopy(d))
        self.assertTrue(all(r.get("alternatives") for r in payload["systems"]["runes"]))
        self.assertIn("Poc", payload["_rune_alts"]["Igni"])
        self.assertIn("Rune · Ritual", payload["tooltips"]["Poc"]["kind"])
        self.assertNotIn("alternatives", d["systems"]["runes"][0])  # the guide itself is untouched
        html = render_build.render(d)
        self.assertIn("Missing a rune? Use instead", html)

    def test_engine_guides_without_runes_are_untouched(self):
        d = {"meta": {"class": "Rogue"}, "gear": {"slots": [{"slot": "Helm", "socket": ""}]}}
        self.assertEqual(runes.fill(d), 0)
        self.assertNotIn("systems", d)


if __name__ == "__main__":
    unittest.main()
