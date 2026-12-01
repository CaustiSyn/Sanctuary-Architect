# Skill tree layouts

One file per class (`sorcerer.json`, ...): the in-game skill tree as it is in the current patch.
Each node has its position, its kind (`hub` cluster, `skill`, `gate` branch, `mod` modifier or
variant), the level it opens at (`req`, the highest gate on its path), its exclusive group (`g`,
one pick per group) and, for skills and modifiers, the name and tooltip. `rank_cap` is the skill
rank cap at each character level and `max_level` the level cap, both from the game's
experience table. `points` holds the point rules the guide pages use; point income is our
assumption, since the game files do not list it.

Guides never store tree positions. At render time `skill/scripts/skilltree_plan.py` reads a
guide's `skills.allocation` (and `skills.level_plan` / `skills.tree_plan` when present) and
places every point on this tree, level by level.

**Source.** Generated from the Diablo IV game files as parsed by the community project
[DiabloTools/d4data](https://github.com/DiabloTools/d4data) with
`python tools/skilltree_from_d4data.py /path/to/d4data` (the sparse checkout it needs is in the
script's docstring). Re-run it each season, then `python skill/scripts/render_build.py --all .`.

**Copyright.** Layouts, names and tooltips are Blizzard Entertainment's game data. They are
credited, and they are excluded from the Sanctuary Architect licence. Nothing here is copied
from a third-party planner.
