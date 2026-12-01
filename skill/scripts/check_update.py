#!/usr/bin/env python3
"""Check this installed copy of the skill against the published version, and update it.

    python <skill folder>/scripts/check_update.py

The first line of output is one of:

    STATUS: DEV          running from a repo checkout (no version.json); the repo is the newest copy
    STATUS: UP_TO_DATE   installed version is the published one (or newer)
    STATUS: UPDATED      this folder was updated in place; re-read SKILL.md from SKILL_DIR
    STATUS: STAGED       this folder can't be changed (claude.ai upload, plugin cache); a fresh copy
                         was unpacked to SKILL_DIR: use it for this run, then follow PERMANENT
    STATUS: OFFLINE      the published version could not be fetched; carry on with this copy

Followed by KEY: value lines (INSTALLED, LATEST, SKILL_DIR, PERMANENT). It never fails the run:
any error ends in OFFLINE with exit code 0. Standard library only.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

NAME = "sanctuary-architect"
REPO = "CaustiSyn/Sanctuary-Architect"
LATEST_URL = os.environ.get(
    "SANCTUARY_ARCHITECT_LATEST_URL",
    f"https://raw.githubusercontent.com/{REPO}/Sanctuary-Architect/dist/latest.json")
SKILL_DIR = Path(__file__).resolve().parent.parent
TIMEOUT = 15


def vtuple(v: str) -> tuple[int, ...]:
    out = []
    for part in str(v).split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple(out)


def fetch(url: str) -> bytes:
    if url.startswith("file://") or os.path.exists(url):
        return Path(url.removeprefix("file://")).read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": f"{NAME}-update-check", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def unpack(blob: bytes, dest: Path) -> Path:
    """Extract the skill zip into dest; returns dest/sanctuary-architect. Refuses paths that escape."""
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for m in z.infolist():
            target = (dest / m.filename).resolve()
            if root not in target.parents and target != root:
                raise ValueError(f"unsafe path in zip: {m.filename}")
        z.extractall(dest)
    folder = dest / NAME
    if not (folder / "SKILL.md").is_file():
        raise ValueError("zip has no SKILL.md")
    return folder


def writable(folder: Path) -> bool:
    try:
        probe = folder / ".update-probe"
        probe.write_text("x")
        probe.unlink()
        return True
    except OSError:
        return False


def replace_contents(folder: Path, fresh: Path, package: str) -> None:
    """Make folder match fresh: copy every file over, drop files the new version no longer has."""
    new_files = {p.relative_to(fresh) for p in fresh.rglob("*") if p.is_file()}
    for rel in sorted(new_files):
        out = folder / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(fresh / rel, out)
    for p in sorted(folder.rglob("*"), reverse=True):
        rel = p.relative_to(folder)
        if p.is_file() and rel not in new_files and "__pycache__" not in rel.parts:
            p.unlink()
        elif p.is_dir() and not any(p.iterdir()):
            p.rmdir()
    info = json.loads((folder / "version.json").read_text(encoding="utf-8"))
    info["package"] = package
    (folder / "version.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")


def say(status: str, **fields: str) -> None:
    print(f"STATUS: {status}")
    for k, v in fields.items():
        if v:
            print(f"{k.upper()}: {v}")


def main() -> int:
    vfile = SKILL_DIR / "version.json"
    if not vfile.is_file():
        say("DEV", skill_dir=str(SKILL_DIR), note="repo checkout; no version check needed")
        return 0
    local = json.loads(vfile.read_text(encoding="utf-8"))
    installed, package = local.get("version", "0"), local.get("package", "skill")

    try:
        latest = json.loads(fetch(LATEST_URL))
        newest = latest["version"]
    except Exception as e:  # noqa: BLE001 - never block the skill on a failed check
        say("OFFLINE", installed=installed, skill_dir=str(SKILL_DIR), note=f"{type(e).__name__}: {e}")
        return 0

    if vtuple(newest) <= vtuple(installed):
        say("UP_TO_DATE", installed=installed, latest=newest, skill_dir=str(SKILL_DIR))
        return 0

    try:
        blob = fetch(latest["skill_zip"]["url"])
        want = latest["skill_zip"].get("sha256")
        if want and hashlib.sha256(blob).hexdigest() != want:
            raise ValueError("checksum mismatch (download incomplete or file changed mid-publish)")
        staged = unpack(blob, Path(tempfile.gettempdir()) / f"{NAME}-{newest}")
    except Exception as e:  # noqa: BLE001
        say("OFFLINE", installed=installed, latest=newest, skill_dir=str(SKILL_DIR),
            note=f"newer version exists but download failed: {type(e).__name__}: {e}")
        return 0

    plugin_cmds = (f"claude plugin marketplace update {NAME} && claude plugin update {NAME}@{NAME}"
                   " (or /plugin > Marketplaces > Update), then /reload-plugins or restart")
    note = ""
    if package == "skill" and writable(SKILL_DIR):
        try:
            replace_contents(SKILL_DIR, staged, package)
            say("UPDATED", installed=installed, latest=newest, skill_dir=str(SKILL_DIR),
                note="re-read SKILL.md from SKILL_DIR before continuing")
            return 0
        except OSError as e:
            note = f"in-place update failed ({e}); using the staged copy"

    permanent = plugin_cmds if package == "plugin" else (
        f"upload {latest['skill_zip']['url']} as the {NAME} skill (claude.ai Settings > Capabilities > Skills), "
        f"or unzip it into ~/.claude/skills/")
    say("STAGED", installed=installed, latest=newest, skill_dir=str(staged), permanent=permanent,
        note=note or "run every script and read every file from SKILL_DIR for this run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
