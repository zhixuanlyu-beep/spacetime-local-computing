"""Typed retrieval and reversible composition. Construction receives no input bits."""
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType

from .evidence import canonical, check, parse, path_for
from .logic import Gate, check_bits
from .m2 import certify
from .net import Net
from .search import contracts

M2_ID = "5fd49f4c53056be211812bbc29a78ac00ffafac2d76ee699f2b68dcff3566233"
TASKS = MappingProxyType({task.name: task for task in contracts()})


@dataclass(frozen=True)
class Component:
    name: str
    word: tuple[Gate, ...]
    fingerprint: str

    @classmethod
    def checked(cls, name, entry):
        task = TASKS[name]
        record = {k: v for k, v in entry.items() if k != "fingerprint"}
        if sha256(canonical(record)).hexdigest() != entry["fingerprint"]:
            raise ValueError("broken component binding")
        if (entry["name"] != name or entry["scope"] != "all-finite-elementary"
                or entry["width"] != task.width or len(entry["word"]) > 4):
            raise ValueError("incompatible component")
        word = tuple(Gate.parse(g) for g in entry["word"])
        check(entry["cases"], certify(task, word))
        return cls(name, word, entry["fingerprint"])


def load_library(document=None):
    if document is None:
        document = parse(path_for("M2").read_bytes())
    if sha256(canonical(document)).hexdigest() != M2_ID:
        raise ValueError("unexpected discovery archive")
    entries = document["result"]["catalog"]
    return MappingProxyType({name: Component.checked(name, row["selected"])
                             for name, row in entries.items() if row["selected"] is not None})


@dataclass(frozen=True)
class Program:
    inputs: int
    scratch: int
    output_count: int
    gates: tuple[Gate, ...]
    witnesses: tuple[tuple[str, str], ...]

    @property
    def width(self):
        return self.inputs + self.scratch + self.output_count

    @property
    def outputs(self):
        return tuple(range(self.width - self.output_count, self.width))

    def net(self):
        return Net(self.width, self.gates)

    def frame(self, bits, target=None):
        check_bits(bits, self.inputs)
        if target is None:
            target = (0,) * self.output_count
        check_bits(target, self.output_count)
        return bits + (0,) * self.scratch + target


class Builder:
    """Every temporary has an explicit wire. Retire by running the inverse circuit."""

    def __init__(self, inputs, library):
        self.inputs = self.width = inputs
        self.library = library
        self.ops = []
        self.witnesses = []
        self.bits = set(range(inputs))
        self.boxes = set()

    def add(self, name, *args):
        spec = TASKS[name]
        if spec.family == "erase":
            raise ValueError("an arbitrary erasure has no reversible component")
        n = 2 if spec.target == "B" else 1
        if (len(args) != spec.width - n or len(set(args)) != len(args)
                or any(type(i) is not int or not 0 <= i < self.width for i in args)):
            raise ValueError("invalid source binding")
        if ((spec.source == "A" and not self.bits.issuperset(args))
                or (spec.source == "B" and args not in self.boxes)):
            raise ValueError("representation mismatch")
        target = tuple(range(self.width, self.width + n))
        self.width += n
        self._place(name, args + target)
        if n == 1:
            self.bits.add(target[0])
        else:
            self.boxes.add(target)
        return target[0] if n == 1 else target

    def _place(self, name, wires):
        block = self.library[name]
        if block.name != name:
            raise ValueError("wrong library role")
        self.ops.extend(op.mapped(wires) for op in block.word)
        self.witnesses.append((name, block.fingerprint))

    def finish(self, *outputs):
        if not outputs or any(type(w) is not int or w not in self.bits for w in outputs):
            raise ValueError("invalid output binding")
        reverse = tuple(reversed(self.ops))
        for j, wire in enumerate(outputs):
            self._place("copy_A", (wire, self.width + j))
        return Program(self.inputs, self.width - self.inputs, len(outputs),
                       tuple(self.ops) + reverse, tuple(self.witnesses))


def assemble(task, library):
    b = Builder(3, library)
    a, x, y = range(3)
    if task in ("shared_and", "pair_and"):
        copy = b.add("copy_A", a)
        left = b.add("binary_08", a, x)
        right = b.add("binary_08", copy, y)
        if task == "pair_and":
            return b.finish(left, right)
        joined = b.add("binary_08", left, right)
        box = b.add("unary_AB_2", joined)
        replica = b.add("copy_B", *box)
        unboxed = b.add("unary_BA_2", *replica)
        return b.finish(unboxed)
    if task == "full_adder":
        p = b.add("binary_06", a, x)
        total = b.add("binary_06", p, y)
        carry0 = b.add("binary_08", a, x)
        carry1 = b.add("binary_08", p, y)
        carry = b.add("binary_14", carry0, carry1)
        return b.finish(total, carry)
    raise ValueError("unknown transfer task")


def reference(task, bits):
    check_bits(bits, 3)
    a, b, c = bits
    if task == "shared_and":
        return (int(all(bits)),)
    if task == "pair_and":
        return (a * b, a * c)
    if task == "full_adder":
        return (sum(bits) % 2, sum(bits) // 2)
    raise ValueError("unknown transfer task")
