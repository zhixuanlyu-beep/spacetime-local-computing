"""M46 pulse checks and counterexample at the minimum legal ring size."""
from collections import Counter
from hashlib import sha256
from itertools import product

import numpy as np

from .chamber import Cut, Ring
from .chamber_field import Setting, arrays, cycle, gate, predicted
from .chamber_law import instructions
from .coherent_pulse import sectors, step, weight
from .evidence import canonical
from .pulse_order import SHARED


def patches():
    """Test both polarities even for local patches outside the issuer image."""
    ring = Ring(2, 2)
    a = ring.a
    results = Counter()
    pairs = ((0, -1), (2, -1), (1, -1), (2, 1), (1, 0), (3, 1))
    for (code, chord), half, exterior, u, q in product(pairs, range(2), range(4), range(2), range(4)):
        black = ((code >> 1) << a.fast | (code & 1) << a.middle
                 | (exterior >> 1) << (a.fast-1) | (exterior & 1))
        state = Cut(black, (chord, -1), half, (u,))
        mode = Setting(q)
        results["patches"] += 1
        for x, ctrl, v in product((a.fast, a.middle, a.center), (SHARED, 0, 1), range(32)):
            init = {v: (1, 0)}
            (other, block, sign, power), = sectors(ring, state, x, ctrl, 0, mode, init)
            if weight({other: block}) != 1 << power:
                raise ArithmeticError("local norm")
            results[{0: "fixed", 1: "forward", -1: "reverse"}[sign]] += 1
            results["hadamard"] += power
            for k, (re, im) in block.items():
                (old, adjoint, direction, degree), = sectors(
                    ring, other, x, ctrl, 0, mode, {k: (1, 0)})
                if (old != state or direction != -sign or degree != power
                        or adjoint.get(v) != (re, -im)):
                    raise ArithmeticError("pulse is not self-adjoint")
            old, degree = step(ring, {other: block}, (x, ctrl), 0, mode, unscale=True)
            if old != {state: init} or degree != power:
                raise ArithmeticError("pulse square")
    return dict(results)


def prefix_pair(mode, u, ranks):
    """Use a common codomain chart labelled by the *retained* g.

    At internal cuts the graph is determined by that bit, the supplied
    ideal and material. This chart is not a trace over the graph.
    """
    if ranks == (0, 0):
        return tuple(((v, 1, 0),) for v in range(32)), 0
    full = ranks == (7, 7)
    if not full and not all(1 <= k <= 6 for k in ranks):
        raise ValueError("the endpoints must be shared")
    columns = []
    for v in range(32):
        h = (v >> 1 & 1) ^ u
        partial = instructions(h)[:ranks[h]]
        actions = ["drive", "H", *cycle(partial, mode)]
        if full:
            actions += ["H", "feed"]
        state = {v: (1, 0)}
        for name in actions:
            state = gate(state, name, u, mode, False)
        if not full and any((i >> 1 & 1) != h for i in state):
            raise ArithmeticError("selector changed in the interior")
        columns.append(tuple((i, *state[i]) for i in sorted(state)))
    return tuple(columns), 1+int(full)


def grams():
    ranks = [(0, 0), *product(range(1, 7), repeat=2), (7, 7)]
    hashes = {}
    for q, u, (a, b) in product(range(4), range(2), ranks):
        mode = Setting(q)
        matrix, n = prefix_pair(mode, u, (a, b))
        if n == 2 and matrix != predicted(mode, u):
            raise ArithmeticError("completed field")
        x, y = arrays(matrix)
        for r, i in ((x, y), (x.T, -y.T)):
            if (np.any(r.T @ i-i.T @ r)
                    or not np.array_equal(r.T @ r+i.T @ i, (1 << n)*np.eye(32, dtype=np.int64))):
                raise ArithmeticError("prefix Gram matrix")
        hashes[f"{q}/{u}/{a}/{b}"] = sha256(canonical(matrix)).hexdigest()
    return hashes


def collision():
    """Naive fresh waits fail even on an ordinary, unmarked neighbor."""
    ring = Ring(2, 2)
    x = ring.slow[0]
    first = ring.entrance(0, (0,))
    second = ring.move(first, x, (0, 0))
    if second is None or first == second or ring.move(second, x, (0, 0)) is not None:
        raise ArithmeticError("collision not witnessed")
    ring.audit(first)
    ring.audit(second)
    kets = (first, second)
    # Label the flag and the graph as separate tensor factors.
    def flagged(i, flag):
        return (1-i, 1-flag) if i == flag else (i, flag)

    if any(flagged(*flagged(i, j)) != (i, j) for i, j in product(range(2), repeat=2)):
        raise ArithmeticError("flag rule is not a permutation")
    coherent = []
    for sign in (1, -1):
        p = {first: {0: (1, 0)}, second: {0: (sign, 0)}}
        after, _ = step(ring, p, (x, SHARED), 0, Setting(0))
        old, _ = step(ring, after, (x, SHARED), 0, Setting(0))
        if old != p or after != {second: p[first], first: p[second]}:
            raise ArithmeticError("two-way exchange")
        coherent.append(weight(after)//weight(p))
    naive = [kets.index(ring.move(state, x, (0, 0)) or state) for state in kets]
    records = [flagged(i, 0) for i in range(2)]
    if naive != [i for i, j in records] or len(set(records)) != 2:
        raise ArithmeticError("recorded rule")
    return {"s": 2, "t": 2, "word": 0, "site": x, "black": [s.black for s in kets],
            "naive": naive, "flagged": records, "two_way": [1, 0],
            "norm_squared_plus_minus": {"naive": [(1+z)**2//2 for z in (1, -1)],
                                         "flagged": [1, 1], "two_way": coherent}}
