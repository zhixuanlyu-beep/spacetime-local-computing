"""M47. Interpolate multi-output Boolean polynomials on promised inputs.

Columns are square-free products evaluated over the observed rail patterns.
All linear algebra is XOR on bit planes. No truth table is used at run time.
"""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .boolean import update
from .signed_support import Bound

ORDERS = ("ascending", "descending", "frequent", "rare")


def indices(bits):
    while bits:
        bit = bits & -bits
        yield bit.bit_length()-1
        bits -= bit


def columns(table, width, output_bits, degree, limit):
    """Generate exactly the allowed nonzero monomial columns, including 1."""
    supports = {}
    outputs = [0]*output_bits
    seen = set()
    for j, (x, y) in enumerate(table):
        if x in seen or not 0 <= x < 1 << width or not 0 <= y < 1 << output_bits:
            raise ValueError("malformed interpolation domain")
        seen.add(x)
        flag = 1 << j
        m = x
        while True:
            if m.bit_count() <= degree:
                supports[m] = supports.get(m, 0) | flag
                if len(supports) > limit:
                    raise Bound("terms")
            if not m:
                break
            m = (m-1) & x
        for i in indices(y):
            outputs[i] |= flag
    return supports, outputs


def reduce_column(pivots, v, expression):
    while v:
        first = v & -v
        if first not in pivots:
            break
        col, combo = pivots[first]
        v ^= col
        expression ^= combo
    return v, expression


def interpolate(monomials, supports, outputs, size):
    pivots, relations = {}, []
    for j, mask in enumerate(monomials):
        v, combo = reduce_column(pivots, supports[mask], 1 << j)
        if v:
            pivots[v & -v] = (v, combo)
            if len(pivots) == size:
                break
        else:
            relations.append(combo)
    result = []
    for target in outputs:
        rest, solution = reduce_column(pivots, target, 0)
        if rest:
            raise Bound("degree")
        result.append(solution)
    return result, relations, len(pivots)


def price(degree):
    return 1+2*max(0, degree-2)


def improve(monomials, solutions, relations, rounds):
    """Toggle zero polynomials only when unshared gate count strictly decreases."""
    weights = Counter()
    for j, m in enumerate(monomials):
        weights[price(m.bit_count())] |= 1 << j

    def cost(bits):
        return sum(k*(mask & bits).bit_count() for k, mask in weights.items())

    result, changes = list(solutions), 0
    priced = [(v, cost(v)) for v in relations]
    for _ in range(rounds):
        before = changes
        for v, p in priced:
            for i, old in enumerate(result):
                if v & old and 2*cost(v & old) > p:
                    result[i] = old ^ v
                    changes += 1
        if changes == before:
            break
    return result, changes


@dataclass(frozen=True)
class Polynomial:
    # Each entry gives a control tuple and the bitmap of output bits to toggle.
    terms: tuple
    scratch: int
    unshared: int
    writes: int
    prefixes: int
    choice: tuple
    rank: int
    candidates: int
    relations: int
    changes: int

    @property
    def gates(self):
        return self.writes+2*self.prefixes

    def report(self):
        return {**vars(self), "gates": self.gates,
                "degree": max((len(seq) for seq, _ in self.terms), default=0)}


def priority(order, count, value):
    if order == "frequent":
        return -count, value
    if order == "rare":
        return count, value
    if order == "descending":
        return 0, -value
    if order == "ascending":
        return 0, value
    raise ValueError("unrecognized order")


def arrangements(monomials, result, order, rank, relations, changes):
    selected = Counter()
    for j, expr in enumerate(result):
        for i in indices(expr):
            selected[monomials[i]] |= 1 << j
    terms = [(tuple(indices(m)), bits) for m, bits in selected.items()]
    freq = Counter(i for seq, _ in terms for i in seq)
    scratch = max([0]+[len(seq)-2 for seq, _ in terms])
    unshared = sum(price(len(seq))*bits.bit_count() for seq, bits in terms)
    writes = sum(bits.bit_count() for _, bits in terms)
    for arrangement in ORDERS:
        rows = [(tuple(sorted(seq, key=lambda i: priority(arrangement, freq[i], i))), bits)
                for seq, bits in terms]
        prefixes = {seq[:j] for seq, _ in rows for j in range(2, len(seq))}
        rows.sort(key=lambda item: (item[0][:-1], item[0][-1:]))
        yield Polynomial(tuple(rows), scratch, unshared, writes, len(prefixes),
                         (order, arrangement), rank, len(monomials), relations, changes)


@lru_cache(maxsize=64)
def fit(table, width, output_bits, degree, limit, rounds):
    if not table or min(width, degree, rounds) < 0 or min(limit, output_bits) <= 0:
        raise ValueError("empty domain or invalid limits")
    supports, outputs = columns(table, width, output_bits, degree, limit)
    choices = []
    for order in ORDERS:
        def key(v):
            return v.bit_count(), priority(order, supports[v].bit_count(), v)

        monomials = sorted(supports, key=key)
        expressions, relations, rank = interpolate(monomials, supports, outputs, len(table))
        choices.extend(arrangements(monomials, expressions, order, rank, len(relations), 0))
        better, changes = improve(monomials, expressions, relations, rounds)
        if changes:
            choices.extend(arrangements(monomials, better, order, rank, len(relations), changes))
    return min(choices, key=lambda p: (p.gates, p.scratch, p.unshared, p.choice, p.terms))


def deposit(poly, inputs, outputs, workspace):
    """Compute each common prefix, distribute its products and unwind the stack."""
    wires = tuple(inputs)+tuple(outputs)+tuple(workspace)
    if len(set(wires)) != len(wires) or len(workspace) < poly.scratch:
        raise ValueError("aliased wires or insufficient space")
    gates = []

    def product(seq):
        return inputs[seq[0]] if len(seq) == 1 else workspace[len(seq)-2]

    def toggle(seq):
        gates.append(update((product(seq[:-1]), inputs[seq[-1]]), product(seq)))

    def change(old, new):
        kept = 0
        for x, y in zip(old, new):
            if x != y:
                break
            kept += 1
        for k in range(len(old), max(kept, 1), -1):
            toggle(old[:k])
        for k in range(max(kept, 1)+1, len(new)+1):
            toggle(new[:k])

    live = ()
    for sequence, targets in poly.terms:
        change(live, sequence[:-1])
        live = sequence[:-1]
        controls = ((product(live), inputs[sequence[-1]]) if live
                    else tuple(inputs[j] for j in sequence))
        gates.extend(update(controls, outputs[k]) for k in indices(targets))
    change(live, ())
    if len(gates) != poly.gates:
        raise ArithmeticError("prefix bill")
    return tuple(gates)
