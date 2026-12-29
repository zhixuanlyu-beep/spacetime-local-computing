"""Exact two-entrance effects for projective events on a physical record."""
from collections import defaultdict
from math import gcd, lcm

from .record_fifo import word
from .record_station import D

I = [1, 1, 0, 0, 1]
ZERO = [0, 0, 0, 0, 1]


def reduced(row):
    u, v, x, y, d = row
    if (d <= 0 or not 0 <= u <= d or not 0 <= v <= d
            or x*x+y*y > min(u*v, (d-u)*(d-v))):
        raise ArithmeticError("not a positive effect")
    f = gcd(*row)
    return [z//f for z in row]


def total(rows):
    rows = tuple(rows)
    d = lcm(*(row[-1] for row in rows))
    return reduced([sum(row[i]*(d//row[-1]) for row in rows) for i in range(4)]+[d])


def blocks(a, b, denom, category):
    """Group bra/ket products only after matching all physical degrees of freedom."""
    sums = defaultdict(lambda: [0, 0, 0, 0])
    for state in a.keys() | b.keys():
        one, two = a.get(state, {}), b.get(state, {})
        for k in one.keys() | two.keys():
            x, y = one.get(k, (0, 0))
            u, v = two.get(k, (0, 0))
            z = sums[category(state, k)]
            z[0] += x*x+y*y
            z[1] += u*u+v*v
            z[2] += x*u+y*v
            z[3] += x*v-y*u
    result = {key: reduced(vals+[denom]) for key, vals in sums.items()}
    if total(result.values()) != I:
        raise ArithmeticError("Gram matrix drift")
    return result


def sample(columns, scale, index, arm, flags):
    def read(s, k):
        left = s.material[index]
        if arm == "fresh":
            h = word(flags, k)
            if h & 1 != left:
                raise ArithmeticError("latest output is not this visit")
            return h
        return left, int(bool(k & D))

    grouped = blocks(*columns, scale, read)
    if arm == "fresh":
        return {"histories": {str(k): row for k, row in grouped.items()},
                "left": total(v for h, v in grouped.items() if h & 1),
                "parity": total(v for h, v in grouped.items() if h.bit_count() % 2)}
    result = {"left": total(v for (l, _), v in grouped.items() if l),
              "parity": total(v for (_, d), v in grouped.items() if d)}
    if arm == "echo" and result["parity"] != ZERO:
        raise ArithmeticError("write was not undone")
    return result


def prefixes(results):
    previous = {0: I}
    for length, row in enumerate(results, 1):
        current = {int(k): v for k, v in row["histories"].items()}
        if len(current) != len(row["histories"]) or not all(0 <= x < 1 << length for x in current):
            raise ArithmeticError("invalid history")
        parents = {h >> 1 for h in current}
        if parents != previous.keys():
            raise ArithmeticError("missing prefix")
        for h in parents:
            children = (current.get(2*h, ZERO), current.get(2*h+1, ZERO))
            if total(children) != previous[h]:
                raise ArithmeticError("future write changed past history")
        previous = current
