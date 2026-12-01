"""Every rendered guide's inline JavaScript parses (a syntax error blanks the whole guide),
and its embedded build data is valid JSON."""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.S)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TemplateScriptTest(unittest.TestCase):
    def test_guide_scripts_parse(self):
        guides = sorted((ROOT / "guides").glob("*/*.html"))
        self.assertTrue(guides)
        with tempfile.TemporaryDirectory() as tmp:
            for g in guides:
                for n, (attrs, js) in enumerate(SCRIPT.findall(g.read_text(encoding="utf-8"))):
                    if "application/json" in attrs:
                        json.loads(js)  # the embedded build data
                        continue
                    f = Path(tmp) / f"s{n}.js"
                    f.write_text(js, encoding="utf-8")
                    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, f"{g.relative_to(ROOT)} script {n}: {r.stderr.strip()[:400]}")


if __name__ == "__main__":
    unittest.main()
