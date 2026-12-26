"""Enumerate raw gate words, not equivalence classes. No task-aware pruning."""
from dataclasses import dataclass
from itertools import combinations, permutations

from .logic import Gate, bit_rows, bits_of
from .protocol import protocol


def integer(bits):
    n = 0
    for b in bits:
        n = 2 * n + b
    return n


def encode(rep, bit):
    if rep not in ("A", "B") or type(bit) is not int or bit not in (0, 1):
        raise ValueError("bad value encoding")
    return (bit,) if rep == "A" else (1, bit)


@dataclass(frozen=True)
class Contract:
    family: str
    source: str
    target: str
    mask: int | None = None

    def __post_init__(self):
        if self.family not in ("binary", "unary", "copy", "erase"):
            raise ValueError("unknown family")
        if self.source not in ("A", "B") or self.target not in ("A", "B", ""):
            raise ValueError("bad representation")
        if self.family == "binary" and (self.source, self.target) != ("A", "A"):
            raise ValueError("binary family uses A")
        if self.family in ("unary", "binary"):
            limit = 4 if self.family == "unary" else 16
            if not self.target or type(self.mask) is not int or not 0 <= self.mask < limit:
                raise ValueError("bad truth table")
        elif self.mask is not None or self.target != (self.source if self.family == "copy" else ""):
            raise ValueError("bad copy/erase contract")

    @property
    def name(self):
        if self.family == "binary":
            return f"binary_{self.mask:02d}"
        if self.family == "unary":
            return f"unary_{self.source}{self.target}_{self.mask}"
        return f"{self.family}_{self.source}"

    @property
    def width(self):
        return (2 if self.family == "binary" else len(encode(self.source, 0))) + (
            len(encode(self.target, 0)) if self.target else 0)

    def cases(self):
        """Every admitted input, including arbitrary XOR targets and invalid tag targets."""
        for data in bit_rows(2 if self.family == "binary" else 1):
            if self.family == "erase":
                yield encode(self.source, data[0]), (0,) * self.width
                continue
            src = data if self.family == "binary" else encode(self.source, data[0])
            bit = data[0] if self.family == "copy" else (self.mask >> integer(data)) & 1
            desired = encode(self.target, bit)
            for target in bit_rows(len(desired)):
                yield src + target, src + tuple(a ^ b for a, b in zip(target, desired))


def contracts():
    return (tuple(Contract("binary", "A", "A", m) for m in range(16))
            + tuple(Contract("unary", s, t, m)
                    for s in "AB" for t in "AB" for m in range(4))
            + tuple(Contract("copy", s, s) for s in "AB")
            + tuple(Contract("erase", s, "") for s in "AB"))


def alphabet(width, exchange=None):
    """Fixed order X, CX, CCX (or T), then lexical port tuples."""
    if type(width) is not int or not 1 <= width <= 4:
        raise ValueError("search supports one to four wires")
    return ordered_gates(width, exchange)


def ordered_gates(width, exchange=None):
    """Same gate order on a wider port set, without changing the M2 search limit."""
    if type(width) is not int or width < 1:
        raise ValueError("expected a positive wire count")
    wires = range(width)
    ops = [Gate("X", (i,)) for i in wires]
    ops.extend(Gate("CX", p) for p in permutations(wires, 2))
    if exchange is None:
        ops.extend(Gate("CCX", (i, j, k)) for i, j in combinations(wires, 2)
                   for k in wires if k != i and k != j)
    else:
        ops.extend(Gate("T", p, exchange) for p in permutations(wires, 3))
    return tuple(ops)


def word_at(ops, index, max_length=4):
    """Decode any candidate rank independently of the search results."""
    if type(index) is not int or index < 0:
        raise ValueError("bad candidate index")
    base = len(ops)
    for n in range(max_length + 1):
        if index < base ** n:
            digits = []
            for _ in range(n):
                index, digit = divmod(index, base)
                digits.append(ops[digit])
            return tuple(reversed(digits))
        index -= base ** n
    raise ValueError("candidate index out of range")


def gate_table(width, gate):
    values = []
    for bits in bit_rows(width):
        out = list(bits)
        gate.apply(out)
        values.append(integer(out))
    if sorted(values) != list(range(1 << width)):
        raise ValueError("primitive must be bijective")
    return bytes(values) + bytes(range(1 << width, 256))


def tables(width, ops, max_length):
    """One table per literal program. Composition costs a short byte translation."""
    actions = [gate_table(width, gate) for gate in ops]
    identity = bytes(range(1 << width))

    def level(perm, n):
        if not n:
            yield perm
        else:
            for action in actions:
                yield from level(perm.translate(action), n - 1)

    for depth in range(max_length + 1):
        yield from level(identity, depth)


def search(tasks, exchange=None):
    if not tasks or len({t.width for t in tasks}) != 1:
        raise ValueError("one nonempty interface width per enumeration")
    width = tasks[0].width
    ops = alphabet(width, exchange)
    max_length = protocol()["discovery"]["gates"]
    size = sum(len(ops) ** n for n in range(max_length + 1))
    probes = [tuple((integer(i), integer(o)) for i, o in task.cases()) for task in tasks]
    columns = [bytearray() for task in tasks]
    for perm in tables(width, ops, max_length):
        for col, cases in zip(columns, probes):
            for index, (i, expected) in enumerate(cases, 1):
                if perm[i] != expected:
                    col.append(index)
                    break
            else:
                col.append(0)
    if any(len(c) != size for c in columns):
        raise ValueError("candidate inventory incomplete")
    return ops, columns


def counterexample(task, ops, rank, code):
    """Replay a particular failure, independent of the byte-table composition path."""
    if not 1 <= code <= len(tuple(task.cases())):
        raise ValueError("invalid failure code")
    word = word_at(ops, rank)
    for n, (src, dst) in enumerate(task.cases(), 1):
        actual = list(src)
        for gate in word:
            gate.apply(actual)
        if tuple(actual) != dst:
            if code != n:
                raise ValueError("not the first rejection")
            return {"rank": rank, "word": [g.as_list() for g in word],
                    "probe": code, "input": src, "expected": dst, "actual": actual}
    raise ValueError("falsely rejected candidate")
