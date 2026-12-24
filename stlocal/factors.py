"""Value-independent elimination over small Boolean factor graphs."""
from dataclasses import dataclass
from itertools import permutations
from functools import reduce

from .components import Builder
from .logic import bit_rows, check_bits


@dataclass(frozen=True)
class Problem:
    variables: int
    edges: tuple

    def __post_init__(self):
        n = self.variables
        if type(n) is not int or not 2 <= n <= 4:
            raise ValueError("unsupported size")
        if (type(self.edges) is not tuple or len(self.edges) != n - 1
                or any(type(e) is not tuple or len(e) != 2 or e[0] == e[1]
                       or any(type(x) is not int or not 0 <= x < n for x in e) for e in self.edges)):
            raise ValueError("expected typed, oriented edges")
        found = {0}
        for _ in range(n):
            for edge in self.edges:
                if found.intersection(edge):
                    found.update(edge)
        if len(found) != n:
            raise ValueError("disconnected factors")

    @property
    def width(self):
        return 2 + 4 * len(self.edges)

    def truth(self, bits):
        check_bits(bits, self.width)
        for state in bit_rows(self.variables):
            if bits[state[0]] and all(bits[2 + 4*i + 2*state[a] + state[b]]
                                      for i, (a, b) in enumerate(self.edges)):
                return 1
        return 0

    def transforms(self):
        yield (), ()
        for order in permutations(range(self.variables)):
            for flags in bit_rows(self.variables):
                yield order, flags

    def program(self, order=(), flags=()):
        """Generate a straight-line program. Only forced table entries are shared."""
        n = self.variables
        if (type(order) is not tuple or any(type(x) is not int for x in order)
                or (order and sorted(order) != list(range(n)))):
            raise ValueError("invalid permutation")
        check_bits(flags, len(order))
        ops = []

        def emit(op, a, b):
            ops.append((op, a, b))
            return self.width + len(ops) - 1

        def lower(expr):
            if type(expr) is int:
                return expr
            kind, a, b = expr
            return emit(kind, lower(a), lower(b))

        def folded(kind, values):
            return reduce(lambda a, b: (kind, a, b), values)

        # Start with a unary factor at vertex zero, then the oriented edge tables.
        factors = [((0,), {(0,): 0, (1,): 1})]
        for i, edge in enumerate(self.edges):
            factors.append((edge, {x: 2 + 4*i + 2*x[0] + x[1] for x in bit_rows(2)}))

        def term(group, assigned):
            return folded("and", (table[tuple(assigned[i] for i in vs)] for vs, table in group))

        if order:
            for axis, keep in zip(order, flags):
                group = [f for f in factors if axis in f[0]]
                factors = [f for f in factors if axis not in f[0]]
                axes = tuple(sorted({i for vs, _ in group for i in vs} - {axis}))
                result = {}
                for key in bit_rows(len(axes)):
                    indexed = dict(zip(axes, key))
                    expr = ("or", term(group, {**indexed, axis: 0}),
                            term(group, {**indexed, axis: 1}))
                    result[key] = lower(expr) if keep else expr
                factors.append((axes, result))
            final = lower(factors[0][1][()])
        else:
            final = lower(folded("or", (term(factors, row) for row in bit_rows(n))))
        if final != self.width + len(ops) - 1:
            raise ValueError("bad final binding")
        return tuple(ops)


def reversible(width, ops, library):
    builder = Builder(width, library)
    bindings = list(range(width))
    for op, l, r in ops:
        role = {"and": "binary_08", "or": "binary_14"}[op]
        bindings.append(builder.add(role, bindings[l], bindings[r]))
    return builder.finish(bindings[-1])


def planes(width):
    """Each input slot over all assignments; bit 0 denotes the all-zero row."""
    if type(width) is not int or not 1 <= width <= 14:
        raise ValueError("unsupported domain")
    ones = (1 << (1 << width)) - 1
    return tuple((ones // ((1 << period) + 1)) << period
                 for period in (1 << i for i in reversed(range(width))))


def verify_planes(program, inputs, truth):
    """Execute a local FIFO order over all columns, then invert in a different order."""
    net = program.net()
    initial = net.load((0,) * net.width)
    forward = net.run(initial, "fifo", outputs=program.outputs)
    reverse = net.run(forward.final, "lifo", backward=True)
    if reverse.final != initial:
        raise ValueError("incorrect inverse")
    all_bits = (1 << (1 << program.inputs)) - 1
    for target in (0, all_bits):
        start = [*inputs, *([0] * program.scratch), target]
        data = start.copy()
        for order, expected in ((forward.order, [*start[:-1], target ^ truth]), (reverse.order, start)):
            for j in order:
                g = program.gates[j]
                if g.kind not in ("X", "CX", "CCX"):
                    raise ValueError("unexpected gate")
                active = all_bits
                for w in g.ports[:-1]:
                    active &= data[w]
                data[g.ports[-1]] ^= active
            if data != expected:
                raise ValueError("wrong truth plane, dirty scratch or inverse")
    return {"work": len(net.gates), "peak_bits": net.width, "scratch": program.scratch,
            "uncompute": (len(net.gates) - 1) // 2, "depth": net.depth,
            "output_ready": forward.readable, "witness_lookups": len(program.witnesses)}
