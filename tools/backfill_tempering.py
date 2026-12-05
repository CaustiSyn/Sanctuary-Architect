#!/usr/bin/env python3
"""Fill every gear slot of every gear stage with a temper ("Manual: Affix") and a masterwork
Capstone target, from a per-build temper plan, and rewrite stats.tempering / stats.masterworking
to match. One-off backfill for the guides written before per-slot tempering (Season 16).

Weapon/gloves/ring/amulet picks are in-game lines from data/gamedata/tempering_ingame.json
(Syl's screenshots); armour/boots/off-hand picks stay game-data "Manual: Affix" until verified.

Each plan maps a slot (exact guide slot label first, then the slot type: Weapon, Offhand, Helm,
Chest, Pants, Gloves, Boots, Amulet, Ring) to an ordered list of wanted tempers; the first one
that exists for the class and fits the slot wins (skill/scripts/tempering.py checks it against
data/gamedata/tempering.json, the game's temper manuals).

Usage: python tools/backfill_tempering.py [guide.json ...]   (default: every guide)
Then re-render: python skill/scripts/render_build.py --all
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import gear_stages  # noqa: E402
import tempering  # noqa: E402

LIFE = ["Worldly Endurance: Maximum Life"]
MS = ["Natural Motion: Movement Speed"]
ARMOUR = {"Helm": LIFE, "Chest": LIFE, "Pants": LIFE, "Boots": MS}

# Weapon, gloves, ring and amulet tempers are in-game lines from Syl's screenshots
# (data/gamedata/tempering_ingame.json). There are no per-skill tempers in game: the old
# "Chance for <skill> Projectiles to Cast Twice" / "Hit Twice" / "Double Damage" / "Size" picks are
# replaced by the Offensive line for the skill's tag or damage type.
PLANS = {
    # Poison-imbued Dance of Knives (meta): Damage over Time + Vulnerable, Imbued poison.
    "dok-poison": dict(ARMOUR, **{
        "Weapon 1": ["Lucky Hit: Chance to Deal Poisoning Damage"],
        "Main Hand": ["Lucky Hit: Chance to Deal Poisoning Damage"],
        "Weapon 2": ["Imbued Damage"],
        "Off-Hand": ["Imbued Damage"],
        "Ranged": ["Damage Over Time"],
        "Weapon": ["Imbued Damage"],
        "Gloves": ["Vulnerable Damage"],
        "Ring": ["Damage Over Time"],
        "Amulet": ["Imbuement Potency"],
    }),
    # AI Dance of Knives (Cutthroat crit + Vulnerable). DoK is a Cutthroat skill.
    "dok-crit": dict(ARMOUR, **{
        "Weapon": ["Cutthroat Damage"],
        "Weapon (2H)": ["Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Critical Strike Damage"],
        "Ring": ["Critical Strike Damage"],
        "Amulet": ["Vulnerable Damage"],
    }),
    # Poison Flurry (bossing): Imbued poison, Imbuement Potency on jewellery.
    "flurry-poison": dict(ARMOUR, **{
        "Main Hand": ["Imbued Damage"],
        "Off-Hand": ["Lucky Hit: Chance to Deal Poisoning Damage"],
        "Ranged": ["Damage Over Time"],
        "Weapon": ["Imbued Damage"],
        "Gloves": ["Imbuement Potency"],
        "Ring 1": ["Imbuement Potency"],
        "Ring": ["Damage Over Time"],
        "Amulet": ["Imbuement Potency"],
    }),
    # Penetrating Shot (Marksman crit + Vulnerable).
    "penshot": dict(ARMOUR, **{
        "Weapon (2H)": ["Marksman Damage"],
        "Ranged": ["Marksman Damage"],
        "Weapon": ["Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Damage to Distant Enemies"],
        "Ring": ["Critical Strike Damage"],
        "Amulet": ["Vulnerable Damage"],
    }),
    # Whirlwind Barbarian (Vulnerable + crit, physical, in melee range).
    "whirlwind": dict(ARMOUR, **{
        "Weapon": ["Damage to Close Enemies"],
        "Weapon (2H)": ["Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Vulnerable Damage"],
        "Ring": ["Critical Strike Damage"],
        "Amulet": ["Physical Damage"],
    }),
    # Double Swing leveling (four-weapon Barbarian, resource-hungry).
    "double-swing": dict(ARMOUR, **{
        "Dual-Wield 1": ["Physical Damage"],
        "Dual-Wield 2": ["Damage to Close Enemies"],
        "Two-Handed Bludgeoning": ["Critical Strike Chance"],
        "Two-Handed Slashing": ["Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Pants": ["Worldly Endurance: Resistance to All Elements"],
        "Gloves": ["Critical Strike Damage"],
        "Ring 1": ["Worldly Stability: Resource Generation"],
        "Ring": ["Physical Damage"],
        "Amulet": ["Damage to Close Enemies"],
    }),
    # Ball Lightning Sorcerer (Vulnerable + crit damage, cooldowns).
    "ball-lightning": dict(ARMOUR, **{
        "Weapon": ["Lightning Damage"],
        "Offhand": ["Worldly Fortune: Lucky Hit Chance"],
        "Gloves": ["Critical Strike Damage"],
        "Ring": ["Vulnerable Damage"],
        "Amulet": ["Lightning Damage"],
    }),
    # Incinerate Sorcerer (fire, Vulnerable).
    "incinerate": dict(ARMOUR, **{
        "Weapon": ["Fire Damage"],
        "Offhand": ["Worldly Fortune: Lucky Hit Chance"],
        "Gloves": ["Vulnerable Damage"],
        "Ring": ["Critical Strike Damage"],
        "Amulet": ["Fire Damage"],
    }),
    # Layout demo (Warlock, generic tempers only).
    "demo": dict(ARMOUR, **{
        "Weapon": ["Critical Strike Chance"],
        "Gloves": ["Critical Strike Damage"],
        "Ring": ["Vulnerable Damage"],
        "Amulet": ["Damage"],
    }),
}

GUIDE_PLAN = {
    "barbarian/double-swing-barbarian-leveling": "double-swing",
    "barbarian/whirlwind-barbarian-ai-leveling": "whirlwind",
    "barbarian/whirlwind-barbarian-ai-overall": "whirlwind",
    "rogue/dance-of-knives-rogue-leveling-bossing": "dok-poison",
    "rogue/dance-of-knives-rogue-leveling-meta": "dok-poison",
    "rogue/dance-of-knives-rogue-leveling": "dok-crit",
    "rogue/dance-of-knives-rogue-overall-meta": "dok-poison",
    "rogue/dance-of-knives-rogue-overall": "dok-crit",
    "rogue/penetrating-shot-rogue-ai-overall": "penshot",
    "rogue/poison-flurry-rogue-bossing": "flurry-poison",
    "sorcerer/ball-lightning-sorcerer-overall": "ball-lightning",
    "sorcerer/incinerate-sorcerer-ai-push": "incinerate",
    "warlock/demo-layout-preview-endgame": "demo",
    "warlock/demo-layout-preview-leveling": "demo",
}
NO_MASTERWORK = {("leveling", "starter"), ("leveling", "legendary")}


def wants(plan, cls, slot):
    t = tempering.slot_type(slot, cls)
    base = re.sub(r"\s*\d+$", "", slot or "").strip()
    return plan.get(slot) or plan.get(base) or plan.get(t) or []


def fill_slot(s, plan, cls, kind, key):
    if not tempering.slot_type(s.get("slot"), cls):
        s.pop("temper", None)
        s.pop("masterwork", None)
        return
    t = tempering.pick(cls, s.get("slot"), wants(plan, cls, s.get("slot")))
    if not t:
        raise SystemExit(f"no valid temper for {cls} {s.get('slot')}: {wants(plan, cls, s.get('slot'))}")
    s["temper"] = t
    if (kind, key) in NO_MASTERWORK:
        s.pop("masterwork", None)
    else:
        old = re.sub(r"^Crit\s+(?!Strike)", "", s.get("masterwork") or "")
        r = tempering.resolve(cls, s.get("slot"), t)
        exact = {tempering._norm(a) for a in s.get("affixes") or []} | {tempering._norm(r.get("affix"))}
        keep = old and tempering._norm(old) in exact  # researched target that names a real affix: keep it
        mw = old if keep else tempering.masterwork_target(s, cls, r.get("affix"))
        if mw:
            s["masterwork"] = mw


def main(paths):
    for p in paths:
        d = json.loads(p.read_text(encoding="utf-8"))
        gid = f"{p.parent.name}/{p.stem}"
        plan = PLANS[GUIDE_PLAN[gid]]
        cls = d["meta"]["class"]
        kind = gear_stages.kind(d)
        main_key = gear_stages.MAIN_STAGE[kind]
        g = d["gear"]
        for s in g.get("slots") or []:
            fill_slot(s, plan, cls, kind, main_key)
        for st in g.get("stages") or []:
            for s in st.get("slots") or []:
                fill_slot(s, plan, cls, kind, st["key"])
        final = gear_stages.stage_slots(d, g["stages"][-1]) if g.get("stages") else g.get("slots") or []
        stats = d.setdefault("stats", {})
        stats["tempering"] = tempering.stats_rows(final, cls)
        if tempering.masterworking_text(final):
            stats["masterworking"] = tempering.masterworking_text(final)
        p.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("OK  ", gid, GUIDE_PLAN[gid])


if __name__ == "__main__":
    args = [Path(a) for a in sys.argv[1:]] or sorted(p for p in (ROOT / "guides").glob("*/*.json"))
    main(args)
