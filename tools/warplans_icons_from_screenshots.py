#!/usr/bin/env python3
"""Cut War Plans node icons out of an in-game screenshot of one War Plans tab.

The game files hold each tree's layout but not its node art, so the art comes from
screenshots: one per tab, showing the whole tree. Give the pixel position of the tree's
root (the centre diamond) with --root; node positions follow from the game-data layout in
skill/assets/warplans.json. Every node's icon is cut, masked to the node shape and written
to skill/assets/icons/warplans/<node key>.webp (plus <tree>_root.webp for the centre).
Always check the --debug overlay before committing: every green ring must sit on a node.

    python tools/warplans_icons_from_screenshots.py helltide shot.png --root 430,140 --debug /tmp/fit.png

--scale is the screenshot's size relative to Syl's 2026-12-03 shots (1.0: same resolution
and UI scale; 1.5 for a 1.5x larger capture). The Tactics shot fits --root 428,590.

Then re-run tools/warplans_from_d4data.py (it links icons that exist) and render --all.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageStat

ROOT = Path(__file__).resolve().parent.parent
TREES = ROOT / "skill" / "assets" / "warplans.json"
OUT = ROOT / "skill" / "assets" / "icons" / "warplans"
SX, SY = 0.1257, 0.2365  # the scale warplans.json stores x/y in (see warplans_from_d4data.py)
SIZE = 56


def node_points(tree):
    """(index, node, game-ish x, y) relative to the root, in warplans.json units."""
    root = next(n for n in tree["nodes"] if n.get("t") == "root")
    return [(i, n, n["x"] - root["x"], n["y"] - root["y"]) for i, n in enumerate(tree["nodes"])
            if n.get("t") in ("node", "root")]


def cut(img, x, y, r, shape):
    S = 4
    c = img.crop((round(x - r), round(y - r), round(x + r), round(y + r))).resize((SIZE, SIZE), Image.LANCZOS)
    m = ImageStat.Stat(c.convert("L")).mean[0]
    if m < 70:  # untaken nodes are dimmed in game
        c = ImageEnhance.Brightness(c).enhance(min(2.2, 78 / max(m, 1)))
    mask = Image.new("L", (SIZE * S, SIZE * S), 0)
    d = ImageDraw.Draw(mask)
    if shape == "diamond":
        h = SIZE * S / 2
        d.polygon([(h, 0), (2 * h, h), (h, 2 * h), (0, h)], fill=255)
    else:
        d.ellipse([0, 0, SIZE * S - 1, SIZE * S - 1], fill=255)
    c = c.convert("RGBA")
    c.putalpha(mask.resize((SIZE, SIZE), Image.LANCZOS))
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tree", help="tree id: tactics, seasonal, helltide, nmd, pit, undercity, lair, hordes, whispers")
    ap.add_argument("screenshot")
    ap.add_argument("--root", required=True, help="x,y of the tree's centre diamond in screenshot pixels")
    ap.add_argument("--scale", type=float, default=1.0,
                    help="screenshot size relative to Syl's 2026-12-03 shots (1.0 = same resolution and UI scale)")
    ap.add_argument("--radius", type=float, default=None, help="icon radius in screenshot px (default: from the fit)")
    ap.add_argument("--debug", help="write an overlay of the fitted node spots here")
    a = ap.parse_args()
    tree = next(t for t in json.loads(TREES.read_text(encoding="utf-8"))["trees"] if t["id"] == a.tree)
    img = Image.open(a.screenshot).convert("RGB")
    pts = node_points(tree)
    rx, ry = map(float, a.root.split(","))
    kx = ky = a.scale
    r = a.radius or 24 * kx
    if a.debug:
        dbg = img.copy()
        dr = ImageDraw.Draw(dbg)
        for i, n, x, y in pts:
            X, Y = rx + x * kx, ry + y * ky
            dr.ellipse([X - r, Y - r, X + r, Y + r], outline=(0, 255, 0), width=2)
            dr.text((X + r, Y - r), n.get("n", "root")[:14], fill=(0, 255, 0))
        dbg.save(a.debug)
    code = {"tactics": "general", "seasonal": "seasonal_general", "nmd": "nightmaredungeons",
            "lair": "bosslair", "hordes": "infernalhordes"}.get(a.tree, a.tree)  # game tree code
    OUT.mkdir(parents=True, exist_ok=True)
    n_out = 0
    for i, n, x, y in pts:
        X, Y = rx + x * kx, ry + y * ky
        if n.get("t") == "root":
            name = f"{code}_root"
            ic = cut(img, X, Y, r * 0.95, "diamond")
        else:
            name = n["key"].lower()
            shape = n.get("shape") or ("diamond" if n.get("g") is not None else "circle")
            ic = cut(img, X, Y, r * (0.9 if shape == "diamond" else 1.0), shape)
        ic.save(OUT / f"{name}.webp", "WEBP", quality=88, method=6)
        n_out += 1
    print(f"{a.tree}: root at ({rx:.0f},{ry:.0f}), scale {kx:.3f}/{ky:.3f}, wrote {n_out} icons to {OUT}")


if __name__ == "__main__":
    main()
