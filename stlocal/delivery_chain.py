"""M49. Carry three dirty state bits between real connected applications."""
from collections import Counter

from .components import Program
from .interaction import D, E, G
from .logic import Gate, check_bits
from .native import NativeIC, leaves
from .resident import Resident, State


class ChainIC(NativeIC):
    """Unroll one copy per address. No decoder between adjacent copies."""

    def __init__(self, n, tree, rep, mode, count, inverse=False):
        if (n != 4 or rep not in ("S", "P") or mode not in ("direct", "wrapped")
                or type(count) is not int or count <= 0 or type(inverse) is not bool):
            raise ValueError("invalid continuation")
        self.rep = rep
        self.outputs = n*count+3
        self.kinds = [-1]*self.outputs
        self.wires = [-1]*(3*self.outputs)
        self.inputs = []
        tape = [[self.literal(None) for _ in range(n)] for _ in range(count)]
        y, z, w = [self.literal(None) for _ in range(3)]
        exports = [None]*count
        sources = n+int(mode == "direct")
        uses = Counter(leaves(tree))
        if any(v not in range(sources+2) for v in uses):
            raise ValueError("bad leaf")
        for step in range(count):
            t = count-1-step if inverse else step
            # One outgoing copy preserves each address. Only x1 and x3
            # have an additional consumer downstream of the discovered core.
            banks = [self.fan(x, 1+uses[j]+int(j in (1, 3))) for j, x in enumerate(tape[t])]
            exports[t] = [bank.popleft() for bank in banks]
            y_uses = 1 if mode == "wrapped" else uses[n]
            banks.append(self.fan(y, y_uses+2*inverse))

            def emit(node):
                if node is None:
                    return self.cell(E)
                if type(node) is int:
                    return banks[node].popleft() if node < sources else self.literal(node-sources)
                kind, p, a, b = node
                if kind not in (G, D) or p not in (0, 1, 2):
                    raise ValueError("bad connector")
                body = self.cell(kind)
                left, right = [body+i for i in range(3) if i != p]
                self.link(left, emit(a))
                self.link(right, emit(b))
                return body+p

            value = emit(tree)
            if mode == "wrapped":
                value = self.xor(banks[n].popleft(), value)
            if inverse:
                # Incoming y' and z' are the controls undoing the two updates.
                y, a, b = value, banks[n].popleft(), banks[n].popleft()
                z, condition = self.fan(z, 2)
            else:
                y, a, b = self.fan(value, 3)
            z = self.xor(z, self.mux(a, banks[1].popleft(), self.literal(0)))
            if not inverse:
                z, condition = self.fan(z, 2)
            w = self.xor(w, self.mux(condition, b, banks[3].popleft()))
            if any(banks):
                raise ValueError("open input port")
        ordered = [x for group in exports for x in group]+[y, z, w]
        for j, cell in enumerate(ordered):
            self.decode(cell, 3*j+1)
        self.validate()


def connect(program):
    """Append downstream gates. Only the original core may touch its scratch."""
    if program.inputs != 4 or program.output_count != 1:
        raise ValueError("bad first solution boundary")
    y, z, w = range(program.width-1, program.width+2)
    tail = (Gate("CCX", (1, y, z)), Gate("CX", (3, w)),
            Gate("CCX", (z, y, w)), Gate("CCX", (3, z, w)))
    return Program(4, program.scratch, 3, (*program.gates, *tail), ())


class Accumulator(Resident):
    """Each x lane advances on tape. Work and y,z,w stay in single cells.

    Inherited lane-local guards require a return edge for every visit. On
    the three outgoing lanes we retain the value, never a copy of the tape.
    """

    def __init__(self, program, count):
        super().__init__(connect(program), count)
        self.size = self.program.scratch + 4*count + 3

    def _address(self, lane, row):
        b = self.program.scratch
        if lane < 4:
            return b+4*row+lane
        if lane < 4+b:
            return lane-4
        return 4*self.count+lane-4

    def load(self, bits):
        check_bits(bits, self.size-self.program.scratch)
        return State((0,)*self.program.scratch+bits, (0,)*self.program.width)

    def outputs(self, end):
        self._check_source(end, True)
        b = self.program.scratch
        if any(end.data[:b]):
            raise ValueError("dirty accumulator workspace")
        return end.data[b:]
