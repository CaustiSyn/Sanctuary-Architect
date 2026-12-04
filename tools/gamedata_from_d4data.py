#!/usr/bin/env python3
"""Build data/gamedata/<class>.json (skills, aspects, uniques, tempers, glyphs) from d4data.

d4data (https://github.com/DiabloTools/d4data) is the community's parse of the Diablo IV
game files. The game data belongs to Blizzard Entertainment; this script only reads it and
writes the numbers and tooltips the theorycraft engine needs, in our own format. The output
is credited and excluded from the Sanctuary Architect licence (see data/gamedata/README.md).

Usage:
    python tools/gamedata_from_d4data.py /path/to/d4data [--out data/gamedata] [--season 16]

Sparse checkout it needs (see data/gamedata/README.md for the exact command):
    json/base/meta/{SkillKit,Affix,Item,ItemType,ParagonGlyph,ParagonGlyphAffix,ParagonThreshold}
    json/base/meta/Power/{<Class>_*,ParagonGlyph_*}
    json/enUS_Text/meta/StringList/{Power_*,Affix_*,Item_*,ParagonGlyph*}
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from theorycraft.formula import Evaluator  # noqa: E402
from theorycraft.text import parse_effects, render  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
# our class name -> (SkillKit file, Power prefix, affix code)
CLASSES = {
    "Barbarian": ("Barbarian", "Barbarian_", "barb"),
    "Druid": ("Druid", "Druid_", "druid"),
    "Necromancer": ("Necromancer", "Necromancer_", "necro"),
    "Paladin": ("Paladin_NEW", "Paladin_", "paladin"),
    "Rogue": ("Rogue", "Rogue_", "rogue"),
    "Sorcerer": ("Sorcerer", "Sorcerer_", "sorc"),
    "Spiritborn": ("Spiritborn", "Spiritborn_", "spiritborn"),
    "Warlock": ("Warlock", "Warlock_", "warlock"),
}
# Order of fUsableByClass in Item / ItemType definitions (the game's eClass enum).
USABLE_ORDER = ["Sorcerer", "Druid", "Barbarian", "Rogue", "Necromancer", "Spiritborn", "Paladin", "Warlock"]
DAMAGE_TYPES = {0: "Physical", 1: "Fire", 2: "Lightning", 3: "Cold", 4: "Poison", 5: "Shadow", 6: "Holy"}
SLOTS = {
    "Helm": "Helm", "ChestArmor": "Chest", "Gloves": "Gloves", "Legs": "Pants", "Boots": "Boots",
    "Amulet": "Amulet", "Ring": "Ring", "Shield": "Offhand", "Focus": "Offhand",
    "FocusBookOffHand": "Offhand", "OffHandTotem": "Offhand",
}
TWO_HANDED = re.compile(r"2H|Staff|Bow|Polearm|Glaive|Quarterstaff|Crossbow")
ASPECT_TYPES = {"Offensive": "Offensive", "Defensive": "Defensive", "Utility": "Utility",
                "Resource": "Resource", "Movement": "Mobility"}
# Affix arAllowedItemLabels -> the gear slot an aspect may be imprinted on (labels come from the
# ItemType files' arItemLabels: 0 = any weapon incl. Focus/Totem/off-hand Dagger, 15 = Shield, ...).
ASPECT_SLOT_LABELS = {0: "Weapon", 15: "Shield", 16: "Helm", 17: "Chest", 28: "Gloves", 30: "Pants",
                      29: "Boots", 19: "Ring", 26: "Amulet"}
CAT_TAGS = {  # tPrimaryTag -> category
    "Basic": "Basic", "Core": "Core", "Ultimate": "Ultimate", "Defensive": "Defensive",
    "Mastery": "Mastery", "Conjuration": "Conjuration", "Agility": "Agility", "Subterfuge": "Subterfuge",
    "Imbuement": "Imbuement", "Shout": "Shout", "Brawling": "Brawling", "WeaponMastery": "Weapon Mastery",
    "Companion": "Companion", "Wrath": "Wrath", "Shapeshifting": "Shapeshifting", "Macabre": "Macabre",
    "Curse": "Curse", "Corpse": "Corpse & Macabre", "Summoning": "Summoning", "Potency": "Potency",
    "Focus": "Focus", "Valor": "Valor", "Justice": "Justice", "Aura": "Aura",
}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class D4:
    def __init__(self, root):
        self.root = Path(root)
        self.meta = self.root / "json" / "base" / "meta"
        self.stl_dir = self.root / "json" / "enUS_Text" / "meta" / "StringList"
        bv = self.root / "buildVersion.txt"
        self.build = bv.read_text().strip().split()[0] if bv.exists() else ""

    def stl(self, name):
        p = self.stl_dir / f"{name}.stl.json"
        if not p.exists():
            return {}
        return {s["szLabel"]: s["szText"] for s in load(p)["arStrings"]}

    def json(self, group, name, ext):
        p = self.meta / group / f"{name}.{ext}.json"
        return load(p) if p.exists() else None


# Damage sources that only some builds have: an effect scoped to one of these applies only
# when the main skill carries it (a tag or its name).
SUBSYSTEMS = {"Thorns", "Ice Spikes", "Ice Spike", "Crackling Energy", "Minions", "Minion", "Golem", "Skeleton",
              "Skeletal", "Companion", "Companions", "Werewolf", "Werebear", "Trap", "Traps", "Grenade", "Grenades",
              "Familiar", "Hydra", "Enchantment", "Enchantments", "Hellfire", "Dust Devil", "Dust Devils", "Earthquake",
              "Earthquakes", "Shadow Clone", "Fallen", "Lunatic", "Bleeding", "Poisoning", "Burning", "Lucky Hit",
              "Spirit Hall", "Seeker", "Arbiter", "Aura", "Auras", "Zealot", "Juggernaut"}


def tag_label(t):
    t = re.sub(r"^(?:Skill_)?(?:Primary_)?", "", t)
    return t.replace("_", " ").strip()


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------
def power_formulas(pw):
    return {f"SF_{i}": f["tFormula"]["value"] for i, f in enumerate(pw.get("ptScriptFormulas") or [])}


def skill_entry(d4, power_name, level_req, skill_names, tag_vocab):
    pw = d4.json("Power", power_name, "pow")
    if not pw:
        return None
    s = d4.stl("Power_" + power_name)
    name = s.get("name")
    if not name:
        return None
    sf = power_formulas(pw)
    ev = Evaluator(sf)
    tags = [tag_label(t["gbidSkillTag"]["name"]) for t in pw.get("arSkillTags") or []
            if not t.get("bSearchOnly") and t["gbidSkillTag"]["name"].startswith("Skill_")]
    prim = ((pw.get("tPrimaryTag") or {}).get("gbidSkillTag") or {}).get("name") or ""
    category = None
    for key, cat in CAT_TAGS.items():
        if key.lower() in prim.lower():
            category = cat
            break
    coeff = None
    for p in pw.get("arPayloads") or []:
        hp = ((p.get("tDamage") or {}).get("tHitpointScalar") or {}).get("value")
        v = ev.evaluate(hp)
        if v:
            coeff = round(v, 4)
            break
    cd = ev.evaluate((pw.get("tCooldownTime") or {}).get("value"), 0.0)
    cost = None
    for rc in pw.get("arResourceCosts") or []:
        cost = ev.evaluate((rc.get("tInitialCost") or {}).get("value"))
        break
    charges = ev.evaluate((pw.get("tMaxCharges") or {}).get("value"), 0.0)
    desc_t = s.get("desc", "")
    desc, _ = render(re.sub(r"^.*?(?:\{/if\}|\n)(?=[A-Z])", "", desc_t, count=1, flags=re.S), ev)
    mods = []
    for m in pw.get("arMods") or []:
        mid = m.get("dwModId")
        mt = s.get(f"Mod{mid}_Description")
        if not mt:
            continue
        txt, vals = render(mt, ev, with_values=True)
        mods.append({"id": mid, "_slot": MOD_SLOTS.get(m.get("dwModMask")),
                     "name": s.get(f"Mod{mid}_Name", f"Mod {mid}"), "text": txt,
                     "effects": parse_effects(txt, vals, skill_names, tag_vocab)})
    dmg = DAMAGE_TYPES.get(pw.get("eDamageType"))
    return {
        "id": power_name,
        "name": name,
        "level_req": level_req,
        "category": category or (tags[0] if tags else None),
        "tags": tags,
        "damage_type": dmg,
        "coeff": coeff,
        "cooldown": round(cd, 3) if cd else 0,
        "cost": round(cost, 2) if cost else 0,
        "charges": int(charges) if charges else 0,
        "channelled": bool(pw.get("bChannelled")),
        "basic": bool(pw.get("bIsBasicAttack")) or category == "Basic",
        "text": desc,
        "mods": mods,
    }


def skills_for(d4, cls):
    kit, prefix, _ = CLASSES[cls]
    sk = d4.json("SkillKit", kit, "skl")
    if not sk:
        return [], []
    entries = [(e["snoPower"]["name"], e.get("nLevelReq", 1)) for e in sk["arActiveSkillEntries"]]
    tree = tree_levels(sk)
    names = [d4.stl("Power_" + n).get("name") for n, _ in entries]
    names = [n for n in names if n]
    # tag vocabulary: every Skill_* tag the class's powers carry
    vocab = set()
    for n, _ in entries:
        pw = d4.json("Power", n, "pow") or {}
        for t in pw.get("arSkillTags") or []:
            if t["gbidSkillTag"]["name"].startswith("Skill_"):
                vocab.add(tag_label(t["gbidSkillTag"]["name"]))
    vocab |= SUBSYSTEMS | set(CAT_TAGS.values())
    vocab |= {"Core", "Basic", "Ultimate", "Mastery", "Defensive", "Fire", "Cold", "Lightning",
              "Poison", "Shadow", "Physical", "Holy", "Frost", "Shock", "Pyromancy", "Burning",
              "Bleeding", "Damage Over Time", "Non-Physical", "Elemental"}
    vocab = sorted(vocab, key=lambda v: (-len(v), v))
    out = []
    for n, lvl in entries:
        e = skill_entry(d4, n, lvl, names, vocab)
        if not e:
            continue
        key = _norm(n.split("_", 1)[1] if "_" in n else n)
        node = tree.get(key, {})
        e["unlock_level"] = node.get("unlock", {}).get("level", lvl)
        e["exclusive_group"] = node.get("unlock", {}).get("group", -1)
        for m in e["mods"]:
            slot = m.pop("_slot", None)
            m["slot"], m["group"] = slot, MOD_GROUP.get(slot, "other")
            m["level"] = node.get("mods", {}).get(slot, {}).get("level", e["unlock_level"])
        out.append(e)
    return out, vocab


def _norm(s):
    s = re.sub(r"[^a-z]", "", s.lower())
    return s[:-1] if s.endswith("s") else s


MOD_SLOTS = {1: "A", 2: "B", 4: "C", 8: "1", 16: "2", 32: "3", 64: "4"}
MOD_GROUP = {"A": "variant", "B": "variant", "C": "variant", "1": "upgrade_1_2", "2": "upgrade_1_2",
             "3": "upgrade_3_4", "4": "upgrade_3_4"}


def tree_levels(sk):
    """Skill-tree unlock and modifier levels keyed by normalised skill name."""
    out = {}
    for n in sk.get("arNodes") or []:
        r = (n.get("gbidReward") or {}).get("name") or ""
        m = re.match(r"^[A-Za-z]+_Unlock_(\w+)$", r)
        if m:
            out.setdefault(_norm(m.group(1)), {})["unlock"] = {"level": n.get("dwNodeRequiredPlayerLevel", 1),
                                                               "group": n.get("nExclusiveGroupId", -1)}
            continue
        m = re.match(r"^[A-Za-z]+_Mod_(\w+?)_Upgrade(\w)$", r)
        if m:
            out.setdefault(_norm(m.group(1)), {}).setdefault("mods", {})[m.group(2)] = {
                "slot": m.group(2), "group": MOD_GROUP.get(m.group(2), "other"),
                "level": n.get("dwNodeRequiredPlayerLevel", 1)}
    return out


# ---------------------------------------------------------------------------
# Aspects, uniques, tempers
# ---------------------------------------------------------------------------
def affix_values(aff, rank, roll="max"):
    names = {}
    for a in aff.get("ptItemAffixAttributes") or []:
        t = a["tAttribute"]
        names[t["__eAttribute_name__"]] = (t.get("szAttributeFormula") or {}).get("value") or "0"
    for i, v in enumerate(aff.get("arStaticValues") or []):
        names[f'Affix."Static Value {i}"'] = v
        names[f"Affix.Static_Value_{i}"] = v
    return Evaluator(names, legendary_rank=rank, roll=roll)


def aspect_name(raw):
    raw = raw.strip()
    if raw.lower().startswith("of ") or raw.lower().startswith("of "):
        return "Aspect " + raw
    return raw + " Aspect"


def aspect_slots(aff):
    """Gear slots an aspect can be imprinted on, from its arAllowedItemLabels (game order kept)."""
    order = list(ASPECT_SLOT_LABELS.values())
    got = {ASPECT_SLOT_LABELS[l] for l in aff.get("arAllowedItemLabels") or [] if l in ASPECT_SLOT_LABELS}
    return [s for s in order if s in got]


def patch_aspect_slots(d4, out):
    """Add/refresh `slots` on every aspect of the existing <class>.json files (needs only Affix/*legendary*)."""
    for p in sorted(out.glob("*.json")):
        doc = load(p)
        if "aspects" not in doc:
            continue
        n = 0
        for a in doc["aspects"]:
            f = d4.meta / "Affix" / f"{a['id']}.aff.json"
            if f.exists():
                a["slots"] = aspect_slots(load(f))
                n += 1
            # keep key order readable: slots right after max_rank
        doc["aspects"] = [{**{k: v for k, v in a.items() if k != "slots" and k in ("id", "name", "type", "max_rank")},
                           **({"slots": a["slots"]} if "slots" in a else {}),
                           **{k: v for k, v in a.items() if k not in ("id", "name", "type", "max_rank", "slots")}}
                          for a in doc["aspects"]]
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"OK   : {p} (slots on {n}/{len(doc['aspects'])} aspects)")


def aspects_for(d4, code, skill_names, vocab, codex_names):
    out, seen = [], {}
    for f in sorted((d4.meta / "Affix").glob("*.aff.json")):
        stem = f.name[:-len(".aff.json")]
        m = re.match(r"(?i)^legendary_([a-z]+)_\w+$", stem)
        if not m or m.group(1).lower() != code or re.search(r"(?i)test|template", stem):
            continue
        s = d4.stl("Affix_" + stem)
        if not s.get("Name") or "(PH)" in s.get("Name", "") or not s.get("Desc"):
            continue
        aff = load(f)
        tags = [t["name"] for t in aff.get("arAffixSkillTags") or [] if t]
        types = [ASPECT_TYPES[t.split("_")[-1]] for t in tags if t.startswith("FILTER_Legendary_") and t.split("_")[-1] in ASPECT_TYPES]
        if not types:
            continue
        rank = max(aff.get("arMaxLegendaryRanks") or [16])
        slots = aspect_slots(aff)
        ev = affix_values(aff, rank)
        txt, vals = render(s["Desc"], ev, with_values=True)
        name = aspect_name(s["Name"])
        key = re.sub(r"\b(aspect|of|the)\b|[^a-z ]", "", name.lower()).split()
        key = " ".join(key)
        entry = {
            "id": stem, "name": name, "type": types[0], "max_rank": rank, "slots": slots,
            "in_codex": key in codex_names,
            "tags": [t for t in tags if not t.startswith("FILTER_Legendary_")],
            "text": txt, "effects": parse_effects(txt, vals, skill_names, vocab),
        }
        # Older and newer copies of one aspect share a name; keep the codex-listed / newest one.
        if name in seen:
            prev = out[seen[name]]
            if stem.lower().endswith("_x2") or (entry["in_codex"] and not prev["in_codex"]):
                out[seen[name]] = entry
            continue
        seen[name] = len(out)
        out.append(entry)
    return out


def usable_by(d4, item, itype):
    """Classes that can equip an item: the item's own fUsableByClass, else its ItemType's."""
    flags = item.get("fUsableByClass")
    if not flags or not any(flags):
        flags = (d4.json("ItemType", itype, "itt") or {}).get("fUsableByClass") or []
    if not flags or not any(flags):
        return list(USABLE_ORDER)
    return [c for c, f in zip(USABLE_ORDER, flags) if f]


def weapon_types(d4):
    """Equippable weapon/offhand ItemTypes -> classes that can use them (for guide validation)."""
    out = {}
    for f in sorted((d4.meta / "ItemType").glob("*.itt.json")):
        d = load(f)
        flags = d.get("fUsableByClass") or []
        if not d.get("eWeaponClass") or not any(flags) or all(flags):
            continue
        name = f.name[:-len(".itt.json")]
        if name.startswith(("Amazon_", "Mace2HDruid")):
            continue  # unused / internal types
        out[name] = [c for c, fl in zip(USABLE_ORDER, flags) if fl]
    return out


def uniques_for(d4, code, skill_names, vocab):
    """Uniques for one class code ('sorc', ..., or 'generic')."""
    out, seen = [], {}
    charms = set()
    for f in (d4.meta / "Item").glob("Talisman_Charm_Unique_*.itm.json"):
        charms.add(f.name[len("Talisman_Charm_Unique_"):-len(".itm.json")])
    for f in sorted((d4.meta / "Item").glob("*_Unique_*.itm.json")):
        stem = f.name[:-len(".itm.json")]
        if re.match(r"^(S\d\d_|Talisman_|TEMPLATE|Test)", stem) or "NoPowers" in stem:
            continue
        m = re.match(r"^\w+?_Unique_([A-Za-z]+)_", stem)
        if not m or m.group(1).lower() != code:
            continue
        it = load(f)
        itype = it["snoItemType"]["name"]
        if itype in ("Charm", "Fish", "CollectiblePower", "Quest", "ReputationCache", "Junk", "Cache_Generic",
                     "QuestGlyph", "HoradricSeal"):
            continue
        name = (d4.stl("Item_" + stem).get("Name") or "").replace("\u00a0", " ").strip()
        affs = [a["name"] for a in it.get("arForcedAffixes") or []]
        power = next((a for a in affs if a == stem), affs[0] if affs else None)
        if not name or not power:
            continue
        aff = d4.json("Affix", power, "aff")
        desc = d4.stl("Affix_" + power).get("Desc")
        if not aff or not desc:
            continue
        ev = affix_values(aff, 16)
        txt, vals = render(desc, ev, with_values=True)
        slot = SLOTS.get(itype) or ("Weapon (2H)" if TWO_HANDED.search(itype) else "Weapon")
        entry = {
            "id": stem, "name": name, "slot": slot, "item_type": itype,
            "classes": usable_by(d4, it, itype),
            "mythic": it.get("eMagicType") == 4, "charm": stem in charms,
            "tags": [t["name"] for t in aff.get("arAffixSkillTags") or [] if t],
            "text": txt, "effects": parse_effects(txt, vals, skill_names, vocab),
        }
        if name in seen:
            if stem.endswith("_x2"):
                out[seen[name]] = entry
            continue
        seen[name] = len(out)
        out.append(entry)
    return out


TEMPER_KIND = [
    (r"Crit_Damage", "crit_damage"), (r"Crit_Percent", "crit_chance"), (r"Attack_Speed", "attack_speed"),
    (r"Cooldown", "cooldown"), (r"Chance_For_Double_Damage", "double_damage"), (r"Vulnerable", "vulnerable_damage"),
    (r"Damage", "damage"), (r"Resource|Primary_Resource", "resource_gen"), (r"Resistance", "resistance"),
    (r"Movement", "movement_speed"), (r"Projectiles", "projectiles"), (r"Combat_Effect|Hit_Effect", "lucky_hit"),
    (r"Duration", "duration"), (r"Block|Fortified|Barrier|Life", "defense"),
]


def tempers_for(d4, code):
    fams = {}
    rx = re.compile(r"^Tempered_(\w+?)_Tier(\d)$")
    for f in sorted((d4.meta / "Affix").glob("Tempered_*.aff.json")):
        stem = f.name[:-len(".aff.json")]
        m = rx.match(stem)
        if not m:
            continue
        fam, tier = m.group(1), int(m.group(2))
        parts = fam.split("_")
        lower = [p.lower() for p in parts]
        is_class = code in lower or (code == "barb" and "barbrogue" in lower) or (code == "rogue" and "barbrogue" in lower)
        if not (is_class or "generic" in lower):
            continue
        if any(c in lower for c in ("barb", "druid", "necro", "rogue", "sorc", "spiritborn", "paladin", "warlock",
                                    "barbrogue")) and not is_class:
            continue
        if fam in fams and fams[fam]["tier"] >= tier:
            continue
        aff = load(f)
        attrs = [a["tAttribute"]["__eAttribute_name__"] for a in aff.get("ptItemAffixAttributes") or []]
        label = d4.stl("Affix_" + stem).get("Name_Prefix") or fam.replace("_", " ")
        label = re.sub(r"\{/?c[^}]*\}", "", label)
        kind = "other"
        for pat, k in TEMPER_KIND:
            if any(re.search(pat, a) for a in attrs + [fam]):
                kind = k
                break
        scope = None
        m2 = re.search(r"_(?:Skill|Tag)_(\w+)$", fam)
        if m2:
            scope = m2.group(1).split("_")[-1]
        fams[fam] = {"family": fam, "tier": tier, "label": label.strip(), "kind": kind,
                     "attributes": attrs, "scope": scope, "generic": "generic" in lower}
    return sorted(fams.values(), key=lambda x: x["family"])


# Temper manuals (Codex of Power > Tempering): recipe -> manual name, category, the slots its
# Description allows, and the affixes it can roll. Used by skill/scripts/tempering.py to check
# each gear slot's temper and by the theorycraft engine to name tempers the way the game does.
RECIPE_CLASS = {"barb": "Barb", "druid": "Druid", "necro": "Necro", "rogue": "Rogue", "sorc": "Sorc",
                "spiritborn": "Spiritborn", "paladin": "Paladin", "warlock": "Warlock"}
# Fallback when a manual's Description names no slots (the in-game rule per category).
CATEGORY_SLOTS = {"Weapon": ["Weapon"], "Offensive": ["Weapon", "Gloves", "Amulet", "Ring"],
                  "Defensive": ["Offhand", "Helm", "Chest", "Pants", "Amulet"],
                  "Utility": ["Offhand", "Helm", "Chest", "Gloves", "Pants", "Boots", "Amulet"],
                  "Mobility": ["Boots", "Amulet"], "Resource": ["Amulet", "Ring"]}
SLOT_WORDS = [("weapon", "Weapon"), ("off-hand", "Offhand"), ("offhand", "Offhand"), ("off hand", "Offhand"),
              ("shield", "Offhand"), ("helm", "Helm"), ("chest", "Chest"), ("glove", "Gloves"),
              ("pant", "Pants"), ("leg", "Pants"), ("boot", "Boots"), ("amulet", "Amulet"), ("ring", "Ring")]
_attr_desc = {}


def _humanize(tok):
    tok = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", tok).replace("_", " ")
    return re.sub(r"\bOf\b", "of", tok).strip()


CLASS_TOKENS = {"Barb", "Barbarian", "Druid", "Necro", "Necromancer", "Rogue", "Sorc", "Sorcerer", "Spiritborn",
                "Paladin", "Warlock", "BarbRogue", "Generic", "All"}
CC_WORDS = {"Daze": "Daze", "Freeze": "Freeze", "Immobilize": "Immobilize", "Slow": "Slow", "Stun": "Stun",
            "Fear": "Fear", "Chill": "Chill", "Knockdown": "Knock Down", "Taunt": "Taunt"}


def _tail(family, after):
    """Humanised words of the family name after the marker, minus class tokens."""
    rest = family.split(after, 1)[1] if after in family else family
    return " ".join(_humanize(t) for t in rest.strip("_").split("_") if t and t not in CLASS_TOKENS).strip()


def _family_text(family):
    f = family
    rules = [
        (r"^Hit_Twice_Skill_", lambda: f"Chance for {_tail(f, 'Skill_')} to Hit Twice"),
        (r"^Double_Damage_Skill_", lambda: f"Chance for {_tail(f, 'Skill_')} to Deal Double Damage"),
        (r"LuckyHit_FlatDamage_ElementalSurge_", lambda: f"Lucky Hit: Chance to Deal {_tail(f, 'ElementalSurge_')} Damage"),
        (r"LuckHit_Vulnerable", lambda: "Lucky Hit: Chance to Make Enemies Vulnerable"),
        (r"LuckHit_Weakened", lambda: "Lucky Hit: Chance to Weaken"),
        (r"LuckyHit_(\w+?)(_|$)", lambda: "Lucky Hit: Chance to " + CC_WORDS.get(
            re.search(r"LuckyHit_(\w+?)(_|$)", f).group(1), _humanize(re.search(r"LuckyHit_(\w+?)(_|$)", f).group(1)))),
        (r"^Projectiles_Skill_", lambda: f"Chance for {_tail(f, 'Skill_')} Projectiles to Cast Twice"),
        (r"^Size_Skill_", lambda: f"{_tail(f, 'Skill_')} Size"),
        (r"^Duration_Skill_", lambda: f"{_tail(f, 'Skill_')} Duration"),
        (r"^Duration_Buff_", lambda: f"{_tail(f, 'Buff_')} Duration"),
        (r"^PassiveRankBonus_", lambda: "Ranks to " + _humanize(f.rsplit("_", 1)[-1])),
        (r"^CDR_(Skill|Tag)_", lambda: f"{_tail(f, re.search(r'(Skill|Tag)_', f).group(0))} Cooldown Reduction"),
        (r"^Damage_\w+_Skill_", lambda: f"{_tail(f, 'Skill_')} Damage"),
    ]
    for pat, fn in rules:
        if re.search(pat, f):
            return re.sub(r"\s+", " ", fn()).strip()
    return " ".join(_humanize(t) for t in f.split("_") if t not in CLASS_TOKENS)


TEXT_FIXES = [
    (r"\bResistance Single (\w+)", r"\1 Resistance"), (r"\bEvade CDR\b", "Evade Cooldown Reduction"),
    (r"^CDR$", "Cooldown Reduction"), (r"Damage Do T (\w+)", r"\1 Damage over Time"),
    (r"Damage With2H(\w+)", r"Damage with Two-Handed \1 Weapons"), (r"Bludgeon Weapons", "Bludgeoning Weapons"),
    (r"Slash Weapons", "Slashing Weapons"), (r"\bofthe\b|(?<=[a-z])ofthe\b", " of the"), (r"\bHot A\b", "Hammer of the Ancients"),
    (r"^Duration CC (Freeze Frozen|\w+)$", lambda m: ("Freeze" if "Freeze" in m.group(1) else m.group(1)) + " Duration"),
    (r"^Luck (.+)$", r"\1 Lucky Hit Chance"), (r"\s*\bTier\d\b", ""), (r"\bX[12] ", ""),
    (r"Up to a \d+% Chance to Restore \+? ?Primary Resource", "Chance to Restore Primary Resource"),
    (r"^Movement Speed Skill (.+)$", r"\1 Movement Speed"), (r"^Special (?:Skill )?", ""),
    (r"^Max Resist Health Potion$", "Healing Potions Grant Maximum Resistance"),
    (r"(\w)  +(\w)", r"\1 \2"), (r"\bDo T\b", "DoT"),
]


def _fix_text(t):
    for pat, rep in TEXT_FIXES:
        t = re.sub(pat, rep, t)
    return re.sub(r"\s+", " ", t).strip()


BAD_TEXT = re.compile(r"All Stats|Chance to for|Deal \+? ?Damage|^\W*$|\bGeneric\b|Maximum Stacks$")


# Skill-scoped tempers whose client affix is a placeholder ("+100 All Stats"; the real effect is
# server-side): the game shows them with these AttributeDescriptions templates, sometimes with a
# per-skill override ("<Template>#<Class>_<Skill>", e.g. Rain of Arrows *Waves*). Naming a temper
# from its family id alone invented lines that do not exist (e.g. "Dance of Knives Fires Additional
# Projectiles"; in game: "Chance for Dance of Knives Projectiles to Cast Twice").
FAMILY_TEMPLATES = [
    (r"^Projectiles_Skill_", "Percent_Bonus_Projectiles_Per_Power"),
    (r"^Hit_Twice_Skill_", "Chance_To_Hit_Twice_Per_Power"),
    (r"^Double_Damage_Skill_", "Chance_For_Double_Damage_Per_Power"),
    (r"_CleaveDamage$", "Cleave_Damage_Bonus_Percent_Per_Power"),
    (r"^Size_Skill_", "AoE_Size_Bonus_Per_Power"),
    (r"^Duration_Skill_", "Power_Duration_Bonus_Pct"),
    (r"^MovementSpeed_(?:\w+_)?Skill_", "Movement_Speed_Bonus_Percent_Per_Power"),
]
CLASS_LONG = {"Barb": "Barbarian", "Necro": "Necromancer", "Sorc": "Sorcerer", "Pal": "Paladin"}


def _family_skill(family):
    """('Rogue', 'RainOfArrows', 'Rain of Arrows') for a skill-scoped family, else None."""
    m = re.search(r"Skill_(?:X1_)?([A-Za-z]+)_([A-Za-z]+)", family)
    if not m:
        return None
    cls = CLASS_LONG.get(m.group(1), m.group(1))
    return cls, m.group(2), _humanize(m.group(2))


def _clean_template(txt, scope):
    txt = re.sub(r"\{/?c[^}]*\}", "", txt or "")
    txt = re.sub(r"\|\d\w*:[^;]*;", "", txt)
    txt = re.sub(r"\[[^\]]*\]", "", txt).replace("{VALUE1}", scope).replace("{VALUE}", "").replace("{VALUE2}", "")
    txt = re.sub(r"\s\+\s", " ", txt)  # "Cleaves for +[value] Damage" -> "Cleaves for Damage"
    return re.sub(r"\s+", " ", txt).strip(" +:")


def template_text(family):
    """In-game line for a placeholder skill temper from its AttributeDescriptions template, or None."""
    sk = _family_skill(family)
    if not sk:
        return None
    cls, tok, name = sk
    for pat, attr in FAMILY_TEMPLATES:
        if not re.search(pat, family):
            continue
        base = _attr_desc.get(attr)
        if not base:
            return None
        want = _norm_key(tok)
        for label, txt in _attr_desc.items():
            if not label.startswith(attr + "#"):
                continue
            k_cls, _, k_skill = re.sub(r"^X1_", "", label.split("#", 1)[1]).partition("_")
            ks = _norm_key(k_skill.replace("_NEW", ""))
            if k_cls == cls and ks and (ks == want or ks.startswith(want) or want.startswith(ks)):
                return _clean_template(txt, name)
        return _clean_template(base, name)
    return None


def _norm_key(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def temper_affix_text(d4, aff, family):
    """(text, source) for a tempered affix line without the number (e.g. 'Cutthroat Damage').
    source 'game': the attribute's own in-game description; 'template': the in-game template the
    game uses for that family of skill tempers; 'derived': built from the affix's internal id
    (unverified wording; guides get a warning when they pick one)."""
    if not _attr_desc:
        _attr_desc.update(d4.stl("AttributeDescriptions"))
    parts = []
    for a in aff.get("ptItemAffixAttributes") or []:
        name = a["tAttribute"]["__eAttribute_name__"]
        txt = _attr_desc.get(name, "")
        m = re.search(r"_(?:Skill|Tag|Type)_(\w+)$", family)
        scope = " ".join(_humanize(t) for t in m.group(1).split("_") if t not in CLASS_TOKENS) if m else ""
        if "{VALUE1}" in txt and not scope:
            txt = ""
        txt = _clean_template(txt, scope)
        parts.append(txt)
        break  # the first attribute names the affix; the rest are its duration/payload
    txt = parts[0] if parts else ""
    if txt and not BAD_TEXT.search(txt):
        return _fix_text(txt), "game"
    tt = template_text(family)
    if tt:
        return _fix_text(tt), "template"
    return _fix_text(_family_text(family)), "derived"


def temper_manuals_for(d4, cls):
    rdir = d4.meta / "Recipe"
    best = {}
    for f in sorted(rdir.glob("Tempering_*_Tier*.rcp.json")):
        m = re.match(r"^Tempering_([A-Za-z]+)_([A-Za-z]+)_(\w+)_Tier(\d)\.rcp\.json$", f.name)
        if not m:
            continue
        owner, cat, key, tier = m.group(1), m.group(2), m.group(3), int(m.group(4))
        rid = f"Tempering_{owner}_{cat}_{key}"
        if rid in best and best[rid][0] >= tier:
            continue
        best[rid] = (tier, f, owner, cat)
    idx = USABLE_ORDER.index(cls)
    out = []
    for rid, (tier, f, owner, cat) in sorted(best.items()):
        rcp = load(f)
        affs = []
        allowed = False
        for t in (rcp.get("temperingData") or {}).get("arTemperedAffixes") or []:
            sno = (t.get("snoAffix") or {}).get("name")
            if not sno:
                continue
            aff = d4.json("Affix", sno, "aff") or {}
            cl = aff.get("fAllowedForPlayerClass") or []
            if owner != "Generic" and owner != RECIPE_CLASS[CLASSES[cls][2]]:
                continue
            if owner != "Generic" or not cl or not any(cl) or (idx < len(cl) and cl[idx]):
                allowed = True
            else:
                continue
            fam = re.sub(r"^Tempered_|_Tier\d$", "", sno)
            text, source = temper_affix_text(d4, aff, fam)
            affs.append({"family": fam, "text": text, "source": source})
        if not allowed or not affs:
            continue
        item = d4.stl(f"Item_{rid}_Tier1") or d4.stl(f"Item_{f.name[:-9]}")
        name = (d4.stl("Recipe_" + f.name[:-9]).get("Name") or item.get("Name") or _humanize(rid)).strip()
        desc = re.sub(r"\{/?c[^}]*\}", "", item.get("Description", ""))
        slots = [v for k, v in SLOT_WORDS if k in desc.lower()]
        category = {"Defesnive": "Defensive", "Fiery": "Utility"}.get(cat, cat)
        slots = list(dict.fromkeys(slots)) or CATEGORY_SLOTS.get(category, [])
        name = re.sub(r"\s+", " ", name)
        out.append({"recipe": rid, "manual": name, "category": category, "slots": slots,
                    "legacy": "(Legacy)" in name, "tier": tier, "affixes": affs})
    return out


# ---------------------------------------------------------------------------
# Glyphs
# ---------------------------------------------------------------------------
def class_index(d4, code):
    tag = {"barb": "Barb_", "sorc": "Sorc_", "necro": "Necro_", "spiritborn": "Spiritborn_",
           "druid": "Druid_", "rogue": "Rogue_", "paladin": "Paladin_", "warlock": "Warlock_"}[code]
    files = sorted((d4.meta / "ParagonThreshold").glob(tag + "*.pth.json"))
    vecs = [load(f)["arUsableByClass"] for f in files]
    if not vecs:
        return None
    common = [all(v[i] for v in vecs) for i in range(len(vecs[0]))]
    return common.index(True) if sum(common) == 1 else None


GLYPH_NODE_RARITY = {1: "normal", 2: "magic", 3: "rare"}


def glyph_rules(d4, g):
    """What the Paragon route needs from a glyph: the attribute its extra bonus asks for inside
    its radius (ParagonThreshold Glyph_<Attr>_<Main|Side>: 40 or 25 points of that attribute on
    allocated nodes in range), which node rarity it boosts in range (eAffectedNodeRarity) and,
    for "For every 5 <Attribute> purchased within range" glyphs, the attribute its main bonus keeps
    scaling with past the threshold (the affix's source attribute; not always the threshold's)."""
    req, boosts, scales = None, None, None
    for a in g.get("arAffixes") or []:
        gaf = d4.json("ParagonGlyphAffix", a["name"], "gaf") or {}
        if gaf.get("eAffectedNodeRarity") in GLYPH_NODE_RARITY:
            boosts = GLYPH_NODE_RARITY[gaf["eAffectedNodeRarity"]]
        for m in gaf.get("unk_e80c332") or []:
            src = ((m.get("tSourceAttribute") or {}).get("__eAttribute_name__") or "")
            if src.endswith("_Core"):
                scales = {"attribute": src.split("_")[0], "per": 5}
        for t in gaf.get("arThresholdSelector") or []:
            th = d4.json("ParagonThreshold", t["name"], "pth") or {}
            for e in th.get("ptThresholds") or []:
                attr = (e.get("tThresholdAttribute") or {}).get("__eAttribute_name__", "").split("_")[0]
                try:
                    need = int(float((e.get("tThresholdValueFormula") or {}).get("value")))
                except (TypeError, ValueError):
                    continue
                if attr:
                    req = {"attribute": attr, "amount": need}
    return {"requires": req, "boosts_nodes": boosts, "scales_with": scales}


def glyphs_for(d4, code, skill_names, vocab):
    cidx = class_index(d4, code)
    out = []
    for f in sorted((d4.meta / "ParagonGlyph").glob("Rare_*.gph.json")):
        g = load(f)
        use = g.get("fUsableByClass") or []
        if cidx is None or cidx >= len(use) or not use[cidx]:
            continue
        stem = f.name[:-len(".gph.json")]
        name = d4.stl("ParagonGlyph_" + stem).get("Name")
        if not name:
            continue
        texts, effects, legendary = [], [], None
        rules = glyph_rules(d4, g)
        for a in g.get("arAffixes") or []:
            an = a["name"]
            gaf = d4.json("ParagonGlyphAffix", an, "gaf") or {}
            pp = gaf.get("snoBonusPassivePower")
            if pp:
                s = d4.stl("Power_" + pp["name"])
                pw = d4.json("Power", pp["name"], "pow") or {}
                ev = Evaluator(power_formulas(pw))
                desc = (s.get("desc") or "").split("\r\n\r\nCurrent")[0]
                txt, vals = render(desc, ev, with_values=True)
                if txt:
                    texts.append(txt)
                    effects += parse_effects(txt, vals, skill_names, vocab)
                continue
            if an.startswith("MultDmgPercentAll"):
                legendary = {"start": gaf.get("flStartingBonusScalar"), "per_level": gaf.get("flAddedBonusScalarPerLevel"),
                             "note": "Legendary glyph bonus: x damage, scales with glyph level"}
        out.append({"id": stem, "name": name, "text": "\n".join(texts), "effects": effects,
                    "legendary_bonus": legendary, **rules})
    # duplicates (several Rare_NNN share a name) collapse to one
    uniq = {}
    for gl in out:
        uniq.setdefault(gl["name"], gl)
    return list(uniq.values())


def write_tempering(d4, out, header):
    doc = dict(header, **{
        "class": "Tempering",
        "rules": {"tempers_per_item": 1, "temperable": "Rare, Legendary, Unique and Mythic items (Season 14+)",
                  "masterwork": "Quality 0-25, then a Capstone: +50% to one random affix (regular, tempered or "
                                "Greater); the Capstone can be rerolled without losing Quality"},
        "manuals": {cls: temper_manuals_for(d4, cls) for cls in CLASSES},
    })
    p = out / "tempering.json"
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : {p} ({sum(len(v) for v in doc['manuals'].values())} class manuals)")


# ---------------------------------------------------------------------------
# Regular item affixes (the pool a Rare/Legendary/Unique can roll, per slot and class)
# ---------------------------------------------------------------------------
# Item labels (ItemType arItemLabels) -> our gear slots. 0 = every weapon, 8 = one-handed,
# 9 = two-handed; 23 = any off-hand; 15 shield, 31/59 focus, 47/76 totem.
AFFIX_LABEL_SLOTS = {
    0: ["Weapon1H", "Weapon2H"], 8: ["Weapon1H"], 9: ["Weapon2H"], 16: ["Helm"], 17: ["Chest"], 28: ["Gloves"],
    30: ["Pants"], 29: ["Boots"], 26: ["Amulet"], 19: ["Ring"], 18: ["Amulet", "Ring"],
    23: ["Shield", "Focus", "Totem"], 15: ["Shield"], 31: ["Focus"], 59: ["Focus"], 47: ["Totem"], 76: ["Totem"],
}
RESOURCES = {0: "Mana", 1: "Fury", 3: "Energy", 5: "Spirit", 6: "Essence", 7: "Vigor", 9: "Faith", 10: "Wrath"}
AFFIX_NAME_FIXES = {  # attributes with no in-game description line
    "Flat_Hitpoints_On_Hit_Unscaled_By_Player_Health": "Life On Hit",
    "Flat_Hitpoints_On_Kill_Unscaled_By_Player_Health": "Life On Kill",
    "Evade_Movement_Speed": "Movement Speed after Evading",
    "Evade_Reduce_Cooldown_On_Attack": "Attacks Reduce Evade's Cooldown",
    "Evade_Max_Charges": "Maximum Evade Charges",
    "Proc_Resource_On_Hit_Flat_All_Primary": "Lucky Hit: Chance to Restore Primary Resource",
    "No_Damage_Taken_Flat_Hitpoints_Regen_Per_Second_Unscaled_By_Player_Health": "Life Regeneration",
    "Potion_Max_Doses_Bonus": "Potion Capacity",
    "Resource_All_Primary_Max_Bonus": "Maximum Resource",
    "Skill_Rank_All_Bonus": "Ranks to All Skills",
}
TAG_NAMES = {"Imbuements": "Imbuement", "Category": ""}


def _skill_name(token, skills):
    t = _norm(token)
    for s in skills:
        n = _norm(s["name"])
        if t == n or _norm(s.get("id", "")).endswith(t):
            return s["name"]
    for s in skills:
        n = _norm(s["name"])
        if n.startswith(t) or t.startswith(n):
            return s["name"]
    return _humanize(token)


def regular_affix_text(d4, stem, aff, skills_by_class):
    if not _attr_desc:
        _attr_desc.update(d4.stl("AttributeDescriptions"))
    at = aff["ptItemAffixAttributes"][0]["tAttribute"]
    name, param = at["__eAttribute_name__"], at.get("nParam", -1)
    m = re.match(r"^\w+?_SkillRankBonus_([A-Za-z]+)_(\w+?)_(\w+)$", stem)
    if m:
        owner, kind, token = m.groups()
        cls = next((c for c, (_, _, code) in CLASSES.items() if RECIPE_CLASS.get(code) == owner or c == owner), None)
        if name == "Skill_Rank_Skill_Tag_Bonus" and kind == "Category":
            return f"Ranks to {_humanize(TAG_NAMES.get(token, token))} Skills"
        return "Ranks to " + _skill_name(token, skills_by_class.get(cls, []))
    if name in AFFIX_NAME_FIXES:
        return AFFIX_NAME_FIXES[name]
    txt = _attr_desc.get(name, "")
    v1 = ""
    if "{VALUE1}" in txt:
        v1 = (RESOURCES.get(param) if "Resource" in name else DAMAGE_TYPES.get(param)) or ""
    txt = re.sub(r"\{/?c[^}]*\}", "", txt)
    txt = re.sub(r"\|\d\w*:([^;]*);", lambda mm: mm.group(1).split(":")[-1], txt)
    txt = re.sub(r"\[[^\]]*\]", "", txt)
    txt = re.sub(r"\{v?VALUE2?\}", "", txt, flags=re.I).replace("{VALUE1}", v1)
    txt = re.sub(r"\s+", " ", txt).strip(" +x:")
    txt = txt.replace("Over Time", "over Time").replace("every 10 Kills", "On Kill")
    if name == "Weapon_Damage_Min":
        txt = "Weapon Damage"
    return txt or _fix_text(_humanize(stem))


def regular_affixes(d4, skills_by_class):
    """Every affix that can roll on a Rare/Legendary item this patch (eAffixType 0 or 2, randomly rollable
    (dwFlags bit 0), current quality pool (bit 64), weight > 0), merged by text, with the slots and
    classes it rolls for. 'Greater' rows (e.g. X2_Life_Greater) are the bigger-range copy of an
    affix on amulet/gloves/weapons and merge into the same text."""
    rows = {}
    for f in sorted((d4.meta / "Affix").glob("*.aff.json")):
        stem = f.name[:-len(".aff.json")]
        aff = load(f)
        if (aff.get("eAffixType") not in (0, 2) or not (aff.get("dwFlags", 0) & 1) or not (aff.get("dwAllowedQualityLevels", 0) & 64)
                or aff.get("bIsTemperedAffix") or not aff.get("nWeight") or not aff.get("ptItemAffixAttributes")):
            continue
        labels = set(aff.get("arAllowedItemLabels") or [])
        if labels & {15, 31, 47, 59, 76}:
            labels.discard(23)  # a specific off-hand type was named: "any off-hand" only widens the label set
        slots = [s for lb in sorted(labels) for s in AFFIX_LABEL_SLOTS.get(lb, [])]
        if not slots:
            continue
        cl = aff.get("fAllowedForPlayerClass") or []
        classes = [c for i, c in enumerate(USABLE_ORDER) if i < len(cl) and cl[i]]
        if not classes:
            continue
        text = regular_affix_text(d4, stem, aff, skills_by_class)
        r = rows.setdefault(text, {"text": text, "attribute": aff["ptItemAffixAttributes"][0]["tAttribute"]["__eAttribute_name__"],
                                   "ids": [], "slots": [], "classes": []})
        r["ids"].append(stem)
        r["slots"] = sorted(set(r["slots"]) | set(slots))
        r["classes"] = [c for c in USABLE_ORDER if c in set(r["classes"]) | set(classes)]
    return sorted(rows.values(), key=lambda r: r["text"])


def write_affixes(d4, out, header, skills_by_class):
    doc = dict(header, **{
        "class": "Affixes",
        "note": "Regular affixes each gear slot can roll, per class (Affix files: eAffixType 0/2, rollable, current "
                "quality pool). Slots: Weapon1H, Weapon2H, Helm, Chest, Gloves, Pants, Boots, Amulet, Ring, Shield, "
                "Focus, Totem. Used for the guides' fallback affixes (skill/scripts/fallback_affixes.py).",
        "affixes": regular_affixes(d4, skills_by_class),
    })
    p = out / "affixes.json"
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : {p} ({len(doc['affixes'])} affixes)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("d4data")
    ap.add_argument("--out", default=str(ROOT / "data" / "gamedata"))
    ap.add_argument("--season", type=int, default=None)
    ap.add_argument("--tempering-only", action="store_true",
                    help="only (re)write tempering.json (needs Recipe/Tempering_*, Affix/Tempered_*, "
                         "StringList Recipe_Tempering_*, Item_Tempering_*, AttributeDescriptions)")
    ap.add_argument("--affixes-only", action="store_true",
                    help="only (re)write affixes.json (needs Affix/*, AttributeDescriptions; reads skill names "
                         "from the existing <class>.json files)")
    ap.add_argument("--aspect-slots-only", action="store_true",
                    help="only add/refresh aspect `slots` in the existing <class>.json files (needs Affix/*legendary*)")
    a = ap.parse_args()
    d4 = D4(a.d4data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    codex = set()
    at = ROOT / "skill" / "assets" / "aspect-types.json"
    if at.exists():
        codex = {k for k in load(at).get("types", {})}
    season = a.season or (load(ROOT / "data" / "season.json").get("season_number") if (ROOT / "data" / "season.json").exists() else None)
    header = {
        "patch": d4.build, "season_number": season, "generated": dt.date.today().isoformat(),
        "source": "Diablo IV game data via DiabloTools/d4data (https://github.com/DiabloTools/d4data)",
        "copyright": "Skill, item and glyph names, numbers and descriptions are game data (c) Blizzard "
                     "Entertainment, Inc. Not covered by the Sanctuary Architect licence.",
        "values_note": "Values are at max legendary rank / top unique roll, base character (no gear bonuses). "
                       "'#' marks a value the export does not carry (server-side or a payload).",
    }
    if a.aspect_slots_only:
        patch_aspect_slots(d4, out)
        return
    if a.affixes_only:
        skills = {}
        for cls in CLASSES:
            p = out / f"{cls.lower()}.json"
            skills[cls] = load(p).get("skills", []) if p.exists() else []
        write_affixes(d4, out, header, skills)
        return
    write_tempering(d4, out, header)
    if a.tempering_only:
        return
    all_names, all_vocab = [], set()
    for cls, (_, _, code) in CLASSES.items():
        skills, vocab = skills_for(d4, cls)
        names = [s["name"] for s in skills]
        all_names += names
        all_vocab |= set(vocab)
        doc = dict(header, **{
            "class": cls,
            "tag_vocabulary": vocab,
            "skills": skills,
            "aspects": aspects_for(d4, code, names, vocab, codex),
            "uniques": uniques_for(d4, code, names, vocab),
            "tempers": tempers_for(d4, code),
            "glyphs": glyphs_for(d4, code, names, vocab),
        })
        p = out / f"{cls.lower()}.json"
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"OK   : {p} ({len(skills)} skills, {len(doc['aspects'])} aspects, {len(doc['uniques'])} uniques, "
              f"{len(doc['tempers'])} tempers, {len(doc['glyphs'])} glyphs)")
    vocab = sorted(all_vocab, key=lambda v: (-len(v), v))
    doc = dict(header, **{
        "class": "Generic",
        "aspects": aspects_for(d4, "generic", all_names, vocab, codex),
        "uniques": uniques_for(d4, "generic", all_names, vocab),
        "weapon_types": weapon_types(d4),
    })
    p = out / "generic.json"
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : {p} ({len(doc['aspects'])} aspects, {len(doc['uniques'])} uniques)")


if __name__ == "__main__":
    main()
