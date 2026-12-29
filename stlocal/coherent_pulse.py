"""M46 local graph/field involutions. No occurrence counter enters a pulse.

A packet maps physical Cut -> {field index: (integer real, integer imag)}.
All columns at a scheduled front have the same implicit sqrt(2) exponent.
Off the schedule the operator is defined separately on basis columns.
"""
from .chamber_field import accumulate, gate, norm
from .pulse_order import SHARED

# M54. The composite cut disables the two operations independently.
CUTS = ("none", "matter", "shape", "clock", "feedback", "clock_feedback")


def fixed_lane(mode):
    return 0 if mode.cut == "shape" else getattr(mode, "pin", None)


def lane(v, mode):
    fixed = fixed_lane(mode)
    return (v >> 1) & 1 if fixed is None else fixed


def sectors(ring, state, x, sel, b, mode, field):
    """Yield blocks (configuration, field, direction, H count).

    The two incident polarities select direction. An inverse closing
    first undoes feedback in the guard, using only local data.
    """
    if type(x) is not int or x not in range(ring.n) or sel not in (SHARED, 0, 1):
        raise ValueError("unknown pulse")
    if (mode.q not in range(4) or b not in (0, 1) or mode.marker != "off"
            or mode.cut not in CUTS):
        raise ValueError("invalid analyzer or B selector")
    ones, zeros, mask = ring.rules[x]
    back = state.black & mask == zeros
    sign = -1 if back else 1
    side, role = ring.switches.get(x, (None, None))
    if side != 0:
        if sel != SHARED:
            raise ValueError("remote control forbidden")
        other = ring.move(state, x, (0, b), back)
        yield (state, field, 0, 0) if other is None else (other, field, sign, 0)
        return
    slot = (state.half & 1) ^ int(back and role == "C")
    first = role == "F" and not slot and ring.code(state, 0) == (2 if back else 0)
    final = role == "C" and slot == 1
    if (sel == SHARED) != (first or final) or state.black & mask not in (ones, zeros):
        yield state, field, 0, 0
        return
    u = state.material[-1] if first else 0
    if u not in (0, 1):
        raise ValueError("a physical pulse expects binary occupations")
    # g is conserved along the two interior chains. At a shared boundary
    # extract the value on the *inside* of the visit.
    fixed = fixed_lane(mode)
    groups = ({}, {})
    for v, z in field.items():
        h = (v >> 1) & 1
        if first and not back and mode.cut != "matter":
            h ^= u
        if final and back and mode.cut not in ("feedback", "clock_feedback"):
            h ^= v & 1
        groups[h if fixed is None else fixed][v] = z
    for h, block in enumerate(groups):
        if not block:
            continue
        other = None if sel not in (SHARED, h) else ring.move(state, x, (h, b), back)
        if other is None:
            yield state, block, 0, 0
            continue
        actions = (("drive", "H", "F") if first else ("X", "q", "H", "feed") if final
                   else ("X",) if role == "C" else (role,))
        for name in reversed(actions) if back else actions:
            if name in ("F", "W") and mode.cut in ("clock", "clock_feedback"):
                continue
            block = gate(block, name, u, mode, back)
        yield other, block, sign, int(first or final)


def step(ring, packet, pulse, b, mode, *, expect=None, unscale=False):
    """Apply the same pulse in both directions.

    expect checks, but never chooses, the direction of every active block.
    unscale removes the integer factor of two from replaying a Hadamard
    on its forward image. This is not a normalization by the state norm.
    """
    x, sel = pulse
    out, powers = {}, set()
    for state, field in packet.items():
        for other, block, sign, exponent in sectors(ring, state, x, sel, b, mode, field):
            if expect is not None:
                waiting = sel != SHARED and all(lane(v, mode) != sel for v in block)
                if sign != (0 if waiting else expect):
                    raise ArithmeticError(("unexpected pulse direction", x, sel, sign))
            powers.add(exponent)
            target = out.setdefault(other, {})
            for k, (a, c) in block.items():
                accumulate(target, k, a, c)
    if len(powers) != 1:
        raise ValueError("use separate basis columns for unequal powers of sqrt(2)")
    exponent = powers.pop()
    out = {s: f for s, f in out.items() if f}
    if exponent and unscale:
        for f in out.values():
            if any(a % 2 or c % 2 for a, c in f.values()):
                raise ArithmeticError("not an integer image of a forward Hadamard")
            for v, (a, c) in f.items():
                f[v] = a//2, c//2
    return out, exponent


def weight(packet):
    return sum(map(norm, packet.values()))


def record(packet):
    """Toggle an idle bit e by g. No dephasing or postselection."""
    return {state: {v ^ (((v >> 1) & 1) << 4): z for v, z in field.items()}
            for state, field in packet.items()}


def general_step(ring, state, exponent, pulse, b, mode):
    """Exact action even when a shared H can fire on just part of the input.

    Keys are (Cut, field basis). Four integers a,b,c,d denote
    (a + b sqrt(2) + i c + i d sqrt(2)) / 2**exponent. Unlike step, no
    issued-front assumption or forward normalization history is needed.
    """
    if type(exponent) is not int or exponent < 0:
        raise ValueError("nonnegative dyadic exponent required")
    out = {}
    for (cut, v), value in state.items():
        if (type(v) is not int or v not in range(32) or len(value) != 4
                or any(type(x) is not int for x in value)):
            raise ValueError("invalid basis or radical coordinates")
        x, y, z, w = value
        (target, block, _, h), = sectors(ring, cut, *pulse, b, mode, {v: (1, 0)})
        for k, (r, t) in block.items():
            a0, a1, c0, c1 = x*r-z*t, y*r-w*t, z*r+x*t, w*r+y*t
            term = (2*a1, a0, 2*c1, c0) if h else (2*a0, 2*a1, 2*c0, 2*c1)
            previous = out.get((target, k), (0, 0, 0, 0))
            out[target, k] = tuple(i+j for i, j in zip(previous, term, strict=True))
    out = {k: value for k, value in out.items() if any(value)}
    if not out:
        return {}, 0
    exponent += 1
    while exponent and all(not (i & 1) for value in out.values() for i in value):
        out = {k: tuple(i//2 for i in value) for k, value in out.items()}
        exponent -= 1
    return out, exponent
