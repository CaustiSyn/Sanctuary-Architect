# War Plans node icons

Cut from Syl's in-game screenshots of every War Plans tab (Season 16, patch 3.3.0):
War Plan Tactics and Tyrael's Boons on 2026-12-03, the seven activity trees (Helltide,
Nightmare Dungeons, The Pit, Undercity, Lair Bosses, Infernal Hordes, Tree of Whispers) on
2026-12-04. Each icon is the inside of one node, masked to its in-game shape (diamond for a
pick-one pair, circle otherwise); dim, untaken nodes were brightened to match. File names
are the node's game key from `skill/assets/warplans.json`, and `<tree>_root.webp` is the
tree's centre emblem (also the Tree of Whispers tab icon).

To recut for a new season: one screenshot per tab, then
`python tools/warplans_icons_from_screenshots.py <tree id> shot.png --root x,y --debug fit.png`
(check every green ring sits on a node), then `python tools/warplans_from_d4data.py <d4data>`
and `python skill/scripts/render_build.py --all .`.

(c) Blizzard Entertainment, Inc. Excluded from this repo's licence (see LICENSE).
