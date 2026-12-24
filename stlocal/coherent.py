"""Sparse finite matching operators. Each dictionary maps basis kets to amplitudes.

All stored coefficients are Gaussian integer numerators. Two Hadamards
supply a fixed factor 1/2 per visit. No amplitudes are pruned by tolerance.
"""
from collections import defaultdict
from functools import lru_cache
from itertools import product

from .junction import Junction, RAILS, match, rewire

ROLES = ("A", "B")
GRAPHS = tuple(match(ROLES, g) for g in range(2))
PACKETS = tuple(product(range(2), range(16)))
BASIS = tuple(product(range(2), range(2), range(16), range(16)))
PHASE = (1, 1j, -1, -1j)


def graph_index(edges, roles=ROLES, rails=RAILS):
    """Canonicalize an unordered set of edges relative to named port roles."""
    if (len(edges) != 2 or len(set(roles)) != 2 or len(set(rails)) != 2
            or len(roles) != 2 or len(rails) != 2):
        raise ValueError("expected two sources and two rails")
    try:
        normalized = tuple(sorted((ROLES[roles.index(a)], RAILS[rails.index(b)]) for a, b in edges))
        return GRAPHS.index(normalized)
    except (ValueError, IndexError) as exc:
        raise ValueError("invalid port matching") from exc


@lru_cache(maxsize=4)
def switch(g, control):
    return graph_index(rewire(GRAPHS[g], control))


def nonzero(vector):
    return {key: z for key, z in vector.items() if z != 0}


def apply(columns, vector):
    result = defaultdict(complex)
    for x, a in vector.items():
        for y, b in columns[x].items():
            result[y] += a*b
    return nonzero(result)


def norm2(vector):
    if any(z.real != int(z.real) or z.imag != int(z.imag) for z in vector.values()):
        raise ValueError("nonintegral amplitude")
    return sum(int(z.real)**2 + int(z.imag)**2 for z in vector.values())


def audit(forward, inverse, basis, denominator):
    """Both Gram products and a separately generated backward circuit."""
    valid = set(basis)
    transpose = {x: {} for x in basis}
    if set(forward) != valid or set(inverse) != valid:
        raise ValueError("incomplete basis")
    for x, col in forward.items():
        if not set(col) <= valid:
            raise ValueError("leaked into an invalid graph or packet")
        for y, z in col.items():
            if (complex(int(z.real), int(z.imag)) != z or z == 0
                    or abs(z.real) > denominator or abs(z.imag) > denominator):
                raise ValueError("expected bounded integer components")
            transpose[y][x] = z.conjugate()
    if inverse != transpose:
        raise ValueError("generated inverse disagrees with adjoint")
    for x in basis:
        target = {x: denominator**2}
        if apply(transpose, forward[x]) != target or apply(forward, transpose[x]) != target:
            raise ValueError("Gram identity failed")
    return sum(map(len, forward.values()))


def words(lengths):
    router = Junction(lengths)
    start = router.start(0, 0, (0,)*sum(lengths))
    forward = router.walks(start)
    backward = router.walks(forward[0].end, True)

    def extract(walks):
        if any(w.blocked for w in walks):
            raise ValueError("insufficient buffer")
        return tuple(sorted("".join(i for i in w.events if i in RAILS) for w in walks))

    f, b = extract(forward), extract(backward)
    if tuple(sorted(i[::-1] for i in f)) != b:
        raise ValueError("missing inverse schedules")
    return f


def tick(code, rail, backward=False):
    """One physical site consults only its own rail, and never the graph bit."""
    if rail not in RAILS or code not in range(16):
        raise ValueError("invalid packet or rail")
    if RAILS[code >> 3] != rail:
        return code
    clock = ((code >> 1) + (-1 if backward else 1)) % 4
    return (code & 9) | (clock << 1)


@lru_cache(maxsize=1024)
def flight(g, code, word, backward=False):
    """The returning particle is decoded at the same switch that launched it."""
    edges = GRAPHS[g]
    physical = dict(edges)[ROLES[code >> 3]]
    moving = (RAILS.index(physical) << 3) | (code & 7)
    for rail in word:
        moving = tick(moving, rail, backward)
    label = {rail: name for name, rail in edges}[RAILS[moving >> 3]]
    return (ROLES.index(label) << 3) | (moving & 7)


def mixer(vector, axis):
    out = defaultdict(complex)
    for (g, code), value in vector.items():
        if axis == "graph":
            out[0, code] += value
            out[1, code] += -value if g else value
        elif axis == "path":
            out[g, code & 7] += value
            out[g, code | 8] += -value if code & 8 else value
        else:
            raise ValueError("unknown mixer")
    return nonzero(out)


def visit(word, quarter, marker, backward=False, axis="path"):
    """A 32-column visit. A graph probe couples the tag to the graph instead."""
    if marker not in ("clear", "mark", "erase") or quarter not in range(4):
        raise ValueError("invalid visit")
    result = {}
    for ket in PACKETS:
        state = mixer({ket: 1}, axis)
        middle = {}
        for (g, code), amplitude in state.items():
            bit = g if axis == "graph" else code >> 3
            if backward:
                amplitude *= PHASE[-quarter % 4] if bit else 1
            if axis == "path":
                before = marker == "erase" if backward else marker != "clear"
                after = marker != "clear" if backward else marker == "erase"
                code = flight(g, code ^ (bit if before else 0), word, backward)
                if after:
                    code ^= bit
            else:
                if not backward:
                    code = flight(g, code, word)
                if marker != "clear":
                    code ^= bit
                if marker == "erase":
                    code ^= bit
                if backward:
                    code = flight(g, code, word, True)
            if not backward:
                amplitude *= PHASE[quarter] if bit else 1
            if (g, code) in middle:
                raise ValueError("non-bijective local event")
            middle[g, code] = amplitude
        result[ket] = mixer(middle, axis)
    return result


@lru_cache(maxsize=64)
def checked_visit(lengths, q, marker, axis="path"):
    schedules = words(lengths)
    first = visit(schedules[0], q, marker, axis=axis)
    back = visit(schedules[0][::-1], q, marker, True, axis)
    for sched in schedules:
        if (visit(sched, q, marker, axis=axis) != first
                or visit(sched[::-1], q, marker, True, axis) != back):
            raise ValueError("schedule changed the operator")
    audit(first, back, PACKETS, 2)
    return first, back


def block(first, second, external, connected, backward=False):
    """Product of local operations on graph, handoff bit and two packets."""
    columns = {}
    for ket in BASIS:
        g, t, i, j = ket
        result = {}
        if backward:
            u = switch(g, t)
            old = switch(u, external)
            for (b, y), z in second[g, j].items():
                for (a, x), w in first[u, i].items():
                    if b != g or a != u:
                        raise ValueError("a packet visit rewired the entrance")
                    result[old, t ^ (i >> 3 if connected else 0), x, y] = z*w
        else:
            u = switch(g, external)
            for (a, x), z in first[u, i].items():
                ctrl = t ^ (x >> 3 if connected else 0)
                new = switch(u, ctrl)
                for (b, y), w in second[new, j].items():
                    if a != u or b != new:
                        raise ValueError("a packet visit rewired the entrance")
                    result[new, ctrl, x, y] = z*w
        columns[ket] = result
    return columns
