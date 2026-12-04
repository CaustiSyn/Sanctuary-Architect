"""Runes and runewords: game rules, validation, and ranked alternatives for each recommended rune.

Rules (Season 16, patch 3.3.0; skill/assets/runes.json from the game's Item/Rune_* files):
- A runeword is exactly one **Ritual** rune (the condition, which gains Offering) and one
  **Invocation** rune (the effect, which fires when enough Offering is stored), socketed in the
  same item. Two Rituals or two Invocations do nothing.
- A Ritual's `offering` is what it gains per trigger; an Invocation's `offering` is its cost.
  Excess Offering does the Invocation's `overflow` (longer duration, more stacks, ...).

Guides name runewords in `systems.runes[].name` ("Igni + Vex") and in gear `socket` text
("Runes: Igni + Vex"). Each `systems.runes` entry may carry
    "alternatives": {"Igni": [{"name": "Tam", "why": "..."}, ...], "Vex": [...]}
a ranked list (best first) of what to socket instead when the player lacks that rune.
`problems()` rejects unknown runes, invalid pairs and alternatives that are not real runes of the
same type (an alternative must keep the runeword a valid Ritual + Invocation pair). `fill()`
adds a `systems.runes` row for every socketed runeword and ranks alternatives where missing;
the renderer fills them on the fly too, so a guide is never shown without them.

How alternatives are ranked (`suggest()`): same type as the rune replaced, not already in the
guide's rune plan, and only Rituals whose condition the build's skill bar can meet (Tam needs a
non-Channeled Core skill, Zan an Ultimate, Moni Mobility/Macabre skills, Ur/Nagu minions, ...).
Then score: same play pattern / job as the primary (+3, or +1.5 for a related one), the guide's
purpose (speedfarming favours movement, bossing damage, pushing defence), a strong build fit
(+1), the Offering economy (an Invocation that costs far more than the one it replaces fires far
less often with the same Ritual), and how easy it is to find (Magic > Rare > Legendary), since
the reader is missing the primary.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"

MAX_ALTS = 3
RARITY_EASE = {"Magic": 0.6, "Rare": 0.3, "Legendary": 0.0}
RELATED_FAMILY = {"cast": {"hit"}, "hit": {"cast"}, "move": {"cast"}, "stand": {"cast"},
                  "defense": {"stand"}, "minion": {"cast"}}
RELATED_ROLE = {"damage": {"cooldown", "proc"}, "cooldown": {"damage"}, "proc": {"damage", "cc"},
                "defense": {"mobility", "cc"}, "mobility": {"defense"}, "cc": {"defense", "proc"},
                "resource": {"cooldown", "damage"}}
FAMILY_LABEL = {"cast": "casting skills", "hit": "hitting enemies", "move": "moving", "stand": "standing still",
                "defense": "taking or dodging damage", "minion": "minions / summons"}
ROLE_LABEL = {"damage": "damage buff", "cooldown": "cooldown reduction", "proc": "extra damage proc",
              "defense": "defence", "mobility": "mobility", "cc": "crowd control", "resource": "resource"}
PURPOSE_FAMILY = {"speedfarming": {"move": 1.5, "cast": 0.5, "stand": -2.0},
                  "bossing": {"stand": 1.0, "cast": 1.0, "move": -0.5},
                  "pushing": {"defense": 0.5, "cast": 0.5, "stand": -0.5},
                  "overall": {"cast": 0.5, "move": 0.5}, "leveling": {"move": 1.0, "cast": 0.5, "stand": -1.0}}
PURPOSE_ROLE = {"speedfarming": {"mobility": 1.5, "damage": 0.5, "proc": 0.5},
                "bossing": {"damage": 1.5, "cooldown": 1.0, "mobility": -0.5},
                "pushing": {"defense": 1.0, "damage": 1.0},
                "overall": {"damage": 1.0, "defense": 0.5}, "leveling": {"mobility": 1.0, "proc": 0.5, "damage": 0.5}}
CC_WORDS = re.compile(r"\b(stun|freez|immobiliz|knock|daze|fear|taunt|pull|chill|slow|tether|petrif|trap)", re.I)
MINION_TAGS = {"Minion", "Minions", "Companion", "Companions", "Skeleton", "Skeletal", "Golem"}
SUMMON_TAGS = MINION_TAGS | {"Summoning"}


@lru_cache(maxsize=1)
def table():
    p = ASSETS / "runes.json"
    return json.loads(p.read_text(encoding="utf-8")).get("runes", {}) if p.exists() else {}


def get(name):
    return table().get(str(name or "").strip())


def _plain(text):
    return re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(text or "")).strip()


def word_names(text):
    """'Igni + Vex', 'Ritual: Igni / Invocation: Vex', 'Runes: Igni + Vex' -> ['Igni', 'Vex']."""
    t = re.sub(r"\([^()]*\)", "", _plain(text))
    t = re.sub(r"\b(runes?|ritual|invocation)\s*:", "", t, flags=re.I)
    t = re.sub(r"\s+runes?\s*$", "", t.strip(), flags=re.I)
    return [p.strip() for p in re.split(r"\s*(?:\+|/|,|\band\b)\s*", t) if p.strip()]


def pair_problem(names):
    """None if names are a valid runeword (one Ritual + one Invocation), else why not."""
    unknown = [n for n in names if not get(n)]
    if unknown:
        return f"unknown rune(s) {', '.join(unknown)} (not in skill/assets/runes.json from the game files)"
    types = sorted(get(n)["type"] for n in names)
    if types != ["Invocation", "Ritual"]:
        return (f"'{' + '.join(names)}' is not a runeword: it needs exactly one Ritual and one Invocation rune "
                f"in the same item (got {', '.join(n + ' (' + get(n)['type'] + ')' for n in names)})")
    return None


def _ordered(names):
    """Ritual first, Invocation second (how the game and the guides write them)."""
    return sorted(names, key=lambda n: (get(n) or {}).get("type") != "Ritual")


def socket_words(d):
    """[(names, [slot labels])] for every rune option in gear socket text (gear.slots and every stage)."""
    import sockets  # local: sockets imports tempering/equip_rules, which this module does not need otherwise
    out = {}
    lists = [(d.get("gear") or {}).get("slots") or []] + \
            [st.get("slots") or [] for st in (d.get("gear") or {}).get("stages") or []]
    for slots in lists:
        for s in slots:
            for opt in sockets.parse(s.get("socket"))["options"]:
                names = [f["name"] for f in opt if f.get("kind") == "rune"]
                if names:
                    key = tuple(_ordered(names))
                    out.setdefault(key, [])
                    if s.get("slot") and s["slot"] not in out[key]:
                        out[key].append(s["slot"])
    return list(out.items())


def plan_runes(d):
    """Every rune name the guide recommends (systems.runes rows and socket runewords)."""
    names = set()
    for r in (d.get("systems") or {}).get("runes") or []:
        names |= {n for n in word_names(r.get("name")) if get(n)}
    for key, _ in socket_words(d):
        names |= {n for n in key if get(n)}
    return names


# ---------- what the build can trigger ----------

@lru_cache(maxsize=16)
def _class_skills(cls):
    p = GAMEDATA / f"{str(cls or '').lower()}.json"
    if not p.exists():
        return {}
    return {re.sub(r"[^a-z0-9]", "", s["name"].lower()): s for s in json.loads(p.read_text(encoding="utf-8")).get("skills", [])}


def build_profile(d):
    """What the guide's skill bar can do, from game data: {known, core, spender, cooldown, ultimate,
    mobility, cc, minion, summon, main_core, cross_class, purpose}."""
    meta = d.get("meta") or {}
    sk = _class_skills(meta.get("class"))
    skills = d.get("skills") or {}
    names = [b.get("name") for b in skills.get("bar") or [] if b.get("name")]
    matched = [sk[k] for k in (re.sub(r"[^a-z0-9]", "", n.lower()) for n in names) if k in sk]
    p = {"known": len(matched) >= 3, "class": meta.get("class")}
    is_core = lambda s: s["category"] == "Core" or "Core" in (s.get("tags") or [])  # noqa: E731 (Sorcerer Masteries are Core)
    p["core"] = any(is_core(s) and not s.get("channelled") for s in matched)
    p["spender"] = any((s.get("cost") or 0) > 0 or s.get("channelled") for s in matched)
    p["cooldown"] = any((s.get("cooldown") or 0) > 0 for s in matched)
    p["ultimate"] = any(s["category"] == "Ultimate" for s in matched)
    p["mobility"] = any(s["category"] in {"Mobility", "Macabre"} or "Mobility" in s.get("tags", []) for s in matched)
    p["cc"] = any(CC_WORDS.search(s.get("text") or "") for s in matched)
    p["minion"] = any(MINION_TAGS & set(s.get("tags") or []) for s in matched)
    p["summon"] = any(SUMMON_TAGS & set(s.get("tags") or []) for s in matched)
    main = next((s for s in matched if is_core(s)), None)
    p["main_core"] = main["name"] if main and not main.get("channelled") else None
    p["cross_class"] = any(_other_class(n, meta.get("class")) for n in plan_runes(d))
    pur = str(meta.get("purpose") or "overall").lower()
    p["purpose"] = ("speedfarming" if "speed" in pur else "bossing" if "boss" in pur else
                    "pushing" if "push" in pur or "pit" in pur else "leveling" if "level" in pur else "overall")
    return p


def _meets(rune, prof, others):
    need = rune.get("needs")
    if not need:
        return True
    if need == "cross_class":
        return any(_other_class(n, prof.get("class")) for n in others)
    if not prof["known"]:
        return True  # cannot see the bar: do not rule a rune out on a guess
    return bool(prof.get(need))


def _other_class(name, cls):
    """True if this Invocation invokes a skill of a class other than the guide's (what Xol needs)."""
    inv = (get(name) or {}).get("invokes")
    return bool(inv) and inv.lower() != str(cls or "").lower()


def _short(text, n=90):
    t = str(text or "").rstrip(".")
    return (t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…").rstrip(".")


def _end(t):
    return t if t.endswith("…") else t + "."


def _why(alt, primary, partner, prof, n, pn):
    if alt["type"] == "Ritual":
        fam, pfam = alt.get("family"), primary.get("family")
        lead = (f"Same trigger style as {pn} ({FAMILY_LABEL.get(fam, fam)})" if fam == pfam else
                f"Triggers on {FAMILY_LABEL.get(fam, fam)} instead")
        fit = ""
        if alt.get("needs") == "core" and prof.get("main_core"):
            fit = f" Every {prof['main_core']} cast feeds it."
        elif alt.get("needs") == "ultimate":
            fit = " Fires on your Ultimate."
        econ = f"+{alt['offering']} Offering per trigger"
        if partner:
            econ += f" ({partner[1]} costs {partner[0]['offering']})"
        return f"{lead}: {_end(_short(alt['text']))} {econ}. {alt['rarity']}.{fit}"
    role, prole = alt.get("role"), primary.get("role")
    lead = (f"Same job as {pn} ({ROLE_LABEL.get(role, role)})" if role == prole else
            f"{ROLE_LABEL.get(role, role).capitalize()} instead of {ROLE_LABEL.get(prole, prole)}")
    cost = alt["offering"]
    rel = ("about the same cost" if 0.8 <= cost / max(primary["offering"], 1) <= 1.25 else
           "cheaper, fires more often" if cost < primary["offering"] else "costlier, fires less often")
    return f"{lead}: {_end(_short(alt['text']))} Costs {cost} Offering vs {primary['offering']} ({rel}). {alt['rarity']}."


def suggest(d, names, exclude=()):
    """Ranked alternatives for each rune of one runeword: {rune: [{name, why}, ...]}."""
    prof = build_profile(d)
    used = plan_runes(d) | set(names) | set(exclude)
    out = {}
    for pn in names:
        primary = get(pn)
        if not primary:
            continue
        others = [n for n in plan_runes(d) | set(names) if n != pn]
        partner = next(((get(n), n) for n in names if n != pn and get(n)), None)
        scored = []
        for n, r in table().items():
            if r["type"] != primary["type"] or n in used or not _meets(r, prof, others):
                continue
            if r["type"] == "Ritual":
                fam, pfam = r.get("family"), primary.get("family")
                s = 3.0 if fam == pfam else 1.5 if fam in RELATED_FAMILY.get(pfam, ()) else 0.0
                s += PURPOSE_FAMILY.get(prof["purpose"], {}).get(fam, 0.0)
                if r.get("needs") and r.get("needs") != "cross_class" and prof["known"]:
                    s += 1.0  # the bar was checked and feeds this condition
            else:
                role, prole = r.get("role"), primary.get("role")
                s = 3.0 if role == prole else 1.5 if role in RELATED_ROLE.get(prole, ()) else 0.0
                s += PURPOSE_ROLE.get(prof["purpose"], {}).get(role, 0.0)
                ratio = r["offering"] / max(primary["offering"], 1)
                s -= 2.5 if ratio > 4 else 1.5 if ratio > 2 else 0.5 if ratio > 1.25 else 0.0
                if r.get("needs") and prof["known"]:
                    s += 0.5
            s += RARITY_EASE.get(r["rarity"], 0.0)
            scored.append((-round(s, 3), n, r))
        scored.sort(key=lambda x: (x[0], x[1]))
        out[pn] = [{"name": n, "why": _why(r, primary, partner, prof, n, pn)} for _, n, r in scored[:MAX_ALTS]]
    return out


# ---------- fill + validate ----------

def fill(d, overwrite=False):
    """Add a systems.runes row for every socketed runeword that has none, and rank alternatives
    for every row without them (all rows with overwrite=True). Returns the number of rows changed."""
    sw = socket_words(d)
    if not sw and not (d.get("systems") or {}).get("runes"):
        return 0
    systems = d.setdefault("systems", {})
    rows = systems.setdefault("runes", [])
    have = {tuple(_ordered(word_names(r.get("name")))) for r in rows}
    n = 0
    for key, slots in sw:
        if key in have or pair_problem(list(key)):
            continue
        rt, inv = key
        rows.append({"name": f"{rt} + {inv}", "recipe": f"Ritual: {rt} / Invocation: {inv}",
                     "note": f"Socketed in the {' / '.join(slots)} (see the gear tab)."})
        have.add(key)
        n += 1
    for r in rows:
        names = [x for x in word_names(r.get("name")) if get(x)]
        if not names or (r.get("alternatives") and not overwrite):
            continue
        r["alternatives"] = suggest(d, names)
        n += 1
    return n


def problems(d):
    """(errors, warnings) for every rune the guide names and every alternative it lists."""
    errors, warnings = [], []
    rows = (d.get("systems") or {}).get("runes") or []
    have = set()
    for i, r in enumerate(rows):
        names = word_names(r.get("name"))
        where = f"systems.runes[{i}] '{r.get('name')}'"
        if not any(get(n) for n in names):
            # a free-text row (no real rune names) is not a runeword we can check
            if names and all(re.fullmatch(r"[A-Z][a-z]{1,4}", n) for n in names):
                errors.append(f"{where}: unknown rune(s) {', '.join(names)}")
            continue
        e = pair_problem(names)
        if e:
            errors.append(f"{where}: {e}")
            continue
        have.add(tuple(_ordered(names)))
        alts = r.get("alternatives")
        if alts is None:
            warnings.append(f"{where}: no alternatives (python tools/backfill_rune_alternatives.py --write fills them)")
            continue
        if not isinstance(alts, dict):
            errors.append(f"{where}: alternatives must map each rune to a ranked list")
            continue
        for rn, lst in alts.items():
            if rn not in names:
                errors.append(f"{where}: alternatives for '{rn}', which is not in this runeword")
                continue
            seen = set()
            for j, a in enumerate(lst or []):
                an = (a or {}).get("name") if isinstance(a, dict) else a
                ar, pr = get(an), get(rn)
                tag = f"{where}: alternative {j + 1} for {rn} '{an}'"
                if not ar:
                    errors.append(f"{tag} is not a real rune")
                elif ar["type"] != pr["type"]:
                    errors.append(f"{tag} is a {ar['type']} rune; {rn} is a {pr['type']}, so the runeword would break")
                elif an in names:
                    errors.append(f"{tag} is already in this runeword")
                elif an in seen:
                    errors.append(f"{tag} is listed twice")
                elif not isinstance(a, dict) or not str(a.get("why") or "").strip():
                    errors.append(f"{tag} needs a short 'why'")
                else:
                    partner = [n for n in names if n != rn]
                    e = pair_problem([an] + partner) if partner else None
                    if e:
                        errors.append(f"{tag}: {e}")
                seen.add(an)
            if len(lst or []) > MAX_ALTS:
                warnings.append(f"{where}: more than {MAX_ALTS} alternatives for {rn}; only the best few help")
    for key, slots in socket_words(d):
        e = pair_problem(list(key))
        if e:
            errors.append(f"gear socket ({', '.join(slots)}): {e}")
        elif key not in have:
            warnings.append(f"gear socket runeword {' + '.join(key)} has no systems.runes row "
                            "(tools/backfill_rune_alternatives.py --write adds it)")
    return errors, warnings


def annotate(payload):
    """For the template: fill missing alternatives on a copy, add tooltips for every rune named,
    and `_rune_alts` ({rune: [alt names]}) for the gear tab's socket boxes."""
    sysd = dict(payload.get("systems") or {})
    if not sysd.get("runes") and not socket_words(payload):
        return payload
    tmp = dict(payload)
    tmp["systems"] = sysd
    sysd["runes"] = [dict(r) for r in sysd.get("runes") or []]
    fill(tmp)
    payload["systems"] = tmp["systems"]
    tips = dict(payload.get("tooltips") or {})
    alts = {}
    for r in payload["systems"].get("runes") or []:
        names = word_names(r.get("name"))
        for rn, lst in (r.get("alternatives") or {}).items():
            alts[rn] = [a["name"] for a in lst if isinstance(a, dict)]
        for n in names + [a["name"] for lst in (r.get("alternatives") or {}).values() for a in lst if isinstance(a, dict)]:
            g = get(n)
            if g and n not in tips:
                tips[n] = {"kind": f"Rune · {g['type']} · {g['rarity']}",
                           "text": f"{g['text']} " + (f"Gains {g['offering']} Offering." if g["type"] == "Ritual"
                                                       else f"Costs {g['offering']} Offering.")}
    payload["tooltips"] = tips
    payload["_rune_alts"] = alts
    return payload


def all_alt_names(payload):
    return {a["name"] for r in (payload.get("systems") or {}).get("runes") or []
            for lst in (r.get("alternatives") or {}).values() for a in lst if isinstance(a, dict)}
