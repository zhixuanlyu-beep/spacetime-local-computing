"""Two separated time-dilation regions, direction projection only.

Bit j is one if black edge j points to j rather than j+1. The two high
bits reverse the corresponding fast-to-center chords. A short dilation
edge is parallel to the slow-center black edge. No clock or joint-cut
information enters a local guard.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Region:
    center: int
    sigma: int
    active: bool
    n: int
    chord: int

    @property
    def fast(self):
        return (self.center-2*self.sigma) % self.n

    @property
    def middle(self):
        return (self.center-self.sigma) % self.n

    @property
    def slow(self):
        return (self.center+self.sigma) % self.n

    @property
    def internal(self):
        """Indices of fast-middle, middle-center and center-slow edges."""
        return ((self.fast, self.middle, self.center) if self.sigma == 1 else
                (self.middle, self.center, self.slow))

    def entry(self):
        fw, wc, ca = self.internal
        return 1 << ca if self.sigma == 1 else (1 << fw) | (1 << wc)


class Board:
    def __init__(self, s, t, layout, mask):
        if (any(type(k) is not int or k < 2 for k in (s, t))
                or layout not in ("same", "mirror")
                or type(mask) is not int or mask not in range(4)):
            raise ValueError("invalid arc length, layout or activity")
        self.s, self.t, self.layout, self.mask = s, t, layout, mask
        n = self.n = s+t+4
        same = layout == "same"
        self.regions = (
            Region(0, 1, bool(mask & 1), n, n),
            Region(s+2 if same else s+1, 1 if same else -1, bool(mask & 2), n, n+1),
        )
        self.centers = tuple(p.center for p in self.regions)
        self.arcs = (tuple(range(1, s+1)), tuple(range(s+3, n-1)))
        self.exterior = self.arcs[0][:-1] + self.arcs[1][:-1]
        self.exterior_mask = sum(1 << j for j in self.exterior)
        self.entry_bits = sum(p.entry() for p in self.regions)
        self.width = (1 << n)-1
        self.allowed = self.width | (mask << n)
        self.hidden = self.width ^ self.exterior_mask
        # Compile a fixed local disk into required-zero, required-one and
        # flipped-bit masks. A mirrored region uses the opposite black polarity.
        rules = []
        for x in range(n):
            ones, zeros = 1 << ((x-1) % n), 1 << x
            flips = ones | zeros
            for region in self.regions:
                if not region.active or x not in (region.fast, region.middle, region.center):
                    continue
                d = 1 << region.chord
                if x == region.fast:
                    zeros |= d
                else:
                    ones |= d
                flips |= d
                if x == region.center:
                    extra = 1 << region.internal[0]
                    if region.sigma == 1:
                        ones |= extra
                    else:
                        zeros |= extra
                    flips |= extra
            if ones & zeros or (ones | zeros) != flips:
                raise ArithmeticError("bad local mask")
            rules.append((ones, zeros, flips))
        self.rules = tuple(rules)
        self.active = tuple(p for p in self.regions if p.active)
        self.chains = tuple((1 << e | 1 << f, 1 << p.chord, p.sigma)
                            for p in self.active for e, f, _ in (p.internal,))
        self.rim = self.width ^ sum(pair for pair, _, _ in self.chains)

    def seed(self, word):
        if type(word) is not int or not 0 <= word < 1 << len(self.exterior):
            raise ValueError("exterior direction word out of range")
        return self.entry_bits | sum(((word >> j) & 1) << e for j, e in enumerate(self.exterior))

    def word(self, state):
        return sum(((state >> e) & 1) << j for j, e in enumerate(self.exterior))

    def joint(self, state):
        return state & (self.hidden | (self.mask << self.n)) == self.entry_bits

    def valid(self, state):
        """Host audit. Contract each triangle only after excluding a local cycle.

        If the two-edge path is directed it must agree with the shortcut.
        Hence any remaining directed cycle traverses the contracted rim.
        """
        if type(state) is not int or state & ~self.allowed:
            return False
        clockwise = not state & self.rim
        counter = state & self.rim == self.rim
        for pair, d, sigma in self.chains:
            forward = bool(state & d) == (sigma < 0)
            if state & pair == (pair if forward else 0):
                return False
            clockwise = clockwise and forward
            counter = counter and not forward
        return not (clockwise or counter)

    def candidate(self, state, x, back=False):
        """None means a failed local precondition. No global test."""
        ones, zeros, flips = self.rules[x]
        if state & flips != (zeros if back else ones):
            return None
        return state ^ flips

    def choices(self, state, back=False):
        """Separate locally enabled actions from globally refused ones."""
        accepted, refused = {}, []
        for x in range(self.n):
            other = self.candidate(state, x, back)
            if other is None:
                continue
            if self.valid(other):
                accepted[x] = other
            else:
                refused.append(x)
        return accepted, refused

    def apply(self, state, x, back=False):
        if type(x) is not int or x not in range(self.n) or not self.valid(state):
            raise ValueError("invalid local address or initial direction state")
        result = self.candidate(state, x, back)
        if result is None:
            raise ValueError("local precondition")
        if not self.valid(result):
            raise ValueError("directed cycle")
        if self.candidate(result, x, not back) != state:
            raise ArithmeticError("local inverse")
        return result

    def ledger(self, start, counts):
        """Independent prediction of black orientations from site counts."""
        result = []
        for j in range(self.n):
            value = ((start >> j) & 1) + counts[j] - counts[(j+1) % self.n]
            for p in self.active:
                if p.internal[0] == j:
                    value -= p.sigma*counts[p.center]
            if value not in (0, 1):
                raise ArithmeticError("edge balance violated")
            result.append(value)
        return sum(v << j for j, v in enumerate(result))

    def path_order(self, state, path, high=False):
        """Topological order within just one of the two exterior paths."""
        pending, order = set(path), []
        while pending:
            for j in (reversed(path) if high else path):
                if j not in pending:
                    continue
                if j-1 in pending and not (state >> (j-1) & 1):
                    continue
                if j+1 in pending and state >> j & 1:
                    continue
                pending.remove(j)
                order.append(j)
                break
            else:
                raise ArithmeticError("cycle in a path")
        return order

    def construction(self, start, high=False):
        """An existence witness, distinct from either free-running scheduler."""
        if self.layout != "mirror" or self.mask != 3 or not self.joint(start):
            raise ValueError("requires a mirror pair at an entry cut")
        slow, fast = (self.path_order(start, arc, high) for arc in self.arcs)
        regions = self.regions[::-1] if high else self.regions
        return slow + fast + [p.middle for p in regions] + fast + [p.center for p in regions]


def prediction(board, start, u, v):
    """Minimum visits at a proposed joint cut. No transition calls."""
    if any(type(k) is not int or k < 0 for k in (u, v)):
        raise ValueError("bad return request")
    if not board.joint(start):
        raise ValueError("requires a joint entry cut")
    visits = [0]*board.n
    for region, z in zip(board.regions, (u, v), strict=True):
        visits[region.center] = visits[region.middle] = visits[region.slow] = z
        visits[region.fast] = z*(1+int(region.active))
    residuals = []
    for path in board.arcs:
        left, right = visits[path[0]], visits[path[-1]]
        q = sum((start >> j) & 1 for j in path[:-1])
        residuals.append(q+left-right)
        p = 0
        for j in path[:-1]:
            if j != path[0]:
                visits[j] = max(0, left-p, right-q)
            reverse = (start >> j) & 1
            p += 1-reverse
            q -= reverse
    feasible = all(0 <= m < len(path) for m, path in zip(residuals, board.arcs, strict=True))
    return residuals, visits if feasible else None


def frequencies(board):
    """Primitive count ray allowed by a nonempty return of all directions."""
    if not board.active:
        return [1]*board.n
    if board.mask == 3 and board.layout == "mirror":
        return [2 if j in board.arcs[1] else 1 for j in range(board.n)]
    return None


def follow(board, initial, high=False, limit=None):
    """No quotas or resets. A visited-state table is only an external stop test."""
    limit = 8*board.n**2 if limit is None else limit
    if type(limit) is not int or limit < 0 or not board.valid(initial):
        raise ValueError("invalid limit or start state")
    seen = {}
    trace = []
    refused, state = 0, initial
    while state not in seen:
        if len(trace) >= limit:
            return {"status": "budget", "events": trace, "state": state, "refused": refused}
        seen[state] = len(trace)
        moves, blocked = board.choices(state)
        refused += len(blocked)
        if not moves:
            return {"status": "terminal", "events": trace, "state": state, "refused": refused}
        x = (max if high else min)(moves)
        trace.append(x)
        state = moves[x]
    period = trace[seen[state]:]
    return {"status": "repeat", "events": trace, "state": state, "refused": refused,
            "start": seen[state], "period_counts": [period.count(x) for x in range(board.n)]}
