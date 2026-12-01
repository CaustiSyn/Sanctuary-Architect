#!/usr/bin/env python3
"""Package the Sanctuary Architect skill as a skill zip and a Claude Code plugin.

    python tools/package_skill.py            # writes dist/ and .claude-plugin/marketplace.json
    python tools/package_skill.py --check    # build into a temp dir only (used on pull requests)

Outputs (committed to the default branch by .github/workflows/package-skill.yml):

    dist/sanctuary-architect-skill.zip    upload on claude.ai (Settings > Capabilities > Skills),
                                          or unzip into ~/.claude/skills/ for Claude Code
    dist/sanctuary-architect-plugin.zip   the same skill as a Claude Code plugin
    dist/plugin/sanctuary-architect/      the unpacked plugin, which the marketplace below points at
    dist/<package>/HOWTO.txt              INSTALL.md as plain text, inside both zips
    dist/latest.json                      the published version; the skill's update check reads it
    .claude-plugin/marketplace.json       lets Claude Code install the plugin from this repo

Version: BASE_VERSION + "." + the number of commits that touched skill/ or this file, so every
change to the skill gets a higher version with nobody bumping a number. Bump BASE_VERSION for
a big change. The zips are byte-for-byte reproducible (fixed timestamps, sorted entries).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_SRC = ROOT / "skill"
NAME = "sanctuary-architect"
BASE_VERSION = "1.0"
REPO = "CaustiSyn/Sanctuary-Architect"
BRANCH = "Sanctuary-Architect"
RAW = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}"
DESCRIPTION = ("Diablo 4 build architect: researches the current season and writes Maxroll-style "
               "build guides into the Sanctuary Architect app.")
VERSION_PATHS = ["skill", "tools/package_skill.py", "INSTALL.md"]
ZIP_TIME = (2020, 1, 1, 0, 0, 0)
SKIP_PARTS = {"__pycache__", ".DS_Store"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def compute_version() -> tuple[str, str, str]:
    """(version, commit sha, commit date) of the newest commit that changed the skill."""
    try:
        count = git("rev-list", "--count", "HEAD", "--", *VERSION_PATHS)
        sha = git("log", "-1", "--format=%H", "--", *VERSION_PATHS)
        date = git("log", "-1", "--format=%cI", "--", *VERSION_PATHS)
        if git("rev-parse", "--is-shallow-repository") == "true":
            sys.exit("Shallow clone: the version needs full history (actions/checkout fetch-depth: 0).")
    except (subprocess.CalledProcessError, FileNotFoundError):
        sys.exit("Need a git checkout to compute the version.")
    return f"{BASE_VERSION}.{int(count)}", sha, date


def app_version() -> str:
    try:
        return json.loads((ROOT / "app" / "package.json").read_text(encoding="utf-8"))["version"]
    except (OSError, KeyError, ValueError):
        return ""


def skill_files() -> list[Path]:
    """Tracked files under skill/ (falls back to a directory walk outside git)."""
    try:
        listed = git("ls-files", "-z", "--", "skill").split("\0")
        files = [ROOT / p for p in listed if p]
    except subprocess.CalledProcessError:
        files = [p for p in SKILL_SRC.rglob("*") if p.is_file()]
    return sorted(p for p in files if p.is_file() and not SKIP_PARTS & set(p.parts) and p.suffix != ".pyc")


def skill_md(text: str) -> str:
    """The packaged SKILL.md always carries the published name."""
    return re.sub(r"(?m)^name:\s*.*$", f"name: {NAME}", text, count=1)


def howto_text() -> str:
    """INSTALL.md as plain text (HOWTO.txt in each package), with Windows line endings."""
    text = (ROOT / "INSTALL.md").read_text(encoding="utf-8")
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text).replace("`", "")
    text = re.sub(r"(?m)^(#+) (.*)$", lambda m: m.group(2).upper() if len(m.group(1)) < 3 else m.group(2), text)
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


def write_skill(dest: Path, info: dict, package: str) -> None:
    for src in skill_files():
        rel = src.relative_to(SKILL_SRC)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if rel.as_posix() == "SKILL.md":
            out.write_text(skill_md(src.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        else:
            shutil.copyfile(src, out)
    (dest / "version.json").write_text(json.dumps({**info, "package": package}, indent=2) + "\n",
                                       encoding="utf-8", newline="\n")
    (dest / "HOWTO.txt").write_bytes(howto_text().encode("utf-8"))


def zip_dir(src: Path, arc_root: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_dir():
                continue
            zi = zipfile.ZipInfo(f"{arc_root}/{p.relative_to(src).as_posix()}", ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, p.read_bytes())
    return buf.getvalue()


def build(out_root: Path) -> dict:
    version, sha, date = compute_version()
    info = {"name": NAME, "version": version, "commit": sha, "built_from": date, "repo": REPO}
    dist = out_root / "dist"
    tmp = Path(tempfile.mkdtemp())
    try:
        # Standalone skill: <zip>/sanctuary-architect/SKILL.md
        skill_dir = tmp / "skill" / NAME
        write_skill(skill_dir, info, "skill")
        skill_zip = zip_dir(skill_dir, NAME)

        # Plugin: <plugin>/.claude-plugin/plugin.json + skills/sanctuary-architect/
        plugin_dir = tmp / "plugin" / NAME
        write_skill(plugin_dir / "skills" / NAME, info, "plugin")
        (plugin_dir / ".claude-plugin").mkdir(parents=True)
        plugin_json = {
            "name": NAME, "version": version, "description": DESCRIPTION,
            "author": {"name": "CaustiSyn"}, "homepage": f"https://github.com/{REPO}",
            "repository": f"https://github.com/{REPO}", "license": "UNLICENSED",
            "keywords": ["diablo-4", "build-guide", "theorycraft"],
        }
        (plugin_dir / ".claude-plugin" / "plugin.json").write_text(json.dumps(plugin_json, indent=2) + "\n",
                                                                     encoding="utf-8", newline="\n")
        (plugin_dir / "HOWTO.txt").write_bytes(howto_text().encode("utf-8"))
        plugin_zip = zip_dir(plugin_dir, NAME)

        if dist.exists():
            for old in ("plugin", f"{NAME}-skill.zip", f"{NAME}-plugin.zip", "latest.json"):
                p = dist / old
                shutil.rmtree(p) if p.is_dir() else p.unlink(missing_ok=True)
        (dist / "plugin").mkdir(parents=True, exist_ok=True)
        shutil.copytree(plugin_dir, dist / "plugin" / NAME)
        (dist / f"{NAME}-skill.zip").write_bytes(skill_zip)
        (dist / f"{NAME}-plugin.zip").write_bytes(plugin_zip)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    latest = {
        **info,
        "skill_zip": {"url": f"{RAW}/dist/{NAME}-skill.zip", "sha256": hashlib.sha256(skill_zip).hexdigest(),
                      "bytes": len(skill_zip)},
        "plugin_zip": {"url": f"{RAW}/dist/{NAME}-plugin.zip", "sha256": hashlib.sha256(plugin_zip).hexdigest(),
                       "bytes": len(plugin_zip)},
        "plugin_install": [f"/plugin marketplace add {REPO}", f"/plugin install {NAME}@{NAME}"],
        "app_version": app_version(),
        "app_download": f"https://github.com/{REPO}/releases/latest",
    }
    (dist / "latest.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8", newline="\n")

    market = {
        "name": NAME,
        "owner": {"name": "CaustiSyn"},
        "metadata": {"description": "Sanctuary Architect: Diablo 4 build guides with Claude.", "version": version},
        "plugins": [{"name": NAME, "source": f"./dist/plugin/{NAME}", "description": DESCRIPTION,
                     "version": version, "category": "productivity"}],
    }
    (out_root / ".claude-plugin").mkdir(exist_ok=True)
    (out_root / ".claude-plugin" / "marketplace.json").write_text(json.dumps(market, indent=2) + "\n",
                                                                  encoding="utf-8", newline="\n")
    return latest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="build into a temp dir and validate, write nothing")
    args = ap.parse_args()
    if args.check:
        with tempfile.TemporaryDirectory() as d:
            latest = build(Path(d))
            with zipfile.ZipFile(Path(d) / "dist" / f"{NAME}-skill.zip") as z:
                names = z.namelist()
                assert f"{NAME}/SKILL.md" in names and f"{NAME}/version.json" in names, "skill zip layout"
                assert z.read(f"{NAME}/SKILL.md").decode().splitlines()[1] == f"name: {NAME}", "SKILL.md name"
            assert (Path(d) / "dist" / "plugin" / NAME / ".claude-plugin" / "plugin.json").is_file()
    else:
        latest = build(ROOT)
    print(f"{NAME} {latest['version']}  skill {latest['skill_zip']['bytes']:,} B  "
          f"plugin {latest['plugin_zip']['bytes']:,} B  (commit {latest['commit'][:7]})")


if __name__ == "__main__":
    main()
