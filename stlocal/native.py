"""Two independent finite native spaces, with explicit interface costs."""
from collections import Counter
from itertools import product

from .components import Program
from .interaction import Circuit, D, E, G
from .logic import Gate
from .search import ordered_gates


def trees(sources, cells):
    """Output-rooted planar trees. A branch specifies kind and parent port."""
    if cells == 0:
        yield from range(sources)
        return
    for kind, top, size in product((G, D), range(3), range(cells)):
        for left in trees(sources, size):
            for right in trees(sources, cells-1-size):
                yield kind, top, left, right


def leaves(tree):
    # An explicit eraser is used only in the P-selector stress test.
    if tree is None:
        return
    if type(tree) is int:
        yield tree
    else:
        yield from leaves(tree[2])
        yield from leaves(tree[3])


def population(n, mode, engine, cfg):
    if n not in cfg["widths"] or mode not in cfg["modes"] or engine not in cfg["engines"]:
        raise ValueError("outside the registered native domains")
    if engine == "reversible":
        gates = ordered_gates(n+1)
        for length in range(cfg["limits"]["core_gates"]+1):
            for word in product(gates, repeat=length):
                yield length, word
    else:
        symbols = n+2+int(mode == "direct")
        for cells in range(cfg["limits"]["core_cells"]+1):
            for tree in trees(symbols, cells):
                yield cells, tree


def describe(candidate, engine):
    return [g.as_list() for g in candidate] if engine == "reversible" else candidate


class NativeIC(Circuit):
    """Plug an untyped IC tree into fixed source, target and output interfaces."""

    def __init__(self, n, tree, rep, mode, context=None, inverse=False):
        if (rep not in ("S", "P") or mode not in ("direct", "wrapped")
                or context not in (None, "and", "xor", "or_last")):
            raise ValueError("bad IC boundary")
        self.rep = rep
        self.outputs = n+1+int(bool(context))
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        self.inputs = []
        sources = n+int(mode == "direct")
        uses = Counter(range(n))  # one preserved copy per source
        for index in leaves(tree):
            if not 0 <= index < sources+2:
                raise ValueError("unknown IC leaf")
            if index < sources:
                uses[index] += 1
        uses[n] += int(mode == "wrapped")
        downstream = n-1 if context == "or_last" else 0
        if context:
            uses[downstream] += 1
            uses[n] += int(inverse)
        supplied = [self.fan(self.literal(None), uses[i]) for i in range(n+1)]
        exports = [supplied[k].popleft() for k in range(n)]

        def build(node):
            if node is None:
                return self.cell(E)
            if type(node) is int:
                return (supplied[node].popleft() if node < sources
                        else self.literal(node-sources))
            kind, port, left, right = node
            if kind not in (G, D) or port not in range(3):
                raise ValueError("bad cell or port")
            stem = self.cell(kind)
            first, second = (stem+i for i in range(3) if i != port)
            self.link(first, build(left))
            self.link(second, build(right))
            return stem+port

        value = build(tree)
        if mode == "wrapped":
            value = self.xor(supplied[n].popleft(), value)
        if context:
            if inverse:
                control = supplied[n].popleft()
            else:
                value, control = self.fan(value, 2)
            first = supplied[downstream].popleft()
            if context == "or_last":
                effect = self.mux(control, self.literal(1), first)
            elif context == "and":
                effect = self.mux(control, first, self.literal(0))
            else:
                effect = self.xor(control, first)
            exports.extend((value, self.xor(self.literal(None), effect)))
        else:
            exports.append(value)
        if any(supplied):
            raise ValueError("unconnected input")
        for i, cell in enumerate(exports):
            self.decode(cell, 3*i+1)
        self.validate()

    def xor(self, a, b):
        one, two = self.fan(b, 2)
        return self.mux(a, self.mux(one, self.literal(0), self.literal(1)), two)


def reversible(n, word, mode, context=None):
    if mode not in ("direct", "wrapped") or context not in (None, "and", "xor", "or_last"):
        raise ValueError("bad gate boundary")
    scratch = int(mode == "wrapped")
    y, z = n+scratch, n+scratch+1
    gates = tuple(word)
    if any(max(g.ports) > n for g in gates):
        raise ValueError("unknown core wire")
    if scratch:
        gates += (Gate("CX", (n, y)),)+gates[::-1]
    if context == "and":
        gates += (Gate("CCX", (0, y, z)),)
    elif context == "xor":
        gates += (Gate("CX", (0, z)), Gate("CX", (y, z)))
    elif context == "or_last":
        gates += (Gate("CX", (n-1, z)), Gate("CX", (y, z)), Gate("CCX", (n-1, y, z)))
    # Primitive gates are the search alphabet, not library substitutions.
    return Program(n, scratch, 1+int(bool(context)), gates, ())
