"""M45. Interfere adjacent material modes without discarding field or record bits.

The two arms are indexed by a physical edge, not by their order of discovery.
An arm's sparse basis key is v + 32*memory, v the complete M43 field index.
All calculations on the one-particle sector are exact Gaussian integers.
"""
from functools import lru_cache
from math import gcd

from .chamber_field import accumulate, norm
from .packet import phase

POLICIES = ("none", "keep", "local", "relay")


def route(origin, a, b, policy):
    """Compile once for a geometry. The program never reads a branch label."""
    if min(origin, a, b) < 0 or abs(a-b) != 1 or policy not in POLICIES:
        raise ValueError("the mixer needs two neighboring fast edges and a known policy")
    if policy in ("none", "keep"):
        return ()
    if policy == "local":
        return (("copy", origin),)
    target = min((a, b), key=lambda x: abs(x-origin))
    step = 1 if target > origin else -1
    swaps = tuple(("swap", min(x, x+step)) for x in range(origin, target, step))
    # If endpoint a is closer, the local occupation is the complement
    # of the recorded bit on this one-particle input subspace.
    correction = (("flip", target),) if target == a else ()
    return (*swaps, ("copy", target), *correction)


def record(position, memory, program):
    """Each instruction is its own inverse. Swap touches i and i+1 only."""
    for op, i in program:
        if op == "copy":
            memory ^= int(position == i) << i
        elif op == "flip":
            memory ^= 1 << i
        elif op == "swap":
            if (memory >> i ^ memory >> (i+1)) & 1:
                memory ^= 3 << i
        else:
            raise ValueError("unknown memory instruction")
    return memory


def records(origin, a, b, policy):
    program = route(origin, a, b, policy)
    prior = (0, 0 if policy == "none" else 1 << origin)
    stored = tuple(record(x, m, program) for x, m in zip((a, b), prior))
    if any(record(x, m, reversed(program)) != old
           for x, m, old in zip((a, b), stored, prior)):
        raise ArithmeticError("record inverse")
    if policy == "relay" and stored != (0, 0):
        raise ArithmeticError("relay left a dirty wire")
    return {"word": program, "tags": stored, "same": stored[0] == stored[1],
            "clean": stored == (0, 0)}


def rotate(state, turns):
    return {v: phase(x, y, turns) for v, (x, y) in state.items()}


def mix(left, right, setting, inverse=False):
    """On |10>,|01> apply H diag(1,i^-setting); |00>,|11> are spectators.

    Only the two-mode single-particle subspace is represented. Forward drops
    a common 1/sqrt(2); inverse also cancels that exact integer scale.
    """
    if setting not in range(4):
        raise ValueError("analyzer must be in quarter turns")
    if not inverse:
        right = rotate(right, -setting)
    plus, minus = dict(left), dict(left)
    for v, (x, y) in right.items():
        accumulate(plus, v, x, y)
        accumulate(minus, v, -x, -y)
    if inverse:
        for field in (plus, minus):
            for v, (x, y) in field.items():
                if x % 2 or y % 2:
                    raise ArithmeticError("inexact unmix")
                field[v] = (x//2, y//2)
        minus = rotate(minus, setting)
    return plus, minus


def ratio(n, d):
    if d <= 0:
        raise ValueError("zero norm")
    common = gcd(n, d)
    return n//common, d//common


def overlap(a, b):
    """<a|b>/D in a common reduced Gaussian fraction."""
    d = norm(a)
    if d != norm(b) or d <= 0:
        raise ValueError("unequal or empty arms")
    re = im = 0
    for j, (x, y) in a.items():
        u, v = b.get(j, (0, 0))
        re += x*u+y*v
        im += x*v-y*u
    if re*re+im*im > d*d:
        raise ArithmeticError("overlap exceeds one")
    s = gcd(re, im, d)
    return re//s, im//s, d//s


def primitive(a, b):
    """Remove only a common positive integer scale, never a relative phase."""
    factor = gcd(*(z for arm in (a, b) for xy in arm.values() for z in xy))
    if not factor:
        raise ValueError("empty superposition")
    return tuple(tuple((v, x//factor, y//factor) for v, (x, y) in sorted(arm.items()))
                 for arm in (a, b))


def forecast(gamma, sign, same, phi, analyzer):
    x, y, d = gamma
    t = phase(x, y, phi-sign*analyzer)[0] if same else 0
    return ratio(d+t, 2*d)


def measure(a, b, sign, phi, analyzer):
    """Apply one terminal mixer and unmix the actual output without a measurement."""
    left, right = a, rotate(b, phi)
    if sign == -1:
        left, right = right, left
    if sign not in (-1, 1):
        raise ValueError("unknown orientation")
    before = norm(left)+norm(right)
    x, y = mix(left, right, analyzer)
    p = norm(x)
    if p+norm(y) != 2*before:
        raise ArithmeticError("mixer norm")
    old_left, old_right = mix(x, y, analyzer, True)
    if old_left != left or old_right != right:
        raise ArithmeticError("phase loss in mixer")
    return ratio(p, 2*before)


@lru_cache(maxsize=4096)
def readout(states, sign, tags, scan_initial):
    """Share a calculation only for identical primitive fields and record values."""
    arms = [{v+32*m: (x, y) for v, x, y in row} for row, m in zip(states, tags, strict=True)]
    a, b = arms
    if norm(a) != norm(b) or not norm(a):
        raise ArithmeticError("the unmixed single-edge occupancy must be 1/2")
    measured = []
    for angle in range(4):
        measured.append(measure(a, b, sign, 1, angle))
        # Classical mixture: propagate each preparation separately.
        for x, y in ((a, {}), ({}, b)):
            if measure(x, y, sign, 1, angle) != (1, 2):
                raise ArithmeticError("nonuniform incoherent outcome")
    phases = [measure(a, b, sign, phi, 0) for phi in range(4)] if scan_initial else None
    return tuple(measured), phases


def observe(a, b, sign, policies):
    states = primitive(a, b)
    gamma = overlap(a, b)
    observed = {}
    for policy in POLICIES:
        item = policies[policy]
        values, phases = readout(states, sign, tuple(item["tags"]), policy == "none")
        expected = tuple(forecast(gamma, sign, item["same"], 1, r) for r in range(4))
        if values != expected:
            raise ArithmeticError("analyzer disagrees with the residual overlap")
        observed[policy] = values
        if phases is not None:
            if phases != [forecast(gamma, sign, True, p, 0) for p in range(4)]:
                raise ArithmeticError("input-phase scan")
            observed["input"] = phases
    if observed["relay"] != observed["none"] or set(observed["keep"]) != {(1, 2)}:
        raise ArithmeticError("unexpected effect of the record")
    return observed
