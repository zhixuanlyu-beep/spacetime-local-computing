"""Literal Interaction Combinators for paired costs, with S and P value frames.

Each cell owns a three-slot block; its principal is the block's first slot.
An epsilon uses only that slot. Open interfaces live in reserved auxiliary slots.
A wire is stored by two reciprocal port indices. No Boolean evaluation occurs
during reduction. This is a separate implementation of Lafont's six rules.
"""
from collections import Counter, deque
from dataclasses import dataclass

from .logic import check_bits
from .net import Cutoff

E, G, D = range(3)
LABELS = ("ee", "ge", "de", "gg", "gd", "dd")


@dataclass(frozen=True)
class Reduction:
    outputs: tuple
    initial: int
    interactions: int
    peak: int
    allocated: int
    census: tuple

    def vector(self):
        return (self.initial, self.interactions, self.peak, self.allocated, *self.census)


def reduce_graph(kinds, wires, outputs, *, limit=2_000_000, live_limit=250_000, trace=None,
                 policy="fifo", meter=None, boundary=None):
    """Consume a fresh net. New pairs join the tail, with FIFO by default."""
    if policy not in ("fifo", "lifo"):
        raise ValueError("unknown IC scheduler")
    initial = live = peak = len(kinds) - outputs
    if meter is not None:
        meter["peak"] = initial
    if live > live_limit:
        raise Cutoff("IC initial cell budget")
    pending = deque((i, wires[i]) for i in range(outputs * 3, len(wires), 3)
                    if i < wires[i] and wires[i] % 3 == 0)
    take_pair = pending.popleft if policy == "fifo" else pending.pop
    census = [0] * 6
    work = 0

    def splice(x, y):
        # Matching two dangling auxiliaries contracts their open wire ends.
        # Updating both neighbors first also handles wires internal to the pair.
        p, q = wires[x], wires[y]
        if p == y:
            raise ValueError("residual bare cycle")
        wires[p], wires[q] = q, p
        if p % 3 == q % 3 == 0:
            pending.append((p, q))

    def replace_port(old, new):
        q = wires[old]
        wires[q], wires[new] = new, q
        if q % 3 == 0:
            pending.append((new, q))

    while pending:
        if work >= limit:
            raise Cutoff("IC interaction budget")
        x, y = take_pair()
        a, b = kinds[x // 3], kinds[y // 3]
        if a > b:
            x, y, a, b = y, x, b, a
        if trace is not None:
            trace.append((x // 3 - outputs, y // 3 - outputs))
        work += 1
        if a == b:
            live -= 2
            if a == G:
                census[3] += 1
                splice(x + 1, y + 2)
                splice(x + 2, y + 1)
            elif a == D:
                census[5] += 1
                splice(x + 1, y + 1)
                splice(x + 2, y + 2)
            else:
                census[0] += 1
        elif a == E:
            census[b] += 1
            start = len(wires)
            kinds.extend((E, E))
            wires.extend([-1] * 6)
            replace_port(y + 1, start)
            replace_port(y + 2, start + 3)
        else:
            census[4] += 1
            live += 2
            if meter is not None:
                meter["peak"] = max(peak, live)
            if live > live_limit:
                raise Cutoff("IC live cell budget")
            peak = max(peak, live)
            s = len(wires)
            kinds.extend((D, D, G, G))
            # Two new deltas cross two new gammas in the commutation square.
            wires.extend([-1, s + 7, s + 10, -1, s + 8, s + 11,
                          -1, s + 1, s + 4, -1, s + 2, s + 5])
            replace_port(x + 1, s)
            replace_port(x + 2, s + 3)
            replace_port(y + 1, s + 6)
            replace_port(y + 2, s + 9)

    if boundary is not None:
        # Inspect the surviving port graph at normal form, before any decoding.
        return boundary(kinds, wires, outputs, live, peak, work)
    if live != outputs or len(kinds) - outputs != live + 2 * work:
        raise ValueError("garbage or wrong cell accounting")
    observed = []
    touched = set()
    for i in range(outputs):
        boundary = i * 3 + 1
        cell = wires[boundary]
        if (cell < 3 * outputs or cell % 3 or wires[cell] != boundary or cell in touched):
            raise ValueError("missing or aliased output")
        touched.add(cell)
        kind = kinds[cell // 3]
        if kind == E:
            observed.append(0)
        elif kind == G and wires[cell + 1] == cell + 2 and wires[cell + 2] == cell + 1:
            observed.append(1)
        else:
            raise ValueError("undecodable IC output")
    return Reduction(tuple(observed), initial, work, peak, len(kinds) - outputs, tuple(census))


class Circuit:
    """Build a fixed port graph for an ordered, single-assignment AND/OR program."""

    def __init__(self, width, instructions, rep="S", retain=True):
        if rep not in ("S", "P") or type(retain) is not bool:
            raise ValueError("unknown encoding or interface")
        if type(width) is not int or width < 1 or not instructions:
            raise ValueError("missing program")
        self.rep = rep
        self.outputs = width + 1 if retain else 1
        self.kinds = [-1] * self.outputs
        self.wires = [-1] * (3 * self.outputs)
        self.inputs = []
        uses = Counter()
        for i, (op, l, r) in enumerate(instructions, width):
            if op not in ("and", "or") or any(type(x) is not int or not 0 <= x < i for x in (l, r)):
                raise ValueError("forward reference or unknown operation")
            uses.update((l, r))
        last = width + len(instructions) - 1
        uses[last] += 1
        slots = [self.literal(None) for _ in range(width)]
        pending = []
        for i, p in enumerate(slots):
            ports = self.fan(p, uses[i] + int(retain))
            if retain:
                self.decode(ports.popleft(), 3 * i + 1)
            pending.append(ports)
        for i, (op, l, r) in enumerate(instructions, width):
            u, v = pending[l].popleft(), pending[r].popleft()
            if op == "and":
                value = self.mux(u, v, self.literal(0))
            else:
                value = self.mux(u, self.literal(1), v)
            pending.append(self.fan(value, uses[i]))
        result = pending[last].popleft()
        if any(pending):
            raise ValueError("unused IC value")
        if retain:
            # XOR the target using only literal frames, fanout and selectors.
            target = self.literal(None)
            one, two = self.fan(result, 2)
            negated = self.mux(one, self.literal(0), self.literal(1))
            result = self.mux(target, negated, two)
        self.decode(result, (self.outputs - 1) * 3 + 1)
        self.validate()

    def cell(self, kind):
        p = len(self.wires)
        self.wires.extend((-1, -1, -1))
        self.kinds.append(kind)
        return p

    def link(self, a, b):
        if a == b or self.wires[a] != -1 or self.wires[b] != -1:
            raise ValueError("port must have one partner")
        self.wires[a], self.wires[b] = b, a

    def validate(self):
        for i, k in enumerate(self.kinds):
            ports = (1,) if i < self.outputs else ((0,) if k == E else (0, 1, 2))
            for offset in ports:
                j = i * 3 + offset
                q = self.wires[j]
                if q < 0 or q == j or self.wires[q] != j:
                    raise ValueError("invalid IC matching")

    def bit(self, bit):
        p = self.cell(G if bit else E)
        if bit:
            self.link(p + 1, p + 2)
        return p

    def literal(self, value):
        erase = self.cell(E)
        select = self.cell(G)
        bypass = self.bit(value) if self.rep == "P" else None
        frame = self.cell(G)
        outer = frame
        if bypass is not None:
            self.link(frame + 1, bypass)
            self.link(frame + 2, select)
            outer = self.cell(G)
            self.link(outer + 1, frame)
        else:
            self.link(frame + 1, select)
        self.link(erase, select + (1 if value else 2))
        self.link(outer + 2, select + (2 if value else 1))
        if value is None:
            self.inputs.append((select, bypass))
        return outer

    def fan(self, value, n):
        ports = deque()
        if not n:
            self.link(value, self.cell(E))
            return ports
        for _ in range(n - 1):
            splitter = self.cell(D)
            self.link(value, splitter)
            ports.append(splitter + 1)
            value = splitter + 2
        ports.append(value)
        return ports

    def unpack(self, value):
        pair = self.cell(G)
        if self.rep == "S":
            self.link(value, pair)
            return pair + 2, pair + 1
        outer = self.cell(G)
        self.link(outer + 2, pair)
        self.link(outer, value)
        return pair + 2, pair + 1, outer + 1

    def mux(self, control, yes, no):
        frame = self.unpack(control)
        if self.rep == "P":
            self.link(frame[0], self.cell(E))
        menu = self.cell(G)
        self.link(menu + 1, yes)
        self.link(menu + 2, no)
        self.link(frame[-2], menu)
        return frame[-1]

    def decode(self, value, out):
        if self.rep == "S":
            self.link(out, self.mux(value, self.bit(1), self.bit(0)))
        else:
            plain, a, b = self.unpack(value)
            self.link(out, plain)
            self.link(a, self.cell(E))
            self.link(b, self.cell(E))

    def run(self, bits, **options):
        check_bits(bits, len(self.inputs))
        wires, kinds = self.wires.copy(), self.kinds.copy()
        for (s, bypass), bit in zip(self.inputs, bits):
            if bit:
                # Swap the selector's two auxiliary wires; no change in graph size.
                a, b = wires[s + 1], wires[s + 2]
                wires[a], wires[b] = s + 2, s + 1
                wires[s + 1], wires[s + 2] = b, a
                if bypass is not None:
                    kinds[bypass // 3] = G
                    wires[bypass + 1], wires[bypass + 2] = bypass + 2, bypass + 1
        return reduce_graph(kinds, wires, self.outputs, **options)
