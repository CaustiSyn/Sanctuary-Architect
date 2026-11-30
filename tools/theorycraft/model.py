"""Diablo IV damage, toughness and mobility model.

Damage of one hit of the main skill (the post-Season-4 formula the community uses):

    hit = skill coefficient
        x (1 + skill rank bonus)
        x (1 + main stat x 0.1%)
        x (1 + sum of additive "+%" damage)            # one bucket
        x product of every "[x]" multiplier            # each its own bucket
        x (1 + crit chance x (0.5 + crit damage bonus))  # expected crit
        x (1 + vulnerable uptime x (0.2 + vulnerable bonus))

DPS = hit x casts per second x enemies hit per cast (capped by the content's pack size).
Toughness (EHP) = life x (1 + max life bonus) / product of (1 - each damage reduction).

Conditional effects ("while Healthy", "against Elites", "for 4 seconds after ...") are
weighted by an uptime that depends on the content (data/theorycraft/assumptions.json), so
the same aspect scores differently for Speedfarming, Bossing and the Pit.

Each content score is a weighted geometric mean of damage, toughness and mobility; scores
are only meaningful as ratios (build A vs build B), which is how grades are assigned.
"""
import math
import re
from dataclasses import dataclass, field

from .gamedata import assumptions, norm

CONTENT = ("speedfarming", "bossing", "pushing")
ALIASES = {
    "Pyromancy": {"Fire"}, "Frost": {"Cold"}, "Shock": {"Lightning"},
    "Fire": {"Pyromancy"}, "Cold": {"Frost"}, "Lightning": {"Shock"},
}
GLOBAL = re.compile(r"\byou deal\b|\byour damage\b|increases? (?:all )?(?:your )?damage|all damage|"
                    r"\byour (?:other )?skills\b|\byou gain\b|grants? you|\byou take\b|damage reduction", re.I)


def skill_tags(skill):
    t = set(skill.get("tags") or [])
    for k in ("category", "damage_type"):
        if skill.get(k):
            t.add(skill[k])
    for x in list(t):
        t |= ALIASES.get(x, set())
    if skill.get("damage_type") and skill["damage_type"] != "Physical":
        t |= {"Non-Physical", "Elemental"} if skill["damage_type"] in ("Fire", "Cold", "Lightning") else {"Non-Physical"}
    return t


@dataclass
class Build:
    cls: str
    main: dict
    bar: list = field(default_factory=list)          # skill dicts, main first
    mods: list = field(default_factory=list)         # chosen mods of the main skill
    aspects: list = field(default_factory=list)
    uniques: list = field(default_factory=list)
    tempers: list = field(default_factory=list)
    boards: list = field(default_factory=list)       # legendary paragon nodes
    glyphs: list = field(default_factory=list)
    stage: str = "endgame"
    level: int = 60

    def bar_names(self):
        return {s["name"] for s in self.bar}

    def copy(self, **kw):
        d = dict(cls=self.cls, main=self.main, bar=list(self.bar), mods=list(self.mods), aspects=list(self.aspects),
                 uniques=list(self.uniques), tempers=list(self.tempers), boards=list(self.boards),
                 glyphs=list(self.glyphs), stage=self.stage, level=self.level)
        d.update(kw)
        return Build(**d)

    def summary(self):
        return {
            "class": self.cls, "main_skill": self.main["name"], "bar": [s["name"] for s in self.bar],
            "mods": [m["name"] for m in self.mods], "aspects": [a["name"] for a in self.aspects],
            "uniques": [u["name"] for u in self.uniques], "tempers": [t["label"] for t in self.tempers],
            "paragon_boards": [b["board"] for b in self.boards], "glyphs": [g["name"] for g in self.glyphs],
            "stage": self.stage, "level": self.level,
        }


def effect_applies(e, build, tags=None):
    """(applies, missing_skills). A skill-scoped effect applies to the main skill, or globally
    when its text buffs 'you'/'your damage' and the named skill is on the bar."""
    main = build.main
    tags = tags if tags is not None else skill_tags(main)
    need = set()
    if e.get("skills"):
        if main["name"] not in e["skills"]:
            if not GLOBAL.search(e.get("text", "")):
                return False, set()
            missing = set(e["skills"]) - build.bar_names()
            if missing:
                return False, missing
        need = set()
    if e.get("tags"):
        if main["name"] in (e.get("skills") or []):
            pass
        elif not (set(e["tags"]) & tags):
            return False, set()
    return True, need


def uptime(e, profile, main=None):
    conds = e.get("conditions") or []
    if "channelling" in conds and main is not None:
        if not main.get("channelled"):
            return 0.0
        conds = [c for c in conds if c != "channelling"]
        if not conds:
            return 1.0
    if not e.get("conditional"):
        return 1.0
    ups = profile["uptime"]
    if not conds:
        return ups.get("_default", 0.6)
    return min(ups.get(c, ups.get("_default", 0.6)) for c in conds)


def effect_value(e, A):
    v = e.get("value")
    if v is not None:
        return v * (A["unknown_values"].get("up_to_factor", 0.6) if e.get("up_to") else 1.0)
    u = A["unknown_values"]
    if e["kind"] == "damage":
        return u["damage_mult"] if e.get("mult") else u["damage_add"]
    return u.get(e["kind"], u["other"])


def aoe_targets(build, A):
    text = " ".join([build.main.get("text", "")] + [m.get("text", "") for m in build.mods] + build.main.get("tags", []))
    best = A["aoe"]["default"]
    for r in A["aoe"]["rules"]:
        if re.search(r["match"], text, re.I):
            best = max(best, r["targets"])
    if build.main.get("channelled"):
        best *= A["aoe"]["channelled_bonus"]
    return best


_AOE = {}


def _aoe_cached(build, A):
    key = (build.main["name"], tuple(m.get("name") for m in build.mods))
    if key not in _AOE:
        _AOE[key] = aoe_targets(build, A)
    return _AOE[key]


def temper_applies(t, main):
    scope = t.get("scope")
    if not scope or t.get("generic"):
        return True
    tags = {norm(x) for x in skill_tags(main)}
    s = norm(scope)
    return s == norm(main["name"]) or s in tags or (s == "burn" and "fire" in tags)


def temper_effects(build, A):
    out = []
    for t in build.tempers:
        if not temper_applies(t, build.main):
            continue
        kind = t["kind"]
        val = A["temper"].get(kind, A["temper"]["other"])
        if kind == "double_damage":
            out.append({"kind": "damage", "value": val, "mult": True, "conditional": False, "text": t["label"]})
        elif kind == "defense":
            out.append({"kind": "max_life", "value": val, "mult": False, "conditional": False, "text": t["label"]})
        elif kind == "projectiles":
            out.append({"kind": "size", "value": val, "mult": False, "conditional": False, "text": t["label"]})
        else:
            out.append({"kind": kind, "value": val, "mult": False, "conditional": False, "text": t["label"]})
    return out


def _amulet_score(a):
    return sum((e.get("value") or 0) * (2 if e.get("mult") else 1) for e in a.get("effects", [])
               if e.get("kind") in ("damage", "crit_damage", "damage_reduction"))


def collect_effects(build, A):
    """(effect, weight) pairs for everything the build carries. The strongest aspect goes on
    the Amulet and gets the amulet bonus when no unique takes that slot."""
    out = []
    for m in build.mods:
        out += [(e, 1.0) for e in m.get("effects", [])]
    amulet_free = not any(u.get("slot") == "Amulet" for u in build.uniques)
    amulet = max(build.aspects, key=_amulet_score) if (amulet_free and build.aspects) else None
    for a in build.aspects:
        w = 1.0 + (A["gear"]["amulet_aspect_bonus"] if a is amulet else 0.0)
        out += [(e, w) for e in a.get("effects", [])]
    for u in build.uniques:
        out += [(e, 1.0) for e in u.get("effects", [])]
    for b in build.boards:
        out += [(e, 1.0) for e in b.get("effects", [])]
    for g in build.glyphs:
        out += [(e, 1.0) for e in g.get("effects", [])]
    out += [(e, 1.0) for e in temper_effects(build, A)]
    return out


def prepare(build, A):
    """Effects that apply to this build, with their value resolved. Shared by every content."""
    tags = skill_tags(build.main)
    out = []
    for e, w in collect_effects(build, A):
        ok, _ = effect_applies(e, build, tags)
        if ok:
            out.append((e, effect_value(e, A) * w))
    return out


def evaluate(build, content="pushing", A=None, detail=False, prepared=None):
    A = A or assumptions()
    prepared = prepared if prepared is not None else prepare(build, A)
    ch = A["character"]["endgame" if build.stage == "endgame" else "leveling"]
    profile = A["content"][content]
    add = ch["additive_damage"]
    mult = 1.0
    cc, cd = ch["crit_chance"], ch["crit_damage_bonus"]
    vuln_add = ch["vulnerable_damage_bonus"]
    aspd, cdr = ch["attack_speed"], ch["cooldown_reduction"]
    sustain = 0.0
    life_mult, dr_mult, ehp_mult = 1.0, 1.0, 1.0
    ms = ch["movement_speed"]
    size = 0.0
    lucky = 0.0
    parts = []
    for e, v in prepared:
        u = uptime(e, profile, build.main)
        k = e["kind"]
        if k == "damage" or k == "damage_scale":
            if k == "damage_scale":
                v *= 0.5  # extra hits for a fraction of normal damage
            if e.get("mult") or k == "damage_scale":
                f = 1 + max(v, -0.95) * u
                mult *= f
                parts.append((e.get("text", "")[:60], "mult", round(f, 3)))
            else:
                add += v * u
        elif k == "crit_damage":
            cd += v * u * (1.0 if not e.get("mult") else 1 + cd)
        elif k == "crit_chance":
            cc += v * u
        elif k == "vulnerable_damage":
            vuln_add += v * u
        elif k == "attack_speed":
            aspd += v * u
        elif k == "cooldown":
            cdr = 1 - (1 - cdr) * (1 - min(v * u, 0.9))
        elif k in ("resource_cost", "resource_gen"):
            sustain += v * u
        elif k == "lucky_hit":
            lucky += v * u
        elif k == "max_life":
            life_mult += v * u
        elif k == "damage_reduction":
            dr_mult *= (1 - min(v * u, 0.9))
        elif k in ("armor", "resistance"):
            ehp_mult *= 1 + 0.15 * v * u
        elif k == "barrier":
            ehp_mult *= 1 + 0.25 * v * u
        elif k == "damage_taken":
            ehp_mult /= 1 + max(v, 0) * u
        elif k == "movement_speed":
            ms += v * u
        elif k == "size":
            size += v * u
    cc = min(cc, 1.0)
    coeff = build.main.get("coeff") or 0.0
    rank = 1 + ch["skill_rank_bonus"]
    stat = 1 + ch["main_stat"] * ch["main_stat_damage_per_point"]
    crit = 1 + cc * (ch["base_crit_multiplier"] + cd)
    vul_up = profile["uptime"]["vulnerable"]
    vul = 1 + vul_up * (ch["vulnerable_base"] + vuln_add)
    if re.search(r"per second|continuously|every second", build.main.get("text", ""), re.I):
        coeff *= A["aoe"].get("tick_seconds", 3.0)  # tooltip shows damage per second; a cast lasts a few seconds
    hit = coeff * rank * stat * (1 + add) * mult * crit * vul * (1 + 0.2 * min(lucky, 1.0))
    cps = ch["base_casts_per_second"] * (1 + aspd)
    cd_time = build.main.get("cooldown") or 0
    if cd_time and not build.main.get("charges"):
        cps = min(cps, 1.0 / (cd_time * (1 - min(cdr, 0.85))))
    if (build.main.get("cost") or 0) > 0 and not build.main.get("basic"):
        cps *= min(1.0, 0.7 + 0.5 * sustain)  # spenders pause to generate; resource effects close the gap
    targets = min(profile["targets"], _aoe_cached(build, A) * (1 + 0.5 * min(size, 1.0)))
    dps = hit * cps * max(targets, 1.0)
    life = ch["life"] * life_mult
    ehp = life / ((1 - ch["base_damage_reduction"]) * dr_mult) * ehp_mult
    has_mob = any("Mobility" in (s.get("tags") or []) for s in build.bar)
    mobility = (1 + ms) * (1.25 if has_mob else 1.0)
    W = profile["weights"]
    score = math.exp(W["damage"] * math.log(max(dps, 1e-9)) + W["survival"] * math.log(max(ehp, 1e-9))
                     + W["mobility"] * math.log(max(mobility, 1e-9)))
    out = {"score": score, "dps": dps, "hit": hit, "casts_per_second": cps, "targets": targets, "ehp": ehp,
           "mobility": mobility}
    if detail:
        out["buckets"] = {"additive": round(add, 3), "multipliers": round(mult, 3), "crit_chance": round(cc, 3),
                          "crit_damage_bonus": round(cd, 3), "vulnerable_bonus": round(vuln_add, 3),
                          "attack_speed": round(aspd, 3), "cooldown_reduction": round(cdr, 3)}
        out["top_multipliers"] = sorted(parts, key=lambda p: -p[2])[:8]
    return out


def evaluate_all(build, A=None, detail=False):
    A = A or assumptions()
    prepared = prepare(build, A)
    res = {c: evaluate(build, c, A, detail, prepared) for c in CONTENT}
    w = A["overall_weights"]
    overall = math.exp(sum(w[c] * math.log(max(res[c]["score"], 1e-9)) for c in CONTENT))
    res["overall"] = {"score": overall}
    return res


def grade(ratio, A=None):
    A = A or assumptions()
    for g in ("S+", "S", "A+", "A", "B+", "B", "C", "D"):
        if ratio >= A["grades"][g]:
            return g
    return "D"
