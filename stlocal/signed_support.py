"""M47. What must be computed on the few rails entering the readout?"""
from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from itertools import product

from .observer_circuit import pack
from .signed_circuit import rails, readout, units, wire_map

STYLES = ("alphabet", "simplex", "reachable")


class Bound(ValueError):
    """A declared compilation limit, never a failed physical verification."""


@dataclass(frozen=True)
class Layout:
    denominator: int
    initial: tuple
    moves: tuple
    variables: tuple
    forms: tuple

    @property
    def outputs(self):
        return len(self.forms)*self.denominator.bit_length()

    def project(self, value):
        return sum(((value >> x) & 1) << i for i, x in enumerate(self.variables))

    def evaluate(self, x):
        if x < 0 or x >= 1 << len(self.variables):
            raise ValueError("out of domain")
        values = []
        for d, offset, coeff in self.forms:
            total = offset+sum(a for i, a in enumerate(coeff) if x >> i & 1)
            v, rem = divmod(total, d)
            if rem:
                raise Bound("fractional alphabet")
            values.append(v)
        return tuple(values)

    def target(self, x, simplex):
        row = self.evaluate(x)
        if simplex and (min(row) < 0 or sum(row) != self.denominator):
            return None
        width = self.denominator.bit_length()
        return sum((k % (1 << width)) << (j*width) for j, k in enumerate(row))


def layout(basis, denominator, limits):
    weights, widths = units(basis)
    if set(widths.values()) != {1}:
        raise Bound("not ternary")
    if type(denominator) is not int or denominator <= 0 or len(basis["moves"]) != 2:
        raise ValueError("invalid public precision or drive count")
    initial = rails([Fraction(*v) for v in basis["initial"]], weights, widths)
    if len(initial) != 2*len(widths):
        raise ValueError("wrong initial word")
    fields = [(i,) for i in range(len(initial))]
    actions = tuple(wire_map(a, fields) for a in basis["moves"])
    live = set()
    for label, j, sign in basis["pieces"]:
        if j not in widths or label not in range(basis["bins"]) or sign not in (-1, 1):
            raise ValueError("invalid readout piece")
        live.add(j)
    fixed = {j for j in live if all(p[2*j] == 2*j for p in actions)}
    constants = tuple(k for k in range(len(initial)) if k//2 in fixed)
    source = tuple(k for k in range(len(initial)) if k//2 in live-fixed)
    if len(source) > limits["variables"]:
        raise Bound("variables")
    forms = tuple((d, sum(coeff[i]*initial[i] for i in constants), tuple(coeff[i] for i in source))
                  for d, coeff in readout(basis, weights, denominator))
    return Layout(denominator, initial, actions, source, forms)


def alphabet(size, limit):
    if size % 2 or size < 0:
        raise ValueError("complete sign pairs required")
    if 3**(size//2) > limit:
        raise Bound("patterns")
    for values in product(range(3), repeat=size//2):
        yield sum(v << (2*i) for i, v in enumerate(values))


def push_masks(sources):
    """Translate a pull permutation to destinations for sparse positive bits."""
    out = [None]*len(sources)
    for i, j in enumerate(sources):
        if j not in range(len(sources)) or out[j] is not None:
            raise ValueError("broken permutation")
        out[j] = 1 << i
    return out


def orbit(plan, limit):
    """No optical data or grading tables. Only a set and its projection survive."""
    if limit < 1:
        raise Bound("states")
    initial = pack(plan.initial)
    queue, known = deque([initial]), {initial}
    projection = set()
    masks = [push_masks(a) for a in plan.moves]
    while queue:
        value = queue.popleft()
        projection.add(plan.project(value))
        for action in masks:
            bits, target = value, 0
            while bits:
                low = bits & -bits
                target |= action[low.bit_length()-1]
                bits -= low
            if target not in known:
                if len(known) >= limit:
                    raise Bound("states")
                known.add(target)
                queue.append(target)
    return projection, len(known)


def domain(plan, style, limits):
    if style not in STYLES:
        raise ValueError("unknown support")
    size = 0
    if style == "reachable":
        source, size = orbit(plan, limits["states"])
    else:
        source = alphabet(len(plan.variables), limits["patterns"])
    table = {}
    for x in source:
        y = plan.target(x, style != "alphabet")
        if y is not None:
            table[x] = y
        elif style == "reachable":
            raise ValueError("reachable negative or unnormalized probability")
    if not table:
        raise ValueError("empty projection")
    if len(table) > limits["patterns"]:
        raise Bound("patterns")
    return sorted(table.items()), size
