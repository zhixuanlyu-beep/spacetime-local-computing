"""M59. A circulating occupation stream selects optional chords at both ends.

The only local program data are the six control states of an oriented
triangle, a three-bit delay at each end and the adjacent occupation.  F and C
also advance passive hands. Neither a counter nor a remote bit enters a guard.
"""
from functools import cache
from typing import NamedTuple

from .chamber import Cut, Ring


class State(NamedTuple):
    black: int
    chords: tuple[int, int]
    queues: tuple[int, int]   # chronological, newest bit least significant
    cells: int                # bit zero touches B, highest bit touches A
    hands: int = 0            # base-4, low to high: A.F, A.C, B.F, B.C

    def read(self, side=0):
        pair = self.hands >> (4*side)
        return pair & 3, (pair >> 2) & 3


def packed(bits):
    if not bits or any(b not in "01" for b in bits):
        raise ValueError("expected a nonempty bit string")
    return int(bits[::-1], 2)


def unpacked(cells, width):
    return format(cells, f"0{width}b")[::-1]


def rise(q):
    return q & 3 == 1


def rotate(q, u):
    """Shift in an occupation, send the oldest one back along the fast rim."""
    return ((q << 1) & 7) | u, q >> 2


@cache
def compile_rules(enabled):
    """Construct both finite tables once. No run-time trail is kept.

    Local labels are (FW WC in F-to-C orientation, chord, delay).
    A boundary bit is present only at F. The inverse table must be a
    function, including after C has removed the chord. Table construction
    enumerates the two independently arriving fast samples at most.
    """
    rules, phases = ({}, {}), set()

    def pair(site, past, future, before=None, after=None):
        phases.update((past, future))
        for table, src, dst, a, b in ((rules[0], past, future, before, after),
                                     (rules[1], future, past, after, before)):
            key = (site, *src, a)
            if table.setdefault(key, (*dst, b)) != (*dst, b):
                raise ArithmeticError(("ambiguous local rule", key))

    for q in range(8):
        if enabled and rise(q):
            continue
        for u in (0, 1):
            first, out = rotate(q, u)
            long = enabled and rise(first)
            opened = (2, 1 if long else -1, first)
            turned = (1, 0 if long else -1, first)
            pair("F", (0, -1, q), opened, u, out)
            pair("W", opened, turned)
            if not long:
                pair("C", turned, (0, -1, first))
                continue
            for v in (0, 1):
                second, out = rotate(first, v)
                ready = (3, 1, second)
                pair("F", turned, ready, v, out)
                pair("C", ready, (0, -1, second))
    # A separate local formula for C inverse. Its last two samples can
    # coincide for an open and a closed visit. The older pair resolves it.
    for q in range(8):
        if enabled and rise(q):
            continue
        long = enabled and rise(q >> 1)
        expected = (3, 1, q, None) if long else (1, -1, q, None)
        if rules[1].get(("C", 0, -1, q, None)) != expected:
            raise ArithmeticError("older-pair inverse")
    return rules, frozenset(phases)


class StreamRing:
    """The exterior and the chord orientation convention are those of M43."""
    def __init__(self, s, t, enabled=True):
        if type(enabled) is not bool:
            raise ValueError("the routing flag must be Boolean")
        self.rim = r = Ring(s, t)
        self.s, self.t, self.n = s, t, r.n
        self.fast, self.slow, self.regions = r.fast, r.slow, r.regions
        self.enabled = enabled
        self.rules, self.phases = compile_rules(enabled)
        self.ends = (t-2, 0)
        self.masks = tuple(tuple(((delta >> 1) << item.internal[0]) |
                                 ((delta & 1) << item.internal[1]) for delta in range(4))
                           for item in self.regions)

    def entrance(self, word, bits, queues=(0, 0)):
        if (type(bits) is not str or len(bits) != self.t-1
                or type(queues) is not tuple or len(queues) != 2
                or any(type(q) is not int or not 0 <= q < 8 or
                       (self.enabled and rise(q)) for q in queues)):
            raise ValueError("need t-1 binary occupations and two finished three-bit delays")
        return State(self.rim.board.seed(word), (-1, -1), queues, packed(bits))

    def audit(self, state):
        """Host invariant only. Never called by move or used to disable actions."""
        if (not 0 <= state.hands < 256 or not 0 <= state.cells < 1 << (self.t-1)
                or len(state.queues) != 2 or len(state.chords) != 2):
            raise ValueError("invalid physical data")
        self.rim.audit(Cut(state.black, state.chords, 0, (0,)*(self.t-1)))
        for j in (0, 1):
            if (self.rim.code(state, j), state.chords[j], state.queues[j]) not in self.phases:
                raise ValueError("inconsistent local delay")
        return state

    def move(self, state, x, back=False):
        if type(x) is not int or not 0 <= x < self.n:
            raise ValueError("invalid site")
        ones, zeros, mask = self.rim.rules[x]
        if state.black & mask != (zeros if back else ones):
            return None
        cells, hands = state.cells, state.hands
        switch = self.rim.switches.get(x)
        if switch is None:
            i = self.rim.swaps.get(x)
            if i is not None and ((cells >> i) ^ (cells >> (i+1))) & 1:
                cells ^= 3 << i
            return State(state.black ^ mask, state.chords, state.queues, cells, hands)

        j, site = switch
        code, chord, q = self.rim.code(state, j), state.chords[j], state.queues[j]
        port = self.ends[j]
        u = (cells >> port) & 1 if site == "F" else None
        result = self.rules[int(back)].get((site, code, chord, q, u))
        if result is None:
            return None
        next_code, new_chord, new_q, out = result
        if site == "F":
            cells ^= (u ^ out) << port
        if site != "W":
            offset = 4*j+2*(site == "C")
            old = (hands >> offset) & 3
            new = (old+(-1 if back else 1)) & 3
            hands ^= (old ^ new) << offset
        # Recompute which of the two *internal* directions to reverse.
        # On a long C this includes FW. Preserve the exterior flip only.
        black = state.black ^ (mask & ~self.masks[j][3]) ^ self.masks[j][code ^ next_code]
        chords = (state.chords[0], new_chord) if j else (new_chord, state.chords[1])
        queues = (state.queues[0], new_q) if j else (new_q, state.queues[1])
        return State(black, chords, queues, cells, hands)

    def choices(self, state, back=False):
        return {x: end for x in range(self.n)
                if (end := self.move(state, x, back)) is not None}
