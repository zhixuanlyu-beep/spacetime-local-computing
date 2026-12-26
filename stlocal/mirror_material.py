"""Named, canonical material graph on a fixed, opposed M32 pair."""
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256

from .dilation import Site, advance, bits, validate_ports
from .dyadic import Atom, Capacity, canonical_chain, cross, redistribute, shift, stretch
from .evidence import canonical


@dataclass(frozen=True)
class Material:
    state: int
    cells: tuple
    lines: tuple

    def edges(self, board):
        def directed(a, b, port, reverse):
            edge = ((a.name, port, "r"), (b.name, port, "l"))
            return edge[::-1] if reverse else edge

        for j, left in enumerate(self.cells):
            right = self.cells[(j+1) % board.n]
            reverse = self.state >> j & 1
            yield directed(left, right, "b", reverse)
            if self.lines[j]:
                chain = (left, *self.lines[j], right)
                for u, v in zip(chain, chain[1:]):
                    yield directed(u, v, "g", reverse)
        for region in board.regions:
            f, c = region.fast, region.center
            u, v = (f, c) if region.sigma == 1 else (c, f)
            d = self.state >> region.chord & 1
            yield directed(self.cells[u], self.cells[v], "d", d ^ (region.sigma < 0))
            j = region.internal[2]
            yield directed(self.cells[j], self.cells[(j+1) % board.n], "d", self.state >> j & 1)

    def validate(self, grid, limit):
        if (len(self.cells) != grid.n or len(self.lines) != grid.n
                or not grid.board.valid(self.state)):
            raise ValueError("invalid geometry")
        for width, row in zip(grid.widths, self.lines, strict=True):
            if len(row)+1 > min(width, limit):
                raise Capacity("dyadic limit")
            if canonical_chain(bits(row)) != bits(row):
                raise ValueError("noncanonical line")
        validate_ports(self.cells+sum(self.lines, ()), self.edges(grid.board))
        return self

    def payload(self, grid):
        values = list(bits(self.cells))
        for width, line in zip(grid.widths, self.lines, strict=True):
            values.extend(stretch(bits(line), width))
        return sum(v << (2*j) for j, v in enumerate(values))

    def occupation(self):
        slots = self.cells+sum(self.lines, ())
        return tuple(sum((s.bits >> k) & 1 for s in slots) for k in (0, 1))

    def fire(self, grid, x, limit, back=False):
        """All particle/name edits are local. Board.apply also audits acyclicity."""
        state = grid.board.apply(self.state, x, back)
        delta = -1 if back else 1
        cells, lines = list(self.cells), list(self.lines)
        region = grid.centers.get(x)
        if region is None:
            u, v, mask = (x-1) % grid.n, (x+1) % grid.n, 1
            lines[u], lines[x] = advance(lines[x], delta), advance(lines[u], delta)
        else:
            u, v, w = region.fast, region.slow, region.middle
            sign = region.sigma
            mask = 1 if sign == 1 else 2
            left, right, single = (lines[j][::sign] for j in region.internal)
            a, value, b, c = cross(bits(left), cells[w].bits, bits(right), bits(single), limit)
            bundle = left + (cells[w],) + right + single
            values = a + (value,) + b + c
            names = redistribute(tuple(s.name for s in bundle), len(values), delta)
            result = tuple(Site(k, z) for k, z in zip(names, values, strict=True))
            mid, split = len(a), len(a)+1+len(b)
            cells[w] = result[mid]
            for j, line in zip(region.internal, (result[:mid], result[mid+1:split], result[split:]),
                               strict=True):
                lines[j] = line[::sign]
        # Bits keep their physical channel identity in the global frame.
        p, q, m = cells[u], cells[v], cells[x]
        cells[u] = Site(p.name, (p.bits & (3-mask)) | (m.bits & mask))
        cells[v] = Site(q.name, (q.bits & mask) | (m.bits & (3-mask)))
        cells[x] = Site(shift(m.name, delta), (p.bits & mask) | (q.bits & (3-mask)))
        return Material(state, tuple(cells), tuple(lines))


def start(grid, word, payload, limit=None):
    if type(payload) is not int or not 0 <= payload < 1 << grid.lanes:
        raise ValueError("payload does not fit")
    state = grid.board.seed(word)
    cells = tuple(Site(Atom(j), payload >> (2*j) & 3) for j in range(grid.n))
    lines = []
    for line in grid.lines:
        values = canonical_chain(tuple(payload >> (2*j) & 3 for j in line))
        stride = (len(line)+1)//(len(values)+1)
        lines.append(tuple(Site(Atom(line[stride*(j+1)-1]), v) for j, v in enumerate(values)))
    result = Material(state, cells, tuple(lines)).validate(grid, 2*grid.d if limit is None else limit)
    if result.payload(grid) != payload:
        raise ArithmeticError("loss on preparation")
    return result


@lru_cache(maxsize=16384)
def name_tree(name, tags):
    if isinstance(name, Atom):
        return (name.root, name.path, name.tag if tags else 0)
    return (name_tree(name.left, tags), name_tree(name.right, tags))


def signature(world, tags=True):
    obj = [world.state, [[(name_tree(s.name, tags), s.bits) for s in row]
                         for row in (world.cells, *world.lines)]]
    return sha256(canonical(obj)).hexdigest()


@lru_cache(maxsize=16384)
def size(name, width):
    """Leaf count, tree depth, fragment length and self-delimiting bit count."""
    if isinstance(name, Atom):
        tag = 2*abs(name.tag)-int(name.tag < 0)
        length = len(name.path)
        # Node flag, fixed root, unary fragment length, fragment, gamma(tag+1).
        return 1, 0, length, 1+width+2*length+1+2*(tag+1).bit_length()-1
    a, b = size(name.left, width), size(name.right, width)
    return a[0]+b[0], 1+max(a[1], b[1]), max(a[2], b[2]), 1+a[3]+b[3]


def measure(grid, world):
    width = (grid.slots-1).bit_length()
    sites = world.cells+sum(world.lines, ())
    values = [size(s.name, width) for s in sites]
    return {"leaves": sum(v[0] for v in values), "tree_depth": max(v[1] for v in values),
            "path": max(v[2] for v in values), "name_bits": sum(v[3] for v in values),
            "gray": len(sites)-grid.n, "fast": max(map(len, world.lines[grid.s+1:]))+1,
            "slow": max(map(len, world.lines[:grid.s+1]))+1}


def undo(grid, final, counts, limit, high=True):
    """No forward order is available here. Reconstruct from per-site counters."""
    if len(counts) != grid.n or any(type(n) is not int or n < 0 for n in counts):
        raise ValueError("invalid rollback frame")
    remaining = list(counts)
    world = final
    sites = range(grid.n-1, -1, -1) if high else range(grid.n)
    events = []
    for _ in range(sum(counts)):
        for x in sites:
            if remaining[x] and grid.board.candidate(world.state, x, True) is not None:
                world = world.fire(grid, x, limit, back=True)
                remaining[x] -= 1
                events.append(x)
                break
        else:
            raise ValueError("inconsistent rollback frame")
    return world.validate(grid, limit), events
