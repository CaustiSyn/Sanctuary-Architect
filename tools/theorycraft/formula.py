"""Safe evaluator for the formula language in Diablo IV game data (as exported by d4data).

Examples it handles:
    0.5+(CurrentLegendaryRank()-1)*0.0125
    FloatRandomRangeWithIntervalUniqueAffixPityBonus(10, 70, 90)
    SF_6 * Table(34,sLevel) * (1 + Mod.UpgradeA ? SF_20 : 0)
    Min(1.5, 1 + (AoE_Size_Bonus_Per_Power#Sorcerer_Fireball/2) + SF_35)
    Affix."Static Value 0" * 100

No Python eval: a small tokenizer and recursive-descent parser. Unknown names are passed
to a resolver (default 0), so a formula that depends on live character attributes
evaluates as "with no bonuses", which is what a tooltip at base values shows.

Precedence note: the game writes `1 + Mod.X ? a : b` meaning `1 + (Mod.X ? a : b)`, so a
ternary binds to the operand directly before it, tighter than + and *.
"""
import math
import re

_TOKEN = re.compile(r"""
    (?P<num>\d+\.\d*|\.\d+|\d+)
  | (?P<name>[A-Za-z_][A-Za-z0-9_#]*(?:\.(?:"[^"]*"|[A-Za-z_][A-Za-z0-9_#]*))*)
  | (?P<op>&&|\|\||==|!=|<=|>=|[-+*/%()?:,<>!])
  | (?P<ws>\s+)
""", re.X)


class FormulaError(ValueError):
    pass


def tokenize(src):
    out, pos = [], 0
    src = src.replace("{", "").replace("}", "")
    while pos < len(src):
        m = _TOKEN.match(src, pos)
        if not m:
            raise FormulaError(f"bad character {src[pos]!r} in {src!r}")
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        out.append((kind, m.group(kind)))
    return out


def _range_max(args):
    # FloatRandomRange*(interval, min, max) or (min, max): take the top roll
    return args[-1] if args else 0.0


FUNCS = {
    "Min": lambda a: min(a) if a else 0.0,
    "Max": lambda a: max(a) if a else 0.0,
    "Abs": lambda a: abs(a[0]),
    "Floor": lambda a: math.floor(a[0]),
    "Ceil": lambda a: math.ceil(a[0]),
    "Round": lambda a: round(a[0]),
    "Pow": lambda a: a[0] ** a[1],
    "Sqrt": lambda a: math.sqrt(max(a[0], 0)),
    "Clamp": lambda a: max(a[1], min(a[2], a[0])),
    "Table": lambda a: 1.0,  # skill-rank / level tables are not in the export; rank 1 = 1.0
}


class Evaluator:
    """evaluate(expr) -> float. `names` maps identifiers to numbers (or to formula strings,
    which are evaluated recursively); `resolver(name)` answers anything else."""

    # In strict mode an unknown name fails the whole formula (the caller shows "#"), except
    # names that are character bonuses or skill-tree mods, which are 0 on a bare character.
    ZERO_NAMES = re.compile(r"^Mod\.|Bonus|Percent|_Per_|#|Total|Upgrade|^PowerTag\.|^SNO\.|Collectible|Chaos|Ranks?$|^(?:Get|Has|Is)[A-Z]")

    def __init__(self, names=None, resolver=None, legendary_rank=16, roll="max", strict=True):
        self.names = dict(names or {})
        self.strict = strict
        self.resolver = resolver
        self.legendary_rank = legendary_rank
        self.roll = roll
        self._stack = set()

    # -- public -------------------------------------------------------------
    def evaluate(self, expr, default=None):
        if expr is None:
            return default
        if isinstance(expr, (int, float)):
            return float(expr)
        expr = str(expr).strip()
        if not expr:
            return default
        try:
            self._toks = tokenize(expr)
            self._i = 0
            v = self._ternary()
            if self._i != len(self._toks):
                raise FormulaError(f"trailing tokens in {expr!r}")
            return float(v)
        except (FormulaError, ZeroDivisionError, IndexError, TypeError, OverflowError, RecursionError):
            return default

    # -- parser -------------------------------------------------------------
    def _peek(self):
        return self._toks[self._i] if self._i < len(self._toks) else (None, None)

    def _take(self, val=None):
        t = self._peek()
        if val is not None and t[1] != val:
            raise FormulaError(f"expected {val!r}, got {t[1]!r}")
        self._i += 1
        return t

    def _ternary(self):
        return self._or()

    def _or(self):
        v = self._and()
        while self._peek()[1] == "||":
            self._take()
            r = self._and()
            v = 1.0 if (v or r) else 0.0
        return v

    def _and(self):
        v = self._cmp()
        while self._peek()[1] == "&&":
            self._take()
            r = self._cmp()
            v = 1.0 if (v and r) else 0.0
        return v

    def _cmp(self):
        v = self._add()
        while self._peek()[1] in ("==", "!=", "<", ">", "<=", ">="):
            op = self._take()[1]
            r = self._add()
            v = float({"==": v == r, "!=": v != r, "<": v < r, ">": v > r, "<=": v <= r, ">=": v >= r}[op])
        return v

    def _add(self):
        v = self._mul()
        while self._peek()[1] in ("+", "-"):
            op = self._take()[1]
            r = self._mul()
            v = v + r if op == "+" else v - r
        return v

    def _mul(self):
        v = self._unary()
        while self._peek()[1] in ("*", "/", "%"):
            op = self._take()[1]
            r = self._unary()
            if op == "*":
                v = v * r
            elif op == "/":
                v = v / r if r else 0.0
            else:
                v = math.fmod(v, r) if r else 0.0
        return v

    def _unary(self):
        t = self._peek()
        if t[1] == "-":
            self._take()
            return -self._unary()
        if t[1] == "+":
            self._take()
            return self._unary()
        if t[1] == "!":
            self._take()
            return 0.0 if self._unary() else 1.0
        v = self._primary()
        if self._peek()[1] == "?":  # ternary binds to the operand right before it
            self._take()
            a = self._ternary()
            self._take(":")
            b = self._ternary()
            v = a if v else b
        return v

    def _primary(self):
        kind, val = self._take()
        if kind == "num":
            return float(val)
        if val == "(":
            v = self._ternary()
            self._take(")")
            return v
        if kind == "name":
            if self._peek()[1] == "(":
                self._take("(")
                args = []
                if self._peek()[1] != ")":
                    args.append(self._ternary())
                    while self._peek()[1] == ",":
                        self._take()
                        args.append(self._ternary())
                self._take(")")
                return self._call(val, args)
            return self._name(val)
        raise FormulaError(f"unexpected token {val!r}")

    def _call(self, fn, args):
        if fn == "CurrentLegendaryRank":
            return float(self.legendary_rank)
        if fn.startswith("FloatRandomRange") or fn.startswith("RandomRange") or fn.startswith("IntRandomRange"):
            if self.roll == "min" and len(args) >= 2:
                return args[-2]
            return _range_max(args)
        f = FUNCS.get(fn)
        if f:
            return float(f(args))
        if self.resolver:
            r = self.resolver(fn + "()")
            if r is not None:
                return float(r)
        if self.strict and not self.ZERO_NAMES.search(fn):
            raise FormulaError(f"unknown function {fn}")
        return 0.0

    def _name(self, name):
        if name in self.names:
            v = self.names[name]
            if isinstance(v, str):
                if name in self._stack:
                    if self.strict:
                        raise FormulaError(f"circular {name}")
                    return 0.0
                self._stack.add(name)
                try:
                    saved = (self._toks, self._i)
                    out = self.evaluate(v, default=None)
                    self._toks, self._i = saved
                    if out is None:
                        if self.strict:
                            raise FormulaError(f"unresolved {name}")
                        out = 0.0
                finally:
                    self._stack.discard(name)
                return out
            return float(v) if v is not None else 0.0
        if self.resolver:
            r = self.resolver(name)
            if r is not None:
                return float(r)
        if name in ("sLevel", "Level", "PlayerLevel"):
            return 1.0
        if self.strict and not self.ZERO_NAMES.search(name):
            raise FormulaError(f"unknown name {name}")
        return 0.0


def evaluate(expr, names=None, **kw):
    return Evaluator(names, **kw).evaluate(expr)
