"""Late M28 boundary compression, compiled independently of any measured run.

The truth tables are a batch simulation of fixed gates on all basis words.
They do not describe additional hardware on the rail.
"""
from array import array
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
import json

from .ballot import Ballot, walk
from .cut_memory import Pattern
from .evidence import check, parse
from .m19 import archive
from .protocol import ROOT
from .rail import Machine, compile_route, terminal
from .rail_probe import prepare

PROTOCOL = "08dfdcc94ec2cf834046d44c26349dcbbbb0f5b30fd1e043d342d3920756f21a"
OUTPUT = ROOT/"benchmarks/M28-packing.json"


def cycles(sources, destinations, size):
    """Extend the injection by closing each maximal open path."""
    mapping = dict(zip(sources, destinations, strict=True))
    if len(mapping) != len(sources) or len(set(destinations)) != len(mapping):
        raise ValueError("not an injection")
    if any(not 0 <= i < size for i in (*sources, *destinations)):
        raise ValueError("out-of-bounds permutation")
    for head in sorted(mapping.keys()-set(destinations)):
        tail = head
        while tail in mapping:
            tail = mapping[tail]
        mapping[tail] = head
    for origin in sorted(mapping):
        if origin not in mapping:
            continue
        orbit, current = [], origin
        while current in mapping:
            orbit.append(current)
            current = mapping.pop(current)
        if current != origin:
            raise ValueError("incomplete cycle")
        yield orbit


def exchange(a, b):
    """Each gate (lower endpoint, target mask) swaps exactly two basis labels."""
    path = []
    while a != b:
        bit = (a ^ b) & -(a ^ b)
        path.append((a & ~bit, bit))
        a ^= bit
    yield from path
    yield from reversed(path[:-1])


def scalar(word, gates, back=False):
    """Literal gates, without any table. Control patterns may include zeros."""
    for pattern, bit in reversed(gates) if back else gates:
        if word & ~bit == pattern:
            word ^= bit
    return word


@dataclass
class Block:
    width: int
    gates: list
    forward: array
    inverse: array
    lengths: dict

    @classmethod
    def make(cls, width, sources):
        size = 1 << width
        gates, lengths = [], Counter()
        for circuit in cycles(sources, range(len(sources)), size):
            lengths[len(circuit)] += 1
            for target in circuit[1:]:
                gates.extend(exchange(circuit[0], target))
        # Apply each transposition to all basis vectors at once. The preimage
        # at a label follows the label when the gate exchanges two of them.
        inverse = array("I", range(size))
        for start, bit in gates:
            other = start | bit
            inverse[start], inverse[other] = inverse[other], inverse[start]
        forward = array("I", [0])*size
        for branch, origin in enumerate(inverse):
            forward[origin] = branch
        support = set(sources) | set(range(len(sources)))
        for origin, target in enumerate(forward):
            if inverse[target] != origin or (origin not in support and target != origin):
                raise Pattern("permutation affected an unrelated state")
        for j, origin in enumerate(sources):
            if forward[origin] != j:
                raise Pattern("injection did not survive gate lowering")
        for index in (0, sources[0], sources[-1], len(sources)-1, size-1):
            if (scalar(index, gates) != forward[index] or
                    scalar(forward[index], gates, True) != index):
                raise Pattern("literal gates disagree")
        return cls(width, gates, forward, inverse, dict(lengths))

    def costs(self):
        size = len(self.gates)
        return {"width": self.width, "gates": size, "controls": self.width-1,
                "cycles": {str(k): v for k, v in self.lengths.items()},
                "flat_program_bits": size*(self.width-1+(self.width-1).bit_length())}


@dataclass(frozen=True)
class Packer:
    blocks: tuple

    @classmethod
    def compile(cls, split):
        if split:
            left = [walk(14, j, decode=True) for j in range(1430)]
            right = [walk(6, j, right=True, decode=True) for j in range(14)]
            return cls((Block.make(14, left), Block.make(6, right)))
        return cls((Block.make(20, [Ballot.expand(j) for j in range(Ballot.size)]),))

    @property
    def split(self):
        return len(self.blocks) == 2

    def transform(self, word, back=False):
        if type(word) is not int or not 0 <= word < 1 << 20:
            raise Pattern("bad twenty-wire input")
        if not self.split:
            block = self.blocks[0]
            return (block.inverse if back else block.forward)[word]
        a, b = self.blocks
        lo = (a.inverse if back else a.forward)[word & 16383]
        hi = (b.inverse if back else b.forward)[word >> 14]
        return lo | hi << 14

    def pack(self, word):
        value = self.transform(word)
        if not self.split:
            Ballot.validate(value)
            return value
        hi, lo = divmod(value, 1 << 14)
        if lo >= 1430 or hi >= 14:
            raise Pattern("unreleased wire or unused index")
        return (lo << 4) | hi  # A naming convention for the retained ports.

    def unpack(self, code):
        if type(code) is not int or not 0 <= code < 1 << 15:
            raise Pattern("expected fifteen wires")
        if self.split:
            lo, hi = divmod(code, 16)
            if lo >= 1430 or hi >= 14:
                raise Pattern("unused split code")
            value = lo | hi << 14
        else:
            Ballot.validate(code)
            value = code
        return self.transform(value, True)

    def audit(self, raw, ranked):
        for word in range(1 << 20):
            if self.transform(self.transform(word), True) != word:
                raise Pattern("inverse mismatch")
        valid = {}
        for code in range(1 << 15):
            try:
                valid[code] = self.unpack(code)
            except Pattern:
                continue
        inputs = set()
        physical = 0
        for j, (a, b) in enumerate(zip(raw, ranked, strict=True)):
            word = a["code"]
            code = self.pack(word)
            expected = (j//14)*16+j % 14 if self.split else j
            check([code, valid[code], a["origin"], b["origin"], b["code"]], [expected, word, j, j, j])
            inputs.add(code)
            if j % 257 == 0 or j == Ballot.size-1:
                state = prepare("raw", j)
                out = Machine(compile_route("raw"), state).run()
                short = self.pack(out.register)
                restored = replace(terminal(), register=self.unpack(short))
                if (short != code or out != restored or
                        Machine(compile_route("raw", True), restored, undo=True).run(True) != state):
                    raise Pattern("physical boundary lost")
                physical += 1
        if inputs != valid.keys() or len(valid) != Ballot.size:
            raise Pattern("uncovered boundary label")
        sections = [b.costs() for b in self.blocks]
        size = sum(b["gates"] for b in sections)
        return {"blocks": sections, "data_wires": 20, "retained": 15, "origins": len(valid),
                "invalid": (1 << 15)-len(valid), "physical_roundtrips": physical,
                "released": [11, 12, 13, 18, 19] if self.split else [15, 16, 17, 18, 19],
                "basis_roundtrips": 1 << 20, "gates": size,
                "parallel_block_depth": max(b["gates"] for b in sections),
                "serial_index_bits": size.bit_length(),
                "flat_program_bits": sum(b["flat_program_bits"] for b in sections)}


def report():
    check(sha256((ROOT/"experiments/m28_packing.json").read_bytes()).hexdigest(), PROTOCOL)
    data = archive("M28-observer.json.gz")
    info = {"registration": PROTOCOL, "layouts": {}}
    for split in (False, True):
        machine = Packer.compile(split)
        info["layouts"]["split" if split else "dense"] = machine.audit(
            data["raw"]["rows"], data["ranked"]["rows"])
    return info


if __name__ == "__main__":
    review = report()
    check(review, parse(OUTPUT.read_bytes()))
    print(json.dumps(review["layouts"], indent=2))
