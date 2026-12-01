#!/usr/bin/env python3
"""Fill meta.submitted_by (and meta.updated_by) on guides that predate submitter tracking.

For each guides/<class>/<slug>.json without meta.submitted_by, walk the file's git history:
the first commit is the submission, the latest commit that changed the build (not only the
submitter fields) is the latest update. Each commit is mapped to a person, best source first:

  1. the pull request that merged it: the `claude-projects-attribution` github_login in its
     body (who asked Claude for the work), else the PR author;
  2. the commit author's GitHub noreply address (12345+login@users.noreply.github.com);
  3. "Claude" for a commit authored by Claude with no person behind it.

Needs a full clone (not shallow). Step 1 uses `gh api` and is skipped when gh is missing or
offline. Usage:
    python tools/backfill_submitters.py [--repo .] [--gh-repo OWNER/NAME] [--dry-run]
then re-render: python skill/scripts/render_build.py --all .
"""
import json
import re
import subprocess
import sys
from pathlib import Path

NOREPLY = re.compile(r"^(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com$")
ATTRIB = re.compile(r'claude-projects-attribution:\s*(\{.*?\})')


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def pr_login(gh_repo, sha, cache):
    if not gh_repo:
        return None
    if sha in cache:
        return cache[sha]
    login = None
    try:
        out = subprocess.run(["gh", "api", f"repos/{gh_repo}/commits/{sha}/pulls"],
                             check=True, capture_output=True, text=True, timeout=30).stdout
        prs = json.loads(out or "[]")
        if prs:
            m = ATTRIB.search(prs[0].get("body") or "")
            if m:
                login = (json.loads(m.group(1)).get("github_login") or "").split(",")[0].strip() or None
            login = login or (prs[0].get("user") or {}).get("login")
    except Exception:
        pass
    cache[sha] = login
    return login


def person(repo, gh_repo, sha, name, email, cache):
    login = pr_login(gh_repo, sha, cache)
    if login:
        return login
    m = NOREPLY.match(email)
    if m:
        return m.group(1)
    if name.lower() == "claude" or email == "noreply@anthropic.com":
        return "Claude"
    return None


def main(argv):
    repo, gh_repo, dry = Path("."), None, "--dry-run" in argv
    if "--repo" in argv:
        repo = Path(argv[argv.index("--repo") + 1])
    if "--gh-repo" in argv:
        gh_repo = argv[argv.index("--gh-repo") + 1]
    else:
        url = git(repo, "remote", "get-url", "origin").strip()
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", url) or re.search(r"/git/([^/]+/[^/.]+?)(?:\.git)?$", url)
        gh_repo = m.group(1) if m else None
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise SystemExit("ERROR: shallow clone; run `git fetch --unshallow` first")
    cache, changed = {}, 0
    for src in sorted((repo / "guides").glob("*/*.json")):
        data = json.loads(src.read_text(encoding="utf-8"))
        meta = data.setdefault("meta", {})
        if meta.get("submitted_by"):
            continue
        rel = src.relative_to(repo).as_posix()
        log = [l.split("\x1f") for l in git(repo, "log", "--follow", "--format=%H\x1f%an\x1f%ae", "--", rel).splitlines() if l]
        if not log:
            print(f"SKIP : {rel} (not committed yet)")
            continue
        people = [person(repo, gh_repo, *c, cache) for c in log]  # newest first
        first, latest = people[-1], people[0]
        if not first:
            print(f"SKIP : {rel} (no GitHub login for {log[-1][1]} <{log[-1][2]}>)")
            continue
        meta["submitted_by"] = first
        if latest and latest.lower() != first.lower():
            meta["updated_by"] = latest
        print(f"OK   : {rel}: submitted by {first}" + (f", updated by {latest}" if meta.get("updated_by") else ""))
        if not dry:
            src.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        changed += 1
    print(f"{'Would fill' if dry else 'Filled'} {changed} guide(s). Re-render: python skill/scripts/render_build.py --all {repo}")


if __name__ == "__main__":
    main(sys.argv[1:])
