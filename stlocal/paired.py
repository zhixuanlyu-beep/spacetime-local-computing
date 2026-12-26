"""One bounded source family, three actual backends and identical output obligations."""
from collections import Counter
from itertools import combinations, product

from .components import Builder, Program
from .interaction import Circuit
from .logic import bit_rows, check_bits
from .resident import Resident, State

MASKS = {"and": 8, "or": 14, "xor": 6, "nand": 7}


def valid_source(n, ops):
    if type(n) is not int or n < 2 or not ops:
        raise ValueError("need a width and a result")
    used = set()
    for i, (kind, a, b) in enumerate(ops, n):
        if (kind not in MASKS or type(a) is not int or type(b) is not int or not 0 <= a < b < i):
            raise ValueError("alias, reversed operand or invalid operation")
        used.update((a, b))
    return set(range(n, n+len(ops)-1)) <= used


def candidates(n, length, operators):
    choices = [tuple((op, a, b) for op in operators for a, b in combinations(range(n+i), 2))
               for i in range(length)]
    for word in product(*choices):
        if valid_source(n, word):
            yield word


def reference(word, x):
    values = list(x)
    for kind, i, j in word:
        a, b = values[i], values[j]
        values.append({"and": a & b, "or": a | b, "xor": a ^ b, "nand": 1-(a & b)}[kind])
    return values[-1]


def planes(n, word):
    """Independent lookup by four-row operator masks on bit planes."""
    data = [sum(bits[p] << j for j, bits in enumerate(bit_rows(n))) for p in range(n)]
    ones = (1 << (1 << n))-1
    for op, i, j in word:
        value = 0
        for a, b in bit_rows(2):
            if MASKS[op] >> (a*2+b) & 1:
                value |= (data[i] if a else ones ^ data[i]) & (data[j] if b else ones ^ data[j])
        data.append(value)
    return data[-1]


def expected(n, truth, inputs, context=None, inverse=False):
    """Observer outside every physical execution. Never called by a compiler."""
    x = inputs[:n]
    j = sum(b << (n-1-i) for i, b in enumerate(x))
    y = inputs[n]
    first = y ^ (truth >> j & 1)
    if not context:
        return x + (first,)
    value = y if inverse else first
    extra = (x[0] & value) if context == "and" else (x[0] ^ value)
    return x + (first, inputs[n+1] ^ extra)


def logical(n, word, context, inverse):
    """Only build SSA. Both target bits are ordinary source wires in this plan."""
    if not valid_source(n, word) or context not in (None, "xor", "and"):
        raise ValueError("unsupported expression or context")
    width = n+1+int(bool(context))
    ops = []

    def emit(op, a, b):
        ops.append((op, a, b))
        return width+len(ops)-1

    values = list(range(n))
    for op, a, b in word:
        values.append(emit(op, values[a], values[b]))
    y = emit("xor", n, values[-1])
    outputs = [*range(n), y]
    if context:
        # On inversion the second target uses the *incoming* y' wire.
        g = emit(context, n if inverse else y, 0)
        outputs.append(emit("xor", n+1, g))
    return tuple(ops), tuple(outputs)


class BooleanIC(Circuit):
    """Only the front end differs from M9. All actual cells use the six IC rules."""
    def __init__(self, n, word, rep, context=None, inverse=False):
        if rep not in ("S", "P"):
            raise ValueError("unknown IC representation")
        tasks, outputs = logical(n, word, context, inverse)
        self.rep = rep
        self.outputs = len(outputs)
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        self.inputs = []
        uses = Counter(outputs)
        for _, a, b in tasks:
            uses.update((a, b))
        pending = [self.fan(self.literal(None), uses[i]) for i in range(self.outputs)]
        for i, (op, a, b) in enumerate(tasks, self.outputs):
            u, v = pending[a].popleft(), pending[b].popleft()
            if op == "xor":
                one, two = self.fan(v, 2)
                result = self.mux(u, self.mux(one, self.literal(0), self.literal(1)), two)
            elif op == "or":
                result = self.mux(u, self.literal(1), v)
            else:
                result = self.mux(u, v, self.literal(0))
                if op == "nand":
                    result = self.mux(result, self.literal(0), self.literal(1))
            pending.append(self.fan(result, uses[i]))
        for index, vertex in enumerate(outputs):
            self.decode(pending[vertex].popleft(), 3*index+1)
        if any(pending):
            raise ValueError("unused physical frame")
        self.validate()


def reversible(n, word, library, context=None):
    if not valid_source(n, word) or context not in (None, "xor", "and"):
        raise ValueError("invalid source or continuation")
    builder = Builder(n, library)
    wires = list(range(n))
    for op, a, b in word:
        wires.append(builder.add(f"binary_{MASKS[op]:02d}", wires[a], wires[b]))
    core = builder.finish(wires[-1])
    if not context:
        return core
    block = library[f"binary_{MASKS[context]:02d}"]
    added = tuple(g.mapped((core.outputs[0], 0, core.width)) for g in block.word)
    return Program(n, core.scratch, 2, core.gates+added, core.witnesses+((block.name, block.fingerprint),))


def load_batch(device, inputs):
    if len(inputs) != device.count:
        raise ValueError("incorrect batch")
    for row in inputs:
        check_bits(row, device.io)
    data = tuple(bit for row in inputs for bit in row)
    return State((0,)*device.program.scratch+data, (0,)*device.program.width)


def decode(device, end):
    p = device.program
    check_bits(end.data, device.size)
    if (end.cursor != device.ends or any(type(i) is not int for i in end.cursor)
            or end.data[:p.scratch] != (0,)*p.scratch):
        raise ValueError("incorrect cursor or scratch residue")
    return tuple(end.data[i:i+device.io] for i in range(p.scratch, len(end.data), device.io))


def prepare(n, word, inputs, engine, library, context):
    """Used by the separate wall-time experiment. Compilation is already paid."""
    if engine == "reversible":
        return Resident(reversible(n, word, library, context), len(inputs))
    if engine not in ("IC-S", "IC-P"):
        raise ValueError("unknown backend")
    return BooleanIC(n, word, engine[-1], context)
