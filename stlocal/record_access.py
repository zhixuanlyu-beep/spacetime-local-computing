"""M69. Which subsets of perfect fresh records suffice for coherent recovery?"""
from collections import Counter, defaultdict
from fractions import Fraction
from math import comb

from .tag_rail import add, initial, encounter

HARD = (0, 1, 1)
PHASES = ((1, 0), (0, 1), (-1, 0), (0, -1))


def enumerate_hidden(lost):
    e = lost
    while True:
        yield e
        if not e:
            return
        e = (e-1) & lost


def optimal(n, mask):
    """Return the exact trace distance, and syndrome decisions for b_1."""
    if n < 1 or not 0 <= mask < 1 << n:
        raise ValueError("invalid subset")
    if not mask & 1:
        return Fraction(0), {}
    world = (1 << n) | mask
    lost = ((1 << n)-1) ^ mask
    if world & 2:
        return Fraction(1), {}
    scores = Counter()
    for e in enumerate_hidden(lost):
        syndrome = ((e << 1) ^ (e >> 1)) & (world ^ 1)
        scores[e.bit_count(), syndrome] += -1 if e & 2 else 1
    total = 1 << lost.bit_count()
    return Fraction(sum(map(abs, scores.values())), total), dict(scores)


def stimulus(n, j):
    """Actual complete tagged history, converted to chronological port indices."""
    q = initial(j)
    for _ in range(n):
        q = encounter(q, HARD, n)
    data = {}
    for (b, y, reg), value in q.items():
        w = sum(((reg >> (2*(n-i))) & 1) << i for i in range(n))
        key = w | (b << n)
        if y != 8*n-w.bit_count() or reg.bit_count() != w.bit_count():
            raise ArithmeticError("wrong outgoing record")
        data[key, y] = value
    if len(data) != 2 << n:
        raise ArithmeticError("lost history")
    return data


def hadamard(data, bit):
    result = {}
    for (code, y), (x, z) in data.items():
        base = code & ~bit
        add(result, (base, y), x, z)
        sign = -1 if code & bit else 1
        add(result, (base | bit, y), x*sign, z*sign)
    return {k: v for k, v in result.items() if v != (0, 0)}


def recover(state, n, mask, scores):
    """Coherent decoding on the received positions, y, and the final particle.

    A table-controlled pi phase is a logical resource here. A separate
    implementation of the two-tag solution includes local transport.
    """
    if not mask & 1:
        raise ValueError("no arrival of the first record")
    world = mask | 1 << n
    q = {}
    for (bits, y), (a, b) in state.items():
        available = bits & world
        signed = -1 if (available & (available >> 1)).bit_count() % 2 else 1
        restored = y+(bits & mask).bit_count()
        q[bits, restored] = a*signed, b*signed
    for i in range(1, n+1):
        if world & (1 << i):
            q = hadamard(q, 1 << i)
    if scores:
        for (bits, y), (a, b) in q.items():
            key = 8*n-y, bits & (world ^ 1)
            if (bits & 1) and scores[key] < 0:
                q[bits, y] = -a, -b
    return q


def coherence(state):
    """Real and imaginary parts of twice the 10 entry of the returned qubit."""
    norm = real = imag = 0
    for (bits, y), (x, t) in state.items():
        norm += x*x+t*t
        if not bits & 1:
            a, b = state.get((bits | 1, y), (0, 0))
            real += 2*(x*a+t*b)
            imag += 2*(x*b-t*a)
    return Fraction(real, norm), Fraction(imag, norm)


def restricted(state, n, mask, complementary=False, column=None):
    parts = defaultdict(list)
    for (word, y), (a, b) in state.items():
        if column is not None and word & 1 != column:
            continue
        outcome = word & (mask | 1 << n), y
        left = word & (((1 << n)-1) ^ mask)
        known, hidden = (left, outcome) if complementary else (outcome, left)
        parts[hidden].append((known, a, b))
    matrix = {}
    for group in parts.values():
        for i, a, b in group:
            for l, x, z in group:
                add(matrix, (i, l), a*x+b*z, b*x-a*z)
    return {k: v for k, v in matrix.items() if v != (0, 0)}


def check_small(states, n, mask, value, scores):
    """Complementary density constancy plus actual decoded quadratures."""
    if not mask & 1:
        if restricted(states[0], n, mask) != restricted(states[2], n, mask):
            raise ArithmeticError("phase survived loss of a complete input record")
    else:
        for j, state in enumerate(states):
            answer = recover(state, n, mask, scores)
            expected = tuple(v*value for v in PHASES[j])
            if coherence(answer) != expected:
                raise ArithmeticError(("wrong restored fringe", n, mask, j))
    # When b0 is present, the complementary off-diagonal map vanishes
    # because the retained b0 states are orthogonal. Otherwise the two
    # complementary columns have disjoint b0 support.
    left, right = (restricted(states[0], n, mask, True, i) for i in (0, 1))
    if (left == right) != (value == 1):
        raise ArithmeticError("contradictory recovery criterion")


def trials():
    results, summary, totals = {}, {}, Counter()
    for n in range(1, 13):
        states = [stimulus(n, j) for j in range(4)] if n <= 6 else None
        counts, records = Counter(), []
        for mask in range(1 << n):
            value, scores = optimal(n, mask)
            if states:
                check_small(states, n, mask, value, scores)
                totals["complement"] += 1
                if mask & 1:
                    totals["decoded"] += 4
            if mask == 1 and n >= 3:
                expected = Fraction(comb(n-3, (n-3)//2), 1 << (n-3))
                if value != expected:
                    raise ArithmeticError("unexpected one-record contrast")
            records.append({"visible": [value.numerator, value.denominator],
                            "majorities": [[w, z, s] for (w, z), s in sorted(scores.items())]})
            counts["zero" if not value else "full" if value == 1 else "partial"] += 1
        results[str(n)] = records
        summary[str(n)] = dict(counts, first=records[1]["visible"])
        totals.update(counts)
    return results, {"by_length": summary, "total": dict(totals)}
