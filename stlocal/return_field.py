"""M60 exact two-word experiment. All vectors use Gaussian integer numerators.

A key is (occupied word, four physical hands, spare center hand, path tag).
Uniform factors cancel at readout. The mixer increases the squared scale by
two, so its inverse on its image is the same integer matrix divided by two.
"""
from functools import cache

from .return_hardware import shift

ROOTS = ((1, 0), (0, 1), (-1, 0), (0, -1))


def prepare(r, mode, only=None):
    if type(r) is not int or r not in range(4) or mode not in ("z", "k0", "k1", "k2", "k3"):
        raise ValueError("unknown initial phase or hand")
    packet = {}
    for a in ((0, 1) if only is None else (only,)):
        for h in range(256):
            j = h >> 2 & 3
            if mode == "z" and j:
                continue
            phase = r*a-(int(mode[1])*j if mode != "z" else 0)
            packet[a, h, 0, 0] = ROOTS[phase % 4]
    return packet


@cache
def permutation(offsets, reverse):
    return tuple(tuple(shift(h, delta, reverse) for h in range(256)) for delta in offsets)


def run_word(q, device, reverse=False):
    # The certified local pulses translate the hands. The two positions
    # and their three-bit delays have returned before this map is used.
    move = permutation(tuple(d["hand_delta"] for d in device["arms"]), reverse)
    return {(a, move[a][h], spare, tag): z for (a, h, spare, tag), z in q.items()}


def mark(q):
    return {(a, h, spare, tag ^ a): z for (a, h, spare, tag), z in q.items()}


def exchange(q):
    return {(a, (h & ~12) | (spare << 2), (h >> 2) & 3, tag): z
            for (a, h, spare, tag), z in q.items()}


def mix(q, back=False):
    out = {}
    for (a, h, spare, tag), (r, i) in q.items():
        for b in (0, 1):
            index = b, h, spare, tag
            sign = 1-2*a*b
            x, y = out.get(index, (0, 0))
            out[index] = x+sign*r, y+sign*i
    if back:
        for key, (r, i) in out.items():
            if r % 2 or i % 2:
                raise ArithmeticError("not an integer image of a splitter")
            out[key] = r//2, i//2
    return {k: v for k, v in out.items() if v != (0, 0)}


def evolve(start, devices, mode, blind):
    marked = mode in ("tag", "undo")
    device = ("blind_clock" if blind else "clock") if mode == "clock" else ("blind" if blind else "normal")
    first = devices[device]
    second = devices["normal"]
    q = run_word(mark(start) if marked else start, first)
    if mode == "undo":
        q = mark(q)
    if mode != "mixer":
        q = mix(q)
    q = run_word(exchange(q), second)
    histogram, left, norm = [0]*4, 0, 0
    for (a, h, _, _), (r, i) in q.items():
        weight = r*r+i*i
        left += weight*(a == 0)
        norm += weight
        histogram[(h >> 2) & 3] += weight
    if norm != len(start)*(1 if mode == "mixer" else 2):
        raise ArithmeticError("changed norm")
    q = exchange(run_word(q, second, True))
    if mode != "mixer":
        q = mix(q, back=True)
    if mode == "undo":
        q = mark(q)
    q = run_word(q, first, True)
    if (mark(q) if marked else q) != start:
        raise ArithmeticError("failed to restore exact amplitudes")
    return [left, *histogram], norm


def observation(devices, phase, hand, mode, blind=False):
    """Return twice each probability. Separate pure launches implement a mixture."""
    if mode == "mixed":
        cases = (evolve(prepare(phase, hand, a), devices, mode, blind) for a in (0, 1))
        (a, size), (b, other) = cases
        if size != other:
            raise ArithmeticError("unequal launch scales")
        row, total = [x+y for x, y in zip(a, b, strict=True)], 2*size
    else:
        row, total = evolve(prepare(phase, hand), devices, mode, blind)
    if any(2*x % total for x in row):
        raise ArithmeticError("unexpected probability outside half-grid")
    return [2*x//total for x in row]


def prediction(devices, phase, hand, mode, blind=False):
    first = devices["blind" if blind else "normal"]["arms"]
    diff = first[1]["counts"][0]-first[0]["counts"][0]
    if mode == "clock":
        diff = 0
    if mode in ("mixed", "tag", "mixer") or (hand == "z" and diff % 4):
        plus = 1
    else:
        k = 0 if hand == "z" else int(hand[1])
        plus = 1+ROOTS[(phase+k*diff) % 4][0]
    histogram = [0]*4
    for a, p in zip(devices["normal"]["arms"], (plus, 2-plus), strict=True):
        histogram[a["counts"][0] % 4] += p
    return [plus, *histogram]


def inspect(devices, phase, hand, mode, blind=False):
    observed = observation(devices, phase, hand, mode, blind)
    if observed != prediction(devices, phase, hand, mode, blind):
        raise ArithmeticError(("wrong clock response", phase, hand, mode, observed))
    plus = observed[0]
    weights = (plus, 2-plus)
    openings = []
    # These are expectations for specified local ordinals in the second
    # turn. The fresh hand, in contrast, is present on the final cut.
    for j in (0, 1):
        streams = [set(a["openings"][j]) for a in devices["normal"]["arms"]]
        hits = [sum(w for w, indices in zip(weights, streams, strict=True) if k in indices)
                for k in range(1, devices["normal"]["arms"][0]["counts"][-2]+1)]
        openings.append(hits)
    return dict(left=plus, read=observed[1:], openings=openings)
