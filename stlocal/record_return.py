"""M53 supplement. Predict fresh-record effects from two first arrivals and returns.

A digit records the outgoing left bit. A rightward choice and an empty visit
both read zero, but only a hit resets the time to the next arrival.
"""
from dataclasses import dataclass
from functools import lru_cache

from .chamber_field import Setting, apply, norm, predicted, prepare
from .record_effects import reduced


@dataclass(frozen=True)
class Returns:
    left: int
    right: int
    a: int
    b: int
    early: int

    @classmethod
    def chain(cls, t, bits, i):
        if not 0 <= bits < (1 << (t-1)) or not 1 <= i < t-1 or t < 4:
            raise ValueError("invalid oriented chain")
        a = 1 + (bits & ((1 << i)-2)).bit_count()
        b = 1 + (~bits & ((1 << (t-2))-(1 << i))).bit_count()
        return cls(i, t-1-i, a, b, bits >> (t-2))

    def meeting(self):
        """Number of early right reflections before a joint hit, or None."""
        h, rem = divmod(self.a-self.b, self.right)
        return h if h >= 0 and rem == 0 else None

    def samples(self):
        """List all passes with right occupancy at F before a shared hit."""
        h = self.meeting()
        if h is None:
            raise ValueError("no common hit")
        return tuple(j*self.right+self.early for j in range(1-self.early, h+1))

    def next(self, pair, bit):
        # A zero countdown is a dead alternative, never a new hit.
        def advance(v):
            if v == 1:
                return self.left if bit else self.right
            return v-1 if v and not bit else 0
        return tuple(map(advance, pair))

    def scan(self, value, n):
        if n < 0 or not 0 <= value < (1 << n):
            raise ValueError("invalid record")
        u, v = self.a, self.b
        x = y = 0
        for j in reversed(range(n)):
            x += u == 1
            y += v == 1
            u, v = self.next((u, v), (value >> j) & 1)
        return (x if u else None), (y if v else None)

    def matrix(self, value, n, clock, q):
        """Exact two-entrance effect of one n-bit history (initial zeroes included)."""
        x, y = self.scan(value, n)
        h = self.meeting()
        if x is None or y is None or h is None or n < self.a:
            re, im, d = 0, 0, 1
        else:
            # Each solo right reflection contributes (1+i)/2. At joint
            # scattering the off-diagonal is +i/2 for right, -i/2 for left.
            re, im, d = overlap(self.samples(), clock, q)
            for _ in range(h):
                re, im, d = re-im, re+im, 2*d
            sign = 1-2*((value >> (n-self.a)) & 1)
            re, im, d = -sign*im, sign*re, d << x
        common = max(d, 1 << (x or 0), 1 << (y or 0))
        if common % d:
            raise ArithmeticError("expected dyadic denominator")
        return reduced([0 if x is None else common >> x, 0 if y is None else common >> y,
                        re*(common//d), im*(common//d), common])


@lru_cache(maxsize=1024)
def overlap(samples, clock, q):
    """The last zero-only suffix acts on both states and preserves inner product."""
    a, b = prepare(clock), prepare(clock)
    mode = Setting(q)
    for j in range(1, max(samples, default=0)+1, 3):
        a = apply(predicted(mode, 0), a)
        b = apply(predicted(mode, int(j in samples)), b)
    re = im = 0
    for index, (x, y) in a.items():
        u, v = b.get(index, (0, 0))
        re += x*u+y*v
        im += x*v-y*u
    return re, im, norm(a)


class Codebook:
    """Suffix counts on a finite automaton. No list of all histories is needed."""
    def __init__(self, device, n):
        if type(n) is not int or n < 0:
            raise ValueError("negative or non-integer horizon")
        self.start, self.n = (device.a, device.b), n
        self.edges = {}
        pending = [self.start]
        while pending:
            p = pending.pop()
            if p == (0, 0) or p in self.edges:
                continue
            self.edges[p] = tuple(device.next(p, bit) for bit in (0, 1))
            pending.extend(self.edges[p])
        self.counts = [{p: 1 for p in self.edges}]
        for _ in range(n):
            last = self.counts[-1]
            self.counts.append({p: last.get(a, 0)+last.get(b, 0)
                                for p, (a, b) in self.edges.items()})
        self.size = self.counts[-1][self.start]
        self.width = (self.size-1).bit_length()

    def rank(self, value):
        if not 0 <= value < 1 << self.n:
            raise ValueError("outside record width")
        index, p = 0, self.start
        for j in reversed(range(self.n)):
            low, high = self.edges[p]
            bit = (value >> j) & 1
            if bit:
                index += self.counts[j].get(low, 0)
            p = high if bit else low
            if p == (0, 0):
                raise ValueError("impossible record")
        return index

    def unrank(self, index):
        if not 0 <= index < self.size:
            raise ValueError("invalid rank")
        value, p = 0, self.start
        for j in reversed(range(self.n)):
            lo, hi = self.edges[p]
            amount = self.counts[j].get(lo, 0)
            bit = int(index >= amount)
            value = 2*value+bit
            if bit:
                index -= amount
            p = hi if bit else lo
        return value

    def encode(self, word, register, back=False):
        """XOR two total functions. Invalid arguments in range contribute zero."""
        if not 0 <= word < 1 << self.n or not 0 <= register < 1 << self.width:
            raise ValueError("outside code registers")
        if back and register < self.size:
            word ^= self.unrank(register)
        try:
            register ^= self.rank(word)
        except ValueError:
            pass  # extension by zero on unsupported words
        if not back and register < self.size:
            word ^= self.unrank(register)
        return word, register
