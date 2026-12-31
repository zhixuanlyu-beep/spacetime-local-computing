"""M66. Cross-context distinguishability at a matched O cut.

Use the two conditional R vectors for D=B=0,1. The local state is block
diagonal in D, while a privileged full measurement keeps relative phase.
All entries below are integers before division by the common norm.
"""
from collections import Counter
from itertools import combinations

from .access_law import Term, advance, initial, interval
from .access_vectors import pure, step
from .evidence import check
from .observer_permits import Permits
from .observer_wave import Apparatus
from .readout_search import PRICES, candidates, parity
from .readout_source import partial, trace


def blocks(state):
    out = [{}, {}]
    for (tag, bit, slot), pair in state.items():
        if tag:
            raise ValueError("external reference not in M66 source")
        out[bit][slot] = pair
    return out


def vector(q, r):
    return [[(3*d << r)+slot, x, y] for d, part in enumerate(q)
            for slot, (x, y) in sorted(part.items())]


def dot(left, right):
    a = b = 0
    for slot, (x, y) in left.items():
        if slot in right:
            c, d = right[slot]
            a += x*c+y*d
            b += x*d-y*c
    return a, b


def products(lhs, rhs):
    """Unnormalized Tr(rho_DR sigma_DR) and Tr(rho_BDR sigma_BDR)."""
    a, b = dot(lhs[0], rhs[0])
    c, d = dot(lhs[1], rhs[1])
    return a*a+b*b+c*c+d*d, (a+c)**2+(b+d)**2


def rays(v, w):
    # Coherent within each source; a different global phase per source is harmless.
    data = {i: (x, y) for i, x, y in v}
    ref = {i: (x, y) for i, x, y in w}
    if not data or data.keys() != ref.keys():
        return False
    p, q = dot(data, ref)
    norm = dot(data, data)[0]
    return norm == dot(ref, ref)[0] and p*p+q*q == norm**2


def order(key):
    word, flip = key
    return (sum(PRICES[c] for c in word), tuple("IZXY".index(c) for c in word), flip)


def observers(r, u, stop):
    """Propagate all input separating and fixed signs in two cosets."""
    words = [initial(u, q) for q in range(1 << r)]
    flags = [Term(0, 0, 0, q, 0) for q in range(1, 1 << r)]
    pair = [pure(r, u, a, False) for a in (0, 1)]
    for m in range(1, stop+1):
        words = [advance(w, r, u) for w in words]
        flags = [advance(w, r, u) for w in flags]
        pair = [step(v, r, u) for v in pair]
        yield {"u": u, "m": m, "pair": [blocks(v) for v in pair],
               "words": {w.local(r) for w in words if not w.x},
               "flags": {w.local(r) for w in flags if not w.x}}


def source(r, cfg, training):
    rows, counts, failures = [], Counter(), []
    layout = cfg["checks"]["layout"]
    device = Apparatus(Permits(*layout[:3]))
    physical = {4: 8, 5: 6, 6: 6, 9: 4}.get(r)
    for u in cfg["sectors"]:
        readings = list(observers(r, u, cfg["cuts"][1]))
        for row in readings:
            m = row["m"]
            pair = [vector(q, r) for q in row["pair"]]
            words = row["words"]
            if bool(words) != (m % interval(r, u) != 0):
                failures.append(["individual", u, m])
            if m <= r:
                expected = ("I"*(r+2-m)+"Z"+"I"*(m-1), 0)
                counts["fresh"] += 1
                if expected not in words:
                    failures.append(["fresh", u, m])
            if words:
                test(pair, min(words, key=order))
            if r <= 3:
                for a, sample in enumerate(training[f"{r}/{u}"]):
                    check(rays(pair[a], sample["reads"][m-1]["vector"]), True)
                    check(sample["reads"][24]["p2"], 2*a)
                    counts["trained_columns"] += 1
                sep, fixed = [], []
                for _, word in candidates(r, "local"):
                    a, b = (parity(v, word) for v in pair)
                    if a != 1 and b != 1:
                        (fixed if a == b else sep).append((word, a//2))
                    counts["brute_pairs"] += 1
                check(sorted(sep), sorted(words))
                check(sorted(fixed), sorted(row["flags"]))
                if sep:
                    check(sep[0], min(words, key=order))
        if physical:
            for a in (0, 1):
                j = (u+2*a) % 4
                for asynchronous in (False, True):
                    frames, changed = trace(device, layout, u, r, j, physical, asynchronous)
                    counts["reversed"] += 1
                    counts["changed_order"] += int(changed)
                    for m, frame in enumerate(frames):
                        q = readings[m]["pair"][a]
                        groups = {d: [[(d << r)+i, x, y] for i, (x, y) in state.items()]
                                  for d, state in enumerate(q)}
                        check(frame["local"], partial(groups))
                        if not asynchronous:
                            check(rays(vector(q, r), frame["vector"]), True)
                        counts["physical_columns"] += 1
        rows.extend(readings)
    return rows, dict(counts), failures


def test(pair, word, fixed=False):
    name, flip = word
    check([parity(q, name) for q in pair], [2*flip, 2*(flip if fixed else 1-flip)])


def switch(first, second):
    """A common context flag of opposite fixed signs, independent of the label."""
    other = second["flags"]
    return min(((w, f) for w, f in first["flags"] if (w, 1-f) in other),
               key=order, default=None)


def matrix(rows, r, failures):
    # Direction matters. Matrix entry [i][j] compares 1 at i against 0 at j.
    data, totals = [], Counter()
    for i, left in enumerate(rows):
        line = []
        for j, right in enumerate(rows):
            m, n = left["m"], right["m"]
            pos = products(left["pair"][1], right["pair"][0])
            if i == j:
                check(bool(pos[0]), not left["words"])
                check(pos[1], 0)
            if left["u"] == right["u"] and m < n and (n <= r or n == m+1):
                key = "fresh_pairs" if n <= r else "adjacent"
                totals[key] += 1
                if (pos[1] << (n-m)) != 1 << (m+n+2):
                    failures.append([key, left["u"], m, n])
            line.append(pos)
        data.append(line)
    return data, dict(totals)


def word_for(rows, members):
    if not members:
        return None
    shared = set(rows[members[0]]["words"])
    for i in members[1:]:
        shared.intersection_update(rows[i]["words"])
        if not shared:
            return None
    return min(shared, key=order, default=None)


def conflict(matrix, members, k):
    for i in members:
        for j in members:
            if matrix[i][j][k]:
                return [i, j]
    return None


def classify(rows, mat, members):
    """Include self-conflicts. A promise of individual access is a different task."""
    common = word_for(rows, members)
    full = conflict(mat, members, 1)
    local = conflict(mat, members, 0)
    hidden = next((i for i in members if not rows[i]["words"]), None)
    if common:
        check(local, None)
    if full and not local:
        raise ArithmeticError("joint discrimination failed despite local success")
    kind = ("word" if common else "measurement_only" if not local else
            "hidden_member" if hidden is not None else "conflict")
    return dict(members=members, kind=kind, word=common, local=local, full=full, hidden=hidden)


def groups(rows):
    """Ordinary public context, followed separately by all two-context promises."""
    for i in range(len(rows)):
        yield "known", [i]
    for m in sorted({v["m"] for v in rows}):
        column = [i for i, v in enumerate(rows) if v["m"] == m]
        yield "cut", column
        for parity_bit in (0, 1):
            yield "cut_parity", [i for i in column if rows[i]["u"] % 2 == parity_bit]
    for u in sorted({v["u"] for v in rows}):
        yield "sector", [i for i, v in enumerate(rows) if v["u"] == u]
    yield "all", list(range(len(rows)))
    for pair in combinations(range(len(rows)), 2):
        yield "pair", list(pair)
