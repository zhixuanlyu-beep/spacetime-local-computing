"""Fixed-width particle coordinates on M32's two active mirror regions.

Only a carrier's geometry is padded. Zero slots have no physical vertex
in mirror_material. Permutations use the source-at-output convention.
"""
from math import lcm

from .twin import Board


def compose(first, then):
    return tuple(first[j] for j in then)


def permute(word, mapping):
    if type(word) is not int or not 0 <= word < 1 << len(mapping):
        raise ValueError("carrier does not fit")
    return sum(((word >> src) & 1) << j for j, src in enumerate(mapping))


def cycle_lengths(mapping):
    if sorted(mapping) != list(range(len(mapping))):
        raise ValueError("not a permutation")
    unseen = set(range(len(mapping)))
    lengths = []
    while unseen:
        i = min(unseen)
        count = 0
        while i in unseen:
            unseen.remove(i)
            count += 1
            i = mapping[i]
        lengths.append(count)
    return sorted(lengths)


def period(mapping):
    return lcm(*cycle_lengths(mapping))


def restricted(mapping, indices):
    remap = {x: i for i, x in enumerate(indices)}
    if len(remap) != len(indices):
        raise ValueError("duplicate channel")
    try:
        return tuple(remap[mapping[x]] for x in indices)
    except KeyError as exc:
        raise ValueError("block is not invariant") from exc


class Grid:
    def __init__(self, s, t, depth):
        if type(depth) is not int or depth < 1 or depth & (depth-1):
            raise ValueError("D must be a positive power of two")
        self.board = Board(s, t, "mirror", 3)
        self.s, self.t, self.d = s, t, depth
        self.n = n = self.board.n
        self.widths = tuple(2*depth if j <= s else depth for j in range(n))
        self.centers = {p.center: p for p in self.board.regions}
        self.lines = []
        cursor = n
        for width in self.widths:
            self.lines.append(tuple(range(cursor, cursor+width-1)))
            cursor += width-1
        self.slots = cursor
        self.lanes = 2*cursor
        if cursor != depth*(2*s+t+5):
            raise ArithmeticError("wrong slot count")

    def block(self, residue):
        """Black sites and slow midpoints at 0. Other residues are gray-only."""
        if type(residue) is not int or residue not in range(self.d):
            raise ValueError("bad residue")
        slots = list(range(self.n)) if residue == 0 else []
        for line in self.lines:
            slots.extend(slot for k, slot in enumerate(line, 1) if k % self.d == residue)
        return tuple(2*j+b for j in slots for b in (0, 1))

    def permutation(self, order):
        """Compose actual local exchanges of padded channel labels.

        No geometry-dependent truncation. The three internal lines are
        traversed in the local F -> W -> C -> S frame, reflected at B.
        """
        sites = [[2*i, 2*i+1] for i in range(self.slots)]
        for x in order:
            if type(x) is not int or x not in range(self.n):
                raise ValueError("site outside ring")
            p = self.centers.get(x)
            if p:
                u, v = p.fast, p.slow
                first, second, single = (self.lines[j][::p.sigma] for j in p.internal)
                fast = (*first, p.middle, *second)
                slow = single
                lane = int(p.sigma < 0)
            else:
                u, v, lane = (x-1) % self.n, (x+1) % self.n, 0
                fast, slow = self.lines[u], self.lines[x]
            for a, b in zip(fast, slow, strict=True):
                sites[a], sites[b] = sites[b], sites[a]
            for side, k in ((u, lane), (v, 1-lane)):
                sites[x][k], sites[side][k] = sites[side][k], sites[x][k]
        return tuple(v for row in sites for v in row)

    def profile(self, name, word):
        self.board.seed(word)
        if name == "empty":
            return 0
        if name == "full":
            return (1 << self.lanes)-1
        if name == "mixed":
            return sum(1 << k for k in range(self.lanes)
                       if (k*k+3*k+word+5*self.s+7*self.t) % 11 < 4)
        if name == "fast":
            nonzero = list(range(self.n))
            for edge in range(self.s+1, self.n):
                nonzero.extend(self.lines[edge])
            return sum(3 << (2*i) for i in nonzero)
        raise ValueError("unknown profile")
