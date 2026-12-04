#!/usr/bin/env python3
"""Level-by-level skill tree plan for a guide, on the real in-game tree.

The tree layout lives in assets/skilltree/<class>.json (generated from game data by
tools/skilltree_from_d4data.py). A guide says which skills and modifiers it takes in
skills.allocation (and, for leveling guides, optionally in skills.level_plan). This module
turns that into one entry per skill point, with the level it is spent at and the tree node it
goes into, so the guide page can light the tree up for any character level.

Rules (see `points` in the tree file): one point per level from level 2; unlocking a skill and
each modifier node cost one point; a node can only be taken once the character level reaches
its gate (the cluster, the branch and the node's own level, whichever is highest); one pick per
exclusive group (one of each modifier pair, one variant, one Ultimate).

Skill ranks: a point can also go into a skill that is already unlocked, up to its rank (the unlock
is rank 1). A skill's target rank comes from allocation `points` ("15", "max", "1-3", "1 each";
"1+" or "rest" means spare points only, after every other skill is topped up; a skill taken
with no `points` also takes spare points) and is held to the
character level's rank cap (`rank_cap` in the tree file) and the skill's max rank. Rank points
only use points the unlocks and modifiers do not need, so those keep their levels; every spare
point goes into the first skill in allocation order that is not yet topped up. Removing a skill
refunds its ranks too.

Order: the guide's skills in allocation order. The first two skills are unlocked first (the
generator and the main skill on a leveling guide; the two most important skills otherwise),
then each skill's modifiers as soon as their gates open, then the remaining skills.

Respecs: a point can be refunded at a later level (it shows red on the page, the new pick green).
They come from swap text in allocation modifiers ("Variant: Flurry (15), swapped to Slice and Dice
at 32"), allocation `until_level` (drop the skill and its modifiers) and `from_level` (not before),
skills.respecs ([{level, skill, remove, add, note}]) and level_plan rows with action "remove".
Refunded points are spent again at once, on the respec's new picks first. On a Leveling guide the
level_plan comes first and its levels are the earliest level of each pick.

A guide can override all of this with skills.tree_plan ([{level, skill, pick, action}]), which is
used as written (only resolved to tree nodes).

Usage:
    python skilltree_plan.py guide.json        # print the plan and any names that did not match
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREE_DIR = ROOT / "assets" / "skilltree"


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower().replace("’", "'"))


def strip_tokens(s):
    return re.sub(r"\{[a-z]:([^{}]+)\}", r"\1", str(s or ""))


def load_tree(cls):
    f = TREE_DIR / f"{re.sub(r'[^a-z0-9]+', '-', str(cls).lower()).strip('-')}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def mod_names(text):
    """'Fortify (6) / Fury Cost Reduction (10) / Variant: Flurry (15), swapped ...' -> names."""
    out = []
    for part in re.split(r"\s*/\s*|\s*;\s*|\s+\+\s+", strip_tokens(text)):
        part = re.split(r",| then | swapped | or ", part)[0]
        part = re.sub(r"\(.*?\)", "", part)
        part = re.sub(r"^\s*(variant|modifier|upgrade|mod)\s*:\s*", "", part, flags=re.I)
        part = part.strip(" .-")
        if part:
            out.append(part)
    return out


class Tree:
    def __init__(self, data):
        self.d = data
        self.nodes = data["nodes"]
        self.skills = {norm(n["n"]): i for i, n in enumerate(self.nodes) if n["t"] == "skill"}

    def skill(self, name):
        k = norm(strip_tokens(name))
        if k in self.skills:
            return self.skills[k]
        for key, i in self.skills.items():  # "Rallying Cry" vs "Rallying Cry (Booming)"
            if key and (k.startswith(key) or key.startswith(k)) and min(len(k), len(key)) >= 4:
                return i
        return None

    def mods_of(self, si):
        name = self.nodes[si]["n"]
        return [i for i, n in enumerate(self.nodes) if n["t"] == "mod" and n.get("skill") == name]

    def mod(self, si, name):
        k = norm(name)
        cands = self.mods_of(si)
        for i in cands:
            if norm(self.nodes[i]["n"]) == k:
                return i
        sk = norm(self.nodes[si]["n"])
        for i in cands:  # "Enhanced Ground Stomp" -> "Ground Stomp" mod names drop the skill
            nn = norm(self.nodes[i]["n"])
            if nn and (nn in k or k in nn) and min(len(nn), len(k)) >= 4:
                return i
            if k.replace(sk, "") and norm(self.nodes[i]["n"]).replace(sk, "") == k.replace(sk, ""):
                return i
        return None


SWAP_RE = re.compile(
    r"(?:,|;|\bthen\b|\bswap(?:ped)?\b|\brespec(?:ced)?\b|\breplaced?\b)\s*"
    r"(?:(?:to|for|into|with|by)\s+)?(?:variant\s*:\s*|modifier\s*:\s*)?"
    r"([A-Za-z][A-Za-z'’ &-]*?)\s*(?:\(\s*(?:level\s*|lvl\s*|at\s*)?(\d+)\s*\)|\bat\s+(?:level\s+)?(\d+))", re.I)


def mod_specs(text):
    """Modifier text -> [(name, [(swap_to, level), ...])].

    'Variant: Flurry (15), swapped to Slice and Dice at 32' -> [('Flurry', [('Slice and Dice', 32)])]
    'Variant: Echo (16), Primer (34)'                       -> [('Echo', [('Primer', 34)])]
    A later name only counts as a swap when it carries a level; 'X or Y' stays a note."""
    out = []
    for part in re.split(r"\s*/\s*|\s*;\s*|\s+\+\s+", strip_tokens(text)):
        names = mod_names(part)
        if not names:
            continue
        head = re.split(r",| then | swapped | swap | respec | replaced | or ", part, maxsplit=1)
        rest = part[len(head[0]):] if len(head) > 1 else ""
        swaps = []
        for m in SWAP_RE.finditer(rest):
            nm = re.sub(r"^\s*(?:(?:swapped|swap|respecced|respec|replaced|replace|then)\s+)?(?:(?:to|for|into|with|by)\s+)?(?:variant\s*:\s*|modifier\s*:\s*)?",
                        "", m.group(1), flags=re.I).strip(" .-")
            if nm and not re.fullmatch(r"(?i)level|lvl|it|them", nm):
                swaps.append((nm, int(m.group(2) or m.group(3))))
        out.append((names[0], swaps))
    return out


REMOVE_RE = re.compile(r"^\s*(?:remove|respec(?:\s+out)?|drop|refund)\b\s*:?\s*", re.I)
UNLOCK_RE = re.compile(r"(?i)^\s*(unlock|rank|skill|$)")


def _pick_node(T, si, pick):
    """A pick string on skill si ('Unlock', 'Modifier: X', 'Variant: X', 'X') -> node index or None."""
    pick = strip_tokens(pick or "")
    if UNLOCK_RE.match(pick):
        return si
    names = mod_names(pick)
    return T.mod(si, names[0]) if names else None


def _as_list(v):
    return v if isinstance(v, list) else ([] if v in (None, "") else [v])


def _targets(guide, T):
    """What to take and when.

    Returns (targets, gates, events, missing):
      targets  [(skill node, [mod nodes])] in priority order
      gates    {node: earliest level} from level_plan levels and allocation `from_level`
      events   {level: [("remove" | "add", node, note)]}: respecs (swaps, removals, late adds)
      missing  names that did not match the tree
    """
    s = guide.get("skills") or {}
    seen, out, missing = set(), [], []
    gates, events, by_skill = {}, {}, {}

    def gate(ni, lv, hard=False):
        """level_plan levels: the earliest row wins; allocation from_level: always applies."""
        if lv:
            lv = int(lv)
            gates[ni] = max(gates.get(ni, 0), lv) if hard else min(gates.get(ni, lv), lv)

    def event(lv, kind, ni, note=""):
        events.setdefault(int(lv), []).append((kind, ni, note))

    def need_skill(sk):
        si = T.skill(sk) if sk else None
        if si is None:
            if sk:
                missing.append(f"skill '{strip_tokens(sk)}'")
            return None
        if si not in seen:
            seen.add(si)
            by_skill[si] = []
            out.append(si)
        return si

    alloc = [("alloc", a) for a in s.get("allocation") or []]
    bar = [("bar", b) for b in s.get("bar") or []]
    lplan = [("plan", p) for p in s.get("level_plan") or []]
    leveling = str((guide.get("meta") or {}).get("purpose") or "").lower() == "leveling"
    rows = (lplan + alloc + bar) if (leveling and lplan) else (alloc + bar + lplan)

    for kind, r in rows:
        if kind == "bar":
            need_skill(r.get("name"))
            continue
        if kind == "plan":
            pick = strip_tokens(r.get("pick") or "")
            removing = str(r.get("action") or "").lower() == "remove" or bool(REMOVE_RE.match(pick))
            if removing:
                si = T.skill(r.get("skill"))
                ni = _pick_node(T, si, REMOVE_RE.sub("", pick)) if si is not None else None
                if ni is None:
                    missing.append(f"'{pick}' ({strip_tokens(r.get('skill'))}) is not on the current tree")
                else:
                    event(r.get("level") or 1, "remove", ni, r.get("note") or "")
                continue
            si = need_skill(r.get("skill"))
            if si is None:
                continue
            ni = _pick_node(T, si, pick)
            if ni is None:
                missing.append(f"'{pick}' ({T.nodes[si]['n']}) is not on the current tree")
                continue
            if ni != si and ni not in by_skill[si]:
                by_skill[si].append(ni)
            gate(ni, r.get("level"))
            continue
        si = need_skill(r.get("skill"))
        if si is None:
            continue
        lo, until = r.get("from_level"), r.get("until_level")
        if lo:
            gate(si, lo, True)
        for name, swaps in mod_specs(r.get("modifiers") or r.get("upgrades") or ""):
            mi = T.mod(si, name)
            if mi is None:
                missing.append(f"'{name}' ({T.nodes[si]['n']}) is not on the current tree")
                continue
            if mi not in by_skill[si]:
                by_skill[si].append(mi)
            if lo:
                gate(mi, lo, True)
            prev = mi
            for to, lv in swaps:
                ti = T.mod(si, to)
                if ti is None:
                    missing.append(f"'{to}' ({T.nodes[si]['n']}) is not on the current tree")
                    continue
                note = f"Respec: {T.nodes[prev]['n']} → {T.nodes[ti]['n']}"
                event(lv, "remove", prev, note)
                event(lv, "add", ti, note)
                prev = ti
        if until:
            event(until, "remove", si, r.get("note") or f"Respec out of {T.nodes[si]['n']}")

    for r in s.get("respecs") or []:  # [{level, skill, remove, add, note}]
        si = T.skill(r.get("skill"))
        if si is None:
            missing.append(f"skill '{strip_tokens(r.get('skill'))}'")
            continue
        note = r.get("note") or ""
        for pk in _as_list(r.get("remove")):
            ni = _pick_node(T, si, pk)
            if ni is None:
                missing.append(f"'{pk}' ({T.nodes[si]['n']}) is not on the current tree")
            else:
                event(r.get("level") or 1, "remove", ni, note)
        for pk in _as_list(r.get("add")):
            ni = _pick_node(T, si, pk)
            if ni is None:
                missing.append(f"'{pk}' ({T.nodes[si]['n']}) is not on the current tree")
            else:
                if ni != si:  # the skill itself must be unlocked first
                    event(r.get("level") or 1, "add", si, note)
                event(r.get("level") or 1, "add", ni, note)
    for lv in events:  # removals first, so the refunded points pay for the adds
        events[lv].sort(key=lambda e: e[0] != "remove")
    return [(si, by_skill[si]) for si in out], gates, events, missing


RANK_RE = re.compile(r"(?i)^\s*rank\b")


def _rank_target(points, top):
    """Allocation `points` text -> (target rank, spare_only).

    '15' -> 15, 'max' -> top, '1-3 (levels 1-2)' -> 3, '1 each' -> 1, '1+' / 'rest' -> top, spare only."""
    txt = re.sub(r"\(.*?\)", "", strip_tokens(points)).strip().lower()
    if not txt:
        return None
    if re.search(r"\b(max|all|full)\b", txt):
        return top, False
    if re.search(r"\+|\brest\b|\bremaining\b|\bspare\b", txt):
        return top, True
    nums = [int(x) for x in re.findall(r"\d+", txt)]
    return (min(max(nums), top), False) if nums else None


def _rank_targets(guide, T):
    """[(skill node, target rank)] in the order spare points go: allocation order, then the
    level_plan's main skill(s), then the spare-only ("1+", "rest") skills, then skills taken with
    no rank given (allocation rows without `points`, bar and level_plan skills), so a point is
    never left unspent while some skill on the tree can still rank up."""
    s = guide.get("skills") or {}
    first, spare, rest, seen = [], [], [], set()

    def top(si):
        return int(T.nodes[si].get("max") or 1)

    for r in s.get("allocation") or []:
        si = T.skill(r.get("skill"))
        if si is None or si in seen:
            continue
        seen.add(si)
        tgt = _rank_target(r.get("points"), top(si))
        if tgt is None:  # no rank given: spare points only
            rest.append((si, top(si)))
        elif tgt[0] > 1:
            (spare if tgt[1] else first).append((si, tgt[0]))
    for r in s.get("level_plan") or []:  # leveling main skills that the allocation does not list
        si = T.skill(r.get("skill"))
        if si is None or si in seen or "main" not in str(r.get("note") or "").lower():
            continue
        seen.add(si)
        first.append((si, top(si)))
    for r in (s.get("bar") or []) + (s.get("level_plan") or []):  # other skills taken: spare points only
        si = T.skill(r.get("name") or r.get("skill"))
        if si is None or si in seen:
            continue
        seen.add(si)
        rest.append((si, top(si)))
    return first + spare + rest


def _add_ranks(entries, guide, T, tree_data, first, per, max_level):
    """Spend the points the unlocks and modifiers leave over on skill ranks (see the module notes).
    A rank point is only spent when every later level still has the points its own picks need."""
    targets = _rank_targets(guide, T)
    if not targets:
        return entries
    caps = tree_data.get("rank_cap") or []
    by_level, step = {}, {}
    for e in entries:
        by_level.setdefault(e["level"], []).append(e)
        step[e["level"]] = step.get(e["level"], 0) + (-1 if e.get("action") == "remove" else 1)
    slack, used = {}, 0
    for lv in range(first, max_level + 1):
        used += step.get(lv, 0)
        slack[lv] = (lv - first + 1) * per - used
    future = {}
    low = None
    for lv in range(max_level, first - 1, -1):
        low = slack[lv] if low is None else min(low, slack[lv])
        future[lv] = low
    out = [e for e in entries if e["level"] < first]
    rank, held = {}, 0  # rank: skill node -> current rank; held: rank points in use
    for lv in range(first, max_level + 1):
        for e in by_level.get(lv, []):
            ni = e["node"]
            if T.nodes[ni]["t"] == "skill":
                if e.get("action") == "remove":
                    r = rank.pop(ni, 1)
                    if r > 1:
                        held -= r - 1
                        out.append({"level": lv, "node": ni, "skill": T.nodes[ni]["n"], "action": "remove",
                                    "pick": f"Remove rank{'s 2-' if r > 2 else ' '}{r}", "ranks": r - 1, **({"note": e["note"]} if e.get("note") else {})})
                else:
                    rank[ni] = 1
            out.append(e)
        cap = int(caps[lv - 1]) if lv - 1 < len(caps) else int(T.nodes[targets[0][0]].get("max") or 1)
        while future[lv] - held >= 1:
            si, tgt = next(((si, tgt) for si, tgt in targets
                            if si in rank and rank[si] < min(tgt, cap, int(T.nodes[si].get("max") or 1))), (None, 0))
            if si is None:
                break
            rank[si] += 1
            held += 1
            top = min(tgt, int(T.nodes[si].get("max") or 1), int(caps[-1]) if caps else tgt)
            out.append({"level": lv, "node": si, "skill": T.nodes[si]["n"], "pick": f"Rank {rank[si]}", "rank": rank[si], "of": top})
    return out


def _label(n, kind):
    return "Unlock" if kind == "unlock" else ("Variant: " if n.get("var") else "Modifier: ") + n["n"]


def plan(guide, tree_data):
    """Returns (entries, missing). Each entry: {level, node, skill, pick} plus action "remove"
    (and a note) for a point that is refunded at that level by a respec. A rank point on an
    unlocked skill has "rank" (the rank it reaches); a refund of a removed skill's ranks has
    action "remove" and "ranks" (how many points come back)."""
    T = Tree(tree_data)
    rule = tree_data.get("points") or {}
    first = int(rule.get("first_level", 2))
    per = int(rule.get("per_level", 1))
    max_level = int(tree_data.get("max_level", 70))
    explicit = (guide.get("skills") or {}).get("tree_plan")
    if explicit:
        return _resolve_explicit(explicit, T)
    targets, gates, events, missing = _targets(guide, T)
    steps = []
    for k, (si, mods) in enumerate(targets):
        steps.append(("unlock", si, k if k < 2 else 2 * k))
        for mi in mods:
            steps.append(("mod", mi, 2 * k + 1))
    steps.sort(key=lambda s: s[2])
    kind_of = {ni: kind for kind, ni, _ in steps}
    taken, ever, dropped, groups, entries, bank, pending = set(), set(), set(), {}, [], 0, []

    def skill_of(ni):
        n = T.nodes[ni]
        return ni if n["t"] == "skill" else T.skill(n.get("skill"))

    def ok(ni, level):
        n = T.nodes[ni]
        if ni in taken or n.get("req", 0) > level or gates.get(ni, 0) > level:
            return False
        if n.get("g") is not None and n["g"] in groups:
            return False
        return n["t"] == "skill" or skill_of(ni) in taken

    def take(ni, level, note=""):
        nonlocal bank
        n = T.nodes[ni]
        taken.add(ni)
        ever.add(ni)
        if n.get("g") is not None:
            groups[n["g"]] = ni
        bank -= 1
        kind = "unlock" if n["t"] == "skill" else "mod"
        e = {"level": level, "node": ni, "skill": n["n"] if kind == "unlock" else n.get("skill"), "pick": _label(n, kind)}
        if note:
            e["note"] = note
        entries.append(e)

    def drop(ni, level, note):
        nonlocal bank
        n = T.nodes[ni]
        out = [ni]
        if n["t"] == "skill":  # a skill goes with its modifiers, which come off first
            out = [m for m in T.mods_of(ni) if m in taken] + [ni]
        for x in out:
            dropped.add(x)
            if x not in taken:
                continue
            taken.discard(x)
            nx = T.nodes[x]
            if nx.get("g") is not None and groups.get(nx["g"]) == x:
                del groups[nx["g"]]
            bank += 1
            kind = "unlock" if nx["t"] == "skill" else "mod"
            e = {"level": level, "node": x, "skill": nx["n"] if kind == "unlock" else nx.get("skill"),
                 "pick": "Remove " + ("skill" if kind == "unlock" else _label(nx, kind)), "action": "remove"}
            if note:
                e["note"] = note
            entries.append(e)

    for level in range(first, max_level + 1):
        bank += per
        for kind, ni, note in events.get(level, []):
            if kind == "remove":
                drop(ni, level, note)
            else:
                dropped.discard(ni)
                pending.append((ni, note))
        while bank > 0:
            pick = next(((ni, note) for ni, note in pending if ok(ni, level)), None)
            if pick:
                pending.remove(pick)
                take(pick[0], level, pick[1])
                continue
            ni = next((ni for _, ni, _ in steps if ni not in ever and ni not in dropped and ok(ni, level)), None)
            if ni is None:
                break
            take(ni, level)
        pending = [(ni, note) for ni, note in pending if ni not in taken]
    for kind, ni, _ in steps:
        if ni in ever or ni in dropped or skill_of(ni) in dropped:
            continue
        n = T.nodes[ni]
        if n.get("g") is not None and n["g"] in {T.nodes[x].get("g") for x in ever}:
            missing.append(f"'{n['n']}' ({n.get('skill') or n['n']}) skipped: it shares a pick-one choice with an earlier pick")
    for ni, _ in pending:
        n = T.nodes[ni]
        missing.append(f"'{n['n']}' ({n.get('skill') or n['n']}) could not be added by its respec (level or pick-one choice)")
    return _add_ranks(entries, guide, T, tree_data, first, per, max_level), missing


def _resolve_explicit(rows, T):
    out, missing, taken, rank = [], [], set(), {}
    rows = sorted(rows, key=lambda r: (int(r.get("level") or 1), not (str(r.get("action") or "").lower() == "remove"
                                                                      or REMOVE_RE.match(strip_tokens(r.get("pick") or "")))))
    for r in rows:
        si = T.skill(r.get("skill"))
        if si is None:
            missing.append(f"skill '{r.get('skill')}'")
            continue
        pick = strip_tokens(r.get("pick") or "Unlock")
        removing = str(r.get("action") or "").lower() == "remove" or bool(REMOVE_RE.match(pick))
        ni = _pick_node(T, si, REMOVE_RE.sub("", pick) if removing else pick)
        if ni is None:
            missing.append(f"'{pick}' ({T.nodes[si]['n']}) is not on the current tree")
            continue
        lv = int(r.get("level") or 1)
        extra = {"note": r["note"]} if r.get("note") else {}
        if not removing and ni == si and si in taken and RANK_RE.match(pick):  # "Rank 5" on a taken skill
            rank[si] = rank.get(si, 1) + 1
            out.append({"level": lv, "node": si, "skill": T.nodes[si]["n"], "pick": f"Rank {rank[si]}", "rank": rank[si], **extra})
            continue
        if removing and ni == si and rank.get(si, 1) > 1:
            out.append({"level": lv, "node": si, "skill": T.nodes[si]["n"], "action": "remove",
                        "pick": f"Remove rank{'s 2-' if rank[si] > 2 else ' '}{rank[si]}", "ranks": rank[si] - 1, **extra})
        if removing:
            rank.pop(si, None)
            for x in ([m for m in T.mods_of(ni) if m in taken] if ni == si else []) + [ni]:
                if x in taken:
                    taken.discard(x)
                    nx = T.nodes[x]
                    out.append({"level": lv, "node": x, "skill": T.nodes[si]["n"], "action": "remove",
                                "pick": "Remove " + ("skill" if x == si else _label(nx, "mod")), **extra})
            continue
        taken.add(ni)
        out.append({"level": lv, "node": ni, "skill": T.nodes[si]["n"], "pick": pick, **extra})
    return out, missing


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    g = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    t = load_tree(g["meta"]["class"])
    if not t:
        print(f"no tree for {g['meta']['class']}")
        sys.exit(1)
    entries, missing = plan(g, t)
    for e in entries:
        sign = "-" if e.get("action") == "remove" else "+"
        print(f"L{e['level']:>2} {sign} {e['skill']:<24} {e['pick']}" + (f"   ({e['note']})" if e.get("note") else ""))
    for m in missing:
        print("WARN :", m)


if __name__ == "__main__":
    main()
