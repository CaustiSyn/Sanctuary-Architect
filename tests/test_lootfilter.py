"""Loot filter import codes (skill/scripts/lootfilter.py, skill/assets/lootfilter/ids.json)."""
import base64
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import lootfilter as L  # noqa: E402
import render_build  # noqa: E402

# Published import codes, used as ground truth for the format.
# SlashingCreeps "Diablo 4 Lord of Hatred Loot Filter" (complete code).
SLASHING = ("CikKD0NoYXJtZXMgdW5pcXVlcxAAHQAA//8iBAgBIBAiBwgFFQXtIgAoAQodCgpBZmZpeGUgc3VwEAAdAAD//yIGCAQgATABKAEKJQoU"
            "TWFzcXVlciBibGV1IGV0IHJhcmUQAx0AAP//IgQIASAHKAEKLAoSU2NlYXUgbMOpZ2VuZGFpcmVzEAAdAAD//yIECAEgCCIHCAUVgH4j"
            "ACgBCh8KCkFuY2VzdHJhdXgQAB0AAP//IggIACCEByiEBygBCiAKD1RhbGlzbWFucyB2ZXJ0cxAAHQAA//8iBAgBIEAoAQohChBUb3Vz"
            "IGxlcyB1bmlxdWVzEAAdAAD//yIECAEgECgAChoKCU15dGhpcXVlcxAAHQAA//8iBAgBICAoAQoZCghVcCBjb2RleBAAHQAA//8iBAgD"
            "MAEoAQoJEAMdAAD//ygBEg5TbGFzaGluZ0NyZWVwcxgDIAI=")
# d4guides "Chrix Loot Filter Medium", first six rules (the published table describes them).
CHRIX_PREFIX = ("CiAKDzEgTXl0aGljIChwaW5rKRACHcgA//8iBAgBICAoAQopChAyIFNob3cgVGFsaXNtYW5zEAAdAAD//yIMCAUVgH4jABUF7SIAKAEK"
                "KwoYMyBHcmVhdGVyIEFmZml4ZXMgKGN5YW4pEAId5v8A/yIGCAQgATABKAEKJgoVNCBDb2RleCBVcGdyYWRlIChyZWQpEAIdKCj//yIE"
                "CAMwASgBClUKFjUgQnVpbGQgQWZmaXhlcyAoZ29sZCkQAh0AyP//IiwIBhXS6hsAFdTqGwAVxuobABWA/BsAFdjqGwAVsuobABU4/RsA"
                "Fd7qGwAgAiIECAEgCCgBCh8KDjYgU2hvdyBVbmlxdWVzEAAdAAD//yIECAEgECgB")


class FormatTest(unittest.TestCase):
    def test_published_code_round_trips_byte_for_byte(self):
        self.assertEqual(L.encode(L.decode(SLASHING)), SLASHING)

    def test_chrix_rules_match_their_published_description(self):
        f = L.decode(CHRIX_PREFIX)
        got = [(r["name"], r["action"], L.describe(r)["when"]) for r in f["rules"]]
        self.assertEqual([g[1] for g in got], ["recolor", "show", "recolor", "recolor", "recolor", "show"])
        self.assertEqual(got[0][2], "Rarity: Mythic")
        self.assertEqual(got[1][2], "Item type: Horadric Seal, Charm")
        self.assertEqual(got[2][2], "At least 1 Greater Affix")
        self.assertEqual(got[3][2], "Codex upgrade")
        self.assertIn("At least 2 of: Critical Strike Damage, All Damage, Willpower, Vulnerable Damage, Maximum Life", got[4][2])
        self.assertEqual(got[5][2], "Rarity: Unique")
        # Re-encoding the six rules reproduces the published bytes.
        mine = base64.b64decode(L.encode(dict(f, name="x")))
        self.assertEqual(mine[: mine.rfind(b"\x12\x01x")], base64.b64decode(CHRIX_PREFIX))

    def test_ids_match_published_codes(self):
        ids = L.ids()
        self.assertEqual(ids["item_types"]["Charm"], 2288901)
        self.assertEqual(ids["item_types"]["Horadric Seal"], 2326144)
        self.assertEqual(ids["item_types"]["Crossbow"], 446825)  # drops use Crossbow2H, not Crossbow
        for name, sno in [("Maximum Life", 1829592), ("Armor", 1829554), ("Resistance to All Elements", 1834296),
                          ("Movement Speed", 1829598), ("Critical Strike Damage", 1829586), ("All Damage", 1829588),
                          ("Willpower", 1829574), ("Vulnerable Damage", 1834112), ("Critical Strike Chance", 1829582)]:
            self.assertIn(sno, ids["affixes"][name]["ids"], name)

    def test_guide_wording_resolves(self):
        for text, want in [("Vulnerable Damage Multiplier", "Vulnerable Damage"), ("Damage over Time Multiplier", "Damage over Time"),
                           ("Ranks to Poison Imbuement", "Ranks to Poison Imbuement"), ("+ to Dance of Knives", "Ranks to Dance of Knives"),
                           ("Resistance to All Elements", "Resistance to All Elements"), ("Ranks to All Skills", "Ranks to All Skills"),
                           ("Poison Damage Multiplier", "Poison Damage"), ("Energy Cost Reduction", "Resource Cost Reduction")]:
            self.assertEqual(L.affix_name(text), want, text)
        self.assertIsNone(L.affix_name("Imbuement Potency"))  # a temper, not a drop affix


class GuideFilterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guides = render_build.repo_guides(ROOT)

    def test_every_guide_gets_two_valid_codes(self):
        for gid, d in self.guides.items():
            fs = L.for_guide(d, self.guides)
            self.assertEqual([f["label"] for f in fs], ["Leveling (1-70)", "Endgame (Torment)"], gid)
            for f in fs:
                back = L.decode(f["code"])
                self.assertEqual(back["name"], f["name"], gid)
                self.assertEqual([L.describe(r)["when"] for r in back["rules"]], [r["when"] for r in f["rules"]], gid)
                self.assertLessEqual(len(back["rules"]), L.MAX_RULES, gid)

    def test_endgame_filter_hides_the_rest_last(self):
        d = self.guides["rogue/poison-flurry-rogue-bossing"]
        eg = L.for_guide(d, self.guides)[1]
        self.assertEqual(eg["rules"][-1]["action"], "hide")
        self.assertEqual(eg["rules"][-1]["when"], "Everything")
        self.assertTrue(any(r["name"] == "Ring 1 / Ring 2 stats" for r in eg["rules"]))

    def test_leveling_guide_endgame_filter_follows_its_transition(self):
        d = self.guides["rogue/dance-of-knives-rogue-leveling-bossing"]
        eg = L.for_guide(d, self.guides)[1]
        self.assertEqual(eg["from_guide"], "rogue/poison-flurry-rogue-bossing")
        self.assertEqual(eg["name"], "Poison Flurry Rogue")

    def test_filters_can_be_switched_off(self):
        d = dict(self.guides["rogue/poison-flurry-rogue-bossing"], loot_filters={"enabled": False})
        self.assertEqual(L.for_guide(d, self.guides), [])


if __name__ == "__main__":
    unittest.main()
