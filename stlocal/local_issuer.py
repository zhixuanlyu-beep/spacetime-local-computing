"""M46 supplement. An online issuer on the same ring, without occurrence numbers.

Only the two exterior links incident to A have two lanes. Every ordinary
neighbor needs permission on *both* lanes at a doubled interface. Cursors
and edge tokens are classical. A scheduler can choose any granted action.
"""
from collections import Counter
from dataclasses import dataclass

from .chamber_law import instructions
from .pulse_order import SHARED


@dataclass(frozen=True, slots=True)
class Tokens:
    rim: int
    positions: tuple


class Issuer:
    def __init__(self, ring, b):
        if b not in (0, 1):
            raise ValueError("fixed B control required")
        self.ring = ring
        self.border = (ring.a.center, ring.a.fast-1)
        self.sites = frozenset((ring.a.fast, ring.a.middle, ring.a.center))
        self.paths = []
        for lane, (r, control) in enumerate(((ring.a, 0), (ring.a, 1), (ring.regions[1], b))):
            roles = {"F": r.fast, "W": r.middle, "C": r.center}
            word = tuple((roles[name], lane if lane < 2 and 0 < j < 6 else SHARED)
                         for j, (_, name) in enumerate(instructions(control)))
            self.paths.append(word)
        labels = [j for j in range(ring.n)
                  if all(j not in r.internal[:2] for r in ring.regions)]
        self.tokens = {j: (1 << i) for i, j in enumerate(labels)}
        for i, j in enumerate(self.border):
            self.tokens[j] |= 1 << (len(labels)+i)
        self.width = len(labels)+len(self.border)+3*len(self.paths)
        static = {g for path in self.paths for g in path}
        static.update((x, SHARED) for x in range(ring.n) if x not in ring.switches)
        self.rules = {}
        for pulse in sorted(static):
            x, selector = pulse
            lanes = tuple(i for i, path in enumerate(self.paths) if pulse in path)
            left, right = (self.mask(j, selector) for j in (x-1, x))
            self.rules[pulse] = (left | right, left, lanes)

    def mask(self, j, selector):
        mask = self.tokens.get(j, 0)
        if j in self.border and selector != SHARED:
            first = mask & -mask
            return first if selector == 0 else mask ^ first
        return mask

    def entrance(self, start):
        rim = sum(bit for j, bit in self.tokens.items() if start.black >> j & 1)
        return Tokens(rim, (0, 0, 0))

    def move(self, state, pulse, back=False):
        """Partial bijection. Guards inspect only incident links and local cursors."""
        mask, ones, lanes = self.rules[pulse]
        if state.rim & mask != (mask ^ ones if back else ones):
            return None
        pos = state.positions
        for lane in lanes:
            if self.paths[lane][pos[lane]-int(back)] != pulse:
                return None
        if lanes:
            new = list(pos)
            for lane in lanes:
                new[lane] = (pos[lane]+(-1 if back else 1)) % 7
            pos = tuple(new)
        return Tokens(state.rim ^ mask, pos)

    def priority(self, state, pulse, policy, back=False):
        """Issue order is a test choice external to move. Ties need local cursors only."""
        x, sel = pulse
        index = 0
        if sel != SHARED:
            here = (state.positions[sel]-int(back)) % 7
            index = sum(p[0] == x for p in self.paths[sel][:here])
        if policy == "high":
            return 0, -x, -index, -sel
        if policy not in ("low", "first", "defer"):
            raise ValueError("unknown priority")
        group = {"low": 0, "first": -1, "defer": 1}[policy]
        return group*int(x in self.sites), x, index, sel

    def prefix(self, positions, at_a, at_b):
        counts = Counter()
        for i, (path, r, n) in enumerate(zip(self.paths, positions, (at_a, at_a, at_b), strict=True)):
            for k, pulse in enumerate(path):
                if i != 1 or pulse[1] != SHARED:
                    counts[pulse] += n+int(k < r)
        return counts

    def recover(self, start, state, at_a):
        """Reconstruct a boundary, not a guard. Uses both entrance and end.

        The first actor on each link is ahead by one precisely when the
        two polarities differ. Integrate outwards starting with A.
        """
        if (type(at_a) is not int or at_a < 0 or len(state.positions) != 3
                or any(type(j) is not int or j not in range(7) for j in state.positions)
                or state.rim < 0 or state.rim >> (self.width-9)
                or bool(state.positions[0]) != bool(state.positions[1])):
            raise ValueError("bad cursor or boundary")
        ring = self.ring
        old = self.entrance(start)
        positions = state.positions

        def difference(j, lane=SHARED):
            mask = self.mask(j, lane)
            return int(bool(state.rim & mask))-int(bool(old.rim & mask))

        outside = {}

        def put(x, count):
            if count < 0 or outside.setdefault(x, count) != count:
                raise ValueError("inconsistent adjacent counts")

        for h, path in enumerate(self.paths[:2]):
            at = Counter(x for x, _ in path[:positions[h]])
            put(1, 2*at_a+at[ring.a.center]-difference(0, h))
            j = ring.a.fast-1
            put(j, 3*at_a+at[ring.a.fast]+difference(j, h))
        for x in ring.slow:
            put(x+1, outside[x]-difference(x))
        for x in reversed(ring.fast[1:-1]):
            put(x-1, outside[x]+difference(x-1))
        other = ring.regions[1]
        partial = Counter(x for x, _ in self.paths[2][:positions[2]])
        at_b, extra = divmod(outside[other.center]-partial[other.center], 2)
        if extra or at_b < 0 or 3*at_b+partial[other.fast] != outside[other.fast]:
            raise ValueError("inconsistent B visits")
        counts = self.prefix(positions, at_a, at_b)
        counts.update({(x, SHARED): n for x, n in outside.items() if x not in ring.switches})
        return counts
