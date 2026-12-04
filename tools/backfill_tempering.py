#!/usr/bin/env python3
"""Fill every gear slot of every gear stage with a temper ("Manual: Affix") and a masterwork
Capstone target, from a per-build temper plan, and rewrite stats.tempering / stats.masterworking
to match. One-off backfill for the guides written before per-slot tempering (Season 16).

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

PLANS = {
    # Poison-imbued Dance of Knives (meta): Damage over Time + Vulnerable, Etna's second element.
    "dok-poison": dict(ARMOUR, **{
        "Weapon 1": ["Elemental Surge — Night: Lucky Hit: Chance to Deal Poison Damage"],
        "Main Hand": ["Elemental Surge — Night: Lucky Hit: Chance to Deal Poison Damage"],
        "Weapon 2": ["Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice"],
        "Off-Hand": ["Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice"],
        "Ranged": ["Worldly Finesse: Damage Over Time"],
        "Weapon": ["Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice"],
        "Gloves": ["Worldly Finesse: Vulnerable Damage"],
        "Ring": ["Worldly Finesse: Damage Over Time"],
        "Amulet": ["Skillful Finesse: Imbuement Potency"],
    }),
    # AI Dance of Knives (Cutthroat crit + Vulnerable).
    "dok-crit": dict(ARMOUR, **{
        "Weapon": ["Agile Augments: Chance for Dance of Knives Projectiles to Cast Twice"],
        "Weapon (2H)": ["Worldly Destruction: Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Cutthroat Finesse: Cutthroat Critical Strike Chance"],
        "Ring": ["Worldly Finesse: Critical Strike Damage"],
        "Amulet": ["Worldly Finesse: Vulnerable Damage"],
    }),
    # Poison Flurry (bossing): Flurry hits twice, Imbuement Potency on jewellery.
    "flurry-poison": dict(ARMOUR, **{
        "Main Hand": ["Agile Augments: Chance for Flurry to Hit Twice"],
        "Off-Hand": ["Elemental Surge — Night: Lucky Hit: Chance to Deal Poison Damage"],
        "Ranged": ["Worldly Finesse: Damage Over Time"],
        "Weapon": ["Agile Augments: Chance for Flurry to Hit Twice"],
        "Gloves": ["Skillful Finesse: Imbuement Potency"],
        "Ring 1": ["Skillful Finesse: Imbuement Potency"],
        "Ring": ["Worldly Finesse: Damage Over Time"],
        "Amulet": ["Skillful Finesse: Imbuement Potency"],
    }),
    # Penetrating Shot (Marksman crit + Vulnerable).
    "penshot": dict(ARMOUR, **{
        "Weapon (2H)": ["Marksman Augments — Core: Chance for Penetrating Shot Projectiles to Cast Twice"],
        "Ranged": ["Marksman Augments — Core: Chance for Penetrating Shot Projectiles to Cast Twice"],
        "Weapon": ["Worldly Destruction: Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Marksman Finesse: Marksman Critical Strike Chance"],
        "Ring": ["Worldly Finesse: Critical Strike Damage"],
        "Amulet": ["Worldly Finesse: Vulnerable Damage"],
    }),
    # Whirlwind Barbarian (Vulnerable + crit, Berserking uptime).
    "whirlwind": dict(ARMOUR, **{
        "Weapon": ["Core Augments — Barbarian: Chance for Whirlwind to Deal Double Damage"],
        "Weapon (2H)": ["Worldly Destruction: Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Gloves": ["Worldly Finesse: Vulnerable Damage"],
        "Ring": ["Worldly Finesse: Critical Strike Damage"],
        "Amulet": ["Berserking Finesse: Damage While Berserking"],
    }),
    # Double Swing leveling (four-weapon Barbarian, resource-hungry).
    "double-swing": dict(ARMOUR, **{
        "Dual-Wield 1": ["Core Augments — Barbarian: Chance for Double Swing to Hit Twice"],
        "Dual-Wield 2": ["Berserking Augments: Double Swing Size"],
        "Two-Handed Bludgeoning": ["Worldly Destruction: Critical Strike Chance"],
        "Two-Handed Slashing": ["Worldly Destruction: Lucky Hit: Chance to Make Enemies Vulnerable"],
        "Pants": ["Worldly Endurance: Resistance to All Elements"],
        "Gloves": ["Worldly Finesse: Critical Strike Damage"],
        "Ring 1": ["Worldly Stability: Resource Generation"],
        "Ring": ["Berserking Finesse: Damage While Berserking"],
        "Amulet": ["Worldly Stability: Cooldown Reduction"],
    }),
    # Ball Lightning Sorcerer (Vulnerable + crit damage, cooldowns).
    "ball-lightning": dict(ARMOUR, **{
        "Weapon": ["Shock Augments — Surge: Chance for Ball Lightning Projectiles to Cast Twice"],
        "Offhand": ["Worldly Fortune: Lucky Hit Chance"],
        "Gloves": ["Worldly Finesse: Critical Strike Damage"],
        "Ring": ["Worldly Finesse: Vulnerable Damage"],
        "Amulet": ["Worldly Stability: Cooldown Reduction"],
    }),
    # Incinerate Sorcerer (Pyromancy, Vulnerable).
    "incinerate": dict(ARMOUR, **{
        "Weapon": ["Pyromancy Augments — Fiery: Chance for Incinerate to Deal Double Damage"],
        "Offhand": ["Sorcerer Innovation - Fiery: Incinerate Size"],
        "Gloves": ["Worldly Finesse: Vulnerable Damage"],
        "Ring": ["Worldly Finesse: Critical Strike Damage"],
        "Amulet": ["Elemental Finesse: Pyromancy Damage"],
    }),
    # Layout demo (Warlock, generic manuals only).
    "demo": dict(ARMOUR, **{
        "Weapon": ["Worldly Destruction: Critical Strike Chance"],
        "Gloves": ["Worldly Finesse: Critical Strike Damage"],
        "Ring": ["Worldly Finesse: Vulnerable Damage"],
        "Amulet": ["Worldly Stability: Cooldown Reduction"],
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
