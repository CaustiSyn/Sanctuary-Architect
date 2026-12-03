#!/usr/bin/env python3
"""Build skill/assets/lootfilter/ids.json (loot filter affix and item type IDs) from d4data.

Diablo IV loot filter import codes refer to affixes and item types by their game-data IDs
(snoIDs). This tool maps readable names ("Maximum Life", "Ranks to Poison Imbuement",
"Helm") to those IDs so skill/scripts/lootfilter.py can build filters from a guide.

d4data (https://github.com/DiabloTools/d4data) is the community's parse of the game files.
Sparse checkout needed (add to the one in data/gamedata/README.md):

    git sparse-checkout add '/json/base/meta/Affix/*' '/json/base/meta/ItemType/*' \
      '/json/base/meta/Power/Barbarian_*' '/json/base/meta/Power/Druid_*' \
      '/json/base/meta/Power/Necro*' '/json/base/meta/Power/Rogue_*' \
      '/json/base/meta/Power/Sorcerer_*' '/json/base/meta/Power/Spiritborn_*' \
      '/json/base/meta/Power/Paladin_*' '/json/base/meta/Power/Warlock_*'

Usage:
    python tools/lootfilter_from_d4data.py /path/to/d4data [--out skill/assets/lootfilter/ids.json]

Which affix IDs the in-game filter uses: every affix in published and exported import codes
has dwAllowedQualityLevels 127 and dwFlags bits 1 and 2 set (1027, and 1035 for Healing
Received, seen in an in-game export). Retired affixes with the same meaning (e.g. Damage_DoT,
quality 63) no longer roll and are excluded; the tool warns when a curated name points at one.
"+ Weapon Damage" (X2_*Weapon_Damage_*, flags 1091) is excluded: diablofilter.com's reader shows
its ID as an unknown "Other" affix, so the in-game filter does not offer it.
"""
import argparse
import glob
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_QUALITY = 127          # every quality level; retired duplicates allow 63
FILTER_FLAGS = {1027, 1035}  # dwFlags of every affix seen in import codes (1035: Healing Received)

# Readable name -> affix stems (several stems = the same stat rolled on different slots).
GENERIC = {
    "Maximum Life": ["S04_Life"],
    "Armor": ["S04_Armor"],
    "Total Armor": ["S04_ArmorPercent"],
    "Resistance to All Elements": ["S04_Resistance_All"],
    "Strength": ["S04_CoreStat_Strength"],
    "Dexterity": ["S04_CoreStat_Dexterity"],
    "Intelligence": ["S04_CoreStat_Intelligence"],
    "Willpower": ["S04_CoreStat_Willpower"],
    "Strength %": ["S04_CoreStat_StrengthPercent"],
    "Dexterity %": ["S04_CoreStat_DexterityPercent"],
    "Intelligence %": ["S04_CoreStat_IntelligencePercent"],
    "Willpower %": ["S04_CoreStat_WillpowerPercent"],
    "All Stats": ["S04_CoreStats_All"],
    "Attack Speed": ["S04_AttackSpeed"],
    "Cooldown Reduction": ["S04_CooldownReductionCDR"],
    "Critical Strike Chance": ["S04_CritChance", "S04_CritChanceJewelry"],
    "Critical Strike Damage": ["S04_CritDamage"],
    "All Damage": ["S04_Damage_All"],
    "Damage over Time": ["S04_Damage_DoT"],
    "Vulnerable Damage": ["S04_Damage_to_Vulnerable"],
    "Basic Skill Damage": ["S04_Damage_Category_Basics"],
    "Core Skill Damage": ["S04_Damage_Category_CoreSpenders"],
    "Damage Reduction": ["S04_DamageReduction"],
    "Dodge Chance": ["S04_Dodge"],
    "Healing Received": ["S04_HealingPercent"],
    "Life on Hit": ["S04_LifePerHit"],
    "Life Regeneration": ["S04_LifeRegen", "S04_LifeRegen_Lesser"],
    "Lucky Hit Chance": ["S04_Luck", "S04_LuckJewelry"],
    "Lucky Hit: Make Vulnerable": ["S04_Lucky_Hit_Vulnerable"],
    "Movement Speed": ["S04_Movement_Speed"],
    "Overpower Damage": ["S04_OverpowerDamage"],
    "Potion Charges": ["S04_PotionCharges"],
    "Resource Cost Reduction": ["S04_Resource_Cost_Reduction_AllClasses",
                                "S04_Resource_Cost_Reduction_AllClasses_Lesser"],
    "Maximum Resource": ["S04_Resource_Max_AllClasses", "S04_Resource_Max_AllClasses_Jewelry"],
    "Resource Generation": ["S04_ResourceGain"],
    "Crowd Control Duration Reduction": ["S04_CC_Duration_Reduction"],
    "Thorns": ["S04_Thorns", "S04_Thorns_Shields"],
    "Ranks to All Skills": ["X2_SkillRankBonus_AllSkills"],
    "Life on Kill": ["S11_LifeOnKill", "S11_LifeOnKill_Greater"],
    "Fortify Generation": ["S11_FortifyGeneration"],
    "Barrier Generation": ["S11_BarrierGeneration"],
}
RESOURCES = ["Energy", "Essence", "Faith", "Fury", "Mana", "Spirit", "Vigor", "Wrath"]
ELEMENTS = ["Cold", "Fire", "Holy", "Lightning", "Physical", "Poison", "Shadow"]
for r in RESOURCES:
    GENERIC[f"{r} Regeneration"] = [f"S04_Resource_Per_Second_{r}"]
    GENERIC[f"{r} on Kill"] = [f"S04_Resource_On_Kill_{r}"]
# Higher-tier variants that roll on amulets, gloves and weapons: separate affix IDs for the
# same stat (seen in d4guides' Season 16 Dance of Knives filter), so a slot rule must list both.
GREATER_VARIANTS = {
    "Maximum Life": ["X2_Life_Greater"], "Armor": ["X2_Armor_Greater"],
    "Strength": ["X2_CoreStat_Strength_Greater"], "Dexterity": ["X2_CoreStat_Dexterity_Greater"],
    "Intelligence": ["X2_CoreStat_Intelligence_Greater"], "Willpower": ["X2_CoreStat_Willpower_Greater"],
    "Critical Strike Damage": ["X2_CritDamage_Greater"], "All Damage": ["X2_Damage_All_Greater"],
    "Damage over Time": ["X2_Damage_DoT_Greater"], "Vulnerable Damage": ["X2_Damage_to_Vulnerable_Greater"],
    "Life on Hit": ["X2_LifePerHit_Greater"],
}
for e in ELEMENTS:
    GENERIC[f"{e} Damage"] = [f"X2_DamageType_{e}", f"X2_DamageType_{e}_Greater"]
    if e != "Holy":
        GENERIC[f"{e} Resistance"] = [f"S04_Resistance_Single_{e}"]

# Readable name -> other ways guides write it (matched after normalisation in lootfilter.py).
ALIASES = {
    "Maximum Life": ["Life", "Max Life"],
    "Resistance to All Elements": ["All Resistance", "All Resist", "Resistance to All", "All Elemental Resistance"],
    "Critical Strike Chance": ["Crit Chance"],
    "Critical Strike Damage": ["Crit Damage", "Critical Strike Damage Multiplier", "Critical Damage"],
    "All Damage": ["All Damage Multiplier", "Damage", "Damage Multiplier"],
    "Damage over Time": ["Damage over Time Multiplier", "DoT Multiplier", "DoT Damage"],
    "Vulnerable Damage": ["Vulnerable Damage Multiplier", "Damage to Vulnerable", "Damage to Vulnerable Enemies"],
    "Cooldown Reduction": ["CDR"],
    "Ranks to All Skills": ["All Skills", "+ to All Skills"],
    "Maximum Resource": ["Maximum " + r for r in RESOURCES],
    "Lucky Hit Chance": ["Lucky Hit"],
    "Total Armor": ["Armor %", "Total Armor %"],
    "Resource Cost Reduction": [r + " Cost Reduction" for r in RESOURCES],
    "Ranks to Core Skills": ["Ranks of Core Skill", "Ranks of Core Skills", "Core Skill Ranks"],
    "Ranks to Basic Skills": ["Ranks of Basic Skill", "Basic Skill Ranks"],
}
for e in ELEMENTS:
    ALIASES[f"{e} Damage"] = [f"{e} Damage Multiplier"]

ITEM_TYPES = {  # readable -> ItemType stem, checked against the type real Legendary items use
    "Helm": "Helm", "Chest Armor": "ChestArmor", "Gloves": "Gloves", "Pants": "Legs",
    "Boots": "Boots", "Amulet": "Amulet", "Ring": "Ring", "Charm": "Charm",
    "Horadric Seal": "HoradricSeal", "Shield": "Shield", "Focus": "Focus", "Totem": "OffHandTotem",
    "Dagger": "Dagger", "Sword": "Sword", "Axe": "Axe", "Mace": "Mace", "Wand": "Wand",
    "Scythe": "Scythe", "Flail": "Flail", "Two-Handed Sword": "Sword2H",
    "Two-Handed Axe": "Axe2H", "Two-Handed Mace": "Mace2H", "Two-Handed Scythe": "Scythe2H",
    "Polearm": "Polearm", "Quarterstaff": "Quarterstaff", "Glaive": "Glaive",
    "Bow": "Bow", "Crossbow": "Crossbow2H",
}


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def split_camel(s):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s).replace("_", " ").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("d4data")
    ap.add_argument("--out", default=str(ROOT / "skill" / "assets" / "lootfilter" / "ids.json"))
    a = ap.parse_args()
    meta = Path(a.d4data) / "json" / "base" / "meta"

    affixes = {}
    for f in glob.glob(str(meta / "Affix" / "*.aff.json")):
        try:
            affixes[Path(f).name[:-9]] = load(f)
        except (ValueError, OSError):
            pass

    def live(stem):
        d = affixes.get(stem)
        return d is not None and d.get("dwAllowedQualityLevels") == LIVE_QUALITY and d.get("dwFlags") in FILTER_FLAGS

    out_aff, problems = {}, []
    for name, extra in GREATER_VARIANTS.items():
        GENERIC[name] = GENERIC[name] + extra
    for name, stems in GENERIC.items():
        ok = [s for s in stems if live(s)]
        bad = [s for s in stems if not live(s)]
        if bad:
            problems.append(f"{name}: not a live drop affix: {', '.join(bad)}")
        if ok:
            out_aff[name] = {"ids": [affixes[s]["__snoID__"] for s in ok], "stems": ok}

    # Skill ranks: the affix's Skill_Rank_Bonus attribute names the Power (skill) by snoID.
    power_by_id = {}
    for f in glob.glob(str(meta / "Power" / "*.pow.json")):
        try:
            power_by_id[load(f)["__snoID__"]] = Path(f).name[:-9]
        except (ValueError, OSError, KeyError):
            pass
    skill_names = {}
    for gf in sorted((ROOT / "data" / "gamedata").glob("*.json")):
        if gf.name == "generic.json":
            continue
        for s in load(gf).get("skills", []):
            skill_names[s["id"]] = s["name"]
    for stem, d in sorted(affixes.items()):
        if "SkillRankBonus" not in stem or not live(stem):
            continue
        attrs = d.get("ptItemAffixAttributes") or []
        attr = (attrs[0].get("tAttribute") or {}) if attrs else {}
        if attr.get("__eAttribute_name__") == "Skill_Rank_Bonus":
            power = power_by_id.get(attr.get("nParam"))
            name = skill_names.get(power)
            if not name:
                continue
            key = f"Ranks to {name}"
        elif "_Category_" in stem:
            cat = split_camel(stem.split("_Category_")[1])
            cat = {"Imbuements": "Imbuement", "Corpse": "Corpse", "Weapon Mastery": "Weapon Mastery"}.get(cat, cat)
            key = f"Ranks to {cat} Skills"
        else:
            continue
        entry = out_aff.setdefault(key, {"ids": [], "stems": []})
        if d["__snoID__"] not in entry["ids"]:
            entry["ids"].append(d["__snoID__"])
            entry["stems"].append(stem)

    types = {}
    for f in glob.glob(str(meta / "ItemType" / "*.itt.json")):
        try:
            types[Path(f).name[:-9]] = load(f)["__snoID__"]
        except (ValueError, OSError, KeyError):
            pass
    out_types = {}
    for name, stem in ITEM_TYPES.items():
        if stem and stem in types:
            out_types[name] = types[stem]
        elif stem:
            problems.append(f"item type {name}: {stem} not found")

    build = (Path(a.d4data) / "buildVersion.txt")
    data = {
        "_note": "Loot filter IDs (Diablo IV game-data snoIDs) for skill/scripts/lootfilter.py. "
                 "Generated by tools/lootfilter_from_d4data.py; do not hand-edit.",
        "source": "DiabloTools/d4data (Diablo IV game files)",
        "build": build.read_text().strip() if build.exists() else "",
        "copyright": "Affix and item type IDs are Blizzard Entertainment game data.",
        "item_types": dict(sorted(out_types.items())),
        "affixes": dict(sorted(out_aff.items())),
        "aliases": {k: v for k, v in sorted(ALIASES.items()) if k in out_aff},
    }
    for p in problems:
        print("WARN :", p)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    Path(a.out).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK   : {a.out}: {len(out_aff)} affixes, {len(out_types)} item types (build {data['build']})")
    return 1 if any("not a live" in p for p in problems if p.split(":")[0] in
                    ("Maximum Life", "Dexterity", "Vulnerable Damage", "Damage over Time")) else 0


if __name__ == "__main__":
    sys.exit(main())
