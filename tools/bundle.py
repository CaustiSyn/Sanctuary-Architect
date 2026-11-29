#!/usr/bin/env python3
"""Copy guides and shared assets into app/src/bundled so the app works offline on first launch.
Run before every app build (the CI workflows do this)."""
import shutil
from pathlib import Path

root = Path(__file__).resolve().parent.parent
dst = root / "app" / "src" / "bundled"
shutil.rmtree(dst, ignore_errors=True)
(dst / "guides").mkdir(parents=True)
(dst / "skill" / "assets").mkdir(parents=True)
for p in (root / "guides").rglob("*"):
    if p.suffix in {".html", ".json"} and not (p.suffix == ".json" and p.name != "index.json"):
        t = dst / "guides" / p.relative_to(root / "guides")
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, t)
for n in ("classes.json", "crests.json"):
    shutil.copy2(root / "skill" / "assets" / n, dst / "skill" / "assets" / n)
print("bundled", sum(1 for _ in dst.rglob("*") if _.is_file()), "files")
