"""Boolean factor chains. Compile a description without consulting input values."""
from collections import Counter
from dataclasses import dataclass
from functools import reduce
from itertools import permutations

from .components import Builder
from .logic import bit_rows, check_bits


def width(n):
    if type(n) is not int or n not in (2, 3):
        raise ValueError("out of M7 domain")
    return 4 * n - 2


def transforms(n):
    width(n)
    yield (), ()
    for order in permutations(range(n)):
        for flags in bit_rows(n):
            yield order, flags


def reference(n, bits):
    check_bits(bits, width(n))
    for path in bit_rows(n):
        if bits[path[0]] and all(bits[2 + 4 * i + 2 * a + b]
                                 for i, (a, b) in enumerate(zip(path, path[1:]))):
            return 1
    return 0


@dataclass(eq=False, frozen=True)
class Node:
    role: str
    left: object
    right: object


def fold(role, values):
    return reduce(lambda a, b: Node(role, a, b), values)


def compile_chain(n, order, flags, library):
    size = width(n)
    if (type(order) is not tuple or type(flags) is not tuple or
            any(type(i) is not int for i in order) or
            (order and sorted(order) != list(range(n)))):
        raise ValueError("invalid order")
    check_bits(flags, len(order))
    build = Builder(size, library)
    materialized = {}

    def lower(expr):
        if type(expr) is int:
            return expr
        if expr in materialized:
            return materialized[expr]
        return build.add(expr.role, lower(expr.left), lower(expr.right))

    # A factor is a scope and a dictionary of expressions indexed by that scope.
    factors = [((0,), {(0,): 0, (1,): 1})]
    for i in range(n - 1):
        factors.append(((i, i + 1), {(a, b): 2 + 4 * i + 2 * a + b
                                     for a, b in bit_rows(2)}))

    def product_at(group, values):
        return fold("binary_08", (table[tuple(values[k] for k in scope)]
                                  for scope, table in group))

    if not order:
        result = fold("binary_14", (product_at(factors, x) for x in bit_rows(n)))
    else:
        for var, keep in zip(order, flags):
            group = [f for f in factors if var in f[0]]
            factors = [f for f in factors if var not in f[0]]
            keys = tuple(sorted({v for scope, _ in group for v in scope if v != var}))
            entries = {}
            for key in bit_rows(len(keys)):
                values = dict(zip(keys, key))
                expr = Node("binary_14", product_at(group, {**values, var: 0}),
                            product_at(group, {**values, var: 1}))
                entries[key] = expr
                if keep:
                    materialized[expr] = lower(expr)
            factors.append((keys, entries))
        if len(factors) != 1 or factors[0][0] != ():
            raise ValueError("residual variable")
        result = factors[0][1][()]
    program = build.finish(lower(result))
    counts = Counter(name for name, _ in program.witnesses)
    return program, [counts["binary_08"], counts["binary_14"]]


def bit_parallel(program, policy):
    """Pack all independent inputs in the host. One logical event per column per case.

    The scheduler depends only on occupancy. Execute its actual order on bit planes
    and require every non-output plane to return to its initial value.
    """
    net = program.net()
    run = net.run(net.load((0,) * net.width), policy, outputs=program.outputs)
    length = 1 << program.inputs
    full = (1 << length) - 1
    init = [sum(((word >> shift) & 1) << word for word in range(length))
            for shift in reversed(range(program.inputs))]
    init.extend([0] * (net.width - program.inputs))
    data = init.copy()
    for event in run.order:
        g = net.gates[event]
        if g.kind not in ("X", "CX", "CCX"):
            raise ValueError("not a bit-plane gate")
        enable = full
        for line in g.ports[:-1]:
            enable &= data[line]
        data[g.ports[-1]] ^= enable
    if data[:-1] != init[:-1] or program.output_count != 1:
        raise ValueError("dirty non-output lane")
    return format(data[-1], f"0{length}b")[::-1], run
