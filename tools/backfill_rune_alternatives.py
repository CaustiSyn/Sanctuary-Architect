#!/usr/bin/env python3
"""Give every recommended rune ranked alternatives (systems.runes[].alternatives).

Adds a systems.runes row for each runeword a gear slot sockets ("Runes: Igni + Vex") that the
Runes page does not list yet, then ranks up to three stand-ins for each rune with
skill/scripts/runes.py (same rune type, a trigger the build's skill bar can meet, same job,
Offering cost, ease of finding). Rows that already have alternatives are kept unless --overwrite.

    python tools/backfill_rune_alternatives.py [--write] [--overwrite] [guides/<class>/<slug>.json ...]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import runes  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--overwrite", action="store_true", help="re-rank rows that already have alternatives")
    a = ap.parse_args()
    files = [Path(f) for f in a.files] or sorted((ROOT / "guides").glob("*/*.json"))
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        if "meta" not in d:
            continue
        n = runes.fill(d, overwrite=a.overwrite)
        if n:
            print(f"{p.relative_to(ROOT) if p.is_absolute() else p}: {n} rune row(s) filled")
            if a.write:
                p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
