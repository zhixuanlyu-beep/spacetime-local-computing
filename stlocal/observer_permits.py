"""M61. Reversible adjacent permissions. There is no counter in a guard."""
from collections import Counter
from itertools import combinations

from .align import sweep
from .stream_ring import StreamRing


class Permits:
    def __init__(self, s, t, word):
        if t < 4 or s-word.bit_count() != 3:
            raise ValueError("need a matched slow path and two local occupations")
        self.ring = ring = StreamRing(s, t)
        self.word = word
        self.size = ring.n+3
        self.mixer, self.reader, self.clear = taps = tuple(range(ring.n, self.size))
        self.names = taps
        self.order = sweep(ring, word)+taps
        rank = {x: j for j, x in enumerate(self.order)}
        pairs = set()

        def link(x, y):
            pairs.add((x, y) if rank[x] < rank[y] else (y, x))

        for path in ((ring.regions[0].center, *ring.slow, ring.regions[1].center), ring.fast):
            for i, j in zip(path, path[1:]):
                link(i, j)
        for p in ring.regions:
            for x, y in combinations((p.fast, p.middle, p.center), 2):
                link(x, y)
        for x, y in combinations(taps, 2):
            link(x, y)
        for gate in taps:
            # M reads both edges. O and E touch the last edge only.
            for x in ring.fast[-(3 if gate == self.mixer else 2):]:
                link(x, gate)
        self.pairs = tuple(sorted(pairs))
        self.forward, self.backward = [0]*self.size, [0]*self.size
        for j, (x, y) in enumerate(self.pairs):
            self.forward[y] |= 1 << j
            self.backward[x] |= 1 << j
        self.flip = [x | y for x, y in zip(self.forward, self.backward, strict=True)]
        self.vertices = (range(self.size), range(self.size-1, -1, -1))
        self.early, self.late = self.distances(), self.distances(True)

    def enabled(self, flags, x, back=False):
        return flags & self.flip[x] == (self.backward if back else self.forward)[x]

    def pick(self, flags, high, *, remaining=None):
        """remaining identifies a host rollback boundary only."""
        guard = self.backward if remaining is not None else self.forward
        for x in self.vertices[high]:
            if (remaining is None or remaining[x]) and flags & self.flip[x] == guard[x]:
                return x
        raise ArithmeticError("no local permission")

    def distances(self, reverse=False):
        # For x -> y initially, h_y >= h_x-1 and h_x >= h_y.
        ds = [self.size]*self.size
        ds[self.reader] = 0
        for _ in range(self.size):
            for i, j in self.pairs:
                x, y = (j, i) if reverse else (i, j)
                ds[y] = min(ds[y], ds[x]+1)
                ds[x] = min(ds[x], ds[y])
        if self.size in ds:
            raise ArithmeticError("unconnected permit graph")
        return ds

    def limits(self, j):
        """Min/max issued work up to and including the j-th O, with witnesses."""
        if type(j) is not int or j < 1:
            raise ValueError("positive local ordinal required")
        least = [max(0, j-d) for d in self.early]
        most = [j-1+d for d in self.late]
        most[self.reader] += 1
        return least, most

    def interval(self, j):
        return tuple(map(sum, self.limits(j)))

    def witness(self, counts, high):
        """Realize a specified feasible frontier, reserving its last O for the end."""
        left, order, flags = list(counts), [], 0
        left[self.reader] -= 1
        if min(left) < 0:
            raise ValueError("infeasible target")
        for _ in range(sum(left)):
            for x in self.vertices[high]:
                if left[x] and self.enabled(flags, x):
                    break
            else:
                raise ArithmeticError("infeasible frontier")
            flags ^= self.flip[x]
            order.append(x)
            left[x] -= 1
        if not self.enabled(flags, self.reader):
            raise ArithmeticError("final O not enabled")
        return order+[self.reader]


def closure(ctrl):
    """All orientations accessible from the initial acyclic permit assignment."""
    seen, todo, hist, edges, squares = {0}, [0], [Counter(), Counter()], [0, 0], [0, 0]
    while todo:
        flags = todo.pop()
        for back in (False, True):
            enabled = [x for x in range(ctrl.size) if ctrl.enabled(flags, x, back)]
            if not enabled:
                raise ArithmeticError("empty frontier")
            hist[back][len(enabled)] += 1
            for x in enabled:
                dst = flags ^ ctrl.flip[x]
                if not ctrl.enabled(dst, x, not back):
                    raise ArithmeticError("reverse permit missing")
                edges[back] += 1
                if dst not in seen:
                    seen.add(dst)
                    todo.append(dst)
            for x, y in combinations(enabled, 2):
                if (ctrl.flip[x] & ctrl.flip[y] or not ctrl.enabled(flags ^ ctrl.flip[x], y, back)
                        or not ctrl.enabled(flags ^ ctrl.flip[y], x, back)):
                    raise ArithmeticError("enabled conflicting gates")
                squares[back] += 1
    return dict(states=len(seen), degrees=[sorted(h.items()) for h in hist],
                edges=edges, squares=squares, links=len(ctrl.pairs),
                maximum_degree=max(v.bit_count() for v in ctrl.flip))
