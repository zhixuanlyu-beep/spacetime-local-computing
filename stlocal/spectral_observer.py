"""Reference closure in the four clock sectors, not available during learning."""
from fractions import Fraction
from math import gcd, lcm

from .readout_machine import minimize
from .spectral import transfer


def canon(block):
    """Each sector is observed after tracing out the clock. Fix phase and norm."""
    items = sorted((v, x, y) for v, (x, y) in block.items() if x or y)
    if not items:
        raise ValueError("null sector")
    _, a, b = items[0]
    # Multiply by the conjugate of the first nonzero amplitude, divide
    # by the gcd of all real and imaginary integer parts.
    fixed = [(v, a*x+b*y, a*y-b*x) for v, x, y in items]
    d = gcd(*(z for _, x, y in fixed for z in (x, y)))
    return tuple((v, x//d, y//d) for v, x, y in fixed)


def advance(state, modes, dev, bit):
    evolved = []
    for k, sector in zip(modes, state, strict=True):
        current = {v: (x, y) for v, x, y in sector}
        future = transfer(current, k, bit, dev.q, dev.marker, dev.cut)
        if sum(x*x+y*y for x, y in future.values()) != 4*sum(x*x+y*y for x, y in current.values()):
            raise ArithmeticError("sector norm")
        evolved.append(canon(future))
    return tuple(evolved)


def readings(state):
    bins = [Fraction(0) for _ in range(4)]
    for sector in state:
        total = sum(x*x+y*y for _, x, y in sector)
        for (p, g, marker), x, y in sector:
            bins[p+2*g] += Fraction(x*x+y*y, total*len(state))
    if sum(bins) != 1:
        raise ArithmeticError("bad joint distribution")
    common = lcm(*(v.denominator for v in bins))
    return tuple(int(v*common) for v in bins)


def reference(pair, cap, views):
    if pair[0].clock != pair[1].clock:
        raise ValueError("the drive may not change the initial clock")
    clock = pair[0].clock
    modes = tuple(range(4)) if clock == "z" else (int(clock[1]),)
    start = tuple(canon({(0, 0, 0): (1, 0)}) for _ in modes)
    states, index, moves = [start], {start: 0}, []
    for state in states:
        reach = []
        for u in (0, 1):
            after = advance(state, modes, pair[u], u)
            if after not in index:
                if len(states) >= cap:
                    return {"limit": cap}
                index[after] = len(states)
                states.append(after)
            reach.append(index[after])
        moves.append((readings(state), *reach))
    for u in (1, 2):
        if len({row[u] for row in moves}) != len(moves):
            raise ArithmeticError("nonpermutation of sector states")
    return {"reachable": len(states), "tables": {v: minimize(moves, v) for v in views}}
