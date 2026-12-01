"""Near-duplicate detection and merging of older guide versions (skill/scripts/lineage.py)."""
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import lineage  # noqa: E402

CUR = "rogue/dance-of-knives-rogue-overall"
OLD = "rogue/dance-of-knives-rogue-overall-s15"


def older_version(data):
    """The current Dance of Knives guide as it might have looked a season earlier."""
    d = copy.deepcopy(data)
    m = d["meta"]
    m.update(season="Season 15: Hell's Legacy", season_number=15, patch="2.5.0", updated="2026-09-20",
             slug="dance-of-knives-rogue-overall-s15", build_name="Dance of Knives Rogue (Season 15)")
    d["skills"]["bar"][-1] = {"slot": "R", "name": "Shadow Step", "note": "old mobility"}
    d["gear"]["uniques"] = d["gear"]["uniques"][1:]
    d["paragon"]["boards"][1]["glyph"] = "Exploit"
    d["tiers"]["overall"] = {"grade": "S", "reason": "stronger last season"}
    return d


class LineageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "guides", self.tmp / "guides")
        shutil.copytree(ROOT / "data", self.tmp / "data")
        self.cur = json.loads((self.tmp / "guides" / f"{CUR}.json").read_text())
        (self.tmp / "guides" / f"{OLD}.json").write_text(json.dumps(older_version(self.cur)))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_live_repo_has_no_false_positives(self):
        # Dance of Knives Leveling hands off to Overall: a pair, not duplicates.
        self.assertEqual(lineage.find_candidates(lineage.all_guides(ROOT)), [])

    def test_gates(self):
        g = lineage.all_guides(ROOT)
        lvl, ovr = g["rogue/dance-of-knives-rogue-leveling"][1], g[CUR][1]
        self.assertEqual(lineage.similarity(lvl, ovr)[0], 0.0)  # different purpose
        other = g["sorcerer/ball-lightning-sorcerer-overall"][1]
        self.assertEqual(lineage.similarity(other, ovr)[1], {"gate": "different class"})

    def test_older_version_is_detected(self):
        c = lineage.find_candidates(lineage.all_guides(self.tmp))
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]["older"], c[0]["newer"]), (OLD, CUR))
        self.assertGreaterEqual(c[0]["score"], lineage.MERGE_THRESHOLD)

    def test_version_order(self):
        k = lambda **m: lineage.version_key(m)
        self.assertLess(k(season_number=15, patch="9.9"), k(season_number=16, patch="1.0"))
        self.assertLess(k(season_number=16, patch="3.3.0 (pre-launch)"), k(season_number=16, patch="3.3.0"))
        self.assertLess(k(season_number=16, patch="3.3.0", updated="2026-11-29"), k(season_number=16, patch="3.3.0", updated="2026-11-30"))

    def test_diff(self):
        g = lineage.all_guides(self.tmp)
        old, new = g[OLD][1], g[CUR][1]
        ch = lineage.diff(old, new)
        self.assertIn("Shadow Step", ch["skills"]["removed"])
        self.assertEqual(ch["uniques"]["added"], [self.cur["gear"]["uniques"][0]["name"]])
        self.assertEqual(ch["paragon"]["glyphs"][0]["from"], "Exploit")
        self.assertEqual(ch["grades"]["overall"], ["S", self.cur["tiers"]["overall"]["grade"]])
        s = lineage.summarise(old, new, ch)
        self.assertIn("Season 15 → 16", s)
        self.assertIn("Overall S → B+ ▼", s)

    def test_merge_and_unmerge(self):
        with open(self.tmp / "out.log", "w") as log:
            stdout, sys.stdout = sys.stdout, log
            try:
                lineage.merge(self.tmp, OLD, CUR, notes=["Shadow Step lost its edge after the 3.3 changes."])
            finally:
                sys.stdout = stdout
        idx = json.loads((self.tmp / "guides" / "index.json").read_text())
        ids = [g["id"] for g in idx["guides"]]
        self.assertNotIn(OLD, ids)
        self.assertEqual(idx["history"][0]["id"], OLD)
        self.assertEqual(idx["history"][0]["superseded_by"], CUR)
        cur = next(g for g in idx["guides"] if g["id"] == CUR)
        self.assertEqual(cur["versions"][0]["id"], OLD)
        self.assertEqual(cur["changelog_count"], 1)
        self.assertNotIn("merge_candidates", idx)
        src = json.loads((self.tmp / "guides" / f"{CUR}.json").read_text())
        self.assertEqual(src["changelog"][0]["notes"], ["Shadow Step lost its edge after the 3.3 changes."])
        self.assertIn("Change Log", (self.tmp / "guides" / f"{CUR}.html").read_text())
        # merging again replaces the entry instead of duplicating it
        with open(self.tmp / "out.log", "w") as log:
            stdout, sys.stdout = sys.stdout, log
            try:
                lineage.merge(self.tmp, OLD, CUR)
                lineage.unmerge(self.tmp, OLD)
            finally:
                sys.stdout = stdout
        idx = json.loads((self.tmp / "guides" / "index.json").read_text())
        self.assertIn(OLD, [g["id"] for g in idx["guides"]])
        self.assertNotIn("history", idx)
        self.assertNotIn("changelog", json.loads((self.tmp / "guides" / f"{CUR}.json").read_text()))
        self.assertEqual(idx["merge_candidates"][0]["older"], OLD)

    def test_chain_folds_into_newest(self):
        g = lineage.all_guides(self.tmp)
        s14 = older_version(g[OLD][1])
        s14["meta"].update(season_number=14, patch="2.3.0", slug="dance-of-knives-rogue-overall-s14")
        (self.tmp / "guides" / "rogue" / "dance-of-knives-rogue-overall-s14.json").write_text(json.dumps(s14))
        with open(self.tmp / "out.log", "w") as log:
            stdout, sys.stdout = sys.stdout, log
            try:
                lineage.merge(self.tmp, "rogue/dance-of-knives-rogue-overall-s14", OLD)
                lineage.merge(self.tmp, OLD, CUR)
            finally:
                sys.stdout = stdout
        idx = json.loads((self.tmp / "guides" / "index.json").read_text())
        cur = next(x for x in idx["guides"] if x["id"] == CUR)
        self.assertEqual([v["id"] for v in cur["versions"]], [OLD, "rogue/dance-of-knives-rogue-overall-s14"])
        self.assertEqual(cur["changelog_count"], 2)
        self.assertTrue(all(h["superseded_by"] == CUR for h in idx["history"]))


if __name__ == "__main__":
    unittest.main()
