"""Independent reduced integer propagation, including changed initial memories.

Keys are (external record, B, memory). The two amplitudes share a common
denominator, which multiplies by sqrt(2) on each step. No division of the
amplitudes is needed. Use Python integers even for late cuts.
"""
from collections import Counter, defaultdict

from .access_law import decoder, interval
from .readout_search import parity


def rotate(z, turn):
    a, b = z
    return (z, (-b, a), (-a, -b), (b, -a))[turn % 4]


def norm(q):
    return sum(a*a+b*b for a, b in q.values())


def project(q):
    """Twice Pr(D=1) at a matched cut."""
    w = sum(a*a+b*b for (_, d, _), (a, b) in q.items() if d)
    ans, rem = divmod(2*w, norm(q))
    if rem:
        raise ArithmeticError("non-Pauli fringe")
    return ans


def step(q, r, u, common=0, turn=0):
    """E has uncomputed D. Evolve through the next M and O."""
    out = {}
    for (tag, old, memory), z in q.items():
        p, s = rotate(z, common+(turn-u)*old)
        front, tail = divmod(memory, 1 << (r-1))
        for b in (0, 1):
            where = tag, b, 2*tail+(front ^ b)
            x, y = out.get(where, (0, 0))
            sign = -1 if b and old else 1
            out[where] = x+sign*p, y+sign*s
    out = {i: z for i, z in out.items() if z != (0, 0)}
    if norm(out) != 2*norm(q):
        raise ArithmeticError("wrong unitary scale")
    return out


def pure(r, u, a, plus):
    return {(0, b, slot): rotate((1, 0), (u+2*a)*b) for b in (0, 1)
            for slot in range((1 << r) if plus else 1)}


def density(state, mixed):
    """Trace B at O. Store D blocks and exact matrix elements.

    A computational input offset v on R is carried to rot^m(v) by XOR.
    For the uniform mixture the matrix entry (i,j) depends only on i XOR j.
    Store its first row for each D, omitting the common factor 1/2^r.
    """
    blocks = [[], []]
    for (tag, b, slot), (x, y) in state.items():
        if tag:
            raise ValueError("unexpected tag")
        blocks[b].append((slot, x, y))
    rho = defaultdict(lambda: (0, 0))
    for b, entries in enumerate(blocks):
        for i, x, y in entries:
            for j, a, c in entries:
                index = (b, i ^ j) if mixed else (b, i, j)
                v, w = rho[index]
                rho[index] = v+x*a+y*c, w+y*a-x*c
    return {i: z for i, z in rho.items() if z != (0, 0)}


def identical(pair, mixed):
    left, right = [density(v, mixed) for v in pair]
    if left == right:
        return True
    overlap = 0
    for index, (a, b) in left.items():
        x, y = right.get(index, (0, 0))
        overlap += x*a+y*b
    if overlap:
        raise ArithmeticError("nonzero overlap of unequal reduced states")
    return False


def check_word(pair, r, answer):
    for label, state in enumerate(pair):
        vector = [[(3*d << r)+mem, a, b] for (_, d, mem), (a, b) in state.items()]
        word, orientation = answer
        if parity(vector, word) != 2*(label ^ orientation):
            raise ArithmeticError("wrong synthesized decoder sign")


def vectors(r, u, mode):
    if mode not in ("zero", "plus", "mixed"):
        raise ValueError("unknown preparation")
    period = interval(r, u)
    axis_period = 2+u % 2
    pair = [pure(r, u, a, mode == "plus") for a in range(2)]
    pair = [step(v, r, u) for v in pair]
    totals, hidden, certain, failures, reversed_sign = Counter(), [], [], [], []
    for m in range(1, 2*period+2):
        hide = identical(pair, mode == "mixed")
        nxt = [step(v, r, u) for v in pair]
        probs = [project(v) for v in nxt]
        if probs not in ([0, 2], [2, 0], [1, 1]):
            raise ArithmeticError("unexpected next outcome")
        sure = probs != [1, 1]
        if probs == [2, 0]:
            reversed_sign.append(m)
        if (probs == [2, 0]) != (mode == "plus" and u == 2 and m % 4 == 2):
            raise ArithmeticError("unexpected next sign")
        if hide:
            hidden.append(m)
        if sure:
            certain.append(m)
        if sure != hide:
            failures.append(m)
        if mode == "zero":
            answer = decoder(r, u, m)
            if (answer is None) != hide:
                raise ArithmeticError("wrong visibility")
            if answer is not None:
                check_word(pair, r, answer)
        expected = m % period == 0 if mode == "zero" else (m-1) % axis_period != 0
        if hide != expected or sure != (m % (axis_period if mode == "plus" else period) == 0):
            raise ArithmeticError(("memory-dependent hypothesis failed", r, u, m, mode))
        totals.update(cuts=1, hidden=int(hide), certain=int(sure), flipped=int(probs == [2, 0]),
                      exceptions=int(sure != hide))
        pair = nxt
    return {"hidden": hidden, "certain": certain, "exceptions": failures,
            "flipped": reversed_sign, "counts": dict(totals)}
