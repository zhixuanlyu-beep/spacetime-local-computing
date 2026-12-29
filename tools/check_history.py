"""Independent M53 check by reduced density matrices. No history vectors.

Rows represent conjugate(first) times second with the two entrance labels
carried separately. The fresh instrument traces away a new output bit at
each scattering. Only a dephased parity block index remains.
"""
from collections import defaultdict
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import gcd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def path_order(n, bits):
    """Eliminate a source of the oriented path and recurse on both intervals."""
    def visit(i, j):
        if i > j:
            return ()
        k = i
        while k < j and bits & (1 << k):
            k += 1
        return (k,)+visit(i, k-1)+visit(k+1, j)
    return visit(0, n)


def evolve(key, actor, n, site, mode, k, q):
    label, x, p, g, r = key
    if actor == n:
        a = g ^ (x == n-1)
        u = 1j**((k*(2+a)) % 4)
        v = (1-2*p)*1j**((k*(3-a)+q) % 4)
        return tuple(((label, x, j, a ^ j, r), z) for j, z in enumerate((u+v, u-v)) if z)
    if actor == site:
        if x not in (site-1, site):
            return ((key, 2),)
        return tuple(((label, y, p, g, r ^ int(mode != "echo" and y == site-1)),
                      1+1j if y == x else 1-1j) for y in (site-1, site))
    y = 2*actor-1-x if x in (actor-1, actor) else x
    return (((label, y, p, g, r), 1),)


def push(rho, actor, n, site, mode, k, q):
    table = {a: evolve(a, actor, n, site, mode, k, q) for a, _ in rho}
    out = defaultdict(complex)
    for (a, b), z in rho.items():
        for x, u in table[a]:
            for y, v in table[b]:
                if (mode == "fresh" and actor == site and
                        (x[1] == site-1) != (y[1] == site-1)):
                    # Trace the external bit in the two-dimensional output basis.
                    continue
                out[x, y] += u.conjugate()*v*z
    return {key: z for key, z in out.items() if z}


def effects(rho, site, scale):
    z = [[0j]*4 for _ in range(3)]
    for (a, b), v in rho.items():
        if a[1:] == b[1:]:
            index = 2*a[0]+b[0]
            z[0][index] += v
            z[1][index] += v*(a[1] == site-1)
            z[2][index] += v*a[-1]
    if z[0] != [scale, 0, 0, scale]:
        raise ArithmeticError("trace not conserved")
    rows = []
    for a, b, c, d in z[1:]:
        if a.imag or d.imag or b != c.conjugate():
            raise ArithmeticError("non-Hermitian marginal")
        coeffs = a.real, d.real, b.real, b.imag
        if not all(v == int(v) for v in coeffs):
            raise ArithmeticError("fractional Gaussian coefficient")
        rows.append((*map(int, coeffs), scale))
    return rows


@lru_cache(maxsize=1024)
def trace(path, site, mode, k, q, visits):
    n = len(path)-1
    labels = [(e, e*(n-1), 0, 0, 0) for e in (0, 1)]
    rho = {(a, b): 1 for a in labels for b in labels}
    scale, rows = 1, []
    # All arithmetic is Gaussian integral. Keep ample headroom for the sums
    # in one two-state bra/ket block when using exactly represented integers.
    if 2*(visits+(visits+2)//3) > 42:
        raise ValueError("outside exact arithmetic budget")
    for i in range(visits):
        for actor in path:
            if actor == 0 or actor == n and i % 3:
                continue
            rho = push(rho, actor, n, site, mode, k, q)
            if actor in (site, n):
                scale *= 4
            if actor == site:
                rows.append(effects(rho, site, scale))
    return rows


def predict(s, t, word, x, clock, q, mode, visits):
    path = path_order(t-1, word >> (s-1))
    traces = [trace(path, x-s-3, mode, k, q, visits)
              for k in (range(4) if clock == "z" else (1,))]
    rows = []
    for block in zip(*traces, strict=True):
        effects_here = {}
        for i, name in enumerate(("left", "parity")):
            full = [sum(xs) for xs in zip(*(r[i] for r in block), strict=True)]
            f = gcd(*full)
            effects_here[name] = [v//f for v in full]
        rows.append(effects_here)
    return rows


def verify(cases, g):
    keys = {f"{d['s']}/{d['t']}/{w}/{x}" for d in g["rings"] for w in d["words"] for x in d["sites"]}
    preps = {f"{clock}/{q}" for clock in g["clocks"] for q in g["q"]}
    if cases.keys() != keys or any(c["effects"].keys() != preps for c in cases.values()):
        raise ValueError("wrong settings")
    counts = 0
    for key, data in cases.items():
        config = list(map(int, key.split("/")))
        for prep, runs in data["effects"].items():
            clock, q = prep.split("/")
            for mode in ("fresh", "xor", "echo"):
                expected = predict(*config, clock, int(q), mode, g["visits"])
                for j, (got, row) in enumerate(zip(runs[mode], expected, strict=True), 1):
                    for name, value in row.items():
                        if got[name] != value:
                            raise ValueError(("incorrect marginal", key, prep, mode, j, name, value))
                        counts += 1
    return counts


def main():
    protocol = json.loads((ROOT/"experiments/m53.json").read_bytes())
    doc = json.loads((ROOT/"results/M53.json").read_bytes())
    name = "M53-histories.json.gz"
    raw = gzip.decompress((ROOT/"results"/name).read_bytes())
    if sha256(raw).hexdigest() != doc["raw_sha256"][name]:
        raise ValueError("corrupt history archive")
    print("M53 independent density effects OK", verify(json.loads(raw), protocol["geometry"]))


if __name__ == "__main__":
    main()
