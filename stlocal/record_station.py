"""M52. Always-on local scattering and a one-bit reversible parity record."""
from dataclasses import replace
from functools import lru_cache
from math import gcd

from .chamber_field import accumulate, prepare
from .coherent_pulse import step, weight
from .packet import phase
from .pulse_order import SHARED

D = 32       # Station-local parity memory. The low five bits are M46 field bits.
MARK = 64    # Optional, stationary which-input record. No subsequent gate reads it.


@lru_cache(None)
def column(left, right, bit, back, mix):
    """Return integer (left, right, D, real, imag) entries for one column.

    Scattering has denominator two on every sector, including vacuum and |11>.
    The other instrument is the original SWAP followed by the same parity XOR.
    """
    if any(x not in (0, 1) for x in (left, right, bit)):
        raise ValueError("binary station inputs required")
    if back:
        bit ^= left
    if not mix:
        pairs = ((right, left, 1, 0),)
    elif left == right:
        pairs = ((left, right, 2, 0),)
    else:
        sign = -1 if back else 1
        pairs = ((left, right, 1, sign), (right, left, 1, -sign))
    return tuple((l, r, bit if back else bit ^ l, re, im) for l, r, re, im in pairs)


def basis_check():
    for mix in (False, True):
        for back in (False, True):
            for v in range(8):
                old = (v >> 2, (v >> 1) & 1, v & 1)
                out = {}
                for l, r, d, a, b in column(*old, back, mix):
                    if l+r != old[0]+old[1]:
                        raise ArithmeticError("station lost particle number")
                    for p, q, e, x, y in column(l, r, d, not back, mix):
                        accumulate(out, (p, q, e), a*x-b*y, a*y+b*x)
                if out != {old: (4 if mix else 1, 0)}:
                    raise ArithmeticError("invalid detector adjoint")
    return 32


def scatter(ring, packet, x, mix, *, expect=None, unscale=False):
    """The two incident arrows determine the direction without reading a clock."""
    i = ring.swaps[x]
    ones, zeros, mask = ring.rules[x]
    out = {}
    for state, field in packet.items():
        bits = state.black & mask
        sign = 1 if bits == ones else -1 if bits == zeros else 0
        if expect is not None and sign != expect:
            raise ArithmeticError("detector direction disagrees with local permit")
        if not sign:
            target = out.setdefault(state, {})
            for v, (a, b) in field.items():
                accumulate(target, v, a << mix, b << mix)
            continue
        # Reuse the ordinary graph flip. Its provisional SWAP is replaced by
        # one local material operation on these same two edges.
        moved = ring.move(state, x, (0, 0), sign < 0)
        if moved is None:
            raise ArithmeticError("detector could not flip its two links")
        wire = state.material
        left, right = wire[i:i+2]
        targets = {}
        for v, (a, b) in field.items():
            for l, r, d, re, im in column(left, right, int(bool(v & D)), sign < 0, mix):
                if (l, r) not in targets:
                    pos = wire[:i]+(l, r)+wire[i+2:]
                    targets[l, r] = out.setdefault(replace(moved, material=pos), {})
                accumulate(targets[l, r], (v & ~D) | (D*d), re*a-im*b, re*b+im*a)
    out = {s: f for s, f in out.items() if f}
    if unscale and mix:
        # Forward and adjoint each omit a denominator of 2. Divide only on
        # the inverse of a forward image and only after adding amplitudes.
        for field in out.values():
            for v, (a, b) in field.items():
                if a % 4 or b % 4:
                    raise ArithmeticError("inexact detector uncomputation")
                field[v] = a//4, b//4
    return out, 2*int(mix)


def apply(ring, packet, pulse, b, mode, detector, mix, back=False):
    """Only a station identity and a local selector reach the physical step."""
    sign = -1 if back else 1
    if pulse == (detector, SHARED):
        return scatter(ring, packet, detector, mix, expect=sign, unscale=back)
    return step(ring, packet, pulse, b, mode, expect=sign, unscale=back)


def incident(ring, word, clock, arm, tag=False):
    if arm not in (0, 1) or len(ring.swaps) < 2:
        raise ValueError("two nonadjacent end positions required")
    n = len(ring.swaps)+1
    material = tuple(int(j == (n-1)*arm) for j in range(n))
    flag = MARK if tag and material[-1] else 0
    return {ring.entrance(word, material): {v | flag: z for v, z in prepare(clock).items()}}


def coherent(ring, word, clock, angle, tag=False):
    a = incident(ring, word, clock, 0, tag)
    b = incident(ring, word, clock, 1, tag)
    return a | {s: {v: phase(x, y, angle) for v, (x, y) in f.items()} for s, f in b.items()}


def inner(a, b, record_only=False):
    """<a|P|b> with P either identity or the projector onto D=1."""
    re = im = 0
    for s, field in a.items():
        other = b.get(s)
        if other:
            for v, (x, y) in field.items():
                if record_only and not v & D:
                    continue
                u, w = other.get(v, (0, 0))
                re += x*u+y*w
                im += x*w-y*u
    return re, im


def fraction(a, b):
    if b <= 0 or not 0 <= a <= b:
        raise ArithmeticError("outside the probability simplex")
    g = gcd(a, b)
    return [a//g, b//g]


def probability(packet):
    return fraction(inner(packet, packet, True)[0], weight(packet))


def effect(a, b, expected):
    if weight(a) != expected or weight(b) != expected or inner(a, b) != (0, 0):
        raise ArithmeticError("entrance Gram matrix changed")
    u = inner(a, a, True)[0]
    v = inner(b, b, True)[0]
    x, y = inner(a, b, True)
    if x*x+y*y > min(u*v, (expected-u)*(expected-v)):
        raise ArithmeticError("invalid record effect")
    g = gcd(u, v, x, y, expected)
    return [z//g for z in (u, v, x, y, expected)]


def readings(row):
    u, v, x, y, d = row
    return {"pure": [fraction(u+v+2*t, 2*d) for t in (x, -y, -x, y)],
            "mixed": fraction(u+v, 2*d)}
