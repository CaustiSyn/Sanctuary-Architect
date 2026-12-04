"""Glyph levels in the Paragon planner: radius by glyph level from the game files, a route per
radius in every guide (tools/paragon_autopath.py), and the page's 300-point slider."""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("paragon_autopath", ROOT / "tools" / "paragon_autopath.py")
ap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ap)
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import glyph_levels  # noqa: E402

RULES = json.loads((ROOT / "data" / "gamedata" / "paragon_rules.json").read_text(encoding="utf-8"))


def guides():
    for p in sorted((ROOT / "guides").glob("*/*.json")):
        g = json.loads(p.read_text(encoding="utf-8"))
        if not (g.get("meta") or {}).get("demo") and (g.get("paragon") or {}).get("boards"):
            yield p, g


class Rules(unittest.TestCase):
    def test_radius_by_level_from_game_data(self):
        self.assertEqual([(x["level"], x["radius"]) for x in RULES["radius_levels"]], [(1, 3), (25, 4), (50, 5)])
        for lv, r in ((1, 3), (24, 3), (25, 4), (49, 4), (50, 5), (51, 5), (150, 5)):
            self.assertEqual(ap.radius_for(lv), r, lv)

    def test_level_caps(self):
        self.assertEqual(RULES["max_level"], 150)
        self.assertEqual(RULES["legendary_from"], 51)
        self.assertEqual(RULES["paragon_level_cap"], 300)

    def test_every_class_glyph_has_scaling(self):
        for f in (ROOT / "data" / "gamedata").glob("*.json"):
            glyphs = json.loads(f.read_text(encoding="utf-8")).get("glyphs")
            if not isinstance(glyphs, list):
                continue
            for g in glyphs:
                self.assertIn("main", RULES["glyphs"].get(g["id"], {}), f"{f.name}: {g['name']}")

    def test_plan_level(self):
        lev, end = {"meta": {"purpose": "Leveling"}}, {"meta": {"purpose": "Overall"}}
        self.assertEqual(ap.plan_level(lev, {}), 15)
        self.assertEqual(ap.plan_level(end, {}), 50)
        self.assertEqual(ap.plan_level(end, {"glyph_level": "30"}), 30)
        self.assertEqual(ap.plan_level(end, {"glyph_level": "early"}), 50)
        self.assertEqual(ap.plan_level({"meta": {}, "paragon": {"glyph_level": 70}}, {}), 70)


class GuideRoutes(unittest.TestCase):
    def test_route_for_every_radius(self):
        for p, g in guides():
            planner = ap.Planner(g)
            for i, b in enumerate(g["paragon"]["boards"]):
                m = planner.models[i]
                if not (m and m.sockets and str(b.get("glyph") or "").strip(" -—")):
                    continue
                where = f"{p.name} board {i + 1}"
                by = b.get("allocated_by_radius") or {}
                self.assertEqual(sorted(by), ["3", "4", "5"], where)
                self.assertEqual(by[str(ap.radius_for(b["glyph_plan_level"]))], b["allocated"], where)
                for r, mask in by.items():
                    mr = planner.model_at(i, int(r))
                    taken = ap.unmask(mask)
                    missing = [q for q in mr.rares + mr.legendary + mr.sockets if q not in taken]
                    self.assertEqual(missing, [], f"{where} radius {r}: key nodes not taken")
                    self.assertEqual(b["pathing"]["points_by_radius"][r], mr.points(taken), where)
                    need = planner.need(b.get("glyph"))
                    possible = need and sum(mr.attrs(q).get(need["attribute"], 0) for q in mr.nodes if mr.in_radius(q))
                    if need and possible >= need["amount"]:  # some small radii cannot reach it at all
                        have = sum(mr.attrs(q).get(need["attribute"], 0) for q in taken if mr.in_radius(q))
                        self.assertGreaterEqual(have, need["amount"], f"{where} radius {r}: glyph threshold not met")

    def test_guides_validate(self):
        for p, g in guides():
            self.assertEqual(glyph_levels.validate(g), [], p.name)


class Page(unittest.TestCase):
    def test_slider_reaches_300(self):
        html = (ROOT / "guides" / "rogue" / "dance-of-knives-rogue-overall.html").read_text(encoding="utf-8")
        self.assertIn('"paragon_level_cap": 300', html)
        self.assertIn('"radius_levels"', html)
        tpl = (ROOT / "skill" / "assets" / "template.html").read_text(encoding="utf-8")
        for needle in ("function glyphPanel", "allocated_by_radius", "parCap()", "PAR_BONUS_MAX"):
            self.assertIn(needle, tpl)


if __name__ == "__main__":
    unittest.main()
