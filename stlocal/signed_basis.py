"""M42. Find signed permutations in a rational predictor from terminal words.

Only the learned model is used. Matrices have a positive common denominator;
object arrays do exact Python integer arithmetic, including on large inputs.
"""
from collections import deque
from fractions import Fraction
from math import gcd, lcm

import numpy as np


class Bound(Exception):
    pass


class Q:
    """A small exact rational matrix or row with a canonical integer numerator."""
    def __init__(self, value, denominator=1):
        a = np.asarray(value, dtype=object)
        if type(denominator) is not int or denominator <= 0 or not a.size:
            raise ValueError("nonempty rational array required")
        if any(type(x) is not int for x in a.flat):
            raise ValueError("integer numerators required")
        g = gcd(denominator, *a.flat)
        self.a = a//g if g > 1 else a
        self.d = denominator//g
        self.key = (self.a.shape, self.d, tuple(self.a.flat))

    @classmethod
    def from_forms(cls, rows):
        if any(type(d) is not int or d <= 0 for d, _ in rows):
            raise ValueError("bad form denominator")
        common = lcm(*(d for d, _ in rows))
        return cls([[x*(common//d) for x in row] for d, row in rows], common)

    def __matmul__(self, other):
        return Q(self.a @ other.a, self.d*other.d)

    def __eq__(self, other):
        return isinstance(other, Q) and self.key == other.key

    def row(self, i):
        return Q(self.a[i], self.d)

    def halves(self, image):
        if self.a.shape != image.a.shape:
            raise ValueError("incompatible projectors")
        a, b = self.a*image.d, image.a*self.d
        for value in (a+b, a-b):
            if np.any(value):
                yield Q(value, 2*self.d*image.d)

    def oriented(self):
        if self.a.ndim != 1 or not np.any(self.a):
            raise ValueError("expected a nonzero row")
        sign = 1 if next(x for x in self.a if x) > 0 else -1
        return (self if sign == 1 else Q(-self.a, self.d)), sign

    def form(self):
        if self.a.ndim != 1:
            raise ValueError("one row required")
        return self.d, tuple(self.a)


def walsh(n):
    if n not in (2, 4):
        raise ValueError("binary or joint readout required")
    return [[(-1)**((i & j).bit_count()) for j in range(n)] for i in range(n)]


def symmetry(moves, inverses, limits):
    n = moves[0].a.shape[0]
    identity = Q(np.eye(n, dtype=int).tolist())
    for forward, reverse in zip(moves, inverses, strict=True):
        if forward @ reverse != identity or reverse @ forward != identity:
            raise ValueError("not inverse moves")
    relative = moves[1] @ inverses[0]
    cycle = [identity]
    for order in range(1, limits["order"]+1):
        cycle.append(cycle[-1] @ relative)
        if cycle[-1] == identity:
            break
    else:
        raise Bound("order")
    if order % 2:
        raise Bound("odd order")
    seed = cycle[order//2]
    family, words, seen = [seed], [""], {seed.key}
    for i, op in enumerate(family):
        if op @ op != identity or any(op @ other != other @ op for other in family[:i]):
            raise Bound("noncommuting")
        for bit, (f, r) in enumerate(zip(moves, inverses, strict=True)):
            conjugate = f @ op @ r
            if conjugate.key in seen:
                continue
            if len(family) >= limits["conjugates"]:
                raise Bound("conjugates")
            seen.add(conjugate.key)
            family.append(conjugate)
            words.append(words[i]+str(bit))
    return order, family, words


def split(contrasts, family, limit):
    pieces = [(j, contrasts.row(j)) for j in range(contrasts.a.shape[0]) if np.any(contrasts.a[j])]
    for op in family:
        pieces = [(j, part) for j, row in pieces for part in row.halves(row @ op)]
        if len(pieces) > limit:
            raise Bound("pieces")
    for j in range(contrasts.a.shape[0]):
        group = [part for k, part in pieces if k == j]
        d = lcm(contrasts.d, *(x.d for x in group))
        if not np.array_equal(contrasts.a[j]*(d//contrasts.d),
                              sum((x.a*(d//x.d) for x in group), np.zeros(contrasts.a.shape[1], dtype=object))):
            raise ArithmeticError("lost output component")
    return pieces


def closure(pieces, moves, limit):
    """Enumerate unique nonzero rows up to sign. Action is destination <- signed source."""
    rows, index = [], {}

    def retain(raw):
        row, sign = raw.oriented()
        if row.key not in index:
            if len(rows) >= limit:
                raise Bound("orbit")
            index[row.key] = len(rows)
            rows.append(row)
        return index[row.key], sign

    reconstruction = [(j, *retain(part)) for j, part in pieces]
    actions = [[], []]
    for row in rows:
        for u, move in enumerate(moves):
            actions[u].append(retain(row @ move))
    for perm in actions:
        if sorted(source for source, _ in perm) != list(range(len(rows))):
            raise ArithmeticError("incomplete signed orbit")
    return rows, actions, reconstruction


def orbits(actions):
    count = len(actions[0])
    pending, groups = set(range(count)), []
    while pending:
        seed = min(pending)
        pending.remove(seed)
        queue = deque([seed])
        group = []
        while queue:
            j = queue.popleft()
            group.append(j)
            for action in actions:
                source = action[j][0]
                if source in pending:
                    pending.remove(source)
                    queue.append(source)
        groups.append(sorted(group))
    return groups


def encoding(values, groups):
    """All reachable values in an action orbit are signed initial entries."""
    blocks = []
    for group in groups:
        den = lcm(*(values[i].denominator for i in group))
        multiples = [int(values[i]*den) for i in group]
        unit = gcd(*multiples)
        if not unit:
            raise ValueError("unreachable orbit in an observable representation")
        scale = Fraction(unit, den)
        width = (max(map(abs, multiples))//unit).bit_length()
        blocks.append({"indices": group, "unit": [scale.numerator, scale.denominator], "bits": width})
    return blocks


def discover(model, limits):
    moves = tuple(Q.from_forms(matrix) for matrix in model["moves"])
    inverses = tuple(Q.from_forms(matrix) for matrix in model["inverse"])
    bins = len(model["output"])
    contrasts = Q(walsh(bins)) @ Q.from_forms(model["output"])
    unsplit = split(contrasts, (), limits["pieces"])
    try:
        initial_size = len(closure(unsplit, moves, limits["orbit"])[0])
    except Bound:
        initial_size = None
    order, family, words = symmetry(moves, inverses, limits)
    pieces = split(contrasts, family, limits["pieces"])
    rows, actions, recovery = closure(pieces, moves, limits["orbit"])
    if len(rows) < len(model["initial"]):
        raise ArithmeticError("collapsed a full-rank observable predictor")
    start = np.array(model["initial"], dtype=object)
    values = [Fraction(row.a @ start, row.d*model["scale"]) for row in rows]
    blocks = encoding(values, orbits(actions))
    return {"order": order, "conjugators": words, "rank": len(start),
            "rows": [r.form() for r in rows], "moves": actions, "bins": bins,
            "pieces": recovery, "unsplit": initial_size, "blocks": blocks,
            "initial": [[x.numerator, x.denominator] for x in values]}
