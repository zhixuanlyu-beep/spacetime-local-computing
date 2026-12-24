"""Two truth-table compilers using the same self-inverse gates as M2.

A table's bit i is the output for input integer i, high port first.
Neither compiler accepts a circuit, a task label or a library of motifs.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations

from .components import Program
from .logic import Gate


def validate(width, truth):
    if type(width) is not int or not 1 <= width <= 7:
        raise ValueError("expected 1 through 7 sources")
    if type(truth) is not int or not 0 <= truth < (1 << (1 << width)):
        raise ValueError("out-of-domain truth vector")


ROLES = {"X": "unary_AA_3", "CX": "copy_A", "CCX": "binary_08"}


def checked_roles(library):
    """Bind the actual M2 elementary operations, dropping unused source sockets."""
    bindings = {}
    for kind, name in ROLES.items():
        block = library[name]
        expected = {"X": (1,), "CX": (0, 1), "CCX": (0, 1, 2)}[kind]
        if block.name != name or block.word != (Gate(kind, expected),):
            raise ValueError("unexpected primitive")
        bindings[kind] = (name, block.fingerprint)
    return bindings


def update(controls, target):
    return Gate(("X", "CX", "CCX")[len(controls)], (*controls, target))


def finish(width, scratch, preparation, deposits, roles):
    target = width+scratch
    gates = tuple(preparation) + tuple(update(c, target) for c in deposits) + tuple(reversed(preparation))
    return Program(width, scratch, 1, gates, tuple(roles[g.kind] for g in gates))


def monomials(width, truth):
    """Boolean Möbius transform in the subset order."""
    validate(width, truth)
    values = [(truth >> j) & 1 for j in range(1 << width)]
    for j in range(width):
        bit = 1 << j
        for k in range(len(values)):
            if k & bit:
                values[k] ^= values[k ^ bit]
    return tuple(tuple(j for j in range(width) if mask & (1 << (width-1-j)))
                 for mask, present in enumerate(values) if present)


def anf(width, truth, roles):
    terms = monomials(width, truth)
    prep, outputs, prefix = [], [], {}

    def conjunction(variables):
        if len(variables) == 1:
            return variables[0]
        if variables not in prefix:
            left = conjunction(variables[:-1])
            out = width + len(prefix)
            prep.append(update((left, variables[-1]), out))
            prefix[variables] = out
        return prefix[variables]

    for term in terms:
        controls = term if len(term) <= 2 else (conjunction(term[:-1]), term[-1])
        outputs.append(controls)
    return finish(width, len(prefix), prep, outputs, roles)


# A complemented reference is 2*(wire+1)+flip. The constants 0 and 1
# have no physical source. All other references use an existing bit.
def wire(ref):
    return (ref >> 1) - 1


def controls(node):
    """low XOR x*(low XOR high), with any common terms cancelled."""
    x, low, high = node
    if low & 1:
        raise ValueError("low edge was not normalized")
    if low:
        yield (wire(low),)
    if high & 1:
        yield (x,)
    if low >> 1 != high >> 1:
        for edge in (low, high):
            if edge >> 1:
                yield x, wire(edge)


@dataclass(frozen=True)
class Diagram:
    order: tuple
    nodes: tuple
    root: int

    @property
    def scratch(self):
        return max(0, len(self.nodes)-1)

    def rank(self):
        if not self.nodes:
            return int(self.root > 1) + (self.root & 1), 0, self.order
        total = self.root & 1
        for j, (x, low, high) in enumerate(self.nodes):
            size = int(low != 0) + (high & 1)
            if low >> 1 != high >> 1:
                size += int(low >= 2) + int(high >= 2)
            total += size * (1 if j == len(self.nodes)-1 else 2)
        return total, self.scratch, self.order

    def evaluate(self, bits):
        ref = self.root
        phase = 0
        while wire(ref) >= len(self.order):
            x, low, high = self.nodes[wire(ref)-len(self.order)]
            phase ^= ref & 1
            ref = high if bits[x] else low
        return phase ^ (ref & 1) ^ (bits[wire(ref)] if ref > 1 else 0)

    def compile(self, roles):
        width = len(self.order)
        prep, outputs = [], []
        for i, node in enumerate(self.nodes[:-1]):
            prep.extend(update(c, width+i) for c in controls(node))
        if self.nodes:
            if wire(self.root) != width + len(self.nodes)-1:
                raise ValueError("root is not last")
            outputs.extend(controls(self.nodes[-1]))
        elif self.root > 1:
            outputs.append((wire(self.root),))
        if self.root & 1:
            outputs.append(())
        program = finish(width, self.scratch, prep, outputs, roles)
        if len(program.gates) != self.rank()[0]:
            raise ValueError("decision graph accounting error")
        return program


@lru_cache(maxsize=6000)
def row_order(order):
    n = len(order)
    if (not 1 <= n <= 7 or sorted(order) != list(range(n))
            or any(type(x) is not int for x in order)):
        raise ValueError("not a permutation of the source ports")
    result = [0]
    for p in order:
        bit = 1 << (n-1-p)
        result = [j | add for j in result for add in (0, bit)]
    return bytes(result)


def diagram(values, order):
    """Merge equal subfunctions modulo a complemented output."""
    width = len(order)
    layer = [values[i] for i in row_order(order)]
    nodes, unique = [], {}
    for p in reversed(order):
        new = []
        for a, b in zip(layer[::2], layer[1::2], strict=True):
            if a == b:
                new.append(a)
            elif a < 2 and b < 2:
                new.append(2*(p+1) + a)
            else:
                flip = a & 1
                key = p, a ^ flip, b ^ flip
                if key not in unique:
                    nodes.append(key)
                    unique[key] = 2*(width+len(nodes))
                new.append(unique[key] + flip)
        layer = new
    return Diagram(order, tuple(nodes), layer[0])


def optimize(width, truth):
    validate(width, truth)
    values = tuple((truth >> j) & 1 for j in range(1 << width))
    first = best = None
    orders = reductions = 0
    for order in permutations(range(width)):
        d = diagram(values, order)
        rank = d.rank()
        if first is None:
            first = d
        if best is None or rank < cost:
            best, cost = d, rank
        orders += 1
        reductions += len(d.nodes)
    return first, best, {"orders": orders, "row_reads": orders*(1 << width),
                          "retained_nodes_over_all_orders": reductions}
