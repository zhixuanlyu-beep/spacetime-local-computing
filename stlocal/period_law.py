"""Post-hoc M33 material prediction from two directed path orders.

This module never fires a site or reads a measured permutation. Each
entry of the result identifies the source channel at that output.
"""
from math import gcd, lcm


def paths(length, mask):
    if type(length) is not int or length < 2 or type(mask) is not int or not 0 <= mask < 1 << (length-1):
        raise ValueError("invalid path directions")
    right = [i for i in range(1, length) if mask >> (i-1) & 1]
    left = [i for i in range(length-1, 0, -1) if not mask >> (i-1) & 1]
    # The two halves of the sweep cycle. Each excludes its far endpoint.
    return [0, *right], [length, *left]


def tracks(s, t, word):
    if type(word) is not int or word < 0 or type(s) is not int or s < 2:
        raise ValueError("invalid exterior")
    second, first = divmod(word, 1 << (s-1))
    slow_ab, slow_ba = paths(s, first)
    fast_ba, fast_ab = paths(t, second)
    # A pair (j, l) is an edge and, on the doubled slow side, its half.
    a = [(j, half) for j in slow_ab for half in (0, 1)]
    a.append((s+1, 0))
    a.extend((s+2+j, 0) for j in fast_ba)
    b = [(j, half) for j in slow_ba for half in (1, 0)]
    b.append((s+t+3, 0))
    b.extend((s+2+j, 0) for j in fast_ab)
    if (len(a), len(b)) != lengths(s, t, word):
        raise ArithmeticError("incorrect two-track sizes")
    return a, b


def lengths(s, t, word, weak=False):
    if any(type(x) is not int or x < 2 for x in (s, t)):
        raise ValueError("expected two paths of at least two sites each")
    if type(word) is not int or not 0 <= word < 1 << (s+t-2):
        raise ValueError("exterior bits out of range")
    second, first = divmod(word, 1 << (s-1))
    a = (1 if weak else 2)*first.bit_count() + second.bit_count()+4
    return a, 2*s+t+5-a


def order(s, t, word, weak=False):
    return lcm(*(n//gcd(n, 2) for n in lengths(s, t, word, weak)))


def cycles(s, t, word, d):
    return sorted(n//gcd(n, 2) for n in lengths(s, t, word) for _ in range(gcd(n, 2)*2*d))


def indices(grid, word):
    """Relabel every directed track without traversing the event history."""
    rings = tracks(grid.s, grid.t, word)
    for lane in (0, 1):
        for r in range(grid.d):
            for ring in rings:
                block = []
                for edge, half in ring:
                    if r:
                        pos = grid.lines[edge][r-1+half*grid.d]
                    elif edge <= grid.s and half != lane:
                        pos = grid.lines[edge][grid.d-1]
                    else:
                        pos = (edge+lane) % grid.n
                    block.append(2*pos+lane)
                yield block


def predict(grid, word):
    out = [None]*grid.lanes
    for block in indices(grid, word):
        for j, src in enumerate(block):
            target = block[(j+2) % len(block)]
            if out[target] is not None:
                raise ArithmeticError("duplicated channel")
            out[target] = src
    if None in out:
        raise ArithmeticError("missing channel")
    return tuple(out)
