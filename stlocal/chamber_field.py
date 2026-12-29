"""Coherent field between aligned two-visit boundaries of the M43 ring.

Basis index is p + 2g + 4j + 16e. A column stores Gaussian integers with
denominator 2 (the two unnormalized Hadamards). There is no rounding.
"""
from dataclasses import dataclass
from itertools import product

import numpy as np

from .packet import phase


@dataclass(frozen=True)
class Setting:
    q: int
    marker: str = "off"
    cut: str = "none"

    @property
    def key(self):
        return f"{self.q}/{self.marker}/{self.cut}"


def settings(cfg):
    for row in product(cfg["q"], cfg["markers"], cfg["cuts"]):
        yield Setting(*row)


def control(g, u, cut):
    return g ^ (u if cut != "matter" else 0)


def first_chord(g, cut):
    return g if cut != "shape" else 0


def cycle(word, mode):
    """Translate events observed in a branch, with each tick on its actual site."""
    gates = []
    for half, label in word:
        if label in ("F", "W"):
            if mode.cut not in ("clock", "clock_feedback"):
                gates.append(label)
            if (half, label) == (0, "W") and mode.marker != "off":
                gates.append("mark")
        elif label == "C":
            if mode.cut != "straight":
                gates.append("X")
            if half == 1:
                if mode.marker == "erase":
                    gates.append("mark")
                gates.append("q")
        else:
            raise ValueError("unrecognized chamber event")
    return gates


def shifted(x, ticks):
    return (x & ~12) | ((((x >> 2)+ticks) % 4) << 2)


def accumulate(out, i, a, b):
    x, y = out.get(i, (0, 0))
    if a+x or b+y:
        out[i] = a+x, b+y
    else:
        out.pop(i, None)


def gate(state, name, u, mode, back):
    updated = {}
    sign = -1 if back else 1
    for v, (a, b) in state.items():
        p = v & 1
        if name == "H":
            accumulate(updated, v & ~1, a, b)
            s = 1-2*p
            accumulate(updated, v | 1, s*a, s*b)
            continue
        if name == "drive":
            if mode.cut != "matter":
                v ^= u << 1
        elif name == "feed":
            if mode.cut not in ("feedback", "clock_feedback"):
                v ^= p << 1
        elif name == "X":
            v ^= 1
        elif name == "mark":
            v ^= p << 4
        elif name in ("F", "W"):
            if p == (name == "W"):
                v = shifted(v, sign)
        elif name == "q":
            a, b = phase(a, b, sign*mode.q*p)
        else:
            raise ValueError("unknown field action")
        accumulate(updated, v, a, b)
    return updated


def operator(words, mode, u, back=False):
    """Inverse identifies the old control by undoing feedback at the final C."""
    if u not in (0, 1):
        raise ValueError("binary material input")
    result = []
    for v in range(32):
        g = (v >> 1) & 1
        branch = (g ^ ((v & 1) if mode.cut not in ("feedback", "clock_feedback") else 0)
                  if back else control(g, u, mode.cut))
        itinerary = words[first_chord(branch, mode.cut)]
        actions = ["drive", "H", *cycle(itinerary, mode), "H", "feed"]
        state = {v: (1, 0)}
        for name in reversed(actions) if back else actions:
            state = gate(state, name, u, mode, back)
        result.append(tuple((k, *state[k]) for k in sorted(state)))
    return tuple(result)


def predicted(mode, u):
    """Independent formula from the two path lengths, without an event word."""
    columns = []
    for v in range(32):
        g = ((v >> 1) & 1) ^ (0 if mode.cut == "matter" else u)
        h = 0 if mode.cut == "shape" else g
        delta = ((0, 0) if mode.cut in ("clock", "clock_feedback") else (3, 2) if mode.cut == "straight"
                 else (2+h, 3-h))
        out = {}
        for arm, port in product(range(2), repeat=2):
            matched = g ^ (0 if mode.cut in ("feedback", "clock_feedback") else port)
            marker = (v >> 4) ^ (arm if mode.marker == "keep" else 0)
            clock = ((v >> 2)+delta[arm]) % 4
            index = port+2*matched+4*clock+16*marker
            angle = (mode.q+2*((v & 1)+port))*arm
            accumulate(out, index, *phase(1, 0, angle))
        columns.append(tuple((k, *out[k]) for k in sorted(out)))
    return tuple(columns)


def arrays(matrix):
    a = np.zeros((32, 32), dtype=np.int64)
    b = np.zeros_like(a)
    for j, col in enumerate(matrix):
        for i, re, im in col:
            if abs(re)+abs(im) > 2:
                raise ValueError("unexpected coefficient")
            a[i, j] = re
            b[i, j] = im
    return a, b


def certify(forward, reverse):
    a, b = arrays(forward)
    x, y = arrays(reverse)
    if not np.array_equal(x, a.T) or not np.array_equal(y, -b.T):
        raise ValueError("reverse gate order is not the adjoint")
    for r, i, s, j in ((a, b, x, y), (x, y, a, b)):
        if not np.array_equal(r @ s-i @ j, 4*np.eye(32, dtype=np.int64)) or np.any(r @ j+i @ s):
            raise ValueError("failed Gram identity")


def apply(columns, state):
    out = {}
    for v, (a, b) in state.items():
        for i, x, y in columns[v]:
            accumulate(out, i, a*x-b*y, a*y+b*x)
    return out


def retreat(columns, state):
    """One inverse step on a state carrying the forward integer scale."""
    out = apply(columns, state)
    if any(x % 4 or y % 4 for x, y in out.values()):
        raise ArithmeticError("not an integer forward image")
    return {k: (x//4, y//4) for k, (x, y) in out.items()}


def prepare(clock):
    if clock == "k1":
        return {4*j: phase(1, 0, -j) for j in range(4)}
    if clock == "z":
        return {0: (1, 0)}
    raise ValueError("unknown preparation")


def norm(state):
    return sum(a*a+b*b for a, b in state.values())


def joint(state):
    out = [0]*4
    for k, (a, b) in state.items():
        out[k & 3] += a*a+b*b
    return tuple(out)


def material_operator(states, op, law, inverse=False):
    """A direct sum over material configurations, coherent across blocks."""
    result = {}
    permutation = law["permutation"]
    if sorted(permutation) != list(range(len(permutation))):
        raise ValueError("not an edge permutation")
    for bits, state in states.items():
        if inverse:
            labels = sum((bits >> j & 1) << k for j, k in enumerate(permutation))
            u = (labels >> law["source"]) & 1
            field = retreat(op[u][1], state)
        else:
            labels = sum((bits >> k & 1) << j for j, k in enumerate(permutation))
            u = (bits >> law["source"]) & 1
            field = apply(op[u][0], state)
        if labels in result:
            raise ArithmeticError("material labels merged")
        result[labels] = field
    return result
