"""M64 follow-up. A local decoding test for the single-marker observer.

All arithmetic except the sign in a Pauli letter is over GF(2). The leading
bit of a symbolic expression is its constant, the r low bits select input
memory Z factors. The r-bit masks on the physical memory use slot zero for
the newest record. This module has no dependencies on apparatus code.
"""
from collections import Counter
from math import gcd
from typing import NamedTuple


def interval(r, u):
    if type(r) is not int or r < 1 or type(u) is not int or u not in range(4):
        raise ValueError("positive integer capacity and u in 0..3 required")
    if u % 2:
        return 2*r if r % 3 == 0 else 3*r
    return 4*r//gcd(2, r)


class Term(NamedTuple):
    """(-1)^negative times a Hermitian Pauli on B and two masks on R."""
    x: int
    z: int
    rx: int
    rz: int
    negative: int

    def local(self, r):
        if self.x:
            return None
        letters = "".join("IXZY"[((self.rx >> i) & 1)+2*((self.rz >> i) & 1)]
                          for i in range(r-1, -1, -1))
        return "I"+"IZ"[self.z]+letters, self.negative


def initial(u, q=0):
    # S^u X S^-u times a memory Z mask.
    return Term(1, u % 2, 0, q, u >> 1)


def advance(term, r, u):
    """Conjugate a signed Pauli by rotate, controlled XOR and H S^-u."""
    x, z, rx, rz, negative = term
    for _ in range(u):
        # S^-1 maps X to -Y and Y to X.
        negative ^= x & (1 ^ z)
        z ^= x
    negative ^= x & z  # H maps Y to -Y
    x, z = z, x
    tx, tz = rx >> (r-1), rz >> (r-1)
    negative ^= x & tz & (1 ^ tx ^ z)
    mask = (1 << r)-1
    return Term(x, z ^ tz, ((rx << 1) & mask) | (tx ^ x),
                ((rz << 1) & mask) | tz, negative)


def affine(r, u):
    """X on B for every initial q, as a stream of affine forms."""
    c = 1 << r
    x, z = c, (u % 2)*c
    while True:
        for j in range(r-1, -1, -1):
            x, z = z ^ ((u % 2)*x), x ^ (1 << j)
            yield x


def choose(expr, r):
    """Return one allowed memory Z mask, or None if x(q)=1 for all q."""
    if expr < 1 << r:
        return 0
    linear = expr ^ (1 << r)
    return linear & -linear if linear else None


def decoder(r, u, m):
    """Construct a local separating word without searching a Pauli alphabet.

    Remove complete periods of the aligned apparatus. With last prefix bit
    zero, u=0, the bound for a non-flat prefix also suffices.
    """
    interval(r, u)
    if type(m) is not int or m < 1:
        raise ValueError("positive cut required")
    period = r*(8 if r % 2 else 4)*(3 if r % 3 else 1)
    steps = 1+(m-1) % period
    forms = affine(r, u)
    for _ in range(steps):
        x = next(forms)
    mask = choose(x, r)
    if mask is None:
        return None
    term = initial(u, mask)
    for _ in range(steps):
        term = advance(term, r, u)
    answer = term.local(r)
    if answer is None:
        raise ArithmeticError("invalid local word")
    return answer


def symbolic(r, u):
    """Check the affine obstruction and the independent next-read term.

    Small capacities explicitly enumerate all separating signed terms.
    Larger ones need only one term for next certainty and one affine form
    for local invisibility, even though there are 2**r possible input masks.
    """
    t = interval(r, u)
    terms = [initial(u, q) for q in range(1 << r if r <= 8 else 1)]
    forms = affine(r, u)
    totals, hidden = Counter(), []
    for m in range(1, 2*t+2):
        x = next(forms)
        q = choose(x, r)
        terms = [advance(term, r, u) for term in terms]
        if (q is None) != (m % t == 0) or (terms[0] == initial(u)) != (q is None):
            raise ArithmeticError(("failed access law", r, u, m))
        if terms[0][:-1] == initial(u)[:-1] and terms[0] != initial(u):
            raise ArithmeticError("unexpected deterministic complement")
        if q is None:
            hidden.append(m)
        totals.update(cuts=1, invisible=int(q is None), plain=int(q == 0),
                      one_z=int(bool(q)), propagated=len(terms))
        if r <= 8:
            for mask, term in enumerate(terms):
                if term.x != (x >> r) ^ ((mask & x).bit_count() & 1):
                    raise ArithmeticError("incorrect affine coefficient")
                if mask and not term.rz:
                    raise ArithmeticError("alias of the next-read operator")
            expected = terms[q].local(r) if q is not None else None
            if decoder(r, u, m) != expected or (expected is None) != all(v.x for v in terms):
                raise ArithmeticError("nonconstructive selection")
            totals["exhaustive"] += len(terms)
    return {"period": t, "hidden": hidden, "counts": dict(totals)}
