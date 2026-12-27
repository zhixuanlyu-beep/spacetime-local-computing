"""Learn rational predictive coordinates from terminal word queries only.

This module has no simulator, optical or verification dependencies. A linear
form is stored as (positive denominator, tuple of signed integer coefficients).
Each coordinate is a numerator of an observed suffix probability on one grid.
"""
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from math import gcd, lcm


class Stop(Exception):
    pass


def shortlex(word):
    return len(word), word


def seeds(depth):
    return {"".join(w) for n in range(depth+1) for w in product("01", repeat=n)}


def independent(rows, limit):
    """First independent rows and pivot columns by exact integer row operations."""
    chosen, columns, echelon = [], [], []
    for i, row in enumerate(rows):
        v = list(row)
        for j, basis in zip(columns, echelon, strict=True):
            if v[j]:
                d = gcd(v[j], basis[j])
                a, b = basis[j]//d, v[j]//d
                v = [a*x-b*y for x, y in zip(v, basis, strict=True)]
        j = next((q for q, z in enumerate(v) if z), None)
        if j is not None:
            if len(chosen) >= limit:
                raise Stop("rank")
            d = gcd(*v)
            chosen.append(i)
            columns.append(j)
            echelon.append([x//d for x in v])
    return chosen, columns


def form(vector):
    den = lcm(*(x.denominator for x in vector))
    return den, tuple(int(x*den) for x in vector)


def solve(left, right):
    """For rows v return forms F such that F(left[i]) = right[i]."""
    n = len(left)
    if (not n or len(right) != n or any(len(r) != n for r in left)
            or any(len(r) != len(right[0]) for r in right)):
        raise ValueError("bad matrix dimensions")
    a = [list(map(Fraction, (*l, *r))) for l, r in zip(left, right, strict=True)]
    for j in range(n):
        k = next((i for i in range(j, n) if a[i][j]), None)
        if k is None:
            raise Stop("singular")
        a[k], a[j] = a[j], a[k]
        q = a[j][j]
        a[j] = [z/q for z in a[j]]
        for i, row in enumerate(a):
            c = row[j]
            if i != j and c:
                a[i] = [x-c*y for x, y in zip(row, a[j], strict=True)]
    return tuple(form(col) for col in zip(*(row[n:] for row in a), strict=True))


def apply(forms, vector):
    outputs = []
    for d, coeff in forms:
        value = sum(x*y for x, y in zip(coeff, vector, strict=True) if x)
        outputs.append(value//d if value % d == 0 else Fraction(value, d))
    return tuple(outputs)


def predict(model):
    """Memoization is only for the external checker, not predictor memory."""
    @lru_cache(maxsize=None)
    def at(w):
        if not w:
            return tuple(model["initial"])
        return apply(model["moves"][int(w[-1])], at(w[:-1]))
    return lambda w: apply(model["output"], at(w))


def on_grid(bins, scale):
    total = sum(bins)
    if total <= 0 or any(type(x) is not int or x < 0 or x*scale % total for x in bins):
        raise ValueError("off-grid observation")
    return tuple(scale*x//total for x in bins)


def learn(ask, depth, limits, *, repair=None):
    prefixes, suffixes = seeds(depth), seeds(depth)
    answers = {}
    history, requests, scale = [], 0, 1

    def query(word):
        nonlocal requests, scale
        requests += 1
        if len(word) > limits["length"]:
            raise Stop("length")
        if word not in answers:
            if len(answers) == limits["queries"]:
                raise Stop("queries")
            value = tuple(ask(word))
            if not value or any(type(v) is not int or v < 0 for v in value) or not sum(value):
                raise ValueError("invalid sensor")
            answers[word] = value
            scale = lcm(scale, sum(value)//gcd(*value))
        return answers[word]

    def fit():
        bins = len(query(""))
        last = None
        for _ in range(limits["refinements"]+1):
            p, s = sorted(prefixes, key=shortlex), sorted(suffixes, key=shortlex)
            # A whole row has a common factor; row scaling preserves pivots.
            def row(w):
                batch = [query(w+z) for z in s]
                return [x for values in batch for x in on_grid(values, scale)]

            indices, pivots = independent((row(w) for w in p), limits["rank"])
            basis = [p[i] for i in indices]
            probes = [(s[j//bins], j % bins) for j in pivots]
            history.append({"rows": len(p), "suffixes": len(s), "rank": len(basis),
                            "queries": len(answers)})
            if len(basis) == last:
                # At stable rank the lexicographic basis may have changed.
                # Acquire every entry before fitting on the final scale.
                for prefix in basis:
                    for u in ("", "0", "1"):
                        for z, _ in probes:
                            query(prefix+u+z)
                if repair and repair(basis, probes, answers, query, prefixes, suffixes, scale):
                    continue
                break
            last = len(basis)
            prefixes.update(w+u for w in basis for u in "01")
            suffixes.update(u+z for z, _ in probes for u in "01")
        else:
            raise Stop("refinements")
        def coordinates(prefix):
            return tuple(on_grid(answers[prefix+z], scale)[j] for z, j in probes)

        base = [coordinates(w) for w in basis]
        moves, inverses = [], []
        for u in "01":
            after = [coordinates(w+u) for w in basis]
            moves.append(solve(base, after))
            inverses.append(solve(after, base))
        readout = solve(base, [on_grid(answers[w], scale) for w in basis])
        return {"prefixes": basis, "probes": probes, "scale": scale, "initial": coordinates(""),
                "moves": moves, "inverse": inverses, "output": readout}

    try:
        model = fit()
        endpoint = predict(model)
        misses = [w for w, v in answers.items() if endpoint(w) != on_grid(v, scale)]
        result = {"model": model, "training_errors": len(misses),
                  "first_error": min(misses, key=shortlex, default=None)}
    except Stop as exc:
        result = {"limit": str(exc)}
    raw = json.dumps(list(answers.items()), separators=(",", ":")).encode()
    return {**result, "history": history, "requests": requests, "queries": len(answers),
            "symbols": sum(map(len, answers)), "longest": max(map(len, answers), default=0),
            "transcript": sha256(raw).hexdigest()}
