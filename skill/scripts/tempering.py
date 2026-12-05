"""Tempering and Masterworking per gear slot, checked against the in-game temper lists.

Ground truth is data/gamedata/tempering_ingame.json, transcribed from Syl's in-game screenshots
(Season 16): the WEAPONS list (complete, weapons only) and the Offensive list (weapons, gloves,
amulet, rings; slots assumed). A temper in a slot those lists cover must be one of their lines,
named as the game shows it ("Critical Strike Damage", "Lucky Hit: Chance to Make Enemies
Vulnerable"), with no manual name. Slots with no screenshot yet (armour, boots, off-hand, the
non-offensive amulet/ring/gloves tempers) still take a game-data "Manual: Affix" name from
tempering.json, with a warning; per-skill tempers derived from text templates ("Chance for
<skill> Projectiles to Cast Twice", "<skill> Size") are errors everywhere: they do not exist in game.

Every gear slot in every gear stage says which temper to put on it and which affix the
Masterwork Capstone should land on:

    {"slot": "Gloves", ..., "affixes": ["Critical Strike Chance", "Attack Speed", ...],
     "temper": "Cutthroat Finesse: Cutthroat Critical Strike Chance",
     "masterwork": "Critical Strike Chance"}

`temper` is "Manual: Affix" (the manual's in-game name, then the affix you pick from it). A list
of one is accepted, and so is the older "Category: Affix" form ("Defensive: Maximum Life"),
which is resolved to the manual that has that affix. `masterwork` is the affix the Capstone
should hit: one of the slot's `affixes` or its tempered affix.

Rules (Season 16, patch 3.3.0; data/gamedata/tempering.json from the game's Recipe files):
  * one tempered affix per item; Rares, Legendaries, Uniques and Mythics can all be tempered;
  * a manual only applies to the slots its description names (Weapon manuals: weapons only;
    Offensive: weapons, gloves, amulet, rings; Defensive: off-hand, helm, chest, pants, amulet;
    Utility: off-hand, helm, chest, gloves, pants, boots, amulet; Mobility: boots, amulet;
    Resource: amulet, rings), and only to the class it belongs to;
  * Masterworking raises Quality 0-25, then a Capstone adds +50% to one random affix (regular,
    tempered or Greater). The Capstone can be rerolled without losing Quality, so the guide
    names the affix to reroll it onto.
Talismans, charms and seals are not tempered or masterworked.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

GAMEDATA = Path(__file__).resolve().parents[2] / "data" / "gamedata"
if not GAMEDATA.exists():
    GAMEDATA = Path.cwd() / "data" / "gamedata"

CATEGORIES = ["Weapon", "Offensive", "Defensive", "Utility", "Mobility", "Resource"]
CATEGORY_ALIASES = {"weapons": "Weapon", "weapon": "Weapon", "offense": "Offensive", "offensive": "Offensive",
                    "defense": "Defensive", "defensive": "Defensive", "utility": "Utility", "mobility": "Mobility",
                    "resource": "Resource", "resources": "Resource"}

# What to do with masterworking at each stage when the stage does not say.
MASTERWORK_PLAN = {
    "starter": "Temper only. Gear at this stage is replaced soon, so save Obducite: masterwork nothing yet.",
    "legendary": "Temper only while leveling. Masterworking is an endgame sink; skip it until your Torment gear.",
    "transition": "Masterwork the weapon and any Unique you keep into endgame; leave the rest until it is final.",
    "mid": "Masterwork the weapon and keeper Uniques first (Quality 25), then reroll their Capstone onto the target affix. "
           "Leave pieces you will replace at low Quality.",
    "final": "Masterwork every piece to Quality 25, then reroll each Capstone (+50%) onto the target affix shown. "
             "Order: weapon, then the Uniques/Mythics, then jewellery, then armour.",
}
MASTERWORK_REQUIRED = {("endgame", "mid"), ("endgame", "final")}


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


@lru_cache(maxsize=1)
def table():
    p = GAMEDATA / "tempering.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"manuals": {}}


def manuals(cls):
    return table().get("manuals", {}).get(cls, [])


DUAL_WIELD = {"Rogue", "Barbarian"}  # their off-hand is a second weapon


def slot_type(label, cls=None):
    """Guide slot label -> the tempering slot it is ('Weapon', 'Ring', ...), or None (talisman, charm)."""
    n = (label or "").lower()
    if cls in DUAL_WIELD and re.search(r"off.?hand", n):
        return "Weapon"
    if re.search(r"talisman|charm|seal|gem|socket|rune", n):
        return None
    for pat, t in [(r"helm|head", "Helm"), (r"chest|body|torso|armou?r", "Chest"), (r"glove|gauntlet", "Gloves"),
                   (r"pant|leg", "Pants"), (r"boot|feet", "Boots"), (r"amulet|neck", "Amulet"), (r"ring", "Ring"),
                   (r"shield|focus|totem|off.?hand", "Offhand")]:
        if re.search(pat, n):
            return t
    return "Weapon"


def temper_list(s):
    t = s.get("temper")
    if t is None or t == "":
        return []
    return [x for x in (t if isinstance(t, list) else [t]) if str(x).strip()]


def _split(text, cls=None):
    text = re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(text)).strip()
    for m in sorted(manuals(cls), key=lambda m: -len(m["manual"])):
        if text.lower().startswith(m["manual"].lower() + ":"):
            return m["manual"], text[len(m["manual"]) + 1:].strip()
    m = re.match(r"^(.+?)\s*[:—–]\s+(.+)$", text) or re.match(r"^(.+?):(.+)$", text)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", text)


def _affix_match(want, affs):
    """The manual affix whose in-game line is exactly `want` (case, spacing and punctuation aside;
    a trailing "(...)" note is ignored). No partial matches: a near-miss name such as
    "Chance for Dance of Knives Projectiles to Cast Twice" is not a temper and must fail."""
    w = _norm(re.sub(r"\(.*?\)", "", want))
    for a in affs:
        if _norm(a["text"]) == w:
            return a
    return None


@lru_cache(maxsize=1)
def ingame():
    p = GAMEDATA / "tempering_ingame.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"lists": []}


def ingame_slots():
    """Slot types the screenshot-verified lists cover."""
    return {t for lst in ingame()["lists"] for t in lst["slots"]}


def _ingame_entries(name):
    """[(list, affix)] whose in-game name (or alias) is exactly `name`."""
    w = _norm(re.sub(r"\(.*?\)", "", name))
    out = []
    for lst in ingame()["lists"]:
        for a in lst["affixes"]:
            if w in {_norm(a["name"])} | {_norm(x) for x in a.get("aliases", [])}:
                out.append((lst, a))
    return out


def _ingame_resolve(cls, slot, text):
    text = re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(text)).strip()
    st = slot_type(slot, cls)
    hits, prefixed = _ingame_entries(text), False
    if not hits:  # "Worldly Finesse: Vulnerable Damage" / "Offensive: Damage": the affix is still an in-game line
        parts = re.split(r"\s*[:\u2014\u2013]\s+|:", text)
        for i in range(1, len(parts)):
            hits = _ingame_entries(": ".join(parts[i:]))
            if hits:
                prefixed = True
                break
    if not hits:
        return None
    fit = [h for h in hits if st in h[0]["slots"]]
    lst, a = (fit or hits)[0]
    return {"manual": "", "category": lst["label"], "affix": a["name"], "family": "", "range": a.get("range", ""),
            "slots": sorted({t for h in hits for t in h[0]["slots"]}), "legacy": False, "fits": bool(fit),
            "source": "ingame", "verified": True, "prefixed": prefixed, "class_hint": a.get("class_hint"),
            "slots_assumed": all(h[0].get("slots_assumed") for h in (fit or hits))}


def _suspect(m, a):
    """A game-data temper the screenshots rule out: a per-skill line built from a text template or an
    affix id, any weapon-only manual (the in-game WEAPONS list is complete), or an Offensive manual
    line (the Offensive list is known)."""
    return (a.get("source") in ("template", "derived") or m["slots"] == ["Weapon"]
            or m["category"] in ("Weapon", "Offensive"))


def resolve(cls, slot, text):
    """Guide temper text -> {manual, category, affix, slots, legacy, fits, verified, ...} or {'error': ...}.
    In-game (screenshot-verified) lines win; otherwise the game-data manuals, marked verified=False."""
    r = _ingame_resolve(cls, slot, text)
    if r:
        return r
    r = _gamedata_resolve(cls, slot, text)
    if "error" not in r:
        r["verified"] = False
    return r


def _gamedata_resolve(cls, slot, text):
    head, want = _split(text, cls)
    st = slot_type(slot, cls)
    ms = manuals(cls)
    if not ms:
        return {"error": f"no temper data for class {cls}"}
    if head and _norm(head) in {_norm(m["manual"]) for m in ms}:
        pool = [m for m in ms if _norm(m["manual"]) == _norm(head)]
    elif head and head.lower() in CATEGORY_ALIASES:
        pool = [m for m in ms if m["category"] == CATEGORY_ALIASES[head.lower()]]
    elif head:
        pool = [m for m in ms if _norm(head) in _norm(m["manual"])]
        if not pool:
            return {"error": f"'{head}' is not a {cls} temper manual"}
    else:
        pool = ms
    # Prefer manuals that fit the slot and are not legacy.
    ranked = sorted(pool, key=lambda m: (st not in m["slots"], m.get("legacy", False)))
    for m in ranked:
        a = _affix_match(want, m["affixes"])
        if a:
            return {"manual": m["manual"], "category": m["category"], "affix": a["text"], "family": a["family"],
                    "slots": m["slots"], "legacy": m.get("legacy", False), "fits": st in m["slots"],
                    "source": a.get("source", "game"),
                    "suspect": _suspect(m, a)}
    return {"error": f"'{text}' is not a {cls} temper (no manual has that affix)"}


def canonical(r):
    return r["affix"] if r.get("verified") or not r.get("manual") else f"{r['manual']}: {r['affix']}"


def verdict(cls, slot, text):
    """(errors, warnings, resolved-or-None) for one temper on one slot."""
    st = slot_type(slot, cls)
    r = resolve(cls, slot, text)
    if "error" in r:
        if st in ingame_slots():
            return [f"'{text}' is not on the in-game temper lists for {st} (see data/gamedata/tempering_ingame.json)"], [], None
        return [r["error"]], [], None
    if r.get("verified"):
        e, w = [], []
        if not r["fits"]:
            e.append(f"'{r['affix']}' ({r['category']}) cannot be applied to {st}; it fits {', '.join(r['slots'])}")
        if r["prefixed"]:
            w.append(f"'{text}': the game shows no manual names; write the in-game line '{r['affix']}'")
        if r.get("class_hint") and cls and r["class_hint"] != cls:
            w.append(f"'{r['affix']}' only helps a {r['class_hint']}")
        return e, w, r
    if r["suspect"] or st in {"Weapon"}:
        why = (" (per-skill tempers such as 'Chance for <skill> Projectiles to Cast Twice' do not exist in game)"
               if r.get("source") in ("template", "derived") or r["slots"] == ["Weapon"] else "")
        return [f"'{r['affix']}' ({r['manual']}) is not on the in-game WEAPONS or Offensive temper lists "
                f"(data/gamedata/tempering_ingame.json){why}"], [], None
    e, w = [], []
    if not r["fits"]:
        e.append(f"{r['manual']} ({r['category']}) cannot be applied to {st}; it fits {', '.join(r['slots'])}")
    elif r["legacy"]:
        w.append(f"{r['manual']} is a legacy manual; pick a current one")
    return e, w, r


def _mw_ok(s, r):
    mw = s.get("masterwork")
    if not mw:
        return True
    cands = [_norm(a) for a in (s.get("affixes") or [])] + ([_norm(r["affix"])] if r and "affix" in r else [])
    w = _norm(re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", mw))
    return any(w == c or (len(w) >= 5 and (w in c or c in w)) for c in cands)


def problems(d, stages):
    """(errors, warnings) for every resolved gear stage (stages: gear_stages.resolved(d))."""
    errors, warnings = [], []
    cls = (d.get("meta") or {}).get("class")
    if not manuals(cls):
        return errors, [f"tempering: no temper data for {cls}; run tools/gamedata_from_d4data.py --tempering-only"]
    kind = "leveling" if re.match(r"level", (d.get("meta") or {}).get("purpose", ""), re.I) else "endgame"
    unverified = {}
    for st in stages:
        key = st.get("key")
        for s in st.get("slots") or []:
            where = f"gear.stages[{key}] {s.get('slot')}"
            st_type = slot_type(s.get("slot"), cls)
            temps = temper_list(s)
            if st_type is None:
                if temps:
                    warnings.append(f"{where}: talismans, charms and seals cannot be tempered")
                continue
            if not temps:
                errors.append(f"{where}: no temper (give \"temper\": \"Manual: Affix\")")
            if len(temps) > 1:
                errors.append(f"{where}: {len(temps)} tempers, but an item holds one tempered affix")
            r = None
            for t in temps[:1]:
                e, w, r = verdict(cls, s.get("slot"), t)
                errors += [f"{where}: {x}" for x in e]
                warnings += [f"{where}: {x}" for x in w]
                if r is not None and not r.get("verified") and not e:
                    unverified.setdefault(f"{r['manual']}: {r['affix']}", []).append(st_type)
            if (kind, key) in MASTERWORK_REQUIRED and not s.get("masterwork"):
                errors.append(f"{where}: no masterwork target (the affix the Capstone should land on)")
            if not _mw_ok(s, r):
                warnings.append(f"{where}: masterwork '{s.get('masterwork')}' is not one of the slot's affixes or its temper")
    if unverified:
        warnings.append("tempering: not yet checked in game (no screenshot of these slots' lists): " + "; ".join(
            f"{k} ({', '.join(sorted(set(v)))})" for k, v in unverified.items()))
    return errors, warnings


def annotate(d, stages):
    """Add `_temper` (resolved manual/category/affix) to each slot and `masterwork_plan` to each stage."""
    cls = (d.get("meta") or {}).get("class")
    for st in stages:
        st.setdefault("masterwork_plan", MASTERWORK_PLAN.get(st.get("key"), ""))
        out = []
        for s in st.get("slots") or []:
            s = dict(s)
            temps = temper_list(s)
            if temps and slot_type(s.get("slot"), cls):
                r = resolve(cls, s.get("slot"), temps[0])
                s["_temper"] = ({"manual": r["manual"], "category": r["category"], "affix": r["affix"],
                                 "range": r.get("range", ""), "verified": bool(r.get("verified"))}
                                if "error" not in r else {"manual": "", "category": "", "affix": str(temps[0]),
                                                          "verified": False})
            out.append(s)
        st["slots"] = out
    return stages


def pick(cls, slot, wants):
    """Best temper for a slot from an ordered list of wanted affix names: 'Manual: Affix' or None."""
    st = slot_type(slot, cls)
    if not st:
        return None
    for w in wants:
        e, warn, r = verdict(cls, slot, w)
        if r is not None and not e and not r["legacy"] and not any("only helps" in x for x in warn):
            return canonical(r)
    return None


LIFE = "Worldly Endurance: Maximum Life"
MOVE = "Natural Motion: Movement Speed"
OFFENSE_FALLBACK = ["Vulnerable Damage", "Critical Strike Damage", "Damage"]
WEAPON_FALLBACK = ["Lucky Hit: Chance to Make Enemies Vulnerable", "Critical Strike Chance"]
_DEF_ONLY = re.compile(r"life|armor|resist|dexterity|strength|intelligence|willpower|movement|cooldown|ranks", re.I)


def masterwork_target(s, cls, temper_affix=None):
    """The affix the Capstone (+50%) should land on. Offensive slots: their top (Greater) affix.
    Armour/off-hand: a skill-rank affix if it has one, else Maximum Life. Boots: Movement Speed.
    The tempered affix counts too, so armour and boots can fall back to a Life / Movement temper."""
    affs = list(s.get("affixes") or [])
    ga = [a for a in s.get("greater_affixes") or [] if a in affs]
    st = slot_type(s.get("slot"), cls)
    if st in ("Helm", "Chest", "Pants", "Offhand"):
        for pat in (r"ranks", r"maximum life"):
            hit = [a for a in affs if re.search(pat, a, re.I)]
            if hit:
                return hit[0]
        if temper_affix and _DEF_ONLY.search(temper_affix):
            return temper_affix
    elif st == "Boots":
        hit = [a for a in affs if re.search(r"movement speed", a, re.I)]
        if hit:
            return hit[0]
        if temper_affix and "Movement" in temper_affix:
            return temper_affix
    return (ga or affs or [temper_affix])[0]


def engine_wants(cls, families):
    """Engine temper picks (affix families from data/gamedata/<class>.json `tempers`) -> temper names:
    the in-game line when the screenshots have it, else 'Manual: Affix' for slots not yet verified.
    Per-skill and other ruled-out lines are dropped."""
    fam = {}
    for m in manuals(cls):
        if m.get("legacy"):
            continue
        for x in m["affixes"]:
            if x["family"] in fam:
                continue
            if _ingame_entries(x["text"]):
                fam[x["family"]] = _ingame_entries(x["text"])[0][1]["name"]
            elif not _suspect(m, x):
                fam[x["family"]] = f"{m['manual']}: {x['text']}"
    return list(dict.fromkeys(fam[f] for f in families if f in fam))


ELEMENTS = ["Physical", "Fire", "Lightning", "Cold", "Poison", "Shadow", "Holy"]


def skill_wants(cls, main_name, tags=()):
    """In-game Offensive lines that fit the build's main skill: its tags ("Agility" -> Agility Damage,
    "Cutthroat", "Marksman", "Imbued", "Trap", "Grenade", "Shade") and its damage type ("Fire" ->
    Fire Damage). Returns (weapon wishes, offensive wishes); the game has no per-skill tempers, so
    both come from the Offensive list (which weapons take too)."""
    if not main_name:
        return [], []
    names = {_norm(a["name"]): a for lst in ingame()["lists"] if lst["key"] == "offensive" for a in lst["affixes"]}
    tag_lines, elem_lines = [], []
    for t in [x for x in tags if x]:
        t = "Imbued" if re.match(r"imbue", t, re.I) else t
        a = names.get(_norm(f"{t} Damage"))
        if a and t.title() in ELEMENTS:
            elem_lines.append(a["name"])
        elif a and a.get("class_hint") in (None, cls):
            tag_lines.append(a["name"])
    out = list(dict.fromkeys(tag_lines + elem_lines))  # skill-tag lines first, in tag order
    return out, out


def slot_wants(cls, slot, offensive=(), main=None):
    """Ordered temper wishes for a slot: main-skill tempers, then the build's picks, then safe defaults.
    `main` is the engine's main-skill dict ({name, tags, category}) or None."""
    st = slot_type(slot, cls)
    weapon_main, offense_main = skill_wants(cls, (main or {}).get("name"),
                                            list((main or {}).get("tags") or []) + [(main or {}).get("category") or "",
                                                                                  (main or {}).get("damage_type") or ""])
    if st in ("Helm", "Chest", "Pants"):
        return [LIFE]
    if st == "Boots":
        return [MOVE]
    if st == "Offhand":
        return ["Worldly Fortune: Lucky Hit Chance", LIFE]
    if st == "Weapon":
        return weapon_main + list(offensive) + WEAPON_FALLBACK + OFFENSE_FALLBACK
    if st == "Gloves":
        return offense_main + list(offensive) + OFFENSE_FALLBACK
    if st == "Ring":  # rings scale the multipliers: Vulnerable, then Critical Strike Damage
        return list(offensive) + OFFENSE_FALLBACK
    return [w for w in offense_main if "Damage" in w] + list(offensive) + OFFENSE_FALLBACK


def fill_slot(s, cls, wants, masterwork=True):
    """Set s['temper'] to the first wish that fits and s['masterwork'] to the Capstone target."""
    if not slot_type(s.get("slot"), cls):
        s.pop("temper", None)
        s.pop("masterwork", None)
        return s
    t = pick(cls, s.get("slot"), wants)
    if t:
        s["temper"] = t
    if masterwork:
        r = resolve(cls, s.get("slot"), t) if t else {}
        mw = masterwork_target(s, cls, r.get("affix"))
        if mw:
            s["masterwork"] = mw
    else:
        s.pop("masterwork", None)
    return s


def stats_rows(slots, cls):
    """stats.tempering rows (one per manual or in-game list + affix, slots merged) from filled slots."""
    rows = {}
    for s in slots:
        r = resolve(cls, s.get("slot"), temper_list(s)[0]) if temper_list(s) else None
        if not r or "error" in r:
            continue
        rows.setdefault((r["manual"] or r["category"], r["affix"]), []).append(s["slot"])
    return [{"slot": " / ".join(dict.fromkeys(v)), "manual": m, "affix": a} for (m, a), v in rows.items()]


def masterworking_text(slots):
    mws = [f"{s['slot']}: {s['masterwork']}" for s in slots if s.get("masterwork")]
    return ("Masterwork each piece to Quality 25, then reroll its Capstone (+50% to one affix) until it lands on "
            "the target: " + "; ".join(mws) + ".") if mws else ""
