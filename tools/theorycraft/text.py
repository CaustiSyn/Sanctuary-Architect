"""Turn Diablo IV tooltip templates into plain text and machine-readable effects.

A template looks like:
    "{c_important}Fireball{/c} deals {c_number}[SF_16*100|%x|]{/c} increased damage, ..."
`[expr|fmt|]` placeholders are evaluated with formula.Evaluator. A format containing `x`
is the game's own marker for a multiplicative ("[x]") bonus; `%` means a percentage.

parse_effects() classifies each number by the words around it. It is a heuristic: every
effect keeps its sentence so a reviewer (or Claude) can correct it, and effects carry
`conditional` and `scope` so the model can apply uptime and skill/tag filters.
"""
import re

from .formula import Evaluator

_PH = re.compile(r"\[([^\[\]]+?)\]")
_IF = re.compile(r"\{if:([^}]*)\}((?:(?!\{if:).)*?)(?:\{else\}((?:(?!\{if:).)*?))?\{/if\}", re.S)
_TAG = re.compile(r"\{/?(?:c|u|b|i|c_[a-z_]+|c:[0-9A-Fa-f]+|icon:[^}]*)\}")


def _resolve_ifs(s):
    # Tooltips show the non-mythic, non-advanced branch.
    for _ in range(8):
        n = _IF.sub(lambda m: (m.group(3) or "") if m.group(1).strip() in ("SF.IsMythic", "ADVANCED_TOOLTIP") or m.group(3) is not None else "", s)
        if n == s:
            break
        s = n
    return s


def fmt_number(v, spec):
    spec = spec or ""
    r = round(v, 2)
    txt = f"{r:g}"
    if "%" in spec:
        txt += "%"
        if "+" in spec and v >= 0:
            txt = "+" + txt
        if "x" in spec:
            txt = "×" + txt
    return txt


def split_placeholder(body):
    parts = body.split("|")
    return parts[0], "".join(parts[1:])


def render(template, ev: Evaluator, with_values=False):
    """Fill a tooltip template. Returns (text, values) where values is a list of
    (number, spec, start, end) offsets into the returned text when with_values=True."""
    s = _resolve_ifs(template or "")
    s = re.sub(r"(?i)\{(?:payload|dot|buff\w*|value|attr|heal|shield)[: ][^}]*\}", "#", s)
    s = re.sub(r"\{(SF_\d+)\}(?![^\[]*\])", lambda m: (lambda v: "#" if v is None else fmt_number(v, ""))(ev.evaluate(m.group(1))), s)
    s = re.sub(r"\{(?:Resource Cost|Combat Effect Chance|Cooldown Time)\}", "#", s)
    out, vals, pos = [], [], 0
    for m in _PH.finditer(s):
        expr, spec = split_placeholder(m.group(1))
        out.append(s[pos:m.start()])
        v = ev.evaluate(expr)
        txt = fmt_number(v, spec) if v is not None else "#"
        start = sum(len(x) for x in out)
        out.append(txt)
        vals.append((v, spec, start, start + len(txt)))
        pos = m.end()
    out.append(s[pos:])
    text = "".join(out)
    # strip colour/markup tags, adjusting value offsets
    if with_values:
        clean, mapping = [], []
        i = 0
        while i < len(text):
            m = _TAG.match(text, i)
            if m:
                i = m.end()
                continue
            mapping.append(i)
            clean.append(text[i])
            i += 1
        inv = {orig: new for new, orig in enumerate(mapping)}
        def remap(o):
            while o not in inv and o < len(text):
                o += 1
            return inv.get(o, len(clean))
        vals = [(v, sp, remap(a), remap(a) + (b - a)) for v, sp, a, b in vals]
        return _tidy("".join(clean)), vals
    return _tidy(_TAG.sub("", text)), None


def _tidy(s):
    s = s.replace("\r", "").replace("\u00a0", " ")
    s = re.sub(r"\{/?if[^}]*\}|\{else\}", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


# ---------------------------------------------------------------------------
# Effect classification
# ---------------------------------------------------------------------------
# (kind, regex on the clause text after/around the number). Order matters: first match wins.
_KINDS = [
    ("damage_reduction", r"damage reduction|reduc\w* (?:all )?damage (?:you )?tak|take \S+ less damage|less damage"),
    ("crit_damage", r"critical strike damage"),
    ("crit_chance", r"critical strike chance"),
    ("vulnerable_damage", r"vulnerable damage"),
    ("overpower_damage", r"overpower damage"),
    ("attack_speed", r"attack speed"),
    ("cooldown", r"cooldown"),
    ("damage_taken", r"\byou take\b|damage taken"),
    ("resource_cost", r"\bcosts?\b"),
    ("resource_gen", r"(?:mana|fury|spirit|energy|essence|faith|resource) (?:generation|regeneration)|generate|restore"),
    ("movement_speed", r"movement speed"),
    ("lucky_hit", r"lucky hit"),
    ("max_life", r"maximum life|max life"),
    ("armor", r"\barmor\b"),
    ("resistance", r"resistance"),
    ("barrier", r"barrier"),
    ("size", r"\bsize\b|radius"),
    ("duration", r"(?:increased|longer) duration|duration (?:is )?increased|duration by|\blonger\b"),
    ("damage", r"damage"),
]
_KIND_RE = [(k, re.compile(p, re.I)) for k, p in _KINDS]
_COND = re.compile(r"\b(when|whenever|after|while|for (?:\d+(?:\.\d+)?|#) seconds?|chance|if|every|each time|final|"
                   r"per (?:stack|charge|enemy|hit)|for each|alternating|"
                   r"against|vs\.?|to (?:crowd controlled|vulnerable|elite|boss|frozen|chilled|stunned|"
                   r"slowed|burning|poisoned|bleeding|close|distant|injured|healthy))\b", re.I)

# Trigger words that set the default uptime profile (see data/theorycraft/assumptions.json)
_CONDITIONS = [
    ("elite_or_boss", r"\b(?:elites?|bosses?)\b"),
    ("vulnerable", r"\bvulnerable\b"),
    ("crowd_controlled", r"crowd controlled|\bstunned\b|\bfrozen\b|\bfreeze\b|\bslowed\b|\bchilled\b|\bdazed\b|\bknocked|incapacitated|immobilized|staggered|\bstun\b"),
    ("close", r"\bclose\b"),
    ("distant", r"\bdistant\b"),
    ("healthy", r"\bhealthy\b"),
    ("injured", r"\binjured\b|low life|below \d+% life"),
    ("fortified", r"\bfortified\b"),
    ("barrier", r"\bbarrier\b"),
    ("overpower", r"\boverpower"),
    ("lucky_hit", r"lucky hit"),
    ("cooldown_cast", r"(?:after|when) (?:you )?(?:cast|use)"),
    ("kill", r"\bkill"),
    ("isolated", r"\bisolated\b"),
    ("channelling", r"\bchannel(?:l)?ing\b(?! skill)|while channel"),
]
_COND_RE = [(k, re.compile(p, re.I)) for k, p in _CONDITIONS]


def _clause(text, start, end):
    """The sentence (or semicolon/comma clause) that holds [start, end)."""
    lo = max(text.rfind(". ", 0, start), text.rfind("\n", 0, start), text.rfind("; ", 0, start))
    lo = 0 if lo < 0 else lo + 1
    hi_candidates = [i for i in (text.find(". ", end), text.find("\n", end), text.find("; ", end)) if i >= 0]
    hi = min(hi_candidates) if hi_candidates else len(text)
    return text[lo:hi].strip()


_SUBJECT = re.compile(r"(?:^|\b(?:Your|your)\s+)((?:[A-Z][\w'-]+\s+){0,2}[A-Z][\w'-]+?)s?\s+(?:Skills?\s+)?(?:deals?|gains?|have|has)\b")
_GENERIC_SUBJECTS = {"you", "your", "skill", "skills", "it", "this", "they", "enemies", "enemy", "all", "attack",
                     "attacks", "damage", "each", "every", "core", "basic", "ultimate", "mastery", "defensive",
                     "non-basic", "non-physical", "critical strike", "lucky hit", "elite", "elites", "boss", "bosses"}


def _unknown_subject(clause, skill_names, tag_names):
    """A capitalised subject such as 'Arrow Storms' or 'Reload Skills' that is neither one of
    the class's skills nor a known tag: the effect only helps builds that have that source."""
    m = _SUBJECT.search(clause)
    if not m:
        return None
    subj = re.sub(r"^(?:Your|your)\s+", "", m.group(1).strip())
    subj = re.sub(r"\s+Skills?$", "", subj)
    low = subj.lower()
    if not subj or low.endswith("'s"):
        return None
    if low in _GENERIC_SUBJECTS or any(low in (t.lower(), t.lower() + "s", t.lower().rstrip("s")) for t in tag_names):
        return None
    if any(low.startswith(s.lower()) for s in skill_names):
        return None
    return subj


def parse_effects(text, values, skill_names=(), tag_names=()):
    """values: list of (number, spec, start, end) from render(with_values=True)."""
    effects = []
    starts = sorted(a for _, _, a, _ in values)
    ends = sorted(b for _, _, _, b in values)
    # "deal 1% to 300% of their normal damage": one multiplier worth the average roll
    ranges = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)% to (\d+(?:\.\d+)?)% of (?:their |its |your )?normal damage", text):
        avg = (float(m.group(1)) + float(m.group(2))) / 200.0
        ranges.append((m.start(), m.end()))
        effects.append({"kind": "damage", "up_to": False, "value": round(avg - 1, 4), "chance": None, "mult": True,
                        "conditional": False, "conditions": [], "skills": [], "tags": [],
                        "text": _clause(text, m.start(), m.end())[:240]})
    values = [x for x in values if not any(lo <= x[2] < hi for lo, hi in ranges)]
    chance = None  # "X% chance to ..." scales the next effect in the same clause
    chance_clause = None
    for v, spec, a, b in values:
        if "%" not in spec:
            continue  # counts, seconds and flat numbers are kept in the text only
        nxt = min([s for s in starts if s >= b] + [len(text)])
        prv = max([e for e in ends if e <= a] + [0])
        clause = _clause(text, a, b)
        local = re.split(r"\.(?:\s|$)|\n| and | but |, ", text[b:nxt])[0][:80]
        before = re.split(r"\.(?:\s|$)|\n|, ", text[prv:a])[-1][-80:]
        if re.match(r"\s*chance\b", local, re.I):
            chance, chance_clause = (v or 0) / 100.0, clause
            continue
        kind = next((k for k, rx in _KIND_RE if rx.search(local)), None)
        if not kind:
            kind = next((k for k, rx in _KIND_RE if rx.search(before)), None)
        if not kind:
            continue
        if kind == "damage" and re.search(r"of (?:their |its |your )?normal damage", local, re.I):
            kind = "damage_scale"
        mult = "x" in spec
        sign = 1
        if kind in ("cooldown", "resource_cost") and re.search(r"increase", before + local, re.I) \
                and not re.search(r"reduc", before + local, re.I):
            sign = -1  # a longer cooldown or a higher cost is a drawback
        elif kind not in ("cooldown", "resource_cost", "damage_reduction", "damage_taken") and \
                re.search(r"\breduc\w*|\blose\b|\bdecreas\w*", before + local, re.I):
            sign = -1  # e.g. "Maximum Life is reduced by 75%"
        unnamed = clause
        for sn in skill_names:
            unnamed = re.sub(r"\b" + re.escape(sn) + r"\b", "", unnamed)
        conds = [k for k, rx in _COND_RE if rx.search(unnamed)]
        scope_skills = [s for s in skill_names if re.search(r"\b" + re.escape(s) + r"(?:'s)?\b", clause, re.I)]
        scope_tags = [t for t in tag_names if re.search(r"(?<!Non-)\b" + re.escape(t) + r"s?\b", clause)]
        subj = _unknown_subject(clause, skill_names, tag_names)
        if subj and not scope_skills:
            scope_tags.append(subj)  # "Your Arrow Storms deal ...": a source this skill may not have
        value = None if v is None else sign * v / 100.0
        p = chance if (chance is not None and chance_clause == clause) else None
        if p is not None and value is not None:
            value *= p
        up_to = bool(re.search(r"up to\s*$", before, re.I)) or bool(
            re.search(r"\bbut (?:this|the) bonus is reduced|decays?|diminish|maximum (?:damage )?bonus|alternating", clause, re.I))
        effects.append({
            "kind": kind,
            "up_to": up_to,
            "value": None if value is None else round(value, 4),
            "chance": p,
            "mult": mult,
            "conditional": (bool(_COND.search(unnamed)) or bool(conds)) and p is None,
            "conditions": conds,
            "skills": scope_skills,
            "tags": scope_tags,
            "text": clause[:240],
        })
    return effects
