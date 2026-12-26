"""Exact optical factors for the two changing graph cuts of M24.

An output path, not a probability, chooses an actual second graph. The graph
map is checked separately and indexed by the complete output and this path.
All values are small Gaussian integer numerators. A packet has denominator 2,
a two-packet block has denominator 4. No tolerance or projection is used.
"""
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

from .coherent import PHASE, apply, audit, checked_visit, nonzero, norm2, words

BASIS = tuple(product(range(16), range(16), range(2)))
MODES = ("coherent", "dephase", "keep", "erase")


@lru_cache(maxsize=1024)
def motion(sockets, back=False):
    """Trace every clock slot through each actual firing of a socket."""
    if any(x not in (-2, 1) for x in sockets):
        raise ValueError("unknown clock socket")
    table = list(range(16))
    for site in sockets:
        for j, code in enumerate(table):
            if bool(code & 8) == (site == 1):
                t = ((code >> 1) + (-1 if back else 1)) & 3
                table[j] = (code & 9) | (2*t)
    return tuple(table)


def check_pair(a, b):
    if (sorted(a) != list(range(16)) or sorted(b) != list(range(16))
            or any((i & 9) != (a[i] & 9) or b[a[i]] != i for i in range(16))):
        raise ValueError("clock walk lost a path, tag or inverse")


@lru_cache(maxsize=256)
def pulse(move, quarter, back=False):
    """H, a path-controlled shift and phase, H. Inverses use their own walk."""
    if type(quarter) is not int or quarter not in range(4):
        raise ValueError("invalid quarter phase")
    columns = {}
    for incoming in range(16):
        col = defaultdict(complex)
        for arm in (0, 1):
            z = -1 if arm and incoming & 8 else 1
            code = (incoming & 7) | (8*arm)
            if back and arm:
                z *= PHASE[-quarter % 4]
            code = move[code]
            if not back and arm:
                z *= PHASE[quarter]
            col[code & 7] += z
            col[code | 8] += -z if arm else z
        columns[incoming] = nonzero(col)
    return columns


@dataclass(frozen=True)
class Layout:
    first: tuple
    second: tuple
    active: tuple


def validate(direct, reverse):
    if len(direct.active) != 2 or direct.active != reverse.active or any(
            type(a) is not bool for a in direct.active):
        raise ValueError("incompatible graph flags")
    if len(direct.second) != 2 or len(reverse.second) != 2:
        raise ValueError("both controlled branches must be present")
    check_pair(direct.first, reverse.first)
    for a, b in zip(direct.second, reverse.second, strict=True):
        check_pair(a, b)


@lru_cache(maxsize=12)
def columns(layout, quarter, mark=False, back=False):
    first = pulse(layout.first, quarter, back)
    second = tuple(pulse(m, 0, back) for m in layout.second)
    result = {}
    for i, j, m in BASIS:
        col = {}
        if back:
            # The surviving output path is still present before undoing pulse one.
            port = i >> 3
            memory = m ^ int(mark and layout.active[port])
            for y, v in second[port][j].items():
                for x, u in first[i].items():
                    col[x, y, memory] = v*u
        else:
            for x, u in first[i].items():
                port = x >> 3
                memory = m ^ int(mark and layout.active[port])
                for y, v in second[port][j].items():
                    col[x, y, memory] = u*v
        result[i, j, m] = col
    return result


@lru_cache(maxsize=256)
def check_block(direct, reverse, quarter, mark):
    validate(direct, reverse)
    return audit(columns(direct, quarter, mark), columns(reverse, quarter, mark, True), BASIS, 4)


EIGEN = {2*i: PHASE[-i % 4] for i in range(4)}
SOURCE = {(i, j, 0): x*y for i, x in EIGEN.items() for j, y in EIGEN.items()}


def packet_overlap(first):
    overlap = sum(first.get(i, 0)*first.get(i+8, 0).conjugate() for i in range(8))
    return 4*norm2({0: overlap}) / norm2(first)**2


def restore_overlap(state, marker):
    return sum(z.conjugate()*state.get((i, j, marker), 0) for (i, j, _), z in SOURCE.items())


def echo(output, active, inverse, mode, probe):
    """Phase on the d edges, then invert. A retained external marker is unread."""
    if mode not in MODES or probe not in range(4):
        raise ValueError("invalid echo control")
    blocks = [defaultdict(complex) for _ in range(2 if mode == "dephase" else 1)]
    for ket, z in output.items():
        flag = int(active[ket[0] >> 3])
        blocks[flag if mode == "dephase" else 0][ket] += z * (PHASE[probe] if flag else 1)
    measured, norm = [0, 0], 0
    for part in blocks:
        back = apply(inverse, part)
        norm += norm2(back)
        for m in (0, 1):
            measured[m] += norm2({0: restore_overlap(back, m)})
    if norm != 4096:
        raise ValueError("trace of density operator changed")
    return sum(measured) / 65536, measured[0] / 65536


@lru_cache(maxsize=256)
def diagnostics(direct, reverse, q):
    nonzeros = [check_block(direct, reverse, q, mark) for mark in (False, True)]
    clear = columns(direct, q)
    backward = columns(reverse, q, False, True)
    first = apply(pulse(direct.first, q), EIGEN)
    out = apply(clear, SOURCE)
    marked = apply(columns(direct, q, True), SOURCE)
    if (norm2(first) != 16 or norm2(out) != 256 or norm2(marked) != 256
            or apply(backward, out) != {k: 16*z for k, z in SOURCE.items()}):
        raise ValueError("pulse normalization or reversal failed")
    if marked != {(x, y, m ^ int(direct.active[x >> 3])): z for (x, y, m), z in out.items()}:
        raise ValueError("the marker changed more than the control bit")
    p = [norm2({i: z for i, z in first.items() if i >> 3 == v}) / 16 for v in (0, 1)]
    active = [norm2({key: z for key, z in out.items() if direct.active[key[0] >> 3] == v}) / 256
              for v in (0, 1)]
    controls = {}
    for mode in MODES:
        data = marked if mode in ("erase", "keep") else out
        undo = columns(reverse, q, True, True) if mode == "erase" else backward
        pairs = [echo(data, direct.active, undo, mode, probe) for probe in range(4)]
        values, joint = zip(*pairs, strict=True)
        visibility = (max(values)-min(values))/(max(values)+min(values))
        controls[mode] = {"return": values, "joint_blank": joint, "visibility": visibility}
    # Independent projector formula. No probability is supplied to the dynamics.
    for i, phase in enumerate(PHASE):
        a, b = active
        z = a+b*phase
        expected = (z.real*z.real+z.imag*z.imag, a*a+b*b)
        for mode in MODES:
            value = controls[mode]["return"][i]
            if value != expected[mode in ("dephase", "keep")]:
                raise ValueError("coherent and incoherent projections disagree")
    return {"first_port": p, "active": active, "first_visibility_squared": packet_overlap(first),
            "echo": controls, "block_nonzeros": nonzeros}


def fixed_reference():
    """Check the M13 reduction with two fixed rail matchings, no changing ring."""
    comparisons = 0
    for lengths, q in product(((1, 1), (2, 1)), range(4)):
        ref = checked_visit(lengths, q, "clear")
        for routes, g, back in product(words(lengths), range(2), (False, True)):
            path = routes[::-1] if back else routes
            sockets = tuple(1 if (letter == "R") ^ bool(g) else -2 for letter in path)
            candidate = pulse(motion(sockets, back), q, back)
            for key, col in candidate.items():
                if {(g, out): z for out, z in col.items()} != ref[int(back)][g, key]:
                    raise ValueError("failed matching reduction")
                comparisons += 1
    return comparisons
