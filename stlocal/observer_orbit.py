"""Exact forward periods for the single-marker M61 observer.

Conjugate only the memory by the tensor product of Hadamards. In one
rotation, each memory frequency word then produces a two by two matrix.
Its entries below are integer real/imaginary pairs with a common
denominator sqrt(2)**steps, including all global phases.
"""
import argparse
from collections import Counter
from functools import cache
import gzip
from hashlib import sha256
import json
from math import gcd, lcm

from .evidence import canonical, check, parse
from .observer_permits import Permits
from .observer_wave import Apparatus, marker, prepare
from .protocol import ROOT

REGISTRATION = "d05858c870803329ef0ccfcbac03c332283ef41d429068d73597db113b93bc24"
SUMMARY = ROOT/"benchmarks/M61-orbits.json"
RAW = ROOT/"benchmarks/M61-orbits.json.gz"
I = ((1, 0), (0, 0), (0, 0), (1, 0))


def rot(z, k):
    x, y = z
    return (z, (-y, x), (-x, -y), (y, -x))[k % 4]


def dot(a, b, c, d):
    x, y = a
    z, w = b
    p, q = c
    r, s = d
    return x*z-y*w+p*r-q*s, x*w+y*z+p*s+q*r


def mul(m, v):
    return tuple(dot(m[row], v[col], m[row+1], v[col+2])
                 for row in (0, 2) for col in (0, 1))


def product(shift, word):
    v = I
    for bit in word:
        b = rot((1, 0), -shift)
        sign = -1 if bit else 1
        v = mul(((1, 0), b, (sign, 0), rot(b, 2*(1-bit))), v)
    return v


@cache
def orders(v, steps):
    """Order after multiplying the rotation by any power of i."""
    period = [0]*4
    m = I
    for j in range(1, 25):
        m = mul(v, m)
        if j*steps % 2:
            continue
        target = (1 << (j*steps//2), 0)
        if m[1] != (0, 0) or m[2] != (0, 0) or m[0] != m[3]:
            continue
        for p in range(4):
            if rot(m[0], p*j) == target and not period[p]:
                period[p] = j
    if min(period) == 0 or any(24 % p for p in period):
        raise ArithmeticError(("unclosed one-qubit action", v, steps, period))
    return tuple(period)


def predicted(cap, delta, length, visits):
    if not cap:
        return 24 if delta else lcm(2, 4//gcd(4, length, visits))
    return cap*(8 if cap % 2 else 4)*(3 if delta and cap % 3 else 1)


def period(cap, delta):
    rotations, step = {}, max(1, cap)
    for center in range(4):
        hist = Counter()
        for w in range(1 << cap):
            word = ((w >> i) & 1 for i in range(step-1, -1, -1))
            hist[orders(product(center*delta, word), step)] += 1
        rotations[center] = [[order, n] for order, n in sorted(hist.items())]
    grid = []
    for length in range(4):
        row = []
        for visits in range(4):
            power = lcm(*(lookup[step*(fast*length+center*visits) % 4]
                          for center in range(4) for fast in range(4)
                          for lookup, _ in rotations[center]))
            total = step*power
            if total != predicted(cap, delta, length, visits):
                raise ArithmeticError(("period mismatch", cap, delta, length, visits, total))
            row.append(total)
        grid.append(row)
    return dict(per_center={str(k): v for k, v in rotations.items()}, grid=grid)


def extensions(ctrl):
    """Two legal orders between complete cuts. No inverse pulses."""
    orders = []
    for high in (False, True):
        pending, flags, row = set(range(ctrl.size)), 0, []
        while pending:
            x = next(i for i in ctrl.vertices[high] if i in pending and ctrl.enabled(flags, i))
            pending.remove(x)
            row.append(x)
            flags ^= ctrl.flip[x]
        if flags:
            raise ArithmeticError("control failed to return")
        orders.append(row)
    if orders[0] == orders[1]:
        raise ArithmeticError("need distinct orders")
    return orders


def scaled(z, j):
    a, b, c, d = z
    if j % 2:
        a, b, c, d = 2*b, a, 2*d, c
    return tuple(v << (j//2) for v in (a, b, c, d))


def orbit(device, order, prefix, cap, hand, source, bound):
    ctrl = device.ctrl
    q = initial = prepare(ctrl, prefix, hand, source)
    marks = seed = marker(4, 2)
    equal, flags, hits = [], 0, 0
    for j in range(1, bound+1):
        for x in order*9:
            if not ctrl.enabled(flags, x):
                raise ArithmeticError("ineligible pulse")
            flags ^= ctrl.flip[x]
            q, marks, fired = device.step(q, marks, x, cap)
            hits += int(fired and x == ctrl.reader)
        if flags or marks != seed or hits != j:
            raise ArithmeticError("incorrect frontier")
        if q == {key: scaled(z, j) for key, z in initial.items()}:
            equal.append(j)
    if not equal or equal[-1] != bound:
        raise ArithmeticError(("no physical recurrence", prefix, cap, hand, source))
    return equal


def build():
    if sha256((ROOT/"experiments/m61_orbits.json").read_bytes()).hexdigest() != REGISTRATION:
        raise ValueError("unrecognized period protocol")
    exact = {f"{cap}/{d}": period(cap, d) for cap in range(11) for d in (0, 1)}
    apparatus = Apparatus(Permits(3, 4, 0))
    seq = extensions(apparatus.ctrl)
    trials, first = [], Counter()
    for cap in range(4):
        for d in (0, 1):
            # Both 010 and 110 have just one rising edge in their circular word.
            bound = exact[f"{cap}/{d}"]["grid"][9 % 4][8 % 4]
            for hand in ("k0", "k1", "k2", "k3", "z"):
                for j in range(4):
                    a, b = (orbit(apparatus, order, str(d), cap, hand, j, bound) for order in seq)
                    if a != b:
                        raise ArithmeticError("order changed physical period")
                    trials.append([d, cap, hand, j, bound, a])
                    first[a[0]] += 1
    data = canonical(dict(matrix=exact, runs=trials, orders=seq))
    summary = dict(protocol=REGISTRATION, sha256=sha256(data).hexdigest(), pairs=len(trials),
                   grids=len(exact)*16, sectors=8*sum(1 << c for c in range(11)),
                   periods=[[c, *(exact[f"{c}/{d}"]["grid"][1][0] for d in (0, 1))]
                            for c in range(11)], first=sorted(first.items()))
    return summary, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report, material = build()
    if args.write:
        SUMMARY.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
        RAW.write_bytes(gzip.compress(material, mtime=0))
    else:
        check(parse(SUMMARY.read_bytes()), report)
        if gzip.decompress(RAW.read_bytes()) != material:
            raise ValueError("wrong period records")
    print("M61 recurrence", report["periods"], report["first"])


if __name__ == "__main__":
    main()
