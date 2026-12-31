"""M70 supplement. Reversible, fixed-width streaming reader on a stopped line."""
from collections import Counter
from dataclasses import dataclass


def columns(values, width):
    """Each Python int runs one physical wire on all batch members in parallel."""
    return [sum(((w >> i) & 1) << j for j, w in enumerate(values)) for i in range(width)]


def words(bits, count):
    return [sum(((c >> i) & 1) << j for j, c in enumerate(bits)) for i in range(count)]


@dataclass(frozen=True)
class Table:
    inputs: int
    outputs: int
    rows: tuple
    gates: tuple

    def run(self, control, target, all_ones, inverse=False):
        if len(control) != self.inputs or len(target) != self.outputs:
            raise ValueError("wrong number of ports")
        k = self.inputs+self.outputs
        wires = control+target+[0]*(self.inputs-1)
        for gate in reversed(self.gates) if inverse else self.gates:
            if len(gate) == 1:
                wires[gate[0]] ^= all_ones
            elif len(gate) == 2:
                wires[gate[1]] ^= wires[gate[0]]
            else:
                wires[gate[2]] ^= wires[gate[0]] & wires[gate[1]]
        if any(wires[k:]) or wires[:self.inputs] != control:
            raise ArithmeticError("dirty conjunction or changed control")
        return wires[self.inputs:k]

    def exhaustive(self):
        """All bit patterns of the input and target, including unused addresses."""
        count = 1 << (self.inputs+self.outputs)
        ones = (1 << count)-1
        # Periodic bits of consecutive integers, built in logarithmic shifts.
        def pattern(i):
            run = 1 << i
            result = ((1 << run)-1) << run
            while 2*run < count:
                run *= 2
                result |= result << run
            return result
        x = [pattern(i) for i in range(self.inputs)]
        y = [pattern(self.inputs+i) for i in range(self.outputs)]
        unit = 1 << self.inputs
        expected = columns(self.rows, self.outputs)
        # Repeat the truth table across the higher, initially arbitrary target bits.
        for i in range(self.outputs):
            for j in range(self.outputs):
                expected[i] |= expected[i] << (unit << j)
            expected[i] ^= y[i]
        updates = self.run(x, y, ones)
        if updates != expected or self.run(x, updates, ones, True) != y:
            raise ArithmeticError("nonreversible table")
        return count

    def price(self):
        return {name: sum(len(g) == i for g in self.gates)
                for i, name in enumerate(("X", "CX", "CCX"), 1)}


def compile_table(rows, bits, k):
    """Möbius transform, then visit shared conjunction prefixes and undo them."""
    if len(rows) != 1 << bits or not all(0 <= z < (1 << k) for z in rows):
        raise ValueError("invalid truth table")
    terms = list(rows)
    for i in range(bits):
        for w in range(len(rows)):
            if w >> i & 1:
                terms[w] ^= terms[w ^ (1 << i)]
    stack = []
    def visit(mask, first, acc, depth):
        result = []
        for i in range(k):
            if terms[mask] >> i & 1:
                result.append((bits+i,) if not mask else (acc, bits+i))
        for i in range(first, bits):
            nxt = bits+k+depth-1 if mask else i
            branch = visit(mask | 1 << i, i+1, nxt, depth+1)
            if branch:
                guards = [(acc, i, nxt)] if mask else []
                result.extend(guards+branch+guards)
        return result
    stack.extend(visit(0, 0, None, 0))
    return Table(bits, k, tuple(rows), tuple(stack))


def hardware(table):
    length = len(table["move"])
    q = (length-1).bit_length()
    def rows(data, width):
        return [data[i][d] if i < length else 0 for d in range(1 << width) for i in range(1 << q)]
    return compile_table(rows(table["move"], 2), q+2, q), compile_table(rows(table["read"], 1), q+1, 2)


def touch(left, right):
    """Parallel edge CNOTs on two adjacent banks, keeping the controls."""
    return [x ^ y for x, y in zip(left, right, strict=True)]


def route(hw, inputs, stop=None):
    """Local token travels from M to the start then inward, and back during cleanup.

    A paused edge blocks a step on the inward scan. Undo the already computed
    prefix to the outer endpoint. The token returns to M after the edge reopens.
    """
    if not inputs:
        raise ValueError("empty batch")
    step, read = hw
    n, q = len(inputs[0][0]), step.outputs
    if any(len(v) != n or v[-1] not in (1, 2) for v, _ in inputs):
        raise ValueError("invalid endpoint")
    if stop is not None and not 0 <= stop < n:
        raise ValueError("unknown paused edge")
    ones = (1 << len(inputs))-1
    # Site 0 is M, n holds the blank initial code. Letter i is at n-i.
    letters = [columns([s[i] for s, _ in inputs], 2) for i in range(n)]
    parity = columns([p for _, p in inputs], 1)
    bank = [[0]*q for _ in range(n+1)]
    answer = [0, 0]
    token, meter = 0, Counter()
    def move(to):
        nonlocal token
        if abs(to-token) != 1:
            raise ArithmeticError("nonlocal control")
        token = to
        meter["hops"] += 1
    def edge(i, inverse):
        left = n-i
        if not inverse:
            if token != left:
                raise ArithmeticError("missing forward control")
            move(left-1)
        if token != left-1:
            raise ArithmeticError("missing local control")
        scratch = touch(bank[left], [0]*q)
        bank[token] = step.run(scratch+letters[i], bank[token], ones, inverse)
        if any(touch(bank[left], scratch)):
            raise ArithmeticError("uncleared edge buffer")
        meter.update(edge_CX=2*q, transition=len(step.gates))
        if inverse:
            move(left)

    for i in range(n):
        move(i+1)
    end = n if stop is None else stop
    for i in range(end):
        edge(i, False)
    if stop is None:
        if token:
            raise ArithmeticError("read before arrival")
        answer = read.run(bank[0]+parity, answer, ones)
        meter["read"] = len(read.gates)
    elif token != n-stop:
        raise ArithmeticError("walk through a disabled link")
    for i in reversed(range(end)):
        edge(i, True)
    if token != n or any(map(any, bank)):
        raise ArithmeticError("workspace not restored")
    for i in reversed(range(n)):
        move(i)
    meter.update(state_bits=(n+1)*q, edge_buffer_bits=n*q, local_product_bits=n*(q+1),
                 symbol_bits=2*n, token_positions=n+1, answer_bits=2, borrowed_parity=1)
    return words(answer, len(inputs)), dict(meter)
