"""Skill packaging (tools/package_skill.py) and the installed skill's self-update (check_update.py)."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import package_skill  # noqa: E402

NAME = package_skill.NAME


class PackagingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = Path(tempfile.mkdtemp())
        cls.latest = package_skill.build(cls.out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_version_counts_skill_commits(self):
        self.assertRegex(self.latest["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(self.latest["version"].startswith(package_skill.BASE_VERSION + "."))

    def test_skill_zip_layout(self):
        with zipfile.ZipFile(self.out / "dist" / f"{NAME}-skill.zip") as z:
            names = z.namelist()
            self.assertIn(f"{NAME}/SKILL.md", names)
            self.assertIn(f"{NAME}/scripts/check_update.py", names)
            howto = z.read(f"{NAME}/HOWTO.txt").decode()
            self.assertIn("/plugin marketplace add CaustiSyn/Sanctuary-Architect", howto)
            self.assertIn("Debian", howto)
            self.assertNotIn("**", howto)
            self.assertFalse([n for n in names if "__pycache__" in n])
            info = json.loads(z.read(f"{NAME}/version.json"))
            self.assertEqual(info["version"], self.latest["version"])
            self.assertEqual(info["package"], "skill")
            self.assertIn(f"name: {NAME}\n", z.read(f"{NAME}/SKILL.md").decode())

    def test_plugin_and_marketplace(self):
        plugin = self.out / "dist" / "plugin" / NAME
        pj = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual((pj["name"], pj["version"]), (NAME, self.latest["version"]))
        self.assertTrue((plugin / "skills" / NAME / "SKILL.md").is_file())
        self.assertTrue((plugin / "HOWTO.txt").is_file())
        market = json.loads((self.out / ".claude-plugin" / "marketplace.json").read_text())
        entry = market["plugins"][0]
        self.assertEqual(entry["source"], f"./dist/plugin/{NAME}")
        self.assertEqual(entry["version"], self.latest["version"])

    def test_zips_are_reproducible(self):
        a = (self.out / "dist" / f"{NAME}-skill.zip").read_bytes()
        with tempfile.TemporaryDirectory() as d:
            package_skill.build(Path(d))
            self.assertEqual(a, (Path(d) / "dist" / f"{NAME}-skill.zip").read_bytes())


class UpdateCheckTest(unittest.TestCase):
    """Installs an old copy, publishes a newer one to a local latest.json, runs the check."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        out = self.tmp / "pub"
        latest = package_skill.build(out)
        self.zip = out / "dist" / f"{NAME}-skill.zip"
        latest["version"] = "999.0.0"
        latest["skill_zip"]["url"] = str(self.zip)
        self.latest_path = out / "dist" / "latest.json"
        self.latest_path.write_text(json.dumps(latest))
        # An "installed" older copy with a stale file the new version doesn't have
        self.inst = self.tmp / "install"
        with zipfile.ZipFile(self.zip) as z:
            z.extractall(self.inst)
        self.skill = self.inst / NAME
        info = json.loads((self.skill / "version.json").read_text())
        info["version"] = "0.0.1"
        (self.skill / "version.json").write_text(json.dumps(info))
        (self.skill / "stale.txt").write_text("old")

    def tearDown(self):
        for p in self.tmp.rglob("*"):
            try:
                p.chmod(0o755)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(Path(tempfile.gettempdir()) / f"{NAME}-999.0.0", ignore_errors=True)

    def run_check(self, url=None):
        env = {**os.environ, "SANCTUARY_ARCHITECT_LATEST_URL": url or str(self.latest_path)}
        r = subprocess.run([sys.executable, str(self.skill / "scripts" / "check_update.py")],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_updates_writable_install_in_place(self):
        out = self.run_check()
        self.assertIn("STATUS: UPDATED", out)
        self.assertFalse((self.skill / "stale.txt").exists())
        self.assertEqual(json.loads((self.skill / "version.json").read_text())["package"], "skill")
        self.assertIn("LATEST: 999.0.0", out)

    def test_up_to_date(self):
        info = json.loads((self.skill / "version.json").read_text())
        info["version"] = "999.0.0"
        (self.skill / "version.json").write_text(json.dumps(info))
        self.assertIn("STATUS: UP_TO_DATE", self.run_check())

    def test_plugin_install_is_staged(self):
        info = json.loads((self.skill / "version.json").read_text())
        info["package"] = "plugin"
        (self.skill / "version.json").write_text(json.dumps(info))
        out = self.run_check()
        self.assertIn("STATUS: STAGED", out)
        self.assertIn("claude plugin update", out)
        self.assertTrue((self.skill / "stale.txt").exists())
        staged = [l.split(": ", 1)[1] for l in out.splitlines() if l.startswith("SKILL_DIR: ")][0]
        self.assertTrue((Path(staged) / "SKILL.md").is_file())

    def test_bad_checksum_does_not_update(self):
        latest = json.loads(self.latest_path.read_text())
        latest["skill_zip"]["sha256"] = "0" * 64
        self.latest_path.write_text(json.dumps(latest))
        out = self.run_check()
        self.assertIn("STATUS: OFFLINE", out)
        self.assertTrue((self.skill / "stale.txt").exists())

    def test_unreachable_is_offline(self):
        self.assertIn("STATUS: OFFLINE", self.run_check(str(self.tmp / "missing.json")))

    def test_repo_checkout_is_dev(self):
        r = subprocess.run([sys.executable, str(ROOT / "skill" / "scripts" / "check_update.py")],
                           capture_output=True, text=True)
        self.assertIn("STATUS: DEV", r.stdout)


if __name__ == "__main__":
    unittest.main()
