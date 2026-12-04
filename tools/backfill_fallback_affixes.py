#!/usr/bin/env python3
"""Write `fallback_affixes` (the 5th and 6th stat to keep when a roll misses) on every Rare and
Legendary gear slot of every guide, from the game's affix pool and each build's stat priority.

    python tools/backfill_fallback_affixes.py [guides/<class>/<slug>.json ...] [--keep]

Without paths it does every guide. --keep leaves slots that already list fallbacks alone.
See skill/scripts/fallback_affixes.py for how they are picked.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import fallback_affixes  # noqa: E402


def main(argv):
    keep = "--keep" in argv
    paths = [Path(a) for a in argv if not a.startswith("--")] or sorted(
        p for p in (ROOT / "guides").glob("*/*.json"))
    for p in paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(d, dict) or "gear" not in d:
            continue
        n = fallback_affixes.fill(d, overwrite=not keep)
        p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"OK   {p.parent.name}/{p.stem}: {n} slots")


if __name__ == "__main__":
    main(sys.argv[1:])
