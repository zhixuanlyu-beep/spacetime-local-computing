"""Independent M38 finite observer, from eight complex coordinates per clock mode.

Uses no experimental modules. A mode vector has slots p+2*g+4*e. Each
component is a pair of ordinary integers and is used only up to common scale.
"""
from functools import lru_cache
from math import gcd, lcm


class Bound(Exception):
    pass


def normed(amp):
    a, b = next(x for x in amp if x != (0, 0))
    values = [(x*a+y*b, y*a-x*b) for x, y in amp]
    factor = gcd(*(i for z in values for i in z))
    return tuple((x//factor, y//factor) for x, y in values)


def rotate(value, angle):
    x, y = value
    return ((x, y), (-y, x), (-x, -y), (y, -x))[angle % 4]


def hadamard(state):
    out = []
    for i in range(0, 8, 2):
        a, b = state[i]
        c, d = state[i+1]
        out.extend([(a+c, b+d), (a-c, b-d)])
    return out


def gate_step(state, k, q, marker, cut, u):
    # Toggle g, split p, clock fast/slow/fast, entangle and optionally
    # unmark the internal arm, analyze, recombine, and feed the port into g.
    moved = [state[i ^ (2*u if cut != "matter" else 0)] for i in range(8)]
    split = hadamard(moved)
    arm = [None]*8
    for i, z in enumerate(split):
        p, g = i % 2, i//2 % 2
        z = rotate(z, k*(p == g))
        z = rotate(z, k*(p != g))
        after = i ^ (4*p if marker != "off" else 0)
        if cut != "clock":
            z = rotate(z, k*(p == g))
        if marker == "erase":
            after ^= 4*p
        arm[after] = rotate(z, q*p)
    final = hadamard(arm)
    out = [final[i ^ (2*(i % 2) if cut != "feedback" else 0)] for i in range(8)]
    if sum(x*x+y*y for x, y in out) != 4*sum(x*x+y*y for x, y in state):
        raise ArithmeticError("mode norm changed")
    return normed(out)


def weights(values):
    d = gcd(*values)
    return tuple(x//d for x in values)


def closure(start, advance, output, bound):
    ids = {start: 0}
    queue, rows = [start], []
    for state in queue:
        targets = []
        for digit in (0, 1):
            following = advance(state, digit)
            if following not in ids:
                if len(queue) == bound:
                    raise Bound(bound)
                ids[following] = len(ids)
                queue.append(following)
            targets.append(ids[following])
        rows.append((output(state), *targets))
    if any(len({x[i] for x in rows}) != len(rows) for i in (1, 2)):
        raise ArithmeticError("permutation failed")
    return rows


def minimize(rows):
    # Refine by suffix length. Assign canonical labels on first appearance
    # in a breadth-first, zero-before-one traversal of the reachable states.
    ids = {}
    colors = [ids.setdefault(obs, len(ids)) for obs, _, _ in rows]
    depth = 0
    while True:
        table = {}
        refined = [table.setdefault((colors[j], colors[a], colors[b]), len(table))
                   for j, (_, a, b) in enumerate(rows)]
        if len(table) == len(set(colors)):
            break
        depth += 1
        colors = refined
    minimal = {}
    for i, (obs, a, b) in enumerate(rows):
        item = (obs, colors[a], colors[b])
        if minimal.setdefault(colors[i], item) != item:
            raise ArithmeticError("unstable equivalence")
    return tuple(minimal.values()), depth


@lru_cache(maxsize=384)
def single(k, q0, q1, marker, cut, limit):
    start = ((1, 0),)+((0, 0),)*7

    def read(state):
        power = [x*x+y*y for x, y in state]
        return weights([a+b for a, b in zip(power[:4], power[4:], strict=True)])

    def evolve(state, digit):
        return gate_step(state, k, (q0, q1)[digit], marker, cut, digit)

    return tuple(closure(start, evolve, read, limit))


def restricted_joints(bins, view):
    a, b, c, d = bins
    if view == "joint":
        return bins
    if view == "p":
        return weights([a+c, b+d])
    if view == "g":
        return weights([a+b, c+d])
    raise ValueError("unknown terminal view")


@lru_cache(maxsize=4096)
def average(values):
    denominators = tuple(map(sum, values))
    scale = lcm(*denominators)
    return weights([sum(n*(scale//d) for n, d in zip(column, denominators, strict=True))
                    for column in zip(*values, strict=True)])


def combined(dev, view, limits):
    clock, q, marker, cut = dev.split("/")
    modes = range(4) if clock == "z" else [int(clock[1])]
    parts, sizes = [], []
    for k in modes:
        rows = single(k, int(q[0]), int(q[-1]), marker, cut, limits["sector"])
        observed = [(restricted_joints(bins, view), a, b) for bins, a, b in rows]
        reduced, _ = minimize(observed)
        parts.append(reduced)
        sizes.append([len(rows), len(reduced)])

    def evolve(states, bit):
        return tuple(part[i][1+bit] for part, i in zip(parts, states, strict=True))

    def read(states):
        return average(tuple(part[i][0] for part, i in zip(parts, states, strict=True)))

    full = closure((0,)*len(parts), evolve, read, limits["product"])
    table, depth = minimize(full)
    return {"modes": sizes, "states": len(table), "depth": depth, "tuples": len(full)}, table
