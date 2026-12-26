"""Independent M34 prediction in the eigenbasis of the four-cycle.

No gate table, graph step, or measured packet is used. Each round is one
matrix element summed over the two arms. Numerators are Gaussian integers.
"""
from functools import lru_cache


def accumulate(row, key, re, im, exponent):
    # i to a power, expanded without complex floats.
    if exponent % 2:
        re, im = -im, re
    if exponent % 4 >= 2:
        re, im = -re, -im
    x, y = row.get(key, (0, 0))
    row[key] = (x+re, y+im)


def transfer(block, k, drive, q, marker, cut):
    new = {}
    for (p, g, e), (re, im) in block.items():
        switched = g ^ (drive if cut != "matter" else 0)
        for arm in (0, 1):
            ticks = 1 + int(cut != "clock" and arm == switched)
            mark = e ^ (arm if marker == "keep" else 0)
            for port in (0, 1):
                link = switched ^ (port if cut != "feedback" else 0)
                angle = k*ticks + q*arm + 2*arm*(p+port)
                accumulate(new, (port, link, mark), re, im, angle)
    return {v: z for v, z in new.items() if z != (0, 0)}


@lru_cache(maxsize=4096)
def prediction(drives, clock, q, marker, cut):
    modes = range(4) if clock == "z" else (int(clock[1]),)
    blocks = {k: {(0, 0, 0): (1, 0)} for k in modes}
    weights = []
    for count, u in enumerate(drives, 1):
        bins = [0]*4
        for k in modes:
            blocks[k] = transfer(blocks[k], k, u, q, marker, cut)
            for (p, g, _), (x, y) in blocks[k].items():
                bins[p+2*g] += (x*x+y*y)*(4//len(modes))
        if sum(bins) != 4**(count+1):
            raise ArithmeticError("spectral prediction is not normalized")
        weights.append(tuple(bins))

    # Return to the position basis only once, at the terminal cut.
    field = {}
    for k in modes:
        for (p, g, e), (x, y) in blocks[k].items():
            for j in range(4):
                record = (p+2*g) if drives else 0
                v = p + 2*g + 4*j + 16*e + 32*record
                accumulate(field, v, x, y, -k*j)
    scale = 2*len(drives) + (4 if clock == "z" else 2)
    data = tuple((v, *field[v]) for v in sorted(field) if field[v] != (0, 0))
    while all(x % 2 == y % 2 == 0 for _, x, y in data):
        scale -= 2
        data = tuple((v, x//2, y//2) for v, x, y in data)
    return tuple(weights), (scale, data)


@lru_cache(maxsize=1024)
def permanent(drives, q):
    """k1, intact and unmarked, with an additional fresh port record each visit."""
    bins = [4, 0, 0, 0]
    rows = []
    for u in drives:
        new = [0]*4
        for value, n in enumerate(bins):
            p, g = value % 2, value//2 ^ u
            # Distinct earlier records cannot interfere, but the two arms
            # of a single packet between successive records still can.
            for out in (0, 1):
                angle = (2*(p+out) + q + (1 if g else -1)) % 4
                multiplicity = (4, 2, 0, 2)[angle]
                new[out+2*(g ^ out)] += multiplicity*n
        bins = new
        rows.append(tuple(bins))
    return tuple(rows)
