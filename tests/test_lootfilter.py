"""Loot filter import codes (skill/scripts/lootfilter.py, skill/assets/lootfilter/ids.json)."""
import base64
import json
import re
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

# real-caustic's in-game export (2026-12-01): Item Properties condition, max-only item power,
# and Healing Received / Life on Kill as required affixes.
EXPORT = ("ChwKC0NvZGV4IENoZWNrEAIdCvUf/yIECAMwASgBChcKBm15dGhpYxACHd4tnP8iBAgBICAoAQopCgtjYWNoZSBjYWNoZRADHQAA//8i"
          "BAgCIAUiBAgBIA8iBQgAKIQHKAEKPQoYYWZpeCBhdmVjIHZpZSBkZSB2YW1waXJlEAIdAAD//yIYCAYV2uobABXY6hsAFYzaJQAVv/wb"
          "ACABKAEKIwoFY2hhcm0QAx0AAP//IgQIAiAFIgQIASAPIgUIACiEBygBCjQKDnNlYWwgZG9sbG9yYW1hEAMdAAD//yIECAEgDyIFCAAo"
          "0gYiDAgFFYB+IwAVBe0iACgBEgdTaW1Sb2cgGAkgAg==")


# d4guides.gg "Rogue: Dance of Knives Light" (Season 16): Item Properties = Ancestral, and the
# higher-tier X2_*_Greater affixes that roll on amulets, gloves and weapons.
D4GUIDES_DOK = ("CiAKDzEgTXl0aGljIChwaW5rKRACHcgA//8iBAgBICAoAQopChAyIFNob3cgVGFsaXNtYW5zEAAdAAD//yIMCAUVBe0iABWAfiMAKAEKKwoYMyBHcmVhdGVyIEFmZml4ZXMgKGN5YW4pEAId5v8A/yIGCAQgATABKAEKJgoVNCBDb2RleCBVcGdyYWRlIChyZWQpEAIdKCj//yIECAMwASgBCjsKHDUgRGFnZ2VycyAmIENyb3NzYm93IChncmVlbikQAh1a5lr/IgQIASAMIgwIBRVZ0QYAFWnRBgAoAQpFCh82IFJhbmtzIFNoYWRvdyBJbWJ1ZW1lbnQgKGdvbGQpEAIdAMj//yIECAEgDCITCAYVU5UcABVFbh0AFTF5HgAgASgBCoMBCiE3IEJ1aWxkIEFmZml4ZXMgQm9keS9SaW5ncyAoZ29sZCkQAh0AyP//IgQIASAMIk8IBhW66hsAFdjqGwAVsuobABVn5ycAFTj9GwAV0OobABXS6hsAFYD8GwAV+QonABW46hsAFTBeHQAV3uobABVTlRwAFUVuHQAVefwbACACKAEKjQEKKzggQnVpbGQgQWZmaXhlcyBBbXVsZXQvR2xvdmVzL1dlYXBvbiAoZ29sZCkQAh0AyP//IgQIASAMIk8IBhWrtCcAFSLCJwAVsuobABXO6hsAFbS0JwAV0uobABW6tCcAFcq0JwAV+QonABW46hsAFd7qGwAVCjwnABVFbh0AFTj9GwAVU5UcACACKAEKHwoOOSBTaG93IFVuaXF1ZXMQAB0AAP//IgQIASAQKAEKIgoRMTAgU2hvdyBBbmNlc3RyYWwQAB0AAP//IgQIAiAEKAEKJQoUMTEgSGlkZSBXaGl0ZSAmIEJsdWUQAx0AAP//IgQIASADKAESHFJvZ3VlOiBEYW5jZSBvZiBLbml2ZXMgTGlnaHQYASAB")


class FormatTest(unittest.TestCase):
    def test_published_code_round_trips_byte_for_byte(self):
        self.assertEqual(L.encode(L.decode(SLASHING)), SLASHING)

    def test_in_game_export_round_trips_and_names_every_affix(self):
        f = L.decode(EXPORT)
        self.assertEqual(L.encode(f), EXPORT)
        rules = {r["name"]: L.describe(r)["when"] for r in f["rules"]}
        self.assertEqual(rules["afix avec vie de vampire"],
                         "At least 1 of: Life Regeneration, Maximum Life, Life on Kill, Healing Received")
        self.assertIn("Item power up to 900", rules["cache cache"])

    def test_greater_affix_list_matches_diablofilter_reader(self):
        # Probe P6, which diablofilter.com's reader showed as "Greater Affix check:
        # #1834112 (1 selected), must have at least 1 Greater Affix" (2026-12-01).
        p6 = "CjsKE0dBIGxpc3QgaW4gR0EgY2hlY2sQAh0aev//Ig4IBhWA/BsAFbrqGwAgASILCAQVgPwbACABMAEoARIFU0EgUDYYAyAC"
        f = L.decode(p6)
        self.assertEqual(L.encode(f), p6)
        ga = f["rules"][0]["conditions"][1]
        self.assertEqual((ga["type"], ga["ids"], ga["count"]), ("greater_affixes", [1834112], 1))
        self.assertEqual(L.describe(f["rules"][0])["when"].split(" · ")[1],
                         "Greater Affix on at least 1 of: Vulnerable Damage")

    def test_d4guides_dance_of_knives_filter_is_fully_named(self):
        f = L.decode(D4GUIDES_DOK)
        self.assertEqual(L.encode(f), D4GUIDES_DOK)
        rules = {r["name"]: L.describe(r)["when"] for r in f["rules"]}
        self.assertEqual(rules["10 Show Ancestral"], "Ancestral")
        for r in f["rules"]:  # every affix ID it uses is one we can name
            for c in r["conditions"]:
                if c["type"] == "affixes":
                    unknown = [i for i in c["ids"] if i not in L.ids()["_affix_by_id"]]
                    self.assertEqual(unknown, [], r["name"])
        self.assertIn("Vulnerable Damage", rules["8 Build Affixes Amulet/Gloves/Weapon (gold)"])
        # a guide's "Vulnerable Damage" covers the amulet/gloves/weapon variant too
        self.assertIn(2602170, L.ids()["affixes"]["Vulnerable Damage"]["ids"])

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
        self.assertIsNone(L.affix_name("Weapon Damage (melee weapons)"))  # not offered by the in-game filter
        self.assertEqual(L.affix_name("Healing Received"), "Healing Received")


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

    def test_endgame_never_hides_everything_without_a_gear_rule(self):
        # Guides without per-slot affixes (AI-theorycraft) must still pick out their gear,
        # or "Hide everything else" would hide every Legendary.
        for gid, d in self.guides.items():
            rules = L.for_guide(d, self.guides)[1]["rules"]
            if rules[-1]["action"] == "hide":
                gold = [r for r in rules if r["action"] == "recolor" and r["color"] == L.COLORS["gold"]]
                self.assertTrue(gold, f"{gid}: hides the rest with no gear rule")

    def test_ai_guide_endgame_uses_stat_priorities(self):
        # With no per-slot affixes the Endgame filter falls back to one "Build stats" rule.
        import copy
        d = copy.deepcopy(self.guides["rogue/dance-of-knives-rogue-overall"])
        for s in d.get("gear", {}).get("slots", []):
            s.pop("affixes", None)
        d.get("gear", {}).pop("stages", None)
        rules = L.for_guide(d, self.guides)[1]["rules"]
        build = [r for r in rules if r["name"] == "Build stats"]
        self.assertEqual(len(build), 1)
        self.assertIn("At least 3 of: Vulnerable Damage", build[0]["when"])

    def test_build_stat_rule_does_not_match_every_drop(self):
        # "2 of Life / Armor / Resistance ..." would turn nearly every drop gold.
        for gid, d in self.guides.items():
            for f in L.for_guide(d, self.guides):
                for r in f["rules"]:
                    if r["name"] != "Build stats":
                        continue
                    m = re.search(r"At least (\d+) of: ([^·]+)", r["when"])
                    need, names = int(m.group(1)), [n.strip() for n in m.group(2).split(",")]
                    generic = sum(n in L.GENERIC_STATS for n in names)
                    self.assertTrue(need >= 3 or generic == 0, f"{gid} {f['label']}: {r['when']}")

    def test_build_stat_cond_fallbacks(self):
        names = lambda c: c["_names"]
        c = L.build_stat_cond(["Maximum Life", "Vulnerable Damage", "Armor", "Damage over Time"])
        self.assertEqual((names(c), c["min"]), (["Vulnerable Damage", "Damage over Time"], 2))
        c = L.build_stat_cond(["Maximum Life", "Dexterity", "Armor", "Energy Regeneration"])
        self.assertEqual(c["min"], 3)
        self.assertEqual(L.build_stat_cond(["Vulnerable Damage", "All Damage", "Attack Speed"], strict=True)["min"], 3)
        self.assertIsNone(L.build_stat_cond(["Maximum Life", "Armor"]))

    def test_guide_greater_affix_targets_get_their_own_highlight_first(self):
        d = self.guides["rogue/poison-flurry-rogue-bossing"]
        rules = L.for_guide(d, self.guides)[1]["rules"]
        names = [r["name"] for r in rules]
        ring = rules[names.index("Rings GA target")]
        self.assertEqual(ring["color"], L.COLORS["orange"])
        self.assertIn("At least 1 Greater Affix", ring["when"])
        self.assertIn("At least 1 of: Vulnerable Damage", ring["when"])
        # every GA-target rule sits above every gold gear rule (first match wins)
        ga = [i for i, r in enumerate(rules) if r["name"].endswith("GA target")]
        gold = [i for i, r in enumerate(rules) if r["color"] == L.COLORS["gold"]]
        self.assertTrue(ga and gold and max(ga) < min(gold))
        # one GA-target rule per slot type that lists greater_affixes
        slots_with_ga = {tuple(L.slot_types(s["slot"], s.get("item", ""), "Rogue"))
                         for s in d["gear"]["slots"] if s.get("greater_affixes")}
        self.assertEqual(len(ga), len(slots_with_ga))

    def test_rule_limit_drops_ga_targets_not_show_or_hide_rules(self):
        d = json.loads(json.dumps(self.guides["rogue/poison-flurry-rogue-bossing"]))
        for i in range(12):  # many extra slot types with GA targets
            d["gear"]["slots"].append({"slot": f"Weapon {i}", "item": ["Axe", "Mace", "Wand", "Scythe", "Polearm", "Glaive",
                                       "Flail", "Shield", "Focus", "Quarterstaff", "Two-Handed Sword", "Two-Handed Axe"][i],
                                       "rarity": "Legendary", "affixes": ["Dexterity"], "greater_affixes": ["Dexterity"]})
        rules = L.endgame_filter(d, "Endgame")["rules"]
        self.assertLessEqual(len(rules), L.MAX_RULES)
        self.assertEqual(rules[-1]["name"], "Hide everything else")
        self.assertIn("Charms and Seals", [r["name"] for r in rules])

    def test_filters_can_be_switched_off(self):
        d = dict(self.guides["rogue/poison-flurry-rogue-bossing"], loot_filters={"enabled": False})
        self.assertEqual(L.for_guide(d, self.guides), [])


if __name__ == "__main__":
    unittest.main()
