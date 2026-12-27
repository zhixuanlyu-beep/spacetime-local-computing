"""M48 grading only: independent clock-mode construction and phase recurrence."""
from fractions import Fraction
from functools import lru_cache
from math import gcd, lcm

from .packet import Device, phase
from .predictive import apply
from .readout_machine import minimize
from .spectral_observer import reference


def primitive(nums):
    factor = gcd(*nums)
    if not factor or min(nums) < 0:
        raise ValueError("invalid distribution")
    return tuple(x//factor for x in nums)


def weights(clock):
    """Projection on the four S eigenvectors, retaining only diagonal mode weights."""
    masses = []
    for k in range(4):
        coeffs = [phase(a, b, k*j) for j, (a, b) in enumerate(clock)]
        masses.append(sum(x for x, y in coeffs)**2+sum(y for x, y in coeffs)**2)
    if sum(masses) != 4*sum(x*x+y*y for x, y in clock):
        raise ArithmeticError("Parseval")
    return primitive(masses)


def marginal(bins, view):
    a, b, c, d = bins
    return primitive({"joint": bins, "p": (a+c, b+d), "g": (a+b, c+d),
                      "parity": (a+d, b+c)}[view])


@lru_cache(maxsize=64)
def sector(k, phases, marker, bound):
    # In M43 each arm's ticks plus M34's corresponding ticks equal four.
    # On the four-cycle the M34 equations therefore run with frequency -k.
    pair = tuple(Device(f"k{(-k) % 4}", int(q), marker) for q in phases)
    raw = reference(pair, bound, ("joint",))
    return raw.get("tables", {}).get("joint")


@lru_cache(maxsize=4096)
def mix(rows, masses):
    d = lcm(*(sum(row) for row in rows))
    nums = [sum(v*w*(d//sum(row)) for v, row, w in zip(col, rows, masses, strict=True))
            for col in zip(*rows, strict=True)]
    return primitive(nums)


def combine(tables, masses, bound):
    start = (0,)*len(tables)
    queue, known, result = [start], {start: 0}, []
    for x in queue:
        rows = [table[j] for table, j in zip(tables, x, strict=True)]
        out = mix(tuple(tuple(r[0]) for r in rows), masses)
        dests = []
        for u in (1, 2):
            y = tuple(r[u] for r in rows)
            if y not in known:
                if len(queue) >= bound:
                    return None
                known[y] = len(queue)
                queue.append(y)
            dests.append(known[y])
        result.append((out, *dests))
    if any(len({r[j] for r in result}) != len(result) for j in (1, 2)):
        raise ArithmeticError("non-permutation of product")
    return result


def table_for(key, cfg):
    clock, phases, marker, view = key.split("/")
    masses = weights(cfg["clocks"][clock])
    inputs = []
    for k, weight in enumerate(masses):
        if weight:
            source = sector(k, phases, marker, cfg["limits"]["sector"])
            if source is None:
                return {"limit": "sector", "k": k}, None
            inputs.append(minimize([(marginal(bins, view), x, y) for bins, x, y in source]))
    meta = {"weights": masses, "modes": list(map(len, inputs))}
    rows = combine(inputs, tuple(m for m in masses if m), cfg["limits"]["product"])
    if rows is None:
        return dict(meta, limit="product"), None
    minimal = minimize(rows)
    return dict(meta, product=len(rows), minimal=len(minimal)), minimal


def rotate(state, u, reverse=False):
    t, x, y = state
    a, b = (Fraction(3, 5), Fraction(4, 5)) if u == "0" else (0, 1)
    if reverse:
        b = -b
    return t, a*x-b*y, b*x+a*y


def phase_point(word, initial=(1, 1, 0)):
    state = initial
    for u in word:
        state = rotate(state, u)
    return state


def path_value(state, j):
    t, x, _ = state
    return Fraction(t+(1-2*j)*x, 2)


def phase_bins(w):
    p = path_value(phase_point(w), 0)
    return p.numerator, p.denominator-p.numerator


def phase_proof(trial):
    """Intertwine each learned rational map with a three-dimensional rotation."""
    if "limit" in trial:
        return {"result": "limit", "reason": trial["limit"]}
    model = trial["model"]
    scale = model["scale"]

    def image(state):
        return tuple(scale*path_value(phase_point(z, state), j) for z, j in model["probes"])

    if image((1, 1, 0)) != tuple(model["initial"]):
        return {"result": "wrong", "equation": "start"}
    for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        src = image(axis)
        if apply(model["output"], src) != tuple(scale*path_value(axis, j) for j in (0, 1)):
            return {"result": "wrong", "equation": "read"}
        for j, u in enumerate("01"):
            dst = image(rotate(axis, u))
            if apply(model["moves"][j], src) != dst or apply(model["inverse"][j], dst) != src:
                return {"result": "wrong", "equation": "action"+u}
    # Three observed prefix rows must themselves be independent.
    rows = [image(phase_point(w)) for w in model["prefixes"]]
    if len(rows) != 3 or any(len(row) != 3 for row in rows):
        return {"result": "wrong", "equation": "rank"}
    (a, b, c), (d, e, f), (g, h, i) = rows
    minor = (a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g))/scale**3
    if not minor or trial["training_errors"]:
        raise ArithmeticError("bad challenge certificate")
    return {"result": "exact", "rank": 3, "minor": [minor.numerator, minor.denominator],
            "generators": 2, "axes": 3}


def obstruction(bits):
    # Re((3+4i)^n) obeys a_n=6a_(n-1)-25a_(n-2). For n>=1 it is
    # always 3 modulo 5. Thus the reduced denominator is exactly 5^n.
    a, c, rows = 1, 3, []
    for k in range(13):
        v = phase_bins("0"*k)
        if (sum(v) != 5**k or 2*v[0]-sum(v) != a or k and a % 5 != 3):
            raise ArithmeticError("incorrect rational phase recurrence")
        rows.append(v)
        a, c = c, 6*c-25*a
    return {"zeros": rows, "first_over": next(j for j, v in enumerate(rows) if sum(v).bit_length() > bits)}
