"""Independent M48 reference. Two local visits and actual clock positions per arm."""
from functools import lru_cache

from check_observer_graphs import require
from sector_model import average, closure, hadamard, minimize, normed, rotate, weights


def masses(initial):
    # Direct Parseval evaluation via cyclic autocorrelation.
    corr = []
    for d in range(4):
        parts = []
        for j, (a, b) in enumerate(initial):
            x, y = initial[(j+d) % 4]
            parts.append((a*x+b*y, a*y-b*x))
        corr.append(tuple(sum(col) for col in zip(*parts, strict=True)))
    bins = []
    for k in range(4):
        row = [rotate(c, k*d) for d, c in enumerate(corr)]
        n, imaginary = map(sum, zip(*row, strict=True))
        require(n >= 0 and not imaginary, "mode weight")
        bins.append(n)
    return weights(bins)


def visit(state, k, u, analyzer, marker):
    start = hadamard([state[j ^ (2*u)] for j in range(8)])
    field = [None]*8
    for i, z in enumerate(start):
        arm, switch = i & 1, i//2 % 2
        turns = 0
        for half in (0, 1):
            p = arm ^ half
            chord = switch ^ half
            for event in ("FWF" if chord else "FW"):
                turns += k*int("FW"[p] == event)
        tag = int(marker == "keep" and arm)
        field[i ^ (4*tag)] = rotate(z, turns+analyzer*arm)
    result = hadamard(field)
    return normed([result[i ^ (2*(i & 1))] for i in range(8)])


@lru_cache(maxsize=256)
def track(k, phases, marker, view, cap):
    seed = ((1, 0),)+((0, 0),)*7

    def observe(v):
        out = [0]*(4 if view == "joint" else 2)
        for index, (a, b) in enumerate(v):
            p, g = index & 1, index//2 % 2
            j = {"joint": index % 4, "parity": p ^ g, "p": p, "g": g}[view]
            out[j] += a*a+b*b
        return weights(out)

    graph = closure(seed, lambda v, u: visit(v, k, u, int(phases[u]), marker), observe, cap)
    return minimize(graph)[0]


def reference(key, cfg):
    name, phases, marker, view = key.split("/")
    w = masses(cfg["clocks"][name])
    pieces = [(n, track(k, phases, marker, view, cfg["limits"]["sector"]))
              for k, n in enumerate(w) if n]

    def joint(states):
        return average(tuple(row[x][0] for x, (n, row) in zip(states, pieces, strict=True)
                             for _ in range(n)))

    def transition(states, letter):
        return tuple(t[x][1+letter] for x, (_, t) in zip(states, pieces, strict=True))

    rows = closure((0,)*len(pieces), transition, joint, cfg["limits"]["product"])
    table = minimize(rows)[0]
    return table, {"weights": list(w), "modes": [len(t) for _, t in pieces],
                   "product": len(rows), "minimal": len(table)}
