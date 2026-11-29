#!/usr/bin/env python3
"""Build skill/assets/paragon/<class>.json from a local d4data checkout.

d4data (https://github.com/DiabloTools/d4data) is the community's parse of the Diablo IV
game files. The game data itself belongs to Blizzard Entertainment; this script only
reads it and writes the board layouts in our own format (see skill/assets/paragon/README.md).

Usage:
    python tools/paragon_from_d4data.py /path/to/d4data [--out skill/assets/paragon]

Needs these d4data paths (a sparse checkout is enough):
    json/base/meta/{ParagonBoard,ParagonNode,ParagonThreshold,Power/Paragon_*}
    json/base/meta/GameBalance/AttributeFormulas.gam.json
    json/enUS_Text/meta/StringList/{ParagonBoard_*,ParagonNode_*,Power_Paragon_*,AttributeDescriptions}
"""
import argparse
import datetime as dt
import json
import re
import string
import sys
from pathlib import Path

CLASSES = {  # d4data board prefix -> our class name
    "Barb": "Barbarian", "Druid": "Druid", "Necro": "Necromancer", "Paladin": "Paladin",
    "Rogue": "Rogue", "Sorc": "Sorcerer", "Spirit": "Spiritborn", "Warlock": "Warlock",
}
CORE = {"Strength_Core": "S", "Dexterity_Core": "D", "Intelligence_Core": "I", "Willpower_Core": "W"}
# Damage-type order used by the game's attribute parameters.
DAMAGE_TYPES = {0: "Physical", 1: "Fire", 2: "Lightning", 3: "Cold", 4: "Poison", 5: "Shadow"}
RARITY = {0: "normal", 1: "magic", 2: "magic", 3: "rare", 4: "legendary"}
LEGEND_CHARS = [c for c in string.ascii_lowercase + string.ascii_uppercase + string.digits + "!$%&*+=?@^~"
                if c not in "SDIWOEGL"]


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class D4:
    def __init__(self, root):
        self.j = Path(root) / "json"
        self.meta = self.j / "base" / "meta"
        self.stl_dir = self.j / "enUS_Text" / "meta" / "StringList"
        self.build = (Path(root) / "buildVersion.txt").read_text().strip() if (Path(root) / "buildVersion.txt").exists() else ""
        f = load(self.meta / "GameBalance" / "AttributeFormulas.gam.json")
        self.formulas = {e["tHeader"]["szName"]: e["arRanges"][0]["tFormula"]["value"]
                         for e in f["ptData"][0]["tEntries"] if e.get("arRanges")}
        self.attr_desc = self.stl("AttributeDescriptions") or {}

    def stl(self, name):
        p = self.stl_dir / f"{name}.stl.json"
        if not p.exists():
            return None
        return {s["szLabel"]: s["szText"] for s in load(p)["arStrings"]}

    def node(self, name):
        return load(self.meta / "ParagonNode" / f"{name}.pgn.json")


def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return int(x) if x == int(x) else round(x, 4)


def clean(s):
    s = re.sub(r"\{/?(?:c|u)(?:_[^}]*)?\}", "", s)
    s = re.sub(r"\{icon:[^}]*\}", "", s)
    return re.sub(r"[ \t]+", " ", s.replace("\r", "")).strip()


def fmt_value(val, spec):
    """Format a resolved number with a D4 format spec such as %+, %, %x, 1%, ~."""
    spec = spec or ""
    if "%" in spec:
        out = f"{round(val, 2):g}%"
        if "+" in spec:
            out = "+" + out
        if "x" in spec:
            out = "\u00d7" + out
        return out
    return f"{round(val, 2):g}"


def fill(template, values):
    """Fill [expr|spec|] placeholders and bare {SF_n}/{VALUE} tokens; unknown values become '#'."""
    def evaluate(expr):
        e = expr
        for k, v in values.items():
            e = e.replace("{" + k + "}", k)
        for k, v in sorted(values.items(), key=lambda kv: -len(kv[0])):
            e = re.sub(r"\b" + k + r"\b", "(" + (repr(v) if v is not None else "None") + ")", e)
        if "None" in e or "{" in e or re.search(r"[A-Za-z_]", e.replace("None", "")):
            return None
        try:
            return eval(e, {"__builtins__": {}})
        except Exception:
            return None

    def rep(m):
        parts = m.group(1).split("|")
        expr, spec = parts[0], "".join(parts[1:])
        v = evaluate(expr)
        if v is None:
            return "#" + ("%" if "%" in spec else "")
        return fmt_value(v, spec)
    out = re.sub(r"\[([^\[\]]*(?:\{|SF_|VALUE|\|)[^\[\]]*)\]", rep, template)
    return re.sub(r"\{(SF_\d+|VALUE\d*)\}", lambda m: (fmt_value(values[m.group(1)], "") if values.get(m.group(1)) is not None else "#"), out)


def attr_text(d4, a):
    name = a["__eAttribute_name__"]
    tmpl = d4.attr_desc.get(name) or name.replace("_", " ")
    g = a.get("gbidFormula") or {}
    val = num(d4.formulas.get(g.get("name"), "")) if g else num((a.get("szAttributeFormula") or {}).get("value"))
    if val is not None and val == 0 and not g:
        val = None
    p = a.get("nParam", -1)
    if "{VALUE1}" in tmpl:
        tmpl = tmpl.replace("{VALUE1}", DAMAGE_TYPES.get(p, "Elemental") if p is not None and p >= 0 else "Elemental")
    out = clean(fill(tmpl, {"VALUE": val})).lstrip()
    if re.match(r"^[#\d]", out):
        out = "+" + out
    return out


def class_index(d4, prefix):
    """Index of a class in a threshold's arUsableByClass vector, from that class's own threshold files."""
    tag = {"Barb": "Barb_", "Sorc": "Sorc_", "Necro": "Necro_", "Spirit": "Spiritborn_"}.get(prefix, prefix + "_")
    files = sorted((d4.meta / "ParagonThreshold").glob(tag + "*.pth.json"))
    vecs = [load(f)["arUsableByClass"] for f in files]
    if not vecs:
        return None
    common = [all(v[i] for v in vecs) for i in range(len(vecs[0]))]
    return common.index(True) if sum(common) == 1 else None


def threshold_text(d4, node, cidx):
    sels = node.get("arThresholdSelector") or []
    for s in sels:
        t = load(d4.meta / "ParagonThreshold" / (s["name"] + ".pth.json"))
        if cidx is not None and not t["arUsableByClass"][cidx]:
            continue
        parts = []
        for e in t["ptThresholds"]:
            stat = e["tThresholdAttribute"]["__eAttribute_name__"].replace("_Total", "")
            f = e["tThresholdValueFormula"]["value"]
            m = re.match(r"\s*([\d.]+)\s*\+\s*\(\s*([\d.]+)\s*\*\s*ParagonBoardEquipIndex\s*\)", f)
            parts.append(f"{m.group(1)} {stat} (+{m.group(2)} per board after the first)" if m else f"{stat}: {f}")
        return " and ".join(parts)
    return ""


def legendary(d4, node):
    p = node.get("snoPassivePower") or {}
    s = d4.stl("Power_" + p.get("name", "")) or {}
    pw_file = d4.meta / "Power" / (p.get("name", "") + ".pow.json")
    sf = {}
    if pw_file.exists():
        for i, f in enumerate(load(pw_file).get("ptScriptFormulas") or []):
            sf[f"SF_{i}"] = num(f["tFormula"]["value"])
    desc = (s.get("desc") or "").split("\r\n\r\nCurrent")[0]
    return s.get("name", ""), clean(fill(desc, sf))


def node_entry(d4, name, cidx):
    n = d4.node(name)
    rar = RARITY.get(n.get("eRarityOverride"), "magic")
    if rar == "legendary" or n.get("snoPassivePower"):
        title, text = legendary(d4, n)
        return {"t": "legendary", "n": title or name, "x": text}
    attrs = n.get("ptAttributes") or []
    lines = [attr_text(d4, a) for a in attrs]
    bonus = set(n.get("ptBonusAttributeIndices") or [])
    base = [l for i, l in enumerate(lines) if i not in bonus]
    extra = [l for i, l in enumerate(lines) if i in bonus]
    title = (d4.stl("ParagonNode_" + name) or {}).get("Name") or (base[0] if base else name)
    text = "; ".join(base)
    if extra:
        th = threshold_text(d4, n, cidx)
        text += ("; " if text else "") + "bonus " + "; ".join(extra) + (f" with {th}" if th else "")
    return {"t": rar, "n": clean(title), "x": text}


def board(d4, path, cidx):
    b = load(path)
    w = b["nWidth"]
    ents = b["arEntries"]
    rows = len(ents) // w
    legend, codes, cells = {}, {}, []
    for r in range(rows):
        line = ""
        for c in range(w):
            e = ents[r * w + c]
            if not e:
                line += "."
                continue
            name = e["name"]
            n = d4.node(name)
            attrs = n.get("ptAttributes") or []
            if "Start" in name and not attrs:
                ch = "O"
            elif n.get("bIsGate"):
                ch = "E"
            elif n.get("bHasSocket"):
                ch = "G"
            elif name.startswith("Generic_Normal") and len(attrs) == 1 and attrs[0]["__eAttribute_name__"] in CORE:
                ch = CORE[attrs[0]["__eAttribute_name__"]]
            elif name in codes:
                ch = codes[name]
            else:
                ch = LEGEND_CHARS[len(codes)]
                codes[name] = ch
                legend[ch] = node_entry(d4, name, cidx)
                if legend[ch]["t"] == "legendary":
                    legend[ch]["t"] = "legendary"
            line += ch
        cells.append(line)
    return cells, legend


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("d4data")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "skill" / "assets" / "paragon"))
    ap.add_argument("--season", type=int, default=None)
    ap.add_argument("--patch", default=None)
    a = ap.parse_args()
    d4 = D4(a.d4data)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    for prefix, cls in CLASSES.items():
        files = sorted((d4.meta / "ParagonBoard").glob(f"Paragon_{prefix}_*.pbd.json"))
        if not files:
            print(f"WARN : no boards for {cls}", file=sys.stderr)
            continue
        cidx = class_index(d4, prefix)
        boards = {}
        for f in files:
            stem = f.name.split(".")[0]
            title = (d4.stl("ParagonBoard_" + stem) or {}).get("Name") or stem
            if title == "Start":
                title = "Starting Board"
            cells, legend = board(d4, f, cidx)
            boards[title] = {"cells": cells, "legend": legend, "d4data_id": stem}
        doc = {
            "class": cls,
            "patch": a.patch or d4.build,
            "season_number": a.season,
            "verified": today,
            "source": "Diablo IV game data via DiabloTools/d4data (https://github.com/DiabloTools/d4data)",
            "copyright": "Board layouts, node names and descriptions are game data (c) Blizzard Entertainment, Inc. "
                         "Not covered by the Sanctuary Architect licence.",
            "values_note": "'#' marks a value the game computes from a server-side power budget that is not in the game files.",
            "boards": boards,
        }
        p = out / f"{cls.lower()}.json"
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"OK   : {p} ({len(boards)} boards)")


if __name__ == "__main__":
    main()
