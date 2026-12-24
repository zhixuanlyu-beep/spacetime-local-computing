"""One-bar, border-free ring instances of Arrighi, Costes & Maignan, fig. 3.

Array indices are addresses, not particle names or scheduling priorities.
Positive orientations point from index t to t+1. The long d edge runs
from -2 to 0 for bridge=+1. The short d edge is parallel to black edge 0.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache

from .dyadic import Atom, Pair, canonical_chain, cross, distinct, redistribute, rename, shift


class Unready(ValueError):
    """No matching input disk at this vertex."""


class Boundary(ValueError):
    """Missing incident edge at a required port."""


@dataclass(frozen=True)
class Site:
    name: Atom | Pair
    bits: int = 0

    def __post_init__(self):
        if type(self.bits) is not int or self.bits not in range(4):
            raise ValueError("invalid particle bits")


def bits(chain):
    return tuple(s.bits for s in chain)


@lru_cache(maxsize=4096)
def advance(chain, delta):
    return tuple(Site(shift(s.name, delta), s.bits) for s in chain)


def validate_ports(sites, edges):
    """Check the explicit b/d/g graph, including ports on the gray vertices."""
    names = [s.name for s in sites]
    distinct(names)
    degree = dict.fromkeys(names, 0)
    neighbors = defaultdict(list)
    used = defaultdict(set)
    for (a, c, side), (b, d, other) in edges:
        if c != d or c not in ("b", "g", "d") or {side, other} != {"l", "r"}:
            raise ValueError("incompatible ports")
        for node, port in ((a, (c, side)), (b, (d, other))):
            if node not in degree:
                raise Boundary("edge leaves the ring")
            if port in used[node]:
                raise ValueError("multiple peers on one port")
            used[node].add(port)
        neighbors[a].append(b)
        degree[b] += 1
    for name in names:
        ports = used[name]
        if not ({("b", "r"), ("b", "l")} <= ports
                or ports == {("g", "l"), ("g", "r")}):
            raise Boundary("incomplete vertex")
    todo = [v for v, d in degree.items() if not d]
    visited = 0
    while todo:
        v = todo.pop()
        visited += 1
        for w in neighbors[v]:
            degree[w] -= 1
            if not degree[w]:
                todo.append(w)
    if visited != len(degree):
        raise ValueError("directed cycle")


def layout(k, mode, invert):
    if mode not in ("uniform", "literal"):
        raise ValueError("unknown transcription")
    # On transposed input k3 undoes k4, k4 undoes k3.
    if mode == "literal":
        if invert and k == "3":
            return (2, 0, 3, 1)
        if not invert and k == "4":
            return (1, 3, 0, 2)
    return (2, 3, 0, 1)


@dataclass(frozen=True)
class Ring:
    cells: tuple[Site, ...]
    black: tuple[int, ...]
    bridge: int
    lines: tuple[tuple[Site, ...], ...]

    def sites(self):
        return self.cells + sum(self.lines, ())

    def edges(self):
        def edge(a, b, c, sign):
            endpoints = ((a.name, c, "r"), (b.name, c, "l"))
            return endpoints[::sign]

        for j, sign in enumerate(self.black):
            left, right = self.cells[j], self.cells[(j + 1) % len(self.cells)]
            yield edge(left, right, "b", sign)
            if self.lines[j]:
                row = (left,) + self.lines[j] + (right,)
                for a, b in zip(row, row[1:]):
                    yield edge(a, b, "g", sign)
        yield edge(self.cells[-2], self.cells[0], "d", self.bridge)
        yield edge(self.cells[0], self.cells[1], "d", self.black[0])

    def validate(self):
        if not (5 <= len(self.cells) == len(self.black) == len(self.lines)):
            raise Boundary("incomplete ring")
        if set(self.black + (self.bridge,)) - {-1, 1}:
            raise ValueError("invalid orientation")
        for row in self.lines:
            if canonical_chain(bits(row)) != bits(row):
                raise ValueError("redundant gray subdivision")
        validate_ports(self.sites(), self.edges())
        return self

    def renamed(self):
        def change(s):
            return Site(rename(s.name), s.bits)
        return replace(self, cells=tuple(map(change, self.cells)),
                       lines=tuple(tuple(map(change, line)) for line in self.lines))

    def transpose(self):
        return replace(self, black=tuple(-s for s in self.black), bridge=-self.bridge)

    def cone(self, x, backward=False):
        """Recognize the six concrete forms of fig. 3, including both dotted edges."""
        n = len(self.cells)
        x %= n
        sign = -1 if backward else 1
        if self.black[x-1] != -sign or self.black[x] != sign:
            raise Unready("not a black source")
        if x == 0:
            if self.black[-2] != -sign or self.bridge != -sign:
                raise Unready("bar left side has not reloaded")
            return "2"
        if x == n-2:
            if self.bridge != sign:
                raise Unready("dilation dependency")
            return "3" if self.black[-1] == sign else "4"
        if x == n-1:
            if self.bridge != -sign:
                raise Unready("opposite spanning dilation edge")
            return "1-span"
        return "1-left" if x == 1 else "1"

    def step(self, x, mode="literal", *, backward=False, mirror=False, limit=8):
        """A forward step, its actual inverse, or T A^- T (backward+mirror).

        A validated ring is required. No graph traversal, history or global
        clock is used to decide or carry out the local edit.
        """
        if mirror and not backward:
            raise ValueError("mirror is an inverse test only")
        n = len(self.cells)
        x %= n
        kind = self.cone(x, backward)
        delta = -1 if backward else 1
        u = (x - (2 if kind == "2" else 1)) % n
        v = (x + 1) % n
        cells, black, lines = list(self.cells), list(self.black), list(self.lines)
        lhs = cells[u].bits & 1, cells[x].bits >> 1, cells[x].bits & 1, cells[v].bits >> 1
        a, b, c, d = (lhs[p] for p in layout(kind, mode, backward and not mirror))
        cells[u] = Site(cells[u].name, (cells[u].bits & 2) | a)
        cells[x] = Site(shift(cells[x].name, delta), 2*b + c)
        cells[v] = Site(cells[v].name, 2*d | (cells[v].bits & 1))
        if kind == "2":
            w = n - 1
            bundle = lines[u] + (cells[w],) + lines[w] + lines[x]
            left, sigma, right, out = cross(bits(lines[u]), cells[w].bits,
                                             bits(lines[w]), bits(lines[x]), limit)
            values = left + (sigma,) + right + out
            names = redistribute(tuple(s.name for s in bundle), len(values), delta)
            row = tuple(map(Site, names, values))
            first, second = len(left), len(left) + 1 + len(right)
            lines[u], cells[w] = row[:first], row[first]
            lines[w], lines[x] = row[first+1:second], row[second:]
            black[w] *= -1
        else:
            lines[u], lines[x] = advance(lines[x], delta), advance(lines[u], delta)
        black[u] *= -1
        black[x] *= -1
        bridge = -self.bridge if x in (0, n-1, n-2) else self.bridge
        return Ring(tuple(cells), tuple(black), bridge, tuple(lines))
