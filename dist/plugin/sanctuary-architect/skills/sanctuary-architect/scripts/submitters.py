"""Who submitted a build, and the name to show for them.

`meta.submitted_by` holds the submitter's GitHub login (or "Claude" when no person asked for
the build, e.g. a scheduled run). `meta.updated_by` is who submitted the latest in-place
update, when that was someone else. Display names come from assets/submitters.json; a login
not listed there is shown with each hyphen-separated part capitalised.
"""
import json
import re
from pathlib import Path

NAMES = Path(__file__).resolve().parent.parent / "assets" / "submitters.json"
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_cache = None


def _names():
    global _cache
    if _cache is None:
        try:
            raw = json.loads(NAMES.read_text(encoding="utf-8"))
        except Exception:
            raw = {}
        _cache = {k.lower(): v for k, v in raw.items() if not k.startswith("_")}
    return _cache


def key(login):
    """Stable, case-insensitive key for a login ('' when unknown)."""
    return str(login or "").strip().lstrip("@").lower()


def display(login):
    k = key(login)
    if not k:
        return ""
    if k in _names():
        return _names()[k]
    raw = str(login).strip().lstrip("@")
    return raw if any(c.isupper() for c in raw) else "-".join(p[:1].upper() + p[1:] for p in raw.split("-"))


def valid(login):
    k = key(login)
    return k == "claude" or bool(LOGIN_RE.match(k))


def of(meta):
    """(submitter key, latest-update key) for a guide's meta."""
    meta = meta or {}
    sub = key(meta.get("submitted_by"))
    return sub, key(meta.get("updated_by")) or sub
