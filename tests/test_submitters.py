"""Submitter names on builds (skill/scripts/submitters.py, lineage nuance gate, index fields)."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import lineage  # noqa: E402
import render_build  # noqa: E402
import submitters  # noqa: E402
from test_lineage import CUR, OLD, older_version  # noqa: E402


class DisplayTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(submitters.display("syncrosys"), "Syncrosys")
        self.assertEqual(submitters.display("Real-Caustic"), "Real-Caustic")
        self.assertEqual(submitters.display("real-caustic"), "Real-Caustic")
        self.assertEqual(submitters.display("claude"), "Claude")
        self.assertEqual(submitters.display("some-new-user"), "Some-New-User")
        self.assertEqual(submitters.display("@MixedCase"), "MixedCase")
        self.assertEqual(submitters.display(""), "")

    def test_validation(self):
        self.assertTrue(submitters.valid("Claude"))
        self.assertTrue(submitters.valid("real-caustic"))
        self.assertFalse(submitters.valid("Kevin Webb"))
        data = json.loads((ROOT / "guides" / f"{CUR}.json").read_text())
        data["meta"]["submitted_by"] = "Kevin Webb"
        data["meta"]["nuances"] = "not a list"
        errors, _ = render_build.validate(data)
        self.assertTrue(any("submitted_by" in e for e in errors))
        self.assertTrue(any("nuances" in e for e in errors))

    def test_every_live_guide_has_a_submitter(self):
        for gid, (_, d) in lineage.all_guides(ROOT).items():
            self.assertTrue(d["meta"].get("submitted_by"), gid)


class LineageSubmitterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "guides", self.tmp / "guides")
        shutil.copytree(ROOT / "data", self.tmp / "data")
        self.cur = json.loads((self.tmp / "guides" / f"{CUR}.json").read_text())
        self.old = older_version(self.cur)
        self.old["meta"]["submitted_by"] = "Real-Caustic"
        self.cur["meta"]["submitted_by"] = "syncrosys"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write(self):
        (self.tmp / "guides" / f"{OLD}.json").write_text(json.dumps(self.old))
        (self.tmp / "guides" / f"{CUR}.json").write_text(json.dumps(self.cur))

    def quiet(self, fn, *a, **k):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*a, **k)

    def test_close_versions_merge_and_show_latest_submitter(self):
        self.write()
        self.assertEqual(len(lineage.find_candidates(lineage.all_guides(self.tmp))), 1)
        entry = self.quiet(lineage.merge, self.tmp, OLD, CUR)
        self.assertEqual(entry["by"], "real-caustic")
        idx = json.loads((self.tmp / "guides" / "index.json").read_text())
        cur = next(g for g in idx["guides"] if g["id"] == CUR)
        self.assertEqual(cur["submitted_by"], "Syncrosys")
        self.assertEqual(cur["first_submitted_by"], "Real-Caustic")
        self.assertEqual(cur["contributors"], ["Syncrosys", "Real-Caustic"])
        self.assertEqual(cur["versions"][0]["submitted_by"], "Real-Caustic")
        html = (self.tmp / "guides" / f"{CUR}.html").read_text()
        self.assertIn('"real-caustic": "Real-Caustic"', html)

    def test_nuances_keep_builds_separate(self):
        self.old["meta"]["nuances"] = ["Keep Shadow Step for the mobility, even if it costs damage."]
        self.write()
        self.assertEqual(lineage.find_candidates(lineage.all_guides(self.tmp)), [])
        with self.assertRaises(SystemExit):
            self.quiet(lineage.merge, self.tmp, OLD, CUR)
        self.quiet(lineage.merge, self.tmp, OLD, CUR, force=True)

    def test_same_submitter_with_nuances_still_merges(self):
        self.old["meta"]["submitted_by"] = "syncrosys"
        self.old["meta"]["nuances"] = ["Prefers Shadow Step."]
        self.write()
        self.assertEqual(len(lineage.find_candidates(lineage.all_guides(self.tmp))), 1)

    def test_index_lists_submitters_and_updater(self):
        # Live guides are copied in, so count real-caustic's existing builds as the baseline.
        live = sum(1 for _, d in lineage.all_guides(self.tmp).values()
                   if str(d["meta"].get("submitted_by", "")).lower() == "real-caustic")
        self.cur["meta"]["updated_by"] = "real-caustic"
        self.write()
        with contextlib.redirect_stdout(io.StringIO()):
            render_build.rebuild_index(self.tmp)
        idx = json.loads((self.tmp / "guides" / "index.json").read_text())
        cur = next(g for g in idx["guides"] if g["id"] == CUR)
        self.assertEqual((cur["submitted_by"], cur["updated_by"], cur["updater"]), ("Syncrosys", "Real-Caustic", "real-caustic"))
        names = {s["name"]: s["builds"] for s in idx["submitters"]}
        self.assertEqual(names["Real-Caustic"], live + 1)


if __name__ == "__main__":
    unittest.main()
