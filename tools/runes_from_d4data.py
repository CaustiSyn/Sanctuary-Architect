#!/usr/bin/env python3
"""Build skill/assets/runes.json (every Ritual and Invocation rune) from d4data.

Runes are items: `Item/Rune_Condition_*` are Ritual runes (the condition that generates
Offering), `Item/Rune_Effect_*` are Invocation runes (the effect that spends Offering).
A runeword is one Ritual + one Invocation socketed in the same item. Per rune we keep:

- `offering`: `dwRunicPowerAmount`. For a Ritual it is the Offering gained each time the
  condition is met; for an Invocation it is the Offering the effect costs to fire.
- `rarity`: `eRuneRarity` (0 Magic, 1 Rare, 2 Legendary).
- `cooldown`: `flICDOverrideSeconds`, the internal cooldown between triggers (seconds).
- `text`: the in-game rune description with `{s1}` filled from `flDynamicRuneValue`.
- `overflow`: what excess Offering does for an Invocation (RuneOverflowBehavior).
- `role` / `needs`: our classification (ROLE / NEEDS below), used by skill/scripts/runes.py to
  rank alternatives. It is keyed by the game's internal rune id so a rename keeps it.

    git clone --depth 1 --filter=blob:none --sparse https://github.com/DiabloTools/d4data
    cd d4data && git sparse-checkout set --no-cone /buildVersion.txt \
      '/json/base/meta/Item/Rune_*' '/json/enUS_Text/meta/StringList/Item_Rune_*'
    python tools/runes_from_d4data.py /path/to/d4data [--season 16]
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "skill" / "assets" / "runes.json"
RARITY = {0: "Magic", 1: "Rare", 2: "Legendary"}

# Ritual runes: what the build has to do to generate Offering (skill/scripts/runes.py checks it
# against the build's skill bar) and the play pattern ("family") it rewards.
NEEDS = {
    "AllSkillsOnCD": ("cooldown", "cast"),        # Yul: cast a skill with a cooldown
    "Bomb": (None, "cast"),                       # Igni: stores Offering, any non-Basic cast releases it
    "CastRepeatSkill": (None, "cast"),            # Cir: 5 casts, then 3 s exhausted
    "HitHealthierEnemy": (None, "hit"),           # Ahu: Lucky Hit vs non-Healthy enemies
    "OnAvoidDamage": (None, "defense"),           # Neo: avoid health damage for 2 s
    "OnCCEnemy": ("cc", "hit"),                   # Noc: inflict crowd control
    "OnCCdOrInjured": (None, "defense"),          # Feo: become Injured or CC'd (10 s cooldown)
    "OnCastCoreSkill": ("core", "cast"),          # Tam: non-Channeled Core skill
    "OnCastCrossClassSkill": ("cross_class", "cast"),  # Xol: another runeword invokes a class skill
    "OnCastUltimateSkill": ("ultimate", "cast"),  # Zan: cast an Ultimate
    "OnEvade": (None, "move"),                    # Cem: Evade
    "OnMove": (None, "move"),                     # Bac: travel 5 m
    "OnPetKillOrDie": ("minion", "minion"),       # Ur: minion/companion kills or dies
    "OnPotion": (None, "defense"),                # Yax: drink a potion
    "OnSpendResource": ("spender", "cast"),       # Poc: spend 5% of max resource
    "OnStutterStep": ("mobility", "move"),        # Moni: 2 Mobility or Macabre casts
    "OnTakeDamage": (None, "defense"),            # Kaa: lose 25% max life
    "StandStill": (None, "stand"),                # Lith: stand still while fighting
    "Summons": ("summon", "minion"),              # Nagu: keep summons up
}
# Invocation runes: what the effect is for, and what the build needs for it to do anything.
ROLE = {
    "Barbarian_ChallengingShout": ("defense", None), "Barbarian_WarCry": ("damage", None),
    "BonusToAllSkills": ("damage", None), "CritBuff": ("damage", None),
    "CriticalOverpower": ("damage", None), "Druid_EarthenBulwark": ("defense", None),
    "Druid_Petrify": ("cc", None), "FlatCDR": ("cooldown", "cooldown"),
    "GainResource": ("resource", "spender"), "MaxHPIncrease": ("defense", None),
    "MobilityBuff": ("mobility", None), "Necromancer_Decrepify": ("cc", None),
    "Necromancer_IronMaiden": ("proc", None), "Paladin_Rally": ("resource", "spender"),
    "ReduceUltimateCD": ("cooldown", "ultimate"), "ResourceToDamage": ("damage", "spender"),
    "Rogue_Concealment": ("mobility", None), "Rogue_DarkShroud": ("defense", None),
    "Sorcerer_FrostNova": ("cc", None), "Sorcerer_Teleport": ("mobility", None),
    "Spiritborn_ConcussiveStomp": ("cc", None), "Spiritborn_Vortex": ("cc", None),
    "Subpower_Brimstone": ("proc", None), "Subpower_DancingBolts": ("proc", None),
    "Subpower_DesecratedGround": ("proc", None), "Subpower_Earthquake": ("proc", None),
    "Subpower_Grenades": ("proc", None), "Subpower_LightningBolt": ("proc", None),
    "Subpower_Meteorites": ("proc", None), "Subpower_Spear": ("proc", None),
    "Subpower_Swarm": ("proc", None), "SummonSpiritWolf": ("proc", None),
    "Warlock_ChainPrison": ("cc", None),
}
# Invocations that invoke a class's skill (Xol gains Offering when you invoke another class's skill).
CLASS_WORD = re.compile(r"\b(Barbarian|Druid|Necromancer|Paladin|Rogue|Sorcerer|Spiritborn|Warlock)s?'s\b")


def clean(text, s1):
    t = str(text or "")
    if s1 is not None:
        v = f"{s1:.2f}".rstrip("0").rstrip(".")
        t = t.replace("{s1}", v)
    # |4second:seconds; -> singular after "1", plural otherwise
    t = re.sub(r"(\S*)(\s*)\|4\s*([^:;]+):([^;]+);",
               lambda m: m.group(1) + m.group(2) + (m.group(3) if re.sub(r"\D", "", m.group(1)) == "1" else m.group(4)), t)
    t = re.sub(r"\[(\d+)\|%\|\]", r"\1%", t)
    t = re.sub(r"\{/?[a-zA-Z_]+\}|\{/c\]|\{/?u\}", "", t)
    return re.sub(r"\s+", " ", t).strip()


def build(d4):
    d4 = Path(d4)
    items = sorted((d4 / "json/base/meta/Item").glob("Rune_*.itm.json"))
    if not items:
        raise SystemExit(f"no Item/Rune_* files under {d4}; add them to the sparse checkout")
    out = {}
    for f in items:
        rid = f.name[:-len(".itm.json")]
        d = json.loads(f.read_text(encoding="utf-8"))
        stl = d4 / "json/enUS_Text/meta/StringList" / f"Item_{rid}.stl.json"
        st = {x["szLabel"]: x["szText"] for x in json.loads(stl.read_text(encoding="utf-8"))["arStrings"]}
        name = st["Name"].strip()
        ritual = rid.startswith("Rune_Condition_")
        key = rid.split("_", 2)[2]
        r = {
            "id": rid,
            "type": "Ritual" if ritual else "Invocation",
            "rarity": RARITY.get(d.get("eRuneRarity"), "Magic"),
            "offering": d.get("dwRunicPowerAmount"),
            "cooldown": d.get("flICDOverrideSeconds"),
            "text": clean(st.get("RuneDescription"), d.get("flDynamicRuneValue")),
        }
        if ritual:
            needs, family = NEEDS.get(key, (None, "cast"))
            r.update({"family": family, "needs": needs})
        else:
            role, needs = ROLE.get(key, ("proc", None))
            r.update({"role": role, "needs": needs, "overflow": (st.get("RuneOverflowBehavior") or "").strip(),
                      "invokes": (CLASS_WORD.search(r["text"]) or [None, None])[1]})
        if name in out:
            raise SystemExit(f"duplicate rune name {name} ({out[name]['id']} and {rid})")
        out[name] = r
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("d4data")
    ap.add_argument("--season", type=int, default=16)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    runes = build(a.d4data)
    bv = Path(a.d4data, "buildVersion.txt")
    doc = {
        "_note": "Every D4 rune, from the game's Item/Rune_* files via DiabloTools/d4data "
                 "(tools/runes_from_d4data.py). Ritual = condition that gains Offering (offering = gained per trigger); "
                 "Invocation = effect that spends Offering (offering = cost). A runeword is one Ritual + one Invocation "
                 "in the same item. role/family/needs are Sanctuary Architect's classification for ranking alternatives.",
        "patch": bv.read_text().strip() if bv.exists() else "",
        "season_number": a.season,
        "generated": dt.date.today().isoformat(),
        "source": "Diablo IV game data via DiabloTools/d4data (https://github.com/DiabloTools/d4data)",
        "runes": dict(sorted(runes.items())),
    }
    Path(a.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {a.out}: {sum(r['type'] == 'Ritual' for r in runes.values())} Ritual, "
          f"{sum(r['type'] == 'Invocation' for r in runes.values())} Invocation runes")


if __name__ == "__main__":
    main()
