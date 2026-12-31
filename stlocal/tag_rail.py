"""M69. A unitary outgoing/incoming tag rail with reflecting endpoints.

A basis key is (matter, actual center count, environment integer).
A_i is bit 2i, B_i bit 2i+1. Chronology never enters the rotation.
"""
from collections import Counter, defaultdict
from functools import lru_cache

from .evidence import check
from .weak_records import advance, interval, start as density_start


def initial(j):
    return {(0, 0, 0): (1, 0), (1, 0, 0): ((1, 0), (0, 1), (-1, 0), (0, -1))[j]}


def add(out, key, x, y):
    a, b = out.get(key, (0, 0))
    out[key] = a+x, b+y


def mixer(q):
    out = {}
    for (b, y, reg), (a, c) in q.items():
        add(out, (0, y, reg), a, c)
        add(out, (1, y, reg), (-a if b else a), (-c if b else c))
    return {k: v for k, v in out.items() if v != (0, 0)}


def couple(q, tag, back=False):
    """Real rotation with integer numerator. The inverse flips its sine."""
    p, t, d = interval(tag)
    s = -t if back else t
    out = {}
    for (b, y, reg), (a, c) in q.items():
        if not b:
            out[0, y, reg] = d*a, d*c
            continue
        add(out, (1, y, reg), p*a, p*c)
        transfer = -s if reg & 1 else s
        add(out, (1, y, reg ^ 1), transfer*a, transfer*c)
    return {k: v for k, v in out.items() if v != (0, 0)}


@lru_cache(maxsize=None)
def swaps(L, high, back):
    if L < 0:
        raise ValueError("negative environment length")
    across = [(2*i, 2*i+3) for i in range(L)]
    within = [(2*i, 2*i+1) for i in range(L+1)]
    layers = (within, across) if back else (across, within)
    return tuple(pair for layer in layers for pair in (reversed(layer) if high else layer))


@lru_cache(maxsize=131072)
def move(reg, L, high=False, back=False):
    for a, b in swaps(L, high, back):
        if ((reg >> a) ^ (reg >> b)) & 1:
            reg ^= (1 << a) | (1 << b)
    return reg


def roll(q, L, high, back):
    return {(b, y, move(mask, L, high, back)): z for (b, y, mask), z in q.items()}


def encounter(q, tag, L, high=False, back=False):
    if back:
        q = couple(roll(mixer(q), L, high, True), tag, True)
        return {(b, y-8+b, e): z for (b, y, e), z in q.items()}
    q = {(b, y+8-b, e): z for (b, y, e), z in q.items()}
    return mixer(roll(couple(q, tag), L, high, False))


def trace(q, n):
    blocks = defaultdict(list)
    for (b, y, reg), amp in q.items():
        blocks[reg].append((b, 8*n-y, *amp))
    acc = {}
    for col in blocks.values():
        for b, x, a, t in col:
            for f, y, p, s in col:
                add(acc, (b, x, f, y), a*p+t*s, t*p-a*s)
    return {key: v for key, v in acc.items() if v != (0, 0)}


def run(tag, j, L, steps, fresh):
    reads, costs = [], Counter()
    q = q2 = initial(j)
    rho = density_start(j)
    norm = 2
    scale = tag[2]
    width = 2*(L+1)
    site = (1 << width)-1
    for n in range(1, steps+1):
        q = encounter(q, tag, L)
        q2 = encounter(q2, tag, L, True)
        if q != q2:
            raise ArithmeticError("disjoint rail actions changed the output")
        norm *= 2*scale**2
        if sum(a*a+b*b for a, b in q.values()) != norm:
            raise ArithmeticError("rotation not normalized")
        if any(reg & ~site for _, _, reg in q):
            raise ArithmeticError("rail overflow")
        values = [[0]*(n+1) for _ in range(2)]
        for (b, y, _), (a, c) in q.items():
            values[b][8*n-y] += a*a+c*c
        expected = fresh[n-1]["joint"]
        full = trace(q, n)
        rho = advance(rho, tag)
        same = full == {idx: (a*scale**n, b*scale**n) for idx, (a, b) in rho.items()}
        mass = [x+y for x, y in zip(*values, strict=True)]
        target = [(x+y)*scale**n for x, y in zip(*expected, strict=True)]
        if n <= width and not (same and mass == target):
            raise ArithmeticError("record changed before reuse")
        reads.append({"n": n, "joint": values, "norm": norm, "support": len(q),
                      "fresh_state": same, "fresh_position": mass == target})
        costs.update(reads=1, independent=int(n <= width), old=int(n > width),
                     changed_state=int(not same), changed_point=int(mass != target),
                     swaps=len(swaps(L, False, False)))
    for _ in range(steps):
        q = encounter(q, tag, L, False, True)
        q2 = encounter(q2, tag, L, True, True)
    if q != q2 or q != {key: (a*norm//2, b*norm//2) for key, (a, b) in initial(j).items()}:
        raise ArithmeticError("environment or source was not returned")
    costs.update(orders=2, distinct=int(L > 0))
    return reads, costs


def rail_trials(cfg, fresh):
    records, report = {}, {}
    for L in (7, 0, 1, 2):
        length = 7 if L == 7 else 16
        rows, meter = {}, Counter()
        for tag in cfg["overlaps"]:
            key = f"{tag[0]}/{tag[2]}"
            for j in cfg["phases"]:
                history, work = run(tag, j, L, length, fresh[key]["density"][str(j)])
                rows[f"{key}/{j}"] = history
                meter.update(work)
        records[str(L)] = {"forward": [swaps(L, i, False) for i in (0, 1)],
                           "inverse": [swaps(L, i, True) for i in (0, 1)], "runs": rows}
        report[str(L)] = dict(meter, cells=2*L+2)
    return records, report
